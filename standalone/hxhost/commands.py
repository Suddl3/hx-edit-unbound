"""The Command Center: what each position of a preset is, the command types and their values, and how a preset holds them.

A preset has 24 positions (section 2: the types, then seven numbers for each, the values from the second; the first is
the type again in a stored preset and 0 after a change, and 0x30 answers the seven as far as the values go). The Floor's
command numbers (0x18) were proven against HX Edit's own page: 0-5 instants, 6-17 footswitches 1-12, 18 the pedals' toe
switch, 19-21 EXP 1-3, 22 and 23 the Variax knobs; 24 and up are refused. That the number is the position was seen for
6-10, 12-16 and 19 and is assumed for the others. A
footswitch's label and colour are in its use of kind 3, in the switch list (13 long) at source - 6.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

from .preset import Preset


class Source(NamedTuple):
    number: int
    name: str
    group: str                  # 'instant', 'switch' or 'exp': which types it takes
    label: bool = False         # its footswitch can be given a label of its own
    colour: bool = False        # and a colour


FIRST_SWITCH = 6                # the source of the first footswitch
TOE = 18
SWITCHES = TOE - FIRST_SWITCH + 1
COMMAND_USE = 3                 # what a switch does: 1 bypass, 2 a value, 3 a command
_PLAIN = (6, 12)                # footswitches HX Edit offers neither for

SOURCES = (
    *(Source(n, f"Instant {n + 1}", "instant") for n in range(6)),
    *(Source(FIRST_SWITCH + n - 1, f"FS{n}", "switch", n not in _PLAIN, n not in _PLAIN) for n in range(1, 13)),
    Source(TOE, "Toe switch", "switch", True, False),
    *(Source(19 + n, f"EXP {n + 1}", "exp") for n in range(3)),
    Source(22, "Variax volume", "exp"),
    Source(23, "Variax tone", "exp"),
)

TYPES = {                       # by group: {type: name}; 0 is no command
    "switch": {1: "MIDI CC", 2: "CC Toggle", 4: "Bank/Program", 5: "Note On", 6: "MMC", 7: "Ext Amp", 9: "CV Out",
               11: "CV Toggle", 12: "Hotkey", 14: "HX Preset", 15: "HX Snapshot", 16: "HX Looper"},
    "exp": {3: "MIDI CC", 10: "CV Out"},
    "instant": {18: "MIDI CC", 19: "Bank/Program", 20: "MMC", 8: "Ext Amp", 21: "CV Out", 13: "Hotkey", 17: "HX Looper"},
}
_HOTKEY = ("Modifier 1", "Modifier 2", "Modifier 3", "Key")
FIELDS = {                      # the values by type, from number 1
    1: ("Channel", "CC", "Value"), 2: ("Channel", "CC", "Dim", "Lit", "Type"), 4: ("Channel", "CC00", "CC32", "Program"),
    5: ("Channel", "Note", "Velocity", "Note off"), 6: ("Message",), 7: ("Select", "Type"), 9: ("Value",),
    11: ("Dim", "Lit", "Type"), 12: (*_HOTKEY, "Type"), 14: ("Preset",), 15: ("Behavior", "Press", "Release"),
    16: ("Behavior", "Press", "Release"), 3: ("Channel", "CC", "Min", "Max"), 10: ("Min", "Max"),
    18: ("Channel", "CC", "Value", "Wait"), 19: ("Channel", "CC00", "CC32", "Program", "Wait"), 20: ("Message", "Wait"),
    8: ("Select", "Wait"), 21: ("Value", "Wait"), 13: (*_HOTKEY, "Wait"), 17: ("Function", "Wait"),
}
# (lowest, highest) of each value, measured on the Floor (live/command_ranges.py): it refuses what is past them. The
# instant types were not measured: there only MIDI's own bounds, and the other values are read-only.
_CHANNEL, _DATA = (0, 16), (0, 127)
_MEASURED = {           # type: the highest of each value from number 1; the lowest is 0
    1: (16, 127, 127), 2: (16, 127, 127, 127, 1), 3: (16, 127, 127, 127), 4: (16, 128, 128, 128), 5: (16, 127, 127, 1),
    6: (7,), 7: (2, 1), 9: (100,), 10: (100, 100), 11: (100, 100, 1), 12: (4, 4, 4, 99, 1), 14: (129,), 15: (1, 10, 10),
    16: (1, 14, 14),
}
RANGES = {
    **{(kind, n): (0, high) for kind, highs in _MEASURED.items() for n, high in enumerate(highs, 1)},
    (18, 1): _CHANNEL, (18, 2): _DATA, (18, 3): _DATA, (19, 1): _CHANNEL,
}
# The lists of the user's HelixControls.json that name a value, by (type, number); of two, the one as long as the range.
# A two-way "Type" value is left a number: which list is its own is not known.
NAME_LISTS = {
    (5, 2): ("note",), (5, 4): ("note_off",), (6, 1): ("mmc", "mmc_f15_280"), (7, 1): ("ext_amp_select",),
    **{(12, n): ("key_modifier_win",) for n in (1, 2, 3)},
    (15, 1): ("fsBehavior",), (15, 2): ("snapshotFunction",), (15, 3): ("snapshotFunction",),
    (16, 1): ("fsBehavior",), (16, 2): ("looperFunction",), (16, 3): ("looperFunction",),
}
# A hotkey's keys, 0..99: none, then the usages 0x04 to 0x66 of the USB keyboard page in their order.
KEYS = ["None", *"ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890", "Enter", "Esc", "Backspace", "Tab", "Space", "-", "=", "[", "]", "\\", "# (non-US)", ";", "'",
        "`", ",", ".", "/", "Caps Lock", *(f"F{n}" for n in range(1, 13)), "Print Screen", "Scroll Lock", "Pause", "Insert", "Home",
        "Page Up", "Delete", "End", "Page Down", "Right", "Left", "Down", "Up", "Num Lock", *(f"Keypad {key}" for key in "/*-+"),
        "Keypad Enter", *(f"Keypad {key}" for key in "1234567890."), "\\ (non-US)", "Menu", "Power"]
HOTKEY, KEY = 12, 4             # a footswitch's hotkey; its fourth value, after the three modifiers
LABEL_LONGEST = 16              # the longest in 508 presets; the Floor cuts a longer one at 17
COLOURS = 12                    # 0 the Floor's own, 1..11


def source(number: int) -> Optional[Source]:
    return next((s for s in SOURCES if s.number == number), None)


def names(controls: dict, kind: int, number: int) -> Optional[list]:
    """The names of a value's numbers from 0, if a list of HX Edit's has exactly as many as the Floor takes."""
    if (kind, number) == (HOTKEY, KEY):
        return KEYS
    lo, hi = RANGES.get((kind, number), (None, None))
    for key in NAME_LISTS.get((kind, number), ()):
        found = controls.get(key)
        found = controls.get(found["alias"]) if isinstance(found, dict) and "alias" in found else found
        listed_ = found.get("format") if isinstance(found, dict) else None
        if isinstance(listed_, list) and lo == 0 and len(listed_) == hi + 1 and all(isinstance(n, str) for n in listed_):
            return listed_
    return None


def listed(preset: Preset, controls: Optional[dict] = None) -> list[dict]:
    """Every position, as the window lists them. controls: HelixControls.json, for the values that have names."""
    kinds, numbers = preset.value((2, 0)) or [], preset.value((2, 1)) or []
    return [_entry(preset, s, kinds, numbers, controls or {}) for s in SOURCES]


def _entry(preset: Preset, at: Source, kinds: list, numbers: list, controls: dict) -> dict:
    kind = kinds[at.number] if at.number < len(kinds) else 0
    held = numbers[at.number] if kind else []
    values = [{"number": n, "name": name, "value": held[n], "lo": RANGES.get((kind, n), (None, None))[0],
               "hi": RANGES.get((kind, n), (None, None))[1], "names": names(controls, kind, n)}
              for n, name in enumerate(FIELDS.get(kind, ()), 1)]
    name = next((known[kind] for known in TYPES.values() if kind in known), f"Type {kind}" if kind else "None")
    switch = _switch(preset, at) if kind and at.label else None
    return {"source": at.number, "name": at.name, "group": at.group, "type": kind, "typeName": name, "values": values,
            "switch": switch, "canLabel": at.label, "canColour": at.colour}


def _switch(preset: Preset, at: Source) -> Optional[dict]:
    """The label and colour of the footswitch a command is on."""
    for use in preset.value((3, 8, at.number - FIRST_SWITCH)) or []:
        if use[11][0] == COMMAND_USE:
            own = bool(use[13])
            label = use[14] if own else use[11].get(5, "")
            return {"label": label.rstrip("\0") if isinstance(label, str) else "", "ownLabel": own,
                    "colour": use[16] if use[15] else 0}
    return None
