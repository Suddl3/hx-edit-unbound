"""Mac phase 3, slice 3-7a: the DSP meter on the Mac (dsp_meter_macos.js), the twin of dsp_meter.js.

HX Edit 3.82 arm64's HelixEditorService::getDspLoad(int, float*) asks the connected device for its DSP load (request
6/0x17) as Windows' 0x495f90 does; the meter calls it only while the edit buffer's preset is for that device (the rule
HelixEditBufferContext::getDspLoad applies before asking it), and shows the Floor's own figures or nothing
(docs/MAC-PLAN.md, slice 3-7a's disassembly). The replays run the script against a small model of HX Edit's memory."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
MAC = (SRC / 'dsp_meter_macos.js').read_text(encoding='utf-8') if (SRC / 'dsp_meter_macos.js').exists() else ''
WIN = (SRC / 'dsp_meter.js').read_text(encoding='utf-8')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
HX_EDIT = Path('/Applications/Line6/HX Edit.app/Contents/MacOS/HX Edit')
PINNED = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'

# HX Edit as the meter sees it: an editor (its vtable), its context (+0x228), the context's preset (+0x60, its target
# device at +0xc), device (+0x790) and service (+0x780); getDspLoad(service, dsp, out) answering from `answers`.
HARNESS = r'''
const mem = new DataView(new ArrayBuffer(1 << 16));
let top = 0x100;
class P {
  constructor(a) { this.a = a; }
  add(n) { return new P(this.a + Number(n)); }
  isNull() { return this.a === 0; }
  equals(o) { return !!o && o.a === this.a; }
  readU32() { return mem.getUint32(this.a, true); }
  readFloat() { return mem.getFloat32(this.a, true); }
  readPointer() { return new P(Number(mem.getBigUint64(this.a, true))); }
  writeU32(v) { mem.setUint32(this.a, v >>> 0, true); return this; }
  writeFloat(v) { mem.setFloat32(this.a, v, true); return this; }
  writePointer(p) { mem.setBigUint64(this.a, BigInt(p.a), true); return this; }
}
const alloc = n => { const p = new P(top); top += (n + 15) & ~15; return p; };
globalThis.NULL = new P(0);
globalThis.Memory = {alloc};
const sent = [], calls = [];
globalThis.send = message => sent.push(message);
const timers = [];
globalThis.setInterval = (fn, ms) => { timers.push({fn, ms, on: true}); return timers.length - 1; };
globalThis.clearInterval = id => { timers[id].on = false; };
const table = alloc(16), loadEntry = alloc(16);
let answers = {0: [0, 72.4], 1: [0, 15]}, throwing = false;
globalThis.NativeFunction = function (address, ret, args) {
  if (!address.equals(loadEntry)) throw new Error('unexpected native');
  if (ret !== 'int' || JSON.stringify(args) !== '["pointer","int","pointer"]') throw new Error('signature ' + ret + args);
  return (service, dsp, out) => {
    if (throwing) throw new Error('access violation');
    calls.push([service.a, dsp]);
    const [code, value] = answers[dsp];
    out.writeFloat(value);
    return code;
  };
};
const symbols = {at: name => ({'__ZN18HelixEditorService10getDspLoadEiPf': loadEntry,
                               '__ZTV20HelixEditorLibrarian+0x10': table})[name] || (() => { throw new Error(name); })()};
const editor = alloc(16), context = alloc(0x800), service = alloc(64);
editor.writePointer(table);
editor.add(0x228).writePointer(context);
context.add(0x780).writePointer(service);
const device = (kind, target = kind) => { context.add(0x790).writeU32(kind); context.add(0x60 + 0xc).writeU32(target); };
device(0x210006);
let editorNow = editor;
'''


def run_js(body):
    code = WIN + '\n' + MAC + '\n' + HARNESS + '\n' + body
    result = subprocess.run([NODE], input=code, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout.strip().splitlines()[-1])


def symbols():
    table = {}
    for line in FIXTURE.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            offset, name = line.split(None, 1)
            table[name] = int(offset, 16)
    return table


def evidence():
    start = 'const MAC_DSP_METER_EVIDENCE = Object.freeze({'
    block = MAC[MAC.index(start):MAC.index('\n});\n', MAC.index(start))]
    groups = {}
    for name, sure, body in re.findall(r"^  (\w+): \{sure: '(\w+)', at: \[\n(.*?)\n  \]\},", block, re.M | re.S):
        groups[name] = (sure, re.findall(r"\['(__Z[^'+]+)(?:\+0x([0-9a-f]+))?', '([^']+)', '([0-9a-f]{8})'\]", body))
    return groups


@unittest.skipUnless(NODE, 'Node is required')
class TheMeter(unittest.TestCase):
    def test_the_floors_figures_become_windows_views(self):
        out = run_js(r'''
const meter = installDspMeterMac({}, () => editorNow, symbols);
timers[0].fn();
console.log(JSON.stringify({sent, calls, now: dspLoadsNow, ms: timers[0].ms}));''')
        self.assertEqual(out['ms'], 2000)
        self.assertEqual(out['calls'], [[out['calls'][0][0], 0], [out['calls'][0][0], 1]])
        views = [{'load': 72.4, 'used': 57.4, 'budget': 75, 'level': 'yellow'},
                 {'load': 15, 'used': 0, 'budget': 75, 'level': 'green'}]
        self.assertEqual(out['sent'], [{'type': 'dspLoad', 'dsp': views}])
        self.assertEqual(out['now'], views)

    def test_the_same_figures_are_sent_once(self):
        out = run_js(r'''
installDspMeterMac({pollMs: 500}, () => editorNow, symbols);
timers[0].fn(); timers[0].fn(); answers[1] = [0, 30]; timers[0].fn();
console.log(JSON.stringify({sent: sent.length, ms: timers[0].ms}));''')
        self.assertEqual(out, {'sent': 2, 'ms': 500})

    def test_only_while_the_edit_buffer_is_for_the_connected_device(self):
        # (HX Edit's own rule before it asks: the preset's target is the context's device, and that is not 0x210100;
        # otherwise HX Edit answers its offline estimate, which the meter never shows)
        out = run_js(r'''
installDspMeterMac({}, () => editorNow, symbols);
const seen = [];
for (const [kind, target] of [[0x210100, 0x210100], [0x210006, 0x210005], [0x210006, 0x210006]]) {
  device(kind, target); calls.length = 0; timers[0].fn(); seen.push([calls.length, dspLoadsNow]);
}
context.add(0x780).writePointer(NULL); calls.length = 0; timers[0].fn(); seen.push([calls.length, dspLoadsNow]);
console.log(JSON.stringify(seen));''')
        self.assertEqual(out[0], [0, [None, None]])
        self.assertEqual(out[1], [0, [None, None]])
        self.assertEqual(out[2][0], 2)
        self.assertEqual(out[3], [0, [None, None]])

    def test_an_error_or_no_figure_shows_nothing_for_that_dsp(self):
        out = run_js(r'''
installDspMeterMac({}, () => editorNow, symbols);
answers = {0: [-0x200f, 0], 1: [0, -1]}; timers[0].fn(); const a = dspLoadsNow;
answers = {0: [0, 0], 1: [0, 40]}; timers[0].fn(); const b = dspLoadsNow;
console.log(JSON.stringify({a, b}));''')
        self.assertEqual(out['a'], [None, None])
        self.assertEqual(out['b'], [None, {'load': 40, 'used': 25, 'budget': 75, 'level': 'green'}])

    def test_no_editor_or_another_kind_of_object_is_never_called(self):
        out = run_js(r'''
installDspMeterMac({}, () => editorNow, symbols);
const seen = [];
editorNow = null; timers[0].fn(); seen.push([calls.length, dspLoadsNow]);
editorNow = alloc(16); timers[0].fn(); seen.push([calls.length, dspLoadsNow]);
editorNow = editor; editor.add(0x228).writePointer(NULL); timers[0].fn(); seen.push([calls.length, dspLoadsNow]);
console.log(JSON.stringify(seen));''')
        self.assertEqual(out, [[0, [None, None]]] * 3)

    def test_a_read_that_keeps_failing_is_said_once(self):
        out = run_js(r'''
installDspMeterMac({}, () => editorNow, symbols);
throwing = true; for (let i = 0; i < 5; i++) timers[0].fn();
console.log(JSON.stringify(sent.filter(m => m.type === 'dspMeter')));''')
        self.assertEqual(out, [{'type': 'dspMeter', 'event': 'read-failed', 'error': 'access violation'}])

    def test_dispose_stops_the_polling(self):
        out = run_js(r'''
const meter = installDspMeterMac({}, () => editorNow, symbols); meter.dispose();
console.log(JSON.stringify(timers[0].on));''')
        self.assertFalse(out)

    def test_it_reuses_windows_views_and_budget(self):
        self.assertNotIn('function dspMeterView', MAC)
        self.assertNotIn('let dspLoadsNow', MAC)
        self.assertIn('dspLoadsNow = views;', MAC)
        self.assertNotIn('Interceptor', MAC)        # (no hook: the editor comes from the model controller)
        self.assertNotIn('hx_nam_dispatch', MAC)    # (Frida's thread, as Windows: the request is synchronous)


class TheEvidence(unittest.TestCase):
    def test_each_group_is_disassembly_and_names_hx_edits_symbols(self):
        groups = evidence()
        self.assertEqual(set(groups), {'serviceLoad', 'liveRule', 'contextFields'})
        table = symbols()
        for name, (sure, rows) in groups.items():
            self.assertEqual(sure, 'disassembly', name)
            self.assertTrue(rows, name)
            for symbol, _, _, _ in rows:
                self.assertIn(symbol, table, name)

    @unittest.skipUnless(HX_EDIT.exists(), 'HX Edit 3.82 for Mac is not installed')
    def test_the_instructions_are_in_the_installed_hx_edit(self):
        data = HX_EDIT.read_bytes()
        if hashlib.sha256(data).hexdigest() != PINNED:
            self.skipTest('the installed HX Edit is not the pinned 3.82 build')
        (count,) = struct.unpack('>I', data[4:8])
        slices = [struct.unpack('>5I', data[8 + 20 * i:28 + 20 * i]) for i in range(count)]
        arm64 = next(offset for cpu, _, offset, _, _ in slices if cpu == 0x0100000c)
        table = symbols()
        for name, (_, rows) in evidence().items():
            for symbol, offset, text, word in rows:
                at = arm64 + table[symbol] + int(offset or '0', 16)
                self.assertEqual(data[at:at + 4].hex(), bytes.fromhex(word)[::-1].hex(), (name, symbol, text))

    def test_the_layout_matches_its_evidence(self):
        self.assertIn('editor: {context: 0x228}', MAC)
        self.assertIn('context: {preset: 0x60, service: 0x780, device: 0x790}', MAC)
        self.assertIn('preset: {target: 0xc}', MAC)


class TheLauncher(unittest.TestCase):
    def launcher(self):
        spec = importlib.util.spec_from_file_location('mac_launcher_37a', SRC / 'start-hx-edit-nam-macos.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_meter_is_loaded_after_windows_pure_part_and_is_optional(self):
        launcher = self.launcher()
        self.assertEqual(launcher.VIEW_SCRIPTS[-5:-3], ('dsp_meter.js', 'dsp_meter_macos.js'))   # (then setlists, 3-7b)
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        script = launcher.compose_script(scripts, {}, 0, {}, {})
        install = ("try { installDspMeterMac({}, () => toneView.editor()); } catch (error) { "
                   "send({type: 'dspMeter', event: 'unavailable', error: String(error.message)}); }")
        self.assertIn(install, script)
        self.assertLess(script.index('function dspMeterView('), script.index('function installDspMeterMac('))
        self.assertLess(script.index('toneView = installToneMac('), script.index(install))
        self.assertLess(script.index(install), script.index('releaseStartupHold();'))
        self.assertIn('dspMeter', launcher.TRACED)

    def test_the_build_ships_both(self):
        spec = importlib.util.spec_from_file_location('build_macos_37a', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        self.assertIn('dsp_meter.js', build.DATA_FILES)
        self.assertIn('dsp_meter_macos.js', build.DATA_FILES)

    def test_tone_view_gives_the_selected_controllers_editor(self):
        self.assertIn('editor: () => toneEditor(selectedController, editorOf),', TONE)

    @unittest.skipUnless(NODE, 'Node is required')
    def test_tone_editor_is_null_without_a_controller(self):
        start = TONE.index('function toneEditor(')
        code = TONE[start:TONE.index('\n}\n', start) + 3] + r'''
const c = {isNull: () => false};
console.log(JSON.stringify([toneEditor(c, x => 'e' + (x === c)), toneEditor(null, null), toneEditor({isNull: () => true}, null),
  toneEditor(c, () => { throw new Error('gone'); })]));'''
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ['etrue', None, None, None])


class TheRoute(unittest.TestCase):
    def test_the_figures_reach_the_workbench_through_the_layouts(self):
        import sys
        sys.path.insert(0, str(SRC))
        import workbench_macos

        class View:
            def __init__(self):
                self.got = []

            def receive(self, payload):
                self.got.append(payload)
                return payload.get('type') == 'dspLoad'

        bench, focus = View(), View()
        layouts = workbench_macos.MacLayouts(lambda *_: None, bench, focus, trace=lambda *_: None,
                                             load_settings=dict, save_setting=lambda *_: None)
        payload = {'type': 'dspLoad', 'dsp': [None, None]}
        self.assertTrue(layouts.receive(payload))
        self.assertEqual(bench.got, [payload])
        self.assertEqual(focus.got, [payload])


if __name__ == '__main__':
    unittest.main()
