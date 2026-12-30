"""One function per command. They all get the arguments as a list."""

import os
import shlex
import sys
import time
from typing import Callable, NamedTuple

from . import COMMAND, LaterError, background, hook, package, process, store, terminal, text


class Command(NamedTuple):
    function: Callable
    usage: str
    summary: str


REMINDER_USAGE = '"check deploy" in 20m'


def remind(arguments):
    message, duration = arguments
    seconds = text.parse_duration(duration)
    if not text.clean(message).strip():
        raise LaterError("the reminder is empty")

    here = terminal.current()
    with store.transaction() as items:
        item = store.add(
            items,
            type="reminder",
            status="waiting",
            text=message,
            due=time.time() + seconds,
            terminal=here,
            worker=background.myself(),
        )
    background.start_timer(item["uid"])
    print(f"[{item['id']}] {text.clean(message)}, in {text.format_duration(seconds)}")
    advise_hook(here)


def run(arguments):
    if not arguments:
        raise usage_error("run")
    # A single argument can be a whole shell line, so sh gets it.
    # With more, joining them would break the quoting.
    single = len(arguments) == 1
    label = arguments[0] if single else shlex.join(arguments)

    here = terminal.current()
    with store.transaction() as items:
        item = store.add(
            items,
            type="run",
            status="running",
            text=label,
            started=time.time(),
            ended=None,
            exit_code=None,
            terminal=here,
            worker=background.myself(),
            child=None,
        )
    error = background.start_command(item["uid"], ["/bin/sh", "-c", label] if single else arguments)
    if error:
        forget([item["uid"]])
        raise LaterError(f"cannot run {text.clean(arguments[0])}: {error}")
    print(f"[{item['id']}] {text.clean(label)} started, log: {text.short_path(store.log_path(item))}")
    advise_hook(here)


def advise_hook(here):
    if here and not here["hook"]:
        shell = terminal.shell_name(here["shell"]["pid"])
        print(f"\n{hook.advice(shell)}", file=sys.stderr)


def show_list(arguments):
    expect_none("list", arguments)
    print_table(listed(store.read()), "Nothing waiting or running.")


def show_expired(arguments):
    expect_none("expired", arguments)
    print_table(expired(store.read()), "Nothing expired.")


def show_status(arguments):
    expect_none("status", arguments)
    items = store.read()
    active = [item for item in items if item["status"] in store.ACTIVE]
    over = [item for item in items if item["status"] not in store.ACTIVE]
    # Active items go last: a long history would push them off the screen
    print_table(over, "Nothing expired.", title="Expired")
    print(f"\nLog files: {len(store.log_files())}\n")
    print_table(active, "Nothing in progress.", title="In progress")


def listed(items):
    return [item for item in items if item["shown"] is None]


def expired(items):
    return [item for item in items if item["shown"] is not None]


def print_table(items, empty, title=None):
    if not items:
        print(empty)
        return
    if title:
        print(f"{title}:")
    print(text.table(items, color=sys.stdout.isatty()))


def snooze(arguments):
    if len(arguments) != 2:
        raise usage_error("snooze")
    seconds = text.parse_duration(arguments[1])
    here = terminal.current()
    with store.transaction() as items:
        item = find(items, arguments[0])
        if item["type"] != "reminder":
            raise LaterError(f"{item['id']} is a command, only reminders can be snoozed")
        process.kill(item["worker"])
        # New uid, so the old timer finds nothing if it wakes up anyway
        item.update(
            uid=store.new_uid(),
            status="waiting",
            shown=None,
            due=time.time() + seconds,
            terminal=here,
            worker=background.myself(),
        )
    background.start_timer(item["uid"])
    print(f"[{item['id']}] {text.clean(item['text'])}, in {text.format_duration(seconds)}")


def delete(arguments):
    if len(arguments) != 1:
        raise usage_error("delete")
    if arguments[0] == "--all":
        delete_all()
        return
    item = find(store.read(), arguments[0])
    forget([item["uid"]])
    print(f"[{item['id']}] {text.clean(item['text'])} deleted")


def delete_all():
    active = [item for item in store.read() if item["status"] in store.ACTIVE]
    if not active:
        print("Nothing to delete.")
        return
    running = count_running(active)
    if running:
        confirm(f"This will stop {running}.")
    # Not whatever was started while we waited for the answer
    forget([item["uid"] for item in active])
    print(f"{len(active)} deleted.")


def count_running(items):
    """Like "2 running commands", or None if there are none."""
    count = sum(item["status"] == "running" for item in items)
    if count:
        return "1 running command" if count == 1 else f"{count} running commands"


def confirm(warning):
    try:
        answer = input(f"{warning} Continue? [y/N] ")
    except EOFError:
        print()
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise LaterError("nothing deleted")


def forget(uids):
    """Remove items and stop whatever is working on them."""
    stopping = []
    with store.transaction() as items:
        for item in [item for item in items if item["uid"] in uids]:
            if item["type"] == "reminder":
                process.kill(item["worker"])
            elif process.ask_to_stop(item["child"]):
                stopping.append(item["child"])
            store.remove(items, item)
    if not all([process.make_sure_stopped(leader) for leader in stopping]):
        raise LaterError("deleted, but some processes could not be stopped")


def clean(arguments):
    expect_none("clean", arguments)
    # Keep notes we printed a moment ago, nobody has read their log yet
    removed = remove_shown_before(STARTED)
    print(f"{removed} removed." if removed else "Nothing to clean.")


