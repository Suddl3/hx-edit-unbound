'use strict';
// lib/supervise.js: the host is started again when it ends by itself; no timers and no processes of its own.
const test = require('node:test');
const assert = require('node:assert');
const {supervise} = require('../lib/supervise.js');

function rig() {
  const hosts = [], waits = [], seen = [];
  let now = 0;
  const host = supervise({
    start: onGone => { const h = {sent: [], closed: false, send: m => h.sent.push(m), close: async () => { h.closed = true; }, end: onGone}; hosts.push(h); return h; },
    later: (fn, ms) => { const w = {fn, ms, off: false}; waits.push(w); return () => { w.off = true; }; },
    now: () => now, onGone: why => seen.push(['gone', why]), onAgain: () => seen.push(['again']),
  });
  return {hosts, waits, seen, host, pass: ms => { now += ms; }};
}

test('a host that ends is started again, after a growing pause', () => {
  const r = rig();
  r.host.send(1);
  r.hosts[0].end('boom');
  assert.deepEqual(r.seen, [['gone', 'boom']]);
  r.host.send(2);                                                     // (nobody to take it)
  assert.deepEqual(r.hosts[0].sent, [1]);
  assert.equal(r.waits[0].ms, 1000);
  r.waits[0].fn();
  assert.equal(r.hosts.length, 2);
  assert.deepEqual(r.seen.at(-1), ['again']);
  r.host.send(3);
  assert.deepEqual(r.hosts[1].sent, [3]);
  for (const [i, ms] of [[1, 2000], [2, 5000], [3, 10000], [4, 10000]]) {
    r.hosts.at(-1).end('boom');
    assert.equal(r.waits[i].ms, ms);
    r.waits[i].fn();
  }
});

test('a host that lived long starts the pauses over', () => {
  const r = rig();
  r.hosts[0].end('a'); r.waits[0].fn();
  r.pass(60000);
  r.hosts[1].end('b');
  assert.equal(r.waits[1].ms, 1000);
});

test('closing stops the pause, and closes the host that is there', async () => {
  const r = rig();
  r.hosts[0].end('a');
  await r.host.close();
  assert.equal(r.waits[0].off, true);
  const s = rig();
  await s.host.close();
  assert.equal(s.hosts[0].closed, true);
});
