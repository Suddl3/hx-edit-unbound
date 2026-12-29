'use strict';

// The typed EditBuffer binding on HX Edit 3.82 for Mac (arm64): target_binding.js's API, its entries named instead of
// addressed (Mac phase 3, slice 3-1; docs/MAC-PLAN.md has the mapping and its evidence). It addresses a DSP / block /
// parameter of the edit buffer, independently of the parameter widget shown. This slice: the reads (peekSlot,
// peekModel, peekValue, peekGlobal, peekTree), a block's slot (setIndex) and the preview binding (capture, read,
// restore, release). Slice 3-3a: values, snapshots, the tree, undo / redo. Slice 3-3b: the chain edits.
//
// What differs from Windows, and why:
// - The editor's read and write are HelixEditorLibrarian::getEditBufferParam / setEditBufferParam (vtable +0x118 /
//   +0x108), with Windows' arguments, value tags and write flags (bit 31: one undo step; bit 30: refresh the views).
// - A string Variant is built as HX Edit builds one inline (tag 10, at +8 a 16-byte L6String assigned from C text),
//   its L6String kept in this script's memory and ended with ~L6String, never ~L6Variant (HX Edit only reads it).
// - The slider's own value (HXParamView::getParameterValue) returns through x8, which a NativeFunction cannot give:
//   capture takes the slot the Model control shows from its caller (config.slot, the view's nam.modelSlot()).
// - The add (addEditBufferItem) replaces its item: it deletes the item's string object through the object's own
//   virtual destructor and puts the new item's name there. So the add's item is made as HX Edit makes one (its
//   L6String from operator new) and ended with ~L6Variant afterwards; every other string stays in this script's memory.
// - Writes run only on HX Edit's main thread (pthread_main_np), where AppKit and HX Edit's views live; reads anywhere
//   (getEditBufferParam takes the editor's own mutex).
const MAC_BINDING_SYMBOLS = Object.freeze({
  editorTable: '__ZTV20HelixEditorLibrarian+0x10',
  read: '__ZN20HelixEditorLibrarian18getEditBufferParamEiRK9L6VariantS2_RS0_',
  write: '__ZN20HelixEditorLibrarian18setEditBufferParamEiRK9L6VariantS2_S2_j',
  destroyVariant: '__ZN9L6VariantD1Ev',
  string: '__ZTV8L6String+0x10',
  assignString: '__ZN8L6StringaSEPKc',
  destroyString: '__ZN8L6StringD1Ev',
  selectorTable: '__ZTV27HXModelSelectViewController+0x10',
  sliderTable: '__ZTV17HXSliderParamView+0x10',
  // (slice 3-3a: the editor's undo entries, vtable +0x1b0..+0x1d0)
  begin: '__ZN20HelixEditorLibrarian22beginCompoundOperationEj',
  end: '__ZN20HelixEditorLibrarian20endCompoundOperationEi',
  undo: '__ZN20HelixEditorLibrarian14undoEditBufferEv',
  redo: '__ZN20HelixEditorLibrarian14redoEditBufferEv',
  operation: '__ZN20HelixEditorLibrarian27getCurrentUndoRedoOperationEb',
  // (slice 3-3b: the chain edits, vtable +0x148..+0x198)
  move: '__ZN20HelixEditorLibrarian18moveEditBufferItemEiRK9L6VariantS2_j',
  add: '__ZN20HelixEditorLibrarian17addEditBufferItemEiR9L6VariantRKS0_j',
  remove: '__ZN20HelixEditorLibrarian20removeEditBufferItemEiRK9L6Variantj',
  copy: '__ZN20HelixEditorLibrarian18copyEditBufferItemEjiRK9L6Variant',
  paste: '__ZN20HelixEditorLibrarian19pasteEditBufferItemEjiRK9L6Variantj',
  canPaste: '__ZN20HelixEditorLibrarian22canPasteEditBufferItemEjiRK9L6Variantj',
  // (slice 4-4: Level's Save, the edit buffer stored at a preset's address; called by name, not through the vtable)
  save: '__ZN20HelixEditorLibrarian16saveEditBufferToERK8L6String',
  // (look sync: HX Edit's modified flag, vtable +0xc8, and its undo clear, called by name)
  modified: '__ZN20HelixEditorLibrarian21setEditBufferModifiedEb',
  clearUndo: '__ZN20HelixEditorLibrarian14clearUndoStackEv',
});
const MAC_BINDING_LAYOUT = Object.freeze({
  variant: {size: 0x10, value: 8},
  string: {size: 0x10, rep: 8, length: 4, text: 0x10},
  editor: {modified: 0xc8, write: 0x108, read: 0x118, move: 0x148, add: 0x158, remove: 0x168, copy: 0x178, paste: 0x190, canPaste: 0x198,
    begin: 0x1b0, end: 0x1b8, undo: 0x1c0, redo: 0x1c8, operation: 0x1d0, undoIndex: 0x3fc},
  controller: {editor: 0x60, dsp: 0xf0, block: 0xf8},
  slider: {name: 0x180, global: 0x194},
});
const MAC_BINDING_TAGS = Object.freeze({small: 1, int: 4, uint: 5, int64: 6, uint64: 7, float: 8, empty: 9, string: 10,
  bool: 11});
// (setEditBufferParam's flags, as Windows' WRITE_FLAGS: bit 31 an undo step, bit 30 a refresh, the low nibble a drag's
// begin 1 / end 2 / move 3)
const MAC_WRITE_FLAGS = Object.freeze({single: 0x80000000, begin: 0x80000001, move: 0x80000003, end: 0x80000002,
  refresh: 0x40000000, ampCab: 0x200});
// The flag HX Edit's own block picker adds to a model's add and its "@model" write for the folder a tile is in
// (HXModelSelectViewController::handleUIModelChange, issue #86): 0x300 a folder of id 5 (Stereo, IR's Dual), 0x200 Cab's
// Dual (and Amp+Cab's current cabs: ampCab), 0x100 Cab's Dual Legacy. Watched on a Floor 2026-12-18.
const MAC_PICKER_FLAGS = Object.freeze([0x100, 0x200, 0x300]);

// The kind a tree value is written in (target_binding.js writeTree): an 'enum' always as HX Edit writes it (tag 1);
// otherwise the kind already stored there (4, 5, 8, 10, 11), or the kind's own.
function macTreeType(kind, stored) {
  const T = MAC_BINDING_TAGS;
  if (kind === 'enum') return T.small;
  if ([T.int, T.uint, T.float, T.string, T.bool].includes(stored)) return stored;
  return {float: T.float, bool: T.bool, text: T.string}[kind];
}

// A number as HX Edit keeps one in a block (target_binding.js slotKind / writeKind): 4 or 5, a float (8), and 6 or 7 (64
// bits) once a snapshot change brought it, when it is a whole number (seen on Windows with a Floor, 2026-12-23: a NAM
// block's Index). The kind to write one back with: the stored one, for a 64-bit one the plain whole number (4) HX Edit's
// own slider writes.
function macSlotKind(read) {
  const T = MAC_BINDING_TAGS;
  return [T.int, T.uint, T.float].includes(read.type) || ([T.int64, T.uint64].includes(read.type) && Number.isInteger(read.value));
}
function macWriteKind(type) {
  const T = MAC_BINDING_TAGS;
  return type === T.int64 || type === T.uint64 ? T.int : type;
}

