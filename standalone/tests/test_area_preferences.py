"""The Preferences window's asks through the host: each choice is kept, shown at once where it can be, and put back."""
import json

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import nam_catalog
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost import choices, tonekey
from hxhost.area_preferences import NOT_KEPT, PreferencesArea
from hxhost.choices import Choices
from hxhost.placeword import place_word
from hxhost.preferences import KEY_NOT_KEPT, NO_KEY
from hxhost.tonekey import ToneKey
from settings_rig import Unbound


class Rig(Unbound):
    def more_areas(self, transport):
        self.gears, self.tools = [], 0

        def gear(choice, then):
            self.gears.append(choice)
            self.choices.put({'showGearAs': choice, 'realNames': choice != 'helix-3d'})
            then()

        def tools():
            self.tools += 1
        return [PreferencesArea(self.choices, gear, tools)]

    def views(self):
        return [line for line in list(self.out.lines) if line['type'] == 'preferences']

    def do(self, what, **more):
        """Asks and waits for the window's next line."""
        before = len(self.views())
        self.ask('preferences', {'what': what, **more})
        return self.until(lambda: self.views()[before:])[-1]

    def set(self, name, value):
        return self.do('set', name=name, value=value)['preferences']

    def pick(self, kind, id, path):
        before = len(self.views())
        self.ask('chosen', {'kind': kind, 'id': id, 'paths': [str(path)]})
        return self.until(lambda: self.views()[before:])[-1]

    def kept(self):
        return json.loads(self.choices.file.read_text(encoding='utf-8'))


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.delenv('HX_UNBOUND_FLOOR', raising=False)
    monkeypatch.delenv('HX_LIVE_JSON', raising=False)
    monkeypatch.delenv('T3K_PUBLISHABLE_KEY', raising=False)
    monkeypatch.setattr(nam_catalog, 'REAL_GEAR_HOME', tmp_path / 'no art')
    host = Rig(tmp_path / 'data')
    yield host
    host.end()


def test_the_window_is_told_every_choice_as_it_stands(host):
    shown = host.do('read')['preferences']
    assert {name: shown[name] for name in ('layout', 'drawerWidth', 'scenePin', 'numbering', 'blockNames', 'irChannel', 'linkBridge')} == {
        'layout': 'workbench', 'drawerWidth': 328, 'scenePin': True, 'numbering': 'number', 'blockNames': True, 'irChannel': 'left', 'linkBridge': False}
    assert shown['levels'] == {'metric': 'lufs', 'target': 'middle', 'custom': None, 'snapshots': 'all'}
    assert shown['gear']['chosen'] == 'helix-3d' and shown['gear']['missing'] == ['real-named', 'real-plain']
    assert shown['art'] == {part: {'path': None, 'there': False} for part in ('models', 'captures', 'scenes')}
    assert host.writes() == []


@pytest.mark.parametrize('name, value, field', [('layout', 'stage', 'layout'), ('drawerWidth', 444, 'drawerWidth'), ('scenePin', False, 'scenePin')])
def test_the_workbenchs_shape_changes_at_once_and_is_kept(host, name, value, field):
    assert host.set(name, value)[name] == value
    assert host.last('options')[field] == value
    assert getattr(Choices(host.choices.folder), 'options')()['options'][field] == value


def test_numbers_and_block_names_are_in_the_pages_state(host):
    assert (host.state()['numbering'], host.state()['blockNames']) == ('number', True)
    host.set('presetNumbering', 'bank')
    host.until(lambda: place_word(5) == '02B')
    host.set('blockNames', False)
    host.until(lambda: (host.state()['numbering'], host.state()['blockNames']) == ('bank', False))
    assert host.kept()['presetNumbering'] == 'bank'


