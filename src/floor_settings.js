// The Workbench's Floor settings page (docs/FLOOR-SETTINGS.md): the Floor's Global Settings as the launcher read them at
// this start (floor_settings.page_view, the menu options' floorSettings), in the order and words of the Floor's own menu.
// It opens from its own rail button, under the chain, at full width.
// Unless settings.json has "floorSettingsChange": false (floor_settings_change.py) a row the launcher may change comes with its
// choices: its value is then a control (two short choices: a switch, a radio group; more: a drop-down), and a pick goes
// back to the launcher as {id, to, from} (the numbers of the value picked and of the value shown); the launcher checks
// it, changes it on the Floor and sends the page again, with what happened to the row (said). Nothing here asks the
// Floor anything. Every word of the page is here; the launcher sends only facts ({state, readAt, changing, categories:
// [{name, ours, pages: [{name, rows}]}], putBack, unbound, files}).
// The Unbound settings (floor_unbound.py: the build's own table): the Unbound group has the Floor's pages with their
// titles; a number is a box with its range (the row's `range`). unbound: 'table', or why there is no list ('old': an
// older build with some rows of our own; 'none': a build that lists none; 'newer'; 'bad'), said under the group. files: {restore, notice}: the Back up and Restore buttons, which ask
// the pane's own dialog for a file, and what the last one did.
// Two arrangements of the same rows, chosen by the page's own measured size (never the screen's):
//   columns  every group on one screen, five columns, whenever the width has room for them: when the height is a little
//            short the rows tighten (33 px down to 28), and when it is still short the columns scroll (choose)
//   groups   the list of groups on the left, the picked group's pages on the right (only that side scrolls): when the
//            width has no room for the columns, or the height shows less than two thirds of them
// After a firmware install (floor_settings_keep.py, data.putBack) the put-back question shows in place of the settings.
//   settingsView(data, changedOnly)  what the page shows, as data (the tests read it)
//   columnsView(view) / groupsView(view, data)  the two arrangements of settingsView's sections
//   choose(room, need)               the arrangement for the page's room ({w, h}) and what the columns need ({w, hs})
//   lead(data)                       the line beside the page's title: when the values were read
//   footView(data)                   the legend under the settings
//   Page(send, sendBack)             {el, set(data), back(answer), arrange(name), onClose, onFile}: the page;
//                                    send(change) for a pick; back(answer) sends Put back / Leave them / Done through
//                                    sendBack; Back up and Restore call onFile('settingsSave' | 'settingsOpen')
//   filesWords(notice)               what a backup or a restore did, as one line
//   backView(data, earlier)          the put-back question as words and rows (earlier: rows of an earlier view, by ID)
//   backMessage(back, doing, ids)    the "floorSettingsBack" message: {do: 'putBack', ids, at} or {do: 'leave', at}
//                                    (a settings file's question answers {do: 'restore' | 'cancel', seq} the same way)
//   asking(data)                     whether the put-back question is open (the rail button's dot)
(function () {
  const doc = typeof document !== 'undefined' ? document : window.document;
  // the columns' row heights, from the drawing's 33 px down to 28: [row, gap after a group, padding above, below] (px)
  const DENSITY = [[33, 15, 12, 10], [32, 14, 11, 9], [31, 12, 10, 8], [30, 11, 9, 7], [29, 9, 8, 6], [28, 8, 7, 5]];
  const SCROLLBAR = 14;          // (the columns scrolling need a scrollbar's width more than they hold)
  const LEAST = 2 / 3;           // (scrolling columns show at least two thirds of their tightest height)
  const STYLE = `
  .fst { --fs-u: var(--unbound, #b070e0); --fs-mark: #e8b04a; --fs-ok: #8fd18f; --fs-ro: #b9bec9; --fs-rule: #1d212a;
         position: relative; display: flex; flex-direction: column; height: 100%; min-width: 0; min-height: 0; overflow: hidden;
         background: var(--bg, #0c0d10); color: var(--ink, #eceef2); font-size: 13px; line-height: 1.25; }
  .fst button, .fst select { font: inherit; color: inherit; }
  .fst .fs-hd { flex: none; display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; padding: 14px 22px 12px; border-bottom: 1px solid var(--line, #2a2e38); }
  .fst .fs-hd h3 { margin: 0; font-size: 18px; font-weight: 600; }
  .fst .fs-hd small { color: var(--dim, #8d93a0); font-size: 12.5px; }
  .fst .fs-hd .fs-sp { flex: 1; }
  .fst .fs-btn { height: 32px; padding: 0 14px; border-radius: 8px; background: var(--raise, #1c1f26); border: 1px solid var(--line, #2a2e38);
                 white-space: nowrap; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }
  .fst .fs-btn:hover:not(:disabled) { border-color: #4a5060; }
  .fst .fs-btn:disabled { cursor: default; opacity: .55; }
  .fst .fs-btn[aria-pressed="true"] { background: var(--raise2, #252933); border-color: #6a7080; }
  .fst .fs-btn.pri { background: #2b2036; border-color: #7d52a0; }
  .fst .fs-btn.x { width: 32px; padding: 0; }
  .fst .fs-btn.x svg { width: 14px; height: 14px; }
  .fst .fs-link { padding: 0; background: none; border: 0; color: var(--ink, #eceef2); text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
  .fst .fs-link:disabled { cursor: default; opacity: .55; }
  .fst :is(button, select, input, [role="radio"], [role="tab"]):focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
  .fst .fs-body { position: relative; flex: 1 1 0; min-height: 0; min-width: 0; display: flex; flex-direction: column; }
  .fst .fs-foot { flex: none; display: flex; flex-wrap: wrap; gap: 4px 22px; color: var(--dim, #8d93a0); font-size: 12px; padding: 8px 22px 12px; }
  .fst .fs-dot { display: inline-block; flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--fs-mark); margin-right: 7px; vertical-align: 1px; }
  .fst .fs-strip { flex: none; display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; padding: 9px 22px; background: #1f1a12;
                   border-bottom: 1px solid #4a3a1c; color: var(--ink, #eceef2); }
  .fst .fs-strip .fs-dot { margin: 0; }
  .fst .fs-empty { padding: 18px 22px; max-width: 70ch; } .fst .fs-empty p { margin: 0 0 6px; line-height: 1.45; }
  .fst .fs-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

  /* a row: its name, its value (plain grey words, a switch or a drop-down), and a line under it for what happened */
  .fst .fs-r { display: flex; flex-wrap: wrap; align-items: center; column-gap: 12px; min-height: 33px; border-top: 1px solid var(--fs-rule); }
  .fst .fs-n { flex: 1 1 auto; min-width: 0; display: flex; align-items: baseline; }
  .fst .fs-n > span { min-width: 0; }
  .fst .fs-n small { color: var(--fs-u); margin-left: 8px; font-size: 11.5px; }
  .fst .fs-v { color: var(--fs-ro); text-align: right; }
  .fst .fs-seg { display: inline-flex; flex-wrap: wrap; justify-content: flex-end; background: #0e1014; border: 1px solid var(--line, #2a2e38);
                 border-radius: 8px; padding: 2px; gap: 2px; }
  .fst .fs-seg [role="radio"] { height: 20px; padding: 0 7px; border: 0; border-radius: 6px; background: none; color: #a9afbb; font-size: 12px;
                                white-space: nowrap; cursor: pointer; }
  .fst .fs-seg [role="radio"]:hover:not([aria-disabled="true"]) { color: var(--ink, #eceef2); }
  .fst .fs-seg [role="radio"][aria-checked="true"] { background: #33384a; color: var(--ink, #eceef2); font-weight: 600; }
  .fst .fs-seg[aria-disabled="true"] { opacity: .6; } .fst .fs-seg[aria-disabled="true"] [role="radio"] { cursor: default; }
  .fst .fs-sel { height: 25px; max-width: 100%; padding: 0 24px 0 8px; border-radius: 8px; background-color: var(--raise, #1c1f26);
                 border: 1px solid var(--line, #2a2e38); font-weight: 600; font-size: 12.5px; cursor: pointer; appearance: none; -webkit-appearance: none;
                 field-sizing: content;  /* (as wide as the value shown, not as its longest choice) */
                 background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6' viewBox='0 0 10 6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%23a9afbb' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
                 background-position: right 9px center; background-size: 9px 6px; background-repeat: no-repeat; }
  .fst .fs-sel:hover:not(:disabled) { border-color: #4a5060; }
  .fst .fs-sel:disabled { cursor: default; opacity: .6; }
  .fst .fs-sel option { background: #1c1f26; color: #eceef2; font-weight: 400; }
  .fst .fs-say { flex: 1 0 100%; contain: inline-size; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px;
                 padding: 0 0 6px; font-size: 12px; margin-top: -2px; }
  .fst .fs-say > span:last-child { margin-left: auto; text-align: right; }
  .fst .fs-say > span > span + span { margin-left: 5px; }
  .fst .fs-def { color: var(--fs-mark); font-size: 11.5px; }
  .fst .fs-ok { color: var(--fs-ok); } .fst .fs-warn { color: var(--fs-mark); } .fst .fs-busy { color: var(--ink, #eceef2); }
  .fst .fs-note { color: var(--dim, #8d93a0); }
  .fst .fs-say .fs-link { margin-left: 8px; font-size: 12px; }

  /* columns: everything on one screen */
  .fst .fs-cols { display: grid; grid-template-columns: repeat(5, minmax(max-content, 1fr)); gap: 0 28px; align-content: start;
                 padding: var(--fs-pt, 12px) 22px var(--fs-pb, 10px);
                 min-height: 0; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #444 transparent; }
  .fst .fs-body > .fs-cols { flex: 1 1 0; }
  .fst .fs-col { min-width: 0; }
  .fst .fs-g { margin-bottom: var(--fs-gg, 15px); }
  .fst .fs-cols .fs-r { min-height: var(--fs-rh, 33px); }
  /* (tighter rows when the height is a little short: the row, the gaps between groups and around them; the words and
     the controls keep their size, a switch is 26 px and a drop-down 25) */
  ${DENSITY.map(([rh, gg, pt, pb], d) => `.fst .fs-cols.fs-d${d} { --fs-rh: ${rh}px; --fs-gg: ${gg}px; --fs-pt: ${pt}px; --fs-pb: ${pb}px; }`).join('\n  ')}
  .fst .fs-g h4 { margin: 0 0 3px; font-size: 14px; font-weight: 600; white-space: nowrap; }
  .fst .fs-g h4 small { font-weight: 400; color: var(--dim, #8d93a0); font-size: 12px; margin-left: 4px; }
  .fst .fs-ub h4 { color: var(--fs-u); }
  .fst .fs-g h5 { margin: 6px 0 0; font-size: 12px; font-weight: 500; color: var(--dim, #8d93a0); white-space: nowrap; }
  .fst .fs-g h4 + h5 { margin-top: 0; }
  .fst .fs-g .fs-unote { margin: 4px 0 0; max-width: 260px; font-size: 12px; line-height: 1.4; color: var(--dim, #8d93a0); }
  .fst .fs-pages .fs-unote { margin: 0 0 12px; color: var(--dim, #8d93a0); }
  .fst .fs-n .fs-limits { font-style: normal; font-size: 11.5px; margin-left: 8px; color: var(--dim, #8d93a0); }
  .fst .fs-num { width: 76px; height: 25px; padding: 0 6px; border-radius: 8px; background: var(--raise, #1c1f26); border: 1px solid var(--line, #2a2e38);
                 color: inherit; font: inherit; font-weight: 600; font-size: 12.5px; text-align: right; }
  .fst .fs-pages .fs-num { height: 30px; font-size: 13px; }
  .fst .fs-num:disabled { opacity: .6; }
  .fst .fs-strip.fs-files { background: #17151d; border-bottom-color: #3a2b4a; }
  .fst .fs-strip.fs-files .fs-btn { margin-left: auto; height: 26px; }
  .fst .fs-cols .fs-n { white-space: nowrap; }
  .fst .fs-cols .fs-v, .fst .fs-cols .fs-seg [role="radio"] { white-space: nowrap; }
  .fst .fs-measure { position: absolute; left: 0; top: 0; visibility: hidden; pointer-events: none; width: max-content; height: auto; }
  .fst .fs-measure .fs-cols { grid-template-columns: repeat(5, max-content); }

  /* groups: the list on the left, the picked group's pages on the right */
  .fst .fs-split { flex: 1 1 0; min-height: 0; display: grid; grid-template-columns: 226px minmax(0, 1fr); }
  .fst .fs-groups { padding: 12px; border-right: 1px solid var(--line, #2a2e38); display: grid; gap: 2px; align-content: start; overflow-y: auto; }
  .fst .fs-groups [role="tab"] { display: flex; align-items: center; gap: 8px; min-height: 38px; padding: 6px 12px; border: 0; border-radius: 8px;
                                 background: none; color: #a9afbb; font-size: 14px; text-align: left; cursor: pointer; }
  .fst .fs-groups [role="tab"]:hover { color: var(--ink, #eceef2); }
  .fst .fs-groups [role="tab"][aria-selected="true"] { background: var(--raise2, #252933); color: var(--ink, #eceef2); font-weight: 600; }
  .fst .fs-groups [role="tab"].fs-ub { color: var(--fs-u); }
  .fst .fs-groups [role="tab"] i { margin-left: auto; font-style: normal; font-weight: 600; color: var(--fs-mark); font-size: 12px; white-space: nowrap; }
  .fst .fs-pages { container-type: inline-size; overflow-y: auto; min-height: 0; padding: 16px 26px; scrollbar-width: thin; scrollbar-color: #444 transparent; }
  .fst .fs-pgrid { display: grid; grid-template-columns: minmax(0, 620px); gap: 18px 34px; align-content: start; }
  @container (min-width: 760px) { .fst .fs-pgrid { grid-template-columns: repeat(2, minmax(0, 620px)); } }
  .fst .fs-pgrid h5 { margin: 0 0 4px; font-size: 12px; font-weight: 500; color: var(--dim, #8d93a0); }
  .fst .fs-pages .fs-r { min-height: 46px; border-top-color: #20242d; padding: 6px 0; row-gap: 4px; }
  .fst .fs-pages .fs-n { font-size: 14px; overflow-wrap: anywhere; }
  .fst .fs-pages .fs-v { font-size: 13px; overflow-wrap: anywhere; }
  .fst .fs-pages .fs-seg [role="radio"] { height: 24px; padding: 0 10px; font-size: 12.5px; }
  .fst .fs-pages .fs-sel { height: 30px; font-size: 13px; padding: 0 26px 0 10px; }
  .fst .fs-pages .fs-say { margin-top: 0; padding: 0; }
  @container fst (max-width: 620px) {
    .fst .fs-split { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
    .fst .fs-groups { display: flex; flex-wrap: wrap; border-right: 0; border-bottom: 1px solid var(--line, #2a2e38); }
  }

  /* putting settings back */
  .fst .fs-backbody { flex: 1 1 0; min-height: 0; overflow-y: auto; container-type: inline-size; scrollbar-width: thin; scrollbar-color: #444 transparent; }
  .fst .fs-back { padding: 18px 26px; display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr); gap: 24px 34px; align-content: start; }
  @container (max-width: 820px) { .fst .fs-back { grid-template-columns: minmax(0, 1fr); } }
  .fst .fs-back h4 { margin: 0 0 8px; font-size: 15px; font-weight: 600; }
  .fst .fs-back p { margin: 0 0 10px; color: var(--dim, #8d93a0); }
  .fst .fs-plist { display: grid; grid-template-columns: 30px minmax(0, 1fr) auto 20px minmax(70px, max-content) minmax(0, 40px); }
  .fst .fs-pr { grid-column: 1 / -1; display: grid; grid-template-columns: subgrid; align-items: center; min-height: 44px; padding: 5px 0;
                border-top: 1px solid #20242d; }
  .fst .fs-pr small { display: block; font-size: 12px; margin-top: 1px; }
  .fst .fs-pr small.fs-why { color: var(--fs-mark); }
  .fst .fs-pr .fs-now { color: #a9afbb; text-align: right; } .fst .fs-pr .fs-was { font-weight: 600; }
  .fst .fs-pr .fs-ar { color: #a9afbb; text-align: center; }
  .fst .fs-pr label { display: contents; cursor: pointer; }
  .fst .fs-ck { appearance: none; -webkit-appearance: none; margin: 0; width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid #7a808c;
                display: grid; place-items: center; cursor: pointer; background: none; }
  .fst .fs-ck:checked { background: var(--fs-u); border-color: var(--fs-u); }
  .fst .fs-ck:checked::after { content: ''; width: 4px; height: 8px; border: solid #fff; border-width: 0 2px 2px 0; transform: translateY(-1px) rotate(42deg); }
  .fst .fs-ck:disabled { cursor: default; opacity: .45; }
  .fst .fs-ck[hidden] { display: block !important; visibility: hidden; }
  .fst .fs-acts { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 18px; }
  .fst .fs-acts span { color: var(--dim, #8d93a0); } .fst .fs-acts span.fs-warn { color: var(--fs-mark); } .fst .fs-acts span.fs-ok { color: var(--fs-ok); }
  .fst .fs-self { display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: 40px; border-top: 1px solid #20242d; padding: 5px 0; }
  .fst .fs-self small { display: block; color: var(--dim, #8d93a0); font-size: 12px; }
  .fst .fs-self b { font-weight: 600; text-align: right; }
  .fst { container-name: fst; container-type: size; }
  /* (very little height: the settings keep the room; the legend's words are on each dot too) */
  @container fst (max-height: 300px) { .fst .fs-foot { display: none; } .fst .fs-hd { padding-top: 8px; padding-bottom: 8px; } }`;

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
    rail: 'Settings',
    railTitle: 'Floor settings: under the chain',
    read: at => 'Read from your Floor at ' + at,
    readMore: 'Changes made on the Floor since HX Edit opened are not shown.',
    'no-answer': ['Your Floor did not answer when HX Edit opened.',
                  'Check that it is on, connected and running HX Unbound firmware. Then close HX Edit and open it again.'],
    off: ['Asking the Floor is turned off in settings.json (floorFirmwareAsk).'],
    unreadable: ['The Floor’s answer could not be read.'],
    changedOnly: 'Changed only',
    noneChanged: 'Every setting is at its default.',
    close: 'Close',
    closeTitle: 'Close (Esc)',
    groups: 'Groups of settings',
    page: number => 'Page ' + number,
    pages: (first, last) => 'page ' + first + ' and ' + last,
    nChanged: n => n + ' changed',
    ours: 'Unbound',
    byDefault: words => 'default: ' + words,
    notDefault: words => 'Not the Floor’s default, ' + words,
    unknown: 'not a value we know',
    missing: 'not in the Floor’s answer',
    // the legend under the settings
    grey: 'Grey values can only be changed on the Floor.',
    onlyFloor: 'These can only be changed on the Floor.',
    dot: 'not the Floor’s default',
    // the Unbound settings: why there is no list of them, and backing them up and restoring them
    unboundName: 'Unbound',
    unboundNote: {
      old: 'Older firmware: update it to see them all.',
      none: 'This firmware lists no Unbound settings.',
      newer: 'Update HX Edit Unbound to see this Floor’s Unbound settings.',
      bad: 'The Floor’s list of Unbound settings could not be read.',
    },
    number: (name, low, high) => 'Change ' + name + ', ' + low + ' to ' + high,
    limits: (low, high) => low + ' to ' + high,
    backup: 'Back up Unbound…', backupTitle: 'Save the Unbound settings to a file',
    restore: 'Restore Unbound…', restoreTitle: 'Put the Unbound settings in a file back on the Floor',
    dismiss: 'OK',
    files: {
      saved: (n, file) => 'Backed up ' + n + ' Unbound settings to ' + file + '.',
      savedAt: at => ' With the values read at ' + at + '.',
      empty: 'Nothing to back up: the Floor gave no Unbound values.',
      saveFailed: 'The file could not be saved.',
      running: 'Restoring the Unbound settings…',
      done: (changed, same) => 'Restored: ' + changed + ' changed, ' + same + ' already set',
      failed: n => ', ' + n + ' not changed',
      notTried: n => ', ' + n + ' not tried',
      skipped: names => ' Not on this firmware: ' + names.join(', ') + '.',
      bad: names => ' Left as they are (the file has no usable value): ' + names.join(', ') + '.',
      confirm: (n, file) => 'Put ' + n + ' Unbound ' + (n === 1 ? 'setting' : 'settings') + ' from ' + file + ' on the Floor?',
      yes: 'Restore',
      no: 'Cancel',
      nothingUsable: 'Nothing to restore.',
      nothing: 'Nothing to restore: this firmware has none of the file’s settings.',
      off: 'Restoring is turned off (floorSettingsChange in settings.json).',
      read: 'The file could not be opened.',
      file: words => 'The file was not restored: ' + words + '.',
      busy: 'Not restored: another change was still going.',
      fault: 'The restore stopped on an error.',
    },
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
      title: 'Put your settings back?',
      titleRunning: 'Putting your settings back',
      titleDone: 'Your settings are back',
      titleTicked: 'The settings you ticked are back',
      titlePart: 'Some settings didn’t go back',
      leadDone: 'Done clears this list.',
      reset: 'Your Floor’s settings are back at their defaults, as after a firmware install.',
      had: date => 'What you had on ' + date,
      months: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
      tickIt: why => why + '. Tick it to put it back.',
      floor: 'Set these on the Floor',
      floorNote: 'HX Edit doesn’t change these.',
      arrow: 'to',
      missing: 'not in the Floor’s answer',
      putBack: n => 'Put back ' + n + (n === 1 ? ' setting' : ' settings'),
      leave: 'Leave them as they are',
      done: 'Done',
      showAll: 'Show all settings',
      strip: 'Your Floor’s settings are back at their defaults, as after a firmware install.',
      stripDone: 'Some of your settings from before are not back yet.',
      open: 'Put your settings back',
      doing: 'Putting it back…',
      went: 'Put back.',
      running: (done, of) => 'Putting back ' + (done + 1) + ' of ' + of + '…',
      counts: (went, of) => went + ' of ' + of + ' put back.',
      same: 'It already had that value.',
      notTried: 'Not tried: the one before it is not known.',
      skipped: 'Not sent: it could not be checked.',
      notice: {serial: 'Another change was still going. Try again.', unavailable: 'The link through HX Edit is not in place. Nothing was sent.'},
      // why a row is only to set on the Floor (floor_settings_keep.why_not); the first three are what the column's own
      // line says, the others are said on the row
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

  // what a backup or a restore did (the launcher's notice: {doing, state, ...}), as one line
  function filesWords(notice) {
    if (!notice || typeof notice !== 'object') return '';
    const w = WORDS.files, n = k => Number(notice[k]) || 0;
    const skipped = Array.isArray(notice.skipped) && notice.skipped.length ? w.skipped(notice.skipped.map(String)) : '';
    const bad = Array.isArray(notice.bad) && notice.bad.length ? w.bad(notice.bad.map(String)) : '';
    switch (notice.state) {
      case 'saved': return w.saved(n('count'), String(notice.file)) + (notice.readAt ? w.savedAt(String(notice.readAt)) : '');
      case 'empty': return w.empty;
      case 'running': return w.running;
      case 'nothing': return (bad ? w.nothingUsable : w.nothing) + skipped + bad;
      case 'confirm': return w.confirm(n('count'), String(notice.file)) + skipped + bad;
      case 'done': {
        const why = n('failed') || n('notTried') ? WORDS.why[notice.why] : '';
        return w.done(n('changed'), n('same')) + (n('failed') ? w.failed(n('failed')) : '')
          + (n('notTried') ? w.notTried(n('notTried')) : '') + (why ? ' (' + why + ')' : '') + '.' + skipped + bad;
      }
      case 'failed':
        if (notice.doing === 'save') return w.saveFailed;
        if (notice.why === 'file') return w.file(String(notice.words || ''));
        return w[notice.why === 'off' || notice.why === 'read' || notice.why === 'busy' ? notice.why : 'fault'];
      default: return '';
    }
  }

  // the copy's time ("2026-12-14T19:42:05") as a person says the day: "December 14"
  const copyDay = at => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(at || ''));
    const month = m ? WORDS.back.months[Number(m[2]) - 1] : null;
    return month ? month + ' ' + Number(m[3]) : String(at || '');
  };

  // whether the put-back question is open (the rail button's dot)
  const asking = data => !!(data && typeof data === 'object' && data.state === 'read' && data.putBack && typeof data.putBack === 'object' && data.putBack.open);

  // The put-back question as the page shows it, or null without one (data.putBack absent):
  // {state, open, title, lead, had, rows: [{id, name, now, was, group: 'ticked' | 'asked', why?, result?: {words, kind},
  // offered (listed now as ticked or asked), doing}], floor: {heading, note, rows: [{id, name, was, why?}]},
  // status: {words, kind} | null, results, counts}. A run's rows that went are no longer listed by the launcher (they no
  // longer differ): earlier (Map of ID to a row of an earlier view of this question) keeps them on the list with their
  // result.
  function backView(data, earlier) {
    const b = data && typeof data === 'object' ? data.putBack : null;
    if (!b || typeof b !== 'object') return null;
    const W = WORDS.back, groups = b.groups && typeof b.groups === 'object' ? b.groups : {};
    const list = name => Array.isArray(groups[name]) ? groups[name].filter(r => r && Number.isInteger(r.id)) : [];
    const results = Array.isArray(b.results) ? b.results.filter(r => r && Number.isInteger(r.id)) : [];
    const byId = new Map(results.map(r => [r.id, r]));
    const result = r => {
      if (!r) return null;
      if (r.state === 'notSent') return {words: WORDS.notSent(WORDS.why[r.why] || WORDS.whyElse), kind: 'warn'};
      if (r.state === 'same') return {words: W.same, kind: 'ok'};
      if (r.state === 'notTried' || r.state === 'skipped') return {words: W[r.state], kind: 'warn'};
      const notes = saidNotes({state: r.state === 'changed' ? 'putBack' : r.state}, []);
      return notes.length ? notes[0] : null;
    };
    const words = v => v === null || v === undefined ? W.missing : String(v);
    const running = b.state === 'running', doing = running && b.progress ? b.progress.id : null;
    const now = new Map();
    for (const group of ['ticked', 'asked']) for (const r of list(group)) {
      now.set(r.id, {id: r.id, name: String(r.name), now: words(r.now), was: words(r.was), group,
                     why: group === 'asked' ? W.tickIt(WORDS.askWhy[r.id] || WORDS.askWhyElse) : ''});
    }
    // (in the order the launcher lists them; rows of an earlier view that it no longer lists keep their place)
    const order = [];
    for (const [id, r] of earlier instanceof Map ? earlier : []) if (!now.has(id) && byId.has(id)) order.push(Object.assign({}, r, {offered: false}));
    for (const r of now.values()) order.push(Object.assign({}, r, {offered: true}));
    const seen = new Set(order.map(r => r.id));
    for (const r of results) if (!seen.has(r.id)) order.push({id: r.id, name: String(r.name || ''), now: '', was: '', group: 'ticked', why: '', offered: false});
    // (the ones to put back first, then the ones asked about; each in the order of the Floor's menu)
    const at = new Map();
    for (const c of Array.isArray(data.categories) ? data.categories : []) for (const p of c.pages || []) for (const r of p.rows || []) at.set(r.id, at.size);
    const rank = r => (r.group === 'asked' ? 1e6 : 0) + (at.has(r.id) ? at.get(r.id) : 1e5);
    order.sort((x, y) => rank(x) - rank(y));
    const rows = order.map(r => Object.assign(r, {result: result(byId.get(r.id)), doing: r.id === doing && !byId.has(r.id)}));
    const floorRows = list('floor').map(r => ({id: r.id, name: String(r.name), was: words(r.was),
      why: ['later', 'no', 'float'].includes(r.because) ? '' : (W.because[r.because] || W.because.value)}));
    let status = null;
    if (running && b.progress) status = {words: W.running(b.progress.done, b.progress.of), kind: 'busy'};
    else if (b.notice) status = {words: W.notice[b.notice] || WORDS.whyElse, kind: 'warn'};
    else if (b.counts) status = {words: W.counts(b.counts.went, b.counts.ticked - (b.counts.same || 0)), kind: b.counts.notWent ? 'warn' : 'ok'};
    const state = ['asking', 'running', 'done'].includes(b.state) ? b.state : 'asking';
    return {state, open: !!b.open, title: state === 'running' ? W.titleRunning : state !== 'done' ? W.title : b.counts && b.counts.notWent ? W.titlePart : rows.some(r => r.offered) ? W.titleTicked : W.titleDone,
            lead: state === 'asking' ? W.reset : state === 'done' && (floorRows.length || rows.some(r => r.offered)) ? W.leadDone : '', had: W.had(copyDay(b.copyAt)), rows,
            floor: {heading: W.floor, note: W.floorNote, rows: floorRows}, status,
            results: results.map(r => ({id: r.id, name: String(r.name || ''), words: (result(r) || {words: ''}).words}))};
  }

  // the page's answer to the question: Put back with the ticked rows' IDs, or Leave them (Done too); always for this
  // copy (at)
  function backMessage(back, doing, ids) {
    const at = back && back.copyAt;
    if (doing === 'leave') return {do: 'leave', at};
    return {do: 'putBack', ids: (Array.isArray(ids) ? ids : []).filter(Number.isInteger), at};
  }

  function lead(data) {
    return data && data.state === 'read' ? WORDS.read(String(data.readAt || '')) : '';
  }

  // the legend under the settings: what is true of this page (with changing off nothing here changes a setting)
  function footView(data) {
    if (!data || data.state !== 'read') return [];
    return [Object.prototype.hasOwnProperty.call(data, 'changing') ? WORDS.grey : WORDS.onlyFloor, WORDS.dot];
  }

  // {state, lead, empty: [lines] | null, changedOnly: whether the switch is shown, changing: whether rows may be
  // changed here, sections: [{name, ours, changed (how many rows are away from their default), pages: [{name, heading,
  // rows: [{id, name, tag, value, changed, default, notes: [{words, kind}], pick, back}]}]}]}; null without data (no
  // page). pick: the row's control ({kind: 'switch' | 'list', label, choices: [{value, words}], at, disabled}) when it
  // may be changed; back: Put back's change ({id, to, from}) after a change of this launch.
  function settingsView(data, changedOnly) {
    if (!data || typeof data !== 'object') return null;
    const state = ['read', 'off', 'unreadable'].includes(data.state) ? data.state : 'no-answer';
    if (state !== 'read') return {state, lead: '', empty: WORDS[state], changedOnly: false, changing: false, sections: []};
    const sections = [];
    for (const cat of Array.isArray(data.categories) ? data.categories : []) {
      const pages = [];
      const all = Array.isArray(cat.pages) ? cat.pages : [];
      let changed = 0;
      for (const page of all) for (const r of Array.isArray(page.rows) ? page.rows : []) if (r.changed) changed++;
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
          // (two short choices: a switch, both seen at once; more, or long words: a drop-down)
          const kind = choices.length === 2 && choices.map(c => String(c[1])).join('').length < 30 ? 'switch' : 'list';
          let pick = choices.length && !r.locked && choices.some(c => c[0] === r.at)
            ? {kind, label: WORDS.pick(String(r.name)), choices: choices.map(c => ({value: c[0], words: String(c[1])})), at: r.at,
               disabled: !!data.changing || sending}
            : null;
          const range = Array.isArray(r.range) && r.range.length === 2 && r.range.every(Number.isInteger) ? r.range : null;
          if (range && !r.locked && Number.isInteger(r.at)) {
            pick = {kind: 'number', label: WORDS.number(String(r.name), range[0], range[1]), min: range[0], max: range[1], at: r.at,
                    disabled: !!data.changing || sending};
          }
          const allows = n => pick && (pick.kind === 'number' ? Number.isInteger(n) && n >= pick.min && n <= pick.max
                                                             : choices.some(c => c[0] === n));
          const back = pick && r.said && r.said.state === 'changed' && allows(r.said.was) && r.said.was !== r.at
            ? {id: r.id, to: r.said.was, from: r.at} : null;
          return {id: r.id, name: String(r.name), tag: r.ours && !cat.ours ? WORDS.ours : '', value: r.missing ? '–' : String(r.value),
                  changed: !!r.changed, default: String(r.default), notes, pick, back, busy: sending,
                  limits: Array.isArray(r.limits) && r.limits.length === 2 ? WORDS.limits(r.limits[0], r.limits[1]) : ''};
        });
        if (!rows.length) continue;
        // (a category of more than one page names each, as the Floor's menu pages them; our own by their feature)
        pages.push({name: String(page.name), heading: cat.ours ? String(page.name) : all.length > 1 ? WORDS.page(page.name) : '', rows});
      }
      if (pages.length) sections.push({name: String(cat.name), ours: !!cat.ours, changed, pages, pageCount: all.length,
                                       pageNames: all.map(p => String(p.name))});
    }
    // (why the Unbound group is not the build's own list, under the group; not while only the changed ones show)
    const note = !changedOnly && Object.prototype.hasOwnProperty.call(WORDS.unboundNote, String(data.unbound))
      ? WORDS.unboundNote[data.unbound] : '';
    if (note) {
      let ours = sections.find(s => s.ours);
      if (!ours) sections.push(ours = {name: WORDS.unboundName, ours: true, changed: 0, pages: [], pageCount: 0, pageNames: []});
      ours.note = note;
    }
    return {state, lead: lead(data), empty: changedOnly && !sections.length ? [WORDS.noneChanged] : null, changedOnly: true,
            changing: Object.prototype.hasOwnProperty.call(data, 'changing'), sections};
  }

  // Everything on one screen: five columns of groups, as the drawing has them. Ins/Outs is two groups (its first pages
  // and the rest). A group of another name goes in the last column. Changed only: an empty group drops out, the rest
  // keep their column and its order; an empty column drops out. [[{name, note, ours, rows}]]
  const COLUMNS = [[['Ins/Outs', 0]], [['Ins/Outs', 1], ['Displays']], [['Preferences'], ['Unbound']], [['MIDI/Tempo']], [['Footswitches'], ['EXP Pedals']]];
  function columnsView(view) {
    const columns = COLUMNS.map(() => []);
    if (!view || !view.sections) return [];
    for (const s of view.sections) {
      const at = COLUMNS.findIndex(col => col.some(([name]) => name === s.name));
      const split = COLUMNS.some(col => col.some(([name, half]) => name === s.name && half !== undefined)) && s.pageNames.length > 1;
      if (split) {
        const cut = Math.ceil(s.pageNames.length / 2), halves = [s.pageNames.slice(0, cut), s.pageNames.slice(cut)];
        halves.forEach((names, half) => {
          const where = COLUMNS.findIndex(col => col.some(([name, h]) => name === s.name && h === half));
          const rows = s.pages.filter(p => names.includes(p.name)).flatMap(p => p.rows);
          const note = names.length > 1 ? WORDS.pages(names[0], names[names.length - 1]) : WORDS.page(names[0]).toLowerCase();
          if (rows.length) columns[where].push({key: s.name + ':' + half, name: s.name, note, ours: s.ours, rows});
        });
        continue;
      }
      const group = {key: s.name, name: s.name, note: '', ours: s.ours, rows: s.pages.flatMap(p => p.rows)};
      // (our own pages keep their titles, without the group's word in front: "DSP Meter")
      if (s.ours) group.subs = s.pages.map(p => ({heading: p.heading.replace(/^Unbound:\s*/, ''), rows: p.rows}));
      if (s.note) group.why = s.note;
      columns[at < 0 ? columns.length - 1 : at].push(group);
    }
    return columns.filter(col => col.length);
  }

  // The arrangement for the page's room (room: the body's {w, h}; need: what the columns need, measured from a hidden
  // copy without any row's message, {w, hs: [height at each DENSITY]}): {arrangement, density (DENSITY's index),
  // scroll}, or null before either is known.
  // - the width has room for the five columns: the columns, with the loosest rows that fit the height in full;
  // - none fits: the tightest rows, scrolling, as long as at least two thirds of them show (LEAST: below that the list
  //   by group, one group at a time, shows more of each) and the width has a scrollbar's room more;
  // - else the list by group.
  // Both are measured, never the page's own drawing, so the choice never flickers at an edge.
  function choose(room, need) {
    if (!room || !need || !room.w || !need.w) return null;
    const hs = Array.isArray(need.hs) && need.hs.length ? need.hs : [need.h];
    const groups = {arrangement: 'groups', density: 0, scroll: false};
    if (room.w < need.w) return groups;
    const fit = hs.findIndex(h => room.h >= h);
    if (fit >= 0) return {arrangement: 'columns', density: fit, scroll: false};
    const tightest = hs[hs.length - 1];
    if (room.w >= need.w + SCROLLBAR && room.h >= Math.ceil(tightest * LEAST)) return {arrangement: 'columns', density: hs.length - 1, scroll: true};
    return groups;
  }

  // The list by group: [{name, ours, changed (words or ''), pages: [{heading, rows}]}] (Changed only: only the groups
  // that have rows to show)
  function groupsView(view) {
    if (!view || !view.sections) return [];
    return view.sections.map(s => Object.assign({name: s.name, ours: s.ours, changed: s.changed ? WORDS.nChanged(s.changed) : '',
      pages: s.pages.map(p => ({heading: p.heading, rows: p.rows}))}, s.note ? {why: s.note} : null));
  }

  // ---- drawing ------------------------------------------------------------------------------------------------------
  function make(tag, cls, words) {
    const n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (words !== undefined) n.textContent = words;
    return n;
  }
  const attr = (n, k, v) => { n.setAttribute(k, String(v)); return n; };
  const kidsOf = n => Array.from((n && n.children) || []);
  function keyed(n, key) {                                   // (the element of a key: the focus kept across a redraw)
    if (!n) return null;
    if (n._key === key) return n;
    for (const k of kidsOf(n)) { const found = keyed(k, key); if (found) return found; }
    return null;
  }
  const X = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>';

  function Page(send, sendBack) {
    style();
    const el = make('div', 'fst');
    const head = make('div', 'fs-hd'), strip = make('div', 'fs-strip'), body = make('div', 'fs-body'), foot = make('div', 'fs-foot');
    const measure = make('div', 'fs-measure');
    attr(measure, 'aria-hidden', 'true');
    strip.hidden = true;
    el.append(head, strip, body, foot, measure);
    let data = null, only = false, held = null, group = null, forced = null, arrangement = 'columns', need = null;
    let density = 0, scroll = false;
    let shown = '', shownMeasure = '', frame = 'half';
    // the put-back question: shown in place of the settings until "Show all settings" (hidden: the copy's time); the
    // player's ticks, the rows of earlier views (a run's rows that went stay listed), a finished question put away
    let hidden = null, ticks = new Map(), tickFor = null, earlier = new Map(), wasDone = false, putAway = null;
    let dismissed = 0;          // the backup / restore notice read and closed (its seq)
    const api = {el, data: null, onClose: null, onFile: null};
    const ask = change => { if (typeof send === 'function') send(change); };
    api.back = answer => { if (typeof sendBack === 'function' && answer && typeof answer === 'object') sendBack(answer); };

    // (the arrangement and the columns' rows: choose, by the page's own size against what the columns need, measured
    // once per content, so it never flickers at the edge; by hand, the columns still take the rows that fit)
    function fits() {
      const room = {w: body.clientWidth, h: body.clientHeight};
      const got = choose(room, need);
      if (forced === 'columns') {
        const hs = need ? need.hs : [];
        const fit = got ? hs.findIndex(h => room.h >= h) : 0;
        density = fit >= 0 ? fit : hs.length - 1; scroll = fit < 0;
        return 'columns';
      }
      if (forced) { density = 0; scroll = false; return forced; }
      if (!got) return arrangement;
      density = got.density; scroll = got.scroll;
      return got.arrangement;
    }
    const colsClass = () => 'fs-cols fs-d' + density;

    function control(r, wide) {
      if (!r.pick) {
        const v = make('span', 'fs-v', r.value);
        return v;
      }
      const p = r.pick, id = r.id, at = p.at;
      if (p.kind === 'number') {
        // (written when the box is left or Enter is pressed; anything but a whole number in the range goes back)
        const box = make('input', 'fs-num');
        box.type = 'number';
        attr(box, 'aria-label', p.label);
        attr(box, 'min', p.min); attr(box, 'max', p.max); attr(box, 'step', 1);
        box.title = p.label;
        box.value = String(at);
        box.disabled = p.disabled;
        box._key = 'pick:' + id;
        box.onchange = () => {
          const to = Number(box.value);
          if (box.value !== '' && Number.isInteger(to) && to >= p.min && to <= p.max && to !== at) { held = box._key; ask({id, to, from: at}); }
          else box.value = String(at);
        };
        return box;
      }
      if (p.kind === 'switch') {
        const seg = make('div', 'fs-seg');
        attr(seg, 'role', 'radiogroup'); attr(seg, 'aria-label', String(r.name));
        if (p.disabled) attr(seg, 'aria-disabled', 'true');
        const radios = p.choices.map(c => {
          const b = make('button', '', c.words);
          b.type = 'button';
          attr(b, 'role', 'radio'); attr(b, 'aria-checked', c.value === at);
          attr(b, 'tabindex', c.value === at ? '0' : '-1');
          if (p.disabled) attr(b, 'aria-disabled', 'true');
          b._key = 'pick:' + id + ':' + c.value;
          b.onclick = () => { if (!p.disabled && c.value !== at) { held = b._key; ask({id, to: c.value, from: at}); } };
          return b;
        });
        // (arrow keys move along the group and pick, as a radio group does; Tab goes in and out at the picked one)
        radios.forEach((b, k) => {
          b.onkeydown = e => {
            const step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
            if (!step) return;
            e.preventDefault();
            if (p.disabled) return;
            const next = radios[(k + step + radios.length) % radios.length];
            if (next.focus) next.focus();
            next.onclick();
          };
        });
        seg.append(...radios);
        return seg;
      }
      // (a native drop-down: its list, keyboard and screen reader are the system's; the Floor's own words)
      const pick = make('select', 'fs-sel');
      attr(pick, 'aria-label', p.label);
      for (const c of p.choices) {
        const option = make('option', '', c.words);
        option.value = String(c.value);
        if (c.value === at) option.selected = true;
        pick.append(option);
      }
      pick.value = String(at);
      pick.disabled = p.disabled;
      pick._key = 'pick:' + id;
      pick.onchange = () => { const to = Number(pick.value); if (Number.isInteger(to) && to !== at) { held = pick._key; ask({id, to, from: at}); } };
      return pick;
    }

    function row(r, wide, bare) {
      const line = make('div', 'fs-r'), name = make('span', 'fs-n');
      line._id = r.id;
      if (r.busy) attr(line, 'aria-busy', 'true');
      if (r.changed) {
        const dot = make('i', 'fs-dot');
        attr(dot, 'role', 'img'); attr(dot, 'aria-label', WORDS.notDefault(WORDS.byDefault(r.default)));
        dot.title = WORDS.byDefault(r.default);
        name.append(dot);
      }
      name.append(make('span', '', r.name));
      if (r.tag) name.append(make('small', '', r.tag));
      if (r.limits) name.append(make('em', 'fs-limits', r.limits));
      line.append(name, control(r, wide));
      // the line under the row: (the list by group) its default, left; what happened, right
      const left = wide ? r.notes.filter(n => n.kind === 'def') : [];
      const right = r.notes.filter(n => n.kind !== 'def');
      if (!bare && (left.length || right.length || r.back)) {
        const say = make('div', 'fs-say'), l = make('span'), rt = make('span');
        for (const n of left) l.append(make('span', 'fs-' + n.kind, n.words));
        for (const n of right) rt.append(make('span', 'fs-' + n.kind, n.words));
        if (r.back) {
          const back = make('button', 'fs-link', WORDS.putBack), change = r.back;
          back.type = 'button';
          back.disabled = !!(r.pick && r.pick.disabled);
          back._key = 'back:' + change.id;
          attr(back, 'aria-label', WORDS.putBack + ' ' + r.name);
          back.onclick = () => { held = 'pick:' + change.id + (r.pick.kind === 'switch' ? ':' + change.to : ''); ask(change); };
          rt.append(back);
        }
        attr(say, 'role', 'status');
        say.append(l, rt);
        line.append(say);
      }
      return line;
    }

    // (bare: without the lines under the rows, for the measure: a message never makes the page change its arrangement)
    function columnsEl(view, bare) {
      const grid = make('div', colsClass());
      grid._key = 'scroll:cols';
      for (const col of columnsView(view)) {
        const c = make('div', 'fs-col');
        for (const g of col) {
          const sec = make('section', 'fs-g' + (g.ours ? ' fs-ub' : '')), h = make('h4', '', g.name);
          if (g.note) h.append(make('small', '', g.note));
          sec.append(h);
          for (const sub of g.subs || [{heading: '', rows: g.rows}]) {
            if (sub.heading) sec.append(make('h5', '', sub.heading));
            sec.append(...sub.rows.map(r => row(r, false, bare)));
          }
          if (g.why) sec.append(make('p', 'fs-unote', g.why));
          c.append(sec);
        }
        grid.append(c);
      }
      return grid;
    }

    function groupsEl(view) {
      const groups = groupsView(view);
      if (!groups.some(g => g.name === group)) group = groups.length ? groups[0].name : null;
      const split = make('div', 'fs-split'), list = make('div', 'fs-groups'), pages = make('div', 'fs-pages');
      attr(list, 'role', 'tablist'); attr(list, 'aria-label', WORDS.groups); attr(list, 'aria-orientation', 'vertical');
      const tabs = groups.map(g => {
        const tab = make('button', g.ours ? 'fs-ub' : '');
        tab.type = 'button';
        tab.append(make('span', '', g.name));
        if (g.changed) tab.append(make('i', '', g.changed));
        attr(tab, 'role', 'tab'); attr(tab, 'aria-selected', g.name === group); attr(tab, 'tabindex', g.name === group ? '0' : '-1');
        tab.id = 'fs-tab-' + g.name.replace(/[^A-Za-z0-9]+/g, '-');
        attr(tab, 'aria-controls', 'fs-tabpanel');
        tab._key = 'group:' + g.name;
        tab.onclick = () => { if (group !== g.name) { group = g.name; held = tab._key; draw(true); } };
        return tab;
      });
      tabs.forEach((tab, k) => {
        tab.onkeydown = e => {
          const step = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key];
          if (!step) return;
          e.preventDefault();
          tabs[(k + step + tabs.length) % tabs.length].onclick();
        };
      });
      list.append(...tabs);
      pages.id = 'fs-tabpanel';
      attr(pages, 'role', 'tabpanel');
      pages._key = 'scroll:groups';
      const picked = groups.find(g => g.name === group);
      if (picked) {
        attr(pages, 'aria-labelledby', 'fs-tab-' + picked.name.replace(/[^A-Za-z0-9]+/g, '-'));
        if (picked.why) pages.append(make('p', 'fs-unote', picked.why));
        const grid = make('div', 'fs-pgrid');
        for (const p of picked.pages) {
          const box = make('div');
          if (p.heading) box.append(make('h5', '', p.heading));
          box.append(...p.rows.map(r => row(r, true)));
          grid.append(box);
        }
        pages.append(grid);
      }
      split.append(list, pages);
      return split;
    }

    function backRows(v, open, running, locked) {
      const list = make('div', 'fs-plist');
      attr(list, 'role', 'list');
      for (const r of v.rows) {
        const line = make('div', 'fs-pr' + (r.doing ? ' fs-doing' : '')), label = make('label');
        attr(line, 'role', 'listitem');
        const tick = make('input', 'fs-ck');
        tick.type = 'checkbox';
        const can = open && !running && r.offered && !locked.has(r.id);
        // (while a run goes, the rows it was given stay ticked, greyed)
        tick.checked = !!ticks.get(r.id) && (can || (running && r.offered));
        tick.disabled = !can;
        tick._key = 'tick:' + r.id;
        tick.id = 'fs-tick-' + r.id;
        if (!r.offered && r.result) tick.hidden = true;           // (it went, or already had it: nothing to tick)
        tick.onchange = () => { ticks.set(r.id, !!tick.checked); held = tick._key; draw(true); };
        const words = make('span'), name = make('span', '', r.name);
        words.append(name);
        if (r.result) words.append(make('small', 'fs-' + r.result.kind, r.result.words));
        else if (r.doing) words.append(make('small', 'fs-busy', WORDS.back.doing));
        else if (r.why) words.append(make('small', 'fs-why', r.why));
        const now = make('span', 'fs-now', r.now), arrow = make('span', 'fs-ar', r.was ? '→' : ''), was = make('span', 'fs-was', r.was);
        attr(arrow, 'aria-label', WORDS.back.arrow);
        label.append(tick, words, now, arrow, was);
        attr(label, 'for', tick.id);
        line.append(label);
        list.append(line);
      }
      return list;
    }

    function backEl(v, locked) {
      const open = v.open, running = v.state === 'running', done = v.state === 'done';
      const box = make('div', 'fs-back'), left = make('div'), right = make('div');
      left.append(make('h4', '', v.had), backRows(v, open, running, locked));
      const count = v.rows.filter(r => open && r.offered && !locked.has(r.id) && ticks.get(r.id)).length;
      const acts = make('div', 'fs-acts');
      const putBack = make('button', 'fs-btn pri', WORDS.back.putBack(running && data.putBack.progress ? data.putBack.progress.of : count));
      putBack.type = 'button';
      putBack._key = 'act:putBack';
      putBack.disabled = running || !open || !count;
      putBack.onclick = () => {
        const ids = v.rows.filter(r => r.offered && !locked.has(r.id) && ticks.get(r.id)).map(r => r.id);
        if (ids.length) { held = 'act:putBack'; api.back(backMessage(data.putBack, 'putBack', ids)); }
      };
      if (done) {
        // (after a run: one Done, which answers as Leave them; Put back again only for rows ticked to try again)
        const finish = make('button', 'fs-btn', WORDS.back.done);
        finish.type = 'button';
        finish._key = 'act:done';
        finish.onclick = () => {
          if (open) api.back(backMessage(data.putBack, 'leave'));
          putAway = JSON.stringify([data.putBack.copyAt, data.putBack.results]);
          draw(true);
        };
        acts.append(finish);
        if (count) acts.append(putBack);
      } else {
        const leave = make('button', 'fs-btn', WORDS.back.leave);
        leave.type = 'button';
        leave._key = 'act:leave';
        leave.disabled = running || !open;
        leave.onclick = () => { held = null; api.back(backMessage(data.putBack, 'leave')); };
        acts.append(putBack, leave);
      }
      if (v.status) { const s = make('span', 'fs-' + v.status.kind, v.status.words); attr(s, 'role', 'status'); acts.append(s); }
      left.append(acts);
      if (v.floor.rows.length) {
        right.append(make('h4', '', v.floor.heading), make('p', '', v.floor.note));
        for (const r of v.floor.rows) {
          const line = make('div', 'fs-self'), words = make('span', '', r.name);
          if (r.why) words.append(make('small', '', r.why));
          line.append(words, make('b', '', r.was));
          right.append(line);
        }
      }
      box.append(left, right);
      const scroller = make('div', 'fs-backbody');
      scroller._key = 'scroll:back';
      scroller.append(box);
      return scroller;
    }

    // the locked rows (a change whose end is not known takes no more this launch): never ticked
    const lockedIds = () => {
      const out = new Set();
      for (const c of (data && Array.isArray(data.categories) ? data.categories : [])) for (const p of c.pages || []) for (const r of p.rows || []) if (r.locked) out.add(r.id);
      return out;
    };

    // the question's own memory: the ticks (Put these back ticked, the asked ones not) for each new question; after a
    // run's results, nothing ticked (a row that did not go may be ticked again)
    function remember() {
      const b = data && data.state === 'read' && data.putBack && typeof data.putBack === 'object' ? data.putBack : null;
      if (!b) { tickFor = null; earlier = new Map(); wasDone = false; return null; }
      if (tickFor !== b.copyAt) {
        tickFor = b.copyAt; ticks = new Map(); earlier = new Map(); wasDone = false; hidden = null;
        for (const r of (b.groups && b.groups.ticked) || []) ticks.set(r.id, true);
      }
      const done = b.state === 'done';
      if (done && !wasDone) ticks = new Map();
      wasDone = done;
      const v = backView(data, earlier);
      for (const r of v.rows) if (r.offered || !earlier.has(r.id)) earlier.set(r.id, {id: r.id, name: r.name, now: r.now, was: r.was, group: r.group, why: r.why});
      return v;
    }

    function headEl(title, small, extra) {
      const kids = [];
      if (frame !== 'full') kids.push(make('h3', '', title));
      if (small) { const s = make('small', '', small); kids.push(s); }
      kids.push(make('span', 'fs-sp'), ...extra);
      if (frame !== 'full') {
        const x = make('button', 'fs-btn x');
        x.type = 'button';
        x.innerHTML = X;
        attr(x, 'aria-label', WORDS.close); x.title = WORDS.closeTitle;
        x._key = 'close';
        x.onclick = () => { if (typeof api.onClose === 'function') api.onClose(); };
        kids.push(x);
      }
      head.replaceChildren(...kids);
    }

    function draw(force) {
      const v = settingsView(data, only);
      const back = v && v.state === 'read' ? remember() : (remember(), null);
      const backKey = back ? JSON.stringify([data.putBack.copyAt, data.putBack.results]) : null;
      const showBack = !!back && hidden !== data.putBack.copyAt && putAway !== backKey;
      // (what the columns need: measured from a hidden copy, only when what they hold changes)
      // (not while the page is out of sight: nothing has a size there; measured when it shows)
      if (v && v.sections.length && !showBack && el.isConnected && body.clientWidth) {
        const mkey = JSON.stringify([data, only, frame]);
        if (mkey !== shownMeasure) {
          measure.replaceChildren(columnsEl(v, true));
          const grid = measure.firstChild || measure.children[0];
          if (grid && grid.offsetWidth) {
            // (its height at each row height; the width is the same at all of them)
            const w = Math.ceil(grid.offsetWidth), hs = DENSITY.map((_, d) => { grid.className = 'fs-cols fs-d' + d; return Math.ceil(grid.offsetHeight); });
            need = {w, h: hs[0], hs}; shownMeasure = mkey;
          }
          measure.replaceChildren();
        }
      }
      arrangement = fits();
      const key = JSON.stringify([data, only, arrangement, arrangement === 'groups' ? group : '', showBack, hidden, putAway, [...ticks], frame, dismissed]);
      if (!force && key === shown) {
        // (only the room changed: the columns' rows change in place; nothing is drawn again, the focus stays)
        const grid = arrangement === 'columns' ? keyed(body, 'scroll:cols') : null;
        if (grid && grid.className !== colsClass()) grid.className = colsClass();
        return;
      }
      shown = key;
      // (the focus and the scrolled place, kept across the redraw)
      const active = doc.activeElement;
      const inside = active && active !== doc.body && (typeof el.contains === 'function' ? el.contains(active) : false);
      // (what was just clicked or keyed asks for its own focus back (held); else the focus stays where it is)
      let focusKey = held && (!active || active === doc.body || inside) ? held : inside && active._key ? active._key : null;
      const scrolled = {};
      for (const k of ['scroll:cols', 'scroll:groups', 'scroll:back']) { const s = keyed(body, k); if (s) scrolled[k] = s.scrollTop; }

      foot.replaceChildren();
      strip.hidden = true;
      if (!v) { head.replaceChildren(); body.replaceChildren(); el.hidden = false; return finish(); }
      if (showBack) {
        const all = make('button', 'fs-link', WORDS.back.showAll);
        all.type = 'button'; all._key = 'showAll';
        all.onclick = () => { hidden = data.putBack.copyAt; held = 'reopen'; draw(true); };
        headEl(back.title, back.lead, [all]);
        body.replaceChildren(backEl(back, lockedIds()));
        return finish();
      }
      const extra = [];
      const files = v.state === 'read' && data.files && typeof data.files === 'object' && data.unbound === 'table' ? data.files : null;
      const fileButton = (words, title, kind) => {
        const b = make('button', 'fs-btn', words);
        b.type = 'button'; b.title = title; b._key = 'file:' + kind;
        b.disabled = !!data.changing || !!(files.notice && files.notice.state === 'running');
        b.onclick = () => { if (!b.disabled && typeof api.onFile === 'function') api.onFile(kind); };
        return b;
      };
      if (files) {
        extra.push(fileButton(WORDS.backup, WORDS.backupTitle, 'settingsSave'));
        if (files.restore) extra.push(fileButton(WORDS.restore, WORDS.restoreTitle, 'settingsOpen'));
      }
      if (v.changedOnly) {
        const sw = make('button', 'fs-btn', WORDS.changedOnly);
        sw.type = 'button';
        attr(sw, 'aria-pressed', only);
        sw._key = 'only';
        sw.onclick = () => { only = !only; held = 'only'; draw(true); };
        extra.push(sw);
      }
      headEl(WORDS.title, v.lead, extra);
      if (v.lead) head.children[frame === 'full' ? 0 : 1].title = WORDS.readMore;
      if (back && back.open) {
        // (the question put aside: a strip brings it back)
        const reopen = make('button', 'fs-link', WORDS.back.open);
        reopen.type = 'button'; reopen._key = 'reopen';
        reopen.onclick = () => { hidden = null; held = 'showAll'; draw(true); };
        strip.replaceChildren(make('i', 'fs-dot'), make('span', '', back.state === 'done' ? WORDS.back.stripDone : WORDS.back.strip), reopen);
        strip.hidden = false;
      }
      strip.className = 'fs-strip';
      const notice = files && files.notice;
      if (notice && notice.seq !== dismissed && filesWords(notice)) {
        // (the question's strip comes first; a backup or restore is said otherwise)
        if (strip.hidden || notice.state === 'confirm') {
          const words = make('span', '', filesWords(notice));
          attr(words, 'role', 'status');
          const ok = make('button', 'fs-btn', WORDS.dismiss);
          ok.type = 'button'; ok._key = 'filesOk';
          ok.onclick = () => { dismissed = notice.seq; draw(true); };
          strip.className = 'fs-strip fs-files';
          const answer = (label, key, doing) => {
            const b = make('button', 'fs-btn' + (doing === 'restore' ? ' pri' : ''), label);
            b.type = 'button'; b._key = key;
            b.onclick = () => { dismissed = notice.seq; api.back({do: doing, seq: notice.seq}); draw(true); };
            return b;
          };
          strip.replaceChildren(words, ...(notice.state === 'running' ? [] : notice.state === 'confirm'
            ? [answer(WORDS.files.yes, 'filesYes', 'restore'), answer(WORDS.files.no, 'filesNo', 'cancel')] : [ok]));
          strip.hidden = false;
        }
      }
      if (v.empty) {
        const box = make('div', 'fs-empty');
        box.append(...v.empty.map(words => make('p', '', words)));
        body.replaceChildren(box);
      } else body.replaceChildren(arrangement === 'groups' ? groupsEl(v) : columnsEl(v));
      if (v.state === 'read') {
        const [grey, dot] = footView(data), legend = make('span');
        legend.append(make('i', 'fs-dot'), make('span', '', dot));
        foot.append(make('span', '', grey), legend);
      }
      return finish();

      function finish() {
        for (const [k, top] of Object.entries(scrolled)) { const s = keyed(body, k); if (s) s.scrollTop = top; }
        if (focusKey) {
          // (after a run the focus goes from Put back to Done)
          const n = (focusKey === 'act:putBack' && keyed(el, 'act:done')) || keyed(el, focusKey);
          if (n && !n.disabled && typeof n.focus === 'function') { n.focus({preventScroll: true}); if (focusKey === held) held = null; }
        }
      }
    }

    api.set = next => {
      data = next && typeof next === 'object' ? next : null;
      api.data = data;
      draw(false);
    };
    // (tests and the full view: the arrangement chosen by hand; null: by the page's size)
    api.arrange = name => { forced = name === 'columns' || name === 'groups' ? name : null; draw(false); };
    api.frame = name => { frame = name === 'full' ? 'full' : 'half'; draw(false); };
    api.arrangement = () => arrangement;
    api.need = () => need;
    api.fit = () => ({arrangement, density: arrangement === 'columns' ? density : 0, scroll: arrangement === 'columns' && scroll});
    // (a new size: measured if it was not yet, and the arrangement chosen again; nothing is drawn when neither changes)
    if (typeof ResizeObserver === 'function') new ResizeObserver(() => draw(false)).observe(body);
    draw(true);
    return api;
  }

  const out = {WORDS, settingsView, columnsView, groupsView, choose, footView, lead, Page, backView, backMessage, asking, filesWords};
  if (typeof window !== 'undefined') window.FloorSettings = out;
  if (typeof module !== 'undefined' && module.exports) module.exports = out;
})();
