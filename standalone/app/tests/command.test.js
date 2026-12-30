'use strict';
// The command page in Electron: opened, fed what the host would send, and what it asks for. Off the screen, never active.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

const APP = path.join(__dirname, '..');
let app, folder, page, log = '';

const until = async (what, check, ms = 8000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-2000));
    await new Promise(done => setTimeout(done, 25));
  }
};
const sent = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); }
  catch (_) { return []; }
};
const asked = name => sent().filter(line => line.type === 'action' && line.name === name).map(line => line.value);
const lastAsked = name => asked(name).at(-1);
const give = message => app.evaluate(({webContents}, text) => {
  webContents.getAllWebContents().find(c => c.getURL().endsWith('/command.html')).send('page', text);
}, JSON.stringify(message));

const value = (number, name, held, lo = null, hi = null) => ({number, name, value: held, lo, hi});
const source = (n, name, group, more = {}) => ({source: n, name, group, type: 0, typeName: 'None', values: [], switch: null,
                                                 canLabel: group === 'switch', canColour: group === 'switch', ...more});
const data = {
  connected: true, preset: 'Made <Up>', labelLongest: 16, colors: ['Auto', 'White', 'Red', 'Orange'],
  types: {instant: [[18, 'MIDI CC']], switch: [[1, 'MIDI CC'], [12, 'Hotkey']], exp: [[3, 'MIDI CC']]},
  sources: [source(0, 'Instant 1', 'instant'),
            source(6, 'FS1', 'switch', {type: 1, typeName: 'MIDI CC', switch: {label: 'Jump', ownLabel: true, colour: 2},
                                        values: [value(1, 'Channel', 0, 0, 16), value(2, 'CC', 7, 0, 127), value(3, 'Value', 100, 0, 127)]}),
            source(18, 'Toe switch', 'switch', {type: 12, typeName: 'Hotkey', values: [value(4, 'Key', 3)], canColour: false,
                                                switch: {label: 'Hotkey', ownLabel: false, colour: 0}}),
            source(19, 'EXP 1', 'exp')],
};

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-command-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  app.process().stderr.on('data', chunk => { log += chunk; });
  await until('workbench', () => app.windows().find(p => p.url().endsWith('/workbench.html')));
  await app.evaluate(({app: main}) => main.openCommandPage('command'));
  page = await until('command page', () => app.windows().find(p => p.url().endsWith('/command.html')));
  await until('ready', () => sent().some(line => line.type === 'ready' && line.page === 'command'));
  await give({type: 'command', command: data});
});
test.after(async () => {
  if (app) await app.close();
  fs.rmSync(folder, {recursive: true, force: true, maxRetries: 5});
});

test('the positions are shown with type, switch label and colour, and names stay text', async () => {
  await until('tiles', async () => (await page.locator('.source').count()) === 4);
  assert.match(await page.locator('.source[data-source="6"]').innerText(), /FS1[\s\S]*MIDI CC[\s\S]*Jump/);
  assert.match(await page.locator('#preset').innerText(), /Made <Up>/);
  assert.deepEqual(await until('geq asked', () => asked('geq').length && asked('geq')), [{what: 'read'}]);
});

test('a type, a value, a label and a colour are asked for as they are picked', async () => {
  await page.locator('.source[data-source="6"]').click();
  await page.locator('#type').selectOption('12');
  assert.deepEqual(await until('type', () => lastAsked('command')), {what: 'type', source: 6, type: 12});
  await page.locator('input[data-number="2"]').fill('80');
  await page.locator('input[data-number="2"]').press('Enter');
  await until('value', () => lastAsked('command').what === 'value');
  assert.deepEqual(lastAsked('command'), {what: 'value', source: 6, number: 2, value: 80});
  await page.locator('#label').fill('Solo');
  await page.locator('#label').press('Enter');
  await until('label', () => lastAsked('command').what === 'label');
  assert.deepEqual(lastAsked('command'), {what: 'label', source: 6, text: 'Solo'});
  await page.locator('#colour').selectOption('3');
  await until('colour', () => lastAsked('command').what === 'colour');
  assert.deepEqual(lastAsked('command'), {what: 'colour', source: 6, colour: 3});
});

