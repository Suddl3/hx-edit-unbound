'use strict';
// floor_settings_live.js against a fake HX Edit: fake memory, a fake request sender (Transport::request), fake msgpack
// decode / encode, and the capture store's sender (floor_store_live.js) installed beside it on the same function, sharing
// the gate. No HX Edit, no device. The guard tables are swapped for ones made from the fake code bytes (zeros).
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
global.NativeFunction = function (at) {
  const rva = at.value - 0x400000;
  assert.ok(native.has(rva), `no fake for ${rva.toString(16)}`);
  return (...a) => native.get(rva)(...a);
};
// (every listener on a function, in the order attached, as Frida calls them)
// A hook changes the function's first bytes to a jump, as Frida's does.
global.Interceptor = {attach(at, callbacks) {
  const rva = at.value - 0x400000;
  hooks.set(rva, [...(hooks.get(rva) || []), callbacks]);
  bytes.set(at.value, 0xe9); bytes.set(at.value + 1, 0x11);
}};

function load(file, tableName, hashName) {
  const source = fs.readFileSync(path.join(__dirname, '..', 'src', file), 'utf8');
  const table = new RegExp(`const ${tableName} = Object\\.freeze\\(\\{[\\s\\S]*?\\}\\);`);
  assert.ok(table.test(source));
  const mod = {exports: {}};
  new Function('module', source)(mod);
  const guards = Object.fromEntries(Object.entries(mod.exports[tableName])
    .map(([rva, [, mask]]) => [rva, [mod.exports[hashName](new Uint8Array(24), mask), mask]]));
  const swapped = source.replace(table, `const ${tableName} = Object.freeze(${JSON.stringify(guards)});`);
  const again = {exports: {}};
  new Function('module', swapped)(again);
  return {real: mod.exports, test: again.exports};
}
const {real, test: live} = load('floor_settings_live.js', 'floorSettingsLiveGuards', 'floorSettingsLiveHash');
const {real: storeReal, test: store} = load('floor_store_live.js', 'floorStoreLiveGuards', 'floorStoreLiveHash');

// the same functions, hashes and masks as the store's sender (checked against HX Edit 3.82 by its own test)
assert.deepEqual(real.floorSettingsLiveGuards, storeReal.floorStoreLiveGuards);
const A = real.floorSettingsLiveAt, S = storeReal.floorStoreLiveAt;
for (const key of ['request', 'decode', 'encode', 'destroy', 'free', 'ready', 'offline', 'editorVtable', 'writerVtable', 'transport'])
  assert.equal(A[key], S[key], key);
assert.equal(A.editorService, 0x140);
assert.equal(A.editorServiceVtable, 0x965244);
assert.equal(S.librarianService, 0x148);

// ---- the params: made here, only 24 {118: id} and 25 {118: id, 119: value}
const P = real.floorSettingsLiveParams, hex = b => b === null ? null : real.floorSettingsLiveToHex(b);
assert.equal(hex(P(24, 127)), '81767f');
assert.equal(hex(P(24, 136)), '8176cc88');
assert.equal(hex(P(24, 159, null)), '8176cc9f');
assert.equal(hex(P(25, 27, true)), '82761b77c3');
assert.equal(hex(P(25, 25, false)), '82761977c2');
assert.equal(hex(P(25, 18, 7)), '82761277' + '07');
assert.equal(hex(P(25, 300, 200)), '8276cd012c77cc' + 'c8');
for (const bad of [[0x13, 1], [23, 1], [26, 1, 1], [85, 0], [86, 0], [24, -1], [24, 0x10000], [24, 1.5], [24, '1'], [24, 1, 0],
                   [25, 1], [25, 1, null], [25, 1, 1.5], [25, 1, -1], [25, 1, 0x10000], [25, 1, '1'], [25, true, 1]])
  assert.equal(P(...bad), null, JSON.stringify(bad));
// (the Unbound settings' pack words: only on the firmware's pack words, only with the magic in bits 31..27)
for (const id of [58, 59, 62, 63, 120, 121, 123, 124, 125, 130, 131, 132])
  assert.notEqual(P(25, id, 0x50000000), null, String(id));
