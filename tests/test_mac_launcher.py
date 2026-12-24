"""Mac phase 1, slice 1: one start-up path for both launchers (launch_core.py), the editor's own folder per platform
(user_data.py), the firmware question on macOS (nam_modes._ask_mac) and a log file for the .app (macos-launcher.m)."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import launch_core
import nam_modes
import user_data

SRC = Path(__file__).resolve().parents[1] / 'src'


class EditorFolder(unittest.TestCase):
    def test_windows_keeps_its_folder(self):
        self.assertEqual(user_data.folder({'LOCALAPPDATA': r'D:\Profiles\p\AppData\Local'}, 'win32'),
                         Path(r'D:\Profiles\p\AppData\Local') / 'HX Edit NAM')

    def test_macos_uses_application_support(self):
        # (the home folder stood in for: main's tests/test_no_local_paths.py keeps it out of the tests)
        with patch.object(Path, 'home', return_value=Path('/h')):
            self.assertEqual(user_data.folder({}, 'darwin'), Path('/h') / 'Library' / 'Application Support' / 'HX Edit Unbound')
            self.assertEqual(user_data.logs({}, 'darwin'), Path('/h') / 'Library' / 'Logs' / 'HX Edit Unbound')

    def test_a_set_localappdata_wins_so_tests_stay_in_their_temporary_folder(self):
        self.assertEqual(user_data.folder({'LOCALAPPDATA': '/tmp/x'}, 'darwin'), Path('/tmp/x') / 'HX Edit NAM')
        self.assertEqual(user_data.folder(), Path(os.environ['LOCALAPPDATA']) / 'HX Edit NAM')

    def test_no_module_works_out_the_folder_by_itself(self):
        pattern = "os.environ.get('LOCALAPPDATA', Path" + ".home())"     # (in two pieces: test_no_local_paths.py)
        for path in [*SRC.glob('*.py'), SRC / 'start-hx-edit-nam.pyw']:
            self.assertNotIn(pattern, path.read_text(encoding='utf-8'), path.name)


class StartupCore(unittest.TestCase):
    def test_trace_goes_to_the_editor_folder(self):
        launch_core.trace({'type': 'test-core'})
        lines = launch_core.trace_file().read_text(encoding='utf-8').splitlines()
        self.assertEqual(json.loads(lines[-1])['type'], 'test-core')
        self.assertEqual(launch_core.trace_file(), user_data.folder() / 'trace.log')

    def test_a_launch_without_a_library_says_none_not_an_error(self):
        line = launch_core.startup_line(None, None, None)
        self.assertEqual((line['library'], line['entries']), (None, None))
        self.assertNotIn('libraryError', line)

    def test_the_windows_launcher_uses_the_shared_pieces(self):
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('from launch_core import ask_firmware, remembered_captures, startup_line', launcher)
        self.assertIn('launch_core.trace(payload, TRACE)', launcher)
        self.assertNotIn('def ask_firmware', launcher)


class MacChooser(unittest.TestCase):
    OPTIONS = nam_modes.FIRMWARES

    def run_with(self, stdout='', returncode=0, stderr=''):
        calls = []

        def run(command, **_):
            calls.append(command)
            return SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)
        return calls, run

    def test_the_picked_title_is_its_key_and_values_are_arguments(self):
        calls, run = self.run_with(self.OPTIONS[1][1] + '\n')
        key = nam_modes._ask_mac('HX Edit Unbound', 'Which?', 'Pick one.', self.OPTIONS, 'plain', run=run)
        self.assertEqual(key, 'layers')
        command = calls[0]
        tail = command[command.index('--') + 1:]
        self.assertEqual(tail[0], 'HX Edit Unbound')
        self.assertEqual(tail[2], '3')                                   # 'plain' is the third: Enter keeps it
        self.assertEqual(tail[3:], [title for _, title, _ in self.OPTIONS])
        script = ' '.join(command[:command.index('--')])
        self.assertNotIn('Pick one.', script)

    def test_cancel_is_none(self):
        _, run = self.run_with('\n')
        self.assertIsNone(nam_modes._ask_mac('t', 'i', 'c', self.OPTIONS, run=run))
        _, run = self.run_with(returncode=1, stderr='execution error: User canceled. (-128)')
        self.assertIsNone(nam_modes._ask_mac('t', 'i', 'c', self.OPTIONS, run=run))

    def test_a_failed_chooser_is_an_oserror_so_the_last_answer_stays(self):
        _, run = self.run_with(returncode=1, stderr='boom')
        with self.assertRaises(OSError):
            nam_modes._ask_mac('t', 'i', 'c', self.OPTIONS, run=run)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS chooser')
    def test_ask_uses_the_chooser_on_macos(self):
        with patch.object(nam_modes, '_ask_mac', return_value='pedal') as chooser:
            self.assertEqual(nam_modes.choose_firmware('plain'), 'pedal')
        self.assertEqual(chooser.call_args.args[4], 'plain')


def mac_launcher():
    spec = importlib.util.spec_from_file_location('mac_launcher_under_test', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(os.name == 'nt', 'fcntl')
class MacLauncherStartup(unittest.TestCase):
    def start(self, argv, firmware='layers', scan=None, floor=None):
        launcher = mac_launcher()
        order = []
        from floor_firmware import FloorFirmware
        from floor_firmware_macos import catalog_profile
        floor = floor or FloorFirmware(source='assumed')

        def detect(tools, libusb, then=None):
            order.append('floor')
            self.asked_with = (tools, libusb)
            self.then = then              # (slice 8-2: the Floor settings' reading on the question's channel)
            return floor

        class Lock:
            def __enter__(self):
                order.append('lock')

            def __exit__(self, *_):
                order.append('unlock')
        launcher.single_instance = Lock
        launcher.working_editor = MagicMock(side_effect=lambda *a, **k: order.append('editor') or Path('/x/HX Edit'))
        launcher.editor_libusb = lambda source: Path('/x/libusb-1.0.0.dylib')
        launcher.run_editor = MagicMock(side_effect=lambda *_, **__: order.append('run'))
        launcher.dialog = MagicMock()
        scan = scan or (lambda *_: {3: 'a'})
        with patch.object(sys, 'argv', ['launcher', *argv]), \
                patch.dict(sys.modules, {'nam_inventory_macos': SimpleNamespace(scan_profiles=lambda *a: order.append('scan') or scan(*a)),
                                         'floor_firmware_macos': SimpleNamespace(detect=detect, catalog_profile=catalog_profile, trace_line=lambda f, s: {
                                             'type': 'floorFirmware', 'source': f.source})}), \
                patch('launch_core.ask_firmware', side_effect=lambda: order.append('ask') or firmware) as ask:
            launcher.main()
        lines = [json.loads(line) for line in launch_core.trace_file().read_text(encoding='utf-8').splitlines()]
        return launcher, order, ask, [line for line in lines if line.get('type') == 'startup']

    def test_the_firmware_is_asked_once_the_launch_is_ours_and_traced(self):
        # (no profile known: the Floor did not answer and nothing is remembered, so the question decides the copy)
        _, order, ask, startup = self.start([])
        self.assertEqual(order, ['lock', 'floor', 'ask', 'editor', 'scan', 'run', 'unlock'])
        self.assertEqual((startup[-1]['platform'], startup[-1]['firmwareAnswer'], startup[-1]['profiles'],
                          startup[-1]['scanFailed'], startup[-1]['firmwareAsked']), ('macos', 'layers', 1, False, True))

    def test_a_floor_that_answers_is_not_asked_the_lt_question(self):
        # (tmuka's test of #63: the LT's firmwares offered on a Floor; with a known profile the answer changes nothing)
        from floor_firmware import FloorFirmware
        for source in ('floor', 'remembered', 'settings', 'environment'):
            with self.subTest(source=source):
                answer = FloorFirmware(nam_cost=3250, pedal=True, source=source)
                launcher, order, ask, startup = self.start([], floor=answer)
                ask.assert_not_called()
                self.assertNotIn('ask', order)
                self.assertEqual((startup[-1]['firmwareAnswer'], startup[-1]['firmwareAsked']), ('plain', False))
                self.assertIs(launcher.working_editor.call_args.kwargs['floor'], answer)

    def test_the_floor_is_asked_its_firmware_before_hx_edit_takes_the_link(self):
        # (slice 4-1: as the .pyw's floor_firmware.detect, through HX Edit's own libusb in the copy)
        from floor_firmware import FloorFirmware
        answer = FloorFirmware(nam_cost=3250, pedal=True, source='floor')
        launcher, order, _, startup = self.start([], floor=answer)
        self.assertLess(order.index('floor'), order.index('scan'))
        self.assertEqual(self.asked_with, (launcher.CONVERTER.parent, Path('/x/libusb-1.0.0.dylib')))
        self.assertEqual((startup[-1]['firmware'], startup[-1]['firmwareSource']),
                         ('NAM A2 Lite 32.5% + NAM Pedal 7.5%', 'floor'))
        self.assertIs(launcher.run_editor.call_args.kwargs['firmware'], answer)
        # (slice 8-2: the Floor settings read on the question's channel, then handed to HX Edit's run)
        settings_now = launcher.run_editor.call_args.kwargs['floor_settings_now']
        self.assertEqual(self.then, settings_now.then)
        # (slice 4-1b: asked before the copy is made, and the copy follows the Floor's answer)
        self.assertLess(order.index('floor'), order.index('editor'))
        self.assertIs(launcher.working_editor.call_args.kwargs['floor'], answer)
        lines = [json.loads(line) for line in launch_core.trace_file().read_text(encoding='utf-8').splitlines()]
        self.assertIn({'type': 'floorFirmware', 'source': 'floor'},
                      [{k: v for k, v in line.items() if k != 'time'} for line in lines])

    def test_an_assumed_profile_leaves_the_copy_as_it_was(self):
        launcher, _, _, _ = self.start([])
        self.assertIsNone(launcher.working_editor.call_args.kwargs['floor'])

    def test_hx_nam_asks_no_floor(self):
        # (an HX Stomp / HX Effects with NAM is not an HX Unbound Floor: nothing to ask, as the .pyw's --hx-nam)
        launcher, order, _, startup = self.start(['--hx-nam', 'stomp'])
        self.assertNotIn('floor', order)
        self.assertIsNone(launcher.working_editor.call_args.kwargs['floor'])
        self.assertIsNone(launcher.run_editor.call_args.kwargs['firmware'])
        self.assertIsNone(launcher.run_editor.call_args.kwargs['floor_settings_now'])
        self.assertIsNone(startup[-1]['firmwareSource'])

    def test_lt_nam_keeps_the_last_answer_without_asking(self):
        _, _, ask, startup = self.start(['--lt-nam'])
        ask.assert_not_called()
        self.assertEqual(startup[-1]['firmwareAnswer'], 'plain')           # (conftest: no saved settings)
        self.assertFalse(startup[-1]['firmwareAsked'])

    def test_a_look_not_saved_is_dropped_before_the_floor_is_read_and_after_hx_edit_closes(self):
        # (the .pyw's drop_look_draft at 'start' and 'close': before a waiting look could go to the Floor)
        with patch('workbench_macos.drop_look_draft') as drop:
            _, order, _, _ = self.start([])
        self.assertEqual([call.args[0] for call in drop.call_args_list], ['start', 'close'])
        main = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        main = main[main.index('def main():'):]
        self.assertLess(main.index("drop_look_draft('start'"), main.index('detect('))
        self.assertLess(main.index('run_editor(editor'), main.index("drop_look_draft('close'"))
        self.assertLess(main.index("drop_look_draft('close'"), main.index('read_after_close(launch_core'))

    def test_a_failed_scan_is_a_notice_not_a_stop(self):
        def scan(*_):
            raise RuntimeError('no USB')
        launcher, order, _, startup = self.start([], scan=scan)
        self.assertIn('run', order)
        self.assertTrue(startup[-1]['scanFailed'])
        self.assertTrue(any(line.get('event') == 'notice' for line in startup))



@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheWorkingEditor(unittest.TestCase):
    """Slice 4-1b: the bundled copy is used while its NAM blocks match the Floor's profile; otherwise the copy is made
    from the installed HX Edit with the Floor's blocks and costs (prepare_editor(floor=...), about a second)."""

    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name).resolve()
        bundled = self.root / 'HX Edit.app' / 'Contents' / 'MacOS'
        bundled.mkdir(parents=True)
        (bundled / 'HX Edit').write_bytes(b'')
        (self.root / 'installed.app').mkdir()
        self.launcher = mac_launcher()
        self.launcher.ROOT = self.root
        self.launcher.INSTALLED = self.root / 'installed.app'
        self.launcher.prepare_editor = MagicMock(return_value=Path('/made/HX Edit'))
        self.workspace = self.root / 'work'
        self.workspace.mkdir()

    def tearDown(self):
        self.folder.cleanup()

    def editor(self, floor, matches):
        with patch('floor_firmware_macos.copy_matches', return_value=matches) as checked, \
                patch('nam_catalog.model_names', return_value={}):
            got = self.launcher.working_editor(None, self.workspace, None, floor=floor)
        return got, checked

    def test_no_profile_keeps_the_bundled_copy(self):
        got, checked = self.editor(None, False)
        self.assertEqual(got, self.root / 'HX Edit.app' / 'Contents' / 'MacOS' / 'HX Edit')
        checked.assert_not_called()
        self.launcher.prepare_editor.assert_not_called()

    def test_a_matching_bundle_is_used_as_it_is(self):
        from floor_firmware import FloorFirmware
        got, checked = self.editor(FloorFirmware(source='floor'), True)
        self.assertEqual(got, self.root / 'HX Edit.app' / 'Contents' / 'MacOS' / 'HX Edit')
        checked.assert_called_once_with(FloorFirmware(source='floor'), self.root / 'HX Edit.app' / 'Contents' / 'Resources')
        self.launcher.prepare_editor.assert_not_called()

    def test_a_different_floor_gets_a_copy_made_for_it(self):
        from floor_firmware import FloorFirmware
        floor = FloorFirmware(nam_cost=3250, pedal=True, source='floor')
        got, _ = self.editor(floor, False)
        self.assertEqual(got, Path('/made/HX Edit'))
        args, kwargs = self.launcher.prepare_editor.call_args
        self.assertEqual((args[0], args[1], kwargs['floor']), (self.root / 'installed.app', self.workspace / 'HX Edit.app', floor))

    def test_the_libusb_is_the_bundled_copys_else_the_installed_ones(self):
        self.assertEqual(self.launcher.editor_libusb(None),
                         self.root / 'HX Edit.app' / 'Contents' / 'MacOS' / 'libusb-1.0.0.dylib')
        import shutil
        shutil.rmtree(self.root / 'HX Edit.app')
        self.assertEqual(self.launcher.editor_libusb(None),
                         self.root / 'installed.app' / 'Contents' / 'MacOS' / 'libusb-1.0.0.dylib')
        self.assertEqual(self.launcher.editor_libusb(Path('/Some/HX Edit.app')),
                         Path('/Some/HX Edit.app/Contents/MacOS/libusb-1.0.0.dylib'))


