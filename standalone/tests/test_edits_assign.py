"""Edits of assignments and snapshots. What the Floor does is in test_recorded_assign.py."""
import random

import pytest
import preset_samples as S
import real_data
from hxhost import edits
from hxhost import edits_assign as A
from hxhost import edits_route as R
from hxhost.edits import EditError
from hxhost.preset import Preset, leaf
from hxhost.protocol import Source
from proven import check_what_is_proven

SHARDS = 8


@pytest.fixture
def preset():
    return Preset.decode(S.blob())


def made(preset, edit):
    after = edit.do(preset)
    assert Preset.decode(after.encode()).encode() == after.encode() and edit.undo(after) == preset
    return after


def names(edit):
    return tuple(c and c.name for c in (edit.do_command, edit.undo_command))


def test_a_block_gets_a_switch(preset):
    edit = A.assign_switch(preset, 5, 7, 'Amp')
    use = next(s for s in made(preset, edit).switches() if s.grid == 5)
    assert (use.switch, use.order, use.label, use.lit, use.colour) == (7, 0, 'Amp', True, A.GREEN)
    assert edit.do_command.args == {'block': 5, 'switch': 7} and edit.undo_command is None


def test_a_switch_that_is_used_keeps_its_label_for_the_new_use(preset):
    after = made(preset, A.assign_switch(preset, 5, 2, 'Amp'))
    assert [(s.grid, s.order, s.label) for s in after.switches() if s.switch == 2] == [(33, 0, 'My Own'), (5, 1, 'My Own')]


def test_a_block_changes_its_switch_and_leaves_what_was_the_switchs_own(preset):
    edit = A.assign_switch(preset, 33, 8, 'Gamma')
    use, = (s for s in made(preset, edit).switches() if s.grid == 33)
    assert (use.switch, use.label, use.own_label) == (8, 'Gamma', False) and names(edit) == ('assign_switch', None)
    assert A.assign_switch(preset, 33, 2).empty


def test_a_switch_is_taken_away(preset):
    edit = A.remove_switch(preset, 1)
    assert [(s.grid, s.order) for s in made(preset, edit).switches()] == [(3, 0), (33, 0)] and names(edit) == (None, None)


def test_label_colour_and_kind_are_the_switchs(preset):
    after = made(preset, A.label_switch(preset, 1, 'Both'))
    after = made(after, A.colour_switch(after, 1, 5))
    after = made(after, A.set_momentary(after, 1, True))
    assert [(s.label, s.own_colour, s.momentary) for s in after.switches() if s.switch == 1] == [('Both', 5, True)] * 2


def test_the_way_back_to_automatic_writes_the_buffer(preset):
    """Only commands that were recorded are sent."""
    first = A.label_switch(preset, 1, 'One')
    second = A.label_switch(first.do(preset), 1, 'Two')
    assert names(first) == ('set_switch_label', None) and names(second) == ('set_switch_label',) * 2
    assert second.undo_command.args['label'] == 'One'
    off = A.label_switch(first.do(preset), 1, '')
    assert names(off) == (None, 'set_switch_label') and made(first.do(preset), off).switches()[0].label == 'Alpha'
    first = A.colour_switch(preset, 1, 3)
    assert names(first) == ('set_switch_colour', None)
    assert names(A.colour_switch(first.do(preset), 1, 0)) == (None, 'set_switch_colour')


def test_a_new_controller_is_held_by_every_snapshot(preset):
    edit = A.set_controller(preset, 5, 1, Source.SNAPSHOTS, 0.0, 1.0)
    after = made(preset, edit)
    new = next(c for c in after.controllers() if c.grid == 5)
    assert (new.number, new.source, new.low, new.high) == (3, 19, 0.0, 1.0) and after.value((10, 8)) == 4
    assert {s.values[3] for s in after.snapshots()} == {0.75}
    assert edit.do_command.args == {'block': 5, 'param': 1, 'source': 19, 'number': 4}
    check_what_is_proven(after)


