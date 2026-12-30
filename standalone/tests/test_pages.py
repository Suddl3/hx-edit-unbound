"""Page messages to the Floor and back, with a stand-in for what makes the state."""
import io
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fakefloor import FAST
from hxhost import main as host
from hxhost.area import Area
from hxhost.choices import Choices
from hxhost.floorfacts import FloorFacts
from hxhost.floorjobs import FloorJobs
from hxhost.pages import KEPT, LATER, NOT_HERE, PAGES, UNASKED, Pages
from hxhost.protocol import Ed, K
from hxhost.session import Pace
from hxhost.view import SessionView
from made_up import floor

KNOB = {'min': 0.0, 'max': 1.0, 'kind': 'knob'}


class StandIn:
    """Shown, for the made-up presets: every model has the values p0 to p2."""

    def __init__(self):
        params = [{'id': f'p{n}', **KNOB} for n in range(3)]
        self._catalog = {'models': {f'M{n}': {'params': params, 'bypass': True} for n in range(300)}, 'controls': {}}
        self.kept, self.followed = [], []

    def catalog(self):
        return self._catalog

    def state(self, view):
        if not view.connected or view.preset is None:
            return {'blocks': [], 'preset': None}
        blocks = [{'dsp': b.dsp, 'id': view.ids.name_at(b.grid), 'model': f'M{b.model}', 'enabled': b.enabled,
                   'values': b.values[:3]} for b in view.preset.blocks()]
        blocks.append({'dsp': 1, 'id': 'split', 'model': 'M257', 'values': view.preset.routing()[1].split.values})
        looking = view.looking and {'setlist': view.looking.setlist, 'state': view.looking.state, 'names': list(view.looking.names)}
        return {'blocks': blocks, 'preset': {'setlist': view.place.setlist, 'number': view.place.number, 'name': view.place.name},
                'presets': view.names and list(view.names), 'setlists': {'names': list(view.setlists)}, 'looking': looking,
                'snapshots': [s.name for s in view.preset.snapshots()], 'snapshot': view.preset.current_snapshot,
                'undoAt': view.undo.at, 'loads': view.undo.loads, 'saves': view.undo.saves, 'unsaved': view.unsaved, 'selected': view.selected}

    def target(self, view, dsp, id):
        if id == 'split':
            return dsp * 20 + 10, 0
        grid = view.ids.grid_of(dsp, id)
        if grid is None:
            raise KeyError(id)
        return grid, 0

    def param(self, view, dsp, id, key):
        return int(key[1:])

    def first(self, page, state):
        return [{'type': 'folders', 'folders': {}}, {'type': 'post', 'page': page, 'message': {'type': 'catalog', 'catalog': {}}},
                {'type': 'post', 'page': page, 'message': {'type': 'state', 'state': state}}]

    def follow(self, firmware):
        self.followed.append(firmware)
        return []

    def keep(self, name, value):
        self.kept.append((name, value))
        return None if value == 'bad' else [{'type': 'options', 'options': {name: value}}]


class Out(io.StringIO):
    def __init__(self):
        super().__init__()
        self.lines = []

    def write(self, text):
        self.lines.append(json.loads(text))


class App:
    def __init__(self, fake=None):
        self.fake, self.out, self.stdin, self.shown = fake or floor(), Out(), queue.Queue(), StandIn()
        self.fake.relabel_after = 0.02
        self.thread = threading.Thread(target=host.serve, daemon=True, args=(
            self.fake.transport(FAST), self.shown, iter(self.stdin.get, None), self.out,
            Pace(retry=0.02, settle=0.02, done=0.3, labels=0.06, late=0.06, show=0.0)))
        self.thread.start()

    def tell(self, **line):
        self.stdin.put(json.dumps(line))

    def ask(self, name, value=None, page='workbench'):
        self.tell(type='action', page=page, name=name, value=value)

    def posts(self, kind, page='workbench'):
        return [l['message'] for l in list(self.out.lines) if l['type'] == 'post' and l['page'] == page and l['message']['type'] == kind]

    def until(self, true, seconds=3.0):
        end = time.monotonic() + seconds
        while True:
            states = self.posts('state')
            if states and true(states[-1]['state']):
                return states[-1]['state']
            assert time.monotonic() < end, f'waited in vain: {self.out.lines[-3:]}'
            time.sleep(0.002)

    def end(self):
        self.stdin.put(None)
        self.thread.join(3)
        assert not self.thread.is_alive()


