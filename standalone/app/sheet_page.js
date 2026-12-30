'use strict';
// sheet.html: Save As, and the preset list with copy, paste and rename. It only asks; the host reads the places, words the
// question and writes (CONTRACT.md 7). Nothing is written before the question's own button is pressed.
const $ = id => document.getElementById(id);
const COLUMNS = 4, PLACES = 128;
let kind = '', loaded = null, setlists = [], names = null;   // names: of the setlist shown; null while they are read
let opened = null;                                           // Save As: the place of the preset it was opened for
let picked = new Set(), at = 0, anchor = 0;                  // in the list: the places picked, the one the keys are on
// copied: the places as they were picked; what they held then is with the host, and that is pasted, whatever is there now
let copied = [], renaming = null, question = null, stage = '';   // stage: '' choosing, 'checking', 'asked', 'writing'

let copying = null, later = null;                            // the places whose copy the host still reads, and the paste asked for meanwhile

const send = message => window.sheet.send(JSON.stringify(message));
let byBank = false;                                          // the places as 01B, not as 001: the choice in the Preferences
const place = n => byBank ? String(Math.floor(n / 4) + 1).padStart(2, '0') + 'ABCD'[n % 4] : String(n).padStart(3, '0');
const shown = () => Number($('setlist').value);
const isLoaded = n => loaded.setlist === shown() && loaded.number === n;
const ordered = () => [...picked].sort((a, b) => a - b);
const note = (words, bad = false) => { $('note').textContent = words; $('note').className = bad ? 'bad' : ''; };

function open(message) {
  ({kind, at: loaded, setlists} = message);
  byBank = message.numbering === 'bank';
  opened = {setlist: loaded.setlist, number: loaded.number};
  $('setlist').replaceChildren(...setlists.map((name, n) => new Option(name, String(n))));
  $('setlist').value = String(loaded.setlist);
  $('form').className = kind === 'presets' ? 'wide' : '';
  $('title').textContent = kind === 'presets' ? 'Presets' : 'Save Preset As';
  $('grid').hidden = kind !== 'presets';
  $('placeLabel').hidden = kind === 'presets';
  $('cancel').textContent = kind === 'presets' ? 'Close' : 'Cancel';
  $('place').replaceChildren();                             // (draw() keeps the place chosen: not the one of the last time)
  at = anchor = loaded.number;
  picked = new Set([at]);
  $('name').value = loaded.name;
  renaming = null;
  if (kind === 'renameSetlist') { kind = 'presets'; renaming = 'setlist'; $('form').className = 'wide'; $('title').textContent = 'Presets'; $('grid').hidden = false; $('placeLabel').hidden = true; $('cancel').textContent = 'Close'; $('name').value = setlists[loaded.setlist]; }
  step('');
  note('');
  look();
  if (kind === 'saveAs' || renaming === 'setlist') { $('name').focus(); $('name').select(); } else $('grid').focus();
}

function look() {
  names = null;
  send({what: 'names', setlist: shown()});
  draw();
}

function step(to) {
  stage = to;
  if (to !== 'checking') copying = later = null;
  $('form').hidden = !kind || to === 'asked' || to === 'writing';
  $('question').hidden = to !== 'asked' && to !== 'writing';
  $('no').disabled = $('yes').disabled = to === 'writing';
  draw();
}

function draw() {
  const list = kind === 'presets', idle = stage === '' && !!names;
  for (const id of ['copy', 'paste', 'pasteBefore', 'pasteAfter', 'rename', 'selectAll', 'import', 'export', 'renameSetlist']) $(id).hidden = !list || renaming !== null;
  $('copy').disabled = !idle && !copying;
  $('selectAll').disabled = $('import').disabled = $('export').disabled = !idle;
  $('rename').disabled = !idle || picked.size !== 1;
  $('renameSetlist').disabled = !idle;
  $('paste').disabled = $('pasteBefore').disabled = $('pasteAfter').disabled = !idle || !copied.length;
  $('nameLabel').hidden = list && renaming === null;
  $('nameWord').textContent = renaming === null ? 'Name' : renaming === 'setlist' ? `New name of the setlist ${setlists[shown()]}` : `New name of ${place(renaming)}`;
  $('next').hidden = list && renaming === null;
  $('next').textContent = list ? 'Rename...' : 'Save...';
  $('next').disabled = !idle;
  $('setlist').disabled = stage !== '' || renaming !== null;
  if (!list) {
    const chosen = $('place').value || String(loaded ? loaded.number : 0);
    $('place').replaceChildren(...Array.from({length: PLACES}, (_, n) => new Option(names ? `${place(n)} ${names[n]}` : place(n), String(n))));
    $('place').value = chosen;
    return;
  }
  const grid = $('grid'), was = grid.scrollTop;
  grid.replaceChildren(...(names || []).map((name, n) => {
    const row = document.createElement('div'), number = document.createElement('span'), word = document.createElement('b');
    row.id = 'p' + n;
    row.role = 'option';
    row.ariaSelected = String(picked.has(n));
    row.dataset.place = n;
    row.classList.toggle('at', n === at);
    row.classList.toggle('loaded', isLoaded(n));
    number.textContent = place(n);
    word.textContent = row.title = name;
    row.append(number, word);
    if (stage === '' && renaming === null) row.append(grip(n));
    return row;
  }));
  grid.scrollTop = was;
  grid.setAttribute('aria-activedescendant', 'p' + at);
}

