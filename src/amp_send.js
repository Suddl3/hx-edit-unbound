// One amp, one number (docs/AMP-SEND.md): the Workbench's parts for a Floor whose store keeps every version of an amp at
// one number. Shown only when the library message carries `amps` (workbench.library_view: the launcher adds it only for
// a Floor whose 0x4f says its store has the version region, floor_firmware.version_store); on every other Floor none of
// this draws anything, and the page is as it was.
// The page's parts: the library list with a number picker, the versions and one button per amp (ampList), the send
// dialog with its progress and "stopped partway" (ampSendDialog), the meter (ampMeter), the side's "On the Floor" box in
// Pictures (ampSideBox), a NAM block's panel (ampPanel) and its picker (ampPickerCards), and a missing version on the
// chain tile (ampTileMark). Clicks go to the launcher as "library" {do: ampSend | ampOff | ampMove | ampUsers | ampCancel}
// (workbench.checked_amp). The helpers before the DOM part have no page in them: tests run them in node.
'use strict';

const AMP_VERSIONS = ['original', 'light16', 'light14', 'pedal', 'full'];
const AMP_NAMES = {original: 'A2 Lite', light16: 'Lite 16', light14: 'Lite 14', pedal: 'Pedal', full: 'Full'};
const AMP_BLOCKS = {original: 'NAM A2 Lite', light16: 'NAM Lite 16', light14: 'NAM Lite 14', pedal: 'NAM Pedal', full: 'NAM A2 Full'};
const AMP_SIZES = {original: 8, light16: 8, light14: 8, pedal: 8, full: 48};       // KB on the Floor (floor_amps.SIZES)
const AMP_MAKE = {light16: 'about 6 minutes', light14: 'about 5 minutes', pedal: 'about 25 seconds'};
const AMP_ENGINES = {HD2_AmpNAMLite: 'original', HD2_AmpNAMLite16: 'light16', HD2_AmpNAMLite14: 'light14', HD2_AmpNAMPedal: 'pedal', HD2_AmpNAMA2Full: 'full'};
const AMP_SENDABLE = ['pc', 'bad', 'damaged'];     // (a version that is made, not on the Floor, and has a block here;
                                                    // damaged: made here, damaged in its slot: the send replaces it)

// Whether the page shows amps: the library message says so (only a version Floor's has `amps`)
const ampsShown = library => !!(library && library.amps && typeof library.amps === 'object' && library.amps.shown === true);
// An amp's row of the view, or an empty one
function ampRow(amps, id) {
  const row = amps && amps.rows && amps.rows[id];
  return row && typeof row === 'object' ? row : {num: null, versions: {}, todo: {}, message: '', live: ''};
}
const ampState = (row, v) => ((row.versions || {})[v] || {}).state || 'no';
// What the engine adds about a version to send (floor_amps.full_note: a Full on the Floor where no block plays it), or ''
const ampNote = (row, v) => String(((row.versions || {})[v] || {}).note || '');
// The same at one number: at another than the amp's own, what that number holds says it (amps.held: a v0.10.0 Full that kept
// a number of its own; not read yet: the library row's floorModels, `models`). 'other': on the Floor, but not at this number
function ampStateAt(amps, row, v, n, models) {
  const s = ampState(row, v), table = (amps || {}).held;
  if (row.num === n) return s;
  if (table ? (table[String(n)] || []).includes(v) : (models || {})[v] === n) return 'floor';
  return ['floor', 'old', 'damaged', 'damagedx'].includes(s) ? 'other' : s;
}
// The versions an amp has to send (made, not on the Floor, a block here): in the Floor's order
const ampWaiting = row => AMP_VERSIONS.filter(v => AMP_SENDABLE.includes(ampState(row, v)));
// Whether anything of an amp is on the Floor: a number alone (a send that waits, one that failed) is not
const ampThere = row => AMP_VERSIONS.some(v => ['floor', 'old', 'damaged', 'damagedx'].includes(ampState(row, v)));
// Where an amp is, for the heading of its box. row.takeBack: the number a send goes to that can still be taken back (said
// by a host that keeps the sends that wait: only then is Take it back shown)
function ampWhere(row, there = ampThere(row)) {
  if (there) return 'On the Floor · number ' + row.num + (row.takeBack && row.takeBack !== row.num ? ' · goes to number ' + row.takeBack : '');
  if (row.takeBack || (row.num && ampGoing(row).length)) return 'Goes to number ' + (row.takeBack || row.num);
  return 'Not on the Floor yet' + (row.num ? ' · number ' + row.num : '');
}
// The number a send goes to is spoken for from the click on, before the next library message (amps.inTurn: a host that
// sends one after another says so)
function ampTake(amps, n, row) {
  if (!amps || !amps.inTurn || !amps.numbers || amps.numbers[String(n)]) return;
  amps.numbers[String(n)] = {id: row.id, name: row.name, what: 'amp'};
  if (amps.nextFree === n) { let next = n + 1; while (next <= 128 && amps.numbers[String(next)]) next++; amps.nextFree = next <= 128 ? next : null; }
}
// What was sent and is in no library message yet: one drawn before the click reached the host does not free its number
// (ten seconds at most: a host that is not connected says nothing about the send)
const ampSent = new Map();
function ampStillTaken(amps, now = Date.now()) {
  for (const [id, sent] of ampSent) {
    if (now - sent.at > 10000 || ampRow(amps, id).num === sent.num) ampSent.delete(id);
    else ampTake(amps, sent.num, sent.row);
  }
}
const ampGoing = row => AMP_VERSIONS.filter(v => ampState(row, v) === 'going');
// The list's one button per amp: {words, act: 'pick' | 'send' | 'none', variants}
function ampButton(row) {
  const going = ampGoing(row);
  if (going.length) return {words: row.live || 'Waiting to go', act: 'none', variants: going};
  if (row.num === null || row.num === undefined) return {words: 'Send to a number…', act: 'pick', variants: ampWaiting(row)};
  const waiting = ampWaiting(row);
  // (a version damaged on the Floor that this PC has no copy of: nothing to send, and not up to date)
  if (!waiting.length) return {words: AMP_VERSIONS.some(v => ampState(row, v) === 'damagedx') ? 'No copy on this PC' : 'Up to date', act: 'none', variants: []};
  return {words: waiting.length === 1 ? 'Send ' + AMP_NAMES[waiting[0]] : 'Send ' + waiting.length + ' versions', act: 'send', variants: waiting};
}
// A version's cell in the list: {words, cls, pip: 'on' | 'out' | 'bad' | ''}
function ampCell(row, v) {
  const s = ampState(row, v), words = ((row.versions || {})[v] || {}).words || '';
  if (s === 'floor' || s === 'old') return {words: 'On the Floor', cls: 'floor', pip: 'on'};
  if (s === 'going') return {words: words || 'Waiting to go', cls: 'going', pip: 'out'};
  if (s === 'bad') return {words: 'Did not arrive', cls: 'bad', pip: 'bad'};
  if (s === 'damaged' || s === 'damagedx') return {words: 'Damaged', cls: 'bad', pip: 'bad'};
  if (s === 'pc') return {words: row.num === null || row.num === undefined ? 'On this PC' : 'To send', cls: row.num === null || row.num === undefined ? 'here' : 'pc', pip: 'out'};
  if (s === 'make') return {words: 'Make', cls: 'make', pip: ''};
  if (s === 'noblock') return {words: 'Not on this Floor', cls: 'no', pip: ''};
  return {words: '—', cls: 'no', pip: ''};
}
// The meter's lines: {text, share, line}
function ampMeterLines(amps, ids) {
  const used = Number.isInteger(amps.used) ? amps.used : 0, rows = ids.map(id => ampRow(amps, id));
  const toSend = rows.filter(r => r.num !== null && r.num !== undefined && ampWaiting(r).length).length;
  const none = rows.filter(r => r.num === null || r.num === undefined).length;
  const plural = (n, one, more) => n + ' ' + (n === 1 ? one : more);
  return {text: used + ' of 128 numbers hold an amp', share: used / 128,
          line: [toSend ? plural(toSend, 'amp has a version to send', 'amps have a version to send') : '',
                 none ? plural(none, 'amp has no number yet', 'amps have no number yet') : ''].filter(Boolean).join(' · ')};
}
// Who is at a number: {free, own, other: {id, name, what, two}}
function ampAt(amps, n, id) {
  const spot = amps && amps.numbers ? amps.numbers[String(n)] : null;
  if (!spot) return {free: true, own: false, other: null};
  if (spot.id === id && !spot.two) return {free: false, own: true, other: null};
  return {free: false, own: spot.id === id, other: spot};
}
// The send dialog's words for the versions ticked: {sum, later}
function ampSum(ticked, row) {
  const kb = ticked.reduce((n, v) => n + (AMP_SIZES[v] || 0), 0);
  const later = AMP_VERSIONS.filter(v => !ticked.includes(v) && ['make', 'pc', 'bad'].includes(ampState(row, v))).map(v => AMP_NAMES[v]);
  const list = names => names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1] : names[0] || '';
  return {sum: ticked.length ? ticked.length + (ticked.length === 1 ? ' version, ' : ' versions, ') + kb + ' KB' : 'No version ticked',
          later: later.length ? list(later) + ' can follow later, to the same number' : ''};
}
// The presets the launcher said play a number ({state, presets, all: every stored preset was looked at}), as the replace box says them
function ampUsersWords(answer, n, name) {
  if (!answer) return 'Looking for presets that play number ' + n + '…';
  if (answer.state !== 'known') return 'Could not tell which presets play number ' + n + (answer.all ? '.' : ': presets not opened in this editor are not known.');
  const p = answer.presets || [];
  if (!p.length) return (answer.all ? 'No preset on the Floor' : 'No preset opened in this editor') + ' plays number ' + n + '.';
  const shown = p.slice(0, 3).join(', ') + (p.length > 3 ? ' and ' + (p.length - 3) + ' more' : '');
  return (p.length === 1 ? '1 preset plays' : p.length + ' presets play') + ' number ' + n + ' (' + shown + '): ' + (p.length === 1 ? 'it' : 'they') + ' will play ' + name + '.';
}
// A free number that presets play all the same (their capture was taken off, or never sent here): what to say, else ''.
const ampFreeWords = (answer, n, name) => answer && answer.state === 'known' && (answer.presets || []).length ? ampUsersWords(answer, n, name) : '';
// Words from the engine, as the start of a sentence
const ampCap = words => { const w = String(words || '').trim(); return w ? w[0].toUpperCase() + w.slice(1) : ''; };
const ampSentence = words => { const w = ampCap(words); return w && !/[.?!]\)?$/.test(w) ? w + '.' : w; };
// After a send: {done, got, of, bad: [v], why}
function ampOutcome(row, variants) {
  const got = variants.filter(v => ['floor', 'old'].includes(ampState(row, v)));
  const bad = variants.filter(v => ampState(row, v) === 'bad'), going = variants.filter(v => ampState(row, v) === 'going');
  const why = bad.length ? String(((row.versions || {})[bad[0]] || {}).why || '').replace(/^Did not arrive: /, '') : '';
  return {done: !going.length, got: got.length, of: variants.length, bad, going, why};
}
// What the send dialog says (out: ampOutcome; said: the launcher's answer {ok, words, queued}, null while the click
// is still working): {kind: working | waiting | done | stopped | nothing, words}. Done only when every version asked
// for is on the Floor and the launcher said so
function ampVerdict(out, said) {
  if (!said) return {kind: 'working', words: ''};
  if (said.ok && said.queued) return {kind: 'waiting', words: 'Waiting: goes to the Floor when HX Edit Unbound closes, or at its next start.'};
  if (said.ok && out.got === out.of) return {kind: 'done', words: ''};
  if (!out.got && !out.bad.length) return {kind: 'nothing', words: ampSentence(said.words || 'Nothing was sent')};
  return {kind: 'stopped', words: ampSentence(out.why || said.words || 'The send stopped')};
}
// The dialog's second line when nothing was sent. touched: a clear or off began, so some versions may be off already
function ampNothingWords(n, still, touched) {
  if (touched) return 'Some versions may already be off the Floor. Plug it back in if it stopped answering, then send again to finish.';
  return 'Nothing on the Floor changed' + (still ? ': number ' + n + ' still plays ' + still + '.' : '.');
}
// The title of a block that plays nothing of its amp
// (what the block plays then, silence or dry signal, is not settled with the Floor side: the words do not say)
const ampSilentWords = (state, name) => state === 'damaged' || state === 'damagedx' ? name + ' is damaged on the Floor' : 'No ' + name + (state === 'other' ? ' at this number' : ' on the Floor');
// A NAM block on a version Floor: {num, variant, id, name, icon, gear, state, words} or null (an amp this library does
// not know: the icon and gear floor_amps.amps_view picked from its name)
// The versions a block of this type plays from the Floor's own list (file n), its own first (floor_store_contract.
// BLOCK_VARIANTS): right for a Floor whose blocks play the lighter Lite versions too. Any other Floor's own table is
// amps.plays (floor_firmware.plays_table), then each ampFloorOnly's `table`.
const AMP_PLAYS = {HD2_AmpNAMLite: ['original', 'light16', 'light14'], HD2_AmpNAMLite16: ['light16', 'light14'], HD2_AmpNAMLite14: ['light14'],
                   HD2_AmpNAMPedal: ['pedal'], HD2_AmpNAMA2Full: ['full']};
