'use strict';
// floor_store_live.js against a fake HX Edit: fake memory, a fake request sender (Transport::Request), fake msgpack
// decode / encode. No HX Edit, no device. The guard table is swapped for one made from the fake code bytes (zeros), so
// no byte of HX Edit is needed here.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const u32 = new Map(), bytes = new Map(), native = new Map(), hooks = new Map();
let nextAddress = 0x20000000, thread = 1;
class Pointer {
  constructor(value) { this.value = Number(value); }
  add(n) { return new Pointer(this.value + n); }
  isNull() { return this.value === 0; }
  equals(other) { return this.value === other.value; }
  toString() { return '0x' + this.value.toString(16); }
  toUInt32() { return this.value >>> 0; }
  readU32() { return Number(u32.get(this.value) || 0) >>> 0; }
  writeU32(value) { u32.set(this.value, value >>> 0); return this; }
  readPointer() { return new Pointer(this.readU32()); }
  writePointer(pointer) { return this.writeU32(pointer.value); }
  writeByteArray(array) { const a = Uint8Array.from(array); for (let i = 0; i < a.length; i++) bytes.set(this.value + i, a[i]); return this; }
  readByteArray(size) { const out = new Uint8Array(size); for (let i = 0; i < size; i++) out[i] = bytes.get(this.value + i) || 0; return out.buffer; }
}
const p = value => new Pointer(value);
function alloc(size) { const result = p(nextAddress); nextAddress += size + 64; return result; }
global.NULL = p(0);
global.Process = {arch: 'ia32', pointerSize: 4, mainModule: {base: p(0x400000)}, getCurrentThreadId: () => thread};
global.Memory = {alloc};
global.NativeFunction = function (at, ret, args, abi) {
  const rva = at.value - 0x400000;
  assert.ok(native.has(rva), `no fake for ${rva.toString(16)}`);
  return (...a) => native.get(rva)(...a);
};
global.Interceptor = {attach(at, callbacks) { hooks.set(at.value - 0x400000, callbacks); }};

// The module, with a guard table made for the fake code bytes (all zero)
const source = fs.readFileSync(path.join(__dirname, '..', 'src', 'floor_store_live.js'), 'utf8');
function load(guardsFor) {
  const table = /const floorStoreLiveGuards = Object\.freeze\(\{[\s\S]*?\}\);/;
  assert.ok(table.test(source));
  const mod = {exports: {}};
  new Function('module', source)(mod);
  const guards = guardsFor(mod.exports);
  const swapped = source.replace(table, `const floorStoreLiveGuards = Object.freeze(${JSON.stringify(guards)});`);
  const again = {exports: {}};
  new Function('module', swapped)(again);
  return {real: mod.exports, test: again.exports};
}
const {real, test: live} = load(m => Object.fromEntries(Object.entries(m.floorStoreLiveGuards)
  .map(([rva, [, mask]]) => [rva, [m.floorStoreLiveHash(new Uint8Array(24), mask), mask]])));

// the hash is FNV-1a with masked bytes as 0
assert.equal(real.floorStoreLiveHash(new Uint8Array(0), []), 0x811c9dc5);
assert.equal(real.floorStoreLiveHash(Uint8Array.from([0x61]), []), 0xe40c292c);                  // FNV-1a("a")
assert.equal(real.floorStoreLiveHash(Uint8Array.from([0x61]), [0]), real.floorStoreLiveHash(Uint8Array.from([0]), []));
assert.equal(real.floorStoreLiveToHex(real.floorStoreLiveFromHex('00ff10')), '00ff10');
assert.equal(real.floorStoreLiveFromHex('0g'), null);
assert.equal(real.floorStoreLiveFromHex('abc'), null);
// the real table names every function it calls, nothing else
assert.deepEqual(Object.keys(real.floorStoreLiveGuards).sort(), ['1a1b30', '477410', '554010', '554020', '5a7dc0', '5a7ed0', '61bcb3']);