for (const id of [0, 57, 60, 61, 64, 73, 74, 75, 117, 118, 119, 122, 126, 128, 129, 133, 204])
  assert.equal(P(25, id, 0x50000000), null, String(id));
assert.equal(hex(P(25, 58, 0x50000000)), '82763a77ce50000000');
assert.equal(hex(P(25, 59, 0x57ffffff)), '82763b77ce57ffffff');
assert.equal(hex(P(25, 58, 512)), '82763a77cd0200');
for (const bad of [[25, 58, 0x58000000], [25, 58, 0x4fffffff], [25, 58, 0xd0000000], [25, 58, 0x10000],
                   [25, 57, 0x50000000], [25, 60, 0x50000000], [25, 0x3a00, 0x50000000], [25, 58, 0x150000000]])
  assert.equal(P(...bad), null, JSON.stringify(bad));

// ---- HX Edit's objects: editor-librarian -> editor service (+0x140) and librarian service (+0x148) -> transports
const editor = alloc(0x200), service = alloc(0x100), librarian = alloc(0x100);
const transport = alloc(0x44), libTransport = alloc(0x44), otherTransport = alloc(0x44);
editor.writeU32(0x400000 + A.editorVtable);
editor.add(A.editorService).writePointer(service); editor.add(S.librarianService).writePointer(librarian);
service.writeU32(0x400000 + A.editorServiceVtable); service.add(A.transport).writePointer(transport);
librarian.writeU32(0x400000 + S.librarianVtable); librarian.add(S.transport).writePointer(libTransport);
let ready = 1, offline = 0, destroyed = 0, freed = 0, decoded = [], requests = [];
let answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x01])});     // {119: 1}
let duringDecode = null;
native.set(A.decode, (buffer, length, variant, flag) => {
  assert.equal(flag, 0);
  if (duringDecode) duringDecode();
  decoded.push(Array.from(new Uint8Array(buffer.readByteArray(length))));
  variant.writeU32(0x55);
  return length;
});
const listeners = () => hooks.get(A.request) || [];
function enter(ctx, args) { for (const h of listeners()) h.onEnter.call(ctx.of(h), args); }
function leave(ctx) { for (const h of listeners()) h.onLeave.call(ctx.of(h)); }
// a call context per listener (Frida gives each listener its own `this`)
function call(threadId, ecx) { const each = new Map(); return {of: h => { if (!each.has(h)) each.set(h, {threadId, context: {ecx}}); return each.get(h); }}; }
native.set(A.request, (t, svc, cmd, input, output) => {
  requests.push({t: t.toString(), svc, cmd, input: input.readU32(), params: decoded.at(-1)});
  const ctx = call(thread, t);
  enter(ctx, [p(svc), p(cmd)]);                                                  // the hooks see our own call too
  try {
    const said = answer({t, svc, cmd});
    if (said.throws) throw new Error('access violation');
    if (said.rc === 0 && said.result) { output.writeU32(7); output.add(8).writeU32(said.result.length); output.add(12).writeByteArray(said.result); }
    return said.rc;
  } finally { leave(ctx); }
});
native.set(A.encode, (variant, writer, flag) => {
  assert.equal(writer.readU32(), 0x400000 + A.writerVtable);
  assert.equal(flag, 0);                                                         // (the shortest forms, as HX Edit writes)
  const length = variant.add(8).readU32(), data = alloc(length);
  data.writeByteArray(new Uint8Array(variant.add(12).readByteArray(length)));
  writer.add(0x10).writePointer(data); writer.add(0x18).writeU32(length);
  return 1;
});
native.set(A.destroy, variant => { destroyed++; variant.writeU32(9); });
native.set(A.free, () => { freed++; });
native.set(A.ready, (svc, argument) => { assert.equal(argument, 0); return ready; });
native.set(A.offline, () => offline);

// a guard that does not match: nothing installed, no hook
bytes.set(0x400000 + 0x5a7ed0 + 3, 0x90);
assert.throws(() => live.installFloorSettingsLive({editors: () => [editor]}), /native guard failed at 5a7ed0/);
assert.equal(hooks.size, 0);
assert.equal(live.floorSettingsLiveGuard(), 'native guard failed at 5a7ed0');
bytes.delete(0x400000 + 0x5a7ed0 + 3);

