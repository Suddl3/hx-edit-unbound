'use strict';
// A finger on the chain and on the preset list: moved at once it scrolls, rested first it drags. And the tempo tapped for one preset
// is not shown on the next. In the real window with the made-up host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, page, sheet;
const sleep = ms => new Promise(done => setTimeout(done, ms));
const until = async (what, check, ms = 6000) => {
  for (const end = Date.now() + ms; ;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await sleep(20);
  }
};
const at = file => until(file, () => app.windows().find(p => p.url().endsWith('/' + file)));
const asked = name => (fs.existsSync(path.join(folder, 'sent.jsonl')) ? fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8') : '')
  .split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(line => line.name === name).length;
const middle = async spot => { const b = await spot.boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
async function finger(on, from, to, rest) {
  const line = await on.context().newCDPSession(on), touch = (type, x, y) => line.send('Input.dispatchTouchEvent', {type, touchPoints: type === 'touchEnd' ? [] : [{x, y, id: 1}]});
  await touch('touchStart', ...from);
  await sleep(rest);
  for (let i = 1; i <= 10; i++) { await touch('touchMove', from[0] + (to[0] - from[0]) * i / 10, from[1] + (to[1] - from[1]) * i / 10); await sleep(15); }
  await touch('touchEnd');
  await line.detach();
}

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-fingers-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await at('workbench.html');
  sheet = await at('sheet.html');
  await page.locator('#board .tile[data-id]').first().waitFor();
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('a block is dragged by a finger that has rested on it, and only then', async () => {
  const tile = page.locator('#board .tile[data-id^="block"]').first(), spot = page.locator('#board .slot.spot:not(.locked):visible').last();
  const from = await middle(tile), to = await middle(spot);
  await page.evaluate(() => { window.lifts = 0; new MutationObserver(() => { if (document.querySelector('.ghost')) lifts++; }).observe(document.body, {childList: true}); });
  await finger(page, from, to, 0);
  assert.equal(await page.evaluate(() => lifts), 0);
  await finger(page, from, to, 450);
  assert.ok(await page.evaluate(() => lifts) > 0);
  await until('nothing left of it', () => page.evaluate(() => !document.querySelector('.ghost, .lifted, .resting') && !dragging));
});

test('a quick swipe lifts nothing on a page that was busy and hears of it late', async () => {
  const tile = page.locator('#board .tile[data-id^="block"]').first(), [x, y] = await middle(tile);
  const lifted = await page.evaluate(([px, py]) => new Promise(done => {
    const on = document.elementFromPoint(px, py), at = performance.now();
    const send = (type, dx, when) => {
      const e = new PointerEvent(type, {bubbles: true, cancelable: true, pointerType: 'touch', pointerId: 7, isPrimary: true, button: type === 'pointermove' ? -1 : 0, buttons: 1, clientX: px + dx, clientY: py});
      Object.defineProperty(e, 'timeStamp', {value: when});
      on.dispatchEvent(e);
    };
    send('pointerdown', 0, at);
    setTimeout(() => {                                  // (the timer of the rest has run by now; the finger moved long before)
      const rested = !!document.querySelector('.resting');
      for (let i = 1; i <= 5; i++) send('pointermove', 12 * i, at + 15 * i);
      const ghost = !!document.querySelector('.ghost');
      send('pointerup', 60, at + 90);
      done([rested, ghost, !!document.querySelector('.resting')]);
    }, 450);
  }), [x, y]);
  assert.deepEqual(lifted, [true, false, false]);
});

test('a preset is dragged by a finger that has rested on it, else the list scrolls', async () => {
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  const row = n => sheet.locator(`#grid [data-place="${n}"]`), top = () => sheet.evaluate(() => document.getElementById('grid').scrollTop);
  await row(40).waitFor();
  await sheet.evaluate(() => { document.getElementById('grid').scrollTop = 0; });
  const [x, y] = await middle(row(24));
  await finger(sheet, [x, y], [x, y - 120], 0);
  await until('it scrolled', async () => await top() > 20);
  assert.equal(await sheet.evaluate(() => stage), '');
  for (let was = -1; was !== await top();) { was = await top(); await sleep(200); }          // (it runs on for a moment)
  await sheet.evaluate(() => { document.getElementById('grid').scrollTop = 0; });
  await finger(sheet, await middle(row(2)), await middle(row(14)), 450);
  await until('it is asked for', () => sheet.evaluate(() => stage !== ''));
  assert.equal(await top(), 0);
});

test('a tempo that was tapped is not shown on another preset', async () => {
  const shown = () => page.locator('#tempoValue').innerText();
  await page.evaluate(() => { tapTempo(); tempoTaps = [performance.now() - 300]; tapTempo(); });
  assert.notEqual(await shown(), await page.evaluate(() => state.tempo.toFixed(1)));
  await page.evaluate(() => { state = {...state, preset: {...state.preset, number: state.preset.number + 1}}; render(); });
  assert.equal(await shown(), await page.evaluate(() => state.tempo.toFixed(1)));
  const before = asked('tempo');
  await sleep(1200);
  assert.equal(asked('tempo'), before);
});

test('a full store says that all its numbers are taken', async () => {
  const words = await page.evaluate(() => {
    const numbers = Object.fromEntries(Array.from({length: 128}, (_, n) => [n + 1, {id: null, name: 'Other', what: 'unknown'}]));
    const box = () => document.querySelector('.ampsend').innerText;
    lib = {...lib, amps: {lo: 1, hi: 128, rows: {}, numbers, nextFree: null}};
    ampSendDialog({id: 'one', name: 'One'});
    const full = box();
    ampClose();
    delete numbers[7]; lib.amps.nextFree = 7;
    ampSendDialog({id: 'one', name: 'One'});
    const free = box();
    ampClose();
    return [full, free];
  });
  assert.match(words[0], /All 128 numbers are taken/);
  assert.doesNotMatch(words[1], /numbers are taken/);
});