def test_a_controller_going_leaves_a_gap_that_the_next_one_takes(preset):
    edit = A.remove_controller(preset, 3, 1)
    after = made(preset, edit)
    assert [c.number for c in after.controllers()] == [0, 2] and sorted(after.snapshots()[3].values) == [0, 2]
    assert names(edit) == ('remove_controller', None)
    check_what_is_proven(after, stored=False)
    again = made(after, A.set_controller(after, 3, 1, Source.EXP2, 0.0, 1.0))
    assert sorted(again.snapshots()[3].values) == [0, 1, 2] and next(c for c in again.controllers() if c.grid == 3).number == 1
    assert A.remove_controller(preset, 5, 0).empty


def test_another_source_keeps_range_and_number(preset):
    preset = A.set_low(preset, 1, 0, 0.25).do(preset)
    edit = A.set_controller(preset, 1, 0, Source.MIDI, 0.0, 1.0, cc=20)
    new = next(c for c in made(preset, edit).controllers() if c.grid == 1)
    assert (new.number, new.source, new.low, new.cc) == (0, 18, 0.25, 20) and names(edit) == (None, None)


def test_a_footswitch_that_moves_a_value_shows_it(preset):
    edit = A.set_controller(preset, 1, 1, Source.FIRST_SWITCH + 7, 0.0, 0.5, label='Tone')
    after = made(preset, edit)
    use = next(s for s in after.switches() if s.kind == 'value')
    assert (use.switch, use.grid, use.param, use.label, use.lit) == (7, 1, 1, 'Tone', True) and edit.do_command.name == 'set_controller'
    after = made(after, A.set_controller(after, 1, 1, Source.EXP1))
    assert not [s for s in after.switches() if s.kind == 'value']
    for source in (0, 11, 17, 20):
        with pytest.raises(EditError):
            A.set_controller(preset, 1, 1, source, 0.0, 1.0)


def test_range_and_cc_have_small_commands_both_ways(preset):
    edit = A.set_high(preset, 1, 0, 0.7)
    assert made(preset, edit).controllers()[0].high == pytest.approx(0.7)
    assert names(edit) == ('set_controller_high',) * 2 and edit.undo_command.args['value'] == 1.0
    midi = A.set_controller(preset, 1, 1, Source.MIDI, 0.0, 1.0, cc=9).do(preset)
    edit = A.set_cc(midi, 1, 1, 10)
    assert (edit.do_command.args['number'], edit.undo_command.args['number']) == (10, 9)
    for wrong in (lambda: A.set_cc(preset, 1, 0, 5), lambda: A.set_low(preset, 5, 0, 0.5), lambda: A.set_cc(midi, 1, 1, 128)):
        with pytest.raises(EditError):
            wrong()


def test_the_cc_of_a_bypass_is_no_controller_of_a_value(preset):
    edit = A.set_bypass_cc(preset, 5, 33)
    after = made(preset, edit)
    assert after.value((10, 8)) == 3 and [c.cc for c in after.controllers() if c.param is None] == [33]
    assert after.snapshots() == preset.snapshots() and names(edit) == ('set_bypass_cc', None)
    assert made(after, A.set_bypass_cc(after, 5, 34)).controllers()[-2].cc == 34
    assert made(after, A.set_bypass_cc(after, 5, None)).controllers() == preset.controllers()


def test_a_snapshots_name_and_colour(preset):
    edit = A.name_snapshot(preset, 1, 'Loud')
    after = made(preset, edit)
    assert after.snapshots()[1].name == 'Loud' and after.value((10, 10, 1, 14)) is True and names(edit) == ('name_snapshot', None)
    assert names(A.name_snapshot(after, 1, 'Soft')) == ('name_snapshot',) * 2
    edit = A.colour_snapshot(preset, 2, 4)
    assert made(preset, edit).snapshots()[2].colour == 4 and edit.undo_command.args == {'snapshot': 2, 'colour': 0}


