"""A made-up installer in the form of HX Edit's: NSIS, each file packed for itself. Nothing in it is Line 6's."""
import struct
import zlib

INSTALL, OUT, KEPT = b'\x03\x95\x80', b'\x03\x96\x80', b'\x03\x9f\x80'            # $INSTDIR, $OUTDIR, $_OUTDIR as NSIS writes them
SET_FOLDER, EXTRACT, ASSIGN = 11, 20, 25


def packed(data):
    squeeze = zlib.compressobj(9, zlib.DEFLATED, -15)
    out = squeeze.compress(data) + squeeze.flush()
    return struct.pack('<I', len(out) | 0x80000000) + out


def made(files, start=b'MZ made up'.ljust(1024, b'\0'), more=()):
    """files: {'HX Edit/res/Helix.sym': bytes}. more: entries as they are, before the files."""
    strings, blocks, entries = bytearray(b'\0'), bytearray(), list(more)

    def text(value):
        strings.extend(value + b'\0')
        return len(strings) - len(value) - 1
    tops = sorted({name.split('/')[0] for name in files})
    for top in tops:
        entries.append((SET_FOLDER, text(INSTALL + b'\\' + top.encode()), 1, 0, 0, 0, 0))
        entries.append((ASSIGN, 31, text(OUT), 0, 0, 0, 0))
        folders = sorted({name.rpartition('/')[0] for name in files if name.split('/')[0] == top})
        for folder in folders:
            entries.append((SET_FOLDER, text(KEPT + folder[len(top):].replace('/', '\\').encode()), 1, 0, 0, 0, 0))
            for name, data in files.items():
                if name.rpartition('/')[0] == folder:
                    entries.append((EXTRACT, 0, text(name.rpartition('/')[2].encode()), len(blocks), 0, 0, 0))
                    blocks += packed(data)
    at = 4 + 8 * 8
    table = b''.join(struct.pack('<7i', *entry) for entry in entries)
    places = [(at, 0), (at, 0), (at, len(entries)), (at + len(table), 0), (at + len(table) + len(strings), 0), (0, 0), (0, 0), (0, 0)]
    header = struct.pack('<i', 0) + b''.join(struct.pack('<2i', *place) for place in places) + table + bytes(strings)
    body = packed(header) + bytes(blocks)
    return start + struct.pack('<iI12s2i', 0, 0xDEADBEEF, b'NullsoftInst', len(header), 28 + len(body)) + body
