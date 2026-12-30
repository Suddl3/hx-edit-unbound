'use strict';

// The Workbench's chain (workbench.html): each DSP drawn as a path of eight fixed places, lane B under lane A between
// the split and the mixer, from what focus_view.js reads (focusSnapshot's blocks). Pure: tests run it with node.
//
// How a preset keeps its routing (HX Edit's .hlx, the same names in the edit buffer):
//   a block: @position 0..7 (its place) and @path (0 lane A, 1 lane B);
//   split / join: @position, the gap the split or the mixer sits in (the split before place k, the mixer before
//     place k, 8 = after the last place); lane B runs over the places between them;
//   inputB: @input, where lane B takes its signal when the split was dragged down;
//   outputB: @output, where lane B goes when the mixer was dragged down;
//   global @topology0 / @topology1: the path's shape in one word: "A" one lane, "SABJ" a split and a mixer, "SAB" no
//     mixer (two outputs), "ABJ" no split (two inputs), "AB" two separate lanes. When it is there it decides; else
//     (an older reading) the shape is worked out from the blocks: a stock new preset keeps outputB at 1 with no lane B
//     at all, so outputB counts only on a path with a lane B and the mixer at the end.
//   outputA of path 1: 2, 3 or 4 sends it into path 2 (Path 2A, 2B or 2A+B).
const WORKBENCH_PLACES = 8;
const WORKBENCH_INTO_PATH_2 = Object.freeze({2: ['A'], 3: ['B'], 4: ['A', 'B']});

function workbenchName(list, code) {
  // A short name from HX Edit's own list ("Multi (Guitar, Aux, Variax)" -> "Multi").
  if (!Number.isInteger(code)) return '';
  const name = Array.isArray(list) && typeof list[code] === 'string' ? list[code] : code === 0 ? 'None' : 'Input ' + code;
  return name.replace(/\s*\(.*\)\s*$/, '').trim();
}

function workbenchShape(word) {
  // {laneB, split, join} from HX Edit's topology word, or null for a word it does not know.
  if (typeof word !== 'string' || !/^S?AB?J?$/.test(word) || (word.includes('J') && !word.includes('B')) || (word.startsWith('S') && !word.includes('B'))) return null;
  const laneB = word.includes('B');
  return {laneB, split: laneB && word.startsWith('S'), join: laneB && word.endsWith('J')};
}

function workbenchPaths(blocks, names = {}, topology = []) {
  const all = Array.isArray(blocks) ? blocks : [];
  const inputs = names.inputs || [], outputs = names.outputs || [];
  const find = (dsp, id) => all.find(block => block.dsp === dsp && block.id === id) || null;
  const first = find(0, 'outputA'), fed = first && WORKBENCH_INTO_PATH_2[first.output] || [];
  const paths = [];
  for (const dsp of [0, 1]) {
    // (a block named "pending": one the page shows where a change it asked for will put it, workbenchPending)
    // ("full-engine": the NAM Full engine's stand-in, workbenchFullEngineShown)
    const chain = all.filter(block => block.dsp === dsp && /^(block\d{1,2}|pending|full-engine)$/.test(block.id) && Number.isInteger(block.position)
                                     && block.position >= 0 && block.position < WORKBENCH_PLACES);
    const a = Array(WORKBENCH_PLACES).fill(null), b = Array(WORKBENCH_PLACES).fill(null);
    for (const block of chain) (block.path === 1 ? b : a)[block.position] = block;
    const inputA = find(dsp, 'inputA'), inputB = find(dsp, 'inputB'), outputA = find(dsp, 'outputA'), outputB = find(dsp, 'outputB');
    const split = find(dsp, 'split'), join = find(dsp, 'join');
    const fromPath1 = dsp === 1 ? fed : [];
    const shape = workbenchShape((topology || [])[dsp]);
    const gap = (block, fallback) => block && Number.isInteger(block.position) ? Math.min(WORKBENCH_PLACES, Math.max(0, block.position)) : fallback;
    let laneB, ownInput, ownOutput, splitAt, joinAt;
    if (shape) {
      // HX Edit's own word for the shape (a block on lane B shows it in any case).
      // (a word with no lane B over a block on lane B, never seen: drawn as a split and a mixer)
      laneB = shape.laneB || b.some(Boolean);
      ownInput = shape.laneB && !shape.split;
      ownOutput = shape.laneB && !shape.join;
    } else {
      // Lane B is there with a block on it, or with an input of its own (the split dragged down, or path 1 sent into it).
      ownInput = !!inputB && (inputB.input > 0 || fromPath1.includes('B'));
      laneB = b.some(Boolean) || ownInput;
      ownOutput = laneB && !!outputB && outputB.output > 0 && gap(join, WORKBENCH_PLACES) >= WORKBENCH_PLACES;
    }
    splitAt = ownInput ? 0 : gap(split, 0);
    joinAt = ownOutput ? WORKBENCH_PLACES : gap(join, WORKBENCH_PLACES);
    // A block on lane B outside the split and the mixer (never seen; a preset may still say so): the lane takes it in.
    b.forEach((block, place) => { if (block) { splitAt = Math.min(splitAt, place); joinAt = Math.max(joinAt, place + 1); } });
    if (joinAt < splitAt) joinAt = splitAt;
    const inputName = block => {
      if (!block) return '';
      if (dsp === 1 && fromPath1.includes(block.id === 'inputB' ? 'B' : 'A')) return 'Path 1';
      return workbenchName(inputs, block.input);
    };
    paths.push({
      dsp,
      input: inputA ? {block: inputA, name: inputName(inputA)} : null,
      output: outputA ? {block: outputA, name: workbenchName(outputs, outputA.output)} : null,
      a,
      b: laneB ? b : null,
      // the places lane B runs over, and its own ends when it has them (else the split / the mixer node)
      from: laneB ? splitAt : null, to: laneB ? joinAt : null,
      split: laneB && !ownInput ? split : null,
      join: laneB && !ownOutput ? join : null,
      inputB: laneB && ownInput && inputB ? {block: inputB, name: inputName(inputB)} : null,
      outputB: laneB && ownOutput && outputB ? {block: outputB, name: workbenchName(outputs, outputB.output)} : null,
      empty: !chain.length,
    });
  }
  return paths;
}

function workbenchSplitNote(split, format) {
  // The words under the split: "evenly to lanes A and B", or its setting as HX Edit shows it.
  if (!split) return '';
  const values = split.values || {};
  if (split.model === 'HD2_AppDSPFlowSplitY') {
    const even = [values.BalanceA, values.BalanceB].every(value => typeof value !== 'number' || Math.abs(value - .5) < .005);
    return even ? 'evenly to lanes A and B' : 'A ' + format('BalanceA', values.BalanceA) + ', B ' + format('BalanceB', values.BalanceB);
  }
  if (split.model === 'HD2_AppDSPFlowSplitAB') return typeof values.RouteTo === 'number' ? format('RouteTo', values.RouteTo) : '';
  if (split.model === 'HD2_AppDSPFlowSplitXOver') return typeof values.Frequency === 'number' ? 'at ' + format('Frequency', values.Frequency) : '';
  if (split.model === 'HD2_AppDSPFlowSplitDyn') return typeof values.Threshold === 'number' ? 'over ' + format('Threshold', values.Threshold) : '';
  return '';
}

function workbenchNodeGaps(path, which) {
  // The gaps of lane A the split or the mixer of a drawn path (workbenchPaths) may go to, its own included: lane B's
  // blocks stay between the two (the split no later than the first, the mixer no earlier than after the last) and the
  // split stays before the mixer. [] when the path has no such node to move. (focus_view.checked_split checks again.)
  if (!path || !path.b || !(which === 'split' ? path.split : path.join)) return [];
  const used = path.b.map((block, place) => block ? place : null).filter(place => place !== null);
  const gaps = [];
  for (let k = 0; k <= WORKBENCH_PLACES; k++) {
    const ok = which === 'split' ? (!used.length || k <= Math.min(...used)) && k < path.to
                                 : (!used.length || k >= Math.max(...used) + 1) && k > path.from;
    if (ok) gaps.push(k);
  }
  return gaps;
}

function workbenchMixNote(join) {
  // The words under the mixer: each lane's level ("A 0.0 dB, B -3.0 dB").
  if (!join || !join.values) return '';
  const level = value => typeof value === 'number' ? (Math.round(value * 10) / 10).toFixed(1).replace('-', '−') + ' dB' : '?';
  return 'A ' + level(join.values['A Level']) + ', B ' + level(join.values['B Level']);
}

// The room a split's or a mixer's note has beside its node, inside the chain's own box (live check 2026-11-24: a
// split at a path's first place put its note out over Classic+'s sidebar). The split's note ends left of the split:
// it has the row from the grid's start to there, plus the path label's column (empty at lane B's line); the mixer's
// starts right of the mixer and has the rest of the row. Under 40 px the note is left out (the node's title has it).
const WORKBENCH_NOTE_GAP = 20, WORKBENCH_NOTE_LEAST = 40;
function workbenchNoteRoom(side, x, width, tag) {
  const room = Math.floor(side === 'split' ? x - WORKBENCH_NOTE_GAP + (tag || 0) : width - x - WORKBENCH_NOTE_GAP);
  return room >= WORKBENCH_NOTE_LEAST ? room : 0;
}

function workbenchPending(blocks, pending, namEngine) {
  // The chain as the page shows it while a change it asked for is on its way: HX Edit passes through other states
  // first (a moved block is briefly in neither place; an added capture first reads as a NAM block on IR slot 1), so the
  // change asked for is shown from the click until a reading has it. {blocks, settled}: settled when the reading
  // already shows the change (the page then forgets it; it also gives up after a few seconds: a change refused).
  const all = Array.isArray(blocks) ? blocks : [];
  if (!pending) return {blocks: all, settled: true};
  const chain = block => /^block\d{1,2}$/.test(block.id);
  const at = block => block.dsp === pending.dsp && chain(block) && block.position === pending.place && block.path === pending.lane;
  if (pending.action === 'move') {
    // (pending.block: the block as it was when it was dragged, for a reading that has it in neither place)
    // (pending.to: the other path's DSP, when the block goes there: HX Edit pastes a copy there, with a block name of
    // that path, and then removes the block from its own; settled once the copy is there and the block is gone)
    const to = Number.isInteger(pending.to) ? pending.to : pending.dsp, across = to !== pending.dsp;
    const there = b => b.dsp === to && chain(b) && b.position === pending.place && b.path === pending.lane;
    const block = all.find(b => b.dsp === pending.dsp && b.id === pending.id), was = block || pending.block;
    if (!was) return {blocks: all, settled: true};
    const arrived = all.some(b => b !== block && there(b) && b.model === was.model);
    if (across ? arrived && !(block && block.model === was.model) : arrived || (block && block.position === pending.place && block.path === pending.lane)) {
      return {blocks: all, settled: true};
    }
    const moved = {...was, dsp: to, position: pending.place, path: pending.lane, ...(across ? {id: 'pending'} : {})};
    const rest = all.filter(b => b !== block && !(across && there(b)));
    return {blocks: !across && block ? all.map(b => b === block ? moved : b) : rest.concat([moved]), settled: false};
  }
  if (pending.action === 'remove' && Array.isArray(pending.blocks)) {        // (several at once: workbenchSeveralClick)
    const left = all.filter(b => !pending.blocks.some(gone => gone.dsp === b.dsp && gone.id === b.id));
    return {blocks: left, settled: left.length === all.length};
  }
  if (pending.action === 'remove') {
    if (!all.some(b => b.dsp === pending.dsp && b.id === pending.id)) return {blocks: all, settled: true};
    return {blocks: all.filter(b => !(b.dsp === pending.dsp && b.id === pending.id)), settled: false};
  }
  if (pending.action === 'add') {
    // (a slot alone: a capture, on NAM's engine; a slot with a model: an IR block with that IR, as focus_view.js adds)
    const model = pending.slot && !pending.symbol ? (typeof pending.engine === 'string' ? pending.engine : namEngine) : pending.symbol;
    const there = all.find(at);
    if (workbenchAdded(all, pending, namEngine)) return {blocks: all, settled: true};
    const shown = {dsp: pending.dsp, id: there ? there.id : 'pending', model, position: pending.place, path: pending.lane, enabled: true,
                   ...(pending.slot ? {slot: pending.slot} : {})};
    return {blocks: there ? all.map(b => b === there ? {...b, ...shown} : b) : all.concat([shown]), settled: false};
  }
  return {blocks: all, settled: true};
}

