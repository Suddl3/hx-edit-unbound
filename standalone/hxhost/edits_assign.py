"""Edits of assignments and snapshots: footswitches, controllers, names, colours and the value of one snapshot.

As in edits.py each gives an Edit with its exact undo. A command is given only where a recording showed the Floor do the
same; undo_command only where the small command gives back exactly the preset before. All else writes the edit buffer.

A footswitch is its number from 0. Its label, colour and momentary belong to the switch: every use of it carries them.
What the Floor chooses itself comes from the caller: a switch's automatic label and lamp, a controller's first range.
Two things differ from the Floor's buffer and mean nothing: a switch's uses stand in another order (the Floor counts them over
all switches, and puts a value's before a bypass's), and it leaves a row numbered 24 in each snapshot when a controller goes.
The commands with colour 0 or an empty label give a switch an own colour 0 or an own empty label: not the automatic ones.
A label the Floor chose itself is written again by it after a whole buffer.
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence

from .edits import (DIM, Command, Edit, EditError, _block, _Draft, _drop_controllers, _drop_uses, _hold, _leave_out, _row,
                    _snapshot_bypass, _uses, _without, set_bypass, set_value, values_path)
from .preset import NO_CONTROLLER, Controller, Items, Preset, leaf, node_of
from .protocol import BYPASS_CONTROLLER, NO_CC, Source

BYPASS, VALUE = 1, 2                                                  # what a switch's use is (3: a command)
GREEN = 0x84FF00
VALUE_LAMP = 0x6BFFCE                                                 # the Floor's own for a switch that moves a value
SMALL_SOURCES = (Source.EXP1, Source.EXP2, Source.EXP3, Source.MIDI, Source.SNAPSHOTS)
VARIAX = (4, 5)                                                       # sources: a guitar's volume and tone knob
NO_SWITCH = (5, 11)                                                   # switches without a controller of a value
COLOURS = 12
FULL_SWITCH = 'a footswitch holds 8 assignments'
USES = 8                                                              # of one switch, as HX Edit's guide says
TOE = 12                                                              # the switch under EXP 1, after the footswitches
PEDALS = (Source.EXP1, Source.EXP2, Source.EXP3)
POSITIONS, WAITS = range(100), range(1001)                            # percent, ms: the ends of HX Edit's sliders
LEFT_OUT = 13                                                         # of a controller's record: the snapshots leave the value alone
NO_CHOICE = 'only a value that a footswitch, a Variax knob or MIDI moves can be left out of the snapshots'
POSITION, WAIT = 5, 300                                               # what the Floor starts with


# ------------------------------------------------------------------------------------------------- footswitches

def assign_switch(preset: Preset, grid: int, switch: int, label: str = '', lamp: int = GREEN) -> Edit:
    """The switch turns this block on and off; the one it had no longer does, and what was its own (label, colour, momentary)
    stays behind. label: the block's name; lamp: the RGB of its kind while it is on. Both go with the block."""
    old = next((s.switch for s in preset.switches() if s.kind == 'bypass' and s.grid == grid), None)
    draft = _on_another(preset, grid, switch, label, lamp)
    there, back = (Command('assign_switch', {'block': grid, 'switch': n}) for n in (switch, old))
    if switch == TOE or old == TOE or _pedal(preset, grid):            # (the command was recorded for footswitches only)
        return draft.edit('switch')
    exact = old is not None and _on_another(draft.preset, grid, old, label, lamp).preset == preset
    return draft.edit('switch', there, back if exact else None)


def _on_another(preset: Preset, grid: int, switch: int, label: str, lamp: int) -> _Draft:
    block = _block(preset, grid)
    _switch(preset, switch)
    draft = _Draft(preset)
    _drop_pedal(draft, grid)
    old = next((use for _, use in _uses(preset, (3, 8)) if _is_bypass_of(use[11], grid)), None)
    if old:
        if any(_is_bypass_of(use[11], grid) for use in preset.value((3, 8, switch)) or []):
            return draft
        _drop_uses(draft, lambda what: _is_bypass_of(what, grid))
        what = old[11]
    else:
        what = {0: BYPASS, 5: label + '\0', 6: lamp if block.enabled else DIM.get(lamp, lamp), 7: block.enabled, 8: grid}
    _add_use(draft, switch, what)
    return draft


