"""The Auto marks: which NAM blocks of a preset choose their capture's version themselves.

HX Unbound keeps them in the preset's own section (13, 24 bytes, the metronome's values are in it too): bytes 0..3 HXUM, 4 the
section's version (1), 5 which values are set (bit 1: the marks), 8..19 the marks, 23 the low byte of the sum of bytes 0..22. Three
bits for each of the 32 block places, the lowest first: 0 none, else the version the block was when it was marked. The Floor's
own commands for a block take its mark along; a whole preset is taken as it comes, so an edit has to move them in it.
"""
from typing import Any, Optional

from .preset import Leaf, Preset

SECTION = (13,)
SIZE, FIRST, LAST, SET = 24, 8, 20, 2
HEAD = b'HXUM\1'
# What a mark says the block was. It counts only while the block still is that.
VERSIONS = {'HD2_AmpNAMLite': 1, 'HD2_AmpNAMLite16': 2, 'HD2_AmpNAMLite14': 3, 'HD2_AmpNAMA2Full': 4, 'HD2_AmpNAMPedal': 5}


def _known(data: Optional[bytes]) -> bytes:
    """The section, or nothing when it is none that is known."""
    return data if data and len(data) == SIZE and data.startswith(HEAD) and sum(data[:-1]) & 255 == data[-1] else b''


def _bits(data: bytes) -> int:
    return int.from_bytes(data[FIRST:LAST], 'little') if data and data[5] & SET else 0


def _bit(grid: int) -> int:
    return 24 * (grid // 10) + 3 * (grid % 10 - 1)


def mark(preset: Preset, grid: int) -> int:
    """A place's mark, 0 without one."""
    return _bits(_known(preset.metronome)) >> _bit(grid) & 7 if 0 < grid % 10 < 9 else 0


def _with(data: bytes, bits: int) -> Leaf:
    """The section with these marks, all else in it as it is."""
    flags = data[5] | SET if bits else data[5] & ~SET
    data = data[:5] + bytes([flags]) + data[6:FIRST] + bits.to_bytes(LAST - FIRST, 'little') + data[LAST:-1]
    data += bytes([sum(data) & 255])
    try:
        value = data.decode('utf-8')                                 # (a string that is no text is held as its bytes)
    except UnicodeDecodeError:
        value = data
    return Leaf(value, bytes([0xA0 | SIZE]) + data)


def put(draft: Any, marks: dict) -> None:
    """{place: its mark from now on} into a preset being changed. One without the section has no marks and gets none."""
    data = _known(draft.preset.metronome)
    bits = old = _bits(data)
    for grid, new in marks.items():
        bits = bits & ~(7 << _bit(grid)) | new << _bit(grid)
    if data and bits != old:
        draft.put(SECTION, _with(data, bits))


def again(preset: Preset, before: Leaf, after: Leaf) -> Preset:
    """An edit's change of the marks, done or undone: only the marks it changed. The rest of the section is the Floor's and may
    have changed since. The Floor drops a section that holds nothing: when this edit took the preset's last mark, undoing it brings
    the section back, if the marks were all it held. Otherwise a preset that has lost the section stays without."""
    data = _known(preset.metronome)
    old, new = (_bits(leaf.raw[1:]) for leaf in (before, after))
    if not data:
        only_marks = new and not old and after.raw[1:][5] == SET
        return preset.with_section(SECTION[0], after) if only_marks and preset.metronome is None else preset
    theirs = sum(7 << at for at in range(0, 8 * (LAST - FIRST), 3) if (old ^ new) >> at & 7)
    return preset.replace(SECTION, _with(data, _bits(data) & ~theirs | new & theirs))
