"""Changing the chain: another model, capture, version or IR for a block, a block added, removed or moved.

The editor's own checks decide what is allowed, the NAM A2 Full's rules among them. A new block and a changed model begin with the
player's own default of the model where there is one (userdefaults.py). Each request is one step of undo. What
the Floor then has is read back, so a guess in edits.py lasts only until then.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Any, Optional

from . import automarks, edits
from . import edits_assign as assign
from .area import Area
from .catalog import LOOPER
from .dspload import FULL, DspLoad
from .edits import Edit, _Draft
from .preset import Preset, grid_of, lane_place
from .protocol import NO_CC, K, Source
from .userdefaults import UserDefaults
from .view import SessionView
from .wire import from_name

log = logging.getLogger(__name__)

LITE = "HD2_AmpNAMLite"
NAM = (LITE, "HD2_AmpNAMLite16", "HD2_AmpNAMLite14", "HD2_AmpNAMPedal")
NO_FORM = "The editor cannot make this block yet. Nothing was changed."
ONE_LOOPER = "This preset has a looper already, and it can have only one. Nothing was changed."
LANE_A_FIRST = "The editor cannot open lane B with this block yet. Add it to lane A, then drag it to lane B."
NO_PLACE = "There is no free place in this lane. Nothing was changed."
Make = Callable[[Preset], Edit]


class NotByCommand(Exception):
    """The edit would write this block's bytes itself, and only the Floor is known to make them right."""


