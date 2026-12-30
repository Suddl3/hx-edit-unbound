"""The Level page on FakeFloor, with a stand-in for the sound; and a capture's versions, with stand-ins for the training."""
import json
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_firmware
import nam_ab
import nam_level
import nam_tools
import pytest
import versionjob
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor.link import FAST, settling
from hxhost import area_levels, edits, edits_assign, placeword
from hxhost import versions as others
from hxhost.area_levels import LevelsArea
from hxhost.client import FloorClient
from hxhost.errors import LinkLost
from hxhost.leveldesk import LevelRefused, _same
from hxhost.pages import Pages
from hxhost.preset import Preset, node_of
from hxhost.session import Session
from made_up import floor
from nam_library import Library
from test_area_assign import Shown as Routed
from test_floor_store_queue import add
from test_session import PACE

OUT = 9                                                 # path 1's output A


class Shown(Routed):
    def param(self, view, dsp, id, key):
        return ('pan', 'gain').index(key) if id == 'outputA' else super().param(view, dsp, id, key)

    def ends(self, view, dsp, id, key):
        return -120.0, 20.0


class Meter:
    """seen: the preset's routing at each reading. signals: the file each scan played. playing: what a recording of the guitar gives."""

    def __init__(self, rig):
        self.rig, self.seen, self.on_measure = rig, [], lambda: None
        self.signals, self.playing = [], {'ok': True, 'peak': -14.0}

    def __call__(self, signal):
        self.signals += [signal.name] if signal else []
        return self

    def ready(self):
        return {'ok': True}

    def measure(self, start=0.0, peak=None):
        route = self.rig.preset.routing()[0]
        self.seen.append((route.inputs[0].source, route.outputs[0].target, self.rig.preset.current_snapshot))
        self.on_measure()
        return {'ok': True, 'lufs': -20.0 - self.rig.preset.current_snapshot, 'peak': -9.0}

    def guitar_level(self, seconds, keep=None, started=None):
        started()
        if self.playing['ok']:
            keep.write_bytes(b'RIFF')
        return self.playing

    def close(self):
        pass


class Rig:
    def __init__(self, folder, put=None, timing=FAST, system='win32', **versions):
        self.lines, self.fake, self.meter = [], floor(), Meter(self)
        self.fake.relabel_after = 0.02
        self.library = Library(folder / 'library')
        take = folder / 'take.wav'
        take.write_bytes(b'RIFF')
        nam_level.save_guitars({'guitars': [{'id': 'g1', 'name': 'Made Up', 'peak': -12.0, 'file': str(take)}], 'last': 'g1'}, folder / 'guitars.json')
        self.flow = {'meter_factory': self.meter, 'sleep': lambda s: time.sleep(s / 60), 'clock': lambda: time.monotonic() * 40,
                     'restore_file': folder / 'restore.json', 'records_file': folder / 'undo.json', 'guitar_file': folder / 'guitar.json',
                     'guitars_file': folder / 'guitars.json', 'history_file': folder / 'history.json', 'nam_input': lambda: None}
        self.area = LevelsArea(self.library, lambda: None, flow=self.flow, versions=versions, put=put, system=system)
        self.pages = Pages(Shown(), self.lines.append, [self.area])
        self.session = Session(FloorClient(self.fake.transport(timing)), self.pages.changed, self.pages.say, PACE)
        self.pages.attach(self.session)
        self.session.start()
        self.until(lambda: self.session.view.connected and self.session.view.preset)
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.start, self.stored = self.preset, dict(self.fake.presets)

    @property
    def preset(self):
        return Preset.decode(self.fake.buffer)

    def ask(self, do, arg=None, **more):
        self.pages.handle({'type': 'action', 'page': 'workbench', 'name': 'levels', 'value': {'do': do, 'arg': arg, **more}})

    def status(self):
        found = [line['message']['data'] for line in list(self.lines) if line['type'] == 'post' and line['message'].get('kind') == 'status']
        return found[-1] if found else {}

    def flags(self):
        view = self.session.view
        return view.undo, {name: getattr(view, name) for name in ('changed', 'unsaved', 'left_unsaved')}

    def level(self):
        return self.status().get('level') or {}

    def until(self, true, seconds=60.0):
        end = time.monotonic() + seconds
        while not (found := true()):
            assert time.monotonic() < end, f"waited in vain: {self.level().get('message')} {self.status().get('text')} {self.flags()}"
            time.sleep(0.005)
        return found

    def open(self):
        self.ask('open', page='level')
        self.until(lambda: 'Scan' in self.level().get('message', ''))

    def done(self, words):
        """Waits for a job's last word."""
        return self.until(lambda: (level := self.level()).get('running') is None and words in level.get('message', '') and level)

    def scan(self, presets=(), snapshots=4):
        self.ask('levelScan', json.dumps({'presets': list(presets), 'snapshots': snapshots, 'signal': 'g1'}))

    def on_session(self, edit):
        """An edit of the player's, before the test begins."""
        made = threading.Event()
        self.session.ask(lambda: (self.session.edit(edit(self.session.view.preset)), made.set()))
        assert made.wait(12.0)
        self.until(lambda: self.preset == self.session.view.preset)
        self.start = self.preset

    def end(self):
        self.area.close()
        self.session.close()


@pytest.fixture
def rigs(tmp_path):
    made = []

    def make(**more):
        made.append(Rig(tmp_path, **more))
        return made[-1]
    yield make
    for rig in made:
        rig.end()


def gains(preset, snapshots=8):
    """Path 1's output Level in each snapshot."""
    now = preset.routing()[0].outputs[0].values[1]
    held = next((c for c in preset.controllers() if (c.grid, c.param) == (OUT, 1)), None)
    rows = [s.values.get(held.number) if held else now for s in preset.snapshots()]
    if held:
        rows[preset.current_snapshot] = now
    return [round(value, 3) for value in rows[:snapshots]]


def on_snapshots(preset):
    """The Level on Snapshots: 0 dB, but -6 in the third."""
    return edits_assign.together('made up', preset, [
        lambda p: edits_assign.set_controller(p, OUT, 1, 19, -120.0, 20.0, label='gain'),
        lambda p: edits_assign.value_in_snapshot(p, 2, OUT, 1, -6.0)])


@pytest.mark.parametrize('ties', [False, True])
def test_a_scan_puts_everything_back(rigs, ties):
    rig = rigs()
    if ties:
        rig.on_session(on_snapshots)
    undo = rig.session.view.undo.at
    rig.open()
    rig.scan()
    level = rig.done('Measured')
    assert {seen[:2] for seen in rig.meter.seen} == {(16, 10)} and {seen[2] for seen in rig.meter.seen} == {0, 1, 2, 3}
    assert sum(len(row['snapshots']) for row in level['rows']) == 4
    rig.until(lambda: rig.preset.routing() == rig.start.routing())
    assert gains(rig.preset) == gains(rig.start) and rig.preset.current_snapshot == rig.start.current_snapshot
    assert rig.session.view.undo.at == undo and rig.fake.presets == rig.stored and not rig.flow['restore_file'].exists()


def test_a_scan_that_is_cancelled_or_whose_page_is_closed(rigs):
    rig = rigs()
    rig.open()
    rig.meter.on_measure = lambda: rig.ask('levelCancel')
    rig.scan()
    rig.done('Cancelled')
    assert rig.preset.routing() == rig.start.routing()
    rig.meter.on_measure = lambda: rig.ask('close')
    count = len(rig.meter.seen)
    rig.scan()
    rig.until(lambda: len(rig.meter.seen) > count)
    rig.until(lambda: rig.preset.routing() == rig.start.routing() and not rig.flow['restore_file'].exists())


