'use strict';

// HX Edit 3.82 x86 typed EditBuffer API. It addresses a DSP/block/parameter,
// independently of the currently selected parameter widget. See BOUND-TARGET.md.
const targetBindingGuards = Object.freeze({
  '504f50': '558bec6aff',
  '504f78': '8bf9897df08b751483cbffc745a40900',
  '5178c0': '558bec6aff',
  '5178e8': '8bf9897de88b4d188bc12500000040c7',
  '1a6ac0': '558bec6aff',
  '1a1b30': '568bf18b0683c0f683f8047714ff2485',
  '23cb50': '558bec6aff',
});

function targetBindingRestoreAllowed(binding, observed, options) {
  return !!binding && binding.valid === true && !!observed && !!options
    && options.context === binding.context && options.originalSlot === binding.originalSlot
    && Number.isInteger(binding.originalSlot) && binding.originalSlot >= 1 && binding.originalSlot <= 127
    && options.expectedSlot === 128 && observed.slot === 128
    && observed.engine === binding.engine && observed.valueType === binding.valueType;
}

function installTargetBinding(options = {}) {
  if (Process.arch !== 'ia32' || Process.pointerSize !== 4) throw new Error('Target binding requires HX Edit x86');
  const base = Process.mainModule.base;
  for (const [rva, expected] of Object.entries(targetBindingGuards)) {
    const actual = Array.from(new Uint8Array(base.add(parseInt(rva, 16)).readByteArray(expected.length / 2)),
      b => b.toString(16).padStart(2, '0')).join('');
    if (actual !== expected) throw new Error(`Target binding native byte guard failed at ${rva}`);
  }
  const method = (rva, type, args) => new NativeFunction(base.add(rva), type, ['pointer', ...args], 'thiscall');
  const constructString = method(0x1a6ac0, 'pointer', ['pointer']);
  const destroyVariant = method(0x1a1b30, 'void', []);
  const readValue = method(0x504f50, 'int', ['int', 'pointer', 'pointer', 'pointer']);
  const writeValue = method(0x5178c0, 'int', ['int', 'pointer', 'pointer', 'pointer', 'uint']);
  const sliderValue = method(0x23cb50, 'pointer', ['pointer']);
  const engines = new Set(options.supportedEngines || ['HD2_AmpNAMLite']);
  // A Floor whose capture store holds its NAM Lite captures (options.liteStore, the Floor's own 0x4f answer): a NAM
  // block's Model is then a store number, 1 to 128 (128 is a store number like any other there). A store that takes
  // Pedal captures without the Lite kind (options.pedalStore): the NAM Pedal block's only; its Lite blocks keep User IR
  // slots. An IR block's slot, and every other NAM block, stays 1 to 127 (128: the preview slot).
  const liteStore = options.liteStore === true, pedalStore = options.pedalStore === true;
  // The NAM A2 Full (a store build with the Full): its Model knob is the capture store's number, 1 to 128 (the Workbench's
  // Captures drawer adds it with its Model as one undo step, addCapture)
  const FULL_MODEL = 'HD2_AmpNAMA2Full';
  const storeModel = symbol => symbol === FULL_MODEL || (liteStore ? engines.has(symbol) : pedalStore && symbol === 'HD2_AmpNAMPedal');
  const lastSlot = symbol => (storeModel(symbol) ? 128 : 127);
  const anyLast = liteStore || pedalStore ? 128 : 127;    // (before the block's model is read)
  const bindings = new WeakMap();
  function fail(reason) { throw new Error(`NAM target binding: ${reason}`); }
  function emptyVariant() {
    const result = Memory.alloc(16);
    result.writeByteArray(new Uint8Array(16));
    result.writeU32(9); // native null/opaque pointer value
    return result;
  }
  function string(text) {
    const result = emptyVariant();
    constructString(result, Memory.allocUtf8String(text));
    return result;
  }
  function nativeString(object) {
    if (object.isNull()) fail('missing native string');
    const representation = object.add(4).readPointer();
    if (representation.isNull()) return '';
    const length = representation.add(4).readU32();
    if (length > 256) fail('native string exceeds identity bound');
    const data = representation.add(16).readPointer();
    if (length && data.isNull()) fail('invalid native string');
    return length ? data.readUtf8String(length) : '';
  }
  function decode(value) {
    const type = value.readU32();
    if (type === 4) return { type, value: value.add(8).readS32() };
    // (1: a small whole number, as HX Edit writes @controller and @cc; only its low byte is the value, the rest is
    // whatever was there before: seen 2026-11-23, 0x0B6E0012 for MIDI CC (18), 0x0A760005 for CC5)
    if (type === 1) return { type, value: value.add(8).readU8() };
    if (type === 5) return { type, value: value.add(8).readU32() };
    if (type === 8) return { type, value: value.add(8).readFloat() };
    // (6 / 7: a 64-bit number, as a snapshot keeps a list setting's choice, a wave shape say: seen 2026-11-22 as
    // "kind 7". A small whole number is that; anything else is read as a double.)
    if (type === 6 || type === 7) {
      const whole = (type === 6 ? value.add(8).readS64() : value.add(8).readU64()).toNumber();
      return { type, value: Number.isSafeInteger(whole) && Math.abs(whole) < 1e9 ? whole : value.add(8).readDouble() };
    }
    if (type === 10) return { type, value: nativeString(value.add(8).readPointer()) };
    if (type === 11) return { type, value: value.add(8).readU8() !== 0 };   // a switch (@enabled, Polarity, …)
    fail(`unsupported native parameter type ${type}`);
  }
  // A step of ours (+0xd4 .. +0xd8) stays the one record of its change. The Floor answers a new block type with "its
  // number is now N"; HX Edit's thread for the Floor's messages takes that as a change made on the Floor and files a
  // whole-preset record of its own (0x514aa0: kind 11), which replaces the open one. When that came between our type
  // write and our number write (a race of about a millisecond, seen on a Floor 2026-12-24), Undo sent back the preset
  // with the type already changed: A2 Lite to Lite 14 stayed Lite 14, A2 Lite to Lite 16 came back as Lite 16 on the
  // type's first number. So HX Edit files no such record while a step of ours is open; the change itself is taken in
  // as ever, and a change made on the Floor at any other time is recorded as before. Without the hook (other bytes, or
  // refused) the steps work as they did.
  let stepsOpen = 0, recordsHeld = 0, recordHook = null;
  function holdFloorRecords() {
    const place = base.add(0x514aa0), bytes = Array.from(new Uint8Array(place.readByteArray(8)), b => b.toString(16).padStart(2, '0')).join('');
    if (bytes !== '558bec6aff68e52a') fail('unexpected floor-change record entry');
    const record = new NativeFunction(place, 'void', ['pointer'], 'thiscall');
    recordHook = new NativeCallback(editor => {
      if (stepsOpen > 0) { recordsHeld++; return; }
      record(editor);
    }, 'void', ['pointer'], 'thiscall');
    Interceptor.replace(place, recordHook);
  }
  try { holdFloorRecords(); } catch (error) {
    recordHook = null;
    if (typeof send === 'function') send({type: 'toneTrace', reason: 'target-binding', stage: 'floor-records-not-held', error: String(error.message)});
  }
  const floorRecordsHeld = () => recordsHeld;      // (how many were held back so far: the swap's trace line)
  const stepOpens = open => (...args) => {
    stepsOpen++;
    try { return open(...args); } catch (error) { stepsOpen--; throw error; }
  };
  const stepCloses = close => (...args) => {
    try { return close(...args); } finally { stepsOpen--; }
  };
  // A whole number as HX Edit keeps one in a block: 4 or 5, a float (8), and 6 or 7 (64 bits) once a snapshot change
  // brought it (a NAM block's Index: seen on a Floor 2026-12-23, "unexpected slot value (type 7)" in the middle of a
  // version switch, which left the new type without its amps). The kind to write one back with: the stored one, for a
  // 64-bit one the plain whole number HX Edit's own slider writes (4).
  const slotKind = read => [4, 5, 8].includes(read.type) || ([6, 7].includes(read.type) && Number.isInteger(read.value));
  const writeKind = type => type === 6 || type === 7 ? 4 : type;
  function editorReady(editor) {
    if (editor.isNull() || !editor.readPointer().equals(base.add(0x963dfc))) return false;
    const table = editor.readPointer();
    return table.add(0x7c).readPointer().equals(base.add(0x5178c0))
      && table.add(0x88).readPointer().equals(base.add(0x504f50))
      && table.add(0xdc).readPointer().equals(base.add(0x51aaf0));
  }
  function internal(binding, context) {
    const state = bindings.get(binding);
    if (!state || binding.valid !== true || context !== state.context) fail('expired context');
    if (Process.getCurrentThreadId() !== state.thread) fail('not on the captured UI thread');
    if (!editorReady(state.editor)) fail('editor instance changed');
    return state;
  }
  function parameter(state, name) {
    let block = null, key = null;
    const value = emptyVariant();
    try {
      block = string(state.blockName); key = string(name);
      const result = readValue(state.editor, state.dsp, block, key, value);
      if (result < 0) fail(`read was rejected (${result})`);
      return decode(value);
    } finally {
      destroyVariant(value);
      if (key) destroyVariant(key);
      if (block) destroyVariant(block);
    }
  }
  function observed(state) {
    const model = parameter(state, '@model');
    const value = parameter(state, state.parameter);
    if (model.type !== 10 || !engines.has(model.value)) fail('block is no longer a supported NAM engine');
    if (![4, 5, 8].includes(value.type) || !Number.isInteger(value.value) || value.value < 1 || value.value > 128) {
      fail('native slot value is not an integer in 1–128');
    }
    return { slot: value.value, valueType: value.type, engine: model.value };
  }
  function capture(controller, model, config) {
    if (!config || config.context === undefined || !Number.isInteger(config.slot) || config.slot < 1 || config.slot > 127) {
      fail('capture requires a permanent original slot and context');
    }
    if (controller.isNull() || !controller.readPointer().equals(base.add(0x8d948c))) fail('unknown model selector');
    if (model.isNull() || !model.readPointer().equals(base.add(0x8e942c))) fail('unknown Model slider');
    if (model.add(0x104).readU8() !== 0) fail('global parameter cannot be bound as a block');
    const editor = controller.add(0x34).readPointer();
    if (!editorReady(editor)) fail('unsupported edit buffer');
    const dsp = controller.add(0x80).readS32(), blockName = nativeString(controller.add(0x84));
    const name = nativeString(model.add(0xf8));
    // The patched NAM engine inherits the stock IR model's Index parameter.
    // Never bind a different numeric slider merely because its value matches.
    if (![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || name !== 'Index') {
      fail('unsupported block or parameter identity');
    }
    const state = { editor, dsp, blockName, parameter: name, context: config.context,
      thread: Process.getCurrentThreadId(), originalSlot: config.slot };
    const current = observed(state);
    const value = emptyVariant();
    let slider;
    try { sliderValue(model, value); slider = decode(value); }
    finally { destroyVariant(value); }
    // The slider's valueType=0 emits signed integers, while the stored variant
    // may retain an unsigned numeric tag. Identity is the same integral slot;
    // preserve the edit buffer's own tag when restoring it later.
    if (current.slot !== config.slot || ![4, 5, 8].includes(slider.type) || slider.value !== config.slot) {
      fail('selected slider and addressed block disagree');
    }
    state.engine = current.engine; state.valueType = current.valueType;
    const binding = { valid: true, dsp, blockName, parameter: name, engine: current.engine,
      originalSlot: config.slot, context: config.context };
    bindings.set(binding, state);
    return binding;
  }
  function read(binding, config) {
    const state = internal(binding, config?.context);
    const current = observed(state);
    if (current.engine !== state.engine || current.valueType !== state.valueType) fail('bound block changed');
    return current;
  }
  function restore(binding, originalSlot, config) {
    const state = internal(binding, config?.context);
    const current = observed(state);
    if (!targetBindingRestoreAllowed({ ...state, valid: binding.valid }, current,
      { ...config, originalSlot })) fail('preview ownership or original value changed');
    let block = null, key = null;
    const value = emptyVariant();
    try {
      block = string(state.blockName); key = string(state.parameter);
      value.writeU32(state.valueType);
      if (state.valueType === 8) value.add(8).writeFloat(state.originalSlot);
      else value.add(8).writeU32(state.originalSlot);
      // Same typed call/flag used by HXParameterViewController for a single cva!
      // edit outside a slider gesture. No cursor or parameter-widget mutation.
      const result = writeValue(state.editor, state.dsp, block, key, value, 0x80000000);
      if (result < 0) fail(`restore was rejected (${result})`);
    } finally {
      destroyVariant(value);
      if (key) destroyVariant(key);
      if (block) destroyVariant(block);
    }
    // This acknowledges acceptance of the native edit, not completion. HX Edit
    // can dispatch its parameter notification after this call unwinds. The
    // preview lifecycle must poll read() (and the visible Model when selected)
    // before releasing128. Never make a successful API return stand in for it.
    return true;
  }
  function release(binding) {
    if (binding) { binding.valid = false; bindings.delete(binding); }
    // No native pointers to temporary strings are retained between calls.
  }
  function peekSlot(editor, dsp, blockName) {
    // The capture slot of any NAM block, read from the edit buffer. Read-only and unbound: for
    // presentation (which icon a block shows), never for an edit. null when it is not a NAM block
    // or cannot be read on this thread.
    try {
      if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName)) return null;
      const state = {editor, dsp, blockName, parameter: 'Index'};
      const model = parameter(state, '@model');
      if (model.type !== 10 || !engines.has(model.value)) return null;
      const value = parameter(state, 'Index');
      return slotKind(value) && Number.isInteger(value.value) && value.value >= 1 && value.value <= 128 ?
        value.value : null;
    } catch (_) { return null; }
  }
  function peekModel(editor, dsp, blockName) {
    // Any block's model symbol and Index (an IR block's slot), read from the edit buffer.
    // Read-only, for noticing an IR block that plays a NAM capture's slot. null when unreadable.
    try {
      if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName)) return null;
      const state = {editor, dsp, blockName, parameter: 'Index'};
      const model = parameter(state, '@model');
      if (model.type !== 10 || typeof model.value !== 'string') return null;
      let index = null;
      try {                                    // a block with no Index (most models) still has a model
        const value = parameter(state, 'Index');
        if (slotKind(value) && Number.isInteger(value.value)) index = value.value;
      } catch (_) { index = null; }
      return {model: model.value, index};
    } catch (_) { return null; }
  }
  // The NAM A2 Full's rules for the routes that change HX Edit's selected block here, not through the pages' driver
  // (the NAM sidebar and library window's Use, Load and drops, TONE3000's Put on block, the capture drags onto the
  // chain): focus_view.FocusView._full_refused, the same rules and the same words. Read-only: the chain as the edit
  // buffer has it now (peekModel). Only on a build with the NAM Full (options.fullBlock); null on every other build.
  // at: {dsp: the path the block is on (or a new one goes on), block: its name (null: a new block), to: the path it
  // goes to (default dsp), becomes: the model it is changed to (null: it keeps its own), remove}. The words, or null.
  // (targetBinding.dropEngine, the Floor's own engine leaving HX Edit's buffer, is not a request and is not checked.)
  const fullBlock = options.fullBlock === true, FULL_ENGINE = 'HD2_AmpNAMEngine';
  const FULL_WORDS = {
    lock: 'Used by the NAM Full’s engine: nothing else goes on path 2 while the NAM A2 Full is on path 1.',
    engine: 'The NAM Full’s engine comes and goes with the NAM A2 Full on path 1: it cannot be changed, moved or removed on its own.',
    left: 'This is the NAM Full engine. Use “Remove the unused engine” to remove it.',
    place: 'A NAM A2 Full goes only on path 1, with path 2 empty and no other NAM A2 Full in the preset.',
  };
  function fullRefusal(editor, at) {
    if (!fullBlock || !at || ![0, 1].includes(at.dsp)) return null;
    const chain = [];
    for (const dsp of [0, 1]) {
      for (let k = 0; k < 32; k++) {
        const seen = peekModel(editor, dsp, 'block' + k);
        if (seen && typeof seen.model === 'string') chain.push({dsp, name: 'block' + k, model: seen.model});
      }
    }
    const own = at.block ? chain.find(b => b.dsp === at.dsp && b.name === at.block) || null : null;
    const to = [0, 1].includes(at.to) ? at.to : at.dsp, locked = chain.some(b => b.dsp === 0 && b.model === FULL_MODEL);
    if (own && own.model === FULL_ENGINE && (!at.remove || locked)) return locked ? FULL_WORDS.engine : FULL_WORDS.left;
    if (to === 1 && !at.remove && locked) return FULL_WORDS.lock;
    const others = chain.filter(b => b !== own);
    if (at.becomes === FULL_MODEL && !(own && own.model === FULL_MODEL) && (to !== 0 || others.some(b => b.model === FULL_MODEL)
        || others.some(b => b.dsp === 1 && b.model !== FULL_ENGINE))) return FULL_WORDS.place;
    return null;
  }
  // Focus Mode: any value of a block, an input, an output, the split or the join, read from the edit
  // buffer by its name in HX Edit's model definitions ("Drive", "@enabled", "@model", …). Read-only.
  // A number, a string or a boolean; undefined when the block or the value is not there.
  const placePattern = /^(?:block\d{1,2}|input[AB]|output[AB]|split|join)$/, keyPattern = /^@?[A-Za-z0-9_ ]{1,48}$/;
  function peekValue(editor, dsp, blockName, key) {
    try {
      if (!editorReady(editor) || ![0, 1].includes(dsp) || !placePattern.test(blockName) || !keyPattern.test(key)) return undefined;
      return parameter({editor, dsp, blockName}, key).value;
    } catch (_) { return undefined; }
  }
  // Focus Mode's top bar: a value of the preset itself, read as Level presets reads it (dsp -1): the group
  // "global" ("@current_snapshot") or "snapshot0".."snapshot7" ("@name"). Read-only; undefined when it is not there.
  const groupPattern = /^(?:global|snapshot[0-7])$/;
  function peekGlobal(editor, group, key) {
    try {
      if (!editorReady(editor) || !groupPattern.test(group) || !keyPattern.test(key)) return undefined;
      return parameter({editor, dsp: -1, blockName: group}, key).value;
    } catch (_) { return undefined; }
  }
  // The Workbench's Bypass and controllers / Snapshot values tabs: the preset's own tree, as HX Edit's controller
  // view reads it (0x1b72cd: dsp -1, the group "controller", the key "dsp0.block1.Gain.@controller"), and the same
  // for "footswitch" and "snapshot0".."snapshot7" (the sections of a preset file). Read-only; undefined when not there.
  const treePattern = /^(?:controller|footswitch|snapshot[0-7])$/, pathPattern = /^[A-Za-z0-9_ .@+-]{1,120}$/;
  function peekTree(editor, group, key) {
    try {
      if (!editorReady(editor) || !treePattern.test(group) || !pathPattern.test(key)) return undefined;
      return parameter({editor, dsp: -1, blockName: group}, key).value;
    } catch (error) {
      // (there, but of a kind decode does not read yet: said so, for the trace)
      const kind = /unsupported native parameter type (\d+)/.exec(String(error.message));
      return kind ? {unsupportedType: Number(kind[1])} : undefined;
    }
  }
  // Recalls a snapshot (0..7) as HX Edit's own snapshot control and Level presets do: "@current_snapshot" of
  // "global", one write with the single-change flag. Nothing is saved.
  function recallSnapshot(editor, index) {
    if (!editorReady(editor) || !Number.isInteger(index) || index < 0 || index > 7) fail('unsupported snapshot');
    const current = parameter({editor, dsp: -1, blockName: 'global'}, '@current_snapshot');
    // (HX Edit keeps it as 4 or 5, and as 1 or a 64-bit 6/7 after its own snapshot changes: seen 2026-11-22, a recall
    // refused as "unexpected snapshot value". Written back with the kind it has; the upper half stays zero.)
    if (![1, 4, 5, 6, 7].includes(current.type)) fail('unexpected snapshot value');
    let group = null, name = null;
    const variant = emptyVariant();
    try {
      group = string('global'); name = string('@current_snapshot');
      variant.writeU32(current.type); variant.add(8).writeU32(index);
      const result = writeValue(editor, -1, group, name, variant, WRITE_FLAGS.single);
      if (result < 0) fail(`snapshot recall was rejected (${result})`);
    } finally {
      destroyVariant(variant);
      if (name) destroyVariant(name);
      if (group) destroyVariant(group);
    }
    return true;
  }
  // The Workbench's Bypass and controllers tab: a value of the preset's "controller" or "footswitch" section written
  // as HX Edit's own Bypass/Controller Assign tab writes it (seen with the chain probe 2026-11-22): +0x7c, dsp -1,
  // flags 0, e.g. ("controller", "dsp0.block1.Drive.@controller", Variant{1, 1}) for EXP Pedal 1, a float 0..1 for
  // "@min" / "@max", ("footswitch", "dsp0.block0.@fs_index", Variant{1, N}), "@fs_customcolor", "@fs_customlabel".
  // The value keeps the kind HX Edit already has there; where nothing is there yet, kind says: 'enum' (Variant type 1,
  // as HX Edit writes @controller and @fs_index), 'float', 'bool' or 'text'.
  const writePattern = /^(?:controller|footswitch)$/;
  function writeTree(editor, group, key, value, kind) {
    if (!editorReady(editor) || !writePattern.test(group) || !pathPattern.test(key) || !['enum', 'float', 'bool', 'text'].includes(kind)) fail('unsupported tree value');
    let type = {enum: 1, float: 8, bool: 11, text: 10}[kind];
    // (an 'enum' is always written as HX Edit writes it, type 1, whatever a reading of it says)
    if (kind !== 'enum') {
      try { const now = parameter({editor, dsp: -1, blockName: group}, key); if ([4, 5, 8, 10, 11].includes(now.type)) type = now.type; } catch (_) { /* not there yet */ }
    }
    let groupName = null, keyName = null, variant = null;
    try {
      groupName = string(group); keyName = string(key);
      if (type === 10) {
        if (typeof value !== 'string' || value.length > 32) fail('unsupported text');
        variant = string(value);
      } else {
        variant = emptyVariant(); variant.writeU32(type);
        if (type === 8) { if (!Number.isFinite(value)) fail('unsupported number'); variant.add(8).writeFloat(value); }
        else if (type === 11) variant.add(8).writeU8(value ? 1 : 0);
        else { if (!Number.isInteger(value)) fail('unsupported whole number'); variant.add(8).writeS32(value); }
      }
      const result = writeValue(editor, -1, groupName, keyName, variant, 0);
      if (result < 0) fail(`HX Edit refused to change ${key} (${result})`);
    } finally {
      if (variant) destroyVariant(variant);
      if (keyName) destroyVariant(keyName);
      if (groupName) destroyVariant(groupName);
    }
    return true;
  }
  // Focus Mode: a value of a block written as HX Edit's own parameter view writes it (0x229c47 -> the setter
  // 0x5178c0). The flags are the ones seen on a stock slider (listened to on the Floor editor, 2026-11-20):
  // a single change 0x80000000; a drag = begin 0x80000001 (the value as it is), each change 0x80000003,
  // end 0x80000002 (the last value): HX Edit keeps a whole drag as one step of its undo.
  // A slider's own write leaves HX Edit's parameter views as they are (the slider already shows the value), so
  // after a write from elsewhere they showed the old value. HX Edit's undo writes with 0x40000000: the views
  // follow such a write, and it is not kept for undo (both seen on the Floor editor, 2026-11-20; with both bits
  // set nothing was kept for undo either). So "refresh" is a second write of the value just set, with that flag
  // alone: HX Edit's own sliders show it, and the step kept for undo is the slider-style write before it.
  // The stored value's own type is kept (a float, a whole number or a switch). Never a model, a place or a name.
  const WRITE_FLAGS = Object.freeze({single: 0x80000000, begin: 0x80000001, move: 0x80000003, end: 0x80000002,
                                     refresh: 0x40000000});
  const fixedKeys = new Set(['@model', '@position', '@path', '@type', '@stereo']);
  function storedType(editor, dsp, blockName, key, value) {
    // The stored value's own type, when the value fits it (a switch for a switch, a number for a number).
    const current = parameter({editor, dsp, blockName}, key);
    if (current.type === 11 ? typeof value !== 'boolean' : !(slotKind(current) && Number.isFinite(value) && (writeKind(current.type) === current.type || Number.isInteger(value)))) {
      fail('value does not fit the stored type');
    }
    return writeKind(current.type);
  }
  function writeTyped(editor, dsp, blockName, key, type, value, flags) {
    let block = null, name = null;
    const variant = emptyVariant();
    try {
      block = string(blockName); name = string(key);
      variant.writeU32(type);
      if (type === 8) variant.add(8).writeFloat(value);
      else if (type === 11) variant.add(8).writeU8(value ? 1 : 0);
      else if (type === 4) variant.add(8).writeS32(Math.round(value));
      else variant.add(8).writeU32(Math.max(0, Math.round(value)));
      return writeValue(editor, dsp, block, name, variant, flags);
    } finally {
      destroyVariant(variant);
      if (name) destroyVariant(name);
      if (block) destroyVariant(block);
    }
  }
  function setValue(editor, dsp, blockName, key, value, phase) {
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !placePattern.test(blockName) || !keyPattern.test(key) ||
        fixedKeys.has(key) || !Object.hasOwn(WRITE_FLAGS, phase)) fail('unsupported value write');
    const type = storedType(editor, dsp, blockName, key, value);
    const result = writeTyped(editor, dsp, blockName, key, type, value, WRITE_FLAGS[phase]);
    if (result < 0) fail(`write was rejected (${result})`);
    return true;
  }
  // A version put on a block that plays in another NAM block (tone_view switchModel): HX Edit gives the new model its
  // defaults, so the knobs both models have are written back as the player had them. All of them as ONE undo step
  // (+0xd4 opens it, +0xd8 closes it with the outcome, the writes inside with flags 0: as addCapture and moveAcross),
  // then each once more with the refresh flag alone for HX Edit's own views (not kept for undo: setValue's 'refresh').
  // values: {key: number | boolean}, never a model, a place, a name or the slot (Index). Nothing is written when one
  // does not fit its stored type. Returns the keys written.
  function setValues(editor, dsp, blockName, values) {
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || !values || typeof values !== 'object') {
      fail('unsupported values write');
    }
    const keys = Object.keys(values);
    if (keys.length > 32 || keys.some(key => !keyPattern.test(key) || fixedKeys.has(key) || key === 'Index')) fail('unsupported values write');
    if (!keys.length) return [];
    const types = Object.fromEntries(keys.map(key => [key, storedType(editor, dsp, blockName, key, values[key])]));
    const open = stepOpens(new NativeFunction(editorEntry(editor, 0xd4, 0x4ffa80, 'undo-open'), 'int', ['pointer', 'uint'], 'thiscall'));
    const close = stepCloses(new NativeFunction(editorEntry(editor, 0xd8, 0x5044b0, 'undo-close'), 'int', ['pointer', 'int'], 'thiscall'));
    let result = 0;
    open(editor, 0x80000000);
    try {
      for (const key of keys) {
        result = writeTyped(editor, dsp, blockName, key, types[key], values[key], 0);
        if (result < 0) break;
      }
    } finally {
      close(editor, result);
    }
    if (result < 0) fail(`writing the knobs was rejected (${result})`);
    for (const key of keys) writeTyped(editor, dsp, blockName, key, types[key], values[key], WRITE_FLAGS.refresh);
    return keys;
  }
  // The Workbench's name box in a snapshot's button: the snapshot's name in the edit buffer. HX Edit's own snapshot
  // rename (its snapshot control's edit, 0x26f870; static study of HX Edit.exe 3.82, 2026-11-24) writes exactly this
  // value: +0x80 (= +0x7c with flags 0) with dsp -1, "snapshot<n>", "@name", Variant(String). With flags 0 the write is
  // not kept for undo (0x5178c0: only a write with the top bit set records an undo step), so here it is written as a
  // knob is, with the single-change flag (one undo step, as a model's name is written by setModel), then once more with
  // the refresh flag for HX Edit's own views (not kept for undo), and read back. The Floor's limit: 10 printable
  // characters. Nothing is saved: the preset's Save keeps it, as any other change.
  function renameSnapshot(editor, index, name) {
    if (!editorReady(editor) || !Number.isInteger(index) || index < 0 || index > 7 || typeof name !== 'string' ||
        !/^[\x20-\x7e]{1,10}$/.test(name)) fail('unsupported snapshot name');
    const group = 'snapshot' + index;
    const before = parameter({editor, dsp: -1, blockName: group}, '@name');
    if (before.type !== 10) fail('unexpected snapshot name');
    if (before.value === name) return true;
    for (const flags of [WRITE_FLAGS.single, WRITE_FLAGS.refresh]) {
      let groupName = null, keyName = null, variant = null;
      try {
        groupName = string(group); keyName = string('@name'); variant = string(name);
        const result = writeValue(editor, -1, groupName, keyName, variant, flags);
        if (result < 0) fail(`HX Edit refused the snapshot's name (${result})`);
      } finally {
        if (variant) destroyVariant(variant);
        if (keyName) destroyVariant(keyName);
        if (groupName) destroyVariant(groupName);
      }
    }
    const after = parameter({editor, dsp: -1, blockName: group}, '@name');
    if (after.type !== 10 || after.value !== name) fail('the snapshot kept its old name');
    return true;
  }
  // A short pause on this thread (Frida's Thread.sleep; none outside HX Edit)
  function settle(ms) { if (typeof Thread !== 'undefined' && Thread.sleep) Thread.sleep(ms / 1000); }
  // The last fresh block's Index that read right only the second time (setIndex), for the caller's trace (lastReread)
  let indexReread = null;
  function lastReread() { const found = indexReread; indexReread = null; return found; }
  function markChanged(editor) {
    // Look sync (docs/LIVE_LOOK.md section 11, settings.json "lookMarksPreset", on unless false): a look change alone
    // leaves the preset unchanged in HX Edit, whose Undo follows its undo history. Its Save does not: isChanged below
    // (live 2026-12-10: undo position 0 greyed, 1 after a knob nudge lit, Ctrl+Z back to 0 greyed again). One EMPTY
    // undo step: HX Edit's own undo open (+0xd4, 0x4ffa80, as setValues uses it: with the top bit it puts a group
    // record in the undo buffer, 0x291700) and close (+0xd8, 0x5044b0) with nothing written between. The close's
    // commit (0x291dc0) keeps a group even when it holds nothing (it drops only a single write that changed nothing, as
    // a same-value write was: 2026-12-10 undo [0, 0]), so HX Edit's undo position moves on by one. No value is written,
    // so nothing reaches the Floor's edit buffer (live 2026-12-10). Its Undo or Redo, though, sends the whole preset
    // to the Floor (clearUndo). Returns the undo position before and after.
    if (!editorReady(editor)) fail('no editor');
    const at = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
    const open = stepOpens(new NativeFunction(editorEntry(editor, 0xd4, 0x4ffa80, 'undo-open'), 'int', ['pointer', 'uint'], 'thiscall'));
    const close = stepCloses(new NativeFunction(editorEntry(editor, 0xd8, 0x5044b0, 'undo-close'), 'int', ['pointer', 'int'], 'thiscall'));
    const before = at();
    open(editor, 0x80000000);
    close(editor, 0);
    return [before, at()];
  }
  // HX Edit's own "changed" state of the loaded preset (static study of HX Edit.exe 3.82, 2026-12-28): one byte of its
  // edit buffer, not the undo position. Its menu command sender (0x35d890) drops Save Preset without a word while the
  // editor answers "not changed" here (vtable +0x5c, 0x511c80), and its yellow dot asks the same. An edit, or the Floor's
  // word that its edit buffer is changed, sets it; a save the Floor took, or a load, clears it; an Undo of a whole-preset
  // step puts back what it was at that step. null: not readable.
  function isChanged(editor) {
    if (!editorReady(editor)) return null;
    const ask = new NativeFunction(editorEntry(editor, 0x5c, 0x511c80, 'changed'), 'uint', ['pointer'], 'thiscall');
    return (ask(editor) & 0xff) !== 0;                      // (the answer is a byte; the rest of the register is anything)
  }
  function setChanged(editor) {
    // The same state set, by HX Edit's own setter (vtable +0x60, 0x517880: the byte under its lock and nothing else): no
    // undo step, no value, nothing sent. For a change only the Floor's edit buffer holds (the metronome tile,
    // docs/FLOOR-SETTINGS.md). Returns what HX Edit then answers.
    if (!editorReady(editor)) fail('no editor');
    new NativeFunction(editorEntry(editor, 0x60, 0x517880, 'set-changed'), 'void', ['pointer', 'int'], 'thiscall')(editor, 1);
    return isChanged(editor);
  }
  function clearUndo(editor) {
    // Look sync (docs/LIVE_LOOK.md section 11, "lookMarksPreset"): takes the look mark back WITHOUT HX Edit's Undo. An
    // Undo or Redo of the mark's empty step makes HX Edit send the whole preset to the Floor's edit buffer (live
    // 2026-12-10: 33-38 frames, 16 of them full-size, at each; a knob step's Undo sent one 39-byte frame), which then
    // shows it changed. HX Edit's own undo clear (0x291b20 on its undo buffer, editor+0x270, as a preset load calls
    // it: 0x50255d, 0x50449b) empties the records and keeps the position; it sends nothing to the Floor and posts the
    // undo buffer's change, as the mark's close did. It forgets EVERY step, so the caller uses it only when the mark
    // is the whole history (focusLookClear).
    if (!editorReady(editor)) fail('no editor');
    const buffer = editor.add(0x270);
    if (!buffer.readPointer().equals(base.add(0x8fa0a4))) fail('not HX Edit\'s undo buffer');
    const entry = base.add(0x291b20);
    const head = Array.from(new Uint8Array(entry.readByteArray(5)), b => b.toString(16).padStart(2, '0')).join('');
    if (head !== '558bec6aff') fail('undo clear not found');
    new NativeFunction(entry, 'void', ['pointer'], 'thiscall')(buffer);
    return true;
  }
  // The Workbench's colour list on a snapshot's button: the snapshot's LED colour in the edit buffer. HX Edit's own
  // "Set Snapshot Color" (0x26fd3d, static study of HX Edit.exe 3.82, 2026-12-14) writes exactly this value: +0x80
  // (= +0x7c with flags 0) with dsp -1, "snapshot<n>", "@ledcolor", Variant(5, n): an unsigned whole number, the
  // place in its colour table (0xe48920: 0 Auto, 1 White ... 10 Pink, 11 Off), the order of HelixControls.json
  // footswitchLED. Written as renameSnapshot writes a name: the single-change flag (one undo step), then the refresh
  // flag (HX Edit's own views), and read back. Only a whole number 0..11 that is there now is replaced. Nothing is saved.
  const SNAPSHOT_COLORS = 12;
  function setSnapshotColor(editor, index, color) {
    if (!editorReady(editor) || !Number.isInteger(index) || index < 0 || index > 7 || !Number.isInteger(color) ||
        color < 0 || color >= SNAPSHOT_COLORS) fail('unsupported snapshot colour');
    const group = 'snapshot' + index;
    const before = parameter({editor, dsp: -1, blockName: group}, '@ledcolor');
    // (HX Edit's own menu reads any whole-number kind there: 1, 4, 5, 6, 7; a float, a text or a switch is not one)
    if (![1, 4, 5, 6, 7].includes(before.type) || !Number.isInteger(before.value) || before.value < 0 || before.value >= SNAPSHOT_COLORS) {
      fail('unexpected snapshot colour');
    }
    if (before.value === color) return true;
    for (const flags of [WRITE_FLAGS.single, WRITE_FLAGS.refresh]) {
      let groupName = null, keyName = null;
      const variant = emptyVariant();
      try {
        groupName = string(group); keyName = string('@ledcolor');
        variant.writeU32(5); variant.add(8).writeU32(color);
        const result = writeValue(editor, -1, groupName, keyName, variant, flags);
        if (result < 0) fail(`HX Edit refused the snapshot's colour (${result})`);
      } finally {
        destroyVariant(variant);
        if (keyName) destroyVariant(keyName);
        if (groupName) destroyVariant(groupName);
      }
    }
    const after = parameter({editor, dsp: -1, blockName: group}, '@ledcolor');
    if (![1, 4, 5, 6, 7].includes(after.type) || after.value !== color) fail('the snapshot kept its old colour');
    return true;
  }
  // HX Edit's IR blocks (IR 1024, IR 2048...): their IR is a slot of the same IR store, the same Index as a NAM block's
  const IR_MODEL = /^HD2_ImpulseResponse\d{3,4}[A-Za-z]*$/;
  function setIndex(editor, dsp, blockName, slot, flags = 0x80000000, fresh = false) {
    // A NAM block's capture slot, written as restore() writes it (one undo step), keeping the
    // stored value's own type. Only for a supported NAM engine and a permanent slot. (flags 0: inside an undo step
    // opened by the caller, addCapture)
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) ||
        !Number.isInteger(slot) || slot < 1 || slot > anyLast) fail('unsupported block or slot');
    const state = {editor, dsp, blockName, parameter: 'Index'};
    const model = parameter(state, '@model');
    if (model.type !== 10 || (!(engines.has(model.value) || IR_MODEL.test(model.value)) && model.value !== FULL_MODEL)) fail('not a NAM or IR block');
    if (slot > lastSlot(model.value)) fail('unsupported block or slot');
    // (fresh: a block just added, whose Index once read as another type right after the add: read once more after a
    // short pause. The type read is in the error, for the trace.)
    const slotValue = () => { try { return parameter(state, 'Index'); } catch (error) { if (!fresh) throw error; return {error}; } };
    const said = read => read.error ? String(read.error.message).replace(/^NAM target binding: /, '') : read.type;
    let current = slotValue(), first = null;
    if (fresh) indexReread = null;
    if (fresh && (current.error || ![4, 5, 8].includes(current.type))) { first = current; settle(50); current = slotValue(); }
    if (current.error || !slotKind(current)) fail(`unexpected slot value (type ${first ? said(first) + ', then ' : ''}${said(current)})`);
    if (first) indexReread = {block: blockName, first: said(first), then: current.type};
    let block = null, key = null;
    const value = emptyVariant();
    try {
      block = string(blockName); key = string('Index');
      value.writeU32(writeKind(current.type));
      if (current.type === 8) value.add(8).writeFloat(slot); else value.add(8).writeU32(slot);
      const result = writeValue(editor, dsp, block, key, value, flags === 0 ? 0 : 0x80000000);
      if (result < 0) fail(`write was rejected (${result})`);
    } finally {
      destroyVariant(value);
      if (key) destroyVariant(key);
      if (block) destroyVariant(block);
    }
    return true;
  }
  // HX Edit's own Redo, and whether there is one: the edit buffer's entries the Edit menu's command uses (read from HX
  // Edit.exe 3.82 on disk, 2026-11-23: command 0xd1 calls vtbl+0xe0 = 0x514bb0, "app.err.redo" when it fails; the
  // menu item asks vtbl+0xe4 = 0x504630 with 1, nonzero when there is a step to redo; 0xdc / 0 are Undo). Its
  // Ctrl+Shift+Z did not reach HX Edit while the Workbench is shown (seen 2026-11-23), its Ctrl+Z does.
  function redo(editor) {
    if (!editorReady(editor)) fail('no editor');
    const entry = new NativeFunction(editorEntry(editor, 0xe0, 0x514bb0, 'redo'), 'int', ['pointer'], 'thiscall');
    const result = entry(editor);
    if (result < 0) fail(`redo was refused (${result})`);
    return true;
  }
  function undo(editor) {
    // HX Edit's own Undo: the Edit menu's command 0xd0 calls vtbl+0xdc = 0x51aaf0 ("app.err.undo" when it fails)
    if (!editorReady(editor)) fail('no editor');
    const entry = new NativeFunction(editorEntry(editor, 0xdc, 0x51aaf0, 'undo'), 'int', ['pointer'], 'thiscall');
    const result = entry(editor);
    if (result < 0) fail(`undo was refused (${result})`);
    return true;
  }
  function canRedo(editor) {
    if (!editorReady(editor)) return null;
    const entry = new NativeFunction(editorEntry(editor, 0xe4, 0x504630, 'can-undo-redo'), 'pointer', ['pointer', 'int'], 'thiscall');
    return !entry(editor, 1).isNull();
  }
  function canUndo(editor) {
    // The Edit menu's own question for Undo (0x504630 with 0: the undo record at HX Edit's undo position, 0x2929d0).
    // Not the position itself: that is an index into a ring of 33 records that a preset load does not reset.
    if (!editorReady(editor)) return null;
    const entry = new NativeFunction(editorEntry(editor, 0xe4, 0x504630, 'can-undo-redo'), 'pointer', ['pointer', 'int'], 'thiscall');
    return !entry(editor, 0).isNull();
  }
  function addCapture(editor, dsp, row, col, symbol, slot) {
    // A NAM block with its capture (or an IR block with its IR, or a NAM A2 Full with its Model) on an empty cell as ONE undo step: the add (+0xa8) and the slot (Index) inside an
    // undo step of their own (+0xd4 opens it, +0xd8 closes it with the outcome, as HX Edit's drop between the paths
    // does: moveAcross). Two steps apart, an Undo left a NAM block on IR slot 1 between them (seen 2026-11-23).
    // Returns the new block's name, or null when it could not be found at once (the block is added; the caller sets
    // the slot later, as before).
    if (!editorReady(editor) || ![0, 1].includes(dsp) || ![0, 1].includes(row) || !Number.isInteger(col) || col < 0 || col > 15 ||
        (!(engines.has(symbol) || IR_MODEL.test(symbol)) && symbol !== FULL_MODEL) || !Number.isInteger(slot) || slot < 1 || slot > lastSlot(symbol)) fail('unsupported cell, engine or slot');
    const add = new NativeFunction(editorEntry(editor, 0xa8, 0x4ff300, 'add-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    const open = stepOpens(new NativeFunction(editorEntry(editor, 0xd4, 0x4ffa80, 'undo-open'), 'int', ['pointer', 'uint'], 'thiscall'));
    const close = stepCloses(new NativeFunction(editorEntry(editor, 0xd8, 0x5044b0, 'undo-close'), 'int', ['pointer', 'int'], 'thiscall'));
    // (the slot refused after the add: the step is still closed with the add's own result, so it is one undo step and one
    // Undo removes the block; the error says the block was added)
    let value = null, made = null, result = -1, unset = null;
    const cell = emptyVariant();
    try {
      value = string(symbol);
      cell.writeU32(5); cell.add(8).writeU32(((row << 16) | col) >>> 0);
      const before = blockCells(editor, dsp).map(b => b.name);
      open(editor, 0x80000000);
      try {
        result = add(editor, dsp, value, cell, 0);
        if (result >= 0) {
          made = blockCells(editor, dsp).find(b => !before.includes(b.name) && b.path === row && b.position === col) || null;
          if (made) { try { setIndex(editor, dsp, made.name, slot, 0, true); } catch (error) { unset = error; } }
        }
      } finally {
        close(editor, result);
      }
      if (result < 0) fail(`adding the block was rejected (${result})`);
      if (unset) fail(`the block was added but its ${IR_MODEL.test(symbol) ? 'IR' : 'capture'} could not be set ` +
                      `(${String(unset.message).replace(/^NAM target binding: /, '')})`);
    } finally {
      if (value) destroyVariant(value);
    }
    return made ? made.name : null;
  }
  // What the block picker itself does when a model row is chosen (0x21a470): a block's model
  // changes through the editor's parameter write (vtbl+0x7c = 0x5178c0, "@model"); an empty cell
  // gets a block through vtbl+0xa8 = 0x4ff300(dsp, &Variant(symbol), &Variant{5, (row<<16)|col},
  // flags). One undo step each, and HX Edit fills the defaults itself: far quicker than pasting a
  // favorite. Symbols only of HX Edit's models.
  // An Amp+Cab row is the amp's own symbol with one more flag: HX Edit's picker adds 0x100 for a side of Amp+Cab with
  // the legacy cabs and 0x200 for one with the current cabs (sides 11 / 12, 0x3c76c0; 0x21a6c8-0x21a6dc), on the same
  // two writes. withCab asks for the current cabs, as its Guitar and Bass sides do.
  const AMP_CAB_FLAG = 0x200;
  const symbolPattern = /^[A-Za-z0-9_]{3,64}$/;
  // (the split's own type is its model too, as HX Edit's panel offers it: Split Y, A/B, Crossover, Dynamic)
  const SPLIT_MODELS = ['HD2_AppDSPFlowSplitY', 'HD2_AppDSPFlowSplitAB', 'HD2_AppDSPFlowSplitXOver', 'HD2_AppDSPFlowSplitDyn'];
  function setModel(editor, dsp, blockName, symbol, withCab = false) {
    const split = blockName === 'split' && SPLIT_MODELS.includes(symbol);
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !(split || /^block\d{1,2}$/.test(blockName)) || !symbolPattern.test(symbol) ||
        (withCab && split)) {
      fail('unsupported block or model');
    }
    let block = null, key = null, value = null;
    try {
      block = string(blockName); key = string('@model'); value = string(symbol);
      const result = writeValue(editor, dsp, block, key, value, (0x80000000 | (withCab ? AMP_CAB_FLAG : 0)) >>> 0);
      if (result < 0) fail(`model change was rejected (${result})`);
    } finally {
      if (value) destroyVariant(value);
      if (key) destroyVariant(key);
      if (block) destroyVariant(block);
    }
    return true;
  }
  function setModelCapture(editor, dsp, blockName, symbol, slot, keep = null) {
    // A block of the chain to another NAM engine with its capture as ONE undo step: the model (@model) and then the
    // slot (Index) inside an undo step of their own (+0xd4 opens it, +0xd8 closes it with the outcome, the writes
    // inside with flags 0: as addCapture). Two steps apart (setModel, then setIndex), the first Undo left the block on
    // the new engine and IR slot 1 (seen 2026-12-06). The slot after the model: a new model gets HX Edit's defaults.
    // keep (the Workbench's Version row, docs/AMP-SEND.md): the block's own values before the switch ({key: number |
    // boolean}, its knobs, bypass and Polarity, never a model, a place or the slot); each one the new model has too, of
    // the same kind, whose default differs, is written back inside the same undo step (flags 0, as setValues writes
    // its own step), then once more with the refresh flag alone for HX Edit's own views. Returns the keys written back
    // (true without keep). The NAM A2 Full too (its number is its Index as well, setIndex): a Version switch only.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || !(engines.has(symbol) || (keep && symbol === FULL_MODEL)) ||
        !Number.isInteger(slot) || slot < 1 || slot > lastSlot(symbol)) fail('unsupported block, engine or slot');
    const kept = keep && typeof keep === 'object' ? Object.keys(keep).filter(k => keyPattern.test(k) && !fixedKeys.has(k) && k !== 'Index').slice(0, 32) : [];
    const open = stepOpens(new NativeFunction(editorEntry(editor, 0xd4, 0x4ffa80, 'undo-open'), 'int', ['pointer', 'uint'], 'thiscall'));
    const close = stepCloses(new NativeFunction(editorEntry(editor, 0xd8, 0x5044b0, 'undo-close'), 'int', ['pointer', 'int'], 'thiscall'));
    let block = null, key = null, value = null, result = -1;
    const back = {};
    try {
      block = string(blockName); key = string('@model'); value = string(symbol);
      open(editor, 0x80000000);
      try {
        result = writeValue(editor, dsp, block, key, value, 0);
        // (a slot refused after the model: the step is closed with the model's outcome, so one Undo still puts the
        // old block back)
        if (result >= 0) setIndex(editor, dsp, blockName, slot, 0);
        // (the knobs after the slot, in the same step: what HX Edit gave the new model is read, and only what differs
        // and fits goes back; a knob that does not is left on the new model's default, never failing the switch)
        for (const name of result >= 0 ? kept : []) {
          const was = keep[name];
          let now;
          try { now = parameter({editor, dsp, blockName}, name); } catch (_) { continue; }
          const fits = typeof was === 'boolean' ? now.type === 11 : Number.isFinite(was) && slotKind(now) && (writeKind(now.type) === now.type || Number.isInteger(was));
          if (!fits || now.value === was) continue;
          if (writeTyped(editor, dsp, blockName, name, writeKind(now.type), was, 0) >= 0) back[name] = writeKind(now.type);
        }
      } finally {
        close(editor, result);
      }
      if (result < 0) fail(`model change was rejected (${result})`);
    } finally {
      if (value) destroyVariant(value);
      if (key) destroyVariant(key);
      if (block) destroyVariant(block);
    }
    for (const name of Object.keys(back)) { try { writeTyped(editor, dsp, blockName, name, back[name], keep[name], WRITE_FLAGS.refresh); } catch (_) { /* its views only */ } }
    return keep ? Object.keys(back) : true;
  }
  function addModel(editor, dsp, row, col, symbol, withCab = false) {
    if (!editorReady(editor) || ![0, 1].includes(dsp) || ![0, 1].includes(row) || !Number.isInteger(col) ||
        col < 0 || col > 15 || !symbolPattern.test(symbol)) fail('unsupported cell or model');
    const entry = editor.readPointer().add(0xa8).readPointer();
    if (!entry.equals(base.add(0x4ff300))) fail('unexpected editor add-block entry');
    const add = new NativeFunction(entry, 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    let value = null;
    const cell = emptyVariant();
    try {
      value = string(symbol);
      cell.writeU32(5); cell.add(8).writeU32(((row << 16) | col) >>> 0);
      const result = add(editor, dsp, value, cell, (0x80000000 | (withCab ? AMP_CAB_FLAG : 0)) >>> 0);
      if (result < 0) fail(`adding the block was rejected (${result})`);
    } finally {
      if (value) destroyVariant(value);
    }
    return true;
  }
  // A block put BETWEEN two blocks of a path, as HX Edit's own drop inserts one (0x412560) but as ONE undo step and
  // with its capture: the blocks after the place move as HX Edit itself moves them for that drop (moves: the list its
  // drop works out, 0x263fa0, in its order, each through +0xa0 with flags 0 as 0x412932 does), then the new block is
  // added on the place (+0xa8 with flags 0) and, for a capture, given its slot (Index), all inside one undo step (+0xd4
  // opens it, +0xd8 closes it with the outcome: as the drop and addCapture do). HX Edit's own insert pasted a favorite
  // or an IR instead: seconds, and for a capture two more steps after it (a plain IR, then the NAM block, then the slot).
  // Nothing is changed and null is returned when the moves and the place do not add up against the edit buffer as it
  // is (a block not found, a place taken): the caller then leaves the drop to HX Edit. Else the new block's name ('' when
  // it could not be found at once).
  function insertBlock(editor, dsp, moves, row, col, symbol, slot = null) {
    const capture = slot !== null;
    if (!editorReady(editor) || ![0, 1].includes(dsp) || ![0, 1].includes(row) || !Number.isInteger(col) || col < 0 || col > 15 ||
        !Array.isArray(moves) || moves.length > 16 || !symbolPattern.test(symbol) ||
        (capture && (!(engines.has(symbol) || IR_MODEL.test(symbol)) || !Number.isInteger(slot) || slot < 1 || slot > 127))) {
      fail('unsupported insert');
    }
    const at = new Map(blockCells(editor, dsp).map(b => [b.name, {path: b.path, position: b.position}]));
    const taken = (path, position, except) => [...at].some(([name, c]) => name !== except && c.path === path && c.position === position);
    for (const move of moves) {
      if (!move || !/^block\d{1,2}$/.test(move.name) || !at.has(move.name) || ![0, 1].includes(move.row) ||
          !Number.isInteger(move.col) || move.col < 0 || move.col > 15 || taken(move.row, move.col, move.name)) return null;
      at.set(move.name, {path: move.row, position: move.col});
    }
    if (taken(row, col)) return null;
    const move = new NativeFunction(editorEntry(editor, 0xa0, 0x5123c0, 'move-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    const add = new NativeFunction(editorEntry(editor, 0xa8, 0x4ff300, 'add-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    const open = stepOpens(new NativeFunction(editorEntry(editor, 0xd4, 0x4ffa80, 'undo-open'), 'int', ['pointer', 'uint'], 'thiscall'));
    const close = stepCloses(new NativeFunction(editorEntry(editor, 0xd8, 0x5044b0, 'undo-close'), 'int', ['pointer', 'int'], 'thiscall'));
    const before = [...at.keys()];
    let made = null, result = 0;
    open(editor, 0x80000000);
    try {
      for (const step of moves) {
        let name = null;
        const cell = emptyVariant();
        try {
          name = string(step.name);
          cell.writeU32(5); cell.add(8).writeU32(((step.row << 16) | step.col) >>> 0);
          result = move(editor, dsp, name, cell, 0);
        } finally {
          if (name) destroyVariant(name);
        }
        if (result < 0) break;
      }
      if (result >= 0) {
        let value = null;
        const cell = emptyVariant();
        try {
          value = string(symbol);
          cell.writeU32(5); cell.add(8).writeU32(((row << 16) | col) >>> 0);
          result = add(editor, dsp, value, cell, 0);
        } finally {
          if (value) destroyVariant(value);
        }
        if (result >= 0) {
          made = blockCells(editor, dsp).find(b => !before.includes(b.name) && b.path === row && b.position === col) || null;
          if (made && capture) setIndex(editor, dsp, made.name, slot, 0);
        }
      }
    } finally {
      close(editor, result);
    }
    if (result < 0) fail(`the insert was rejected (${result})`);
    return made ? made.name : '';
  }
  // The Workbench: a block removed or moved as HX Edit itself does it, through the edit buffer's own entries beside
  // add (research/modern-ui/STAGE2-FINDINGS.md, read from HX Edit.exe 3.82 on disk). Remove is vtbl+0xb0 = 0x514bc0
  // (dsp, &Variant(block name), flags): what HX Edit's block picker calls when "None" is chosen (0x21a565). Move is
  // vtbl+0xa0 = 0x5123c0 (dsp, &Variant(block name), &Variant{5, (lane<<16)|place}, flags): what its chain's drag
  // calls (0x412932). Flags 0x80000000, a user's action: one undo step each. Only a block of the chain, never an
  // input, an output, the split or the join, and only when the entry is the one studied.
  function editorEntry(editor, slot, rva, what) {
    const entry = editor.readPointer().add(slot).readPointer();
    if (!entry.equals(base.add(rva))) fail(`unexpected editor ${what} entry`);
    return entry;
  }
  function removeBlock(editor, dsp, blockName) {
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName)) fail('unsupported block');
    const remove = new NativeFunction(editorEntry(editor, 0xb0, 0x514bc0, 'remove-block'), 'int', ['pointer', 'int', 'pointer', 'uint'], 'thiscall');
    let name = null;
    try {
      name = string(blockName);
      const result = remove(editor, dsp, name, 0x80000000);
      if (result < 0) fail(`removing the block was rejected (${result})`);
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  function dropEngine(editor, blockName) {
    // The NAM A2 Full's engine off path 2 in HX Edit's buffer only, once the Full has left path 1: the Floor's route
    // has already removed it (seen at the unit), HX Edit's buffer keeps it. With flags 0, so it is no undo step of its
    // own: an Undo that brings the Full back does not bring this engine back from HX Edit (the Floor adds its own).
    if (!editorReady(editor) || !/^block\d{1,2}$/.test(blockName)) fail('unsupported block');
    const remove = new NativeFunction(editorEntry(editor, 0xb0, 0x514bc0, 'remove-block'), 'int', ['pointer', 'int', 'pointer', 'uint'], 'thiscall');
    let name = null;
    try {
      if ((peekModel(editor, 1, blockName) || {}).model !== 'HD2_AmpNAMEngine') fail('the block on path 2 is not the NAM Full engine');
      name = string(blockName);
      const result = remove(editor, 1, name, 0);
      if (result < 0) fail(`dropping the engine was rejected (${result})`);
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  function moveBlock(editor, dsp, blockName, row, col) {
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || ![0, 1].includes(row) ||
        !Number.isInteger(col) || col < 0 || col > 7) fail('unsupported block or place');
    const move = new NativeFunction(editorEntry(editor, 0xa0, 0x5123c0, 'move-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    let name = null;
    const cell = emptyVariant();
    try {
      name = string(blockName);
      cell.writeU32(5); cell.add(8).writeU32(((row << 16) | col) >>> 0);
      const result = move(editor, dsp, name, cell, 0x80000000);
      if (result < 0) fail(`moving the block was rejected (${result})`);
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  function removeNode(editor, dsp, which) {
    // Lane B's own input or output, as HX Edit's split / mixer menu "Create Input" / "Create Output" (shortcut Del)
    // makes it: its menu's clear (0x41b224), the remove entry (+0xb0 = 0x514bc0) on "split" (-> 0x4d66b0) or "join"
    // (-> 0x4d5cf0). Flags 0x80000000, as the menu: one undo step. (The way back is an add: restoreNode. A second
    // removal, or one on "inputB" / "outputB", is refused: -4, seen 2026-11-22.)
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which)) fail('unsupported routing item');
    const remove = new NativeFunction(editorEntry(editor, 0xb0, 0x514bc0, 'remove-block'), 'int', ['pointer', 'int', 'pointer', 'uint'], 'thiscall');
    let name = null;
    try {
      name = string(which);
      const result = remove(editor, dsp, name, 0x80000000);
      if (result < 0) fail(`HX Edit refused to change lane B's routing (${result})`);
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  function restoreNode(editor, dsp, which) {
    // The split or the mixer back in place of lane B's own input or output, as HX Edit's menu "Restore Split" /
    // "Restore Merge" does it (seen with the chain probe 2026-11-22): the add entry (+0xa8 = 0x4ff300) with the item
    // "split" at place 0 or "join" at place 8 of lane A; add hands those to 0x484970 / 0x483e40. One undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which)) fail('unsupported routing item');
    const add = new NativeFunction(editorEntry(editor, 0xa8, 0x4ff300, 'add-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    let name = null;
    const cell = emptyVariant();
    try {
      name = string(which);
      cell.writeU32(5); cell.add(8).writeU32(which === 'split' ? 0 : 8);
      const result = add(editor, dsp, name, cell, 0x80000000);
      if (result < 0) fail(`HX Edit refused to put the ${which === 'join' ? 'mixer' : 'split'} back (${result})`);
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  function selectNode(editor, dsp, which) {
    // The split or the mixer selected in HX Edit (its settings then show, as a block's do): "@cursor_dsp" and then
    // "@cursor_group" of "global", as HX Edit's chain drop selects a split or a mixer it has just moved (0x41324f:
    // +0x80, which is +0x7c with flags 0: no undo step). Nothing of the preset changes.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which)) fail('unsupported split or mixer');
    const current = parameter({editor, dsp: -1, blockName: 'global'}, '@cursor_dsp');
    if (![4, 5].includes(current.type)) fail('unexpected cursor value');
    let group = null, key = null, name = null;
    const number = emptyVariant();
    try {
      group = string('global'); key = string('@cursor_dsp');
      number.writeU32(current.type); number.add(8).writeU32(dsp >>> 0);
      let result = writeValue(editor, -1, group, key, number, 0);
      if (result < 0) fail(`selecting the path was rejected (${result})`);
      destroyVariant(key); key = string('@cursor_group'); name = string(which);
      result = writeValue(editor, -1, group, key, name, 0);
      if (result < 0) fail(`selecting the ${which === 'join' ? 'mixer' : 'split'} was rejected (${result})`);
    } finally {
      destroyVariant(number);
      if (name) destroyVariant(name);
      if (key) destroyVariant(key);
      if (group) destroyVariant(group);
    }
    return true;
  }
  function moveSplit(editor, dsp, which, gap) {
    // The split or the mixer to another gap of lane A (0 = before place 1, 8 = after place 8): the same move entry
    // (+0xa0 = 0x5123c0) with the item "split" or "join". For those it reads only the place of the target cell and
    // hands it to the split's or the mixer's own code (0x4c8800 / 0x4c7d60, static study 2026-11-22), as HX Edit's
    // chain drag does (0x4131b2 checks for them after a drop). Flags 0x80000000: one undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which) || !Number.isInteger(gap) ||
        gap < 0 || gap > 8) fail('unsupported split, mixer or gap');
    const move = new NativeFunction(editorEntry(editor, 0xa0, 0x5123c0, 'move-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint'], 'thiscall');
    let name = null;
    const cell = emptyVariant();
    try {
      name = string(which);
      cell.writeU32(5); cell.add(8).writeU32(gap >>> 0);
      const result = move(editor, dsp, name, cell, 0x80000000);
      if (result < 0) fail(`moving the ${which === 'join' ? 'mixer' : 'split'} was rejected (${result})`);
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  function blockCells(editor, dsp) {
    // The blocks of a path as the edit buffer has them now: [{name, path, position}].
    const found = [];
    for (let k = 0; k < 32; k++) {
      const name = 'block' + k;
      if (!peekModel(editor, dsp, name)) continue;
      const lane = peekValue(editor, dsp, name, '@path'), place = peekValue(editor, dsp, name, '@position');
      if (Number.isInteger(lane) && Number.isInteger(place)) found.push({name, path: lane, position: place});
    }
    return found;
  }
  function moveAcross(editor, fromDsp, blockName, toDsp, row, col) {
    // A block to an empty place of the other path, as HX Edit's own drag between the paths does it: the block is
    // copied to the drag's own store (store 2, not the clipboard: +0xb8, as the chain's drag start 0x416de7), pasted
    // on the other path (+0xc4 with 0x100, as the chain's drop of a block from the other path 0x412af1), and
    // removed from its own (+0xb0, as the drag's end 0x41200b), the paste and the removal as one undo step (+0xd4
    // opens it, +0xd8 closes it with the outcome, as the drop does). Nothing is changed when the paste is refused.
    if (!editorReady(editor) || ![0, 1].includes(fromDsp) || ![0, 1].includes(toDsp) || fromDsp === toDsp ||
        !/^block\d{1,2}$/.test(blockName) || ![0, 1].includes(row) || !Number.isInteger(col) || col < 0 || col > 7) fail('unsupported block or place');
    const copy = new NativeFunction(editorEntry(editor, 0xb8, 0x5034b0, 'copy-block'), 'int', ['pointer', 'int', 'int', 'pointer'], 'thiscall');
    const canPaste = new NativeFunction(editorEntry(editor, 0xc8, 0x500320, 'can-paste'), 'int', ['pointer', 'int', 'int', 'pointer', 'uint'], 'thiscall');
    const paste = new NativeFunction(editorEntry(editor, 0xc4, 0x513620, 'paste'), 'int', ['pointer', 'int', 'int', 'pointer', 'uint'], 'thiscall');
    const remove = new NativeFunction(editorEntry(editor, 0xb0, 0x514bc0, 'remove-block'), 'int', ['pointer', 'int', 'pointer', 'uint'], 'thiscall');
    const open = stepOpens(new NativeFunction(editorEntry(editor, 0xd4, 0x4ffa80, 'undo-open'), 'int', ['pointer', 'uint'], 'thiscall'));
    const close = stepCloses(new NativeFunction(editorEntry(editor, 0xd8, 0x5044b0, 'undo-close'), 'int', ['pointer', 'int'], 'thiscall'));
    let name = null;
    const cell = emptyVariant();
    try {
      name = string(blockName);
      cell.writeU32(5); cell.add(8).writeU32(((row << 16) | col) >>> 0);
      let result = copy(editor, 2, fromDsp, name);
      if (result < 0) fail(`copying the block was rejected (${result})`);
      // Lane B of a path that has only lane A: HX Edit's paste refuses it (seen 2026-11-22, -4), a move within a
      // path does not. Then the block is pasted on an empty place of lane A (its own place first) and moved down
      // there, as a drag within that path moves it.
      let via = null;
      result = canPaste(editor, 2, toDsp, cell, 0);
      if (result < 0 && row === 1) {
        const taken = blockCells(editor, toDsp).map(b => b.path + ':' + b.position);
        for (const place of [col, 0, 1, 2, 3, 4, 5, 6, 7]) {
          if (taken.includes('0:' + place)) continue;
          cell.add(8).writeU32(place >>> 0);
          if (canPaste(editor, 2, toDsp, cell, 0) >= 0) { via = place; result = 0; break; }
        }
      }
      if (result < 0) fail(`the other path refused the block (${result})`);
      const model = peekModel(editor, fromDsp, blockName), before = via === null ? [] : blockCells(editor, toDsp).map(b => b.name);
      open(editor, 0x80000000);
      try {
        result = paste(editor, 2, toDsp, cell, 0x100);
        // The paste with 0x100 takes the block from its own path itself (seen 2026-11-22: a removal after it was
        // refused, -4, and closing the undo step with that lost it). Removed here only if it is still there.
        const left = result >= 0 ? peekModel(editor, fromDsp, blockName) : null;
        if (left && model && left.model === model.model) result = remove(editor, fromDsp, name, 0);
      } finally {
        close(editor, result);
      }
      if (result < 0) fail(`moving the block to the other path was rejected (${result})`);
      // Pasted on lane A for lane B: the caller moves it down later (moveBlock), once the Floor has the block. Moved
      // down at once, inside the paste's undo step or right after it, HX Edit had it on lane B but the Floor never
      // got the move (seen twice on 2026-11-22: the Floor kept it on lane A). {down: its name now, lane, place}.
      if (via !== null) {
        const made = blockCells(editor, toDsp).find(b => !before.includes(b.name) && b.path === 0 && b.position === via);
        if (!made) fail('the block reached the other path but could not be found there');
        return {down: made.name, dsp: toDsp, from: via, lane: 1, place: col};
      }
    } finally {
      if (name) destroyVariant(name);
    }
    return true;
  }
  return { capture, read, restore, release, peekSlot, peekModel, peekValue, peekGlobal, peekTree, writeTree, recallSnapshot, renameSnapshot, setSnapshotColor, markChanged, isChanged, setChanged, clearUndo, setValue, setValues, setIndex, setModel, setModelCapture, addModel, addCapture, lastReread, insertBlock, undo, redo, canRedo, canUndo,
           removeBlock, dropEngine, moveBlock, moveAcross, moveSplit, selectNode, removeNode, restoreNode, fullRefusal, fullBlock, floorRecordsHeld };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { targetBindingGuards, targetBindingRestoreAllowed, installTargetBinding };
}
