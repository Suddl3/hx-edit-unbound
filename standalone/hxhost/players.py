"""Which presets play a number of the Floor's capture store: asked before a capture is taken off. A damaged preset counts as playing none:
the player was told of it (area_library.py)."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Optional

from .client import FloorClient
from .editor import module
from .placeword import place_word
from .preset import Preset, PresetError
from .view import SessionView

log = logging.getLogger(__name__)

NUMBER = "Index"                                        # the parameter that names a capture or an IR; a dual IR block has a second one
SECOND = "Index_1"
SNAPSHOTS = 19                                          # controller source


def numbers_played(preset: Preset, catalog: Any, plays: Callable[[str], bool], paths: Iterable = (0, 1)) -> set:
    """The numbers the blocks whose model `plays` have now, in a snapshot, or can be moved to by a controller. paths: the
    DSPs looked at."""
    found: set = set()
    held: dict = {}
    for controller in preset.controllers():
        if controller.param is not None and not controller.half:
            held.setdefault((controller.grid, controller.param), []).append(controller)
    ours = _nam_blocks()
    for block in preset.blocks():
        if block.dsp not in paths:
            continue
        if block.model in ours:
            name, params = ours[block.model], [0]
        else:
            model = catalog.get(block.model)
            if model is None or NUMBER not in model.value_ids:
                continue
            name, params = model.base, [n for n, value in enumerate(model.value_ids) if value in (NUMBER, SECOND)]
        if not plays(name):
            continue
        for param in params:
            found |= _whole(block.values[param:param + 1])
            for controller in held.get((block.grid, param), ()):
                if controller.source == SNAPSHOTS:
                    found |= _whole(snapshot.values.get(controller.number) for snapshot in preset.snapshots())
                elif ends := _whole((controller.low, controller.high)):
                    found |= set(range(min(ends), max(ends) + 1))
    return found


def _nam_blocks() -> dict:
    """{model number in a preset: block} of the NAM blocks, whose first value is the number. HX Edit's own catalog has other
    models, or none, under these numbers: only one made for the Floor's firmware names them."""
    f = module("floor_firmware")
    return {f.NAM_ID: f.NAM_SYMBOL, f.PEDAL_ID: f.PEDAL_SYMBOL, f.LITE16_ID: f.LITE16_SYMBOL, f.LITE14_ID: f.LITE14_SYMBOL,
            f.FULL_ID: f.FULL_SYMBOL}


def mixed_paths(preset: Preset) -> set:
    """The DSPs with several NAM Lite types: a block there may play a lighter version than its own (floor_firmware.block_plays)."""
    f = module("floor_firmware")
    lites = {(block.dsp, block.model) for block in preset.blocks() if block.model in (f.NAM_ID, f.LITE16_ID, f.LITE14_ID)}
    return {dsp for dsp in (0, 1) if sum(path == dsp for path, _ in lites) > 1}


def nam_name(model: int) -> Optional[str]:
    """The NAM block with this number in a preset."""
    return _nam_blocks().get(model)


def nam_at(preset: Optional[Preset], grid: Optional[int]) -> tuple[Optional[str], Optional[int]]:
    """(the NAM block at this place, the number it plays now); (None, None) for any other."""
    block = next((b for b in preset.blocks() if b.grid == grid), None) if preset is not None and grid is not None else None
    name = _nam_blocks().get(block.model) if block else None
    return (name, min(_whole(block.values[:1]), default=None)) if name else (None, None)


def _whole(values: Iterable) -> set:
    return {int(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)}


@dataclass(frozen=True)
class Stored:
    """A preset in storage. played: {(model, whether on one of its mixed_paths): numbers}, or None when it could not be read."""
    setlist: int
    number: int
    name: str
    played: Optional[dict]