def test_after_a_crash_the_routing_is_put_back(rigs):
    rig = rigs()
    rig.until(lambda: rig.area._connected)
    rig.area._line.submit(lambda: None).result(20)      # (the look at each connection is over: the page is the first to see it)
    desk = rig.area._desk
    here = {'setlist': 0, 'preset': 0}
    nam_level.remember_inputs(desk('levelBegin', preset=here), rig.flow['restore_file'])
    desk('levelPrepare', preset=here)
    assert rig.preset.routing()[0].inputs[0].source == 16
    desk._measured = None                               # (another program: only the file knows)
    rig.ask('open', page='level')
    rig.until(lambda: 'cut short' in rig.level().get('message', ''))
    assert rig.preset.routing() == rig.start.routing() and not rig.flow['restore_file'].exists()


def test_after_a_crash_the_routing_is_put_back_without_the_page(rigs, monkeypatch):
    go, real = threading.Event(), area_levels.LevelsArea._put_right
    monkeypatch.setattr(area_levels.LevelsArea, '_put_right', lambda area: (go.wait(20), real(area)))
    rig = rigs()
    desk = rig.area._desk
    here = {'setlist': 0, 'preset': 0}
    nam_level.remember_inputs(desk('levelBegin', preset=here), rig.flow['restore_file'])
    desk('levelPrepare', preset=here)
    assert rig.preset.routing()[0].inputs[0].source == 16
    desk._measured = None
    go.set()
    rig.until(lambda: any('cut short' in line['message'].get('text', '') for line in list(rig.lines) if line['type'] == 'post' and line['message']['type'] == 'notice'))
    assert rig.preset.routing() == rig.start.routing() and not rig.flow['restore_file'].exists()


@pytest.mark.parametrize('ties', [False, True])
def test_a_cable_pulled_in_a_scan(rigs, ties):
    """The Floor keeps what was routed for measuring; it is put right as soon as it is back."""
    rig = rigs()
    if ties:
        rig.on_session(on_snapshots)
    rig.open()

    def pull():
        rig.meter.on_measure = lambda: None
        rig.fake.lose_link(away=0.3)
    rig.meter.on_measure = pull
    rig.scan()
    rig.until(lambda: 'Scan stopped' in rig.level().get('message', ''))
    assert rig.preset.routing()[0].inputs[0].source == 16 and rig.flow['restore_file'].exists()
    rig.until(lambda: 'cut short' in rig.level().get('message', ''))
    assert rig.preset.routing() == rig.start.routing() and gains(rig.preset) == gains(rig.start)
    assert not rig.flow['restore_file'].exists() and rig.fake.presets == rig.stored
    rig.scan()
    rig.done('Measured')
    assert rig.preset.routing() == rig.start.routing() and gains(rig.preset) == gains(rig.start)


# -- the guitar's recordings
@pytest.mark.parametrize('system', ['linux', 'darwin'])
def test_where_nothing_can_be_measured_the_page_says_so_and_asks_nothing(rigs, system):
    nam_level.save_guitars({'guitars': [], 'last': None}, (rig := rigs(system=system)).flow['guitars_file'])
    rig.ask('open', page='level')
    rig.until(lambda: rig.status().get('text') == area_levels.NO_MEASURING)
    assert 'only on Windows' in area_levels.NO_MEASURING
    said = [line['message']['data'] for line in list(rig.lines) if line['type'] == 'post' and line['message'].get('kind') == 'status']
    assert all(data['level'] is None and 'Scan' not in data['text'] for data in said)      # (the page is this text: no button to record or scan)


@pytest.mark.parametrize('do', ['levelScan', 'levelGuitar'])
def test_a_scan_or_a_recording_is_refused_there_before_it_begins(rigs, do):
    rig = rigs(system='linux')
    rig.ask('open', page='level')
    rig.until(lambda: rig.level().get('message') == area_levels.NO_MEASURING)              # (it has a recording: the page is there to delete it)
    rig.area._say('')
    before = rig.fake.buffer
    rig.ask(do, json.dumps({'presets': [0, 1], 'snapshots': 4, 'signal': 'g1'}) if do == 'levelScan' else 'New')
    rig.until(lambda: rig.area._text == area_levels.NO_MEASURING)
    assert not rig.level()['running'] and not rig.meter.signals and not rig.meter.seen and rig.fake.buffer == before


def test_a_recording_is_deleted_there(rigs):
    rig = rigs(system='linux')
    rig.ask('open', page='level')
    rig.until(lambda: rig.level().get('guitars'))
    rig.ask('levelGuitarRemove', 'g1')
    rig.until(lambda: 'Deleted the recording' in rig.level()['message'])
    assert not rig.level()['guitars'] and rig.level()                                       # (the page stays, with its last word)


def test_an_apply_is_undone_there(rigs):
    rig = scanned(rigs)
    was = gains(rig.preset)
    apply(rig, {0: {1: 1.0}})
    rig.done('Not saved')
    assert gains(rig.preset) != was
    rig.ask('close')
    rig.until(lambda: rig.area._flow is None)
    rig.area._measures = False
    rig.ask('open', page='level')
    rig.until(lambda: rig.level().get('message') == area_levels.NO_MEASURING)
    rig.ask('levelUndo')
    rig.done('Undone')
    assert gains(rig.preset) == was


def recorded(rig):
    return [guitar['name'] for guitar in rig.level()['guitars']]


def test_a_guitar_is_recorded_again_chosen_and_removed(rigs, tmp_path):
    rig = rigs()
    rig.open()
    takes = tmp_path / 'level-guitars'
    rig.ask('levelGuitar', 'Second')
    level = rig.done('Recorded "Second"')
    assert recorded(rig) == ['Made Up', 'Second'] and level['guitars'][1]['peak'] == -14.0 and level['lastGuitar'] == level['guitars'][1]['id']
    [first] = takes.iterdir()
    rig.ask('levelGuitar', 'second')                    # (the same name: recorded again, the old take is gone)
    rig.until(lambda: [f for f in takes.iterdir()] != [first] and rig.level()['running'] is None)
    [second] = takes.iterdir()
    assert len(recorded(rig)) == 2
    rig.ask('levelScan', json.dumps({'presets': [], 'snapshots': 1, 'signal': 'g1'}))
    assert rig.done('Measured')['lastGuitar'] == 'g1'
    rig.ask('levelScan', json.dumps({'presets': [], 'snapshots': 1, 'signal': level['guitars'][1]['id']}))
    rig.until(lambda: rig.meter.signals == ['take.wav', second.name])
    rig.done('Measured')
    rig.ask('levelGuitarRemove', level['guitars'][1]['id'])
    rig.done('Deleted the recording')
    assert recorded(rig) == ['Made Up'] and not second.exists() and rig.level()['lastGuitar'] == 'g1'
    rig.ask('levelGuitarRemove', 'g1')                  # (a file that is not one of its own takes stays)
    rig.until(lambda: not recorded(rig))
    assert (tmp_path / 'take.wav').exists()
    rig.scan()
    rig.until(lambda: 'Record your guitar first' in rig.status()['text'])
    assert rig.preset.routing() == rig.start.routing()


