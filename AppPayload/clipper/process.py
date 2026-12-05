"""Subprocess options shared by the console and Windows desktop entry points."""
import os
import subprocess
from subprocess import DEVNULL, PIPE, STDOUT, SubprocessError, TimeoutExpired

_HIDE_CONSOLE = (
    subprocess.CREATE_NO_WINDOW if os.name == "nt" and os.environ.get("CLIPPER_DESKTOP") == "1" else 0
)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BELOW_NORMAL_PRIORITY_CLASS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


class Popen(subprocess.Popen):
    def __init__(self, *args, creationflags=0, **kwargs):
        super().__init__(*args, creationflags=creationflags | _HIDE_CONSOLE, **kwargs)


def run(*args, creationflags=0, **kwargs):
    return subprocess.run(*args, creationflags=creationflags | _HIDE_CONSOLE, **kwargs)
