"""The files in an installer made with NSIS, read without running it: the one form HX Edit's has (NSIS 3 with 8-bit text, each file
packed for itself with Deflate). The layout is that of NSIS's own published source (exehead/fileform.h); nothing but zlib is needed.

The installer holds a list of steps. Those that set the folder and those that unpack a file say where each file would go."""
from __future__ import annotations

import struct
import zlib

HEAD = struct.Struct("<iI12s2i")                        # flags, the mark, the name, the length of the unpacked header, of all from here on
MARK = (0xDEADBEEF, b"NullsoftInst")
STEP = struct.Struct("<7i")                             # what to do, and six values
SET_FOLDER, EXTRACT, ASSIGN = 11, 20, 25
STEPS, TEXTS, LANGUAGES = 2, 3, 4                       # of the header's eight tables, (place, how many) each
INSTALL_FOLDER, FOLDER, KEPT_FOLDER = 21, 22, 31        # the variables $INSTDIR, $OUTDIR, $_OUTDIR
VARIABLE, SPECIAL = 3, (1, 2, 3, 4)                     # a text's bytes that stand, with the two after them, for something else
MOST = 64 << 20                                         # bytes of one file; HX Edit's largest has 13 million


class NotReadable(ValueError):
    """No installer of this form, or not a whole one."""


class Nsis:
    """names: the path of each file, from the folder the player would choose, with forward slashes."""

    def __init__(self, data: bytes):
        self._data, self._places = data, {}
        try:
            at = next(at for at in range(0, len(data) - HEAD.size, 512) if HEAD.unpack_from(data, at)[1:3] == MARK)
            length, whole = HEAD.unpack_from(data, at)[3:]
            if at + whole > len(data):
                raise NotReadable("the installer is cut off")
            header, self._start = self._unpacked(at + HEAD.size, length)
            self._read(header)
        except StopIteration:
            raise NotReadable("no NSIS installer") from None
        except (struct.error, ValueError, IndexError) as error:
            raise NotReadable(f"an installer of another form: {error}") from error

    @property
    def names(self) -> list[str]:
        return list(self._places)

    def read(self, name: str) -> bytes:
        places = self._places.get(name, ())
        if len(places) != 1:
            raise NotReadable(f"{len(places)} files are called {name!r}")
        return self._unpacked(self._start + next(iter(places)))[0]

    def _unpacked(self, at: int, most: int = MOST) -> tuple[bytes, int]:
        """What is packed at this place, and where the next one starts."""
        if not 0 <= at <= len(self._data) - 4:
            raise NotReadable("a place outside the file")
        size, = struct.unpack_from("<I", self._data, at)
        start, end = at + 4, at + 4 + (size & 0x7FFFFFFF)
        if end > len(self._data) or not 0 < most <= MOST:
            raise NotReadable("a length that cannot be")
        packed = self._data[start:end]
        if not size >> 31:                              # (as it is)
            return packed, end
        unpack = zlib.decompressobj(-15)
        try:
            out = unpack.decompress(packed, most)
        except zlib.error as error:
            raise NotReadable(str(error)) from error
        if not unpack.eof:
            raise NotReadable("not whole, or too large")
        return out, end

    def _read(self, header: bytes) -> None:
        tables = [struct.unpack_from("<2i", header, 4 + 8 * n) for n in range(8)]
        (at, count), texts = tables[STEPS], header[tables[TEXTS][0]:tables[LANGUAGES][0]]
        if at < 0 or not 0 <= count <= len(header) // STEP.size:
            raise NotReadable("a table that cannot be")
        folders = {INSTALL_FOLDER: "", FOLDER: ""}
        for n in range(count):
            what, *values = STEP.unpack_from(header, at + n * STEP.size)
            if what == SET_FOLDER and values[1]:
                folders[FOLDER] = _text(texts, values[0], folders)
            elif what == ASSIGN and values[0] == KEPT_FOLDER:
                folders[KEPT_FOLDER] = _text(texts, values[1], folders)
            elif what == EXTRACT:
                name = f"{folders[FOLDER]}\\{_text(texts, values[1], folders)}".replace("\\", "/").lstrip("/")
                self._places.setdefault(name, set()).add(values[2])


def _text(texts: bytes, at: int, folders: dict[int, str]) -> str:
    """The text at this place. A variable other than the folders' stands there as <number>."""
    if not 0 <= at < len(texts):
        raise NotReadable("a text outside its table")
    out, end = "", texts.index(b"\0", at)
    while at < end:
        if texts[at] in SPECIAL:
            number = (texts[at + 1] & 0x7F) | (texts[at + 2] & 0x7F) << 7
            out += folders.get(number, f"<{number}>") if texts[at] == VARIABLE else f"<{number}>"
            at += 3
        else:
            out += chr(texts[at])
            at += 1
    return out
