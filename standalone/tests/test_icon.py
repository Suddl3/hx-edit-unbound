"""The program's icon: drawn by pack/icon.py and put into the packaged exe."""
import ctypes
import shutil
import struct
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pack'))
import icon                                              # noqa: E402


def entries(ico: bytes) -> dict:
    """{size: image} of an .ico file."""
    reserved, kind, count = struct.unpack_from('<3H', ico)
    assert (reserved, kind) == (0, 1)
    found = {}
    for n in range(count):
        width, height, _, _, planes, bits, length, at = struct.unpack_from('<4B2H2I', ico, 6 + 16 * n)
        assert width == height and planes == 1 and bits == 32 and at + length <= len(ico)
        found[width or 256] = ico[at:at + length]
    return found


def test_it_has_the_sizes_windows_asks_for_each_a_picture_of_that_size():
    found = entries(icon.ico())
    assert sorted(found) == [16, 20, 24, 32, 40, 48, 64, 128, 256]
    for size, data in found.items():
        if size == 256:
            assert data[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack_from('>2I', data, 16) == (256, 256)
        else:                                            # (a bitmap: twice the height, for the mask under it)
            assert struct.unpack_from('<I2i2H', data) == (40, size, 2 * size, 1, 32)
            assert len(data) == 40 + size * size * 4 + (size + 31) // 32 * 4 * size


def test_it_is_a_drawing_with_clear_corners():
    png = entries(icon.ico())[256]
    at, packed = 8, b''
    while at < len(png):
        length, kind = struct.unpack_from('>I4s', png, at)
        packed += png[at + 8:at + 8 + length] if kind == b'IDAT' else b''
        at += 12 + length
    rows = zlib.decompress(packed)
    pixel = lambda x, y: tuple(rows[y * (1 + 256 * 4) + 1 + x * 4:][:4])
    assert pixel(0, 0)[3] == 0 and pixel(128, 128)[3] == 255
    assert len({pixel(x, 128) for x in range(0, 256, 4)}) > 2


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows resources')
def test_the_exe_gets_it_in_place_of_its_own(tmp_path: Path):
    exe = tmp_path / 'a.exe'
    shutil.copy(Path(sys.base_prefix) / 'python.exe', exe)
    icon.put_into(exe)
    images = entries(icon.ico())
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    library = icon.open_resources(kernel, exe)
    try:
        groups = icon.names(kernel, library, icon.GROUP)
        assert groups
        for name in groups:
            group = icon.read(kernel, library, icon.GROUP, name)
            count = struct.unpack_from('<3H', group)[2]
            assert count == len(images)
            for n in range(count):
                width, *_, number = struct.unpack_from('<4B2HIH', group, 6 + 14 * n)
                assert icon.read(kernel, library, icon.ICON, number) == images[width or 256]
    finally:
        kernel.FreeLibrary(ctypes.c_void_p(library))