const REST = 250;                                            // ms the pointer stays on a grip before its file is asked for
let resting = 0;
// A row's grip, dragged into a folder: that preset as Export makes it, or those picked when it is one of them.
function grip(n) {
  const handle = document.createElement('i');
  const dragOut = how => {
    const places = picked.has(n) ? ordered() : [n];
    send({what: 'drag', do: how, name: names[places[0]], items: places.map(number => ({setlist: shown(), number}))});
  };
  handle.className = 'grip';
  handle.title = 'Drag to a folder';
  handle.draggable = true;
  handle.onpointerenter = () => { resting = setTimeout(() => dragOut('make'), REST); };   // (not for a pointer that only passes)
  handle.onpointerleave = () => clearTimeout(resting);
  handle.onpointerdown = () => { clearTimeout(resting); dragOut('make'); };
  handle.onclick = event => { event.stopPropagation(); dragOut('make'); };
  handle.ondragstart = event => { event.preventDefault(); dragOut('go'); };
  return handle;
}

// A place picked by mouse or key: alone, with Shift the row from the anchor, with Ctrl added or taken away.
function pick(n, {shift, ctrl}) {
  if (stage && !copying || !names || renaming !== null) return;
  later = null;
  at = n;
  if (shift) picked = new Set(Array.from({length: Math.abs(n - anchor) + 1}, (_, i) => Math.min(n, anchor) + i));
  else {
    anchor = n;
    if (!ctrl) picked = new Set([n]);
    else if (picked.has(n) && picked.size > 1) picked.delete(n);
    else picked.add(n);
  }
  draw();
  $('p' + n).scrollIntoView({block: 'nearest'});
}

// The copied presets before the first place picked, or behind the last one: those from there on move along.
function insert(after) {
  if (!copied.length) { note('Copy a preset first.'); return; }
  const places = ordered();
  check({what: 'insert', from: copied, at: {setlist: shown(), number: places[after ? places.length - 1 : 0]}, after});
}
// Dragging: the presets picked (or the one the drag starts on) go where the mark shows, in the order they have.
// A finger scrolls the list, and drags once it has rested on a preset for a moment.
const FINGER_REST = 300;
let drag = null;                                             // {from, x, y, rest: a finger's timer, 0 once it may move, on: null until it moved, else {place, after}}
function dragTo(event) {
  if (!drag) return;
  if (drag.rest) { if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 10) dragEnd(false); return; }     // (a swipe)
  if (!drag.on && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 6) return;
  const grid = $('grid'), box = grid.getBoundingClientRect();
  if (!drag.on) { if (!picked.has(drag.from)) pick(drag.from, {}); grid.classList.add('dragging'); }
  if (event.clientY < box.top + 24) grid.scrollTop -= 14; else if (event.clientY > box.bottom - 24) grid.scrollTop += 14;
  const under = document.elementFromPoint(event.clientX, event.clientY), row = under && under.closest('#grid [data-place]');
  for (const e of grid.querySelectorAll('.before, .after')) e.classList.remove('before', 'after');
  drag.on = {place: null};
  if (!row) return;
  const {left, width} = row.getBoundingClientRect(), after = event.clientX > left + width / 2;
  drag.on = {place: Number(row.dataset.place), after};
  row.classList.add(after ? 'after' : 'before');
}
function dragEnd(drop) {
  if (!drag) return;
  const {on, rest} = drag;
  clearTimeout(rest);
  for (const e of $('grid').querySelectorAll('.resting')) e.classList.remove('resting');
  drag = null;
  if (!on) return;                                         // (a plain click: the row has to stay for it)
  $('grid').classList.remove('dragging');
  draw();
  dragged = true;                                          // (the click that follows picks nothing)
  setTimeout(() => { dragged = false; }, 0);
  if (drop && on.place !== null)
    check({what: 'move', from: ordered().map(number => ({setlist: shown(), number})), at: {setlist: shown(), number: on.place}, after: on.after});
}
let dragged = false;
const acts = {
  copy() {
    const from = ordered().map(number => ({setlist: shown(), number}));
    later = null;
    if (JSON.stringify(from) === JSON.stringify(copying)) return;       // (it is being read)
    copied = [];
    copying = from;
    check({what: 'copy', from});
  },
  paste() {
    if (!copied.length) { note('Copy a preset first.'); return; }
    check({what: 'paste', from: copied, to: {setlist: shown(), number: ordered()[0]}});
  },
  pasteBefore() { insert(false); },
  pasteAfter() { insert(true); },
  rename() {
    if (picked.size !== 1) { note('Pick one preset to rename.'); return; }
    [renaming] = picked;
    $('name').value = names[renaming];
    draw();
    $('name').focus();
    $('name').select();
  },
  renameSetlist() {
    renaming = 'setlist';
    $('name').value = setlists[shown()];
    draw();
    $('name').focus();
    $('name').select();
  },
  selectAll() { picked = new Set(names.keys()); draw(); },
  // (the window's dialogs; what comes of it is `said`)
  import() { send({what: 'import', to: {setlist: shown(), number: ordered()[0]}}); },
  export() { const places = ordered(); send({what: 'export', name: names[places[0]], places: places.map(number => ({setlist: shown(), number}))}); },
};
const act = name => {
  if (copying && name === 'copy') acts.copy();                 // (the host ends the one it reads)
  else if (copying) later = name === 'paste' ? {setlist: shown(), number: ordered()[0]} : null;
  else if (stage === '' && names && renaming === null) acts[name]();
};

