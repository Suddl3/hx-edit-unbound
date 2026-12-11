"""Mac phase 4, slice 4-8a: Floor look's reads on the Mac (docs/MAC-PLAN.md). Where the Floor tools are found from the
app, the libusb they load (HX Edit's own, through a libusb_package of the Mac's own), numpy in the app's Python, the
start-up and closing reads, and Art packs' state in the Workbench. No device, no HX Edit, no Floor tool run."""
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

    def test_what_writes_the_floor_or_needs_hx_edits_names_is_not_on_the_mac_yet(self):
        for asked in ({'do': 'send'}, {'do': 'apply'}, {'do': 'check'}, {'do': 'use', 'choice': 'real-named'}):
            self.layouts.workbench_action('floor', asked)
        self.assertEqual(self.notices(), [workbench_macos.NOT_HERE] * 4)
        self.assertEqual([a for actions in self.made for a in actions.asked if a[0] != 'state'], [])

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

    def test_setup_gets_the_floor_tools_beside_the_repository(self):
        text = (ROOT / 'setup.sh').read_text(encoding='utf-8')
        self.assertIn('https://github.com/Suddl3/hx-unbound-floor.git', text)
        self.assertIn('git clone --quiet --depth 1', text)
        self.assertIn('pull --quiet --ff-only', text)
        self.assertLess(text.index('hx-unbound-floor.git'), text.index('build-macos.py" "$SOURCE"'))


if __name__ == '__main__':
    unittest.main()
