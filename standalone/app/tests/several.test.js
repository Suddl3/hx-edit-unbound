'use strict';
// Several blocks of the chain chosen by clicks and keys and cleared, in the real window with the made-up host (stub/host.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {ALL_TEXT, DELETE, MAIN} = require('./here.js');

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
// What was asked under this name since `run` began, once something asked after it has arrived.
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
let turn = 0;
// The state the host would send, with these changes; back once the page has it.
async function reading(more) {
  const saved = {...start, ...more, turn: ++turn};
  await give({type: 'state', state: saved});
  await until('that state', () => page.evaluate(n => state.turn === n, turn));
}
// Until the host has answered all it was asked: each answer brings its own state.
let shot = 0;
async function settled() {
  shot = 1 - shot;
  await page.evaluate(n => window.chrome.webview.postMessage(JSON.stringify({name: 'snapshot', value: n})), shot);
  await until('its last answer', () => page.evaluate(n => state.turn === undefined && state.snapshot === n && localPick === null, shot));
}
const tile = id => page.locator(`#board .tile[data-dsp="0"][data-id="${id}"]`);
const click = (id, ...modifiers) => tile(id).click({modifiers, position: {x: 30, y: 40}});
const chosen = () => page.evaluate(() => [...document.querySelectorAll('#board .tile.chosen')].map(t => t.dataset.id).sort().join(' '));
const lit = () => page.evaluate(() => [...document.querySelectorAll('#board .tile.on')].map(t => t.dataset.id).join(' '));
const choose = id => app.evaluate(({app: main}, i) => main.menu.getMenuItemById(i).click(), id);
const ids = value => value.blocks.map(b => b.id).sort().join(' ');

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-several-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => page.evaluate(() => visible === true));
  start = await page.evaluate(() => state);
});
test.beforeEach(async () => {
  await click('block1');
  await settled();
  await reading({selected: {dsp: 0, id: 'block1'}});
  assert.equal(await chosen(), '');
});
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100}); });

test('Ctrl+click adds and takes away, Shift+click takes a range, a plain click and Escape end it', async () => {
  assert.deepEqual(await during('select', () => click('block0', MAIN)), [{dsp: 0, id: 'block0'}]);
  assert.deepEqual([await chosen(), await lit()], ['block0 block1', 'block0']);
  await click('block3', MAIN);
  assert.equal(await chosen(), 'block0 block1 block3');
  await click('block0', MAIN);
  assert.equal(await chosen(), 'block1 block3');
  await page.keyboard.press('Escape');
  assert.deepEqual([await chosen(), await lit()], ['', 'block3']);
  await click('block0');
  await click('block2', 'Shift');
  assert.deepEqual([await chosen(), await lit()], ['block0 block1 block2', 'block0']);
  await click('block1');
  assert.deepEqual([await chosen(), await lit()], ['', 'block1']);
});

test('they are marked in every layout', async () => {
  await click('block0', MAIN);
  for (const layout of ['classicplus', 'stage', 'workbench']) {
    await page.evaluate(name => setLayout(name, false), layout);
    await until(layout, async () => await chosen() === 'block0 block1');
    const drawn = await page.evaluate(() => [...document.querySelectorAll('#board .tile.chosen')].map(t => [t, t.querySelector('.strip')].some(e => {
      const s = getComputedStyle(e); return s.outlineStyle === 'solid' && parseFloat(s.outlineWidth) >= 1; })));
    assert.deepEqual(drawn, [true, true], layout);
  }
});

test('Ctrl+A or Select All, then Delete or Clear Block: one request for all of them', async () => {
  for (const [select, clear] of [[() => page.keyboard.press(MAIN + '+a'), () => page.keyboard.press(DELETE)], [() => choose('selectAll'), () => choose('clear')]]) {
    await select();
    await until('all', async () => await chosen() === 'block0 block1 block2 block3');
    assert.equal(await page.evaluate(() => String(getSelection())), '', 'no text of the page is marked');
    const got = await during('remove', async () => { await clear(); await until('gone from the page', () => page.evaluate(() => !document.querySelector('#board .tile[data-id^=block]'))); });
    assert.equal(got.length, 1);
    assert.deepEqual([got[0].what, got[0].loads, ids(got[0])], ['several', start.loads, 'block0 block1 block2 block3']);
    assert.equal(got[0].blocks.find(b => b.id === 'block1').model, 'SYN_Amp');
    assert.equal(await chosen(), '');
    await page.evaluate(() => { pending = null; });
    await reading({});
  }
});

test('one block is cleared as ever', async () => {
  assert.deepEqual(await during('remove', () => page.keyboard.press(DELETE)), [{dsp: 0, id: 'block1'}]);
  await page.evaluate(() => { pending = null; });
});

