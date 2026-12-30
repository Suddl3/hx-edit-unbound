"""The pages' requests of area_assign.py, through the session, on FakeFloor."""
import threading
import time

import pytest
from hxhost.area_assign import NO_ON_AND_OFF, AssignArea
from hxhost.client import FloorClient
from hxhost.edits import _row
from hxhost.errors import FloorError
from hxhost.pages import Pages
from hxhost.preset import Preset, leaf
from hxhost.protocol import Ed
from hxhost.session import Session, _content
from made_up import floor
from test_pages import StandIn
from test_session import PACE

SPLIT_Y, SPLIT_AB = 'HD2_AppDSPFlowSplitY', 'HD2_AppDSPFlowSplitAB'


class Shown(StandIn):
    """With what the editor's rules read of a preset's assignments and routing."""

    def __init__(self):
        super().__init__()
        for name, end in (('I', '@input'), ('O', '@output')):
            self._catalog['models'][name] = {'params': [{'id': end, 'min': 0, 'max': 16, 'kind': 'steps', 'whole': True}]}
            self._catalog['models']['B' + name] = {'params': [*self._catalog['models']['M1']['params'], *self._catalog['models'][name]['params']]}

    def state(self, view):
        state = super().state(view)
        if not view.preset:
            return state
        preset, routes = view.preset, view.preset.routing()
        state['blocks'] = [b for b in state['blocks'] if b['id'] != 'split']
        for block, at in zip(state['blocks'], preset.blocks()):
            block.update(position=at.place, path=at.lane)
        for r in routes:
            state['blocks'] += [{'dsp': r.dsp, 'id': 'inputA', 'model': 'I'}, {'dsp': r.dsp, 'id': 'outputA', 'model': 'O'},
                                {'dsp': r.dsp, 'id': 'inputB', 'model': 'BI'}, {'dsp': r.dsp, 'id': 'outputB', 'model': 'BO'},
                                {'dsp': r.dsp, 'id': 'split', 'model': SPLIT_Y if r.split.model == 257 else SPLIT_AB, 'position': r.split.place - 1},
                                {'dsp': r.dsp, 'id': 'join', 'model': 'J', 'position': r.join.place - 1}]
        chosen = next((b for b, at in zip(state['blocks'], preset.blocks()) if at.grid == view.selected), None)
        if view.selected in (30, 39):                                 # (lane B's own ends, where the test chose them)
            chosen = {'dsp': 1, 'id': 'inputB' if view.selected == 30 else 'outputB'}
        state['selected'] = chosen and {'dsp': chosen['dsp'], 'id': chosen['id']}
        controls = {f'p{c.param}': {'controller': c.source} for c in preset.controllers() if c.grid == view.selected and c.param is not None}
        state['assign'] = chosen and {**state['selected'], 'controls': controls}
        state['snapshotColors'] = [s.colour for s in preset.snapshots()]
        state['topology'] = [['A', 'SABJ', 'SAB', 'ABJ', 'AB'][r.topology] for r in routes]
        return state

    def target(self, view, dsp, id):
        ends = {'inputA': 0, 'outputA': 9, 'split': 10, 'inputB': 10, 'join': 19, 'outputB': 19}
        return (dsp * 20 + ends[id], int(id.endswith('B'))) if id in ends else super().target(view, dsp, id)

    def ends(self, view, dsp, id, key):
        return 0.0, 1.0

    def end_meant(self, view, dsp, id, key, share):
        return share

    def model(self, symbol):
        return {SPLIT_AB: (256, [0.5, False]), SPLIT_Y: (257, [0.5, 0.5, False])}[symbol]


