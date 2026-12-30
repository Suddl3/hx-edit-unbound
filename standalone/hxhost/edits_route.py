"""Edits of the routing: the split and the join, lane B's own input and output, where inputs and outputs lead.

As in edits.py each gives an Edit with its exact undo; a command only where a recording showed the Floor do the same,
undo_command only where the small command gives back exactly the preset before. All else writes the edit buffer.

A place 1..9 is the gap of lane A before the block of that number, 9 the end. Seen in the Floor's buffers: lane B with its
own input leaves the split at place 0 and off, with its own output the join at place 0 and on; the split comes back at the
place asked for, on. What moves the values of lane B's own input or output goes with it, and
is then written whole (a guess). Guessed: that lane B's own input begins with lane A's source (seen for the guitar and for none).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Optional

from .edits import Command, Edit, EditError, _Draft, _drop_own_end, _drop_value_uses, set_value, values_path
from .preset import PLACES, Node, Preset, Routing, node_of
from .protocol import JOIN_POSITION, SPLIT_POSITION

OUTPUT_POSITION = 9
START, END = 1, 9
BOTH, SPLIT_ONLY, JOIN_ONLY, NEITHER = 1, 2, 3, 4                     # topology
NEW_INPUT = (False, -48.0, 0.1)                                       # the gate: on, threshold, decay
NEW_OUTPUT = (0.5, 0.0)                                               # pan, level
MULTI = 1                                                             # what lane B's own output starts with


def place_split(preset: Preset, dsp: int, place: int) -> Edit:
    route = _route(preset, dsp, BOTH, SPLIT_ONLY)
    last = route.join.place if route.topology == BOTH else END
    return _place(preset, dsp, 'split', SPLIT_POSITION, 15, place, START, last)


def place_join(preset: Preset, dsp: int, place: int) -> Edit:
    route = _route(preset, dsp, BOTH, JOIN_ONLY)
    first = route.split.place if route.topology == BOTH else START
    return _place(preset, dsp, 'join', JOIN_POSITION, 17, place, first, END)


def set_split_type(preset: Preset, dsp: int, model: int, values: list) -> Edit:
    """values: the new type's own to begin with, from the Floor's answer to the command or the catalog. Controllers of the
    old type's values go (a guess)."""
    _route(preset, dsp, BOTH, SPLIT_ONLY)
    draft, grid = _Draft(preset), dsp * PLACES + SPLIT_POSITION
    body = Preset.path_of(grid) + (20, 15)
    draft.set(body + (8,), model)
    draft.put(body + (7,), _values(values))
    if draft.changes:
        _drop_value_uses(draft, grid)
    return draft.edit('split type', Command('set_model', {'block': grid, 'model': model}))


def own_input(preset: Preset, dsp: int) -> Edit:
    """Lane B gets an input of its own in place of the split."""
    route = _route(preset, dsp, BOTH, SPLIT_ONLY)
    draft, body = _Draft(preset), Preset.path_of(dsp * PLACES + SPLIT_POSITION) + (20,)
    draft.set((dsp, 21), JOIN_ONLY if route.topology == BOTH else NEITHER)
    source = route.inputs[0].source
    draft.put(body + (14,), node_of({5: source, 7: _values(NEW_INPUT if source else ())}))
    _junction(draft, body, 15, 0, used=False, on=False)
    back = _exact(draft.preset, preset, back_to_split, dsp) and _to('place_split', dsp, START)
    return draft.edit('input B', _to('place_split', dsp, SPLIT_POSITION), back or None)


def back_to_split(preset: Preset, dsp: int) -> Edit:
    route = _route(preset, dsp, JOIN_ONLY, NEITHER)
    draft, body = _Draft(preset), Preset.path_of(dsp * PLACES + SPLIT_POSITION) + (20,)
    draft.set((dsp, 21), BOTH if route.topology == JOIN_ONLY else SPLIT_ONLY)
    draft.put(body + (14,), node_of({5: 0, 7: _values(())}))
    _junction(draft, body, 15, START, used=True, on=True)
    whole = _drop_own_end(draft, dsp * PLACES + SPLIT_POSITION)
    return draft.edit('split', None if whole else _to('place_split', dsp, START))


def own_output(preset: Preset, dsp: int) -> Edit:
    """Lane B gets an output of its own in place of the join."""
    route = _route(preset, dsp, BOTH, JOIN_ONLY)
    draft, body = _Draft(preset), Preset.path_of(dsp * PLACES + JOIN_POSITION) + (20,)
    draft.set((dsp, 21), SPLIT_ONLY if route.topology == BOTH else NEITHER)
    draft.put(body + (16,), node_of({6: MULTI, 7: _values(NEW_OUTPUT)}))
    _junction(draft, body, 17, 0, used=False)
    back = _exact(draft.preset, preset, back_to_join, dsp) and _to('place_join', dsp, OUTPUT_POSITION)
    return draft.edit('output B', _to('place_join', dsp, JOIN_POSITION), back or None)


