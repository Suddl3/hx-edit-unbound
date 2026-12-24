"""Mac slice 8-2: the Workbench's Floor settings page on the Mac (docs/MAC-PLAN.md, "Main's Floor features on the Mac").

As the .pyw does: the settings are read on the 0x4f question's channel before HX Edit starts (floor_settings.Reading
.take as ask_floor's `then`), the page goes in the Workbench's options as "floorSettings", and with settings.json
"floorSettingsChange": true a setting can be changed through HX Edit (floor_settings_change.Changes on the Mac's link,
floor_link_macos.js) and the settings put back after a firmware install (floor_settings_keep.Keep)."""

from datetime import datetime
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
NODE = shutil.which('node')

import floor_firmware  # noqa: E402
import floor_firmware_macos  # noqa: E402
import floor_settings  # noqa: E402
import floor_settings_macos  # noqa: E402


def read_reading():
    """A Reading as a Floor that answered leaves it (the list's own ids, at their defaults)."""
    listing = floor_settings.load_list()
    reading = floor_settings.Reading()
    reading.state, reading.at, reading.ms = 'read', datetime(2026, 12, 18, 10, 30), 40
    reading.values = {row['id']: row.get('default', 0) for row in listing['settings'] if 'default' in row}
    return reading


class Traces(list):
    def __call__(self, line):
        self.append(line)


class TheQuestion(unittest.TestCase):
    def test_the_macs_question_hands_then_to_the_shared_one(self):
        seen = {}

        def ask_floor(tools, *, find=None, opener=None, then=None, **_):
            seen.update(tools=tools, then=then, opener=opener)
            return None
        then = object()
        floor_firmware_macos.ask('tools', 'libusb', ask_floor=ask_floor, then=then)
        self.assertIs(seen['then'], then)
        self.assertIs(seen['opener'], floor_firmware_macos.open_link)

    def test_detect_asks_with_then_and_without_it_as_before(self):
        calls = []
        with mock.patch.object(floor_firmware_macos, 'ask', lambda tools, libusb, then=None: calls.append(then)):
            floor_firmware_macos.detect('tools', 'libusb', settings={}, then='take')
            floor_firmware_macos.detect('tools', 'libusb', settings={})
        self.assertEqual(calls, ['take', None])