class Rig:
    def __init__(self):
        self.lines, self.fake = [], floor()
        self.fake.relabel_after = 0.02
        self.pages = Pages(Shown(), self.lines.append, [AssignArea()])
        self.session = Session(FloorClient(self.fake.transport()), self.pages.changed, self.pages.say, PACE)
        self.pages.attach(self.session)
        self.session.start()
        self.until(lambda: self.session.view.connected)
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.start, self.stored = self.preset, dict(self.fake.presets)

    @property
    def preset(self):
        return Preset.decode(self.fake.buffer)

    def until(self, true, seconds=20.0):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, 'waited in vain'
            time.sleep(0.002)

    def ask(self, name, value=None):
        """The preset once the request and the reading after it are done; it must be what the session knows."""
        self.fake.requests.clear()
        self.pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})
        self.rest()
        return self.preset

    def rest(self):
        """Until all that was asked and told is worked off."""
        for _ in range(6):
            done = threading.Event()
            self.session.ask(done.set)
            assert done.wait(20)
            time.sleep(0.03)
        self.until(lambda: self.content(self.session.view.preset) == self.content(self.preset))

    def sent(self):
        return [cmd for _, cmd, _ in self.fake.requests if cmd not in (Ed.CURRENT, Ed.READ_BUFFER)]

    def notices(self):
        return [line['message']['text'] for line in self.lines if line.get('message', {}).get('type') == 'notice']

    @staticmethod
    def content(preset):
        return preset.replace((6,), leaf(None)).encode()


@pytest.fixture
def rig():
    rig = Rig()
    yield rig
    rig.session.close()
    assert rig.fake.presets == rig.stored                             # (none of these requests writes storage)
    assert rig.fake.link.errors == []


AMP = {'dsp': 0, 'id': 'block2'}                                      # grid 5, without a switch or a controller
FIRST = {'dsp': 0, 'id': 'block0'}                                    # grid 1, the one that is chosen


def assign(field, value, key=None, block=AMP):
    return {**block, 'field': field, 'value': value, **({'key': key} if key else {})}


def test_a_switch_and_all_of_it_and_back(rig):
    steps = (('fsIndex', 8), ('fsLabel', 'Loud'), ('fsColor', 5), ('fsMomentary', True), ('fsCc', 33))
    sent = []
    for field, value in steps:
        now = rig.ask('assign', assign(field, value))
        sent += rig.sent()
    use = next(s for s in now.switches() if s.grid == 5)
    assert (use.switch, use.label, use.own_colour, use.momentary) == (7, 'Loud', 5, True) and use.order == 2     # (the Floor's count)
    assert [c.cc for c in now.controllers() if c.grid == 5] == [33]
    assert sent == [Ed.ASSIGN_SWITCH, Ed.SWITCH_LABEL, Ed.SWITCH_COLOUR, Ed.SWITCH_MOMENTARY, Ed.SET_CONTROLLER]
    for _ in steps:
        now = rig.ask('undo')
    assert now.controllers() == rig.start.controllers() and [s.grid for s in now.switches()] == [s.grid for s in rig.start.switches()]
    assert not rig.session.view.undo.can_undo and rig.notices() == []
    for _ in steps:
        now = rig.ask('redo')
    assert next(s for s in now.switches() if s.grid == 5).momentary and rig.notices() == []


def test_a_controller_and_back(rig):
    rig.ask('assign', assign('controller', 1, 'p0'))
    rig.ask('assign', assign('min', 0.2, 'p0'))
    now = rig.ask('assign', assign('max', 0.7, 'p0'))
    new = next(c for c in now.controllers() if c.grid == 5)
    assert (new.source, new.low, new.high) == (1, pytest.approx(0.2), pytest.approx(0.7))
    now = rig.ask('assign', assign('controller', 0, 'p0'))
    assert not [c for c in now.controllers() if c.grid == 5] and rig.sent() == [Ed.SET_CONTROLLER]
    assert 24 in [row[1] for row in now.value((10, 10, 0, 2))]        # (what the Floor leaves behind does not stop undo)
    for _ in range(4):
        now = rig.ask('undo')
    assert now.controllers() == rig.start.controllers() and rig.notices() == []


