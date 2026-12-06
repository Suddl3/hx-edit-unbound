"""Stock HX Edit's USB traffic with the Floor, for the link bridge's offline tests (tests/test_link_bridge.py).

The captures were made with USBPcap (HX Edit 3.82, Helix Floor 3.80). They hold presets, so the repository keeps only
a sanitized copy, tests/fixtures/link_bridge_captures.bin.gz: every transfer in its original order and size, every 8-byte
transport header as it was (and a SYN frame's MTU word and stream header), every other byte replaced and the padding
zeroed. That is all the proxy looks at.

    python src/link_bridge/test/captures.py DIR_WITH_PCAPS  writes the sanitized fixture from the captures
"""
import gzip
from pathlib import Path
import struct
import sys

OUT, IN = 0, 1
FIXTURE = Path(__file__).resolve().parents[3] / 'tests' / 'fixtures' / 'link_bridge_captures.bin.gz'
FILLER = 0x5A


def read_pcap(path):
    """[(OUT or IN, bytes)] for the editor interface's bulk transfers (0x01 out, 0x81 in), in capture order."""
    data = Path(path).read_bytes()
    off, events = 24, []
    while off + 16 <= len(data):
        incl = struct.unpack_from('<I', data, off + 8)[0]
        rec = data[off + 16: off + 16 + incl]
        off += 16 + incl
        header_len, _irp, _status, _func, info, _bus, _dev, ep, xfer, _dlen = struct.unpack_from('<HQIHBHHBBI', rec, 0)
        payload = rec[header_len:]
        if xfer != 3 or not payload:
            continue
        if ep == 0x01 and not info & 1:
            events.append((OUT, payload))
        elif ep == 0x81 and info & 1:
            events.append((IN, payload))
    return events


def frames(transfer):
    """[(start, end, w0, w1)] for each frame of a transfer, end being its padded extent; None if it doesn't parse."""
    out, off = [], 0
    while off < len(transfer):
        if len(transfer) - off < 8:
            return None
        w0, w1 = struct.unpack_from('<II', transfer, off)
        length = w0 & 0xFFFF
        if w0 >> 28 not in (1, 2) or (w0 >> 26) & 3 != 2 or off + 8 + length > len(transfer):
            return None
        end = min(off + ((8 + length + 3) & ~3), len(transfer))
        out.append((off, end, w0, w1))
        off = end
    return out


def sanitize(transfer):
    """The transfer with every byte past the 8-byte transport header replaced, except a SYN frame's MTU word and stream
    header. Padding becomes zero: the Floor leaves stale buffer bytes there (fragments of names, for example)."""
    parts = frames(transfer)
    if parts is None:
        raise ValueError('a transfer that does not parse')
    out = bytearray(transfer)
    for start, end, w0, _w1 in parts:
        keep = 8 + (4 + 8 if w0 >> 28 == 2 else 0)            # transport header; on a SYN its MTU word and stream header
        body_end = start + 8 + (w0 & 0xFFFF)
        for i in range(start + keep, body_end):
            out[i] = FILLER
        for i in range(body_end, end):
            out[i] = 0
    return bytes(out)


def write_fixture(captures, path=FIXTURE):
    """captures: {name: [(direction, bytes)]}."""
    blob = bytearray(b'HXUF1' + struct.pack('<H', len(captures)))
    for name in sorted(captures):
        raw = name.encode()
        blob += struct.pack('<B', len(raw)) + raw + struct.pack('<I', len(captures[name]))
        for direction, transfer in captures[name]:
            blob += struct.pack('<BH', direction, len(transfer)) + transfer
    Path(path).write_bytes(gzip.compress(bytes(blob), mtime=0))


def read_fixture(path=FIXTURE):
    blob = gzip.decompress(Path(path).read_bytes())
    if blob[:5] != b'HXUF1':
        raise ValueError('not a link bridge capture fixture')
    (count,) = struct.unpack_from('<H', blob, 5)
    off, captures = 7, {}
    for _ in range(count):
        n = blob[off]
        name = blob[off + 1: off + 1 + n].decode()
        off += 1 + n
        (records,) = struct.unpack_from('<I', blob, off)
        off += 4
        events = []
        for _ in range(records):
            direction, length = struct.unpack_from('<BH', blob, off)
            events.append((direction, bytes(blob[off + 3: off + 3 + length])))
            off += 3 + length
        captures[name] = events
    return captures


def read_folder(folder):
    return {p.stem: read_pcap(p) for p in sorted(Path(folder).glob('*.pcap'))}


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raw = read_folder(sys.argv[1])
    write_fixture({name: [(d, sanitize(t)) for d, t in events] for name, events in raw.items()})
    print('%s: %d captures, %d transfers' % (FIXTURE, len(raw), sum(len(e) for e in raw.values())))
