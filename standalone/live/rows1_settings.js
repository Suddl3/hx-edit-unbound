// Stage 3: footswitch assign, the Floor's settings, looks, preferences, tempo.
'use strict';
const fs = require('fs'), path = require('path');

const isAmp = b => /^HD2_(Amp|Preamp|Drive|Dist)/.test(b.model);
const openSettings = async (run, tab = 'Unbound') => {
  await run.drawer(7);
  await run.until('the settings', run.w, () => document.querySelector('#tool .fs-r, #tool [id^=fs-tab-]'));
  const found = run.w.locator('#fs-tab-' + tab);        // (a wide window shows every group in columns: no tabs)
  if (await found.count()) await found.click();
  await run.until('the rows of ' + tab, run.w, () => document.querySelector('#tool .fs-r'));
};
// (the made-up Floor's Beats; on a real one the beats may be the preset's own, so a setting of the unit alone)
const NAME = run => run.FAKE ? 'Change Beats' : 'Change Metronome Hold Time';
const beats = run => run.w.locator(`#tool select[aria-label="${NAME(run)}"]`);
const another = run => beats(run).evaluate(e => [...e.options].map(o => o.value).find(v => v !== e.value));

// A change that is stored is put back though the part fails (undo: a no-op once it is back).
const stored = async (change, back) => { try { await change(); } finally { await back(); } };
const putBeats = async (run, was) => {
  await openSettings(run);
  if (await beats(run).inputValue() === was) return;
  await beats(run).selectOption({value: was});
  await run.until('Beats put back', run.w, ([t, n]) => document.querySelector(`#tool select[aria-label="${n}"]`).value === t, [was, NAME(run)]);
};

async function s301(run, part) {
  const {w} = run;
  const amp = await run.pick(isAmp, 'an amp or a drive');
  await run.tab('Bypass and controllers');
  const pick = w.locator('#insp select.pick').first();
  const at = () => w.evaluate(() => state.assign && state.assign.footswitch.index);
  const is = n => run.until('footswitch ' + n, w, k => state.assign && state.assign.footswitch.index === k, n);
  const had = await at();
  const [first, second] = [8, 9, 10].filter(n => n !== had);
  await part('a footswitch is assigned', async () => { await pick.selectOption(String(first)); await is(first); });
  await part('it is changed to another', async () => { await pick.selectOption(String(second)); await is(second); });
  await part('its colour, label and Momentary', async () => {
    await w.locator('#insp .seg button', {hasText: 'Momentary'}).click();
    await run.until('momentary', w, () => state.assign.footswitch.momentary === true);
    await w.locator('#insp input.pick').fill('ROWS');
    await run.press('Enter');
    await run.until('the label', w, () => state.assign.footswitch.label === 'ROWS');
  });
  await part('it is removed', async () => {
    await pick.selectOption('0');                       // "No footswitch"
    await run.until('no footswitch', w, () => state.assign.footswitch.index === undefined);
  });
  await part('Undo takes every step back', async () => {
    for (let n = 0; n < 8 && await w.evaluate(() => state.undo && state.undoAt > 0); n++) {
      const before = await w.evaluate(() => state.undoAt);
      await run.undo();
      await run.until('one step', w, b => state.undoAt !== b, before);
    }
    await run.select(amp);
    await run.until('as it was', w, h => state.assign && (state.assign.footswitch.index || 0) === h, had || 0);
  });
}