def test_a_block_without_a_switch_is_told(rig):
    rig.ask('assign', assign('fsColor', 3))
    assert rig.notices() and rig.sent() == []


def test_every_assignment_goes_in_one_step(rig):
    rig.ask('assign', assign('fsIndex', 8))
    rig.ask('assign', assign('controller', 19, 'p0', FIRST))
    before, stored, steps = rig.preset, dict(rig.fake.presets), rig.session.view.undo.at
    assert before.controllers() and any(s.kind != 'command' for s in before.switches())
    now = rig.ask('edit', {'what': 'clearAssignments'})
    assert rig.sent() == [Ed.WRITE_BUFFER] and rig.fake.presets == stored and rig.session.view.undo.at == steps + 1
    assert not now.controllers() and not [s for s in now.switches() if s.kind != 'command']
    assert [(b.grid, b.model, b.values, b.enabled) for b in now.blocks()] == [(b.grid, b.model, b.values, b.enabled) for b in before.blocks()]
    assert now.commands() == before.commands()
    rig.ask('edit', {'what': 'clearAssignments'})
    assert rig.notices() == ['This preset has no assignments.'] and rig.sent() == [] and rig.session.view.undo.at == steps + 1
    now = rig.ask('undo')
    assert now.controllers() == before.controllers() and [(s.switch, s.kind, s.grid) for s in now.switches()] == \
        [(s.switch, s.kind, s.grid) for s in before.switches()]      # (the labels are the Floor's own)


def test_names_colours_and_values_of_snapshots(rig):
    rig.ask('rename', {'what': 'snapshot', 'index': 1, 'name': 'Loud'})
    now = rig.ask('snapColor', {'index': 1, 'color': 4})
    assert (now.snapshots()[1].name, now.snapshots()[1].colour) == ('Loud', 4)
    rig.ask('assign', assign('controller', 19, 'p0', FIRST))
    now = rig.ask('snapValue', {**FIRST, 'snapshot': 2, 'key': 'p0', 'value': 0.9})
    assert now.snapshots()[2].values[0] == pytest.approx(0.9) and now.block(1).values[0] == 0.25 and now.current_snapshot == 0
    now = rig.ask('snapValue', {**FIRST, 'snapshot': 2, 'key': '@enabled', 'value': False})
    assert now.snapshots()[2].bypass[1] is False and now.block(1).enabled
    rig.ask('rename', {'what': 'preset', 'setlist': 0, 'number': 0, 'name': 'New'})      # (area_save.py's)
    assert rig.sent() == [] and rig.notices() == []


def test_a_job_over_snapshots_is_one_step_and_says_when_it_is_over(rig):
    job = {**FIRST, 'token': 'abc', 'controllers': {'p1': 19}, 'steps': [{'snapshot': n, 'values': {'p1': n / 10}} for n in (0, 3)], 'back': True}
    now = rig.ask('snapJob', job)
    number = next(c.number for c in now.controllers() if (c.grid, c.param) == (1, 1))
    assert [round(s.values[number], 2) for s in now.snapshots()][:4] == [0.0, 0.5, 0.5, 0.3]
    states = [line['message']['state'] for line in rig.lines if line.get('message', {}).get('type') == 'state']
    assert states[-1]['snapJob'] == {'token': 'abc', 'done': True, 'failed': [], 'written': [0, 3], 'why': None}
    assert rig.session.view.undo.at == 1
    assert rig.ask('undo').controllers() == rig.start.controllers()
    again = {**job, 'token': 'def', 'controllers': {}, 'steps': [{'snapshot': 0, 'values': {'@enabled': True}}]}
    rig.ask('snapJob', again)                                         # (nothing to change: said all the same)
    states = [line['message']['state'] for line in rig.lines if line.get('message', {}).get('type') == 'state']
    assert states[-1]['snapJob']['token'] == 'def'


