'use strict';
// The metronome tile and its controls, for the Workbench's layouts and Focus Mode (docs/FLOOR-SETTINGS.md, "The metronome
// tile"): the loaded preset's own beats and accent, as floor_metronome.py reads them from the Floor ({type: "metronome"},
// Metronome.view; null: this Floor keeps none, no tile). A tile of ours, no block: no DSP, no place in the chain. Loaded
// after pane_controls.js, whose knobs and switches its controls are; clicks go back as "metronome" {epoch, to} and
// "metronomeView" {do}.
(() => {
  const LEAST = 2, MOST = 12, BEATS = 'metronome:beats', ACCENT = 'metronome:accent';
  const HOLD_MS = 12000;                                    // a value set here shows until the Floor has answered, at most this long
  const ICON = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M5.6 2h4.8l2.6 12H3z"/><path d="M3.8 10.5h8.4M8 10.5l4.6-6.6"/></svg>';
  const WORDS = {
    title: 'Metronome', beats: 'Beats', accent: 'Accent',
    preset: 'This preset', global: 'Global', reading: 'Reading…', use: 'Use the global settings', turnOn: 'Turn Per Preset on',
    turnOnTitle: 'Changes the Floor\'s Global Settings (Unbound: Metronome): every preset with its own beats and accent then uses them',
    own: 'These are this preset\'s own. Save keeps them.',
    shared: 'From the global settings. Change Beats or Accent to give this preset its own.',
    off: 'Per Preset is off on the Floor, so every preset uses the global settings.',
    waits: now => 'This preset has its own, ' + now + ', for when Per Preset is on.',
    newer: 'A newer version made this preset\'s own values. They can\'t be shown or changed here.',
    silent: 'The metronome itself is off on the Floor.',
    undo: 'Undo does not take back a change made here.',
    copies: 'Exports, copies and backups do not hold these values yet.',
    sending: 'Changing it on the Floor…',
    said: {floorChanged: 'It had changed on the Floor. Nothing was sent.', kept: 'The Floor kept its own value.', refused: 'The Floor refused the change.',
           unknown: 'Not known whether it changed. Reading it again.', notSent: 'Not changed: the Floor or HX Edit was busy. Try again.'},
    turning: {sending: 'Turning Per Preset on…', notSent: 'Per Preset was not turned on: the Floor or HX Edit was busy. Try again.',
              refused: 'The Floor refused to turn Per Preset on.', kept: 'The Floor kept Per Preset off.',
              floorChanged: 'Per Preset had changed on the Floor. Nothing was sent.', unknown: 'Not known whether Per Preset changed. Look at the Floor.'},
  };
  const code = (beats, accent) => 1 + 2 * (beats - LEAST) + (accent ? 1 : 0);
  const spoken = v => v ? v.beats + ' beats, accent ' + (v.accent ? 'on' : 'off') : '';
  // The tile: the beats in force, whether the first is accented, and whose they are
  function tileView(v) {
    if (!v) return null;
    const now = v.now, whose = v.source === 'preset' ? WORDS.preset : v.source === 'global' ? WORDS.global : WORDS.reading;
    return {beats: now ? String(now.beats) : '–', accent: !!(now && now.accent), whose, own: v.source === 'preset',
            title: 'Metronome: ' + (now ? spoken(now) + ' (' + (v.source === 'preset' ? 'this preset\'s own' : 'the global settings') + ')' : 'reading this preset\'s values')};
  }
  // The controls: whether they can be turned, the lines beside them, and the button
  function panelView(v) {
    if (!v) return null;
    const lines = [], locked = v.state !== 'read' || v.perPreset !== true;
    let button = null;
    if (v.state === 'reading') lines.push({words: WORDS.reading});
    if (v.state === 'newer') lines.push({words: WORDS.newer, warn: true});
    if (v.perPreset === false) {
      lines.push({words: WORDS.off, warn: true});
      if (v.own) lines.push({words: WORDS.waits(spoken(v.own))});
      button = {do: 'perPreset', label: WORDS.turnOn, title: WORDS.turnOnTitle, disabled: v.turning === 'sending' || v.turning === 'unknown'};
      if (WORDS.turning[v.turning]) lines.push({words: WORDS.turning[v.turning], warn: v.turning !== 'sending'});
    } else if (v.state === 'read' && v.source === 'preset') {
      lines.push({words: WORDS.own});
      button = {do: 'global', label: WORDS.use, title: 'Takes this preset\'s own beats and accent away', disabled: !!v.busy};
    } else if (v.state === 'read') lines.push({words: WORDS.shared});
    if (v.metronome === false) lines.push({words: WORDS.silent});
    if (v.busy) lines.push({words: WORDS.sending}); else if (WORDS.said[v.said]) lines.push({words: WORDS.said[v.said], warn: true});
    return {locked, lines, button, small: [WORDS.undo, WORDS.copies]};
  }
  function params(v) {
    const own = v && v.global;
    return [{id: BEATS, name: WORDS.beats, kind: 'knob', whole: true, min: LEAST, max: MOST, format: '%d', default: own ? own.beats : undefined},
            {id: ACCENT, name: WORDS.accent, kind: 'switch'}];
  }
  // One per page. send(name, value): the page's ask. changed(): the page draws the tile and the open controls again.
  function Controls(send, changed) {
    const api = {view: null, open: false, block: null};
    // The controls belong to the preset they were made for (the view's epoch; the page makes them again for another, key()):
    // a knob still held, or a key's last step, when the preset changes is never sent for the new one.
    const blockFor = epoch => ({dsp: -1, id: 'metronome', own: (key, value, phase) => set(epoch, key, value, phase)});
    api.block = blockFor(null);
    const now = () => ({beats: valueOf(BEATS), accent: valueOf(ACCENT)});
    function set(epoch, key, value, phase) {
      if (!api.view || api.view.epoch !== epoch) { held.delete(key); return; }
      if (phase !== 'single' && phase !== 'end') return;   // (the Floor gets a drag's end only)
      const v = api.view, want = now();
      if (!v || panelView(v).locked || typeof want.beats !== 'number') return;
      for (const [name, at] of [[BEATS, want.beats], [ACCENT, want.accent]]) held.set(name, {value: at, until: Date.now() + HOLD_MS});
      const to = code(want.beats, want.accent === true);
      // (a drag back to where it began: nothing to send. Turning a global value to itself is no change either)
      if (!v.busy && v.now && to === code(v.now.beats, v.now.accent)) { letGo(); return; }
      send('metronome', {epoch: v.epoch, to});
    }
    const letGo = () => { held.delete(BEATS); held.delete(ACCENT); };
    api.set = view => {
      const before = api.view;
      api.view = view && typeof view === 'object' ? view : null;
      const v = api.view;
      // (what the hand set stays while its change is on its way; a drag going on is not taken from the hand)
      const dragging = [BEATS, ACCENT].some(k => held.has(k) && held.get(k).until === 0);
      if (!v || !before || before.epoch !== v.epoch || (!v.busy && !dragging)) letGo();
      if (v && (!before || before.epoch !== v.epoch)) api.block = blockFor(v.epoch);
      ownValues.set(BEATS, v && v.now ? v.now.beats : undefined); ownValues.set(ACCENT, v && v.now ? v.now.accent : undefined);
      if (!v && api.open) api.open = false;
      changed();
    };
    api.toggle = open => {
      if (open === api.open || (open && !api.view)) return;
      api.open = open; letGo();
      send('metronomeView', {do: open ? 'open' : 'close'});
      changed();
    };
    api.press = (doing, epoch) => {
      if (doing === 'global' && api.view && api.view.epoch === epoch) { letGo(); send('metronome', {epoch, to: 0}); }
      else if (doing === 'perPreset') send('metronomeView', {do: 'perPreset'});
    };
    // The page got the focus: the Floor's values may have changed meanwhile
    api.focused = () => { if (api.view) send('metronomeView', {do: 'focus'}); };
    api.params = () => params(api.view);
    // The tile's button, made once by the page: filled here, hidden without a view
    api.fillTile = button => {
      const t = tileView(api.view);
      button.hidden = !t;
      if (!t) return;
      if (!button.firstChild) button.innerHTML = ICON + '<b class="num"></b><span class="acc"></span><small></small>';
      button.querySelector('b').textContent = t.beats;
      button.querySelector('.acc').textContent = t.accent ? '>' : '';
      button.querySelector('small').textContent = t.whose;
      button.title = t.title; button.setAttribute('aria-label', t.title);
      button.classList.toggle('own', t.own); button.classList.toggle('on', api.open);
      button.setAttribute('aria-pressed', api.open);
    };
    // The lines beside the knobs, with the one button: one node, filled again only when its words change, so an answer
    // from the Floor never takes a knob from the hand
    let notes = null, filled = '';
    api.notes = () => {
      const p = panelView(api.view), box = notes || (notes = document.createElement('div')), epoch = api.view && api.view.epoch, key = JSON.stringify([p, epoch]);
      box.className = 'metronotes';
      if (!p || key === filled) return box;
      const main = document.createElement('div'), small = document.createElement('div');
      filled = key; box.replaceChildren(main, small);
      const line = (to, words, cls) => { const n = document.createElement('p'); n.className = cls; n.textContent = words; to.append(n); };
      for (const l of p.lines) line(main, l.words, l.warn ? 'warn' : '');
      if (p.button) {
        const b = document.createElement('button');
        b.className = 'btn'; b.textContent = p.button.label; b.title = p.button.title; b.disabled = p.button.disabled;
        b.onclick = () => api.press(p.button.do, epoch);
        main.append(b);
      }
      for (const words of p.small) line(small, words, 'small');
      return box;
    };
    api.locked = () => { const p = panelView(api.view); return !p || p.locked; };
    // (what the knobs themselves are made from: they are made again only when this changes)
    api.key = () => JSON.stringify([api.locked(), api.view && api.view.global, api.view && api.view.epoch]);
    return api;
  }
  const out = {WORDS, ICON, code, tileView, panelView, params, Controls};
  if (typeof window !== 'undefined') window.Metronome = out;
  if (typeof module !== 'undefined' && module.exports) module.exports = out;
})();
