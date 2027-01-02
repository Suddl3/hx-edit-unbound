"""Edits: changes of a preset, each with its exact inverse, and the small command of the Floor that does the same.

Each function here makes an Edit for one preset. do() gives the changed preset, undo() the one before, to the byte (the
replaced nodes are kept); both refuse a preset whose parts are not what the edit was made for. do_command and
undo_command are the FloorClient call that equals it, or None: write the whole edit buffer.

What follows a change inside a preset, and how sure it is:
  value     a controller of it holds the value in the current snapshot too: so in every one of 508 presets.
  bypass    the switch's lamp and its colour, the current snapshot: seen in Floor buffers read before and after.
  used      a snapshot is used from the first bypass or held value that is changed while it is on, also after an undo by a small
            command: seen on a Floor. A pedal's own value is taken to do the same.
  clear     the place is on in every snapshot, its switch and controller assignments go: the switch as the Floor's notice
            says; that the controllers go and are numbered again without a gap fits every preset but was not recorded.
  paste     the place's switches stay and take the new model's name, all snapshots take the block's own bypass: HX Edit's
            own paste (its clipboard rounds a value by a last bit; the rest is equal to the byte). The source's
            assignments: edits_clip.py.
  model     as paste, but the bypass stays. Here as there controllers of the old model's values go (a guess).
  move      assignments and snapshots go with the block (a guess: no buffer after a move was recorded). Two blocks that change
            places are the same, both ways, and written as a whole.
  snapshots whether they leave a block's bypass alone goes with the block, and ends with it, as with the Floor's own commands
            (live/assign2.py). Such a one is moved and cleared as a whole buffer.
  lane B    the first block in it makes a split before it and a join at the end: read from the Floor after a move within a
            DSP, which is one small command. So is the move of the last one out of it: they go, with lane B's own input
            and output and what moves their values (then written whole). The Floor corrects the assignments of a moved block a little after its answer.
After a small command the Floor's buffer is the truth: read it again where the list says guess.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from . import automarks
from .preset import (Items, Leaf, NO_CONTROLLER, Node, PLACES, Preset, PresetError, lane_place, leaf, leaf_like, node_of,
                     raw_of)
from .protocol import ENGINE_MODEL

EMPTY = node_of({19: 8, 20: None})
BLOCK_TYPES = (6, 7)
PEDALS = (1, 2, 3, 18)                           # controller sources that move a value all the time: EXP 1-3, MIDI
EMPTY_TYPE = 8
TEMPO = (20.0, 240.0)                            # bpm
# A switch's colour (RGB) while its block is on -> while it is off, as read from a Floor.
DIM = {0xFF2D00: 0x100400, 0xD0AF00: 0x080600, 0x84FF00: 0x080C00, 0x06FF00: 0x010900, 0x00FF80: 0x000D06,
       0x0032FF: 0x00040D, 0x3200FF: 0x03000B, 0x6BFFCE: 0x07100C, 0xFF0003: 0x0C0002}
BRIGHT = {dim: bright for bright, dim in DIM.items()}


class EditError(PresetError):
    """The edit cannot be made on this preset."""


@dataclass(frozen=True)
class Command:
    """A FloorClient method and its arguments."""
    name: str
    args: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Edit:
    name: str
    changes: tuple                                  # (path, node before, node after), in the order they were made
    do_command: Optional[Command] = None            # None: the whole edit buffer
    undo_command: Optional[Command] = None

    def do(self, preset: Preset) -> Preset:
        return _apply(preset, self.changes)

    def undo(self, preset: Preset) -> Preset:
        return _apply(preset, [(path, after, before) for path, before, after in reversed(self.changes)
                               if not (self.undo_command and _calls_used(path))])      # (the Floor calls it used from then on)

    @property
    def empty(self) -> bool:
        return all(self.do_command and _calls_used(path) for path, _, _ in self.changes)


def _calls_used(path: tuple) -> bool:
    """Whether this is where a preset says that a snapshot is used."""
    return len(path) == 4 and path[:2] == (10, 10) and path[3] == 0


def _apply(preset: Preset, changes: Any) -> Preset:
    start, others = preset, False
    for path, before, after in changes:
        if path == automarks.SECTION:
            preset = automarks.again(preset, before, after)
            continue
        try:
            now = preset.node(path)
        except KeyError:
            now = None
        if now is not before and (now is None or raw_of(now) != raw_of(before)) and not _same_switches(path, now, before) \
                and not (now is not None and _calls_used(path)):
            if now is None or not _same_but_moved(start, preset, path, now, before):
                raise EditError('the preset changed since this edit was made')
            others = True
        preset = preset.replace(path, after)
    return _held_as_it_is(preset) if others else preset


def engines(preset: Preset) -> set:
    """(grid, half, param) of the values the Floor sets by itself when a snapshot changes."""
    return {(block.grid, 0, 0) for block in preset.blocks() if block.model == ENGINE_MODEL}


def moved_by_itself(preset: Preset) -> set:
    """(grid, half, param) of the values that change without a step: under a pedal, or set by the Floor."""
    return {(c.grid, c.half, c.param) for c in preset.controllers() if c.param is not None and c.source in PEDALS} | engines(preset)


def _same_but_moved(start: Preset, preset: Preset, path: tuple, now: Node, other: Node) -> bool:
    """Whether two nodes differ only in what changes without a step: such values, and the present snapshot's copies of them and of
    the tempo. start: the preset before the first change, where those values are found."""
    moved, one, two = moved_by_itself(start), now.plain(), other.plain()
    if path[:2] == (10, 10) and len(path) > 3:
        if path[3:] == (5,):
            return True
        numbers = {c.number for c in start.controllers() if (c.grid, c.half, c.param) in moved}
        if path[3] != 2:
            return False
        if len(path) == 6:
            return path[5] == 2 and preset.value(path[:5] + (1,)) in numbers
        rows = [[row] if len(path) == 5 else row for row in (one, two)]
        return all(a[:2] == b[:2] and (a[2] == b[2] or a[1] in numbers) for a, b in zip(*rows)) and len(rows[0]) == len(rows[1])
    for grid, half, param in moved:
        value = (*values_path(start, grid, half), param)
        if path == value:
            return True
        if path == value[:len(path)]:
            for held in (one, two):
                for key in value[len(path):-1]:
                    held = held.get(key) if isinstance(held, dict) else None
                if isinstance(held, list) and param < len(held):
                    held[param] = None
    return one == two


def _held_as_it_is(preset: Preset) -> Preset:
    """The present snapshot's copies of what changes without a step are what the values are."""
    draft = _Draft(preset)
    for grid, half, param in moved_by_itself(preset):
        value = preset.value((*values_path(preset, grid, half), param))
        if value is not None:
            _hold(draft, grid, param, value, half)
    return draft.preset


