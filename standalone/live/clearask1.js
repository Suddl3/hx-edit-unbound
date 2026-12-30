'use strict';
// LIVE, clears nothing: what the window says before an IR slot is emptied, first while the stored presets are being read, then when they
// are. Its Clear button is taken off the question at once, and only Keep is pressed.      node live/clearask1.js APP OUT HOSTJSON
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = [...JSON.parse(HOST), '--data', path.join(OUT, 'data')];
fs.mkdirSync(OUT, {recursive: true});
let failed = 0;
const ok = (what, true_) => { if (!true_) failed++; console.log((true_ ? 'ok   ' : 'FAIL ') + what); };

(async () => {
  const run = await rig.open({_electron, APP, OUT, command, FAKE: false, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.launch();
  const w = run.w;
  await run.until('the presets are being read', w, () => usageRead && usageRead.state === 'reading' && usageRead.done > 0);
  await w.evaluate(() => { libTab = 'slots'; setView('open', 'library'); });
  await w.locator('.fs .rows .r:not(.h)').first().waitFor();
  const irs = await w.evaluate(() => JSON.stringify(state.irs));
  const question = async slot => {
    await w.evaluate(n => { askClear(slotFacts().rows.filter(r => r.slot === n)); document.querySelector('.ask3 .btn.danger').onclick = null; }, slot);
    const words = await w.locator('.ask3').innerText(), off = await w.locator('.ask3 .btn.danger').isDisabled();
    await w.locator('.ask3 .btn').first().click();          // (Keep)
    return {words, off, gone: await w.locator('.ask3').count() === 0};
  };
  const any = await w.evaluate(() => slotFacts().rows.find(r => r.kind === 'ir' && !r.here).slot);
  const early = await question(any);
  ok('while they are read it says so, and Clear is off', /not known yet: \d+ of 1024/.test(early.words) && early.off && early.gone);
  const end = Date.now() + 200000;
  while (Date.now() < end && !await w.evaluate(() => usageRead.state === 'read')) await w.waitForTimeout(500);
  ok('every stored preset is read', await w.evaluate(() => usageRead.state === 'read' && !usageRead.unread.length));
  const pick = await w.evaluate(() => {
    const rows = slotFacts().rows.filter(r => !r.here), used = rows.find(r => r.users.length), free = rows.find(r => r.kind === 'ir' && !r.users.length);
    return {used: used && {slot: used.slot, count: used.users.length, first: used.users[0].name}, free: free && free.slot};
  });
  const used = await question(pick.used.slot);
  ok(`a slot that ${pick.used.count} presets use: they are named`, used.words.includes(pick.used.first) && /play(s)? nothing/.test(used.words) && used.gone);
  const free = await question(pick.free);
  ok('a slot that none uses: it says none stored on the Floor does', /No preset stored on the Floor uses it/.test(free.words) && !free.off && free.gone);
  ok('the IRs are the same', await w.evaluate(() => JSON.stringify(state.irs)) === irs);
  await run.app.evaluate(({app}) => { app.answer = 0; });
  await run.app.close();
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message.split('\n')[0]); process.exit(1); });
