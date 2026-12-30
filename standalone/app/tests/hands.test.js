'use strict';
// What the hand does in the real window with the made-up host (stub/host.js): a value typed, blocks dragged, menus, keys.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAC, MAIN, shown} = require('./here.js');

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
const lines = () => { try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); } catch (_) { return []; } };
let marks = 0;
// What the host was asked since `run` began, once something asked after it has arrived: [[name, value]]
async function during(run, from = page) {
  const before = lines().length, mark = 'mark' + marks++;
  await run();
  await from.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'pin', value: mark}));
  await until('the mark', () => lines().some(line => line.name === 'pin' && line.value === mark));
  return lines().slice(before).filter(line => line.type === 'action' && !['pin', 'unsavedNote'].includes(line.name)).map(line => [line.name, line.value]);
}
const tile = id => page.locator(`#board .tile[data-dsp="0"][data-id="${id}"]`);

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-hands-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  page = await until('the page', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await page.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => page.evaluate(() => visible === true));
});
// (the made-up host moves no block: what the page shows ahead goes)
test.beforeEach(() => page.evaluate(() => { pending = null; drawChain(true); }));
test.after(async () => { if (app) await app.close(); fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100}); });

test('a click on a value opens a box: a number typed there is set, Escape leaves it', async () => {
  await tile('block1').click({position: {x: 30, y: 40}});
  const id = await until('a control', () => page.evaluate(() => { const p = current() && current().id === 'block1' && controlsOf(current()).find(typable); return p && p.id; }));
  const value = page.locator(`#insp [data-id="${id}"] .val`), was = await value.innerText();
  const wanted = await page.evaluate(i => { const p = controlsOf(current()).find(q => q.id === i); return shown(p, p.max); }, id);
  let asked = await during(async () => {
    await value.click();
    await value.locator('input').fill(wanted);
    await page.evaluate(() => drawPanel());                       // (a reading that comes meanwhile)
    await page.keyboard.press('Enter');
  });
  assert.deepEqual(asked.map(([name, v]) => [name, v.key, v.phase]), [['set', id, 'single']]);
  await until('the value', async () => await value.innerText() === wanted);
  asked = await during(async () => {
    await value.click();
    await page.keyboard.type('0');
    await page.keyboard.press('Escape');
  });
  assert.deepEqual(asked, []);
  assert.equal(await value.innerText(), wanted);
  assert.notEqual(was, wanted);
});

// Drags a block to a place on an element (0..1 of its width), with Ctrl or without; `held` runs before it is let go.
async function drag(id, to, across = .5, {ctrl = false, key = MAIN, held = async () => {}} = {}) {
  const from = await tile(id).boundingBox();
  await page.mouse.move(from.x + from.width / 2, from.y + 40);
  if (ctrl) await page.keyboard.down(key);
  await page.mouse.down();
  await page.mouse.move(from.x + from.width / 2 + 12, from.y + 44);
  const box = await to.boundingBox();                          // (what is only there while a block is held)
  await page.mouse.move(box.x + box.width * across, box.y + box.height / 2, {steps: 3});
  await held();
  await page.mouse.up();
  if (ctrl) await page.keyboard.up(key);
}
const moves = async run => (await during(run)).filter(([name]) => name === 'move').map(([, value]) => value);
const slot = (place, lane = 0) => page.locator(`#board .slot.spot[data-dsp="0"][data-lane="${lane}"][data-place="${place}"]`);

test('a block goes between two: onto the half of a block, or onto their "+"', async () => {
  const at = {dsp: 0, id: 'block2', lane: 0, what: 'insert', insert: true};
  const lit = () => page.evaluate(() => [...document.querySelectorAll('#board .tile.over')].map(t => t.className.match(/before|behind/)[0]));
  assert.deepEqual(await moves(() => drag('block2', tile('block1'), .2, {held: async () => assert.deepEqual(await lit(), ['before'])})), [{...at, place: 1}]);
  assert.deepEqual(await moves(() => drag('block2', tile('block1'), .8, {held: async () => assert.deepEqual(await lit(), ['behind'])})), [{...at, place: 2}]);
  assert.deepEqual(await moves(() => drag('block2', page.locator('#board .between[data-lane="0"]').first())), [{...at, place: 1}]);
  assert.deepEqual(await moves(() => drag('block3', tile('block0'), .2)), [{...at, id: 'block3', place: 0}], 'from lane B');
  assert.deepEqual(await lit(), []);
});

