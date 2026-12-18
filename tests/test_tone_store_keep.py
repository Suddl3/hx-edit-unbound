"""TONE3000 on a Floor whose capture store holds its NAM Lite captures: no preview there yet (its Lite blocks play store
numbers, not User IR 128), so Select Tone downloads and converts the profile and keeps it in the NAM library on this PC
(the original .nam, which is the Full too, with its converted Lite registered as the original's payload). Nothing goes
to the Floor and no block changes until Put on Floor, which sends the version chosen. Every other Floor: the IR 128
preview exactly as before. No device, no HX Edit, no browser window; the pages' scripts run in node on a small DOM."""
import json
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_store_live  # noqa: E402
import tone_preview  # noqa: E402
from nam_library import Library  # noqa: E402
from tone3000 import ToneError  # noqa: E402
from tone_preview import TonePreview  # noqa: E402

from test_lite_store_client import FULL_ONLY, LITE_READY  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402

NODE = shutil.which('node')
TONES = {10: ({'id': 10, 'title': 'Demo', 'gear': 'amp', 'url': 'https://www.tone3000.com/tones/10'},
              [{'id': 20, 'name': 'Clean'}]),
         11: ({'id': 11, 'title': 'Other', 'gear': 'amp', 'url': 'https://www.tone3000.com/tones/11'},
              [{'id': 21, 'name': 'Lead'}])}


def nam(model):
    return json.dumps({'architecture': 'WaveNet', 'weights': [model / 100], 'config': {}, 'version': '0.5.4'}).encode()


class Browser:
    def __init__(self, actions=()):
        self.actions = Queue()
        for action in actions:
            self.actions.put(action)
        self.sent = []
        self.closed = False

    def next_action(self):
        return None if self.actions.empty() else self.actions.get_nowait()

    def send(self, kind, **value):
        self.sent.append(dict(type=kind, **value))

    def is_set(self):
        return self.closed

    def statuses(self):
        return [x for x in self.sent if x['type'] == 'status']


# A small DOM for the pages' own scripts (tone_side.html, tone_card.html), enough to draw and read back what they show
DOM = r"""
class E {
  constructor(tag) { this.tag = tag; this.children = []; this.className = ''; this.textContent = ''; this.hidden = false;
    this.disabled = false; this.title = ''; this.value = ''; this.style = {setProperty() {}, cssText: ''};
    this.parentElement = null; this.onclick = null; }
  append(...items) { for (const item of items) { const node = typeof item === 'string' ? Object.assign(new E('#text'), {textContent: item}) : item;
    node.parentElement = this; this.children.push(node); } }
  replaceChildren(...items) { this.children = []; this.append(...items); }
  get childElementCount() { return this.children.length; }
  hasAttribute() { return false; }
  addEventListener() {}
  text() { return this.textContent + this.children.map(c => c.text()).join(''); }
  all() { return [this, ...this.children.flatMap(c => c.all())]; }
  buttons() { return this.all().filter(e => e.tag === 'button' && !e.hidden).map(e => e.textContent); }
}
class Option extends E { constructor(label, value) { super('option'); this.textContent = label; this.value = String(value); } }
const found = {};
const document = {
  createElement: tag => new E(tag),
  querySelector: sel => found[sel] || (found[sel] = Object.assign(new E(sel), {parentElement: new E('parent')})),
  body: new E('body'),
};
const posted = [];
const window = {chrome: {webview: {postMessage: m => posted.push(m), addEventListener() {}}}};
"""


