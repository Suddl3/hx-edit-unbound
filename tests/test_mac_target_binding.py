"""Mac phase 3, slice 3-1: the typed EditBuffer binding on the Mac (target_binding_macos.js), target_binding.js's API
with its entries named: HelixEditorLibrarian::getEditBufferParam / setEditBufferParam, L6Variant's tags, a string
Variant built as HX Edit builds one inline. The replays run the binding against a small model of HX Edit's memory and
of those two entries (docs/MAC-PLAN.md, slice 3-1's mapping)."""

import json
import os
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
const counts = {stringsMade: 0, stringsEnded: 0, variantsDestroyed: 0, ownStringVariantDestroyed: 0, heapMade: 0, heapEnded: 0,
  foreignDeleted: 0};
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
entry('assignString', (object, text) => { if (!heap.has(object.a)) counts.stringsMade++; const made = makeString(text.readCString()); object.add(8).writePointer(made.add(8).readPointer()); own.add(object.a); return object; });
entry('destroyString', object => { counts.stringsEnded++; object.add(8).writePointer(NULL); });
// (slice 3-3b: objects from operator new are HX Edit's heap; ~L6Variant deletes such an object. One in this script's
// memory deleted by HX Edit is counted as foreignDeleted: that would be a crash.)
const heap = new Set();
entry('_Znwm', size => { const p = alloc(Number(size)); heap.add(p.a); counts.heapMade++; return p; });
function deleteHeld(variant) {
  const tag = variant.readU32(), object = variant.add(8).readPointer();
  if (tag >= 10 && tag <= 14 && !object.isNull()) { if (heap.has(object.a)) { heap.delete(object.a); counts.heapEnded++; } else counts.foreignDeleted++; }
}
entry('destroyVariant', variant => { counts.variantsDestroyed++; const object = variant.add(8).readPointer().a; if (variant.readU32() === 10 && heap.has(object)) deleteHeld(variant); else if (variant.readU32() === 10 && own.has(object)) counts.ownStringVariantDestroyed++; variant.writeU32(9); variant.add(8).writePointer(NULL); });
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
  const raw = tag === 10 ? stringOf(value) : tag === 8 ? at.readFloat() : tag === 4 ? at.readS32() : tag === 11 ? at.readU8() : at.readU32();
  writes.push({dsp, group: stringOf(group), key: stringOf(key), tag, value: raw, flags});
  if (writeResult >= 0) buffer[`${dsp}|${stringOf(group)}|${stringOf(key)}`] = [tag, raw];
  return writeResult;
});
// The editor's undo (slice 3-3a): the begin / end of one step, Undo / Redo, the record's operation at the position.
const undoLog = [];
let undoOps = 0, redoOps = 0, undoResult = 0;
entry('begin', (editor, flags) => { undoLog.push(['begin', flags >>> 0]); return 0; });
entry('end', (editor, outcome) => { undoLog.push(['end', outcome]); return 0; });
entry('undo', editor => { undoLog.push(['undo']); return undoResult; });
entry('redo', editor => { undoLog.push(['redo']); return undoResult; });
entry('operation', (editor, redo) => redo ? redoOps : undoOps);
// The look sync's: HX Edit's modified flag (vtable +0xc8) and its undo clear (called by name).
entry('modified', (editor, on) => { undoLog.push(['modified', on]); });
entry('clear', editor => { undoLog.push(['clear', editor.a]); });
// The chain edits (slice 3-3b): move, add, remove, copy, paste, can-paste over the blocks' @path / @position in the
// buffer. The add replaces its item as HX Edit's does: the held object deleted, then a new string (the new name, or "").
const chainLog = [];
let addResult = 0, moveResult = 0, removeResult = 0, copyResult = 0, pasteResult = 0, pasteTakes = true;
let canPaste = (store, dsp, cell, flags) => 0, copied = null;
const cellOf = v => ({tag: v.readU32(), value: v.add(8).readU32()});
function blocksOf(dsp) { return Object.keys(buffer).filter(k => k.startsWith(dsp + '|block') && k.endsWith('|@model')).map(k => k.split('|')[1]); }
function freeName(dsp) { for (let n = 0; ; n++) if (!buffer[`${dsp}|block${n}|@model`]) return 'block' + n; }
function place(dsp, name, path, position) { buffer[`${dsp}|${name}|@path`] = [4, path]; buffer[`${dsp}|${name}|@position`] = [4, position]; }
function drop(dsp, name) { for (const k of Object.keys(buffer)) if (k.startsWith(`${dsp}|${name}|`)) delete buffer[k]; }
function heldString(text) { const object = makeString(text); heap.add(object.a); counts.heapMade++; return object; }
entry('add', (editor, dsp, item, cell, flags) => {
  const symbol = stringOf(item), at = cellOf(cell);
  chainLog.push({op: 'add', dsp, item: symbol, cellTag: at.tag, cell: at.value, flags: flags >>> 0});
  let made = '';
  if (addResult >= 0 && !['split', 'join'].includes(symbol)) {
    made = freeName(dsp);
    buffer[`${dsp}|${made}|@model`] = [10, symbol];
    if (/NAM|ImpulseResponse/.test(symbol)) buffer[`${dsp}|${made}|Index`] = [5, 1];
    place(dsp, made, at.value >>> 16, at.value & 0xffff);
  } else if (addResult >= 0) made = symbol;
  deleteHeld(item);
  item.writeU32(10); item.add(8).writePointer(heldString(made));
  return addResult;
});
entry('move', (editor, dsp, item, cell, flags) => {
  const name = stringOf(item), at = cellOf(cell);
  chainLog.push({op: 'move', dsp, item: name, cellTag: at.tag, cell: at.value, flags: flags >>> 0});
  if (moveResult >= 0 && /^block/.test(name)) place(dsp, name, at.value >>> 16, at.value & 0xffff);
  return moveResult;
});
entry('remove', (editor, dsp, item, flags) => {
  const name = stringOf(item);
  chainLog.push({op: 'remove', dsp, item: name, flags: flags >>> 0});
  if (removeResult >= 0 && /^block/.test(name)) drop(dsp, name);
  return removeResult;
});
entry('copy', (editor, store, dsp, item) => {
  chainLog.push({op: 'copy', store, dsp, item: stringOf(item)});
  copied = {dsp, name: stringOf(item)};
  return copyResult;
});
entry('canPaste', (editor, store, dsp, cell, flags) => {
  const at = cellOf(cell);
  chainLog.push({op: 'canPaste', store, dsp, cellTag: at.tag, cell: at.value, flags: flags >>> 0});
  return canPaste(store, dsp, at.value, flags);
});
entry('paste', (editor, store, dsp, cell, flags) => {
  const at = cellOf(cell);
  chainLog.push({op: 'paste', store, dsp, cellTag: at.tag, cell: at.value, flags: flags >>> 0});
  if (pasteResult >= 0 && copied) {
    const made = freeName(dsp);
    buffer[`${dsp}|${made}|@model`] = buffer[`${copied.dsp}|${copied.name}|@model`];
    place(dsp, made, at.value >>> 16, at.value & 0xffff);
    if (pasteTakes && (flags & 0x100)) drop(copied.dsp, copied.name);
  }
  return pasteResult;
});
// The editor's vtable: +0x108 the write, +0x118 the read, +0x1b0..+0x1d0 the undo entries (as
// __ZTV20HelixEditorLibrarian+0x10 has them).
const editorTable = alloc(0x200);
editorTable.add(0x108).writePointer(addresses.get('write')); editorTable.add(0x118).writePointer(addresses.get('read'));
editorTable.add(0x1b0).writePointer(addresses.get('begin')); editorTable.add(0x1b8).writePointer(addresses.get('end'));
editorTable.add(0x1c0).writePointer(addresses.get('undo')); editorTable.add(0x1c8).writePointer(addresses.get('redo'));
editorTable.add(0x1d0).writePointer(addresses.get('operation')); editorTable.add(0xc8).writePointer(addresses.get('modified'));
for (const [slot, name] of [[0x148, 'move'], [0x158, 'add'], [0x168, 'remove'], [0x178, 'copy'], [0x190, 'paste'], [0x198, 'canPaste']]) {
  editorTable.add(slot).writePointer(addresses.get(name));
}
const selectorTable = alloc(16), sliderTable = alloc(16), stringTable = alloc(16);
addresses.set('stringTable', stringTable);
const S = {
  '__ZTV20HelixEditorLibrarian+0x10': editorTable,
  '__ZN20HelixEditorLibrarian18getEditBufferParamEiRK9L6VariantS2_RS0_': addresses.get('read'),
  '__ZN20HelixEditorLibrarian18setEditBufferParamEiRK9L6VariantS2_S2_j': addresses.get('write'),
  '__ZN9L6VariantD1Ev': addresses.get('destroyVariant'), '__ZTV8L6String+0x10': stringTable,
  '__ZN8L6StringaSEPKc': addresses.get('assignString'), '__ZN8L6StringD1Ev': addresses.get('destroyString'),
  '__ZTV27HXModelSelectViewController+0x10': selectorTable, '__ZTV17HXSliderParamView+0x10': sliderTable,
  '__ZN20HelixEditorLibrarian22beginCompoundOperationEj': addresses.get('begin'),
  '__ZN20HelixEditorLibrarian20endCompoundOperationEi': addresses.get('end'),
  '__ZN20HelixEditorLibrarian14undoEditBufferEv': addresses.get('undo'),
  '__ZN20HelixEditorLibrarian14redoEditBufferEv': addresses.get('redo'),
  '__ZN20HelixEditorLibrarian27getCurrentUndoRedoOperationEb': addresses.get('operation'),
  '__ZN20HelixEditorLibrarian21setEditBufferModifiedEb': addresses.get('modified'),
  '__ZN20HelixEditorLibrarian14clearUndoStackEv': addresses.get('clear'),
  '__ZN20HelixEditorLibrarian18moveEditBufferItemEiRK9L6VariantS2_j': addresses.get('move'),
  '__ZN20HelixEditorLibrarian17addEditBufferItemEiR9L6VariantRKS0_j': addresses.get('add'),
  '__ZN20HelixEditorLibrarian20removeEditBufferItemEiRK9L6Variantj': addresses.get('remove'),
  '__ZN20HelixEditorLibrarian18copyEditBufferItemEjiRK9L6Variant': addresses.get('copy'),
  '__ZN20HelixEditorLibrarian19pasteEditBufferItemEjiRK9L6Variantj': addresses.get('paste'),
  '__ZN20HelixEditorLibrarian22canPasteEditBufferItemEjiRK9L6Variantj': addresses.get('canPaste'),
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
        script = HARNESS + body + '\nconsole.log(JSON.stringify({result, counts, writes, undoLog, chainLog}));'
        env = {'WIN': str(SRC / 'target_binding.js'), 'MAC': str(SRC / 'target_binding_macos.js'), 'PATH': '/usr/bin:/bin'}
        # (Node on Windows aborts without SystemRoot: its random source needs it)
        env.update({name: os.environ[name] for name in ('SYSTEMROOT',) if name in os.environ})
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30, env=env)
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

    def test_a_number_a_snapshot_change_brought_is_read_and_written(self):
        # HX Edit keeps a NAM block's Index as a 64-bit whole number (6 or 7) once a snapshot change brought it (seen on
        # Windows with a Floor, 2026-12-23): read as any other, written back as the plain whole number (4) its own slider
        # writes, as target_binding.js slotKind / writeKind have it. A 64-bit value that is no whole number stays refused.
        out = self.run_js(r'''
const wide = (type, n) => ({'0|block4|@model': [10, 'HD2_AmpNAMLite'], '0|block4|Index': [type, n]});
const b = mac.installTargetBindingMac({supportedEngines: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal']}, symbols);
result.wide = [6, 7].map(type => {
  buffer = wide(type, 3);
  const out = {slot: b.peekSlot(editor, 0, 'block4'), model: b.peekModel(editor, 0, 'block4')};
  out.set = attempt(() => b.setIndex(editor, 0, 'block4', 10));
  out.after = b.peekSlot(editor, 0, 'block4');
  buffer = wide(type, 3);
  out.value = attempt(() => b.setValue(editor, 0, 'block4', 'Index', 11, 'single'));
  buffer = wide(type, 3);
  out.part = attempt(() => b.setValue(editor, 0, 'block4', 'Index', 2.5, 'single'));
  out.swap = attempt(() => b.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMPedal', 12));
  return out;
});
result.kinds = [mac.macStoredType(6, 5, 3), mac.macStoredType(7, 5, 3), mac.macStoredType(7, 5, 3.5), mac.macStoredType(7, true, 3),
  mac.macStoredType(7, 5.5, 3), mac.macStoredType(5, 5, 3), mac.macStoredType(8, 5.5, 3), mac.macStoredType(10, 5, 'x')];
buffer = wide(7, 0x400C000000000000n);     // (3.5 as a double: HX Edit's 64-bit kinds hold either)
result.odd = [b.peekSlot(editor, 0, 'block4'), b.peekModel(editor, 0, 'block4').index, attempt(() => b.setIndex(editor, 0, 'block4', 10))];
''')
        r, w = out['result'], out['writes']
        for got in r['wide']:
            self.assertEqual((got['slot'], got['model']), (3, {'model': 'HD2_AmpNAMLite', 'index': 3}))
            self.assertEqual((got['set'], got['after'], got['value'], got['swap']), ({'value': True}, 10, {'value': True}, {'value': True}))
            self.assertEqual(got['part'], {'error': 'NAM target binding: value does not fit the stored type'})
        self.assertEqual([(x['key'], x['tag'], x['value']) for x in w],
                         [('Index', 4, 10), ('Index', 4, 11), ('@model', 10, 'HD2_AmpNAMPedal'), ('Index', 4, 12)] * 2)
        self.assertEqual(r['kinds'], [4, 4, None, None, None, 5, 8, None])
        self.assertEqual(r['odd'][:2], [None, None])
        self.assertIn('unexpected slot value', r['odd'][2]['error'])
        self.assertIn('const writeKind = type => type === 6 || type === 7 ? 4 : type;', WIN)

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
        # (3-1's reads and setIndex; 3-3a's values, snapshots, tree and undo: TheRestOfTheValues checks the whole set)
        self.assertTrue({'capture', 'read', 'restore', 'release', 'peekSlot', 'peekModel', 'peekValue', 'peekGlobal',
                         'peekTree', 'setIndex'} <= mac)
        # (slice 4-4: Level's natives, which Windows keeps in tone_view.js as level_view.js's adapter, are the Mac's only
        # additions)
        # (and selectBlock: the Mac's posted click can miss, focus_view.js focusClickMissed)
        level = {'editorReady', 'editBufferRead', 'editBufferWrite', 'saveEditBufferTo', 'selectBlock'}
        self.assertTrue(level <= mac)
        self.assertTrue(mac - level <= {'capture', 'read', 'restore', 'release'} | {n.strip() for n in windows.split(',')})


