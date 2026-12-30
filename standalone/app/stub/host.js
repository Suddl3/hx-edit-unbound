'use strict';
// A host that plays a made-up preset (made_up.js) so the pages can be opened with no Floor and no HX Edit. It speaks as the real
// one does (CONTRACT.md) and answers the simple requests: select, set, undo, redo, snapshot, preset, and the two pages.
//   HXU_STUB_LOG   a file that gets every line it is sent
//   HXU_STUB_LAST  when its input ends it still tells a state, a line of the lists, a problem and a page to show
//   HXU_STUB_TONE  the address that takes a picked tone: with it, TONE3000's button opens the site
const fs = require('node:fs');
const readline = require('node:readline');
const {catalog, look, presets} = require('./made_up.js');

const say = message => process.stdout.write(JSON.stringify(message) + '\n');
say({type: 'device', name: 'Helix Floor', connected: true, firmware: 'HX Unbound'});
say({type: 'guide', path: 'C:/made-up.pdf'});
const open = new Set();
const callback = process.env.HXU_STUB_TONE;
let numbering = 'number', number = 0, undone = [], done = [], from = null, undoAt = 0, loads = 1, pending = null, preset = structuredClone(presets[0]);

const blockAt = v => v && preset.blocks.find(b => b.dsp === v.dsp && b.id === v.id);
function state() {
  const at = blockAt(preset.selected);
  return {
    blocks: preset.blocks.map(({all, ...block}) => block), selected: preset.selected, values: at ? at.all : {},
    assign: at ? {...preset.selected, controls: {}, footswitch: {}, snapshots: preset.snapshots.map(() => ({values: {}}))} : null,
    captures: [], irs: [], otherCaptures: [], versionCaptures: [], slot128: null, clearing: null, clearNote: null,
    preset: {setlist: 0, number, name: preset.name}, presets: Array.from({length: 128}, (_, n) => presets[n] ? presets[n].name : 'New Preset'),
    setlists: {names: ['Made up', ...Array.from({length: 7}, (_, n) => 'Empty ' + (n + 2))], shown: 0}, looking: null,
    canInsert: true, canDragBetween: true, canMenu: true, canPickSeveral: true, canPopOut: true, canSetTempo: tempoSelect !== 2, tempoSelect, endSettings: endSettings(), canReset: true,
    snapshots: preset.snapshots, snapshotColors: preset.snapshots.map(() => 0), snapshot: preset.snapshot, tempo: preset.tempo, topology: preset.topology,
    presetRenameReady: false, presetRename: null, gridEdit: null, snapJob: null, undo: done.length > 0, redo: undone.length > 0, undoAt, undoSize: null,
    saved: null, numbering, changed: done.length > 0, unsaved: done.length > 0, presetUnsaved: done.length > 0, loads, metronomeUnsaved: false, pendingName: pending, lookRedo: false, lookMarks: null, previewing: false, previewEnded: null,
  };
}
// An output's settings of the preset: one tab with controls, one with the reason why there are none.
const ends = {setting1: 1, setting2: -6, setting3: false};
let tempoSelect = 1;
function endSettings() {
  const at = preset.selected;
  if (!at || at.id !== 'outputA') return null;
  const params = [{id: 'setting1', name: 'Way', min: 0, max: 2, default: 0, display: 'end_way', kind: 'steps', whole: true},
                  {id: 'setting2', name: 'Loudness', min: -60, max: 6, default: 0, display: 'end_level', kind: 'knob'},
                  {id: 'setting3', name: 'Glow', min: false, max: true, default: false, display: 'end_glow', kind: 'switch'}];
  return {...at, tabs: [{key: 'cab', name: 'Cab', note: '', params, values: ends,
                         rules: {end_way: {format: ['One', 'Two', 'Three'], isDiscrete: true}, end_level: {formatUnits: '%+.1f dB'}, end_glow: {}}},
                        {key: 'amp', name: 'Amp', note: 'Not used now.', params: [], values: {}, rules: {}}]};
}
const post = (page, message) => { if (open.has(page)) say({type: 'post', page, message}); };
const show = () => { for (const page of open) post(page, {type: 'state', state: state()}); };

