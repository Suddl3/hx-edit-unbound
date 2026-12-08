'use strict';

// What installToneMac asks of the NAM side, answered by the library view (nam_view.js) and the import gate
// (nam_import.js), in place of nam_macos.js's own object (docs/MAC-PLAN.md, slice 5e). The view imports through HX
// Edit's own import (importPreview: the gate hands the staged file to importIRs at the slot) and keeps no reservation:
// a slot is protected by being filled. release() ends the gate's TONE3000 import (as tone_view.js finishTransfer does),
// so the view's other work (the slot check, the NAM tab's Import) is not held up by a finished one.
function toneNamFromView(view) {
  return {
    modelSlot: () => view.modelSlot(),
    freeSlots: () => view.freeSlots(),
    // (a TONE3000 import still running: User IR 128 is not offered for another, as the view refuses it)
    importBusy: () => !!toneImport,
    importPreview: (file, slot, audition) => view.importPreview(file, slot, audition),
    // The gate's refusal of a TONE3000 import (it never reaches HX Edit), or ''.
    importError: transfer => transfer && typeof transfer.error === 'string' ? transfer.error : '',
    previewName: transfer => view.previewName(transfer),
    release(transfer) {
      if (!transfer || toneImport !== transfer) return;
      toneImport = null;
      if (namImportController.equals(transfer.controller)) namImportController = NULL;
    },
    previewSlotEmpty: transfer => view.previewSlotEmpty(transfer),
    clearPreview: transfer => view.clearPreview(transfer),
    playPreview: transfer => view.playPreview(transfer),
    stopPreview: () => view.stopPreview(),
    registerProfile: transfer => view.registerProfile(transfer),
    selectProfile: transfer => view.selectProfile(transfer),
    // The library page (slice 6-2): the NAM tab's ALL CAPTURES opens it; the slot check is told while a session and the
    // page are open, as tone_view.js tells it on Windows.
    setLibraryOpener: callback => view.setLibraryOpener(callback),
    libraryDockPanel: () => view.libraryDockPanel(),
    browserSession: value => view.setBrowserSessionActive?.(value),
    libraryBrowsing: value => view.setLibraryBrowsing?.(value),
    // Load / Use from the library page (slice 6-4), as tone_view.js installPermanent asks the view.
    verifiedCaptureSlot: (identity, ask) => view.verifiedCaptureSlot(identity, undefined, undefined, ask),
    shownCaptureSlots: identity => view.shownCaptureSlots(identity),
    setSlot: slot => view.setSlot(slot),
    inventoryBusy: () => view.inventoryBusy(),
    setWorkflowBusy: value => view.setWorkflowBusy(value),
    profileLabel: slot => view.profileLabel(slot),
    // The bound block's model (slice 2-1: NAM Pedal / Lite 16 / 14 blocks play no full capture), as tone_view.js
    // boundModel reads it on Windows: the preset tree as the editor holds it.
    presetTree: () => view.presetTree(),
    // User IR 128 before a preview and giving it back (slice 2-2), as tone_view.js audition and restoreOwnedPreview
    // ask the view: what a slot holds, whether the loaded preset uses it, the Clear; and the saved capture's own name.
    slotName: slot => view.slotName(slot),
    slotEmpty: slot => view.slotEmpty(slot),
    slotUse: slot => view.slotUse(slot),
    previewUse: transfer => view.previewUse(transfer),
    clearSlot: slot => view.clearSlot(slot),
    noteCapture: (slot, capture) => view.noteCapture(slot, capture),
    // Remove from Floor (slice 6-5), as tone_view.js floorRemove asks the view.
    slotHolder: slot => view.slotHolder(slot),
    slotUsers: slot => view.slotUsers(slot),
    clearSlotsChecked: slots => view.clearSlotsChecked(slots),
  };
}

// The pane's session, docked over HX Edit's parameter pane, as the .pyw's navigation mode opens it on Windows
// (toneView.openBrowser(window, {library, dockPanel})): a navigation session bound to the NAM block selected in HX
// Edit. ALL CAPTURES opens it on the library page (slice 6-2), the TONE3000 row in the model list on the catalog
// (slice 2-1). What to send: a pane already open is brought to that page; with no window or no room nothing opens and
// the trace says why.
function toneLibraryOpen(active, window, layout, session, library = true) {
  if (active) return {type: 'toneFocus', session: active.id, page: library ? 'library' : 'catalog'};
  const reason = library ? 'library-pane' : 'tone-pane';
  if (!window) return {type: 'toneTrace', reason, stage: 'no-window'};
  if (!layout || !layout.visible || layout.w < 60 || layout.h < 60) {
    return {type: 'toneTrace', reason, stage: 'no-panel', visible: !!layout?.visible,
      w: layout?.w ?? null, h: layout?.h ?? null};
  }
  return {type: 'toneStart', session, window, bounds: layout, navigation: true, library};
}

// What a session runs, from the library page or the TONE3000 catalog (one kind since slice 2-1, as on Windows):
// Preview (audition, end), Load on Floor and Use on Floor on the bound block (slice 6-4), Save of an audition, close,
// and Remove from Floor (slice 6-5). '' = allowed. The Plays on row (target) stays with the Workbench (phase 3).
const TONE_LIBRARY_ACTIONS = ['close', 'end', 'bind', 'audition', 'save', 'load', 'use', 'floorRemove'];
function toneLibraryCommand(action) {
  return TONE_LIBRARY_ACTIONS.includes(action) ? '' : 'Not on this Mac yet: the pane cannot do that here.';
}

// Which blocks a TONE3000 preview plays on (slice 2-1), as Windows' navigation mode refuses the others (tone_view.js
// run, then floorPreviewPlan): a NAM Pedal block plays pedal versions only, a NAM Lite 16 / 14 block lighter versions
// only, and a preview needs a block on a permanent slot (1–127) to give back. block: the bound block now, {model (its
// @model, null when unreadable: allowed, as on Windows), slot (the slot it plays; while our own preview plays, the one
// it had before)}. '' = go on.
const TONE_NAM_BLOCKS = {HD2_AmpNAMLite: 'NAM A2 Lite', HD2_AmpNAMPedal: 'NAM Pedal', HD2_AmpNAMLite16: 'NAM Lite 16',
  HD2_AmpNAMLite14: 'NAM Lite 14'};
