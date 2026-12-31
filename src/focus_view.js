'use strict';

// Focus Mode (HX Unbound menu): the selected block shown large in its scene, in a WebView2 pane
// over HX Edit's signal flow and edit panel (focus_view.py, focus_view.cs, focus_view.html).
// This script is the pane's eyes inside HX Edit 3.82 x86: while Focus Mode is on it reads the
// preset's blocks and the selected block's values from the edit buffer by name (target_binding
// peekValue: HX Edit's own getter, the one its parameter views use) and sends what changed.
// A block picked in the pane's chain strip is selected by a click on that block in HX Edit's own
// chain (under the pane). A knob, a switch or the bypass turned in the pane is one value of the
// selected block, written as HX Edit's own sliders write it (target_binding setValue): a drag is a
// begin, its changes and an end, so HX Edit undoes it in one step. A model or a capture chosen from
// the pane's list is set as HX Edit's own block picker sets it (target_binding setModel, setIndex),
// after checking the DSP has room. Nothing else is ever written.
// (The notification handler 0x218a00 is hooked by nam_view and tone_view before this script installs, so its
// first bytes are already Frida's jump: it is guarded there, and by the launcher's check of the whole exe.)
const focusViewGuards = Object.freeze({
  '3b7e00': '558bec83ec08568b7508578bf9c70600',   // a widget's origin in the window (as nav_banner uses it)
});

// Where things sit on a DSP, in signal order. A block's place on its path is @position; @path 1 is the lower path.
const FOCUS_ENDS = Object.freeze(['inputA', 'inputB', 'split', 'join', 'outputA', 'outputB']);
const FOCUS_BLOCKS = 16;
// HX Edit's IR blocks: their IR is a slot of the IR store, read as a NAM block's capture slot is (Index)
const FOCUS_IR_MODEL = /^HD2_ImpulseResponse\d{3,4}[A-Za-z]*$/;
// The NAM A2 Full (a store build with the Full): the Workbench's Captures drawer adds it on path 1 with its Model, a store
// number 1 to 128, as one undo step (focus_view.checked_add; the Floor puts its engine on path 2 itself)
const FOCUS_FULL_MODEL = 'HD2_AmpNAMA2Full';
// The block a "capture" command may name (engine): none (the block's own), a Lite or Pedal block, or the NAM A2 Full, on
// path 1 and only as the Workbench's Version switch (keep: focus_view.checked_version, swap's fullVersion). Until
// 2026-12-30 the Full was turned away where the command comes in, without a word: the Version row said "Switching…" and
// nothing followed.
function focusCaptureEngine(value, namEngines) {
  return value.engine === undefined || namEngines.includes(value.engine) ||
    (value.engine === FOCUS_FULL_MODEL && value.keep === true && value.dsp === 0);
}
const FOCUS_FULL_ENGINE = 'HD2_AmpNAMEngine';
const FOCUS_ENGINE_KEPT = 'The NAM A2 Full is gone and the Floor has removed its engine, but HX Edit still shows the engine on path 2. Select it and click \u201cRemove the unused engine\u201d.';

// The NAM A2 Full's engine left in HX Edit's buffer: the reading before had a Full on path 1 (same preset), this one
// has none at that block (deleted, its model changed, its add undone; in the Workbench or in HX Edit) and path 2
// holds the engine alone. The Floor's route has removed it already; HX Edit's buffer keeps it. Its id, or null.
function focusStaleEngine(before, now, samePreset) {
  if (!samePreset || !Array.isArray(before) || !Array.isArray(now)) return null;
  const chain = b => b && /^block\d{1,2}$/.test(String(b.id));
  const fulls = before.filter(b => chain(b) && b.dsp === 0 && b.model === FOCUS_FULL_MODEL);
  if (!fulls.length || now.some(b => chain(b) && b.dsp === 0 && b.model === FOCUS_FULL_MODEL)) return null;
  const two = now.filter(b => chain(b) && b.dsp === 1);
  if (two.length !== 1 || two[0].model !== FOCUS_FULL_ENGINE) return null;
  // (HX Edit kept it: the same engine was there in the reading before)
  return before.some(b => chain(b) && b.dsp === 1 && b.id === two[0].id && b.model === FOCUS_FULL_ENGINE) ? two[0].id : null;
}
const FOCUS_ENGINE_GAP_MS = 1500;
// The rule's memory over the full readings: {blocks, key, seen: {id, at} | null, dropped: id | null} or null. key: the
// preset as read now (null: unknown or the last good header standing in, never counted); busy: a knob drag, grid job,
// follow or preset load open (no drop then: it could join that undo step). The engine is dropped when two readings at
// least FOCUS_ENGINE_GAP_MS apart both find it stale against the same reading with the Full. still: an engine dropped
// last time that the reading still shows (HX Edit took the remove but kept it). Returns {memory, drop, still}.
function focusEngineStep(memory, blocks, key, now, busy) {
  if (busy || key === null) return {memory, drop: null, still: null};
  const still = memory && memory.dropped && memory.key === key && blocks.some(b => b && b.dsp === 1 && b.id === memory.dropped && b.model === FOCUS_FULL_ENGINE) ? memory.dropped : null;
  const stale = memory ? focusStaleEngine(memory.blocks, blocks, memory.key === key) : null;
  if (!stale) return {memory: {blocks, key, seen: null, dropped: null}, drop: null, still};
  if (!memory.seen || memory.seen.id !== stale) return {memory: {...memory, seen: {id: stale, at: now}}, drop: null, still: null};
  if (now - memory.seen.at < FOCUS_ENGINE_GAP_MS) return {memory, drop: null, still: null};
  return {memory: {blocks, key, seen: null, dropped: stale}, drop: stale, still: null};
}
// A block's @type when it is an amp with its cab (HX Edit's Amp+Cab category; nam_catalog.BLOCK_TYPES)
const FOCUS_AMP_CAB_TYPE = 3;

// The preset as the pane draws it, from a reader peek(dsp, place, key). Pure: tests run it on a fake reader.
//   blocks: [{dsp, id, model, position, path, enabled, slot, fullModel, cab}] (slot: a NAM block's capture slot; fullModel:
//   the NAM A2 Full's Model, a store number; cab: an amp with its cab in one block, HX Edit's Amp+Cab: @type 3)
//   selected: {dsp, id} or null; values: the selected block's {parameter: value}
function focusSnapshot(peek, cursor, parameters, namEngines) {
  const blocks = [];
  for (const dsp of [0, 1]) {
    const places = [...FOCUS_ENDS, ...Array.from({length: FOCUS_BLOCKS}, (_, index) => 'block' + index)];
    for (const id of places) {
      const model = peek(dsp, id, '@model');
      if (typeof model !== 'string' || !model) continue;
      const block = {dsp, id, model};
      const position = peek(dsp, id, '@position'), path = peek(dsp, id, '@path');
      block.position = Number.isInteger(position) ? position : null;
      block.path = path === 1 ? 1 : 0;
      block.enabled = peek(dsp, id, '@enabled') !== false;
      if (peek(dsp, id, '@type') === FOCUS_AMP_CAB_TYPE) block.cab = true;
      // Where an input takes its signal and an output sends it (HX Edit's input_type / output_type lists), and the
      // split's and the mixer's own settings: the Workbench draws the routing from them.
      const route = id.startsWith('input') ? peek(dsp, id, '@input') : id.startsWith('output') ? peek(dsp, id, '@output') : undefined;
      if (Number.isInteger(route)) block[id.startsWith('input') ? 'input' : 'output'] = route;
      if (id === 'split' || id === 'join') {
        const own = {};
        for (const key of parameters[model] || []) {
          const value = peek(dsp, id, key);
          if (typeof value === 'number' || typeof value === 'boolean') own[key] = value;
        }
        block.values = own;
      }
      if (namEngines.includes(model) || FOCUS_IR_MODEL.test(model)) {
        const slot = peek(dsp, id, 'Index');
        block.slot = Number.isInteger(slot) ? slot : null;
      }
      // (the NAM A2 Full's Model: a store number, its own field; never "slot", which names a User IR slot elsewhere)
      if (model === FOCUS_FULL_MODEL) {
        const number = peek(dsp, id, 'Index');
        block.fullModel = Number.isInteger(number) ? number : null;
      }
      blocks.push(block);
    }
  }
  let selected = null, values = {};
  const at = cursor && blocks.find(block => block.dsp === cursor.dsp && block.id === cursor.block);
  if (at) {
    selected = {dsp: at.dsp, id: at.id};
    for (const key of parameters[at.model] || []) {
      const value = peek(at.dsp, at.id, key);
      if (typeof value === 'number' || typeof value === 'boolean') values[key] = value;
    }
  }
  return {blocks, selected, values};
}

// The selected block: the preset's own cursor (global "@cursor_dsp" / "@cursor_group", which HX Edit writes with every
// click on its chain, on either of its tabs, and when the Floor selects), else the edit panel's (toneView.cursorBlock).
// {dsp, block} or what the panel gave. Pure: tests run it.
// The block an add made, once a full reading shows it at its place. follow: {dsp, lane, place, model}: the model
// that was added (a capture: NAM's engine, found as any NAM engine; an IR: that IR block). Before, only a NAM engine
// was looked for, so an IR block that HX Edit was slow to show never got the IR dragged onto the chain (review of
// PR #7).
function focusAddMade(blocks, follow, namEngines) {
  const wanted = block => namEngines.includes(follow.model) ? namEngines.includes(block.model) : block.model === follow.model;
  return (blocks || []).find(block => block.dsp === follow.dsp && /^block\d{1,2}$/.test(block.id) && block.position === follow.place &&
                                      block.path === follow.lane && wanted(block)) || null;
}

// The last ended preview's own undo steps when HX Edit's undo position is right after them (Undo) or right before
// them with them still to redo (Redo): {count, tainted}; else null (toneView.previewSteps).
function focusPreviewSteps(steps, at, size, undoing, canRedo) {
  // (steps: one interval or a list of them; the list is followed as a chain: focusPreviewChain)
  return focusPreviewChain(Array.isArray(steps) ? steps : steps ? [steps] : [], at, size, undoing, canRedo);
}
// Every ended preview's own steps joined where one ends and the next begins (two previews stopped in a row: 1->3 then
// 3->5): Undo at 5 steps over both, back to 1, then undoes the change before them; Redo from 1 the same forward. A
// preview with a change made during it (tainted) ends the chain: one press undoes it with that change. {count (steps to
// take), tainted, chain (previews)} or null when the position is not at a preview's edge (PR #9 review, P1). Pure.
function focusPreviewChain(list, at, size, undoing, canRedo) {
  if (!Array.isArray(list) || !list.length || !Number.isInteger(at) || !(size >= 2 && size <= 1024)) return null;
  if (!undoing && !canRedo) return null;
  let here = at, count = 0, chain = 0, tainted = false;
  const used = new Set();
  while (chain < 16) {
    const index = list.findIndex((s, k) => !used.has(k) && s && (undoing ? s.to === here : s.from === here));
    if (index < 0) break;
    const s = list[index], steps = (s.to - s.from + size) % size;
    if (steps < 1 || steps > 8) break;
    used.add(index); count += steps; chain++; here = undoing ? s.from : s.to;
    if (s.tainted) { tainted = true; break; }
  }
  return chain ? {count, tainted, chain} : null;
}

// A finished preview's undo steps no longer in HX Edit's history: with nothing to redo, the undo position is inside
// them or below them (a new step made there wrote over them), or so far past them that the ring came round. Pure.
function focusStepsGone(steps, at, size) {
  const count = (steps.to - steps.from + size) % size, past = (at - steps.from + size) % size;
  return past < count || past > size - 9;
}

function focusCursor(panel, dsp, group) {
  if ([0, 1].includes(dsp) && typeof group === 'string' && /^(block\d{1,2}|split|join|input[AB]|output[AB])$/.test(group)) {
    return {...(panel || {}), dsp, block: group};
  }
  return panel;
}

// Between full readings, only what a knob, a switch or a footswitch changes: each block's bypass (and a NAM
// block's capture slot) and the selected block's values. null when the blocks themselves are no longer the same
// (the selected block's model changed, or the cursor is on a block not seen yet): read everything again.
function focusValues(peek, blocks, cursor, parameters, namEngines) {
  const next = blocks.map(block => {
    const copy = {...block, enabled: peek(block.dsp, block.id, '@enabled') !== false};
    if (namEngines.includes(block.model) || FOCUS_IR_MODEL.test(block.model)) {
      const slot = peek(block.dsp, block.id, 'Index');
      copy.slot = Number.isInteger(slot) ? slot : null;
    }
    if (block.model === FOCUS_FULL_MODEL) {
      const number = peek(block.dsp, block.id, 'Index');
      copy.fullModel = Number.isInteger(number) ? number : null;
    }
    return copy;
  });
  let selected = null, values = {};
  if (cursor && cursor.block) {
    const at = next.find(block => block.dsp === cursor.dsp && block.id === cursor.block);
    if (!at || peek(at.dsp, at.id, '@model') !== at.model) return null;
    selected = {dsp: at.dsp, id: at.id};
    for (const key of parameters[at.model] || []) {
      const value = peek(at.dsp, at.id, key);
      if (typeof value === 'number' || typeof value === 'boolean') values[key] = value;
    }
  }
  return {blocks: next, selected, values};
}

// Where to click HX Edit's own chain to select a block: its cell in the DSP's chain panel, low in the cell (on
// the name, clear of the bypass and delete buttons that show over the picture). A panel is ten cells wide
// (the input, eight blocks, the output) and two paths high. null for what has no cell of its own.
function focusChainPoint(box, block) {
  if (!box || !block || ![box.x, box.y, box.w, box.h].every(Number.isFinite)) return null;
  let column, row;
  if (block.id === 'inputA' || block.id === 'inputB') { column = 0; row = block.id === 'inputB' ? 1 : 0; }
  else if (block.id === 'outputA' || block.id === 'outputB') { column = 9; row = block.id === 'outputB' ? 1 : 0; }
  else if (/^block\d{1,2}$/.test(block.id) && Number.isInteger(block.position) && block.position >= 0 && block.position < 8) {
    column = block.position + 1; row = block.path === 1 ? 1 : 0;
  } else return null;
  // (on the block's picture, 40 % down its lane: not on the name under it. A block whose bypass has a custom footswitch
  // label shows that label there, and HX Edit opens its BYPASS/CONTROLLER ASSIGN tab on a click on it, to edit the
  // label: live 2026-11-25 14:27:41, 031's "Godzilla" block; from then on HX Edit's panel followed no selection)
  return {x: Math.round(box.x + (column + .5) * box.w / 10), y: Math.round(box.y + (row + .4) * box.h / 2)};
}

// Requests from the pane wait here until HX Edit's UI thread takes them. Of a drag's many changes to one
// value only the newest waits; a begin or an end is never dropped. Pure: tests run it.
function focusQueue(queue, command, limit = 32) {
  const same = item => item.dsp === command.dsp && item.id === command.id && item.key === command.key;
  if (command.phase === 'move') {
    const last = queue[queue.length - 1];
    if (last && last.phase === 'move' && same(last)) { queue[queue.length - 1] = command; return queue; }
  }
  if (queue.length >= limit) {
    const drop = queue.findIndex(item => item.phase === 'move');
    if (drop < 0) return queue;                                          // full of begins and ends: the new one is refused
    queue.splice(drop, 1);
  }
  queue.push(command);
  return queue;
}

// A value read back from HX Edit is the value written (a float as HX Edit keeps it; an on/off as a flag or a number).
function focusSameValue(read, wanted) {
  if (typeof wanted === 'boolean') return read === wanted || (typeof read === 'number' && (read !== 0) === wanted);
  return typeof read === 'number' && typeof wanted === 'number' && Math.abs(read - wanted) <= Math.max(1e-4, Math.abs(wanted) * 1e-5);
}

// One step of a Snapshot values grid change to a snapshot that is not on (focus_view.js gridStep, review R5). A recall
// only asks HX Edit for the snapshot: it reports the new number some 150 ms later and the snapshot's values arrive later
// still, so a value written in the same breath landed in the snapshot that was on (Levels waits the same way:
// nam_level_flow _land, LANDED on the snapshot before a write). Stages, one reading apart at least:
//   landing   - recalled; written once HX Edit is on the snapshot `landed` ms after the recall
//   written   - written; the snapshot that was on is recalled once the value reads back on that snapshot
//   returning - recalled back; over once HX Edit is on that snapshot again
// job: {stage, from, to, value, preset, at (when the stage began)}; seen: what HX Edit has now {snapshot, preset (its
// setlist:number, null when unknown or another preset was loaded), editor (still the job's editor), value (the
// control, read only once written)}. Another preset or editor ends the job at once: nothing written before the write,
// nothing recalled into another preset after it. Returns {job (null when over), do: 'wait' | 'write' | 'restore' |
// 'done' | 'abort', why}. Pure: tests run it.
function focusGridStep(job, seen, now, landed = 1000, latest = 5000) {
  const elapsed = now - job.at;
  if (!seen.editor || seen.preset === null || seen.preset !== job.preset) {
    return {job: null, do: 'abort', why: !seen.editor ? 'editor' : 'preset', written: job.stage !== 'landing'};
  }
  const back = why => ({job: {...job, stage: 'returning', at: now}, do: 'restore', why});
  if (job.stage === 'landing') {
    if (seen.snapshot === job.to && elapsed >= landed) return {job: {...job, stage: 'written', at: now}, do: 'write'};
    // (not there in time: nothing written; the snapshot that was on is asked for again, after a late arrival too)
    if (elapsed > latest) return back('not-landed');
    return {job, do: 'wait'};
  }
  if (job.stage === 'written') {
    if (seen.snapshot !== job.to) return {job: null, do: 'done', why: 'snapshot-moved'};   // someone else recalled one
    if (focusSameValue(seen.value, job.value)) return back(null);
    if (elapsed > latest) return back('not-confirmed');
    return {job, do: 'wait'};
  }
  if (seen.snapshot === job.from) return {job: null, do: 'done', why: null};
  if (elapsed > latest) return {job: null, do: 'done', why: 'not-returned'};
  return {job, do: 'wait'};
}

