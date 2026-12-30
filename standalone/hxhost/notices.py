"""What the Floor tells unasked, as types. A notice of an unknown kind or shape stays a plain Notice with its data."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .protocol import JOIN_POSITION, JOIN_VALUE, PLACES_PER_DSP, K, N, Sub
from .wire import from_name


@dataclass(frozen=True)
class Notice:
    """kind is None when the body was not a notice map; data is then the body itself."""
    kind: int | None
    data: object


@dataclass(frozen=True)
class Finished(Notice):
    """An accepted request is done; the transport has already told whoever made it."""
    request: int
    status: int


@dataclass(frozen=True)
class BufferLoaded(Notice):
    """The edit buffer holds what was written into it."""


@dataclass(frozen=True)
class SettingChanged(Notice):
    setting: int
    value: object


@dataclass(frozen=True)
class ValueChanged(Notice):
    block: int
    sub: int
    param: int
    value: object


@dataclass(frozen=True)
class BypassChanged(Notice):
    block: int
    on: bool


@dataclass(frozen=True)
class ModelChanged(Notice):
    """The block is new or has another model; the notice does not say which."""
    block: int


@dataclass(frozen=True)
class BlockCleared(Notice):
    block: int


@dataclass(frozen=True)
class Selected(Notice):
    block: int
    sub: int


@dataclass(frozen=True)
class Assigned(Notice):
    """assigned False: the assignment is gone."""
    block: int
    source: int
    assigned: bool


@dataclass(frozen=True)
class ControllerAssigned(Notice):
    """data is the full record. made: a command has just made it. False when it is gone, and also for each one there is
    when a buffer is loaded. param None: the block's bypass."""
    block: int
    source: int = 0
    sub: int = 0
    param: int | None = None
    made: bool = False


@dataclass(frozen=True)
class SwitchChanged(Notice):
    """A footswitch's label, colour or kind; the notice does not say which."""
    switch: int


@dataclass(frozen=True)
class SnapshotNamed(Notice):
    snapshot: int
    name: str


@dataclass(frozen=True)
class SnapshotColoured(Notice):
    snapshot: int
    colour: int


@dataclass(frozen=True)
class BlockMoved(Notice):
    source: int
    target: int


@dataclass(frozen=True)
class SplitChanged(Notice):
    """Another type of split."""
    dsp: int
    model: int


@dataclass(frozen=True)
class Routed(Notice):
    """Where the split and the join of a DSP stand now, as the preset counts; None: there is none."""
    dsp: int
    topology: int
    split: int | None
    join: int | None


@dataclass(frozen=True)
class InputChanged(Notice):
    block: int
    source: int


@dataclass(frozen=True)
class OutputChanged(Notice):
    block: int
    target: int


@dataclass(frozen=True)
class SnapshotBegins(Notice):
    snapshot: int


@dataclass(frozen=True)
class SnapshotDone(Notice):
    snapshot: int


@dataclass(frozen=True)
class SnapshotPasted(Notice):
    """Sent for a copy too."""
    snapshot: int


@dataclass(frozen=True)
class PresetStored(Notice):
    setlist: int
    preset: int


@dataclass(frozen=True)
class PresetLoads(Notice):
    """The Floor begins to load a stored preset; PresetLoaded ends it."""
    setlist: int
    preset: int


@dataclass(frozen=True)
class PresetLoaded(Notice):
    setlist: int
    preset: int


@dataclass(frozen=True)
class PresetNamed(Notice):
    setlist: int
    preset: int
    name: str


@dataclass(frozen=True)
class SetlistNamed(Notice):
    setlist: int
    name: str


@dataclass(frozen=True)
class FavouritesChanged(Notice):
    """One was saved, deleted or renamed: the list is to be read again."""


_FLAT: dict[int, Callable[[object], Notice]] = {
    N.FINISHED: lambda d: Finished(N.FINISHED, d, d[K.SEQ], d[K.STATUS]),
    N.LIBRARIAN_FINISHED: lambda d: Finished(N.LIBRARIAN_FINISHED, d, d[K.SEQ], d[K.STATUS]),
    N.BUFFER_LOADED: lambda d: BufferLoaded(N.BUFFER_LOADED, d),
    N.ASSIGNED: lambda d: Assigned(N.ASSIGNED, d, d[K.BLOCK], d[K.SOURCE], True),
    N.UNASSIGNED: lambda d: Assigned(N.UNASSIGNED, d, d[K.BLOCK], d[K.SOURCE], False),
    N.CONTROLLER: lambda d: ControllerAssigned(N.CONTROLLER, d, d[K.BLOCK], d[K.CONTROLLER_SOURCE], d.get(K.SUB, 0),
                                               d.get(K.PARAM), d[K.BYPASS_ON]),
    N.SWITCH: lambda d: SwitchChanged(N.SWITCH, d, d[K.SOURCE]),
    N.SNAPSHOT_NAMED: lambda d: SnapshotNamed(N.SNAPSHOT_NAMED, d, d[K.SNAPSHOT], from_name(d[K.NAME])),
    N.SNAPSHOT_COLOURED: lambda d: SnapshotColoured(N.SNAPSHOT_COLOURED, d, d[K.SNAPSHOT], d[K.COLOUR]),
    N.SNAPSHOT_BEGINS: lambda d: SnapshotBegins(N.SNAPSHOT_BEGINS, d, d[K.SNAPSHOT]),
    N.SNAPSHOT_DONE: lambda d: SnapshotDone(N.SNAPSHOT_DONE, d, d[K.SNAPSHOT]),
    N.SNAPSHOT_PASTED: lambda d: SnapshotPasted(N.SNAPSHOT_PASTED, d, d[K.SNAPSHOT]),
}