def test_a_recording_that_is_cancelled_or_hears_nothing_keeps_nothing(rigs, tmp_path):
    rig = rigs()
    rig.open()
    rig.ask('levelGuitar', 'Second')
    rig.until(lambda: 'Get ready to play' in rig.level().get('progress', ''))
    rig.ask('levelCancel')
    rig.done('Recording cancelled')
    rig.meter.playing = {'ok': False, 'error': 'Nothing came in.'}
    rig.ask('levelGuitar', 'Made Up')
    rig.done('Nothing came in')
    assert recorded(rig) == ['Made Up'] and rig.level()['lastGuitar'] == 'g1' and (tmp_path / 'take.wav').exists()
    assert not list((tmp_path / 'level-guitars').iterdir()) and rig.preset == rig.start


@pytest.mark.parametrize('ties', [False, True])
def test_a_crash_in_a_scan_is_put_right_at_the_next_start_with_no_page_open(rigs, ties):
    """Else the guitar stays silent until the Level page is opened."""
    rig = rigs()
    if ties:
        rig.on_session(on_snapshots)
    rig.open()
    began = []
    rig.meter.on_measure = lambda: began.append(rig.flow['restore_file'].read_bytes())
    rig.scan()
    rig.until(lambda: began)
    rig.ask('levelCancel')
    rig.done('Cancelled')
    # (as the crash leaves it: the file, and the preset on USB)
    desk = rig.area._desk
    desk('levelPrepare', preset={'setlist': 0, 'preset': 0})
    rig.ask('close')
    rig.until(lambda: rig.area._flow is None)
    desk._measured = None
    rig.flow['restore_file'].write_bytes(began[0])
    assert rig.preset.routing()[0].inputs[0].source == 16
    rig.fake.lose_link()
    rig.until(lambda: not rig.flow['restore_file'].exists())
    assert rig.preset.routing() == rig.start.routing() and gains(rig.preset) == gains(rig.start) and rig.fake.presets == rig.stored
    rig.until(lambda: any('cut short' in line['message']['text'] for line in list(rig.lines)      # (said after the file has gone)
                          if line['type'] == 'post' and line['message']['type'] == 'notice'))
    assert rig.area._page == ''


def test_nothing_is_changed_in_another_preset(rigs):
    rig = rigs()
    desk = rig.area._desk
    for action in ('levelBegin', 'levelPrepare', 'levelApplyPlan', 'levelSave', 'levelTie', 'levelPut'):
        with pytest.raises(Exception, match='different preset'):
            desk(action, preset={'setlist': 0, 'preset': 1}, trims={1: 1.0}, dsp=0, key='gain', controller=19, snapshot=1, value={'value': 1.0})
    assert rig.preset == rig.start and rig.fake.presets == rig.stored


def test_a_lost_level_per_snapshot_is_put_back(rigs):
    """What another target takes from the output on a real Floor."""
    rig = rigs()
    rig.on_session(on_snapshots)
    desk, here = rig.area._desk, {'setlist': 0, 'preset': 0}
    assert desk('levelTies')['ties'][0]['controllers'] == {'gain': 19}
    desk._on_worker(lambda: rig.session.edit(edits_assign.remove_controller(rig.session.view.preset, OUT, 1)))
    assert desk('levelTies')['ties'][0]['controllers'] == {}
    desk('levelTie', dsp=0, key='gain', controller=19, preset=here)
    for snapshot, value in enumerate(gains(rig.start), 1):
        desk('levelPut', dsp=0, key='gain', snapshot=snapshot, value={'type': 8, 'value': value}, preset=here)
    assert gains(rig.preset) == gains(rig.start)


def apply(rig, changes):
    rig.ask('levelApply', json.dumps({'changes': changes, 'target': {'value': -20, 'metric': 'lufs'}}))


@pytest.mark.parametrize('ties', [False, True])
def test_apply_to_the_present_preset_and_undo(rigs, ties):
    rig = rigs()
    if ties:
        rig.on_session(on_snapshots)
    was = gains(rig.start)
    rig.open()
    rig.scan()
    rig.done('Measured')
    apply(rig, {0: {2: 1.5, 3: 2.0}})
    rig.done('Not saved')
    assert gains(rig.preset) == [was[0], was[1] + 1.5, was[2] + 2.0] + was[3:]
    assert rig.fake.presets == rig.stored
    rig.ask('levelUndo')
    rig.done('Undone')
    assert gains(rig.preset) == was
    assert bool([c for c in rig.preset.controllers() if c.grid == OUT]) is ties


@pytest.mark.parametrize('ties', [False, True])
def test_snapshots_never_used_are_left_out(rigs, ties):
    """They have no sound of their own: a scan would measure what the one before has left."""
    rig = rigs()
    if ties:
        rig.on_session(on_snapshots)
    used, was = [s.valid for s in rig.start.snapshots()], gains(rig.start, 4)
    assert used == [True] * 4 + [False] * 4
    rig.open()
    rig.scan(snapshots='all')
    level = rig.done('Measured')
    assert {seen[2] for seen in rig.meter.seen} == {0, 1, 2, 3} and sum(len(row['snapshots']) for row in level['rows']) == 4
    apply(rig, {0: {n: n / 2 for n in range(1, 5)}})
    rig.done('Not saved')
    assert gains(rig.preset, 4) == [value + (n + 1) / 2 for n, value in enumerate(was)]
    assert [s.valid for s in rig.preset.snapshots()] == used
    rig.ask('levelUndo')
    rig.done('Undone')
    assert gains(rig.preset, 4) == was and [s.valid for s in rig.preset.snapshots()] == used
    here = {'setlist': 0, 'preset': 0}                              # (one measured while it was on, and left since)
    rig.area._desk('levelApplyPlan', trims={'2': 1.0, '6': 2.0}, preset=here)
    assert gains(rig.preset, 2) == [was[0], was[1] + 1.0] and [s.valid for s in rig.preset.snapshots()] == used
    with pytest.raises(LevelRefused):
        rig.area._desk('levelApplyPlan', trims={'6': 2.0}, preset=here)


@pytest.mark.parametrize('turned', [False, True])
def test_the_undo_of_levels_gives_back_that_a_snapshot_was_never_used(rigs, turned):
    """Unless the player has put something into it since."""
    rig = rigs()
    snapshot = lambda: rig.preset.snapshots()[5]
    rig.session.ask(lambda: rig.session.snapshot(5))
    rig.until(lambda: rig.session.view.preset.current_snapshot == 5)
    rig.open()
    rig.scan(snapshots='all')
    rig.done('Measured')
    assert not snapshot().valid
    apply(rig, {0: {2: 1.5, 6: 2.0}})
    rig.done('Not saved')
    assert snapshot().valid
    if turned:
        rig.on_session(lambda p: edits.set_bypass(p, 3, not p.block(3).enabled))
    rig.ask('levelUndo')
    rig.done('Undone')
    assert snapshot().valid == turned and gains(rig.preset) == [0.0] * 8


def test_the_presets_are_numbered_as_the_player_chose(rigs):
    rig = rigs()
    placeword.follow({'presetNumbering': 'bank'})
    try:
        rig.open()
        rig.scan([0, 1], snapshots=1)
        rig.done('Measured')
        apply(rig, {0: {1: 1.0}, 1: {1: 2.0}})
        rig.done('Applied and saved 2')
    finally:
        placeword.follow({})
    told = {line['message']['data']['level']['progress'] for line in list(rig.lines)
            if line['type'] == 'post' and line['message'].get('kind') == 'status' and line['message']['data'].get('level')}
    assert any(words.startswith('Measuring 01B ') for words in told) and any(words.startswith('Applying to 01A ') for words in told)
    assert not [words for words in told if ' 000' in words or ' 001' in words]