@pytest.fixture
def app():
    app = App()
    app.tell(type='ready', page='workbench')
    app.until(lambda s: s['preset'])
    app.fake.requests.clear()
    yield app
    app.end()
    assert app.fake.link.closed


def block(state, dsp=0, id='block0'):
    return next(b for b in state['blocks'] if (b['dsp'], b['id']) == (dsp, id))


def change(**more):
    return {'dsp': 0, 'id': 'block0', 'key': 'p1', 'value': 0.75, 'phase': 'single', **more}


def test_a_page_gets_its_first_messages_in_order(app):
    kinds = [l['type'] if l['type'] != 'post' else l['message']['type'] for l in app.out.lines]
    assert kinds[:3] == ['folders', 'catalog', 'state']
    app.tell(type='ready', page='focus')
    app.ask('set', change())
    app.until(lambda s: block(s)['values'][1] == 0.75)
    assert app.posts('state', 'focus')[-1] == app.posts('state')[-1]


def test_the_requests_of_stage_1(app):
    app.ask('set', change())
    app.ask('select', {'dsp': 0, 'id': 'block1'})
    app.until(lambda s: block(s)['values'][1] == 0.75 and s['undoAt'] == 1 and s['selected'] == 3)
    app.ask('undo', {'key': 'ctrl+z'})
    app.until(lambda s: block(s)['values'][1] == 0.5 and s['undoAt'] == 0)
    app.ask('redo')
    app.ask('set', change(key='@enabled', value=False))
    app.until(lambda s: s['undoAt'] == 2 and not block(s)['enabled'])
    app.ask('snapshot', 1)
    app.until(lambda s: s['snapshot'] == 1)
    app.ask('preset', 'next')
    app.until(lambda s: s['preset']['name'] == 'Second')
    app.ask('preset', 'previous')
    app.ask('preset', 'previous')
    app.until(lambda s: s['preset']['number'] == 127)
    app.ask('setlist', {'setlist': 1})
    app.until(lambda s: s['looking'] and s['looking']['state'] == 'ok')
    app.ask('preset', {'setlist': 1, 'number': 3})
    app.until(lambda s: s['preset']['name'] == 'Elsewhere')
    app.ask('set', change(dsp=1, id='split', key='p0', value=0.25))
    app.until(lambda s: block(s, 1, 'split')['values'][0] == 0.25)


def test_quick_picks_ask_the_floor_for_the_last_one(app):
    def asked():
        return [p[K.BLOCK] for _, c, p in app.fake.requests if c == Ed.SELECT_BLOCK]
    app.ask('select', {'dsp': 0, 'id': 'block1'})
    app.until(lambda s: asked() and s['selected'] == asked()[-1])
    place, count = asked()[-1], len(asked())
    answer = app.fake._editor[Ed.SELECT_BLOCK]
    app.fake.serve(6, Ed.SELECT_BLOCK, lambda params: time.sleep(0.15) or answer(params))
    for id in ['block0', 'block2', 'block1'] * 3:
        app.ask('select', {'dsp': 0, 'id': id})
    time.sleep(0.6)
    assert app.posts('state')[-1]['state']['selected'] == place == asked()[-1]
    assert len(asked()) - count <= 2


def test_of_quick_preset_changes_those_overtaken_are_not_loaded(app):
    def loads():
        return [p[K.PRESET] for _, c, p in app.fake.requests if c == Ed.LOAD_PRESET]
    app.fake.load_takes = 0.15
    for number in (1, 2, 3, 0, 3, 1, 2):
        app.ask('preset', {'setlist': 0, 'number': number})
    app.until(lambda s: loads()[-1:] == [2] and s['preset']['number'] == 2)
    time.sleep(0.3)
    assert loads()[-1] == 2 and len(loads()) <= 2 and app.posts('state')[-1]['state']['preset']['number'] == 2


