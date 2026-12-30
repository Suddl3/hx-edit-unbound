"""The pages' requests for assignments, snapshot names, colours and values, and the routing."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from . import edits_assign as assign
from . import edits_route as route
from .area import Area
from .edits import Edit, EditError, set_bypass, set_value
from .errors import FloorError
from .preset import Preset, PresetError
from .protocol import Source
from .view import SessionView


NO_ON_AND_OFF = "Lane B's own input and output have no on and off to assign."
INTO_PATH_2 = (2, 3, 4)                                 # an output's targets that path 2 does not have
NO_ASSIGNMENTS = "This preset has no assignments."
FIRST_OWN, FIRST_PEDAL = 13, 14                         # fsIndex: 13 the toe switch, 14 on EXP 1-3
OWN_FIELDS = {"fsPosition": "position", "fsWait": "wait"}
OF_VALUES = ("controller", "cc", "min", "max", "snapControl")   # (the fields of a control; the others are of the on and off)


class AssignArea(Area):
    def __init__(self) -> None:
        super().__init__()
        self._job: Optional[dict] = None                # the last snapJob, as snapshot_amps.js waits for it
        self.asks = {"assign": self._assign, "snapValue": self._snap_value, "snapJob": self._snap_job, "rename:snapshot": self._rename,
                     "snapColor": self._snap_color, "moveSplit": self._move_split, "splitType": self._split_type,
                     "route": self._route, "endpoint": self._endpoint, "edit:clearAssignments": self._clear}

    def state(self, view: SessionView) -> dict:
        return {"snapJob": self._job, "canRemoveSwitch": True, "canPedalBypass": True, "canAssignHere": True, "canLeaveOut": True}

    # -- the block a page names
    @property
    def _preset(self) -> Preset:
        if self.session.view.preset is None:
            raise PresetError("no preset is loaded")
        return self.session.view.preset

    def _grid(self, asked: dict) -> int:
        return self._target(asked)[0]

    def _target(self, asked: dict) -> tuple[int, int]:
        """(grid, half); half 1: lane B's own input or output."""
        return self.shown.target(self.session.view, asked["dsp"], asked["id"])

    def _param(self, asked: dict, key: str) -> int:
        return self.shown.param(self.session.view, asked["dsp"], asked["id"], key)

    # -- assignments
    def _assign(self, value: Any) -> None:
        own = isinstance(value, dict) and self._own(value)
        # (what only the standalone knows has its block checked as switch 1 would be)
        asked = self.rules.checked_assign({**value, "field": "fsIndex", "value": 1} if own else value)
        if not asked:
            return
        grid, half = self._target(asked)
        field, new = asked["field"], asked["value"]
        if half and value.get("field") not in OF_VALUES:
            self.say(NO_ON_AND_OFF)                     # (the place is the split's or the mixer's too)
            return
        if own:
            edit = own(self._preset, grid)
            if not edit.empty:
                self.session.edit(edit)
        elif "key" in asked:
            self.session.edit(self._controller(self._preset, grid, asked, field, new))
        elif field == "fsIndex":
            self.session.edit(assign.assign_switch(self._preset, grid, new - 1, self._name(asked)))
        elif field == "fsCc":
            self.session.edit(assign.set_bypass_cc(self._preset, grid, new or None))
        else:
            change = {"fsColor": assign.colour_switch, "fsLabel": assign.label_switch, "fsMomentary": assign.set_momentary}[field]
            self.session.edit(change(self._preset, assign.switch_of(self._preset, grid), new))

    def _own(self, asked: dict) -> Optional[Callable[[Preset, int], Edit]]:
        """The edit of a field or a number that Unbound's rules do not know, or None."""
        field, new = asked.get("field"), asked.get("value")
        if field == "snapBypass":
            return lambda preset, grid: assign.set_snapshot_bypass(preset, grid, new)
        if field == "snapControl":
            return lambda preset, grid: self._snapshot_control(preset, asked, new)
        if type(new) is not int:
            return None
        if field in OWN_FIELDS:
            return lambda preset, grid: assign.set_pedal(preset, grid, **{OWN_FIELDS[field]: new})
        if field != "fsIndex" or 0 < new < FIRST_OWN:
            return None
        if new == 0:                                    # ("No footswitch")
            return assign.remove_switch
        if new == FIRST_OWN:
            return lambda preset, grid: assign.assign_switch(preset, grid, assign.TOE, self._name(asked))
        return lambda preset, grid: assign.assign_pedal(preset, grid, new - FIRST_PEDAL + 1)

    def _snapshot_control(self, preset: Preset, asked: dict, on: Any) -> Edit:
        grid, half = self._target(asked)
        return assign.set_snapshot_control(preset, grid, self._param(asked, asked["key"]), on, half)

    def _clear(self, _: Any) -> None:
        """The Edit menu's: every footswitch and controller of the blocks. The Command Center stays."""
        edit = assign.clear_assignments(self._preset)
        if edit.empty:
            self.say(NO_ASSIGNMENTS)
        else:
            self.session.edit(edit)

    def _name(self, asked: dict) -> str:
        """The block's name, for its switch until the Floor writes its own."""
        block = self.rules._block(asked) or {}
        return str((self.rules.catalog()["models"].get(block.get("model")) or {}).get("name") or "")

    def _controller(self, preset: Preset, grid: int, asked: dict, field: str, new: Any) -> Edit:
        key, half = asked["key"], self._target(asked)[1]
        param = self._param(asked, key)
        if field == "controller":
            return self._source(preset, grid, asked, key, new)
        if field == "cc":
            return assign.set_cc(preset, grid, param, new, half)
        end = self.shown.end_meant(self.session.view, asked["dsp"], asked["id"], key, new)
        return (assign.set_low if field == "min" else assign.set_high)(preset, grid, param, end, half)

    def _source(self, preset: Preset, grid: int, asked: dict, key: str, source: int) -> Edit:
        param, half = self._param(asked, key), self._target(asked)[1]
        if source == Source.NONE:
            return assign.remove_controller(preset, grid, param, half)
        low, high = self.shown.ends(self.session.view, asked["dsp"], asked["id"], key)
        return assign.set_controller(preset, grid, param, source, low, high, half=half, label=key)

    # -- snapshots
    def _rename(self, value: Any) -> None:
        asked = self.rules.checked_rename(value)
        if asked:
            self.session.edit(assign.name_snapshot(self._preset, asked["index"], asked["name"]))

    def _snap_color(self, value: Any) -> None:
        asked = self.rules.checked_snapshot_color(value)
        if asked:
            self.session.edit(assign.colour_snapshot(self._preset, asked["index"], asked["color"]))

    def _snap_value(self, value: Any) -> None:
        asked = self.rules.checked_snap_value(value)
        if asked:
            self.session.edit(self._in_snapshot(self._preset, asked, asked["snapshot"], asked["key"], asked["value"]))

    def _in_snapshot(self, preset: Preset, asked: dict, snapshot: int, key: str, value: Any) -> Edit:
        (grid, half), now = self._target(asked), snapshot == preset.current_snapshot
        if key == "@enabled":
            if half:
                raise EditError(NO_ON_AND_OFF)
            return set_bypass(preset, grid, value) if now else assign.bypass_in_snapshot(preset, snapshot, grid, value)
        param = self._param(asked, key)
        return set_value(preset, grid, param, value, half) if now else \
            assign.value_in_snapshot(preset, snapshot, grid, param, value, half)

    def _snap_job(self, value: Any) -> None:
        """Controllers and values of several snapshots, in one step: no snapshot is recalled for it."""
        asked = self.rules.checked_snap_job(value)
        if not asked:
            return
        steps = [step["snapshot"] for step in asked["steps"]]
        makers = [lambda p, key=key, code=code: self._source(p, self._grid(asked), asked, key, code)
                  for key, code in asked["controllers"].items()]
        makers += [lambda p, n=step["snapshot"], key=key, new=new: self._in_snapshot(p, asked, n, key, new)
                   for step in asked["steps"] for key, new in step["values"].items()]
        try:
            self.session.edit(assign.together("snapshots", self._preset, makers))
        except (FloorError, PresetError, KeyError):
            self._over(asked["token"], [{"snapshot": n, "why": "not-confirmed"} for n in steps], [])
            raise
        self._over(asked["token"], [], steps)

    def _over(self, token: str, failed: list, written: list) -> None:
        self._job = {"token": token, "done": True, "failed": failed, "written": written, "why": None}
        self.session.show_again()

    # -- routing
    def _move_split(self, value: Any) -> None:
        asked = self.rules.checked_split(value)
        if asked:                                       # (the pages count the gaps from 0)
            place = route.place_split if asked["id"] == "split" else route.place_join
            self.session.edit(place(self._preset, asked["dsp"], asked["place"] + 1))

    def _split_type(self, value: Any) -> None:
        asked = self.rules.checked_split_type(value)
        if asked:
            self.session.edit(route.set_split_type(self._preset, asked["dsp"], *self.shown.model(asked["symbol"])))

    def _route(self, value: Any) -> None:
        asked = self.rules.checked_route(value)
        if asked:
            split, back = asked["id"] == "split", asked.get("back", False)
            change = (route.back_to_split if back else route.own_input) if split else (route.back_to_join if back else route.own_output)
            self.session.edit(change(self._preset, asked["dsp"]))

    def _endpoint(self, value: Any) -> None:
        if isinstance(value, dict) and value.get("dsp") == 1 and value.get("id") in ("outputA", "outputB") and value.get("value") in INTO_PATH_2:
            # (Focus Mode's knob comes by these: on to the next one there is)
            now = self._preset.routing()[1].outputs[self._target(value)[1]].target
            value = {**value, "value": max(INTO_PATH_2) + 1 if value["value"] > now else min(INTO_PATH_2) - 1}
        asked = self.rules.checked_endpoint(value)
        if asked:
            change = route.set_input if asked["id"].startswith("input") else route.set_output
            self.session.edit(change(self._preset, self._grid(asked), asked["value"]))