// An amp this library does not know, that the Floor's own list (lib.storeSlots: its LIST, file n, place 0) shows at
// `num` in a version a block of `model` plays: {num, name, variant, kindName}, else null. (A v0.10.0 capture at file n
// counts as on the Floor in its listed version: floor_amps.old_copies; with no library record nothing else is known.)
function ampFloorOnly(slots, num, model, table) {
  const plays = (table || AMP_PLAYS)[model] || [];
  const list = slots && slots.state === 'read' && Array.isArray(slots.slots) ? slots.slots : [];
  const slot = list.find(x => x && x.idx === num && (x.state || 'ok') === 'ok' && plays.includes(x.variant));
  return slot ? {num, name: String(slot.name || ''), variant: slot.variant, kindName: slot.kindName || ''} : null;
}
// The Floor's own list with the amps it holds as versions only (no file n, so in no LIST of file n: seen on a Floor
// 2026-12-23): amps.held says which versions a number has, amps.numbers its name. An amp of the library is left out (its
// record says more), and so is a number with damaged files only. For the amp panel, the picker and amp per snapshot; the
// store's own pages keep lib.storeSlots as it is.
function ampFloorList(slots, amps) {
  const list = slots && slots.state === 'read' && Array.isArray(slots.slots) ? slots.slots : [];
  if (!amps || !amps.held) return slots;
  const more = [];
  for (const [n, versions] of Object.entries(amps.held)) {
    const num = Number(n), spot = (amps.numbers || {})[n];
    if (!spot || spot.id || spot.what === 'damaged' || !Array.isArray(versions)) continue;
    for (const variant of versions) {
      if (!list.some(x => x && x.idx === num && x.variant === variant)) more.push({idx: num, name: spot.name || '', variant, kindName: '', state: 'ok'});
    }
  }
  return more.length ? {...(slots || {}), state: 'read', slots: [...list, ...more]} : slots;
}
// That amp as a row of the amps list: the versions its number holds on the Floor (and the block's own, which plays it);
// every other version absent (only an amp of the library can be made in another version)
function ampFloorOnlyRow(only, current, held) {
  const versions = {}, there = Array.isArray(held) ? held : [];
  for (const v of AMP_VERSIONS) versions[v] = {state: v === only.variant || (v === current && !only.lacks) || there.includes(v) ? 'floor' : v === 'pedal' && current !== 'pedal' ? 'no' : 'absent', words: ''};
  return {num: only.num, versions, todo: {}, message: '', live: '', floorOnly: true};
}
function ampOnBlock(amps, rows, block, slots) {
  if (!ampsShown({amps}) || !block) return null;
  const variant = AMP_ENGINES[block.model];
  if (!variant) return null;
  const num = variant === 'full' ? block.fullModel : block.slot;
  if (!Number.isInteger(num) || num < 1 || num > 128) return null;
  const spot = (amps.numbers || {})[String(num)] || null, id = spot && spot.id;
  const libRow = id ? (rows || []).find(r => r && r.id === id) : null, row = id ? ampRow(amps, id) : null;
  // (an amp known only from the Floor's own list: at this number, played as this block's version)
  const only = !libRow && spot && spot.what !== 'damaged' ? ampFloorOnly(slots, num, block.model, amps.plays) : null;
  const held = (amps.held || {})[String(num)];
  if (only) {
    return {num, variant, id: null, name: only.name || (spot && spot.name) || 'Number ' + num, icon: spot.icon || '', gear: spot.gear || '', row: null,
            amp: ampFloorOnlyRow(only, variant, held), state: 'floor', missing: false, floorOnly: true};
  }
  // (there, but in no version this block plays: said so, never "Nothing at number")
  if (!libRow && !id && spot && spot.what !== 'damaged' && Array.isArray(held) && held.length) {
    return {num, variant, id: null, name: spot.name || 'Number ' + num, icon: spot.icon || '', gear: spot.gear || '', row: null,
            amp: ampFloorOnlyRow({num, variant: held[0], lacks: true}, variant, held), state: 'absent', missing: true, floorOnly: true};
  }
  const state = row ? ampStateAt(amps, row, variant, num, (libRow || {}).floorModels) : 'empty';
  return {num, variant, id: id || null, name: (libRow && libRow.name) || (spot && spot.name) || 'Number ' + num, icon: libRow ? libRow.icon || '' : '',
          gear: libRow ? libRow.gear || '' : '', row: libRow, amp: row, state, missing: !['floor', 'old'].includes(state)};
}

// ---- a block's Version (docs/AMP-SEND.md "Switching a block's version") ---------------------------------------------
// One row of segments on the selected NAM block: every version of its amp, the block's own marked. A pick keeps the
// number and changes the block's type (the Floor's knob makes the same change): the launcher's "version" ask
// (focus_view.checked_version), then target_binding setModelCapture, the type, the number and the knobs as one undo
// step. Only where the block panel itself is amp_send's (ampsOn: a Floor whose store keeps every version at a number).
const AMP_VERSION_BLOCK = {original: 'HD2_AmpNAMLite', light16: 'HD2_AmpNAMLite16', light14: 'HD2_AmpNAMLite14', pedal: 'HD2_AmpNAMPedal', full: 'HD2_AmpNAMA2Full'};
const AMP_FULL_ENGINE = 'HD2_AmpNAMEngine';
// The Lite blocks one DSP loads one version for (issue 76): lightest first
const AMP_LITE_ORDER = ['light14', 'light16', 'original'];
// A switch asked and not seen yet is given up after this long (the block is then as HX Edit's reading shows it)
const AMP_SWITCH_MS = 6000;
// The segments' order: an amp's A2 Lite, Lite 16, Lite 14, Full; a pedal's Pedal first, then its other versions
function ampVersionOrder(row, current) {
  const pedal = ampState(row, 'pedal') !== 'no' || current === 'pedal';
  const order = pedal ? ['pedal', 'original', 'light16', 'light14', 'full'] : ['original', 'light16', 'light14', 'full'];
  return order.filter(v => v === current || ampState(row, v) !== 'no');
}
// The Full's own rules for this block (the Workbench's, workbenchFullDrop / focus_view._full_refused): path 1 only, no
// other NAM A2 Full in the preset, path 2 holding nothing but the Full's engine; and Preset Spillover off (spill: the
// Floor's setting as Floor settings read it, 'On' / 'Off', null when not read). '' when it may be a Full.
function ampFullWhy(block, blocks, spill) {
  const chain = (Array.isArray(blocks) ? blocks : []).filter(b => b && /^block\d{1,2}$/.test(String(b.id)));
  if (block.dsp !== 0) return 'A Full goes on path 1 only';
  if (chain.some(b => b.model === AMP_VERSION_BLOCK.full && !(b.dsp === block.dsp && b.id === block.id))) return 'This preset has a NAM A2 Full already (one per preset)';
  if (chain.some(b => b.dsp === 1 && b.model !== AMP_FULL_ENGINE)) return 'Path 2 must be empty: the Full’s engine takes all of DSP 2';
  if (spill === 'On') return 'Preset Spillover is on: a Full needs it off (Floor settings)';
  return '';
}
// The other Lite blocks of the same number on the block's DSP: their versions (issue 76: one DSP loads the lightest)
function ampLiteMates(block, blocks, num) {
  return (Array.isArray(blocks) ? blocks : []).filter(b => b && b !== block && /^block\d{1,2}$/.test(String(b.id)) && b.dsp === block.dsp &&
    !(b.id === block.id) && AMP_LITE_ORDER.includes(AMP_ENGINES[b.model]) && b.slot === num).map(b => AMP_ENGINES[b.model]);
}
const ampLightest = variants => AMP_LITE_ORDER.find(v => variants.includes(v)) || null;
// The row: {num, current, segments: [{v, name, block, current, can, why, offer: 'send' | 'make' | null, plays}], note,
// busy}. on: ampOnBlock's answer for the block; ctx: {block, blocks (state.blocks), room ({left, budget} | null: the DSP's
// room with this block's own share, the picker's room()), need (engine => what HX Edit needs free for that block, the
// picker's figure), models (catalog.models), spill, pending (the switch in flight for this block, or null), beside (engine =>
// why the block may not become it beside a NAM A2 Full on path 1, '': workbenchFullBeside)}.
// null when there is nothing to switch between (not an amp of this library, or one version only).
function ampVersionChoices(on, ctx) {
  if (!on || !on.amp || (!on.row && !on.floorOnly)) return null;
  const row = on.amp, block = ctx.block, current = on.variant, num = on.num;
  const order = ampVersionOrder(row, current);
  if (order.length < 2) return null;
  const mates = AMP_LITE_ORDER.includes(current) ? ampLiteMates(block, ctx.blocks, num) : [];
  const pct = units => Math.max(0, Math.round(100 * units / ctx.room.budget)) + '%';
  // (every: the block plays another amp per snapshot, snapshot_amps.js: a version is for every amp, so this amp's own
  // send or make is not the last word: a pick opens the check of every amp; the NAM A2 Full holds one amp only)
  // (auto: the block chooses its version itself on the Floor, by its Model; a pick here fixes it)
  const every = ctx.every === true, auto = !!block && block.auto === true;
  const segments = order.map(v => {
    const own = v === current && on.state ? on.state : ampState(row, v), engine = AMP_VERSION_BLOCK[v], seg = {v, name: AMP_NAMES[v], block: AMP_BLOCKS[v], current: v === current, can: false, why: '', offer: null, plays: ''};
    const s = every && !seg.current && ['pc', 'bad', 'damaged', 'make', 'going'].includes(own) ? 'floor' : own;
    if (AMP_LITE_ORDER.includes(v) && mates.length) { const both = ampLightest([v, ...mates]); if (both !== v) seg.plays = both; }
    if (seg.current) { seg.why = (['floor', 'old'].includes(s) ? 'This block plays it' : ampSilentWords(s, AMP_NAMES[v])) + (auto ? ', chosen by Auto: another Model may play another version' : ''); return seg; }
    if (every && v === 'full') { seg.why = 'A Full holds one amp at a time: turn Amp per snapshot off first'; return seg; }
    if (s === 'absent') { seg.why = 'Not on the Floor. Only an amp in your library can be made in another version'; return seg; }
    if (s === 'pc' || s === 'bad' || s === 'damaged') { seg.why = s === 'damaged' ? 'Damaged on the Floor: send it again' : s === 'bad' ? 'Did not arrive on the Floor: send it again' : ampNote(row, v) || 'Not on the Floor yet'; seg.offer = 'send'; return seg; }
    if (s === 'damagedx') { seg.why = 'Damaged on the Floor, and not on this PC'; return seg; }
    if (s === 'going') { seg.why = 'On its way to the Floor'; return seg; }
    if (s === 'make') { seg.why = 'Not made yet (' + (AMP_MAKE[v] || 'a few minutes') + ' on this PC)'; seg.offer = 'make'; return seg; }
    if (s === 'noblock') { seg.why = 'This Floor has no ' + AMP_BLOCKS[v] + ' block'; return seg; }
    if (!['floor', 'old'].includes(s)) { seg.why = v === 'pedal' ? 'Not for amps' : 'Not a version of this amp'; return seg; }
    if (ctx.models && !ctx.models[engine]) { seg.why = 'HX Edit has no ' + AMP_BLOCKS[v] + ' block'; return seg; }
    if (v === 'full') { const why = ampFullWhy(block, ctx.blocks, ctx.spill); if (why) { seg.why = why; return seg; } }
    // (beside a NAM A2 Full on path 1: no NAM Pedal, one Lite; the Full not beside a Pedal or two Lites: workbenchFullBeside)
    const beside = typeof ctx.beside === 'function' ? ctx.beside(engine) : '';
    if (beside) { seg.why = beside; return seg; }
    const need = typeof ctx.need === 'function' ? ctx.need(engine) : NaN;
    if (ctx.room && Number.isFinite(need) && need > ctx.room.left + 1e-6) {
      seg.why = 'Does not fit DSP ' + (block.dsp + 1) + ': HX Edit needs ' + pct(need) + ' free for it, ' + pct(ctx.room.left) + ' is free';
      return seg;
    }
    // (the Floor's version rule, amp_rule.js: refused with the Floor's own words; not read: the launcher says it)
    const rule = !every && typeof ctx.rule === 'function' ? ctx.rule(v) : null;
    // (refused, or a controller's amps not told: greyed with why; the Floor's numbers not read: the launcher refuses and
    // says it, the row does not grey every version for it)
    if (rule && !rule.ok && rule.text !== (typeof AMP_RULE_NOT_READ === 'string' ? AMP_RULE_NOT_READ : null)) { seg.why = rule.text; seg.refused = true; return seg; }
    seg.can = true;
    if (every) { seg.why = 'Check every amp of the snapshots, then switch this block to ' + AMP_BLOCKS[v]; if (s !== own) seg.offer = ['pc', 'bad', 'damaged'].includes(own) ? 'send' : own === 'make' ? 'make' : null; return seg; }
    seg.why = 'Switch this block to ' + AMP_BLOCKS[v] + ', number ' + num + (v === 'full' && ctx.spill !== 'Off' && ctx.spill !== 'On' ? ' (a Full needs Preset Spillover off)' : '');
    return seg;
  });
  // (two Lite blocks of this amp on one DSP: the Floor loads the lightest version and both play it, issue 76)
  const lightest = mates.length ? ampLightest([current, ...mates]) : null;
  const note = lightest ? (mates.length === 1 ? 'Two Lite blocks' : (mates.length + 1) + ' Lite blocks') + ' of this amp on DSP ' + (block.dsp + 1) +
    ': the Floor loads its lightest version, ' + AMP_NAMES[lightest] + ', and they all play it.' : '';
  return {num, current, segments, note: mates.length === 1 ? note.replace('and they all play it', 'and both play it') : note, busy: !!ctx.pending, every, auto};
}
// A switch in flight, after a reading of the chain: {pending, said}. pending {dsp, id, from, to, at} stays until the block
// is seen on the type asked (said: ''), seen on another type than both (a change made on the Floor or in HX Edit: that
// one wins, said ''), gone, or too long (said why). block: the block as the reading has it now (undefined: not there)
function ampSwitchSettle(pending, block, now) {
  if (!pending) return {pending: null, said: ''};
  if (!block) return {pending: null, said: ''};
  if (block.model === pending.to) return {pending: null, said: '', landed: true};
  if (block.model !== pending.from) return {pending: null, said: ''};
  if (now - pending.at > AMP_SWITCH_MS) return {pending: null, said: 'HX Edit did not switch the block. It is as it was.'};
  return {pending, said: ''};
}
// What HX Edit did not keep across a switch, as the Workbench reads a selected block's assignments (state.assign,
// focus_view.js focusAssign): before and after, each {controls, footswitch, snapshots} or null (not read: nothing said).
// A knob that snapshots move is put back before this is asked (snapshot_amps.js snapKnobsVersionPick)
function ampSwitchLost(before, after) {
  if (!before || !after || typeof before !== 'object' || typeof after !== 'object') return [];
  const lost = [], b = before.controls || {}, a = after.controls || {};
  const named = keys => keys.map(k => k === 'Index' ? 'Model' : k).join(', ');      // (the knob's name on the Floor)
  if (before.footswitch && Number.isInteger(before.footswitch.index) && before.footswitch.index > 0 &&
      (!after.footswitch || after.footswitch.index !== before.footswitch.index)) lost.push('its footswitch');
  const moved = Object.keys(b).filter(k => b[k] && b[k].controller && (!a[k] || a[k].controller !== b[k].controller));
  if (moved.length) lost.push('the controller on ' + named(moved));
  // (a controller still there, on another range: a pedal's or a switch's two ends)
  const far = (x, y) => typeof x === 'number' && (typeof y !== 'number' || Math.abs(x - y) > 1e-3);
  const ranged = Object.keys(b).filter(k => b[k] && b[k].controller && b[k].controller !== 19 && !moved.includes(k) && (far(b[k].min, a[k].min) || far(b[k].max, a[k].max)));
  if (ranged.length) lost.push('the range on ' + named(ranged));
  const snaps = s => Array.isArray(s) ? s : [];
  const keys = new Set(snaps(before.snapshots).flatMap(s => Object.keys(s.values || {})));
  const changed = [...keys].filter(k => snaps(before.snapshots).some((s, i) => (s.values || {})[k] !== ((snaps(after.snapshots)[i] || {}).values || {})[k]));
  if (changed.length) lost.push('its snapshot values of ' + named(changed));
  if (snaps(before.snapshots).some((s, i) => 'on' in s && s.on !== (snaps(after.snapshots)[i] || {}).on)) lost.push('its on / off in snapshots');
  return lost;
}

