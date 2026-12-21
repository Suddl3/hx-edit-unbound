'use strict';
// target_binding setModel and addModel for an Amp+Cab row: HX Edit's own block picker (0x21a470) writes an Amp+Cab
// row as the amp's symbol on the same two calls as any model ("@model" through vtbl+0x7c, a new block through
// vtbl+0xa8), with 0x200 added to the flags for a side with the current cabs (0x100 for the legacy ones). A fake Frida
// world records the flags each call is given. No HX Edit, device or browser.
const assert = require('node:assert/strict');
const {installTargetBinding: install, targetBindingGuards: guards} = require('../src/target_binding.js');
const memory = new Map(), text = new Map(), native = new Map();
let address = 0x20000000, constructions = 0, destructions = 0, writes = [];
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
p(0xd63dfc + 0xa8).writeU32(0x8ff300);

native.set(0x1a6ac0, (out, source) => { putValue(out, text.get(source.value)); return out; });
native.set(0x1a1b30, value => { if (value.readU32() === 10) destructions++; value.writeU32(9); });
native.set(0x504f50, () => -1);                     // (reading values: not used here)
native.set(0x23cb50, () => { throw new Error('not used'); });
native.set(0x5178c0, (instance, dsp, group, key, value, flags) => {
  assert.equal(instance.value, editor.value);
  writes.push({call: 'write', dsp, block: getValue(group), key: getValue(key), value: getValue(value), flags: flags >>> 0});
  return 0;
});
native.set(0x4ff300, (instance, dsp, value, cell, flags) => {
  assert.equal(instance.value, editor.value);
  writes.push({call: 'add', dsp, value: getValue(value), cell: cell.add(8).readU32(), flags: flags >>> 0});
  return 0;
});
const api = install({});
const AMP = 'HD2_AmpBrit2204';

// A model as before: its own step (top bit), nothing more.
assert.equal(api.setModel(editor, 1, 'block2', AMP), true);
assert.equal(api.addModel(editor, 0, 1, 3, AMP), true);
// The same amp from Amp+Cab: the same calls, with the current cabs' 0x200.
assert.equal(api.setModel(editor, 1, 'block2', AMP, true), true);
assert.equal(api.addModel(editor, 0, 1, 3, AMP, true), true);
assert.deepEqual(writes, [
  {call: 'write', dsp: 1, block: 'block2', key: '@model', value: AMP, flags: 0x80000000},
  {call: 'add', dsp: 0, value: AMP, cell: (1 << 16) | 3, flags: 0x80000000},
  {call: 'write', dsp: 1, block: 'block2', key: '@model', value: AMP, flags: 0x80000200},
  {call: 'add', dsp: 0, value: AMP, cell: (1 << 16) | 3, flags: 0x80000200},
]);
// The split's type is never given a cab.
writes = [];
assert.throws(() => api.setModel(editor, 0, 'split', 'HD2_AppDSPFlowSplitY', true), /unsupported block or model/);
assert.deepEqual(writes, []);
// The picker's own flag for a tile's folder (issue #86, seen on the Mac): 0x300 Stereo, 0x200 Dual cab, 0x100 Dual Legacy,
// on the add and on "@model"; any other value, or one with a cab or on the split, refused with nothing written.
writes = [];
assert.equal(api.addModel(editor, 0, 1, 4, 'HD2_DelaySimpleDelay', false, 0x300), true);
assert.equal(api.addModel(editor, 0, 1, 5, 'HD2_Cab1x12Old', false, 0x100), true);
assert.equal(api.setModel(editor, 1, 'block2', 'HD2_DelaySimpleDelay', false, 0x300), true);
assert.equal(api.setModel(editor, 1, 'block2', 'HD2_CabMicIr_TweedWithPan', false, 0x200), true);
assert.deepEqual(writes, [
  {call: 'add', dsp: 0, value: 'HD2_DelaySimpleDelay', cell: (1 << 16) | 4, flags: 0x80000300},
  {call: 'add', dsp: 0, value: 'HD2_Cab1x12Old', cell: (1 << 16) | 5, flags: 0x80000100},
  {call: 'write', dsp: 1, block: 'block2', key: '@model', value: 'HD2_DelaySimpleDelay', flags: 0x80000300},
  {call: 'write', dsp: 1, block: 'block2', key: '@model', value: 'HD2_CabMicIr_TweedWithPan', flags: 0x80000200},
]);
writes = [];
assert.throws(() => api.addModel(editor, 0, 1, 6, 'HD2_DelaySimpleDelay', false, 0x400), /unsupported cell or model/);
assert.throws(() => api.addModel(editor, 0, 1, 6, AMP, true, 0x300), /unsupported cell or model/);
assert.throws(() => api.setModel(editor, 0, 'split', 'HD2_AppDSPFlowSplitY', false, 0x300), /unsupported block or model/);
assert.deepEqual(writes, []);
assert.equal(constructions, destructions, 'every native string made for it is destroyed');
console.log('amp cab probe passed');
