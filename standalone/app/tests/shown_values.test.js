'use strict';
// What the pages draw is what their state says: a knob once its hold is over, the counts of the library, the preset's name in a narrow
// window; and whose Ctrl+Z is. The states are sent as the host would, into the real window with the made-up host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

const APP = path.join(__dirname, '..');
let app, folder, page, focus, knob, picked;
const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
const give = (more, where = page) => where.evaluate(change => receive({type: 'state', state: {...state, ...change}}), more);
const dial = where => where.locator(`[data-id="${knob}"] :is(.dial, .track)`).first();
const said = where => dial(where).getAttribute('aria-valuetext');
const values = (value, where = page) => where.evaluate(([key, v]) => ({...state.values, [key]: v}), [knob, value]);
const words = (value, where = page) => where.evaluate(([key, v]) => shown(controlsOf(current()).find(p => p.id === key), v), [knob, value]);
const drag = async (where, up = true) => {
  const r = await dial(where).boundingBox(), x = r.x + r.width / 2, y = r.y + r.height / 2;
  await where.mouse.move(x, y);
  await where.mouse.down();
  await where.mouse.move(x + 14, y + 14, {steps: 3});
  if (up) await where.mouse.up();
};
const chosen = () => ({selected: {dsp: picked.dsp, id: picked.id}, values: {[knob]: picked.value}});
const asked = async () => {
  await page.evaluate(() => ask('mark'));
  let found;
  await until('the asks', async () => (found = await app.evaluate(() => (globalThis.asked.some(([name]) => name === 'mark') ? globalThis.asked.splice(0) : null))));
  return found;
};
const layout = async name => { await page.evaluate(l => setLayout(l, false), name); await give({}); };
const width = (w, h = 700) => app.evaluate(({BaseWindow}, [x, y]) => { const one = BaseWindow.getAllWindows()[0]; one.unmaximize(); one.setContentSize(x, y); }, [w, h]);

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-shown-'));
  const env = {...process.env, HXU_OFFSCREEN: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(one => one.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id="block0"]').waitFor();
  await page.evaluate(() => ask('menu', 'focus'));
  focus = await until('Focus Mode', () => app.windows().find(one => one.url().endsWith('/focus_view.html')));
  await until('its state', () => focus.evaluate(() => typeof state !== 'undefined' && !!state && !!catalog));
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('workbench').click());
  await until('the Workbench again', () => page.evaluate(() => visible));             // (a page that is not shown leaves the keys alone)
  await app.evaluate(({ipcMain, webContents}) => {
    for (const each of webContents.getAllWebContents()) each.send = () => {};       // (a state still on its way would undo what a test gives)
    globalThis.asked = [];
    ipcMain.removeAllListeners('page');
    ipcMain.on('page', (_event, text) => { const {name, value} = JSON.parse(text); globalThis.asked.push([name, value]); });
  });
  picked = await page.evaluate(() => {
    for (const b of state.blocks) {
      const p = isChain(b) && controlsOf(b).find(q => q.kind === 'knob' && !q.sync && !isList(q) && q.max > q.min);
      if (p) return {dsp: b.dsp, id: b.id, key: p.id, value: p.min + (p.max - p.min) * .6};
    }
    return null;
  });
  assert.ok(picked, 'a block with a knob');
  knob = picked.key;
  await give({...chosen(), loads: 1, preset: {setlist: 0, number: 3, name: 'Clean'}});
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

for (const name of ['workbench', 'classicplus', 'stage', 'focus']) {
  test(`a knob shows the state's value once its hold is over: ${name}`, async () => {
    const where = name === 'focus' ? focus : page;
    if (where === page) await layout(name);
    else await give({...chosen(), blocks: await page.evaluate(() => state.blocks)}, focus);
    const low = await where.evaluate(key => { const p = controlsOf(current()).find(q => q.id === key); return p.min + (p.max - p.min) * .3; }, knob);
    await drag(where);
    await give({values: await values(low, where)}, where);
    await until('the value of the state', async () => await said(where) === await words(low, where), 2000);
  });
}

test('a drag keeps its value while it goes on, and ends though its panel is drawn anew', async () => {
  await layout('workbench');
  await drag(page, false);
  const now = await said(page);
  await give({values: await values(0)});
  await new Promise(done => setTimeout(done, 700));
  assert.equal(await said(page), now);
  await asked();
  await page.evaluate(() => { shownPanel = ''; drawPanel(); });
  await page.mouse.up();
  assert.deepEqual((await asked()).filter(([what]) => what === 'set').map(([, v]) => v.phase), ['end']);
  await until('the hold is over', () => page.evaluate(() => held.size === 0), 2000);
});