// The kind to write a value with when it fits what is stored (a switch for a switch, a number for a number, a whole one
// for a 64-bit one), else null. now: the stored value.
function macStoredType(stored, value, now) {
  const T = MAC_BINDING_TAGS, kind = macWriteKind(stored);
  if (stored === T.bool) return typeof value === 'boolean' ? stored : null;
  return macSlotKind({type: stored, value: now}) && Number.isFinite(value) && (kind === stored || Number.isInteger(value)) ? kind : null;
}

// A Variant's tag and value (target_binding.js decode): {type, value}; throws on a tag it does not read.
// value: a pointer to the Variant; text(object): an L6String object's text.
function macBindingDecode(variant, text) {
  const T = MAC_BINDING_TAGS, at = variant.add(MAC_BINDING_LAYOUT.variant.value);
  const type = variant.readU32();
  if (type === T.int) return {type, value: at.readS32()};
  if (type === T.small) return {type, value: at.readU8()};     // (only its low byte is the value, as on Windows)
  if (type === T.uint) return {type, value: at.readU32()};
  if (type === T.float) return {type, value: at.readFloat()};
  if (type === T.int64 || type === T.uint64) {
    const whole = (type === T.int64 ? at.readS64() : at.readU64()).toNumber();
    return {type, value: Number.isSafeInteger(whole) && Math.abs(whole) < 1e9 ? whole : at.readDouble()};
  }
  if (type === T.string) return {type, value: text(at.readPointer())};
  if (type === T.bool) return {type, value: at.readU8() !== 0};
  throw new Error(`NAM target binding: unsupported native parameter type ${type}`);
}

// How a value is written under a stored tag (target_binding.js writeTyped): {type, as: 'float'|'u8'|'s32'|'u32', value}.
function macBindingEncode(type, value) {
  const T = MAC_BINDING_TAGS;
  if (type === T.float) return {type, as: 'float', value: Number(value)};
  if (type === T.bool) return {type, as: 'u8', value: value ? 1 : 0};
  if (type === T.int) return {type, as: 's32', value: Math.round(value)};
  return {type, as: 'u32', value: Math.max(0, Math.round(value))};
}

// Level presets (slice 4-4, level_view.js): a value as level_view.js writes it, as the binding's tag and value. A number
// is an s32 (4), a string a string (10), null the empty Variant (9), {float} a float (8), {type, int} that tag (1 for a
// controller's number). Anything else is refused before HX Edit sees it.
function macLevelValue(value) {
  const T = MAC_BINDING_TAGS;
  let type, number;
  if (typeof value === 'string') return {type: T.string, value};
  if (value === null) return {type: T.empty, value: 0};
  if (typeof value === 'number') { type = T.int; number = value; }
  else if (value && typeof value === 'object' && 'float' in value) { type = T.float; number = value.float; }
  else if (value && typeof value === 'object') { type = value.type; number = value.int; }
  if (![T.small, T.int, T.uint, T.float, T.bool].includes(type)) throw new Error('NAM target binding: unsupported level value');
  if (!Number.isFinite(number)) throw new Error('NAM target binding: unsupported level number');
  return {type, value: number};
}

// A read as Windows' level reads give it (tone_view.js levelVariantValue): a bool (11) as its byte, 0 or 1.
function macLevelRead(read) {
  if (read && read.type === MAC_BINDING_TAGS.bool) return {type: read.type, value: read.value ? 1 : 0};
  return read;
}

