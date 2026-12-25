"""Sharing the Floor's link with HX Edit, the editor's side (docs/LINK_SHARING.md, "Sharing the link"): settings.json
"linkBridge" (off unless true) puts this editor's pinned proxy into a launch's HX Edit copy; while HX Edit runs with it,
Send to Floor, Apply now and Check the Floor again go through its link and HX Edit stays open; whenever that can't be
done, today's way (HX Edit closes while the tools run) is what happens, unchanged. No device, no HX Edit, no Floor."""
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_send  # noqa: E402
import link_proxy  # noqa: E402
from test_floor_send import FakeLibrary, FakeMemory  # noqa: E402


def x86_dll(extra=b''):
    """The smallest file is_x86_dll() takes for a 32-bit DLL."""
    data = bytearray(0x80)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3C, 0x40)
    data[0x40:0x44] = b'PE\0\0'
    struct.pack_into('<H', data, 0x44, 0x014C)
    struct.pack_into('<H', data, 0x40 + 22, 0x2002)
    return bytes(data) + extra


def load_window():
    loader = SourceFileLoader('floor_send_window', str(ROOT / 'floor_send_window.pyw'))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('floor_send_window', loader))
    loader.exec_module(module)
    return module


class SettingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.dll = self.folder / 'link-bridge' / 'WinUSB.dll'
        self.dll.parent.mkdir()
        self.dll.write_bytes(x86_dll())
        import hashlib
        self.pinned = hashlib.sha256(self.dll.read_bytes()).hexdigest()

    def test_off_unless_exactly_true(self):
        for settings in ({}, {'linkBridge': False}, {'linkBridge': 'true'}, {'linkBridge': 1}, None, []):
            self.assertEqual(link_proxy.from_setting(settings, self.dll, self.pinned), (None, None), settings)
        self.assertTrue(link_proxy.wanted({'linkBridge': True}))

    def test_on_with_the_pinned_file_gives_it(self):
        proxy, why = link_proxy.from_setting({'linkBridge': True}, self.dll, self.pinned)
        self.assertIsNone(why)
        self.assertEqual(proxy, (self.dll.resolve(), self.pinned))

    def test_on_without_the_right_file_says_why_and_gives_none(self):
        proxy, why = link_proxy.from_setting({'linkBridge': True}, self.folder / 'missing.dll', self.pinned)
        self.assertIsNone(proxy)
        self.assertIn('not in this editor', why)
        self.dll.write_bytes(x86_dll(b'changed'))
        proxy, why = link_proxy.from_setting({'linkBridge': True}, self.dll, self.pinned)
        self.assertIsNone(proxy)
        self.assertIn('not the build this editor was tested with', why)
        self.dll.write_bytes(b'MZ not a dll')
        import hashlib
        proxy, why = link_proxy.from_setting({'linkBridge': True}, self.dll, hashlib.sha256(b'MZ not a dll').hexdigest())
        self.assertIsNone(proxy)
        self.assertIn('not a 32-bit DLL', why)

    def test_the_pinned_build_is_the_one_step_2_passed_with(self):
        self.assertEqual(link_proxy.PINNED, '59a385dbc4f2f3b4378a1bc0bdf1ab1265ded81f8343382a23c02fca341785df')
        self.assertEqual(link_proxy.BUNDLED, ROOT.parent / 'link-bridge' / 'WinUSB.dll')

    def test_the_bundled_file_is_never_in_the_repository(self):
        """The DLL comes from the link-bridge CI run (pinned above), not from a commit."""
        ignored = (ROOT.parent / '.gitignore').read_text(encoding='utf-8').splitlines()
        self.assertIn('/link-bridge/', ignored)

    def test_the_proxy_goes_into_the_copy_only_with_the_setting(self):
        copy = self.folder / 'copy'
        copy.mkdir()
        proxy, _ = link_proxy.from_setting({'linkBridge': True}, self.dll, self.pinned)
        self.assertEqual(link_proxy.place(copy, proxy).read_bytes(), self.dll.read_bytes())
        with self.assertRaisesRegex(link_proxy.ProxyRefused, 'linkBridge'):
            link_proxy.check_clean(copy)

    def test_the_launcher_reads_the_setting_only_when_the_test_setting_is_absent(self):
        text = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        main = text[text.index('\ndef main():'):]
        asked = main.index('link_proxy.requested()')
        setting = main.index('link_proxy.from_setting(')
        self.assertLess(asked, setting)
        self.assertIn('if proxy is None:', main[asked:setting])
        self.assertLess(setting, main.index('floor_firmware.detect('))
        self.assertLess(setting, main.index('prepare_copy(workspace'))
        self.assertIn("describe(placed, proxy[1], by=proxy_by)", main)
        self.assertIn("'winusb-proxy-skipped'", main)

    def test_the_trace_line_says_which_setting(self):
        self.assertEqual(link_proxy.describe('x', 'ab', {}, by='setting')['by'], 'setting')
        self.assertEqual(link_proxy.describe('x', 'ab', {})['by'], 'test')


