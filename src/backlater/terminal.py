"""Which terminal we are in, and whether it is safe to write to it.

A terminal is saved as its tty, the session leader (gone when the terminal
closes, while the tty name gets reused) and the shell the user typed in.
"""

import os

from . import COMMAND, process

HOOK_VARIABLE = f"{COMMAND.upper()}_HOOK"


def current():
    tty = process.ps("-o", "tty=", "-p", str(os.getpid()))
    session = process.identity(os.getsid(0))
    if not tty or tty.startswith("?") or not session:
        return None
    shell = _shell_pid()
    return {
        "tty": f"/dev/{tty}",
        "session": session,
        "shell": process.identity(shell),
        "hook": os.environ.get(HOOK_VARIABLE) == f"{shell_name(shell)}:{shell}",
    }


def _shell_pid():
    """The closest interactive shell above us.

    Interactive shells give each job its own process group, scripts don't.
    So the first ancestor outside our group is the shell with the prompt.
    """
    session = os.getsid(0)
    pid = os.getpid()
    try:
        while os.getpgid(pid) == os.getpgrp():
            if pid == session:
                return session
            pid = int(process.ps("-o", "ppid=", "-p", str(pid)) or 0)
            if pid <= 1:
                return session
        return pid if os.getsid(pid) == session else session
    except OSError:
        return session


def shell_name(pid):
    # Login shells show up as "-bash"
    return os.path.basename(process.ps("-o", "comm=", "-p", str(pid))).lstrip("-")


def is_open(terminal):
    return bool(terminal) and process.is_alive(terminal["session"])


def has_hook(terminal):
    return terminal["hook"] and process.is_alive(terminal["shell"])


def is_same(one, other):
    return bool(one and other) and one["session"] == other["session"]


def at_prompt(terminal):
    """True while the shell is in the foreground, so not under vim or less."""
    shell = terminal["shell"] if process.is_alive(terminal["shell"]) else terminal["session"]
    fields = process.ps("-o", "pgid=,tpgid=,tty=", "-p", str(shell["pid"])).split()
    return len(fields) == 3 and fields[0] == fields[1] and f"/dev/{fields[2]}" == terminal["tty"]


def write(terminal, message):
    # Line editors may turn off newline translation, hence the \r
    data = f"\n{message}\n".replace("\n", "\r\n").encode(errors="replace")
    with open(os.open(terminal["tty"], os.O_WRONLY | os.O_NOCTTY), "wb") as file:
        file.write(data)
