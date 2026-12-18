"""Mac phase 1, slice 5e-1: the Mac launcher installs the shared library view (nam_view.js) and import gate
(nam_import.js) with the Mac adapters (native_mac.js), in place of nam_macos.js's NAM tab; tone_macos.js reaches the
view through toneNamFromView."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
# Frida's globals for a load-only run: pointers read zero, every call answers NULL, hooks are recorded.
STAND_INS = r"""
const log = [];
function mk(n) { const p = new Proxy(function () {}, {
  get(_, k) {
    if (k === 'isNull') return () => n === 0;
    if (k === 'equals') return o => !!o && o.__n === n;
    if (k === '__n') return n;
    if (k === 'toString') return () => 'p' + n;
    if (k === Symbol.toPrimitive) return () => n;
    if (k === 'toUInt32' || k === 'toInt32' || k === 'toNumber') return () => n;
    if (typeof k === 'string' && k.startsWith('read')) return () => (k.includes('Pointer') ? mk(0) : k.includes('String') ? '' : 0);
    if (typeof k === 'string' && k.startsWith('write')) return () => p;
    if (['add', 'sub', 'and', 'or', 'shr', 'shl', 'xor', 'not', 'sign', 'strip'].includes(k)) return () => mk(n + 8);
    return undefined;
  },
  apply() { return mk(0); } }); return p; }
globalThis.NULL = mk(0); globalThis.ptr = v => mk(Number(v) || 0);
globalThis.NativeFunction = function () { return () => mk(0); };
globalThis.NativeCallback = function () { return mk(16); };
globalThis.Interceptor = { attach: () => { log.push('attach'); return {detach() {}}; }, replace: () => log.push('replace'),
  revert() {}, flush() {} };
globalThis.Memory = { alloc: () => mk(32), allocUtf8String: () => mk(40), protect() {}, patchCode() {} };
const editor = { base: mk(4096), name: 'HX Edit', getExportByName: () => mk(72), findExportByName: () => mk(72),
  enumerateSymbols: () => NAMES.map((name, i) => ({name, address: mk(0x1000 + i * 16)})) };
globalThis.Module = { getGlobalExportByName: () => mk(80), findGlobalExportByName: () => mk(80) };
globalThis.Process = { arch: 'arm64', platform: 'darwin', mainModule: editor, getModuleByName: () => editor,
  findModuleByName: () => editor, getCurrentThreadId: () => 1, enumerateModules: () => [editor] };