function installTargetBindingMac(options = {}, symbols = macSymbols) {
  const {at} = symbols, S = MAC_BINDING_SYMBOLS, L = MAC_BINDING_LAYOUT, T = MAC_BINDING_TAGS;
  const readEntry = at(S.read), writeEntry = at(S.write);
  const editorTable = at(S.editorTable), stringTable = at(S.string);
  const selectorTable = at(S.selectorTable), sliderTable = at(S.sliderTable);
  const readValue = new NativeFunction(readEntry, 'int', ['pointer', 'int', 'pointer', 'pointer', 'pointer']);
  const writeValue = new NativeFunction(writeEntry, 'int', ['pointer', 'int', 'pointer', 'pointer', 'pointer', 'uint']);
  const destroyVariant = new NativeFunction(at(S.destroyVariant), 'void', ['pointer']);
  const assignString = new NativeFunction(at(S.assignString), 'pointer', ['pointer', 'pointer']);
  const destroyString = new NativeFunction(at(S.destroyString), 'void', ['pointer']);
  const mainThread = new NativeFunction(Module.getGlobalExportByName('pthread_main_np'), 'int', []);
  const engines = new Set(options.supportedEngines || ['HD2_AmpNAMLite']);
  // The capture store's numbers (slice 8-3, target_binding.js's): a Floor whose store holds its NAM Lite captures
  // (options.liteStore): a NAM block's Model is a store number, 1 to 128; a store that takes Pedal captures without the
  // Lite kind (options.pedalStore): the NAM Pedal block's only. The NAM A2 Full's Model is always the store's number,
  // 1 to 128. An IR block's slot, and every other NAM block, stays 1 to 127 (128: the preview slot).
  const liteStore = options.liteStore === true, pedalStore = options.pedalStore === true;
  const FULL_MODEL = 'HD2_AmpNAMA2Full';
  const storeModel = symbol => symbol === FULL_MODEL || (liteStore ? engines.has(symbol) : pedalStore && symbol === 'HD2_AmpNAMPedal');
  const lastSlot = symbol => (storeModel(symbol) ? 128 : 127);
  const anyLast = liteStore || pedalStore ? 128 : 127;    // (before the block's model is read)
  const bindings = new WeakMap();
  function fail(reason) { throw new Error(`NAM target binding: ${reason}`); }
  function onMain() { if (!mainThread()) fail('not on HX Edit\'s main thread'); }
  function emptyVariant() {
    const result = Memory.alloc(L.variant.size);
    result.writeByteArray(new Array(L.variant.size).fill(0));
    result.writeU32(T.empty);
    return result;
  }
  function string(text) {
    // {variant, object}: the L6String in this script's memory (vtable, rep null, then operator=), the Variant pointing
    // to it. Ended with endString.
    const object = Memory.alloc(L.string.size);
    object.writePointer(stringTable);
    object.add(L.string.rep).writePointer(NULL);
    assignString(object, Memory.allocUtf8String(text));
    const variant = emptyVariant();
    variant.writeU32(T.string);
    variant.add(L.variant.value).writePointer(object);
    return {variant, object};
  }
  function endString(made) {
    if (!made) return;
    made.variant.add(L.variant.value).writePointer(NULL);
    made.variant.writeU32(T.empty);
    destroyString(made.object);
  }
  function nativeString(object) {
    if (object.isNull()) fail('missing native string');
    const rep = object.add(L.string.rep).readPointer();
    if (rep.isNull()) return '';
    const length = rep.add(L.string.length).readU32();
    if (length > 256) fail('native string exceeds identity bound');
    const data = rep.add(L.string.text).readPointer();
    if (length && data.isNull()) fail('invalid native string');
    return length ? data.readUtf8String(length) : '';
  }
  const decode = value => macBindingDecode(value, nativeString);
  function editorReady(editor) {
    try {
      if (editor.isNull() || !editor.readPointer().equals(editorTable)) return false;
      const table = editor.readPointer();
      return table.add(L.editor.write).readPointer().equals(writeEntry) && table.add(L.editor.read).readPointer().equals(readEntry);
    } catch (_) { return false; }
  }
  function internal(binding, context) {
    const state = bindings.get(binding);
    if (!state || binding.valid !== true || context !== state.context) fail('expired context');
    if (!editorReady(state.editor)) fail('editor instance changed');
    return state;
  }
  function parameter(state, name) {
    let block = null, key = null;
    const value = emptyVariant();
    try {
      block = string(state.blockName); key = string(name);
      const result = readValue(state.editor, state.dsp, block.variant, key.variant, value);
      if (result < 0) fail(`read was rejected (${result})`);
      return decode(value);
    } finally {
      destroyVariant(value);
      endString(key);
      endString(block);
    }
  }
  function write(editor, dsp, group, key, encoded, flags) {
    let block = null, name = null;
    const value = emptyVariant();
    try {
      block = string(group); name = string(key);
      value.writeU32(encoded.type);
      const at = value.add(L.variant.value);
      if (encoded.as === 'float') at.writeFloat(encoded.value);
      else if (encoded.as === 'u8') at.writeU8(encoded.value);
      else if (encoded.as === 's32') at.writeS32(encoded.value);
      else at.writeU32(encoded.value);
      return writeValue(editor, dsp, block.variant, name.variant, value, flags >>> 0);
    } finally {
      endString(name);
      endString(block);
    }
  }
  function observed(state) {
    const model = parameter(state, '@model');
    const value = parameter(state, state.parameter);
    if (model.type !== T.string || !engines.has(model.value)) fail('block is no longer a supported NAM engine');
    if (![T.int, T.uint, T.float].includes(value.type) || !Number.isInteger(value.value) || value.value < 1 || value.value > 128) {
      fail('native slot value is not an integer in 1–128');
    }
    return {slot: value.value, valueType: value.type, engine: model.value};
  }
  function capture(controller, model, config) {
    if (!config || config.context === undefined || !Number.isInteger(config.slot) || config.slot < 1 || config.slot > 127) {
      fail('capture requires a permanent original slot and context');
    }
    if (controller.isNull() || !controller.readPointer().equals(selectorTable)) fail('unknown model selector');
    if (model.isNull() || !model.readPointer().equals(sliderTable)) fail('unknown Model slider');
    if (model.add(L.slider.global).readU8() !== 0) fail('global parameter cannot be bound as a block');
    const editor = controller.add(L.controller.editor).readPointer();
    if (!editorReady(editor)) fail('unsupported edit buffer');
    const dsp = controller.add(L.controller.dsp).readS32(), blockName = nativeString(controller.add(L.controller.block));
    const name = nativeString(model.add(L.slider.name));
    // The patched NAM engine inherits the stock IR model's Index parameter.
    // Never bind a different numeric slider merely because its value matches.
    if (![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || name !== 'Index') {
      fail('unsupported block or parameter identity');
    }
    const state = {editor, dsp, blockName, parameter: name, context: config.context, originalSlot: config.slot};
    const current = observed(state);
    // (config.slot is the slot the Model control shows: the Mac cannot call the slider's own getParameterValue)
    if (current.slot !== config.slot) fail('selected slider and addressed block disagree');
    state.engine = current.engine; state.valueType = current.valueType;
    const binding = {valid: true, dsp, blockName, parameter: name, engine: current.engine,
      originalSlot: config.slot, context: config.context};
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
    onMain();
    const current = observed(state);
    if (!targetBindingRestoreAllowed({...state, valid: binding.valid}, current,
      {...config, originalSlot})) fail('preview ownership or original value changed');
    const result = write(state.editor, state.dsp, state.blockName, state.parameter,
      macBindingEncode(state.valueType, state.originalSlot), MAC_WRITE_FLAGS.single);
    if (result < 0) fail(`restore was rejected (${result})`);
    // As on Windows: the edit was accepted, not yet completed. The caller polls read() before releasing 128.
    return true;
  }
  function release(binding) {
    if (binding) { binding.valid = false; bindings.delete(binding); }
  }
  function peekSlot(editor, dsp, blockName) {
    // The capture slot of any NAM block, read from the edit buffer. Read-only; null when it is not a NAM block or
    // cannot be read.
    try {
      if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName)) return null;
      const state = {editor, dsp, blockName};
      const model = parameter(state, '@model');
      if (model.type !== T.string || !engines.has(model.value)) return null;
      const value = parameter(state, 'Index');
      return macSlotKind(value) && Number.isInteger(value.value) && value.value >= 1 &&
        value.value <= 128 ? value.value : null;
    } catch (_) { return null; }
  }
  function peekModel(editor, dsp, blockName) {
    // Any block's model symbol and Index (an IR block's slot). Read-only; null when unreadable.
    try {
      if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName)) return null;
      const state = {editor, dsp, blockName};
      const model = parameter(state, '@model');
      if (model.type !== T.string || typeof model.value !== 'string') return null;
      let index = null;
      try {
        const value = parameter(state, 'Index');
        if (macSlotKind(value) && Number.isInteger(value.value)) index = value.value;
      } catch (_) { index = null; }
      return {model: model.value, index};
    } catch (_) { return null; }
  }
  // (cab\d: a dual cab's second cab, Cab B, a group of its own named by the block's "@cab"; #86)
  const placePattern = /^(?:block\d{1,2}|cab\d{1,2}|input[AB]|output[AB]|split|join)$/, keyPattern = /^@?[A-Za-z0-9_ ]{1,48}$/;
  function peekValue(editor, dsp, blockName, key) {
    try {
      if (!editorReady(editor) || ![0, 1].includes(dsp) || !placePattern.test(blockName) || !keyPattern.test(key)) return undefined;
      return parameter({editor, dsp, blockName}, key).value;
    } catch (_) { return undefined; }
  }
  const groupPattern = /^(?:global|snapshot[0-7])$/;
  function peekGlobal(editor, group, key) {
    try {
      if (!editorReady(editor) || !groupPattern.test(group) || !keyPattern.test(key)) return undefined;
      return parameter({editor, dsp: -1, blockName: group}, key).value;
    } catch (_) { return undefined; }
  }
  const treePattern = /^(?:controller|footswitch|snapshot[0-7])$/, pathPattern = /^[A-Za-z0-9_ .@+-]{1,120}$/;
  function peekTree(editor, group, key) {
    try {
      if (!editorReady(editor) || !treePattern.test(group) || !pathPattern.test(key)) return undefined;
      return parameter({editor, dsp: -1, blockName: group}, key).value;
    } catch (error) {
      const kind = /unsupported native parameter type (\d+)/.exec(String(error.message));
      return kind ? {unsupportedType: Number(kind[1])} : undefined;
    }
  }
  const IR_MODEL = /^HD2_ImpulseResponse\d{3,4}[A-Za-z]*$/;
  // The last fresh block's Index that read right only the second time (setIndex), for the caller's trace (lastReread),
  // as target_binding.js: taken once.
  let indexReread = null;
  function lastReread() { const found = indexReread; indexReread = null; return found; }
  function settle(ms) { if (typeof Thread !== 'undefined' && Thread.sleep) Thread.sleep(ms / 1000); }
  function setIndex(editor, dsp, blockName, slot, flags = MAC_WRITE_FLAGS.single, fresh = false) {
    // A NAM (or IR, or NAM A2 Full) block's slot, one undo step (flags 0: inside a step the caller opened), keeping the
    // stored tag. fresh: a block just added, whose Index may read as another kind at first: read once more after a
    // short pause (target_binding.js's), the kinds read in the error.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) ||
        !Number.isInteger(slot) || slot < 1 || slot > anyLast) fail('unsupported block or slot');
    onMain();
    const state = {editor, dsp, blockName};
    const model = parameter(state, '@model');
    if (model.type !== T.string || (!(engines.has(model.value) || IR_MODEL.test(model.value)) && model.value !== FULL_MODEL)) {
      fail('not a NAM or IR block');
    }
    if (slot > lastSlot(model.value)) fail('unsupported block or slot');
    const slotValue = () => { try { return parameter(state, 'Index'); } catch (error) { if (!fresh) throw error; return {error}; } };
    const said = read => read.error ? String(read.error.message).replace(/^NAM target binding: /, '') : read.type;
    const plain = read => [T.int, T.uint, T.float].includes(read.type), readable = read => !read.error && macSlotKind(read);
    let current = slotValue(), first = null;
    if (fresh) indexReread = null;
    if (fresh && !plain(current)) { first = current; settle(50); current = slotValue(); }
    if (!readable(current)) fail(`unexpected slot value${fresh ? ` (type ${first ? said(first) + ', then ' : ''}${said(current)})` : ''}`);
    if (first) indexReread = {block: blockName, first: said(first), then: current.type};
    const result = write(editor, dsp, blockName, 'Index', macBindingEncode(macWriteKind(current.type), slot),
      flags === 0 ? 0 : MAC_WRITE_FLAGS.single);
    if (result < 0) fail(`write was rejected (${result})`);
    return true;
  }
  // --- Slice 3-3a: values, snapshots, the controller / footswitch tree, undo / redo (target_binding.js's) ---
  // An editor entry called through its vtable, after checking the slot holds the named function (Windows' editorEntry).
  function editorEntry(editor, name, what) {
    const entry = editor.readPointer().add(L.editor[name]).readPointer();
    if (!entry.equals(at(S[name]))) fail(`unexpected editor ${what} entry`);
    return entry;
  }
  // One write of a Variant built by fill(variant) (a number or switch) or of a string (text): the Variant's own memory
  // is this script's; a string's L6String is ended with endString, never ~L6Variant.
  function writeOne(editor, dsp, group, key, type, value, flags) {
    let groupName = null, keyName = null, text = null;
    try {
      groupName = string(group); keyName = string(key);
      let variant;
      if (type === T.string) { text = string(value); variant = text.variant; }
      else {
        variant = emptyVariant();
        variant.writeU32(type);
        const at = variant.add(L.variant.value);
        if (type === T.float) at.writeFloat(value);
        else if (type === T.bool) at.writeU8(value ? 1 : 0);
        else if (type === T.int) at.writeS32(Math.round(value));
        else at.writeU32(Math.max(0, Math.round(value)));
      }
      return writeValue(editor, dsp, groupName.variant, keyName.variant, variant, flags >>> 0);
    } finally {
      endString(text);
      endString(keyName);
      endString(groupName);
    }
  }
  function recallSnapshot(editor, index) {
    // "@current_snapshot" of "global", one write with the single-change flag, in the kind HX Edit keeps it (1, 4, 5,
    // 6 / 7: its low half). Nothing is saved.
    if (!editorReady(editor) || !Number.isInteger(index) || index < 0 || index > 7) fail('unsupported snapshot');
    onMain();
    const current = parameter({editor, dsp: -1, blockName: 'global'}, '@current_snapshot');
    if (![T.small, T.int, T.uint, T.int64, T.uint64].includes(current.type)) fail('unexpected snapshot value');
    const result = writeOne(editor, -1, 'global', '@current_snapshot', current.type, index, MAC_WRITE_FLAGS.single);
    if (result < 0) fail(`snapshot recall was rejected (${result})`);
    return true;
  }
  const writePattern = /^(?:controller|footswitch)$/;
  function writeTree(editor, group, key, value, kind) {
    // The Bypass / Controller Assign tab's values: dsp -1, flags 0, the kind HX Edit already has there (macTreeType).
    if (!editorReady(editor) || !writePattern.test(group) || !pathPattern.test(key) ||
        !['enum', 'float', 'bool', 'text'].includes(kind)) fail('unsupported tree value');
    onMain();
    let stored = null;
    if (kind !== 'enum') {
      try { stored = parameter({editor, dsp: -1, blockName: group}, key).type; } catch (_) { stored = null; }
    }
    const type = macTreeType(kind, stored);
    if (type === T.string && (typeof value !== 'string' || value.length > 32)) fail('unsupported text');
    if (type === T.float && !Number.isFinite(value)) fail('unsupported number');
    if ([T.small, T.int, T.uint].includes(type) && !Number.isInteger(value)) fail('unsupported whole number');
    const result = writeOne(editor, -1, group, key, type, type === T.small ? value & 0xff : value, 0);
    if (result < 0) fail(`HX Edit refused to change ${key} (${result})`);
    return true;
  }
  const fixedKeys = new Set(['@model', '@position', '@path', '@type', '@stereo']);
  function storedType(editor, dsp, blockName, key, value) {
    const current = parameter({editor, dsp, blockName}, key), type = macStoredType(current.type, value, current.value);
    if (type === null) fail('value does not fit the stored type');
    return type;
  }
  function setValue(editor, dsp, blockName, key, value, phase) {
    // A block's value as HX Edit's own parameter view writes it; a drag is begin / move… / end (one undo step);
    // 'refresh' only redraws HX Edit's views (not kept for undo). Never a model, a place or a name.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !placePattern.test(blockName) || !keyPattern.test(key) ||
        fixedKeys.has(key) || !Object.hasOwn(MAC_WRITE_FLAGS, phase)) fail('unsupported value write');
    onMain();
    const type = storedType(editor, dsp, blockName, key, value);
    const result = writeOne(editor, dsp, blockName, key, type, value, MAC_WRITE_FLAGS[phase]);
    if (result < 0) fail(`write was rejected (${result})`);
    return true;
  }
  function setValues(editor, dsp, blockName, values) {
    // Several knobs of one block as ONE undo step (beginCompoundOperation / endCompoundOperation with the outcome,
    // the writes inside with flags 0), then each once more with the refresh flag. Nothing written when one does not
    // fit its stored type. Never a model, a place, a name or the slot (Index). Returns the keys written.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || !values ||
        typeof values !== 'object') fail('unsupported values write');
    const keys = Object.keys(values);
    if (keys.length > 32 || keys.some(key => !keyPattern.test(key) || fixedKeys.has(key) || key === 'Index')) {
      fail('unsupported values write');
    }
    if (!keys.length) return [];
    onMain();
    const types = Object.fromEntries(keys.map(key => [key, storedType(editor, dsp, blockName, key, values[key])]));
    const open = new NativeFunction(editorEntry(editor, 'begin', 'undo-open'), 'int', ['pointer', 'uint']);
    const close = new NativeFunction(editorEntry(editor, 'end', 'undo-close'), 'int', ['pointer', 'int']);
    let result = 0;
    open(editor, MAC_WRITE_FLAGS.single);
    try {
      for (const key of keys) {
        result = writeOne(editor, dsp, blockName, key, types[key], values[key], 0);
        if (result < 0) break;
      }
    } finally {
      close(editor, result);
    }
    if (result < 0) fail(`writing the knobs was rejected (${result})`);
    for (const key of keys) writeOne(editor, dsp, blockName, key, types[key], values[key], MAC_WRITE_FLAGS.refresh);
    return keys;
  }
  function renameSnapshot(editor, index, name) {
    // "snapshot<n>" "@name": one undo step, then a refresh, then read back. The Floor's limit: 10 printable characters.
    if (!editorReady(editor) || !Number.isInteger(index) || index < 0 || index > 7 || typeof name !== 'string' ||
        !/^[\x20-\x7e]{1,10}$/.test(name)) fail('unsupported snapshot name');
    onMain();
    const group = 'snapshot' + index;
    const before = parameter({editor, dsp: -1, blockName: group}, '@name');
    if (before.type !== T.string) fail('unexpected snapshot name');
    if (before.value === name) return true;
    for (const flags of [MAC_WRITE_FLAGS.single, MAC_WRITE_FLAGS.refresh]) {
      const result = writeOne(editor, -1, group, '@name', T.string, name, flags);
      if (result < 0) fail(`HX Edit refused the snapshot's name (${result})`);
    }
    const after = parameter({editor, dsp: -1, blockName: group}, '@name');
    if (after.type !== T.string || after.value !== name) fail('the snapshot kept its old name');
    return true;
  }
  // The Workbench's colour list on a snapshot's button (target_binding.js setSnapshotColor): "snapshot<n>" "@ledcolor",
  // an unsigned whole number (5), the colour's place in HX Edit's list (0 Auto, 1 White ... 10 Pink, 11 Off). Written as
  // renameSnapshot writes a name: one undo step, then a refresh, then read back. Only a colour that is there now is replaced.
  const SNAPSHOT_COLORS = 12;
  function setSnapshotColor(editor, index, color) {
    if (!editorReady(editor) || !Number.isInteger(index) || index < 0 || index > 7 || !Number.isInteger(color) ||
        color < 0 || color >= SNAPSHOT_COLORS) fail('unsupported snapshot colour');
    onMain();
    const group = 'snapshot' + index, kinds = [T.small, T.int, T.uint, T.int64, T.uint64];
    const before = parameter({editor, dsp: -1, blockName: group}, '@ledcolor');
    if (!kinds.includes(before.type) || !Number.isInteger(before.value) || before.value < 0 ||
        before.value >= SNAPSHOT_COLORS) fail('unexpected snapshot colour');
    if (before.value === color) return true;
    for (const flags of [MAC_WRITE_FLAGS.single, MAC_WRITE_FLAGS.refresh]) {
      const result = writeOne(editor, -1, group, '@ledcolor', T.uint, color, flags);
      if (result < 0) fail(`HX Edit refused the snapshot's colour (${result})`);
    }
    const after = parameter({editor, dsp: -1, blockName: group}, '@ledcolor');
    if (!kinds.includes(after.type) || after.value !== color) fail('the snapshot kept its old colour');
    return true;
  }
  function undo(editor) {
    // HX Edit's own Undo (undoEditBuffer → L6EdLib_UndoMgr::doUndo): <0 refused.
    if (!editorReady(editor)) fail('no editor');
    onMain();
    const result = new NativeFunction(editorEntry(editor, 'undo', 'undo'), 'int', ['pointer'])(editor);
    if (result < 0) fail(`undo was refused (${result})`);
    return true;
  }
  function redo(editor) {
    if (!editorReady(editor)) fail('no editor');
    onMain();
    const result = new NativeFunction(editorEntry(editor, 'redo', 'redo'), 'int', ['pointer'])(editor);
    if (result < 0) fail(`redo was refused (${result})`);
    return true;
  }
  function undoOperation(editor, redoSide) {
    // getCurrentUndoRedoOperation(bool): the record at the undo position, its "operation" as an int (Windows: a
    // record pointer). 0: nothing (hypothesis, Floor-checked against the Edit menu). null without an editor.
    if (!editorReady(editor)) return null;
    try {
      const entry = new NativeFunction(editorEntry(editor, 'operation', 'can-undo-redo'), 'int', ['pointer', 'bool']);
      return entry(editor, redoSide ? 1 : 0) !== 0;
    } catch (_) { return null; }
  }
  function canUndo(editor) { return undoOperation(editor, false); }
  function canRedo(editor) { return undoOperation(editor, true); }
  // --- Slice 3-3b: the chain edits (target_binding.js's), through the editor's move / add / remove / copy / paste /
  // can-paste (vtable +0x148..+0x198, docs/MAC-PLAN.md has the mapping). A cell is {5, (lane << 16) | place}, as HX
  // Edit's own chain drop builds it; "split" / "join" read only the place. Flags 0x80000000: one undo step; 0 inside a
  // step opened with beginCompoundOperation and closed with the outcome. ---
  const entries = {
    move: editor => new NativeFunction(editorEntry(editor, 'move', 'move-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint']),
    add: editor => new NativeFunction(editorEntry(editor, 'add', 'add-block'), 'int', ['pointer', 'int', 'pointer', 'pointer', 'uint']),
    remove: editor => new NativeFunction(editorEntry(editor, 'remove', 'remove-block'), 'int', ['pointer', 'int', 'pointer', 'uint']),
    copy: editor => new NativeFunction(editorEntry(editor, 'copy', 'copy-block'), 'int', ['pointer', 'uint', 'int', 'pointer']),
    paste: editor => new NativeFunction(editorEntry(editor, 'paste', 'paste'), 'int', ['pointer', 'uint', 'int', 'pointer', 'uint']),
    canPaste: editor => new NativeFunction(editorEntry(editor, 'canPaste', 'can-paste'), 'int', ['pointer', 'uint', 'int', 'pointer', 'uint']),
    open: editor => new NativeFunction(editorEntry(editor, 'begin', 'undo-open'), 'int', ['pointer', 'uint']),
    close: editor => new NativeFunction(editorEntry(editor, 'end', 'undo-close'), 'int', ['pointer', 'int']),
  };
  let operatorNew = null;
  function heldString(text) {
    // The add's item: a string Variant whose L6String is HX Edit's to delete (operator new, as HX Edit's OnDrop makes
    // one). Ended with ~L6Variant, which deletes whatever the add left in it (the new item's name, or "").
    operatorNew = operatorNew || new NativeFunction(Module.getGlobalExportByName('_Znwm'), 'pointer', ['size_t']);
    const object = operatorNew(L.string.size);
    object.writePointer(stringTable);
    object.add(L.string.rep).writePointer(NULL);
    assignString(object, Memory.allocUtf8String(text));
    const variant = emptyVariant();
    variant.writeU32(T.string);
    variant.add(L.variant.value).writePointer(object);
    return variant;
  }
  function cell(value) {
    const variant = emptyVariant();
    variant.writeU32(T.uint);
    variant.add(L.variant.value).writeU32(value >>> 0);
    return variant;
  }
  const cellOf = (row, col) => ((row << 16) | col) >>> 0;
  function addItem(editor, dsp, symbol, place, flags) {
    const add = entries.add(editor);
    const item = heldString(symbol);
    try { return add(editor, dsp, item, cell(place), flags >>> 0); }
    finally { destroyVariant(item); }
  }
  function named(editor, run) {
    // run(variant) with a string Variant of this script's (const for HX Edit), ended afterwards
    return made => { let name = null; try { name = string(made); return run(name.variant); } finally { endString(name); } };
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
  const symbolPattern = /^[A-Za-z0-9_]{3,64}$/;
  const SPLIT_MODELS = ['HD2_AppDSPFlowSplitY', 'HD2_AppDSPFlowSplitAB', 'HD2_AppDSPFlowSplitXOver', 'HD2_AppDSPFlowSplitDyn'];
  // An Amp+Cab row is the amp's own symbol with one more flag, as HX Edit's picker sends it
  // (HXModelSelectViewController::handleUIModelChange: 0x200 for a side with the current cabs, 0x100 the legacy ones, on
  // the same two writes; loadModel / addBlock read flags & 0xf00; docs/MAC-PLAN.md 3-3c). withCab asks for the current
  // cabs, as Windows' does.
  const modelFlags = (withCab, picked = 0) => (MAC_WRITE_FLAGS.single | (withCab ? MAC_WRITE_FLAGS.ampCab : picked)) >>> 0;
  const pickedOk = picked => picked === 0 || MAC_PICKER_FLAGS.includes(picked);
  function setModel(editor, dsp, blockName, symbol, withCab = false, picked = 0) {
    // What HX Edit's block picker does for a model row: "@model" written, one undo step; HX Edit fills the defaults.
    // (picked: the picker's flag for the tile's folder, MAC_PICKER_FLAGS; never with a cab or on the split)
    // (a cab group, Cab B of a dual cab: its own "@model", flags 0 and no cab, as HX Edit's picker writes it; #86)
    const split = blockName === 'split' && SPLIT_MODELS.includes(symbol), cabB = /^cab\d{1,2}$/.test(blockName);
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !(split || cabB || /^block\d{1,2}$/.test(blockName)) || !symbolPattern.test(symbol) ||
        (withCab && (split || cabB)) || !pickedOk(picked) || (picked && (withCab || split || cabB))) {
      fail('unsupported block or model');
    }
    onMain();
    const result = writeOne(editor, dsp, blockName, '@model', T.string, symbol, modelFlags(withCab, picked));
    if (result < 0) fail(`model change was rejected (${result})`);
    return true;
  }
  function setModelCapture(editor, dsp, blockName, symbol, slot, keep = null) {
    // A block to another NAM engine with its capture as ONE undo step: the model, then the slot, flags 0 inside it.
    // keep (slice 9-3, target_binding.js's: the Workbench's Version row): the block's own values before the switch ({key:
    // number | boolean}, never a model, a place or the slot); each one the new model has too, of the same kind, whose
    // default differs, is written back inside the same step, then once more with the refresh flag alone for HX Edit's own
    // views. Returns the keys written back (true without keep). The NAM A2 Full too, for a Version switch only.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) ||
        !(engines.has(symbol) || (keep && symbol === FULL_MODEL)) ||
        !Number.isInteger(slot) || slot < 1 || slot > lastSlot(symbol)) fail('unsupported block, engine or slot');
    onMain();
    const kept = keep && typeof keep === 'object' ? Object.keys(keep).filter(key => keyPattern.test(key) && !fixedKeys.has(key) &&
      key !== 'Index').slice(0, 32) : [];
    const back = {};
    const open = entries.open(editor), close = entries.close(editor);
    let result = -1;
    open(editor, MAC_WRITE_FLAGS.single);
    try {
      result = writeOne(editor, dsp, blockName, '@model', T.string, symbol, 0);
      // (a slot refused after the model: the step is closed with the model's outcome, so one Undo puts the old back)
      if (result >= 0) setIndex(editor, dsp, blockName, slot, 0);
      // (a knob that does not fit, or that HX Edit refuses, stays on the new model's default: it never fails the switch)
      for (const name of result >= 0 ? kept : []) {
        let now;
        try { now = parameter({editor, dsp, blockName}, name); } catch (_) { continue; }
        const type = macStoredType(now.type, keep[name], now.value);
        if (type === null || now.value === keep[name]) continue;
        if (writeOne(editor, dsp, blockName, name, type, keep[name], 0) >= 0) back[name] = type;
      }
    } finally {
      close(editor, result);
    }
    if (result < 0) fail(`model change was rejected (${result})`);
    for (const name of Object.keys(back)) {
      try { writeOne(editor, dsp, blockName, name, back[name], keep[name], MAC_WRITE_FLAGS.refresh); } catch (_) { /* its views only */ }
    }
    return keep ? Object.keys(back) : true;
  }
  function addModel(editor, dsp, row, col, symbol, withCab = false, picked = 0) {
    // A block on an empty cell, as the block picker adds one: one undo step (an amp with its cab: withCab, as setModel;
    // picked: the picker's flag for the tile's folder, as HX Edit's own picker adds it: a Stereo tile's stereo block).
    if (!editorReady(editor) || ![0, 1].includes(dsp) || ![0, 1].includes(row) || !Number.isInteger(col) ||
        col < 0 || col > 15 || !symbolPattern.test(symbol) || !pickedOk(picked) || (picked && withCab)) fail('unsupported cell or model');
    onMain();
    const result = addItem(editor, dsp, symbol, cellOf(row, col), modelFlags(withCab, picked));
    if (result < 0) fail(`adding the block was rejected (${result})`);
    return true;
  }
  function addCapture(editor, dsp, row, col, symbol, slot) {
    // A NAM (or IR) block with its slot, or a NAM A2 Full with its Model, on an empty cell as ONE undo step. Returns the
    // new block's name, or null when it could not be found at once (the block is added; the caller sets the slot
    // later). A slot refused after the add: the step is still closed with the add's own result (one Undo removes the
    // block) and the error says the block was added, as target_binding.js.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || ![0, 1].includes(row) || !Number.isInteger(col) || col < 0 || col > 15 ||
        (!(engines.has(symbol) || IR_MODEL.test(symbol)) && symbol !== FULL_MODEL) || !Number.isInteger(slot) || slot < 1 ||
        slot > lastSlot(symbol)) fail('unsupported cell, engine or slot');
    onMain();
    const open = entries.open(editor), close = entries.close(editor);
    entries.add(editor);
    let made = null, result = -1, unset = null;
    const before = blockCells(editor, dsp).map(b => b.name);
    open(editor, MAC_WRITE_FLAGS.single);
    try {
      result = addItem(editor, dsp, symbol, cellOf(row, col), 0);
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
    return made ? made.name : null;
  }
  function insertBlock(editor, dsp, moves, row, col, symbol, slot = null) {
    // A block put BETWEEN two blocks of a path as ONE undo step: the blocks after the place moved (moves, in order,
    // flags 0), the new block added on the place, and for a capture its slot. null, nothing changed, when the moves
    // and the place do not add up against the edit buffer; else the new block's name ('' when not found at once). A
    // refused add or move (-8611: no room): the blocks already moved go back, in the reverse order, inside the step
    // (closed with a refusal, HX Edit keeps no step and puts nothing back: endCompoundOperation, docs/MAC-PLAN.md).
    const capture = slot !== null;
    if (!editorReady(editor) || ![0, 1].includes(dsp) || ![0, 1].includes(row) || !Number.isInteger(col) || col < 0 || col > 15 ||
        !Array.isArray(moves) || moves.length > 16 || !symbolPattern.test(symbol) ||
        (capture && (!(engines.has(symbol) || IR_MODEL.test(symbol)) || !Number.isInteger(slot) || slot < 1 || slot > 127))) {
      fail('unsupported insert');
    }
    onMain();
    const at = new Map(blockCells(editor, dsp).map(b => [b.name, {path: b.path, position: b.position}]));
    const origin = new Map(at);
    const taken = (path, position, except) => [...at].some(([name, c]) => name !== except && c.path === path && c.position === position);
    for (const move of moves) {
      if (!move || !/^block\d{1,2}$/.test(move.name) || !at.has(move.name) || ![0, 1].includes(move.row) ||
          !Number.isInteger(move.col) || move.col < 0 || move.col > 15 || taken(move.row, move.col, move.name)) return null;
      at.set(move.name, {path: move.row, position: move.col});
    }
    if (taken(row, col)) return null;
    const move = entries.move(editor), open = entries.open(editor), close = entries.close(editor);
    entries.add(editor);
    const before = [...at.keys()];
    let made = null, result = 0;
    const moved = [];
    const moveTo = (blockName, path, position) => named(editor, name => move(editor, dsp, name, cell(cellOf(path, position)), 0))(blockName);
    open(editor, MAC_WRITE_FLAGS.single);
    try {
      for (const step of moves) {
        result = moveTo(step.name, step.row, step.col);
        if (result < 0) break;
        moved.push(step.name);
      }
      if (result >= 0) {
        result = addItem(editor, dsp, symbol, cellOf(row, col), 0);
        if (result >= 0) {
          made = blockCells(editor, dsp).find(b => !before.includes(b.name) && b.path === row && b.position === col) || null;
          if (made && capture) setIndex(editor, dsp, made.name, slot, 0);
        }
      }
      if (result < 0) {
        for (const name of moved.reverse()) moveTo(name, origin.get(name).path, origin.get(name).position);
      }
    } finally {
      close(editor, result);
    }
    if (result < 0) fail(`the insert was rejected (${result})`);
    return made ? made.name : '';
  }
  function removeBlock(editor, dsp, blockName) {
    // A block of the chain removed as the block picker's "None" removes it: one undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName)) fail('unsupported block');
    onMain();
    const remove = entries.remove(editor);
    const result = named(editor, name => remove(editor, dsp, name, MAC_WRITE_FLAGS.single))(blockName);
    if (result < 0) fail(`removing the block was rejected (${result})`);
    return true;
  }
  function moveBlock(editor, dsp, blockName, row, col) {
    // A block moved as the chain's drag moves it: one undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) || ![0, 1].includes(row) ||
        !Number.isInteger(col) || col < 0 || col > 7) fail('unsupported block or place');
    onMain();
    const move = entries.move(editor);
    const result = named(editor, name => move(editor, dsp, name, cell(cellOf(row, col)), MAC_WRITE_FLAGS.single))(blockName);
    if (result < 0) fail(`moving the block was rejected (${result})`);
    return true;
  }
  function removeNode(editor, dsp, which) {
    // Lane B's own input or output in place of the split or the mixer (HX Edit's "Create Input" / "Create Output"):
    // remove on "split" / "join" (removeSplit / removeJoin), one undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which)) fail('unsupported routing item');
    onMain();
    const remove = entries.remove(editor);
    const result = named(editor, name => remove(editor, dsp, name, MAC_WRITE_FLAGS.single))(which);
    if (result < 0) fail(`HX Edit refused to change lane B's routing (${result})`);
    return true;
  }
  function restoreNode(editor, dsp, which) {
    // The split or the mixer back (HX Edit's "Restore Split" / "Restore Merge"): an add of "split" at place 0 or
    // "join" at place 8 of lane A (addSplit / addJoin), one undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which)) fail('unsupported routing item');
    onMain();
    const result = addItem(editor, dsp, which, which === 'split' ? 0 : 8, MAC_WRITE_FLAGS.single);
    if (result < 0) fail(`HX Edit refused to put the ${which === 'join' ? 'mixer' : 'split'} back (${result})`);
    return true;
  }
  function selectNode(editor, dsp, which) {
    // The split or the mixer selected in HX Edit: "@cursor_dsp" (its own kind) then "@cursor_group" of "global",
    // flags 0 (no undo step). Nothing of the preset changes.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which)) fail('unsupported split or mixer');
    onMain();
    const current = parameter({editor, dsp: -1, blockName: 'global'}, '@cursor_dsp');
    if (![T.int, T.uint].includes(current.type)) fail('unexpected cursor value');
    let result = writeOne(editor, -1, 'global', '@cursor_dsp', current.type, dsp, 0);
    if (result < 0) fail(`selecting the path was rejected (${result})`);
    result = writeOne(editor, -1, 'global', '@cursor_group', T.string, which, 0);
    if (result < 0) fail(`selecting the ${which === 'join' ? 'mixer' : 'split'} was rejected (${result})`);
    return true;
  }
  function selectBlock(editor, dsp, which) {
    // A block selected without a click on HX Edit's chain, as selectNode selects a split or a mixer: "@cursor_dsp" (its
    // own kind) then "@cursor_group" of "global", flags 0 (no undo step). For a click that selected nothing: after a
    // start on an empty preset HX Edit's chain does not take the posted click on the first block added (2026-12-29).
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(which)) fail('unsupported block');
    onMain();
    const current = parameter({editor, dsp: -1, blockName: 'global'}, '@cursor_dsp');
    if (![T.int, T.uint].includes(current.type)) fail('unexpected cursor value');
    let result = writeOne(editor, -1, 'global', '@cursor_dsp', current.type, dsp, 0);
    if (result < 0) fail(`selecting the path was rejected (${result})`);
    result = writeOne(editor, -1, 'global', '@cursor_group', T.string, which, 0);
    if (result < 0) fail(`selecting the block was rejected (${result})`);
    return true;
  }
  function moveSplit(editor, dsp, which, gap) {
    // The split or the mixer to another gap of lane A (0 = before place 1, 8 = after place 8): the move entry on
    // "split" / "join" (moveSplit / moveJoin read the cell's place), one undo step.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !['split', 'join'].includes(which) || !Number.isInteger(gap) ||
        gap < 0 || gap > 8) fail('unsupported split, mixer or gap');
    onMain();
    const move = entries.move(editor);
    const result = named(editor, name => move(editor, dsp, name, cell(gap), MAC_WRITE_FLAGS.single))(which);
    if (result < 0) fail(`moving the ${which === 'join' ? 'mixer' : 'split'} was rejected (${result})`);
    return true;
  }
  function moveAcross(editor, fromDsp, blockName, toDsp, row, col) {
    // A block to an empty place of the other path as HX Edit's drag between the paths does it: copied to the drag's
    // store (2), pasted on the other path with 0x100 (the block taken from its own path), removed from its own only if
    // still there; the paste and the removal one undo step. Lane B of a path with only lane A: pasted on lane A's
    // first free place (its own place first) and {down, dsp, from, lane, place} returned for the caller to move down.
    if (!editorReady(editor) || ![0, 1].includes(fromDsp) || ![0, 1].includes(toDsp) || fromDsp === toDsp ||
        !/^block\d{1,2}$/.test(blockName) || ![0, 1].includes(row) || !Number.isInteger(col) || col < 0 || col > 7) fail('unsupported block or place');
    onMain();
    const copy = entries.copy(editor), canPaste = entries.canPaste(editor), paste = entries.paste(editor);
    const remove = entries.remove(editor), open = entries.open(editor), close = entries.close(editor);
    let name = null;
    try {
      name = string(blockName);
      const target = cell(cellOf(row, col));
      let result = copy(editor, 2, fromDsp, name.variant);
      if (result < 0) fail(`copying the block was rejected (${result})`);
      let via = null;
      result = canPaste(editor, 2, toDsp, target, 0);
      if (result < 0 && row === 1) {
        const taken = blockCells(editor, toDsp).map(b => b.path + ':' + b.position);
        for (const place of [col, 0, 1, 2, 3, 4, 5, 6, 7]) {
          if (taken.includes('0:' + place)) continue;
          target.add(L.variant.value).writeU32(place >>> 0);
          if (canPaste(editor, 2, toDsp, target, 0) >= 0) { via = place; result = 0; break; }
        }
      }
      if (result < 0) fail(`the other path refused the block (${result})`);
      const model = peekModel(editor, fromDsp, blockName), before = via === null ? [] : blockCells(editor, toDsp).map(b => b.name);
      open(editor, MAC_WRITE_FLAGS.single);
      try {
        result = paste(editor, 2, toDsp, target, 0x100);
        const left = result >= 0 ? peekModel(editor, fromDsp, blockName) : null;
        if (left && model && left.model === model.model) result = remove(editor, fromDsp, name.variant, 0);
      } finally {
        close(editor, result);
      }
      if (result < 0) fail(`moving the block to the other path was rejected (${result})`);
      if (via !== null) {
        const made = blockCells(editor, toDsp).find(b => !before.includes(b.name) && b.path === 0 && b.position === via);
        if (!made) fail('the block reached the other path but could not be found there');
        return {down: made.name, dsp: toDsp, from: via, lane: 1, place: col};
      }
    } finally {
      endString(name);
    }
    return true;
  }
  // --- Slice 4-4: Level presets' reads, writes and save (level_view.js, through tone_macos.js toneLevelNative) ---
  // The groups Level reads and writes: the preset's globals and snapshots, the controller tree, a path's inputs and
  // outputs (dsp -1 for the first three, 0 / 1 for the others).
  const levelGroup = /^(?:global|snapshot[0-7]|controller|input[AB]|output[AB])$/;
  function levelPlace(editor, dsp, group, key) {
    return editorReady(editor) && [-1, 0, 1].includes(dsp) && levelGroup.test(group) && pathPattern.test(key);
  }
  function editBufferRead(editor, dsp, group, key) {
    // {type, value}, or null when HX Edit refused it or the tag is not one the binding reads (as Windows' null)
    try {
      if (!levelPlace(editor, dsp, group, key)) return null;
      return macLevelRead(parameter({editor, dsp, blockName: group}, key));
    } catch (_) { return null; }
  }
  function editBufferWrite(editor, dsp, group, key, value, flags) {
    // setEditBufferParam with Level's flags (one undo step, or a drag's begin / move / end); < 0 when refused
    if (!levelPlace(editor, dsp, group, key)) fail('unsupported edit-buffer write');
    onMain();
    const written = macLevelValue(value);
    return writeOne(editor, dsp, group, key, written.type, written.value, flags);
  }
  function saveEditBufferTo(editor, uri) {
    // HelixEditorLibrarian::saveEditBufferTo(L6String const&): < 0 when refused (-0x1f42 without an edit buffer,
    // -0x1fa4 for an address it cannot parse: docs/MAC-PLAN.md, slice 4-4)
    if (!editorReady(editor) || typeof uri !== 'string' || !/^l6device:\/\/0x[0-9a-f]{8}:\/preset\/\d{1,2}\/\d{1,3}$/.test(uri)) {
      fail('unsupported save');
    }
    onMain();
    const save = new NativeFunction(at(S.save), 'int', ['pointer', 'pointer']);
    let text = null;
    try {
      text = string(uri);
      return save(editor, text.object);
    } finally { endString(text); }
  }
  // --- The look sync (upstream #67; docs/MAC-PLAN.md, "A look change marks the preset unsaved") ---
  function markChanged(editor) {
    // One EMPTY undo step, as Windows' (nothing written, so nothing reaches the Floor). HX Edit for Mac's Save and its
    // unsaved preset name do not follow the undo history but isEditBufferModified, which an empty step leaves alone: so
    // then the flag as well, as HX Edit's own Undo and Redo set it (a flag in HX Edit only). Returns the undo position
    // before and after; no step, no flag.
    if (!editorReady(editor)) fail('no editor');
    onMain();
    const at = () => editor.add(L.editor.undoIndex).readS32();
    const open = entries.open(editor), close = entries.close(editor);
    const modified = new NativeFunction(editorEntry(editor, 'modified', 'set-modified'), 'void', ['pointer', 'bool']);
    const before = at();
    open(editor, MAC_WRITE_FLAGS.single);
    close(editor, 0);
    const after = at();
    if (after !== before) modified(editor, 1);
    return [before, after];
  }
  function clearUndo(editor) {
    // The mark taken back by HX Edit's own undo clear, as a preset load runs it: every step forgotten, the position
    // kept, nothing sent to the Floor. The caller uses it only when the mark is the whole history (focusLookClear). The
    // modified flag stays: a block changed on the Floor meanwhile sets the same one.
    if (!editorReady(editor)) fail('no editor');
    onMain();
    new NativeFunction(at(S.clearUndo), 'void', ['pointer'])(editor);
    return true;
  }

  // The NAM A2 Full's rules (slice 8-3: target_binding.js's fullRefusal, the same rules and words as
  // focus_view.FocusView._full_refused) for the routes that change HX Edit's selected block here, not through the pages'
  // driver. Read-only: the chain as the edit buffer has it now (peekModel). Only on a copy with the NAM Full
  // (options.fullBlock, from the launcher); null on every other copy. at: {dsp: the path the block is on (or a new one
  // goes on), block: its name (null: a new block), to: the path it goes to (default dsp), becomes: the model it is
  // changed to (null: it keeps its own), remove}. The words, or null.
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
  function dropEngine(editor, blockName) {
    // The NAM A2 Full's engine off path 2 in HX Edit's buffer only, once the Full has left path 1 (target_binding.js's):
    // the Floor's route has already removed it, HX Edit's buffer keeps it. With flags 0, so it is no undo step of its
    // own: an Undo that brings the Full back does not bring this engine back from HX Edit (the Floor adds its own). Not
    // a request, so not checked against the rules.
    if (!editorReady(editor) || !/^block\d{1,2}$/.test(blockName)) fail('unsupported block');
    onMain();
    if ((peekModel(editor, 1, blockName) || {}).model !== FULL_ENGINE) fail('the block on path 2 is not the NAM Full engine');
    const remove = entries.remove(editor);
    const result = named(editor, name => remove(editor, 1, name, 0))(blockName);
    if (result < 0) fail(`dropping the engine was rejected (${result})`);
    return true;
  }
  return {capture, read, restore, release, peekSlot, peekModel, peekValue, peekGlobal, peekTree, writeTree, recallSnapshot,
    renameSnapshot, setValue, setValues, setIndex, setModel, setModelCapture, addModel, addCapture, lastReread, insertBlock,
    undo, redo, canRedo, canUndo, removeBlock, dropEngine, moveBlock, moveAcross, moveSplit, selectNode, selectBlock, removeNode,
    restoreNode, fullRefusal, fullBlock, markChanged, clearUndo, setSnapshotColor, editorReady, editBufferRead,
    editBufferWrite, saveEditBufferTo};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {MAC_BINDING_SYMBOLS, MAC_BINDING_LAYOUT, MAC_BINDING_TAGS, MAC_WRITE_FLAGS, macBindingDecode,
    macBindingEncode, macTreeType, macSlotKind, macWriteKind, macStoredType, macLevelValue, macLevelRead, installTargetBindingMac};
}
