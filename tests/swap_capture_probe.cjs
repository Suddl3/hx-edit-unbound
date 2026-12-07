'use strict';
// target_binding setModelCapture: a block of the chain to another NAM engine with its capture as ONE undo step. A fake
// Frida world whose edit buffer keeps undo steps as HX Edit's does (studied from HX Edit.exe 3.82): a write whose flags
// have the top bit set is a step of its own; +0xd4 opens a step and +0xd8 closes it, and the writes in between (flags
// 0) are that one step. A new model gets HX Edit's defaults, so its slot goes back to 1 (a plain IR).
// Run with the setModel + setIndex pair the Workbench used before, the same world gives two steps, and one Undo leaves
// the block on the new engine and IR slot 1: what was seen live.
const assert = require('node:assert/strict');
const {installTargetBinding: install, targetBindingGuards: guards} = require('../src/target_binding.js');
const memory = new Map(), text = new Map(), native = new Map();
let address = 0x20000000, constructions = 0, destructions = 0, writes = [], refuseIndex = false;
class Pointer {
  constructor(value) { this.value = Number(value); }
  add(n) { return new Pointer(this.value + n); }
  isNull() { return this.value === 0; }
  equals(other) { return this.value === other.value; }
  readU32() { return Number(memory.get(this.value) || 0) >>> 0; }
  readS32() { return this.readU32() | 0; }
  readU8() { return this.readU32() & 255; }
  writeU32(value) { memory.set(this.value, value); return this; }
  readPointer() { return new Pointer(this.readU32()); }
  readFloat() { return Number(memory.get(this.value) || 0); }
  writeFloat(value) { memory.set(this.value, value); }
  writeByteArray(bytes) { for (let i = 0; i < bytes.length; i++) memory.set(this.value + i, bytes[i]); }
  readUtf8String(length) { return text.get(this.value).slice(0, length); }
  readByteArray(size) { return Uint8Array.from(Buffer.from(guards[(this.value - 0x400000).toString(16)] || '00'.repeat(size), 'hex')).buffer; }
}
const p = value => new Pointer(value);
function alloc(size) { const result = p(address); address += size + 32; return result; }
function utf8(value) { const result = alloc(value.length + 1); text.set(result.value, value); return result; }
function putString(object, value) {
  const rep = alloc(20), data = utf8(value);
  object.add(4).writeU32(rep.value); rep.add(4).writeU32(value.length); rep.add(16).writeU32(data.value);
}
function getString(object) { const rep = object.add(4).readPointer(); return rep.add(16).readPointer().readUtf8String(rep.add(4).readU32()); }
function putValue(pointer, value) {
  if (typeof value === 'string') { pointer.writeU32(10); const object = alloc(8); putString(object, value); pointer.add(8).writeU32(object.value); constructions++; }
  else { pointer.writeU32(5); pointer.add(8).writeU32(value); }
}
const getValue = pointer => pointer.readU32() === 10 ? getString(pointer.add(8).readPointer()) : pointer.add(8).readU32();
global.Process = {arch: 'ia32', pointerSize: 4, mainModule: {base: p(0x400000)}, getCurrentThreadId: () => 42};
global.Memory = {alloc, allocUtf8String: utf8};
global.NativeFunction = function (at) { assert.ok(native.has(at.value - 0x400000), (at.value - 0x400000).toString(16)); return native.get(at.value - 0x400000); };
const editor = alloc(0x300);
editor.writeU32(0xd63dfc); p(0xd63dfc + 0x7c).writeU32(0x9178c0);
p(0xd63dfc + 0x88).writeU32(0x904f50); p(0xd63dfc + 0xdc).writeU32(0x91aaf0);
p(0xd63dfc + 0xd4).writeU32(0x8ffa80); p(0xd63dfc + 0xd8).writeU32(0x9044b0);

