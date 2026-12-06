"""Mac phase 1, slice 3: the export observer and automatic slot discovery are shared; what they need of the platform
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


class SharedFilesNamePlatformRoles(unittest.TestCase):
    def test_no_register_address_or_window_system_in_the_shared_files(self):
        for name, source in SHARED.items():
            for forbidden in ('this.context', 'Process.', 'Interceptor.', 'NativeFunction(', 'NativeCallback(',
                              'user32', 'stdcall', 'thiscall', 'base.add(', 'ObjC.', 'dispatch_'):
                self.assertNotIn(forbidden, source, f'{name}: {forbidden}')

    def test_windows_is_the_default_and_macos_hands_in_its_own(self):
        self.assertIn('const api = env || createNativeExportObserverApiWin();', SHARED['native_export_observer.js'])
        self.assertIn('const api=env || createNativeExportObserverApiWin();', SHARED['library_slot_state.js'])
        self.assertIn('const waker=options.waker || createSlotDiscoveryWakerWin();', SHARED['automatic_slot_discovery.js'])
        self.assertIn('function createSlotDiscoveryWakerMac()', (SRC / 'native_mac.js').read_text(encoding='utf-8'))

    def test_the_hooks_read_the_manager_as_self(self):
        observer = SHARED['native_export_observer.js']
        self.assertEqual(observer.count('api.identity(this.self)'), 2)
        self.assertIn('beginSubmission(batch,this.self);', observer)
        self.assertIn('this.observedManager = this.self;', observer)


@unittest.skipUnless(NODE, 'Node is required to load native_win.js')
class WindowsObserverUnchanged(unittest.TestCase):
    def test_same_entry_points_and_self_is_ecx(self):
        out = node((SRC / 'native_win.js').read_text(encoding='utf-8') + '\n' + SHARED['native_export_observer.js'] + r'''
class P { constructor(n){this.n=n;} add(k){return new P(this.n+k);} }
const attached = {};
globalThis.Process = {arch: 'ia32', mainModule: {base: new P(0x400000)}};
globalThis.Interceptor = {attach(at, hooks){ attached[at.n - 0x400000] = hooks; return {detach(){}}; }};
const api = createNativeExportObserverApiWin();
const seen = [];
for (const name of ['submit', 'worker', 'inventory'])
  api.attach(name, {onEnter(args){ seen.push([name, this.self, args[0]]); }, onLeave(r){ seen.push([name + '-leave', this.self, r]); }});
const frame = {context: {ecx: 'manager'}};
for (const [at, hooks] of Object.entries(attached)) { hooks.onEnter.call(frame, ['a' + at]); hooks.onLeave.call(frame, 'r'); }
console.log(JSON.stringify({at: Object.keys(attached).map(Number), seen}));
''')
        self.assertEqual(sorted(out['at']), sorted([0x3f5f40, 0x3e2b60, 0x20c3f0]))
        self.assertTrue(all(self_ == 'manager' for _, self_, _ in out['seen']))
        self.assertEqual(len(out['seen']), 6)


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
