'use strict';

// The Floor's capture store and its Global Settings while HX Edit is open, on HX Edit 3.82 for Mac (arm64): the twin of
// floor_store_live.js and floor_settings_live.js (Mac slice 8-1, docs/MAC-PLAN.md "Main's Floor features on the Mac").
// The launcher calls the same exports (floorStoreLiveExports, floorSettingsLiveExports: those two files are loaded for
// them and their pure parts; their x86 installs never run here), so floor_store_live.py and floor_settings_change.py run
// as they do on Windows.
//
// What differs from Windows, and why:
// - The request: HelixCmdDispatcher::DispatchCommand(dispatcher, service, command, params, result), Windows' request function,
//   with the same codes (-19 no free request slot, -25 the write failed, -28 no answer in 5 s, -1000, -2000). The
//   dispatcher is the service's +0x58 (Windows' transport, +0x38), freed on a disconnect, so it is walked to again for
//   every request, never kept.
// - The services: the HelixEditorLibrarian nam_view.js holds (presetEditor) has its editor service (HelixEditorService,
//   service 6) at +0x260 and its librarian service (HelixLibrarianService, service 2) at +0x270, each checked by its
//   vtable. A native (HelixCore) service speaks another protocol: nothing is sent on one.
// - Taking turns with HX Edit: each service makes its own dispatcher, and every request of HX Edit's own goes out under
//   the service's mutex (+0x10): isServiceOnline(true) answers with it held when the service is online, the request,
//   then L6Mutex::unlock. This sender does the same, on Frida's thread, so neither side's two writes (header, body) can
//   come between the other's, and no request of HX Edit's is held by a hook as on Windows. While one of HX Edit's own is
//   out, ours waits at the mutex (at most HX Edit's own 5 s) with the JS lock let go.
// - msgpack: MsgPackL6Variant::Deserialize (the bytes used, 0 when it could not) and Serialize into an L6Buffer made as
//   DispatchCommand makes its own (vtable, step 0x100, data +0x18, size +0x28), let go with ~L6Buffer; a variant is let go
//   with ~L6Variant. Both with the flag 0, as HX Edit's own requests use them.
// - HX Edit's own backup (85) and restore (86) on the editor service: seen by a counting hook on DispatchCommand
//   (macAttach; it changes nothing), for the Floor settings' 60 s wait after one, as on Windows.
const MAC_FLOOR_LINK_SYMBOLS = Object.freeze({
  request: '__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_',
  decode: '__ZN16MsgPackL6Variant11DeserializeEPKvmR9L6Variantb',
  encode: '__ZN16MsgPackL6Variant9SerializeERK9L6VariantR8L6Bufferh',
  variantGone: '__ZN9L6VariantD1Ev',
  bufferGone: '__ZN8L6BufferD1Ev',
  bufferTable: '__ZTV8L6Buffer+0x10',
  online: '__ZN16HelixServiceBase15isServiceOnlineEb',
  native: '__ZNK16HelixServiceBase8isNativeEv',
  unlock: '__ZN7L6Mutex6unlockEv',
  editorTable: '__ZTV20HelixEditorLibrarian+0x10',
  editorServiceTable: '__ZTV18HelixEditorService+0x10',
  librarianServiceTable: '__ZTV21HelixLibrarianService+0x10',
});
const MAC_FLOOR_LINK_LAYOUT = Object.freeze({
  editor: {editorService: 0x260, librarianService: 0x270},
  service: {mutex: 0x10, dispatcher: 0x58},
  buffer: {size: 0x30, flag: 0x8, mark: 0xc, step: 0x10, data: 0x18, room: 0x20, length: 0x28, stepSize: 0x100},
  variant: {size: 16, nil: 9},
});
// The two services and what each may be asked for here: the store's 0x13 on the librarian service, the settings' read
// one (24) and write one (25) on the editor service.
const MAC_FLOOR_LINK_SERVICES = Object.freeze({
  librarian: {number: 2, slot: 'librarianService', table: 'librarianServiceTable', missing: 'no-librarian', commands: [0x13]},
  editor: {number: 6, slot: 'editorService', table: 'editorServiceTable', missing: 'no-service', commands: [24, 25]},
});
const MAC_FLOOR_LINK_MAX_PARAMS = 4096;
const MAC_FLOOR_LINK_LOCAL = Object.freeze({'-19': 'no free request slot in HX Edit', '-25': 'HX Edit could not write to the Floor',
  '-28': 'no answer from the Floor in 5 s', '-1000': 'an error answer without a code', '-2000': 'HX Edit could not encode the request'});