class AppLog(unittest.TestCase):
    SOURCE = (SRC / 'macos-launcher.m').read_text(encoding='utf-8')

    def test_the_app_keeps_the_launcher_output(self):
        self.assertIn('@"Logs/HX Edit Unbound"', self.SOURCE)
        self.assertIn('task.standardError = log;', self.SOURCE)
        self.assertIn('task.standardOutput = log;', self.SOURCE)
        self.assertIn('launcher.previous.log', self.SOURCE)

    @unittest.skipUnless(sys.platform == 'darwin' and Path('/usr/bin/clang').exists(), 'macOS compiler')
    def test_it_compiles(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(['/usr/bin/clang', '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc',
                            '-framework', 'Cocoa', str(SRC / 'macos-launcher.m'), '-o', str(Path(folder, 'l'))],
                           check=True, capture_output=True)


if __name__ == '__main__':
    unittest.main()


@unittest.skipIf(os.name == 'nt', 'fcntl')
class EditorForward(unittest.TestCase):
    """./start.sh or the .app: HX Edit comes to the front once its hooks are in, not behind the window it was started
    from (the launcher starts it directly, as a background app)."""

    def test_the_running_copy_is_opened_again(self):
        launcher, lines = mac_launcher(), []
        editor = Path('/t/HX Edit.app/Contents/MacOS/HX Edit')
        process = MagicMock(**{'poll.return_value': None})
        with patch.object(launcher.subprocess, 'run') as run:
            launcher.bring_editor_forward(editor, process, lines.append)
        self.assertEqual(run.call_args.args[0], ['/usr/bin/open', '/t/HX Edit.app'])
        self.assertEqual(lines, [{'type': 'startup', 'event': 'editor-forward'}])

    def test_a_failure_does_not_stop_the_launch(self):
        launcher, lines = mac_launcher(), []
        process = MagicMock(**{'poll.return_value': None})
        with patch.object(launcher.subprocess, 'run', side_effect=TypeError('no')):
            launcher.bring_editor_forward(Path('/t/HX Edit.app/Contents/MacOS/HX Edit'), process, lines.append)
        self.assertEqual(lines[0]['event'], 'editor-forward-failed')

    def test_nothing_is_opened_once_hx_edit_has_quit(self):
        launcher = mac_launcher()
        process = MagicMock(**{'poll.return_value': 0})
        with patch.object(launcher.subprocess, 'run') as run:
            launcher.bring_editor_forward(Path('/t/HX Edit.app/Contents/MacOS/HX Edit'), process, [].append)
        run.assert_not_called()

    def test_the_launcher_does_it_once_the_hooks_are_in(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        start = text.index("        if not ready.wait(5) or errors:")
        self.assertIn('        bring_editor_forward(editor, process, record)', text[start:start + 600])


@unittest.skipIf(os.name == 'nt', 'fcntl')
class LibraryIndex(unittest.TestCase):
    """A capture put on the Floor is known as that capture again after a restart: the library's index is built at each
    launch (the .pyw's prime_library), in the background on the Mac, and the slot check is then given the metadata."""

    def test_the_index_is_built_and_the_slot_check_told(self):
        launcher = mac_launcher()
        floor = MagicMock()
        lines = []
        result = {'indexed': 27, 'unsupported': [], 'timedOut': False}
        import floor_inventory
        with patch.object(floor_inventory, 'prime_library', return_value=result) as prime:
            launcher.index_library(floor, Path('/w'), lines.append)
            for thread in __import__('threading').enumerate():
                if thread.name == 'library-index':
                    thread.join(5)
        prime.assert_called_once_with(floor.library, launcher.CONVERTER, Path('/w') / 'library-index', timeout=120)
        floor.payloads_changed.assert_called_once_with()
        self.assertEqual(lines, [{'type': 'startup', 'event': 'library-index', 'indexed': 27, 'unsupported': 0,
                                  'timedOut': False}])

    def test_a_failed_index_does_not_stop_the_launch(self):
        launcher = mac_launcher()
        floor, lines = MagicMock(), []
        import floor_inventory
        with patch.object(floor_inventory, 'prime_library', side_effect=OSError('no converter')):
            launcher.index_library(floor, Path('/w'), lines.append)
            for thread in __import__('threading').enumerate():
                if thread.name == 'library-index':
                    thread.join(5)
        self.assertEqual(lines[0]['event'], 'library-index-failed')
        floor.payloads_changed.assert_called_once_with()

    def test_the_launcher_builds_it_once_the_floor_host_runs(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        start = text.index("        if floor is not None and not floor.start():")
        self.assertIn('            index_library(floor, workspace, record)', text[start:start + 300])


@unittest.skipIf(os.name == 'nt', 'fcntl')
class NamesFollowTheFloor(unittest.TestCase):
    """HX Edit's names on the Mac follow the Floor's firmware where the last reading of the Floor says them, as the .pyw's
    look sync does (floor_send.gear_shown); else the Real gear names setting, as before."""

    def test_the_floors_reading_decides(self):
        launcher = mac_launcher()
        import floor_send
        for names, real in (('real', True), ('helix', False)):
            with patch.object(floor_send, 'gear_shown', return_value={'names': names, 'pictures': '3d'}) as shown:
                self.assertIs(launcher.floor_names(True), real)
            self.assertIs(shown.call_args.kwargs.get('floor'), True)
        with patch.object(floor_send, 'gear_shown', side_effect=RuntimeError('no reading')), patch.object(launcher.launch_core, 'trace'):
            self.assertIsNone(launcher.floor_names(True))                   # the setting decides
        with patch.object(floor_send, 'gear_shown') as shown:
            self.assertIsNone(launcher.floor_names(False))                  # no Floor: the setting, no reading asked
            shown.assert_not_called()

    def test_the_copy_is_named_with_it(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("names = model_names(APP_SUPPORT / 'custom-names.csv', real=floor_names(floor is not None))", text)
