'use strict';
// What Focus Mode's page (focus_view.html) and the Workbench's (workbench.html) both do with a block's controls: show a
// value as HX Edit shows it, and turn a knob or flip a switch as HX Edit's own sliders write it. Loaded by each page
// before its own script; it uses that page's `catalog`, `state` and `ask` (the page's top-level names).

// ---- keys in words: written as Windows has them; on a Mac Command is what Ctrl is elsewhere (window.hxuMac: a host that says so) ----
const onMac = () => typeof window !== 'undefined' && (!!window.hxuMac || /Mac/.test((window.navigator || {}).platform));
const keyWords = words => words && onMac() ? words.replace(/\bCtrl\b/g, 'Cmd') : words;

// ---- a preset's number (from 0) as the lists show it: 000 to 127, or with state.numbering "bank" 01A to 32D ----
const presetNumber = (n, how) => how === 'bank' ? String(Math.floor(n / 4) + 1).padStart(2, '0') + 'ABCD'[n % 4] : String(n).padStart(3, '0');

// ---- values as HX Edit shows them (the rules are its own HelixControls.json, in the catalog) ----
function printf(format, x) {
  return String(format).replace(/%(\+?)(?:\.(\d+))?([fd%])/g, (_, plus, digits, type) => {
    if (type === '%') return '%';
    let text = type === 'd' ? String(Math.round(x)) : x.toFixed(digits ? +digits : 0);
    if (parseFloat(text) === 0) text = text.replace('-', '');
    return plus && parseFloat(text) >= 0 ? '+' + text : text;
  });
}
function positions(p) {
  const rules = catalog.controls[p.display] || {};
  return rules.isDiscrete && Array.isArray(rules.format) ? rules.format : null;
}
function shown(p, v) {
  const rules = catalog.controls[p.display] || {};
  if (v === undefined || v === null) return '';
  if (p.format) return printf(p.format, v);                // (a control that is not HX Edit's: the metronome's, metronome.js)
  // (a slot of the IR store, named by the page where it knows the name: the Workbench's IRs, slotLabel)
  if (p.id === 'Index' && typeof slotLabel === 'function') { const label = slotLabel(v); if (label) return label; }
  const names = positions(p);
  if (typeof v === 'boolean') return (names && names.length === 2 ? names : ['Off', 'On'])[v ? 1 : 0];
  if (names) return names[Math.round(v) - (typeof p.min === 'number' ? p.min : 0)] ?? String(v);
  const d = rules.minimumValue !== undefined && p.max > p.min
    ? rules.minimumValue + (v - p.min) / (p.max - p.min) * (rules.maximumValue - rules.minimumValue)
    : v * (rules.dspToDisplayScale || 1);
  let format = rules.formatUnits || rules.format || '%.1f', scale = 1;
  if (Array.isArray(rules.format)) {
    const range = rules.format.find(r => d >= r.lowerBound && d < r.upperBound) || rules.format[rules.format.length - 1];
    format = range.formatUnits || range.format; scale = range.unitsMultiplier || 1;
  }
  return printf(format, d * scale);
}
const wide = p => typeof p.min === 'number' && p.min > 0 && p.max / p.min >= 50;     // times and frequencies turn evenly by ratio
function turn(p, v) {                                                               // 0..1 position of the control
  if (typeof v !== 'number' || !(p.max > p.min)) return 0;
  const t = wide(p) && v > 0 ? Math.log(v / p.min) / Math.log(p.max / p.min) : (v - p.min) / (p.max - p.min);
  return Math.min(1, Math.max(0, t));
}

