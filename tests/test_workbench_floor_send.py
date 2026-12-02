"""Floor look's "On your Floor" strip in every layout and in Focus Mode: one component (floor_strip.js) on the Workbench's
Floor look (its three layouts), Focus Mode's Change look and the classic Floor look page, saying what the Floor is
missing with its fix one click away, and one set of actions behind it (floor_send.FloorActions). No device, no network
and no send window here."""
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
import focus_view  # noqa: E402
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
    """A background chosen in Floor look changes floorLook / presetLooks: floor_state then says a change waits; what the
    chosen look needs that the last send did not put there (floor_look.py's record) is said too."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.library = FakeLibrary(self.folder)
        self.scenes = [s['id'] for s in floor_send.floor_store.scenes()]

    def sent(self, **record):
        _, sent_path, _ = floor_send.paths(self.folder)
        sent_path.write_text(json.dumps({'written': '2026-12-02T20:00', 'pictures': 429, 'scenes': self.scenes, **record}))

    def test_a_scene_change_after_a_send_is_pending(self):
        self.sent()
        settings = {'floorLook': {}}
        floor_send.mark_applied(floor_send.store_contents(self.library, FakeMemory(), settings), self.folder)
        actions = floor_send.FloorActions(self.library, memory_of=FakeMemory, settings=settings, close_after=None)
        found = actions.state()
        self.assertEqual((found['pending'], found['stale']), (False, []))
        settings['floorLook'] = {'assign': floor_send.floor_store.assignment({'default': self.scenes[-1]}, self.scenes)}
        self.assertTrue(actions.state()['pending'])

    def test_what_the_last_send_did_not_put_there(self):
        store = {'nam': {'slots': {'3': {'picture': 'a.png'}, '7': {'picture': 'new.png'}, '12': {'picture': 'c.png'}}}}
        sent = {'nam': {'3': 'a.png', '7': 'old.png'}, 'models_dir': 'C:/x/floor-art/models-3d', 'scenes': self.scenes[1:]}
        with mock.patch.object(floor_send, 'gear_folder', return_value=Path('art/real-gear/named')):
            words = floor_send.unsent(sent, store, {})
        self.assertEqual(words, ['the capture pictures for slots 7, 12', 'the real-gear pictures with brand names', '1 new background'])
        same = {'nam': {'3': 'a.png', '7': 'new.png', '12': 'c.png'}, 'models_dir': 'models-named', 'scenes': self.scenes}
        with mock.patch.object(floor_send, 'gear_folder', return_value=Path('art/real-gear/named')):
            self.assertEqual(floor_send.unsent(same, store, {}), [])
        with mock.patch.object(floor_send, 'gear_folder', return_value=None):       # (3D chosen after a real-gear send)
            self.assertEqual(floor_send.unsent(dict(same, models_dir='models-plain'), store, {}), ['the 3D gear pictures'])
        self.assertEqual(floor_send.unsent({}, store, {}), [])                       # (an older record: no claim)


class PaneTests(unittest.TestCase):
    def test_only_the_strips_own_asks_are_taken(self):
        check = focus_view.checked_floor_ask
        self.assertIs(workbench.checked_floor_ask, check)
        self.assertEqual(check({'do': 'send'}), ('send', None))
        self.assertEqual(check({'do': 'apply'}), ('apply', None))
        self.assertEqual(check({'do': 'refresh'}), ('refresh', None))
        self.assertEqual(check({'do': 'artStop'}), ('artStop', None))
        self.assertEqual(check({'do': 'artGet', 'variant': 'plain'}), ('artGet', 'plain'))
        for bad in (None, 'send', {'do': 'artGet'}, {'do': 'artGet', 'variant': '../x'}, {'do': 'flash'}):
            self.assertIsNone(check(bad))

    def test_both_panes_pass_the_state_to_the_page_and_again_when_it_loads(self):
        for kind in (workbench.WorkbenchView, focus_view.FocusView):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            view = kind(resources(folder.name), process_factory=lambda *a, **k: FakePane(a), exe='FocusView.exe',
                        **({'costs_file': None} if kind is workbench.WorkbenchView else {}))
            self.addCleanup(view.close)
            shown = []
            view._write = lambda prefix, value: shown.append(value)
            state = {'sent': None, 'pending': False, 'ready': True, 'missing': [], 'art': None, 'when': object()}
            view._handle('floor', focus_view.floor_view(state))
            self.assertEqual(shown, [])                               # (no page yet: kept for when it is ready)
            self.assertIsInstance(view.floor['when'], str)            # (only what JSON carries)
            view._handle('pane', {'type': 'ready'})
            self.assertIn({'type': 'floor', 'floor': view.floor}, shown)
            view._handle('floor', focus_view.floor_view({'sent': None, 'pending': True}))
            self.assertEqual(shown[-1], {'type': 'floor', 'floor': {'sent': None, 'pending': True}})


class WiringTests(unittest.TestCase):
    def test_every_floor_look_has_the_one_strip(self):
        script = '<script src="floor_strip.js"></script>'
        workbench_page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        focus_page = (ROOT / 'focus_view.html').read_text(encoding='utf-8')
        # The Workbench, Classic+ and Rig on stage: one drawLook, its panel ends with the strip
        self.assertIn(script, workbench_page)
        self.assertIn('return [top, say, what, grid, foot, floorStripBox.el];', workbench_page)
        self.assertIn("else if (message.type === 'floor') { floorStripBox.set(message.floor); return; }", workbench_page)
        self.assertEqual(workbench_page.count('function drawLook('), 1)
        # Focus Mode's Change look
        self.assertIn(script, focus_page)
        self.assertIn('<div class="lookFloor" id="lookFloor"></div>', focus_page)
        self.assertIn("else if (message.type === 'floor') { floorBox.set(message.floor); return; }", focus_page)
        # Classic (HX Edit's own screen): the HX Unbound menu's Floor look page, the same script inline
        import nam_library
        page = nam_library.render_library({}, {}, None)
        self.assertIn('function FloorStrip(send, options)', page)
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        for gone in ('id="floorSend"', 'id="artGet"', 'id="floorConfirm"'):            # (no copy of its own any more)
            self.assertNotIn(gone, card)
        self.assertIn("'floor_strip.js'", (ROOT / 'build-windows.py').read_text(encoding='utf-8'))

    def test_each_layout_reaches_floor_look(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("button('look', 'Floor look', 'floor', '', 'Floor look: in place of the Edit area')", page)   # Classic+'s tools
        self.assertIn("button('look', 'Floor look', 'floor', 'un', 'Floor look: under the chain')", page)          # the rail
        self.assertIn("button.onclick = () => setView('open', 'look');", page)                                       # the stage's Scene
        self.assertIn("'look'", (ROOT / 'dsp_meter.py').read_text(encoding='utf-8'))                                # HX Unbound menu

    def test_the_launcher_runs_one_set_of_actions_for_every_pane(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('floor_send.FloorActions(library, say=say, post=post)', launcher)
        self.assertIn("floor_ask(value, workbench_on[0] and not focus_on[0])", launcher)
        self.assertIn("floor_ask(value, focus is not None and focus_on[0])", launcher)
        ask = launcher[launcher.index('            def floor_ask(value, shown):'):launcher.index('            def focus_look_save(')]
        for piece in ('checked_floor_ask(value)', 'actions.hand_over(do)', 'actions.art_get(variant)', 'actions.art_stop()', 'floor_refresh()'):
            self.assertIn(piece, ask)
        self.assertIn('return [view for view in (workbench, focus) if view is not None]', launcher)
        # a look change in either pane shows at once whether a change now waits for the Floor
        self.assertEqual(launcher.count('                            floor_refresh()'), 2)
        classic = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn('floor_send.FloorActions(self.library, say=status,', classic)
        self.assertNotIn('art_job', classic)

    def test_a_waiting_look_goes_on_when_the_editor_closes_unless_the_send_window_has_the_link(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('    if args.floor_reference:\n        apply_floor_look(closing=True)\n', launcher)
        self.assertIn('if closing and floor_send.HANDED_OVER:\n            return', launcher)
        actions = floor_send.FloorActions(FakeLibrary('.'), memory_of=FakeMemory, relaunch=[], settings={}, close_after=None)
        with mock.patch.object(floor_send, 'start_window'), mock.patch.object(floor_send, 'HANDED_OVER', False):
            actions.hand_over('apply')
            self.assertTrue(floor_send.HANDED_OVER)


@unittest.skipUnless(NODE, 'node is not installed')
class StripTests(unittest.TestCase):
    """floor_strip.js itself, drawn into a stand-in document."""
    DOC = """