def remove_switch(preset: Preset, grid: int) -> Edit:
    """No switch and no pedal turns this block on and off any more."""
    draft = _Draft(preset)
    _drop_uses(draft, lambda what: _is_bypass_of(what, grid))
    _drop_pedal(draft, grid)
    return draft.edit('switch')


def assign_pedal(preset: Preset, grid: int, pedal: int, position: int = POSITION, wait: int = WAIT) -> Edit:
    """EXP 1-3 turns this block on and off, in place of the switch or the pedal it had; another pedal keeps position and wait."""
    _block(preset, grid)
    if pedal not in PEDALS:
        raise EditError('there is no such pedal')
    old = _pedal(preset, grid)
    draft = _Draft(preset)
    if old and old.source == pedal:
        return draft.edit('pedal')
    _drop_uses(draft, lambda what: _is_bypass_of(what, grid))
    if old:
        record = preset.node(_record(preset, old.number)[0])
        record = record.put(1, record.get(1).put(0, leaf(int(pedal))))
        _take_out(draft, old)
    else:
        record = node_of({0: _new_number(preset), 1: {0: int(pedal), 1: 0, 2: None, 3: None, 4: 2, 5: grid, 9: position, 10: wait,
                                                      11: False, 12: 0}})
    _insert(draft, pedal, record, first=False)
    return draft.edit('pedal')


def set_pedal(preset: Preset, grid: int, position: Optional[int] = None, wait: Optional[int] = None) -> Edit:
    """Where the pedal that turns this block on and off does it (percent), and after how long there (ms)."""
    old = _pedal(preset, grid)
    if not old:
        raise EditError('no pedal turns this block on and off')
    path, draft = _record(preset, old.number)[0], _Draft(preset)
    for key, new, allowed in ((9, position, POSITIONS), (10, wait, WAITS)):
        if new is not None:
            if type(new) is not int or new not in allowed:
                raise EditError('a pedal cannot be set to this')
            draft.set(path + (1, key), new)
    return draft.edit('pedal')


def _pedal(preset: Preset, grid: int) -> Optional[Controller]:
    """The pedal that turns a block on and off."""
    return next((c for c in preset.controllers() if c.grid == grid and c.param is None and c.source in PEDALS), None)


def _drop_pedal(draft: _Draft, grid: int) -> None:
    old = _pedal(draft.preset, grid)
    if old:
        _take_out(draft, old)


def label_switch(preset: Preset, switch: int, label: str) -> Edit:
    """'': the automatic one."""
    was_own, was = _of_switch(preset, switch, 13), _of_switch(preset, switch, 14)
    return _on_switch(preset, switch, 'switch label', {14: label + '\0', 13: bool(label)}, *(
        text and Command('set_switch_label', {'switch': switch, 'label': text}) or None
        for text in (label, was_own and was.rstrip('\0'))))


def colour_switch(preset: Preset, switch: int, colour: int) -> Edit:
    """0: the automatic one; 1-11 in HX Edit's order."""
    _colour(colour)
    was = _of_switch(preset, switch, 16) if _of_switch(preset, switch, 15) else 0
    return _on_switch(preset, switch, 'switch colour', {16: colour, 15: colour > 0}, *(
        Command('set_switch_colour', {'switch': switch, 'colour': c}) if c else None for c in (colour, was)))


def set_momentary(preset: Preset, switch: int, momentary: bool) -> Edit:
    was = _of_switch(preset, switch, 12)
    return _on_switch(preset, switch, 'switch momentary', {12: bool(momentary)}, *(
        Command('set_switch_momentary', {'switch': switch, 'momentary': m}) for m in (bool(momentary), was)))


def _is_bypass_of(what: dict, grid: int) -> bool:
    return what[0] == BYPASS and what.get(8) == grid


def _switch(preset: Preset, switch: int) -> None:
    if not 0 <= switch < len(preset.value((3, 8)) or []):
        raise EditError('there is no such switch')


def _colour(colour: int) -> None:
    if isinstance(colour, bool) or colour not in range(COLOURS):
        raise EditError('there is no such colour')


