"""The only module that touches the data folder.

An item is a plain dict:
  id        small number the user types, reused once free
  uid       never reused, this is what background processes hold on to
  type      reminder or run
  status    waiting, running, due, finished, failed or interrupted
  shown     when the note was shown, or None
  terminal  where the note belongs, see terminal.py
  worker    the background process in charge of the item
"""

import contextlib
import fcntl
import json
import os
import uuid

from . import COMMAND, LaterError

ACTIVE = ("waiting", "running")
LOG_TAIL = 64 * 1024  # logs can be huge, never load a whole one
REQUIRED = {"id", "uid", "type", "status", "text", "shown", "terminal", "worker"}


def data_dir():
    folder = os.environ.get(f"{COMMAND.upper()}_DIR") or os.path.join("~", f".{COMMAND}")
    return os.path.abspath(os.path.expanduser(folder))


def data_path():
    return os.path.join(data_dir(), f"{COMMAND}.json")


def index_path():
    return os.path.join(data_dir(), "index")


def log_dir():
    return os.path.join(data_dir(), "logs")


def log_path(item):
    return os.path.join(log_dir(), f"{item['id']}.log")


def read():
    """Return all items. Writes are atomic, so reading needs no lock."""
    path = data_path()
    try:
        with open(path, encoding="utf-8") as file:
            items = json.load(file)["items"]
        if not all(REQUIRED <= item.keys() for item in items):
            raise ValueError
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError, AttributeError):
        raise LaterError(f"{path} is damaged, repair it or move it away") from None
    return items


@contextlib.contextmanager
def transaction():
    """Lock the data, hand out the items and save them if they changed."""
    os.makedirs(data_dir(), mode=0o700, exist_ok=True)
    lock = os.open(os.path.join(data_dir(), "lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        items = read()
        before = json.dumps(items)
        yield items
        if json.dumps(items) != before:
            _write(data_path(), json.dumps({"items": items}, indent=2) + "\n")
            _write(index_path(), _index(items))
    finally:
        os.close(lock)


def _write(path, content):
    temporary = path + ".tmp"
    file = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(file, "w", encoding="utf-8") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _index(items):
    """One line per note still to be shown: the session it belongs to, or -.

    The shell hook reads this at every prompt instead of starting Python.
    """
    owners = [item["terminal"] for item in items if is_pending(item)]
    return "".join(f"{owner['session']['pid'] if owner else '-'}\n" for owner in owners)


def is_pending(item):
    """Over, but nobody has seen the note yet."""
    return item["status"] not in ACTIVE and item["shown"] is None


def add(items, **fields):
    used = {item["id"] for item in items}
    number = next(n for n in range(1, len(used) + 2) if n not in used)
    item = {"id": number, "uid": new_uid(), "shown": None, **fields}
    items.append(item)
    return item


def new_uid():
    return uuid.uuid4().hex


def by_uid(items, uid):
    return next((item for item in items if item["uid"] == uid), None)


def remove(items, item):
    """Forget an item and its log. Its ID is free from here on."""
    items.remove(item)
    if item["type"] == "run":
        with contextlib.suppress(FileNotFoundError):
            os.unlink(log_path(item))


def log_files():
    try:
        return [name for name in os.listdir(log_dir()) if name.endswith(".log")]
    except FileNotFoundError:
        return []


def erase():
    """Delete all our files, and the folder too unless it has something else."""
    for name in log_files():
        if name[: -len(".log")].isdigit():
            os.unlink(os.path.join(log_dir(), name))
    files = [data_path(), index_path()]
    files += [path + ".tmp" for path in files] + [os.path.join(data_dir(), "lock")]
    for path in files:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
    for folder in (log_dir(), data_dir()):
        with contextlib.suppress(OSError):
            os.rmdir(folder)


def read_log(item):
    """Return the end of a log, and whether something was left out."""
    try:
        with open(log_path(item), "rb") as file:
            size = file.seek(0, os.SEEK_END)
            file.seek(max(0, size - LOG_TAIL))
            return file.read(LOG_TAIL), size > LOG_TAIL
    except FileNotFoundError:
        return b"", False


def create_log(item):
    """Open a fresh log. Call it inside a transaction, while the ID is ours."""
    path = log_path(item)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