class EditArea(Area):
    def __init__(self) -> None:
        super().__init__()
        self._load, self._shown_load = DspLoad(), None
        self.defaults: Optional[UserDefaults] = None    # (the area that has them puts them here)
        self.asks = {"model": self._model, "capture": self.put_capture, "version": self._capture_kept, "ir": self._ir,
                     "add": self._add, "remove": self._remove, "move": self._move}

    # -- the DSP meter
    def first(self, page: str) -> list[dict]:
        return [{"type": "dsp", "dsp": self._shown_load}] if self._shown_load else []

    def state(self, view: SessionView) -> dict:
        if view.connected and view.preset is not None:
            self._load.follow(view, self.shown.models)
            now = self._load.shown(view.preset, self.shown.models)
        else:
            now = [None, None]
        if now != self._shown_load:
            self._shown_load = now
            self.post({"type": "dsp", "dsp": now}, "")
        return {"canInsert": True}       # (the pages offer a block between two)

    # -- requests
    def _model(self, value: Any) -> None:
        if asked := self.rules.checked_model(value):
            grid = self._grid(asked)
            self._change(*self._new(grid, asked["symbol"], asked.get("cab", False), asked.get("form") or self._form_at(grid)))

    def put_capture(self, value: Any) -> None:
        asked = self.rules.checked_capture(value)
        if not asked:
            return
        grid = self._grid(asked)
        now = self._base(grid)
        engine = asked.get("engine") or (now if now in NAM else LITE)
        self._change(*([] if engine == now else self._new(grid, engine, form=self._form_at(grid))), self._slot(grid, asked["slot"]))

    def _capture_kept(self, value: Any) -> None:
        """Another version of the same amp: the knobs and what moves them stay."""
        asked = self.rules.checked_version(value)
        if not asked:
            return
        grid, engine = self._grid(asked), asked["engine"]
        old = self.session.view.preset.block(grid)
        new = self.shown.models.find(engine)
        if FULL not in (engine, self._base(grid)) and new.value_ids == self.shown.models[old.model].value_ids:
            self._change(lambda p: renumbered(p, grid, new.id))
            return
        # To or from a Full by the Floor's own command: it puts the engine on path 2, or takes it away.
        held = dict(zip(self.shown.models[old.model].value_ids, old.values))
        knobs = [_value(grid, n, held[key]) for n, key in enumerate(new.value_ids) if key in held]
        self._change(self._block(grid, engine, False, self._form_at(grid)), *knobs, *_links(self.session.view.preset, grid))

    def _ir(self, value: Any) -> None:
        if asked := self.rules.checked_ir(value):
            grid = self._grid(asked)
            self._change(self._slot(grid, asked["slot"]))

    def _add(self, value: Any) -> None:
        """insert: True puts the block between two: the ones from its place on make room."""
        insert = isinstance(value, dict) and value.get("insert") is True
        if insert:
            self.rules.state = _with_room(self.rules.state, value)
        asked = self.rules.checked_add(value)
        if not asked:
            return
        grid, room = grid_of(asked["dsp"], asked["lane"], asked["place"]), []
        if insert:
            found = making_room(self.session.view.preset, grid)
            if found is None:
                self.say(NO_PLACE)
                return
            grid, room = found
        symbol, slot = asked.get("symbol") or asked.get("engine") or LITE, asked.get("slot")
        self._change(*room, *self._new(grid, symbol, asked.get("cab", False), asked.get("form", ""), slot, added=True),
                     *([] if slot is None else [self._slot(grid, slot)]))

    def _remove(self, value: Any) -> None:
        if asked := self.rules.checked_remove(value):
            grid = self._grid(asked)
            self._change(lambda p: edits.clear(p, grid))

    def _move(self, value: Any) -> None:
        if asked := self.rules.checked_move(value):
            source, target = self._grid(asked), grid_of(asked.get("to", asked["dsp"]), asked["lane"], asked["place"])
            self._change(lambda p: edits.move(p, source, target))

    # -- how
    def _change(self, *makes: Optional[Make]) -> None:
        if None in makes:
            self.say(NO_FORM)
            return
        before = after = self.session.view.preset
        steps = []
        for make in makes:
            try:
                steps.append(make(after))
            except NotByCommand:
                self.say(LANE_A_FIRST)
                return
            after = steps[-1].do(after)
        if (loopers := _loopers(after)) > 1 and loopers > _loopers(before):
            self.say(ONE_LOOPER)
            return
        if why := self._load.refusal(before, after, self.shown.models):
            self.say(why)
            return
        self.session.chain(steps)

    change = _change                                    # (for the areas beside this one)

    def clear_whole(self, grids: Iterable[int]) -> None:
        """Written as a whole: the Floor takes a NAM A2 Full's engine away by itself, which a row of commands would trip on."""
        self._change(*(lambda p, g=g: replace(edits.clear(p, g), do_command=None) for g in grids))

    def _grid(self, asked: dict) -> int:
        return self.shown.target(self.session.view, asked["dsp"], asked["id"])[0]

    def _base(self, grid: int) -> str:
        model = self.shown.models.get(self.session.view.preset.block(grid).model)
        return model.base if model else ""

    def _form_at(self, grid: int) -> str:
        """Another model for a block is mono or stereo as the block was, unless the page names a form."""
        old = self.shown.models.get(self.session.view.preset.block(grid).model)
        return "stereo" if old and old.stereo else ""

    def _new(self, grid: int, symbol: str, cab: bool = False, form: str = "", slot: Optional[int] = None,
             added: bool = False) -> list[Optional[Make]]:
        """A block with what the player made its default. Without one it has what the Floor gives it. slot: the one asked for.
        added: not in the place of another, whose bypass stays."""
        models, (model, second) = self.shown.models, self._wanted(symbol, cab, form)
        element = self._element(model, second)
        start = element and self.defaults and self.defaults.start(model, element[20][9], models, self.session.view.irs)
        if not start:
            return [self._block(grid, symbol, cab, form, slot)]
        if start.cab is not None:
            element = models.body(model.id, start.cab)
        # As a paste has it, in one piece: what no small command sets, and a bypass in every snapshot.
        body = element[20]
        whole = model.seen and model.base != FULL and (model.kind == LOOPER or body[24][23] or added and start.on != body[10])
        body[10] = start.on
        own = start.slot if slot is None else None
        return [self._placed(grid, model, element, own or slot, whole), *(_value(grid, *value) for value in start.values),
                *([] if own is None else [self._slot(grid, own)])]

    def _wanted(self, symbol: str, cab: bool, form: str) -> tuple[Any, Optional[int]]:
        """(the model, the number of the cab that goes with it)"""
        model = self.shown.models.find(symbol, form == "stereo")
        return model, model.id if form == "dual" else None if not cab else \
            model.legacy_cab if form == "legacy" or model.cab is None else model.cab

    def _element(self, model: Any, added: Optional[int]) -> Optional[dict]:
        try:
            return self.shown.models.body(model.id, added)
        except (KeyError, ValueError) as error:
            log.warning("no block of %s: %s", model.symbol, error)
            return None

    def _block(self, grid: int, symbol: str, cab: bool, form: str, slot: Optional[int] = None) -> Optional[Make]:
        model, added = self._wanted(symbol, cab, form)
        element = self._element(model, added)
        return element and self._placed(grid, model, element, slot)

    def _placed(self, grid: int, model: Any, element: dict, slot: Optional[int], whole: bool = False) -> Make:
        """whole: not by the small command."""
        if 27 in element[20] and slot is not None:      # (a written buffer names its IR by the hash; the list counts from 0)
            held = next((ir.raw for ir in self.session.view.irs if ir.index == slot - 1), {})
            element[20][27] = from_name(held.get(K.HASH)) + "\0"

        def make(preset: Preset) -> Edit:
            edit = edits.change_model(preset, grid, element, model.name)
            if edit.do_command is None and not model.seen:
                raise NotByCommand
            return replace(edit, do_command=None) if whole else edit
        return make

    def _slot(self, grid: int, slot: int) -> Make:
        """The number a NAM or IR block plays."""
        def make(preset: Preset) -> Edit:
            index = self.shown.models[preset.block(grid).model].index_of("Index")
            return edits.set_value(preset, grid, index, slot)
        return make


