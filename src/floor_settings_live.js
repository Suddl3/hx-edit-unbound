'use strict';

// Changing one of the Floor's Global Settings while HX Edit is open (floor_settings_change.py, docs/FLOOR-SETTINGS.md).
// Each request goes out through HX Edit's own request sender on its editor service (service 6), as HX Edit's own
// Global Settings page does, and its answer comes back the same way. Two commands only, and no others: 24 (0x18, read
// one setting, params {118: id}) and 25 (0x19, write one, params {118: id, 119: value}). The params are made here from
// (command, id, value), never taken as bytes. A value is true / false or a whole number up to 0xffff; the settings that
// may hold the Unbound settings (FLOOR_SETTINGS_WORDS) also take a pack word (floor_unbound.py: bits 31..27 01010).
// HX Edit 3.82 x86 only. Installed only with settings.json
// "floorSettingsChange": true.
//
// What it relies on (offsets from the module's base; the same functions as floor_store_live.js, checked the same way):
//   0x477410  the transport's request (thiscall: transport, service, command, params variant, result variant): one
//             message, up to 5 s for its answer; 0 (the result filled), the Floor's own error code, or HX Edit's own
//             (-19, -25, -28, -1000, -2000). A link that closed under a request returns 0 with nothing in the result.
//   0x5a7dc0  msgpack bytes to a variant (cdecl)   0x5a7ed0  a variant to msgpack (cdecl; the writer's vtable 0x8ac12c)
//   0x1a1b30  a variant's destructor   0x61bcb3  the C runtime's free   0x554020  a service is ready (thiscall, 0)
//   0x554010  the offline device (a legacy path: never used here)
//   HX Edit's editor-librarian (vtable 0x963dfc) + 0x140 = its editor service, HelixEditorService (vtable 0x965244):
//   the editor-librarian's connect (its vtable slot 0x1c, 0x502510) builds it (constructor 0x51acb0) and stores it
//   there, beside the librarian service at + 0x148. The service + 0x38 = its transport, as for every HelixServiceBase:
//   HX Edit's own write-one (0x534c90, called from the editor's vtable slot 0x40 with editor + 0x140) and read-one
//   (0x525690) send 0x19 / 0x18 on [service + 0x38] with service 6. The transport is freed on a disconnect, so it is
//   walked to again before every request, never kept.
//
// Types through HX Edit (read from its code): the params' msgpack is made a variant (a positive whole number becomes a
// 64-bit unsigned one, true / false a bool) and written back by HX Edit's encoder in the shortest form, keys too, so
// the Floor gets the same bytes; the Floor's answer is read the same way and written back here by the same encoder,
// so a bool stays a bool and a number a number.
//
// Threads, as floor_store_live.js: requests go only from Frida's JS thread (the RPC export), one at a time; HX Edit's
// own requests are counted by a hook (counting only) and ours is not sent while one of them is in flight on the same
// transport; one HX Edit starts on that transport while ours is out is held at the hook's entry, at most
// FLOOR_SETTINGS_HOLD_MAX. A native fault turns the sender off for the launch. options.gate is shared with the capture
// store's sender (floor_store_live.js): whoever holds it sends, the other refuses (busy), so the two never send at once
// and never hold each other's requests.
// After a backup (85) or a restore (86) of HX Edit's own, nothing is sent for FLOOR_SETTINGS_BACKUP_HOLD seconds: the
// Floor builds 85's answer in a buffer that 86 uses too.

