"""Bytes on the wire: frames, the messages inside a stream, and the MessagePack form of requests.

A frame is an 8-byte transport header (type, version 2, length; source and target port), a 4-byte MTU word on a SYN, an
8-byte stream header (flags, sequence number, receive window edge) and data. On USB every frame is padded to 4 bytes.
A message is {u16, u16, u32 length} and its body, cut over as many frames as it needs.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

import msgpack

SYN, FIN, DATA, WINDOW, HEARTBEAT, WANT_HEARTBEAT = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
TYPE_STREAM, TYPE_SYN = 1, 2
VERSION = 2
HEADERS = 16                    # transport and stream header
MAX_MESSAGE = 1 << 24


class WireError(Exception):
    """Bytes that do not follow the protocol."""


@dataclass(frozen=True)
class Frame:
    """One stream packet. flags is None for a packet too short to be one; its bytes are then in data."""
    src: int
    dst: int
    flags: int | None
    seq: int = 0
    window: int = 0
    data: bytes = b""
    mtu: int = 0
    type: int = TYPE_STREAM

    def encode(self) -> bytes:
        """The frame's bytes, without padding."""
        body = struct.pack("<I", self.mtu << 16) if self.type == TYPE_SYN else b""
        if self.flags is not None:
            body += struct.pack("<II", self.flags << 24 | self.seq << 8, self.window & 0xFFFFFFFF)
        body += self.data
        return struct.pack("<II", self.type << 28 | VERSION << 26 | len(body), self.src | self.dst << 16) + body


def pad4(data: bytes, fill: bytes = b"\0") -> bytes:
    return data + fill * (-len(data) % 4)


def parse_frames(data: bytes) -> list[Frame]:
    """The frames of one USB transfer. Padding bytes may hold anything."""
    frames, at = [], 0
    while at + 8 <= len(data):
        word, ports = struct.unpack_from("<II", data, at)
        kind, end = word >> 28, at + 8 + (word & 0xFFFF)
        if end > len(data):
            raise WireError(f"frame cut short at byte {at} of {len(data)}")
        body, mtu = data[at + 8:end], 0
        if kind == TYPE_SYN:
            if len(body) < 4:
                raise WireError("SYN without its MTU word")
            mtu, body = struct.unpack_from("<I", body)[0] >> 16, body[4:]
        src, dst = ports & 0xFFFF, ports >> 16
        if len(body) < 8:
            frames.append(Frame(src, dst, None, data=body, mtu=mtu, type=kind))
        else:
            head, window = struct.unpack_from("<II", body)
            frames.append(Frame(src, dst, head >> 24, head >> 8 & 0xFF, window, body[8:], mtu, kind))
        at = end + 3 & ~3
    return frames


@dataclass(frozen=True)
class Message:
    """One message. From the host, first is 1 and second the service; in the Floor's, second means nothing."""
    first: int
    second: int
    body: bytes

    def encode(self) -> bytes:
        return struct.pack("<HHI", self.first, self.second, len(self.body)) + self.body


class MessageReader:
    """Puts messages together from a stream's data."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    @property
    def left(self) -> int:
        """Bytes of a message that is not complete yet."""
        return len(self._buffer)

    def feed(self, data: bytes) -> list[Message]:
        self._buffer += data
        out = []
        while len(self._buffer) >= 8:
            first, second, length = struct.unpack_from("<HHI", self._buffer)
            if length > MAX_MESSAGE:
                raise WireError(f"message of {length} bytes")
            if len(self._buffer) < 8 + length:
                break
            out.append(Message(first, second, bytes(self._buffer[8:8 + length])))
            del self._buffer[:8 + length]
        return out


def pack(value: object) -> bytes:
    """MessagePack as HX Edit writes it: float32, and buffers in the string form."""
    return msgpack.packb(value, use_bin_type=False, use_single_float=True)


def unpack(body: bytes) -> object:
    """MessagePack to objects; every string and buffer comes out as bytes."""
    try:
        return msgpack.unpackb(body, raw=True, strict_map_key=False)
    except (ValueError, msgpack.UnpackException) as error:
        raise WireError(f"not MessagePack: {error}") from error


def to_name(text: str) -> bytes:
    """A name as the Floor stores it."""
    return text.encode("utf-8", "surrogateescape") + b"\0"


def from_name(raw: object) -> str:
    """The text of a name; bytes that are not UTF-8 survive a to_name of it."""
    return raw.split(b"\0")[0].decode("utf-8", "surrogateescape") if isinstance(raw, bytes) else ""
