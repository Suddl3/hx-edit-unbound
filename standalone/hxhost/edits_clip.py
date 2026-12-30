"""A copied block with its assignments, and its paste.

As HX Edit's guide has it every kind of assignment goes with the block, but for a footswitch that turns it on and off: what
moves its values, a pedal or a MIDI CC for its bypass. (The recorded paste of HX Edit was of a block that had only such a
footswitch.) A switch the place has for its bypass stays, as recorded, unless a pedal comes with the block. What moved the
values of a block that was there goes with it. What the snapshots leave alone of the copied block they leave alone of the new
one (a guess).
Each snapshot gets the values the copied block had in the one of its number: a guess, the guide does not say it.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import edits
from . import edits_assign as assign
from .edits import Clip, Edit, EditError, _Draft, _drop_value_uses, _row, _uses
from .preset import MIDI, Node, Preset, leaf, node_of


@dataclass(frozen=True)
class Assigned:
    """One controller of the copied block."""
    record: dict                                        # as section 4 has it, in the value's own unit
    node: Node                                          # the same, byte for byte
    label: str                                          # a footswitch's, for a value
    lit: bool
    colour: int
    held: tuple                                         # by snapshot: (lit, value)


@dataclass(frozen=True)
class Copied:
    clip: Clip
    assigned: tuple


def copy(preset: Preset, grid: int) -> Copied:
    return Copied(edits.copy(preset, grid), tuple(_assigned(preset, path, record) for path, record in _uses(preset, (4,)) if record[1][5] == grid))


def _assigned(preset: Preset, path: tuple, record: dict) -> Assigned:
    what = record[1]
    target = what.get(6)
    use = target and next((u[11] for _, u in _uses(preset, (3, 8)) if u[11][0] == assign.VALUE and u[11].get(8) == what[5]
                           and (u[11][9][28], u[11][9][29]) == (target[28], target[29])), None)
    rows = [_row(preset, n, record[0]) for n in range(len(preset.snapshots()))] if target else []
    held = tuple(tuple(preset.value(row)[::2]) if row else None for row in rows)
    return Assigned(what, preset.node(path + (1,)), use[5] if use else '\0', bool(use and use[7]), use[6] if use else 0, held)


def paste(preset: Preset, copied: Copied, grid: int, name: str = '') -> tuple:
    """(the edit, how many assignments found no room: a preset holds 64 controllers, a switch 8 assignments). name: the
    model's, for the labels of switches the place already has."""
    left: list = []

    def with_assignments(now: Preset) -> Edit:
        draft = _Draft(now)
        _drop_value_uses(draft, grid)
        for one in reversed(copied.assigned):               # (the newest of a source stands first)
            try:
                _give(draft, one, grid)
            except EditError:
                left.append(one)
        return draft.edit('paste')
    edit = assign.together('paste', preset, [lambda now: edits.paste(now, copied.clip, grid, name), with_assignments])
    return edit, len(left)


def _give(draft: _Draft, one: Assigned, grid: int) -> None:
    start = draft.preset
    now = _bypass(start, one, grid) if one.record.get(6) is None else _value(start, one, grid)
    draft.changes += now.changes
    draft.preset = now.do(start)


def _bypass(preset: Preset, one: Assigned, grid: int) -> Edit:
    if one.record[0] == MIDI:
        return assign.set_bypass_cc(preset, grid, one.record[1])
    pedal = lambda now: assign.assign_pedal(now, grid, one.record[0])
    return assign.together('paste', preset, [pedal, lambda now: assign.set_pedal(now, grid, one.record.get(9), one.record.get(10))])


def _value(preset: Preset, one: Assigned, grid: int) -> Edit:
    what, target = one.record, one.record[6]
    draft = _Draft(preset)
    number = assign._new_number(preset)
    value = preset.node(assign._value_path(preset, grid, target[29], target[28]))
    assign._new_rows(draft, number, value)
    assign._insert(draft, what[0], node_of({0: number, 1: one.node.put(5, leaf(grid))}), first=True)
    if assign._is_switch(preset, what[0]):
        assign._add_use(draft, what[0] - assign.Source.FIRST_SWITCH, {0: assign.VALUE, 5: one.label, 6: one.colour, 7: one.lit, 8: grid,
                                                                      2: 0, 9: target})
    for n, held in enumerate(one.held):
        path = _row(draft.preset, n, number)
        if held and path:
            draft.put(path + (0,), leaf(held[0]))
            if n != preset.current_snapshot:                # (that one holds what the block has now)
                draft.set(path + (2,), held[1])
    return draft.edit('paste')
