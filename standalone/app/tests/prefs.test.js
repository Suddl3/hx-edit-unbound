'use strict';
// The Preferences window, in the real window with the made-up host (stub/host.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, workbench, prefs, log = '';
const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-2000));
    await new Promise(done => setTimeout(done, 20));
  }
};
const page = file => app.windows().find(p => p.url().endsWith('/' + file));
const asked = () => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line))
  .filter(line => line.name === 'preferences').map(line => line.value);
const last = async (what, wanted) => until(what, () => JSON.stringify(asked().at(-1)) === JSON.stringify(wanted));
const menu = id => app.evaluate(({app: main}, i) => main.menu.getMenuItemById(i).click(), id);
const row = name => prefs.locator('.item', {has: prefs.locator('label', {hasText: new RegExp('^' + name + '$')})});
const openIt = async () => {
  await menu('preferences');
  prefs = await until('the window', () => page('prefs.html'));
  await prefs.locator('#rows .item').first().waitFor();
};
const isOpen = () => prefs.evaluate(() => !document.getElementById('window').hidden || !document.getElementById('question').hidden);
const closed = () => until('closed', async () => !await isOpen());

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-prefs-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  app.process().stderr.on('data', data => { log += data; });
  workbench = await until('the page', () => page('workbench.html'));
  await workbench.locator('#board .tile[data-id]').first().waitFor();
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('Alt+Enter opens it, Escape and Enter close it, and it is read anew each time', async () => {
  await until('its page, loaded at the start', () => page('prefs.html'));
  await app.evaluate(({webContents}) => {
    const at = webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html'));
    for (const type of ['keyDown', 'keyUp']) at.sendInputEvent({type, keyCode: 'Enter', modifiers: ['alt']});
  });
  prefs = await until('the window', () => page('prefs.html'));
  await prefs.locator('#rows .item').first().waitFor();
  assert.deepEqual(asked(), [{what: 'read'}]);
  await prefs.keyboard.press('Escape');
  await closed();
  await last('told', {what: 'close'});
  await openIt();
  await prefs.locator('#title').click();
  await prefs.keyboard.press('Enter');
  await closed();
  assert.deepEqual(asked().map(v => v.what), ['read', 'close', 'read', 'close']);
});

test('every choice shows its value and is asked for once', async () => {
  await openIt();
  const pick = async (name, value, wanted) => {
    const before = asked().length, control = row(name).locator('select, input').first();
    if (typeof value === 'boolean') await control.setChecked(value); else await control.selectOption(value);
    await last(name, {what: 'set', ...wanted});
    assert.equal(asked().length, before + 1, name);
  };
  assert.equal(await row('Layout').locator('select').inputValue(), 'workbench');
  await pick('Layout', 'stage', {name: 'layout', value: 'stage'});
  await pick('One scene for the whole preset', false, {name: 'scenePin', value: false});
  await pick('Show gear as', 'real-3d', {name: 'gear', value: 'real-3d'});
  await pick('Preset numbers', 'bank', {name: 'presetNumbering', value: 'bank'});
  await pick('Names under the blocks', false, {name: 'blockNames', value: false});
  await pick('Stereo IR files', 'both', {name: 'irChannel', value: 'both'});
  await pick('Compare by', 'peak', {name: 'levels', value: {metric: 'peak'}});
  await until('a preset by its bank', async () => /As loud as preset 02B/.test(await row('Bring presets to').locator('select').innerText()));
  assert.equal(await row('Bring presets to').locator('input').isHidden(), true);
  await pick('Bring presets to', 'custom', {name: 'levels', value: {target: 'custom'}});
  const level = row('Bring presets to').locator('input');
  await level.waitFor();
  await level.fill('-200');
  await level.press('Enter');
  await last('the nearest end', {what: 'set', name: 'levels', value: {target: 'custom', custom: -60}});
  await pick('Snapshots to scan', '4', {name: 'levels', value: {snapshots: '4'}});
  await pick('Send look changes at once', true, {name: 'linkBridge', value: true});
  const width = row('Captures drawer').locator('input');
  await width.fill('444');
  await width.press('Enter');
  await last('the width', {what: 'set', name: 'drawerWidth', value: 444});
  assert.equal(await isOpen(), true);
  await width.fill('');
  await width.press('Enter');
  await until('the width it has', async () => await width.inputValue() === '444');
});

test('gear without its pictures says so', async () => {
  assert.match(await row('Show gear as').locator('select').innerText(), /without logos \(pictures not on this PC\)/);
  await row('Show gear as').locator('select').selectOption('real-plain');
  await until('the note', async () => /Get these pictures/.test(await row('Show gear as').innerText()));
});

