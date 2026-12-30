'use strict';
// LIVE, reads only: the names and pictures of gear in the chain and in Focus Mode beside what the Floor says it has (S3-13, X-12).
// OUT/data/editor/HX Edit NAM/art holds the art packs, a copy.      node live/gear1.js APP OUT HOSTJSON        (as rows1.js)
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = JSON.parse(HOST), FAKE = command.includes('--fake');
if (FAKE) command[1] = path.join(__dirname, 'rows_host.py');
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
setTimeout(() => { console.log('out of time'); process.exit(1); }, 110000);
const pictures = page => page.evaluate(() => [...document.images].filter(i => i.offsetParent && i.currentSrc && !i.currentSrc.startsWith('data:'))
  .map(i => [i.currentSrc.replace(/^https:\/\//, '').replace('.focus.example', ''), i.naturalWidth, Math.round(i.getBoundingClientRect().width)].join(' ')));
(async () => {
  const run = await rig.open({_electron, APP, OUT, command, FAKE, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.begin();
  try {
    const w = run.w;
    const from = Date.now() / 1000 - 30;
    await w.waitForFunction(t => floorNow && ((floorNow.connection || {}).last || {}).at > t && !floorNow.within, from, {timeout: 60000})
      .catch(async () => console.log('no fresh answer', await w.evaluate(() => JSON.stringify([floorNow.connection, floorNow.within, floorNow.said]))));
    await w.waitForTimeout(1500);
    console.log('floor', await w.evaluate(() => JSON.stringify({firmware: floorNow.connection.firmware, follow: floorNow.follow, floor: floorNow.floor, here: floorNow.art, real: options.realNames, from: options.namesFromFloor})));
    console.log('names', await w.evaluate(() => state.blocks.filter(b => b.id.startsWith('block')).map(b => catalog.models[b.model].name).join(', ')));
    console.log('chain', JSON.stringify(await pictures(w), null, 1));
    await w.screenshot({path: path.join(OUT, 'chain.png')});
    await run.menu('focus');
    const focus = await run.page('focus_view.html');
    await focus.waitForTimeout(3000);
    console.log('focus', JSON.stringify(await pictures(focus), null, 1));
    await focus.screenshot({path: path.join(OUT, 'focus.png')});
    await run.menu('workbench');
  } catch (error) { console.log('FAIL ' + error.message.split('\n')[0]); }
  await run.end();
  process.exit(0);
})().catch(error => { console.log('FAIL ' + error.message); process.exit(1); });