function check(message) {
  note('Reading the Floor\u2026');
  step('checking');
  send(message);
}

function next() {
  if (stage || !names || $('next').hidden) return;
  const name = $('name').value;
  if (kind === 'saveAs') check({what: 'saveAs', setlist: shown(), number: Number($('place').value), name, seen: opened});
  else if (renaming === 'setlist') check({what: 'renameSetlist', setlist: shown(), name});
  else check({what: 'rename', setlist: shown(), number: renaming, name});
}

function back() {
  if (stage === 'writing') return;
  if (stage) { send({what: 'cancel'}); question = null; note(''); step(''); focusForm(); }
  else if (renaming !== null) { renaming = null; draw(); $('grid').focus(); }
  else send({what: 'close'});
}
const focusForm = () => (kind === 'presets' && renaming === null ? $('grid') : $('name')).focus();

const takes = {
  open,
  closed() { kind = ''; question = null; step(''); },
  names(message) { if (kind && message.setlist === shown()) { const first = !names; names = message.names; draw(); if (first && kind === 'presets') $('p' + at).scrollIntoView({block: 'nearest'}); } },
  copied(message) {
    if (!kind || !copying || JSON.stringify(message.from) !== JSON.stringify(copying)) return;      // (one that was given up)
    copied = message.from;
    const to = later;
    step('');
    if (to) { check({what: 'paste', from: copied, to}); return; }
    note(`${copied.length === 1 ? '1 preset' : copied.length + ' presets'} copied. Pick the place where ${copied.length === 1 ? 'it goes' : 'the first one goes'}, then Paste.`);
    focusForm();
  },
  no(message) { if (message.again) copied = []; if (!kind || (stage !== 'checking' && names)) return; step(''); note(message.text, true); focusForm(); },
  ask(message) {
    if (stage !== 'checking') return;
    question = message;
    $('asked').textContent = message.title;
    $('lines').replaceChildren(...message.lines.map(line => Object.assign(document.createElement('li'), {textContent: line})));
    $('yes').textContent = message.button;
    step('asked');
    $('no').focus();                                    // (Enter alone never writes)
  },
  said(message) { if (kind === 'presets' && stage === '') { $('note').className = ''; sayWords($('note'), message.text, 0); } },
  // (only the mark: the picks, a copy that runs and a name being typed stay)
  loaded(message) {
    if (!kind) return;
    loaded = message.at;
    for (const row of $('grid').children) row.classList.toggle('loaded', isLoaded(Number(row.dataset.place)));
  },
  setlists(message) {
    const at = shown();
    setlists = message.setlists;
    $('setlist').replaceChildren(...setlists.map((name, n) => new Option(name, String(n))));
    $('setlist').value = String(at);
  },
  progress(message) { if (stage === 'writing' && message.of > 1) $('asked').textContent = `${message.done} of ${message.of} written\u2026`; },
  done(message) {
    if (stage !== 'writing') return;
    question = null;
    renaming = null;
    step('');
    if (message.ok && kind === 'saveAs') { send({what: 'close'}); return; }
    note(message.ok ? 'Done.' : message.text, !message.ok);
    focusForm();
  },
};
window.sheet.listen(text => { const message = JSON.parse(text); if (Object.hasOwn(takes, message.what)) takes[message.what](message); });

