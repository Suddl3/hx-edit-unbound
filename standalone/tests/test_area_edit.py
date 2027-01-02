"""Changes of the chain, from the page's request to the Floor and back by one undo."""
import threading
import time

import pytest
from fakefloor.link import FAST
from hxhost.area_edit import LANE_A_FIRST, NO_FORM, NO_PLACE, ONE_LOOPER, EditArea, making_room
from hxhost.client import FloorClient
from hxhost.dspload import DspLoad
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed
from hxhost.session import Session
from made_models import Shown, blobs, models
from made_up import floor
from test_session import PACE, same


class Desk:
    timing = FAST

    def __init__(self, fake=None, more=lambda edit: []):
        self.fake, self.lines = fake or floor(blobs()), []
        self.fake.relabel_after = 0.02
        self.area = EditArea()
        self.pages = Pages(Shown(), self.lines.append, [self.area, *more(self.area)])
        self.session = Session(FloorClient(self.fake.transport(self.timing)), self.pages.changed, self.pages.say, PACE)
        self.pages.attach(self.session)
        self.session.start()
        self.until(lambda: self.session.view.connected)
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    def until(self, true, seconds=20):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, self.lines[-2:]
            time.sleep(0.003)

    def posts(self, kind):
        return [l['message'] for l in self.lines if l.get('page') == 'workbench' and l['message']['type'] == kind]

    def said(self):
        return [m['text'] for m in self.posts('notice')]

    def ask(self, name, value=None):
        """Until it is worked off, and what is known is what the Floor has."""
        self.pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})
        for _ in range(4):
            done = threading.Event()
            self.session.ask(done.set)
            assert done.wait(20)
            time.sleep(0.03)
        self.until(lambda: same(self.preset, Preset.decode(self.fake.buffer)))

    @property
    def preset(self):
        return self.session.view.preset

    def chain(self):
        return {b.grid: self.area.shown.models[b.model].symbol for b in self.preset.blocks()}

    def sent(self):
        return [c for s, c, _ in self.fake.requests if s == 6 and c not in (Ed.CURRENT, Ed.READ_BUFFER)]


START = {1: 'One', 3: 'Delay', 5: 'Amp', 22: 'Two', 33: 'Three'}


@pytest.fixture
def desk():
    desk = Desk()
    assert desk.chain() == START
    yield desk
    desk.session.close()


def there_and_back(desk, name, value, chain, commands):
    before = desk.preset
    desk.ask(name, value)
    assert not desk.said() and desk.chain() == chain and desk.sent() == commands
    after = desk.preset
    assert desk.session.view.undo.at == 1 and desk.session.view.undo.loads == 1
    desk.ask('undo')
    assert desk.chain() == START and desk.session.view.undo.at == 0 and not desk.session.view.undo.can_undo
    assert [b.values for b in desk.preset.blocks()] == [b.values for b in before.blocks()]
    assert desk.preset.controllers() == before.controllers()
    desk.ask('redo')
    assert desk.chain() == chain and [b.values for b in desk.preset.blocks()] == [b.values for b in after.blocks()]
    return after


def at(place, dsp=0, lane=0, **more):
    return {'dsp': dsp, 'lane': lane, 'place': place, **more}


def test_another_model_has_the_floors_values_and_comes_back_whole(desk):
    after = there_and_back(desk, 'model', {'dsp': 0, 'id': 'block0', 'symbol': 'Four'}, {**START, 1: 'Four'}, [Ed.SET_MODEL])
    assert after.block(1).values[0] == 0.125


def test_an_amp_with_its_cab(desk):
    after = there_and_back(desk, 'model', {'dsp': 0, 'id': 'block0', 'symbol': 'Amp', 'cab': True}, {**START, 1: 'Amp'}, [Ed.SET_MODEL])
    assert after.block(1).cab == 60


def test_the_stereo_form_is_added_and_changed_to(desk):
    there_and_back(desk, 'add', at(1, symbol='Echo', form='stereo'), {**START, 2: 'EchoStereo'}, [Ed.ADD_BLOCK])
    desk.ask('undo')
    desk.fake.requests.clear()
    there_and_back(desk, 'add', at(1, symbol='Echo', form='mono'), {**START, 2: 'EchoMono'}, [Ed.ADD_BLOCK])
    desk.ask('model', {'dsp': 0, 'id': desk.session.view.ids.name_at(2), 'symbol': 'Echo', 'form': 'mono'})
    assert desk.chain()[2] == 'EchoMono' and desk.session.view.undo.at == 1                         # (it is that already)
    for form, symbol in (('stereo', 'EchoStereo'), ('mono', 'EchoMono')):
        desk.ask('model', {'dsp': 0, 'id': desk.session.view.ids.name_at(2), 'symbol': 'Echo', 'form': form})
        assert desk.chain()[2] == symbol and not desk.said()
    assert desk.session.view.undo.at == 3


