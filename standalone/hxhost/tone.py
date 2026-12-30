"""A preset as HX Edit's files hold it, the "tone", and back.

A tone names models and values by their symbols (catalog.py) where the Floor's bytes have numbers and places. Compared with HX
Edit's own export of the same 508 presets: every field is equal, but for the NAM blocks, which HX Edit writes under another
model's name and without their values. Floats are written with as few digits as give the same 32 bits back; HX Edit writes six.

What a tone cannot hold: the firmware that stored the preset, the order of a preset's controllers and of a switch's uses after
the first, and leftovers in unused places. A preset made from a tone gets the form firmware 3.80 stores.
Seen in no preset, so by their names alone: the values of the commands 3, 8 to 11, 13 to 17, 20 and 21, the command positions of
the toe switch, EXP 2 and 3 and the Variax knobs, that section 10's list 13 is "@no_snapshot_bypass", turned round, that a
controller's 13 is "@snapshot_disable", and that what moves lane B's own input and output stands under "inputB" and "outputB".
The blocks no preset at hand holds (Model.seen) are as Catalog.body() makes them: the Floor's own have the same bytes, and it takes them in
a whole preset (live/blocks1.py). A 1 Switch Looper and a Shuffling Looper have the 6 Switch Looper's form with their own values, a
Shuffling Looper's with two more that files do not name (Model.unnamed); a send, a return and a stereo FX loop that of any other block,
the loop counting one value less for its trails, as a mono one does. A dual IR is refused: how it names its two IRs is not known.
"""
from __future__ import annotations

import struct
from typing import Any, Iterator, Optional

from .blockids import BlockIds
from .catalog import LOOPER, Catalog, Model
from .preset import (MIDI, NO_CONTROLLER, PLACES, Block, Items, Leaf, Pairs, Preset, PresetError, block_of, grid_of, node_of)

FIRMWARE = 0x03800020                                       # the version a new preset names as the one that stored it
NAMES = {'inputA': 0, 'outputA': 9, 'split': 10, 'join': 19}
OWN_ENDS = {'inputB': 10, 'outputB': 19}                    # lane B's, at the split's and the join's place
TOPOLOGY = ('A', 'SABJ', 'SAB', 'ABJ', 'AB')
INPUTS = ('HD2_AppDSPFlow1Input', 'HD2_AppDSPFlow2Input')
OUTPUT, SPLIT, JOIN = 'HD2_AppDSPFlowOutput', 'HD2_AppDSPFlowSplitY', 'HD2_AppDSPFlowJoin'
TYPES = {1: 0, **{n: 0 for n in (2, 3, 4, 5, 6, 7, 27, 28, 29, 30)}, 13: 7, 14: 7, 21: 5, 8: 7, 9: 7, 10: 7, 11: 7, 12: 7, 15: 2, 16: 4, 17: 1, 18: 3, 19: 5, 20: 5, 22: 6, 23: 8, 25: 0, 26: 0, 31: 2, 32: 4, 33: 3}
ENGINE, ENGINE_KNOBS = 'HD2_AmpNAMEngine', [0.5] * 6 + [False]     # what the engine has beside its number, never shown
# The models whose names HX Edit without the NAM blocks gives them in its files, all their values left out.
NAM_AS = {'HelixPlugin_AppDSPFlow1Input': 'HD2_AmpNAMLite', 'HelixFx_AppDSPFlowOutput': 'HD2_AmpNAMA2Full',
          'HelixStomp_AppDSPFlowInput': 'HD2_AmpNAMLite16', 'HelixStomp_AppDSPFlowOutputMain': 'HD2_AmpNAMEngine',
          'HD2_MikeFiller1': 'HD2_AmpNAMLite14', 'HD2_MikeFiller6': 'HD2_AmpNAMPedal'}
DUAL_IR = 21                                                # a block's kind
SNAPSHOTS, ROWS, NO_POSITION, SWITCHES, SOURCES = 8, 64, 24, 13, 20
PEDAL_SWITCH = 13                                           # a bypass by EXP n has the switch number 13 + n
FIRST_SWITCH, SWITCH_COMMANDS = 5, 12                       # controller and command positions: footswitch n is 5 + n
BYPASS_USE, VALUE_USE, COMMAND_USE = 1, 2, 3
WORD = 0xFFFFFFFF

COMMANDS = (*(f'commandInst{n}' for n in range(1, 7)), *(f'commandFS{n}' for n in range(1, 13)), 'commandExpSwitch',
            *(f'commandExpPedal{n}' for n in range(1, 4)), 'commandVariaxVol', 'commandVariaxTone')
