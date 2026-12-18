"""Mac phase 1, slice 5d (the Mac half of test_nam_import_split.py): nam_import.js is the import gate both platforms share; how each build reaches HX Edit's import
is its import api (native_win.js createNamImportApiWin, moved unchanged; native_mac.js createNamImportApiMac, from the
Mac code). Node replays drive the shared gate over a recorded api and the Mac api over recorded memory."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
SHARED = (SRC / 'nam_import.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
LAUNCHER = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
NODE = shutil.which('node')
CONTRACT = {'irRow', 'irList', 'rowUsed', 'onImportBatch', 'batchFiles', 'convertsInBatch', 'onImportDone',
            'onFileDialog', 'onDrop', 'alert'}


def members(source, start):
    body = source[source.index(start):]
    body = body[body.index('\n  return {'):]
    body = body[:body.index('\n  };\n')]
    return set(re.findall(r'^    (\w+)(?:\(|: |,)', body, re.M))


class TheContract(unittest.TestCase):
    def test_the_mac_api_gives_what_the_gate_lists(self):
        self.assertEqual(members(MAC, 'function createNamImportApiMac('), CONTRACT)


@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class TheMacImportApi(unittest.TestCase):
    def run_mac(self, body):
        script = MAC.replace('const macSymbols = createMacSymbols();', '') + r'''
const memory = new Map();
class P {
  constructor(n) { this.n = n; }
  add(k) { return new P(this.n + k); } equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; }
  readPointer() { const v = memory.get(this.n); return v instanceof P ? v : new P(v || 0); }
  writePointer(v) { memory.set(this.n, v); return this; }
  readU32() { return memory.get(this.n) || 0; } writeU32(v) { memory.set(this.n, v); return this; }
  writeU64(v) { memory.set(this.n, v); return this; }
  readUtf8String(length) { const text = memory.get(this.n); return length === undefined ? text : text.slice(0, length); }
}
globalThis.NULL = new P(0);
let next = 0x100000;
globalThis.Memory = {
  alloc(size) { const at = new P(next); next += size + 0x100; return at; },
  allocUtf8String(text) { const at = Memory.alloc(text.length + 1); memory.set(at.n, text); return at; },
};
const names = new Map(), symbolAt = new Map();
const at = reference => {
  if (!names.has(reference)) { const p = new P(0x1000 * (names.size + 1)); names.set(reference, p); symbolAt.set(p.n, reference); }
  return names.get(reference);
};
const S = MAC_IMPORT_SYMBOLS, calls = [], replaced = new Map(), attached = new Map();
// L6String: rep +8 {length +4, text +0x10}
const putString = (string, text) => {
  const rep = Memory.alloc(0x20), chars = Memory.allocUtf8String(text);
  rep.add(4).writeU32(text.length); rep.add(0x10).writePointer(chars); string.add(8).writePointer(rep);
};
const readString = string => { const rep = string.add(8).readPointer(); return rep.add(0x10).readPointer().readUtf8String(rep.add(4).readU32()); };
globalThis.NativeFunction = function (target) {
  const name = symbolAt.get(target.n);
  return (...args) => {
    calls.push([name, ...args.map(a => a instanceof P ? a.n : a)]);
    if (name === S.assignString) putString(args[0], memory.get(args[1].n));
    if (name === S.getItem) return new P(0x50000 + args[1]);
    if (name === S.importIRs && !globalThis.insideImport) {        // (outside its replacement: the gate)
      globalThis.insideImport = true;
      try { replaced.get(S.importIRs).call({returnAddress: new P(0x77)}, ...args); } finally { globalThis.insideImport = false; }
    }
    return new P(0);
  };
};
globalThis.NativeCallback = function (fn) { return fn; };
globalThis.Interceptor = {
  replace(target, callback) { replaced.set(symbolAt.get(target.n), callback); },
  attach(target, handlers) { attached.set(symbolAt.get(target.n), handlers); return {detach() {}}; },
};
const A = createNamViewAbiMac().ARRAY;
const batchOf = paths => {
  const data = Memory.alloc(0x10 * paths.length), batch = Memory.alloc(A.size);
  paths.forEach((p, i) => putString(data.add(i * 0x10), p));
  batch.add(A.data).writePointer(data); batch.add(A.begin).writeU32(0); batch.add(A.end).writeU32(paths.length);
  return {batch, data};
};
const api = createNamImportApiMac({at});
const result = {};
''' + body + '\nconsole.log(JSON.stringify(result));\n'
        out = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_the_batch_is_read_as_importIRs_reads_it(self):
        out = self.run_mac(r'''
const {batch, data} = batchOf(['/Volumes/Work/a.wav', '/Volumes/Work/b.wav']);
result.files = api.batchFiles(batch);
batch.add(A.end).writeU32(0); result.empty = api.batchFiles(batch);
batch.add(A.end).writeU32(2); data.add(0x18).writePointer(NULL);
try { api.batchFiles(batch); } catch (e) { result.error = e.message; }
result.row = api.irRow(new P(0x700), 3).n; result.list = api.irList(new P(0x900)).n;
result.flags = [api.convertsInBatch];
''')
        self.assertEqual(out['files'], ['/Volumes/Work/a.wav', '/Volumes/Work/b.wav'])
        self.assertEqual(out['empty'], [])
        self.assertIn('Could not read the file', out['error'])
        self.assertEqual(out['row'], 0x50003)
        self.assertEqual(out['flags'], [True])

    def test_converted_files_replace_the_batchs_own_strings_before_hx_edit_reads_them(self):
        out = self.run_mac(r'''
const {batch, data} = batchOf(['/a/amp.nam', '/a/cab.wav']);
api.onImportBatch((controller, b, first, run) => run(first + 2, ['/t/amp.wav', '/a/cab.wav']));
globalThis.insideImport = true; replaced.get(S.importIRs).call({returnAddress: new P(0x77)}, new P(0x900), batch, 4); globalThis.insideImport = false;
result.strings = [readString(data), readString(data.add(0x10))];
result.assigned = calls.filter(c => c[0] === S.assignString).length;
result.imported = calls.filter(c => c[0] === S.importIRs).map(c => [c[1], c[3]]);
''')
        self.assertEqual(out['strings'], ['/t/amp.wav', '/a/cab.wav'])
        self.assertEqual(out['assigned'], 1)                               # only the changed one
        self.assertEqual(out['imported'], [[0x900, 6]])

    def test_the_tone_import_is_handed_to_the_gate_in_place_of_the_dialog(self):
        out = self.run_mac(r'''
const tone = {file: '/Volumes/Work/Library/tone.wav', slot: 128};
api.onFileDialog({plan: () => ({nam: true, tone})});
let seen;
api.onImportBatch((controller, b, first) => { seen = {controller: controller.n, first, files: api.batchFiles(b),
  vtable: symbolAt.get(b.readPointer().n), supplied: tone.supplied}; });
replaced.get(S.doFileDialog).call({returnAddress: at(S.dialogReturn)}, new P(0x900), new P(0x8000), 0);
result.seen = seen;
result.dialogShown = calls.some(c => c[0] === S.doFileDialog);
result.released = calls.filter(c => c[0] === S.destroyString).length;
''')
        self.assertEqual(out['seen'], {'controller': 0x900, 'first': 127, 'files': ['/Volumes/Work/Library/tone.wav'],
                                       'vtable': '__ZTV7L6ArrayI8L6StringE+0x10', 'supplied': True})
        self.assertFalse(out['dialogShown'])
        self.assertEqual(out['released'], 1)

    def test_the_import_dialog_offers_captures_and_others_pass_untouched(self):
        out = self.run_mac(r'''
let nam = true;
api.onFileDialog({plan: () => ({nam, tone: null})});
const info = new P(0x8000), stock = Memory.allocUtf8String('wav|hir');
info.add(0x20).writePointer(stock);
const shown = [];
const dialog = replaced.get(S.doFileDialog);
const original = globalThis.NativeFunction;
calls.length = 0;
const record = () => shown.push(memory.get(info.add(0x20).readPointer().n));
// (what the dialog sees while it is shown)
const realCalls = calls.push.bind(calls);
calls.push = entry => { if (entry[0] === S.doFileDialog) record(); return realCalls(entry); };
dialog.call({returnAddress: at(S.dialogReturn)}, new P(0x900), info, 0);
nam = false; dialog.call({returnAddress: at(S.dialogReturn)}, new P(0x900), info, 0);
dialog.call({returnAddress: new P(0x1234)}, new P(0x900), info, 0);
result.shown = shown; result.restored = info.add(0x20).readPointer().n === stock.n;
''')
        self.assertEqual(out['shown'], ['nam|wav', 'wav|hir|nam', 'wav|hir'])
        self.assertTrue(out['restored'])

    def test_the_end_of_an_import_is_reported_with_its_controller(self):
        out = self.run_mac(r'''
const seen = [];
api.onImportDone(controller => { seen.push(['done', controller.n]); return () => seen.push(['after', controller.n]); });
const hook = attached.get(S.importDone), context = {};
hook.onEnter.call(context, [new P(0x900)]); hook.onLeave.call(context);
result.seen = seen;
''')
        self.assertEqual(out['seen'], [['done', 0x900], ['after', 0x900]])


class TheMacImportCitesTheMacCode(unittest.TestCase):
    def test_hypotheses_are_on_the_floor_list(self):
        block = MAC[MAC.index('const MAC_IMPORT_HYPOTHESES = ['):MAC.index('\n];\n', MAC.index('const MAC_IMPORT_HYPOTHESES = ['))]
        self.assertEqual(len(re.findall(r"^  '(.+)',$", block, re.M)), 4)
        plan = (ROOT / 'docs' / 'MAC-PLAN.md').read_text(encoding='utf-8')
        floor = plan[plan.index('### Floor list'):]
        for key in ('handleIrImportResults', '.nam files', 'nam|wav', 'fileDialogEnded_UIThread+0x674'):
            self.assertIn(key, floor)

    def test_the_dialog_return_is_the_cited_instruction(self):
        self.assertIn("dialogReturn: '__ZN18HXIRViewController11DoImportIRsEv+0x2cc'", MAC)
        self.assertIn("['__ZN18HXIRViewController11DoImportIRsEv+0x2cc', 'ldp x29, x30, [sp, #0xa0]', 'a94a7bfd']", MAC)
        self.assertIn("const MAC_IMPORT_DIALOG = {extensions: 0x20,", MAC)
        self.assertIn("['__ZN18HXIRViewController11DoImportIRsEv+0x2b0', 'str x8, [sp, #0x60]', 'f90033e8']", MAC)



if __name__ == '__main__':
    unittest.main()