// ---- after an add, the new block is the picked one (Nick, 2026-11-24) -------------------------------------------
// The block an add asked for, once a reading shows it at its place with the model asked for (a capture: NAM's engine
// with that slot; an IR: the IR block with that IR), else null. The add is asked only on an empty place.
function workbenchAdded(blocks, add, namEngine) {
  if (!add) return null;
  const model = add.slot && !add.symbol ? (typeof add.engine === 'string' ? add.engine : namEngine) : add.symbol;   // (engine: a capture's version)
  // (insert: between two blocks, where the others made room for it: the block that was not there before, on either side)
  return (Array.isArray(blocks) ? blocks : []).find(b => b && b.dsp === add.dsp && /^block\d{1,2}$/.test(b.id) &&
    (add.insert ? !add.ids.includes(b.id) : b.position === add.place) && b.path === add.lane && b.model === model && (!add.slot || b.slot === add.slot || model === WORKBENCH_FULL)) || null;   // (a Full's Model is its fullModel, not a slot)
}
// What the page waits for after it asked for an add: that place, what was asked, the block picked then and the preset.
// HX Edit can be slow to show a new block (a capture's slot or an IR is set once the block is there: 467b644), so it
// waits up to WORKBENCH_ADD_SELECT_MS; past that, or if the add was refused, nothing is picked.
const WORKBENCH_ADD_SELECT_MS = 6000;
const workbenchPresetKey = state => state && state.preset ? state.preset.setlist + ':' + state.preset.number : '';
function workbenchAddFollow(add, state, now) {
  const insert = add.insert ? {insert: true, ids: ((state && state.blocks) || []).filter(b => b.dsp === add.dsp).map(b => b.id)} : {};
  return {...insert, dsp: add.dsp, lane: add.lane, place: add.place, symbol: add.symbol, slot: add.slot, engine: add.engine,
          was: state && state.selected ? {dsp: state.selected.dsp, id: state.selected.id} : null,
          preset: workbenchPresetKey(state), until: now + WORKBENCH_ADD_SELECT_MS};
}
// For each reading while it waits: {select: {dsp, id} | null, done}. The new block is picked once it is there, as a
// click on it picks it (one ask, no undo step of the page's own), unless HX Edit already has it selected. Nothing is
// picked, and the wait ends, when another block was picked meanwhile (by the player, here or on the Floor), another
// preset came up, or the time ran out. (A reading without the preset's header, as during an undo, is the same preset.)
function workbenchAddSelect(follow, state, namEngine, now) {
  if (!follow || !state) return {select: null, done: !follow};
  const sel = state.selected || null, key = workbenchPresetKey(state);
  const made = workbenchAdded(state.blocks, follow, namEngine);
  if (made && sel && sel.dsp === made.dsp && sel.id === made.id) return {select: null, done: true};
  // (a reading with nothing selected, as HX Edit may give while it adds, is not another pick)
  const was = follow.was, moved = !!sel && !(was && sel.dsp === was.dsp && sel.id === was.id);
  if ((key && follow.preset && key !== follow.preset) || moved || now > follow.until) return {select: null, done: true};
  return made ? {select: {dsp: made.dsp, id: made.id}, done: true} : {select: null, done: false};
}

// The steps made on the loaded preset since it came up, from HX Edit's undo position as it moves. That position is not
// a count: it is the index into HX Edit's ring of 33 undo records (editor+0x290 holds 33: 32 steps; a Levels scan ran
// it to 32 and on to 0, sweep 2026-11-24 23:35), and a preset load leaves it where it was (7@3:31, 7@3:32 in the sweep;
// HX Edit's history clear, editor vtable+0x20 -> 0x291b20, empties the records and keeps the index). So the change of
// each reading is taken round the ring (size), and a preset loaded starts at 0 steps. {preset, at, steps}; steps null
// when the position cannot be read. (A reading without the preset's header, as during an undo: the same preset.)
function workbenchOwnSteps(track, at, preset, size) {
  if (!Number.isInteger(at)) return {preset: preset || (track && track.preset) || '', at: null, steps: null};
  if (!preset && track) preset = track.preset;
  if (!track || track.preset !== preset || !Number.isInteger(track.at) || !Number.isInteger(track.steps)) return {preset, at, steps: 0};
  const ring = Number.isInteger(size) && size >= 2 ? size : null;
  let move = at - track.at;
  if (ring) { move = ((move % ring) + ring) % ring; if (move > ring / 2) move -= ring; }
  return {preset, at, steps: Math.max(0, track.steps + move)};
}

// Whether the bar offers Undo and Redo. HX Edit's own Edit-menu answers decide wherever they could be read (undo,
// redo: target_binding canUndo / canRedo; null when not read): HX Edit empties its own history on a preset load (live
// check 2026-11-25 00:55, `undo-can undo:false redo:false` straight after `preset 31`), so they never offer another
// preset's steps, and they keep the steps made on this preset before the Workbench first saw it (in Classic, in Focus
// Mode, before a layout switch or a relaunch of the pane: the review of 1d3675f). Only an answer that could not be
// read falls back on the steps the Workbench itself saw made on this preset (workbenchOwnSteps, workbenchRedo).
function workbenchUndoRedo(undo, redo, own, redoTrack) {
  return {undo: typeof undo === 'boolean' ? undo : !(own && own.steps === 0),
          redo: typeof redo === 'boolean' ? redo : !!(redoTrack && redoTrack.redo)};
}

// A block picked here shows as the picked one at once (Nick, 2026-11-25: "picking a block is not snappy"), drawn from
// what the page knows (its model, the catalog), before HX Edit's reading says it is selected. The page's pick holds
// until that reading comes (the pick is dropped then), and is dropped, showing HX Edit's own selection, when the block
// is gone, the time runs out, or HX Edit shows a block that is neither the one picked nor one it was on since (from:
// HX Edit's selection when the first of quick picks was made, and the picks made after it): the player picked
// elsewhere, on the Floor or in HX Edit. -> {pick (kept, or null), selected (what the page shows)}
const WORKBENCH_PICK_HOLD_MS = 2500;
function workbenchPicked(pick, selected, blocks, now) {
  if (!pick) return {pick: null, selected};
  const is = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;
  const there = (Array.isArray(blocks) ? blocks : []).some(b => is(b, pick));
  const before = (pick.from || []).some(f => is(f, selected));
  if (is(selected, pick) || !there || now > pick.until || (selected && !before)) return {pick: null, selected};
  return {pick, selected: {dsp: pick.dsp, id: pick.id}};
}
// The pick made now, over the one still held (quick clicks): what HX Edit may still show meanwhile is kept in from.
function workbenchPick(block, held, hxSelected, now) {
  const from = held ? held.from.concat([{dsp: held.dsp, id: held.id}]) : [hxSelected || null];
  return {dsp: block.dsp, id: block.id, from: from.filter(Boolean).slice(-6), until: now + WORKBENCH_PICK_HOLD_MS};
}

// ---- several blocks chosen at once, where the host can clear them together (state.canPickSeveral) ----------------
// The set: {key: the load of the preset it was made in, blocks: [{dsp, id, model}], seen: the chain's blocks then}, or
// null: only the selected block. With a set the selected block is one of it. The NAM Full's engine is never in one: it
// comes and goes with its Full. A click or a key gives {set, pick}: the block to select now, or null. Pure.
const workbenchSeveralKey = state => state && state.preset ? workbenchPresetKey(state) + ':' + state.loads : '';
const workbenchSeveralBlocks = state => ((state && state.blocks) || []).filter(b => b && /^block\d{1,2}$/.test(b.id) && b.model !== WORKBENCH_FULL_ENGINE);
const workbenchSeveralHas = (list, one) => !!one && list.some(b => b.dsp === one.dsp && b.id === one.id);
function workbenchSeveralSet(blocks, state) {
  if (blocks.length < 2) return null;
  const bare = b => ({dsp: b.dsp, id: b.id, model: b.model});
  return {key: workbenchSeveralKey(state), blocks: blocks.map(bare), seen: workbenchSeveralBlocks(state).map(bare)};
}
// Ctrl+click adds the block, or takes it away; Shift+click (range) takes those from the selected block to it, on the
// same path: of their lane, or of both lanes when they are in different ones. Where that says nothing, the block alone.
function workbenchSeveralClick(set, block, range, state) {
  const chain = workbenchSeveralBlocks(state), now = chain.find(b => workbenchSeveralHas([b], state.selected));
  const alone = {set: null, pick: now && workbenchSeveralHas([now], block) ? null : block};
  if (!workbenchSeveralHas(chain, block)) return alone;
  if (range) {
    if (!now || now.dsp !== block.dsp || workbenchSeveralHas([now], block)) return alone;
    const from = Math.min(now.position, block.position), to = Math.max(now.position, block.position);
    const between = chain.filter(b => b.dsp === now.dsp && b.position >= from && b.position <= to && (now.path !== block.path || b.path === now.path));
    return {set: workbenchSeveralSet(between, state), pick: null};
  }
  const held = set ? set.blocks : now ? [now] : [];
  if (!workbenchSeveralHas(held, block)) return {set: workbenchSeveralSet(held.concat([block]), state), pick: block};
  const left = held.filter(b => !workbenchSeveralHas([b], block));
  if (!left.length) return alone;
  return {set: workbenchSeveralSet(left, state), pick: workbenchSeveralHas(left, now) ? null : left[left.length - 1]};
}
function workbenchSeveralAll(state) {
  const chain = workbenchSeveralBlocks(state);
  return {set: workbenchSeveralSet(chain, state), pick: !chain.length || workbenchSeveralHas(chain, state.selected) ? null : chain[0]};
}
// The set after a new reading. A block keeps its name when it moves on its path; one that left its path while one like it
// came to the other has moved there. Names are given again, so a block that is another model now is not the chosen one.
// Another preset, a new load of it, or another block selected (at the unit, by an undo) ends the set.
function workbenchSeveralKept(set, state) {
  if (!set || !workbenchSeveralKey(state) || workbenchSeveralKey(state) !== set.key) return null;
  const chain = workbenchSeveralBlocks(state), there = b => chain.find(c => c.dsp === b.dsp && c.id === b.id && c.model === b.model);
  const gone = set.seen.filter(b => !there(b)), come = chain.filter(b => !workbenchSeveralHas(set.seen, b));
  const moved = b => {
    const from = gone.filter(g => g.model === b.model), to = come.filter(c => c.model === b.model);
    return from.length === 1 && to.length === 1 && to[0].dsp !== b.dsp ? to[0] : null;
  };
  const blocks = set.blocks.map(b => there(b) || moved(b)).filter(Boolean);
  return state.selected && !workbenchSeveralHas(blocks, state.selected) ? null : workbenchSeveralSet(blocks, state);
}

// A model or a capture asked for a block that is asked again before a reading shows the first (a double-click on a row,
// Nick's habit from Classic, where a double-click replaces): the same choice for the same block within
// WORKBENCH_SWAP_REPEAT_MS. Asked twice, HX Edit made it twice: two undo steps, and the first Undo seemed to do nothing.
const WORKBENCH_SWAP_REPEAT_MS = 1500;
// Rig on stage's pinned scene (Reveal B11: one scene for the preset) is frozen once the blocks shown belong to the
// preset: the same preset (key) and the same blocks and selection (sig) for WORKBENCH_SCENE_SETTLE_MS. On a switch the
// page could see the new preset's header while the old preset's blocks and selection still showed, and froze the old
// preset's scene under the new key (live 2026-11-26 00:5x: 032's "Studio Desk" on 031). track: {key, sig, since} or
// null; returns {settled, track}. Pure.
const WORKBENCH_SCENE_SETTLE_MS = 700;
function workbenchSceneSettled(track, key, sig, now) {
  if (!track || track.key !== key || track.sig !== sig) return {settled: false, track: {key, sig, since: now}};
  return {settled: now - track.since >= WORKBENCH_SCENE_SETTLE_MS, track};
}

// The side list across a layout switch (workbenchSwitch), and whether Classic+ opened it by itself (auto): Classic+
// always shows one and opens Presets when none is open; leaving Classic+, a list it opened by itself closes, one the
// player opened stays (live 2026-11-26: Presets stayed open beside Rig on stage after Classic+). Returns {view, auto}.
// Pure.
function workbenchSwitchSide(view, from, to, auto) {
  let v = {drawer: '', half: '', full: '', ...(view || {})};
  if (from === 'classicplus' && to !== 'classicplus' && auto && v.drawer === WORKBENCH_SIDE_FIRST) v = {...v, drawer: ''};
  const had = v.drawer, next = workbenchSwitch(v, to);
  const opened = to !== 'classicplus' ? false : from === 'classicplus' ? !!auto : !had && !!next.drawer;
  return {view: next, auto: opened};
}

// A click on a choice (the picker's card, Classic+'s row, the input/output chooser's tile): the second click on the
// same choice within WORKBENCH_DOUBLE_MS is its double-click. The first click lines the choice up and redraws the list,
// so the browser's own dblclick went to a new element and never fired (PR #9 review, P2). last: {key, at} or null;
// returns {double, last}: a double clears it (a third click starts afresh). Pure.
const WORKBENCH_DOUBLE_MS = 500;
function workbenchSecondClick(last, key, now) {
  if (last && last.key === key && now - last.at >= 0 && now - last.at <= WORKBENCH_DOUBLE_MS) return {double: true, last: null};
  return {double: false, last: {key, at: now}};
}

function workbenchSwapRepeat(asked, block, choice, now) {
  return !!asked && !!block && !!choice && asked.dsp === block.dsp && asked.id === block.id && now - asked.at < WORKBENCH_SWAP_REPEAT_MS &&
    (choice.symbol ? asked.symbol === choice.symbol && !!asked.cab === !!choice.cab && sameForm(asked, choice) : asked.slot === choice.slot);
}

// The forms of a model beside its plain one, where the host can make them (catalog.forms: {symbol: ["stereo" | "legacy" |
// "dual"]}; HX Edit Unbound's says none). A block, a list's folder and a choice name theirs as form; none or "mono": the plain one.
const sameForm = (one, other) => [one, other].map(x => x.form && x.form !== 'mono' ? x.form : '').every((form, i, all) => form === all[0]);
function modelForm(forms, symbol, form) {
  // What a request says of the form: a model with a stereo one is always asked for by name, else a block would keep its own
  const own = (forms || {})[symbol] || [];
  return own.includes(form) ? {form} : own.includes('stereo') ? {form: 'mono'} : {};
}

function workbenchRedo(track, at, preset, redoing) {
  // Whether there is something to redo, from HX Edit's undo position (at: the steps that can be undone) as it
  // changes: an undo lowers it and leaves a step to redo; a new change raises it and leaves none, unless it is the
  // redo asked for (redoing). A preset loaded starts afresh. {preset, at, top, redo}; redo true when unknown.
  if (!Number.isInteger(at)) return {preset, at: null, top: null, redo: true};
  // (a reading without the preset's header, as while HX Edit reloads the preset's contents for an undo: the same preset)
  if (!preset && track) preset = track.preset;
  if (!track || track.preset !== preset || !Number.isInteger(track.at) || !Number.isInteger(track.top)) return {preset, at, top: at, redo: false};
  const top = Math.max(at > track.at && !redoing ? at : track.top, at);
  return {preset, at, top, redo: at < top};
}