def test_the_routing_and_back(rig):
    at = {'dsp': 1}
    seen = []
    for name, value in (('moveSplit', {**at, 'id': 'join', 'place': 8}), ('moveSplit', {**at, 'id': 'split', 'place': 0}),
                        ('splitType', {**at, 'id': 'split', 'symbol': SPLIT_AB}), ('route', {**at, 'id': 'join'}),
                        ('endpoint', {**at, 'id': 'outputB', 'value': 5}), ('route', {**at, 'id': 'outputB'}),
                        ('route', {**at, 'id': 'split'}), ('endpoint', {**at, 'id': 'inputB', 'value': 3}),
                        ('route', {**at, 'id': 'inputB'}), ('endpoint', {'dsp': 0, 'id': 'inputA', 'value': 2})):
        now = rig.ask(name, value)
        route = now.routing()[1]
        seen.append((route.topology, route.split.place, route.join.place))
    assert seen == [(1, 3, 9), (1, 1, 9), (1, 1, 9), (2, 1, 0), (2, 1, 0), (1, 1, 9), (3, 0, 9), (3, 0, 9), (1, 1, 9), (1, 1, 9)]
    assert now.routing()[0].inputs[0].source == 2 and route.split.model == 256
    for _ in seen:
        now = rig.ask('undo')
    assert now.routing() == rig.start.routing() and rig.notices() == []


def test_a_switch_taken_away_and_back(rig):
    rig.ask('assign', assign('fsIndex', 8))
    now = rig.ask('assign', assign('fsIndex', 0))
    assert not [s for s in now.switches() if s.grid == 5] and rig.notices() == []
    now = rig.ask('undo')
    assert [s.switch for s in now.switches() if s.grid == 5] == [7]
    now = rig.ask('redo')
    assert not [s for s in now.switches() if s.grid == 5] and rig.notices() == []
    rig.ask('assign', assign('fsIndex', 0))                     # (none to take away)
    assert rig.sent() == []
    assert any(line['message'].get('state', {}).get('canRemoveSwitch') for line in rig.lines if line.get('type') == 'post')


def test_a_pedal_for_the_bypass_with_its_position_and_wait_and_back(rig):
    for field, value in (('fsIndex', 15), ('fsPosition', 10), ('fsWait', 500)):
        now = rig.ask('assign', assign(field, value))
        assert rig.sent() == [Ed.WRITE_BUFFER]
    assert [(c.source, c.position, c.wait) for c in now.controllers() if c.grid == 5] == [(2, 10, 500)]
    now = rig.ask('assign', assign('fsIndex', 13))
    assert [s.switch for s in now.switches() if s.grid == 5] == [12] and not [c for c in now.controllers() if c.grid == 5]
    for _ in range(4):
        now = rig.ask('undo')
    assert now.controllers() == rig.start.controllers() and not rig.session.view.undo.can_undo and rig.notices() == []


def test_no_footswitch_takes_a_pedal_away_too(rig):
    now = rig.ask('assign', assign('fsIndex', 14))
    assert [c.source for c in now.controllers() if c.grid == 5] == [1]
    now = rig.ask('assign', assign('fsIndex', 0))
    assert not [c for c in now.controllers() if c.grid == 5] and rig.notices() == []


@pytest.mark.parametrize('field, value', [('fsIndex', 17), ('fsIndex', -1), ('fsWait', 1001), ('fsPosition', 5)])
def test_what_is_no_pedal_changes_nothing_and_is_told(rig, field, value):
    rig.ask('assign', assign(field, value))
    assert rig.sent() == [] and len(rig.notices()) == 1


