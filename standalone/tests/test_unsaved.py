"""view.unsaved: whether a load would lose something the player has made."""
import threading

import pytest
from hxhost import edits, notices
from hxhost.protocol import Ed, K
from hxhost.session import LOADED_ANEW
from hxhost.view import Place
from made_up import floor
from test_session import Rig, rig  # noqa: F401


def saved(rig):
    place, loads = rig.view.place, rig.view.undo.loads
    rig.session.ask(lambda: rig.session.save((place.setlist, place.number, loads)))
    rig.rest()


def again(rig, meanwhile=lambda: None):
    """The cable out and in."""
    rig.fake.lose_link(away=60)
    rig.until(lambda v: not v.connected)
    meanwhile()
    rig.fake.come_back()
    rig.until(lambda v: v.connected)
    rig.rest()


def turned(rig, value, grid=3, edited=True):
    with rig.fake._lock:
        rig.fake._value({K.BLOCK: grid, K.FLAG_1D: True, K.SUB: 0, K.PARAM: 0, K.VALUE: value})
        rig.fake.edited = edited


def test_undo_past_a_save_and_another_change(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.do('set_value', 1, 0, 0.75)
    rig.rest()
    assert rig.view.unsaved
    saved(rig)
    assert not rig.view.unsaved
    for what, unsaved in (('undo', True), ('redo', False), ('undo', True), ('undo', True), ('redo', True), ('redo', False), ('undo', True)):
        rig.do(what)
        rig.rest()
        assert rig.view.unsaved == unsaved
    rig.do('set_bypass', 1, False)
    rig.rest()
    assert rig.view.undo.at == rig.view.undo.saved_at and rig.view.unsaved


def test_a_change_undone_and_another_snapshot_are_not_unsaved(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.do('undo')
    rig.do('snapshot', 1)
    rig.rest()
    assert not rig.view.unsaved


def test_a_save_as_and_a_save_at_the_unit_leave_nothing_unsaved(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    loads = rig.view.undo.loads
    rig.session.ask(lambda: rig.session.save((0, 0, loads), Place(0, 5, 'Kept')))
    rig.rest()
    assert rig.view.place.number == 5 and not rig.view.unsaved
    rig.do('set_value', 1, 1, 0.25)
    rig.rest()
    assert rig.view.unsaved
    other = threading.Thread(target=lambda: rig.client.store_edit_buffer(0, 5, 'Kept'))
    other.start()
    other.join()
    turned(rig, 0.3)
    rig.rest()
    assert rig.view.unsaved                             # (turned after the store)
    rig.do('undo')
    rig.rest()
    assert not rig.view.unsaved


def test_a_turn_just_after_a_save_at_the_unit_that_is_told_after_it_was_read(rig):
    """Soon after a load, on a busy PC: the reading made a step of it, so undo leaves nothing unsaved."""
    hear, held = rig.client.on_notice, []
    rig.client.on_notice = lambda n: held.append(n) if isinstance(n, notices.ValueChanged) else hear(n)
    reads = len(rig.sent(Ed.READ_BUFFER))
    rig.client.store_edit_buffer(0, 0, 'First')
    turned(rig, 0.3)
    rig.until(lambda v: len(rig.sent(Ed.READ_BUFFER)) > reads and v.undo.at == 1 and held)
    rig.client.on_notice = hear
    for n in held:
        hear(n)
    rig.rest()
    assert rig.view.unsaved
    rig.do('undo')
    rig.rest()
    assert not rig.view.unsaved


@pytest.mark.parametrize('edited', [False, True], ids=['by the Floor', 'by the player'])
def test_a_change_at_the_unit_just_after_a_load(rig, edited):
    rig.fake.foot_preset(0, 0)
    rig.until(lambda v: v.undo.loads == 2)
    turned(rig, 0.3, edited=edited)
    rig.rest()
    assert rig.view.unsaved == edited
    rig.fake.foot_preset(0, 0)
    rig.until(lambda v: v.undo.loads == 3)
    rig.rest()
    assert not rig.view.unsaved


def test_the_cable_out_and_in_keeps_what_is_unsaved(rig):
    again(rig)
    assert not rig.view.unsaved
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    again(rig)
    assert rig.view.unsaved and rig.view.undo.can_undo and LOADED_ANEW not in rig.said
    rig.do('undo')
    rig.rest()
    assert not rig.view.unsaved


def test_a_change_at_the_unit_while_the_cable_was_out(rig):
    again(rig, lambda: turned(rig, 0.3))
    assert rig.view.unsaved


def test_a_floor_switched_off_has_lost_them_and_it_is_said(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    again(rig, lambda: rig.fake.foot_preset(0, 0))
    assert not rig.view.unsaved and not rig.view.undo.can_undo and rig.said.count(LOADED_ANEW) == 1
    again(rig, lambda: rig.fake.foot_preset(0, 0))
    assert rig.said.count(LOADED_ANEW) == 1


def test_a_chain_whose_end_the_lost_link_hides_is_unsaved(rig):
    def cut():
        rig.session.chain([edits.clear(rig.session.view.preset, 1)])
        rig.fake.lose_link(away=60)
    rig.session.ask(cut)
    rig.until(lambda v: not v.connected)
    rig.fake.come_back()
    rig.until(lambda v: v.connected)
    rig.rest()
    assert rig.view.unsaved


@pytest.mark.parametrize('how', ['undone', 'another snapshot'])
def test_the_loaded_preset_written_over_with_nothing_unsaved_is_loaded_again(rig, how):
    if how == 'undone':
        rig.do('set_value', 1, 1, 0.75)
        rig.rest()
        rig.do('undo')
    else:
        rig.do('snapshot', 1)
    rig.rest()
    loads = rig.view.undo.loads
    assert rig.view.changed and not rig.view.unsaved    # (the Floor's word, and the pages')
    rig.session.client.write_stored_preset(0, 0, 'New', rig.fake.presets[0, 1].blob)
    rig.session.written([(0, 0)])
    rig.until(lambda v: v.undo.loads == loads + 1)
    rig.rest()
    assert not rig.said and not rig.view.unsaved and rig.fake.buffer == rig.fake.presets[0, 0].blob == rig.fake.presets[0, 1].blob


def test_the_loaded_preset_written_over_by_another(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    rig.session.written([(0, 0)])
    rig.do('undo')
    rig.rest()
    assert rig.view.unsaved                             # (what was loaded is no longer what is stored)
