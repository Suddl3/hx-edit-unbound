"""(The Mac half of test_platform_seams.py.) Mac phase 1, slice 3: the export observer and automatic slot discovery are shared; what they need of the platform
comes from native_win.js (Windows: entry-point offsets, variant layouts, a posted window message) or native_mac.js
(macOS: the main dispatch queue). Windows behaviour is unchanged: same offsets, same hook `self` (ecx)."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

SRC = Path(__file__).resolve().parents[1] / 'src'
NODE = shutil.which('node')
SHARED = {name: (SRC / name).read_text(encoding='utf-8')
          for name in ('native_export_observer.js', 'automatic_slot_discovery.js', 'library_slot_state.js')}


def node(source):
    run = subprocess.run([NODE], input=source, capture_output=True, text=True, encoding='utf-8', timeout=30)
    if run.returncode:
        raise AssertionError(run.stdout + run.stderr)
    return json.loads(run.stdout.strip().splitlines()[-1])


class MacWakerExists(unittest.TestCase):
    def test_macos_hands_in_its_own_waker(self):
        self.assertIn('function createSlotDiscoveryWakerMac()', (SRC / 'native_mac.js').read_text(encoding='utf-8'))


@unittest.skipUnless(NODE, 'Node is required to replay the discovery')
class MacWaker(unittest.TestCase):
    def test_the_check_runs_on_the_main_queue_with_one_block_queued_at_most(self):
        mac = (SRC / 'native_mac.js').read_text(encoding='utf-8').replace('const macSymbols = createMacSymbols();', '')
        out = node(mac + '\n' + SHARED['automatic_slot_discovery.js'] + r'''
const assert = require('node:assert/strict');
let now = 0, timer = null, snapshots = 0, ready = true;
const queued = [];
Date.now = () => now;
globalThis.NULL = {null: true};
globalThis.Module = {getGlobalExportByName: name => ({name})};
globalThis.NativeFunction = function (at, result, args) {
  assert.equal(at.name, 'dispatch_async_f'); assert.deepEqual(args, ['pointer', 'pointer', 'pointer']);
  return (queue, context, work) => { assert.equal(queue.name, '_dispatch_main_q'); queued.push(work); };
};
globalThis.NativeCallback = function (fn, result, args) { assert.deepEqual([result, args], ['void', ['pointer']]); return fn; };
globalThis.setInterval = callback => (timer = callback, 1); globalThis.clearInterval = () => { timer = null; };
globalThis.recv = () => {}; globalThis.send = () => {};
const view = {libraryReady: () => ready, setDiscoveryStatus: () => {},
  discoverySnapshot: () => { snapshots++; return {device: 0x210001, identity: 'x', signature: '[]', slots: [], revision: 0}; },
  exportDiscoverySlot: () => assert.fail('an empty library exports nothing')};
const discovery = installAutomaticSlotDiscovery(view, {available: () => true, revision: () => 0},
  {waker: createSlotDiscoveryWakerMac(), recallOnConnect: false});
discovery.host({generation: 0, ready: true, present: true});
const steps = {};
discovery.requestVerification(); timer();
steps.afterRequest = queued.length;
now += 1500; timer(); timer();                       // unanswered: asked again, but the waiting block is the same wake
steps.stillOne = queued.length;
queued.shift()(NULL);
steps.snapshots = snapshots;
ready = false; discovery.requestVerification(); now += 1500; timer();
queued.shift()(NULL);
steps.notReady = snapshots;                          // the library view is not up: nothing read
ready = true; discovery.close();
steps.closedPosts = (timer === null);
console.log(JSON.stringify(steps));
''')
        self.assertEqual(out, {'afterRequest': 1, 'stillOne': 1, 'snapshots': 1, 'notReady': 1, 'closedPosts': True})



if __name__ == '__main__':
    unittest.main()
