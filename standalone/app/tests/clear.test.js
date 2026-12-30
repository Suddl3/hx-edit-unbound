'use strict';
// The questions before IR slots are cleared: what they say of the presets that use them, in the real window with the made-up host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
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
const clears = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(line => line.name === 'clear').map(line => line.value); }
  catch (_) { return []; }
};
const give = message => app.evaluate(({webContents}, text) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).send('page', text);
}, JSON.stringify(message));
const row = (preset, name, slots, setlist = 0) => ({setlist, preset, name, slots});
const usage = (state, rows, version, unread = [], done = 1024) => give({type: 'usage', usage: rows, read: {state, done, of: 1024, unread, version}});
const asked = () => page.locator('.ask3').innerText();
const clearButton = page => page.locator('.ask3 .btn.danger');
const close = async () => { await page.locator('.ask3 .btn').first().click(); assert.equal(await page.locator('.ask3').count(), 0); };
const clear = slot => page.locator('.fs .rows .r:not(.h)', {has: page.locator('.no', {hasText: new RegExp(`^${slot}$`)})}).locator('button').click();

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-clear-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  const now = await page.evaluate(() => state);
  await give({type: 'state', state: {...now, irs: [{slot: 3, name: 'Room'}, {slot: 4, name: 'Hall'}, {slot: 7, name: 'Box'}], otherCaptures: [], slotsPlayed: [7],
                                     captures: [], versionCaptures: []}});
  await page.evaluate(() => { libTab = 'slots'; setView('open', 'library'); });
  await page.locator('.fs .rows .r:not(.h)').first().waitFor();
});
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100}); });

test('while the presets are being read nothing is said to be unused, and nothing can be cleared', async () => {
  await usage('reading', [], 1, [], 312);
  await until('the row says so', async () => (await page.locator('.fs .rows').innerText()).includes('Not read yet'));
  assert.ok(!(await page.locator('.fs .rows').innerText()).includes('None found'));
  await clear(3);
  const words = await asked();
  assert.match(words, /not known yet: 312 of 1024 places on the Floor are read/);
  assert.doesNotMatch(words, /No preset|opened in this editor/);
  assert.equal(await clearButton(page).isDisabled(), true);
  // (the open question follows)
  await usage('read', [], 2);
  await until('known', async () => /No preset stored on the Floor uses it/.test(await asked()));
  assert.equal(await clearButton(page).isDisabled(), false);
  await clearButton(page).click();
  assert.deepEqual(await until('sent', () => clears()[0]), {slots: [3], usage: 2});
});

test('every preset that uses the slot is named, and those that could not be read', async () => {
  await usage('read', [row(12, 'Blues', [3, 9]), row(5, 'Far', [3], 2), row(6, 'Else', [4])], 3, [row(77, 'Broken', []), row(78, 'Odd', [])]);
  await until('two presets', async () => (await page.locator('.fs .rows').innerText()).includes('2 presets'));
  await clear(3);
  const words = await asked();
  for (const part of [/012 Blues/, /005 Far/, /Those 2 presets play nothing/, /could not be read and may use it: 077 Broken, 078 Odd/]) assert.match(words, part);
  assert.doesNotMatch(words, /Else|opened in this editor/);
  await usage('read', [row(6, 'Else', [4])], 4);          // (they were changed meanwhile)
  await until('none', async () => /No preset stored on the Floor uses it/.test(await asked()));
  await close();
});

test('a slot that another snapshot of the loaded preset plays cannot be cleared', async () => {
  const line = page.locator('.fs .rows .r:not(.h)', {hasText: 'Box'});
  assert.match(await line.innerText(), /This preset/);
  assert.equal(await line.locator('button').isDisabled(), true);
});