// ---- what is open beside, under or over the chain ------------------------------------------------------------------
// The rule Nick agreed to (2026-11-23, research/modern-ui/play.js): what you use while editing stays beside the chain;
// a job of its own gets the full screen; an expand button switches between a thing's two sizes. The first size is the
// one the rail opens.
//   drawer: beside the chain (left of it); half: the lower half, in place of the block panel; full: the whole work
//   area, the chain shrunk to small tiles in the view's header. A drawer and a lower-half tool are never open together.
const WORKBENCH_SIZES = Object.freeze({
  presets: ['drawer', 'full'], captures: ['drawer'], irs: ['drawer'],
  look: ['half', 'full'], level: ['half', 'full'], library: ['full'], tone: ['full'],
  // (Floor settings: under the chain at full width; the stage has no lower half: its full view there)
  settings: ['half']});

// ---- the layouts (Batch 4): other arrangements of this same page --------------------------------------------------
// Every layout has the same tools, lists, dialogs and asks; a layout only decides where things sit and how the chain
// and the block's controls are drawn (Nick, 2026-11-24). The chosen one is the editor's own setting (settings.json
// "workbenchLayout", workbench.py); Classic (HX Edit's own screen) is not one of these: it switches the page off.
//   workbench: the rail of tools on the left, drawers beside the chain, a tool in the lower half, knobs underneath;
//   classicplus: HX Edit's own arrangement: a sidebar always there (Presets | Captures | IRs, its tools at its foot),
//     the chain across the top, the Edit area with the model list in place of the picker and the controls as sliders;
//   stage: the gear standing on the preset's scene, a glass rail and glass drawers over it, the block's dock below;
//     a tool that has a lower-half size elsewhere opens as its full view there (no lower half under a stage).
// built: offered in the chooser (a layout not built yet says "later" and cannot be picked).
const WORKBENCH_LAYOUTS = Object.freeze({workbench: {built: true}, classicplus: {built: true}, stage: {built: true}});
function workbenchLayoutOf(name) {
  // The layout a setting names, when it is one that is built; anything else is the Workbench.
  return typeof name === 'string' && Object.prototype.hasOwnProperty.call(WORKBENCH_LAYOUTS, name) && WORKBENCH_LAYOUTS[name].built ? name : 'workbench';
}
function workbenchSizes(layout) {
  // The sizes each thing has in a layout, its first the one the rail opens (WORKBENCH_SIZES in the Workbench).
  return layout === 'stage' ? {...WORKBENCH_SIZES, look: ['full'], level: ['full'], settings: ['full']} : WORKBENCH_SIZES;
}

function workbenchView(view, action, name, layout) {
  // The next {drawer, half, full} after an action: "rail" (a rail button: opens the thing in its first size, or closes
  // it when it is open there), "open" (the same without closing), "expand" (to its full view), "shrink" (back to its
  // other size), "back" (Back to the chain), "close" (that thing, wherever it is), "escape" (the full view, else the
  // lower half), "select" (a block picked in the chain: Levels and Floor settings give way to the block's panel; Floor
  // look stays and follows it), "goto" (a small tile of a full view's header: everything over the chain closes).
  // layout: the Workbench's rules by default. In Classic+ the side list is the sidebar's tab, always there: its tab
  // never closes by a second click, and it stays beside a tool in the lower half (it is not beside the chain there).
  const v = {drawer: '', half: '', full: '', ...(view || {})};
  const sizes = workbenchSizes(layout)[name] || [], sidebar = layout === 'classicplus';
  const openFull = () => { v.full = name; if (v.half && v.half !== name) v.half = ''; };
  // One thing open at a time beside or under the chain (Nick, 2026-11-23: a side list and a lower-half tool open
  // together read as confusing): a side list closes the tool under the chain, and the other way round.
  const place = (size, thing) => { v[size] = thing; if (thing && !sidebar) v[size === 'drawer' ? 'half' : 'drawer'] = ''; };
  if (action === 'rail' || action === 'open') {
    const size = sizes[0], toggle = action === 'rail' && !(sidebar && size === 'drawer');
    if (size === 'drawer' || size === 'half') {
      if (v.full) { v.full = ''; place(size, name); } else place(size, toggle && v[size] === name ? '' : name);
    } else if (size === 'full') {
      if (toggle && v.full === name) v.full = ''; else openFull();
    }
  } else if (action === 'expand') {
    if (sizes.includes('full')) openFull();
  } else if (action === 'shrink') {
    const was = v.full, size = (workbenchSizes(layout)[was] || [])[0];
    v.full = '';
    if (size === 'drawer' || size === 'half') place(size, was);
  } else if (action === 'back') {
    v.full = '';
  } else if (action === 'close') {
    for (const size of ['drawer', 'half', 'full']) if (v[size] === name && !(sidebar && size === 'drawer')) v[size] = '';
  } else if (action === 'escape') {
    if (v.full) v.full = ''; else v.half = '';
  } else if (action === 'select') {
    if (v.half === 'level' || v.half === 'settings') v.half = '';
  } else if (action === 'goto' || action === 'editor') {
    // (goto: a small tile of a full view's header; editor: the Tools box's Editor, the chain and its Edit area again)
    v.full = ''; v.half = '';
  }
  return v;
}

function workbenchRailOn(view, name, layout) {
  // Whether a rail button is lit: what the full view shows, else what is open beside or under the chain. (Classic+'s
  // sidebar tabs: the tab shown, whatever else is open.)
  if (!view) return false;
  if (name === 'editor') return !view.full && !view.half;          // (the Tools box's Editor: nothing over the chain)
  if (layout === 'classicplus' && (WORKBENCH_SIZES[name] || [])[0] === 'drawer') return view.drawer === name;
  return view.full ? view.full === name : view.drawer === name || view.half === name;
}

// What a switch of layout keeps (Batch 4): the preset, the selected block, a rename and the unsaved state are the
// page's own and never move; what is open moves to where the new layout has a place for it:
//   to Classic+: the side list shown (else WORKBENCH_SIDE_FIRST, the Presets tab), the lower half, the full view;
//   to the Workbench: a side list and a tool in the lower half are never open together there: the tool stays;
//   to the stage: a lower-half tool opens as its full view (the stage has no lower half), a side list stays.
const WORKBENCH_SIDE_FIRST = 'presets';
function workbenchSwitch(view, to) {
  const v = {drawer: '', half: '', full: '', ...(view || {})};
  const sizes = workbenchSizes(to);
  for (const size of ['drawer', 'half', 'full']) if (v[size] && !(sizes[v[size]] || []).includes(size)) {
    // (a thing with no such size in the new layout: its full view when it has one, else it closes)
    if (size !== 'full' && (sizes[v[size]] || []).includes('full') && !v.full) v.full = v[size];
    v[size] = '';
  }
  if (to === 'classicplus' && !v.drawer) v.drawer = WORKBENCH_SIDE_FIRST;
  if (to === 'workbench' && v.drawer && v.half) v.drawer = '';
  return v;
}

// Where things are drawn in a layout for a view: {rail: the rail's form ('rail' | 'side' | 'glass'), drawer: the side
// list shown ('' none), half, full, chain: the chain and the block's panel are shown, sidebar: Classic+'s sidebar}.
function workbenchPlaces(layout, view) {
  const v = {drawer: '', half: '', full: '', ...(view || {})}, plus = layout === 'classicplus', stage = layout === 'stage';
  return {
    rail: plus ? 'side' : stage ? 'glass' : 'rail',
    sidebar: plus,
    drawer: v.drawer && (plus || !v.full) ? v.drawer : '',
    half: !v.full && !stage ? v.half : '',
    full: v.full,
    chain: !v.full,
  };
}

// ---- Levels: from a scan to what Apply sets (the library page's own sums, library_card.html renderLevel) ------------
// rows: LevelFlow's measured rows ({preset, setlist, name, snapshot, snapshots, lufs, peak, level, varies, note});
// choice: {metric: 'lufs'|'peak', target: 'middle'|'custom'|'preset:<n>', custom, offsets: {key: {dB}}, skipped: [preset]}.
//   target for a row = target + its offset; change = that - loudness now (0 within the measuring wobble);
//   held (not applied): a note from the scan, more than 12 dB away, or a peak over -1 dBFS after the change.
// tone_preview / nam_level_flow check every change again before anything is applied.
const WORKBENCH_LEVEL_TRIM = 12, WORKBENCH_LEVEL_CEILING = -1;
const workbenchRound1 = v => Math.round(v * 10) / 10 + 0;
const workbenchLevelKey = row => [row.setlist ?? '', row.preset, row.name || '', row.snapshot].join(':');
function workbenchLevelOffset(choice, row) {
  const kept = (choice.offsets || {})[workbenchLevelKey(row)];
  return Number(kept && kept.dB) || 0;
}
function workbenchLevelTarget(rows, choice) {
  // {value, why}: the middle of the scan (each sound without its offset), as loud as a preset's main sound (its
  // group with the most snapshots), or the player's own number
  const metric = choice.metric === 'peak' ? 'peak' : 'lufs', count = row => (row.snapshots || [row.snapshot]).length;
  if (choice.target === 'custom') {
    const typed = Number(choice.custom);
    return choice.custom !== null && choice.custom !== '' && Number.isFinite(typed) ? {value: typed, why: 'your own level'} : {value: null, why: 'type a level'};
  }
  if (typeof choice.target === 'string' && choice.target.startsWith('preset:')) {
    const number = Number(choice.target.slice(7)), mine = rows.filter(row => row.preset === number && Number.isFinite(row[metric]));
    if (mine.length) {
      const main = mine.reduce((a, b) => count(b) > count(a) ? b : a);
      return {value: workbenchRound1(main[metric] - workbenchLevelOffset(choice, main)), why: 'as loud as ' + (choice.numbered ? choice.numbered(number) : String(number).padStart(3, '0')) + ' ' + (main.name || '')};
    }
  }
  const values = rows.map(row => row[metric] - workbenchLevelOffset(choice, row)).filter(Number.isFinite).sort((a, b) => a - b);
  if (!values.length) return {value: null, why: 'the middle of what you scanned'};
  const m = values.length >> 1, median = values.length % 2 ? values[m] : (values[m - 1] + values[m]) / 2;
  return {value: Math.round(median * 2) / 2 + 0, why: 'the middle of what you scanned'};
}
function workbenchLevelPlan(rows, choice) {
  const metric = choice.metric === 'peak' ? 'peak' : 'lufs', target = workbenchLevelTarget(rows, choice).value;
  const skipped = new Set(choice.skipped || []);
  return rows.map(row => {
    const now = row[metric], offset = workbenchLevelOffset(choice, row);
    const after = target == null ? null : workbenchRound1(target + offset);
    let change = after == null || !Number.isFinite(now) ? null : workbenchRound1(after - now);
    if (change != null && Math.abs(change) <= (row.varies ? 1.0 : 0.5)) change = 0;   // (the edge counts as on target)
    let held = row.note || '';
    if (!held) {
      if (!Number.isFinite(change)) held = 'not measured';
      else if (Math.abs(change) > WORKBENCH_LEVEL_TRIM) held = 'more than ' + WORKBENCH_LEVEL_TRIM + ' dB away: check the sound itself';
      else if (Number.isFinite(row.peak) && row.peak + change > WORKBENCH_LEVEL_CEILING) {
        const p = row.peak + change; held = 'would peak at ' + (p > 0 ? '+' : p < 0 ? '−' : '') + Math.abs(p).toFixed(1) + ' dBFS';
      }
    }
    const output = Number.isFinite(row.level) && Number.isFinite(change) ? workbenchRound1(row.level + change) : null;
    return {...row, key: workbenchLevelKey(row), now, offset, after, change, held, output, use: !held && change !== 0 && !skipped.has(row.preset)};
  });
}
function workbenchLevelChanges(plan) {
  // What Apply sends: {preset: {snapshot: dB}} of the rows in use, a group of alike snapshots by its first one
  // (LevelFlow.apply keys its rows so and changes the whole group; another snapshot of it would be refused)
  const changes = {};
  for (const row of plan) if (row.use) (changes[row.preset] = changes[row.preset] || {})[row.snapshot] = row.change;
  return changes;
}

// ---- changes that are not saved ------------------------------------------------------------------------------------
// The loaded preset has changes that were not saved when HX Edit's undo position is no longer where it stood when the
// preset was loaded, or when a save was last confirmed (mark: {key: "setlist:number", at}; the page keeps it).
// HX Edit keeps its undo position through a preset load and through a Save (seen live 2026-11-23), so the position
// alone says nothing. Without a mark for this preset, or a position that could be read, nothing counts as changed.
function workbenchUnsaved(undoAt, preset, mark) {
  if (!preset || typeof undoAt !== 'number' || !mark || mark.key !== preset || typeof mark.at !== 'number') return false;
  return undoAt !== mark.at;
}

// A Save asked for here or made in HX Edit itself: the mark moves when the save is confirmed, not when it is asked for.
// Confirmed: saved {key, at, n}, HX Edit's last save of the loaded preset (focus_view.js state.saved, at: its undo position
// then), n not seen before; or, with a Save of ours waiting (asked: {key, was: state.changed when asked}), HX Edit's own
// changed state gone since (changed false: state.changed). `done`: the Save that waited is over.
function workbenchSavedMark(mark, key, undoAt, saved, seen, asked, changed) {
  const waiting = !!asked && asked.key === key;
  if (saved && saved.n !== seen && saved.key === key && Number.isInteger(saved.at)) return {mark: {key, at: saved.at}, done: true};
  if (waiting && asked.was === true && changed === false && typeof undoAt === 'number') return {mark: {key, at: undoAt}, done: true};
  return {mark, done: !!asked && !waiting};
}

// Right after a load HX Edit can add an undo step by itself (live check 2026-11-24 10:40: the block picker's side
// chosen for the new preset's selected block made a "Change Model" step; BACKLOG "fix-side-change-model"). For
// WORKBENCH_LOAD_SETTLE_MS after the load (mark.settle) such a step moves the mark with it, unless the page asked for a
// change of its own after the load (editAskedAt). A change made on the Floor itself in those 2.5 s is not counted.
const WORKBENCH_LOAD_SETTLE_MS = 2500;
function workbenchSettledMark(mark, key, undoAt, now, editAskedAt) {
  if (!mark || mark.key !== key || !mark.settle || now > mark.settle || typeof undoAt !== 'number' || undoAt === mark.at) return mark;
  if (editAskedAt && editAskedAt >= mark.settle - WORKBENCH_LOAD_SETTLE_MS) return mark;
  return {...mark, at: undoAt};
}