const floorSettingsLiveAt = Object.freeze({
  request: 0x477410, decode: 0x5a7dc0, encode: 0x5a7ed0, destroy: 0x1a1b30, free: 0x61bcb3, ready: 0x554020,
  offline: 0x554010,
  editorVtable: 0x963dfc, editorServiceVtable: 0x965244, writerVtable: 0x8ac12c,
  editorService: 0x140, transport: 0x38,
});
// [FNV-1a (32 bits) of the first 24 bytes with the relocated ones counted as 0, the offsets of the relocated ones]
// (the same functions and hashes as floor_store_live.js's table)
const floorSettingsLiveGuards = Object.freeze({
  '477410': [0x53f3c4f9, [6, 7, 8, 9]],
  '5a7dc0': [0x6b3eea5f, [6, 7, 8, 9, 22, 23]],
  '5a7ed0': [0x941c9d45, []],
  '1a1b30': [0x987de2c9, [16, 17, 18, 19]],
  '61bcb3': [0x5c3c8a0f, []],
  '554020': [0xbed8e1ed, []],
  '554010': [0xb822cd2d, []],
});
const FLOOR_SETTINGS_SERVICE = 6, FLOOR_SETTINGS_READ = 24, FLOOR_SETTINGS_WRITE = 25;
const FLOOR_SETTINGS_KEY_ID = 118, FLOOR_SETTINGS_KEY_VALUE = 119;
const FLOOR_SETTINGS_BACKUP = Object.freeze([0x55, 0x56]);   // HX Edit's own read all (its backup) and write all (its restore)
const FLOOR_SETTINGS_NIL = 9, FLOOR_SETTINGS_GUARD_BYTES = 24;
const FLOOR_SETTINGS_MAX_RESULT = 4096;     // one answer: {119: value} (and 118)
const FLOOR_SETTINGS_MAX_VALUE = 0xffff;    // a value of the list's words (the largest is 7), or an Unbound number
// the settings that may hold the Unbound settings' pack words: the firmware's storage order (floor_unbound.WORDS)
const FLOOR_SETTINGS_WORDS = Object.freeze([58, 59, 62, 63, 120, 121, 123, 124, 125, 129, 130, 131, 132, 61, 74, 122, 118, 119]);
const FLOOR_SETTINGS_PACK = 0xa;            // bits 31..27 of a pack word
const FLOOR_SETTINGS_HOLD_MAX = 6.0;        // s: an HX Edit request on our transport is held at most this long (5 s wait + 1)
const FLOOR_SETTINGS_HOLD_STEP = 0.001;
const FLOOR_SETTINGS_BACKUP_HOLD = 60.0;    // s after HX Edit's own 85 or 86
const FLOOR_SETTINGS_LOCAL = Object.freeze({'-19': 'no free request slot in HX Edit', '-25': 'HX Edit could not write to the Floor',
  '-28': 'no answer from the Floor in 5 s', '-1000': 'an error answer without a code', '-2000': 'HX Edit could not encode the request'});

