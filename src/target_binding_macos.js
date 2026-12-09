'use strict';

// The typed EditBuffer binding on HX Edit 3.82 for Mac (arm64): target_binding.js's API, its entries named instead of
// addressed (Mac phase 3, slice 3-1; docs/MAC-PLAN.md has the mapping and its evidence). It addresses a DSP / block /
// parameter of the edit buffer, independently of the parameter widget shown. This slice: the reads (peekSlot,
// peekModel, peekValue, peekGlobal, peekTree), a block's slot (setIndex) and the preview binding (capture, read,
// restore, release). The other writes are slice 3-3.
//
// What differs from Windows, and why:
// - The editor's read and write are HelixEditorLibrarian::getEditBufferParam / setEditBufferParam (vtable +0x118 /
//   +0x108), with Windows' arguments, value tags and write flags (bit 31: one undo step; bit 30: refresh the views).
// - A string Variant is built as HX Edit builds one inline (tag 10, at +8 a 16-byte L6String assigned from C text),
//   its L6String kept in this script's memory and ended with ~L6String, never ~L6Variant (HX Edit only reads it).
// - The slider's own value (HXParamView::getParameterValue) returns through x8, which a NativeFunction cannot give:
//   capture takes the slot the Model control shows from its caller (config.slot, the view's nam.modelSlot()).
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
});
const MAC_BINDING_LAYOUT = Object.freeze({
  variant: {size: 0x10, value: 8},
  string: {size: 0x10, rep: 8, length: 4, text: 0x10},
  editor: {write: 0x108, read: 0x118},
  controller: {editor: 0x60, dsp: 0xf0, block: 0xf8},
  slider: {name: 0x180, global: 0x194},
});
const MAC_BINDING_TAGS = Object.freeze({small: 1, int: 4, uint: 5, int64: 6, uint64: 7, float: 8, empty: 9, string: 10,
  bool: 11});
const MAC_WRITE_FLAGS = Object.freeze({single: 0x80000000, refresh: 0x40000000});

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
      return [T.int, T.uint, T.float].includes(value.type) && Number.isInteger(value.value) && value.value >= 1 &&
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
        if ([T.int, T.uint, T.float].includes(value.type) && Number.isInteger(value.value)) index = value.value;
      } catch (_) { index = null; }
      return {model: model.value, index};
    } catch (_) { return null; }
  }
  const placePattern = /^(?:block\d{1,2}|input[AB]|output[AB]|split|join)$/, keyPattern = /^@?[A-Za-z0-9_ ]{1,48}$/;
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
  function setIndex(editor, dsp, blockName, slot, flags = MAC_WRITE_FLAGS.single) {
    // A NAM (or IR) block's slot, one undo step (flags 0: inside a step the caller opened), keeping the stored tag.
    if (!editorReady(editor) || ![0, 1].includes(dsp) || !/^block\d{1,2}$/.test(blockName) ||
        !Number.isInteger(slot) || slot < 1 || slot > 127) fail('unsupported block or slot');
    onMain();
    const state = {editor, dsp, blockName};
    const model = parameter(state, '@model');
    if (model.type !== T.string || !(engines.has(model.value) || IR_MODEL.test(model.value))) fail('not a NAM or IR block');
    const current = parameter(state, 'Index');
    if (![T.int, T.uint, T.float].includes(current.type)) fail('unexpected slot value');
    const result = write(editor, dsp, blockName, 'Index', macBindingEncode(current.type, slot),
      flags === 0 ? 0 : MAC_WRITE_FLAGS.single);
    if (result < 0) fail(`write was rejected (${result})`);
    return true;
  }
  return {capture, read, restore, release, peekSlot, peekModel, peekValue, peekGlobal, peekTree, setIndex};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {MAC_BINDING_SYMBOLS, MAC_BINDING_LAYOUT, MAC_BINDING_TAGS, MAC_WRITE_FLAGS, macBindingDecode,
    macBindingEncode, installTargetBindingMac};
}
