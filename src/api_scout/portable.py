"""Fixed PyInstaller onedir layout. Never infer roots from cwd or argv."""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from .limits import Rejected


def frozen():
    return bool(getattr(sys, "frozen", False))


def _check(path, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise Rejected("unsafe_file")
    return info


def resources():
    exe = Path(sys.executable)
    if (not frozen() or not exe.is_absolute() or ".." in exe.parts
            or exe.name != "API Scout.exe"
            or (os.name == "nt" and not re.fullmatch("[A-Za-z]:", exe.drive))
            or getattr(sys, "_MEIPASS", None) != str(exe.parent / "_internal")):
        raise Rejected("unsafe_file")
    for folder in reversed(exe.parents):
        _check(folder, True)
    _check(exe)
    internal = exe.parent / "_internal"
    _check(internal, True)
    return internal


def data():
    folder = resources().parent / "data"
    folder.mkdir(mode=0o700, exist_ok=True)
    _check(folder, True)
    return folder


def worker():
    root = resources().parent
    path = root / "ScoutWorker.exe"
    before = _check(path)
    with path.open("rb") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise Rejected("unsafe_file")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if (digest != getattr(sys, "_scout_worker_sha256", None)
            or not os.path.samestat(before, _check(path))):
        raise Rejected("unsafe_file")
    return [str(path)], dict(cwd=str(root), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