// ---- the page --------------------------------------------------------------------------------------------------------
const AMP_CSS = `
.lib2.amps { grid-template-columns: 196px minmax(0, 1fr); } .lib2.amps > .cd { display: none; }
.amps .pip, .ampbox .pip, .ampsend .pip { display: inline-block; width: 9px; height: 9px; border-radius: 2px; flex: none; }
.pip.k-original { --pc: #b98ae6; background: #b98ae6; } .pip.k-light16 { --pc: #6fa8dc; background: #6fa8dc; }
.pip.k-light14 { --pc: #7fd4c0; background: #7fd4c0; } .pip.k-pedal { --pc: #d9d47a; background: #d9d47a; } .pip.k-full { --pc: #e0a050; background: #e0a050; }
.pip.out { background: transparent !important; box-shadow: inset 0 0 0 1.5px var(--pc); } .pip.bad { background: transparent !important; box-shadow: inset 0 0 0 1.5px #ff7a6e; }
.lt2 { display: grid; align-content: start; overflow-y: auto; overflow-x: hidden; min-height: 0; padding-bottom: 16px; scrollbar-width: thin; scrollbar-color: #444 transparent; }
.ar { display: grid; grid-template-columns: 70px 44px minmax(120px, 1.6fr) repeat(5, minmax(78px, 1fr)) 132px; gap: 8px; align-items: center; min-height: 50px; padding: 0 10px; border-radius: 8px; text-align: left; border-bottom: 1px solid #191c22; }
.ar img { width: 42px; height: 42px; object-fit: contain; filter: drop-shadow(0 3px 3px rgb(0 0 0 / .5)); }
.ar .nm { min-width: 0; } .ar .nm b { display: block; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ar .nm small { color: var(--dim); font-size: 11.5px; display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ar.h { min-height: 28px; color: var(--faint); font-size: 11.5px; border-bottom: 1px solid var(--line); position: sticky; top: 0; background: var(--bg, #0f1014); z-index: 1; }
.ar.h span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ar.on { background: rgb(176 112 224 / .12); box-shadow: inset 2px 0 0 #b070e0; }
.numpick { height: 30px; border-radius: 7px; border: 1px solid var(--line); background: var(--raise); display: inline-flex; align-items: center; gap: 6px; padding: 0 8px 0 10px; font-variant-numeric: tabular-nums; width: 62px; justify-content: space-between; color: var(--ink); }
.numpick b { font-weight: 600; } .numpick.none { color: var(--dim); background: none; border-style: dashed; }
.numpick svg { width: 10px; height: 10px; color: var(--faint); flex: none; }
.numpick:focus-visible, .numlist [role=option]:focus-visible { outline: 2px solid #b070e0; outline-offset: 1px; }
.vc { font-size: 12px; display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.vc-floor, .vc-here { color: var(--ink); } .vc-pc, .vc-going { color: #f0c94a; } .vc-make { color: var(--dim); } .vc-no { color: #3d424d; } .vc-bad { color: #ff8a80; }
button.vc { background: none; border: 0; padding: 0; font: inherit; cursor: pointer; } button.vc:hover { text-decoration: underline; }
.ar .act { justify-self: end; display: flex; gap: 6px; align-items: center; min-width: 0; }
.ar .act .ok { color: var(--faint); font-size: 12px; white-space: nowrap; }
.lt2 { container-type: inline-size; } .ar .short, .lsum .key { display: none; }
@container (max-width: 900px) {
  .ar { grid-template-columns: 62px 40px minmax(90px, 1fr) repeat(5, 46px) 128px; gap: 6px; }
  .ar .vc .w { display: none; } .ar .vc-make .w, .ar .vc-no .w { display: inline; } .ar .long { display: none; } .ar .short { display: inline; }
  .ar .vc .pip { width: 11px; height: 11px; } .lsum .key { display: inline-flex; gap: 6px; align-items: center; }
}
@container (max-width: 640px) { .ar { grid-template-columns: 62px 0 minmax(80px, 1fr) repeat(5, 40px) 128px; } .ar > img { width: 0; visibility: hidden; } }
.lsum { display: flex; gap: 18px; align-items: center; flex-wrap: wrap; padding: 10px 10px 0; color: var(--dim); font-size: 12px; }
.lsum b { color: var(--ink); font-weight: 600; }
.numlist { position: fixed; z-index: 40; width: 250px; max-height: min(360px, 60vh); overflow-y: auto; background: #15171c; border-radius: 9px; box-shadow: 0 0 0 1px #3a3f4b, 0 18px 40px rgb(0 0 0 / .6); padding: 4px; scrollbar-width: thin; }
.numlist [role=option] { display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 8px; align-items: center; width: 100%; min-height: 28px; padding: 0 8px; border-radius: 6px; text-align: left; color: var(--ink); background: none; border: 0; font: inherit; }
.numlist [role=option] b { font-variant-numeric: tabular-nums; } .numlist [role=option] span { color: var(--dim); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.numlist [role=option][aria-selected=true], .numlist [role=option]:hover { background: rgb(176 112 224 / .16); }
.numlist .off { border-top: 1px solid var(--line); margin-top: 4px; padding-top: 4px; }
.ampsend, .amp, .ampbox { --c: 176 112 224; }
.modal > div.ampsend { width: min(640px, calc(100% - 40px)); max-height: calc(100% - 40px); padding: 0; gap: 0; grid-template-rows: auto minmax(0, 1fr) auto; }
.ampsend .sh { padding: 16px 20px 12px; display: flex; gap: 14px; align-items: center; border-bottom: 1px solid var(--line); min-width: 0; }
.ampsend .sh img { width: 64px; height: 56px; object-fit: contain; flex: none; filter: drop-shadow(0 6px 5px rgb(0 0 0 / .6)); }
.ampsend .sh h4 { margin: 0; font-size: 19px; font-weight: 600; overflow-wrap: anywhere; } .ampsend .sh small { color: var(--dim); font-size: 12px; }
.ampsend .sb { padding: 14px 20px; display: grid; gap: 14px; overflow-y: auto; min-height: 0; }
.ampsend .row { display: grid; grid-template-columns: 82px minmax(0, 1fr); gap: 12px; align-items: start; } .ampsend .row > label, .ampsend .row > span.l { color: var(--dim); padding-top: 6px; }
.ampsend .numrow { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; } .ampsend .numrow .q { color: var(--dim); }
.ampsend .warn { border: 1px solid rgb(240 201 74 / .45); background: rgb(240 201 74 / .07); border-radius: 9px; padding: 10px 12px; line-height: 1.45; display: grid; grid-template-columns: 46px minmax(0, 1fr); gap: 12px; align-items: center; }
.ampsend .warn img { width: 46px; height: 40px; object-fit: contain; } .ampsend .warn b { font-weight: 600; } .ampsend .warn small { display: block; color: var(--dim); font-size: 12px; margin-top: 3px; }
.ampsend .ck { display: grid; grid-template-columns: 18px 44px minmax(0, 1fr) auto; gap: 10px; align-items: center; min-height: 36px; padding: 3px 10px; border-radius: 8px; background: var(--panel); border: 1px solid var(--line); }
.ampsend .ck input { width: 16px; height: 16px; margin: 0; accent-color: #b070e0; } .ampsend .ck.no { opacity: .5; }
.ampsend .ck em { font-style: normal; color: var(--dim); font-size: 12px; text-align: right; white-space: nowrap; }
.ampsend .ck b { font-weight: 600; } .ampsend .ck small { display: block; color: var(--dim); font-size: 11.5px; }
.ampsend .ck .eng { justify-self: start; }
.ampsend .ck i.mark { width: 16px; height: 16px; border-radius: 50%; display: grid; place-items: center; font-style: normal; font-size: 10px; font-weight: 700; background: #3a3f4b; }
.ampsend .ck i.mark.ok { background: #7fd48a; color: #10140f; } .ampsend .ck i.mark.bad { background: #ff6b5e; color: #1a0f0e; }
.ampsend .st { font-size: 12px; text-align: right; white-space: nowrap; } .ampsend .st.ok { color: #7fd48a; } .ampsend .st.bad { color: #ff8a80; } .ampsend .st.going { color: #f0c94a; }
.ampsend .sf { padding: 12px 20px 16px; border-top: 1px solid var(--line); display: flex; gap: 10px; align-items: center; }
.ampsend .sf .sp { flex: 0 0 0; } .ampsend .sf .sum { color: var(--dim); font-size: 12px; line-height: 1.4; min-width: 0; flex: 1 1 0; }
.ampsend .sf .btn { flex: none; }
.ampsend .sf .btn.pri { height: 36px; font-weight: 600; }
.ampsend .prog { display: grid; gap: 6px; } .ampsend .prog > div { display: flex; justify-content: space-between; color: var(--dim); font-size: 12px; }
.ampsend .bar { height: 6px; border-radius: 3px; background: #262a33; overflow: hidden; display: flex; } .ampsend .bar i { background: #7fd48a; } .ampsend .bar s { background: #ff6b5e; }
.ampsend .stop { border: 1px solid rgb(255 107 94 / .45); background: rgb(255 107 94 / .07); border-radius: 9px; padding: 10px 12px; line-height: 1.45; } .ampsend .stop b { font-weight: 600; }
.ampbox { display: grid; gap: 8px; }
.ampbox .vl { display: grid; gap: 4px; } .ampbox .vr { display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; gap: 8px; align-items: center; font-size: 12.5px; }
.ampbox .vr em { font-style: normal; color: var(--dim); font-size: 12px; text-align: right; } .ampbox .vr.bad em { color: #ff8a80; } .ampbox .vr.pc em, .ampbox .vr.going em { color: #f0c94a; }
.amp { padding: 16px 18px; display: grid; align-content: start; gap: 12px; min-width: 0; }
.amp h5 { display: flex; justify-content: space-between; margin: 0; } .amp h5 span { color: var(--dim); }
.amp .who { display: grid; grid-template-columns: 60px minmax(0, 1fr); gap: 12px; align-items: center; } .amp .who img { width: 60px; height: 50px; object-fit: contain; }
.amp .who b { display: block; font-size: 15.5px; font-weight: 600; overflow-wrap: anywhere; } .amp .who small { color: var(--dim); font-size: 12px; }
.amp .plays { font-size: 12.5px; color: var(--dim); line-height: 1.45; margin: 0; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.amp .silent { border: 1px solid rgb(233 166 90 / .5); background: rgb(233 166 90 / .08); border-radius: 9px; padding: 10px 12px; line-height: 1.45; font-size: 12.5px; }
.amp .silent b { color: #f2c38a; font-weight: 600; display: block; margin-bottom: 2px; font-size: 13px; }
.amp .others { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; color: var(--dim); font-size: 12px; }
.amp .kvx { display: grid; grid-template-columns: 96px 1fr; gap: 7px 10px; font-size: 12.5px; margin: 0; } .amp .kvx dt { color: var(--dim); } .amp .kvx dd { margin: 0; }
.cards > .ag, .cards > .agp { grid-column: 1 / -1; }
.ag { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; align-content: start; }
.at { position: relative; height: 124px; border-radius: 10px; border: 1px solid var(--line); background: #15181e; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) auto auto; justify-items: center; padding: 20px 8px 8px; text-align: center; min-width: 0; color: var(--ink); }
.at .n { position: absolute; left: 8px; top: 6px; font-size: 11px; color: var(--dim); }
.at img { height: 50px; width: 100%; object-fit: contain; filter: drop-shadow(0 6px 5px rgb(0 0 0 / .55)); }
.at b { font-size: 12.5px; font-weight: 600; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 4px; }
.at small { font-size: 11px; color: var(--faint); white-space: nowrap; max-width: 100%; overflow: hidden; text-overflow: ellipsis; display: inline-flex; gap: 5px; align-items: center; justify-content: center; }
.at small.miss { color: #b98a5a; } .at.miss img { filter: grayscale(.8) brightness(.55); } .at.miss b { color: var(--dim); }
.at.on { border-color: #b070e0; box-shadow: 0 0 0 1px #b070e0; background: #1b1723; } .at .use { position: absolute; right: 8px; top: 6px; font-size: 11px; color: #c99cf0; }
.tile .strip small.miss { color: #e9a65a; }
.vsw-box { display: grid; gap: 6px; min-width: 0; container-type: inline-size; }
.vsw-h { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; font-size: 12px; color: var(--dim); }
.vsw-h .vsw-l { color: var(--ink); font-weight: 600; font-size: 12.5px; } .vsw-n { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vsw { display: grid; grid-template-columns: repeat(var(--n, 4), minmax(0, 1fr)); gap: 2px; padding: 2px; border-radius: 8px; background: #121419; border: 1px solid var(--line); min-width: 0; }
.vsw > button { height: 30px; min-width: 0; display: flex; align-items: center; justify-content: center; gap: 5px; padding: 0 4px; border: 0; border-radius: 6px;
  background: none; color: var(--ink); font: inherit; font-size: 12px; white-space: nowrap; overflow: hidden; cursor: pointer; }
.vsw > button .w { overflow: hidden; text-overflow: ellipsis; } .vsw .pip { display: inline-block; width: 9px; height: 9px; border-radius: 2px; flex: none; }
.vsw > button:hover:not(.no):not(.on) { background: rgb(255 255 255 / .06); }
.vsw > button.on { background: rgb(176 112 224 / .2); box-shadow: inset 0 0 0 1px #b070e0; font-weight: 600; cursor: default; }
.vsw > button.no { color: #5d6370; cursor: not-allowed; } .vsw > button.no .pip { opacity: .6; } .vsw > button.going { color: #f0c94a; box-shadow: inset 0 0 0 1px rgb(240 201 74 / .6); }
.vsw[aria-busy=true] > button:not(.on) { cursor: progress; }
.vsw > button:focus-visible { outline: 2px solid #b070e0; outline-offset: 1px; }
@container (max-width: 230px) { .vsw > button { font-size: 11px; gap: 3px; } }
.vsw-why { display: grid; gap: 3px; font-size: 11.5px; color: var(--dim); }
.vsw-why > div { display: flex; align-items: center; gap: 2px; min-height: 22px; min-width: 0; }
.vsw-why > div > span { flex: 1 1 auto; min-width: 0; line-height: 1.35; overflow-wrap: anywhere; }
.vsw-why .btn.sm { flex: none; height: 22px; padding: 0 8px; font-size: 11.5px; }
.vsw-note { margin: 0; font-size: 12px; line-height: 1.4; color: #c99cf0; }
.vsw-said { margin: 0; font-size: 12px; line-height: 1.4; } .vsw-said.refused { color: #ff8a80; } .vsw-said.lost { color: #f0c94a; }
`;
if (typeof document !== 'undefined' && document.head && !document.getElementById('ampSendStyle')) {
  const style = document.createElement('style'); style.id = 'ampSendStyle'; style.textContent = AMP_CSS; document.head.append(style);
}
const AMP_CARET = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';
const ampsOn = () => ampsShown(typeof lib === 'undefined' ? null : lib);
const ampAsk = (doing, id, value) => ask('library', {do: doing, id, value});
const ampLibRow = id => ((lib && lib.rows) || []).find(r => r.id === id) || null;
const ampBadge = (v, dim) => engineBadgeNode(v, el, !!dim) || el('span');
const ampPip = (v, how) => el('i', 'pip k-' + v + (how === 'on' ? '' : ' ' + how));

