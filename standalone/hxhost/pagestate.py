"""What the pages draw, made from what the session knows: CONTRACT.md section 5. No state here, nothing asked of the Floor.

Checked against HX Edit's own export of 508 presets: names, places, shapes, values, switches, controllers, snapshots.
"""
from __future__ import annotations

import math
import re
from typing import Any, Iterable, Iterator, NamedTuple, Optional

from . import automarks
from .blockids import BlockIds
from .catalog import Catalog, Model, Param
from .dspload import load_of
from .preset import PLACES, Preset
from .view import SessionView

TOPOLOGY = ('A', 'SABJ', 'SAB', 'ABJ', 'AB')                # by the preset's number
INPUTS = ('HD2_AppDSPFlow1Input', 'HD2_AppDSPFlow2Input')   # lane A's and lane B's
OUTPUT = 'HD2_AppDSPFlowOutput'
INPUT_A, OUTPUT_A, SPLIT, JOIN = 0, 9, 10, 19               # places of a DSP; lane B's input and output are in the last two
NODES = {'inputA': (INPUT_A, 0), 'outputA': (OUTPUT_A, 0), 'split': (SPLIT, 0), 'join': (JOIN, 0),
         'inputB': (SPLIT, 1), 'outputB': (JOIN, 1)}        # id -> (place, half)
OWN_ENDS = ('inputB', 'outputB')
NAM = ('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14')
NAM_FULL = 'HD2_AmpNAMA2Full'
IR = re.compile(r'HD2_ImpulseResponse\d{3,4}[A-Za-z]*')
AMP_CAB_KINDS = (18, 33)                                    # an amp with its cab in one block
PEDALS, PEDAL_SWITCH = (1, 2, 3), 13                       # a bypass by EXP n has the footswitch number 13 + n; 13: the toe switch
PREVIEW_SLOT = 128                                          # the User IR slot captures are tried in
EMPTY = {'blocks': [], 'selected': None, 'values': {}, 'captures': [], 'preset': None, 'presets': None, 'snapshots': [],
         'snapshotColors': [], 'snapshot': None, 'undo': None}


def state(view: SessionView, catalog: Catalog, *, captures: Iterable = (), other_captures: Iterable = (),
          version_captures: Iterable = ()) -> dict:
    """The state message's content. captures ({slot, name, icon, gear, id?}), other_captures ({slot, name}) and
    version_captures: what the NAM library knows of the Floor's slots; their slots are left out of the plain IRs."""
    if not view.connected or view.preset is None:
        return {**EMPTY, 'blocks': [], 'values': {}, 'captures': [], 'snapshots': [], 'snapshotColors': []}
    chain, held = _Chain(view, catalog), _Held.of(view.preset)
    captures, others = list(captures), list(other_captures)
    chosen = chain.selected()
    return {
        'blocks': [chain.shown(node) for node in chain.nodes],
        'topology': [_word(route.topology) for route in chain.routes],
        'selected': {'dsp': chosen.dsp, 'id': chosen.id} if chosen else None,
        'values': chosen.values() if chosen else {},
        'assign': _assign(held, chosen) if chosen else None,
        'assignments': _assignments(held, chain),
        **_header(view), **_snapshots(view.preset, held.snapshots), **_undo(view),
        'captures': captures, 'otherCaptures': others, 'versionCaptures': list(version_captures),
        **_irs(view, {c.get('slot') for c in captures + others}),
        'endSettings': None, 'canSetTempo': False, 'tempoSelect': None,         # (their areas say more)
        **_later(),
    }


def grid_of(view: SessionView, dsp: int, id: str) -> int:
    """The grid place of a page's block, input, output, split or join. KeyError without one: also for lane B's input or
    output while the split or the join is there, and the other way round."""
    return _node(view, dsp, id)[0]


def half_of(view: SessionView, dsp: int, id: str) -> int:
    """1 for lane B's own input and output, which share a grid place with the split and the join; else 0 (edits' half)."""
    return _node(view, dsp, id)[1]


def end_selected(view: SessionView) -> Optional[tuple[int, str]]:
    """(dsp, id) of the input, output, split or join that is selected."""
    if view.preset is None or view.selected is None:
        return None
    dsp = view.selected // PLACES
    for id in NODES:
        try:
            if grid_of(view, dsp, id) == view.selected:
                return dsp, id
        except KeyError:                                    # (this path has none)
            continue
    return None


def param_of(view: SessionView, catalog: Catalog, dsp: int, id: str, key: str) -> int:
    """The place of a value (the page's key) among those of a page's block. KeyError without one: also for
    a control the pages show that only the model's other form, mono or stereo, has."""
    node = next((n for n in _Chain(view, catalog).nodes if (n.dsp, n.id) == (dsp, id)), None)
    if node is None or node.model is None or key not in node.model.value_ids:
        raise KeyError(key)
    return node.model.index_of(key)