async function s307(run, part) {
  const {w} = run;
  await part('every page of the settings is read', async () => {
    await openSettings(run);
    const tabs = await w.locator('#tool [id^=fs-tab-]').evaluateAll(all => all.map(t => t.id));
    if (!tabs.length) {                                   // (in columns: every group is there at once)
      const groups = await w.evaluate(() => options.floorSettings.categories.map(c => c.name));
      const shown = (await w.locator('#tool').innerText()).toLowerCase(), gone = groups.filter(g => !shown.includes(g.toLowerCase()));
      run.sure(groups.length >= 6 && !gone.length, 'groups not shown: ' + gone.join());
    }
    for (const id of tabs) {
      await w.locator('#' + id).click();
      await run.until('rows of ' + id, w, () => document.querySelector('#tool .fs-r'), undefined, 3000);
    }
  });
  await part('a setting is changed and put back', async () => {
    if (!run.STORE) run.leave('needs --store');
    await openSettings(run);
    const was = await beats(run).inputValue(), to = await another(run);
    await stored(async () => {
      await beats(run).selectOption({value: to});
      await run.until('the Floor confirms it', w, ([t, n]) => document.querySelector(`#tool select[aria-label="${n}"]`).value === t &&
                      /Changed\. It was/.test(document.querySelector('#tool').innerText), [to, NAME(run)]);
    }, () => putBeats(run, was));
  });
  await part('a setting changed at the unit shows', async () => run.leave(run.FAKE ? 'the made-up unit\'s settings are the test rig\'s (tests/test_area_settings.py)'
                                                                                 : 'needs a foot at the unit'));
}

async function s309(run, part) {
  const {w} = run, file = path.join(run.OUT, 'unbound-settings.json');
  fs.rmSync(file, {force: true});
  await part('Back up writes the file', async () => {
    await openSettings(run);
    await run.app.evaluate(({app}, f) => { app.savePath = f; app.openPath = f; }, file);
    await w.locator('#tool button', {hasText: 'Back up Unbound'}).click();
    await run.wait('the file', async () => fs.existsSync(file) && fs.statSync(file).size > 20);
    await run.until('it says so', w, () => /saved|backed up/i.test(document.querySelector('#tool').innerText));
  });
  const restore = async () => {
    await w.locator('#tool button', {hasText: 'Restore Unbound'}).click();
    await run.until('asked first', w, () => [...document.querySelectorAll('#tool button')].some(b => /^(Restore|Cancel)$/.test(b.innerText.trim()))
                    || /nothing to restore|already/i.test(document.querySelector('#tool').innerText));
  };
  await part('Restore asks before it writes, or says there is nothing to do', async () => {
    await openSettings(run);
    await restore();
    const cancel = w.locator('#tool button', {hasText: /^Cancel$/});
    if (await cancel.count()) await cancel.first().click();
  });
  await part('Restore puts a changed setting back', async () => {
    if (!run.STORE) run.leave('needs --store');
    await openSettings(run);
    const was = await beats(run).inputValue(), to = await another(run);
    await stored(async () => {
      await beats(run).selectOption({value: to});
      await run.until('changed', w, ([t, n]) => document.querySelector(`#tool select[aria-label="${n}"]`).value === t &&
                      /Changed\. It was/.test(document.querySelector('#tool').innerText), [to, NAME(run)]);
      await restore();
      await w.locator('#tool button', {hasText: /^Restore$/}).click();
      await run.until('the old value', w, ([t, n]) => document.querySelector(`#tool select[aria-label="${n}"]`).value === t, [was, NAME(run)]);
    }, () => putBeats(run, was));
  });
}

async function s310(run, part) {
  const {w} = run;
  await part('after an install the editor asks, and puts the settings back', async () => {
    if (!run.FAKE) run.leave('needs a firmware install');
    if (!run.STORE) run.leave('needs --store');
    await openSettings(run);
    // (an ordinary setting at the Floor's default, on the first page that has one: the made-up install sets it back there)
    let found = null, tab = null;
    const ids = await w.locator('#tool [id^=fs-tab-]').evaluateAll(all => all.map(t => t.id));
    for (const id of ids.length ? ids : [null]) {
      if (id) await w.locator('#' + id).click();
      found = await w.evaluate(() => {
        const rows = options.floorSettings.categories.flatMap(c => c.pages.flatMap(p => p.rows));
        for (const select of document.querySelectorAll('#tool select.fs-sel')) {
          const label = select.getAttribute('aria-label'), row = rows.find(r => 'Change ' + r.name === label && r.id < 200 && !r.changed);
          if (row) return {label, id: row.id, was: select.value, to: [...select.options].find(o => o.value !== select.value).value};
        }
      });
      if (found) { if (id) tab = id.slice('fs-tab-'.length); break; }
    }
    run.sure(found, 'no setting with a list at its default');
    const pick = () => run.w.locator(`#tool select[aria-label="${found.label}"]`);
    const shows = v => run.until(found.label + ' ' + v, w, ([l, t]) => document.querySelector(`#tool select[aria-label="${l}"]`)?.value === t, [found.label, v]);
    await pick().selectOption({value: found.to});
    await run.until('changed', w, () => /Changed\. It was/.test(document.querySelector('#tool').innerText));
    await run.foot('install', [[found.id, Number(found.was)]]);
    await run.until('the question', w, () => [...document.querySelectorAll('#tool button')].some(b => /^Put back \d+ setting/.test(b.innerText.trim())), undefined, 9000);
    await w.locator('#tool button', {hasText: /^Put back \d+ setting/}).click();
    await run.until('done', w, () => [...document.querySelectorAll('#tool button')].some(b => b.innerText.trim() === 'Done'), undefined, 9000);
    await w.locator('#tool button', {hasText: /^Done$/}).click();
    await openSettings(run, tab);
    await shows(found.to);
    await pick().selectOption({value: found.was});
    await shows(found.was);
  });
}

