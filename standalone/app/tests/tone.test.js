'use strict';
// TONE3000's view: where it may go, and that it is shut in. The site is a stand-in; nothing leaves this PC.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {crash} = require('./crash.js');
const {isTone, isCallback, toWindow} = require('../lib/tone.js');

const APP = path.join(__dirname, '..');
const until = async (what, check, ms = 6000) => {
  for (const end = Date.now() + ms; ;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 25));
  }
};

test('only the site itself', () => {
  for (const good of ['https://www.tone3000.com/api/v1/select?x=1', 'https://tone3000.com']) assert(isTone(good), good);
  for (const bad of ['http://www.tone3000.com/', 'https://tone3000.com.evil.example/', 'https://eviltone3000.com/', 'https://a@tone3000.com/',
                     'https://tone3000.com:8443/', 'file:///c:/x', 'javascript:1', '', null]) assert(!isTone(bad), String(bad));
});
test('only the host\'s own address', () => {
  const own = 'http://127.0.0.1:5000/callback';
  assert(isCallback(own + '?code=1', own));
  for (const bad of ['http://127.0.0.1:5001/callback', 'http://127.0.0.1:5000/callback2', 'http://127.0.0.1:5000/', 'http://localhost:5000/callback']) assert(!isCallback(bad, own), bad);
  assert(!isCallback('http://example.com:80/x', 'http://example.com:80/x') && !isCallback(own, null));
});
test('the page\'s pixels', () => {
  assert.deepStrictEqual(toWindow({x: 150, y: 75, w: 300, h: 30}, 1.5), {x: 100, y: 50, width: 200, height: 20});
  assert.strictEqual(toWindow({x: 1}, 1), null);
});