def test_a_value_and_a_bypass_in_one_snapshot(preset):
    after = made(preset, A.value_in_snapshot(preset, 3, 3, 1, 0.9))
    assert [round(s.values[1], 2) for s in after.snapshots()][:4] == [0.25, 0.25, 0.25, 0.9] and after.blocks() == preset.blocks()
    here = A.value_in_snapshot(preset, 0, 3, 1, 0.9)
    assert made(preset, here).block(3).values[1] == pytest.approx(0.9) and here.do_command.name == 'set_value'
    after = made(preset, A.bypass_in_snapshot(preset, 3, 1, False))
    assert [s.bypass[1] for s in after.snapshots()][:4] == [True, True, True, False] and after.block(1).enabled
    with pytest.raises(EditError):
        A.value_in_snapshot(preset, 3, 5, 0, 0.5)


@pytest.mark.parametrize('what', ['value', 'bypass'])
def test_what_is_put_into_a_snapshot_never_used_is_recalled_with_the_present_state(preset, what):
    """On a Floor such a snapshot takes the present state over, and with it what was put into it was lost."""
    assert not preset.snapshots()[5].valid
    preset = made(preset, edits.set_bypass(preset, 3, not preset.block(3).enabled))
    edit = A.value_in_snapshot(preset, 5, 3, 1, 0.9) if what == 'value' else A.bypass_in_snapshot(preset, 5, 1, False)
    after = made(preset, edit)
    there = edits.recalled(after, 5)
    assert after.snapshots()[5].valid and after.blocks() == preset.blocks() and there.block(3).enabled == preset.block(3).enabled
    assert there.block(3).values[1] == pytest.approx(0.9 if what == 'value' else preset.block(3).values[1])
    assert there.block(1).enabled == (what == 'value' and preset.block(1).enabled)
    assert not after.snapshots()[6].valid


def test_a_snapshot_never_used_gets_the_present_tempo(preset):
    preset = made(preset, edits.set_tempo(preset, 97.0))
    after = made(preset, A.bypass_in_snapshot(preset, 5, 3, True))
    assert [s.tempo for s in after.snapshots()[4:6]] == [120.0, 97.0]


def test_clear_all_leaves_the_commands(preset):
    parts = S.sections()
    parts[3][8][4] = [{10: 0, 11: {0: 3, 5: 'Send\0', 6: 0, 7: False}, 12: True, 13: False, 14: '\0', 15: False, 16: 0}]
    preset = Preset.decode(S.blob(parts))
    after = made(preset, A.clear_assignments(preset))
    assert [s.kind for s in after.switches()] == ['command'] and after.controllers() == [] and after.value((10, 8)) == 0
    assert all(s.values == {} for s in after.snapshots())


def test_several_edits_are_one_step(preset):
    edit = A.together('two', preset, [lambda p: A.set_controller(p, 5, 0, 19, 0.0, 1.0), lambda p: A.value_in_snapshot(p, 2, 5, 0, 0.1)])
    after = made(preset, edit)
    assert after.snapshots()[2].values[3] == pytest.approx(0.1) and edit.do_command is None


@pytest.mark.parametrize('shard', range(SHARDS))
def test_on_real_presets(shard):
    """Every kind of edit on every preset: undone to the byte, and what holds in every real preset still does."""
    for path in real_data.preset_files()[shard::SHARDS]:
        start = now = Preset.decode(path.read_bytes())
        if not start.blocks():
            continue
        dice, steps = random.Random(path.name), []
        block = dice.choice(start.blocks())
        param = dice.randrange(len(block.values))
        for make in (lambda p: A.assign_switch(p, block.grid, dice.choice((0, 3, 9)), 'Made'),
                     lambda p: A.assign_switch(p, block.grid, 7), lambda p: A.label_switch(p, 7, 'Own'),
                     lambda p: A.colour_switch(p, 7, 4), lambda p: A.set_momentary(p, 7, True), lambda p: A.set_bypass_cc(p, block.grid, 12),
                     lambda p: A.set_controller(p, block.grid, param, 19, 0, 1), lambda p: A.value_in_snapshot(p, 5, block.grid, param, 1),
                     lambda p: A.set_controller(p, block.grid, param, 13, 0, 1), lambda p: A.set_high(p, block.grid, param, 0),
                     lambda p: A.name_snapshot(p, 6, 'Six'), lambda p: A.colour_snapshot(p, 6, 3),
                     lambda p: A.bypass_in_snapshot(p, 6, block.grid, False), lambda p: A.remove_controller(p, block.grid, param),
                     lambda p: A.remove_switch(p, block.grid), A.clear_assignments):
            edit = make(now)
            steps.append(edit)
            now = edit.do(now)
            check_what_is_proven(Preset.decode(now.encode()), stored=False)
        for edit in reversed(steps):
            now = edit.undo(now)
        assert now.encode() == path.read_bytes() and now == start