test('beside itself a block stays, and an empty place takes it as before', async () => {
  assert.deepEqual(await moves(() => drag('block0', tile('block1'), .2)), []);
  assert.deepEqual(await moves(() => drag('block0', slot(3))), [{dsp: 0, id: 'block0', lane: 0, place: 3}]);
});

test('with Ctrl a copy goes there, and the block stays', async () => {
  const says = () => page.evaluate(() => getComputedStyle(document.querySelector('.ghost'), '::after').content);
  const at = {dsp: 0, id: 'block0', lane: 0, what: 'copy', insert: true};
  assert.deepEqual(await moves(() => drag('block0', slot(3), .5, {ctrl: true, held: async () => assert.equal(await says(), '"Copy"')})), [{...at, place: 3}]);
  assert.deepEqual(await moves(() => drag('block0', tile('block1'), .2, {ctrl: true})), [{...at, place: 1}], 'beside itself too');
  assert.deepEqual(await moves(() => drag('block0', slot(3), .5, {held: () => page.keyboard.down(MAIN)})), [{...at, place: 3}], 'Ctrl pressed only at the end');
  await page.keyboard.up(MAIN);
  assert.equal(await page.evaluate(() => several), null);
});

test('Option copies on a Mac as well, and Alt nothing elsewhere', async () => {
  const goes = {dsp: 0, id: 'block0', lane: 0, place: 3};
  assert.deepEqual(await moves(() => drag('block0', slot(3), .5, {ctrl: true, key: 'Alt'})), [MAC ? {...goes, what: 'copy', insert: true} : goes]);
  await page.evaluate(() => { pending = null; drawChain(true); });
  assert.deepEqual(await moves(() => drag('block0', slot(3), .5, {held: () => page.keyboard.down('Alt')})), [MAC ? {...goes, what: 'copy', insert: true} : goes], 'pressed only at the end');
  await page.keyboard.up('Alt');
});

test('keys are named as this system has them: tooltips, menus and hints', async () => {
  const titles = where => where.evaluate(() => ['save', 'undo', 'redo'].map(id => document.getElementById(id)).filter(Boolean).map(b => /(?:Ctrl|Cmd)[^)]*/.exec(b.title)?.[0]).filter(Boolean));
  assert.deepEqual(await titles(page), ['Ctrl+S', 'Ctrl+Z', 'Ctrl+Shift+Z'].map(shown));
  assert.equal(await page.evaluate(() => PICK_KEY), shown('Ctrl'));
  const keys = async at => {
    await at.click({button: 'right'});
    const found = await page.evaluate(() => [...document.querySelectorAll('#contextMenu small')].map(s => s.textContent).filter(k => /Ctrl|Cmd/.test(k)));
    await page.keyboard.press('Escape');
    return found;
  };
  assert.deepEqual(await keys(tile('block0')), ['Ctrl+X', 'Ctrl+C', 'Ctrl+V', 'Ctrl+Shift+F'].map(shown));
  assert.deepEqual(await keys(slot(3)), [shown('Ctrl+V')]);
  assert.deepEqual(await keys(page.locator('#snaps button[data-index="0"]')), ['Ctrl+1', 'Ctrl+Shift+C', 'Ctrl+Shift+V'].map(shown));
  assert.deepEqual(await keys(page.locator('#presetButton')), ['Ctrl+S', 'Ctrl+Shift+S', 'Ctrl+I', 'Ctrl+E', 'Ctrl+Shift+L'].map(shown));
  const choose = id => app.evaluate(({app: main}, i) => main.menu.getMenuItemById(i).click(), id);
  await choose('focus');
  const focus = await until('Focus Mode', () => app.windows().find(p => p.url().endsWith('/focus_view.html')));
  await until('its state', () => focus.evaluate(() => typeof state !== 'undefined' && !!state));
  assert.deepEqual(await titles(focus), ['Ctrl+Z', 'Ctrl+Shift+Z'].map(shown));
  await choose('workbench');
  await until('back', () => page.evaluate(() => visible === true));
});

