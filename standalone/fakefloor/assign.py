"""The Floor's commands for footswitches, controllers, snapshot names and colours, and the routing, on presets in its own format.

As in the recording it does two things its own way: a switch's new use counts its order over all, and a controller that goes
leaves a row numbered 24 in each snapshot. What a new controller's range is, and the names and lamps, are made up.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from hxhost import edits_assign as assign
from hxhost import edits_route as route
from hxhost import wire
from hxhost.edits import Edit
from hxhost.preset import PLACES, Preset, node_of
from hxhost.protocol import JOIN_POSITION, SPLIT_POSITION, Ed, K, N, Service, Source, Status, Sub

if TYPE_CHECKING:
    from .floor import FakeFloor

LEFT_ROW = 24
SPLITS = {256: [0.5, False], 257: [0.5, 0.5, False], 258: [500.0, False, False]}


class Assignments:
    def __init__(self, floor: FakeFloor):
        self._floor, self._order = floor, 0
        self._blocks = {cmd: floor._editor[cmd] for cmd in (Ed.SET_MODEL, Ed.MOVE_BLOCK)}
        for cmd, handler in {
                Ed.READ_SWITCH: self._read_switch, Ed.ASSIGN_SWITCH: self._assign_switch,
                Ed.SWITCH_LABEL: self._on_switch(lambda p, s, v: assign.label_switch(p, s, wire.from_name(v[K.NAME]))),
                Ed.SWITCH_COLOUR: self._on_switch(lambda p, s, v: assign.colour_switch(p, s, v[K.COLOUR])),
                Ed.SWITCH_MOMENTARY: self._on_switch(lambda p, s, v: assign.set_momentary(p, s, v[K.MOMENTARY])),
                Ed.READ_CONTROLLER: lambda p: self._record(p[K.BLOCK], p[K.PARAM], p[K.SUB]), Ed.SET_CONTROLLER: self._controller,
                Ed.CONTROLLER_LOW: self._of_controller(assign.set_low, K.VALUE),
                Ed.CONTROLLER_HIGH: self._of_controller(assign.set_high, K.VALUE),
                Ed.CONTROLLER_CC: self._of_controller(assign.set_cc, K.CONTROLLER_NUMBER),
                Ed.NAME_SNAPSHOT: self._name_snapshot, Ed.SNAPSHOT_COLOUR: self._colour_snapshot,
                Ed.PLACE_SPLIT: self._place_split, Ed.PLACE_JOIN: self._place_join, Ed.SET_ENDPOINT: self._endpoint,
                Ed.SET_MODEL: self._model, Ed.MOVE_BLOCK: self._move}.items():
            floor.serve(Service.EDITOR, cmd, handler)

    @property
    def _preset(self) -> Preset:
        return Preset.decode(self._floor.buffer)

    def _do(self, make: Callable[[Preset], Edit]) -> Preset:
        preset = self._preset
        after = make(preset).do(preset)
        self._floor._change(after.encode())
        return after

    # -- footswitches
    def _read_switch(self, p):
        switch = p[K.SWITCH] - 1
        uses = self._preset.value((3, 8))[switch] or []
        own = uses[0] if uses else {12: False, 13: False, 15: False}
        return {K.SWITCH: switch, K.MOMENTARY: own[12], K.NAME: wire.to_name(own[14].rstrip("\0")) if own[13] else None,
                K.COLOUR: own[16] if own[15] else None,
                K.USES: [{K.BYPASS_ON: u[11][7], K.GROUP: u[11][0], K.COLOUR: u[11][6],
                          0x45: {K.NAME: u[11][5].encode(), K.BLOCK: u[11].get(8)}} for u in uses]}

    def _assign_switch(self, p):
        block, switch = p[K.BLOCK], p[K.SWITCH]
        after = self._do(lambda preset: assign.assign_switch(preset, block, switch, f"Gear {preset.block(block).model}"))
        uses = after.value((3, 8, switch))
        self._order = max([self._order, *(use[10] for entry in after.value((3, 8)) for use in entry or [])]) + 1
        self._floor._change(after.replace((3, 8, switch, len(uses) - 1, 10), node_of(self._order)).encode())
        self._floor._answer(Status.DONE)
        self._floor._tell(N.ASSIGNED, {K.BLOCK: block, K.SOURCE: switch, 0x4F: True})

    def _on_switch(self, make):
        def handler(p):
            self._do(lambda preset: make(preset, p[K.SWITCH], p))
            self._floor._answer(Status.DONE)
            self._floor._tell(N.SWITCH, {K.SOURCE: p[K.SWITCH]})
        return handler

    # -- controllers
    def _record(self, block, param, half=0):
        for entry in self._preset.value((4,)):
            for record in entry or []:
                what = record[1]
                if what[5] == block and (what.get(6) or {28: 0, 29: None})[29] == param and (param is None or what[6][28] == half):
                    return what
        return None

    def _controller(self, p):
        block, bypass = p[K.BLOCK], K.BYPASS_OF in p
        param, source = None if bypass else p[K.PARAM], p[K.CONTROLLER_SOURCE]
        gone = self._record(block, param)
        if bypass:
            self._do(lambda preset: assign.set_bypass_cc(preset, block, p[K.CONTROLLER_NUMBER]))
        elif source == Source.NONE:
            if gone is None:
                raise ValueError("no controller there")
            self._remove(block, param)
        else:
            now = self._preset.block(block).values[param]
            low, high = (False, True) if isinstance(now, bool) else (0, 127) if isinstance(now, int) else (0.0, 1.0)
            self._do(lambda preset: assign.set_controller(preset, block, param, source, low, high, p[K.CONTROLLER_NUMBER]))
        record = self._record(block, param)
        self._floor._answer(Status.DONE, record)
        told = record or gone
        at = {K.BYPASS_OF: block, K.BYPASS_KIND: 300} if bypass else {K.SUB: 0, K.PARAM: param, K.FLAG_1D: True, K.FLAG_81: False}
        self._floor._tell(N.CONTROLLER, {K.CONTROLLER_SOURCE: told[0], K.CONTROLLER_NUMBER: told[1], K.MOMENTARY: 0, K.BLOCK: block,
                                         **at, 0x48: told[2], 0x49: told[3], K.BYPASS_ON: record is not None})

    def _remove(self, block, param):
        after = self._do(lambda preset: assign.remove_controller(preset, block, param))
        live = sum(c.param is not None for c in after.controllers())
        for n in range(len(after.snapshots())):
            row = (10, 10, n, 2, live)
            after = after.replace(row, node_of([False, LEFT_ROW, 0.0]))
        self._floor._change(after.encode())

    def _of_controller(self, edit, key):
        return lambda p: self._do(lambda preset: edit(preset, p[K.BLOCK], p[K.PARAM], p[key], p[K.SUB])) and None

    # -- snapshots
    def _name_snapshot(self, p):
        self._do(lambda preset: assign.name_snapshot(preset, p[K.SNAPSHOT], wire.from_name(p[K.NAME])))
        self._floor._answer(Status.DONE)
        self._floor._tell(N.SNAPSHOT_NAMED, dict(p))

    def _colour_snapshot(self, p):
        self._do(lambda preset: assign.colour_snapshot(preset, p[K.SNAPSHOT], p[K.COLOUR]))
        self._floor._answer(Status.DONE)
        self._floor._tell(N.SNAPSHOT_COLOURED, dict(p))

    # -- routing
    def _place_split(self, p):
        dsp, place = divmod(p[K.BLOCK], PLACES)
        if place == SPLIT_POSITION:
            self._do(lambda preset: route.own_input(preset, dsp))
            self._tell_input(p[K.BLOCK], self._preset.routing()[dsp].inputs[1].source)
        else:
            self._do(lambda preset: (route.place_split if preset.routing()[dsp].split.used else self._back_split)(preset, dsp, place))
        self._tell_route(dsp, 9 if place == SPLIT_POSITION else 7)

    @staticmethod
    def _back_split(preset, dsp, _):
        return route.back_to_split(preset, dsp)

    def _place_join(self, p):
        dsp, place = divmod(p[K.BLOCK], PLACES)
        if place == JOIN_POSITION:
            self._do(lambda preset: route.own_output(preset, dsp))
            self._tell_output(p[K.BLOCK], route.MULTI)
        elif self._preset.routing()[dsp].join.used:
            self._do(lambda preset: route.place_join(preset, dsp, place))
        else:
            self._do(lambda preset: route.back_to_join(preset, dsp))
            self._tell_output(dsp * PLACES + JOIN_POSITION, 0)
        self._tell_route(dsp, 9 if place == JOIN_POSITION else 8)

    def _endpoint(self, p):
        if K.INPUT_SOURCE in p:
            self._do(lambda preset: route.set_input(preset, p[K.BLOCK], p[K.INPUT_SOURCE]))
            self._tell_input(p[K.BLOCK], p[K.INPUT_SOURCE])
        else:
            self._do(lambda preset: route.set_output(preset, p[K.BLOCK], p[K.OUTPUT_TARGET]))
            self._tell_output(p[K.BLOCK], p[K.OUTPUT_TARGET])

    def _tell_input(self, block, source):
        self._floor._answer(Status.DONE)
        self._floor._tell(N.ENDPOINT, {K.ORIGIN: 0, K.GROUP: 7, K.SUBKIND: 23, K.DATA: {K.BLOCK: block, K.INPUT_SOURCE: source}})

    def _tell_output(self, block, target):
        self._floor._answer(Status.DONE)
        self._floor._tell(N.ENDPOINT, {K.ORIGIN: 0, K.GROUP: 8, K.SUBKIND: 24, K.DATA: {K.BLOCK: block, K.OUTPUT_TARGET: target}})

    def _tell_route(self, dsp, sub):
        now = self._preset.routing()[dsp]
        places = {key: junction.place for key, junction in ((K.SPLIT_PLACE, now.split), (K.JOIN_PLACE, now.join)) if junction.used}
        self._floor._answer(Status.DONE)
        self._floor._tell(N.ROUTE, {K.ORIGIN: 0, K.GROUP: 4, K.SUBKIND: sub, K.DATA: {K.DSP: dsp, K.TOPOLOGY: now.topology, **places}})

    def _model(self, p):
        dsp, place = divmod(p[K.BLOCK], PLACES)
        if place != SPLIT_POSITION:
            return self._blocks[Ed.SET_MODEL](p)
        model = p[K.NEW_MODEL][K.MODEL]
        after = self._do(lambda preset: route.set_split_type(preset, dsp, model, SPLITS[model]))
        self._floor._answer(Status.DONE, {K.POSITION: p[K.BLOCK], K.ENTRY: after.value(Preset.path_of(p[K.BLOCK]))})
        self._floor._tell_block(Sub.SPLIT, {K.DSP: dsp, K.FAVOURITE_MODEL: model})

    def _move(self, p):
        self._blocks[Ed.MOVE_BLOCK](p)
        self._floor._answer(Status.DONE)
        self._floor._tell_block(Sub.MOVED, dict(p))
