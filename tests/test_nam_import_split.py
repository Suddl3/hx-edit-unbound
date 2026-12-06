"""Mac phase 1, slice 5d: nam_import.js is the import gate both platforms share; how each build reaches HX Edit's import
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


class TheSharedGateKnowsNoPlatform(unittest.TestCase):
    def test_no_address_register_window_system_or_symbol(self):
        for pattern in (r'Process\.', r'Module\.', r'NativeFunction', r'NativeCallback', r'Interceptor', r'\.add\(',
                        r'\b0x[0-9a-f]{3,}\b', r'thiscall|stdcall', r'user32|comdlg32|ole32|shell32|MessageBox',
                        r'Utf16', r'__Z', r'\becx\b|\bx[0-9]+\b'):
            self.assertIsNone(re.search(pattern, SHARED), pattern)

    def test_the_contract_lists_what_both_apis_give(self):
        listed = set(re.findall(r'^//   (\w+)', SHARED, re.M)) | {'irList', 'rowUsed'}
        self.assertEqual(listed, CONTRACT)
        self.assertEqual(members(WIN, 'function createNamImportApiWin()'), CONTRACT)
        self.assertEqual(members(MAC, 'function createNamImportApiMac('), CONTRACT)

    def test_the_view_still_finds_the_names_it_shares_with_the_import(self):
        for name in ('let namImportController = NULL;', 'let toneImport = null;', 'const AUDITION_SLOT = 128;',
                     'let getIrRow = ', 'function firstFreeSlot(list, count)', 'function requestImport(payload)'):
            self.assertIn(name, SHARED)


class TheWindowsImportMovedUnchanged(unittest.TestCase):
    def test_the_windows_facts_are_in_native_win(self):
        api = WIN[WIN.index('function writeToneImportFile('):WIN.index('function createToneViewNativesWin()')]
        for fact in ('base.add(0x2123c0)', 'base.add(0x380610)', 'base.add(0x20e020)', 'base.add(0x368cf0)',
                     'base.add(0x368ec0)', 'base.add(0x368d70)', "getExportByName('GetOpenFileNameW')",
                     'owner: 4, filter: 12, file: 28, capacity: 32, title: 36',
                     'titleCapacity: 40, fileOffset: 56, extensionOffset: 58', 'this.context.ecx',
                     'array.add(i * 8 + 4).readPointer()', "'NAM A2 Lite profiles (*.nam;*.wav)'",
                     "entries[wav] += ';*.nam';", 'buffer.add((file.length + 1) * 2).writeU16(0);',
                     'convertsInBatch: false'):
            self.assertIn(fact, api)

    def test_the_launcher_installs_it_where_the_old_script_ran(self):
        self.assertIn("installNamImport(createNamImportApiWin());", LAUNCHER)
        self.assertIn('const { base, user32, getActiveWindow, messageBox } = createToneViewNativesWin();', LAUNCHER)
        self.assertIn(r'f"{before}{view}\n{imports}\n{IMPORT_INSTALL}\n{tone}\n', LAUNCHER)


@unittest.skipUnless(NODE, 'Node is required to load the scripts')
class TheSharedGate(unittest.TestCase):
    def run_gate(self, body, converts=False):
        script = MAC.replace('const macSymbols = createMacSymbols();', '') + '\n' + r'''
class P {
  constructor(n) { this.n = n; }
  add(k) { return new P(this.n + k); } equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; }
}
globalThis.NULL = new P(0);
const sent = [], replies = [];
globalThis.send = message => sent.push(message);
globalThis.recv = (type, callback) => ({wait() { callback({payload: replies.shift()}); }});
''' + SHARED + r'''
const controller = new P(0x100), other = new P(0x200), list = new P(0x300);
const used = new Set();
const log = [];
let gate, done, dialog, drop, batchFiles = [];
const api = {
  irRow: (l, index) => new P(0x10000 + index), irList: c => list, rowUsed: row => used.has(row.n - 0x10000),
  convertsInBatch: ''' + ('true' if converts else 'false') + r''',
  batchFiles: () => batchFiles,
  onImportBatch(g) { gate = g; }, onImportDone(d) { done = d; }, onFileDialog(d) { dialog = d; }, onDrop(d) { drop = d; },
  alert: (text, title) => log.push(['alert', title, text]),
};
globalThis.namView = {refreshProfiles: c => log.push(['refresh', c.n]),
                      trackImport: (slot, count, profiles) => log.push(['track', slot, count, profiles])};
installNamImport(api);
const run = (c, first) => gate(c, null, first, (start, files) => log.push(['run', start, files]));
const result = {};
''' + body + '\nconsole.log(JSON.stringify(result));\n'
        out = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_an_ir_import_is_validated_and_tracked_at_its_own_slot(self):
        out = self.run_gate(r'''
batchFiles = ['/a/one.wav', '/a/two.wav']; used.add(5);
replies.push({profiles: {5: 'one', 6: 'two'}});
run(other, 4);
result.log = log; result.validate = sent.find(m => m.type === 'validateImport');
''')
        self.assertEqual(out['validate'], {'type': 'validateImport', 'files': ['/a/one.wav', '/a/two.wav'], 'firstSlot': 5,
                                           'occupied': [6], 'namOnly': False})
        self.assertEqual(out['log'], [['track', 5, 2, {'5': 'one', '6': 'two'}], ['run', 4, ['/a/one.wav', '/a/two.wav']],
                                      ['refresh', 0x200]])

    def test_the_nam_tab_import_takes_the_first_free_run_of_slots(self):
        out = self.run_gate(r'''
namImportController = controller; batchFiles = ['/a/x.wav', '/a/y.wav'];
for (const slot of [0, 2]) used.add(slot);
replies.push({profiles: {4: 'x', 5: 'y'}});
run(controller, 0);
result.run = log.find(e => e[0] === 'run');
result.free = firstFreeSlot(list, 1);
''')
        self.assertEqual(out['run'], ['run', 3, ['/a/x.wav', '/a/y.wav']])
        self.assertEqual(out['free'], 1)

    def test_captures_in_a_batch_are_refused_where_it_cannot_be_changed(self):
        out = self.run_gate(r'''
batchFiles = ['/a/amp.nam']; run(other, 0);
result.log = log;
''')
        self.assertEqual(out['log'][0], ['refresh', 0x200])
        self.assertEqual(out['log'][1][:2], ['alert', 'HX Edit Unbound Import'])
        self.assertIn('original .nam files', out['log'][1][2])
        self.assertEqual(len(out['log']), 2)                              # never run

    def test_captures_in_a_batch_are_converted_where_it_can(self):
        out = self.run_gate(r'''
batchFiles = ['/a/amp.nam', '/a/cab.wav'];
replies.push({files: ['/t/amp.wav', '/a/cab.wav']}, {profiles: {1: 'amp'}});
run(other, 0);
result.log = log; result.types = sent.map(m => m.type);
result.convert = sent.find(m => m.type === 'convert');
''', converts=True)
        self.assertEqual(out['convert'], {'type': 'convert', 'files': ['/a/amp.nam', '/a/cab.wav']})   # (no mode chooser)
        self.assertEqual(out['types'], ['toneTrace', 'convert', 'validateImport'])
        self.assertIn(['run', 0, ['/t/amp.wav', '/a/cab.wav']], out['log'])

    def test_a_conversion_that_does_not_match_the_batch_is_refused(self):
        out = self.run_gate(r'''
batchFiles = ['/a/amp.nam']; replies.push({files: ['/t/a.wav', '/t/b.wav']});
run(other, 0); result.log = log;
''', converts=True)
        self.assertIn('do not match', out['log'][1][2])
        self.assertFalse(any(e[0] == 'run' for e in out['log']))

    def test_the_tone_import_goes_to_its_slot_and_errors_stay_on_the_transfer(self):
        out = self.run_gate(r'''
namImportController = controller; toneImport = {file: '/s/tone.wav', slot: 128, supplied: true};
batchFiles = ['/s/tone.wav']; replies.push({profiles: {128: 'tone'}});
run(controller, 0);
result.run = log.find(e => e[0] === 'run'); result.name = toneImport.name;
log.length = 0; toneImport = {file: '/s/tone.wav', slot: 128, supplied: true};
batchFiles = ['/s/other.wav']; run(controller, 0);
result.error = toneImport.error; result.after = log;
''')
        self.assertEqual(out['run'], ['run', 127, ['/s/tone.wav']])
        self.assertEqual(out['name'], 'tone')
        self.assertIn('different file', out['error'])
        self.assertEqual(out['after'], [])                                  # no alert, no import

    def test_a_failed_nam_tab_import_frees_the_tab(self):
        out = self.run_gate(r'''
namImportController = controller; batchFiles = ['/a/x.wav'];
for (let slot = 0; slot < 128; slot++) used.add(slot);
run(controller, 0);
result.free = namImportController.isNull(); result.log = log.map(e => e[0]);
''')
        self.assertTrue(out['free'])
        self.assertEqual(out['log'], ['refresh', 'alert'])

    def test_the_end_of_hx_edits_import_frees_the_nam_tab_only(self):
        out = self.run_gate(r'''
namImportController = controller;
const later = done(other); later(); result.otherKept = !namImportController.isNull();
const after = done(controller); namImportController = controller; after();
result.freed = namImportController.isNull(); result.log = log;
''')
        self.assertTrue(out['otherKept'])
        self.assertTrue(out['freed'])
        self.assertEqual(out['log'], [['refresh', 0x100]])

    def test_the_dialog_plan_and_choice(self):
        out = self.run_gate(r'''
result.ir = dialog.plan();
namImportController = controller; toneImport = {file: '/s/t.wav', slot: 128};
result.tone = dialog.plan().tone.file;
toneImport.supplied = true; result.supplied = dialog.plan().tone;
result.plain = dialog.chosen(['/a/c.wav'], {nam: true, multiple: false, owner: 7});
replies.push({cancelled: true});
result.cancelled = dialog.chosen(['/a/a.nam'], {nam: true, multiple: false, owner: 7});
replies.push({files: ['/t/a.wav']});
result.converted = dialog.chosen(['/a/a.nam'], {nam: true, multiple: false, owner: 7});
result.ask = sent.filter(m => m.type === 'convert').map(m => [m.ask, m.owner]);
''')
        self.assertEqual(out['ir'], {'nam': False, 'tone': None})
        self.assertEqual(out['tone'], '/s/t.wav')
        self.assertIsNone(out['supplied'])
        self.assertEqual(out['plain'], ['/a/c.wav'])
        self.assertIsNone(out['cancelled'])
        self.assertEqual(out['converted'], ['/t/a.wav'])
        self.assertEqual(out['ask'], [[True, 7], [True, 7]])

    def test_a_drag_of_captures_is_converted_once(self):
        out = self.run_gate(r'''
result.plain = drop.convert(['/a/c.wav']);
replies.push({files: ['/t/a.wav']});
result.first = drop.convert(['/a/a.nam']); result.again = drop.convert(['/a/a.nam']);
result.converts = sent.filter(m => m.type === 'convert').length;
''')
        self.assertIsNone(out['plain'])
        self.assertEqual(out['first'], ['/t/a.wav'])
        self.assertEqual(out['again'], ['/t/a.wav'])
        self.assertEqual(out['converts'], 1)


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
const {batch, data} = batchOf(['/Users/me/a.wav', '/Users/me/b.wav']);
result.files = api.batchFiles(batch);
batch.add(A.end).writeU32(0); result.empty = api.batchFiles(batch);
batch.add(A.end).writeU32(2); data.add(0x18).writePointer(NULL);
try { api.batchFiles(batch); } catch (e) { result.error = e.message; }
result.row = api.irRow(new P(0x700), 3).n; result.list = api.irList(new P(0x900)).n;
result.flags = [api.convertsInBatch];
''')
        self.assertEqual(out['files'], ['/Users/me/a.wav', '/Users/me/b.wav'])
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
const tone = {file: '/Users/me/Library/tone.wav', slot: 128};
api.onFileDialog({plan: () => ({nam: true, tone})});
let seen;
api.onImportBatch((controller, b, first) => { seen = {controller: controller.n, first, files: api.batchFiles(b),
  vtable: symbolAt.get(b.readPointer().n), supplied: tone.supplied}; });
replaced.get(S.doFileDialog).call({returnAddress: at(S.dialogReturn)}, new P(0x900), new P(0x8000), 0);
result.seen = seen;
result.dialogShown = calls.some(c => c[0] === S.doFileDialog);
result.released = calls.filter(c => c[0] === S.destroyString).length;
''')
        self.assertEqual(out['seen'], {'controller': 0x900, 'first': 127, 'files': ['/Users/me/Library/tone.wav'],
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
