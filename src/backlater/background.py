"""Everything that happens after the command line has returned.

Each reminder or command has one detached process. It holds the uid of its
item and stops as soon as that uid is gone, whatever happened to the ID.
"""

import os
import subprocess
import time

from . import notify, process, store, terminal, text

# One long sleep would lose the time spent suspended, so look at the clock often
CLOCK_CHECK = 10


def myself():
    return process.identity(os.getpid())


def start_timer(uid):
    _detach(_timer, uid)


def start_command(uid, arguments):
    """Returns an error message, empty if the command was started."""
    return _detach(_command, uid, arguments)


def restart_missing():
    """Take care of items whose process is gone, usually after a reboot."""
    orphans = []
    with store.transaction() as items:
        for item in items:
            if item["status"] not in store.ACTIVE or process.is_alive(item["worker"]):
                continue
            if item["type"] == "run":
                if process.is_alive(item["child"]):
                    continue
                item["status"] = "interrupted"
            elif item["due"] <= time.time():
                item["status"] = "due"
            item["worker"] = myself()
            orphans.append(item["uid"])
    for uid in orphans:
        start_timer(uid)


def _detach(job, uid, *arguments):
    """Run job in a new session and wait until it has taken over the item.

    Until then the item belongs to us, so nobody takes it for an orphan.
    """
    reader, writer = os.pipe()
    if os.fork() == 0:
        try:
            os.setsid()
            _drop_files(keep=writer)
            job(uid, lambda message="": _report(writer, message), *arguments)
        finally:
            os._exit(0)
    os.close(writer)
    with open(reader, encoding="utf-8", errors="replace") as pipe:
        return pipe.read()


def _drop_files(keep):
    null = os.open(os.devnull, os.O_RDWR)
    for standard in (0, 1, 2):
        os.dup2(null, standard)
    os.closerange(3, keep)
    os.closerange(keep + 1, 1024)


def _report(writer, message):
    os.write(writer, message.encode(errors="replace"))
    os.close(writer)


def _update(uid, **changes):
    """Change an item, unless it was deleted or snoozed in the meantime."""
    with store.transaction() as items:
        item = store.by_uid(items, uid)
        if item:
            item.update(changes)
        return item


def _timer(uid, report):
    item = _update(uid, worker=myself())
    report()
    if not item:
        return
    os.chdir("/")  # don't keep a removable disk busy

    if item["status"] == "waiting":
        while (left := item["due"] - time.time()) > 0:
            time.sleep(min(left, CLOCK_CHECK))
        item = _update(uid, status="due")
    if item:
        _announce(item)


def _command(uid, report, arguments):
    with store.transaction() as items:
        item = store.by_uid(items, uid)
        if not item:
            return
        item["worker"] = myself()
        log = store.create_log(item)

    try:
        child = subprocess.Popen(
            arguments,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    except (OSError, ValueError) as error:
        report(getattr(error, "strerror", None) or str(error))
        return
    os.close(log)

    leader = process.identity(child.pid)
    item = _update(uid, child=leader)
    report()
    os.chdir("/")
    if not item and process.ask_to_stop(leader):
        # Deleted before its PID was saved, so stopping it is up to us
        process.make_sure_stopped(leader)
    code = child.wait()

    # Negative means killed by a signal, so there is no real exit code
    status = "finished" if code == 0 else "failed" if code > 0 else "interrupted"
    item = _update(uid, status=status, exit_code=code, ended=time.time())
    if item:
        _announce(item)


def _announce(item):
    notify.send(text.note(item, store.log_path(item)))
    if item["terminal"]:
        _print_when_possible(item["uid"], item["terminal"])


def _print_when_possible(uid, target):
    """Print the note as soon as the shell is back in the foreground.

    Gives up when the note is someone else's job: the hook's, or that of the
    next command once the terminal is closed.
    """
    delay = 0.2
    while terminal.is_open(target) and not terminal.has_hook(target):
        item = store.by_uid(store.read(), uid)
        if not item or not store.is_pending(item):
            return
        if terminal.at_prompt(target):
            _print(uid, target)
            return
        time.sleep(delay)
        delay = min(delay * 2, 2)


def _print(uid, target):
    for item, log in claim(lambda item: item["uid"] == uid):
        try:
            terminal.write(target, text.full_note(item, store.log_path(item), log, color=True))
        except OSError:
            _update(uid, shown=None)


def claim(wanted):
    """Mark pending notes as shown and return them with their logs.

    Marking comes before printing: whoever gets a note here is the only one.
    """
    with store.transaction() as items:
        notes = [item for item in items if store.is_pending(item) and wanted(item)]
        for item in notes:
            item["shown"] = time.time()
        # Read the logs before letting go, or the ID could be someone else's
        return [(item, store.read_log(item)) for item in notes]
