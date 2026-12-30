// node quick_undo.js APP OUT HOSTJSON : a block deleted and undone after gaps of 0 to 300 ms; every one must come back. Edit buffer only.
'use strict';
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
  const w = run.w;
  const look = sel => w.evaluate(s => { const e = document.querySelector(s); return [e ? (e.value || e.innerText).replace(/\s+/g, ' ') : null, state.changed, state.undo, state.undoAt,
    document.getElementById('undo').disabled, document.activeElement.tagName + '.' + document.activeElement.className].join(' | '); }, sel);
  const watch = async (sel, ms) => { let last = '', t0 = Date.now(); while (Date.now() - t0 < ms) { const now = await look(sel); if (now !== last) console.log('   ' + (Date.now() - t0), last = now); await w.waitForTimeout(60); } };
  const chain = () => w.evaluate(() => JSON.stringify(state.blocks.filter(b => b.id.startsWith('block')).map(b => [b.dsp, b.lane || 0, b.position, b.model, b.enabled])) + ' | ' + [state.changed, state.undo, state.redo, state.undoAt, document.getElementById('undo').disabled].join(' '));
  const follow = async ms => { let last = '', t0 = Date.now(); while (Date.now() - t0 < ms) { const now = await chain(); if (now !== last) console.log('   ' + (Date.now() - t0), last = now); await w.waitForTimeout(30); } };
  const blocks = await run.blocks();
  const count = () => w.evaluate(() => state.blocks.filter(b => b.id.startsWith('block')).length);
  for (const wait of [0, 30, 60, 90, 120, 150, 180, 220, 300, 0, 45, 105]) {
    await run.select(blocks[2]);
    await w.keyboard.press('Delete');
    await w.waitForFunction(n => state.blocks.filter(b => b.id.startsWith('block')).length < n, blocks.length);
    await w.waitForTimeout(wait);
    const t0 = Date.now(), lit = await w.evaluate(() => !document.getElementById('undo').disabled + ' at ' + state.undoAt);
    await w.keyboard.press('Control+z');
    while (Date.now() - t0 < 5000 && await count() < blocks.length) await w.waitForTimeout(20);
    const back = await count() === blocks.length;
    console.log('gap', wait, 'lit', lit, back ? 'back after ' + (Date.now() - t0) : 'NOT BACK, clock ' + t0 % 1e6);
    if (!back) { await w.keyboard.press('Control+z'); await w.waitForTimeout(3000); console.log('   second Ctrl+Z:', await count()); }
    await w.waitForTimeout(400);
  }
  await run.end();
  process.exit(0);
})().catch(e => { console.log(String(e.message).slice(0, 400)); process.exit(1); });
