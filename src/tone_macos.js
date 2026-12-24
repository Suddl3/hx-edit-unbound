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
    // (slice 4-6: by version too, undefined for the original, as tone_view.js installPermanent asks)
    verifiedCaptureSlot: (identity, ask, version) => view.verifiedCaptureSlot(identity, undefined, version, ask),
    shownCaptureSlots: (identity, version) => view.shownCaptureSlots(identity, version),
    // (slice 4-6: a version put in a new slot, remembered for the preset's round: cleared at save or discard if unused)
    noteVersionFill: (slot, identity, version) => view.noteVersionFill?.(slot, identity, version),
    setSlot: slot => view.setSlot(slot),
    // (slice 3-2: the Model slider shown, for the typed target, as tone_view.js captureTarget)
    nativeModel: () => view.nativeModel(),
    inventoryBusy: () => view.inventoryBusy(),
    setWorkflowBusy: value => view.setWorkflowBusy(value),
    profileLabel: slot => view.profileLabel(slot),
    // The bound block's model (slice 2-1: NAM Pedal / Lite 16 / 14 blocks play no full capture), as tone_view.js
    // boundModel reads it on Windows: the preset tree as the editor holds it.
    presetTree: () => view.presetTree(),
    // (slice 4-4: Level's preset checks, as tone_view.js asks namView.presetHeader on Windows)
    presetHeader: () => view.presetHeader?.() || null,
    // User IR 128 before a preview and giving it back (slice 2-2), as tone_view.js audition and restoreOwnedPreview
    // ask the view: what a slot holds, whether the loaded preset uses it, the Clear; and the saved capture's own name.
    slotName: slot => view.slotName(slot),
    slotsRead: () => view.slotsRead(),
    slotEmpty: slot => view.slotEmpty(slot),
    slotUse: slot => view.slotUse(slot),
    previewUse: transfer => view.previewUse(transfer),
    clearSlot: slot => view.clearSlot(slot),
    noteCapture: (slot, capture) => view.noteCapture(slot, capture),
    // Recovery of a preview left in 128 by a quit or crash (slice 2-3), as tone_view.js recoverLeftover asks the view:
    // whether the IR list is read, and 128's release once the preset no longer uses it.
    libraryReady: () => view.libraryReady(),
    releaseLeftoverPreview: name => view.releaseLeftoverPreview(name),
    // Remove from Floor (slice 6-5), as tone_view.js floorRemove asks the view.
    slotHolder: slot => view.slotHolder(slot),
    slotUsers: slot => view.slotUsers(slot),
    clearSlotsChecked: slots => view.clearSlotsChecked(slots),
  };
}

// The Workbench menu's "Check Floor slots" (slice 4-12), as nam_sidebar.js answers the .pyw's "checkSlots" on Windows
// (the Mac does not load nam_sidebar.js): every permanent slot read back by the shared view, ignoring what this Mac
// remembers (R8); its progress is the slot check's usual "Checking Floor slots… n of m". Listens again after each.
function listenCheckSlotsMac(view) {
  recv('checkSlots', () => {
    const started = view.checkAllSlots?.() === true;
    send({type: 'toneTrace', reason: 'slot-check', stage: started ? 'check-all' : 'check-all-unavailable'});
    listenCheckSlotsMac(view);
  });
}

// The Unbound menu's "Mark NAM slots" (slice 4-13), as nam_sidebar.js answers the .pyw's "irDots" on Windows: the NAM
// slots' marks in HX Edit's IR list on or off, redrawn by the shared view on its sidebar pump.
function listenIrDotsMac(view) {
  recv('irDots', ({payload}) => {
    const on = payload?.on === true;
    const queued = view.queueSidebarAction?.(() => view.setIrDots(on)) === true;
    send({type: 'toneTrace', reason: 'ir-dots', on, queued});
    listenIrDotsMac(view);
  });
}

// focus_view.js's toneView.cursorBlock on the Mac (slice 3-5; tone_view.js cursorBlock on Windows): the block HX Edit
// has selected, as {editor, dsp, block}, from the model controller setupModelList last ran for; null with none (or
// one that cannot be read now). Windows' cursorBlock gives {editor, dsp: -1, block: ''} with no cursor yet; the Mac has
// no editor before a block has been shown, so the Workbench waits for one.
function toneCursorBlock(controller, editorOf, dspOf, blockOf) {
  if (!controller || controller.isNull()) return null;
  try {
    return {editor: editorOf(controller), dsp: dspOf(controller), block: blockOf(controller)};
  } catch (_) {
    return null;
  }
}

// The editor HX Edit's views use (the model controller's +0x60, as cursorBlock's), with or without a block selected,
// for the DSP meter (slice 3-7a, dsp_meter_macos.js); null with no controller yet or one that cannot be read now.
function toneEditor(controller, editorOf) {
  if (!controller || controller.isNull()) return null;
  try {
    return editorOf(controller);
  } catch (_) {
    return null;
  }
}

// The pane's session, docked over HX Edit's parameter pane, as the .pyw's navigation mode opens it on Windows
// (toneView.openBrowser(window, {library, dockPanel})): a navigation session bound to the NAM block selected in HX
// Edit. ALL CAPTURES opens it on the library page (slice 6-2), the TONE3000 row in the model list on the catalog
// (slice 2-1). What to send: a pane already open is brought to that page; with no window or no room nothing opens and
// the trace says why.
// place (slice 3-6): where the Workbench wants it (its lower panel), in place of HX Edit's panel (the .pyw's
// sidebar_action('catalog', 'workbench|…'): no HX Edit pane needed).
function toneLibraryOpen(active, window, layout, session, library = true, place = null, page = '') {
  // (page 'level': the Level page, the Unbound menu's Level presets, slice 4-5b; page 'look': the Floor look page, its
  // Floor look…, slice 4-14, TonePreview's look_open; both open on the library's session)
  const level = page === 'level', look = page === 'look';
  const asked = level ? 'level' : look ? 'look' : library ? 'library' : 'catalog';
  // (the Workbench's windowless session, open while the Workbench is hidden, has no pane to turn: the launcher closes
  // it first and opens the pane again with toneOpen, as Windows' preview_free; Floor run s48)
  if (active && active.workbench) return {type: 'toneFree', session: active.id, page: asked};
  if (active) return {type: 'toneFocus', session: active.id, page: asked};
  const reason = library ? 'library-pane' : 'tone-pane';
  if (!window) return {type: 'toneTrace', reason, stage: 'no-window'};
  const room = place || layout;
  if (!room || !room.visible || room.w < 60 || room.h < 60) {
    return {type: 'toneTrace', reason, stage: 'no-panel', visible: !!room?.visible,
      w: room?.w ?? null, h: room?.h ?? null};
  }
  // (level and look only when asked: the message is otherwise as before 4-5b)
  return {type: 'toneStart', session, window, bounds: room, navigation: true, library: library || level || look,
    ...(level ? {level} : {}), ...(look ? {look} : {})};
}

// The Workbench's own session (slice 4-5b; tone_view.js openBrowser({headless, workbench})): its Levels page (and the
// NAM library's Floor actions, 4-7) run in TonePreview without a window or a panel. One session at a time: with its
// own open, its page comes up; with another open it is not started (the launcher closes that one first).
function toneWorkbenchOpen(active, window, session, page) {
  if (active) {
    if (!active.workbench) return {type: 'toneTrace', reason: 'workbench-session', stage: 'busy'};
    return {type: 'toneAction', session: active.id, action: page === 'level' ? 'levelOpen' : page};
  }
  if (!window) return {type: 'toneTrace', reason: 'workbench-session', stage: 'no-window'};
  if (page !== 'level' && page !== 'library') return {type: 'toneTrace', reason: 'workbench-session', stage: 'no-page'};
  return {type: 'toneStart', session, window, bounds: {visible: true, x: 0, y: 0, w: 0, h: 0, placed: true},
    navigation: true, library: page === 'library', level: page === 'level', headless: true, workbench: true};
}

// What a session runs, from the library page or the TONE3000 catalog (one kind since slice 2-1, as on Windows):
// Preview (audition, end), Load on Floor and Use on Floor on the bound block (slice 6-4), Save of an audition, close,
// Remove from Floor (slice 6-5), and the Plays on row's choice (target, slice 3-6). '' = allowed.
const TONE_LIBRARY_ACTIONS = ['close', 'end', 'bind', 'audition', 'save', 'load', 'use', 'floorRemove', 'target'];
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
  // (slice 9-2: store: its number is a store number, so there is no IR slot to give back; Windows' words)
  if (block.store) {
    return 'Preview on this Floor comes later: this block plays from the Floor’s capture store, not from User IR 128. Put the capture on the Floor from the NAM library.';
  }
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

function toneLibraryLabel(block, name, slot, store = false) {
  // (slice 9-2: a store number is not a User IR slot, and what that slot holds is not what the block plays)
  if (store) return `${block} · Model ${slot}`;
  return `${block} · ${name || 'NAM'} · User IR ${slot}`;
}

// What TonePreview is told (tone_view.js publishTarget's toneTarget, in its words): bound turns the page's Preview,
// Load and Use on. The steering (slice 3-6, createToneSteer): the preset's NAM blocks, the one a preview goes to, and
// whether the player is asked (two or more, none picked) or there is none; the Workbench's tray shows them.
function toneSteerNamed(b) {
  return {dsp: b.dsp, id: b.id, name: b.name, slot: b.slot, own: b.own ?? null, lane: b.lane, enabled: b.enabled !== false,
    pedal: b.pedal === true};
}
function toneSteerText(steer) {
  if (!steer) return '';
  return steer.pedalOnly ? 'This preset has only NAM Pedal or NAM Lite 16 / 14 blocks: they play versions only. Add a NAM A2 Lite block to hear a tone here.' :
    steer.none ? 'This preset has no NAM block: add one to hear a tone here.' :
    steer.target ? `Pick a tone to hear it on ${steer.target.name}, Path ${steer.target.dsp + 1}.` :
    steer.ask ? 'Which block should play it? Choose one of the preset’s NAM blocks.' : '';
}
function toneLibraryTarget(state) {
  // (slice 2-3: while a preview is ending by itself, or was kept after one could not end, Preview is off and the page
  // says why; the end's note stays until the next command. Slice 2-4: a session held after a connection change or an
  // unconfirmed upload is quarantined, as Windows' quarantined, and so is a kept preview, as its afterRestore)
  const quarantined = !!state.quarantine || !!state.retained;
  const ending = !!state.cleanup || quarantined;
  const bound = !!state.bound && !ending, preview = !!state.trial || !!state.orphan;
  const slot = bound && Number.isInteger(state.blockSlot) ? state.blockSlot : null;
  return {type: 'toneTarget', session: state.id, version: state.version, bound,
    label: bound ? state.label || '' : '', selected: bound ? state.label || '' : '', canBind: bound,
    choices: state.steer ? (state.steer.nams || []).map(toneSteerNamed) : [],
    target: state.steer && state.steer.target ? toneSteerNamed(state.steer.target) : null,
    ask: !!state.steer?.ask && !bound, none: !!state.steer?.none, held: !!state.steer?.held,
    blockModel: bound && typeof state.blockModel === 'string' ? state.blockModel : null, blockSlot: slot,
    preview, quarantined, ends: state.ends || 0,
    text: state.quarantine ? toneQuarantineText(state) :
      state.cleanup ? (state.cleanup.waiting ? TONE_AWAY : TONE_ENDING) :
      state.retained ? state.retained :
      !preview && state.note ? state.note :
      !bound ? state.connectionNote || toneSteerText(state.steer) || 'Select a NAM block to audition.' :
      preview ? 'Auditioning in User IR 128. Input and EQ stay with this block.' :
      slot === 128 && !state.storeTarget ? 'This block is still on the preview slot (User IR 128). Pick a capture for it in the NAM tab, then preview.' :
      'Ready to audition on this NAM block.'};
}

// Versions on a block (slice 4-6; tone_view.js VERSION_BLOCKS, nam_library.VERSIONS): the block each version plays in.
const TONE_VERSION_BLOCKS = {pedal: 'HD2_AmpNAMPedal', light16: 'HD2_AmpNAMLite16', light14: 'HD2_AmpNAMLite14'};

// What a Load / Use asks for, checked as tone_view.js installPermanent checks it: {version (absent: the original),
// model (the NAM block it plays in; null: no block named, so none is switched)}. Throws Windows' refusal.
function toneVersionOf(request) {
  const version = request.version === 'original' ? undefined : request.version;
  if (version !== undefined && !Object.prototype.hasOwnProperty.call(TONE_VERSION_BLOCKS, version)) {
    throw new Error('Unknown capture version.');
  }
  const asked = version === undefined ? {} : {version};
  if (request.model === undefined || request.model === null) return {...asked, model: null};
  if (!Object.prototype.hasOwnProperty.call(TONE_NAM_BLOCKS, request.model)) throw new Error('Unknown NAM block for this version.');
  if ((version === undefined ? 'HD2_AmpNAMLite' : TONE_VERSION_BLOCKS[version]) !== request.model) {
    throw new Error('This version does not play in that block.');
  }
  return {...asked, model: request.model};
}