// ---- turning things: what the hand sets shows at once, and goes to HX Edit ----------------------------
// A drag is one "begin", its "move"s and one "end": HX Edit keeps that as a single step of its undo.
const held = new Map();                                   // value name -> {value, until}: shown until HX Edit has caught up
// ms: how long it is shown; 0: until the hand lets go. When its time is up the page draws its controls again (its
// heldOver): what stands there is then what the state says, whatever happened meanwhile.
function hold(key, value, ms) {
  const mine = {value, until: ms ? Date.now() + ms : 0};
  held.set(key, mine);
  if (ms) setTimeout(() => {
    if (held.get(key) === mine) held.delete(key);
    if (typeof heldOver === 'function') heldOver();
  }, ms);
}
const ownValues = new Map();                              // value name -> value, of controls that are no block's (metronome.js)
function valueOf(key) {
  const mine = held.get(key);
  if (mine && (mine.until === 0 || Date.now() < mine.until)) return mine.value;
  if (ownValues.has(key)) return ownValues.get(key);
  return state.values[key];
}
// Ctrl+Z and Ctrl+Y are a text field's own while the last thing done was typing in it; else a search field leaves them to
// the preset, and in a box just opened they do nothing (the browser would take back what was typed in another field).
let typedInto = null;
const ownsUndo = at => /^(INPUT|TEXTAREA)$/.test(at.tagName) && !['range', 'checkbox', 'radio'].includes(at.type) && (at.type !== 'search' || at === typedInto);
if (typeof addEventListener === 'function') {
  addEventListener('input', e => { typedInto = e.target; }, true);
  addEventListener('focusin', () => { typedInto = null; });
  addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && ['z', 'y'].includes(String(e.key).toLowerCase()) && ownsUndo(e.target) && e.target !== typedInto) e.preventDefault();
  }, true);
}
function setValue(block, key, value, phase) {
  typedInto = null;
  hold(key, value, phase === 'begin' || phase === 'move' ? 0 : 600);
  if (block.own) { block.own(key, value, phase); return; }   // (no block of HX Edit's: it sends its own request)
  ask('set', {dsp: block.dsp, id: block.id, key, value, phase});
}
const clamp = x => Math.min(1, Math.max(0, x));
function synced(p) { return !!(p.sync && valueOf(p.sync.switch) === true); }
const notes = () => (catalog.controls.sync_note || {}).format || [];
function text(p) {
  if (synced(p)) {
    const note = valueOf(p.sync.note);
    return typeof note === 'number' ? notes()[Math.round(note) - (p.sync.min || 0)] || '' : '';
  }
  return shown(p, valueOf(p.id));
}
// What a dial turns right now: its own value, or the note when it follows the tempo. Whole steps for a list
// of positions, a note or a whole-number value.
function turning(p) {
  if (synced(p)) return {key: p.sync.note, min: p.sync.min, max: p.sync.min + notes().length - 1, whole: true};
  return {key: p.id, min: p.min, max: p.max, whole: p.kind === 'steps' || p.whole === true};
}
function position(p) {
  const t = turning(p), v = valueOf(t.key);
  if (typeof v !== 'number') return 0;
  return t.whole ? clamp((v - t.min) / Math.max(1, t.max - t.min)) : turn(p, v);
}
// The control's own value at a position 0..1 of its travel, whatever its tempo switch says: the inverse of turn().
// (A value kept for another snapshot, and a controller's range end, are the control's own value, never a note.)
function ownValueAt(p, x) {
  x = clamp(x);
  if (p.kind === 'steps' || p.whole === true) return p.min + Math.round(x * (p.max - p.min));
  return wide(p) ? p.min * Math.pow(p.max / p.min, x) : p.min + x * (p.max - p.min);
}
// What the dial sets at a position: the note while it follows the tempo, else the control's own value
function valueAt(p, x) {
  if (!synced(p)) return ownValueAt(p, x);
  const t = turning(p);
  return t.min + Math.round(clamp(x) * (t.max - t.min));
}
// ---- a value typed: a click on the shown value, or Enter on its control, opens a box there ---------------------------
// Whether a control's value is a number to type: not a switch, a list of positions, a note or a slot with a name.
const typable = p => typeof p.min === 'number' && typeof p.max === 'number' && p.kind !== 'switch' && !positions(p) && p.id !== 'Index' && !synced(p);
// The formats of a control, each {format, multiplier, low, high} of the display's own numbers (one without ranges: a single one)
function formatsOf(p) {
  const rules = catalog.controls[p.display] || {};
  if (p.format || !Array.isArray(rules.format)) return [{format: p.format || rules.formatUnits || rules.format || '%.1f', multiplier: 1, low: -Infinity, high: Infinity}];
  return rules.format.map(r => ({format: r.formatUnits || r.format, multiplier: r.unitsMultiplier || 1, low: r.lowerBound, high: r.upperBound}));
}
// The value that the typed words mean, or null: a number with or without the words shown beside it ("1.2 kHz", "Left 30",
// "Off"). A number alone has the unit shown now; -30 is to the left where the control counts from a middle.
function typedValue(p, words, now) {
  const rules = catalog.controls[p.display] || {}, scaled = !p.format && rules.minimumValue !== undefined && p.max > p.min;
  const scale = p.format ? 1 : rules.dspToDisplayScale || 1, whole = p.whole === true || p.kind === 'steps';
  const toShown = v => scaled ? rules.minimumValue + (v - p.min) / (p.max - p.min) * (rules.maximumValue - rules.minimumValue) : v * scale;
  const toOwn = d => scaled ? p.min + (d - rules.minimumValue) / (rules.maximumValue - rules.minimumValue) * (p.max - p.min) : d / scale;
  const plain = s => String(s).toLowerCase().replace(/%%/g, '%').replace(/%\+?(\.\d+)?[fd]/g, ' ').replace(/[+-]?\d+([.,]\d+)?|\s/g, '');
  const said = String(words).trim().toLowerCase().replace(/\u2212/g, '-'), number = /[+-]?(\d+([.,]\d*)?|[.,]\d+)/.exec(said), formats = formatsOf(p);
  const held = v => Math.min(p.max, Math.max(p.min, whole ? Math.round(v) : v));
  if (!said) return null;
  // (a word for an end or the middle, as "Off" or "Center": the value there)
  const named = formats.find(f => !/%\+?(\.\d+)?[fd]/.test(f.format) && f.format.toLowerCase() === said);
  if (named) { const v = held(toOwn((named.low + named.high) / 2)); return shown(p, v).toLowerCase() === said ? v : null; }
  if (!number) return null;
  const rest = said.replace(number[0], ' '), unit = plain(rest), here = toShown(now), x = Number(number[0].replace(',', '.'));
  if (!unit && rest.trim()) return null;
  const numbers = formats.filter(f => /%\+?(\.\d+)?[fd]/.test(f.format));
  const found = unit ? numbers.find(f => plain(f.format) === unit) || numbers.find(f => plain(f.format).startsWith(unit))
                     : numbers.find(f => here >= f.low && here < f.high && f.multiplier > 0) || {multiplier: 1};
  if (!found) return null;
  const v = toOwn(x / found.multiplier), end = held(v);
  // (an end as it is shown may be rounded past the control's own)
  return Math.abs(v - end) <= (whole ? .5 : 1e-9) || Number.parseFloat(shown(p, end).replace(/[^\d.+-]/g, '')) === x ? end : null;
}
const showText = (node, words) => { if (!node.querySelector || !node.querySelector('input')) node.textContent = words; };     // (a box open in it stays)
function typeValue(node, p, block, redraw) {
  if (!typable(p) || node.querySelector('input')) return;
  const box = document.createElement('input'), was = text(p), place = () => JSON.stringify([state.loads, state.preset]), seen = place(), before = document.activeElement;
  box.value = was; box.maxLength = 16; box.spellcheck = false; box.setAttribute('aria-label', p.name);
  box.style.cssText = 'width:100%;height:100%;min-width:0;box-sizing:border-box;margin:0;padding:0 2px;border:0;outline:1px solid currentColor;border-radius:3px;' +
    'background:#0e1014;color:inherit;font:inherit;text-align:center;user-select:text';
  const done = keep => {
    if (!box.onblur) return;
    box.onblur = null;
    const words = box.value.trim(), value = keep && words !== was && seen === place() && typable(p) ? typedValue(p, words, valueOf(p.id)) : undefined;
    box.remove();
    if (typeof value === 'number') setValue(block, p.id, value, 'single');
    else if (value === null) toast(p.name + ' goes from ' + shown(p, p.min) + ' to ' + shown(p, p.max) + '.');
    redraw();
    if (keep && before && before.isConnected) before.focus();
  };
  box.onkeydown = e => {
    e.stopPropagation();
    if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); done(e.key === 'Enter'); }
  };
  box.onblur = () => done(false);
  box.onclick = box.onpointerdown = box.ondblclick = e => e.stopPropagation();
  node.replaceChildren(box); box.focus(); box.select();
}
function wireControl(el, p, block, redraw) {
  // A control of the page changes the block as HX Edit's sliders do: the '.lever' (a switch) flips with a click, the
  // '.dial' turns with a vertical drag, the wheel or the arrow keys, and goes back to its default with a double-click;
  // a '.sync' button makes a time follow the tempo; a click on the '.val' types a value. redraw(): the page shows what was set.
  // A '.track' (the Workbench's Classic+ sliders) is the same control laid flat: the point pressed or dragged to along
  // it is the position, with the same begin / move / end steps, wheel, keys and double-click.
  const lever = el.querySelector('.lever'), dial = el.querySelector('.dial, .track'), sync = el.querySelector('.sync');
  const across = !!dial && dial.classList.contains('track');
  const along = e => { const r = dial.getBoundingClientRect(); return (e.clientX - r.left) / Math.max(1, r.width); };
  if (sync) sync.onclick = () => { setValue(block, p.sync.switch, !synced(p), 'single'); redraw(); };
  if (lever) {
    lever.onclick = () => {
      const now = valueOf(p.id);
      setValue(block, p.id, typeof now === 'number' ? (now === p.max ? p.min : p.max) : now !== true, 'single');
      redraw();
    };
    return;
  }
  const words = el.querySelector('.val');
  if (words && typable({...p, sync: null})) {
    words.style.cursor = 'text'; words.title = 'Click to type a value';
    words.onclick = () => typeValue(words, p, block, redraw);
  }
  let from = null, last = null, waiting = false, nudging = null, begunFor = '';
  const place = () => JSON.stringify([state.loads, state.preset && [state.preset.setlist, state.preset.number]]);
  const push = (value, phase) => {
    const key = turning(p).key, ours = phase !== 'end' || held.has(key);
    last = value; setValue(block, key, value, phase);
    if (!ours) held.delete(key);                          // (another block stands there meanwhile: its value is its own)
    redraw();
  };
  // (what was begun for one preset does nothing to the next: it is let go without a change)
  const overtaken = () => {
    if (begunFor === place()) return false;
    from = null; el.classList.remove('live'); held.delete(turning(p).key); redraw();
    return true;
  };
  // (a dial drawn anew while it is held hears no pointerup of its own: the page's ends the drag)
  const letGo = () => {
    for (const name of ['pointerup', 'pointercancel']) removeEventListener(name, letGo);
    dial.onpointerup();
  };
  // A press alone changes nothing (and a double-click is two of them): the drag begins with its first change.
  dial.onpointerdown = e => {
    if (e.button !== 0) return;
    try { dial.setPointerCapture(e.pointerId); } catch (_) { /* a pointer that is already gone */ }
    if (typeof addEventListener === 'function') for (const name of ['pointerup', 'pointercancel']) addEventListener(name, letGo);
    begunFor = place(); from = {y: e.clientY, x: position(p), moved: false}; last = valueAt(p, from.x); el.classList.add('live');
    if (across) dial.onpointermove(e);                    // (a press on the track goes there: a change of its own)
  };
  dial.onpointermove = e => {
    if (!from || overtaken()) return;
    const value = valueAt(p, across ? along(e) : from.x + (from.y - e.clientY) / (e.shiftKey ? 900 : 190));
    if (value === last) return;
    if (!from.moved) { from.moved = true; setValue(block, turning(p).key, last, 'begin'); }
    last = value; hold(turning(p).key, value, 0); redraw();
    if (waiting) return;                                  // one message a frame is plenty
    waiting = true;
    requestAnimationFrame(() => { waiting = false; if (from && !overtaken()) setValue(block, turning(p).key, last, 'move'); });
  };
  dial.onpointerup = dial.onpointercancel = () => {
    if (!from || overtaken()) return;
    const moved = from.moved;
    from = null; el.classList.remove('live');
    if (moved) push(last, 'end');
  };
  // The wheel and the arrow keys: a run of small steps is one drag for HX Edit's undo.
  const nudge = (direction, fine) => {
    const t = turning(p), step = t.whole ? 1 / Math.max(1, t.max - t.min) : fine ? .002 : .01;
    const value = valueAt(p, position(p) + direction * step);
    if (nudging === null) { begunFor = place(); push(valueAt(p, position(p)), 'begin'); } else clearTimeout(nudging);
    push(value, 'move');
    nudging = setTimeout(() => { nudging = null; if (!overtaken()) push(last, 'end'); }, 350);
  };
  // (not a slider's track: in a list of them the wheel scrolls the list, a change by a passing wheel would be unasked)
  if (!across) dial.onwheel = e => { e.preventDefault(); if (!from) nudge(e.deltaY < 0 ? 1 : -1, e.shiftKey); };
  dial.onkeydown = e => {
    if (e.key === 'Enter' && !e.repeat && words && typable(p)) { e.preventDefault(); e.stopPropagation(); typeValue(words, p, block, redraw); return; }
    if (['ArrowUp', 'ArrowRight'].includes(e.key)) nudge(1, e.shiftKey);
    else if (['ArrowDown', 'ArrowLeft'].includes(e.key)) nudge(-1, e.shiftKey);
    else return;
    e.preventDefault();
  };
  dial.ondblclick = () => { if (!synced(p) && typeof p.default === 'number') push(p.default, 'single'); };
}
