'use strict';
// The first page: HX Edit's files are nowhere, and the player says where the installer is. The host is talk_host.js.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
const NAME = 'HX Edit v3.82 Installer.exe', LINUX = process.env.HXU_SYSTEM ? process.env.HXU_SYSTEM !== 'win32' : process.platform !== 'win32';
let app, folder, downloads, drivers, workbench, status, first, log = '';
const until = async (what, check, ms = 8000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-2000));
    await new Promise(done => setTimeout(done, 25));
  }
};
const sent = () => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line));
const says = line => workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'answers', value: [line]}));
const needs = more => says({type: 'hxfiles', needed: true, why: 'HX Edit is not installed on this PC.', wrong: '', busy: false, installers: [{name: NAME, size: 1000}], ...more});
const seen = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children
  .find(view => view.webContents && view.webContents.getURL().endsWith('/first.html')).getVisible());
const text = id => first.locator('#' + id).innerText();

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-first-'));
  [downloads, drivers] = ['Downloads', 'drivers'].map(name => path.join(folder, name));
  for (const each of [downloads, drivers, path.join(drivers, 'usb.inf_amd64_1')]) fs.mkdirSync(each);
  const env = {...process.env, HXU_OFFSCREEN: '1',
               HXU_HOST: JSON.stringify([process.execPath, path.join(__dirname, 'talk_host.js'), path.join(folder, 'sent.jsonl')])};
  delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  app.process().stderr.on('data', data => { log += data; });
  const at = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
  [workbench, status, first] = [await at('workbench.html'), await at('status.html'), await at('first.html')];
  await until('a state', () => workbench.evaluate(() => typeof state !== 'undefined' && !!state && !!state.preset));
  assert.deepEqual(await app.evaluate(({app: main}) => main.firstPlaces()), {downloads: '', drivers: ''});       // (never the real ones in a test)
  await app.evaluate(({app: main}, places) => {
    main.firstPlaces = () => places;
    main.opened = [];
    main.outside = async url => { main.opened.push(url); };
    main.asked = [];
    main.dialogs.showOpenDialog = async (_window, options) => { main.asked.push(options); return {canceled: false, filePaths: ['C:\\x\\HX Edit Installer.exe']}; };
  }, {downloads, drivers});
});
test.after(async () => {
  if (app) await app.close().catch(() => {});
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('it is not there until the host needs it, and then lies over all', async () => {
  assert.equal(await seen(), false);
  await needs();
  await until('the page', seen);
  assert.equal(await text('why'), 'HX Edit is not installed on this PC.');
  const all = await first.locator('main').innerText();
  assert.match(all, /3\.82/);
  assert.match(all, /never run/);
  assert.match(all, /sign in \(an account is free\) and to accept its terms/);
  if (LINUX) assert.match(all, /HX Edit itself does not run here/);
  assert.equal(await status.locator('#text').innerText(), '');
  const top = await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children.filter(view => view.getVisible()).at(-1).webContents.getURL());
  assert.match(top, /first\.html$/);
});

test('Escape does not take it away and Preferences do not open over it', async () => {
  await first.keyboard.press('Escape');
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('preferences').click());
  assert.equal(await seen(), true);
  assert.equal(sent().filter(line => line.name === 'preferences').length, 0);
});

test('Line 6\'s page of that file opens in the browser, and the one of all files, by addresses the page cannot choose', async () => {
  await first.locator('#download').click();
  await first.locator('#software').click();
  await until('opened', () => app.evaluate(({app: main}) => main.opened.length === 2));
  assert.deepEqual(await app.evaluate(({app: main}) => main.opened), ['https://line6.com/software/readeula.html?rid=12927', 'https://line6.com/software/']);
});

test('the driver is spoken of on Windows only, while it is missing', async () => {
  if (LINUX) { assert.doesNotMatch(await first.locator('main').innerText(), /driver/i); return; }
  await until('the driver', () => first.locator('#driver').isVisible());
  assert.match(await text('driver'), /have not tried a PC that has only that one/);
  assert.equal(await first.locator('#maybe').isVisible(), false);
  fs.mkdirSync(path.join(drivers, 'l6winusb.inf_amd64_1'));
  await until('no word', async () => !await first.locator('#driver').isVisible());
  assert.doesNotMatch(await first.locator('main').innerText(), /driver/i);
});

test('an installer among the downloads is offered once it is all there, and taken only by the button', async () => {
  const file = path.join(downloads, NAME), offered = () => first.locator('#found').isVisible();
  fs.writeFileSync(file, Buffer.alloc(400));
  await new Promise(done => setTimeout(done, 6500));       // (two looks and more)
  assert.equal(await offered(), false);
  fs.writeFileSync(file, Buffer.alloc(1000));
  await until('the offer', offered, 12000);
  assert.match(await text('found'), /Found HX Edit's installer in Downloads/);
  if (process.env.HXU_SHOT) await first.screenshot({path: process.env.HXU_SHOT});
  assert.equal(sent().some(line => line.name === 'chosen'), false);
  await first.locator('#use').click();
  await until('chosen', () => sent().some(line => line.name === 'chosen'));
  assert.deepEqual(sent().find(line => line.name === 'chosen').value, {kind: 'hxInstaller', id: null, paths: [file]});
  await needs({busy: true});
  await until('busy', () => first.locator('#use').isDisabled());
  await needs({wrong: 'This file is damaged.'});
  await until('said', async () => await text('note') === 'This file is damaged.');
  fs.rmSync(file);
  await until('no offer any more', async () => !await offered());
  fs.writeFileSync(path.join(folder, 'sent.jsonl'), '');
});

test('the installer chosen goes to the host, which is waited for', async () => {
  await first.locator('#choose').click();
  await until('chosen', () => sent().some(line => line.name === 'chosen'));
  assert.deepEqual(sent().find(line => line.name === 'chosen').value, {kind: 'hxInstaller', id: null, paths: ['C:\\x\\HX Edit Installer.exe']});
  const [options] = await app.evaluate(({app: main}) => main.asked);
  assert.deepEqual([options.filters[0].extensions, options.properties], [['exe'], ['openFile']]);
  await needs({busy: true});
  await until('busy', () => first.locator('#choose').isDisabled());
  assert.match(await text('note'), /being read/);
  await needs({wrong: 'This file is damaged.'});
  await until('said', async () => await text('note') === 'This file is damaged.');
  assert.equal(await first.locator('#choose').isDisabled(), false);
});

test('it goes once the files are there, and with a host that ends', async () => {
  await says({type: 'hxfiles', needed: false});
  await until('gone', async () => !await seen());
  let looks = await app.evaluate(({app: main}) => { const places = main.firstPlaces(); main.looks = 0; main.firstPlaces = () => { main.looks++; return places; }; });
  await new Promise(done => setTimeout(done, 3500));
  looks = await app.evaluate(({app: main}) => main.looks);
  assert.equal(looks, 0, 'nothing is looked into while it is closed');
  await needs();
  await until('there again', seen);
  await workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'die'}));
  await until('gone with it', async () => !await seen());
});