class TheWiring(unittest.TestCase):
    def test_the_launcher_loads_and_installs_it_optionally(self):
        self.assertIn("VIEW_SCRIPTS = ('native_mac.js', 'target_binding.js', 'target_binding_macos.js', 'nam_view.js', "
                      "'nam_import.js',\n                'tone_macos.js', 'focus_view.js', 'pane_macos.js', 'dsp_meter.js', "
                      "'dsp_meter_macos.js',\n                'setlists.js', 'setlists_macos.js', 'chain_macos.js')", LAUNCHER)
        install = LAUNCHER.index('"try { targetBinding = installTargetBindingMac("')
        self.assertLess(LAUNCHER.index('namView = installNamView('), install)
        self.assertLess(install, LAUNCHER.index("reason: 'target-binding', stage: 'unavailable'"))
        self.assertLess(install, LAUNCHER.index('json.dumps(tone_options or {})}, targetBinding);'))
        # (slice 8-3: with the launcher's binding_options, the NAM engines and fullBlock on a copy with the NAM Full)
        self.assertIn("{json.dumps(binding_options or {'supportedEngines': list(NAM_ENGINES)})}", LAUNCHER)
        # (Windows' own installTargetBinding never runs on the Mac: it throws off x86)
        self.assertNotIn('installTargetBinding(', LAUNCHER.replace('installTargetBindingMac(', ''))

    def test_tone_macos_uses_only_the_give_back_calls(self):
        # (3-1: reads only; 3-2 adds the give-back's capture / read / restore / release and the by-name setIndex)
        self.assertIn('function installToneMac(nam, options = {}, binding = null) {', TONE)
        uses = set(re.findall(r'binding\.([A-Za-z]+)\(', TONE))
        # (4-4: Level's natives, through toneLevelNative; 4-6: a version's block switch, knobs and roll back; 9-2: the NAM Full's
        # rules before a stored capture goes on a block)
        self.assertEqual(uses, {'peekModel', 'peekSlot', 'capture', 'read', 'restore', 'release', 'setIndex',
                                'editorReady', 'editBufferRead', 'editBufferWrite', 'saveEditBufferTo',
                                'peekValue', 'setModelCapture', 'setValues', 'undo', 'fullRefusal'})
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