// the launcher's order on a Floor with a capture store: the check, the store's hook on the same function, this sender.
// The check made first is the one that counts; one made after the store's hook fails on the changed bytes.
{
  const guard = live.floorSettingsLiveGuard(), quiet = {editors: () => [editor], gate: {owner: ''}};
  assert.equal(guard, '');
  store.installFloorStoreLive({...quiet, busy: () => false});
  assert.throws(() => live.installFloorSettingsLive(quiet), /native guard failed at 477410/);
  assert.equal(hooks.get(A.request).length, 1);
  const both = live.installFloorSettingsLive({...quiet, guard});
  assert.equal(hooks.get(A.request).length, 2);
  assert.equal(both.status().ready, true);
  assert.throws(() => live.installFloorSettingsLive({...quiet, guard: 'native guard failed at 5a7ed0'}), /native guard failed at 5a7ed0/);
  hooks.clear();
  bytes.delete(0x400000 + A.request); bytes.delete(0x400000 + A.request + 1);
}

let editorsList = [editor], clock = 1000, slept = 0;
const gate = {owner: ''};
const options = {editors: () => editorsList, gate, now: () => clock, sleep: seconds => { slept++; clock += seconds * 1000; }};
const sender = live.installFloorSettingsLive(options);
assert.equal(listeners().length, 1);

// ---- ready; a read and a write: params in, result out, both variants destroyed, the encoder's buffer freed
assert.deepEqual(sender.status(), {ready: true, sending: false, sent: 0, backup: 0, hx6: 0, held: 0, heldMs: 0, heldOut: 0, backups: 0});
assert.deepEqual(sender.request(24, 27), {rc: 0, result: '817701'});
assert.deepEqual(requests.at(-1), {t: transport.toString(), svc: 6, cmd: 24, input: 0x55, params: [0x81, 0x76, 27]});
assert.equal(destroyed, 2); assert.equal(freed, 1);
answer = () => ({rc: 0});                                                         // (a write may answer nothing)
assert.deepEqual(sender.request(25, 27, true), {rc: 0, nil: true});
assert.deepEqual(requests.at(-1).params, [0x82, 0x76, 27, 0x77, 0xc3]);
assert.equal(requests.at(-1).cmd, 25);
assert.equal(sender.inFlight(), 0);                                               // our own requests were not counted
assert.equal(sender.counts().hx6, 0);

// ---- nothing but 24 and 25 can leave: anything else is refused before anything is sent
let before = requests.length;
for (const bad of [[0x13, 1], [85, 0], [86, 0], [23, 1], [26, 1, 1], [24, 1, true], [25, 1], [25, 1, 2.5], [25, 1, -3], [25, 70000, 1]])
  assert.deepEqual(sender.request(...bad), {refused: 'bad', why: 'params'}, JSON.stringify(bad));
assert.equal(requests.length, before);

// ---- the Floor's refusal, HX Edit's own codes, a closed link
for (const code of [-3, -4, -1]) { answer = () => ({rc: code}); assert.deepEqual(sender.request(25, 27, true), {rc: code}); }
// (the loaded preset's metronome values, number 238: floor_metronome.py; -3 while a preset loads)
answer = () => ({rc: 0, result: Uint8Array.from([0x82, 0x76, 0xcc, 0xee, 0x77, 0x0c])});
assert.deepEqual(sender.request(24, 238), {rc: 0, result: '8276ccee770c'});
answer = () => ({rc: 0});
assert.deepEqual(sender.request(25, 238, 22), {rc: 0, nil: true});
answer = () => ({rc: -3});
assert.deepEqual([sender.request(24, 238), sender.request(25, 238, 0)], [{rc: -3}, {rc: -3}]);
answer = () => ({rc: -28});
assert.deepEqual(sender.request(24, 27), {rc: -28, local: 'no answer from the Floor in 5 s'});
answer = () => ({rc: -1000});
assert.equal(sender.request(24, 27).local, 'an error answer without a code');
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0xc2])});

