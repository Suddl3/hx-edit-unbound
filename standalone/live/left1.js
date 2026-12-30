'use strict';
// LIVE: a preset with changes that are not saved is known as such by a program that starts later: the mark, and the question before
// another preset is loaded. Edit buffer only, put back.      node live/left1.js APP OUT HOSTJSON
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = JSON.parse(HOST);
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
setTimeout(() => { console.log('out of time'); process.exit(1); }, 90000);
const settings = {_electron, APP, OUT, command, FAKE: false, STORE: false, STATE: path.join(OUT, 'fake-state.json')};
let failed = 0;
const check = (ok, what) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failed++; };
(async () => {
  let run = await rig.open(settings);
  await run.begin();
  check(!(await run.view()).mark, 'a stored preset has no mark');
  const at = run.start.number, block = (await run.blocks()).find(b => b.id.startsWith('block'));
  await run.w.evaluate(b => ask('set', {dsp: b.dsp, id: b.id, key: '@enabled', value: !b.enabled, phase: 'single'}), block);
  await run.until('the mark', run.w, () => !document.getElementById('edited').hidden);
  await run.w.waitForTimeout(1000);
  await run.app.evaluate(({app}) => { app.answer = 0; });      // (closing asks first: yes)
  await run.app.close();
  run = await rig.open(settings);
  await run.launch();
  await run.until('the preset', run.w, () => state && state.preset && state.blocks.length);
  const now = await run.view();
  check(now.mark, 'a program started later shows the mark');
  await run.drawer(0);
  await run.w.locator('#drawer .prow').nth(at ? 0 : 1).click();
  await run.until('the question or the preset', run.w, n => document.querySelector('.modal .guard') || state.preset.number !== n, at);
  check(await run.w.locator('.modal .guard').count() === 1, 'and asks before another preset is loaded');
  if (await run.w.locator('.modal .guard').count()) await run.answerGuard('drop');
  await run.until('the other preset', run.w, n => state.preset.number !== n, at);
  check(!(await run.view()).mark, 'the other preset has no mark');
  await run.load(at);
  await run.app.close();
  console.log(failed ? failed + ' FAILED' : 'all ok');
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message.split('\n')[0]); process.exit(1); });