function load(n) {
  number = n; pending = null; undone = []; done = []; from = null; loads++;
  preset = structuredClone(presets[n] || {...presets[0], name: 'New Preset'});
}
const put = (block, key, value) => { if (key === '@enabled') block.enabled = value; else block.all[key] = value; };
const get = (block, key) => key === '@enabled' ? block.enabled : block.all[key];
function set(v) {
  const block = blockAt(v);
  if (!block) return;
  if (!from) from = {dsp: v.dsp, id: v.id, key: v.key, value: get(block, v.key)};
  put(block, v.key, v.value);
  if (v.phase !== 'single' && v.phase !== 'end') return;
  done.push({...from, to: v.value}); undone = []; from = null; undoAt++;
}
const tray = {tray: [], text: '', said: 'Pick a tone.', busy: false, trial: null, current: null, free_slots: [], bound: false, choices: [], target: null, ask: false,
              none: false, preview: false, tone: null, storeBuild: true, replace: [], can_retry: false, full: {}, keptVersions: []};
const answers = {
  tool: () => {
    if (!callback) return;
    post('workbench', {type: 'session', kind: 'tone', data: tray});
    say({type: 'tone', do: 'open', url: 'https://www.tone3000.com/start', callback});
  },
  select: v => { if (blockAt(v)) preset.selected = {dsp: v.dsp, id: v.id}; },
  set,
  undo: () => { const step = done.pop(); if (step) { put(blockAt(step), step.key, step.value); undone.push(step); undoAt--; } },
  redo: () => { const step = undone.pop(); if (step) { put(blockAt(step), step.key, step.to); done.push(step); undoAt++; } },
  endSetting: v => { ends[v.key] = v.value; },
  tempoSelect: v => { tempoSelect = v; },
  snapshot: v => { preset.snapshot = v; },
  preset: v => load(v === 'next' ? (number + 1) % 128 : v === 'previous' ? (number + 127) % 128 : typeof v === 'number' ? v : v.number),
  presetName: v => { pending = v.name; },
  menu: v => { if (v === 'focus') say({type: 'show', page: 'focus'}); },
  exit: () => say({type: 'show', page: 'workbench'}),
  places,
  numberBy: v => { numbering = v; show(); },                                 // (a test's: as the Preferences would)
  holdCopies: v => { const now = held || []; held = v ? [] : null; for (const tell of now) tell(); },     // (a test's: copies are answered once it says so)
  files: v => say({type: 'files', ...v}),      // (a test's: a file job runs, a restore was stopped)
  die: () => process.exit(1),                  // (a test's: the host is gone)
  chosen: v => { if (v.kind === 'exportStored') post('workbench', {type: 'notice', text: 'Exported.'}); if (v.kind.startsWith('drag')) dragFiles(v); },
  preferences,
};

// The files of a drag out of the window, made up: the file asked for, or in a folder one for each.
function dragFiles({kind, id, paths: [target], places, slots, picked}) {
  if (/\.(hlx|fav)$/.test(target)) fs.writeFileSync(target, 'made');
  else for (const each of places || slots || picked) {
    const file = {dragPreset: () => `${each.number}.hlx`, dragIr: () => `${each}.wav`, dragFav: () => `${each[0]}.fav`}[kind]();
    fs.writeFileSync(require('node:path').join(target, file), 'made');
  }
  say({type: 'dragMade', id});
}

// The Preferences window: what is set comes back, what is to be forgotten is not.
const FRESH = {layout: 'workbench', drawerWidth: 328, drawerWidths: [300, 640], scenePin: true, numbering: 'number', blockNames: true, irChannel: 'left',
               gear: {chosen: 'helix-3d', missing: ['real-plain'], note: ''}, levels: {metric: 'lufs', target: 'preset:5', custom: null, snapshots: 'all'},
               art: {models: {path: null, there: false}, captures: {path: 'C:/gone', there: false}, scenes: {path: null, there: false}}, linkBridge: false,
               developerFile: {path: null, there: false, used: 'C:/found.live.json'}, tools: {path: null, there: false, used: null},
               fetched: [['hx-unbound-floor', 6], ['helix-lt-nam', 1]].map(([name, size]) => ({name, size, from: '', path: null, removable: false, older: false, getting: ''})), floorPage: true,
               toneKey: {from: 'unbound', own: false}};