def test_a_cabs_value_goes_into_the_current_snapshot_too(preset):
    """Else the old one comes back with the next choice of that snapshot."""
    preset = made(preset, A.set_controller(preset, 5, 1, Source.SNAPSHOTS, 0.0, 1.0, half=1))
    number = next(c.number for c in preset.controllers() if (c.grid, c.half) == (5, 1))
    for edit in (edits.set_value(preset, 5, 1, 0.25, half=1), A.value_in_snapshot(preset, 0, 5, 1, 0.25, half=1)):
        after = made(preset, edit)
        assert after.block(5).cab_values[1] == 0.25 and [s.values[number] for s in after.snapshots()[:2]] == [0.25, 0.5]
    changed = made(preset, edits.set_value(preset, 5, 1, 0.25, half=1))
    pasted = made(changed, edits.paste(changed, edits.copy(preset, 5), 5))
    assert pasted.block(5).cab_values[1] == 0.5 and pasted.snapshots()[0].values[number] == 0.5


def pedal(preset, grid):
    return [(c.source, c.position, c.wait) for c in preset.controllers() if c.grid == grid and c.param is None and c.cc is None]


def test_a_pedal_takes_a_bypass_over_from_a_switch_in_the_form_the_floor_stores(preset):
    edit = A.assign_pedal(preset, 33, 3)
    after = made(preset, edit)
    assert after.value((4, 3)) == [{0: 3, 1: {0: 3, 1: 0, 2: None, 3: None, 4: 2, 5: 33, 9: 5, 10: 300, 11: False, 12: 0}}]
    assert not [s for s in after.switches() if s.grid == 33] and names(edit) == (None, None)
    assert after.value((10, 8)) == preset.value((10, 8))              # (a bypass's is not counted, and the snapshots hold nothing)


def test_another_pedal_keeps_position_and_wait_and_a_switch_takes_it_back(preset):
    after = made(preset, A.assign_pedal(preset, 33, 3))
    after = made(after, A.set_pedal(after, 33, position=99, wait=1000))
    after = made(after, A.assign_pedal(after, 33, 1))
    assert pedal(after, 33) == [(1, 99, 1000)]
    edit = A.assign_switch(after, 33, 4, 'Gamma')
    assert pedal(made(after, edit), 33) == [] and names(edit) == (None, None)
    assert pedal(made(after, A.remove_switch(after, 33)), 33) == []


def test_a_pedal_leaves_the_cc_of_the_bypass(preset):
    after = made(preset, A.set_bypass_cc(preset, 5, 20))
    after = made(after, A.assign_pedal(after, 5, 2))
    assert [c.cc for c in after.controllers() if c.grid == 5] == [None, 20]


def test_the_toe_switch_is_written_whole(preset):
    edit = A.assign_switch(preset, 5, A.TOE, 'Amp')
    assert [s.switch for s in made(preset, edit).switches() if s.grid == 5] == [12] and names(edit) == (None, None)


@pytest.mark.parametrize('what', [dict(position=100), dict(position=-1), dict(wait=1001), dict(wait=True)])
def test_what_a_pedal_cannot_be_set_to(preset, what):
    after = made(preset, A.assign_pedal(preset, 5, 2))
    with pytest.raises(EditError):
        A.set_pedal(after, 5, **what)
    with pytest.raises(EditError):
        A.set_pedal(preset, 5, position=5)
    with pytest.raises(EditError):
        A.assign_pedal(preset, 5, 4)