// A Floor whose capture store holds its NAM Lite captures (slice 9-2; tone_view.js liteStore, pedalStore, the Floor's own
// 0x4f answer): a NAM block's Model is a store number there; one that takes Pedal captures only: the NAM Pedal block's.
// options: installToneMac's. 'lite' | 'pedal' | ''.
function toneStoreKind(options) {
  return options.liteStore === true ? 'lite' : options.pedalStore === true ? 'pedal' : '';
}
// The store number a block plays (tone_view.js storeSlotOf). read: {model, slot} from the edit buffer; null: not such a block.
function toneStoreSlot(store, read) {
  if (!store || !read || !Object.prototype.hasOwnProperty.call(TONE_NAM_BLOCKS, read.model)) return null;
  if (store === 'pedal' && read.model !== 'HD2_AmpNAMPedal') return null;
  return Number.isInteger(read.slot) && read.slot >= 1 && read.slot <= 128 ? read.slot : null;
}
// Which versions each block plays from the store (tone_view.js STORE_BLOCK_VERSIONS).
const TONE_STORE_BLOCK_VERSIONS = {HD2_AmpNAMLite: ['original', 'light16', 'light14'], HD2_AmpNAMLite16: ['light16', 'light14'],
  HD2_AmpNAMLite14: ['light14'], HD2_AmpNAMPedal: ['pedal']};
// Put on block with a store number (TonePreview sent the capture to the store first), checked as tone_view.js installStore
// checks it: the block's model it asks for. Throws Windows' refusal.
function toneStoreOf(request, store) {
  const own = (table, key) => Object.prototype.hasOwnProperty.call(table, key);
  const version = request.version === undefined ? 'original' : request.version;
  if (store !== 'lite' && !(store === 'pedal' && version === 'pedal')) {
    throw new Error('This Floor keeps NAM Lite captures in User IR slots. Nothing was changed.');
  }
  if (!Number.isInteger(request.store) || request.store < 1 || request.store > 128) throw new Error('Unknown store number. Nothing was changed.');
  if (version !== 'original' && !own(TONE_VERSION_BLOCKS, version)) throw new Error('Unknown capture version.');
  const model = request.model !== undefined ? request.model : version === 'original' ? 'HD2_AmpNAMLite' : TONE_VERSION_BLOCKS[version];
  if (!own(TONE_STORE_BLOCK_VERSIONS, model) || !TONE_STORE_BLOCK_VERSIONS[model].includes(version)) {
    throw new Error('This version does not play in that block.');
  }
  return model;
}

// The knobs a version keeps (tone_view.js VERSION_KNOBS, keepKnobs): what to write back after the model changed, each
// value the old block had that the new block has too, of the same kind, where the new block's default differs.
const TONE_VERSION_KNOBS = ['Drive', 'Bass', 'Mid', 'Treble', 'Presence', 'ChVol', 'Polarity', '@enabled', '@bypassvolume'];
function toneVersionKnobs(before, after) {
  const writes = {};
  for (const key of TONE_VERSION_KNOBS) {
    const was = before?.[key], now = after?.[key];
    const fits = typeof was === 'number' ? Number.isFinite(was) && typeof now === 'number' : typeof was === 'boolean' && typeof now === 'boolean';
    if (fits && was !== now) writes[key] = was;
  }
  return writes;
}
// (the switch makes at most two Undo steps on the Mac: the model with its slot, then the knobs)
const TONE_VERSION_UNDO = 2;

// A library command checked against the bound block before anything runs: '' = go on.
function toneLibraryRequest(request, state, store = '') {
  if (!['audition', 'load', 'use'].includes(request.action)) return '';
  if (!state.bound) return 'Select a NAM block in HX Edit, then try again.';
  if (request.targetVersion !== state.version) return 'The selected NAM block changed. Select the capture again for the current block.';
  // (slice 4-6: Load / Use of a version, or naming the block it plays in, as tone_view.js installPermanent; previews
  // of versions are not on the Mac)
  if (request.action === 'audition') {
    if (request.pedal === true || request.version !== undefined || request.model !== undefined) {
      return 'Versions do not play from this Mac yet: use the original capture.';
    }
    return typeof request.file === 'string' && request.file ? '' : 'No capture file to preview.';
  }
  // (slice 9-2: with a store number, the store's checks; without one, no IR slot goes to a block that plays store numbers)
  try {
    if (request.store !== undefined) toneStoreOf(request, store);
    else {
      toneVersionOf(request);
      if (store === 'lite' || (store === 'pedal' && request.version === 'pedal')) {
        return 'This Floor plays that capture from its capture store, not from a User IR slot. Put it on the Floor from the NAM library. Nothing was changed.';
      }
    }
  } catch (error) { return String(error.message); }
  return typeof request.identity === 'string' && /^[a-f0-9]{64}$/.test(request.identity) ? '' : 'Invalid library capture identity.';
}

// User IR 128 before a first preview (slice 2-2), as tone_view.js floorPreviewPlan and audition decide it with
// strictPreview: 128 is the preview slot and nothing else. slot: {busy (a TONE3000 import still running), unread
// (HX Edit's IR list not there: nam_view.js slotsRead), empty, name
// (what 128 holds), own (a name this editor gave one of its previews: ownPreviews), allowed (the player said to replace
// it: request.replace === 128), use (slotUse: 'used' | 'unused' | 'unknown')}. 'use' = upload at once; 'clear' = clear
// 128 first. Anything else is asked about once (the error's replace: TonePreview's question), and nothing is replaced
// while a block or snapshot of the loaded preset plays it.
function toneSlot128Plan(slot) {
  if (slot.busy) throw new Error('Wait for the current NAM import to finish.');
  // (HX Edit's IR list unread: "not empty, no name" is not "in use"; floorPreviewPlan's unread128, Floor run s71)
  if (slot.unread) throw new Error("HX Edit is not showing the Floor's IR slots right now, so slot 128 could not be checked. Nothing was uploaded: try the preview again in a moment.");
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
  // (slice 2-4: an IR list not read, the Floor unplugged or still loading, shows 128 empty: that is not "gone")
  if (!seen.ours && seen.unread) return {kind: 'stay', reason: 'list-unread', error: TONE_UNREAD};
  if (!seen.ours) {
    if (seen.empty) return {kind: 'gone', reason: 'already-empty'};
    return {kind: 'taken', reason: 'ownership-changed',
      notice: 'Slot 128 holds something else now, so the preview\'s clean-up left it and the block as they are.'};
  }
  if (!seen.same) {
    // (slice 2-3: a Close with the block not shown leaves the preview and its record; recovery gives the block back
    // once it is selected again, so the Close's note says that rather than "choose End preview")
    return {kind: 'stay', reason: 'not-restorable', error: seen.closing ? TONE_AWAY :
      'Preview remains in User IR 128. Return to the original NAM block and choose End preview.'};
  }
  if (!Number.isInteger(seen.original) || seen.original < 1 || seen.original > 127) {
    return {kind: 'stay', reason: 'no-origin',
      error: 'The preview target or slot ownership changed. End this preview before trying again.'};
  }
  if (seen.slot === seen.preview) return {kind: 'set'};
  if (seen.slot === seen.original) return {kind: 'back'};
  // (slice 2-3; restoreOwnedPreview's keep: the preview ended because the player moved the block off 128 (an Undo, a
  // Model change: model-left-preview), so the block keeps the capture it plays now)
  if (seen.left && Number.isInteger(seen.slot) && seen.slot >= 1 && seen.slot <= 127) {
    return {kind: 'kept', keep: seen.slot, reason: 'kept-new-capture'};
  }
  return {kind: 'stay', reason: 'block-edited',
    error: 'The original block was edited independently. Preview remains in User IR 128 for review.'};
}

// --- Previews that end by themselves, and recovery (slice 2-3) ---
// Slice 2-3 wrote a block's slot only through the Model control of the block shown, so a preview whose block is no
// longer shown ended once that block was shown again. Since slice 3-2 a typed target (target_binding_macos.js) ends it
// at once; TONE_AWAY and the wait stay for a preview without one (the binding missing or its capture refused).
const TONE_AWAY = 'The preview stays on that block in User IR 128 until you select it again: it then gets its own capture back.';
const TONE_ENDING = 'Restoring the previous block and clearing its preview…';
const TONE_DEVICE_SAVED = 'The preset was saved while this preview was playing, so the saved preset uses User IR 128. Nothing was restored or cleared.';
const TONE_SNAPSHOT_SETTLE = 400, TONE_CONTEXT_SETTLE = 1500;
// The editor's events after which the bound block is no longer the one the preview was put on (tone_view.js
// contextEvent, the snapshot recall apart: it keeps the preset's blocks).
const TONE_CONTEXT_EVENT = /^EditBuffer_(?:TargetDeviceChanged|DevicePresetChanged|PresetChanged|PresetContentsWillChange|HelixSignalFlowWillChange|HelixBlockAdded|HelixBlockRemoved)$/;

// Whether a requested automatic end runs now (from the layout poll). cleanup: {settleUntil, waiting, retryAt} or null;
// same: the bound block is the one shown; detached: the preset (or device, signal flow) changed since the preview.
// 'none' | 'wait' | 'run'.
function toneAutoEndStep(seen) {
  if (!seen.cleanup || seen.busy) return 'none';
  if (seen.now < (seen.cleanup.settleUntil || 0)) return 'wait';
  if (seen.detached || seen.same) return 'run';
  if (seen.cleanup.waiting && seen.now < (seen.cleanup.retryAt || 0)) return 'wait';
  return 'run';
}

// Releasing 128 when its block cannot be addressed (tone_view.js releaseDetachedPreview): after a preset change, or
// (away, Mac) with another block of the same preset shown. Cleared only while ours by name and unused by the loaded
// preset; an explicit End / Close with a NAM block selected that plays 128 sets it back to the original slot first
// (adoptable). step: {ours, empty, clearing, use (previewUse), adopting, adoptable, expired, away}. Kinds: 'done' (no
// note), 'taken' (notice), 'clear', 'adopt', 'wait', 'away' (the block still plays it: wait until it is shown),
// 'retained' (notice, reason).
function toneDetachedStep(step) {
  if (!step.ours && step.unread) {
    // (slice 2-4: an empty IR list is not "the preview is gone": wait for it to be read, or keep the preview)
    if (step.away) return {kind: 'away'};
    return step.expired ? {kind: 'retained', reason: 'list-unread', notice: TONE_UNREAD} : {kind: 'wait'};
  }
  if (!step.ours) {
    if (step.empty) return {kind: 'done'};
    return {kind: 'taken', reason: 'ownership-changed', notice: TONE_TAKEN};
  }
  if (step.clearing) {
    if (step.empty) return {kind: 'done'};
    return step.expired ? {kind: 'retained', reason: 'clear-not-confirmed',
      notice: 'Clearing User IR 128 was not confirmed after the preset changed.'} : {kind: 'wait'};
  }
  if (step.use === 'unused') return {kind: 'clear'};
  if (step.away) return {kind: 'away'};
  if (step.use === 'used' && !step.adopting && step.adoptable) return {kind: 'adopt'};
  if (!step.expired) return {kind: 'wait'};
  return step.use === 'used' ? {kind: 'retained', reason: 'still-referenced',
    notice: 'The preset changed while this preview was playing and still uses User IR 128. Select the NAM block that plays it, then choose End preview.'} :
    {kind: 'retained', reason: 'clear-refused',
      notice: 'The preset changed while this preview was playing. User IR 128 could not be checked, so it was kept.'};
}

// The preview on a block, kept in Floor memory while it plays (tone_view.js leftoverRecord): which block, the slot it
// had before, the preview's name in 128. null when it is not one.
function toneLeftoverRecord(value) {
  return value && [0, 1].includes(value.dsp) && typeof value.block === 'string' && /^block\d{1,2}$/.test(value.block) &&
    Number.isInteger(value.originalSlot) && value.originalSlot >= 1 && value.originalSlot <= 127 &&
    typeof value.name === 'string' && value.name.length > 0 && value.name.length <= 64 ?
    {dsp: value.dsp, block: value.block, originalSlot: value.originalSlot, name: value.name} : null;
}

// Recovery at the next launch (tone_view.js recoverLeftover), once the IR list shows the original slot and 128 still
// holds the recorded preview: the recorded block selected and on 128 → 'restore' (back to its own slot, then 128
// released); on another slot 1–127 → 'moved-on' (it keeps it; only 128 is released); anything else → 'wait'.
function toneRecoveryStep(record, selected) {
  if (!selected || selected.dsp !== record.dsp || selected.block !== record.block) return 'wait';
  if (selected.slot === 128) return 'restore';
  return Number.isInteger(selected.slot) && selected.slot >= 1 && selected.slot <= 127 ? 'moved-on' : 'wait';
}

