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


def numbers_played(preset: Preset, catalog: Any, plays: Callable[[str], bool]) -> set:
    """The numbers the blocks whose model `plays` have now, in a snapshot, or can be moved to by a controller."""
    found: set = set()
    held: dict = {}
    for controller in preset.controllers():
        if controller.param is not None and not controller.half:
            held.setdefault((controller.grid, controller.param), []).append(controller)
    ours = _nam_blocks()
    for block in preset.blocks():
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
    """A preset in storage. played: {model: numbers}, or None when it could not be read."""
    setlist: int
    number: int
    name: str
    played: Optional[dict]


class Players:
    """view() and firmware() give what is known now; catalog has the models. presets(client, stop): every stored preset
    (iruse.IrUse.every), or None."""

    def __init__(self, view: Callable[[], SessionView], firmware: Callable[[], Any], catalog: Any, presets: Callable[[FloorClient, threading.Event], Optional[list]]):
        self._view, self._firmware, self._catalog, self._presets = view, firmware, catalog, presets
        self._stored: Optional[tuple] = None            # Stored; None: not read since the Floor came
        self._read_at = 0.0
        self._known: tuple = ((), {})                   # (the blocks looked for, {a preset's bytes: what it plays}): a thousand take seconds
        self._reading = threading.Lock()                # (a send and a question of the page may both want them)

    def forget(self) -> None:
        self._stored = None

    def read(self, client: FloorClient, stop: threading.Event, fresh: float = 0.0) -> None:
        """Reads the presets, unless that was done in the last `fresh` seconds."""
        with self._reading:
            self._read(client, stop, fresh)

    def _read(self, client: FloorClient, stop: threading.Event, fresh: float) -> None:
        if self._stored is not None and time.monotonic() - self._read_at < fresh:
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
        self._stored, self._read_at = tuple(found), time.monotonic()

    def _played(self, preset: Any, models: tuple) -> Optional[dict]:
        time.sleep(0.001)                               # (a click's own work gets its turn between two of a thousand)
        try:
            held = Preset.decode(preset.blob)
        except PresetError:                             # (damaged: nobody can say what it plays; it would keep every capture on the Floor)
            return {}
        try:
            return {model: numbers_played(held, self._catalog, model.__eq__) for model in models}
        except PresetError as error:
            log.warning("preset %d:%d is not understood: %s", preset.setlist, preset.number, error)
            return None

    def users(self, number: int, variant: str) -> dict:
        """floor_store_users' answer: {state: known, presets, beside, editing} or {state: unknown, reason, preset?}."""
        plays = module("floor_store_contract").BLOCK_VARIANTS
        models = [model for model in self._models() if variant in plays[model]]
        view, stored = self._view(), self._stored
        if not 1 <= number <= 128 or not models:
            return {"state": "unknown", "reason": "bad-number"}
        if not view.connected or view.preset is None or view.place is None:
            return {"state": "unknown", "reason": "no-preset"}
        if stored is None:
            return {"state": "unknown", "reason": "not-read"}
        now = number in numbers_played(view.preset, self._catalog, models.__contains__)
        presets = []
        for preset in stored:
            label = f"{place_word(preset.number)} {preset.name or '(no name)'}"
            if preset.setlist != view.place.setlist:
                label += " (another setlist)"
            if preset.played is None:
                return {"state": "unknown", "reason": "unread-preset", "preset": label}
            if any(number in preset.played.get(model, ()) for model in models):
                here = (preset.setlist, preset.number) == (view.place.setlist, view.place.number)
                presets.append(label + " (as saved)" if here else label)
        return {"state": "known", "presets": presets, "beside": int(now), "editing": int(now and view.changed)}

    def _models(self) -> tuple:
        return module("floor_firmware").store_models(self._firmware())
