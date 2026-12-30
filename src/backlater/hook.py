"""The optional shell hook with tab completion, and the advice to install it."""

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

# File names are the default completion, and we turn it off except after "run".
# The bash 3.2 of macOS has no compopt, there it just stays on.
#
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
_{name}_complete() {{
    local words=""
    COMPREPLY=()
    if (( COMP_CWORD == 1 )); then
        words="{commands}"
    elif [[ ${{COMP_WORDS[1]}} == run ]]; then
        return
    elif (( COMP_CWORD == 2 )); then
        case ${{COMP_WORDS[1]}} in
            delete|snooze) words=$({program} hook complete "${{COMP_WORDS[1]}}" 2>/dev/null) ;;
            hook) words="{shells}" ;;
        esac
    fi
    compopt +o default 2>/dev/null
    COMPREPLY=($(compgen -W "$words" -- "${{COMP_WORDS[COMP_CWORD]}}"))
}}
complete -o default -F _{name}_complete {name}
"""

# Without compinit there is no compdef, and no completion to add to.
ZSH = CHECK + """\
autoload -Uz add-zsh-hook
add-zsh-hook precmd _{name}_prompt
_{name}_complete() {{
    if (( CURRENT == 2 )); then
        compadd -- {commands}
    elif [[ $words[2] == run ]]; then
        _files
    elif (( CURRENT == 3 )); then
        case $words[2] in
            delete|snooze) compadd -- ${{(f)"$({program} hook complete $words[2] 2>/dev/null)"}} ;;
            hook) compadd -- {shells} ;;
        esac
    fi
}}
if (( $+functions[compdef] )); then
    compdef _{name}_complete {name}
fi
"""

SHELLS = {"bash": BASH, "zsh": ZSH}


def code(shell, commands):
    return SHELLS[shell].format(
        name=COMMAND,
        variable=f"{COMMAND.upper()}_HOOK",
        shell=shell,
        session=os.getsid(0),
        index=shlex.quote(store.index_path()),
        program=shlex.quote(_program()),
        commands=" ".join(commands),
        shells=" ".join(SHELLS),
    )


def advice(shell):
    """One step at a time: first add the hook, then load it."""
    if shell not in SHELLS:
        return "Note: messages may appear while you are typing."

    path = _startup_file(shell)
    shown = path if path.startswith("~") else shlex.quote(path)
    command = _shortest_command()
    # Says nothing if the command is gone, so a leftover line does no harm
    line = f'command -v {command} >/dev/null && eval "$({command} hook {shell})"'

    installed = _installed_commands(shell, path)
    if not installed:
        return (
            "Tip: messages may appear while you are typing. To avoid it, run:\n"
            f"  echo {shlex.quote(line)} >> {shown}"
        )
    if any(map(shutil.which, installed)):
        return f"Shell hook not loaded in this terminal yet. Run:\n  source {shown}"
    return (
        f"The shell hook in {shown} points to a missing file: {clean(installed[-1])}\n"
        "Replace that line with:\n"
        f"  {line}"
    )


def installed_in():
    """The startup files that load the hook."""
    return [path for shell in SHELLS if _installed_commands(shell, path := _startup_file(shell))]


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
