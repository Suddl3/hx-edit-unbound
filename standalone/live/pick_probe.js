// node pick_probe.js APP OUT HOSTJSON : how long after a click on a block its values are on the page, one by one and in quick order.
'use strict';
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = JSON.parse(HOST), FAKE = command.includes('--fake');
if (FAKE) command[1] = path.join(__dirname, 'rows_host.py');
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
setTimeout(() => { console.log('out of time'); process.exit(1); }, 90000);
(async () => {
  const run = await rig.open({_electron, APP, OUT, command, FAKE, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.begin();
  const w = run.w;
  const look = sel => w.evaluate(s => { const e = document.querySelector(s); return [e ? (e.value || e.innerText).replace(/\s+/g, ' ') : null, state.changed, state.undo, state.undoAt,
    document.getElementById('undo').disabled, document.activeElement.tagName + '.' + document.activeElement.className].join(' | '); }, sel);
  const watch = async (sel, ms) => { let last = '', t0 = Date.now(); while (Date.now() - t0 < ms) { const now = await look(sel); if (now !== last) console.log('   ' + (Date.now() - t0), last = now); await w.waitForTimeout(60); } };
  const had = () => w.evaluate(() => [state.selected && state.selected.id, Object.keys(state.values || {}).length]);
  const tiles = (await run.blocks()).map(b => b.id);
  const click = id => w.locator(`#board .tile[data-id="${id}"]`).first().click();
  const values = async id => { const t0 = Date.now(); while (Date.now() - t0 < 4000) { const [s, n] = await had(); if (s === id && n) return Date.now() - t0; await w.waitForTimeout(10); } return 'never'; };
  console.log('tiles', tiles.join(' '));
  for (const id of tiles) { await click(id); console.log('one by one', id, await values(id)); await w.waitForTimeout(700); }
  for (const id of tiles) await click(id);
  console.log('after all quickly', await values(tiles[tiles.length - 1]));
  await run.end();
  process.exit(0);
})().catch(e => { console.log(String(e.message).slice(0, 400)); process.exit(1); });
