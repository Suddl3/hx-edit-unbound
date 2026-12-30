'use strict';
// A Mac's keys and menu in the real window, with the made-up host: HXU_SYSTEM says it is one. What a Mac itself does with them is not seen here.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
let app, folder, workbench;
const until = async (what, check) => {
  for (const end = Date.now() + 6000; ; await new Promise(done => setTimeout(done, 20))) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
  }
};
const sent = name => { try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(line => line.name === name); } catch (_) { return []; } };
const edits = what => sent('edit').filter(line => line.value.what === what).length;

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-mac-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_SYSTEM: 'darwin', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  workbench = await until('the workbench', () => app.windows().find(page => page.url().endsWith('/workbench.html')));
  await workbench.locator('#board .tile[data-id^=block]').first().click();
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('the menu is the program\'s, with its own first', async () => {
  const labels = await app.evaluate(({app: main}) => main.menu.items.map(item => item.label));
  assert.equal(labels[0], 'HX Unbound');
});

test('Command+C copies the block, Ctrl+C does not', async () => {
  await workbench.keyboard.press('Meta+c');
  await until('the copy', () => edits('copy') === 1);
  await workbench.keyboard.press('Control+c');
  await workbench.keyboard.press('Meta+x');
  await until('the cut', () => edits('cut') === 1);
  assert.equal(edits('copy'), 1);
});

test('a click with Command is one with Ctrl', async () => {
  assert.ok(await workbench.evaluate(() => new MouseEvent('click', {metaKey: true}).ctrlKey && !new MouseEvent('click').ctrlKey && !new KeyboardEvent('keydown', {metaKey: true}).ctrlKey));
});

test('the menu\'s Copy is the text\'s while one is typed, else the block\'s', async () => {
  const before = edits('copy');
  await app.evaluate(({app: main}) => {
    main.copied = 0;
    main.typing = true;
    main.typingIn = () => ({executeJavaScript: async () => main.typing, copy: () => { main.copied++; }});
    main.menu.getMenuItemById('copy').click();
  });
  await until('the text', () => app.evaluate(({app: main}) => main.copied === 1));
  assert.equal(edits('copy'), before);
  await app.evaluate(({app: main}) => { main.typing = false; main.menu.getMenuItemById('copy').click(); });
  await until('the block', () => edits('copy') === before + 1);
});

test('the delete key, a Backspace there, clears the block, but not from a slider', async () => {
  const removed = () => sent('remove').length;
  await workbench.locator('#board .tile[data-id^=block]').first().click();
  const before = removed();
  await workbench.evaluate(() => { const bar = document.createElement('input'); bar.id = 'own'; bar.type = 'range'; document.body.append(bar); bar.focus(); });
  await workbench.keyboard.press('Backspace');
  await workbench.evaluate(() => { document.getElementById('own').remove(); });
  const copies = edits('copy');
  await workbench.keyboard.press('Meta+c');                // (its request comes after any of the other)
  await until('the copy', () => edits('copy') === copies + 1);
  assert.equal(removed(), before);
  await workbench.keyboard.press('Backspace');
  await until('the block cleared', () => removed() === before + 1);
});

test('the preset list\u2019s menu names Command', async () => {
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  const sheet = await until('the list', () => app.windows().find(page => page.url().endsWith('/sheet.html')));
  await until('its rows', async () => await sheet.locator('#grid [data-place]').count() === 128);
  await sheet.locator('#grid [data-place="5"]').click({button: 'right'});
  const words = await sheet.locator('#contextMenu').innerText();
  assert.match(words, /Cmd\+C/);
  assert.doesNotMatch(words, /Ctrl/);
});

test('nothing went wrong', async () => {
  assert.deepEqual(await app.evaluate(({app: main}) => main.problems), []);
});