def test_quick_steps_add_up_and_an_edit_between_two_loads_keeps_its_place(app):
    def loads():
        return [p[K.PRESET] for _, c, p in app.fake.requests if c == Ed.LOAD_PRESET]
    app.fake.load_takes = 0.15
    for _ in range(6):
        app.ask('preset', 'next')
    app.until(lambda s: s['preset']['number'] == 6)
    assert loads()[-1] == 6 and len(loads()) <= 2
    app.ask('preset', {'setlist': 0, 'number': 1})
    app.ask('preset', 'previous')
    app.ask('preset', 'previous')
    app.until(lambda s: s['preset']['number'] == 127)
    count = len(loads())
    app.ask('preset', {'setlist': 0, 'number': 0})
    app.ask('set', change())
    app.ask('preset', {'setlist': 0, 'number': 1})
    app.until(lambda s: s['preset']['number'] == 1)
    assert loads()[count:] == [0, 1] and len([1 for _, c, _ in app.fake.requests if c == Ed.SET_VALUE]) == 1


def test_an_edit_that_another_preset_overtook_is_not_done_to_it(app):
    was = app.posts('state')[-1]['state']['loads']
    app.ask('set', change(loads=was))
    app.until(lambda s: block(s)['values'][1] == 0.75)
    app.fake.foot_preset(0, 1)                                      # (a foot at the Floor)
    app.until(lambda s: s['preset']['number'] == 1 and s['loads'] == was + 1)
    app.fake.requests.clear()
    for phase in ('single', 'begin', 'move', 'end'):
        app.ask('set', change(loads=was, value=0.1, phase=phase))
    app.ask('set', change(loads=was, key='@enabled', value=False))
    app.ask('set', change(loads=was + 1, value=0.25))
    app.until(lambda s: block(s)['values'][1] == 0.25)
    assert [c for _, c, _ in app.fake.requests] == [Ed.SET_VALUE]
    app.ask('set', change(value=0.5))                               # (a page that does not say it)
    app.until(lambda s: block(s)['values'][1] == 0.5)


def test_what_the_rules_refuse_changes_nothing(app):
    for value in (change(id='block9'), change(key='p7'), change(value='0.5'), change(phase='x'), change(dsp=7), None, 5, [], {}):
        app.ask('set', value)
        app.ask('select', value)
        app.ask('preset', {'setlist': 2, 'number': value})
        app.ask('snapshot', value if value != 5 else 88)
        app.ask('setlist', value)
    app.ask('set', change(value=7))                                 # kept inside its range
    app.until(lambda s: block(s)['values'][1] == 1.0)
    assert {c for _, c, _ in app.fake.requests} == {Ed.SET_VALUE, Ed.SELECT_BLOCK}      # (a block that is there can be selected)


def test_later_names_say_so_and_the_page_change(app):
    app.ask('menuBar')
    app.ask('menu', 'classic')
    app.ask('menu', 'focus')
    app.ask('exit', page='focus')
    app.ask('toolPlace', {'x': 1})
    app.ask('drawerWidth', 300)
    app.ask('layout', 'bad')
    app.ask('snapshot', 1)
    app.until(lambda s: s['snapshot'] == 1)
    assert [n['text'] for n in app.posts('notice')] == [NOT_HERE, NOT_HERE]
    assert [l['page'] for l in app.out.lines if l['type'] == 'show'] == ['focus', 'workbench']
    assert app.posts('options') == [{'type': 'options', 'options': {'drawerWidth': 300}}]


def contract_names():
    """The names of CONTRACT.md section 4."""
    text = (Path(__file__).parents[1] / 'CONTRACT.md').read_text(encoding='utf-8')
    rows = text.split('## 4. Page -> host')[1].split('**In the launcher')[0]
    names = [name for row in rows.splitlines() if row.startswith('| `') for name in row.split('|')[1].replace('`', '').replace(' W', '')
             .replace(' F', '').split(',')]
    return sorted({n.strip() for n in names})


