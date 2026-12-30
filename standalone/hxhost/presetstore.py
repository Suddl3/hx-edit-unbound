"""The Floor's stored presets, one place at a time: read, compared and written with a look at what was stored."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Optional

from .client import FloorClient
from .errors import FloorError
from .floorjobs import FloorJobs
from .hxfiles import FilePreset
from .placeword import place_word
from .preset import Preset, PresetError

Spot = tuple                                                # (setlist, number), both from 0
LONGEST_NAME = 16                                           # of a preset, as the Floor's own name entry gives
WAIT = 30.0                                                 # s for another long job to give way
# What the Floor makes anew from a switch's block, and which block was selected last: no part of what is compared.
DERIVED = frozenset(("@fs_label", "@fs_ledcolor", "@cursor_dsp", "@cursor_group", "@cursor_path", "@cursor_position"))


class NotStored(FloorError):
    """A place does not hold what was sent, or no longer what it held when it was looked at."""


class _There(Exception):
    """The place holds what was to be written."""


@dataclass(frozen=True)
class Held:
    """What a place holds."""
    name: str
    blob: bytes


class PresetStore:
    """client(): the connected FloorClient. catalog: catalog.Catalog, or what has its models now."""

    def __init__(self, client: Callable[[], FloorClient], jobs: FloorJobs, catalog: Any):
        self._client, self._jobs, self._catalog = client, jobs, catalog

    def names(self, setlist: int) -> dict[int, str]:
        with self._jobs.turn(WAIT):
            return {entry.index: entry.name for entry in self._client().preset_names(setlist)}

    def read(self, setlist: int, number: int, names: dict[int, str]) -> Optional[Held]:
        """None for an empty place. names: names(setlist)."""
        with self._jobs.turn(WAIT):                         # (not between the messages of an IR job)
            blob = self._client().read_stored_preset(setlist, number, names.get(number, ""))
        return None if blob is None else Held(names.get(number, ""), blob)

    def read_all(self, spots: Iterable[Spot]) -> dict[Spot, Optional[Held]]:
        names: dict[int, dict] = {}
        return {spot: self.read(*spot, names.get(spot[0]) or names.setdefault(spot[0], self.names(spot[0]))) for spot in spots}

    def write(self, spot: Spot, new: Held, was: Optional[Held]) -> None:
        """WRITES STORAGE, only while the place still holds `was`. NotStored when it does not, or when it then holds anything else than
        `new`. A place that holds it already is left as it is."""
        def still() -> None:
            now = self._held(spot)
            if self.same(now, new):
                raise _There
            if not self.same(now, was):
                raise NotStored("it was changed in the meantime")
        try:
            with self._jobs.irs(WAIT):
                self._client().write_stored_preset(*spot, new.name, new.blob, still)
        except _There:
            return
        if not self.same(self.read_all([spot])[spot], new):
            raise NotStored("the Floor does not hold what was sent")

    def _held(self, spot: Spot) -> Optional[Held]:
        """What the place holds, for who has the jobs' turn."""
        setlist, number = spot
        name = next((entry.name for entry in self._client().preset_names(setlist) if entry.index == number), "")
        blob = self._client().read_stored_preset(setlist, number, name)
        return None if blob is None else Held(name, blob)

    def same(self, one: Optional[Held], other: Optional[Held]) -> bool:
        """The same name and content; the bytes may differ in form."""
        if one is None or other is None:
            return one is other
        return one.name == other.name and (one.blob == other.blob or self._content(one) == self._content(other))

    def _content(self, held: Held) -> Any:
        try:
            found = FilePreset.of("", held.blob, self._catalog)
        except PresetError:
            return held.blob                                # (nothing to compare but the bytes)
        return _plain(found.tone), found.metronome


def _plain(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _plain(value) for key, value in node.items() if key not in DERIVED}
    return node


def damaged(blob: Optional[bytes]) -> bool:
    """Whether these bytes are no whole preset. None, an empty place, is not damaged."""
    try:
        if blob is not None:
            Preset.decode(blob)
    except PresetError:
        return True
    return False


def spoken(spots: Iterable[Spot], setlists: tuple, most: int = 4) -> str:
    """095 in FACTORY 1, 000 in USER 1 and 3 more."""
    said = [f"{place_word(number)} in {setlists[setlist] if setlist < len(setlists) else f'setlist {setlist + 1}'}" for setlist, number in sorted(spots)]
    return ", ".join(said[:most]) + (f" and {len(said) - most} more" if len(said) > most else "")


def where(spot: Spot, setlists: tuple) -> str:
    return f"{setlists[spot[0]] if spot[0] < len(setlists) else spot[0] + 1} {place_word(spot[1])}"


def ranges(numbers: Iterable[int]) -> str:
    """003, 010-012."""
    found: list[list[int]] = []
    for number in sorted(numbers):
        if found and found[-1][1] == number - 1:
            found[-1][1] = number
        else:
            found.append([number, number])
    return ", ".join(place_word(a) if a == b else f"{place_word(a)}-{place_word(b)}" for a, b in found)

