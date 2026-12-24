"""Mac slice 8-4: the Floor's capture store on the Mac, as the .pyw has it (floor_store_macos.FloorStoreMac).

The store sessions at the start and at the close (the .pyw's run_launch_store_session) on the Mac's libusb link, the
library pages' store state (library_store, store_shown), Send / Remove capture to Floor at once through HX Edit's own
link (floor_store_live.LiveStore over floor_link_macos.js's installFloorStoreLiveMac), the Floor view's store read and
Remove by number, and the launcher's order (one USB link at a time). Each is checked against the .pyw's own function
where there is one. No HX Edit, no Floor."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import floor_capture_store as fcs  # noqa: E402
import floor_firmware  # noqa: E402
from floor_firmware import FloorFirmware, FloorStore, KIND_FULL, KIND_LITE, KIND_PEDAL  # noqa: E402
import floor_settings_macos  # noqa: E402
import floor_store_macos  # noqa: E402
import workbench_macos  # noqa: E402
from test_floor_capture_store import STORE  # noqa: E402
from test_mac_workbench_library import FakeLibrary, ID  # noqa: E402
from test_startup_problems import launcher_module  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402

NODE = shutil.which('node')
READY = FloorFirmware(store=STORE, full=True, engine=True, source='floor')
LAUNCHER = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')


def store_floor(kinds):
    return FloorFirmware(store=FloorStore(fmt=2, n=128, lo=1, hi=128, layout=0x1234ABCD, vmap=0x00C0FFEE5EED,
                                          put_max=960, kinds=kinds), source='floor')


FLOORS = (None, FloorFirmware(), READY, store_floor((KIND_FULL,)), store_floor((KIND_FULL, KIND_LITE)),
          store_floor((KIND_PEDAL,)), FloorFirmware(store=STORE, source='settings'))


class Traces(list):
    def __call__(self, line):
        self.append(line)


def mac(floor, **kwargs):
    traces = Traces()
    kwargs.setdefault('libusb', Path('/copy/libusb-1.0.0.dylib'))
    kwargs.setdefault('firmware_tools', Path('/tools'))
    return floor_store_macos.FloorStoreMac(floor, trace=traces, **kwargs), traces


class TheSessions(unittest.TestCase):
    """run_launch_store_session's choices, with the Mac's transport handed in."""

    def windows(self, floor, closing, env):
        launcher = launcher_module()
        launcher.trace = lambda line: None
        seen = []
        with mock.patch.dict(os.environ, env):
            launcher.run_launch_store_session(floor, library=object(), closing=closing,
                                              run=lambda f, l, **kw: seen.append(kw) or None)
        if seen:
            seen[0]['firmware_tools'] = 'tools'
        return seen

    def test_the_same_sessions_as_windows(self):
        for floor in FLOORS:
            for closing in (False, True):
                for env in ({}, {'HX_UNBOUND_LIVE_SELF_CHECK': '1'}):
                    store, _ = mac(floor, firmware_tools='tools', transport_factory=lambda: 'link')
                    seen = []
                    with mock.patch.dict(os.environ, env):
                        store.launch_session(library=object(), closing=closing,
                                             run=lambda f, l, **kw: seen.append(kw) or None)
                    expected = self.windows(floor, closing, env)
                    for kw in expected:
                        kw['transport'] = 'link'
                    self.assertEqual(seen, expected, (floor, closing, env))

    def test_the_link_is_the_macs_libusb_one_opened_only_when_asked(self):
        store, _ = mac(READY, libusb=Path('/copy/libusb'), firmware_tools=Path('/tools'))
        found = []
        with mock.patch('floor_firmware_macos.find_floor', lambda libusb: found.append(libusb) or 'device'):
            link = store.transport()
            self.assertIsInstance(link, fcs.PrelaunchTransport)
            self.assertEqual(found, [])                        # (nothing opened until the first request)
            self.assertEqual(link.find(), 'device')
        import floor_firmware_macos
        self.assertIs(link.opener, floor_firmware_macos.open_link)
        self.assertEqual((link.firmware_tools, link.link_timeout), (Path('/tools'), fcs.SESSION_LINK_TIMEOUT))
        self.assertEqual(found, [Path('/copy/libusb')])

    def test_a_session_is_kept_and_traced_as_windows_traces_it(self):
        report = fcs.SessionReport(ran=True, results=[('a' * 64, 'send', 'ok'), ('b' * 64, 'send', 'locked')], listed=[],
                                   seconds=1.234, requests=9)
        store, traces = mac(READY, transport_factory=lambda: 'link')
        self.assertIs(store.launch_session(library=object(), run=lambda *a, **k: report), report)
        self.assertIs(store.session, report)
        launcher = launcher_module()
        windows = []
        launcher.trace = windows.append
        launcher.run_launch_store_session(READY, library=object(), run=lambda *a, **k: report)
        self.assertEqual(list(traces), windows)
        self.assertNotIn('a' * 64, json.dumps(list(traces)))

    def test_nothing_stops_a_launch(self):
        def boom(floor, library, **kw):
            raise RuntimeError('USB exploded')
        store, traces = mac(READY, transport_factory=lambda: 'link')
        self.assertIsNone(store.launch_session(library=object(), run=boom))
        self.assertEqual(traces[-1]['event'], 'floor-store-failed')

        def interrupt(floor, library, **kw):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            store.launch_session(library=object(), run=interrupt)
        broken, traces = mac(READY, transport_factory=lambda: (_ for _ in ()).throw(OSError('no libusb')))
        self.assertIsNone(broken.launch_session(library=object(), run=lambda *a, **k: 1 / 0))
        self.assertEqual(traces[-1]['event'], 'floor-store-failed')

    def test_the_close_waits_for_clicks_lets_the_link_go_and_leaves_it_to_a_send_window(self):
        events = []
        store, _ = mac(READY, transport_factory=lambda: 'link', sleep=lambda s: events.append(('sleep', s)))
        report = fcs.SessionReport(ran=True)
        store.launch_session = lambda library=None, closing=False, run=None: events.append(('store', closing)) or report
        click = threading.Thread(target=lambda: events.append(('click',)), name=fcs.QUEUE_THREAD)
        import floor_send
        with mock.patch.object(floor_send, 'HANDED_OVER', False), mock.patch.object(floor_send, 'window_running', lambda: False):
            click.start()
            self.assertIs(store.close(), report)
        self.assertEqual(events, [('click',), ('sleep', floor_store_macos.LET_GO), ('store', True)])
        events.clear()
        for handed, running in ((True, False), (False, True)):
            with mock.patch.object(floor_send, 'HANDED_OVER', handed), mock.patch.object(floor_send, 'window_running', lambda: running):
                self.assertIsNone(store.close())
        self.assertEqual(events, [])
        nothing, _ = mac(FloorFirmware(), sleep=lambda s: events.append(('sleep', s)))
        self.assertIsNone(nothing.close())          # (no store: no wait, nothing opened)
        self.assertEqual(events, [])


class TheLibraryPages(unittest.TestCase):
    def test_the_store_state_is_windows(self):
        launcher = launcher_module()
        for floor in FLOORS:
            store, _ = mac(floor)
            with mock.patch.object(launcher, 'FLOOR_SEEN', floor):
                self.assertEqual(store.library_store(), launcher.library_store(), floor)
                self.assertEqual(store.shown(), launcher.store_shown(), floor)
                live = mock.Mock(offered=True, list_problem=None)
                live.listing.return_value = (None, None)
                store.live = live
                with mock.patch.object(launcher, 'FLOOR_STORE_SESSION', store.session):
                    self.assertEqual(store.library_store(), launcher.library_store(live), floor)
        self.assertEqual(live.listing.call_args_list[-1], mock.call(None))

    def test_the_views_options_say_the_store(self):
        store, _ = mac(READY)
        self.assertEqual(store.view_options(), {'storeShown': True, 'storeModels': list(floor_firmware.store_models(READY))})
        store, _ = mac(FloorFirmware())
        self.assertEqual(store.view_options(), {'storeShown': False})


class TheScript(unittest.TestCase):
    def test_the_link_goes_in_once_for_the_store_and_the_settings(self):
        store, _ = mac(READY)
        settings = mock.Mock()
        settings.changing.return_value = True
        both = floor_store_macos.link_script(SRC, store, settings)
        self.assertEqual(both['texts'], [(SRC / name).read_text(encoding='utf-8') for name in floor_settings_macos.LINK_SCRIPTS])
        install = both['install']
        self.assertEqual(install.count('createFloorLinkMac('), 1)
        self.assertEqual(install.count('const floorLinkGate'), 1)
        self.assertTrue(install.startswith(floor_settings_macos.LINK_HEAD))
        self.assertIn(floor_store_macos.STORE_INSTALL, install)
        self.assertIn(floor_settings_macos.SETTINGS_BODY, install)
        settings.changing.return_value = False
        alone = floor_store_macos.link_script(SRC, store, settings)['install']
        self.assertEqual(alone, floor_settings_macos.LINK_HEAD + floor_store_macos.STORE_INSTALL)
        settings.changing.return_value = True
        self.assertEqual(floor_store_macos.link_script(SRC, None, settings)['install'], floor_settings_macos.SETTINGS_INSTALL)
        self.assertEqual(floor_settings_macos.SETTINGS_INSTALL, floor_settings_macos.LINK_HEAD + floor_settings_macos.SETTINGS_BODY)
        settings.changing.return_value = False
        self.assertIsNone(floor_store_macos.link_script(SRC, None, settings))
        self.assertIsNone(floor_store_macos.link_script(SRC, None, None))
        # (a Floor without a store this editor writes: its sender is not installed, its exports say why)
        bare, _ = mac(FloorFirmware())
        self.assertEqual(bare.script_install(), floor_store_macos.STORE_ABSENT)
        self.assertEqual(mac(FloorFirmware(store=STORE, source='settings'))[0].script_install(), floor_store_macos.STORE_ABSENT)
        self.assertEqual(store.script_install(), floor_store_macos.STORE_INSTALL)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_install_runs_as_windows_wires_it(self):
        out = self.run_install(floor_store_macos.STORE_INSTALL)
        self.assertEqual(out['sent'], [{'type': 'floorStoreLive', 'event': 'ready'}])
        self.assertEqual(out['options'], {'link': 'link', 'busy': True, 'pause': [True, 30], 'gate': {'owner': ''}})
        self.assertEqual(out['exports'], ['kept', 'floorStoreUsers', 'floorStoreStatus', 'floorStoreRequest', 'floorStorePause'])
        self.assertEqual(out['status'], {'ready': True})
        # (a Remove's presets: namView.storeUsers with the edit buffer's reader, target_binding's peekValue)
        self.assertEqual(out['users'], {'number': 7, 'variant': 'full', 'peek': ['buffer', 0, 'block1', 'Index']})
        absent = self.run_install(floor_store_macos.STORE_ABSENT)
        self.assertEqual(absent['sent'], [{'type': 'floorStoreLive', 'event': 'unavailable', 'error': 'no capture store on this Floor'}])
        self.assertEqual(absent['status'], {'ready': False, 'why': 'unavailable'})
        broken = self.run_install(floor_store_macos.STORE_INSTALL, link='null')
        self.assertEqual(broken['sent'][0]['event'], 'unavailable')
        self.assertEqual(broken['sent'][0]['error'], 'the link: no symbols')

    def run_install(self, install, link="'link'"):
        script = ((SRC / 'floor_store_live.js').read_text(encoding='utf-8') + '\n' + r'''
const sent = []; const send = message => sent.push(message);
let rpc = {exports: {kept: () => 1}};
const namView = {floorStoreBusy: () => true, setFloorStorePause: (on, seconds) => [on, seconds], editBuffer: () => 'buffer',
  storeUsers: (number, variant, peek) => ({number, variant, peek: peek(0, 'block1', 'Index')})};
const targetBinding = {peekValue: (editor, dsp, place, key) => [editor, dsp, place, key]};
let options = null;
function installFloorStoreLiveMac(given) {
  if (!given.link) throw new Error('Floor store live: no link');
  options = {link: given.link, busy: given.busy(), pause: given.pause(true, 30), gate: given.gate};
  return {status: () => ({ready: true}), request: () => ({rc: 0}), pause: () => true};
}
const floorLinkGate = {owner: ''};
const floorLinkMac = ''' + link + ''';
const floorLinkFault = floorLinkMac ? '' : 'the link: no symbols';
''' + install + r'''
console.log(JSON.stringify({sent, options, exports: Object.keys(rpc.exports), status: rpc.exports.floorStoreStatus(),
  users: rpc.exports.floorStoreUsers(7, 'full')}));
''')
        result = subprocess.run([NODE, '-'], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_whole_script_with_both_senders_is_javascript(self):
        spec = importlib.util.spec_from_file_location('mac_launcher_84', SRC / 'start-hx-edit-nam-macos.py')
        launcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launcher)
        settings = mock.Mock()
        settings.changing.return_value = True
        link = floor_store_macos.link_script(SRC, mac(READY)[0], settings)
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        script = launcher.compose_script(scripts, {}, 0, {}, {}, focus_options={}, floor_link=link)
        self.assertLess(script.index('targetBinding = installTargetBindingMac('), script.index(link['install']))
        self.assertLess(script.index(link['install']), script.index('releaseStartupHold();\n}'))
        result = subprocess.run([NODE, '--check', '-'], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_head_says_why_the_link_is_missing(self):
        head = floor_settings_macos.LINK_HEAD
        self.assertIn('createFloorLinkMac({editors: () => namView.floorStoreEditors()})', head)
        self.assertIn("floorLinkFault = ''", head)
        self.assertIn('floorLinkFault || String(error.message)', floor_settings_macos.SETTINGS_BODY)
        self.assertIn('floorLinkFault || String(error.message)', floor_store_macos.STORE_INSTALL)


class TheLiveStore(unittest.TestCase):
    def test_attach_makes_windows_live_store_on_the_scripts_exports(self):
        lock = threading.Lock()
        store, traces = mac(READY, job=lock)
        calls = []
        live = store.attach(lambda name, *args: calls.append((name, args)) or {'ready': True}, threading.Event())
        import floor_store_live
        self.assertIsInstance(live, floor_store_live.LiveStore)
        self.assertIs(store.live, live)
        self.assertIs(live.job_lock, lock)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        self.assertIs(live.installed, True)
        store.note({'type': 'other'})
        self.assertTrue(live.status()[0])
        self.assertEqual(calls[-1], ('floor_store_status', ()))

    def test_without_a_floor_there_is_nothing_to_attach(self):
        store, _ = mac(None)
        self.assertIsNone(store.attach(lambda *a: None, threading.Event()))
        store.note({'type': 'floorStoreLive', 'event': 'ready'})            # (nothing to tell)


class TheTone3000Card(unittest.TestCase):
    """TONE3000's Put on Floor (slice 8-5): TonePreview gets the Floor's answer, the live sender and the store's last
    LIST, as the .pyw hands them (preview.live_store, preview.store_listing, floor_store.set_store_list)."""

    def test_the_preview_gets_the_live_store_and_its_listing(self):
        store, _ = mac(READY)
        live = store.live = mock.Mock()
        live.listing.return_value = (['listed'], 'live')
        store.session = 'session'
        preview = type('Preview', (), {'live_store': None, 'store_listing': staticmethod(lambda: None)})()
        import floor_store
        with mock.patch.object(floor_store, 'set_store_list') as kept:
            store.attach_preview(preview)
        self.assertIs(preview.live_store, live)
        self.assertEqual(preview.store_listing(), ['listed'])
        live.listing.assert_called_with('session')
        self.assertEqual(kept.call_args.args[0](), ['listed'])

    def test_without_the_live_sender_the_preview_is_left_as_it_was(self):
        store, _ = mac(READY)
        preview = type('Preview', (), {'live_store': None})()
        store.attach_preview(preview)
        self.assertIsNone(preview.live_store)

    def test_the_launcher_hands_the_floor_and_the_store_to_tone3000(self):
        self.assertTrue("floor=firmware if floor is not None else None" in LAUNCHER)
        self.assertTrue('store_now.attach_preview(preview)' in LAUNCHER)
        run = LAUNCHER[LAUNCHER.index('def run_editor('):]
        self.assertLess(run.index('preview = TonePreview('), run.index('store_now.attach_preview(preview)'))


class Store:
    """What MacLayouts asks of FloorStoreMac."""

    def __init__(self):
        self.calls = []

    def library_store(self):
        return ('ready', '', True, (None, None, None, None))

    def shown(self):
        return True

    def migrate_amps(self, library):
        pass

    def amps_view(self, library):
        return None

    def library_action(self, value, library, notice, redraw):
        self.calls.append((value, library, notice, redraw))
        return value.get('do') in floor_store_macos.STORE_ACTIONS


class TheWorkbench(unittest.TestCase):
    def setUp(self):
        self.workbench = FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: None, self.workbench, FakeView(), trace=lambda line: None,
                                                  load_settings=dict, save_setting=lambda *a: None, sleep=lambda _: None,
                                                  run_apart=lambda run: run())
        self.library = FakeLibrary()

    def changed(self):
        # (the page's view reads the library's catalog problem; nothing else of the library is called)
        return [call for call in self.library.calls if call[0] != 'catalog_problem']

    def test_the_library_page_shows_the_store(self):
        self.layouts.store = Store()
        with mock.patch('workbench.library_view', lambda *a, **k: {'args': a[1:], 'kw': k}), \
                mock.patch('workbench.library_problem', lambda library: None):
            self.assertEqual(self.layouts.library_view(self.library),
                             {'args': (None, ('ready', '', True, (None, None, None, None))),
                              'kw': {'shown': True, 'migration': None, 'amps': None}})
            self.layouts.store = None
            self.assertEqual(self.layouts.library_view(self.library), {'args': (None, None), 'kw': {'shown': False, 'migration': None, 'amps': None}})

    def test_send_remove_and_the_floor_views_go_to_the_store(self):
        store = self.layouts.store = Store()
        self.layouts.attach_library(self.library)
        self.layouts.menu('workbench')
        for value in ({'do': 'storeSend', 'id': ID}, {'do': 'storeRemove', 'id': ID, 'value': 'light16'},
                      {'do': 'storeList'}, {'do': 'storeRemoveNumber', 'value': {'idx': 3, 'cid': '0' * 32}}):
            self.layouts.workbench_action('library', value)
        self.assertEqual([call[0] for call in store.calls], [
            {'do': 'storeSend', 'id': ID}, {'do': 'storeRemove', 'id': ID, 'value': 'light16'}, {'do': 'storeList'},
            {'do': 'storeRemoveNumber', 'value': {'idx': 3, 'cid': '0' * 32}}])
        self.assertTrue(all(call[1] is self.library for call in store.calls))
        self.assertEqual(self.changed(), [])                          # (nothing of the library itself changed)
        store.calls[0][2]('Sent.')
        self.assertIn(('notice', 'Sent.'), [call[:2] for call in self.workbench.calls])
        before = len([c for c in self.workbench.calls if c[0] == 'show_library'])
        store.calls[0][3]()
        self.assertEqual(len([c for c in self.workbench.calls if c[0] == 'show_library']), before + 1)

    def test_out_of_sight_or_without_a_store_nothing_goes(self):
        store = self.layouts.store = Store()
        self.layouts.attach_library(self.library)
        self.layouts.workbench_action('library', {'do': 'storeSend', 'id': ID})        # (the Workbench not shown)
        self.assertEqual(store.calls, [])
        self.layouts.store = None
        self.layouts.menu('workbench')
        self.layouts.workbench_action('library', {'do': 'storeSend', 'id': ID})
        self.assertEqual(self.changed(), [])


class StoreActions(unittest.TestCase):
    """FloorStoreMac.library_action: the .pyw's routing of the four store actions."""

    def setUp(self):
        self.store, _ = mac(READY)
        self.store.live = object()
        self.library = FakeLibrary()
        self.said, self.drawn = [], []

    def act(self, value):
        return self.store.library_action(value, self.library, self.said.append, lambda: self.drawn.append(1))

    def test_send_and_remove_go_through_floor_store_live_click(self):
        with mock.patch('floor_store_live.click') as click:
            self.assertTrue(self.act({'do': 'storeSend', 'id': ID}))
            self.assertTrue(self.act({'do': 'storeRemove', 'id': ID, 'value': 'light16'}))
            self.assertTrue(self.act({'do': 'storeSend', 'id': ID, 'value': 'odd'}))      # (refused by checked_library)
            self.assertTrue(self.act({'do': 'storeSend', 'id': 'd' * 64}))                 # (not in the library)
        self.assertEqual(click.call_args_list, [
            mock.call(self.store.live, self.library, ID, 'send', READY, self.said.append),
            mock.call(self.store.live, self.library, f'{ID}:light16', 'remove', READY, self.said.append)])

    def test_the_floor_views_read_and_remove_by_number(self):
        live = self.store.live = mock.Mock()
        self.assertTrue(self.act({'do': 'storeList'}))
        live.read_list.assert_called_once()
        self.assertEqual(live.read_list.call_args.args, (self.library, READY))
        live.read_list.call_args.kwargs['done']()
        self.assertEqual(self.drawn, [1])
        with mock.patch('floor_store_live.remove_number') as remove:
            self.assertTrue(self.act({'do': 'storeRemoveNumber', 'value': {'idx': 3, 'cid': 'ab' * 16}}))
            self.assertTrue(self.act({'do': 'storeRemoveNumber', 'value': {'idx': 300, 'cid': 'ab' * 16}}))
        self.assertEqual(remove.call_count, 1)
        self.assertEqual(remove.call_args.args[:5], (live, self.library, 3, bytes.fromhex('ab' * 16), READY))
        self.store.live = None
        self.assertTrue(self.act({'do': 'storeList'}))                          # (nothing to read through)

    def test_other_actions_are_the_librarys(self):
        self.assertFalse(self.act({'do': 'remove', 'id': ID}))
        self.assertFalse(self.act({'do': 'view'}))
        self.assertEqual(floor_store_macos.STORE_ACTIONS, ('storeSend', 'storeRemove', 'storeList', 'storeRemoveNumber'))


