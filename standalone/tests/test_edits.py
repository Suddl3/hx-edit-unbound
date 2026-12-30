import random

import pytest

from hxhost import edits as E
from hxhost import edits_assign as A
from hxhost import edits_route as R
from hxhost import preset as P
import preset_samples as S
from proven import check_what_is_proven
import real_data
from recorded import blobs

SHARDS = 8


@pytest.fixture
def preset():
    return P.Preset.decode(S.blob())


def there_and_back(preset, edit):
    after = edit.do(preset)
    assert P.Preset.decode(after.encode()).encode() == after.encode()
    assert edit.undo(after).encode() == preset.encode()
    assert edit.undo(P.Preset.decode(after.encode())).encode() == preset.encode()
    return after


# ------------------------------------------------------------------------------------------- each edit

def test_value_with_its_snapshot_copy(preset):
    edit = E.set_value(preset, 1, 0, 0.75)
    after = there_and_back(preset, edit)
    assert after.block(1).values == [0.75, 0.5, 3]
    assert [s.values[0] for s in after.snapshots()][:2] == [0.75, 0.25]
    assert edit.do_command == E.Command('set_value', {'block': 1, 'param': 0, 'value': 0.75})
    assert edit.undo_command.args['value'] == 0.25


def test_values_keep_their_type(preset):
    after = E.set_value(preset, 1, 2, 7.0).do(preset)
    assert after.block(1).values[2] == 7 and isinstance(after.block(1).values[2], int)
    assert E.set_value(preset, 1, 1, 1).do(preset).block(1).values[1] == 1.0
    assert E.set_value(preset, 22, 1, 6).do(preset).node((1, 22, 2, 20, 11, 4, 1)).raw == b'\xcc\x06'
    with pytest.raises(P.PresetError):
        E.set_value(preset, 1, 2, 0.5)


def test_a_cabs_value_writes_the_whole_buffer_a_splits_does_not(preset):
    cab = E.set_value(preset, 5, 1, 0.25, half=1)
    assert there_and_back(preset, cab).block(5).cab_values == [1, 0.25] and cab.do_command is None
    split = E.set_value(preset, 30, 0, 0.0)
    assert there_and_back(preset, split).routing()[1].split.values[0] == 0.0 and split.do_command.args['block'] == 30


def test_an_inputs_value_has_the_small_command(preset):
    edit = E.set_value(preset, 0, 1, -60)
    assert there_and_back(preset, edit).routing()[0].inputs[0].values[1] == -60.0
    assert edit.do_command == E.Command('set_value', {'block': 0, 'param': 1, 'value': -60.0})


def test_what_is_not_there_is_refused(preset):
    for wrong in (lambda: E.set_value(preset, 1, 3, 0.5), lambda: E.set_value(preset, 2, 0, 0.5), lambda: E.set_bypass(preset, 2, True),
                  lambda: E.clear(preset, 0), lambda: E.move(preset, 1, 3), lambda: E.move(preset, 1, 10), lambda: E.copy(preset, 2),
                  lambda: E.set_value(preset, 40, 0, 1.0), lambda: E.change_model(preset, 1, {19: 8, 20: None}),
                  lambda: E.paste(preset, E.copy(preset, 1), 9)):
        with pytest.raises(P.PresetError):
            wrong()


def test_a_snapshot_never_used_recalls_nothing_and_gets_what_is_there(preset):
    now = E.set_value(preset, 3, 1, 0.875).do(preset)
    now = E.set_bypass(now, 3, True).do(now)
    assert [s.valid for s in now.snapshots()[3:5]] == [True, False]
    unused, used = E.recalled(now, 4), E.recalled(now, 1)
    assert unused.block(3) == now.block(3) and unused.current_snapshot == 4
    row = unused.snapshots()[4]
    assert row.bypass[3] is True and 0.875 in row.values.values() and not row.valid
    assert not used.block(3).enabled and used.block(3).values[1] != 0.875


def test_bypass_with_lamp_and_snapshot(preset):
    edit = E.set_bypass(preset, 3, True)
    after = there_and_back(preset, edit)
    use = after.switches()[1]
    assert after.block(3).enabled and use.lit and use.colour == 0x84FF00
    assert [s.bypass[3] for s in after.snapshots()][:2] == [True, False]
    assert edit.do_command == E.Command('set_bypass', {'block': 3, 'on': True}) and edit.undo_command.args['on'] is False


def test_a_change_to_what_it_is_changes_nothing(preset):
    assert E.set_bypass(preset, 1, True).empty and E.set_value(preset, 1, 0, 0.25).empty


