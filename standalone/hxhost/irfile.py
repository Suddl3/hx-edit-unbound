"""IR files: a WAV file to the Floor's 8192 bytes as HX Edit makes them, and back.

An IR is 2048 little-endian float32 samples, mono, 48 kHz. Of a stereo file the left channel is used, or the right one, or half
the sum of both (CHANNELS). A file at another rate is
resampled with a Blackman-windowed sinc of 576 input samples to each side, read 0.5 - 1/2304 input samples late, cut at
the lower of the two Nyquist rates; levels are not made up for. The end is faded out over the last samples, but not of a file
that wav_from_ir() or HX Edit made of an IR (name_in): presets name an IR by the hash of its samples, so those stay as they are.

Measured against what HX Edit sent: 48 kHz files of 16 and 24 bits give the same bytes. 96 and 44.1 kHz come within
3.1e-5 and 1.1e-5 (HX Edit's output is that much louder, by 0.009 % and 0.001 %). Other rates, 32-bit integer and float
files follow the same rules but were not measured.
"""
from __future__ import annotations

import hashlib
import math
import struct
import sys
from array import array
from operator import mul
from pathlib import Path

from .floornames import floor_name

RATE = 48000
SAMPLES = 2048
BYTES = SAMPLES * 4
NAME_LIMIT = 31                     # characters; the same limit src/ uses
HALF_WIDTH = 576                    # input samples of the resampling filter to each side
LATE = 0.5 - 1 / 2304               # input samples
FADE_FROM, FADE_TO = 1927.5, 2047   # half a cosine, from full level to silence
PCM, FLOAT, EXTENSIBLE = 1, 3, 0xFFFE
CHANNELS = ("left", "right", "both")


def ir_name(path: str | Path) -> str:
    """The name of the IR of a file: its stem as the Floor can have it, cut to NAME_LIMIT. (HX Edit has "?" for a letter with an accent.)"""
    return printable(Path(path).stem)[:NAME_LIMIT]


printable = floor_name


def checksum(samples: bytes) -> int:
    """The sum of the 32-bit words, modulo 2^32."""
    return sum(struct.unpack(f"<{len(samples) // 4}I", samples)) & 0xFFFFFFFF


def digest(samples: bytes) -> bytes:
    """The hash the Floor's IR list holds and presets name an IR by: MD5 as hex text and a NUL."""
    return hashlib.md5(samples).hexdigest().encode() + b"\0"


def ir_from_wav(data: bytes, channel: str = "left") -> bytes:
    """The 8192 bytes of an IR from a WAV file's bytes. channel: one of CHANNELS, for a file with more than one. ValueError for a
    file that cannot be read."""
    rate, heard = _read_wav(data, channel)
    if name_in(data) is not None:
        return samples_of(data)
    if rate != RATE:
        heard = _resample(heard, rate)
    out = array("f", heard[:SAMPLES])
    out.extend([0.0] * (SAMPLES - len(out)))
    for n in range(math.ceil(FADE_FROM), SAMPLES):
        weight = 0.5 * (1 + math.cos(math.pi * (n - FADE_FROM) / (FADE_TO - FADE_FROM))) if n < FADE_TO else 0.0
        out[n] *= array("f", [weight])[0]
    return _little(out).tobytes()


def wav_from_ir(samples: bytes, name: str) -> bytes:
    """An IR as HX Edit exports it: a 32-bit float WAV, mono, 48 kHz, with its name."""
    if len(samples) != BYTES:
        raise ValueError(f"an IR has {BYTES} bytes, not {len(samples)}")
    text = name.encode("utf-8", "surrogateescape") + b"\0"
    info = b"INFOINAM" + struct.pack("<I", len(text)) + text
    body = (b"WAVEfmt " + struct.pack("<IHHIIHHH", 18, FLOAT, 1, RATE, RATE * 4, 4, 32, 0)
            + b"data" + struct.pack("<I", BYTES) + samples
            + b"LIST" + struct.pack("<I", len(info)) + info)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def samples_of(data: bytes) -> bytes:
    """The very samples wav_from_ir() was given. ValueError for another file."""
    samples = dict(_chunks(data)).get(b"data", b"") if data[:4] == b"RIFF" and data[8:12] == b"WAVE" else b""
    if len(samples) != BYTES:
        raise ValueError("not an IR exported here")
    return samples