// The number picker: a button, and a list of the 128 numbers (who is at each) under it. Keyboard: arrows, Home/End,
// Enter, Escape, digits jump to a number. onPick(n) or onPick(null) for "Take off the Floor" (offOff: not offered).
function ampNumberPick(id, current, onPick, {label = 'Number', off = false} = {}) {
  const b = el('button', 'numpick' + (current ? '' : ' none'));
  b.innerHTML = (current ? '<b>' + current + '</b>' : 'Pick') + AMP_CARET;
  b.setAttribute('aria-haspopup', 'listbox'); b.setAttribute('aria-expanded', 'false');
  b.setAttribute('aria-label', label + ': ' + (current ? current : 'none') + '. Pick a number');
  b.onclick = e => { e.stopPropagation(); ampNumberList(b, id, current, onPick, off); };
  return b;
}
function ampNumberList(anchor, id, current, onPick, off) {
  const old = document.querySelector('.numlist'); if (old) { old.remove(); if (old.dataset.for === id) return; }
  const amps = lib.amps, box = el('div', 'numlist'), options = [];
  box.setAttribute('role', 'listbox'); box.setAttribute('aria-label', 'Floor numbers'); box.dataset.for = id;
  for (let n = 1; n <= 128; n++) {
    const at = ampAt(amps, n, id), o = el('button'), words = at.free ? 'free' : at.own ? 'this amp' : (at.other.name || 'a capture this library does not know');
    o.setAttribute('role', 'option'); o.setAttribute('aria-selected', String(n === current)); o.tabIndex = -1; o.dataset.n = n;
    o.append(el('b', '', String(n)), el('span', '', words + (n === amps.nextFree ? ' · next free' : '')));
    o.setAttribute('aria-label', n + ', ' + words);
    o.onclick = () => { close(); if (n !== current) onPick(n); };
    options.push(o); box.append(o);
  }
  if (off && current) {
    const o = el('button', 'off'); o.setAttribute('role', 'option'); o.tabIndex = -1;
    o.append(el('b', '', '—'), el('span', '', 'Take off the Floor')); o.onclick = () => { close(); onPick(null); };
    options.push(o); box.append(o);
  }
  const close = () => { box.remove(); anchor.setAttribute('aria-expanded', 'false'); removeEventListener('pointerdown', away, true); anchor.focus(); };
  const away = e => { if (!box.contains(e.target) && e.target !== anchor) { box.remove(); anchor.setAttribute('aria-expanded', 'false'); removeEventListener('pointerdown', away, true); } };
  let typed = '', typedAt = 0;
  box.onkeydown = e => {
    const at = options.indexOf(document.activeElement), go = i => { const o = options[Math.max(0, Math.min(options.length - 1, i))]; o.focus(); };
    if (e.key === 'ArrowDown') go(at + 1); else if (e.key === 'ArrowUp') go(at - 1); else if (e.key === 'Home') go(0); else if (e.key === 'End') go(options.length - 1);
    else if (e.key === 'PageDown') go(at + 8); else if (e.key === 'PageUp') go(at - 8);
    else if (e.key === 'Escape' || e.key === 'Tab') { close(); } else if (/^\d$/.test(e.key)) {
      typed = Date.now() - typedAt < 900 ? typed + e.key : e.key; typedAt = Date.now();
      const n = Number(typed); if (n >= 1 && n <= 128) go(n - 1);
    } else return;
    e.preventDefault(); e.stopPropagation();
  };
  document.body.append(box);
  const r = anchor.getBoundingClientRect(), h = box.offsetHeight;
  box.style.left = Math.min(r.left, innerWidth - box.offsetWidth - 8) + 'px';
  box.style.top = (r.bottom + 4 + h > innerHeight - 8 ? Math.max(8, r.top - 4 - h) : r.bottom + 4) + 'px';
  anchor.setAttribute('aria-expanded', 'true');
  addEventListener('pointerdown', away, true);
  const start = options[(current || amps.nextFree || 1) - 1] || options[0];
  start.focus(); start.scrollIntoView({block: 'center'});
}

