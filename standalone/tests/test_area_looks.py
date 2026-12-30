"""Change look through the host: a draft until the preset is saved, and steps of its undo history."""
import json
import time

import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.area_places import PlacesArea
from hxhost.floorjobs import FloorJobs
from hxhost.kept import Kept
from hxhost.protocol import Ed, Lib
from settings_rig import Unbound
import floor_presets
import focus_view
from fakefloor.floor import StoredPreset
from made_up import floor

HERE = {'setlist': 0, 'number': 0}


@pytest.fixture
def host(tmp_path):
    host = Unbound(tmp_path, look=lambda: told.append(1))
    told = host.told = []
    yield host
    host.end()


def scene(host, number=0):
    return (host.last('look')['presets'].get(f'0:{number}') or {}).get('scene') if host.last('look') else None


def look(host, name, number=0):
    host.ask('look', {'scope': 'preset', 'preset': {'setlist': 0, 'number': number}, 'scene': name})


def stored(host, setlist, number, name):
    """The preset is saved, as Save or the unit does it."""
    session = host.areas[2].session
    session.ask(lambda: session._client.store_edit_buffer(setlist, number, name))


def kept(host):
    while True:
        try:
            return json.loads(host.choices.file.read_text(encoding='utf-8'))
        except PermissionError:                         # (Windows, while the file is being replaced)
            time.sleep(0.01)


def test_a_look_is_a_draft_and_a_step(host):
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk' and host.state()['undoAt'] == 1 and host.state()['changed'])
    assert 'presetLooks' not in kept(host) and kept(host)['presetLookDraft']['key'] == '0:0' and host.told
    look(host, 'aurora')
    host.until(lambda: scene(host) == 'aurora' and host.state()['undoAt'] == 2)
    host.ask('undo')
    host.until(lambda: scene(host) == 'dusk' and host.state()['undoAt'] == 1)
    host.ask('undo')
    host.until(lambda: scene(host) is None and host.state()['undoAt'] == 0 and not host.state().get('changed'))
    host.ask('redo')
    host.until(lambda: scene(host) == 'dusk')
    assert not {Ed.WRITE_BUFFER, Ed.WRITE_SETTING} & {c for _, c, _ in host.fake.requests}


def test_a_save_keeps_it_and_undo_after_it_is_a_draft_again(host):
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk')
    stored(host, 0, 0, 'First')
    host.until(lambda: kept(host).get('presetLooks', {}).get('0:0', {}).get('scene') == 'dusk')
    assert kept(host)['presetLookDraft'] is None
    host.ask('undo')
    host.until(lambda: scene(host) is None and kept(host)['presetLookDraft'] == {'key': '0:0', 'look': None})
    host.ask('preset', 'next')
    host.until(lambda: scene(host) == 'dusk' and kept(host)['presetLookDraft'] is None)


def test_another_place_gets_it_and_the_first_keeps_its_own(host):
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk')
    stored(host, 0, 7, 'Copy')
    host.until(lambda: scene(host, 7) == 'dusk' and scene(host) is None)
    assert list(kept(host)['presetLooks']) == ['0:7'] and kept(host)['presetLooks']['0:7']['name'] == 'Copy'


def test_another_preset_drops_it(host):
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk')
    host.fake.foot_preset(0, 1)
    host.until(lambda: scene(host) is None and host.state()['preset']['number'] == 1)
    assert not kept(host).get('presetLooks')
    look(host, 'dusk')                                      # (for the preset before: refused)
    look(host, 'aurora', 1)
    host.until(lambda: scene(host, 1) == 'aurora')
    assert scene(host) is None


def test_a_default_is_kept_at_once_and_is_no_step(host):
    host.ask('look', {'scope': 'default', 'category': 'default', 'scene': 'dusk'})
    host.until(lambda: host.last('look') and host.last('look')['assign']['default'] == 'dusk')
    assert host.state()['undoAt'] == 0 and kept(host)['floorLook']['assign']['default'] == 'dusk'


def test_a_new_name_goes_with_the_look(host):
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk')
    stored(host, 0, 0, 'First')
    host.until(lambda: kept(host).get('presetLooks'))
    stored(host, 0, 0, 'Other')
    host.until(lambda: kept(host)['presetLooks']['0:0']['name'] == 'Other')


@pytest.mark.parametrize('wrong', [None, 'dusk', {}, {'scope': 'preset', 'preset': HERE, 'scene': 'none such'}])
def test_what_is_no_look_changes_nothing(host, wrong):
    host.ask('look', wrong)
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk')
    assert host.state()['undoAt'] <= 1 and host.notices() == []


def test_the_app_is_told_that_the_look_is_lost_and_whether_only_that(host):
    look(host, 'dusk')
    host.until(lambda: host.state().get('lookUnsaved') == 'only')
    host.fake.foot_value(1, 1, 0.9)
    host.until(lambda: host.state().get('lookUnsaved') == 'too')
    stored(host, 0, 0, 'First')
    host.until(lambda: not host.state().get('changed') and 'lookUnsaved' not in host.state())


