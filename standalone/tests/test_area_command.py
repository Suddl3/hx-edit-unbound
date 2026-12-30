"""The command page's Command Center: to the Floor, back into the page, one step of undo each."""
import os
import threading
import time
from pathlib import Path

import pytest
from fakefloor.command import with_command_center
from fakefloor.link import FAST
from hxhost import catalog, commands
from hxhost.area_command import CommandArea
from hxhost.client import FloorClient
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed, N
from hxhost.session import Session, _content
from made_models import Shown, blobs
from made_up import floor
from test_session import PACE

WRITES = (Ed.STORE_BUFFER, Ed.WRITE_SETTING)


class Desk:
    timing = FAST
    areas = staticmethod(lambda: [CommandArea()])

    def __init__(self):
        self.fake, self.lines = with_command_center(floor(blobs())), []
        self.fake.relabel_after = 0.02
        self.pages = Pages(Shown(), self.lines.append, self.areas())
        self.session = Session(FloorClient(self.fake.transport(self.timing)), self.pages.changed, self.pages.say, PACE)
        self.pages.attach(self.session)
        self.session.start()
        self.until(lambda: self.session.view.connected and self.session.view.preset is not None)
        self.pages.handle({'type': 'ready', 'page': 'command'})
        self.rest()
        self.fake.requests.clear()

    def until(self, true, seconds=3):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, self.lines[-2:]
            time.sleep(0.003)

    def rest(self):
        for _ in range(4):
            done = threading.Event()
            self.session.ask(done.set)
            assert done.wait(4)
            time.sleep(0.03)

    def ask(self, name, value=None):
        self.pages.handle({'type': 'action', 'page': 'command', 'name': name, 'value': value})
        self.rest()

    def command(self, what, source, **more):
        self.ask('command', {'what': what, 'source': source, **more})

    def posts(self, kind):
        return [l['message'] for l in self.lines if l.get('page') == 'command' and l['message']['type'] == kind]

    def said(self):
        return [m['text'] for m in self.posts('notice')]

    def at(self, source):
        """The page's latest word on a source."""
        return next(e for e in self.posts('command')[-1]['command']['sources'] if e['source'] == source)

    def held(self, source):
        preset = Preset.decode(self.fake.buffer)
        return preset.value((2, 0, source)), preset.value((2, 1, source))

    def sent(self, *commands):
        return [(cmd, params) for _, cmd, params in self.fake.requests if cmd in commands]


@pytest.fixture
def desk():
    made = Desk()
    yield made
    made.session.close()


def test_a_page_that_is_ready_gets_the_positions_the_types_and_the_colours(desk):
    message = desk.posts('command')[-1]['command']
    assert [s['name'] for s in message['sources']][:8] == [*(f'Instant {n}' for n in range(1, 7)), 'FS1', 'FS2']
    assert [kind for kind, _ in message['types']['exp']] == [3, 10]
    assert message['colors'] is not None and message['connected']


def test_a_type_is_set_shown_and_taken_back_in_one_step(desk):
    before, at = desk.fake.buffer, desk.session.view.undo.at
    desk.command('type', 6, type=1)
    assert desk.sent(Ed.COMMAND_TYPE) == [(Ed.COMMAND_TYPE, {0x18: 6, 0x4d: 1})]
    assert (desk.at(6)['type'], desk.at(6)['typeName']) == (1, 'MIDI CC')
    assert desk.at(6)['switch']['ownLabel'] is False
    assert desk.session.view.undo.at == at + 1
    desk.ask('undo')
    assert desk.held(6)[0] == 0 and desk.at(6)['type'] == 0
    assert _content(Preset.decode(desk.fake.buffer)) == _content(Preset.decode(before))   # (but for the Floor's own labels)
    desk.ask('redo')
    assert desk.at(6)['type'] == 1


def test_a_value_is_set_and_one_undo_takes_it_back(desk):
    desk.command('type', 19, type=3)
    at = desk.session.view.undo.at
    desk.command('value', 19, number=4, value=90)
    assert desk.sent(Ed.COMMAND_VALUE) == [(Ed.COMMAND_VALUE, {0x18: 19, 0x4d: 3, 0x1c: 4, 0x51: 90})]
    assert desk.at(19)['values'][3]['value'] == 90 and desk.session.view.undo.at == at + 1
    desk.ask('undo')
    assert desk.at(19)['values'][3]['value'] == 0


