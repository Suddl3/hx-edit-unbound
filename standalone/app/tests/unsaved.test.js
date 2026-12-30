'use strict';
// The mark for changes that are not stored, and the question before another preset is loaded: both go by what the host says (state.unsaved).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

const APP = path.join(__dirname, '..');
let app, folder, workbench, focus;

const until = async (what, check, ms = 6000) => {
  for (const end = Date.now() + ms; ;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 25));
  }
};
const pageAt = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
// (what the pages ask for is kept, not sent on; their state is what the test gives them)
const WANTED = ['preset', 'save', 'exit', 'undo'];
const asked = async page => {
  await page.evaluate(() => ask('mark'));
  let found;
  await until('the asks', async () => (found = await app.evaluate(() => (globalThis.asked.some(([name]) => name === 'mark') ? globalThis.asked.splice(0) : null))));
  return found.filter(([name]) => WANTED.includes(name));
};
const loads = page => until('the load', async () => { const found = await asked(page); return found.length && found; });
const front = async (id, page) => {
  await app.evaluate(({app: main}, id) => main.menu.getMenuItemById(id).click(), id);
  await until('shown', async () => { const at = page || app.windows().find(one => one.url().endsWith('/focus_view.html')); return at && at.evaluate(() => typeof visible !== 'undefined' && visible === true && !!state); });
};
const give = (page, state) => page.evaluate(more => receive({type: 'state', state: {...state, ...more}}), state);
const pause = ms => new Promise(done => setTimeout(done, ms));

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-unsaved-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  workbench = await pageAt('workbench.html');
  await workbench.locator('#board .tile[data-id]').first().waitFor();
  await front('focus');
  focus = await pageAt('focus_view.html');
  await front('workbench', workbench);
  await app.evaluate(({ipcMain}) => {
    globalThis.asked = [];
    ipcMain.removeAllListeners('page');
    ipcMain.on('page', (_event, text) => { const {name, value} = JSON.parse(text); globalThis.asked.push([name, value]); });
  });
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

const marked = page => page.locator('#edited').isVisible();
const guard = () => workbench.locator('.modal .guard');

test('the Workbench goes by the host\u2019s word, whatever the undo position, a load just made or a lost cable say', async () => {
  await give(workbench, {unsaved: true, undoAt: 5, loads: 2});
  assert.equal(await marked(workbench), true);                 // (at once after a load)
  await workbench.evaluate(() => { const there = state; receive({type: 'state', state: {...there, preset: null, unsaved: false}}); receive({type: 'state', state: there}); });
  assert.equal(await marked(workbench), true);
  await give(workbench, {unsaved: false, undoAt: 9, leftUnsaved: true});
  assert.equal(await marked(workbench), false);
  await workbench.locator('#presetNext').click();
  assert.deepEqual(await asked(workbench), [['preset', 'next']]);
  await give(workbench, {unsaved: true, leftUnsaved: false});
  await workbench.locator('#presetNext').click();
  assert.match(await guard().innerText(), /has unsaved changes/);
  await guard().getByText('Stay here').click();
  assert.deepEqual(await asked(workbench), []);
});

test('the Workbench loads after "Save, then load" only once the preset is saved', async () => {
  await give(workbench, {unsaved: true});
  await workbench.locator('#presetNext').click();
  await guard().getByText('Save, then load it').click();
  await pause(2600);
  assert.deepEqual(await asked(workbench), [['save', null]]);
  await give(workbench, {unsaved: false, changed: false});
  assert.deepEqual(await loads(workbench), [['preset', 'next']]);
});

