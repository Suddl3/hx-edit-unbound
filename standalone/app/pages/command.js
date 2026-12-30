'use strict';
// The command page: the Command Center of the loaded preset, the Floor's Global EQ, favourites and IR names, drawn from what the host sends
// (hxhost/area_command.py). It keeps no values of its own: a change is asked for, and shows when the host sends it back.
const webview = window.chrome && window.chrome.webview;
const send = (name, value = null) => { if (webview) webview.postMessage(JSON.stringify({name, value})); };
const command = (what, more = {}) => send('command', {what, source: picked, ...more});
const eq = EqView.make(value => send('geq', value), el);
const $ = id => document.getElementById(id);
const favs = FavView.make(send, el);

let data = null, geq = null, picked = 0, tab = 'command', askedEq = false, askedFav = false, noticeEnds = 0;

// An element; texts are always text, never markup.
function el(tag, props = {}, ...children) {
  const made = Object.assign(document.createElement(tag), props);
  made.append(...children);
  return made;
}
const GROUPS = [['instant', 'Instant'], ['switch', 'Footswitches'], ['exp', 'Expression pedals and Variax knobs']];
// A dot in a colour of the list's name: ours, the Floor's own colours are not known here.
const DOTS = {white: '#e8e8e8', red: '#ff3b30', 'dark orange': '#ff7a00', orange: '#ff9f0a', 'light orange': '#ffc04a', yellow: '#ffe14a',
              green: '#34d158', turquoise: '#40e0c8', blue: '#3b82f6', violet: '#8b5cf6', purple: '#8b5cf6', pink: '#ff6ec7'};
const dot = colour => DOTS[String(data.colors[colour] || '').toLowerCase()] || 'transparent';

function tile(source) {
  const made = el('button', {className: 'source' + (source.source === picked ? ' on' : '') + (source.type ? '' : ' none')},
                  el('b', {}, source.name), el('span', {}, source.typeName));
  made.dataset.source = source.source;
  if (source.switch) {
    const led = el('i', {className: 'led'});
    led.style.background = dot(source.switch.colour);
    made.firstChild.append(led);
    made.append(el('span', {}, source.switch.label));
  }
  made.onclick = () => { picked = source.source; draw(); };
  made.oncontextmenu = event => { made.onclick(); contextMenu(event, entriesOf(commandButtons(source))); };
  return made;
}
// A right-click menu of the buttons there are
const entriesOf = buttons => buttons.map(button => ({label: button.textContent, on: !button.disabled, do: () => button.click()}));

function field(name, control) { return el('label', {}, el('span', {}, name), control); }

// A value: picked by its name where the host sends names; else a number that is asked for on Enter or when it is left,
// if it is whole and in its range.
function valueBox(entry, source) {
  if (entry.names && entry.lo !== null) {
    const list = el('select', {}, ...entry.names.map((name, n) => el('option', {value: n}, name)));
    list.dataset.number = entry.number;
    list.value = entry.value;
    list.onchange = () => command('value', {number: entry.number, value: Number(list.value)});
    return list;
  }
  const box = el('input', {type: 'number', value: entry.value, disabled: entry.lo === null});
  box.dataset.number = entry.number;
  if (entry.lo !== null) { box.min = entry.lo; box.max = entry.hi; }
  box.onchange = () => {
    const asked = Number(box.value);
    if (box.value !== '' && Number.isInteger(asked) && asked >= entry.lo && asked <= entry.hi) command('value', {number: entry.number, value: asked});
    else box.value = entry.value;
  };
  return box;
}