def test_the_list_to_choose_from_follows_the_player_to_another_setlist(rigs):
    """The Floor gives the names some seconds after the load: until then the list is empty, never the last setlist's."""
    rig = rigs(timing=settling(1.0))
    rig.until(lambda: rig.session.view.names)
    rig.open()
    first = [[n, name] for n, name in enumerate(rig.session.view.names)]
    assert rig.level()['presets'] == first
    rig.fake.foot_preset(1, 3)
    rig.until(lambda: rig.session.view.place.setlist == 1 and rig.level()['presets'] == [])
    rig.until(lambda: rig.level()['presets'])
    assert rig.level()['presets'] == [[n, name] for n, name in enumerate(rig.session.view.names)] != first


def test_apply_to_several_saves_each_and_undo_too(rigs):
    rig = rigs()
    was = {at: gains(Preset.decode(stored.blob)) for at, stored in rig.stored.items()}
    rig.open()
    rig.scan([0, 1], snapshots=1)
    rig.done('Measured')
    assert rig.fake.presets == rig.stored
    apply(rig, {0: {1: 1.0}, 1: {1: 2.0}})
    rig.done('Applied and saved 2')
    now = {at: gains(Preset.decode(stored.blob)) for at, stored in rig.fake.presets.items()}
    assert (now[0, 0][0], now[0, 1][0]) == (was[0, 0][0] + 1.0, was[0, 1][0] + 2.0) and now[1, 3] == was[1, 3]
    assert now[0, 0][1:] == was[0, 0][1:]
    rig.ask('levelUndo')
    rig.done('Undone: 2')
    assert {at: gains(Preset.decode(stored.blob)) for at, stored in rig.fake.presets.items()} == was


# -- the player's own unsaved changes
def knob(preset):
    return preset.block(1).values[1]                    # (no pedal moves it)


def turned(rig, value=0.77):
    """A knob is turned on the page, and not saved."""
    rig.session.ask(lambda: rig.session.set_value(1, 1, value))
    rig.until(lambda: rig.session.view.changed and abs(knob(rig.preset) - value) < 1e-6)


def scanned(rigs, **more):
    rig = rigs(**more)
    for number, name in (2, 'Third'), (3, 'Fourth'):
        rig.fake.presets[0, number] = replace(rig.fake.presets[0, 1], name=name)
    rig.stored = dict(rig.fake.presets)
    rig.open()
    rig.scan([0, 1, 2], snapshots=1)
    rig.done('Measured')
    assert rig.session.view.place.number == 0 and rig.session.view.changed      # (so the Floor says, after a scan)
    return rig


def storage(rig):
    return {number: Preset.decode(stored.blob) for (setlist, number), stored in rig.fake.presets.items() if setlist == 0}


@pytest.mark.parametrize('changes', [{1: {1: 2.0}, 2: {1: 2.0}}, {0: {1: 1.0}, 1: {1: 2.0}}, {1: {1: 2.0}}], ids=['others', 'among', 'one other'])
def test_an_apply_over_others_waits_for_the_players_unsaved_changes(rigs, changes):
    rig = scanned(rigs)
    turned(rig)
    apply(rig, changes)
    rig.until(lambda: rig.status()['text'] == 'Save or undo your changes to this preset first.')
    time.sleep(0.2)
    assert not rig.level()['running'] and rig.fake.presets == rig.stored and abs(knob(rig.preset) - 0.77) < 1e-6
    rig.session.ask(rig.session.undo)
    rig.until(lambda: abs(knob(rig.preset) - knob(rig.start)) < 1e-6)
    apply(rig, changes)                                 # (undone: the Floor calls it changed all the same)
    rig.done('Applied and saved')
    assert rig.status()['text'].startswith('Applied and saved') and knob(storage(rig)[0]) == knob(rig.start)


def test_an_undo_over_others_waits_too(rigs):
    rig = scanned(rigs)
    apply(rig, {0: {1: 1.0}, 1: {1: 2.0}})
    rig.done('Applied and saved 2')
    rig.until(lambda: rig.session.view.place.number == 0 and not rig.session.view.changed)
    now = dict(rig.fake.presets)
    turned(rig)
    rig.ask('levelUndo')
    rig.until(lambda: rig.status()['text'] == 'Save or undo your changes to this preset first.')
    time.sleep(0.2)
    assert rig.fake.presets == now and abs(knob(rig.preset) - 0.77) < 1e-6 and rig.level()['undo']


def pedalled(rigs, value=(1, 0), scan=(0, 1, 2)):
    """Presets 1 and 2 as 0 (EXP 1 moves its block 1's first value), with this value on EXP 1 too."""
    rig = rigs()
    blob = edits_assign.set_controller(rig.start, *value, 1, 0.0, 1.0, label='made up').do(rig.start).encode()
    for number in (1, 2):
        rig.fake.presets[0, number] = replace(rig.fake.presets[0, 0], blob=blob)
    rig.stored = dict(rig.fake.presets)
    rig.open()
    rig.scan(scan, snapshots=1)
    rig.done('Measured')
    return rig


def applied(rig, changes={0: {1: 1.0}, 1: {1: 2.0}}):
    apply(rig, changes)
    rig.done(f'Applied and saved {len(changes)}')
    rig.until(lambda: rig.session.view.place.number == 0 and not rig.session.view.changed)
    return dict(rig.fake.presets)


def refused(rig, now):
    rig.until(lambda: rig.status()['text'] == 'Save or undo your changes to this preset first.')
    time.sleep(0.2)
    return rig.fake.presets == now and rig.session.view.place.number == 0


def saved(rig, value):
    turned(rig, value)
    rig.session.ask(lambda: rig.session.save((0, 0, rig.session.view.undo.loads)))
    rig.until(lambda: not rig.session.view.changed and not rig.session.unsaved)


def test_another_change_at_the_position_of_an_undone_one_is_seen(rigs):
    rig = scanned(rigs)
    applied(rig)
    saved(rig, 0.77)
    rig.scan([0], snapshots=1)
    rig.done('Measured')
    now = dict(rig.fake.presets)
    rig.session.ask(rig.session.undo)
    rig.until(lambda: abs(knob(rig.preset) - 0.77) > 1e-6)
    turned(rig, 0.22)
    rig.ask('levelUndo')
    assert refused(rig, now) and abs(knob(rig.preset) - 0.22) < 1e-6


def test_an_undo_and_another_change_while_it_runs_are_seen_too(rigs):
    rig = scanned(rigs)

    def named(name):
        rig.session.ask(lambda: rig.session.edit(edits_assign.name_snapshot(rig.session.view.preset, 5, name)))
    named('Old')
    rig.session.ask(lambda: rig.session.save((0, 0, rig.session.view.undo.loads)))
    rig.until(lambda: storage(rig)[0].snapshots()[5].name == 'Old' and not rig.session.view.changed and not rig.session.unsaved)
    now = dict(rig.fake.presets)

    def meanwhile():
        rig.session.ask(rig.session.undo)
        named('Mine')
    begin, rig.area._desk.begin = rig.area._desk.begin, lambda *given: (begin(*given), meanwhile())     # (before it, it is refused at once)
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    rig.done('Preset 000 was changed meanwhile')
    assert rig.fake.presets == now and rig.session.view.place.number == 0 and rig.preset.snapshots()[5].name == 'Mine'


