'use strict';
// Put on block on a Floor whose capture store holds its NAM Lite captures: tone_view's own installStore
// (dd02f94) over target_binding's own setIndex and setModelCapture, installed with liteStore, on a fake edit buffer that
// keeps undo steps as HX Edit 3.82 does (swap_capture_probe's world: a write with the top bit set is a step of its own;
// +0xd4 opens a step and +0xd8 closes it, the writes in between with flags 0 are that one step). Checked: one Undo puts
// the block back whole, store number 128 is taken by a NAM block only, and everything that refuses comes before a write.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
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
p(0xd63dfc + 0xd4).writeU32(0x8ffa80); p(0xd63dfc + 0xd8).writeU32(0x9044b0);

const A2LITE = 'HD2_AmpNAMLite', PEDAL = 'HD2_AmpNAMPedal', LITE16 = 'HD2_AmpNAMLite16', IR = 'HD2_ImpulseResponse1024';
let tree, undo, redo, open;
function reset(model = A2LITE, index = 29) {
  tree = {'0:block1': {'@model': model, Index: index, Gain: 6}};
  undo = []; redo = []; open = null; writes = [];
}
const copy = () => JSON.parse(JSON.stringify(tree));
function hxUndo() { assert.ok(undo.length, 'nothing to undo'); redo.push(copy()); tree = undo.pop(); }
function hxRedo() { assert.ok(redo.length, 'nothing to redo'); undo.push(copy()); tree = redo.pop(); }
native.set(0x1a6ac0, (out, source) => { putValue(out, text.get(source.value)); return out; });
native.set(0x1a1b30, value => { if (value.readU32() === 10) destructions++; value.writeU32(9); });
native.set(0x504f50, (instance, dsp, group, key, out) => {
  const object = tree[`${dsp}:${getValue(group)}`], name = getValue(key);
  if (!object || !Object.hasOwn(object, name)) return -1;
  putValue(out, object[name]); return 0;
});
native.set(0x5178c0, (instance, dsp, group, key, value, flags) => {
  const name = getValue(key), object = tree[`${dsp}:${getValue(group)}`];
  writes.push({key: name, value: getValue(value), flags, inStep: !!open});
  if (flags & 0x80000000) { assert.equal(open, null, 'a step of its own inside an open step'); undo.push(copy()); redo = []; }
  else assert.ok(open, 'a write with flags 0 outside an undo step is never undone');
  object[name] = getValue(value);
  if (name === '@model') { object.Index = 1; object.Gain = 5; }       // a new model: HX Edit's defaults
  return 0;
});
native.set(0x4ffa80, (instance, flags) => { assert.equal(open, null); open = copy(); return 0; });
native.set(0x5044b0, (instance, outcome) => { assert.ok(open); if (outcome >= 0) { undo.push(open); redo = []; } open = null; return 0; });
native.set(0x23cb50, () => { throw new Error('not used'); });

// ---- target_binding's setIndex and setModelCapture on such a Floor: one step each, 128 for a NAM block only --------
const lite = install({supportedEngines: [A2LITE, PEDAL, LITE16], liteStore: true});
const fullOnly = install({supportedEngines: [A2LITE, PEDAL, LITE16]});
reset();
assert.equal(lite.setIndex(editor, 0, 'block1', 128), true);
assert.deepEqual([tree['0:block1'].Index, undo.length], [128, 1]);
assert.deepEqual(writes.map(w => [w.key, w.value, w.flags >>> 0, w.inStep]), [['Index', 128, 0x80000000, false]]);
hxUndo();
assert.deepEqual(tree['0:block1'], {'@model': A2LITE, Index: 29, Gain: 6}, 'one Undo: its number before');
hxRedo();
assert.equal(tree['0:block1'].Index, 128, 'one Redo: the store number again');
reset();
assert.equal(lite.setModelCapture(editor, 0, 'block1', PEDAL, 128), true);
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, undo.length], [PEDAL, 128, 1]);
hxUndo();
assert.deepEqual(tree['0:block1'], {'@model': A2LITE, Index: 29, Gain: 6}, 'one Undo: the old block, number and knobs');
// 128 is no IR slot of an IR block, and no NAM block's slot on every other Floor: refused before anything is written
reset(IR, 9);
assert.throws(() => lite.setIndex(editor, 0, 'block1', 128), /unsupported block or slot/);
reset();
assert.throws(() => fullOnly.setIndex(editor, 0, 'block1', 128), /unsupported block or slot/);
assert.throws(() => fullOnly.setModelCapture(editor, 0, 'block1', PEDAL, 128), /unsupported block, engine or slot/);
assert.deepEqual([writes, undo.length], [[], 0]);

