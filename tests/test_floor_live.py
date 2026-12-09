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
        self.lines = []
        self.cond = threading.Condition()
        self.code = None
        me = self

        class In:
            def write(self, text):
                for line in text.splitlines():
                    me.asked.append(json.loads(line)['do'])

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
        self.assertEqual(worker.command[-1], 'live')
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
        self.answer(live, event='live', ram='live', writes=1, bytes=1, requests=4, ms=12, saving=True, missing_captures=[])
        self.assertEqual(self.applied(), {}, 'not applied before it is saved: a cut leaves it pending for the close')
        self.assertEqual(floor_live.chip(live.view(), {'key': 'look'}, True), {'key': 'live', 'tone': 'ok', 'saving': True, 'ram': 'live'})
        self.answer(live, event='saved', emmc=['header'], manifest=None, late=[], ram='live', icons_ram='live')
        self.assertEqual(self.applied()['look'], floor_send.look_hash(self.store, floor_send._read(self.folder / floor_send.SENT_FILE)))
        self.assertFalse(live.view()['saving'])
        self.assertFalse(live.change() and len(self.workers[0].asked) > 1, 'the same look again: nothing to send')
        self.assertEqual(self.workers[0].asked, ['look'])

    def test_capture_pictures_not_on_the_floor_are_said_as_a_success(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', ram='live', saving=True, missing_captures=['own.png'])
        self.assertEqual(live.view()['missing'], ['5'])
        chip = floor_live.chip(live.view(), {'key': 'look'}, True)
        self.assertEqual((chip['key'], chip['tone'], chip['slots']), ('live-missing', 'ok', ['5']))
        self.answer(live, event='saved', emmc=['header'], ram='live', icons_ram='live')
        told = self.applied()
        self.assertEqual(told['missing']['slots'], ['5'], 'said once, not tried again until the look changes')

    def test_a_background_not_on_the_floor_changes_nothing(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='error', code=3, missing=['neon'], missing_scenes=['neon'], missing_captures=[])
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

    def test_the_worker_ending_leaves_an_unsaved_change_pending(self):
        live = self.live()
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        live.change()
        self.answer(live, event='live', ram='live', saving=True, missing_captures=[])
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
        with mock.patch.object(floor_send, 'start_window', side_effect=lambda *a, **k: order.append('window')):
            actions.hand_over('send')
        self.assertEqual(order, ['release', 'window'])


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
        line = self.chip({'key': 'needs-send', 'tone': 'wait', 'slots': [], 'scenes': ['neon']})
        self.assertIn('This background isn’t on your Floor yet', line['rest'])
        line = self.chip({'key': 'in-step', 'tone': 'ok', 'source': 'read', 'ram': 'restart'})
        self.assertIn('restart it to see the new look', line['rest'])


if __name__ == '__main__':
    unittest.main()