def param_at(view: SessionView, catalog: Catalog, dsp: int, id: str, key: str) -> Param:
    """The control a page names. KeyError without one."""
    n = param_of(view, catalog, dsp, id, key)
    node = next(n for n in _Chain(view, catalog).nodes if (n.dsp, n.id) == (dsp, id))
    found = next((p for p in node.model.params if p.index == n), None)
    if found is None:
        raise KeyError(key)
    return found


# The pages count the ends of a controller's range as places 0..1 on the control's travel (pane_controls.js turn() and
# ownValueAt()), but for a slot's number; a preset holds them in the value's own unit.
def _by_ratio(p: Param) -> bool:
    return p.min > 0 and p.max / p.min >= 50


def end_shown(p: Param, value: Any) -> Any:
    if p.id == 'Index' or isinstance(value, bool) or not isinstance(value, (int, float)) or not p.max > p.min:
        return value
    share = math.log(value / p.min) / math.log(p.max / p.min) if _by_ratio(p) and value > 0 else (value - p.min) / (p.max - p.min)
    return min(1.0, max(0.0, share))


def end_meant(p: Param, share: Any) -> Any:
    if p.id == 'Index':
        return int(share)
    if p.kind == 'switch' or isinstance(p.default, bool):
        return share >= 0.5
    if p.kind == 'steps' or p.whole:
        return p.min + round(share * (p.max - p.min))
    return p.min * (p.max / p.min) ** share if _by_ratio(p) else p.min + share * (p.max - p.min)


# ------------------------------------------------------------------------------------------------------- the chain

class _Node:
    """One thing on the chain: what the pages call it, and what the preset and the catalog say of it."""

    def __init__(self, dsp: int, id: str, grid: int, model: Optional[Model], numbers: list, symbol: str, **more: Any):
        self.dsp, self.id, self.grid, self.model, self.numbers, self.symbol, self.more = dsp, id, grid, model, numbers, symbol, more

    def value(self, key: str) -> Any:
        """A value by its name; the model's default where the preset keeps none (an input set to None)."""
        if self.model is None or key not in self.model.value_ids:
            return None
        n = self.model.index_of(key)
        return (self.numbers if n < len(self.numbers) else self.model.defaults)[n]

    def keys(self) -> list:
        """The names of the values a page shows."""
        out = []
        for p in self.model.params if self.model else ():
            out.append(p.id)
            if p.sync:
                out += [self.model.value_ids[p.sync[name]] for name in ('switch', 'note')]
        return out

    def values(self) -> dict:
        found = ((key, self.value(key)) for key in self.keys())
        leads = {f'@{end}': self.more[end] for end in ('input', 'output') if end in self.more}      # (a control of the pages, no value of the model)
        return {**{key: value for key, value in found if isinstance(value, (bool, int, float))}, **leads}


class _Chain:
    def __init__(self, view: SessionView, catalog: Catalog):
        self.view, self.catalog = view, catalog
        self.ids = _ids(view)
        self.routes = view.preset.routing()
        blocks: tuple = ([], [])
        for block in view.preset.blocks():
            blocks[block.dsp].append(block)
        self.nodes = [node for route in self.routes for node in (*self._ends(route), *self._blocks(blocks[route.dsp]))]

    def _ends(self, route: Any) -> Iterator[_Node]:
        for id, lane, input in zip(('inputA', 'inputB'), (0, 1), route.inputs):
            yield self._end(route.dsp, id, INPUTS[lane], input.values, lane, input=input.source)
        for id, junction, unused in (('split', route.split, 0), ('join', route.join, 8)):
            model = self.catalog.get(junction.model)
            yield _Node(route.dsp, id, junction.grid, model, junction.values, model.base if model else str(junction.model),
                        position=junction.place - 1 if junction.used else unused, path=0, enabled=junction.enabled)
        for id, lane, output in zip(('outputA', 'outputB'), (0, 1), route.outputs):
            yield self._end(route.dsp, id, OUTPUT, output.values, lane, output=output.target)

    def _end(self, dsp: int, id: str, symbol: str, numbers: list, lane: int, **route: int) -> _Node:
        return _Node(dsp, id, dsp * PLACES + NODES[id][0], self.catalog.by_symbol.get(symbol), numbers, symbol,
                     position=None, path=0, enabled=True, **route)

    def _blocks(self, blocks: list) -> list:
        out = []
        for block in blocks:
            model = self.catalog.get(block.model)
            node = _Node(block.dsp, self.ids.name_at(block.grid), block.grid, model, block.values,
                         model.base if model else f'Model{block.model}', position=block.place, path=block.lane, enabled=block.enabled)
            if (load := load_of(block, self.catalog)) is not None:
                node.more['load'] = round(load, 2)
            if form := self.catalog.form_of(block):
                node.more['form'] = form
            if lacks := lacks_of(model):
                node.more['lacks'] = lacks
            if block.kind in AMP_CAB_KINDS:
                node.more['cab'] = True
            if self.view.preset.left_out(block.grid):
                node.more['snapshotOff'] = True
            slot = node.value('Index')
            slot = slot if type(slot) is int else None
            if node.symbol in NAM or IR.fullmatch(node.symbol):
                node.more['slot'] = slot
            if node.symbol == NAM_FULL:
                node.more['fullModel'] = slot
            if node.symbol in automarks.VERSIONS and automarks.mark(self.view.preset, block.grid) == automarks.VERSIONS[node.symbol]:
                node.more['auto'] = True
            out.append(node)
        return sorted(out, key=lambda node: int(node.id[5:]))

    def shown(self, node: _Node) -> dict:
        own = {'values': node.values()} if node.id in ('split', 'join') else {}
        return {'dsp': node.dsp, 'id': node.id, 'model': node.symbol, **node.more, **own}

    def selected(self) -> Optional[_Node]:
        grid = self.view.selected
        if grid is None:
            return None
        there = [node for node in self.nodes if node.grid == grid]
        return next((node for node in there if node.id not in NODES or _there(self.routes[node.dsp].topology, node.id)), None)


