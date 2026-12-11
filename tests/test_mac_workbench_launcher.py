"""Mac phase 3, slice 3-5: the Mac launcher loads the Workbench script (focus_view.js) with the Mac adapter
(createFocusViewNativeMac), the pane bridge (pane_macos.js), and gives focus_view.js the toneView part it reads
(installToneMac's cursorBlock). No HX Edit."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_mac_view_launcher import FIXTURE, NODE, SRC, STAND_INS, mac_launcher

TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
PANE = (SRC / 'pane_macos.js').read_text(encoding='utf-8') if (SRC / 'pane_macos.js').exists() else ''
FOCUS_OPTIONS = {'focusParameters': {'HD2_X': ['Gain']}, 'focusNamEngines': ['HD2_AmpNAMLite'], 'focusWriteNotify': True,
                 'focusLoads': {}}


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheComposition(unittest.TestCase):
    def compose(self, focus_options=FOCUS_OPTIONS):
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        return launcher, launcher.compose_script(scripts, {'3': 'Clean'}, 300, {'HD2_X': ['irslot']}, {},
                                                 focus_options=focus_options)

    def test_the_workbench_script_and_the_pane_bridge_are_loaded(self):
        launcher, script = self.compose()
        self.assertEqual(launcher.VIEW_SCRIPTS[-6:-4], ('focus_view.js', 'pane_macos.js'))   # (then the DSP meter, 3-7a, and setlists, 3-7b)
        self.assertNotIn('native_win.js', launcher.VIEW_SCRIPTS)
        order = ['function installFocusView(', 'function installPaneHostMac(', 'installPaneHostMac();',
                 'targetBinding = installTargetBindingMac(', 'toneView = installToneMac(toneNamFromView(namView), {}, targetBinding);',
                 f'installFocusView({json.dumps(FOCUS_OPTIONS)}, '
                 '{targetBinding, namView: focusNamViewMac(namView), toneView, setlists}, createFocusViewNativeMac());',
                 'releaseStartupHold();', "send({type: 'ready'});"]
        places = [script.index(piece) for piece in order]
        self.assertEqual(places, sorted(places))

    def test_focus_mode_is_optional_and_needs_the_typed_binding(self):
        _, script = self.compose()
        at = script.index('installFocusView({')
        before, after = script[script.rindex('\n', 0, at):at], script[at:script.index('\n', at)]
        self.assertIn('if (targetBinding) try {', before)
        self.assertIn("catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'unavailable', "
                      "error: String(error.message)}); }", after)

    def test_without_its_options_nothing_of_it_is_installed(self):
        _, script = self.compose(focus_options=None)
        self.assertNotIn('installFocusView({', script)
        self.assertIn('installPaneHostMac();', script)

    def test_the_status_strips_colour_write_is_left_out_on_the_mac(self):
        _, script = self.compose()
        self.assertIn('function focusNamViewMac(view) {', PANE)
        self.assertIn('statusStrip: {value: undefined}', PANE)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_composed_script_parses_and_installs_under_stand_ins(self):
        _, script = self.compose()
        names = [line.split(None, 1)[1] for line in FIXTURE.read_text(encoding='utf-8').splitlines()
                 if line and not line.startswith('#')]
        # (and the pointer size createFocusViewNativeMac checks)
        stand_ins = STAND_INS.replace('NAMES', json.dumps(names)) + 'globalThis.Process.pointerSize = 8;\n'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'composed.js'
            path.write_text(script, encoding='utf-8')
            check = subprocess.run([NODE, '--check', str(path)], capture_output=True, text=True, timeout=60)
            self.assertEqual(check.returncode, 0, check.stderr)
            path.write_text(stand_ins + script + '\nconsole.log(JSON.stringify(log));\n', encoding='utf-8')
            result = subprocess.run([NODE, str(path)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        log = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(log[-1], {'type': 'ready'})
        unavailable = [entry for entry in log if isinstance(entry, dict) and entry.get('reason') == 'focus-view'
                       and entry.get('stage') == 'unavailable']
        self.assertEqual(unavailable, [])
        self.assertFalse([entry for entry in log if isinstance(entry, dict) and entry.get('type') == 'dspMeter'])
        self.assertFalse([entry for entry in log if isinstance(entry, dict) and entry.get('type') == 'error'])


@unittest.skipUnless(NODE, 'node is not installed')
class TheCursorBlock(unittest.TestCase):
    def run_js(self, body):
        start = TONE.index('function toneCursorBlock(')
        code = TONE[start:TONE.index('\n}\n', start) + 3] + body
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_the_selected_blocks_editor_dsp_and_name(self):
        found = self.run_js("""
const controller = {isNull: () => false};
const got = toneCursorBlock(controller, c => 'editor@' + (c === controller), c => 1, c => 'block4');
const none = [toneCursorBlock(null, null, null, null), toneCursorBlock({isNull: () => true}, null, null, null)];
let thrown = toneCursorBlock(controller, () => { throw new Error('gone'); }, () => 0, () => '');
console.log(JSON.stringify({got, none, thrown}));""")
        self.assertEqual(found, {'got': {'editor': 'editor@true', 'dsp': 1, 'block': 'block4'}, 'none': [None, None],
                                 'thrown': None})

    def test_install_tone_mac_returns_it_from_the_selected_controller(self):
        self.assertIn('cursorBlock: () => toneCursorBlock(selectedController, editorOf, dspOf, blockOf),', TONE)


class ThePaneBridge(unittest.TestCase):
    def test_commands_run_on_hx_edits_main_thread_with_its_window(self):
        self.assertIn("recv('paneCommand'", PANE)
        self.assertIn("getExportByName('hx_nam_dispatch')", PANE)
        self.assertIn("getExportByName('hx_pane_window')", PANE)
        self.assertIn("getExportByName('hx_pane')", PANE)
        self.assertIn("getExportByName('hx_unbound_menu')", PANE)
        self.assertIn("recv('unboundMenu'", PANE)
        self.assertIn("send({type: 'paneEvent', event", PANE)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_an_open_gets_the_window_and_every_command_reaches_the_host_as_json(self):
        code = PANE + r"""