// ---- tone_view's installStore over it --------------------------------------------------------------------------------
const view = fs.readFileSync(path.join(__dirname, '..', 'src', 'tone_view.js'), 'utf8');
const piece = view.slice(view.indexOf('  const NAM_BLOCKS = {'), view.indexOf('\n', view.indexOf('  const VERSION_BLOCKS = {')))
  + '\n' + view.slice(view.indexOf('  function installStore(request) {'), view.indexOf('  function installPermanent(request) {'));
const controller = {add: offset => offset === 0x34 ? {readPointer: () => editor} : {readS32: () => 0}};
let published = 0, onTarget = true, polled = null;
// (installStore answers through poll, as HX Edit's message hook would run it: what it confirmed is `polled`)
const putNow = (run, request) => { polled = null; run(request); return polled; };
const active = {controller, block: 'block1', targetVersion: 7};
function world(liteStore, binding, pedalStore = false) {
  return new Function('liteStore', 'pedalStore', 'targetBinding', 'active', 'atTarget', 'boundModel', 'poll', 'controllerReady',
    'selectedController', 'block', 'position', 'undoIndex', 'publishTarget', piece + '\nreturn installStore;')(
    liteStore, pedalStore, binding, active, () => onTarget, () => tree['0:block1']['@model'],
    (request, next) => { polled = next(false) ?? next(true); }, () => true, controller, () => 'block1', () => 0, () => undo.length,
    () => { published++; });
}
const put = world(true, lite);
// the same version's block: its Model only, one step, one Undo back
reset();
assert.deepEqual(putNow(put, {identity: 'a'.repeat(64), targetVersion: 7, store: 40, model: A2LITE}), {storeSlot: 40});
assert.deepEqual([tree['0:block1'].Index, undo.length, published], [40, 1, 1]);
hxUndo();
assert.equal(tree['0:block1'].Index, 29);
// another version (the Pedal) on a NAM A2 Lite block: its block and number as ONE step; one Undo puts the block back whole
reset();
assert.deepEqual(putNow(put, {identity: 'a'.repeat(64), targetVersion: 7, store: 128, version: 'pedal', model: PEDAL}), {storeSlot: 128});
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, undo.length], [PEDAL, 128, 1]);
hxUndo();
assert.deepEqual(tree['0:block1'], {'@model': A2LITE, Index: 29, Gain: 6});
// a Lighter 14 capture on a NAM Lite 16 block (it plays captures of at most 16 layers): its Model only, the block kept
reset(LITE16, 29);
assert.deepEqual(putNow(put, {identity: 'a'.repeat(64), targetVersion: 7, store: 41, version: 'light14', model: LITE16}), {storeSlot: 41});
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, tree['0:block1'].Gain, undo.length], [LITE16, 41, 6, 1]);
// ... and a Light 16 one on a NAM A2 Lite block
reset();
assert.deepEqual(putNow(put, {identity: 'a'.repeat(64), targetVersion: 7, store: 42, version: 'light16', model: A2LITE}), {storeSlot: 42});
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, tree['0:block1'].Gain, undo.length], [A2LITE, 42, 6, 1]);
// a version with no model given goes on its own block
reset();
assert.deepEqual(putNow(put, {identity: 'a'.repeat(64), targetVersion: 7, store: 43, version: 'light16'}), {storeSlot: 43});
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, undo.length], [LITE16, 43, 1]);
// already there: nothing written
reset(A2LITE, 40);
assert.deepEqual(putNow(put, {identity: 'a'.repeat(64), targetVersion: 7, store: 40}), {storeSlot: 40});
assert.deepEqual([writes, undo.length], [[], 0]);
// everything that refuses comes before a write
const refusals = [
  [world(false, lite), {store: 40}, /keeps NAM Lite captures in User IR slots/],
  [put, {store: 0}, /Unknown store number/], [put, {store: 129}, /Unknown store number/], [put, {store: 4.5}, /Unknown store number/],
  [put, {store: 40, version: 'twelve'}, /Unknown capture version/],
  [put, {store: 40, version: 'pedal', model: A2LITE}, /does not play in that block/],
  [put, {store: 40, version: 'light16', model: 'HD2_AmpNAMLite14'}, /does not play in that block/],
  [put, {store: 40, model: LITE16}, /does not play in that block/],
  [put, {store: 40, version: 'light14', model: IR}, /does not play in that block/],
  [put, {store: 40, version: 'light14', model: 'constructor'}, /does not play in that block/],
  [put, {store: 40, targetVersion: 8}, /The NAM target changed/],
];
for (const [run, request, why] of refusals) {
  reset();
  assert.throws(() => run({identity: 'a'.repeat(64), targetVersion: 7, ...request}), why);
  assert.deepEqual([writes, undo.length], [[], 0], String(why));
}
reset(IR, 9);
assert.throws(() => put({identity: 'a'.repeat(64), targetVersion: 7, store: 40}), /Select a NAM block in HX Edit first/);
assert.deepEqual([writes, undo.length], [[], 0]);
// a store that takes Pedal captures without the Lite kind (pedalStore): the Pedal version only
const pedalOnly = world(false, lite, true);
reset();
assert.deepEqual(putNow(pedalOnly, {identity: 'a'.repeat(64), targetVersion: 7, store: 9, version: 'pedal', model: PEDAL}), {storeSlot: 9});
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, undo.length], [PEDAL, 9, 1]);
reset();
assert.throws(() => pedalOnly({identity: 'a'.repeat(64), targetVersion: 7, store: 9}), /keeps NAM Lite captures in User IR slots/);
assert.deepEqual([writes, undo.length], [[], 0]);
// The binding of a Pedal-only store as the launcher installs it (pedalStore, not liteStore): store number
// 128 for the NAM Pedal block, as 1..127; a Lite block keeps its User IR slots there (128: the preview slot)
const pedalBinding = install({supportedEngines: [A2LITE, PEDAL, LITE16], pedalStore: true});
const pedalPut = world(false, pedalBinding, true);
reset();
assert.deepEqual(putNow(pedalPut, {identity: 'a'.repeat(64), targetVersion: 7, store: 128, version: 'pedal', model: PEDAL}), {storeSlot: 128});
assert.deepEqual([tree['0:block1']['@model'], tree['0:block1'].Index, undo.length], [PEDAL, 128, 1]);
reset(PEDAL, 9);
assert.deepEqual(putNow(pedalPut, {identity: 'a'.repeat(64), targetVersion: 7, store: 128, version: 'pedal', model: PEDAL}), {storeSlot: 128});
assert.deepEqual([tree['0:block1'].Index, undo.length], [128, 1]);
reset();
assert.throws(() => pedalBinding.setIndex(editor, 0, 'block1', 128), /unsupported block or slot/);
assert.throws(() => pedalBinding.setModelCapture(editor, 0, 'block1', LITE16, 128), /unsupported block, engine or slot/);
assert.equal(pedalBinding.setModelCapture(editor, 0, 'block1', LITE16, 127), true);
reset(IR, 9);
assert.throws(() => pedalBinding.setIndex(editor, 0, 'block1', 128), /unsupported block or slot/);
assert.deepEqual([writes, undo.length], [[], 0]);
onTarget = false; reset();
assert.throws(() => put({identity: 'a'.repeat(64), targetVersion: 7, store: 40}), /The NAM target changed/);
assert.deepEqual(writes, []);
assert.equal(constructions, destructions, 'every native string made for it is destroyed');
console.log('lite store install probe passed');
