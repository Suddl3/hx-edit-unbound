'use strict';
// What was begun on the Workbench's page for one preset does nothing to the next: drags, menus, typed boxes. And what lies over what.
// The states are sent as the host would, into the real window with the made-up host.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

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
// (the asks of the page are kept, not sent on)
const asked = async (all = false) => {
  await page.evaluate(() => ask('mark'));
  let found;
  await until('the asks', async () => (found = await app.evaluate(() => (globalThis.asked.some(([name]) => name === 'mark') ? globalThis.asked.splice(0) : null))));
  return found.filter(([name]) => name !== 'mark' && name !== 'floor' && (all || !['select', 'toolPlace', 'tool', 'toolClose'].includes(name)));
};
const give = more => page.evaluate(change => receive({type: 'state', state: {...state, ...change}}), more);
const anotherLoaded = () => page.evaluate(() => receive({type: 'state', state: {...state, loads: (state.loads || 0) + 1}}));
const middle = async locator => { const r = await locator.boundingBox(); return [r.x + r.width / 2, r.y + r.height / 2]; };
const tile = id => page.locator(`#board .tile[data-dsp="0"][data-id="${id}"]`);
const dragged = () => page.evaluate(() => ({held: !!dragging, ghosts: document.querySelectorAll('.ghost').length,
  marks: document.querySelectorAll('.board.dragging, .lifted, .held, .gap-drop, .lane-drop, #board .over').length}));
const NOTHING = {held: false, ghosts: 0, marks: 0};
const TO = '#board .slot.spot[data-dsp="1"]';
const DRAGS = {
  async block() { return [await middle(tile('block0')), await middle(page.locator(TO).nth(3))]; },
  async node() {
    const [x, y] = await middle(page.locator('#board .node').first());
    return [[x, y], [x - 90, y]];
  },
  async ir() {
    await page.evaluate(() => { if (view.drawer !== 'irs') setView('rail', 'irs'); });
    return [await middle(page.locator('#drawer .caprow').first()), await middle(page.locator(TO).nth(3))];
  },
};
const hold = async what => {
  const [from, to] = await DRAGS[what]();
  await asked();
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, {steps: 3});
  await page.mouse.move(...to, {steps: 3});
  assert.ok((await dragged()).held, what + ' is held');
};

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-held-'));
  const env = {...process.env, HXU_OFFSCREEN: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(one => one.url().endsWith('/workbench.html')));
  await tile('block0').waitFor();
  await page.evaluate(() => window.chrome.webview.addEventListener('message', event => { if (JSON.stringify(event.data).includes('heldLast')) window.heldLast = true; }));
  await page.evaluate(() => ask('menu', 'focus'));
  await until('Focus Mode', () => app.windows().find(one => one.url().endsWith('/focus_view.html')));
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('workbench').click());
  await app.evaluate(({ipcMain}) => {
    globalThis.asked = [];
    ipcMain.removeAllListeners('page');
    ipcMain.on('page', (_event, text) => { const {name, value} = JSON.parse(text); globalThis.asked.push([name, value]); });
  });
  // (an answer of the host still on its way would undo the state made here: none comes any more, and the page has those that did)
  await app.evaluate(({webContents}) => {
    const at = webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')), send = at.send.bind(at);
    at.send = (channel, text, ...more) => { if (channel !== 'page' || JSON.parse(text).type !== 'state') send(channel, text, ...more); };
    send('page', JSON.stringify({type: 'usage', usage: [], heldLast: true}));
  });
  await until('the last answer', () => page.evaluate(() => window.heldLast === true));
  await give({irs: [{slot: 1, name: 'Room'}], loads: 1, canMenu: true, canAssignHere: true, canRemoveSwitch: true, canPickSeveral: true});
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

