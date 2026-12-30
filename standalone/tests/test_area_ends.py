"""A preset's own settings at its inputs and outputs, from the page's request to the Floor and back by one undo."""
import time

import pytest
import preset_samples as samples
import real_data
from fakefloor import FakeFloor
from fakefloor.floor import StoredPreset
from hxhost import area_ends as E
from hxhost import catalog as C
from hxhost.area_ends import EndsArea
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed
from hxhost.tone import DEFAULTS, SETTINGS
from made_models import blobs
from test_area_edit import Desk

INPUT, OUTPUT = 0, 9
RULES = {'odd_unit': {'format': '%.1f'}}


def made_settings():
    """Controls under the names a preset's settings go by; every range and word is made up, but the types."""
    def control(name, number):
        default = DEFAULTS[number]
        kind = 'switch' if isinstance(default, bool) else 'knob'
        return {'id': name, 'name': name.strip('@').title(), 'min': -100, 'max': 30000, 'default': default, 'display': 'odd_unit', 'kind': kind}
    parts = {'@global_params': 'global', '@powercab': 'powercab0', '@dt': 'dt0', '@variax': 'variax'}
    return {part: {name: control(name, number) for name, number in SETTINGS[key].items()} for part, key in parts.items()}


def made_floor(**changed):
    """The first preset with every setting of its own, its input and output as Multi."""
    parts = samples.sections()
    parts[5] = {number: samples.Raw(samples.pack(value)) for number, value in {**DEFAULTS, **{int(k[1:]): v for k, v in changed.items()}}.items()}
    blob, tools = samples.blob(parts), blobs()
    return FakeFloor(tools, {(0, 0): StoredPreset('First', blob), (0, 1): StoredPreset('Second', blob)}, tools.blank(blob))


class Ends(Desk):
    def __init__(self, said=(), **changed):
        fake = made_floor(**changed)
        fake.settings.update({E.POWERCAB_REMOTE: E.PRESET, E.DT_REMOTE: E.PRESET, E.VARIAX_SETTINGS: False, **dict(said)})
        super().__init__(fake)
        self.area.shown.models.settings, self.area.shown.models.every_control = made_settings(), RULES
        self.ends = EndsArea()
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, self.ends])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    def tabs(self, id):
        """{key: tab} with that input or output of path 1 selected."""
        self.ask('select', {'dsp': 0, 'id': id})
        self.until(lambda: self.shown() and self.shown()['id'] == id)
        return {tab['key']: tab for tab in self.shown()['tabs']}

    def shown(self):
        return self.posts('state')[-1]['state'].get('endSettings')

    def set(self, id, number, value, phase='single'):
        self.ask('endSetting', {'dsp': 0, 'id': id, 'key': f'setting{number}', 'value': value, 'phase': phase})

    def held(self, number):
        return Preset.decode(self.fake.buffer).settings[number]


@pytest.fixture
def open_desk():
    made = []

    def make(*asked, **more):
        made.append(Ends(*asked, **more))
        return made[-1]
    yield make
    for desk in made:
        desk.session.close()


def numbers(tab):
    return [int(p['id'][len('setting'):]) for p in tab['params']]


@pytest.mark.parametrize('mode, only', [(0, (253, 260)), (1, (254, 255, 256, 261)), (2, (257, 262))])
def test_the_powercabs_controls_are_those_of_its_mode(open_desk, mode, only):
    tab = open_desk(s252=mode, s380=0).tabs('outputA')['powercab']
    assert tab['note'] == '' and sorted(numbers(tab)) == sorted((252, 380, 258, 259, 263, *only))
    assert tab['values']['setting252'] == mode and tab['rules'] == RULES


def test_the_cab_selected_is_the_one_shown_and_set(open_desk):
    desk = open_desk(s252=1)
    assert 285 in numbers(desk.tabs('outputA')['powercab'])
    desk.set('outputA', 380, 1)
    assert 273 in numbers(desk.tabs('outputA')['powercab']) and 285 not in numbers(desk.tabs('outputA')['powercab'])
    desk.set('outputA', 273, -7)
    assert (desk.held(261), desk.held(273), desk.held(285)) == (-15.0, -7.0, -15.0) and type(desk.held(273)) is float
    desk.set('outputA', 285, -7)                                        # (not the one shown)
    assert desk.said() == [E.NOT_NOW] and desk.held(285) == -15.0


def test_a_change_is_the_whole_buffer_once_and_one_step(open_desk):
    desk = open_desk(s252=1)
    desk.tabs('outputA')
    desk.fake.requests.clear()
    was = desk.preset
    for phase, value in (('begin', -15.0), ('move', -12.0), ('end', -9.0)):
        desk.set('outputA', 285, value, phase)
    assert [c for c in desk.sent() if c != Ed.READ_SETTING] == [Ed.WRITE_BUFFER] and desk.held(285) == -9.0
    assert desk.session.view.undo.at == 1 and desk.shown()['tabs'][0]['values']['setting285'] == -9.0
    now, before = dict(desk.preset.settings), dict(was.settings)
    assert now.pop(285) != before.pop(285) and now == before
    desk.ask('undo')
    assert desk.preset.settings == was.settings and desk.session.view.undo.at == 0