class TheLaunchsSettings(unittest.TestCase):
    def make(self, settings, reading=None):
        traces = Traces()
        mac = floor_settings_macos.FloorSettingsMac(trace=traces, load_settings=lambda: settings)
        if reading is not None:
            mac.reading = reading
        mac.after_question()
        return mac, traces

    def test_a_floor_that_answered_shows_its_page_read_only_by_default(self):
        mac, traces = self.make({}, read_reading())
        self.assertEqual(mac.view['state'], 'read')
        self.assertFalse(mac.changing())
        self.assertIsNone(mac.keep)
        self.assertEqual(mac.page(), mac.view)
        self.assertEqual(mac.script_files(), ())
        self.assertEqual(mac.script_install(), '')
        self.assertTrue(any(line.get('type') == 'floorSettings' and line.get('event') == 'read' for line in traces))

    def test_no_answer_and_asking_off_say_so(self):
        mac, _ = self.make({})
        self.assertEqual(mac.view, {'state': 'no-answer'})
        mac, _ = self.make({'floorFirmwareAsk': False})
        self.assertEqual(mac.view, {'state': 'off'})
        self.assertFalse(mac.changing())

    def test_then_hands_the_reading_the_macs_usb_device_as_a_floor(self):
        # (the Mac's question gives `then` the pyusb device, not Windows' device path: the reading knows a Floor by its
        # path's "pid_4248", so the device is named by its product id. Floor run 2026-12-18: no page without it)
        mac = floor_settings_macos.FloorSettingsMac(trace=Traces(), load_settings=lambda: {})
        seen = []
        mac.reading.take = lambda channel, path, identity: seen.append((channel, path, identity))
        floor, lt = type('Device', (), {'idProduct': 0x4248})(), type('Device', (), {'idProduct': 0x424A})()
        mac.then('channel', floor, {'feat': []})
        mac.then('channel', lt, None)
        mac.then('channel', r'\\?\usb#vid_0e41&pid_4248#1', None)       # (a path, as Windows gives it: as it is)
        import floor_settings
        self.assertTrue(floor_settings.is_floor(seen[0][1]))
        self.assertFalse(floor_settings.is_floor(seen[1][1]))
        self.assertEqual(seen[2][1], r'\\?\usb#vid_0e41&pid_4248#1')
        self.assertEqual((seen[0][0], seen[0][2]), ('channel', {'feat': []}))
        mac.reading = None
        self.assertIsNone(mac.then)

    def test_changing_is_offered_only_with_the_switch_and_a_page_read(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch('floor_settings_keep.default_path', return_value=Path(folder) / 'floor-settings.json'):
            mac, _ = self.make({'floorSettingsChange': True}, read_reading())
            self.assertTrue(mac.changing())
            self.assertIsNotNone(mac.keep)
            self.assertEqual(mac.script_files(), ('floor_store_live.js', 'floor_settings_live.js', 'floor_link_macos.js'))
            install = mac.script_install()
            self.assertIn('createFloorLinkMac({editors: () => namView.floorStoreEditors()})', install)
            self.assertIn('installFloorSettingsLiveMac({link: floorLinkMac, gate: floorLinkGate})', install)
            self.assertIn("send({type: 'floorSettingsLive', event: 'ready'})", install)
            self.assertIn('floorSettingsLiveExports(() => floorSettingsLive)', install)
        mac, _ = self.make({'floorSettingsChange': True})                    # (no page read: nothing to change)
        self.assertFalse(mac.changing())
        mac, _ = self.make({'floorSettingsChange': 'yes'}, read_reading())   # (exactly true only)
        self.assertFalse(mac.changing())

    def test_attach_makes_the_changes_on_the_scripts_exports_and_routes_the_pages_two_messages(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch('floor_settings_keep.default_path', return_value=Path(folder) / 'floor-settings.json'):
            mac, _ = self.make({'floorSettingsChange': True}, read_reading())
            called, redrawn = [], []

            def exports(name, *args):
                called.append((name, args))
                return {'ready': False, 'why': 'not-connected'}
            from threading import Event
            mac.attach(exports, Event(), on_change=lambda: redrawn.append(1))
            self.assertIsNotNone(mac.changes)
            self.assertIs(mac.keep.changes, mac.changes)
            with mock.patch.object(mac.changes, 'ask') as ask, mock.patch.object(mac.keep, 'message') as message:
                self.assertTrue(mac.action('floorSetting', {'id': 1, 'to': 2, 'from': 1}))
                self.assertTrue(mac.action('floorSettingsBack', {'do': 'leave', 'at': 'x'}))
                self.assertFalse(mac.action('library', {}))
            ask.assert_called_once_with({'id': 1, 'to': 2, 'from': 1})
            message.assert_called_once_with({'do': 'leave', 'at': 'x'})
            mac.note({'type': 'floorSettingsLive', 'event': 'ready'})
            self.assertTrue(mac.changes.installed)
            self.assertTrue(redrawn)
            self.assertEqual(mac.page()['state'], 'read')
            self.assertIn('changing', mac.page())

    def test_the_version_rule_follows_snapshot_edits(self):
        # (slice 9-5, the .pyw's snapshot_edits_follow: at the start, and after each change on the page)
        import focus_view
        from threading import Event
        row = {'categories': [{'pages': [{'rows': [{'id': 73, 'value': 'Recall'}]}]}], 'state': 'read'}
        with mock.patch.dict(focus_view.SNAPSHOT_EDITS, {'value': 'Discard'}), tempfile.TemporaryDirectory() as folder, \
                mock.patch('floor_settings_keep.default_path', return_value=Path(folder) / 'floor-settings.json'):
            self.make({})                                                    # (no answer: not known, so refused)
            self.assertIsNone(focus_view.SNAPSHOT_EDITS['value'])
            with mock.patch.object(floor_settings, 'page_view', return_value=row):
                mac, _ = self.make({'floorSettingsChange': True}, read_reading())
                self.assertEqual(focus_view.SNAPSHOT_EDITS['value'], 'Recall')
                mac.attach(lambda *_: {'ready': False}, Event())
                row['categories'][0]['pages'][0]['rows'][0]['value'] = 'Discard'
                mac.page()
                self.assertEqual(focus_view.SNAPSHOT_EDITS['value'], 'Discard')
                with mock.patch.object(focus_view, 'set_snapshot_edits', side_effect=ValueError('x')):
                    self.assertEqual(mac.page()['state'], 'read')            # (never the page's fault)

    def test_without_changing_the_pages_messages_do_nothing(self):
        mac, _ = self.make({}, read_reading())
        from threading import Event
        mac.attach(lambda *_: None, Event())
        self.assertIsNone(mac.changes)
        self.assertTrue(mac.action('floorSetting', {'id': 1, 'to': 2, 'from': 1}))     # (taken, and nothing done)
        self.assertTrue(mac.action('floorSettingsBack', {'do': 'leave'}))
        mac.note({'type': 'floorSettingsLive', 'event': 'ready'})

    def test_a_reading_that_cannot_be_made_never_stops_the_launch(self):
        with mock.patch.object(floor_settings, 'Reading', side_effect=RuntimeError('no')):
            traces = Traces()
            mac = floor_settings_macos.FloorSettingsMac(trace=traces, load_settings=lambda: {})
        self.assertIsNone(mac.then)
        mac.after_question()
        self.assertEqual(mac.view, {'state': 'no-answer'})
        self.assertTrue(any(line.get('event') == 'unavailable' for line in traces))


class TheWorkbench(unittest.TestCase):
    def layouts(self, floor_settings_now=None):
        import workbench_macos

        class Bench:
            def __init__(self):
                self.options = []

            def show_options(self, options):
                self.options.append(options)
        layouts = workbench_macos.MacLayouts(lambda *_: None, Bench(), None, trace=lambda _: None,
                                             load_settings=lambda: {}, save_setting=lambda *_: None)
        layouts.floor_settings = floor_settings_now
        return layouts

    def test_the_page_comes_with_the_options(self):
        self.assertIsNone(self.layouts().options()['floorSettings'])

        class Now:
            def page(self):
                return {'state': 'read'}
        self.assertEqual(self.layouts(Now()).options()['floorSettings'], {'state': 'read'})

    def test_the_pages_two_messages_go_to_the_settings(self):
        got = []

        class Now:
            def page(self):
                return None

            def action(self, name, value):
                got.append((name, value))
                return name in ('floorSetting', 'floorSettingsBack')
        layouts = self.layouts(Now())
        layouts.workbench_action('floorSetting', {'id': 3})
        layouts.workbench_action('floorSettingsBack', {'do': 'back'})
        self.assertEqual(got, [('floorSetting', {'id': 3}), ('floorSettingsBack', {'do': 'back'})])

    def test_a_change_draws_the_page_again(self):
        layouts = self.layouts()
        layouts.floor_settings_changed()
        self.assertEqual(len(layouts.workbench.options), 1)


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheLauncher(unittest.TestCase):
    def launcher(self):
        spec = importlib.util.spec_from_file_location('mac_launcher_82', SRC / 'start-hx-edit-nam-macos.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def compose(self, launcher, floor_link):
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        return launcher.compose_script(scripts, {}, 0, {}, {}, focus_options={}, floor_link=floor_link)

    def test_the_link_goes_in_after_the_view_and_before_the_hold_is_let_go(self):
        launcher = self.launcher()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch('floor_settings_keep.default_path', return_value=Path(folder) / 'floor-settings.json'):
            mac = floor_settings_macos.FloorSettingsMac(trace=Traces(), load_settings=lambda: {'floorSettingsChange': True})
            mac.reading = read_reading()
            mac.after_question()
            link = mac.script_link(SRC)
        script = self.compose(launcher, link)
        install = mac.script_install()
        self.assertIn(install, script)
        self.assertLess(script.index('function installFloorSettingsLive('), script.index(install))
        self.assertLess(script.index('function createFloorLinkMac('), script.index(install))
        self.assertLess(script.index('namView = installNamView('), script.index(install))
        self.assertLess(script.index(install), script.index('releaseStartupHold();\n}'))
        without = self.compose(launcher, None)
        self.assertNotIn('createFloorLinkMac(', without)
        self.assertNotIn('floor_link', without)

    @unittest.skipUnless(NODE, 'Node is required')
    def test_the_whole_script_is_javascript(self):
        launcher = self.launcher()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch('floor_settings_keep.default_path', return_value=Path(folder) / 'floor-settings.json'):
            mac = floor_settings_macos.FloorSettingsMac(trace=Traces(), load_settings=lambda: {'floorSettingsChange': True})
            mac.reading = read_reading()
            mac.after_question()
            script = self.compose(launcher, mac.script_link(SRC))
        result = subprocess.run([NODE, '--check', '-'], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_build_ships_the_page_and_the_link(self):
        spec = importlib.util.spec_from_file_location('build_macos_82', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        for name in ('floor_settings.js', 'floor_settings_list.json', 'floor_store_live.js', 'floor_settings_live.js',
                     'floor_link_macos.js'):
            self.assertIn(name, build.DATA_FILES)
        self.assertIn('floor_settings_macos', (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8'))

    def test_the_launcher_reads_on_the_questions_channel_and_hands_the_page_to_the_workbench(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('then=floor_settings_now.then', text)
        self.assertIn('floor_settings_now.after_question()', text)
        self.assertIn('layouts.floor_settings = floor_settings_now', text)
        self.assertIn('floor_settings_now.attach(', text)
        self.assertIn('floor_settings_now.note(payload)', text)


if __name__ == '__main__':
    unittest.main()