for (const what of Object.keys(DRAGS)) {
  test(`a drag of a ${what} ends without a change when another preset is loaded`, async () => {
    await hold(what);
    await anotherLoaded();
    assert.deepEqual(await dragged(), NOTHING);
    await page.mouse.up();
    assert.deepEqual(await asked(), []);
  });

  test(`Escape ends a drag of a ${what} without a change, and does nothing else`, async () => {
    await page.evaluate(() => takeSeveral(workbenchSeveralAll(state)));
    await hold(what);
    const before = await page.evaluate(() => [view.drawer, !!several]);
    await page.keyboard.press('Escape');
    assert.deepEqual(await dragged(), NOTHING);
    assert.deepEqual(await page.evaluate(() => [view.drawer, !!several]), before);
    await page.mouse.up();
    assert.deepEqual(await asked(true), []);
    await page.evaluate(() => { several = null; drawChain(true); });
  });
}

test('a press on an IR that another preset overtakes is no click on that preset', async () => {
  const [from] = await DRAGS.ir();
  await asked();
  await page.mouse.move(...from);
  await page.mouse.down();
  await anotherLoaded();
  await page.mouse.up();
  assert.deepEqual(await asked(), []);
  await page.evaluate(() => setView('rail', 'irs'));
});

test('a control\u2019s own menu and the bypass menu do nothing once another preset is loaded', async () => {
  await tile('block1').click();
  const knob = page.locator('#insp .knob[data-id="Gain"] .dial'), choose = text => page.locator('#contextMenu button', {hasText: text}).first().click();
  await give({selected: {dsp: 0, id: 'block1'}, assign: {dsp: 0, id: 'block1', controls: {}, footswitch: null, snapshots: []}});
  await asked();
  for (const loaded of [true, false]) {
    await knob.click({button: 'right'});
    if (loaded) await anotherLoaded();
    await choose('EXP Pedal 1');
    assert.equal((await asked()).length, loaded ? 0 : 1);
    await tile('block1').click({button: 'right'});
    await choose('Bypass assignment');
    if (loaded) await anotherLoaded();
    await choose('Footswitch 3');
    assert.equal((await asked()).length, loaded ? 0 : 1);
  }
});

test('Ctrl+S saves with the label that is being typed', async () => {
  await give({selected: {dsp: 0, id: 'block1'}, assign: {dsp: 0, id: 'block1', controls: {}, footswitch: {index: 3, label: ''}, snapshots: []}});
  await page.evaluate(() => { panelTab = 'bypass'; shownPanel = ''; drawPanel(); });
  await page.locator('#insp input[placeholder$="(label)"]').click();
  await page.keyboard.type('Boost');
  await asked();
  await page.keyboard.press(MAIN + '+s');
  const found = await asked();
  assert.deepEqual(found.map(([name, value]) => [name, value && value.value]), [['assign', 'Boost'], ['save', null]]);
  await page.evaluate(() => { panelTab = 'controls'; shownPanel = ''; drawPanel(); });
});

test('a label that is typed while another preset is loaded is not given to that one', async () => {
  await give({selected: {dsp: 0, id: 'block1'}, assign: {dsp: 0, id: 'block1', controls: {}, footswitch: {index: 3, label: ''}, snapshots: []}});
  await page.evaluate(() => { panelTab = 'bypass'; shownPanel = ''; drawPanel(); });
  await page.locator('#insp input[placeholder$="(label)"]').click();
  await page.keyboard.type('Solo');
  await asked();
  await page.evaluate(() => receive({type: 'state', state: {...state, loads: state.loads + 1, assign: {...state.assign, footswitch: {index: 4, label: 'Other'}}}}));
  assert.deepEqual(await asked(), []);
  await page.evaluate(() => { panelTab = 'controls'; shownPanel = ''; drawPanel(); });
});

test('a right-click menu lies over the docked TONE3000, as the page\u2019s own menus do', async () => {
  const places = async () => (await asked(true)).filter(([name]) => name === 'toolPlace').map(([, value]) => value.hide === true);
  await page.evaluate(() => { setView('open', 'tone'); toolArrived(); });
  await asked();
  const snapshot = page.locator('#snaps button[data-index="1"]');
  await snapshot.click({button: 'right'});
  assert.equal(await page.locator('#contextMenu').count(), 1);
  assert.deepEqual(await places(), [true]);
  await page.keyboard.press('Escape');
  assert.deepEqual(await places(), [false]);
  await page.evaluate(() => setView('close', 'tone'));
});