test('unused versions are only offered once all presets are read, and one that turns out to be used is left out', async () => {
  const rows = [3, 4].map(slot => ({slot, name: 'Amp ' + slot, version: 'light16', kind: 'capture', here: false, users: []}));
  await usage('reading', [], 5, [], 900);
  assert.equal(await page.evaluate(rows => workbenchUnusedVersions(rows.map(r => ({...r, unsure: usageOpen()}))).length, rows), 0);
  await usage('read', [], 6);
  await page.evaluate(() => {
    lib = {...(lib || {}), rows: [{id: 'x', name: 'Amp', versions: []}]};
    state = {...state, irs: [], captures: [], otherCaptures: [3, 4].map(slot => ({slot, name: 'Amp ' + slot})), versionCaptures: [3, 4].map(slot => ({slot, id: 'x', name: 'Amp', version: 'light16'}))};
    shownSlots = ''; drawLibrary();
  });
  await page.locator('.fs .head button', {hasText: 'Clear unused versions (2)'}).click();
  assert.match(await asked(), /No preset stored on the Floor uses them/);
  await usage('reading', [row(8, 'New', [4])], 7, [], 1023);
  await until('open again', () => clearButton(page).isDisabled());
  assert.doesNotMatch(await asked(), /No preset/);
  await usage('read', [row(8, 'New', [4])], 8);
  await until('one is left', async () => /unused version in slot 3/.test(await asked()));
  await clearButton(page).click();
  assert.deepEqual(await until('sent', () => clears()[1]), {slots: [3], usage: 8});
});

test('a version is only taken off the Floor from the library when every preset is known', async () => {
  await page.evaluate(() => {
    const rows = Array.from({length: 60}, (_, n) => ({id: 'c' + n, name: 'Capture ' + String(n).padStart(2, '0'), irSlots: n ? [] : [3], versionSlots: {},
                                                     versions: [{key: 'original', state: 'ready'}, {key: 'light16', state: 'ready'}]}));
    lib = {rows, problem: '', groups: [], gears: [], instruments: []};
    libTab = 'captures'; libSelected = 'c0'; shownLib = ''; drawLibrary();
  });
  const place = () => page.locator('.vplace').first().innerText(), off = page.locator('button', {hasText: 'Remove from Floor'});
  await usage('reading', [], 9, [], 10);
  await until('not known', async () => /slot 3 · presets not read yet/.test(await place()));
  assert.equal(await off.count(), 0);
  // (word of how far it is leaves the list as it is)
  const kept = await page.evaluate(() => { const one = document.querySelector('.vplace'); one.mark = true; return !!one; });
  assert.ok(kept);
  await usage('reading', [], 9, [], 500);
  await page.evaluate(() => new Promise(done => setTimeout(done, 100)));
  assert.equal(await page.evaluate(() => document.querySelector('.vplace').mark), true);
  await usage('read', [], 10, [row(77, 'Broken', [])]);
  await until('one may', async () => /slot 3 · 1 preset could not be read/.test(await place()));
  assert.equal(await off.count(), 0);
  await usage('read', [], 11);
  await until('none', async () => /slot 3 · no presets/.test(await place()));
});

test('the slots keep their place and their search while the presets are read', async () => {
  await page.evaluate(() => {
    state = {...state, captures: [], versionCaptures: [], otherCaptures: [], irs: Array.from({length: 100}, (_, n) => ({slot: n + 1, name: 'Room ' + (n + 1)}))};
    libTab = 'slots'; shownSlots = ''; drawLibrary();
  });
  await page.locator('.fs input[type=search]').fill('Room');
  const top = () => page.evaluate(() => Math.max(...[...document.querySelectorAll('.fs, .fs *')].map(e => e.scrollTop)));
  await page.evaluate(() => { const box = [...document.querySelectorAll('.fs .rows, .fs .main')].find(e => e.scrollHeight > e.clientHeight + 300); box.scrollTop = 300; });
  assert.equal(await top(), 300);
  await usage('reading', [], 12, [], 20);
  await until('told', async () => (await page.locator('.fs').innerText()).includes('20 of 1024'));
  assert.equal(await top(), 300);
  assert.equal(await page.locator('.fs input[type=search]').inputValue(), 'Room');
  assert.equal(await page.evaluate(() => document.activeElement.type), 'search');
  await usage('read', [], 13, [row(77, 'Broken', [])]);
  await until('told too', async () => /None found, 1 not readable/.test(await page.locator('.fs .rows').innerText()));
});

test('a host that keeps only a record of presets seen is quoted as that', async () => {
  await give({type: 'usage', usage: []});
  await page.evaluate(() => askClear(slotFacts().rows.slice(0, 1)));
  assert.match(await asked(), /No preset opened in this editor uses it; presets not opened here are not known/);
  await close();
});