@pytest.mark.parametrize('dsp, end, half', [(0, 'input', 0), (0, 'output', 0), (1, 'input', 0), (1, 'output', 0), (1, 'input', 1), (1, 'output', 1)])
def test_an_end_is_led_elsewhere_from_the_controls(rig, dsp, end, half):
    """By the list, and by a knob, which asks once: at its end."""
    if half:
        rig.ask('route', {'dsp': dsp, 'id': 'split' if end == 'input' else 'join'})
    at = {'dsp': dsp, 'id': end + 'AB'[half], 'key': '@' + end}

    def leads():
        way = rig.preset.routing()[dsp]
        return way.inputs[half].source if end == 'input' else way.outputs[half].target
    was = leads()
    rig.ask('set', {**at, 'value': 6, 'phase': 'single'})
    assert leads() == 6 and rig.sent() == [Ed.SET_ENDPOINT]
    for phase, value in (('begin', 7), ('move', 8)):
        rig.ask('set', {**at, 'value': value, 'phase': phase})
        assert rig.sent() == []
    rig.ask('set', {**at, 'value': 9, 'phase': 'end'})
    assert leads() == 9
    seen = []
    for step in ('undo', 'undo', 'redo', 'redo'):
        rig.ask(step)
        seen.append(leads())
    assert seen == [6, was, 6, 9] and rig.notices() == []


def test_a_knob_steps_over_the_targets_path_2_has_not(rig):
    at, seen = {'dsp': 1, 'id': 'outputA', 'key': '@output', 'phase': 'single'}, []
    for value in (1, 2, 4):
        rig.ask('set', {**at, 'value': value})
        seen.append(rig.preset.routing()[1].outputs[0].target)
    assert seen == [1, 5, 1]


def test_an_end_the_floor_refuses_stays_and_is_said(rig):
    was = rig.preset.routing()[0].inputs[0].source
    rig.session._client.set_input = lambda **_: (_ for _ in ()).throw(FloorError('refused'))
    rig.ask('set', {'dsp': 0, 'id': 'inputA', 'key': '@input', 'value': 6, 'phase': 'single'})
    assert rig.preset.routing()[0].inputs[0].source == was and rig.notices() == ['The Floor refused this.']
    assert not rig.session.view.undo.can_undo


def test_an_on_and_off_of_lane_bs_own_end_is_refused_in_words(rig):
    """Its place is the split's too: nothing of the split's may change."""
    rig.ask('route', {'dsp': 1, 'id': 'split'})
    steps = (('fsCc', 1), ('fsIndex', 0), ('fsIndex', 3), ('fsIndex', 14), ('fsWait', 100), ('fsColor', 2), ('snapBypass', False))
    for field, value in steps:
        rig.ask('assign', {'dsp': 1, 'id': 'inputB', 'field': field, 'value': value})
        assert rig.sent() == []
    assert rig.notices() == [NO_ON_AND_OFF] * len(steps)


@pytest.mark.parametrize('end, grid, routed', [('inputB', 30, 'split'), ('outputB', 39, 'join')])
def test_a_controller_and_the_snapshots_on_lane_bs_own_end(rig, end, grid, routed):
    at = {'dsp': 1, 'id': end}
    rig.ask('endpoint', {'dsp': 1, 'id': 'inputA', 'value': 1})        # (without a source lane B's has no values)
    before = rig.ask('route', {'dsp': 1, 'id': routed})
    for field, value in (('controller', 18), ('cc', 30), ('min', 0.2), ('max', 0.7), ('snapControl', False)):
        now = rig.ask('assign', {**at, 'field': field, 'value': value, 'key': 'p1'})
        assert rig.sent() == [Ed.WRITE_BUFFER]
    held, = (c for c in now.controllers() if c.grid == grid)
    assert (held.half, held.param, held.source, held.cc, held.left_out) == (1, 1, 18, 30, True)
    assert (held.low, held.high) == (pytest.approx(0.2), pytest.approx(0.7))
    now = rig.ask('assign', {**at, 'field': 'controller', 'value': 19, 'key': 'p1'})
    for _ in range(6):
        now = rig.ask('undo')
    assert now.controllers() == before.controllers()
    rig.ask('select', at)
    rig.until(lambda: rig.session.view.selected == grid)
    rig.ask('assign', {**at, 'field': 'controller', 'value': 19, 'key': 'p1'})
    now = rig.ask('snapValue', {**at, 'snapshot': 3, 'key': 'p1', 'value': 0.4})
    held, = (c for c in now.controllers() if c.grid == grid)
    assert (held.half, held.source, now.snapshots()[3].values[held.number]) == (1, 19, pytest.approx(0.4))
    assert rig.ask('snapshot', 3) and values(rig.preset, end)[1] == pytest.approx(0.4)
    now = rig.ask('assign', {**at, 'field': 'controller', 'value': 0, 'key': 'p1'})
    assert not [c for c in now.controllers() if c.grid == grid] and rig.notices() == []


