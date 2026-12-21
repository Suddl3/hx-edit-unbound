"""Mac phase 4, slice 4-8a: Floor look's reads on the Mac (docs/MAC-PLAN.md). Where the Floor tools are found from the
app, the libusb they load (HX Edit's own, through a libusb_package of the Mac's own), numpy in the app's Python, the
start-up and closing reads, and Art packs' state in the Workbench. Slice 4-8b2: Send to Floor / Apply now / Check the
Floor again handed to the send window, HX Edit closed from inside, the Mac's relaunch and caffeinate, the look applied
at start and close. No device, no HX Edit, no Floor tool run."""
import importlib
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import floor_send  # noqa: E402
import floor_tools_macos  # noqa: E402
import workbench_macos  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402


def checkout(folder):
    """A stand-in hx-unbound-floor checkout: floor_look.py where tools_root looks, at the contract this editor needs."""
    auto = Path(folder) / 'helix-floor' / 'floor' / 'auto'
    auto.mkdir(parents=True)
    (auto / 'floor_look.py').write_text('', encoding='utf-8')
    (auto.parent / 'store_input.py').write_text(f'CONTRACT = {floor_send.TOOLS_CONTRACT}\n', encoding='utf-8')
    return Path(folder)


class TheToolsAndTheirLibusb(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.resources = self.tmp / 'Resources'
        (self.resources / floor_tools_macos.SHIM).mkdir(parents=True)
        self.tools = checkout(self.tmp / 'hx-unbound-floor')
        (self.resources / floor_tools_macos.RECORDED).write_text(str(self.tools) + '\n', encoding='utf-8')
        self.libusb = self.tmp / 'libusb-1.0.0.dylib'
        self.libusb.write_bytes(b'')
        self.environ, self.path = {'PYTHONPATH': '/elsewhere'}, ['/first']

    def prepare(self, settings=None):
        return floor_tools_macos.prepare(self.libusb, settings or {}, environ=self.environ, path=self.path,
                                         resources=self.resources)

    def test_the_build_records_the_checkout_beside_the_repository(self):
        self.assertEqual(self.prepare(), str(self.tools))
        self.assertEqual(self.environ['HX_UNBOUND_FLOOR'], str(self.tools))
        with mock.patch.dict('os.environ', self.environ, clear=True):
            self.assertEqual(floor_send.tools_root({}), self.tools.resolve())

    def test_a_chosen_checkout_wins(self):
        mine = checkout(self.tmp / 'mine')
        self.environ['HX_UNBOUND_FLOOR'] = str(mine)
        self.prepare()
        self.assertEqual(self.environ['HX_UNBOUND_FLOOR'], str(mine))
        del self.environ['HX_UNBOUND_FLOOR']
        self.prepare({'floorTools': str(mine)})
        self.assertNotIn('HX_UNBOUND_FLOOR', self.environ)        # (tools_root takes the settings' own)

    def test_no_checkout_leaves_it_unset(self):
        (self.resources / floor_tools_macos.RECORDED).write_text(str(self.tmp / 'gone') + '\n', encoding='utf-8')
        self.assertIsNone(self.prepare())
        self.assertNotIn('HX_UNBOUND_FLOOR', self.environ)

    def test_the_tools_and_this_process_load_hx_edits_libusb(self):
        self.prepare()
        self.prepare()                                             # (once on the path, however often)
        shim = str(self.resources / floor_tools_macos.SHIM)
        self.assertEqual(self.environ['PYTHONPATH'], os.pathsep.join([shim, '/elsewhere']))
        self.assertEqual(self.path, [shim, '/first'])
        self.assertEqual(self.environ[floor_tools_macos.LIBUSB], str(self.libusb))

    def test_the_stand_in_names_hx_edits_libusb_or_nothing(self):
        spec = importlib.util.spec_from_file_location('libusb_package_mac', SRC / floor_tools_macos.SHIM / 'libusb_package.py')
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        with mock.patch.dict('os.environ', {floor_tools_macos.LIBUSB: str(self.libusb)}):
            self.assertEqual(package.find_library('usb-1.0'), str(self.libusb))
        with mock.patch.dict('os.environ', {floor_tools_macos.LIBUSB: str(self.tmp / 'none.dylib')}):
            self.assertIsNone(package.find_library('usb-1.0'))

    @unittest.skipIf(os.name == 'nt', 'macOS home folder')
    def test_then_the_floor_can_be_read(self):
        settings = {'floorTools': None}
        self.prepare(settings)
        modules = {'usb': types.ModuleType('usb')}                 # (pyusb is the app's; the stand-in is ours)
        with mock.patch.dict('os.environ', self.environ, clear=True), mock.patch.dict(sys.modules, modules), \
                mock.patch.object(sys, 'path', [*self.path, *sys.path]):
            sys.modules.pop('libusb_package', None)
            (self.resources / floor_tools_macos.SHIM / 'libusb_package.py').write_text(
                (SRC / floor_tools_macos.SHIM / 'libusb_package.py').read_text(encoding='utf-8'), encoding='utf-8')
            self.assertTrue(floor_send.can_read(settings))
        sys.modules.pop('libusb_package', None)


class TheReads(unittest.TestCase):
    def setUp(self):
        self.traced, self.asked = [], []

    def fake(self, seen=None, error=None):
        def read_floor(folder=None, settings=None, timeout=6):
            self.asked.append(timeout)
            if error:
                raise error
            return seen
        return types.SimpleNamespace(read_floor=read_floor, HANDED_OVER=False)

    def test_a_reading_is_traced_as_the_pyw_traces_it(self):
        with mock.patch.dict(sys.modules, {'floor_send': self.fake({'ok': True, 'why': None})}):
            floor_tools_macos.read(self.traced.append, floor_tools_macos.START_CAP)
        self.assertEqual(self.asked, [6])
        self.assertEqual(self.traced, [{'type': 'floorLook', 'event': 'read', 'ok': True, 'why': None}])

    def test_no_reading_and_a_failure_never_stop_the_launch(self):
        with mock.patch.dict(sys.modules, {'floor_send': self.fake(None)}):
            floor_tools_macos.read(self.traced.append, 6)
        with mock.patch.dict(sys.modules, {'floor_send': self.fake(error=OSError('no Floor'))}):
            floor_tools_macos.read(self.traced.append, 6)
        self.assertEqual(self.traced, [{'type': 'floorLook', 'event': 'read', 'ok': None, 'why': None},
                                       {'type': 'floorLook', 'event': 'failed', 'error': 'no Floor'}])

    def test_the_closing_read_waits_for_hx_edit_to_let_go(self):
        slept = []
        with mock.patch.dict(sys.modules, {'floor_send': self.fake({'ok': True})}):
            floor_tools_macos.read_after_close(self.traced.append, sleep=slept.append)
        self.assertEqual((slept, self.asked), ([1.5], [20]))

    def test_the_start_read_runs_beside_the_copy_and_is_waited_for(self):
        with mock.patch.dict(sys.modules, {'floor_send': self.fake({'ok': True})}):
            work = floor_tools_macos.start_read(self.traced.append)
            work.join(5)
        self.assertFalse(work.is_alive())
        self.assertEqual(self.asked, [6])

    def test_the_launcher_reads_at_start_and_close_on_a_floor_launch(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        main = text[text.index('def main():'):]
        # prepared with HX Edit's libusb; read after the firmware question, waited for before the profile scan (both
        # use the USB link) and before HX Edit takes it; read again once HX Edit is closed
        order = ['prepare_floor_tools(', 'detect(', 'start_read(', 'working_editor(', 'reading.join(', 'scan_profiles(',
                 'run_editor(', 'read_after_close(']
        places = [main.index(word) for word in order]
        self.assertEqual(places, sorted(places))
        self.assertIn('if not args.hx_nam', main[:places[2]])


class FakeActions:
    """floor_send.FloorActions as MacLayouts uses it: what was asked, and the say / post it was made with."""
    def __init__(self, library, say, post):
        self.library, self.say, self.post, self.asked = library, say, post, []

    def state(self, fresh=True):
        self.asked.append(('state', fresh))
        return {'rows': [{'id': 'capture-set'}], 'ready': False}

    def art_event(self, art):
        self.asked.append(('art_event', art))

    def __getattr__(self, name):
        return lambda *args: self.asked.append((name, *args)) or True


class ArtPacks(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.made = []
        self.layouts.floor_actions = lambda library, say, post: self.made.append(FakeActions(library, say, post)) or self.made[-1]
        self.layouts.library = types.SimpleNamespace(folder='/library')
        self.layouts.menu('workbench')

    def shown(self, view=None):
        return [call[1] for call in (view or self.workbench).calls if call[0] == 'show_floor']

    def notices(self, view=None):
        return [call[1] for call in (view or self.workbench).calls if call[0] == 'notice']

    def test_floor_is_no_longer_quiet(self):
        self.assertNotIn('floor', workbench_macos.QUIET)

    def test_its_state_is_shown_when_the_page_asks(self):
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        state = {'rows': [{'id': 'capture-set'}], 'ready': False, 'said': {'text': '', 'busy': False}}
        self.assertEqual(self.shown(), [state])
        self.assertEqual(self.shown(self.focus), [state])          # (both panes draw Art packs, as the .pyw's)
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.assertEqual(len(self.made), 1)                         # (one FloorActions for the library)

    def test_show_gear_as_goes_to_floor_actions_then_its_state(self):
        # (slice 4-11, test_mac_show_gear_as: kept as on Windows, shown from the next start)
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-named'})
        self.assertEqual(self.notices(), [])
        self.assertEqual([a for actions in self.made for a in actions.asked if a[0] != 'state'], [('use', 'real-named')])
        self.assertEqual(len(self.shown()), 1)

    def test_downloads_and_the_restart_note_go_to_floor_actions_then_its_state(self):
        self.layouts.workbench_action('floor', {'do': 'artGet', 'variant': 'captures'})
        self.layouts.workbench_action('floor', {'do': 'artStop'})
        self.layouts.workbench_action('floor', {'do': 'restarted'})
        asked = self.made[0].asked
        self.assertEqual([a for a in asked if a[0] != 'state'], [('art_get', 'captures'), ('art_stop',), ('restarted',)])
        self.assertEqual(len(self.shown()), 3)                      # (each followed by the state again)
        self.assertEqual(self.notices(), [])

    def test_a_downloads_progress_and_words_reach_the_page(self):
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        actions = self.made[0]
        actions.say('Downloading Gear art for captures (36 MB) …', True)
        actions.post({'done': 1, 'total': 2, 'running': True})
        self.assertIn(('art_event', {'done': 1, 'total': 2, 'running': True}), actions.asked)
        self.assertIn(('state', False), actions.asked)              # (while running: only the download moves)
        self.assertEqual(self.shown()[-1]['said'], {'text': 'Downloading Gear art for captures (36 MB) …', 'busy': True})

    def test_nothing_without_a_library_or_out_of_sight(self):
        self.layouts.workbench_action('floor', {'do': 'nonsense'})
        self.layouts.menu('classic')
        self.layouts.workbench_action('floor', {'do': 'artGet', 'variant': 'named'})
        self.layouts.menu('workbench')
        self.layouts.library = None
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.assertEqual((self.shown(), self.made), ([], []))

    def test_focus_modes_change_look_asks_too(self):
        self.layouts.focus_action('floor', {'do': 'refresh'})       # (Focus Mode is not on)
        self.assertEqual(self.made, [])
        self.layouts.menu('focus')
        self.layouts.focus_action('floor', {'do': 'artGet', 'variant': 'named'})
        self.assertEqual([a for a in self.made[0].asked if a[0] != 'state'], [('art_get', 'named')])

    def test_a_failure_is_traced_not_raised(self):
        self.layouts.floor_actions = lambda library, say, post: types.SimpleNamespace(state=lambda fresh=True: 1 / 0)
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.assertEqual(self.traced[-1]['event'], 'packs-state-failed')


class FloorLooksChoices(unittest.TestCase):
    """Floor look's This block / This preset / Defaults (settings only: what the Floor shows waits for Apply now, 4-8b2)
    and its Save for the Floor (a file in the library folder)."""
    def setUp(self):
        self.traced, self.settings = [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: None, self.workbench, self.focus,
                                                  trace=self.traced.append, load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.made = []
        self.layouts.floor_actions = lambda library, say, post: self.made.append(FakeActions(library, say, post)) or self.made[-1]
        self.layouts.library = types.SimpleNamespace(folder='/library')
        self.layouts.menu('workbench')

    def test_look_and_look_save_left_not_on_mac(self):
        self.assertFalse({'look', 'lookSave'} & workbench_macos.NOT_ON_MAC)

    def test_a_change_is_saved_shown_and_art_packs_told(self):
        self.workbench.changed_look = lambda value, settings: {'floorLook': {'assign': value}}
        self.layouts.workbench_action('look', {'scope': 'default', 'scene': 'stage'})
        self.assertEqual(self.settings['floorLook'], {'assign': {'scope': 'default', 'scene': 'stage'}})
        self.assertIn(('show_look', self.settings), self.workbench.calls)
        self.assertEqual(len([c for c in self.workbench.calls if c[0] == 'show_floor']), 1)

    def test_a_refused_change_saves_nothing(self):
        self.workbench.changed_look = lambda value, settings: {}
        before = dict(self.settings)
        self.layouts.workbench_action('look', {'scope': 'nonsense'})
        self.assertEqual((self.settings, self.made), (before, []))

    def test_focus_modes_change_look_saves_its_own(self):
        self.focus.changed_look = lambda value, settings: {'presetLooks': {'1': value}}
        self.layouts.focus_action('look', {'scope': 'preset'})       # (not on yet)
        self.assertNotIn('presetLooks', self.settings)
        self.layouts.menu('focus')
        self.layouts.focus_action('look', {'scope': 'preset'})
        self.assertEqual(self.settings['presetLooks'], {'1': {'scope': 'preset'}})
        self.assertIn(('show_look', self.settings), self.focus.calls)

    def test_save_for_the_floor_writes_the_file_and_says_so(self):
        written = []
        def write_for(library, memory, look=None):
            written.append((library.folder, look))
            return Path('/library/floor-look.json'), {'nam': {'slots': {'1': {}, '2': {}}}}
        self.settings['floorLook'] = {'mode': 0}
        with mock.patch('floor_store.write_for', write_for), mock.patch('floor_memory.FloorMemory', lambda folder: folder):
            self.layouts.workbench_action('lookSave', None)
        self.assertEqual(written, [('/library', {'mode': 0})])
        self.assertEqual([c[1] for c in self.workbench.calls if c[0] == 'notice'],
                         ['Saved for the Floor: the default backgrounds and 2 capture pictures. '
                          'It goes onto the Floor with its next picture update.'])

    def test_a_failed_save_is_said(self):
        with mock.patch('floor_store.write_for', side_effect=OSError('gone')), \
                mock.patch('floor_memory.FloorMemory', lambda folder: folder):
            self.layouts.workbench_action('lookSave', None)
        self.assertEqual([c[1] for c in self.workbench.calls if c[0] == 'notice'],
                         ['The file for the Floor was not saved. gone'])
        self.assertEqual(self.traced[-1]['event'], 'look-save-failed')


class TheApp(unittest.TestCase):
    def test_the_build_bundles_numpy_the_stand_in_and_the_record(self):
        text = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        self.assertRegex(text, r"'numpy==\d+\.\d+\.\d+'")
        self.assertIn(f"'{floor_tools_macos.SHIM}'", text)
        self.assertIn(f"'{floor_tools_macos.RECORDED}'", text)
        self.assertIn("ROOT.parents[1] / 'hx-unbound-floor'", text)
        self.assertIn("/ 'floor-tools.txt').write_text", text)

    def test_the_build_bundles_pillow_as_windows_setup_pins_it(self):
        # (Floor run s62: floor_look.py send stopped at once with "No module named 'PIL'": its pictures are made with
        # Pillow, which setup.ps1 installs into the launcher's Python on Windows)
        import re
        windows = re.search(r"'pillow==(\d+\.\d+\.\d+)'", (ROOT / 'setup.ps1').read_text(encoding='utf-8')).group(1)
        text = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        self.assertIn(f"'pillow=={windows}'", text)

    def test_setup_gets_the_floor_tools_beside_the_repository(self):
        text = (ROOT / 'setup.sh').read_text(encoding='utf-8')
        self.assertIn('https://github.com/Suddl3/hx-unbound-floor.git', text)
        self.assertIn('git clone --quiet --depth 1', text)
        self.assertIn('pull --quiet --ff-only', text)
        self.assertLess(text.index('hx-unbound-floor.git'), text.index('build-macos.py" "$SOURCE"'))

class FakeTimer:
    """threading.Timer as MacLayouts uses it: kept, run by the test."""
    made = []

    def __init__(self, interval, function):
        self.interval, self.function, self.started = interval, function, False
        FakeTimer.made.append(self)

    def start(self):
        self.started = True


class HandOver(unittest.TestCase):
    """Slice 4-8b2: Send to Floor, Apply now and Check the Floor again go to FloorActions.hand_over (the send window);
    HX Edit is asked to quit a moment later (the .pyw's close_after), from inside (the script's editorQuit)."""
    def setUp(self):
        FakeTimer.made = []
        self.posted, self.traced = [], []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None, timer=FakeTimer,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.made, self.started = [], True
        test = self

        class Actions(FakeActions):
            def hand_over(self, kind):
                self.asked.append(('hand_over', kind))
                return test.started
        self.layouts.floor_actions = lambda library, say, post: self.made.append(Actions(library, say, post)) or self.made[-1]
        self.layouts.library = types.SimpleNamespace(folder='/library')
        self.layouts.menu('workbench')

    def quits(self):
        return [timer for timer in FakeTimer.made if timer.interval == workbench_macos.QUIT_AFTER]

    def test_each_goes_to_the_send_window_and_hx_edit_quits_a_moment_later(self):
        for kind in ('send', 'apply', 'check'):
            self.layouts.workbench_action('floor', {'do': kind})
        asked = [a for a in self.made[0].asked if a[0] == 'hand_over']
        self.assertEqual(asked, [('hand_over', 'send'), ('hand_over', 'apply'), ('hand_over', 'check')])
        self.assertEqual(workbench_macos.QUIT_AFTER, 1.5)                    # (floor_send.FloorActions' close_after)
        quits = self.quits()
        self.assertEqual(len(quits), 3)
        self.assertTrue(all(timer.started for timer in quits))
        def quit_posts():
            return [p for p in self.posted if p[0] == 'editorQuit']
        self.assertEqual(quit_posts(), [])                                   # (not before the moment has passed)
        quits[0].function()
        self.assertEqual(quit_posts(), [('editorQuit', {})])
        self.assertIn({'type': 'floorLook', 'event': 'handed-over', 'do': 'send'}, self.traced)
        self.assertEqual([c for c in self.workbench.calls if c[0] == 'notice'], [])

    def test_then_art_packs_shows_what_it_said(self):
        self.layouts.workbench_action('floor', {'do': 'send'})
        self.assertEqual(len([c for c in self.workbench.calls if c[0] == 'show_floor']), 1)

    def test_hx_edit_stays_when_the_window_did_not_start(self):
        self.started = False
        self.layouts.workbench_action('floor', {'do': 'apply'})
        self.assertEqual(self.quits(), [])
        self.assertNotIn('handed-over', [line.get('event') for line in self.traced])

    def test_why_the_window_did_not_start_is_shown_where_it_was_asked(self):
        # (floor_send says why through say, and no page draws the state's said; setup.ps1 is Windows' script)
        def refuse(kind):
            self.made[0].say('Floor: Missing: the Floor tools (run setup.ps1 again).')
            return False
        self.layouts.floor_actions = lambda library, say, post: self.made.append(FakeActions(library, say, post)) or self.made[-1]
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.made[0].hand_over = refuse
        words = 'Floor: Missing: the Floor tools (run ./setup.sh again).'
        self.layouts.workbench_action('floor', {'do': 'send'})
        self.assertEqual([c for c in self.workbench.calls if c[0] == 'notice'], [('notice', words)])
        self.assertEqual([c for c in self.focus.calls if c[0] == 'notice'], [])
        self.assertIn({'type': 'floorLook', 'event': 'hand-over-refused', 'do': 'send', 'why': words}, self.traced)
        self.assertEqual(self.quits(), [])
        self.layouts.menu('focus')
        self.layouts.focus_action('floor', {'do': 'check'})
        self.assertEqual([c for c in self.focus.calls if c[0] == 'notice'], [('notice', words)])

    def test_an_older_line_is_not_given_as_the_reason(self):
        self.started = False
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.made[0].say('Downloaded.')
        self.layouts.workbench_action('floor', {'do': 'apply'})
        self.assertEqual([c for c in self.workbench.calls if c[0] == 'notice'], [])

    def test_focus_modes_art_packs_hands_over_too(self):
        self.layouts.menu('focus')
        self.layouts.focus_action('floor', {'do': 'check'})
        self.assertIn(('hand_over', 'check'), self.made[0].asked)
        self.assertEqual(len(self.quits()), 1)

    def test_out_of_sight_nothing_is_handed_over(self):
        self.layouts.menu('classic')
        self.layouts.workbench_action('floor', {'do': 'send'})
        self.assertEqual((self.made, self.quits()), ([], []))

    def test_a_failure_is_traced_and_hx_edit_stays(self):
        self.layouts.floor_actions = lambda library, say, post: types.SimpleNamespace(
            hand_over=lambda kind: 1 / 0, state=lambda fresh=True: {}, art_event=lambda art: None)
        self.layouts.workbench_action('floor', {'do': 'send'})
        self.assertIn('packs-action-failed', [line.get('event') for line in self.traced])
        self.assertEqual(self.quits(), [])

    def test_how_hx_edit_was_asked_to_quit_is_traced(self):
        self.assertTrue(self.layouts.receive({'type': 'editorQuit', 'how': 'menu'}))
        self.assertEqual(self.traced[-1], {'type': 'workbench', 'event': 'editor-quit', 'how': 'menu'})

    def test_floor_actions_are_made_with_the_macs_relaunch_and_no_windows_close(self):
        made = {}
        with mock.patch.object(floor_send, 'FloorActions', lambda library, **options: made.update(options) or 'actions'):
            layouts = workbench_macos.MacLayouts(lambda *_: None, FakeView(), FakeView(), trace=lambda _: None,
                                                 load_settings=dict, save_setting=lambda *_: None,
                                                 relaunch=['/usr/bin/open', '-n', '/A.app', '--args', '--lt-nam'])
            self.assertEqual(layouts.floor_actions('library', 'say', 'post'), 'actions')
        self.assertEqual(made, {'say': 'say', 'post': 'post', 'close_after': None,
                                'relaunch': ['/usr/bin/open', '-n', '/A.app', '--args', '--lt-nam']})

    def test_without_a_relaunch_the_window_opens_nothing(self):
        # (floor_send's own relaunch_command would start the launcher script outside the app)
        made = {}
        with mock.patch.object(floor_send, 'FloorActions', lambda library, **options: made.update(options)):
            workbench_macos.MacLayouts(lambda *_: None, FakeView(), FakeView(), trace=lambda _: None,
                                       load_settings=dict, save_setting=lambda *_: None).floor_actions('l', 's', 'p')
        self.assertEqual(made['relaunch'], [])

    def test_mac_layouts_gives_the_apps_own_relaunch(self):
        text = (SRC / 'workbench_macos.py').read_text(encoding='utf-8')
        body = text[text.index('def mac_layouts('):]
        self.assertIn('relaunch=floor_tools_macos.relaunch_command()', body)


class TheMacsRelaunch(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'macOS paths')
    def test_the_app_opens_again_without_the_firmware_question(self):
        resources = Path('/Apps/HX Edit NAM.app/Contents/Resources')
        self.assertEqual(floor_tools_macos.relaunch_command(resources),
                         ['/usr/bin/open', '-n', '/Apps/HX Edit NAM.app', '--args', '--lt-nam'])

    def test_outside_an_app_nothing_is_opened(self):
        self.assertEqual(floor_tools_macos.relaunch_command(SRC), [])


class KeepingTheMacAwake(unittest.TestCase):
    def fake_send(self, pid=4321, error=None):
        def start_window(kind, library, memory, relaunch, settings=None):
            self.started.append(kind)
            if error:
                raise error
            return types.SimpleNamespace(pid=pid)
        return types.SimpleNamespace(start_window=start_window)

    def setUp(self):
        self.started, self.ran = [], []

    def run_(self, command, **options):
        self.ran.append(command)
        return types.SimpleNamespace(pid=1)

    def test_the_send_window_gets_caffeinate_until_it_closes(self):
        send = self.fake_send()
        floor_tools_macos.keep_awake_during_sends(send, run=self.run_)
        process = send.start_window('send', 'library', 'memory', [])
        self.assertEqual(process.pid, 4321)
        self.assertEqual(self.ran, [['/usr/bin/caffeinate', '-i', '-w', '4321']])
        self.assertEqual(self.started, ['send'])

    def test_wrapped_once(self):
        send = self.fake_send()
        floor_tools_macos.keep_awake_during_sends(send, run=self.run_)
        floor_tools_macos.keep_awake_during_sends(send, run=self.run_)
        send.start_window('apply', 'library', 'memory', [])
        self.assertEqual(len(self.ran), 1)

    def test_a_window_that_did_not_start_gets_none_and_the_error_stays(self):
        send = self.fake_send(error=floor_send.SendError('Missing: x.'))
        floor_tools_macos.keep_awake_during_sends(send, run=self.run_)
        with self.assertRaises(floor_send.SendError):
            send.start_window('send', 'library', 'memory', [])
        self.assertEqual(self.ran, [])

    def test_no_caffeinate_never_stops_a_send(self):
        def refuse(command, **options):
            raise OSError('no caffeinate')
        send = self.fake_send()
        floor_tools_macos.keep_awake_during_sends(send, run=refuse)
        self.assertEqual(send.start_window('send', 'library', 'memory', []).pid, 4321)

    def test_hand_over_uses_the_wrapped_start(self):
        # (FloorActions.hand_over calls the module's start_window: the wrap reaches it without a shared change)
        text = (SRC / 'floor_send.py').read_text(encoding='utf-8')
        hand_over = text[text.index('    def hand_over(self, kind):'):text.index('    def restarted(self):')]
        # (upstream #67 keeps the window it starts: `window = start_window(kind, ...`, still the module's own)
        self.assertRegex(hand_over, r'\n            (?:window = )?start_window\(kind,')

    def test_the_launcher_wraps_it_on_a_floor_launch(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        main = text[text.index('def main():'):]
        self.assertLess(main.index('prepare_floor_tools('), main.index('keep_awake_during_sends('))
        self.assertLess(main.index('keep_awake_during_sends('), main.index('run_editor('))


class TheLookAtStartAndClose(unittest.TestCase):
    """The .pyw's apply_floor_look: at start the reading, then a waiting look (60 s); at close nothing when the send
    window has the link (HANDED_OVER), else 1.5 s, the look, then the reading (20 s)."""
    def setUp(self):
        self.traced, self.asked = [], []

    def modules(self, event=None, handed_over=False, error=None):
        def read_floor(folder=None, settings=None, timeout=6):
            self.asked.append(('read', timeout))
            return {'ok': True}

        def apply_look(library, memory, settings=None, timeout=90):
            self.asked.append(('apply', library.folder, memory.folder, timeout))
            if error:
                raise error
            return event
        library = types.SimpleNamespace(folder='/library')
        return {'floor_send': types.SimpleNamespace(read_floor=read_floor, apply_look=apply_look,
                                                    HANDED_OVER=handed_over),
                'nam_library': types.SimpleNamespace(Library=lambda: library),
                'floor_memory': types.SimpleNamespace(FloorMemory=lambda folder: types.SimpleNamespace(folder=folder))}

    def test_a_waiting_look_is_applied_and_traced_as_the_pyw(self):
        event = {'event': 'look', 'ram': 'live', 'message': 'The new look is on your Floor.'}
        with mock.patch.dict(sys.modules, self.modules(event)):
            self.assertEqual(floor_tools_macos.apply(self.traced.append), event)
        self.assertEqual(self.asked, [('apply', '/library', '/library', 60)])
        self.assertEqual(self.traced, [{'type': 'floorLook', 'event': 'look', 'ram': 'live',
                                        'message': 'The new look is on your Floor.'}])

    def test_nothing_to_apply_is_not_traced_and_a_failure_never_stops_a_launch(self):
        with mock.patch.dict(sys.modules, self.modules(None)):
            floor_tools_macos.apply(self.traced.append)
        with mock.patch.dict(sys.modules, self.modules(error=OSError('busy'))):
            self.assertIsNone(floor_tools_macos.apply(self.traced.append))
        self.assertEqual(self.traced, [{'type': 'floorLook', 'event': 'failed', 'error': 'busy'}])

    def test_at_start_the_reading_then_the_look(self):
        with mock.patch.dict(sys.modules, self.modules()):
            work = floor_tools_macos.start_read(self.traced.append)
            work.join(5)
        self.assertEqual([a[0] for a in self.asked], ['read', 'apply'])
        self.assertEqual(self.asked[0], ('read', 6))

    def test_at_close_the_look_then_the_reading(self):
        slept = []
        with mock.patch.dict(sys.modules, self.modules()):
            floor_tools_macos.read_after_close(self.traced.append, sleep=slept.append)
        self.assertEqual(slept, [1.5])
        self.assertEqual([a[0] for a in self.asked], ['apply', 'read'])
        self.assertEqual(self.asked[1], ('read', 20))

    def test_at_close_nothing_once_the_send_window_has_the_link(self):
        slept = []
        with mock.patch.dict(sys.modules, self.modules(handed_over=True)):
            floor_tools_macos.read_after_close(self.traced.append, sleep=slept.append)
        self.assertEqual((slept, self.asked), ([], []))
        self.assertEqual(self.traced, [{'type': 'floorLook', 'event': 'handed-over-skip'}])


NODE = __import__('shutil').which('node')


class HxEditsOwnQuit(unittest.TestCase):
    """editorQuit: the pane host's hx_editor_quit on HX Edit's main thread, its answer traced back. No Apple Events."""
    PANE = (SRC / 'pane_macos.js').read_text(encoding='utf-8')
    HOST = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')

    def test_the_host_sends_hx_edits_quit_item_or_terminate_from_the_run_loop(self):
        body = self.HOST[self.HOST.index('long hx_editor_quit(void) {'):]
        body = body[:body.index('\n}\n')]
        self.assertIn('@selector(terminate:)', body)
        self.assertIn('[NSApp sendAction:', body)
        self.assertIn('[NSApp terminate:nil]', body)
        self.assertIn('CFRunLoopPerformBlock(CFRunLoopGetMain(), kCFRunLoopDefaultMode', body)
        for word in ('NSAppleScript', 'AppleEvent', 'kill(', 'exit('):
            self.assertNotIn(word, body)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_script_runs_it_on_the_main_thread_and_says_how(self):
        code = self.PANE + r"""
const calls = [], handlers = {}, sent = [];
const library = {getExportByName: name => name};
globalThis.Process = {getModuleByName: () => library};
globalThis.Memory = {allocUtf8String: text => ({text})};
globalThis.NativeCallback = function (fn) { return {fn}; };
let onMain = 0;
globalThis.NativeFunction = function (name) {
  if (name === 'hx_nam_dispatch') return callback => { onMain += 1; callback.fn(); onMain -= 1; };
  if (name === 'hx_pane_window') return () => ({toNumber: () => 77});
  if (name === 'hx_editor_quit') return () => { calls.push(['quit', onMain]); return calls.length === 1 ? 1 : 2; };
  return () => {};
};
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = message => sent.push(message);
installPaneHostMac();
handlers.editorQuit({payload: {}});
handlers.editorQuit({payload: {}});
console.log(JSON.stringify({calls, sent}));"""
        result = __import__('subprocess').run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = __import__('json').loads(result.stdout)
        self.assertEqual(found['calls'], [['quit', 1], ['quit', 1]])
        self.assertEqual(found['sent'], [{'type': 'editorQuit', 'how': 'menu'}, {'type': 'editorQuit', 'how': 'terminate'}])


PROBE = r'''#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
@interface ProbeApp : NSApplication
@property (strong) NSMutableArray *seen;
@end
@implementation ProbeApp
- (void)terminate:(id)sender { [self.seen addObject:[sender isKindOfClass:NSMenuItem.class] ? [sender title] : @"nil"]; }
@end
int main(int argc, char **argv) {
    @autoreleasepool {
        ProbeApp *app = (ProbeApp *)[ProbeApp sharedApplication];
        app.seen = [NSMutableArray array];
        long (*quit)(void) = (long (*)(void))dlsym(dlopen(argv[1], RTLD_NOW), "hx_editor_quit");
        NSMutableArray *how = [NSMutableArray array];
        [how addObject:@(quit())];
        NSUInteger before = app.seen.count;
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.3]];
        NSMutableArray *seenFirst = [app.seen copy];
        NSMenu *bar = [[NSMenu alloc] init];
        NSMenuItem *appItem = [bar addItemWithTitle:@"" action:nil keyEquivalent:@""];
        NSMenu *menu = [[NSMenu alloc] init];
        [menu addItemWithTitle:@"About Probe" action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
        [menu addItemWithTitle:@"Quit Probe" action:@selector(terminate:) keyEquivalent:@"q"];
        appItem.submenu = menu;
        app.mainMenu = bar;
        [how addObject:@(quit())];
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.3]];
        NSDictionary *result = @{@"how": how, @"beforeRunLoop": @(before), @"first": seenFirst, @"seen": app.seen};
        printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:result options:0 error:nil]
                                                encoding:NSUTF8StringEncoding].UTF8String);
    }
    return 0;
}
'''


@unittest.skipUnless(sys.platform == 'darwin' and Path('/usr/bin/clang').exists(), 'macOS compiler')
class HxEditsOwnQuitRuns(unittest.TestCase):
    """The pane host's hx_editor_quit in a throwaway app whose terminate: only records: its Quit item when its app menu
    has one (sent as the menu sends it), else terminate:; either only once the run loop turns."""
    @classmethod
    def setUpClass(cls):
        import json
        import subprocess
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe, source = work / 'pane-host-macos.dylib', work / 'probe', work / 'probe.m'
        source.write_text(PROBE, encoding='utf-8')
        common = ['/usr/bin/clang', '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', str(source), '-o', str(probe)], check=True, capture_output=True)
        run = subprocess.run([str(probe), str(dylib)], capture_output=True, text=True, timeout=60)
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def test_without_a_quit_item_terminate(self):
        self.assertEqual(self.result['how'][0], 2)
        self.assertEqual(self.result['first'], ['nil'])

    def test_its_quit_item_as_the_menu_sends_it(self):
        self.assertEqual(self.result['how'][1], 1)
        self.assertEqual(self.result['seen'], ['nil', 'Quit Probe'])

    def test_nothing_before_the_run_loop_turns(self):
        self.assertEqual(self.result['beforeRunLoop'], 0)


class TheWindowInTheApp(unittest.TestCase):
    def test_the_build_bundles_the_send_window(self):
        text = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        data = text[text.index('DATA_FILES = ('):text.index('ROOT_FILES = (')]
        self.assertIn("'floor_send_window.pyw'", data)

    def test_the_window_runs_unchanged_its_windows_calls_guarded(self):
        window = (SRC / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn('except (AttributeError, OSError):', window[window.index('def keep_awake'):])
        self.assertIn("getattr(subprocess, 'DETACHED_PROCESS', 0)", window)
        start = (SRC / 'floor_send.py').read_text(encoding='utf-8')
        start = start[start.index('def start_window('):start.index('def close_hx_edit(')]
        self.assertIn("exe.with_name('pythonw.exe').is_file() else exe", start)
        self.assertIn("window = HERE / 'floor_send_window.pyw'", start)

    APP = ROOT / 'src' / 'build' / 'HX Edit NAM.app' / 'Contents' / 'Resources'

    @unittest.skipUnless((APP / 'runtime' / 'bin' / 'python3.13').is_file(), 'the app is not built')
    def test_the_apps_python_has_tk(self):
        import subprocess
        # (-B: -I ignores PYTHONDONTWRITEBYTECODE, and this import wrote __pycache__ into the signed app: s90's finding)
        run = subprocess.run([str(self.APP / 'runtime' / 'bin' / 'python3.13'), '-I', '-B', '-c',
                              "import tkinter; print(tkinter.Tcl().eval('info patchlevel'))"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(run.stdout.startswith('8.6'), run.stdout)

    @unittest.skipUnless((APP / 'runtime' / 'bin' / 'python3.13').is_file(), 'the app is not built')
    def test_the_built_app_has_the_window(self):
        self.assertTrue((self.APP / 'floor_send_window.pyw').is_file())



if __name__ == '__main__':
    unittest.main()