def test_clear_takes_the_assignments(preset):
    edit = E.clear(preset, 1)
    after = there_and_back(preset, edit)
    assert after.block(1) is None and after.node(P.Preset.path_of(1)).plain() == S.EMPTY
    assert [(s.switch, s.order, s.grid) for s in after.switches()] == [(1, 0, 3), (2, 0, 33)]
    assert [(c.number, c.grid) for c in after.controllers()] == [(1, 22), (0, 3)]
    assert after.snapshots()[0].values == {0: 0.25, 1: pytest.approx(0.1)} and after.value((10, 8)) == 2
    assert edit.do_command == E.Command('clear_block', {'block': 1}) and edit.undo_command is None


def test_an_emptied_switch_is_nil(preset):
    after = E.clear(E.clear(preset, 1).do(preset), 3)
    assert after.do(E.clear(preset, 1).do(preset)).value((3, 8, 1)) is None


def test_clearing_lane_b_takes_split_and_join_away(preset):
    edit = E.clear(preset, 33)
    after = there_and_back(preset, edit)
    route = after.routing()[1]
    assert (route.topology, route.split.used, route.join.used) == (0, False, False) and edit.do_command is None


def test_move_takes_assignments_and_snapshots_along(preset):
    edit = E.move(preset, 3, 7)
    after = there_and_back(preset, edit)
    assert after.block(3) is None and after.block(7).model == 20
    assert [s.grid for s in after.switches()] == [1, 7, 33] and [c.grid for c in after.controllers()] == [1, 22, 7]
    assert after.snapshots()[0].bypass[7] is False and after.snapshots()[0].bypass[3] is True
    assert edit.undo_command == E.Command('move_block', {'source': 7, 'target': 3})


def test_move_into_an_empty_lane_b(preset):
    edit = E.move(preset, 3, 15)
    route = there_and_back(preset, edit).routing()[0]
    assert (route.topology, route.split.place, route.join.place, edit.do_command.name) == (1, 5, 9, 'move_block')
    assert edit.undo_command is None                       # (a lane B that closes was not recorded)


def test_a_lane_b_in_use_keeps_its_split_and_join(preset):
    clip = E.copy(preset, 1)
    for edit in (E.paste(preset, clip, 33), E.paste(preset, clip, 38), E.move(preset, 33, 38), E.change_model(preset, 33, clip.element)):
        assert there_and_back(preset, edit).routing() == preset.routing()
    assert E.move(preset, 33, 38).do_command.name == 'move_block'


def test_emptying_lane_b_takes_its_own_input_and_output():
    parts = S.sections()
    split, join = parts[1][22][10][20], parts[1][22][19][20]
    parts[1][21], split[18], join[18] = 4, False, False
    split[14], join[16] = {5: 2, 7: S.values(False, -48.0, 0.5)}, {6: 3, 7: S.values(0.5, 0.0)}
    preset = P.Preset.decode(S.blob(parts))
    check_what_is_proven(there_and_back(preset, E.clear(preset, 33)))


def test_move_to_the_other_dsp(preset):
    edit = E.move(preset, 1, 21)
    assert there_and_back(preset, edit).block(21).model == 10 and edit.do_command is None


def test_change_model(preset):
    element = S.block(77, 0.5, 0.5, kind=1)
    edit = E.change_model(preset, 3, element, 'Delta')
    after = there_and_back(preset, edit)
    assert after.block(3).model == 77 and not after.block(3).enabled
    assert [(s.grid, s.label) for s in after.switches()] == [(1, 'Alpha'), (3, 'Delta'), (33, 'My Own')]
    assert [c.grid for c in after.controllers()] == [1, 22]
    assert edit.do_command == E.Command('set_model', {'block': 3, 'model': 77, 'cab': -1})


def test_add_a_block(preset):
    edit = E.change_model(preset, 4, S.block(77, 0.5))
    assert there_and_back(preset, edit).block(4).model == 77
    assert edit.do_command.name == 'add_block' and edit.undo_command == E.Command('clear_block', {'block': 4})
    assert E.change_model(preset, 12, S.block(77, 0.5)).do_command is None


def test_paste(preset):
    clip = E.copy(preset, 3)
    after = there_and_back(preset, E.paste(preset, clip, 1, 'Beta'))
    assert after.block(1).values == preset.block(3).values and not any(s.bypass[1] for s in after.snapshots())
    assert [(s.label, s.lit) for s in after.switches()] == [('Beta', False), ('Beta', False), ('My Own', False)]
    assert after.controllers()[0].grid == 22
    assert there_and_back(preset, E.paste(preset, clip, 38)).block(38).model == 20


