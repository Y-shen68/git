"""Run pip with a sandbox-friendly tempfile.mkdtemp.

Python 3.13's tempfile.mkdtemp on Windows creates directories with restrictive
ACLs that the DSH sandbox token cannot write into. pip relies on mkdtemp for
its unpack/build directories, so replace it with a plain os.mkdir version.
Usage:  python tools/pip_run.py install --python .venv/Scripts/python.exe ...
"""
from __future__ import annotations

import os
import sys
import tempfile
import uuid


def _mkdtemp(suffix=None, prefix=None, dir=None):
    suffix = suffix or ""
    prefix = prefix or "tmp"
    dir = dir or tempfile.gettempdir()
    for _ in range(100):
        path = os.path.join(dir, prefix + uuid.uuid4().hex[:8] + suffix)
        try:
            os.mkdir(path)
            return path
        except FileExistsError:
            continue
    raise FileExistsError("could not create temp directory")


tempfile.mkdtemp = _mkdtemp  # type: ignore[assignment]

from pip._internal.cli.main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