def test_a_moved_pedal_is_no_change_of_the_players(rigs):
    rig = pedalled(rigs)
    rig.fake.foot_value(1, 0, 0.31)
    now = applied(rig)
    rig.fake.foot_value(1, 0, 0.62)
    rig.until(lambda: rig.session.view.changed)
    rig.ask('levelUndo')
    rig.done('Undone: 2')
    assert rig.fake.presets != now and {n: gains(p) for n, p in storage(rig).items() if n < 3} == {n: gains(rig.start) for n in range(3)}


@pytest.mark.parametrize('change', [
    lambda s: s.set_value(1, 0, 0.44),                                                          # (the pedal has not moved since)
    lambda s: s.edit(edits_assign.set_high(s.view.preset, 1, 0, 0.5)),
    lambda s: s.edit(edits_assign.set_controller(s.view.preset, 1, 0, 2, 0.0, 1.0, label='made up')),
    lambda s: s.edit(edits_assign.remove_controller(s.view.preset, 1, 0))], ids=['the value', 'its range', 'its pedal', 'no pedal'])
def test_what_the_player_does_to_a_value_on_a_pedal_is(rigs, change):
    rig = pedalled(rigs)
    now = applied(rig)
    rig.fake.foot_value(1, 0, 0.31)
    rig.until(lambda: rig.session.view.changed)
    rig.session.ask(lambda: change(rig.session))
    rig.session.ask(lambda: None)
    rig.ask('levelUndo')
    assert refused(rig, now)


def test_a_pan_that_a_pedal_moves_does_not_stop_an_apply(rigs):
    rig = pedalled(rigs, (OUT, 0), scan=(1, 2))
    pan = iter(range(10 ** 6))
    for name in ('levelApplyPlan', 'levelRecall', 'levelApplyEnd', 'levelSave'):
        real = getattr(rig.area._desk, '_' + name)
        setattr(rig.area._desk, '_' + name, lambda data, real=real: (rig.fake.foot_value(OUT, 0, next(pan) % 90 / 100), real(data))[1])
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    rig.done('Applied and saved 2')
    assert [gains(p)[0] - gains(rig.start)[0] for n, p in storage(rig).items() if n < 3] == [0, 2, 2]


def test_a_snapshot_chosen_at_the_unit_is_nothing_to_lose(rigs):
    rig = scanned(rigs)
    applied(rig)
    rig.fake.foot_snapshot(1)
    rig.until(lambda: rig.session.view.preset.current_snapshot == 1)
    rig.ask('levelUndo')
    rig.done('Undone: 2')
    assert {n: gains(p) for n, p in storage(rig).items()} == {n: gains(Preset.decode(rig.stored[0, n].blob)) for n in storage(rig)}


@pytest.mark.parametrize('foot', [lambda fake: fake.foot_value(1, 1, 0.625), lambda fake: fake.foot_value(OUT, 1, -3.0), lambda fake: fake.foot_bypass(3, True)],
                         ids=['a knob', 'a value the snapshots hold', 'a bypass'])
def test_a_change_in_the_snapshot_that_was_left_is_kept(rigs, foot):
    rig = rigs()
    rig.on_session(on_snapshots)
    rig.session.ask(lambda: rig.session.save((0, 0, rig.session.view.undo.loads)))
    rig.until(lambda: not rig.session.view.changed)
    rig.open()
    rig.scan([0, 1], snapshots=1)
    rig.done('Measured')
    now = applied(rig)
    foot(rig.fake)
    rig.fake.foot_snapshot(1)
    rig.until(lambda: rig.session.view.preset.current_snapshot == 1)
    left = rig.preset
    rig.ask('levelUndo')
    assert refused(rig, now) and rig.preset == left


def test_a_refusal_stays_when_the_page_hears_of_another_snapshot(rigs):
    rig = rigs()
    rig.open()
    rig.scan([0, 1], snapshots=1)
    rig.done('Measured')
    now = applied(rig)
    rig.fake.foot_value(1, 1, 0.625)
    rig.until(lambda: rig.session.view.changed)
    rig.ask('levelUndo')
    assert refused(rig, now)
    flow = rig.area._flow
    flow._update(current={**flow.view()['current'], 'snapshot': 3})     # (as its watcher does)
    assert rig.status()['text'] == 'Save or undo your changes to this preset first.'
    flow._update(message='Choose a standard, then Scan.')
    assert rig.status()['text'] == 'Choose a standard, then Scan.'


@pytest.mark.parametrize('way', ['undone', 'undone at the unit', 'another preset', 'saved', 'only said by an area'])
def test_a_refusal_goes_with_the_changes_it_was_for(rigs, way):
    rig, own = rigs(), []
    rig.open()
    rig.scan([0, 1], snapshots=1)
    rig.done('Measured')
    now, was = applied(rig), rig.preset.block(1).values[1]
    if way == 'only said by an area':                   # (a typed name)
        rig.session.hooks.unsaved.append(lambda: bool(own))
        own.append(1)
    else:
        rig.on_session(lambda p: edits.set_value(p, 1, 1, 0.625))
    rig.ask('levelUndo')
    assert refused(rig, now)
    if way == 'undone':
        rig.session.ask(rig.session.undo)
    elif way == 'undone at the unit':
        rig.fake.foot_value(1, 1, 0.75)
        rig.until(lambda: rig.preset == rig.session.view.preset)
        assert refused(rig, now)                        # (another change)
        rig.fake.foot_value(1, 1, was)
    elif way == 'another preset':
        rig.fake.foot_preset(0, 1)
    elif way == 'saved':
        rig.session.ask(lambda: rig.session.save((0, 0, rig.session.view.undo.loads)))
    else:
        own.clear()
        rig.session.refresh()
    rig.until(lambda: rig.status()['text'].startswith('Applied and saved'))


def test_an_apply_that_was_not_asked_about_changes_only_the_preset_it_names(rigs):
    rig = rigs()
    rig.open()
    rig.scan([0, 1], snapshots=1)
    rig.done('Measured')
    now = dict(rig.fake.presets)
    rig.fake.foot_preset(0, 1)
    rig.until(lambda: rig.session.view.place.number == 1)
    rig.ask('levelApply', json.dumps({'changes': {0: {1: 1.0}}, 'target': {}, 'here': 0}))
    rig.until(lambda: rig.status()['text'] == 'A different preset is loaded now; nothing was changed.')
    time.sleep(0.2)
    assert rig.fake.presets == now and rig.session.view.place.number == 1
    rig.ask('levelApply', json.dumps({'changes': {1: {1: 1.0}}, 'target': {}, 'here': 1}))
    rig.done('Applied')
    assert rig.fake.presets == now and rig.fake.edited  # (changed, not stored)


def test_what_is_the_same_on_another_snapshot(rigs):
    rig = rigs()
    preset = edits_assign.value_in_snapshot(on_snapshots(rig.start).do(rig.start), 1, OUT, 1, -2.0).do(on_snapshots(rig.start).do(rig.start))
    chosen = lambda p, n: Preset.decode(rig.fake.blobs.select_snapshot(p.encode(), n))           # noqa: E731
    put = lambda p, path, value: p.replace(path, node_of(value))                                # noqa: E731
    second = chosen(preset, 1)
    assert _same(preset, second) and _same(second, preset) and _same(preset, chosen(second, 0))
    changed = edits.set_value(preset, OUT, 1, -3.0).do(preset)
    assert not _same(preset, changed) and not _same(preset, chosen(changed, 1))
    assert _same(preset, chosen(changed, 1).replace((10, 10, 0), preset.node((10, 10, 0))))      # (the Floor lets the change go: nothing is left of it)
    for n in range(8):
        preset = put(preset, (10, 10, n, 5), 100.0 + n)
    preset = put(preset, (5, 16), 100.0)
    second = chosen(preset, 1)
    assert _same(preset, second) and _same(preset, put(second, (5, 16), 101.0))                 # (a tempo for the preset, or one for each snapshot)
    assert not _same(preset, put(second, (5, 16), 90.0)) and not _same(preset, put(preset, (5, 16), 101.0))


