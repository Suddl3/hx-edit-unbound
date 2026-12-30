"""TONE3000 from the sign-in to the Floor's store: the editor's own module and the library as they are, with a stand-in for every
answer of the site. The view of the site is played by `Site.pick`, which goes to the host's address as the real one does."""
import json
import time
from base64 import urlsafe_b64encode
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit
from urllib.request import urlopen

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_lite_store
import pytest
import tonesite
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.area_tone import ToneArea
from hxhost.capturestore import NO_FLOOR, NO_SAYING
from hxhost.protocol import Service
from hxhost.toollink import IDENTIFY
from test_area_library import rigs  # noqa: F401
from test_floor_amps import lite_file

TOKEN, CODE = 'made-up-token', 'made-up-code'


class Site:
    """tonesite.read_url's stand-in: nothing here reaches the net."""

    def __init__(self, folder):
        self.asked, self.folder, self.fail, self.query = [], folder, None, {}
        self.tone = {'id': 7, 'title': 'Made Up', 'gear': 'amp', 'format': 'nam', 'url': 'https://www.tone3000.com/tones/made-up'}
        self.models = [{'id': n, 'name': name, 'architecture_version': '2', 'model_url': f'https://www.tone3000.com/api/v1/files/{n}'}
                       for n, name in ((11, 'Clean'), (12, 'Loud'))]

    def read_url(self, url, *, token=None, form=None, limit=0):
        self.asked.append(url)
        at = urlsplit(url).path.removeprefix('/api/v1/')
        if self.fail and at.startswith(self.fail):
            raise tonesite.ToneError('TONE3000 returned HTTP 500.')
        if at == 'oauth/token':
            proof = urlsafe_b64encode(sha256(form['code_verifier'].encode()).digest()).rstrip(b'=').decode()
            assert (form['code'], form['redirect_uri'], proof) == (CODE, self.query['redirect_uri'], self.query['code_challenge'])
            return json.dumps({'access_token': TOKEN}).encode()
        assert token == TOKEN
        if at.startswith('files/'):
            return json.dumps({'architecture': 'WaveNet', 'weights': [float(at[6:])], 'config': {}}).encode()
        return json.dumps(self.tone if at.startswith('tones/') else {'data': self.models, 'total_pages': 1}).encode()

    def go(self, line, **answer):
        """The site sends its view back to the host's address. -> what the view then shows."""
        self.query = dict(parse_qsl(urlsplit(line['url']).query))
        assert self.query['redirect_uri'] == line['callback'] and urlsplit(line['url']).hostname == 'www.tone3000.com'
        with urlopen(line['callback'] + '?' + urlencode({'state': self.query['state'], **answer}), timeout=5) as said:
            return said.read().decode()


class Tone:
    """The TONE3000 page over a library, a store and a Floor of test_area_library."""

    def __init__(self, rig, site):
        self.rig, self.site, self.app, self.posts = rig, site, [], []
        self.area = ToneArea(rig.library, rig.area.floor, rig.area.put, lambda: 't3k_pub_x')
        self.area.send, self.area.post = self.app.append, lambda message, page: self.posts.append(message)
        rig.area.drawn.append(self.area.changed)
        self.until = rig.until

    def ask(self, name, value=None):
        self.area.own[name]('workbench', value)

    @property
    def data(self):
        return self.posts[-1]['data'] if self.posts else {}

    def opened(self):
        return [line for line in self.app if line['do'] == 'open']

    def pick(self, profile=None, count=1):
        self.until(lambda: len(self.opened()) == count)
        words = self.site.go(self.opened()[-1], code=CODE, tone_id='7')
        if profile:
            self.until(lambda: self.data['tone'] and self.data['said'] == tonesite.CHOOSE_MODEL_TEXT)
            self.ask('tray', {'do': 'profile', 'id': profile})
        return words


@pytest.fixture
def tone(rigs, tmp_path, monkeypatch):  # noqa: F811
    site = Site(tmp_path)
    monkeypatch.setattr(tonesite, 'read_url', site.read_url)

    def convert(files, workspace, converter, timeout=30):
        made = Path(workspace, Path(files[0]).stem + '.wav')
        made.write_bytes(b'RIFF')
        return [made]
    monkeypatch.setattr(tonesite, 'convert_batch', convert)
    monkeypatch.setattr(floor_lite_store, 'from_library', lambda library, identity, variant, **_: lite_file(identity, variant))
    rig = rigs(lite=True, irs={127: ('Theirs', b'\1' * 8192), 3: ('Room', b'\2' * 8192)})
    monkeypatch.setattr(rig.library, 'register_payload', lambda identity, path: None)
    rig.listed()
    tone = Tone(rig, site)
    yield tone
    tone.area.close()


def on_the_floor(rig):
    return rig.fake.buffer, dict(rig.fake.presets), dict(rig.fake.irs), dict(rig.fake.ir_samples), rig.fake.edited