@pytest.mark.parametrize('what, source, more', [
    ('type', 24, {'type': 1}),                  # no such source
    ('label', 11, {'text': 'X'}),               # FS6 has none
    ('colour', 18, {'colour': 1}),              # the toe switch has no colour
    ('type', 6, {'type': 18}),                  # an instant's type on a footswitch
    ('type', 0, {'type': True}),
    ('value', 6, {'number': 1, 'value': 17}),   # no such channel
    ('value', 6, {'number': 2, 'value': -1}),
    ('value', 6, {'number': 4, 'value': 1}),    # no fourth value
    ('value', 6, {'number': 2, 'value': 1.5}),
    ('value', 7, {'number': 1, 'value': 1}),    # no command there
    ('label', 7, {'text': 'X'}),
    ('colour', 6, {'colour': 12}),
    ('label', 6, {'text': 'x' * 17}),
    ('label', 6, {'text': 'a\0b'}),
    ('label', 6, {'text': '\u00e9' * 16}),
])
def test_what_is_not_known_or_does_not_fit_is_refused_and_nothing_is_sent(desk, what, source, more):
    desk.command('type', 6, type=1)
    desk.fake.requests.clear()
    desk.command(what, source, **more)
    assert not desk.sent(Ed.COMMAND_TYPE, Ed.COMMAND_VALUE, Ed.SWITCH_LABEL, Ed.SWITCH_COLOUR, *WRITES)
    assert desk.said()


def test_a_hotkey_as_it_was_typed_is_one_step(desk):
    desk.command('type', 6, type=12)
    at = desk.session.view.undo.at
    desk.command('keys', 6, key=commands.KEYS.index('S'), modifiers=[1, 3])
    values = lambda: [v['value'] for v in desk.at(6)['values'][:4]]                 # noqa: E731
    assert values() == [1, 3, 0, 19] and desk.at(6)['values'][3]['names'][19] == 'S' and desk.session.view.undo.at == at + 1
    desk.command('keys', 6, key=commands.KEYS.index('F5'), modifiers=[])
    assert values() == [0, 0, 0, commands.KEYS.index('F5')]
    desk.ask('undo')
    assert values() == [1, 3, 0, 19]
    for wrong in ({'key': 100, 'modifiers': []}, {'key': 0, 'modifiers': [1]}, {'key': 4, 'modifiers': [9]}, {'key': 4, 'modifiers': None}):
        desk.command('keys', 6, **wrong)
    assert values() == [1, 3, 0, 19]


def test_the_keys_are_as_many_as_the_floor_takes():
    assert len(commands.KEYS) == 100 == commands.RANGES[12, 4][1] + 1 == len(set(commands.KEYS))
    assert (commands.KEYS[1], commands.KEYS[0x28 - 3], commands.KEYS[0x3a - 3], commands.KEYS[0x52 - 3], commands.KEYS[99]) == ('A', 'Enter', 'F1', 'Up', 'Power')


def test_a_value_without_a_known_range_cannot_be_typed_in(desk):
    desk.command('type', 0, type=13)                                    # an instant Hotkey: not measured
    desk.command('value', 0, number=4, value=3)
    assert not desk.sent(Ed.COMMAND_VALUE) and desk.said()


def test_label_and_colour_are_one_step_each_and_the_switch_counts_from_0(desk):
    desk.command('type', 8, type=2)
    desk.command('label', 8, text='Solo')
    desk.command('colour', 8, colour=3)
    assert desk.sent(Ed.SWITCH_LABEL, Ed.SWITCH_COLOUR) == [(Ed.SWITCH_LABEL, {0x66: 2, 0x6d: b'Solo\0'}),
                                                           (Ed.SWITCH_COLOUR, {0x66: 2, 0x42: 3})]
    assert desk.at(8)['switch'] == {'label': 'Solo', 'ownLabel': True, 'colour': 3}
    desk.ask('undo')
    assert desk.at(8)['switch'] == {'label': 'Solo', 'ownLabel': True, 'colour': 0}
    desk.ask('undo')
    assert desk.at(8)['switch']['ownLabel'] is False