@unittest.skipUnless(os.name == 'nt', 'named pipes are Windows only')
class PipeTests(unittest.TestCase):
    def test_a_pipe_is_seen_without_being_connected_to(self):
        from multiprocessing.connection import Listener
        name = r'\\.\pipe\hx-unbound-test-%d' % os.getpid()
        self.assertFalse(link_proxy.pipe_up(name))
        listener = Listener(name, family='AF_PIPE')
        try:
            self.assertTrue(link_proxy.pipe_up(name))
            self.assertTrue(link_proxy.pipe_up(name.upper().replace('\\\\.\\PIPE\\', '\\\\.\\pipe\\')))
        finally:
            listener.close()
        self.assertFalse(link_proxy.pipe_up(name))

    def test_only_pipe_names(self):
        self.assertFalse(link_proxy.pipe_up('C:\\Windows'))


class LinkChoiceTests(unittest.TestCase):
    def test_every_tool_run_says_its_link(self):
        self.assertEqual(floor_send.tool_env({})['HX_LINK'], 'usb')
        self.assertEqual(floor_send.tool_env({}, 'pipe')['HX_LINK'], 'pipe')
        self.assertEqual(floor_send.tool_env({}, 'anything')['HX_LINK'], 'usb')
        with mock.patch.dict(os.environ, {'HX_LINK': 'pipe'}):
            self.assertEqual(floor_send.tool_env({})['HX_LINK'], 'usb')     # (never picked up from outside)

    def test_floor_pid_setting_reaches_the_tools_env(self):
        self.assertEqual(floor_send.tool_env({'floorPid': 0x424A})['HX_PID'], '0x424a')
        self.assertEqual(floor_send.tool_env({'floorPid': '0x424A'})['HX_PID'], '0x424a')
        self.assertEqual(floor_send.tool_env({'floorPid': '424a'})['HX_PID'], '0x424a')
        for bad in ('bogus', -1, 0x10000):
            self.assertNotIn('HX_PID', floor_send.tool_env({'floorPid': bad}))
        with mock.patch.dict(os.environ):
            os.environ.pop('HX_PID', None)
            self.assertNotIn('HX_PID', floor_send.tool_env({}))

    def test_run_tool_passes_the_link_on(self):
        class Done:
            stdout = iter(['{"event": "done"}\n'])
            returncode = 0

            def wait(self):
                return 0
        with mock.patch.object(floor_send.subprocess, 'Popen', return_value=Done()) as popen:
            self.assertEqual(floor_send.run_tool('look', 's', 'r', settings={}, command=['x'], link='pipe'), {'event': 'done'})
        self.assertEqual(popen.call_args.kwargs['env']['HX_LINK'], 'pipe')
        Done.stdout = iter(['{"event": "look"}\n'])
        with mock.patch.object(floor_send.subprocess, 'Popen', return_value=Done()) as popen:
            floor_send.run_tool('look', 's', 'r', settings={}, command=['x'])
        self.assertEqual(popen.call_args.kwargs['env']['HX_LINK'], 'usb')

    def test_the_start_and_close_readings_and_looks_stay_on_usb(self):
        """apply_look and read_floor run while HX Edit is closed: they never ask for the pipe."""
        import inspect
        for function in (floor_send.apply_look, floor_send.read_floor):
            self.assertNotIn("link='pipe'", inspect.getsource(function))
            self.assertNotIn('link=', inspect.getsource(function))

    def test_bridge_ready_needs_the_setting_new_tools_and_the_pipe(self):
        def ready(settings, contract, pipe):
            with mock.patch.object(floor_send, 'tools_root', return_value=Path('tools')), \
                    mock.patch.object(floor_send, 'tools_contract', return_value=contract), \
                    mock.patch.object(link_proxy, 'pipe_up', return_value=pipe):
                return floor_send.bridge_ready(settings)
        self.assertTrue(ready({'linkBridge': True}, 3, True))
        self.assertFalse(ready({}, 3, True))
        self.assertFalse(ready({'linkBridge': False}, 3, True))
        self.assertFalse(ready({'linkBridge': True}, 2, True))
        self.assertFalse(ready({'linkBridge': True}, 3, False))
        with mock.patch.object(floor_send, 'tools_root', return_value=None):
            self.assertFalse(floor_send.bridge_ready({'linkBridge': True}))

    def test_a_reading_through_the_bridge_that_failed_keeps_its_why(self):
        for why in ('no-bridge-port', 'bridge-busy', 'bridge-gone'):
            seen = floor_send.seen_from_status({'event': 'error', 'why': why, 'message': 'x', 'link': 'bridge', 'code': 1})
            self.assertEqual((seen['ok'], seen['why']), (False, why))

    def test_a_shared_send_takes_about_twice_as_long(self):
        rate = floor_send.SEND_RATE
        self.assertEqual(floor_send.send_minutes(rate * 2361), 40)
        self.assertEqual(floor_send.send_minutes(rate * 2361, floor_send.BRIDGE_PACE), 80)
        self.assertEqual(floor_send.send_minutes(rate * 10, floor_send.BRIDGE_PACE), 5)


class HandOverTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = FakeLibrary(Path(tmp.name))
        self.said = []
        self.addCleanup(setattr, floor_send, 'HANDED_OVER', floor_send.HANDED_OVER)
        self.addCleanup(setattr, floor_send, 'SHARED_WINDOW', floor_send.SHARED_WINDOW)
        self.addCleanup(setattr, floor_send, 'SHARED_KIND', floor_send.SHARED_KIND)
        self.addCleanup(setattr, floor_send, 'SHARED_STATE', floor_send.SHARED_STATE)
        floor_send.HANDED_OVER = False

    def actions(self):
        return floor_send.FloorActions(self.library, memory_of=FakeMemory, relaunch=['launcher'], settings={'linkBridge': True},
                                       close_after=0, say=lambda words, busy=False: self.said.append(words))

    def test_through_the_bridge_hx_edit_stays_open(self):
        with mock.patch.object(floor_send, 'bridge_ready', return_value=True), \
                mock.patch.object(floor_send, 'start_window') as start, \
                mock.patch.object(floor_send.threading, 'Timer') as timer:
            for kind in ('send', 'apply', 'check'):
                self.assertTrue(self.actions().hand_over(kind))
        self.assertEqual([c.kwargs['bridge'] for c in start.call_args_list], [True, True, True])
        timer.assert_not_called()                                   # (HX Edit is never asked to close)
        self.assertFalse(floor_send.HANDED_OVER)                    # (a look changed after the window is done still goes at close)
        self.assertIs(floor_send.SHARED_WINDOW, start.return_value)
        self.assertIn('HX Edit stays open', self.said[0])
        self.assertIn('HX Edit stays open', self.said[1])
        self.assertNotIn('closes', ' '.join(self.said))

    def test_the_close_leaves_the_link_to_a_shared_window_only_while_it_works(self):
        class Window:
            code = None

            def poll(self):
                return self.code
        window = Window()
        with mock.patch.object(floor_send, 'SHARED_WINDOW', window):
            self.assertTrue(floor_send.window_running())
            window.code = 0
            self.assertFalse(floor_send.window_running())
        with mock.patch.object(floor_send, 'SHARED_WINDOW', None):
            self.assertFalse(floor_send.window_running())
        text = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('if closing and (floor_send.HANDED_OVER or floor_send.window_work()):', text)

    def test_without_the_bridge_today_s_way_is_unchanged(self):
        with mock.patch.object(floor_send, 'bridge_ready', return_value=False), \
                mock.patch.object(floor_send, 'start_window') as start, \
                mock.patch.object(floor_send.threading, 'Timer') as timer:
            self.assertTrue(self.actions().hand_over('send'))
        self.assertIs(start.call_args.kwargs['bridge'], False)
        self.assertIs(timer.call_args.args[1], floor_send.close_hx_edit)
        self.assertEqual(self.said, ['Sending to the Floor in its own window. HX Edit closes now and opens again when it is done.'])

    def test_the_window_gets_bridge_only_when_asked(self):
        def command(bridge):
            with mock.patch.object(floor_send, 'readiness', return_value=(True, [])), \
                    mock.patch.object(floor_send, 'write_store', return_value=(Path('store.json'), None)), \
                    mock.patch.object(floor_send.subprocess, 'Popen') as popen:
                floor_send.start_window('apply', self.library, FakeMemory(), ['launcher'], {}, bridge=bridge)
            return popen.call_args.args[0]
        (self.library.folder / floor_send.SENT_FILE).write_text('{}', encoding='utf-8')
        self.assertIn('--bridge', command(True))
        self.assertNotIn('--bridge', command(False))


