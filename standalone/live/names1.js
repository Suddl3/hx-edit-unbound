'use strict';
// LIVE, on the real Floor (HX Edit and other editors closed): the pages show the names the Floor's Model Names setting says. The
// setting is changed through the Floor settings page's own request, seen in the pages, and put back.
//   node live/names1.js APP OUT HOSTJSON        (as rows1.js)
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = JSON.parse(HOST), FAKE = command.includes('--fake');
if (FAKE) command[1] = path.join(__dirname, 'rows_host.py');
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
setTimeout(() => { console.log('out of time'); process.exit(1); }, 110000);
(async () => {
  const run = await rig.open({_electron, APP, OUT, command, FAKE, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.begin();
  let failed = 0;
  const check = (ok, what) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failed++; };
  try {
    const w = run.w, row = () => w.evaluate(() => options.floorSettings.categories.flatMap(c => c.pages.flatMap(p => p.rows)).find(r => r.name === 'Model Names'));
    const names = () => w.evaluate(() => state.blocks.filter(b => b.id.startsWith('block')).map(b => catalog.models[b.model].name).join(', '));
    await w.waitForFunction(() => options.namesFromFloor === true, undefined, {timeout: 8000});
    const was = await row(), before = await names();
    check(true, `the Floor says ${was.at}; the chain reads ${before}`);
    const put = async to => {
      const at = (await row()).at, t0 = Date.now();
      await w.evaluate(v => ask('floorSetting', v), {id: was.id, to, from: at});
      await w.waitForFunction(real => options.realNames === real, to === 1, {timeout: 8000});
      return Date.now() - t0;
    };
    try {
      const ms = await put(was.at ? 0 : 1);
      await w.waitForFunction(b => state.blocks.filter(x => x.id.startsWith('block')).map(x => catalog.models[x.model].name).join(', ') !== b, before, {timeout: 8000});
      check(true, `changed (${ms} ms): ${await names()}`);
    } finally {
      if ((await row()).at !== was.at) await put(was.at);
      await w.waitForFunction(b => state.blocks.filter(x => x.id.startsWith('block')).map(x => catalog.models[x.model].name).join(', ') === b, before, {timeout: 8000});
      check((await row()).at === was.at, 'put back, and the names with it');
    }
  } catch (error) { check(false, error.message.split('\n')[0]); }
  await run.end();
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message); process.exit(1); });
