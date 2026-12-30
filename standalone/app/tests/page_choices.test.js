'use strict';
// What the preferences change on the pages: the presets' numbers, the names under the blocks, the scene pin. The messages are
// sent as the host would, into the real window with the made-up host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, workbench;
const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
const at = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
const give = (file, message) => app.evaluate(({webContents}, [name, text]) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/' + name)).send('page', text);
}, [file, JSON.stringify(message)]);
const giveState = async (page, file, more) => give(file, {type: 'state', state: {...await page.evaluate(() => state), ...more}});

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-page-choices-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  workbench = await at('workbench.html');
  await workbench.locator('#board .tile[data-id]').first().waitFor();
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('presets are numbered 000 to 127, or 01A to 32D where the state says so', async () => {
  const words = await workbench.evaluate(() => [0, 3, 4, 127].map(n => presetNumber(n) + ' ' + presetNumber(n, 'bank')));
  assert.deepEqual(words, ['000 01A', '003 01D', '004 02A', '127 32D']);
  assert.equal(await workbench.locator('#presetNum').innerText(), '000');
  await workbench.locator('#presetButton').click();
  const rows = () => workbench.locator('#presetList .num').allInnerTexts();
  await until('the list', async () => (await rows()).includes('005'));
  await workbench.evaluate(() => { setView('expand', 'presets'); });
  const cards = () => workbench.locator('#vbody .pc .num').allInnerTexts();
  await until('the grid', async () => (await cards()).includes('005'));
  await giveState(workbench, 'workbench.html', {numbering: 'bank'});
  await until('the new number', async () => await workbench.locator('#presetNum').innerText() === '01A');
  await until('the grid anew', async () => (await cards()).includes('02B') && !(await cards()).includes('005'));
  await workbench.evaluate(() => { setView('close', 'presets'); closePresets(); });
  await workbench.locator('#presetButton').click();
  await until('the list anew', async () => (await rows()).includes('02B'));
  await workbench.evaluate(() => closePresets());
  assert.match(await workbench.evaluate(() => workbenchLevelTarget([{preset: 5, name: 'X', snapshot: 0, lufs: -20}], {...levelChoice(), target: 'preset:5'}).why), /as loud as 02B X/);
  await giveState(workbench, 'workbench.html', {numbering: 'number'});
  await until('the first form', async () => await workbench.locator('#presetNum').innerText() === '000');
});

test('the names under the blocks can be away until the mouse is there; the ends keep theirs', async () => {
  const seen = selector => workbench.locator(selector).first().evaluate(e => getComputedStyle(e).visibility);
  const block = '#board .tile[data-id]:not(.io)';
  await workbench.mouse.move(2, 2);
  assert.equal(await seen(block + ' .strip'), 'visible');
  await giveState(workbench, 'workbench.html', {blockNames: false});
  await until('no names', async () => await seen(block + ' .strip') === 'hidden');
  assert.equal(await seen('#board .tile.io .strip'), 'visible');
  await workbench.locator(block).first().hover();
  await until('the name', async () => await seen(block + ' .strip') === 'visible');
  await giveState(workbench, 'workbench.html', {blockNames: true});
  await workbench.mouse.move(2, 2);
  await until('all names', async () => await seen(block + ' .strip') === 'visible');
});

test('a layout, a width and a scene pin that come with the options are shown at once', async () => {
  const options = await workbench.evaluate(() => options);
  await give('workbench.html', {type: 'options', options: {...options, layout: 'stage', scenePin: false}});
  const pin = workbench.locator('.scenepin');
  await pin.waitFor();
  assert.doesNotMatch(await pin.getAttribute('class'), /\bon\b/);
  await give('workbench.html', {type: 'options', options: {...options, layout: 'stage', scenePin: true}});
  await until('the pin', async () => /\bon\b/.test(await pin.getAttribute('class')));
  await give('workbench.html', {type: 'options', options});
  await until('the layout', () => workbench.evaluate(() => layout === 'workbench'));
});

test('Focus Mode numbers the presets the same way', async () => {
  await workbench.evaluate(() => ask('menu', 'focus'));
  const focus = await at('focus_view.html');
  await until('its preset', async () => await focus.locator('#presetNum').innerText() === '000');
  await giveState(focus, 'focus_view.html', {numbering: 'bank'});
  await until('its number', async () => await focus.locator('#presetNum').innerText() === '01A');
  await focus.locator('#presetButton').click();
  await until('its list', async () => /02B/.test(await focus.locator('#presetList').innerText()));
});