_CC, _BANK = ('@channel', '@cc'), ('@channel', '@bank0', '@bank32', '@program')
_KEYS, _TOGGLE, _PRESS = ('@modifier1', '@modifier2', '@modifier3', '@keystroke'), ('@initial', '@toggle', '@current'), ('@behavior', '@press', '@relhold')
FIELDS = {1: (*_CC, '@value'), 2: (*_CC, *_TOGGLE), 3: (*_CC, '@min', '@max'), 4: (*_BANK, '@current'),
          5: ('@channel', '@note', '@velocity', '@noteoff', '@pending'), 6: ('@message',), 7: ('@select',), 8: ('@select', '@waittime'),
          9: ('@value',), 10: ('@min', '@max'), 11: _TOGGLE, 12: _KEYS, 13: (*_KEYS, '@waittime'), 14: ('@preset',), 15: _PRESS, 16: _PRESS,
          17: ('@function', '@waittime'), 18: (*_CC, '@value', '@waittime'), 19: (*_BANK, '@waittime'), 20: ('@message', '@waittime'),
          21: ('@value', '@waittime')}
ALWAYS_MOMENTARY = (1, 5, 6)                                # commands whose snapshots do not say "@fs_momentary"
HOTKEY, HOTKEY_LAST = 12, 1                                 # a hotkey's fifth value: 1 in all of them, in no file

_DT = ('channel', 'topology', 'poweramp', 'tubeconfig', 'reverb', 'revmix', '12ax7boost', 'feedbackcap', 'bplusvoltage')
_CAB = ('speaker', 'mic', 'distance', 'userir', 'lowcut', 'hicut', 'flatlevel', 'speakerlevel', 'irlevel', 'color')
_VARIAX = {'model': 45, 'volumeknob': 46, 'toneknob': 47, 'lockctrls': 48, 'customtuning': 49, 'magmode': 56,
           **{f'str{n}tuning': 49 + n for n in range(1, 7)}, **{f'str{n}level': 110 + n for n in range(1, 7)}}
# {part of the tone: {name: the preset setting's number}}
SETTINGS = {'global': {'@tempo': 16, '@guitarinputZ': 30, '@guitarpad': 134, '@PowercabSelect': 380, '@DtSelect': 381,
                       '@PowercabMode': 252, '@PowercabVoicing': 253},
            'variax': {f'@variax_{name}': number for name, number in _VARIAX.items()},
            **{part: {f'@dt_{name}': first + n for n, name in enumerate(_DT)} for part, first in (('dt0', 326), ('dt1', 335), ('dtdual', 344))},
            **{part: {f'@powercab_{name}': first + n for n, name in enumerate(_CAB)}
               for part, first in (('powercab0', 254), ('powercab1', 266), ('powercabdual', 278))}}
PART_MODELS = {'variax': '@variax', 'dt0': '@dt', 'dt1': '@dt', 'dtdual': '@dt', 'powercab0': '@powercab', 'powercab1': '@powercab', 'powercabdual': '@powercab'}
# The order in which 3.80 stores them, and the values of a new preset.
_NEW_CAB = (0, 0, 3.0, 0, 19.9, 20100.0, 0.0, -15.0, -18.0, 0)
_NEW_DT = (0, 0, 1, 0, True, 0.25, 0, 0, 0)
DEFAULTS = {16: 120.0, 45: 0, 46: -0.1, 47: -0.1, 48: 0, 49: False, **{n: 0 for n in range(50, 56)}, 56: True, 30: 0,
            **{n: 1.0 for n in range(111, 117)}, 252: 0, 253: 0,
            **{first + n: value for first in (254, 266, 278) for n, value in enumerate((*_NEW_CAB, 0, 0)) if first + n < 288},
            **{first + n: value for first in (326, 335, 344) for n, value in enumerate(_NEW_DT)}, 380: 2, 381: 0, 134: 0}


class ToneError(PresetError):
    """This tone is no preset of a Helix Floor. The text says why, for the player."""


def short(value: Any) -> Any:
    """A float with the fewest digits that give the same 32 bits; anything else as it is."""
    if not isinstance(value, float):
        return value
    bits = struct.pack('<f', value)
    return next(found for n in range(6, 10) if struct.pack('<f', found := float(f'{value:.{n}g}')) == bits)


def _text(value: Any) -> str:
    return value.decode('utf-8', 'replace').rstrip('\0') if isinstance(value, bytes) else str(value or '').rstrip('\0')


# ------------------------------------------------------------------------------------------------- preset -> tone

def tone_of(preset: Preset, catalog: Catalog) -> dict:
    """The tone of a preset. ToneError for a block whose model the catalog does not know."""
    return _Writer(preset, catalog).tone()


def block_entry(element: dict, catalog: Catalog) -> tuple[dict, Optional[dict]]:
    """(entry, its cab's entry or None) of a block alone, {19: 6, 20: body}: as in a tone, without a place."""
    return _Writer(None, catalog).block(block_of(element))


