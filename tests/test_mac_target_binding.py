"""Mac phase 3, slice 3-1: the typed EditBuffer binding on the Mac (target_binding_macos.js), target_binding.js's API
with its entries named: HelixEditorLibrarian::getEditBufferParam / setEditBufferParam, L6Variant's tags, a string
Variant built as HX Edit builds one inline. The replays run the binding against a small model of HX Edit's memory and
of those two entries (docs/MAC-PLAN.md, slice 3-1's mapping)."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
MAC = (SRC / 'target_binding_macos.js').read_text(encoding='utf-8')
WIN = (SRC / 'target_binding.js').read_text(encoding='utf-8')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
LAUNCHER = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')

# A model of HX Edit: memory (a DataView), its symbols, the editor's read and write entries over an edit buffer held as
# {"dsp|group|key": [tag, value]}, L6String's operator= and destructor, ~L6Variant, pthread_main_np.
HARNESS = r'''
const mem = new DataView(new ArrayBuffer(1 << 20));
let top = 0x1000;
class P {
  constructor(a) { this.a = a; }
  add(n) { return new P(this.a + Number(n)); }
  isNull() { return this.a === 0; }
  equals(o) { return !!o && o.a === this.a; }
  readU32() { return mem.getUint32(this.a, true); } readS32() { return mem.getInt32(this.a, true); }
  readU8() { return mem.getUint8(this.a); } readFloat() { return mem.getFloat32(this.a, true); }
  readDouble() { return mem.getFloat64(this.a, true); }
  readS64() { const v = mem.getBigInt64(this.a, true); return {toNumber: () => Number(v)}; }
  readU64() { const v = mem.getBigUint64(this.a, true); return {toNumber: () => Number(v)}; }
  readPointer() { return new P(Number(mem.getBigUint64(this.a, true))); }
  writeU32(v) { mem.setUint32(this.a, v >>> 0, true); return this; } writeS32(v) { mem.setInt32(this.a, v, true); return this; }
  writeU8(v) { mem.setUint8(this.a, v); return this; } writeFloat(v) { mem.setFloat32(this.a, v, true); return this; }
  writePointer(p) { mem.setBigUint64(this.a, BigInt(p.a), true); return this; }
  writeByteArray(b) { Array.from(b).forEach((x, i) => mem.setUint8(this.a + i, x)); return this; }
  readUtf8String(n) { let s = ''; for (let i = 0; i < n; i++) s += String.fromCharCode(mem.getUint8(this.a + i)); return s; }
  readCString() { let s = '', i = 0, c; while ((c = mem.getUint8(this.a + i++))) s += String.fromCharCode(c); return s; }
}
const alloc = n => { const p = new P(top); top += (n + 15) & ~15; return p; };
globalThis.NULL = new P(0);
globalThis.Memory = {alloc, allocUtf8String(s) { const p = alloc(s.length + 1); for (let i = 0; i < s.length; i++) mem.setUint8(p.a + i, s.charCodeAt(i)); mem.setUint8(p.a + s.length, 0); return p; }};
const impl = new Map(), addresses = new Map();
const entry = (name, fn) => { const p = alloc(16); addresses.set(name, p); impl.set(p.a, fn); return p; };
globalThis.NativeFunction = function (address) { const fn = impl.get(address.a); if (!fn) throw new Error('no native at ' + address.a); return (...a) => fn(...a); };
let MAIN = 1;
globalThis.Module = {getGlobalExportByName: name => addresses.get(name)};
const counts = {stringsMade: 0, stringsEnded: 0, variantsDestroyed: 0, ownStringVariantDestroyed: 0};
const writes = [];
let buffer = {}, readResult = null, writeResult = 0;
const own = new Set();
function stringOf(variant) {
  if (variant.readU32() !== 10) return null;
  const rep = variant.add(8).readPointer().add(8).readPointer();
  return rep.isNull() ? '' : rep.add(16).readPointer().readUtf8String(rep.add(4).readU32());
}
function makeString(text) {
  const object = alloc(16), rep = alloc(32), data = Memory.allocUtf8String(text);
  object.writePointer(addresses.get('stringTable')); object.add(8).writePointer(rep);
  rep.add(4).writeU32(text.length); rep.add(16).writePointer(data);
  return object;
}
entry('assignString', (object, text) => { counts.stringsMade++; const made = makeString(text.readCString()); object.add(8).writePointer(made.add(8).readPointer()); own.add(object.a); return object; });
entry('destroyString', object => { counts.stringsEnded++; object.add(8).writePointer(NULL); });
entry('destroyVariant', variant => { counts.variantsDestroyed++; if (variant.readU32() === 10 && own.has(variant.add(8).readPointer().a)) counts.ownStringVariantDestroyed++; variant.writeU32(9); variant.add(8).writePointer(NULL); });
entry('pthread_main_np', () => MAIN);
entry('read', (editor, dsp, group, key, out) => {
  out.writeU32(9); out.add(8).writePointer(NULL);
  if (readResult !== null) return readResult;
  const found = buffer[`${dsp}|${stringOf(group)}|${stringOf(key)}`];
  if (!found) return -4;
  const [tag, value] = found;
  out.writeU32(tag);
  const at = out.add(8);
  if (tag === 10) at.writePointer(makeString(value));
  else if (tag === 8) at.writeFloat(value);
  else if (tag === 4) at.writeS32(value);
  else if (tag === 11 || tag === 1) at.writeU8(value ? Number(value) : 0);
  else if (tag === 6 || tag === 7) mem.setBigInt64(at.a, BigInt(value), true);
  else at.writeU32(value);
  return 0;
});
entry('write', (editor, dsp, group, key, value, flags) => {
  const tag = value.readU32(), at = value.add(8);
  const raw = tag === 8 ? at.readFloat() : tag === 4 ? at.readS32() : tag === 11 ? at.readU8() : at.readU32();
  writes.push({dsp, group: stringOf(group), key: stringOf(key), tag, value: raw, flags});
  if (writeResult >= 0) buffer[`${dsp}|${stringOf(group)}|${stringOf(key)}`] = [tag, raw];
  return writeResult;
});
// The editor's vtable: +0x108 the write, +0x118 the read (as __ZTV20HelixEditorLibrarian+0x10 has them).
const editorTable = alloc(0x200);
editorTable.add(0x108).writePointer(addresses.get('write')); editorTable.add(0x118).writePointer(addresses.get('read'));
const selectorTable = alloc(16), sliderTable = alloc(16), stringTable = alloc(16);
addresses.set('stringTable', stringTable);
const S = {
  '__ZTV20HelixEditorLibrarian+0x10': editorTable,
  '__ZN20HelixEditorLibrarian18getEditBufferParamEiRK9L6VariantS2_RS0_': addresses.get('read'),
  '__ZN20HelixEditorLibrarian18setEditBufferParamEiRK9L6VariantS2_S2_j': addresses.get('write'),
  '__ZN9L6VariantD1Ev': addresses.get('destroyVariant'), '__ZTV8L6String+0x10': stringTable,
  '__ZN8L6StringaSEPKc': addresses.get('assignString'), '__ZN8L6StringD1Ev': addresses.get('destroyString'),
  '__ZTV27HXModelSelectViewController+0x10': selectorTable, '__ZTV17HXSliderParamView+0x10': sliderTable,
};
const symbols = {at: name => { if (!S[name]) throw new Error('unknown symbol ' + name); return S[name]; }};
const editor = alloc(0x400); editor.writePointer(editorTable);
const otherEditor = alloc(0x400); otherEditor.writePointer(alloc(16));
function inlineString(at, text) { at.writePointer(stringTable); at.add(8).writePointer(makeString(text).add(8).readPointer()); }
function controller(dsp, block) { const c = alloc(0x200); c.writePointer(selectorTable); c.add(0x60).writePointer(editor); c.add(0xf0).writeS32(dsp); inlineString(c.add(0xf8), block); return c; }
function slider(name, global = 0) { const s = alloc(0x200); s.writePointer(sliderTable); inlineString(s.add(0x180), name); s.add(0x194).writeU8(global); return s; }
globalThis.targetBindingRestoreAllowed = require(process.env.WIN).targetBindingRestoreAllowed;
const mac = require(process.env.MAC);
const result = {};
function attempt(fn) { try { return {value: fn()}; } catch (error) { return {error: String(error.message)}; } }
'''


@unittest.skipUnless(NODE, 'node is not installed')
class TheBinding(unittest.TestCase):
    def run_js(self, body):
        script = HARNESS + body + '\nconsole.log(JSON.stringify({result, counts, writes}));'
        env = {'WIN': str(SRC / 'target_binding.js'), 'MAC': str(SRC / 'target_binding_macos.js'), 'PATH': '/usr/bin:/bin'}
        output = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_a_variant_is_read_with_windows_tags(self):
        out = self.run_js(r'''
const v = alloc(16), text = o => 'text:' + o.a;
const read = (tag, write) => { v.writeU32(tag); write(v.add(8)); return mac.macBindingDecode(v, text); };
result.int = read(4, at => at.writeS32(-3));
result.small = read(1, at => { at.writeU32(0x0B6E0012); });
result.uint = read(5, at => at.writeU32(7));
result.float = read(8, at => at.writeFloat(0.5));
result.int64 = read(6, at => mem.setBigInt64(at.a, 5n, true));
result.bool = read(11, at => at.writeU8(1));
result.string = read(10, at => at.writePointer(new P(64)));
result.bad = attempt(() => read(3, () => {}));
result.encode = [[8, 3], [11, true], [4, -2.6], [5, -1], [5, 3.4]].map(([t, x]) => mac.macBindingEncode(t, x));
''')['result']
        self.assertEqual(out['int'], {'type': 4, 'value': -3})
        self.assertEqual(out['small'], {'type': 1, 'value': 0x12})           # (only the low byte, as on Windows)
        self.assertEqual(out['uint'], {'type': 5, 'value': 7})
        self.assertEqual(out['float'], {'type': 8, 'value': 0.5})
        self.assertEqual(out['int64'], {'type': 6, 'value': 5})
        self.assertEqual(out['bool'], {'type': 11, 'value': True})
        self.assertEqual(out['string'], {'type': 10, 'value': 'text:64'})
        self.assertEqual(out['bad'], {'error': 'NAM target binding: unsupported native parameter type 3'})
        self.assertIn('unsupported native parameter type ${type}', WIN)       # (peekTree reads that sentence on both)
        self.assertEqual(out['encode'], [{'type': 8, 'as': 'float', 'value': 3}, {'type': 11, 'as': 'u8', 'value': 1},
                                         {'type': 4, 'as': 's32', 'value': -3}, {'type': 5, 'as': 'u32', 'value': 0},
                                         {'type': 5, 'as': 'u32', 'value': 3}])

    def test_the_reads_of_a_block_not_shown(self):
        # 01B's NAM block (block4, DSP 0) on slot 3, its @enabled on; the Dyn block beside it; the preset's snapshot.
        out = self.run_js(r'''
buffer = {'0|block4|@model': [10, 'HD2_AmpNAMLite'], '0|block4|Index': [5, 3], '0|block4|@enabled': [11, 1],
  '0|block1|@model': [10, 'HD2_CompressorDeluxeComp'], '0|block2|@model': [10, 'HD2_ImpulseResponse1024'],
  '0|block2|Index': [8, 10], '-1|global|@current_snapshot': [5, 1], '-1|snapshot1|@name': [10, 'LEAD'],
  '-1|controller|dsp0.block4.Drive.@controller': [3, 0]};
const b = mac.installTargetBindingMac({supportedEngines: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal']}, symbols);
result.slot = b.peekSlot(editor, 0, 'block4');
result.notNam = b.peekSlot(editor, 0, 'block1');
result.irSlot = b.peekSlot(editor, 0, 'block2');
result.model = b.peekModel(editor, 0, 'block4');
result.noIndex = b.peekModel(editor, 0, 'block1');
result.ir = b.peekModel(editor, 0, 'block2');
result.enabled = b.peekValue(editor, 0, 'block4', '@enabled');
result.missing = b.peekValue(editor, 0, 'block4', 'Drive');
result.snapshot = b.peekGlobal(editor, 'global', '@current_snapshot');
result.name = b.peekGlobal(editor, 'snapshot1', '@name');
result.tree = b.peekTree(editor, 'controller', 'dsp0.block4.Drive.@controller');
result.refused = [b.peekSlot(editor, 2, 'block4'), b.peekSlot(editor, 0, 'chain4'), b.peekValue(editor, 0, 'block4', 'x;y'),
  b.peekGlobal(editor, 'snapshot8', '@name'), b.peekSlot(otherEditor, 0, 'block4'), b.peekSlot(NULL, 0, 'block4')];
readResult = -8002;
result.noContext = b.peekSlot(editor, 0, 'block4');
''')
        out, counts = out['result'], out['counts']
        self.assertEqual(out['slot'], 3)
        self.assertIsNone(out['notNam'])
        self.assertIsNone(out['irSlot'])                                    # (peekSlot: NAM engines only)
        self.assertEqual(out['model'], {'model': 'HD2_AmpNAMLite', 'index': 3})
        self.assertEqual(out['noIndex'], {'model': 'HD2_CompressorDeluxeComp', 'index': None})
        self.assertEqual(out['ir'], {'model': 'HD2_ImpulseResponse1024', 'index': 10})
        self.assertIs(out['enabled'], True)
        self.assertNotIn('missing', out)                                    # (undefined: not there)
        self.assertEqual((out['snapshot'], out['name']), (1, 'LEAD'))
        self.assertEqual(out['tree'], {'unsupportedType': 3})
        self.assertEqual(out['refused'], [None, None, None, None, None, None])
        self.assertIsNone(out['noContext'])
        # Every string this script made is ended with ~L6String, never ~L6Variant; every read's result with ~L6Variant.
        self.assertGreater(counts['stringsMade'], 20)
        self.assertEqual(counts['stringsMade'], counts['stringsEnded'])
        self.assertEqual(counts['ownStringVariantDestroyed'], 0)
        self.assertEqual(counts['variantsDestroyed'], counts['stringsMade'] // 2)

    def test_set_index_writes_one_undo_step_with_the_stored_tag(self):
        out = self.run_js(r'''
buffer = {'0|block4|@model': [10, 'HD2_AmpNAMLite'], '0|block4|Index': [5, 3],
  '1|block2|@model': [10, 'HD2_ImpulseResponse2048'], '1|block2|Index': [8, 7], '0|block1|@model': [10, 'HD2_DistKlone']};
const b = mac.installTargetBindingMac({}, symbols);
result.nam = attempt(() => b.setIndex(editor, 0, 'block4', 10));
result.after = b.peekSlot(editor, 0, 'block4');
result.ir = attempt(() => b.setIndex(editor, 1, 'block2', 11, 0));
result.refusals = [attempt(() => b.setIndex(editor, 0, 'block4', 128)), attempt(() => b.setIndex(editor, 0, 'block4', 0)),
  attempt(() => b.setIndex(editor, 0, 'block1', 5)), attempt(() => b.setIndex(otherEditor, 0, 'block4', 5)),
  attempt(() => b.setIndex(editor, 0, 'split', 5))];
MAIN = 0;
result.offMain = attempt(() => b.setIndex(editor, 0, 'block4', 3));
MAIN = 1; writeResult = -4;
result.rejected = attempt(() => b.setIndex(editor, 0, 'block4', 3));
''')
        out, writes = out['result'], out['writes']
        self.assertEqual(out['nam'], {'value': True})
        self.assertEqual(out['after'], 10)
        self.assertEqual(out['ir'], {'value': True})
        self.assertEqual(writes[0], {'dsp': 0, 'group': 'block4', 'key': 'Index', 'tag': 5, 'value': 10,
                                     'flags': 0x80000000})
        self.assertEqual(writes[1], {'dsp': 1, 'group': 'block2', 'key': 'Index', 'tag': 8, 'value': 11, 'flags': 0})
        self.assertEqual([r['error'] for r in out['refusals']],
                         ['NAM target binding: unsupported block or slot'] * 2 +
                         ['NAM target binding: not a NAM or IR block'] + ['NAM target binding: unsupported block or slot'] * 2)
        self.assertEqual(out['offMain'], {'error': "NAM target binding: not on HX Edit's main thread"})
        self.assertEqual(out['rejected'], {'error': 'NAM target binding: write was rejected (-4)'})
        self.assertEqual(len(writes), 3)                                    # (nothing written for a refusal)
        for sentence in ('unsupported block or slot', 'not a NAM or IR block', 'write was rejected ('):
            self.assertIn(sentence, WIN)

    def test_capture_read_and_restore_as_windows_does_them(self):
        out = self.run_js(r'''
buffer = {'0|block4|@model': [10, 'HD2_AmpNAMLite'], '0|block4|Index': [5, 3]};
const b = mac.installTargetBindingMac({}, symbols);
const c = controller(0, 'block4'), m = slider('Index');
const binding = attempt(() => b.capture(c, m, {context: 7, slot: 3})).value;
result.binding = JSON.parse(JSON.stringify(binding));   // (as captured: release marks it invalid)
buffer['0|block4|Index'] = [5, 128];                       // (the preview plays from 128)
result.read = b.read(binding, {context: 7});
result.wrongContext = attempt(() => b.restore(binding, 3, {context: 8, expectedSlot: 128}));
result.restored = attempt(() => b.restore(binding, 3, {context: 7, expectedSlot: 128}));
result.after = b.read(binding, {context: 7});
result.notOnPreview = attempt(() => b.restore(binding, 3, {context: 7, expectedSlot: 128}));
b.release(binding);
result.released = attempt(() => b.read(binding, {context: 7}));
result.refusals = [
  attempt(() => b.capture(c, m, {context: 7, slot: 4})),
  attempt(() => b.capture(c, slider('Gain'), {context: 7, slot: 3})),
  attempt(() => b.capture(c, slider('Index', 1), {context: 7, slot: 3})),
  attempt(() => b.capture(controller(2, 'block4'), m, {context: 7, slot: 3})),
  attempt(() => b.capture(m, m, {context: 7, slot: 3})),
  attempt(() => b.capture(c, c, {context: 7, slot: 3})),
  attempt(() => b.capture(c, m, {context: 7, slot: 128})),
];
buffer['0|block4|@model'] = [10, 'HD2_DistKlone'];
result.otherModel = attempt(() => b.capture(c, m, {context: 7, slot: 3}));
''')
        out, writes = out['result'], out['writes']
        self.assertEqual(out['binding'], {'valid': True, 'dsp': 0, 'blockName': 'block4', 'parameter': 'Index',
                                          'engine': 'HD2_AmpNAMLite', 'originalSlot': 3, 'context': 7})
        self.assertEqual(out['read'], {'slot': 128, 'valueType': 5, 'engine': 'HD2_AmpNAMLite'})
        self.assertEqual(out['wrongContext'], {'error': 'NAM target binding: expired context'})
        self.assertEqual(out['restored'], {'value': True})
        self.assertEqual(writes, [{'dsp': 0, 'group': 'block4', 'key': 'Index', 'tag': 5, 'value': 3,
                                   'flags': 0x80000000}])
        self.assertEqual(out['after']['slot'], 3)
        self.assertEqual(out['notOnPreview'], {'error': 'NAM target binding: preview ownership or original value changed'})
        self.assertEqual(out['released'], {'error': 'NAM target binding: expired context'})
        self.assertEqual([r['error'] for r in out['refusals']], [
            'NAM target binding: selected slider and addressed block disagree',
            'NAM target binding: unsupported block or parameter identity',
            'NAM target binding: global parameter cannot be bound as a block',
            'NAM target binding: unsupported block or parameter identity',
            'NAM target binding: unknown model selector',
            'NAM target binding: unknown Model slider',
            'NAM target binding: capture requires a permanent original slot and context'])
        self.assertEqual(out['otherModel'], {'error': 'NAM target binding: block is no longer a supported NAM engine'})
        for error in [r['error'] for r in out['refusals']] + [out['otherModel']['error']]:
            self.assertIn(error.split(': ', 1)[1], WIN)

    def test_the_api_is_the_windows_api_for_what_this_slice_ports(self):
        names = re.search(r"return \{([^}]*)\};\n\}\n\nif \(typeof module", MAC).group(1)
        windows = re.search(r"return \{ capture, read, restore, release, ([^}]*)\};\n\}", WIN).group(1)
        mac = {name.strip() for name in names.split(',')}
        self.assertEqual(mac, {'capture', 'read', 'restore', 'release', 'peekSlot', 'peekModel', 'peekValue',
                               'peekGlobal', 'peekTree', 'setIndex'})
        self.assertTrue(mac <= {'capture', 'read', 'restore', 'release'} | {n.strip() for n in windows.split(',')})


class TheWiring(unittest.TestCase):
    def test_the_launcher_loads_and_installs_it_optionally(self):
        self.assertIn("VIEW_SCRIPTS = ('native_mac.js', 'target_binding.js', 'target_binding_macos.js', 'nam_view.js', "
                      "'nam_import.js',\n                'tone_macos.js')", LAUNCHER)
        install = LAUNCHER.index('"try { targetBinding = installTargetBindingMac("')
        self.assertLess(LAUNCHER.index('namView = installNamView('), install)
        self.assertLess(install, LAUNCHER.index("reason: 'target-binding', stage: 'unavailable'"))
        self.assertLess(install, LAUNCHER.index('json.dumps(tone_options or {})}, targetBinding);'))
        self.assertIn("{json.dumps({'supportedEngines': list(NAM_ENGINES)})}", LAUNCHER)
        # (Windows' own installTargetBinding never runs on the Mac: it throws off x86)
        self.assertNotIn('installTargetBinding(', LAUNCHER.replace('installTargetBindingMac(', ''))

    def test_tone_macos_uses_only_the_give_back_calls(self):
        # (3-1: reads only; 3-2 adds the give-back's capture / read / restore / release and the by-name setIndex)
        self.assertIn('function installToneMac(nam, options = {}, binding = null) {', TONE)
        uses = set(re.findall(r'binding\.([A-Za-z]+)\(', TONE))
        self.assertEqual(uses, {'peekModel', 'peekSlot', 'capture', 'read', 'restore', 'release', 'setIndex'})
        self.assertIn('typedCheck: toneTypedCheck(typed, seen.slot, state.blockModel)', TONE)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_trace_says_whether_the_binding_agrees(self):
        start = TONE.index('function toneTypedCheck(')
        piece = TONE[start:TONE.index('\n}\n', start) + 3]
        script = piece + r'''
console.log(JSON.stringify([
  toneTypedCheck({slot: 3, model: 'HD2_AmpNAMLite'}, 3, 'HD2_AmpNAMLite'),
  toneTypedCheck({slot: 3, model: 'HD2_AmpNAMLite'}, 3, null),
  toneTypedCheck({slot: 10, model: 'HD2_AmpNAMLite'}, 3, 'HD2_AmpNAMLite'),
  toneTypedCheck({slot: 3, model: 'HD2_AmpNAMPedal'}, 3, 'HD2_AmpNAMLite'),
  toneTypedCheck(null, 3, 'HD2_AmpNAMLite'),
  toneTypedCheck({slot: null, model: 'HD2_AmpNAMLite'}, 3, 'HD2_AmpNAMLite')]));'''
        output = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(json.loads(output.stdout), ['agrees', 'agrees', 'differs', 'differs', 'unread', 'unread'])


if __name__ == '__main__':
    unittest.main()
