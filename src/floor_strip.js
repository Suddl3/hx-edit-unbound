// "On your Floor": what the Floor has of the look chosen here, what is missing, and each fix one click away.
//
// One component for every Floor look: the Workbench's (its three layouts draw Floor look with the same drawLook), Focus
// Mode's Change look panel (focus_view.html), and the classic Floor look page (library_card.html, HX Edit's own screen:
// nam_library.render_library puts this file inline). The state comes from the launcher (floor_send.FloorActions.state:
// floor_state, the real-gear download, what it last said); the page hands each click back through send(do, more):
//   "refresh"  the state again          "send"     Send to Floor (asked here first: HX Edit closes, about 30 minutes)
//   "apply"    Apply now (HX Edit closes for a few seconds and opens again)
//   "artGet"   {variant: "named" | "plain"}: the real-gear pictures (246 MB)          "artStop"  stop that download
// HX Edit holds the Floor's only USB link, so nothing here reaches the Floor while it runs: Send and Apply now close it
// (the send window opens HX Edit Unbound again), and a waiting look goes on by itself when HX Edit Unbound closes or
// starts (the launcher's apply_floor_look).
(function (root) {
  'use strict';
  const STYLE = `
  .fstrip { display: grid; gap: 7px; padding: 10px 12px; border-radius: 10px; min-width: 0; font-size: 12.5px; line-height: 1.4;
            background: var(--fs-bg, rgb(255 255 255 / .04)); border: 1px solid var(--fs-line, rgb(255 255 255 / .12)); color: var(--ink, #eceef2); }
  .fstrip .fs-head { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
  .fstrip .fs-head b { font-weight: 600; }
  .fstrip .fs-state { color: var(--dim, #8d93a0); }
  .fstrip .fs-state.warn { color: #f0c94a; }
  .fstrip .fs-state.warn::before { content: ''; display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: #f0c94a; margin-right: 6px; vertical-align: 1px; }
  .fstrip .fs-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
  .fstrip .fs-row > span { flex: 1 1 200px; min-width: 0; color: var(--dim, #8d93a0); }
  .fstrip .fs-row.need > span { color: var(--ink, #eceef2); }
  .fstrip .fs-row.ask > span { color: var(--ink, #eceef2); }
  .fstrip .fs-detail { color: var(--dim, #8d93a0); }
  .fstrip .fs-said { color: var(--ink, #eceef2); }
  .fstrip .fs-btn { height: 26px; padding: 0 10px; border-radius: 7px; font: inherit; font-size: 12px; cursor: pointer; white-space: nowrap;
                    color: var(--ink, #eceef2); background: rgb(255 255 255 / .07); border: 1px solid rgb(255 255 255 / .16); }
  .fstrip .fs-btn:hover:not(:disabled) { border-color: rgb(255 255 255 / .4); }
  .fstrip .fs-btn:disabled { opacity: .45; cursor: default; }
  .fstrip .fs-btn.go { background: rgb(176 112 224 / .2); border-color: rgb(176 112 224 / .6); }
  .fstrip .fs-btn.apply { background: rgb(240 201 74 / .18); border-color: rgb(240 201 74 / .6); }
  .fstrip select { height: 26px; border-radius: 7px; font: inherit; font-size: 12px; padding: 0 6px;
                   color: var(--ink, #eceef2); background: var(--fs-field, #1c1f26); border: 1px solid rgb(255 255 255 / .16); }
  .fstrip .fs-bar { height: 5px; border-radius: 3px; background: rgb(0 0 0 / .5); overflow: hidden; }
  .fstrip .fs-bar i { display: block; height: 100%; background: #b070e0; }`;

  const DEV_FILE = /developer file/;

  // What the strip says and offers, from the launcher's state alone (no page): {state: [words, warn], needs: [{text,
  // fix: {do, label, confirm?, kind?, disabled?}}], detail, gear: {...}, art, said}. Every fix is one click (a send asks
  // once first).
  function floorNeeds(f) {
    if (!f) return {reading: true, state: ['Reading…', false], needs: [], detail: '', gear: null};
    const sent = f.sent || null, missing = Array.isArray(f.missing) ? f.missing : [], art = f.art || null;
    const running = !!(art && art.running), stale = Array.isArray(f.stale) ? f.stale : [];
    const tools = missing.filter(m => !DEV_FILE.test(m)), devOnly = missing.length > 0 && !tools.length;
    const sendable = !running && (f.ready || devOnly);       // (the send window asks for the developer file itself)
    const needs = [];
    let state = ['Up to date', false], detail = '';
    if (tools.length) needs.push({text: 'Needed first: ' + tools.join('; ') + '.'});
    if (devOnly) needs.push({text: 'Your firmware’s developer file (.live.json from the firmware builder) was not found. Send to Floor asks for it.'});
    if (f.error) needs.push({text: String(f.error)});
    const send = label => ({do: 'send', label, confirm: true, kind: 'go', disabled: !sendable});
    if (f.partial) {
      state = ['A send was stopped', true];
      needs.push({text: 'A send to the Floor was stopped part way. It goes on where it stopped.', fix: send('Resume sending…')});
    } else if (!sent) {
      state = ['Nothing sent from this PC yet', true];
      needs.push({text: 'The Floor has none of these pictures yet. Send to Floor puts every gear picture and background on it in one go (about 30 minutes); after that, a background change is a quick one.',
                  fix: send('Send to Floor…')});
    } else if (stale.length) {
      state = ['Pictures changed since the last send', true];
      needs.push({text: 'Not on the Floor yet: ' + stale.join('; ') + '. Send to Floor again puts them there (only what changed is new, but every picture is written).',
                  fix: send('Send again…')});
    }
    if (sent && f.pending) {
      if (!f.partial && !stale.length) state = ['A look change is waiting', true];
      needs.push({text: 'A background change is waiting. Apply now puts it on the Floor (HX Edit closes for a few seconds and opens again), or it goes on by itself when you close HX Edit Unbound.',
                  fix: {do: 'apply', label: 'Apply now', kind: 'apply', disabled: running || !f.ready}});
    }
    if (sent) {
      const when = String(sent.when || '').replace('T', ' ').slice(0, 16);
      detail = sent.pictures + ' ' + (sent.gear === 'real' ? 'real-gear and 3D' : '3D') + ' pictures and ' + sent.backgrounds +
        ' backgrounds on the Floor' + (when ? ', sent ' + when : '') + (sent.lookA ? ' (Look A)' : '') + '.';
    }
    const packs = (f.gear && f.gear.pack) || {}, have = Object.keys(packs).filter(k => packs[k]);
    const gear = {running, real: f.gear && f.gear.real || null, have,
                  missing: !have.length && !(f.gear && f.gear.real)};
    if (gear.missing && !running) {
      needs.push({text: 'The real-gear pictures are not on this PC, so the Floor shows 3D renders. Get them, then Send to Floor.', gear: true});
    }
    return {reading: false, state, needs, detail, gear, art, said: f.said && f.said.text || '', sent: !!sent,
            again: sent && !f.partial && !stale.length ? send('Send again…') : null};
  }

  // The strip itself: {el, set(state)}. send(do, more): the page's own way to the launcher. options.button: the page's
  // own button class (the Workbench's "btn sm"); options.onSend: called after a send or Apply now was asked.
  function FloorStrip(send, options) {
    options = options || {};
    const doc = root.document;
    if (doc && !doc.getElementById('fstrip-style')) {
      const style = doc.createElement('style'); style.id = 'fstrip-style'; style.textContent = STYLE;
      (doc.head || doc.documentElement).appendChild(style);
    }
    const make = (tag, cls, words) => { const n = doc.createElement(tag); if (cls) n.className = cls; if (words !== undefined) n.textContent = words; return n; };
    const box = make('div', 'fstrip');
    let state = null, confirming = null, variant = 'named', asked = false;
    const TINT = {go: '176 112 224', apply: '240 201 74'};
    const button = (words, cls, onclick, disabled) => {
      // (the page's own buttons where it has them: the Workbench's ".btn sm", its ".pri" tinted for a fix)
      const b = make('button', options.button ? options.button + (cls ? ' pri' : '') : 'fs-btn' + (cls ? ' ' + cls : ''), words);
      if (options.button && cls) b.style.setProperty('--c', TINT[cls]);
      b.type = 'button'; b.disabled = !!disabled; b.onclick = onclick; return b;
    };
    const ask = (doing, more) => { send(doing, more); if ((doing === 'send' || doing === 'apply') && options.onSend) options.onSend(doing); };
    function fixButton(fix) {
      return button(fix.label, fix.kind, () => {
        if (fix.confirm) { confirming = fix; draw(); } else ask(fix.do);
      }, fix.disabled);
    }
    function draw() {
      const v = floorNeeds(state);
      if (v.reading && !asked) { asked = true; send('refresh'); }
      const head = make('div', 'fs-head');
      head.append(make('b', '', 'On your Floor'), make('span', 'fs-state' + (v.state[1] ? ' warn' : ''), v.state[0]));
      const parts = [head];
      if (confirming) {
        const row = make('div', 'fs-row ask');
        row.append(make('span', '', 'HX Edit closes while the pictures go to your Floor (about 30 minutes; it opens again afterwards). Save any preset changes first.'),
          button('Not now', '', () => { confirming = null; draw(); }),
          button('Close HX Edit and send', 'go', () => { confirming = null; ask('send'); draw(); }));
        parts.push(row);
      } else {
        for (const need of v.needs) {
          const row = make('div', 'fs-row' + (need.fix || need.gear ? ' need' : ''));
          row.append(make('span', '', need.text));
          if (need.fix) row.append(fixButton(need.fix));
          if (need.gear) row.append(...gearControls(v));
          parts.push(row);
        }
      }
      if (v.detail || v.again) {
        const row = make('div', 'fs-row');
        row.append(make('span', '', v.detail));
        if (v.again && !confirming) row.append(fixButton(v.again));
        parts.push(row);
      }
      if (v.gear && !v.gear.missing || v.gear && v.gear.running) {
        const row = make('div', 'fs-row');
        row.append(make('span', '', v.gear.running ? 'Downloading the real-gear pictures (246 MB)…' :
          'Gear pictures: ' + (v.gear.real ? 'real gear' : '3D renders') + (v.gear.have.length ? ' · on this PC: ' + v.gear.have.map(k => k === 'named' ? 'with brand names' : 'plain').join(', ') : '')));
        row.append(...gearControls(v));
        parts.push(row);
      }
      if (v.gear && v.gear.running && v.art) {
        const bar = make('div', 'fs-bar'), fill = make('i');
        fill.style.width = (v.art.total ? Math.min(100, 100 * (v.art.done || 0) / v.art.total) : 0).toFixed(1) + '%';
        bar.append(fill); parts.push(bar);
      }
      if (v.said) parts.push(make('div', 'fs-said', v.said));
      box.replaceChildren(...parts);
    }
    function gearControls(v) {
      if (v.gear.running) return [button('Stop', '', () => ask('artStop'))];
      const pick = make('select');
      pick.setAttribute('aria-label', 'Which real-gear pictures');
      for (const [value, words] of [['named', 'with brand names'], ['plain', 'plain, no logos']]) {
        const option = make('option', '', words); option.value = value; option.selected = value === variant; pick.append(option);
      }
      pick.onchange = () => { variant = pick.value; draw(); };
      const get = button(v.gear.have.includes(variant) ? 'Download again' : 'Get real-gear pictures', v.gear.missing ? 'go' : '',
        () => ask('artGet', {variant}));
      get.title = 'Download the real-gear pictures (246 MB) from HX Unbound Art';
      return [get, pick];
    }
    draw();
    return {el: box, set(next) { state = next && typeof next === 'object' ? next : null; draw(); },
            refresh() { send('refresh'); },                    // (Floor look opened: what the Floor has may have changed)
            get state() { return state; }};
  }

  root.floorNeeds = floorNeeds;
  root.FloorStrip = FloorStrip;
  if (typeof module !== 'undefined' && module.exports) module.exports = {floorNeeds, FloorStrip};
})(typeof window !== 'undefined' ? window : globalThis);
