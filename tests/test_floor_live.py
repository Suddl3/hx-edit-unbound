"""The live look, the editor's side (floor_live.py, docs/LIVE_LOOK.md): with settings.json "linkBridge" on and HX Edit
holding the Floor with the link bridge, a look change goes to the Floor at once through hx-unbound-floor's
`floor_look.py live` worker, and is saved on it just after; no Apply now, no window. No device, no HX Edit, no Floor:
the worker is a stand-in process that answers with the lines the real one says."""
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_live  # noqa: E402
import floor_send  # noqa: E402
from test_floor_send import FakeLibrary, FakeMemory  # noqa: E402
from test_link_bridge_editor import load_window  # noqa: E402


class FakeWorker:
    """subprocess.Popen's stand-in for floor_look.py live: what the editor asks (asked), and lines it answers (say)."""

    def __init__(self, command, **kw):
        self.command, self.kw = command, kw
        self.asked = []
        self.asks = []
        self.lines = []
        self.cond = threading.Condition()
        self.code = None
        me = self

        class In:
            def write(self, text):
                for line in text.splitlines():
                    me.asks.append(json.loads(line))
                    me.asked.append(me.asks[-1]['do'])

            def flush(self):
                pass

            def close(self):
                pass
        self.stdin = In()
        self.stdout = self

    def say(self, **event):
        with self.cond:
            self.lines.append(json.dumps(event))
            self.cond.notify_all()

    def end(self, code=0):
        with self.cond:
            self.code = code
            self.cond.notify_all()

    def __iter__(self):
        while True:
            with self.cond:
                while not self.lines and self.code is None:
                    self.cond.wait(5)
                if self.lines:
                    line = self.lines.pop(0)
                else:
                    return
            yield line + '\n'

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        with self.cond:
            if self.code is None:
                self.cond.wait(timeout)
        return self.code

    def kill(self):
        self.end(-9)


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.library = FakeLibrary(self.folder)
        (self.folder / floor_send.SENT_FILE).write_text(json.dumps({'scenes': ['studio']}), encoding='utf-8')
        self.workers = []
        self.changes = threading.Semaphore(0)
        self.store = {'backgrounds': {'assign': {'default': 'dusk'}}, 'nam': {'slots': {'5': {'picture': 'own.png'}}}}
        for name, value in (('bridge_ready', True), ('readiness', (True, []))):
            patch = mock.patch.object(floor_send, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        for patch in (mock.patch.object(floor_live, 'tools_live', return_value=True),
                      mock.patch.object(floor_send, 'tool_command', return_value=['python', 'floor_look.py', 'live']),
                      mock.patch.object(floor_send, 'write_store', side_effect=lambda *a, **k: (self.folder / 'store.json', self.store)),
                      mock.patch.object(floor_send, 'store_contents', side_effect=lambda *a, **k: self.store)):
            patch.start()
            self.addCleanup(patch.stop)

    def popen(self, command, **kw):
        worker = FakeWorker(command, **kw)
        self.workers.append(worker)
        return worker

    def live(self):
        live = floor_live.LiveLook(self.library, FakeMemory, settings={'linkBridge': True}, popen=self.popen,
                                   on_change=self.changes.release)
        self.addCleanup(lambda: [w.end() for w in self.workers if w.code is None])
        return live

    def answer(self, live, **event):
        """The worker says a line; wait until the editor has taken it."""
        self.workers[-1].say(**event)
        self.assertTrue(self.changes.acquire(timeout=5))

    def applied(self):
        return (floor_send._read(self.folder / floor_send.LOOK_FILE) or {})

    def look(self, k=-1):
        """The hash the editor named the k-th look it asked by (the worker says it back)."""
        return [a for a in self.workers[-1].asks if a['do'] == 'look'][k]['look']

    def hash_of(self, store):
        return floor_send.look_hash(store, floor_send._read(self.folder / floor_send.SENT_FILE))

    def test_off_unless_the_bridge_and_the_tools_can_do_it(self):
        self.assertTrue(floor_live.wanted(self.library, {'linkBridge': True}))
        with mock.patch.object(floor_send, 'bridge_ready', return_value=False):
            self.assertFalse(floor_live.wanted(self.library, {}))
        with mock.patch.object(floor_live, 'tools_live', return_value=False):
            self.assertFalse(floor_live.wanted(self.library, {'linkBridge': True}))
        with mock.patch.object(floor_send, 'readiness', return_value=(False, [floor_send.LIVE_MISSING])):
            self.assertFalse(floor_live.wanted(self.library, {'linkBridge': True}))
        with mock.patch.object(floor_send, 'first_look', return_value=True):     # (the Floor's look not known here)
            self.assertFalse(floor_live.wanted(self.library, {'linkBridge': True}))
        (self.folder / floor_send.SENT_FILE).unlink()
        self.assertFalse(floor_live.wanted(self.library, {'linkBridge': True}))
        live = floor_live.LiveLook(self.library, FakeMemory, settings={}, popen=self.popen)
        with mock.patch.object(floor_send, 'bridge_ready', return_value=False):
            self.assertFalse(live.change(), 'without the bridge a change waits for Apply now, as before')
        self.assertEqual(self.workers, [])

    def test_the_worker_runs_through_hx_edit_s_link(self):
        live = self.live()
        self.assertTrue(live.start())
        worker = self.workers[0]
        self.assertEqual(worker.kw['env']['HX_LINK'], 'pipe')
        # (then the paint, "all" unless set otherwise, when the tools found here take it: HX_UNBOUND_FLOOR decides)
        self.assertEqual(worker.command, ['python', 'floor_look.py', 'live'] + floor_live.paint_args({'linkBridge': True}))
        self.assertEqual(live.view()['phase'], 'reading')
        self.answer(live, event='state', ram='live', icons_ram='live', link='bridge')
        self.assertEqual(live.view()['phase'], 'ready')

    def test_a_change_goes_at_once_and_is_marked_applied_when_saved(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        self.assertTrue(live.change())
        self.assertEqual(self.workers[0].asked, ['look'])
        self.assertTrue(live.view()['saving'])
        self.answer(live, event='live', look=self.look(), ram='live', writes=1, bytes=1, requests=4, ms=12, saving=True,
                    missing_captures=[])
        self.assertEqual(self.applied(), {}, 'not applied before it is saved: a cut leaves it pending for the close')
        self.assertEqual(floor_live.chip(live.view(), {'key': 'look'}, True), {'key': 'live', 'tone': 'ok', 'saving': True, 'ram': 'live'})
        self.answer(live, event='saved', look=self.look(), emmc=['header'], manifest=None, late=[], ram='live',
                    icons_ram='live')
        self.assertEqual(self.applied()['look'], floor_send.look_hash(self.store, floor_send._read(self.folder / floor_send.SENT_FILE)))
        self.assertFalse(live.view()['saving'])
        self.assertFalse(live.change() and len(self.workers[0].asked) > 1, 'the same look again: nothing to send')
        self.assertEqual(self.workers[0].asked, ['look'])

    def test_saving_stays_until_the_saved_that_names_the_look_on_the_floor(self):
        """A on the Floor, its save under way; B goes to the Floor during it; A's "saved" says B still waits: the chip
        stays "saving" until B's own "saved"."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        a = self.look()
        self.answer(live, event='live', look=a, ram='live', writes=1, bytes=1, requests=4, ms=12, saving=True,
                    missing_captures=[])
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        live.change()
        b = self.look()
        self.assertNotEqual(a, b)
        self.answer(live, event='live', look=b, ram='live', writes=1, bytes=1, requests=4, ms=12, saving=True,
                    missing_captures=[])
        self.answer(live, event='saved', look=a, emmc=['header'], manifest=None, late=[], ram='live', icons_ram='live',
                    saving=True, waiting=b)
        self.assertTrue(live.view()['saving'], 'B is on the Floor, not saved yet')
        self.assertEqual(floor_live.chip(live.view(), None, False)['saving'], True)
        self.answer(live, event='saved', look=b, emmc=['header'], manifest=None, late=[], ram='live', icons_ram='live',
                    saving=False, waiting=None)
        self.assertFalse(live.view()['saving'])
        self.assertEqual(self.applied()['look'], floor_send.look_hash(self.store, floor_send._read(self.folder / floor_send.SENT_FILE)))

    def test_with_older_tools_saving_stays_while_another_look_is_on_the_floor(self):
        """Tools whose "saved" says nothing of what waits: saving stays while the look on the Floor isn't the one saved."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        a = self.look()
        self.answer(live, event='live', look=a, ram='live', writes=1, bytes=1, requests=4, ms=12, saving=True,
                    missing_captures=[])
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        live.change()
        b = self.look()
        self.answer(live, event='live', look=b, ram='live', writes=1, bytes=1, requests=4, ms=12, saving=True,
                    missing_captures=[])
        self.answer(live, event='saved', look=a, emmc=['header'], manifest=None, late=[], ram='live', icons_ram='live')
        self.assertTrue(live.view()['saving'])
        self.answer(live, event='saved', look=b, emmc=['header'], manifest=None, late=[], ram='live', icons_ram='live')
        self.assertFalse(live.view()['saving'])

    def test_capture_pictures_not_on_the_floor_are_said_as_a_success(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', saving=True, missing_captures=['own.png'])
        self.assertEqual(live.view()['missing'], ['5'])
        chip = floor_live.chip(live.view(), {'key': 'look'}, True)
        self.assertEqual((chip['key'], chip['tone'], chip['slots']), ('live-missing', 'ok', ['5']))
        self.answer(live, event='saved', look=self.look(), emmc=['header'], ram='live', icons_ram='live')
        told = self.applied()
        self.assertEqual(told['missing']['slots'], ['5'], 'said once, not tried again until the look changes')

    def test_a_background_not_on_the_floor_changes_nothing(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='error', code=3, look=self.look(), missing=['neon'], missing_scenes=['neon'],
                    missing_captures=[])
        chip = floor_live.chip(live.view(), {'key': 'look'}, True)
        self.assertEqual((chip['key'], chip['scenes']), ('needs-send', ['neon']))

    def test_stale_reads_again_and_other_errors_fall_back(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        self.answer(live, event='error', code=1, why='stale', unsaved=True)
        self.assertEqual(live.view()['phase'], 'reading')
        self.answer(live, event='error', code=1, why='no-bridge-port')
        self.assertEqual(live.view()['phase'], 'error')
        look = {'key': 'look', 'tone': 'wait', 'first': False}
        self.assertEqual(floor_live.chip(live.view(), look, True)['key'], 'look', "today's chip: Apply now")
        for why in ('stale-again', 'save-failed'):
            self.answer(live, event='state', ram='live', icons_ram='live')
            live.change()
            self.answer(live, event='live', look=self.look(), ram='live', saving=True, missing_captures=[])
            self.answer(live, event='error', code=1, why=why, look=self.look(), unsaved=True, written=['icon header'],
                        not_written=['header', 'manifest'])
            view = live.view()
            self.assertEqual((view['phase'], view['why'], view['saving']), ('error', why, False))
            self.assertEqual(floor_live.chip(view, look, True)['key'], 'look', "today's chip: Apply now")
            self.assertEqual(self.applied(), {}, 'pending')

    def test_the_worker_ending_leaves_an_unsaved_change_pending(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', saving=True, missing_captures=[])
        self.workers[0].say(event='gone', unsaved=True)
        self.assertTrue(self.changes.acquire(timeout=5))
        self.workers[0].end()
        self.assertTrue(self.changes.acquire(timeout=5))
        self.assertEqual(live.view()['phase'], 'off')
        self.assertEqual(self.applied(), {}, 'pending: the close puts it on the Floor over USB, as before')
        self.assertIsNone(floor_live.chip(live.view(), None, True))

    def test_release_saves_and_ends_the_worker(self):
        live = self.live()
        live.start()
        worker = self.workers[0]
        threading.Timer(0.2, worker.end).start()
        self.assertTrue(live.release(wait=5))
        self.assertEqual(worker.asked, ['quit'])
        self.assertFalse(live.running())

    def test_block_looks_waiting_for_focus_views_table(self):
        """The tools say a look's block looks wait for Focus View's block table (blocks "next-open"): the view keeps it, the
        saving chip says it shows when Focus View opens, and a save that caught the table up (late "blocks") clears it."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', writes=0, bytes=0, requests=0, ms=12, saving=True,
                    missing_captures=[], draft=True, blocks='next-open')
        self.assertEqual(live.view()['blocks'], 'next-open')
        self.assertEqual(floor_live.chip(live.view(), {'key': 'look'}, True), {'key': 'live', 'tone': 'ok', 'saving': True, 'ram': 'next-open'})
        self.answer(live, event='saved', look=self.look(), emmc=['scene table'], manifest=None, late=['blocks'], ram='live',
                    icons_ram='live')
        self.assertEqual(live.view()['blocks'], 'live')
        # (the table appeared while idle: the tools say the same look again, now there)
        self.answer(live, event='live', look=self.look(), ram='live', writes=1, bytes=8, requests=4, ms=12, saving=False,
                    missing_captures=[], draft=True, blocks='live')
        self.assertEqual(live.view()['blocks'], 'live')
        self.answer(live, event='state', ram='live', icons_ram='live')
        self.assertIsNone(live.view()['blocks'], 'a new read knows nothing of it yet')

    def test_next_open_and_restart_words(self):
        for ram in ('next-open', 'restart'):
            chip = floor_live.chip({'phase': 'ready', 'saving': True, 'ram': ram, 'missing': [], 'scenes': []}, {'key': 'look'}, True)
            self.assertEqual(chip['ram'], ram)
            chip = floor_live.chip({'phase': 'ready', 'saving': False, 'ram': ram, 'missing': [], 'scenes': []},
                                   {'key': 'in-step', 'tone': 'ok'}, False)
            self.assertEqual((chip['key'], chip['ram']), ('in-step', ram))
        chip = floor_live.chip({'phase': 'reading', 'saving': True, 'missing': [], 'scenes': []}, {'key': 'look'}, True)
        self.assertTrue(chip['reading'])

    def test_the_watcher_starts_it_once_the_bridge_settled_never_beside_a_send_window(self):
        live = self.live()
        stop = threading.Event()
        clock = [0.0]
        waits = []

        class Stop:
            def wait(self, seconds):
                waits.append(seconds)
                clock[0] += seconds
                return len(waits) > 8
        with mock.patch.object(floor_send, 'window_running', return_value=True):
            live.watch(Stop(), settle=4.0, every=2.0, clock=lambda: clock[0])
        self.assertEqual(self.workers, [], 'a send window has the bridge')
        waits.clear()
        with mock.patch.object(floor_send, 'window_running', return_value=False):
            live.watch(Stop(), settle=4.0, every=2.0, clock=lambda: clock[0])
        self.assertEqual(len(self.workers), 1)
        del stop

    def test_hand_over_lets_the_bridge_go_first(self):
        actions = floor_send.FloorActions(self.library, memory_of=FakeMemory, relaunch=['launcher'], settings={'linkBridge': True},
                                          close_after=None)
        order = []
        actions.live = mock.Mock()
        actions.live.release.side_effect = lambda: order.append('release')
        with mock.patch.object(floor_send, 'start_window', side_effect=lambda *a, **k: order.append('window') or mock.Mock()):
            actions.hand_over('send')
        self.assertEqual(order, ['release', 'window'])

    # ---- the review's findings (2026-12-09) ---------------------------------------------------------------------------

    def test_each_look_is_named_and_a_save_marks_exactly_that_one(self):
        """Two quick changes: each its own store file, read by the worker when it gets to it, and named; the save of the
        first marks the first applied even though the second was asked meanwhile."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        a = self.store = {'backgrounds': {'assign': {'default': 'dusk'}}}
        live.change()
        b = self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        live.change()
        asks = [x for x in self.workers[0].asks if x['do'] == 'look']
        self.assertEqual([x['look'] for x in asks], [self.hash_of(a), self.hash_of(b)])
        self.assertEqual([json.loads(Path(x['input']).read_text(encoding='utf-8'))['backgrounds'] for x in asks],
                         [a['backgrounds'], b['backgrounds']], "each change's own file")
        self.answer(live, event='live', look=self.hash_of(a), ram='live', saving=True, missing_captures=[])
        self.assertFalse(Path(asks[0]['input']).exists(), 'answered: its file goes')
        self.answer(live, event='saved', look=self.hash_of(a), emmc=['header'], ram='live', icons_ram='live')
        self.assertEqual(self.applied()['look'], self.hash_of(a))
        self.answer(live, event='live', look=self.hash_of(b), ram='live', saving=True, missing_captures=[])
        self.answer(live, event='saved', look=self.hash_of(b), emmc=['header'], ram='live', icons_ram='live')
        self.assertEqual(self.applied()['look'], self.hash_of(b))
        self.assertEqual(list(self.folder.glob('floor-live-*.json')), [])

    def test_back_to_the_saved_look_while_another_waits_goes_to_the_floor(self):
        """A saved; B clicked (on the Floor, its save not done); back to A: A goes to the Floor now (the worker puts RAM
        back and drops B's save), not when a poll notices it."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        a = self.store = {'backgrounds': {'assign': {'default': 'dusk'}}}
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', saving=True, missing_captures=[])
        self.answer(live, event='saved', look=self.look(), emmc=['header'], ram='live', icons_ram='live')
        self.assertEqual(self.applied()['look'], self.hash_of(a))
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', saving=True, missing_captures=[])
        self.store = a
        self.assertTrue(live.change())
        self.assertEqual(self.look(), self.hash_of(a), 'asked, though A is the applied one')
        self.answer(live, event='live', look=self.hash_of(a), ram='live', saving=False, missing_captures=[])
        self.assertTrue(live.change())
        self.assertEqual(len([x for x in self.workers[0].asks if x['do'] == 'look']), 3, 'A again with nothing in flight: no ask')

    def test_the_same_look_clicked_again_while_on_its_way_is_asked_once(self):
        """2026-12-09: clicks while the worker read the Floor asked one look two and three times; they shared one file,
        the first answer deleted it, and the next ask failed (an error with no why). One ask is enough."""
        live = self.live()
        live.start()
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        for _ in range(3):
            self.assertTrue(live.change())
        self.assertEqual(len([x for x in self.workers[0].asks if x['do'] == 'look']), 1)

    def test_a_file_shared_by_two_asks_stays_until_the_last_is_answered(self):
        """A, B, A: the third ask shares A's file; A's first answer must not delete it before the worker reads it."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        a = self.store = {'backgrounds': {'assign': {'default': 'dusk'}}}
        live.change()
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        live.change()
        self.store = a
        live.change()
        asks = [x for x in self.workers[0].asks if x['do'] == 'look']
        self.assertEqual([x['look'] for x in asks], [self.hash_of(a), self.look(1), self.hash_of(a)])
        self.assertEqual(asks[0]['input'], asks[2]['input'])
        self.answer(live, event='live', look=self.hash_of(a), ram='live', saving=True, missing_captures=[])
        self.assertTrue(Path(asks[2]['input']).exists(), 'the third ask still waits on it')
        self.answer(live, event='live', look=self.look(1), ram='live', saving=True, missing_captures=[])
        self.assertFalse(Path(asks[1]['input']).exists())
        self.answer(live, event='live', look=self.hash_of(a), ram='live', saving=True, missing_captures=[])
        self.assertFalse(Path(asks[2]['input']).exists())

    def test_a_look_noted_missing_is_not_sent_again(self):
        """2026-12-09: a look with a capture picture the Floor lacks was answered (noted "missing"), then sent again at
        every click that left it as it was (nine times, 0 requests each)."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', saving=False, missing_captures=['own.png'])
        self.assertEqual(self.applied()['missing']['hash'], self.hash_of(self.store))
        self.assertNotEqual(self.applied().get('look'), self.hash_of(self.store))
        for _ in range(3):
            self.assertTrue(live.change())
        self.assertEqual(len([x for x in self.workers[0].asks if x['do'] == 'look']), 1)

    def test_after_saving_stopped_changes_still_go_and_the_chip_stays_on_apply_now(self):
        """The worker stopped saving (a save failed for a reason that stays): its "live" says not_saving. The change is
        on the screen, nothing is marked applied, the chip keeps today's Apply now, and the next change still goes."""
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', look=self.look(), ram='live', saving=True, missing_captures=[])
        self.answer(live, event='error', code=1, why='save-failed', look=self.look(), unsaved=True, written=[],
                    not_saving='save-failed', message='Saving the look on the Floor failed (read 0x400000 x 1).')
        self.assertEqual((live.view()['phase'], live.view()['why']), ('error', 'save-failed'))
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        self.assertTrue(live.change())
        self.answer(live, event='live', look=self.look(), ram='live', saving=False, not_saving='save-failed',
                    requests=5, missing_captures=[])
        view = live.view()
        self.assertEqual((view['phase'], view['why'], view['saving']), ('error', 'save-failed', False))
        self.assertEqual(self.applied(), {}, 'on the screen only: not applied')
        chip = floor_live.chip(view, {'key': 'look', 'tone': 'wait'}, True)
        self.assertEqual((chip['key'], chip['live_error']), ('look', 'save-failed'))
        self.assertEqual(len([x for x in self.workers[0].asks if x['do'] == 'look']), 2)

    def test_an_error_s_words_and_code_are_traced(self):
        lines = []
        live = floor_live.LiveLook(self.library, FakeMemory, settings={'linkBridge': True}, popen=self.popen,
                                   on_change=self.changes.release, trace=lines.append)
        self.addCleanup(lambda: [w.end() for w in self.workers if w.code is None])
        live.start()
        self.answer(live, event='error', code=1, look='abc', message='--input: no such file')
        entry = [x for x in lines if x.get('event') == 'error'][-1]
        self.assertEqual((entry['code'], entry['message'], entry['why']), (1, '--input: no such file', None))

    def test_a_new_worker_deletes_the_files_of_the_asks_before_it(self):
        """start() after a worker ended with asks unanswered: their files go (before, _drop saw them still in sent and
        kept every one)."""
        live = self.live()
        live.start()
        self.store = {'backgrounds': {'assign': {'default': 'neon'}}}
        live.change()
        path = Path(self.workers[0].asks[-1]['input'])
        self.assertTrue(path.exists())
        live.process = None             # (the worker gone without its reader taking it yet)
        live.start()
        self.assertFalse(path.exists())
        self.assertEqual(live.sent, [])

    def test_the_paint_is_all_unless_the_setting_says_otherwise_and_needs_tools_that_take_it(self):
        with mock.patch.object(floor_send, 'tools_root', return_value=self.folder), \
                mock.patch.object(floor_send, 'tools_contract', return_value=5):
            self.assertEqual(floor_live.paint_args({}), ['--paint', 'all'])          # (the default, as live-checked)
            self.assertEqual(floor_live.paint_args(None), ['--paint', 'all'])
            self.assertEqual(floor_live.paint_args({'livePaint': 'layer'}), ['--paint', 'layer'])
            self.assertEqual(floor_live.paint_args({'livePaint': 'all'}), ['--paint', 'all'])
            self.assertEqual(floor_live.paint_args({'livePaint': 'off'}), [])
            self.assertEqual(floor_live.paint_args({'livePaint': False}), [])
            self.assertEqual(floor_live.paint_args({'livePaint': 'yes'}), [])
        with mock.patch.object(floor_send, 'tools_root', return_value=self.folder), \
                mock.patch.object(floor_send, 'tools_contract', return_value=4):
            self.assertEqual(floor_live.paint_args({}), [], 'tools without --paint')
            self.assertEqual(floor_live.paint_args({'livePaint': 'all'}), [], 'tools without --paint')
        with mock.patch.object(floor_live, 'paint_args', return_value=['--paint', 'all']):
            live = floor_live.LiveLook(self.library, FakeMemory, settings={'linkBridge': True, 'livePaint': 'all'},
                                       popen=self.popen)
            self.addCleanup(lambda: [w.end() for w in self.workers if w.code is None])
            live.start()
        self.assertEqual(self.workers[-1].command[-2:], ['--paint', 'all'])

    def _watch(self, live, steps, settle=4.0):
        """live.watch with a clock that moves `every` (2 s) a step, for `steps` steps; each worker it starts fails at once
        (self.fail: its exit code). -> the clock times the workers started at."""
        clock = [0.0]
        started = []
        real = self.popen

        def popen(command, **kw):
            worker = real(command, **kw)
            started.append(clock[0])
            if self.fail is None:
                worker.say(event='gone', unsaved=False)
            worker.end(self.fail or 0)
            return worker
        live.popen = popen
        live.clock = lambda: clock[0]

        class Stop:
            def __init__(self):
                self.n = 0

            def wait(self, seconds):
                # (the reader thread takes the ended worker before the watcher looks again)
                for _ in range(200):
                    if live.process is None or live.process.poll() is None:
                        break
                    threading.Event().wait(0.005)
                clock[0] += seconds
                self.n += 1
                return self.n > steps
        with mock.patch.object(floor_send, 'window_running', return_value=False):
            live.watch(Stop(), settle=settle, every=2.0)
        return started

    def test_a_worker_that_keeps_failing_is_started_less_and_then_not_at_all(self):
        for code in (1, 4, 0):          # (0: ended with nothing said, the pipe still there)
            self.workers.clear()
            self.fail = code
            live = self.live()
            started = self._watch(live, 60)
            self.assertEqual(len(started), floor_live.GIVE_UP, (code, started))
            gaps = [b - a for a, b in zip(started, started[1:])]
            self.assertGreaterEqual(gaps[0], floor_live.BACKOFF[0])
            self.assertGreaterEqual(gaps[1], floor_live.BACKOFF[1])
            view = live.view()
            self.assertEqual((view['phase'], view['why']), ('error', 'gave-up'))
            self.assertFalse(live.change(), "a change goes today's way")
            self.assertEqual(len(self.workers), floor_live.GIVE_UP)
            look = {'key': 'look', 'tone': 'wait', 'first': False}
            self.assertEqual(floor_live.chip(view, look, True)['key'], 'look', "today's chip: Apply now")

    def test_a_worker_that_ends_as_the_link_goes_is_not_held_back(self):
        self.fail = None
        live = self.live()
        started = self._watch(live, 12)
        self.assertGreaterEqual(len(started), 2)
        self.assertFalse(live.gave_up)


class WindowWordsTests(unittest.TestCase):
    """The send window's end screen when the look went on but a capture picture isn't on the Floor: a success with one
    slot left, not "Needs Update your Floor" (2026-12-09, part 4)."""

    def setUp(self):
        self.module = load_window()

    def test_applied_with_a_slot_left_is_said_as_applied(self):
        words = self.module.missing_words({'event': 'missing', 'slots': ['9'], 'rest': True})
        self.assertEqual(words['title'], 'The look is on your Floor')
        self.assertIn('Slot 9 keeps its old picture', words['line'])
        self.assertNotIn('Needs', words['title'])
        words = self.module.missing_words({'event': 'missing', 'slots': ['9', '10'], 'rest': True})
        self.assertIn('Slots 9, 10 keep their old pictures', words['line'])

    def test_on_a_floor_with_a_store_the_slot_is_its_model_number(self):
        """A Floor with a capture store keys the pictures by store Model number (by_store, from floor_store.has_store)."""
        words = self.module.missing_words({'event': 'missing', 'slots': ['9'], 'rest': True, 'by_store': True})
        self.assertIn('Model 9 keeps its old picture', words['line'])
        self.assertNotIn('Slot', words['line'])
        words = self.module.missing_words({'event': 'missing', 'slots': ['9', '10'], 'rest': True, 'by_store': True})
        self.assertIn('Models 9, 10 keep their old pictures', words['line'])
        words = self.module.missing_words({'event': 'missing', 'slots': ['9'], 'rest': False, 'by_store': True})
        self.assertIn('Model 9 uses a picture', words['line'])
        words = self.module.missing_words({'event': 'missing', 'slots': [], 'rest': True, 'by_store': True})
        self.assertIn('One capture keeps its old picture', words['line'])
        words = self.module.missing_words({'event': 'missing', 'slots': ['9'], 'rest': True, 'by_store': False})
        self.assertIn('Slot 9 keeps its old picture', words['line'])
        words = self.module.missing_words({'event': 'missing', 'slots': [], 'rest': True})
        self.assertIn('One capture slot keeps its old picture', words['line'])

    def test_the_window_takes_the_mode_from_has_store(self):
        source = (Path(self.module.__file__)).read_text(encoding='utf-8')
        self.assertIn("'by_store': floor_send.floor_store.has_store(settings)", source)

    def test_nothing_changed_still_says_it_needs_an_update(self):
        words = self.module.missing_words({'event': 'missing', 'slots': [], 'rest': False})
        self.assertEqual(words['title'], 'Needs Update your Floor')
        self.assertIn('nothing changed', words['line'])


class ChipWordsTests(unittest.TestCase):
    """floor_packs.js's words for the live look's chip."""

    def setUp(self):
        from test_focus_view import NODE
        if not NODE:
            self.skipTest('Node is required')
        from test_workbench_floor_send import PacksTests, run_js_source
        self.packs = PacksTests()
        self.run_js = run_js_source

    def chip(self, chip, **more):
        state = self.packs.state('in-step', chip, live=True, **more)
        return self.run_js(self.packs.source(), 'P.chipView(' + json.dumps(state) + ', {})')

    def test_words(self):
        line = self.chip({'key': 'live', 'tone': 'ok', 'saving': True, 'ram': 'live'})
        self.assertEqual((line['lead'], line['rest']), ('On your Floor', ' · saving'))
        self.assertNotIn('actions', line, 'no Apply now')
        line = self.chip({'key': 'live', 'tone': 'wait', 'reading': True})
        self.assertEqual(line['lead'], 'Reading your Floor’s look')
        line = self.chip({'key': 'live', 'tone': 'ok', 'saving': True, 'ram': 'next-open'})
        self.assertIn('when Focus View opens', line['rest'])
        line = self.chip({'key': 'live-missing', 'tone': 'ok', 'slots': ['9']})
        self.assertEqual((line['tone'], line['lead']), ('ok', 'On your Floor'))
        self.assertIn('slot 9’s picture needs Update your Floor', line['rest'])
        line = self.chip({'key': 'live-missing', 'tone': 'ok', 'slots': ['9']}, by_store=True)
        self.assertIn('Model 9’s picture needs Update your Floor', line['rest'])
        line = self.chip({'key': 'needs-send', 'tone': 'wait', 'slots': ['9'], 'live': True}, by_store=True)
        self.assertIn('Model 9’s picture not on the Floor yet', line['rest'])
        line = self.chip({'key': 'needs-send', 'tone': 'wait', 'slots': [], 'scenes': ['neon']})
        self.assertIn('This background isn’t on your Floor yet', line['rest'])
        line = self.chip({'key': 'in-step', 'tone': 'ok', 'source': 'read', 'ram': 'restart'})
        self.assertIn('restart it to see the new look', line['rest'])


if __name__ == '__main__':
    unittest.main()
