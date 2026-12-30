"""A file put in the place of an older one, so that there is never half a file."""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

PATIENCE = 2.0                                          # seconds


def put_in_place(part: Path, target: Path) -> None:
    """os.replace, which Windows refuses while somebody (a reader here, a virus scanner, a backup) has the older file open."""
    patiently(lambda: os.replace(part, target))


def write_new(path: Path, data: bytes) -> Path:
    """The file, under this name or with a number behind it: none that is there is replaced."""
    number, found = 1, path
    while True:
        try:
            with found.open("xb") as file:
                file.write(data)
            return found
        except FileExistsError:
            number += 1
            found = path.with_name(f"{path.stem} {number}{path.suffix}")


def patiently(write: Callable[[], Any]) -> Any:
    """What write returns; it is called again while Windows refuses it."""
    end = time.monotonic() + PATIENCE
    while True:
        try:
            return write()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.02)