const calls = [], handlers = {};
const library = {getExportByName: name => name};
globalThis.Process = {getModuleByName: () => library};
globalThis.Memory = {allocUtf8String: text => ({text})};
globalThis.NativeCallback = function (fn) { return {fn}; };
globalThis.NativeFunction = function (name) {
  if (name === 'hx_nam_dispatch') return callback => callback.fn();
  if (name === 'hx_pane_window') return () => ({toNumber: () => 77});
  return (json, events) => calls.push([name, JSON.parse(json.text), typeof events.fn]);
};
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = () => {};
installPaneHostMac();
handlers.paneCommand({payload: {pane: 'workbench', type: 'open', session: 1, page: 'hxpane://a/b.html'}});
handlers.paneCommand({payload: {pane: 'workbench', type: 'bounds', session: 1, visible: false}});
handlers.unboundMenu({payload: {checked: 'classic'}});
handlers.unboundMenu({payload: {checked: 'workbench', hidden: []}});
handlers.unboundMenu({payload: {hidden: ['level']}});
console.log(JSON.stringify(calls));"""
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = json.loads(result.stdout)
        # (the menu is made at install with its items, Classic checked; Level presets since slice 4-5b, hidden until the
        # launcher says Level is on)
        self.assertEqual(calls[0][:2], ['hx_unbound_menu', {'items': [['workbench', 'Workbench'], ['focus', 'Focus Mode'],
                                                                      ['classic', 'Classic'], ['level', 'Level presets…']],
                                                            'checked': 'classic', 'hidden': ['level']}])
        self.assertEqual(calls[1], ['hx_pane', {'pane': 'workbench', 'type': 'open', 'session': 1,
                                                'page': 'hxpane://a/b.html', 'window': 77}, 'function'])
        self.assertEqual(calls[2][1], {'pane': 'workbench', 'type': 'bounds', 'session': 1, 'visible': False})
        self.assertEqual(calls[3][:2], ['hx_unbound_menu', {'checked': 'classic'}])
        self.assertEqual(calls[4][:2], ['hx_unbound_menu', {'checked': 'workbench', 'hidden': []}])
        self.assertEqual(calls[5][:2], ['hx_unbound_menu', {'hidden': ['level']}])


    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_start_cover_reaches_the_host_and_its_events_come_back(self):
        # (slice 3-7c: the launcher's startCover runs on HX Edit's main thread; the host's events go back as startCover)
        code = PANE + r"""
const calls = [], handlers = {}, sent = [];
const library = {getExportByName: name => name};
globalThis.Process = {getModuleByName: () => library};
globalThis.Memory = {allocUtf8String: text => ({text, readUtf8String: () => text})};
globalThis.NativeCallback = function (fn) { return {fn}; };
globalThis.NativeFunction = function (name) {
  if (name === 'hx_nam_dispatch') return callback => callback.fn();
  if (name === 'hx_pane_window') return () => ({toNumber: () => 77});
  return (json, events) => { calls.push([name, JSON.parse(json.text)]);
    if (name === 'hx_start_cover') events.fn(Memory.allocUtf8String('{"event":"shown","window":77}')); };
};
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = message => sent.push(message);
installPaneHostMac();
handlers.startCover({payload: {on: true}});
handlers.startCover({payload: {on: false, why: 'page-ready'}});
console.log(JSON.stringify({calls: calls.filter(c => c[0] === 'hx_start_cover'), sent}));"""
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(out['calls'], [['hx_start_cover', {'on': True}], ['hx_start_cover', {'on': False, 'why': 'page-ready'}]])
        self.assertEqual(out['sent'][0], {'type': 'startCover', 'event': {'event': 'shown', 'window': 77}})


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheLauncherWiring(unittest.TestCase):
    def test_the_launcher_builds_the_drivers_on_the_mac_copys_resources_with_the_mac_pane(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('workbench_macos.mac_layouts(resources, post, record', text)
        self.assertIn('focus_options=focus_options', text)
        self.assertIn('layouts.receive(payload)', text)

    def test_the_saved_layout_starts_once_the_hooks_are_in(self):
        # (slice 3-7c: the cover is asked for after the script's ready, before HX Edit has made its window)
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        loaded = text.index('if not ready.wait(5) or errors:')
        started = text.index('layouts.start()')
        self.assertLess(loaded, started)

    def test_tone3000_is_handed_to_the_layouts_once_it_exists(self):
        # (slice 3-6: the Workbench's TONE3000 tool and tray run on the launcher's TonePreview)
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        made = text.index('preview = TonePreview(')
        handed = text.index('layouts.attach_preview(preview)')
        self.assertLess(made, handed)
        self.assertLess(handed, text.index('script.load()'))


if __name__ == '__main__':
    unittest.main()