// A preview adds two undo steps of its own: the block to slot 128, and back to its own capture when it ends. When it
// ended so, with nothing else changed meanwhile (tone_view previewEnded: {from, to, at}: the position before it and
// after the step back), the preset is as it was: the mark moves from `from` to `to`. Only while the mark stood at
// `from` (the preset was unchanged when the preview began), only at exactly `to` (one step more is a real change), and
// only for WORKBENCH_PREVIEW_END_MS after it ended. (live check 2026-11-24 11:47: 032 kept the dot after End preview)
const WORKBENCH_PREVIEW_END_MS = 8000;
function workbenchPreviewMark(mark, key, undoAt, ended, now) {
  if (!mark || mark.key !== key || !ended || typeof ended.from !== 'number' || typeof ended.to !== 'number' ||
      typeof ended.at !== 'number' || now > ended.at + WORKBENCH_PREVIEW_END_MS) return mark;
  if (mark.at !== ended.from || undoAt !== ended.to) return mark;
  return {...mark, at: undoAt};
}

// ---- a Save while a preview plays ----------------------------------------------------------------------------------
// HX Edit's Save stores the edit buffer as it is: with a preview on, the NAM block on slot 128, which the preview's
// clean-up then empties (live check 2026-11-24 13:09, "Save, then load" offered during a preview). So the Workbench's
// Save first ends the preview and saves only once it has ended. Which preview plays, as the page sees it: 'library'
// (the library's own session: its End preview), 'tray' (a TONE3000 tone in the tray: its Stop preview), 'session'
// (HX Edit's script says one plays, neither of those shows it: nothing the page can end), or ''.
function workbenchPreviewOn(state, floor, tray) {
  const set = value => value !== null && value !== undefined;
  if (floor && set(floor.trial)) return 'library';
  if (tray && set(tray.trial) && Array.isArray(tray.tray) && tray.tray.some(item => item && item.state === 'ready' && item.trial === tray.trial)) return 'tray';
  if (state && state.previewing === true) return 'session';
  return '';
}
// Waiting for it to end (held: {since, until, offAt}): 'wait', 'save' or 'give-up' (not ended by `until`: no Save).
// Ended: saved once HX Edit's undo record has the step back (tone_view previewEnded.to, so the unsaved mark counts
// from there), or WORKBENCH_PREVIEW_STEP_MS after the preview went off without one (a capture the block moved on to).
const WORKBENCH_PREVIEW_END_WAIT_MS = 10000, WORKBENCH_PREVIEW_STEP_MS = 1500;
function workbenchSaveHold(held, now, on, undoAt, ended) {
  if (on) return {next: now > held.until ? 'give-up' : 'wait', offAt: 0};
  const offAt = held.offAt || now;
  const fresh = !!ended && typeof ended.at === 'number' && ended.at >= held.since && typeof ended.to === 'number';
  if (!fresh || undoAt === ended.to || now - offAt >= WORKBENCH_PREVIEW_STEP_MS) return {next: 'save', offAt};
  return {next: 'wait', offAt};
}

// ---- a name box of our own: a preset's name, a snapshot's ---------------------------------------------------------
// The Floor keeps 16 characters for a preset's name and 10 for a snapshot's, in its own font: the printable ASCII
// characters (space to "~"). What it would refuse is left out as it is typed, quietly; anything past the limit too.
const WORKBENCH_NAME_LIMITS = Object.freeze({preset: 16, snapshot: 10});
function workbenchNameTyped(text, limit) {
  return String(text == null ? '' : text).replace(/[^\x20-\x7e]/g, '').slice(0, limit);
}
// The name to send when Enter is pressed, or null when there is nothing to do: nothing left once the spaces at its
// end are gone, or the same name as now.
function workbenchNameDone(text, before, limit) {
  const name = workbenchNameTyped(text, limit).replace(/\s+$/, '');
  return name && name !== String(before == null ? '' : before).replace(/\s+$/, '') ? name : null;
}

// ---- a snapshot's colour -------------------------------------------------------------------------------------------
// HX Edit's snapshot colours (its Set Snapshot Color table, 0xe48920 in HX Edit.exe 3.82), in the order of
// HelixControls.json footswitchLED (the names the page shows: catalog.ledColors), with the swatch HX Edit draws for
// each. Auto (0: the Floor's own colour for that snapshot) and Off (11) have none.
const WORKBENCH_SNAPSHOT_RGB = Object.freeze([null, '#ffffff', '#f62600', '#ff8700', '#ffb057', '#fbcd30', '#28ff1b',
                                              '#7ebaff', '#3c95fd', '#bd10e0', '#ffa7a7', null]);
// How a snapshot's colour is drawn: {kind: 'auto' | 'off' | 'lit', rgb}, or null for anything that is not one of them.
function workbenchSnapshotLed(color) {
  if (!Number.isInteger(color) || color < 0 || color >= WORKBENCH_SNAPSHOT_RGB.length) return null;
  return color === 0 ? {kind: 'auto', rgb: null} : color === WORKBENCH_SNAPSHOT_RGB.length - 1 ? {kind: 'off', rgb: null}
                     : {kind: 'lit', rgb: WORKBENCH_SNAPSHOT_RGB[color]};
}

// A preset's new name is kept pending until the next Save (Nick, 2026-11-24: HX Edit renames only the copy stored on
// the Floor, so the Workbench renames it right after HX Edit's Save): {key: "setlist:number", name}, for that preset
// only. Enter with the stored name again: nothing pending.
function workbenchPendingNamed(key, name, stored) {
  const clean = String(name == null ? '' : name).replace(/\s+$/, '');
  return !key || !clean || clean === String(stored == null ? '' : stored).replace(/\s+$/, '') ? null : {key, name: clean};
}
// The pending name of the preset loaded now (key), or null: a pending name never follows to another preset.
function workbenchPendingHere(pending, key) {
  return pending && key && pending.key === key ? pending : null;
}

// Whether to ask HX Edit's list back to the loaded preset's setlist (Batch 3; live check 2026-11-24 09:58: after Esc
// the list stayed on the setlist looked at, because the page asked only on a new state message, and an idle HX Edit
// sends none). s: {looking (the setlist looked at, or null), loaded, shown (the setlist HX Edit's list shows), now,
// askedAt, tries: {word, count}, force}. Asked when nothing looks elsewhere and the list shows another setlist: at once
// when forced (a way out: the list closed, the view left, "Back to", a load), else WORKBENCH_BACK_MS apart and
// WORKBENCH_BACK_TRIES times for the same pair. {ask, tries}.
const WORKBENCH_BACK_MS = 3000, WORKBENCH_BACK_TRIES = 5;
function workbenchBackAsk(s) {
  const tries = s.tries && typeof s.tries === 'object' ? s.tries : {word: '', count: 0};
  if (s.looking !== null && s.looking !== undefined) return {ask: false, tries};
  if (!Number.isInteger(s.loaded) || !Number.isInteger(s.shown) || s.shown === s.loaded) return {ask: false, tries};
  const word = s.shown + '>' + s.loaded, mine = word === tries.word ? tries : {word, count: 0};
  if (!s.force && ((s.askedAt && s.now - s.askedAt < WORKBENCH_BACK_MS) || mine.count >= WORKBENCH_BACK_TRIES)) return {ask: false, tries: mine};
  return {ask: true, tries: {word, count: mine.count + 1}};
}

// ---- setlists (Batch 3) ----------------------------------------------------------------------------------------------
// A setlist's own name as HX Edit's chooser holds it ("USER 1"), or "Setlist 3" while the names are not known.
function workbenchSetlistName(names, index) {
  const name = Array.isArray(names) && typeof names[index] === 'string' ? names[index].trim() : '';
  return name || (Number.isInteger(index) ? 'Setlist ' + (index + 1) : '');
}
// What the setlists' column says beside a setlist read this session: how many of its presets are in use ("New
// Preset" is an empty place), "empty", or '' when it was not read.
function workbenchSetlistCount(names) {
  if (!Array.isArray(names) || !names.length) return '';
  const used = names.filter(name => !/^new preset$/i.test(String(name || '').trim())).length;
  return used ? String(used) : 'empty';
}

// ---- the Floor's slots (Batch 3) -------------------------------------------------------------------------------------
// Every used slot of 1..127 (captures and plain IRs share them; 128 is the preview slot, shown apart), in order:
// {slot, name, kind: 'capture' | 'ir', icon, gear}. A slot listed twice keeps its capture.
// ---- the session's status line: each view its own --------------------------------------------------------------------
// Levels and the NAM library share one session, whose status text stays the last one said until another is: after
// Levels' "Undone: 1 preset(s) are back as they were." the Library showed it under Put on the Floor (sweep 2026-11-24).
// A text belongs to the page the session was on when it first came (page: 'level' or 'library'); the same text sent
// again later keeps its page. track: {text, page}.
function workbenchStatusOwner(track, text, page) {
  text = typeof text === 'string' ? text : '';
  return track && track.text === text ? track : {text, page};
}
// What one view shows of it: the text when it is that view's, else nothing.
const workbenchStatusFor = (track, page) => (track && track.page === page ? track.text : '');

// others: the slots holding a capture that is not one of the library's listed ones (state.otherCaptures): used too.
function workbenchSlotRows(captures, irs, others) {
  const rows = new Map();
  for (const c of Array.isArray(irs) ? irs : []) if (c && Number.isInteger(c.slot) && c.slot >= 1 && c.slot <= 127) rows.set(c.slot, {slot: c.slot, name: String(c.name || ''), kind: 'ir'});
  for (const c of Array.isArray(others) ? others : []) if (c && Number.isInteger(c.slot) && c.slot >= 1 && c.slot <= 127) rows.set(c.slot, {slot: c.slot, name: String(c.name || ''), kind: 'capture', icon: '', gear: ''});
  for (const c of Array.isArray(captures) ? captures : []) {
    if (c && Number.isInteger(c.slot) && c.slot >= 1 && c.slot <= 127) rows.set(c.slot, {slot: c.slot, name: String(c.name || ''), kind: 'capture', icon: c.icon || '', gear: c.gear || ''});
  }
  return [...rows.values()].sort((a, b) => a.slot - b.slot);
}
// The Floor's used slots 1-127 by kind, each slot once, as the Floor slots view lists them (workbenchSlotRows). While the
// slot check runs again after a preset change, a capture seen before is still listed (focus_view focusCaptures) and its
// slot also as another capture (nam_view otherCaptures): added up, the Captures tab said 56 of 128 while Floor slots
// said 33 (live 2026-11-30). {captures, irs, used}.
function workbenchSlotCount(captures, irs, others) {
  const rows = workbenchSlotRows(captures, irs, others), caps = rows.filter(row => row.kind === 'capture').length;
  return {captures: caps, irs: rows.length - caps, used: rows.length};
}
// The Floor slots list's heading box (select all): the slots it ticks, every shown row the loaded preset does not use,
// and its state, 'none', 'some' or 'all' of them ticked. A click ticks them all, or unticks them all once all are.
function workbenchSlotsPickAll(shown, checked) {
  const slots = (shown || []).filter(r => r && !r.here).map(r => r.slot);
  const on = slots.filter(slot => checked.has(slot)).length;
  return {slots, state: !on ? 'none' : on === slots.length ? 'all' : 'some'};
}
if (typeof module !== 'undefined' && module.exports) module.exports.workbenchSlotsPickAll = workbenchSlotsPickAll;

// The free slots of 1..last between the used ones, folded into ranges: [[from, to], ...].
function workbenchFreeRanges(used, last = 127) {
  const taken = new Set(used), ranges = [];
  let from = null;
  for (let slot = 1; slot <= last + 1; slot++) {
    const free = slot <= last && !taken.has(slot);
    if (free && from === null) from = slot;
    if (!free && from !== null) { ranges.push([from, slot - 1]); from = null; }
  }
  return ranges;
}
// The presets this editor has seen use a slot (usage: [{setlist, preset, name, slots}], floor_memory: only presets
// opened here), the loaded one left out (the page says "This preset" for it): [{setlist, preset, name}].
function workbenchSlotUsers(usage, slot, loaded) {
  return (Array.isArray(usage) ? usage : []).filter(u => u && Array.isArray(u.slots) && u.slots.includes(slot) &&
    !(loaded && u.setlist === loaded.setlist && u.preset === loaded.number)).map(u => ({setlist: u.setlist, preset: u.preset, name: u.name}));
}
// Where a capture's version lives, for its line in the library's Versions list (versions live on this PC; the Floor
// holds the ones the player keeps there): slots, the slots holding it; presets, how many presets this editor has seen
// use one of them (usage, as workbenchSlotUsers), the loaded one counted when its blocks use one (here: their slots);
// removable, on the Floor and no preset known to use it (Remove from Floor). Only presets opened here are known.
// The loaded preset's own record (usage): the slots its blocks play and, while it is unsaved after a change of capture,
// the slots it saved, which a Don't save goes back to (nam_view's version round; live check 2026-11-30 18:11: slot 127
// read "no presets" with Remove from Floor while 032 played a Light version unsaved). null: not read.
function workbenchLoadedUse(usage, loaded) {
  return (loaded && (Array.isArray(usage) ? usage : []).find(u => u && Array.isArray(u.slots) && u.setlist === loaded.setlist &&
    u.preset === loaded.number)) || null;
}
function workbenchVersionPlace(slots, usage, loaded, here) {
  const where = [...new Set((Array.isArray(slots) ? slots : []).filter(s => Number.isInteger(s) && s >= 1 && s <= 127))].sort((a, b) => a - b);
  if (!where.length) return {slots: [], presets: 0, removable: false, text: 'Only on this PC'};
  const seen = new Set(), blocks = new Set([...(Array.isArray(here) ? here : []), ...(workbenchLoadedUse(usage, loaded)?.slots || [])]);
  for (const slot of where) for (const u of workbenchSlotUsers(usage, slot, loaded)) seen.add(u.setlist + ':' + u.preset);
  const presets = seen.size + (where.some(slot => blocks.has(slot)) ? 1 : 0);
  return {slots: where, presets, removable: presets === 0,
          text: 'On the Floor: ' + (where.length === 1 ? 'slot ' : 'slots ') + where.join(', ') + ' · ' +
                (presets ? presets + (presets === 1 ? ' preset' : ' presets') : 'no presets')};
}
// The Floor slots view's leftovers: the slots holding a lighter version of a library capture (Pedal, Light, Lighter:
// row.version) that no preset is known to use, the loaded one included (row.here, row.users: slotFacts). An old Lite
// capture on a Floor whose store holds them (row.old, workbenchLiteSlots) is never one: no block plays it, and it may be
// its only copy on the Floor until it is in the store (workbenchOldLiteClear). Nor one whose users are still being read (row.unsure).
function workbenchUnusedVersions(rows) {
  return (Array.isArray(rows) ? rows : []).filter(r => r && typeof r.version === 'string' && r.version !== 'original' &&
    !r.here && !(Array.isArray(r.users) && r.users.length) && !r.old && !r.unsure);
}