// --- Unconfirmed uploads and the connection (slice 2-4; tone_view.js connectionChanged, orphanTransfer, quarantined) ---
const TONE_CONNECTION_REFRESHED = 'Connection refreshed. Select a NAM block to audition.';
const TONE_DEVICE_UNAVAILABLE = 'Device unavailable. Browsing is still available.';
// (the Mac's docked pane ends a preview by Close: End preview is the Workbench's, phase 3. Floor check 2-4)
const TONE_DISCONNECTED = 'The Floor was disconnected while this preview was playing. Reconnect it, then press Close: the block gets its own capture back.';
const TONE_RECONNECTED = 'The Floor\'s connection changed while this preview was playing. Press Close: the block gets its own capture back.';
const TONE_QUARANTINED = 'Preview cleanup needs attention. No new block will be changed.';
const TONE_OFFLINE_CLOSE = 'The Floor is not connected. The preview stays on its block in User IR 128: once the Floor is back, select that block and it gets its own capture back.';
const TONE_UNREAD = 'HX Edit has not read the Floor\'s IR list, so User IR 128 was not checked. The preview stays on its block: once the Floor is connected, select that block and it gets its own capture back.';
const TONE_TAKEN = 'Slot 128 holds something else now, so the preview\'s clean-up left it and the block as they are.';
const TONE_BUSY = 'HX Edit is still finishing the previous preview step. Try again in a moment.';

// A toneDeviceChange (the launcher's IOKit watch: {generation, ready, present}). last: {generation, present} as kept;
// state: the session or null. 'ignore' (not newer), 'baseline' (generation 0: the watch's start, nothing invalidated),
// 'changed' {present, quarantine (a preview or an unconfirmed upload is held), note (the page's line otherwise)}.
function toneConnectionChange(last, change, state) {
  if (!change || !Number.isInteger(change.generation) || change.generation <= last.generation) return {kind: 'ignore'};
  const present = change.ready === true && change.present === true;
  if (change.generation === 0) return {kind: 'baseline', present};
  const quarantine = !!state && (!!state.trial || !!state.orphan);
  return {kind: 'changed', present, quarantine,
    note: quarantine ? '' : present ? TONE_CONNECTION_REFRESHED : TONE_DEVICE_UNAVAILABLE};
}

// The page's line while the session is held (toneLibraryTarget).
function toneQuarantineText(state) {
  if (state.trial && state.trial.byName) return state.offline ? TONE_DISCONNECTED : TONE_RECONNECTED;
  return TONE_QUARANTINED;
}

// End / Close of a preview whose connection changed, by name as recovery goes (toneRecoveryStep). seen: {offline,
// read (the original slot's name shows), holds (128 holds the preview by name), empty (128 empty), record {dsp, block,
// originalSlot}, selected ({dsp, block, slot} or null)}. 'offline' | 'unread' | 'gone' | 'taken' (notice) | 'restore'
// (back to its own slot, then 128 released) | 'release' (it plays another capture: 128 only) | 'away' (not selected:
// recovery gives it back when it is) | 'typed' (slice 3-2: not selected, typed (its edit-buffer slot) 128: written back).
function toneConnectionEndStep(seen) {
  if (seen.offline) return {kind: 'offline'};
  if (!seen.read) return {kind: 'unread'};
  if (!seen.holds) return seen.empty ? {kind: 'gone'} : {kind: 'taken', notice: TONE_TAKEN};
  const step = toneRecoveryStep(seen.record, seen.selected);
  if (step === 'restore') return {kind: 'restore'};
  if (step === 'moved-on') return {kind: 'release'};
  // (slice 3-2: the recorded block not selected, read through the edit buffer: on 128 it is written back with setIndex;
  // on its own slot 1–127 only 128 is released; unread, it waits for recovery)
  const selectedRecord = seen.selected && seen.selected.dsp === seen.record.dsp && seen.selected.block === seen.record.block;
  if (!selectedRecord && seen.typed === 128) return {kind: 'typed'};
  if (!selectedRecord && Number.isInteger(seen.typed) && seen.typed >= 1 && seen.typed <= 127) return {kind: 'release'};
  return {kind: 'away'};
}

// Where a give-back goes (slice 3-2; tone_view.js restoreOwnedPreview): 'saved' (the preset was saved with the preview:
// nothing touched), 'detached' (the preset changed: releaseDetached), 'same' (the block shown: its Model control),
// 'typed' (not shown, its typed target valid: the edit buffer), 'away' (not shown, no target: slice 2-3's wait).
function toneGiveBackRoute(seen) {
  if (seen.deviceSaved) return 'saved';
  if (seen.detached) return 'detached';
  if (seen.same) return 'same';
  return seen.target ? 'typed' : 'away';
}

// What End / Close say of an upload HX Edit did not confirm (tone_view.js orphanTransfer). seen: {slot, holds (the slot
// holds the upload by name), empty, ended (a preview was ended with it)}.
function toneOrphanNotice(seen) {
  if (seen.slot === AUDITION_SLOT) {
    return seen.holds ? 'User IR 128 holds the preview HX Edit did not confirm. It is marked as ours, so the next preview replaces it.' :
      seen.empty ? 'HX Edit did not finish the preview\'s upload: User IR 128 is empty.' :
      'User IR 128 holds something else now, so it was left as it is.';
  }
  if (seen.holds) {
    return seen.ended ? `Preview ended. The completed library upload remains in User IR ${seen.slot}.` :
      `No preview is active. The completed library upload remains in User IR ${seen.slot}.`;
  }
  return seen.empty ? `HX Edit did not finish the upload to User IR ${seen.slot}: it is empty.` :
    `User IR ${seen.slot} holds something else now, so it was left as it is.`;
}

// Giving 128 back, the slot (slice 2-2; restoreOwnedPreview's poll after the block is back): cleared only while it
// still holds our preview and the loaded preset does not use it ('unknown' is asked again until the time is up).
// Otherwise it is kept, named as ours (ownPreviews), so the next preview replaces it: slotKept's sentence.
// step: {clearing (the Clear was sent), ours, empty, use (previewUse), expired}.
const TONE_KEPT_WHY = {used: 'another block or snapshot of this preset uses it.',
  unknown: 'HX Edit could not say whether this preset uses it.', refused: 'HX Edit did not take the Clear.',
  late: 'the Clear was not confirmed in time.', connection: 'the Floor\'s connection changed before it could be checked.'};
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

// Slice 3-1: what the typed binding (target_binding_macos.js) reads for the block a session binds, beside what the
// view reads (the Model control's slot, the preset tree's @model). Read-only, for the trace: 'agrees' | 'differs' |
// 'unread' (no binding, or it read nothing). typed: {slot, model} or null.
function toneTypedCheck(typed, slot, model) {
  if (!typed || !Number.isInteger(typed.slot) || typeof typed.model !== 'string') return 'unread';
  return typed.slot === slot && (model === null || typed.model === model) ? 'agrees' : 'differs';
}

// ---- Which block a TONE3000 preview plays on while the Workbench covers HX Edit (slice 3-6) -------------------------
// tone_view.js steerPreview, pagePick and chooseTarget, line for line, on the Mac's session state. HX Edit has a
// parameter view for its selected block only, and a preview binds, auditions and gives back through it, so the block
// that plays is still HX Edit's selected block. What the Workbench changes is WHICH block that is: the session's
// target, put there with a click on HX Edit's own chain (a selection: no undo step), while the Workbench keeps showing
// its own block. focus_view.js calls steer() with its reading on HX Edit's main thread.
//   target: the player's choice (the tray's chooser), else the Workbench's block when it is a NAM block, else the
//   preset's only NAM block; none with two or more and none picked (the tray asks).
// The choice lasts the session or until another preset loads (presetChanged). While a preview plays the target does
// not move. HX Edit's selection moved by itself (the Floor's knob, an add) is followed, not fought ("aside").
// host: session() (the session's state, null when none), busy() (a preview step or a command runs), held() (a preview
// or an unconfirmed upload is on a block), ending() (one is being given back), selected() ({dsp, id} of HX Edit's
// selected block or null), name(slot), send(message), publish(), unbind(state), now().
const TONE_PRESET_EVENT = /^EditBuffer_(?:TargetDeviceChanged|DevicePresetChanged|PresetChanged|PresetContentsWillChange)$/;
function createToneSteer(host) {
  let previewHold = null;            // {page, target}: HX Edit has the target selected, the Workbench shows page
  let steerClick = null;             // {dsp, id, at, tries}: the last click asked for, on HX Edit's chain
  let steerSeen, steerPicked = null, steerAside = false, steerSession = 0;
  const steerNames = new Map();
  let steerNamesAt = 0;
  const steerBlockNames = new Map(), steerBlockSlots = new Map();
  const sameBlock = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;
  const plainBlock = b => b ? {dsp: b.dsp, id: b.id} : null;
  const trace = fields => host.send({type: 'toneTrace', reason: 'preview-target', ...fields});
  function steerName(slot) {
    if (!Number.isInteger(slot)) return 'NAM';
    if (host.now() - steerNamesAt > 4000) { steerNames.clear(); steerNamesAt = host.now(); }
    if (!steerNames.has(slot)) {
      let name = '';
      try { name = host.name(slot) || ''; } catch (_) { name = ''; }
      steerNames.set(slot, name || 'NAM');
    }
    return steerNames.get(slot);
  }
  // A block's name: its capture's, kept per block while it plays a preview from slot 128 (which has no name of its own)
  function blockName(b) {
    const key = b.dsp + ':' + b.id;
    if (b.slot === AUDITION_SLOT && steerBlockNames.has(key)) return steerBlockNames.get(key);
    const name = steerName(b.slot);
    if (b.slot !== AUDITION_SLOT && name !== 'NAM') steerBlockNames.set(key, name);
    return name;
  }
  // (and its own slot: the Workbench names and pictures the block by it while it plays 128)
  function ownSlot(b) {
    const key = b.dsp + ':' + b.id;
    if (Number.isInteger(b.slot) && b.slot !== AUDITION_SLOT) steerBlockSlots.set(key, b.slot);
    return b.slot === AUDITION_SLOT ? steerBlockSlots.get(key) ?? null : b.slot;
  }
  function steer(reading) {
    // reading: {nams: [{dsp, id, slot}] (the preset's NAM blocks), cursor: {dsp, id} or null (the Workbench's own)}.
    // Returns {page, click}: the block the Workbench shows, and one to click on HX Edit's chain now (or null).
    const state = host.session();
    const at = reading && reading.cursor;
    const cursor = at && [0, 1].includes(at.dsp) && typeof at.id === 'string' ? {dsp: at.dsp, id: at.id} : null;
    if (state && state.id !== steerSession) {      // (a new session: what it first sees is where it starts)
      steerSession = state.id; steerSeen = cursor; steerAside = false; steerPicked = null; steerClick = null;
    }
    const moved = steerSeen !== undefined && (cursor ? !sameBlock(cursor, steerSeen) : !!steerSeen);
    const ours = (steerClick && sameBlock(cursor, steerClick)) ||
                 (steerPicked && sameBlock(cursor, steerPicked) && host.now() - steerPicked.at < 3000);
    steerSeen = cursor;
    if (moved && !ours && state) {
      trace({stage: 'moved-outside', cursor, held: previewHold});
      previewHold = null; steerAside = true; steerClick = null;
    }
    if (!state) {
      steerClick = null; steerPicked = null; steerAside = false;
      if (previewHold && !sameBlock(cursor, previewHold.target)) previewHold = null;   // (moved since: nothing to put back)
      if (!previewHold) return {page: cursor, click: null};
      // The session is over: HX Edit gets the Workbench's block back (after any give-back of a closing preview).
      if (host.ending && host.ending()) return {page: previewHold.page, click: null};
      const back = previewHold.page;
      previewHold = null;
      trace({stage: 'hold-back', block: back});
      return {page: back, click: back};
    }
    const nams = (reading.nams || []).filter(b => b && [0, 1].includes(b.dsp) && /^block\d{1,2}$/.test(b.id))
      .map(b => ({dsp: b.dsp, id: b.id, slot: Number.isInteger(b.slot) ? b.slot : null, lane: b.path === 1 ? 1 : 0,
                  position: Number.isInteger(b.position) ? b.position : null, name: blockName(b), own: ownSlot(b), enabled: b.enabled !== false,
                  pedal: b.pedal === true, light: b.light === true}));
    // (a NAM Pedal block plays pedal versions only, a NAM Lite 16 / 14 block lighter versions only: shown, never a target)
    const playable = nams.filter(b => !b.pedal);
    const page = previewHold ? previewHold.page : cursor;
    if (state.choice && !playable.some(b => sameBlock(b, state.choice))) state.choice = null;
    const own = playable.find(b => sameBlock(b, page));
    const target = steerAside ? own || null :
      (state.choice && playable.find(b => sameBlock(b, state.choice))) || own || (playable.length === 1 ? playable[0] : null);
    state.steer = {nams, target: target || null, ask: !steerAside && !target && playable.length > 1, none: !playable.length,
                   pedalOnly: !playable.length && nams.length > 0, aside: steerAside};
    let click = null;
    if (target && !sameBlock(target, cursor) && !host.busy() && !steerAside) {
      const again = steerClick && sameBlock(steerClick, target);
      if (!again || (host.now() - steerClick.at > 1500 && steerClick.tries < 3)) {
        steerClick = {dsp: target.dsp, id: target.id, at: host.now(), tries: again ? steerClick.tries + 1 : 1};
        click = plainBlock(target);
        previewHold = sameBlock(page, target) ? null : {page: plainBlock(page), target: plainBlock(target)};
        trace({stage: 'select', dsp: target.dsp, block: target.id, page: plainBlock(page), tries: steerClick.tries,
               chosen: !!state.choice});
      }
    } else if (target && sameBlock(target, cursor)) {
      steerClick = null;
      if (sameBlock(page, target)) previewHold = null;
    }
    state.steer.held = !!previewHold;
    host.publish();
    return {page, click};
  }
  function pagePick(pick) {
    // A block picked in the Workbench while a session is open. True when the Workbench only shows it and HX Edit keeps
    // the target selected; false when HX Edit selects it as before.
    const state = host.session();
    if (!state || !pick) return false;
    steerAside = false;
    const steered = state.steer, target = steered && steered.target;
    const asBefore = () => { steerPicked = {dsp: pick.dsp, id: pick.id, at: host.now()}; previewHold = null; return false; };
    if (!target || sameBlock(pick, target)) return asBefore();
    const nam = steered.nams.find(b => sameBlock(b, pick) && !b.pedal);
    if (nam && !host.busy()) {
      // a NAM block picked: the preview plays on it from now on (a selected NAM block wins)
      state.choice = plainBlock(nam);
      steerClick = null;
      trace({stage: 'picked-nam', dsp: nam.dsp, block: nam.id});
      return asBefore();
    }
    // another block, or a NAM block while a preview plays: the Workbench shows it, the target stays selected in HX Edit
    previewHold = {page: plainBlock(pick), target: plainBlock(target)};
    trace({stage: 'page-only', page: previewHold.page, target: previewHold.target, playing: host.busy()});
    return true;
  }
  function choose(request) {
    // The tray's "Which block?" (the command target: {dsp, block}). Throws Windows' sentences.
    const state = host.session();
    if (!state) throw new Error('This TONE3000 selection is no longer active.');
    if (host.held()) throw new Error('Stop the preview first, then choose the block it plays on.');
    const nam = (state.steer?.nams || []).find(b => b.dsp === request.dsp && b.id === request.block);
    if (!nam) throw new Error('That block is not one of this preset’s NAM blocks now.');
    if (nam.pedal) throw new Error(nam.light ? 'That is a NAM Lite 16 / 14 block: it plays lighter versions only.' :
      'That is a NAM Pedal block: it plays pedal versions only.');
    state.choice = plainBlock(nam);
    steerClick = null; steerAside = false;
    // (bound to another block, nothing playing: unbound until HX Edit has the chosen one selected and it is bound)
    if (state.bound && !sameBlock(host.selected(), nam)) host.unbind(state);
    state.steer = {...state.steer, target: nam, ask: false};
    trace({stage: 'chosen', dsp: nam.dsp, block: nam.id});
    host.publish();
  }
  function aim() {
    const state = host.session();
    return state && state.steer && state.steer.target ? plainBlock(state.steer.target) : null;
  }
  function presetChanged() {
    // Another preset: the block chosen was this preset's, and the Workbench follows HX Edit.
    const state = host.session();
    if (!previewHold && !(state && state.choice)) return;
    if (state) state.choice = null;
    previewHold = null; steerClick = null; steerAside = false; steerSeen = undefined;
  }
  return {steer, pagePick, choose, aim, presetChanged};
}