def name_in(data: bytes) -> str | None:
    """The IR's own name in a file as wav_from_ir() makes them; None for any other file."""
    chunks = dict(_chunks(data)) if data[:4] == b"RIFF" and data[8:12] == b"WAVE" else {}
    if len(chunks.get(b"data", b"")) != BYTES or chunks.get(b"fmt ", b"")[:16] != struct.pack("<HHIIHH", FLOAT, 1, RATE, RATE * 4, 4, 32):
        return None
    return name_of(chunks.get(b"LIST", b""))


def name_of(info: bytes) -> str | None:
    """The name in a LIST chunk's content."""
    at = info.find(b"INAM")
    if at < 0 or len(info) < at + 8:
        return None
    size = struct.unpack_from("<I", info, at + 4)[0]
    return info[at + 8:at + 8 + size].rstrip(b"\0").decode("utf-8", "surrogateescape")


def _little(values: array) -> array:
    if sys.byteorder == "big":
        values.byteswap()
    return values


def _chunks(data: bytes):
    at = 12
    while at + 8 <= len(data):
        size = struct.unpack_from("<I", data, at + 4)[0]
        yield data[at:at + 4], data[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)


def _read_wav(data: bytes, channel: str = "left") -> tuple[int, array]:
    """(rate, the channel wanted as float32)."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    chunks = dict(_chunks(data))
    head, body = chunks.get(b"fmt "), chunks.get(b"data")
    if head is None or len(head) < 16 or body is None:
        raise ValueError("a WAV file without format or samples")
    tag, channels, rate, _, frame, bits = struct.unpack_from("<HHIIHH", head)
    if tag == EXTENSIBLE and len(head) >= 26:
        tag = struct.unpack_from("<H", head, 24)[0]
    wanted = {PCM: (16, 24, 32), FLOAT: (32, 64)}.get(tag, ())
    if bits not in wanted or not channels or frame != channels * bits // 8 or not 1000 <= rate <= 768000:
        raise ValueError(f"not a WAV this can read: format {tag}, {bits} bits, {channels} channels, {rate} Hz")
    width = bits // 8
    used = SAMPLES if rate == RATE else -(-SAMPLES * rate // RATE) + HALF_WIDTH + 1     # no later sample is heard
    starts = range(0, min(len(body) - len(body) % frame, used * frame), frame)
    if not starts:
        raise ValueError("a WAV file without samples")
    sides = (0,) if channels == 1 or channel == "left" else (1,) if channel == "right" else (0, 1)
    read = [_samples(body, starts, side * width, tag, bits) for side in sides]
    return rate, read[0] if len(read) == 1 else array("f", ((a + b) / 2 for a, b in zip(*read)))


def _samples(body: bytes, starts: range, side: int, tag: int, bits: int) -> array:
    """One channel: its sample begins `side` bytes into each frame."""
    if tag == FLOAT:
        code = "<f" if bits == 32 else "<d"
        found = array("f", (struct.unpack_from(code, body, at + side)[0] for at in starts))
        if not all(map(math.isfinite, found)):
            raise ValueError("a WAV file with samples that are not numbers")
        return found
    full, width = (1 << bits - 1) - 0.5, bits // 8
    return array("f", ((int.from_bytes(body[at + side:at + side + width], "little", signed=True) + 0.5) / full for at in starts))


def _taps(where: float, cut: float) -> tuple[int, list[float]]:
    """The filter for a reading point `where` input samples after sample 0: (first sample it takes, its weights)."""
    first = math.floor(where - HALF_WIDTH) + 1
    weights = []
    for k in range(first, math.ceil(where + HALF_WIDTH)):
        t = where - k
        x = math.pi * cut * t
        window = 0.42 + 0.5 * math.cos(math.pi * t / HALF_WIDTH) + 0.08 * math.cos(2 * math.pi * t / HALF_WIDTH)
        weights.append(cut * (math.sin(x) / x if x else 1.0) * window)
    return first, weights


def _resample(samples: array, rate: int) -> list[float]:
    """At most SAMPLES samples at RATE."""
    cut = min(1.0, RATE / rate)
    count = min(SAMPLES, -(-len(samples) * RATE // rate))
    known: dict[int, tuple[int, list[float]]] = {}
    out = []
    for n in range(count):
        whole, rest = divmod(n * rate, RATE)
        if rest not in known:
            known[rest] = _taps(rest / RATE + LATE, cut)
        first, weights = known[rest]
        first += whole
        low, high = max(first, 0), min(first + len(weights), len(samples))
        out.append(sum(map(mul, samples[low:high], weights[low - first:high - first])))
    return out