def _of_switch(preset: Preset, switch: int, key: int) -> Any:
    _switch(preset, switch)
    uses = preset.value((3, 8, switch))
    if not uses:
        raise EditError('this switch does nothing')
    return uses[0][key]


def _on_switch(preset: Preset, switch: int, name: str, values: dict, do: Optional[Command], undo: Optional[Command]) -> Edit:
    draft = _Draft(preset)
    for n in range(len(preset.value((3, 8, switch)))):
        for key, value in values.items():
            draft.put((3, 8, switch, n, key), leaf(value))
    return draft.edit(name, do, undo)


def _add_use(draft: _Draft, switch: int, what: dict) -> None:
    """A use more on a switch, last. The switch's own label, colour and kind hold for it."""
    path = (3, 8, switch)
    node = draft.preset.node(path)
    uses = node.plain() or []
    if len(uses) >= USES:
        raise EditError(FULL_SWITCH)
    like = uses[0] if uses else {12: False, 13: False, 14: '\0', 15: False, 16: 0}
    use = node_of({10: max((u[10] for u in uses), default=-1) + 1, 11: what, **{key: like[key] for key in (12, 14, 13, 16, 15)}})
    draft.put(path, Items(node.items + (use,), node.wide) if uses else Items((use,)))


# ------------------------------------------------------------------------------------------------- controllers

def set_controller(preset: Preset, grid: int, param: int, source: int, low: Any = None, high: Any = None, cc: int = NO_CC,
                   half: int = 0, label: str = '') -> Edit:
    """What moves a value: Source.EXP1-3, MIDI (its cc), SNAPSHOTS, or FIRST_SWITCH + a footswitch. A value that has one
    changes its source and keeps its range. low, high: the range of a new one, as the Floor gives it the whole of the
    parameter's (set_low and set_high change it). label: the value's name, for a footswitch. half 1 at a split's or a join's
    place: lane B's own input or output. A value the snapshots leave alone stays so only where that can be chosen."""
    path = _value_path(preset, grid, param, half)
    if source not in SMALL_SOURCES + VARIAX and not _is_switch(preset, source):
        raise EditError('there is no such controller')
    draft, old = _Draft(preset), _controller(preset, grid, param, half)
    number = cc if source == Source.MIDI else NO_CC
    if old:
        if old.source == source and (source != Source.MIDI or _record(preset, old.number)[1][1][1] == cc):
            return draft.edit('controller')
        record = preset.node(_record(preset, old.number)[0])
        for key, value in ((0, int(source)), (1, number)):
            record = record.put(1, record.get(1).put(key, leaf(value)))
        if old.left_out and not may_leave_out(source):
            record = record.put(1, record.get(1).put(LEFT_OUT, leaf(False)))
        _take_out(draft, old)
    else:
        if low is None or high is None:
            raise EditError('a new controller needs its range')
        now = preset.node(path)
        record = node_of({0: _new_number(preset), 1: {
            0: int(source), 1: number, 2: _like(now, low), 3: _like(now, high), 4: 0, 5: grid, 6: {28: half, 29: param, 41: False},
            7: 0, 13: False}})
        _new_rows(draft, record.get(0).plain(), now)
    _insert(draft, source, record, first=True)
    if _is_switch(preset, source):
        value, top = preset.value(path), record.get(1).get(3).plain()
        lit = value == top
        _add_use(draft, source - Source.FIRST_SWITCH, {0: VALUE, 5: label + '\0', 6: VALUE_LAMP if lit else DIM[VALUE_LAMP], 7: lit,
                                                       8: grid, 2: 0, 9: {28: half, 29: param, 41: False}})
    whole = not old or (old.low, old.high) == (low, high)              # (whether a new source keeps another range is not known)
    small = whole and source not in VARIAX and _plain_block(preset, grid, half) and not (old and old.left_out)
    return draft.edit('controller', Command('set_controller', {
        'block': grid, 'param': param, 'source': int(source), 'number': number}) if small else None)


