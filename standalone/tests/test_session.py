"""The session on FakeFloor, with presets in the Floor's own format."""
import threading
import time
from dataclasses import replace

import preset_samples as samples
import pytest
from fakefloor import PresetBlobs
from fakefloor.floor import _nested
from fakefloor.link import FAST, settling
from hxhost import echoes, edits, edits_assign, notices
from hxhost.client import FloorClient
from hxhost.preset import Preset, leaf
from hxhost.protocol import ENGINE_MODEL, Ed, K, Lib, N, Service, Sub
from hxhost.session import NO_ROOM, Pace, Session, _content
from made_up import floor

PACE = Pace(retry=0.02, settle=0.02, done=0.3, labels=0.06, late=0.06, show=0.0, turn=1.0)


def same(one, other):
    """Equal to the byte, but for the selection."""
    return one.replace((6,), leaf(None)).encode() == other.replace((6,), leaf(None)).encode()


class Rig:
    def __init__(self, fake, pace=PACE, timing=FAST):
        self.fake, self.said, self.views = fake, [], []
        fake.relabel_after = 0.02
        self.client = FloorClient(fake.transport(timing))
        self.session = Session(self.client, self.views.append, self.said.append, pace)
        self.session.start()
        self.until(lambda v: v.connected)
        self.fake.requests.clear()

    @property
    def view(self):
        return self.views[-1]

    def until(self, true, seconds=20.0):
        end = time.monotonic() + seconds
        while not (self.views and true(self.view)):
            assert time.monotonic() < end, f'waited in vain: {self.views[-1:]} {self.said}'
            time.sleep(0.002)

    def do(self, name, *args):
        self.session.ask(lambda: getattr(self.session, name)(*args))

    def rest(self):
        """Until everything asked and told is worked off, and what is known is what the Floor has."""
        for _ in range(3):
            done = threading.Event()
            self.session.ask(done.set)
            assert done.wait(20)
            time.sleep(0.03)
        self.until(lambda v: same(v.preset, Preset.decode(self.fake.buffer)))

    def sent(self, *commands):
        return [p for _, c, p in self.fake.requests if c in commands]

    def value(self, grid=1, param=0):
        return self.view.preset.block(grid).values[param]


@pytest.fixture
def rig():
    rig = Rig(floor())
    yield rig
    link = rig.fake.link
    rig.session.close()
    assert link.errors == [] and link.closed


def test_what_is_known_at_the_start(rig):
    view = rig.view
    assert (view.place.setlist, view.place.number, view.place.name) == (0, 0, 'First')
    assert view.setlists == ('ONE', 'TWO', 'THREE') and view.names[:2] == ('First', 'Second') and len(view.names) == 128
    assert view.irs[0].name == 'Room' and view.selected == 1 and view.ids.name_at(1) == 'block0'
    assert view.undo.at == 0 and view.undo.loads == 1 and not view.undo.can_undo and view.problem == ''


def test_nothing_waits_for_the_names_of_another_setlist():
    """For some seconds after a load no list may be read of the Floor: the preset is shown at once, and turns at the unit go on."""
    rig = Rig(floor(), replace(PACE, done=5.0), settling(4.0))    # (the load is read once, however late its end is told)
    try:
        rig.until(lambda v: v.names)
        rig.do('load', 1, 3)
        rig.until(lambda v: v.place.setlist == 1)
        began = time.monotonic()
        on = rig.view.preset.block(1).enabled
        rig.fake.foot_bypass(1, not on)
        rig.until(lambda v: v.preset.block(1).enabled is not on and v.undo.at == 1)
        rig.do('set_value', 1, 1, 0.75)
        rig.until(lambda v: v.preset.block(1).values[1] == 0.75)
        rig.do('look', 2)
        rig.until(lambda v: v.looking and v.looking.state == 'reading')
        assert rig.view.names is None and not rig.sent(Lib.PRESET_NAMES) and time.monotonic() - began < 4.0
        rig.until(lambda v: v.names and len(v.names) == 128 and v.looking.state == 'ok')
        assert rig.view.names[3] == rig.view.place.name and len(rig.sent(Lib.PRESET_NAMES)) == 2
    finally:
        rig.session.close()


def test_a_preset_picked_in_another_setlists_list_has_its_names_at_once():
    rig = Rig(floor(), timing=settling(1.0))
    try:
        rig.do('look', 1)
        rig.until(lambda v: v.names and v.looking and v.looking.state == 'ok')
        rig.fake.requests.clear()
        seen = len(rig.views)
        rig.do('load', 1, 3)
        rig.until(lambda v: v.place.setlist == 1)
        assert all(v.names and v.names[v.place.number] == v.place.name for v in rig.views[seen:] if v.place.setlist == 1)
        assert not rig.sent(Lib.PRESET_NAMES)
    finally:
        rig.session.close()