def test_an_apply_to_the_loaded_preset_alone_goes_on_with_unsaved_changes(rigs):
    rig = scanned(rigs)
    turned(rig)
    apply(rig, {0: {1: 1.5}})
    rig.done('Not saved')
    assert gains(rig.preset)[0] == gains(rig.start)[0] + 1.5 and abs(knob(rig.preset) - 0.77) < 1e-6 and rig.fake.presets == rig.stored
    rig.ask('levelUndo')
    rig.done('Undone')
    assert gains(rig.preset) == gains(rig.start) and abs(knob(rig.preset) - 0.77) < 1e-6


def on_command(rig, name, act):
    """act() once, just after the desk has done its command `name`."""
    desk, real, done = rig.area._desk, getattr(rig.area._desk, '_' + name), []

    def do(data):
        said = real(data)
        if not done:
            done.append(1)
            act()
        return said
    setattr(desk, '_' + name, do)


@pytest.mark.parametrize('undo', [False, True])
@pytest.mark.parametrize('when, saved', [('levelApplyPlan', 0), ('levelSave', 1)])
def test_a_knob_turned_at_the_unit_stops_it_and_stays(rigs, when, saved, undo):
    rig = scanned(rigs)
    changes = {1: {1: 2.0}, 2: {1: 2.0}}
    if undo:
        apply(rig, changes)
        rig.done('Applied and saved 2')
        rig.until(lambda: rig.session.view.place.number == 0 and not rig.session.view.changed)
    before = storage(rig)
    on_command(rig, 'levelUndoPlan' if undo and when == 'levelApplyPlan' else when, lambda: rig.fake.foot_value(1, 1, 0.625))
    rig.ask('levelUndo') if undo else apply(rig, changes)
    message = rig.done('was changed meanwhile')['message']
    first = 2 if undo else 1                            # (an Undo goes from the last one back)
    assert f'Preset {first:03d} was changed' in message and message in rig.status()['text']
    assert (f'1 of 2 presets {"have their old levels back" if undo else "are changed and saved"}' if saved else 'No preset was saved') in message
    assert ('not saved' in message) is not bool(saved)
    time.sleep(0.2)
    assert rig.session.view.place.number == first and knob(rig.preset) == 0.625
    now = storage(rig)
    assert [n for n in now if now[n] != before[n]] == [first] * saved and all(knob(now[n]) == knob(before[n]) for n in now)
    assert rig.level()['undo'] or not (undo or saved)


@pytest.mark.parametrize('when, saved', [('levelApplyPlan', 0), ('levelSave', 1)])
def test_another_preset_chosen_by_foot_stops_it_and_stays(rigs, when, saved):
    rig = scanned(rigs)
    before = storage(rig)
    on_command(rig, when, lambda: rig.fake.foot_preset(0, 3))
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    message = rig.done('Another preset was chosen')['message']
    assert ('1 of 2 presets are changed and saved' if saved else 'No preset was saved') in message
    time.sleep(0.3)
    now = storage(rig)
    assert rig.session.view.place.number == 3 and [n for n in now if now[n] != before[n]] == [1] * saved
    if saved:                                           # (what is saved can be undone)
        rig.ask('levelUndo')
        rig.done('Undone: 1')
        assert {n: gains(p) for n, p in storage(rig).items()} == {n: gains(p) for n, p in before.items()}


@pytest.mark.parametrize('foot, words', [(lambda fake: fake.foot_value(1, 1, 0.625), 'was changed meanwhile'), (lambda fake: fake.foot_preset(0, 3), 'Another preset')])
def test_what_is_done_at_the_unit_while_the_floor_lets_a_store_wait(rigs, foot, words):
    rig = scanned(rigs, timing=settling(1.0))
    on_command(rig, 'levelApplyPlan', lambda: threading.Timer(0.5, foot, [rig.fake]).start())
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    rig.done(words)
    assert rig.fake.presets == rig.stored
    rig.until(lambda: knob(rig.preset) == 0.625 or rig.session.view.place.number == 3)


def test_an_apply_can_be_stopped_between_two_presets(rigs):
    rig = scanned(rigs)
    assert rig.level()['stops'] is True
    on_command(rig, 'levelApplyPlan', lambda: rig.area._flow.cancel())
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    assert 'Cancelled after 1 of 2' in rig.done('Cancelled')['message']
    assert [n for n, preset in storage(rig).items() if gains(preset) != gains(Preset.decode(rig.stored[0, n].blob))] == [1]
    assert rig.level()['undo']['presets'] == [1]


@pytest.mark.parametrize('undo', [False, True])
@pytest.mark.parametrize('when', ['before the save', 'in the save, stored', 'in the save, not stored', 'before the save, and restarted'])
def test_a_connection_lost_in_an_apply_does_not_let_it_be_made_twice(rigs, when, undo):
    rig = scanned(rigs)
    changes = {1: {1: 2.0}, 2: {1: 2.0}}
    if undo:
        applied(rig, changes)
    was, lost = {n: gains(p)[0] for n, p in storage(rig).items()}, []

    def lose():
        if not lost:
            lost.append(1)
            rig.fake.lose_link(away=0.3)
            if 'restarted' in when:
                rig.fake.buffer = rig.fake.presets[0, number].blob
    number = 2 if undo else 1                           # (an Undo goes from the last one back)
    if when.startswith('before'):
        on_command(rig, 'levelUndoPlan' if undo else 'levelApplyPlan', lose)
    else:
        real = rig.session.client.store_edit_buffer

        def store(*given):
            if 'not' not in when:
                real(*given)
            lose()
            raise LinkLost('the cable was pulled')
        rig.session.client.store_edit_buffer = store
    rig.ask('levelUndo') if undo else apply(rig, changes)
    level = rig.done('was lost while the Level of preset')
    word = 'old' if undo else 'new'
    # (on a slow machine the cable can be out before the Floor has taken the change: what is said is what it holds)
    taken = gains(Preset.decode(rig.fake.buffer))[0] == was[number] + (-2.0 if undo else 2.0)
    assert {'before the save': f'Its {word} Level is in it, not saved.' if taken else 'The change is not in it.', 'in the save, stored': f'Its {word} Level is saved.',
            'in the save, not stored': f'Its {word} Level is in it, not saved.', 'before the save, and restarted': 'The change is not in it.'}[when] in level['message']
    assert f'preset {number:03d}' in level['message'] and level['message'] == rig.status()['text']
    assert sorted(row['preset'] for row in level['rows']) == [n for n in (0, 1, 2) if n != number]
    stored = when == 'in the save, stored'
    assert gains(storage(rig)[number])[0] == was[number] + (-2.0 if undo else 2.0) * stored
    apply(rig, {number: {1: 2.0}})
    rig.until(lambda: 'has not been measured' in rig.status()['text'])
    if stored and not undo:                             # (Undo knows that the Floor has it)
        rig.session.client.store_edit_buffer = real
        rig.ask('levelUndo')
        rig.done('Undone: 1 preset(s)')
        assert gains(storage(rig)[number])[0] == was[number]


