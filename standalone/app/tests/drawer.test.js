'use strict';
// The drawer's width, set by its right edge: the mouse and the arrow keys, within its limits, and the choice told to the host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, page;

const until = async (what, check, ms = 6000) => {
  for (const end = Date.now() + ms; ;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
const asked = () => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line))
  .filter(line => line.name === 'drawerWidth').map(line => line.value);
const width = () => page.evaluate(() => Math.round(document.getElementById('drawer').getBoundingClientRect().width));
async function pull(to) {
  const box = await page.locator('#dgrip').boundingBox(), left = await page.evaluate(() => document.getElementById('drawer').getBoundingClientRect().left);
  const before = asked().length, y = box.y + box.height / 2;
  await page.mouse.move(box.x + box.width / 2, y);
  await page.mouse.down();
  await page.mouse.move(left + to, y, {steps: 4});
  await page.mouse.up();
  return until('the width told', () => asked()[before]);
}

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-drawer-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => page.evaluate(() => visible === true));
  await page.locator('#rail button').first().click();
  await page.locator('#dgrip').waitFor();
});
test.after(async () => {
  if (app) await app.close();
  fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('the edge is dragged, and stops at its limits', async () => {
  assert.equal(await pull(450), 450);
  // (the widest leaves room for the chain, so it follows the window's own width)
  const [inner, most] = await page.evaluate(() => [innerWidth, workbenchDrawerWidth(5000, innerWidth)]);
  assert.ok(most > 450 && most <= 640 && most < inner, `${most} of ${inner}`);
  assert.equal(await pull(2000), most);
  assert.equal(await pull(10), 300);
});

test('the arrow keys move it in steps', async () => {
  await pull(400);
  const before = asked().length;
  await page.locator('#dgrip').press('ArrowRight');
  await until('wider', () => asked().length > before);
  assert.equal(asked().at(-1), 416);
});