def remove_shown_before(moment):
    with store.transaction() as items:
        old = [item for item in items if item["shown"] is not None and item["shown"] < moment]
        for item in old:
            store.remove(items, item)
    return len(old)


def uninstall(arguments):
    expect_none("uninstall", arguments)
    running = count_running(store.read())
    stopping = f" and stop {running}" if running else ""
    confirm(f"This will delete all reminders and logs{stopping}.")

    # Read again, something may have started or ended in the meantime
    items = store.read()
    forget([item["uid"] for item in items if item["status"] in store.ACTIVE])
    # A process still at work would create the data folder again
    for worker in [item["worker"] for item in items]:
        if process.ask_to_stop(worker):
            process.make_sure_stopped(worker)
    store.erase()
    print("Reminders and logs deleted.")
    for path in hook.installed_in():
        print(f"You can also remove the '{COMMAND} hook' line from {path}")
    sys.stdout.flush()
    package.remove()


def show_hook(arguments):
    # The hook calls "check", and main() has already done it by now
    if arguments == ["check"]:
        return
    if len(arguments) == 2 and arguments[0] == "complete":
        print(*completions(arguments[1]), sep="\n")
        return
    if len(arguments) != 1 or arguments[0] not in hook.SHELLS:
        raise usage_error("hook")
    print(hook.code(arguments[0], COMMANDS), end="")


def completions(name):
    """What can follow a command that takes an ID, for the Tab key."""
    items = store.read()
    if name == "snooze":
        return [item["id"] for item in items if item["type"] == "reminder"]
    if name == "delete":
        return [item["id"] for item in items] + ["--all"]
    return []


def show_help(arguments):
    expect_none("help", arguments)
    rows = [(REMINDER_USAGE, "create a reminder")]
    rows += [(command.usage, command.summary) for command in COMMANDS.values()]
    width = max(len(usage) for usage, _ in rows)
    print("Reminders and long commands, back in your terminal when it is time.\n")
    for usage, summary in rows:
        print(f"  {COMMAND} {usage.ljust(width)}  {summary}")
    print("\nDurations look like 30s, 20m, 2h, 1d or 1h30m.")
    print(f"Quote commands that use && | ; or >, like: {COMMAND} run 'make && make test'")


# To add a command, write its function and list it here. Help is built from this.
COMMANDS = {
    "run": Command(run, "run ./backup.sh", "run a command in the background"),
    "list": Command(show_list, "list", "show what is waiting or running"),
    "expired": Command(show_expired, "expired", "show past notes and finished commands"),
    "status": Command(show_status, "status", "show everything, and how many logs there are"),
    "snooze": Command(snooze, "snooze 3 10m", "show reminder 3 again in 10 minutes"),
    "delete": Command(delete, "delete 3 | --all", "delete a reminder or stop a command"),
    "clean": Command(clean, "clean", "remove expired notes and their logs"),
    "hook": Command(show_hook, "hook bash | zsh", "print the optional shell hook, with completion"),
    "uninstall": Command(uninstall, "uninstall", f"delete all data and remove {COMMAND}"),
    "help": Command(show_help, "help", "show this help"),
}

# Still useful when the data file is broken
WITHOUT_DATA = ("help", "hook")

STARTED = time.time()
KEEP_EXPIRED = 7 * 86400


def usage_error(name):
    return LaterError(f"usage: {COMMAND} {COMMANDS[name].usage}")


def expect_none(name, arguments):
    if arguments:
        raise usage_error(name)


def find(items, number):
    for item in items:
        if str(item["id"]) == number:
            return item
    raise LaterError(f"no item with ID {text.clean(number)}")


def check():
    """Restart lost timers, drop old notes and show the ones that belong here."""
    if not os.path.exists(store.data_path()):
        return
    background.restart_missing()
    remove_shown_before(time.time() - KEEP_EXPIRED)
    if not sys.stderr.isatty() or not any(map(store.is_pending, store.read())):
        return
    here = terminal.current()
    notes = background.claim(
        lambda item: terminal.is_same(item["terminal"], here) or not terminal.is_open(item["terminal"])
    )
    for item, log in notes:
        print(text.full_note(item, store.log_path(item), log, color=True), file=sys.stderr)


def dispatch(arguments):
    name = arguments[0] if arguments else "help"
    if name in COMMANDS:
        COMMANDS[name].function(arguments[1:])
    elif len(arguments) == 3 and arguments[1] == "in":
        remind([name, arguments[2]])
    elif len(arguments) == 2 and text.DURATION.fullmatch(arguments[1]):
        remind(arguments)
    else:
        raise LaterError(f"unknown command '{text.clean(name)}', try '{COMMAND} help'")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    arguments = sys.argv[1:]
    status = 0
    try:
        try:
            check()
        except LaterError as error:
            if arguments and arguments[0] not in WITHOUT_DATA:
                raise
            status = fail(error)
        dispatch(arguments)
        sys.stdout.flush()
    except LaterError as error:
        status = fail(error)
    except BrokenPipeError:
        # Nobody is reading anymore, as in "later list | head -1"
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        status = 1
    except OSError as error:
        status = fail(f"{error.filename}: {error.strerror}" if error.filename else error)
    except KeyboardInterrupt:
        status = 130
    return status


def fail(message):
    print(f"{COMMAND}: {message}", file=sys.stderr)
    return 1