class WindowTests(unittest.TestCase):
    """The send window's work, without Tk: what it runs, on which link, and what it does after each answer."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.module = load_window()
        self.events = []

    def window(self, bridge=True, apply=False):
        import queue
        window = self.module.Window.__new__(self.module.Window)
        window.args = type('Args', (), {'store': str(self.folder / 'store.json'), 'record': str(self.folder / 'floor-sent.json'),
                                        'relaunch': '[]', 'apply': apply, 'check': False, 'bridge': bridge})()
        window.events = queue.Queue()
        window.running = True
        window.apply, window.check = apply, False
        window.bridge = bridge
        window.reopen = None if bridge else 'auto'
        window.faster = False
        return window

    def run_work(self, window, answers):
        """Window.work with run_tool answering from `answers` (one per run); the links it ran on, and its events."""
        links = []

        def run_tool(action, store, record, on_event=None, settings=None, timeout=None, command=None, link='usb'):
            links.append((action, link))
            return answers.pop(0)
        with mock.patch.object(floor_send, '_settings', return_value={}), \
                mock.patch.object(floor_send, 'live_json', return_value=Path('x.live.json')), \
                mock.patch.object(floor_send, 'run_tool', side_effect=run_tool), \
                mock.patch.object(floor_send, 'close_hx_edit') as close, \
                mock.patch.object(floor_send, 'note_send'), mock.patch.object(floor_send, 'note_look'), \
                mock.patch.object(floor_send, 'mark_applied'), mock.patch.object(self.module.time, 'sleep'):
            window.work()
        events = []
        while not window.events.empty():
            events.append(window.events.get())
        return links, events, close.call_count

    def test_a_send_through_the_bridge_finishes_with_hx_edit_open(self):
        window = self.window()
        links, events, closed = self.run_work(window, [{'event': 'done', 'link': 'bridge'}])
        self.assertEqual(links, [('send', 'pipe')])
        self.assertEqual(closed, 0)
        self.assertEqual(events[-1], {'event': 'finished', 'last': {'event': 'done', 'link': 'bridge'}})
        self.assertIsNone(window.reopen)                         # (nothing to open again: HX Edit stayed open)

    def test_close_hx_edit_for_a_faster_send_goes_on_where_it_stopped(self):
        window = self.window()
        window.faster = True                                     # (the button wrote record.cancel; the tool stopped)
        links, events, closed = self.run_work(window, [{'event': 'cancelled'}, {'event': 'error', 'busy': True},
                                                       {'event': 'done', 'link': 'usb'}])
        self.assertEqual(links, [('send', 'pipe'), ('send', 'usb'), ('send', 'usb')])
        self.assertEqual(closed, 1)
        self.assertEqual([e['event'] for e in events], ['faster', 'waiting', 'finished'])
        self.assertEqual(window.reopen, 'auto')                  # (this window closed it: it opens it again, as today)

    def test_cancel_after_faster_is_a_cancel(self):
        window = self.window()
        window.faster = True
        with mock.patch.object(self.module, 'Path') as path:     # (cancel() writes record.cancel)
            window.line = mock.Mock()
            window.cancel()
            self.assertTrue(path.called)
        links, events, closed = self.run_work(window, [{'event': 'cancelled'}])
        self.assertEqual((links, closed), ([('send', 'pipe')], 0))
        self.assertEqual(events[-1]['last'], {'event': 'cancelled'})

    def test_hx_edit_closing_meanwhile_goes_on_the_usual_way_by_itself(self):
        window = self.window()
        links, events, closed = self.run_work(window, [{'event': 'error', 'why': 'bridge-gone', 'message': 'gone'},
                                                       {'event': 'done'}])
        self.assertEqual(links, [('send', 'pipe'), ('send', 'usb')])
        self.assertEqual(closed, 0)
        self.assertEqual(window.reopen, 'offer')                 # (a button, not a surprise launch)
        self.assertEqual([e['event'] for e in events], ['gone', 'finished'])

    def test_a_floor_without_the_bridge_port_asks_before_hx_edit_closes(self):
        for why in ('no-bridge-port', 'bridge-busy'):
            window = self.window(apply=True)
            links, events, closed = self.run_work(window, [{'event': 'error', 'why': why, 'message': 'no'}])
            self.assertEqual((links, closed), ([('look', 'pipe')], 0))
            self.assertEqual(events, [{'event': 'no-bridge', 'why': why}])
            self.assertFalse(window.running)

    def test_go_usual_closes_hx_edit_and_runs_today_s_way(self):
        window = self.window()
        with mock.patch.object(floor_send, 'close_hx_edit') as close, mock.patch.object(window, 'start') as start:
            window.go_usual()
        close.assert_called_once()
        start.assert_called_once()
        self.assertEqual((window.bridge, window.reopen), (False, 'auto'))

    def test_other_errors_end_as_today(self):
        window = self.window()
        links, events, closed = self.run_work(window, [{'event': 'error', 'message': 'The Floor stopped answering.'}])
        self.assertEqual((links, closed), ([('send', 'pipe')], 0))
        self.assertEqual(events[-1]['last']['message'], 'The Floor stopped answering.')

    def test_without_the_bridge_the_window_is_today_s(self):
        window = self.window(bridge=False)
        links, events, closed = self.run_work(window, [{'event': 'error', 'busy': True}, {'event': 'done'}])
        self.assertEqual(links, [('send', 'usb'), ('send', 'usb')])
        self.assertEqual(closed, 0)
        self.assertEqual(window.reopen, 'auto')

    def test_the_end_screen_offers_to_open_hx_edit_only_when_it_is_closed(self):
        window = self.window()
        window.close, window.relaunch = 'close', 'relaunch'
        self.assertEqual(window.open_or_close(), ('Close', 'close'))
        window.reopen = 'offer'
        self.assertEqual(window.open_or_close(), ('Open HX Edit Unbound', 'relaunch'))

    def test_the_window_takes_bridge(self):
        source = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn("ap.add_argument('--bridge'", source)
        self.assertIn("'Close HX Edit for a faster send'", source)


class WordsTests(unittest.TestCase):
    """Art packs' words with the bridge up (state "bridge": true) and without it (today's, unchanged)."""

    def setUp(self):
        from test_focus_view import NODE
        if not NODE:
            self.skipTest('Node is required')
        from test_workbench_floor_send import PacksTests, run_js_source
        self.packs = PacksTests()
        self.run_js = run_js_source

    def gear_behind(self, **more):
        state = self.packs.state('gear-behind', self.packs.BEHIND, headline={'now': 'named', 'floor': '3d'}, **more)
        state['sends'].update(minutes=40, minutes_shared=80)
        return state

    def test_update_your_floor_through_hx_edit_s_link(self):
        state = self.gear_behind(bridge=True)
        found = self.packs.draw(state)
        self.assertIn('Update your Floor About 80 min · HX Edit stays open', found['text'])
        found = self.packs.draw(state, "find(packs.el, 'Update your Floor').onclick();")
        self.assertIn('through HX Edit’s link, so HX Edit stays open. It takes about 80 minutes, about twice as long as with '
                      'HX Edit closed.', found['text'])
        self.assertIn('For a faster send, the send window can close HX Edit at any point and go on from there.', found['text'])
        self.assertNotIn('Close HX Edit and send', found['buttons'])
        found = self.packs.draw(state, "find(packs.el, 'Update your Floor').onclick(); find(packs.el, 'Send').onclick();")
        self.assertEqual(found['asked'][-1], ['send'])

    def test_without_the_bridge_the_words_are_today_s(self):
        for state in (self.gear_behind(), self.gear_behind(bridge=False)):
            found = self.packs.draw(state)
            self.assertIn('Update your Floor About 40 min · HX Edit closes meanwhile', found['text'])
            found = self.packs.draw(state, "find(packs.el, 'Update your Floor').onclick();")
            self.assertIn('Close HX Edit and send', found['buttons'])
            self.assertIn('HX Edit has to close while it runs', found['text'])

    def test_apply_now_through_hx_edit_s_link(self):
        chip = {'key': 'look', 'tone': 'wait', 'first': False}
        state = self.packs.state('in-step', chip, pending=True, bridge=True)
        card = self.run_js(self.packs.source(), 'P.packsView(' + json.dumps(state) + ', {applyAsk: true}).card')
        self.assertEqual((card['title'], card['primary']), ('Apply now?', {'do': 'apply', 'label': 'Apply'}))
        self.assertIn('HX Edit stays open', card['line'])
        line = self.run_js(self.packs.source(), 'P.chipView(' + json.dumps(state) + ', {applyAsk: true})')
        self.assertEqual(line['lead'], 'Through HX Edit’s link')
        state['bridge'] = False
        card = self.run_js(self.packs.source(), 'P.packsView(' + json.dumps(state) + ', {applyAsk: true}).card')
        self.assertEqual(card['primary']['label'], 'Close HX Edit and apply')


if __name__ == '__main__':
    unittest.main()