def lacks_of(model: Optional[Model]) -> list:
    """The controls of a model that this form of it has not (Detector is a stereo block's), and those the Floor has in none."""
    return [name for name, _ in model.others if not name.startswith('@')] if model else []


def _ids(view: SessionView) -> BlockIds:
    """The session's names for the blocks; without them, or without one of these blocks, as at a load."""
    ids = getattr(view, 'ids', None)
    if ids is not None and {grid for grid, _ in ids.numbers} == {block.grid for block in view.preset.blocks()}:
        return ids
    return BlockIds.of(view.preset)


def _word(topology: int) -> Optional[str]:
    return TOPOLOGY[topology] if 0 <= topology < len(TOPOLOGY) else None


def _there(topology: int, id: str) -> bool:
    """Whether an input, output, split or join is part of a path of this shape."""
    word = _word(topology) or 'A'
    return {'split': word.startswith('S'), 'join': word.endswith('J'), 'inputB': 'B' in word and not word.startswith('S'),
            'outputB': 'B' in word and not word.endswith('J')}.get(id, True)


def _node(view: SessionView, dsp: int, id: str) -> tuple:
    if view.preset is None or dsp not in (0, 1):
        raise KeyError(id)
    if id in NODES:
        if not _there(view.preset.value((dsp, 21)), id):
            raise KeyError(id)
        place, half = NODES[id]
        return dsp * PLACES + place, half
    grid = _ids(view).grid_of(dsp, id)
    if grid is None:
        raise KeyError(id)
    return grid, 0


# ------------------------------------------------------------------------------------------------- the chosen block

class _Held(NamedTuple):
    """What is read once for all blocks: to read it is most of a state's work."""
    switches: list
    controllers: list
    snapshots: list

    @classmethod
    def of(cls, preset: Preset) -> '_Held':
        return cls(preset.switches(), preset.controllers(), preset.snapshots())


def _assign(preset: _Held, node: _Node) -> dict:
    """What moves the chosen block's values and its bypass, and what each snapshot holds of it."""
    half = NODES.get(node.id, (0, 0))[1]                    # (1: lane B's own input or output, at the split's or the join's place)
    keys, value_ids = set(node.keys()), node.model.value_ids if node.model else ()
    controls, numbers, footswitch = {}, {}, {}
    for switch in preset.switches:
        if not half and switch.grid == node.grid and switch.kind == 'bypass':
            footswitch = {'index': switch.switch + 1, 'ledColor': switch.colour, 'momentary': bool(switch.momentary),
                          'enabled': bool(switch.lit)}
            if switch.own_label:
                footswitch['label'] = switch.label
            if switch.own_colour is not None:
                footswitch['color'] = switch.own_colour
            break
    for held in preset.controllers:
        if held.grid != node.grid:
            continue
        if held.param is None:
            if half:
                continue
            if held.cc is not None:
                footswitch['cc'] = held.cc
            elif held.source in PEDALS:
                footswitch.setdefault('index', PEDAL_SWITCH + held.source)
                footswitch.update((key, held) for key, held in (('position', held.position), ('wait', held.wait)) if held is not None)
        elif held.half == half and held.param < len(value_ids) and value_ids[held.param] in keys:
            key = value_ids[held.param]
            control = next((p for p in node.model.params if p.index == held.param), None)
            low, high = (end_shown(control, end) if control else end for end in (held.low, held.high))
            controls[key] = {'controller': held.source, 'min': low, 'max': high,
                             **({'cc': held.cc} if held.cc is not None else {}), **({'snapshotOff': True} if held.left_out else {})}
            numbers[held.number] = key
    snapshots = []
    for snapshot in preset.snapshots:
        on = {'on': bool(snapshot.bypass[node.grid])} if node.id not in ('inputA', 'outputA', 'join', *OWN_ENDS) else {}
        snapshots.append({**on, 'values': {key: snapshot.values[n] for n, key in numbers.items() if n in snapshot.values}})
    return {'dsp': node.dsp, 'id': node.id, 'controls': controls, 'footswitch': footswitch, 'snapshots': snapshots}


