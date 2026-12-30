'use strict';
// Ends the process of the page whose address ends so, as a crash does, and waits until the window has been told ("render-process-gone").
// Not forcefullyCrashRenderer(): on Linux that only asks the process to crash. Until the system has written down the memory of it, which takes
// seconds on a busy PC, it still counts as there, and a second crash asked for meanwhile is the same one.
const crash = (app, address) => app.evaluate(({webContents}, end) => {
  const contents = webContents.getAllWebContents().find(c => c.getURL().endsWith(end)), pid = contents.getOSProcessId();
  if (!pid) throw new Error('no process: ' + end);       // (0 would end the test itself)
  const gone = new Promise(done => contents.once('render-process-gone', (_event, details) => done(details.reason)));
  process.kill(pid, 'SIGKILL');
  return gone;
}, address);

module.exports = {crash};
