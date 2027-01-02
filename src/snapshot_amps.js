// Amp per snapshot (docs/AMP-SEND.md "Amp per snapshot"): a NAM Lite, Lite 16, Lite 14 or Pedal block on a Floor whose
// store keeps every version of an amp at one number (amp_send.js ampsOn) may play another amp in each snapshot. Its
// Model (Index) is then moved by Snapshots (controller 19), as any other knob a snapshot moves.
// - The switch "Amp per snapshot" and the list of the 8 snapshots with the amp of each, by name, at the top of the
//   block's Snapshot values tab (snapAmpsView). Change on a row switches the Floor to that snapshot, so the player hears
//   the amp, and sets it there (one HX Edit undo step). Off asks which amp stays, the one playing picked first.
// - The block's version is one for every snapshot. A version change checks every amp the snapshots use (Make / Send
//   offered, only on a click), changes the block, then puts each snapshot's amp and every snapshot-controlled knob back
//   as they were, reads the block back and says what it found, with Put back (the state before).
// - A block with the same amp in every snapshot, but with a knob that snapshots move, goes the same way from the Version
//   row, after one warning (snapKnobsVersionPick): HX Edit takes the knob's Snapshots link and its values off with the type.
// - Jobs that touch several snapshots step through them (the launcher's "snapJob": focus_view.checked_snap_job, then
//   focus_view.js focusSnapJobStep) after a warning, come back to the snapshot the player was on, and end with Put back.
// - Nothing here writes a value the player did not ask to change: a knob that is the same in every snapshot is never
//   written, and a Change writes the Model only.
// The helpers before the DOM part have no page in them: tests run them in node.
'use strict';

const SNAP_BY = 19;                  // HX Edit's controller number for Snapshots (workbench.html CONTROLLERS)
const SNAP_MODEL = 'Index';          // a NAM block's Model: its amp's number
const SNAP_LITE = ['HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'];
const SNAP_FULL_BLOCK = 'HD2_AmpNAMA2Full';
const SNAP_JOB_MS = 60000;           // a job not seen to end in this long is given up (8 snapshots take about 25 s)
const SNAP_SWITCH_MS = 6000;         // as amp_send.js AMP_SWITCH_MS
const SNAP_SECONDS = 3;              // about this long per snapshot stepped through (recall, write, read back)
const SNAP_V = {original: 'A2 Lite', light16: 'Lite 16', light14: 'Lite 14', pedal: 'Pedal', full: 'Full'};
const SNAP_ENGINES = {HD2_AmpNAMLite: 'original', HD2_AmpNAMLite16: 'light16', HD2_AmpNAMLite14: 'light14', HD2_AmpNAMPedal: 'pedal', HD2_AmpNAMA2Full: 'full'};
const SNAP_VERSION_BLOCK = {original: 'HD2_AmpNAMLite', light16: 'HD2_AmpNAMLite16', light14: 'HD2_AmpNAMLite14', pedal: 'HD2_AmpNAMPedal', full: SNAP_FULL_BLOCK};
const SNAP_ORDER = ['original', 'light16', 'light14', 'pedal', 'full'];
const SNAP_PIP = {original: '#b98ae6', light16: '#6fa8dc', light14: '#7fd4c0', pedal: '#d9d47a', full: '#e0a050'};   // (as the Version row's badges)
const SNAP_MAKE = {light16: 'about 6 min', light14: 'about 5 min', pedal: 'about 25 s'};

// A number as HX Edit keeps it (a whole number, or a float that is one), else null
function snapNumber(value) {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 128 ? value : null;
}
const snapSame = (a, b) => typeof a === 'number' && typeof b === 'number' ? Math.abs(a - b) <= Math.max(1e-4, Math.abs(b) * 1e-5) : a === b;