// A snapshot job (Amp per snapshot, snapshot_amps.js): values written into several snapshots of one block, one after the
// other, the way the Snapshot values grid writes one (focusGridStep): each snapshot recalled, written once HX Edit is
// on it, the next recalled once every value reads back; at the end the snapshot that was on comes back (back) or the
// last one stays (a Change on one row: the player hears the amp there). A snapshot that cannot be reached or whose
// values do not read back is passed over and named (failed); nothing is retried by itself.
// job: {steps: [{snapshot, values: {key: value}}], i, stage: 'landing' | 'written' | 'returning', from, back, here (the
// first step is the snapshot that was on: no recall, written at once), preset, at, failed: [{snapshot, why}], written:
// [snapshot]}; seen: {snapshot, preset, editor, values (each key of the step, read only once written)}. Another preset
// or editor ends the job at once. Returns {job (null when over), do: 'wait' | 'write' | 'recall' | 'restore' | 'done' |
// 'abort', snapshot (to recall), why, failed, written}. Pure: tests run it.
function focusSnapJobNext(job, why, now, onSnapshot) {
  const step = job.steps[job.i];
  const failed = why ? [...job.failed, {snapshot: step.snapshot, why}] : job.failed;
  const written = why ? job.written : [...job.written, step.snapshot];
  const i = job.i + 1;
  if (i < job.steps.length) return {job: {...job, i, stage: 'landing', at: now, failed, written, here: false}, do: 'recall', snapshot: job.steps[i].snapshot, failed, written};
  if (job.back && onSnapshot !== job.from) return {job: {...job, i, stage: 'returning', at: now, failed, written}, do: 'restore', snapshot: job.from, failed, written};
  return {job: null, do: 'done', why: null, failed, written};
}
function focusSnapJobStep(job, seen, now, landed = 1000, latest = 5000) {
  const elapsed = now - job.at;
  if (!seen.editor || seen.preset === null || seen.preset !== job.preset) {
    const left = job.steps.slice(job.i + (job.stage === 'landing' ? 0 : 1)).map(s => ({snapshot: s.snapshot, why: 'stopped'}));
    return {job: null, do: 'abort', why: !seen.editor ? 'editor' : 'preset', failed: [...job.failed, ...left], written: job.written};
  }
  if (job.stage === 'returning') {
    if (seen.snapshot === job.from) return {job: null, do: 'done', why: null, failed: job.failed, written: job.written};
    if (elapsed > latest) return {job: null, do: 'done', why: 'not-returned', failed: job.failed, written: job.written};
    return {job, do: 'wait'};
  }
  const step = job.steps[job.i];
  if (job.stage === 'landing') {
    if (seen.snapshot === step.snapshot && (elapsed >= landed || (job.here && job.i === 0))) return {job: {...job, stage: 'written', at: now}, do: 'write'};
    if (elapsed > latest) return focusSnapJobNext(job, 'not-landed', now, seen.snapshot);
    return {job, do: 'wait'};
  }
  // written
  if (seen.snapshot !== step.snapshot) {             // (someone else recalled a snapshot: the job stops there)
    const left = job.steps.slice(job.i).map(s => ({snapshot: s.snapshot, why: 'snapshot-moved'}));
    return {job: null, do: 'done', why: 'snapshot-moved', failed: [...job.failed, ...left], written: job.written};
  }
  const values = seen.values || {};
  if (Object.entries(step.values).every(([key, value]) => focusSameValue(values[key], value))) return focusSnapJobNext(job, null, now, seen.snapshot);
  if (elapsed > latest) return focusSnapJobNext(job, 'not-confirmed', now, seen.snapshot);
  return {job, do: 'wait'};
}
// The job's steps in the order they are run: the snapshot that is on first (written without a recall), then the others
// in their order. Duplicates and snapshots outside 0..7 were refused before (focus_view.checked_snap_job).
function focusSnapJobOrder(steps, now) {
  return [...steps.filter(s => s.snapshot === now), ...steps.filter(s => s.snapshot !== now).sort((a, b) => a.snapshot - b.snapshot)];
}
// The script's own check of a snapshot job the launcher sent (focus_view.checked_snap_job checked it first): a block of
// the chain, a short token, controllers {key: 0 | 19}, up to 8 steps of distinct snapshots with up to 16 values each;
// Index a whole number 1..last (the amp's number), every other value a number or an on/off.
function focusSnapJobValid(value, chainBlock, last) {
  const keyOk = key => typeof key === 'string' && /^(?:[A-Za-z0-9_]{1,48}|@enabled)$/.test(key);
  if (!value || ![0, 1].includes(value.dsp) || typeof value.id !== 'string' || !chainBlock.test(value.id)) return false;
  if (typeof value.token !== 'string' || !/^[A-Za-z0-9-]{1,24}$/.test(value.token) || ![undefined, true, false].includes(value.back)) return false;
  const controllers = value.controllers === undefined ? {} : value.controllers;
  if (!controllers || typeof controllers !== 'object' || Array.isArray(controllers) || Object.keys(controllers).length > 16 ||
      !Object.entries(controllers).every(([key, code]) => keyOk(key) && key !== '@enabled' && (code === 0 || code === 19))) return false;
  if (!Array.isArray(value.steps) || value.steps.length > 8 || new Set(value.steps.map(s => s && s.snapshot)).size !== value.steps.length) return false;
  return value.steps.every(s => s && Number.isInteger(s.snapshot) && s.snapshot >= 0 && s.snapshot <= 7 && s.values && typeof s.values === 'object' &&
    !Array.isArray(s.values) && Object.keys(s.values).length >= 1 && Object.keys(s.values).length <= 16 &&
    Object.entries(s.values).every(([key, v]) => keyOk(key) && (key === 'Index' ? Number.isInteger(v) && v >= 1 && v <= last : typeof v === 'boolean' || Number.isFinite(v))));
}

// Whether a DSP has room for model `next` in place of model `now`, as HX Edit itself decides it: what the Floor's
// meter shows on the DSP (dsp_meter.js: what its blocks use of what they may), less what the block replaced uses
// there, plus the new model's own figure in HX Edit's catalog (costs.admit: HelixModelDefs; a NAM block: the Floor
// firmware's declared NAM cost: 36 of 75 on 3600 firmware, 32.5 on 3250). Seen live 2026-11-26 12:53
// (owner-trials 20261126-121349, preset 006): a NAM capture added at 42.2 used and a capture swapped in for a 23 block
// at 65.2 were refused by HX Edit (-8611: 42.2 + 36 and 65.2 - 23 + 36 are over 75) though the capture used 27 on the
// meter once in; the same add went through at 25.2, and a Litigator (17) after it at 52.2. For stock models the meter
// and the catalog agree (Litigator 17 / 17, Archetype Clean 23.0 / 23.05); so do NAM blocks on the Floor's current
// firmware, whose meter counts declared costs (2026-11-27, 807b4dbb: Deluxe Reverb 32.4 at 3250), so a NAM block is
// never measured (focusMeasured) and what it frees is its declared figure too.
// costs: {admit: HX Edit's figures by model, real: what the meter measured by model}; a plain map is taken as both.
// now / next: cost keys (focusCostKey). null when it fits or cannot be known; else the words for the user.
function focusRoom(view, costs, now, next, dsp) {
  if (!view || typeof view.used !== 'number' || typeof view.budget !== 'number') return null;
  const admit = (costs && costs.admit) || costs || {}, real = (costs && costs.real) || costs || {};
  const base = key => String(key).split('#')[0];
  const number = value => { const n = Number(value); return Number.isFinite(n) ? n : NaN; };
  // (what the block replaced uses on the meter: its model's measured figure, else HX Edit's. A capture's key, a NAM
  // block's, is never measured: it uses its model's declared figure, admit, as every NAM block does)
  const uses = key => {
    if (key == null) return 0;
    const own = String(key).includes('#') ? NaN : number(real[key]);
    return Number.isFinite(own) ? own : number(admit[base(key)]) || 0;
  };
  const declared = number(admit[base(next)]);
  const cost = Number.isFinite(declared) ? declared : number(real[next]);
  if (!Number.isFinite(cost)) return null;
  const free = view.budget - view.used + uses(now);
  if (Math.round((cost - free) * 10) / 10 <= 0) return null;
  const share = units => Math.max(0, Math.round(100 * units / view.budget));
  return `Not enough room on DSP ${dsp + 1}: HX Edit needs ${share(cost)}% of it free for that block, and ${share(free)}% is free. ` +
         `Remove or change a block on Path ${dsp + 1} first.`;
}
// HX Edit's answer -8611 to an add or a model change: the DSP has no room for it by HX Edit's own count (focusRoom;
// four of them live 2026-11-26 12:52-12:53). -2 to an add: the Floor did not take the block on that place (path 2 while
// a NAM A2 Full is on path 1 gave it). A capture added whose slot could not be set after it (target_binding
// addCapture): the block stays, as one undo step. The words for the user, else null (another answer).
function focusRefusal(error, dsp) {
  const message = String(error && error.message || error);
  const unset = /the block was added but its (capture|IR) could not be set/.exec(message);
  if (unset) return `The block was added, but its ${unset[1]} could not be set. Undo removes it.`;
  if (/adding the block was rejected \(-2\)/.test(message)) return 'The Floor refused this block here (not enough DSP, or the place is taken).';
  if (!/\(-8611\)/.test(message)) return null;
  const path = Number.isInteger(dsp) && dsp >= 0 && dsp <= 1 ? ' on DSP ' + (dsp + 1) : '';
  return `HX Edit refused it: not enough room${path} for that block by its own count. Remove or change a block` +
         (path ? ` on Path ${dsp + 1}` : '') + ' first.';
}
// The pane's chain changes the page is told about when HX Edit did not make them.
const FOCUS_CHANGE_ACTIONS = ['add', 'remove', 'move', 'moveSplit', 'route', 'endpoint', 'assign', 'snapValue', 'snapJob', 'splitType', 'redo', 'ir', 'undo', 'rename', 'snapColor'];
// The notice for a pane command that failed (command: {action, dsp}), else null. liteStore: a Floor whose capture store
// holds its NAM Lite captures (options.focusLiteStore). -8611 (no DSP room) in its own words (focusRefusal); there a
// capture swap that failed is said too: -8200, the model change refused (seen once, an engine-changing swap), as such.
function focusFailureNotice(error, command, liteStore) {
  const refused = ['add', 'capture', 'model'].includes(command.action) ? focusRefusal(error, command.dsp) : null;
  if (refused) return refused;
  if (command.action === 'capture' && liteStore === true)
    return /\(-8200\)/.test(String(error && error.message || error)) ? 'The Floor refused the change; try again.' : 'HX Edit did not make that change.';
  return FOCUS_CHANGE_ACTIONS.includes(command.action) ? 'HX Edit did not make that change.' : null;
}
// Where a chain change that failed was going, for its trace line: an add's path, lane, place and what was added; an
// IR change's block and slot. {} for anything else.
function focusFailedTarget(command) {
  const keys = command && command.action === 'add' ? ['dsp', 'lane', 'place', 'symbol', 'slot', 'engine'] :
               command && command.action === 'ir' ? ['dsp', 'id', 'slot'] : [];
  return Object.fromEntries(keys.filter(key => command[key] !== undefined).map(key => [key, command[key]]));
}

// What moves a block's controls and how its snapshots differ (the Workbench's Bypass and controllers / Snapshot
// values tabs), from the preset's tree as HX Edit's own controller view reads it (target_binding peekTree):
//   controller "dsp0.block1.Gain.@controller" / "@min" / "@max" / "@cc" / "@snapshot_disable";
//   footswitch "dsp0.block1.@fs_index" / "@fs_customlabel" / "@fs_customcolor" / "@fs_momentary" / "@fs_enabled";
//   snapshot0..7 "blocks.dsp0.block1" (on or off) and "controllers.dsp0.block1.Gain.@value".
// Only what is there is kept. tree(group, key) -> a value or undefined. Pure: tests run it.
function focusAssign(tree, block, keys) {
  const at = `dsp${block.dsp}.${block.id}`, kept = value => value !== undefined && value !== null, links = focusLinks(tree, block, keys);
  const snapshots = [];
  for (let s = 0; s < 8; s++) {
    const values = {};
    for (const key of keys) { const value = tree('snapshot' + s, `controllers.${at}.${key}.@value`); if (kept(value)) values[key] = value; }
    const on = tree('snapshot' + s, `blocks.${at}`);
    snapshots.push({...(kept(on) ? {on} : {}), values});
  }
  return {dsp: block.dsp, id: block.id, controls: links.controls, footswitch: links.footswitch, snapshots};
}
// The controllers and the footswitch alone ({controls, footswitch}: focusAssign, a Version switch)
function focusLinks(tree, block, keys) {
  const at = `dsp${block.dsp}.${block.id}`, kept = value => value !== undefined && value !== null;
  const controls = {};
  for (const key of keys) {
    const found = {};
    for (const [name, field] of [['controller', '@controller'], ['min', '@min'], ['max', '@max'], ['cc', '@cc'], ['snapshotOff', '@snapshot_disable']]) {
      const value = tree('controller', `${at}.${key}.${field}`);
      if (kept(value)) found[name] = value;
    }
    if (Object.keys(found).length) controls[key] = found;
  }
  const footswitch = {};
  for (const [name, field] of [['index', '@fs_index'], ['label', '@fs_customlabel'], ['color', '@fs_customcolor'], ['ledColor', '@fs_ledcolor'],
                               ['momentary', '@fs_momentary'], ['enabled', '@fs_enabled'], ['cc', '@cc']]) {
    const value = tree('footswitch', `${at}.${field}`);
    if (kept(value)) footswitch[name] = value;
  }
  return {controls, footswitch};
}
// What a Version switch writes back of a block's links (focusLinks before and after the type change): HX Edit takes the
// controllers off a block whose type changes (a Floor, 2026-12-23). Every control a pedal, a footswitch, a Variax knob or
// a MIDI CC moved, with its range, and the block's footswitch, only where they differ now. Never Snapshots (19): those
// need each snapshot's values too (snapshot_amps.js). keys: the new model's. The order counts: a controller just set
// starts on the whole range. [{group, key, value, kind}] for target_binding writeTree. Pure: tests run it.
function focusLinksBack(before, after, block, keys) {
  const at = `dsp${block.dsp}.${block.id}`, out = [], was = before || {}, now = after || {};
  const put = (group, key, value, kind) => out.push({group, key: `${at}.${key}`, value, kind});
  for (const [key, b] of Object.entries(was.controls || {})) {
    if (!keys.includes(key) || !Number.isInteger(b.controller) || b.controller < 1 || b.controller === 19) continue;
    const a = (now.controls || {})[key] || {}, again = a.controller !== b.controller;
    if (again) put('controller', `${key}.@controller`, b.controller, 'enum');
    for (const end of ['min', 'max']) if (Number.isFinite(b[end]) && (again || !focusSameValue(a[end], b[end]))) put('controller', `${key}.@${end}`, b[end], 'float');
    if (Number.isInteger(b.cc) && b.controller === 18 && (again || a.cc !== b.cc)) put('controller', `${key}.@cc`, b.cc, 'enum');
    if (b.snapshotOff === true && (again || a.snapshotOff !== true)) put('controller', `${key}.@snapshot_disable`, true, 'bool');
  }
  const b = was.footswitch || {}, a = now.footswitch || {}, again = Number.isInteger(b.index) && b.index > 0 && a.index !== b.index;
  if (again) put('footswitch', '@fs_index', b.index, 'enum');
  if (Number.isInteger(b.index) && b.index > 0) {
    if (typeof b.label === 'string' && b.label.length <= 32 && a.label !== b.label) put('footswitch', '@fs_customlabel', b.label, 'text');
    if (Number.isInteger(b.color) && a.color !== b.color) put('footswitch', '@fs_customcolor', b.color, 'enum');
    if (typeof b.momentary === 'boolean' && a.momentary !== b.momentary) put('footswitch', '@fs_momentary', b.momentary, 'bool');
  }
  if (Number.isInteger(b.cc) && b.cc > 0 && a.cc !== b.cc) put('footswitch', '@cc', b.cc, 'enum');
  return out;
}

// The models' costs measured on the Floor's own meter (the Workbench's dsp_costs.py), each in place of HX Edit's
// estimate: {model: used units}, only plausible figures kept. Never a NAM block's (nam: the NAM engines' models) nor a
// capture's ("<model>#<capture id>", kept before v0.7.3): every NAM block counts the firmware's declared cost, HX
// Edit's own catalog figure (costs.admit), whatever capture it plays; the Floor's meter counts declared costs.
function focusMeasured(found, nam) {
  const kept = {}, engines = Array.isArray(nam) ? nam : ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'];
  if (!found || typeof found !== 'object') return kept;
  for (const [key, cost] of Object.entries(found).slice(0, 4000)) {
    if (/^[A-Za-z0-9_]{3,64}$/.test(key) && !engines.includes(key) && typeof cost === 'number' && Number.isFinite(cost) && cost > 0 && cost <= 75) kept[key] = cost;
  }
  return kept;
}
// A block's cost key (dsp_costs.key_of): its model, or "<model>#<capture id>" when its slot holds a capture of the
// library (captures: state.captures [{slot, id}]).
function focusCostKey(model, slot, captures) {
  const capture = Number.isInteger(slot) && slot >= 1 ? (captures || []).find(c => c && c.slot === slot) : null;
  return capture && /^[0-9a-f]{64}$/.test(String(capture.id || '')) ? model + '#' + capture.id : model;
}