// A hotkey's keys by where they are on the keyboard, in the order of the Floor's numbers from 1 (hxhost/commands.py, KEYS).
const KEY_CODES = [...[...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'].map(k => 'Key' + k), ...[...'1234567890'].map(k => 'Digit' + k),
  'Enter', 'Escape', 'Backspace', 'Tab', 'Space', 'Minus', 'Equal', 'BracketLeft', 'BracketRight', 'Backslash', 'IntlHash', 'Semicolon', 'Quote',
  'Backquote', 'Comma', 'Period', 'Slash', 'CapsLock', ...Array.from({length: 12}, (_, n) => 'F' + (n + 1)), 'PrintScreen', 'ScrollLock', 'Pause',
  'Insert', 'Home', 'PageUp', 'Delete', 'End', 'PageDown', 'ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'NumLock', 'NumpadDivide',
  'NumpadMultiply', 'NumpadSubtract', 'NumpadAdd', 'NumpadEnter', ...[...'1234567890'].map(k => 'Numpad' + k), 'NumpadDecimal', 'IntlBackslash',
  'ContextMenu', 'Power'];
// Around a redraw: the element that had the keys has them again, a field with what was typed in it.
const keyOf = node => node.id ? '#' + node.id : ['source', 'number'].filter(name => node.dataset[name]).map(name => `[data-${name}="${node.dataset[name]}"]`)[0];
function redraw(box, ...nodes) {
  const had = document.activeElement, key = box.contains(had) ? keyOf(had) : '';
  if (key) had.onchange = null;                         // (taken away is not left: what was typed for another preset is not asked for)
  box.replaceChildren(...nodes);
  const again = key && box.querySelector(key);
  if (again && !again.disabled) again.focus({preventScroll: true});
}
let typed = null;                                       // {source, preset}: a field of the inspector is being typed in, for that position
const typing = () => typed && typed.source === picked && typed.preset === data.preset && $('inspector').contains(document.activeElement);
$('inspector').addEventListener('input', event => { if (event.target.matches('input')) typed = {source: picked, preset: data.preset, late: false}; });
$('inspector').addEventListener('change', () => { typed = null; });
// (left as it was after all: what came meanwhile is drawn, once a click that left it is over)
$('inspector').addEventListener('focusout', () => { const late = typed && typed.late; typed = null; if (late) setTimeout(draw, 250); });

let learning = null;                                    // the position that waits for its keys
function learn(source) { learning = source; send('learning', source !== null); draw(); }

// The next key, with what is held (Shift 1, Alt 2, Ctrl 3, Windows 4), becomes the hotkey. A click on the button again: nothing does.
window.addEventListener('keydown', event => {
  if (learning === null) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const key = KEY_CODES.indexOf(event.code) + 1;
  if (!key || event.repeat) return;                     // (a modifier alone: more is to come)
  const modifiers = [[event.shiftKey, 1], [event.altKey, 2], [event.ctrlKey, 3], [event.metaKey, 4]].filter(([held]) => held).map(([, n]) => n).slice(0, 3);
  if (learning === picked) command('keys', {key, modifiers});
  learn(null);
}, true);
window.addEventListener('blur', () => { if (learning !== null) learn(null); });

function learnButton() {
  const waits = learning === picked;
  const button = el('button', {id: 'learn', className: waits ? 'on' : ''}, waits ? 'Press the keys now' : 'Learn');
  button.onclick = () => learn(waits ? null : picked);
  return field('Learn from a press', button);
}

function inspector() {
  const source = data.sources.find(s => s.source === picked);
  if (!source) return [];
  const types = data.types[source.group] || [];
  const type = el('select', {id: 'type'},
                  el('option', {value: 0}, 'None'), ...types.map(([id, name]) => el('option', {value: id}, name)));
  if (source.type && !types.some(([id]) => id === source.type)) type.append(el('option', {value: source.type}, source.typeName));
  type.value = source.type;
  type.onchange = () => command('type', {type: Number(type.value)});
  const out = [el('h2', {}, source.name), field('Command', type)];
  out.push(...source.values.map(entry => field(entry.name, valueBox(entry, source))));
  if (source.type === 12) out.push(learnButton());
  if (source.values.some(entry => entry.lo === null)) {
    out.push(el('p', {className: 'note'}, 'Greyed values: what the Floor accepts there is not known yet.'));
  }
  if (source.values.some(entry => entry.name === 'Channel')) out.push(el('p', {className: 'note'}, 'Channel 0 is the Floor\'s base channel.'));
  if (source.switch) {
    const label = el('input', {id: 'label', value: source.switch.label, maxLength: data.labelLongest, disabled: !source.canLabel, spellcheck: false});
    label.onchange = () => command('label', {text: label.value});
    const colour = el('select', {id: 'colour', disabled: !source.canColour}, ...data.colors.map((name, n) => el('option', {value: n}, name)));
    colour.value = source.switch.colour;
    colour.onchange = () => command('colour', {colour: Number(colour.value)});
    out.push(el('h2', {}, 'Footswitch'), field('Label', label), field('Colour', colour));
  }
  out.push(el('div', {className: 'buttons'}, ...commandButtons(source)));
  return out;
}

function commandButtons(source) {
  const button = (id, text, off, ask) => {
    const made = el('button', {id, disabled: off}, text);
    made.onclick = ask;
    return made;
  };
  return [button('cut', 'Cut', !source.type, () => command('cut')), button('copy', 'Copy', !source.type, () => command('copy')),
          button('paste', 'Paste', false, () => command('paste')), button('clear', 'Clear', !source.type, () => command('type', {type: 0}))];
}

// All 24 positions at once, each button one step of Undo (hxhost/area_command.py).
function wholeButtons(sources) {
  const none = !sources.some(source => source.type);
  const button = (id, text, off, title) => {
    const made = el('button', {id, disabled: off, title}, text);
    made.onclick = () => send('command', {what: id});
    return made;
  };
  return el('div', {className: 'buttons'},
    button('copyAll', 'Copy All', none, 'Copies all commands of this preset, with the footswitches\u2019 own labels and colours'),
    button('pasteAll', 'Paste All', !data.copiedAll, 'Puts the copied commands in place of all commands of this preset'),
    button('clearAll', 'Clear All', none, 'Takes all commands out of this preset'));
}

function drawEq() {
  if (!geq) { $('eqView').replaceChildren(el('p', {className: 'note'}, 'Reading\u2026')); return; }
  eq.update(geq);
  if (eq.element.parentNode !== $('eqView')) $('eqView').replaceChildren(eq.element);      // (kept: a slider may be held)
}

function draw() {
  $('title').textContent = {geq: 'Global EQ', favourites: 'Favourites and IRs'}[tab] || 'Command Center';
  $('tabFav').classList.toggle('on', tab === 'favourites');
  $('favView').hidden = tab !== 'favourites';
  $('tabCommand').classList.toggle('on', tab === 'command');
  $('tabGeq').classList.toggle('on', tab === 'geq');
  $('commandView').hidden = tab !== 'command';
  $('eqView').hidden = tab !== 'geq';
  $('preset').textContent = data && data.connected ? data.preset : 'Not connected';
  $('undo').hidden = $('redo').hidden = tab === 'geq';
  if (tab === 'geq') { drawEq(); return; }
  if (tab === 'favourites') {
    askFav();
    if (favs.element.parentNode !== $('favView')) { $('favView').replaceChildren(favs.element); favs.draw(); }
    return;
  }
  const sources = data && data.connected ? data.sources : [];
  redraw($('sources'), ...(sources.length ? [wholeButtons(sources)] : []), ...GROUPS.flatMap(([group, name]) => {
    const own = sources.filter(s => s.group === group);
    return own.length ? [el('h2', {}, name), el('div', {className: 'row'}, ...own.map(tile))] : [];
  }));
  if (sources.length && typing()) typed.late = true; else redraw($('inspector'), ...(sources.length ? inspector() : []));
}

function askEq() {
  if (data && data.connected && !askedEq) { askedEq = true; send('geq', {what: 'read'}); }
}

function askFav() {
  if (data && data.connected && !askedFav) { askedFav = true; send('fav', {what: 'read'}); }
}

function take(message) {
  if (message.type === 'command') {
    data = message.command;
    if (!data.connected) askedEq = askedFav = false;
    askEq();
  } else if (message.type === 'geq') geq = message.geq;
  else if (message.type === 'favourites') favs.update(message.favourites);
  else if (message.type === 'tab') { tab = message.tab; favs.cancel(); }
  else if (message.type === 'notice') {
    const stay = sayWords($('notice'), message.text);
    clearTimeout(noticeEnds);
    noticeEnds = setTimeout(() => { $('notice').textContent = ''; }, stay);
  } else return;
  draw();
}

$('tabCommand').onclick = () => { tab = 'command'; favs.cancel(); draw(); };
$('tabGeq').onclick = () => { tab = 'geq'; favs.cancel(); draw(); };
$('tabFav').onclick = () => { tab = 'favourites'; draw(); };
$('undo').onclick = () => send('undo');
$('redo').onclick = () => send('redo');
$('back').onclick = () => { favs.cancel(); send('exit'); };
document.addEventListener('keydown', event => {
  const key = event.key.toLowerCase(), typing = event.target.matches('input');
  const main = event.ctrlKey || window.hxuMac && event.metaKey;
  if (main && key === 's') {
    if (typing && event.target.onchange) { event.target.blur(); event.target.focus(); }      // (what is typed is saved too: it is asked for first)
    send('save');
  }
  else if (tab !== 'geq' && main && !typing && key === 'z') send(event.shiftKey ? 'redo' : 'undo');
  else if (tab !== 'geq' && main && !typing && key === 'y') send('redo');
  else if (event.key === 'Escape') { if (tab !== 'favourites' || !favs.cancel()) send('exit'); }
  else return;
  event.preventDefault();
});
document.addEventListener('visibilitychange', () => { if (document.hidden) favs.cancel(); });
if (webview) webview.addEventListener('message', event => take(event.data));
draw();