def values(preset, end):
    way = preset.routing()[1]
    return (way.inputs if end == 'inputB' else way.outputs)[1].values


def test_a_block_left_out_of_the_snapshots_and_back(rig):
    rig.ask('snapValue', {**FIRST, 'snapshot': 2, 'key': '@enabled', 'value': False})
    now = rig.ask('assign', assign('snapBypass', False, block=FIRST))
    assert rig.sent() == [Ed.WRITE_BUFFER] and now.left_out(1)
    assert rig.ask('snapshot', 2).block(1).enabled
    rig.ask('assign', assign('snapBypass', False, block=FIRST))
    assert rig.sent() == []
    rig.ask('snapshot', 0)
    rig.ask('assign', assign('snapBypass', True, block=FIRST))
    assert not rig.ask('snapshot', 2).block(1).enabled
    for _ in range(3):                                                # (snapshot 2, the choice, snapshot 0)
        now = rig.ask('undo')
    assert now.left_out(1) and rig.notices() == []


def test_a_controlled_value_left_out_of_the_snapshots_and_back(rig):
    rig.ask('assign', assign('controller', 18, 'p1'))
    now = rig.ask('assign', assign('snapControl', False, 'p1'))
    number = next(c.number for c in now.controllers() if c.grid == 5)
    rig.fake.buffer = now.replace(_row(now, 3, number) + (2,), leaf(0.9)).encode()
    was = now.block(5).values[1]
    assert rig.ask('snapshot', 3).block(5).values[1] == was and rig.preset.snapshots()[3].values[number] == pytest.approx(0.9)
    rig.ask('snapshot', 0)
    rig.ask('assign', assign('snapControl', True, 'p1'))
    assert rig.ask('snapshot', 3).block(5).values[1] == pytest.approx(0.9)
    assert any(line['message'].get('state', {}).get('canLeaveOut') for line in rig.lines if line.get('type') == 'post')


@pytest.mark.parametrize('field, value, key', [('snapBypass', 1, None), ('snapControl', False, 'p0'), ('snapControl', 'no', 'p0')])
def test_what_cannot_be_left_out_changes_nothing_and_is_told(rig, field, value, key):
    rig.ask('assign', assign(field, value, key))                      # (nothing moves p0)
    assert rig.sent() == [] and len(rig.notices()) == 1


OWN = {'switch': ('assign', assign('fsIndex', 5)), 'controller': ('assign', assign('controller', 19, 'p1')),
       'name': ('rename', {'what': 'snapshot', 'index': 0, 'name': 'Zork'}), 'route': ('route', {'dsp': 1, 'id': 'split'}),
       'input': ('endpoint', {'dsp': 0, 'id': 'inputA', 'value': 6}), 'knob': ('set', {**AMP, 'key': 'p1', 'value': 0.33, 'phase': 'single'}),
       'bypass': ('set', {**AMP, 'key': '@enabled', 'value': False, 'phase': 'single'})}
FOOT = {'snapshot': lambda fake: fake.foot_snapshot(2), 'value': lambda fake: fake.foot_value(1, 1, 0.9), 'bypass': lambda fake: fake.foot_bypass(1, False)}