def unlabelled(path: tuple, value: Any) -> Any:
    """What a preset holds at a path of its switches (3, 8, ...), without the automatic labels: some time after a whole buffer
    is written the Floor puts its own names there, and tells nobody."""
    if value is None:
        return None
    if len(path) in (2, 3):                                           # every switch, or one switch's uses
        return [unlabelled(path + (n,), item) for n, item in enumerate(value)]
    if len(path) == 4:
        return {**value, 11: unlabelled(path + (11,), value[11])}
    if len(path) == 5 and path[4] == 11:
        return {key: item for key, item in value.items() if key != 5}
    return None if path[4:] == (11, 5) else value


def _same_switches(path: tuple, one: Optional[Node], other: Node) -> bool:
    return one is not None and path[:2] == (3, 8) and unlabelled(path, one.plain()) == unlabelled(path, other.plain())


class _Draft:
    """A preset being changed, and what was replaced."""

    def __init__(self, preset: Preset):
        self.preset = preset
        self.changes: list = []

    def put(self, path: tuple, node: Node) -> None:
        before = self.preset.node(path)
        if raw_of(before) != raw_of(node):
            self.changes.append((path, before, node))
            self.preset = self.preset.replace(path, node)

    def set(self, path: tuple, value: Any) -> None:
        """A single value, in the form the old one has."""
        old = self.preset.node(path)
        self.put(path, leaf_like(old, value) if isinstance(old, Leaf) else node_of(value))

    def edit(self, name: str, do: Optional[Command] = None, undo: Optional[Command] = None) -> Edit:
        return Edit(name, tuple(self.changes), do, undo)


@dataclass(frozen=True)
class Clip:
    """A copied block: its element as the preset holds it."""
    element: Node
    enabled: bool
    left_out: bool = False                          # the snapshots leave its bypass alone
    auto: int = 0                                   # its Auto mark


# ------------------------------------------------------------------------------------------------- the edits