@unittest.skipUnless(NODE, 'node is not installed')
class TheRestOfTheValues(unittest.TestCase):
    """Slice 3-3a: values, snapshots, the controller / footswitch tree, undo / redo, as target_binding.js has them."""
    run_js = TheBinding.run_js
    SETUP = r"""
const b = mac.installTargetBindingMac({supportedEngines: ['HD2_AmpNAMLite']}, symbols);
buffer = {'0|block0|Threshold': [8, -37.1], '0|block0|Ratio': [4, 4], '0|block0|@enabled': [11, 1],
  '0|block0|@model': [10, 'HD2_CompressorDeluxeComp'], '-1|global|@current_snapshot': [5, 0],
  '-1|snapshot0|@name': [10, 'SNAPSHOT 1'], '-1|controller|dsp0.block0.Threshold.@min': [8, 0],
  '-1|footswitch|dsp0.block0.@fs_index': [1, 2]};
"""

    def test_set_value_keeps_the_stored_type_and_windows_flags(self):
        out = self.run_js(self.SETUP + """
result.single = attempt(() => b.setValue(editor, 0, 'block0', 'Threshold', -20, 'single'));
result.drag = ['begin', 'move', 'move', 'end'].map((phase, i) => attempt(() => b.setValue(editor, 0, 'block0', 'Threshold', -20 - i, phase)));
result.refresh = attempt(() => b.setValue(editor, 0, 'block0', 'Threshold', -23, 'refresh'));
result.ratio = attempt(() => b.setValue(editor, 0, 'block0', 'Ratio', 2.4, 'single'));
result.bool = attempt(() => b.setValue(editor, 0, 'block0', '@enabled', false, 'single'));
result.misfit = attempt(() => b.setValue(editor, 0, 'block0', '@enabled', 3, 'single'));
result.model = attempt(() => b.setValue(editor, 0, 'block0', '@model', 1, 'single'));
result.phase = attempt(() => b.setValue(editor, 0, 'block0', 'Threshold', 1, 'later'));
result.place = attempt(() => b.setValue(editor, 2, 'block0', 'Threshold', 1, 'single'));
MAIN = 0;
result.offMain = attempt(() => b.setValue(editor, 0, 'block0', 'Threshold', 1, 'single'));
""")
        r, w = out['result'], out['writes']
        self.assertEqual(r['single'], {'value': True})
        self.assertEqual([x['flags'] for x in w[:6]], [0x80000000, 0x80000001, 0x80000003, 0x80000003, 0x80000002, 0x40000000])
        self.assertEqual({x['tag'] for x in w[:6]}, {8})
        self.assertEqual((w[6]['tag'], w[6]['value']), (4, 2))
        self.assertEqual((w[7]['tag'], w[7]['value']), (11, 0))
        for key, reason in (('misfit', 'value does not fit the stored type'), ('model', 'unsupported value write'),
                            ('phase', 'unsupported value write'), ('place', 'unsupported value write'),
                            ('offMain', "not on HX Edit's main thread")):
            self.assertEqual(r[key], {'error': 'NAM target binding: ' + reason}, key)
        self.assertEqual(len(w), 8)
        self.assertIn("fail('value does not fit the stored type')", WIN)

    def test_set_values_is_one_undo_step_then_a_refresh(self):
        out = self.run_js(self.SETUP + """
result.keys = attempt(() => b.setValues(editor, 0, 'block0', {Threshold: -30, Ratio: 3}));
result.index = attempt(() => b.setValues(editor, 0, 'block0', {Index: 3}));
result.none = attempt(() => b.setValues(editor, 0, 'block0', {}));
writeResult = -7;
result.refused = attempt(() => b.setValues(editor, 0, 'block0', {Threshold: -31}));
""")
        r, w, log = out['result'], out['writes'], out['undoLog']
        self.assertEqual(r['keys'], {'value': ['Threshold', 'Ratio']})
        self.assertEqual([(x['key'], x['flags']) for x in w[:4]],
                         [('Threshold', 0), ('Ratio', 0), ('Threshold', 0x40000000), ('Ratio', 0x40000000)])
        self.assertEqual(log[:2], [['begin', 0x80000000], ['end', 0]])
        self.assertEqual(r['index'], {'error': 'NAM target binding: unsupported values write'})
        self.assertEqual(r['none'], {'value': []})
        self.assertEqual(log[2:], [['begin', 0x80000000], ['end', -7]])        # (closed with the refusal: no step kept)
        self.assertEqual(r['refused'], {'error': 'NAM target binding: writing the knobs was rejected (-7)'})

    def test_snapshots_recall_and_rename(self):
        out = self.run_js(self.SETUP + """
result.recall = attempt(() => b.recallSnapshot(editor, 2));
result.recallBad = attempt(() => b.recallSnapshot(editor, 8));
result.rename = attempt(() => b.renameSnapshot(editor, 0, 'TEST 3-3'));
result.renamed = b.peekGlobal(editor, 'snapshot0', '@name');
result.same = attempt(() => b.renameSnapshot(editor, 0, 'TEST 3-3'));
result.long = attempt(() => b.renameSnapshot(editor, 0, 'ELEVEN CHAR'));
buffer['-1|global|@current_snapshot'] = [8, 0];
result.oddKind = attempt(() => b.recallSnapshot(editor, 1));
""")
        r, w = out['result'], out['writes']
        self.assertEqual(r['recall'], {'value': True})
        self.assertEqual(w[0], {'dsp': -1, 'group': 'global', 'key': '@current_snapshot', 'tag': 5, 'value': 2,
                                'flags': 0x80000000})
        self.assertEqual(r['recallBad'], {'error': 'NAM target binding: unsupported snapshot'})
        self.assertEqual(r['rename'], {'value': True})
        self.assertEqual([(x['group'], x['tag'], x['value'], x['flags']) for x in w[1:3]],
                         [('snapshot0', 10, 'TEST 3-3', 0x80000000), ('snapshot0', 10, 'TEST 3-3', 0x40000000)])
        self.assertEqual(r['renamed'], 'TEST 3-3')
        self.assertEqual(r['same'], {'value': True})
        self.assertEqual(len(w), 3)                                       # (the same name: nothing written)
        self.assertEqual(r['long'], {'error': 'NAM target binding: unsupported snapshot name'})
        self.assertEqual(r['oddKind'], {'error': 'NAM target binding: unexpected snapshot value'})
        self.assertEqual(out['counts']['ownStringVariantDestroyed'], 0)
        self.assertEqual(out['counts']['stringsMade'], out['counts']['stringsEnded'])

    def test_a_snapshots_colour_is_written_as_windows_writes_it(self):
        # (each kind HX Edit keeps a whole number in is read; the write is Windows' Variant(5, n), one undo step then a
        # refresh, read back)
        out = self.run_js(self.SETUP + """
Object.assign(buffer, {'-1|snapshot0|@ledcolor': [5, 0], '-1|snapshot1|@ledcolor': [7, 2], '-1|snapshot2|@ledcolor': [8, 2],
  '-1|snapshot3|@ledcolor': [4, 12], '-1|snapshot4|@ledcolor': [6, 3]});
result.set = attempt(() => b.setSnapshotColor(editor, 0, 8));
result.shown = b.peekGlobal(editor, 'snapshot0', '@ledcolor');
result.same = attempt(() => b.setSnapshotColor(editor, 0, 8));
result.wide = [attempt(() => b.setSnapshotColor(editor, 1, 11)), attempt(() => b.setSnapshotColor(editor, 4, 0))];
result.unsupported = [[-1, 1], [8, 1], [1.5, 1], [0, 12], [0, -1], [0, 1.5], [0, '2'], [0, true]].map(([i, c]) => attempt(() => b.setSnapshotColor(editor, i, c)));
result.unexpected = [2, 3].map(i => attempt(() => b.setSnapshotColor(editor, i, 1)));
result.missing = attempt(() => b.setSnapshotColor(editor, 6, 1));
result.other = attempt(() => b.setSnapshotColor(otherEditor, 0, 1));
MAIN = 0;
result.offMain = attempt(() => b.setSnapshotColor(editor, 0, 1));
MAIN = 1; writeResult = -4;
result.refused = attempt(() => b.setSnapshotColor(editor, 0, 2));
""")
        r, w = out['result'], out['writes']
        failed = lambda reason: {'error': 'NAM target binding: ' + reason}
        self.assertEqual(r['set'], {'value': True})
        self.assertEqual(w[:2], [{'dsp': -1, 'group': 'snapshot0', 'key': '@ledcolor', 'tag': 5, 'value': 8, 'flags': flags}
                                 for flags in (0x80000000, 0x40000000)])
        self.assertEqual(r['shown'], 8)
        self.assertEqual(r['same'], {'value': True})                       # (the same colour: nothing written)
        self.assertEqual(r['wide'], [{'value': True}, {'value': True}])
        self.assertEqual([(x['group'], x['tag'], x['value']) for x in w[2:6]],
                         [('snapshot1', 5, 11)] * 2 + [('snapshot4', 5, 0)] * 2)
        self.assertEqual(r['unsupported'], [failed('unsupported snapshot colour')] * 8)
        self.assertEqual(r['unexpected'], [failed('unexpected snapshot colour')] * 2)
        self.assertEqual(r['missing'], failed('read was rejected (-4)'))
        self.assertEqual(r['other'], failed('unsupported snapshot colour'))
        self.assertEqual(r['offMain'], failed("not on HX Edit's main thread"))
        self.assertEqual(r['refused'], failed("HX Edit refused the snapshot's colour (-4)"))
        self.assertEqual(len(w), 7)                                        # (the refused one: the first write only)
        self.assertEqual(out['counts']['ownStringVariantDestroyed'], 0)
        self.assertEqual(out['counts']['stringsMade'], out['counts']['stringsEnded'])
        for sentence in ('unsupported snapshot colour', 'unexpected snapshot colour', 'the snapshot kept its old colour'):
            self.assertIn(sentence, WIN)
            self.assertIn(sentence, MAC)

    def test_the_tree_keeps_windows_kinds(self):
        out = self.run_js(self.SETUP + """
result.enumWrite = attempt(() => b.writeTree(editor, 'footswitch', 'dsp0.block0.@fs_index', 3, 'enum'));
result.floatWrite = attempt(() => b.writeTree(editor, 'controller', 'dsp0.block0.Threshold.@min', 0.25, 'float'));
result.textWrite = attempt(() => b.writeTree(editor, 'footswitch', 'dsp0.block0.@fs_customlabel', 'DRIVE', 'text'));
result.group = attempt(() => b.writeTree(editor, 'snapshot0', '@name', 'X', 'text'));
result.kinds = [['enum', 8], ['float', 4], ['float', null], ['bool', 11], ['text', 10], ['text', null]].map(([k, s]) => mac.macTreeType(k, s));
""")
        r, w = out['result'], out['writes']
        self.assertEqual([(x['group'], x['tag'], x['value'], x['flags']) for x in w],
                         [('footswitch', 1, 3, 0), ('controller', 8, 0.25, 0), ('footswitch', 10, 'DRIVE', 0)])
        self.assertEqual(r['group'], {'error': 'NAM target binding: unsupported tree value'})
        self.assertEqual(r['kinds'], [1, 4, 8, 11, 10, 10])

    def test_undo_and_redo_through_the_named_entries(self):
        out = self.run_js(self.SETUP + """
result.nothing = [b.canUndo(editor), b.canRedo(editor)];
undoOps = 10;
result.some = [b.canUndo(editor), b.canRedo(editor)];
result.undo = attempt(() => b.undo(editor));
result.redo = attempt(() => b.redo(editor));
undoResult = -4;
result.refused = attempt(() => b.undo(editor));
result.other = [b.canUndo(otherEditor), attempt(() => b.undo(otherEditor))];
editorTable.add(0x1c0).writePointer(addresses.get('redo'));
result.swapped = attempt(() => b.undo(editor));
editorTable.add(0x1c0).writePointer(addresses.get('undo'));
MAIN = 0;
result.offMain = attempt(() => b.undo(editor));
""")
        r, log = out['result'], out['undoLog']
        self.assertEqual(r['nothing'], [False, False])
        self.assertEqual(r['some'], [True, False])
        self.assertEqual((r['undo'], r['redo']), ({'value': True}, {'value': True}))
        self.assertEqual(r['refused'], {'error': 'NAM target binding: undo was refused (-4)'})
        self.assertEqual(r['other'], [None, {'error': 'NAM target binding: no editor'}])
        self.assertEqual(r['swapped'], {'error': 'NAM target binding: unexpected editor undo entry'})
        self.assertEqual(r['offMain'], {'error': "NAM target binding: not on HX Edit's main thread"})
        self.assertEqual(log, [['undo'], ['redo'], ['undo']])

    def test_a_look_mark_is_one_empty_step_and_the_modified_flag(self):
        # (look sync, "lookMarksPreset": HX Edit for Mac's Save and unsaved name follow isEditBufferModified, not the undo
        # history as on Windows, so the step alone would not light them)
        out = self.run_js(self.SETUP + """
const index = editor.add(0x3fc);
index.writeS32(4);
impl.set(addresses.get('end').a, (e, outcome) => { undoLog.push(['end', outcome]); index.writeS32(5); return 0; });
result.mark = attempt(() => b.markChanged(editor));
result.other = attempt(() => b.markChanged(otherEditor));
MAIN = 0;
result.offMain = attempt(() => b.markChanged(editor));
MAIN = 1;
editorTable.add(0xc8).writePointer(addresses.get('undo'));
result.swapped = attempt(() => b.markChanged(editor));
""")
        r = out['result']
        self.assertEqual(r['mark'], {'value': [4, 5]})
        self.assertEqual(r['other'], {'error': 'NAM target binding: no editor'})
        self.assertEqual(r['offMain'], {'error': "NAM target binding: not on HX Edit's main thread"})
        self.assertEqual(r['swapped'], {'error': 'NAM target binding: unexpected editor set-modified entry'})
        # (the refused ones touched nothing: no step without the flag)
        self.assertEqual(out['undoLog'], [['begin', 0x80000000], ['end', 0], ['modified', 1]])
        self.assertEqual(out['writes'], [])

    def test_a_look_mark_that_made_no_step_leaves_the_preset_unmarked(self):
        out = self.run_js(self.SETUP + """
editor.add(0x3fc).writeS32(4);
result.mark = attempt(() => b.markChanged(editor));
""")
        self.assertEqual(out['result']['mark'], {'value': [4, 4]})
        self.assertEqual(out['undoLog'], [['begin', 0x80000000], ['end', 0]])

    def test_the_look_mark_is_taken_back_by_hx_edits_undo_clear(self):
        out = self.run_js(self.SETUP + """
result.clear = attempt(() => b.clearUndo(editor));
result.same = undoLog[0][1] === editor.a;
result.other = attempt(() => b.clearUndo(otherEditor));
MAIN = 0;
result.offMain = attempt(() => b.clearUndo(editor));
""")
        r = out['result']
        self.assertEqual((r['clear'], r['same']), ({'value': True}, True))
        self.assertEqual(r['other'], {'error': 'NAM target binding: no editor'})
        self.assertEqual(r['offMain'], {'error': "NAM target binding: not on HX Edit's main thread"})
        self.assertEqual([step[0] for step in out['undoLog']], ['clear'])     # (no Undo, and the flag left as it is)