const node = tag => ({tag, className: '', textContent: '', children: [], style: {setProperty() {}}, attrs: {}, disabled: false, title: '', value: '',
  append(...k) { this.children.push(...k); }, appendChild(k) { this.children.push(k); }, replaceChildren(...k) { this.children = k; },
  setAttribute(k, v) { this.attrs[k] = v; }});
globalThis.window = {document: {head: node('head'), getElementById: () => null, createElement: node}};
"""
    HELP = """
const text = n => [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const buttons = n => [...(n.tag === 'button' && !n.disabled ? [n.textContent] : []), ...n.children.flatMap(buttons)];
const find = (n, words) => n.textContent === words && n.tag === 'button' ? n : n.children.map(c => find(c, words)).find(Boolean);
const asked = [];
const strip = window.FloorStrip((d, more) => asked.push(more ? [d, more] : [d]), OPTIONS);
"""

    def source(self, options='{}'):
        return self.DOC + (ROOT / 'floor_strip.js').read_text(encoding='utf-8') + self.HELP.replace('OPTIONS', options)

    def strip(self, floor, then='', options='{}'):
        # (the strip asked for its state once as it was made: what a test clicks is what follows)
        return run_js_source(self.source(options) + f'\nstrip.set({json.dumps(floor)}); asked.length = 0;\n' + then,
                             '{text: text(strip.el), buttons: buttons(strip.el), asked}')

    SENT = {'when': '2026-12-02T20:15:00', 'pictures': 429, 'backgrounds': 25, 'gear': 'real', 'lookA': True}
    REAL = {'real': 'C:/art/named', 'pack': {'named': True, 'plain': False}}

    def test_nothing_sent_yet_offers_the_send_and_the_missing_pack(self):
        found = self.strip({'sent': None, 'ready': True, 'missing': [], 'pending': False, 'gear': {'pack': {}}})
        self.assertIn('Nothing sent from this PC yet', found['text'])
        self.assertIn('The real-gear pictures are not on this PC, so the Floor shows 3D renders.', found['text'])
        self.assertEqual(found['buttons'], ['Send to Floor…', 'Get real-gear pictures'])

    def test_a_waiting_change_offers_apply_now_and_up_to_date_offers_nothing_new(self):
        found = self.strip({'sent': self.SENT, 'ready': True, 'missing': [], 'pending': True, 'gear': self.REAL})
        self.assertIn('A look change is waiting', found['text'])
        self.assertIn('it goes on by itself when you close HX Edit Unbound', found['text'])
        self.assertIn('429 real-gear and 3D pictures and 25 backgrounds on the Floor, sent 2026-12-02 20:15 (Look A).', found['text'])
        self.assertEqual(found['buttons'], ['Apply now', 'Send again…', 'Download again'])
        found = self.strip({'sent': self.SENT, 'ready': True, 'missing': [], 'pending': False, 'gear': self.REAL})
        self.assertIn('Up to date', found['text'])
        self.assertNotIn('Apply now', found['buttons'])
        self.assertIn('Gear pictures: real gear · on this PC: with brand names', found['text'])

    def test_pictures_not_sent_offer_the_send(self):
        found = self.strip({'sent': self.SENT, 'ready': True, 'missing': [], 'pending': False, 'gear': self.REAL,
                            'stale': ['the capture picture for slot 7']})
        self.assertIn('Pictures changed since the last send', found['text'])
        self.assertIn('Not on the Floor yet: the capture picture for slot 7.', found['text'])
        self.assertEqual(found['buttons'][0], 'Send again…')

    def test_a_stopped_send_resumes(self):
        found = self.strip({'sent': None, 'partial': True, 'ready': True, 'missing': [], 'gear': self.REAL})
        self.assertIn('A send was stopped', found['text'])
        self.assertEqual(found['buttons'][0], 'Resume sending…')

    def test_send_is_asked_first_and_apply_is_not(self):
        state = {'sent': self.SENT, 'ready': True, 'missing': [], 'pending': True, 'gear': self.REAL}
        found = self.strip(state, "find(strip.el, 'Send again…').onclick();")
        self.assertEqual(found['asked'], [])                     # (only the question, nothing sent)
        self.assertIn('HX Edit closes while the pictures go to your Floor', found['text'])
        self.assertIn('Save any preset changes first', found['text'])
        self.assertEqual(found['buttons'][:2], ['Not now', 'Close HX Edit and send'])
        found = self.strip(state, "find(strip.el, 'Send again…').onclick(); find(strip.el, 'Close HX Edit and send').onclick();"
                                  "find(strip.el, 'Apply now').onclick();")
        self.assertEqual(found['asked'], [['send'], ['apply']])

    def test_missing_tools_are_said_plainly_and_send_waits_for_them(self):
        found = self.strip({'sent': None, 'ready': False, 'missing': ['the Floor tools (hx-unbound-floor)'], 'gear': self.REAL})
        self.assertIn('Needed first: the Floor tools (hx-unbound-floor).', found['text'])
        self.assertNotIn('Send to Floor…', found['buttons'])
        found = self.strip({'sent': None, 'ready': False, 'missing': ["your firmware's developer file (.live.json)"], 'gear': self.REAL})
        self.assertIn('developer file (.live.json from the firmware builder) was not found. Send to Floor asks for it.', found['text'])
        self.assertIn('Send to Floor…', found['buttons'])          # (the send window asks for it)

    def test_the_download_shows_progress_and_stop(self):
        found = self.strip({'sent': None, 'ready': True, 'missing': [], 'gear': {'pack': {}},
                            'art': {'running': True, 'done': 123e6, 'total': 246e6},
                            'said': {'text': 'Downloading the real-gear pictures: 123 of 246 MB', 'busy': True}},
                           "find(strip.el, 'Stop').onclick();")
        self.assertEqual(found['buttons'], ['Stop'])                   # (Send waits for the pictures)
        self.assertIn('123 of 246 MB', found['text'])
        self.assertEqual(found['asked'], [['artStop']])
        found = self.strip({'sent': None, 'ready': True, 'missing': [], 'gear': {'pack': {}}},
                           "find(strip.el, 'Get real-gear pictures').onclick();")
        self.assertEqual(found['asked'], [['artGet', {'variant': 'named'}]])

    def test_the_state_is_asked_for_before_it_comes_and_when_floor_look_opens(self):
        found = run_js_source(self.source() + '\nstrip.refresh();', '{text: text(strip.el), asked}')
        self.assertIn('Reading…', found['text'])
        self.assertEqual(found['asked'], [['refresh'], ['refresh']])

    def test_the_pages_own_buttons_where_it_has_them(self):
        state = json.dumps({'sent': None, 'ready': True, 'missing': [], 'gear': self.REAL})
        classes = run_js_source(self.source("{button: 'btn sm'}") + f'\nstrip.set({state});',
                                "find(strip.el, 'Send to Floor…').className")
        self.assertEqual(classes, 'btn sm pri')


if __name__ == '__main__':
    unittest.main()
