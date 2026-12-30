'use strict';
// A host for shell.test.js: a preset with changes, and what the test asks it to do. argv: the log file.
const fs = require('node:fs');
const readline = require('node:readline');

const say = line => process.stdout.write(JSON.stringify(line) + '\n');
const state = {blocks: [], selected: null, values: {}, captures: [], preset: {setlist: 0, number: 0, name: 'Made/Up'}, presets: null,
               setlists: {names: ['Set'], shown: 0}, snapshots: [], snapshotColors: [], snapshot: 0, undo: null, changed: true, unsaved: true};
say({type: 'guide', path: 'C:/made-up.pdf'});
let end = null;                                                       // {seconds, ms}: at the end it asks for so long, and takes so long
fs.appendFileSync(process.argv[2], JSON.stringify({started: process.pid}) + '\n');
readline.createInterface({input: process.stdin}).on('line', text => {
  fs.appendFileSync(process.argv[2], text + '\n');
  const line = JSON.parse(text);
  if (line.type === 'ready') say({type: 'post', page: line.page, message: {type: 'state', state}});
  else if (line.name === 'die') process.exit(1);
  else if (line.name === 'question') say({type: 'ask', id: 'q1', title: 'T', text: 'Really?', detail: 'D', buttons: ['Yes', 'Cancel'], cancel: 1});
  else if (line.name === 'wants') say({type: 'choose', kind: line.value});
  else if (line.name === 'answers') { for (const each of line.value) say(each); }
  else if (line.name === 'ends') end = line.value;
  else if (line.name === 'sick') say({type: 'problem', text: line.value});
}).on('close', () => {
  if (!end) return;
  if (end.seconds) say({type: 'closing', seconds: end.seconds});
  setTimeout(() => { process.stderr.write('its last words\n'); }, end.ms);
});
