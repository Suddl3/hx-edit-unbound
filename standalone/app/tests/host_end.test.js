'use strict';
// lib/host.js at the end of a host: one that needs longer and says so gets it, one that hangs is killed. lib/logfile.js.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {startHost} = require('../lib/host.js');
const {logFile} = require('../lib/logfile.js');

// A host that at its end says this line and is there for so long.
const ending = async (says, ms, endMs = 400) => {
  const code = `process.stdin.resume(); console.log('{"type":"up"}');
    process.stdin.on('end', () => { ${says ? `console.log(${JSON.stringify(JSON.stringify(says))});` : ''} setTimeout(() => { console.error('last'); process.exit(0); }, ${ms}); });`;
  const lines = [], logged = [], gone = [];
  let up;
  const there = new Promise(done => { up = done; });
  const host = startHost([process.execPath, '-e', code], {env: process.env, onLine: line => { lines.push(line); up(); }, onLog: text => logged.push(text), onGone: why => gone.push(why), endMs});
  await there;
  const from = Date.now();
  await Promise.all([host.close(), host.close()]);
  return {took: Date.now() - from, whole: logged.includes('last'), lines, gone};
};

test('a host that says it needs longer is waited for, and its last words are heard', async () => {
  const {whole, lines, gone} = await ending({type: 'closing', seconds: 20}, 2600);
  assert.ok(whole);
  assert.deepEqual([lines.at(-1).type, gone], ['closing', []]);
});

test('a host that hangs is killed, one that said so too', async () => {
  const quiet = await ending(null, 60000), said = await ending({type: 'closing', seconds: 1}, 60000);
  assert.ok(!quiet.whole && quiet.took < 1500, String(quiet.took));
  assert.ok(!said.whole && said.took >= 900 && said.took < 3000, String(said.took));
});

test('the log is limited: a full one becomes the older copy, of which there is one', () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-log-')), at = name => path.join(folder, 'in', name);
  try {
    const log = logFile(() => path.join(folder, 'in'), 200);
    for (let n = 0; n < 40; n++) log.write('line ' + n);
    assert.deepEqual(fs.readdirSync(path.join(folder, 'in')).sort(), ['editor.log', 'editor.old.log']);
    for (const name of ['editor.log', 'editor.old.log']) assert.ok(fs.statSync(at(name)).size <= 200);
    assert.match(fs.readFileSync(at('editor.log'), 'utf8'), /^\d{4}-\d\d-\d\dT\S+Z line \d+\n[^]*line 39\n$/);
    logFile(() => path.join(folder, 'in'), 200).write('the next start');       // (goes on in the same file)
    assert.match(fs.readFileSync(at('editor.log'), 'utf8') + fs.readFileSync(at('editor.old.log'), 'utf8'), /line 39\n[^]*/);
    logFile(() => { throw new Error('no folder'); }).write('nothing happens');
  } finally { fs.rmSync(folder, {recursive: true, force: true}); }
});