class _Writer:
    """preset: None for block() alone."""

    def __init__(self, preset: Optional[Preset], catalog: Catalog):
        self.preset, self.catalog = preset, catalog
        self.values: dict = {}                              # {(grid, half): the names of its values in order}
        self.cabs: dict = {}                                # {a block's grid: its cab's name}

    def tone(self) -> dict:
        self.ids = BlockIds.of(self.preset)
        out: dict = {f'dsp{dsp}': self._dsp(dsp) for dsp in (0, 1)}
        settings = self.preset.settings
        for part, names in SETTINGS.items():
            out[part] = {name: short(settings.get(number, DEFAULTS[number])) for name, number in names.items()}
            if part in PART_MODELS:
                out[part]['@model'] = PART_MODELS[part]
        out['global'].update(self._global())
        self._switches(out)
        self._controllers(out)
        self._commands(out)
        for n in range(SNAPSHOTS):
            out[f'snapshot{n}'] = self._snapshot(n, out)
        hashes = self.preset.ir_hashes
        if hashes:
            out['irUuidTable'] = {f'{n:03d}': text for n, text in enumerate(hashes)}
        return out

    def _model(self, number: int) -> Model:
        model = self.catalog.get(number)
        if model is None:
            raise ToneError(f'the preset has a model this HX Edit does not know (number {number})')
        return model

    def _named(self, grid: int, half: int, model: Optional[Model], values: list) -> dict:
        ids = model.value_ids if model else ()
        self.values[grid, half] = ids
        return {name: short(value) for name, value in zip(ids, values)}

    def _dsp(self, dsp: int) -> dict:
        out, first = {}, dsp * PLACES
        route = self.preset.routing()[dsp]
        for lane, (name, grid) in enumerate((('inputA', first), ('inputB', first + 10))):
            model, end = self.catalog.find(INPUTS[lane]), route.inputs[lane]
            out[name] = {'@model': model.base, '@input': end.source,
                         **self._named(grid, lane, model, end.values or list(model.defaults))}
        for lane, (name, grid) in enumerate((('outputA', first + 9), ('outputB', first + 19))):
            model, end = self.catalog.find(OUTPUT), route.outputs[lane]
            out[name] = {'@model': model.base, '@output': end.target,
                         **self._named(grid, lane, model, end.values or list(model.defaults))}
        for name, node, unused in (('split', route.split, 0), ('join', route.join, 8)):
            model = self._model(node.model)
            out[name] = {'@model': model.base, '@enabled': node.enabled, '@no_snapshot_bypass': self._apart(node.grid),
                         '@position': node.place - 1 if node.used else unused, **self._named(node.grid, 0, model, node.values)}
        out['split']['bypass'] = not route.split.enabled    # (as HX Edit writes it: an unused split can hold another value)
        cabs = 0
        for block in self.preset.blocks():
            if block.dsp != dsp:
                continue
            entry, cab = self.block(block)
            entry.update({'@no_snapshot_bypass': self._apart(block.grid), '@path': block.lane, '@position': block.place})
            if cab:
                entry['@cab'] = self.cabs[block.grid] = f'cab{cabs}'
                out[f'cab{cabs}'] = cab
                cabs += 1
            out[self.ids.name_at(block.grid)] = entry
        return out

    def block(self, block: Block) -> tuple[dict, Optional[dict]]:
        """(the block's entry without its place, its cab's or None)"""
        model = self._model(block.model)
        if block.kind not in TYPES:
            raise ToneError(f'the preset has a block of an unknown kind ({block.kind})')
        entry = {'@model': model.base, '@enabled': block.enabled, '@type': TYPES[block.kind], **self._named(block.grid, 0, model, block.values)}
        if {model.base + form for form in ('Mono', 'Stereo')} <= self.catalog.by_symbol.keys():
            entry['@stereo'] = bool(model.stereo)
        entry.update({name: short(value) for name, value in model.others if name not in entry and name[0] != '@'})
        if model.kind == 17:
            entry['@bypassvolume'] = 1.0
        if block.ir_hash is not None:
            entry['@uuid'] = block.ir_hash
        if not block.cab_values:
            return entry, None
        cab = self._model(block.cab)
        return entry, {'@model': cab.base, '@enabled': True, **self._named(block.grid, 1, cab, block.cab_values)}

    def _apart(self, grid: int) -> bool:
        return not self.preset.value((10, 13, grid), True)

    def _global(self) -> dict:
        grid = self.preset.selection
        dsp, place = divmod(grid, PLACES)
        shapes = [TOPOLOGY[route.topology] for route in self.preset.routing()]
        out = {'@model': '@global_params', '@topology0': shapes[0], '@topology1': shapes[1], '@pedalstate': self.preset.value((3, 7), 2),
               '@current_snapshot': self.preset.current_snapshot, '@cursor_dsp': dsp, '@cursor_group': self._name(grid) or ''}
        if 1 <= place <= 8 or 11 <= place <= 18:
            out.update({'@cursor_path': int(place > 10), '@cursor_position': place - (11 if place > 10 else 1)})
        return out

    def _name(self, grid: int, half: int = 0) -> Optional[str]:
        place = grid % PLACES
        if half and grid in self.cabs:
            return self.cabs[grid]
        names = OWN_ENDS if half and place in OWN_ENDS.values() else NAMES
        return next((name for name, there in names.items() if there == place), None) or self.ids.name_at(grid)

    def _at(self, out: dict, part: str, grid: int, half: int = 0) -> dict:
        """The entry of a grid place in "footswitch", "controller", or a snapshot's."""
        name = self._name(grid, half)
        if name is None:                                    # (left behind by a block that went)
            return {}
        return out.setdefault(part, {}).setdefault(f'dsp{grid // PLACES}', {}).setdefault(name, {})

    def _value_at(self, out: dict, part: str, target: dict, grid: int) -> dict:
        names = self.values.get((grid, target.get(28, 0)), ())
        param = target[29]
        if param >= len(names):
            return {}
        return self._at(out, part, grid, target.get(28, 0)).setdefault(names[param], {})

    @staticmethod
    def _lamp(use: dict, first: bool) -> dict:
        what = use[11]
        out = {'@fs_enabled': what[7], '@fs_label': _text(what[5]), '@fs_ledcolor': what[6], '@fs_momentary': use[12]}
        if use[13]:
            out['@fs_customlabel'] = _text(use[14])
        if use[15]:
            out['@fs_customcolor'] = use[16]
        if first:
            out['@fs_primary'] = True
        return out

    def _switches(self, out: dict) -> None:
        for n, m, use in self.preset._uses((3, 8)):
            what, lamp = use[11], self._lamp(use, m == 0)
            if what[0] == BYPASS_USE:
                self._at(out, 'footswitch', what[8]).update({'@fs_index': n + 1, **lamp})
            elif what[0] == VALUE_USE:
                self._value_at(out, 'controller', what[9], what[8]).update(lamp)
            elif what[0] == COMMAND_USE:
                out.setdefault(COMMANDS[FIRST_SWITCH + n + 1], {}).update(lamp)

    def _controllers(self, out: dict) -> None:
        self.numbers = {}                                   # {controller number: (grid, target)}
        for _, _, (number, what) in ((n, m, (use[0], use[1])) for n, m, use in self.preset._uses((4,))):
            if what.get(6) is None:                         # of a block's bypass
                entry = self._at(out, 'footswitch', what[5])
                if what[0] == MIDI:
                    entry['@cc'] = what[1]
                else:
                    entry.update({'@fs_index': PEDAL_SWITCH + what[0], '@position': what.get(9), '@wait': what.get(10),
                                  '@overthresh': what.get(11), '@behavior': what.get(12)})
                continue
            self.numbers[number] = (what[5], what[6])
            entry = self._value_at(out, 'controller', what[6], what[5])
            entry.update({'@controller': what[0], '@min': short(what[2]), '@max': short(what[3]), '@snapshot_disable': what.get(13, False)})
            if what[0] == MIDI:
                entry['@cc'] = what[1]

    def _commands(self, out: dict) -> None:
        for command in self.preset.commands():
            entry = out.setdefault(COMMANDS[command.position], {})
            entry['@command'] = command.kind
            entry.update(zip(FIELDS.get(command.kind, ()), command.numbers[1:]))

    def _snapshot(self, n: int, tone: dict) -> dict:
        held = self.preset.value((10, 10, n))
        out: dict = {'@name': _text(held[4]), '@tempo': short(held[5]), '@valid': held[0], '@pedalstate': held[11], '@ledcolor': held[12],
                     '@custom_name': held[14]}
        for block in self.preset.blocks():
            out.setdefault('blocks', {}).setdefault(f'dsp{block.dsp}', {})[self.ids.name_at(block.grid)] = held[3][block.grid][1]
        for route in self.preset.routing():
            if route.split.used:
                out.setdefault('blocks', {}).setdefault(f'dsp{route.dsp}', {})['split'] = held[3][route.split.grid][1]
        for lit, number, value in held[2]:
            if number in self.numbers:
                grid, target = self.numbers[number]
                self._value_at(out, 'controllers', target, grid).update({'@fs_enabled': lit, '@value': short(value)})
        kinds = {command.position: command.kind for command in self.preset.commands()}
        for position, lit, numbers in held[1]:
            if position in kinds:
                entry = out.setdefault('commands', {}).setdefault(COMMANDS[position], {})
                entry['@fs_enabled'] = lit
                if FIRST_SWITCH < position <= FIRST_SWITCH + SWITCH_COMMANDS and kinds[position] not in ALWAYS_MOMENTARY:
                    entry['@fs_momentary'] = int(tone[COMMANDS[position]].get('@fs_momentary', False))
                entry.update(zip(FIELDS.get(kinds[position], ()), numbers[1:]))
        return out


