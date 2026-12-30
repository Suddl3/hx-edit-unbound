"""The preset blobs of a recording of HX Edit and the Floor (HXU_TEST_RECORDING), in order: (seconds, 'out' or 'in', blob).

The file: records of u64 nanoseconds, u8 direction, u32 length, and the USB transfer."""

import struct

from hxhost import wire
from hxhost.protocol import PORTS, K

MARK = b'\xa9l6-helix\0'
EDITOR = PORTS[0].remote


def _packets(data):
    """(source, target, starts a stream, sequence, payload) of each stream packet with data in one transfer."""
    at = 0
    while at + 8 <= len(data):
        first, ends = struct.unpack_from('<II', data, at)
        size, kind = first & 0xFFFF, first >> 28
        body = data[at + 8:at + 8 + size]
        skip = 4 if kind == 2 else 0
        if len(body) - skip >= 8:
            yield ends & 0xFFFF, ends >> 16, kind == 2, struct.unpack_from('<I', body, skip)[0] >> 24, body[skip + 8:]
        at += (8 + size + 3) & ~3


def blobs(path):
    for when, way, message in messages(path):
        found = message.find(MARK)
        if found > 0:                                                 # a str16 or bin16 value of the message
            n = int.from_bytes(message[found - 2:found], 'big')
            yield when, way, message[found:found + n]


def messages(path):
    """(seconds, 'out' or 'in', body) of every message."""
    data, at, streams, started = path.read_bytes(), 0, {}, None
    while at < len(data):
        when, out, size = struct.unpack_from('<QBI', data, at)
        started = when if started is None else started
        for source, target, new, _, payload in _packets(data[at + 13:at + 13 + size]):
            buffer = b'' if new else streams.get((source, target), b'')
            buffer += payload
            while len(buffer) >= 8:
                length = struct.unpack_from('<HHI', buffer)[2]
                if len(buffer) < 8 + length:
                    break
                message, buffer = buffer[8:8 + length], buffer[(8 + length + 3) & ~3:]
                yield (when - started) / 1e9, 'out' if out else 'in', message
            streams[(source, target)] = buffer
        at += 13 + size


def conversation(path):
    """The editor service's requests with their answers, in the order asked: (command, parameters, result). A recording may
    begin in the middle."""
    data, at, readers, asked, order = path.read_bytes(), 0, {}, {}, []
    while at < len(data):
        _, _, size = struct.unpack_from('<QBI', data, at)
        for f in wire.parse_frames(data[at + 13:at + 13 + size]):
            if f.flags is None:                                       # (no part of a stream)
                continue
            if f.flags & wire.SYN or (f.src, f.dst) not in readers:
                readers[f.src, f.dst] = wire.MessageReader()
            if EDITOR not in (f.src, f.dst) or not f.flags & wire.DATA:
                continue
            for message in readers[f.src, f.dst].feed(f.data):
                content = wire.unpack(message.body) if len(message.body) > 1 else {}
                if K.CMD in content:
                    order.append([content[K.CMD], content[K.PARAMS], None])
                    asked[content[K.SEQ]] = order[-1]
                elif content.get(K.SEQ) in asked:
                    asked.pop(content[K.SEQ])[2] = content.get(K.RESULT)
        at += 13 + size
    return order


def differences(one, other, path=()):
    """The paths at which two plain values differ, each with both values."""
    if isinstance(one, dict) and isinstance(other, dict):
        for key in {**one, **other}:
            yield from differences(one.get(key, '-'), other.get(key, '-'), path + (key,))
    elif isinstance(one, list) and isinstance(other, list) and len(one) == len(other):
        for n, pair in enumerate(zip(one, other)):
            yield from differences(*pair, path + (n,))
    elif one != other:
        yield path, one, other
