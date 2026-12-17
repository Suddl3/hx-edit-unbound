'use strict';

// The Floor's capture store while HX Edit is open (floor_store_live.py). Each 0x13 store request goes out through HX
// Edit's own request sender on its librarian service (service 2), and its answer comes back the same way, so a capture
// can be sent to the Floor or removed from it without closing HX Edit. HX Edit 3.82 x86 only.
//
// What it relies on (offsets from the module's base):
//   0x477410  the transport's request (thiscall: transport, service, command, params variant, result variant). It sends
//             one message, waits up to 5 s for the answer with its sequence number and returns 0 (the result variant is
//             filled), the Floor's own error code, or a code of HX Edit's own: -19 no free request slot, -25 the write
//             failed, -28 no answer in 5 s, -1000 an error answer without a code, -2000 the request could not be encoded.
//             A link that closed under a request returns 0 with nothing in the result: that is a failure here.
//   0x5a7dc0  msgpack bytes to a variant (cdecl; a str becomes a data variant)   0x5a7ed0  a variant to msgpack (cdecl;
//             the growable writer's vtable is 0x8ac12c)   0x1a1b30  a variant's destructor   0x61bcb3  the C runtime's free
//   0x554020  a service is ready (thiscall, argument 0)   0x554010  the offline device (a legacy path: never used here)
//   HX Edit's editor-librarian (vtable 0x963dfc) + 0x148 = its librarian service (vtable 0x966244); the service + 0x38 =
//   its transport. The transport is freed on a disconnect, so it is walked to again before every request, never kept.
// Each function is checked before anything is installed: a hash of its first 24 bytes, with the bytes the loader
// relocates left out. On any mismatch nothing is installed, and the library queues its actions as before.
//
// Threads. Requests are sent only from Frida's JS thread (the RPC export), never from a hook on one of HX Edit's
// threads: a request blocks up to 5 s, the UI must not, and on the service's reader thread it could never see its own
// answer. One at a time. HX Edit's own requests are counted by a hook on the request (counting only: it changes nothing)
// and a store request is not sent while one of them is in flight on the same transport, because a request is written as
// two pieces (header, then body) and another thread's request between them would corrupt the stream. While a store
// request is out, a request HX Edit starts on that same transport is held at the hook's entry (before it writes
// anything) until ours has come back: `sending` is set with the JS lock held, so each of HX Edit's requests is either
// counted before our in-flight check or held until we are done. The hold is bounded (FLOOR_STORE_HOLD_MAX, past HX
// Edit's own 5 s wait), so a store request that never comes back cannot stop HX Edit: by then our two writes are long
// done (a request only waits after it has written).
// A call into HX Edit runs with the JS lock released (Frida's cooperative scheduling), so HX Edit's threads are never
// held up by this script while it waits for the Floor.

const floorStoreLiveAt = Object.freeze({
  request: 0x477410, decode: 0x5a7dc0, encode: 0x5a7ed0, destroy: 0x1a1b30, free: 0x61bcb3, ready: 0x554020,
  offline: 0x554010,
  editorVtable: 0x963dfc, librarianVtable: 0x966244, writerVtable: 0x8ac12c,
  librarianService: 0x148, transport: 0x38,
});
// [FNV-1a (32 bits) of the first 24 bytes with the relocated ones counted as 0, the offsets of the relocated ones]
const floorStoreLiveGuards = Object.freeze({
  '477410': [0x53f3c4f9, [6, 7, 8, 9]],
  '5a7dc0': [0x6b3eea5f, [6, 7, 8, 9, 22, 23]],
  '5a7ed0': [0x941c9d45, []],
  '1a1b30': [0x987de2c9, [16, 17, 18, 19]],
  '61bcb3': [0x5c3c8a0f, []],
  '554020': [0xbed8e1ed, []],
  '554010': [0xb822cd2d, []],
});
const FLOOR_STORE_SERVICE = 2, FLOOR_STORE_COMMAND = 0x13, FLOOR_STORE_NIL = 9, FLOOR_STORE_GUARD_BYTES = 24;
const FLOOR_STORE_MAX_PARAMS = 4096;      // one request's params (a PUT: 960 B of data and its keys)
const FLOOR_STORE_MAX_RESULT = 65536;     // one answer (a READ piece, a LIST page)
const FLOOR_STORE_HOLD_MAX = 6.0;         // s: an HX Edit request on our transport is held at most this long (5 s wait + 1)
const FLOOR_STORE_HOLD_STEP = 0.001;      // s: how often a held request looks again (Thread.sleep lets the JS lock go)
// HX Edit's own codes (never the Floor's: the store's codes are -3, -32, -46 and -60..-68)
const FLOOR_STORE_LOCAL = Object.freeze({'-19': 'no free request slot in HX Edit', '-25': 'HX Edit could not write to the Floor',
  '-28': 'no answer from the Floor in 5 s', '-1000': 'an error answer without a code', '-2000': 'HX Edit could not encode the request'});

