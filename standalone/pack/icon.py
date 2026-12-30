"""The program's own icon, HX Unbound's (two chevrons, violet to teal, on a dark tile), drawn here and put into the packaged exe in place of
Electron's. All lengths are shares of the picture's size, measured on the 1024 px original."""
from __future__ import annotations

import ctypes
import math
import struct
import zlib
from pathlib import Path

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
ICON, GROUP = 3, 14                                     # the resource types RT_ICON, RT_GROUP_ICON
MIDDLE, RIM, EDGE = (33, 30, 47), (24, 21, 33), (44, 42, 53)        # the tile's colour in its middle and at its rim, and its thin edge
STOPS = ((0.23, (147, 137, 246)), (0.51, (96, 168, 242)), (0.76, (69, 203, 207)))     # the chevrons' colours, from the top left to the bottom right
STROKE = 0.074


def _segment(x: float, y: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    share = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - share * dx, y - ay - share * dy)


def _mix(one: tuple, other: tuple, share: float) -> tuple:
    return tuple(a + (b - a) * share for a, b in zip(one, other))


def _square(x: float, y: float, half: float, round_by: float) -> float:
    """How far outside a square with round corners a place is."""
    qx, qy = abs(x) - half + round_by, abs(y) - half + round_by
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - round_by


def _paint(along: float) -> tuple:
    """The chevrons' colour, along: 0 at the top left corner, 1 at the bottom right one."""
    for (start, one), (end, other) in zip(STOPS, STOPS[1:]):
        if along < end:
            return _mix(one, other, max(0.0, (along - start) / (end - start)))
    return STOPS[-1][1]


def _pixel(x: float, y: float, size: int) -> tuple:
    """(r, g, b, a) of the pixel whose middle is at x, y, from the middle of the picture, in shares of its size."""
    cover = lambda distance: max(0.0, min(1.0, 0.5 - distance * size))
    tile = _square(x, y, 0.4834, 0.207)
    colour = _mix(EDGE, _mix(MIDDLE, RIM, min(1.0, 2 * math.hypot(x, y))), cover(tile + 0.0147))
    chevrons = _segment(abs(x), abs(y), 0.0693, 0.0, 0.266, 0.2503) - STROKE / 2       # (the same in each quarter)
    colour = _mix(colour, _paint((x + y + 1) / 2), cover(chevrons))
    # (a breath of white around it, for a dark taskbar)
    inside = cover(tile)
    alpha = inside + 0.09 * cover(_square(x, y, 0.5, 0.2236)) * (1 - inside)
    colour = _mix((255, 255, 255), colour, inside / alpha if alpha else 0)
    return (*(round(c) for c in colour), round(255 * alpha))


def _rows(size: int) -> list:
    return [[_pixel((i + 0.5) / size - 0.5, (j + 0.5) / size - 0.5, size) for i in range(size)] for j in range(size)]