// What a pick of a number in the list does: an amp without one gets the send dialog; one with a number moves (asked
// first, the presets of both numbers said); null takes it off (asked first)
// (row.floorModels: a copy from before the versions counts too)
const ampOnFloor = (row, amp) => ampThere(amp) || Object.keys(row.floorModels || {}).length > 0;
async function ampPicked(row, n) {
  const amp = ampRow(lib.amps, row.id);
  if (n === null) {
    if (amp.takeBack && !ampOnFloor(row, amp)) { ampAsk('ampCancel', row.id); return; }      // (nothing is there yet)
    if (await confirmBox('Take “' + row.name + '” off the Floor? Every version at number ' + amp.num + ' comes off. It stays in your library. A preset known to play number ' + amp.num + ' keeps this from happening, and is named.', 'Take off the Floor')) ampAsk('ampOff', row.id);
    return;
  }
  if (amp.num === null || amp.num === undefined) { ampSendDialog(row, n); return; }
  const at = ampAt(lib.amps, n, row.id);
  const words = 'Move “' + row.name + '” from number ' + amp.num + ' to number ' + n + '? Its versions go to ' + n + ' and come off ' + amp.num + '. ' +
    (at.other ? 'It replaces ' + (at.other.name || 'the capture') + ' at number ' + n + ', which stays in your library. ' : '') +
    'Presets that play number ' + amp.num + ' would lose it, so the move stops if a preset known to this editor plays it.';
  if (await confirmBox(words, at.other ? 'Replace and move to ' + n : 'Move to ' + n)) ampAsk('ampMove', row.id, {num: n, replace: !!at.other});
}

// ---- the list (picture 2): the library's List layout on a version Floor -----------------------------------------------
function ampFrame(list, rows) {
  const box = document.querySelector('#vbody .lib2'), on = ampsOn() && libLayout === 'list';
  if (box) box.classList.toggle('amps', on);
  if (!on) return list;
  const t = ampList(rows);
  const trouble = list.querySelector('.trouble, .note2');
  if (trouble) t.prepend(trouble);
  return t;
}
function ampList(rows) {
  const amps = lib.amps, t = el('div', 'lt2 lrows'), h = el('div', 'ar h');
  t.setAttribute('role', 'table'); t.setAttribute('aria-label', 'Amps and their Floor numbers');
  h.setAttribute('role', 'row');
  for (const w of ['Number', '', 'Amp', ...AMP_VERSIONS, '']) {
    const s = el('span'); s.setAttribute('role', 'columnheader');
    if (AMP_NAMES[w]) { s.append(el('span', 'long', AMP_NAMES[w]), ampBadge(w)); s.lastChild.classList.add('short'); s.setAttribute('aria-label', AMP_NAMES[w]); } else s.textContent = w;
    h.append(s);
  }
  t.append(h);
  const num = r => { const n = ampRow(amps, r.id).num; return n === null || n === undefined ? 999 : n; };
  for (const r of rows.slice().sort((x, y) => num(x) - num(y) || 0)) {
    const amp = ampRow(amps, r.id), line = el('div', 'ar' + (r.id === libSelected ? ' on' : ''));
    line.setAttribute('role', 'row');
    const nm = el('div', 'nm'), b = el('b', '', r.name);
    b.title = r.name;
    nm.append(b, el('small', '', (r.gearLabel || 'Unsorted') + (r.instrument === 'bass' ? ' · bass' : '') + (amp.old ? ' · sent before versions' : '')));
    const pick = ampNumberPick(r.id, amp.num, n => ampPicked(r, n), {label: r.name + ' number', off: true});
    const pic = image(libPicture(r.icon, r), '', true, true);
    line.append(pick, pic, nm);
    for (const v of AMP_VERSIONS) {
      const c = ampCell(amp, v), cell = el(c.cls === 'make' ? 'button' : 'span', 'vc vc-' + c.cls);
      if (c.pip) cell.append(ampPip(v, c.pip));
      cell.append(el('span', 'w', c.words));
      cell.title = AMP_NAMES[v] + ': ' + (c.words === '—' ? 'not for this amp' : c.words);
      if (ampNote(amp, v)) cell.title += ' · ' + ampNote(amp, v);
      cell.setAttribute('role', 'cell');
      if (c.cls === 'bad') cell.title += ' · ' + (((amp.versions || {})[v] || {}).why || '');
      if (c.cls === 'make') { cell.title = 'Make the ' + AMP_NAMES[v] + ' version on this PC (' + AMP_MAKE[v] + ')'; cell.setAttribute('aria-label', 'Make ' + AMP_NAMES[v]); cell.onclick = () => ampMake(r, v); }
      else cell.setAttribute('aria-label', AMP_NAMES[v] + ': ' + (c.words === '—' ? 'not for this amp' : c.words));
      line.append(cell);
    }
    line.append(ampAct(r, amp));
    line.onclick = e => { if (e.target === line || e.target.closest('.nm')) { libSelected = r.id; drawLibrary(); } };
    t.append(line);
  }
  const sum = el('div', 'lsum'), s1 = el('span');
  s1.append(el('b', '', amps.nextFree ? 'Next free number: ' + amps.nextFree : 'Every number holds an amp'), amps.nextFree ? ' · an amp sent without a number goes there' : '');
  const key = el('span', 'key');
  key.append(ampPip('original', 'on'), 'on the Floor', ampPip('original', 'out'), 'to send', ampPip('original', 'bad'), 'did not arrive');
  sum.append(s1, key, el('span', 'f', '“Make” makes that version on this PC; “—”: that version is not for this amp'));
  if (amps.read === false) sum.append(el('span', 'f', 'The Floor’s numbers are not read yet: they come from this PC'));
  if (amps.problem) sum.append(el('span', 'f', amps.problem));
  t.append(sum);
  return t;
}
function ampBack(row, amp) {
  const back = el('button', 'btn sm', 'Take it back');
  back.title = 'It waits to go to number ' + amp.takeBack + '. Taken back, it is not sent.';
  back.onclick = e => { e.stopPropagation(); ampAsk('ampCancel', row.id); };
  return back;
}
function ampAct(r, amp) {
  const act = el('div', 'act'), what = ampButton(amp);
  act.setAttribute('role', 'cell');
  if (amp.takeBack) { act.append(ampBack(r, amp)); return act; }
  if (what.act === 'none' && !ampGoing(amp).length) { act.append(el('span', 'ok', what.words)); return act; }
  const b = el('button', 'btn sm' + (what.act === 'send' ? ' pri' : ''), what.words);
  if (what.act === 'none') { b.disabled = true; act.append(b); return act; }
  b.onclick = e => { e.stopPropagation(); if (what.act === 'pick') ampSendDialog(r, lib.amps.nextFree); else ampSendNow(r, amp.num, what.variants); };
  act.append(b);
  return act;
}
const ampMake = (row, v) => ask('levels', {do: 'optimize', arg: row.id, key: v});
function ampMeter(meter) {
  if (!ampsOn()) return;
  const said = ampMeterLines(lib.amps, (lib.rows || []).map(r => r.id)), bar = el('u'), i = el('i');
  i.style.width = (100 * said.share) + '%'; bar.append(i, el('s'));
  meter.replaceChildren(el('b', '', said.text), bar, ...(said.line ? [el('span', '', said.line)] : []));
}

// ---- the side in Pictures: "On the Floor" for one amp -------------------------------------------------------------------
function ampSideBox(row) {
  const amp = ampRow(lib.amps, row.id), there = ampOnFloor(row, amp), box = el('div', 'ampbox'), head = el('div', 'btnrow');
  head.append(el('h5', '', ampWhere(amp, there)), el('span', 'sp'),
    ampNumberPick(row.id, amp.num, n => ampPicked(row, n), {label: row.name + ' number', off: true}));
  box.append(head);
  const vl = el('div', 'vl');
  for (const v of AMP_VERSIONS) {
    const c = ampCell(amp, v);
    if (c.cls === 'no' && c.words === '—') continue;
    const line = el('div', 'vr ' + c.cls), words = el('div');
    words.append(el('b', '', AMP_NAMES[v]), ' · ' + AMP_BLOCKS[v] + ' blocks');
    line.append(ampBadge(v, c.pip !== 'on'), words, el('em', '', c.words));
    vl.append(line);
  }
  box.append(vl);
  const what = ampButton(amp), go = el('button', 'btn' + (what.act === 'send' ? ' pri' : ''), what.act === 'pick' ? 'Send to a number…' : what.words);
  go.disabled = what.act === 'none';
  go.onclick = () => what.act === 'pick' ? ampSendDialog(row, lib.amps.nextFree) : ampSendNow(row, amp.num, what.variants);
  const line = el('div', 'btnrow'); line.append(go);
  if (amp.takeBack) { const back = ampBack(row, amp); back.className = 'btn'; line.append(back); }
  if (amp.num && (there || !amp.takeBack)) { const off = el('button', 'btn', 'Take off the Floor'); off.onclick = () => ampPicked(row, null); line.append(el('span', 'sp'), off); }
  box.append(line);
  if (amp.message) box.append(el('span', 'note2', amp.message));
  return box;
}