test('the Workbench\u2019s question goes with the preset it names, and its answers carry the load they were asked on', async () => {
  const at = (number, loads, more) => give(workbench, {checksLoads: true, unsaved: true, loads, ...more}).then(() =>
    workbench.evaluate(n => receive({type: 'state', state: {...state, preset: {...state.preset, number: n}}}), number));
  for (const meanwhile of [() => at(9, 6), () => at(0, 7), () => at(0, 5, {unsaved: false})]) {
    await at(0, 5);
    await workbench.locator('#presetNext').click();
    await at(0, 5);                                            // (one more reading of the same)
    assert.equal(await guard().count(), 1);
    await meanwhile();
    assert.equal(await guard().count(), 0);
    assert.deepEqual(await asked(workbench), []);
  }
  await at(0, 5);
  await workbench.locator('#presetNext').click();
  await guard().getByText('Don\u2019t save').click();
  assert.deepEqual(await asked(workbench), [['preset', {to: 'next', loads: 5}]]);
  await workbench.locator('#presetNext').click();
  await guard().getByText('Save, then load it').click();
  assert.deepEqual(await asked(workbench), [['save', {loads: 5}]]);
  await at(0, 5, {unsaved: false, changed: false});
  assert.deepEqual(await loads(workbench), [['preset', {to: 'next', loads: 5}]]);
  await give(workbench, {checksLoads: undefined});
});

test('Focus Mode has the mark and asks before it loads', async () => {
  await front('focus', focus);
  await give(focus, {unsaved: false});
  assert.equal(await marked(focus), false);
  await focus.locator('#presetNext').click();
  await give(focus, {unsaved: true});
  assert.equal(await marked(focus), true);
  assert.deepEqual(await asked(focus), [['preset', 'next']]);
  const question = focus.locator('.leaving');
  for (const how of ['Stay here', 'Escape', 'another']) {
    await focus.locator('#presetPrev').click();
    assert.match(await question.innerText(), /has unsaved changes/);
    await focus.keyboard.press(MAIN + '+z');                   // (nothing behind the question)
    if (how === 'Escape') await focus.keyboard.press('Escape');
    else if (how === 'another') await focus.evaluate(() => receive({type: 'state', state: {...state, unsaved: false, preset: {...state.preset, number: 7}}}));
    else await question.getByText(how).click();
    assert.equal(await question.count(), 0);
    assert.deepEqual(await asked(focus), []);
    await give(focus, {unsaved: true});
  }
  await focus.locator('#presetButton').click();
  await focus.locator('#presetList button').nth(1).click();
  await question.getByText('Don\u2019t save').click();
  assert.deepEqual(await asked(focus), [['preset', 1]]);
});

test('Focus Mode loads after "Save, then load" only once the preset is saved, and not where another was loaded', async () => {
  const save = () => focus.locator('.leaving').getByText('Save, then load').click();
  await focus.locator('#presetNext').click();
  await save();
  await pause(2600);
  assert.deepEqual(await asked(focus), [['save', null]]);
  await give(focus, {unsaved: false});
  assert.deepEqual(await loads(focus), [['preset', 'next']]);
  await give(focus, {unsaved: true});
  await focus.locator('#presetNext').click();
  await save();
  await focus.evaluate(() => receive({type: 'state', state: {...state, unsaved: false, preset: {...state.preset, number: 9}}}));
  await pause(2600);
  assert.deepEqual(await asked(focus), [['save', null]]);
});

test('Focus Mode\u2019s answers carry the load they were asked on, and its question goes with it', async () => {
  await give(focus, {checksLoads: true, unsaved: true, loads: 5});
  await focus.locator('#presetNext').click();
  await give(focus, {loads: 6});
  assert.equal(await focus.locator('.leaving').count(), 0);
  await focus.locator('#presetNext').click();
  await focus.locator('.leaving').getByText('Don\u2019t save').click();
  assert.deepEqual(await asked(focus), [['preset', {to: 'next', loads: 6}]]);
  await focus.locator('#presetNext').click();
  await focus.locator('.leaving').getByText('Save, then load').click();
  assert.deepEqual(await asked(focus), [['save', {loads: 6}]]);
  await give(focus, {unsaved: false});
  assert.deepEqual(await loads(focus), [['preset', {to: 'next', loads: 6}]]);
  await give(focus, {checksLoads: undefined});
});

test('Focus Mode under a host that does not say it (HX Edit) loads at once and has no mark', async () => {
  await focus.evaluate(() => { const {unsaved, ...theirs} = state; receive({type: 'state', state: {...theirs, changed: true}}); });
  assert.equal(await marked(focus), false);
  await focus.locator('#presetNext').click();
  assert.deepEqual(await asked(focus), [['preset', 'next']]);
});