def test_a_value_undone_and_redone_by_small_commands(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    assert rig.value(1, 1) == 0.75 and rig.view.changed and rig.view.undo.at == 1 and rig.view.undo.can_undo
    rig.do('undo')
    rig.rest()
    assert rig.value(1, 1) == 0.5 and rig.view.undo.at == 0 and rig.view.undo.can_redo
    rig.do('redo')
    rig.rest()
    assert rig.value(1, 1) == 0.75 and rig.view.undo.at == 1
    assert [p[K.VALUE] for p in rig.sent(Ed.SET_VALUE)] == [0.75, 0.5, 0.75] and not rig.sent(Ed.WRITE_BUFFER, Ed.READ_BUFFER)


def test_a_drag_is_one_step_and_the_view_never_goes_back(rig):
    seen = len(rig.views)
    for n in range(60):
        value, phase = 0.3 + n / 100, 'begin' if n == 0 else 'end' if n == 59 else 'move'
        rig.session.ask(lambda v=value, p=phase: rig.session.set_value(1, 1, v, p), 'drag' if phase == 'move' else None)
        time.sleep(0.001)
    rig.rest()
    shown = [v.preset.block(1).values[1] for v in rig.views[seen:]]
    assert shown == sorted(shown) and shown[-1] == pytest.approx(0.89) and rig.view.undo.at == 1
    rig.do('undo')
    rig.rest()
    assert rig.value(1, 1) == 0.5 and not rig.view.undo.can_undo


def test_a_slow_floor_gets_the_newest_value_only(rig):
    started, go, real, sent = threading.Event(), threading.Event(), rig.client.set_value, []

    def slow(block, param, value):
        sent.append(value)
        started.set()
        assert go.wait(3)
        return real(block, param, value)

    rig.client.set_value = slow
    rig.do('set_value', 1, 1, 0.25, 'begin')
    assert started.wait(3)
    for n in range(120):
        rig.session.ask(lambda v=n / 128: rig.session.set_value(1, 1, v, 'move'), 'drag')
    rig.do('set_value', 1, 1, 0.875, 'end')
    go.set()
    rig.rest()
    assert sent == [0.25, 119 / 128, 0.875] and rig.value(1, 1) == 0.875 and rig.view.undo.at == 1


def test_a_cabs_value_writes_the_buffer_once_at_the_end_of_a_drag(rig):
    for value, phase in ((0.1, 'begin'), (0.2, 'move'), (0.3, 'end')):
        rig.do('set_value', 5, 1, value, phase, 1)
    rig.rest()
    assert len(rig.sent(Ed.WRITE_BUFFER)) == 1 and rig.view.undo.at == 1 and rig.view.undo.loads == 1
    rig.do('undo')
    rig.rest()
    assert len(rig.sent(Ed.WRITE_BUFFER)) == 2 and rig.view.undo.at == 0 and rig.view.undo.can_redo
    assert rig.view.preset.block(5).cab_values[1] == 0.5


def test_bypass_and_select(rig):
    rig.do('set_bypass', 1, False)
    rig.do('select', 3)
    rig.rest()
    assert not rig.view.preset.block(1).enabled and rig.view.selected == 3 and rig.view.undo.at == 1
    rig.do('undo')
    rig.rest()
    assert rig.view.preset.block(1).enabled and rig.view.selected == 3


def test_a_pick_shows_before_the_floor_has_answered(rig):
    answer = rig.fake._editor[Ed.SELECT_BLOCK]
    seen = []

    def slow(params):
        time.sleep(0.2)
        seen.append(rig.view.selected)
        return answer(params)
    rig.fake.serve(6, Ed.SELECT_BLOCK, slow)
    rig.do('select', 3)
    rig.rest()
    assert seen == [3] and rig.view.selected == 3


def test_a_pick_the_floor_refuses_is_taken_back(rig):
    was = rig.view.selected
    rig.fake.refuse(Ed.SELECT_BLOCK)
    rig.do('select', 3)
    rig.rest()
    assert rig.view.selected == was != 3


@pytest.mark.parametrize('kind', ['ASSIGNED', 'MOVE'])
def test_what_the_floor_changes_after_a_change_is_part_of_it(kind):
    """A cleared block's assignments follow late, with notices that come before the second look: one undo brings all back."""
    rig = Rig(floor(), replace(PACE, late=0.4))
    before = rig.view.preset
    rig.session.ask(lambda: rig.session.chain([edits.clear(rig.session.view.preset, 1)]))
    rig.until(lambda v: v.undo.at == 1)
    with rig.fake._lock:                                                # (stands for the Floor's own work on it)
        rig.fake.buffer = edits.set_bypass(Preset.decode(rig.fake.buffer), 5, False).do(Preset.decode(rig.fake.buffer)).encode()
        if kind == 'MOVE':                                              # (an insert: the last of its moves is told late)
            rig.fake._tell_block(Sub.MOVED, {K.MOVE_FROM: 6, K.MOVE_TO: 7})
        else:
            rig.fake._tell(N.ASSIGNED, {K.BLOCK: 5, K.SOURCE: 1, 0x4F: True})
    rig.until(lambda v: not v.preset.block(5).enabled)
    time.sleep(0.5)
    assert rig.view.undo.at == 1
    rig.do('undo')
    rig.rest()
    assert _content(rig.view.preset) == _content(before) and rig.view.undo.at == 0
    rig.session.close()


@pytest.mark.parametrize('ours', [True, False], ids=['ours is taken', 'ours is not'])
def test_what_the_floor_sets_in_a_new_block_before_ours_is_no_step(ours):
    """A NAM Full just put in first gets a number of the Floor's own choice. It can be told after the reading, just before ours:
    one undo takes the block away. A Floor that keeps its own is read again."""
    rig = Rig(floor())
    try:
        before, late, tell = rig.view.preset, [], rig.fake._tell
        element = before.value(edits._element(1))
        rig.do('chain', [edits.clear(before, 1)])
        rig.rest()
        empty, count = rig.view.preset, rig.view.undo.at
        add = edits.change_model(empty, 1, element)
        value = edits.set_value(add.do(empty), 1, 0, 0.125)
        assert add.do_command.name == 'add_block' and value.do_command.name == 'set_value'
        rig.fake._tell = lambda kind, *more: late.append((kind, *more)) if kind == N.VALUE else tell(kind, *more)
        rig.do('chain', [add, value])
        rig.rest()
        rig.fake._tell = tell
        assert len(late) == 1 and rig.value(1, 0) == 0.125
        if not ours:
            rig.fake.buffer = rig.fake.blobs.set_value(rig.fake.buffer, 1, 0, 0, 0.75)
        tell(N.VALUE, _nested(0, 6, 20, {K.BLOCK: 1, K.FLAG_1D: True, K.SUB: 0, K.PARAM: 0, K.VALUE: 0.75}))
        if ours:
            tell(*late[0])
        rig.until(lambda v: v.preset.block(1).values[0] == (0.125 if ours else 0.75))
        rig.rest()
        assert rig.view.undo.at == count + 1
        rig.fake.foot_value(1, 0, 0.5)                                  # (the player's, afterwards, is a step)
        rig.until(lambda v: v.undo.at == count + 2)
        rig.do('undo')
        rig.do('undo')
        rig.rest()
        assert _content(rig.view.preset) == _content(empty) and rig.view.undo.at == count
    finally:
        rig.session.close()


def test_a_step_is_counted_from_its_first_view(rig):
    """The pages take another number for the end of an undo: it must not change when the Floor's result is read."""
    count = len(rig.views)
    rig.session.ask(lambda: (rig.session.chain([edits.clear(rig.session.view.preset, 1)]), rig.session.show_again()))
    rig.rest()
    assert {v.undo.at for v in rig.views[count:] if v.preset.block(1) is None or not v.preset.block(1).model} == {1}


def test_a_late_notice_of_our_own_write_is_not_the_end_of_a_load(rig):
    """The Floor tells the end of a load only sometimes; a written buffer's notice may come after the load was asked for."""
    rig.do('chain', [edits.clear(rig.view.preset, 1)])
    rig.until(lambda v: v.undo.at == 1 and not v.undo.can_redo)
    rig.fake.loaded_after = 0.4                                         # (longer than it is waited for)

    def slowly(p):
        later = threading.Timer(0.2, rig.fake._take_stored, (p[K.SETLIST], p[K.PRESET]))
        later.daemon = True
        later.start()
    rig.fake.serve(6, Ed.LOAD_PRESET, slowly)
    rig.do('undo')
    rig.do('load', 0, 1)
    time.sleep(1.0)
    assert rig.view.place.number == 1 and not rig.view.changed and rig.view.undo.at == 0


def test_a_preset_that_was_edited_before_the_start_is_known_as_unsaved():
    fake = floor()
    fake.edited = True
    rig = Rig(fake)
    assert rig.view.left_unsaved and rig.view.undo.at == 0
    rig.do('chain', [edits.clear(rig.view.preset, 1)])
    rig.do('undo')
    rig.rest()
    assert rig.view.left_unsaved                        # (undone to where we began, which is not what is stored)
    rig.do('load', 0, 1)
    rig.until(lambda v: v.place.number == 1)
    rig.rest()
    assert not rig.view.left_unsaved
    rig.session.close()


def test_one_that_was_not_edited_stays_saved_after_an_undo(rig):
    rig.do('chain', [edits.clear(rig.view.preset, 1)])
    rig.do('undo')
    rig.rest()
    assert rig.view.changed and not rig.view.left_unsaved and rig.view.undo.at == 0


def test_snapshots_are_steps_and_edits_keep_theirs(rig):
    rig.do('set_bypass', 1, False)
    rig.do('snapshot', 1)
    rig.rest()
    assert rig.view.preset.current_snapshot == 1 and rig.view.preset.block(1).enabled and rig.view.undo.at == 2
    rig.do('undo')
    rig.do('undo')
    rig.rest()
    assert rig.view.preset.current_snapshot == 0 and rig.view.preset.block(1).enabled and rig.view.undo.at == 0
    rig.do('redo')
    rig.do('redo')
    rig.rest()
    assert rig.view.preset.current_snapshot == 1 and rig.view.undo.at == 2


def test_a_load_empties_the_history_and_keeps_the_position(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.do('load', 0, 1)
    rig.rest()
    undo = rig.view.undo
    assert rig.view.place.name == 'Second' and not rig.view.changed and rig.view.preset.block(1).model == 13
    assert (undo.at, undo.loads, undo.can_undo, undo.can_redo) == (1, 2, False, False)
    rig.do('undo')
    rig.do('set_value', 1, 0, 0.25)
    rig.rest()
    assert rig.view.undo.at == 2 and rig.view.undo.can_undo
    rig.do('undo')
    rig.rest()
    assert rig.value() == 0.5 and rig.view.undo.at == 1


def test_a_request_after_a_load_waits_for_the_new_preset(rig):
    rig.do('load', 1, 3)
    places = []
    rig.session.ask(lambda: places.append(rig.session.view.place))
    rig.rest()
    assert places[0].name == 'Elsewhere' and rig.view.names[3] == 'Elsewhere'
    assert len(rig.sent(Ed.READ_BUFFER)) == 1


def test_a_load_ends_when_the_floor_says_so():
    rig = Rig(floor(), replace(PACE, done=30.0))
    try:
        rig.do('load', 0, 1)
        rig.until(lambda v: v.place.name == 'Second')
    finally:
        rig.session.close()


def test_a_preset_loaded_at_the_unit_is_read_once_when_it_is_there():
    rig = Rig(floor(), replace(PACE, done=30.0))
    rig.fake.load_takes = 1.0
    rig.fake.foot_preset(0, 1)
    time.sleep(0.15)
    assert not rig.sent(Ed.READ_BUFFER) and rig.view.place.number == 0
    rig.until(lambda v: v.place.name == 'Second')
    rig.rest()
    rig.session.close()
    assert len(rig.sent(Ed.READ_BUFFER)) == 1


def test_a_load_that_was_under_way_at_the_connection_is_read_at_its_end():
    fake = floor()
    second, blank = fake.presets[0, 1].blob, fake.blank
    ended = threading.Event()
    fake._editor[Ed.READ_BUFFER] = lambda p: second if ended.is_set() else blank
    fake._take_stored(0, 1)
    rig = Rig(fake)
    try:
        time.sleep(0.05)
        ended.set()
        fake.tell({K.NOTICE: N.PRESET_LOADED, K.DATA: {K.ORIGIN: 1, K.GROUP: 1, K.SUBKIND: 6, K.DATA: {K.SETLIST: 0, K.PRESET: 1}}})
        rig.rest()
        assert not rig.view.undo.can_undo and not rig.view.changed
    finally:
        rig.session.close()


@pytest.mark.parametrize('body', [b'', b'\x82\x69\x1e'], ids=['empty', 'cut short'])
def test_a_notice_that_cannot_be_read_has_the_preset_read_again(rig, caplog, body):
    """What it told is not known, so what is shown may be old."""
    changed = edits.set_value(rig.view.preset, 1, 1, 0.75).do(rig.view.preset)
    rig.fake.buffer = changed.encode()
    for _ in range(10):
        rig.fake._tell_raw(body)
    rig.until(lambda v: v.preset == changed)
    rig.rest()
    assert len(rig.sent(Ed.READ_BUFFER)) == 1
    assert f'{len(body)} bytes: {body.hex(" ")}' in caplog.text


def test_the_same_preset_loaded_again_at_the_unit_is_a_load(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    rig.fake.foot_preset(0, 0)
    rig.until(lambda v: v.undo.loads == 2)
    rig.rest()
    assert not rig.view.undo.can_undo and not rig.view.changed


@pytest.mark.parametrize('edited', [False, True], ids=['by the Floor', 'by the player'])
def test_a_value_told_just_after_a_load_is_a_step_only_where_the_floor_calls_the_preset_changed(rig, edited):
    rig.fake.foot_preset(0, 0)
    rig.until(lambda v: v.undo.loads == 2)
    before, moves = rig.value(3), rig.session.moves
    for value in (0.3, 0.4) if edited else (0.3, before):           # (its own goes there and back)
        with rig.fake._lock:
            rig.fake._value({K.BLOCK: 3, K.FLAG_1D: True, K.SUB: 0, K.PARAM: 0, K.VALUE: value})
            rig.fake.edited = edited
    rig.rest()
    assert (rig.view.undo.can_undo, rig.view.changed, rig.session.moves > moves) == (edited, edited, edited)
    assert rig.value(3) == pytest.approx(0.4 if edited else before)


def test_a_drag_does_not_go_on_in_another_preset(rig):
    rig.do('set_value', 1, 1, 0.75, 'begin')
    rig.do('load', 0, 1)
    rig.do('set_value', 1, 1, 0.9, 'move')
    rig.do('set_value', 1, 1, 0.9, 'end')
    rig.rest()
    assert rig.value(1, 1) == 0.5 and not rig.view.changed


def test_another_setlist_is_looked_at(rig):
    rig.do('look', 1)
    rig.rest()
    looks = [v.looking.state for v in rig.views if v.looking]
    assert looks[0] == 'reading' and looks[-1] == 'ok' and rig.view.looking.names[3] == 'Elsewhere'
    assert rig.view.place.setlist == 0 and not rig.sent(Ed.LOAD_PRESET)
    rig.fake.refuse(Lib.PRESET_NAMES)
    rig.do('look', 2)
    rig.rest()
    assert rig.view.looking.state == 'failed'


def test_the_floors_own_labels_are_no_change(rig):
    rig.session.ask(lambda: rig.session.edit(edits.clear(rig.session.view.preset, 3)))
    rig.do('set_value', 5, 1, 0.25, 'single', 1)
    rig.until(lambda v: v.preset.switches()[0].label == 'Gear 10')
    rig.rest()
    assert rig.view.undo.at == 2 and rig.view.undo.can_undo
    rig.do('undo')
    rig.do('undo')
    rig.rest()
    assert rig.view.preset.block(3).model == 20 and rig.view.undo.at == 0 and not rig.said
    assert [s.label for s in rig.view.preset.switches()][:2] == ['Gear 10', 'Gear 20']
    rig.do('redo')
    rig.rest()
    assert rig.view.preset.block(3) is None and rig.view.undo.at == 1


# -- at the unit
def test_a_knob_turned_at_the_unit_is_one_step(rig):
    for n in range(10):
        rig.fake.foot_value(3, 0, 0.6 + n / 100)
    rig.until(lambda v: v.preset.block(3).values[0] == pytest.approx(0.69))
    rig.rest()
    assert rig.view.undo.at == 1 and rig.view.changed and not rig.sent(Ed.READ_BUFFER)
    rig.do('undo')
    rig.rest()
    assert rig.value(3, 0) == 0.5


def test_a_pedal_is_no_step(rig):
    rig.fake.foot_value(1, 0, 0.8)                                  # its controller is an expression pedal
    rig.until(lambda v: v.preset.block(1).values[0] == pytest.approx(0.8))
    assert rig.view.undo.at == 0


def test_bypass_snapshot_and_preset_by_foot(rig):
    rig.fake.foot_bypass(3, True)
    rig.until(lambda v: v.preset.block(3).enabled and v.undo.at == 1)
    rig.fake.foot_snapshot(1)
    rig.until(lambda v: v.preset.current_snapshot == 1 and v.undo.at == 2)
    rig.rest()
    rig.do('undo')
    rig.rest()
    assert rig.view.preset.current_snapshot == 0 and rig.view.undo.at == 1
    rig.fake.foot_preset(0, 1)
    rig.until(lambda v: v.place.name == 'Second')
    rig.rest()
    assert rig.view.undo.loads == 2 and not rig.view.undo.can_undo and rig.view.undo.at == 1


def undone_and_redone(rig, start):
    """Undo to the bottom gives the preset as loaded, without a mark; redo to the top the end."""
    end, steps = rig.view.preset, rig.view.undo.at
    for ask in ('undo', 'redo'):
        for _ in range(steps):
            rig.do(ask)
            rig.rest()
        assert same(rig.view.preset, start if ask == 'undo' else end)
        assert rig.view.unsaved == (ask == 'redo')


def at_once(rig, *jobs):
    """All of them before the session hears any notice."""
    rig.session.ask(lambda: [job() for job in jobs])
    rig.rest()


def test_a_drag_during_which_the_foot_changes_the_snapshot(rig):
    start, s = rig.view.preset, rig.session
    turn = lambda value, phase: lambda: s.set_value(3, 0, value, phase)
    at_once(rig, turn(0.625, 'begin'), turn(0.75, 'move'), lambda: rig.fake.foot_snapshot(1), turn(0.125, 'move'))
    rig.do('set_value', 3, 0, 0.875, 'end')
    rig.rest()
    below, snapshot, above = s.steps
    assert below.do_command.args['value'] == 0.75 and snapshot.after == 1 and above.do_command.args['value'] == 0.875
    assert rig.value(3, 0) == 0.875 and rig.view.unsaved
    undone_and_redone(rig, start)


@pytest.mark.parametrize('order', ['snapshot first', 'value first'])
@pytest.mark.parametrize('by', ['foot', 'here', 'undo', 'redo'])
def test_a_value_at_the_unit_in_the_moment_of_a_snapshot(rig, by, order):
    start, s, to = rig.view.preset, rig.session, 0 if by == 'undo' else 1
    if by in ('undo', 'redo'):
        rig.do('snapshot', 1)
        rig.rest()
    if by == 'redo':
        rig.do('undo')
        rig.rest()
    change = {'foot': lambda: rig.fake.foot_snapshot(1), 'here': lambda: s.snapshot(1), 'undo': s.undo, 'redo': s.redo}[by]
    turn = lambda: rig.fake.foot_value(3, 0, 0.875)
    at_once(rig, *((change, turn) if order == 'snapshot first' else (turn, change)))
    assert rig.view.preset.current_snapshot == to and rig.view.unsaved
    undone_and_redone(rig, start)


@pytest.mark.parametrize('by', ['foot', 'here'])
@pytest.mark.parametrize('after', [0.0, 0.03, 0.07, 0.11, 0.15, 0.25])
def test_a_knob_and_a_switch_at_the_unit_while_the_snapshot_takes_its_time(rig, by, after):
    start, fake = rig.view.preset, rig.fake
    fake.snapshot_takes = 0.08                                      # (as long as on the real Floor, as is the reading)
    for command, answer in ((Ed.CURRENT, fake._current), (Ed.READ_BUFFER, lambda p: fake.buffer)):
        fake.serve(Service.EDITOR, command, lambda p, c=command, a=answer: (fake.answer_late(c, 0.045), a(p))[1])
    fake.foot_snapshot(1) if by == 'foot' else rig.do('snapshot', 1)
    rig.until(lambda v: Preset.decode(fake.buffer).current_snapshot == 1)
    time.sleep(after)
    on = Preset.decode(fake.buffer).block(3).enabled
    fake.foot_value(3, 0, 0.75)
    fake.foot_value(3, 0, 0.875)
    fake.foot_bypass(3, not on)
    rig.until(lambda v: v.preset.block(3).values[0] == 0.875 and v.undo.at == 3)
    rig.rest()
    time.sleep(0.2)
    rig.rest()
    assert rig.view.unsaved and rig.view.undo.at == 3
    undone_and_redone(rig, start)


@pytest.mark.parametrize('back', ['foot', 'here'])
def test_a_snapshot_chosen_here_that_is_told_long_after_it_was_read_is_one_step(rig, back):
    """A busy PC: the wait for its notices runs out and the preset is read before they are worked off."""
    start, hear, held = rig.view.preset, rig.client.on_notice, []

    def late(ask, *args):
        reads, rig.client.on_notice = len(rig.sent(Ed.READ_BUFFER)), held.append
        rig.do(ask, *args)
        rig.until(lambda v: len(rig.sent(Ed.READ_BUFFER)) > reads and len(held) >= 2)
        rig.rest()
        rig.client.on_notice = hear
        for n in held:
            hear(n)
        held.clear()
        rig.rest()
    late('snapshot', 1)
    assert rig.view.preset.current_snapshot == 1 and rig.view.undo.at == 1
    late('undo')
    assert same(rig.view.preset, start) and rig.view.undo.at == 0 and rig.view.undo.can_redo
    late('redo')
    assert rig.view.undo.at == 1 and not rig.view.undo.can_redo
    rig.fake.foot_snapshot(0) if back == 'foot' else rig.do('snapshot', 0)      # (the next one is a step again)
    rig.until(lambda v: v.preset.current_snapshot == 0 and v.undo.at == 2)
    rig.rest()
    assert rig.view.undo.at == 2


def test_a_snapshot_refused_here_and_then_chosen_at_the_unit_is_a_step(rig):
    rig.fake.refuse(Ed.SELECT_SNAPSHOT)
    rig.do('snapshot', 1)
    rig.until(lambda v: rig.said)
    rig.rest()
    at = rig.view.undo.at
    rig.fake.foot_snapshot(1)
    rig.until(lambda v: v.preset.current_snapshot == 1)
    rig.rest()
    assert rig.view.undo.at == at + 1


def held_up(rig):
    """The session's worker does nothing until this is set."""
    begun, go = threading.Event(), threading.Event()
    rig.session.ask(lambda: (begun.set(), go.wait(10)))
    assert begun.wait(5)
    return go


@pytest.fixture
def turning():
    rig = Rig(floor(), replace(PACE, turn=0.5))
    yield rig
    rig.session.close()


def test_a_knob_at_the_unit_is_one_step_however_late_it_is_worked_off(turning):
    turning.session.hooks.notice.append(lambda n: time.sleep(0.7) if isinstance(n, notices.ValueChanged) else None)
    turning.session.ask(lambda: [turning.fake.foot_value(3, 0, value) for value in (0.75, 0.875)])
    turning.until(lambda v: v.preset.block(3).values[0] == 0.875)
    assert turning.view.undo.at == 1


def test_two_turns_at_the_unit_are_two_steps_though_they_are_worked_off_at_once(turning):
    heard, hear = [], turning.client.on_notice
    turning.client.on_notice = lambda n: (hear(n), heard.append(n))
    go = held_up(turning)
    turning.fake.foot_value(3, 0, 0.75)
    turning.until(lambda v: heard)
    time.sleep(0.6)
    turning.fake.foot_value(3, 0, 0.875)
    turning.until(lambda v: len(heard) == 2)
    go.set()
    turning.until(lambda v: v.preset.block(3).values[0] == 0.875)
    assert turning.view.undo.at == 2


def test_an_echo_worked_off_late_is_still_ours(rig):
    hear, held = rig.client.on_notice, []
    rig.client.on_notice = held.append
    rig.do('set_value', 3, 0, 0.75)
    rig.do('undo')
    rig.until(lambda v: len(held) == 2)
    rig.client.on_notice = hear
    go = held_up(rig)
    for n in held:
        hear(n)
    time.sleep(echoes.KEEP + 0.1)
    go.set()
    rig.rest()
    assert rig.value(3, 0) == 0.5 and rig.view.undo.at == 0 and rig.view.undo.can_redo


def test_a_value_at_the_unit_that_the_reading_has_before_it_is_told(rig):
    start, heard = rig.view.preset, []
    hear, rig.client.on_notice = rig.client.on_notice, heard.append
    def meanwhile():
        rig.fake.foot_snapshot(1)
        time.sleep(0.05)
        for n in heard:
            hear(n)
        heard.clear()
        rig.fake.foot_value(3, 0, 0.875)                            # (told only after the reading)
    rig.session.ask(meanwhile)
    rig.until(lambda v: v.preset.current_snapshot == 1 and v.preset.block(3).values[0] == 0.875)
    rig.client.on_notice = hear
    for n in list(heard):
        hear(n)
    rig.rest()
    assert rig.view.unsaved and rig.view.undo.at == 2
    undone_and_redone(rig, start)


def test_a_value_at_the_unit_in_the_moment_of_a_load_is_unsaved(rig):
    at_once(rig, lambda: rig.fake.foot_preset(0, 1), lambda: rig.fake.foot_value(3, 0, 0.875))
    assert rig.view.place.name == 'Second' and rig.view.unsaved
    at_once(rig, lambda: rig.fake.foot_preset(0, 0))
    assert not rig.view.unsaved
    at_once(rig, lambda: rig.fake.foot_preset(0, 1), lambda: rig.session.set_value(3, 0, 0.875))     # (meant for the one before)
    assert rig.view.place.name == 'Second' and rig.view.unsaved


@pytest.mark.parametrize('what', ['value', 'clear'])
def test_a_change_here_just_after_a_store_at_the_unit_is_unsaved(rig, what):
    from fakefloor.floor import StoredPreset, _nested
    def store():
        with rig.fake._lock:
            rig.fake.presets[0, 0], rig.fake.edited = StoredPreset('First', rig.fake.buffer), False
            rig.fake._tell(N.PRESET_STORED, _nested(1, 1, 3, {K.SETLIST: 0, K.PRESET: 0, 0x74: 0}))
    s = rig.session
    change = (lambda: s.set_value(3, 0, 0.875)) if what == 'value' else lambda: s.edit(edits.clear(s.view.preset, 3))
    at_once(rig, store, change)
    assert rig.view.unsaved
    at_once(rig, store)
    assert not rig.view.unsaved


@pytest.mark.parametrize('what', ['value', 'snapshot'])
def test_a_change_at_the_unit_while_the_buffer_is_read_after_a_store(rig, what):
    from fakefloor.floor import StoredPreset, _nested
    start, fake = rig.view.preset, rig.fake
    def buffer(_):                                                  # (after the session has asked whether the preset is edited)
        fake.serve(Service.EDITOR, Ed.READ_BUFFER, lambda p: fake.buffer)
        fake.answer_late(Ed.READ_BUFFER, 0.08)
        fake.foot_value(3, 0, 0.875) if what == 'value' else fake.foot_snapshot(1)
        return fake.buffer
    fake.serve(Service.EDITOR, Ed.READ_BUFFER, buffer)
    with fake._lock:
        fake.presets[0, 0], fake.edited = StoredPreset('First', fake.buffer), False
        fake._tell(N.PRESET_STORED, _nested(1, 1, 3, {K.SETLIST: 0, K.PRESET: 0, 0x74: 0}))
    rig.until(lambda v: v.undo.at == 1)
    rig.rest()
    assert rig.view.undo.at == 1 and rig.view.unsaved == (what == 'value')
    rig.do('undo')
    rig.rest()
    assert same(rig.view.preset, start) and not rig.view.unsaved


def test_two_snapshots_by_foot_that_the_reading_has_before_they_are_told(rig):
    start, fake = rig.view.preset, rig.fake
    def buffer(_):
        fake.serve(Service.EDITOR, Ed.READ_BUFFER, lambda p: fake.buffer)
        fake.answer_late(Ed.READ_BUFFER, 0.08)
        fake.foot_snapshot(1)
        fake.foot_snapshot(2)
        return fake.buffer
    fake.serve(Service.EDITOR, Ed.READ_BUFFER, buffer)
    rig.session.ask(lambda: rig.session._read_in(0, 'own'))
    rig.until(lambda v: v.undo.at == 2)
    rig.rest()
    assert [(step.before, step.after) for step in rig.session.steps] == [(0, 1), (1, 2)]
    for _ in range(2):
        rig.do('undo')
        rig.rest()
    assert same(rig.view.preset, start)


def test_a_store_and_a_value_at_the_unit_that_the_reading_after_a_snapshot_has(rig):
    from fakefloor.floor import StoredPreset, _nested
    start, fake = rig.view.preset, rig.fake
    def buffer(_):
        fake.serve(Service.EDITOR, Ed.READ_BUFFER, lambda p: fake.buffer)
        fake.answer_late(Ed.READ_BUFFER, 0.08)
        fake.presets[0, 0], fake.edited = StoredPreset('First', fake.buffer), False
        fake._tell(N.PRESET_STORED, _nested(1, 1, 3, {K.SETLIST: 0, K.PRESET: 0, 0x74: 0}))
        fake.foot_value(3, 0, 0.875)
        return fake.buffer
    fake.serve(Service.EDITOR, Ed.READ_BUFFER, buffer)
    fake.foot_snapshot(1)
    rig.until(lambda v: v.undo.at == 2)
    rig.rest()
    assert rig.view.unsaved
    undone_and_redone(rig, start)


def test_a_larger_change_at_the_unit_just_before_a_snapshot_is_a_step(rig):
    start, fake = rig.view.preset, rig.fake
    def clear():
        fake.buffer, fake.edited = PresetBlobs().clear(fake.buffer, 3), True
        fake._tell_block(Sub.CLEARED, {K.BLOCK: 3})
    at_once(rig, clear, lambda: fake.foot_snapshot(1))
    assert rig.view.preset.block(3) is None and rig.view.undo.at == 2 and rig.view.unsaved
    for _ in range(2):
        rig.do('undo')
        rig.rest()
    assert _content(rig.view.preset) == _content(start) and not rig.view.unsaved


def test_a_larger_change_at_the_unit_is_read_once_and_can_be_undone(rig):
    before = rig.view.preset
    rig.fake.buffer = PresetBlobs().clear(rig.fake.buffer, 3)
    rig.fake.edited = True
    for _ in range(5):
        rig.fake._tell_block(14, {K.BLOCK: 3})
    rig.until(lambda v: v.preset.block(3) is None)
    rig.rest()
    assert len(rig.sent(Ed.READ_BUFFER)) == 1 and rig.view.undo.at == 1
    rig.do('undo')
    rig.rest()
    assert _content(rig.view.preset) == _content(before)


def test_a_save_at_the_unit_is_seen(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    other = threading.Thread(target=lambda: rig.client.store_edit_buffer(0, 5, 'Kept'))
    other.start()
    other.join()
    rig.until(lambda v: v.undo.saves == 1)
    rig.rest()
    undo = rig.view.undo
    assert (undo.saved_key, undo.saved_at, undo.can_undo, undo.loads) == ('0:5', 1, True, 1)
    assert rig.view.place.name == 'Kept' and rig.view.names[5] == 'Kept' and not rig.view.changed


# -- trouble
def test_a_refusal_changes_nothing(rig):
    rig.fake.refuse(Ed.SET_VALUE)
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    assert rig.value(1, 1) == 0.5 and rig.view.undo.at == 0 and len(rig.said) == 1
    rig.fake.refuse(Ed.LOAD_PRESET)
    rig.do('set_value', 1, 1, 0.75)
    rig.do('load', 0, 1)
    rig.rest()
    assert rig.view.place.number == 0 and rig.view.undo.can_undo and rig.view.undo.loads == 1


def test_the_floors_no_room_is_said_as_that(rig):
    rig.fake.refuse(Ed.SET_VALUE, -306)
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    assert rig.said == [NO_ROOM]


def test_what_was_done_without_an_answer_is_read(rig):
    rig.fake.never_answer(Ed.SET_VALUE)
    rig.do('set_value', 1, 1, 0.75)
    rig.until(lambda v: v.preset.block(1).values[1] == 0.75)
    rig.rest()
    assert len(rig.said) == 1


def test_the_link_comes_back_with_its_history(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    rig.fake.lose_link(away=60)
    rig.until(lambda v: not v.connected and v.problem)
    rig.do('set_value', 1, 1, 0.9)
    assert len(rig.said) == 1
    rig.fake.come_back()
    rig.until(lambda v: v.connected)
    rig.do('undo')
    rig.rest()
    assert rig.value(1, 1) == 0.5 and rig.view.undo.loads == 1


def test_another_preset_after_a_restart(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    rig.fake.lose_link(away=0.05)
    rig.fake._take_stored(0, 1)
    rig.until(lambda v: v.connected and v.place.number == 1)
    assert not rig.view.undo.can_undo and rig.view.undo.loads == 2


def test_what_the_player_must_do_first_is_said_as_the_link_says_it():
    from hxhost.floorusb import ForThePlayer
    from hxhost.session import _problem
    assert _problem(ForThePlayer('Open Help > Access to the Floor.')) == 'Open Help > Access to the Floor.'


def test_no_floor_is_said_and_ends_quickly():
    fake, views, said = floor(), [], []
    fake._away_until = time.monotonic() + 100
    session = Session(FloorClient(fake.transport()), views.append, said.append, PACE)
    session.start()
    time.sleep(0.05)
    assert not views[-1].connected and 'No Helix Floor' in views[-1].problem and len(views) == 1
    started = time.monotonic()
    session.close()
    assert time.monotonic() - started < 0.5


def test_a_storm_of_hands_and_feet_ends_equal(rig):
    for n in range(40):
        rig.do('set_value', 1, 1, (n % 9 + 1) / 16)
        rig.fake.foot_value(3, 0, (n % 7 + 1) / 16)
        if n % 5 == 0:
            rig.fake.foot_bypass(3, n % 2 == 0)
        if n % 11 == 0:
            rig.do('snapshot', n % 2)
    rig.rest()


def moving_late(fake, seconds):
    """The Floor moves a block at once and its switches' and controllers' places a little later, without a notice."""
    move = fake._editor[Ed.MOVE_BLOCK]

    def moved(p):
        before = Preset.decode(fake.buffer)
        move(p)
        whole = fake.buffer
        fake.buffer = Preset.decode(whole).replace((3, 8), before.node((3, 8))).replace((4,), before.node((4,))).encode()
        fake.change_unseen(seconds, lambda buffer: whole)
    fake.serve(6, Ed.MOVE_BLOCK, moved)


def test_a_moved_blocks_assignments_that_come_late_are_read_and_undone(rig):
    moving_late(rig.fake, 0.04)
    start = rig.view.preset
    rig.do('edit', edits.move(start, 1, 2))
    rig.until(lambda v: v.preset.block(2) and {s.grid for s in v.preset.switches()} == {2, 3, 33}
              and {c.grid for c in v.preset.controllers()} == {2, 3, 22})
    rig.rest()
    rig.do('undo')
    rig.until(lambda v: v.preset.block(1) and v.preset.switches() == start.switches() and v.preset.controllers() == start.controllers())
    rig.rest()
    assert not rig.view.undo.can_undo and rig.said == []


def test_a_snapshot_never_used_keeps_what_is_turned(rig):
    start = rig.view.preset
    rig.do('set_value', 3, 0, 0.875)
    rig.rest()
    at_once(rig, lambda: rig.fake.foot_snapshot(5), lambda: rig.fake.foot_bypass(3, True))
    assert rig.value(3, 0) == 0.875 and rig.view.preset.block(3).enabled and rig.view.undo.at == 3
    for _ in range(3):
        rig.do('undo')
        rig.rest()
    now = rig.view.preset
    assert now.blocks() == start.blocks() and now.snapshots()[0] == start.snapshots()[0] and not rig.view.unsaved
    for _ in range(3):
        rig.do('redo')
        rig.rest()
    assert rig.value(3, 0) == 0.875 and rig.view.preset.block(3).enabled


@pytest.mark.parametrize('told', ['in it', 'after it', 'only read'])
def test_what_the_floor_does_to_an_engine_at_a_snapshot_is_no_step(told):
    fake = floor()
    parts = samples.sections()
    parts[0][22][4] = samples.block(ENGINE_MODEL, 3, 0.5, 1)
    fake.presets[0, 0].blob = fake.buffer = samples.blob(parts)
    rig = Rig(fake)
    grid, = fake.blobs.engines(fake.buffer)
    if told == 'in it':
        fake.snapshot_takes = 0.08
    elif told == 'only read':
        value, fake._value = fake._value, lambda p: fake._change(fake.blobs.set_value(fake.buffer, p[K.BLOCK], 0, p[K.PARAM], p[K.VALUE]))
    try:
        for ask, number in (('foot', 1), ('here', 0), ('undo', 1)):
            {'foot': lambda: fake.foot_snapshot(1), 'here': lambda: rig.do('snapshot', 0), 'undo': lambda: rig.do('undo')}[ask]()
            rig.until(lambda v: v.preset.current_snapshot == number)
            rig.rest()
            time.sleep(0.1)
            rig.rest()
            assert fake.blobs.engines(fake.buffer)[grid] == 3 + number and not rig.view.unsaved
        assert [type(step).__name__ for step in rig.session.steps] == ['SnapshotStep'] * 2
    finally:
        rig.session.close()


def test_a_snapshot_whose_values_are_not_known_is_still_a_step(rig, monkeypatch):
    recalled = edits.recalled

    def unknown(preset, snapshot):
        if threading.current_thread().name == 'session':
            raise IndexError
        return recalled(preset, snapshot)
    monkeypatch.setattr(edits, 'recalled', unknown)
    rig.fake.foot_snapshot(1)
    rig.until(lambda v: v.preset.current_snapshot == 1 and v.undo.at == 1)
    assert not rig.view.unsaved


def used(preset):
    return [s.valid for s in preset.snapshots()]


def alike(rig):
    """The window calls the same snapshots used as the Floor."""
    return used(rig.view.preset) == used(Preset.decode(rig.fake.buffer))


@pytest.mark.parametrize('by', ['here', 'unit'])
def test_what_is_set_in_a_snapshot_never_used_is_still_there_after_a_whole_write(rig, by):
    """On a Floor it was lost: the written buffer called the snapshot unused again."""
    rig.do('snapshot', 5)
    rig.rest()
    if by == 'here':
        rig.do('set_bypass', 3, True)
        rig.do('set_value', 3, 1, 0.875)
    else:
        rig.fake.foot_bypass(3, True)
        rig.fake.foot_value(3, 1, 0.875)
    rig.rest()
    assert used(rig.view.preset)[5] and alike(rig)
    rig.do('set_value', 5, 1, 0.25, 'single', 1)                    # (a cab's: the whole buffer)
    rig.rest()
    assert used(Preset.decode(rig.fake.buffer))[5]
    for number in (0, 5):
        rig.do('snapshot', number)
        rig.rest()
    assert rig.view.preset.block(3).enabled and rig.value(3, 1) == 0.875


def test_a_snapshot_stays_used_after_an_undo_by_a_small_command(rig):
    rig.do('snapshot', 5)
    rig.do('set_value', 3, 0, 0.875)                                # (nothing holds it)
    rig.rest()
    assert not used(rig.view.preset)[5] and alike(rig)
    rig.do('set_bypass', 3, True)
    for ask in ('undo', 'redo', 'undo'):
        rig.do(ask)
        rig.rest()
        assert used(rig.view.preset)[5] and alike(rig)
    assert not rig.view.preset.block(3).enabled and rig.view.undo.at == 2 and rig.said == []


def test_a_whole_write_undone_calls_a_snapshot_what_it_was(rig):
    start = rig.view.preset
    rig.session.ask(lambda: rig.session.edit(edits_assign.bypass_in_snapshot(rig.view.preset, 5, 3, True)))
    rig.rest()
    assert used(rig.view.preset)[5] and alike(rig)
    rig.do('undo')
    rig.rest()
    assert used(rig.view.preset) == used(start) and alike(rig) and _content(rig.view.preset) == _content(start)


def test_used_alone_is_no_step_no_mark_and_leaves_redo(rig):
    rig.do('snapshot', 5)
    rig.do('set_bypass', 3, True)
    rig.do('undo')
    rig.rest()
    with rig.fake._lock:                                            # (as when only a reading tells it)
        rig.fake.buffer = Preset.decode(rig.fake.buffer).replace((10, 10, 6, 0), leaf(True)).encode()
    rig.do('copy_snapshot')
    rig.until(lambda v: used(v.preset)[6])
    rig.rest()
    assert rig.view.undo.at == 1 and rig.view.undo.can_redo and not rig.view.unsaved
    turn = lambda value, phase: rig.do('set_value', 3, 1, value, phase)
    turn(0.75, 'begin')
    turn(0.25, 'end')                                               # (back where it was: nothing is left but that it is used)
    rig.rest()
    assert rig.view.undo.at == 1 and rig.session.steps == rig.session.steps[:1] and not rig.view.unsaved


def test_a_pedal_in_a_snapshot_that_was_filled_does_not_stop_undo(rig):
    rig.fake.foot_value(1, 0, 0.4)
    rig.rest()
    rig.session.ask(lambda: rig.session.edit(edits_assign.bypass_in_snapshot(rig.view.preset, 5, 3, True)))
    rig.rest()
    time.sleep(0.15)                                                # (until nothing more of it is to come)
    rig.do('snapshot', 5)
    rig.rest()
    for ask, at in (('undo', 0), ('redo', 2)):
        rig.fake.foot_value(1, 0, 0.6 + at / 10)
        rig.rest()
        for _ in range(2):
            rig.do(ask)
            rig.rest()
        assert rig.view.undo.at == at and rig.said == [] and used(rig.view.preset)[5] == (ask == 'redo')
    assert rig.view.preset.block(3).enabled


@pytest.mark.parametrize('what', ['move', 'remove'])
def test_a_pedal_moved_after_a_larger_change_does_not_stop_undo(rig, what):
    start = rig.view.preset
    make = {'move': lambda p: edits.move(p, 1, 2), 'remove': lambda p: edits_assign.remove_controller(p, 3, 1)}[what]
    rig.session.ask(lambda: rig.session.edit(make(rig.view.preset)))
    rig.rest()
    time.sleep(0.15)                                                # (until nothing more of it is to come)
    rig.rest()
    rig.fake.foot_value(2 if what == 'move' else 1, 0, 0.6)
    rig.rest()
    rig.do('undo')
    rig.rest()
    assert rig.view.undo.at == 0 and rig.said == [] and not rig.view.unsaved
    now = rig.view.preset
    assert [(b.grid, b.model) for b in now.blocks()] == [(b.grid, b.model) for b in start.blocks()]
    assert now.controllers() == start.controllers()
    assert now.snapshots()[0].values[0] == now.block(1).values[0]   # (the snapshot has the pedal's value as it is)


@pytest.mark.parametrize('drag', [False, True])
def test_a_switch_and_a_snapshot_at_the_unit_just_before_a_change_here(rig, drag):
    """None of it was told when the change here was made: it is in the new snapshot, on top of both."""
    start, s = rig.view.preset, rig.session
    here = [lambda: s.set_value(3, 1, 0.75, 'begin'), lambda: s.set_value(3, 1, 0.875, 'end')] if drag else [lambda: s.set_bypass(3, True)]
    at_once(rig, lambda: rig.fake.foot_bypass(33, True), lambda: rig.fake.foot_snapshot(2), *here)
    below, snapshot, above = s.steps
    assert below.do_command.args['block'] == 33 and snapshot.after == 2 and above.do_command.args['block'] == 3 and rig.view.unsaved
    undone_and_redone(rig, start)
