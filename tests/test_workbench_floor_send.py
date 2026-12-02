"""The Workbench's Floor look has the classic page's "On your Floor" strip: its state, Send to Floor (asked first: HX
Edit closes), Apply now when a look change waits, and the real-gear download. Both pages run the same actions
(floor_send.FloorActions); no device, no network and no send window here."""
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))

import floor_send  # noqa: E402
import workbench  # noqa: E402
from test_floor_send import FakeLibrary, FakeMemory  # noqa: E402
from test_focus_view import NODE, FakePane, resources  # noqa: E402


def run_js_source(source, expression):
    """The value of a JavaScript expression after the given source (UTF-8 both ways: the strip's words have "…")."""
    import subprocess
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'piece.cjs'
        script.write_text(source + f'\nprocess.stdout.write(JSON.stringify({expression}));', encoding='utf-8')
        done = subprocess.run([NODE, str(script)], capture_output=True, encoding='utf-8', timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class FloorActionsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = FakeLibrary(self.root)
        self.said = []

    def actions(self, **options):
        options.setdefault('say', lambda words, busy=False: self.said.append((words, busy)))
        return floor_send.FloorActions(self.library, memory_of=FakeMemory, relaunch=['launcher'], settings={},
                                       close_after=None, **options)

    def test_the_state_is_floor_state_with_the_download(self):
        actions = self.actions()
        with mock.patch.object(floor_send, 'floor_state', return_value={'sent': None, 'pending': False}) as state:
            self.assertEqual(actions.state(), {'sent': None, 'pending': False, 'art': None})
            actions.art = {'variant': 'named', 'done': 5, 'running': True, 'stop': threading.Event()}
            self.assertEqual(actions.state(fresh=False)['art'], {'variant': 'named', 'done': 5, 'running': True})
        self.assertEqual(state.call_count, 1)                    # (progress reuses the last state: no rebuild per MB)

    def test_a_failing_state_is_said_not_raised(self):
        with mock.patch.object(floor_send, 'floor_state', side_effect=OSError('no folder')):
            found = self.actions().state()
        self.assertEqual((found['sent'], found['ready'], found['error']), (None, False, 'no folder'))

    def test_send_and_apply_start_the_window_with_the_launchers_command_line(self):
        actions = self.actions()
        with mock.patch.object(floor_send, 'start_window') as start:
            self.assertTrue(actions.hand_over('send'))
            self.assertTrue(actions.hand_over('apply'))
            self.assertFalse(actions.hand_over('erase'))
        self.assertEqual([c.args[0] for c in start.call_args_list], ['send', 'apply'])
        self.assertEqual(start.call_args.args[3], ['launcher'])
        self.assertIn('HX Edit closes now', self.said[0][0])

    def test_hx_edit_closes_only_after_the_window_started(self):
        actions = floor_send.FloorActions(self.library, memory_of=FakeMemory, relaunch=[], settings={}, close_after=0,
                                          say=lambda *a: self.said.append(a))
        with mock.patch.object(floor_send, 'start_window', side_effect=floor_send.SendError('Missing: the Floor tools.')), \
                mock.patch.object(floor_send, 'close_hx_edit') as close, mock.patch.object(threading, 'Timer') as timer:
            self.assertFalse(actions.hand_over('send'))
        timer.assert_not_called()
        close.assert_not_called()
        self.assertEqual(self.said, [('Floor: Missing: the Floor tools.',)])
        with mock.patch.object(floor_send, 'start_window'), mock.patch.object(floor_send.threading, 'Timer') as timer:
            self.assertTrue(actions.hand_over('apply'))
        self.assertIs(timer.call_args.args[1], floor_send.close_hx_edit)

    def test_the_download_reports_through_post_and_stops(self):
        posted, finished = [], threading.Event()

        def post(art):
            posted.append(art)
            if not art.get('running'):
                finished.set()
        actions = self.actions(post=post)

        def download(variant, progress, stop):
            progress(10, 20)
            self.assertTrue(actions.art_stop())                 # Stop while it runs
            self.assertTrue(stop.is_set())
            raise floor_send.SendError('Download stopped.')
        self.assertTrue(actions.art_get('plain', download))
        self.assertFalse(actions.art_get('plain', download))     # one at a time
        self.assertTrue(finished.wait(5))
        self.assertFalse(actions.art_get('nonsense', download))
        self.assertEqual(posted[0], {'done': 10, 'total': 20, 'phase': 'download', 'running': True})
        self.assertEqual(posted[-1], {'running': False, 'error': 'Download stopped.'})
        for art in posted:
            actions.art_event(art)
        self.assertEqual(self.said[-1], ('Download stopped.', False))
        self.assertFalse(actions.state(fresh=False)['art']['running'])

    def test_the_download_words(self):
        actions = self.actions()
        actions.art = {'variant': 'named', 'running': True}
        self.assertEqual(actions.art_event({'done': 12e6, 'total': 246e6, 'running': True}),
                         'Downloading the real-gear pictures: 12 of 246 MB')
        self.assertEqual(actions.art_event({'phase': 'unzipping', 'running': True}), 'Unzipping the real-gear pictures …')
        self.assertIn('270 pictures', actions.art_event({'running': False, 'count': 270}))


class PendingTests(unittest.TestCase):
    """A background chosen in the Workbench changes floorLook / presetLooks: floor_state then says a change waits."""

    def test_a_scene_change_after_a_send_is_pending(self):
        with tempfile.TemporaryDirectory() as folder:
            library = FakeLibrary(folder)
            store_path, sent_path, _ = floor_send.paths(folder)
            sent_path.write_text(json.dumps({'written': '2026-12-02T20:00', 'pictures': 429, 'scenes': ['desert_dusk']}))
            settings = {'floorLook': {}}
            floor_send.mark_applied(floor_send.store_contents(library, FakeMemory(), settings), folder)
            actions = floor_send.FloorActions(library, memory_of=FakeMemory, settings=settings, close_after=None)
            self.assertFalse(actions.state()['pending'])
            scenes = [s['id'] for s in floor_send.floor_store.scenes()]
            settings['floorLook'] = {'assign': floor_send.floor_store.assignment({'default': scenes[-1]}, scenes)}
            self.assertTrue(actions.state()['pending'])


class WorkbenchTests(unittest.TestCase):
    def test_only_the_strips_own_asks_are_taken(self):
        check = workbench.checked_floor_ask
        self.assertEqual(check({'do': 'send'}), ('send', None))
        self.assertEqual(check({'do': 'apply'}), ('apply', None))
        self.assertEqual(check({'do': 'refresh'}), ('refresh', None))
        self.assertEqual(check({'do': 'artStop'}), ('artStop', None))
        self.assertEqual(check({'do': 'artGet', 'variant': 'plain'}), ('artGet', 'plain'))
        for bad in (None, 'send', {'do': 'artGet'}, {'do': 'artGet', 'variant': '../x'}, {'do': 'flash'}):
            self.assertIsNone(check(bad))

    def test_the_view_passes_the_state_to_the_page_and_again_when_it_loads(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        view = workbench.WorkbenchView(resources(folder.name), process_factory=lambda *a, **k: FakePane(a),
                                       exe='FocusView.exe', costs_file=None)
        self.addCleanup(view.close)
        shown = []
        view._write = lambda prefix, value: shown.append(value)
        state = {'sent': None, 'pending': False, 'ready': True, 'missing': [], 'art': None, 'when': object()}
        view._handle('floor', workbench.floor_view(state))
        self.assertEqual(shown, [])                               # (no page yet: kept for when it is ready)
        view.page_ready = True
        view._handle('floor', workbench.floor_view({'sent': None, 'pending': True}))
        self.assertEqual(shown[-1], {'type': 'floor', 'floor': {'sent': None, 'pending': True}})
        self.assertIsInstance(workbench.floor_view(state)['when'], str)      # (only what JSON carries)

    def test_the_launcher_runs_the_classic_pages_actions(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        action = launcher[launcher.index("                if name == 'floor':"):launcher.index("                if name == 'lookSave':")]
        for piece in ('checked_floor_ask(value)', 'workbench_on[0] and not focus_on[0]', 'actions.hand_over(do)',
                      'actions.art_get(variant)', 'actions.art_stop()', 'floor_refresh()'):
            self.assertIn(piece, action)
        self.assertIn('floor_send.FloorActions(library, say=say, post=post)', launcher)
        # a look change in the Workbench (or Focus Mode) shows whether a change now waits for the Floor
        look = launcher[launcher.index("                if name == 'look':"):launcher.index("                if name == 'floor':")]
        self.assertIn('floor_refresh()', look)
        classic = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn('floor_send.FloorActions(self.library, say=status,', classic)
        self.assertNotIn('art_job', classic)                      # (the download's bookkeeping is FloorActions' only)


@unittest.skipUnless(NODE, 'node is not installed')
class StripTests(unittest.TestCase):
    """floorStrip, from the page's own script, drawn with a stand-in for the document."""
    STUB = '''
const made = [];
const el = (tag, cls, words) => { const n = {tag, className: cls || '', textContent: words === undefined ? '' : String(words),
  children: [], style: {setProperty() {}}, attrs: {}, disabled: false, title: '',
  append(...k) { this.children.push(...k); }, setAttribute(k, v) { this.attrs[k] = v; }}; made.push(n); return n; };
const asked = []; const ask = (name, value) => asked.push([name, value]);
let shownLook = ''; let drawn = 0; const drawLook = () => { drawn++; };
const text = n => [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const buttons = n => [...(n.tag === 'button' && !n.disabled ? [n.textContent] : []), ...n.children.flatMap(buttons)];
const find = (n, words) => n.textContent === words ? n : n.children.map(c => find(c, words)).find(Boolean);
'''

    def strip(self, floor, then=''):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        script = re.findall(r'<script>(.*?)</script>', page, re.S)[-1]
        piece = script[script.index('let floorNow = null'):script.index('function drawLook() {')]
        return run_js_source(self.STUB + piece + f'\nfloorNow = {json.dumps(floor)};\nlet box = floorStrip();\n' + then,
                             '{text: text(box), buttons: buttons(box), asked}')

    def test_nothing_sent_yet(self):
        found = self.strip({'sent': None, 'ready': True, 'missing': [], 'pending': False, 'gear': {'pack': {}}})
        self.assertIn('Nothing sent from this PC yet', found['text'])
        self.assertEqual(found['buttons'], ['Send to Floor…', 'Get real-gear pictures'])

    def test_a_waiting_change_offers_apply_now(self):
        sent = {'when': '2026-12-02T20:15:00', 'pictures': 429, 'backgrounds': 25, 'gear': 'real', 'lookA': True}
        found = self.strip({'sent': sent, 'ready': True, 'missing': [], 'pending': True, 'gear': {'pack': {'named': True}}})
        self.assertIn('A look change is waiting', found['text'])
        self.assertIn('429 real-gear and 3D pictures and 25 backgrounds, sent 2026-12-02 20:15 (Look A)', found['text'])
        self.assertEqual(found['buttons'], ['Send again…', 'Apply now', 'Download again'])
        found = self.strip({'sent': sent, 'ready': True, 'missing': [], 'pending': False, 'gear': {}})
        self.assertIn('Up to date', found['text'])
        self.assertNotIn('Apply now', found['buttons'])

    def test_a_stopped_send_resumes(self):
        found = self.strip({'sent': None, 'partial': True, 'ready': True, 'missing': [], 'gear': {}})
        self.assertIn('A send was stopped', found['text'])
        self.assertEqual(found['buttons'][0], 'Resume sending…')

    def test_send_is_asked_first_and_apply_is_not(self):
        sent = {'when': '', 'pictures': 1, 'backgrounds': 1, 'gear': '3d'}
        found = self.strip({'sent': sent, 'ready': True, 'missing': [], 'pending': True, 'gear': {}},
                           "find(box, 'Send again…').onclick(); box = floorStrip();")
        self.assertEqual(found['asked'], [])                     # (only the question, nothing sent)
        self.assertIn('HX Edit closes while the pictures go to your Floor', found['text'])
        self.assertIn('Save any preset changes first', found['text'])
        self.assertEqual(found['buttons'], ['Not now', 'Close HX Edit and send', 'Get real-gear pictures'])
        found = self.strip({'sent': sent, 'ready': True, 'missing': [], 'pending': True, 'gear': {}},
                           "find(box, 'Send again…').onclick(); box = floorStrip(); find(box, 'Close HX Edit and send').onclick();"
                           "box = floorStrip(); find(box, 'Apply now').onclick();")
        self.assertEqual(found['asked'], [['floor', {'do': 'send'}], ['floor', {'do': 'apply'}]])

    def test_missing_tools_are_named_and_send_waits_for_them(self):
        found = self.strip({'sent': None, 'ready': False, 'missing': ['the Floor tools (hx-unbound-floor)'], 'gear': {}})
        self.assertIn('Needed first: the Floor tools (hx-unbound-floor).', found['text'])
        self.assertNotIn('Send to Floor…', found['buttons'])
        # (the developer file alone: the send window asks for it)
        found = self.strip({'sent': None, 'ready': False, 'missing': ["your firmware's developer file (.live.json)"], 'gear': {}})
        self.assertIn('Send to Floor…', found['buttons'])

    def test_the_download_shows_progress_and_stop(self):
        found = self.strip({'sent': None, 'ready': True, 'missing': [], 'gear': {},
                            'art': {'running': True, 'done': 123e6, 'total': 246e6},
                            'said': {'text': 'Downloading the real-gear pictures: 123 of 246 MB', 'busy': True}},
                           "find(box, 'Stop').onclick();")
        self.assertEqual(found['buttons'], ['Stop'])                   # (Send waits for the pictures)
        self.assertIn('123 of 246 MB', found['text'])
        self.assertEqual(found['asked'], [['floor', {'do': 'artStop'}]])
        found = self.strip({'sent': None, 'ready': True, 'missing': [], 'gear': {}},
                           "find(box, 'Get real-gear pictures').onclick();")
        self.assertEqual(found['asked'], [['floor', {'do': 'artGet', 'variant': 'named'}]])

    def test_the_state_is_asked_for_once_before_it_comes(self):
        found = self.strip(None, 'floorStrip();')
        self.assertIn('Reading…', found['text'])
        self.assertEqual(found['asked'], [['floor', {'do': 'refresh'}]])

    def test_both_views_draw_it(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('return [top, say, what, grid, foot, floorStrip()];', page)        # lookPanel: the half and full view
        self.assertIn("else if (message.type === 'floor') { floorNow =", page)


if __name__ == '__main__':
    unittest.main()