async function openLook(run) {
  // (for 2.5 s after a load the page takes a step for the load's own unless it is one of its EDIT_ASKS, which a look is not)
  await run.until('the load has settled', run.w, () => !savedMark.settle || Date.now() > savedMark.settle);
  await run.drawer(4);
  await run.until('Floor look', run.w, () => /^Floor look/.test(document.querySelector('#tool').innerText.trim()));
}

async function s311(run, part) {
  const {w} = run;
  const marked = on => run.until(on ? 'a draft: the preset is marked' : 'no mark', w, m => !document.getElementById('edited').hidden === m, on);
  const scope = name => w.locator('#tool button', {hasText: new RegExp('^' + name)}).first();
  const scene = name => w.locator('#tool button', {hasText: new RegExp('^' + name + '$')}).first();
  const says = (name, words) => run.until(name + ' says ' + words, w, ([n, t]) =>
    [...document.querySelectorAll('#tool button')].find(b => b.innerText.startsWith(n)).innerText.includes(t), [name, words]);
  for (const [name, what] of [['This block', 'the block\'s own look'], ['Whole preset', 'the preset\'s scene']]) {
    await part(what + ' is a draft, and Undo takes it away', async () => {
      await run.pick(isAmp, 'an amp or a drive');
      await openLook(run);
      await scope(name).click();
      await scene('Studio Desk').click();
      await says(name, 'Studio Desk'); await marked(true);
      await run.undo();
      await marked(false);
      await run.until('gone', w, n => !/Studio Desk/.test([...document.querySelectorAll('#tool button')].find(b => b.innerText.startsWith(n)).innerText), name);
    });
  }
  await part('Save keeps a draft', async () => {
    if (!run.STORE || !run.FAKE) run.leave('needs --store and the made-up Floor: it saves the player\'s preset');
    await run.pick(isAmp, 'an amp or a drive');
    await openLook(run);
    await scope('This block').click();
    await scene('Studio Desk').click(); await says('This block', 'Studio Desk'); await marked(true);
    await stored(async () => {
      await run.press('Control+s'); await marked(false);
      await run.load(run.start.number === 0 ? 1 : run.start.number - 1);
      await run.load(run.start.number);
      await run.pick(isAmp, 'an amp or a drive'); await openLook(run);
      await says('This block', 'Studio Desk');
    }, async () => {
      await run.pick(isAmp, 'an amp or a drive'); await openLook(run);
      await scope('This block').click();
      const follow = w.locator('#tool button', {hasText: /^Follow the/}).first();
      await follow.click(); await says('This block', 'Follows');
      if (await w.evaluate(() => !document.getElementById('edited').hidden)) { await run.press('Control+s'); await marked(false); }
    });
  });
  await part('the category default is kept at once', async () => {
    if (!run.STORE) run.leave('needs --store (it goes to the Floor)');
    await run.pick(isAmp, 'an amp or a drive');
    await openLook(run);
    await scope('Every amp').click();
    const now = (await scope('Every amp').innerText()).split('\n')[1].split('·')[0].trim();
    await stored(async () => {
      await scene('Studio Desk').click(); await says('Every amp', 'Studio Desk'); await marked(false);
    }, async () => {
      await openLook(run); await scope('Every amp').click();
      await scene(now).click(); await says('Every amp', now);
    });
  });
}