def test_a_command_pasted_onto_another_switch_is_one_step(desk):
    desk.command('type', 6, type=1)
    desk.command('value', 6, number=2, value=80)
    desk.command('copy', 6)
    at = desk.session.view.undo.at
    desk.command('paste', 7)
    assert desk.held(7) == desk.held(6) and desk.session.view.undo.at == at + 1
    desk.ask('undo')
    assert desk.held(7)[0] == 0


def test_a_command_cut_is_gone_in_one_step_and_pasted_elsewhere(desk):
    desk.command('type', 6, type=1)
    desk.command('value', 6, number=2, value=80)
    held, at = desk.held(6), desk.session.view.undo.at
    desk.command('cut', 6)
    assert desk.held(6)[0] == 0 and desk.session.view.undo.at == at + 1 and not desk.said()
    desk.command('paste', 7)
    assert desk.held(7) == held
    desk.ask('undo')
    desk.ask('undo')
    assert desk.held(6) == held and desk.held(7)[0] == 0


def test_an_empty_position_is_not_cut_and_the_copy_stays(desk):
    desk.command('type', 6, type=1)
    desk.command('cut', 6)
    desk.command('cut', 7)
    assert len(desk.said()) == 1 and desk.held(6)[0] == 0
    desk.command('paste', 7)
    assert desk.held(7)[0] == 1


def test_a_command_is_not_pasted_into_another_group(desk):
    desk.command('type', 6, type=1)
    desk.command('copy', 6)
    desk.fake.requests.clear()
    desk.command('paste', 0)
    assert not desk.sent(Ed.COMMAND_TYPE, Ed.COMMAND_VALUE) and desk.said()


def three_commands(desk):
    """A switch with a label and a colour of its own, one without, and a pedal, beside the preset's one Variax knob."""
    desk.command('type', 6, type=1)
    desk.command('value', 6, number=2, value=80)
    desk.command('label', 6, text='Solo')
    desk.command('colour', 6, colour=3)
    desk.command('type', 11, type=12)
    desk.command('type', 19, type=3)
    desk.command('value', 19, number=4, value=90)


def commands_of(desk):
    return [(s['type'], [v['value'] for v in s['values']], s['switch']) for s in desk.posts('command')[-1]['command']['sources']]


def test_all_commands_go_to_another_preset_in_one_step(desk):
    three_commands(desk)
    held = commands_of(desk)
    assert desk.posts('command')[-1]['command']['copiedAll'] is False
    desk.command('copyAll', None)
    assert desk.posts('command')[-1]['command']['copiedAll'] is True and '4 commands' in desk.said()[-1]
    place = desk.session.view.place.number
    desk.ask('preset', 'next')
    desk.until(lambda: desk.session.view.place.number != place and commands_of(desk) != held)
    desk.rest()
    desk.command('type', 7, type=2)                                     # what the copy has not is taken away
    before, at = desk.fake.buffer, desk.session.view.undo.at
    desk.fake.requests.clear()
    desk.command('pasteAll', None)
    assert commands_of(desk) == held and desk.session.view.undo.at == at + 1 and not desk.sent(*WRITES)
    desk.ask('undo')
    assert _content(Preset.decode(desk.fake.buffer)) == _content(Preset.decode(before)) and desk.at(7)['type'] == 2
    desk.ask('redo')
    assert commands_of(desk) == held


def test_all_commands_pasted_where_they_are_already_ask_nothing(desk):
    three_commands(desk)
    desk.command('copyAll', None)
    at = desk.session.view.undo.at
    desk.fake.requests.clear()
    desk.command('pasteAll', None)
    assert not desk.sent(Ed.COMMAND_TYPE, Ed.COMMAND_VALUE, *WRITES) and desk.session.view.undo.at == at


def test_a_label_of_its_own_goes_where_the_copy_has_none(desk):
    desk.command('type', 6, type=1)
    desk.command('copyAll', None)
    desk.command('label', 6, text='Solo')
    desk.command('colour', 6, colour=3)
    desk.command('pasteAll', None)
    assert desk.at(6)['switch']['ownLabel'] is False and desk.at(6)['switch']['colour'] == 0