globalThis.send = message => log.push(message);
globalThis.recv = () => ({ wait() {} });
// (the DSP meter's polling, slice 3-7a: Frida's timers; here none runs, so the run ends)
globalThis.setInterval = () => 0; globalThis.clearInterval = () => {};
"""


def mac_launcher():
    spec = importlib.util.spec_from_file_location('mac_launcher_5e', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_module():
    spec = importlib.util.spec_from_file_location('build_macos_5e', SRC / 'build-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheComposition(unittest.TestCase):
    def compose(self):
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        return launcher, launcher.compose_script(scripts, {'3': 'Clean'}, 300, {'HD2_X': ['irslot']}, {})

    def test_the_view_and_the_gate_replace_nam_macos(self):
        launcher, script = self.compose()
        self.assertEqual(launcher.VIEW_SCRIPTS, ('native_mac.js', 'target_binding.js', 'target_binding_macos.js',
                                                 'nam_view.js', 'nam_import.js', 'tone_macos.js', 'focus_view.js',
                                                 'pane_macos.js', 'dsp_meter.js', 'dsp_meter_macos.js',
                                                 'setlists.js', 'setlists_macos.js', 'chain_macos.js'))
        self.assertFalse((SRC / 'nam_macos.js').exists())
        self.assertNotIn('installNamMac', script)
        # (the .pyw's order: adapter, view, gate, the gate's api, TONE3000, then the view and the tone side)
        order = ['function createNamViewNativeMac(', 'function installNamView(', 'function installNamImport(',
                 'function installToneMac(', 'installNamImport(createNamImportApiMac());',
                 'namView = installNamView({"3": "Clean"}, 300, {"HD2_X": ["irslot"]}, {}, createNamViewNativeMac());',
                 'targetBinding = installTargetBindingMac(', 'toneView = installToneMac(toneNamFromView(namView), {}, targetBinding);',
                 'releaseStartupHold();', "send({type: 'ready'});"]
        places = [script.index(piece) for piece in order]
        self.assertEqual(places, sorted(places))
        # (DYLD_INSERT_LIBRARIES is unset before anything else runs, as before)
        self.assertTrue(script.startswith("new NativeFunction(Module.getGlobalExportByName('unsetenv')"))

    def test_the_tone_side_gets_its_own_previews(self):
        # (slice 2-2: the names of the previews this editor put in User IR 128, from Floor memory, as the .pyw passes
        # ownPreviews to tone_view.js)
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        script = launcher.compose_script(scripts, {}, 0, {}, {}, tone_options={'ownPreviews': ['Tone a1b2c3']})
        self.assertIn('toneView = installToneMac(toneNamFromView(namView), {"ownPreviews": ["Tone a1b2c3"]}, targetBinding);', script)
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('tone_options = floor.tone_options()', text)
        self.assertIn('tone_options=tone_options', text)

    def test_the_windows_adapter_and_window_system_are_not_in_it(self):
        _, script = self.compose()
        for name in ('createNamViewNativeWin()', 'createNamImportApiWin()', 'createToneViewNativesWin()'):
            self.assertNotIn(name + ';', script)
        self.assertNotIn('native_win.js', mac_launcher().VIEW_SCRIPTS)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_composed_script_parses_with_no_name_declared_twice(self):
        # Four files share one script's top level: a name both declare would stop the hooks loading in HX Edit.
        _, script = self.compose()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'composed.js'
            path.write_text(script, encoding='utf-8')
            result = subprocess.run([NODE, '--check', str(path)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_composed_script_installs_under_stand_ins(self):
        # Every name the four files read at install time exists on the Mac: Frida's globals are stand-ins (memory reads
        # zero, symbols resolve from the checked-in symbol list), so a Windows-only name would throw here.
        _, script = self.compose()
        names = [line.split(None, 1)[1] for line in FIXTURE.read_text(encoding='utf-8').splitlines()
                 if line and not line.startswith('#')]
        stand_ins = STAND_INS.replace('NAMES', json.dumps(names))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'composed.js'
            path.write_text(stand_ins + script + '\nconsole.log(JSON.stringify(log));\n', encoding='utf-8')
            result = subprocess.run([NODE, str(path)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        log = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(log[-1], {'type': 'ready'})
        self.assertGreater(sum(1 for entry in log if entry in ('attach', 'replace')), 20)
        self.assertFalse([entry for entry in log if isinstance(entry, dict) and entry.get('type') == 'error'])

    def test_the_build_ships_every_script_the_launcher_reads(self):
        launcher, build = mac_launcher(), build_module()
        for name in launcher.VIEW_SCRIPTS:
            self.assertIn(name, build.DATA_FILES)
        self.assertNotIn('nam_macos.js', build.DATA_FILES)
        for name in build.DATA_FILES:
            self.assertTrue((SRC / name).is_file(), name)

    def test_ir_parameters_come_from_the_mac_copys_resources(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("resources = editor.parents[1] / 'Resources'", text)
        self.assertIn('ir_parameters(resources)', text)


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheViewsMessages(unittest.TestCase):
    def test_records_keep_structure_only(self):
        launcher, lines = mac_launcher(), []
        payload = {'type': 'toneTrace', 'reason': 'import-batch', 'files': ['/Volumes/Work/a.nam'], 'name': 'Clean',
                   'path': '/x', 'file': '/y', 'text': 'Saved.', 'captures': 1}
        self.assertTrue(launcher.view_message(payload, lines.append))
        self.assertEqual(lines, [{'type': 'toneTrace', 'reason': 'import-batch', 'captures': 1}])
        for kind in ('versionRound', 'presetUsage', 'favoritesRemoved', 'slotVerificationEvent'):
            self.assertTrue(launcher.view_message({'type': kind}, lines.append), kind)

    def test_the_sidebar_width_is_saved(self):
        launcher, saved = mac_launcher(), []
        self.assertTrue(launcher.view_message({'type': 'sidebarWidth', 'width': 312}, None,
                                              lambda key, value: saved.append((key, value))))
        self.assertEqual(saved, [('sidebarWidth', 312)])
        # (a bad width is reported, never raised into Frida's message thread)
        self.assertTrue(launcher.view_message({'type': 'sidebarWidth', 'width': 'x'}, None, lambda *_: None))

    def test_floor_memory_and_the_slot_check_go_to_the_floor_host_and_the_rest_goes_on(self):
        # Slice 6-1: view_message no longer drops Floor memory; floor_host_macos.MacFloorHost takes it first.
        launcher, lines = mac_launcher(), []
        for kind in ('favoriteSlot', 'slotMemory', 'floorInventory', 'ready', 'convert', 'validateImport', 'stageTone',
                     'toneStart', 'importError'):
            self.assertFalse(launcher.view_message({'type': kind, 'name': 'Clean'}, lines.append), kind)
        self.assertEqual(lines, [])

    def test_the_launcher_runs_the_slot_check_with_its_host(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        run = text[text.index('def run_editor('):text.index('def last_firmware(')]
        # options and the slot check from the host, composed; the host attached before the script loads (its
        # messages may come at once), its watch started once the hooks are in, closed at the end
        self.assertIn('options = floor.view_options()', run)
        self.assertIn('floor.slot_check_config())', run)
        self.assertIn('options, slot_check, tone_options=tone_options,', run)
        self.assertLess(run.index('floor.attach(script, detached)'), run.index('script.load()'))
        self.assertLess(run.index('script.load()'), run.index('floor.start()'))
        self.assertLess(run.index("if not ready.wait(5) or errors:"), run.index('floor.start()'))
        self.assertIn('floor.close()', run[run.index('finally:'):])
        self.assertLess(run.index('floor.receive(payload)'), run.index('view_message(payload, record)'))

    def test_without_its_host_hx_edit_runs_as_before_and_says_so(self):
        launcher, lines, said = mac_launcher(), [], []
        launcher.notice = said.append
        import floor_host_macos
        original = floor_host_macos.MacFloorHost
        floor_host_macos.MacFloorHost = lambda *_a, **_k: (_ for _ in ()).throw(ValueError('catalog unreadable'))
        try:
            self.assertIsNone(launcher.floor_host(Path('/nonexistent'), lines.append))
        finally:
            floor_host_macos.MacFloorHost = original
        self.assertEqual(lines[0]['event'], 'floor-host-unavailable')
        self.assertTrue(said and 'catalog unreadable' in said[0])

    def test_the_mac_conversion_asks_no_mode_chooser(self):
        # Decision (5e): the lighter versions need the training tools on Apple Silicon (phase 4); until then the
        # gate's captures are converted as they are.
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("result = {'files': convert_batch(payload['files'], workspace, CONVERTER)}", text)
        self.assertNotIn('choose_and_train', text)


@unittest.skipUnless(NODE, 'node is not installed')
class TheToneBridge(unittest.TestCase):
    def run_bridge(self, body):
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('// HX Edit 3.82 arm64.')]
        script = r'''
class P { constructor(n) { this.n = n; } equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; } }
const NULL = new P(0);
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
const calls = [];
const view = new Proxy({}, {get: (_, name) => (...args) => { calls.push([name, ...args.map(a => a && a.slot || a)]);
  return name === 'slotEmpty' ? true : name === 'freeSlots' ? [1, 2] : 'answer'; }});
''' + bridge + r'''
const nam = toneNamFromView(view);
const result = {};
''' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_every_call_tone_macos_makes_is_answered(self):
        used = set(__import__('re').findall(r'\bnam\.(\w+)\(', TONE))
        result = self.run_bridge('result.members = Object.keys(nam);')
        self.assertEqual(used - set(result['members']), set())

    def test_release_ends_only_its_own_tone_import(self):
        result = self.run_bridge(r'''
const controller = new P(0x100), mine = {controller, slot: 128}, other = {controller, slot: 5};
toneImport = mine; namImportController = controller;
result.busy = nam.importBusy();
nam.release(other);
result.afterOther = [toneImport === mine, namImportController.n];
nam.release(mine);
result.afterMine = [toneImport, namImportController.n];
result.free = !nam.importBusy();
nam.release(mine);
''')
        self.assertTrue(result['busy'])                          # (128 is not offered while a TONE3000 import runs)
        self.assertEqual(result['afterOther'], [True, 0x100])
        self.assertEqual(result['afterMine'], [None, 0])
        self.assertTrue(result['free'])

    def test_a_refused_import_is_reported_not_waited_for(self):
        result = self.run_bridge(r'''
result.none = nam.importError({slot: 3});
result.refused = nam.importError({slot: 3, error: 'Select enough consecutive slots within User IR 1–128.'});
result.missing = nam.importError(null);
''')
        self.assertEqual(result, {'none': '', 'refused': 'Select enough consecutive slots within User IR 1–128.',
                                  'missing': ''})
        upload = TONE[TONE.index('async function upload('):TONE.index('async function apply(')]
        self.assertIn('const refused = nam.importError(transfer);', upload)
        self.assertIn('if (refused) throw new Error(refused);', upload)
        # (a confirmed import is released at once, so the view's slot check is not held up by it)
        self.assertIn('if (loaded) {\n      await main(() => {\n        nam.release(transfer);', upload)

    def test_the_view_does_the_work(self):
        result = self.run_bridge(r'''
const t = {slot: 7};
nam.modelSlot(); nam.freeSlots(); nam.importPreview('/a.wav', 7, true); nam.previewName(t); nam.playPreview(t);
nam.selectProfile(t); nam.stopPreview(); nam.previewSlotEmpty(t); nam.clearPreview(t); nam.registerProfile(t);
result.calls = calls;
''')
        self.assertEqual([call[0] for call in result['calls']],
                         ['modelSlot', 'freeSlots', 'importPreview', 'previewName', 'playPreview', 'selectProfile',
                          'stopPreview', 'previewSlotEmpty', 'clearPreview', 'registerProfile'])
        self.assertEqual(result['calls'][2], ['importPreview', '/a.wav', 7, True])


if __name__ == '__main__':
    unittest.main()
