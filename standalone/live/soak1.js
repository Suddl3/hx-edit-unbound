'use strict';
// LIVE, for hours if wanted: a player's work over and over (blocks picked, knobs dragged, bypass, undo, snapshots, presets, Focus Mode),
// with the memory of every process, and at the end the proof that the window has not drifted from the Floor: a program started
// anew must show what this one showed. Edit buffer only.      node live/soak1.js APP OUT HOSTJSON MINUTES
const path = require('path'), fs = require('fs'), {execFileSync} = require('child_process');
const [APP, OUT, HOST, MINUTES] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js');
const command = JSON.parse(HOST), FAKE = command.includes('--fake');
if (FAKE) command[1] = path.join(__dirname, 'rows_host.py');
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
const began = Date.now(), minutes = () => (Date.now() - began) / 60000;
const say = text => console.log(minutes().toFixed(1).padStart(6) + '  ' + text);
const open = async () => {
  const run = await rig.open({_electron, APP, OUT, command, FAKE, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.begin();
  // 6 s between two loads: the Floor saves its settings up to 3 s after one, and the next load must not open its preset meanwhile
  let last = Date.now();
  const load = run.load;
  run.load = async number => {
    await run.w.waitForTimeout(Math.max(0, last + 6000 - Date.now()));
    await load(number);
    last = Date.now();
  };
  return run;
};
// Working sets in MB: Electron's own processes, and the host (a child of the first).
async function memory(run) {
  const {all, pid} = await run.app.evaluate(({app}) => ({all: app.getAppMetrics().map(m => [m.type, Math.round(m.memory.workingSetSize / 1024)]), pid: process.pid}));
  const told = execFileSync('powershell', ['-NoProfile', '-Command',
    `$p=Get-CimInstance Win32_Process; $k=@(${pid}); do {$n=@($p|?{$_.ParentProcessId -in $k -and $_.ProcessId -notin $k}|%{$_.ProcessId}); $k+=$n} while ($n); ($p|?{$_.ProcessId -in $k -and $_.Name -like 'python*'}|measure WorkingSetSize -Maximum).Maximum`]).toString().trim();
  return {window: all.reduce((sum, [, mb]) => sum + mb, 0), host: Math.round(Number(told) / 1048576)};
}
// A click by the mouse alone: Playwright's own keeps every element it clicked in the page. (Its record of the downloads grows all
// the same: whether the program does is live/memory1.js's to say.)
async function select(run, block) {
  const at = await run.w.evaluate(b => {
    const box = document.querySelector(`#board .tile[data-id="${b.id}"][data-dsp="${b.dsp}"]`).getBoundingClientRect();
    return [box.x + box.width / 2, box.y + box.height / 2];
  }, block);
  await run.w.mouse.click(...at);
  await run.until('the block is picked', run.w, b => state.selected && state.selected.id === b.id && state.selected.dsp === b.dsp && document.querySelector('#insp h4'), block);
}
const seen = run => run.w.evaluate(() => JSON.stringify(state.blocks.map(b => [b.dsp, b.path, b.position, b.model, b.enabled, b.values])) + JSON.stringify([state.snapshot, state.tempo, state.preset.number]));

(async () => {
  let run = await open(), failed = 0, rounds = 0, asked = 0, next = 0;
  const w = run.w, slow = [];
  while (minutes() < Number(MINUTES)) {
    try {
      await run.load(rounds % 4);
      const blocks = (await run.blocks()).filter(b => b.id.startsWith('block'));
      if (!blocks.length) { rounds++; continue; }              // (a preset without blocks)
      const before = await seen(run);
      for (const block of blocks.slice(0, 6)) {
        const t0 = Date.now();
        await select(run, block);
        slow.push(Date.now() - t0); asked++;
      }
      const block = blocks[rounds % blocks.length], id = {dsp: block.dsp, id: block.id};
      await select(run, block);
      for (let n = 0; n < 3; n++) {
        const was = await w.evaluate(b => state.blocks.find(x => x.dsp === b.dsp && x.id === b.id).enabled, id);
        await w.evaluate(([b, v]) => ask('set', {...b, key: '@enabled', value: v, phase: 'single'}), [id, !was]);
        await run.until('switched', w, ([b, v]) => state.blocks.find(x => x.dsp === b.dsp && x.id === b.id).enabled === v, [id, !was]);
        asked++;
      }
      while (await w.evaluate(() => state.undo)) { const at = await w.evaluate(() => state.undoAt); await run.undo(); await run.until('undone', w, a => state.undoAt !== a, at); asked++; }
      if (await seen(run) !== before) { failed++; say('FAIL after the undos the preset is not as it was'); }
      for (const n of [1, 2, 0]) { await run.press('Control+' + (n + 1)); await run.until('snapshot', w, k => state.snapshot === k, n); asked++; }
      rounds++;
    } catch (error) {
      failed++;
      say('FAIL ' + error.message.split('\n')[0].slice(0, 200));
      if (failed > 5) break;
      await run.tidy();
    }
    if (minutes() >= next) {
      const {window, host} = await memory(run), last = slow.splice(0).sort((a, b) => a - b);
      say(`${rounds} rounds, ${asked} requests; window ${window} MB, host ${host} MB; a block shown in ${last[last.length >> 1]} ms (slowest ${last.at(-1)})`);
      next = minutes() + Math.max(0.5, Number(MINUTES) / 20);
    }
  }
  await run.load(0);
  const blocks = (await run.blocks()).filter(b => b.id.startsWith('block'));
  await run.select(blocks[0]);
  await w.evaluate(b => ask('set', {dsp: b.dsp, id: b.id, key: '@enabled', value: !state.blocks.find(x => x.dsp === b.dsp && x.id === b.id).enabled, phase: 'single'}), blocks[0]);
  await run.until('changed', w, () => state.changed === true && state.undo);
  await w.waitForTimeout(2500);
  const last = await seen(run);
  await run.app.evaluate(({app}) => { app.answer = 0; });      // (closing asks first: yes)
  await run.app.close();
  run = await rig.open({_electron, APP, OUT, command, FAKE, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.launch();
  await run.until('the preset', run.w, () => state && state.preset && state.blocks.length);
  await run.w.waitForTimeout(1500);
  const again = await seen(run);
  if (!FAKE && again !== last) { failed++; say('FAIL a program started anew shows another preset than this one did'); fs.writeFileSync(path.join(OUT, 'drift.json'), last + '\n' + again); }
  else say('ok   a program started anew shows the same');
  await run.load(1); await run.load(0); await run.app.close();
  say(failed ? failed + ' FAILED' : 'all ok');
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message); process.exit(1); });