function tonePreviewRefusal(block) {
  if (block.model === 'HD2_AmpNAMPedal') {
    return 'This is a NAM Pedal block: it plays pedal versions only. Pick a NAM A2 Lite block, or the Pedal version of this capture.';
  }
  if (block.model === 'HD2_AmpNAMLite16' || block.model === 'HD2_AmpNAMLite14') {
    return `This is a ${TONE_NAM_BLOCKS[block.model]} block: it plays lighter versions only. Pick a NAM A2 Lite block to hear a tone here.`;
  }
  if (block.slot === 128) {
    return 'This block is still on the preview slot (User IR 128). Pick a capture for it in the NAM tab first, then preview.';
  }
  if (!Number.isInteger(block.slot) || block.slot < 1 || block.slot > 127) {
    return 'Select an existing compatible NAM block using a permanent slot (1–127).';
  }
  return '';
}

// The session's block (slice 6-4), as tone_view.js autoBindSelected binds the selected NAM block on Windows.
// seen: the NAM block selected in HX Edit ({position, block, slot}) or null. A new block, or the same place after a
// preset change (valid false), is a new target: a new version, so a command meant for the old one is refused. Nothing
// changes while a preview plays or a command runs. True when the binding changed.
function toneLibraryBind(state, seen) {
  if (state.busy || state.trial) return false;
  if (!seen) {
    if (!state.bound) return false;
    Object.assign(state, {bound: false, valid: false, key: '', version: state.version + 1});
    return true;
  }
  const key = seen.position + '|' + seen.block;
  if (state.bound && state.valid && key === state.key) return false;
  Object.assign(state, {bound: true, valid: true, key, position: seen.position, block: seen.block,
    version: state.version + 1});
  return true;
}

function toneLibraryLabel(block, name, slot) {
  return `${block} · ${name || 'NAM'} · User IR ${slot}`;
}

// What TonePreview is told (tone_view.js publishTarget's toneTarget, in its words): bound turns the page's Preview,
// Load and Use on. No steering (choices, target, ask: the Workbench's Plays on row, phase 3).
function toneLibraryTarget(state) {
  const bound = !!state.bound, preview = !!state.trial;
  const slot = bound && Number.isInteger(state.blockSlot) ? state.blockSlot : null;
  return {type: 'toneTarget', session: state.id, version: state.version, bound,
    label: bound ? state.label || '' : '', selected: bound ? state.label || '' : '', canBind: bound,
    choices: [], target: null, ask: false, none: false, held: false,
    blockModel: bound && typeof state.blockModel === 'string' ? state.blockModel : null, blockSlot: slot,
    preview, quarantined: false, ends: state.ends || 0,
    text: !bound ? 'Select a NAM block to audition.' :
      preview ? 'Auditioning in User IR 128. Input and EQ stay with this block.' :
      slot === 128 ? 'This block is still on the preview slot (User IR 128). Pick a capture for it in the NAM tab, then preview.' :
      'Ready to audition on this NAM block.'};
}

// A library command checked against the bound block before anything runs: '' = go on.
function toneLibraryRequest(request, state) {
  if (!['audition', 'load', 'use'].includes(request.action)) return '';
  if (!state.bound) return 'Select a NAM block in HX Edit, then try again.';
  if (request.targetVersion !== state.version) return 'The selected NAM block changed. Select the capture again for the current block.';
  if (request.pedal === true || request.version !== undefined || request.model !== undefined) {
    return 'Versions do not play from this Mac yet: use the original capture.';
  }
  if (request.action === 'audition') return typeof request.file === 'string' && request.file ? '' : 'No capture file to preview.';
  return typeof request.identity === 'string' && /^[a-f0-9]{64}$/.test(request.identity) ? '' : 'Invalid library capture identity.';
}

// User IR 128 before a first preview (slice 2-2), as tone_view.js floorPreviewPlan and audition decide it with
// strictPreview: 128 is the preview slot and nothing else. slot: {busy (a TONE3000 import still running), empty, name
// (what 128 holds), own (a name this editor gave one of its previews: ownPreviews), allowed (the player said to replace
// it: request.replace === 128), use (slotUse: 'used' | 'unused' | 'unknown')}. 'use' = upload at once; 'clear' = clear
// 128 first. Anything else is asked about once (the error's replace: TonePreview's question), and nothing is replaced
// while a block or snapshot of the loaded preset plays it.
function toneSlot128Plan(slot) {
  if (slot.busy) throw new Error('Wait for the current NAM import to finish.');
  if (slot.empty) return 'use';
  if (!slot.own && !slot.allowed) {
    const error = new Error('Slot 128 is in use. Replace it to preview?' + (slot.name ? ` It holds ${slot.name}. HX Edit Unbound has no record of putting it there.` : ''));
    error.replace = [[128, String(slot.name || '')]];
    throw error;
  }
  if (slot.use === 'used') {
    throw new Error('Slot 128 is used by this preset (a block or snapshot plays it), so it was not replaced. Nothing was uploaded.');
  }
  return 'clear';
}

// Giving 128 back, the block (slice 2-2; tone_view.js restoreOwnedPreview, slotGone, slotTaken): seen: {ours (128
// still holds this preview by name), empty (128 empty), same (the bound block is still the one shown), slot (the slot
// it plays now), preview (128), original (its own slot before the preview)}. 'set': set it back to its own slot as a
// new edit (no Undo); 'back': already there; 'gone' / 'taken': 128 was emptied or holds something else, so the preview
// has ended and nothing is touched; 'stay': the preview stays where it is, with the sentence why.
function toneGiveBack(seen) {
  if (!seen.ours) {
    if (seen.empty) return {kind: 'gone', reason: 'already-empty'};
    return {kind: 'taken', reason: 'ownership-changed',
      notice: 'Slot 128 holds something else now, so the preview\'s clean-up left it and the block as they are.'};
  }
  if (!seen.same) {
    return {kind: 'stay', reason: 'not-restorable',
      error: 'Preview remains in User IR 128. Return to the original NAM block and choose End preview.'};
  }
  if (!Number.isInteger(seen.original) || seen.original < 1 || seen.original > 127) {
    return {kind: 'stay', reason: 'no-origin',
      error: 'The preview target or slot ownership changed. End this preview before trying again.'};
  }
  if (seen.slot === seen.preview) return {kind: 'set'};
  if (seen.slot === seen.original) return {kind: 'back'};
  return {kind: 'stay', reason: 'block-edited',
    error: 'The original block was edited independently. Preview remains in User IR 128 for review.'};
}

