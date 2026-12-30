'use strict';
// A preset, an IR or a favourite dragged out of the window by its row's grip, in the real window with the made-up host
// (stub/host.js). Electron's startDrag is a recorder here: a real drag needs a mouse on the screen.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

const APP = path.join(__dirname, '..');
let app, folder, workbench, sheet, command;

const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
const sent = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); }
  catch (_) { return []; }
};
const chosen = () => sent().filter(line => line.name === 'chosen').map(line => line.value);
const places = () => sent().filter(line => line.name === 'places' && line.value.what !== 'names').map(line => line.value);
const drags = () => app.evaluate(({app: main}) => main.drags);
const out = () => path.join(folder, 'profile', 'drag-out');
const command_page = message => app.evaluate(({webContents}, text) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/command.html')).send('page', text);
}, JSON.stringify(message));
const row = n => sheet.locator(`#grid div[data-place="${n}"]`);
const grip = n => row(n).locator('.grip');
const middle = async locator => { const box = await locator.boundingBox(); return [box.x + box.width / 2, box.y + box.height / 2]; };
// The pointer rests on the grip, which asks for the file; once the host has answered, the grip is dragged.
async function point(page, handle) {
  const before = chosen().length;
  await page.mouse.move(1, 1);
  await handle.hover();
  return until('the file is asked for', () => chosen()[before]);
}
// The host's answer and the picture under the pointer, the first of which a Mac takes its time for.
const made = asked => until('the picture', () => app.evaluate(({app: main}, at) => main.pictured.some(file => file.startsWith(at)), asked.paths[0]));
async function pull(page, handle) {
  const [x, y] = await middle(handle);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 60, y + 20, {steps: 5});
  await page.mouse.up();
}
async function dragged(page, handle) {
  const before = (await drags()).length;
  await pull(page, handle);
  return until('a drag', async () => (await drags())[before]);
}

test.before(async () => {
  folder = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-dragout-')));    // (a Mac's temporary folder is a link)
  fs.mkdirSync(path.join(folder, 'profile', 'drag-out', 'out-9'), {recursive: true});       // (left by an earlier run)
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  const at = file => until(file, () => app.windows().find(p => p.url().endsWith('/' + file)));
  workbench = await at('workbench.html');
  sheet = await at('sheet.html');
  await workbench.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => workbench.evaluate(() => visible === true));
  await app.evaluate(({app: main}) => {
    main.drags = [];
    main.pictured = [];
    const picture = main.getFileIcon.bind(main);
    main.getFileIcon = async file => { try { return await picture(file); } finally { setImmediate(() => main.pictured.push(file)); } };       // (a Linux without icons has none: the plain one)
    main.startDrag = (contents, item) => main.drags.push({page: contents.getURL(), files: item.files, file: item.file, picture: item.icon.getSize().width});
  });
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('what an earlier run left is cleared away', () => {
  assert.ok(!fs.existsSync(path.join(out(), 'out-9')));
});

