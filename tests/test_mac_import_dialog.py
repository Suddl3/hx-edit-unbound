"""Mac phase 1, slice 5f-2: the NAM tab's Import and the TONE3000 audition on macOS (Floor tests 4a, 4b, 5 of the slice 5
session, docs/MAC-PLAN.md).

4a: Frida runs no hook nested inside a hook's callback on that thread (measured with Frida 17.5.2's gadget in a throwaway
program: a replaced function called from an onLeave is skipped; the same call queued on the main dispatch queue reaches
the replacement, which reaches a second replacement, which reaches the original). So the NAM tab's actions run from the
main queue once the widgetNotify callback has returned (native.later, macOS only); Windows has no `later` and runs them
in the callback as before.

4b: a cancelled dialog reaches HXIRViewController::importIRs with an empty batch, from fileDialogEnded_UIThread+0x674
(MAC_IMPORT_EVIDENCE.cancel). The Mac api tells the gate (dialog.cancelled), which frees the NAM tab or ends the TONE3000
import. Windows never calls it.

The replays' Frida stand-in enforces the measured rule: while a hook's callback runs, calls skip every replacement."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
SHARED = (SRC / 'nam_import.js').read_text(encoding='utf-8')
VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
NODE = shutil.which('node')

# Frida's globals as the Mac code meets them, with the rule measured on Frida 17.5.2: inside a hook's callback
# (insideCallback > 0) a call into HX Edit skips every replacement. dispatch_async_f queues; drain() runs the main queue.
PRELUDE = r'''
const memory = new Map();
class P {
  constructor(n) { this.n = n; }
  add(k) { return new P(this.n + k); } equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; }
  readPointer() { const v = memory.get(this.n); return v instanceof P ? v : new P(v || 0); }
  writePointer(v) { memory.set(this.n, v); return this; }
  readU32() { return memory.get(this.n) || 0; } writeU32(v) { memory.set(this.n, v); return this; }
  readS32() { return memory.get(this.n) || 0; } writeU64(v) { memory.set(this.n, v); return this; }
  readUtf8String(length) { const text = memory.get(this.n); return length === undefined ? text : text.slice(0, length); }
}
globalThis.NULL = new P(0);
globalThis.ptr = v => new P(Number(v));
let next = 0x100000;
globalThis.Memory = {
  alloc(size) { const at = new P(next); next += size + 0x100; return at; },
  allocUtf8String(text) { const at = Memory.alloc(text.length + 1); memory.set(at.n, text); return at; },
};
'''
HARNESS = r'''
const names = new Map(), symbolAt = new Map();
const at = reference => {
  if (!names.has(reference)) { const p = new P(0x1000 * (names.size + 1)); names.set(reference, p); symbolAt.set(p.n, reference); }
  return names.get(reference);
};
const S = MAC_IMPORT_SYMBOLS, DO_IMPORT = '__ZN18HXIRViewController11DoImportIRsEv';
const replaced = new Map(), attached = new Map(), mainQueue = [], dialogs = [], imports = [];
let insideCallback = 0;
const putString = (string, text) => {
  const rep = Memory.alloc(0x20), chars = Memory.allocUtf8String(text);
  rep.add(4).writeU32(text.length); rep.add(0x10).writePointer(chars); string.add(8).writePointer(rep);
};
// A replaced function: its replacement, unless a hook's callback is running on this thread (then HX Edit's own code).
const enter = (name, self, args, original) => {
  const replacement = replaced.get(name);
  if (replacement && !insideCallback && !replacement.running) {
    replacement.running = true;
    try { return replacement.call(self, ...args); } finally { replacement.running = false; }
  }
  return original(...args);
};
// What HX Edit's code does when it runs.
const hxEdit = {
  [DO_IMPORT](controller) {                       // fills a FileDialogInfo ("wav|hir" at +0x20), its last call doFileDialog
    const info = Memory.alloc(0xa0);
    info.add(0x20).writePointer(Memory.allocUtf8String('wav|hir'));
    enter(S.doFileDialog, {returnAddress: at(S.dialogReturn)}, [controller, info, 0], hxEdit[S.doFileDialog]);
  },
  [S.doFileDialog](controller, info) { dialogs.push(memory.get(info.add(0x20).readPointer().n)); },
  [S.importIRs](controller, batch, first) { imports.push([controller.n, first]); },
};
globalThis.NativeFunction = function (target) {
  const name = symbolAt.get(target.n);
  return (...args) => {
    if (name === 'dispatch_async_f') { mainQueue.push([args[2], args[1]]); return; }
    if (name === 'hx_ui_alert') { log.push(['alert', memory.get(args[1].n)]); return 0; }
    if (name === S.assignString) { putString(args[0], memory.get(args[1].n)); return new P(0); }
    if (name === S.getItem) return new P(0x50000 + args[1]);
    if (name === S.importIRs) return enter(S.importIRs, {returnAddress: new P(0x77)}, args, hxEdit[S.importIRs]);
    if (hxEdit[name]) return hxEdit[name](...args);
    return new P(0);
  };
};
globalThis.NativeCallback = function (fn) { return fn; };
globalThis.Module = {getGlobalExportByName: name => at(name)};
globalThis.Process = {getModuleByName: () => ({getExportByName: name => at(name)})};
globalThis.Interceptor = {
  replace(target, callback) { replaced.set(symbolAt.get(target.n), callback); },
  attach(target, handlers) { attached.set(symbolAt.get(target.n), handlers); return {detach() {}}; },
};
// A hook's callback (the view's widgetNotify onLeave, say): what runs inside it skips the replacements.
const inCallback = fn => { insideCallback++; try { fn(); } finally { insideCallback--; } };
const drain = () => { while (mainQueue.length) { const [work, context] = mainQueue.shift(); work(context); } };
const A = createNamViewAbiMac().ARRAY;
const batchOf = paths => {
  const data = Memory.alloc(0x10 * Math.max(1, paths.length)), batch = Memory.alloc(A.size);
  paths.forEach((p, i) => putString(data.add(i * 0x10), p));
  batch.add(A.data).writePointer(data); batch.add(A.begin).writeU32(0); batch.add(A.end).writeU32(paths.length);
  return batch;
};
const sent = [], replies = [], log = [];
globalThis.send = message => sent.push(message);
globalThis.recv = (type, callback) => ({wait() { callback({payload: replies.shift()}); }});
globalThis.namView = {refreshProfiles: c => log.push(['refresh', c.n]), trackImport: () => log.push(['track'])};
const controller = new P(0x900);
controller.add(0x70).writePointer(new P(0x300));     // its IR list
const result = {};
'''


def node(body, scripts=(MAC, SHARED)):
    source = '\n'.join(script.replace('const macSymbols = createMacSymbols();', '') for script in scripts)
    out = subprocess.run([NODE], input=PRELUDE + source + HARNESS + body + '\nconsole.log(JSON.stringify(result));\n',
                         capture_output=True, text=True, encoding='utf-8', timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'Node is required to load the scripts')
class TheNamTabsActionsRunAfterTheCallback(unittest.TestCase):
    """4a: the NAM tab's Import opened HX Edit's own "wav|hir" dialog."""

    def test_an_import_started_inside_a_callback_reaches_the_dialog_hook_once_it_has_returned(self):
        out = node(r'''
const native = createNamViewNativeMac({at}), api = installNamImport(createNamImportApiMac({at}));
inCallback(() => native.later(() => { namImportController = controller; native.fn.importIr(controller); }));
result.beforeDrain = dialogs.slice();
drain();
result.dialogs = dialogs;
result.queued = names.has('_dispatch_main_q');
''')
        self.assertEqual(out['beforeDrain'], [])                 # nothing ran inside the callback
        self.assertEqual(out['dialogs'], ['nam|wav'])            # the NAM tab's dialog, from the main queue
        self.assertTrue(out['queued'])

    def test_negative_control_the_same_import_inside_the_callback_opens_hx_edits_own_dialog(self):
        # (what the Floor saw in 4a)
        out = node(r'''
const native = createNamViewNativeMac({at}), api = installNamImport(createNamImportApiMac({at}));
inCallback(() => { namImportController = controller; native.fn.importIr(controller); });
result.dialogs = dialogs;
''')
        self.assertEqual(out['dialogs'], ['wav|hir'])

    def test_queued_actions_run_in_order_one_block_each(self):
        out = node(r'''
const native = createNamViewNativeMac({at}), ran = [];
inCallback(() => { native.later(() => ran.push('a')); native.later(() => ran.push('b')); });
result.blocks = mainQueue.length; result.before = ran.slice(); drain(); result.ran = ran;
result.target = mainQueue.length === 0 && names.has('_dispatch_main_q');
''')
        self.assertEqual(out['blocks'], 2)
        self.assertEqual(out['before'], [])
        self.assertEqual(out['ran'], ['a', 'b'])

    def test_the_tone_import_queued_from_a_callback_is_handed_to_the_gate_at_its_slot(self):
        # 5: importPreview reaches DoImportIRs; the dialog hook hands the staged file to importIRs (the gate), which
        # hands it to HX Edit's own importIRs at slot 128.
        out = node(r'''
const native = createNamViewNativeMac({at}), api = installNamImport(createNamImportApiMac({at}));
replies.push({profiles: {128: 'tone'}});
native.later(() => {
  toneImport = {file: '/Volumes/Work/Library/tone.wav', slot: 128, controller};
  namImportController = controller; native.fn.importIr(controller);
});
drain();
result.dialogs = dialogs; result.imports = imports; result.name = toneImport.name; result.error = toneImport.error || null;
''')
        self.assertEqual(out['dialogs'], [])                     # no dialog shown
        self.assertEqual(out['imports'], [[0x900, 127]])
        self.assertEqual(out['name'], 'tone')
        self.assertIsNone(out['error'])

    def test_the_view_queues_its_actions_where_the_platform_can(self):
        notify = VIEW[VIEW.index("native.attach('widgetNotify', {"):]
        notify = notify[:notify.index('\n  });\n')]
        self.assertIn('afterCallback(() => runAction(action));', notify)
        self.assertNotIn('if (this.action) runAction(this.action);', notify)
        helper = VIEW[VIEW.index('const afterCallback = '):]
        self.assertTrue(helper.startswith('const afterCallback = native.later ? fn => native.later(fn) : fn => fn();'))

    def test_windows_has_no_later_and_runs_the_actions_in_the_callback_as_before(self):
        win = WIN[WIN.index('function createNamViewNativeWin('):]
        self.assertIsNone(re.search(r'^\s+later\b', win, re.M))
        self.assertNotIn('later', WIN)

    def test_the_audition_is_called_only_from_the_main_queue(self):
        # tone_macos.js calls importPreview inside main() (hx_nam_dispatch: a block on the main queue), never inside a
        # hook's callback.
        self.assertEqual(len(re.findall(r'nam\.importPreview\(', TONE)), 1)
        self.assertIn('const transfer = await main(() => {\n      requireTarget(state);\n'
                      '      const transfer = nam.importPreview(file, slot, audition);', TONE)
        self.assertIn("const dispatch = new NativeFunction(library.getExportByName('hx_nam_dispatch')", TONE)


@unittest.skipUnless(NODE, 'Node is required to load the scripts')
class ACancelledDialogFreesTheNamTab(unittest.TestCase):
    """4b: after Cancel the NAM tab's Import stayed greyed (namImportController held)."""

    def cancel(self):
        return r'''
const cancelAt = at(S.dialogEnded);
const fromDialog = (batch, self = {returnAddress: cancelAt}) => enter(S.importIRs, self, [controller, batch, 3], hxEdit[S.importIRs]);
'''

    def test_a_cancel_frees_the_nam_tab(self):
        out = node(r'''
const api = installNamImport(createNamImportApiMac({at}));''' + self.cancel() + r'''
namImportController = controller;
fromDialog(batchOf([]));
result.free = namImportController.isNull(); result.log = log;
result.trace = sent.filter(m => m.reason === 'import-dialog-cancelled');
result.imports = imports;
''')
        self.assertTrue(out['free'])
        self.assertEqual(out['log'], [['refresh', 0x900]])
        self.assertEqual(out['trace'], [{'type': 'toneTrace', 'reason': 'import-dialog-cancelled', 'nam': True, 'tone': False}])
        self.assertEqual(out['imports'], [])                     # HX Edit's importIRs is not run with the empty batch

    def test_a_cancel_ends_the_tone3000_import_and_release_frees_both(self):
        out = node(r'''
const api = installNamImport(createNamImportApiMac({at}));''' + self.cancel() + r'''
const transfer = {file: '/s/tone.wav', slot: 128, controller, supplied: true};
toneImport = transfer; namImportController = controller;
fromDialog(batchOf([]));
const bridge = toneNamFromView({});
result.error = bridge.importError(transfer);
bridge.release(transfer);
result.free = namImportController.isNull() && toneImport === null;
''', scripts=(MAC, SHARED, TONE))
        self.assertIn('No file was picked', out['error'])
        self.assertTrue(out['free'])

    def test_only_the_dialogs_empty_batch_is_a_cancel(self):
        out = node(r'''
const api = installNamImport(createNamImportApiMac({at}));''' + self.cancel() + r'''
namImportController = controller;
fromDialog(batchOf([]), {returnAddress: new P(0x1234)});    // an empty batch from elsewhere (a drop, say)
result.heldAfterOther = !namImportController.isNull();
const other = new P(0x700);
enter(S.importIRs, {returnAddress: cancelAt}, [other, batchOf([]), 0], hxEdit[S.importIRs]);   // HX Edit's own IR tab cancelled
result.heldAfterIrTab = !namImportController.isNull();
replies.push({profiles: {1: 'x'}});
fromDialog(batchOf(['/a/x.wav']));                          // a file picked: the import goes on
result.imports = imports; result.heldWhileImporting = !namImportController.isNull(); result.log = log;
result.traces = sent.filter(m => m.reason === 'import-dialog-cancelled').map(m => m.nam);
''')
        self.assertTrue(out['heldAfterOther'])
        self.assertTrue(out['heldAfterIrTab'])
        self.assertEqual(out['imports'], [[0x900, 0]], out['log'])     # (the NAM tab's first free slot)
        self.assertTrue(out['heldWhileImporting'])                # freed by handleIrImportResults, as before
        self.assertEqual(out['traces'], [False])

    def test_the_cancel_point_is_the_cited_instruction(self):
        self.assertIn("dialogEnded: '__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x674'",
                      MAC)
        self.assertIn("['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x160', "
                      "'cbz w8, 0x1007807a8', '34002808']", MAC)

    def test_windows_never_reports_a_cancel(self):
        self.assertNotIn('cancelled(', WIN)
        self.assertIn('cancelled(controller) {', SHARED)


if __name__ == '__main__':
    unittest.main()
