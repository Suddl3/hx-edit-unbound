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
    auditionSlotEmpty: () => !toneImport && view.slotEmpty(AUDITION_SLOT),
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
function installToneMac(nam) {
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
  const undo = method('__ZN20HelixEditorLibrarian14undoEditBufferEv', 'int');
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

  async function restore(state) {
    const trial = state.trial;
    if (!trial) return;
    const notice = `Check User IR ${trial.slot}. The audition profile was left on Helix.`;
    const undone = await main(() => {
      if (state.undoIssued) return true;
      if (!sameTarget(state) || !nam.previewName(trial)) return false;
      const current = undoIndex(state.editor);
      if (state.undoAfter === undefined) {
        if (current !== state.index || nam.modelSlot() === trial.slot) return false;
      } else {
        if (current !== state.undoAfter || !playing(state)) return false;
        const steps = state.undoAfter - state.index;
        if (steps < 0 || steps > 2 || (!steps && state.originalSlot !== trial.slot)) return false;
        for (let step = 0; step < steps; step++) {
          if (undo(state.editor) < 0 || undoIndex(state.editor) !== current - step - 1) return false;
        }
      }
      state.undoIssued = true;
      return true;
    });
    if (!undone) throw new Error(notice);

    // Undo updates the model widget through a later editor notification.
    const cleared = await until(() => {
      if (!samePosition(state) || undoIndex(state.editor) !== state.index) throw new Error(notice);
      const slot = nam.modelSlot();
      if (slot === trial.slot || (state.undoAfter !== undefined && slot !== state.originalSlot)) return false;
      state.block = blockOf(state.controller);
      state.restored = true;
      nam.stopPreview();
      if (!nam.previewSlotEmpty(trial) && !nam.clearPreview(trial)) throw new Error(notice);
      return true;
    }, 3500);
    if (!cleared || !await until(() => nam.previewSlotEmpty(trial), 3500)) throw new Error(notice);
    await main(() => {
      nam.release(trial);
      state.trial = null;
      state.undoAfter = undefined;
      state.undoIssued = false;
      state.restored = false;
    });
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
        await restore(state);
      } else if (request.action === 'end') {
        await restore(state);
        result.ended = true;
        state.ends = (state.ends || 0) + 1;
      } else if (request.action === 'bind') {
        if (!state.bound) throw new Error('Select a NAM block in HX Edit.');
        result.target = true;
        result.version = state.version;
      } else if (request.action === 'load' || request.action === 'use') {
        Object.assign(result, await install(state, request));
      } else if (request.action === 'audition') {
        await restore(state);
        if (!state.scratch && !await main(() => nam.auditionSlotEmpty())) {
          throw new Error(`Clear User IR ${AUDITION_SLOT}. It is reserved for TONE3000 auditions.`);
        }
        state.scratch = AUDITION_SLOT;
        const transfer = await upload(state, request.file, state.scratch, true);
        await apply(state, transfer, true);
        result.slot = transfer.slot;
      } else if (request.action === 'save') {
        const trial = await main(() => {
          if (!playing(state) || undoIndex(state.editor) !== state.undoAfter ||
              !Number.isInteger(request.slot) || request.slot < 1 || request.slot > 127 ||
              request.slot === state.scratch) throw new Error('Choose another free slot while a profile is auditioning.');
          return state.trial;
        });
        // The target must remain at the audition's undo index until the copy is confirmed.
        const before = state.index;
        let saved;
        try {
          state.index = state.undoAfter;
          saved = await upload(state, trial.file, request.slot, false);
        } finally {
          state.index = before;
        }
        await main(() => {
          if (!nam.registerProfile(saved)) throw new Error(`Check User IR ${saved.slot} on Helix.`);
          nam.release(saved);
          result.savedSlot = saved.slot;
        });
        await restore(state);
        await apply(state, saved, false);
      }
    } catch (error) {
      if (request.action === 'close') result.notice = String(error.message);
      else {
        result.error = String(error.message);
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