// The pane's place: the main window from its top (over HX Edit's own toolbar: the pane has its own, with the
// preset, the snapshot, undo and the DSP meters) down to the edit panel's bottom, across the whole window; HX
// Edit's status bar stays. sf/ed/main: {x, y, w, h} of the signal flow view ('sfvc'), the editor view ('edvw')
// and the window's root view ('main'), in client coordinates.
function focusFirstBlock(blocks) {
  // The block shown when a preset comes up with nothing selected: the first block of the chain in signal order
  // (path 1 before path 2; at the same place the upper lane first). Never an input, an output, the split or the
  // join. null for a preset with no blocks.
  const chain = (blocks || []).filter(block => /^block\d+$/.test(block.id) && Number.isInteger(block.position));
  chain.sort((a, b) => a.dsp - b.dsp || a.position - b.position || a.path - b.path);
  return chain.length ? {dsp: chain[0].dsp, id: chain[0].id} : null;
}
// HX Edit's status strip (keepStrip): the panes' dark gray while a pane covers HX Edit (Workbench, Classic+, Rig on
// stage, Focus), HX Edit's own (29, 29, 29) in Classic. Its colour is looked at, not remembered: about once a second
// (FOCUS_STRIP_CHECK_MS) and at once when the colour wanted changes, it is written only when it is not the one wanted.
// Remembered as written, it stayed wrong after layout switches (N1, Nick's own use of 0b2a854: the old gray on a pane
// layout, the new gray on Classic): HX Edit redraws the strip from its own style, and a turn-off write held back by
// the retry wait was never made. track: {want, why, at, said} or null; cause: why the colour wanted changed.
// focusStripDue -> {due, track}; focusStripTrace(track, dark, result) -> {trace (for the trace, or null), track}:
// each change of the colour wanted, and each write, traced {strip: dark|stock, why, wrote}; why "repainted" when the
// strip had gone back by itself. Pure.
const FOCUS_STRIP_CHECK_MS = 1000;
function focusStripDue(track, dark, cause, now) {
  const t = track || {want: null, why: '', at: 0, said: ''};
  if (t.want !== dark) {
    return {due: true, track: {...t, want: dark, at: now, why: (t.want === null ? 'start-' : '') + (cause || (dark ? 'pane-on' : 'classic'))}};
  }
  if (now - t.at < FOCUS_STRIP_CHECK_MS) return {due: false, track: t};
  return {due: true, track: {...t, at: now}};
}
// A write is repainted at once and the screen read back ({painted, rgb}); with the colour right but the screen not,
// the look repaints it ({redrawn}: "redrawn"), at most three times until the next write (live 2026-11-26 11:30: the
// screen stayed one write behind the colour).
function focusStripTrace(track, dark, result) {
  if (result && result.found) {
    const wrote = !result.same;
    const trace = track.why || wrote || result.redrawn ? {strip: dark ? 'dark' : 'stock', why: track.why || (wrote ? 'repainted' : 'redrawn'), wrote,
                                        ...(result.was ? {was: result.was} : {}), kind: result.kind, offset: result.offset,
                                        ...('painted' in result ? {painted: result.painted, rgb: result.rgb} : {}),
                                        ...(result.redrawn ? {redrawn: result.redrawn, before: result.before} : {})} : null;
    return {trace, track: {...track, why: '', said: ''}};
  }
  const word = JSON.stringify(result || null);
  if (word === track.said) return {trace: null, track};
  return {trace: {...(result || {}), strip: 'none', why: track.why || 'check'}, track: {...track, said: word}};
}
function focusCaptures(found, previous, inventory) {
  // The captures on the Floor for the pane's names and pictures. A change to the chain makes HX Edit announce a
  // new signal flow, which sends the whole slot list back to be checked (2-4 s): checked, it is empty meanwhile.
  // While that check runs (inventory.state 'refreshing'), a capture seen before stays on a slot the list still
  // shows (inventory.entries: [slot, contentId], kept through the check; a slot changed or deleted leaves it).
  const now = Array.isArray(found) ? found : [];
  if (!inventory || inventory.state !== 'refreshing' || !Array.isArray(previous) || !Array.isArray(inventory.entries)) return now;
  const have = new Set(now.map(c => c.slot)), shown = new Set(inventory.entries.map(entry => entry[0]));
  const kept = previous.filter(c => !have.has(c.slot) && shown.has(c.slot));
  return kept.length ? now.concat(kept).sort((a, b) => a.slot - b.slot) : now;
}
function focusPresetNames(names, preset) {
  // The setlist's preset names for the bar's list, only when HX Edit's list is the loaded preset's own setlist:
  // its row for the loaded preset must carry that preset's name (the sidebar can show another setlist, and a
  // name changed but not saved differs too). Otherwise null: the bar keeps its arrows and offers no list.
  if (!Array.isArray(names) || names.length !== 128 || !names.every(name => typeof name === 'string')) return null;
  if (!preset || !Number.isInteger(preset.number) || preset.number < 0 || preset.number > 127) return null;
  const clean = names.map(name => name.trim().slice(0, 32));
  return clean[preset.number] === String(preset.name || '').trim() ? clean : null;
}
// The Workbench's look at another setlist (Batch 3, setlists.js): once HX Edit's list has been asked for that
// setlist's names, its rows change when the Floor answers. The reading is taken once the rows have stood still for
// FOCUS_LOOK_SETTLE_MS and differ from what the list showed before (or at once when the list showed that setlist
// already: same). Rows that never change are not taken as the other setlist's (the ask may not have worked): failed
// after FOCUS_LOOK_SAME_MS, and "Try again" then reads them as they stand (the list shows that setlist by then); nothing
// usable after FOCUS_LOOK_GIVE_UP_MS: failed. Never another setlist's names under this one's.
// A slow first answer is not a failure (live check 2026-11-24 10:13: the first look after a launch took ~2.7 s, the
// later ones 0.6-0.9 s): FOCUS_LOOK_SAME_MS is 6 s, and a look called failed that way keeps being watched (watch) until
// Look sync (docs/LIVE_LOOK.md section 11, settings.json "lookMarksPreset", on unless false): the undo step that marked
// the preset changed for a look draft (mark: {key, at}, HX Edit's undo position right after it) is undone only on the
// same preset and only while nothing came after it: the position still exactly there. Anything else leaves it.
function focusLookUnmark(mark, key, at) {
  return !!mark && typeof key === 'string' && mark.key === key && Number.isInteger(at) && at === mark.at;
}
// ... and taken back only by HX Edit's undo clear (target_binding clearUndo: an Undo of the step would send the whole
// preset to the Floor), so only while the mark is HX Edit's whole history: nothing to undo before it (alone), nothing to
// redo after it, and its step the one to undo now. Otherwise the preset stays marked: the user saves it or leaves it.
function focusLookClear(mark, key, at, can) {
  return focusLookUnmark(mark, key, at) && mark.alone === true && !!can && can.undo === true && can.redo === false;
}
// The metronome tile's mark (docs/FLOOR-SETTINGS.md "The metronome tile"; mark: {key, at, saves}): the loaded preset has
// metronome values on the Floor that are not saved. At each reading, now: {key, at: HX Edit's undo position, saves: when
// it last saved, changed: its own changed state}. 'other': another preset is loaded; 'saved': HX Edit saved, or took its
// changed state back with the undo position where it was (a save, or the same preset loaded again); 'again': an Undo or
// Redo took the changed state away, and the values on the Floor are still unsaved, so it is set again; null: it stands.
function focusMetronomeMark(mark, now) {
  if (!mark || !now.key) return null;
  if (now.key !== mark.key) return 'other';
  if (now.saves !== mark.saves) return 'saved';
  if (now.changed !== false) return null;
  return Number.isInteger(now.at) && now.at !== mark.at ? 'again' : 'saved';
}
// HX Edit's Undo and Redo drive the look: an Undo (what 'undo') that starts at the mark (mark.at) takes it back, so
// the draft is parked ('park': the saved look shown again); a Redo from just before it (mark.from) back to it brings
// the draft back ('restore'). from / to: HX Edit's undo position before and after the call. One mark covers every
// look change since the saved look, so one Undo takes all of them back.
function focusLookFollow(mark, what, from, to) {
  if (!mark || !Number.isInteger(from) || !Number.isInteger(to) || from === to) return null;
  if (what === 'undo' && mark.parked !== true && from === mark.at) return 'park';
  if (what === 'redo' && mark.parked === true && from === mark.from && to === mark.at) return 'restore';
  return null;
}
// ... and, at each reading: the mark is forgotten when another preset is loaded (key), its parked draft dropped then
// ('drop'), and also when HX Edit can redo nothing any more (a new edit, a save or a load ended what it could redo):
// 'forget' for a mark not parked.
// The position seen crossing the mark downwards (prev at or above mark.at, now below it) with something to redo after
// it: an Undo took the mark back however it was asked. A backstop for the polls: the hooks see HX Edit's own Undo, the
// page's Undo is followed where it runs (live 2026-12-11 00:14: the page's Undo, run by the script itself, never
// reached the hooks: Frida does not run hooks for the script's own calls). Only downwards: a move up to mark.at is a
// Redo or a new edit, which the position can't tell apart. (redo true: a new edit after the ring came round is not one)
function focusLookCrossed(mark, prev, now, redo) {
  return !!mark && mark.parked !== true && Number.isInteger(mark.at) && Number.isInteger(prev) && Number.isInteger(now) &&
    prev >= mark.at && now < mark.at && redo === true;
}
// The page's Undo and Redo of a look mark that is HX Edit's whole history, without HX Edit's Undo or Redo (each sends
// the whole preset to the Floor, 1.3 to 4 s: live 2026-12-11 12:56). Undo at the mark (alone, nothing to redo):
// 'clear', the mark taken back by the undo clear (sends nothing) and the draft parked (mark.cleared, mark.clearedAt: the
// position the clear left). Redo of such a parked draft, the position still there and nothing to redo in HX Edit:
// 'remark', a new mark and the draft back. Anything else (a mark with other steps, unread answers): null, HX Edit's own.
function focusLookSilent(mark, what, at, can) {
  if (!mark || !can || !Number.isInteger(at)) return null;
  if (what === 'undo' && mark.parked !== true && at === mark.at && mark.alone === true && can.undo === true && can.redo === false) return 'clear';
  if (what === 'redo' && mark.parked === true && mark.cleared === true && at === mark.clearedAt && can.redo === false) return 'remark';
  return null;
}
// Ctrl+Y and Ctrl+Shift+Z in HX Edit's own window while a pane is on: the page's Redo, whenever its button is lit
// (live 2026-12-13: Ctrl+Y did nothing, HX Edit's accelerator table, resource 110, has no Ctrl+Y; its Ctrl+Shift+Z,
// command 0x808a, was taken by TranslateAccelerator and never reached HX Edit's Redo, so a draft that Ctrl+Z parked
// came back only with the Redo button). seen: the key message, {event, key, lParam}; keys: {ctrl, shift, alt} held;
// can: {redo: HX Edit's canRedo, lookRedo: a draft parked by the clear}. 'redo': ours (the message is taken from HX
// Edit); 'unlit': a redo key with nothing to redo (left to HX Edit); null: another message. A held key's repeats
// (lParam bit 30) are left alone, so one press is one Redo.
function focusRedoKey(seen, keys, can) {
  if (!seen || seen.event !== 0x100 || !keys || !keys.ctrl || keys.alt) return null;
  if (!((seen.key === 0x59 && !keys.shift) || (seen.key === 0x5a && keys.shift))) return null;
  if (((seen.lParam >>> 30) & 1) === 1) return null;
  return can && (can.redo === true || can.lookRedo === true) ? 'redo' : 'unlit';
}
function focusLookForget(mark, key, redo, at) {
  if (!mark) return null;
  if (typeof key === 'string' && key !== mark.key) return mark.parked === true ? 'drop' : 'forget';
  // (parked by the clear: HX Edit has nothing to redo by then; a new edit moves the position)
  if (mark.parked === true && mark.cleared === true) return Number.isInteger(at) && at !== mark.clearedAt ? 'drop' : null;
  if (mark.parked === true && redo === false) return 'drop';
  return null;
}

// FOCUS_LOOK_LATE_MS: rows that then change from what the list showed before, and settle, turn it into ok by itself.
// look: {setlist, at, before, last, lastAt, same, state: 'reading'}; names: the list's rows now (namView.presetNames).
const FOCUS_LOOK_SETTLE_MS = 500, FOCUS_LOOK_SAME_MS = 6000, FOCUS_LOOK_GIVE_UP_MS = 8000, FOCUS_LOOK_LATE_MS = 30000;
function focusLookStep(look, names, now) {
  if (!look || !(look.state === 'reading' || (look.state === 'failed' && look.watch))) return look;
  const usable = Array.isArray(names) && names.length >= 1 && names.length <= 128 && names.every(name => typeof name === 'string');
  const word = usable ? JSON.stringify(names) : null;
  const next = usable && word !== look.last ? {...look, last: word, lastAt: now} : look;
  if (usable && word === look.last && now - look.lastAt >= FOCUS_LOOK_SETTLE_MS && (look.same || word !== look.before)) {
    return {setlist: look.setlist, at: look.at, state: 'ok', names: names.map(name => name.trim().slice(0, 32))};
  }
  if (look.state === 'failed') return now - look.at > FOCUS_LOOK_LATE_MS ? {...next, watch: false} : next;   // (still watched)
  if (!usable && now - look.at > FOCUS_LOOK_GIVE_UP_MS) return {...next, state: 'failed', watch: true};
  if (usable && now - look.at >= FOCUS_LOOK_SAME_MS) return {...next, state: 'failed', unchanged: word === look.before, watch: true};
  return next;
}
function focusPaneBounds(sf, ed, main) {
  if (![sf, ed, main].every(box => box && [box.x, box.y, box.w, box.h].every(Number.isFinite))) return null;
  const top = Math.max(0, main.y), bottom = Math.min(main.y + main.h, ed.y + ed.h);
  if (bottom - top < 300 || main.w < 600) return null;                 // a window too small for the pane
  return {x: main.x, y: top, w: main.w, h: bottom - top};
}

// Research only (options.chainProbe, a copy with res/chain-probe.flag): the edit buffer's chain entries HX Edit itself
// calls go to the trace with their arguments and outcome, so a change made on HX Edit's own screen (its menu's
// "Restore Split", say) can be done the same way here. Reads only; changes nothing; a few hundred lines at most.
function focusChainProbe(base) {
  let budget = 900;
  // A Variant as the edit buffer passes them (target_binding decode): type at +0, the value at +8; a string is a
  // String object there (its representation at +4: length at +4, characters at +16). Else a bare String object.
  const chars = object => {
    const rep = object.add(4).readPointer(); if (rep.isNull()) return null;
    const length = rep.add(4).readU32(); if (length < 1 || length > 128) return null;
    const s = rep.add(16).readPointer().readUtf8String(length); return /^[\x20-\x7e]{1,128}$/.test(s) ? s : null;
  };
  const text = p => {
    try {
      const type = p.readU32();
      if (type === 10) return chars(p.add(8).readPointer());
      if (type === 4) return p.add(8).readS32();
      if (type === 5) return p.add(8).readU32();
      if (type === 8) return Math.round(p.add(8).readFloat() * 1e4) / 1e4;
      if (type === 11) return p.add(8).readU8() !== 0;
      return chars(p);
    } catch (_) { return null; }
  };
  const cell = p => { try { return {type: p.readU32(), value: p.add(8).readU32()}; } catch (_) { return null; } };
  const entries = {
    remove: [0x514bc0, a => ({dsp: a[0].toInt32(), item: text(a[1]), flags: a[2].toUInt32()})],
    add: [0x4ff300, a => ({dsp: a[0].toInt32(), item: text(a[1]), at: cell(a[2]), flags: a[3].toUInt32()})],
    move: [0x5123c0, a => ({dsp: a[0].toInt32(), item: text(a[1]), at: cell(a[2]), flags: a[3].toUInt32()})],
    paste: [0x513620, a => ({store: a[0].toInt32(), dsp: a[1].toInt32(), at: cell(a[2]), flags: a[3].toUInt32()})],
    write: [0x5178c0, a => ({dsp: a[0].toInt32(), group: text(a[1]), key: text(a[2]), value: text(a[3]) ?? cell(a[3]), flags: a[4].toUInt32()})],
  };
  for (const [name, [rva, read]] of Object.entries(entries)) {
    Interceptor.attach(base.add(rva), {
      onEnter(args) {
        this.seen = null;
        if (budget <= 0) return;
        try {
          const seen = read(args);
          // (a value write is kept only for the routing — the path's shape, its ends, positions, the cursor — and for
          // what the Bypass and controllers / Snapshot values tabs show: the controller, footswitch and snapshot sections)
          // (any write to the preset's own tree, dsp -1, is kept too)
          if (name === 'write' && seen.dsp !== -1 && !(typeof seen.key === 'string' && /^@(topology|input|output|position|path|cursor)/.test(seen.key)) &&
              !(typeof seen.group === 'string' && /^(controller|footswitch|snapshot[0-7])$/.test(seen.group)) &&
              !(typeof seen.key === 'string' && /@(controller|min|max|cc|snapshot_disable|fs_)/.test(seen.key))) return;
          this.seen = seen;
        } catch (_) { /* unreadable: not reported */ }
      },
      onLeave(result) {
        if (!this.seen || budget-- <= 0) return;
        send({type: 'toneTrace', reason: 'chain-probe', call: name, ...this.seen, result: result.toInt32()});
      },
    });
  }
  // The edit buffer's other entries a controller assignment may go through (not readers: +0x84/+0x88 run all the
  // time): each call with its first arguments as numbers and text, 25 per entry at most.
  const table = base.add(0x963dfc), plain = [0x8c, 0x90, 0x94, 0x98, 0x9c, 0xcc, 0xd0, 0xdc, 0xe0, 0xe4, 0xe8, 0xec, 0xf0, 0xf4, 0xf8, 0xfc,
    0x100, 0x104, 0x108, 0x10c, 0x110, 0x114, 0x118, 0x11c, 0x120, 0x124, 0x128, 0x12c, 0x130, 0x134, 0x138];
  const hooked = new Set(Object.values(entries).map(([rva]) => rva));
  for (const slot of plain) {
    const target = table.add(slot).readPointer(), rva = target.sub(base).toInt32();
    if (hooked.has(rva) || rva < 0x400000 || rva > 0x600000) continue;
    hooked.add(rva);
    let left = 60;
    try { Interceptor.attach(target, {
      onEnter(args) {
        if (left <= 0 || budget <= 0) { this.skip = true; return; }
        this.skip = false;
        const seen = [];
        for (let i = 0; i < 5; i++) { try { const t = text(args[i]); seen.push(t !== null ? t : args[i].toInt32()); } catch (_) { seen.push(null); } }
        this.seen = seen;
      },
      onLeave(result) {
        if (this.skip || left-- <= 0 || budget-- <= 0) return;
        send({type: 'toneTrace', reason: 'chain-probe', call: '+0x' + slot.toString(16), rva: '0x' + rva.toString(16), args: this.seen, result: result.toInt32()});
      },
    }); } catch (error) { send({type: 'toneTrace', reason: 'chain-probe', stage: 'not-hooked', slot: '+0x' + slot.toString(16), error: String(error.message)}); }
  }
  send({type: 'toneTrace', reason: 'chain-probe', stage: 'on'});
}