def test_older_cabs(desk):
    after = there_and_back(desk, 'model', {'dsp': 0, 'id': 'block0', 'symbol': 'Amp', 'cab': True, 'form': 'legacy'}, {**START, 1: 'Amp'}, [Ed.SET_MODEL])
    assert (after.block(1).cab, after.block(1).kind) == (61, 18)
    desk.ask('undo')
    desk.fake.requests.clear()
    after = there_and_back(desk, 'add', at(1, symbol='OldCab', form='dual'), {**START, 2: 'OldCab'}, [Ed.ADD_BLOCK])
    assert (after.block(2).cab, after.block(2).kind) == (61, 16)


def test_a_form_the_model_has_not_is_not_made(desk):
    for symbol, form in (('Four', 'stereo'), ('Echo', 'dual'), ('Echo', 5), ('Four', 'mono')):
        desk.ask('add', at(1, symbol=symbol, form=form))
    assert desk.chain() == START and not desk.sent()


def test_a_capture_on_another_block_is_one_step(desk):
    after = there_and_back(desk, 'capture', {'dsp': 0, 'id': 'block0', 'slot': 7}, {**START, 1: 'HD2_AmpNAMLite'},
                           [Ed.SET_MODEL, Ed.SET_VALUE])
    assert after.block(1).values[0] == 7


def test_blocks_added(desk):
    there_and_back(desk, 'add', at(1, symbol='Echo'), {**START, 2: 'EchoMono'}, [Ed.ADD_BLOCK])


def test_a_capture_added_is_one_step(desk):
    after = there_and_back(desk, 'add', at(1, slot=7), {**START, 2: 'HD2_AmpNAMLite'}, [Ed.ADD_BLOCK, Ed.SET_VALUE])
    assert after.block(2).values[0] == 7


def test_the_first_block_in_lane_b_opens_it(desk):
    after = there_and_back(desk, 'add', at(3, lane=1, symbol='Four'), {**START, 14: 'Four'}, [Ed.WRITE_BUFFER])
    assert after.routing()[0].topology == 1


def test_a_block_between_two_is_one_step(desk):
    desk.ask('add', at(0, lane=1, symbol='Four'))
    desk.ask('undo')
    desk.fake.requests.clear()
    there_and_back(desk, 'add', at(2, symbol='Four', insert=True), {**START, 3: 'Four', 4: 'Delay'}, [Ed.MOVE_BLOCK, Ed.ADD_BLOCK])


def test_the_pages_are_told_that_a_block_can_be_put_between_two(desk):
    assert desk.area.state(desk.session.view) == {'canInsert': True}


def test_the_same_without_asking_for_it_is_refused(desk):
    desk.ask('add', at(2, symbol='Four'))
    assert desk.chain() == START and not desk.sent()


def test_a_refusal_half_way_leaves_the_preset_as_it_was(desk):
    before = desk.preset
    desk.fake.refuse(Ed.ADD_BLOCK)
    desk.ask('add', at(2, symbol='Four', insert=True))
    assert desk.chain() == START and desk.said() and not desk.session.view.undo.can_undo
    assert [s.bypass for s in desk.preset.snapshots()] == [s.bypass for s in before.snapshots()]


def test_a_block_the_floor_leaves_out_is_put_back_and_said(desk):
    real = desk.fake.blobs.check
    calls = []

    def drops(blob):
        real(blob)
        calls.append(blob)
        if len(calls) == 1:                             # (a Floor that drops what does not fit)
            desk.fake._editor[Ed.READ_BUFFER] = lambda p: START_BLOB if len(calls) == 1 else desk.fake.buffer
    START_BLOB = desk.fake.buffer
    desk.fake.blobs.check = drops
    desk.ask('add', at(3, lane=1, symbol='Four'))
    assert desk.chain() == START and 'did not take' in desk.said()[-1] and not desk.session.view.undo.can_undo