@unittest.skipUnless(NODE, 'node is not installed')
class TheChainEdits(unittest.TestCase):
    """Slice 3-3b: the chain edits, as target_binding.js has them, through the editor's move / add / remove / copy /
    paste / can-paste entries (vtable +0x148..+0x198). The add's item is HX Edit's to replace: made with operator new and
    ended with ~L6Variant (docs/MAC-PLAN.md, 3-3b's scope)."""
    run_js = TheBinding.run_js
    # 01B: DSP 0 lane A Deluxe Comp, Minotaur, Teemah, Volume, NAM Lite (slot 3), Vintage Digital, Dyn Plate; DSP 1 empty.
    SETUP = r"""
const b = mac.installTargetBindingMac({supportedEngines: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal']}, symbols);
buffer = {'-1|global|@cursor_dsp': [4, 0]};
['HD2_CompressorDeluxeComp', 'HD2_DistMinotaur', 'HD2_DistTeemah', 'HD2_VolPanVol', 'HD2_AmpNAMLite',
 'HD2_DelayVintageDigital', 'HD2_ReverbDynPlate'].forEach((m, i) => { buffer[`0|block${i}|@model`] = [10, m]; place(0, 'block' + i, 0, i); });
buffer['0|block4|Index'] = [5, 3];
"""

    def check_strings(self, counts):
        # Nothing of this script's memory is ever deleted by HX Edit; every operator new'd item ended once.
        self.assertEqual(counts['foreignDeleted'], 0)
        self.assertEqual(counts['heapMade'], counts['heapEnded'])
        self.assertEqual(counts['ownStringVariantDestroyed'], 0)
        self.assertEqual(counts['stringsMade'], counts['stringsEnded'])

    def test_a_model_and_a_model_with_its_capture(self):
        out = self.run_js(self.SETUP + """
result.model = attempt(() => b.setModel(editor, 0, 'block0', 'HD2_CompressorRedSqueeze'));
result.split = attempt(() => b.setModel(editor, 0, 'split', 'HD2_AppDSPFlowSplitAB'));
result.splitOther = attempt(() => b.setModel(editor, 0, 'split', 'HD2_CompressorRedSqueeze'));
result.symbol = attempt(() => b.setModel(editor, 0, 'block0', 'x;y'));
result.capture = attempt(() => b.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMPedal', 10));
result.slot = b.peekSlot(editor, 0, 'block4');
result.engine = attempt(() => b.setModelCapture(editor, 0, 'block4', 'HD2_DistKlone', 10));
result.slot128 = attempt(() => b.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMLite', 128));
writeResult = -4;
result.rejected = attempt(() => b.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMLite', 3));
result.modelRejected = attempt(() => b.setModel(editor, 0, 'block0', 'HD2_CompressorDeluxeComp'));
""")
        r, w, log = out['result'], out['writes'], out['undoLog']
        self.assertEqual((r['model'], r['split']), ({'value': True}, {'value': True}))
        self.assertEqual([(x['group'], x['key'], x['tag'], x['value'], x['flags']) for x in w[:2]],
                         [('block0', '@model', 10, 'HD2_CompressorRedSqueeze', 0x80000000),
                          ('split', '@model', 10, 'HD2_AppDSPFlowSplitAB', 0x80000000)])
        self.assertEqual(r['splitOther'], {'error': 'NAM target binding: unsupported block or model'})
        self.assertEqual(r['symbol'], {'error': 'NAM target binding: unsupported block or model'})
        # setModelCapture: the model then the slot, flags 0, inside one undo step closed with the outcome
        self.assertEqual(r['capture'], {'value': True})
        self.assertEqual([(x['key'], x['tag'], x['value'], x['flags']) for x in w[2:4]],
                         [('@model', 10, 'HD2_AmpNAMPedal', 0), ('Index', 5, 10, 0)])
        self.assertEqual(r['slot'], 10)
        self.assertEqual(log[:2], [['begin', 0x80000000], ['end', 0]])
        self.assertEqual(r['engine'], {'error': 'NAM target binding: unsupported block, engine or slot'})
        self.assertEqual(r['slot128'], {'error': 'NAM target binding: unsupported block, engine or slot'})
        self.assertEqual(r['rejected'], {'error': 'NAM target binding: model change was rejected (-4)'})
        self.assertEqual(log[2:], [['begin', 0x80000000], ['end', -4]])     # (no slot written after a refused model)
        self.assertEqual([x['key'] for x in w[4:]], ['@model', '@model'])
        self.assertEqual(r['modelRejected'], {'error': 'NAM target binding: model change was rejected (-4)'})
        self.check_strings(out['counts'])
        for sentence in ('unsupported block or model', 'unsupported block, engine or slot', 'model change was rejected ('):
            self.assertIn(sentence, WIN)

    def test_a_version_switch_keeps_the_knobs_in_the_same_step(self):
        # (slice 9-3, target_binding.js setModelCapture's keep: HX Edit gives a new model its defaults; what the block had
        # and the new model has too, of the same kind, goes back inside the step, then once more to refresh the views)
        out = self.run_js(self.SETUP + """
const plain = impl.get(addresses.get('write').a), DEFAULTS = {Drive: [8, 5], Bass: [8, 5], '@enabled': [11, 1], Polarity: [7, 0], Index: [5, 1], ChVol: [8, 0.5]};
let refuse = '';
impl.set(addresses.get('write').a, (editor, dsp, group, key, value, flags) => {
  if (stringOf(key) === refuse) { writes.push({key: refuse, refused: true}); return -4; }
  const answer = plain(editor, dsp, group, key, value, flags);
  if (stringOf(key) === '@model' && answer >= 0) for (const [k, v] of Object.entries(DEFAULTS)) buffer[`${dsp}|${stringOf(group)}|${k}`] = [...v];
  return answer;
});
const v = mac.installTargetBindingMac({supportedEngines: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal']}, symbols);
const keep = {Drive: 7.5, Bass: 5, '@enabled': false, Polarity: 1, ChVol: true, Presence: 3, Index: 9, '@model': 1, 'x;y': 2};
result.kept = attempt(() => v.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMPedal', 10, keep));
result.after = ['Drive', 'Bass', '@enabled', 'Polarity', 'Index'].map(k => b.peekValue(editor, 0, 'block4', k));
const n = writes.length; result.count = n;
result.full = attempt(() => v.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMA2Full', 100, {}));
result.fullAlone = attempt(() => v.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMA2Full', 10));
result.fullEngine = attempt(() => v.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMEngine', 10, {}));
refuse = 'Drive';
result.knobRefused = attempt(() => v.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMLite', 3, keep));
""")
        r, w = out['result'], out['writes']
        self.assertEqual(r['kept'], {'value': ['Drive', '@enabled', 'Polarity']})
        self.assertEqual(r['after'], [7.5, 5, False, 1, 10])
        self.assertEqual([(x['key'], x['tag'], x['value'], x['flags']) for x in w[:r['count']]],
                         [('@model', 10, 'HD2_AmpNAMPedal', 0), ('Index', 5, 10, 0), ('Drive', 8, 7.5, 0), ('@enabled', 11, 0, 0),
                          ('Polarity', 4, 1, 0), ('Drive', 8, 7.5, 0x40000000), ('@enabled', 11, 0, 0x40000000),
                          ('Polarity', 4, 1, 0x40000000)])
        self.assertEqual(out['undoLog'], [['begin', 0x80000000], ['end', 0]] * 3)
        self.assertEqual(r['full'], {'value': []})
        self.assertEqual({r['fullAlone']['error'], r['fullEngine']['error']}, {'NAM target binding: unsupported block, engine or slot'})
        # (a knob HX Edit refuses stays on the new model's default: the switch itself holds)
        self.assertEqual(r['knobRefused'], {'value': ['@enabled', 'Polarity']})
        self.check_strings(out['counts'])

    def test_an_add_gives_hx_edit_an_item_it_may_replace(self):
        out = self.run_js(self.SETUP + """
result.add = attempt(() => b.addModel(editor, 0, 0, 7, 'HD2_EQParametric'));
result.addB = attempt(() => b.addModel(editor, 1, 1, 3, 'HD2_EQParametric'));
result.capture = attempt(() => b.addCapture(editor, 0, 0, 8, 'HD2_AmpNAMLite', 10));
result.captureSlot = b.peekSlot(editor, 0, result.capture.value);
result.split = attempt(() => b.restoreNode(editor, 0, 'split'));
result.join = attempt(() => b.restoreNode(editor, 0, 'join'));
result.refusals = [attempt(() => b.addModel(editor, 0, 0, 16, 'HD2_EQParametric')), attempt(() => b.addModel(editor, 0, 2, 1, 'HD2_EQParametric')),
  attempt(() => b.addCapture(editor, 0, 0, 9, 'HD2_DistKlone', 10)), attempt(() => b.restoreNode(editor, 0, 'inputB'))];
addResult = -4;
result.addRejected = attempt(() => b.addModel(editor, 0, 0, 9, 'HD2_EQParametric'));
result.captureRejected = attempt(() => b.addCapture(editor, 0, 0, 9, 'HD2_AmpNAMLite', 10));
result.joinRejected = attempt(() => b.restoreNode(editor, 0, 'join'));
""")
        r, w, log, chain = out['result'], out['writes'], out['undoLog'], out['chainLog']
        self.assertEqual((r['add'], r['addB']), ({'value': True}, {'value': True}))
        self.assertEqual(chain[0], {'op': 'add', 'dsp': 0, 'item': 'HD2_EQParametric', 'cellTag': 5, 'cell': 7,
                                    'flags': 0x80000000})
        self.assertEqual((chain[1]['dsp'], chain[1]['cell']), (1, 0x10003))
        # addCapture: the add (flags 0) and the new block's slot, one undo step; the new block's name returned
        self.assertEqual(r['capture'], {'value': 'block8'})
        self.assertEqual((chain[2]['item'], chain[2]['cell'], chain[2]['flags']), ('HD2_AmpNAMLite', 8, 0))
        self.assertEqual(w[0], {'dsp': 0, 'group': 'block8', 'key': 'Index', 'tag': 5, 'value': 10, 'flags': 0})
        self.assertEqual(r['captureSlot'], 10)
        self.assertEqual(log[:2], [['begin', 0x80000000], ['end', 0]])
        # restoreNode: "split" at place 0 and "join" at place 8 of lane A, one undo step each
        self.assertEqual([(c['item'], c['cell'], c['flags']) for c in chain[3:5]],
                         [('split', 0, 0x80000000), ('join', 8, 0x80000000)])
        self.assertEqual([x['error'] for x in r['refusals']],
                         ['NAM target binding: unsupported cell or model'] * 2 +
                         ['NAM target binding: unsupported cell, engine or slot', 'NAM target binding: unsupported routing item'])
        self.assertEqual(len(chain), 8)                                   # (nothing given to HX Edit for a refusal)
        self.assertEqual(r['addRejected'], {'error': 'NAM target binding: adding the block was rejected (-4)'})
        self.assertEqual(r['captureRejected'], {'error': 'NAM target binding: adding the block was rejected (-4)'})
        self.assertEqual(log[2:], [['begin', 0x80000000], ['end', -4]])
        self.assertEqual(r['joinRejected'], {'error': 'NAM target binding: HX Edit refused to put the mixer back (-4)'})
        self.assertEqual(len(w), 1)
        # every add's item came from operator new (8) and HX Edit put its own string in its place (8); each ended once
        self.assertEqual(out['counts']['heapMade'], 16)
        self.check_strings(out['counts'])
        for sentence in ('unsupported cell or model', 'unsupported cell, engine or slot', 'adding the block was rejected (',
                         'unsupported routing item', "HX Edit refused to put the ${which === 'join' ? 'mixer' : 'split'} back ("):
            self.assertIn(sentence, WIN)

    def test_remove_move_and_the_split_and_mixer(self):
        out = self.run_js(self.SETUP + """
result.move = attempt(() => b.moveBlock(editor, 0, 'block3', 1, 7));
result.moved = [b.peekValue(editor, 0, 'block3', '@path'), b.peekValue(editor, 0, 'block3', '@position')];
result.remove = attempt(() => b.removeBlock(editor, 0, 'block3'));
result.removed = b.peekModel(editor, 0, 'block3');
result.removeNode = attempt(() => b.removeNode(editor, 0, 'join'));
result.moveSplit = attempt(() => b.moveSplit(editor, 0, 'split', 8));
result.select = attempt(() => b.selectNode(editor, 1, 'join'));
result.refusals = [attempt(() => b.moveBlock(editor, 0, 'block2', 0, 8)), attempt(() => b.moveBlock(editor, 0, 'split', 0, 1)),
  attempt(() => b.removeBlock(editor, 0, 'join')), attempt(() => b.removeNode(editor, 0, 'outputB')),
  attempt(() => b.moveSplit(editor, 0, 'split', 9)), attempt(() => b.selectNode(editor, 0, 'block1'))];
removeResult = -4; moveResult = -4;
result.rejected = [attempt(() => b.removeBlock(editor, 0, 'block2')), attempt(() => b.moveBlock(editor, 0, 'block2', 0, 7)),
  attempt(() => b.removeNode(editor, 0, 'split')), attempt(() => b.moveSplit(editor, 0, 'join', 4))];
buffer['-1|global|@cursor_dsp'] = [8, 0];
result.oddCursor = attempt(() => b.selectNode(editor, 0, 'split'));
""")
        r, w, chain = out['result'], out['writes'], out['chainLog']
        self.assertEqual(chain[0], {'op': 'move', 'dsp': 0, 'item': 'block3', 'cellTag': 5, 'cell': 0x10007, 'flags': 0x80000000})
        self.assertEqual(r['moved'], [1, 7])
        self.assertEqual(chain[1], {'op': 'remove', 'dsp': 0, 'item': 'block3', 'flags': 0x80000000})
        self.assertIsNone(r['removed'])
        self.assertEqual(chain[2], {'op': 'remove', 'dsp': 0, 'item': 'join', 'flags': 0x80000000})
        self.assertEqual(chain[3], {'op': 'move', 'dsp': 0, 'item': 'split', 'cellTag': 5, 'cell': 8, 'flags': 0x80000000})
        # selectNode: @cursor_dsp (its own kind) then @cursor_group, flags 0: no undo step
        self.assertEqual(r['select'], {'value': True})
        self.assertEqual([(x['dsp'], x['group'], x['key'], x['tag'], x['value'], x['flags']) for x in w],
                         [(-1, 'global', '@cursor_dsp', 4, 1, 0), (-1, 'global', '@cursor_group', 10, 'join', 0)])
        self.assertEqual([x['error'] for x in r['refusals']], [
            'NAM target binding: unsupported block or place', 'NAM target binding: unsupported block or place',
            'NAM target binding: unsupported block', 'NAM target binding: unsupported routing item',
            'NAM target binding: unsupported split, mixer or gap', 'NAM target binding: unsupported split or mixer'])
        self.assertEqual([x['error'] for x in r['rejected']], [
            'NAM target binding: removing the block was rejected (-4)', 'NAM target binding: moving the block was rejected (-4)',
            "NAM target binding: HX Edit refused to change lane B's routing (-4)",
            'NAM target binding: moving the mixer was rejected (-4)'])
        self.assertEqual(r['oddCursor'], {'error': 'NAM target binding: unexpected cursor value'})
        self.assertEqual(len(chain), 8)
        self.check_strings(out['counts'])
        for error in [x['error'] for x in r['refusals']] + [r['oddCursor']['error']]:
            self.assertIn(error.split(': ', 1)[1], WIN)

    def test_a_block_is_selected_without_a_click(self):
        out = self.run_js(self.SETUP + """
result.select = attempt(() => b.selectBlock(editor, 0, 'block3'));
result.refused = [attempt(() => b.selectBlock(editor, 0, 'join')), attempt(() => b.selectBlock(editor, 2, 'block3'))];
buffer['-1|global|@cursor_dsp'] = [8, 0];
result.oddCursor = attempt(() => b.selectBlock(editor, 0, 'block3'));
""")
        r = out['result']
        self.assertEqual(r['select'], {'value': True})
        self.assertEqual([(x['dsp'], x['group'], x['key'], x['tag'], x['value'], x['flags']) for x in out['writes']],
                         [(-1, 'global', '@cursor_dsp', 4, 0, 0), (-1, 'global', '@cursor_group', 10, 'block3', 0)])
        self.assertEqual([x['error'] for x in r['refused']], ['NAM target binding: unsupported block'] * 2)
        self.assertEqual(r['oddCursor'], {'error': 'NAM target binding: unexpected cursor value'})
        self.check_strings(out['counts'])

    def test_insert_moves_the_blocks_after_then_adds_in_one_step(self):
        out = self.run_js(self.SETUP + """
const moves = [{name: 'block6', row: 0, col: 7}, {name: 'block5', row: 0, col: 6}];
result.insert = attempt(() => b.insertBlock(editor, 0, moves, 0, 5, 'HD2_AmpNAMLite', 10));
result.slot = b.peekSlot(editor, 0, result.insert.value);
result.plain = attempt(() => b.insertBlock(editor, 0, [], 1, 0, 'HD2_EQParametric'));
const before = chainLog.length;
result.taken = attempt(() => b.insertBlock(editor, 0, [{name: 'block1', row: 0, col: 2}], 0, 1, 'HD2_EQParametric'));
result.place = attempt(() => b.insertBlock(editor, 0, [], 0, 0, 'HD2_EQParametric'));
result.unknown = attempt(() => b.insertBlock(editor, 0, [{name: 'block20', row: 0, col: 9}], 0, 9, 'HD2_EQParametric'));
result.untouched = chainLog.length === before;
result.refusal = attempt(() => b.insertBlock(editor, 0, [], 0, 9, 'HD2_DistKlone', 10));
moveResult = -4;
result.rejected = attempt(() => b.insertBlock(editor, 0, [{name: 'block0', row: 0, col: 12}], 0, 13, 'HD2_EQParametric'));
""")
        r, w, log, chain = out['result'], out['writes'], out['undoLog'], out['chainLog']
        self.assertEqual(r['insert'], {'value': 'block7'})
        self.assertEqual([(c['op'], c['item'], c['cell'], c['flags']) for c in chain[:3]],
                         [('move', 'block6', 7, 0), ('move', 'block5', 6, 0), ('add', 'HD2_AmpNAMLite', 5, 0)])
        self.assertEqual(w[0], {'dsp': 0, 'group': 'block7', 'key': 'Index', 'tag': 5, 'value': 10, 'flags': 0})
        self.assertEqual(r['slot'], 10)
        self.assertEqual(r['plain'], {'value': 'block8'})
        self.assertEqual(len(w), 1)                                       # (no slot for a plain model)
        self.assertEqual((r['taken'], r['place'], r['unknown']), ({'value': None},) * 3)
        self.assertIs(r['untouched'], True)
        self.assertEqual(r['refusal'], {'error': 'NAM target binding: unsupported insert'})
        self.assertEqual(r['rejected'], {'error': 'NAM target binding: the insert was rejected (-4)'})
        self.assertEqual(log, [['begin', 0x80000000], ['end', 0], ['begin', 0x80000000], ['end', 0],
                               ['begin', 0x80000000], ['end', -4]])
        self.assertEqual(chain[-1]['op'], 'move')                         # (no add after a refused move)
        self.check_strings(out['counts'])

    def test_a_refused_add_puts_the_moved_blocks_back(self):
        # (HX Edit keeps no step for a refusal and puts nothing back: the binding moves the blocks back itself, in the
        # reverse order, inside the step, so the chain is as it was)
        out = self.run_js(self.SETUP + """
const moves = [{name: 'block6', row: 0, col: 7}, {name: 'block5', row: 0, col: 6}];
addResult = -8611;
result.refused = attempt(() => b.insertBlock(editor, 0, moves, 0, 5, 'HD2_AmpNAMLite', 10));
result.cells = [5, 6].map(k => [b.peekValue(editor, 0, 'block' + k, '@path'), b.peekValue(editor, 0, 'block' + k, '@position')]);
addResult = 0; moveResult = -4;
result.moveRefused = attempt(() => b.insertBlock(editor, 0, moves, 0, 5, 'HD2_EQParametric'));
""")
        r, log, chain = out['result'], out['undoLog'], out['chainLog']
        self.assertEqual(r['refused'], {'error': 'NAM target binding: the insert was rejected (-8611)'})
        self.assertEqual(r['cells'], [[0, 5], [0, 6]])
        self.assertEqual([(c['op'], c['item'], c['cell'], c['flags']) for c in chain[:5]],
                         [('move', 'block6', 7, 0), ('move', 'block5', 6, 0), ('add', 'HD2_AmpNAMLite', 5, 0),
                          ('move', 'block5', 5, 0), ('move', 'block6', 6, 0)])
        self.assertEqual(log[:2], [['begin', 0x80000000], ['end', -8611]])
        self.assertEqual(r['moveRefused'], {'error': 'NAM target binding: the insert was rejected (-4)'})
        self.check_strings(out['counts'])

    def test_a_block_across_the_paths(self):
        out = self.run_js(self.SETUP + """
result.across = attempt(() => b.moveAcross(editor, 0, 'block3', 1, 0, 2));
result.there = b.peekModel(editor, 1, 'block0');
result.gone = b.peekModel(editor, 0, 'block3');
const first = chainLog.length;
// lane B of a path with only lane A: the paste refused there, so on lane A's first free place, moved down later
canPaste = (store, dsp, cell) => (cell >>> 16) === 1 ? -4 : 0;
result.laneB = attempt(() => b.moveAcross(editor, 0, 'block2', 1, 1, 0));
const second = chainLog.length;
// a paste that leaves the block on its own path: removed there, inside the step
pasteTakes = false; canPaste = () => 0;
result.left = attempt(() => b.moveAcross(editor, 0, 'block1', 1, 0, 5));
result.leftGone = b.peekModel(editor, 0, 'block1');
const third = chainLog.length;
canPaste = () => -4;
result.refused = attempt(() => b.moveAcross(editor, 0, 'block0', 1, 0, 6));
result.refusals = [attempt(() => b.moveAcross(editor, 0, 'block0', 0, 0, 1)), attempt(() => b.moveAcross(editor, 0, 'join', 1, 0, 1)),
  attempt(() => b.moveAcross(editor, 0, 'block0', 1, 0, 8))];
result.split = [first, second, third];
""")
        r, log, chain = out['result'], out['undoLog'], out['chainLog']
        first, second, third = r['split']
        self.assertEqual(r['across'], {'value': True})
        self.assertEqual([(c['op'], c.get('store'), c['dsp'], c.get('item'), c.get('cell'), c.get('flags')) for c in chain[:first]],
                         [('copy', 2, 0, 'block3', None, None), ('canPaste', 2, 1, None, 2, 0), ('paste', 2, 1, None, 2, 0x100)])
        self.assertEqual(r['there']['model'], 'HD2_VolPanVol')
        self.assertIsNone(r['gone'])
        self.assertEqual(r['laneB'], {'value': {'down': 'block1', 'dsp': 1, 'from': 0, 'lane': 1, 'place': 0}})
        self.assertEqual([(c['op'], c.get('cell')) for c in chain[first:second]],
                         [('copy', None), ('canPaste', 0x10000), ('canPaste', 0), ('paste', 0)])
        self.assertEqual(r['left'], {'value': True})
        self.assertEqual([(c['op'], c['dsp'], c.get('item'), c.get('flags')) for c in chain[second:third]][-1],
                         ('remove', 0, 'block1', 0))
        self.assertIsNone(r['leftGone'])
        self.assertEqual(log, [['begin', 0x80000000], ['end', 0]] * 3)
        self.assertEqual(r['refused'], {'error': 'NAM target binding: the other path refused the block (-4)'})
        self.assertEqual([x['error'] for x in r['refusals']], ['NAM target binding: unsupported block or place'] * 3)
        self.check_strings(out['counts'])

    def test_every_entry_is_the_named_one_and_every_edit_on_the_main_thread(self):
        out = self.run_js(self.SETUP + """
const calls = {
  setModel: () => b.setModel(editor, 0, 'block0', 'HD2_CompressorRedSqueeze'),
  setModelCapture: () => b.setModelCapture(editor, 0, 'block4', 'HD2_AmpNAMLite', 10),
  addModel: () => b.addModel(editor, 0, 0, 9, 'HD2_EQParametric'),
  addCapture: () => b.addCapture(editor, 0, 0, 9, 'HD2_AmpNAMLite', 10),
  insertBlock: () => b.insertBlock(editor, 0, [], 0, 9, 'HD2_EQParametric'),
  removeBlock: () => b.removeBlock(editor, 0, 'block3'), moveBlock: () => b.moveBlock(editor, 0, 'block3', 0, 7),
  moveAcross: () => b.moveAcross(editor, 0, 'block3', 1, 0, 1), moveSplit: () => b.moveSplit(editor, 0, 'split', 3),
  selectNode: () => b.selectNode(editor, 0, 'split'), removeNode: () => b.removeNode(editor, 0, 'split'),
  restoreNode: () => b.restoreNode(editor, 0, 'split')};
MAIN = 0;
result.offMain = Object.fromEntries(Object.entries(calls).map(([k, f]) => [k, attempt(f)]));
result.offMainTouched = chainLog.length + writes.length + undoLog.length;
MAIN = 1;
const swap = (slot, other) => { const was = editorTable.add(slot).readPointer(); editorTable.add(slot).writePointer(addresses.get(other)); return was; };
const swapped = {};
for (const [slot, name, call] of [[0x148, 'move', 'moveBlock'], [0x158, 'add', 'addModel'], [0x168, 'remove', 'removeBlock'],
                                  [0x178, 'copy', 'moveAcross'], [0x190, 'paste', 'moveAcross'], [0x198, 'canPaste', 'moveAcross']]) {
  const was = swap(slot, 'undo'); swapped[name] = attempt(calls[call]); editorTable.add(slot).writePointer(was);
}
result.swapped = swapped;
result.other = attempt(() => b.removeBlock(otherEditor, 0, 'block3'));
""")
        r = out['result']
        self.assertEqual({k: v.get('error') for k, v in r['offMain'].items()},
                         {k: "NAM target binding: not on HX Edit's main thread" for k in r['offMain']})
        self.assertEqual(r['offMainTouched'], 0)
        self.assertEqual({k: v['error'] for k, v in r['swapped'].items()}, {
            'move': 'NAM target binding: unexpected editor move-block entry',
            'add': 'NAM target binding: unexpected editor add-block entry',
            'remove': 'NAM target binding: unexpected editor remove-block entry',
            'copy': 'NAM target binding: unexpected editor copy-block entry',
            'paste': 'NAM target binding: unexpected editor paste entry',
            'canPaste': 'NAM target binding: unexpected editor can-paste entry'})
        self.assertEqual(r['other'], {'error': 'NAM target binding: unsupported block'})

    def test_the_api_is_windows_whole(self):
        win = re.search(r'return \{ (capture[^}]*)\};', WIN).group(1)
        windows = {name.strip() for name in win.replace('\n', ' ').split(',') if name.strip()}
        mac = re.search(r'return \{(capture[^}]*)\};', MAC).group(1)
        # (4-4: plus Level's natives, which Windows keeps in tone_view.js as level_view.js's adapter)
        # (and selectBlock: the Mac's posted click can miss, focus_view.js focusClickMissed)
        level = {'editorReady', 'editBufferRead', 'editBufferWrite', 'saveEditBufferTo', 'selectBlock'}
        self.assertEqual({name.strip() for name in mac.replace('\n', ' ').split(',') if name.strip()}, windows | level)
        for name in ('moveEditBufferItem', 'addEditBufferItem', 'removeEditBufferItem', 'copyEditBufferItem',
                     'pasteEditBufferItem', 'canPasteEditBufferItem'):
            self.assertIn(name, MAC)
        self.assertIn("'_Znwm'", MAC)                                    # (the add's item: HX Edit's own operator new)

    def test_an_amp_with_its_cab_as_hx_edits_picker_asks(self):
        # Slice 3-3c (upstream #60): withCab adds 0x200 to the model write's and the add's flags, as
        # HXModelSelectViewController::handleUIModelChange does for an Amp+Cab side with the current cabs
        # (docs/MAC-PLAN.md, 3-3c's scope); refused for the split, nothing written.
        out = self.run_js(self.SETUP + """
result.model = attempt(() => b.setModel(editor, 1, 'block0', 'HD2_AmpBritPlexiBrt', true));
result.modelPlain = attempt(() => b.setModel(editor, 1, 'block0', 'HD2_AmpBritPlexiBrt', false));
result.split = attempt(() => b.setModel(editor, 0, 'split', 'HD2_AppDSPFlowSplitAB', true));
result.add = attempt(() => b.addModel(editor, 1, 0, 0, 'HD2_AmpBritPlexiBrt', true));
result.addPlain = attempt(() => b.addModel(editor, 1, 0, 1, 'HD2_AmpBritPlexiBrt'));
""")
        r, w, chain = out['result'], out['writes'], out['chainLog']
        self.assertEqual((r['model'], r['modelPlain'], r['add'], r['addPlain']), ({'value': True},) * 4)
        self.assertEqual([(x['dsp'], x['group'], x['key'], x['value'], x['flags']) for x in w],
                         [(1, 'block0', '@model', 'HD2_AmpBritPlexiBrt', 0x80000200),
                          (1, 'block0', '@model', 'HD2_AmpBritPlexiBrt', 0x80000000)])
        self.assertEqual(r['split'], {'error': 'NAM target binding: unsupported block or model'})
        self.assertEqual([(c['op'], c['dsp'], c['item'], c['cell'], c['flags']) for c in chain],
                         [('add', 1, 'HD2_AmpBritPlexiBrt', 0, 0x80000200), ('add', 1, 'HD2_AmpBritPlexiBrt', 1, 0x80000000)])
        self.check_strings(out['counts'])
        self.assertIn('const AMP_CAB_FLAG = 0x200;', WIN)

    def test_a_tiles_picker_flag_reaches_the_add_and_the_model_write(self):
        # Issue #86: HX Edit's own picker (handleUIModelChange) adds the folder's flag, watched on a Floor 2026-12-18:
        # Stereo 0x300 (add and "@model"), Cab Dual 0x200, Dual Legacy 0x100, IR Dual 0x300; none from Mono.
        out = self.run_js(self.SETUP + """
result.stereo = attempt(() => b.addModel(editor, 1, 0, 2, 'HD2_DelaySimpleDelay', false, 0x300));
result.mono = attempt(() => b.addModel(editor, 1, 0, 3, 'HD2_DelaySimpleDelay'));
result.legacy = attempt(() => b.addModel(editor, 1, 0, 4, 'HD2_Cab2x12DoubleC12N', false, 0x100));
result.model = attempt(() => b.setModel(editor, 1, 'block0', 'HD2_DelaySimpleDelay', false, 0x300));
result.bad = attempt(() => b.addModel(editor, 1, 0, 5, 'HD2_DelaySimpleDelay', false, 0x400));
result.both = attempt(() => b.setModel(editor, 1, 'block0', 'HD2_AmpBritPlexiBrt', true, 0x200));
""")
        r, chain, w = out['result'], out['chainLog'], out['writes']
        self.assertEqual((r['stereo'], r['mono'], r['legacy'], r['model']), ({'value': True},) * 4)
        self.assertEqual(r['bad'], {'error': 'NAM target binding: unsupported cell or model'})
        self.assertEqual(r['both'], {'error': 'NAM target binding: unsupported block or model'})
        self.assertEqual([(c['op'], c['item'], c['cell'], c['flags']) for c in chain],
                         [('add', 'HD2_DelaySimpleDelay', 2, 0x80000300), ('add', 'HD2_DelaySimpleDelay', 3, 0x80000000),
                          ('add', 'HD2_Cab2x12DoubleC12N', 4, 0x80000100)])
        self.assertEqual([(x['key'], x['value'], x['flags']) for x in w], [('@model', 'HD2_DelaySimpleDelay', 0x80000300)])
        self.check_strings(out['counts'])
        self.assertIn('const PICKER_FLAGS = [0x100, 0x200, 0x300];', WIN)

    def test_the_model_methods_take_windows_arguments(self):
        for name in ('setModel', 'addModel'):
            win = re.search(r'function %s\(([^)]*)\)' % name, WIN).group(1)
            mac = re.search(r'function %s\(([^)]*)\)' % name, MAC).group(1)
            self.assertEqual(mac, win)


if __name__ == '__main__':
    unittest.main()
