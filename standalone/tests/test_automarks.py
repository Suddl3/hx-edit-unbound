"""The Auto marks of a preset's own section go with their blocks."""
import pytest

from hxhost.area_edit import renumbered
from hxhost import automarks as M
from hxhost import edits as E
from hxhost import edits_clip as C
from hxhost import preset as P
import preset_samples as S

ONE, OTHER, FREE = 1, 3, 2


def section(marks, version=1, flags=3):
    """As the firmware writes it: three bits a block place, the lowest first, and the sum of the 23 bytes before it."""
    bits = sum(mark << 24 * (grid // 10) + 3 * (grid % 10 - 1) for grid, mark in marks.items())
    body = b'HXUM' + bytes([version, flags, 2, 1]) + bits.to_bytes(12, 'little') + b'\1\2\3'
    return body + bytes([sum(body) & 255])


def with_section(data):
    """The sample preset with this section at its end: a string of 24 bytes, which need not be text."""
    parts = S.sections()
    parts[13] = 'x' * 24
    blob = S.blob(parts)
    assert blob.endswith(b'\xb8' + b'x' * 24)
    return P.Preset.decode(blob[:-24] + data)


def marks(preset):
    data = preset.metronome
    assert data[:5] == b'HXUM\1' and data[6:8] == b'\2\1' and data[20:23] == b'\1\2\3' and data[23] == sum(data[:23]) & 255
    bits = int.from_bytes(data[8:20], 'little')
    found = {g: bits >> 24 * (g // 10) + 3 * (g % 10 - 1) & 7 for g in range(40) if 0 < g % 10 < 9}
    assert bool(data[5] & 2) == any(found.values()) and data[5] & 1
    return {grid: mark for grid, mark in found.items() if mark}


def both_ways(preset, edit):
    after = edit.do(preset)
    assert P.Preset.decode(after.encode()).encode() == after.encode()
    assert edit.undo(after).encode() == preset.encode()
    return marks(after)


@pytest.fixture
def preset():
    return with_section(section({ONE: 1, OTHER: 5, 33: 4}))


@pytest.mark.parametrize('make, after', [
    (lambda p: E.move(p, ONE, FREE), {FREE: 1, OTHER: 5, 33: 4}),
    (lambda p: E.swap(p, ONE, OTHER), {ONE: 5, OTHER: 1, 33: 4}),
    (lambda p: E.swap(p, ONE, 22), {22: 1, OTHER: 5, 33: 4}),
    (lambda p: E.clear(p, ONE), {OTHER: 5, 33: 4}),
    (lambda p: E.paste(p, E.copy(p, ONE), FREE), {ONE: 1, FREE: 1, OTHER: 5, 33: 4}),
    (lambda p: E.paste(p, E.copy(p, 22), ONE), {OTHER: 5, 33: 4}),
    (lambda p: C.paste(p, C.copy(p, 33), FREE)[0], {ONE: 1, FREE: 4, OTHER: 5, 33: 4}),
    (lambda p: E.change_model(p, ONE, p.node(E._element(OTHER))), {OTHER: 5, 33: 4}),
    (lambda p: E.change_model(p, ONE, p.node(E._element(ONE))), {ONE: 1, OTHER: 5, 33: 4}),
    (lambda p: E.set_bypass(p, ONE, False), {ONE: 1, OTHER: 5, 33: 4}),
], ids=['move', 'swap', 'swap with one without', 'clear', 'copy', 'paste over', 'copy with assignments', 'another model',
        'the same model', 'bypass'])
def test_a_mark_goes_with_its_block(preset, make, after):
    assert both_ways(preset, make(preset)) == after


def test_a_version_picked_in_the_app_ends_auto(preset):
    """(back on the version it was marked as, the block would be on Auto again)"""
    assert both_ways(preset, renumbered(preset, ONE, 301)) == {OTHER: 5, 33: 4}
    assert both_ways(preset, renumbered(preset, 22, 301)) == marks(preset)


def test_the_last_mark_takes_the_flag_with_it():
    preset = with_section(section({ONE: 1}))
    assert both_ways(preset, E.clear(preset, ONE)) == {}


def test_bytes_that_are_no_marks_are_not_moved():
    preset = with_section(section({ONE: 1}, flags=1))                # (the flag is clear: the 12 bytes mean nothing)
    assert E.swap(preset, ONE, OTHER).do(preset).metronome == preset.metronome


@pytest.mark.parametrize('data', [section({ONE: 1}, version=2), section({ONE: 1})[:-1] + b'\0', b'another thing, 24 bytes.'])
def test_a_section_that_is_not_known_stays_as_it_is(data):
    preset = with_section(data)
    for edit in (E.move(preset, ONE, FREE), E.swap(preset, ONE, OTHER), E.clear(preset, ONE)):
        assert edit.do(preset).metronome == data


def test_a_preset_without_the_section_gets_none():
    preset, marked = P.Preset.decode(S.blob()), with_section(section({ONE: 1}))
    assert E.paste(preset, E.copy(marked, ONE), FREE).do(preset).metronome is None
    assert E.swap(preset, ONE, OTHER).do(preset).metronome is None


def test_a_place_without_a_block_has_no_mark(preset):
    assert [M.mark(preset, grid) for grid in (0, 9, 19, 20, 39, ONE, 33)] == [0, 0, 0, 0, 0, 1, 4]


def changed(preset, beats=None, **marks_now):
    """The preset after the Floor's own change of its section: the beats, or a block's mark."""
    data = bytearray(preset.metronome)
    data[6] = data[6] if beats is None else beats
    bits = int.from_bytes(data[8:20], 'little')
    for name, mark in marks_now.items():
        grid = int(name[1:])
        at = 24 * (grid // 10) + 3 * (grid % 10 - 1)
        bits = bits & ~(7 << at) | mark << at
    data[8:20] = bits.to_bytes(12, 'little')
    data[23] = sum(data[:23]) & 255
    return preset.replace((13,), P.Leaf(bytes(data), b'\xb8' + bytes(data)))


def test_an_undo_moves_its_marks_and_leaves_the_rest_of_the_section(preset):
    edit = E.swap(preset, ONE, OTHER)
    now = changed(edit.do(preset), beats=7, g33=2)
    back = edit.undo(now)
    assert back.metronome == changed(preset, beats=7, g33=2).metronome and back.metronome[6] == 7
    assert edit.do(back).metronome == now.metronome


def test_an_undo_after_the_section_went(preset):
    """The Floor saves a preset without values, and so without marks, without the section."""
    edit = E.swap(preset, ONE, OTHER)
    bare = P.Preset.decode(S.blob())
    assert edit.undo(E.swap(bare, ONE, OTHER).do(bare)).encode() == bare.encode()


def without_section(preset):
    """The preset as the Floor gives it back once its section holds nothing: without it."""
    return P.Preset(P.Pairs(tuple((key, node) for key, node in preset._sections.items if key.value != 13), preset._sections.wide))


@pytest.mark.parametrize('make', [
    lambda p: E.change_model(p, ONE, p.node(E._element(OTHER))),
    lambda p: E.clear(p, ONE),
], ids=['another version', 'clear'])
def test_an_undo_brings_back_the_presets_only_mark(make):
    """The edit took the last mark, so the Floor dropped the section."""
    preset = with_section(section({ONE: 1}, flags=2))
    edit = make(preset)
    now = without_section(edit.do(preset))
    assert now.metronome is None
    back = edit.undo(now)
    assert back.encode() == preset.encode() and M.mark(back, ONE) == 1
    assert P.Preset.decode(back.encode()).encode() == back.encode()
    assert M.mark(edit.do(back), ONE) == 0


def test_a_section_with_metronome_values_that_went_is_not_brought_back():
    preset = with_section(section({ONE: 1}, flags=3))
    edit = E.clear(preset, ONE)
    assert edit.undo(without_section(edit.do(preset))).metronome is None