// Every knob of the block: whether snapshots move it (controller 19) and its value in each snapshot as HX Edit's record
// has it (state.assign, focus_view.js focusAssign). keys: the block's knobs (its catalog params, Index included);
// count: the preset's snapshots (at most 8). {key: {snap, controller, values: [count]}}; undefined where not read.
function snapControls(assign, keys, count) {
  const n = Math.max(0, Math.min(8, count | 0)), out = {};
  for (const key of keys || []) {
    const c = assign && assign.controls ? assign.controls[key] || {} : {};
    const values = [];
    for (let s = 0; s < n; s++) {
      const snap = assign && Array.isArray(assign.snapshots) ? assign.snapshots[s] : null;
      values.push(snap && snap.values ? snap.values[key] : undefined);
    }
    out[key] = {snap: c.controller === SNAP_BY, controller: c.controller === undefined ? 0 : c.controller, values};
  }
  return out;
}
// The block's amp per snapshot: {on (Model moved by Snapshots), numbers [count] (null where not read)}. now: the
// snapshot that is on and live: the block's own number (block.slot), as the grid shows the live value there.
function snapAmpRead(assign, block, count, now) {
  const model = snapControls(assign, [SNAP_MODEL], count)[SNAP_MODEL];
  const live = block ? snapPlays(block) : null;
  const numbers = model.values.map((v, s) => s === now && live !== null ? live : snapNumber(v));
  return {on: model.snap, numbers, read: !!assign};
}
// An amp the library does not know, at a number in the Floor's own list (lib.storeSlots), as a block of `variant`'s
// type plays it on this Floor (amps.plays): amp_send.js ampFloorOnly
const snapFloorOnly = (slots, num, variant, amps) => typeof ampFloorOnly === 'function' ? ampFloorOnly(slots, num, SNAP_VERSION_BLOCK[variant], (amps || {}).plays) : null;
const snapListed = (slots, num) => !!(slots && slots.state === 'read' && (slots.slots || []).some(x => x && x.idx === num && (x.state || 'ok') === 'ok'));
// Who is at a number for this block's version: {num, id, name, icon, row, amp, state, floorOnly, other}. slots: the
// Floor's own list (lib.storeSlots), for an amp only the Floor knows. An amp can be at two numbers (its old IR-slot copy
// at one, its versions in the store at another) while the library has one state for it: state 'other' is a version that
// is on the Floor, but not at this number; other: the number that has it (null: not known).
function snapAt(amps, rows, num, variant, slots) {
  if (num === null || num === undefined) return {num: null, id: null, name: 'Not read yet', state: 'unread'};
  const spot = amps && amps.numbers ? amps.numbers[String(num)] : null;
  if (!spot) return {num, id: null, name: 'Nothing at No. ' + num, state: 'empty'};
  const row = spot.id ? (rows || []).find(r => r && r.id === spot.id) || null : null;
  if (!row && spot.what !== 'damaged' && snapListed(slots, num)) {
    const only = snapFloorOnly(slots, num, variant, amps), any = (slots.slots || []).find(x => x && x.idx === num);
    return {num, id: null, name: spot.name || (any && any.name) || 'Number ' + num, icon: spot.icon || '', state: only ? 'floor' : 'absent', row: null, floorOnly: true};
  }
  if (!row) return {num, id: spot.id || null, name: spot.name || 'Not in your library', state: 'unknown', row: null};
  const amp = amps.rows && amps.rows[row.id] ? amps.rows[row.id] : {versions: {}};
  const state = ((amp.versions || {})[variant] || {}).state || 'no', at = {num, id: row.id, name: row.name, icon: row.icon || '', row, amp, state};
  const table = typeof ampRuleTable === 'function' ? ampRuleTable(amps.held) : null;
  if ((state === 'floor' || state === 'old') && table && ampRuleLacks(table, num, variant)) {
    at.state = 'other';
    at.other = ampRuleMayUse(table, amp.num, variant) ? amp.num : null;
  }
  return at;
}
// A version's state at a number, in a few plain words: {words, cls: ok | warn | bad | dim}
function snapStateWords(state, variant, num, floorOnly) {
  const v = SNAP_V[variant] || variant;
  if (floorOnly) return state === 'floor' ? {words: 'On Floor, not in library', cls: 'ok'} : {words: 'No ' + v + ' (not in your library)', cls: 'bad'};
  if (state === 'floor' || state === 'old') return {words: v + ' on the Floor', cls: 'ok'};
  if (state === 'other') return {words: 'No ' + v + ' at No. ' + num, cls: 'warn'};
  if (state === 'pc' || state === 'bad') return {words: v + ' not sent yet', cls: 'warn'};
  if (state === 'going') return {words: v + ' on its way', cls: 'warn'};
  if (state === 'damaged' || state === 'damagedx') return {words: v + ' damaged', cls: 'bad'};
  if (state === 'make') return {words: 'No ' + v + ' yet', cls: 'warn'};
  if (state === 'noblock') return {words: 'No ' + v + ' block here', cls: 'dim'};
  if (state === 'empty') return {words: 'Nothing at No. ' + num, cls: 'bad'};
  if (state === 'unknown') return {words: 'Not in your library', cls: 'dim'};
  if (state === 'unread') return {words: 'Not read yet', cls: 'dim'};
  return {words: 'No ' + v + ' of this amp', cls: 'dim'};
}
// The list's rows: one per snapshot, {s, name, num, at (snapAt), words, cls, same (the amp of the row above), current}.
// variant: the version shown (the block's own, or the one a version change checks)
function snapAmpLines(read, names, current, amps, rows, variant, slots) {
  return read.numbers.map((num, s) => {
    const at = snapAt(amps, rows, num, variant, slots), w = snapStateWords(at.state, variant, num, at.floorOnly);
    return {s, name: (names || [])[s] || 'Snapshot ' + (s + 1), num, at, words: w.words, cls: w.cls,
            same: s > 0 && num !== null && num === read.numbers[s - 1], current: s === current};
  });
}
// The amps the snapshots use, in the order they first come: [{num, name, id, snapshots: [s]}]
function snapAmpsUsed(read, amps, rows, variant, slots) {
  const out = [];
  read.numbers.forEach((num, s) => {
    if (num === null) return;
    let a = out.find(x => x.num === num);
    if (!a) { const at = snapAt(amps, rows, num, variant, slots); a = {num, name: at.name, id: at.id, at, snapshots: []}; out.push(a); }
    a.snapshots.push(s);
  });
  return out;
}
const snapPlural = (n, one, more) => n + ' ' + (n === 1 ? one : more);
function snapSummary(read) {
  const known = read.numbers.filter(n => n !== null), amps = new Set(known).size;
  return snapPlural(amps, 'amp', 'amps') + ' in ' + snapPlural(read.numbers.length, 'snapshot', 'snapshots');
}
// The amp picker's groups for this block's version: floor (pick at once) and library (send first, or make first).
// [{id, name, icon, num, state, act: 'use' | 'send' | 'make' | 'none', words}]
function snapAmpChoices(amps, rows, variant, query, slots) {
  const q = String(query || '').trim().toLowerCase(), floor = [], library = [];
  // (the Floor's rule, amp_rule.js: only an amp whose number holds this block's version, never a lighter one it plays)
  const table = typeof ampRuleTable === 'function' ? ampRuleTable(amps && amps.held) : null;
  const offers = num => typeof ampRuleOffers !== 'function' || ampRuleOffers(table, num, variant);
  // (the amps only the Floor's own list knows, that this block plays: by their Floor name and number)
  const known = new Set((rows || []).filter(r => r && r.id).map(r => r.id));
  for (const slot of (slots && slots.state === 'read' && slots.slots) || []) {
    if (!slot || (slot.id && known.has(slot.id)) || !snapFloorOnly(slots, slot.idx, variant, amps) || slot.variant !== variant || !offers(slot.idx)) continue;
    const spot = amps && amps.numbers ? amps.numbers[String(slot.idx)] : null;
    if (spot && spot.id && known.has(spot.id)) continue;
    const name = String((spot && spot.name) || slot.name || 'Number ' + slot.idx);
    if (q && !name.toLowerCase().includes(q) && String(slot.idx) !== q) continue;
    if (floor.some(x => x.num === slot.idx)) continue;
    floor.push({id: null, name, icon: (spot && spot.icon) || slot.icon || '', num: slot.idx, state: 'floor', act: 'use', words: 'No. ' + slot.idx + ' · not in library', floorOnly: true});
  }
  const numOf = id => { const r = amps && amps.rows ? amps.rows[id] : null; return r && Number.isInteger(r.num) ? r.num : null; };
  for (const row of rows || []) {
    if (!row || !row.id || (q && !String(row.name).toLowerCase().includes(q) && String(numOf(row.id)) !== q)) continue;
    const amp = amps && amps.rows ? amps.rows[row.id] : null, num = numOf(row.id);
    const state = amp ? ((amp.versions || {})[variant] || {}).state || 'no' : 'no';
    const item = {id: row.id, name: row.name, icon: row.icon || '', num, state, act: 'none', words: ''};
    if (num !== null && (state === 'floor' || state === 'old') && offers(num)) { item.act = 'use'; item.words = 'No. ' + num; floor.push(item); continue; }
    if (num !== null && (state === 'floor' || state === 'old')) { item.words = 'No ' + SNAP_V[variant] + ' at No. ' + num + ' on the Floor'; library.push(item); continue; }
    if (['pc', 'bad', 'damaged'].includes(state)) { item.act = 'send'; item.words = 'Not on the Floor'; }
    else if (state === 'make') { item.act = 'make'; item.words = 'No ' + SNAP_V[variant] + ' yet: Make (' + (SNAP_MAKE[variant] || 'a few min') + ')'; }
    else if (state === 'going') item.words = 'On its way';
    else if (state === 'noblock') item.words = 'No ' + SNAP_V[variant] + ' block here';
    else if (state === 'damagedx') item.words = 'Damaged, not on this PC';
    else item.words = 'No ' + SNAP_V[variant] + ' of this amp';
    library.push(item);
  }
  floor.sort((a, b) => a.num - b.num);
  const rank = {send: 0, make: 1, none: 2};
  library.sort((a, b) => rank[a.act] - rank[b.act] || String(a.name).localeCompare(String(b.name)));
  return {floor, library};
}
// What "Send and use" sends: the amp's own number (or the next free one) and the block's version, with its A2 Lite
// first when that is still to go (every build plays it). {num, variants} or null (nothing sendable)
function snapSendPlan(amp, variant, nextFree) {
  const state = v => ((amp && amp.versions || {})[v] || {}).state || 'no';
  const sendable = v => ['pc', 'bad', 'damaged'].includes(state(v));
  if (!sendable(variant)) return null;
  const num = amp && Number.isInteger(amp.num) ? amp.num : Number.isInteger(nextFree) ? nextFree : null;
  if (num === null) return null;
  const variants = SNAP_ORDER.filter(v => v === variant || (v === 'original' && sendable('original')));
  return {num, variants};
}
// The version check before a block changes version (decision 3): one line per amp the snapshots use, with what it needs
// for that version. {lines: [{num, id, name, row, state, act: ok | send | make | going | none, words}], ready, doable}
function snapVersionCheck(read, amps, rows, variant, slots) {
  const lines = snapAmpsUsed(read, amps, rows, variant, slots).map(a => {
    const s = a.at.state, line = {num: a.num, id: a.id, name: a.name, row: a.at.row || null, state: s, act: 'none', words: '', snapshots: a.snapshots};
    if (s === 'floor' || s === 'old') { line.act = 'ok'; line.words = 'on the Floor'; }
    else if (s === 'other' && a.at.other) { line.other = a.at.other; line.words = SNAP_V[variant] + ' is No. ' + a.at.other; }
    else if (['pc', 'bad', 'damaged'].includes(s)) { line.act = 'send'; line.words = 'Send'; }
    else if (s === 'make') { line.act = 'make'; line.words = 'Make (' + (SNAP_MAKE[variant] || 'a few min') + ')'; }
    else if (s === 'going') { line.act = 'going'; line.words = 'Sending…'; }
    else if (a.at.floorOnly) line.words = 'Not on the Floor: needs an amp in your library';
    else line.words = snapStateWords(s, variant, a.num).words;
    return line;
  });
  const unread = read.numbers.some(n => n === null);
  return {lines, ready: !unread && lines.length > 0 && lines.every(l => l.act === 'ok'), doable: !unread && lines.every(l => ['ok', 'send', 'make', 'going'].includes(l.act))};
}
// The knobs a put-back looks at: every key snapshots moved before (the Model included), and the block's on / off
const snapMovedKeys = before => Object.keys((before && before.controls) || {}).filter(k => before.controls[k] && before.controls[k].controller === SNAP_BY);
// What to write so that the block is as `before` was (after a version change, or Put back): the controllers of the
// keys snapshots moved before and do not now (back to Snapshots), and per snapshot the values of those keys (and the
// on / off) that differ from `before`. Nothing else: a knob the same in every snapshot is never in it (decision 4).
// {controllers: {key: 19}, steps: [{snapshot, values}]}
function snapRestorePlan(before, after, count) {
  const keys = snapMovedKeys(before), controllers = {}, steps = [];
  for (const key of keys) {
    const now = after && after.controls ? after.controls[key] : null;
    if (!now || now.controller !== SNAP_BY) controllers[key] = SNAP_BY;
  }
  const n = Math.max(0, Math.min(8, count | 0));
  for (let s = 0; s < n; s++) {
    const was = (before.snapshots || [])[s] || {}, is = ((after && after.snapshots) || [])[s] || {}, values = {};
    for (const key of keys) {
      const b = (was.values || {})[key];
      if (b === undefined || b === null || typeof b === 'object') continue;
      const a = (is.values || {})[key];
      if (controllers[key] || !snapSame(a, b)) values[key] = key === SNAP_MODEL ? Math.round(b) : b;
    }
    if (typeof was.on === 'boolean' && is.on !== was.on) values['@enabled'] = was.on;
    if (Object.keys(values).length) steps.push({snapshot: s, values});
  }
  return {controllers, steps};
}
// What does not read back as `before` had it: [{key, snapshot (null: its controller)}]. plain: the knobs the same in
// every snapshot, {key: value before}, compared with the block's values now (state.values; a version change keeps
// them in its own undo step, target_binding setModelCapture keep).
function snapLeft(before, after, count, plain, valuesNow) {
  const left = [], plan = snapRestorePlan(before, after, count);
  for (const key of Object.keys(plan.controllers)) left.push({key, snapshot: null});
  for (const step of plan.steps) for (const key of Object.keys(step.values)) if (!(key in plan.controllers)) left.push({key, snapshot: step.snapshot});
  for (const [key, value] of Object.entries(plain || {})) {
    const now = (valuesNow || {})[key];
    if (now !== undefined && !snapSame(now, value)) left.push({key, snapshot: 'all'});
  }
  return left;
}
// left in plain words: "the amp in Solo and Lead; Bass in Edge". label(key) -> the knob's name, names: snapshots'
function snapLeftWords(left, label, names) {
  const byKey = new Map();
  for (const l of left) { if (!byKey.has(l.key)) byKey.set(l.key, []); byKey.get(l.key).push(l.snapshot); }
  const list = xs => xs.length > 1 ? xs.slice(0, -1).join(', ') + ' and ' + xs[xs.length - 1] : xs[0] || '';
  const parts = [];
  for (const [key, where] of byKey) {
    const what = key === SNAP_MODEL ? 'the amp' : key === '@enabled' ? 'on / off' : label(key);
    if (where.includes(null)) parts.push(what + ' per snapshot');
    else if (where.includes('all')) parts.push(what);
    else parts.push(what + ' in ' + list(where.map(s => (names || [])[s] || 'snapshot ' + (s + 1))));
  }
  return parts.join('; ');
}
// The Model's steps to set `num` in `targets` (other than where it is already): a copy or "Use in all snapshots"
function snapCopySteps(read, num, targets) {
  return targets.filter(s => read.numbers[s] !== num).map(s => ({snapshot: s, values: {[SNAP_MODEL]: num}}));
}
// The steps that put the Model of `touched` snapshots back to `numbers` (Put back of a copy)
function snapBackSteps(numbers, touched) {
  return touched.filter(s => snapNumber(numbers[s]) !== null).map(s => ({snapshot: s, values: {[SNAP_MODEL]: numbers[s]}}));
}
// The warning before a job that steps through snapshots (decision 6)
function snapStepWords(steps, current, names) {
  const away = steps.filter(s => s.snapshot !== current).length;
  const back = (names || [])[current] || 'snapshot ' + (current + 1);
  return 'Sets ' + snapPlural(steps.length, 'snapshot', 'snapshots') + '. The Floor steps through ' + (away === 1 ? 'it' : 'them') +
    ' for about ' + Math.max(SNAP_SECONDS, away * SNAP_SECONDS) + ' seconds and comes back to ' + back + '.';
}
// A job's state from a reading (state.snapJob: focus_view.js): 'running' | 'over' | null (not this job's)
function snapJobSeen(seen, token) {
  if (!seen || seen.token !== token) return null;
  return seen.done ? 'over' : 'running';
}
// A block whose amp per snapshot went off by itself (the Floor's Version knob changes the type and does not keep the
// snapshot link: helix-floor version_knob.py): before {preset, model, on, assign}, now the same of this reading
function snapLinkDropped(before, now) {
  return !!(before && now && before.on && !now.on && before.preset === now.preset && before.model !== now.model);
}