// HX Edit's objects: editor-librarian -> librarian service -> transport
const A = real.floorStoreLiveAt;
const editor = alloc(0x200), service = alloc(0x100), transport = alloc(0x44), otherTransport = alloc(0x44);
editor.writeU32(0x400000 + A.editorVtable); editor.add(A.librarianService).writePointer(service);
service.writeU32(0x400000 + A.librarianVtable); service.add(A.transport).writePointer(transport);
let ready = 1, offline = 0, destroyed = 0, freed = 0, decoded = [], requests = [];
let answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x0b, 0x01])});     // {11: 1}
let duringDecode = null;
native.set(A.decode, (buffer, length, variant, flag) => {
  assert.equal(flag, 0);
  if (duringDecode) duringDecode();
  decoded.push(Array.from(new Uint8Array(buffer.readByteArray(length))));
  variant.writeU32(0x55);                                                         // (a map variant)
  return length;
});
native.set(A.request, (t, svc, cmd, input, output) => {
  requests.push({t: t.toString(), svc, cmd, input: input.readU32()});
  const hook = hooks.get(A.request);                                              // the hook sees our own call too
  const context = {threadId: thread, context: {ecx: t}};
  hook.onEnter.call(context, [p(svc)]);
  try {
    const said = answer({t, svc, cmd});
    if (said.throws) throw new Error('access violation');
    if (said.rc === 0 && said.result) { output.writeU32(7); output.add(8).writeU32(said.result.length); output.add(12).writeByteArray(said.result); }
    return said.rc;
  } finally { hook.onLeave.call(context); }
});
native.set(A.encode, (variant, writer, flag) => {
  assert.equal(writer.readU32(), 0x400000 + A.writerVtable);
  const length = variant.add(8).readU32(), data = alloc(length);
  data.writeByteArray(new Uint8Array(variant.add(12).readByteArray(length)));
  writer.add(0x10).writePointer(data); writer.add(0x18).writeU32(length);
  return 1;
});
native.set(A.destroy, variant => { destroyed++; variant.writeU32(9); });
native.set(A.free, () => { freed++; });
native.set(A.ready, (svc, argument) => { assert.equal(argument, 0); assert.ok(svc.equals(service)); return ready; });
native.set(A.offline, () => offline);

// a guard that does not match: nothing installed
bytes.set(0x400000 + 0x477410 + 2, 0x90);
assert.throws(() => live.installFloorStoreLive({editors: () => [editor]}), /native guard failed at 477410/);
assert.equal(hooks.size, 0);
bytes.delete(0x400000 + 0x477410 + 2);
bytes.set(0x400000 + 0x477410 + 6, 0x90);                    // a relocated byte (masked): not a mismatch
let unboundBusy = false, editorsList = [editor], clock = 1000, slept = 0;
const paused = [];
const sender = live.installFloorStoreLive({editors: () => editorsList, busy: () => unboundBusy,
  pause: (on, seconds) => paused.push([on, seconds]), now: () => clock, sleep: seconds => { slept++; clock += seconds * 1000; }});
assert.ok(hooks.has(A.request));

// ready, and one request: params in, result out, both variants destroyed, the encoder's buffer freed
assert.deepEqual(sender.status(), {ready: true, sending: false, sent: 0, hx2: 0, held: 0, heldMs: 0, heldOut: 0});
let reply = sender.request('8101000');
assert.deepEqual(reply, {refused: 'bad', why: 'params'});
reply = sender.request('810100');                                                 // {1: 0} = INFO
assert.deepEqual(reply, {rc: 0, result: '810b01'});
assert.deepEqual(requests.at(-1), {t: transport.toString(), svc: 2, cmd: 0x13, input: 0x55});
assert.deepEqual(decoded.at(-1), [0x81, 0x01, 0x00]);
assert.equal(destroyed, 2); assert.equal(freed, 1);
assert.equal(sender.inFlight(), 0);                                               // our own request was not counted