def set_value(preset: Preset, grid: int, param: int, value: Any, half: int = 0) -> Edit:
    """One value of a block (half 1: of its cab), or of an input, output, split or join (half 1: of a lane B input or
    output). The small command is recorded for the values of a block, an input, an output and a join, and is taken to be the
    same for a split's; a looper's, a cab's and a lane B end's write the whole buffer."""
    path = values_path(preset, grid, half) + (param,)
    try:
        old = preset.node(path)
    except KeyError:
        raise EditError('this block has no such value') from None
    draft = _Draft(preset)
    draft.set(path, value)
    new = draft.preset.value(path)
    changed = bool(draft.changes)
    if _hold(draft, grid, param, new, half) and changed:
        _call_used(draft)
    if half or preset.element(grid).type not in ('block', 'input', 'output', 'split', 'join'):
        return draft.edit('value')
    return draft.edit('value', *(Command('set_value', {'block': grid, 'param': param, 'value': v}) for v in (new, old.plain())))


def made(preset: Preset, command: Command) -> Edit:
    """What a set_value or a set_bypass does to a preset."""
    args = command.args
    if command.name == 'set_bypass':
        return set_bypass(preset, args['block'], args['on'])
    return set_value(preset, args['block'], args['param'], args['value'])


def recalled(preset: Preset, snapshot: int) -> Preset:
    """The preset after another snapshot was chosen: equal to the byte to a Floor's buffer read before and after. One never used
    recalls nothing: the present bypasses and values stay, and are written into it (seen on a Floor; it is not called used by that)."""
    chosen, used = preset.snapshots()[snapshot], preset.node((10, 10, snapshot, 0))
    preset = preset.replace((10, 6), node_of(snapshot))
    for block in preset.blocks():
        if not preset.left_out(block.grid):
            preset = set_bypass(preset, block.grid, chosen.bypass[block.grid] if chosen.valid else block.enabled).do(preset)
    for c in preset.controllers():
        if c.param is not None and not c.left_out and chosen.values.get(c.number) is not None:
            value = chosen.values[c.number] if chosen.valid else preset.value((*values_path(preset, c.grid, c.half), c.param))
            preset = set_value(preset, c.grid, c.param, value, c.half).do(preset)
    return preset.replace((10, 10, snapshot, 0), used)


def set_tempo(preset: Preset, bpm: Any) -> Edit:
    """The preset's tempo. What the Floor puts into the snapshots with it is not recorded: read the buffer afterwards."""
    if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not TEMPO[0] <= bpm <= TEMPO[1]:
        raise EditError('no tempo of the Floor')
    draft = _Draft(preset)
    old = preset.tempo
    draft.set((5, 16), float(bpm))
    return draft.edit('tempo', *(Command('set_tempo', {'bpm': v}) for v in (draft.preset.tempo, old)))


def set_setting(preset: Preset, number: int, value: Any) -> Edit:
    """One of the preset's own settings (tone.SETTINGS), in the form it has there. No small command is recorded but the
    tempo's: the whole buffer is written."""
    if number not in preset.settings:
        raise EditError('this preset has no such setting')
    draft = _Draft(preset)
    draft.set((5, number), value)
    return draft.edit('setting')


def set_bypass(preset: Preset, grid: int, on: bool) -> Edit:
    block = _block(preset, grid)
    draft = _Draft(preset)
    _switch_on(draft, grid, bool(on))
    if draft.changes:
        _call_used(draft)
    return draft.edit('bypass', *(Command('set_bypass', {'block': grid, 'on': v}) for v in (bool(on), block.enabled)))


def change_model(preset: Preset, grid: int, element: Any, name: str = '') -> Edit:
    """Another model at a place, or a block in an empty one. element: the new block {19: 6, 20: body}, from the Floor's
    answer or Catalog.body(). name: the model's, for the switches' labels."""
    new = node_of(element)
    before = preset.block(grid)
    draft = _Draft(preset)
    _place(draft, grid, new)
    if before:
        _drop_value_uses(draft, grid)
        _rename(draft, grid, name)
        draft.set(_element(grid) + (20, 10), before.enabled)
        if before.model != draft.preset.block(grid).model:
            automarks.put(draft, {grid: 0})
    now = draft.preset.block(grid)
    if before:
        return draft.edit('model', Command('set_model', {'block': grid, 'model': now.model, 'cab': now.cab}))
    _snapshot_bypass(draft, grid, now.enabled, everywhere=True)
    whole = _leave_out(draft, grid, False)
    if whole or any(path[0] != 10 for path, _, _ in draft.changes[1:]):
        return draft.edit('add')                                      # (lane B's split and join came with it)
    return draft.edit('add', Command('add_block', {'block': grid, 'model': now.model, 'kind': now.kind, 'cab': now.cab,
                                                   'on': now.enabled}), Command('clear_block', {'block': grid}))


