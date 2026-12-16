// The Workbench's Floor settings page (docs/FLOOR-SETTINGS.md): the Floor's Global Settings as the launcher read them at
// this start (floor_settings.page_view, the menu options' floorSettings), in the order and words of the Floor's own menu.
// With settings.json "floorSettingsChange": true (floor_settings_change.py) a row the launcher may change comes with its
// choices: its value is then a control, and a pick goes back to the launcher as {id, to, from} (the numbers of the
// value picked and of the value shown); the launcher checks it, changes it on the Floor and sends the page again, with
// what happened to the row (said). Nothing here asks the Floor anything. Every word of the page is here; the launcher
// sends only facts ({state, readAt, changing, categories: [{name, ours, pages: [{name, rows}]}]}).
//   settingsView(data, changedOnly)  what the page shows, as data (the tests read it)
//   lead(data)                       the line under the page's title: when the values were read
//   Page(send, sendBack)             {el, set(data), back(answer)}: the page, with its Changed only switch; send(change)
//                                    for a pick; back(answer) sends Put back / Leave them (backMessage) through sendBack
//   backView(data)                   the put-back question after a firmware install (data.putBack), as words (the tests
//                                    read it; how it is drawn is decided separately)
//   backMessage(back, doing, ids)    the "floorSettingsBack" message: {do: 'putBack', ids, at} or {do: 'leave', at}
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
    // putting settings back after a firmware install (floor_settings_keep.py; the page's putBack)
    back: {
      reset: 'Your Floor’s settings are back at their defaults, as after a firmware install.',
      kept: at => 'Your settings as HX Edit kept them on ' + at + '.',
      ticked: 'Put these back',
      asked: 'These change how the Floor connects or sounds. Tick the ones to put back.',
      floor: 'Set these on the Floor',
      row: (now, was) => 'Now ' + now + ', was ' + was,
      missing: 'not in the Floor’s answer',
      putBack: 'Put back',
      leave: 'Leave them',
      went: 'Put back.',
      running: (done, of) => 'Putting back ' + (done + 1) + ' of ' + of + '…',
      counts: (went, of) => went + ' of ' + of + ' put back.',
      same: 'It already had that value.',
      notTried: 'Not tried: the one before it is not known.',
      skipped: 'Not sent: it could not be checked.',
      notice: {serial: 'Another change was still going. Try again.', unavailable: 'The link through HX Edit is not in place. Nothing was sent.'},
      // why a row is only to set on the Floor (floor_settings_keep.why_not)
      because: {
        later: 'HX Edit does not change this one yet.',
        no: 'HX Edit never changes this one.',
        float: 'HX Edit does not send this kind of value.',
        range: 'Its values are not all known yet.',
        value: 'The kept value is not one HX Edit can send.',
        missing: 'Not in the Floor’s answer.',
      },
    },
    // why an `ask` row is not ticked, by setting ID (the firmware list's reasons are written for developers: kept as
    // data, its `why`; these are the player's words)
    askWhy: {
      0: 'Changes how loud the outputs are', 1: 'Changes how loud the outputs are',
      2: 'Changes the level to and from gear on the send and return', 3: 'Changes the level to and from gear on the send and return',
      4: 'Changes the level to and from gear on the send and return', 5: 'Changes the level to and from gear on the send and return',
      6: 'Changes the digital link to other gear',
      9: 'A MIDI controller may stop working with the Floor',
      10: 'Changes what other MIDI gear receives', 76: 'Changes what other MIDI gear receives',
      77: 'Changes what other MIDI gear receives', 79: 'Changes what other MIDI gear receives',
      135: 'Changes what other MIDI gear receives',
      11: 'Turns MIDI over USB off for every program on the PC',
      12: 'Off or MIDI stops HX Edit Unbound changing presets',
      13: 'Changes the tempo presets play at', 14: 'Changes the tempo presets play at',
      31: 'Changes the input level', 32: 'Changes the input level',
      68: 'Flips the pedal: a volume pedal can jump to full', 69: 'Flips the pedal: a volume pedal can jump to full',
      70: 'Flips the pedal: a volume pedal can jump to full',
      128: 'May keep Path 2 sounding across a preset change',
    },
    askWhyElse: 'Changes how the Floor connects or sounds',
  };

  // what a row says about this launch's change of it: [{words, kind}]
  function saidNotes(said, choices) {
    if (!said || typeof said !== 'object') return [];
    const word = n => { const c = (choices || []).find(c => c[0] === n); return c ? String(c[1]) : String(n); };
    switch (said.state) {
      case 'sending': return [{words: WORDS.sending, kind: 'busy'}];
      case 'changed': return [{words: WORDS.changed(word(said.was)), kind: 'ok'}];
      case 'putBack': return [{words: WORDS.back.went, kind: 'ok'}];
      case 'kept': return [{words: WORDS.kept, kind: 'warn'}];
      case 'refused': return [{words: WORDS.refused, kind: 'warn'}];
      case 'unknown': return [{words: WORDS.notKnown, kind: 'warn'}];
      case 'floorChanged': return [{words: WORDS.floorChanged, kind: 'warn'}];
      case 'notSent': return [{words: WORDS.notSent(WORDS.why[said.why] || WORDS.whyElse), kind: 'warn'}];
      default: return [];
    }
  }

  // the copy's time ("2026-12-14T19:42:05") as the page says it
  const copyAt = at => { const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(at || '')); return m ? m[1] + ' ' + m[2] : String(at || ''); };

  // {state, open, lines: [words], groups: {ticked, asked, floor}: [{id, name, words, why?, result?}], results, buttons}
  // or null without a question (data.putBack absent). A row's result: what this launch's Put back did with it.
  function backView(data) {
    const b = data && typeof data === 'object' ? data.putBack : null;
    if (!b || typeof b !== 'object') return null;
    const W = WORDS.back, groups = b.groups && typeof b.groups === 'object' ? b.groups : {};
    const resultWords = r => {
      if (!r) return '';
      if (r.state === 'notSent') return WORDS.notSent(WORDS.why[r.why] || WORDS.whyElse);
      if (r.state === 'same' || r.state === 'notTried' || r.state === 'skipped') return W[r.state];
      return saidNotes({state: r.state === 'changed' ? 'putBack' : r.state}, []).map(n => n.words).join(' ') || '';
    };
    const results = Array.isArray(b.results) ? b.results : [];
    const byId = new Map(results.map(r => [r.id, r]));
    const rows = (name, extra) => (Array.isArray(groups[name]) ? groups[name] : []).map(r => Object.assign({
      id: r.id, name: String(r.name), words: W.row(r.now === null || r.now === undefined ? W.missing : String(r.now), String(r.was)),
      result: resultWords(byId.get(r.id))}, extra(r)));
    const lines = [W.reset, W.kept(copyAt(b.copyAt))];
    if (b.state === 'running' && b.progress) lines.push(W.running(b.progress.done, b.progress.of));
    if (b.counts) lines.push(W.counts(b.counts.went, b.counts.ticked - (b.counts.same || 0)));
    if (b.notice) lines.push(W.notice[b.notice] || WORDS.whyElse);
    return {state: String(b.state), open: !!b.open, lines,
            groups: {ticked: rows('ticked', () => ({ticked: true})),
                     asked: rows('asked', r => ({ticked: false, why: WORDS.askWhy[r.id] || WORDS.askWhyElse})),
                     floor: rows('floor', r => ({why: W.because[r.because] || W.because.value}))},
            results: results.map(r => ({id: r.id, name: String(r.name || ''), words: resultWords(r)})),
            headings: {ticked: W.ticked, asked: W.asked, floor: W.floor},
            buttons: b.open && b.state !== 'running' ? [W.putBack, W.leave] : []};
  }

  // the page's answer to the question: Put back with the ticked rows' IDs, or Leave them; always for this copy (at)
  function backMessage(back, doing, ids) {
    const at = back && back.copyAt;
    if (doing === 'leave') return {do: 'leave', at};
    return {do: 'putBack', ids: (Array.isArray(ids) ? ids : []).filter(Number.isInteger), at};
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

  function Page(send, sendBack) {
    style();
    const el = make('div', 'fst');
    let data = null, only = false, held = null;    // held: the row whose control had the focus when it was picked
    const api = {el, data: null};
    const ask = change => { if (typeof send === 'function') send(change); };
    api.back = answer => { if (typeof sendBack === 'function' && answer && typeof answer === 'object') sendBack(answer); };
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

  const out = {WORDS, settingsView, lead, Page, backView, backMessage};
  if (typeof window !== 'undefined') window.FloorSettings = out;
  if (typeof module !== 'undefined' && module.exports) module.exports = out;
})();
