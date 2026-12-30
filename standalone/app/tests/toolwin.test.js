'use strict';
// TONE3000's site popped out into a window of its own: resizing, both windows, and what takes the site away while it is out.
// (tone.test.js: popping out, docking and bringing to the front.) The site is made up; nothing leaves this PC.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {crash} = require('./crash.js');

const APP = path.join(__dirname, '..');
let app, folder, workbench, server;

const until = async (what, check, ms = 8000) => {
  for (const end = Date.now() + ms; ;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 25));
  }
};
const sent = name => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('"' + name + '"').length - 1;
const rail = () => workbench.locator('#rail button', {hasText: 'TONE3000'});
const frame = () => workbench.locator('#vbody .t3web');
const windows = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().length);
const bounds = () => app.evaluate(({app: main}) => main.tone.view && main.tone.view.getBounds());
const title = () => app.evaluate(({app: main}) => main.tone.view && main.tone.view.webContents.getTitle());
// Code run with `own`, the window the site is popped out into, or with `main`, the editor's.
const on = (which, body) => app.evaluate(({app: the, BaseWindow}, [name, code]) => {
  const all = BaseWindow.getAllWindows(), own = all.find(w => w.contentView.children.includes(the.tone.view) && w.getTitle() === 'TONE3000');
  return new Function(name, code)(name === 'own' ? own : all.find(w => w.getTitle() !== 'TONE3000'));
}, [which, body]);
const fills = () => until('the site fills its window', async () => {
  const size = await on('own', 'return own.getContentBounds();'), view = await bounds();
  return view.x === 0 && view.y === 0 && view.width === size.width && view.height === size.height && size;
});
const inPlace = () => until('the site is in its frame', async () => {
  const box = await frame().boundingBox(), view = await bounds();
  return !!box && !!view && ['x', 'y', 'width', 'height'].every(key => Math.abs(view[key] - box[key]) <= 2) && view;
});
async function openSite() {
  if (!await frame().isVisible()) await rail().click();
  await until('the site', async () => await title() === 'Made-up site');
  await inPlace();
}
async function popOut() {
  await workbench.locator('#vhead button', {hasText: 'Pop out'}).click();
  await until('its own window', async () => await windows() === 2);
  await until('back on the chain', async () => !await frame().isVisible());
}
// The site is gone, its window too, and the page offers it anew.
async function gone() {
  await until('the site is gone', async () => !await bounds());
  assert.equal(await windows(), 1);
  await until('the rail no longer says it is out', async () => !(await rail().getAttribute('class') || '').split(' ').includes('out'));
}
async function start() {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-toolwin-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl'),
               HXU_STUB_TONE: `http://127.0.0.1:${server.address().port}/callback`};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  workbench = await until('the Workbench', () => app.windows().find(page => page.url().endsWith('/workbench.html')));
  await workbench.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => workbench.evaluate(() => visible === true));
  await app.evaluate(({session}) => {
    session.fromPartition('persist:tone3000').protocol.handle('https', () =>
      new Response('<title>Made-up site</title><p>made up</p>', {headers: {'content-type': 'text/html'}}));
  });
}
async function stop() {
  if (app) await app.close();
  app = null;
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
}

test.before(async () => {
  server = http.createServer((_request, answer) => answer.end('All done.'));
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  await start();
});
test.after(async () => { await stop(); server.close(); });

test('popped out, the site follows the size of its window, also after it was minimized', async () => {
  await openSite();
  await popOut();
  await fills();
  for (const [width, height] of [[800, 600], [1000, 700]]) {
    await on('own', `own.setSize(${width}, ${height});`);
    await until('the new size', async () => Math.abs((await on('own', 'return own.getSize();'))[0] - width) <= 2);
    await fills();
  }
  if (process.platform === 'linux') return;               // (there no window that never takes the focus, as off the screen, is minimized)
  await on('own', 'own.minimize();');
  await until('minimized', () => on('own', 'return own.isMinimized();'));
  await on('own', 'own.restore();');
  await until('back', async () => !await on('own', 'return own.isMinimized();'));
  assert.ok((await fills()).width > 500);
});

test('the editor\'s window resized meanwhile: docked, the site is where its frame is now', async () => {
  await on('main', 'main.setSize(1200, 800);');
  await until('the new size', () => workbench.evaluate(() => innerWidth < 1250));
  await on('own', 'own.close();');
  await until('docked', async () => await windows() === 1);
  await inPlace();
});

test('docked, the site follows the size of the editor\'s window', async () => {
  const before = await bounds();
  await on('main', 'main.setSize(1500, 950);');
  await until('it grew', async () => (await bounds()).width > before.width);
  await inPlace();
});

test('the site\'s page gone while it is out: its window goes, and it opens again', async () => {
  await popOut();
  await crash(app, await app.evaluate(({app: main}) => main.tone.view.webContents.getURL()));
  await gone();
  await openSite();
});

test('the host gone while it is out: its window goes with it', async () => {
  await popOut();
  await workbench.evaluate(() => window.chrome.webview.postMessage(JSON.stringify({name: 'die', value: null})));
  await gone();
  await until('the host is there again', () => sent('ready') >= 2);
});

test('the editor closed while the site is out: both windows go', async () => {
  await stop();
  await start();
  await openSite();
  await popOut();
  const process_ = app.process();
  const ended = new Promise(done => process_.once('exit', done));
  await on('main', 'setImmediate(() => main.close());');
  await Promise.race([ended, new Promise((_, no) => setTimeout(() => no(new Error('the program did not end')), 8000))]);
  app = null;
  await stop();
});

test('docked by closing its window while the page asks something: the site does not lie over the question', async () => {
  await start();
  await openSite();
  await popOut();
  await workbench.evaluate(() => { const box = document.createElement('div'); box.className = 'modal'; box.id = 'asked'; document.body.append(box); });
  await on('own', 'own.close();');
  await until('docked', async () => await windows() === 1);
  const shown = () => app.evaluate(({app: main}) => main.tone.view.getVisible());
  await new Promise(done => setTimeout(done, 300));
  assert.equal(await shown(), false);
  await workbench.evaluate(() => document.getElementById('asked').remove());
  await until('the site again', shown);
  await inPlace();
});
