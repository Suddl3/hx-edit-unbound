"""Copies of stored presets and favourites, made on this PC before the editor writes over them."""
from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from pathlib import Path


class Kept:
    """One file for each: when, the place, the name; in it the preset as the Floor had it, or the favourite as an export makes it."""

    def __init__(self, folder: Path, now: Callable[[], time.struct_time] = time.localtime):
        self.folder, self._now = folder, now

    def keep(self, setlist: int, number: int, name: str, blob: bytes) -> Path:
        """Returns once the file is on the disk; OSError when it is not."""
        return self._put(f"{setlist}_{number:03d} {_word(name)}", ".bin", blob)

    def keep_favourite(self, number: int, name: str, data: bytes) -> Path:
        """data: a .fav. number: from 0; the file has it from 1, as the pages. As keep()."""
        return self._put(f"{number + 1:03d} {_word(name)}", ".fav", data)

    def _put(self, what: str, kind: str, blob: bytes) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        start = f"{time.strftime('%Y%m%d-%H%M%S', self._now())} {what}"
        for more in ("", *(f" ({n})" for n in range(2, 1000))):
            path = self.folder / f"{start}{more}{kind}"
            try:
                with open(path, "xb") as file:
                    file.write(blob)
                    file.flush()
                    os.fsync(file.fileno())
            except FileExistsError:
                continue
            if path.read_bytes() != blob:
                raise OSError("the copy is not what was written")
            return path
        raise OSError("no free name for the copy")


def _word(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]|[^\x20-\x7e]', "_", name).strip(" .") or "no name"
