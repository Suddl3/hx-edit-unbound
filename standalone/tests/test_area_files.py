"""HX Edit's files through the host: out of a FakeFloor and onto it. The Floor of these tests rewrites what it stores, as the real one."""
import json
import os
import shutil
import sys
import threading

import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FakeFloor, PresetBlobs
from fakefloor.floor import StoredPreset
from hxhost import edits, favfile, hxbackup, hxfiles, irfile, restore, wire
from hxhost.area_files import FilesArea
from hxhost.area_places import KEPT
from hxhost.errors import LinkLost
from hxhost.floorbackup import try_place, write_file
from hxhost.floorjobs import FloorJobs
from hxhost.kept import Kept
from hxhost.preset import Preset, leaf
from hxhost.protocol import Ed, K, Lib, Service
from hxhost.userdefaults import UserDefaults
import preset_samples as S
from settings_rig import Unbound
import tone_models

ROOM, HALL = (bytes([n]) * irfile.BYTES for n in (1, 2))
BLOB = S.blob(tone_models.sections())


def tuned(value):
    """The sample with another first knob."""
    preset = Preset.decode(BLOB)
    return edits.set_value(preset, 1, 0, value).do(preset).encode()


def as_stored(blob):
    """Other bytes, the same preset: another block was selected last, and a lamp's colour."""
    return Preset.decode(blob).replace((6, 98), leaf(3)).encode()


class Rig(Unbound):
    def __init__(self, folder):
        tools = PresetBlobs()
        fake = FakeFloor(tools, {(s, n): StoredPreset(f'Made {s}-{n}', tuned(0.1 * (n + 1))) for s in (0, 1) for n in (0, 1, 2)}, tools.blank(BLOB))
        fake.stores = as_stored
        fake.irs, fake.ir_samples = {0: ('Room', irfile.digest(ROOM)), 4: ('Hall', irfile.digest(HALL))}, {0: ROOM, 4: HALL}
        self.folder, self.stored, self.dialogs, self.buttons = folder, 0, [], []
        self.lock = threading.Lock()
        super().__init__(folder / 'data', fake)

    def more_areas(self, transport):
        self.jobs, self.kept = FloorJobs(transport), self.folder / 'kept'
        self.files = FilesArea(self.jobs, tone_models.catalog(), self.facts, self.folder / 'data', Kept(self.kept), self._stored, UserDefaults(self.choices))
        return [self.files]

    def _stored(self):
        self.stored += 1

    def stop(self):
        """Stop from the menu, and it has arrived: the host reads its lines on a thread of its own."""
        self.ask('filesStop')
        self.until(self.files._stop.is_set, 60)

    def pick(self, kind, *paths, buttons=(), **more):
        """The user picks files, then presses these buttons; waits for the job's end. Returns what the pages were told."""
        before = len(self.posts('notice'))
        self.ask('chosen', {'kind': kind, 'id': None, 'paths': [str(path) for path in paths], **more})
        return self.answers(before, buttons)

    def answers(self, before, buttons):
        for button in buttons:
            asks = self.until(lambda: [line for line in list(self.out.lines) if line['type'] == 'ask'][len(self.dialogs):])
            self.dialogs.append(asks[0])
            self.ask('chosen', {'kind': 'answer', 'id': asks[0]['id'], 'button': button})
        self.until(lambda: len(self.posts('notice')) > before and not self.files._running.locked(), 10)
        return [post['text'] for post in self.posts('notice')[before:]]

    def held(self, *place):
        stored = self.fake.presets[place]
        return stored.name, round(Preset.decode(stored.blob).block(1).values[0], 3)

    def written(self):
        return [p for _, cmd, p in self.fake.requests if cmd in (Lib.WRITE_PRESET, Lib.IR_WRITE, Lib.IR_CLEAR, Lib.RENAME_PRESET)]


@pytest.fixture
def rig(tmp_path):
    rig = Rig(tmp_path)
    yield rig
    rig.end()


def file_of(name, value):
    return hxfiles.FilePreset.of(name, tuned(value), tone_models.catalog())


def setlist_of(name, *presets):
    return hxfiles.FileSetlist(name, presets + (None,) * (128 - len(presets)))


def hlx(rig, name, value):
    path = rig.folder / f'{name}.hlx'
    path.write_bytes(hxfiles.write_preset(file_of(name, value)))
    return path


@pytest.mark.parametrize('kind', ['importPresets', 'importSetlist', 'importBundle', 'restoreBackup'])
def test_a_file_that_is_gone_is_told_in_plain_words(rig, kind):
    said = rig.pick(kind, rig.folder / 'gone.hlx')[-1]
    assert 'the file or its folder is not there any more.' in said and 'Errno' not in said and str(rig.folder) not in said


# ------------------------------------------------------------------------------------------------- out of the Floor

def test_the_loaded_preset_goes_out_with_its_changes(rig):
    rig.fake.foot_value(1, 0, 0.9)
    rig.until(lambda: rig.files.session.view.changed)
    path = rig.folder / 'p.hlx'
    assert rig.pick('exportPreset', path) == ['Exported to p.hlx']
    preset = hxfiles.read_preset(path.read_bytes())
    assert (preset.name, round(preset.tone['dsp0']['block0']['Drive'], 3)) == ('Made 0-0', 0.9)
    assert rig.written() == []


def test_a_setlist_a_bundle_and_a_backup_go_out_and_nothing_is_written(rig):
    setlist, bundle, backup = (rig.folder / name for name in ('s.hls', 'b.hlb', 'f.hxb'))
    assert rig.pick('exportSetlist', setlist)[-1] == '3 presets exported to s.hls.'
    assert rig.pick('exportBundle', bundle)[-1] == '6 presets exported to b.hlb.'
    assert 'Backup made: 6 presets, 2 IRs' in rig.pick('backup', backup)[-1]
    lists = hxfiles.read_bundle(bundle.read_bytes())
    found = hxbackup.read(backup.read_bytes())
    assert [s.name for s in lists] == ['ONE', 'TWO', 'THREE'] and lists[0] == hxfiles.read_setlist(setlist.read_bytes())
    assert list(found.setlists[:3]) == lists and found.irs == {0: ('Room', ROOM), 4: ('Hall', HALL)}
    assert found.settings['System']['SnapshotEdits'] == 0 and found.favourites[0]['meta']['name'] == 'Fav'
    assert [one.name for one in favfile.read(hxbackup.write(found), tone_models.catalog())] == ['Fav']
    assert rig.written() == [] and rig.dialogs == []


def places(*spots):
    return [{'setlist': setlist, 'number': number} for setlist, number in spots]


def test_any_preset_goes_out_as_it_is_stored(rig):
    rig.fake.foot_value(1, 0, 0.9)
    rig.until(lambda: rig.files.session.view.changed)
    path = rig.folder / 'p.hlx'
    assert rig.pick('exportStored', path, places=places((1, 2))) == ['1 preset exported to p.hlx.']
    assert hxfiles.read_preset(path.read_bytes()).name == 'Made 1-2'
    assert 'without the changes that are not saved' in rig.pick('exportStored', path, places=places((0, 0)))[-1]
    assert round(hxfiles.read_preset(path.read_bytes()).tone['dsp0']['block0']['Drive'], 3) == 0.1 and rig.written() == []


def test_several_presets_go_into_a_folder_and_no_file_there_is_replaced(rig):
    folder = rig.folder / 'out'
    folder.mkdir()
    for _ in range(2):
        said = rig.pick('exportSeveral', folder, places=places((0, 1), (0, 2), (0, 77)))[-1]
        assert said == '2 presets exported to out. 1 place is empty.'
    assert sorted(path.name for path in folder.iterdir()) == ['001 Made 0-1 2.hlx', '001 Made 0-1.hlx', '002 Made 0-2 2.hlx', '002 Made 0-2.hlx']
    assert rig.pick('exportSeveral', folder, places=places((0, 90)))[-1] == 'Nothing was exported. 1 place is empty.'


