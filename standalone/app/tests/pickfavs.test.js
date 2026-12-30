'use strict';
// The Floor's favourites in the Workbench's model list: shown only where the host offers them, put on a block or in an empty place.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, page, start;

const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
const sent = name => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(line => line.name === name).map(line => line.value); }
  catch (_) { return []; }
};
let marks = 0;
async function during(name, run) {
  const before = sent(name).length, mark = 'mark' + marks++;
  await run();
  await page.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'pin', value: mark}));
  await until('the mark', () => sent('pin').includes(mark));
  return sent(name).slice(before);
}
const give = message => app.evaluate(({webContents}, text) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).send('page', text);
}, JSON.stringify(message));
const reading = more => give({type: 'state', state: {...start, canFavourites: true, ...more}});
const list = [{number: 0, name: 'Zed', model: 'Long Hall', category: 'Reverb', symbol: 'SYN_Hall', form: ''},
              {number: 1, name: 'amp <b>', model: 'Tin Amp', category: 'Amp', symbol: 'SYN_Amp', form: ''},
              {number: 2, name: 'Lost', model: 'Model 99', category: '', symbol: '', form: ''}];
const favourites = by => give({type: 'favourites', favourites: {list, by, block: null, place: null, copied: null, irs: []}});
const cards = () => page.locator('#insp .cards .mc').evaluateAll(all => all.map(c => c.querySelector('span').textContent));
const headings = () => page.locator('#insp .cards h6').allInnerTexts();
const row = () => page.locator('#insp .pcats button', {hasText: 'Favourites'});

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-pickfavs-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => page.evaluate(() => visible === true));
  await page.evaluate(() => setLayout('workbench', false));
  start = await page.evaluate(() => state);
});
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100}); });

test('a host that does not offer them, as HX Edit Unbound: no such category', async () => {
  await give({type: 'state', state: {...start, canFavourites: undefined}});
  await page.evaluate(() => openPlacePicker(0, 0, 7));
  await page.locator('#insp .pcats').waitFor();
  assert.equal(await row().count(), 0);
  assert.deepEqual(await during('fav', async () => {}), []);
  await page.evaluate(() => closePicker());
});

test('the first look asks for them; the order is asked of the host, which keeps it', async () => {
  await reading({});
  const got = await during('fav', () => page.evaluate(() => openPlacePicker(0, 0, 7)));
  assert.deepEqual(got, [{what: 'read'}]);
  await favourites('device');
  await row().click();
  await until('cards', async () => (await cards()).length === 3);
  assert.deepEqual(await cards(), ['Zed', 'amp <b>', 'Lost']);
  assert.deepEqual(await during('fav', () => page.locator('#insp .phead button', {hasText: 'By name'}).click()), [{what: 'sort', by: 'name'}]);
  await favourites('name');
  await until('by name', async () => (await cards())[0] === 'amp <b>');
  await favourites('category');
  await until('by category', async () => (await headings()).length === 3);
  assert.deepEqual((await headings()).map(h => h.toLowerCase()), ['amp', 'reverb', 'other']);
  await page.fill('#pickSearch', 'hall');
  await until('found', async () => (await cards()).join() === 'Zed');
});

test('a click puts one in the empty place', async () => {
  const got = await during('fav', () => page.locator('#insp .cards .mc', {hasText: 'Zed'}).click());
  assert.deepEqual(got, [{what: 'add', number: 0, name: 'Zed', at: {dsp: 0, lane: 0, place: 7}}]);
  await page.evaluate(() => { addFollow = null; closePicker(); });
});

test('on a block the first click lines it up and Replace uses it, in every layout', async () => {
  await page.locator('#board .tile[data-dsp="0"][data-id="block1"]').click({position: {x: 30, y: 40}});
  await until('the host\u2019s own answer', () => page.evaluate(() => !state.canFavourites && state.selected.id === 'block1'));
  await reading({selected: {dsp: 0, id: 'block1'}});
  await until('offered', () => page.evaluate(() => state.canFavourites === true));
  for (const layout of ['workbench', 'classicplus', 'stage']) {
    await page.evaluate(name => { setLayout(name, false); swapAsked = choiceClicks = null; openPicker(); }, layout);
    await page.locator('#insp button', {hasText: /^Favourites/}).click();
    const one = page.locator('#insp [data-choice="f:0:Zed"]');
    assert.deepEqual(await during('fav', () => one.click()), [], layout);
    const go = page.locator('#insp .swapgo');
    await go.waitFor();
    assert.match(await page.locator('#insp').innerText(), /Replace with\s*Zed/i, layout);
    assert.deepEqual(await during('fav', () => go.click()), [{what: 'use', number: 0, name: 'Zed', at: {dsp: 0, id: 'block1'}}], layout);
    await page.evaluate(() => closePicker());
  }
});
