"""Mac slice 8-1: the Floor link on the Mac (floor_link_macos.js), the twin of floor_store_live.js and
floor_settings_live.js (docs/MAC-PLAN.md, "Main's Floor features on the Mac").

HX Edit 3.82 arm64 sends each request with HelixCmdDispatcher::DispatchCommand on the service's own dispatcher (+0x58),
under the service's mutex (isServiceOnline(true) .. L6Mutex::unlock), as Windows' 0x477410 does on its transport. The
replays run the script against a small model of HX Edit's memory: the editor-librarian, its two services and their
dispatchers, and fakes of the native functions that keep a log of what was called, in order."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
MAC_PATH = SRC / 'floor_link_macos.js'
MAC = MAC_PATH.read_text(encoding='utf-8') if MAC_PATH.exists() else ''
STORE = (SRC / 'floor_store_live.js').read_text(encoding='utf-8')
SETTINGS = (SRC / 'floor_settings_live.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
HX_EDIT = Path('/Applications/Line6/HX Edit.app/Contents/MacOS/HX Edit')
PINNED = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'

# HX Edit as the link sees it. Memory: 64-bit little-endian words and bytes in maps. The editor-librarian (its vtable;
# +0x260 the editor service, +0x270 the librarian service), each service (its vtable, +0x58 its dispatcher); the
# natives: online(service, take) locks the service's mutex (+0x10) and keeps it when take and online; unlock(mutex);
# request(dispatcher, service, command, in, out) answers from `answers`; decode / encode use JSON in place of msgpack.
HARNESS = r'''
const words = new Map(), bytes = new Map();
let top = 0x10000;
class P {
  constructor(a) { this.a = Number(a); }
  add(n) { return new P(this.a + Number(n)); }
  isNull() { return this.a === 0; }
  equals(o) { return !!o && o.a === this.a; }
  toString() { return '0x' + this.a.toString(16); }
  toUInt32() { return this.a >>> 0; }
  readU32() { return Number(words.get(this.a) || 0) >>> 0; }
  writeU32(v) { words.set(this.a, v >>> 0); return this; }
  readU64() { return Number(words.get(this.a) || 0); }
  writeU64(v) { words.set(this.a, Number(v)); return this; }
  readPointer() { return new P(words.get(this.a) || 0); }
  writePointer(p) { words.set(this.a, p.a); return this; }
  writeByteArray(array) { const a = Uint8Array.from(array); for (let i = 0; i < a.length; i++) bytes.set(this.a + i, a[i]); return this; }
  readByteArray(n) { const out = new Uint8Array(n); for (let i = 0; i < n; i++) out[i] = bytes.get(this.a + i) || 0; return out.buffer; }
}
const alloc = n => { const p = new P(top); top += (n + 0x40) & ~15; return p; };
globalThis.NULL = new P(0);
globalThis.Memory = {alloc};
let thread = 7;
globalThis.Process = {getCurrentThreadId: () => thread};
const log = [];
const entries = {};
const symbols = {at(name) {
  if (!entries[name]) entries[name] = alloc(16);
  return entries[name];
}};
const S = MAC_FLOOR_LINK_SYMBOLS;
const hooks = [];
const attach = (target, callbacks) => { hooks.push({target, callbacks}); return {detach() {}}; };
// what HX Edit itself would send now (through the hook only: the counting hook sees it)
function hxEditRequest(service, command) {
  for (const {target, callbacks} of hooks) {
    if (!target.equals(symbols.at(S.request))) continue;
    const state = {threadId: 99};
    callbacks.onEnter.call(state, [new P(0), new P(service), new P(command)]);
    callbacks.onLeave.call(state, new P(0));
  }
}
const editor = alloc(0x300), editorService = alloc(0x80), librarianService = alloc(0x80);
const dispatchers = {6: alloc(0x80), 2: alloc(0x80)};
editor.writePointer(symbols.at(S.editorTable));
editor.add(0x260).writePointer(editorService);
editor.add(0x270).writePointer(librarianService);
editorService.writePointer(symbols.at(S.editorServiceTable));
librarianService.writePointer(symbols.at(S.librarianServiceTable));
editorService.add(0x58).writePointer(dispatchers[6]);
librarianService.add(0x58).writePointer(dispatchers[2]);
const state = {online: true, native: false, locked: new Set(), answers: [], fault: null, swapOnLock: null,
               decodeFails: false, encodeFails: false};
const serviceOf = d => d.equals(dispatchers[6]) ? 6 : d.equals(dispatchers[2]) ? 2 : -1;
const readBytes = (p, n) => Array.from(new Uint8Array(p.readByteArray(n)));
let variants = new Map();   // variant address -> JS value
globalThis.NativeFunction = function (address, ret, args) {
  const name = Object.keys(S).find(key => symbols.at(S[key]).equals(address));
  if (!name) throw new Error('unexpected native ' + address);
  const fakes = {
    request(d, service, command, input, output) {
      log.push(['request', serviceOf(d), service, command, variants.get(input.a), [...state.locked]]);
      if (state.fault === 'request') throw new Error('access violation');
      const [rc, value] = state.answers.length ? state.answers.shift() : [0, null];
      if (value !== null) { output.writeU32(7); variants.set(output.a, value); }
      return rc;
    },
    decode(buffer, length, variant, flag) {
      log.push(['decode', Number(length), flag]);
      if (state.decodeFails) return 0;
      variant.writeU32(7);
      variants.set(variant.a, readBytes(buffer, Number(length)));
      return Number(length);
    },
    encode(variant, buffer, flag) {
      log.push(['encode', flag, buffer.readPointer().equals(symbols.at(S.bufferTable)), buffer.add(0x10).readU64()]);
      if (state.encodeFails) return 0;
      const out = Uint8Array.from(variants.get(variant.a));
      const data = alloc(out.length);
      data.writeByteArray(out);
      buffer.add(0x18).writePointer(data);
      buffer.add(0x28).writeU64(out.length);
      return 1;
    },
    variantGone(variant) { log.push(['variantGone']); variants.delete(variant.a); variant.writeU32(9); },
    bufferGone(buffer) { log.push(['bufferGone']); buffer.add(0x18).writePointer(NULL); },
    online(service, take) {
      const mutex = service.add(0x10).toString();
      log.push(['online', service.equals(editorService) ? 6 : 2, take ? 1 : 0]);
      if (state.online && take) {
        state.locked.add(mutex);
        if (state.swapOnLock) { service.add(0x58).writePointer(state.swapOnLock); state.swapOnLock = null; }
      }
      return state.online ? 1 : 0;
    },
    native(service) { return state.native ? 1 : 0; },
    unlock(mutex) {
      log.push(['unlock', mutex.toString()]);
      if (state.fault === 'unlock') throw new Error('access violation');
      state.locked.delete(mutex.toString());
    },
  };
  const fake = fakes[name];
  const expected = {
    request: ['int', ['pointer', 'uint16', 'uint8', 'pointer', 'pointer']],
    decode: ['uint64', ['pointer', 'uint64', 'pointer', 'uint8']],
    encode: ['uint8', ['pointer', 'pointer', 'uint8']],
    variantGone: ['void', ['pointer']], bufferGone: ['void', ['pointer']],
    online: ['uint8', ['pointer', 'uint8']], native: ['uint8', ['pointer']], unlock: ['void', ['pointer']],
  }[name];
  if (!expected || ret !== expected[0] || JSON.stringify(args) !== JSON.stringify(expected[1])) {
    throw new Error('signature of ' + name + ': ' + ret + ' ' + JSON.stringify(args));
  }
  return (...a) => fake(...a);
};
let editorsNow = [editor];
let clock = 1000000;
const gate = {owner: ''};
let busy = false;
const link = createFloorLinkMac({editors: () => editorsNow}, symbols, attach);
const store = installFloorStoreLiveMac({link, busy: () => busy, gate, pause: (on, s) => log.push(['pause', on, s])});
const settings = installFloorSettingsLiveMac({link, gate, now: () => clock});
const hex = a => a.map(b => b.toString(16).padStart(2, '0')).join('');
const out = value => console.log(JSON.stringify(value));
'''


def run_js(body):
    code = STORE + '\n' + SETTINGS + '\n' + MAC + '\n' + HARNESS + '\n' + body
    result = subprocess.run([NODE], input=code, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout.strip().splitlines()[-1])


def symbols():
    table = {}
    for line in FIXTURE.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            offset, name = line.split(None, 1)
            table[name] = int(offset, 16)
    return table


def evidence():
    start = 'const MAC_FLOOR_LINK_EVIDENCE = Object.freeze({'
    block = MAC[MAC.index(start):MAC.index('\n});\n', MAC.index(start))]
    groups = {}
    for name, sure, body in re.findall(r"^  (\w+): \{sure: '(\w+)', at: \[\n(.*?)\n  \]\},", block, re.M | re.S):
        groups[name] = (sure, re.findall(r"\['(__Z[^'+]+)(?:\+0x([0-9a-f]+))?', '([^']+)', '([0-9a-f]{8})'\]", body))
    return groups


@unittest.skipUnless(NODE, 'Node is required')
class TheStoreSender(unittest.TestCase):
    def test_a_store_request_goes_on_the_librarian_service_under_its_mutex(self):
        result = run_js(r'''
state.answers.push([0, [0x81, 0x01, 0x02]]);
const answer = store.request('8113a3');
out({answer, log, locked: [...state.locked], gate: gate.owner});
''')
        self.assertEqual(result['answer'], {'rc': 0, 'result': '810102'})
        log = result['log']
        kinds = [entry[0] for entry in log]
        # found first without the mutex, then decoded, then the mutex taken, the request, the mutex let go
        self.assertEqual(kinds[:4], ['online', 'decode', 'online', 'request'])
        self.assertEqual(log[0], ['online', 2, 0])
        self.assertEqual(log[1], ['decode', 3, 0])
        self.assertEqual(log[2], ['online', 2, 1])
        request = log[3]
        self.assertEqual(request[1:4], [2, 2, 0x13])
        self.assertEqual(request[4], [0x81, 0x13, 0xa3])
        self.assertEqual(len(request[5]), 1)                     # (the librarian service's mutex held during it)
        self.assertIn(['encode', 0, True, 0x100], log)
        self.assertIn('bufferGone', kinds)
        self.assertEqual(kinds.count('variantGone'), 2)
        self.assertLess(kinds.index('unlock'), kinds.index('variantGone'))
        self.assertEqual(result['locked'], [])
        self.assertEqual(result['gate'], '')

    def test_hx_edits_codes_come_through_with_their_words(self):
        result = run_js(r'''
state.answers.push([-28, null], [-64, null], [0, null]);
out([store.request('8113a3'), store.request('8113a3'), store.request('8113a3'), [...state.locked]]);
''')
        self.assertEqual(result[0], {'rc': -28, 'local': 'no answer from the Floor in 5 s'})
        self.assertEqual(result[1], {'rc': -64})
        self.assertEqual(result[2], {'rc': 0, 'nil': True})
        self.assertEqual(result[3], [])

    def test_an_answer_hx_edit_cannot_write_back_is_nil_with_why(self):
        result = run_js(r'''
state.answers.push([0, [1]]);
state.encodeFails = true;
out(store.request('8113a3'));
''')
        self.assertEqual(result, {'rc': 0, 'nil': True, 'why': 'encode'})

    def test_nothing_is_sent_without_a_service_that_can_take_it(self):
        result = run_js(r'''
const answers = {};
editorsNow = [];
answers.none = store.request('8113a3');
editorsNow = [alloc(16)];
answers.other = store.request('8113a3');
editorsNow = [editor];
librarianService.writePointer(symbols.at(S.editorServiceTable));
answers.wrongService = store.request('8113a3');
librarianService.writePointer(symbols.at(S.librarianServiceTable));
state.native = true;
answers.native = store.request('8113a3');
state.native = false;
state.online = false;
answers.offline = store.request('8113a3');
answers.status = store.status().why;
state.online = true;
librarianService.add(0x58).writePointer(NULL);
answers.noDispatcher = store.request('8113a3');
out({answers, requests: log.filter(e => e[0] === 'request').length, locked: [...state.locked]});
''')
        answers = result['answers']
        self.assertEqual(answers['none'], {'refused': 'not-ready', 'why': 'no-editor'})
        self.assertEqual(answers['other'], {'refused': 'not-ready', 'why': 'no-editor'})
        self.assertEqual(answers['wrongService'], {'refused': 'not-ready', 'why': 'no-librarian'})
        self.assertEqual(answers['native'], {'refused': 'not-ready', 'why': 'not-connected'})
        self.assertEqual(answers['offline'], {'refused': 'not-ready', 'why': 'not-connected'})
        self.assertEqual(answers['status'], 'not-connected')
        self.assertEqual(answers['noDispatcher'], {'refused': 'not-ready', 'why': 'not-connected'})
        self.assertEqual(result['requests'], 0)
        self.assertEqual(result['locked'], [])

    def test_a_reconnect_between_finding_and_sending_sends_nothing_and_lets_the_mutex_go(self):
        result = run_js(r'''
state.swapOnLock = alloc(0x80);
out({answer: store.request('8113a3'), requests: log.filter(e => e[0] === 'request').length,
     locked: [...state.locked], unlocks: log.filter(e => e[0] === 'unlock').length});
''')
        self.assertEqual(result['answer'], {'refused': 'not-ready', 'why': 'transport-changed'})
        self.assertEqual(result['requests'], 0)
        self.assertEqual(result['locked'], [])
        self.assertEqual(result['unlocks'], 1)

    def test_a_native_fault_turns_it_off_for_the_launch_and_still_lets_the_mutex_go(self):
        result = run_js(r'''
state.fault = 'request';
const first = store.request('8113a3');
state.fault = null;
out({first, second: store.request('8113a3'), status: store.status().why, locked: [...state.locked],
     requests: log.filter(e => e[0] === 'request').length});
''')
        self.assertEqual(result['first'], {'refused': 'unavailable', 'why': 'fault'})
        self.assertEqual(result['second'], {'refused': 'unavailable', 'why': 'fault'})
        self.assertEqual(result['status'], 'fault')
        self.assertEqual(result['locked'], [])
        self.assertEqual(result['requests'], 1)

    def test_bad_params_and_a_busy_unbound_send_nothing(self):
        result = run_js(r'''
const a = {};
a.notHex = store.request('zz');
a.empty = store.request('');
a.long = store.request('00'.repeat(4097));
busy = true;
a.busy = store.request('8113a3');
a.status = store.status().why;
busy = false;
state.decodeFails = true;
a.decode = store.request('8113a3');
out({a, requests: log.filter(e => e[0] === 'request').length, onlines: log.filter(e => e[0] === 'online' && e[2]).length});
''')
        a = result['a']
        self.assertEqual(a['notHex'], {'refused': 'bad', 'why': 'params'})
        self.assertEqual(a['empty'], {'refused': 'bad', 'why': 'params'})
        self.assertEqual(a['long'], {'refused': 'bad', 'why': 'params'})
        self.assertEqual(a['busy'], {'refused': 'busy', 'why': 'unbound'})
        self.assertEqual(a['status'], 'busy')
        self.assertEqual(a['decode'], {'refused': 'bad', 'why': 'decode'})
        self.assertEqual(result['requests'], 0)
        self.assertEqual(result['onlines'], 0)                  # (the mutex is never taken for nothing)

    def test_pause_reaches_the_view(self):
        result = run_js(r'''
out([store.pause(true, 45), store.pause(false), log.filter(e => e[0] === 'pause')]);
''')
        self.assertEqual(result, [True, True, [['pause', True, 45], ['pause', False, None]]])

    def test_the_shared_exports_drive_it(self):
        result = run_js(r'''
const exports = floorStoreLiveExports(() => store, (n, v) => ({state: 'known', presets: [], n, v}));
state.answers.push([0, [0x80]]);
out([exports.floorStoreStatus().ready, exports.floorStoreRequest('8113a3'), exports.floorStorePause(true, 30),
     exports.floorStoreUsers(4, 'full')]);
''')
        self.assertEqual(result[0], True)
        self.assertEqual(result[1], {'rc': 0, 'result': '80'})
        self.assertEqual(result[2], True)
        self.assertEqual(result[3], {'state': 'known', 'presets': [], 'n': 4, 'v': 'full'})


@unittest.skipUnless(NODE, 'Node is required')
class TheSettingsSender(unittest.TestCase):
    def test_read_and_write_one_go_on_the_editor_service_with_windows_params(self):
        result = run_js(r'''
state.answers.push([0, [0x81, 0x77, 0x03]], [0, [0x80]]);
const read = settings.request(24, 7);
const write = settings.request(25, 300, true);
out({read, write, requests: log.filter(e => e[0] === 'request'), locked: [...state.locked]});
''')
        self.assertEqual(result['read'], {'rc': 0, 'result': '817703'})
        self.assertEqual(result['write'], {'rc': 0, 'result': '80'})
        read, write = result['requests']
        self.assertEqual(read[1:5], [6, 6, 24, [0x81, 118, 7]])
        self.assertEqual(write[1:5], [6, 6, 25, [0x82, 118, 0xcd, 0x01, 0x2c, 119, 0xc3]])
        self.assertEqual(result['locked'], [])

    def test_only_its_two_commands_and_never_bytes_from_outside(self):
        result = run_js(r'''
out([settings.request(0x13, 1), settings.request(26, 1, 1), settings.request(25, 1, 'x'), settings.request(24, 1, 2),
     link.send('editor', 0x13, Uint8Array.from([0x80]), 10, () => ({lost: true})),
     link.send('librarian', 24, Uint8Array.from([0x80]), 10, () => ({lost: true})),
     log.filter(e => e[0] === 'request').length]);
''')
        for answer in result[:6]:
            self.assertEqual(answer, {'refused': 'bad', 'why': 'params'})
        self.assertEqual(result[6], 0)

    def test_a_fault_once_handed_over_is_lost_never_not_sent(self):
        result = run_js(r'''
state.fault = 'request';
const first = settings.request(25, 1, 2);
state.fault = null;
out([first, settings.request(24, 1), [...state.locked]]);
''')
        self.assertEqual(result[0], {'lost': True, 'why': 'fault'})
        self.assertEqual(result[1], {'refused': 'unavailable', 'why': 'fault'})
        self.assertEqual(result[2], [])

    def test_a_backup_or_restore_of_hx_edits_holds_it_for_a_minute_and_not_the_store(self):
        result = run_js(r'''
const a = {};
hxEditRequest(6, 0x17);
a.afterOther = settings.status().ready;
hxEditRequest(6, 0x55);
a.backup = settings.request(24, 1);
a.status = settings.status();
a.store = store.status().ready;
clock += 59000;
a.stillHeld = settings.request(24, 1).why;
clock += 1500;
state.answers.push([0, [0x80]]);
a.after = settings.request(24, 1);
hxEditRequest(6, 0x56);
a.restore = settings.request(24, 1).why;
out(a);
''')
        self.assertTrue(result['afterOther'])
        self.assertEqual(result['backup'], {'refused': 'busy', 'why': 'backup'})
        self.assertEqual(result['status']['why'], 'backup')
        self.assertEqual(result['status']['backup'], 60)
        self.assertEqual(result['status']['backups'], 1)
        self.assertTrue(result['store'])
        self.assertEqual(result['stillHeld'], 'backup')
        self.assertEqual(result['after'], {'rc': 0, 'result': '80'})
        self.assertEqual(result['restore'], 'backup')

    def test_its_own_requests_are_not_counted_as_hx_edits(self):
        result = run_js(r'''
hxEditRequest(6, 0x17);
hxEditRequest(2, 0x30);
// a request of ours reaches the hook on the sending thread while it is out: not counted
const {callbacks} = hooks.find(h => h.target.equals(symbols.at(S.request)));
const real = NativeFunction;
state.answers.push([0, [0x80]]);
const before = log.length;
const sendingThread = {threadId: thread};
let seenDuring = null;
const fakeRequest = state.answers;
settings.request(24, 1);
callbacks.onEnter.call(sendingThread, [new P(0), new P(6), new P(24)]);   // (after: the thread no longer sends)
out([link.counts(), log.length > before]);
''')
        self.assertEqual(result[0], {'hx2': 1, 'hx6': 2})

    def test_the_two_senders_take_turns_through_the_gate(self):
        result = run_js(r'''
gate.owner = 'store';
const a = [settings.request(24, 1), settings.status().why];
gate.owner = 'settings';
a.push(store.request('8113a3'), store.status().why);
gate.owner = '';
out(a);
''')
        self.assertEqual(result, [{'refused': 'busy', 'why': 'link'}, 'link', {'refused': 'busy', 'why': 'link'}, 'link'])

    def test_the_shared_exports_drive_it(self):
        result = run_js(r'''
const exports = floorSettingsLiveExports(() => settings);
state.answers.push([0, [0x81, 0x77, 0x01]]);
out([exports.floorSettingStatus().ready, exports.floorSettingRequest(24, 3, null)]);
''')
        self.assertEqual(result, [True, {'rc': 0, 'result': '817701'}])


@unittest.skipUnless(NODE, 'Node is required')
class TheEvidence(unittest.TestCase):
    def test_each_group_is_disassembly_and_names_hx_edits_symbols(self):
        groups = evidence()
        self.assertEqual(set(groups), {'request', 'online', 'dispatcher', 'services', 'codes', 'buffer', 'decode'})
        table = symbols()
        for name, (sure, rows) in groups.items():
            self.assertEqual(sure, 'disassembly', name)
            self.assertTrue(rows, name)
            for symbol, _, _, _ in rows:
                self.assertIn(symbol, table, name)

    def test_every_symbol_it_calls_is_in_hx_edit_382(self):
        table = symbols()
        names = re.findall(r"'(__Z[A-Za-z0-9_]+)(?:\+0x[0-9a-f]+)?'", MAC[:MAC.index('const MAC_FLOOR_LINK_LAYOUT')])
        self.assertGreaterEqual(len(names), 12)
        for name in names:
            self.assertIn(name, table)

    @unittest.skipUnless(HX_EDIT.exists(), 'HX Edit 3.82 for Mac is not installed')
    def test_the_instructions_are_in_the_installed_hx_edit(self):
        data = HX_EDIT.read_bytes()
        if hashlib.sha256(data).hexdigest() != PINNED:
            self.skipTest('the installed HX Edit is not the pinned 3.82 build')
        (count,) = struct.unpack('>I', data[4:8])
        slices = [struct.unpack('>5I', data[8 + 20 * i:28 + 20 * i]) for i in range(count)]
        arm64 = next(offset for cpu, _, offset, _, _ in slices if cpu == 0x0100000c)
        table = symbols()
        for name, (_, rows) in evidence().items():
            for symbol, offset, text, word in rows:
                at = arm64 + table[symbol] + int(offset or '0', 16)
                self.assertEqual(data[at:at + 4].hex(), bytes.fromhex(word)[::-1].hex(), (name, symbol, text))

    def test_the_layout_matches_its_evidence(self):
        self.assertIn('editor: {editorService: 0x260, librarianService: 0x270}', MAC)
        self.assertIn('service: {mutex: 0x10, dispatcher: 0x58}', MAC)
        self.assertIn('data: 0x18', MAC)
        self.assertIn('length: 0x28', MAC)
        self.assertIn('stepSize: 0x100', MAC)

    def test_its_codes_are_windows_codes(self):
        local = re.search(r"const FLOOR_STORE_LOCAL = Object\.freeze\((\{.*?\})\);", STORE, re.S).group(1)
        mac = re.search(r"const MAC_FLOOR_LINK_LOCAL = Object\.freeze\((\{.*?\})\);", MAC, re.S).group(1)
        self.assertEqual(re.sub(r'\s+', ' ', local), re.sub(r'\s+', ' ', mac))

    def test_it_names_no_address_and_uses_the_scripts_one_hook_table(self):
        self.assertNotIn('Process.mainModule', MAC)
        self.assertNotIn('Interceptor.attach', MAC)
        self.assertIsNone(re.search(r'\b0x[0-9a-f]{5,7}\b', MAC))


if __name__ == '__main__':
    unittest.main()