test('a drag begun for one preset changes nothing in the next', async () => {
  await drag(page, false);
  await asked();
  await give({loads: 2, preset: {setlist: 0, number: 4, name: 'Other'}});
  await page.mouse.move(600, 500);
  await page.mouse.up();
  assert.deepEqual((await asked()).filter(([what]) => what === 'set'), []);
  assert.equal(await page.evaluate(() => held.size), 0);
});

test('Ctrl+Z after a knob turned by the wheel is the preset\'s, though the search still has the keys', async () => {
  await give({undo: true});
  await page.evaluate(() => { if (view.drawer !== 'presets') setView('rail', 'presets'); });
  const search = page.locator('#drawer input[type=search]');
  await search.fill('cl');
  await asked();
  await page.keyboard.press(MAIN + '+z');
  assert.equal((await asked()).some(([what]) => what === 'undo'), false);
  await search.fill('cl');
  await dial(page).hover();
  await page.mouse.wheel(0, 100);
  await until('the run of steps has ended', () => page.evaluate(() => ![...held.values()].some(one => one.until === 0)), 2000);
  await page.keyboard.press(MAIN + '+z');
  assert.ok((await asked()).some(([what]) => what === 'undo'));
  assert.equal(await search.inputValue(), 'cl');
});

test('Ctrl+Z in a box just opened takes nothing back anywhere', async () => {
  await page.locator('#drawer input[type=search]').fill('cle');
  await page.keyboard.press('Tab');
  await page.evaluate(() => { document.activeElement.blur(); startRename('preset'); });
  await asked();
  await page.keyboard.press(MAIN + '+z');
  assert.deepEqual(await page.evaluate(() => [!!naming, document.querySelector('#drawer input[type=search]').value]), [true, 'cle']);
  assert.equal((await asked()).some(([what]) => what === 'undo'), false);
  await page.keyboard.press('Escape');
  await page.locator('#drawer input[type=search]').fill('');
});

test('the list of captures follows the library without a new state', async () => {
  await layout('classicplus');
  const drawn = () => page.locator('#insp .cats .erow', {hasText: 'NAM captures'}).locator('b').innerText();
  const before = await page.evaluate(() => lib);
  const library = n => ({rows: [], storeSlots: {state: 'read', lite: true, slots: Array.from({length: n}, (_, i) => ({idx: i + 1, name: 'Made ' + i, variant: 'original', state: 'ok'}))}, floorStore: {lite: true}});
  for (const n of [1, 3]) {
    await page.evaluate(l => receive({type: 'library', library: l}), library(n));
    assert.equal(await drawn(), String(n));
  }
  await page.evaluate(l => receive({type: 'library', library: l}), before);
});

test('Focus Mode lights Undo and Redo only while there is something for them', async () => {
  for (const [undo, redo] of [[true, false], [false, true], [false, false]]) {
    await give({undo, redo}, focus);
    assert.deepEqual([await focus.locator('#undo').isDisabled(), await focus.locator('#redo').isDisabled()], [!undo, !redo]);
  }
});

test('the loaded preset\'s name is whole at every width, beside long snapshot names, and nothing lies over anything', async () => {
  const names = ['Clean Vrb8', 'Crunch Lo2', 'LEAD BOOST', 'Ambient 88', 'Snap Five5', 'Snap Six66', 'Snap 77777', 'Snap 88888'];
  for (const one of ['workbench', 'classicplus', 'stage']) {
    await layout(one);
    for (const w of [900, 1000, 1024, 1100, 1114, 1200, 1280, 1366, 1600]) {
      await width(w);
      await until('that width', () => page.evaluate(x => Math.abs(innerWidth - x) < 20, w));
      for (const numbering of ['number', 'bank']) {
        await give({numbering, preset: {setlist: 0, number: 127, name: 'US DOUBLE NORMAL'}, snapshots: names, snapshot: 1});
        const found = await page.evaluate(() => {
          $('edited').hidden = false;
          const name = $('presetName'), row = [...$('top').children].filter(e => e.offsetParent && !e.matches('.drop, .toast, .grow')).map(e => e.getBoundingClientRect());
          return {cut: name.scrollWidth - name.clientWidth, dot: $('edited').getBoundingClientRect().right <= $('presetButton').getBoundingClientRect().right,
            over: row.some((r, i) => i && r.left < row[i - 1].right), out: row.at(-1).right > innerWidth};
        });
        assert.deepEqual(found, {cut: 0, dot: true, over: false, out: false}, `${one} ${w} ${numbering}`);
      }
    }
  }
});

