"""How later was installed, and how to remove it."""

import os
import shlex
import shutil
import subprocess
import sys

PACKAGE = "backlater"


def remove():
    """Uninstall the package if pipx put it there, or say how to do it."""
    if os.path.exists(os.path.join(sys.prefix, "pipx_metadata.json")):
        # The name of the folder, since "pipx install --suffix" changes it
        command = ["pipx", "uninstall", os.path.basename(sys.prefix)]
        if shutil.which("pipx") and subprocess.run(command).returncode == 0:
            return
        print(f"To remove the program too, run:\n  {shlex.join(command)}")
        return

    program = os.path.abspath(sys.argv[0])
    clone = os.path.dirname(os.path.realpath(program))
    if not os.path.isdir(os.path.join(clone, "src", PACKAGE)):
        print(f"To remove the program too, uninstall {PACKAGE} with the tool you installed it with.")
        return
    # Never delete a clone ourselves, there could be someone's work in it
    print("To remove the program too, delete:")
    if os.path.islink(program):
        print(f"  {shlex.quote(program)}")
    print(f"  {shlex.quote(clone)}")