@pytest.mark.parametrize('stored', [False, True])
def test_a_connection_lost_while_the_page_closes_is_told_too(rigs, stored):
    rig = scanned(rigs)
    real, gone = rig.session.client.store_edit_buffer, []

    def store(*given):
        if stored:
            real(*given)
        gone.append(rig.ask('close'))
        rig.until(lambda: rig.area._page == '')
        rig.fake.lose_link(away=0.3)
        raise LinkLost('the cable was pulled')
    rig.session.client.store_edit_buffer = store
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    words = 'Its new Level is ' + ('saved.' if stored else 'in it, not saved.')

    def said():
        return [line['message']['text'] for line in rig.lines if line['type'] == 'post' and line['message']['type'] == 'notice']
    rig.until(lambda: any(words in text for text in said()))
    assert len(gone) == 1


def test_an_apply_asked_for_while_the_floor_is_away_keeps_the_word_on_the_last_one(rigs):
    rig = scanned(rigs)
    lost = []
    on_command(rig, 'levelApplyPlan', lambda: (lost.append(1), rig.fake.lose_link(away=1.5)))
    apply(rig, {1: {1: 2.0}, 2: {1: 2.0}})
    rig.until(lambda: lost and not rig.session.view.connected)
    rig.until(lambda: not rig.level().get('running'))
    apply(rig, {2: {1: 2.0}})
    rig.done('was lost while the Level of preset 001')


def test_a_scan_loads_others_as_the_page_has_warned(rigs):
    rig = scanned(rigs)
    turned(rig)
    rig.scan([0, 1], snapshots=1)
    rig.done('Measured')


def test_a_save_that_does_not_hold_is_told(rigs, monkeypatch):
    rig = rigs()
    monkeypatch.setattr(rig.session, 'save', lambda seen: None)
    desk = rig.area._desk
    desk._on_worker(lambda: rig.session.edit(on_snapshots(rig.session.view.preset)))
    with pytest.raises(Exception, match='did not store'):
        desk('levelSave', preset={'setlist': 0, 'preset': 0})


# -- versions
class Job:
    made = []

    def __init__(self, *given):
        self.given, self.tell, self.cancelled = given, next(each for each in given if callable(each)), False
        Job.made.append(self)

    def cancel(self):
        self.cancelled = True


class Player:
    def __init__(self):
        self.played = []

    def play(self, path):
        self.played.append(Path(path).stem)

    def stop(self):
        self.played.append(None)


@pytest.fixture
def versions(rigs, monkeypatch, tmp_path):
    Job.made, player = [], Player()
    monkeypatch.setattr(nam_tools, 'view', lambda converter: {'ready': True, 'removable': False})
    monkeypatch.setattr(nam_ab, 'RENDERS', tmp_path / 'renders')
    monkeypatch.setattr(nam_ab, 'pick_source', lambda *a, **k: {'path': str(tmp_path / 'take.wav'), 'name': 'Made Up', 'start': 0.0, 'seconds': None, 'peak': None})
    rig = rigs(jobs={'make': Job, 'render': Job, 'tools': Job}, player=player)
    rig.player, rig.one = player, add(rig.library, 1)
    rig.ask('open', page='library')
    rig.until(lambda: rig.status().get('can_optimize'))
    return rig


def make(rig):
    before = len(Job.made)
    rig.ask('optimize', rig.one, key='light16')
    rig.until(lambda: len(Job.made) > before)
    job = Job.made[-1]
    job.given[2].write_text(json.dumps({'architecture': 'WaveNet', 'weights': [2.0], 'config': {}}))
    return job


@pytest.mark.parametrize('seen, words', [({'floorStoreSeen': True}, 'Put on Floor as Lite (IR slot)'), ({}, 'Load on Floor')])
def test_a_ticked_version_is_spoken_of_as_on_the_last_floor(tmp_path, seen, words):
    said, library = [], Library(tmp_path)
    area_levels.Versions(library, lambda: None, said.append, None, settings=seen)._default(add(library, 1), 'original')
    assert said[0].startswith(words)


def test_a_version_is_made_kept_heard_and_removed(versions):
    rig = versions
    job = make(rig)
    job.tell({'step': 5, 'steps': 3000})
    rig.until(lambda: rig.status()['optimize']['step'] == 5 and rig.status()['busy'])
    job.tell({'done': True, 'after': 0.001})
    rig.until(lambda: 'is ready: it sounds the same' in rig.status()['text'])
    assert list(rig.library.entries()[rig.one]['versions']) == ['light16'] and not rig.status()['busy']
    rig.until(lambda: not job.given[2].parent.exists())
    rig.ask('versionDefault', rig.one, key='light16')
    rig.until(lambda: rig.library.default_version(rig.one) == 'light16')
    rig.ask('listen', rig.one, key='original')
    rig.until(lambda: len(Job.made) == 2)
    Job.made[1].tell({'done': True, 'match': {'key': 'k'}})
    rig.until(lambda: rig.status()['listen'] and rig.status()['listen']['playing'] == 'original')
    rig.ask('listenStop')
    rig.until(lambda: rig.status()['listen']['playing'] is None)
    assert rig.player.played == ['original', None]
    rig.ask('versionRemove', rig.one, key='light16')
    rig.until(lambda: not rig.library.entries()[rig.one].get('versions'))


def test_hearing_a_version_asks_for_a_recording_only_where_one_can_be_made(tmp_path, monkeypatch):
    monkeypatch.setattr(nam_ab, 'pick_source', lambda *a, **k: None)
    library, said = Library(tmp_path), []
    monkeypatch.setattr(library, 'entries', lambda: {'one': {'canTrain': True, 'versions': {'light16': {}}}})
    for records in (True, False):
        versions = area_levels.Versions(library, lambda: None, said.append, None, records=records)
        monkeypatch.setattr(versions, '_ready_for', lambda *asked: True)
        versions._listen('one', 'light16')
    assert 'record yours on the Levels page' in said[0] and 'record' not in said[1] and all('input file in Downloads' in words for words in said)


def test_a_version_that_fails_and_one_that_is_cancelled(versions):
    rig = versions
    make(rig).tell({'error': 'No luck.'})
    rig.until(lambda: 'No luck.' in rig.status()['text'])
    job = make(rig)
    rig.ask('optimizeCancel')
    rig.until(lambda: Job.made[-1].cancelled)
    job.tell({'error': 'Cancelled.', 'cancelled': True})
    assert not rig.library.entries()[rig.one].get('versions')


def test_the_training_tools_are_asked_for_first(versions, monkeypatch):
    rig, ready = versions, []
    monkeypatch.setattr(nam_tools, 'view', lambda converter: {'ready': bool(ready), 'removable': False})
    rig.ask('optimize', rig.one, key='light16')
    rig.until(lambda: (rig.status()['tools'].get('ask') or {}).get('id') == rig.one)
    assert not Job.made                                 # (nothing is downloaded unasked)
    rig.ask('toolsDownload')
    rig.until(lambda: Job.made)
    ready.append(True)
    Job.made[0].tell({'done': True})
    rig.until(lambda: len(Job.made) == 2)               # (then what was asked for)


