'use strict';
// The Levels page's Cancel and its line, in the real window with the made-up host (stub/host.js).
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
const asked = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(line => line.name === 'levels').map(line => line.value.do); }
  catch (_) { return []; }
};
const give = message => app.evaluate(({webContents}, text) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).send('page', text);
}, JSON.stringify(message));
let turn = 0;
// The Levels page with this job running; whether its Cancel is seen.
async function cancelShown(running, more = {}) {
  const progress = 'job ' + ++turn;
  await give({type: 'session', kind: 'status', data: {text: '', levelPage: true, busy: !!running, level: {running, progress, rows: [], presets: [], undo: null, ...more}}});
  if (running) await page.locator('.lvprog', {hasText: progress}).waitFor();
  return page.locator('.lvl button', {hasText: /^Cancel$/}).isVisible();
}

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-level-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => page.evaluate(() => visible === true));
  await page.evaluate(() => setView('open', 'level'));
  await until('the page asks for it', () => asked().includes('open'));
});
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100}); });

test('Cancel is there for an Apply and an Undo where the host can stop them, for a scan always', async () => {
  for (const running of ['apply', 'undo']) {
    assert.equal(await cancelShown(running), false);
    assert.equal(await cancelShown(running, {stops: true}), true);
    assert.match(await page.locator('.lvl button', {hasText: /^Cancel$/}).getAttribute('title'), /already done stay done/);
  }
  assert.equal(await cancelShown('scan'), true);
  assert.match(await page.locator('.lvl button', {hasText: /^Cancel$/}).getAttribute('title'), /put back as they were/);
  await cancelShown('apply', {stops: true});
  await page.locator('.lvl button', {hasText: /^Cancel$/}).click();
  await until('the stop', () => asked().includes('levelCancel'));
  assert.equal(await cancelShown(null, {stops: true}), false);
});

test('Why nothing was applied is said beside the buttons', async () => {
  const text = 'Save or undo your changes to this preset first.';
  await give({type: 'session', kind: 'status', data: {text, levelPage: true, busy: false, level: {running: null, rows: [], presets: [], undo: null, stops: true}}});
  await page.locator('.lvl .bar', {hasText: text}).waitFor();
});

test('Closing Levels in a job says what becomes of the presets', async () => {
  for (const [running, words] of [['apply', /already done stay done, and Undo can put them back/], ['undo', /already done stay done\.$/], ['scan', /puts the presets back as they were/]]) {
    await cancelShown(running, {stops: true});
    const answer = page.evaluate(() => { const asks = confirmBox; let said; confirmBox = text => { said = text; return Promise.resolve(false); };
      try { setView('close', 'level'); return said; } finally { confirmBox = asks; } });
    assert.match(String(await answer), words, running);
  }
  await cancelShown(null);
});

test('Where nothing can be measured the page is the host\'s word on it, with nothing to press', async () => {
  const text = 'Measuring levels and recording your guitar work only on Windows for now.';
  await page.evaluate(() => { setView('close', 'level'); setView('open', 'level'); });
  await give({type: 'session', kind: 'status', data: {text, levelPage: true, busy: false, level: null}});
  await page.locator('.lvl', {hasText: text}).waitFor();
  assert.equal(await page.locator('.lvl button').count(), 0);
});