def remove_controller(preset: Preset, grid: int, param: int, half: int = 0) -> Edit:
    old = _controller(preset, grid, param, half)
    draft = _Draft(preset)
    if not old:
        return draft.edit('controller')
    _take_out(draft, old)
    _remove_rows(draft, old.number)
    draft.set((10, 8), max(0, preset.value((10, 8)) - 1))
    small = old.source not in VARIAX and _plain_block(preset, grid, half)
    return draft.edit('controller', Command('remove_controller', {'block': grid, 'param': param}) if small else None)


def set_low(preset: Preset, grid: int, param: int, value: Any, half: int = 0) -> Edit:
    """The value at the controller's lower end."""
    return _in_record(preset, grid, param, half, 2, value, 'controller minimum', 'set_controller_low', 'value')


def set_high(preset: Preset, grid: int, param: int, value: Any, half: int = 0) -> Edit:
    return _in_record(preset, grid, param, half, 3, value, 'controller maximum', 'set_controller_high', 'value')


def set_cc(preset: Preset, grid: int, param: int, cc: int, half: int = 0) -> Edit:
    """Another CC for a value that MIDI moves."""
    old = _controller(preset, grid, param, half)
    if not old or old.source != Source.MIDI:
        raise EditError('MIDI does not move this value')
    return _in_record(preset, grid, param, half, 1, _cc(cc), 'controller CC', 'set_controller_cc', 'number')


def may_leave_out(source: int) -> bool:
    """Whether a value moved by this has the choice, as HX Edit's guide says: a Variax knob, a footswitch or MIDI."""
    return source in VARIAX or source == Source.MIDI or Source.FIRST_SWITCH <= source < Source.MIDI


def set_snapshot_control(preset: Preset, grid: int, param: int, on: bool, half: int = 0) -> Edit:
    """False: the snapshots leave a controlled value alone. On again the current one holds the value as it is now."""
    old = _controller(preset, grid, param, half)
    if not old or not may_leave_out(old.source):
        raise EditError(NO_CHOICE)
    if type(on) is not bool:
        raise EditError('on or off')
    draft = _Draft(preset)
    if old.left_out != on:
        return draft.edit('snapshot control')
    draft.set(_record(preset, old.number)[0] + (1, LEFT_OUT), not on)
    if on:
        _hold(draft, grid, param, preset.value(_value_path(preset, grid, param, half)), half)
    return draft.edit('snapshot control')


def set_bypass_cc(preset: Preset, grid: int, cc: Optional[int]) -> Edit:
    """The MIDI CC that turns a block on and off; None: none."""
    _block(preset, grid)
    draft = _Draft(preset)
    old = next((c for c in preset.controllers() if (c.grid, c.param, c.source) == (grid, None, Source.MIDI)), None)
    if cc is None:
        if old:
            _take_out(draft, old)
        return draft.edit('bypass CC')
    if old:
        draft.set(_record(preset, old.number)[0] + (1, 1), _cc(cc))
        return draft.edit('bypass CC', *(Command('set_bypass_cc', {'block': grid, 'number': n}) for n in (cc, old.cc)))
    _insert(draft, Source.MIDI, node_of({0: _new_number(preset), 1: {
        0: int(Source.MIDI), 1: _cc(cc), 2: None, 3: None, 4: 2, 5: grid, 9: grid, 10: BYPASS_CONTROLLER, 11: True, 12: 0}}), first=False)
    return draft.edit('bypass CC', Command('set_bypass_cc', {'block': grid, 'number': cc}))


def clear_assignments(preset: Preset) -> Edit:
    """Every footswitch and controller of a bypass or a value goes. The Command Center's commands stay."""
    draft = _Draft(preset)
    _drop_uses(draft, lambda what: what[0] in (BYPASS, VALUE))
    _drop_controllers(draft, [c.number for c in preset.controllers()])
    return draft.edit('clear assignments')


def together(name: str, preset: Preset, makers: Sequence[Callable[[Preset], Edit]]) -> Edit:
    """Several edits, each made for what the one before it gives, as one step."""
    changes: tuple = ()
    for make in makers:
        edit = make(preset)
        preset, changes = edit.do(preset), changes + edit.changes
    return Edit(name, changes)


def switch_of(preset: Preset, grid: int) -> int:
    """The footswitch that turns a block on and off."""
    for use in preset.switches():
        if use.kind == 'bypass' and use.grid == grid:
            return use.switch
    raise EditError('no footswitch turns this block on and off')


