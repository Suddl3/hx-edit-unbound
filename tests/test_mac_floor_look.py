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


class ArtPacks(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced = [], []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *a: None,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.states = []
        self.layouts.floor_actions = lambda library: types.SimpleNamespace(
            state=lambda: self.states.append(library) or {'rows': [{'id': 'capture-set'}], 'ready': False})
        self.layouts.library = object()
        self.layouts.menu('workbench')

    def shown(self):
        return [call[1] for call in self.workbench.calls if call[0] == 'show_floor']

    def test_floor_is_no_longer_quiet(self):
        self.assertNotIn('floor', workbench_macos.QUIET)

    def test_its_state_is_shown_when_the_page_asks(self):
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.assertEqual(self.shown(), [{'rows': [{'id': 'capture-set'}], 'ready': False,
                                         'said': {'text': '', 'busy': False}}])

    def test_what_writes_or_downloads_is_not_on_the_mac_yet(self):
        for asked in ({'do': 'send'}, {'do': 'apply'}, {'do': 'check'}, {'do': 'artGet', 'variant': 'named'},
                      {'do': 'use', 'choice': 'real-named'}, {'do': 'restarted'}, {'do': 'artStop'}):
            self.layouts.workbench_action('floor', asked)
        self.assertEqual(self.shown(), [])
        self.assertEqual([call for call in self.workbench.calls if call[0] == 'notice'],
                         [('notice', workbench_macos.NOT_HERE)] * 7)

    def test_nothing_without_a_library_or_out_of_sight(self):
        self.layouts.workbench_action('floor', {'do': 'nonsense'})
        self.layouts.menu('classic')
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.layouts.menu('workbench')
        self.layouts.library = None
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.assertEqual(self.shown(), [])

    def test_a_failure_is_traced_not_raised(self):
        self.layouts.floor_actions = lambda library: types.SimpleNamespace(state=lambda: 1 / 0)
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.assertEqual(self.traced[-1]['event'], 'packs-state-failed')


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