def test_remove_and_move(desk):
    there_and_back(desk, 'remove', {'dsp': 0, 'id': 'block0'}, {k: v for k, v in START.items() if k != 1}, [Ed.CLEAR_BLOCK])


@pytest.mark.parametrize('value, chain, commands', [
    (at(1, id='block0'), {**START, 2: 'One'}, [Ed.MOVE_BLOCK]),
    (at(3, id='block0', to=1), {**START, 24: 'One'}, [Ed.WRITE_BUFFER])])
def test_moves(desk, value, chain, commands):
    chain.pop(1)
    after = there_and_back(desk, 'move', value, chain, commands)
    assert {c.grid for c in after.controllers()} & set(chain) and 1 not in {c.grid for c in after.controllers()}


def test_a_write_the_floor_tells_late_can_still_be_undone(desk):
    desk.fake.loaded_after = 2 * PACE.done                          # (long after the editor has read its write again)
    desk.ask('add', at(0, lane=1, symbol='Four'))
    time.sleep(3 * PACE.done)
    assert desk.chain()[11] == 'Four' and desk.session.view.undo.can_undo and desk.session.view.undo.loads == 1
    desk.ask('undo')
    assert desk.chain() == START


def test_a_load_after_a_write_is_still_a_load(desk):
    desk.ask('add', at(0, lane=1, symbol='Four'))
    desk.fake.foot_preset(0, desk.fake.preset)
    desk.until(lambda: not desk.session.view.undo.can_undo)
    assert desk.chain() == START


def test_an_ir_goes_by_its_number(desk):
    desk.ask('add', at(1, symbol='HD2_ImpulseResponse1024', slot=1))
    assert not desk.said() and desk.chain()[2] == 'HD2_ImpulseResponse1024'
    desk.ask('add', at(3, lane=1, symbol='HD2_ImpulseResponse1024', slot=1))
    assert desk.preset.block(14).ir_hash == desk.fake.irs[0][1].decode().rstrip('\0')     # (written as a whole: the hash tells which)
    desk.ask('ir', {'dsp': 0, 'id': 'block3', 'slot': 9})
    assert Ed.SET_VALUE not in desk.sent()[3:]          # (no such IR)


def test_a_looper(desk):
    after = there_and_back(desk, 'add', at(1, symbol='HD2_Looper'), {**START, 2: 'HD2_LooperMono'}, [Ed.ADD_BLOCK])
    assert after.block(2).type == 'looper' and not after.block(2).enabled


def test_a_preset_has_one_looper(desk):
    desk.ask('add', at(1, symbol='HD2_Looper'))
    desk.ask('add', at(3, symbol='HD2_LooperOne'))
    desk.ask('model', {'dsp': 0, 'id': 'block0', 'symbol': 'HD2_LooperOne'})
    assert desk.said() == [ONE_LOOPER] * 2 and list(desk.chain()) == [1, 2, 3, 5, 22, 33]
    desk.ask('model', {'dsp': 0, 'id': desk.session.view.ids.name_at(2), 'symbol': 'HD2_LooperOne'})      # (in its place)
    assert len(desk.said()) == 2 and desk.chain()[2] == 'HD2_LooperOneMono'


def test_a_block_no_preset_showed_is_made_by_the_floor_alone(desk):
    desk.ask('add', at(3, lane=1, symbol='HD2_LooperOne'))              # (the first in lane B: the whole buffer would be written)
    assert desk.said() == [LANE_A_FIRST] and desk.chain() == START and not desk.sent()
    desk.lines.clear()
    there_and_back(desk, 'add', at(3, symbol='HD2_LooperOne'), {**START, 4: 'HD2_LooperOneMono'}, [Ed.ADD_BLOCK])


def test_what_has_no_known_form_is_said(desk):
    desk.ask('add', at(1, symbol='Odd'))
    assert desk.said() == [NO_FORM] and desk.chain() == START and not desk.sent()


def test_a_block_that_does_not_fit_is_refused(desk):
    desk.ask('add', at(1, symbol='Huge'))
    assert 'Not enough room on DSP 1' in desk.said()[0] and not desk.sent()


