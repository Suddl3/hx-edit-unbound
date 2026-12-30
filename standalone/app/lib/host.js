'use strict';
// The host process: one JSON object per line each way (CONTRACT.md section 1).
const {spawn} = require('node:child_process');
const readline = require('node:readline');

const END_MS = 2000;          // how long the host may take to end once its input is closed
const MOST_MS = 200000;       // ... and at the longest, when it says that it needs more ("closing")
const LAST_MS = 300;          // for its last words, once it has ended

// command: [program, ...arguments]; onLine(object), onLog(text), onGone(text) once if it ends by itself
function startHost(command, {env, cwd, onLine, onLog, onGone, endMs = END_MS}) {
  const child = spawn(command[0], command.slice(1), {env, cwd, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true});
  let closing = false, over = false, last = null;
  const killIn = ms => { clearTimeout(last); last = setTimeout(() => child.kill(), ms); };
  const silent = new Promise(done => child.on('close', done));
  const gone = new Promise(done => {
    const end = why => {
      if (over) return;
      over = true;
      if (!closing) onGone(why);
      done();
    };
    child.on('error', error => end(error.message));
    child.on('exit', code => end('it ended (' + code + ')'));
  });
  child.stdin.on('error', () => {});                       // (the host has just gone: onGone says so)
  readline.createInterface({input: child.stdout}).on('line', line => {
    let message;
    try { message = JSON.parse(line); } catch (_) { onLog('not a message: ' + line.slice(0, 200)); return; }
    if (!message || typeof message !== 'object') return;
    if (closing && !over && message.type === 'closing' && message.seconds > 0) killIn(Math.min(message.seconds * 1000, MOST_MS));
    onLine(message);
  });
  readline.createInterface({input: child.stderr}).on('line', onLog);
  return {
    send(message) { if (!over && !closing) child.stdin.write(JSON.stringify(message) + '\n'); },
    close() {
      if (!closing && !over) {
        closing = true;
        child.stdin.end();
        killIn(endMs);
      }
      return gone.then(() => { clearTimeout(last); return Promise.race([silent, new Promise(done => setTimeout(done, LAST_MS))]); });
    },
  };
}

module.exports = {startHost};
