// The Workbench's Floor settings page (docs/FLOOR-SETTINGS.md): the Floor's Global Settings as the launcher read them at
// this start (floor_settings.page_view, the menu options' floorSettings), in the order and words of the Floor's own menu.
// It only shows them: nothing here changes a setting or asks the Floor anything. Every word of the page is here; the
// launcher sends only facts ({state, readAt, categories: [{name, ours, pages: [{name, rows}]}]}).
//   settingsView(data, changedOnly)  what the page shows, as data (the tests read it)
//   lead(data)                       the line under the page's title: when the values were read
//   Page()                           {el, set(data)}: the page, with its Changed only switch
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
  };

  function lead(data) {
    return data && data.state === 'read' ? WORDS.read(String(data.readAt || '')) : '';
  }

  // {state, lead, empty: [lines] | null, changedOnly: whether the switch is shown, sections: [{name, ours, pages: [{heading,
  // rows: [{name, tag, value, notes: [{words, kind}]}]}]}]}; null without data (no page)
  function settingsView(data, changedOnly) {
    if (!data || typeof data !== 'object') return null;
    const state = ['read', 'off', 'unreadable'].includes(data.state) ? data.state : 'no-answer';
    if (state !== 'read') return {state, lead: '', empty: WORDS[state], changedOnly: false, sections: []};
    const sections = [];
    for (const cat of Array.isArray(data.categories) ? data.categories : []) {
      const pages = [];
      const all = Array.isArray(cat.pages) ? cat.pages : [];
      for (const page of all) {
        const rows = (Array.isArray(page.rows) ? page.rows : []).filter(r => !changedOnly || r.changed).map(r => {
          const notes = [];
          if (r.missing) notes.push({words: WORDS.missing, kind: 'note'});
          if (r.unknown) notes.push({words: WORDS.unknown, kind: 'note'});
          if (r.changed) notes.push({words: WORDS.byDefault(r.default), kind: 'def'});
          return {name: String(r.name), tag: r.ours && !cat.ours ? WORDS.ours : '', value: r.missing ? '–' : String(r.value), notes};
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

  function Page() {
    style();
    const el = make('div', 'fst');
    let data = null, only = false;
    const api = {el, data: null};
    function draw() {
      const v = settingsView(data, only);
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
              const row = make('div', 'fs-row'), dt = make('dt', '', r.name), dd = make('dd', '', r.value);
              if (r.tag) dt.append(make('small', '', r.tag));
              for (const n of r.notes) dd.append(make('small', n.kind, n.words));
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
    }
    api.set = next => { data = next && typeof next === 'object' ? next : null; api.data = data; draw(); };
    draw();
    return api;
  }

  const out = {WORDS, settingsView, lead, Page};
  if (typeof window !== 'undefined') window.FloorSettings = out;
  if (typeof module !== 'undefined' && module.exports) module.exports = out;
})();
