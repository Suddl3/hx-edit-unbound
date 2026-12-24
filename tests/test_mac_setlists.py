"""Mac phase 3, slice 3-7b: the Workbench's setlists on the Mac (setlists_macos.js), the twin of setlists.js.

HX Edit 3.82 arm64's Presets list controller (HXPresetViewController) keeps the setlist chooser at +0x78, the setlist
its list shows at +0xa0, the Librarian worker at +0x518 and the device kind at +0x530; the chooser's items begin with
the setlist's name as Windows' do. Looking at another setlist, loading one of its presets and asking for the names are
the worker's own calls, by name (docs/MAC-PLAN.md, slice 3-7b's disassembly). The replays run the script against a
small model of HX Edit's memory, with setlists.js's pure part loaded first as the launcher loads it."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
MAC = (SRC / 'setlists_macos.js').read_text(encoding='utf-8') if (SRC / 'setlists_macos.js').exists() else ''
WIN = (SRC / 'setlists.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
HX_EDIT = Path('/Applications/Line6/HX Edit.app/Contents/MacOS/HX Edit')
PINNED = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'

# HX Edit as the script sees it: the controller (its vtable, chooser +0x78, shown +0xa0, worker +0x518, kind +0x530),
# the chooser's popup menu at +0x180 with its item array at +0xa0 (items +0x8, count +0x10), each item 0x158 bytes
# beginning with its name. The worker's calls and SetVal are recorded; macAttach keeps the hooks by address.
HARNESS = r'''
const mem = new DataView(new ArrayBuffer(1 << 18));
let top = 0x100;
class P {
  constructor(a) { this.a = a; }
  add(n) { return new P(this.a + Number(n)); }
  isNull() { return this.a === 0; }
  equals(o) { return !!o && o.a === this.a; }
  toString() { return '0x' + this.a.toString(16); }
  readU32() { return mem.getUint32(this.a, true); }
  readS32() { return mem.getInt32(this.a, true); }
  readPointer() { return new P(Number(mem.getBigUint64(this.a, true))); }
  readByteArray(n) { return mem.buffer.slice(this.a, this.a + n); }
  writeU32(v) { mem.setUint32(this.a, v >>> 0, true); return this; }
  writeS32(v) { mem.setInt32(this.a, v, true); return this; }
  writePointer(p) { mem.setBigUint64(this.a, BigInt(p.a), true); return this; }
  readText() { let s = ''; for (let i = this.a; mem.getUint8(i); i++) s += String.fromCharCode(mem.getUint8(i)); return s; }
  writeText(s) { for (let i = 0; i < s.length; i++) mem.setUint8(this.a + i, s.charCodeAt(i)); mem.setUint8(this.a + s.length, 0); return this; }
}
const alloc = n => { const p = new P(top); top += (n + 15) & ~15; return p; };
globalThis.NULL = new P(0);
globalThis.Process = {arch: 'arm64', pointerSize: 8};
globalThis.Memory = {alloc: n => alloc(n), allocUtf8String: s => alloc(s.length + 1).writeText(s)};
const sent = [], calls = [], hooks = {};
globalThis.send = message => sent.push(message);
globalThis.macAttach = (target, callbacks) => { (hooks[target.a] = hooks[target.a] || []).push(callbacks); return {detach() { hooks[target.a] = hooks[target.a].filter(c => c !== callbacks); }}; };
const named = {};
const symbols = {
  at: name => named[name] || (named[name] = alloc(16)),
  check: references => { checked.push(...references); },
};
const checked = [];
const SIGNATURES = {
  '__ZN22L6HelixLibrarianWorker21requestPresetInfoSetsEjjj': ['presetNames', 'void', ['pointer', 'uint', 'uint', 'uint']],
  '__ZN22L6HelixLibrarianWorker19requestSetlistNamesEjj': ['setlistNames', 'void', ['pointer', 'uint', 'uint']],
  '__ZN22L6HelixLibrarianWorker24loadEditBufferFromDeviceEjj': ['loadPreset', 'void', ['pointer', 'uint', 'uint']],
  '__ZN8XGWidget6SetValEibb': ['setVal', 'void', ['pointer', 'int', 'bool', 'bool']],
  '__ZN22L6HelixLibrarianWorker12renamePresetEjjRK8L6String': ['rename', 'void', ['pointer', 'uint', 'uint', 'pointer']],
  '__ZN8L6StringaSEPKc': ['assign', 'pointer', ['pointer', 'pointer']],
  '__ZN8L6StringD1Ev': ['destroy', 'void', ['pointer']],
};
// The String as HX Edit's L6String: vtable +0x0, rep +0x8 (here the rep is the text, so the call sees the name).
const stringTable = () => symbols.at('__ZTV8L6String+0x10');
const stringSeen = object => ({table: object.readPointer().equals(stringTable()), name: object.add(8).isNull() || object.add(8).readPointer().isNull() ? null : object.add(8).readPointer().readText()});
globalThis.NativeFunction = function (address, ret, args) {
  const name = Object.keys(named).find(key => named[key].equals(address));
  const known = SIGNATURES[name];
  if (!known) throw new Error('unexpected native ' + name);
  if (ret !== known[1] || JSON.stringify(args) !== JSON.stringify(known[2])) throw new Error('signature of ' + name + ': ' + ret + ' ' + args);
  return (self, ...rest) => {
    if (known[0] === 'assign') { calls.push(['assign', stringSeen(self).table, rest[0].readText()]); self.add(8).writePointer(rest[0]); return self; }
    if (known[0] === 'rename') { calls.push(['rename', self.a, Number(rest[0]), Number(rest[1]), stringSeen(rest[2])]); return; }
    if (known[0] === 'destroy') { calls.push(['destroy', stringSeen(self)]); self.add(8).writePointer(NULL); return; }
    calls.push([known[0], self.a, ...rest.map(Number)]);
  };
};
const table = symbols.at('__ZTV22HXPresetViewController+0x10');
const controller = alloc(0x538), worker = alloc(64), chooser = alloc(0x200), array = alloc(0x20);
controller.writePointer(table);
controller.add(0x518).writePointer(worker);
controller.add(0x530).writeU32(0x210000);
controller.add(0x78).writePointer(chooser);
chooser.add(0x180).add(0xa0).writePointer(array);
function fill(names) {
  const data = alloc(8 * Math.max(names.length, 1));
  names.forEach((name, i) => { const item = alloc(0x158); item.writeText(name); data.add(8 * i).writePointer(item); });
  array.add(0x8).writePointer(data);
  array.add(0x10).writeU32(names.length);
}
fill([]);
const EIGHT = ['Factory 1', 'Factory 2', 'User 1', 'User 2', 'User 3', 'Live', 'Studio', 'Spare'];
const construct = object => (hooks[symbols.at('__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget').a] || []).forEach(h => h.onEnter && h.onEnter([object]));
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
    start = 'const MAC_SETLIST_EVIDENCE = Object.freeze({'
    block = MAC[MAC.index(start):MAC.index('\n});\n', MAC.index(start))]
    groups = {}
    for name, sure, body in re.findall(r"^  (\w+): \{sure: '(\w+)', at: \[\n(.*?)\n  \]\},", block, re.M | re.S):
        groups[name] = (sure, re.findall(r"\['(__Z[^'+]+)(?:\+0x([0-9a-f]+))?', '([^']+)', '([0-9a-f]{8})'\]", body))
    return groups


@unittest.skipUnless(NODE, 'Node is required')
class TheReadings(unittest.TestCase):
    def test_the_names_are_the_choosers_through_windows_reading(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT); construct(controller);
controller.add(0xa0).writeS32(3);
console.log(JSON.stringify({names: setlists.names(), shown: setlists.shown(), word: setlists.explain(),
  ready: setlists.ready(), traced: sent}));''')
        self.assertEqual(out['names'], ['Factory 1', 'Factory 2', 'User 1', 'User 2', 'User 3', 'Live', 'Studio', 'Spare'])
        self.assertEqual(out['shown'], 3)
        self.assertEqual(out['word'], 'names: ok-8 (constructor); shown: shown-3')
        self.assertTrue(out['ready'])
        self.assertEqual(out['traced'], [{'type': 'toneTrace', 'reason': 'setlists', 'stage': 'controller', 'via': 'constructor'}])

    def test_nothing_before_hx_edit_makes_the_controller(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT);
console.log(JSON.stringify({names: setlists.names(), shown: setlists.shown(), word: setlists.explain(), ready: setlists.ready()}));''')
        self.assertEqual(out, {'names': None, 'shown': None, 'word': 'names: no-controller; shown: no-controller',
                               'ready': False})

    def test_an_object_that_is_no_longer_the_controller_is_left_alone(self):
        # (its vtable is checked at every use, as Windows: a controller taken down no longer has it)
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT); construct(controller); controller.writePointer(alloc(16));
let threw = null; try { setlists.look(1); } catch (error) { threw = error.message; }
console.log(JSON.stringify({names: setlists.names(), word: setlists.explain(), threw, calls}));''')
        self.assertIsNone(out['names'])
        self.assertTrue(out['word'].startswith('names: controller-vtable-differs (constructor)'), out['word'])
        self.assertEqual(out['threw'], "HX Edit's Presets list is not ready")
        self.assertEqual(out['calls'], [])

    def test_an_empty_chooser_and_a_name_it_cannot_hold_are_said(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
construct(controller); const empty = setlists.explain();
fill(['Ok', 'x'.repeat(40)]); const long = setlists.explain();
console.log(JSON.stringify({empty, long, names: setlists.names()}));''')
        self.assertEqual(out['empty'], 'names: chooser-empty (constructor); shown: shown-0')
        self.assertTrue(out['long'].startswith('names: item-1-refused (count 2)'), out['long'])
        self.assertIsNone(out['names'])

    def test_a_new_controller_replaces_the_old_one(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
construct(controller); construct(controller); construct(alloc(0x538));
console.log(JSON.stringify(sent.filter(m => m.stage === 'controller').length));''')
        self.assertEqual(out, 2)


@unittest.skipUnless(NODE, 'Node is required')
class TheCalls(unittest.TestCase):
    def test_a_look_is_hx_edits_own_chooser_change_and_only_shows_it(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT); construct(controller);
const asked = setlists.look(5);
console.log(JSON.stringify({asked, shown: controller.add(0xa0).readS32(), calls, worker: worker.a, chooser: chooser.a}));''')
        self.assertTrue(out['asked'])
        self.assertEqual(out['shown'], 5)
        self.assertEqual(out['calls'], [['presetNames', out['worker'], 5, 0, 0x7f], ['setVal', out['chooser'], 5, 1, 0]])

    def test_a_device_with_fewer_presets_is_asked_for_those(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(['One', 'Two']); construct(controller); controller.add(0x530).writeU32(0x210006);
setlists.look(1);
console.log(JSON.stringify(calls[0]));''')
        self.assertEqual(out[2:], [1, 0, 0x7d])

    def test_a_look_at_the_shown_setlist_asks_nothing_and_an_unlisted_one_is_refused(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT); construct(controller);
const same = setlists.look(0);
const refused = [8, -1, 1.5, '2'].map(index => { try { setlists.look(index); return null; } catch (error) { return error.message; } });
console.log(JSON.stringify({same, refused, calls}));''')
        self.assertFalse(out['same'])
        self.assertEqual(out['refused'], ['no such setlist'] * 4)
        self.assertEqual(out['calls'], [])

    def test_a_load_is_the_lists_double_click_on_the_setlist_it_shows(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT); construct(controller); controller.add(0xa0).writeS32(2);
setlists.load(2, 17);
const refused = [[3, 17], [2, 128], [2, -1]].map(([s, n]) => { try { setlists.load(s, n); return null; } catch (error) { return error.message; } });
console.log(JSON.stringify({calls, refused, worker: worker.a}));''')
        self.assertEqual(out['calls'], [['loadPreset', out['worker'], 2, 17]])
        self.assertEqual(out['refused'], ["HX Edit's list shows another setlist", 'no such preset', 'no such preset'])

    def test_an_empty_chooser_is_filled_as_hx_edit_fills_it_a_few_times_at_most(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
construct(controller);
const answers = [setlists.askNames(1000), setlists.askNames(5000), setlists.askNames(11000), setlists.askNames(21000),
  setlists.askNames(31000)];
console.log(JSON.stringify({answers, calls, worker: worker.a}));''')
        self.assertEqual(out['answers'], [True, False, True, True, False])
        self.assertEqual(out['calls'], [['setlistNames', out['worker'], 0, 7]] * 3)

    def test_a_single_setlist_device_is_asked_for_its_one(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
construct(controller); controller.add(0x530).writeU32(0x21000b);
setlists.askNames(1000);
fill(['Only']); const filled = setlists.askNames(20000);
console.log(JSON.stringify({calls, filled}));''')
        self.assertEqual(out['calls'][0][2:], [0, 0])
        self.assertFalse(out['filled'])

    def test_a_rename_is_the_inline_boxs_own_worker_call_with_a_string_made_and_dropped(self):
        # (OnWidgetNotify cbl!: an L6String on the stack (vtable, null rep, operator=), the worker's renamePreset(setlist,
        # row, &string), the String dropped after; slice 4-16)
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT); construct(controller);
const canRename = setlists.canRename();
const done = setlists.renamePreset(2, 5, 'Clean Verb');
console.log(JSON.stringify({canRename, done, calls, worker: worker.a}));''')
        self.assertTrue(out['canRename'])
        self.assertTrue(out['done'])
        self.assertEqual(out['calls'], [
            ['assign', True, 'Clean Verb'],
            ['rename', out['worker'], 2, 5, {'table': True, 'name': 'Clean Verb'}],
            ['destroy', {'table': True, 'name': 'Clean Verb'}]])

    def test_a_rename_needs_the_controller_and_a_name_the_floor_keeps(self):
        out = run_js(r'''
const setlists = installSetlistsMac(symbols);
fill(EIGHT);
const attempt = f => { try { f(); return 'ok'; } catch (error) { return error.message; } };
const before = {canRename: setlists.canRename(), rename: attempt(() => setlists.renamePreset(0, 0, 'Name'))};
construct(controller);
const refused = [[8, 0, 'Name'], [-1, 0, 'Name'], [0, 128, 'Name'], [0, -1, 'Name'], [1.5, 0, 'Name'], [0, 0, ''],
  [0, 0, 'Seventeen chars!!'], [0, 0, 'Caf\u00e9'], [0, 0, 'tab\there'], [0, 0, null]].map(a => attempt(() => setlists.renamePreset(...a)));
const sixteen = attempt(() => setlists.renamePreset(7, 127, 'Sixteen chars!!!'));
controller.writePointer(NULL);
const gone = {canRename: setlists.canRename(), rename: attempt(() => setlists.renamePreset(0, 0, 'Name'))};
console.log(JSON.stringify({before, refused, sixteen, gone, calls}));''')
        self.assertEqual(out['before'], {'canRename': False, 'rename': "HX Edit's Presets list is not ready"})
        self.assertEqual(out['refused'], ['no such preset'] * 5 + ['not a name the Floor keeps'] * 5)
        self.assertEqual(out['sixteen'], 'ok')
        self.assertEqual(out['gone'], {'canRename': False, 'rename': "HX Edit's Presets list is not ready"})
        self.assertEqual([call[0] for call in out['calls']], ['assign', 'rename', 'destroy'])
        self.assertEqual(out['calls'][1][2:4], [7, 127])

    def test_it_needs_hx_edit_arm64_and_checks_its_names_first(self):
        out = run_js(r'''
installSetlistsMac(symbols); const names = checked.slice();
Process.arch = 'ia32'; let threw = null; try { installSetlistsMac(symbols); } catch (error) { threw = error.message; }
console.log(JSON.stringify({names, threw}));''')
        self.assertEqual(set(out['names']), {
            '__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget', '__ZTV22HXPresetViewController+0x10',
            '__ZN22L6HelixLibrarianWorker21requestPresetInfoSetsEjjj', '__ZN22L6HelixLibrarianWorker19requestSetlistNamesEjj',
            '__ZN22L6HelixLibrarianWorker24loadEditBufferFromDeviceEjj', '__ZN8XGWidget6SetValEibb',
            '__ZN22L6HelixLibrarianWorker12renamePresetEjjRK8L6String', '__ZTV8L6String+0x10', '__ZN8L6StringaSEPKc',
            '__ZN8L6StringD1Ev'})
        self.assertEqual(out['threw'], 'Setlists on the Mac require HX Edit arm64')


class TheScript(unittest.TestCase):
    def test_it_reuses_windows_pure_parts_and_rules(self):
        for name in ('function setlistRead', 'function setlistText', 'SETLIST_DEVICE_LAST =', 'SETLIST_DEVICE_COUNT =',
                     'SETLIST_ASKS =', 'Interceptor', 'method(0x', 'makeString('):
            self.assertNotIn(name, MAC)
        for name in ('setlistRead(', 'setlistText(', 'setlistHex(', 'SETLIST_DEVICE_LAST[', 'SETLIST_DEVICE_COUNT[',
                     'SETLIST_ASKS', 'SETLIST_ASK_MS', 'macAttach('):
            self.assertIn(name, MAC)

    @unittest.skipUnless(NODE, 'Node is required')
    def test_windows_device_rules_are_the_macs(self):
        # (OnWidgetNotify +0x480..+0x494: last preset 0x7d for kind 0x210006, else 0x7f; syncContentsToDevice
        # +0x70..+0x94: last setlist 0 for 0x210005, 0x210006, 0x21000b, else 7)
        code = WIN + r'''
const kinds = [0x210000, 0x210001, 0x210005, 0x210006, 0x210007, 0x21000b, 0x210100];
console.log(JSON.stringify(kinds.map(k => [(SETLIST_DEVICE_LAST[k] ?? 0x7f), (SETLIST_DEVICE_COUNT[k] ?? 8) - 1])));'''
        result = subprocess.run([NODE], input=code, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [[0x7f, 7], [0x7f, 7], [0x7f, 0], [0x7d, 0], [0x7f, 7], [0x7f, 0],
                                                     [0x7f, 7]])


class TheEvidence(unittest.TestCase):
    def test_each_group_is_disassembly_and_names_hx_edits_symbols(self):
        groups = evidence()
        self.assertEqual(set(groups), {'controller', 'look', 'load', 'names', 'items', 'show', 'rename'})
        table = symbols()
        for name, (sure, rows) in groups.items():
            self.assertEqual(sure, 'disassembly', name)
            self.assertTrue(rows, name)
            for symbol, _, _, _ in rows:
                self.assertIn(symbol, table, name)

    def test_the_symbols_the_script_uses_are_in_the_fixture(self):
        table = symbols()
        for reference in re.findall(r"'(__Z[A-Za-z0-9_]+)(?:\+0x[0-9a-f]+)?'", MAC):
            self.assertIn(reference, table)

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
        self.assertIn('controller: {chooser: 0x78, shown: 0xa0, worker: 0x518, kind: 0x530}', MAC)
        self.assertIn('chooser: {menu: 0x180}', MAC)
        self.assertIn('menu: {items: 0xa0}', MAC)
        self.assertIn('items: {data: 0x8, count: 0x10, stride: 8}', MAC)
        self.assertIn('item: {bytes: 0x100}', MAC)
        self.assertIn('string: {size: 16, rep: 0x8}', MAC)


def launcher():
    spec = importlib.util.spec_from_file_location('mac_launcher_37b', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheLauncher(unittest.TestCase):
    FOCUS = {'focusParameters': {}, 'focusNamEngines': [], 'focusWriteNotify': True, 'focusLoads': {}}

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_windows_pure_part_then_the_macs_and_the_workbench_gets_it(self):
        module = launcher()
        self.assertEqual(module.VIEW_SCRIPTS[-3:-1], ('setlists.js', 'setlists_macos.js'))
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in module.VIEW_SCRIPTS]
        script = module.compose_script(scripts, {}, 0, {}, {}, focus_options=self.FOCUS)
        install = ("try { setlists = installSetlistsMac(); } catch (error) { "
                   "send({type: 'toneTrace', reason: 'setlists', stage: 'unavailable', error: String(error.message)}); }")
        self.assertIn(install, script)
        self.assertIn('let namView, targetBinding = null, toneView = null, setlists = null;', script)
        focus = '{targetBinding, namView: focusNamViewMac(namView), toneView, setlists}, createFocusViewNativeMac());'
        self.assertIn(focus, script)
        self.assertLess(script.index('function setlistRead('), script.index('function installSetlistsMac('))
        self.assertLess(script.index('toneView = installToneMac('), script.index(install))
        self.assertLess(script.index(install), script.index(focus))
        self.assertLess(script.index(focus), script.index('releaseStartupHold();'))
        self.assertNotIn('= installSetlists(', script)          # (Windows' x86 install never runs here)

    def test_the_build_ships_both(self):
        spec = importlib.util.spec_from_file_location('build_macos_37b', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        self.assertIn('setlists.js', build.DATA_FILES)
        self.assertIn('setlists_macos.js', build.DATA_FILES)


class TheRoute(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(SRC))
        sys.path.insert(0, str(ROOT / 'tests'))
        import workbench_macos
        from test_workbench_macos import FakeView
        self.module = workbench_macos
        self.posted = []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=lambda *_: None,
                                                  load_settings=dict, save_setting=lambda *_: None)

    def test_a_setlist_is_checked_as_on_windows_and_posted(self):
        self.assertNotIn('setlist', self.module.NOT_ON_MAC)
        self.assertEqual(self.module.CHECKS['setlist'], 'checked_look')
        self.assertNotIn('look', self.module.NOT_ON_MAC)               # (Floor look's own choices: slice 4-8b1)
        self.layouts.menu('workbench')
        self.layouts.workbench_action('setlist', {'setlist': 2})
        self.layouts.workbench_action('setlist', 'bad')
        self.assertEqual([p for k, p in self.posted if k == 'focusCommand'],
                         [{'action': 'look', 'value': {'setlist': 2}}])
        self.assertEqual([c for c in self.workbench.calls if c[0] == 'notice'], [])

    def test_checked_look_takes_only_a_setlist_hx_edits_chooser_lists(self):
        import focus_view
        view = types.SimpleNamespace(state={'setlists': {'names': ['A', 'B', 'C'], 'shown': 0}})
        look = lambda value: focus_view.FocusView.checked_look(view, value)
        self.assertEqual(look({'setlist': 2}), {'action': 'look', 'setlist': 2})
        self.assertEqual([look(v) for v in ({'setlist': 3}, {'setlist': -1}, {'setlist': True}, 2, {})], [None] * 5)


if __name__ == '__main__':
    unittest.main()