async function s313(run, part) {
  await part('the editor names and pictures gear the way the Floor does', async () => {
    await openSettings(run);
    const row = await run.w.evaluate(() => options.floorSettings.categories.flatMap(c => c.pages.flatMap(p => p.rows))
      .filter(r => /model names|real/i.test(r.name || r.label || '')).map(r => r.id)[0]);
    if (row === undefined) run.leave(run.FAKE ? 'the made-up Floor has no Model Names setting and no picture store'
      : 'this firmware lists no Model Names setting');
    await run.w.locator('#menuButton').click();
    const note = await run.w.locator('#menu').innerText();
    await run.press('Escape');
    run.sure(/follow your Floor/i.test(note), 'the menu does not say the names follow the Floor');
    run.leave('which names and pictures are shown beside what the Floor says it has: gear1.js');
  });
}

async function x09(run, part) {
  await part('Reset Block Values puts a changed knob back, one Undo brings the change back', async () => {
    const block = await run.pick(isAmp, 'an amp or a drive');
    const values = () => run.w.evaluate(() => JSON.stringify(state.values));
    const reset = run.w.locator('button[aria-label="Reset block values"]:visible');
    const chain = await run.chain();
    // (the preset's own values may be the model's already: the first reset makes sure of them, a knob is turned, then reset again)
    await reset.click();
    await run.w.waitForTimeout(700);
    const model = await values();
    const knob = run.w.locator('#insp .knob:visible').first();
    await run.drag(run.w, knob, 25);
    await run.wait('a knob turned', async () => await values() !== model);
    await run.w.waitForTimeout(700);                     // (the turn is one step of Undo by then)
    const turned = await values();
    await reset.click();
    await run.wait('the model\'s values', async () => await values() === model);
    await run.undoKey('Control+z');
    await run.wait('one Undo: the turned knob', async () => await values() === turned);
    await run.chainIs('the same blocks', chain);
    run.sure((await run.view()).selected === block.id, 'another block is selected');
  }, 20000);
}

async function x13(run, part) {
  await part('the window\'s title says the Floor and its firmware', async () => {
    const title = await run.app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().map(w => w.getTitle()).find(t => /Floor/.test(t)));
    run.sure(/^HX Unbound - .+ connected, firmware: HX Unbound$/.test(title), 'title: ' + title);
  });
}