def _value(d: dict, f: dict) -> Notice:
    block = f[K.DSP] * PLACES_PER_DSP + JOIN_POSITION if d[K.SUBKIND] == JOIN_VALUE else f[K.BLOCK]
    return ValueChanged(N.VALUE, d, block, f[K.SUB], f[K.PARAM], f[K.VALUE])


def _endpoint(d: dict, f: dict) -> Notice:
    if K.INPUT_SOURCE in f:
        return InputChanged(N.ENDPOINT, d, f[K.BLOCK], f[K.INPUT_SOURCE])
    return OutputChanged(N.ENDPOINT, d, f[K.BLOCK], f[K.OUTPUT_TARGET])


# These carry {ORIGIN, GROUP, SUBKIND, DATA: the fields}; the function gets the whole data and the fields.
_NESTED: dict[int, Callable[[dict, dict], Notice]] = {
    N.SETLIST_NAMED: lambda d, f: SetlistNamed(N.SETLIST_NAMED, d, f[K.SETLIST], from_name(f[K.NAME])),
    **{kind: (lambda d, f, kind=kind: FavouritesChanged(kind, d)) for kind in range(N.FAVOURITE_SAVED, N.FAVOURITE_SAVED + 6)},
    N.PRESET_STORED: lambda d, f: PresetStored(N.PRESET_STORED, d, f[K.SETLIST], f[K.PRESET]),
    N.PRESET_LOADS: lambda d, f: PresetLoads(N.PRESET_LOADS, d, f[K.SETLIST], f[K.PRESET]),
    N.PRESET_LOADED: lambda d, f: PresetLoaded(N.PRESET_LOADED, d, f[K.SETLIST], f[K.PRESET]),
    N.PRESET_NAMED: lambda d, f: PresetNamed(N.PRESET_NAMED, d, f[K.SETLIST], f[K.PRESET], from_name(f[K.NAME])),
    N.SETTING: lambda d, f: SettingChanged(N.SETTING, d, f[K.SETTING], f[K.VALUE]),
    N.VALUE: _value,
    N.ROUTE: lambda d, f: Routed(N.ROUTE, d, f[K.DSP], f[K.TOPOLOGY], f.get(K.SPLIT_PLACE), f.get(K.JOIN_PLACE)),
    N.ENDPOINT: _endpoint,
    N.SELECTED: lambda d, f: Selected(N.SELECTED, d, f[K.BLOCK], f[K.SUB]),
}

_BLOCK: dict[int, Callable[[dict, dict], Notice]] = {
    Sub.BYPASS: lambda d, f: BypassChanged(N.BLOCK, d, f[K.BLOCK], f[K.BYPASS_ON]),
    Sub.CLEARED: lambda d, f: BlockCleared(N.BLOCK, d, f[K.BLOCK]),
    Sub.MODEL: lambda d, f: ModelChanged(N.BLOCK, d, f[K.BLOCK]),
    Sub.SPLIT: lambda d, f: SplitChanged(N.BLOCK, d, f[K.DSP], f[K.FAVOURITE_MODEL]),
    Sub.MOVED: lambda d, f: BlockMoved(N.BLOCK, d, f[K.MOVE_FROM], f[K.MOVE_TO]),
}


def parse_notice(content: object) -> Notice:
    """The notice in a decoded body. Never raises."""
    if not isinstance(content, dict) or K.NOTICE not in content:
        return Notice(None, content)
    kind, data = content[K.NOTICE], content.get(K.DATA)
    try:
        if kind in _FLAT:
            return _FLAT[kind](data)
        build = _BLOCK.get(data[K.SUBKIND]) if kind == N.BLOCK else _NESTED.get(kind)
        if build:
            return build(data, data[K.DATA])
    except (KeyError, TypeError, IndexError):
        pass
    return Notice(kind, data)
