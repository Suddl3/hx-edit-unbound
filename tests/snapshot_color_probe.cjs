'use strict';
// target_binding setSnapshotColor: a snapshot's LED colour in the edit buffer, written as HX Edit's own "Set Snapshot
// Color" writes it (dsp -1, "snapshot<n>", "@ledcolor", Variant(5, n): 0 Auto ... 11 Off), with the single-change flag
// (one undo step) and then the refresh flag (HX Edit's own views), and read back. A fake Frida world: the edit buffer
// is a map of {type, value}.
const assert = require('node:assert/strict');
const {installTargetBinding: install, targetBindingGuards: guards} = require('../src/target_binding.js');
const memory = new Map(), text = new Map(), native = new Map();
let address = 0x20000000, constructions = 0, destructions = 0, writes = [], refuse = false, ignore = false;
class Pointer {
  constructor(value) { this.value = Number(value); }
  add(n) { return new Pointer(this.value + n); }
  isNull() { return this.value === 0; }
  equals(other) { return this.value === other.value; }
  readU32() { return Number(memory.get(this.value) || 0) >>> 0; }
  readS32() { return this.readU32() | 0; }
  readU8() { return this.readU32() & 255; }
  writeU32(value) { memory.set(this.value, value); return this; }
  writeS32(value) { memory.set(this.value, value); return this; }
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
function putText(pointer, value) {
  pointer.writeU32(10); const object = alloc(8); putString(object, value); pointer.add(8).writeU32(object.value); constructions++;
}
const getText = pointer => getString(pointer.add(8).readPointer());
function putTyped(pointer, {type, value}) {
  if (type === 10) return putText(pointer, value);
  pointer.writeU32(type); pointer.add(8).writeU32(value);
}
const getTyped = pointer => ({type: pointer.readU32(), value: pointer.add(8).readU32()});
global.Process = {arch: 'ia32', pointerSize: 4, mainModule: {base: p(0x400000)}, getCurrentThreadId: () => 42};
global.Memory = {alloc, allocUtf8String: utf8};
global.NativeFunction = function (at) { assert.ok(native.has(at.value - 0x400000)); return native.get(at.value - 0x400000); };
const editor = alloc(0x300);
editor.writeU32(0xd63dfc); p(0xd63dfc + 0x7c).writeU32(0x9178c0);
p(0xd63dfc + 0x88).writeU32(0x904f50); p(0xd63dfc + 0xdc).writeU32(0x91aaf0);
const tree = new Map([
  ['-1:snapshot0', {'@name': {type: 10, value: 'Clean'}, '@ledcolor': {type: 5, value: 0}}],
  ['-1:snapshot1', {'@name': {type: 10, value: 'Crunch'}, '@ledcolor': {type: 4, value: 2}}],
  ['-1:snapshot2', {'@name': {type: 10, value: 'Lead'}, '@ledcolor': {type: 8, value: 3}}],          // a float: not a colour
  ['-1:snapshot3', {'@name': {type: 10, value: 'Odd'}, '@ledcolor': {type: 5, value: 40}}],          // past the table
  ['-1:snapshot4', {'@name': {type: 10, value: 'Bare'}}]]);                                          // no colour there
native.set(0x1a6ac0, (out, source) => { putText(out, text.get(source.value)); return out; });
native.set(0x1a1b30, value => { if (value.readU32() === 10) destructions++; value.writeU32(9); });
native.set(0x504f50, (instance, dsp, group, key, out) => {
  assert.equal(instance.value, editor.value);
  const object = tree.get(`${dsp}:${getText(group)}`), name = getText(key);
  if (!object || !Object.hasOwn(object, name)) return -1;
  putTyped(out, object[name]); return 0;
});
native.set(0x5178c0, (instance, dsp, group, key, value, flags) => {
  assert.equal(instance.value, editor.value);
  const written = getTyped(value);
  writes.push({dsp, group: getText(group), key: getText(key), ...written, flags});
  if (refuse) return -4;
  if (!ignore) tree.get(`${dsp}:${getText(group)}`)[getText(key)] = written;
  return 0;
});
native.set(0x23cb50, () => { throw new Error('not used'); });
const api = install();

// Auto (0) -> Blue (8): written as HX Edit writes it, an unsigned whole number (5); one undo step, then the views
assert.equal(api.setSnapshotColor(editor, 0, 8), true);
assert.deepEqual(writes, [
  {dsp: -1, group: 'snapshot0', key: '@ledcolor', type: 5, value: 8, flags: 0x80000000},
  {dsp: -1, group: 'snapshot0', key: '@ledcolor', type: 5, value: 8, flags: 0x40000000}]);
assert.equal(api.peekGlobal(editor, 'snapshot0', '@ledcolor'), 8);
assert.deepEqual(tree.get('-1:snapshot1')['@ledcolor'], {type: 4, value: 2}, 'only that snapshot');
assert.deepEqual(tree.get('-1:snapshot0')['@name'], {type: 10, value: 'Clean'}, 'its name stays');
// a signed whole number there (4) is a colour too; Off (11) and back to Auto (0) are colours
writes = [];
assert.equal(api.setSnapshotColor(editor, 1, 11), true);
assert.equal(api.setSnapshotColor(editor, 1, 0), true);
assert.deepEqual(writes.map(w => [w.type, w.value, w.flags]), [[5, 11, 0x80000000], [5, 11, 0x40000000], [5, 0, 0x80000000], [5, 0, 0x40000000]]);
// the same colour again: nothing written
writes = [];
assert.equal(api.setSnapshotColor(editor, 0, 8), true);
assert.deepEqual(writes, []);
// a colour outside HX Edit's list, or not a snapshot: refused before anything is read or written
for (const [index, color] of [[0, 12], [0, -1], [0, 1.5], [0, '8'], [0, null], [8, 1], [-1, 1], [1.5, 1], [true, 1]]) {
  assert.throws(() => api.setSnapshotColor(editor, index, color), /unsupported snapshot colour/);
}
// what is there now is not a colour HX Edit's menu knows: refused, nothing written
assert.throws(() => api.setSnapshotColor(editor, 2, 1), /unexpected snapshot colour/);
assert.throws(() => api.setSnapshotColor(editor, 3, 1), /unexpected snapshot colour/);
assert.throws(() => api.setSnapshotColor(editor, 4, 1), /read was rejected/);        // no @ledcolor there
assert.throws(() => api.setSnapshotColor(editor, 6, 1), /read was rejected/);        // a snapshot the preset does not have
assert.deepEqual(writes, []);
// HX Edit refuses the write: said so, and the refresh write is never sent
refuse = true;
assert.throws(() => api.setSnapshotColor(editor, 0, 2), /refused the snapshot's colour \(-4\)/);
assert.equal(writes.length, 1); refuse = false;
// HX Edit takes the write but the colour does not change: said so
writes = []; ignore = true;
assert.throws(() => api.setSnapshotColor(editor, 0, 2), /kept its old colour/);
ignore = false;
// another editor object: nothing
editor.writeU32(0x1234); writes = [];
assert.throws(() => api.setSnapshotColor(editor, 0, 2), /unsupported snapshot colour/);
assert.deepEqual(writes, []); editor.writeU32(0xd63dfc);
assert.equal(constructions, destructions, 'every native string made for it is destroyed');
console.log('snapshot color probe passed');