def test_the_nam_fulls_rules(desk):
    desk.ask('add', at(1, symbol='HD2_AmpNAMA2Full'))
    assert 'path 2 empty' in desk.said()[0] and not desk.sent()
    for grid in ('block0', 'block1'):
        desk.ask('remove', {'dsp': 1, 'id': grid})
    desk.ask('add', at(1, symbol='HD2_AmpNAMA2Full'))
    assert desk.chain()[2] == 'HD2_AmpNAMA2Full' and desk.posts('dsp')[-1]['dsp'][1]['engine'] is True
    desk.ask('add', at(1, dsp=1, symbol='Four'))
    assert 'engine' in desk.said()[-1] and 22 not in desk.chain()


def test_a_full_of_the_store_between_two_blocks(desk):
    from types import SimpleNamespace
    from hxhost.pages import module
    pages = module('focus_view')
    pages.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=0, state='ok')])
    try:
        full = at(2, symbol='HD2_AmpNAMA2Full', slot=5, insert=True)
        desk.ask('add', full)
        assert desk.chain() == START and desk.said() and not desk.sent()      # (path 2 is in use)
        for grid in ('block0', 'block1'):
            desk.ask('remove', {'dsp': 1, 'id': grid})
        was = desk.chain()
        desk.ask('add', full)
        assert was == {1: 'One', 3: 'Delay', 5: 'Amp'}
        assert desk.chain() == {1: 'One', 3: 'HD2_AmpNAMA2Full', 4: 'Delay', 5: 'Amp'} and desk.preset.block(3).values[0] == 5
        desk.ask('undo')
        assert desk.chain() == was
    finally:
        pages.set_store_captures(False)


def test_the_dsp_message_comes_first_and_follows_each_edit(desk):
    first = desk.posts('dsp')[-1]['dsp']
    assert first[0] == {'load': 47.5, 'used': 32.5, 'budget': 75, 'level': 'green'} and first[1]['used'] == 10
    desk.ask('model', {'dsp': 0, 'id': 'block0', 'symbol': 'Amp', 'cab': True})
    assert desk.posts('dsp')[-1]['dsp'][0]['used'] == 50 and desk.posts('dsp')[-1]['dsp'][0]['level'] == 'yellow'
    desk.ask('undo')
    assert desk.posts('dsp')[-1]['dsp'] == first


def test_the_floors_figure_at_a_load_corrects_the_catalogs():
    from dataclasses import replace
    from hxhost.view import SessionView, Undo
    from made_up import pair
    preset, load = Preset.decode(pair()[0]), DspLoad()
    view = SessionView(True, preset=preset, loads=(50.0, 0), undo=Undo(loads=1))
    load.follow(view, models())
    load.follow(replace(view, loads=(12.0, 12.0)), models())
    assert (load.load(preset, models(), 0), load.load(preset, models(), 1)) == (50.0, 25.0)


def test_room_is_made_to_the_right_or_else_to_the_left(desk):
    grid, moves = making_room(desk.preset, 5)
    assert grid == 5 and len(moves) == 1
    for place in (5, 6, 7):
        desk.ask('add', at(place, symbol='Four'))
    desk.ask('add', at(4, symbol='One', insert=True))
    assert desk.chain()[4] == 'One' and desk.chain()[5] == 'Amp'     # (place 4 was free: nothing had to move)
    desk.ask('add', at(4, symbol='Two', insert=True))
    assert [desk.chain()[g] for g in range(1, 9)] == ['One', 'Delay', 'One', 'Two', 'Amp', 'Four', 'Four', 'Four']
    desk.ask('add', at(4, symbol='Two', insert=True))
    assert desk.said()[-1] == NO_PLACE


def test_another_version_keeps_the_knobs_and_what_moves_them(desk):
    from hxhost.area_edit import renumbered
    before = desk.preset
    after = renumbered(before, 1, 301).do(before)
    assert after.block(1).model == 301 and after.block(1).values == before.block(1).values
    assert after.controllers() == before.controllers() and renumbered(before, 1, 301).undo(after) == before


@pytest.mark.parametrize('engine, commands', [('HD2_AmpNAMLite16', [Ed.WRITE_BUFFER]),
                                              ('HD2_AmpNAMA2Full', [Ed.SET_MODEL] + [Ed.SET_VALUE] * 3)])
def test_a_version_asked_by_the_page(desk, engine, commands):
    """The rule itself needs the Floor's store, which comes with the library: here it lets everything pass."""
    desk.ask('capture', {'dsp': 0, 'id': 'block0', 'slot': 7})
    desk.session.ask(lambda: desk.session.set_value(1, 1, 0.875))
    desk.area.rules.checked_version = lambda value: value
    desk.fake.requests.clear()
    desk.ask('version', {'dsp': 0, 'id': 'block0', 'slot': 7, 'engine': engine})
    assert desk.chain()[1] == engine and desk.preset.block(1).values == [7, 0.875, 0.5]
    assert desk.sent()[-len(commands):] == commands
    desk.ask('undo')
    assert desk.chain()[1] == 'HD2_AmpNAMLite' and desk.preset.block(1).values == [7, 0.875, 0.5]