class TheLauncher(unittest.TestCase):
    def test_one_usb_link_at_a_time(self):
        main = LAUNCHER[LAUNCHER.index('def main():'):]
        # (at the start: the store's session first on the Floor reading's thread, then the reading and the look, as the
        # .pyw's run_floor_jobs; at the close: the store, then the look and the reading, not after a cut-off session)
        start = main.index('reading = start_read(launch_core.trace, before=store_now.launch_session')
        self.assertLess(main.index('floor = detect('), start)
        self.assertLess(main.index('store_now = FloorStoreMac('), start)
        close = main.index('store_now.close(')
        self.assertLess(main.index('run_editor('), close)
        self.assertLess(close, main.index('read_after_close('))
        self.assertIn('worker_alive', main[close:main.index('read_after_close(')])

    def test_the_session_goes_first_on_the_readings_thread(self):
        import floor_tools_macos
        events = []
        with mock.patch.object(floor_tools_macos, 'read', lambda trace, cap: events.append('read')), \
                mock.patch.object(floor_tools_macos, 'apply', lambda trace: events.append('apply')):
            floor_tools_macos.start_read(events.append, before=lambda: events.append('store')).join(5)
            self.assertEqual(events, ['store', 'read', 'apply'])
            events.clear()
            floor_tools_macos.start_read(events.append, before=lambda: 1 / 0).join(5)
            self.assertEqual([e if isinstance(e, str) else e['event'] for e in events], ['failed', 'read', 'apply'])
            events.clear()
            floor_tools_macos.start_read(events.append).join(5)
            self.assertEqual(events, ['read', 'apply'])

    def test_the_script_and_the_pages_get_the_store(self):
        self.assertTrue('floor_store_macos.link_script(ROOT, store_now, floor_settings_now)' in LAUNCHER, 'floor_store_macos.link_script(ROOT, store_now, floor_settings_now)')
        self.assertTrue('store_now.attach(' in LAUNCHER, 'store_now.attach(')
        self.assertTrue('store_now.note(payload)' in LAUNCHER, 'store_now.note(payload)')
        self.assertTrue('layouts.store = store_now' in LAUNCHER, 'layouts.store = store_now')
        self.assertTrue('store_now.view_options()' in LAUNCHER, 'store_now.view_options()')
        self.assertFalse('floor_settings_now.script_link(' in LAUNCHER, 'floor_settings_now.script_link(')

    def test_the_store_and_settings_share_one_floor_job(self):
        self.assertTrue('job=floor_settings_now.job' in LAUNCHER, 'job=floor_settings_now.job')


if __name__ == '__main__':
    unittest.main()
