'use strict';
// prefs.html: the program's own choices. Each change is asked of the host at once; what it answers is what is shown (CONTRACT.md 10).
const $ = id => document.getElementById(id);
const send = message => window.sheet.send(JSON.stringify(message));
const set = (name, value) => send({what: 'set', name, value});
const make = (tag, more = {}, ...inside) => { const node = Object.assign(document.createElement(tag), more); node.append(...inside); return node; };

let view = null, noted = '', drawn = [];                     // noted: why something was refused; drawn: what puts the view's values into the controls

// ---- the controls: each gives its nodes, and adds to `drawn` how it is brought up to date
function select(choices, value, change) {
  const node = make('select');
  drawn.push(() => {
    const now = choices(view);
    node.replaceChildren(...now.map(([key, words]) => new Option(words, key)));
    node.value = value(view);
  });
  node.onchange = () => change(node.value);
  return [node];
}
function check(value, change) {
  const node = make('input', {type: 'checkbox'});
  node.onchange = () => change(node.checked);
  drawn.push(() => { node.checked = value(view); });
  return [node];
}
function number(range, value, change, unit, there = () => true) {
  const node = make('input', {type: 'number'}), words = make('span', {textContent: unit});
  let typing = false;
  node.oninput = () => { typing = true; };
  // (a number that is none, or past the ends: the one before comes back, or the nearest end)
  node.onchange = () => { typing = false; if (node.value === '' || !Number.isFinite(node.valueAsNumber)) show(); else change(Math.min(node.max, Math.max(node.min, node.valueAsNumber))); };
  drawn.push(() => {
    [node.min, node.max] = range(view);
    node.hidden = words.hidden = !there(view);
    if (!typing) node.value = value(view) ?? '';
  });
  return [node, words];
}
// A folder or a file: where it is, Choose, Forget. of(view): {path, there, used?}
function place(kind, id, of) {
  const path = make('span', {className: 'path'}), choose = make('button', {textContent: 'Choose...'}), forget = make('button', {textContent: 'Forget'});
  choose.onclick = () => send({what: 'pick', kind, id});
  forget.onclick = () => { choose.focus(); set('forget', id); };
  drawn.push(() => {
    const {path: chosen, there, used} = of(view);
    path.textContent = chosen ? chosen + (there ? '' : ' (not there now)') : used ? 'Found: ' + used : 'None chosen';
    path.title = chosen || used || '';
    path.classList.toggle('gone', !!chosen && !there);
    forget.disabled = !chosen;
  });
  return [path, choose, forget];
}
// TONE3000's key: what is typed goes to the host and is not shown again; the view says only where the key in use comes from.
const KEYS = {own: 'Saved in this program', unbound: 'Used from HX Edit Unbound', environment: `Set in ${/^Win/.test(navigator.platform) ? 'Windows' : 'the environment'} as T3K_PUBLISHABLE_KEY, which goes first`};
function key(of) {
  const from = make('span', {className: 'path'}), node = make('input', {type: 'text', placeholder: 't3k_pub_\u2026', autocomplete: 'off', spellcheck: false});
  const save = make('button', {textContent: 'Save'}), forget = make('button', {textContent: 'Forget'});
  let asked = false;
  const keep = () => { asked = true; set('toneKey', node.value); };
  node.oninput = () => { asked = false; save.disabled = !node.value.trim(); };
  node.onkeydown = event => { if (event.key === 'Enter' && node.value.trim()) { event.preventDefault(); event.stopPropagation(); if (!event.repeat) keep(); } };
  save.onclick = () => { node.focus(); keep(); };
  forget.onclick = () => { node.focus(); set('forget', 'toneKey'); };
  drawn.push(() => {
    if (asked && !noted) node.value = '';                    // (what was refused stays, to be put right)
    asked = false;
    save.disabled = !node.value.trim();
    from.textContent = from.title = KEYS[of(view).from] || 'None yet';
    forget.disabled = !of(view).own;
  });
  return [from, node, save, forget];
}
// Tools of another project: where they are from, Get or Stop, Remove. of(view): ToolDesk.view()'s entry of them
function fetched(of) {
  const where = make('span', {className: 'path'}), get = make('button'), remove = make('button', {textContent: 'Remove'});
  get.onclick = () => send({what: 'tools', do: of(view).getting ? 'stop' : 'get', name: of(view).name});
  remove.onclick = () => { get.focus(); send({what: 'tools', do: 'remove', name: of(view).name}); };
  drawn.push(() => {
    const now = of(view);
    where.textContent = now.getting || (now.from === 'fetched' ? 'Downloaded' : now.from === 'own' ? 'Found: ' + now.path : now.older ? 'An older version, not used' : 'Not on this PC');
    where.title = now.path || '';
    get.textContent = now.getting ? 'Cancel' : `Download (${now.size} MB)`;
    get.disabled = !now.getting && !!now.from;
    remove.disabled = !!now.getting || !now.removable;
  });
  return [where, get, remove];
}
function link(words, where, there = () => true) {
  const node = make('button', {textContent: words});
  node.onclick = () => send({what: 'go', where});
  drawn.push(() => { node.disabled = !there(view); });
  return [node];
}