// ---- the send dialog (picture 3), its progress and "stopped partway" (picture 4) ---------------------------------------
let ampDialog = null, ampUsers = {};
function ampDoneArrived(data) {
  if (data) ampSent.delete(data.id);
  if (!ampDialog || ampDialog.phase !== 'going' || !data || data.id !== ampDialog.row.id) return;
  ampDialog.said = {ok: !!data.ok, words: String(data.words || ''), queued: !!data.queued, touched: !!data.touched};
  if (ampDialog.draw) ampDialog.draw();
}
function ampUsersArrived(data) {
  if (data && Number.isInteger(data.num)) ampUsers[data.num] = {state: data.state, presets: Array.isArray(data.presets) ? data.presets.map(String) : [], all: data.all === true};
  if (ampDialog && ampDialog.draw) ampDialog.draw();
}
function ampShell(row, sub) {
  const shade = el('div', 'modal'), box = el('div', 'ampsend'), sh = el('div', 'sh'), t = el('div');
  box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-labelledby', 'ampSendTitle');
  const h = el('h4', '', 'Send ' + row.name + ' to the Floor'); h.id = 'ampSendTitle';
  t.append(h, el('small', '', sub));
  sh.append(image(libPicture(row.icon, row), '', true), t);
  const sb = el('div', 'sb'), sf = el('div', 'sf');
  box.append(sh, sb, sf); shade.append(box);
  return {shade, box, sb, sf, sub: t.lastChild};
}
function ampClose() {
  if (!ampDialog) return;
  clearInterval(ampDialog.timer); removeEventListener('keydown', ampDialog.keys, true);
  ampDialog.shade.remove(); ampDialog = null;
}
function ampSendDialog(row, n) {
  ampClose();
  ampUsers = {};                  // (asked again each time: a replace since changes who plays a number)
  const amps = lib.amps, amp0 = ampRow(amps, row.id);
  const from = libFromWords(row) === 'tone3000' ? ' · from TONE3000' : '';
  const shell = ampShell(row, (row.gearLabel || 'Unsorted') + from + ' · every version goes to one number');
  const d = ampDialog = {...shell, row, num: n || amps.nextFree || 1, ticked: new Set(ampWaiting(amp0)), phase: 'ask'};
  d.keys = e => { if (e.key === 'Escape' && !document.querySelector('.numlist')) { e.stopPropagation(); ampClose(); } };
  addEventListener('keydown', d.keys, true);
  d.draw = () => ampDrawAsk(d);
  d.draw();
  document.body.append(d.shade);
  const first = d.box.querySelector('.numpick'); if (first) first.focus();
}
function ampAskUsers(n) {
  if (!(n in ampUsers)) { ampUsers[n] = null; ampAsk('ampUsers', null, {num: n}); }
  return ampUsers[n];
}
function ampDrawAsk(d) {
  const amps = lib.amps, row = d.row, amp = ampRow(amps, row.id), n = d.num, at = ampAt(amps, n, row.id);
  for (const v of [...d.ticked]) if (!AMP_SENDABLE.includes(ampState(amp, v))) d.ticked.delete(v);
  const r1 = el('div', 'row'), numrow = el('div', 'numrow'), nb = el('div');
  nb.style.cssText = 'display:grid;gap:10px';
  const pick = ampNumberPick(row.id, n, m => { if (m !== d.num) delete ampUsers[m]; d.num = m; d.draw(); }, {label: 'Number'});
  numrow.append(pick, el('span', 'q', at.free ? 'free' : at.own ? 'its number' : at.other.what === 'unknown' ? 'holds a capture this library does not know' : at.other.what === 'damaged' ? 'holds damaged files' : 'holds another amp'));
  if (at.other && amps.nextFree && amps.nextFree !== n) {
    const free = el('button', 'btn sm', 'Use the next free number, ' + amps.nextFree);
    free.onclick = () => { delete ampUsers[amps.nextFree]; d.num = amps.nextFree; d.draw(); };
    numrow.append(el('span', 'sp'), free);
  }
  nb.append(numrow);
  if (!amps.nextFree && !at.own) nb.append(el('small', 'full', 'All ' + (amps.hi || 128) + ' numbers are taken. Pick the one to replace, or take a capture off the Floor first.'));
  if (at.other) {
    const warn = el('div', 'warn'), ww = el('div'), other = at.other.id ? ampLibRow(at.other.id) : null;
    const otherName = at.other.name || (at.other.what === 'damaged' ? 'the damaged files' : 'a capture this library does not know');
    ww.append(el('b', '', 'Replaces ' + otherName + ' at number ' + n),
      el('small', '', (other ? 'Its versions come off the Floor; it stays in your library. ' : 'It comes off the Floor. ') + ampUsersWords(ampAskUsers(n), n, row.name)));
    warn.append(other ? image(libPicture(other.icon, other), '', true) : el('span'), ww);
    warn.setAttribute('role', 'note');
    nb.append(warn);
  } else if (at.free) {
    const users = ampAskUsers(n), words = ampFreeWords(users, n, row.name);
    if (!users) nb.append(el('small', 'q', ampUsersWords(null, n, row.name)));   // (reading every preset can take half a minute)
    if (words) {
      const warn = el('div', 'warn'), ww = el('div');
      ww.append(el('b', '', 'Free, but not unused'), el('small', '', words));
      warn.append(el('span'), ww);
      warn.setAttribute('role', 'note');
      nb.append(warn);
    }
  }
  const lab = el('span', 'l', 'Number'); r1.append(lab, nb);
  const r2 = el('div', 'row'), vs = el('div');
  vs.style.cssText = 'display:grid;gap:5px';
  vs.setAttribute('role', 'group'); vs.setAttribute('aria-label', 'Versions to send');
  for (const v of AMP_VERSIONS) {
    const s = ampState(amp, v), line = el('label', 'ck' + (AMP_SENDABLE.includes(s) ? '' : ' no')), box = el('input'), words = el('div');
    box.type = 'checkbox';
    box.checked = d.ticked.has(v) || s === 'floor' || s === 'old';
    box.disabled = !AMP_SENDABLE.includes(s);
    box.onchange = () => { if (box.checked) d.ticked.add(v); else d.ticked.delete(v); d.draw(); };
    const said = {floor: 'On the Floor at number ' + amp.num, old: 'On the Floor at number ' + amp.num, pc: ampNote(amp, v) || 'For ' + AMP_BLOCKS[v] + ' blocks', bad: 'Did not arrive last time: send it again', damaged: 'Damaged on the Floor: sending it replaces it', damagedx: 'Damaged on the Floor, and not on this PC',
                  going: 'Being sent', make: 'Not made yet: make it first, ' + (AMP_MAKE[v] || 'a few minutes') + ' on this PC', noblock: 'This Floor has no ' + AMP_BLOCKS[v] + ' block',
                  no: v === 'pedal' ? 'Not for amps' : 'Not for pedals'}[s] || '';
    words.append(el('b', '', AMP_NAMES[v]), el('small', '', said));
    let end = el('em', '', AMP_SENDABLE.includes(s) ? AMP_SIZES[v] + ' KB' : '');
    if (s === 'make') { end = el('button', 'btn sm', 'Make'); end.setAttribute('aria-label', 'Make ' + AMP_NAMES[v]); end.onclick = e => { e.preventDefault(); ampMake(row, v); }; }
    line.append(box, ampBadge(v, !AMP_SENDABLE.includes(s) && s !== 'floor' && s !== 'old'), words, end);
    vs.append(line);
  }
  r2.append(el('span', 'l', 'Versions'), vs);
  const ticked = AMP_VERSIONS.filter(v => d.ticked.has(v)), sum = ampSum(ticked, amp);
  const words = el('div', 'sum'); words.append(sum.sum); if (sum.later) words.append(el('br'), sum.later);
  const cancel = el('button', 'btn', 'Cancel'), go = el('button', 'btn pri', (at.other ? 'Replace and send to number ' : 'Send to number ') + n);
  cancel.onclick = ampClose;
  go.disabled = !ticked.length;
  go.onclick = () => ampSendNow(row, n, ticked, !!at.other);
  const typing = document.activeElement && d.box.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') || document.activeElement.textContent : null;
  d.sb.replaceChildren(r1, r2);
  d.sf.replaceChildren(words, el('span', 'sp'), cancel, go);
  if (typing) { const again = [...d.box.querySelectorAll('button, input')].find(x => (x.getAttribute('aria-label') || x.textContent) === typing); if (again) again.focus(); }
}
// Send (from the list's button, the dialog, the block panel): the launcher sends at once through HX Edit when it can,
// else it waits for the close; the dialog shows each version as it goes and what did not arrive
function ampSendNow(row, n, variants, replace = false) {
  ampAsk('ampSend', row.id, {num: n, variants: variants.slice(), replace: !!replace});
  ampSent.set(row.id, {num: n, row, at: Date.now()});
  ampTake(lib.amps, n, row);
  if (!ampDialog || ampDialog.row.id !== row.id) {
    ampClose();
    const shell = ampShell(row, '');
    ampDialog = {...shell, row};
    ampDialog.keys = e => { if (e.key === 'Escape') { e.stopPropagation(); ampClose(); } };
    addEventListener('keydown', ampDialog.keys, true);
    document.body.append(ampDialog.shade);
  }
  const d = ampDialog;
  clearInterval(d.timer);
  Object.assign(d, {num: n, variants: variants.slice(), phase: 'going', since: Date.now(), said: null, replace: !!replace});
  d.draw = () => ampDrawGoing(d);
  d.timer = setInterval(() => d.draw(), 400);
  d.draw();
}
function ampDrawGoing(d) {
  const amp = ampRow(lib.amps, d.row.id), out = ampOutcome(amp, d.variants), n = d.num, verdict = ampVerdict(out, d.said);
  const over = verdict.kind !== 'working';      // (the launcher has said how the click came out)
  d.sub.textContent = 'Number ' + n + ' · sending ' + d.variants.length + (d.variants.length === 1 ? ' version' : ' versions');
  const prog = el('div', 'prog'), bar = el('div', 'bar'), ok = el('i'), bad = el('s'), line = el('div');
  ok.style.width = (100 * out.got / out.of) + '%'; bad.style.width = (over ? 100 * out.bad.length / out.of : 0) + '%'; bar.append(ok, bad);
  prog.setAttribute('role', 'progressbar'); prog.setAttribute('aria-valuemin', '0'); prog.setAttribute('aria-valuemax', String(out.of)); prog.setAttribute('aria-valuenow', String(out.got));
  line.append(el('span', '', out.got + ' of ' + out.of + (out.of === 1 ? ' version' : ' versions') + ' on the Floor'),
    el('span', '', {done: 'Done', waiting: 'Waiting', stopped: 'Stopped', nothing: 'Nothing was sent'}[verdict.kind] || amp.live || 'Sending…'));
  prog.append(bar, line);
  const vs = el('div'); vs.style.cssText = 'display:grid;gap:5px';
  for (const v of d.variants) {
    const s = ampState(amp, v), arrived = ['floor', 'old'].includes(s), failed = s === 'bad' && over, r = el('div', 'ck'), w = el('div');
    const still = verdict.kind === 'nothing' && !arrived;
    w.append(el('b', '', AMP_NAMES[v]), el('small', '', arrived ? 'Sent and checked on the Floor' : failed ? ampCap(((amp.versions[v] || {}).why || 'It did not arrive').replace(/^Did not arrive: /, '')) : still ? 'Not sent' : s === 'going' ? ((amp.versions[v] || {}).words || 'Waiting to go') : 'Waiting'));
    r.append(el('i', 'mark ' + (arrived ? 'ok' : failed ? 'bad' : ''), arrived ? '✓' : failed ? '✕' : ''), ampBadge(v, !arrived), w,
      el('span', 'st ' + (arrived ? 'ok' : failed || still ? 'bad' : 'going'), arrived ? 'Arrived' : failed ? 'Did not arrive' : still ? 'Not sent' : 'Sending'));
    vs.append(r);
  }
  const parts = [prog, vs], sf = [];
  // (the number still holds another amp: a send again replaces it again, as the first one did)
  const at = ampAt(lib.amps, n, d.row.id), replaceAgain = !!(d.replace && at.other);
  // (another amp has the number by now, and it was not to be replaced: the next free number is offered, not that one)
  const free = at.other && !at.own && !d.replace ? lib.amps.nextFree : null, to = free || n;
  const againWords = what => (replaceAgain ? 'Replace and send ' : 'Send ') + what + ' to number ' + to;
  if (verdict.kind === 'nothing') {
    const stop = el('div', 'stop');
    stop.setAttribute('role', 'alert');
    stop.append(el('b', '', verdict.words), el('br'), ampNothingWords(n, at.other && !(at.other.id && !ampThere(ampRow(lib.amps, at.other.id))) ? at.other.name || 'what it played' : '', d.said.touched));
    parts.push(stop);
    const retry = replaceAgain || d.said.touched || !!free;
    const close = el('button', retry ? 'btn' : 'btn pri', retry ? 'Later' : 'Close');
    close.onclick = ampClose;
    sf.push(el('div', 'sum', 'Nothing was sent.'), el('span', 'sp'), close);
    if (retry) {                      // (the replace or the move stopped before it was finished: the retry finishes it)
      const again = el('button', 'btn pri', againWords(d.variants.length === 1 ? AMP_NAMES[d.variants[0]] : d.variants.length + ' versions'));
      again.onclick = () => ampSendNow(d.row, to, d.variants, replaceAgain);
      sf.push(again);
    }
    clearInterval(d.timer);
  } else if (verdict.kind === 'stopped') {
    const stop = el('div', 'stop'), on = d.variants.filter(v => ['floor', 'old'].includes(ampState(amp, v)));
    const left = d.variants.filter(v => !on.includes(v));
    stop.setAttribute('role', 'alert');
    stop.append(el('b', '', verdict.words), el('br'),
      (on.length ? 'Number ' + n + ' plays ' + d.row.name + ' in ' + on.map(v => AMP_BLOCKS[v]).join(' and ') + ' blocks now. ' : '') +
      'Nothing half-sent stays on the Floor: ' + left.map(v => AMP_BLOCKS[v]).join(' and ') + ' blocks on number ' + n + ' do not play it until ' + left.map(v => AMP_NAMES[v]).join(' and ') + (left.length === 1 ? ' arrives.' : ' arrive.'));
    parts.push(stop);
    const later = el('button', 'btn', 'Later'), again = el('button', 'btn pri', againWords(left.length === 1 ? AMP_NAMES[left[0]] : left.length + ' versions'));
    later.onclick = ampClose; again.onclick = () => ampSendNow(d.row, to, left, replaceAgain);
    sf.push(el('div', 'sum', 'Plug the Floor back in if it stopped answering, then send what is missing.'), el('span', 'sp'), later, again);
    clearInterval(d.timer);
  } else {
    const done = verdict.kind === 'done', close = el('button', done ? 'btn pri' : 'btn', done ? 'Done' : 'Close');
    close.onclick = ampClose;
    sf.push(el('div', 'sum', done ? 'Every NAM block set to number ' + n + ' plays ' + d.row.name + '.' : verdict.kind === 'waiting' ? verdict.words : 'Keep the Floor connected until it is done.'), el('span', 'sp'), close);
    if (done) clearInterval(d.timer);
  }
  const focused = document.activeElement && d.box.contains(document.activeElement) ? document.activeElement.textContent : null;
  d.sb.replaceChildren(...parts);
  d.sf.replaceChildren(...sf);
  const again = [...d.sf.querySelectorAll('button')].find(b => b.textContent === focused) || d.sf.querySelector('.btn.pri') || d.sf.querySelector('button');
  if (again && (focused !== null || !d.box.contains(document.activeElement))) again.focus();
}

