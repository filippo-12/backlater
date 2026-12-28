# The command name. Paths, variables and messages are all built from it.
# When renaming, also change pyproject.toml and the launcher file.
COMMAND = "later"


class LaterError(Exception):
    """A problem worth a one-line message instead of a traceback."""
