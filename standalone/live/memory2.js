'use strict';
// The memory of the Workbench over many edits, without Playwright (whose records grow by themselves): blocks picked, bypass, undo,
// snapshots, a preset now and then. Edit buffer only; at the end the first preset is loaded again.
//     node live/memory2.js APP OUT HOSTJSON SECONDS      (a tenth of the time per line, garbage collected before each)
const path = require('path'), fs = require('fs'), {spawn, execFileSync} = require('child_process');
const [APP, OUT, HOST, SECONDS] = process.argv.slice(2), PORT = 9378;
const command = JSON.parse(HOST);
command.push('--data', path.join(OUT, 'data'));
fs.mkdirSync(OUT, {recursive: true});
const env = {...process.env, HXU_OFFSCREEN: '1', HXU_HOST: JSON.stringify(command)};
delete env.ELECTRON_RUN_AS_NODE;
const child = spawn(path.join(APP, 'node_modules/electron/dist/electron.exe'),
  [APP, '--user-data-dir=' + path.join(OUT, 'profile'), '--remote-debugging-port=' + PORT], {cwd: APP, env, stdio: 'ignore'});
// Private MB of each of Electron's processes, by when they started.
const processes = () => execFileSync('powershell', ['-NoProfile', '-Command',
  `(Get-CimInstance Win32_Process | ?{$_.Name -eq 'electron.exe' -and ($_.ProcessId -eq ${child.pid} -or $_.ParentProcessId -eq ${child.pid})} | sort CreationDate,ProcessId | %{[int]($_.PrivatePageCount/1MB)}) -join ' '`]).toString().trim();
const nap = ms => new Promise(done => setTimeout(done, ms));

async function page() {
  for (let n = 0; n < 60; n++) {
    await nap(300);
    try {
      const found = (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find(x => x.url.endsWith('/workbench.html'));
      if (found) return found.webSocketDebuggerUrl;
    } catch (_) { /* not up yet */ }
  }
  throw Error('no page');
}

(async () => {
  const link = new WebSocket(await page()), wait = new Map();
  await new Promise(done => { link.onopen = done; });
  let number = 0;
  link.onmessage = event => { const m = JSON.parse(event.data); if (wait.has(m.id)) { wait.get(m.id)(m.result); wait.delete(m.id); } };
  const send = (method, params = {}) => new Promise(done => { wait.set(++number, done); link.send(JSON.stringify({id: number, method, params})); });
  const ev = async text => (await send('Runtime.evaluate', {expression: text, returnByValue: true})).result?.value;
  const until = async text => { for (let n = 0; n < 80; n++) { if (await ev(text)) return; await nap(50); } throw Error('not seen: ' + text); };
  const told = async (edits, seconds) => {
    await send('HeapProfiler.collectGarbage');
    const heap = await send('Runtime.getHeapUsage'), dom = await send('Memory.getDOMCounters');
    console.log(`${String(Math.round(seconds)).padStart(4)} s ${String(edits).padStart(5)} edits  heap ${(heap.usedSize / 1048576).toFixed(1)} MB, elements ${dom.nodes}, listeners ${dom.jsEventListeners}; processes ${processes()} MB`);
  };
  await until('!!(state && state.preset && state.blocks.length)');
  await nap(1500);
  const began = Date.now(), seconds = () => (Date.now() - began) / 1000;
  let edits = 0, next = 0;
  for (let round = 0; seconds() < +SECONDS; round++) {
    if (seconds() >= next) { await told(edits, seconds()); next += +SECONDS / 10; }
    const count = await ev(`document.querySelectorAll('#board .tile[data-id^="block"]').length`);
    for (let n = 0; n < Math.min(6, count); n++) {
      await ev(`document.querySelectorAll('#board .tile[data-id^="block"]')[${n}].click()`);
      await until('!!(state.selected && document.querySelector("#insp h4"))');
      edits++;
    }
    const before = await ev('state.undoAt');
    await ev(`(b => ask('set', {dsp: b.dsp, id: b.id, key: '@enabled', value: !b.enabled, phase: 'single'}))(state.blocks.find(b => b.id.startsWith('block')))`);
    await until(`state.undo && state.undoAt !== ${JSON.stringify(before)} && !document.getElementById('undo').disabled`);
    await ev(`document.getElementById('undo').click()`);
    await until(`state.undoAt === ${JSON.stringify(before)}`);
    for (const snapshot of [1, 0]) { await ev(`ask('snapshot', ${snapshot})`); await until(`state.snapshot === ${snapshot}`); }
    edits += 4;
    if (round % 10 === 9) { const to = round % 4; await ev(`ask('preset', {setlist: 0, number: ${to}})`); await until(`state.preset.number === ${to} && !state.undo && state.blocks.length`); }
  }
  await told(edits, seconds());
  await ev(`ask('preset', {setlist: 0, number: 0})`);
  await nap(1500);
  child.kill();
  process.exit(0);
})().catch(error => { console.log('FAIL ' + error.message); child.kill(); process.exit(1); });