// ---- a NAM block (pictures 5 and 6): its panel, its picker and its tile -----------------------------------------------
const ampCapture = block => ampsOn() ? ampOnBlock(lib.amps, lib.rows, block, ampFloorList(lib.storeSlots, lib.amps)) : null;
function ampPanel(block) {
  const on = ampCapture(block);
  if (!on) return null;
  const box = el('aside', 'capt amp'), h = el('h5', '', 'Amp on this block'), hNum = el('span', '', 'Number ' + on.num); h.append(hNum); box.append(h);
  // (Amp per snapshot: the amps by number and their snapshots, the Version row for every amp, snapshot_amps.js)
  const snap = typeof snapAmpsPanel === 'function' ? snapAmpsPanel(block) : null;
  if (snap) {
    hNum.textContent = 'Per snapshot';
    box.append(snap.side);
    const versions = ampVersionRow(block, on); if (versions) box.append(versions);
    const sum = el('p', 'plays'); sum.append(ampBadge(on.variant), snap.summary); box.append(sum);
    if (snap.check) box.append(snap.check);
    ampPanelTail(block, on, box, snap.change);
    return box;
  }
  const who = el('div', 'who'), w = el('div');
  w.append(el('b', '', on.id || on.floorOnly ? on.name : 'Nothing at number ' + on.num), el('small', '', on.row ? (on.row.gearLabel || 'Unsorted') + (libFromWords(on.row) === 'tone3000' ? ' · from TONE3000' : '') : on.floorOnly ? 'On the Floor, not in your library' : on.id ? 'A capture this library does not know' : 'No amp is at this number'));
  who.append(image(on.row ? libPicture(on.row.icon, on.row) : [], '', true), w); box.append(who);
  const versions = ampVersionRow(block, on); if (versions) box.append(versions);     // (its Version: every version of the amp)
  const name = AMP_NAMES[on.variant], blockName = AMP_BLOCKS[on.variant];
  // (two Lite blocks of this amp on its DSP: the Version row says which version both play, issue 76)
  const two = AMP_LITE_ORDER.includes(on.variant) && ampLiteMates(block, typeof state !== 'undefined' && state ? state.blocks : [], on.num).length > 0;
  if (!on.missing && two && versions) {
    // (said by the row's note)
  } else if (!on.missing) {
    const p = el('p', 'plays'); p.append(ampBadge(on.variant), 'This ' + blockName + ' block plays its ' + name + '.'); box.append(p);
  } else if (on.amp) {
    const sil = el('div', 'silent'), why = {pc: ampNote(on.amp, on.variant) ? ampSentence(ampNote(on.amp, on.variant)) : 'It is on this PC, but not sent to number ' + on.num + ' yet.', bad: 'It is on this PC, but its send to number ' + on.num + ' did not arrive.',
      damaged: 'Its file at number ' + on.num + ' is damaged. Send it again from this PC to replace it.', damagedx: 'Its file at number ' + on.num + ' is damaged, and this PC has no copy to send. Take the amp off, or replace it.',
      going: 'It is on its way to number ' + on.num + '.', make: 'It is not made yet: make it on this PC first.', noblock: 'This Floor has no ' + blockName + ' block.',
      other: 'It is at number ' + on.amp.num + ', not at number ' + on.num + '.',
      absent: 'The Floor has no ' + name + ' of it, and it is not in your library.',
      no: 'This amp has no ' + name + ' version' + (on.variant === 'pedal' ? ': it is not a pedal.' : '.')}[on.state] || '';
    sil.setAttribute('role', 'status');
    sil.append(el('b', '', ampSilentWords(on.state, name)), 'This ' + blockName + ' block plays the amp’s ' + name + ' version. ' + why);
    box.append(sil);
    const row = el('div', 'btnrow');
    if (AMP_SENDABLE.includes(on.state) && on.row) { const go = el('button', 'btn pri', 'Send ' + name + ' to number ' + on.num); go.onclick = () => ampSendNow(on.row, on.num, [on.variant]); row.append(go); }
    if (on.state === 'make' && on.row) { const mk = el('button', 'btn pri', 'Make ' + name); mk.onclick = () => ampMake(on.row, on.variant); row.append(mk); }
    if (row.childElementCount) box.append(row);
    const there = AMP_VERSIONS.filter(v => ['floor', 'old'].includes(ampStateAt(lib.amps, on.amp, v, on.num, (on.row || {}).floorModels)));
    if (there.length) { const others = el('div', 'others'); others.append('On the Floor at number ' + on.num + ':', ...there.map(v => ampBadge(v))); box.append(others); }
  } else {
    const damaged = ((lib.amps.numbers || {})[String(on.num)] || {}).what === 'damaged';
    const sil = el('div', 'silent'); sil.append(el('b', '', on.id ? 'Not known here' : damaged ? 'Damaged files at number ' + on.num : 'Nothing at number ' + on.num), on.id ? 'A capture this library does not know is at number ' + on.num + '.' : damaged ? 'Number ' + on.num + ' holds damaged files whose amp cannot be read. Send an amp there with Replace, or pick another number.' : 'Pick an amp for this block, or send one to number ' + on.num + '.'); box.append(sil);
  }
  ampPanelTail(block, on, box, 'Change amp');
  return box;
}
// The panel's end: the block's share of its DSP, Change amp and the library
function ampPanelTail(block, on, box, changeWords) {
  const nam = typeof costOf === 'function' ? costOf(costKey(block)) : NaN, view = typeof dsp !== 'undefined' && dsp && dsp[block.dsp], budget = view && view.budget ? view.budget : 75;
  if (Number.isFinite(nam) && nam > 0) {
    const kv = el('dl', 'kvx'); kv.append(el('dt', '', 'This block'), el('dd', '', Math.round(100 * nam / budget) + '% of DSP ' + (block.dsp + 1)));
    if (view && typeof view.used === 'number' && view.budget) kv.append(el('dt', '', 'DSP ' + (block.dsp + 1) + ' in all'), el('dd', '', Math.round(100 * view.used / view.budget) + '% in use'));
    box.append(kv);
  }
  const row = el('div', 'btnrow'), change = el('button', 'btn' + (on.missing ? '' : ' pri'));
  change.innerHTML = (typeof ICON !== 'undefined' && ICON.swap ? ICON.swap : '') + changeWords; change.onclick = () => openPicker('captures');
  const lib2 = el('button', 'btn', 'Open the NAM library'); lib2.onclick = () => setView('open', 'library');
  row.append(change, lib2); box.append(row);
}
// ---- the Version row on the block (Workbench and Rig on stage: in ampPanel; Classic+: under its capture line) ----------
let ampSwitch = null;           // the switch in flight: {dsp, id, from, to, num, at, assign}
let ampSwitchSaid = null;       // what the last switch left to say on that block: {dsp, id, text, kind: 'refused' | 'lost'}
// The Floor's Preset Spillover as Floor settings read it at this start ('On', 'Off', or null: not read)
function ampSpillover() {
  const view = typeof options !== 'undefined' && options && options.floorSettings;
  for (const c of (view && Array.isArray(view.categories) ? view.categories : [])) for (const p of c.pages || []) for (const r of p.rows || []) {
    if (r && r.id === 128 && !r.missing && !r.unknown) return r.value === 'On' || r.value === 'Off' ? r.value : null;
  }
  return null;
}
// The switch in flight on a block: this row's own, or one that puts the snapshots back after it (snapshot_amps.js)
function ampVersionPending(block) {
  if (ampSwitch && ampSwitch.dsp === block.dsp && ampSwitch.id === block.id) return ampSwitch;
  return typeof snapRowPending === 'function' ? snapRowPending(block) : null;
}
function ampVersionFacts(block, on) {
  const space = typeof room === 'function' ? room(block) : null;
  const need = engine => typeof workbenchNamLoad === 'function' ? workbenchNamLoad(catalog && catalog.loads, engine) : NaN;
  const pending = ampVersionPending(block);
  const beside = engine => typeof workbenchFullBeside === 'function' ? workbenchFullBeside(engine, block, state && state.blocks, catalog && catalog.models) : '';
  const every = typeof snapAmpsOn === 'function' && snapAmpsOn(block);     // (Amp per snapshot: snapshot_amps.js)
  // (the Floor's version rule for a block whose amp is the same in every snapshot: the EXP / footswitch amps of its Model;
  // per snapshot, the check box says it, snapshot_amps.js snapRule)
  const rule = v => typeof snapRule === 'function' ? (snapRule(block, v) || {}).check || null : null;
  return ampVersionChoices(on, {block, blocks: state && state.blocks, room: space, need, models: catalog && catalog.models, spill: ampSpillover(), pending, beside, every, rule});
}
// The row (null when it has nothing to switch between): one segment per version, its reasons and its notes
function ampVersionRow(block, on) {
  const facts = ampVersionFacts(block, on);
  if (!facts) return null;
  const pending = ampVersionPending(block);
  const box = el('div', 'vsw-box'), seg = el('div', 'vsw'), label = el('span', 'vsw-l', facts.auto ? 'Version: Auto' : 'Version'), options_ = [];
  label.id = 'vswLabel-' + block.dsp + '-' + block.id;
  seg.setAttribute('role', 'listbox'); seg.setAttribute('aria-labelledby', label.id); seg.setAttribute('aria-orientation', 'horizontal');
  seg.style.setProperty('--n', String(facts.segments.length));
  if (facts.busy) seg.setAttribute('aria-busy', 'true');
  for (const s of facts.segments) {
    const o = el('button', 'vs-' + s.v + (s.current ? ' on' : '') + (s.can || s.current ? '' : ' no') + (facts.busy && pending.to === AMP_VERSION_BLOCK[s.v] ? ' going' : ''));
    o.setAttribute('role', 'option'); o.setAttribute('aria-selected', String(s.current));
    if (!s.can && !s.current) o.setAttribute('aria-disabled', 'true');
    o.tabIndex = s.current ? 0 : -1; o.dataset.v = s.v;
    o.append(ampPip(s.v, s.can || s.current ? 'on' : 'out'), el('span', 'w', s.name));
    const plays = s.plays ? ' Both blocks play ' + AMP_NAMES[s.plays] + ': the Floor loads the lightest version.' : '';
    o.title = s.block + (s.current ? ' · on this block' : '') + ': ' + s.why + '.' + plays;
    o.setAttribute('aria-label', s.name + (s.current ? ', on this block' : s.can ? '' : ', ' + s.why) + '.' + plays);
    o.onclick = () => ampVersionPick(block, on, s);
    options_.push(o); seg.append(o);
  }
  seg.onkeydown = e => {
    const at = options_.indexOf(document.activeElement), go = i => { const o = options_[Math.max(0, Math.min(options_.length - 1, i))]; options_.forEach(x => { x.tabIndex = -1; }); o.tabIndex = 0; o.focus(); };
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') go(at + 1); else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') go(at - 1);
    else if (e.key === 'Home') go(0); else if (e.key === 'End') go(options_.length - 1);
    else if (e.key === 'Enter' || e.key === ' ') { if (at >= 0) options_[at].click(); } else return;
    e.preventDefault(); e.stopPropagation();
  };
  const head = el('div', 'vsw-h'); head.append(label, el('span', 'vsw-n', facts.busy ? 'Switching…' : facts.every ? 'For every amp' : 'Number ' + facts.num + ' stays'));
  box.append(head, seg);
  // (the versions that cannot be picked: why, and the Send or Make that would change it)
  const why = el('div', 'vsw-why');
  const absent = facts.segments.filter(x => !x.can && !x.current && x.why.startsWith('Not on the Floor. Only'));
  if (absent.length) { const line = el('div'); line.append(...absent.map(x => ampBadge(x.v, true)), el('span', '', 'Not on the Floor. Only an amp in your library can be made in another version.')); why.append(line); }
  for (const s of facts.segments.filter(x => !x.can && !x.current && !facts.every && !absent.includes(x))) {
    const line = el('div'); line.append(ampBadge(s.v, true), el('span', '', s.name + ': ' + s.why));
    if (s.offer === 'send' && on.row) { const b = el('button', 'btn sm', 'Send'); b.setAttribute('aria-label', 'Send ' + s.name + ' to number ' + facts.num); b.onclick = () => ampSendNow(on.row, facts.num, [s.v]); line.append(b); }
    if (s.offer === 'make' && on.row) { const b = el('button', 'btn sm', 'Make'); b.setAttribute('aria-label', 'Make ' + s.name); b.onclick = () => ampMake(on.row, s.v); line.append(b); }
    why.append(line);
  }
  if (why.childElementCount) box.append(why);
  if (facts.note) { const n = el('p', 'vsw-note', facts.note); n.setAttribute('role', 'note'); box.append(n); }
  const said = ampSwitchSaid && ampSwitchSaid.dsp === block.dsp && ampSwitchSaid.id === block.id ? ampSwitchSaid : null;
  if (said) { const s = el('p', 'vsw-said ' + said.kind, said.text); s.setAttribute('role', said.kind === 'refused' ? 'alert' : 'status'); box.append(s); }
  // (a block with a knob that snapshots move: its switch and what came back, with Put back: snapshot_amps.js)
  const snaps = !said && typeof snapRowSaid === 'function' ? snapRowSaid(block) : null;
  if (snaps) box.append(snaps);
  return box;
}
// A segment picked: nothing while a switch is in flight, nothing for the version on the block or one that cannot be
// picked (its line says why); else the launcher's "version" ask, the block's type changed with its number kept
function ampVersionPick(block, on, s) {
  if (ampSwitch && Date.now() - ampSwitch.at <= AMP_SWITCH_MS) return false;
  // (Amp per snapshot: the check of every amp first, snapshot_amps.js; nothing changes until its Switch. A knob that
  // snapshots move: a warning first, then every snapshot's value put back)
  if (typeof snapAmpsVersionPick === 'function' && snapAmpsVersionPick(block, on, s)) { ampSwitchSaid = null; return false; }
  if (s.current || !s.can) return false;
  const assign = state && state.assign && state.assign.dsp === block.dsp && state.assign.id === block.id ? state.assign : null;
  ampSwitch = {dsp: block.dsp, id: block.id, from: block.model, to: AMP_VERSION_BLOCK[s.v], num: on.num, at: Date.now(), assign};
  ampSwitchSaid = null;
  ask('version', {dsp: block.dsp, id: block.id, slot: on.num, engine: AMP_VERSION_BLOCK[s.v]});
  if (typeof shownPanel !== 'undefined') shownPanel = '';
  if (typeof drawPanel === 'function' && catalog && state) drawPanel();
  return true;
}
// Each reading of the chain (workbench.html receive): a switch seen, or a change made on the Floor or in HX Edit
function ampSwitchReading(now) {
  if (!ampSwitch || !now) return;
  const block = (now.blocks || []).find(b => b && b.dsp === ampSwitch.dsp && b.id === ampSwitch.id);
  const was = ampSwitch, next = ampSwitchSettle(ampSwitch, block, Date.now());
  ampSwitch = next.pending;
  if (next.said) ampSwitchSaid = {dsp: was.dsp, id: was.id, text: next.said, kind: 'refused'};
  if (next.landed) {
    // (what HX Edit did not keep, once its reading of the block's assignments came with the new type)
    const after = now.assign && now.assign.dsp === was.dsp && now.assign.id === was.id ? now.assign : null;
    const lost = ampSwitchLost(was.assign, after);
    if (lost.length) ampSwitchSaid = {dsp: was.dsp, id: was.id, kind: 'lost', text: 'HX Edit did not keep ' + lost.join(', ') + '. Check the block before you save.'};
  }
  if (was !== ampSwitch && typeof shownPanel !== 'undefined') shownPanel = '';
}
// A notice from the launcher or HX Edit while a switch is in flight: the switch was refused, the block is as it was
function ampSwitchRefused(text) {
  if (!ampSwitch) return;
  ampSwitchSaid = {dsp: ampSwitch.dsp, id: ampSwitch.id, kind: 'refused', text: 'Not switched: ' + String(text || 'HX Edit did not make that change.')};
  ampSwitch = null;
}
// Classic+'s Edit area: the same row under the capture line (null without amps, or with nothing to switch)
function ampVersionLine(block) {
  const on = ampCapture(block);
  return on ? ampVersionRow(block, on) : null;
}