def test_the_end_drops_a_draft_and_tells_the_live_look(host):
    look(host, 'dusk')
    host.until(lambda: scene(host) == 'dusk')
    told = len(host.told)
    host.end()
    assert kept(host)['presetLookDraft'] is None and len(host.told) == told + 1
    host.end = lambda: None


def test_a_draft_left_by_a_crash_is_gone_at_the_start(tmp_path):
    (tmp_path / 'settings.json').write_text(json.dumps({'presetLookDraft': {'key': '0:0', 'look': {'name': 'First', 'scene': 'dusk'}}}))
    host = Unbound(tmp_path)
    assert kept(host)['presetLookDraft'] is None
    host.end()


class WithPlaces(Unbound):
    def __init__(self, folder):
        self.folder, self.told = folder, []
        fake = floor()
        fake.presets[0, 2] = StoredPreset('Third', fake.presets[0, 0].blob)
        super().__init__(folder, fake, look=lambda: self.told.append(1))

    def more_areas(self, transport):
        return [PlacesArea(Kept(self.folder / 'kept'), FloorJobs(transport))]

    def places(self, what, **value):
        before = len(self.posts('places'))
        self.ask('places', {'what': what, **value})
        return self.until(lambda: [m for m in self.posts('places')[before:] if m['what'] in ('copied', 'ask', 'no', 'done')])[-1]

    def go(self, asked):
        assert asked['what'] == 'ask', asked
        return self.places('go', ticket=asked['ticket'])

    def names(self):
        return [self.fake.presets[0, n].name if (0, n) in self.fake.presets else '' for n in range(128)]

    def have(self, **looks):
        """Looks saved with presets, each with its number as a reading of the Floor's list gave it."""
        self.choices.save({'presetLooks': {f'0:{n[1:]}': {'name': self.names()[int(n[1:])], 'scene': scene, 'blocks': {}, 'floor': int(n[1:])}
                                           for n, scene in looks.items()}})

    def read(self):
        """The looks as they go to the Floor after a reading: {place: scene}, each on the preset that has its name."""
        lists = {0: list(enumerate(self.names()))}
        looks, _ = floor_presets.rekey(focus_view.preset_looks(self.choices.settings), lists)
        return {n: look['scene'] for key, look in looks.items() if (n := floor_presets.number_for(key, look, lists)) is not None}


@pytest.fixture
def places(tmp_path):
    host = WithPlaces(tmp_path)
    yield host
    host.end()


def test_the_looks_go_with_presets_that_are_moved(places):
    places.have(n1='dusk', n2='aurora')
    names = places.names()[:3]
    assert places.go(places.places('move', **{'from': [{'setlist': 0, 'number': 1}], 'at': {'setlist': 0, 'number': 2}, 'after': True}))['ok']
    assert places.names()[:3] == [names[0], names[2], names[1]]
    places.until(lambda: places.read() == {1: 'aurora', 2: 'dusk'} and places.told)
    assert (scene(places, 1), scene(places, 2)) == ('aurora', 'dusk')


def test_a_move_that_is_put_back_leaves_the_looks(places):
    places.have(n1='dusk', n2='aurora')
    asked = places.places('move', **{'from': [{'setlist': 0, 'number': 1}], 'at': {'setlist': 0, 'number': 2}, 'after': True})
    places.fake.refuse(Lib.WRITE_PRESET)
    assert not places.go(asked)['ok']
    assert places.read() == {1: 'dusk', 2: 'aurora'}


def test_the_looks_go_with_presets_that_make_room(places):
    places.have(n1='dusk', n2='aurora')
    names = places.names()[:3]
    places.places('copy', **{'from': [{'setlist': 0, 'number': 0}]})
    asked = places.places('insert', **{'from': [{'setlist': 0, 'number': 0}], 'at': {'setlist': 0, 'number': 1}, 'after': False})
    assert places.go(asked)['ok'] and places.names()[:4] == [names[0], names[0], names[1], names[2]]
    places.until(lambda: places.read() == {2: 'dusk', 3: 'aurora'})


def test_the_look_goes_with_a_new_name_of_a_preset_that_is_not_loaded(places):
    places.have(n1='dusk')
    assert places.go(places.places('rename', setlist=0, number=1, name='Newer'))['ok'] and places.names()[1] == 'Newer'
    places.until(lambda: places.read() == {1: 'dusk'})


def test_undo_after_save_as_takes_the_look_back_where_the_preset_is_now(host):
    look(host, 'dusk')
    look(host, 'aurora')
    host.until(lambda: scene(host) == 'aurora' and host.state()['undoAt'] == 2)
    stored(host, 0, 7, 'Copy')
    host.until(lambda: scene(host, 7) == 'aurora' and scene(host) is None)
    host.ask('undo')
    host.until(lambda: host.state()['undoAt'] == 1)
    host.until(lambda: scene(host, 7) == 'dusk' and scene(host) is None and host.state()['changed'])
    assert kept(host)['presetLookDraft']['look']['name'] == 'Copy'
    host.ask('redo')
    host.until(lambda: scene(host, 7) == 'aurora' and kept(host)['presetLookDraft'] is None)