def test_the_levels_choices_keep_the_sounds_own_offsets(host):
    offsets = {'0:1:A:0': {'dB': 1.5, 'when': ''}}
    host.choices.keep('prefs', {'levels': {'offsets': offsets, 'signal': 'guitar:x'}})
    host.set('levels', {'metric': 'peak', 'snapshots': '4'})
    shown = host.set('levels', {'target': 'custom', 'custom': -18})['levels']
    assert shown == {'metric': 'peak', 'target': 'custom', 'custom': -18.0, 'snapshots': '4'}
    levels = host.last('prefs')['levels']
    assert levels['offsets'] == offsets and levels['signal'] == 'guitar:x'


def test_gear_is_shown_as_chosen_and_the_floors_names_are_said(host):
    host.do('read')
    assert host.set('gear', 'real-3d')['gear']['chosen'] == 'real-3d' and host.gears == ['real-3d']


@pytest.mark.parametrize('name, value', [('layout', 'classic'), ('gear', 'x'), ('presetNumbering', 1), ('blockNames', 0), ('blockNames', 'x'), ('irChannel', None),
                                         ('levels', {'offsets': {}}), ('levels', {'custom': 5}), ('levels', {}), ('levels', 1), ('presetPins', []),
                                         ('floorLook', {}), ('forget', 'presetLooks'), (None, None), ([], [])])
def test_what_is_no_choice_changes_nothing(host, name, value):
    before = dict(host.choices.settings)
    host.set(name, value)
    assert host.choices.settings == before and host.gears == []


def test_a_folder_of_pictures_is_taken_and_forgotten(host, tmp_path):
    (tmp_path / 'art').mkdir()
    line = host.pick('prefFolder', 'models', tmp_path / 'art')
    assert 'no pictures' in line['note'] and line['preferences']['art']['models']['path'] is None
    (tmp_path / 'art' / 'x.png').write_bytes(b'x')
    line = host.pick('prefFolder', 'models', tmp_path / 'art')
    assert line['note'] == '' and line['preferences']['art']['models'] == {'path': str(tmp_path / 'art'), 'there': True}
    assert host.kept()['focusArt'] == {'models': str(tmp_path / 'art')}
    assert host.set('forget', 'models')['art']['models']['path'] is None
    assert host.kept()['focusArt'] is None