def test_all_commands_are_cleared_in_one_step(desk):
    three_commands(desk)
    before, at = commands_of(desk), desk.session.view.undo.at
    desk.fake.requests.clear()
    desk.command('clearAll', None)
    assert {kind for kind, _, _ in commands_of(desk)} == {0} and desk.session.view.undo.at == at + 1
    assert [p[0x18] for _, p in desk.sent(Ed.COMMAND_TYPE)] == [6, 11, 19, 23] and not desk.sent(*WRITES)
    desk.ask('undo')
    assert commands_of(desk) == before


def test_nothing_to_copy_paste_or_clear_is_said_and_nothing_is_sent(desk):
    desk.command('clearAll', None)
    desk.fake.requests.clear()
    at = desk.session.view.undo.at
    for what in ('copyAll', 'pasteAll', 'clearAll'):
        said = len(desk.said())
        desk.command(what, None)
        assert len(desk.said()) == said + 1, what
    assert not desk.sent(Ed.COMMAND_TYPE, *WRITES) and desk.session.view.undo.at == at


def test_a_paste_of_all_that_the_floor_refuses_leaves_the_preset_as_it_was(desk):
    three_commands(desk)
    desk.command('copyAll', None)
    desk.command('clearAll', None)
    before = desk.fake.buffer
    from fakefloor.floor import Refusal
    from hxhost.protocol import Service

    def refuse(params):
        raise Refusal(1)
    desk.fake.serve(Service.EDITOR, Ed.SWITCH_COLOUR, refuse)
    desk.command('pasteAll', None)
    assert _content(Preset.decode(desk.fake.buffer)) == _content(Preset.decode(before)) and 'refused' in desk.said()[-1]


@pytest.mark.parametrize('kind', [N.COMMAND_TYPE, N.COMMAND_VALUE, N.SWITCH])
def test_a_change_at_the_unit_is_followed(desk, kind):
    preset = Preset.decode(desk.fake.buffer)
    from hxhost.preset import node_of
    changed = preset.replace((2, 0, 1), node_of(19)).replace((2, 1, 1), node_of([19, 0, 0, 0, 5, 0, 0]))
    desk.fake.buffer = changed.encode()
    desk.fake.tell({0x69: int(kind), 0x6a: {}})
    desk.until(lambda: desk.at(1)['type'] == 19)
    assert desk.at(1)['values'][3]['value'] == 5


@pytest.mark.parametrize('source, kind', [(11, 1), (17, 2), (18, 1), (20, 3), (23, 10)])
def test_every_proven_source_takes_its_groups_types(desk, source, kind):
    desk.command('type', source, type=kind)
    assert desk.held(source)[0] == kind and desk.at(source)['type'] == kind


LISTS = {'mmc': {'format': list('abcde')}, 'mmc_f15_280': {'format': list('abcdefgh')}, 'fsBehavior': {'format': ['P', 'H']},
         'looperFunction': {'alias': 'loops'}, 'loops': {'format': [f'f{n}' for n in range(15)]},
         'snapshotFunction': {'format': ['too', 'few']}}


@pytest.mark.parametrize('kind, names', [
    (6, [list('abcdefgh')]),                                # the one as long as the range
    (16, [['P', 'H'], [f'f{n}' for n in range(15)]]),       # and one that is another's
    (15, [['P', 'H'], None]),                               # a list of another length names nothing
    (1, [None, None]),
])
def test_values_have_hx_edits_names_where_the_count_fits(desk, kind, names):
    desk.pages._shown.models.every_control = LISTS
    desk.command('type', 6, type=kind)
    assert [v['names'] for v in desk.at(6)['values']][:len(names)] == names


def test_without_the_lists_values_are_numbers(desk):
    desk.command('type', 6, type=6)
    assert desk.at(6)['values'][0]['names'] is None


@pytest.mark.skipif(not os.environ.get('HX_EDIT_DIR'), reason='HX_EDIT_DIR is not set')
def test_hx_edits_own_lists_name_every_value_they_are_meant_for():
    controls = catalog.load(Path(os.environ['HX_EDIT_DIR'])).every_control
    assert [key for key in commands.NAME_LISTS if commands.names(controls, *key) is None] == []
