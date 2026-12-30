"""TONE3000 in the Workbench, with the site, its sign-in and its downloads as stand-ins: nothing here reaches it."""
import json
import queue
import time
from pathlib import Path
from types import SimpleNamespace

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import pytest
import tonesite
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.area_tone import ToneArea, _Selection
from nam_library import Library

TONE = {'id': 7, 'title': 'Made Up', 'gear': 'amp', 'url': 'https://www.tone3000.com/tones/made-up'}
SITE = 'https://www.tone3000.com/api/v1/oauth/authorize?redirect_uri=http%3A%2F%2F127.0.0.1%3A5%2Fcallback'


@pytest.fixture
def rig(tmp_path, monkeypatch):
    rig = SimpleNamespace(picks=queue.Queue(), app=[], posts=[], put=[], models=[{'id': 11, 'name': 'Clean'}, {'id': 12, 'name': 'Loud'}],
                          key='t3k_pub_x', links=[], fail=None)

    def select(client, stopped, *, open_browser):
        assert client == rig.key and open_browser(SITE)
        while not stopped.is_set():
            try:
                found = rig.picks.get(timeout=0.02)
            except queue.Empty:
                continue
            if isinstance(found, Exception):
                raise found
            return found
        return None

    def prepare(model, token, workspace, converter, mode='original'):
        if rig.fail:
            raise rig.fail
        made = Path(workspace, f"{model['name']} {model['id']}.wav")
        made.write_bytes(b'RIFF')
        (Path(workspace) / 'captures').mkdir()
        capture = {'architecture': 'WaveNet', 'weights': [float(model['id'])], 'config': {}}
        (Path(workspace) / 'captures' / (made.stem + '.nam')).write_text(json.dumps(capture))
        return made
    monkeypatch.setattr(tonesite, 'select_tone', select)
    monkeypatch.setattr(tonesite, 'get_tone', lambda id, token: (TONE, rig.models))
    monkeypatch.setattr(tonesite, 'prepare_model', prepare)
    monkeypatch.setattr(tonesite, 'remember_link', lambda *a: rig.links.append(a))
    rig.library = Library(tmp_path / 'library')
    monkeypatch.setattr(rig.library, 'register_payload', lambda identity, path: None)
    rig.area = ToneArea(rig.library, lambda: (None, None), lambda *a: rig.put.append(a), lambda: rig.key)
    rig.area.send, rig.area.post = rig.app.append, lambda message, page: rig.posts.append(message)
    rig.ask = lambda name, value=None: rig.area.own[name]('workbench', value)
    rig.data = lambda: rig.posts[-1]['data']

    def until(true, seconds=4):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, rig.posts[-1:]
            time.sleep(0.005)
    rig.until = until
    yield rig
    rig.area.close()


def test_a_picked_tone_is_kept_and_put_on_the_floor(rig):
    rig.ask('tool', {'name': 'tone', 'x': 0, 'y': 0, 'w': 9, 'h': 9})
    rig.until(lambda: rig.app)
    assert rig.app == [{'type': 'tone', 'do': 'open', 'url': SITE, 'callback': 'http://127.0.0.1:5/callback'}]
    rig.picks.put((7, 'token'))
    rig.until(lambda: rig.data()['tone'])
    assert [p['id'] for p in rig.data()['tone']['profiles']] == [11, 12] and rig.data()['said'] == tonesite.CHOOSE_MODEL_TEXT and not rig.library.entries()
    rig.ask('tray', {'do': 'profile', 'id': 99})
    rig.ask('tray', {'do': 'profile', 'id': 12})
    rig.until(lambda: rig.data()['trial'])
    [(identity, entry)] = rig.library.entries().items()
    [item] = rig.data()['tray']
    assert item['libId'] == identity and item['noPreview'] and item['state'] == 'ready' and rig.data()['tone']['profile'] == 1
    assert entry['name'] == 'Made Up - Loud' and entry['source'] == TONE['url'] and rig.links == [(12, TONE['url'])]
    rig.ask('tray', {'do': 'put', 'trial': 77, 'variant': 'full'})
    rig.ask('tray', {'do': 'put', 'trial': item['trial'], 'variant': 'nothing'})
    rig.ask('tray', {'do': 'put', 'trial': item['trial'], 'variant': 'light16'})
    rig.ask('tray', {'do': 'full', 'trial': item['trial']})
    assert rig.put == [(identity, 'light16'), (identity, 'full')]
    assert len(rig.app) == 2                            # (the site is there for the next)
    rig.ask('tray', {'do': 'source'})
    assert rig.app[-1] == {'type': 'tone', 'do': 'outside', 'url': TONE['url']}
    assert 'token' not in str(rig.posts)