// ---- the page ----------------------------------------------------------------------------------------------------------
const SNAP_CSS = `
.sa { border: 1px solid var(--line); border-radius: 10px; background: var(--panel); display: grid; min-width: 0; --c: 176 112 224; }
.sa-h { display: flex; align-items: center; gap: 12px; padding: 10px 14px; border-bottom: 1px solid var(--line); min-width: 0; }
.sa-h b { font-weight: 600; white-space: nowrap; } .sa-h .sum { color: var(--dim); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; flex: 1 1 auto; }
.sa-sw { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--ink); background: none; border: 0; padding: 0; cursor: pointer; white-space: nowrap; flex: none; font: inherit; }
.sa-sw i { width: 30px; height: 17px; border-radius: 9px; background: #3a3f4b; position: relative; flex: none; }
.sa-sw i::after { content: ''; position: absolute; left: 2px; top: 2px; width: 13px; height: 13px; border-radius: 50%; background: #c8ccd4; transition: left .12s; }
.sa-sw[aria-checked=true] i { background: #b070e0; } .sa-sw[aria-checked=true] i::after { left: 15px; background: #fff; }
.sa-sw:disabled { cursor: not-allowed; color: var(--faint); } .sa-sw:focus-visible { outline: 2px solid #b070e0; outline-offset: 2px; border-radius: 6px; }
.sa-r { display: grid; grid-template-columns: 18px minmax(64px, 1fr) 28px minmax(110px, 2.2fr) 48px minmax(120px, 1.7fr) auto; gap: 8px; align-items: center; min-height: 33px; padding: 0 10px 0 14px; border-top: 1px solid #1d2027; font-size: 12.5px; }
.sa-r:first-of-type { border-top: 0; }
.sa-r .i { color: var(--faint); } .sa-r .sn { display: flex; align-items: center; gap: 7px; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sa-r .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--led, #6b7280); flex: none; }
.sa-r .pic { width: 26px; height: 20px; border: 1px dashed #4a4f5b; border-radius: 4px; display: grid; place-items: center; overflow: hidden; }
.sa-r .pic img { width: 24px; height: 18px; object-fit: contain; }
.sa-r .an { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; } .sa-r .no { color: var(--dim); white-space: nowrap; }
.sa-r .vs { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; color: var(--dim); }
.sa-r .vs i { width: 8px; height: 8px; border-radius: 2px; background: var(--pip, #6fa8dc); flex: none; } .sa-r .vs.warn { color: #f0c94a; } .sa-r .vs.warn i { background: transparent; box-shadow: inset 0 0 0 1.5px #f0c94a; }
.sa-r .vs.bad { color: #ff8a80; } .sa-r .vs.bad i { background: transparent; box-shadow: inset 0 0 0 1.5px #ff8a80; } .sa-r .vs.dim i { background: #3d424d; }
.sa-r.same .an, .sa-r.same .no { color: var(--dim); font-weight: 400; }
.sa-r.cur { background: rgb(176 112 224 / .1); box-shadow: inset 2px 0 0 #b070e0; } .sa-r.cur .sn b { color: var(--ink); }
.sa-r .btn.sm { height: 26px; padding: 0 10px; font-size: 12px; display: inline-flex; align-items: center; gap: 5px; }
.sa-r .btn.sm svg { width: 10px; height: 10px; }
.sa-off { padding: 10px 14px; color: var(--dim); font-size: 12.5px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; } .sa-off b { color: var(--ink); font-weight: 600; }
.sa-note { color: var(--faint); font-size: 12px; margin: 0; padding: 2px 2px 0; }
.sa-say { margin: 0; padding: 8px 14px; border-top: 1px solid var(--line); font-size: 12.5px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; line-height: 1.4; }
.vsw-box .sa-say { padding: 0; border-top: 0; font-size: 12px; } .sa-say.problem { color: #f0c94a; } .sa-say.refused { color: #ff8a80; } .sa-say.busy { color: #c99cf0; } .sa-say .btn.sm { height: 24px; padding: 0 10px; font-size: 12px; }
.sa-keep { padding: 10px 14px; border-top: 1px solid var(--line); display: grid; gap: 8px; font-size: 12.5px; }
.sa-keep .opts { display: flex; gap: 6px; flex-wrap: wrap; } .sa-keep small { color: var(--faint); }
.sa-pop { position: fixed; z-index: 40; width: 354px; max-height: min(440px, 70vh); overflow-y: auto; background: #15171c; border-radius: 10px; box-shadow: 0 0 0 1px #3a3f4b, 0 18px 40px rgb(0 0 0 / .6); padding: 6px; scrollbar-width: thin; display: grid; gap: 2px; }
.sa-pop input.q { height: 32px; border-radius: 7px; border: 1px solid #3a3f4b; background: #0f1115; color: var(--ink); padding: 0 10px; font: inherit; margin-bottom: 4px; }
.sa-pop .g { color: var(--faint); font-size: 11px; letter-spacing: .04em; text-transform: uppercase; padding: 6px 8px 2px; }
.sa-pop [role=option] { display: flex; justify-content: space-between; gap: 10px; align-items: center; width: 100%; min-height: 30px; padding: 0 8px; border-radius: 6px; text-align: left; color: var(--ink); background: none; border: 0; font: inherit; font-size: 12.5px; cursor: pointer; }
.sa-pop [role=option] b { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; } .sa-pop [role=option] span { color: var(--dim); white-space: nowrap; flex: none; }
.sa-pop [role=option].warn span { color: #f0c94a; } .sa-pop [role=option][aria-disabled=true] { color: var(--dim); cursor: default; }
.sa-pop [role=option]:hover:not([aria-disabled=true]), .sa-pop [role=option]:focus-visible, .sa-pop [role=option].on { background: rgb(176 112 224 / .16); outline: none; }
.sa-pop .ask { border: 1px solid #3a3f4b; border-radius: 8px; padding: 10px; display: grid; gap: 6px; font-size: 12.5px; line-height: 1.4; background: #1a1d23; margin: 2px 0; }
.sa-pop .ask small { color: var(--dim); font-size: 12px; } .sa-pop .ask .btnrow { justify-content: flex-end; }
.sa-pop .more { border-top: 1px solid var(--line); margin-top: 4px; padding-top: 4px; display: grid; gap: 2px; }
.sa-pop .copy { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px 10px; padding: 4px 8px; font-size: 12.5px; }
.sa-pop .copy label { display: flex; gap: 6px; align-items: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .sa-pop .copy input { accent-color: #b070e0; margin: 0; }
.sa-side { display: grid; gap: 4px; } .sa-side .r { display: grid; grid-template-columns: 26px minmax(0, 1fr) auto; gap: 8px; align-items: baseline; font-size: 12.5px; }
.sa-side .r .n { color: var(--dim); } .sa-side .r b { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .sa-side .r small { color: var(--dim); font-size: 11px; white-space: nowrap; }
.sa-check { border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; display: grid; gap: 7px; font-size: 12.5px; background: #15171c; }
.sa-check h6 { margin: 0; font-size: 13px; font-weight: 600; }
.sa-check .l { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; min-height: 24px; }
.sa-check .l b { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .sa-check .l em { font-style: normal; color: var(--dim); font-size: 11.5px; }
.sa-check .l em.warn { color: #f0c94a; } .sa-check .btn.sm { height: 26px; padding: 0 10px; font-size: 12px; }
.sa-check p { margin: 0; color: var(--dim); font-size: 12px; line-height: 1.4; } .sa-check .btnrow { justify-content: flex-end; flex-wrap: wrap; }
`;
if (typeof document !== 'undefined' && document.head && !document.getElementById('snapAmpsStyle')) {
  const style = document.createElement('style'); style.id = 'snapAmpsStyle'; style.textContent = SNAP_CSS; document.head.append(style);
}
const SNAP_CARET = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';

