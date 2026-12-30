'use strict';
// Assignments on the Workbench's page: a bypass by a pedal, every assignment in one list, a controller from the control itself.
// The states are sent as the host would, into the real window with the made-up host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, page;
const AT = {dsp: 0, id: 'block1'};
const CAN = {canRemoveSwitch: true, canPedalBypass: true, canAssignHere: true};
const assign = (footswitch, controls = {}, more = {}) => ({...AT, controls, footswitch, snapshots: Array.from({length: 8}, () => ({on: true, values: {}})), ...more});
const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 20));
  }
};
// (the asks of the page are kept, not sent on)
const give = async more => {
  await page.evaluate(change => receive({type: 'state', state: {...state, ...change}}), more);
  await asked();
};
const asked = async () => {
  await page.evaluate(() => ask('mark'));
  let found;
  await until('the asks', async () => (found = await app.evaluate(() => (globalThis.asked.some(([name]) => name === 'mark') ? globalThis.asked.splice(0) : null))));
  return found.filter(([name]) => ['assign', 'edit', 'select'].includes(name));
};
const tab = name => page.evaluate(which => { panelTab = which; shownPanel = ''; drawPanel(); }, name);
const picks = () => page.locator('.tabview .strip select').first();
const chosen = () => picks().evaluate(node => node.selectedOptions[0].textContent);

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-assigning-'));
  const env = {...process.env, HXU_OFFSCREEN: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(one => one.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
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

test('a bypass by the toe switch or a pedal is shown as what it is, also where the host cannot set one', async () => {
  await tab('bypass');
  for (const can of [{canRemoveSwitch: false, canPedalBypass: false}, CAN]) {
    for (const [index, name] of [[13, 'EXP Toe Switch'], [15, 'EXP Pedal 2'], [3, 'Footswitch 3']]) {
      await give({...can, assign: assign({index})});
      assert.equal(await chosen(), name);
    }
    assert.equal(await picks().locator('option', {hasText: 'EXP Pedal 1'}).count(), can.canPedalBypass ? 1 : 0);
  }
});

test('a pedal is chosen, with its position and its wait', async () => {
  await give({...CAN, assign: assign({index: 3})});
  await picks().selectOption({label: 'EXP Pedal 1'});
  assert.deepEqual(await asked(), [['assign', {...AT, field: 'fsIndex', value: 14}]]);
  await give({assign: assign({index: 14, position: 5, wait: 300})});
  const slide = name => page.locator(`.tabview .strip input[aria-label="${name}"]`);
  assert.equal(await page.locator('.tabview .strip input:not([type="range"])').count(), 0);      // (a label is a footswitch's)
  assert.deepEqual([await slide('Position').inputValue(), await slide('Wait').inputValue()], ['5', '300']);
  await slide('Position').fill('12');
  await slide('Wait').fill('500');
  assert.deepEqual(await asked(), [['assign', {...AT, field: 'fsPosition', value: 12}], ['assign', {...AT, field: 'fsWait', value: 500}]]);
});

test('where nothing can be assigned the page says so and offers nothing', async () => {
  await give({...CAN, assign: assign({}, {}, {none: 'Not here.'})});
  assert.equal(await page.locator('.tabview').innerText(), 'Not here.');
  assert.equal(await page.locator('.tabview select').count(), 0);
});

test('every assignment of the preset is in one list, each with its way out', async () => {
  await tab('controls');
  await give({assignments: null});
  assert.equal(await page.locator('.tabs button', {hasText: 'All assignments'}).count(), 0);
  await give({...CAN, assign: assign({}), assignments: [{...AT, index: 14, cc: 7}, {dsp: 0, id: 'block2', key: 'Mix', controller: 1}]});
  await tab('all');
  const rows = page.locator('.tabview table tr');
  assert.deepEqual((await rows.allInnerTexts()).slice(1).map(text => text.split('\t').slice(0, 3)),
                   [['Tin Amp', 'On and off', 'EXP Pedal 1'], ['Tin Amp', 'On and off', 'MIDI CC 7'], ['Long Hall', 'Mix', 'EXP Pedal 1']]);
  for (const n of [1, 2, 3]) await rows.nth(n).locator('button').last().click();
  await page.locator('.tabview > button').click();
  assert.deepEqual(await asked(), [['assign', {...AT, field: 'fsIndex', value: 0}], ['assign', {...AT, field: 'fsCc', value: 0}],
                                   ['assign', {dsp: 0, id: 'block2', field: 'controller', value: 0, key: 'Mix'}], ['edit', {what: 'clearAssignments'}]]);
  await rows.nth(3).locator('button').first().click();
  assert.deepEqual((await asked()).find(([name]) => name === 'select'), ['select', {dsp: 0, id: 'block2'}]);
  assert.equal(await page.evaluate(() => panelTab), 'bypass');
  await page.evaluate(() => { localPick = null; });
});

test('a right-click on a control lists what can move it; Alt and a click, or S, give it to the snapshots', async () => {
  await tab('controls');
  await give({...CAN, selected: AT, assign: assign({}, {Gain: {controller: 1}})});
  const control = id => page.locator(`#insp [data-id="${id}"]`), menu = page.locator('#contextMenu');
  await control('Gain').click({button: 'right'});
  assert.equal(await menu.locator('button', {hasText: '\u2713'}).innerText(), '\u2713 EXP Pedal 1');
  await page.keyboard.press('Escape');
  assert.equal(await menu.count(), 0);
  await control('Bass').click({button: 'right'});
  await menu.locator('button', {hasText: 'EXP Pedal 2'}).click();
  assert.equal(await menu.count(), 0);
  await control('Bass').click({modifiers: ['Alt']});
  await control('Treble').locator('[tabindex="0"]').first().focus();
  await page.keyboard.press('s');
  const to = (key, value) => ['assign', {...AT, field: 'controller', key, value}];
  assert.deepEqual(await asked(), [to('Bass', 2), to('Bass', 19), to('Treble', 19)]);
});

test('the menu of a block sets what turns it on and off, with the one there ticked', async () => {
  const menu = page.locator('#contextMenu'), open = async () => {
    await page.locator(`#board .tile[data-dsp="${AT.dsp}"][data-id="${AT.id}"]`).click({button: 'right'});
    await menu.locator('button', {hasText: 'Bypass assignment...'}).click();
  };
  await give({...CAN, canMenu: true, selected: AT, assign: assign({index: 3}, {})});
  await open();
  assert.equal(await menu.locator('button', {hasText: '\u2713'}).innerText(), '\u2713 Footswitch 3');
  await menu.locator('button', {hasText: 'EXP Pedal 2'}).click();
  await open();
  await menu.locator('button', {hasText: 'No footswitch or pedal'}).click();
  assert.deepEqual((await asked()).filter(([name]) => name === 'assign'), [15, 0].map(value => ['assign', {...AT, field: 'fsIndex', value}]));
  await give({assign: {...AT, none: 'Not for this block.'}});
  await open();
  assert.equal(await menu.locator('button:enabled').count(), 0);
  assert.equal(await menu.locator('button').first().getAttribute('title'), 'Not for this block.');
  await page.keyboard.press('Escape');
  assert.equal(await menu.count(), 0);
});

test('a block and a control can be left out of the snapshots, only where the host can', async () => {
  const blocks = off => page.evaluate(([of, out]) => state.blocks.map(b => { const {snapshotOff, ...rest} = b; return b.dsp === of.dsp && b.id === of.id && out ? {...rest, snapshotOff: true} : rest; }), [AT, off]);
  const moved = {Gain: {controller: 18, cc: 7, min: 0, max: 1}, Bass: {controller: 1, min: 0, max: 1}, Treble: {controller: 8, min: 0, max: 1, snapshotOff: true}};
  await tab('bypass');
  await give({...CAN, canLeaveOut: false, selected: AT, blocks: await blocks(false), assign: assign({}, moved)});
  assert.equal(await page.locator('.tabview [role="group"]').count(), 0);
  await give({canLeaveOut: true, assign: assign({index: 3}, moved)});
  const choice = name => page.locator(`.tabview [role="group"][aria-label="${name}"]`), on = name => choice(name).locator('button.on').innerText();
  assert.deepEqual([await on('Snapshot bypass'), await on('Snapshot control of Gain'), await on('Snapshot control of Treble')], ['On', 'On', 'Off']);
  assert.equal(await choice('Snapshot control of Bass').count(), 0);
  await choice('Snapshot bypass').locator('button', {hasText: 'Off'}).click();
  await choice('Snapshot control of Gain').locator('button', {hasText: 'Off'}).click();
  await choice('Snapshot control of Treble').locator('button', {hasText: 'On'}).click();
  await choice('Snapshot control of Treble').locator('button', {hasText: 'Off'}).click();
  const to = (field, value, more) => ['assign', {...AT, field, value, ...more}];
  assert.deepEqual(await asked(), [to('snapBypass', false), to('snapControl', false, {key: 'Gain'}), to('snapControl', true, {key: 'Treble'})]);

  await give({canMenu: true, blocks: await blocks(true), assignments: [{...AT, index: 3}, {...AT, key: 'Treble', controller: 8, snapshotOff: true}]});
  assert.equal(await on('Snapshot bypass'), 'Off');
  await tab('all');
  assert.deepEqual((await page.locator('.tabview table tr').allInnerTexts()).slice(1).map(text => text.split('\t').slice(1, 3)),
                   [['On and off, not in snapshots', 'Footswitch 3'], ['Treble', 'Footswitch 3, not in snapshots']]);
  await tab('snaps');
  await page.locator('.tabview .fixedline', {hasText: 'Snapshots leave it as it is'}).first().locator('button').click();
  const menu = page.locator('#contextMenu'), open = () => page.locator(`#board .tile[data-dsp="${AT.dsp}"][data-id="${AT.id}"]`).click({button: 'right'});
  await open();
  await menu.locator('button', {hasText: 'Snapshot bypass'}).click();
  assert.deepEqual((await asked()).filter(([name]) => name === 'assign'), [to('snapBypass', true), to('snapBypass', true)]);
  await give({blocks: await blocks(false)});
  await open();
  assert.match(await menu.locator('button', {hasText: 'Snapshot bypass'}).innerText(), /^\u2713/);
  await page.keyboard.press('Escape');
  await give({canLeaveOut: false});
  await open();
  assert.equal(await menu.locator('button', {hasText: 'Snapshot bypass'}).count(), 0);
  await page.keyboard.press('Escape');
  await tab('controls');
});

test('a control has no menu of its own where the host cannot set one from there', async () => {
  await give({canAssignHere: false});
  await page.locator('#insp [data-id="Gain"]').click({button: 'right'});
  assert.equal(await page.locator('#contextMenu').count(), 0);
});

test('where an output leads is a list in the controls and no thing to assign; a choice that was refused goes back', async () => {
  const end = await page.evaluate(() => {
    const block = state.blocks.find(b => b.dsp === 1 && b.id === 'outputA'), params = (catalog.models[block.model] ||= {name: 'Output', pictures: [], params: []}).params, lead = {id: '@output', name: 'Output To', kind: 'steps', whole: true, min: 0, max: 12, default: 1, display: 'output_type'}; catalog.controls.output_type = {isDiscrete: true, format: Array.from({length: 13}, (_, i) => 'Out ' + i)};
    if (!params.some(p => p.id === '@output')) params.push(lead);
    catalog.outputs = catalog.controls.output_type.format;
    return block;
  });
  assert.ok(end);
  const at = {dsp: 1, id: 'outputA'}, assign = {...at, controls: {}, footswitch: {}, snapshots: Array.from({length: 8}, () => ({values: {}}))};
  await tab('controls');
  await give({...CAN, selected: at, assign, values: {'@output': 1}});
  const list = page.locator('#insp [data-id="@output"] select');
  assert.deepEqual(await list.evaluate(e => [...e.options].map(o => Number(o.value))), [0, 1, 5, 6, 7, 8, 9, 10, 11, 12]);
  await list.selectOption('6');
  assert.equal(await list.inputValue(), '6');
  await until('the value of the preset', async () => await list.inputValue() === '1');
  await tab('bypass');
  assert.equal(await page.locator('.tabview td.name', {hasText: 'Output'}).count(), 0);
  await tab('controls');
});

test('a control that this form of the model has not is not drawn', async () => {
  const [at, first] = await page.evaluate(() => { const b = state.blocks.find(b => /^block/.test(b.id) && catalog.models[b.model].params.length > 1); return [{dsp: b.dsp, id: b.id}, catalog.models[b.model].params[0].id]; });
  const drawn = () => page.locator(`#insp [data-id="${first}"]`).count();
  const lacks = names => page.evaluate(([at, names]) => receive({type: 'state', state: {...state, selected: at, blocks: state.blocks.map(b => b.dsp === at.dsp && b.id === at.id ? {...b, lacks: names} : b)}}), [at, names]);
  await lacks(undefined);
  assert.equal(await drawn(), 1);
  await lacks([first]);
  assert.equal(await drawn(), 0);
  await lacks(undefined);
});