def test_what_cannot_be_read_is_named(rig):
    rig.fake.presets[0, 1] = StoredPreset('Bad', S.blob({**tone_models.sections(), 0: S.chain({1: S.block(999, 0.5)})}))
    said = rig.pick('exportSetlist', rig.folder / 's.hls')[-1]
    assert '2 presets exported' in said and 'ONE 001' in said


@pytest.mark.parametrize('blank', [False, True])
@pytest.mark.parametrize('kind, name', [('exportSetlist', 's.hls'), ('backup', 'f.hxb')])
def test_a_named_preset_that_reads_as_empty_or_blank_is_told_as_missing(rig, kind, name, blank):
    right = rig.fake._read_stored
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, lambda p: (S.tiny(rig.fake.blank) if blank else None) if (p[K.SETLIST], p[K.PRESET]) == (0, 1) else right(p))
    said = rig.pick(kind, rig.folder / name)[-1]
    assert 'could not be read' in said and 'ONE 001' in said


def test_the_files_of_a_backup(rig):
    rig.pick('backup', rig.folder / 'f.hxb')
    for name in ('f', 'f 2'):
        rig.pick('extractBackup', rig.folder / 'f.hxb', rig.folder)
        out = rig.folder / name
        assert hxfiles.read_preset((out / '1 ONE' / '001 Made 0-1.hlx').read_bytes()).name == 'Made 0-1'
        assert hxfiles.read_setlist((out / '2 TWO.hls').read_bytes()).name == 'TWO'
        assert (out / 'IRs' / '005 Hall.wav').read_bytes() == irfile.wav_from_ir(HALL, 'Hall')
        [favourite] = (out / 'Favourites').iterdir()
        assert favourite.name == '001 Fav.fav' and favfile.read(favourite.read_bytes(), tone_models.catalog())[0].favourite


# ------------------------------------------------------------------------------------------------- presets onto the Floor

def test_presets_go_where_the_user_says(rig):
    files = [hlx(rig, 'New A', 0.7), hlx(rig, 'New B', 0.8)]
    said = rig.pick('importPresets', *files, buttons=[0])
    box = rig.dialogs[0]
    assert box['buttons'] == ['Replace 000-001', 'Use the empty places 003-004', 'Cancel'] and box['cancel'] == 2
    assert 'ONE 000: New A takes the place of Made 0-0' in box['detail']
    assert said[-1] == '2 of 2 presets imported: ONE 000-001.' and rig.stored == 1
    assert [rig.held(0, n) for n in range(3)] == [('New A', 0.7), ('New B', 0.8), ('Made 0-2', 0.3)]
    rig.until(lambda: rig.state()['preset']['name'] == 'New A')          # (it was the loaded one: loaded again)
    rig.pick('importPresets', files[0], buttons=[1])
    assert rig.held(0, 3) == ('New A', 0.7)


def test_presets_go_to_the_place_that_is_picked(rig):
    files = [hlx(rig, 'New A', 0.7), hlx(rig, 'New B', 0.8)]
    said = rig.pick('importPresets', *files, buttons=[0], to={'setlist': 1, 'number': 2})
    assert rig.dialogs[0]['buttons'] == ['Replace 002-003', 'Cancel'] and 'TWO 002: New A takes the place of Made 1-2' in rig.dialogs[0]['detail']
    assert said[-1] == '2 of 2 presets imported: TWO 002-003.' and [rig.held(1, n)[0] for n in (1, 2, 3)] == ['Made 1-1', 'New A', 'New B']
    listed = [post for post in rig.posts('places') if post['what'] == 'names'][-1]
    assert listed['setlist'] == 1 and listed['names'][1:4] == ['Made 1-1', 'New A', 'New B'] and len(listed['names']) == 128
    assert rig.pick('importPresets', files[0], buttons=[1], to={'setlist': 1, 'number': 50})[-1] == 'Stopped.'
    assert rig.dialogs[1]['buttons'] == ['Import to 050', 'Cancel']
    assert 'do not fit from TWO 127 on' in rig.pick('importPresets', *files, to={'setlist': 1, 'number': 127})[-1]


def of_a_stomp(value):
    chain = {'inputA': {'@input': 1}, 'outputA': {'@output': 1}, 'block0': {'@model': 'SYN_Tone', '@path': 0, '@position': 0, 'Drive': value}}
    switch = {'@fs_index': 1, '@fs_label': 'Tone', '@fs_enabled': True}
    return hxfiles.FilePreset('Small', {'dsp0': chain, 'dsp1': {}, 'global': {'@topology0': 'A'}, 'footswitch': {'dsp0': {'block0': switch}}}, device=2162694)


def test_another_devices_preset_is_told_with_what_was_changed(rig):
    path = rig.folder / 's.hlx'
    path.write_bytes(hxfiles.text_of({'schema': 'L6Preset', 'data': {**of_a_stomp(0.7).entry(), 'device': 2162694}}))
    assert rig.pick('importPresets', path, buttons=[0])[-1] == '1 of 1 preset imported: ONE 000.'
    assert 's.hlx: made on an HX Stomp; changed: footswitch 1 is now footswitch 8.' in rig.dialogs[0]['detail'].splitlines()
    assert rig.held(0, 0) == ('Small', 0.7)


def test_presets_of_a_pod_go_and_of_unknown_devices_are_refused_in_words(rig):
    pod, other = rig.folder / 'a.PGP', rig.folder / 'b.hlx'
    pod.write_bytes(b'anything')
    other.write_bytes(hxfiles.text_of({'schema': 'L6Preset', 'data': {**of_a_stomp(0.7).entry(), 'device': 77}}))
    said = rig.pick('importPresets', pod, other)[-1]
    assert said == ('A.PGP is left out: it is a preset of a POD Go, which cannot be brought to a Helix Floor. '
                    'b.hlx is left out: it is a preset of a device this program does not know (number 77), not of a Helix Floor.')
    assert rig.dialogs == [] and rig.written() == []


def test_cancel_and_an_unknown_answer_write_nothing(rig):
    path = hlx(rig, 'New', 0.7)
    for button in (2, 7, None, 'x'):
        assert rig.pick('importPresets', path, buttons=[button])[-1] == 'Stopped.'
    assert rig.written() == []


def test_unsaved_changes_are_kept(rig):
    rig.fake.foot_value(1, 0, 0.9)
    rig.until(lambda: rig.files.session.view.changed)
    rig.pick('importPresets', hlx(rig, 'New', 0.7), buttons=[0])
    rig.until(lambda: any('not saved are still here' in post['text'] for post in rig.posts('notice')))
    assert rig.fake.edited and rig.held(0, 0) == ('New', 0.7)


def test_a_place_changed_behind_the_question_is_left(rig):
    path = hlx(rig, 'New', 0.7)
    rig.ask('chosen', {'kind': 'importPresets', 'paths': [str(path)]})
    asked = rig.until(lambda: [line for line in rig.out.lines if line['type'] == 'ask'])
    rig.fake.presets[0, 0] = StoredPreset('Other', tuned(0.55))
    rig.ask('chosen', {'kind': 'answer', 'id': asked[0]['id'], 'button': 0})
    rig.until(lambda: any('changed in the meantime' in post['text'] for post in rig.posts('notice')))
    assert rig.held(0, 0) == ('Other', 0.55) and rig.written() == []