let snapJobNow = null;      // the job asked: {token, kind, dsp, id, phase, before, at, ...}
let snapSaid = null;        // what the last job left to say on its block: {dsp, id, kind: done | problem | refused, text, back}
let snapCheck = null;       // a version change being checked: {dsp, id, to (variant), auto, making: {id: at}, sent: {id: at}}
let snapPop = null;         // the amp list open on a row: {dsp, id, s, ask: item | null, copy: Set | null, query}
let snapSendUse = null;     // an amp sent to be used in a snapshot once it is there: {dsp, id, s, rowId, num, variant, at}
let snapKeep = null;        // turning it off: {dsp, id, keep: number}
let snapSeen = {};          // per block "dsp:id": the last reading {preset, model, on, assign}, for snapLinkDropped
let snapRow = null;         // a one-amp block's version change by the Version row, "dsp:id": its progress and outcome show there
let snapPresetSeen = '';    // the preset of the last reading: what was said (and its Put back) is not for another preset
let snapTokens = 0;
const snapToken = () => 'sa' + Date.now().toString(36) + '-' + (++snapTokens);
const snapKey = block => block.dsp + ':' + block.id;
// The number a NAM block plays: a Lite block's slot, the NAM A2 Full's Model (fullModel, focus_view.js)
const snapPlays = block => snapNumber(block.model === SNAP_FULL_BLOCK ? block.fullModel : block.slot);
const snapOf = (x, block) => !!(x && block && x.dsp === block.dsp && x.id === block.id);
const snapCount = () => Math.min(8, ((typeof state !== 'undefined' && state && state.snapshots) || []).length);
const snapNames = () => ((typeof state !== 'undefined' && state && state.snapshots) || []).slice(0, 8);
const snapNow = () => (typeof state !== 'undefined' && state && Number.isInteger(state.snapshot) ? state.snapshot : null);
const snapPreset = () => (typeof state !== 'undefined' && state && state.preset ? state.preset.setlist + ':' + state.preset.number : '');
const snapAssign = block => (typeof state !== 'undefined' && state && state.assign && state.assign.dsp === block.dsp && state.assign.id === block.id ? state.assign : null);
// The Floor's version rule for this block and a version v (amp_rule.js, the launcher's amp_version_rule): the eight
// snapshots' saved amps, the one playing with its live amp and Snapshot Edits (Floor settings), the Model's EXP /
// footswitch min and max. {check, plan (the put-current action's steps, or null), amp (the edited snapshot's amp)}
function snapRule(block, v) {
  if (typeof ampRuleCheck !== 'function') return null;
  const assign = snapAssign(block), model = ((assign && assign.controls) || {})[SNAP_MODEL] || {};
  const table = ampRuleTable(typeof lib !== 'undefined' && lib && lib.amps ? lib.amps.held : null);
  const amps = Array.from({length: 8}, (_, s) => { const x = assign && Array.isArray(assign.snapshots) ? assign.snapshots[s] : null; return x && x.values ? x.values[SNAP_MODEL] : null; });
  const amp = snapPlays(block);
  const check = ampRuleCheck(v, {amps, table, perSnapshot: model.controller === SNAP_BY, playing: snapNow(), live: amp,
    snapshotEdits: ampRuleSnapshotEdits(typeof options !== 'undefined' && options ? options.floorSettings : null),
    controllers: (() => { const p = ((typeof catalog !== 'undefined' && catalog && catalog.models && catalog.models[block.model] || {}).params || []).find(x => x.id === SNAP_MODEL) || {};
                          return ampRuleControllers(model, p.min, p.max); })()});
  return {check, plan: ampRulePutPlan(v, check, table, amp), amp};
}
// Global Settings > Snapshot Edits = Discard: the Floor forgets a snapshot's changes as soon as another snapshot is
// recalled, unless the preset was saved. A job over several snapshots then leaves none of its values, and a version
// change (HX Edit gives every snapshot the playing amp, then the job puts the others back) would wipe the other
// snapshots' amps: seen on a Floor 2026-12-23. So neither is started; not read: as before, the reading after it tells.
const snapForgets = () => typeof ampRuleSnapshotEdits === 'function' && ampRuleSnapshotEdits(typeof options !== 'undefined' && options ? options.floorSettings : null) === 'Discard';
const SNAP_FORGETS = 'This Floor forgets a snapshot\u2019s changes when you leave it (Snapshot Edits is on Discard)';
function snapForgetsSay(block, steps) {
  const now = snapNow();
  if (!snapForgets() || !(steps || []).some(x => x.snapshot !== now)) return false;
  snapPop = null;
  snapSaid = {dsp: block.dsp, id: block.id, kind: 'refused', text: SNAP_FORGETS + ', so this cannot be done over several snapshots. Nothing was changed. Set Snapshot Edits to Recall in Settings first.'};
  snapRedraw();
  return true;
}
// Would a version change lose what another snapshot has? Any value snapshots move that is not the playing one's.
// live: the playing snapshot's values now ({key: value}), else as saved.
function snapSwitchLoses(assign, now, live) {
  const at = s => ((((assign || {}).snapshots || [])[s] || {}).values) || {};
  return snapMovedKeys(assign).some(key => {
    const here = live && live[key] !== undefined && live[key] !== null ? live[key] : at(now)[key];
    return ((assign || {}).snapshots || []).some((_, s) => s !== now && at(s)[key] !== undefined && at(s)[key] !== null && !snapSame(at(s)[key], here));
  });
}
const snapLiveValues = block => ({...((typeof state !== 'undefined' && state && state.values) || {}), [SNAP_MODEL]: snapPlays(block)});
// A block's assignments as the player has them now. HX Edit's record of the snapshot that is on may still have the
// values of when it was recalled, so what plays now goes over it (the grid shows it so too); set (the state before a
// switch): also what was set in the grid in another snapshot and is not in the record yet (workbench.html snapHeld).
function snapPlaying(block, assign, keys, set) {
  const out = JSON.parse(JSON.stringify(assign)), now = snapNow(), live = snapLiveValues(block);
  (Array.isArray(out.snapshots) ? out.snapshots : []).forEach((snap, s) => {
    if (!snap) return;
    const mine = key => (s === now ? key === '@enabled' ? block.enabled : live[key]
                                   : set && typeof snapHeld !== 'undefined' ? snapHeld.get(snapKey(block) + ':' + s + ':' + key) : undefined);
    for (const key of keys) { const v = mine(key); if (typeof v === 'number' || typeof v === 'boolean') snap.values = {...(snap.values || {}), [key]: v}; }
    if (typeof snap.on === 'boolean' && typeof mine('@enabled') === 'boolean') snap.on = mine('@enabled');
  });
  return out;
}
const snapSwitchForgets = block => snapForgets() && snapSwitchLoses(snapAssign(block), snapNow(), snapLiveValues(block));
// The one action with a refusal: the amp of the snapshot being edited put on every blocking snapshot (warned first, as
// any job over several snapshots), after which the version change goes through. The switch is the job's own (job.then:
// this block, its model, the preset, the version confirmed): it goes only when that job ends whole on that block in that
// preset (snapVerify); a preset change, another block, a time-out or a failed step ends the job and the switch with it.
async function snapPutCurrent(block, v, plan) {
  const st = snapState(block), now = snapNow();
  if (!st || !plan || !plan.length || snapBusy(block) || now === null || snapForgetsSay(block, plan)) return false;
  if (typeof confirmBox === 'function' && !(await confirmBox(snapStepWords(plan, now, snapNames()) + ' Then the block switches to ' + SNAP_V[v] + '.', 'Put it there and switch'))) return false;
  snapAsk(block, 'bulk', {steps: plan, back: true}, {before: {numbers: st.read.numbers.slice()}, touched: plan.map(x => x.snapshot), num: plan[0].values[SNAP_MODEL],
                                                     then: {to: v, model: block.model}});
  return true;
}
// The amp list's box on the page follows snapPop: whatever ends it (a Change, a job, a reading, another block), the box
// goes with it, not only a click inside it
let snapPopShown = null;      // {box, away}
function snapPopClose() {
  const shown = snapPopShown;
  snapPopShown = null;
  if (!shown) return;
  if (shown.box && shown.box.remove) shown.box.remove();
  if (typeof removeEventListener === 'function') removeEventListener('pointerdown', shown.away, true);
}
function snapPopSync() {
  if (!snapPopShown) return;
  const sel = typeof state !== 'undefined' && state && state.selected;
  if (!snapPop || (snapJobNow && snapOf(snapJobNow, snapPop)) || !sel || sel.dsp !== snapPop.dsp || sel.id !== snapPop.id) { snapPop = null; snapPopClose(); }
}
const snapRedraw = () => { snapPopSync(); if (typeof shownPanel !== 'undefined') shownPanel = ''; if (typeof drawPanel === 'function' && typeof catalog !== 'undefined' && catalog && state) drawPanel(); };
const snapKeys = block => ((typeof catalog !== 'undefined' && catalog && catalog.models && catalog.models[block.model] || {}).params || []).map(p => p.id);
const snapLabel = block => key => { const p = ((catalog && catalog.models && catalog.models[block.model] || {}).params || []).find(x => x.id === key); return p ? p.name : key; };
// The block this applies to: a NAM Lite kind block of a version Floor's library (amp_send.js ampCapture), or the Full
// (refused): {kind: 'lite' | 'full', on: ampCapture's answer} or null
function snapBlockKind(block) {
  if (!block || typeof ampCapture !== 'function') return null;
  const on = ampCapture(block);
  if (!on) return null;
  return {kind: block.model === SNAP_FULL_BLOCK ? 'full' : SNAP_LITE.includes(block.model) ? 'lite' : null, on};
}
function snapState(block) {
  const kind = snapBlockKind(block);
  if (!kind || !kind.kind) return null;
  const assign = snapAssign(block), read = snapAmpRead(assign, block, snapCount(), snapNow());
  return {kind: kind.kind, on: kind.on, variant: SNAP_ENGINES[block.model], assign, read, amps: lib.amps, rows: lib.rows || [],
          slots: (typeof ampFloorList === 'function' ? ampFloorList(lib.storeSlots, lib.amps) : lib.storeSlots) || null};
}
// Whether the block plays an amp per snapshot (amp_send.js asks: its Version row, its panel)
function snapAmpsOn(block) { const s = snapState(block); return !!(s && s.read.on); }
const snapBusy = block => !!(snapJobNow && snapOf(snapJobNow, block));

