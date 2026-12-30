"""The IR writes of a recording of HX Edit and the Floor (the file form is described in recorded.py)."""
import struct

from hxhost import wire
from hxhost.protocol import K, Lib
from recorded import _packets


def sent_irs(path):
    """{name: {"slot", "checksum", "samples"}} of every IR the host wrote."""
    data, at, streams, out = path.read_bytes(), 0, {}, {}
    while at < len(data):
        _, host, size = struct.unpack_from("<QBI", data, at)
        for source, target, new, _, payload in _packets(data[at + 13:at + 13 + size]):
            buffer = (b"" if new else streams.get((source, target), b"")) + payload
            while len(buffer) >= 8:
                length = struct.unpack_from("<HHI", buffer)[2]
                if len(buffer) < 8 + length:
                    break
                message, buffer = buffer[8:8 + length], buffer[(8 + length + 3) & ~3:]
                if host and b"zz_" in message:
                    request = wire.unpack(message)
                    if request[K.CMD] == Lib.IR_WRITE:
                        p = request[K.PARAMS]
                        out[wire.from_name(p[K.NAME])] = {"slot": p[K.IR_SLOT], "checksum": p[K.CHECKSUM],
                                                          "samples": p[K.BLOB]}
            streams[(source, target)] = buffer
        at += 13 + size
    return out