function floorStoreLiveHash(bytes, mask) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < bytes.length; i++) {
    hash ^= mask.includes(i) ? 0 : bytes[i];
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

function floorStoreLiveFromHex(text) {
  if (typeof text !== 'string' || text.length % 2 || !/^[0-9a-f]*$/i.test(text)) return null;
  const bytes = new Uint8Array(text.length / 2);
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(text.substr(2 * i, 2), 16);
  return bytes;
}

function floorStoreLiveToHex(bytes) {
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

// options.editors(): HX Edit's editor-librarian objects as nam_view.js knows them (checked here by their vtable).
// options.busy(): true while Unbound's own IR / NAM work is under way (nothing is sent then).
// options.pause(on, seconds): Unbound's own slot discovery and version rounds are not started while a click's store
// session runs (namView.setFloorStorePause: its own flag, not the workflow's, which busy() reads). options.now / sleep:
// the clock (ms) and the hold's sleep (s), for the probe; Date.now and Thread.sleep otherwise. options.gate: {owner}
// shared with the Floor settings sender (floor_settings_live.js), when that is installed: whoever holds it sends, the
// other refuses (busy), so the two never send at once and never hold each other's requests. Without it, as before.
function installFloorStoreLive(options = {}) {
  if (Process.arch !== 'ia32' || Process.pointerSize !== 4) throw new Error('Floor store live: needs HX Edit x86');
  const editors = typeof options.editors === 'function' ? options.editors : () => [];
  const unboundBusy = typeof options.busy === 'function' ? options.busy : () => false;
  const pauseUnbound = typeof options.pause === 'function' ? options.pause : null;
  const now = typeof options.now === 'function' ? options.now : () => Date.now();
  const sleep = typeof options.sleep === 'function' ? options.sleep : seconds => Thread.sleep(seconds);
  const gate = options.gate && typeof options.gate === 'object' ? options.gate : null;
  const base = Process.mainModule.base, at = rva => base.add(rva);
  for (const [rva, [hash, mask]] of Object.entries(floorStoreLiveGuards)) {
    const bytes = new Uint8Array(at(parseInt(rva, 16)).readByteArray(FLOOR_STORE_GUARD_BYTES));
    if (floorStoreLiveHash(bytes, mask) !== hash) throw new Error(`Floor store live: native guard failed at ${rva}`);
  }
  const A = floorStoreLiveAt;
  const request = new NativeFunction(at(A.request), 'int', ['pointer', 'uint', 'uint', 'pointer', 'pointer'], 'thiscall');
  const decode = new NativeFunction(at(A.decode), 'int', ['pointer', 'uint', 'pointer', 'int']);
  const encode = new NativeFunction(at(A.encode), 'uint8', ['pointer', 'pointer', 'int']);
  const destroy = new NativeFunction(at(A.destroy), 'void', ['pointer'], 'thiscall');
  const free = new NativeFunction(at(A.free), 'void', ['pointer']);
  const isReady = new NativeFunction(at(A.ready), 'uint8', ['pointer', 'int'], 'thiscall');
  const isOffline = new NativeFunction(at(A.offline), 'uint8', ['pointer'], 'thiscall');

  const inFlight = new Map();     // transport -> HX Edit's own requests in it now
  const seen = new Map();         // service number -> the transport HX Edit last sent a request on for it
  let sending = false, sendingOn = '', ownThread = 0, broken = '', sent = 0;
  // for trace.log: HX Edit's own librarian-service requests (does it poll when idle?), and the ones held behind ours
  const counts = {hx2: 0, held: 0, heldMs: 0, heldOut: 0};

  Interceptor.attach(at(A.request), {
    onEnter(args) {
      this.counted = null;
      if (sending && this.threadId === ownThread) return;           // our own request
      const transport = this.context.ecx.toString(), service = args[0].toUInt32() & 0xffff;
      if (service === FLOOR_STORE_SERVICE) counts.hx2++;
      if (sending && sendingOn === transport) {                     // ours is out on this transport: held until it is back
        const started = now();
        counts.held++;
        while (sending && sendingOn === transport && now() - started < FLOOR_STORE_HOLD_MAX * 1000) sleep(FLOOR_STORE_HOLD_STEP);
        counts.heldMs = Math.max(counts.heldMs, Math.round(now() - started));
        if (sending && sendingOn === transport) counts.heldOut++;   // (ours never came back: let it go, it has written)
      }
      this.counted = transport;
      inFlight.set(transport, (inFlight.get(transport) || 0) + 1);
      seen.set(service, transport);
    },
    onLeave() {
      if (!this.counted) return;
      const left = (inFlight.get(this.counted) || 1) - 1;
      if (left > 0) inFlight.set(this.counted, left); else inFlight.delete(this.counted);
    },
  });

  function nilVariant() {
    const variant = Memory.alloc(16);
    variant.writeByteArray(new Uint8Array(16));
    variant.writeU32(FLOOR_STORE_NIL);
    return variant;
  }

  // The librarian service's transport, walked to now, or why not.
  function transport() {
    let list = [];
    try { list = editors() || []; } catch (_) { list = []; }
    for (const editor of list) {
      if (!editor || editor.isNull() || !editor.readPointer().equals(at(A.editorVtable))) continue;
      const service = editor.add(A.librarianService).readPointer();
      if (service.isNull() || !service.readPointer().equals(at(A.librarianVtable))) return {why: 'no-librarian'};
      if ((isOffline(service) & 0xff) !== 0) return {why: 'offline'};
      if ((isReady(service, 0) & 0xff) === 0) return {why: 'not-connected'};
      const found = service.add(A.transport).readPointer();
      if (found.isNull()) return {why: 'not-connected'};
      const learnt = seen.get(FLOOR_STORE_SERVICE);
      if (learnt !== undefined && learnt !== found.toString()) return {why: 'transport-changed'};
      return {transport: found};
    }
    return {why: 'no-editor'};
  }

  function encodeResult(variant) {
    const writer = Memory.alloc(0x1c);
    writer.writePointer(at(A.writerVtable));
    writer.add(4).writeU32(0); writer.add(8).writeU32(0); writer.add(0xc).writeU32(0x100);
    writer.add(0x10).writePointer(NULL); writer.add(0x14).writeU32(0); writer.add(0x18).writeU32(0);
    try {
      if ((encode(variant, writer, 0) & 0xff) === 0) return null;
      const data = writer.add(0x10).readPointer(), length = writer.add(0x18).readU32();
      if (data.isNull() || length === 0 || length > FLOOR_STORE_MAX_RESULT) return null;
      return new Uint8Array(data.readByteArray(length));
    } finally {
      const data = writer.add(0x10).readPointer();
      if (!data.isNull()) free(data);
    }
  }

  function status() {
    const said = {sending, sent, ...counts};
    if (broken) return {ready: false, why: broken, ...said};
    if (sending) return {ready: false, why: 'sending', ...said};     // a request of ours is still inside HX Edit
    if (gate && gate.owner) return {ready: false, why: 'link', ...said};   // the Floor settings sender's request is out
    try {
      if (unboundBusy()) return {ready: false, why: 'busy', ...said};    // an IR / NAM transfer of ours: the click waits
      const found = transport();
      return found.transport ? {ready: true, ...said} : {ready: false, why: found.why, ...said};
    } catch (_) {
      return {ready: false, why: 'fault', ...said};
    }
  }

  // A click's whole store session: Unbound's own slot discovery and version rounds wait (on: true), and go on again
  // (on: false). seconds bounds it on the view's side, should the off never come.
  function pause(on, seconds) {
    if (!pauseUnbound) return false;
    try { pauseUnbound(on === true, seconds); return true; } catch (_) { return false; }
  }

  // One 0x13 request: params = its msgpack map, as hex. Answers {rc: 0, result: hex} (the reply's result, msgpack),
  // {rc: 0, nil: true} (no result: the link closed), {rc: N, local} (an error code; local: HX Edit's own) or
  // {refused: why} when nothing was sent (busy: HX Edit or Unbound is using the Floor now; not-ready; unavailable).
  function send13(hex) {
    if (broken) return {refused: 'unavailable', why: broken};
    if (sending) return {refused: 'in-flight'};
    const params = floorStoreLiveFromHex(hex);
    if (!params || !params.length || params.length > FLOOR_STORE_MAX_PARAMS) return {refused: 'bad', why: 'params'};
    if (gate && gate.owner) return {refused: 'busy', why: 'link'};
    let found;
    try {
      if (unboundBusy()) return {refused: 'busy', why: 'unbound'};
      found = transport();
    } catch (_) {
      return {refused: 'not-ready', why: 'fault'};
    }
    if (!found.transport) return {refused: 'not-ready', why: found.why};
    const key = found.transport.toString();
    sending = true;                           // (with the JS lock held: HX Edit's requests on `key` are held from now on)
    sendingOn = key;
    ownThread = Process.getCurrentThreadId();
    if (gate) gate.owner = 'store';
    const input = nilVariant(), output = nilVariant();
    try {
      // decoded first (a native call: the JS lock is let go during it), so nothing native comes between the check for
      // HX Edit's own requests and the send
      const buffer = Memory.alloc(params.length);
      buffer.writeByteArray(params);
      if (decode(buffer, params.length, input, 0) <= 0) return {refused: 'bad', why: 'decode'};
      // the transport walked to again (a disconnect frees it), then the in-flight check, then the send: no native call
      // between those last two, and a request HX Edit starts meanwhile is held at the hook
      let again;
      try { again = transport(); } catch (_) { again = {why: 'fault'}; }
      if (!again.transport) return {refused: 'not-ready', why: again.why};
      if (!again.transport.equals(found.transport)) return {refused: 'not-ready', why: 'transport-changed'};
      if (unboundBusy()) return {refused: 'busy', why: 'unbound'};
      if (inFlight.get(key)) return {refused: 'busy', why: 'hx-edit'};
      sent++;
      const rc = request(found.transport, FLOOR_STORE_SERVICE, FLOOR_STORE_COMMAND, input, output);
      if (rc !== 0) return Object.prototype.hasOwnProperty.call(FLOOR_STORE_LOCAL, String(rc)) ? {rc, local: FLOOR_STORE_LOCAL[String(rc)]} : {rc};
      if (output.readU32() === FLOOR_STORE_NIL) return {rc: 0, nil: true};
      const bytes = encodeResult(output);
      if (!bytes) return {rc: 0, nil: true, why: 'encode'};
      return {rc: 0, result: floorStoreLiveToHex(bytes)};
    } catch (error) {
      broken = 'fault';                       // a native fault: nothing more is sent through HX Edit this launch
      return {refused: 'unavailable', why: 'fault'};
    } finally {
      try { destroy(input); destroy(output); } catch (_) { broken = broken || 'fault'; }
      sending = false;
      sendingOn = '';
      ownThread = 0;
      if (gate && gate.owner === 'store') gate.owner = '';
    }
  }

  return {status, request: send13, pause, inFlight: () => inFlight.size, counts: () => ({...counts})};
}

// The RPC exports the launcher calls (floor_store_live.py, as exports_sync.floor_store_status / floor_store_request /
// floor_store_pause:
// frida-python turns those names into these). live() is the installed sender, or null.
function floorStoreLiveExports(live, users = null) {
  // users(number, variant): who plays that store number with a block of that version (namView.storeUsers), asked before a
  // Remove from Floor; without it, not known.
  return {
    floorStoreUsers(number, variant) {
      return users ? users(number, variant) : {state: 'unknown', reason: 'no-view'};
    },
    floorStoreStatus() {
      const sender = live();
      return sender ? sender.status() : {ready: false, why: 'unavailable'};
    },
    floorStoreRequest(hex) {
      const sender = live();
      return sender ? sender.request(hex) : {refused: 'unavailable', why: 'not-installed'};
    },
    floorStorePause(on, seconds) {
      const sender = live();
      return sender ? sender.pause(on, seconds) : false;
    },
  };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {floorStoreLiveAt, floorStoreLiveGuards, floorStoreLiveHash, floorStoreLiveFromHex, floorStoreLiveToHex,
    installFloorStoreLive, floorStoreLiveExports, FLOOR_STORE_LOCAL};
}
