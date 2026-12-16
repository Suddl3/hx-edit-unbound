// The Workbench's Floor settings page (docs/FLOOR-SETTINGS.md): the Floor's Global Settings as the launcher read them at
// this start (floor_settings.page_view, the menu options' floorSettings), in the order and words of the Floor's own menu.
// With settings.json "floorSettingsChange": true (floor_settings_change.py) a row the launcher may change comes with its
// choices: its value is then a control, and a pick goes back to the launcher as {id, to, from} (the numbers of the
// value picked and of the value shown); the launcher checks it, changes it on the Floor and sends the page again, with
// what happened to the row (said). Nothing here asks the Floor anything. Every word of the page is here; the launcher
// sends only facts ({state, readAt, changing, categories: [{name, ours, pages: [{name, rows}]}]}).
//   settingsView(data, changedOnly)  what the page shows, as data (the tests read it)
//   lead(data)                       the line under the page's title: when the values were read
//   Page(send)                       {el, set(data)}: the page, with its Changed only switch; send(change) for a pick
(function () {
  const doc = typeof document !== 'undefined' ? document : window.document;
  const STYLE = `
  .fst { --fs-u: var(--unbound, #b070e0); --fs-mark: #e8b04a; display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; align-content: start; min-width: 0;
         color: var(--ink, #eceef2); line-height: 1.4; }
  .fst .fs-bar { display: flex; align-items: center; gap: 8px 12px; flex-wrap: wrap; }
  .fst .fs-bar .sp { flex: 1; }
  .fst .fs-bar button { font: inherit; color: inherit; cursor: pointer; height: 28px; padding: 0 12px; border-radius: 8px;
                        background: var(--raise, #1c1f26); border: 1px solid var(--line, #2a2e38); white-space: nowrap; }
  .fst .fs-bar button[aria-pressed="true"] { border-color: var(--ink, #eceef2); }
  .fst .fs-list { columns: 2 300px; column-gap: 14px; }
  .fst section { break-inside: avoid; background: var(--panel, #14161b); border: 1px solid var(--line, #2a2e38); border-radius: 10px;
                 margin: 0 0 14px; padding: 10px 14px 4px; }
  .fst h4 { margin: 0; font-size: 15px; font-weight: 600; }
  .fst section.ub h4 { color: var(--fs-u); }
  .fst h5 { margin: 10px 0 2px; font-size: 12px; font-weight: 500; letter-spacing: 0; text-transform: none; color: var(--dim, #8d93a0); }
  .fst dl { margin: 0; }
  .fst .fs-row { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 14px; padding: 6px 0; border-top: 1px solid var(--line, #2a2e38); }
  .fst .fs-row:first-child { border-top: 0; }
  .fst dt { min-width: 0; }
  .fst dt small { color: var(--fs-u); margin-left: 8px; font-size: 11.5px; }
  .fst dd { margin: 0 0 0 auto; text-align: right; font-weight: 600; }
  .fst dd small { display: block; font-weight: 400; font-size: 11.5px; color: var(--dim, #8d93a0); }
  .fst dd small.def { color: var(--fs-mark); }
  .fst dd small.busy { color: var(--ink, #eceef2); }
  .fst dd small.ok { color: var(--ink, #eceef2); }
  .fst dd small.warn { color: var(--fs-mark); }
  .fst .fs-pick { font: inherit; font-weight: 600; color: var(--ink, #eceef2); cursor: pointer; height: 28px; max-width: 100%;
                  padding: 0 26px 0 10px; border-radius: 8px; background: var(--raise, #1c1f26); border: 1px solid var(--line, #2a2e38);
                  appearance: none; -webkit-appearance: none; text-align: left;
                  background-image: linear-gradient(45deg, transparent 50%, currentColor 50%), linear-gradient(135deg, currentColor 50%, transparent 50%);
                  background-position: right 13px center, right 8px center; background-size: 5px 5px; background-repeat: no-repeat; }
  .fst .fs-pick:hover:not(:disabled) { border-color: var(--ink, #eceef2); }
  .fst .fs-pick:focus-visible, .fst .fs-back:focus-visible { outline: 2px solid var(--ink, #eceef2); outline-offset: 1px; }
  .fst .fs-pick:disabled { cursor: default; opacity: .6; }
  .fst .fs-back { font: inherit; font-size: 12px; color: inherit; cursor: pointer; height: 24px; margin-top: 4px; padding: 0 10px;
                  border-radius: 7px; background: var(--raise, #1c1f26); border: 1px solid var(--line, #2a2e38); }
  .fst .fs-back:hover:not(:disabled) { border-color: var(--ink, #eceef2); }
  .fst .fs-empty { background: var(--panel, #14161b); border: 1px solid var(--line, #2a2e38); border-radius: 10px; padding: 18px 16px; max-width: 62ch; }
  .fst .fs-empty p { margin: 0 0 6px; } .fst .fs-empty p:last-child { margin: 0; }`;

  function style() {
    if (!doc || (doc.getElementById && doc.getElementById('fst-style'))) return;
    const s = doc.createElement('style');
    s.id = 'fst-style';
    s.textContent = STYLE;
    doc.head.append(s);
  }

  // ---- the words ---------------------------------------------------------------------------------------------------
  const WORDS = {
    title: 'Floor settings',
    read: at => 'Read from your Floor when HX Edit opened, ' + at + '. Changes made on the Floor since then are not shown.',
    'no-answer': ['Your Floor did not answer when HX Edit opened.',
                  'Check that it is on, connected and running HX Unbound firmware. Then close HX Edit and open it again.'],
    off: ['Asking the Floor is turned off in settings.json (floorFirmwareAsk).'],
    unreadable: ['The Floor’s answer could not be read.'],
    changedOnly: 'Changed only',
    noneChanged: 'Every setting is at its default.',
    page: number => 'Page ' + number,
    ours: 'Unbound',
    byDefault: words => 'default: ' + words,
    unknown: 'not a value we know',
    missing: 'not in the Floor’s answer',
    // changing a setting (settings.json floorSettingsChange)
    pick: name => 'Change ' + name,
    sending: 'Changing it on the Floor…',
    changed: was => 'Changed. It was ' + was + '.',
    putBack: 'Put back',
    kept: 'The Floor kept its own value',
    refused: 'The Floor refused the change',
    notKnown: 'Not known whether it changed. Look at the Floor, or open HX Edit again.',
    floorChanged: 'It had changed on the Floor. Nothing was sent.',
    notSent: why => 'Not sent: ' + why + '. Nothing was written.',
    why: {
      busy: 'HX Edit was busy with the Floor',
      'hx-edit': 'HX Edit was busy with the Floor',
      link: 'HX Edit was sending something else to the Floor',
      job: 'another Floor job was running',
      serial: 'another change was still going',
      backup: 'HX Edit is backing up or restoring',
      'not-connected': 'HX Edit is not connected to the Floor',
      offline: 'HX Edit is not connected to the Floor',
      'no-editor': 'HX Edit’s link to the Floor was not found',
      'no-service': 'HX Edit’s link to the Floor was not found',
      'transport-changed': 'HX Edit reconnected to the Floor',
      'no-answer': 'the Floor did not answer',
      unreadable: 'the Floor’s answer could not be read',
      stuck: 'HX Edit stopped answering',
      detached: 'HX Edit closed',
      unavailable: 'the link through HX Edit is not in place',
      'not-installed': 'the link through HX Edit is not in place',
      fault: 'the link through HX Edit failed',
    },
    whyElse: 'it could not go',
  };

  // what a row says about this launch's change of it: [{words, kind}]
  function saidNotes(said, choices) {
    if (!said || typeof said !== 'object') return [];
    const word = n => { const c = (choices || []).find(c => c[0] === n); return c ? String(c[1]) : String(n); };
    switch (said.state) {
      case 'sending': return [{words: WORDS.sending, kind: 'busy'}];
      case 'changed': return [{words: WORDS.changed(word(said.was)), kind: 'ok'}];
      case 'kept': return [{words: WORDS.kept, kind: 'warn'}];
      case 'refused': return [{words: WORDS.refused, kind: 'warn'}];
      case 'unknown': return [{words: WORDS.notKnown, kind: 'warn'}];
      case 'floorChanged': return [{words: WORDS.floorChanged, kind: 'warn'}];
      case 'notSent': return [{words: WORDS.notSent(WORDS.why[said.why] || WORDS.whyElse), kind: 'warn'}];
      default: return [];
    }
  }

  function lead(data) {
    return data && data.state === 'read' ? WORDS.read(String(data.readAt || '')) : '';
  }

  // {state, lead, empty: [lines] | null, changedOnly: whether the switch is shown, sections: [{name, ours, pages: [{heading,
  // rows: [{id, name, tag, value, notes: [{words, kind}], pick, back}]}]}]}; null without data (no page). pick: the row's
  // control ({label, choices: [{value, words}], at, disabled}) when it may be changed; back: Put back's change
  // ({id, to, from}) after a change of this launch.
  function settingsView(data, changedOnly) {
    if (!data || typeof data !== 'object') return null;
    const state = ['read', 'off', 'unreadable'].includes(data.state) ? data.state : 'no-answer';
    if (state !== 'read') return {state, lead: '', empty: WORDS[state], changedOnly: false, sections: []};
    const sections = [];
    for (const cat of Array.isArray(data.categories) ? data.categories : []) {
      const pages = [];
      const all = Array.isArray(cat.pages) ? cat.pages : [];
      for (const page of all) {
        const rows = (Array.isArray(page.rows) ? page.rows : [])
          .filter(r => !changedOnly || r.changed || (r.said && r.said.state === 'sending')).map(r => {
          const notes = [];
          if (r.missing) notes.push({words: WORDS.missing, kind: 'note'});
          if (r.unknown) notes.push({words: WORDS.unknown, kind: 'note'});
          if (r.changed) notes.push({words: WORDS.byDefault(r.default), kind: 'def'});
          const choices = Array.isArray(r.choices) ? r.choices.filter(c => Array.isArray(c) && Number.isInteger(c[0])) : [];
          notes.push(...saidNotes(r.said, choices));
          const sending = !!(r.said && r.said.state === 'sending');
          const pick = choices.length && !r.locked && choices.some(c => c[0] === r.at)
            ? {label: WORDS.pick(String(r.name)), choices: choices.map(c => ({value: c[0], words: String(c[1])})), at: r.at,
               disabled: !!data.changing || sending}
            : null;
          const back = pick && r.said && r.said.state === 'changed' && choices.some(c => c[0] === r.said.was) && r.said.was !== r.at
            ? {id: r.id, to: r.said.was, from: r.at} : null;
          return {id: r.id, name: String(r.name), tag: r.ours && !cat.ours ? WORDS.ours : '', value: r.missing ? '–' : String(r.value),
                  notes, pick, back, busy: sending};
        });
        if (!rows.length) continue;
        // (a category of more than one page names each, as the Floor's menu pages them; our own by their feature)
        pages.push({heading: cat.ours ? String(page.name) : all.length > 1 ? WORDS.page(page.name) : '', rows});
      }
      if (pages.length) sections.push({name: String(cat.name), ours: !!cat.ours, pages});
    }
    return {state, lead: lead(data), empty: changedOnly && !sections.length ? [WORDS.noneChanged] : null, changedOnly: true, sections};
  }

  function make(tag, cls, words) {
    const n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (words !== undefined) n.textContent = words;
    return n;
  }

  function Page(send) {
    style();
    const el = make('div', 'fst');
    let data = null, only = false, held = null;    // held: the row whose control had the focus when it was picked
    const api = {el, data: null};
    const ask = change => { if (typeof send === 'function') send(change); };
    function draw() {
      const v = settingsView(data, only);
      let refocus = null;
      if (!v) { el.replaceChildren(); return; }
      const kids = [];
      if (v.changedOnly) {
        const bar = make('div', 'fs-bar'), sw = make('button', '', WORDS.changedOnly);
        sw.setAttribute('aria-pressed', String(only));
        sw.onclick = () => { only = !only; draw(); };
        bar.append(make('span', 'sp'), sw);
        kids.push(bar);
      }
      if (v.empty) {
        const box = make('div', 'fs-empty');
        box.append(...v.empty.map(words => make('p', '', words)));
        kids.push(box);
      }
      if (v.sections.length) {
        const list = make('div', 'fs-list');
        for (const s of v.sections) {
          const sec = make('section', s.ours ? 'ub' : '');
          sec.append(make('h4', '', s.name));
          for (const p of s.pages) {
            if (p.heading) sec.append(make('h5', '', p.heading));
            const dl = make('dl');
            for (const r of p.rows) {
              const row = make('div', 'fs-row'), dt = make('dt', '', r.name), dd = make('dd', '', r.pick ? undefined : r.value);
              if (r.tag) dt.append(make('small', '', r.tag));
              if (r.pick) {
                // (a native select: clickable, reached with Tab, its choices the Floor's own words)
                const pick = make('select', 'fs-pick');
                pick.setAttribute('aria-label', r.pick.label);
                for (const c of r.pick.choices) {
                  const option = make('option', '', c.words);
                  option.value = String(c.value);
                  if (c.value === r.pick.at) option.selected = true;
                  pick.append(option);
                }
                pick.value = String(r.pick.at);
                pick.disabled = r.pick.disabled;
                const at = r.pick.at, id = r.id;
                pick.onchange = () => { const to = Number(pick.value); if (Number.isInteger(to) && to !== at) { held = id; ask({id, to, from: at}); } };
                if (held === id && !r.pick.disabled) refocus = pick;
                dd.append(pick);
              }
              if (r.busy) row.setAttribute('aria-busy', 'true');
              for (const n of r.notes) dd.append(make('small', n.kind, n.words));
              if (r.back) {
                const back = make('button', 'fs-back', WORDS.putBack), change = r.back;
                back.disabled = !!(r.pick && r.pick.disabled);
                back.onclick = () => { held = change.id; ask(change); };
                dd.append(back);
              }
              row.append(dt, dd);
              dl.append(row);
            }
            sec.append(dl);
          }
          list.append(sec);
        }
        kids.push(list);
      }
      el.replaceChildren(...kids);
      // (a change draws the page again: its control gets the keyboard's focus back once it can be used, unless the
      // focus went elsewhere meanwhile)
      if (refocus) {
        held = null;
        if (refocus.focus && (!doc.activeElement || doc.activeElement === doc.body)) refocus.focus({preventScroll: true});
      }
    }
    api.set = next => { data = next && typeof next === 'object' ? next : null; api.data = data; draw(); };
    draw();
    return api;
  }

  const out = {WORDS, settingsView, lead, Page};
  if (typeof window !== 'undefined') window.FloorSettings = out;
  if (typeof module !== 'undefined' && module.exports) module.exports = out;
})();