def test_a_place_that_reads_back_otherwise_is_told(rig):
    rig.fake.stores = lambda blob: tuned(0.2)
    said = rig.pick('importPresets', hlx(rig, 'New', 0.7), buttons=[0])[-1]
    assert said.startswith('0 of 1 preset imported') and 'does not hold what was sent' in said


def test_a_setlist_over_the_loaded_one(rig):
    path = rig.folder / 's.hls'
    path.write_bytes(hxfiles.write_setlist(setlist_of('X', file_of('A', 0.4), None, None, file_of('B', 0.6))))
    said = rig.pick('importSetlist', path, buttons=[0])[-1]
    assert 'ONE 000 Made 0-0' in rig.dialogs[0]['detail'] and '1 of them replace' in rig.dialogs[0]['text']
    assert said == '2 of 2 presets imported: ONE 000, 003.'
    assert [rig.held(0, n)[0] for n in range(4)] == ['A', 'Made 0-1', 'Made 0-2', 'B'] and rig.held(1, 0)[0] == 'Made 1-0'


def test_a_setlist_takes_the_files_name_only_when_told(rig):
    path = rig.folder / 's.hls'
    path.write_bytes(hxfiles.write_setlist(setlist_of('My Set\u2122', file_of('A', 0.4))))
    rig.pick('importSetlist', path, buttons=[0])
    assert rig.dialogs[0]['buttons'] == ['Replace', "Replace, and take the file's name", 'Cancel'] and 'ONE is called My Set in the file' in rig.dialogs[0]['detail']
    assert rig.fake.setlists == ['ONE', 'TWO', 'THREE']
    assert rig.pick('importSetlist', path, buttons=[1])[-1] == 'The setlist has the name of the file now: My Set.'
    assert rig.fake.setlists == ['My Set', 'TWO', 'THREE']
    rig.pick('importSetlist', path, buttons=[0])
    assert rig.dialogs[-1]['buttons'] == ['Replace', 'Cancel']


def test_a_bundle_and_files_that_are_none(rig):
    path = rig.folder / 'b.hlb'
    path.write_bytes(hxfiles.write_bundle('X', [setlist_of('1'), setlist_of('2', file_of('A', 0.4))]))
    assert rig.pick('importBundle', path, buttons=[0])[-1] == '1 of 1 preset imported: TWO 000.'
    bad = rig.folder / 'bad.hlx'
    bad.write_bytes(b'nothing')
    for kind in ('importPresets', 'importSetlist', 'importBundle', 'restoreBackup', 'extractBackup'):
        rig.pick(kind, bad, rig.folder)
    assert len(rig.written()) == 1 and len(rig.dialogs) == 1


# ------------------------------------------------------------------------------------------------- a backup onto the Floor

def a_backup(rig, **more):
    """The Floor's own, then changed: a preset, one that is empty on the Floor, both IRs and a setting."""
    path = rig.folder / 'f.hxb'
    rig.pick('backup', path)
    row = next(r for r in rig.rows().values() if r['id'] in (17, 20, 25, 66, 73, 103) and len(r.get('choices') or ()) > 1)
    number, to = row['id'], next(value for value, _ in row['choices'] if value != row['at'])
    held = hxbackup.read(path.read_bytes())
    settings = {part: dict(names) for part, names in held.settings.items()}
    name = next(name for name, place in hxbackup.SETTINGS['System'].items() if place[1] == number)
    old = settings['System'][name]
    settings['System'][name] = type(old)(to)
    one = list(held.setlists)
    presets = list(one[1].presets)
    presets[1], presets[9] = file_of('Back', 0.65), file_of('Further', 0.75)
    one[1] = hxfiles.FileSetlist(one[1].name, tuple(presets))
    path.write_bytes(hxbackup.write(hxbackup.Backup(tuple(one), {0: ('Room', HALL), 7: ('Seven', ROOM), 127: ('Last', ROOM)}, settings, (), held.made)))
    return path, number, type(old)(to), old


def value_now(rig, number):
    return rig.files._facts.changes.values[number]


def test_a_restore_of_everything(rig):
    path, number, to, _ = a_backup(rig)
    said = rig.pick('restoreBackup', path, buttons=[0, 0])
    detail = rig.dialogs[-1]['detail']
    assert '2 presets, 2 IRs, 1 setting' in rig.dialogs[-1]['text'] and 'TWO 001 Made 1-1' in detail and 'Empty now: TWO 009' in detail
    assert 'IR slots: 1, 8' in detail
    assert said[-1].startswith('Restored: 5 of 5.'), said
    assert (rig.held(1, 1), rig.held(1, 9), rig.held(0, 0)) == (('Back', 0.65), ('Further', 0.75), ('Made 0-0', 0.1))
    assert rig.fake.ir_samples == {0: HALL, 4: HALL, 7: ROOM} and value_now(rig, number) == to
    [own] = (rig.folder / 'data' / 'backups').glob('*.hxb')
    before = hxbackup.read(own.read_bytes())
    assert before.setlists[1].presets[1].name == 'Made 1-1' and before.irs[0] == ('Room', ROOM)
    assert not (rig.folder / 'data' / 'restore.json').exists()
    writes = len(rig.written())
    assert 'has all of this already' in rig.pick('restoreBackup', path, buttons=[0])[-1] and len(rig.written()) == writes


def test_a_restore_marks_what_it_replaces_only_where_that_is_damaged(rig):
    path, *_ = a_backup(rig)
    rig.fake.presets[1, 1] = StoredPreset('Broken', rig.fake.presets[1, 1].blob[:-200])
    rig.fake.presets[0, 0] = StoredPreset('Sound', tuned(0.44))
    rig.pick('restoreBackup', path, buttons=[0, 1])
    detail = rig.dialogs[-1]['detail'].split('\n')
    assert 'ONE 000 Sound' in detail and 'TWO 001 Broken (damaged)' in detail and rig.written() == []


def test_only_the_parts_that_were_chosen(rig):
    path, number, _, old = a_backup(rig)
    said = rig.pick('restoreBackup', path, buttons=[1, 1])                  # presets, setlist 1: as the Floor has it
    assert rig.dialogs[1]['buttons'] == ['All setlists', '1: ONE', '2: TWO', '3: THREE', 'Cancel']
    assert 'has all of this already' in said[-1] and rig.written() == []
    rig.pick('restoreBackup', path, buttons=[1, 2, 0])
    assert rig.held(1, 1)[0] == 'Back' and rig.fake.ir_samples[0] == ROOM and value_now(rig, number) == old


def eq_of(rig):
    """The Floor's Global EQ among its settings, all of it, as the real one tells it: group 1."""
    values = rig.settings.values
    values.update({n: value for n, value in rig.fake.settings.items() if n >= 190})
    whole = rig.fake._editor[Ed.ALL_SETTINGS]
    rig.fake.serve(Service.EDITOR, Ed.ALL_SETTINGS, lambda p: wire.pack(
        {**wire.unpack(whole(p)), 1: [{n: values[n]} for n in range(190, 204)]}))
    return values


def with_eq(path, **eq):
    held = hxbackup.read(path.read_bytes())
    settings = {**held.settings, 'EQ': {**held.settings['EQ'], **eq}}
    path.write_bytes(hxbackup.write(hxbackup.Backup(held.setlists, held.irs, settings, (), held.made)))