// ---- what is in the window: [title, [[name, what it does, its controls, a note of the view's]]]
const three = n => String(n).padStart(3, '0'), bank = n => String(Math.floor(n / 4) + 1).padStart(2, '0') + 'ABCD'[n % 4];
const targets = now => {
  const at = /^preset:(\d+)$/.exec(now.levels.target), words = now.numbering === 'bank' ? bank : three;
  return [['middle', 'The middle of the scan'], ['custom', 'A level of your own'], ...(at ? [[at[0], 'As loud as preset ' + words(Number(at[1]))]] : [])];
};
const GEAR = [['helix-3d', 'Helix names, 3D pictures'], ['real-3d', 'Real names, 3D pictures'],
              ['real-named', 'Real names, real gear with logos'], ['real-plain', 'Real names, real gear without logos']];
const tool = (now, name) => now.fetched.find(each => each.name === name);
const contents = () => [
  ['Window', [
    ['Layout', 'How the Workbench is arranged. Focus Mode is the same from all of them.',
     select(() => [['workbench', 'Workbench'], ['classicplus', 'Classic+'], ['stage', 'Rig on stage']], now => now.layout, value => set('layout', value))],
    ['Captures drawer', 'Its width. A narrow window can hold it smaller.', number(now => now.drawerWidths, now => now.drawerWidth, value => set('drawerWidth', value), 'px')],
    ['One scene for the whole preset', 'In Rig on stage. Off: the scene follows the block you pick.', check(now => now.scenePin, value => set('scenePin', value))],
  ]],
  ['Names and numbers', [
    ['Show gear as', 'The names and pictures of amps and effects in this program.',
     select(now => GEAR.map(([key, words]) => [key, words + (now.gear.missing.includes(key) ? ' (pictures not on this PC)' : '')]), now => now.gear.chosen, value => set('gear', value)),
     now => [now.gear.note, now.gear.missing.includes(now.gear.chosen) ? 'Get these pictures in Floor look > Art packs. Until then the 3D ones are shown.' : ''].filter(Boolean).join(' ')],
    ['Preset numbers', 'In this program only. The Floor has a setting of its own.',
     select(() => [['number', '000 to 127'], ['bank', '01A to 32D']], now => now.numbering, value => set('presetNumbering', value))],
    ['Names under the blocks', 'In the Workbench. Off: a name shows only while the mouse is on its block.', check(now => now.blockNames, value => set('blockNames', value))],
  ]],
  ['IR files', [
    ['Stereo IR files', 'An IR on the Floor is mono. This part of a stereo file is imported.',
     select(() => [['left', 'Left channel'], ['right', 'Right channel'], ['both', 'Both, mixed']], now => now.irChannel, value => set('irChannel', value))],
  ]],
  ['Levels page', [
    ['Compare by', 'What a scan compares.', select(() => [['lufs', 'LUFS: how loud it sounds'], ['peak', 'Peak']], now => now.levels.metric, value => set('levels', {metric: value}))],
    ['Bring presets to', 'The level every preset is brought to.',
     [...select(targets, now => now.levels.target, value => set('levels', {target: value})),
      ...number(() => [-60, 0], now => now.levels.custom, value => set('levels', {target: 'custom', custom: value}), 'dB', now => now.levels.target === 'custom')]],
    ['Snapshots to scan', 'More snapshots take longer.', select(() => [['all', 'All in use'], ['4', '1 to 4'], ['1', '1 only']], now => now.levels.snapshots, value => set('levels', {snapshots: value}))],
  ]],
  ['Pictures of your own', [
    ...[['models', 'Large gear pictures'], ['captures', 'Large capture pictures'], ['scenes', 'Large scenes']].map(([id, words]) =>
      [words, 'For Focus Mode and Rig on stage. Changes at the next start.', place('prefFolder', id, now => now.art[id])]),
  ]],
  ['Sending looks and pictures to the Floor', [
    ['Send look changes at once', 'A look you change shows on the Floor right away, and is stored there when you save it. Works once Art packs has sent to the Floor from here.',
     check(now => now.linkBridge, value => set('linkBridge', value)), now => now.linkBridge && !tool(now, 'hx-unbound-floor').from ? 'Off for now: it needs the Floor tools, which are not on this PC (below).' : ''],
    ['Developer file', 'The .live.json file that came with your firmware.', place('prefFile', 'floorLiveJson', now => now.developerFile)],
    ['Your own Floor tools', 'A folder hx-unbound-floor of yours. It goes before the downloaded one.', place('prefFolder', 'floorTools', now => now.tools)],
  ]],
  ['Tools of other projects', [
    ...[['hx-unbound-floor', 'Floor tools', 'For sending looks and pictures, looks at once, and NAM Full. From the HX Unbound project on GitHub, under the GPL-3.'],
        ['helix-lt-nam', 'NAM converter', 'For NAM Lite, tones from TONE3000, other versions of a capture, and to know the captures in the IR slots. From the helix-lt-nam project on GitHub, under the GPL-3.'],
    ].map(([name, words, hint]) => [words, hint, fetched(now => tool(now, name))]),
  ]],
  ['TONE3000', [
    ['Publishable Key', 'Yours, from tone3000.com: Settings > API Keys. It starts with t3k_pub_. Never paste a Secret Key.', key(now => now.toneKey)],
  ]],
  ['Kept elsewhere', [
    ['Settings on the Floor', 'Global Settings and the Unbound settings have their own page.', link('Floor settings', 'settings', now => now.floorPage), now => now.floorPage ? '' : 'No Floor has been read yet.'],
    ['Art packs', 'Downloads pictures and sends them to the Floor.', link('Art packs', 'look')],
  ]],
];

