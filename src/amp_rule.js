// The Floor's version rule for a NAM amp block, on the page: the same rule as amp_version_rule.py (its docstring has the
// owner's decisions), function for function; tests/test_amp_version_rule.py runs both on the same cases.
// The table {number: [versions]} is the launcher's (amps.held, floor_amps.amps_view from amp_version_rule.table_from);
// null: the Floor's numbers are not read, and then nothing is offered and no change goes.
const AMP_RULE_NAMES = {original: 'A2 Lite', light16: 'Lite 16', light14: 'Lite 14', pedal: 'Pedal', full: 'Full'};
const AMP_RULE_NAME_PICK = 'original';
const AMP_RULE_SNAPSHOTS = 8;
const AMP_RULE_CONTROLLERS = [['EXP 1', [1]], ['EXP 2', [2]], ['Footswitch', [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]]];
const AMP_RULE_SNAPSHOT_EDITS_ID = 73;
const AMP_RULE_NOT_READ = 'The Floor’s numbers are not read yet, so the version could not be switched. Nothing was changed.';
const AMP_RULE_CONTROLLER_NOT_READ = name => 'The ' + name + ' amps of this block’s Model could not be read, so the version could not be switched. Nothing was changed.';
const AMP_RULE_SNAPS_NOT_READ = 'The amps of the snapshots are not read yet, so the version could not be switched. Nothing was changed.';

