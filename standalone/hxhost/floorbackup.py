"""A backup of the whole Floor, read from it and written as HX Edit's .hxb. Nothing on the Floor is written."""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Optional
from uuid import uuid4

from . import favfile, hxbackup, irfile
from .client import FloorClient
from .errors import FloorError, FolderClosed, LinkLost
from .floorjobs import FloorJobs
from .hxfiles import PRESETS, FilePreset, FileProblem, FileSetlist
from .preset import PresetError
from .presetstore import WAIT, PresetStore, damaged, where
from .protocol import K
from .tone import ToneError

log = logging.getLogger(__name__)


class Stopped(Exception):
    """The user asked to stop."""


@dataclass
class Taken:
    """backup, and what is not in it: places and slots that could not be read or written as a file. (Damaged presets are in it, as bytes.)"""
    backup: hxbackup.Backup
    presets: list = field(default_factory=list)             # (setlist, number)
    irs: list = field(default_factory=list)                 # slots from 0
    favourites: int = 0
    odd: list = field(default_factory=list)                 # (setlist, number): whole presets no file of HX Edit can hold; in it as bytes too


class FloorReader:
    """told(text): a line about how far it is. check(): raises Stopped."""

    def __init__(self, client: Callable[[], FloorClient], jobs: FloorJobs, catalog: Any, store: PresetStore,
                 told: Callable[[str], None] = lambda text: None, check: Callable[[], None] = lambda: None):
        self._client, self._jobs, self._catalog, self._store, self._told, self._check = client, jobs, catalog, store, told, check

    def setlist(self, number: int, name: str, left_out: list, odd: Optional[list] = None) -> FileSetlist:
        """odd: for a backup, which keeps the bytes of a preset that cannot be written as a file; else that one is left out."""
        found, bad, names = [], {}, self._store.names(number)
        for place in range(PRESETS):
            self._check()
            preset = None
            try:
                held = self._store.read(number, place, names)
                if held and damaged(held.blob):
                    bad[place] = held.name, held.blob
                elif held:
                    preset = FilePreset.of(held.name, held.blob, self._catalog)
            except LinkLost:
                raise
            except (FloorError, PresetError) as error:
                log.warning("preset %d:%d is not written as a file: %s", number, place, error)
                if odd is not None and isinstance(error, ToneError):
                    bad[place] = held.name, held.blob
                    odd.append((number, place))
                else:
                    left_out.append((number, place))
            found.append(preset)
        return FileSetlist(name, tuple(found), bad)

    def setlist_names(self) -> list[str]:
        with self._jobs.turn(WAIT):
            return [entry.name for entry in self._client().setlists()]

    def everything(self) -> Taken:
        names, left_out, bad, odd = self.setlist_names(), [], [], []
        setlists = []
        for number, name in enumerate(names):
            self._told(f"Reading {name} ({number + 1} of {len(names)}) ...")
            setlists.append(self.setlist(number, name, left_out, odd))
        self._told("Reading the IRs ...")
        irs = self.irs(bad)
        with self._jobs.turn(WAIT):
            settings, favourites = self._client().all_settings(), self._client().favourites()
            favourites = [self._favourite(entry) for entry in favourites]
        named = hxbackup.settings_file(lambda group, number: settings.get(group, {}).get(number))
        return Taken(hxbackup.Backup(tuple(setlists), irs, named, tuple(favourites), int(time.time())),
                     left_out, bad, len(favourites), odd)

    def irs(self, bad: list) -> dict:
        found = {}
        with self._jobs.turn(WAIT):
            entries = self._client().irs()
        for entry in entries:
            self._check()
            try:
                with self._jobs.irs(WAIT):
                    samples = self._client().read_ir(entry.index)
                if entry.raw.get(K.HASH) != irfile.digest(samples):
                    raise FloorError("the samples do not match the list")
                found[entry.index] = (entry.name, samples)
            except LinkLost:
                raise
            except FloorError:
                bad.append(entry.index)
        return found

    def _favourite(self, entry: Any) -> dict:
        return favfile.entry(entry.name, self._client().read_favourite(entry.index), self._catalog)


def _new_part(path: Path) -> BinaryIO:
    """A new file beside path, open; its name is a short one, for a path that Windows just takes. (tempfile tries name after name without end in a folder where Windows lets no file be made.)"""
    try:
        return path.with_name(f"{uuid4().hex[:8]}.part").open("xb")
    except PermissionError as error:
        raise FolderClosed(*error.args) from error


def write_file(path: Path, data: bytes, check: Callable[[bytes], None] = lambda there: None) -> None:
    """The whole file or, on a failure, what was there before. check(its bytes as read back) raises before the older file goes."""
    path = Path(path)
    file = _new_part(path)
    part = Path(file.name)
    try:
        with file:
            file.write(data)
        check(part.read_bytes())
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def try_place(path: Path) -> None:
    """Before a long reading: OSError when write_file could not put a file there."""
    path = Path(path)
    with _new_part(path) as file:
        pass
    Path(file.name).unlink()
    if path.exists():
        with path.open("r+b"):
            pass


def save_backup(path: Path, backup: hxbackup.Backup) -> None:
    """Written, read back from the disk and compared, and only then put in the place of an older file."""
    def check(there: bytes) -> None:
        found = hxbackup.read(there)
        if found != backup:
            raise FileProblem(f"No backup was made: the file would not hold what the Floor holds at {_differs(backup, found)}.")
    write_file(path, hxbackup.write(backup), check)


def _differs(one: hxbackup.Backup, other: hxbackup.Backup) -> str:
    """The first thing that is another, in words."""
    names = tuple(setlist.name for setlist in one.setlists)
    if names != tuple(setlist.name for setlist in other.setlists):
        return "the names of the setlists"
    for setlist, (ours, theirs) in enumerate(zip(one.setlists, other.setlists)):
        for number in range(PRESETS):
            if ours.presets[number] != theirs.presets[number] or ours.damaged.get(number) != theirs.damaged.get(number):
                return where((setlist, number), names)
    if slots := [slot for slot in sorted({*one.irs, *other.irs}) if one.irs.get(slot) != other.irs.get(slot)]:
        return f"IR slot {slots[0] + 1}"
    return "the settings" if one.settings != other.settings else "the favourites" if one.favourites != other.favourites else "the user defaults"