test('without the host\'s word for it a block goes to empty places only', async () => {
  await page.evaluate(() => { state = {...state, canDragBetween: false}; drawChain(true); });
  assert.deepEqual(await moves(() => drag('block2', tile('block1'), .2)), []);
  assert.deepEqual(await moves(() => drag('block0', slot(3), .5, {ctrl: true})), [{dsp: 0, id: 'block0', lane: 0, place: 3}]);
  await page.evaluate(() => { state = {...state, canDragBetween: true}; drawChain(true); });
});

const menu = page => page.locator('#contextMenu'), item = (page, name) => menu(page).getByRole('menuitem', {name, exact: false}).first();
const labels = page => page.evaluate(() => [...document.querySelectorAll('#contextMenu button:enabled')].map(b => b.firstChild.textContent));
const asks = async run => (await during(run)).map(([name, value]) => name === 'edit' ? value.what : name);

test('the right-click menu of a block picks it and does what the menu bar does', async () => {
  let asked = await during(async () => { await tile('block0').click({button: 'right', position: {x: 30, y: 40}}); await item(page, 'Copy block').click(); });
  assert.deepEqual(asked, [['select', {dsp: 0, id: 'block0'}], ['edit', {what: 'copy'}]]);
  asked = await during(async () => { await tile('block0').click({button: 'right', position: {x: 30, y: 40}}); await item(page, 'Bypass').click(); });
  const last = ([name, v]) => [name, v.id, v.key, v.value];      // (it may be picked again before the first answer)
  assert.deepEqual(last(asked.at(-1)), ['set', 'block0', '@enabled', false]);
  asked = await during(async () => { await tile('block0').click({button: 'right', position: {x: 30, y: 40}}); await item(page, 'Clear block').click(); });
  assert.deepEqual(asked.at(-1), ['remove', {dsp: 0, id: 'block0'}]);
});

test('a paste from a "+" goes to that place', async () => {
  const asked = await during(async () => { await slot(3).click({button: 'right'}); await item(page, 'Paste block here').click(); await until('the paste', () => lines().at(-1).name === 'edit'); });
  assert.deepEqual(asked.at(-1), ['edit', {what: 'paste', at: {dsp: 0, lane: 0, place: 3}}]);
  await page.evaluate(() => closePicker());
});

test('a snapshot that is not on is chosen first, then copied', async () => {
  const names = await asks(async () => { await page.locator('#snaps button[data-index="1"]').click({button: 'right'}); await item(page, 'Copy snapshot').click(); });
  assert.deepEqual(names, ['snapshot', 'copySnapshot']);
  await page.evaluate(() => ask('snapshot', 0));
  await until('the first again', () => page.evaluate(() => state.snapshot === 0));
});

test('the menus of a preset, and the keys in a menu', async () => {
  await page.locator('#presetButton').click();
  await page.locator('#presetList button', {hasText: 'Second Wind'}).last().click({button: 'right'});
  assert.deepEqual((await labels(page)).slice(0, 2), ['Load preset', 'Pin']);
  await page.keyboard.press('ArrowDown');
  assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Pin');
  await page.keyboard.press('Escape');
  assert.equal(await menu(page).count(), 0);
  assert.equal(await page.locator('#presetList').isVisible(), true, 'only the menu closed');
  await page.keyboard.press('Escape');
  await page.locator('#presetButton').click({button: 'right'});
  assert.ok((await labels(page)).includes('Rename preset'));
  await page.locator('#insp h4').first().click();              // (the menu lies over blocks in a small window)
  assert.equal(await menu(page).count(), 0, 'a click elsewhere');
});

test('an entry does nothing once another preset is loaded, and without the host\'s word there is no menu', async () => {
  await tile('block0').click({button: 'right', position: {x: 30, y: 40}});
  assert.deepEqual(await during(async () => { await page.evaluate(() => { state = {...state, loads: state.loads + 1}; }); await item(page, 'Clear block').click(); }), []);
  await page.evaluate(() => { state = {...state, canMenu: false}; });
  await tile('block1').click({button: 'right', position: {x: 30, y: 40}});
  assert.equal(await menu(page).count(), 0);
  await page.evaluate(() => { state = {...state, canMenu: true}; });
});