// A session aimed at another block does not bind the block HX Edit has selected (tone_view.js autoBindSelected's aim):
// the Workbench's click puts the aimed one there. seen: {dsp, id, key} or null; state: the session. True = bind as before.
function toneSteerAllows(aim, seen, state) {
  if (!aim || !seen) return true;
  if (aim.dsp === seen.dsp && aim.id === seen.id) return true;
  return !!(state && state.bound && state.valid && seen.key !== undefined && seen.key === state.key);
}

// The preview's own undo steps (slice 3-6; tone_view.js restoreOwnedPreview's finish and audition's taint), for the
// Workbench's Undo (one step over a preview's two) and its unsaved mark. A preview that ended with its block back on
// its own capture: from (HX Edit's undo index before the first preview of the session's run), to (after the give-back);
// tainted when anything else was changed in between. previewEnded: the last End / Close / automatic end nothing else
// touched. chain: where the next preview should start (undoAfter + 1); one starting elsewhere taints the run.
function tonePreviewBack(back) {
  if (back.keep !== back.original || !Number.isInteger(back.from)) return {steps: null, ended: null, chain: null};
  const steps = Number.isInteger(back.after) && back.after !== back.from ?
    {from: back.from, to: back.after, tainted: !!back.tainted, context: back.context, at: back.now} : null;
  const chained = Number.isInteger(back.undoAfter);
  const ended = chained && ['end', 'close', 'autoEnd'].includes(back.action) && !back.tainted ?
    {from: back.from, to: back.undoAfter + 1, at: back.now} : null;
  return {steps, ended, chain: chained ? back.undoAfter + 1 : null};
}
function tonePreviewStepsAdd(list, steps) {
  return list.filter(s => s.context === steps.context && !(s.from === steps.from && s.to === steps.to))
    .concat([steps]).slice(-16);
}
// A preview starting at undo index before: tainted when the run's last one did not end there (chain), or, for the
// run's first, never.
function tonePreviewTaint(from, chain, before) {
  return before !== (chain ?? from);
}

// Level presets' Mac adapter (slice 4-4): what level_view.js's createLevelView asks of HX Edit, from the typed binding
// (target_binding_macos.js editBufferRead / editBufferWrite / saveEditBufferTo) and the editor HX Edit's views use.
// parts: {binding, editor() (toneEditor's, or null), presetHeader, connection, transferActive, savedAt}. The editor's
// refusals are Windows' sentences (tone_view.js levelEditor).
function toneLevelNative(parts) {
  const {binding} = parts;
  return {
    editor() {
      const editor = parts.editor();
      if (!editor || (typeof editor.isNull === 'function' && editor.isNull())) throw new Error('Select a block in HX Edit first.');
      if (!binding || !binding.editorReady(editor)) {
        throw new Error('This HX Edit does not match the reviewed build; level matching is unavailable.');
      }
      return editor;
    },
    get: (editor, dsp, group, key) => binding.editBufferRead(editor, dsp, group, key),
    set: (editor, dsp, group, key, value, flags) => binding.editBufferWrite(editor, dsp, group, key, value, flags),
    canSave: editor => !!binding && binding.editorReady(editor) && typeof binding.saveEditBufferTo === 'function',
    save: (editor, uri) => binding.saveEditBufferTo(editor, uri),
    presetHeader: () => parts.presetHeader(),
    connection: () => parts.connection(),
    transferActive: () => !!parts.transferActive(),
    savedAt: () => parts.savedAt(),
  };
}