// ---- serialised: a request from inside ours is refused
answer = () => { assert.deepEqual(sender.request(24, 1), {refused: 'in-flight'}); return {rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])}; };
before = requests.length;
assert.equal(sender.request(24, 18).rc, 0);
assert.equal(requests.length, before + 1);
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])});

// ---- HX Edit's own request in flight on the editor service's transport: busy, nothing sent; on the librarian's: not
const hx = call(7, transport), hxLib = call(7, libTransport);
enter(hx, [p(6), p(0x1c)]);
before = requests.length;
assert.deepEqual(sender.request(24, 18), {refused: 'busy', why: 'hx-edit'});
assert.equal(requests.length, before);
leave(hx);
enter(hxLib, [p(2), p(0x01)]);
assert.equal(sender.request(24, 18).rc, 0);
leave(hxLib);
assert.equal(sender.counts().hx6, 1);

// ---- not ready: no connection, offline device, a wrong object, no editor; a transport other than HX Edit's own
ready = 0; assert.deepEqual(sender.request(24, 18), {refused: 'not-ready', why: 'not-connected'}); ready = 1;
offline = 1; assert.equal(sender.status().why, 'offline'); offline = 0;
service.writeU32(0x400000 + S.librarianVtable);                                   // (the librarian service is not it)
assert.deepEqual(sender.request(24, 18), {refused: 'not-ready', why: 'no-service'});
service.writeU32(0x400000 + A.editorServiceVtable);
editorsList = [NULL, p(0x30000000)]; assert.equal(sender.status().why, 'no-editor'); editorsList = [editor];
service.add(A.transport).writePointer(NULL); assert.equal(sender.status().why, 'not-connected');
service.add(A.transport).writePointer(transport);
const elsewhere = call(7, otherTransport);
enter(elsewhere, [p(6), p(0x1c)]); leave(elsewhere);                              // HX Edit sends service 6 elsewhere now
assert.deepEqual(sender.request(24, 18), {refused: 'not-ready', why: 'transport-changed'});
enter(hx, [p(6), p(0x1c)]); leave(hx);                                            // and back on ours
assert.equal(sender.request(24, 18).rc, 0);

// ---- while ours is out, HX Edit's request on the same transport is held (bounded), then counted; one on another
// transport is not held
let inside = null;
answer = () => {
  const s0 = slept;
  enter(hxLib, [p(2), p(0x01)]); leave(hxLib);
  assert.equal(slept, s0);
  enter(hx, [p(6), p(0x1c)]);
  inside = {slept: slept - s0, inFlight: sender.inFlight()};
  leave(hx);
  return {rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])};
};
let counted = sender.counts();
assert.equal(sender.request(24, 18).rc, 0);
assert.ok(inside.slept > 0 && inside.inFlight === 1);
let after = sender.counts();
assert.equal(after.held - counted.held, 1); assert.equal(after.heldOut - counted.heldOut, 1);
assert.ok(after.heldMs >= 6000 && after.heldMs < 6100);
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])});

// ---- the transport walked to again after the decode: a disconnect then refuses, nothing sent
before = requests.length;
duringDecode = () => { ready = 0; };
assert.deepEqual(sender.request(24, 18), {refused: 'not-ready', why: 'not-connected'});
ready = 1; duringDecode = null;
assert.equal(requests.length, before);

// ---- HX Edit's own backup (85) or restore (86): nothing for 60 s after it
enter(hx, [p(6), p(0x55)]); leave(hx);
before = requests.length;
assert.deepEqual(sender.request(24, 18), {refused: 'busy', why: 'backup'});
assert.equal(sender.status().why, 'backup');
clock += 59000;
assert.deepEqual(sender.request(24, 18), {refused: 'busy', why: 'backup'});
clock += 1500;
assert.equal(sender.request(24, 18).rc, 0);
enter(hx, [p(6), p(0x56)]); clock += 30000; leave(hx);                            // (counted from its end too)
clock += 40000;
assert.deepEqual(sender.request(25, 18, 1), {refused: 'busy', why: 'backup'});
clock += 21000;
assert.equal(requests.length, before + 1);
assert.equal(sender.counts().backups, 2);
enter(hxLib, [p(2), p(0x55)]); leave(hxLib);                                      // (another service's 85 is not a backup)
assert.equal(sender.request(24, 18).rc, 0);

