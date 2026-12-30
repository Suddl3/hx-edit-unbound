'use strict';
// The favourites tab in Electron: fed what the host would send; what it asks for, and that nothing goes unasked.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

const APP = path.join(__dirname, '..');
let app, folder, page;

const until = async (what, check, ms = 8000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 25));
  }
};
const sent = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); }
  catch (_) { return []; }
};
const asked = name => sent().filter(line => line.type === 'action' && line.name === name).map(line => line.value);
const next = async (name, before) => until(name, () => asked(name)[before]);
const give = message => app.evaluate(({webContents}, text) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/command.html')).send('page', text);
}, JSON.stringify(message));

const list = [{number: 0, name: 'First <x>', model: 'One', category: ''}, {number: 1, name: 'Second', model: 'Two', category: ''}];
const favourites = {list, block: {grid: 1, name: 'Amp', load: 3}, copied: null, irs: [{slot: 1, name: 'Room'}]};

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-favs-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  await app.firstWindow();
  await until('app', () => app.evaluate(({app: main}) => !!main.openCommandPage));
  await app.evaluate(({app: main}) => main.openCommandPage('favourites'));
  page = await until('command page', () => app.windows().find(p => p.url().endsWith('/command.html')));
  await until('ready', () => sent().some(line => line.type === 'ready' && line.page === 'command'));
  await give({type: 'command', command: {connected: true, preset: 'Made', sources: [], colors: [], types: {}, labelLongest: 16}});
  await until('read', () => asked('fav').some(v => v.what === 'read'));
  await give({type: 'favourites', favourites});
});
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true}); });

test('names are text, and use names what is shown', async () => {
  await page.locator('.favRow b', {hasText: 'First <x>'}).click();
  const before = asked('fav').length;
  await page.click('#favUse');
  assert.deepEqual(await next('fav', before), {what: 'use', number: 0, name: 'First <x>'});
});

test('a right-click on a favourite or an IR picks it and offers what the buttons do', async () => {
  const before = asked('fav').length, offered = () => page.locator('#contextMenu button:enabled').allInnerTexts();
  await page.locator('.favRow b', {hasText: 'Second'}).click({button: 'right'});
  assert.ok((await offered()).includes('Rename...'));
  await page.locator('#contextMenu button', {hasText: 'Copy'}).click();
  assert.deepEqual(await next('fav', before), {what: 'copy', number: 1, name: 'Second'});
  await page.locator('#favs [id^=ir].favRow').first().click({button: 'right'});
  assert.ok((await offered()).includes('Clear...') && !(await offered()).includes('Rename favourite'));
  await page.locator('#contextMenu button', {hasText: 'Rename...'}).click();
  await page.locator('#favName').waitFor();
  await page.keyboard.press('Escape');
});

test('delete asks first', async () => {
  await page.locator('.favRow b', {hasText: 'Second'}).click();
  const before = asked('fav').length;
  await page.click('#favDelete');
  assert.equal(asked('fav').length, before);
  await page.click('#favYes');
  assert.deepEqual(await next('fav', before), {what: 'delete', number: 1, name: 'Second'});
});

test('several are picked and deleted together, all by Clear all, each after a question that says it cannot be undone', async () => {
  const names = ['One', 'Two', 'Two', 'Four', 'Five'];
  await give({type: 'favourites', favourites: {...favourites, copied: 'X', list: names.map((name, number) => ({number, name, model: 'M', category: ''}))}});
  await until('five', async () => await page.locator('#favs .favRow[data-favourite]').count() === 5);
  const row = n => page.locator(`#favs .favRow[data-favourite="${n}"]`);
  const picked = () => page.locator('#favs .favRow.on[data-favourite]').evaluateAll(all => all.map(e => Number(e.dataset.favourite)));
  await row(1).click();
  await row(3).click({modifiers: ['Shift']});
  await row(2).click({modifiers: [MAIN]});
  assert.deepEqual(await picked(), [1, 3]);
  for (const id of ['#favUse', '#favRename', '#favUp', '#favDown', '#favCopy']) assert.ok(await page.locator(id).isDisabled(), id);
  let before = asked('fav').length;
  await page.click('#favDelete');
  assert.match(await page.locator('#favs').innerText(), /Delete 2 favourites\?[\s\S]*from the Floor[\s\S]*Undo does not bring them back/);
  await page.click('#favNo');
  assert.equal(asked('fav').length, before);
  await page.click('#favDelete');
  await page.click('#favYes');
  assert.deepEqual(await next('fav', before), {what: 'delete', several: [[1, 'Two'], [3, 'Four']]});
  // the list that comes back moves the numbers: nothing else is picked by it
  await give({type: 'favourites', favourites: {...favourites, list: ['One', 'Two', 'Five'].map((name, number) => ({number, name, model: 'M', category: ''}))}});
  await until('three', async () => await page.locator('#favs .favRow[data-favourite]').count() === 3);
  assert.deepEqual(await picked(), []);
  await page.click('#favAll');
  assert.deepEqual(await picked(), [0, 1, 2]);
  before = asked('fav').length;
  await page.click('#favClear');
  assert.match(await page.locator('#favs').innerText(), /Delete all 3 favourites\?/);
  assert.equal(asked('fav').length, before);
  await page.click('#favYes');
  assert.deepEqual(await next('fav', before), {what: 'delete', several: [[0, 'One'], [1, 'Two'], [2, 'Five']]});
  await give({type: 'favourites', favourites: {...favourites, list: []}});
  await until('none', async () => await page.locator('#favClear').isDisabled() && await page.locator('#favAll').isDisabled());
  // more than one message holds: in parts, the last one without `more`
  const many = Array.from({length: 250}, (_, number) => ({number, name: 'Sixteen letters_', model: 'M', category: ''}));
  await give({type: 'favourites', favourites: {...favourites, list: many}});
  await until('many', async () => await page.locator('#favs .favRow[data-favourite]').count() === 250);
  before = asked('fav').length;
  await page.click('#favClear');
  await page.click('#favYes');
  await next('fav', before + 2);
  assert.deepEqual(asked('fav').slice(before).map(v => [v.several.length, v.several[0][0], v.more]), [[100, 0, true], [100, 100, true], [50, 200, undefined]]);
  await give({type: 'favourites', favourites});
  await until('back', async () => await page.locator('#favs .favRow[data-favourite]').count() === 2);
});