# ------------------------------------------------------------------------------------------------- tone -> preset

def preset_of(tone: dict, catalog: Catalog, build: str = '', metronome: Optional[bytes] = None) -> tuple[Preset, list[str]]:
    """(the preset of a tone, what the player should know about it). ToneError where the Floor has no such model or place.
    build: the "build_sha" beside the tone. metronome: the preset's own (section 13), which no tone holds."""
    if not isinstance(tone, dict) or not all(isinstance(tone.get(f'dsp{dsp}'), dict) for dsp in (0, 1)):
        raise ToneError('the file holds no preset')
    reader = _Reader(tone, catalog)
    try:
        sections = reader.sections(_text(build))
        return stored({**sections, 13: metronome} if metronome else sections), reader.notes
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, struct.error) as error:
        if isinstance(error, ToneError):
            raise
        if isinstance(error, PresetError):
            raise ToneError(str(error)) from error
        raise ToneError('the preset in the file is damaged') from error


# Lists and maps whose length 3.80 writes in two bytes however short they are.
_WIDE = ((0, 22), (1, 22), (4,), (2, 0), (2, 1), (5,), (10, 13), (12,))


def stored(sections: dict) -> Preset:
    """Plain sections as the preset 3.80 would store."""
    def widen(node: Any) -> Any:
        return type(node)(node.items, 2)
    tree = node_of(sections)
    for path in _WIDE:
        if path[0] in sections:
            node = tree
            for key in path:
                node = node.get(key)
            tree = _put(tree, path, widen(node))
    kinds = Items(tuple(Leaf(n, b'\xd1' + struct.pack('>h', n)) for n in sections[2][0]), 2)
    numbers = Items(tuple(Items(tuple(Leaf(n, b'\xcc' + struct.pack('>B', n)) for n in row)) for row in sections[2][1]), 2)
    tree = _put(_put(tree, (2, 0), kinds), (2, 1), numbers)
    shots = tree.get(10).get(10)
    shots = Items(tuple(Pairs(tuple((k, widen(v) if k.value in (1, 2, 3) else v) for k, v in shot.items)) for shot in shots.items))
    return Preset.decode(Preset(_put(tree, (10, 10), shots)).encode())


