// node rows1.js APPFOLDER OUTFOLDER HOSTJSON [--store] [--real] [--only=S1-05,S2-09] : the open rows of PARITY.md (stages 1 to 3) in the
// whole window, by clicks, drags and keys. HOSTJSON with --fake runs on a made-up Floor (rows_host.py takes main.py's place);
// without it on the real one. Without --store nothing is written to the Floor's storage. Refuses a preset with changes and ends
// on the preset it began with. --real (with --fake, and HX_EDIT_NAM_TRAIN_PYTHON): the programs the editor starts are the real ones.
// One line per row: ok, FAIL, or "not covered" with what was left out and why.
'use strict';
const path = require('path'), fs = require('fs');
const argv = process.argv.slice(2);
const [APP, OUT, HOST] = argv.filter(a => !a.startsWith('--'));
const STORE = argv.includes('--store');
const ONLY = (argv.find(a => a.startsWith('--only=')) || '').slice(7).split(',').filter(Boolean);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rows = require('./rows1_checks.js');

const command = JSON.parse(HOST);
const FAKE = command.includes('--fake');
const REAL = FAKE && argv.includes('--real');
if (FAKE) command[1] = path.join(__dirname, 'rows_host.py');
if (REAL) command.push('--real');
// The data folder and the NAM library are the check's own, never the player's: inside OUTFOLDER, or nothing runs.
for (const [flag, name] of [['--data', 'data'], ['--library', 'library']]) {
  if (!command.includes(flag)) command.push(flag, path.join(OUT, name));
  const given = path.relative(path.resolve(OUT), path.resolve(command[command.indexOf(flag) + 1]));
  if (!given || given.startsWith('..') || path.isAbsolute(given)) { console.error(flag + ' must be a folder inside OUTFOLDER'); process.exit(2); }
}
fs.mkdirSync(OUT, {recursive: true});
rows.seed(OUT, path.resolve(command[command.indexOf('--data') + 1]));
const STATE = path.join(OUT, 'fake-state.json');
fs.rmSync(STATE, {force: true});

// Limits, so nothing hangs: a step 10 s, the whole run 2 min (what is not reached is said; --only= takes those).
const SLOW = FAKE || !STORE ? 1 : 5;              // (the 1024 presets of a real Floor are read before each write to its store: 24 s)
const STEP = 10000, RUN = SLOW * 120000, began = Date.now();
const limited = (promise, what, ms = STEP) => {
  let timer;
  return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(Error(`${what} took over ${ms / 1000} s`)), ms); })])
    .finally(() => clearTimeout(timer));
};

(async () => {
  const run = await rows.open({_electron, APP, OUT, command, FAKE, STORE, REAL, STATE});
  let bad = 0;
  setTimeout(() => {
    console.log('FAIL the run took over 2 min: stopped. Look at the Floor: it may not be on the first preset, or not as stored.');
    if (run.app) run.app.process().kill();
    process.exit(1);
  }, RUN);
  try {
    await limited(run.begin(), 'the start', 30000);
    for (const [id, title, check, most = 60000] of rows.ROWS) {
      if (ONLY.length && !ONLY.includes(id)) continue;
      if (Date.now() - began > RUN - 25000) { console.log(`not covered ${id} ${title} | not run: out of time, give --only=${id}`); continue; }
      const from = Date.now(), seen = {done: [], left: [], failed: []};
      const part = async (name, f, ms = STEP) => {          // (ms: for a step that reads all the stored presets)
        const step = f();
        try { await limited(step, 'the step', ms > STEP ? SLOW * ms : ms); seen.done.push(name); }
        catch (e) {
          // (a step that ran out of time is stopped: its next wait or key throws; then it is waited for)
          run.stop = true; await limited(step.catch(() => {}), 'stopping', 9000).catch(() => {}); run.stop = false;
          if (e.left) seen.left.push(`${name}: ${e.message}`);
          else { if (process.env.HXU_ROWS_VERBOSE) console.log(String(e.message).slice(0, 700)); seen.failed.push(`${name}: ${String(e.message).split("\n")[0].slice(0, 700)}`); await limited(run.tidy(), 'closing what was open').catch(() => {}); }
        }
      };
      const row = check(run, part);
      try { await limited(row, 'the row', SLOW * most); }
      catch (e) {                                            // (a row over its time is stopped, not left clicking)
        seen.failed.push(String(e.message).split('\n')[0].slice(0, 220));
        run.over = true;
        await limited(row.catch(() => {}), 'stopping', 15000).catch(() => {});
        run.over = false;
      }
      try { await limited(run.home(), 'going back'); }
      catch (e) { seen.failed.push('back to the first preset: ' + String(e.message).split('\n')[0].slice(0, 200)); }
      const word = seen.failed.length ? 'FAIL       ' : seen.left.length ? 'not covered' : 'ok         ';
      if (seen.failed.length) bad++;
      console.log(`${word} ${id} ${title} (${((Date.now() - from) / 1000).toFixed(1)} s)` +
                  (seen.failed.length ? ' | FAILED ' + seen.failed.join(' ; ') : '') +
                  (seen.left.length ? ' | left out ' + seen.left.join(' ; ') : ''));
      if (process.env.HXU_ROWS_VERBOSE) console.log('    checked: ' + seen.done.join(', '));
    }
    // What a row sent to the Floor and did not take off again (it failed, or ran out of time) is taken off here.
    if (rows.sweep) {
      try { await limited(rows.sweep(run), 'taking the check\'s captures off the Floor', SLOW * 60000); }
      catch (e) {
        bad++;
        console.log(`FAIL STILL ON THE FLOOR, take off by hand: ${[...run.sent].map(([name, n]) => `"${name}" at number ${n}`).join(', ')} | ${String(e.message).split('\n')[0].slice(0, 200)}`);
      }
    }
    await limited(run.end(), 'the end', 15000);
  } catch (e) {
    bad++;
    console.log('FAIL', String(e.message).split('\n')[0].slice(0, 300));
  } finally {
    await run.close();
    console.log(bad ? bad + ' FAILED' : 'no failures');
    process.exit(bad ? 1 : 0);
  }
})().catch(e => { console.error(String(e).slice(0, 500)); process.exit(2); });