// What the NAM library page and the Captures drawer say besides their captures (v0.7.2): trouble, the library's own
// problem this launch (workbench.library_problem: it could not be read, or found), said above the list and never
// replaced by "No captures yet"; empty, the line where no capture is listed (words: the list's own {empty, none}).
// total: the captures the list has, shown: those its search and filters leave.
function workbenchLibraryWords(lib, total, shown, words) {
  const problem = lib && typeof lib === 'object' && lib.problem && typeof lib.problem === 'object' ? lib.problem : null;
  const trouble = problem && typeof problem.text === 'string' ? problem.text : '';
  return {trouble, empty: shown ? '' : total ? words.none : trouble ? '' : words.empty};
}
// The firmware notice (workbench.firmware_notice: the Floor did not say which firmware it runs this launch), until its
// OK: '' when there is none, or it was dismissed (the same words).
function workbenchFirmwareNote(options, dismissed) {
  const text = options && typeof options === 'object' && typeof options.firmwareNotice === 'string' ? options.firmwareNotice : '';
  return text && text !== dismissed ? text : '';
}

// The version of a capture the Captures drawer's drag and the block picker put on the chain (leftovers 2026-12-04):
// its default version, as Load and Use on Floor choose it (tone_preview: library.default_version where the Floor plays
// it), when that version is on the Floor now (versions: state.versionCaptures, verified slots) and this HX Edit has its
// block (models: catalog.models); else the original, on NAM A2 Lite. capture: a row of state.captures {slot, id};
// rows: the library's rows (lib.rows, with defaultVersion). {slot, engine, version, missing}: engine, the NAM block's
// model to play it in (an original in a NAM Pedal or Lite block is silent, and the other way round); missing, the
// default version's key when it is not on the Floor yet (the original is used, and the page says so).
const WORKBENCH_VERSION_ENGINES = {original: 'HD2_AmpNAMLite', pedal: 'HD2_AmpNAMPedal', light16: 'HD2_AmpNAMLite16', light14: 'HD2_AmpNAMLite14'};
function workbenchCaptureVersion(capture, rows, versions, models) {
  const original = {slot: capture && capture.slot, engine: WORKBENCH_VERSION_ENGINES.original, version: 'original', missing: null};
  const id = capture && typeof capture.id === 'string' ? capture.id : null;
  const row = id && Array.isArray(rows) ? rows.find(r => r && r.id === id) : null;
  const key = row && typeof row.defaultVersion === 'string' ? row.defaultVersion : 'original';
  const engine = key !== 'original' && Object.hasOwn(WORKBENCH_VERSION_ENGINES, key) ? WORKBENCH_VERSION_ENGINES[key] : null;
  if (!engine || !models || typeof models !== 'object' || !models[engine]) return original;   // (as Load: the Floor cannot play it)
  const held = (Array.isArray(versions) ? versions : []).filter(v => v && v.id === id && v.version === key &&
    Number.isInteger(v.slot) && v.slot >= 1 && v.slot <= 127).map(v => v.slot).sort((a, b) => a - b);
  return held.length ? {slot: held[0], engine, version: key, missing: null} : {...original, missing: key};
}
// On a Floor whose store holds its Lite captures: the block a stored version goes on, as Put on block chooses it
// (floor_firmware.store_block). variants: lib.floorStore.variants ({key: {state, words, blocks}}, blocks: the Floor's
// blocks that play the version, smallest first); model: the block's model when the capture goes on a block of the chain
// (null for a new one). The block's own model when it plays the version, else the smallest that does; null when this
// Floor does not offer the version (no blocks). Without a blocks list: the version's own block.
function workbenchStoreEngine(variants, key, model) {
  const entry = variants && typeof variants === 'object' && Object.hasOwn(variants, key) ? variants[key] : null;
  if (!entry || !Array.isArray(entry.blocks)) return Object.hasOwn(WORKBENCH_VERSION_ENGINES, key) ? WORKBENCH_VERSION_ENGINES[key] : null;
  return entry.blocks.includes(model) ? model : typeof entry.blocks[0] === 'string' ? entry.blocks[0] : null;
}
// The note when a stored version stays on a larger block that plays it (workbenchStoreEngine kept the block's model, a
// Light version on NAM A2 Lite): its own block would save the DSP, as Put on block's status line says. '' otherwise.
const WORKBENCH_STORE_BLOCK_NAMES = {HD2_AmpNAMLite: 'NAM A2 Lite', HD2_AmpNAMLite16: 'NAM Lite 16', HD2_AmpNAMLite14: 'NAM Lite 14', HD2_AmpNAMPedal: 'NAM Pedal'};
function workbenchStoreNote(key, engine) {
  const own = Object.hasOwn(WORKBENCH_VERSION_ENGINES, key) ? WORKBENCH_VERSION_ENGINES[key] : null;
  if (!own || !engine || engine === own || !WORKBENCH_STORE_BLOCK_NAMES[engine]) return '';
  return 'It stays a ' + WORKBENCH_STORE_BLOCK_NAMES[engine] + ' block: a ' + WORKBENCH_STORE_BLOCK_NAMES[own] + ' block plays it with less DSP.';
}

