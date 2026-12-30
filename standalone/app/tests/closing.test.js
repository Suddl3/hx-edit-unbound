'use strict';
// The window closed while the host still tells things (a preview that is put back, for one): the program ends all the same.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');

test('what the host says after the window is closed does not keep the program', async () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-closing-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LAST: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  const child = app.process();
  let errors = '';
  child.stderr.on('data', data => { errors += data; });
  try {
    await app.evaluate(async ({BaseWindow}) => {
      while (!BaseWindow.getAllWindows().length) await new Promise(done => setTimeout(done, 20));
    });
    for (const end = Date.now() + 9000; ;) {
      const page = app.windows().find(p => p.url().endsWith('/workbench.html'));
      if (page && await page.evaluate(() => typeof state !== 'undefined' && !!(state && state.preset))) break;
      assert.ok(Date.now() < end, 'no preset on the page');
      await new Promise(done => setTimeout(done, 40));
    }
    // (noted, not shown: Electron's own box for it would stand on the desktop)
    await app.evaluate(() => { process.on('uncaughtException', error => process.stderr.write('UNCAUGHT ' + error.message + '\n')); });
    const gone = new Promise(done => child.once('exit', () => done('gone')));
    await app.evaluate(({BaseWindow}) => { BaseWindow.getAllWindows()[0].close(); }).catch(() => {});
    assert.equal(await Promise.race([gone, new Promise(done => setTimeout(done, 6000, 'still there'))]), 'gone');
    assert.deepEqual(errors.match(/UNCAUGHT .*/g), null);
  } finally {
    if (child.exitCode === null) child.kill();
    try { fs.rmSync(folder, {recursive: true, force: true}); } catch (_) { /* (held a moment longer) */ }
  }
});
