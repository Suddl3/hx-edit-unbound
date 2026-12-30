import preset_samples as samples
from hxhost import edits
from hxhost import edits_route as route
from hxhost.journal import MOST, BufferStep, Journal, OwnStep, SnapshotStep
from hxhost.preset import Preset

START = Preset.decode(samples.blob())


def turn(preset, *values):
    for value in values:
        edit = edits.set_value(preset, 1, 0, value)
        preset = edit.do(preset)
        yield edit, preset


def test_a_drag_is_one_exact_step():
    journal = Journal()
    for edit, now in turn(START, 0.3, 0.5, 0.75):
        journal.add(edit, 'drag')
    assert journal.at == 1 and len(journal.last.changes) == len(edit.changes)
    assert journal.last.undo(now) == START and journal.last.do(START) == now
    assert journal.last.undo_command.args['value'] == 0.25 and journal.last.do_command.args['value'] == 0.75


def test_a_drag_back_to_its_start_is_no_step():
    journal = Journal()
    for edit, now in turn(START, 0.5, 0.25):
        journal.add(edit, 'drag')
    assert now == START and journal.last is None and journal.at == 0
    for edit, now in turn(START, 0.5):
        journal.add(edit, 'drag')
    assert journal.at == 1


def test_position_and_redo():
    journal = Journal()
    for n in range(3):
        journal.add(SnapshotStep(n, n + 1))
    journal.undone()
    journal.undone()
    assert (journal.at, journal.last, journal.next) == (1, SnapshotStep(0, 1), SnapshotStep(1, 2))
    journal.redone()
    assert journal.at == 2
    journal.add(SnapshotStep(5, 6))
    assert journal.next is None and journal.at == 3
    journal.clear()
    assert journal.last is None and journal.at == 3


def test_a_value_at_rest_ends_its_step():
    now = [0.0]
    journal = Journal(lambda: now[0])
    steps = list(turn(START, 0.3, 0.4, 0.5))
    for wait, (edit, _) in zip((0, 0.9, 1.1), steps):
        now[0] += wait
        journal.add(edit, 'unit', 1.0)
    assert journal.at == 2


def edit(value=0.5):
    return next(turn(START, value))[0]


def test_unsaved_goes_by_the_steps_between_not_by_their_number():
    journal = Journal()
    journal.add(edit())
    journal.add(edit(0.6))
    journal.stored()
    journal.undone()
    assert journal.unsaved
    journal.redone()
    assert not journal.unsaved
    for _ in range(2):
        journal.undone()
    assert journal.unsaved                              # (as it was loaded, which is not what is stored now)
    for _ in range(2):
        journal.redone()
    assert not journal.unsaved
    journal.undone()
    journal.add(edit(0.7))
    assert journal.at == 2 and journal.unsaved          # (as many steps as at the save, but others)
    journal.undone()
    journal.undone()
    assert journal.unsaved
    journal.stored()
    assert not journal.unsaved


def test_a_drag_over_a_save_is_unsaved():
    journal = Journal()
    first, second = turn(START, 0.5, 0.6)
    journal.add(first[0], 'drag')
    journal.stored()
    journal.add(second[0], 'drag')
    assert journal.unsaved
    journal.undone()
    assert not journal.unsaved


def test_a_snapshot_chosen_or_a_look_is_no_unsaved_step():
    journal = Journal()
    journal.add(edit())
    journal.add(SnapshotStep(0, 1))
    journal.stored()
    journal.undone()
    assert not journal.unsaved
    journal.add(SnapshotStep(0, 2))
    journal.add(OwnStep(lambda: None, lambda: None))
    assert not journal.unsaved
    journal.undone()
    journal.undone()
    journal.undone()
    assert journal.unsaved


def test_an_emptied_history_does_not_make_a_change_a_saved_one():
    journal = Journal()
    journal.clear()
    assert not journal.unsaved
    journal.add(edit())
    journal.clear()
    assert journal.unsaved


def test_the_oldest_steps_go_and_the_stored_one_is_still_known():
    journal = Journal()
    journal.stored()
    for n in range(MOST + 1):
        journal.add(edit(0.5 + n / 1000))
        if n == 0:
            journal.stored()
    for _ in range(MOST):
        journal.undone()
    assert journal.last is None and not journal.unsaved
    for _ in range(MOST):
        journal.redone()
    journal.add(edit(0.9))
    for _ in range(MOST):
        journal.undone()
    assert journal.unsaved


