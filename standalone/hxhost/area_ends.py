"""What a preset holds beside its blocks and HX Edit shows at the inputs and outputs: how it sets a Powercab, a DT amp and a
Variax, and the guitar input's impedance and pad.

They are settings of the preset (tone.SETTINGS), kept with it by a Save; a change is one step of undo and writes the whole
edit buffer. Whether the Floor uses them at all is said by settings of its own (Remote, Variax Settings), which are only read
here: no write of them has been tried, and the Floor's own menu or HX Edit changes them. Where they say that the preset's
values do not count, the pages get the reason in place of the controls.

The Powercab's master volume, which HX Unbound's firmware can put on a pedal, is no preset setting and not here: it is on the
Floor settings page.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Iterator, Optional

from . import edits
from .area import Area
from .errors import FloorError, LinkLost
from .pagestate import end_selected
from .preset import Preset
from .tone import PART_MODELS, SETTINGS
from .view import SessionView

log = logging.getLogger(__name__)

ENDS = ("inputA", "inputB", "outputA", "outputB")
VARIAX_SETTINGS, POWERCAB_REMOTE, DT_REMOTE = 33, 250, 324      # the Floor's own: who sets the thing
OFF, PRESET, GLOBAL = 0, 1, 2                                   # of the two Remotes
MULTI = 1                                                       # of catalog.inputs and of catalog.outputs
GUITAR, VARIAX, DIGITAL = 2, 4, 9
GLOBALS = "@global_params"
FLAT, SPEAKER, USER_IR = range(3)                               # @PowercabMode
# What only one mode of a Powercab uses. The rest always counts.
MODES = {"@PowercabVoicing": FLAT, "@powercab_flatlevel": FLAT, "@powercab_speaker": SPEAKER, "@powercab_mic": SPEAKER,
         "@powercab_distance": SPEAKER, "@powercab_speakerlevel": SPEAKER, "@powercab_userir": USER_IR, "@powercab_irlevel": USER_IR}
UNSURE = ("@variax_magmode",)                                   # (what it does is not known)
NOT_NOW = "This setting is not offered here now. Nothing was changed."
NOT_THIS = "That does not fit this setting. Nothing was changed."
NOT_SAID = "The Floor did not say whether it uses these settings."
REMOTE = {OFF: "{0} Remote is Off: the Floor sends no {0} settings. To use this preset's own, set {0} Remote to Preset on the Floor.",
          GLOBAL: "{0} Remote is Global: the Floor uses its own {0} settings for every preset. To use this preset's own, set {0} Remote to Preset "
                  "on the Floor."}
VARIAX_GLOBAL = "Variax Settings is Global: the Floor uses its own Variax settings for every preset, not this preset's own."


@dataclass(frozen=True)
class Tab:
    """parts: of tone.SETTINGS, with the names in order (none: all the part has); by the value of `select` one of them."""
    key: str
    name: str
    side: str                                                   # input or output
    routes: tuple                                               # where the signal must come from or go to
    head: tuple = ()                                            # names of the part "global"
    select: Optional[str] = None
    parts: tuple = ()
    gate: Optional[int] = None                                  # the Floor's setting that says whether they count


TABS = (Tab("powercab", "Powercab", "output", (MULTI, DIGITAL), ("@PowercabMode", "@PowercabVoicing", "@PowercabSelect"), "@PowercabSelect",
            ("powercab0", "powercab1", "powercabdual"), POWERCAB_REMOTE),
        Tab("dt", "DT", "output", (MULTI, DIGITAL), ("@DtSelect",), "@DtSelect", ("dt0", "dt1", "dtdual"), DT_REMOTE),
        Tab("guitar", "Guitar In", "input", (MULTI, GUITAR), ("@guitarinputZ", "@guitarpad")),
        Tab("variax", "Variax", "input", (MULTI, VARIAX), parts=("variax",), gate=VARIAX_SETTINGS))
GATES = tuple(tab.gate for tab in TABS if tab.gate is not None)


def tabs_of(side: str, route: int) -> Iterator[Tab]:
    return (tab for tab in TABS if tab.side == side and route in tab.routes)


def rows_of(tab: Tab, preset: Preset) -> list[tuple[str, str, int]]:
    """[(definition, name, the preset's setting)] of a tab as the preset is now: the cab or amp selected, in its mode."""
    held, common = preset.settings, SETTINGS["global"]
    rows = [(GLOBALS, name, common[name]) for name in tab.head]
    chosen = held.get(common[tab.select]) if tab.select else 0
    part = tab.parts[chosen] if type(chosen) is int and 0 <= chosen < len(tab.parts) else None
    if part:
        rows += [(PART_MODELS[part], name, number) for name, number in SETTINGS[part].items()]
    mode = held.get(common["@PowercabMode"])
    return [row for row in rows if row[2] in held and row[1] not in UNSURE and MODES.get(row[1], mode) == mode]


def why_not(gate: Optional[int], said: Any) -> str:
    """Why the preset's values do not count, for the player; "": they do."""
    if gate is None:
        return ""
    if gate == VARIAX_SETTINGS:
        return {False: "", True: VARIAX_GLOBAL}[said] if type(said) is bool else NOT_SAID
    if type(said) is not int or said not in (OFF, PRESET, GLOBAL):
        return NOT_SAID
    return "" if said == PRESET else REMOTE[said].format("Powercab" if gate == POWERCAB_REMOTE else "DT")


def fitting(control: dict, old: Any, value: Any) -> Optional[Any]:
    """The value as the preset is to hold it, or None: the wrong kind, or out of the control's range."""
    if isinstance(old, bool):
        return value if isinstance(value, bool) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if isinstance(old, int) and value != int(value) or not control["min"] <= value <= control["max"]:
        return None
    return type(old)(value)


class EndsArea(Area):
    def __init__(self) -> None:
        super().__init__()
        self.asks = {"endSetting": self._set}
        self._said: dict[int, Any] = {}                         # {one of GATES: the Floor's value; None: it did not say}
        self._at: Optional[tuple] = None                        # the end shown last

    def attached(self) -> None:
        self.session.watch_settings(self._told)

    def seen(self, view: SessionView) -> None:
        """The Floor's own settings are asked for with the first view of a connection, and each time an end is selected."""
        if not view.connected:
            self._said, self._at = {}, None
            return
        end = self._end(view)
        if not self._said or end and end[:2] != self._at:
            self.session.ask(self._read, merge="ends read")
        self._at = end and end[:2]

    def state(self, view: SessionView) -> dict:
        end = self._end(view) if self._said else None
        if end is None:
            return {"endSettings": None}
        dsp, id, route = end
        return {"endSettings": {"dsp": dsp, "id": id, "tabs": [self._shown(tab, view.preset) for tab in tabs_of(id[:-1], route)]}}

    @staticmethod
    def _end(view: SessionView) -> Optional[tuple]:
        """(dsp, id, where its signal comes from or goes to) of the input or output that is selected."""
        at = end_selected(view) if view.connected else None
        if at is None or at[1] not in ENDS:
            return None
        dsp, id = at
        way, lane = view.preset.routing()[dsp], "AB".index(id[-1])
        return dsp, id, way.inputs[lane].source if id.startswith("input") else way.outputs[lane].target

    def _shown(self, tab: Tab, preset: Preset) -> dict:
        note = why_not(tab.gate, self._said.get(tab.gate))
        out: dict = {"key": tab.key, "name": tab.name, "note": note, "params": [], "values": {}, "rules": {}}
        for control, number in () if note else self._controls(tab, preset):
            id = f"setting{number}"
            out["params"].append({**control, "id": id})
            out["values"][id] = preset.settings[number]
            out["rules"][control["display"]] = self.shown.models.rules_of(control["display"])
        return out

    def _controls(self, tab: Tab, preset: Preset) -> Iterator[tuple[dict, int]]:
        """(the control as the pages take it, the preset's setting)"""
        for part, name, number in rows_of(tab, preset):
            control = self.shown.models.settings.get(part, {}).get(name)
            if control:
                yield {**control, "name": _name(name, control["name"])}, number

    # -- the Floor's own settings, read only
    def _read(self) -> None:
        said = {}
        for number in GATES:
            try:
                said[number] = self.session.setting(number)
            except LinkLost:
                raise
            except FloorError as error:
                log.warning("setting %d was not read: %s", number, error)
                said[number] = None
        if said != self._said:
            self._said = said
            self.refresh()

    def _told(self, number: int) -> None:
        if number in GATES:
            self.session.ask(self._read, merge="ends read")

    # -- from the page
    def _set(self, value: Any) -> None:
        """{dsp, id, key, value, phase}: of a drag only the end is written, for each write is the whole buffer."""
        view, asked = self.session.view, value if isinstance(value, dict) else {}
        if asked.get("phase") not in ("single", "end"):
            return
        end = self._end(view)
        control = number = None
        if end and end[:2] == (asked.get("dsp"), asked.get("id")):
            offered = ((c, n) for tab in tabs_of(end[1][:-1], end[2]) if not why_not(tab.gate, self._said.get(tab.gate))
                       for c, n in self._controls(tab, view.preset))
            control, number = next(((c, n) for c, n in offered if f"setting{n}" == asked.get("key")), (None, None))
        if control is None:
            self.say(NOT_NOW)
            return
        new = fitting(control, view.preset.settings[number], asked.get("value"))
        if new is None:
            self.say(NOT_THIS)
        else:
            self.session.edit(edits.set_setting(view.preset, number, new))


def _name(symbol: str, name: str) -> str:
    """HX Edit's name; of a string's two, which have one name, the level's says so."""
    return f"{name} Level" if symbol.startswith("@variax_str") and symbol.endswith("level") else name
