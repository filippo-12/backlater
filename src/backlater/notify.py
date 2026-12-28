"""Desktop notifications. If one can't be sent, nobody gets to hear about it."""

import contextlib
import shutil
import subprocess

from . import COMMAND


def notify_send(message):
    if shutil.which("notify-send"):
        # Sent as the title, since some desktops read the body as markup
        _run(["notify-send", f"--app-name={COMMAND}", "--", message])


def osascript(message):
    if shutil.which("osascript"):
        script = f'on run argv\ndisplay notification (item 1 of argv) with title "{COMMAND}"\nend run'
        _run(["osascript", "-e", script, message])


# To add a method, write a function like the ones above and list it here.
# It gets called on every system, so it has to check that it can work.
METHODS = [notify_send, osascript]


def send(message):
    for method in METHODS:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            method(message)


def _run(command):
    subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