// ---- the capture store's sender beside it, on the same function, sharing the gate
native.set(S.ready, () => ready);
// (installed second here, so the first hook's change of the bytes is taken off for its check; the launcher installs it first)
bytes.delete(0x400000 + A.request); bytes.delete(0x400000 + A.request + 1);
const storeSender = store.installFloorStoreLive({editors: () => editorsList, busy: () => false, gate, now: () => clock,
  sleep: seconds => { slept++; clock += seconds * 1000; }});
assert.equal(listeners().length, 2);
// one at a time: while ours is out the store refuses (busy, link), and the other way round; nothing is held
let storeSaid = null, settingsSaid = null;
answer = ({svc}) => {
  if (svc === 6) { const s0 = slept; storeSaid = {request: storeSender.request('810100'), status: storeSender.status().why, slept: slept - s0}; }
  else { const s0 = slept; settingsSaid = {request: sender.request(24, 18), status: sender.status().why, slept: slept - s0}; }
  return {rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])};
};
before = requests.length;
assert.equal(sender.request(24, 18).rc, 0);
assert.deepEqual(storeSaid, {request: {refused: 'busy', why: 'link'}, status: 'link', slept: 0});
assert.equal(gate.owner, '');
assert.equal(storeSender.request('810100').rc, 0);
assert.deepEqual(settingsSaid, {request: {refused: 'busy', why: 'link'}, status: 'link', slept: 0});
assert.equal(gate.owner, '');
assert.equal(requests.length, before + 2);
// each counts the other's requests as HX Edit's while they are out, and holds none of them; after, both are free
assert.equal(sender.inFlight(), 0); assert.equal(storeSender.inFlight(), 0);
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])});
assert.equal(sender.status().ready, true); assert.equal(storeSender.status().ready, true);
// even on one transport (were the two services to share one), neither holds the other: only one is ever sending
librarian.add(S.transport).writePointer(transport);
answer = ({svc}) => {
  const s0 = slept;
  if (svc === 6) storeSaid = {request: storeSender.request('810100'), slept: slept - s0};
  return {rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])};
};
assert.equal(sender.request(24, 18).rc, 0);
assert.deepEqual(storeSaid, {request: {refused: 'busy', why: 'link'}, slept: 0});
librarian.add(S.transport).writePointer(libTransport);
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])});
// a fault in the store's request frees the gate too
answer = () => ({throws: true});
assert.deepEqual(storeSender.request('810100'), {refused: 'unavailable', why: 'fault'});
assert.equal(gate.owner, '');
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])});
assert.equal(sender.request(24, 18).rc, 0);

// ---- a native fault: nothing more is sent through HX Edit, and the gate is let go
answer = () => ({throws: true});
assert.deepEqual(sender.request(24, 18), {lost: true, why: 'fault'});
assert.equal(gate.owner, '');
answer = () => ({rc: 0, result: Uint8Array.from([0x81, 0x77, 0x00])});
before = requests.length;
assert.deepEqual(sender.request(24, 18), {refused: 'unavailable', why: 'fault'});
assert.equal(requests.length, before);
assert.equal(sender.status().why, 'fault');

// ---- the exports the launcher calls
const none = live.floorSettingsLiveExports(() => null);
assert.deepEqual(none.floorSettingStatus(), {ready: false, why: 'unavailable'});
assert.deepEqual(none.floorSettingRequest(24, 18, null), {refused: 'unavailable', why: 'not-installed'});
const some = live.floorSettingsLiveExports(() => sender);
assert.equal(some.floorSettingStatus().why, 'fault');
assert.deepEqual(Object.keys(some).sort(), ['floorSettingRequest', 'floorSettingStatus']);

// ---- not x86: refused
global.Process.arch = 'x64';
assert.throws(() => live.installFloorSettingsLive({}), /needs HX Edit x86/);
console.log('floor settings live probe passed');
