'use strict';
// The window's close: what it says of a job that runs and of a look that is lost, and that it waits for the host. And the log.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const {closing} = require('../lib/closing.js');

const APP = path.join(__dirname, '..');

const until = async (what, check, ms = 8000) => {
  for (const end = Date.now() + ms; ;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
    await new Promise(done => setTimeout(done, 25));
  }
};

// The window with talk_host.js; its dialogs are answered from `answers`, one after another (the last for good).
async function rig(answers, body) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-leaving-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_HOST: JSON.stringify([process.execPath, path.join(__dirname, 'talk_host.js'), path.join(folder, 'sent.jsonl')])};
  delete env.ELECTRON_RUN_AS_NODE;
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  const child = app.process(), gone = new Promise(done => child.once('exit', () => done('gone')));
  try {
    const at = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
    const workbench = await at('workbench.html'), status = await at('status.html');
    await until('a state', () => workbench.evaluate(() => typeof state !== 'undefined' && !!state && !!state.preset));
    await app.evaluate(({app: main}, list) => {
      main.asked = [];
      main.dialogs.showMessageBox = async (_window, options) => { main.asked.push(options); return {response: list.length > 1 ? list.shift() : list[0]}; };
    }, answers);
    const ask = (name, value) => workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name, value}));
    const say = async (...lines) => {                     // (from the host; the last line shows that they have come)
      const mark = 'mark ' + Math.random();
      await ask('answers', [...lines, {type: 'device', name: mark, connected: true, firmware: ''}]);
      await until('heard', async () => (await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].getTitle())).includes(mark));
    };
    const close = () => app.evaluate(({BaseWindow}) => { setTimeout(() => BaseWindow.getAllWindows()[0].close(), 5); });
    const asked = () => app.evaluate(({app: main}) => main.asked);
    const state = more => workbench.evaluate(() => state).then(now => ({type: 'post', page: 'workbench', message: {type: 'state', state: {...now, ...more}}}));
    await body({app, folder, status, ask, say, close, asked, state, gone: ms => Promise.race([gone, new Promise(done => setTimeout(done, ms, 'still there'))]),
                log: () => fs.readFileSync(path.join(folder, 'profile', 'editor.log'), 'utf8')});
  } finally {
    if (child.exitCode === null) await app.evaluate(({app: main}) => main.exit(0)).catch(() => child.kill());
    await gone;
    fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
  }
}
const SENDS = {type: 'work', text: 'Pictures are being sent to your Floor.', detail: 'It goes on later.', stops: true};

test('a job that runs: it says which, stays by default, and stopping it lets it end', async () => {
  await rig([0, 1, 0], async ({status, ask, say, close, asked, state, gone, log}) => {
    await ask('ends', {seconds: 20, ms: 3000});           // (longer than a host gets that does not say so)
    await say(await state({changed: false, unsaved: false}), SENDS);
    await close();
    const [first] = await until('asked', async () => { const all = await asked(); return all.length && all; });
    assert.deepEqual([first.message, first.detail, first.buttons, first.defaultId, first.cancelId],
      [SENDS.text, SENDS.detail, ['Keep it open', 'Stop it and close'], 0, 0]);
    assert.equal(await gone(400), 'still there');
    await close();
    await until('it says that it finishes', async () => /^Finishing/.test(await status.locator('#text').innerText()));
    await close();                                        // (again: nothing more is asked)
    assert.equal((await asked()).length, 2);
    assert.equal(await gone(9000), 'gone');
    assert.match(log(), /HX Unbound \S+ starts\n[^]*\[host\] its last words\n/);
  });
});

test('a job that is over, or whose Floor or host is gone, does not hold the window', async () => {
  await rig([0], async ({ask, say, close, asked, state, gone, app}) => {
    const changed = await state({changed: false, unsaved: false});
    await say(changed, SENDS, {...SENDS, text: ''});
    await say({...SENDS, stops: false}, {type: 'problem', text: 'The connection is lost.'}, {type: 'problem', text: ''});
    await say(SENDS);
    await ask('die');
    await until('no Floor in the title', async () => /no Helix Floor/.test(await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].getTitle())));
    await close();
    assert.equal(await gone(6000), 'gone');
  });
});