test('a save over another asks twice; a move and an IR rename', async () => {
  await page.locator('.favRow b', {hasText: 'Second'}).click();
  let before = asked('fav').length;
  await page.click('#favSave');
  await page.fill('#favName', 'Mine');
  // (another preset meanwhile: what is saved stays the block that was asked about)
  await give({type: 'favourites', favourites: {...favourites, block: {grid: 1, name: 'Other', load: 4}}});
  await page.selectOption('#favPlace', 'replace');
  await page.click('#favYes');
  assert.equal(asked('fav').length, before);
  await page.click('#favYes');
  assert.deepEqual(await next('fav', before), {what: 'save', new: 'Mine', block: {grid: 1, name: 'Amp', load: 3}, number: 1, over: 'Second', replace: true});
  before = asked('fav').length;
  await page.click('#favUp');
  assert.deepEqual(await next('fav', before), {what: 'move', number: 1, name: 'Second', by: -1});
  await page.click('#ir1');
  await page.click('#irRename');
  await page.fill('#favName', 'Room Z');
  await page.press('#favName', 'Enter');
  assert.deepEqual(await next('irRename', 0), {slot: 1, name: 'Room', new: 'Room Z'});
});

test('IRs: several picked, moved, cleared after a question, and files both ways', async () => {
  const names = ['Room', 'Hall', 'Box', 'Tin'];
  await give({type: 'favourites', favourites: {...favourites, irs: names.map((name, n) => ({slot: n + 1, name}))}});
  await page.locator('#ir4').waitFor();
  const picked = () => page.locator('#favs .favRow.on[id^=ir]').evaluateAll(all => all.map(e => e.id));
  await page.click('#ir1');
  await page.click('#ir3', {modifiers: ['Shift']});
  await page.click('#ir2', {modifiers: [MAIN]});
  assert.deepEqual(await picked(), ['ir1', 'ir3']);
  assert.ok(await page.locator('#irMove').isDisabled() && await page.locator('#irRename').isDisabled());
  await page.click('#irClear');
  assert.match(await page.locator('#favs').innerText(), /Clear 2 IRs\?/);
  assert.equal(asked('irClear').length, 0);
  await page.click('#favYes');
  assert.deepEqual(await next('irClear', 0), {slots: [1, 3]});
  await page.click('#ir1');
  await page.click('#irMove');
  for (const [typed, said, off] of [['0', '1 to 127', true], ['1', '1 to 127', true], ['128', '1 to 127. Slot 128 is kept free: captures are tried there.', true], ['9', 'This slot is empty.', false], ['2', 'It changes places with \u201cHall\u201d.', false]]) {
    await page.fill('#favName', typed);
    assert.equal(await page.locator('#irOver').innerText(), said, typed);
    assert.equal(await page.locator('#favYes').isDisabled(), off, typed);
  }
  await page.press('#favName', 'Enter');
  assert.deepEqual(await next('irMove', 0), {slot: 1, name: 'Room', to: 2, over: 'Hall'});
  // copied: one, or several to a row of slots
  await page.click('#ir1');
  await page.click('#irCopy');
  await page.fill('#favName', '2');
  assert.equal(await page.locator('#irOver').innerText(), 'It replaces \u201cHall\u201d: you are asked first.');
  await page.click('#favYes');
  assert.deepEqual(await next('irCopy', 0), {from: [[1, 'Room']], to: 2});
  await page.click('#ir3', {modifiers: [MAIN]});
  await page.click('#irCopy');
  await page.fill('#favName', '60');
  await page.press('#favName', 'Enter');
  assert.deepEqual(await next('irCopy', 1), {from: [[1, 'Room'], [3, 'Box']], to: 60});
  await page.click('#irAll');
  assert.equal((await picked()).length, 4);
  const out = path.join(folder, 'out');
  await app.evaluate(({app: main}, out) => {
    main.opened = [];
    main.dialogs = {showOpenDialog: async (_, options) => { main.opened.push(options.properties.join()); return {canceled: false, filePaths: [out]}; }};
  }, out);
  await page.click('#irExport');
  const chosen = kind => until(kind, () => asked('chosen').find(v => v.kind === kind));
  assert.deepEqual(await chosen('irExport'), {kind: 'irExport', id: null, paths: [out], slots: [1, 2, 3, 4]});
  await page.click('#irImport');
  assert.deepEqual(await chosen('irs'), {kind: 'irs', id: null, paths: [out]});
  await page.click('#ir3');
  await page.click('#irInto');
  assert.equal(await page.inputValue('#favName'), '3');
  assert.equal(await page.locator('#irOver').innerText(), 'It replaces \u201cBox\u201d: you are asked first.');
  await page.click('#favYes');
  assert.deepEqual(await chosen('irsInto'), {kind: 'irsInto', id: null, paths: [out], slot: 3});
  assert.deepEqual(await app.evaluate(({app: main}) => main.opened), ['openDirectory', 'openFile,multiSelections', 'openFile,multiSelections']);
});