def test_an_edit_for_another_preset_is_refused(preset):
    edit = E.set_value(preset, 1, 1, 0.75)
    after = edit.do(preset)
    with pytest.raises(E.EditError):
        edit.do(after)
    with pytest.raises(E.EditError):
        edit.undo(preset)


# ------------------------------------------------------------------------------------------- real presets

def random_edits(preset, rng):
    """Edits that fit this preset, one of each kind."""
    blocks = [b for b in preset.blocks() if b.values]
    empty = [g for g in range(40) if P.lane_place(g)[1] is not None and preset.element(g).type == 'empty']
    if not blocks:
        return
    one, two = rng.choice(blocks), rng.choice(blocks)
    param = rng.randrange(len(one.values))
    old = one.values[param]
    yield E.set_value(preset, one.grid, param, not old if isinstance(old, bool) else old + 1)
    yield E.set_bypass(preset, one.grid, not one.enabled)
    yield E.clear(preset, one.grid)
    yield E.paste(preset, E.copy(preset, one.grid), two.grid, 'Name')
    yield E.change_model(preset, two.grid, preset.node(preset.path_of(one.grid)), 'Name')
    if empty:
        yield E.move(preset, one.grid, rng.choice(empty))
        yield E.paste(preset, E.copy(preset, two.grid), rng.choice(empty))


def check_edit(before, after):
    check_what_is_proven(after)
    for old, new in zip(before.routing(), after.routing()):
        if bool(old.topology) == bool(new.topology):                  # lane B neither opened nor closed: nothing moves
            assert old == new


@pytest.mark.parametrize('shard', range(SHARDS))
def test_do_and_undo_on_real_presets(shard):
    rng = random.Random(shard)
    done = 0
    for path in real_data.preset_files()[shard::SHARDS]:
        preset = P.Preset.decode(path.read_bytes())
        for edit in random_edits(preset, rng):
            check_edit(preset, there_and_back(preset, edit))
            done += 1
        # a run of edits, each on the one before, taken back in the other order
        now, made = preset, []
        for _ in range(3):
            choices = list(random_edits(now, rng))
            if choices:
                made.append(rng.choice(choices))
                now = made[-1].do(now)
        for edit in reversed(made):
            now = edit.undo(now)
        assert now.encode() == path.read_bytes()
    assert done > 200


# ------------------------------------------------------------------------------------------- HX Edit and the Floor

@pytest.fixture(scope='module')
def recorded():
    for path in real_data.recordings():                               # the one with many buffers
        found = [(t, way, P.Preset.decode(blob)) for t, way, blob in blobs(path)]
        if len(found) >= 15:
            return found
    pytest.skip('no such recording')


def at(recorded, seconds):
    return next(p for t, _, p in recorded if abs(t - seconds) < 0.06)


def without_selection(preset):
    return preset.replace((6,), P.leaf(None)).encode()


def test_recorded_buffers_go_through_unchanged(recorded):
    assert len(recorded) >= 15 and {way for _, way, _ in recorded} == {'in', 'out'}
    for _, _, preset in recorded:
        assert preset.replace((6,), preset.node((6,))).encode() == preset.encode()


def test_paste_is_hx_edits_own(recorded):
    """Equal to the byte, but for the values HX Edit's clipboard rounds: those by a last bit."""
    before, after = at(recorded, 151.6), at(recorded, 155.1)
    name = next(s.label for s in after.switches() if s.grid == 7)
    edit = E.paste(before, E.copy(before, 4), 7, name)
    mine, path = edit.do(before), P.Preset.path_of(7) + (20, 11, 4)
    assert mine.value(path) == pytest.approx(after.value(path), rel=1e-6)
    assert without_selection(mine.replace(path, after.node(path))) == without_selection(after)
    assert without_selection(edit.undo(mine)) == without_selection(at(recorded, 157.4))


def test_bypass_is_what_the_floor_does_to_the_byte(recorded):
    """A snapshot that differs from the other in two blocks' bypass only: the same as the two bypasses, but for the
    snapshot's own number and what the snapshots hold."""
    before, after = at(recorded, 104.2), at(recorded, 105.4)
    changed = [b.grid for b in before.blocks() if b.enabled != after.block(b.grid).enabled]
    assert len(changed) == 2
    now = before
    for grid in changed:
        now = E.set_bypass(now, grid, after.block(grid).enabled).do(now)
    assert now.replace((10,), P.leaf(None)).encode() == after.replace((10,), P.leaf(None)).encode()