def test_to_a_full_and_back_keeps_the_pedal_and_the_footswitch(desk):
    """The Floor takes what moves the values off with the model: for another version of the same amp it is put back."""
    from hxhost import edits_assign as assign
    from hxhost.protocol import Source
    desk.ask('capture', {'dsp': 0, 'id': 'block0', 'slot': 7})
    switch = Source.FIRST_SWITCH + 6
    for make in (lambda p: assign.set_controller(p, 1, 1, Source.EXP1, 0.0, 1.0), lambda p: assign.set_low(p, 1, 1, 0.25),
                 lambda p: assign.set_high(p, 1, 1, 0.75), lambda p: assign.set_controller(p, 1, 2, switch, 0.0, 1.0, label='Bass'),
                 lambda p: assign.label_switch(p, 6, 'BOOST'), lambda p: assign.set_snapshot_control(p, 1, 2, False)):
        desk.session.ask(lambda make=make: desk.session.edit(make(desk.preset)))
    desk.ask('nothing')

    def moved():
        return ({(c.param, c.source, c.low, c.high, c.left_out) for c in desk.preset.controllers() if c.grid == 1},
                [(u.switch, u.label, u.own_label, u.param) for u in desk.preset.switches() if u.grid == 1 and u.kind == 'value'])
    before = moved()
    assert before == ({(1, Source.EXP1, 0.25, 0.75, False), (2, switch, 0.0, 1.0, True)}, [(6, 'BOOST', True, 2)])
    desk.area.rules.checked_version = lambda value: value
    for engine in ('HD2_AmpNAMA2Full', 'HD2_AmpNAMLite'):
        desk.ask('version', {'dsp': 0, 'id': 'block0', 'slot': 7, 'engine': engine})
        assert desk.chain()[1] == engine and moved() == before
    desk.ask('undo')
    assert desk.chain()[1] == 'HD2_AmpNAMA2Full' and moved() == before