test('the stereo form of a model shows and needs what it takes', async () => {
  const seen = await workbench.evaluate(() => {
    const kept = catalog, symbol = Object.keys(catalog.models).find(s => !catalog.nam.includes(s));
    try {
      const facts = (form, stereoLoads) => {
        catalog = {...kept, loads: {...kept.loads, [symbol]: 15}, stereoLoads};
        const f = choiceFacts({dsp: 0, id: 'block0', model: 'x', form: 'stereo'}, {left: 20, budget: 75}, {symbol, form});
        return [f.share, f.full];
      };
      return [facts('mono', {[symbol]: 30}), facts('stereo', {[symbol]: 30}), facts('stereo', {}), facts('stereo', undefined)];
    } finally { catalog = kept; }
  });
  assert.deepEqual(seen, [['20%', false], ['40%', true], ['20%', false], ['20%', false]]);
});

test('the picker has the stereo form as a tab, in a search as a choice, and asks for the one picked', async () => {
  const seen = await workbench.evaluate(async () => {
    const kept = catalog, taken = receive, tick = () => new Promise(done => setTimeout(done, 30));
    const block = state.blocks.find(b => isChain(b) && !isNam(b) && catalog.models[b.model]), symbol = block.model;
    const other = Object.keys(catalog.models).find(s => s !== symbol && !catalog.nam.includes(s));
    const tint = [1, 2, 3], models = [symbol, other];
    const words = () => [...document.querySelectorAll('#insp .phead .seg2 button')].map(b => b.textContent + (b.classList.contains('on') ? '*' : ''));
    const press = text => [...document.querySelectorAll('#insp .phead .seg2 button')].find(b => b.textContent.startsWith(text)).click();
    const marks = () => [...document.querySelectorAll('#insp .cards .mc')].map(c => c.dataset.choice + (c.classList.contains('on') ? '*' : ''));
    receive = () => {};                              // (the host's own state would undo what is given here)
    try {
      catalog = {...kept, models: {...kept.models, [symbol]: {...kept.models[symbol], category: 'Made'}}, forms: {[symbol]: ['stereo']},
        lists: [{name: 'Made', tint, folders: [{name: 'Mono', models}, {name: 'Stereo', form: 'stereo', models: [symbol]}]}]};
      pickBlock(block); openPicker(); await tick();
      const out = {symbol, other, tabs: words(), marks: marks()};
      press('Stereo'); await tick();
      out.stereo = [words(), marks()];
      document.querySelector('#insp .cards .mc').click(); replaceLined(); await tick();
      Object.assign(state.blocks.find(b => same(b, block)), {form: 'stereo'}); closePicker(); openPicker(); await tick();
      out.after = [words(), marks()];
      pickQuery = catalog.models[symbol].name; redrawPick(); await tick();
      out.search = [words(), marks()];
      press('Mono'); await tick();
      out.searchMono = [words(), marks().filter(m => m.includes(symbol))];
      return out;
    } finally { delete state.blocks.find(b => same(b, block)).form; closePicker(); pickQuery = ''; catalog = kept; receive = taken; render(); }
  });
  const {symbol: s, other: o} = seen;
  assert.deepEqual(seen.tabs, ['Mono2*', 'Stereo1']);
  assert.deepEqual(seen.marks, ['m:' + s + '*', 'm:' + o]);
  assert.deepEqual(seen.stereo, [['Mono2', 'Stereo1*'], ['m:' + s + '+stereo']]);
  const asked = await until('the request', () => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)).find(line => line.name === 'model'));
  assert.deepEqual([asked.value.symbol, asked.value.form], [s, 'stereo']);
  assert.deepEqual(seen.after, [['Mono2', 'Stereo1*'], ['m:' + s + '+stereo*']]);
  assert.deepEqual(seen.search[0], ['Mono', 'Stereo*']);
  assert.ok(seen.search[1].includes('m:' + s + '+stereo*'));
  assert.deepEqual(seen.searchMono, [['Mono*', 'Stereo'], ['m:' + s]]);
});