function installFocusView(options, parts) {
  if (Process.arch !== 'ia32' || Process.pointerSize !== 4) throw new Error('Focus Mode requires HX Edit x86');
  const base = Process.mainModule.base;
  for (const [rva, hex] of Object.entries(focusViewGuards)) {
    const bytes = new Uint8Array(base.add(parseInt(rva, 16)).readByteArray(hex.length / 2));
    const actual = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    if (actual !== hex) throw new Error(`Focus Mode native byte guard failed at ${rva}`);
  }
  const {targetBinding, namView, toneView} = parts;
  const setlists = parts.setlists || null;      // setlists.js (the Workbench's setlists), when it installed
  if (options.chainProbe === true) {
    try { focusChainProbe(base); } catch (error) { send({type: 'toneTrace', reason: 'chain-probe', stage: 'failed', error: String(error.message)}); }
  }
  const parameters = options.focusParameters || {}, namEngines = options.focusNamEngines || ['HD2_AmpNAMLite'];
  // (a Floor whose capture store holds its NAM Lite captures, focus_view.STORE_CAPTURES: a capture's number is a store
  // number, 1 to 128; everywhere else, and for a plain IR always, 1 to 127 as before: 128 is the preview slot)
  const captureLast = options.focusLiteStore === true ? 128 : 127;
  const widgetOrigin = new NativeFunction(base.add(0x3b7e00), 'pointer', ['pointer', 'pointer'], 'thiscall');
  const point = Memory.alloc(8);
  const SFVC = 0x73667663, EDVW = 0x65647677, MAIN = 0x6d61696e;
  // Values are read four times a second; the blocks themselves when HX Edit says something other than a value
  // changed, and every two seconds in any case.
  const POLL_MS = 250, FULL_MS = 2000;
  let on = false, timer = null, queued = false, queuedAt = 0, editor = NULL, lastState = '', lastBounds = '', reports = 6, writeReports = 12;
  let refreshSkips = 12;    // trace lines for refreshes left out (finish)
  // HX Edit's status strip (focusStripDue, N1): looked at on the pane's readings while a pane is on, and, once it has
  // been darkened, by a light watch while Classic shows (stripWatch: one look a second on HX Edit's UI thread).
  let stripTrack = null, stripWatch = null;
  function keepStrip(dark, cause) {
    if (!namView.statusStrip) return;
    const due = focusStripDue(stripTrack, dark, cause, Date.now());
    stripTrack = due.track;
    if (!due.due) return;
    let result;
    try { result = namView.statusStrip(dark); } catch (error) { result = {found: false, error: String(error.message)}; }
    const said = focusStripTrace(stripTrack, dark, result);
    stripTrack = said.track;
    if (said.trace) send({type: 'toneTrace', reason: 'focus-view', stage: 'status-strip', ...said.trace});
    if (dark && result && result.found && !stripWatch) {
      stripWatch = setInterval(() => {
        if (!on) namView.queueSidebarAction(() => { if (!on) keepStrip(false, 'classic'); });
      }, FOCUS_STRIP_CHECK_MS);
    }
  }
  let selectAsked = null;   // the page's last pick, until a reading has it selected (trace "select-shown")
  // HX Edit's own panel tab while a pane covers HX Edit: traced on each change ("hx-tab"), and put back on EDIT when it is
  // on BYPASS/CONTROLLER ASSIGN ("hx-tab-edit"), at most once a second: the panes have their own Bypass and
  // controllers tab, and HX Edit's EDIT tab is what TONE3000 and the Library bind the selected block through. Classic
  // (no pane) is the player's own: not touched there.
  let hxTab = '', hxTabFixedAt = 0, hxTabTries = 0, hxTabPicked = '', lastPicked = '';
  function keepEditTab() {
    let tab = null;
    try { tab = namView.editPanelTab ? namView.editPanelTab() : null; } catch (_) { tab = null; }
    // (the parameter pane PRVW shows only on the EDIT tab with a block picked: the 2a7742b reading of the two views
    // said "none" live while the tab was on assign; their own flags do not follow the tab)
    const picked = lastPicked;
    const word = !tab ? 'unknown' : tab.prvw ? 'edit' : tab.assign ? 'assign' : /^block\d{1,2}$/.test(picked) ? 'assign?' : 'none';
    if (word !== hxTab) { hxTab = word; send({type: 'toneTrace', reason: 'focus-view', stage: 'hx-tab', tab: word, picked, found: tab}); }
    if (word === 'edit' || picked !== hxTabPicked) { hxTabTries = 0; hxTabPicked = picked; }
    if ((word === 'assign' || word === 'assign?') && hxTabTries < 3 && Date.now() - hxTabFixedAt > 1000) {
      hxTabTries++;
      hxTabFixedAt = Date.now();
      let clicked = false;
      try { clicked = namView.showEditTab ? namView.showEditTab() : false; } catch (_) { clicked = false; }
      send({type: 'toneTrace', reason: 'focus-view', stage: 'hx-tab-edit', clicked});
    }
  }
  let engineMemory = null;   // focusEngineStep's memory (the Full's engine HX Edit kept)
  let known = null, knownAt = 0, changed = true, wanted = null, onFloor = [], assign = null, assignTraced = '';
  let presetFresh = false;   // the header's preset read now, not the last good one standing in
  let header = {preset: null, snapshots: [], snapshotColors: [], presets: null, tempo: null, topology: [null, null], setlists: null};   // the top bar's preset, snapshot names and preset list (full readings)
  // The Workbench's look at another setlist (focusLookStep), and a preset of another setlist asked of HX Edit's list.
  let looking = null, loadingIn = null;
  const LOAD_IN_MS = 5000;
  // The Workbench's Floor slots (Batch 3): what User IR 128 holds (its name, each full reading), and a Clear asked of
  // HX Edit until the slots read empty (CLEAR_MS at most).
  let slot128 = '', clearing = null, clearNote = null;   // (clearNote: the last Clear that did not happen, for the page to keep on screen)
  // A preset's stored copy renamed right after HX Edit's Save (setlists.js renamePreset), followed until HX Edit shows
  // the name (the loaded preset's header, or its row in HX Edit's list) or RENAME_PRESET_MS has passed: the outcome stays
  // in the state ("presetRename") for the page until the next one.
  let renaming = null;
  let lookMark = null;        // the look draft's mark (focusLookUnmark): {key, at, from, alone, parked}
  let lookFollowHooked = false;
  // (the Workbench's unsaved dot, workbench_layout workbenchLookMarks / workbenchLookOnly: state.lookMarks, null until
  // the first look mark of the session, so with "lookMarksPreset" off it stays null. lookSaved: HX Edit's last save of
  // the loaded preset since then, {key, at: its undo position, n}; lookUnmarked: the mark's last un-mark by the clear,
  // {key, from, to, n}; savedSeen: tone_view's savedAt as last read)
  let lookSeenAt = null;      // the undo position at the last reading while a look mark stood (focusLookCrossed)
  let lookMarksUsed = false, lookSaved = null, lookUnmarked = null, lookCount = 0, savedSeen = null;
  let loads = 0;              // HX Edit's own load events seen (state.loads)
  let presetSaved = null;     // HX Edit's last save of the loaded preset, any save: {key, at: its undo position, n} (state.saved)
  function lookFollow(event, seen) {
    // (to the launcher, follow_look: the draft parked, back, or dropped; seen: what followMove saw, for the trace)
    send({type: 'lookFollow', event, key: lookMark.key});
    send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow', event, key: lookMark.key, at: lookMark.at, ...(seen || {})});
  }
  // An Undo or Redo seen (what), from one undo position to another, against the look mark (focusLookFollow). Every
  // decision is traced, "none" too, with how it was seen (via: hook, page, position) and the mark as it stood.
  function followMove(what, from, to, via) {
    if (!lookMark) return;
    const mark = {at: lookMark.at, from: lookMark.from, parked: lookMark.parked === true};
    const event = focusLookFollow(lookMark, what, from, to);
    if (!event) {
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow', event: 'none', key: lookMark.key, what, via, from, to, mark});
      return;
    }
    lookMark.parked = event === 'park';
    lookFollow(event, {what, via, from, to, mark});
  }
  let metronomeMark = null;   // the loaded preset's unsaved metronome values (focusMetronomeMark): {key, at, saves}
  const undoPosition = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
  const lastSaved = () => { try { return toneView.savedAt ? toneView.savedAt() : null; } catch (_) { return null; } };
  const metronomeSaid = (event, key, more) => send({type: 'toneTrace', reason: 'focus-view', stage: 'metronome-mark', event, key, ...more});
  function metronomeMarkCommand(command) {
    // The preset's own metronome values changed on the Floor (floor_metronome.py, after the Floor said so): HX Edit does
    // not know them, so it would not save them. Its own changed state is set (target_binding setChanged): no undo step,
    // nothing written, nothing sent.
    const preset = header.preset;
    if (editor.isNull() || !preset || preset.setlist + ':' + preset.number !== command.key) { metronomeSaid('skipped', command.key); return; }
    metronomeMark = {key: command.key, at: undoPosition(), saves: lastSaved()};      // (the page's dot, also should the next line fail)
    changed = true;
    metronomeSaid('marked', command.key, {at: metronomeMark.at, changed: targetBinding.setChanged(editor)});
  }
  function metronomeMarkFollow(state) {
    // (each reading: focusMetronomeMark; state.metronomeUnsaved is the page's dot)
    const key = state.preset ? state.preset.setlist + ':' + state.preset.number : null;
    const event = focusMetronomeMark(metronomeMark, {key, at: state.undoAt, saves: lastSaved(), changed: state.changed});
    if (event === 'again') {
      try { state.changed = targetBinding.setChanged(editor); } catch (error) { metronomeSaid('failed', key, {error: String(error.message)}); }
    }
    if (event) metronomeSaid(event, metronomeMark.key, {at: state.undoAt});
    if (event === 'other' || event === 'saved') metronomeMark = null;
    else if (metronomeMark && key && Number.isInteger(state.undoAt)) metronomeMark.at = state.undoAt;
    state.metronomeUnsaved = !!metronomeMark;
  }
  // The page's Undo / Redo of an alone mark, done without HX Edit's (focusLookSilent). true: done here (or tried).
  function lookSilent(what, at) {
    const can = {undo: null, redo: null};
    try { can.undo = targetBinding.canUndo(editor); can.redo = targetBinding.canRedo(editor); } catch (_) { /* unread: HX Edit's own */ }
    const way = focusLookSilent(lookMark, what, at, can);
    if (!way) return false;
    const position = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
    const mark = {at: lookMark.at, from: lookMark.from, parked: lookMark.parked === true};
    if (way === 'clear') {
      try { targetBinding.clearUndo(editor); } catch (error) {
        send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow', event: 'none', key: lookMark.key, what, via: 'page-clear', error: String(error.message)});
        return false;                                       // (nothing done: HX Edit's own Undo, as before)
      }
      const to = position();
      // (the Workbench's mark follows the clear, as after an un-mark: workbenchLookMarks)
      lookUnmarked = {key: lookMark.key, from: lookMark.from, to, n: ++lookCount};
      lookMark.parked = true; lookMark.cleared = true; lookMark.clearedAt = to;
      lookFollow('park', {what, via: 'page-clear', from: at, to, mark});
      return true;
    }
    let undo = [null, null];
    try { undo = targetBinding.markChanged(editor); } catch (error) {
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow', event: 'none', key: lookMark.key, what, via: 'page-remark', error: String(error.message)});
      return true;                                          // (HX Edit has nothing to redo either: the draft stays parked)
    }
    if (!Number.isInteger(undo[0]) || !Number.isInteger(undo[1]) || undo[1] === undo[0]) {
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow', event: 'none', key: lookMark.key, what, via: 'page-remark', undo, mark});
      return true;
    }
    lookMark = {key: lookMark.key, at: undo[1], from: undo[0], alone: can.undo === false, parked: false};
    lookSeenAt = lookMark.at;
    lookFollow('restore', {what, via: 'page-remark', from: undo[0], to: undo[1], mark});
    return true;
  }
  function followUndo() {
    // HX Edit's own Undo (vtbl+0xdc = 0x51aaf0) and Redo (+0xe0 = 0x514bb0), however asked (its menu, keys, toolbar,
    // the Workbench): the undo position before and after each, against the look mark (focusLookFollow). Hooked at the
    // first mark only, so with "lookMarksPreset" off nothing is.
    if (lookFollowHooked) return;
    lookFollowHooked = true;
    for (const [what, rva] of [['undo', 0x51aaf0], ['redo', 0x514bb0]]) {
      Interceptor.attach(base.add(rva), {
        onEnter() {
          this.from = null;
          if (!lookMark || editor.isNull()) return;
          if (!this.context.ecx.equals(editor)) {
            send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow', event: 'none', what, via: 'hook-other-editor', key: lookMark.key});
            return;
          }
          try { this.from = editor.add(0x294).readS32(); } catch (_) { this.from = null; }
        },
        onLeave() {
          if (this.from === null || !lookMark) return;
          let to = null;
          try { to = editor.add(0x294).readS32(); } catch (_) { to = null; }
          followMove(what, this.from, to, 'hook');
        },
      });
    }
  }
  function lookMarkCommand(command) {
    // Look sync, "lookMarksPreset" (target_binding markChanged): a look draft marks the preset changed in HX Edit with
    // one empty undo step (nothing written); the draft gone on the same preset takes it back by HX Edit's undo clear
    // when the mark is its whole history (focusLookClear), else leaves it.
    const undoIndex = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
    if (editor.isNull()) { send({type: 'toneTrace', reason: 'focus-view', stage: 'look-mark-skipped', action: command.action}); return; }
    if (command.action === 'markLook') {
      endDrag('a look mark');
      let alone = null;
      try { alone = targetBinding.canUndo(editor) === false; } catch (_) { alone = null; }
      const undo = targetBinding.markChanged(editor);
      // (kept only when the position moved: else there is no step of ours to take back. alone: nothing to undo before
      // it, so the mark is HX Edit's whole history)
      lookMark = Number.isInteger(undo[0]) && Number.isInteger(undo[1]) && undo[1] !== undo[0] ?
        {key: command.key, at: undo[1], from: undo[0], alone, parked: false} : null;
      lookSeenAt = lookMark ? lookMark.at : null;
      if (lookMark) {
        lookMarksUsed = true;
        try { followUndo(); } catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'look-follow-unavailable', error: String(error.message)}); }
      }
      let can = null;
      try { can = targetBinding.canUndo(editor); } catch (_) { can = null; }
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-mark', key: command.key, undo, canUndo: can, alone});
      return;
    }
    const mark = lookMark, at = undoIndex();
    lookMark = null;
    const can = {undo: null, redo: null};
    try { can.undo = targetBinding.canUndo(editor); can.redo = targetBinding.canRedo(editor); } catch (_) { /* unread: kept */ }
    if (!focusLookClear(mark, command.key, at, can)) {
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-unmark-skipped', key: command.key, at, mark, can});
      return;
    }
    try {
      targetBinding.clearUndo(editor);
      // (the clear keeps HX Edit's position: the Workbench's mark follows it, workbenchLookMarks)
      lookUnmarked = {key: command.key, from: mark.from, to: undoIndex(), n: ++lookCount};
      let after = null;
      try { after = targetBinding.canUndo(editor); } catch (_) { after = null; }
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-unmark', key: command.key, undo: [at, undoIndex()], canUndo: after});
    } catch (error) {
      send({type: 'toneTrace', reason: 'focus-view', stage: 'look-unmark-failed', error: String(error.message)});
    }
  }
  const RENAME_PRESET_MS = 8000;
  const CLEAR_MS = 8000;
  const CLEAR_REFUSED = {
    used: slots => `Slot ${slots.join(', ')} ${slots.length === 1 ? 'is' : 'are'} used by the loaded preset, so nothing was cleared. Load a preset that does not use ${slots.length === 1 ? 'it' : 'them'}, then clear again.`,
    unknown: () => 'The loaded preset could not be read just now, so nothing was cleared. Try again in a moment.',
    'not-ready': () => 'HX Edit\'s IR list is not ready, so nothing was cleared.',
    bad: () => 'Nothing was cleared.'};
  let namesWord = '';                                        // the last outcome of reading the preset list, for the trace
  let setlistsWord = '';                                     // the same for the setlists (setlists.js explain)
  // A preset that comes up with nothing selected gets its first block selected, a few tries per preset load and
  // never again once something has been selected in it (a cursor moved to an empty cell on purpose stays there).
  let pickKey = null, pickTries = 0;
  const PICK_TRIES = 3;
  function presetHeader() {
    // The loaded preset's number and name (nam_view reads HX Edit's own header) and its snapshots' names.
    let preset = null;
    presetFresh = false;
    try { const read = namView.presetHeader?.(); if (read) { preset = {setlist: read.setlist, number: read.preset, name: read.name}; presetFresh = read.standIn !== true; } } catch (_) { preset = null; }
    const snapshots = [], snapshotColors = [];
    const tempo = targetBinding.peekGlobal(editor, 'global', '@tempo');
    // Each path's routing as HX Edit keeps it: "A" one lane, "SABJ" split and mixer, "SAB" two outputs, "ABJ" two
    // inputs, "AB" two separate lanes (the Workbench draws the chain from it).
    const topology = [0, 1].map(dsp => { const word = targetBinding.peekGlobal(editor, 'global', '@topology' + dsp); return typeof word === 'string' ? word : null; });
    for (let index = 0; index < 8; index++) {
      const name = targetBinding.peekGlobal(editor, 'snapshot' + index, '@name');
      if (typeof name !== 'string') break;
      snapshots.push(name);
      // (its LED colour: the place in HX Edit's colour list, 0 Auto ... 11 Off; null when it is not a whole number there)
      const color = targetBinding.peekGlobal(editor, 'snapshot' + index, '@ledcolor');
      snapshotColors.push(Number.isInteger(color) && color >= 0 && color <= 11 ? color : null);
    }
    // The setlist's names, from HX Edit's own preset list (nam_view), when that list is this preset's setlist.
    let names = null;
    try { names = namView.presetNames?.() ?? 'no-reader'; } catch (error) { names = 'failed: ' + String(error.message).slice(0, 80); }
    const presets = focusPresetNames(names, preset);
    const word = presets ? 'ok' : Array.isArray(names) ? 'differs-' + names.length : String(names);
    if (word !== namesWord) {
      namesWord = word;
      send({type: 'toneTrace', reason: 'focus-view', stage: 'preset-names', result: word,
            ...(Array.isArray(names) && !presets && preset ? {row: String(names[preset.number]).slice(0, 40), name: preset.name} : {})});
    }
    // The Floor's setlists (setlists.js: the names HX Edit's own chooser holds) and the one its list shows.
    // A chooser still empty while HX Edit's Presets list has its rows (the Floor connected after HX Edit started, say)
    // is filled as HX Edit fills it (setlists.js askNames). How far the reading gets goes to the trace when it changes.
    let lists = null;
    try {
      const found = setlists && setlists.names();
      if (found) lists = {names: found, shown: setlists.shown()};
      else if (setlists && Array.isArray(names)) setlists.askNames();
    } catch (_) { lists = null; }
    if (setlists) {
      let word;
      try { word = setlists.explain(); } catch (error) { word = 'explain-failed: ' + String(error.message).slice(0, 60); }
      if (word !== setlistsWord) { setlistsWord = word; send({type: 'toneTrace', reason: 'focus-view', stage: 'setlists', result: word}); }
    }
    // (a preset's name can be renamed only when HX Edit's Librarian model is there and its guards held: setlists.js)
    let renameReady = false;
    try { renameReady = !!(setlists && setlists.canRename()); } catch (_) { renameReady = false; }
    return {preset, snapshots, snapshotColors, presets, tempo: typeof tempo === 'number' && Number.isFinite(tempo) ? tempo : null, topology, setlists: lists, renameReady};
  }
  // Value writes from the pane, and the drag HX Edit has been told has begun (ended by us if the pane never does).
  const writes = [];
  let drag = null;
  const DRAG_IDLE_MS = 4000;
  // HX Edit's own sliders are shown what the pane has set (target_binding "refresh"), unless turned off.
  const notify = options.focusWriteNotify !== false;
  const estimates = options.focusLoads || {};
  let measured = {};          // {type: 'focusCommand', action: 'costs'}: what the Workbench has measured so far
  // (HX Edit's own figures for what a new block needs, and what the meter measured for what a block uses: focusRoom)
  const costsNow = () => ({admit: estimates, real: measured});
  const chainBlock = /^block\d{1,2}$/, modelSymbol = /^[A-Za-z0-9_]{3,64}$/;
  // A NAM block's own values a Version switch keeps (as tone_view.js VERSION_KNOBS: every NAM block has these), read
  // before the type changes; one that cannot be read is left out (the new model's default stays)
  const FOCUS_VERSION_KNOBS = ['Drive', 'Bass', 'Mid', 'Treble', 'Presence', 'ChVol', 'Polarity', '@enabled', '@bypassvolume'];
  function focusVersionKnobs(target, block) {
    const values = {};
    for (const key of FOCUS_VERSION_KNOBS) {
      let value;
      try { value = targetBinding.peekValue(target, block.dsp, block.id, key); } catch (_) { value = undefined; }
      if (typeof value === 'boolean' || (typeof value === 'number' && Number.isFinite(value))) values[key] = value;
    }
    return values;
  }
  // The links of a block for a Version switch: read before the type changes, what HX Edit took off written back after it
  // (focusLinksBack). Not in the switch's undo step: HX Edit keeps no undo of a controller. Never stops the switch; what
  // is still missing the page reads itself and says (amp_send.js ampSwitchLost).
  function versionLinks(target, block, model) {
    try { return focusLinks((group, key) => targetBinding.peekTree(target, group, key), block, parameters[model] || []); } catch (_) { return null; }
  }
  function versionLinksBack(target, block, model, links) {
    const back = focusLinksBack(links, versionLinks(target, block, model), block, parameters[model] || []), failed = [];
    for (const w of back) {
      try { targetBinding.writeTree(target, w.group, w.key, w.value, w.kind); }
      catch (error) { failed.push(w.key + ': ' + String(error && error.message).slice(0, 80)); }
    }
    if (back.length) send({type: 'toneTrace', reason: 'focus-view', stage: 'version-links', back: back.map(w => ({key: w.key, value: w.value})), failed});
  }
  // Undo and Redo of a group put the whole preset back, and HX Edit writes that preset without the controllers of its NAM
  // blocks (a stock amp's are in it: read off the wire, a Floor, 2026-12-24). So the page's Undo and Redo, and HX Edit's
  // own (keepUndoLinks), note the links of every NAM block before the step and write back, as a Version switch does, what
  // is missing after it on the blocks that are still NAM blocks. A controller is never part of an undo step of HX Edit
  // (its "Clear All Assignments" says so itself), so none is brought back that the step meant to take. Not Snapshots (19).
  function undoLinks(target, blocks = known || []) {
    const found = [];
    for (const block of blocks) {
      if (!chainBlock.test(block.id)) continue;
      const model = namModelNow(target, block), links = model && versionLinks(target, block, model);
      if (links && (Object.keys(links.controls).length || Object.keys(links.footswitch).length)) found.push({block, links});
    }
    return found;
  }
  function undoLinksBack(target, found) {
    for (const {block, links} of found) {
      const model = namModelNow(target, block);
      if (model) versionLinksBack(target, block, model, links);
    }
  }
  // HX Edit's own Undo (0x51aaf0) and Redo (0x514bb0): its Edit menu, Ctrl+Z and Ctrl+Shift+Z, with a pane on or not. The
  // page's own Undo never comes through here (the script's own calls are not hooked: followUndo). The blocks are read from
  // the editor the step runs on: with no pane on, nothing else is known of the chain.
  const undoHooks = [];
  function keepUndoLinks() {
    const places = [0, 1].flatMap(dsp => Array.from({length: FOCUS_BLOCKS}, (_, index) => ({dsp, id: 'block' + index})));
    const entries = [0x51aaf0, 0x514bb0].map(rva => base.add(rva));
    for (const entry of entries) {
      const bytes = Array.from(new Uint8Array(entry.readByteArray(8)), b => b.toString(16).padStart(2, '0')).join('');
      if (bytes !== '5181c170020000e8') throw new Error('unexpected undo entry');
    }
    for (const entry of entries) {
      undoHooks.push(Interceptor.attach(entry, {
        onEnter() {
          this.links = [];
          try { this.target = this.context.ecx; this.links = undoLinks(this.target, places); } catch (_) { this.links = []; }
        },
        onLeave() {
          if (!this.links.length) return;
          try { undoLinksBack(this.target, this.links); }
          catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'undo-links-failed', error: String(error && error.message)}); }
        },
      }));
    }
  }
  try { keepUndoLinks(); } catch (error) {
    send({type: 'toneTrace', reason: 'focus-view', stage: 'undo-links-unavailable', error: String(error && error.message)});
  }
  function namModelNow(target, block) {
    let model = null;
    try { model = (targetBinding.peekModel(target, block.dsp, block.id) || {}).model; } catch (_) { model = null; }
    return namEngines.includes(model) || model === FOCUS_FULL_MODEL ? model : null;
  }
  function swap(command) {
    // Another model, or a capture, for a block of the chain: refused with a word by the DSP meter when the DSP
    // has no room (HX Edit itself would answer with an error box).
    const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
    if (!block || !chainBlock.test(block.id) || editor.isNull()) { send({type: 'toneTrace', reason: 'focus-view', stage: 'swap-skipped'}); return; }
    endDrag('a model change');
    // (the block as HX Edit has it now, not as the last reading saw it: a second ask before a reading showed the first,
    // a double-click in the page's lists, would make the same change again, a second undo step)
    let fresh = null;
    try { fresh = targetBinding.peekModel(editor, block.dsp, block.id); } catch (_) { fresh = null; }
    const model = fresh && typeof fresh.model === 'string' ? fresh.model : block.model;
    const isNam = namEngines.includes(model);
    // (an Amp+Cab row: the amp with its cab, command.cab; the same amp alone or with its cab is still a change)
    let hasCab = !!block.cab;
    try { hasCab = targetBinding.peekValue(editor, block.dsp, block.id, '@type') === FOCUS_AMP_CAB_TYPE; } catch (_) { /* as read */ }
    const sameKind = command.action === 'capture' || !!command.cab === hasCab;
    // (a capture: the NAM block its version plays in when the page names one, command.engine, focus_view.checked_capture;
    // else the block's own NAM engine, or NAM A2 Lite for another block)
    const engine = command.action === 'capture' && namEngines.includes(command.engine) ? command.engine : null;
    // (keep: the Workbench's Version row, focus_view.checked_version: the NAM A2 Full is one of its versions too)
    const fullVersion = command.action === 'capture' && command.keep === true && command.engine === FOCUS_FULL_MODEL;
    const next = command.action === 'capture' ? (engine || (fullVersion ? FOCUS_FULL_MODEL : isNam ? model : namEngines[0])) : command.symbol;
    if (next === model && sameKind && (command.action !== 'capture' || (fresh && fresh.index === command.slot))) {
      send({type: 'toneTrace', reason: 'focus-view', stage: 'swap-same', action: command.action, to: next});
      return;
    }
    // (HX Edit's undo position before and after: one step for each swap)
    const undoIndex = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
    const before = undoIndex();
    if (next !== model || !sameKind) {
      const full = focusRoom(typeof dspLoadsNow === 'undefined' ? null : dspLoadsNow[block.dsp], costsNow(), focusCostKey(block.model, block.slot, onFloor),
                             command.action === 'capture' ? focusCostKey(next, command.slot, onFloor) : next, block.dsp);
      if (full) { send({type: 'dspNotice', text: full}); send({type: 'toneTrace', reason: 'focus-view', stage: 'swap-no-room'}); return; }
    }
    let links = null;
    try {
      if (next !== model || !sameKind) {
        // A capture on a block of another engine: the engine and its slot as ONE undo step (target_binding
        // setModelCapture), as a capture added is. Two steps apart, one Undo left the block on IR slot 1.
        // A Version switch (command.keep) keeps the block's knobs, bypass and Polarity in that same step: HX Edit gives a
        // new model its defaults (target_binding setModelCapture's keep).
        if (command.action === 'capture' && command.keep === true) {
          links = versionLinks(editor, block, model);
          const kept = targetBinding.setModelCapture(editor, block.dsp, block.id, next, command.slot, focusVersionKnobs(editor, block));
          send({type: 'toneTrace', reason: 'focus-view', stage: 'version-knobs', kept: Array.isArray(kept) ? kept : []});
        } else if (command.action === 'capture') targetBinding.setModelCapture(editor, block.dsp, block.id, next, command.slot);
        else targetBinding.setModel(editor, block.dsp, block.id, next, !!command.cab);
      } else if (command.action === 'capture') {
        // the same engine: the slot alone (one undo step)
        targetBinding.setIndex(editor, block.dsp, block.id, command.slot);
      }
      // A NAM block's capture at once: left on slot 1 (a plain IR) it would silence the Floor (tone_view drop-replace).
      if (command.action === 'capture') finish(editor, block.dsp, block.id, 'Index', command.slot);
      // (last: a value written to a control a pedal or a switch moves could change that control's range)
      if (links) versionLinksBack(editor, block, next, links);
    } catch (error) {
      // (what was asked, for the trace of the failure: refresh's catch)
      if (error && typeof error === 'object') {
        error.swap = {from: model, to: next, slot: Number.isInteger(command.slot) ? command.slot : null,
                      engine: typeof command.engine === 'string' ? command.engine.slice(0, 32) : null};
      }
      throw error;
    }
    changed = true;
    send({type: 'toneTrace', reason: 'focus-view', stage: 'swap', action: command.action, to: next, undo: [before, undoIndex()], held: targetBinding.floorRecordsHeld ? targetBinding.floorRecordsHeld() : 0});
  }
  // The Workbench changes the chain itself: a block added on an empty place, removed, or moved to an empty place of
  // its own path (HX Edit's own entries: target_binding addModel, removeBlock, moveBlock; one undo step each). A capture
  // added is a NAM block whose slot is set as soon as HX Edit has put the block in the chain (until then the place
  // reads empty): left on slot 1, a plain IR, it would silence the Floor.
  let addFollow = null;
  let plainIrs = [];          // the Floor's plain IRs, read with each full reading (readIrs)
  let otherCaptures = [];     // the slots holding a capture the library does not list (readOthers)
  let versionCaptures = [];   // the slots holding a version of a library capture (readVersions)
  let lastUndoWord = '';      // HX Edit's undo position and the preset, as last traced (the Workbench's redo button)
  // An Undo or Redo the page asked, until a reading shows HX Edit's undo position moved: {action, at, from, call}; trace
  // "undo-shown" {action, ms from the ask, call: HX Edit's own undo, read, full} (S5)
  let undoAsked = null, lastUndoAt = null;
  let lastCanWord = '';       // HX Edit's own can-undo / can-redo, as last traced
  const ADD_FOLLOW_MS = 3000;
  const occupied = (dsp, lane, place) => (known || []).some(block => block.dsp === dsp && chainBlock.test(block.id) && block.position === place && block.path === lane);
  // A Snapshot values grid change to a snapshot that is not on, under way (focusGridStep): while it is, refresh takes
  // nothing else from the pane, so no other write lands in the snapshot recalled for it. Given up when HX Edit loads a
  // preset or changes device (the event hook marks it), when the loaded preset or the editor is another, or when the
  // panes are turned off (set).
  let gridJob = null;
  const GRID_LANDED_MS = 1000, GRID_LATEST_MS = 5000;     // as Levels: nam_level_flow LANDED, and its 5 s for a recall
  function gridPreset() {
    try { const read = namView.presetHeader?.(); return read && Number.isInteger(read.setlist) && Number.isInteger(read.preset) ? read.setlist + ':' + read.preset : null; }
    catch (_) { return null; }
  }
  function gridStep() {
    const job = gridJob;
    let snapshot, value;
    try { snapshot = targetBinding.peekGlobal(editor, 'global', '@current_snapshot'); } catch (_) { snapshot = undefined; }
    if (job.stage === 'written') { try { value = targetBinding.peekValue(editor, job.dsp, job.id, job.key); } catch (_) { value = undefined; } }
    const same = !editor.isNull() && (editor === job.editor || (typeof editor.equals === 'function' && editor.equals(job.editor)));
    const step = focusGridStep(job, {snapshot, preset: job.moved ? null : gridPreset(), editor: same, value}, Date.now(), GRID_LANDED_MS, GRID_LATEST_MS);
    gridJob = step.job;
    if (step.do === 'wait') return;
    changed = true;
    const where = 'snapshot ' + (job.to + 1);
    send({type: 'toneTrace', reason: 'focus-view', stage: 'grid-' + step.do, why: step.why || null, from: job.from, to: job.to, key: job.key, ms: Date.now() - job.at});
    if (step.do === 'write') {
      try {
        targetBinding.setValue(editor, job.dsp, job.id, job.key, job.value, 'single');
        finish(editor, job.dsp, job.id, job.key, job.value);
      } catch (error) {
        send({type: 'toneTrace', reason: 'focus-view', stage: 'grid-write-failed', error: String(error.message)});
        send({type: 'dspNotice', text: `HX Edit did not set that value in ${where}.`});
        gridJob = {...step.job, stage: 'returning', at: Date.now()};
        try { targetBinding.recallSnapshot(editor, job.from); } catch (_) { gridJob = null; }
      }
    } else if (step.do === 'restore') {
      if (step.why === 'not-landed') send({type: 'dspNotice', text: `HX Edit did not reach ${where}; nothing was changed there.`});
      if (step.why === 'not-confirmed') send({type: 'dspNotice', text: `HX Edit did not show that value in ${where}.`});
      try { targetBinding.recallSnapshot(editor, job.from); }
      catch (error) { gridJob = null; send({type: 'dspNotice', text: `HX Edit did not go back to snapshot ${job.from + 1}.`}); }
    } else if (step.do === 'abort') {
      send({type: 'dspNotice', text: step.written ? `Another preset or device came up while that value was set in ${where}.` :
                                                    `Another preset or device came up; nothing was changed in ${where}.`});
    } else if (step.why === 'not-returned') send({type: 'dspNotice', text: `HX Edit did not go back to snapshot ${job.from + 1}.`});
  }
  // A snapshot job under way (Amp per snapshot: focusSnapJobStep), and the last one that ended, for the page (state
  // snapJob {token, done, failed, written, why}): the page reads the block back itself after it and says what it found.
  let snapJob = null, snapJobLast = null;
  function snapJobOver(job, step) {
    snapJob = null;
    snapJobLast = {token: job.token, done: true, failed: step.failed || job.failed, written: step.written || job.written, why: step.why || null, at: Date.now()};
    send({type: 'toneTrace', reason: 'focus-view', stage: 'snapjob-' + step.do, token: job.token, why: step.why || null, failed: snapJobLast.failed, written: snapJobLast.written});
  }
  function snapJobWrite(job) {
    // One snapshot's values: the Model (Index) as the amp picker writes it (setIndex, one undo step), any other knob as
    // a knob writes it ('single', one undo step). Nothing else.
    const step = job.steps[job.i];
    for (const [key, value] of Object.entries(step.values)) {
      if (key === 'Index') targetBinding.setIndex(editor, job.dsp, job.id, value);
      else targetBinding.setValue(editor, job.dsp, job.id, key, value, 'single');
      finish(editor, job.dsp, job.id, key, value);
    }
  }
  function snapJobStep() {
    const job = snapJob;
    let snapshot, values;
    try { snapshot = targetBinding.peekGlobal(editor, 'global', '@current_snapshot'); } catch (_) { snapshot = undefined; }
    if (job.stage === 'written') {
      values = {};
      for (const key of Object.keys(job.steps[job.i].values)) { try { values[key] = targetBinding.peekValue(editor, job.dsp, job.id, key); } catch (_) { values[key] = undefined; } }
    }
    const same = !editor.isNull() && (editor === job.editor || (typeof editor.equals === 'function' && editor.equals(job.editor)));
    const step = focusSnapJobStep(job, {snapshot, preset: job.moved ? null : gridPreset(), editor: same, values}, Date.now(), GRID_LANDED_MS, GRID_LATEST_MS);
    snapJob = step.job;
    if (step.do === 'wait') return;
    changed = true;
    send({type: 'toneTrace', reason: 'focus-view', stage: 'snapjob-' + step.do, token: job.token, at: job.i, snapshot: step.snapshot ?? null, why: step.why || null});
    if (step.do === 'write') {
      try { snapJobWrite(job); }
      catch (error) {
        send({type: 'toneTrace', reason: 'focus-view', stage: 'snapjob-write-failed', error: String(error.message)});
        const next = focusSnapJobNext({...job, stage: 'written'}, 'not-written', Date.now(), snapshot);
        snapJob = next.job;
        if (next.do === 'recall' || next.do === 'restore') { try { targetBinding.recallSnapshot(editor, next.snapshot); } catch (_) { snapJobOver(job, {...next, do: 'abort', why: 'recall'}); } }
        else snapJobOver(job, next);
      }
    } else if (step.do === 'recall' || step.do === 'restore') {
      try { targetBinding.recallSnapshot(editor, step.snapshot); }
      catch (_) { snapJobOver(job, {...step, do: 'abort', why: 'recall'}); }
    } else snapJobOver(job, step);
  }
  function change(command) {
    if (editor.isNull()) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
    endDrag('a chain change');
    if (command.action === 'add') {
      if (occupied(command.dsp, command.lane, command.place)) { send({type: 'dspNotice', text: 'That place is no longer empty.'}); return; }
      // (a slot alone: a capture, on NAM's engine; a slot with an IR model: an IR block with that IR)
      const next = command.slot && !command.symbol ? (namEngines.includes(command.engine) ? command.engine : namEngines[0]) : command.symbol;
      const full = focusRoom(typeof dspLoadsNow === 'undefined' ? null : dspLoadsNow[command.dsp], costsNow(), null,
                             command.slot && !command.symbol ? focusCostKey(next, command.slot, onFloor) : next, command.dsp);
      if (full) { send({type: 'dspNotice', text: full}); send({type: 'toneTrace', reason: 'focus-view', stage: 'add-no-room'}); return; }
      if (command.slot) {
        // a capture: the block and its slot as one undo step (target_binding addCapture); its slot set later, as a
        // step of its own, only when the new block could not be found at once
        // (HX Edit's undo index before the add, after it and after finish: one live add once made two records, sweep
        // fixes check 2026-11-25 00:47:20, 0 -> 2; these say whether the second is ours or HX Edit's afterwards)
        const undoIndex = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
        const before = undoIndex();
        const made = targetBinding.addCapture(editor, command.dsp, command.lane, command.place, next, command.slot);   // (or an IR)
        if (made) {
          const added = undoIndex();
          finish(editor, command.dsp, made, 'Index', command.slot);
          // (reread: the new block's Index read right only after a short pause, target_binding setIndex)
          const reread = targetBinding.lastReread ? targetBinding.lastReread() : null;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'add-capture-one-step', slot: command.slot, undo: [before, added, undoIndex()], ...(reread ? {reread} : {})});
        } else addFollow = {dsp: command.dsp, lane: command.lane, place: command.place, slot: command.slot, model: next, until: Date.now() + ADD_FOLLOW_MS};
      } else targetBinding.addModel(editor, command.dsp, command.lane, command.place, next, !!command.cab);
    } else if (command.action === 'moveSplit') {
      // The split or the mixer to another gap of lane A (target_binding moveSplit: HX Edit's own move, one undo step).
      const node = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
      if (!node || node.position === command.place) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      targetBinding.moveSplit(editor, command.dsp, command.id, command.place);
    } else if (command.action === 'assign') {
      // The Bypass and controllers tab: a block's footswitch or a control's controller, as HX Edit's own tab writes
      // them (target_binding writeTree; focus_view.checked_assign has checked the field and the value).
      const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
      if (!block) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      const at = `dsp${block.dsp}.${block.id}`, fields = {
        fsIndex: ['footswitch', `${at}.@fs_index`, 'enum'], fsColor: ['footswitch', `${at}.@fs_customcolor`, 'enum'],
        fsLabel: ['footswitch', `${at}.@fs_customlabel`, 'text'], fsMomentary: ['footswitch', `${at}.@fs_momentary`, 'bool'],
        fsCc: ['footswitch', `${at}.@cc`, 'enum'], cc: ['controller', `${at}.${command.key}.@cc`, 'enum'],
        controller: ['controller', `${at}.${command.key}.@controller`, 'enum'], min: ['controller', `${at}.${command.key}.@min`, 'float'],
        max: ['controller', `${at}.${command.key}.@max`, 'float']};
      const [group, key, kind] = fields[command.field];
      targetBinding.writeTree(editor, group, key, command.value, kind);
    } else if (command.action === 'ir') {
      // The IRs drawer: another IR on an IR block (its Index, as HX Edit's IR picker writes it: one undo step)
      const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
      if (!block || !FOCUS_IR_MODEL.test(block.model) || block.slot === command.slot) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      targetBinding.setIndex(editor, block.dsp, block.id, command.slot);
      finish(editor, block.dsp, block.id, 'Index', command.slot);
    } else if (command.action === 'rename') {
      // The Workbench's name box in a snapshot's button: the snapshot's name in the edit buffer (target_binding
      // renameSnapshot: one undo step; Save keeps it, as any other change). A preset's name is not renamed here.
      targetBinding.renameSnapshot(editor, command.index, command.name);
    } else if (command.action === 'snapColor') {
      // The Workbench's colour list on a snapshot's button: the snapshot's LED colour in the edit buffer, as HX Edit's
      // own Set Snapshot Color writes it (target_binding setSnapshotColor: one undo step; Save keeps it).
      targetBinding.setSnapshotColor(editor, command.index, command.color);
    } else if (command.action === 'redo' || command.action === 'undo') {
      // HX Edit's own Undo / Redo (target_binding undo, redo: the Edit menu's entries), as the page's buttons ask.
      // Right after a preview (or right before it, for Redo) its own steps (to slot 128 and back) are stepped over as
      // one, with the change before them when nothing else was changed during the preview: one Undo undid only the
      // step back and left the block on the emptied slot 128 (live 2026-11-25 15:49:50).
      const began = Date.now(), undoing = command.action === 'undo';
      // (look sync: the script's own call never reaches the Undo / Redo hooks, so the look mark is followed here)
      const position = () => { try { return editor.add(0x294).readS32(); } catch (_) { return null; } };
      const before = lookMark ? position() : null;
      const step = () => { if (undoing) targetBinding.undo(editor); else targetBinding.redo(editor); };
      // (an alone look mark: taken back by the clear, or made again, without HX Edit's Undo / Redo: lookSilent)
      const silent = !!lookMark && lookSilent(command.action, before);
      const over = silent ? null : previewStepsAt(undoing);
      const links = silent ? [] : undoLinks(editor);
      if (silent) { /* done: nothing sent to the Floor */ }
      else if (over) {
        for (let i = 0; i < over.count; i++) step();
        let more = false;
        if (!over.tainted) { try { more = !!(undoing ? targetBinding.canUndo(editor) : targetBinding.canRedo(editor)); } catch (_) { more = false; } }
        if (more) step();
        send({type: 'toneTrace', reason: 'focus-view', stage: 'undo-preview-steps', action: command.action, count: over.count, chain: over.chain, tainted: over.tainted, more});
      } else step();
      undoLinksBack(editor, links);
      if (lookMark && !silent) followMove(command.action, before, position(), 'page');
      if (undoAsked) undoAsked.call = Date.now() - began;
    } else if (command.action === 'splitType') {
      // The split's type (Split Y, A/B, Crossover, Dynamic): its model, written as HX Edit's panel writes a model.
      const node = (known || []).find(item => item.dsp === command.dsp && item.id === 'split');
      if (!node || node.model === command.symbol) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      targetBinding.setModel(editor, command.dsp, 'split', command.symbol);
    } else if (command.action === 'snapValue') {
      // The Snapshot values grid: a value (or the block's on/off) in another snapshot, the way HX Edit changes one:
      // that snapshot is recalled, the value written as a knob writes it, and the snapshot that was on comes back
      // (HX Edit has no write of its own into a snapshot that is not on; seen with the chain probe 2026-11-22).
      // The snapshot that is on: written at once. Another: recalled here, then written and recalled back on later
      // readings (gridStep, focusGridStep), never in the same breath as the recall (R5).
      if (gridJob || snapJob) { writes.unshift(command); return; }      // (one at a time; refresh takes nothing while one is on)
      const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
      const now = targetBinding.peekGlobal(editor, 'global', '@current_snapshot');
      if (!block || !Number.isInteger(now)) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      if (command.snapshot === now) {
        targetBinding.setValue(editor, block.dsp, block.id, command.key, command.value, 'single');
        finish(editor, block.dsp, block.id, command.key, command.value);
      } else {
        const preset = gridPreset();
        if (preset === null) throw new Error('the loaded preset could not be read');
        targetBinding.recallSnapshot(editor, command.snapshot);
        gridJob = {stage: 'landing', from: now, to: command.snapshot, dsp: block.dsp, id: block.id, key: command.key, value: command.value,
                   preset, editor, at: Date.now()};
        send({type: 'toneTrace', reason: 'focus-view', stage: 'grid-recall', from: now, to: command.snapshot, key: command.key});
      }
    } else if (command.action === 'snapJob') {
      // Amp per snapshot (snapshot_amps.js; focus_view.checked_snap_job has checked every key and value): the block's
      // controllers first (Snapshots 19 or None 0 on a key, as the Bypass and controllers tab writes them: not in HX
      // Edit's undo), then each snapshot's values by recall and write (focusSnapJobStep, on later readings), the snapshot
      // that is on first and without a recall. back: the snapshot that was on comes back at the end.
      if (gridJob || snapJob) { writes.unshift(command); return; }
      const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
      const now = targetBinding.peekGlobal(editor, 'global', '@current_snapshot');
      if (!block || !Number.isInteger(now)) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      const preset = gridPreset();
      if (preset === null) throw new Error('the loaded preset could not be read');
      for (const [key, code] of Object.entries(command.controllers || {})) {
        targetBinding.writeTree(editor, 'controller', `dsp${block.dsp}.${block.id}.${key}.@controller`, code, 'enum');
      }
      const steps = focusSnapJobOrder(command.steps || [], now);
      snapJobLast = null;
      if (!steps.length) snapJobLast = {token: command.token, done: true, failed: [], written: [], why: null, at: Date.now()};
      else {
        snapJob = {token: command.token, dsp: block.dsp, id: block.id, steps, i: 0, stage: 'landing', from: now, back: command.back === true,
                   here: steps[0].snapshot === now, preset, editor, at: Date.now(), failed: [], written: []};
        if (steps[0].snapshot !== now) targetBinding.recallSnapshot(editor, steps[0].snapshot);
      }
      send({type: 'toneTrace', reason: 'focus-view', stage: 'snapjob-start', token: command.token, from: now, back: command.back === true,
            controllers: command.controllers || {}, steps: steps.map(s => ({snapshot: s.snapshot, keys: Object.keys(s.values)}))});
    } else if (command.action === 'endpoint') {
      // An input's source or an output's destination (R7): HX Edit's own value for it, written as its list writes it
      // (the single-change flag: one undo step; Levels writes @output / @input the same way)
      targetBinding.setValue(editor, command.dsp, command.id, command.key, command.value, 'single');
      finish(editor, command.dsp, command.id, command.key, command.value);
    } else if (command.action === 'route') {
      // Lane B's own input or output in place of the split or the mixer (HX Edit's Create Input: removeNode), or the
      // split or the mixer back (its Restore Split: restoreNode).
      if (command.back) targetBinding.restoreNode(editor, command.dsp, command.id);
      else targetBinding.removeNode(editor, command.dsp, command.id);
    } else {
      const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
      if (!block || !chainBlock.test(block.id)) { send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-skipped', action: command.action}); return; }
      if (command.action === 'remove') targetBinding.removeBlock(editor, block.dsp, block.id);
      else {
        // (to: the other path, when the block goes there)
        const to = command.to === undefined ? block.dsp : command.to;
        if (occupied(to, command.lane, command.place)) { send({type: 'dspNotice', text: 'That place is no longer empty.'}); return; }
        if (to === block.dsp) targetBinding.moveBlock(editor, block.dsp, block.id, command.lane, command.place);
        else {
          const full = focusRoom(typeof dspLoadsNow === 'undefined' ? null : dspLoadsNow[to], costsNow(), null, focusCostKey(block.model, block.slot, onFloor), to);
          if (full) { send({type: 'dspNotice', text: full}); send({type: 'toneTrace', reason: 'focus-view', stage: 'move-no-room'}); return; }
          const meter = typeof dspLoadsNow === 'undefined' ? null : dspLoadsNow[to];
          const moved = targetBinding.moveAcross(editor, block.dsp, block.id, to, command.lane, command.place);
          // Pasted on lane A for lane B: moved down once the Floor's meter shows the block on that path (followDown)
          if (moved && moved.down) downFollow = {...moved, model: block.model, used: meter ? meter.used : null, at: Date.now()};
        }
      }
    }
    changed = true;
    send({type: 'toneTrace', reason: 'focus-view', stage: 'chain-' + command.action, dsp: command.dsp, to: command.to, lane: command.lane, place: command.place});
  }
  // A block moved to the other path's lane B was pasted on its lane A (target_binding moveAcross): it goes down once
  // the Floor has it, seen as that path's meter moving (a move sent before that never reached the Floor), or after
  // DOWN_LATEST_MS without a meter. Dropped when the block is no longer where it was pasted.
  let downFollow = null;
  const DOWN_SETTLE_MS = 400, DOWN_LATEST_MS = 4000;
  function followDown(blocks) {
    if (!downFollow) return;
    const follow = downFollow, now = Date.now();
    const meter = typeof dspLoadsNow === 'undefined' ? null : dspLoadsNow[follow.dsp];
    const arrived = meter && follow.used !== null && meter.used !== follow.used;
    if (now - follow.at < DOWN_SETTLE_MS || (!arrived && now - follow.at < DOWN_LATEST_MS)) return;
    downFollow = null;
    const made = blocks.find(block => block.dsp === follow.dsp && block.id === follow.down);
    if (!made || made.model !== follow.model || made.path !== 0 || made.position !== follow.from ||
        occupied(follow.dsp, follow.lane, follow.place)) { send({type: 'toneTrace', reason: 'focus-view', stage: 'move-down-dropped'}); return; }
    targetBinding.moveBlock(editor, follow.dsp, follow.down, follow.lane, follow.place);
    changed = true;
    send({type: 'toneTrace', reason: 'focus-view', stage: 'move-down', dsp: follow.dsp, place: follow.place, waited: now - follow.at, meter: !!arrived});
  }
  function followAdd(blocks) {
    // The capture's slot on the block just added, once a full reading shows it at its place.
    if (!addFollow) return;
    if (Date.now() > addFollow.until) { send({type: 'toneTrace', reason: 'focus-view', stage: 'add-follow-lost'}); addFollow = null; return; }
    const made = focusAddMade(blocks, addFollow, namEngines);
    if (!made) return;
    const follow = addFollow; addFollow = null;
    targetBinding.setIndex(editor, made.dsp, made.id, follow.slot);
    finish(editor, made.dsp, made.id, 'Index', follow.slot);
    changed = true;
    send({type: 'toneTrace', reason: 'focus-view', stage: 'add-capture-set', slot: follow.slot});
  }
  function previewStepsAt(undoing) {
    try {
      const steps = toneView.previewSteps ? toneView.previewSteps() : null;
      if (!steps) return null;
      return focusPreviewSteps(steps, editor.add(0x294).readS32(), editor.add(0x290).readS32(), undoing,
                               undoing ? true : !!targetBinding.canRedo(editor));
    } catch (_) { return null; }
  }
  function finish(target, dsp, id, key, value) {
    // After a single change or a drag's end: the same value once more, for HX Edit's own views only.
    if (!notify) return;
    // Only for the block HX Edit itself has selected (the only one its parameter view shows). A write with this flag
    // also moves HX Edit's own cursor to the block written (its setter 0x5178c0 writes global "@cursor_dsp" and
    // "@cursor_group" at 0x9181d0 only when 0x40000000 is set, as its Undo selects the block it undoes), so a refresh of
    // another block selected that block in HX Edit: live 2026-11-25 15:49:32 a Bass turn on the Workbench's block
    // ended the TONE3000 preview on its target (selection-changed). The value itself was written before, as always.
    let shown = false;
    try {
      shown = targetBinding.peekGlobal(target, 'global', '@cursor_dsp') === dsp && targetBinding.peekGlobal(target, 'global', '@cursor_group') === id;
    } catch (_) { shown = false; }
    if (!shown) {
      if (refreshSkips-- > 0) send({type: 'toneTrace', reason: 'focus-view', stage: 'refresh-skipped', dsp, block: id, key});
      return;
    }
    try { targetBinding.setValue(target, dsp, id, key, value, 'refresh'); }
    catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'refresh-failed', error: String(error.message)}); }
  }

  function box(widget) {
    const geometry = widget.add(0x54).readPointer();
    widgetOrigin(widget, point);
    return {x: point.readS32(), y: point.add(4).readS32(),
            w: geometry.add(12).readS32() - geometry.add(4).readS32(), h: geometry.add(16).readS32() - geometry.add(8).readS32()};
  }
  function paneBounds() {
    // From the chain's own view up to the window's root view, by each view's id.
    let widget = namView.chainPanel(), sf = null, ed = null, main = null;
    for (let depth = 0; depth < 12 && widget && !widget.isNull(); depth++) {
      const geometry = widget.add(0x54).readPointer();
      if (geometry.isNull()) break;
      const id = geometry.readU32();
      if (id === SFVC) sf = box(widget);
      else if (id === EDVW) ed = box(widget);
      else if (id === MAIN) { main = box(widget); break; }
      widget = geometry.add(0x14).readPointer();
    }
    return focusPaneBounds(sf, ed, main);
  }
  function captures(previous) {
    // The captures on the Floor, by slot: a NAM block's name and picture come from its slot (focusCaptures: kept
    // while HX Edit re-checks the slots after a chain change).
    try {
      // (id: the capture's library id, what its measured DSP cost is kept by: dsp_costs.key_of)
      const found = namView.installedCaptures().map(capture => ({slot: capture.slot, name: capture.name, icon: capture.icon, gear: capture.gear,
                                                                 ...(typeof capture.id === 'string' ? {id: capture.id} : {})}));
      return focusCaptures(found, previous, namView.inventorySnapshot ? namView.inventorySnapshot() : null);
    }
    catch (_) { return previous || []; }
  }
  function readOthers(previous) {
    // The slots holding a capture that is not one of the library's listed ones (nam_view otherCaptures), for the
    // Workbench's Floor slots view; the last list while it cannot be read.
    try { const found = namView.otherCaptures?.(); return Array.isArray(found) ? found : previous; }
    catch (_) { return previous; }
  }
  function readVersions(previous) {
    // The slots holding a version of a library capture (nam_view versionCaptures), so a block playing one is named
    // after its capture; the last list while it cannot be read.
    try { const found = namView.versionCaptures?.(); return Array.isArray(found) ? found : previous; }
    catch (_) { return previous; }
  }
  function readIrs(previous) {
    // The Floor's plain IRs (nam_view plainIrs: HX Edit's IR list without the captures' slots), for the Workbench's
    // IRs drawer; the last list while it cannot be read.
    try { const found = namView.plainIrs?.(); return Array.isArray(found) ? found : previous; }
    catch (_) { return previous; }
  }
  function endDrag(why) {
    if (!drag) return;
    const open = drag; drag = null;
    try { targetBinding.setValue(open.editor, open.dsp, open.id, open.key, open.value, 'end'); finish(open.editor, open.dsp, open.id, open.key, open.value); }
    catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'drag-end-failed', why, error: String(error.message)}); }
  }
  function write(command) {
    // One value of one block the pane shows, never anything else. A drag left open is closed first.
    const block = (known || []).find(item => item.dsp === command.dsp && item.id === command.id);
    const allowed = block && (command.key === '@enabled' || (parameters[block.model] || []).includes(command.key));
    if (!allowed || editor.isNull()) { send({type: 'toneTrace', reason: 'focus-view', stage: 'write-skipped', key: String(command.key).slice(0, 32)}); return; }
    const same = drag && drag.dsp === command.dsp && drag.id === command.id && drag.key === command.key;
    if (drag && !same) endDrag('another value');
    let phase = command.phase;
    if (phase === 'move' && !drag) phase = 'begin';                     // a change with no begin: begin with it
    if (phase === 'end' && !drag) phase = 'single';
    if (phase === 'begin' && same) phase = 'move';
    targetBinding.setValue(editor, command.dsp, command.id, command.key, command.value, phase);
    if (phase === 'begin' || phase === 'move') drag = {editor, dsp: command.dsp, id: command.id, key: command.key, value: command.value, at: Date.now()};
    else { drag = null; finish(editor, command.dsp, command.id, command.key, command.value); }
    if (writeReports > 0) { writeReports--; send({type: 'toneTrace', reason: 'focus-view', stage: 'write', key: command.key, phase}); }
  }
  function refresh(window) {
    queued = false;
    if (!on) return;
    if (gridJob) {
      try { gridStep(); }
      catch (error) { gridJob = null; changed = true; send({type: 'toneTrace', reason: 'focus-view', stage: 'grid-failed', error: String(error.message)}); }
    }
    if (snapJob) {
      const job = snapJob;
      try { snapJobStep(); }
      catch (error) { changed = true; snapJobOver(job, {do: 'abort', why: 'failed', failed: [...job.failed, ...job.steps.slice(job.i).map(s => ({snapshot: s.snapshot, why: 'stopped'}))]}); send({type: 'toneTrace', reason: 'focus-view', stage: 'snapjob-failed', error: String(error.message)}); }
    }
    while (writes.length && !gridJob && !snapJob) {
      const command = writes.shift();
      try {
        if (command.action === 'snapshot') {
          // Another snapshot: every value may differ after it.
          endDrag('a snapshot change');
          if (!editor.isNull()) targetBinding.recallSnapshot(editor, command.index);
          changed = true;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'snapshot', index: command.index});
        } else if (command.action === 'look') {
          // The Workbench looks at another setlist: HX Edit's list is asked for its names (setlists.js look: nothing
          // is loaded). The list's rows are then followed until they have that setlist's names (focusLookStep).
          const before = namView.presetNames?.();
          const asked = setlists.look(command.setlist);
          looking = {setlist: command.setlist, at: Date.now(), before: JSON.stringify(before), last: '', lastAt: 0, same: !asked, state: 'reading'};
          changed = true;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'look', setlist: command.setlist, asked});
        } else if (command.action === 'presetIn') {
          // A preset of the setlist HX Edit's list shows, loaded as a double-click in that list loads it (setlists.js
          // load); a drag left open is closed first. Said so when HX Edit has not loaded it within LOAD_IN_MS.
          endDrag('a preset change');
          setlists.load(command.setlist, command.number);
          loadingIn = {setlist: command.setlist, number: command.number, until: Date.now() + LOAD_IN_MS};
          changed = true;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'preset-in', setlist: command.setlist, number: command.number});
        } else if (command.action === 'presetRename') {
          // The Workbench's pending name, asked right after HX Edit's own Save of that preset (the page's Save): the copy
          // stored on the Floor is renamed as HX Edit's list renames it (operation 3), then read back.
          renaming = {setlist: command.setlist, number: command.number, name: command.name, until: Date.now() + RENAME_PRESET_MS, state: 'asked'};
          setlists.renamePreset(command.setlist, command.number, command.name);
          changed = true;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'preset-rename', setlist: command.setlist, number: command.number});
        } else if (command.action === 'clear') {
          // The Workbench's Floor slots: Clear, after the player said so there (nam_view clearSlotsChecked: HX Edit's
          // own Clear, never a slot the loaded preset uses). Followed until the slots read empty.
          const result = namView.clearSlotsChecked(command.slots);
          send({type: 'toneTrace', reason: 'focus-view', stage: 'clear', slots: command.slots, result});
          if (result.refused) clearNote = {text: (CLEAR_REFUSED[result.refused] || CLEAR_REFUSED.bad)(result.slots || []), at: Date.now()};
          else clearing = {slots: result.cleared, until: Date.now() + CLEAR_MS};
          changed = true;
        } else if (command.action === 'markLook' || command.action === 'unmarkLook') {
          lookMarkCommand(command);
        } else if (command.action === 'markMetronome') {
          metronomeMarkCommand(command);
        } else if (command.action === 'preset') {
          // Another preset: a drag left open is closed on this preset first, then the launcher asks the Floor
          // for it (a Program Change, as a footswitch; HX Edit follows on its own).
          endDrag('a preset change');
          changed = true;
          send({type: 'focusPreset', number: command.number});
          send({type: 'toneTrace', reason: 'focus-view', stage: 'preset', number: command.number});
        } else if (['add', 'remove', 'move', 'moveSplit', 'route', 'endpoint', 'assign', 'snapValue', 'snapJob', 'splitType', 'redo', 'ir', 'undo', 'rename', 'snapColor'].includes(command.action)) change(command);
        else if (command.action) swap(command); else write(command);
      }
      catch (error) {
        drag = null; changed = true;
        // (a swap: what it asked, swap's error.swap: the block's model, the model asked, the capture's number and engine)
        send({type: 'toneTrace', reason: 'focus-view', stage: command.action ? 'swap-failed' : 'write-failed', key: String(command.key || command.action).slice(0, 32), error: String(error.message),
              ...focusFailedTarget(command), ...(error && error.swap && typeof error.swap === 'object' ? error.swap : {})});
        // (HX Edit's -8611, no room by its own count, its -2 to an add, a capture added without its slot: said plainly,
        // focusRefusal; a failed capture swap on a store Floor)
        const notice = focusFailureNotice(error, command, options.focusLiteStore === true);
        if (notice) send({type: 'dspNotice', text: notice});
        // (a look that could not be asked: the page says that setlist could not be read; a load: said at once)
        if (command.action === 'look') looking = {setlist: command.setlist, at: Date.now(), state: 'failed'};
        if (command.action === 'presetIn') { loadingIn = null; send({type: 'dspNotice', text: 'HX Edit did not load that preset: ' + String(error.message)}); }
        if (command.action === 'presetRename' && renaming) renaming = {...renaming, state: 'failed', error: String(error.message).slice(0, 80)};
      }
    }
    if (drag && Date.now() - drag.at > DRAG_IDLE_MS) endDrag('idle');
    keepEditTab();
    keepStrip(true, 'pane-on');
    // A block the page picked: clicked before this reading rather than after it, so the reading itself carries HX
    // Edit's new selection (its click fires HX Edit's own events, which make it a full reading): one turn of HX Edit's
    // UI thread less between the click and the page's panel. (The first block of a preset is still picked after.)
    if (wanted && known && !editor.isNull()) {
      try { select(wanted); } catch (error) { wanted = null; send({type: 'toneTrace', reason: 'focus-view', stage: 'select-failed', error: String(error.message)}); }
    }
    try {
      const bounds = paneBounds();
      const place = JSON.stringify(bounds);
      if (place !== lastBounds) { lastBounds = place; send({type: 'focusBounds', window: window.toUInt32(), bounds}); }
      const panelCursor = toneView.cursorBlock();
      if (panelCursor && !panelCursor.editor.isNull()) editor = panelCursor.editor;
      if (editor.isNull()) { publish({blocks: [], selected: null, values: {}, captures: [], preset: null, presets: null, snapshots: [], snapshotColors: [], snapshot: null, undo: null}); return; }
      // (the selection as the preset itself keeps it, which follows every click on HX Edit's chain; the edit panel's
      // own, which the Workbench read before, stands still while HX Edit's Bypass/Controller Assign tab is open)
      const cursor = focusCursor(panelCursor, targetBinding.peekGlobal(editor, 'global', '@cursor_dsp'), targetBinding.peekGlobal(editor, 'global', '@cursor_group'));
      // A TONE3000 session's preview block (toneView.steerPreview): HX Edit may have it selected while the pane shows
      // its own block (shown); steerTo: the click on HX Edit's chain that puts the preview's block there (or back).
      const {shown, steerTo} = focusSteer(cursor);
      const began = Date.now(), peek = (dsp, place, key) => targetBinding.peekValue(editor, dsp, place, key);
      let state = !changed && known && began - knownAt < FULL_MS ? focusValues(peek, known, shown, parameters, namEngines) : null;
      const full = !state;
      if (full) { state = focusSnapshot(peek, shown, parameters, namEngines); knownAt = began; changed = false; }
      known = state.blocks;
      if (full && addFollow) {
        const follow = addFollow;
        try { followAdd(known); }
        catch (error) { addFollow = null; send({type: 'toneTrace', reason: 'focus-view', stage: 'add-follow-failed', error: String(error.message), ...focusFailedTarget({...follow, symbol: follow.model, action: 'add'})}); }
      }
      if (downFollow) {
        try { followDown(known); }
        catch (error) { downFollow = null; send({type: 'toneTrace', reason: 'focus-view', stage: 'move-down-failed', error: String(error.message)}); send({type: 'dspNotice', text: 'HX Edit did not move the block down to the parallel lane.'}); }
      }
      // The captures on the Floor, for the pane's list (looked up with each full reading), NAM block or not.
      if (full) {
        onFloor = captures(onFloor); header = presetHeader(); plainIrs = readIrs(plainIrs); otherCaptures = readOthers(otherCaptures);
        versionCaptures = readVersions(versionCaptures);
        // The Full's engine HX Edit kept after the Floor removed it (focusEngineStep): dropped from HX Edit's buffer, no
        // undo step, once two full readings apart in time say so, never while a gesture or a load is open
        const p = header.preset, presetKey = p && presetFresh ? `${editor}|${p.setlist}/${p.number}` : null;
        const step = focusEngineStep(engineMemory, state.blocks, presetKey, began, !!(drag || gridJob || snapJob || addFollow || downFollow || loadingIn));
        engineMemory = step.memory;
        if (step.still) { send({type: 'toneTrace', reason: 'focus-view', stage: 'engine-drop-unseen', id: step.still, preset: presetKey}); send({type: 'dspNotice', text: FOCUS_ENGINE_KEPT}); }
        if (step.drop) {
          try {
            targetBinding.dropEngine(editor, step.drop);
            send({type: 'toneTrace', reason: 'focus-view', stage: 'engine-drop', id: step.drop, preset: presetKey});
            state.blocks = state.blocks.filter(b => !(b.dsp === 1 && b.id === step.drop)); known = state.blocks; changed = true;
          } catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'engine-drop-failed', id: step.drop, error: String(error.message)}); send({type: 'dspNotice', text: FOCUS_ENGINE_KEPT}); }
        }
        try { slot128 = namView.slotName?.(128) || ''; } catch (_) { slot128 = ''; }
      }
      state.captures = onFloor;
      state.irs = plainIrs;
      state.otherCaptures = otherCaptures;
      state.versionCaptures = versionCaptures;
      state.preset = header.preset; state.presets = header.presets; state.snapshots = header.snapshots; state.snapshotColors = header.snapshotColors; state.tempo = header.tempo; state.topology = header.topology;
      state.setlists = header.setlists;
      state.slot128 = slot128 ? {name: slot128} : null;
      state.presetRenameReady = header.renameReady === true;
      if (renaming && renaming.state === 'asked') {
        // read back: the loaded preset's own name (when it is still that preset), or its row in HX Edit's list
        const here = header.preset && header.preset.setlist === renaming.setlist && header.preset.number === renaming.number;
        let row = null;
        try { if (setlists.shown() === renaming.setlist) { const rows = namView.presetNames?.(); if (Array.isArray(rows)) row = String(rows[renaming.number] ?? '').trim(); } } catch (_) { row = null; }
        if ((here && header.preset.name === renaming.name) || row === renaming.name) renaming = {...renaming, state: 'ok'};
        else if (Date.now() > renaming.until) renaming = {...renaming, state: 'failed', error: 'not seen'};
        if (renaming.state !== 'asked') send({type: 'toneTrace', reason: 'focus-view', stage: 'preset-rename-' + renaming.state, header: here ? header.preset.name : null, row,
                                                setlist: renaming.setlist, number: renaming.number, name: renaming.name});   // (the launcher: the Floor's preset number kept under the new name)
      }
      state.presetRename = renaming ? {setlist: renaming.setlist, number: renaming.number, name: renaming.name, state: renaming.state} : null;
      if (clearing) {
        let left = clearing.slots;
        try { left = clearing.slots.filter(slot => !namView.slotEmpty(slot)); } catch (_) { left = clearing.slots; }
        if (!left.length) { send({type: 'toneTrace', reason: 'focus-view', stage: 'cleared', slots: clearing.slots}); clearing = null; changed = true; }
        else if (Date.now() > clearing.until) {
          clearNote = {text: `HX Edit did not clear slot ${left.join(', ')}.`, at: Date.now()};
          send({type: 'toneTrace', reason: 'focus-view', stage: 'clear-unseen', slots: left});
          clearing = null;
        }
      }
      state.clearing = clearing ? clearing.slots : null;
      state.clearNote = clearNote;
      if (looking && (looking.state === 'reading' || (looking.state === 'failed' && looking.watch))) {
        // (a look called failed is still watched for a while: late rows turn it into ok by themselves)
        let names = null;
        try { names = namView.presetNames?.(); } catch (_) { names = null; }
        const was = looking.state;
        looking = focusLookStep(looking, names, Date.now());
        if (looking.state !== was) send({type: 'toneTrace', reason: 'focus-view', stage: 'look-' + looking.state + (was === 'failed' ? '-late' : ''), setlist: looking.setlist, ms: Date.now() - looking.at});
      }
      state.looking = looking ? {setlist: looking.setlist, state: looking.state, ...(looking.names ? {names: looking.names} : {})} : null;
      if (loadingIn && header.preset && header.preset.setlist === loadingIn.setlist && header.preset.number === loadingIn.number) loadingIn = null;
      else if (loadingIn && Date.now() > loadingIn.until) {
        send({type: 'dspNotice', text: `HX Edit did not load preset ${String(loadingIn.number).padStart(3, '0')} of that setlist.`});
        send({type: 'toneTrace', reason: 'focus-view', stage: 'preset-in-unseen', setlist: loadingIn.setlist, number: loadingIn.number});
        loadingIn = null;
      }
      const snapshot = targetBinding.peekGlobal(editor, 'global', '@current_snapshot');
      state.snapshot = Number.isInteger(snapshot) ? snapshot : null;
      // (a grid change under way: the page goes on showing the snapshot that comes back as the one on, so a knob or a
      // grid cell changed meanwhile is asked for that snapshot, and waits; gridEdit: the one being set)
      if (gridJob) state.snapshot = gridJob.from;
      state.gridEdit = gridJob ? {snapshot: gridJob.to, stage: gridJob.stage} : null;
      // (a snapshot job under way: shown as the snapshot it comes back to; its outcome until the next one: snapshot_amps.js)
      if (snapJob && snapJob.back) state.snapshot = snapJob.from;
      state.snapJob = snapJob ? {token: snapJob.token, done: false, step: Math.min(snapJob.i + 1, snapJob.steps.length), of: snapJob.steps.length, stage: snapJob.stage}
                              : snapJobLast;
      // HX Edit's own undo position (as tone_view reads it): the index of the last step in its ring of undo records
      // (editor+0x290: how many, 33), not a count, and a preset load leaves it as it was. The Workbench counts the
      // steps made on the loaded preset from its moves (workbenchOwnSteps).
      try { state.undoAt = editor.add(0x294).readS32(); } catch (_) { state.undoAt = null; }
      try { const size = editor.add(0x290).readS32(); state.undoSize = size >= 2 && size <= 1024 ? size : null; } catch (_) { state.undoSize = null; }
      // Something to undo, as HX Edit's Edit menu asks it (target_binding canUndo); null when it cannot be read
      try { state.undo = targetBinding.canUndo ? targetBinding.canUndo(editor) : null; } catch (_) { state.undo = null; }
      // (the last preview that ended with its block back on its own capture: the undo positions before it and after
      // its step back, so the Workbench's unsaved mark does not count the preview's own two steps; tone_view)
      try { state.previewEnded = toneView.previewEnded ? toneView.previewEnded() : null; } catch (_) { state.previewEnded = null; }
      // (a preview on a block now: the Workbench's Save ends it first; tone_view previewing)
      try { state.previewing = toneView.previewing ? toneView.previewing() : null; } catch (_) { state.previewing = null; }


      // Something to redo, as HX Edit's Edit menu asks it (target_binding canRedo); null when it cannot be read
      try { state.redo = targetBinding.canRedo(editor); } catch (_) { state.redo = null; }
      const undoWord = state.undoAt + '@' + (state.preset ? state.preset.setlist + ':' + state.preset.number : '-');
      if (undoWord !== lastUndoWord) { lastUndoWord = undoWord; send({type: 'toneTrace', reason: 'focus-view', stage: 'undo-at', at: undoWord}); }
      if (undoAsked && Date.now() - undoAsked.at > 5000) undoAsked = null;
      if (undoAsked && Number.isInteger(state.undoAt) && state.undoAt !== undoAsked.from) {
        send({type: 'toneTrace', reason: 'focus-view', stage: 'undo-shown', action: undoAsked.action, ms: Date.now() - undoAsked.at, call: undoAsked.call,
              read: Date.now() - began, full});
        undoAsked = null;
      }
      if (Number.isInteger(state.undoAt)) lastUndoAt = state.undoAt;
      // (a preview's steps are forgotten once HX Edit's history no longer holds them: a new step made at or below them,
      // which ends what could be redone, or the ring of records come round)
      try {
        const list = toneView.previewSteps ? toneView.previewSteps() : [], size = state.undoSize || 33;
        const gone = Number.isInteger(state.undoAt) && state.redo === false && Array.isArray(list) ?
          list.filter(steps => focusStepsGone(steps, state.undoAt, size)) : [];
        if (gone.length) {
          toneView.forgetPreviewSteps(gone.map(s => ({from: s.from, to: s.to})));
          send({type: 'toneTrace', reason: 'focus-view', stage: 'preview-steps-forgotten', at: state.undoAt, gone: gone.map(s => s.from + '-' + s.to)});
        }
      } catch (_) { /* nothing to forget */ }
      // (what HX Edit's Edit menu would offer, on each change: after a preset load it says whether HX Edit cleared its
      // history; one line per change)
      // (look sync, "lookMarksPreset": the look mark forgotten, its parked draft dropped, focusLookForget)
      // (look sync: an Undo that took the mark back unseen by the hook and the page, from the position: focusLookCrossed)
      if (lookMark && state.preset && state.preset.setlist + ':' + state.preset.number === lookMark.key &&
          focusLookCrossed(lookMark, lookSeenAt, state.undoAt, state.redo)) followMove('undo', lookMark.at, state.undoAt, 'position');
      lookSeenAt = lookMark && Number.isInteger(state.undoAt) ? state.undoAt : null;
      if (lookMark) {
        const gone = focusLookForget(lookMark, state.preset ? state.preset.setlist + ':' + state.preset.number : null, state.redo, state.undoAt);
        if (gone === 'drop') lookFollow('drop');
        if (gone) {
          send({type: 'toneTrace', reason: 'focus-view', stage: 'look-mark-forgotten', key: lookMark.key, why: gone});
          lookMark = null;
        }
      }
      // (look sync, "lookMarksPreset": a save in HX Edit keeps its undo position, so the Workbench is told the position
      // it saved at (lookSaved); the first reading only records tone_view's savedAt)
      let savedAt = null;
      try { savedAt = toneView.savedAt ? toneView.savedAt() : null; } catch (_) { savedAt = null; }
      if (savedSeen === null) savedSeen = savedAt;
      else if (savedAt !== savedSeen) {
        savedSeen = savedAt;
        if (state.preset && Number.isInteger(state.undoAt)) {
          presetSaved = {key: state.preset.setlist + ':' + state.preset.number, at: state.undoAt, n: (presetSaved ? presetSaved.n : 0) + 1};
        }
        if (lookMarksUsed && state.preset && Number.isInteger(state.undoAt)) {
          lookSaved = {key: state.preset.setlist + ':' + state.preset.number, at: state.undoAt, n: ++lookCount};
          send({type: 'toneTrace', reason: 'focus-view', stage: 'look-saved-at', key: lookSaved.key, at: lookSaved.at});
        }
        // (a save drops a parked draft, focus_view.draft_round: its mark goes with it, so no Redo brings back nothing)
        if (lookMark && lookMark.parked === true) {
          send({type: 'toneTrace', reason: 'focus-view', stage: 'look-mark-forgotten', key: lookMark.key, why: 'saved'});
          lookMark = null;
        }
      }
      state.saved = presetSaved;
      state.loads = loads;                                  // (the metronome tile: HX Edit has loaded, also the same preset again)
      // (HX Edit's own changed state, null when it cannot be read; after it, the metronome's unsaved values)
      try { state.changed = targetBinding.isChanged(editor); } catch (_) { state.changed = null; }
      metronomeMarkFollow(state);
      // (Redo offered while a draft parked by the clear waits: HX Edit itself has nothing to redo then)
      state.lookRedo = !!lookMark && lookMark.parked === true && lookMark.cleared === true;
      state.lookMarks = lookMarksUsed ? {mark: lookMark ? {key: lookMark.key, at: lookMark.at, from: lookMark.from} : null,
                                         saved: lookSaved, unmarked: lookUnmarked} : null;
      const canWord = state.undo + '/' + state.redo;
      if (canWord !== lastCanWord) { lastCanWord = canWord; send({type: 'toneTrace', reason: 'focus-view', stage: 'undo-can', undo: state.undo, redo: state.redo, at: undoWord}); }
      // The selected block's controllers, footswitch and snapshot values (focusAssign), read with each full reading
      // and kept between them; the first reading of each block goes to the trace (what HX Edit answered).
      const chosen = state.selected && state.blocks.find(b => b.dsp === state.selected.dsp && b.id === state.selected.id);
      if (chosen && full) {
        const began2 = Date.now();
        assign = focusAssign((group, key) => targetBinding.peekTree(editor, group, key), chosen, parameters[chosen.model] || []);
        const name = chosen.dsp + ':' + chosen.id + ':' + chosen.model;
        if (name !== assignTraced) {
          assignTraced = name;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'assign-read', ms: Date.now() - began2, block: chosen.id, controls: assign.controls,
                footswitch: assign.footswitch, snapshots: assign.snapshots.map(s => ({on: s.on, n: Object.keys(s.values).length}))});
        }
      }
      if (!chosen) assign = null;
      state.assign = assign && chosen && assign.dsp === chosen.dsp && assign.id === chosen.id ? assign : null;
      if (reports > 0) { reports--; send({type: 'toneTrace', reason: 'focus-view', stage: full ? 'read' : 'read-values', ms: Date.now() - began, blocks: state.blocks.length, selected: !!state.selected}); }
      if (full) {
        const key = state.preset ? state.preset.setlist + ':' + state.preset.number : '';
        if (key !== pickKey) { pickKey = key; pickTries = 0; }
        if (state.selected) pickTries = PICK_TRIES;
        else if (key && !wanted && pickTries < PICK_TRIES) {
          const first = focusFirstBlock(state.blocks);
          if (first) { pickTries++; wanted = first; send({type: 'toneTrace', reason: 'focus-view', stage: 'first-block', dsp: first.dsp, block: first.id, attempt: pickTries}); }
        }
      }
      // (how long from the page's pick to the reading that has it selected: one line per pick)
      if (selectAsked && Date.now() - selectAsked.at > 4000) selectAsked = null;
      if (selectAsked && state.selected && state.selected.dsp === selectAsked.dsp && state.selected.id === selectAsked.id) {
        send({type: 'toneTrace', reason: 'focus-view', stage: 'select-shown', block: selectAsked.id, ms: Date.now() - selectAsked.at, read: Date.now() - began, full});
        selectAsked = null;
      }
      lastPicked = state.selected ? state.selected.id : '';
      publish(state);
      if (wanted) select(wanted);
      else if (steerTo) chainClick(steerTo, 'preview-select');
    } catch (error) {
      if (reports > 0) { reports--; send({type: 'toneTrace', reason: 'focus-view', stage: 'read-failed', error: String(error.message)}); }
    }
  }
  function focusSteer(cursor) {
    let shown = cursor, steerTo = null;
    if (!known || !toneView.steerPreview) return {shown, steerTo};
    // (a NAM Pedal block is listed as one, marked: it plays pedal versions only and is never a preview target, U6; a
    // NAM Lite 16 / 14 block likewise: it plays lighter versions only, a full capture there is silence)
    const nams = known.filter(block => namEngines.includes(block.model) && /^block\d{1,2}$/.test(block.id))
      .map(block => block.model === 'HD2_AmpNAMPedal' ? {...block, pedal: true} :
        ['HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'].includes(block.model) ? {...block, pedal: true, light: true} : block);
    const mine = cursor && cursor.block ? {dsp: cursor.dsp, id: cursor.block} : null;
    const steer = toneView.steerPreview({nams, cursor: mine});
    if (!steer) return {shown, steerTo};
    const page = steer.page;
    if (!(page ? mine && page.dsp === mine.dsp && page.id === mine.id : !mine)) {
      shown = {...(cursor || {}), dsp: page ? page.dsp : -1, block: page ? page.id : ''};
    }
    steerTo = steer.click || null;
    return {shown, steerTo};
  }
  function select(target) {
    // A block picked in the pane's chain strip: a click on that block in HX Edit's own chain. While a TONE3000 session
    // keeps its preview's block selected in HX Edit (toneView.pagePick), the pane only shows the picked one.
    wanted = null;
    let pageOnly = false;
    try { pageOnly = !!(toneView.pagePick && toneView.pagePick({dsp: target.dsp, id: target.id})); } catch (_) { pageOnly = false; }
    if (pageOnly) {
      changed = true;
      send({type: 'toneTrace', reason: 'focus-view', stage: 'select-page-only', dsp: target.dsp, block: target.id});
      return;
    }
    chainClick(target, 'select');
  }
  function chainClick(target, stage) {
    const block = (known || []).find(item => item.dsp === target.dsp && item.id === target.id);
    if (block && (block.id === 'split' || block.id === 'join')) {
      // (the split or the mixer: selected as HX Edit's own drop selects one, target_binding selectNode)
      targetBinding.selectNode(editor, block.dsp, block.id);
      changed = true;
      send({type: 'toneTrace', reason: 'focus-view', stage, dsp: target.dsp, block: target.id});
      return;
    }
    const spot = block && focusChainPoint(namView.chainBox(block.dsp), block);
    const clicked = !!spot && namView.clickChainPoint(spot.x, spot.y);
    send({type: 'toneTrace', reason: 'focus-view', stage: clicked ? stage : stage + '-skipped', dsp: target.dsp, block: target.id});
  }
  function publish(state) {
    const text = JSON.stringify(state);
    if (text === lastState) return;
    lastState = text;
    send({type: 'focusState', state});
  }
  function ask() {
    // Reads run on HX Edit's UI thread, one at a time.
    // (A request HX Edit has not run after two seconds, a busy or closing window, is asked again.)
    if (!on || (queued && Date.now() - queuedAt < 2000)) return;
    queued = namView.queueSidebarAction(refresh) === true;
    queuedAt = Date.now();
  }
  function set(value) {
    if (gridJob) {
      // Turned off (or on again) during a grid change: nothing more is written; the snapshot that was on is asked for
      // again, on HX Edit's own thread, while it is still the same preset in the same editor.
      const job = gridJob; gridJob = null;
      namView.queueSidebarAction(() => {
        try {
          if (gridPreset() === job.preset && !job.moved && !editor.isNull() && editor.equals(job.editor) &&
              targetBinding.peekGlobal(editor, 'global', '@current_snapshot') !== job.from) targetBinding.recallSnapshot(editor, job.from);
        } catch (_) { /* the editor is gone */ }
      });
      send({type: 'toneTrace', reason: 'focus-view', stage: 'grid-dropped', stage_was: job.stage});
    }
    if (snapJob) {
      // (the same for a snapshot job: nothing more is written; back to the snapshot that was on when it was to come back)
      const job = snapJob;
      snapJobOver(job, {do: 'abort', why: 'pane', failed: [...job.failed, ...job.steps.slice(job.i).map(s => ({snapshot: s.snapshot, why: 'stopped'}))]});
      namView.queueSidebarAction(() => {
        try {
          if (job.back && gridPreset() === job.preset && !job.moved && !editor.isNull() && editor.equals(job.editor) &&
              targetBinding.peekGlobal(editor, 'global', '@current_snapshot') !== job.from) targetBinding.recallSnapshot(editor, job.from);
        } catch (_) { /* the editor is gone */ }
      });
    }
    if (on && value !== true && drag) {
      // Turned off in the middle of a drag: HX Edit is told the drag has ended, on its own thread.
      const open = drag; drag = null; writes.length = 0;
      namView.queueSidebarAction(() => {
        try { targetBinding.setValue(open.editor, open.dsp, open.id, open.key, open.value, 'end'); finish(open.editor, open.dsp, open.id, open.key, open.value); } catch (_) { /* the block is gone */ }
      });
    }
    const was = on;
    on = value === true;
    // HX Edit's status strip: the panes' gray while a pane covers HX Edit, its own again for Classic (U2)
    // (the pane's readings keep it dark; Classic: at once, then by the watch; never once a pane is back on)
    if (was !== on && !on) namView.queueSidebarAction(() => { if (!on) keepStrip(false, 'classic'); });
    if (timer) { clearInterval(timer); timer = null; }
    lastState = ''; lastBounds = ''; queued = false; known = null; changed = true; wanted = null; onFloor = []; addFollow = null; downFollow = null;
    pickKey = null; pickTries = 0; engineMemory = null;
    header = {preset: null, snapshots: [], snapshotColors: [], presets: null, tempo: null, topology: [null, null], setlists: null};
    looking = null; loadingIn = null; slot128 = ''; clearing = null; renaming = null;
    if (on) { timer = setInterval(ask, POLL_MS); ask(); }
    send({type: 'toneTrace', reason: 'focus-view', stage: on ? 'on' : 'off'});
  }
  // A change in the editor (a knob turned here or on the Floor, another block picked, a preset loaded)
  // is read at once rather than at the next poll.
  // Anything but a plain value change (a block added, moved or replaced, a preset or snapshot loaded) means
  // the blocks are read again; a value change only the values.
  function eventName(value) {
    const data = value.add(4).readPointer();
    return data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String();
  }
  const hook = Interceptor.attach(base.add(0x218a00), {
    onEnter(args) {
      if (!on) return;
      try {
        const name = eventName(args[0]);
        if (name !== 'EditBuffer_ParamChanged') changed = true;
        // (a preset loaded or about to change, another device: the engine rule starts over)
        if (/^EditBuffer_(?:DevicePresetChanged|TargetDeviceChanged|PresetContentsWillChange)$/.test(name)) engineMemory = null;
        if (name === 'EditBuffer_DevicePresetChanged' || name === 'EditBuffer_TargetDeviceChanged') {
          pickKey = null;                                   // a preset loaded, the same one too
          loads++;
          if (gridJob) gridJob.moved = name;                // a grid change under way is given up (gridStep)
          if (snapJob) snapJob.moved = name;                // a snapshot job too (snapJobStep)
        }
      } catch (_) { changed = true; }
    },
    onLeave() { if (on) ask(); },
  });
  // Two panes read through this script: Focus Mode and the Workbench (workbench.html). It reads while either is
  // shown; a pane coming or going while the other stays shown keeps the reading going and sends it again.
  const wants = {focus: false, workbench: false};
  function want(pane, value) {
    wants[pane] = value === true;
    const next = wants.focus || wants.workbench;
    if (next && on) { lastState = ''; lastBounds = ''; queued = false; ask(); return; }
    set(next);
  }
  function listen() {
    recv('focusMode', message => {
      const value = message.payload || {};
      if (value.resend) { lastState = ''; lastBounds = ''; ask(); }
      else want(value.pane === 'workbench' ? 'workbench' : 'focus', value.on === true);
      listen();
    });
  }
  function commands() {
    recv('focusCommand', message => {
      const value = message.payload || {};
      if (value.action === 'costs') measured = focusMeasured(value.costs, namEngines);
      else if (on && value.action === 'select' && [0, 1].includes(value.dsp) && typeof value.id === 'string' && value.id.length < 16) {
        wanted = {dsp: value.dsp, id: value.id};
        selectAsked = {dsp: value.dsp, id: value.id, at: Date.now()};
        queued = false; ask();
      } else if (on && value.action === 'set' && [0, 1].includes(value.dsp) && typeof value.id === 'string' && value.id.length < 16 &&
                 typeof value.key === 'string' && value.key.length < 49 && ['single', 'begin', 'move', 'end'].includes(value.phase) &&
                 (typeof value.value === 'boolean' || Number.isFinite(value.value))) {
        focusQueue(writes, {dsp: value.dsp, id: value.id, key: value.key, value: value.value, phase: value.phase});
        queued = false; ask();
      } else if (on && value.action === 'snapshot' && Number.isInteger(value.index) && value.index >= 0 && value.index <= 7 && writes.length < 32) {
        writes.push({action: 'snapshot', index: value.index});
        queued = false; ask();
      } else if (on && setlists && value.action === 'look' && Number.isInteger(value.setlist) && value.setlist >= 0 && value.setlist <= 7 && writes.length < 32) {
        writes.push({action: 'look', setlist: value.setlist});
        queued = false; ask();
      } else if (on && setlists && value.action === 'presetIn' && Number.isInteger(value.setlist) && value.setlist >= 0 && value.setlist <= 7 &&
                 Number.isInteger(value.number) && value.number >= 0 && value.number <= 127 && writes.length < 32) {
        writes.push({action: 'presetIn', setlist: value.setlist, number: value.number});
        queued = false; ask();
      } else if (on && setlists && value.action === 'presetRename' && Number.isInteger(value.setlist) && value.setlist >= 0 && value.setlist <= 7 &&
                 Number.isInteger(value.number) && value.number >= 0 && value.number <= 127 && typeof value.name === 'string' &&
                 /^[\x20-\x7e]{1,16}$/.test(value.name) && writes.length < 32) {
        writes.push({action: 'presetRename', setlist: value.setlist, number: value.number, name: value.name});
        queued = false; ask();
      } else if (on && value.action === 'clear' && Array.isArray(value.slots) && value.slots.length >= 1 && value.slots.length <= 128 &&
                 value.slots.every(slot => Number.isInteger(slot) && slot >= 1 && slot <= 128) && new Set(value.slots).size === value.slots.length &&
                 !clearing && writes.length < 32) {
        writes.push({action: 'clear', slots: value.slots});
        queued = false; ask();
      } else if (on && value.action === 'preset' && Number.isInteger(value.number) && value.number >= 0 && value.number <= 127 && writes.length < 32) {
        writes.push({action: 'preset', number: value.number});
        queued = false; ask();
      } else if (on && [0, 1].includes(value.dsp) && typeof value.id === 'string' && chainBlock.test(value.id) && writes.length < 32 &&
                 ((value.action === 'model' && typeof value.symbol === 'string' && modelSymbol.test(value.symbol) && !namEngines.includes(value.symbol) &&
                   [undefined, true].includes(value.cab)) ||
                  (value.action === 'capture' && Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= captureLast &&
                   focusCaptureEngine(value, namEngines)))) {
        writes.push({action: value.action, dsp: value.dsp, id: value.id, symbol: value.symbol, slot: value.slot, engine: value.engine});
        if (value.action === 'model' && value.cab === true) writes[writes.length - 1].cab = true;   // (an Amp+Cab row)
        // (the Version row's switch, focus_view.checked_version: the knobs kept in the same undo step, swap; it was
        // dropped here before 2026-12-20, so a switch went through as a plain capture swap)
        if (value.action === 'capture' && value.keep === true) writes[writes.length - 1].keep = true;
        queued = false; ask();
      } else if (on && [0, 1].includes(value.dsp) && writes.length < 32 && (
                 (value.action === 'add' && [0, 1].includes(value.lane) && Number.isInteger(value.place) && value.place >= 0 && value.place <= 7 &&
                  ((typeof value.symbol === 'string' && modelSymbol.test(value.symbol) && !namEngines.includes(value.symbol) && value.slot === undefined &&
                    [undefined, true].includes(value.cab)) ||
                   ((value.symbol === undefined || (typeof value.symbol === 'string' && FOCUS_IR_MODEL.test(value.symbol))) && Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= (value.symbol === undefined ? captureLast : 127) &&
                    (value.engine === undefined || (value.symbol === undefined && namEngines.includes(value.engine)))) ||
                   (value.symbol === FOCUS_FULL_MODEL && value.dsp === 0 && Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= 128 &&
                    value.engine === undefined))) ||
                 (value.action === 'remove' && typeof value.id === 'string' && chainBlock.test(value.id)) ||
                 (value.action === 'move' && typeof value.id === 'string' && chainBlock.test(value.id) && [0, 1].includes(value.lane) &&
                  Number.isInteger(value.place) && value.place >= 0 && value.place <= 7 && (value.to === undefined || [0, 1].includes(value.to))))) {
        writes.push({action: value.action, dsp: value.dsp, id: value.id, lane: value.lane, place: value.place, symbol: value.symbol, slot: value.slot,
                     engine: value.action === 'add' ? value.engine : undefined, to: value.action === 'move' ? value.to : undefined});
        if (value.action === 'add' && value.cab === true) writes[writes.length - 1].cab = true;     // (an Amp+Cab row)
        queued = false; ask();
      } else if (on && value.action === 'moveSplit' && [0, 1].includes(value.dsp) && ['split', 'join'].includes(value.id) &&
                 Number.isInteger(value.place) && value.place >= 0 && value.place <= 8 && writes.length < 32) {
        writes.push({action: 'moveSplit', dsp: value.dsp, id: value.id, place: value.place});
        queued = false; ask();
      } else if (on && value.action === 'assign' && [0, 1].includes(value.dsp) && typeof value.id === 'string' && /^(block\d{1,2}|split|join|input[AB]|output[AB])$/.test(value.id) &&
                 ['fsIndex', 'fsColor', 'fsLabel', 'fsMomentary', 'fsCc', 'controller', 'cc', 'min', 'max'].includes(value.field) && writes.length < 32 &&
                 (value.key === undefined || (typeof value.key === 'string' && /^[A-Za-z0-9_ ]{1,48}$/.test(value.key))) &&
                 (typeof value.value === 'boolean' || Number.isFinite(value.value) || (typeof value.value === 'string' && /^[\x20-\x7e]{0,16}$/.test(value.value)))) {
        writes.push({action: 'assign', dsp: value.dsp, id: value.id, field: value.field, key: value.key, value: value.value});
        queued = false; ask();
      } else if (on && value.action === 'ir' && [0, 1].includes(value.dsp) && typeof value.id === 'string' && chainBlock.test(value.id) &&
                 Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= 127 && writes.length < 32) {
        writes.push({action: 'ir', dsp: value.dsp, id: value.id, slot: value.slot});
        queued = false; ask();
      } else if (on && value.action === 'rename' && value.what === 'snapshot' && Number.isInteger(value.index) && value.index >= 0 && value.index <= 7 &&
                 typeof value.name === 'string' && /^[\x20-\x7e]{1,10}$/.test(value.name) && writes.length < 32) {
        writes.push({action: 'rename', index: value.index, name: value.name});
        queued = false; ask();
      } else if (on && ['markLook', 'unmarkLook'].includes(value.action) && typeof value.key === 'string' && /^\d{1,2}:\d{1,3}$/.test(value.key) &&
                 writes.length < 32) {
        // (look sync, "lookMarksPreset": the look draft's mark, lookMarkCommand)
        writes.push({action: value.action, key: value.key});
        queued = false; ask();
      } else if (on && value.action === 'markMetronome' && typeof value.key === 'string' && /^\d{1,2}:\d{1,3}$/.test(value.key) &&
                 writes.length < 32) {
        writes.push({action: 'markMetronome', key: value.key});
        queued = false; ask();
      } else if (on && value.action === 'snapColor' && Number.isInteger(value.index) && value.index >= 0 && value.index <= 7 &&
                 Number.isInteger(value.color) && value.color >= 0 && value.color <= 11 && writes.length < 32) {
        writes.push({action: 'snapColor', index: value.index, color: value.color});
        queued = false; ask();
      } else if (on && ['undo', 'redo'].includes(value.action) && writes.length < 32) {
        askUndo(value.action);
        // (a pane's key, not its button: which one, at most 20 a launch; HX Edit's own window: 'redo-key')
        if (['ctrl+z', 'ctrl+y', 'ctrl+shift+z'].includes(value.key) && paneKeyReports > 0) {
          paneKeyReports--;
          send({type: 'toneTrace', reason: 'focus-view', stage: 'pane-key', action: value.action, key: value.key});
        }
      } else if (on && value.action === 'splitType' && [0, 1].includes(value.dsp) && typeof value.symbol === 'string' &&
                 /^HD2_AppDSPFlowSplit(Y|AB|XOver|Dyn)$/.test(value.symbol) && writes.length < 32) {
        writes.push({action: 'splitType', dsp: value.dsp, symbol: value.symbol});
        queued = false; ask();
      } else if (on && value.action === 'snapValue' && [0, 1].includes(value.dsp) && typeof value.id === 'string' && chainBlock.test(value.id) &&
                 Number.isInteger(value.snapshot) && value.snapshot >= 0 && value.snapshot <= 7 && typeof value.key === 'string' && value.key.length < 49 &&
                 (typeof value.value === 'boolean' || Number.isFinite(value.value)) && writes.length < 32) {
        writes.push({action: 'snapValue', dsp: value.dsp, id: value.id, snapshot: value.snapshot, key: value.key, value: value.value});
        queued = false; ask();
      } else if (on && value.action === 'snapJob' && focusSnapJobValid(value, chainBlock, captureLast) && writes.length < 32) {
        writes.push({action: 'snapJob', dsp: value.dsp, id: value.id, token: value.token, controllers: {...(value.controllers || {})}, back: value.back === true,
                     steps: value.steps.map(s => ({snapshot: s.snapshot, values: {...s.values}}))});
        queued = false; ask();
      } else if (on && value.action === 'endpoint' && [0, 1].includes(value.dsp) && ['inputA', 'inputB', 'outputA', 'outputB'].includes(value.id) &&
                 value.key === '@' + (value.id.startsWith('input') ? 'input' : 'output') && Number.isInteger(value.value) && value.value >= 0 && value.value < 32 &&
                 writes.length < 32) {
        writes.push({action: 'endpoint', dsp: value.dsp, id: value.id, key: value.key, value: value.value});
        queued = false; ask();
      } else if (on && value.action === 'route' && [0, 1].includes(value.dsp) && ['split', 'join'].includes(value.id) && writes.length < 32) {
        writes.push({action: 'route', dsp: value.dsp, id: value.id, back: value.back === true});
        queued = false; ask();
      }
      commands();
    });
  }
  // The page's Undo / Redo (its buttons, its keys), and HX Edit's own redo keys while a pane is on (redoKeys).
  function askUndo(action) {
    writes.push({action});
    undoAsked = {action, at: Date.now(), from: lastUndoAt, call: null};
    queued = false; ask();
  }
  // Ctrl+Y and Ctrl+Shift+Z in HX Edit's own window (focusRedoKey): seen where HX Edit's loop translates its
  // accelerators (TranslateAcceleratorW, which took Ctrl+Shift+Z) and, for a loop that does not, where it dispatches
  // (Ctrl+Y was seen there). A key taken here is not written over (the script writes no memory of HX Edit's): the call
  // is given an empty message instead (nothing to translate or dispatch), and TranslateAcceleratorW answers 1, so HX
  // Edit's loop takes the key as translated and neither dispatches it nor runs its own accelerator.
  // Only while a pane is on: in Classic HX Edit's own Ctrl+Shift+Z, as before. Ctrl+Z stays HX Edit's own (its Undo,
  // followed by the hooks: followUndo). UI thread, in HX Edit's message loop: the Redo itself runs on the next reading.
  const redoKeyHooks = [];
  const noMessage = Memory.alloc(64);        // (an empty MSG: all zero, hwnd NULL, WM_NULL)
  let redoKeyReports = 20, paneKeyReports = 20, redoKeySeen = '';
  try {
    const user = Process.getModuleByName('user32.dll');
    const keyState = new NativeFunction(user.getExportByName('GetKeyState'), 'int16', ['int'], 'stdcall');
    const redoKey = (message, via) => {
      if (!on || message.isNull()) return false;
      if (message.add(4).readU32() !== 0x100) return false;
      const key = message.add(8).readU32();
      if (key !== 0x59 && key !== 0x5a) return false;
      const held = code => (keyState(code) & 0x8000) !== 0;
      const keys = {ctrl: held(0x11), shift: held(0x10), alt: held(0x12)};
      const seen = {event: 0x100, key, lParam: message.add(12).readU32()};
      // (a plain y or z, Ctrl+Z, a repeat: no reading of HX Edit's redo)
      if (!focusRedoKey(seen, keys, null)) return false;
      // (one press, seen at both hooks when HX Edit's accelerator leaves it: decided and traced once; MSG.time)
      const stamp = message.add(16).readU32() + ':' + key + ':' + seen.lParam;
      if (stamp === redoKeySeen) return false;
      redoKeySeen = stamp;
      const can = {redo: null, lookRedo: !!lookMark && lookMark.parked === true && lookMark.cleared === true};
      try { can.redo = editor.isNull() ? null : targetBinding.canRedo(editor); } catch (_) { can.redo = null; }
      const done = focusRedoKey(seen, keys, can);
      if (!done) return false;
      const taken = done === 'redo' && writes.length < 32;
      if (taken) askUndo('redo');
      if (redoKeyReports > 0) {
        redoKeyReports--;
        send({type: 'toneTrace', reason: 'focus-view', stage: 'redo-key', key: key === 0x59 ? 'ctrl+y' : 'ctrl+shift+z', via, can, taken});
      }
      return taken;
    };
    for (const [name, at] of [['TranslateAcceleratorW', 2], ['DispatchMessageW', 0]]) {
      const accelerator = name === 'TranslateAcceleratorW';
      redoKeyHooks.push(Interceptor.attach(user.getExportByName(name), {
        onEnter(args) {
          this.taken = false;
          try { this.taken = redoKey(args[at], accelerator ? 'accelerator' : 'dispatch'); } catch (_) { this.taken = false; }
          if (this.taken) args[at] = noMessage;
        },
        onLeave(result) { if (this.taken && accelerator) result.replace(ptr(1)); },
      }));
    }
  } catch (error) {
    send({type: 'toneTrace', reason: 'focus-view', stage: 'redo-key-unavailable', error: String(error.message)});
  }
  listen(); commands();
  return { set, dispose() { set(false); if (stripWatch) clearInterval(stripWatch); hook.detach(); for (const one of redoKeyHooks) one.detach(); for (const one of undoHooks) one.detach(); } };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { focusSnapJobStep, focusSnapJobNext, focusSnapJobOrder, focusSnapJobValid, focusGridStep, focusSameValue, focusStepsGone, focusPreviewSteps, focusPreviewChain, focusViewGuards, focusSnapshot, focusValues, focusChainPoint, focusFirstBlock, focusPaneBounds, focusPresetNames, focusLookStep, focusLookCrossed, focusLookSilent, focusRedoKey, focusQueue, focusRoom, focusMeasured, focusCostKey, focusAssign, focusLinks, focusLinksBack, focusCursor, focusCaptures, focusAddMade, focusRefusal, focusStripDue, focusStripTrace, FOCUS_STRIP_CHECK_MS, installFocusView, focusStaleEngine, focusEngineStep, FOCUS_ENGINE_GAP_MS, focusFailedTarget };
}