// Giving 128 back, the slot (slice 2-2; restoreOwnedPreview's poll after the block is back): cleared only while it
// still holds our preview and the loaded preset does not use it ('unknown' is asked again until the time is up).
// Otherwise it is kept, named as ours (ownPreviews), so the next preview replaces it: slotKept's sentence.
// step: {clearing (the Clear was sent), ours, empty, use (previewUse), expired}.
const TONE_KEPT_WHY = {used: 'another block or snapshot of this preset uses it.',
  unknown: 'HX Edit could not say whether this preset uses it.', refused: 'HX Edit did not take the Clear.',
  late: 'the Clear was not confirmed in time.'};
function toneSlotKept(reason, why) {
  return {kind: 'kept', reason, notice: `The block plays its own capture again. Slot 128 still holds the preview: ${why} ` +
    'It stays marked as ours, so the next preview replaces it; Floor slots can clear it.'};
}
function toneReleaseStep(step) {
  if (step.clearing) {
    if (step.empty) return {kind: 'done'};
    return step.expired ? toneSlotKept('clear-not-confirmed', TONE_KEPT_WHY.late) : {kind: 'wait'};
  }
  if (!step.ours) {
    if (step.empty) return {kind: 'done'};
    return {kind: 'taken', notice: 'The block plays its own capture again. Slot 128 holds something else now, so it was left as it is.'};
  }
  if (step.use === 'unknown' && !step.expired) return {kind: 'wait'};
  if (step.use === 'used') return toneSlotKept('still-referenced', TONE_KEPT_WHY.used);
  if (step.use !== 'unused') return toneSlotKept('clear-refused', TONE_KEPT_WHY.unknown);
  return {kind: 'clear'};
}
// Save of an audition when 128 could not be cleared after the block moved to the saved slot (keepSaved).
const TONE_SAVE_KEPT = 'Capture saved, but preview slot 128 is still referenced or could not be checked. It was not cleared.';

// Remove from Floor (slice 6-5), as tone_view.js floorRemove does it on Windows: empties the slots holding this capture
// (or version) only when each still holds it, read back on this connection, and nothing is known to use it. The PC copy
// stays. No block is involved. On HX Edit's thread; throws the sentence the page shows. (The Mac's page shows the button
// only with versions, phase 4: library_card.html draws it in the Versions panel.)
const TONE_VERSION_KEYS = ['pedal', 'light16', 'light14'];
function toneFloorRemove(nam, request) {
  if (typeof request.identity !== 'string' || !/^[a-f0-9]{64}$/.test(request.identity)) throw new Error('Invalid library capture identity.');
  const version = request.version === 'original' ? undefined : request.version;
  if (version !== undefined && !TONE_VERSION_KEYS.includes(version)) throw new Error('Unknown capture version.');
  const slots = request.slots;
  if (!Array.isArray(slots) || !slots.length || slots.length > 8 || new Set(slots).size !== slots.length ||
      !slots.every(slot => Number.isInteger(slot) && slot >= 1 && slot <= 127)) throw new Error('Unknown slot. Nothing was cleared.');
  for (const slot of slots) {
    const holder = nam.slotHolder(slot);
    if (!holder || holder.id !== request.identity || (holder.version || undefined) !== version) throw new Error(`Slot ${slot} no longer holds this version. Nothing was cleared.`);
    if (!holder.checked) throw new Error(`Slot ${slot} is still being checked. Try again in a moment; nothing was cleared.`);
    const users = nam.slotUsers(slot);
    if (users.state !== 'known') throw new Error(`Could not tell whether ${users.preset || 'a preset'} uses slot ${slot}. Nothing was cleared.`);
    if (users.beside) throw new Error(`The loaded preset uses slot ${slot}. Nothing was cleared.`);
    if (users.presets.length) throw new Error(`Slot ${slot} is used by ${users.presets[0]}${users.presets.length > 1 ? ` and ${users.presets.length - 1} more` : ''}. Nothing was cleared.`);
    if (users.favorites) throw new Error(`An HX Edit favorite plays slot ${slot}. Clear it in Floor slots to remove both; nothing was cleared.`);
  }
  const result = nam.clearSlotsChecked(slots);
  if (!result.cleared) throw new Error(result.refused === 'used' ? 'The loaded preset uses that slot. Nothing was cleared.' : 'HX Edit could not clear the slot right now. Nothing was cleared.');
  return {cleared: result.cleared};
}

// 7b's busy case (slice 6-5): which commands wait for the slot check's export and hold the check off while they run, as
// tone_view.js run does with setWorkflowBusy for every navigation command but bind. Here only the ones that edit:
// Preview, Save, Load, Use, and End / Close of a preview still to be undone (a Close with nothing to undo edits nothing).
const TONE_EXPORT_WAIT = 12000;
const TONE_EXPORT_BUSY = 'The current device export has not finished. No new edit was sent.';
function toneLibraryHolds(action, state) {
  return ['audition', 'save', 'load', 'use'].includes(action) || ((action === 'end' || action === 'close') && !!state.trial);
}

