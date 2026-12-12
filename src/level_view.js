// Level presets, the editor side (docs/MAC-PLAN.md, slice 4-4): what Level asks of HX Edit's edit buffer through
// the request's level* actions (nam_level_flow.py). Read the preset's snapshots, inputs and outputs; route its inputs
// to USB 7/8 and its final outputs to USB 1/2 while measuring, and put them back; change and undo the output level
// per snapshot; save into the preset's own place. Shared by Windows and macOS: this script names no address or
// offset. The platform's adapter is the argument of createLevelView: tone_view.js builds Windows' (HX Edit's
// editor, its set at vtable +0x7c, get at +0x88, save at +0x118), tone_macos.js the Mac's (the typed binding).
//
// native: {
//   editor()                                   HX Edit's editor (an opaque handle); throws a sentence when there is none
//   get(editor, dsp, group, key)               {type, value} of an edit-buffer property (Variant type: 4 s32, 8 float,
//                                              0xa string, 0xb bool, ...), or null when HX Edit refused
//   set(editor, dsp, group, key, value, flags) HX Edit's own property set (one undo step); value: a number (s32), a
//                                              string, null (empty), {float} or {type, int}; < 0 when refused
//   canSave(editor)                            the editor's save is the reviewed one
//   save(editor, uri)                          store the edit buffer at "l6device://0x<device>:/preset/<s>/<p>"; < 0
//                                              when refused
//   presetHeader()                             {setlist, preset, name} of the loaded preset, or null
//   connection()                               the device connection's generation (a reconnect makes a new one)
//   transferActive()                           a TONE3000 preview is playing from User IR 128
//   savedAt()                                  when the Floor last confirmed a save (ms), 0 before any
// }
// Returns {action(request)}: the level* request's answer, or throws a sentence.
function createLevelView(native) {
  const USB_78 = 16, NO_INPUT = 0;
  // An output block's @output: 1 Multi ... 10 USB 1/2 (traced on both paths). While measuring, the final
  // outputs go to USB 1/2 only, so the test signal is read back without reaching the amp.
  // 0x00210001 is the Helix Floor, the only device this build serves.
  const USB_12 = 10, FLOOR_DEVICE = 0x00210001;
  const levelInputs = [[0, 'inputA'], [0, 'inputB'], [1, 'inputA'], [1, 'inputB']];
  // {inputs: [[dsp, group, index]], outputs: [[dsp, output]], snapshot, preset: {setlist, preset, name}, connection}:
  // what Restore puts back, and the preset (and device connection) it belongs to: never written into another one.
  let levelSaved = null;
  // Apply: the preset's final output level ('gain' of each DSP's outputA, dB, a float), per snapshot
  // when needed through HX Edit's Snapshots controller (19; 0 removes it). Path 1's @output 2-4 sends
  // it into path 2 (Path 2A / 2B / 2A+B), so path 2's output is then the final one.
  const SNAPSHOTS_CONTROLLER = 19, INTO_PATH_2 = [2, 3, 4], GAIN_MIN = -120, GAIN_MAX = 20;
  const OUTPUT_PARAMETERS = ['gain', 'pan'];   // an output block's Level and Pan
  let levelUndo = null;       // {snapshot, outputs: [{dsp, assigned, whole, original, before: {n: dB}}]}
  // (the adapter's parts, by the names the functions below have always used)
  const levelEditor = () => native.editor();
  const levelGetTyped = (editor, dsp, group, key) => native.get(editor, dsp, group, key);
  const levelSet = (editor, dsp, group, key, value, flags) => native.set(editor, dsp, group, key, value, flags);
  const levelCanSave = editor => native.canSave(editor);
  const levelSaveTo = (editor, uri) => native.save(editor, uri);
  const levelConnection = () => native.connection();
  const levelTransfer = () => !!native.transferActive();
  const levelSavedTime = () => native.savedAt();
  function levelHeader() {
    try { return native.presetHeader() || null; } catch (_) { return null; }
  }
  function levelGainController(editor, dsp) {
    return levelGet(editor, -1, 'controller', `dsp${dsp}.outputA.gain.@controller`);
  }
  function levelSetGain(editor, dsp, from, to) {
    // As HX Edit's own Level control does: the old value, then the new one twice.
    to = Math.max(GAIN_MIN, Math.min(GAIN_MAX, Math.round(to * 10) / 10));
    if (levelSet(editor, dsp, 'outputA', 'gain', { float: from }, 0x80000001) < 0 ||
        levelSet(editor, dsp, 'outputA', 'gain', { float: to }, 0x80000003) < 0 ||
        levelSet(editor, dsp, 'outputA', 'gain', { float: to }, 0x80000002) < 0) {
      throw new Error(`HX Edit refused the output level of path ${dsp + 1}.`);
    }
    return to;
  }
  function levelOutputs(editor) {
    // The outputs that reach the amp: path 1's unless it feeds path 2; path 2's when fed or given an input.
    const first = levelGet(editor, 0, 'outputA', '@output');
    const second = levelGet(editor, 1, 'outputA', '@output');
    const intoSecond = INTO_PATH_2.includes(first);
    const secondPlays = intoSecond || levelInputs.some(([dsp, group]) =>
      dsp === 1 && ![null, NO_INPUT].includes(levelGet(editor, dsp, group, '@input')));
    const outputs = [];
    if (Number.isInteger(first) && !intoSecond) outputs.push(0);
    if (Number.isInteger(second) && secondPlays) outputs.push(1);
    return outputs;
  }
  function levelSamePreset(preset) {
    const now = levelHeader();
    return !!(preset && now && preset.setlist === now.setlist && preset.preset === now.preset);
  }
  function levelExpect(preset, required = false) {
    // The preset a request was meant for ({setlist, preset}) is the one loaded: nothing is changed otherwise.
    if ((required || preset !== undefined) && !levelSamePreset(preset)) {
      throw new Error('A different preset is loaded now; nothing was changed.');
    }
  }
  function levelOwns(saved) {
    // A measuring record is this editor's to put back: the same preset, over the same device connection.
    return !!saved && levelSamePreset(saved.preset) && saved.connection === levelConnection();
  }
  function levelPlays(editor, dsp) {
    // Path 2 carries a signal when path 1 feeds it or one of its inputs is set; path 1 always does.
    return dsp === 0 || INTO_PATH_2.includes(levelGet(editor, 0, 'outputA', '@output')) ||
      levelInputs.some(([d, group]) => d === 1 && ![null, NO_INPUT].includes(levelGet(editor, d, group, '@input')));
  }
  function levelOwnOutputB(editor) {
    // The paths with a signal whose lane B ends in an output of its own (HX Edit's shape word, global @topology0/1,
    // with a B and no mixer: "SAB", "AB"). Level re-routes, measures and changes output A only, so such a preset is
    // refused for now: its output B would play the test signal on the amp and be left out of the measurement.
    // (A word not read, as right after some loads, is taken as no lane B: the outputs read as before.)
    return [0, 1].filter(dsp => {
      const word = levelGet(editor, -1, 'global', '@topology' + dsp);
      return typeof word === 'string' && word.includes('B') && !word.endsWith('J') && levelPlays(editor, dsp);
    });
  }
  function levelRefuseOutputB(editor, preset) {
    const own = levelOwnOutputB(editor);
    if (own.length) {
      throw new Error(`${preset ? 'Preset ' + String(preset.preset).padStart(3, '0') + ': l' : 'L'}ane B of path ${own[0] + 1} has ` +
        'an output of its own. Level measures and changes output A only, so it leaves this preset alone for now.');
    }
  }
  function levelRecord(editor) {
    // What measuring this preset changes, read before anything is written (levelBegin / levelPrepare).
    const state = levelState(editor);
    if (!state.preset) throw new Error('HX Edit has not reported the current preset yet.');
    levelRefuseOutputB(editor, state.preset);
    const outputs = levelOutputs(editor).map(dsp => [dsp, levelGet(editor, dsp, 'outputA', '@output')])
      .filter(([, output]) => Number.isInteger(output));
    const record = { inputs: state.inputs.filter(entry => entry.input !== NO_INPUT).map(entry => [entry.dsp, entry.group, entry.input]),
                     outputs, rerouted: outputs, snapshot: state.snapshot, connection: levelConnection(),
                     preset: { setlist: state.preset.setlist, preset: state.preset.preset, name: state.preset.name || '' } };
    if (!record.inputs.length) throw new Error('This preset has no input to play the DI into.');
    if (!record.outputs.length) throw new Error('This preset has no output to measure.');
    return record;
  }
  function levelHere(editor, snapshot) {
    if (levelGet(editor, -1, 'global', '@current_snapshot') !== snapshot - 1) {
      throw new Error(`HX Edit is not on snapshot ${snapshot} yet.`);
    }
  }
  function levelGet(editor, dsp, group, key) {
    const typed = levelGetTyped(editor, dsp, group, key);
    return typed === null ? null : typed.value;
  }
  function levelState(editor, withGain = false) {
    const snapshot = levelGet(editor, -1, 'global', '@current_snapshot');
    const snapshots = [];
    for (let i = 0; i < 8; i++) {
      const name = levelGet(editor, -1, `snapshot${i}`, '@name');
      // custom: renamed by the player; valid: the preset's own "this snapshot is set up" flag (when the
      // editor has one). Level scans the snapshots that are set up (nam_level_flow.used_snapshots).
      if (name !== null) snapshots.push({ number: i + 1, name, custom: levelGet(editor, -1, `snapshot${i}`, '@custom_name'),
                                          valid: levelGet(editor, -1, `snapshot${i}`, '@valid') });
    }
    const inputs = levelInputs.map(([dsp, group]) => ({ dsp, group, input: levelGet(editor, dsp, group, '@input') }))
      .filter(entry => Number.isInteger(entry.input));
    const preset = levelHeader();
    // The final output's Level (dB) on this snapshot: what HX Edit shows, and what Apply changes. (No
    // preset-tree read here: it takes HX Edit's edit-buffer locks, and with it in every scan step the
    // scan stopped reaching the snapshots it recalled, Floor, November 16.)
    const finals = withGain ? (levelSaved ? levelSaved.outputs.map(([dsp]) => dsp) : levelOutputs(editor)) : [];
    const gain = finals.length ? levelGet(editor, finals[0], 'outputA', 'gain') : undefined;
    return { snapshot: Number.isInteger(snapshot) ? snapshot + 1 : null, snapshots, inputs, preset, gain,
             prepared: levelSaved !== null, saved: levelSaved, savedAt: levelSavedTime(),
             canUndo: levelUndo !== null && levelSamePreset(levelUndo.preset) };
  }
  function levelRestoreSaved(editor) {
    const saved = levelSaved;
    if (!saved) return levelState(editor);
    if (!levelOwns(saved)) {
      // Another preset (or the same one over a new connection) is in the editor now: the old routing is not
      // written into it. The record goes back to the app, which keeps it for its own preset (levelRecover).
      levelSaved = null;
      return Object.assign(levelState(editor), { other: true, kept: saved });
    }
    const failed = [];
    for (const [dsp, output] of saved.rerouted || saved.outputs || []) {
      if (levelSet(editor, dsp, 'outputA', '@output', output, 0x80000000) < 0) failed.push(`path ${dsp + 1}'s output`);
    }
    for (const [dsp, group, input] of saved.inputs) {
      if (levelSet(editor, dsp, group, '@input', input, 0x80000000) < 0) failed.push(group);
    }
    if (Number.isInteger(saved.snapshot)) levelSet(editor, -1, 'global', '@current_snapshot', saved.snapshot - 1, 0x80000000);
    if (failed.length) throw new Error(`Could not put back ${failed.join(', ')}. Set it in HX Edit.`);
    levelSaved = null;
    return Object.assign(levelState(editor), { restored: true });
  }
  function levelAction(request) {
    const editor = levelEditor();
    if (request.action === 'levelState') return levelState(editor, request.gain === true);
    if (request.action === 'levelPrepare') {
      // Every real input (not None) of the preset plays the DI from USB 7/8, and every final output goes
      // to USB 1/2 only (silent on the amp); Restore puts them back. Changing an output block's @output
      // makes it a different block: its Level and Pan lose any controller (Floor, November 16: Level on
      // Snapshots came back as one plain value). nam_level_flow reads them first (levelTies) and puts
      // them back afterwards (levelTie, levelPut).
      // The record is made (levelBegin, or here) before anything is written, so a write refused halfway still
      // has everything to put back (levelRestore).
      levelExpect(request.preset);
      if (levelSaved && !levelOwns(levelSaved)) throw new Error('Level still holds the routing of another preset; open Level on that preset to put it back.');
      if (!levelSaved) levelSaved = levelRecord(editor);
      // outputs false: only the inputs for now (the guitar is silenced at once, while the scan still
      // reads the outputs' controllers); a second levelPrepare re-routes the outputs.
      for (const [dsp] of request.outputs === false ? [] : levelSaved.rerouted) {
        if (levelSet(editor, dsp, 'outputA', '@output', USB_12, 0x80000000) < 0) throw new Error(`Could not set path ${dsp + 1}'s output to USB 1/2.`);
      }
      for (const [dsp, group] of levelSaved.inputs) {
        if (levelSet(editor, dsp, group, '@input', USB_78, 0x80000000) < 0) throw new Error(`Could not set ${group} to USB 7/8.`);
      }
      return levelState(editor);
    }
    if (request.action === 'levelBegin') {
      // A scan's first step on a preset: what measuring will change, kept before anything is written (the app
      // writes it to disk too). Nothing changes; a preset Level cannot measure silently is refused here.
      levelExpect(request.preset);
      if (levelSaved && !levelOwns(levelSaved)) throw new Error('Level still holds the routing of another preset; open Level on that preset to put it back.');
      if (!levelSaved) levelSaved = levelRecord(editor);
      return levelState(editor);
    }
    if (request.action === 'levelTies') {
      // The final outputs' Level and Pan on this snapshot ({type, value}), and their controllers.
      const finals = levelSaved ? levelSaved.outputs.map(([dsp]) => dsp) : levelOutputs(editor);
      const snapshot = levelGet(editor, -1, 'global', '@current_snapshot');
      return { snapshot: Number.isInteger(snapshot) ? snapshot + 1 : null, ties: finals.map(dsp => ({
        dsp,
        controllers: Object.fromEntries(OUTPUT_PARAMETERS.map(key =>
          [key, levelGet(editor, -1, 'controller', `dsp${dsp}.outputA.${key}.@controller`)])
          .filter(([, controller]) => controller !== null && controller !== 0)),
        values: Object.fromEntries(OUTPUT_PARAMETERS.map(key => [key, levelGetTyped(editor, dsp, 'outputA', key)])),
      })) };
    }
    if (request.action === 'levelTie') {
      // Put an output's Level or Pan back on its controller (19: Snapshots; every snapshot then holds
      // the current value until levelPut writes each one).
      const { dsp, key, controller } = request;
      levelExpect(request.preset);
      if (![0, 1].includes(dsp) || !OUTPUT_PARAMETERS.includes(key) || !Number.isInteger(controller) || controller < 1 || controller > 255) {
        throw new Error('Unknown output setting.');
      }
      if (levelSet(editor, -1, 'controller', `dsp${dsp}.outputA.${key}.@controller`, { type: 1, int: controller }, 0) < 0) {
        throw new Error(`Could not put path ${dsp + 1}'s output ${key} back on its controller.`);
      }
      return { tied: true };
    }
    if (request.action === 'levelPut') {
      // On snapshot n (after levelRecall and a full second): an output's Level or Pan back to what it was,
      // written as HX Edit's own controls do (old value, then the new one twice).
      const { dsp, key, snapshot, value } = request;
      levelExpect(request.preset);
      if (![0, 1].includes(dsp) || !OUTPUT_PARAMETERS.includes(key) || !value || !Number.isFinite(value.value)) {
        throw new Error('Unknown output setting.');
      }
      levelHere(editor, snapshot);
      const now = levelGetTyped(editor, dsp, 'outputA', key);
      const variant = v => value.type === 8 ? { float: v } : { type: value.type, int: Math.round(v) };
      const from = now && Number.isFinite(now.value) ? now.value : value.value;
      if (levelSet(editor, dsp, 'outputA', key, variant(from), 0x80000001) < 0 ||
          levelSet(editor, dsp, 'outputA', key, variant(value.value), 0x80000003) < 0 ||
          levelSet(editor, dsp, 'outputA', key, variant(value.value), 0x80000002) < 0) {
        throw new Error(`HX Edit refused path ${dsp + 1}'s output ${key}.`);
      }
      return { put: true };
    }
    if (request.action === 'levelRecall') {
      const number = request.snapshot;
      if (!Number.isInteger(number) || number < 1 || number > 8) throw new Error('Unknown snapshot.');
      if (levelSet(editor, -1, 'global', '@current_snapshot', number - 1, 0x80000000) < 0) throw new Error('HX Edit could not recall that snapshot.');
      return { recalled: number };     // the edit buffer reports it about 150 ms later: levelState to check
    }
    if (request.action === 'levelRestore') return levelRestoreSaved(editor);
    if (request.action === 'levelDrop') {
      // A scanned preset that is left by loading another one: the load drops its measuring routing
      // (never saved), so there is nothing to put back; only this record goes.
      levelSaved = null;
      return { dropped: true };
    }
    if (request.action === 'levelRecover') {
      // Measuring was cut short (the app closed or crashed) with the inputs on USB 7/8. This editor's
      // own record wins; otherwise the record the app kept on disk ({preset, inputs, snapshot}) puts
      // back every input of that preset that is still on USB 7/8. Another preset: nothing to do here.
      // This editor's record is used only in its own preset, over the same connection; any other goes back to the
      // app (kept), and the preset's own check below (only what is still re-routed) stands in for it.
      let kept = null;
      if (levelSaved) {
        if (levelOwns(levelSaved)) return Object.assign(levelRestoreSaved(editor), { recovered: true });
        kept = levelSaved;
        levelSaved = null;
      }
      const record = request.preset ? request : kept || {};
      if (!levelSamePreset(record.preset)) return { other: true, kept };
      const failed = [];
      let fixed = 0;
      for (const entry of record.outputs || []) {
        const [dsp, output] = Array.isArray(entry) ? entry : [];
        if (![0, 1].includes(dsp) || !Number.isInteger(output) || output === USB_12) continue;
        if (levelGet(editor, dsp, 'outputA', '@output') !== USB_12) continue;
        if (levelSet(editor, dsp, 'outputA', '@output', output, 0x80000000) < 0) failed.push(`path ${dsp + 1}'s output`); else fixed++;
      }
      for (const entry of record.inputs || []) {
        const [dsp, group, input] = Array.isArray(entry) ? entry : [];
        if (!levelInputs.some(([d, g]) => d === dsp && g === group) || !Number.isInteger(input) || input === USB_78) continue;
        if (levelGet(editor, dsp, group, '@input') !== USB_78) continue;
        if (levelSet(editor, dsp, group, '@input', input, 0x80000000) < 0) failed.push(group); else fixed++;
      }
      if (failed.length) throw new Error(`Could not put back ${failed.join(', ')}. Set it in HX Edit.`);
      return Object.assign(levelState(editor), { recovered: fixed > 0, kept });
    }
    if (request.action === 'levelApplyPlan') {
      // trims: {snapshot: dB}. One change for the whole preset when every snapshot moves alike and the
      // level is not per snapshot already; otherwise the output level goes on the Snapshots controller
      // (every snapshot keeps today's value) and the editor visits each snapshot (levelApplyHere).
      if (levelSaved) throw new Error('Measuring is still in progress.');
      // Only into the preset that was measured (preset: {setlist, preset}, never the number alone).
      levelExpect(request.preset, true);
      const trims = Object.entries(request.trims || {}).map(([n, dB]) => [Number(n), Number(dB)])
        .filter(([n, dB]) => Number.isInteger(n) && n >= 1 && n <= 8 && Number.isFinite(dB) && Math.abs(dB) <= 12);
      if (!trims.length) throw new Error('Nothing to apply.');
      const state = levelState(editor), dsps = levelOutputs(editor);
      if (!dsps.length) throw new Error('This preset has no output to level.');
      // Checked again here, before anything changes (the preset may have been edited since its scan): an output
      // B of its own is not levelled, and an output Level on a pedal, MIDI or another controller (not Snapshots)
      // would be replaced by Snapshots, which Undo could not put back.
      levelRefuseOutputB(editor, state.preset);
      for (const dsp of dsps) {
        const controller = levelGainController(editor, dsp);
        if (![null, 0, SNAPSHOTS_CONTROLLER].includes(controller)) {
          throw new Error(`Path ${dsp + 1}'s output Level is on a pedal or another controller (not Snapshots). ` +
            'Level would replace that, so it leaves this preset alone.');
        }
      }
      const everySnapshot = state.snapshots.every(s => trims.some(([n]) => n === s.number));
      const alike = trims.every(([, dB]) => dB === trims[0][1]);
      const home = Number.isInteger(request.home) && request.home >= 1 && request.home <= 8 ? request.home : state.snapshot;
      const undo = { snapshot: home, outputs: [], preset: state.preset };
      let visit = [];
      levelUndo = undo;     // kept even if a later step fails, so Undo can put back what did change
      for (const dsp of dsps) {
        const perSnapshot = levelGainController(editor, dsp) === SNAPSHOTS_CONTROLLER;
        const original = levelGet(editor, dsp, 'outputA', 'gain');
        if (typeof original !== 'number') throw new Error(`Could not read the output level of path ${dsp + 1}.`);
        const entry = { dsp, assigned: false, whole: false, original, before: {} };
        undo.outputs.push(entry);
        if (!perSnapshot && everySnapshot && alike) {
          entry.whole = true;
          levelSetGain(editor, dsp, original, original + trims[0][1]);
        } else {
          if (!perSnapshot) {
            if (levelSet(editor, -1, 'controller', `dsp${dsp}.outputA.gain.@controller`,
                         { type: 1, int: SNAPSHOTS_CONTROLLER }, 0) < 0) {
              throw new Error(`Could not put path ${dsp + 1}'s output level on snapshots.`);
            }
            entry.assigned = true;
          }
          visit = trims.map(([n]) => n);
        }
      }
      return { visit, trims: Object.fromEntries(trims), outputs: dsps };
    }
    if (request.action === 'levelApplyHere') {
      // On snapshot n (after levelRecall): each per-snapshot output moves by the trim.
      const n = request.snapshot, dB = Number(request.trim);
      if (!levelUndo) throw new Error('Nothing is being applied.');
      levelExpect(levelUndo.preset, true);
      if (!Number.isFinite(dB) || Math.abs(dB) > 12) throw new Error('That change is too large.');
      levelHere(editor, n);
      const levels = {};
      for (const entry of levelUndo.outputs.filter(entry => !entry.whole)) {
        // Put on snapshots by this Apply: every snapshot still holds the one old level, so nothing is
        // read back (a read right after a recall can still be the previous snapshot's value: Floor,
        // November 16, preset 005 ran up to +20 dB that way). Per snapshot already: read, after the
        // editor has settled on this snapshot (nam_level_flow waits for that).
        const before = entry.assigned && !(n in entry.before) ? entry.original
          : !(n in entry.before) && entry === levelUndo.outputs[0] && Number.isFinite(request.start) ? request.start
          : levelGet(editor, entry.dsp, 'outputA', 'gain');
        if (typeof before !== 'number') throw new Error(`Could not read the output level of path ${entry.dsp + 1}.`);
        if (!(n in entry.before)) entry.before[n] = before;
        levels[entry.dsp] = levelSetGain(editor, entry.dsp, before, entry.before[n] + dB);
      }
      return { snapshot: n, levels };
    }
    if (request.action === 'levelUndoPlan') {
      // Outputs this put on snapshots lose the controller and get their one old level back; outputs
      // that were per snapshot already need each changed snapshot visited (levelUndoHere).
      if (!levelUndo) throw new Error('Nothing to undo.');
      if (!levelSamePreset(levelUndo.preset)) {
        levelUndo = null;
        throw new Error('A different preset is loaded now; use HX Edit\'s own Undo.');
      }
      for (const entry of levelUndo.outputs.filter(entry => entry.whole || entry.assigned)) {
        if (entry.assigned && levelSet(editor, -1, 'controller', `dsp${entry.dsp}.outputA.gain.@controller`,
                                       { type: 1, int: 0 }, 0) < 0) {
          throw new Error(`Could not take path ${entry.dsp + 1}'s output level off snapshots.`);
        }
        const now = levelGet(editor, entry.dsp, 'outputA', 'gain');
        levelSetGain(editor, entry.dsp, typeof now === 'number' ? now : entry.original, entry.original);
        entry.before = {};
        entry.done = true;
      }
      const visit = [...new Set(levelUndo.outputs.filter(entry => !entry.done)
        .flatMap(entry => Object.keys(entry.before).map(Number)))];
      return { visit, snapshot: levelUndo.snapshot };
    }
    if (request.action === 'levelUndoHere') {
      const n = request.snapshot;
      if (!levelUndo) throw new Error('Nothing to undo.');
      levelExpect(levelUndo.preset, true);
      levelHere(editor, n);
      for (const entry of levelUndo.outputs.filter(entry => !entry.done && n in entry.before)) {
        const now = levelGet(editor, entry.dsp, 'outputA', 'gain');
        levelSetGain(editor, entry.dsp, typeof now === 'number' ? now : entry.before[n], entry.before[n]);
        delete entry.before[n];
      }
      return { snapshot: n };
    }
    if (request.action === 'levelApplyEnd') {
      // forget: after an Undo (or a new measurement) there is nothing left to undo. record: what Undo
      // needs, kept by the app too (Undo of several presets, or after HX Edit restarted).
      if (request.forget) levelUndo = null;
      return Object.assign(levelState(editor), { canUndo: levelUndo !== null,
        record: levelUndo ? JSON.parse(JSON.stringify(levelUndo)) : null });
    }
    if (request.action === 'levelUndoLoad') {
      // An Apply's record from the app (levelApplyEnd's), for Undo of a preset loaded again.
      const record = request.record;
      if (!record || !Array.isArray(record.outputs) || !record.outputs.every(entry =>
          [0, 1].includes(entry?.dsp) && typeof entry.original === 'number' && entry.before && typeof entry.before === 'object')) {
        throw new Error('That undo record is not usable.');
      }
      if (!levelSamePreset(record.preset)) throw new Error('A different preset is loaded now.');
      levelUndo = JSON.parse(JSON.stringify(record));
      return Object.assign(levelState(editor), { canUndo: true });
    }
    if (request.action === 'levelSave') {
      // HX Edit's own File > Save Preset, into the preset's own place; levelState's savedAt moves when
      // the Floor confirms it (EditBuffer_PresetSavedToDevice).
      if (levelSaved) throw new Error('Measuring is still in progress.');
      if (levelTransfer()) throw new Error('A preview is playing from User IR 128; end it before saving.');
      if (!levelCanSave(editor)) {
        throw new Error('This HX Edit does not match the reviewed build; saving is unavailable.');
      }
      if (!levelSamePreset(request.preset)) {
        const now = levelHeader();
        throw new Error(`A different preset is loaded now (${now ? String(now.preset).padStart(3, '0') : 'not read'}); nothing was saved.`);
      }
      const where = request.preset;
      if (!Number.isInteger(where.setlist) || !Number.isInteger(where.preset) || where.setlist < 0 || where.setlist > 31 ||
          where.preset < 0 || where.preset > 127) throw new Error('Unknown preset.');
      const uri = `l6device://0x${FLOOR_DEVICE.toString(16).padStart(8, '0')}:/preset/${where.setlist}/${where.preset}`;
      const result = levelSaveTo(editor, uri);
      if (result < 0) throw new Error(`HX Edit refused to save preset ${String(where.preset).padStart(3, '0')}.`);
      return { sent: true, savedAt: levelSavedTime() };
    }
    throw new Error('Unknown level action.');
  }
  return { action: levelAction };
}

if (typeof module !== 'undefined') module.exports = { createLevelView };