const ampRuleName = v => AMP_RULE_NAMES[v] || String(v);
const ampRuleNumber = v => typeof v === 'number' && Number.isInteger(v) && v >= 1 && v <= 128 ? v : null;
// The launcher's table (amps.held: {"12": ["original", "light16"]}) as {12: Set}; null when not read
function ampRuleTable(held) {
  if (!held || typeof held !== 'object') return null;
  const out = {};
  for (const [k, vs] of Object.entries(held)) { const n = ampRuleNumber(Number(k)); if (n !== null && Array.isArray(vs)) out[n] = new Set(vs); }
  return out;
}
const ampRuleHolds = (table, num) => { const n = ampRuleNumber(num); return n !== null && table && table[n] ? table[n] : new Set(); };
const ampRuleLacks = (table, num, v) => { const h = ampRuleHolds(table, num); return h.size > 0 && !h.has(v); };
const ampRuleMayUse = (table, num, v) => !!table && ampRuleHolds(table, num).has(v);
const ampRuleOffered = (table, v) => Object.keys(table || {}).map(Number).filter(n => ampRuleMayUse(table, n, v)).sort((a, b) => a - b);
const ampRuleNamePick = () => AMP_RULE_NAME_PICK;
// 'Recall' | 'Discard' | null from the Floor settings page's view (options.floorSettings), as ampSpillover reads its row
function ampRuleSnapshotEdits(view) {
  for (const c of (view && Array.isArray(view.categories) ? view.categories : [])) for (const p of c.pages || []) for (const r of p.rows || []) {
    if (r && r.id === AMP_RULE_SNAPSHOT_EDITS_ID && !r.missing && !r.unknown) return r.value === 'Recall' || r.value === 'Discard' ? r.value : null;
  }
  return null;
}
function ampRuleRanges(numbers) {
  const out = [], sorted = [...numbers].sort((a, b) => a - b);
  let run = [];
  for (const n of [...sorted, null]) {
    if (run.length && (n === null || n !== run[run.length - 1] + 1)) {
      if (run.length >= 3) out.push(run[0] + '-' + run[run.length - 1]); else out.push(...run.map(String));
      run = [];
    }
    if (n !== null) run.push(n);
  }
  return out.join(', ');
}
function ampRuleSnapshotsText(blocking, v) {
  const shown = [...new Set(blocking.map(s => s + 1))].sort((a, b) => a - b);
  return shown.length === 1 ? 'Snapshot ' + shown[0] + ' has no ' + ampRuleName(v) : 'Snapshots ' + ampRuleRanges(shown) + ' have no ' + ampRuleName(v);
}
// The amps a controller's range end (a fraction 0..1 of the travel) may stand for, on the Model's range low..high: the
// step it lands on, or both steps it lies between; null when it cannot be told (amp_version_rule.end_amps)
function ampRuleEndAmps(x, low, high) {
  const whole = v => typeof v === 'number' && Number.isFinite(v) && Number.isInteger(v);
  if (typeof x !== 'number' || !Number.isFinite(x) || x < 0 || x > 1 || !whole(low) || !whole(high) || high <= low) return null;
  const at = x * (high - low), near = Math.floor(at + 0.5);
  return Math.abs(at - near) <= 1e-6 ? [low + near] : [low + Math.floor(at), low + Math.floor(at) + 1];
}
// The Model's controller as ampRuleCheck takes it (amp_version_rule.controllers_of)
function ampRuleControllers(control, low, high) {
  const code = (control || {}).controller;
  if (code === undefined || code === null || code === 0 || code === 19 || typeof code === 'boolean') return [];
  const min = ampRuleEndAmps((control || {}).min, low, high), max = ampRuleEndAmps((control || {}).max, low, high);
  return min === null || max === null ? [{controller: code, unread: true}] : [{controller: code, min, max}];
}
// May a block switch to v? facts: {amps (the 8 saved), table, perSnapshot, playing, live, snapshotEdits, controllers}.
// {ok, text, blocking, controllers, amp, unread}, as amp_version_rule.version_check
function ampRuleCheck(v, facts) {
  const f = facts || {}, out = {ok: false, text: '', blocking: [], controllers: [], amp: false, unread: false};
  if (!f.table) { out.text = AMP_RULE_NOT_READ; out.unread = true; return out; }
  const live = ampRuleNumber(f.live), per = f.perSnapshot !== false;
  if (per) {
    const amps = Array.isArray(f.amps) ? f.amps.slice(0, AMP_RULE_SNAPSHOTS) : [];
    // (the snapshot being played not read: its live amp has no snapshot to be judged in, so nothing is let through)
    let unread = !(Number.isInteger(f.playing) && f.playing >= 0 && f.playing < AMP_RULE_SNAPSHOTS);
    for (let s = 0; s < AMP_RULE_SNAPSHOTS; s++) {
      const saved = ampRuleNumber(amps[s]);
      const counted = s === f.playing ? (f.snapshotEdits === 'Recall' ? [live] : [live, saved]) : [saved];
      if (counted.includes(null)) unread = true;
      if (counted.some(n => n !== null && ampRuleLacks(f.table, n, v))) out.blocking.push(s);
    }
    out.unread = unread;
    if (unread && !out.blocking.length) { out.text = AMP_RULE_SNAPS_NOT_READ; return out; }
  }
  const unknown = [];
  for (const [name, codes] of AMP_RULE_CONTROLLERS) {
    for (const c of f.controllers || []) {
      if (!c || !codes.includes(c.controller)) continue;
      if (c.unread) unknown.push(name);
      else if (['min', 'max'].some(end => (Array.isArray(c[end]) ? c[end] : [c[end]]).some(n => ampRuleLacks(f.table, ampRuleNumber(n), v))) && !out.controllers.includes(name)) out.controllers.push(name);
    }
  }
  if (unknown.length && !out.blocking.length && !out.controllers.length) { out.text = AMP_RULE_CONTROLLER_NOT_READ(unknown[0]); out.unread = true; return out; }
  out.unread = out.unread || unknown.length > 0;
  if (!per && live !== null && ampRuleLacks(f.table, live, v)) out.amp = true;
  if (out.blocking.length) out.text = ampRuleSnapshotsText(out.blocking, v);
  else if (out.controllers.length) out.text = out.controllers[0] + ' amp has no ' + ampRuleName(v);
  else if (out.amp) out.text = 'Number ' + live + ' has no ' + ampRuleName(v);
  out.ok = !(out.blocking.length || out.controllers.length || out.amp || out.unread);
  return out;
}
// Whether the page may offer amp `num` to a block of version v (decision 1): the number holds v. While the table is
// not read (null) the records' own states decide, and the launcher refuses whatever the Floor's numbers do not show.
const ampRuleOffers = (table, num, v) => !table || ampRuleMayUse(table, num, v);
// An amp of the library picked by name for a block (decisions 1 and 4): a NAM A2 Lite, Lite 16, Lite 14 or Pedal block
// keeps its type and needs that version at the amp's number; any other block or a new place gets the amp as A2 Lite.
// amps: lib.amps; model: the block's model, null for a new block. {slot, engine} or {slot: null, why}.
const AMP_RULE_BLOCKS = {original: 'HD2_AmpNAMLite', light16: 'HD2_AmpNAMLite16', light14: 'HD2_AmpNAMLite14', pedal: 'HD2_AmpNAMPedal'};
function ampRulePick(amps, id, model, name) {
  const keep = Object.keys(AMP_RULE_BLOCKS).find(v => AMP_RULE_BLOCKS[v] === model) || null, v = keep || ampRuleNamePick();
  const row = amps && amps.rows ? amps.rows[id] : null, num = row && Number.isInteger(row.num) ? row.num : null;
  const who = name || 'This amp';
  if (num === null) return {slot: null, why: who + ' has no number on the Floor yet: Send it from the NAM library.'};
  const table = ampRuleTable(amps.held), state = ((row.versions || {})[v] || {}).state;
  if (table ? !ampRuleMayUse(table, num, v) : !['floor', 'old'].includes(state))
    return {slot: null, why: 'Number ' + num + ' has no ' + ampRuleName(v) + '. ' + (keep ? 'This block keeps its type, so it cannot play ' + who + '.' : 'Send its A2 Lite from the NAM library first.')};
  return {slot: num, engine: AMP_RULE_BLOCKS[v]};
}
// A number picked for a NAM block from the Floor's own list (the Captures drawer, a store row): the block keeps its type
// (decision 1), so the number must hold the block's version. {slot, engine} or {slot: null, why}; null when the block is
// no NAM Lite kind (another block or a new place: the row's own version, as before)
function ampRuleKeep(amps, slot, model) {
  const v = Object.keys(AMP_RULE_BLOCKS).find(k => AMP_RULE_BLOCKS[k] === model);
  if (!v) return null;
  const table = ampRuleTable(amps && amps.held);
  if (!table) return {slot: null, why: 'The Floor’s numbers are not read yet, so the amp could not be set. Nothing was changed.'};
  if (!ampRuleMayUse(table, slot, v)) return {slot: null, why: 'Number ' + slot + ' has no ' + ampRuleName(v) + '. This block keeps its type. Nothing was changed.'};
  return {slot, engine: model};
}
// The one action with a refusal: amp (the snapshot being edited's) on every blocking snapshot; null when that cannot
// make the change go through
function ampRulePutPlan(v, check, table, amp) {
  const n = ampRuleNumber(amp);
  if (!check || check.ok || check.unread || !check.blocking.length || check.controllers.length || check.amp || n === null || !ampRuleMayUse(table, n, v)) return null;
  return check.blocking.map(s => ({snapshot: s, values: {Index: n}}));
}