test('beside the drawer the end of the chain is there or can be scrolled to', async () => {
  for (const one of ['workbench', 'stage']) {
    await layout(one);
    await page.evaluate(() => { if (view.drawer !== 'presets') setView('rail', 'presets'); });
    for (const w of [900, 1024, 1100, 1114, 1280]) {
      await width(w);
      await until('that width', () => page.evaluate(x => Math.abs(innerWidth - x) < 20, w));
      await new Promise(done => setTimeout(done, 150));
      const past = await page.evaluate(() => {
        const board = $('board');
        board.scrollLeft = 9999;
        const right = Math.max(...[...board.querySelectorAll('.tile.io')].map(e => e.getBoundingClientRect().right)), room = board.getBoundingClientRect().right;
        const lastly = getComputedStyle(board).overflowX;
        board.scrollLeft = 0;
        return {past: right - room > 1, scrolls: board.scrollWidth <= board.clientWidth || lastly === 'auto'};
      });
      assert.deepEqual(past, {past: false, scrolls: true}, `${one} ${w}`);
    }
  }
});

test('the metronome\'s tile is lit in every layout while its controls are open', async () => {
  await width(1600, 900);
  for (const one of ['workbench', 'classicplus', 'stage']) {
    await layout(one);
    assert.ok(await page.evaluate(() => {
      const of = on => { $('metro').classList.toggle('on', on); return getComputedStyle($('metro')).borderColor; };
      $('metro').hidden = false;
      const lit = of(true), dim = of(false);
      return lit === 'rgb(240, 201, 74)' && dim !== lit;
    }), one);
  }
});

test('Levels: its scale and lists have room in a narrow window; the range is numbered as the presets; a level still to type is said', async () => {
  await layout('workbench');
  const row = (preset, snapshot, lufs, peak) => ({setlist: 0, preset, name: 'Made ' + preset, snapshot, snapshots: [snapshot], snapName: 'SNAPSHOT ' + snapshot, lufs, peak, level: 0, note: ''});
  const range = async (numbering, typed) => {
    await page.evaluate(n => { state.numbering = n; shownLevels = ''; drawLevels(); }, numbering);
    const box = page.locator('#vbody input[data-id=to]');
    await box.fill(typed);
    await box.press('Enter');
    return page.evaluate(() => [levelTo, $('vbody').querySelector('input[data-id=to]').value]);
  };
  await width(1100);
  await page.evaluate(rows => {
    setView('expand', 'level');
    levelSession = 'open';
    levelScope = 'range'; levelFrom = levelTo = 0;
    levelSessionMessage('status', {level: {rows, guitars: [{id: 'g1', name: 'A made guitar'}], running: null, current: null, undo: null, skipped: {}}, text: '', levelPage: true, busy: false});
  }, [row(0, 1, -18.2, -8), row(1, 1, -13, -.4), row(2, 1, -13, -6)]);
  await page.locator('#vbody .lvl .lax').waitFor({timeout: 5000});
  await until('that width', () => page.evaluate(() => Math.abs(innerWidth - 1100) < 20));
  assert.deepEqual(await page.evaluate(() => {
    const ticks = [...document.querySelectorAll('#vbody .lax .tr span:not(.tgt)')].map(e => e.getBoundingClientRect()), side = document.querySelector('#vbody aside.ls');
    return {close: ticks.some((r, i) => i && r.left < ticks[i - 1].right + 12), side: side.scrollWidth > side.clientWidth, cut: [...document.querySelectorAll('#vbody .lrow .ch')].some(e => e.scrollWidth > e.clientWidth)};
  }), {close: false, side: false, cut: false});
  assert.deepEqual([await range('number', '5'), await range('number', 'x'), await range('number', '500')], [[5, '5'], [5, '5'], [127, '127']]);
  assert.deepEqual([await range('bank', '02A'), await range('bank', 'x'), await range('bank', '33A')], [[4, '02A'], [4, '02A'], [127, '32D']]);
  await page.evaluate(() => { levelPrefs = {...levelPrefs, target: 'custom', custom: null}; shownLevels = ''; drawLevels(); });
  assert.deepEqual([...new Set(await page.locator('#vbody .lrow .ch').allInnerTexts())], ['type a level first']);
});