// ---- a preset left unsaved, across a restart of HX Edit (leftovers 2026-12-04) --------------------------------------
// The unsaved dot is HX Edit's undo position against where it stood at the load (workbenchUnsaved), and that position
// starts again at 0 when HX Edit restarts: a preset left unsaved on the Floor then read as unchanged, and was left without
// a question. The page keeps a note (settings.json workbenchUnsaved, workbench.checked_unsaved) while the loaded preset
// is unsaved: its key and a word for its chain (workbenchChainWord). When the first reading after the page starts shows
// that preset with that chain, the dot is on again (workbenchCarriedMark: a mark no undo position equals) until a Save.
// Knob changes are not in the word (a chain the same, the knobs perhaps not); a preset saved or reloaded on the Floor
// itself while HX Edit was closed keeps the dot until the next Save.
function workbenchChainWord(state) {
  if (!state || typeof state !== 'object' || !state.preset) return '';
  const blocks = (Array.isArray(state.blocks) ? state.blocks : []).filter(b => b && typeof b.id === 'string')
    .map(b => [b.dsp, b.id, String(b.model || ''), b.position, b.path, b.enabled !== false, Number.isInteger(b.slot) ? b.slot : null])
    .sort((a, b) => (a[0] - b[0]) || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  const snaps = (Array.isArray(state.snapshots) ? state.snapshots : []).map(s => (s && typeof s === 'object' ? s.name : s) || '');
  const text = JSON.stringify([String(state.preset.name || ''), blocks, snaps]);
  let hash = 0x811c9dc5;                                    // FNV-1a, 32 bits: a short word for settings.json
  for (let i = 0; i < text.length; i++) { hash ^= text.charCodeAt(i); hash = Math.imul(hash, 0x01000193) >>> 0; }
  return ('00000000' + hash.toString(16)).slice(-8);
}
function workbenchCarriedMark(mark, note, key, word) {
  if (!key || !word || !note || typeof note !== 'object' || note.key !== key || note.word !== word) return mark;
  return {key, at: -1, carried: true};
}
// ---- look sync ("lookMarksPreset", docs/LIVE_LOOK.md section 11): the look mark and the unsaved dot ----------------
// The look mark is one empty undo step of ours (focus_view.js lookMark: {key, at, from}). Two things the page did not
// see moved HX Edit's position without leaving a change (live try 2026-12-10: 3:2 kept the dot after a look-only Save,
// and its note brought the dot back at the next start): HX Edit's own Save (its Ctrl+S, File > Save Preset, Focus Mode),
// which keeps the position, and the mark taken back by HX Edit's undo clear, which keeps it too.
// focus_view.js's state.lookMarks (published only once a look mark was made this session) says both:
// saved {key, at, n}: HX Edit saved the loaded preset with its position at `at`; unmarked {key, from, to, n}: the mark
// taken back by the clear, the position `to` after it. Each counts once (n against seen: {saved, unmarked}).
// The mark moves to a save's position (the preset is saved as it is now); to an un-mark's only when the mark stood at
// the look mark's own `from` (the look was the only change since) and the position is `to`.
function workbenchLookMarks(mark, key, undoAt, look, seen) {
  if (!look || typeof look !== 'object' || !seen || !key || typeof undoAt !== 'number') return mark;
  const saved = look.saved, unmarked = look.unmarked;
  if (saved && saved.n !== seen.saved && saved.key === key && Number.isInteger(saved.at)) mark = {key, at: saved.at};
  if (unmarked && unmarked.n !== seen.unmarked && unmarked.key === key && mark && mark.key === key &&
      mark.at === unmarked.from && undoAt === unmarked.to && Number.isInteger(unmarked.to)) mark = {key, at: unmarked.to};
  return mark;
}
// Whether the preset's only unsaved change is the look mark: our step on top of the mark, nothing below or above it.
// Such a preset gets no note (workbenchChainWord): the look draft never outlives the session (drop_look_draft), so at
// the next start the preset is as saved, and a note would bring the dot back with nothing to save. A real change made
// before or after the mark keeps its note as before (leftovers 2026-12-04).
function workbenchLookOnly(mark, key, undoAt, look) {
  const step = look && typeof look === 'object' ? look.mark : null;
  return !!step && !!mark && !!key && step.key === key && mark.key === key && Number.isInteger(step.at) &&
    step.at === undoAt && Number.isInteger(step.from) && mark.at === step.from;
}
// Whether the check of a carried note is over: no note, a reading with the noted preset and chain, or wait ms since
// the first reading with a preset (the first one can be a passing preset or a chain still being read).
function workbenchCarryDone(note, key, word, first, now, wait) {
  if (!note || typeof note !== 'object') return true;
  if (key && word && note.key === key && note.word === word) return true;
  return now - first > wait;
}

// An edit for a host that looks at which load it was asked on (state.checksLoads): one that arrives after another is dropped there.
function workbenchOfLoad(value, state) {
  return state && state.checksLoads && value && typeof value === 'object' ? {loads: state.loads, ...value} : value;
}

// Which preset is loaded, and by which load where the host counts them (state.checksLoads): what was changed is gone when it is loaded anew.
function workbenchLoadWord(state) {
  if (!state || !state.preset) return '';
  return state.preset.setlist + ':' + state.preset.number + (state.checksLoads ? '/' + state.loads : '');
}
// Another preset, asked for in answer to a question about the loaded one: such a host loads it only while that one is still loaded.
function workbenchLoadFrom(target, state) {
  return state && state.checksLoads ? {to: target, loads: state.loads} : target;
}

// The chain's width: the room the board has for it (leftovers 2026-12-04, item 6). It was at least 800 px, and its eight
// places at least 90 px each (868 px in all): Rig on stage at 1280x720 with a drawer open has about 738 px, so the
// chain's right end was cut off (the board hides what is wider). Now eight places of at least 60 px: 628 px in all.
const WORKBENCH_CHAIN_X0 = 74, WORKBENCH_STEP_LEAST = 60;
const WORKBENCH_CHAIN_LEAST = WORKBENCH_CHAIN_X0 + 8 * WORKBENCH_STEP_LEAST + 74;
function workbenchChainWidth(room) {
  return Math.max(WORKBENCH_CHAIN_LEAST, Math.floor(Number(room) || 0));
}
// The places for a width: the last one ends at `end`, 74 px before the output (its button is the last 64 px).
function workbenchChainPlaces(width, tileWidth, x0 = WORKBENCH_CHAIN_X0) {
  const end = Math.max(x0 + 8 * WORKBENCH_STEP_LEAST, width - 74), step = (end - x0) / 8;
  return {end, step, tile: Math.min(tileWidth, step - 18)};
}

// ---- A TONE3000 preview when the preset has no NAM block (Batch 2 rules sheet, rows 4 and 5) -----------------------
// Row 4: a preview block is added and the amp is switched off while you listen; a pedal tone goes before the amp, which
// stays on; an amp + cab tone switches the cab off too. Row 5: no DSP has room for a NAM block: nothing changes, the
// tray says why. (leftovers 2026-12-04, item 11: these are the rules only; see REPORT.md for what is wired)
//   blocks: the preset's blocks [{dsp, id, lane, place, kind, enabled}] (kind: the catalog category, 'amp', 'preamp',
//   'cab', 'amp-cab', ...); dsp: [{used, budget}] for DSP 1 and 2; need: what HX Edit needs free for a NAM block
//   (admitOf); gear: the tone's TONE3000 gear ('amp', 'pedal', 'full-rig', 'amp-cab', 'ir', ...).
// Returns {add: {dsp, lane, place, before}, off: [{dsp, id}], words} or {add: null, off: [], words} (row 5).
const WORKBENCH_PREVIEW_PLACES = 8;
const workbenchIsAmp = b => ['amp', 'preamp', 'amp-cab'].includes(String(b.kind || '').toLowerCase());
const workbenchIsCab = b => String(b.kind || '').toLowerCase() === 'cab';
function workbenchPreviewBlock(blocks, dsp, need, gear) {
  const list = (blocks || []).filter(b => b && [0, 1].includes(b.dsp) && Number.isInteger(b.place));
  const roomOn = d => { const v = (dsp || [])[d]; return !!v && typeof v.used === 'number' && typeof v.budget === 'number' &&
                                                  Number.isFinite(need) && v.budget - v.used + 1e-6 >= need; };
  const order = (a, b) => a.dsp - b.dsp || (a.lane || 0) - (b.lane || 0) || a.place - b.place;
  const amp = list.filter(b => workbenchIsAmp(b) && b.enabled !== false).sort(order)[0] || null;
  const taken = (d, lane) => new Set(list.filter(b => b.dsp === d && (b.lane || 0) === lane).map(b => b.place));
  const placeOn = (d, lane, near) => {
    const used = taken(d, lane), free = [...Array(WORKBENCH_PREVIEW_PLACES).keys()].filter(p => !used.has(p));
    if (!free.length) return null;
    if (near === null) return {dsp: d, lane, place: free[0], before: true};
    const left = free.filter(p => p < near), right = free.filter(p => p > near);
    return left.length ? {dsp: d, lane, place: left[left.length - 1], before: true} : {dsp: d, lane, place: right[0], before: false};
  };
  // (the amp's own DSP first, then the other one; on the amp's lane, before it, else the first free place)
  const firstDsp = amp ? amp.dsp : 0;
  let add = null;
  for (const d of [firstDsp, 1 - firstDsp]) {
    if (!roomOn(d)) continue;
    add = amp && amp.dsp === d ? placeOn(d, amp.lane || 0, amp.place) : placeOn(d, 0, null);
    if (add) break;
  }
  if (!add) {
    return {add: null, off: [], words: 'Not enough room on DSP 1 or 2 for a preview block. Free some room, or pick a preset ' +
            'with a NAM block. You can still keep the tone on this PC or load it on the Floor without hearing it.'};
  }
  const kind = String(gear || '').toLowerCase(), pedal = kind === 'pedal', withCab = /cab|full|rig/.test(kind);
  const off = [];
  if (amp && !pedal) {
    off.push({dsp: amp.dsp, id: amp.id});
    const cab = withCab ? list.filter(b => workbenchIsCab(b) && b.enabled !== false && b.dsp === amp.dsp &&
                                           (b.lane || 0) === (amp.lane || 0) && b.place > amp.place).sort(order)[0] : null;
    if (cab) off.push({dsp: cab.dsp, id: cab.id});
  }
  const words = 'Playing on a preview block, Path ' + (add.dsp + 1) +
    (off.length ? ' (your ' + (off.length > 1 ? 'amp and cab are' : 'amp is') + ' off while you listen)' : '') +
    '. Stop takes it out; Keep the block leaves it in.';
  return {add, off, words};
}

// The Floor slots view on a Floor whose capture store holds its NAM Lite captures (lib.floorStore.lite): the User IR
// slots are IRs again. A NAM capture still in one is an old Lite capture (old: true): this Floor's Lite blocks play
// from its store, so none plays that slot; it is to be moved with the migration tool, then cleared. And a NAM block's
// Model there is a store number, not an IR slot: only the IR blocks of the chain say which slots "This preset" uses
// (blocks: [{slot, nam}]). liteStore false: rows and the blocks' slots exactly as before.
function workbenchLiteSlots(rows, blocks, liteStore) {
  const here = new Set();
  for (const b of Array.isArray(blocks) ? blocks : []) if (b && Number.isInteger(b.slot) && !(liteStore && b.nam)) here.add(b.slot);
  return {rows: (rows || []).map(row => (liteStore && row.kind === 'capture' ? {...row, old: true} : row)), here: [...here]};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { workbenchOfLoad, workbenchLoadWord, workbenchLoadFrom, workbenchSeveralClick, workbenchSeveralAll, workbenchSeveralKept, workbenchSavedMark, workbenchPreviewBlock, workbenchChainWidth, workbenchChainPlaces, WORKBENCH_CHAIN_LEAST, WORKBENCH_STEP_LEAST, workbenchChainWord, workbenchCarriedMark, workbenchCarryDone, workbenchLookMarks, workbenchLookOnly, workbenchCaptureVersion, WORKBENCH_VERSION_ENGINES, workbenchStoreEngine, workbenchStoreNote, workbenchSceneSettled, WORKBENCH_SCENE_SETTLE_MS, workbenchSwitchSide, workbenchSecondClick, WORKBENCH_DOUBLE_MS, workbenchName, workbenchShape, workbenchPaths, workbenchPending, workbenchRedo, workbenchOwnSteps, workbenchUndoRedo, workbenchSwapRepeat, WORKBENCH_SWAP_REPEAT_MS, workbenchPicked, workbenchPick, WORKBENCH_PICK_HOLD_MS, workbenchSplitNote, workbenchMixNote, workbenchNodeGaps,
                     WORKBENCH_NOTE_GAP, WORKBENCH_NOTE_LEAST, workbenchNoteRoom, WORKBENCH_SIZES,
                     workbenchAdded, WORKBENCH_ADD_SELECT_MS, workbenchPresetKey, workbenchAddFollow, workbenchAddSelect, workbenchView, workbenchRailOn, workbenchUnsaved,
                     WORKBENCH_LAYOUTS, workbenchLayoutOf, workbenchSizes, WORKBENCH_SIDE_FIRST, workbenchSwitch, workbenchPlaces, WORKBENCH_NAME_LIMITS, workbenchNameTyped, workbenchNameDone,
                     workbenchPendingNamed, workbenchPendingHere, WORKBENCH_LOAD_SETTLE_MS, workbenchSettledMark, WORKBENCH_PREVIEW_END_MS, workbenchPreviewMark, workbenchPreviewOn, WORKBENCH_PREVIEW_END_WAIT_MS, WORKBENCH_PREVIEW_STEP_MS, workbenchSaveHold, WORKBENCH_BACK_MS,

 WORKBENCH_BACK_TRIES, workbenchBackAsk, workbenchSetlistName, workbenchSetlistCount, workbenchSlotRows, workbenchSlotCount, workbenchFreeRanges, workbenchSlotUsers, workbenchLoadedUse, workbenchVersionPlace, workbenchUnusedVersions, workbenchStatusOwner, workbenchStatusFor,
                     workbenchLevelKey, workbenchLevelTarget, workbenchLevelPlan, workbenchLevelChanges, workbenchLibraryWords, workbenchFirmwareNote };
}
// The Floor slots view's Clear there: an old Lite capture (row.old) only when the store's last LIST shows the
// same capture, id and kind, at its number (storeSlots.oldInStore: workbench.old_lites_in_store, which checked_clear
// asks again); every other row as before. {clear, held}: held are the old ones "not in the store yet", each marked
// cannot when this build does not offer its version (storeSlots.oldNotOffered: its store cannot hold it, so the slot
// keeps the only copy on the Floor).
function workbenchOldLiteClear(rows, storeSlots) {
  const safe = new Set(storeSlots && Array.isArray(storeSlots.oldInStore) ? storeSlots.oldInStore : []);
  const cannot = new Set(storeSlots && Array.isArray(storeSlots.oldNotOffered) ? storeSlots.oldNotOffered : []);
  const clear = [], held = [];
  for (const r of Array.isArray(rows) ? rows : []) {
    if (!r) continue;
    if (r.old && !safe.has(r.slot)) held.push(cannot.has(r.slot) ? {...r, cannot: true} : r);
    else clear.push(r);
  }
  return {clear, held};
}

if (typeof module !== 'undefined' && module.exports) module.exports.workbenchLiteSlots = workbenchLiteSlots;
if (typeof module !== 'undefined' && module.exports) module.exports.workbenchOldLiteClear = workbenchOldLiteClear;

// ---- a NAM Full capture from the Captures drawer (a store build with the NAM A2 Full) ------------------------------
// A Full in the capture store (a drawer row of variant 'full') plays in a NAM A2 Full block on path 1 whose Model knob is
// its store number. Added there through the block picker's own add, the Floor itself puts the Full's engine on path 2;
// the engine takes all of DSP 2 (7,500 cost units), so path 2 may hold nothing but that engine, and a preset holds one
// Full (the Floor refuses a second Full and a Full on path 2). models: catalog.models (the Full is there only when the
// Floor lists it); blocks: state.blocks.
const WORKBENCH_FULL = 'HD2_AmpNAMA2Full', WORKBENCH_FULL_ENGINE = 'HD2_AmpNAMEngine';
// Whether a drawer row is a Full this Floor plays: a store number in a good state, on a Floor with the NAM A2 Full.
function workbenchFullEntry(item, models) {
  return !!item && typeof item === 'object' && item.variant === 'full' && Number.isInteger(item.slot) && item.slot >= 1 && item.slot <= 128 &&
    !workbenchStoreRowRefusal(item) && !!models && typeof models === 'object' && !!models[WORKBENCH_FULL];
}
// What a Full row dropped on target asks (null: not there). target: a block of the chain ({dsp, id, model}): a NAM A2
// Full block gets the row's number as its Model (one undo step, as its own knob); an empty place ({dsp, lane, place}): a
// NAM A2 Full block with that Model, on path 1 only, while no Full is in the preset and path 2 holds no block but the
// Full's engine (the DSP room on path 1 is the page's check, fitsOn).
function workbenchFullDrop(item, target, blocks, models) {
  if (!workbenchFullEntry(item, models) || !target || typeof target !== 'object') return null;
  if (typeof target.id === 'string') {
    return target.model === WORKBENCH_FULL ? {action: 'set', value: {dsp: target.dsp, id: target.id, key: 'Index', value: item.slot, phase: 'single'}} : null;
  }
  const chain = (Array.isArray(blocks) ? blocks : []).filter(b => b && /^block\d{1,2}$/.test(String(b.id)));
  if (target.dsp !== 0 || chain.some(b => b.model === WORKBENCH_FULL) || chain.some(b => b.dsp === 1 && b.model !== WORKBENCH_FULL_ENGINE)) return null;
  if (workbenchFullBeside(WORKBENCH_FULL, target, blocks, models)) return null;     // (a NAM Pedal, or two Lites, on path 1)
  return {action: 'add', value: {dsp: 0, lane: target.lane, place: target.place, symbol: WORKBENCH_FULL, slot: item.slot}};
}
// Why a Full row cannot go on target, in a few words ('' when it can, or when the row is no Full): workbenchFullDrop's rule
// said, for the block picker's greyed cards (the drawer's drag greys the places instead).
function workbenchFullWhy(item, target, blocks, models) {
  if (!item || typeof item !== 'object' || item.variant !== 'full') return '';
  const refused = workbenchStoreRowRefusal(item);
  if (refused) return refused;
  if (!models || typeof models !== 'object' || !models[WORKBENCH_FULL]) return 'This Floor\u2019s firmware has no NAM A2 Full block';
  if (!target || typeof target !== 'object' || workbenchFullDrop(item, target, blocks, models)) return '';
  if (typeof target.id === 'string') return 'A Full goes on a \u201c+\u201d of path 1 or onto the NAM A2 Full block';
  if (target.dsp !== 0) return 'A Full goes on path 1: the Floor puts its engine on path 2';
  const chain = (Array.isArray(blocks) ? blocks : []).filter(b => b && /^block\d{1,2}$/.test(String(b.id)));
  if (chain.some(b => b.model === WORKBENCH_FULL)) return 'This preset has a NAM A2 Full already (one per preset)';
  const beside = workbenchFullBeside(WORKBENCH_FULL, target, blocks, models);
  if (beside) return beside;
  return 'Path 2 must be empty: the Full\u2019s engine there takes all of DSP 2';
}
// The Lite kind beside a NAM A2 Full on path 1 (the Floor's own rules, helix-floor/floor/fullnam_cost.py PRE_DOC_FN6A, FN6b
// with PRE_LAYERS_BESIDE_FULL; the Floor page's NAM Full text): ONE NAM A2 Lite, Lite 16 or Lite 14 may sit beside the Full
// there; a NAM Pedal may not (rule X); and a block becomes a Full there only while path 1 holds no NAM Pedal (that block
// itself included: "delete it first") and at most one other Lite-kind block. symbol: the model the target becomes (a new
// block on a place {dsp, lane, place}, or a block {dsp, id, model} changed to it). The words why it may not, '' when it may,
// when the model does not change, or on a Floor without the NAM Full (nothing changes there). focus_view.py's
// FocusView._full_beside says the same words.
const WORKBENCH_LITE_KIND = Object.freeze(['HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal']);
const WORKBENCH_NAM_PEDAL = 'HD2_AmpNAMPedal';
const WORKBENCH_BESIDE_FULL_WORDS = Object.freeze({
  pedal: 'A NAM Pedal does not go beside a NAM A2 Full on path 1: use an A2 Lite, Lite 16 or Lite 14 block there',
  second: 'One Lite block goes beside a NAM A2 Full on path 1, and this preset has one there already',
  fullPedal: 'Not while path 1 holds a NAM Pedal block: delete it first, then add the Full',
  fullOwnPedal: 'A NAM Pedal block does not become a NAM A2 Full: delete it, then add the Full',
  fullLites: 'Path 1 holds two Lite blocks: a NAM A2 Full takes only one beside it, so delete one first',
});
function workbenchFullBeside(symbol, target, blocks, models) {
  if (!models || typeof models !== 'object' || !models[WORKBENCH_FULL] || !target || typeof target !== 'object' || target.dsp !== 0) return '';
  const own = typeof target.id === 'string' ? target : null;
  if (own && own.model === symbol) return '';
  const others = (Array.isArray(blocks) ? blocks : []).filter(b => b && b.dsp === 0 && /^block\d{1,2}$/.test(String(b.id)) && !(own && b.id === own.id));
  const lites = others.filter(b => WORKBENCH_LITE_KIND.includes(b.model));
  if (symbol === WORKBENCH_FULL) {
    if (own && own.model === WORKBENCH_NAM_PEDAL) return WORKBENCH_BESIDE_FULL_WORDS.fullOwnPedal;
    if (lites.some(b => b.model === WORKBENCH_NAM_PEDAL)) return WORKBENCH_BESIDE_FULL_WORDS.fullPedal;
    return lites.length > 1 ? WORKBENCH_BESIDE_FULL_WORDS.fullLites : '';
  }
  if (!WORKBENCH_LITE_KIND.includes(symbol) || !others.some(b => b.model === WORKBENCH_FULL)) return '';
  if (symbol === WORKBENCH_NAM_PEDAL) return WORKBENCH_BESIDE_FULL_WORDS.pedal;
  return lites.length ? WORKBENCH_BESIDE_FULL_WORDS.second : '';
}
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchFullBeside, WORKBENCH_BESIDE_FULL_WORDS});
// A NAM block's DSP load (the firmware's cost / 100; a DSP is 75) where the catalog has none: the Floor's declared
// figures (A2 Lite 3,600, Lite 16 2,800, Lite 14 2,575, Pedal 750; the Full 100 on path 1 and its engine 7,500 on path 2).
const WORKBENCH_NAM_LOADS = {HD2_AmpNAMLite: 36, HD2_AmpNAMLite16: 28, HD2_AmpNAMLite14: 25.75, HD2_AmpNAMPedal: 7.5,
                             [WORKBENCH_FULL]: 1, [WORKBENCH_FULL_ENGINE]: 75};