def test_no_request_of_a_page_writes_storage(app, tmp_path):
    names = contract_names()
    files = SimpleNamespace(models=None, choices=Choices(tmp_path))
    areas = host.make_areas(FloorJobs(None), FloorFacts(None), files, tmp_path)
    assert len(names) > 45 and {'save', 'rename', 'set', 'toolPlace'} <= set(names)
    asked = {name.split(':')[0] for area in areas for name in (*area.asks, *area.own)}
    assert set(names) <= asked | set(LATER) | set(KEPT) | UNASKED | {'select', 'set', 'undo', 'redo', 'snapshot', 'preset', 'setlist',
                                                             'exit', 'menu'}
    values = [None, 1, 'next', 'save', True, change(), {'setlist': 0, 'number': 1}, {'setlist': 1},
              {'what': 'preset', 'setlist': 0, 'number': 0, 'name': 'X'}, {'what': 'snapshot', 'index': 0, 'name': 'X'},
              {'do': 'save'}, {'do': 'storeSend', 'id': 1}, {'slots': [1]}, {'dsp': 0, 'id': 'block0'}]
    stored = dict(app.fake.presets)
    for page in PAGES:
        for name in names + ['load', 'failed', 'costs', 'notice', 'chosen', 'store_edit_buffer', '__init__', None, 5]:
            for value in values:
                app.ask(name, value, page)
    app.ask('preset', 5)
    app.until(lambda s: s['preset']['number'] == 5, 20)
    assert Ed.STORE_BUFFER not in {c for _, c, _ in app.fake.requests} and app.fake.presets == stored
    allowed = {Ed.CURRENT, Ed.READ_BUFFER, Ed.WRITE_BUFFER, Ed.LOAD_PRESET, Ed.SET_VALUE, Ed.SET_BYPASS, Ed.SELECT_BLOCK, Ed.SELECT_SNAPSHOT}
    assert {c for s, c, _ in app.fake.requests if s == 6} <= allowed and {c for s, c, _ in app.fake.requests if s == 2} <= {1}


def test_a_lost_floor_is_said_and_found_again(app):
    app.fake.lose_link(away=0.1)
    app.until(lambda s: s['preset'] is None)
    app.ask('set', change())
    app.until(lambda s: s['preset'])
    said = [n['text'] for n in app.posts('notice')]
    assert any('lost' in text for text in said)


def test_junk_lines_are_passed_over(app):
    for line in ('', '{', '[]', '5', '{"type":"ready"}', '{"type":"action","page":"workbench"}', '{"type":"x","page":"focus"}'):
        app.stdin.put(line)
    app.ask('snapshot', 1)
    app.until(lambda s: s['snapshot'] == 1)


def test_no_frida_and_no_usb_come_along():
    code = ('import sys; sys.path[:0] = ["."]\n'
            'import hxhost.main as m, hxhost.pages as p\n'
            'p._rules(dict)\n'
            'print([n for n in sys.modules if n.split(".")[0] in ("frida", "usb", "libusb_package")])')
    out = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).parents[1], capture_output=True, text=True, timeout=20)
    assert out.stdout.strip() == '[]', out.stderr


def test_a_preset_asked_for_while_the_floor_is_away_does_not_swallow_the_next(app):
    app.fake.lose_link(away=0.1)
    app.until(lambda s: s['preset'] is None)
    app.ask('preset', {'setlist': 0, 'number': 1})
    app.until(lambda s: s['preset'])
    app.ask('preset', {'setlist': 0, 'number': 2})
    app.until(lambda s: s['preset'] and s['preset']['number'] == 2)


def test_a_preset_that_waited_when_the_cable_was_pulled_does_not_swallow_the_next(app):
    app.fake.load_takes = 0.15
    app.ask('preset', {'setlist': 0, 'number': 1})
    while not any(c == Ed.LOAD_PRESET for _, c, _ in list(app.fake.requests)):
        time.sleep(0.002)
    app.ask('preset', {'setlist': 0, 'number': 3})      # (waits for the load)
    time.sleep(0.03)
    app.fake.lose_link(away=0.1)
    app.until(lambda s: s['preset'] is None)
    app.until(lambda s: s['preset'])
    app.ask('preset', {'setlist': 0, 'number': 2})
    app.until(lambda s: s['preset'] and s['preset']['number'] == 2)


def test_an_answer_that_needs_no_floor_asks_for_none(app, tmp_path):
    heard = []
    area = Area()
    area.own, area.asks = {'answer:here': lambda page, value: heard.append(value['button'])}, {'answer:floor': lambda value: heard.append('floor')}
    pages, said = Pages(StandIn(), app.out.lines.append, [area]), []
    session = SimpleNamespace(view=SessionView(problem='No Helix Floor found.'), ask=lambda job: said.append('No Helix Floor found.'))
    pages._session = session
    for id, button in (('here:1', 0), ('here:1', 1), ('floor:1', 1), ('floor:1', 0)):
        pages.handle({'type': 'action', 'page': 'workbench', 'name': 'chosen', 'value': {'kind': 'answer', 'id': id, 'button': button}})
    assert heard == [0, 1] and len(said) == 1           # (only the yes to what is the Floor's)
