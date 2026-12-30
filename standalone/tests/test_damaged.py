"""A stored preset that was cut short, as one was found on a real Floor: long enough to be taken for one, listed as "New Preset"."""
import json

import editor_doubles  # noqa: F401  (first: it keeps the editor's modules away from the user's folder)
import preset_samples as S
import pytest
import test_area_files as files
import test_area_levels as levels
import test_area_library as library
import test_area_places as places
import test_ir_use as use
import tone_models
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor.floor import StoredPreset
from hxhost import hxbackup, hxfiles, presetstore
from hxhost.client import SHORTEST
from hxhost.preset import Preset, PresetError
from hxhost.protocol import Ed, Lib
from hxhost.session import DAMAGED
from test_area_files import rig  # noqa: F401  (the fixture)
from test_area_library import rigs  # noqa: F401
from test_area_places import desk  # noqa: F401


def cut(blob):
    short = blob[:len(blob) * 85 // 100]
    assert len(short) >= SHORTEST
    return short


def put(fake, *spot, name='New Preset'):
    """Damaged bytes at this place."""
    fake.presets[spot] = StoredPreset(name, cut(next(iter(fake.presets.values())).blob))
    return fake.presets[spot].blob


def sent(fake, blob):
    """The writes of these bytes: the made-up Floor would refuse them, a real one may not."""
    return [p for _, cmd, p in fake.requests if cmd in (Lib.WRITE_PRESET, Ed.WRITE_BUFFER) and blob in p.values()]


def test_what_is_damaged(rig):
    blob = rig.fake.presets[0, 0].blob
    assert presetstore.damaged(cut(blob)) and presetstore.damaged(blob + b'\0') and not presetstore.damaged(blob) and not presetstore.damaged(None)
    with pytest.raises(PresetError):
        Preset.decode(cut(blob))
    assert presetstore.spoken([(1, 0), (0, 95)], ('ONE', 'TWO')) == '095 in ONE, 000 in TWO'
    assert presetstore.spoken([(0, n) for n in range(6)], ('ONE',)) == '000 in ONE, 001 in ONE, 002 in ONE, 003 in ONE and 2 more'


# ------------------------------------------------------------------------------------------------- the reading of all presets

def damage(rig):
    return [text for text in rig.notices() if 'damaged' in text]


def test_the_player_is_told_once(rigs):
    rig = rigs(irs=use.IRS, presets={(0, 0): use.preset((10, 1))})
    blob = put(rig.fake, 0, 95)
    told = rig.known()
    assert told['read']['unread'] == [{'setlist': 0, 'preset': 95, 'name': 'New Preset', 'damaged': True}]
    assert rig.until(lambda: damage(rig)) == ['The preset at 095 in ONE is damaged. You can replace it with another one.']
    rig.fake.lose_link(away=0.1)
    rig.until(lambda: rig.posts('usage')[-1]['read']['state'] == 'off')
    rig.known()
    rig.pages.handle({'type': 'ready', 'page': 'workbench'})
    assert len(damage(rig)) == 1 and not sent(rig.fake, blob)
    rig.ask('clear', {'slots': [3]})
    assert '095 New Preset: is damaged: it may use one' in rig.until(lambda: use.asks(rig))[-1]['detail']


def test_one_bad_reading_is_no_damage(rigs):
    rig = rigs(irs=use.IRS, presets={(0, 0): use.preset((10, 1)), (0, 4): use.preset((use.IR, 3))})
    right, given = rig.fake._read_stored, []

    def once(p):
        blob = right(p)
        if blob and p[use.K.PRESET] == 4 and not given:
            given.append(blob)
            return cut(blob)
        return blob
    rig.known()
    rig.fake.serve(use.Service.LIBRARIAN, Lib.READ_PRESET, once)
    rig.area._use.restart()
    rig.until(lambda: given and rig.area._use.complete, 20)
    assert not rig.area._use.damaged() and not damage(rig) and use.uses(rig.posts('usage')[-1]) == {(0, 4): [3]}


def test_a_replaced_one_is_forgotten(rigs):
    rig = rigs(irs=use.IRS, presets={(0, 0): use.preset((10, 1))})
    put(rig.fake, 0, 95)
    rig.known()
    rig.session.client.write_stored_preset(0, 95, 'Good', use.preset((use.IR, 2)))
    rig.until(lambda: not rig.posts('usage')[-1]['read']['unread'] and use.uses(rig.posts('usage')[-1]) == {(0, 95): [2]}, 20)
    assert rig.area._use.damaged() == {}


def loads(rig):
    return [(p[use.K.SETLIST], p[use.K.PRESET]) for _, cmd, p in list(rig.fake.requests) if cmd == Ed.LOAD_PRESET]


@pytest.mark.parametrize('known', [True, False])
@pytest.mark.parametrize('asked', ['next', {'setlist': 0, 'number': 1}])
def test_a_damaged_preset_is_loaded_only_when_the_player_says_so(rigs, asked, known):
    rig = rigs(irs=use.IRS, presets={(0, 0): use.preset((10, 1)), (0, 2): use.preset((10, 1))})
    put(rig.fake, 0, 1)
    if known:
        rig.known()
    else:
        rig.listed()
        rig.area._use.unknown = lambda spot: True
    rig.ask('preset', asked)
    question = rig.until(lambda: use.asks(rig))[-1]
    assert question['text'] == 'The preset at 001 in ONE is damaged. Load it all the same?' and loads(rig) == []
    use.answer(rig, 1)
    rig.ask('preset', {'setlist': 0, 'number': 2})
    rig.until(lambda: loads(rig) == [(0, 2)])
    use.answer(rig, 0)                                  # (that question is void)
    rig.until(lambda: rig.session.view.place.number == 2)
    rig.ask('preset', {'setlist': 0, 'number': 1})
    rig.until(lambda: len(use.asks(rig)) == 2)
    use.answer(rig, 0)
    rig.until(lambda: loads(rig) == [(0, 2), (0, 1)])
    rig.until(lambda: DAMAGED in rig.notices())
    assert rig.session.view.connected and rig.session.view.preset is None
    rig.fake.foot_preset(0, 2)
    rig.until(lambda: rig.session.view.preset is not None and rig.session.view.place.number == 2)


@pytest.mark.parametrize('foot', [lambda fake: fake.foot_preset(0, 2), lambda fake: fake.foot_value(1, 1, 0.625)], ids=['another preset', 'a change'])
def test_the_yes_to_a_damaged_preset_is_void_after_something_at_the_unit(rigs, foot):
    rig = rigs(irs=use.IRS, presets={(0, 0): use.preset((10, 1)), (0, 2): use.preset((10, 1))})
    put(rig.fake, 0, 1)
    rig.known()
    rig.ask('preset', 1)
    rig.until(lambda: use.asks(rig))
    before = rig.session.view.undo.loads, rig.session.moves
    foot(rig.fake)
    rig.until(lambda: (rig.session.view.undo.loads, rig.session.moves) != before)
    use.answer(rig, 0)
    rig.until(lambda: any(text.startswith('The preset was not loaded') for text in rig.notices()))
    assert loads(rig) == []


def test_a_floor_that_starts_on_a_damaged_preset_says_what_to_do(rigs):
    rig = rigs(presets={(0, 0): use.preset((10, 1))})
    blob, rig.fake.buffer = rig.fake.buffer, cut(rig.fake.buffer)
    rig.fake.lose_link()
    rig.until(lambda: rig.session.view.problem == DAMAGED)
    rig.fake.buffer = blob                              # (another one chosen at the unit)
    rig.until(lambda: rig.session.view.connected)


@pytest.mark.parametrize('bad', [True, False])
def test_a_capture_can_still_be_taken_off(rigs, bad):
    rig = rigs(presets={(0, 0): use.preset((10, 1)), (0, 3): use.preset((library.FULL, 2))})
    put(rig.fake, 0, 95, name='Lead')
    if not bad:                                         # (one that was not read still stands in the way)
        rig.fake.presets[0, 95] = StoredPreset('Lead', b'')
    rig.known()
    rig.area._players.read(rig.session.client, rig.area._gone)
    free, held = (rig.area._players.users(n, 'full') for n in (5, 2))
    assert free['state'] == ('known' if bad else 'unknown') and (not bad or free['presets'] == [] and '003' in held['presets'][0])


# ------------------------------------------------------------------------------------------------- files

@pytest.mark.parametrize('kind, name', [('exportSetlist', 's.hls'), ('exportBundle', 'b.hlb')])
def test_an_export_names_it_and_has_the_rest(rig, kind, name):
    blob = put(rig.fake, 0, 95)
    said = rig.pick(kind, rig.folder / name)[-1]
    assert said.startswith('Not exported, because damaged: 095 in ONE. ') and f"{3 if kind == 'exportSetlist' else 6} presets exported" in said
    assert hxfiles.DAMAGED.encode() not in (rig.folder / name).read_bytes() and not sent(rig.fake, blob)


def test_presets_picked_in_the_list_go_out_without_it(rig):
    blob, folder, file = put(rig.fake, 0, 95), rig.folder / 'out', rig.folder / 'p.hlx'
    folder.mkdir()
    assert rig.pick('exportSeveral', folder, places=files.places((0, 1), (0, 95)))[-1] == \
        'Not exported, because damaged: 095 in ONE. 1 preset exported to out.'
    assert [path.name for path in folder.iterdir()] == ['001 Made 0-1.hlx']
    assert rig.pick('exportStored', file, places=files.places((0, 95)))[-1] == 'Not exported, because damaged: 095 in ONE. Nothing was exported.'
    assert not file.exists() and not sent(rig.fake, blob)


def test_a_file_can_take_its_place_and_the_question_says_so(rig):
    blob = put(rig.fake, 0, 95)
    said = rig.pick('importPresets', files.hlx(rig, 'New A', 0.7), to=files.places((0, 95))[0], buttons=[0])
    assert 'New A takes the place of New Preset (damaged)' in rig.dialogs[0]['detail'] and said[-1].startswith('1 of 1 preset')
    assert not presetstore.damaged(rig.fake.presets[0, 95].blob) and not sent(rig.fake, blob)


def test_a_backup_keeps_its_bytes_where_hx_edit_sees_an_empty_place(rig):
    blob, path = put(rig.fake, 0, 95), rig.folder / 'f.hxb'
    assert rig.pick('backup', path)[-1].startswith('Damaged, so only kept as raw bytes: 095 in ONE. Backup made: 6 presets')
    found = hxbackup.read(path.read_bytes())
    assert found.setlists[0].damaged == {95: ('New Preset', blob)} and found.setlists[0].presets[95] is None and not found.setlists[1].damaged
    parts = dict(hxbackup.unpack(path.read_bytes())[0])
    one, other = (json.loads(parts[f'SL{n:02d}'])['data'] for n in (0, 1))
    assert one['presets'][95] == {} and set(one) == {'meta', 'presets'} and other['meta'] == {'name': 'TWO'}
    assert hxbackup.write(found) == path.read_bytes()
    (rig.folder / 'out').mkdir()
    assert rig.pick('extractBackup', path, rig.folder / 'out')[-1].startswith('Damaged in the backup, so left out: 095 in ONE. 6 presets')


def test_a_backup_keeps_the_bytes_of_a_preset_no_file_can_hold(rig):
    blob = S.blob({**tone_models.sections(), 0: S.chain({1: S.block(999, 0.5)})})
    rig.fake.presets[0, 1] = StoredPreset('Odd', blob)
    path = rig.folder / 'f.hxb'
    said = rig.pick('backup', path)[-1]
    assert said.startswith('Kept only as raw bytes: 001 in ONE. Backup made: 5 presets')
    assert 'amaged' not in said and 'could not be read' not in said
    found = hxbackup.read(path.read_bytes())
    assert found.setlists[0].damaged == {1: ('Odd', blob)} and found.setlists[0].presets[1] is None and not sent(rig.fake, blob)


@pytest.mark.parametrize('held', [{'x': {}}, {'3': {'name': 'A', 'data': 'zz'}}, {'3': 5}, [1]])
def test_nonsense_in_that_part_of_a_backup(held):
    with pytest.raises(hxfiles.FileProblem):
        hxfiles.FileSetlist.read({'meta': {'name': 'A', hxfiles.DAMAGED: held}, 'presets': []})


def test_a_restore_replaces_it(rig):
    path, *_ = files.a_backup(rig)
    spot = next((s, n) for s, setlist in enumerate(hxbackup.read(path.read_bytes()).setlists) for n, preset in enumerate(setlist.presets) if preset)
    blob = put(rig.fake, *spot, name='Cut')
    put(rig.fake, 0, 95)
    said = rig.pick('restoreBackup', path, buttons=[0, 0])
    assert said[-1].startswith('Restored') and 'Not restored' not in said[-1]
    assert not presetstore.damaged(rig.fake.presets[spot].blob) and not sent(rig.fake, blob)
    assert 'Cut (damaged)' in rig.dialogs[1]['detail'] and presetstore.damaged(rig.fake.presets[0, 95].blob)
    own = hxbackup.read(next((rig.folder / 'data' / 'backups').glob('*.hxb')).read_bytes())
    assert own.setlists[spot[0]].damaged[spot[1]] == ('Cut', blob)


def test_a_damaged_one_of_a_backup_is_not_put_on_the_floor(rig):
    path, *_ = files.a_backup(rig)
    held = hxbackup.read(path.read_bytes())
    blob = cut(rig.fake.presets[0, 0].blob)
    first = held.setlists[0]
    bad = hxfiles.FileSetlist(first.name, (None,) + first.presets[1:], {0: ('Cut', blob)})
    path.write_bytes(hxbackup.write(hxbackup.Backup((bad, *held.setlists[1:]), held.irs, held.settings, (), held.made)))
    before = rig.fake.presets[0, 0]
    rig.pick('restoreBackup', path, buttons=[0, 0])
    assert 'ONE 000 (damaged in the backup)' in rig.dialogs[1]['detail'] and rig.fake.presets[0, 0] == before and not sent(rig.fake, blob)


def test_an_import_over_it_keeps_a_copy(rig):
    blob = put(rig.fake, 0, 0)
    rig.pick('importPresets', files.hlx(rig, 'New', 0.77), buttons=[0])
    assert rig.held(0, 0) == ('New', 0.77) and [f.read_bytes() for f in rig.kept.glob('*')] == [blob]


# ------------------------------------------------------------------------------------------------- copied, moved, renamed

def test_a_damaged_preset_is_not_copied(desk):
    blob = put(desk.fake, 1, 5)
    asked = desk.place('paste', **{'from': [places.at(1, 5), places.at(0, 1)], 'to': places.at(1, 7)})
    assert '005 in TWO is damaged: it is not pasted.' in asked['lines'] and asked['title'] == 'Paste 1 preset?'
    assert desk.go()['ok'] and (1, 7) not in desk.fake.presets and desk.fake.presets[1, 8].name == 'Second'
    for what, target in (('paste', {'to': places.at(1, 9)}), ('insert', {'at': places.at(1, 3)})):
        said = desk.place(what, **{'from': [places.at(1, 5)], **target})
        assert said['what'] == 'no' and said['text'] == '005 in TWO is damaged. Replace it with another preset instead.'
    assert not sent(desk.fake, blob)


def test_a_paste_over_it_says_so_and_keeps_a_copy(desk):
    blob = put(desk.fake, 1, 5)
    asked = desk.place('paste', **{'from': [places.at(0, 1)], 'to': places.at(1, 5)})
    assert 'It replaces the damaged \u201cNew Preset\u201d.' in asked['lines'][0]
    assert desk.go()['ok'] and list(desk.copies().values()) == [blob] and desk.fake.presets[1, 5].name == 'Second'


def test_a_paste_before_it_replaces_it_and_moves_no_damaged_bytes(desk):
    places.row(desk, 'A', 'B', 'C', 'D', 'E')
    blob = put(desk.fake, 2, 3)
    after = desk.fake.presets[2, 4]
    asked = places.insert(desk, 1)
    assert 'The damaged preset at 003 is replaced.' in asked['lines'] and not any('pushed off' in line for line in asked['lines'])
    assert desk.go()['ok'] and not sent(desk.fake, blob)
    assert places.names(desk) == ['A', 'Second', 'B', 'C', 'E'] and desk.fake.presets[2, 4] == after and blob in desk.copies().values()


def test_a_move_past_it_is_refused(desk):
    places.row(desk, 'A', 'B', 'C', 'D', 'E')
    blob = put(desk.fake, 2, 3)
    before = dict(desk.fake.presets)
    said = places.move(desk, [1], 4, after=True)
    assert said['text'] == '003 in THREE is damaged and would have to move. Replace it with another preset first.'
    assert desk.fake.presets == before and not sent(desk.fake, blob)
    assert places.move(desk, [0], 2)['what'] == 'ask'


def test_it_is_not_renamed(desk):
    blob = put(desk.fake, 1, 5)
    assert 'damaged' in desk.place('rename', **places.at(1, 5), name='Other')['text'] and not sent(desk.fake, blob)


def test_a_save_the_floor_cut_short_is_told(desk):
    right = desk.fake._store

    def short(p):
        right(p)
        held = desk.fake.presets[p[use.K.SETLIST], p[use.K.PRESET]]
        held.blob = cut(held.blob)
    desk.fake.serve(use.Service.EDITOR, Ed.STORE_BUFFER, short)
    view = desk.session.view
    desk.session.ask(lambda: desk.session.save((0, 0, view.undo.loads)))
    desk.until(lambda: 'The Floor did not store the preset. Save it again.' in desk.said())


# ------------------------------------------------------------------------------------------------- Levels

def test_a_scan_leaves_it_out(tmp_path):
    rig = levels.Rig(tmp_path)
    try:
        put(rig.fake, 0, 2)
        rig.area._damaged = lambda setlist, number: presetstore.damaged(rig.fake.presets[setlist, number].blob)
        rig.open()
        rig.scan([0, 1, 2])
        rig.done('Measured')
        assert {row['preset'] for row in rig.level()['rows']} == {0, 1}
        assert any(line['message'].get('text') == 'Not measured, because damaged: 002 in ONE.' for line in list(rig.lines) if line['type'] == 'post')
        rig.scan([2])
        rig.until(lambda: sum('Not measured' in str(line) for line in list(rig.lines)) == 2)
        assert not rig.level().get('running') and (0, 2) not in [(rig.fake.setlist, rig.fake.preset)]
    finally:
        rig.end()


def test_the_level_page_knows_the_damaged_ones(tmp_path):
    from hxhost import main
    areas = {type(area).__name__: area for area in library_areas(tmp_path, main)}
    assert areas['LevelsArea']._damaged == areas['LibraryArea'].damaged


def library_areas(folder, main):
    from fakefloor import FAST
    from hxhost.choices import Choices
    from hxhost.floorfacts import FloorFacts
    from hxhost.floorjobs import FloorJobs
    from made_up import floor
    from types import SimpleNamespace
    transport = floor().transport(FAST)
    files_ = SimpleNamespace(models=tone_models.catalog(), choices=Choices(folder / 'data'))
    return main.make_areas(FloorJobs(transport), FloorFacts(transport), files_, folder / 'data')
