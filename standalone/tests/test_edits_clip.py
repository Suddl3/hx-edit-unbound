"""A block's assignments go with its copy, but for a footswitch that turns it on and off."""
import pytest
import preset_samples as S
import real_data
from hxhost import edits_assign as A
from hxhost import edits_clip as C
from hxhost.preset import Preset, lane_place
from hxhost.protocol import Source
from proven import check_what_is_proven
from test_edits_assign import made

FREE = 7                                                              # an empty place of lane A


@pytest.fixture
def preset():
    return Preset.decode(S.blob())


def of(preset, grid):
    return sorted(((c.source, c.param, c.low, c.high, c.cc, c.position, c.wait) for c in preset.controllers() if c.grid == grid), key=str)


def with_all(preset):
    """The block of grid 1: a footswitch and a CC for its bypass, a value on EXP 1, one on a footswitch, one on the snapshots."""
    for make in (lambda p: A.set_bypass_cc(p, 1, 40), lambda p: A.set_low(p, 1, 0, 0.25), lambda p: A.set_controller(p, 1, 1, 13, 0.0, 1.0, label='Time'),
                 lambda p: A.set_controller(p, 1, 2, Source.SNAPSHOTS, 0, 8), lambda p: A.value_in_snapshot(p, 3, 1, 2, 7)):
        preset = made(preset, make(preset))
    return preset


def test_every_kind_goes_with_the_block_but_the_footswitch_of_its_bypass(preset):
    was = with_all(preset)
    edit, left = C.paste(was, C.copy(was, 1), FREE, 'Name')
    after = made(was, edit)
    assert left == 0 and of(after, FREE) == of(was, 1) == of(after, 1) and len(of(after, FREE)) == 4
    assert [(s.switch, s.kind, s.param, s.label) for s in after.switches() if s.grid == FREE] == [(7, 'value', 1, 'Time')]
    numbers = [c.number for c in after.controllers()]
    assert len(set(numbers)) == len(numbers) and after.value((10, 8)) == was.value((10, 8)) + 3
    new = next(c for c in after.controllers() if (c.grid, c.param) == (FREE, 2))
    assert [s.values[new.number] for s in after.snapshots()] == [3, 3, 3, 7, 3, 3, 3, 3]


def test_a_pedals_bypass_goes_too_and_takes_the_place_of_a_switch(preset):
    was = made(preset, A.assign_pedal(preset, 5, 2, 10, 500))
    after = made(was, C.paste(was, C.copy(was, 5), 1, 'Name')[0])
    assert of(after, 1) == [(2, None, None, None, None, 10, 500)] and not [s for s in after.switches() if s.grid == 1]


def test_what_moved_the_replaced_block_goes_and_its_switch_stays(preset):
    after = made(preset, C.paste(preset, C.copy(preset, 5), 1, 'Name')[0])
    assert of(after, 1) == [] and [(s.switch, s.label) for s in after.switches() if s.grid == 1] == [(1, 'Name')]


def test_a_copy_goes_into_another_preset(preset):
    copied, other = C.copy(with_all(preset), 1), Preset.decode(S.blob())
    assert len(of(made(other, C.paste(other, copied, FREE)[0]), FREE)) == 4


def test_what_finds_no_room_is_counted_and_the_rest_is_pasted(preset):
    was = with_all(preset)
    copied = C.copy(was, 1)
    for grid in (2, 4, 6, 8, 11, 12, 13):                             # (the first use is the block's own)
        was = C.paste(was, copied, grid)[0].do(was)
    edit, left = C.paste(was, copied, FREE)
    assert left == 1 and len(of(made(was, edit), FREE)) == 3


def test_on_real_presets():
    done = 0
    for path in real_data.preset_files():
        preset = Preset.decode(path.read_bytes())
        grid = next((c.grid for c in preset.controllers() if preset.block(c.grid)), None)
        free = next((g for g in range(40) if lane_place(g)[1] is not None and preset.element(g).type == 'empty'), None)
        if grid is None or free is None:
            continue
        after = made(preset, C.paste(preset, C.copy(preset, grid), free)[0])
        check_what_is_proven(after)
        assert of(after, free) == of(preset, grid)
        done += 1
    assert done > 50


def test_what_is_left_out_of_the_snapshots_is_so_in_the_copy(preset):
    was = made(preset, A.set_controller(preset, 1, 1, Source.MIDI, 0.0, 1.0, 20))
    was = made(was, A.set_snapshot_control(was, 1, 1, False))
    was = made(was, A.set_snapshot_bypass(was, 1, False))
    after = made(was, C.paste(was, C.copy(was, 1), FREE)[0])
    assert after.left_out(FREE) and {c.param: c.left_out for c in after.controllers() if c.grid == FREE} == {0: False, 1: True}
    assert not made(after, C.paste(after, C.copy(after, 5), 1)[0]).left_out(1)