def _assignments(preset: _Held, chain: _Chain) -> list:
    """Every assignment of the preset's blocks, in the order of the chain: of an on and off without a key, then by value.
    {dsp, id, key?, controller | index, cc?, snapshotOff?}, the numbers as in assign."""
    assigned = {held.grid for held in (*preset.switches, *preset.controllers)}
    found = []
    for node in chain.nodes:
        if node.grid not in assigned:
            continue
        kept = _assign(preset, node)
        at, switch = {'dsp': node.dsp, 'id': node.id}, kept['footswitch']
        if 'index' in switch or 'cc' in switch:
            found.append({**at, **{key: switch[key] for key in ('index', 'cc') if key in switch}})
        for key, held in kept['controls'].items():
            found.append({**at, 'key': key, **{name: held[name] for name in ('controller', 'cc', 'snapshotOff') if name in held}})
    return found


# ------------------------------------------------------------------------------------------------------- the preset

def _header(view: SessionView) -> dict:
    place, looking = view.place, view.looking
    names = [str(name).strip()[:32] for name in view.names] if view.names and len(view.names) == 128 else None
    if names and not (place and 0 <= place.number < 128 and names[place.number] == place.name.strip()):
        names = None                                        # (another setlist's, or a name not stored yet)
    look = None
    if looking:
        look = {'setlist': looking.setlist, 'state': looking.state}
        if looking.state == 'ok':
            look['names'] = [str(name).strip()[:32] for name in looking.names]
    # (which setlist's names are at hand: the pages wait for the one they asked for)
    shown = looking.setlist if looking and looking.state != 'failed' else place.setlist if place else None
    tempo = view.preset.tempo
    return {'preset': {'setlist': place.setlist, 'number': place.number, 'name': place.name} if place else None,
            'presets': names, 'setlists': {'names': list(view.setlists), 'shown': shown} if view.setlists else None,
            'looking': look, 'tempo': tempo if isinstance(tempo, (int, float)) else None}


def _snapshots(preset: Preset, found: list) -> dict:
    return {'snapshots': [s.name for s in found], 'snapshot': preset.current_snapshot,
            'snapshotColors': [s.colour if type(s.colour) is int and 0 <= s.colour <= 11 else None for s in found]}


def _undo(view: SessionView) -> dict:
    undo = view.undo
    return {'checksLoads': True, 'undo': undo.can_undo, 'redo': undo.can_redo, 'undoAt': undo.at, 'undoSize': None, 'changed': view.changed, 'leftUnsaved': view.left_unsaved,
            'unsaved': view.unsaved, 'presetUnsaved': view.unsaved,       # (the areas say the first of theirs too)
            'loads': undo.loads, 'saved': {'key': undo.saved_key, 'at': undo.saved_at, 'n': undo.saves} if undo.saved_key else None}


def _irs(view: SessionView, taken: set) -> dict:
    """The User IRs by the number a block's Index has: from 1, where the Floor's list counts from 0."""
    names = {entry.index + 1: str(entry.name)[:64] for entry in view.irs}
    preview = names.pop(PREVIEW_SLOT, None)
    return {'irs': [{'slot': slot, 'name': name or f'IR {slot}'} for slot, name in sorted(names.items()) if slot not in taken],
            'slot128': {'name': preview} if preview else None}


def _later() -> dict:
    """Fields of what is not here yet, with the values that show nothing."""
    return {'presetRenameReady': False, 'presetRename': None, 'pendingName': None, 'slotsPlayed': [], 'clearing': None, 'clearNote': None, 'slotsNote': None, 'gridEdit': None,
            'snapJob': None, 'metronomeUnsaved': False, 'lookRedo': False, 'lookMarks': None, 'previewing': False,
            'previewEnded': None, 'numbering': 'number', 'blockNames': True}