def test_every_version_is_offered_the_number_of_its_amp(rig, monkeypatch):
    import floor_firmware
    rig.models = rig.models[:1]
    rig.ask('tool', {'name': 'tone'})
    rig.picks.put((7, 'token'))
    rig.until(lambda: rig.posts and rig.data()['trial'])
    [identity] = rig.library.entries()
    assert 'ownFree' not in rig.data()['full']
    monkeypatch.setattr(floor_firmware, 'version_store', lambda firmware: True)
    rig.library.change_amp(identity, lambda _: {'num': 8, 'versions': {}, 'todo': {}})
    own = rig.area._data()['full']['ownFree']
    assert own[f'{identity}:full'] == own[f'{identity}:original'] == 8


def test_one_profile_needs_no_choice_and_a_failed_one_says_so(rig):
    rig.models, rig.fail = rig.models[:1], tonesite.ToneError('No luck.')
    rig.ask('tool', {'name': 'tone'})
    rig.picks.put((7, 'token'))
    rig.until(lambda: rig.posts and rig.data()['tray'] and rig.data()['tray'][0]['state'] == 'failed')
    rig.until(lambda: rig.data()['said'] == 'No luck.')
    assert not rig.library.entries() and rig.data()['trial'] is None
    rig.fail = None
    rig.ask('tray', {'do': 'profile', 'id': 11})
    rig.until(lambda: rig.data()['trial'])
    assert [item['state'] for item in rig.data()['tray']] == ['ready']


def test_a_change_of_the_library_is_shown(rig):
    rig.ask('tool', {'name': 'tone'})
    rig.until(lambda: rig.app)
    before = len(rig.posts)
    rig.library.changed()
    rig.until(lambda: len(rig.posts) > before)
    rig.ask('toolClose')
    time.sleep(0.05)
    before = len(rig.posts)
    rig.library.changed()
    time.sleep(0.05)
    assert len(rig.posts) == before


def test_closed_and_tried_again(rig):
    rig.ask('tool', {'name': 'tone'})
    rig.until(lambda: rig.app)
    rig.picks.put(tonesite.ToneError('Not reached.'))
    rig.until(lambda: rig.data()['can_retry'])
    assert rig.data()['said'] == 'Not reached.'
    rig.ask('tray', {'do': 'retry'})
    rig.until(lambda: len(rig.app) == 2)
    visit = rig.area._visit
    rig.ask('toolClose')
    assert visit.is_set() and rig.app[-1] == {'type': 'tone', 'do': 'close'}


def test_without_a_key_nothing_is_opened(rig):
    rig.key = ''
    rig.ask('tool', {'name': 'tone'})
    rig.until(lambda: rig.posts and rig.data()['can_retry'])
    assert not rig.app and 'Publishable Key' in rig.data()['said'] and 'File > Preferences' in rig.data()['said']
    rig.key = 't3k_pub_x'                                # (put in there: used at the next try)
    rig.ask('tray', {'do': 'retry'})
    rig.until(lambda: rig.app)


def test_a_line_for_the_app_goes_out_as_it_is():
    """From the page's `tool` to the app, through Pages."""
    from hxhost.pages import Pages
    from test_pages import Out, StandIn

    class Tool(ToneArea):
        def __init__(self):
            self.asks, self.chooses, self.through, self.own = {}, {}, {}, {'tool': lambda page, value: self._show(SITE, _Selection())}
    out, area = Out(), Tool()
    send = lambda line: out.write(json.dumps(line))
    Pages(StandIn(), send, [area]).handle({'type': 'action', 'page': 'workbench', 'name': 'tool', 'value': {}})
    assert out.lines == [{'type': 'tone', 'do': 'open', 'url': SITE, 'callback': 'http://127.0.0.1:5/callback'}]