def _cc(cc: int) -> int:
    if isinstance(cc, bool) or cc not in range(128):
        raise EditError('a CC is a number from 0 to 127')
    return cc


def _like(now: Any, value: Any) -> Any:
    """An end of the range in the type of the value."""
    return type(now.plain())(value)


def _is_switch(preset: Preset, source: int) -> bool:
    switch = source - Source.FIRST_SWITCH
    return switch not in NO_SWITCH and 0 <= switch < 11 and switch < len(preset.value((3, 8)) or [])


def _plain_block(preset: Preset, grid: int, half: int) -> bool:
    return half == 0 and preset.element(grid).type == 'block'


def _value_path(preset: Preset, grid: int, param: int, half: int) -> tuple:
    path = values_path(preset, grid, half) + (param,)
    try:
        preset.node(path)
    except KeyError:
        raise EditError('this block has no such value') from None
    return path


def _controller(preset: Preset, grid: int, param: int, half: int) -> Optional[Controller]:
    return next((c for c in preset.controllers() if (c.grid, c.param, c.half) == (grid, param, half)), None)


def _record(preset: Preset, number: int) -> tuple:
    """(path, plain value) of a controller's record."""
    return next((path, record) for path, record in _uses(preset, (4,)) if record[0] == number)


def _new_number(preset: Preset) -> int:
    """The lowest one free, as the Floor takes it."""
    taken = {c.number for c in preset.controllers()}
    number = next((n for n in range(NO_CONTROLLER) if n not in taken), NO_CONTROLLER)
    if number == NO_CONTROLLER:
        raise EditError('a preset holds 64 controllers')
    return number


def _new_rows(draft: _Draft, number: int, value: Any) -> None:
    """Every snapshot holds the value as it is now, in the first row no controller has."""
    live = {c.number for c in draft.preset.controllers() if c.param is not None}
    for n, snapshot in enumerate(draft.preset.value((10, 10)) or []):
        place = next((m for m, row in enumerate(snapshot[2]) if row[1] not in live), None)
        if place is None:
            raise EditError('a preset holds 64 controllers')
        draft.put((10, 10, n, 2, place), node_of([False, number, value]))
    draft.set((10, 8), draft.preset.value((10, 8)) + 1)


def _remove_rows(draft: _Draft, number: int) -> None:
    """The rows behind move up; the others keep their numbers."""
    for n in range(len(draft.preset.value((10, 10)) or [])):
        path = _row(draft.preset, n, number)
        if path:
            rows = draft.preset.node(path[:-1])
            kept = rows.items[:path[-1]] + rows.items[path[-1] + 1:]
            draft.put(path[:-1], Items(kept + (node_of([False, NO_CONTROLLER, None]),), rows.wide))


def _insert(draft: _Draft, source: int, record: Any, first: bool) -> None:
    node = draft.preset.node((4, source))
    old, wide = (node.items, node.wide) if isinstance(node, Items) else ((), 0)
    draft.put((4, source), Items((record,) + old if first else old + (record,), wide))


def _take_out(draft: _Draft, old: Controller) -> None:
    """A controller's record and its footswitch's use; the snapshots' copies stay."""
    _without(draft, (4, old.source), lambda record: record[0] == old.number)
    if old.param is not None:
        _drop_uses(draft, lambda what: what[0] == VALUE and what.get(8) == old.grid
                   and (what[9][28], what[9][29]) == (old.half, old.param))


def _in_record(preset: Preset, grid: int, param: int, half: int, key: int, value: Any, name: str, command: str, word: str) -> Edit:
    old = _controller(preset, grid, param, half)
    if not old:
        raise EditError('nothing moves this value')
    path = _record(preset, old.number)[0] + (1, key)
    draft = _Draft(preset)
    draft.set(path, value)
    if not _plain_block(preset, grid, half):
        return draft.edit(name)
    return draft.edit(name, *(Command(command, {'block': grid, 'param': param, word: p.value(path)}) for p in (draft.preset, preset)))


# ------------------------------------------------------------------------------------------------- snapshots

