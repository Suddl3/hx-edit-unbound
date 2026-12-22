"""Slice 3-4 (docs/MAC-PLAN.md): the Workbench script (focus_view.js) reads HX Edit only through its platform's adapter.
native_win.js createFocusViewNativeWin holds Windows' reads as focus_view.js had them (the same addresses, guard,
offsets and hook), native_mac.js createFocusViewNativeMac the Mac's. These tests keep the split honest:
- installFocusView names no address, offset, Process, Interceptor, NativeFunction or memory read, and installs under a
  stand-in adapter with none of Frida's globals defined;
- the Windows adapter reads what focus_view.js read before the move (commit 9b3843d), on fake x86 memory;
- the Mac adapter reads the Mac's offsets (the undo index +0x3fc, the ring's size +0x3f8, the widget's data +0x68) and
  hooks the model selector's handleEdLibNotification by name, on fake arm64 memory."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
FOCUS = (SRC / 'focus_view.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
INSTALL = FOCUS[FOCUS.index('function installFocusView('):]
NODE = shutil.which('node')

# Fake memory: a sparse byte map; pointers are numbers. pointerSize 4 (x86) or 8 (arm64).
MEMORY = r'''
const bytes = new Map();
let pointerSize = 4, next = 0x50000;
class P {
  constructor(n) { this.n = Number(n); }
  add(k) { return new P(this.n + Number(k)); }
  sub(k) { return new P(this.n - (k instanceof P ? k.n : Number(k))); }
  isNull() { return this.n === 0; }
  equals(o) { return !!o && o.n === this.n; }
  toString() { return '0x' + this.n.toString(16); }
  toInt32() { return this.n | 0; }
  readU8() { return bytes.get(this.n) || 0; }
  readU32() { let v = 0; for (let i = 3; i >= 0; i--) v = v * 256 + (bytes.get(this.n + i) || 0); return v; }
  readS32() { return this.readU32() | 0; }
  writeU32(v) { v >>>= 0; for (let i = 0; i < 4; i++) { bytes.set(this.n + i, v & 255); v >>>= 8; } return this; }
  writeS32(v) { return this.writeU32(v >>> 0); }
  readPointer() { const low = this.readU32(); return new P(pointerSize === 8 ? low + this.add(4).readU32() * 2 ** 32 : low); }
  writePointer(p) { this.writeU32(p.n % 2 ** 32); if (pointerSize === 8) this.add(4).writeU32(Math.floor(p.n / 2 ** 32)); return this; }
  readByteArray(length) { return new Uint8Array(Array.from({length}, (_, i) => bytes.get(this.n + i) || 0)).buffer; }
  writeUtf8String(s) { [...Buffer.from(s + '\0')].forEach((b, i) => bytes.set(this.n + i, b)); return this; }
  readUtf8String() { const out = []; for (let i = 0; bytes.get(this.n + i); i++) out.push(bytes.get(this.n + i)); return Buffer.from(out).toString(); }
}
const alloc = size => { const p = new P(next); next += Math.max(16, size + 15) & ~15; return p; };
globalThis.ptr = n => new P(n); globalThis.NULL = new P(0);
globalThis.Memory = {alloc};
const calls = [], hooks = [];
globalThis.NativeFunction = function (address, result, args, abi) {
  const at = address.n;
  return (...a) => { calls.push({at, abi: abi || null, args: a.map(x => x instanceof P ? x.n : x)}); return (impl[at] || (() => 0))(...a); };
};
const impl = {};
globalThis.Interceptor = {attach(target, handlers) { const hook = {at: target.n, handlers, detached: false, detach() { this.detached = true; }}; hooks.push(hook); return hook; }};
'''


def node(prelude, body):
    run = subprocess.run([NODE], input=MEMORY + prelude + '\n' + body, capture_output=True, text=True, timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout.strip().splitlines()[-1])


class TheScriptNamesNoAddress(unittest.TestCase):
    def code(self):
        # the code alone: comments and strings left out
        return re.sub(r"//[^\n]*|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`", '', INSTALL)

    def test_install_takes_the_adapter_windows_by_default(self):
        self.assertIn('function installFocusView(options, parts, native = createFocusViewNativeWin()) {', FOCUS)

    def test_no_address_offset_or_frida_call_in_install(self):
        code = self.code()
        for word in ('Process.', 'Interceptor.', 'NativeFunction', 'Memory.', 'base.', '.readPointer', '.readS32',
                     '.readU32', '.readUtf8String', '.readByteArray'):
            self.assertNotIn(word, code, word)
        self.assertIsNone(re.search(r'\.add\(0x', code))
        # the four-letter view ids stay (sfvc, edvw, main): they are what HX Edit names its views, not addresses
        self.assertEqual(sorted(set(re.findall(r'\b0x[0-9a-f]{5,}\b', code))), ['0x65647677', '0x6d61696e', '0x73667663'])

    def test_the_windows_research_probe_and_guard_left_the_script(self):
        for name in ('function focusChainProbe(', 'focusViewGuards'):
            self.assertNotIn(name, FOCUS)
            self.assertIn(name, WIN)
        self.assertIn('function focusViewGuardsWin() {', WIN)
        self.assertIsNone(re.search(r'^(?:const|let|var) ', WIN, re.M))         # (functions only: replays load it twice)

    def test_every_read_goes_through_the_adapter(self):
        for use in ('native.undoIndex(editor)', 'native.undoSize(editor)', 'native.widgetBox(', 'native.widgetId(',
                    'native.widgetParent(', 'native.onNotification({', 'native.chainProbe()'):
            self.assertIn(use, INSTALL, use)

    @unittest.skipUnless(NODE, 'Node is required')
    def test_it_installs_under_a_stand_in_with_no_frida_globals(self):
        script = r'''
const vm = require('node:vm');
const seen = [];
const native = {
  platform: 'test',
  undoIndex: () => 3, undoSize: () => 33, widgetId: () => null, widgetParent: () => null, widgetBox: () => null,
  onNotification(callbacks) { seen.push('hook'); this.callbacks = callbacks; return {detach() { seen.push('detach'); }}; },
  chainProbe() { seen.push('probe'); },
};
const context = vm.createContext({send: m => seen.push(m.stage || m.type), recv: () => {}, setInterval: () => 1,
  clearInterval: () => {}, setTimeout: () => 1, clearTimeout: () => {}, Date, JSON, Math, Object, Array, Number, String,
  Set, Map, Error, RegExp, NULL: {isNull: () => true}, native});
vm.runInContext(SOURCE + '\nthis.view = installFocusView({chainProbe: true}, {targetBinding: {}, namView: {}, toneView: {}}, native);', context);
native.callbacks.onEnter(() => 'EditBuffer_ParamChanged');
context.view.dispose();
console.log(JSON.stringify({seen, frida: ['Process', 'Interceptor', 'NativeFunction', 'Memory'].filter(n => n in context)}));
'''.replace('SOURCE', json.dumps(FOCUS))
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertEqual(out['frida'], [])
        self.assertEqual(out['seen'][:2], ['probe', 'hook'])
        self.assertIn('detach', out['seen'])


@unittest.skipUnless(NODE, 'Node is required')
class TheWindowsReadsAreTheOnesTheScriptMade(unittest.TestCase):
    PRELUDE = WIN + r'''
const base = new P(0x400000);
globalThis.Process = {arch: 'ia32', pointerSize: 4, mainModule: {base}};
const guard = focusViewGuardsWin()['3b7e00'];
for (let i = 0; i < guard.length / 2; i++) bytes.set(base.n + 0x3b7e00 + i, parseInt(guard.slice(2 * i, 2 * i + 2), 16));
'''

    def test_the_platform_and_its_byte_guard(self):
        out = node(self.PRELUDE, r'''
const attempt = f => { try { f(); return 'ok'; } catch (e) { return e.message; } };
const result = {ok: attempt(() => createFocusViewNativeWin())};
Process.arch = 'x64'; result.arch = attempt(() => createFocusViewNativeWin()); Process.arch = 'ia32';
Process.pointerSize = 8; result.size = attempt(() => createFocusViewNativeWin()); Process.pointerSize = 4;
bytes.set(base.n + 0x3b7e00, 0xcc); result.guard = attempt(() => createFocusViewNativeWin());
console.log(JSON.stringify(result));''')
        self.assertEqual(out, {'ok': 'ok', 'arch': 'Focus Mode requires HX Edit x86', 'size': 'Focus Mode requires HX Edit x86',
                               'guard': 'Focus Mode native byte guard failed at 3b7e00'})
        nav = (SRC / 'nav_banner.js').read_text(encoding='utf-8')
        self.assertIn("'3b7e00': '558bec83ec08568b7508578bf9c70600'", nav)
        self.assertIn("'3b7e00': '558bec83ec08568b7508578bf9c70600'", WIN)

    def test_undo_widgets_and_the_notification_at_the_old_offsets(self):
        out = node(self.PRELUDE, r'''
const n = createFocusViewNativeWin();
const editor = alloc(0x300); editor.add(0x294).writeU32(5); editor.add(0x290).writeU32(33);
const parent = alloc(0x60), widget = alloc(0x60), data = alloc(0x20), bare = alloc(0x60);
widget.add(0x54).writePointer(data); data.writeU32(0x73667663); data.add(0x14).writePointer(parent);
data.add(4).writeU32(10); data.add(8).writeU32(20); data.add(12).writeU32(110); data.add(16).writeU32(70);
impl[0x7b7e00] = (w, point) => { point.writeU32(300); point.add(4).writeU32(45); return point; };
const result = {platform: n.platform, undo: n.undoIndex(editor), size: n.undoSize(editor), id: n.widgetId(widget),
  bare: n.widgetId(bare), parent: n.widgetParent(widget).n === parent.n, box: n.widgetBox(widget)};
result.origin = calls.filter(c => c.at === 0x7b7e00).map(c => [c.abi, c.args[0] === widget.n]);
const name = alloc(0x20), rep = alloc(0x20), text = alloc(0x40);
name.add(4).writePointer(rep); rep.add(0x10).writePointer(text); text.writeUtf8String('EditBuffer_PresetChanged');
const got = [];
const hook = n.onNotification({onEnter(read) { got.push(read()); }, onLeave() { got.push('leave'); }});
const h = hooks.find(x => x === hook);
h.handlers.onEnter.call({}, [name]); h.handlers.onLeave.call({}, new P(0));
result.hook = ['0x' + h.at.toString(16), got];
console.log(JSON.stringify(result));''')
        self.assertEqual(out['platform'], 'windows')
        self.assertEqual((out['undo'], out['size']), (5, 33))
        self.assertEqual((out['id'], out['bare'], out['parent']), (0x73667663, None, True))
        self.assertEqual(out['box'], {'x': 300, 'y': 45, 'w': 100, 'h': 50})
        self.assertEqual(out['origin'], [['thiscall', True]])
        self.assertEqual(out['hook'], ['0x618a00', ['EditBuffer_PresetChanged', 'leave']])

    def test_the_chain_probe_hooks_the_same_entries(self):
        out = node(self.PRELUDE, r'''
const table = base.add(0x963dfc);
for (let slot = 0; slot < 0x140; slot += 4) table.add(slot).writePointer(base.add(0x700000));   // outside the probe's range
const n = createFocusViewNativeWin();
globalThis.send = () => {};
n.chainProbe();
console.log(JSON.stringify(hooks.map(h => '0x' + (h.at - base.n).toString(16))));''')
        self.assertEqual(out, ['0x514bc0', '0x4ff300', '0x5123c0', '0x513620', '0x5178c0'])


@unittest.skipUnless(NODE, 'Node is required')
class TheMacReadsItsOwnOffsets(unittest.TestCase):
    NOTIFY = '__ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant'
    PRELUDE = MAC.replace('const macSymbols = createMacSymbols();', '') + r'''
pointerSize = 8;
globalThis.Process = {arch: 'arm64', pointerSize: 8};
const at = {};
const symbols = {at: name => (at[name] = at[name] || alloc(16))};
'''

    def test_the_platform(self):
        out = node(self.PRELUDE, r'''
const attempt = f => { try { f(); return 'ok'; } catch (e) { return e.message; } };
const result = {ok: attempt(() => createFocusViewNativeMac(symbols))};
Process.arch = 'ia32'; Process.pointerSize = 4; result.arch = attempt(() => createFocusViewNativeMac(symbols));
Process.arch = 'arm64'; Process.pointerSize = 8;
result.probe = attempt(() => createFocusViewNativeMac(symbols).chainProbe());
console.log(JSON.stringify(result));''')
        self.assertEqual(out, {'ok': 'ok', 'arch': 'Focus Mode requires HX Edit arm64',
                               'probe': 'The chain probe is Windows only'})

    def test_undo_widgets_and_the_notification(self):
        out = node(self.PRELUDE, r'''
const n = createFocusViewNativeMac(symbols);
const editor = alloc(0x430); editor.add(0x3fc).writeU32(7); editor.add(0x3f8).writeU32(33);
// a widget inside its parent: data +0x68 {id +0, rect +4..+0x10, parent +0x18, proxy +0x100}
const parent = alloc(0x80), pdata = alloc(0x110), widget = alloc(0x80), data = alloc(0x110), bare = alloc(0x80);
parent.add(0x68).writePointer(pdata); pdata.add(4).writeU32(200); pdata.add(8).writeU32(30);
widget.add(0x68).writePointer(data); data.writeU32(0x65647677); data.add(0x18).writePointer(parent);
data.add(4).writeU32(10); data.add(8).writeU32(20); data.add(12).writeU32(110); data.add(16).writeU32(70);
const result = {platform: n.platform, undo: n.undoIndex(editor), size: n.undoSize(editor), id: n.widgetId(widget),
  bare: n.widgetId(bare), parent: n.widgetParent(widget).n === parent.n, box: n.widgetBox(widget)};
// handleEdLibNotification(this, L6String const& name, L6Variant const& data): the name's rep at +8, its text at +0x10
const name = alloc(0x20), rep = alloc(0x20), text = alloc(0x40);
name.add(8).writePointer(rep); rep.add(0x10).writePointer(text); text.writeUtf8String('EditBuffer_ParamChanged');
const got = [];
const handle = n.onNotification({onEnter(read) { got.push(read()); }, onLeave() { got.push('leave'); }});
// (through macAttach: the function's one listener, slice 3-6; one invocation's state for its enter and its leave)
const hook = hooks[hooks.length - 1], invocation = {};
hook.handlers.onEnter.call(invocation, [alloc(8), name, alloc(16)]); hook.handlers.onLeave.call(invocation, new P(0));
handle.detach();
result.hook = [hook.at === at['NOTIFY'].n, got, hook.detached];
console.log(JSON.stringify(result));'''.replace('NOTIFY', self.NOTIFY))
        self.assertEqual(out['platform'], 'macos')
        self.assertEqual((out['undo'], out['size']), (7, 33))
        self.assertEqual((out['id'], out['bare'], out['parent']), (0x65647677, None, True))
        self.assertEqual(out['box'], {'x': 210, 'y': 50, 'w': 100, 'h': 50})     # (its origin summed up the parents)
        self.assertEqual(out['hook'], [True, ['EditBuffer_ParamChanged', 'leave'], True])

    def test_undo_redo_and_the_unsaved_name(self):
        # (look sync: undoEditBuffer / redoEditBuffer are three instructions each, too short to hook; the undo manager's
        # doUndo / doRedo have the editor in x1. The preset name is redrawn at UI event 0x2f, the undo buffer's change)
        out = node(self.PRELUDE, r'''
const n = createFocusViewNativeMac(symbols);
const called = [];
globalThis.NativeFunction = function (address) { return (...a) => { called.push([address.n, a[0].n]); }; };
const seen = [], before = hooks.length;
const handles = n.onUndoRedo({onEnter(what, self) { seen.push(['enter', what, self.n]); return what + '-kept'; },
  onLeave(what, kept) { seen.push(['leave', what, kept]); }});
const made = hooks.slice(before);
const run = (hook, args) => { const invocation = {}; hook.handlers.onEnter.call(invocation, args); hook.handlers.onLeave.call(invocation, new P(0)); };
const editor = alloc(0x430), manager = alloc(0x80), view = alloc(0x200), event = alloc(0x20);
run(made[0], [manager, editor]); run(made[1], [manager, editor]);
event.writeU32(0x2f); run(made[2], [view, event]);
event.writeU32(0x0b); run(made[2], [view, event]);
handles.forEach(handle => handle.detach());
console.log(JSON.stringify({where: made.map(h => Object.keys(at).find(k => at[k].n === h.at)), seen, editor: editor.n,
  redrawn: called.map(([entry, self]) => [Object.keys(at).find(k => at[k].n === entry), self === view.n]),
  detached: made.map(h => h.detached)}));''')
        self.assertEqual(out['where'], ['__ZN15L6EdLib_UndoMgr6doUndoEP18IL6EditorLibrarian',
                                        '__ZN15L6EdLib_UndoMgr6doRedoEP18IL6EditorLibrarian',
                                        '__ZN26HXPresetNameViewController9onUIEventERK9L6UIEvent'])
        self.assertEqual(out['seen'], [['enter', 'undo', out['editor']], ['leave', 'undo', 'undo-kept'],
                                       ['enter', 'redo', out['editor']], ['leave', 'redo', 'redo-kept']])
        self.assertEqual(out['redrawn'], [['__ZN26HXPresetNameViewController19updateModifiedStateEv', True]])
        self.assertEqual(out['detached'], [True, True, True])

    def test_the_redo_keys_are_hx_edits_own_key_presses(self):
        # (upstream #67's onKeyMessages, driven by focus_view.js's own redoKey rule: Cmd for Ctrl)
        rule = FOCUS[FOCUS.index('function focusRedoKey('):FOCUS.index('function focusLookForget(')]
        out = node(self.PRELUDE + rule, r'''
const n = createFocusViewNativeMac(symbols);
const main = new P(0x10), other = new P(0x20);
let listener = null, detached = 0;
const ui = {EVENTS: {keyDown: 10, leftDown: 1}, isMainWindow: w => w.equals(main),
  onEvent(handlers) { listener = handlers; return {detach() { detached++; }}; }};
const can = {redo: false, lookRedo: true};
let times = [], vias = new Set();
const handles = n.onKeyMessages((message, via) => {
  vias.add(via);
  const down = message.isNull() ? null : message.down();
  if (!down) return false;
  times.push(down.time);
  return focusRedoKey({event: 0x100, key: down.key, lParam: down.lParam}, message.held(), can) === 'redo';
}, ui);
const press = (key, more = {}) => {
  let swallowed = false;
  listener.onEnter.call({}, {code: 10, window: main, swallow() { swallowed = true; }, ...more,
    key: {character: 'z', command: true, shift: false, option: false, control: false, repeat: false, pane: false, time: 5, ...key}});
  return swallowed;
};
const result = {
  shiftZ: press({shift: true}), y: press({character: 'y'}),
  undo: press({}), shiftY: press({character: 'y', shift: true}), plain: press({command: false, character: 'y'}),
  control: press({control: true, character: 'y'}), realCtrl: press({command: false, control: true, character: 'y'}),
  option: press({option: true, shift: true}), repeat: press({shift: true, repeat: true}), letter: press({character: 'a'}),
  pane: press({shift: true, pane: true}), otherWindow: press({shift: true}, {window: other}),
  mouse: press({shift: true}, {code: 1}), swallowedBefore: press({shift: true}, {code: 0})};
can.lookRedo = false; result.unlit = press({shift: true}); can.redo = true; result.lit = press({shift: true, time: 9});
result.time = times[times.length - 1]; result.vias = [...vias];
handles.forEach(handle => handle.detach()); result.detached = detached;
n.onKeyMessages(() => { throw new Error('gone'); }, ui); result.throwing = press({shift: true});
console.log(JSON.stringify(result));''')
        taken = {key for key, value in out.items() if value is True}
        self.assertEqual(taken, {'shiftZ', 'y', 'lit'})
        self.assertEqual((out['time'], out['vias'], out['detached']), (9, ['send-event'], 1))

    def test_the_redo_keys_share_the_views_window_layer(self):
        # (the host has one handler: a second layer of its own would take the view's events away)
        out = node(self.PRELUDE, r'''
const asked = [], handlers = [];
Process.getModuleByName = name => { asked.push(name); return {getExportByName: name => { const p = alloc(16); if (name === 'hx_ui_set_handler') impl[p.n] = h => { handlers.push(h); return 1; }; return p; }}; };
globalThis.NativeCallback = function (fn) { return fn; };
Interceptor.replace = () => {};
const view = createNamViewNativeMac(symbols);
view.ui.onEvent({});
createFocusViewNativeMac(symbols).onKeyMessages(() => false);
console.log(JSON.stringify({asked, handlers: handlers.length}));''')
        self.assertEqual(out, {'asked': ['pane-host-macos.dylib'], 'handlers': 1})

    def test_the_undo_offsets_cite_their_instructions(self):
        self.assertIn('const MAC_FOCUS_EVIDENCE = {', MAC)
        block = MAC[MAC.index('const MAC_FOCUS_EVIDENCE = {'):MAC.index('\n};\n', MAC.index('const MAC_FOCUS_EVIDENCE = {'))]
        for row in ("['__ZN20HelixEditorLibrarianC2Ev+0x1a8', 'add x27, x20, #0x3d0', '910f429b']",
                    "['__ZN20HelixEditorLibrarianC2Ev+0x1b0', 'mov w1, #0x20', '52800401']",
                    "'add w8, w25, #0x1', '11000728']", "'str w8, [x21, #0x10]', 'b90012a8']",
                    "['__ZN15L6EdLib_UndoMgr23getCurrentUndoOperationEv+0x20', 'ldr w1, [x19, #0x2c]', 'b9402e61']"):
            self.assertIn(row, block)


if __name__ == '__main__':
    unittest.main()