// the Floor's refusal, HX Edit's own codes, a closed link (0 and nothing), a fault
answer = () => ({rc: -68});
assert.deepEqual(sender.request('810100'), {rc: -68});
for (const code of [-67, -61, -46, -64, -3, -32]) { answer = () => ({rc: code}); assert.deepEqual(sender.request('810100'), {rc: code}); }
answer = () => ({rc: -28});
assert.deepEqual(sender.request('810100'), {rc: -28, local: 'no answer from the Floor in 5 s'});
answer = () => ({rc: -19});
assert.equal(sender.request('810100').local, 'no free request slot in HX Edit');
answer = () => ({rc: 0});
assert.deepEqual(sender.request('810100'), {rc: 0, nil: true});

// serialised: a request from inside a request (any re-entry) is refused, nothing sent
answer = () => { const inner = sender.request('810100'); assert.deepEqual(inner, {refused: 'in-flight'}); return {rc: 0, result: Uint8Array.from([0xc0])}; };
const before = requests.length;
assert.deepEqual(sender.request('810100'), {rc: 0, result: 'c0'});
assert.equal(requests.length, before + 1);
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x0b, 0x01])});

// HX Edit's own request in flight on the same transport (another thread): refused as busy, sent once it has ended
const hook = hooks.get(A.request), other = {threadId: 7, context: {ecx: transport}};
hook.onEnter.call(other, [p(2)]);
assert.deepEqual(sender.request('810100'), {refused: 'busy', why: 'hx-edit'});
hook.onLeave.call(other);
assert.equal(sender.request('810100').rc, 0);
// ... one on the editor service's transport (another one) does not hold it up
const editorCall = {threadId: 7, context: {ecx: otherTransport}};
hook.onEnter.call(editorCall, [p(6)]);
assert.equal(sender.request('810100').rc, 0);
hook.onLeave.call(editorCall);
// Unbound's own IR / NAM work: busy
unboundBusy = true;
assert.deepEqual(sender.request('810100'), {refused: 'busy', why: 'unbound'});
assert.equal(sender.status().why, 'busy');                                   // the click waits, or queues
unboundBusy = false;

// not ready: no connection, offline device, a wrong object, no editor yet; a transport other than the one HX Edit uses
ready = 0; assert.deepEqual(sender.request('810100'), {refused: 'not-ready', why: 'not-connected'}); ready = 1;
offline = 1; assert.equal(sender.status().why, 'offline'); offline = 0;
service.writeU32(0x1234); assert.deepEqual(sender.request('810100'), {refused: 'not-ready', why: 'no-librarian'});
service.writeU32(0x400000 + A.librarianVtable);
editorsList = [NULL, p(0x30000000)]; assert.equal(sender.status().why, 'no-editor'); editorsList = [editor];
service.add(A.transport).writePointer(NULL); assert.equal(sender.status().why, 'not-connected');
service.add(A.transport).writePointer(transport);
const elsewhere = {threadId: 7, context: {ecx: otherTransport}};
hook.onEnter.call(elsewhere, [p(2)]); hook.onLeave.call(elsewhere);              // HX Edit now sends svc 2 elsewhere
assert.deepEqual(sender.request('810100'), {refused: 'not-ready', why: 'transport-changed'});
hook.onEnter.call(other, [p(2)]); hook.onLeave.call(other);                      // and back on ours
assert.equal(sender.request('810100').rc, 0);

