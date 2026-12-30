'use strict';
// The Floor slots in a narrow window: every button can be reached and no words are cut, in the real window with the made-up host.
// HXU_SHOTS: a folder for a picture of each state at each width.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..'), SHOTS = process.env.HXU_SHOTS;
let app, folder, page;

const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
// The page this wide, or the window as small as it goes (the page is not as wide as a window is told to be: its frame differs by system).
async function size(width, height = 760) {
  const told = async w => {
    await app.evaluate(({BaseWindow}, [x, y]) => { const one = BaseWindow.getAllWindows()[0]; one.unmaximize(); one.setSize(...(x ? [x, y] : one.getMinimumSize())); }, [w, height]);
    let last = 0, same = 0;
    return until('a size that rests', async () => { const now = await page.evaluate(() => innerWidth); same = now === last ? same + 1 : 0; last = now; return same > 5 && now; });
  };
  let is = await told(width);
  if (width && is !== width) is = await told(2 * width - is);
  return is;
}

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-narrow-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  await page.evaluate(() => {
    const long = 'A capture with quite a long name, as they come';
    window.show = kind => {
      const old = [3, 4, 5].map(slot => ({slot, name: slot === 3 ? long : 'Amp ' + slot})), row = {id: 'x', name: 'Amp', versions: [], irSlots: [9], slotState: 'verified', gearLabel: 'Amp and cab'};
      state = {...state, captures: [{slot: 9, name: long}], otherCaptures: old, versionCaptures: [3, 4, 5].map(slot => ({slot, id: 'x', name: 'Amp', version: 'light16'})),
               irs: [{slot: 12, name: 'Room'}, {slot: 13, name: long}, {slot: 14, name: 'Box'}], slotsPlayed: [14], slot128: {name: 'Left behind'}, clearing: []};
      usageRead = {state: 'read', done: 1024, of: 1024, unread: [{setlist: 0, preset: 7, name: 'Broken', slots: []}], version: 1};
      usage = [{setlist: 0, preset: 5, name: 'Blues', slots: [9, 13]}];
      const full = kind !== 'plain', lite = kind === 'store';
      lib = {rows: [row], problem: '', groups: [], gears: [], instruments: [], ...(full ? {floorStore: {shown: true, lite, live: true, state: 'ready', variants: {}},
             storeSlots: {state: 'read', lite, lo: 1, hi: 4, slots: [{idx: 1, name: long, state: 'foreign', variant: 'original', kind: 2, cid: 'c1'}, {idx: 2, id: 'x', name: 'Amp', state: 'ok', variant: 'full', kind: 1}]}} : {})};
      slotChecked.clear(); if (kind !== 'store') for (const slot of [9, 12, 13]) slotChecked.add(slot);
      slotFilter = 'all'; slotQuery = ''; slotSelected = 9; storeSelected = null; libTab = 'slots'; shownSlots = ''; shownLib = '';
      setView('open', 'library'); drawLibrary();
    };
  });
});
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100}); });

// What is wrong on the page as it stands: buttons that something covers or cuts, words that are cut. Each row is brought into sight first.
const wrong = () => page.evaluate(() => {
  const bad = [], box = document.querySelector('.fs'), name = e => (e.className || e.tagName) + ' "' + (e.textContent || e.placeholder || '').slice(0, 40) + '"';
  for (const e of box.querySelectorAll('button, input, .chk')) {
    e.scrollIntoView({block: 'nearest'});
    const r = e.getBoundingClientRect(), y = r.top + r.height / 2;
    for (const x of [r.left + 3, r.left + r.width / 2, r.right - 3]) for (const at of [y, r.top + 3, r.bottom - 3]) {
      const top = document.elementFromPoint(x, at);
      if (!top || !(e === top || e.contains(top))) { bad.push('covered: ' + name(e)); break; }
    }
  }
  for (const e of box.querySelectorAll('*')) {
    const own = [...e.childNodes].filter(n => n.nodeType === 3 && n.data.trim());
    if (!own.length || e.closest('svg')) continue;
    e.scrollIntoView({block: 'nearest'});
    for (const text of own) {
      const range = document.createRange(); range.selectNodeContents(text);
      const r = range.getBoundingClientRect();
      for (let up = e; up && up !== box.parentElement; up = up.parentElement) {
        const b = up.getBoundingClientRect(), hides = up === box || up.matches('.main, .side, .lf') || getComputedStyle(up).overflowX !== 'visible';
        if (hides && (r.left < b.left - 1 || r.right > b.right + 1)) { bad.push('cut: ' + name(e)); break; }
      }
    }
  }
  const rows = box.querySelector('.rows').getBoundingClientRect().height;
  if (rows < 120) bad.push('the rows have ' + Math.round(rows) + ' px');
  return [...new Set(bad)];
});

for (const kind of ['plain', 'full', 'store']) test('every button can be reached and no words are cut: ' + kind, async () => {
  await page.evaluate(which => window.show(which), kind);
  const seen = {};
  for (const wanted of [0, 900, 950, 1000, 1024, 1039, 1070, 1099]) {
    const width = await size(wanted);
    if (wanted) assert.ok(Math.abs(width - wanted) <= 1, `${width} for ${wanted}`);        // (whole pixels of a scaled screen)
    if (SHOTS) await page.screenshot({path: path.join(SHOTS, kind + '-' + width + '.png')});
    const bad = await wrong();
    if (bad.length) seen[width] = bad;
  }
  if (SHOTS) { await size(1115); await page.screenshot({path: path.join(SHOTS, kind + '-1115.png')}); }
  assert.deepEqual(seen, {});
});

for (const kind of ['plain', 'full', 'store']) test('nothing lies over a button in a window of the usual width: ' + kind, async () => {
  await page.evaluate(which => window.show(which), kind);
  const seen = {};
  for (const wanted of [1102, 1115, 1200, 1240, 1299, 1320, 1353]) {
    const width = await size(wanted);
    if (SHOTS) await page.screenshot({path: path.join(SHOTS, kind + '-' + width + '.png')});
    const bad = (await wrong()).filter(each => !each.startsWith('cut'));       // (a long name ends in … there)
    if (bad.length) seen[width] = bad;
  }
  assert.deepEqual(seen, {});
});

test('a wider window has its three columns', async () => {
  const width = await size(1102);
  assert.ok(width > 1100 && width < 1104, String(width));
  const columns = await page.evaluate(() => { const [left, , right] = getComputedStyle(document.querySelector('.fs')).gridTemplateColumns.split(' '); return [left, right]; });
  assert.deepEqual(columns, ['196px', '372px']);
});