def test_signed_in_picked_kept_and_put_on_the_floor(tone):
    before = on_the_floor(tone.rig)
    tone.ask('tool', {'name': 'tone'})
    assert 'go back to the program' in tone.pick(12)
    tone.until(lambda: tone.data['trial'])
    [(identity, entry)] = tone.rig.library.entries().items()
    assert entry['name'] == 'Made Up - Loud' and entry['source'] == tone.site.tone['url']
    assert not tone.rig.store.files                     # (nothing goes to the Floor unasked)
    trial = tone.data['trial']
    tone.ask('tray', {'do': 'put', 'trial': trial, 'variant': 'original'})
    tone.until(lambda: tone.rig.store.files and 'original' in tone.rig.library.entries()[identity].get('floorLite', {}))
    assert list(tone.rig.store.files.values())[0]['kind'] == 2
    # A tone is never played on a block, so there is nothing a crash could leave behind: what the page asks of a preview is
    # no request here, and neither the preset nor an IR slot, 128 among them, was written.
    for do in ('preview', 'target', 'save', 'keep', 'end', 'replace'):
        tone.ask('tray', {'do': do, 'trial': trial, 'slot': 128, 'dsp': 0, 'id': 'block0'})
    time.sleep(0.1)
    assert on_the_floor(tone.rig) == before
    assert TOKEN not in str(tone.posts) + str(tone.app) and CODE not in str(tone.posts) + str(tone.app)


def test_the_answer_of_another_visit_is_refused(tone):
    tone.ask('tool', {'name': 'tone'})
    tone.until(tone.opened)
    [line] = tone.opened()
    with pytest.raises(HTTPError):
        urlopen(line['callback'] + '?state=another&code=x&tone_id=7', timeout=5)
    assert parse_qs(urlsplit(line['url']).query)['client_id'] == ['t3k_pub_x']
    assert not tone.site.asked and tone.data['tone'] is None
    tone.pick(11)
    tone.until(lambda: tone.data['trial'])


def test_cancelled_on_the_site_or_failed_there_can_be_tried_again(tone):
    tone.ask('tool', {'name': 'tone'})
    tone.until(tone.opened)
    tone.site.go(tone.opened()[-1], canceled='true')
    tone.until(lambda: tone.data['can_retry'])
    assert tone.data['said'] == tonesite.CANCELLED_TEXT
    tone.site.fail = 'tones/'
    tone.ask('tray', {'do': 'retry'})
    tone.pick(count=2)
    tone.until(lambda: tone.data['can_retry'] and '500' in tone.data['said'])
    tone.site.fail = 'files/'
    tone.ask('tray', {'do': 'retry'})
    tone.pick(11, count=3)
    tone.until(lambda: tone.data['tray'] and tone.data['tray'][0]['state'] == 'failed')
    assert not tone.rig.library.entries()
    tone.site.fail = None
    tone.ask('tray', {'do': 'profile', 'id': 11})
    tone.until(lambda: tone.data['trial'])
    assert len(tone.rig.library.entries()) == 1


@pytest.mark.parametrize('stock', [False, True])
def test_without_a_store_the_page_says_why_and_offers_no_ir_slot(tone, stock):
    """The page's buttons Stop and Load on Floor belong to a preview: `lite` keeps them away."""
    tone.ask('tool', {'name': 'tone'})
    tone.pick(11)
    tone.until(lambda: tone.data['trial'])
    assert tone.data['full']['lite'] == {'state': 'ready', 'words': ''}
    answers = tone.rig.fake._editor[IDENTIFY]
    if stock:
        tone.rig.fake.serve(Service.EDITOR, IDENTIFY, lambda _: None)
        tone.rig.fake.lose_link()
    else:
        tone.rig.fake.lose_link(away=0.5)
    tone.until(lambda: tone.data['full']['lite'] == {'state': 'unknown', 'words': NO_SAYING if stock else NO_FLOOR})
    assert tone.data['full']['state'] != 'ready' and len(tone.data['tray']) == 1
    tone.rig.fake.serve(Service.EDITOR, IDENTIFY, answers)
    if stock:
        tone.rig.fake.lose_link()
    tone.until(lambda: tone.data['full']['lite']['state'] == 'ready')


def test_closed_in_a_download_the_tone_is_kept_and_nothing_more_is_said(tone, monkeypatch):
    began, go_on, prepare = [], [], tonesite.prepare_model

    def slow(*given):
        began.append(1)
        while not go_on:
            time.sleep(0.005)
        return prepare(*given)
    monkeypatch.setattr(tonesite, 'prepare_model', slow)
    tone.ask('tool', {'name': 'tone'})
    tone.pick(11)
    tone.until(lambda: began)
    tone.ask('toolClose')
    said = len(tone.posts)
    go_on.append(1)
    tone.until(lambda: tone.rig.library.entries())
    time.sleep(0.1)
    assert len(tone.posts) == said
