"""Made-up presets for the tests, built byte by byte: every name and value here is invented.

They carry the number forms the Floor and HX Edit write and plain MessagePack would not: whole numbers wider than
needed (cc 00, d1 00 00), strings as str16, a section of raw bytes."""

import struct

EMPTY = {19: 8, 20: None}


class Raw(bytes):
    """Bytes put into the message as they are."""


def pack(value):
    if isinstance(value, Raw):
        return bytes(value)
    if value is None:
        return b'\xc0'
    if value is True or value is False:
        return b'\xc3' if value else b'\xc2'
    if isinstance(value, int):
        if 0 <= value < 128:
            return bytes([value])
        if value < 0:
            return struct.pack('>b', value) if value >= -32 else b'\xd1' + struct.pack('>h', value)
        return b'\xcc' + bytes([value]) if value < 256 else b'\xcd' + struct.pack('>H', value) if value < 65536 \
            else b'\xce' + struct.pack('>I', value)
    if isinstance(value, float):
        return b'\xca' + struct.pack('>f', value)
    if isinstance(value, str):
        data = value.encode()
        return (bytes([0xa0 | len(data)]) if len(data) < 32 else b'\xda' + struct.pack('>H', len(data))) + data
    if isinstance(value, list):
        head = bytes([0x90 | len(value)]) if len(value) < 16 else b'\xdc' + struct.pack('>H', len(value))
        return head + b''.join(map(pack, value))
    head = bytes([0x80 | len(value)]) if len(value) < 16 else b'\xde' + struct.pack('>H', len(value))
    return head + b''.join(pack(k) + pack(v) for k, v in value.items())


def values(*items, short=0):
    return {2: len(items), 3: len(items) - short, 4: list(items)}


def block(model, *items, kind=1, on=True, cab=-1, cab_items=()):
    return {19: 6, 20: {24: {23: bool(cab_items), 25: model, 26: cab}, 9: kind, 10: on,
                        11: values(*items, short=int(kind in (8, 16))), 12: values(*cab_items, short=int(kind in (16, 18)))}}


def chain(places, source=1, topology=0, split=1, join=9):
    """One DSP's 20 places: places = {index: element}."""
    split_on, join_on = topology in (1, 2), topology in (1, 3)
    out = [dict(EMPTY) for _ in range(20)]
    out[0] = {19: 0, 20: {5: source, 7: values(False, -48.0, 0.5)}}
    out[9] = {19: 1, 20: {6: 1, 7: values(0.5, Raw(b'\xca\x00\x00\x00\x00'))}}
    out[10] = {19: 2, 20: {14: {5: 0, 7: values()}, 15: {8: 257, 13: split, 10: True, 7: values(0.5, 0.5, False)}, 18: split_on}}
    out[19] = {19: 3, 20: {16: {6: 0, 7: values()}, 17: {8: 151, 13: join, 10: True, 7: values(0.0, 0.5, 0.0, 0.5, False, 0.0)},
                           18: join_on}}
    for place, element in places.items():
        out[place] = element
    return {21: topology, 22: out}


def on_switch(order, grid, label, lit, colour=0x84FF00, custom=None):
    return {10: order, 11: {0: 1, 5: label + '\0', 6: colour, 7: lit, 8: grid}, 12: False, 13: custom is not None,
            14: (custom or '') + '\0', 15: False, 16: 0}


def control(number, source, grid, param, low=0.0, high=1.0):
    return {0: number, 1: {0: source, 1: 4, 2: low, 3: high, 4: 0, 5: grid, 6: {28: 0, 29: param, 41: False}, 7: 0, 13: False}}


def sections():
    first = chain({1: block(10, 0.25, 0.5, 3), 3: block(20, 0.5, 0.25, True, False, kind=8, on=False),
                   5: block(41, 0.5, 0.75, kind=18, cab=60, cab_items=(1, 0.5))})
    second = chain({2: block(11, 0.1, Raw(b'\xcc\x05')), 13: block(12, 1.0, on=False)}, source=0, topology=1, split=3, join=4)
    grid = first[22] + second[22]
    switches = [None] * 13
    switches[1] = [on_switch(0, 1, 'Alpha', True), on_switch(1, 3, 'Beta', False, 0x080C00)]
    switches[2] = [on_switch(0, 33, 'Gamma', False, 0x080C00, custom='My Own')]
    controls = [None] * 20
    controls[1] = [control(0, 1, 1, 0), control(2, 1, 22, 0)]
    controls[19] = [control(1, 19, 3, 1)]
    snapshots = []
    for n in range(8):
        lit = [[None, e[20][10] if e[19] == 6 else True] for e in grid]
        held = [[False, 0, 0.25], [False, 1, 0.25], [False, 2, 0.1]] + [[False, 64, None]] * 61
        snapshots.append({0: n < 4, 1: [[24, False, [0] * 7]] * 23, 2: held, 3: lit, 4: f'SNAPSHOT {n + 1}\0', 5: 120.0,
                          11: 2, 12: 0, 14: False})
    return {7: {36: 'T1\0', 35: 0x03800020, 37: '\0'}, 0: first, 1: second, 3: {7: 2, 8: switches}, 4: controls,
            2: {0: [0] * 23 + [12], 1: [[Raw(b'\xcc\x00')] + [Raw(b'\xd1\x00\x00')] * 6] * 23 + [[12, 0, 0, 0, 3, 1, 0]]},
            5: {16: 120.0, 254: 0, 46: -0.1, 56: True}, 6: {98: 1, 26: 0},
            10: {6: 0, 7: 1, 8: 3, 9: 32, 10: snapshots, 13: [True] * 40},
            12: ['0123456789abcdef0123456789abcdef\0'] + ['\0'] * 127}


METRONOME = Raw(b'\xb8HXUM' + bytes(19) + bytes([0xFF]))         # bytes that are no text


def blob(parts=None):
    """The sections as the Floor keeps them: name, a table of 12 places, one map."""
    parts = sections() if parts is None else parts
    head = pack('l6-helix\0') + b'\xda\x00\x30'
    start, body, at = len(head) + 48, bytes([0x80 | len(parts)]), {}
    for key, value in parts.items():
        at[key] = start + len(body)
        body += pack(key) + pack(value)
    end = start + len(body)
    words = [start] + [at.get(k, end) for k in (0, 1, 3, 4, 2, 5, 6, 7, 10)] + [at.get(12, end)] * 2
    return head + struct.pack('<12I', *words) + body


def tiny(blank):
    """A few hundred bytes of this blank preset, as a real Floor has given for one that holds blocks."""
    from hxhost.preset import Preset, leaf
    return Preset.decode(blank).replace((10,), leaf(None)).replace((2,), leaf(None)).encode()