def test_every_request_with_every_area_writes_only_the_loaded_place(tmp_path):
    """Each name of the contract with many values: only Save and rename may write storage, and only where the Floor is.
    What is asked of the other places is never confirmed here, so nothing is written there."""
    from hxhost import main
    from hxhost.protocol import Lib
    from hxhost.toollink import IDENTIFY
    from test_pages import change, contract_names
    from hxhost.choices import Choices
    from hxhost.floorfacts import FloorFacts
    from hxhost.floorjobs import FloorJobs
    fake, wrote = floor(blobs()), []
    transport = fake.transport()
    shown, jobs = Shown(), FloorJobs(transport)
    shown.choices = Choices(tmp_path)
    areas = main.make_areas(jobs, FloorFacts(transport, jobs.tools, jobs.lock), shown, tmp_path)
    for table, command in ((fake._editor, Ed.STORE_BUFFER), (fake._librarian, Lib.RENAME_PRESET),
                           (fake._librarian, Lib.WRITE_PRESET)):
        def watched(params, real=table[command], command=command):
            wrote.append((command, (params[0x6B], params[0x6C]) == (fake.setlist, fake.preset)))
            return real(params)
        table[command] = watched
    lines = []
    pages = Pages(shown, lines.append, areas)
    session = Session(FloorClient(transport), pages.changed, pages.say, PACE)
    pages.attach(session)
    session.start()
    try:
        end = time.monotonic() + 3
        while not session.view.connected and time.monotonic() < end:
            time.sleep(0.005)
        pages.handle({'type': 'ready', 'page': 'workbench'})
        others = {k: v for k, v in fake.presets.items() if k != (0, 0)}
        values = [None, 1, 'save', True, change(), {'setlist': 1}, {'what': 'preset', 'setlist': 0, 'number': 1, 'name': 'X'},
                  {'what': 'preset', 'setlist': 0, 'number': 0, 'name': 'X'}, {'what': 'snapshot', 'index': 0, 'name': 'X'},
                  {'do': 'storeSend', 'id': 1}, {'slots': [1]}, {'dsp': 0, 'id': 'block0'}, at(1, symbol='Four'),
                  *({'what': what, 'setlist': 0, 'number': 1, 'name': 'X', 'from': [{'setlist': 0, 'number': 0}],
                     'to': {'setlist': 0, 'number': 1}, 'ticket': 'x'} for area in areas for what in
                    (name.split(':')[1] for name in area.asks if ':' in name))]
        for name in [n for n in contract_names() if n != 'preset'] + ['edit', 'places']:      # (a load moves the place, tested in test_area_save.py)
            for value in values:
                pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})
        done = threading.Event()
        session.ask(done.set)
        assert done.wait(20)
    finally:
        session.close()
    assert {c for c, _ in wrote} == {Ed.STORE_BUFFER, Lib.RENAME_PRESET} and all(there for _, there in wrote)
    assert {k: v for k, v in fake.presets.items() if k != (0, 0)} == others
    assert {c for s, c, _ in fake.requests if s == 2} <= {Lib.HELLO, Lib.SETLISTS, Lib.PRESET_NAMES, Lib.IRS, Lib.READ_PRESET,
                                                          Lib.RENAME_PRESET, Lib.JOB_BEGIN, Lib.IR_SAMPLES, Lib.IR_CLEAR}
    assert len({str(p) for s, c, p in fake.requests if s == 2 and c == Lib.IR_CLEAR}) <= 1      # (the one slot asked for)
    known = {Ed.CURRENT, Ed.READ_BUFFER, Ed.WRITE_BUFFER, Ed.STORE_BUFFER, Ed.SET_VALUE, Ed.SET_BYPASS, Ed.SELECT_BLOCK,
             Ed.SELECT_SNAPSHOT, Ed.SET_MODEL, Ed.ADD_BLOCK, Ed.CLEAR_BLOCK, Ed.MOVE_BLOCK, Ed.NAME_SNAPSHOT,
             Ed.COPY_SNAPSHOT, Ed.PASTE_SNAPSHOT}
    assert {c for s, c, _ in fake.requests if s == 6} <= known | {IDENTIFY, Ed.READ_SETTING}


def test_the_library_page_puts_a_capture_on_the_selected_block(monkeypatch):
    """Selecting a block says by itself what can be put; one step puts it; a refusal is not told as a success."""
    from types import SimpleNamespace

    from hxhost.area_levels import LevelsArea
    from hxhost import players
    from hxhost.captureput import CapturePut
    numbers_of = {models().find(name).id: name for name in ('HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMA2Full')}
    monkeypatch.setattr(players, '_nam_blocks', lambda: numbers_of)      # (the made-up catalog's)
    one, numbers = 'a' * 64, {'original': 7, 'light16': 4}      # (the made-up page shows a capture 7, no 4)
    shelf = SimpleNamespace(floor=lambda: (object(), None), capture_number=lambda identity, version: numbers.get(version))

    def more(edit):
        levels = LevelsArea(SimpleNamespace(entries=lambda: {one: {}}), lambda: None, put=CapturePut(shelf, edit.put_capture))
        levels.attached = lambda: setattr(shelf, 'session', levels.session)
        return [levels]
    desk = Desk(more=more)

    def status():
        return ([m['data'] for m in desk.posts('session') if m['kind'] == 'status'] or [{}])[-1]

    def select(grid):
        desk.session.ask(lambda: desk.session.select(grid))
    try:
        desk.ask('capture', {'dsp': 0, 'id': 'block0', 'slot': 7})
        desk.session.ask(lambda: desk.session.set_value(1, 0, 3))
        select(3)
        desk.ask('levels', {'do': 'open'})
        desk.until(lambda: status().get('can_install') is False and status()['why']['install'].startswith('Select a NAM'))
        select(1)
        desk.until(lambda: status()['can_install'] and not status()['why']['install'])
        before = desk.session.view.undo.at
        desk.ask('levels', {'do': 'use', 'arg': one})
        desk.until(lambda: status()['text'].startswith('On the selected block'))
        assert Preset.decode(desk.fake.buffer).block(1).values[0] == 7 and desk.session.view.undo.at == before + 1
        desk.ask('levels', {'do': 'useVersion', 'arg': one, 'key': 'light16'})
        desk.until(lambda: status()['text'] == 'It was not put on the block.')
        desk.ask('undo')
        assert desk.preset.block(1).values[0] == 3
    finally:
        desk.session.close()
