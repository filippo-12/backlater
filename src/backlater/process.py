"""Recognising and stopping processes.

PIDs get reused, so a saved process is always a pid plus its start time.
"""

import contextlib
import os
import signal
import subprocess
import time

GRACE = 3  # seconds between asking and killing


def ps(*arguments):
    """Output of ps, or an empty string when it has nothing to say."""
    try:
        result = subprocess.run(
            ["ps", *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C"},
        )
    except OSError:
        return ""
    return result.stdout.decode(errors="replace").strip()


def _state_and_start(pid):
    if os.path.isdir("/proc/self"):
        # Start times from ps can be off by a second between two calls.
        # Ticks since boot are exact, but only mean something within one boot.
        try:
            with open(f"/proc/{pid}/stat", "rb") as file:
                fields = file.read().rpartition(b")")[2].split()
            with open("/proc/sys/kernel/random/boot_id") as file:
                boot = file.read().strip()
        except OSError:
            return None
        return fields[0].decode(), f"{boot}/{int(fields[19])}"
    state, _, start = ps("-o", "stat=,lstart=", "-p", str(pid)).partition(" ")
    return (state, start.strip()) if start else None


def identity(pid):
    found = _state_and_start(pid)
    return {"pid": pid, "start": found[1]} if found else None


def is_alive(saved):
    if not saved:
        return False
    found = _state_and_start(saved["pid"])
    return bool(found) and found[1] == saved["start"] and not found[0].startswith("Z")


def kill(saved):
    if is_alive(saved):
        _send([saved["pid"]], signal.SIGTERM)


def ask_to_stop(leader):
    """Send SIGTERM to a command and its children. True if it was running."""
    if not is_alive(leader):
        return False
    _send(_family(leader["pid"]), signal.SIGTERM)
    return True


def make_sure_stopped(leader):
    """Wait for a command that was asked to stop, then kill what is left.

    Returns False if something survives, like a child running as root.
    """
    deadline = time.monotonic() + GRACE
    # The leader may already be gone, but its PID can't be reused while
    # any process is still in its session.
    while _family(leader["pid"]):
        if time.monotonic() > deadline:
            _send(_family(leader["pid"]), signal.SIGKILL)
        if time.monotonic() > deadline + 1:
            return False
        time.sleep(0.05)
    return True


def _family(leader):
    """PIDs in the session or group of leader.

    Tools like timeout move to a group of their own, so the group alone
    isn't enough. On macOS ps can't show sessions and only the group matches.
    """
    found = []
    for line in ps("-A", "-o", "pid=,pgid=,sess=,stat=").splitlines():
        pid, group, session, state = line.split(None, 3)
        if str(leader) in (group, session) and not state.startswith("Z"):
            found.append(int(pid))
    return found


def _send(pids, number):
    for pid in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, number)
