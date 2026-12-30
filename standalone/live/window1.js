'use strict';
// The window comes back where it was, at the size it had, maximized or not, and is dark. On the made-up Floor or a real one; edits nothing.
// It opens the window on the screen for some seconds.      node live/window1.js APP OUT HOSTJSON
process.env.HXU_VISIBLE = '1';
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = JSON.parse(HOST), FAKE = command.includes('--fake');
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
let failed = 0;
const check = (ok, what) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failed++; };
const nap = ms => new Promise(done => setTimeout(done, ms));
const start = async () => { const run = await rig.open({_electron, APP, OUT, command, FAKE, STORE: false, STATE: path.join(OUT, 's.json')}); await run.launch(); return run; };
const seen = run => run.app.evaluate(({BaseWindow, nativeTheme}) => {
  const window = BaseWindow.getAllWindows()[0];
  return {bounds: window.getNormalBounds(), maximized: window.isMaximized(), dark: nativeTheme.shouldUseDarkColors, title: window.getTitle()};
});
(async () => {
  const wanted = {x: 137, y: 91, width: 1311, height: 843};
  let run = await start();
  check((await seen(run)).dark, 'dark: ' + (await seen(run)).title);
  await run.app.evaluate(({BaseWindow}, b) => { const w = BaseWindow.getAllWindows()[0]; w.unmaximize(); w.setBounds(b); }, wanted);
  await nap(800);
  const set = (await seen(run)).bounds;
  await run.app.close();
  run = await start();
  const again = await seen(run);
  check(JSON.stringify(again.bounds) === JSON.stringify(set) && Math.abs(set.width - wanted.width) < 3, `the same place and size: ${JSON.stringify(again.bounds)}`);
  await run.app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].maximize());
  await nap(800);
  const was = (await seen(run)).maximized;
  await run.app.close();
  run = await start();
  const last = await seen(run);
  if (was) check(last.maximized && JSON.stringify(last.bounds) === JSON.stringify(set), 'maximized again, with the old size behind it');
  else console.log('left out: a window off the screen cannot be maximized');
  await run.app.close();
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message.split('\n')[0]); process.exit(1); });
