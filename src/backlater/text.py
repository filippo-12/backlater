"""Parsing and formatting of everything the user types or reads."""

import os
import re
import time
import unicodedata

from . import LaterError

UNITS = (("d", 86400), ("h", 3600), ("m", 60), ("s", 1))
DURATION = re.compile("".join(f"(?:([0-9]{{1,9}}){unit})?" for unit, _ in UNITS))
ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
OUTPUT_LINES = 40
COLORS = {
    "waiting": "36",
    "running": "36",
    "due": "33",
    "finished": "32",
    "failed": "31",
    "interrupted": "31",
}


def parse_duration(text):
    match = DURATION.fullmatch(text)
    seconds = 0
    if match:
        for amount, (_, size) in zip(match.groups(), UNITS):
            seconds += int(amount or 0) * size
    if not seconds:
        raise LaterError(f"invalid duration '{clean(text)}', use something like 30s, 20m or 1h30m")
    return seconds


def format_duration(seconds):
    """Two units are enough, like 4m12s or 1h30m."""
    left = max(0, int(seconds))
    parts = []
    for unit, size in UNITS:
        amount, left = divmod(left, size)
        if amount:
            parts.append(f"{amount}{unit}")
    return "".join(parts[:2]) or "0s"


def time_left(seconds):
    if seconds <= 0:
        return "now"
    # Round up, so a fresh 20m reminder doesn't read "in 19m"
    step = 60 if seconds > 60 else 1
    return "in " + format_duration(-(-seconds // step) * step)


def time_ago(seconds):
    if seconds < 1:
        return "now"
    step = 60 if seconds >= 60 else 1
    return format_duration(seconds // step * step) + " ago"


def clean(text):
    """Drop anything that could move the cursor or hide text in a terminal."""
    text = re.sub(r"[\t\r\n]+", " ", ESCAPES.sub("", text))
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp"))


def short_path(path):
    home = os.path.expanduser("~")
    if path.startswith(home + os.sep):
        path = "~" + path[len(home):]
    return clean(path)


def paint(text, status, stream_is_tty):
    color = COLORS.get(status)
    if not color or not stream_is_tty or "NO_COLOR" in os.environ or os.environ.get("TERM") == "dumb":
        return text
    return f"\033[{color}m{text}\033[0m"


def note(item, log_path, color=False):
    """The line shown when a reminder is due or a command has ended."""
    label = paint(f"[{item['id']}]", item["status"], color)
    text = clean(item["text"])
    if item["type"] == "reminder":
        return f"{label} {text} (due {time_ago(time.time() - item['due'])})"

    log = short_path(log_path)
    if item["ended"] is None:
        # We didn't see it end, so we can't say how long it took
        return f"{label} {text} interrupted, log: {log}"
    took = format_duration(item["ended"] - item["started"])
    outcome = {
        "finished": f"finished in {took}",
        "failed": f"failed (exit {item['exit_code']}) after {took}",
        "interrupted": f"interrupted after {took}",
    }[item["status"]]
    return f"{label} {text} {outcome}, log: {log}"


def output(data, cut):
    """The last lines a command printed, safe to show in a terminal."""
    lines = data.decode(errors="replace").rstrip().split("\n")
    if cut:
        del lines[0]  # most likely half a line
    if len(lines) > OUTPUT_LINES:
        cut = True
        lines = lines[-OUTPUT_LINES:]
    # Progress bars rewrite their line with \r, only the last state matters
    lines = [clean(line.rstrip("\r").rpartition("\r")[2].expandtabs()) for line in lines]
    if cut:
        lines.insert(0, "... (the rest is in the log)")
    return "\n".join(lines)


def full_note(item, log_path, log, color=False):
    """The note, followed by what the command printed."""
    return "\n".join(filter(None, [note(item, log_path, color), output(*log)]))


def when(item):
    now = time.time()
    if item["status"] == "waiting":
        return time_left(item["due"] - now)
    if item["status"] == "running":
        return "for " + format_duration(now - item["started"])
    end = item["due"] if item["type"] == "reminder" else item["ended"]
    return "-" if end is None else time_ago(now - end)


def table(items, color=False):
    header = ("ID", "TYPE", "STATUS", "WHEN", "WHAT")
    rows = [
        (str(item["id"]), item["type"], item["status"], when(item), clean(item["text"]))
        for item in sorted(items, key=lambda item: item["id"])
    ]
    widths = [max(len(row[column]) for row in [header, *rows]) for column in range(4)]
    lines = []
    for row in [header, *rows]:
        cells = [cell.ljust(width) for cell, width in zip(row, widths)]
        cells[2] = paint(cells[2], row[2], color)
        lines.append("  ".join([*cells, row[4]]))
    return "\n".join(lines)