test('a value with names is picked by its name', async () => {
  const named = value(1, 'Message', 1, 0, 2);
  const sources = data.sources.map(one => one.source === 18 ? {...one, type: 6, typeName: 'MMC', values: [{...named, names: ['Stop', 'Play', '<Fwd>']}]} : one);
  await give({type: 'command', command: {...data, sources}});
  await page.locator('.source[data-source="18"]').click();
  await page.locator('select[data-number="1"]').selectOption({label: '<Fwd>'});
  await until('picked', () => lastAsked('command').what === 'value' && lastAsked('command').source === 18);
  assert.deepEqual(lastAsked('command'), {what: 'value', source: 18, number: 1, value: 2});
  await give({type: 'command', command: data});
  await page.locator('.source[data-source="6"]').click();
});

test('Ctrl+S saves with what is being typed, and the field keeps the keys', async () => {
  for (const [field, text, value] of [['#label', 'Boost', {what: 'label', source: 6, text: 'Boost'}], ['input[data-number="2"]', '81', {what: 'value', source: 6, number: 2, value: 81}]]) {
    const before = sent().length;
    await page.locator(field).fill('');
    await page.keyboard.type(text);
    await page.keyboard.press(MAIN + '+s');
    await until('saved', () => sent().slice(before).some(line => line.name === 'save'));
    assert.deepEqual(sent().slice(before).map(line => [line.name, line.value]), [['command', value], ['save', null]]);
    await give({type: 'command', command: data});
    await new Promise(done => setTimeout(done, 100));
    assert.ok(await page.locator(field).evaluate(node => node === document.activeElement), field);
  }
});

test('a position and a field keep the keys when the page is drawn again, and what is typed stays', async () => {
  const has = selector => page.locator(selector).evaluate(node => node === document.activeElement);
  const again = async (more = {}) => { await give({type: 'command', command: {...data, ...more}}); await give({type: 'notice', text: 'Something'}); await new Promise(done => setTimeout(done, 100)); };
  await page.locator('.source[data-source="19"]').focus();
  await page.keyboard.press('Enter');
  assert.ok(await has('.source[data-source="19"]'));
  await page.locator('.source[data-source="6"]').click();
  await page.locator('#type').focus();
  await again();
  assert.ok(await has('#type'));
  await page.locator('#label').fill('');
  await page.keyboard.type('Ab');
  await again();
  await page.keyboard.type('c');
  assert.ok(await has('#label'));
  assert.equal(await page.locator('#label').inputValue(), 'Abc');
  await page.keyboard.press('Enter');
  await until('label', () => lastAsked('command').text === 'Abc');
  // (another preset: what was typed for the one before is not for it)
  await page.locator('#label').fill('Nope');
  const before = asked('command').length;
  await again({preset: 'Other'});
  assert.equal(await page.locator('#label').inputValue(), 'Jump');
  await page.locator('.source[data-source="0"]').click();
  assert.equal(asked('command').length, before);
  await give({type: 'command', command: data});
  await page.locator('.source[data-source="6"]').click();
});

test('a value out of its range is not sent', async () => {
  const before = asked('command').length;
  await page.locator('input[data-number="1"]').fill('17');
  await page.locator('input[data-number="1"]').press('Enter');
  await new Promise(done => setTimeout(done, 200));
  assert.equal(asked('command').length, before);
});

test('a value without a range and a colour a switch does not have cannot be changed', async () => {
  await page.locator('.source[data-source="18"]').click();
  assert.equal(await page.locator('input[data-number="4"]').isDisabled(), true);
  assert.equal(await page.locator('#colour').isDisabled(), true);
  assert.equal(await page.locator('#label').isDisabled(), false);
});