test('folders and files come from a dialog only, and can be forgotten', async () => {
  assert.match(await row('Large capture pictures').innerText(), /C:\/gone \(not there now\)/);
  assert.match(await row('Developer file').innerText(), /Found: C:\/found\.live\.json/);
  await app.evaluate(({app: main}) => { main.asked = []; main.dialogs.showOpenDialog = async (_w, options) => { main.asked.push(options.properties); return {canceled: false, filePaths: ['C:/picked']}; }; });
  const chosen = () => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(line => line.name === 'chosen').map(line => line.value);
  await row('Large gear pictures').getByText('Choose...').click();
  await until('the folder', () => chosen().length === 1);
  await row('Developer file').getByText('Choose...').click();
  await until('the file', () => chosen().length === 2);
  assert.deepEqual(chosen(), [{kind: 'prefFolder', id: 'models', paths: ['C:/picked']}, {kind: 'prefFile', id: 'floorLiveJson', paths: ['C:/picked']}]);
  assert.deepEqual(await app.evaluate(({app: main}) => main.asked), [['openDirectory'], ['openFile']]);
  await row('Large capture pictures').getByText('Forget').click();
  await last('forgotten', {what: 'set', name: 'forget', value: 'captures'});
  await until('the word', async () => await prefs.locator('#note').innerText() === 'Not this one.');
});

test('the tools of other projects are downloaded, stopped and removed from here', async () => {
  const at = row('Floor tools'), get = at.locator('button').first(), strip = () => page('fetching.html').locator('#text').innerText();
  assert.match(await at.innerText(), /HX Unbound project on GitHub, under the GPL-3[\s\S]*Not on this PC/);
  assert.deepEqual([await get.innerText(), await at.getByText('Remove').isDisabled()], ['Download (6 MB)', true]);
  await get.click();
  await last('asked', {what: 'tools', do: 'get', name: 'hx-unbound-floor'});
  await until('how far it is', async () => await get.innerText() === 'Cancel' && /Downloading: 0 of about 6 MB/.test(await at.innerText()) && /Downloading/.test(await strip()));
  await page('fetching.html').locator('#stop').click();
  await last('stopped', {what: 'tools', do: 'stop'});
  await until('as before', async () => await get.innerText() === 'Download (6 MB)' && await strip() === '');
  assert.match(await row('Send look changes at once').innerText(), /Off for now: it needs the Floor tools/);
});

test('a TONE3000 key is saved from its field, which keeps only what was refused', async () => {
  const at = row('Publishable Key'), field = at.locator('input'), save = at.getByText('Save', {exact: true});
  const text = wanted => until(wanted, async () => (await at.locator('.path').innerText()).includes(wanted));
  await text('Used from HX Edit Unbound');
  assert.deepEqual([await save.isDisabled(), await at.getByText('Forget').isDisabled()], [true, true]);
  await field.fill('t3k_sec_made-up');
  await save.click();
  await last('asked', {what: 'set', name: 'toneKey', value: 't3k_sec_made-up'});
  await until('the word', async () => await prefs.locator('#note').innerText() === 'Not a key.');
  assert.equal(await field.inputValue(), 't3k_sec_made-up');
  await field.fill('t3k_pub_made-up');
  await field.press('Enter');
  await last('asked', {what: 'set', name: 'toneKey', value: 't3k_pub_made-up'});
  await text('Saved in this program');
  assert.deepEqual([await isOpen(), await field.inputValue(), await save.isDisabled()], [true, '', true]);
  assert.doesNotMatch(await prefs.content(), /made-up/);
  await at.getByText('Forget').click();
  await last('forgotten', {what: 'set', name: 'forget', value: 'toneKey'});
  await text('None yet');
  await field.fill('t3k_pub_not-saved');
  await prefs.keyboard.press('Escape');
  await closed();
  await openIt();
  assert.equal(await field.inputValue(), '');
});

test('the defaults are asked about first, with the keys on Cancel', async () => {
  const before = asked().length;
  await prefs.locator('#defaults').click();
  assert.match(await prefs.locator('#question').innerText(), /looks, pinned presets[\s\S]*everything on the Floor stay/);
  await prefs.keyboard.press('Enter');
  await until('back', () => prefs.locator('#window').isVisible());
  assert.equal(asked().length, before);
  await prefs.locator('#defaults').click();
  await prefs.locator('#yes').click();
  await last('put back', {what: 'defaults'});
  await until('the layout', async () => await row('Layout').locator('select').inputValue() === 'workbench');
});

test('while it is open the menu and the keys leave the pages alone', async () => {
  const front = () => app.windows().some(p => p.url().endsWith('/command.html'));
  await menu('command');
  await app.evaluate(({webContents}) => {
    const at = webContents.getAllWebContents().find(c => c.getURL().endsWith('/prefs.html'));
    for (const type of ['keyDown', 'keyUp']) at.sendInputEvent({type, keyCode: 'M', modifiers: ['control', 'shift']});
  });
  await menu('presets');
  await new Promise(done => setTimeout(done, 150));
  assert.equal(front(), false);
  assert.equal(await page('sheet.html').evaluate(() => document.getElementById('form').hidden), true);
});

test('no page can ask for it, and what is kept elsewhere is opened there', async () => {
  const before = asked().length;
  await workbench.evaluate(() => { ask('preferences', {what: 'defaults'}); ask('select', {dsp: 0, id: 'block0'}); });
  await until('the later one', () => fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').trim().endsWith('}'));
  assert.equal(asked().length, before);
  await row('Art packs').getByRole('button').click();
  await closed();
  await until('the page', () => workbench.evaluate(() => [view.half, view.full].includes('look') && lookScope === 'packs'));
  assert.deepEqual(await app.evaluate(({app: main}) => main.problems), []);
});