// while ours is out, a request HX Edit starts on the same transport is held at the hook's entry (here, single
// threaded, it can only leave by the hold's bound: ours never came back), then counted; one on another transport is not
// held; nothing is held when ours is not out. HX Edit's own service-2 requests are counted for trace.log.
let heldInside = null;
answer = () => {
  const before = slept;
  hook.onEnter.call(editorCall, [p(6)]); hook.onLeave.call(editorCall);          // another transport: not held
  assert.equal(slept, before);
  hook.onEnter.call(other, [p(2)]);                                              // ours: held, up to the bound
  heldInside = {slept: slept - before, inFlight: sender.inFlight()};
  hook.onLeave.call(other);
  return {rc: 0, result: Uint8Array.from([0xc0])};
};
let counted = sender.counts();
assert.equal(sender.request('810100').rc, 0);
assert.ok(heldInside.slept > 0 && heldInside.inFlight === 1);                     // held, then counted
let after = sender.counts();
assert.equal(after.held - counted.held, 1); assert.equal(after.heldOut - counted.heldOut, 1);
assert.ok(after.heldMs >= 6000 && after.heldMs < 6100);                           // bounded: HX Edit is never stopped
assert.equal(after.hx2 - counted.hx2, 1);                                         // HX Edit's service-2 request, counted
const sleptBefore = slept;
hook.onEnter.call(other, [p(2)]); hook.onLeave.call(other);                       // nothing of ours out: not held
assert.equal(slept, sleptBefore);
assert.equal(sender.counts().hx2 - after.hx2, 1);
answer = () => ({rc: 0, result: Uint8Array.from([0xc0])});
// ... and one that started before ours (counted) makes ours wait: busy, nothing sent
hook.onEnter.call(other, [p(2)]);
let sentBefore = requests.length;
assert.deepEqual(sender.request('810100'), {refused: 'busy', why: 'hx-edit'});
assert.equal(requests.length, sentBefore);
hook.onLeave.call(other);
// a request HX Edit starts while ours is being decoded (sending already set) is held, not raced
duringDecode = () => { const before = slept; hook.onEnter.call(other, [p(2)]); heldInside = slept - before; hook.onLeave.call(other); };
sender.request('810100');
assert.ok(heldInside > 0);
duringDecode = null;

// the transport is walked to again just before the send: a disconnect or a new transport during the decode refuses
sentBefore = requests.length;
duringDecode = () => { ready = 0; };
assert.deepEqual(sender.request('810100'), {refused: 'not-ready', why: 'not-connected'});
ready = 1;
duringDecode = () => { service.add(A.transport).writePointer(otherTransport); };
assert.deepEqual(sender.request('810100'), {refused: 'not-ready', why: 'transport-changed'});
service.add(A.transport).writePointer(transport);
duringDecode = () => { unboundBusy = true; };
assert.deepEqual(sender.request('810100'), {refused: 'busy', why: 'unbound'});
unboundBusy = false; duringDecode = null;
assert.equal(requests.length, sentBefore);
assert.equal(sender.request('810100').rc, 0);

// status says when a request of ours is still out (sending), with the counters
answer = () => { const said = sender.status(); assert.equal(said.ready, false); assert.equal(said.why, 'sending');
  assert.equal(said.sending, true); return {rc: 0, result: Uint8Array.from([0xc0])}; };
assert.equal(sender.request('810100').rc, 0);
assert.equal(sender.status().sending, false);
answer = () => ({rc: 0, result: Uint8Array.from([0xc0])});

// the pause for a click's session goes to the view (its own flag), through the export too
assert.equal(sender.pause(true, 40), true);
assert.equal(live.floorStoreLiveExports(() => sender).floorStorePause(false), true);
assert.deepEqual(paused, [[true, 40], [false, undefined]]);
assert.equal(live.floorStoreLiveExports(() => null).floorStorePause(true, 40), false);

// a native fault: nothing more is sent through HX Edit
answer = () => ({throws: true});
assert.deepEqual(sender.request('810100'), {refused: 'unavailable', why: 'fault'});
answer = () => ({rc: 0, result: Uint8Array.from([0xc0])});
const count = requests.length;
assert.deepEqual(sender.request('810100'), {refused: 'unavailable', why: 'fault'});
assert.equal(requests.length, count);
assert.equal(sender.status().why, 'fault');

// the exports the launcher calls
const none = live.floorStoreLiveExports(() => null);
assert.deepEqual(none.floorStoreStatus(), {ready: false, why: 'unavailable'});
assert.deepEqual(none.floorStoreRequest('810100'), {refused: 'unavailable', why: 'not-installed'});
const some = live.floorStoreLiveExports(() => sender);
assert.equal(some.floorStoreStatus().ready, false);

// not x86: refused
global.Process.arch = 'x64';
assert.throws(() => live.installFloorStoreLive({}), /needs HX Edit x86/);
console.log('floor store live probe passed');