def _loopers(preset: Preset) -> int:
    return sum(block.type == "looper" for block in preset.blocks())


def _value(grid: int, param: int, value: Any, half: int = 0) -> Make:
    return lambda p: edits.set_value(p, grid, param, value, half)


def _links(preset: Preset, grid: int) -> list[Make]:
    """What moves the block's values, as preset has it, put back after the Floor took it off with the model: pedals, MIDI,
    footswitches with their own label, colour and kind, and whether the snapshots leave the value alone. What snapshots
    move the page puts back with every value."""
    makes: list[Make] = []
    uses = {(use.param, use.switch): use for use in preset.switches() if use.grid == grid and use.kind == "value"}
    for c in preset.controllers():
        if c.grid != grid or c.param is None or c.source == Source.SNAPSHOTS:
            continue
        use = uses.get((c.param, c.source - Source.FIRST_SWITCH))
        label = use.label if use and not use.own_label else ""
        makes += [lambda p, c=c, label=label: assign.set_controller(p, grid, c.param, c.source, c.low, c.high, NO_CC if c.cc is None else c.cc,
                                                                    label=label),
                  lambda p, c=c: assign.set_low(p, grid, c.param, c.low), lambda p, c=c: assign.set_high(p, grid, c.param, c.high)]
        if c.left_out:
            makes.append(lambda p, c=c: assign.set_snapshot_control(p, grid, c.param, False))
        if use and use.own_label:
            makes.append(lambda p, use=use: assign.label_switch(p, use.switch, use.label))
        if use and use.own_colour is not None:
            makes.append(lambda p, use=use: assign.colour_switch(p, use.switch, use.own_colour))
        if use and use.momentary:
            makes.append(lambda p, use=use: assign.set_momentary(p, use.switch, True))
    return makes


def renumbered(preset: Preset, grid: int, model: int) -> Edit:
    """The block with another model number, no longer on Auto, and nothing else of the preset changed."""
    draft = _Draft(preset)
    draft.set(Preset.path_of(grid) + (20, 24, 25), model)
    automarks.put(draft, {grid: 0})
    return draft.edit("version")


def making_room(preset: Preset, grid: int, first: Optional[int] = None) -> Optional[tuple[int, list[Make]]]:
    """(the place for a new block before the one at grid, the moves that free it): the blocks up to the next free place
    go one to the right; without one there, those before grid go one to the left. None: the lane is full. first: the
    lane's first place; with it grid may be one past the last."""
    if first is None:
        first = grid - lane_place(grid)[2]
    free = [g for g in range(first, first + 8) if preset.element(g).type == "empty"]
    after, before = [g for g in free if g >= grid], [g for g in free if g < grid]
    if after:
        return grid, [_moved(g, g + 1) for g in range(after[0] - 1, grid - 1, -1)]
    if before:
        return grid - 1, [_moved(g, g - 1) for g in range(before[-1] + 1, grid)]
    return None


def _moved(source: int, target: int) -> Make:
    return lambda p: edits.move(p, source, target)


def _with_room(state: dict, value: dict) -> dict:
    """The state as the rules may see it for an insert: the place asked for is free, the blocks are all there."""
    where = (value.get("dsp"), value.get("lane"), value.get("place"))
    return {**state, "blocks": [{**b, "position": None} if (b.get("dsp"), b.get("path"), b.get("position")) == where
                                and str(b.get("id")).startswith("block") else b for b in state.get("blocks") or []]}
