"""The optional shell hook, and the advice to install it."""

import os
import re
import shlex
import shutil
import sys

from . import COMMAND, store
from .text import clean

# No comments in the shell code: interactive zsh would try to run them.
# If the terminal a note belongs to is gone, any other can show it.
CHECK = """\
export {variable}="{shell}:$$"
_{name}_prompt() {{
    local code=$? owner
    if [[ -s {index} && -x {program} ]]; then
        while read -r owner; do
            if [[ $owner == {session} || $owner == - ]] || ! kill -0 "$owner" 2>/dev/null; then
                {program} hook check
                break
            fi
        done < {index}
    fi
    return $code
}}
"""

# We go last, so other prompt commands still see the real $?.
# Nested shells can inherit PROMPT_COMMAND but not our function. The variable
# is empty there, so they run ":" instead of complaining at every prompt.
BASH = CHECK + """\
_{name}_hook=_{name}_prompt
if [[ "${{PROMPT_COMMAND[*]-}}" != *_{name}_hook* ]]; then
    if [[ "$(declare -p PROMPT_COMMAND 2>/dev/null)" == "declare -a"* ]]; then
        PROMPT_COMMAND+=('${{_{name}_hook-:}}')
    else
        PROMPT_COMMAND+=${{PROMPT_COMMAND:+$'\\n'}}'${{_{name}_hook-:}}'
    fi
fi
"""

ZSH = CHECK + """\
autoload -Uz add-zsh-hook
add-zsh-hook precmd _{name}_prompt
"""

SHELLS = {"bash": BASH, "zsh": ZSH}


def code(shell):
    return SHELLS[shell].format(
        name=COMMAND,
        variable=f"{COMMAND.upper()}_HOOK",
        shell=shell,
        session=os.getsid(0),
        index=shlex.quote(store.index_path()),
        program=shlex.quote(_program()),
    )


def advice(shell):
    lines = [
        "Shell hook not active. Notes will be printed directly in this terminal",
        "and may appear in the middle of a line you are typing.",
    ]
    if shell not in SHELLS:
        return "\n".join(lines)

    path = _startup_file(shell)
    shown = path if path.startswith("~") else shlex.quote(path)
    command = _shortest_command()
    # Says nothing if the command is gone, so a leftover line does no harm
    line = f'command -v {command} >/dev/null && eval "$({command} hook {shell})"'

    installed = _installed_commands(shell, path)
    if not installed:
        lines += [
            "To have them wait until you next press Enter, run:",
            f"  echo {shlex.quote(line)} >> {shown}",
            "It works in new terminals. To use it in this one too, also run:",
            f"  source {shown}",
        ]
    elif any(map(shutil.which, installed)):
        lines += [
            f"The hook is in {shown}, but this terminal has not loaded it yet.",
            "Open a new terminal, or run:",
            f"  source {shown}",
        ]
    else:
        lines += [
            f"The hook in {shown} points to a file that is not there anymore:",
            f"  {clean(installed[-1])}",
            "Replace that line with this one, then open a new terminal:",
            f"  {line}",
        ]
    return "\n".join(lines)


def _installed_commands(shell, path):
    """What the startup file calls to load the hook, usually one or nothing."""
    call = re.compile(rf"^[^#\n]*\$\(([^()\n]*\b{COMMAND}['\"]?) hook {shell}\b", re.MULTILINE)
    try:
        with open(os.path.expanduser(path), errors="replace") as file:
            found = call.findall(file.read())
        return [os.path.expandvars(os.path.expanduser(shlex.split(command)[0])) for command in found]
    except (OSError, ValueError):
        return []


def _program():
    return os.path.abspath(sys.argv[0])


def _shortest_command():
    found = shutil.which(COMMAND)
    if found and os.path.realpath(found) == os.path.realpath(_program()):
        return COMMAND
    return shlex.quote(_program())


def _startup_file(shell):
    folder = os.environ.get("ZDOTDIR") if shell == "zsh" else None
    return os.path.join(folder or "~", f".{shell}rc")