def clear(preset: Preset, grid: int) -> Edit:
    _block(preset, grid)
    draft = _Draft(preset)
    draft.put(_element(grid), EMPTY)
    automarks.put(draft, {grid: 0})
    _forget(draft, grid)
    _snapshot_bypass(draft, grid, True, everywhere=True)
    whole = _leave_out(draft, grid, False)
    rerouted = _reroute(draft, grid // PLACES)
    return draft.edit('clear', None if rerouted or whole else Command('clear_block', {'block': grid}))


def move(preset: Preset, source: int, target: int) -> Edit:
    """A block to an empty place, of either lane or DSP."""
    draft = _moved(preset, source, target)
    there, back = (Command('move_block', {'source': a, 'target': b}) for a, b in ((source, target), (target, source)))
    if source // PLACES != target // PLACES:                          # (the command was only seen within one DSP)
        return draft.edit('move')
    if preset.left_out(source) or len(draft.preset.controllers()) != len(preset.controllers()):
        return draft.edit('move')
    return draft.edit('move', there, back if _moved(draft.preset, target, source).preset == preset else None)


def swap(preset: Preset, one: int, other: int) -> Edit:
    """Two blocks change places, with all that is theirs. The Floor has no command for it."""
    _block(preset, other)
    return _changed_places(preset, one, other).edit('move')


def _moved(preset: Preset, source: int, target: int) -> _Draft:
    _free(preset, target)
    return _changed_places(preset, source, target)


def _changed_places(preset: Preset, source: int, target: int) -> _Draft:
    _block(preset, source)
    draft = _Draft(preset)
    draft.put(_element(target), preset.node(_element(source)))
    draft.put(_element(source), preset.node(_element(target)))
    automarks.put(draft, {source: automarks.mark(preset, target), target: automarks.mark(preset, source)})
    _follow(draft, {source: target, target: source})
    for n in range(len(preset.snapshots())):
        here, there = ((10, 10, n, 3, grid) for grid in (source, target))
        a, b = preset.node(here), preset.node(there)
        draft.put(here, b)
        draft.put(there, a)
    left = [preset.left_out(grid) for grid in (source, target)]
    for grid, out in zip((target, source), left):
        _leave_out(draft, grid, out)
    for dsp in (0, 1):
        _reroute(draft, dsp)
    return draft


def copy(preset: Preset, grid: int) -> Clip:
    return Clip(preset.node(_element(grid)), _block(preset, grid).enabled, preset.left_out(grid), automarks.mark(preset, grid))


def paste(preset: Preset, clip: Clip, grid: int, name: str = '') -> Edit:
    """A copied block into a place, empty or not. name: its model's, for the labels of switches the place already has."""
    before = preset.block(grid)
    draft = _Draft(preset)
    _place(draft, grid, clip.element)
    automarks.put(draft, {grid: clip.auto})
    if before:
        if before.model != draft.preset.block(grid).model:
            _drop_value_uses(draft, grid)
        _rename(draft, grid, name)
        _lamps(draft, grid, clip.enabled)
    _snapshot_bypass(draft, grid, clip.enabled, everywhere=True)
    _leave_out(draft, grid, clip.left_out)
    _hold_all(draft, grid)
    return draft.edit('paste')


# ------------------------------------------------------------------------------------------------- places

def _element(grid: int) -> tuple:
    return Preset.path_of(grid)


def _block(preset: Preset, grid: int) -> Any:
    block = preset.block(grid)
    if block is None:
        raise EditError('there is no block at this place')
    return block


def _free(preset: Preset, grid: int) -> None:
    if lane_place(grid)[1] is None or preset.element(grid).type != 'empty':
        raise EditError('this place is not empty')


def _place(draft: _Draft, grid: int, element: Node) -> None:
    if lane_place(grid)[1] is None:
        raise EditError('no block goes here')
    try:
        kind = element.get(19).plain()
    except (AttributeError, KeyError):
        kind = None
    if kind not in BLOCK_TYPES:
        raise EditError('this is no block')
    draft.put(_element(grid), element)
    _reroute(draft, grid // PLACES)


def values_path(preset: Preset, grid: int, half: int) -> tuple:
    kind = preset.element(grid).type
    inside = {('block', 0): (11,), ('block', 1): (12,), ('looper', 0): (7,), ('input', 0): (7,), ('output', 0): (7,),
              ('split', 0): (15, 7), ('split', 1): (14, 7), ('join', 0): (17, 7), ('join', 1): (16, 7)}.get((kind, half))
    if inside is None:
        raise EditError('there are no values here')
    return _element(grid) + (20, *inside, 4)


# ------------------------------------------------------------------------------------------------- bypass and snapshots

def _switch_on(draft: _Draft, grid: int, on: bool) -> None:
    draft.set(_element(grid) + (20, 10), on)
    _lamps(draft, grid, on)
    _snapshot_bypass(draft, grid, on)


def _lamps(draft: _Draft, grid: int, on: bool) -> None:
    for path, use in _uses(draft.preset, (3, 8)):
        what = use[11]
        if what[0] == 1 and what.get(8) == grid and what[7] != on:
            draft.set(path + (11, 7), on)
            if not use[15]:                                           # (one of the player's own: how it dims is not known)
                draft.set(path + (11, 6), (BRIGHT if on else DIM).get(what[6], what[6]))


def _snapshot_bypass(draft: _Draft, grid: int, on: bool, everywhere: bool = False) -> None:
    count = len(draft.preset.value((10, 10)) or [])
    for n in range(count) if everywhere else (draft.preset.current_snapshot,):
        draft.set((10, 10, n, 3, grid, 1), on)


def _leave_out(draft: _Draft, grid: int, out: bool) -> bool:
    """Whether the snapshots leave a place's bypass alone from now on; whether that is a change."""
    if draft.preset.left_out(grid) == out:
        return False
    draft.set((10, 13, grid), not out)
    return True


def _call_used(draft: _Draft) -> None:
    """A bypass or a value that snapshots hold was changed in the current one: the Floor calls it used from then on, also when the
    change is taken back by a small command (seen on a Floor, which also believes a written buffer that calls it unused)."""
    path = (10, 10, draft.preset.current_snapshot, 0)
    if draft.preset.value(path) is False:
        draft.set(path, True)


def _hold(draft: _Draft, grid: int, param: int, value: Any, half: int) -> bool:
    """The current snapshot's copy of a value that has a controller; whether the snapshots hold it."""
    held = False
    for controller in draft.preset.controllers():
        if (controller.grid, controller.param, controller.half) == (grid, param, half):
            path = _row(draft.preset, draft.preset.current_snapshot, controller.number)
            if path:
                draft.set(path + (2,), value)
                held = held or not controller.left_out
    return held


def _row(preset: Preset, snapshot: int, number: int) -> Optional[tuple]:
    """The path of a snapshot's copy of a controller's value. (Its place is not its number: the Floor leaves gaps.)"""
    for n, row in enumerate(preset.value((10, 10, snapshot, 2)) or []):
        if row[1] == number:
            return (10, 10, snapshot, 2, n)
    return None


def _hold_all(draft: _Draft, grid: int) -> None:
    block = draft.preset.block(grid)
    for controller in draft.preset.controllers():
        values = block.cab_values if controller.half else block.values
        if controller.grid == grid and controller.param is not None and controller.param < len(values):
            _hold(draft, grid, controller.param, values[controller.param], controller.half)


# ------------------------------------------------------------------------------------------------- assignments

def _uses(preset: Preset, section: tuple) -> list:
    """[(path, plain value)] of every assignment in section 3 or 4."""
    return [(section + (n, m), use) for n, entry in enumerate(preset.value(section) or [])
            for m, use in enumerate(entry or [])]


def _rename(draft: _Draft, grid: int, name: str) -> None:
    if name:
        for path, use in _uses(draft.preset, (3, 8)):
            if use[11][0] == 1 and use[11].get(8) == grid:
                draft.put(path + (11, 5), leaf(name + '\0'))


def _follow(draft: _Draft, places: Mapping[int, int]) -> None:
    """The assignments go with their blocks: the old place -> the new one."""
    for path, use in _uses(draft.preset, (3, 8)):
        if use[11].get(8) in places:
            draft.set(path + (11, 8), places[use[11][8]])
    for path, use in _uses(draft.preset, (4,)):
        if use[1][5] in places:
            draft.set(path + (1, 5), places[use[1][5]])


def _without(draft: _Draft, path: tuple, gone: Any) -> None:
    """The list at a path without the entries gone() names; None in its place when it is empty."""
    node = draft.preset.node(path)
    if not isinstance(node, Items):
        return
    kept = tuple(item for item in node.items if not gone(item.plain()))
    if len(kept) != len(node.items):
        draft.put(path, Items(kept, node.wide) if kept else leaf(None))


def _drop_switches(draft: _Draft, grid: int, values_only: bool = False) -> None:
    _drop_uses(draft, lambda what: what.get(8) == grid and (what[0] == 2 or not values_only))


def _drop_uses(draft: _Draft, which: Callable[[dict], bool]) -> None:
    """The uses of switches go whose key 11 which() names."""
    for n in range(len(draft.preset.value((3, 8)) or [])):
        path = (3, 8, n)
        def gone(use: dict) -> bool:
            return which(use[11])
        orders = [use[10] for use in draft.preset.value(path) or [] if gone(use)]
        _without(draft, path, gone)
        for m, use in enumerate(draft.preset.value(path) or [] if orders else []):
            draft.set(path + (m, 10), use[10] - sum(order < use[10] for order in orders))   # (no new gap in their order)


def _drop_controller(draft: _Draft, number: int) -> None:
    """One controller gone: the others numbered again, and every snapshot's values with them."""
    preset = draft.preset
    holds = any(c.number == number and c.param is not None for c in preset.controllers())    # (a bypass's has no value)
    for n in range(len(preset.value((4,)) or [])):
        _without(draft, (4, n), lambda use: use[0] == number)
    for path, use in _uses(draft.preset, (4,)):
        if use[0] > number:
            draft.set(path + (0,), use[0] - 1)
    count = preset.value((10, 8), 0)
    if count and holds:
        draft.set((10, 8), count - 1)
    for n in range(len(preset.value((10, 10)) or [])):
        path = (10, 10, n, 2)
        held = draft.preset.node(path)
        rows = [row for row in held.items if row.get(1).plain() != number]
        gone = len(held.items) - len(rows)
        rows = [row.put(1, leaf_like(row.get(1), row.get(1).plain() - 1))
                if number < row.get(1).plain() < NO_CONTROLLER else row for row in rows]
        draft.put(path, Items(tuple(rows) + (node_of([False, NO_CONTROLLER, None]),) * gone, held.wide))


def _forget(draft: _Draft, grid: int) -> None:
    """Every assignment of a block goes."""
    _drop_switches(draft, grid)
    _drop_controllers(draft, [c.number for c in draft.preset.controllers() if c.grid == grid])


def _drop_value_uses(draft: _Draft, grid: int) -> None:
    """The assignments of a block's values go, those of its bypass stay."""
    _drop_switches(draft, grid, values_only=True)
    _drop_controllers(draft, [c.number for c in draft.preset.controllers() if c.grid == grid and c.param is not None])


def _drop_own_end(draft: _Draft, grid: int) -> bool:
    """What moves the values of lane B's own input or output, at a split's or a join's place, goes; whether there was any."""
    numbers = [c.number for c in draft.preset.controllers() if c.grid == grid and c.half and c.param is not None]
    _drop_uses(draft, lambda what: what[0] == 2 and what.get(8) == grid and what[9][28] == 1)
    _drop_controllers(draft, numbers)
    return bool(numbers)


def _drop_controllers(draft: _Draft, numbers: list) -> None:
    for number in sorted(numbers, reverse=True):                      # (from the last: the others keep their numbers)
        _drop_controller(draft, number)


# ------------------------------------------------------------------------------------------------- lane B

def _reroute(draft: _Draft, dsp: int) -> bool:
    """The split and the join when lane B got its first block or lost its last. Whether anything changed: a block more or
    less in a lane B in use moves neither (real presets have blocks outside of them)."""
    route = draft.preset.routing()[dsp]
    used = [b.place for b in draft.preset.blocks() if b.dsp == dsp and b.lane == 1]
    if bool(used) == bool(route.topology):
        return False
    number, places = (1, (used[0] + 1, 9)) if used else (0, (0, 0))
    draft.set((dsp, 21), number)
    for junction, key, place in zip((route.split, route.join), (15, 17), places):
        body = _element(junction.grid) + (20,)
        draft.set(body + (18,), bool(used))
        draft.set(body + (key, 13), place)
    if not used:                                                      # (lane B's own input and output go too)
        for grid, key, of in ((route.split.grid, 14, 5), (route.join.grid, 16, 6)):
            _drop_own_end(draft, grid)
            draft.put(_element(grid) + (20, key), node_of({of: 0, 7: {2: 0, 3: 0, 4: []}}))
    return True