// HX Edit 3.82 arm64. All editor calls and WebKit work run on the AppKit thread.
function installToneMac(nam, options = {}) {
  const { at } = macSymbols;
  const method = (offset, result, args = []) => new NativeFunction(at(offset), result, ['pointer', ...args]);
  const library = Process.getModuleByName('pane-host-macos.dylib');
  const dispatch = new NativeFunction(library.getExportByName('hx_nam_dispatch'), 'void', ['pointer']);
  const windowNumber = new NativeFunction(library.getExportByName('hx_tone_window'), 'long', []);
  const browser = new NativeFunction(library.getExportByName('hx_tone_browser'), 'void', ['pointer', 'pointer']);
  const browserEvent = new NativeCallback(json => send({type: 'toneBrowserEvent', event: JSON.parse(json.readUtf8String())}),
    'void', ['pointer']);
  const queue = [];
  const drain = new NativeCallback(() => queue.shift()?.(), 'void', []);
  const main = fn => new Promise((resolve, reject) => {
    queue.push(() => {
      try { resolve(fn()); } catch (error) { reject(error); }
    });
    dispatch(drain);
  });
  const sleep = delay => new Promise(resolve => setTimeout(resolve, delay));
  async function until(read, timeout) {
    const deadline = Date.now() + timeout;
    do {
      const result = await main(read);
      if (result) return result;
      await sleep(75);
    } while (Date.now() < deadline);
    return null;
  }

  const find = method('__ZNK8XGWidget9FindChildEjb', 'pointer', ['uint', 'bool']);
  const parent = method('__ZNK8XGWidget9GetParentEv', 'pointer');
  const getRect = method('__ZNK8XGWidget7GetRectEv', 'pointer');
  const visible = method('__ZNK8XGWidget9IsVisibleEb', 'bool', ['bool']);
  const getItem = method('__ZNK15XGListBoxWidget14GetItemByIndexEj', 'pointer', ['uint']);
  const getCount = method('__ZNK15XGListBoxWidget11GetNumItemsEv', 'uint');
  const selected = method('__ZNK15XGListBoxWidget15GetSelectedItemEv', 'pointer');
  const clearSelection = method('__ZN15XGListBoxWidget14ClearSelectionEbb', 'void', ['bool', 'bool']);
  const append = method('__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb', 'void', ['int', 'pointer', 'pointer', 'uint', 'int', 'pointer', 'uint', 'bool']);
  const modelEvent = method('__ZN27HXModelSelectViewController14OnWidgetNotifyEjP8XGWidgetPvS2_', 'void', ['uint', 'pointer', 'pointer', 'pointer']);
  const catalogLabel = Memory.allocUtf8String('TONE3000');
  const modelList = controller => controller.add(0xa8).readPointer();
  const editorOf = controller => controller.add(0x60).readPointer();
  const positionOf = controller => [editorOf(controller), controller.add(0xf0).readS32(),
    controller.add(0x11c).readS32(), controller.add(0x120).readS32()].join(':');
  function string(value) {
    const data = value.add(8).readPointer();
    return data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String();
  }
  const blockOf = controller => string(controller.add(0xf8));
  // (the block's DSP: the int before its name, as Windows' 0x80 before 0x84; positionOf's first field. *Layout*, checked
  // on the Floor by the model it finds: slice 2-1's log)
  const dspOf = controller => controller.add(0xf0).readS32();
  function modelOf(controller) {
    // The block's @model in the preset tree (tone_view.js boundModel); null when it cannot be read now.
    try {
      const tree = nam.presetTree();
      const node = tree && tree[`dsp${dspOf(controller)}`] && tree[`dsp${dspOf(controller)}`][blockOf(controller)];
      return node && typeof node['@model'] === 'string' ? node['@model'] : null;
    } catch (_) { return null; }
  }
  const undoIndex = editor => editor.add(0x3fc).readS32();

  // The names this editor gave its own previews in User IR 128 (each carries a random tag: nam_convert
  // stage_tone_import), kept by the launcher (Floor memory) from one launch to the next: one of them found in 128 is
  // replaced without asking (slice 2-2; tone_view.js ownPreviews).
  const ownPreviews = new Set((Array.isArray(options.ownPreviews) ? options.ownPreviews : [])
    .filter(name => typeof name === 'string' && name.length > 0 && name.length <= 64));
  function ownPreview(name) {
    if (typeof name !== 'string' || !name || name.length > 64 || ownPreviews.has(name)) return;
    ownPreviews.add(name);
    send({type: 'previewOwned', name});
  }

  let active = null;
  let nextSession = 0;
  // The model controller of the block selected in HX Edit (setupModelList runs for each selected block): what a library
  // session binds (slice 6-4). NULL once its view goes.
  let selectedController = NULL;
  const samePosition = state => state.valid && positionOf(state.controller) === state.position;
  const sameTarget = state => samePosition(state) && blockOf(state.controller) === state.block;

  function bounds(panel) {
    if (panel.isNull() || !visible(panel, 1)) return {visible: false};
    const rect = getRect(panel);
    const w = rect.add(8).readS32() - rect.readS32();
    const h = rect.add(12).readS32() - rect.add(4).readS32();
    let x = 0, y = 0;
    for (let item = panel; !item.isNull(); item = parent(item)) {
      const position = getRect(item);
      x += position.readS32();
      y += position.add(4).readS32();
    }
    return {visible: true, x, y, w, h};
  }

  function parameterPanel(list) {
    for (let item = list; !item.isNull(); item = parent(item)) {
      const panel = find(item, 0x50525657, 1); // PRVW
      if (!panel.isNull()) return panel;
    }
    return NULL;
  }

  function findModelRow(list, name) {
    for (let index = 0, count = getCount(list); index < count; index++) {
      const row = getItem(list, index);
      if (!row.isNull() && row.readUtf8String() === name) return row;
    }
    return NULL;
  }

  function ensureEntry(controller) {
    const list = modelList(controller);
    if (list.isNull() || !findModelRow(list, 'TONE3000').isNull()) return;
    const row = findModelRow(list, 'NAM A2 Lite');
    if (row.isNull()) return;
    append(list, -1, catalogLabel, row.add(0x108).readPointer(), 0,
      row.add(0x100).readS32(), row.add(0x118).readPointer(), 0, 1);
  }

  Interceptor.attach(at('__ZN27HXModelSelectViewController14setupModelListEPKN14HXModelCatalog11CategoryObjEiPKNS0_8ModelObjEb'), { // HXModelSelectViewController::setupModelList
    onEnter(args) { this.controller = args[0]; },
    onLeave() { selectedController = this.controller; ensureEntry(this.controller); },
  });

  Interceptor.replace(at('__ZN27HXModelSelectViewController14OnWidgetNotifyEjP8XGWidgetPvS2_'), new NativeCallback(function (controller, event, sender, data, flags) {
    if (event !== 0x216c6273 || sender.isNull() || !sender.equals(modelList(controller))) {
      modelEvent(controller, event, sender, data, flags);
      if (event === 0x216c6273 || event === 0x21617663) ensureEntry(controller);
      return;
    }
    const row = selected(sender);
    if (row.isNull() || row.readUtf8String() !== 'TONE3000') {
      return modelEvent(controller, event, sender, data, flags);
    }
    clearSelection(sender, 0, 1);       // (the click is taken: nothing is edited)
    // The TONE3000 catalog (slice 2-1): a navigation session bound to the NAM block selected in HX Edit, as Windows'
    // navigation mode opens it. A pane already open (perhaps out of sight) is brought forward on the catalog.
    // Docked where the library page docks (the editor's first PRVW), else this view's own.
    let panel = NULL, owner = NULL;
    try { panel = nam.libraryDockPanel(); } catch (_) { panel = NULL; }
    if (!usable(panel)) { panel = parameterPanel(sender); owner = controller; }
    startSession(panel, owner, false);
  }, 'void', ['pointer', 'uint', 'pointer', 'pointer', 'pointer']));

  Interceptor.attach(at('__ZN27HXModelSelectViewController17onViewWillDestroyEv'), { // HXModelSelectViewController::onViewWillDestroy
    onEnter(args) {
      if (args[0].equals(selectedController)) selectedController = NULL;
      if (active && args[0].equals(active.controller)) active.valid = false;
      // (the pane goes out of sight only with the view it docks in: the bound block's view going is a new selection)
      if (active && active.owner && !active.owner.isNull() && args[0].equals(active.owner)) active.panel = NULL;
    },
  });
  Interceptor.attach(at('__ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant'), { // HXModelSelectViewController::handleEdLibNotification
    onEnter(args) {
      const state = active;
      if (!state || !args[0].equals(state.controller)) return;
      const event = string(args[1]);
      if (/^EditBuffer_(?:TargetDeviceChanged|DevicePresetChanged|PresetChanged|HelixSnapshotWillChange|PresetSavedToDevice)$/.test(event)) {
        state.valid = false;
      }
    },
  });

  async function followLayout(state) {
    while (active === state) {
      await sleep(125);
      await main(() => {
        if (active !== state) return;
        const layout = bounds(state.panel);
        const value = JSON.stringify(layout);
        if (value !== state.layout) {
          state.layout = value;
          send({type: 'toneBounds', session: state.id, bounds: layout});
        }
        if (state.navigation) bindLibrary(state);
      });
    }
  }

  // --- The library session's block (slice 6-4): the NAM block selected in HX Edit, on HX Edit's thread ---
  const librarianTable = at('__ZTV20HelixEditorLibrarian+0x10');
  function readSelected() {
    const controller = selectedController;
    if (controller.isNull()) return null;
    const editor = editorOf(controller);
    if (editor.isNull() || !editor.readPointer().equals(librarianTable)) return null;
    const slot = nam.modelSlot();          // (a slot only while a NAM block's Model is shown)
    if (!Number.isInteger(slot) || slot < 1 || slot > 128) return null;
    return {controller, editor, position: positionOf(controller), block: blockOf(controller), slot};
  }
  function bindLibrary(state) {
    let seen = null;
    try { seen = readSelected(); } catch (_) { seen = null; }
    const changed = toneLibraryBind(state, seen);
    if (changed) {
      state.controller = seen ? seen.controller : NULL;
      state.editor = seen ? seen.editor : NULL;
      state.blockSlot = null;
      state.blockModel = null;
    }
    if (seen && state.bound && !state.busy && !state.trial && sameTarget(state)) {
      state.index = undoIndex(state.editor);   // (the player's own edits since: the next command starts from here)
      let name = '';
      try { name = nam.profileLabel(seen.slot) || ''; } catch (_) { name = ''; }
      state.label = toneLibraryLabel(state.block, name, seen.slot);
      // (its model is read from the preset when the block or its slot changes, not on every poll: the command reads it
      // again before a preview)
      if (changed || state.blockSlot !== seen.slot) {
        state.blockSlot = seen.slot;
        state.blockModel = modelOf(seen.controller);
        send({type: 'toneTrace', reason: 'navigation-target', stage: changed ? 'bound' : 'slot', version: state.version,
          dsp: dspOf(seen.controller), slot: seen.slot, model: state.blockModel});
      }
    } else if (changed && !seen) {
      send({type: 'toneTrace', reason: 'navigation-target', stage: 'unbound', version: state.version});
    }
    const message = toneLibraryTarget(state), text = JSON.stringify(message);
    if (text !== state.published) {
      state.published = text;
      send(message);
    }
  }

  // Every UI save of the current edit buffer reaches this method.
  const savePreset = method('__ZN20HelixEditorLibrarian16saveEditBufferToERK8L6String', 'int', ['pointer']);
  Interceptor.replace(at('__ZN20HelixEditorLibrarian16saveEditBufferToERK8L6String'), new NativeCallback(function (editor, destination) {
    if (active?.trial && editor.equals(active.editor) && !active.restored) {
      send({type: 'toneError', message: 'A preview is playing from User IR 128. Choose Load on Floor to keep this capture, or End preview, before saving the preset.'});
      return -1;
    }
    return savePreset(editor, destination);
  }, 'int', ['pointer', 'pointer']));

  function usable(panel) {
    try { const layout = panel && !panel.isNull() ? bounds(panel) : null; return !!layout && layout.visible && layout.w >= 60 && layout.h >= 60; }
    catch (_) { return false; }
  }

  function startSession(panel, owner, library) {
    // On HX Edit's UI thread. One session at a time, for the library page and the TONE3000 catalog alike.
    const layout = bounds(panel);
    const message = toneLibraryOpen(active, windowNumber().toNumber(), layout, nextSession + 1, library);
    if (message.type === 'toneStart') {
      active = {id: ++nextSession, navigation: true, library, controller: NULL, editor: NULL, panel, owner,
        layout: JSON.stringify(layout), valid: false, bound: false, version: 0, ends: 0, published: ''};
      nam.browserSession(true);
    }
    send(message);
    if (message.type !== 'toneStart') return;
    bindLibrary(active);                   // (its first target right after its start, as tone_view.js openBrowser)
    followLayout(active);
  }

  function requireTarget(state) {
    if (!sameTarget(state) || undoIndex(state.editor) !== state.index) {
      throw new Error('The target changed. Select TONE3000 again on the desired block.');
    }
  }

  function playing(state) {
    return state.trial && state.undoAfter !== undefined && sameTarget(state) &&
      nam.modelSlot() === state.trial.slot && !!nam.previewName(state.trial);
  }

  async function upload(state, file, slot, audition) {
    const transfer = await main(() => {
      requireTarget(state);
      const transfer = nam.importPreview(file, slot, audition);
      if (audition) state.trial = transfer;
      return transfer;
    });
    let loaded;
    try {
      loaded = await until(() => {
        const refused = nam.importError(transfer);
        if (refused) throw new Error(refused);   // (the gate refused it: HX Edit never started the transfer)
        return sameTarget(state) && nam.previewName(transfer);
      }, 12000);
    } catch (error) {
      await main(() => nam.release(transfer));
      throw error;
    }
    if (loaded) {
      await main(() => nam.release(transfer));
      return transfer;
    }
    if (!audition) await main(() => nam.release(transfer));
    throw new Error(`HX Edit did not confirm the import. Check User IR ${slot} before retrying.`);
  }

  async function apply(state, transfer, audition) {
    // (on the bound NAM block only: since slice 2-1 no block is inserted and no model switched, as Windows' strict mode)
    const original = await main(() => {
      requireTarget(state);
      const slot = nam.modelSlot();
      if (audition) state.originalSlot = slot;
      return slot;
    });
    if (!Number.isInteger(original)) throw new Error(`Select an existing compatible NAM block using a permanent slot (1–127). The capture is in User IR ${transfer.slot}.`);
    const applied = await main(() => sameTarget(state) &&
      (audition ? nam.playPreview(transfer) : nam.selectProfile(transfer)));
    const confirmed = applied && await until(() => {
      if (!sameTarget(state) || nam.modelSlot() !== transfer.slot || !nam.previewName(transfer)) return false;
      const expected = state.index + Number(original !== transfer.slot);
      const actual = undoIndex(state.editor);
      if (actual !== expected) return false;
      if (audition) state.undoAfter = actual;
      else state.index = actual;
      return true;
    }, 3500);
    if (!confirmed) throw new Error(`Could not apply the profile. Check User IR ${transfer.slot} on Helix.`);
  }

  // What the preview's clean-up did, for trace.log (tone_view.js cleanupTrace's fields; no names).
  function cleanupTrace(state, request, stage, observed = null, rejection = null) {
    send({type: 'toneTrace', reason: 'preview-cleanup', stage, session: state.id, action: request.action,
      originalSlot: state.originalSlot ?? null, previewSlot: state.trial?.slot ?? null, observedSlot: observed, rejection});
  }

  // The preview has ended (the block plays its own capture again, or 128 went its own way): forget it.
  function endTrial(state) {
    nam.stopPreview();
    if (state.trial) nam.release(state.trial);
    state.trial = null;
    state.undoAfter = undefined;
    state.restored = false;
  }

  // User IR 128 once the block plays its own capture again (tone_view.js restoreOwnedPreview's poll): cleared only while
  // it still holds this preview and the loaded preset does not use it; otherwise kept, named as ours. Never throws a
  // decision: {kind: 'done' | 'taken' | 'kept', reason?, notice?}.
  async function release128(state, request, trial, timeout) {
    const deadline = Date.now() + timeout;
    let clearing = false;
    for (;;) {
      const expired = Date.now() >= deadline;
      const step = await main(() => {
        const ours = !!nam.previewName(trial), empty = nam.previewSlotEmpty(trial);
        const next = toneReleaseStep({clearing, ours, empty, use: ours && !clearing ? nam.previewUse(trial) : null, expired});
        if (next.kind !== 'clear') return next;
        if (!nam.clearPreview(trial)) return toneSlotKept('clear-refused', TONE_KEPT_WHY.refused);
        clearing = true;
        return {kind: 'wait'};
      });
      if (step.kind !== 'wait') {
        cleanupTrace(state, request, step.kind === 'done' ? 'completed' : step.kind === 'taken' ? 'slot-taken' : 'slot-kept',
          null, step.reason || null);
        return step;
      }
      await sleep(75);
    }
  }

  // Giving User IR 128 back (slice 2-2; tone_view.js restoreOwnedPreview): the bound block goes back to its own slot as
  // a new edit (no HX Edit Undo: the player's edits since stay), then 128 is released (release128). Close, End and the
  // next tone run it. Returns the note for the page ('' none); throws, the preview kept, when the block cannot be
  // brought back.
  async function restore(state, request) {
    const trial = state.trial;
    if (!trial) return '';
    const start = await main(() => {
      const ours = !!nam.previewName(trial);
      const same = sameTarget(state);
      const slot = same ? nam.modelSlot() : null;
      const step = toneGiveBack({ours, empty: !ours && nam.previewSlotEmpty(trial), same, slot, preview: trial.slot,
        original: state.originalSlot});
      cleanupTrace(state, request, 'observed', slot, step.reason || null);
      if (step.kind === 'set' && !nam.setSlot(state.originalSlot)) {
        return {kind: 'stay', reason: 'restore-rejected', error: 'The previous block rejected restoration. Preview remains in User IR 128.'};
      }
      if (step.kind === 'gone' || step.kind === 'taken') endTrial(state);
      return step;
    });
    if (start.kind === 'gone' || start.kind === 'taken') return start.notice || '';
    if (start.kind === 'stay') throw new Error(start.error);
    // (HX Edit updates the Model control through a later editor notification)
    const back = await until(() => {
      if (!sameTarget(state)) throw new Error('The target context changed during cleanup. Preview was retained.');
      if (nam.modelSlot() !== state.originalSlot) return false;
      state.index = undoIndex(state.editor);   // (the block back is a new edit: the next command starts from here)
      state.restored = true;
      return true;
    }, 3500);
    if (!back) throw new Error('The previous block did not confirm its original capture. Preview was retained.');
    cleanupTrace(state, request, 'restore-accepted', state.originalSlot);
    const released = await release128(state, request, trial, 6000);
    await main(() => endTrial(state));
    return released.notice || '';
  }

  // Save of an audition (slice 2-2; tone_view.js keepSaved): the saved capture goes on the block in place of the preview
  // as a new edit (no Undo: undoing the audition first would also take back the player's own edits), then 128 is
  // released as Close releases it. The block's own slot is the saved one from then on. Returns the note ('' none).
  async function keepSaved(state, request, trial, saved) {
    const expected = await main(() => {
      if (!sameTarget(state) || request.targetVersion !== state.version) {
        throw new Error(`The target changed. The saved capture remains in User IR ${saved.slot}; no block was changed.`);
      }
      const expected = undoIndex(state.editor) + 1;
      if (!nam.selectProfile(saved)) throw new Error(`Check User IR ${saved.slot} on Helix.`);
      return expected;
    });
    const moved = await until(() => {
      // (HX Edit can update the Model control before recording the edit for Undo)
      if (!sameTarget(state) || nam.modelSlot() !== saved.slot || undoIndex(state.editor) < expected) return false;
      state.index = undoIndex(state.editor);
      state.originalSlot = saved.slot;
      state.restored = true;
      return true;
    }, 3500);
    if (!moved) throw new Error(`Could not switch the block to User IR ${saved.slot}. Check it on Helix.`);
    cleanupTrace(state, request, 'saved-on-block', saved.slot);
    const released = await release128(state, request, trial, 3500);
    await main(() => endTrial(state));
    return released.kind === 'kept' ? TONE_SAVE_KEPT : released.notice || '';
  }

  function openLibrary() {
    // On HX Edit's UI thread: nam_view.js calls it from the ALL CAPTURES click.
    startSession(nam.libraryDockPanel(), NULL, true);
  }
  nam.setLibraryOpener(openLibrary);

  async function place(state, slot) {
    // A slot already on the Floor goes on the bound block (Use, or Load of a capture already there).
    const expected = await main(() => {
      requireTarget(state);
      const expected = state.index + Number(nam.modelSlot() !== slot);
      if (!nam.setSlot(slot)) throw new Error('Could not select the capture on this NAM block.');
      return expected;
    });
    const confirmed = await until(() => {
      if (!sameTarget(state) || nam.modelSlot() !== slot || undoIndex(state.editor) < expected) return false;
      state.index = undoIndex(state.editor);
      return true;
    }, 3500);
    if (!confirmed) throw new Error(`Could not confirm User IR ${slot} on the selected NAM block.`);
  }

  async function install(state, request) {
    // Load on Floor / Use on Floor of a library capture (tone_view.js installPermanent): its slot read back on this
    // connection, waiting up to 10 s for one only remembered; Load then puts it in a free slot 1–127 (never 128). Every
    // refusal comes before the block changes.
    if (state.trial) throw new Error('End the current preview before loading a library capture.');
    const identity = request.identity;
    let slot = await main(() => { requireTarget(state); return nam.verifiedCaptureSlot(identity, true); });
    if (!slot && (await main(() => nam.shownCaptureSlots(identity))).length) {
      // (asked once, above: each request restarts the slot check's settling. The check reads back only while no
      // command holds it: let it go for this wait, and hold it again, any read finished, before anything is written)
      await letGo(state);
      slot = await until(() => { requireTarget(state); return nam.verifiedCaptureSlot(identity, false); }, 10000);
      await hold(state, 'The Floor’s slots are still being read. Try again in a moment; nothing was changed.');
    }
    if (slot) {
      await place(state, slot);
      return {usedSlot: slot};
    }
    if (request.action === 'use') {
      throw new Error('The capture’s slot could not be read back from the Floor. Nothing was changed; try again in a moment, or use Load on Floor.');
    }
    if (typeof request.file !== 'string' || !request.file) throw new Error('No capture file to load.');
    // (the slot check is held off by operate for the whole command: hold)
    const free = await main(() => nam.freeSlots().find(value => value >= 1 && value <= 127));
    if (!free) throw new Error('No empty User IR slot 1–127 is available. Slot 128 is kept for previews. Nothing was changed.');
    const saved = await upload(state, request.file, free, false);
    await main(() => {
      if (!nam.registerProfile(saved)) throw new Error(`The capture is in User IR ${free}; HX Edit did not confirm it.`);
    });
    await apply(state, saved, false);
    return {loadedSlot: free};
  }

  async function hold(state, sentence) {
    // 7b (tone_view.js run): no new slot-check export starts from here on; one already under way is waited for, at most
    // 12 s. Let go by letGo (operate, at the reply).
    const busy = await main(() => {
      if (!state.held) { nam.setWorkflowBusy(true); state.held = true; }
      return nam.inventoryBusy();
    });
    if (!busy) return;
    const started = Date.now();
    send({type: 'toneTrace', reason: 'export-hold', stage: 'waiting'});
    if (!await until(() => !nam.inventoryBusy(), TONE_EXPORT_WAIT)) {
      send({type: 'toneTrace', reason: 'export-hold', stage: 'expired', ms: Date.now() - started});
      throw new Error(sentence);
    }
    send({type: 'toneTrace', reason: 'export-hold', stage: 'held', ms: Date.now() - started});
  }

  async function letGo(state) {
    await main(() => {
      if (!state.held) return;
      state.held = false;
      nam.setWorkflowBusy(false);
    });
  }

  async function operate(state, request) {
    let result = {};
    try {
      const refused = toneLibraryCommand(request.action) || toneLibraryRequest(request, state);
      if (refused) throw new Error(refused);
      if (request.action === 'audition') {
        // (the block it plays on, read now: while our own preview plays, the slot it had before; a refusal leaves the
        // preview as it is. The same block only, not requireTarget's undo position: a preview playing is one step past
        // it, and restore checks those steps itself. Found at 2-1's Floor check: the second tone was refused)
        const block = await main(() => {
          if (!sameTarget(state)) throw new Error('The target changed. Select TONE3000 again on the desired block.');
          const slot = state.trial ? state.originalSlot : nam.modelSlot();
          state.blockModel = modelOf(state.controller);
          return {model: state.blockModel, slot};
        });
        const refusal = tonePreviewRefusal(block);
        if (refusal) throw new Error(refusal);
      }
      if (toneLibraryHolds(request.action, state)) await hold(state, TONE_EXPORT_BUSY);
      if (request.action === 'floorRemove') {
        Object.assign(result, await main(() => toneFloorRemove(nam, request)));
      } else if (request.action === 'close') {
        const notice = await restore(state, request);
        if (notice) result.notice = notice;
      } else if (request.action === 'end') {
        const notice = await restore(state, request);
        if (notice) result.notice = notice;
        result.ended = true;
        state.ends = (state.ends || 0) + 1;
      } else if (request.action === 'bind') {
        if (!state.bound) throw new Error('Select a NAM block in HX Edit.');
        result.target = true;
        result.version = state.version;
      } else if (request.action === 'load' || request.action === 'use') {
        Object.assign(result, await install(state, request));
      } else if (request.action === 'audition') {
        // The next tone: the playing preview is given back first (no Undo between tones), then User IR 128 is planned
        // as for a first preview (slice 2-2; tone_view.js audition with strictPreview).
        const notice = await restore(state, request);
        const plan = await main(() => {
          if (!sameTarget(state)) throw new Error('The selected NAM target changed; no preview was uploaded.');
          const empty = nam.slotEmpty(AUDITION_SLOT);
          // (128 kept by the give-back, see toneSlotKept: its note says why, and the next preview would need the Clear)
          if (notice && !empty) throw new Error(notice);
          const name = empty ? '' : nam.slotName(AUDITION_SLOT) || '';
          const step = toneSlot128Plan({busy: nam.importBusy(), empty, name, own: !!name && ownPreviews.has(name),
            allowed: request.replace === AUDITION_SLOT, use: empty ? 'unused' : nam.slotUse(AUDITION_SLOT)});
          send({type: 'toneTrace', reason: 'preview-slot', stage: step, empty, own: !!name && ownPreviews.has(name),
            allowed: request.replace === AUDITION_SLOT});
          if (step === 'clear' && !nam.clearSlot(AUDITION_SLOT)) throw new Error('User IR 128 could not be cleared for the preview.');
          return step;
        });
        if (plan === 'clear' && !await until(() => nam.slotEmpty(AUDITION_SLOT), 3500)) {
          throw new Error('User IR 128 could not be cleared for the preview. Nothing was uploaded.');
        }
        await main(() => {
          if (!sameTarget(state)) throw new Error('The selected NAM target changed; no preview was uploaded.');
          state.index = undoIndex(state.editor);   // (apply counts the preview's step from here)
          state.originalSlot = nam.modelSlot();    // (what a give-back returns to, should the upload stop half-way)
        });
        const transfer = await upload(state, request.file, AUDITION_SLOT, true);
        await apply(state, transfer, true);
        await main(() => ownPreview(nam.previewName(transfer)));   // (Floor memory keeps the name: previewOwned)
        result.slot = transfer.slot;
      } else if (request.action === 'save') {
        // Save of the audition (slice 2-2; tone_view.js run 'save' and keepSaved): the converted capture (not the
        // preview's tagged copy) to a free slot 1–127, registered and named as the library has it, then on the block.
        const trial = await main(() => {
          if (!playing(state)) throw new Error('The audition changed. Reopen TONE3000 on the desired block.');
          if (!Number.isInteger(request.slot) || request.slot < 1 || request.slot > 127 || request.slot === state.trial.slot) {
            throw new Error('Select a different free User IR slot.');
          }
          state.index = undoIndex(state.editor);   // (upload's check: no edit of the player's while the copy goes up)
          return state.trial;
        });
        const saved = await upload(state, trial.source, request.slot, false);
        await main(() => {
          if (!nam.registerProfile(saved)) throw new Error(`Check User IR ${saved.slot} on Helix.`);
          nam.noteCapture(saved.slot, request.capture);
          result.savedSlot = saved.slot;
        });
        const notice = await keepSaved(state, request, trial, saved);
        if (notice) result.notice = notice;
      }
    } catch (error) {
      if (request.action === 'close') result.notice = String(error.message);
      else {
        result.error = String(error.message);
        if (error.replace) result.replace = error.replace;   // (TonePreview's "Replace it to preview?" question)
        await main(() => { if (playing(state)) result.slot = state.trial.slot; });
      }
    } finally {
      await main(() => {
        if (state.held) { state.held = false; nam.setWorkflowBusy(false); }
        if (request.action === 'close') {
          if (state.trial) nam.release(state.trial);
          nam.stopPreview();
          if (state.navigation) nam.browserSession(false);
          active = null;
        } else {
          result.freeSlots = nam.freeSlots().filter(slot => slot >= 1 && slot <= 127);   // (128: previews only)
        }
        state.busy = false;
        if (state.abandoned && active === state) active = null;
        send({type: 'toneReply', id: request.id, ...result});
      });
    }
  }

  function listenCommands() {
    recv('toneCommand', ({payload: request}) => {
      if (!active || active.id !== request.session || active.busy) {
        send({type: 'toneReply', id: request.id, error: 'This TONE3000 selection is no longer active.'});
      } else {
        active.busy = true;
        operate(active, request).catch(error => send({type: 'toneError', message: String(error.message)}));
      }
      listenCommands();
    });
  }
  function listenBrowser() {
    recv('toneBrowser', ({payload}) => {
      main(() => browser(Memory.allocUtf8String(JSON.stringify(payload)), browserEvent));
      listenBrowser();
    });
  }
  function listenAbandon() {
    // The launcher has no session any more (its close went unconfirmed): forget ours, so the next TONE3000 click
    // opens a new pane. Nothing is edited on Helix; an unconfirmed audition stays for the user to check.
    recv('toneAbandon', ({payload}) => {
      main(() => {
        if (!active || active.id !== payload?.session) return;
        if (active.navigation) nam.browserSession(false);
        if (active.busy) active.abandoned = true;   // (the command in progress lets it go when it ends)
        else active = null;
      });
      listenAbandon();
    });
  }
  function listenLibraryVisibility() {
    // TonePreview says whether the library page is what the player sees: the slot check then reads back a changed
    // slot while it is open (nam_view.js setLibraryBrowsing), as tone_view.js passes it on Windows.
    recv('toneLibraryVisibility', ({payload}) => {
      main(() => {
        if (active?.navigation && payload?.session === active.id && typeof payload.visible === 'boolean') {
          nam.libraryBrowsing(payload.visible);
        }
      });
      listenLibraryVisibility();
    });
  }
  listenCommands();
  listenBrowser();
  listenAbandon();
  listenLibraryVisibility();
}