const at = () => page.evaluate(() => { const f = document.activeElement; return f.dataset.id || f.dataset.place && (f.classList.contains('between') ? 'between' : 'place') + f.dataset.place || f.closest('section, aside, nav, header, .drop')?.id || f.tagName; });

test('the arrow keys go along the chain and select, and a redraw leaves the keys there', async () => {
  await page.evaluate(() => { document.activeElement.blur(); pickBlock({dsp: 0, id: 'block0'}); });
  await until('block0', () => page.evaluate(() => state.selected.id === 'block0'));
  await page.keyboard.press('ArrowRight');
  assert.equal(await at(), 'block0', 'first the one selected');
  await page.keyboard.press('ArrowRight');
  assert.equal(await at(), 'between1');
  await page.keyboard.press('ArrowRight');
  await until('selected', () => page.evaluate(() => state.selected.id === 'block1' && localPick === null));
  await page.evaluate(() => drawChain(true));
  assert.equal(await at(), 'block1');
  await page.keyboard.press('ArrowDown');
  assert.match(await at(), /^(place|block)/);
  assert.equal(await page.evaluate(() => document.activeElement.dataset.lane), '1');
});

test('Tab leaves the chain and comes back to the selected block', async () => {
  await tile('block1').focus();
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => $('board').contains(document.activeElement)), false);
  await page.keyboard.press('Shift+Tab');
  assert.equal(await at(), 'block1');
  await until('every button can be reached again', () => page.evaluate(() => !$('board').querySelector('[tabindex="-1"]')));
});

test('P and I show their lists with the keys in them, F asks for the favourites', async () => {
  const asked = await during(async () => {
    await tile('block1').focus();
    await page.keyboard.press('p');
    assert.equal(await page.evaluate(() => document.querySelector('#drawer .prows').contains(document.activeElement)), true);
    const was = await page.evaluate(() => document.activeElement.textContent);
    await page.keyboard.press('ArrowDown');
    assert.notEqual(await page.evaluate(() => document.activeElement.textContent), was);
    await page.keyboard.press('i');
    assert.equal(await page.evaluate(() => $('drawer').getAttribute('aria-label')), 'IRs on the Floor');
    assert.equal(await page.evaluate(() => document.activeElement.tagName), 'INPUT', 'no IR there: its search');
    await page.keyboard.type('pif');                        // (typed, not keys)
    assert.equal(await page.evaluate(() => document.activeElement.value), 'pif');
    await page.evaluate(() => { document.activeElement.value = ''; document.activeElement.oninput(); document.activeElement.blur(); setView('rail', 'irs'); });
  });
  assert.deepEqual(asked, []);
  await page.keyboard.press('f');
  const other = await until('the favourites page', () => app.windows().find(p => p.url().endsWith('/command.html')));
  await until('shown', async () => /Favourites/.test(await other.locator('#title').innerText()));
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('workbench').click());
  await until('back', () => page.evaluate(() => visible === true));
});

test('T taps the tempo, in Focus Mode too, but not while something is typed or held down', async () => {
  const taps = async (from, press) => (await during(async () => { await press(); await new Promise(done => setTimeout(done, 1500)); }, from)).filter(([name]) => name === 'tempo').length;
  const three = async (from, more = {}) => { for (let n = 0; n < 3; n++) { await from.evaluate(m => document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 't', bubbles: true, cancelable: true, ...m})), more); await new Promise(done => setTimeout(done, 300)); } };
  assert.equal(await taps(page, () => three(page)), 1);
  assert.equal(await taps(page, () => three(page, {repeat: true})), 0);
  assert.equal(await taps(page, () => three(page, {ctrlKey: true})), 0);
  await page.evaluate(() => startRename('preset'));
  assert.equal(await taps(page, async () => { await page.keyboard.type('ttt', {delay: 300}); }), 0);
  await page.keyboard.press('Escape');
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('focus').click());
  const focus = await until('Focus Mode', () => app.windows().find(p => p.url().endsWith('/focus_view.html')));
  await until('shown', () => focus.evaluate(() => typeof visible !== 'undefined' && visible === true && !!state));
  assert.equal(await taps(focus, () => three(focus)), 1);
});
