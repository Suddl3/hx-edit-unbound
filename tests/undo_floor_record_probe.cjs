'use strict';
// target_binding holdFloorRecords: a step of ours stays the one undo record of its change. HX Edit's thread for the
// Floor's messages files a whole-preset record of its own (0x514aa0) for a change it takes as made on the Floor; one
// that came between our type write and our number write replaced the open step, and Undo landed on the new type (a
// Floor, 2026-12-24). The addresses are fakes; the record, open and close are what HX Edit's undo manager does.
const assert = require('node:assert/strict');
const {installTargetBinding: install, targetBindingGuards: guards} = require('../src/target_binding.js');
const BASE = 0x400000, ENTRY = '558bec6aff68e52a';
function world({bytes = ENTRY, refuse = false} = {}) {
  const w = {records: [], sent: [], hook: null, native: new Map(), memory: new Map()};
  class Pointer {
    constructor(value) { this.value = Number(value); }
    add(n) { return new Pointer(this.value + n); }
    isNull() { return this.value === 0; }
    equals(other) { return this.value === other.value; }
    readPointer() { return new Pointer(w.memory.get(this.value) || 0); }
    readU32() { return (w.memory.get(this.value) || 0) >>> 0; }
    readS32() { return this.readU32() | 0; }
    readByteArray(size) { return Uint8Array.from(Buffer.from(this.value === BASE + 0x514aa0 ? bytes : guards[(this.value - BASE).toString(16)] || '00'.repeat(size), 'hex')).buffer; }
  }
  const p = value => new Pointer(value), editor = p(0x1000);
  w.editor = editor;
  w.memory.set(0x1000, BASE + 0x963dfc);
  for (const [slot, rva] of [[0x7c, 0x5178c0], [0x88, 0x504f50], [0xdc, 0x51aaf0], [0xd4, 0x4ffa80], [0xd8, 0x5044b0]]) w.memory.set(BASE + 0x963dfc + slot, BASE + rva);
  global.Process = {arch: 'ia32', pointerSize: 4, mainModule: {base: p(BASE)}, getCurrentThreadId: () => 1};
  global.Memory = {alloc: () => p(0x9000), allocUtf8String: () => p(0x9000)};
  global.NativeFunction = function (at) { return (...args) => (w.native.get(at.value - BASE) || (() => 0))(...args); };
  global.NativeCallback = function (run) { return run; };
  global.Interceptor = {replace(at, hook) { if (refuse) throw new Error('refused'); assert.equal(at.value - BASE, 0x514aa0); w.hook = hook; }};
  global.send = message => w.sent.push(message);
  w.native.set(0x514aa0, () => { w.records.push('floor'); });
  return w;
}
const floorSays = w => (w.hook || w.native.get(0x514aa0))(w.editor);

// a step of ours: what the Floor says while it is open files no record; before and after it, HX Edit's own is filed
let w = world(), api = install({supportedEngines: ['HD2_AmpNAMLite']});
floorSays(w);
assert.deepEqual(w.records, ['floor']);
w.native.set(0x4ffa80, () => { floorSays(w); w.records.push('open'); return 0; });
w.native.set(0x5044b0, () => { floorSays(w); w.records.push('close'); return 0; });
api.markChanged(w.editor);
assert.deepEqual(w.records, ['floor', 'open', 'close']);
assert.equal(api.floorRecordsHeld(), 2);
floorSays(w);
assert.deepEqual(w.records, ['floor', 'open', 'close', 'floor'], 'a change made on the Floor afterwards is recorded');

// a step that could not be opened, or whose close throws, never leaves the records held
w.native.set(0x4ffa80, () => { throw new Error('open'); });
assert.throws(() => api.markChanged(w.editor), /open/);
floorSays(w);
w.native.set(0x4ffa80, () => 0); w.native.set(0x5044b0, () => { throw new Error('close'); });
assert.throws(() => api.markChanged(w.editor), /close/);
floorSays(w);
assert.equal(w.records.filter(r => r === 'floor').length, 4);
assert.equal(api.floorRecordsHeld(), 2);

// another HX Edit (other bytes) or a hook refused: nothing is replaced, it is said, the steps work as they did
for (const options of [{bytes: '9090909090909090'}, {refuse: true}]) {
  w = world(options); api = install({supportedEngines: ['HD2_AmpNAMLite']});
  assert.equal(w.hook, null);
  assert.deepEqual(w.sent.map(m => m.stage), ['floor-records-not-held']);
  w.native.set(0x4ffa80, () => { w.records.push('open'); return 0; }); w.native.set(0x5044b0, () => { w.records.push('close'); return 0; });
  api.markChanged(w.editor);
  assert.deepEqual(w.records, ['open', 'close']);
}
console.log('undo floor record probe passed');