def test_a_step_still_to_be_settled_is_the_two_presets_where_something_is_taken_out_of_it():
    edit = route.own_input(START, 1)
    after, journal = edit.do(START), Journal()
    journal.add(edit)
    journal.wait(after)
    journal.add(SnapshotStep(0, 1))
    journal.amend(lambda step: step)
    assert journal.steps == (BufferStep(START, after), SnapshotStep(0, 1))


def waiting(*values, was=0.25):
    """What Echoes.waiting() gives for values of turn() sent one after the other."""
    return {('value', 1, 0, 0): list(zip(values, (was, *values)))}


def test_a_value_set_after_the_snapshot_that_is_told_late_lies_over_it():
    journal = Journal()
    journal.add(SnapshotStep(3, 0))
    (first, now), = turn(START, 0.5)
    journal.add(first)
    after = journal.add_under(SnapshotStep(0, 1), journal.later(waiting(0.5)), now)
    snapshot, value = journal.steps[1:]
    assert journal.steps[0] == SnapshotStep(3, 0) and snapshot == SnapshotStep(0, 1) and journal.at == 3
    assert after.current_snapshot == 1 and after.block(1).values[0] == 0.5
    assert value.undo(after) == edits.recalled(START, 1)


def test_a_drag_is_split_where_the_snapshot_came():
    journal = Journal()
    for edit, now in turn(START, 0.5, 0.75, 0.125):
        journal.add(edit, 'drag')
    after = journal.add_under(SnapshotStep(0, 1), journal.later(waiting(0.75, 0.125, was=0.5)), now, 'on')
    below, snapshot, above = journal.steps
    assert (below.undo_command.args['value'], below.do_command.args['value']) == (0.25, 0.5) and below.do(START).block(1).values[0] == 0.5
    assert above.undo(after) == edits.recalled(below.do(START), 1) and above.do_command.args['value'] == 0.125
    journal.add(edits.set_value(after, 1, 0, 0.625), 'on')          # (the drag goes on)
    assert len(journal.steps) == 3 and journal.at == 3


def test_an_undo_taken_after_the_snapshot_is_a_step_over_it():
    journal = Journal()
    (first, now), = turn(START, 0.5)
    journal.add(first)
    journal.undone()
    after = journal.add_under(SnapshotStep(0, 1), journal.later({('value', 1, 0, 0): [(0.25, 0.5)]}), START)
    assert journal.steps[:2] == (first, SnapshotStep(0, 1)) and after.block(1).values[0] == 0.25


def test_what_is_told_late_does_not_move_what_is_stored():
    (first, now), = turn(START, 0.5)
    for saves, unsaved in ((True, False), (False, True)):
        journal = Journal()
        journal.add(first)
        if saves:
            journal.stored()
        after = journal.add_under(SnapshotStep(0, 1), journal.later(waiting(0.5)), now)
        assert journal.unsaved == unsaved
        journal.add(edits.set_value(after, 1, 0, 0.75))
        assert journal.unsaved
        journal.undone()
        assert journal.unsaved == unsaved
        journal.undone()
        assert journal.unsaved == saves


def test_what_the_floor_took_after_a_store_at_the_unit_is_not_stored():
    journal = Journal()
    for edit, now in turn(START, 0.5, 0.75):
        journal.add(edit, 'drag')
    journal.stored(journal.later(waiting(0.75, was=0.5)), now)      # (in the middle of the drag)
    assert journal.unsaved and journal.at == 2 and journal.last.undo(now).block(1).values[0] == 0.5
    journal.undone()
    assert not journal.unsaved


def test_what_the_unit_did_before_a_change_here_lies_under_it():
    journal = Journal()
    here = edit()
    journal.add(here, 'drag')
    other = edits.set_value(START, 3, 0, 0.75)
    journal.add_told(other, [(here, False, here.undo_command.args['value'])], 'unit')
    assert journal.steps == (other, here) and journal.at == 2
    journal.add(next(turn(here.do(START), 0.6))[0], 'drag')         # (the drag goes on)
    assert len(journal.steps) == 2 and journal.last.do_command.args['value'] > 0.59