async function x02(run, part) {
  await part('the Preferences window: preset numbers as 000 or 01A, at once and after a restart', async () => {
    const open = async () => { await run.menu('preferences'); const p = await run.page('prefs.html'); await p.locator('#rows .item').first().waitFor(); return p; };
    const shut = async p => { await p.keyboard.press('Escape'); await run.until('closed', p, () => document.getElementById('window').hidden); };
    const box = p => p.locator('.item', {has: p.locator('label', {hasText: /^Preset numbers$/})}).locator('select');
    const shown = () => run.w.locator('#presetButton').innerText();
    let prefs = await open();
    const was = await box(prefs).inputValue(), before = await shown();
    const other = (await box(prefs).locator('option').evaluateAll(all => all.map(o => o.value))).find(v => v !== was);
    await box(prefs).selectOption(other);
    await run.wait('the other numbers', async () => await shown() !== before);
    const after = await shown();
    await shut(prefs);
    await run.restart();
    await run.wait('still the other numbers', async () => await shown() === after);
    prefs = await open();
    run.sure(await box(prefs).inputValue() === other, 'the window forgot it');
    await box(prefs).selectOption(was);
    await run.wait('as before', async () => await shown() === before);
    await shut(prefs);
  }, 40000);
  await part('"Real gear names" applies at the next start, and back', async () => {
    const amp = async () => {
      await run.pick(isAmp, 'an amp or a drive');        // (the panel says the name the page shows)
      return run.w.locator('#insp h4').first().innerText();
    };
    const flip = async () => {
      await run.w.locator('#menuButton').click();
      const item = run.w.locator('#menu button', {hasText: 'Real gear names'});
      if (/follow your Floor/.test(await item.innerText())) {
        await run.press('Escape');
        run.leave('the Floor\'s own Model Names setting says the names (checked by names1.js)');
      }
      await item.click();
      await run.press('Escape');
    };
    const before = await amp();
    await flip(); await run.restart();
    const real = await amp();
    await flip(); await run.restart();
    run.sure(real !== before && await amp() === before, `names: ${before} -> ${real} -> ${await amp()}`);
  });
  await part('the level tool\'s choice (LUFS / Peak) is kept', async () => {
    const button = name => run.w.locator('#tool button', {hasText: new RegExp('^' + name)}).first();
    const open = async () => { await run.drawer(5); await button('Peak').waitFor(); };
    await open();
    await button('Peak').click();
    await run.until('Peak', run.w, () => [...document.querySelectorAll('#tool button.on')].some(b => b.innerText.startsWith('Peak')));
    await run.restart(); await open();
    await run.until('still Peak', run.w, () => [...document.querySelectorAll('#tool button.on')].some(b => b.innerText.startsWith('Peak')), undefined, 3000);
    await button('LUFS').click();
    await run.drawer(5, false);
  });
  await part('the Floor\'s own preferences are on their page', async () => {
    await openSettings(run, 'Preferences');                // (its column, or the page its tab opens)
    await run.until('the Preferences group', run.w, () => [...document.querySelectorAll('#tool .fs-g h4, #tool #fs-tab-Preferences[aria-selected="true"]')]
      .some(h => h.firstChild && /^Preferences/i.test(h.innerText.trim()) && h.getBoundingClientRect().width > 0));
  });
  await part('chain names, icons and glow', async () => {
    await openSettings(run);
    const found = await run.w.evaluate(() => options.floorSettings.categories.flatMap(c => c.pages.flatMap(p => p.rows))
      .map(r => r.name || r.label || '').filter(n => /chain|icon|glow|name/i.test(n)));
    if (!found.length) run.leave(run.FAKE ? 'the made-up firmware has no such settings' : 'this firmware lists no such settings');
  });
}

async function x05(run, part) {
  const {w} = run;
  await part('tap tempo', async () => {
    const before = (await run.view()).tempo;
    for (let n = 0; n < 4; n++) {
      const tapped = Date.now() + 500;
      await w.locator('#tempo').click();
      await run.wait('the beat', async () => Date.now() >= tapped);
    }
    await run.until('the tempo follows the taps (four clicks on the bpm box)', w, b => state.tempo !== b, before, 2500)
      .catch(() => { throw Error('no tap tempo: the bpm box is plain text (src/workbench.html #tempo); the host\'s "tempo" ask (hxhost/area_metronome.py) is sent by no page'); });
  });
  await part('the preset\'s and a snapshot\'s tempo can be set', async () => {
    const before = (await run.view()).tempo, typed = before === 91.5 ? 92.5 : 91.5;
    await w.locator('#tempo').hover();
    await w.locator('#tempo button').click();
    await w.locator('#tempo input').fill(String(typed));
    await run.press('Enter');
    await run.until('the typed tempo', w, t => state.tempo === t, typed, 3000);
    await run.undo();
    await run.until('Undo', w, t => state.tempo === t, before, 3000);
    // (Settings > MIDI/Tempo chooses whether a preset or a snapshot keeps the tempo: not checked)
  });
}

module.exports = [
  ['S3-01', 'bypass assign to a footswitch', s301], ['S3-07', 'Floor Global Settings: read and change', s307],
  ['S3-09', 'back up / restore Unbound settings', s309], ['S3-10', 'put settings back after an install', s310],
  ['S3-11', 'Floor look: draft until Save', s311], ['S3-13', 'gear shown the way the Floor has it', s313],
  ['X-02', 'preferences', x02], ['X-09', 'reset a block\'s values', x09], ['X-13', 'the title says the Floor', x13], ['X-05', 'tempo: tap, preset / snapshot', x05],
];