def test_a_restore_sets_the_global_eq(rig):
    values = eq_of(rig)
    values[191] = 0.123456789                               # (more digits than a backup has)
    path = rig.folder / 'f.hxb'
    rig.pick('backup', path)
    with_eq(path, LowFreq=100, LowQ=0.707, LowGain=-3.5, Apply=1, Bypass=True, MidGain=99.0, MidFreq=2000)
    said = rig.pick('restoreBackup', path, buttons=[3, 0])[-1]
    detail = rig.dialogs[-1]['detail']
    assert '5 settings' in rig.dialogs[-1]['text'] and 'Global EQ LowGain' in detail and '1 setting can only be set on the Floor: MidGain' in detail
    assert said.startswith('Restored: 5 of 5.') and [round(values[n], 5) for n in (190, 191, 192, 193, 195, 202, 203)] == [100.0, 0.707, -3.5, 2000.0, 0.0, 1, True]


def test_a_restore_sets_the_tuner_and_leaves_what_it_does_not_know(rig):
    was = {86: 440.0, 87: False, 88: 0, 89: 0, 90: 0, 91: 0, 133: 0}
    values = rig.settings.values
    values.update(was)
    path = rig.folder / 'f.hxb'
    rig.pick('backup', path)
    held = hxbackup.read(path.read_bytes())
    system = {**held.settings['System'], 'TunerRefFreq': 442.0, 'TunerOffsets': True, 'TunerString1': -3, 'TunerString2': 26, 'TunerString4': 2, 'TunerTrails': 1}
    path.write_bytes(hxbackup.write(hxbackup.Backup(held.setlists, held.irs, {**held.settings, 'System': system}, (), held.made)))
    said = rig.pick('restoreBackup', path, buttons=[3, 0])[-1]
    assert '2 settings can only be set on the Floor: TunerString2, TunerString4' in rig.dialogs[-1]['detail'] and said.startswith('Restored: 4 of 4.')
    assert [values[n] for n in was] == [442.0, True, -3, 0, 0, 0, 1]


def test_a_global_eq_value_that_was_turned_behind_the_question_is_left(rig):
    path, values = rig.folder / 'f.hxb', eq_of(rig)
    rig.pick('backup', path)
    with_eq(path, LowGain=-3.5)
    turn = rig.files._ask

    def ask(title, text, detail, buttons):
        if buttons == ['Restore']:
            values[192] = 6.0
        return turn(title, text, detail, buttons)
    rig.files._ask = ask
    assert 'it was changed in the meantime' in rig.pick('restoreBackup', path, buttons=[3, 0])[-1] and values[192] == 6.0


def test_a_restore_of_irs_only(rig):
    path, number, _, old = a_backup(rig)
    rig.pick('restoreBackup', path, buttons=[2, 0])
    assert rig.held(1, 1)[0] == 'Made 1-1' and value_now(rig, number) == old and rig.fake.ir_samples[7] == ROOM


MINE, OTHER = ({'model': 'HD2_AmpMade', 'on': True, 'values': {'Drive': n, 'Bright': False}} for n in (0.30000001192092896, 0.5))


def with_defaults(rig):
    """A backup of a time when one model had a user default; now it has another, and a second model has one."""
    own, path = UserDefaults(rig.choices), rig.folder / 'd.hxb'
    own.put('HD2_AmpMade/', MINE)
    rig.pick('backup', path)
    own.put('HD2_AmpMade/', OTHER)
    own.put('Second/', OTHER)
    return own, path


def test_user_defaults_go_into_a_backup_and_back_to_this_pc(rig):
    own, path = with_defaults(rig)
    assert hxbackup.read(path.read_bytes()).defaults == {'HD2_AmpMade/': MINE}
    said = rig.pick('restoreBackup', path, buttons=[5, 0])
    assert rig.dialogs[0]['buttons'] == ['Everything', 'Presets', 'IRs', 'Settings', 'Favourites', 'User Defaults', 'Cancel']
    assert rig.dialogs[1]['text'] == 'Replace 1 user default on this PC?' and 'HD2_AmpMade' in rig.dialogs[1]['detail']
    assert said[-1].startswith('Restored: 1 of 1.') and rig.written() == []
    assert own.all() == {'HD2_AmpMade/': MINE, 'Second/': OTHER}
    [before] = (rig.folder / 'data' / 'backups').glob('*.hxb')
    assert hxbackup.read(before.read_bytes()).defaults == {'HD2_AmpMade/': OTHER, 'Second/': OTHER}


def test_user_defaults_are_a_part_of_everything_and_of_no_other(rig):
    own, path = with_defaults(rig)
    assert 'has all of this already' in rig.pick('restoreBackup', path, buttons=[3])[-1] and own.all()['HD2_AmpMade/'] == OTHER
    rig.pick('restoreBackup', path, buttons=[0, 0])
    assert own.all()['HD2_AmpMade/'] == MINE


def test_a_stopped_restore_goes_on_with_the_user_defaults(rig):
    own, path = with_defaults(rig)

    def gone(*_):
        raise LinkLost('gone')
    real, rig.files._defaults.restore = rig.files._defaults.restore, gone
    assert 'The Floor went away: 0 of 1' in rig.pick('restoreBackup', path, buttons=[5, 0])[-1]
    rig.files._defaults.restore, before = real, len(rig.posts('notice'))
    rig.ask('restoreContinue')
    assert rig.answers(before, [0])[-1].startswith('Restored: 1 of 1.') and own.all()['HD2_AmpMade/'] == MINE


def test_user_defaults_of_the_floors_own_in_a_backup_are_told(rig):
    path = rig.folder / 'theirs.hxb'
    rig.pick('backup', path)
    parts, made = hxbackup.unpack(path.read_bytes())
    entry = {'primaryModel': 'HD2_AmpMade', 'composite': False, 'fxType': 0}
    umds = {'data': {'umds': [entry, {**entry, 'slot0': {'Drive': 0.5}}]}, 'schema': 'L6UMDArchive', 'version': 1}
    path.write_bytes(hxbackup.pack([*parts, ('UMDS', hxfiles.text_of(umds))], made))
    said = rig.pick('restoreBackup', path, buttons=[0])[-1]
    assert "1 user default of the Floor's own in this backup" in said and not UserDefaults(rig.choices).all()


def test_an_ir_that_does_not_go_in_gives_the_old_one_back(rig):
    path, *_ = a_backup(rig)
    rig.fake.refuse(Lib.IR_WRITE)
    said = rig.pick('restoreBackup', path, buttons=[2, 0])[-1]
    assert rig.fake.ir_samples[0] == ROOM and rig.fake.ir_samples[7] == ROOM       # (1: as before; 8: from the backup)
    [own] = (rig.folder / 'data' / 'backups').glob('*.hxb')
    assert said.startswith(f'Restored: 1 of 2. What was there before: {own.name}. Not restored: 1 (IR 1: ') and 'the old one is there again' in said


def test_cancelled_after_the_look_nothing_is_written(rig):
    path, *_ = a_backup(rig)
    rig.pick('restoreBackup', path, buttons=[0, 1])
    assert rig.written() == [] and not (rig.folder / 'data' / 'restore.json').exists()


def test_a_stopped_restore_is_continued_from_its_first_own_backup(rig):
    path, number, to, _ = a_backup(rig)
    write, count = rig.fake._write_stored, []

    def stop_at_the_first(p):
        count.append(p)
        if len(count) == 1:
            rig.files._stop.set()
        return write(p)
    rig.fake.serve(2, Lib.WRITE_PRESET, stop_at_the_first)
    said = rig.pick('restoreBackup', path, buttons=[0, 0])[-1]
    assert said.startswith('Stopped: 3 of 5') and rig.held(1, 1)[0] == 'Back' and (1, 9) not in rig.fake.presets
    before = len(rig.posts('notice'))
    rig.ask('restoreContinue')
    said = rig.answers(before, [0])[-1]
    assert said.startswith('Restored: 5 of 5.') and rig.held(1, 9)[0] == 'Further' and value_now(rig, number) == to
    assert len(count) == 2 and len(list((rig.folder / 'data' / 'backups').glob('*.hxb'))) == 1
    assert not (rig.folder / 'data' / 'restore.json').exists()


