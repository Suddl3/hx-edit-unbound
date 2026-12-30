"""A preset of an HX Stomp, HX Stomp XL or HX Effects as the tone of a Helix Floor's.

Their files have one path, inputs and outputs under other names, fewer snapshots, and controllers under other numbers: the
snapshots are 9 on an HX Stomp and 12 on an HX Stomp XL, where the Floor has footswitches 4 and 7. The Floor has all their blocks.
Only numbers that files of the device have shown are translated. An assignment under any other number is left out, and the player is told.

Seen in 402 files of an HX Stomp and an HX Stomp XL: their numbers in DEVICES, that a value on a switch has "@fs_label", 6 as the
Send L/R of lane B, an empty path 2.
Guesses: that switch n of an HX Stomp is controller 2 + n (it fits all 22 files with a value on a switch); that "Type" of its send is
False for mono; that HX Effects files name inputs, outputs and switches as its empty preset and the others do (no file of a player was at hand).
Not known, so left out: values on the switches of an HX Stomp XL, MIDI, a bypass by a pedal, every controller of an HX Effects and
what its Ext Amp commands select.

A Helix LT's and a Helix Rack's files are read as the Floor's: HX Edit's guide calls them the same. An LT has no EXP 3, and no file
showed whether its controllers have the Floor's numbers all the same: doubt() says so.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Iterator, Optional

from .catalog import Catalog, Model
from .protocol import Source
from .tone import COMMANDS, FIRST_SWITCH, INPUTS, OUTPUT, ToneError

MULTI, SEND_1_2 = 1, 7                                      # the Floor's numbers for an input or output; 0 is none
FREE = (8, 9, 10, 11, 2, 3, 4, 5)                           # switches that can take what 1, 6 and 7 had: those are Bank and MODE on the Floor
MOVED = (1, 6, 7)
EXT_AMP = (7, 8)                                            # command types
NAMED = 3                                                   # things left out that a note names one by one
PLACES_OF_LANE = 8
UNKNOWN, NO_SWITCH = 'their numbers there are not known', 'no footswitch is free'
_ENDS = {'inputA': 'the input', 'inputB': "lane B's input", 'outputA': 'the output', 'outputB': "lane B's output", 'split': 'the split', 'join': 'the mixer'}


@dataclass(frozen=True)
class Device:
    name: str
    sources: dict                                           # {its controller number: the Floor's}
    switches: range = range(0)                              # its controller numbers of footswitch 1, 2 ...
    send: Optional[int] = None                              # its output number of a send
    ext_amp: bool = True                                    # its Ext Amp commands are the Floor's
    seen: bool = True                                       # files of players have shown its footswitch numbers


_PEDALS = {1: int(Source.EXP1), 2: int(Source.EXP2)}
DEVICES = {2162693: Device('HX Effects', {}, ext_amp=False, seen=False),
           2162694: Device('HX Stomp', {**_PEDALS, 9: int(Source.SNAPSHOTS)}, range(3, 8), send=6),
           2162699: Device('HX Stomp XL', {**_PEDALS, 12: int(Source.SNAPSHOTS)}, send=6)}
UNCHECKED = {2162690: 'Helix Rack', 2162692: 'Helix LT'}


def translated(tone: Any, device: int, catalog: Catalog) -> tuple[dict, str]:
    """(the Floor's tone, one sentence for the player: whose preset it was, what was changed and what was left out)"""
    try:
        return _Translator(copy.deepcopy(tone), DEVICES[device], catalog).tone_and_note()
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        if isinstance(error, ToneError):
            raise
        raise ToneError('the preset in the file is damaged') from error


def doubt(tone: dict, device: int) -> str:
    """What the player should know of a preset that is read as the Floor's though its device may number controllers otherwise, or ''."""
    if device not in UNCHECKED:
        return ''
    values = (entry for _, _, _, entry in _values(tone))
    if not any(entry.get('@controller', 0) not in (0, *_PEDALS) for entry in values) and \
            not any('@position' in entry or '@cc' in entry for _, _, entry in _entries(tone, 'footswitch')):
        return ''
    return f"made on a {UNCHECKED[device]}, whose assignments are read as a Helix Floor's: that was never checked, so look at them."


def _entries(tone: dict, part: str) -> Iterator[tuple]:
    """(dsp, name, entry) of each block, split ... in "footswitch" or "controller"; what is gone through may be taken out."""
    for dsp, names in (tone.get(part) or {}).items():
        for name, entry in list(names.items()):
            yield dsp, name, entry


def _values(tone: dict) -> Iterator[tuple]:
    """(dsp, name, value's name, entry) of each value in "controller"."""
    for dsp, name, values in _entries(tone, 'controller'):
        for value, entry in list(values.items()):
            yield dsp, name, value, entry


class _Translator:
    def __init__(self, tone: dict, device: Device, catalog: Catalog):
        self.tone, self.device, self.catalog = tone, device, catalog
        self.changed: list = []
        self.left: dict = {}                                # {why: [what]}
        self.guessed = False

    def tone_and_note(self) -> tuple[dict, str]:
        if any(name.startswith('block') for name in self.tone.get('dsp1') or {}):
            raise ToneError(f'it has blocks on a second path, which an {self.device.name} does not have')
        if any(entry['@position'] >= PLACES_OF_LANE for name, entry in self.tone['dsp0'].items() if name.startswith('block')):
            raise ToneError('it has a block at the ninth place of its path, and a path of a Helix Floor has eight')
        self._ends()
        self._numbers()
        self._switches()
        self._variax()
        return self.tone, self._note()

    def _note(self) -> str:
        parts = [f"changed: {', '.join(self.changed)}"] if self.changed else []
        if self.guessed:
            parts.append('look at its footswitches: their numbers were never checked')
        for why, found in self.left.items():
            more = f' and {len(found) - NAMED} more' if len(found) > NAMED else ''
            parts.append(f"left out, because {why}: {', '.join(found[:NAMED])}{more}")
        return '; '.join([f'made on an {self.device.name}', *parts]) + ('.' if parts else ', and nothing in it had to be changed.')

    def _leave(self, what: str, why: str = UNKNOWN) -> None:
        self.left.setdefault(why, []).append(what)

    # -- the path
    def _ends(self) -> None:
        """Only these are inputs and outputs: a block with such a model is a NAM block (tone.NAM_AS)."""
        part, about = self.tone['dsp0'], self.tone['global']
        shape = about.get('@topology0', 'A')
        for name, symbol, used in (('inputA', INPUTS[0], True), ('inputB', INPUTS[1], shape in ('ABJ', 'AB'))):
            entry = part[name] = {'noiseGate': False, **(part.get(name) or {}), '@model': symbol}
            entry['@input'] = self._end(name, entry.get('@input', 0)) if used else 0
        for name, used in (('outputA', True), ('outputB', shape in ('SAB', 'AB'))):
            entry = part[name] = {**(part.get(name) or {}), '@model': OUTPUT}
            entry['@output'] = self._end(name, entry.get('@output', 0), entry.pop('Type', True)) if used else 0
        self.tone['dsp1'] = {'outputA': {'@model': OUTPUT, '@output': MULTI}}
        about.update({'@topology1': 'A', '@cursor_dsp': 0})

    def _end(self, name: str, number: int, stereo: bool = True) -> int:
        if number in (0, MULTI):
            return number
        if name == 'outputB' and number == self.device.send:
            self.changed.append('lane B goes to Send 1/2' + (', in stereo' if not stereo else ''))
            return SEND_1_2
        self.changed.append(f'{_ENDS[name]} is Multi')
        return MULTI

    # -- assignments
    def _numbers(self) -> None:
        """Each controller under the Floor's number, those of a switch under the same switch's; what has none is taken out."""
        for dsp, name, value, entry in _values(self.tone):
            number = entry.get('@controller', 0)
            if '@cc' in entry:
                source = None
            elif '@fs_label' in entry:
                source = FIRST_SWITCH + self.device.switches.index(number) + 1 if number in self.device.switches else None
            else:
                source = self.device.sources.get(number)
            if source:
                entry['@controller'] = source
                continue
            del self.tone['controller'][dsp][name][value]
            if number:
                self._leave(f'what moved {self._value(name, value)} of {self._title(name)}')
        for dsp, name, entry in _entries(self.tone, 'footswitch'):
            pedal = '@position' in entry                    # ("@fs_index" is the pedal's then)
            if pedal or entry.pop('@cc', None) is not None:
                self._leave(f'the bypass of {self._title(name)}')
            if pedal:
                del self.tone['footswitch'][dsp][name]
        for name in COMMANDS:
            if not self.device.ext_amp and (self.tone.get(name) or {}).get('@command') in EXT_AMP:
                self._put_command(name, None)
                self._leave('a command for an amp')

    def _switches(self) -> None:
        """Everything on switches 1, 6 and 7 to free ones."""
        uses: dict = {}                                     # {switch: what puts one of its uses on another switch, or takes it away}
        for dsp, name, entry in _entries(self.tone, 'footswitch'):
            if '@fs_label' in entry:
                uses.setdefault(entry.get('@fs_index', 0), []).append(self._put_entry(self.tone['footswitch'][dsp], name, entry, '@fs_index', 0))
        for dsp, name, value, entry in _values(self.tone):
            if '@fs_label' in entry:
                uses.setdefault(entry['@controller'] - FIRST_SWITCH, []).append(
                    self._put_entry(self.tone['controller'][dsp][name], value, entry, '@controller', FIRST_SWITCH))
        for switch in range(1, 13):
            if (self.tone.get(f'commandFS{switch}') or {}).get('@command'):
                uses.setdefault(switch, []).append(
                    lambda to, name=f'commandFS{switch}': self._put_command(name, to and f'commandFS{to}'))
        self.guessed = bool(uses) and not self.device.seen
        for switch in sorted(set(uses) - set(FREE)):
            to = next((free for free in FREE if free not in uses), None) if switch in MOVED else None
            for put in uses[switch]:
                put(to)
            if to:
                uses[to] = uses[switch]
                self.changed.append(f'footswitch {switch} is now footswitch {to}')
            else:
                self._leave(f'what footswitch {switch} did', NO_SWITCH if switch in MOVED else UNKNOWN)

    @staticmethod
    def _put_entry(there: dict, name: str, entry: dict, key: str, first: int) -> Any:
        def put(to: Optional[int]) -> None:
            if to:
                entry[key] = first + to
            else:
                del there[name]
        return put

    def _put_command(self, name: str, to: Optional[str]) -> None:
        """In the snapshots too. to: None takes it away."""
        shots = (part.get('commands') or {} for key, part in self.tone.items() if key.startswith('snapshot'))
        for part in (self.tone, *shots):
            entry = part.pop(name, None)
            if to and entry is not None:
                part[to] = entry

    def _variax(self) -> None:
        """A preset made without a Variax would tune one that is connected here."""
        held = {**self.tone['global'], **(self.tone.pop('variax', None) or {})}
        if any(held.get(f'@variax_{name}') for name in ('model', *(f'str{n}tuning' for n in range(1, 7)))):
            self.changed.append('the Variax settings are those of a new preset')

    # -- words
    def _model(self, symbol: Any) -> Optional[Model]:
        try:
            return self.catalog.find(symbol) if symbol else None
        except KeyError:                                    # (such a block is refused, by its name)
            return None

    def _title(self, name: str) -> str:
        if name in _ENDS:
            return _ENDS[name]
        symbol = (self.tone['dsp0'].get(name) or {}).get('@model')
        model = self._model(symbol)
        return model.name if model else str(symbol or 'a block that is gone')

    def _value(self, name: str, value: str) -> str:
        """A value's name as the pages show it, of the block or of its cab."""
        entry = self.tone['dsp0'].get(name) or {}
        for part in (entry, self.tone['dsp0'].get(entry.get('@cab')) or {}):
            model = self._model(part.get('@model'))
            for param in model.params if model else ():
                if param.id == value:
                    return param.name
        return value