// ---- asking jobs ----------------------------------------------------------------------------------------------------------
function snapAsk(block, kind, job, extra) {
  snapRow = null;
  const token = snapToken();
  snapJobNow = {token, kind, dsp: block.dsp, id: block.id, phase: 'job', at: Date.now(), preset: snapPreset(), ...extra};
  snapSaid = null;
  ask('snapJob', {dsp: block.dsp, id: block.id, token, controllers: job.controllers || {}, steps: job.steps || [], back: job.back === true});
  snapRedraw();
  return token;
}
// Turn it on: the Model's controller becomes Snapshots; nothing else is written (the reading after it says whether
// every snapshot kept the amp playing; open question: HX Edit may copy it into each, or keep older values)
function snapTurnOn(block) {
  const s = snapState(block);
  if (!s || s.kind !== 'lite' || s.read.on || snapBusy(block)) return false;
  snapAsk(block, 'on', {controllers: {[SNAP_MODEL]: SNAP_BY}}, {playing: snapPlays(block)});
  return true;
}
// Turn it off, keeping `num`: the controller back to None, then that number written where the player is
function snapTurnOff(block, num) {
  const s = snapState(block);
  if (!s || !s.read.on || snapBusy(block) || snapNumber(num) === null) return false;
  const now = snapNow();
  snapKeep = null;
  const steps = num !== snapPlays(block) && now !== null ? [{snapshot: now, values: {[SNAP_MODEL]: num}}] : [];
  snapAsk(block, 'off', {controllers: {[SNAP_MODEL]: 0}, steps}, {keep: num, before: {numbers: s.read.numbers.slice()}});
  return true;
}
// Change on a row: the Floor goes to that snapshot (the player hears it) and its amp is set there; one undo step
function snapChange(block, s, num) {
  const st = snapState(block);
  if (!st || !st.read.on || snapBusy(block) || snapNumber(num) === null) return false;
  snapPop = null;
  snapAsk(block, 'change', {steps: [{snapshot: s, values: {[SNAP_MODEL]: num}}], back: false}, {s, num});
  return true;
}
// A bulk job on the Model (Use in all snapshots, Copy to): warned first, back to the snapshot the player was on
async function snapBulk(block, num, targets) {
  const st = snapState(block), now = snapNow();
  if (!st || !st.read.on || snapBusy(block) || now === null) return false;
  const steps = snapCopySteps(st.read, num, targets);
  snapPop = null;
  if (!steps.length) { snapSaid = {dsp: block.dsp, id: block.id, kind: 'done', text: 'Those snapshots play that amp already.'}; snapRedraw(); return false; }
  if (snapForgetsSay(block, steps)) return false;
  if (typeof confirmBox === 'function' && !(await confirmBox(snapStepWords(steps, now, snapNames()), steps.length === 1 ? 'Set it' : 'Set them'))) { snapRedraw(); return false; }
  snapAsk(block, 'bulk', {steps, back: true}, {before: {numbers: st.read.numbers.slice()}, touched: steps.map(x => x.snapshot), num});
  return true;
}
// Put back: the state before the last job on this block (a version change: its type first, then the snapshots)
async function snapPutBack(block, back) {
  if (!back || snapBusy(block)) return false;
  const now = snapNow();
  if (back.kind === 'numbers') {
    const steps = snapBackSteps(back.numbers, back.touched);
    if (!steps.length || snapForgetsSay(block, steps)) return false;
    if (typeof confirmBox === 'function' && !(await confirmBox(snapStepWords(steps, now, snapNames()), 'Put back'))) return false;
    snapAsk(block, 'putback', {steps, back: true}, {before: {numbers: back.numbers.slice()}, touched: back.touched});
    return true;
  }
  if (back.kind === 'block') {
    if (typeof confirmBox === 'function' && !(await confirmBox('Put the block back as it was: ' + SNAP_V[SNAP_ENGINES[back.model]] + ', with every snapshot’s amp and values. The Floor steps through the snapshots for a few seconds and comes back to ' + (snapNames()[now] || 'this snapshot') + '. Turn down first.', 'Put back'))) return false;
    snapSwitch(block, back.model, back);
    return true;
  }
  return false;
}
// A version change (or a Put back of one): the type changed through the Version row's own ask (focus_view.checked_version
// checks every amp the snapshots use), then the snapshots put back as `before` had them, then read back
function snapSwitch(block, engine, before, put) {
  const assign = snapAssign(block);
  if (!assign || snapBusy(block)) return false;
  if (before ? snapForgets() && snapSwitchLoses(before.assign, snapNow()) : snapSwitchForgets(block)) {
    snapCheck = null;
    const what = snapPerSnapshot((before || {assign}).assign) ? 'amps' : 'values';
    snapSaid = {dsp: block.dsp, id: block.id, kind: 'refused', text: SNAP_FORGETS + ', so the other snapshots would lose their ' + what + '. Nothing was switched. Set Snapshot Edits to Recall in Settings first.'};
    snapRedraw();
    return false;
  }
  const keep = before || {kind: 'block', model: block.model, slot: snapPlays(block), assign: snapPlaying(block, assign, snapMovedKeys(assign), true), plain: snapPlain(block, assign)};
  snapCheck = null; snapSaid = null;
  snapJobNow = {token: null, kind: before ? 'putback' : 'version', dsp: block.dsp, id: block.id, phase: 'switching', at: Date.now(), preset: snapPreset(), to: engine, before: keep,
                put: put || null};
  if (engine !== block.model) ask('version', {dsp: block.dsp, id: block.id, slot: snapPlays(block), engine});
  else snapAfterSwitch(block);
  snapRedraw();
  return true;
}
// The block's plain knobs (the same in every snapshot) and their values now: a version change must leave them as they are
function snapPlain(block, assign) {
  const out = {}, controls = (assign && assign.controls) || {}, values = (typeof state !== 'undefined' && state && state.values) || {};
  for (const key of snapKeys(block)) {
    if (key === SNAP_MODEL || (controls[key] && controls[key].controller === SNAP_BY)) continue;
    if (typeof values[key] === 'number' || typeof values[key] === 'boolean') out[key] = values[key];
  }
  return out;
}
function snapAfterSwitch(block) {
  const job = snapJobNow, assign = snapAssign(block);
  if (!job || !assign) return;
  const plan = snapRestorePlan(job.before.assign, snapPlaying(block, assign, snapMovedKeys(job.before.assign)), snapCount());
  // (a knob the new type does not have is left out, so the rest goes through; snapVerify says it did not come back)
  const has = new Set(snapKeys(block)), drop = values => { for (const key of Object.keys(values)) if (key !== '@enabled' && !has.has(key)) delete values[key]; };
  drop(plan.controllers); plan.steps.forEach(step => drop(step.values));
  plan.steps = plan.steps.filter(step => Object.keys(step.values).length);
  if (!plan.steps.length && !Object.keys(plan.controllers).length) { job.phase = 'verify'; snapVerify(block); return; }
  const token = snapToken();
  Object.assign(job, {token, phase: 'job', at: Date.now()});
  ask('snapJob', {dsp: block.dsp, id: block.id, token, controllers: plan.controllers, steps: plan.steps, back: true});
}
// After a job: the block read back and compared with what it should be; said plainly, with Put back
function snapVerify(block) {
  const job = snapJobNow;
  if (!job) return;
  // (the reading is another block's, another one being selected: this block's snapshots are not judged from it; the
  // job waits for a reading of this block, then says it could not check them, never "Not set")
  if (!snapAssign(block)) {
    if (job.phase !== 'verify') Object.assign(job, {phase: 'verify', at: Date.now()});
    if (Date.now() - job.at <= SNAP_JOB_MS) return;
    snapJobNow = null;
    snapSaid = snapUnchecked(job);
    return;
  }
  snapJobNow = null;
  const assign = snapAssign(block), names = snapNames(), read = snapAmpRead(assign, block, snapCount(), snapNow());
  const say = (kind, text, back) => { snapSaid = {dsp: block.dsp, id: block.id, kind, text, back: back || null}; };
  if (job.kind === 'on') {
    const playing = job.playing, other = read.numbers.map((n, s) => n !== playing ? s : -1).filter(s => s >= 0);
    if (!read.on) say('refused', 'HX Edit did not turn Amp per snapshot on.');
    else if (other.length && playing !== null) say('problem', snapPlural(other.length, 'snapshot plays', 'snapshots play') + ' another amp: ' + other.map(s => names[s] || 'snapshot ' + (s + 1)).join(', ') + '.', {kind: 'useAll', num: playing});
    else snapSaid = null;
    return;
  }
  if (job.kind === 'off') {
    if (read.on) say('refused', 'HX Edit did not turn Amp per snapshot off.');
    else if (snapPlays(block) !== job.keep) say('problem', 'The block plays No. ' + snapPlays(block) + ', not No. ' + job.keep + '.');
    else snapSaid = null;
    return;
  }
  if (job.kind === 'change') {
    const n = job.s === snapNow() ? snapPlays(block) : read.numbers[job.s];
    if (job.failed && job.failed.length) say('refused', 'Not changed in ' + (names[job.s] || 'that snapshot') + ': HX Edit did not ' + (job.failed[0].why === 'not-landed' ? 'reach that snapshot.' : 'take the amp.'));
    else if (n !== job.num) say('problem', 'The amp in ' + (names[job.s] || 'that snapshot') + ' reads No. ' + (n === null ? '?' : n) + ', not No. ' + job.num + '. Check it on the Floor.');
    else snapSaid = null;
    return;
  }
  if (job.kind === 'bulk' || (job.kind === 'putback' && job.before && job.before.numbers)) {
    const want = job.kind === 'bulk' ? s => job.num : s => job.before.numbers[s];
    const bad = job.touched.filter(s => read.numbers[s] !== want(s));
    const back = job.kind === 'bulk' ? {kind: 'numbers', numbers: job.before.numbers, touched: job.touched} : null;
    if (job.then) {
      // (the put-current action: the switch confirmed for this block goes only after the whole put, and if the rule lets it)
      const to = SNAP_V[job.then.to], put = snapPutWords(job, names);
      if (bad.length) { say('problem', 'Not set in ' + bad.map(s => names[s] || 'snapshot ' + (s + 1)).join(', ') + '. ' + put + ' The block was not switched to ' + to + '.', back); return; }
      const rule = block.model === job.then.model ? snapRule(block, job.then.to) : null;
      if (!rule || !rule.check.ok) { say('problem', put + ' The block was not switched to ' + to + (rule ? ': ' + rule.check.text + '.' : ': it changed meanwhile.'), back); return; }
      snapSwitch(block, SNAP_VERSION_BLOCK[job.then.to], undefined, {words: put, back});
      return;
    }
    if (bad.length) say('problem', 'Not set in ' + bad.map(s => names[s] || 'snapshot ' + (s + 1)).join(', ') + '. The others are.', back);
    else say('done', job.kind === 'bulk' ? 'Done.' : 'Put back.', back);
    return;
  }
  // a version change, or its Put back: everything as `before` had it
  // (the snapshot that is on is right when HX Edit's record or what plays has the value. The record is behind for a value
  // written there last; what plays is still the last snapshot's for a moment after the job returned: 0.4 s, a Floor,
  // 2026-12-24)
  const before = job.before, leftOf = now => snapLeft(before.assign, now, snapCount(), before.plain, (typeof state !== 'undefined' && state && state.values) || {});
  const heard = leftOf(snapPlaying(block, assign, snapMovedKeys(before.assign)));
  const left = leftOf(assign).filter(l => heard.some(h => h.key === l.key && h.snapshot === l.snapshot));
  if (block.model !== job.to) { say(job.put ? 'problem' : 'refused', 'HX Edit did not switch the block.' + (job.put ? ' ' + job.put.words : ' It is as it was.'), job.put ? job.put.back : null); return; }
  const back = job.kind === 'version' && !job.relink ? before : null;
  // (a pedal, a footswitch or a MIDI CC on this block, put back with the type: focus_view.js versionLinksBack)
  const links = typeof ampSwitchLost === 'function' ? ampSwitchLost(snapLinksOf(before.assign), snapLinksOf(assign)) : [];
  if (left.length || links.length) say('problem', 'Could not put back ' + [left.length ? snapLeftWords(left, snapLabel(block), names) : '', ...links].filter(Boolean).join('; ') + '.' + (back ? ' Put back returns to ' + SNAP_V[SNAP_ENGINES[before.model]] + ' as it was.' : ''), back);
  else say('done', job.kind === 'version' ? 'Done. Every snapshot kept its ' + (snapPerSnapshot(before.assign) ? 'amp.' : 'values.') : 'Put back.', back);
}
const snapPerSnapshot = assign => snapMovedKeys(assign).includes(SNAP_MODEL);       // (its amp is one of the things snapshots move)
// A block's assignments without what snapshots move (that is judged by snapLeft)
function snapLinksOf(assign) {
  const controls = {};
  for (const [key, c] of Object.entries((assign && assign.controls) || {})) if (c && c.controller && c.controller !== SNAP_BY) controls[key] = c;
  return {controls, footswitch: (assign && assign.footswitch) || {}, snapshots: []};
}
// Each reading of the chain (workbench.html receive): jobs seen, a version change landed, a link dropped by the Floor
function snapAmpsReading(now) {
  if (!now || !Array.isArray(now.blocks)) return;
  const loaded = now.preset ? now.preset.setlist + ':' + now.preset.number : '';
  if (loaded && loaded !== snapPresetSeen) { if (snapPresetSeen) { snapSaid = null; snapRow = null; } snapPresetSeen = loaded; }
  const job = snapJobNow;
  if (job) {
    const block = now.blocks.find(b => b && b.dsp === job.dsp && b.id === job.id);
    const preset = now.preset ? now.preset.setlist + ':' + now.preset.number : '';
    if (!block || preset !== job.preset) { snapJobNow = null; snapSaid = null; if (snapCheck && snapOf(snapCheck, job)) snapCheck = null; }
    else if (job.phase === 'switching') {
      if (block.model === job.to && now.assign && now.assign.dsp === job.dsp && now.assign.id === job.id) snapAfterSwitch(block);
      else if (Date.now() - job.at > SNAP_SWITCH_MS) { snapJobNow = null; snapSaid = snapNotSwitched(job, 'HX Edit did not switch the block.'); }
    } else if (job.phase === 'job') {
      const seen = snapJobSeen(now.snapJob, job.token);
      if (seen === 'over') { job.failed = now.snapJob.failed || []; snapVerify(block); }
      else if (Date.now() - job.at > SNAP_JOB_MS) { snapJobNow = null; snapSaid = {dsp: job.dsp, id: job.id, kind: 'problem', text: 'HX Edit did not finish. Check the snapshots on the Floor.'}; }
    } else if (job.phase === 'verify') snapVerify(block);
    if (typeof shownPanel !== 'undefined') shownPanel = '';
  }
  // (the Floor's Version knob, or HX Edit's own type change, on a block whose amp changed per snapshot)
  const sel = now.selected && now.blocks.find(b => b && b.dsp === now.selected.dsp && b.id === now.selected.id);
  if (sel && SNAP_LITE.concat([SNAP_FULL_BLOCK]).includes(sel.model) && now.assign && now.assign.dsp === sel.dsp && now.assign.id === sel.id) {
    const key = snapKey(sel), on = ((now.assign.controls || {})[SNAP_MODEL] || {}).controller === SNAP_BY;
    const seenNow = {preset: now.preset ? now.preset.setlist + ':' + now.preset.number : '', model: sel.model, on, assign: on ? JSON.parse(JSON.stringify(now.assign)) : null, slot: sel.slot};
    const was = snapSeen[key];
    if (!snapJobNow && snapLinkDropped(was, seenNow) && SNAP_LITE.includes(sel.model)) {
      snapSaid = {dsp: sel.dsp, id: sel.id, kind: 'problem', text: 'Amp per snapshot went off when the version changed.',
                  back: {kind: 'relink', assign: was.assign, plain: {}}};
      if (typeof shownPanel !== 'undefined') shownPanel = '';
    }
    snapSeen[key] = seenNow;
  }
  if (snapCheck) snapCheckTick();
  snapPopSync();
}
// A notice from the launcher while a job of ours waits for its switch or its check: the block is as it was
function snapAmpsRefused(text) {
  if (!snapJobNow || snapJobNow.phase === 'job') return;
  const why = String(text || 'HX Edit did not make that change.');
  // (after a put the snapshots did change: the launcher's "Nothing was changed" is not said then)
  snapSaid = snapJobNow.put ? snapNotSwitched(snapJobNow, 'Not switched: ' + why.replace(/\s*Nothing was changed\.?$/, '')) : {dsp: snapJobNow.dsp, id: snapJobNow.id, kind: 'refused', text: 'Nothing was changed: ' + why};
  snapJobNow = null;
}
// A job HX Edit finished while another block was selected, never read back on this one: said as not checked, Put back
// kept; a switch it was for not made
function snapUnchecked(job) {
  const back = job.kind === 'bulk' ? {kind: 'numbers', numbers: job.before.numbers, touched: job.touched} : null;
  const text = 'HX Edit finished, but this block\u2019s snapshots were not read back (another block was selected). Select it to check them.'
    + (job.then ? ' The block was not switched to ' + SNAP_V[job.then.to] + '.' : '');
  return {dsp: job.dsp, id: job.id, kind: 'problem', text, back};
}
// What a put-current's snapshots now play, in words: "Lead and Solo play No. 12 now."
function snapPutWords(job, names) {
  const where = job.touched.map(s => names[s] || 'snapshot ' + (s + 1));
  const list = where.length > 1 ? where.slice(0, -1).join(', ') + ' and ' + where[where.length - 1] : where[0];
  return list + (where.length > 1 ? ' play' : ' plays') + ' No. ' + job.num + ' now.';
}
// A switch after a put that did not go: the snapshots it changed are said, with Put back to their amps before
function snapNotSwitched(job, first) {
  return job.put ? {dsp: job.dsp, id: job.id, kind: 'problem', text: first + ' ' + job.put.words, back: job.put.back}
                 : {dsp: job.dsp, id: job.id, kind: 'refused', text: first + ' It is as it was.'};
}
// The library changed (a send arrived, a version was made): the version check and "Send and use" follow it
function snapAmpsLibrary() {
  if (snapCheck) { snapCheckTick(); snapRedraw(); }
  const use = snapSendUse;
  if (!use || typeof lib === 'undefined' || !lib || !lib.amps) return;
  const amp = (lib.amps.rows || {})[use.rowId], s = amp ? ((amp.versions || {})[use.variant] || {}).state : null;
  const block = state && (state.blocks || []).find(b => b.dsp === use.dsp && b.id === use.id);
  if (!block) { snapSendUse = null; return; }
  if ((s === 'floor' || s === 'old') && amp.num === use.num) { snapSendUse = null; snapChange(block, use.s, use.num); }
  else if (s === 'bad' || s === 'damaged') { snapSendUse = null; snapSaid = {dsp: use.dsp, id: use.id, kind: 'refused', text: use.name + ' did not arrive. Nothing was changed in ' + (snapNames()[use.s] || 'that snapshot') + '.'}; snapRedraw(); }
}
// The launcher's answer to a send ("ampDone"): a send that waits for the close, or sent nothing, ends "Send and use"
function snapAmpsDone(data) {
  const use = snapSendUse;
  if (!use || !data || data.id !== use.rowId) return;
  if (data.ok && !data.queued) return;           // (arrived: the library message that follows does the rest)
  snapSendUse = null;
  snapSaid = {dsp: use.dsp, id: use.id, kind: 'refused', text: (data.queued ? use.name + ' goes to the Floor when HX Edit Unbound closes.' : use.name + ' was not sent' + (data.words ? ': ' + String(data.words).replace(/\.$/, '') : '') + '.') + ' Nothing was changed in ' + (snapNames()[use.s] || 'that snapshot') + '.'};
  snapRedraw();
}
// "Send and use" picked in the amp list: the existing send, and the amp put in the snapshot only once it is there
function snapSendAndUse(block, s, item) {
  const amp = lib.amps.rows ? lib.amps.rows[item.id] : null, variant = SNAP_ENGINES[block.model];
  const plan = snapSendPlan(amp, variant, lib.amps.nextFree);
  if (!plan || snapBusy(block)) return false;
  snapPop = null;
  snapSendUse = {dsp: block.dsp, id: block.id, s, rowId: item.id, num: plan.num, variant, name: item.name, at: Date.now()};
  snapSaid = {dsp: block.dsp, id: block.id, kind: 'busy', text: 'Sending ' + item.name + ' to No. ' + plan.num + '. The Floor keeps playing.'};
  ask('library', {do: 'ampSend', id: item.id, value: {num: plan.num, variants: plan.variants, replace: false}});
  snapRedraw();
  return true;
}
// The version check: "Make and send, then switch" goes one amp at a time, a send only once nothing else is on its way
function snapCheckTick() {
  const c = snapCheck, block = c && state && (state.blocks || []).find(b => b.dsp === c.dsp && b.id === c.id);
  // (the check belongs to this block of this preset, on the type it was opened on: anything else ends it, never a switch)
  if (!c || !block || (c.preset !== undefined && c.preset !== snapPreset()) || (c.model !== undefined && block.model !== c.model)) { snapCheck = null; return; }
  if (!c.auto) return;
  const st = snapState(block);
  if (!st) { snapCheck = null; return; }
  const check = snapVersionCheck(st.read, st.amps, st.rows, c.to, st.slots);
  if (check.ready) {
    c.auto = false;
    const rule = snapRule(block, c.to);
    if (rule && !rule.check.ok) { snapSaid = {dsp: c.dsp, id: c.id, kind: 'refused', text: rule.check.text + '. Nothing was switched.'}; return; }
    snapSwitch(block, SNAP_VERSION_BLOCK[c.to]);
    return;
  }
  if (!check.doable) { c.auto = false; snapSaid = {dsp: c.dsp, id: c.id, kind: 'refused', text: 'Stopped: ' + check.lines.filter(l => !['ok', 'send', 'make', 'going'].includes(l.act)).map(l => l.name + ' (' + l.words + ')').join(', ') + '.'}; return; }
  for (const l of check.lines) {
    if (l.act === 'send' && c.sent[l.id] && l.state === 'bad') { c.auto = false; snapSaid = {dsp: c.dsp, id: c.id, kind: 'refused', text: l.name + ' did not arrive. Nothing was switched.'}; return; }
  }
  if (check.lines.some(l => l.act === 'going')) return;
  const making = Object.entries(c.making).find(([id, at]) => check.lines.some(l => l.id === id && l.act === 'make') && Date.now() - at < 15 * 60000);
  const send = check.lines.find(l => l.act === 'send' && !c.sent[l.id]);
  if (send) { c.sent[send.id] = Date.now(); ask('library', {do: 'ampSend', id: send.id, value: {num: send.num, variants: [c.to], replace: false}}); return; }
  if (making) return;
  const make = check.lines.find(l => l.act === 'make' && !c.making[l.id]);
  if (make) { c.making[make.id] = Date.now(); ask('levels', {do: 'optimize', arg: make.id, key: c.to}); return; }
  if (check.lines.some(l => l.act === 'make')) { c.auto = false; snapSaid = {dsp: c.dsp, id: c.id, kind: 'refused', text: 'A version was not made in time. Nothing was switched.'}; }
}
// The Version row on a block whose amp changes per snapshot (amp_send.js ampVersionPick asks first): a pick opens the
// check for every amp; nothing changes until Switch. true when it was ours.
function snapAmpsVersionPick(block, on, seg) {
  if (!snapAmpsOn(block)) return snapKnobsVersionPick(block, seg);
  if (seg.current || snapBusy(block)) return true;
  if (seg.v === 'full') { snapSaid = {dsp: block.dsp, id: block.id, kind: 'refused', text: 'A Full holds one amp at a time. Turn Amp per snapshot off first.'}; snapRedraw(); return true; }
  if (!seg.can && !seg.offer) return true;          // (no block for it, no room, the Full's rules: greyed with its reason)
  snapCheck = {dsp: block.dsp, id: block.id, to: seg.v, auto: false, making: {}, sent: {}, preset: snapPreset(), model: block.model};
  snapSaid = null;
  snapRedraw();
  return true;
}