// The edit buffer and its undo steps (each: the buffer before it), as HX Edit keeps them.
const LITE16 = 'HD2_AmpNAMLite16', A2LITE = 'HD2_AmpNAMLite';
let tree, undo, redo, open;
function reset() {
  tree = {'0:block1': {'@model': LITE16, Index: 29, Gain: 6}};
  undo = []; redo = []; open = null;
}
const copy = () => JSON.parse(JSON.stringify(tree));
function hxUndo() { assert.ok(undo.length, 'nothing to undo'); redo.push(copy()); tree = undo.pop(); }
function hxRedo() { assert.ok(redo.length, 'nothing to redo'); undo.push(copy()); tree = redo.pop(); }
native.set(0x1a6ac0, (out, source) => { putValue(out, text.get(source.value)); return out; });
native.set(0x1a1b30, value => { if (value.readU32() === 10) destructions++; value.writeU32(9); });
native.set(0x504f50, (instance, dsp, group, key, out) => {
  assert.equal(instance.value, editor.value);
  const object = tree[`${dsp}:${getValue(group)}`], name = getValue(key);
  if (!object || !Object.hasOwn(object, name)) return -1;
  putValue(out, object[name]); return 0;
});
native.set(0x5178c0, (instance, dsp, group, key, value, flags) => {
  assert.equal(instance.value, editor.value);
  const name = getValue(key), object = tree[`${dsp}:${getValue(group)}`];
  writes.push({key: name, value: getValue(value), flags, inStep: !!open});
  if (name === 'Index' && refuseIndex) return -4;
  if (flags & 0x80000000) { assert.equal(open, null, 'a step of its own inside an open step'); undo.push(copy()); redo = []; }
  else assert.ok(open, 'a write with flags 0 outside an undo step is never undone');
  object[name] = getValue(value);
  if (name === '@model') { object.Index = 1; object.Gain = 5; }       // a new model: HX Edit's defaults
  return 0;
});
native.set(0x4ffa80, (instance, flags) => { assert.equal(flags, 0x80000000); assert.equal(open, null); open = copy(); return 0; });
native.set(0x5044b0, (instance, outcome) => { assert.ok(open); if (outcome >= 0) { undo.push(open); redo = []; } open = null; return 0; });
native.set(0x23cb50, () => { throw new Error('not used'); });
const api = install({supportedEngines: [A2LITE, LITE16]});
const before = {'@model': LITE16, Index: 29, Gain: 6};

// The fault, kept as a check of this world: the old pair is two steps, and one Undo leaves the new engine on IR slot 1.
reset();
api.setModel(editor, 0, 'block1', A2LITE); api.setIndex(editor, 0, 'block1', 18);
assert.equal(undo.length, 2);
hxUndo();
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index], [A2LITE, 1]);

// The swap: the engine and its slot in one step; one Undo puts the old block back whole, one Redo the new one.
reset(); writes = [];
assert.equal(api.setModelCapture(editor, 0, 'block1', A2LITE, 18), true);
assert.deepEqual(writes.map(w => [w.key, w.value, w.flags, w.inStep]), [['@model', A2LITE, 0, true], ['Index', 18, 0, true]]);
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index], [A2LITE, 18]);
assert.equal(undo.length, 1, 'one undo step');
hxUndo();
assert.deepEqual(tree['0:block1'], before, 'one Undo: the old engine, slot and knobs');
assert.equal(undo.length, 0);
hxRedo();
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index], [A2LITE, 18], 'one Redo: the new engine on its slot');
hxUndo();
assert.deepEqual(tree['0:block1'], before);

// The slot refused after the model: the step still closes with the model's outcome, so one Undo restores the block.
reset(); refuseIndex = true;
assert.throws(() => api.setModelCapture(editor, 0, 'block1', A2LITE, 18), /write was rejected \(-4\)/);
refuseIndex = false;
assert.equal(open, null, 'the undo step is closed');
assert.equal(undo.length, 1);
hxUndo();
assert.deepEqual(tree['0:block1'], before);

// What it does not take: nothing written, no step opened.
reset(); writes = [];
for (const args of [[0, 'block1', 'HD2_AmpBrit2204', 18], [0, 'block1', A2LITE, 128], [0, 'block1', A2LITE, 0], [2, 'block1', A2LITE, 18],
                    [0, 'split', A2LITE, 18], [0, 'block1', A2LITE, 1.5]]) {
  assert.throws(() => api.setModelCapture(editor, ...args), /unsupported block, engine or slot/);
}
assert.deepEqual(writes, []); assert.equal(undo.length, 0);
assert.equal(constructions, destructions, 'every native string made for it is destroyed');
console.log('swap capture probe passed');