def test_a_place_changed_since_the_own_backup_is_left(rig):
    path, *_ = a_backup(rig)
    start = len([line for line in rig.out.lines if line['type'] == 'ask'])
    rig.ask('chosen', {'kind': 'restoreBackup', 'paths': [str(path)]})
    for n, button in enumerate((0, 0)):
        asked = rig.until(lambda: [line for line in list(rig.out.lines) if line['type'] == 'ask'][start + n:], 10)
        if n:
            rig.fake.presets[1, 1] = StoredPreset('Mine', tuned(0.33))
        rig.ask('chosen', {'kind': 'answer', 'id': asked[0]['id'], 'button': button})
    said = rig.until(lambda: [post['text'] for post in rig.posts('notice') if post['text'].startswith('Restored')], 10)
    assert said[0].startswith('Restored: 4 of 5.') and 'TWO 001' in said[0] and rig.held(1, 1) == ('Mine', 0.33)


def test_a_backup_of_now_that_is_not_whole_ends_it(rig):
    path, *_ = a_backup(rig)
    rig.fake.presets[1, 2] = StoredPreset('Bad', S.blob({**tone_models.sections(), 0: S.chain({1: S.block(999, 0.5)})}))
    assert rig.pick('restoreBackup', path, buttons=[0])[-1].startswith('Nothing was restored') and rig.written() == []


def test_presets_whose_nam_blocks_hx_edit_lost_are_left(rig):
    path, *_ = a_backup(rig)
    held = hxbackup.read(path.read_bytes())
    lost = file_of('Lost', 0.5)
    lost.tone['dsp0']['block0'] = {'@model': 'HelixPlugin_AppDSPFlow1Input', '@enabled': True, '@path': 0, '@position': 0, '@type': 1}
    lost.tone.pop('controller')
    for n in range(8):
        lost.tone[f'snapshot{n}'].pop('controllers', None)
    lists = list(held.setlists)
    lists[1] = setlist_of('TWO', None, lost)
    path.write_bytes(hxbackup.write(hxbackup.Backup(tuple(lists), {}, {}, (), held.made)))
    said = rig.pick('restoreBackup', path, buttons=[0])[-1]
    assert 'Left as they are: TWO 001' in said and rig.written() == []


def test_one_job_at_a_time_and_a_lost_link(rig):
    rig.fake.takes[Lib.READ_PRESET] = 0.02
    rig.ask('chosen', {'kind': 'backup', 'paths': [str(rig.folder / 'f.hxb')]})
    rig.until(lambda: rig.files._running.locked())
    rig.ask('chosen', {'kind': 'exportPreset', 'paths': [str(rig.folder / 'p.hlx')]})
    rig.until(lambda: any('still running' in post['text'] for post in rig.posts('notice')))
    rig.ask('filesStop')
    rig.until(lambda: rig.posts('notice')[-1]['text'] == 'Stopped. No file was made.')
    assert not (rig.folder / 'f.hxb').exists() and not list(rig.folder.glob('*.part'))


# ------------------------------------------------------------------------------------------------- a real Floor's presets

@pytest.mark.parametrize('shard', range(6))
def test_every_real_preset_through_a_backup_and_back(tmp_path, shard):
    """HXU_TEST_PRESETS, HX_EDIT_DIR: all of it is backed up; the changed Floor gets back what it had, and only that."""
    from fakefloor import FAST
    from fakefloor.folder import read_folder
    from hxhost import catalog, floorbackup, restore
    from hxhost.client import FloorClient
    from hxhost.presetstore import PresetStore
    import real_data
    build = catalog._editor_modules()[2].FloorFirmware(pedal=True, lite16=True, lite14=True, full=True, engine=True)
    real = catalog.load(real_data.path_of('HX_EDIT_DIR'), build)
    fake = read_folder(real_data.path_of('HXU_TEST_PRESETS'))
    fake.presets = dict(sorted(fake.presets.items())[shard::6])
    had = dict(fake.presets)
    transport = fake.transport(FAST)
    client = FloorClient(transport)
    client.connect()
    try:
        jobs = FloorJobs(transport)
        store = PresetStore(lambda: client, jobs, real)
        taken = floorbackup.FloorReader(lambda: client, jobs, real, store).everything()
        assert not taken.presets and not taken.irs
        floorbackup.save_backup(tmp_path / 'f.hxb', taken.backup)
        wanted = hxbackup.read((tmp_path / 'f.hxb').read_bytes())
        changed = sorted(had)[::8]
        for spot in changed:
            fake.presets[spot] = StoredPreset('Changed', had[changed[0]].blob)
        now = floorbackup.FloorReader(lambda: client, jobs, real, store).everything().backup
        plan = restore.plan(wanted, now, restore.Parts(tuple(range(8))), real, store, lambda number, value: False)
        assert sorted(plan.presets) == changed and not plan.refused
        result = restore.Result()
        restore.Restorer(lambda: client, jobs, real, store, None, None).run(plan, now, result)
        assert (result.done, result.failed) == (len(changed), [])
        assert all(fake.presets[spot] == had[spot] for spot in had.keys() - set(changed))
        assert all(fake.presets[spot].name == had[spot].name for spot in changed)
    finally:
        client.close()


def test_an_import_that_finds_the_floor_busy_says_how_far_it_came(rig, monkeypatch):
    monkeypatch.setattr('hxhost.presetstore.WAIT', 0.2)
    path = rig.folder / 's.hls'
    path.write_bytes(hxfiles.write_setlist(setlist_of('X', file_of('A', 0.4), file_of('B', 0.6))))
    real = rig.files._store.write

    def write(spot, *more):
        real(spot, *more)
        rig.jobs.lock.acquire()                         # (a store session begins)
    monkeypatch.setattr(rig.files._store, 'write', write)
    said = rig.pick('importSetlist', path, buttons=[0])
    rig.jobs.lock.release()
    assert said[-1].startswith('1 of 2 presets imported: ONE 000.') and 'busy' in said[-1]


def test_a_file_with_nonsense_in_it_is_told(rig):
    path = hlx(rig, 'New', 0.7)
    found = json.loads(path.read_bytes())
    found['data']['meta'] = 5
    path.write_text(json.dumps(found))
    assert len(rig.pick('importPresets', path)) == 1 and rig.written() == []


@pytest.mark.parametrize('kind, name', [('exportPreset', 'p.hlx'), ('exportSetlist', 's.hls')])
def test_an_export_is_of_what_was_loaded_when_its_dialog_opened(rig, kind, name):
    path = rig.folder / name
    rig.fake.foot_preset(1, 1)
    rig.until(lambda: (rig.state()['preset']['setlist'], rig.state()['preset']['number']) == (1, 1))
    before = len(rig.posts('notice'))
    rig.ask('chosen', {'kind': kind, 'id': None, 'paths': [str(path)], 'seen': {'setlist': 0, 'number': 0}})
    assert 'Nothing was exported' in rig.answers(before, ())[-1] and not path.exists()
    rig.ask('chosen', {'kind': kind, 'id': None, 'paths': [str(path)], 'seen': {'setlist': 1, 'number': 1}})
    rig.until(path.exists)