test('a text field keeps its Ctrl+A and Delete', async () => {
  await click('block0', MAIN);
  const got = await during('remove', async () => {
    await page.evaluate(() => { const box = document.createElement('textarea'); box.id = 'own'; box.value = 'words'; document.body.append(box); box.focus(); });
    await page.keyboard.press(ALL_TEXT);
    assert.equal(await page.evaluate(() => own.selectionEnd - own.selectionStart), 5);
    await page.keyboard.press(DELETE);
    assert.equal(await page.evaluate(() => own.value), '');
    await page.evaluate(() => own.remove());
  });
  assert.deepEqual([got, await chosen()], [[], 'block0 block1']);
  await page.keyboard.press('F2');
  await page.locator('#presetButton input').waitFor();
  await page.keyboard.press(ALL_TEXT);
  await page.keyboard.press(DELETE);
  assert.deepEqual([await page.locator('#presetButton input').inputValue(), await chosen()], ['', 'block0 block1']);
  await page.keyboard.press('Escape');
});

test('Delete on a slider clears nothing, as with one block', async () => {
  await click('block0', MAIN);
  const got = await during('remove', async () => {
    await page.evaluate(() => { const bar = document.createElement('input'); bar.id = 'own'; bar.type = 'range'; document.body.append(bar); bar.focus(); });
    await page.keyboard.press(DELETE);
    await page.evaluate(() => own.remove());
  });
  assert.deepEqual([got, await chosen()], [[], 'block0 block1']);
});

test('behind an open box nothing is chosen or cleared', async () => {
  await click('block0', MAIN);
  await page.evaluate(() => { confirmBox('Really?', 'Yes'); });
  assert.deepEqual(await during('remove', async () => { await page.keyboard.press(MAIN + '+a'); await page.keyboard.press(DELETE); }), []);
  assert.equal(await chosen(), 'block0 block1');
  await page.keyboard.press('Escape');
  await until('closed', () => page.evaluate(() => !document.querySelector('.modal')));
  assert.equal(await chosen(), 'block0 block1', 'Escape was the box\u2019s');
});

test('the chosen ones follow what happens at the Floor', async () => {
  const three = async () => { await reading({}); await click('block1'); await click('block0', MAIN); await click('block2', MAIN);
                              await settled(); };
  const on = {dsp: 0, id: 'block2'}, blocks = start.blocks;
  await three();
  await reading({selected: on, blocks: blocks.map(b => b.id === 'block0' ? {...b, position: 2} : b)});
  assert.equal(await chosen(), 'block0 block1 block2', 'one moved');
  await reading({selected: on, blocks: blocks.filter(b => b.id !== 'block0')});
  assert.equal(await chosen(), 'block1 block2', 'one gone');
  await reading({selected: on});
  assert.equal(await chosen(), 'block1 block2', 'one that comes back is not chosen');
  await three();
  await reading({selected: {dsp: 0, id: 'block3'}});
  assert.equal(await chosen(), '', 'another block selected at the unit');
  await three();
  await reading({selected: on, preset: {...start.preset, number: 1}, loads: start.loads + 1});
  assert.equal(await chosen(), '', 'another preset');
  await three();
  await reading({selected: on, loads: start.loads + 2});
  assert.equal(await chosen(), '', 'the same preset loaded again');
});

test('a view over the chain ends the choice', async () => {
  await click('block0', MAIN);
  await page.evaluate(() => setView('open', 'library'));
  await page.keyboard.press(MAIN + '+a');
  await page.evaluate(() => setView('back'));
  await page.locator('#board .tile[data-id]').first().waitFor();
  assert.equal(await chosen(), '');
});

test('a host that does not offer it, as HX Edit Unbound: one block at a time', async () => {
  await reading({canPickSeveral: undefined, selected: {dsp: 0, id: 'block1'}});
  assert.equal(await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'a', ctrlKey: true, bubbles: true, cancelable: true}))), true, 'Ctrl+A is not taken');
  await click('block0', MAIN);
  assert.deepEqual([await chosen(), await lit()], ['', 'block0']);
  await settled();
  await reading({canPickSeveral: undefined, selected: {dsp: 0, id: 'block0'}});
  await click('block2', 'Shift');
  assert.deepEqual([await chosen(), await lit()], ['', 'block2']);
  await settled();
  await reading({canPickSeveral: undefined, selected: {dsp: 0, id: 'block2'}});
  assert.deepEqual(await during('remove', () => page.keyboard.press(DELETE)), [{dsp: 0, id: 'block2'}]);
  await page.evaluate(() => { pending = null; });
});
