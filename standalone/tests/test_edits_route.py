"""Edits of the routing. What the Floor does is in test_recorded_assign.py."""
import pytest
import preset_samples as S
import real_data
from hxhost import edits_assign as A
from hxhost import edits_route as R
from hxhost.edits import EditError
from hxhost.preset import Preset
from hxhost.protocol import Source
from proven import check_what_is_proven


@pytest.fixture
def preset():
    return Preset.decode(S.blob())                                    # (DSP 2 has a lane B: split 3, join 4)


def made(preset, edit):
    after = edit.do(preset)
    assert Preset.decode(after.encode()).encode() == after.encode() and edit.undo(after) == preset
    return after


def test_split_and_join_change_their_place(preset):
    edit = R.place_join(preset, 1, 7)
    after = made(preset, edit)
    assert after.routing()[1].join.place == 7 and (edit.do_command.args, edit.undo_command.args) == ({'block': 27}, {'block': 24})
    assert made(after, R.place_split(after, 1, 5)).routing()[1].split.place == 5
    for wrong in (lambda: R.place_split(preset, 1, 5), lambda: R.place_join(preset, 1, 10), lambda: R.place_split(preset, 0, 2)):
        with pytest.raises(EditError):
            wrong()


def test_lane_b_gets_its_own_ends_and_gives_them_back(preset):
    seen = []
    for change in (R.own_output, R.own_input, R.back_to_join, R.back_to_split):
        edit = change(preset, 1)
        preset = made(preset, edit)
        check_what_is_proven(preset)
        seen.append((preset.routing()[1].topology, edit.do_command and edit.do_command.args['block']))
    assert seen == [(2, 39), (4, 30), (3, 29), (1, 21)]


def test_own_output_has_a_small_way_back_only_from_the_end(preset):
    assert R.own_output(preset, 1).undo_command is None
    at_end = R.place_join(preset, 1, 9).do(preset)
    assert R.own_output(at_end, 1).undo_command.args == {'block': 29}


def test_lane_bs_own_input_begins_with_lane_as_source(preset):
    for source in (0, 1, 3):
        first = R.set_input(preset, 20, source).do(preset)
        own = made(first, R.own_input(first, 1)).routing()[1].inputs[1]
        assert own.source == source


def test_the_splits_type(preset):
    edit = R.set_split_type(preset, 1, 256, [0.5, False])
    split = made(preset, edit).routing()[1].split
    assert (split.model, split.values, split.place) == (256, [0.5, False], 3) and edit.do_command.args == {'block': 30, 'model': 256}


def test_inputs_and_outputs(preset):
    edit = R.set_input(preset, 0, 2)
    assert made(preset, edit).routing()[0].inputs[0].source == 2 and edit.undo_command.args == {'block': 0, 'source': 1}
    edit = R.set_output(preset, 9, 3)
    assert made(preset, edit).routing()[0].outputs[0].target == 3 and edit.do_command.args == {'block': 9, 'target': 3}
    assert R.set_input(preset, 0, 0).do_command is None               # (none was not recorded)
    for grid in (30, 39, 1):
        with pytest.raises(EditError):
            R.set_input(preset, grid, 1)
    own = R.own_input(preset, 1).do(preset)
    assert made(own, R.set_input(own, 30, 4)).routing()[1].inputs[1].source == 4


def test_on_real_presets():
    for path in real_data.preset_files():
        preset = Preset.decode(path.read_bytes())
        for dsp, route in enumerate(preset.routing()):
            if not route.topology:
                continue
            for change in (R.own_input if route.split.used else R.back_to_split, R.own_output if route.join.used else R.back_to_join):
                check_what_is_proven(made(preset, change(preset, dsp)))


def test_what_moves_lane_bs_own_end_goes_with_it(preset):
    preset = R.set_input(preset, 20, 1).do(preset)
    for own, back, grid in ((R.own_input, R.back_to_split, 30), (R.own_output, R.back_to_join, 39)):
        was = own(preset, 1).do(preset)
        for param, source in ((0, 13), (1, Source.SNAPSHOTS)):
            was = made(was, A.set_controller(was, grid, param, source, 0.0, 1.0, half=1))
        edit = back(was, 1)
        after = made(was, edit)
        assert after.controllers() == preset.controllers() and after.switches() == preset.switches() and edit.do_command is None
        check_what_is_proven(after)
        assert back(own(preset, 1).do(preset), 1).do_command is not None