def _png(size: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    raw = b''.join(b'\0' + bytes(v for pixel in row for v in pixel) for row in _rows(size))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', size, size, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def _bitmap(size: int) -> bytes:
    """As an icon holds the small sizes: BGRA from the bottom row up, then an empty mask (the alpha says it)."""
    head = struct.pack('<I2i2H6I', 40, size, 2 * size, 1, 32, 0, 0, 0, 0, 0, 0)
    body = bytes(v for row in reversed(_rows(size)) for r, g, b, a in row for v in (b, g, r, a))
    return head + body + bytes((size + 31) // 32 * 4 * size)


_made: dict = {}


def images() -> dict:
    """{size: the picture as an icon file holds it}."""
    if not _made:
        _made.update({size: _png(size) if size == 256 else _bitmap(size) for size in SIZES})
    return _made


def _entry(size: int, data: bytes) -> bytes:
    return struct.pack('<4B2HI', size % 256, size % 256, 0, 0, 1, 32, len(data))


def ico() -> bytes:
    """An .ico file of all the sizes."""
    found = images()
    at, table, body = 6 + 16 * len(found), b'', b''
    for size, data in found.items():
        table += _entry(size, data) + struct.pack('<I', at + len(body))
        body += data
    return struct.pack('<3H', 0, 1, len(found)) + table + body


def png(size: int) -> bytes:
    """The picture in one size, as a file (Linux)."""
    return _png(size)


ICNS = {b'ic07': 128, b'ic08': 256, b'ic09': 512, b'ic11': 32, b'ic12': 64, b'ic13': 256, b'ic14': 512}    # (11 to 14: for a screen of twice the points)


def icns() -> bytes:
    """A Mac's icon file: pictures as PNG, each behind its kind and its length."""
    made = {size: _png(size) for size in set(ICNS.values())}
    body = b''.join(kind + struct.pack('>I', 8 + len(made[size])) + made[size] for kind, size in ICNS.items())
    return b'icns' + struct.pack('>I', 8 + len(body)) + body


# -- the exe's resources (Windows)
def _declare(kernel) -> None:
    handle, pointer = ctypes.c_void_p, ctypes.c_void_p
    for name, gives, takes in (
            ('LoadLibraryExW', handle, [ctypes.c_wchar_p, handle, ctypes.c_uint32]),
            ('FreeLibrary', ctypes.c_int, [handle]),
            ('FindResourceW', handle, [handle, pointer, pointer]),
            ('SizeofResource', ctypes.c_uint32, [handle, handle]),
            ('LoadResource', handle, [handle, handle]),
            ('LockResource', pointer, [handle]),
            ('BeginUpdateResourceW', handle, [ctypes.c_wchar_p, ctypes.c_int]),
            ('UpdateResourceW', ctypes.c_int, [handle, pointer, pointer, ctypes.c_uint16, ctypes.c_char_p, ctypes.c_uint32]),
            ('EndUpdateResourceW', ctypes.c_int, [handle, ctypes.c_int])):
        function = getattr(kernel, name)
        function.restype, function.argtypes = gives, takes


def open_resources(kernel, exe: Path) -> int:
    _declare(kernel)
    library = kernel.LoadLibraryExW(str(exe), None, 2)  # (as data: nothing of it runs)
    if not library:
        raise ctypes.WinError(ctypes.get_last_error())
    return library


def _pointer(name):
    """A resource's name or number as the calls take it."""
    return ctypes.cast(ctypes.create_unicode_buffer(name), ctypes.c_void_p) if isinstance(name, str) else ctypes.c_void_p(name)


def names(kernel, library: int, kind: int) -> list:
    """The names (str) and numbers (int) of the resources of one type."""
    found: list = []
    takes = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def take(_library, _kind, name, _more):
        found.append(name if name < 0x10000 else ctypes.wstring_at(name))
        return 1
    kernel.EnumResourceNamesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, takes, ctypes.c_void_p]
    kernel.EnumResourceNamesW(library, kind, takes(take), None)
    return found


def _languages(kernel, library: int, kind: int, name) -> list:
    found: list = []
    takes = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint16, ctypes.c_void_p)

    def take(_library, _kind, _name, language, _more):
        found.append(language)
        return 1
    kernel.EnumResourceLanguagesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, takes, ctypes.c_void_p]
    kernel.EnumResourceLanguagesW(library, kind, _pointer(name), takes(take), None)
    return found


def read(kernel, library: int, kind: int, name) -> bytes:
    wanted = _pointer(name)
    found = kernel.FindResourceW(library, wanted, kind)
    if not found:
        raise ctypes.WinError(ctypes.get_last_error())
    return ctypes.string_at(kernel.LockResource(kernel.LoadResource(library, found)), kernel.SizeofResource(library, found))


def put_into(exe: Path) -> None:
    """Every icon of the exe becomes this one."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    library = open_resources(kernel, exe)
    try:
        had = {kind: [(name, language) for name in names(kernel, library, kind) for language in _languages(kernel, library, kind, name)]
               for kind in (ICON, GROUP)}
    finally:
        kernel.FreeLibrary(library)
    found = images()
    group = struct.pack('<3H', 0, 1, len(found)) + b''.join(
        _entry(size, data) + struct.pack('<H', number) for number, (size, data) in enumerate(found.items(), 1))
    update = kernel.BeginUpdateResourceW(str(exe), 0)
    if not update:
        raise ctypes.WinError(ctypes.get_last_error())

    def put(kind: int, name, language: int, data: bytes | None) -> None:
        if not kernel.UpdateResourceW(update, kind, _pointer(name), language, data, len(data or b'')):
            error = ctypes.get_last_error()
            kernel.EndUpdateResourceW(update, 1)
            raise ctypes.WinError(error)
    for name, language in had[ICON]:
        put(ICON, name, language, None)
    groups = had[GROUP] or [(1, 1033)]
    for number, data in enumerate(found.values(), 1):
        put(ICON, number, groups[0][1], data)
    for name, language in groups:
        put(GROUP, name, language, group)
    if not kernel.EndUpdateResourceW(update, 0):
        raise ctypes.WinError(ctypes.get_last_error())