@pytest.mark.parametrize('own, foot, when', [(own, foot, when) for own in OWN for foot in FOOT for when in ('first', 'at once', 'in the reading', 'soon')
                                             if when != 'in the reading' or own not in ('knob', 'bypass')])      # (nothing is read after these)
def test_what_is_done_by_foot_just_beside_a_change_here_is_a_step_of_its_own(rig, own, foot, when):
    """Undo goes back through both to the preset that was, redo to the one after both. first: at the Floor before the change
    reached it, told after that. in the reading: the reading for the change has it already."""
    client, name, pressed_it = rig.session.client, OWN[own], threading.Event()

    def press():
        FOOT[foot](rig.fake)
        pressed_it.set()
    read, asked = client.read_edit_buffer, len(rig.fake.requests)

    def pressed():
        client.read_edit_buffer = read
        press()
        return read()
    if when == 'in the reading':
        client.read_edit_buffer = pressed
    if when == 'first':
        press()
    rig.pages.handle({'type': 'action', 'page': 'workbench', 'name': name[0], 'value': name[1]})
    if when in ('at once', 'soon'):
        rig.until(lambda: len(rig.fake.requests) > asked)
        time.sleep(0.04 * (when == 'soon'))
        press()
    assert pressed_it.wait(20)
    rig.rest()
    after, ways = _content(rig.preset), []
    for way in ('undo', 'redo'):
        while getattr(rig.session.view.undo, 'can_' + way):
            rig.ask(way)
        ways.append(_content(rig.preset))
    assert rig.notices() == [] and ways == [_content(rig.start), after] and len(rig.session.steps) == 2


@pytest.mark.parametrize('foot_first', [True, False])
@pytest.mark.parametrize('own', ['bypass', 'knob', 'knob on snapshots'])
def test_the_order_at_the_floor_counts_however_late_it_is_heard(rig, own, foot_first):
    """The change made here is answered before any notice is heard: which was first, the footswitch or the change, is in their order."""
    if own == 'knob on snapshots':
        rig.ask('assign', assign('controller', 19, 'p1'))
        time.sleep(0.15)
    start, steps, held, client = _content(rig.preset), len(rig.session.steps), [], rig.session.client
    hear, client.on_notice = client.on_notice, held.append
    name, value = OWN[own.split()[0]]
    if foot_first:
        rig.fake.foot_snapshot(2)
    rig.pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})
    rig.until(lambda: len(rig.session.steps) == steps + 1)
    if not foot_first:
        rig.fake.foot_snapshot(2)
    rig.until(lambda: {type(n).__name__ for n in held} >= {'SnapshotDone', 'BypassChanged' if own == 'bypass' else 'ValueChanged'})
    client.on_notice = hear
    for notice in held:
        hear(notice)
    time.sleep(0.15)
    after = _content(rig.preset)
    assert len(rig.session.steps) == steps + 2
    rig.ask('undo')
    rig.ask('undo')
    assert _content(rig.preset) == start
    rig.ask('redo')
    rig.ask('redo')
    assert _content(rig.preset) == after and rig.notices() == []


@pytest.mark.parametrize('after', [0, 0.01, 0.03])
def test_a_knob_turned_at_the_unit_beside_a_change_here_goes_back_to_where_it_was(rig, after):
    rig.pages.handle({'type': 'action', 'page': 'workbench', 'name': 'endpoint', 'value': {'dsp': 0, 'id': 'inputA', 'value': 6}})
    time.sleep(after)
    for value in (0.63, 0.7, 0.77, 0.84):
        rig.fake.foot_value(1, 1, value)
        time.sleep(0.02)
    time.sleep(0.15)
    while rig.session.view.undo.can_undo:
        rig.ask('undo')
    assert _content(rig.preset) == _content(rig.start) and rig.notices() == []