// The picker's captures on a version Floor: every amp with a number, as a tile, said what this block plays of it
// The picker's chips count the amp tiles (kinds: ['', ...kind names], in the chips' order)
function ampChipCounts(rows, kinds, kindOf) {
  return kinds.map(kind => rows.filter(row => !kind || kindOf(row) === kind).length);
}
function ampPickerCards(block, cards, query, seg) {
  if (!ampsOn() || block.isPlace || !AMP_ENGINES[block.model]) return;
  const want = AMP_ENGINES[block.model], on = ampCapture(block), amps = lib.amps, q = String(query || '').trim().toLowerCase();
  const all = Object.entries(amps.numbers || {}).map(([n, spot]) => ({n: Number(n), spot})).filter(x => x.spot.id && x.spot.what === 'amp')
    .map(x => ({...x, row: ampLibRow(x.spot.id), amp: ampRow(amps, x.spot.id)})).filter(x => x.row);
  // (and the amps only the Floor knows, by the Floor's name: a new PC, or another library)
  for (const [n, spot] of Object.entries(amps.numbers || {})) {
    const held = (amps.held || {})[n];
    if (spot.id || spot.what === 'damaged' || !Array.isArray(held) || !held.length) continue;
    all.push({n: Number(n), spot, row: {name: spot.name || 'Number ' + n, icon: spot.icon || '', gear: spot.gear || ''},
              amp: ampFloorOnlyRow({num: Number(n), variant: held[0], lacks: true}, want, held)});
  }
  all.sort((a, b) => a.n - b.n);
  if (seg && typeof pickedTab !== 'undefined' && pickedTab === 'all' && typeof namKinds === 'function' && typeof namKind === 'function') {
    const counts = ampChipCounts(all.map(x => x.row), ['', ...namKinds().map(k => k.name)], namKind);
    [...seg.children].forEach((button, i) => { const b = button.querySelector('b.num'); if (b && i < counts.length) b.textContent = String(counts[i]); });
  }
  // (the Floor's rule, the owner's decision 1: a block's Model only an amp that has the block's version; the others are
  // not offered, as the Floor's Model knob skips them. amp_rule.js, the launcher's table lib.amps.held)
  const table = typeof ampRuleTable === 'function' ? ampRuleTable(amps.held) : null;
  const offered = all.filter(x => ['floor', 'old'].includes(ampStateAt(amps, x.amp, want, x.n, x.row.floorModels)) && (typeof ampRuleOffers !== 'function' || ampRuleOffers(table, x.n, want)));
  const hidden = all.length - offered.length;
  const items = offered.filter(x => !q || x.row.name.toLowerCase().includes(q) || String(x.n) === q)
    .filter(x => typeof pickedKind === 'undefined' || !pickedKind || typeof namKind !== 'function' || namKind(x.row) === pickedKind);
  const g = el('div', 'ag');
  g.setAttribute('role', 'listbox'); g.setAttribute('aria-label', 'Amps by number');
  for (const x of items) {
    const s = ampStateAt(amps, x.amp, want, x.n, x.row.floorModels), has = ['floor', 'old'].includes(s), here = on && on.num === x.n;
    const t = el('button', 'at' + (has ? '' : ' miss') + (here ? ' on' : ''));
    t.setAttribute('role', 'option'); t.setAttribute('aria-selected', String(!!here));
    t.append(el('span', 'n', 'Number ' + x.n), image(libPicture(x.row.icon, x.row), '', true, true), el('b', '', x.row.name));
    if (here) t.append(el('span', 'use', 'on this block'));
    const small = el('small', has ? '' : 'miss');
    if (has) small.append(ampBadge(want), 'plays its ' + AMP_NAMES[want]);
    else small.textContent = ['damaged', 'damagedx'].includes(s) ? 'Damaged' : ['pc', 'bad', 'going'].includes(s) ? 'Not sent yet' : s === 'no' ? (want === 'pedal' ? 'Not a pedal' : 'No ' + AMP_NAMES[want]) : 'Not made yet';
    if (!has) small.title = AMP_NAMES[want] + ' ' + ({pc: 'is on this PC, not sent to number ' + x.n, bad: 'did not arrive at number ' + x.n, going: 'is on its way to number ' + x.n, make: 'is not made yet: make it in the NAM library', noblock: 'has no block on this Floor'}[s] || 'is not a version of this amp') + '. This block does not play it.';
    t.append(small);
    t.setAttribute('aria-label', 'Number ' + x.n + ', ' + x.row.name + ', ' + small.textContent);
    t.onclick = () => ampPickNumber(block, x.n, x.row);
    g.append(t);
  }
  const head = el('p', 'agp', (items.length ? 'Pick an amp by name. The block keeps its type and plays that amp’s ' + AMP_NAMES[want] + '.' : q ? 'No amp here matches.' : hidden ? 'No amp on the Floor has ' + (want === 'original' ? 'an ' : 'a ') + AMP_NAMES[want] + ' yet.' : 'No amp has a number yet. Send one from the NAM library.') +
    (hidden ? ' Only amps with ' + (want === 'original' ? 'an ' : 'a ') + AMP_NAMES[want] + ' on the Floor are listed (' + hidden + (hidden === 1 ? ' amp has' : ' amps have') + ' none).' : ''));
  cards.replaceChildren(head, g);
}
function ampPickNumber(block, n, row) {
  if (block.model === WORKBENCH_FULL) { putFull(block, {slot: n, name: row.name, icon: row.icon, gear: row.gear, id: row.id, variant: 'full'}); return; }
  if (Number.isInteger(block.slot) && block.slot === n) return;
  ask('capture', {dsp: block.dsp, id: block.id, slot: n, engine: block.model});
}
// What the chain tile of a NAM block says when its version is not at its number, else ''. At another number than the amp's
// own only the Floor's table (amps.held) tells what is there: until it is read nothing is said
function ampTileWords(on, amps) {
  if (!on || !on.missing || !on.amp) return '';
  if (on.amp.num !== on.num && !(amps || {}).held) return '';
  return on.state === 'damaged' || on.state === 'damagedx' ? 'Damaged' : 'No ' + AMP_NAMES[on.variant];
}
// (also part of what the chain is drawn anew for, chainNames: a table read later, or a version that arrives, changes it)
const ampTileSays = block => ampTileWords(ampCapture(block), typeof lib !== 'undefined' && lib ? lib.amps : null);
// Said under its name
function ampTileMark(block, strip) {
  const words = ampTileSays(block), small = words && strip.querySelector('small');
  if (small) { small.textContent = words; small.classList.add('miss'); }
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {ampTileWords, ampStillTaken, ampThere, ampWhere, ampTake, ampFreeWords, ampSilentWords, ampVerdict, ampNothingWords, ampChipCounts, ampCap, ampSentence, AMP_VERSIONS, AMP_NAMES, ampsShown, ampRow, ampWaiting, ampButton, ampCell, ampMeterLines, ampAt, ampSum, ampUsersWords, ampOutcome, ampOnBlock, ampFloorList, ampFloorOnlyRow, ampVersionChoices};
}