test('a hotkey is learned from the keys that are pressed, and those do nothing else', async () => {
  const keys = ['None', 'A', 'B'], hot = source(18, 'Toe switch', 'switch', {type: 12, typeName: 'Hotkey', canColour: false,
    values: [value(1, 'Modifier 1', 0, 0, 4), value(2, 'Modifier 2', 0, 0, 4), value(3, 'Modifier 3', 0, 0, 4), {...value(4, 'Key', 2, 0, 99), names: keys}],
    switch: {label: 'Hotkey', ownLabel: false, colour: 0}});
  await give({type: 'command', command: {...data, sources: [...data.sources.slice(0, 2), hot, data.sources[3]]}});
  await page.locator('.source[data-source="18"]').click();
  await until('the key by its name', () => page.locator('select[data-number="4"]').count());
  assert.equal(await page.locator('select[data-number="4"] option:checked').innerText(), 'B');
  const before = ['undo', 'exit', 'save', 'menu'].map(name => asked(name).length);
  for (const [press, key, modifiers] of [['Control+Shift+KeyZ', 26, [1, 3]], ['F1', 58 - 3, []], ['Escape', 41 - 3, []], ['Control+KeyS', 19, [3]], ['F11', 68 - 3, []], ['Control+Shift+KeyM', 13, [1, 3]]]) {
    const count = asked('command').length;
    await page.locator('#learn').click();
    assert.match(await page.locator('#learn').innerText(), /Press the keys now/);
    await page.keyboard.press(press);
    await until(press, () => asked('command').length > count);
    assert.deepEqual(lastAsked('command'), {what: 'keys', source: 18, key, modifiers});
    assert.equal(await page.locator('#learn').innerText(), 'Learn');
  }
  await page.locator('#learn').click();
  await page.locator('#learn').click();
  await page.keyboard.press('KeyA');
  await new Promise(done => setTimeout(done, 200));
  assert.equal(lastAsked('command').key, 13);
  assert.deepEqual(['undo', 'exit', 'save', 'menu'].map(name => asked(name).length), before);
  await give({type: 'command', command: data});
});

test('copy and paste, undo, redo, save and back go to the host', async () => {
  await page.locator('.source[data-source="6"]').click();
  await page.locator('#copy').click();
  await until('copy', () => lastAsked('command').what === 'copy');
  await page.locator('#paste').click();
  await until('paste', () => lastAsked('command').what === 'paste');
  await page.locator('#title').click();
  await page.keyboard.press(MAIN + '+z');
  await page.keyboard.press(MAIN + '+y');
  await page.keyboard.press(MAIN + '+s');
  await page.keyboard.press('Escape');
  await until('keys', () => asked('undo').length && asked('redo').length && asked('save').length && asked('exit').length);
});

test('Cut and Clear, by the buttons and by the menu of a right-click, which picks the position', async () => {
  await page.locator('.source[data-source="6"]').click();
  for (const [id, wanted] of [['cut', {what: 'cut', source: 6}], ['clear', {what: 'type', source: 6, type: 0}]]) {
    await page.locator('#' + id).click();
    await until(id, () => JSON.stringify(lastAsked('command')) === JSON.stringify(wanted));
  }
  await page.locator('.source[data-source="18"]').click({button: 'right'});
  assert.deepEqual(await page.locator('#contextMenu button').allInnerTexts(), ['Cut', 'Copy', 'Paste', 'Clear']);
  await page.locator('#contextMenu button', {hasText: 'Cut'}).click();
  await until('the cut', () => lastAsked('command').what === 'cut' && lastAsked('command').source === 18);
  await page.locator('.source[data-source="0"]').click({button: 'right'});
  assert.deepEqual(await page.locator('#contextMenu button:enabled').allInnerTexts(), ['Paste']);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#contextMenu').count(), 0);
  assert.equal(await page.locator('#commandView').isVisible(), true);
});

test('all commands are copied, pasted and cleared by three buttons, each one request', async () => {
  await give({type: 'command', command: {...data, copiedAll: false}});
  await until('no copy yet', () => page.locator('#pasteAll').isDisabled());
  const wanted = async (id, what) => {
    const count = asked('command').length;
    await page.locator(id).click();
    await until(what, () => asked('command').length > count);
    assert.deepEqual(asked('command').slice(count), [{what}]);
  };
  await wanted('#copyAll', 'copyAll');
  await give({type: 'command', command: {...data, copiedAll: true}});
  await until('a copy', () => page.locator('#pasteAll').isEnabled());
  await wanted('#pasteAll', 'pasteAll');
  await wanted('#clearAll', 'clearAll');
  const none = data.sources.map(one => ({...one, type: 0, typeName: 'None', values: [], switch: null}));
  await give({type: 'command', command: {...data, sources: none, copiedAll: true}});
  await until('nothing to copy or clear', async () => await page.locator('#copyAll').isDisabled() && await page.locator('#clearAll').isDisabled());
  assert.equal(await page.locator('#pasteAll').isEnabled(), true);
  await give({type: 'command', command: {...data, connected: false}});
  await until('not connected', async () => await page.locator('#copyAll').count() === 0);
  await give({type: 'command', command: data});
});