// HX Edit 3.82 arm64. All editor calls and WebKit work run on the AppKit thread.
// binding: target_binding_macos.js's (slice 3-1), or null when it did not install.
function installToneMac(nam, options = {}, binding = null) {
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
  // (slice 9-2: a block whose Model is a store number has no IR slot control, so nam.modelSlot() says nothing for it: its
  // number is read from the edit buffer. null: not such a Floor, not such a block, or unreadable)
  const store = toneStoreKind(options);
  function storeSlotAt(editor, dsp, block) {
    if (!store || !binding) return null;
    try { return toneStoreSlot(store, {model: binding.peekModel(editor, dsp, block)?.model, slot: binding.peekSlot(editor, dsp, block)}); }
    catch (_) { return null; }
  }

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

  // The preview playing on a block, kept by the launcher (Floor memory) so the next launch can put the block back
  // (slice 2-3; tone_view.js rememberPreview, forgetPreview, recoverLeftover).
  let leftover = toneLeftoverRecord(options.leftoverPreview);
  let leftoverError = '';
  function forgetPreview(reason) {
    if (!leftover) return;
    leftover = null;
    send({type: 'tonePreviewState', state: null});
    if (reason) send({type: 'toneTrace', reason: 'leftover-preview', stage: reason});
  }

  let active = null;
  let nextSession = 0, nextAutomatic = 0;
  // Goes up with each preset, device, signal-flow or block add / remove change any model selector hears (tone_view.js
  // contextVersion): a preview put on a block under another value is detached from it.
  let contextVersion = 0;
  // The Floor's connection as the launcher's IOKit watch last told it (slice 2-4; toneDeviceChange): generation -1
  // until the watch's start (generation 0, the baseline).
  let connection = {generation: -1, present: true};
  // The model controller of the block selected in HX Edit (setupModelList runs for each selected block): what a library
  // session binds (slice 6-4). NULL once its view goes.
  let selectedController = NULL;
  // Level presets (slice 4-4): level_view.js with the Mac's adapter, made at first use; when the Floor last confirmed
  // a save
  let levelView = null, levelSavedAt = 0;
  function levelAction(request) {
    if (!levelView) {
      levelView = createLevelView(toneLevelNative({
        binding, editor: () => toneEditor(selectedController, editorOf),
        presetHeader: () => nam.presetHeader(), connection: () => connection.generation,
        transferActive: () => !!active && !!(active.trial || active.orphan), savedAt: () => levelSavedAt,
      }));
    }
    return levelView.action(request);
  }
  // The preview's own undo steps and the last preview nothing else touched (slice 3-6; focus_view.js previewSteps,
  // previewEnded): the Workbench's Undo steps over a preview's two as one, and its unsaved mark does not count them.
  let previewStepsList = [], previewEnd = null;
  // (slice 3-6; tone_view.js afterRestore: an End leaves the session unbound with a new version, so a command meant for
  // the block before is refused; the next poll binds the selected block again)
  function unbindSession(state) {
    Object.assign(state, {bound: false, valid: false, key: '', version: state.version + 1});
  }
  const heldPreview = state => !!state && !!(state.trial || state.orphan || state.quarantine || state.cleanup || state.retained);
  // Which block a preview plays on while the Workbench covers HX Edit (slice 3-6, createToneSteer)
  const steer = createToneSteer({
    session: () => (active && !active.abandoned ? active : null),
    held: () => heldPreview(active),
    busy: () => {
      if (heldPreview(active) || (active && active.busy)) return true;
      try { return !!nam.importBusy(); } catch (_) { return false; }
    },
    ending: () => !!active && !!(active.trial || active.cleanup),
    selected: () => {
      try { return selectedController.isNull() ? null : {dsp: dspOf(selectedController), id: blockOf(selectedController)}; }
      catch (_) { return null; }
    },
    name: slot => nam.profileLabel(slot) || nam.slotName(slot),
    send: message => send(message),
    publish: () => { if (active) publishTarget(active); },
    unbind: unbindSession,
    now: () => Date.now(),
  });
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

  macAttach(at('__ZN27HXModelSelectViewController14setupModelListEPKN14HXModelCatalog11CategoryObjEiPKNS0_8ModelObjEb'), { // HXModelSelectViewController::setupModelList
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

  macAttach(at('__ZN27HXModelSelectViewController17onViewWillDestroyEv'), { // HXModelSelectViewController::onViewWillDestroy
    onEnter(args) {
      if (args[0].equals(selectedController)) selectedController = NULL;
      if (active && args[0].equals(active.controller)) active.valid = false;
      // (the pane goes out of sight only with the view it docks in: the bound block's view going is a new selection)
      if (active && active.owner && !active.owner.isNull() && args[0].equals(active.owner)) active.panel = NULL;
    },
  });
  macAttach(at('__ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant'), { // HXModelSelectViewController::handleEdLibNotification
    onEnter(args) {
      let event;
      try { event = string(args[1]); } catch (_) { return; }
      // (every open model selector hears these, whichever block is selected: slice 2-3)
      if (TONE_CONTEXT_EVENT.test(event)) contextVersion++;
      if (TONE_PRESET_EVENT.test(event)) steer.presetChanged();   // (slice 3-6: the choice was this preset's)
      if (event === 'EditBuffer_PresetSavedToDevice') levelSavedAt = Date.now();   // (slice 4-4: Level's Save, or any)
      const state = active;
      if (!state) return;
      if (state.trial) {
        // A preview playing ends by itself (slice 2-3; tone_view.js invalidate): after a snapshot recall on the same
        // block, after a preset (device, signal flow) change detached from it. A save of the preset keeps it.
        // (slice 2-4: the Floor's connection changed, whichever of HX Edit and the launcher's watch says it first: the
        // session is held, and End / Close give the preview back by name)
        if (event === 'EditBuffer_TargetDeviceChanged') connectionLost(state, 'device-changed');
        else if (event === 'EditBuffer_PresetSavedToDevice') state.deviceSaved = true;
        else if (event === 'EditBuffer_HelixSnapshotWillChange') requestCleanup(state, 'snapshot-changed', TONE_SNAPSHOT_SETTLE);
        else if (TONE_CONTEXT_EVENT.test(event)) {
          state.valid = false;
          requestCleanup(state, event, TONE_CONTEXT_SETTLE);
        }
        return;
      }
      if (!args[0].equals(state.controller)) return;
      if (/^EditBuffer_(?:TargetDeviceChanged|DevicePresetChanged|PresetChanged|HelixSnapshotWillChange|PresetSavedToDevice)$/.test(event)) {
        state.valid = false;
      }
    },
  });

  // A preview that ends by itself (slice 2-3; tone_view.js invalidate): asked once (the first reason kept), run by the
  // layout poll once the native change has settled (watchPreview). Preview is off meanwhile (a new version).
  function requestCleanup(state, by, settle = 0) {
    if (!state.trial || state.quarantine) return;   // (slice 2-4: a held session waits for End / Close)
    const now = Date.now();
    if (state.cleanup) {
      state.cleanup.settleUntil = Math.max(state.cleanup.settleUntil, now + settle);
      return;
    }
    state.cleanup = {by, settleUntil: now + settle, waiting: false, retryAt: 0};
    state.version += 1;
    send({type: 'toneTrace', reason: 'navigation-target-invalidated', by, preview: true,
      sameContext: state.context === contextVersion});
  }

  // A preview (or an unconfirmed upload) whose Floor connection changed (slice 2-4; tone_view.js connectionChanged with
  // a transfer): the session is held, no automatic end, no new edit, until End or Close give the preview back by name
  // (releaseByName). JS state only: it also runs on Frida's message thread.
  function connectionLost(state, by) {
    if (state.trial) state.trial.byName = true;
    Object.assign(state, {quarantine: true, valid: false, bound: false, key: '', version: state.version + 1});
    state.cleanup = null;
    send({type: 'toneTrace', reason: 'preview-quarantine', stage: 'connection', by, preview: !!state.trial,
      orphan: !!state.orphan});
  }

  // The launcher's connection watch (slice 2-4; tone_view.js listenConnection and connectionChanged): on Frida's message
  // thread, so JS state only. A change unbinds the session (the next selection binds again); with a preview or an
  // unconfirmed upload it is held.
  function listenConnection() {
    recv('toneDeviceChange', ({payload}) => {
      const state = active;
      const step = toneConnectionChange(connection, payload, state);
      if (step.kind !== 'ignore') {
        connection = {generation: payload.generation, present: step.present};
        if (state) state.offline = !step.present;
        if (step.kind === 'changed') {
          contextVersion++;
          selectedController = NULL;
          if (state && step.quarantine) connectionLost(state, 'connection-changed');
          else if (state) {
            Object.assign(state, {valid: false, bound: false, key: '', version: state.version + 1,
              connectionNote: step.note});
          }
        }
        send({type: 'toneTrace', reason: 'connection-change', generation: payload.generation, present: step.present,
          ready: payload.ready === true, session: !!state, preview: !!state?.trial, quarantined: !!state?.quarantine});
      }
      listenConnection();
    });
  }

  // On HX Edit's thread, from the layout poll while no command runs (so a move it sees is the player's, not one of
  // ours): an Undo or Model change that leaves the bound block off 128 for 300 ms (tone_view.js watchPreviewLeft), or
  // the bound block no longer shown, asks for the end; a requested end runs when toneAutoEndStep says so.
  function watchPreview(state) {
    if (!state.trial || state.busy || state.quarantine) { state.leftSince = 0; return; }
    if (!sameTarget(state) && state.context === contextVersion) {
      // (the bound block shown again, perhaps under a new controller: the same place and block key, same preset)
      let seen = null;
      try { seen = readSelected(); } catch (_) { seen = null; }
      if (seen && seen.position + '|' + seen.block === state.key) {
        Object.assign(state, {controller: seen.controller, editor: seen.editor, valid: true});
      }
    }
    const same = sameTarget(state), detached = state.context !== contextVersion;
    // (a preview kept after its end could not run waits for End / Close, as Windows' quarantine: not asked again here)
    if (!state.cleanup && !state.retained && state.undoAfter !== undefined) {
      if (detached) requestCleanup(state, 'context-changed', TONE_CONTEXT_SETTLE);
      else if (!same) requestCleanup(state, 'selection-changed');
      else {
        const slot = nam.modelSlot(), now = Date.now();
        if (!Number.isInteger(slot) || slot === state.trial.slot) state.leftSince = 0;
        else if (!state.leftSince) state.leftSince = now;
        else if (now - state.leftSince >= 300) {
          state.leftSince = 0;
          send({type: 'toneTrace', reason: 'preview-left', slot, previewSlot: state.trial.slot});
          requestCleanup(state, 'model-left-preview');
        }
      }
    }
    if (toneAutoEndStep({cleanup: state.cleanup, busy: state.busy, now: Date.now(), same, detached}) !== 'run') return;
    state.busy = true;
    autoEnd(state, {action: 'autoEnd', id: --nextAutomatic, session: state.id})
      .catch(error => send({type: 'toneError', message: String(error.message)}));
  }

  async function followLayout(state) {
    while (active === state) {
      await sleep(125);
      await main(() => {
        if (active !== state) return;
        if (!state.workbench) {              // (4-5b: the Workbench's session has no pane to place)
          const layout = bounds(state.panel);
          const value = JSON.stringify(layout);
          if (value !== state.layout) {
            state.layout = value;
            send({type: 'toneBounds', session: state.id, bounds: layout});
          }
        }
        if (state.navigation) {
          watchPreview(state);
          bindLibrary(state);
        }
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
    let slot = nam.modelSlot(), stored = false;      // (a slot only while a NAM block's Model is shown)
    if (!Number.isInteger(slot) && store) {          // (slice 9-2: store: slot is the block's store number)
      slot = storeSlotAt(editor, dspOf(controller), blockOf(controller));
      stored = slot !== null;
    }
    if (!Number.isInteger(slot) || slot < 1 || slot > 128) return null;
    return {controller, editor, position: positionOf(controller), block: blockOf(controller), slot, store: stored};
  }
  function typedRead(editor, dsp, block) {
    // (slice 3-1: the binding's own read of the block, for the trace; nothing acts on it yet)
    if (!binding) return null;
    try {
      const seen = binding.peekModel(editor, dsp, block);
      return seen ? {slot: binding.peekSlot(editor, dsp, block), model: seen.model, index: seen.index} : null;
    } catch (_) { return null; }
  }
  function bindLibrary(state) {
    let seen = null;
    try { seen = readSelected(); } catch (_) { seen = null; }
    // (slice 3-6: a session aimed at another block waits for HX Edit to select that one, as autoBindSelected)
    if (seen && !toneSteerAllows(steer.aim(), {dsp: dspOf(seen.controller), id: seen.block,
      key: seen.position + '|' + seen.block}, state)) seen = null;
    const changed = toneLibraryBind(state, seen);
    if (changed) {
      if (seen) state.connectionNote = '';   // (slice 2-4: the connection's line stays until a block binds)
      state.controller = seen ? seen.controller : NULL;
      state.editor = seen ? seen.editor : NULL;
      state.blockSlot = null;
      state.blockModel = null;
      state.storeTarget = !!seen && seen.store;
    }
    if (seen && state.bound && !state.busy && !state.trial && sameTarget(state)) {
      state.index = undoIndex(state.editor);   // (the player's own edits since: the next command starts from here)
      let name = '';
      try { name = nam.profileLabel(seen.slot) || ''; } catch (_) { name = ''; }
      state.label = toneLibraryLabel(state.block, name, seen.slot, seen.store);
      // (its model is read from the preset when the block or its slot changes, not on every poll: the command reads it
      // again before a preview)
      if (changed || state.blockSlot !== seen.slot || state.storeTarget !== seen.store) {
        state.blockSlot = seen.slot;
        state.storeTarget = seen.store;
        state.blockModel = modelOf(seen.controller);
        const typed = typedRead(seen.editor, dspOf(seen.controller), seen.block);
        send({type: 'toneTrace', reason: 'navigation-target', stage: changed ? 'bound' : 'slot', version: state.version,
          dsp: dspOf(seen.controller), slot: seen.slot, store: seen.store, model: state.blockModel, typed,
          typedCheck: toneTypedCheck(typed, seen.slot, state.blockModel)});
      }
    } else if (changed && !seen) {
      send({type: 'toneTrace', reason: 'navigation-target', stage: 'unbound', version: state.version});
    }
    publishTarget(state);
  }
  function publishTarget(state) {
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

  function startSession(panel, owner, library, place = null, page = '') {
    // On HX Edit's UI thread. One session at a time, for the library page and the TONE3000 catalog alike. place: the
    // Workbench's lower panel (slice 3-6); the pane then follows the panel only once TonePreview lets it (Classic: its
    // first poll reports the panel, so the pane goes back over HX Edit's own). page 'level': the Level page (4-5b).
    const layout = bounds(panel);
    const message = toneLibraryOpen(active, windowNumber().toNumber(), layout, nextSession + 1, library, place, page);
    if (message.type === 'toneStart') {
      active = {id: ++nextSession, navigation: true, library, controller: NULL, editor: NULL, panel, owner,
        layout: place ? '' : JSON.stringify(layout), valid: false, bound: false, version: 0, ends: 0, published: '',
        quarantine: false, orphan: null, offline: !connection.present, connectionNote: '', queuedClose: null};
      nam.browserSession(true);
    }
    send(message);
    if (message.type !== 'toneStart') return;
    bindLibrary(active);                   // (its first target right after its start, as tone_view.js openBrowser)
    followLayout(active);
  }
  function startWorkbench(page) {
    // On HX Edit's UI thread (slice 4-5b): the Workbench's windowless session; no panel, nothing to follow but the block
    const message = toneWorkbenchOpen(active, windowNumber().toNumber(), nextSession + 1, page);
    if (message.type === 'toneStart') {
      active = {id: ++nextSession, navigation: true, library: true, workbench: true, headless: true, controller: NULL,
        editor: NULL, panel: NULL, owner: NULL, layout: '', valid: false, bound: false, version: 0, ends: 0,
        published: '', quarantine: false, orphan: null, offline: !connection.present, connectionNote: '',
        queuedClose: null};
      nam.browserSession(true);
    }
    send(message);
    if (message.type !== 'toneStart') return;
    bindLibrary(active);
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
      if (audition) {
        state.trial = transfer;
        state.context = contextVersion;   // (slice 2-3: a preset change from here on detaches the preview)
        state.dsp = dspOf(state.controller);   // (slice 2-4: the block, for a give-back by name)
      }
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
      await main(() => {
        nam.release(transfer);
        if (audition && state.trial === transfer) state.trial = null;   // (never started: nothing to give back)
      });
      throw error;
    }
    if (loaded) {
      await main(() => {
        nam.release(transfer);
        if (audition) state.trialName = loaded;   // (slice 2-4: 128's name, for a give-back by name)
      });
      return transfer;
    }
    // (slice 2-4; tone_view.js awaitImport: an import HX Edit did not confirm is kept as the orphan and holds the session
    // until End / Close. The gate's import is let go, as finishTransfer, so the next one is not refused as busy; an
    // audition's preview was never applied, so the block has nothing to give back)
    await main(() => {
      nam.release(transfer);
      if (audition && state.trial === transfer) state.trial = null;
      state.orphan = {slot, transfer};
      state.quarantine = true;
      state.version += 1;
      send({type: 'toneTrace', reason: 'preview-quarantine', stage: 'unconfirmed', slot, audition: !!audition});
    });
    throw new Error(`HX Edit did not confirm the import. Check User IR ${slot} before retrying.`);
  }

  async function apply(state, transfer, audition) {
    // (on the bound NAM block only: since slice 2-1 no block is inserted and no model switched, as Windows' strict mode)
    const original = await main(() => {
      requireTarget(state);
      const slot = nam.modelSlot();
      if (audition) {
        state.originalSlot = slot;
        captureTarget(state, slot);   // (slice 3-2: the block, addressable when it is no longer shown)
      }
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

  // The previewed block as a typed target (slice 3-2; tone_view.js captureTarget): on HX Edit's main thread, before the
  // preview plays, while its Model control is the one shown. null when the binding is missing or refuses it (the
  // give-back then waits for the block, as in slice 2-3).
  function captureTarget(state, slot) {
    if (state.target && binding) binding.release(state.target);
    state.target = null;
    if (!binding || !Number.isInteger(slot) || slot < 1 || slot > 127) {
      send({type: 'toneTrace', reason: 'typed-target', stage: 'unavailable', why: binding ? 'slot' : 'no-binding'});
      return;
    }
    try {
      state.target = binding.capture(state.controller, nam.nativeModel(), {context: contextVersion, slot});
      send({type: 'toneTrace', reason: 'typed-target', stage: 'captured', dsp: state.target.dsp, originalSlot: slot});
    } catch (error) {
      state.target = null;
      send({type: 'toneTrace', reason: 'typed-target', stage: 'unavailable', why: String(error.message)});
    }
  }

  // What the preview's clean-up did, for trace.log (tone_view.js cleanupTrace's fields; no names).
  function cleanupTrace(state, request, stage, observed = null, rejection = null) {
    send({type: 'toneTrace', reason: 'preview-cleanup', stage, session: state.id, action: request.action,
      originalSlot: state.originalSlot ?? null, previewSlot: state.trial?.slot ?? null, observedSlot: observed, rejection,
      source: request.action === 'autoEnd' ? state.cleanup?.by ?? null : request.action});
  }

  // The preview has ended (the block plays its own capture again, or 128 went its own way): forget it, and its record
  // in Floor memory (nothing is left for the next launch to recover).
  function endTrial(state, keepRecord = false) {
    nam.stopPreview();
    if (state.trial) nam.release(state.trial);
    state.trial = null;
    state.trialName = '';
    state.undoAfter = undefined;
    state.restored = false;
    state.deviceSaved = false;
    if (state.target && binding) binding.release(state.target);   // (slice 3-2)
    state.target = null;
    // (slice 2-4: a preview whose block is not selected after a connection change is left to recovery, record and all)
    if (!keepRecord) forgetPreview();
  }

  // A preview playing: its record for the next launch (tone_view.js rememberPreview), and its name as ours.
  function rememberPreview(state, transfer) {
    const record = toneLeftoverRecord({dsp: dspOf(state.controller), block: state.block,
      originalSlot: state.originalSlot, name: nam.previewName(transfer)});
    if (!record) {
      send({type: 'toneTrace', reason: 'leftover-preview', stage: 'not-recorded', dsp: dspOf(state.controller),
        blockKey: /^block\d{1,2}$/.test(state.block || ''), originalSlot: state.originalSlot ?? null});
      ownPreview(nam.previewName(transfer));
      return;
    }
    leftover = record;
    ownPreview(record.name);
    send({type: 'tonePreviewState', state: record});
    watchLeftover();   // (it waits while this preview plays: recovery is for a preview its session no longer holds)
  }

  // A preview whose block cannot be addressed (slice 2-3; tone_view.js releaseDetachedPreview): after a preset change,
  // or with another block of the same preset shown (away: the cleanup then waits for the block when it still plays
  // 128). Returns the note ('' none); throws the kept preview's sentence (error.retained), or error.away.
  async function releaseDetached(state, request, trial, away) {
    const explicit = request.action === 'end' || request.action === 'close';
    const deadline = Date.now() + (away ? 0 : explicit ? 6000 : 4000);
    let clearing = false, adopting = false;
    for (;;) {
      const expired = Date.now() >= deadline;
      const step = await main(() => {
        // (slice 2-4: the connection changed while this ran: kept, End / Close go by name)
        if (trial.byName) return {kind: 'retained', reason: 'connection-changed', notice: TONE_RECONNECTED};
        const ours = !!nam.previewName(trial), empty = !ours && nam.previewSlotEmpty(trial);
        const unread = !ours && !nam.slotName(state.originalSlot);
        let adoptable = false;
        if (explicit && ours && !clearing && !adopting) {
          // (a NAM block selected that plays 128: only blocks reading 128 can be playing our preview)
          let seen = null;
          try { seen = readSelected(); } catch (_) { seen = null; }
          adoptable = !!seen && seen.slot === trial.slot && Number.isInteger(state.originalSlot) &&
            state.originalSlot >= 1 && state.originalSlot <= 127;
        }
        const next = toneDetachedStep({ours, empty, unread, clearing, use: ours && !clearing ? nam.previewUse(trial) : null,
          adopting, adoptable, expired, away});
        if (next.kind === 'adopt') {
          cleanupTrace(state, request, 'restore-selected', trial.slot);
          adopting = nam.setSlot(state.originalSlot);
          return adopting ? {kind: 'wait'} : {kind: 'retained', reason: 'restore-rejected',
            notice: 'The selected block rejected restoration. Preview remains in User IR 128.'};
        }
        if (next.kind === 'clear') {
          if (!nam.clearPreview(trial)) {
            return {kind: 'retained', reason: 'clear-refused', notice: 'User IR 128 could not be cleared after the preset changed. It was kept.'};
          }
          clearing = true;
          return {kind: 'wait'};
        }
        return next;
      });
      if (step.kind === 'wait') { await sleep(75); continue; }
      if (step.kind === 'away') {
        const error = new Error(TONE_AWAY);
        error.away = true;
        throw error;
      }
      if (step.kind === 'retained') {
        cleanupTrace(state, request, 'retained', null, step.reason);
        const error = new Error(step.notice);
        error.retained = true;
        throw error;
      }
      cleanupTrace(state, request, step.kind === 'done' ? 'completed-detached' : 'slot-taken', null, step.reason || null);
      await main(() => endTrial(state));
      return step.notice || '';
    }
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
        // (slice 2-4: the block is back, but the connection changed before 128 was checked: kept, named as ours)
        if (trial.byName) return toneSlotKept('connection-changed', TONE_KEPT_WHY.connection);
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

  // The block back on a capture after a preview (slice 3-6; tone_view.js restoreOwnedPreview's finish): the preview's
  // steps kept for the Workbench, while undoAfter (the index the preview played at) is still known.
  function previewBack(state, request, keep) {
    const back = tonePreviewBack({from: state.previewFrom, tainted: state.previewTainted, undoAfter: state.undoAfter,
      keep, original: state.originalSlot, after: state.index, action: request.action, context: contextVersion,
      now: Date.now()});
    if (back.steps) {
      previewStepsList = tonePreviewStepsAdd(previewStepsList, back.steps);
      send({type: 'toneTrace', reason: 'preview-steps', from: back.steps.from, to: back.steps.to,
        tainted: back.steps.tainted, kept: previewStepsList.length});
    }
    if (back.chain !== null) state.previewChain = back.chain;
    if (back.ended) previewEnd = back.ended;
  }
  function endRun(state) {
    Object.assign(state, {previewFrom: undefined, previewChain: undefined, previewTainted: false});
  }

  // Giving User IR 128 back (slice 2-2; tone_view.js restoreOwnedPreview): the bound block goes back to its own slot as
  // a new edit (no HX Edit Undo: the player's edits since stay), then 128 is released (release128). Close, End and the
  // next tone run it. Returns the note for the page ('' none); throws, the preview kept, when the block cannot be
  // brought back.
  async function restore(state, request) {
    const trial = state.trial;
    if (!trial) return '';
    // (slice 2-4: a preview whose Floor connection changed goes by name, as recovery: its transfer says nothing now)
    if (trial.byName) return releaseByName(state, request, trial);
    // (slice 2-3: a preset saved on the Floor with the preview in it keeps 128 as it is; a preview whose block is
    // detached, or not shown on an automatic end, is released without the block: releaseDetached)
    const where = await main(() => toneGiveBackRoute({deviceSaved: state.deviceSaved,
      detached: state.context !== contextVersion, same: sameTarget(state), target: typedTarget(state)}));
    if (where === 'saved') {
      cleanupTrace(state, request, 'retained', null, 'preset-saved');
      const error = new Error(TONE_DEVICE_SAVED);
      error.retained = true;
      throw error;
    }
    if (where === 'detached') return releaseDetached(state, request, trial, false);
    if (where === 'typed') return restoreTyped(state, request, trial);
    if (where === 'away' && request.action === 'autoEnd') return releaseDetached(state, request, trial, true);
    const left = request.action === 'autoEnd' && state.cleanup?.by === 'model-left-preview';
    const start = await main(() => {
      const ours = !!nam.previewName(trial);
      const unread = !ours && !nam.slotName(state.originalSlot);   // (slice 2-4: an empty list is not "gone")
      const same = sameTarget(state);
      const slot = same ? nam.modelSlot() : null;
      const step = toneGiveBack({ours, unread, empty: !ours && nam.previewSlotEmpty(trial), same, slot, preview: trial.slot,
        original: state.originalSlot, left, closing: request.action === 'close'});
      cleanupTrace(state, request, 'observed', slot, step.reason || null);
      if (step.kind === 'set' && !nam.setSlot(state.originalSlot)) {
        return {kind: 'stay', reason: 'restore-rejected', error: 'The previous block rejected restoration. Preview remains in User IR 128.'};
      }
      if (step.kind === 'gone' || step.kind === 'taken') endTrial(state);
      return step;
    });
    if (start.kind === 'gone' || start.kind === 'taken') return start.notice || '';
    if (start.kind === 'stay') throw new Error(start.error);
    // The capture the block ends on: its own, or the one it plays now when the player moved it off 128 ('kept').
    const keep = start.kind === 'kept' ? start.keep : state.originalSlot;
    // (HX Edit updates the Model control through a later editor notification)
    const back = await until(() => {
      if (!sameTarget(state)) throw new Error('The target context changed during cleanup. Preview was retained.');
      if (nam.modelSlot() !== keep) return false;
      state.index = undoIndex(state.editor);   // (the block back is a new edit: the next command starts from here)
      state.restored = true;
      return true;
    }, 3500);
    if (!back) throw new Error('The previous block did not confirm its original capture. Preview was retained.');
    cleanupTrace(state, request, start.kind === 'kept' ? 'kept-new-capture' : 'restore-accepted', keep);
    previewBack(state, request, keep);
    const released = await release128(state, request, trial, 6000);
    await main(() => endTrial(state));
    return released.notice || '';
  }

  // The typed target still valid in this context (slice 3-2): its bound block is read through the edit buffer.
  function typedTarget(state) {
    return !!(binding && state.target && state.target.valid === true && state.target.context === contextVersion);
  }

  // Giving 128 back on a block not shown (slice 3-2; tone_view.js restoreOwnedPreview with its typed target): the block
  // read and written through the edit buffer (binding.restore: refused unless it still reads 128 with its engine and
  // value type), confirmed by its typed read, then 128 released as for the block shown. Returns the note; throws, the
  // preview kept, as restore does.
  async function restoreTyped(state, request, trial) {
    const left = request.action === 'autoEnd' && state.cleanup?.by === 'model-left-preview';
    const start = await main(() => {
      const ours = !!nam.previewName(trial);
      const unread = !ours && !nam.slotName(state.originalSlot);
      let slot = null;
      try { slot = binding.read(state.target, {context: contextVersion}).slot; } catch (error) {
        return {kind: 'stay', reason: 'native-read-failed', error: 'The target context changed during cleanup. Preview was retained.'};
      }
      const step = toneGiveBack({ours, unread, empty: !ours && nam.previewSlotEmpty(trial), same: true, slot,
        preview: trial.slot, original: state.originalSlot, left, closing: request.action === 'close'});
      cleanupTrace(state, request, 'observed', slot, step.reason || null);
      if (step.kind === 'set') {
        let accepted = false;
        try {
          accepted = binding.restore(state.target, state.originalSlot, {context: contextVersion, expectedSlot: 128});
        } catch (_) { accepted = false; }
        if (!accepted) {
          return {kind: 'stay', reason: 'restore-rejected', error: 'The previous block rejected restoration. Preview remains in User IR 128.'};
        }
      }
      if (step.kind === 'gone' || step.kind === 'taken') endTrial(state);
      return step;
    });
    if (start.kind === 'gone' || start.kind === 'taken') return start.notice || '';
    if (start.kind === 'stay') throw new Error(start.error);
    const keep = start.kind === 'kept' ? start.keep : state.originalSlot;
    let refreshed = false;
    const back = await until(() => {
      if (!typedTarget(state) || state.context !== contextVersion) {
        throw new Error('The target context changed during cleanup. Preview was retained.');
      }
      if (binding.read(state.target, {context: contextVersion}).slot !== keep) return false;
      // (Windows' refreshed: the block came back on screen and its Model control still shows the preview)
      if (sameTarget(state) && nam.modelSlot() === trial.slot) {
        if (!refreshed) { refreshed = true; nam.setSlot(keep); }
        return false;
      }
      state.index = undoIndex(state.editor);   // (the block back is a new edit: the next command starts from here)
      state.restored = true;
      return true;
    }, 3500);
    if (!back) throw new Error('The previous block did not confirm its original capture. Preview was retained.');
    cleanupTrace(state, request, start.kind === 'kept' ? 'kept-new-capture' : 'restore-accepted', keep);
    previewBack(state, request, keep);
    const released = await release128(state, request, trial, 6000);
    await main(() => endTrial(state));
    return released.notice || '';
  }

  // A preview whose Floor connection changed (slice 2-4): given back by name, as recovery does it (toneConnectionEndStep),
  // never through its transfer (with the Floor gone the IR list reads empty; after a replug the IR controller may be a
  // new one). Returns the note; throws, the preview kept, while the Floor is not connected or its IR list not read. A
  // block not selected is left to recovery, its record kept (TONE_AWAY).
  async function releaseByName(state, request, trial) {
    const closing = request.action === 'close';
    const record = {dsp: state.dsp, block: state.block, originalSlot: state.originalSlot};
    const name = state.trialName || '';
    const trace = (stage, extra = {}) => send({type: 'toneTrace', reason: 'preview-quarantine', stage,
      action: request.action, originalSlot: record.originalSlot ?? null, ...extra});
    const deadline = Date.now() + 8000;
    let step;
    for (;;) {
      step = await main(() => {
        const holds = !!name && nam.slotName(AUDITION_SLOT) === name;
        let selected = null;
        try {
          const seen = readSelected();
          // (slice 9-2: never a block whose number is a store number: 128 is not the preview slot there)
          selected = seen && !seen.store && {dsp: dspOf(seen.controller), block: seen.block, slot: seen.slot};
        } catch (_) { selected = null; }
        // (slice 3-2: the recorded block read through the edit buffer, whichever block is shown; peekSlot is null
        // unless it is a supported NAM engine)
        const typed = binding && holds && connection.present && !state.editor.isNull() &&
          storeSlotAt(state.editor, record.dsp, record.block) === null ?
          binding.peekSlot(state.editor, record.dsp, record.block) : null;
        return toneConnectionEndStep({offline: !connection.present, read: !!nam.slotName(record.originalSlot), holds,
          empty: !holds && nam.slotEmpty(AUDITION_SLOT), record, selected, typed});
      });
      if (step.kind !== 'unread' || Date.now() >= deadline) break;
      await sleep(250);
    }
    trace(step.kind);
    if (step.kind === 'offline') throw new Error(closing ? TONE_OFFLINE_CLOSE : TONE_DISCONNECTED);
    if (step.kind === 'unread') throw new Error(TONE_UNREAD);
    if (step.kind === 'gone' || step.kind === 'taken') {
      await main(() => endTrial(state));
      return step.notice || '';
    }
    if (step.kind === 'away') {
      if (!leftover) throw new Error('The preview stays on its block in User IR 128: select that block and pick its capture in the NAM tab.');
      await main(() => endTrial(state, true));
      watchLeftover();
      return TONE_AWAY;
    }
    if (step.kind === 'typed') {
      let written = false;
      try { written = await main(() => binding.setIndex(state.editor, record.dsp, record.block, record.originalSlot)); }
      catch (_) { written = false; }
      if (!written) throw new Error('The previous block rejected restoration. Preview remains in User IR 128.');
      const back = await until(() => binding.peekSlot(state.editor, record.dsp, record.block) === record.originalSlot, 3500);
      if (!back) throw new Error('The previous block did not confirm its original capture. Preview was retained.');
      trace('restore-accepted', {typed: true});
    }
    if (step.kind === 'restore') {
      if (!await main(() => nam.setSlot(record.originalSlot))) {
        throw new Error('The previous block rejected restoration. Preview remains in User IR 128.');
      }
      const back = await until(() => {
        const seen = readSelected();
        return !!seen && seen.block === record.block && dspOf(seen.controller) === record.dsp &&
          seen.slot === record.originalSlot;
      }, 3500);
      if (!back) throw new Error('The previous block did not confirm its original capture. Preview was retained.');
      trace('restore-accepted');
    }
    // 128, the block playing its own capture again: released while it holds the preview and the preset does not use it
    // (recovery's release; 'cleared' once the Clear is sent)
    const until128 = Date.now() + 6000;
    let notice = '';
    for (;;) {
      const outcome = await main(() => nam.releaseLeftoverPreview(name));
      if (outcome === 'cleared' || outcome === 'gone') break;
      if (Date.now() >= until128) {
        notice = toneSlotKept(outcome === 'used' ? 'still-referenced' : 'clear-refused',
          outcome === 'used' ? TONE_KEPT_WHY.used : TONE_KEPT_WHY.unknown).notice;
        break;
      }
      await sleep(250);
    }
    trace(notice ? 'slot-kept' : 'completed');
    await main(() => endTrial(state));
    return notice;
  }

  // An upload HX Edit did not confirm, at End / Close (slice 2-4; tone_view.js orphanTransfer): its slot read now; 128
  // holding it by name is marked as ours (the next preview replaces it unasked). On HX Edit's thread; returns the note.
  function settleOrphan(state, ended) {
    const {slot, transfer} = state.orphan;
    state.orphan = null;
    const found = nam.previewName(transfer);
    if (found && slot === AUDITION_SLOT) ownPreview(found);
    send({type: 'toneTrace', reason: 'preview-quarantine', stage: 'orphan-settled', slot, holds: !!found});
    return toneOrphanNotice({slot, holds: !!found, empty: !found && nam.slotEmpty(slot), ended});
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
    state.previewTainted = true;   // (slice 3-6: the block keeps a new capture, a real change)
    const released = await release128(state, request, trial, 3500);
    await main(() => endTrial(state));
    return released.kind === 'kept' ? TONE_SAVE_KEPT : released.notice || '';
  }

  // A preview that ended by itself, run as an internal command from the layout poll (slice 2-3; tone_view.js autoEnd):
  // held for the slot check's export as End is, the same give-back (or the detached release), then the page told by
  // its target (ends + 1, preview false, the note as its text). No toneReply: a trace says how it went. The block
  // still playing 128 while another one is shown waits for it (away); a kept preview blocks new edits until End.
  async function autoEnd(state, request) {
    const outcome = {ended: false, retained: false, waiting: false, error: null};
    let notice = '', failure = null;
    try {
      // (the check for a block not shown edits nothing while that block still plays 128, every 2 s: it does not hold
      // the slot check's export)
      const away = await main(() => !state.deviceSaved && state.context === contextVersion && !sameTarget(state) &&
        !typedTarget(state));   // (slice 3-2: a typed target is written at once, so it holds the export as End does)
      if (!away) await hold(state, TONE_EXPORT_BUSY);
      notice = await restore(state, request);
      outcome.ended = true;
    } catch (error) {
      failure = error;
    }
    await main(() => {
      if (state.held) { state.held = false; nam.setWorkflowBusy(false); }
      if (outcome.ended) {
        Object.assign(state, {cleanup: null, retained: '', note: notice, ends: (state.ends || 0) + 1});
        endRun(state);   // (slice 3-6: as afterRestore, the next preview starts a new run)
      } else if (failure?.away && state.cleanup) {
        Object.assign(state.cleanup, {waiting: true, retryAt: Date.now() + 2000});
        outcome.waiting = true;
      } else if (failure?.message === TONE_EXPORT_BUSY && state.cleanup) {
        state.cleanup.settleUntil = Date.now() + 1000;          // (tried again once the export lets go)
        outcome.error = failure.message;
      } else {
        const message = String(failure?.message || 'The preview could not be ended.');
        state.cleanup = null;
        if (state.trial) { state.retained = message; outcome.retained = true; } else state.note = message;
        outcome.error = message;
      }
      state.busy = false;
      if (state.abandoned && active === state) active = null;
      // (a block not shown is checked again every 2 s: traced once while it waits, Floor check 2-3)
      if (!outcome.waiting || !state.waitTraced) {
        send({type: 'toneTrace', reason: 'automatic-preview-cleanup', ...outcome, notice: !!notice});
      }
      state.waitTraced = outcome.waiting;
      if (active === state) bindLibrary(state);
      runQueued(state);   // (slice 2-4: a Close that came meanwhile)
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
    if (request.store !== undefined) return installStore(state, request);
    const identity = request.identity;
    const {version, model} = toneVersionOf(request);      // (slice 4-6: before anything is asked or written)
    let slot = await main(() => { requireTarget(state); return nam.verifiedCaptureSlot(identity, true, version); });
    if (!slot && (await main(() => nam.shownCaptureSlots(identity, version))).length) {
      // (asked once, above: each request restarts the slot check's settling. The check reads back only while no
      // command holds it: let it go for this wait, and hold it again, any read finished, before anything is written)
      await letGo(state);
      slot = await until(() => { requireTarget(state); return nam.verifiedCaptureSlot(identity, false, version); }, 10000);
      await hold(state, 'The Floor’s slots are still being read. Try again in a moment; nothing was changed.');
    }
    if (slot) {
      if (!await placeVersion(state, request, slot, model, null)) await place(state, slot);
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
      if (request.versionPick) nam.noteVersionFill(saved.slot, identity, version);
    });
    request.uploaded = free;
    if (!await placeVersion(state, request, saved.slot, model, saved)) await apply(state, saved, false);
    return {loadedSlot: free};
  }

  async function installStore(state, request) {
    // Slice 9-2 (tone_view.js installStore): the capture is in the Floor's store already (TonePreview sent it and passes its
    // number); only the block changes: its model to one that plays the version, with the number, as ONE undo step, else its
    // number only. No IR slot, no import. Everything that can refuse comes before the write (toneStoreOf at the request).
    const model = toneStoreOf(request, store), number = request.store;
    const {editor, dsp, block} = await main(() => {
      requireTarget(state);
      const editor = state.editor, dsp = dspOf(state.controller), block = state.block;
      const refused = binding ? binding.fullRefusal(editor, {dsp, block, becomes: model}) : 'Versions need HX Edit’s reviewed build on this Mac. Nothing was changed.';
      if (refused) throw new Error(refused);
      const was = binding.peekModel(editor, dsp, block)?.model;
      if (!Object.prototype.hasOwnProperty.call(TONE_NAM_BLOCKS, was)) throw new Error('Select a NAM block in HX Edit first. Nothing was changed.');
      if (was !== model) {
        const back = {undo: undoIndex(editor), model: was};
        try { binding.setModelCapture(editor, dsp, block, model, number); } catch (error) {
          // (nothing written, or the model without its number, which rollBack undoes)
          throw new Error(rollBack(state, {editor, back}, String(error.message), null));
        }
      } else if (binding.peekSlot(editor, dsp, block) !== number) binding.setIndex(editor, dsp, block, number);
      send({type: 'toneTrace', reason: 'store-capture', from: was, to: model, number});
      return {editor, dsp, block};
    });
    const confirmed = await until(() => {
      const read = binding.peekModel(editor, dsp, block);
      if (!read || read.model !== model || read.index !== number) return false;
      // (a model change rebuilds the block's parameter view: the selected one is this block's again)
      const seen = readSelected();
      if (seen && seen.position + '|' + seen.block === state.key) Object.assign(state, {controller: seen.controller, editor: seen.editor});
      Object.assign(state, {index: undoIndex(editor), blockModel: model, blockSlot: number, storeTarget: true});
      return true;
    }, 3500);
    if (!confirmed) throw new Error(`Could not confirm Model ${number} on the selected NAM block. Check it in HX Edit.`);
    return {storeSlot: number};
  }

  async function placeVersion(state, request, slot, model, transfer) {
    // Slice 4-6 (tone_view.js placePermanent / switchModel / keepKnobs / rollBack): when the version plays in another NAM
    // block than the bound one, the block changes model and slot through the typed binding as ONE Undo step
    // (setModelCapture), then the player's knobs go back (a second step). Confirmed by the block's own values, not the
    // shown Model control. False when no switch is needed (the caller sets the slot as before).
    const switching = await main(() => {
      requireTarget(state);
      if (!model) return null;
      const editor = state.editor, dsp = dspOf(state.controller), block = state.block;
      const read = binding ? binding.peekModel(editor, dsp, block) : null;
      const current = read ? read.model : null;
      if (current === model) return null;
      if (!binding) throw new Error('Versions need HX Edit’s reviewed build on this Mac. Nothing was changed.');
      if (current === null) throw new Error('Could not read the model of the selected block. Select the block again and retry.');
      if (!(current in TONE_NAM_BLOCKS)) throw new Error('The selected block is not a NAM block.');
      const knobs = Object.fromEntries(TONE_VERSION_KNOBS.map(key => [key, binding.peekValue(editor, dsp, block, key)]));
      const back = {undo: undoIndex(editor), model: current};
      send({type: 'toneTrace', reason: 'version-model', from: current, to: model, slot});
      const switching = {editor, dsp, block, knobs, back};
      try {
        binding.setModelCapture(editor, dsp, block, model, slot);
      } catch (error) {
        // (refused: nothing written, or the model without its slot in one step, which rollBack undoes)
        throw new Error(rollBack(state, switching, String(error.message), request.uploaded));
      }
      return switching;
    });
    if (!switching) return false;
    const {editor, dsp, block} = switching;
    try {
      const done = await until(() => {
        const read = binding.peekModel(editor, dsp, block);
        return !!read && read.model === model && read.index === slot;
      }, 3500);
      if (!done) throw new Error(`HX Edit did not change the block to ${TONE_NAM_BLOCKS[model]}.`);
    } catch (error) {
      throw new Error(await main(() => rollBack(state, switching, String(error.message), request.uploaded)));
    }
    await main(() => {
      // (never fails the version itself: what could not be written back is traced, as Windows' keepKnobs)
      try {
        const after = Object.fromEntries(TONE_VERSION_KNOBS.map(key => [key, binding.peekValue(editor, dsp, block, key)]));
        const writes = toneVersionKnobs(switching.knobs, after), keys = Object.keys(writes);
        if (keys.length) {
          binding.setValues(editor, dsp, block, writes);
          const missed = keys.filter(key => binding.peekValue(editor, dsp, block, key) !== writes[key]);
          send({type: 'toneTrace', reason: 'version-knobs', kept: keys, missed});
        }
      } catch (error) {
        send({type: 'toneTrace', reason: 'version-knobs', kept: [], error: String(error.message).slice(0, 200)});
      }
      state.index = undoIndex(editor);
      state.blockModel = model;
      state.blockSlot = slot;
    });
    return true;
  }

  function rollBack(state, switching, text, uploaded) {
    // On HX Edit's thread: a step after the switch failed; the block goes back to where Undo stood before it (model,
    // slot and knobs, as HX Edit's own Undo would). Windows' sentences (tone_view.js rollBack).
    const {editor, back} = switching;
    const where = TONE_NAM_BLOCKS[back.model] || 'its previous model';
    const kept = uploaded ? ` The capture stays in User IR ${uploaded}.` : '';
    try {
      const since = undoIndex(editor) - back.undo;
      if (since <= 0) return `${text} The block was not changed.${kept}`;
      if (since > TONE_VERSION_UNDO) return `${text} Undo the model change (Edit > Undo) to put the block back on ${where}.${kept}`;
      for (let step = 0; step < TONE_VERSION_UNDO && undoIndex(editor) > back.undo; step++) binding.undo(editor);
      const steps = undoIndex(editor) - back.undo;
      send({type: 'toneTrace', reason: 'version-model', stage: 'rolled-back', to: back.model, left: steps});
      if (steps > 0) return `${text} Press Undo ${steps === 1 ? 'once' : `${steps} times`} to put the block back on ${where}.${kept}`;
      state.index = undoIndex(editor);
      return `${text} The block was put back on ${where} with its knobs.${kept}`;
    } catch (_) {
      return `${text} Undo the model change (Edit > Undo) to put the block back on ${where}.${kept}`;
    }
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
      await main(() => { state.note = ''; });   // (an automatic end's note stays until the next command)
      if (typeof request.action === 'string' && request.action.startsWith('level')) {
        // Level presets (slice 4-4; tone_view.js run's level branch): on HX Edit's thread, answered as they are
        Object.assign(result, await main(() => levelAction(request)));
        return;
      }
      const refused = toneLibraryCommand(request.action) || toneLibraryRequest(request, state, store);
      if (refused) throw new Error(refused);
      // (slice 2-3: no new edit while a preview is ending by itself, or was kept after it could not end)
      // (slice 2-4: nor while the session is held after a connection change or an unconfirmed upload)
      if (['audition', 'save', 'load', 'use'].includes(request.action) &&
          (state.quarantine || state.cleanup || state.retained)) {
        throw new Error(state.quarantine ? toneQuarantineText(state) : state.retained || TONE_ENDING);
      }
      if (request.action === 'audition') {
        // (the block it plays on, read now: while our own preview plays, the slot it had before; a refusal leaves the
        // preview as it is. The same block only, not requireTarget's undo position: a preview playing is one step past
        // it, and restore checks those steps itself. Found at 2-1's Floor check: the second tone was refused)
        const block = await main(() => {
          if (!sameTarget(state)) throw new Error('The target changed. Select TONE3000 again on the desired block.');
          const slot = state.trial ? state.originalSlot : nam.modelSlot();
          state.blockModel = modelOf(state.controller);
          return {model: state.blockModel, slot,
            store: storeSlotAt(state.editor, dspOf(state.controller), state.block) !== null};
        });
        const refusal = tonePreviewRefusal(block);
        if (refusal) throw new Error(refusal);
      }
      if (toneLibraryHolds(request.action, state)) await hold(state, TONE_EXPORT_BUSY);
      if (request.action === 'floorRemove') {
        Object.assign(result, await main(() => toneFloorRemove(nam, request)));
      } else if (request.action === 'close' || request.action === 'end') {
        // (slice 2-4: an unconfirmed upload is read and named after the preview, if any, is given back)
        const ended = !!state.trial;
        const notes = [await restore(state, request)];
        if (state.orphan) notes.push(await main(() => settleOrphan(state, ended)));
        const notice = notes.filter(Boolean).join(' ');
        if (notice) result.notice = notice;
        if (request.action === 'end') {
          result.ended = true;
          await main(() => {
            state.ends = (state.ends || 0) + 1;
            Object.assign(state, {cleanup: null, retained: '', quarantine: false});
            // (slice 3-6, as tone_view.js afterRestore: unbound with a new version, the next poll binds the selected
            // block again; the preview run's undo bookkeeping starts again)
            unbindSession(state);
            endRun(state);
          });
        }
      } else if (request.action === 'target') {
        // The Plays on row's choice (slice 3-6; tone_view.js chooseTarget): Windows' refusals, the block chosen
        await main(() => steer.choose(request));
        result.target = true;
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
          const unread = !nam.slotsRead();
          // (128 kept by the give-back, see toneSlotKept: its note says why, and the next preview would need the Clear)
          if (notice && !empty) throw new Error(notice);
          const name = empty ? '' : nam.slotName(AUDITION_SLOT) || '';
          const step = toneSlot128Plan({busy: nam.importBusy(), unread, empty, name, own: !!name && ownPreviews.has(name),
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
          // (slice 3-6: the preview run's first undo index, and whether this one starts where the last one ended)
          if (state.previewFrom === undefined) state.previewFrom = state.index;
          else if (tonePreviewTaint(state.previewFrom, state.previewChain, state.index)) state.previewTainted = true;
        });
        const transfer = await upload(state, request.file, AUDITION_SLOT, true);
        await apply(state, transfer, true);
        // (Floor memory keeps the name, previewOwned, and the record for the next launch, tonePreviewState)
        await main(() => rememberPreview(state, transfer));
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
      else if (request.action === 'end' && error.retained) {
        // (kept, as Windows' afterRestore with retained: the note says why; the page stays on the preview)
        result.notice = String(error.message);
        result.retained = true;
        await main(() => { state.cleanup = null; state.retained = String(error.message); });
        await main(() => { if (playing(state)) result.slot = state.trial.slot; });
      } else {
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
        runQueued(state);   // (slice 2-4: a Close that came while this ran)
      });
    }
  }

  function listenCommands() {
    recv('toneCommand', ({payload: request}) => {
      const current = !!active && active.id === request.session;
      if (request.action === 'autoEnd') {     // (internal: the layout poll's, never the page's)
        send({type: 'toneReply', id: request.id, error: toneLibraryCommand(request.action)});
      } else if (current && !active.busy) {
        active.busy = true;
        operate(active, request).catch(error => send({type: 'toneError', message: String(error.message)}));
      } else if (current && request.action === 'close' && !active.queuedClose) {
        // (slice 2-4; tone_view.js queuedClose: a Close during another step, the automatic end say, runs right after
        // it. Refusing it would end TonePreview's session while this one stays open)
        active.queuedClose = request;
        send({type: 'toneTrace', reason: 'close-queued', session: active.id});
      } else if (current) {
        send({type: 'toneReply', id: request.id, error: TONE_BUSY});
      } else {
        send({type: 'toneReply', id: request.id, error: 'This TONE3000 selection is no longer active.'});
      }
      listenCommands();
    });
  }
  // The queued Close, once the step before it has replied (on HX Edit's thread, from operate and autoEnd).
  function runQueued(state) {
    const request = state.queuedClose;
    if (!request || state.busy) return;
    state.queuedClose = null;
    if (active !== state) {
      send({type: 'toneReply', id: request.id, error: 'This TONE3000 selection is no longer active.'});
      return;
    }
    state.busy = true;
    operate(state, request).catch(error => send({type: 'toneError', message: String(error.message)}));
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
  // Recovery of a preview left on a block by a quit, a crash or a Close away from it (slice 2-3; tone_view.js
  // recoverLeftover, which Windows runs from its message hook): on HX Edit's thread every 250 ms while a record exists
  // and no preview, command or TONE3000 import runs. Restores only the recorded block, only while it is selected and
  // reads 128, and only while 128 still holds that very preview (by name); then 128 is released once unused.
  function recoverLeftover() {
    const now = Date.now();
    if (!leftover || active?.trial || active?.busy || toneImport) return;
    if (!nam.libraryReady()) return;
    if (leftover.clearUntil) {
      // (the block is back on its capture: 128 released once the preset stops using it)
      const outcome = nam.releaseLeftoverPreview(leftover.name);
      if (outcome === 'cleared' || outcome === 'gone') return forgetPreview('recovered');
      if (now >= leftover.clearUntil) return forgetPreview('restored-slot-kept');   // (the next preview reuses 128)
      return;
    }
    // (the original slot's name is the sign the IR list is read: until it shows, an empty list says nothing)
    if (!nam.slotName(leftover.originalSlot)) return;
    if (nam.slotName(AUDITION_SLOT) !== leftover.name) return forgetPreview('preview-gone');
    const seen = readSelected();
    const step = toneRecoveryStep(leftover, seen && !seen.store && {dsp: dspOf(seen.controller), block: seen.block, slot: seen.slot});
    if (step === 'moved-on') {
      send({type: 'toneTrace', reason: 'leftover-preview', stage: 'block-moved-on', dsp: leftover.dsp,
        block: leftover.block, slot: seen.slot});
      leftover.clearUntil = now + 8000;
    } else if (step === 'restore') {
      if (!nam.setSlot(leftover.originalSlot)) return;
      send({type: 'toneTrace', reason: 'leftover-preview', stage: 'restoring', dsp: leftover.dsp, block: leftover.block,
        originalSlot: leftover.originalSlot});
      leftover.clearUntil = now + 8000;
    }
  }
  // (the loop runs only while a record exists: started at launch with one, and by each preview that plays)
  let watchingLeftover = false;
  async function watchLeftover() {
    if (watchingLeftover || !leftover) return;
    watchingLeftover = true;
    while (leftover) {
      await sleep(250);
      await main(() => {
        try {
          recoverLeftover();
          leftoverError = '';
        } catch (error) {
          const message = String(error.message);
          if (message !== leftoverError) send({type: 'toneTrace', reason: 'leftover-preview', stage: 'skipped', error: message});
          leftoverError = message;
        }
      });
    }
    watchingLeftover = false;
  }

  if (leftover) send({type: 'toneTrace', reason: 'leftover-preview', stage: 'remembered', dsp: leftover.dsp,
    block: leftover.block, originalSlot: leftover.originalSlot});
  // The Workbench's TONE3000 (slice 3-6; the .pyw's sidebar_action('catalog', 'workbench|…')): a session at the place
  // the launcher gives (the Workbench's lower panel, bounds), docked on HX Edit's first PRVW for what follows; without
  // a place over that PRVW; an open session comes to its catalog.
  function listenOpen() {
    recv('toneOpen', ({payload}) => {
      if (payload && typeof payload.workbench === 'string') {
        // (slice 4-5b: the Workbench's Levels page, in its windowless session)
        const page = payload.workbench;
        main(() => startWorkbench(page)).catch(error => send({type: 'toneTrace', reason: 'workbench-session',
          stage: 'open-failed', error: String(error.message)}));
        listenOpen();
        return;
      }
      const level = payload && payload.page === 'level';     // (4-5b: the Unbound menu's Level presets)
      const library = payload && payload.page === 'library'; // (after s48: ALL CAPTURES, once the launcher freed the session)
      const look = payload && payload.page === 'look';       // (4-14: the Unbound menu's Floor look…)
      const given = payload && payload.bounds;
      const place = given && typeof given === 'object' && ['x', 'y', 'w', 'h'].every(key => Number.isFinite(given[key])) ?
        {visible: given.visible === true, x: given.x, y: given.y, w: given.w, h: given.h, over: given.over === true} : null;
      main(() => {
        let panel = NULL;
        try { panel = nam.libraryDockPanel(); } catch (_) { panel = NULL; }
        startSession(panel, NULL, level || library || look, place, level ? 'level' : look ? 'look' : '');
      }).catch(error => send({type: 'toneTrace', reason: 'tone-pane', stage: 'open-failed', error: String(error.message)}));
      listenOpen();
    });
  }

  watchLeftover();
  listenOpen();
  listenConnection();
  listenCommands();
  listenBrowser();
  listenAbandon();
  listenLibraryVisibility();
  // What focus_view.js reads of the tone side: the selected block (slice 3-5), and the preview's steering and steps
  // (slice 3-6; tone_view.js's toneView parts).
  return {
    cursorBlock: () => toneCursorBlock(selectedController, editorOf, dspOf, blockOf),
    editor: () => toneEditor(selectedController, editorOf),
    // Which block a TONE3000 preview plays on, while a pane covers HX Edit
    steerPreview: reading => {
      try { return steer.steer(reading); } catch (error) {
        send({type: 'toneTrace', reason: 'preview-target', stage: 'failed', error: String(error.message)});
        return null;
      }
    },
    pagePick: pick => { try { return steer.pagePick(pick); } catch (_) { return false; } },
    // A preview on a block now (or an upload not confirmed): the Workbench's Save waits until it has ended
    previewing: () => !!active && !!(active.trial || active.orphan),
    previewEnded: () => previewEnd,
    // the ended previews' own undo steps, while they are still the ones in HX Edit's history (focus_view)
    previewSteps: () => previewStepsList.filter(s => s.context === contextVersion).map(s => ({...s})),
    // (the ones given, by their positions; none given: all)
    forgetPreviewSteps: gone => {
      previewStepsList = Array.isArray(gone) ?
        previewStepsList.filter(s => !gone.some(g => g.from === s.from && g.to === s.to)) : [];
    },
  };
}