def test_a_value_finds_its_snapshot_copy_after_a_gap(preset):
    """The Floor keeps the numbers when a controller goes: a copy's place is not its number."""
    parts = S.sections()
    parts[4][1] = parts[4][1][:1]                                     # number 2 becomes 7, behind a row left over
    parts[4][1].append(S.control(7, 1, 22, 0))
    for snapshot in parts[10][10]:
        snapshot[2][2:4] = [[False, 24, 0.1], [False, 7, 0.1]]
    gap = P.Preset.decode(S.blob(parts))
    assert E.set_value(gap, 22, 0, 0.5).do(gap).snapshots()[0].values[7] == 0.5


def test_a_bypass_controller_going_renumbers_the_copies_and_is_not_counted(preset):
    parts = S.sections()
    parts[4][18] = [{0: 1, 1: {0: 18, 1: 20, 2: None, 3: None, 4: 2, 5: 5, 9: 5, 10: 300, 11: True, 12: 0}}]
    parts[4][19] = [S.control(3, 19, 3, 1)]
    for snapshot in parts[10][10]:
        snapshot[2][1] = [False, 3, 0.25]
    preset = P.Preset.decode(S.blob(parts))
    after = there_and_back(preset, E.clear(preset, 5))
    assert sorted(c.number for c in after.controllers()) == [0, 1, 2] and after.value((10, 8)) == 3
    assert after.snapshots()[0].values == pytest.approx({0: 0.25, 1: 0.1, 2: 0.25})


def test_a_block_left_out_of_the_snapshots_stays_so_where_it_goes(preset):
    """Written whole each time: what the Floor's own commands do with it was not recorded."""
    was = there_and_back(preset, A.set_snapshot_bypass(preset, 1, False))
    for edit, there in ((E.move(was, 1, 2), {2}), (E.move(was, 5, 2), {1}), (E.swap(was, 1, 5), {5}), (E.move(was, 1, 27), {27})):
        after = there_and_back(was, edit)
        assert {grid for grid in range(40) if after.left_out(grid)} == there
        assert (edit.do_command is None) == (there != {1})
    edit = E.clear(was, 1)
    assert not there_and_back(was, edit).left_out(1) and edit.do_command is None
    assert E.clear(preset, 1).do_command and E.move(preset, 1, 2).undo_command
    model = there_and_back(was, E.change_model(was, 1, preset.value(preset.path_of(5))))
    assert model.left_out(1)
    strange = preset.replace((10, 13, 2), P.leaf(False))                # (an empty place that was left so)
    edit = E.change_model(strange, 2, preset.value(preset.path_of(5)))
    assert not there_and_back(strange, edit).left_out(2) and edit.do_command is None
    strange = preset.replace((10, 13, 13), P.leaf(False))               # (lane B's split and join come with this one)
    assert not there_and_back(strange, E.change_model(strange, 13, preset.value(preset.path_of(5)))).left_out(13)


def test_what_moves_lane_bs_own_ends_goes_with_lane_b(preset):
    was = R.own_output(preset, 1).do(preset)
    was = there_and_back(was, A.set_controller(was, 39, 1, 13, -60.0, 20.0, half=1))
    grid = next(b.grid for b in was.blocks() if b.dsp == 1 and b.lane == 1)
    for edit in (E.move(was, grid, 21), E.clear(was, grid)):
        after = there_and_back(was, edit)
        assert not [c for c in after.controllers() if c.half] and not [s for s in after.switches() if s.grid == 39]
        assert edit.do_command is None
        check_what_is_proven(after)


def test_a_bypass_or_a_value_held_by_snapshots_makes_the_current_one_used(preset):
    """As a Floor does, which also keeps it so when the change is taken back by a small command."""
    there = E.recalled(preset, 5)
    used = lambda p: p.snapshots()[5].valid
    assert not used(there) and E.set_bypass(there, 3, there.block(3).enabled).empty
    assert not used(E.set_value(there, 3, 0, 0.875).do(there))
    for edit in (E.set_bypass(there, 3, not there.block(3).enabled), E.set_value(there, 3, 1, 0.875)):
        after = edit.do(there)
        assert used(after) and not edit.empty
        back = edit.undo(after)
        assert used(back) and back.blocks() == there.blocks() and edit.do(back).encode() == after.encode()
        assert not used(E.recalled(there, 5))