test('in the window', async t => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-tone-')), sentFile = path.join(folder, 'sent.jsonl');
  const taken = [], server = http.createServer((request, answer) => { taken.push(request.url); answer.end('All done.'); });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  const callback = `http://127.0.0.1:${server.address().port}/callback`;
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: sentFile, HXU_STUB_TONE: callback};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  t.after(async () => { await app.close(); server.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 5}); });
  const workbench = await until('the Workbench', () => app.windows().find(page => page.url().endsWith('/workbench.html')));
  await workbench.locator('#board .tile[data-id]').first().waitFor();
  await app.evaluate(({session}) => {
    global.asked = [];
    session.fromPartition('persist:tone3000').protocol.handle('https', request => {
      global.asked.push(request.url);
      return new Response('<title>site</title><p>made up</p>', {headers: {'content-type': 'text/html'}});
    });
  });
  const at = () => app.evaluate(({app: main}) => main.tone.view && main.tone.view.webContents.getURL());
  const go = url => app.evaluate(({app: main}, to) => main.tone.view.webContents.executeJavaScript(`location.href = ${JSON.stringify(to)}; 1`), url);

  await app.evaluate(({app: main}, back) => { main.tone.open('https://example.com/', back); }, callback);
  assert.strictEqual(await at(), null);
  await workbench.locator('#rail button', {hasText: 'TONE3000'}).click();
  await until('the site', async () => await at() === 'https://www.tone3000.com/start');
  await until('drawn', () => app.evaluate(({app: main}) => main.tone.view.webContents.getTitle() === 'site'));
  assert(await app.evaluate(({app: main}) => main.tone.view.getVisible()));
  const box = await workbench.locator('#vbody .t3web').boundingBox();
  const bounds = () => app.evaluate(({app: main}) => main.tone.view.getBounds());
  await until('its place on the page', async () => { const b = await bounds(); return Math.abs(b.x - box.x) <= 1 && Math.abs(b.y - box.y) <= 1 && Math.abs(b.width - box.width) <= 2 && b.height > 100; });
  assert.strictEqual(await workbench.locator('.t3web .notopen').count(), 0);

  const inside = await app.evaluate(({app: main}) => main.tone.view.webContents.executeJavaScript(
    '({node: typeof require + typeof process, webview: !!(window.chrome && window.chrome.webview)})'));
  assert.deepStrictEqual(inside, {node: 'undefinedundefined', webview: false});
  assert(await app.evaluate(({app: main, session}) => main.tone.view.webContents.session !== session.defaultSession));

  for (const bad of ['https://example.com/', callback + '2', 'http://www.tone3000.com/']) await go(bad);
  await new Promise(done => setTimeout(done, 300));
  assert.strictEqual(await at(), 'https://www.tone3000.com/start');
  assert(!(await app.evaluate(() => global.asked)).some(url => url.includes('example.com')) && taken.length === 0);
  await go(callback + '?code=1');
  await until('the picked tone', () => taken.includes('/callback?code=1'));
  const answered = () => app.evaluate(({app: main}) => main.tone.view.webContents.executeJavaScript('document.body.textContent'));
  await until('the host\'s answer', async () => await answered() === 'All done.');

  // Popped out: the same view in a window of its own, the Workbench back on the chain. Closing that window docks it.
  const windows = () => app.evaluate(({app: main, BaseWindow}) => BaseWindow.getAllWindows().map(w => w.contentView.children.includes(main.tone.view)));
  const rail = workbench.locator('#rail button', {hasText: 'TONE3000'}), count = () => app.evaluate(() => global.asked.length);
  const asked = await count();
  for (const back of ['its window closed', 'the rail']) {
    await workbench.locator('#vhead button', {hasText: 'Pop out'}).click();
    await until('its own window', async () => (await windows()).length === 2);
    assert.deepStrictEqual((await windows()).sort(), [false, true]);
    await until('the chain', async () => !await workbench.locator('#vbody .t3web').isVisible());
    await app.evaluate(({app: main}) => main.tone.shown(false));
    assert(await app.evaluate(({app: main}) => main.tone.view.getVisible()), 'it stays, whatever the Workbench shows');
    await app.evaluate(({app: main}) => main.tone.shown(true));
    await until('it fills its window', () => app.evaluate(({app: main, BaseWindow}) => {
      const own = BaseWindow.getAllWindows().find(w => w.contentView.children.includes(main.tone.view)), b = main.tone.view.getBounds();
      return b.x === 0 && b.y === 0 && b.width === own.getContentBounds().width && b.height === own.getContentBounds().height && b.width > 300;
    }));
    if (back === 'the rail') await rail.click();
    else await app.evaluate(({app: main, BaseWindow}) => BaseWindow.getAllWindows().find(w => w.contentView.children.includes(main.tone.view)).close());
    await until('docked by ' + back, async () => (await windows()).join() === 'true');
    await until('on its page again', async () => { const b = await workbench.locator('#vbody .t3web').boundingBox(), v = await bounds();
      return !!b && Math.abs(v.x - b.x) <= 1 && Math.abs(v.width - b.width) <= 2; });
  }
  assert.strictEqual(await count(), asked, 'the site was not loaded again');

  // Escape in its own window docks it too. Asked to the front, a minimized one is restored; no other is (that would take a
  // maximized window back to its size).
  const popOut = async () => { await workbench.locator('#vhead button', {hasText: 'Pop out'}).click(); await until('popped out', async () => (await windows()).length === 2); };
  const docked = () => until('docked again', async () => (await windows()).join() === 'true');
  const sent = name => fs.readFileSync(sentFile, 'utf8').split('"' + name + '"').length - 1;
  const own = what => app.evaluate(({app: main, BaseWindow}, body) =>
    new Function('own', body)(BaseWindow.getAllWindows().find(w => w.contentView.children.includes(main.tone.view))), what);
  await popOut();
  await own('const restore = own.restore.bind(own); global.restored = 0; own.restore = () => { global.restored++; restore(); };');
  const front = async () => {
    const before = sent('toolFront');
    await workbench.evaluate(() => window.chrome.webview.postMessage(JSON.stringify({name: 'toolFront', value: null})));
    await until('asked to the front', () => sent('toolFront') > before);
  };
  await front();
  assert.strictEqual(await app.evaluate(() => global.restored), 0, 'it was not minimized');
  if (process.platform !== 'linux') {                     // (there no window that never takes the focus, as off the screen, is minimized)
    await own('own.minimize();');
    await until('minimized', () => own('return own.isMinimized();'));
    await front();
    await until('restored', () => app.evaluate(() => global.restored === 1));
  }
  await app.evaluate(({app: main}) => main.tone.view.webContents.sendInputEvent({type: 'keyDown', keyCode: 'Escape'}));
  await docked();
  assert.strictEqual(sent('toolClose'), 0, 'not closed');

  // Popped out, Focus Mode and the Workbench again: it docks as before, by its window and by the rail, and also when its
  // window is closed while Focus Mode is in front.
  const visit = page => app.evaluate(({app: main}, id) => main.menu.getMenuItemById(id).click(), page);
  const shown = () => app.evaluate(({app: main}) => main.tone.view.getVisible());
  const onPage = async () => { const b = await workbench.locator('#vbody .t3web').boundingBox(), v = await bounds();
    return !!b && await shown() && Math.abs(v.x - b.x) <= 1 && Math.abs(v.width - b.width) <= 2; };
  for (const way of ['its window closed', 'the rail', 'its window closed meanwhile']) {
    await popOut();
    await visit('focus');
    await until('Focus Mode', () => workbench.evaluate(() => !visible));
    if (way.endsWith('meanwhile')) {
      await own('own.close();');
      await docked();
      await new Promise(done => setTimeout(done, 300));
      assert(!await shown(), 'not over Focus Mode');
    }
    await visit('workbench');
    await until('the Workbench again', () => workbench.evaluate(() => visible));
    if (way === 'the rail') await rail.click();
    else if (way === 'its window closed') await own('own.close();');
    await docked();
    await until('on its page after ' + way, onPage);
    await new Promise(done => setTimeout(done, 300));
    assert.strictEqual(await count(), asked, 'loaded again after ' + way);
    assert.strictEqual(sent('toolClose'), 0, 'closed after ' + way);
  }

  await app.evaluate(({app: main}) => main.tone.shown(false));
  assert(!await app.evaluate(({app: main}) => main.tone.view.getVisible()));
  await app.evaluate(({app: main}) => main.tone.shown(true));
  // Back from Focus Mode the page asks for the site again. Escape right then leaves it, and it stays away.
  await visit('focus');
  await until('Focus Mode', () => workbench.evaluate(() => !visible));
  await visit('workbench');
  await until('asked again', async () => await count() > asked);
  const tools = sent('tool');
  await app.evaluate(({app: main}) => main.tone.view.webContents.sendInputEvent({type: 'keyDown', keyCode: 'Escape'}));
  await until('closed', async () => await at() === null);
  await until('the host told', () => fs.readFileSync(sentFile, 'utf8').includes('"toolClose"'));
  await until('the page left it', async () => !await workbench.locator('#vbody .t3web').isVisible());
  await new Promise(done => setTimeout(done, 300));
  assert.strictEqual(sent('tool'), tools, 'not asked for again');
  assert.strictEqual(await at(), null);

  // Our own windows lie over the site, whichever of the two came first; the word that the Floor is gone lies over both.
  const sheet = await until('our own windows', () => app.windows().find(page => page.url().endsWith('/sheet.html')));
  const order = () => app.evaluate(({app: main, BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children.map(view =>
    view === main.tone.view ? 'site' : view.webContents.getURL().split('/').pop()).slice(-6));
  const over = ['site', 'sheet.html', 'prefs.html', 'first.html', 'fetching.html', 'status.html'], saveAs = sheet.locator('#form');
  const show = () => app.evaluate(({app: main}, back) => { main.tone.place({x: 10, y: 20, w: 300, h: 200}); main.tone.open('https://www.tone3000.com/start', back); }, callback);
  const openSaveAs = async () => { await app.evaluate(({app: main}) => main.menu.getMenuItemById('saveAs').click()); await saveAs.waitFor(); };
  await openSaveAs();
  await show();
  assert.deepStrictEqual(await order(), over, 'Save As first');
  assert(await saveAs.isVisible());
  await app.evaluate(({app: main}) => main.tone.close());
  await sheet.keyboard.press('Escape');
  await until('Save As closed', async () => !await saveAs.isVisible());
  await show();
  await openSaveAs();
  assert.deepStrictEqual(await order(), over, 'the site first');

  // The Workbench crashes and is loaded again: it knows of no site, so none is left lying over it, docked or popped out.
  const told = () => fs.readFileSync(sentFile, 'utf8').split('"toolClose"').length;
  for (const out of [false, true]) {
    await show();
    if (out) await app.evaluate(({app: main}) => main.tone.pop());
    const before = told();
    await crash(app, '/workbench.html');
    await until('the site is gone too', async () => await at() === null);
    await until('the host told', () => told() === before + 1);
    assert.strictEqual((await windows()).length, 1);
    await until('the page is there again', () => app.evaluate(({webContents}) => Promise.race([
      webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).executeJavaScript('typeof state !== "undefined" && !!state && !!state.preset'),
      new Promise(done => setTimeout(done, 300, false))]).catch(() => false)));
  }
});