def test_the_tools_folder_and_the_developer_file_are_checked(host, tmp_path):
    line = host.pick('prefFolder', 'floorTools', tmp_path)
    assert 'not in that folder' in line['note'] and host.tools == 0
    tools = tmp_path / 'hx-unbound-floor'
    (tools / 'helix-floor' / 'floor' / 'auto').mkdir(parents=True)
    (tools / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').write_text('')
    assert 'older than this editor needs' in host.pick('prefFolder', 'floorTools', tools)['note'] and host.tools == 0
    (tools / 'helix-floor' / 'floor' / 'store_input.py').write_text('CONTRACT = 7\n')
    shown = host.pick('prefFolder', 'floorTools', tools)['preferences']['tools']
    assert shown == {'path': str(tools), 'there': True, 'used': str(tools.resolve())} and host.tools == 1
    file = tmp_path / 'x.live.json'
    file.write_text('[]')
    assert '.live.json' in host.pick('prefFile', 'floorLiveJson', file)['note']
    file.write_text('{"fs_tab": "0x1"}')
    assert host.pick('prefFile', 'floorLiveJson', file)['preferences']['developerFile'] == {'path': str(file), 'there': True, 'used': str(file)}


def test_the_tone3000_key_is_kept_and_never_told_again(host, caplog, monkeypatch):
    caplog.set_level('DEBUG')
    made_up, kept = 't3k_pub_made-up', ToneKey(host.choices.folder)
    assert host.do('read')['preferences']['toneKey'] == {'from': '', 'own': False}
    line = host.do('set', name='toneKey', value='t3k_sec_made-up')
    assert line['note'] == NO_KEY and kept.read() == ''
    assert host.do('set', name='toneKey', value=5)['note'] == NO_KEY
    line = host.do('set', name='toneKey', value=made_up)
    assert (line['note'], line['preferences']['toneKey'], kept.read()) == ('', {'from': 'own', 'own': True}, made_up)
    host.do('defaults')
    assert kept.read() == made_up
    monkeypatch.setattr(tonekey, 'put_in_place', lambda *_: (_ for _ in ()).throw(OSError('no space')))
    assert host.do('set', name='toneKey', value=made_up + '2')['note'] == KEY_NOT_KEPT and kept.read() == made_up
    assert host.set('forget', 'toneKey')['toneKey'] == {'from': '', 'own': False} and kept.read() == ''
    assert 'made-up' not in json.dumps(host.out.lines) + caplog.text + json.dumps(host.choices.settings)


def test_the_defaults_are_the_programs_own_choices_only(host):
    fresh = host.do('read')['preferences']
    theirs = {'presetPins': ['0:3'], 'presetLooks': {'0:1': {}}, 'floorLook': {'default': 'x'}, 'realGearArt': {'folder': 'F', 'variant': 'named'},
              'looksBroughtOver': True, 'choicesBroughtOver': True}
    host.choices.save(theirs)
    offsets = {'0:1:A:0': {'dB': 1.5, 'when': ''}}
    host.choices.keep('prefs', {'levels': {'offsets': offsets, 'metric': 'peak'}})
    for name, value in (('layout', 'stage'), ('drawerWidth', 500), ('scenePin', False), ('presetNumbering', 'bank'), ('blockNames', False),
                        ('irChannel', 'both'), ('linkBridge', True), ('gear', 'real-3d')):
        host.set(name, value)
    host.ask('preferences', {'what': 'defaults'})
    host.until(lambda: {**host.views()[-1]['preferences'], 'gear': None} == {**fresh, 'gear': None})
    host.until(lambda: host.state()['numbering'] == 'number' and host.last('options')['layout'] == 'workbench')
    assert {name: host.kept()[name] for name in theirs} == theirs and place_word(5) == '005'
    assert host.last('prefs')['levels']['offsets'] == offsets and host.last('prefs')['levels']['metric'] == 'lufs'
    assert host.gears[-1] == 'helix-3d' and host.writes() == []


def test_a_disk_that_takes_nothing_is_said(host, monkeypatch):
    def full(part, file):
        raise OSError('no space')
    monkeypatch.setattr(choices, 'put_in_place', full)
    line = host.do('set', name='layout', value='stage')
    assert line['note'] == NOT_KEPT and line['preferences']['layout'] == host.last('options')['layout'] == 'stage'


def test_it_works_without_a_floor(tmp_path):
    lines = []
    area = PreferencesArea(Choices(tmp_path), lambda choice, then: then())
    area.send, area.post, area.refresh = lines.append, lambda *_: None, lambda: None
    area.own['preferences']('workbench', {'what': 'read'})
    area.own['preferences']('workbench', {'what': 'set', 'name': 'irChannel', 'value': 'both'})
    assert [line['preferences']['irChannel'] for line in lines] == ['left', 'both']


def test_the_ok_to_the_settings_question_needs_no_floor(tmp_path):
    area = PreferencesArea(Choices(tmp_path), lambda choice, then: then())
    assert 'answer:settings' in area.own and 'answer:settings' not in area.asks


def test_a_damaged_settings_file_is_told_once(tmp_path, monkeypatch):
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / 'settings.json').write_bytes(b'{"presetPins"')
    host = Rig(tmp_path / 'data')
    try:
        def asked():
            return [line for line in list(host.out.lines) if line['type'] == 'ask']
        host.until(asked)
        host.ask('chosen', {'kind': 'answer', 'id': asked()[0]['id'], 'button': 0})
        host.set('blockNames', False)
        assert [(line['text'], line['buttons']) for line in asked()] == [(choices.DAMAGED, ['OK'])]
        assert not [line for line in list(host.out.lines) if line.get('message', {}).get('type') == 'notice']
    finally:
        host.end()
