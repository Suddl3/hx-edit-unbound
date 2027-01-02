"""A Helix Floor preset: the "l6-helix" bytes <-> objects, without losing a byte.

The blob: the string "l6-helix\\0"; a str16 of 48 bytes with 12 u32 (little endian), the places in the blob of the map
and of the sections 0, 1, 3, 4, 2, 5, 6, 7, 10, then twice that of section 12; a missing section's place is the end.
Then one MessagePack map of sections. Every value keeps the bytes it was read from (whole numbers wider than needed,
string and list headers, the order of keys), so what is not changed is written back as it was, unknown keys included.

Proven on 508 presets of a Floor (two forms: older ones, and those saved by 3.80) and on HX Edit's own buffers:
  0, 1   the two DSPs: 21 topology, 22 the 20 places: 0 input A, 1..8 lane A, 9 output A, 10 split (with input B),
         11..18 lane B, 19 join (with output B). A place's "grid" is 20 * DSP + index, as in the wire's 0x62.
         {19 type, 20 body}, type 0 input, 1 output, 2 split, 3 join, 6 block, 7 looper, 8 empty.
         block: 24 {23 has a cab half, 25 model, 26 cab or -1}, 9 kind, 10 on, 11 values, 12 cab values (an IR has 27
         instead: the IR's hash). values: {2 n, 3 n, 4 list}; key 3 is one less for SHORT_COUNT_KINDS, and for the cab
         values of SHORT_CAB_KINDS (a legacy cab's).
         split / join body: 15 / 17 {8 model, 13 place, 10 on, 7 values}, 18 in use, 14 / 16 the B input / output.
         topology: 0 lane B empty, without an input or output of its own; 1 split and join; 2 split only; 3 join only; 4 neither.
  3      switches: 8 a list by switch of [{10 order, 11 {0 what: 1 bypass, 2 a controller's value, 3 a command;
         5 label, 6 colour, 7 lit, 8 grid, 9 the value}, 13 has a label of its own, 14 that label, 15 has a colour of
         its own, 16 that colour, 12 momentary}]. 12..16 are the same in every use of a switch. Lit follows the block's
         bypass; the colour is bright or dim with it.
  4      controllers: a list by source of [{0 number, 1 {0 source, 2 low, 3 high, 5 grid, 6 {28, 29 parameter, 41}}}]
         (MIDI: 1 its CC), the newest first; behind them those of a bypass, without 6: 9 the pedal's position in percent,
         10 the wait in ms, 11 whether the pedal is past it, 12 the behaviour (0 in every preset seen); a MIDI one may have none.
         Numbers run from 0 without a gap in a stored preset; the Floor leaves gaps while one is edited.
         Source 1..3 EXP 1..3, 7..10 and 12..16 footswitches, 18 MIDI, 19 snapshots. On a split's or a join's place 28 = 1
         is lane B's own input or output. 13 of a value's, True: a snapshot leaves the value alone (both: live/assign2.py).
  5      settings of the preset by their setting number (16 tempo). 6 the selection {98 grid, 26 cab half}.
  7      36, 37 text, 35 the firmware version that wrote it. 12: 128 IR hashes. 13: the metronome's 24 bytes.
  10     6 the current snapshot, 7 number of commands, 8 number of controllers of a value (not of a bypass),
         10 the snapshots:
         {0 used, 1 commands, 2 64 x [?, controller number or 64, value], 3 40 x [?, on] by grid, 4 name, 5 tempo,
         12 colour, 14 has a name of its own}. The current one holds the blocks' own bypass and values. An empty place is on.
         13 40 x on by grid: False, a snapshot leaves the block's bypass alone (live/assign2.py).
  2      Command Center: 0 the command type of 24 positions, 1 seven numbers for each: the type again (0 after a change),
         then its values. A position is the Floor's command source: instants, footswitches, pedals, Variax (commands.py).
Guesses: 28 in a controller = the cab half; 11 in a snapshot = the pedals' state; a dual
cab's halves being values and cab values in this order.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Any, Iterator, Optional, Union

MAGIC = 'l6-helix\0'
TABLE_ORDER = (0, 1, 3, 4, 2, 5, 6, 7, 10)          # the sections named by the table's words 1..9
PLACES = 20                                          # places of one DSP
TYPES = {0: 'input', 1: 'output', 2: 'split', 3: 'join', 6: 'block', 7: 'looper', 8: 'empty'}
SWITCH_KINDS = {1: 'bypass', 2: 'value', 3: 'command'}
SHORT_COUNT_KINDS = frozenset({8, 9, 10, 11, 12, 15, 16})
SHORT_CAB_KINDS = frozenset({16, 18})
NO_COMMAND = 0
NO_CONTROLLER = 64
MIDI = 18                                            # a controller's source


class PresetError(ValueError):
    """These bytes are no preset, or a change does not fit it."""


# --------------------------------------------------------------------------------------------- nodes: value and bytes

class Leaf:
    """A single value and the bytes it is written as. Strings that are no text are bytes."""
    __slots__ = ('value', 'raw')

    def __init__(self, value: Any, raw: bytes):
        self.value, self.raw = value, raw

    def write(self, out: list) -> None:
        out.append(self.raw)

    def plain(self) -> Any:
        return self.value


class Items:
    """A list. wide: the size of its count, 0 (in the first byte), 2 or 4 bytes."""
    __slots__ = ('items', 'wide')

    def __init__(self, items: tuple, wide: int = 0):
        self.items, self.wide = items, wide

    def write(self, out: list) -> None:
        out.append(_count(len(self.items), self.wide, 0x90, 0xDC))
        for item in self.items:
            item.write(out)

    def plain(self) -> list:
        return [item.plain() for item in self.items]

    def get(self, key: int) -> 'Node':
        return self.items[key]

    def put(self, key: int, node: 'Node') -> 'Items':
        if not 0 <= key < len(self.items):
            raise KeyError(key)
        return Items(self.items[:key] + (node,) + self.items[key + 1:], self.wide)


class Pairs:
    """A map, its pairs in the order they came in."""
    __slots__ = ('items', 'wide')

    def __init__(self, items: tuple, wide: int = 0):
        self.items, self.wide = items, wide

    def write(self, out: list) -> None:
        out.append(_count(len(self.items), self.wide, 0x80, 0xDE))
        for key, node in self.items:
            key.write(out)
            node.write(out)

    def plain(self) -> dict:
        return {key.plain(): node.plain() for key, node in self.items}

    def get(self, key: Any) -> 'Node':
        for name, node in self.items:
            if name.value == key:
                return node
        raise KeyError(key)

    def put(self, key: Any, node: 'Node') -> 'Pairs':
        self.get(key)
        return Pairs(tuple((k, node if k.value == key else v) for k, v in self.items), self.wide)


Node = Union[Leaf, Items, Pairs]


def _count(n: int, wide: int, small: int, big: int) -> bytes:
    if wide == 0 and n < 16:
        return bytes([small | n])
    if wide <= 2 and n < 65536:
        return struct.pack('>BH', big, n)
    return struct.pack('>BI', big + 1, n)


_NUMBERS = {0xCA: '>f', 0xCB: '>d', 0xCC: '>B', 0xCD: '>H', 0xCE: '>I', 0xCF: '>Q', 0xD0: '>b', 0xD1: '>h', 0xD2: '>i', 0xD3: '>q'}
_READERS = {code: struct.Struct(form) for code, form in _NUMBERS.items()}
_TEXTS = {0xD9: 1, 0xDA: 2, 0xDB: 4, 0xC4: 1, 0xC5: 2, 0xC6: 4}
_SINGLE = [bytes([n]) for n in range(256)]
_FIXED = {**{n: Leaf(n, _SINGLE[n]) for n in range(0x80)}, **{n: Leaf(n - 256, _SINGLE[n]) for n in range(0xE0, 0x100)},
          0xC0: Leaf(None, b'\xc0'), 0xC2: Leaf(False, b'\xc2'), 0xC3: Leaf(True, b'\xc3')}


def _text(data: bytes) -> Union[str, bytes]:
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return data


def _read(data: bytes, at: int) -> tuple:
    """(node, the place after it)"""
    code = data[at]
    fixed = _FIXED.get(code)
    if fixed is not None:
        return fixed, at + 1
    if code < 0xA0 or 0xDC <= code <= 0xDF:
        if code < 0xA0:
            n, wide, start, is_map = code & 15, 0, at + 1, code < 0x90
        else:
            wide = 2 if code in (0xDC, 0xDE) else 4
            n, start, is_map = int.from_bytes(data[at + 1:at + 1 + wide], 'big'), at + 1 + wide, code >= 0xDE
        if n > len(data):
            raise PresetError('a list longer than the preset')
        at, out = start, []
        for _ in range(n):
            node, at = _read(data, at)
            if is_map:
                if not isinstance(node, Leaf):
                    raise PresetError('a key that is no single value')
                value, at = _read(data, at)
                node = (node, value)
            out.append(node)
        return (Pairs if is_map else Items)(tuple(out), wide), at
    if code in _READERS:
        reader = _READERS[code]
        return Leaf(reader.unpack_from(data, at + 1)[0], data[at:at + 1 + reader.size]), at + 1 + reader.size
    if code < 0xC0:
        start, n = at + 1, code & 31
    elif code in _TEXTS:
        wide = _TEXTS[code]
        start, n = at + 1 + wide, int.from_bytes(data[at + 1:at + 1 + wide], 'big')
    else:
        raise PresetError(f'an unknown form 0x{code:02x} at {at}')
    if start + n > len(data):
        raise PresetError('a string that goes past the end')
    return Leaf(_text(data[start:start + n]), data[at:start + n]), start + n


def leaf(value: Any) -> Leaf:
    """A single value in the form the Floor writes a new one: the shortest whole number, single floats, str16 above 31."""
    if value is None or isinstance(value, bool):
        return _FIXED[0xC0 if value is None else 0xC3 if value else 0xC2]
    if isinstance(value, int):
        if -32 <= value < 128:
            return _FIXED[value & 0xFF]
        for code in ((0xCC, 0xCD, 0xCE, 0xCF) if value > 0 else (0xD0, 0xD1, 0xD2, 0xD3)):
            try:
                return Leaf(value, bytes([code]) + _READERS[code].pack(value))
            except struct.error:
                continue
        raise PresetError('a number too large')
    if isinstance(value, float):
        raw = _READERS[0xCA].pack(value)
        return Leaf(_READERS[0xCA].unpack(raw)[0], b'\xca' + raw)
    data = value.encode('utf-8') if isinstance(value, str) else bytes(value)
    return Leaf(value, (_SINGLE[0xA0 | len(data)] if len(data) < 32 else b'\xda' + struct.pack('>H', len(data))) + data)


def leaf_like(old: Leaf, value: Any) -> Leaf:
    """value in the form old has: a parameter stays a float, a switch or a whole number, as wide as it was."""
    if isinstance(old.value, bool):
        return leaf(bool(value))
    if isinstance(old.value, float):
        code = old.raw[0]
        raw = _READERS[code].pack(float(value))
        return Leaf(_READERS[code].unpack(raw)[0], bytes([code]) + raw)
    if isinstance(old.value, int):
        if isinstance(value, float) and not value.is_integer():
            raise PresetError('this value is a whole number')
        value = int(value)
        if old.raw[0] in _READERS:
            try:
                return Leaf(value, old.raw[:1] + _READERS[old.raw[0]].pack(value))
            except struct.error:
                pass
    return leaf(value)


def node_of(value: Any) -> Node:
    """Plain lists, dicts and values -> nodes in the Floor's form."""
    if isinstance(value, (Leaf, Items, Pairs)):
        return value
    if isinstance(value, dict):
        return Pairs(tuple((leaf(k), node_of(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return Items(tuple(node_of(v) for v in value))
    return leaf(value)


def raw_of(node: Node) -> bytes:
    out: list = []
    node.write(out)
    return b''.join(out)


# --------------------------------------------------------------------------------------------- what a preset holds

@dataclass(frozen=True)
class Block:
    """A processing block or a looper. values in the model's own order (Helix.sym's)."""
    grid: int
    type: str
    model: int
    cab: int                    # -1: none
    kind: int
    enabled: bool
    values: list
    cab_values: list
    ir_hash: Optional[str] = None
    short: int = 0              # how many values key 3 leaves out

    dsp = property(lambda self: self.grid // PLACES)
    lane = property(lambda self: lane_place(self.grid)[1])
    place = property(lambda self: lane_place(self.grid)[2])


def block_of(element: dict, grid: int = 0) -> Optional[Block]:
    """The block of an element {19: its type, 20: body}, or None."""
    body = element[20]
    if element[19] == 6:
        values, cab = body[11], body.get(12) or {}
        return Block(grid, 'block', body[24][25], body[24][26], body[9], body[10], values[4], cab.get(4, []),
                     _word(body[27]) if 27 in body else None, values[2] - values[3])
    if element[19] == 7:
        values = body[7]
        return Block(grid, 'looper', body[8], -1, body[9], body[10], values[4], [], None, values[2] - values[3])
    return None


@dataclass(frozen=True)
class Element:
    grid: int
    type: str


@dataclass(frozen=True)
class Input:
    grid: int
    source: int
    values: list


@dataclass(frozen=True)
class Output:
    grid: int
    target: int
    values: list


@dataclass(frozen=True)
class Junction:
    """A split or a join. place: the gap of lane A it is in, as the preset counts."""
    grid: int
    model: int
    place: int
    enabled: bool
    used: bool
    values: list


@dataclass(frozen=True)
class Routing:
    dsp: int
    topology: int
    inputs: tuple               # lane A's and lane B's
    outputs: tuple
    split: Junction
    join: Junction


@dataclass(frozen=True)
class SwitchUse:
    """One thing a switch does. grid and param are None where it has none."""
    switch: int
    order: int
    kind: str
    label: str
    lit: bool
    colour: int
    grid: Optional[int]
    param: Optional[int]
    own_label: bool
    own_colour: Optional[int]
    momentary: bool = False


@dataclass(frozen=True)
class Controller:
    """A controller of a value, or (param None) of a block's bypass."""
    number: int
    source: int
    grid: int
    param: Optional[int]
    half: int
    low: Any
    high: Any
    cc: Optional[int] = None    # a MIDI controller's
    position: Optional[int] = None      # a pedal's for a bypass: where it switches, in percent
    wait: Optional[int] = None          # and after how many ms there
    left_out: bool = False              # a snapshot leaves the value alone


@dataclass(frozen=True)
class Snapshot:
    index: int
    valid: bool
    name: str
    colour: int
    tempo: float
    bypass: list                # by grid
    values: dict                # controller number -> value


@dataclass(frozen=True)
class Command:
    position: int
    kind: int
    numbers: list


def lane_place(grid: int) -> tuple:
    """(dsp, lane, place 0..7) of a block's grid number; lane and place are None for an input, output, split or join."""
    dsp, index = divmod(grid, PLACES)
    if 1 <= index <= 8:
        return dsp, 0, index - 1
    if 11 <= index <= 18:
        return dsp, 1, index - 11
    return dsp, None, None


def grid_of(dsp: int, lane: int, place: int) -> int:
    if dsp not in (0, 1) or lane not in (0, 1) or not 0 <= place <= 7:
        raise PresetError('no such place')
    return dsp * PLACES + (11 if lane else 1) + place


def _word(value: Any) -> str:
    return value.rstrip('\0') if isinstance(value, str) else ''


def with_name(blob: bytes) -> bytes:
    """The loaded preset as the Floor sends it, with the name "l6-helix" in its place. With Preset Spillover on the stock
    firmware (3.80) reads the stored preset's path 2 into the memory it builds the answer in, over the name it has written
    there (the table it writes again, the name not): the first 10 bytes are path 2's, all after them is right. Only bytes
    whose table says they are a preset are changed."""
    name = leaf(MAGIC).raw
    start = len(name) + 51
    if blob[len(name):len(name) + 3] != b'\xda\x00\x30' or len(blob) <= start or blob.startswith(name):
        return blob
    places = struct.unpack_from('<12I', blob, len(name) + 3)
    return name + blob[len(name):] if places[0] == start and max(places) <= len(blob) else blob


class Preset:
    """A preset that never changes: replace() gives another one. Equal bytes, equal preset."""

    def __init__(self, sections: Pairs, original: Optional[bytes] = None):
        self._sections, self._original = sections, original

    # ------------------------------------------------------------------ bytes

    @classmethod
    def decode(cls, data: bytes) -> 'Preset':
        data = bytes(data)
        try:
            magic, at = _read(data, 0)
            table, at = _read(data, at)
            sections, end = _read(data, at)
        except (IndexError, struct.error, RecursionError) as error:
            raise PresetError('the preset ends too early') from error
        if not (isinstance(magic, Leaf) and magic.value == MAGIC and isinstance(table, Leaf) and isinstance(sections, Pairs)
                and len(table.raw) == 51 and table.raw[0] == 0xDA):
            raise PresetError('not an l6-helix preset')
        if end != len(data):
            raise PresetError('bytes after the preset')
        return cls(sections, data)

    def encode(self) -> bytes:
        if self._original is None:
            self._original = self._build()
        return self._original

    def _build(self) -> bytes:
        head = leaf(MAGIC).raw + b'\xda\x00\x30'
        start = len(head) + 48
        parts, at = [_count(len(self._sections.items), self._sections.wide, 0x80, 0xDE)], {}
        size = start + len(parts[0])
        for key, node in self._sections.items:
            at[key.value] = size
            parts.append(key.raw + raw_of(node))
            size += len(parts[-1])
        words = [start] + [at.get(key, size) for key in TABLE_ORDER] + [at.get(12, size)] * 2
        return head + struct.pack('<12I', *words) + b''.join(parts)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Preset) and self.encode() == other.encode()

    def __hash__(self) -> int:
        return hash(self.encode())

    # ------------------------------------------------------------------ nodes by path

    def node(self, path: tuple) -> Node:
        """The node at a path of keys and list places, (0, 22, 1): DSP 1's first block. KeyError without one."""
        node: Node = self._sections
        for key in path:
            if isinstance(node, Leaf):
                raise KeyError(path)
            try:
                node = node.get(key)
            except IndexError:
                raise KeyError(path) from None
        return node

    def value(self, path: tuple, default: Any = None) -> Any:
        """The plain value at a path, or default."""
        try:
            return self.node(path).plain()
        except KeyError:
            return default

    def replace(self, path: tuple, node: Node) -> 'Preset':
        """The same preset with another node at an existing path."""
        def put(at: Node, rest: tuple) -> Node:
            if not rest:
                return node
            if isinstance(at, Leaf):
                raise KeyError(path)
            return at.put(rest[0], put(at.get(rest[0]), rest[1:]))
        return Preset(put(self._sections, tuple(path)))

    # ------------------------------------------------------------------ the chain

    @staticmethod
    def path_of(grid: int) -> tuple:
        """The path of a grid place's element."""
        if not 0 <= grid < 2 * PLACES:
            raise PresetError('no such place')
        return (grid // PLACES, 22, grid % PLACES)

    def element(self, grid: int) -> Element:
        kind = self.value(self.path_of(grid) + (19,))
        return Element(grid, TYPES.get(kind, f'type {kind}'))

    def block(self, grid: int) -> Optional[Block]:
        """The block at a grid place, or None (empty, or an input, output, split or join)."""
        return block_of(self.value(self.path_of(grid)), grid)

    def blocks(self) -> list:
        """Every block and looper, by grid place."""
        found = (self.block(grid) for grid in range(2 * PLACES) if lane_place(grid)[1] is not None)
        return [block for block in found if block]

    def routing(self) -> list:
        """The two DSPs' inputs, outputs, split and join."""
        out = []
        for dsp in (0, 1):
            first = dsp * PLACES
            in_a, out_a, split, join = (self.value(self.path_of(first + n) + (20,)) for n in (0, 9, 10, 19))
            nodes = [Junction(first + n, body[key][8], body[key][13], body[key][10], body[18], body[key][7][4])
                     for n, body, key in ((10, split, 15), (19, join, 17))]
            out.append(Routing(dsp, self.value((dsp, 21)),
                               (Input(first, in_a[5], in_a[7][4]), Input(first + 10, split[14][5], split[14][7][4])),
                               (Output(first + 9, out_a[6], out_a[7][4]), Output(first + 19, join[16][6], join[16][7][4])), *nodes))
        return out

    # ------------------------------------------------------------------ assignments

    def _uses(self, section: tuple) -> Iterator[tuple]:
        """(place in the list, place in its entry, plain value) of section 3 or 4."""
        for n, entry in enumerate(self.value(section) or []):
            for m, use in enumerate(entry or []):
                yield n, m, use

    def switches(self) -> list:
        out = []
        for n, _, use in self._uses((3, 8)):
            what, own = use[11], bool(use[13])
            out.append(SwitchUse(n, use[10], SWITCH_KINDS.get(what[0], f'kind {what[0]}'), _word(use[14] if own else what[5]),
                                 what[7], what[6], what.get(8), what[9][29] if 9 in what else None, own,
                                 use[16] if use[15] else None, use[12]))
        return out

    def controllers(self) -> list:
        out = []
        for _, _, use in self._uses((4,)):
            what = use[1]
            target = what.get(6) or {}
            out.append(Controller(use[0], what[0], what[5], target.get(29), target.get(28, 0), what[2], what[3],
                                  *((what[1],) if what[0] == MIDI else (None, what.get(9), what.get(10))), left_out=bool(target and what.get(13))))
        return out

    def commands(self) -> list:
        """The Command Center's commands: by position, only those in use."""
        kinds, numbers = self.value((2, 0)) or [], self.value((2, 1)) or []
        return [Command(n, kind, numbers[n]) for n, kind in enumerate(kinds) if kind != NO_COMMAND]

    # ------------------------------------------------------------------ snapshots and the rest

    def snapshots(self) -> list:
        return [Snapshot(n, s[0], _word(s[4]), s[12], s[5], [on for _, on in s[3]],
                         {number: held for _, number, held in s[2] if number != NO_CONTROLLER})
                for n, s in enumerate(self.value((10, 10)) or [])]

    def left_out(self, grid: int) -> bool:
        """Whether the snapshots leave the bypass at a grid place alone."""
        return self.value((10, 13, grid), True) is False

    @property
    def current_snapshot(self) -> int:
        return self.value((10, 6), 0)

    @property
    def tempo(self) -> float:
        return self.value((5, 16))

    @property
    def settings(self) -> dict:
        """The preset's own settings by setting number."""
        return self.value((5,), {})

    @property
    def selection(self) -> int:
        """The grid place of the selected block."""
        return self.value((6, 98), 0)

    @property
    def ir_hashes(self) -> list:
        return [_word(text) for text in self.value((12,)) or []]

    @property
    def metronome(self) -> Optional[bytes]:
        """The metronome's own 24 bytes (section 13), or None."""
        value = self.value((13,))
        return value.encode('utf-8') if isinstance(value, str) else value