def test_an_export_sees_a_preset_changed_by_foot_that_is_not_told_yet(rig):
    path, real = rig.folder / 'p.hlx', rig.files.session.client.read_edit_buffer

    def read():
        rig.files.session.client.read_edit_buffer = real
        rig.fake.foot_preset(0, 1)
        return real()
    rig.files.session.client.read_edit_buffer = read
    assert 'Nothing was exported' in rig.pick('exportPreset', path)[-1] and not path.exists()


@pytest.mark.parametrize('what', ['metronome', 'look'])
def test_an_import_over_the_loaded_preset_keeps_a_change_that_only_an_area_knows(rig, what):
    if what == 'metronome':
        rig.until(lambda: (rig.last('metronome') or {}).get('state') == 'read')
        rig.ask('metronome', {'epoch': rig.last('metronome')['epoch'], 'to': 3})
        rig.until(lambda: rig.state().get('metronomeUnsaved'))
    else:
        rig.ask('look', {'scope': 'preset', 'preset': {'setlist': 0, 'number': 0}, 'scene': 'dusk'})
        rig.until(lambda: rig.state().get('changed'))
    rig.fake.requests.clear()
    said = rig.pick('importPresets', hlx(rig, 'New', 0.9), buttons=[0])
    rig.until(lambda: any('not saved are still here' in text for text in said + rig.notices()))
    assert rig.held(0, 0) == ('New', 0.9) and rig.state()['changed']
    assert Ed.LOAD_PRESET not in {c for _, c, _ in rig.fake.requests}


def test_what_an_import_replaces_is_kept_on_this_pc(rig):
    old = {n: rig.fake.presets[0, n].blob for n in range(2)}
    path = rig.folder / 's.hls'
    path.write_bytes(hxfiles.write_setlist(setlist_of('X', file_of('A', 0.4), file_of('B', 0.6), None, file_of('D', 0.7))))
    rig.pick('importSetlist', path, buttons=[0])
    assert rig.dialogs[-1]['detail'].count(KEPT) == 1
    kept = {f.name[16:]: f.read_bytes() for f in rig.kept.glob('*')}
    assert kept == {'0_000 Made 0-0.bin': old[0], '0_001 Made 0-1.bin': old[1]}


def test_an_import_that_can_keep_no_copy_writes_nothing(rig):
    rig.kept.write_text('a file, where the folder should be')
    said = rig.pick('importPresets', hlx(rig, 'New', 0.9), buttons=[0])
    assert 'could not be copied' in said[-1] and rig.held(0, 0)[0] == 'Made 0-0' and rig.written() == []


@pytest.mark.parametrize('kind, name, buttons', [('exportPreset', 'x.hlx', ()), ('backup', 'x.hxb', ()), ('restoreBackup', 'f.hxb', (0,))])
def test_nothing_goes_out_while_the_preset_holds_something_lent(rig, kind, name, buttons):
    a_backup(rig)
    before = sorted(rig.folder.rglob('*.hxb'))
    rig.fake.requests.clear()
    rig.files.session.hooks.no_save.append(lambda: 'Stop the preview first.')
    assert 'Stop the preview first.' in rig.pick(kind, rig.folder / name, buttons=buttons)[-1]
    assert rig.written() == [] and sorted(rig.folder.rglob('*.hxb')) == before and not (rig.folder / 'x.hlx').exists()


def test_the_reading_in_the_background_waits_for_a_file_job(rig):
    begun, end, passed = threading.Event(), threading.Event(), threading.Event()
    rig.files._start(lambda: (begun.set(), end.wait(5)))
    assert begun.wait(5)
    threading.Thread(target=lambda: (rig.jobs.give_way(threading.Event()), passed.set()), daemon=True).start()
    assert not passed.wait(0.2)
    end.set()
    assert passed.wait(5)


# ------------------------------------------------------------------------------------------------- favourites and setlist names of a backup

def block_of(number, value):
    return {K.TYPE: 6, K.BODY: {K.ENTRY: {K.HAS_CAB: False, K.MODEL: number, K.CAB: -1}, K.KIND: 1, K.ON: True,
                                K.VALUES_INFO: {2: 1, 3: 1, 4: [value]}, K.CAB_VALUES_INFO: {2: 0, 3: 0, 4: []}}}


def his(name, symbol='SYN_One', **values):
    """As HX Edit writes one, without anything of ours."""
    return {'device': hxfiles.FLOOR, 'device_version': hxfiles.VERSION, 'favorite': {'slot0': {'@model': symbol, '@type': 0, **values}}, 'meta': {'name': name}}


def favourites_backup(rig, *favourites, names=None, defaults=False):
    rig.fake.favourites = [(name, block_of(12, value)) for name, value in (('A', 0.25), ('B', 0.5), ('C', 0.75))]
    path = rig.folder / 'f.hxb'
    rig.pick('backup', path)
    held = hxbackup.read(path.read_bytes())
    lists = tuple(hxfiles.FileSetlist(name, one.presets) for name, one in zip(names or [one.name for one in held.setlists], held.setlists))
    data = hxbackup.write(hxbackup.Backup(lists, {}, held.settings, favourites, held.made))
    if defaults:
        parts, made = hxbackup.unpack(data)
        data = hxbackup.pack([*parts, ('UMDS', hxfiles.text_of({'data': {'umds': [{'primaryModel': 'Made', 'slot0': {}}]}}))], made)
    path.write_bytes(data)
    return path


def favs(rig):
    return [(name, round(entry[K.BODY][K.VALUES_INFO][4][0], 3)) for name, entry in rig.fake.favourites]


def changes(rig):
    return [cmd for _, cmd, _ in rig.fake.requests if cmd in (Lib.FAVOURITE_WRITE, Lib.FAVOURITE_DELETE, Lib.RENAME_SETLIST)]


def test_the_favourites_become_the_backups_and_what_goes_is_named(rig):
    path = favourites_backup(rig, his('A', Gain=0.25), his('New', Gain=1))
    said = rig.pick('restoreBackup', path, buttons=[4, 0])
    detail = rig.dialogs[-1]['detail']
    assert 'Replace 2 favourites on the Floor?' == rig.dialogs[-1]['text']
    assert 'Favourites from the backup: 2 New\n' in detail and 'not in the backup: B, C\n' in detail
    assert said[-1] == 'Restored: 2 of 2.' and favs(rig) == [('A', 0.25), ('New', 1.0)]
    [own] = (rig.folder / 'data' / 'backups').glob('*.hxb')
    assert [one.name for one in favfile.read(own.read_bytes(), tone_models.catalog())] == ['A', 'B', 'C']
    rig.pick('restoreBackup', own, buttons=[4, 0])
    assert favs(rig) == [('A', 0.25), ('B', 0.5), ('C', 0.75)]


def test_one_bad_favourite_does_not_stop_the_others_and_its_namesake_stays(rig):
    path = favourites_backup(rig, his('X', 'SYN_Gone'), his('B', 'HelixPlugin_AppDSPFlow1Input'), {}, his('New', Gain=1))
    rig.pick('restoreBackup', path, buttons=[4, 0])
    assert favs(rig) == [('B', 0.5), ('New', 1.0)]
    assert 'cannot be put on the Floor: X (' in rig.dialogs[-1]['detail'] and 'B (HX Edit left out which capture it plays)' in rig.dialogs[-1]['detail']


def test_a_favourite_the_floor_does_not_take_does_not_stop_the_others(rig):
    path = favourites_backup(rig, *(his(name, Gain=1) for name in 'WXYZ'))
    write, count = rig.fake.favourite_commands._write, []

    def not_the_second(p):
        count.append(p)
        return 0 if len(count) == 2 else write(p)
    rig.fake.serve(Service.LIBRARIAN, Lib.FAVOURITE_WRITE, not_the_second)
    said = rig.pick('restoreBackup', path, buttons=[4, 0])[-1]
    assert favs(rig) == [('W', 1.0), ('B', 0.5), ('Y', 1.0), ('Z', 1.0)]
    assert said.startswith('Restored: 3 of 4.') and 'favourite 2: the Floor did not take it' in said