let mine = structuredClone(FRESH);
function preferences(v) {
  if (v.what === 'close') return;
  let note = v.name === 'forget' && v.value !== 'toneKey' ? 'Not this one.' : '';
  if (v.what === 'tools') {                                  // (a download that goes on until it is stopped)
    const tool = mine.fetched.find(each => each.name === v.name), going = v.do === 'get' ? 'Downloading: 0 of about 6 MB' : '';
    if (v.do === 'remove') Object.assign(tool, {from: '', removable: false});
    else for (const each of mine.fetched) each.getting = each === tool ? going : '';
    say({type: 'fetching', text: going});
  }
  if (v.what === 'defaults') mine = structuredClone(FRESH);
  if (v.what === 'set') {
    if (v.name === 'gear') mine.gear.chosen = v.value;
    else if (v.name === 'levels') Object.assign(mine.levels, v.value);
    else if (v.name === 'toneKey') { if (v.value.startsWith('t3k_pub_')) mine.toneKey = {from: 'own', own: true}; else note = 'Not a key.'; }
    else if (v.name === 'forget' && v.value === 'toneKey') mine.toneKey = {from: '', own: false};
    else mine[v.name === 'presetNumbering' ? 'numbering' : v.name] = v.value;
  }
  say({type: 'preferences', preferences: mine, note});
}

let held = null;
// The preset list and Save As: the questions and their end, without any effect.
function places(v) {
  const answer = message => post('workbench', {type: 'places', ...message});
  if (v.what === 'names') answer({what: 'names', setlist: v.setlist, names: state().presets});
  else if (v.what === 'go') answer({what: 'done', ok: v.ticket === 'made-up', text: v.ticket === 'made-up' ? '' : 'Not asked.'});
  else if (v.what === 'copy') { if (held) held.push(() => answer({what: 'copied', from: v.from})); else answer({what: 'copied', from: v.from}); }
  else if (v.name === 'refused') answer({what: 'no', text: 'Not this name.'});
  else if (v.what !== 'cancel') answer({what: 'ask', ticket: 'made-up', title: `Really ${v.what}?`, lines: ['One line', 'Another'], button: 'Do it'});
}

function ready(page) {
  open.add(page);
  post(page, {type: 'catalog', catalog});
  post(page, {type: 'look', look});
  post(page, {type: 'state', state: state()});
  post(page, {type: 'dsp', dsp: [30, 15].map(used => ({load: used + 15, used, budget: 75, level: 'green'}))});
  if (page !== 'workbench') return;
  post(page, {type: 'options', options: {level: false, menuRow: false, menuBar: false, classic: false, layout: 'workbench', firmwareNotice: null, realNames: false,
                                         namesFromFloor: false, namesNote: null, floorSettings: null, drawerWidth: 328, scenePin: false}});
  post(page, {type: 'pins', pins: []});
  post(page, {type: 'prefs', prefs: {levels: {metric: 'lufs', target: 'middle', custom: null, snapshots: 'all', signal: '', offsets: {}}, unsaved: null}});
}

readline.createInterface({input: process.stdin}).on('line', line => {
  if (process.env.HXU_STUB_LOG) fs.appendFileSync(process.env.HXU_STUB_LOG, line + '\n');
  const message = JSON.parse(line);
  if (message.type === 'ready') ready(message.page);
  else if (message.type === 'action' && Object.hasOwn(answers, message.name)) { answers[message.name](message.value); show(); }
}).on('close', () => {
  if (process.env.HXU_STUB_LAST) {
    number = 1;
    show();
    post('workbench', {type: 'places', what: 'no', text: 'Too late.'});
    say({type: 'problem', text: 'The Floor is not there.'});
    say({type: 'show', page: 'focus'});
  }
  process.stdout.write('', () => process.exit(0));
});