def back_to_join(preset: Preset, dsp: int) -> Edit:
    route = _route(preset, dsp, SPLIT_ONLY, NEITHER)
    draft, body = _Draft(preset), Preset.path_of(dsp * PLACES + JOIN_POSITION) + (20,)
    draft.set((dsp, 21), BOTH if route.topology == SPLIT_ONLY else JOIN_ONLY)
    draft.put(body + (16,), node_of({6: 0, 7: _values(())}))
    _junction(draft, body, 17, END, used=True)
    whole = _drop_own_end(draft, dsp * PLACES + JOIN_POSITION)
    return draft.edit('join', None if whole else _to('place_join', dsp, OUTPUT_POSITION))


def set_input(preset: Preset, grid: int, source: int) -> Edit:
    """An input's source, by HX Edit's own list (0: none)."""
    return _endpoint(preset, grid, 'input', 'source', source, 5, NEW_INPUT)


def set_output(preset: Preset, grid: int, target: int) -> Edit:
    """An output's target, by HX Edit's own list."""
    return _endpoint(preset, grid, 'output', 'target', target, 6, NEW_OUTPUT)


# ------------------------------------------------------------------------------------------------- their settings, copied

@dataclass(frozen=True)
class EndClip:
    """The settings of an input, output, split or mixer. leads: an input's source, an output's target, a split's model."""
    kind: str
    leads: Optional[int]
    values: tuple


def copy_end(preset: Preset, grid: int, half: int) -> EndClip:
    """half 1: lane B's own input or output, which stands at the split's or the mixer's place."""
    way, place = preset.routing()[grid // PLACES], grid % PLACES
    kind, leads = {(0, 0): ('input', way.inputs[0].source), (SPLIT_POSITION, 1): ('input', way.inputs[1].source),
                   (OUTPUT_POSITION, 0): ('output', way.outputs[0].target), (JOIN_POSITION, 1): ('output', way.outputs[1].target),
                   (SPLIT_POSITION, 0): ('split', way.split.model), (JOIN_POSITION, 0): ('join', None)}[place, half]
    return EndClip(kind, leads, tuple(preset.value(values_path(preset, grid, half)) or ()))


def paste_end(preset: Preset, clip: EndClip, grid: int, half: int) -> list[Edit]:
    """The edits, each for the result of the one before, that give this one of the same kind those settings. A split keeps
    its place and its bypass."""
    old, edits = copy_end(preset, grid, half), []
    if old.kind != clip.kind:
        raise EditError(f'this is no {clip.kind}')

    def add(edit: Edit) -> None:
        nonlocal preset
        preset = edit.do(preset)
        edits.append(replace(edit, do_command=None))            # (written once, as a whole)
    if clip.leads != old.leads:
        add(set_split_type(preset, grid // PLACES, clip.leads, list(clip.values)) if clip.kind == 'split' else
            (set_input if clip.kind == 'input' else set_output)(preset, grid, clip.leads))
    for param, value in enumerate(clip.values):
        if param < len(preset.value(values_path(preset, grid, half)) or ()):
            add(set_value(preset, grid, param, value, half))
    return edits


# -------------------------------------------------------------------------------------------------

def _route(preset: Preset, dsp: int, *topologies: int) -> Routing:
    if dsp not in (0, 1):
        raise EditError('there is no such path')
    route = preset.routing()[dsp]
    if route.topology not in topologies:
        raise EditError('this path is not routed so')
    return route


def _values(values: Any) -> Node:
    return node_of({2: len(values), 3: len(values), 4: list(values)})


def _to(command: str, dsp: int, position: int) -> Command:
    return Command(command, {'block': dsp * PLACES + position})


def _place(preset: Preset, dsp: int, what: str, position: int, key: int, place: int, first: int, last: int) -> Edit:
    if not first <= place <= last:
        raise EditError(f'the {what} cannot stand there')
    path = Preset.path_of(dsp * PLACES + position) + (20, key, 13)
    was = preset.value(path)
    draft = _Draft(preset)
    draft.set(path, place)
    return draft.edit(f'move the {what}', *(_to(f'place_{what}', dsp, p) for p in (place, was)))


def _junction(draft: _Draft, body: tuple, key: int, place: int, used: bool, on: Optional[bool] = None) -> None:
    draft.set(body + (key, 13), place)
    draft.set(body + (18,), used)
    if on is not None:
        draft.set(body + (key, 10), on)


def _exact(after: Preset, before: Preset, back: Any, dsp: int) -> bool:
    """Whether the edit back gives the preset there was."""
    return back(after, dsp).do(after) == before


def _endpoint(preset: Preset, grid: int, kind: str, word: str, value: int, key: int, new: tuple) -> Edit:
    element = preset.element(grid)
    route = preset.routing()[grid // PLACES]
    own = {'split': ('input', (JOIN_ONLY, NEITHER), 14), 'join': ('output', (SPLIT_ONLY, NEITHER), 16)}.get(element.type)
    if element.type == kind:
        path = Preset.path_of(grid) + (20,)
    elif own and own[0] == kind and route.topology in own[1]:
        path = Preset.path_of(grid) + (20, own[2])
    else:
        raise EditError(f'this is no {kind}')
    if isinstance(value, bool) or not 0 <= value <= 127:
        raise EditError(f'there is no such {word}')
    was = preset.value(path + (key,))
    draft = _Draft(preset)
    draft.set(path + (key,), value)
    if value and not preset.value(path + (7, 4)):
        draft.put(path + (7,), _values(new))
    return draft.edit(kind, *(Command(f'set_{kind}', {'block': grid, word: v}) if v else None for v in (value, was)))   # (none: not seen)