@pytest.mark.parametrize('favourites', [(), (his('B', 'SYN_Gone', Gain=1),)])
def test_a_backup_that_has_none_to_write_takes_none_away(rig, favourites):
    path = favourites_backup(rig, *favourites)
    rig.fake.favourites = [('Mine', block_of(12, 1))]
    rig.pick('restoreBackup', path, buttons=[4])
    assert favs(rig) == [('Mine', 1.0)] and changes(rig) == []


def test_a_favourite_changed_behind_the_question_is_left(rig):
    path = favourites_backup(rig, his('New', Gain=1), his('B', Gain=0.5), his('C', Gain=0.75))
    before = len(rig.posts('notice'))
    rig.ask('chosen', {'kind': 'restoreBackup', 'paths': [str(path)]})
    rig.answers_first = rig.until(lambda: [line for line in list(rig.out.lines) if line['type'] == 'ask'])
    rig.ask('chosen', {'kind': 'answer', 'id': rig.answers_first[-1]['id'], 'button': 4})
    asked = rig.until(lambda: [line for line in list(rig.out.lines) if line['type'] == 'ask'][1:], 10)
    rig.fake.favourites[0] = ('Mine', block_of(12, 0.1))
    rig.ask('chosen', {'kind': 'answer', 'id': asked[0]['id'], 'button': 0})
    said = rig.until(lambda: [post['text'] for post in rig.posts('notice')[before:] if post['text'].startswith('Restored')], 10)
    assert 'changed in the meantime' in said[0] and favs(rig)[0] == ('Mine', 0.1)


def test_a_stopped_restore_of_favourites_goes_on(rig):
    path = favourites_backup(rig, *(his(name, Gain=1) for name in 'VWXYZ'))
    write, count = rig.fake.favourite_commands._write, []

    def stop_at_the_second(p):
        count.append(p)
        if len(count) == 2:
            rig.files._stop.set()
        return write(p)
    rig.fake.serve(Service.LIBRARIAN, Lib.FAVOURITE_WRITE, stop_at_the_second)
    assert rig.pick('restoreBackup', path, buttons=[4, 0])[-1].startswith('Stopped: 2 of 5')
    before = len(rig.posts('notice'))
    rig.ask('restoreContinue')
    assert rig.answers(before, [0])[-1] == 'Restored: 5 of 5.'
    assert [name for name, _ in favs(rig)] == list('VWXYZ') and len(count) == 5


def test_a_note_from_before_favourites_still_loads(rig):
    note = restore.Journal('a', 'b', 'c', restore.Parts((1,), True, False, True))
    path = rig.folder / 'note.json'
    note.save(path)
    assert restore.Journal.load(path) == note
    path.write_text(path.read_text().replace('"favourites"', '"other"'))
    assert restore.Journal.load(path).parts == restore.Parts((1,), True, False, False)


def test_setlist_names_go_with_their_presets(rig):
    path = favourites_backup(rig, names=['ONE', 'LIVE', 'bad\u00e4'])
    said = rig.pick('restoreBackup', path, buttons=[1, 0, 0])
    assert '1 setlist name' in rig.dialogs[-1]['text'] and 'Setlist names: TWO becomes LIVE' in rig.dialogs[-1]['detail']
    assert said[-1] == 'Restored: 1 of 1.' and rig.fake.setlists[:3] == ['ONE', 'LIVE', 'THREE']
    assert rig.files.session.view.setlists[1] == 'LIVE'


def test_model_defaults_in_the_backup_are_said_not_to_be_restored(rig):
    path = favourites_backup(rig, defaults=True)
    assert 'in this backup: they cannot be put back from here' in rig.pick('restoreBackup', path, buttons=[0])[-1]


# ------------------------------------------------------------------------------------------------- stopped, cut off, continued

def menu_state(rig):
    return [(line['running'], line['stopped']) for line in list(rig.out.lines) if line['type'] == 'files']


def stop_at(rig, service, command, real, nth=1):
    """The player stops while the Floor does this for the nth time."""
    count = []

    def stopping(p):
        count.append(p)
        if len(count) == nth:
            rig.stop()
        return real(p)
    rig.fake.serve(service, command, stopping)
    return count


def test_the_app_is_told_what_its_menu_can_do(rig):
    rig.until(lambda: menu_state(rig))
    assert menu_state(rig) == [(False, False)]
    path, *_ = a_backup(rig)
    rig.until(lambda: menu_state(rig)[-1] == (False, False))
    assert (True, False) in menu_state(rig)
    stop_at(rig, 2, Lib.WRITE_PRESET, rig.fake._write_stored)
    said = rig.pick('restoreBackup', path, buttons=[0, 0])[-1]
    assert said == 'Stopped: 3 of 5 are as in the backup, the others are not. To go on: File > Continue the Stopped Restore.'
    rig.until(lambda: menu_state(rig)[-1] == (False, True))
    before = len(rig.posts('notice'))
    rig.ask('restoreContinue')
    assert rig.answers(before, [0])[-1].startswith('Restored: 5 of 5.')
    rig.until(lambda: menu_state(rig)[-1] == (False, False))


@pytest.mark.parametrize('command', [Lib.IR_CLEAR, Lib.IR_WRITE])
def test_a_stop_while_an_ir_is_replaced_leaves_no_slot_empty(rig, command):
    path, *_ = a_backup(rig)
    stop_at(rig, 2, command, rig.fake._librarian[command])
    assert rig.pick('restoreBackup', path, buttons=[2, 0])[-1].startswith('Stopped: 1 of 2')
    assert rig.fake.ir_samples == {0: HALL, 4: HALL}


def test_a_stopped_export_says_that_there_is_no_file(rig):
    stop_at(rig, 2, Lib.READ_PRESET, rig.fake._librarian[Lib.READ_PRESET])
    path = rig.folder / 'f.hxb'
    path.write_bytes(b'an older one')
    assert rig.pick('backup', path)[-1] == 'Stopped. No file was made.' and path.read_bytes() == b'an older one'


def test_a_restore_stopped_before_it_writes_says_so(rig):
    path, *_ = a_backup(rig)
    stop_at(rig, 2, Lib.READ_PRESET, rig.fake._librarian[Lib.READ_PRESET])
    assert rig.pick('restoreBackup', path, buttons=[0])[-1] == 'Stopped. Nothing on the Floor was changed.' and rig.written() == []


def test_an_import_says_how_far_it_is_and_what_a_stop_left(rig):
    path = rig.folder / 's.hls'
    path.write_bytes(hxfiles.write_setlist(setlist_of('X', *(file_of(f'N{n}', 0.01 * n) for n in range(1, 41)))))
    said = rig.pick('importSetlist', path, buttons=[0])
    assert [text for text in said if 'imported ...' in text] == ['10 of 40 imported ...', '20 of 40 imported ...', '30 of 40 imported ...']
    assert said[-1] == '40 of 40 presets imported: ONE 000-039.'
    path.write_bytes(hxfiles.write_setlist(setlist_of('X', *(file_of(f'M{n}', 0.01 * n) for n in range(1, 41)))))
    stop_at(rig, 2, Lib.WRITE_PRESET, rig.fake._write_stored, 4)
    said = rig.pick('importSetlist', path, buttons=[0])
    assert said[-1] == '4 of 40 presets imported: ONE 000-003. Stopped: the others were not written.'
    assert [rig.held(0, n)[0] for n in (3, 4)] == ['M4', 'N5']