// The same for a block with one amp whose knobs snapshots move: HX Edit takes their Snapshots link off with the type, and
// every snapshot is left with the value that was playing (a Floor, 2026-12-23). So the switch is snapSwitch too, after one
// warning. false: nothing here is moved by snapshots (or not read): the plain switch, as before.
function snapKnobsVersionPick(block, seg) {
  if (snapBusy(block)) return true;
  if (seg.current || !seg.can) return false;
  snapRow = null;
  const assign = snapAssign(block);
  if (!assign || !snapMovedKeys(assign).length) return false;
  snapKnobsSwitch(block, SNAP_VERSION_BLOCK[seg.v]);
  return true;
}
async function snapKnobsSwitch(block, engine) {
  const assign = snapAssign(block), names = snapMovedKeys(assign).map(snapLabel(block)), {model} = block, plays = snapPlays(block), preset = snapPreset(), to = SNAP_V[SNAP_ENGINES[engine]];
  if (!snapSwitchForgets(block) && typeof confirmBox === 'function') {
    const steps = snapRestorePlan(assign, null, snapCount()).steps, list = names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1] : names[0];
    if (!(await confirmBox('Switches this block to ' + to + ', then puts ' + list + ' back in every snapshot. ' + snapStepWords(steps, snapNow(), snapNames()) + ' Turn down first.', 'Switch'))) return false;
  }
  // (the block as it is after the answer: another one, another preset or a change made on the Floor meanwhile is not switched)
  const now = state && (state.blocks || []).find(b => b && snapOf(b, block));
  if (!now || now.model !== model || snapPlays(now) !== plays || snapPreset() !== preset || !snapAssign(now) || snapBusy(now)) return false;
  snapRow = snapKey(now);
  return snapSwitch(now, engine);
}
// What the Version row of a one-amp block shows of it (amp_send.js ampVersionRow): the switch in flight, and its line
const snapRowPending = block => (snapRow === snapKey(block) && snapBusy(block) ? {to: snapJobNow.to} : null);
const snapRowSaid = block => (snapRow === snapKey(block) ? snapSaidLine(block) : null);

