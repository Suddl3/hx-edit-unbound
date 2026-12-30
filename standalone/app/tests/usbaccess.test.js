'use strict';
// Linux: the box with the command that lets the editor at the Floor, in the real window (HXU_SYSTEM says it is one): only on the host's word.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
const DENIED = /NO_PERMISSION = \(\s*"([^"]+)"\s*"([^"]+)"/.exec(fs.readFileSync(path.join(APP, '..', 'hxhost', 'floorusb.py'), 'utf8')).slice(1).join('');
let app, folder, workbench, status;

const until = async (what, check) => {
  for (const end = Date.now() + 8000; ; await new Promise(done => setTimeout(done, 25))) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
  }
};
const asked = () => app.evaluate(({app: main}) => main.asked);
// What is wrong, as the host says it; it stands in the window then.
const sick = async text => {
  await workbench.evaluate(line => window.chrome.webview.postMessage(line), JSON.stringify({name: 'sick', value: text}));
  await until('the words', async () => await status.locator('#text').innerText() === text);
};

async function open(system) {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-access-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_SYSTEM: system,
               HXU_HOST: JSON.stringify([process.execPath, path.join(__dirname, 'talk_host.js'), path.join(folder, 'sent.jsonl')])};
  delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  await app.evaluate(({app: main}) => {
    main.asked = [];
    main.dialogs.showMessageBox = async (_window, options) => { main.asked.push(options); return {response: 1}; };
  });
  const at = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
  workbench = await at('workbench.html');
  status = await at('status.html');
  await until('a state', () => workbench.evaluate(() => typeof state !== 'undefined' && !!state && !!state.preset));
}
test.afterEach(async () => {
  if (app) {                                              // (its preset has changes: closing asks, and the first button leaves them)
    await app.evaluate(({app: main}) => { main.dialogs.showMessageBox = async () => ({response: 0}); });
    await app.close();
  }
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
  app = folder = null;
});

test('Linux: shown once when the host may not use the Floor, and for nothing else', async () => {
  await open('linux');
  await sick('No Helix Floor found.');
  await sick('');
  assert.deepEqual(await asked(), []);                    // (nor was it at the start: this PC has no rule of ours)
  await sick(DENIED);
  await until('the box', async () => (await asked()).length === 1);
  const [box] = await asked();
  assert.match(box.message, /does not let the editor use the Floor/);
  assert.match(box.detail, /sudo sh '.*allow-floor\.sh'/);
  await sick('');
  await sick(DENIED);
  await new Promise(done => setTimeout(done, 300));
  assert.equal((await asked()).length, 1);
  // (the menu shows it whenever it is asked for)
  await sick('');
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('usb').click());
  await until('the box again', async () => (await asked()).length === 2);
  assert.doesNotMatch((await asked())[1].message, /does not let/);
});

test('Windows never shows it', async () => {
  await open('win32');
  await sick(DENIED);
  await new Promise(done => setTimeout(done, 300));
  assert.deepEqual(await asked(), []);
});