test('a preset is dragged out by its grip, under the name its export offers', async () => {
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  await until('the list', async () => await sheet.locator('#grid div').count() === 128);
  const name = await row(5).locator('b').innerText();
  const asked = await point(sheet, grip(5));
  assert.equal(asked.kind, 'dragPreset');
  assert.deepEqual(asked.places, [{setlist: 0, number: 5}]);
  assert.equal(path.basename(asked.paths[0]), name.replace(/[<>:"/\\|?*]/g, '_') + '.hlx');
  assert.ok(asked.paths[0].startsWith(out()));
  await made(asked);
  const found = await dragged(sheet, grip(5));
  assert.deepEqual(found.files, asked.paths);
  assert.equal(found.file, asked.paths[0]);
  assert.ok(found.page.endsWith('/sheet.html') && found.picture > 0);
  assert.equal(places().length, 0);                                    // (nothing was moved in the list)
});

test('a pointer that only passes over grips asks the host for nothing', async () => {
  const before = chosen().length;
  for (const n of [20, 24, 28, 32]) await sheet.mouse.move(...await middle(grip(n)));
  await sheet.mouse.move(1, 1);
  await new Promise(done => setTimeout(done, 500));
  assert.equal(chosen().length, before);
});

test('those picked are dragged out together, into a folder of their own', async () => {
  await row(5).locator('b').click();
  await row(7).locator('b').click({modifiers: [MAIN]});
  const asked = await point(sheet, grip(7));
  assert.deepEqual(asked.places, [5, 7].map(number => ({setlist: 0, number})));
  await made(asked);
  assert.deepEqual((await dragged(sheet, grip(7))).files.map(f => path.basename(f)), ['5.hlx', '7.hlx']);
});

test('a drag within the list still moves presets', async () => {
  await row(3).locator('b').click();
  const [x, y] = await middle(row(3).locator('b')), [tx, ty] = await middle(row(10));
  const before = (await drags()).length, asked = chosen().length;
  await sheet.mouse.move(x, y);
  await sheet.mouse.down();
  await sheet.mouse.move(tx, ty, {steps: 6});
  await sheet.mouse.up();
  const moved = await until('the move', () => places()[0]);
  assert.equal(moved.what, 'move');
  assert.deepEqual(moved.from, [{setlist: 0, number: 3}]);
  assert.equal((await drags()).length, before);
  assert.equal(chosen().length, asked);
  await sheet.locator('#no').click();
});

test('a grip dragged before its file is there drags nothing, and says so', async () => {
  const before = (await drags()).length;
  await sheet.evaluate(() => document.querySelector('#p9 .grip').dispatchEvent(new DragEvent('dragstart', {bubbles: true, cancelable: true})));
  await until('the reason', async () => (await sheet.locator('#note').innerText()).includes('not ready'));
  assert.equal((await drags()).length, before);
});

test('our own file let go over the window is no import', async () => {
  const [file] = (await drags()).at(-1).files;
  assert.ok(fs.existsSync(file));
  const drop = paths => app.evaluate(({app: main, ipcMain, webContents}, given) => {
    const contents = webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html'));
    ipcMain.emit('dropped', {sender: contents, senderFrame: contents.mainFrame}, given);
  }, paths);
  const elsewhere = path.join(folder, 'other.hlx'), before = chosen().length;
  fs.writeFileSync(elsewhere, 'x');
  await drop([file]);
  await drop([elsewhere]);
  await until('the other one', () => chosen()[before]);
  assert.equal(chosen().length, before + 1);
  assert.deepEqual(chosen()[before].paths, [elsewhere]);
});

test('favourites and IRs are dragged out by their grips', async () => {
  await sheet.locator('#cancel').click();
  await app.evaluate(({app: main}) => main.openCommandPage('favourites'));
  command = await until('command page', () => app.windows().find(p => p.url().endsWith('/command.html')));
  await until('ready', () => sent().some(line => line.type === 'ready' && line.page === 'command'));
  await command_page({type: 'command', command: {connected: true, preset: 'Made', sources: [], colors: [], types: {}, labelLongest: 16}});
  await command_page({type: 'favourites', favourites: {block: null, copied: null, irs: [{slot: 1, name: 'Room'}, {slot: 4, name: 'Hall'}],
                      list: [{number: 0, name: 'Old: one', model: 'One', category: ''}, {number: 1, name: 'Second', model: 'Two', category: ''}]}});
  const fav = command.locator('.favRow[data-favourite="0"] .grip');
  let asked = await point(command, fav);
  assert.deepEqual([asked.kind, asked.picked, path.basename(asked.paths[0])], ['dragFav', [[0, 'Old: one']], 'Old_ one.fav']);
  await made(asked);
  assert.deepEqual((await dragged(command, fav)).files, asked.paths);
  asked = await point(command, command.locator('#ir4 .grip'));
  assert.deepEqual([asked.kind, asked.slots], ['dragIr', [4]]);
  await made(asked);
  assert.deepEqual((await dragged(command, command.locator('#ir4 .grip'))).files.map(f => path.basename(f)), ['4.wav']);
  assert.equal(await command.locator('.favRow.on').count(), 0);        // (a grip picks nothing)
});

test('a file is not offered once the list it came from is another', async () => {
  const before = (await drags()).length, asks = chosen().length;
  await command_page({type: 'favourites', favourites: {block: null, copied: null, irs: [{slot: 4, name: 'Other'}], list: []}});
  await command.evaluate(() => document.querySelector('#ir4 .grip').dispatchEvent(new DragEvent('dragstart', {bubbles: true, cancelable: true})));
  await made(await until('the file is asked for', () => chosen()[asks]));
  assert.equal((await drags()).length, before);
});

test('the files are gone with the program', async () => {
  assert.ok(fs.readdirSync(out()).length);
  await app.close();
  app = null;
  assert.ok(!fs.existsSync(out()));
});
