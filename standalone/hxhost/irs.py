"""The Floor's IR slots (from 0; an IrError counts them from 1, as the pages do): import files to free slots, clear, export. Every write
is read back and compared."""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from . import irfile
from .client import FloorClient, ListEntry
from .errors import FloorError, LinkLost, in_words
from .protocol import K
from .whole import write_new

SLOTS = 128
ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class IrError(FloorError):
    """An IR job that cannot be done or did not check out. done: the (slot, name) pairs written before it."""

    def __init__(self, message: str, done: list[tuple[int, str]] | None = None):
        super().__init__(message)
        self.done = done or []


class IrLibrary:
    """IR jobs over a FloorClient."""

    def __init__(self, client: FloorClient):
        self._client = client

    def entries(self) -> dict[int, ListEntry]:
        """{slot: entry} of the slots that hold an IR."""
        return {entry.index: entry for entry in self._client.irs()}

    def import_files(self, paths: Iterable[str | Path], first: int | None = None, channel: str = "left") -> list[tuple[int, str]]:
        """STORAGE: writes the files to free slots, the lowest ones or those from `first` on; returns (slot, name)
        pairs. Nothing is written unless every file can be read and every slot is free.
        channel: of stereo files (irfile.CHANNELS)."""
        files = [converted(Path(path), channel) for path in paths]
        used = self.entries()
        if first is None:
            slots = [slot for slot in range(SLOTS) if slot not in used][:len(files)]
            if len(slots) < len(files):
                raise IrError(f"{len(files)} files and only {len(slots)} free slots")
        else:
            slots = list(range(first, first + len(files)))
            if first < 0 or first + len(files) > SLOTS:
                raise IrError(f"the slots are 1 to {SLOTS}")
            taken = [slot for slot in slots if slot in used]
            if taken:
                raise IrError(f"slot {taken[0] + 1} is used")
        done: list[tuple[int, str]] = []
        for slot, (name, samples) in zip(slots, files):
            try:
                self.write(slot, name, samples)
            except FloorError as error:
                raise IrError(f"slot {slot + 1} ({name}): {error}", done) from error
            done.append((slot, name))
        return done

    def clear(self, slot: int, word: object = None) -> None:
        """STORAGE: empties a used slot. word: the hash, as the list gives it, of the IR that is meant."""
        def still() -> None:
            if word not in (None, self._entry(slot).raw.get(K.HASH)):
                raise IrError(f"slot {slot + 1} holds something else now")
        self._client.clear_ir(slot, still)
        if slot in self.entries():
            raise IrError(f"slot {slot + 1} is still used after clearing it")

    def export(self, slot: int, folder: str | Path) -> Path:
        """The slot's IR as a WAV file in `folder`, under its own name; no file there is replaced."""
        entry = self._entry(slot)
        samples = self._client.read_ir(slot)
        if entry.raw.get(K.HASH) != irfile.digest(samples):
            raise IrError(f"slot {slot + 1}: the samples read do not match the list")
        data = irfile.wav_from_ir(samples, entry.name)
        stem = ILLEGAL.sub("_", entry.name).strip(" .") or f"IR {slot + 1}"
        return write_new(Path(folder) / f"{stem}.wav", data)

    def move(self, slot: int, to: int, folder: Path) -> None:
        """STORAGE: the IR of one slot goes to another; the one that is there, if any, comes back in exchange. Both are first
        kept as WAV files in `folder`. If it fails, both slots are put back; IrError says when that failed too."""
        entries = self.entries()
        wanted = {n: (entries[n].name, self._client.read_ir(n)) for n in (slot, to) if n in entries}
        if slot not in wanted:
            raise IrError(f"slot {slot + 1} holds no IR")
        folder.mkdir(parents=True)
        for n in wanted:
            self.export(n, folder)
        try:
            if to in wanted:
                self.clear(to, entries[to].raw.get(K.HASH))
            self.write(to, *wanted[slot])
            self.clear(slot, entries[slot].raw.get(K.HASH))
            if to in wanted:
                self.write(slot, *wanted[to])
        except FloorError as error:
            try:
                for n in (slot, to):
                    self._put_back(n, wanted.get(n))
            except FloorError as worse:
                raise IrError(f"The IRs could not be put back ({worse}). Both are kept as files in {folder}.") from error
            raise IrError(f"{error}. The IRs were put back as they were.") from error

    def replace(self, slot: int, name: str, samples: bytes, folder: Path | None = None, back: tuple | None = None) -> None:
        """STORAGE: puts an IR into a slot whatever is there, which is first kept as a WAV file in `folder`, if one is given. If it
        fails, that is put back, or `back` where the slot was empty. LinkLost is not caught: nothing can be put back then."""
        entry = self.entries().get(slot)
        there = (entry.name, self._client.read_ir(slot)) if entry else None
        if there == (name, samples):
            return
        if there and folder:
            folder.mkdir(parents=True, exist_ok=True)
            self.export(slot, folder)
        back = there or back
        try:
            if there:
                self.clear(slot, entry.raw.get(K.HASH))
            self.write(slot, name, samples)
        except LinkLost:
            raise
        except FloorError as error:
            if back is None:
                raise
            try:
                self._put_back(slot, back)
            except FloorError as worse:
                raise IrError(f"{error}; the old one could not be put back ({worse})"
                              + (f". It is kept as a file in {folder}" if there and folder else "")) from error
            raise IrError(f"{error}; the old one is there again") from error

    def _put_back(self, slot: int, wanted: tuple | None) -> None:
        entry = self.entries().get(slot)
        if entry is not None and (wanted is None or entry.name != wanted[0] or entry.raw.get(K.HASH) != irfile.digest(wanted[1])):
            self.clear(slot)
            entry = None
        if entry is None and wanted is not None:
            self.write(slot, *wanted)

    def _entry(self, slot: int) -> ListEntry:
        entry = self.entries().get(slot)
        if entry is None:
            raise IrError(f"slot {slot + 1} holds no IR")
        return entry

    def write(self, slot: int, name: str, samples: bytes) -> None:
        """STORAGE: puts an IR into a free slot and reads it back."""
        def still() -> None:
            if slot in self.entries():              # it can have been filled at the unit meanwhile
                raise IrError(f"slot {slot + 1} is used")
        self._client.write_ir(slot, name, samples, still)
        back = self._client.read_ir(slot)
        entry = self.entries().get(slot)
        if back != samples or entry is None or entry.raw.get(K.HASH) != irfile.digest(samples):
            raise IrError("what the Floor holds is not what was sent")


def _made_for(name: str, stem: str) -> bool:
    """Whether a file of an IR of this name still has the name it was made with here: by an export, out of a backup ("005 Name") or as
    the copy of slot 128. Under another one the player has renamed it."""
    own = re.escape(ILLEGAL.sub("_", name).strip(" ."))
    return bool(re.fullmatch(rf"(\d{{3}} )?{own}( \d+)?|\d{{8}}-\d{{6}} [0-9a-f]{{4}} slot 128", stem))


def converted(path: Path, channel: str) -> tuple[str, bytes]:
    """(the name, the samples) of a WAV file as a slot holds them."""
    try:
        data = path.read_bytes()
        samples, name = irfile.ir_from_wav(data, channel), irfile.name_in(data)
        return name[:irfile.NAME_LIMIT] if name and _made_for(name, path.stem) else irfile.ir_name(path), samples
    except (OSError, ValueError) as error:
        raise IrError(f"{path.name}: {in_words(error)}") from error
