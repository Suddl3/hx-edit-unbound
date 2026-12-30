'use strict';
// Keeps a host running: one that ends by itself is started again after a pause, so what was wrong is put right by itself.
const PAUSES = [1000, 2000, 5000, 10000], LONG = 30000;   // ms; a host that lived this long starts the pauses over

// start(onGone) -> {send, close}; later(fn, ms) -> cancel(); onGone(why); onAgain() after a new host is there
function supervise({start, later, now = Date.now, onGone, onAgain}) {
  let host = null, cancel = null, tries = 0, since = 0, closed = false;
  const begin = () => {
    since = now();
    host = start(why => {
      host = null;
      if (closed) return;
      if (now() - since >= LONG) tries = 0;
      onGone(why);
      cancel = later(() => { cancel = null; begin(); onAgain(); }, PAUSES[Math.min(tries++, PAUSES.length - 1)]);
    });
  };
  begin();
  return {
    send(message) { if (host) host.send(message); },
    close() {
      closed = true;
      if (cancel) cancel();
      return host ? host.close() : Promise.resolve();
    },
  };
}

module.exports = {supervise};