def _put(node: Any, path: tuple, new: Any) -> Any:
    return new if not path else node.put(path[0], _put(node.get(path[0]), path[1:], new))


def _counted(values: list, short_by: int = 0) -> dict:
    return {2: len(values), 3: len(values) - short_by, 4: values}


def _z(text: Any) -> str:
    return _text(text) + '\0'


def _like(default: Any, value: Any) -> Any:
    """A file's value in the type the preset has there."""
    if value is None or isinstance(value, str):
        raise ToneError('a value that is no number')
    if isinstance(default, bool):
        return bool(value)
    return int(value) if isinstance(default, int) else float(value)


def element_of(entry: dict, cab: Optional[dict], catalog: Catalog) -> tuple[dict, list[str]]:
    """(the block of an entry without a place, {19: 6, 20: body}, what the player should know about it). ToneError where the
    Floor has no such model."""
    reader = _Reader({}, catalog)
    try:
        return reader.element(0, entry, cab), reader.notes
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, struct.error) as error:
        if isinstance(error, ToneError):
            raise
        raise ToneError(f'it is damaged ({type(error).__name__}: {error})') from error


class _Reader:
    def __init__(self, tone: dict, catalog: Catalog):
        self.tone, self.catalog, self.notes = tone, catalog, []
        self.grids: dict = {}                               # {(dsp, name): grid}
        self.halves: dict = {(dsp, name): dsp * PLACES + place for dsp in (0, 1) for name, place in OWN_ENDS.items()}
        # (the same of a second half: lane B's own input and output, which share a grid place with the split and the join, and cabs)
        self.names: dict = {}                               # {(grid, half): (names, defaults) of its values}
        self.elements = [[{19: 8, 20: None} for _ in range(PLACES)] for _ in (0, 1)]

    def sections(self, build: str) -> dict:
        shapes = [TOPOLOGY.index(self._global().get(f'@topology{dsp}', 'A')) for dsp in (0, 1)]
        for dsp in (0, 1):
            self._dsp(dsp, shapes[dsp])
        kinds, numbers = self._commands()
        switches, controllers = self._switches(), self._controllers()
        out = {7: {36: 'P21\0', 35: FIRMWARE, 37: build + '\0'}, 0: {21: shapes[0], 22: self.elements[0]},
               1: {21: shapes[1], 22: self.elements[1]}, 3: {7: self._global().get('@pedalstate', 2), 8: switches}, 4: controllers,
               2: {0: kinds, 1: numbers}, 5: self._settings(), 6: {98: self._selection(), 26: 0}, 10: self._snapshots(kinds)}
        table = self.tone.get('irUuidTable')
        if table:
            out[12] = [_z(table.get(f'{n:03d}')) for n in range(128)]
        return out

    def _global(self) -> dict:
        return self.tone.get('global') or {}

    def _find(self, symbol: str, stereo: bool = False) -> Model:
        lost = symbol in NAM_AS
        try:
            model = self.catalog.find(NAM_AS.get(symbol, symbol), stereo)
        except KeyError:
            raise ToneError(f'this Floor has no model {NAM_AS.get(symbol, symbol)}') from None
        if lost and model.symbol != ENGINE:
            self.notes.append('HX Edit left out which capture a NAM block plays, and its knobs: choose the capture again.')
        return model

    # -- the chain
    def _values(self, grid: int, half: int, model: Model, entry: dict) -> list:
        self.names[grid, half] = (model.value_ids, model.defaults)
        return [_like(default, entry.get(name, default)) for name, default in zip(model.value_ids, model.defaults)]

    def _end(self, part: dict, name: str, grid: int, lane: int, route: str, key: int, symbol: str) -> dict:
        entry = part.get(name) or {}
        model, number = self.catalog.find(symbol), int(entry.get(route, 0))
        if entry.get('@model', symbol) != symbol:
            raise ToneError(f"a Helix Floor has no {entry['@model']}")
        values = self._values(grid, lane, model, entry)
        return {key: number, 7: _counted(values if number else [])}

    def _dsp(self, dsp: int, shape: int) -> None:
        part, places, first = self.tone[f'dsp{dsp}'], self.elements[dsp], dsp * PLACES
        for name, place in NAMES.items():
            self.grids[dsp, name] = first + place
        used = {'split': shape in (1, 2), 'join': shape in (1, 3)}
        places[0] = {19: 0, 20: self._end(part, 'inputA', first, 0, '@input', 5, INPUTS[0])}
        places[9] = {19: 1, 20: self._end(part, 'outputA', first + 9, 0, '@output', 6, OUTPUT)}
        lane_b = {'split': (14, self._end(part, 'inputB', first + 10, 1, '@input', 5, INPUTS[1])),
                  'join': (16, self._end(part, 'outputB', first + 19, 1, '@output', 6, OUTPUT))}
        for name, kind, symbol, key, unused in (('split', 2, SPLIT, 15, 0), ('join', 3, JOIN, 17, 8)):
            entry = part.get(name) or {}
            model = self._find(entry.get('@model', symbol))
            place = int(entry.get('@position', unused)) + 1
            if not 1 <= place <= 9:
                raise ToneError('a split or a mixer at a place the Floor does not have')
            grid = first + NAMES[name]
            node = {8: model.id, 13: place if used[name] else 0, 10: bool(entry.get('@enabled', True)), 7: _counted(self._values(grid, 0, model, entry))}
            places[NAMES[name]] = {19: kind, 20: {lane_b[name][0]: lane_b[name][1], key: node, 18: used[name]}}
        for name, entry in part.items():
            if name.startswith('block'):
                self._block(dsp, name, entry, part)

    def _block(self, dsp: int, name: str, entry: dict, part: dict) -> None:
        grid = grid_of(dsp, int(entry.get('@path', 0)), int(entry['@position']))
        if self.elements[dsp][grid % PLACES][19] != 8:
            raise ToneError('two blocks at the same place')
        self.grids[dsp, name] = grid
        if entry.get('@cab'):
            self.halves[dsp, entry['@cab']] = grid
        self.elements[dsp][grid % PLACES] = self.element(grid, entry, part.get(entry['@cab']) if entry.get('@cab') else None)

    def element(self, grid: int, entry: dict, cab_entry: Optional[dict]) -> dict:
        """A block as the preset holds it."""
        model = self._find(entry['@model'], bool(entry.get('@stereo')))
        on, values = bool(entry.get('@enabled', True)), self._values(grid, 0, model, entry)
        if model.symbol == ENGINE:
            values += ENGINE_KNOBS
        if model.kind == LOOPER:
            element = self.catalog.body(model.id)
            element[20].update({10: on, 7: _counted([*values, *model.unnamed])})
        else:
            cab = self._find(cab_entry['@model']) if cab_entry else None
            try:
                if model.kind == DUAL_IR:
                    raise KeyError(model.symbol)
                element = self.catalog.body(model.id, cab.id if cab else None)
            except (KeyError, ValueError) as error:
                raise ToneError(f'a block of {model.name} cannot be made here yet') from error
            body = element[20]
            body[10], body[11] = on, _counted(values, body[11][2] - body[11][3])
            if cab:
                body[12][4] = self._values(grid, 1, cab, cab_entry)
            if 27 in body:
                body[27] = _z(entry.get('@uuid'))
        return element

    def _entries(self, part: Any, halves: bool = False) -> Iterator[tuple]:
        """(grid, entry) of each block, split ... in "footswitch", "controller" or a snapshot's part, by grid. halves: the
        second halves' too."""
        grids = {**self.grids, **(self.halves if halves else {})}
        found = [(grids[dsp, name], entry) for dsp in (0, 1) for name, entry in ((part or {}).get(f'dsp{dsp}') or {}).items()
                 if (dsp, name) in grids]
        return iter(sorted(found, key=lambda pair: pair[0]))

    def _targets(self, part: Any) -> Iterator[tuple]:
        """(grid, half, value's place, its default, entry) of each value in "controller" or a snapshot's "controllers"."""
        own = {id(values) for dsp in (0, 1) for name, values in ((part or {}).get(f'dsp{dsp}') or {}).items() if (dsp, name) in self.halves}
        for grid, values in self._entries(part, halves=True):
            for name, entry in values.items():
                for half in (1,) if id(values) in own else (0, 1):
                    ids, defaults = self.names.get((grid, half), ((), ()))
                    if name in ids:
                        yield grid, half, ids.index(name), defaults[ids.index(name)], entry
                        break

    # -- assignments
    @staticmethod
    def _use(entry: dict, what: dict) -> tuple:
        own_label, own_colour = '@fs_customlabel' in entry, '@fs_customcolor' in entry
        use = {10: 0, 11: {0: what[0], 5: _z(entry.get('@fs_label')), 6: int(entry.get('@fs_ledcolor', 0)), 7: bool(entry.get('@fs_enabled')),
                           **{key: value for key, value in what.items() if key}},
               12: bool(entry.get('@fs_momentary')), 14: _z(entry.get('@fs_customlabel')), 13: own_label,
               16: int(entry.get('@fs_customcolor', 0)), 15: own_colour}
        return not entry.get('@fs_primary'), use

    def _switches(self) -> list:
        """Each switch's uses, the first one first."""
        found: list = [[] for _ in range(SWITCHES)]
        for grid, entry in self._entries(self.tone.get('footswitch')):
            if '@fs_label' in entry and 1 <= entry.get('@fs_index', 0) <= SWITCHES:
                found[entry['@fs_index'] - 1].append(self._use(entry, {0: BYPASS_USE, 8: grid}))
        for grid, half, param, _, entry in self._targets(self.tone.get('controller')):
            switch = entry.get('@controller', 0) - FIRST_SWITCH
            if '@fs_label' in entry and 1 <= switch <= SWITCHES:
                found[switch - 1].append(self._use(entry, {0: VALUE_USE, 8: grid, 2: 0, 9: {28: half, 29: param, 41: False}}))
        for position in range(FIRST_SWITCH + 1, FIRST_SWITCH + 1 + SWITCH_COMMANDS):
            entry = self.tone.get(COMMANDS[position]) or {}
            if '@fs_label' in entry:
                found[position - FIRST_SWITCH - 1].append(self._use(entry, {0: COMMAND_USE}))
        out: list = []
        for uses in found:
            ordered = [use for _, use in sorted(uses, key=lambda pair: pair[0])]
            out.append([{**use, 10: order} for order, use in enumerate(ordered)] or None)
        return out

    def _controllers(self) -> list:
        """By source; self.numbers: {(grid, half, param): number}."""
        found: list = [[] for _ in range(SOURCES)]
        for grid, half, param, default, entry in self._targets(self.tone.get('controller')):
            source = int(entry.get('@controller', 0))
            if source:
                low, high = (_like(default, entry.get(end, default)) for end in ('@min', '@max'))
                found[source].append(((grid, half, param), {
                    0: source, 1: int(entry.get('@cc', 0)) if source == MIDI else 4, 2: low, 3: high, 4: 0, 5: grid,
                    6: {28: half, 29: param, 41: False}, 7: 0, 13: bool(entry.get('@snapshot_disable'))}))
        for grid, entry in self._entries(self.tone.get('footswitch')):
            pedal = entry.get('@fs_index', 0) - PEDAL_SWITCH
            if 1 <= pedal <= 3 and '@position' in entry:
                found[pedal].append((None, {0: pedal, 1: 0, 2: None, 3: None, 4: 2, 5: grid, 9: entry['@position'], 10: entry.get('@wait', 300),
                                            11: bool(entry.get('@overthresh')), 12: entry.get('@behavior', 0)}))
            if '@cc' in entry:
                found[MIDI].append((None, {0: MIDI, 1: int(entry['@cc']), 2: None, 3: None, 4: 2, 5: grid}))
        self.numbers, out, number = {}, [], 0
        for records in found:
            row = []
            for key, record in records:
                if key:
                    self.numbers[key] = number
                row.append({0: number, 1: record})
                number += 1
            out.append(row or None)
        if number > ROWS:
            raise ToneError('more controllers than a preset can hold')
        return out

    def _commands(self) -> tuple:
        kinds, numbers = [0] * len(COMMANDS), [[0] * 7 for _ in COMMANDS]
        for position, name in enumerate(COMMANDS):
            entry = self.tone.get(name) or {}
            kind = entry.get('@command', 0)
            if kind:
                if kind not in FIELDS:
                    raise ToneError(f'a command of an unknown type ({kind})')
                kinds[position], numbers[position] = kind, self._numbers(kind, kind, entry)
        return kinds, numbers

    @staticmethod
    def _numbers(first: int, kind: int, entry: dict) -> list:
        out = [first, *(int(entry.get(name, 0)) for name in FIELDS[kind])]
        if kind == HOTKEY:
            out.append(HOTKEY_LAST)
        return out + [0] * (7 - len(out))

    # -- the rest
    def _settings(self) -> dict:
        found = dict(DEFAULTS)
        for part, names in SETTINGS.items():
            entry = self.tone.get(part) or {}
            found.update({number: _like(DEFAULTS[number], entry[name]) for name, number in names.items() if name in entry})
        return found

    def _selection(self) -> int:
        chosen = self._global()
        dsp = 1 if chosen.get('@cursor_dsp') else 0
        if chosen.get('@cursor_group'):
            return self.grids.get((dsp, chosen['@cursor_group']), 0)
        path, place = int(chosen.get('@cursor_path', 0)), int(chosen.get('@cursor_position', -1))
        return grid_of(dsp, path, place) if path in (0, 1) and 0 <= place <= 7 else 0

    def _snapshots(self, kinds: list) -> dict:
        current = int(self._global().get('@current_snapshot', 0))
        if not 0 <= current < SNAPSHOTS:
            raise ToneError('a snapshot the Floor does not have')
        apart = [True] * (2 * PLACES)
        for (dsp, name), grid in self.grids.items():
            apart[grid] = not (self.tone[f'dsp{dsp}'].get(name) or {}).get('@no_snapshot_bypass', False)
        return {6: current, 7: sum(map(bool, kinds)), 8: len(self.numbers), 9: 40,
                10: [self._snapshot(n, current, kinds) for n in range(SNAPSHOTS)], 13: apart}

    def _snapshot(self, n: int, current: int, kinds: list) -> dict:
        held = self.tone.get(f'snapshot{n}') or {}
        bypass = self._own_bypass()
        for grid, on in self._entries(held.get('blocks')):
            if n != current:                                # (the current one's are the blocks' own)
                bypass[grid] = bool(on)
        rows = {number: [False, number, self._own_value(*key)] for key, number in self.numbers.items()}
        for grid, half, param, default, entry in self._targets(held.get('controllers')):
            number = self.numbers.get((grid, half, param))
            if number is not None and '@value' in entry:
                rows[number] = [bool(entry.get('@fs_enabled')), number, _like(default, entry['@value'])]
        values = [rows[number] for number in sorted(rows)]
        commands = [[position, bool((entry := (held.get('commands') or {}).get(COMMANDS[position]) or {}).get('@fs_enabled')),
                     self._numbers(0, kind, entry or self.tone[COMMANDS[position]])] for position, kind in enumerate(kinds) if kind]
        name = held.get('@name', f'SNAPSHOT {n + 1}')
        return {0: bool(held.get('@valid', n == current)), 1: commands + [[NO_POSITION, False, [0] * 7] for _ in range(19 - len(commands))],
                2: values + [[False, NO_CONTROLLER, None] for _ in range(ROWS - len(values))], 3: [[False, on] for on in bypass], 4: _z(name),
                14: bool(held.get('@custom_name', False)), 5: float(held.get('@tempo', self._global().get('@tempo', 120.0))),
                11: int(held.get('@pedalstate', 2)), 12: int(held.get('@ledcolor', 0))}

    def _element(self, grid: int) -> dict:
        return self.elements[grid // PLACES][grid % PLACES]

    def _own_bypass(self) -> list:
        out = [True] * (2 * PLACES)
        for grid in range(2 * PLACES):
            element = self._element(grid)
            if element[19] in (6, 7):
                out[grid] = element[20][10]
            elif element[19] == 2 and element[20][18]:
                out[grid] = element[20][15][10]
        return out

    def _own_value(self, grid: int, half: int, param: int) -> Any:
        body = self._element(grid)[20]
        kind = self._element(grid)[19]
        values = {0: lambda: body[7], 1: lambda: body[7], 2: lambda: body[15][7], 3: lambda: body[17][7], 7: lambda: body[7],
                  6: lambda: body[12 if half else 11]}[kind]()[4]
        return values[param] if param < len(values) else None