function floorSettingsLiveHash(bytes, mask) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < bytes.length; i++) {
    hash ^= mask.includes(i) ? 0 : bytes[i];
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

function floorSettingsLiveToHex(bytes) {
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

// A whole number 0..0xffffffff as msgpack (the shortest form, as HX Edit's encoder writes it)
function floorSettingsLiveUint(n) {
  if (n < 0x80) return [n];
  if (n < 0x100) return [0xcc, n];
  if (n < 0x10000) return [0xcd, n >> 8, n & 0xff];
  return [0xce, n >>> 24, (n >>> 16) & 0xff, (n >>> 8) & 0xff, n & 0xff];
}

function floorSettingsLivePackWord(id, value) {
  return FLOOR_SETTINGS_WORDS.includes(id) && Number.isInteger(value) && value >= 0 && value <= 0xffffffff
    && value >>> 27 === FLOOR_SETTINGS_PACK;
}

// The params of one request, as msgpack bytes, or null when they are not ones this sender makes: command 24 with
// {118: id}, or 25 with {118: id, 119: value}, value true / false or a whole number 0..0xffff (for
// FLOOR_SETTINGS_WORDS also a pack word).
function floorSettingsLiveParams(command, id, value) {
  if (command !== FLOOR_SETTINGS_READ && command !== FLOOR_SETTINGS_WRITE) return null;
  if (!Number.isInteger(id) || id < 0 || id > 0xffff) return null;
  const out = [command === FLOOR_SETTINGS_READ ? 0x81 : 0x82, FLOOR_SETTINGS_KEY_ID, ...floorSettingsLiveUint(id)];
  if (command === FLOOR_SETTINGS_READ) return value === undefined || value === null ? Uint8Array.from(out) : null;
  if (value === true || value === false) out.push(FLOOR_SETTINGS_KEY_VALUE, value ? 0xc3 : 0xc2);
  else if ((Number.isInteger(value) && value >= 0 && value <= FLOOR_SETTINGS_MAX_VALUE) || floorSettingsLivePackWord(id, value)) out.push(FLOOR_SETTINGS_KEY_VALUE, ...floorSettingsLiveUint(value));
  else return null;
  return Uint8Array.from(out);
}

// The byte check of every function the sender uses: '' when all match, or what does not. A hook changes the first bytes of
// the function it is put on (at once or a little later), and the capture store's sender hooks the request function too,
// so the launcher runs this before either hook goes in and hands the answer to the install (options.guard).
function floorSettingsLiveGuard() {
  try {
    if (Process.arch !== 'ia32' || Process.pointerSize !== 4) return 'needs HX Edit x86';
    for (const [rva, [hash, mask]] of Object.entries(floorSettingsLiveGuards)) {
      const bytes = new Uint8Array(Process.mainModule.base.add(parseInt(rva, 16)).readByteArray(FLOOR_SETTINGS_GUARD_BYTES));
      if (floorSettingsLiveHash(bytes, mask) !== hash) return `native guard failed at ${rva}`;
    }
    return '';
  } catch (error) {
    return `native guard failed: ${error.message}`;
  }
}

// options.guard: floorSettingsLiveGuard()'s answer from before any hook went in; without it the check runs here.
// options.editors(): HX Edit's editor-librarian objects as nam_view.js knows them (checked here by their vtable).
// options.gate: {owner} shared with the capture store's sender. options.now / sleep: the clock (ms) and the hold's
// sleep (s), for the probe; Date.now and Thread.sleep otherwise.
function installFloorSettingsLive(options = {}) {
  const guard = typeof options.guard === 'string' ? options.guard : floorSettingsLiveGuard();
  if (guard) throw new Error(`Floor settings live: ${guard}`);
  const editors = typeof options.editors === 'function' ? options.editors : () => [];
  const gate = options.gate && typeof options.gate === 'object' ? options.gate : {owner: ''};
  const now = typeof options.now === 'function' ? options.now : () => Date.now();
  const sleep = typeof options.sleep === 'function' ? options.sleep : seconds => Thread.sleep(seconds);
  const base = Process.mainModule.base, at = rva => base.add(rva);
  const A = floorSettingsLiveAt;
  const request = new NativeFunction(at(A.request), 'int', ['pointer', 'uint', 'uint', 'pointer', 'pointer'], 'thiscall');
  const decode = new NativeFunction(at(A.decode), 'int', ['pointer', 'uint', 'pointer', 'int']);
  const encode = new NativeFunction(at(A.encode), 'uint8', ['pointer', 'pointer', 'int']);
  const destroy = new NativeFunction(at(A.destroy), 'void', ['pointer'], 'thiscall');
  const free = new NativeFunction(at(A.free), 'void', ['pointer']);
  const isReady = new NativeFunction(at(A.ready), 'uint8', ['pointer', 'int'], 'thiscall');
  const isOffline = new NativeFunction(at(A.offline), 'uint8', ['pointer'], 'thiscall');

  const inFlight = new Map();     // transport -> HX Edit's own requests in it now
  const seen = new Map();         // service number -> the transport HX Edit last sent a request on for it
  let sending = false, sendingOn = '', ownThread = 0, broken = '', sent = 0, backupAt = null;
  const counts = {hx6: 0, held: 0, heldMs: 0, heldOut: 0, backups: 0};

  Interceptor.attach(at(A.request), {
    onEnter(args) {
      this.counted = null;
      if (sending && this.threadId === ownThread) return;           // our own request
      const transport = this.context.ecx.toString(), service = args[0].toUInt32() & 0xffff;
      if (service === FLOOR_SETTINGS_SERVICE) {
        counts.hx6++;
        if (FLOOR_SETTINGS_BACKUP.includes(args[1].toUInt32() & 0xffff)) { backupAt = now(); counts.backups++; this.backup = true; }
      }
      if (sending && sendingOn === transport) {                     // ours is out on this transport: held until it is back
        const started = now();
        counts.held++;
        while (sending && sendingOn === transport && now() - started < FLOOR_SETTINGS_HOLD_MAX * 1000) sleep(FLOOR_SETTINGS_HOLD_STEP);
        counts.heldMs = Math.max(counts.heldMs, Math.round(now() - started));
        if (sending && sendingOn === transport) counts.heldOut++;
      }
      this.counted = transport;
      inFlight.set(transport, (inFlight.get(transport) || 0) + 1);
      seen.set(service, transport);
    },
    onLeave() {
      if (this.backup) backupAt = now();                            // (the 60 s count from its end too)
      if (!this.counted) return;
      const left = (inFlight.get(this.counted) || 1) - 1;
      if (left > 0) inFlight.set(this.counted, left); else inFlight.delete(this.counted);
    },
  });

  function nilVariant() {
    const variant = Memory.alloc(16);
    variant.writeByteArray(new Uint8Array(16));
    variant.writeU32(FLOOR_SETTINGS_NIL);
    return variant;
  }

  // The editor service's transport, walked to now, or why not.
  function transport() {
    let list = [];
    try { list = editors() || []; } catch (_) { list = []; }
    for (const editor of list) {
      if (!editor || editor.isNull() || !editor.readPointer().equals(at(A.editorVtable))) continue;
      const service = editor.add(A.editorService).readPointer();
      if (service.isNull() || !service.readPointer().equals(at(A.editorServiceVtable))) return {why: 'no-service'};
      if ((isOffline(service) & 0xff) !== 0) return {why: 'offline'};
      if ((isReady(service, 0) & 0xff) === 0) return {why: 'not-connected'};
      const found = service.add(A.transport).readPointer();
      if (found.isNull()) return {why: 'not-connected'};
      const learnt = seen.get(FLOOR_SETTINGS_SERVICE);
      if (learnt !== undefined && learnt !== found.toString()) return {why: 'transport-changed'};
      return {transport: found};
    }
    return {why: 'no-editor'};
  }

  function backupLeft() {
    if (backupAt === null) return 0;
    const left = FLOOR_SETTINGS_BACKUP_HOLD - (now() - backupAt) / 1000;
    return left > 0 ? left : 0;
  }

  function encodeResult(variant) {
    const writer = Memory.alloc(0x1c);
    writer.writePointer(at(A.writerVtable));
    writer.add(4).writeU32(0); writer.add(8).writeU32(0); writer.add(0xc).writeU32(0x100);
    writer.add(0x10).writePointer(NULL); writer.add(0x14).writeU32(0); writer.add(0x18).writeU32(0);
    try {
      if ((encode(variant, writer, 0) & 0xff) === 0) return null;
      const data = writer.add(0x10).readPointer(), length = writer.add(0x18).readU32();
      if (data.isNull() || length === 0 || length > FLOOR_SETTINGS_MAX_RESULT) return null;
      return new Uint8Array(data.readByteArray(length));
    } finally {
      const data = writer.add(0x10).readPointer();
      if (!data.isNull()) free(data);
    }
  }

  function status() {
    const said = {sending, sent, backup: Math.ceil(backupLeft()), ...counts};
    if (broken) return {ready: false, why: broken, ...said};
    if (sending) return {ready: false, why: 'sending', ...said};
    if (gate.owner) return {ready: false, why: 'link', ...said};
    if (backupLeft() > 0) return {ready: false, why: 'backup', ...said};
    try {
      const found = transport();
      return found.transport ? {ready: true, ...said} : {ready: false, why: found.why, ...said};
    } catch (_) {
      return {ready: false, why: 'fault', ...said};
    }
  }

  // One request: command 24 (read one) or 25 (write one). Answers {rc: 0, result: hex} (the reply's result, msgpack),
  // {rc: 0, nil: true} (no result), {rc: N, local} (an error code; local: HX Edit's own), or {refused: kind, why} when
  // nothing was sent: busy (HX Edit, or the store's sender, is using the link now; a backup or restore of HX Edit's),
  // not-ready, bad (not a request this sender makes), unavailable; or {lost: true, why} when a fault came once the
  // request had been handed to HX Edit (it may have reached the Floor: never said to be not sent).
  function send(command, id, value) {
    if (broken) return {refused: 'unavailable', why: broken};
    if (sending) return {refused: 'in-flight'};
    const params = floorSettingsLiveParams(command, id, value);
    if (!params) return {refused: 'bad', why: 'params'};
    if (gate.owner) return {refused: 'busy', why: 'link'};
    if (backupLeft() > 0) return {refused: 'busy', why: 'backup'};
    let found;
    try { found = transport(); } catch (_) { return {refused: 'not-ready', why: 'fault'}; }
    if (!found.transport) return {refused: 'not-ready', why: found.why};
    const key = found.transport.toString();
    sending = true;                           // (with the JS lock held: HX Edit's requests on `key` are held from now on)
    sendingOn = key;
    ownThread = Process.getCurrentThreadId();
    gate.owner = 'settings';
    const input = nilVariant(), output = nilVariant();
    let gone = false;                         // the request was handed to HX Edit: it may have reached the Floor
    try {
      const buffer = Memory.alloc(params.length);
      buffer.writeByteArray(params);
      if (decode(buffer, params.length, input, 0) <= 0) return {refused: 'bad', why: 'decode'};
      // the transport walked to again (a disconnect frees it), then the checks, then the send: no native call between
      // the in-flight check and the send, and a request HX Edit starts meanwhile is held at the hook
      let again;
      try { again = transport(); } catch (_) { again = {why: 'fault'}; }
      if (!again.transport) return {refused: 'not-ready', why: again.why};
      if (!again.transport.equals(found.transport)) return {refused: 'not-ready', why: 'transport-changed'};
      if (backupLeft() > 0) return {refused: 'busy', why: 'backup'};
      if (inFlight.get(key)) return {refused: 'busy', why: 'hx-edit'};
      sent++;
      gone = true;
      const rc = request(found.transport, FLOOR_SETTINGS_SERVICE, command, input, output);
      if (rc !== 0) return Object.prototype.hasOwnProperty.call(FLOOR_SETTINGS_LOCAL, String(rc)) ? {rc, local: FLOOR_SETTINGS_LOCAL[String(rc)]} : {rc};
      if (output.readU32() === FLOOR_SETTINGS_NIL) return {rc: 0, nil: true};
      const bytes = encodeResult(output);
      if (!bytes) return {rc: 0, nil: true, why: 'encode'};
      return {rc: 0, result: floorSettingsLiveToHex(bytes)};
    } catch (error) {
      broken = 'fault';                       // a native fault: nothing more is sent through HX Edit this launch
      return gone ? {lost: true, why: 'fault'} : {refused: 'unavailable', why: 'fault'};
    } finally {
      try { destroy(input); destroy(output); } catch (_) { broken = broken || 'fault'; }
      sending = false;
      sendingOn = '';
      ownThread = 0;
      if (gate.owner === 'settings') gate.owner = '';
    }
  }

  return {status, request: send, inFlight: () => inFlight.size, counts: () => ({...counts})};
}

// The RPC exports the launcher calls (floor_settings_change.py, as exports_sync.floor_setting_status /
// floor_setting_request: frida-python turns those names into these). live() is the installed sender, or null.
function floorSettingsLiveExports(live) {
  return {
    floorSettingStatus() {
      const sender = live();
      return sender ? sender.status() : {ready: false, why: 'unavailable'};
    },
    floorSettingRequest(command, id, value) {
      const sender = live();
      return sender ? sender.request(command, id, value) : {refused: 'unavailable', why: 'not-installed'};
    },
  };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {floorSettingsLiveAt, floorSettingsLiveGuards, floorSettingsLiveHash, floorSettingsLiveParams,
    floorSettingsLiveToHex, floorSettingsLiveGuard, installFloorSettingsLive, floorSettingsLiveExports, FLOOR_SETTINGS_LOCAL};
}