test('one goes to a file of its name, several to a folder, all to one file; files come in several at once', async () => {
  await give({type: 'favourites', favourites});
  const out = path.join(folder, 'favs'), from = asked('chosen').length;
  await app.evaluate(({app: main}, out) => {
    main.saved = [];
    main.dialogs = {showOpenDialog: async () => ({canceled: false, filePaths: [out]}),
                    showSaveDialog: async (_, options) => { main.saved.push(options.defaultPath); return {canceled: false, filePath: out}; }};
  }, out);
  const got = async (n, click) => { await click(); return until('chosen ' + n, () => asked('chosen')[from + n]); };
  await page.locator('.favRow b', {hasText: 'First <x>'}).click();
  assert.deepEqual(await got(0, () => page.click('#favExport')), {kind: 'exportFavourite', id: null, paths: [out], picked: [[0, 'First <x>']]});
  await page.locator('.favRow b', {hasText: 'Second'}).click({modifiers: [MAIN]});
  assert.deepEqual(await got(1, () => page.click('#favExport')), {kind: 'favExport', id: null, paths: [out], picked: [[0, 'First <x>'], [1, 'Second']]});
  assert.deepEqual(await got(2, () => page.click('#favExportAll')), {kind: 'exportFavourites', id: null, paths: [out]});
  assert.deepEqual(await got(3, () => page.click('#favImport')), {kind: 'importFavourites', id: null, paths: [out]});
  assert.deepEqual(await app.evaluate(({app: main}) => main.saved), ['First _x_.fav', 'Helix favourites.json']);
});

test('in another order the numbers stay the Floor\u2019s, Shift takes what is shown between, and nothing is moved', async () => {
  const names = [['Pear', 'Reverb'], ['apple', 'Amp'], ['Plum', ''], ['fig', 'Amp']];
  const all = by => give({type: 'favourites', favourites: {...favourites, by, list: names.map(([name, category], number) => ({number, name, category, model: 'M'}))}});
  const rows = () => page.locator('#favs .favRow[data-favourite]').evaluateAll(found => found.map(e => Number(e.dataset.favourite)));
  const picked = () => page.locator('#favs .favRow.on[data-favourite]').evaluateAll(found => found.map(e => Number(e.dataset.favourite)));
  const before = asked('fav').length;
  await page.selectOption('#favBy', 'name');
  assert.deepEqual(await next('fav', before), {what: 'sort', by: 'name'});
  await all('name');
  await until('by name', async () => (await rows()).join() === '1,3,0,2');
  await page.locator('[data-favourite="3"]').click();
  assert.ok(await page.locator('#favUp').isDisabled() && await page.locator('#favDown').isDisabled());
  await page.locator('[data-favourite="2"]').click({modifiers: ['Shift']});
  assert.deepEqual(await picked(), [3, 0, 2]);
  await all('category');
  await until('by category', async () => (await rows()).join() === '1,3,0,2');
  assert.deepEqual(await page.locator('#favs h3').allInnerTexts(), ['Amp', 'Reverb', 'Other']);
  await all('device');
  await until('as on the Floor', async () => (await rows()).join() === '0,1,2,3');
});