const MAC_FLOOR_SETTINGS_BACKUP = Object.freeze([0x55, 0x56]);   // HX Edit's own read all (its backup) and write all (its restore)
const MAC_FLOOR_SETTINGS_BACKUP_HOLD = 60.0;                     // s after HX Edit's own 85 or 86 (floor_settings_live.js)
// Where each number above comes from: [symbol(+offset), the instruction, its word]. tests/test_mac_floor_link.py checks
// the words in the installed HX Edit when it is the pinned build.
const MAC_FLOOR_LINK_EVIDENCE = Object.freeze({
  // HX Edit's own read of one setting (6/24), the shape every request of its own has: the service's mutex taken by
  // isServiceOnline(true), the native path refused, the request on the service's +0x58, the mutex let go
  request: {sure: 'disassembly', at: [
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0xf4', 'mov w1, #0x1', '52800021'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0xf8', 'bl HelixServiceBase::isServiceOnline(bool)', '940658ac'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x104', 'bl HelixServiceBase::isNative', '94065922'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x418', 'ldr x0, [x21, #0x58] (the dispatcher)', 'f9402ea0'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x424', 'mov w1, #0x6', '528000c1'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x428', 'mov w2, #0x18', '52800302'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x42c', 'bl HelixCmdDispatcher::DispatchCommand', '97f0ed36'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x434', 'add x0, x21, #0x10 (the mutex)', '910042a0'],
    ['__ZN18HelixEditorService16getGlobalSettingEtR9L6Variant+0x438', 'bl L6Mutex::unlock', '940bbd2f'],
  ]},
  // isServiceOnline(take): the mutex +0x10 locked; online is +0x20, +0x54 and a dispatcher at +0x58; kept locked only
  // when online and asked to (true), let go otherwise
  online: {sure: 'disassembly', at: [
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x18', 'add x19, x0, #0x10', '91004013'],
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x20', 'bl L6Mutex::lock', '94056523'],
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x24', 'ldrb w8, [x20, #0x20]', '39408288'],
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x2c', 'ldrb w8, [x20, #0x54]', '39415288'],
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x34', 'ldr x8, [x20, #0x58]', 'f9402e88'],
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x44', 'tbz w21, #0, (let go)', '36000095'],
    ['__ZN16HelixServiceBase15isServiceOnlineEb+0x58', 'bl L6Mutex::unlock', '9405653d'],
  ]},
  // every service makes a dispatcher of its own
  dispatcher: {sure: 'disassembly', at: [
    ['__ZN16HelixServiceBase4openEv+0xfc', 'bl HelixCmdDispatcher::HelixCmdDispatcher', '97ea93fe'],
    ['__ZN16HelixServiceBase4openEv+0x100', 'str x21, [x19, #0x58]', 'f9002e75'],
  ]},
  // the editor-librarian's two services, as its connect stores them
  services: {sure: 'disassembly', at: [
    ['__ZN20HelixEditorLibrarian7connectERK8L6StringjjPjPP11IDevicePortj+0xd60', 'bl HelixEditorService::HelixEditorService', '9408bd47'],
    ['__ZN20HelixEditorLibrarian7connectERK8L6StringjjPjPP11IDevicePortj+0xd64', 'str x24, [x19, #0x260]', 'f9013278'],
    ['__ZN20HelixEditorLibrarian7connectERK8L6StringjjPjPP11IDevicePortj+0xd88', 'bl HelixLibrarianService::HelixLibrarianService', '94080e2e'],
    ['__ZN20HelixEditorLibrarian7connectERK8L6StringjjPjPP11IDevicePortj+0xd8c', 'str x23, [x19, #0x270]', 'f9013a77'],
    ['__ZN18HelixEditorServiceC2EP20HelixEditorLibrarianP11IDevicePortjjj+0x20', 'add x8, x8, #0x3b0 (vtable + 0x10)', '910ec108'],
    ['__ZN18HelixEditorServiceC2EP20HelixEditorLibrarianP11IDevicePortjjj+0x24', 'str x8, [x0]', 'f9000008'],
    ['__ZN21HelixLibrarianServiceC2EP20HelixEditorLibrarianP11IDevicePortjjj+0x30', 'add x8, x8, #0xd40 (vtable + 0x10)', '91350108'],
    ['__ZN21HelixLibrarianServiceC2EP20HelixEditorLibrarianP11IDevicePortjjj+0x34', 'str x8, [x0]', 'f9000008'],
  ]},
  // DispatchCommand's own codes and wait, and the L6Buffer it encodes the params into
  codes: {sure: 'disassembly', at: [
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x5c8', 'mov w24, #-2000', '1280f9f8'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x5d8', 'mov w24, #-19', '12800258'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x6cc', 'mov w1, #5000', '52827101'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x748', 'mov w24, #-25', '12800318'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x760', 'mov w24, #-28', '12800378'],
  ]},
  buffer: {sure: 'disassembly', at: [
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x444', 'add x26, x26, #0x7c8 (L6Buffer vtable + 0x10)', '911f235a'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x448', 'str x26, [sp, #0x20]', 'f90013fa'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x458', 'stp x8 (0x100), xzr, [sp, #0x30]', 'a9037fe8'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x468', 'mov w2, #0x0', '52800002'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x46c', 'bl MsgPackL6Variant::Serialize', '9419f8c0'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x480', 'ldr x8, [sp, #0x48] (its size)', 'f94027e8'],
    ['__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_+0x664', 'ldr x26, [sp, #0x38] (its data)', 'f9401ffa'],
    ['__ZN8L6BufferD1Ev+0x20', 'ldr x0, [x20, #0x18]! (the data, freed)', 'f8418e80'],
  ]},
  decode: {sure: 'disassembly', at: [
    ['__ZN16MsgPackL6Variant11DeserializeEPKvmR9L6Variantb+0xf4', 'bl msgpack_unpack', '97f5c803'],
    ['__ZN16MsgPackL6Variant11DeserializeEPKvmR9L6Variantb+0xf8', 'cmp w0, #0x1', '7100041f'],
    ['__ZN16MsgPackL6Variant11DeserializeEPKvmR9L6Variantb+0x118', 'ldr x0, [sp, #0x8] (the bytes used)', 'f94007e0'],
  ]},
});

// The send itself, shared by the two senders: one request of `kind`'s service at a time, through HX Edit's own path.
// options.editors(): HX Edit's editor-librarian objects as nam_view.js knows them (checked here by their vtable).
// options.backup(service, command): told of each of HX Edit's own requests (the counting hook), when given.
function createFloorLinkMac(options = {}, symbols = macSymbols, attach = macAttach) {
  const {at} = symbols, S = MAC_FLOOR_LINK_SYMBOLS, L = MAC_FLOOR_LINK_LAYOUT;
  const editors = typeof options.editors === 'function' ? options.editors : () => [];
  const request = new NativeFunction(at(S.request), 'int', ['pointer', 'uint16', 'uint8', 'pointer', 'pointer']);
  const decode = new NativeFunction(at(S.decode), 'uint64', ['pointer', 'uint64', 'pointer', 'uint8']);
  const encode = new NativeFunction(at(S.encode), 'uint8', ['pointer', 'pointer', 'uint8']);
  const variantGone = new NativeFunction(at(S.variantGone), 'void', ['pointer']);
  const bufferGone = new NativeFunction(at(S.bufferGone), 'void', ['pointer']);
  const online = new NativeFunction(at(S.online), 'uint8', ['pointer', 'uint8']);
  const isNative = new NativeFunction(at(S.native), 'uint8', ['pointer']);
  const unlock = new NativeFunction(at(S.unlock), 'void', ['pointer']);
  const editorTable = at(S.editorTable), bufferTable = at(S.bufferTable);
  const tables = Object.fromEntries(Object.entries(MAC_FLOOR_LINK_SERVICES).map(([kind, s]) => [kind, at(S[s.table])]));
  const own = new Set();          // the threads sending now (the counting hook leaves their requests out)
  const counts = {hx2: 0, hx6: 0};
  const watchers = [];
  attach(at(S.request), {
    onEnter(args) {
      if (own.has(this.threadId)) return;
      const service = args[1].toUInt32() & 0xffff, command = args[2].toUInt32() & 0xff;
      if (service === 2) counts.hx2++;
      if (service === 6) counts.hx6++;
      this.told = watchers.filter(watch => watch.enter(service, command));
    },
    onLeave() {
      for (const watch of this.told || []) watch.leave();
    },
  });

  const bool = value => (Number(value) & 0xff) !== 0;   // (a C++ bool comes back in w0's low byte)

  function nilVariant() {
    const variant = Memory.alloc(L.variant.size);
    variant.writeByteArray(new Uint8Array(L.variant.size));
    variant.writeU32(L.variant.nil);
    return variant;
  }

  // kind's service, walked to now: {service} or {why}. Nothing is taken or kept.
  function find(kind) {
    const svc = MAC_FLOOR_LINK_SERVICES[kind];
    let list = [];
    try { list = editors() || []; } catch (_) { list = []; }
    for (const editor of list) {
      if (!editor || editor.isNull() || !editor.readPointer().equals(editorTable)) continue;
      const service = editor.add(L.editor[svc.slot]).readPointer();
      if (service.isNull() || !service.readPointer().equals(tables[kind])) return {why: svc.missing};
      if (bool(isNative(service))) return {why: 'not-connected'};
      if (!bool(online(service, 0))) return {why: 'not-connected'};
      const dispatcher = service.add(L.service.dispatcher).readPointer();
      if (dispatcher.isNull()) return {why: 'not-connected'};
      return {service, dispatcher};
    }
    return {why: 'no-editor'};
  }

  function encodeResult(variant, max) {
    const buffer = Memory.alloc(L.buffer.size);
    buffer.writeByteArray(new Uint8Array(L.buffer.size));
    buffer.writePointer(bufferTable);
    buffer.add(L.buffer.step).writeU64(L.buffer.stepSize);
    try {
      if (!bool(encode(variant, buffer, 0))) return null;
      const data = buffer.add(L.buffer.data).readPointer(), length = Number(buffer.add(L.buffer.length).readU64());
      if (data.isNull() || length === 0 || length > max) return null;
      return new Uint8Array(data.readByteArray(length));
    } finally {
      bufferGone(buffer);
    }
  }

  // One request on kind's service: params = msgpack bytes (a Uint8Array) of a command that service may be asked here.
  // Answers {rc: 0, result: bytes} / {rc: 0, nil: true(, why: 'encode')} / {rc: N(, local)} once sent, {refused, why}
  // when nothing was, or, after a native fault, fault(gone)'s answer (gone: the request had been handed to HX Edit).
  function send(kind, command, params, max, fault) {
    const svc = MAC_FLOOR_LINK_SERVICES[kind];
    if (!svc || !svc.commands.includes(command)) return {refused: 'bad', why: 'params'};
    if (!params || !params.length || params.length > MAC_FLOOR_LINK_MAX_PARAMS) return {refused: 'bad', why: 'params'};
    let found;
    try { found = find(kind); } catch (_) { return {refused: 'not-ready', why: 'fault'}; }
    if (!found.service) return {refused: 'not-ready', why: found.why};
    const thread = Process.getCurrentThreadId();
    const input = nilVariant(), output = nilVariant();
    let locked = null, gone = false;
    own.add(thread);
    try {
      const buffer = Memory.alloc(params.length);
      buffer.writeByteArray(params);
      if (Number(decode(buffer, params.length, input, 0)) <= 0) return {refused: 'bad', why: 'decode'};
      // HX Edit's own order: the service's mutex (waited for while one of HX Edit's requests is out), the dispatcher
      // read again under it (a disconnect frees it), the request, the mutex let go
      if (!bool(online(found.service, 1))) return {refused: 'not-ready', why: 'not-connected'};
      locked = found.service;
      const dispatcher = found.service.add(L.service.dispatcher).readPointer();
      if (dispatcher.isNull()) return {refused: 'not-ready', why: 'not-connected'};
      if (!dispatcher.equals(found.dispatcher)) return {refused: 'not-ready', why: 'transport-changed'};
      gone = true;
      const rc = request(dispatcher, svc.number, command, input, output);
      if (rc !== 0) return Object.prototype.hasOwnProperty.call(MAC_FLOOR_LINK_LOCAL, String(rc)) ? {rc, local: MAC_FLOOR_LINK_LOCAL[String(rc)]} : {rc};
      if (output.readU32() === L.variant.nil) return {rc: 0, nil: true};
      const bytes = encodeResult(output, max);
      if (!bytes) return {rc: 0, nil: true, why: 'encode'};
      return {rc: 0, result: bytes};
    } catch (error) {
      return fault(gone);
    } finally {
      try {
        if (locked) unlock(locked.add(L.service.mutex));
      } catch (_) { fault(gone); }
      try { variantGone(input); variantGone(output); } catch (_) { fault(gone); }
      own.delete(thread);
    }
  }

  return {
    find,
    send,
    counts: () => ({...counts}),
    // watch.enter(service, command) -> true to be told its leave too (watch.leave())
    watch(watch) { watchers.push(watch); },
  };
}

function macFloorLinkHex(bytes) {
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

function macFloorLinkFromHex(text) {
  if (typeof text !== 'string' || text.length % 2 || !/^[0-9a-f]*$/i.test(text)) return null;
  const bytes = new Uint8Array(text.length / 2);
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(text.substr(2 * i, 2), 16);
  return bytes;
}

// installFloorStoreLive's twin: {status, request(hex), pause, counts} with its answers. options: link (createFloorLinkMac),
// busy(), pause(on, seconds) and gate {owner}, as floor_store_live.js reads them.
function installFloorStoreLiveMac(options = {}) {
  const link = options.link;
  if (!link) throw new Error('Floor store live: no link');
  const unboundBusy = typeof options.busy === 'function' ? options.busy : () => false;
  const pauseUnbound = typeof options.pause === 'function' ? options.pause : null;
  const gate = options.gate && typeof options.gate === 'object' ? options.gate : null;
  let sending = false, broken = '', sent = 0;

  function status() {
    const said = {sending, sent, ...link.counts()};
    if (broken) return {ready: false, why: broken, ...said};
    if (sending) return {ready: false, why: 'sending', ...said};
    if (gate && gate.owner) return {ready: false, why: 'link', ...said};
    try {
      if (unboundBusy()) return {ready: false, why: 'busy', ...said};
      const found = link.find('librarian');
      return found.service ? {ready: true, ...said} : {ready: false, why: found.why, ...said};
    } catch (_) {
      return {ready: false, why: 'fault', ...said};
    }
  }

  function pause(on, seconds) {
    if (!pauseUnbound) return false;
    try { pauseUnbound(on === true, seconds); return true; } catch (_) { return false; }
  }

  function request(hex) {
    if (broken) return {refused: 'unavailable', why: broken};
    if (sending) return {refused: 'in-flight'};
    const params = macFloorLinkFromHex(hex);
    if (!params || !params.length || params.length > MAC_FLOOR_LINK_MAX_PARAMS) return {refused: 'bad', why: 'params'};
    if (gate && gate.owner) return {refused: 'busy', why: 'link'};
    try {
      if (unboundBusy()) return {refused: 'busy', why: 'unbound'};
    } catch (_) {
      return {refused: 'not-ready', why: 'fault'};
    }
    sending = true;
    if (gate) gate.owner = 'store';
    try {
      const answer = link.send('librarian', 0x13, params, 65536, () => {
        broken = 'fault';                     // a native fault: nothing more is sent through HX Edit this launch
        return {refused: 'unavailable', why: 'fault'};
      });
      if (answer.rc !== undefined) sent++;
      return answer.result ? {rc: 0, result: macFloorLinkHex(answer.result)} : answer;
    } finally {
      sending = false;
      if (gate && gate.owner === 'store') gate.owner = '';
    }
  }

  return {status, request, pause, inFlight: () => 0, counts: () => link.counts()};
}

// installFloorSettingsLive's twin: {status, request(command, id, value), counts} with its answers. options: link, gate,
// now (ms). Its params are made by floor_settings_live.js's floorSettingsLiveParams, never taken as bytes.
function installFloorSettingsLiveMac(options = {}) {
  const link = options.link;
  if (!link) throw new Error('Floor settings live: no link');
  const gate = options.gate && typeof options.gate === 'object' ? options.gate : {owner: ''};
  const now = typeof options.now === 'function' ? options.now : () => Date.now();
  const params = typeof options.params === 'function' ? options.params : floorSettingsLiveParams;
  let sending = false, broken = '', sent = 0, backupAt = null, backups = 0;
  link.watch({
    enter(service, command) {
      if (service !== 6 || !MAC_FLOOR_SETTINGS_BACKUP.includes(command)) return false;
      backupAt = now();
      backups++;
      return true;
    },
    leave() { backupAt = now(); },            // (the 60 s count from its end too)
  });

  function backupLeft() {
    if (backupAt === null) return 0;
    const left = MAC_FLOOR_SETTINGS_BACKUP_HOLD - (now() - backupAt) / 1000;
    return left > 0 ? left : 0;
  }

  function status() {
    const said = {sending, sent, backup: Math.ceil(backupLeft()), backups, ...link.counts()};
    if (broken) return {ready: false, why: broken, ...said};
    if (sending) return {ready: false, why: 'sending', ...said};
    if (gate.owner) return {ready: false, why: 'link', ...said};
    if (backupLeft() > 0) return {ready: false, why: 'backup', ...said};
    try {
      const found = link.find('editor');
      return found.service ? {ready: true, ...said} : {ready: false, why: found.why, ...said};
    } catch (_) {
      return {ready: false, why: 'fault', ...said};
    }
  }

  function request(command, id, value) {
    if (broken) return {refused: 'unavailable', why: broken};
    if (sending) return {refused: 'in-flight'};
    const bytes = params(command, id, value);
    if (!bytes) return {refused: 'bad', why: 'params'};
    if (gate.owner) return {refused: 'busy', why: 'link'};
    if (backupLeft() > 0) return {refused: 'busy', why: 'backup'};
    sending = true;
    gate.owner = 'settings';
    try {
      const answer = link.send('editor', command, bytes, 4096, gone => {
        broken = 'fault';
        return gone ? {lost: true, why: 'fault'} : {refused: 'unavailable', why: 'fault'};
      });
      if (answer.rc !== undefined || answer.lost) sent++;
      return answer.result ? {rc: 0, result: macFloorLinkHex(answer.result)} : answer;
    } finally {
      sending = false;
      if (gate.owner === 'settings') gate.owner = '';
    }
  }

  return {status, request, inFlight: () => 0, counts: () => ({...link.counts(), backups})};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {MAC_FLOOR_LINK_SYMBOLS, MAC_FLOOR_LINK_LAYOUT, MAC_FLOOR_LINK_EVIDENCE, MAC_FLOOR_LINK_LOCAL,
    createFloorLinkMac, installFloorStoreLiveMac, installFloorSettingsLiveMac, macFloorLinkHex, macFloorLinkFromHex};
}