def test_a_switch_holds_eight(preset):
    parts = S.sections()
    parts[3][8][6] = [S.on_switch(n, 1, 'x', True) for n in range(8)]
    with pytest.raises(EditError):
        A.assign_switch(Preset.decode(S.blob(parts)), 5, 6)


def test_a_pedals_bypass_of_real_presets_is_what_we_write():
    seen = 0
    for path in real_data.preset_files():
        preset = Preset.decode(path.read_bytes())
        for held in [c for c in preset.controllers() if c.param is None and c.source in A.PEDALS]:
            without = A.remove_switch(preset, held.grid).do(preset)
            again = A.assign_pedal(without, held.grid, held.source, held.position, held.wait).do(without)
            assert again.value((4,)) == preset.value((4,)) and again.encode() == preset.encode()
            seen += 1
    assert seen


# ------------------------------------------------------------------------------------------------- left out of snapshots

def test_a_blocks_bypass_is_left_out_of_the_snapshots_and_taken_in_again(preset):
    edit = A.set_snapshot_bypass(preset, 1, False)
    after = made(preset, edit)
    assert after.value((10, 13)) == [grid != 1 for grid in range(40)] and names(edit) == (None, None)
    assert after.left_out(1) and not after.left_out(3) and A.set_snapshot_bypass(after, 1, False).empty
    # (a snapshot recalled meanwhile left its own copy as it was: the block stays as it is heard, and the copy follows)
    after = after.replace((10, 10, 0, 3, 1, 1), leaf(False))
    after = made(after, A.set_snapshot_bypass(after, 1, True))
    assert after.block(1).enabled and after == preset
    for grid in (30, 2):                                              # a split, an empty place
        with pytest.raises(EditError):
            A.set_snapshot_bypass(preset, grid, False)


@pytest.mark.parametrize('source', [Source.MIDI, 4, 13])
def test_a_controllers_value_is_left_out_of_the_snapshots(preset, source):
    was = made(preset, A.set_controller(preset, 5, 1, source, 0.0, 1.0, 20))
    edit = A.set_snapshot_control(was, 5, 1, False)
    after = made(was, edit)
    assert [c.left_out for c in after.controllers() if c.grid == 5] == [True] and names(edit) == (None, None)
    after = after.replace(edits._row(after, 0, next(c.number for c in after.controllers() if c.grid == 5)) + (2,), leaf(0.1))
    assert made(after, A.set_snapshot_control(after, 5, 1, True)) == was


def test_only_what_has_the_choice_can_be_left_out(preset):
    for grid, param in ((1, 0), (3, 1), (5, 0)):                      # EXP 1, the snapshots, nothing
        with pytest.raises(EditError):
            A.set_snapshot_control(preset, grid, param, False)


def test_another_source_keeps_the_choice_only_where_it_has_one(preset):
    was = A.set_controller(preset, 5, 1, Source.MIDI, 0.0, 1.0, 20).do(preset)
    was = A.set_snapshot_control(was, 5, 1, False).do(was)
    for source, left in ((13, True), (4, True), (Source.EXP2, False), (Source.SNAPSHOTS, False)):
        edit = A.set_controller(was, 5, 1, source, 0.0, 1.0)
        assert [c.left_out for c in made(was, edit).controllers() if c.grid == 5] == [left]
        assert names(edit) == (None, None)                            # (what the Floor's own command does with it was not recorded)


def test_lane_bs_own_end_is_apart_from_the_split_at_its_place(preset):
    was = made(preset, A.set_controller(preset, 30, 0, Source.EXP2, 0.0, 1.0))
    was = R.set_input(was, 20, 1).do(was)
    was = R.own_input(was, 1).do(was)
    edit = A.set_controller(was, 30, 1, Source.SNAPSHOTS, -96.0, 0.0, half=1)
    after = made(was, edit)
    assert names(edit) == (None, None) and [(c.param, c.half) for c in after.controllers() if c.grid == 30] == [(0, 0), (1, 1)]
    after = made(after, A.value_in_snapshot(after, 2, 30, 1, -20.0, half=1))
    assert made(after, A.remove_controller(after, 30, 1, half=1)).controllers() == was.controllers()