test('an empty place takes one, by the button or a double-click', async () => {
  const place = {dsp: 0, lane: 1, place: 2};
  await give({type: 'favourites', favourites: {...favourites, block: null, place}});
  const before = asked('fav').length;
  await page.locator('.favRow b', {hasText: 'Second'}).click();
  assert.equal(await page.locator('#favUse').innerText(), 'Put in the empty place');
  await page.click('#favUse');
  assert.deepEqual(await next('fav', before), {what: 'add', number: 1, name: 'Second', at: place});
  await page.locator('.favRow b', {hasText: 'First <x>'}).dblclick();
  assert.deepEqual(await next('fav', before + 1), {what: 'add', number: 0, name: 'First <x>', at: place});
});

const act = () => page.evaluate(() => { const at = document.activeElement; return at.id || at.dataset.favourite || at.tagName; });
const inSight = selector => page.locator(selector).evaluate(node => {
  const r = node.getBoundingClientRect(), at = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  return node === at || node.contains(at);
});
const long = {...favourites, list: Array.from({length: 60}, (_, number) => ({number, name: 'Fav ' + number, model: 'M', category: ''})),
              irs: Array.from({length: 120}, (_, n) => ({slot: n + 1, name: 'Cab ' + n}))};

test('a question asked far down a list is in sight, with the keys on its Cancel, and the list stays where it was', async () => {
  await give({type: 'favourites', favourites: long});
  await until('the long lists', async () => await page.locator('#ir120').count());
  const at = () => page.evaluate(() => document.getElementById('favView').scrollTop);
  for (const [row, entry] of [['#ir110', 'Clear...'], ['[data-favourite="50"]', 'Delete...']]) {
    await page.locator('#favView').hover();
    await page.mouse.wheel(0, 1500);
    await until('the list scrolled', async () => await at() > 500);
    await page.locator(row).scrollIntoViewIfNeeded();
    assert.ok(await inSight('#back'), 'the page\u2019s head stays');
    await page.locator(row).click({button: 'right'});
    const from = await at();
    await page.locator('#contextMenu button', {hasText: entry}).click();
    assert.ok(await inSight('#favYes') && await inSight('#favNo'), entry);
    assert.equal(await act(), 'favNo');
    await give({type: 'favourites', favourites: long});           // (the host says something meanwhile)
    await new Promise(done => setTimeout(done, 100));
    assert.equal(await act(), 'favNo');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#favYes').count(), 0);
    assert.ok(Math.abs(await at() - from) < 2);
    assert.equal(await act(), row.startsWith('#') ? row.slice(1) : '50');
  }
});

test('Escape closes the question first, then the page; leaving the page drops the question', async () => {
  const exits = () => asked('exit').length, before = exits();
  const open = async () => { await page.locator('[data-favourite="2"]').click(); await page.click('#favDelete'); };
  await open();
  await page.keyboard.press('Escape');
  await new Promise(done => setTimeout(done, 100));
  assert.deepEqual([await page.locator('#favYes').count(), exits()], [0, before]);
  assert.equal(await act(), 'favDelete');
  await page.keyboard.press('Escape');
  await until('the page left', () => exits() === before + 1);
  for (const leave of [() => page.click('#back'), () => app.evaluate(({app: main}) => { main.menu.getMenuItemById('workbench').click(); main.openCommandPage('favourites'); }),
                       async () => { await page.click('#tabGeq'); await page.click('#tabFav'); }]) {
    await app.evaluate(({app: main}) => main.openCommandPage('favourites'));
    await page.locator('#favDelete').waitFor();
    await open();
    await leave();
    await until('no question', async () => await page.locator('#favYes').count() === 0);
  }
  await app.evaluate(({app: main}) => main.openCommandPage('favourites'));
});

test('a row and a button keep the keys when the lists are drawn again', async () => {
  await page.locator('[data-favourite="3"]').focus();
  await page.keyboard.press('Enter');
  assert.equal(await act(), '3');
  await page.locator('#favDown').focus();
  const before = asked('fav').length;
  await page.keyboard.press('Enter');
  assert.deepEqual(await next('fav', before), {what: 'move', number: 3, name: 'Fav 3', by: 1});
  await give({type: 'favourites', favourites: {...long, copied: 'X'}});
  await until('drawn again', () => page.locator('#favPaste').isEnabled());
  assert.equal(await act(), 'favDown');
  await page.click('#favRename');
  await page.keyboard.press('Escape');
  assert.equal(await act(), 'favRename');
});