function workbenchNamLoad(loads, symbol) {
  const own = Number((loads && typeof loads === 'object' ? loads : {})[symbol]);
  return Number.isFinite(own) && own > 0 ? own : Object.hasOwn(WORKBENCH_NAM_LOADS, symbol) ? WORKBENCH_NAM_LOADS[symbol] : NaN;
}
// A picker card's share of its DSP for a NAM block (load of budget, the meter's units): "48%"; a Full: its own share of
// path 1 and all of DSP 2 for its engine, "1% + DSP 2". '' when unknown.
function workbenchNamShare(symbol, load, budget) {
  if (!Number.isFinite(load) || !(budget > 0)) return '';
  const share = Math.round(100 * load / budget);
  return symbol === WORKBENCH_FULL ? Math.max(1, share) + '% + DSP 2' : share + '%';
}
// The capture a NAM A2 Full block plays on a store build (store: workbenchStoreCaptures, null on any other build): the
// store's Full entry at the block's Model (block.fullModel, a store number: focus_view.js reads it), else the number
// alone, {slot, name: 'Model N', icon: ''}, as a Lite block's unknown number is said (a Lite's entry there is no Full).
// null for any other block, a build without the store, or a Model not read. rows: the library's rows (lib.rows): a Full
// entry the store's LIST could not tie to a capture (no id) is the library's capture whose own record puts its Full at
// that number (row.floorModels.full), named and pictured as the Lite tiles are (row.name, row.icon, row.gear).
function workbenchFullOnBlock(block, store, rows) {
  if (!block || block.model !== WORKBENCH_FULL || !store || typeof store !== 'object' || !Number.isInteger(block.fullModel)) return null;
  const n = block.fullModel;
  const entry = (Array.isArray(store.items) ? store.items : []).find(c => c && c.slot === n && c.variant === 'full');
  if (!entry) return {slot: n, name: 'Model ' + n, icon: ''};
  if (typeof entry.id === 'string' && entry.id) return entry;
  const row = (Array.isArray(rows) ? rows : []).find(r => r && typeof r.id === 'string' && r.floorModels && r.floorModels.full === n);
  return row ? {...entry, name: String(row.name || entry.name || ''), icon: row.icon || '', gear: row.gear || '', id: row.id} : entry;
}
// A block's capture on a store build (store: workbenchStoreCaptures; null on any other build, where the page names a NAM
// block by its User IR slot): the NAM A2 Full's (workbenchFullOnBlock), else a NAM block's (nam: catalog.nam) store entry
// at its Model, else the number alone, "Model N". null for a block that plays no capture, or a Full whose Model is not read.
// (The Workbench's and Focus Mode's capture(): one rule for both pages.)
function workbenchStoreBlockCapture(block, store, rows, nam) {
  if (!block || !store || typeof store !== 'object') return null;
  const full = workbenchFullOnBlock(block, store, rows); if (full) return full;
  if (!Array.isArray(nam) || !nam.includes(block.model) || !Number.isInteger(block.slot)) return null;
  return (Array.isArray(store.items) ? store.items : []).find(c => c && c.slot === block.slot) || {slot: block.slot, name: 'Model ' + block.slot, icon: ''};
}
// The NAM A2 Full block's picker list on a store build (found: workbenchPickerCaptures): the store's Full captures only
// (a Lite capture plays in a Lite block, not on its Model), counted and said as such; not read yet: as found says it.
function workbenchFullCaptures(found) {
  if (!found || typeof found !== 'object' || !found.read) return found;
  const items = (Array.isArray(found.items) ? found.items : []).filter(c => c && c.variant === 'full');
  return {...found, items, count: String(items.length), title: 'The NAM Full captures in the Floor\u2019s capture store',
          empty: 'No Full capture in the Floor\u2019s capture store yet. Put one there from the NAM library.'};
}
// The Full block's DSP in its panel, as the Floor's meter counts it (a DSP is 75 load units): its own block on path 1
// (fullLoad: 1 -> about 1% of DSP 1) and its engine on path 2 (engineLoad: 75 -> all of DSP 2). '' when unknown.
function workbenchFullBlockDsp(fullLoad, engineLoad) {
  if (!Number.isFinite(fullLoad) || !Number.isFinite(engineLoad)) return '';
  const one = Math.max(1, Math.round(fullLoad / 75 * 100)), two = Math.round(engineLoad / 75 * 100);
  return 'about ' + one + '% of DSP 1 + ' + (two >= 100 ? 'all' : two + '%') + ' of DSP 2';
}
// While path 1 holds a NAM A2 Full block (on a Floor that has the Full), path 2 is its engine's: the Floor puts the
// engine there itself and it takes all of DSP 2, also before HX Edit shows it (HX Edit shows it after its next reading of
// the chain). Nothing else may go on path 2 then; deleting or undoing the Full frees it.
const WORKBENCH_FULL_LOCK_WORDS = 'Used by the NAM Full\u2019s engine';
function workbenchFullLock(blocks, models) {
  return !!models && typeof models === 'object' && !!models[WORKBENCH_FULL] && (Array.isArray(blocks) ? blocks : [])
    .some(b => b && b.dsp === 0 && /^block\d{1,2}$/.test(String(b.id)) && b.model === WORKBENCH_FULL);
}
// The chain as the Workbench draws it: while path 2 is the Full's (workbenchFullLock) and HX Edit shows no engine there
// yet, a read-only stand-in for the engine at its first place ({id: 'full-engine', standIn: true}); the real engine
// block (by its model) once HX Edit shows it (never both).
function workbenchFullEngineShown(blocks, models) {
  const all = Array.isArray(blocks) ? blocks : [];
  if (!workbenchFullLock(all, models) || all.some(b => b && b.dsp === 1 && b.model === WORKBENCH_FULL_ENGINE)) return all;
  // (another block on path 2, never put there while locked: drawn as it is; the stand-in takes the first free place)
  const taken = new Set(all.filter(b => b && b.dsp === 1 && b.path !== 1 && /^(block\d{1,2}|pending)$/.test(String(b.id))).map(b => b.position));
  let place = 0;
  while (taken.has(place)) place++;
  if (place >= WORKBENCH_PLACES) return all;
  return all.concat([{dsp: 1, id: 'full-engine', model: WORKBENCH_FULL_ENGINE, position: place, path: 0, enabled: true, standIn: true}]);
}
// An engine on path 2 with no NAM A2 Full on path 1 (left over: the Floor removes it with its Full, so seldom seen):
// that block, else null
function workbenchOrphanEngine(blocks, models) {
  const all = Array.isArray(blocks) ? blocks : [];
  if (!models || typeof models !== 'object' || !models[WORKBENCH_FULL] || workbenchFullLock(all, models)) return null;
  return all.find(b => b && b.dsp === 1 && /^block\d{1,2}$/.test(String(b.id)) && b.model === WORKBENCH_FULL_ENGINE) || null;
}
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {WORKBENCH_FULL, WORKBENCH_FULL_ENGINE, workbenchFullEntry, workbenchFullDrop,
  workbenchFullWhy, WORKBENCH_NAM_LOADS, workbenchNamLoad, workbenchNamShare, workbenchFullOnBlock, workbenchStoreBlockCapture, workbenchFullBlockDsp, workbenchFullCaptures,
  WORKBENCH_FULL_LOCK_WORDS, workbenchFullLock, workbenchFullEngineShown, workbenchOrphanEngine});