def test_what_is_missing_is_said_in_plain_words(versions, monkeypatch):
    """The modules' own words tell of a setup, a .venv and variables: nothing of it is on a PC that has only this program."""
    rig = versions
    monkeypatch.setattr(others, 'borrowed', None)

    def said(tell, words):
        tell()
        rig.until(lambda: words in rig.status()['text'])
    for words in (others.BROKEN, others.THEIRS):
        said(lambda: make(rig).tell({'error': versionjob.MISSING, 'reason': versionjob.NO_PYTHON}), words)
        assert rig.status()['optimize']['error'] == words
        monkeypatch.setattr(others, 'borrowed', 'theirs')
        monkeypatch.setenv(others.TRAIN_PYTHON, 'theirs')
    for error, words in (('No matching distribution found for torch', others.TOO_NEW), (None, others.GIT)):
        job = SimpleNamespace(cancelled=False, run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
        if error is None:
            with pytest.raises(RuntimeError) as raised:
                nam_tools.ToolsJob.call(job, ['git'])
        text = nam_tools.explain(error) if error else str(raised.value)
        before = len(Job.made)
        rig.ask('toolsDownload')
        rig.until(lambda before=before: len(Job.made) > before)
        said(lambda text=text: Job.made[-1].tell({'running': False, 'error': text, 'text': text}), words)
        assert rig.status()['tools']['text'] == words


def test_the_library_is_told_which_number_the_selected_block_plays(versions):
    symbols = {floor_firmware.NAM_ID: 'HD2_AmpNAMLite', floor_firmware.FULL_ID: 'HD2_AmpNAMA2Full'}
    view = versions.session.view
    for model, number in ((floor_firmware.NAM_ID, 4), (floor_firmware.NAM_ID, 2), (floor_firmware.FULL_ID, 3)):
        blocks = [SimpleNamespace(grid=5, model=model, values=[number, 0.5]), SimpleNamespace(grid=6, model=1, values=[7])]
        versions.area.seen(replace(view, selected=5, preset=SimpleNamespace(blocks=lambda blocks=blocks: blocks)))
        assert (versions.status()['block_model'], versions.status()['block_slot']) == (symbols[model], number)
    told = len(versions.lines)
    versions.area.seen(replace(view, selected=5, preset=SimpleNamespace(blocks=lambda: blocks)))
    assert len(versions.lines) == told                      # (nothing new: nothing said)
    versions.area.seen(replace(view, selected=6, preset=SimpleNamespace(blocks=lambda: blocks)))
    assert versions.status()['block_slot'] is None


def test_what_is_not_here_is_said(versions):
    versions.ask('use', versions.one)
    versions.until(lambda: versions.status()['text'] == area_levels.NOT_HERE)


def test_the_page_can_go_on_as_soon_as_a_job_is_over(rigs, monkeypatch):
    """The job's last word is said by its own thread, which still runs then: the page's buttons must not wait for another word."""
    rig = rigs()
    flow_run = area_levels.module('nam_level_flow').LevelFlow._run

    def lingers(self, *given):
        flow_run(self, *given)
        time.sleep(0.3)
    monkeypatch.setattr(area_levels.module('nam_level_flow').LevelFlow, '_run', lingers)
    rig.open()
    rig.scan()
    rig.until(lambda: rig.level().get('running') == 'scan' and rig.status()['busy'])
    rig.done('')
    assert not rig.status()['busy']


def test_guitars_are_copied_once(tmp_path, monkeypatch):
    theirs, own = tmp_path / 'theirs', tmp_path / 'own'
    theirs.mkdir()
    (theirs / 'a.wav').write_bytes(b'RIFF')
    nam_level.save_guitars({'guitars': [{'id': 'g', 'name': 'A', 'peak': -9.0, 'file': str(theirs / 'a.wav')}], 'last': 'g'}, theirs / 'level-guitars.json')
    before = (theirs / 'level-guitars.json').read_bytes()
    monkeypatch.setattr(nam_level, 'GUITARS_FILE', own / 'level-guitars.json')
    monkeypatch.setattr(nam_level, 'save_guitars', lambda data, save=nam_level.save_guitars: save(data, own / 'level-guitars.json'))
    for _ in range(2):
        area_levels.bring_guitars(theirs, own)
    [guitar] = nam_level.load_guitars(own / 'level-guitars.json')['guitars']
    assert Path(guitar['file']) == own / 'level-guitars' / 'a.wav' and (theirs / 'level-guitars.json').read_bytes() == before


@pytest.mark.parametrize('ties', [False, True])
def test_the_live_script(rigs, ties, monkeypatch, capsys):
    """live/levels1.py on FakeFloor: what it does without sound."""
    import sys
    from types import SimpleNamespace
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'live'))
    import levels1
    rig = rigs()
    if ties:                                            # (the stored preset has it)
        rig.on_session(on_snapshots)
        rig.session.ask(lambda: rig.session.save((0, 0, rig.session.view.undo.loads)))
        rig.until(lambda: rig.fake.presets != rig.stored)
    stored = dict(rig.fake.presets)
    rig.end()
    area = LevelsArea(rig.library, lambda: None, flow=rig.flow, system='win32')
    good = levels1.run(rig.fake.transport(), Shown(), [area], SimpleNamespace(scan=False, save=(0, 1), slots=False), wait=5)
    said = capsys.readouterr().out
    assert good and 'FAIL' not in said, said
    assert {at: gains(Preset.decode(s.blob)) for at, s in rig.fake.presets.items()} == {at: gains(Preset.decode(s.blob)) for at, s in stored.items()}
    sys.modules.pop('levels1')


def test_a_save_while_a_scan_plays_does_not_store_its_routing(rigs):
    rig = rigs()
    rig.pages.handle({'type': 'ready', 'page': 'workbench'})
    saved = []

    def save():
        place = rig.session.view.place
        done = threading.Event()

        def job():
            saved.append(rig.session.save((place.setlist, place.number, rig.session.view.undo.loads)))
            done.set()
        rig.session.ask(job)
        done.wait(3)
    rig.meter.on_measure = save
    rig.open()
    rig.scan(snapshots=1)
    rig.done('Measured')
    assert saved and Preset.decode(rig.fake.presets[0, 0].blob).routing() == rig.start.routing()
    rig.meter.on_measure = lambda: None
    save()
    assert saved[-1] is True                            # (afterwards it is stored)


def test_the_library_page_says_why_no_capture_goes_onto_the_block(tmp_path):
    put = SimpleNamespace(asked=[], why='No block.')
    put.status = lambda: {'can_install': not put.why, 'can_audition': False, 'why': {'install': put.why, 'audition': 'Not here.'}}
    put.asks = {'use': lambda identity: (put.asked.append(identity), put.say('On the block.'))}
    rig = Rig(tmp_path, put=put)
    try:
        rig.ask('open')
        rig.until(lambda: rig.status().get('why') == {'install': 'No block.', 'audition': 'Not here.'} and not rig.status()['can_install'])
        put.why = ''
        rig.area.looked()
        rig.until(lambda: rig.status()['can_install'])
        identity = add(rig.library, 1)
        rig.ask('use', identity)
        rig.until(lambda: put.asked == [identity] and rig.status()['text'] == 'On the block.')
        rig.ask('pick', identity)
        rig.until(lambda: 'Not in this editor' in rig.status()['text'])
    finally:
        rig.end()


def test_a_default_whose_file_is_gone_is_refused_and_said(versions):
    rig = versions
    make(rig).tell({'done': True, 'after': 0.001})
    rig.until(lambda: 'is ready' in rig.status()['text'])
    rig.library.version_path(rig.one, 'light16').unlink()
    rig.ask('versionDefault', rig.one, key='light16')
    rig.until(lambda: "That version's file is gone" in rig.status()['text'])
    assert rig.library.default_version(rig.one) == 'original'