let made = 0;
function item([name, hint, controls, note]) {
  const id = 'item' + made++, words = make('small', {className: 'warn', id: id + 'note'}), about = make('small', {textContent: hint, id: id + 'hint'});
  const label = make('label', {textContent: name, id});
  const node = controls.find(each => /^(SELECT|INPUT)$/.test(each.tagName));
  if (node) { node.id = id + 'control'; label.htmlFor = node.id; }
  for (const each of controls) if (/^(SELECT|INPUT|BUTTON)$/.test(each.tagName)) {
    if (each !== node) each.setAttribute('aria-label', name + ': ' + (each.textContent || 'your own number'));
    each.setAttribute('aria-describedby', id + 'hint ' + id + 'note');
  }
  drawn.push(() => { words.textContent = note ? note(view) : ''; words.hidden = !words.textContent; });
  return make('div', {className: 'item'}, make('div', {}, label, about, words), make('div', {className: 'put'}, ...controls));
}
function build() {
  $('rows').replaceChildren(...contents().map(([title, items]) => make('section', {}, make('h2', {textContent: title}), ...items.map(item))));
}
const show = () => { for (const put of drawn) put(); };

// ---- opening, asking, closing
const asking = on => { $('question').hidden = !on; $('window').hidden = on; (on ? $('no') : $('defaults')).focus(); };
const close = () => send({what: 'close'});
const takes = {
  open() { view = null; $('question').hidden = true; $('window').hidden = false; $('rows').hidden = true; $('defaults').disabled = true; $('note').textContent = 'One moment\u2026'; $('close').focus(); },
  closed() {
    $('window').hidden = $('question').hidden = true;
    for (const node of document.querySelectorAll('input[type=text]')) node.value = '';      // (a key that was typed and not saved)
  },
  view(message) {
    if (!drawn.length) build();
    const first = !view;
    view = message.view;
    noted = message.note || '';
    show();
    $('rows').hidden = $('defaults').disabled = false;
    if (first) $('rows').scrollTop = 0;
    $('note').textContent = noted;
  },
};
window.sheet.listen(text => { const message = JSON.parse(text); if (Object.hasOwn(takes, message.what)) takes[message.what](message); });
$('close').onclick = close;
$('defaults').onclick = () => asking(true);
$('no').onclick = () => asking(false);
$('yes').onclick = () => { send({what: 'defaults'}); asking(false); };
addEventListener('keydown', event => {
  const asked = !$('question').hidden;
  if (event.key === 'Escape') { event.preventDefault(); if (asked) asking(false); else { document.activeElement.blur(); close(); } }
  else if (event.key === 'Enter' && !event.repeat && !event.altKey && !asked && !/^(BUTTON|SELECT)$/.test(event.target.tagName)) {
    event.preventDefault();
    if (event.target.type === 'number') event.target.blur(); else close();      // (a number is taken first)
  }
});