def run_page(name, call):
    """The page's own script on the small DOM, then `call` (JS that prints its findings as JSON)."""
    page = (ROOT / name).read_text(encoding='utf-8')
    script = page[page.index('<script>') + len('<script>'):page.rindex('</script>')]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'page.cjs')
        path.write_text(DOM + script + '\n' + call, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


class StoreKeepTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.workspace = self.tmp / 'work'
        self.workspace.mkdir()
        self.library = Library(self.tmp / 'lib')
        self.prepared = []
        self.fails = set()          # model ids whose conversion fails
        self.close_in = set()       # model ids during whose download the window is closed

    def prepare(self, model, token, workspace, converter, mode='original'):
        """prepare_model as it leaves things: the converted Lite WAV, and the original .nam kept under its name."""
        self.prepared.append(model['id'])
        if model['id'] in self.close_in:
            self.browser.closed = True
        if model['id'] in self.fails:
            raise ToneError('This profile could not be converted for the Floor.')
        name = f'Profile {model["id"]}'
        converted = Path(workspace, name + '.wav')
        converted.write_bytes(wav(payload(seed=model['id'])))
        Path(workspace, 'captures').mkdir(exist_ok=True)
        Path(workspace, 'captures', name + '.nam').write_bytes(nam(model['id']))
        return str(converted)

    def make(self, floor, bound=True):
        browser = self.browser = Browser()
        p = TonePreview(Mock(), str(self.workspace), 'unused-converter', Event(), Mock(), library=self.library, floor=floor)
        p.navigation = True
        p.session = 5
        p.browser = browser
        p.tile = {'block': 'NAM A2 Lite', 'modes': ['original']}
        p.navigation_state = dict(session=5, version=3, bound=bound, blockModel='HD2_AmpNAMLite', blockSlot=7)
        p.bounds_override = (0, 0, 800, 600)          # (sits in the Workbench: the tray is drawn from what it sends)
        self.trays = []
        p.workbench_sink = lambda kind, data: self.trays.append(json.loads(json.dumps(data))) if kind == 'tone' else None
        p.command = Mock(return_value={'slot': 128, 'freeSlots': [12]})
        return p, browser

    def run_session(self, p, browser, *actions, first=10):
        for action in ((((first, 'token'), None),) if first else ()) + actions + ('cancel',):
            browser.actions.put(action)
        clicks = []
        with patch('tone_preview.Thread'), \
             patch('tone_preview.get_tone', side_effect=lambda tone_id, token: TONES[tone_id]), \
             patch('tone_preview.prepare_model', side_effect=self.prepare), \
             patch('tone_preview.remember_link') as link, \
             patch.object(floor_store_live, 'click',
                          lambda live, library, key, action, floor, status: clicks.append((key, action))):
            p.browse(browser, 5, 't3k_pub_test')
        return clicks, link

    def identity(self, model):
        from hashlib import sha256
        return sha256(nam(model)).hexdigest()

    def cards(self, browser):
        """The titles of the classic cards drawn, in order."""
        return [x['html'] for x in browser.sent if x['type'] == 'card' and not x.get('library')]

    # ---- Select

    def test_select_keeps_it_in_the_library_and_writes_nothing(self):
        for bound in (True, False):
            with self.subTest(bound=bound):
                self.setUp()
                p, browser = self.make(LITE_READY, bound=bound)
                clicks, link = self.run_session(p, browser)
                p.command.assert_not_called()                      # no audition, no block change, nothing via HX Edit
                self.assertEqual(clicks, [])                       # nothing to the Floor before Put on Floor
                link.assert_called_once_with(20, 'https://www.tone3000.com/tones/10')   # (the tone's link, as main)
                entries = self.library.entries()
                self.assertEqual(list(entries), [self.identity(20)])
                entry = entries[self.identity(20)]
                self.assertEqual(entry['source'], 'https://www.tone3000.com/tones/10')
                self.assertEqual(entry['name'], 'Demo – Clean')
                self.assertEqual(self.library._source(self.identity(20), entry)[1], '.nam')   # the original, Full-capable
                self.assertIn(self.identity(20), self.library._payload_index)                # its Lite, registered
                row = self.trays[-1]['tray'][0]
                self.assertEqual((row['state'], row['trial'], row['kept'], row['noPreview']), ('ready', 1, True, True))
                self.assertEqual(self.trays[-1]['trial'], 1)
                self.assertFalse(self.trays[-1]['preview'])
                self.assertEqual(self.trays[-1]['keptVersions'], [])
                # (the row's card says "In your NAM library…": the tray does not repeat it as its status line)
                self.assertTrue(self.trays[-1]['storeBuild'])
                self.assertEqual((self.trays[-1]['said'], self.trays[-1]['text']), ('', ''))
                # (the classic card gets the trial, so its Put on Floor shows, and the line; no Keep: it is kept)
                status = browser.statuses()[-1]
                self.assertEqual((status['trial'], status['keep'], status['store_build']), (1, False, True))
                self.assertTrue(status['text'].startswith('In your NAM library on this PC. Preview on this Floor needs HX Edit’s link'))

    def test_a_conversion_failure_keeps_nothing_and_offers_nothing(self):
        p, browser = self.make(LITE_READY)
        self.fails = {20}
        clicks, _ = self.run_session(p, browser, 'put:1:original', 'put:0:original')
        self.assertEqual(self.library.entries(), {})
        self.assertEqual(clicks, [])
        p.command.assert_not_called()
        row = self.trays[-1]['tray'][0]
        self.assertEqual((row['state'], row['trial']), ('failed', None))
        self.assertIn('could not be converted', row['text'])
        self.assertIsNone(browser.statuses()[-1]['trial'])           # (the classic card: no Put on Floor)
        self.assertEqual(self.cards(browser), [])                     # (nor a card for the tone that failed)

    def test_closing_during_the_download_keeps_nothing(self):
        p, browser = self.make(LITE_READY)
        self.close_in = {20}
        clicks, _ = self.run_session(p, browser)
        self.assertEqual(self.library.entries(), {})
        self.assertEqual(clicks, [])
        p.command.assert_not_called()
        self.assertEqual(self.trays[-1]['tray'][0]['state'], 'failed')

    def test_the_same_tone_twice_is_one_entry_and_one_row(self):
        p, browser = self.make(LITE_READY)
        clicks, _ = self.run_session(p, browser, ((10, 'token'), None), 'put:1:original', 'put:2:original')
        self.assertEqual(list(self.library.entries()), [self.identity(20)])
        self.assertEqual(self.prepared, [20])                         # (the file made the first time)
        rows = self.trays[-1]['tray']
        self.assertEqual([(r['state'], r['trial']) for r in rows], [('ready', 2)])
        self.assertEqual(clicks, [(self.identity(20) + ':original', 'send')])      # (trial 1 is not the one shown)

    def test_a_failed_tone_after_a_kept_one_leaves_the_kept_one_shown_and_sent(self):
        p, browser = self.make(LITE_READY)
        self.fails = {21}
        clicks, _ = self.run_session(p, browser, ((11, 'token'), None), 'put:1:original')
        self.assertEqual(list(self.library.entries()), [self.identity(20)])
        self.assertEqual(clicks, [(self.identity(20) + ':original', 'send')])
        cards = self.cards(browser)
        self.assertIn('Demo', cards[-1])                              # the card still shows the tone Put on Floor sends
        self.assertNotIn('Other', cards[-1])
        self.assertEqual(browser.statuses()[-1]['trial'], 1)
        self.assertIn('could not be converted', browser.statuses()[-1]['text'])
        tray = self.trays[-1]
        self.assertEqual([(r['key'], r['state'], r['trial']) for r in tray['tray']],
                         [('11:21', 'failed', None), ('10:20', 'ready', 1)])
        self.assertEqual((tray['trial'], tray['tone']['title']), (1, 'Demo'))

    def test_a_failed_reselect_keeps_the_row_it_would_replace(self):
        p, browser = self.make(LITE_READY)
        add, calls = self.library.add, []

        def failing_second(*args, **kwargs):
            calls.append(args)
            if len(calls) > 1:
                raise OSError('The library folder could not be written.')
            return add(*args, **kwargs)
        self.library.add = failing_second
        clicks, _ = self.run_session(p, browser, ((10, 'token'), None), 'put:1:original')
        self.assertEqual(len(calls), 2)
        self.assertEqual(clicks, [(self.identity(20) + ':original', 'send')])        # the first one's, still trial 1
        rows = self.trays[-1]['tray']
        self.assertEqual([(r['state'], r['trial']) for r in rows], [('failed', None), ('ready', 1)])
        self.assertIn('could not be written', rows[0]['text'])

    # ---- After Select

    def test_put_on_floor_sends_the_version_chosen(self):
        p, browser = self.make(LITE_READY)
        clicks, _ = self.run_session(p, browser, 'put:1:original', 'put:1:full', 'put:2:original')
        self.assertEqual(clicks, [(self.identity(20) + ':original', 'send'), (self.identity(20), 'send')])
        p.command.assert_not_called()

    def test_moving_the_block_does_not_download_again(self):
        p, browser = self.make(LITE_READY)
        p.command = Mock(return_value={})
        self.run_session(p, browser, 'target:1:block3')
        self.assertEqual(self.prepared, [20])
        self.assertEqual([call.args[1] for call in p.command.call_args_list], ['target'])

    def test_an_end_or_an_ended_count_does_not_take_put_on_floor_away(self):
        p, browser = self.make(LITE_READY)
        p.command = Mock(return_value={'ended': True})          # (nothing plays: the script says ended at once)
        ended = {'navigation': dict(type='toneTarget', session=5, version=3, bound=True, ends=1, text='')}
        clicks, _ = self.run_session(p, browser, 'end', ended, 'put:1:original')
        self.assertEqual(clicks, [(self.identity(20) + ':original', 'send')])
        self.assertEqual(self.trays[-1]['tray'][0]['trial'], 1)
        self.assertFalse(any('Preview ended' in x['text'] for x in browser.statuses()))

    def test_the_picker_offers_lite_and_full_and_greys_the_rest(self):
        if NODE is None:
            self.skipTest('node is not installed')
        p, browser = self.make(LITE_READY)
        self.run_session(p, browser)
        tray = self.trays[-1]
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        start = page.index('const TONE_PUT = ')
        code = page[start:page.index('function floorTwoWays', start)]
        script = code + (f'\nconsole.log(JSON.stringify(tonePutChoices({json.dumps(tray["full"])}, '
                         f'{json.dumps(tray["keptVersions"])}, {json.dumps(tray["tray"][0]["kept"])})));')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'piece.cjs')
            path.write_text(script, encoding='utf-8')
            run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        choices = {c['key']: c for c in json.loads(run.stdout)}
        self.assertTrue(choices['original']['ok'])
        self.assertTrue(choices['full']['ok'])
        for key in ('light16', 'light14', 'pedal'):
            self.assertFalse(choices[key]['ok'])
            self.assertTrue(choices[key]['why'].endswith('version yet: make one in the NAM library (Versions).'))

    # ---- Words

    def test_the_sessions_audition_words_are_not_said_on_a_store_build(self):
        for floor, said in ((LITE_READY, False), (FULL_ONLY, True)):
            with self.subTest(floor=floor):
                self.setUp()
                p, browser = self.make(floor)
                browser.actions.put({'navigation': dict(type='toneTarget', session=5, version=3, bound=True,
                                                        label='NAM A', text='Ready to audition on this NAM block.')})
                self.run_session(p, browser)
                texts = [x.get('text') for x in browser.statuses()]
                self.assertEqual('Ready to audition on this NAM block.' in texts, said)

    def test_the_target_bar_says_library_not_audition_on_a_store_build(self):
        texts = ['Ready to audition on this NAM block.', 'Pick a tone to hear it on NAM A, Path 1.',
                 'Select a NAM block to audition.', 'This preset has no NAM block: add one to hear a tone here.']
        for floor in (LITE_READY, FULL_ONLY):
            for text in texts:
                with self.subTest(floor=floor, text=text):
                    p, browser = self.make(floor)
                    p.receive(dict(type='toneTarget', session=5, version=4, bound=True, label='NAM A', text=text))
                    words = tone_preview.STORE_READY_WORDS if floor is LITE_READY else text
                    self.assertEqual(p.navigation_state['text'], words)
                    self.assertEqual([x for x in browser.sent if x['type'] == 'target'][-1]['text'], words)
        # (a clean-up or quarantine notice is said as it is, on any Floor)
        p, browser = self.make(LITE_READY)
        p.receive(dict(type='toneTarget', session=5, version=4, bound=False, quarantined=True, text='Cleanup needs attention.'))
        self.assertEqual(p.navigation_state['text'], 'Cleanup needs attention.')

    # ---- The pages, drawn by their own scripts

    def side(self, floor, *actions):
        p, browser = self.make(floor)
        self.run_session(p, browser, *actions)
        return run_page('tone_side.html', f'window.hxToneSide({json.dumps(self.trays[-1])});' + r"""
          const box = sel => document.querySelector(sel);
          console.log(JSON.stringify({plays: box('#plays').text(), card: box('#card').text(), cardButtons: box('#card').buttons(),
            saidButtons: box('#said').buttons(), list: box('#list').text(),
            options: box('#card').all().filter(e => e.tag === 'option').map(o => [o.value, o.disabled, o.title])}));""")

    def test_the_side_panel_on_a_store_build(self):
        if NODE is None:
            self.skipTest('node is not installed')
        shown = self.side(LITE_READY)
        self.assertEqual(shown['plays'], '')                                      # no Plays on: nothing plays
        self.assertIn('In your NAM library on this PC. Preview on this Floor needs HX Edit’s link', shown['card'])
        self.assertNotIn('Playing on', shown['card'])
        # (one Put on Floor a version the tone has, named by its block; no Stop, no Keep on this PC, no picker)
        self.assertTrue(shown['cardButtons'])
        self.assertTrue(all(b.startswith('Put on Floor as ') for b in shown['cardButtons']), shown['cardButtons'])
        self.assertTrue(shown['cardButtons'][0].startswith('Put on Floor as Lite'))
        self.assertNotIn('Preview', shown['saidButtons'])
        self.assertEqual(shown['options'], [])
        self.assertNotIn('keep it on this PC', shown['card'])

    def test_the_side_panel_on_an_ir_slot_floor_is_as_before(self):
        if NODE is None:
            self.skipTest('node is not installed')
        shown = self.side(FULL_ONLY)
        self.assertIn('Plays on', shown['plays'])
        self.assertIn('Playing on', shown['card'])
        self.assertIn('Stop', shown['cardButtons'])
        self.assertIn('Keep on this PC', shown['cardButtons'])

    def test_the_side_panels_empty_and_added_words_on_a_store_build(self):
        if NODE is None:
            self.skipTest('node is not installed')
        shown = self.side(LITE_READY, ((11, 'token'), None))
        self.assertIn('Other – Lead', shown['card'])
        self.assertIn('in your library', shown['list'])                          # the first one, added before
        self.assertNotIn('heard', shown['list'])

    def card(self, floor):
        p, browser = self.make(floor)
        self.run_session(p, browser)
        return run_page('tone_card.html', f'window.hxToneStatus({json.dumps(browser.statuses()[-1], default=str)});' + r"""
          const q = sel => document.querySelector(sel);
          console.log(JSON.stringify({save: q('#save').textContent, saveHidden: q('#save').hidden, keep: q('#keep').hidden,
            preview: q('#auditionSelected').hidden, pick: q('#putVariant').hidden, status: q('#status').textContent,
            greyed: q('#putVariant').children.filter(o => o.disabled).map(o => o.title)}));""")

    def test_the_classic_card_on_a_store_build(self):
        if NODE is None:
            self.skipTest('node is not installed')
        shown = self.card(LITE_READY)
        self.assertEqual(shown['save'], 'Put on Floor')                           # (it is kept already: no "Save +")
        self.assertTrue(shown['keep'])
        self.assertTrue(shown['preview'])
        self.assertFalse(shown['pick'])
        self.assertTrue(shown['status'].startswith('In your NAM library on this PC.'))
        self.assertTrue(shown['greyed'])
        self.assertFalse(any('keep it on this PC' in why for why in shown['greyed']))

    def test_the_workbench_tray_words(self):
        # (workbench.html's tray is drawn from the whole Workbench state: its store-build words are checked as written)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("const STORE_TRAY_HEAD = 'Click a tone on the site to add it to your NAM library. Then choose a "
                      "version and Put on Floor.';", page)
        self.assertIn('if (!t.storeBuild) list.append(plays);', page)
        self.assertIn("[t.storeBuild ? 'Added this session' : 'Heard this session'", page)
        self.assertIn('if (tone && !playing && t.bound && !t.busy && !t.storeBuild && !t.question)', page)
        self.assertIn('acts.append(...(playing.noPreview ? [] : [stop]), ...(puts.childElementCount ? [puts] : [])', page)   # (no Stop when nothing plays)

    # ---- Every other Floor

    def test_an_ir_slot_floor_previews_through_user_ir_128_as_before(self):
        for floor in (FULL_ONLY, None):
            with self.subTest(floor=floor):
                self.setUp()
                p, browser = self.make(floor)
                clicks, _ = self.run_session(p, browser)
                p.command.assert_called_once()
                self.assertEqual(p.command.call_args.args[:2], (5, 'audition'))
                self.assertEqual(self.library.entries(), {})       # (kept only on Keep on this PC, as before)
                row = self.trays[-1]['tray'][0]
                self.assertEqual((row['state'], row['kept']), ('ready', False))
                self.assertNotIn('noPreview', row)
                self.assertFalse(self.trays[-1]['storeBuild'])
                self.assertFalse(browser.statuses()[-1]['store_build'])
                self.assertEqual(clicks, [])

    def test_an_ir_slot_floor_unbound_still_waits_for_a_block(self):
        p, browser = self.make(FULL_ONLY, bound=False)
        self.run_session(p, browser)
        self.assertEqual(self.prepared, [])
        self.assertEqual(self.library.entries(), {})


if __name__ == '__main__':
    unittest.main()