@pytest.mark.parametrize('number, wrong', [(252, 1.5), (252, True), (252, 'a'), (285, 1e9), (285, float('nan')), (285, None)])
def test_what_does_not_fit_is_refused(open_desk, number, wrong):
    desk = open_desk(s252=1)
    desk.tabs('outputA')
    was = desk.fake.buffer
    desk.set('outputA', number, wrong)
    assert desk.said() == [E.NOT_THIS] and desk.fake.buffer == was


@pytest.mark.parametrize('remote, word', [(E.OFF, 'is Off'), (E.GLOBAL, 'is Global'), (None, 'did not say')])
def test_a_preset_whose_values_do_not_count_has_the_reason_and_no_controls(open_desk, remote, word):
    desk = open_desk({E.POWERCAB_REMOTE: remote})
    tabs = desk.tabs('outputA')
    assert word in tabs['powercab']['note'] and tabs['powercab']['params'] == [] and tabs['dt']['params']
    was = desk.fake.buffer
    desk.set('outputA', 252, 1)
    assert desk.said() == [E.NOT_NOW] and desk.fake.buffer == was


def test_remote_changed_at_the_floor_is_followed_and_never_written(open_desk):
    desk = open_desk({E.POWERCAB_REMOTE: E.OFF})
    assert desk.tabs('outputA')['powercab']['params'] == []
    desk.fake._put_setting(E.POWERCAB_REMOTE, E.PRESET)
    desk.until(lambda: desk.shown()['tabs'][0]['params'])
    assert Ed.WRITE_SETTING not in desk.sent()


def test_a_floor_without_these_settings_says_so(open_desk):
    desk = open_desk()
    desk.fake._editor[Ed.READ_SETTING] = _refuse
    assert desk.tabs('outputA')['powercab']['note'] == E.NOT_SAID


def _refuse(_):
    from fakefloor.floor import Refusal
    raise Refusal(-3)


def test_the_input_has_the_guitars_pad_and_impedance(open_desk):
    desk = open_desk()
    tabs = desk.tabs('inputA')
    assert numbers(tabs['guitar']) == [30, 134] and 45 in numbers(tabs['variax']) and 56 not in numbers(tabs['variax'])
    desk.set('inputA', 134, 2)
    desk.set('inputA', 30, 8)
    assert (desk.held(134), desk.held(30)) == (2, 8) and type(desk.held(30)) is int
    desk.ask('undo')
    desk.ask('undo')
    assert (desk.held(134), desk.held(30)) == (0, 0)


def test_global_variax_settings_hide_the_presets(open_desk):
    tab = open_desk({E.VARIAX_SETTINGS: True}).tabs('inputA')['variax']
    assert tab['note'] == E.VARIAX_GLOBAL and tab['params'] == []


@pytest.mark.parametrize('side, route, keys', [
    ('output', 1, ['powercab', 'dt']), ('output', 9, ['powercab', 'dt']), ('output', 5, []), ('output', 2, []),
    ('input', 1, ['guitar', 'variax']), ('input', 2, ['guitar']), ('input', 4, ['variax']), ('input', 6, []), ('input', 0, [])])
def test_only_the_ends_hx_edit_shows_them_at(side, route, keys):
    assert [tab.key for tab in E.tabs_of(side, route)] == keys


def test_a_block_has_none(open_desk):
    desk = open_desk()
    desk.tabs('outputA')
    desk.ask('select', {'dsp': 0, 'id': 'block0'})
    desk.until(lambda: desk.shown() is None)


def test_every_setting_has_its_control_in_hx_edits_files():
    models = C.load(real_data.path_of('HX_EDIT_DIR'))
    for tab in E.TABS:
        for part in tab.parts:
            assert set(SETTINGS[part]) <= set(models.settings[E.PART_MODELS[part]])
        assert set(tab.head) <= set(models.settings[E.GLOBALS])
    every = [p for part in models.settings.values() for p in part.values() if p['display']]
    assert all(models.rules_of(p['display']) for p in every if p['display'] != 'integer_slider')
    assert models.rules_of('integer_slider') == {'isDiscrete': True}


def test_the_presets_of_a_real_floor_take_each_change_and_give_it_back():
    from hxhost import edits
    for file in real_data.preset_files()[::25]:
        preset = Preset.decode(file.read_bytes())
        for number, value in ((252, 1), (380, 0), (285, -3.0), (134, 1)):
            edit = edits.set_setting(preset, number, value)
            after = Preset.decode(edit.do(preset).encode())
            assert after.settings == {**preset.settings, number: value} and type(after.settings[number]) is type(preset.settings[number])
            assert edit.undo(edit.do(preset)).encode() == preset.encode()