class Players:
    """view() and firmware() give what is known now; catalog has the models. presets(client, stop): every stored preset
    (iruse.IrUse.every), or None. changes(): another number once a stored preset may be another one (iruse.IrUse.changes)."""

    def __init__(self, view: Callable[[], SessionView], firmware: Callable[[], Any], catalog: Any, presets: Callable[[FloorClient, threading.Event], Optional[list]],
                 changes: Callable[[], int]):
        self._view, self._firmware, self._catalog, self._presets, self._changes = view, firmware, catalog, presets, changes
        self._stored: Optional[tuple] = None            # Stored; None: not read since the Floor came
        self._read_at, self._read_of = 0.0, 0           # (when, and what changes() said then)
        self._known: tuple = ((), {})                   # (the blocks looked for, {a preset's bytes: what it plays}): a thousand take seconds
        self._reading = threading.Lock()                # (a send and a question of the page may both want them)

    def forget(self) -> None:
        self._stored = None

    def read(self, client: FloorClient, stop: threading.Event, fresh: float = 0.0) -> None:
        """Reads the presets, unless that was done in the last `fresh` seconds and none was written since."""
        with self._reading:
            self._read(client, stop, fresh)

    def _read(self, client: FloorClient, stop: threading.Event, fresh: float) -> None:
        changes = self._changes()
        if self._stored is not None and changes == self._read_of and time.monotonic() - self._read_at < fresh:
            return
        presets = self._presets(client, stop)
        if presets is None:
            self._stored = None
            return
        models, found = self._models(), []
        before, self._known = self._known if self._known[0] == models else (models, {}), (models, {})
        for preset in presets:
            played: Optional[dict] = None
            if preset.blob is not None:
                played = before[1][preset.blob] if preset.blob in before[1] else self._played(preset, models)
                self._known[1][preset.blob] = played
            if played is None or any(played.values()):
                found.append(Stored(preset.setlist, preset.number, preset.name, played))
        self._stored, self._read_at, self._read_of = tuple(found), time.monotonic(), changes

    def _played(self, preset: Any, models: tuple) -> Optional[dict]:
        time.sleep(0.001)                               # (a click's own work gets its turn between two of a thousand)
        try:
            held = Preset.decode(preset.blob)
        except PresetError:                             # (damaged: nobody can say what it plays; it would keep every capture on the Floor)
            return {}
        try:
            return self._played_by(held, models)
        except PresetError as error:
            log.warning("preset %d:%d is not understood: %s", preset.setlist, preset.number, error)
            return None

    def _played_by(self, preset: Preset, models: tuple) -> dict:
        """Stored.played of a preset."""
        mixed = mixed_paths(preset)
        return {(model, among): numbers_played(preset, self._catalog, model.__eq__, paths)
                for among, paths in ((False, {0, 1} - mixed), (True, mixed)) if paths for model in models}

    def users(self, number: int, variant: str) -> dict:
        """floor_store_users' answer: {state: known, presets, beside, editing} or {state: unknown, reason, preset?}."""
        facts, firmware = module("floor_firmware"), self._firmware()
        players = {(model, among) for model in self._models() for among in (False, True)
                   if variant in facts.block_plays(firmware, model, mixed=among)}
        view, stored = self._view(), self._stored
        if not 1 <= number <= 128 or not players:
            return {"state": "unknown", "reason": "bad-number"}
        if not view.connected or view.preset is None or view.place is None:
            return {"state": "unknown", "reason": "no-preset"}
        if stored is None:
            return {"state": "unknown", "reason": "not-read"}
        now = self._plays(self._played_by(view.preset, self._models()), players, number)
        presets = []
        for preset in stored:
            label = f"{place_word(preset.number)} {preset.name or '(no name)'}"
            if preset.setlist != view.place.setlist:
                label += " (another setlist)"
            if preset.played is None:
                return {"state": "unknown", "reason": "unread-preset", "preset": label}
            if self._plays(preset.played, players, number):
                here = (preset.setlist, preset.number) == (view.place.setlist, view.place.number)
                presets.append(label + " (as saved)" if here else label)
        return {"state": "known", "presets": presets, "beside": int(now), "editing": int(now and view.changed)}

    @staticmethod
    def _plays(played: dict, players: set, number: int) -> bool:
        return any(number in played.get(player, ()) for player in players)

    def _models(self) -> tuple:
        return module("floor_firmware").store_models(self._firmware())