// The Lite migration (lite_migration_ui, lib.liteMigration): the banner's words, '' for none. Shown only with captures to
// move counted, not after Not now (this launch), and not while its Review is open.
function workbenchLiteBanner(migration) {
  const m = migration && typeof migration === 'object' ? migration : null;
  if (!m || m.dismissed || m.state !== 'idle' || !Number.isInteger(m.count) || m.count < 1) return '';
  return m.count === 1 ? '1 Lite capture is still in an IR slot – Move it into the store?'
    : m.count + ' Lite captures are still in IR slots – Move them into the store?';
}
// A blocked row's reason in a few words (the whole reason is shown below the row).
function workbenchLiteReason(why) {
  const w = String(why || '');
  let m;
  if ((m = /^Model (\d+) holds (?:the|a) Full capture/.exec(w))) return 'a Full is at Model ' + m[1];
  if ((m = /^Model (\d+) holds another capture/.exec(w))) return 'Model ' + m[1] + ' is taken';
  if ((m = /^(?:the )?same capture as IR (\d+)/.exec(w))) return 'same capture as IR ' + m[1];
  if ((m = /^already in the store at Model (\d+)/.exec(w))) return 'already at Model ' + m[1];
  if (/^the store has no number/.test(w)) return 'no such Model number';
  if (/^not a capture the store takes/.test(w)) return 'not a capture the store takes';
  if (/^no free number/.test(w)) return 'the store is full';
  const first = w.split(/[:(]/)[0].trim();
  return first.length > 40 ? first.slice(0, 39).trimEnd() + '…' : first;
}
// One row of its Review or result: {where: 'IR 3', status (short: 'Model 3', 'already there', 'blocked: <a few words>'),
// detail (the whole reason, '' when the status says it all), tone: 'ok' | 'warn' | 'bad' | ''}.
function workbenchLiteRow(row) {
  const r = row && typeof row === 'object' ? row : {};
  const where = 'IR ' + r.slot;
  const result = String(r.result || ''), why = String(r.why || '');
  const after = (text, head) => text.slice(head.length).replace(/^[:,]\s*/, '').trim();
  if (result === 'verified') return {where, status: 'in the store, checked', detail: '', tone: 'ok'};
  if (result.startsWith('failed')) return {where, status: 'failed', detail: after(result, 'failed'), tone: 'bad'};
  if (result.startsWith('not sent')) return {where, status: 'not sent', detail: after(result, 'not sent'), tone: 'warn'};
  if (result.startsWith('stored, not verified')) {
    return {where, status: 'sent, not checked', detail: after(result, 'stored, not verified'), tone: 'warn'};
  }
  if (result) return {where, status: workbenchLiteReason(result), detail: result, tone: 'warn'};
  if (r.action === 'send') return {where, status: 'Model ' + r.to, detail: why, tone: ''};
  if (r.action === 'done') return {where, status: 'already there', detail: '', tone: 'ok'};
  if (r.action === 'blocked') return {where, status: 'blocked: ' + workbenchLiteReason(why), detail: why, tone: 'bad'};
  if (r.action === 'skip') return {where, status: 'skipped', detail: why, tone: ''};
  return {where, status: workbenchLiteReason(why), detail: why, tone: ''};
}
// ---- a Floor whose capture store holds its captures: what is on the Floor ------------------------------------------
// On such a Floor a NAM block's Model is a store number, so "on the Floor" is the store, not the User IR slots. A capture
// is on the Floor when a User IR slot holds it (row.irSlots) or its capture store does (row.floorModels: {variant: store
// number}, nam_library.floor_models, from the records each whole LIST brings in line); on a Floor with one number per amp,
// when something is at its number (row.floorNumbers: {version: number}, workbench.library_view).
function workbenchOnFloor(row) {
  if (!row || typeof row !== 'object') return false;
  if (Array.isArray(row.irSlots) && row.irSlots.length) return true;
  if (row.onFloor === true) return true;
  const held = row.floorNumbers || row.floorModels, models = held && typeof held === 'object' ? held : {};
  return Object.values(models).some(Number.isInteger);
}
// The Captures drawer on a Floor whose store holds its Lite captures (storeSlots.lite: workbench.store_slots_view): the
// store's LIST, each number with its capture ({slot: store number, name, icon, gear, id, variant, kindName}; icon and gear
// from the library's row when the capture is this PC's). {read: false, items: []} while the LIST is not read (nothing is
// claimed); null on every other Floor (its captures are in the User IR slots: state.captures).
function workbenchStoreCaptures(storeSlots, rows) {
  if (!storeSlots || typeof storeSlots !== 'object' || storeSlots.lite !== true) return null;
  if (storeSlots.state !== 'read') return {read: false, items: []};
  const byId = new Map((Array.isArray(rows) ? rows : []).filter(r => r && typeof r.id === 'string').map(r => [r.id, r]));
  const items = (Array.isArray(storeSlots.slots) ? storeSlots.slots : []).filter(s => s && Number.isInteger(s.idx)).map(s => {
    const row = typeof s.id === 'string' ? byId.get(s.id) : null;
    // (a number no library capture holds: the picture and kind picked from its name, workbench.store_slots_view)
    const own = row ? null : s;
    return {slot: s.idx, name: String((row && row.name) || s.name || ''), icon: (row ? row.icon : own.icon) || '', gear: (row ? row.gear : own.gear) || '',
            id: typeof s.id === 'string' ? s.id : null, variant: s.variant || null, kindName: s.kindName || '', state: s.state || 'ok'};
  });
  return {read: true, items: items.sort((a, b) => a.slot - b.slot)};
}
// The block picker's "NAM captures" list: on a Floor whose store holds its Lite captures, the store's own entries
// (workbenchStoreCaptures; not read yet: said so, not counted), else the captures in the Floor's User IR slots.
// {items, read, count, title, empty}.
function workbenchPickerCaptures(storeSlots, rows, captures) {
  const store = workbenchStoreCaptures(storeSlots, rows);
  if (!store) {
    const items = Array.isArray(captures) ? captures : [];
    return {items, read: true, count: String(items.length), title: 'The NAM captures on the Floor',
            empty: 'No capture on the Floor yet. Put one there from the NAM library.'};
  }
  if (!store.read) {
    return {items: [], read: false, count: '…', title: 'The Floor’s capture store is not read yet',
            empty: 'The Floor’s capture store is not read yet. It is read at each start that has something to send, and with Read the Floor’s store (NAM library, Floor slots).'};
  }
  return {items: store.items, read: true, count: String(store.items.length), title: 'The NAM captures in the Floor’s capture store',
          empty: 'No capture in the Floor’s capture store yet. Put one there from the NAM library.'};
}
// The Floor slots page's line under its title: on a Floor whose store holds its Lite captures (storeSlots.lite), its
// capture store and any old Lite captures left in IR slots; else the User IR slots and the NAM Full block's store.
function workbenchFloorSlotsHead(storeSlots) {
  return storeSlots && storeSlots.lite === true ? 'What is in the Floor\u2019s capture store, and any old Lite captures still in its User IR slots'
    : 'What is in each of the Floor\u2019s 128 User IR slots and its Full store';
}
// The Captures drawer's count: how many are on the Floor, or that the store is not read yet (storeList:
// workbenchStoreCaptures; null on a Floor without one).
function workbenchDrawerCount(count, storeList) {
  return storeList && !storeList.read ? 'store not read yet' : count + ' on the Floor';
}
// Why a store entry cannot go on a block ('' when it can): only an entry in a good state is played by a NAM block
// (focus_view.set_store_captures keeps the 'ok' ones).
function workbenchStoreRowRefusal(item) {
  if (!item || typeof item !== 'object' || !item.state || item.state === 'ok') return '';
  const what = 'Model ' + item.slot + (item.name ? ' (' + item.name + ')' : '');
  const why = {damaged: 'is damaged', 'needs-resend': 'holds an older copy', 'needs-fix': 'needs a fix', foreign: 'is not from this PC'}[item.state] || 'is not ready';
  const again = ['damaged', 'needs-resend'].includes(item.state) ? ' Put on Floor in the NAM library sends it again.' : '';
  return what + ' ' + why + ' in the Floor’s capture store, so no block plays it.' + again;
}
// Where one version of a capture is on a Floor whose store holds its Lite captures: its own store file's number (each
// version is a file of its own, at its own Model number: row.floorModels), the original's Full too; a copy still in a User
// IR slot is from before the store and no block plays it there (said so). Never removable here: the store's own Remove
// from Floor takes a version off. fullApart: the Full has a row of its own, so the original's says only its own.
// On a Floor with one number per amp it is the amp's number (row.floorNumbers).
// {slots: [], models, presets: 0, removable: false, text}.
function workbenchStoreVersionPlace(row, key, fullApart = false) {
  const r = row && typeof row === 'object' ? row : {}, stored = r.floorNumbers || r.floorModels, models = stored && typeof stored === 'object' ? stored : {};
  const word = r.floorNumbers ? 'Number ' : 'Model ';
  const own = Number.isInteger(models[key]) ? [models[key]] : [];
  const parts = own.map(n => word + n);
  if (key === 'original' && !fullApart && Number.isInteger(models.full)) parts.push('Full: ' + word + models.full);
  const held = key === 'original' ? r.irSlots : (r.versionSlots || {})[key];
  const old = [...new Set((Array.isArray(held) ? held : []).filter(s => Number.isInteger(s) && s >= 1 && s <= 127))].sort((a, b) => a - b);
  const oldWords = old.length ? 'old copy in IR ' + (old.length === 1 ? 'slot ' : 'slots ') + old.join(', ') + ' (no block plays it there)' : '';
  const text = (parts.length ? 'On the Floor: ' + parts.join(' · ') : 'Only on this PC') + (oldWords ? ' · ' + oldWords : '');
  return {slots: [], models: own, presets: 0, removable: false, text};
}

if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchLiteBanner, workbenchLiteRow});
// The library's meter on a Floor whose store holds its captures: the store's numbers (storeSlots: lo..hi, used), apart
// from the 128 User IR slots its IRs use. null on every other Floor (one IR-slot meter, as before).
// The store meter's words: its headline (workbenchStoreMeter), how many of its numbers hold a capture of this PC's library
// and how many are only on the Floor, and only while old Lite copies are still in IR slots (oldLite), where to clear
// them (where: "Clean-up" on the Floor slots page, "Floor slots \u2192 Clean-up" elsewhere). No IR-slot totals.
function workbenchStoreMeterLines(storeSlots, oldLite, where) {
  const meter = workbenchStoreMeter(storeSlots);
  if (!meter) return null;
  const slots = meter.read && Array.isArray(storeSlots.slots) ? storeSlots.slots.filter(s => s && Number.isInteger(s.idx)) : [];
  const mine = slots.filter(s => typeof s.id === 'string' && s.id).length;
  const old = Number.isInteger(oldLite) && oldLite > 0 ? oldLite : 0;
  return {...meter, lines: (meter.read ? [mine + ' in your library \u00b7 ' + (slots.length - mine) + ' only on the Floor'] : [])
    .concat(old ? [old + ' old Lite capture' + (old === 1 ? '' : 's') + ' in IR slots can be cleared under ' + where + '.'] : [])};
}
function workbenchStoreMeter(storeSlots) {
  if (!storeSlots || typeof storeSlots !== 'object' || storeSlots.lite !== true) return null;
  const total = Number.isInteger(storeSlots.lo) && Number.isInteger(storeSlots.hi) ? storeSlots.hi - storeSlots.lo + 1 : 128;
  if (storeSlots.state !== 'read') return {read: false, used: 0, total, text: 'Capture store not read yet'};
  const used = Number.isInteger(storeSlots.used) ? storeSlots.used : (Array.isArray(storeSlots.slots) ? storeSlots.slots.length : 0);
  return {read: true, used, total, text: used + ' of ' + total + ' store numbers used'};
}

// The block each version of a capture plays in, as its row names it: the original in NAM A2 Lite, and in NAM A2 Full too
// where this Floor has the Full (full: the Floor's 0x4f answer lists it); a Light version in NAM Lite 16, a Lighter one
// in NAM Lite 14, a Pedal one in NAM Pedal.
const WORKBENCH_VERSION_BLOCK_NAMES = {original: 'NAM A2 Lite', light16: 'NAM Lite 16', light14: 'NAM Lite 14', pedal: 'NAM Pedal', full: 'NAM A2 Full'};
function workbenchVersionBlock(key, full) {
  const name = WORKBENCH_VERSION_BLOCK_NAMES[key] || '';
  return key === 'original' && full ? name + ' or NAM A2 Full' : name;
}
// The NAM A2 Full's DSP as the Floor's meter shows it (a DSP is 75 load units, 7,500 cost): its block on path 1
// (fullLoad, its cost / 100: 1 -> 1% of DSP 1) and its engine on path 2 (engineLoad: 75 -> all of DSP 2). '' when
// the Floor did not list them.
function workbenchFullDsp(fullLoad, engineLoad) {
  if (!Number.isFinite(fullLoad) || !Number.isFinite(engineLoad)) return '';
  const one = Math.max(1, Math.round(fullLoad / 75 * 100)), two = Math.round(engineLoad / 75 * 100);
  return one + '% of DSP 1 + ' + (two >= 100 ? 'all' : two + '%') + ' of DSP 2';     // (as the editor's path headers name them)
}

if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchVersionBlock, workbenchFullDsp});
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchOnFloor, workbenchStoreCaptures, workbenchPickerCaptures, workbenchDrawerCount, workbenchFloorSlotsHead,
  workbenchStoreRowRefusal, workbenchStoreVersionPlace, workbenchStoreMeter});

// The Floor slots page on a Floor whose store holds its Lite captures (storeSlots.lite): it shows the store's list, its
// meter counts store numbers, and the User IR slots show only as a clean-up entry while old Lite captures are still in
// them (oldLite: how many, slots 1 to 127; IRs are in the IRs panel). filter: the entry picked; the store's list unless
// the clean-up entry is picked and still there. null on any other Floor: its slots page as before.
function workbenchStoreSlotPage(storeSlots, oldLite, filter) {
  if (!storeSlots || typeof storeSlots !== 'object' || storeSlots.lite !== true) return null;
  const old = Number.isInteger(oldLite) && oldLite > 0 ? oldLite : 0;
  const stored = storeSlots.state === 'read' && Array.isArray(storeSlots.slots) ? storeSlots.slots.length : 0;
  return {filter: filter === 'captures' && old ? 'captures' : 'full',
          groups: [['Capture store', [['In the store', stored, 'full']]]].concat(old ? [['Clean-up', [['Old Lite captures in IR slots', old, 'captures']]]] : []),
          meter: workbenchStoreMeterLines(storeSlots, old, 'Clean-up')};
}
// The block a store entry plays in, by its variant: beside its kind ("NAM Amp · Full"), so two captures of one name
// at two numbers (a Lite and a Full) are told apart.
const WORKBENCH_STORE_ENGINE_NAMES = {full: 'Full', original: 'A2 Lite', light16: 'Lite 16', light14: 'Lite 14', pedal: 'Pedal'};
function workbenchStoreEngineName(variant) { return WORKBENCH_STORE_ENGINE_NAMES[variant] || ''; }
function workbenchStoreKindWords(kind, item) {
  const engine = item && typeof item.variant === 'string' ? workbenchStoreEngineName(item.variant) : '';
  return engine ? kind + ' · ' + engine : kind;
}
// What a click on a Full in the Captures drawer says: it plays in a NAM A2 Full block, set to its Model number.
function workbenchFullCaptureWords(item) {
  const name = (item && item.name) || 'This capture', n = item && item.slot;
  return name + ' is a NAM Full capture (Model ' + n + '). Drag it onto a \u201c+\u201d of path 1 (path 2 empty, one Full per preset) or onto a NAM A2 Full block.';
}
// The block panel's "Capture on this block" line: its number (a store number on a Floor whose store holds its Lite
// captures, store: true; else its User IR slot) and its kind, with its block on a store Floor; a capture not in the NAM
// library on this PC is said so.
function workbenchCaptureOnBlock(slot, taken, kind, store) {
  const known = store ? !!(taken && typeof taken.id === 'string' && taken.id) : !!(taken && 'gear' in taken);
  return {num: (store ? 'Model ' : 'IR slot ') + slot, sub: known ? (store ? workbenchStoreKindWords(kind, taken) : kind) : 'Not in the NAM library'};
}

if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchStoreSlotPage, workbenchStoreEngineName,
  workbenchStoreKindWords, workbenchFullCaptureWords, workbenchCaptureOnBlock});
// Whether the Floor slots page says "No slot matches." under its list: nothing shown for a filter that picks rows; never
// for the store's list while what the store holds is not known (not read yet, or no store), which says so itself.
function workbenchNoSlotMatch(shown, filter, storeSlots) {
  if (shown || filter === 'free' || filter === 'all') return false;
  return !(filter === 'full' && !(storeSlots && storeSlots.state === 'read'));
}
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchNoSlotMatch});
// The Floor slots page's list on a store Floor (storePage: workbenchStoreSlotPage), for the entry picked (filter): the
// store's list says Model numbers and their state, has no preview-slot strip (a User IR slot: it shows with the old Lite
// captures in IR slots) and a store number's side, the first stored one until one is picked (selected), none while the
// store is not read. Anything else: as before ({store: false}).
function workbenchStoreListView(storePage, filter, storeSlots, selected) {
  if (!storePage || filter !== 'full') return {store: false, number: 'Slot', use: 'Used by', preview: true, selected};
  const read = !!storeSlots && storeSlots.state === 'read', slots = read && Array.isArray(storeSlots.slots) ? storeSlots.slots : [];
  return {store: true, number: 'Model', use: 'State', preview: false,
          selected: !read ? null : selected !== null && selected !== undefined ? selected : slots.length ? slots[0].idx : null};
}
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchStoreListView, workbenchStoreMeterLines});
// The Captures drawer's width (dragged by its right edge, kept in settings.json workbenchDrawerWidth, workbench.py): held
// to 300 px at least and 640 px at most, and at most 45% of the window (the 300 px wins in a small window). Anything that
// is not a number is the default, which is itself held the same way.
const WORKBENCH_DRAWER = {min: 300, max: 640, share: 0.45, normal: 328};
function workbenchDrawerWidth(width, windowWidth) {
  const most = Math.max(WORKBENCH_DRAWER.min, Math.min(WORKBENCH_DRAWER.max, windowWidth > 0 ? Math.floor(windowWidth * WORKBENCH_DRAWER.share) : WORKBENCH_DRAWER.max));
  const wanted = typeof width === 'number' && Number.isFinite(width) ? width : WORKBENCH_DRAWER.normal;
  return Math.round(Math.min(Math.max(wanted, WORKBENCH_DRAWER.min), most));
}
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {workbenchDrawerWidth});
if (typeof module !== 'undefined' && module.exports) Object.assign(module.exports, {WORKBENCH_SNAPSHOT_RGB, workbenchSnapshotLed});
