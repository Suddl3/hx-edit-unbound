"""The host with the settings, metronome and look areas, on a FakeFloor with HX Unbound's settings and metronome."""
import json
import queue
import threading
import time

import editor_doubles as e
from fakefloor import FAST
from fakefloor.floor import _nested
from hxhost import main as host
from hxhost.area_looks import LooksArea
from hxhost.area_metronome import MetronomeArea
from hxhost.area_settings import SettingsArea
from hxhost.area_tempo import TempoArea
from hxhost.choices import Choices
from hxhost.floorfacts import FloorFacts
from hxhost.protocol import TEMPO_SETTING, Ed, K, N
from hxhost.session import Pace
from made_up import floor
from test_pages import Out, StandIn


class LookStandIn(StandIn):
    """With backgrounds, and the options of real choices."""

    def __init__(self, choices):
        super().__init__()
        self._choices = choices
        self._catalog = {**self._catalog, 'scenes': {'studio': {}, 'dusk': {}, 'aurora': {}}, 'pictures': {}}

    def first(self, page, state):
        return [*super().first(page, state), {'type': 'post', 'page': page, 'message': self._choices.options()}]


def unbound(fake, **build):
    """HX Unbound's settings and metronome on this Floor, with what they do beside the answer: a notice for each setting
    written; the tempo and the count of loads are the preset's. build: editor_doubles.with_identity's."""
    settings = e.with_settings(fake)
    e.with_identity(fake, **build)
    write, load = fake._editor[Ed.WRITE_SETTING], fake._editor[Ed.LOAD_PRESET]

    def put(params):
        if params[K.SETTING] == TEMPO_SETTING:
            return fake._write_setting(params)
        result = write(params)
        fake._tell(N.SETTING, _nested(0, 9, 25, {K.SETTING: params[K.SETTING], K.VALUE: params[K.VALUE]}))
        return result

    def loaded(params):
        load(params)
        settings.load(0)
    fake.serve(6, Ed.WRITE_SETTING, put)
    fake.serve(6, Ed.LOAD_PRESET, loaded)
    return settings


class Unbound:
    def __init__(self, folder, fake=None, ours=True, look=None, build=None, values=None):
        """values: settings of the Floor that are not at its defaults."""
        self.fake = fake or floor()
        self.fake.relabel_after = 0.02
        if ours:
            self.settings = unbound(self.fake, **(build or {}))
            self.settings.values.update(values or {})
        self.choices, self.out, self.stdin = Choices(folder), Out(), queue.Queue()
        transport = self.fake.transport(FAST)
        self.facts = FloorFacts(transport)
        self.areas = [SettingsArea(self.facts, self.choices), MetronomeArea(self.facts), TempoArea(), LooksArea(self.choices, look or (lambda: None)),
                      *self.more_areas(transport)]
        self.thread = threading.Thread(target=host.serve, daemon=True, args=(
            transport, LookStandIn(self.choices), iter(self.stdin.get, None), self.out,
            Pace(retry=0.02, settle=0.02, done=0.3, labels=0.06, show=0.0), self.areas, self.facts.learn))
        self.thread.start()
        self.tell(type='ready', page='workbench')
        self.until(lambda: self.state().get('preset'))

    def more_areas(self, transport):
        return []

    def tell(self, **line):
        self.stdin.put(json.dumps(line))

    def ask(self, name, value=None, page='workbench'):
        self.tell(type='action', page=page, name=name, value=value)

    def posts(self, kind, page='workbench'):
        return [line['message'] for line in list(self.out.lines)
                if line['type'] == 'post' and line['page'] == page and line['message']['type'] == kind]

    def last(self, kind, key=None, page='workbench'):
        posts = self.posts(kind, page)
        return posts[-1][key or kind] if posts else None

    def state(self):
        return self.last('state') or {}

    def rows(self):
        """{id: row} of the settings page."""
        shown = (self.last('options') or {}).get('floorSettings') or {}
        return {row['id']: row for c in shown.get('categories', ()) for p in c['pages'] for row in p['rows']}

    def until(self, true, seconds=4.0):
        end = time.monotonic() + seconds
        while not (found := true()):
            assert time.monotonic() < end, f'waited in vain: {str(self.out.lines[-2:])[:600]}'
            time.sleep(0.005)
        return found

    def writes(self):
        return [(p[K.SETTING], p[K.VALUE]) for _, c, p in list(self.fake.requests) if c == Ed.WRITE_SETTING]

    def notices(self):
        return [m['text'] for m in self.posts('notice')]

    def end(self):
        self.stdin.put(None)
        self.thread.join(4)
        assert not self.thread.is_alive() and self.fake.link.errors == []