def test_a_stopped_restore_goes_on_with_its_backup_from_another_folder(rig):
    path, *_ = a_backup(rig)
    stop_at(rig, 2, Lib.WRITE_PRESET, rig.fake._write_stored)
    rig.pick('restoreBackup', path, buttons=[0, 0])
    moved = rig.folder / 'moved' / 'other name.hxb'
    moved.parent.mkdir()
    path.rename(moved)
    before = len(rig.posts('notice'))
    rig.ask('restoreContinue')
    assert 'File > Restore From Backup' in rig.answers(before, [])[-1]
    other = rig.folder / 'other.hxb'
    other.write_bytes(hxbackup.write(hxbackup.Backup((setlist_of('ONE', file_of('No', 0.2)),))))
    assert 'no longer there' in rig.pick('restoreBackup', other, buttons=[0])[-1]
    said = rig.pick('restoreBackup', moved, buttons=[0, 0])[-1]
    assert said.startswith('Restored: 5 of 5.') and rig.held(1, 9)[0] == 'Further'


def test_a_preset_without_a_name_is_backed_up_and_restored(rig):
    rig.fake.presets[0, 2] = StoredPreset('', tuned(0.4))
    path = rig.folder / 'f.hxb'
    assert 'Backup made: 6 presets' in rig.pick('backup', path)[-1]
    assert hxbackup.read(path.read_bytes()).setlists[0].presets[2].name == ''
    rig.fake.presets[0, 2] = StoredPreset('Other', tuned(0.5))
    assert rig.pick('restoreBackup', path, buttons=[1, 0, 0])[-1].startswith('Restored: 1 of 1.')
    assert rig.held(0, 2) == ('', 0.4)


def test_a_backup_that_reads_back_otherwise_leaves_the_older_file(rig, monkeypatch):
    real = hxbackup.read

    def otherwise(data):
        found = real(data)
        one = list(found.setlists)
        one[1] = hxfiles.FileSetlist(one[1].name, (one[1].presets[0], None, *one[1].presets[2:]))
        return hxbackup.Backup(tuple(one), found.irs, found.settings, found.favourites, found.made)
    monkeypatch.setattr(hxbackup, 'read', otherwise)
    path = rig.folder / 'f.hxb'
    path.write_bytes(b'the good old one')
    assert rig.pick('backup', path)[-1] == 'No backup was made: the file would not hold what the Floor holds at TWO 001.'
    assert path.read_bytes() == b'the good old one' and not list(rig.folder.glob('*.part'))


@pytest.mark.parametrize('kind, name', [('exportSetlist', 's.hls'), ('exportBundle', 'b.hlb'), ('backup', 'f.hxb')])
def test_a_folder_that_is_gone_is_seen_before_the_floor_is_read(rig, kind, name):
    before = len(rig.fake.requests)
    said = rig.pick(kind, rig.folder / 'gone' / name)
    assert said == ['This did not work: the file or its folder is not there any more.']
    assert Lib.READ_PRESET not in [cmd for _, cmd, _ in rig.fake.requests[before:]]


def test_the_try_leaves_nothing_and_changes_nothing(rig):
    path = rig.folder / 'mine.hxb'
    path.write_bytes(b'mine')
    try_place(path)
    assert path.read_bytes() == b'mine' and [p.name for p in rig.folder.glob('*mine*')] == ['mine.hxb']
    if getattr(os, 'geteuid', lambda: 1)() == 0:
        return                                          # (root may write into any file)
    path.chmod(0o444)
    try:
        with pytest.raises(PermissionError):
            try_place(path)
    finally:
        path.chmod(0o666)


@pytest.mark.parametrize('kind, name', [('exportSetlist', 's.hls'), ('backup', 'f.hxb'), ('exportPreset', 'p.hlx')])
def test_a_folder_that_cannot_be_written_to_is_said_at_once(rig, monkeypatch, kind, name):
    import io
    import os
    path, before = rig.folder / name, len(rig.fake.requests)
    opens = {module: module.open for module in (os, io)}

    def closed(real):
        def open_(file, *given, **more):
            if isinstance(file, (str, os.PathLike)) and os.path.dirname(file) == str(rig.folder):
                raise PermissionError(13, 'Permission denied', str(file))
            return real(file, *given, **more)
        return open_
    with monkeypatch.context() as patch:
        for module, real in opens.items():
            patch.setattr(module, 'open', closed(real))
        said = rig.pick(kind, path)
    assert 'the folder cannot be written to' in said[-1]
    assert Lib.READ_PRESET not in [cmd for _, cmd, _ in rig.fake.requests[before:]] and not list(rig.folder.glob('*.part'))


def test_a_file_that_is_not_what_it_should_be_leaves_the_old_one(rig):
    path = rig.folder / 'mine.hxb'
    path.write_bytes(b'mine')

    def bad(there):
        raise ValueError(there)
    with pytest.raises(ValueError, match='new'):
        write_file(path, b'new', bad)
    assert path.read_bytes() == b'mine' and [p.name for p in rig.folder.glob('*mine*')] == ['mine.hxb']


def test_an_extract_that_does_not_end_says_how_many_files_there_are(rig, monkeypatch):
    path = rig.folder / 'f.hxb'
    rig.pick('backup', path)
    from hxhost import area_files
    real, count, then = area_files.write_file, [], []

    def write(*given):
        count.append(given)
        if len(count) == 5:
            then[0]()
        real(*given)
    monkeypatch.setattr(area_files, 'write_file', write)
    total = 8 + 6 + 2 + 1 + 1 if len(rig.fake.setlists) == 8 else len(rig.fake.setlists) + 6 + 2 + 1 + 1
    then.append(rig.stop)
    assert rig.pick('extractBackup', path, rig.folder)[-1] == f'Stopped: 5 of {total} files are in the folder f. The others were not written.'
    assert len([p for p in (rig.folder / 'f').rglob('*') if p.is_file()]) == 5

    def full():
        raise OSError(28, 'No space left on device')
    then[0] = full
    count.clear()
    assert rig.pick('extractBackup', path, rig.folder)[-1] == f'The disk is full: 4 of {total} files are in the folder f 2. The others were not written.'


def test_presets_for_a_folder_that_goes_meanwhile_make_no_file_in_its_place(rig, monkeypatch):
    out = rig.folder / 'out'
    out.mkdir()
    real, count = rig.files._store.read, []

    def read(*given):
        count.append(given)
        if len(count) == 2:
            shutil.rmtree(out)
        return real(*given)
    monkeypatch.setattr(rig.files._store, 'read', read)
    said = rig.pick('exportSeveral', out, places=places((0, 0), (0, 1), (0, 2)))[-1]
    assert said == 'The file or its folder is not there any more: 1 of 3 presets are in out. The others were not written.' and not out.exists()
    assert 'not there any more' in rig.pick('exportSeveral', out, places=places((0, 0), (0, 1)))[-1] and not out.exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows takes 259 characters')
def test_a_file_whose_path_only_just_fits_is_written(tmp_path):
    from hxhost.floorbackup import try_place, write_file
    folder = tmp_path / 'a'
    while len(str(folder)) < 200:
        folder = folder / ('b' * min(40, 239 - len(str(folder))))
    folder.mkdir(parents=True)
    file = folder / ('c' * (258 - len(str(folder)) - 4) + '.hxb')
    assert len(str(file)) == 259
    try_place(file)
    write_file(file, b'whole')
    assert file.read_bytes() == b'whole' and [found.name for found in folder.iterdir()] == [file.name]