const EQ = {190: 110, 191: 0.707, 192: 0, 193: 2000, 194: 0.707, 195: 0, 196: 8000, 197: 0.707, 198: 0, 199: 19.899999618530273,
            200: 20100, 201: 0, 202: 3, 203: false};
const RANGES = {190: [20, 500], 191: [0.1, 10], 192: [-12, 12], 193: [125, 8000], 194: [0.1, 10], 195: [-12, 12], 196: [500, 18000],
                197: [0.1, 10], 198: [-12, 12], 199: [19.9, 1000], 200: [1000, 20100], 201: [-60, 12], 202: [1, 3]};
const giveEq = values => give({type: 'geq', geq: {values: {...EQ, ...values}, ranges: RANGES}});
const control = id => page.locator(`input[data-setting="${id}"]`);
const shownOf = id => page.locator(`input[data-setting="${id}"] + output`).innerText();
const slide = (id, places) => control(id).evaluate((input, all) => {
  for (const place of all) { input.value = place; input.dispatchEvent(new Event('input')); }
}, places);
const sets = id => asked('geq').filter(v => v.what === 'set' && v.id === id).map(v => v.value);

test('the scroll bars of our own pages are dark', async () => {
  const looks = at => at.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
  assert.equal(await looks(page), 'dark');
  for (const file of ['sheet.html', 'status.html']) assert.equal(await looks(await until(file, () => app.windows().find(p => p.url().endsWith('/' + file)))), 'dark', file);
  assert.equal(await page.locator('#sources').evaluate(e => getComputedStyle(e).scrollbarColor), 'rgb(68, 68, 68) rgba(0, 0, 0, 0)');
});

test('the Global EQ shows every setting with its unit, and no undo', async () => {
  await app.evaluate(({app: main}) => main.openCommandPage('geq'));
  await giveEq({190: 250, 200: 8000, 201: -3});
  await control(190).waitFor();
  assert.deepEqual([await shownOf(190), await shownOf(193), await shownOf(199), await shownOf(200), await shownOf(201), await shownOf(191)],
                   ['250 Hz', '2.0 kHz', 'Off', '8.0 kHz', '-3.0 dB', '0.7']);
  assert.equal(await page.locator('#eqView input[type="range"]').count(), 12);
  assert.equal(await page.locator('#eqApply').inputValue(), '3');
  assert.equal(await page.locator('#undo').isHidden(), true);
  assert.match(await page.locator('#eqView').innerText(), /no Undo/);
});

test('On, Apply EQ and Reset are asked for', async () => {
  await page.locator('#eqOn').click();
  await page.locator('#eqApply').selectOption('2');
  await page.locator('#eqReset').click();
  await until('asked', () => asked('geq').some(v => v.what === 'reset'));
  assert.deepEqual([sets(203), sets(202)], [[true], [2]]);
});

test('a dragged slider sends few values, the last one always, and is not moved by what comes back', async () => {
  const before = sets(199).length;
  const curve = await page.locator('#eqCurve').getAttribute('d');
  await slide(199, Array.from({length: 40}, (_, n) => 100 + n * 10));
  await giveEq({199: 30});                                      // an echo of an earlier value, while it is held
  assert.equal(await control(199).inputValue(), '490');
  await control(199).dispatchEvent('change');
  await until('last value', () => sets(199).at(-1) === 136);
  assert.ok(sets(199).length - before <= 4, String(sets(199)));
  assert.notEqual(await page.locator('#eqCurve').getAttribute('d'), curve);
});

test('without a release the last value is still sent, and then the Floor\'s word is shown', async () => {
  await slide(192, ['1', '2', '-4.5']);
  await until('last value', () => sets(192).at(-1) === -4.5);
  await control(192).evaluate(input => input.dispatchEvent(new Event('blur')));
  await giveEq({192: -6});
  await until('followed', async () => (await shownOf(192)) === '-6.0 dB');
});

test('the ends of the cuts are Off, at the range\'s own numbers', async () => {
  await slide(200, ['1000']);
  await slide(199, ['0']);
  await until('ends', () => sets(200).at(-1) === 20100 && sets(199).at(-1) === 19.9);
  assert.deepEqual([await shownOf(200), await shownOf(199)], ['Off', 'Off']);
  assert.deepEqual(await app.evaluate(({app: main}) => main.problems), []);
});