// ---- drawing ------------------------------------------------------------------------------------------------------------
function snapLed(s) {
  const color = typeof snapshotColorShown === 'function' ? snapshotColorShown(s) : null;
  const look = typeof workbenchSnapshotLed === 'function' ? workbenchSnapshotLed(color) : null;
  return look && look.rgb ? look.rgb : null;
}
function snapSwitchButton(block, st) {
  const b = el('button', 'sa-sw'), on = st.read.on;
  b.setAttribute('role', 'switch'); b.setAttribute('aria-checked', String(on));
  b.append(el('span', '', 'Amp per snapshot'), el('i'));
  b.title = st.kind === 'full' ? 'A Full holds one amp at a time.' : 'Give this block its own amp in each snapshot.';
  b.disabled = st.kind === 'full' || snapBusy(block) || !st.assign;
  b.onclick = () => {
    if (on) { snapKeep = {dsp: block.dsp, id: block.id, keep: snapPlays(block)}; snapRedraw(); }
    else snapTurnOn(block);
  };
  return b;
}
// The top of the Snapshot values tab (workbench.html snapshotView): null when this block has none of it
function snapAmpsView(block) {
  const st = snapState(block);
  if (!st) return null;
  const box = el('section', 'sa'), head = el('div', 'sa-h'), names = snapNames(), now = snapNow();
  box.setAttribute('aria-label', 'Amp in each snapshot');
  const checking = snapCheck && snapOf(snapCheck, block) && st.read.on ? snapCheck : null;
  const lines = st.read.on ? snapAmpLines(st.read, names, now, st.amps, st.rows, checking ? checking.to : st.variant, st.slots) : null;
  const used = st.read.on ? snapAmpsUsed(st.read, st.amps, st.rows, st.variant, st.slots) : [];
  const sum = el('span', 'sum', !st.read.on ? '' : checking ? 'Switching this block to ' + SNAP_V[checking.to] + ': checking its ' + snapPlural(used.length, 'amp', 'amps') : snapSummary(st.read));
  head.append(el('b', '', st.read.on ? 'Amp in each snapshot' : 'Amp'), sum, snapSwitchButton(block, st));
  box.append(head);
  if (st.kind === 'full' && !st.read.on) {
    const line = el('div', 'sa-off'); line.append(el('b', '', st.on.name), 'A Full holds one amp at a time.'); box.append(line);
    return box;
  }
  if (!st.read.on) {
    const line = el('div', 'sa-off'); line.append('Same in every snapshot:', el('b', '', st.on.name), 'No. ' + st.on.num); box.append(line);
  } else {
    const table = el('div'); table.setAttribute('role', 'table'); table.setAttribute('aria-label', 'The amp in each snapshot');
    for (const l of lines) {
      const r = el('div', 'sa-r' + (l.same ? ' same' : '') + (l.current ? ' cur' : '')); r.setAttribute('role', 'row');
      const sn = el('span', 'sn'), dot = el('i', 'dot'), led = snapLed(l.s); if (led) dot.style.setProperty('--led', led);
      sn.append(dot, el('b', '', l.name));
      const pic = el('span', 'pic'); if ((l.at.row || l.at.icon) && typeof image === 'function' && typeof libPicture === 'function') pic.append(image(libPicture(l.at.icon, l.at.row || l.at), '', true, true));
      const vs = el('span', 'vs ' + l.cls), pip = el('i'); pip.style.setProperty('--pip', SNAP_PIP[checking ? checking.to : st.variant]); vs.append(pip, el('span', '', l.words));
      const change = el('button', 'btn sm'); change.innerHTML = 'Change' + SNAP_CARET;
      change.setAttribute('aria-label', 'Change the amp in ' + l.name); change.setAttribute('aria-haspopup', 'listbox');
      change.disabled = st.kind === 'full' || snapBusy(block) || !!checking;
      change.onclick = e => { if (e && e.stopPropagation) e.stopPropagation(); snapPop = {dsp: block.dsp, id: block.id, s: l.s, ask: null, copy: null, query: ''}; snapOpenPop(block, change); };
      change.dataset.s = String(l.s);
      r.append(el('span', 'i', String(l.s + 1)), sn, pic, el('span', 'an', l.at.name), el('span', 'no', l.num === null ? '' : 'No. ' + l.num), vs, change);
      for (const c of r.children) c.setAttribute('role', 'cell');
      table.append(r);
    }
    box.append(table);
  }
  if (snapKeep && snapOf(snapKeep, block) && st.read.on) box.append(snapKeepBox(block, used));
  const said = snapSaidLine(block);
  if (said) box.append(said);
  const wrap = el('div'); wrap.style.cssText = 'display:grid;gap:8px;min-width:0';
  wrap.append(box);
  if (st.read.on) wrap.append(el('p', 'sa-note', st.kind === 'full' && !checking ? 'The Full plays these amps. To change them, switch this block to a Lite version first.' : checking ? 'Each amp needs ' + (checking.to === 'original' ? 'an ' : 'a ') + SNAP_V[checking.to] + ' on the Floor before the block can switch. Nothing changes until you press Switch.'
                                                          : snapForgets() ? SNAP_FORGETS + '. After a Change, save the preset before you go to another snapshot, or set Snapshot Edits to Recall in Settings.'
                                                          : 'Change switches to that snapshot so you hear the amp. Every amp plays as ' + SNAP_V[st.variant] + ', this block’s version.'));
  return wrap;
}
function snapKeepBox(block, used) {
  const box = el('div', 'sa-keep'), opts = el('div', 'opts'), playing = snapPlays(block);
  box.setAttribute('role', 'group'); box.setAttribute('aria-label', 'Keep which amp?');
  box.append(el('b', '', 'Keep which amp?'));
  const order = [...used.filter(a => a.num === playing), ...used.filter(a => a.num !== playing)];
  for (const a of order) {
    const b = el('button', 'btn sm' + (a.num === snapKeep.keep ? ' pri' : ''), a.name + (a.num === playing ? ' (playing now)' : ''));
    b.onclick = () => snapTurnOff(block, a.num);
    opts.append(b);
  }
  const cancel = el('button', 'btn sm', 'Cancel'); cancel.onclick = () => { snapKeep = null; snapRedraw(); };
  opts.append(cancel);
  box.append(opts, el('small', '', 'Every snapshot then plays that amp.'));
  return box;
}
function snapSaidLine(block) {
  if (snapBusy(block)) {
    const p = el('p', 'sa-say busy', snapJobNow.kind === 'change' ? 'Setting the amp…' : snapJobNow.phase === 'switching' ? 'Switching…' : 'Working: the Floor steps through the snapshots.');
    p.setAttribute('role', 'status'); return p;
  }
  if (!snapSaid || !snapOf(snapSaid, block)) return null;
  const p = el('p', 'sa-say ' + snapSaid.kind, snapSaid.text);
  p.setAttribute('role', snapSaid.kind === 'refused' ? 'alert' : 'status');
  const back = snapSaid.back;
  if (back && back.kind === 'useAll') {
    const b = el('button', 'btn sm', 'Use the playing amp in all'); b.onclick = () => snapBulk(block, back.num, [...Array(snapCount()).keys()]); p.append(b);
  } else if (back && back.kind === 'relink') {
    const b = el('button', 'btn sm', 'Put the amps back');
    b.onclick = async () => {
      const now = snapAssign(block), plan = now ? snapRestorePlan(back.assign, now, snapCount()) : null;
      if (!plan || (!plan.steps.length && !Object.keys(plan.controllers).length) || snapForgetsSay(block, plan.steps)) return;
      if (typeof confirmBox === 'function' && !(await confirmBox(snapStepWords(plan.steps, snapNow(), snapNames()), 'Put back'))) return;
      snapAsk(block, 'version', {controllers: plan.controllers, steps: plan.steps, back: true}, {to: block.model, relink: true, before: {kind: 'block', model: block.model, assign: back.assign, plain: {}}});
    };
    p.append(b);
  } else if (back) {
    const b = el('button', 'btn sm', 'Put back'); b.onclick = () => snapPutBack(block, back); p.append(b);
  }
  return p;
}
// The amp list on a row (picture 2): the amps on the Floor for this block's version, then the library's
function snapOpenPop(block, anchor) {
  snapPopClose();
  const old = document.querySelector('.sa-pop'); if (old) old.remove();
  if (!snapPop) return;
  const box = snapPopBox(block);
  if (!box) return;
  document.body.append(box);
  const r = anchor.getBoundingClientRect(), h = box.offsetHeight;
  box.style.left = Math.max(8, Math.min(r.right - box.offsetWidth, innerWidth - box.offsetWidth - 8)) + 'px';
  box.style.top = (r.bottom + 4 + h > innerHeight - 8 ? Math.max(8, r.top - 4 - h) : r.bottom + 4) + 'px';
  const away = e => { const now = snapPopShown ? snapPopShown.box : box; if (!now.contains(e.target) && e.target !== anchor) { snapPop = null; snapPopClose(); } };
  addEventListener('pointerdown', away, true);
  snapPopShown = {box, away};
  box.onkeydown = e => { if (e.key === 'Escape') { e.stopPropagation(); snapPop = null; snapPopClose(); anchor.focus(); } };
  const q = box.querySelector('input.q'); if (q) q.focus();
}
function snapPopBox(block) {
  const st = snapState(block), pop = snapPop;
  if (!st || !pop) return null;
  const box = el('div', 'sa-pop'), names = snapNames(), sName = names[pop.s] || 'snapshot ' + (pop.s + 1), v = SNAP_V[st.variant];
  box.setAttribute('role', 'listbox'); box.setAttribute('aria-label', 'Amps for ' + sName);
  const redraw = () => { const old = document.querySelector('.sa-pop'); const next = snapPopBox(block); if (old && next) { next.style.cssText = old.style.cssText; next.onkeydown = old.onkeydown; old.replaceWith(next); if (snapPopShown) snapPopShown.box = next; } };
  const q = el('input', 'q'); q.placeholder = 'Find an amp'; q.value = pop.query || ''; q.setAttribute('aria-label', 'Find an amp');
  q.oninput = () => { pop.query = q.value; redraw(); const again = document.querySelector('.sa-pop input.q'); if (again) { again.focus(); again.selectionStart = again.selectionEnd = again.value.length; } };
  box.append(q);
  const choices = snapAmpChoices(st.amps, st.rows, st.variant, pop.query, st.slots), here = st.read.numbers[pop.s];
  if (pop.copy) return snapCopyBox(block, st, box);
  box.append(el('div', 'g', 'On the Floor as ' + v));
  if (!choices.floor.length) box.append(el('div', 'g', 'None yet'));
  for (const item of choices.floor) {
    const o = el('button', item.num === here ? 'on' : ''); o.setAttribute('role', 'option'); o.setAttribute('aria-selected', String(item.num === here));
    o.append(el('b', '', item.name), el('span', '', 'No. ' + item.num + (item.num === here ? ' · now' : '') + (item.floorOnly ? ' · not in library' : '')));
    o.onclick = () => { if (item.num !== here) snapChange(block, pop.s, item.num); else { snapPop = null; box.remove(); } };
    box.append(o);
  }
  if (choices.library.length) box.append(el('div', 'g', 'In your library'));
  for (const item of choices.library) {
    const o = el('button', item.act === 'send' || item.act === 'make' ? 'warn' : ''); o.setAttribute('role', 'option'); o.setAttribute('aria-selected', 'false');
    if (item.act === 'none') o.setAttribute('aria-disabled', 'true');
    o.append(el('b', '', item.name), el('span', '', item.words));
    o.onclick = () => {
      if (item.act === 'send') { pop.ask = item; redraw(); }
      else if (item.act === 'make' && typeof ampMake === 'function') { const row = (lib.rows || []).find(r => r.id === item.id); if (row) ampMake(row, st.variant); snapPop = null; box.remove(); }
    };
    box.append(o);
    if (pop.ask && pop.ask.id === item.id) box.append(snapSendAsk(block, st, item, sName));
  }
  const more = el('div', 'more');
  if (here !== null) {
    const all = el('button'); all.setAttribute('role', 'option'); all.append(el('b', '', 'Use this amp in all snapshots'), el('span', '', 'No. ' + here));
    all.onclick = () => { box.remove(); snapBulk(block, here, [...Array(snapCount()).keys()]); };
    const copy = el('button'); copy.setAttribute('role', 'option'); copy.append(el('b', '', 'Copy to…'), el('span', '', 'pick snapshots'));
    copy.onclick = () => { pop.copy = new Set(); redraw(); };
    more.append(all, copy);
    box.append(more);
  }
  return box;
}
function snapSendAsk(block, st, item, sName) {
  const amp = st.amps.rows ? st.amps.rows[item.id] : null, plan = snapSendPlan(amp, st.variant, st.amps.nextFree);
  const ask_ = el('div', 'ask'); ask_.setAttribute('role', 'group');
  if (!plan) { ask_.append('Nothing to send for ' + item.name + '.'); return ask_; }
  ask_.append(el('b', '', 'Send ' + item.name + ' to number ' + plan.num + ', then use it in ' + sName + '?'),
    el('small', '', 'It goes as ' + plan.variants.slice().reverse().map(x => SNAP_V[x]).join(' and ') + '. The Floor keeps playing while it is sent.'));
  const row = el('div', 'btnrow'), no = el('button', 'btn sm', 'Cancel'), go = el('button', 'btn sm pri', 'Send and use');
  no.onclick = () => { snapPop.ask = null; const old = document.querySelector('.sa-pop'); const next = snapPopBox(block); if (old && next) { next.style.cssText = old.style.cssText; next.onkeydown = old.onkeydown; old.replaceWith(next); if (snapPopShown) snapPopShown.box = next; } };
  go.onclick = () => { const old = document.querySelector('.sa-pop'); if (old) old.remove(); snapSendAndUse(block, snapPop.s, item); };
  row.append(no, go); ask_.append(row);
  return ask_;
}
function snapCopyBox(block, st, box) {
  const pop = snapPop, names = snapNames(), here = st.read.numbers[pop.s];
  box.replaceChildren(el('div', 'g', 'Copy ' + (snapAt(st.amps, st.rows, here, st.variant, st.slots).name) + ' to'));
  const grid = el('div', 'copy');
  for (let s = 0; s < snapCount(); s++) {
    if (s === pop.s) continue;
    const label = el('label'), c = el('input'); c.type = 'checkbox'; c.checked = pop.copy.has(s);
    c.onchange = () => { if (c.checked) pop.copy.add(s); else pop.copy.delete(s); go.disabled = !pop.copy.size; };
    label.append(c, names[s] || 'Snapshot ' + (s + 1)); grid.append(label);
  }
  const row = el('div', 'btnrow'), no = el('button', 'btn sm', 'Cancel'), go = el('button', 'btn sm pri', 'Set them');
  go.disabled = !pop.copy.size;
  no.onclick = () => { box.remove(); snapPop = null; };
  go.onclick = () => { const targets = [...pop.copy]; box.remove(); snapBulk(block, here, targets); };
  row.append(no, go);
  box.append(grid, row);
  return box;
}
// The "Amp on this block" panel (amp_send.js ampPanel) while the amp changes per snapshot: the amps by number and their
// snapshots, the Version row's header "For every amp", its check, and "Change amp in <snapshot>". null otherwise.
function snapAmpsPanel(block) {
  const st = snapState(block);
  if (!st || !st.read.on) return null;
  const used = snapAmpsUsed(st.read, st.amps, st.rows, st.variant, st.slots), side = el('div', 'sa-side');
  for (const a of used) {
    const r = el('div', 'r');
    r.append(el('span', 'n', String(a.num)), el('b', '', a.name), el('small', '', (a.snapshots.length === 1 ? 'snapshot ' : 'snapshots ') + a.snapshots.map(s => s + 1).join(' · ')));
    side.append(r);
  }
  const missing = used.filter(a => !['floor', 'old'].includes(a.at.state));
  const summary = missing.length ? snapPlural(missing.length, 'amp has', 'amps have') + ' no ' + SNAP_V[st.variant] + ' on the Floor.'
                                 : (used.length === 1 ? 'Its amp has ' : 'All ' + used.length + ' amps have ') + (st.variant === 'original' ? 'an ' : 'a ') + SNAP_V[st.variant] + ' on the Floor.';
  const check = snapCheck && snapOf(snapCheck, block) ? snapCheckBox(block, st) : null;
  return {side, summary, check, change: st.kind === 'full' ? 'Change amp' : 'Change amp in ' + (snapNames()[snapNow()] || 'this snapshot')};
}
function snapCheckBox(block, st) {
  const c = snapCheck, check = snapVersionCheck(st.read, st.amps, st.rows, c.to, st.slots), box = el('div', 'sa-check');
  box.setAttribute('role', 'group'); box.setAttribute('aria-label', 'Switch to ' + SNAP_V[c.to]);
  box.append(el('h6', '', 'Switch to ' + SNAP_V[c.to] + '?'));
  for (const l of check.lines) {
    const line = el('div', 'l'); line.append(el('b', '', l.name));
    if (l.act === 'send' && l.row) { const b = el('button', 'btn sm', 'Send'); b.onclick = () => { c.sent[l.id] = Date.now(); ask('library', {do: 'ampSend', id: l.id, value: {num: l.num, variants: [c.to], replace: false}}); snapRedraw(); }; line.append(b); }
    else if (l.act === 'make' && l.row) { const b = el('button', 'btn sm', l.words); b.onclick = () => { c.making[l.id] = Date.now(); if (typeof ampMake === 'function') ampMake(l.row, c.to); snapRedraw(); }; line.append(b); }
    else line.append(el('em', l.act === 'ok' ? '' : 'warn', l.words));
    box.append(line);
  }
  // (the Floor's rule: every snapshot, the one playing as Snapshot Edits has it, and the Model's EXP / footswitch amps)
  const rule = snapRule(block, c.to), refused = rule && !rule.check.ok, forgets = snapSwitchForgets(block);
  if (refused) {
    const said = el('p', 'warn sa-rule', rule.check.text + (rule.check.unread ? '' : '.'));
    said.setAttribute('role', 'status');
    box.append(said);
    // (the amp's version is at another number: what to do about it)
    if (check.lines.some(l => l.other)) box.append(el('p', '', 'First give the snapshots the ' + (check.lines.filter(l => l.other).length === 1 ? 'number' : 'numbers') + ' above, with Change amp.'));
    if (rule.plan && !snapForgets()) {
      const at = snapAt(st.amps, st.rows, rule.amp, c.to, st.slots), who = at.name || 'No. ' + rule.amp;
      const put = el('button', 'btn sm pri', 'Put ' + who + ' on ' + ampRuleSnapshotsText(rule.check.blocking, c.to).replace(/ ha(s|ve) no .*$/, '') + ' and switch');
      put.title = 'The amp of ' + (snapNames()[snapNow()] || 'this snapshot') + ' (No. ' + rule.amp + ') goes on every snapshot without ' + SNAP_V[c.to] + ', then the block switches. Nothing else changes.';
      put.disabled = snapBusy(block);
      put.onclick = () => snapPutCurrent(block, c.to, rule.plan);
      box.append(put);
    }
  }
  if (forgets) {
    const said = el('p', 'warn sa-rule', SNAP_FORGETS + ', so the other snapshots would lose their amps. Set Snapshot Edits to Recall in Settings first.');
    said.setAttribute('role', 'status');
    box.append(said);
  }
  else box.append(el('p', '', 'After the switch the Floor steps through the snapshots for a few seconds to check each amp. Turn down first.'));
  const row = el('div', 'btnrow'), cancel = el('button', 'btn sm', 'Cancel'), go = el('button', 'btn sm', 'Switch');
  cancel.onclick = () => { snapCheck = null; snapRedraw(); };
  go.disabled = !check.ready || refused || forgets || snapBusy(block);
  go.onclick = () => snapSwitch(block, SNAP_VERSION_BLOCK[c.to]);
  row.append(cancel, go);
  if (!check.ready && check.doable) {
    const all = el('button', 'btn sm pri', c.auto ? 'Working…' : 'Make and send, then switch');
    all.disabled = c.auto || forgets;
    all.onclick = () => { c.auto = true; snapCheckTick(); snapRedraw(); };
    row.append(all);
  }
  box.append(row);
  return box;
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {snapNumber, snapControls, snapAmpRead, snapAt, snapStateWords, snapAmpLines, snapAmpsUsed, snapSummary, snapAmpChoices, snapSendPlan,
                    snapVersionCheck, snapRestorePlan, snapLeft, snapLeftWords, snapCopySteps, snapBackSteps, snapStepWords, snapJobSeen, snapLinkDropped};
}