test('an edit says for which load it is, where the host looks at that', async () => {
  const sent = async () => { await asked(); await page.evaluate(() => { ask('set', {dsp: 0, id: 'block1', key: 'Gain', value: 1, phase: 'single'}); ask('remove', {dsp: 0, id: 'block1'}); }); return (await asked()).map(([, value]) => value.loads); };
  await give({loads: 7});
  assert.deepEqual(await sent(), [undefined, undefined]);
  await give({checksLoads: true});
  assert.deepEqual(await sent(), [7, 7]);
  const focus = app.windows().find(one => one.url().endsWith('/focus_view.html'));
  await focus.evaluate(() => { receive({type: 'state', state: {...state, loads: 8, checksLoads: true}}); ask('set', {dsp: 0, id: 'block1', key: 'Gain', value: 1, phase: 'single'}); });
  assert.deepEqual((await asked()).map(([name, value]) => [name, value.loads]), [['set', 8]]);
});

const PACKS = {choice: '3d', rows: [], floor: {source: 'read', read_at: 1, fresh: true, names: 'helix'}, headline: {key: 'behind'}, chip: {key: 'behind', tone: 'wait', slots: [], scenes: 0},
               notes: [], can_send: true, ready: true, sends: {overlay: {variant: 'named', count: 270}, captures: 0, scenes: 25}, connection: {tools: true, live: true, usb: true, can_read: true}};
test('Escape closes the question of Art packs first, and leaving Floor look drops it', async () => {
  const question = () => page.evaluate(() => /^Update your Floor\?/.test(packsBox.el.innerText.trim()));
  const open = async () => {
    await page.evaluate(() => { if (view.half !== 'look') setView('open', 'look'); lookScope = 'packs'; shownLook = ''; drawLook(); });
    await page.locator('#tool button', {hasText: /^Send everything again/}).first().click();
    assert.ok(await question());
  };
  await page.evaluate(floor => { receive({type: 'floor', floor}); receive({type: 'look', look: look || {assign: {default: 'studio', category: {}}, factory: {default: 'studio', category: {}}, categories: [], presets: {}}}); }, PACKS);
  await open();
  await page.keyboard.press('Escape');
  assert.deepEqual([await question(), await page.evaluate(() => view.half)], [false, 'look']);
  await open();
  await page.evaluate(() => setView('close', 'look'));
  assert.equal(await question(), false);
  await open();
  await page.evaluate(() => { receive({type: 'shown', shown: false}); receive({type: 'shown', shown: true}); });
  assert.equal(await question(), false);
  await page.keyboard.press('Escape');
  assert.equal(await page.evaluate(() => view.half), '');
});

test('a narrow tile shows its name and picture inside its edges', async () => {
  const size = (width, height) => app.evaluate(({BaseWindow}, to) => BaseWindow.getAllWindows()[0].setSize(...to), [width, height]);
  const before = await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].getSize());
  try {
    await size(900, 600);
    await until('the width', () => page.evaluate(() => innerWidth < 940));
    for (const drawer of ['irs', null]) {
      await page.evaluate(which => { if (view.drawer !== which) setView('rail', which || view.drawer); }, drawer);
      await until('narrow tiles', () => page.evaluate(() => document.querySelector('#board .tile[data-id^=block]').offsetWidth < 60));
      assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll('#board .tile[data-id^=block]')].filter(one => {
        const at = one.getBoundingClientRect();
        return [...one.querySelectorAll('.strip, .pic')].some(part => { const r = part.getBoundingClientRect(); return r.left < at.left - 1 || r.right > at.right + 1; });
      }).map(one => one.innerText)), []);
    }
  } finally { await size(...before); }
});