test('a job that is about to end is waited for, and not asked about', async () => {
  await rig([0], async ({say, close, asked, state, gone}) => {
    await say(await state({changed: false, unsaved: false}), {...SENDS, text: 'The preset is being saved.', stops: false});
    await close();
    assert.equal(await gone(700), 'still there');
    assert.deepEqual(await asked(), []);
    await say({...SENDS, text: ''}).catch(() => {});      // (the window may go before it is heard)
    assert.equal(await gone(6000), 'gone');
  });
});

test('a job with no stop of its own is finished first', async () => {
  await rig([1, 0], async ({say, close, asked, state, gone}) => {
    await say(await state({changed: true, unsaved: true, presetUnsaved: false, lookUnsaved: 'only'}), {...SENDS, stops: false});
    await close();
    const all = await until('both asked', async () => { const all = await asked().catch(() => [1, 2]); return all.length > 1 && all; });
    if (all[0].buttons) {
      assert.equal(all[0].buttons[1], 'Finish it and close');
      assert.match(all[1].message, /new look .* not saved/);
    }
    assert.equal(await gone(6000), 'gone');
  });
});

test('the question for each kind of change: what is on this PC only is lost, what the Floor has is not', () => {
  const lost = {pendingName: 'Typed', lookUnsaved: 'only'}, floor = /the Floor keeps/i;
  assert.equal(closing({presetUnsaved: false, metronomeUnsaved: false, pendingName: null}), null);
  assert.equal(closing({preset: null}), null);
  assert.match(closing({unsaved: true})[1], /does not lose them/);        // (never closed unasked)
  for (const each of [{presetUnsaved: true}, {metronomeUnsaved: true}]) {
    assert.match(closing(each)[1], /does not lose them: the Floor keeps/);
    assert.match(closing({...each, pendingName: 'Typed'})[1], /^Its new name is lost .* keep it\. The Floor keeps the other/);
    assert.match(closing({...each, ...lost})[1], /^Its new name and its new look are lost .* keep them\. The Floor keeps the other/);
  }
  const both = closing(lost).join(' ');
  assert.ok(/^The new name and the new look of this preset are not saved\. They are lost/.test(both) && !floor.test(both), both);
});

test('the question says what is lost and what is not', async () => {
  await rig([1], async ({say, close, asked, state, app, gone}) => {
    const said = async more => {
      await say(await state({changed: true, unsaved: true, presetUnsaved: false, metronomeUnsaved: false, pendingName: null, lookUnsaved: undefined, ...more}));
      const before = (await asked()).length;
      await close();
      const all = await until('asked', async () => { const now = await asked(); return now.length > before && now; });
      return all.at(-1).message + ' ' + all.at(-1).detail;
    };
    assert.match(await said({presetUnsaved: true}), /does not lose them/);
    const look = await said({lookUnsaved: 'only'}), both = await said({presetUnsaved: true, lookUnsaved: 'too'});
    assert.ok(/look .* not saved.* lost/.test(look) && !/Floor keeps/.test(look), look);
    assert.ok(/new look is lost/.test(both) && /Floor keeps the other changes/.test(both), both);
    assert.equal(await said({lookUnsaved: 'only', metronomeUnsaved: true}), both);
    assert.equal(await said({pendingName: 'Typed'}), 'The new name of this preset is not saved. It is lost when the editor closes. Save the preset to keep it.');
    await app.evaluate(({app: main}) => { main.openFolder = folder => { main.opened = folder; return ''; }; main.menu.getMenuItemById('logs').click(); });
    assert.equal(await app.evaluate(({app: main}) => main.opened === main.getPath('userData')), true);
    await app.evaluate(({app: main}) => { main.dialogs.showMessageBox = async () => ({response: 0}); });
    await close();
    assert.equal(await gone(6000), 'gone');
  });
});