$('yes').onclick = () => { if (stage !== 'asked') return; const {ticket} = question; step('writing'); send({what: 'go', ticket}); };
$('no').onclick = $('cancel').onclick = back;
$('next').onclick = next;
$('setlist').onchange = () => { at = anchor = 0; picked = new Set([0]); look(); };
for (const name of Object.keys(acts)) $(name).onclick = () => act(name);
$('grid').onpointerdown = event => {
  const row = event.target.closest('[data-place]');
  if (!row || event.target.closest('.grip') || event.button !== 0 || event.shiftKey || event.ctrlKey || stage || !names || renaming !== null) return;
  drag = {from: Number(row.dataset.place), x: event.clientX, y: event.clientY, rest: 0, on: null};
  if (event.pointerType !== 'touch') return;
  row.addEventListener('touchmove', noScroll, {passive: false});
  drag.rest = setTimeout(() => { drag.rest = 0; row.classList.add('resting'); }, FINGER_REST);
};
// (no scroll begins under a drag. On the row as well: drawn anew meanwhile, it still gets the finger's moves, but the page does not)
const noScroll = event => { if (drag && !drag.rest) event.preventDefault(); };
addEventListener('touchmove', noScroll, {passive: false});
addEventListener('pointermove', dragTo);
addEventListener('pointerup', () => dragEnd(true));
addEventListener('pointercancel', () => dragEnd(false));
addEventListener('blur', () => dragEnd(false));
$('grid').onclick = event => {
  if (dragged) return;
  const row = event.target.closest('[data-place]');
  if (row) pick(Number(row.dataset.place), {shift: event.shiftKey, ctrl: event.ctrlKey});
};
// The buttons under the list as the menu of a right-click on a place, which is picked first unless it is among those picked
const MENU = [['copy', 'Ctrl+C'], ['paste', 'Ctrl+V'], ['pasteBefore'], ['pasteAfter'], null, ['rename', 'F2'], ['selectAll', 'Ctrl+A'], null, ['import', 'Ctrl+I'], ['export', 'Ctrl+E']];
$('grid').oncontextmenu = event => {
  if (drag && drag.on) { event.preventDefault(); return; }   // (a long press that drags already)
  if (drag && event.pointerType === 'touch') dragEnd(false);
  const row = event.target.closest('[data-place]');
  if (!row || stage || !names || renaming !== null) return;
  if (!picked.has(Number(row.dataset.place))) pick(Number(row.dataset.place), {});
  $('grid').focus();
  contextMenu(event, MENU.map(entry => entry && {label: $(entry[0]).textContent, key: window.sheet.mac && entry[1] ? entry[1].replace('Ctrl', 'Cmd') : entry[1], on: !$(entry[0]).disabled, do: () => act(entry[0])}));
};
const MOVES = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -COLUMNS, ArrowDown: COLUMNS, Home: -PLACES, End: PLACES};
const KEYS = {c: 'copy', v: 'paste', a: 'selectAll', r: 'rename', i: 'import', e: 'export'};
addEventListener('keydown', event => {
  if (!kind) return;
  if (event.key === 'Escape') { event.preventDefault(); if (drag && drag.on) dragEnd(false); else back(); return; }
  if (event.target === $('name')) { if (event.key === 'Enter') { event.preventDefault(); next(); } return; }
  if (event.target !== $('grid')) return;
  const name = event.key === 'F2' ? 'rename' : event.ctrlKey && !event.shiftKey && !event.altKey && KEYS[event.key.toLowerCase()];
  if (name) { event.preventDefault(); if (!event.repeat) act(name); }
  else if (Object.hasOwn(MOVES, event.key)) {
    event.preventDefault();
    const to = at + MOVES[event.key];
    pick(Math.abs(MOVES[event.key]) === PLACES ? Math.min(PLACES - 1, Math.max(0, to)) : to < 0 || to >= PLACES ? at : to, {shift: event.shiftKey, ctrl: false});
  }
});