def name_snapshot(preset: Preset, snapshot: int, name: str) -> Edit:
    path = _snapshot(preset, snapshot)
    was, own = preset.snapshots()[snapshot].name, preset.value(path + (14,))
    draft = _Draft(preset)
    draft.put(path + (4,), leaf(name + '\0'))
    if own is not None:
        draft.put(path + (14,), leaf(True))
    return draft.edit('snapshot name', *(Command('name_snapshot', {'snapshot': snapshot, 'name': text}) if there else None
                                         for text, there in ((name, True), (was, own))))


def colour_snapshot(preset: Preset, snapshot: int, colour: int) -> Edit:
    """0: the automatic one; 1-11 in HX Edit's order."""
    _colour(colour)
    path = _snapshot(preset, snapshot) + (12,)
    was = preset.value(path)
    draft = _Draft(preset)
    draft.set(path, colour)
    return draft.edit('snapshot colour', *(Command('set_snapshot_colour', {'snapshot': snapshot, 'colour': c}) for c in (colour, was)))


def value_in_snapshot(preset: Preset, snapshot: int, grid: int, param: int, value: Any, half: int = 0) -> Edit:
    """A value as one snapshot holds it. It must have a controller; in the current snapshot it is heard at once."""
    _snapshot(preset, snapshot)
    now = preset.node(_value_path(preset, grid, param, half))
    controller = _controller(preset, grid, param, half)
    path = controller and _row(preset, snapshot, controller.number)
    if not path:
        raise EditError('the snapshots do not hold this value')
    if snapshot == preset.current_snapshot:
        return set_value(preset, grid, param, value, half)
    draft = _Draft(preset)
    _use(draft, snapshot)
    like = draft.preset.node(path + (2,))
    draft.put(path + (2,), now if like.plain() is None else like)     # (its type: the value's own)
    draft.set(path + (2,), value)
    return draft.edit('snapshot value')


def bypass_in_snapshot(preset: Preset, snapshot: int, grid: int, on: bool) -> Edit:
    path = _snapshot(preset, snapshot) + (3, grid, 1)
    _block(preset, grid)
    if snapshot == preset.current_snapshot:
        return set_bypass(preset, grid, on)
    draft = _Draft(preset)
    _use(draft, snapshot)
    draft.set(path, bool(on))
    return draft.edit('snapshot bypass')


def _use(draft: _Draft, snapshot: int) -> None:
    """Something is put into this snapshot, not the current one. One never used holds nothing that counts: the Floor writes the present
    bypasses and values over it when it is chosen. So it gets those here and the present tempo, and is called used (tried on a Floor: it
    is recalled then)."""
    preset = draft.preset
    if preset.snapshots()[snapshot].valid:
        return
    for block in preset.blocks():
        draft.set((10, 10, snapshot, 3, block.grid, 1), block.enabled)
    for c in preset.controllers():
        path = c.param is not None and _row(preset, snapshot, c.number)
        if path:
            draft.put(path + (2,), preset.node(_value_path(preset, c.grid, c.param, c.half)))
    if preset.tempo is not None:                        # (recalled where the Floor keeps a tempo for each snapshot)
        draft.set((10, 10, snapshot, 5), preset.tempo)
    draft.set((10, 10, snapshot, 0), True)


def never_used(preset: Preset, snapshot: int) -> Edit:
    """The snapshot is called unused again: it recalls nothing."""
    draft = _Draft(preset)
    draft.set(_snapshot(preset, snapshot) + (0,), False)
    return draft.edit('snapshot unused')


def set_snapshot_bypass(preset: Preset, grid: int, on: bool) -> Edit:
    """False: the snapshots leave this block's bypass alone. On again the current one holds it as it is now."""
    block = _block(preset, grid)
    if type(on) is not bool:
        raise EditError('on or off')
    draft = _Draft(preset)
    if _leave_out(draft, grid, not on) and on:
        _snapshot_bypass(draft, grid, block.enabled)
    return draft.edit('snapshot bypass')


def _snapshot(preset: Preset, snapshot: int) -> tuple:
    if not 0 <= snapshot < len(preset.value((10, 10)) or []):
        raise EditError('there is no such snapshot')
    return (10, 10, snapshot)
