"""The note of a preview on the disk: written before the Floor is changed, taken away when everything is back. While it is there the
Floor may hold a preview, whatever became of the program that made it."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)
FILE = "preview.json"


@dataclass(frozen=True)
class HeldIr:
    """An IR a slot held. file: the copy of it on this PC."""
    name: str
    hash: str
    file: str


@dataclass(frozen=True)
class Note:
    """setlist, number: of the preset (from 0). original: the slot its block played, from 1. hash: of the preview.
    held: what the preview slot held, None for nothing."""
    setlist: int
    number: int
    original: int
    name: str
    hash: str
    held: Optional[HeldIr] = None


class NoteFile:
    def __init__(self, folder: Path):
        self.path = Path(folder) / FILE

    def write(self, note: Note) -> None:
        """Returns once it is on the disk; OSError when it is not."""
        write_through(self.path, json.dumps({"version": 1, **asdict(note)}, indent=1).encode())
        if self.read() != note:
            raise OSError("the note of the preview is not what was written")

    def read(self) -> Optional[Note]:
        """None: there is none. ValueError: there is one that cannot be read."""
        try:
            found = json.loads(self.path.read_bytes())
        except FileNotFoundError:
            return None
        try:
            if found.pop("version") != 1:
                raise ValueError("another version")
            held = found.pop("held")
            note = Note(**found, held=HeldIr(**held) if held else None)
            if not all(type(n) is int for n in (note.setlist, note.number, note.original)) or not 1 <= note.original < 128:
                raise ValueError("no such place")
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"the note of a preview: {error}") from error
        return note

    def remove(self) -> None:
        self.path.unlink(missing_ok=True)


def write_through(path: Path, data: bytes) -> None:
    """The whole file, on the disk itself when this returns, or what was there before."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with open(part, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    os.replace(part, path)
