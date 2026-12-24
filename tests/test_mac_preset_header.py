"""Mac phase 1, slice 7a: the loaded preset's header (setlist, preset, name) on macOS. Floor test 7a (slice 5 session):
presetUsage said "no-header" at every start and after every load, because the Mac layout read the editor service's
last incoming packet, which any later packet overwrites. HX Edit 3.82 for Mac keeps what the header gives where its own
getters read it: the position in the edit buffer context (+0x7c8 / +0x7cc, getDevicePresetIndex under the editor's lock
+0x248) and the name in the preset's metadata (property group 2, getMetaData under the context's lock +0x30). The layout
reads those; the view takes the answer as the header, with no packet to unpack. Windows keeps its packet."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')
NODE = shutil.which('node')
LOADED = MAC.replace('const macSymbols = createMacSymbols();', '')

# An arm64 heap as HX Edit 3.82 builds it (MAC_VIEW_LAYOUT_EVIDENCE.presetHeader / presetName).
HEAP = r'''
const mem = new Map(); let next = 0x10000;
const P = n => ({n, add: k => P(n + k), isNull: () => n === 0, toString: () => String(n), equals: o => o.n === n,
  readU32: () => (mem.get(n) || 0) >>> 0, readS32: () => mem.get(n) || 0, readU8: () => mem.get(n) || 0,
  readPointer: () => P(mem.get(n) || 0), readUtf8String: length => length === undefined ? mem.get(n) : mem.get(n).slice(0, length)});
const alloc = size => { const at = next; next += size + 64; return at; };
const put = (at, value) => mem.set(at, value);
function str(text) {                          // L6String {vtable, rep +8}; rep {refs, length +4, text +0x10}
  const textAt = alloc(16), rep = alloc(0x18), object = alloc(0x10);
  put(textAt, text); put(rep + 4, new TextEncoder().encode(text).length); put(rep + 0x10, textAt); put(object + 8, rep);
  return object;
}
function value(at, v) {                       // L6Variant {tag, value +8}: 10 string, 5 unsigned, 4 int
  if (typeof v === 'string') { put(at, 10); put(at + 8, str(v)); }
  else if (typeof v === 'number' && v < 0) { put(at, 4); put(at + 8, v); }
  else { put(at, 5); put(at + 8, v); }
}
function group(at, object) {                  // L6EdLibParamGroup: PARAM pointers data +0x18, begin +0x24, end +0x28
  const entries = Object.entries(object), data = alloc(8 * entries.length);
  put(at + 0x18, data); put(at + 0x24, 0); put(at + 0x28, entries.length);
  entries.forEach(([k, x], i) => { const pair = alloc(0x20); value(pair, k); value(pair + 0x10, x); put(data + 8 * i, pair); });
}
// The preset's property groups (GetProp: root at preset +0x20, node key +8, group +0x18, children +0x68 / +0x70)
function groups(preset, byId, keyTag = 5) {
  const ids = Object.keys(byId).map(Number).sort((a, b) => a - b);
  let root = 0;
  const insert = id => {
    const node = alloc(0x80); put(node + 8, keyTag); put(node + 0x10, id); group(node + 0x18, byId[id]);
    if (!root) { root = node; put(preset + 0x20, node); return; }
    let at = root;
    for (;;) {
      const side = id < mem.get(at + 0x10) ? 0x68 : 0x70;
      if (!mem.get(at + side)) { put(at + side, node); return; }
      at = mem.get(at + side);
    }
  };
  // (a balanced order: the middle id first, so group 2 may sit below another group)
  const middle = ids.splice(Math.floor(ids.length / 2), 1);
  [...middle, ...ids].forEach(insert);
}
function editBuffer(setlist, preset, byId) {
  const editor = alloc(0x300), context = alloc(0x800);
  put(editor + 0x228, context); put(context + 0x7c8, setlist); put(context + 0x7cc, preset);
  if (byId) groups(context + 0x60, byId);
  return {editor, context};
}
const L = createNamViewLayoutMac();
function read(buffer) {
  const locked = [];
  const header = L.presetHeader(P(buffer.editor), object => locked.push(object.n - (object.n >= buffer.context ? buffer.context : buffer.editor)));
  return {header, locked};
}
'''


def node(body):
    run = subprocess.run([NODE], input=LOADED + '\n' + HEAP + body, capture_output=True, text=True, timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class TheMacLayoutReadsWhereHxEditKeepsTheHeader(unittest.TestCase):
    def test_the_position_and_the_name_under_hx_edits_own_locks(self):
        out = node(r'''
const meta = {device: 2162692, device_version: 58720256, name: 'AC30 WT IR', application: 'HX Edit'};
console.log(JSON.stringify(read(editBuffer(2, 17, {0: {tempo: 120}, 1: {x: 1}, 2: meta, 3: {y: 2}}))));
''')
        self.assertEqual(out['header'], {'setlist': 2, 'preset': 17, 'name': 'AC30 WT IR'})
        # getDevicePresetIndex's lock, then getMetaData's (the order the edit buffer's own reads take)
        self.assertEqual(out['locked'], [0x248, 0x30])

    def test_no_preset_loaded_is_no_header(self):
        out = node(r'''
const none = read(editBuffer(-1, -1, {2: {name: 'X'}}));
const half = read(editBuffer(0, -1, {2: {name: 'X'}}));
const editor = alloc(0x300);
const noContext = L.presetHeader(P(editor), () => {});
console.log(JSON.stringify({none, half, noContext}));
''')
        self.assertEqual(out['none'], {'header': None, 'locked': [0x248]})     # (the metadata is not read)
        self.assertIsNone(out['half']['header'])
        self.assertIsNone(out['noContext'])

    def test_a_name_that_cannot_be_read_is_empty_and_the_position_stands(self):
        out = node(r'''
const result = {};
result.noMeta = read(editBuffer(0, 3, {0: {tempo: 1}})).header;
result.noGroups = read(editBuffer(0, 4)).header;
result.noName = read(editBuffer(0, 5, {2: {device: 1}})).header;
result.long = read(editBuffer(0, 6, {2: {name: 'x'.repeat(49)}})).header;
result.notText = read(editBuffer(0, 7, {2: {name: 12}})).header;
result.stringKeys = read((() => { const b = editBuffer(0, 8); groups(b.context + 0x60, {2: {name: 'Y'}}, 10); return b; })()).header;
result.trimmed = read(editBuffer(0, 9, {2: {name: ' New Preset '}})).header;
console.log(JSON.stringify(result));
''')
        self.assertEqual(out['noMeta'], {'setlist': 0, 'preset': 3, 'name': ''})
        self.assertEqual(out['noGroups'], {'setlist': 0, 'preset': 4, 'name': ''})
        self.assertEqual(out['noName'], {'setlist': 0, 'preset': 5, 'name': ''})
        self.assertEqual(out['long'], {'setlist': 0, 'preset': 6, 'name': ''})
        self.assertEqual(out['notText'], {'setlist': 0, 'preset': 7, 'name': ''})
        # (a group keyed by something other than an integer is not group 2)
        self.assertEqual(out['stringKeys'], {'setlist': 0, 'preset': 8, 'name': ''})
        self.assertEqual(out['trimmed'], {'setlist': 0, 'preset': 9, 'name': 'New Preset'})

    def test_positions_out_of_the_floors_range_are_refused(self):
        out = node(r'''
console.log(JSON.stringify([read(editBuffer(32, 0, {})).header, read(editBuffer(0, 256, {})).header,
                            read(editBuffer(31, 255, {})).header]));
''')
        self.assertEqual(out, [None, None, {'setlist': 31, 'preset': 255, 'name': ''}])

    def test_a_cyclic_group_tree_stops(self):
        out = node(r'''
const b = editBuffer(1, 1, {1: {a: 1}, 3: {name: 'not group 2'}, 5: {c: 3}});
const root = mem.get(b.context + 0x60 + 0x20);
put(root + 0x68, root); put(root + 0x70, root);         // (a corrupt tree: both children back to the root)
// (and group 2 found below another group, whichever side the order puts it)
const low = read(editBuffer(1, 2, {3: {a: 1}, 2: {name: 'Left'}, 4: {b: 1}})).header;
const high = read(editBuffer(1, 3, {0: {a: 1}, 1: {b: 1}, 2: {name: 'Right'}})).header;
console.log(JSON.stringify({cycle: read(b).header, low, high}));
''')
        self.assertEqual(out['cycle'], {'setlist': 1, 'preset': 1, 'name': ''})
        self.assertEqual(out['low']['name'], 'Left')
        self.assertEqual(out['high']['name'], 'Right')


# The view's header read (currentPresetHeader) with its helpers, under stand-ins for the view's state.
def view_header(body):
    start = VIEW.index('  function unpackPresetHeader(bytes) {')
    end = VIEW.index('  let presetUsageTimer = null')
    script = (r'''
let presetEditor = {isNull: () => false};
const calls = [];
const native = {
  isA: () => true,
  tryLock(object, held) { if (object === 'busy') throw new Error('preset-busy'); calls.push('lock ' + object); held.push(object); },
  unlock(object) { calls.push('unlock ' + object); },
};
let L = null;
''' + VIEW[start:end] + body)
    run = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'node is not installed')
class TheViewTakesThePositionAsTheHeader(unittest.TestCase):
    def test_a_position_is_the_header_and_its_locks_are_released(self):
        out = view_header(r'''
L = {presetHeader(editor, lock) { lock('editor'); lock('context'); return {setlist: 1, preset: 30, name: 'Clean'}; }};
const header = currentPresetHeader();
console.log(JSON.stringify({header, calls}));
''')
        self.assertEqual(out['header'], {'setlist': 1, 'preset': 30, 'name': 'Clean'})
        self.assertEqual(out['calls'], ['lock editor', 'lock context', 'unlock context', 'unlock editor'])

    def test_a_busy_edit_buffer_is_no_header_yet(self):
        # (the view tries again: recordPresetUsage retries five times, slotUsers keeps the last good header)
        out = view_header(r'''
L = {presetHeader(editor, lock) { lock('editor'); lock('busy'); return {setlist: 1, preset: 2, name: ''}; }};
const header = currentPresetHeader();
console.log(JSON.stringify({header, calls}));
''')
        self.assertIsNone(out['header'])
        self.assertEqual(out['calls'], ['lock editor', 'unlock editor'])

    def test_other_errors_still_reach_the_caller(self):
        out = view_header(r'''
L = {presetHeader() { throw new Error('access violation'); }};
let error = null;
try { currentPresetHeader(); } catch (e) { error = e.message; }
console.log(JSON.stringify({error}));
''')
        self.assertEqual(out['error'], 'access violation')

    def test_the_windows_packet_is_still_unpacked(self):
        # {0x68: {0x6b: 3, 0x6c: 30, 0x6d: "New Preset\0"}}, as the Floor sends it (Windows layout: a pointer)
        out = view_header(r'''
const bytes = [0x81, 0x68, 0x83, 0x6b, 3, 0x6c, 30, 0x6d, 0xab, ...Buffer.from('New Preset'), 0];
while (bytes.length < 128) bytes.push(0);
const packet = {isNull: () => false, readByteArray: () => Uint8Array.from(bytes).buffer,
  add: k => ({readUtf8String: n => Buffer.from(bytes.slice(k, k + n)).toString()})};
L = {presetHeader: editor => packet};
console.log(JSON.stringify({header: currentPresetHeader(), calls}));
''')
        self.assertEqual(out['header'], {'setlist': 3, 'preset': 30, 'name': 'New Preset'})
        self.assertEqual(out['calls'], [])


class TheEvidence(unittest.TestCase):
    def test_the_position_is_read_from_the_code_and_the_name_key_is_the_hypothesis(self):
        block = MAC[MAC.index('  presetHeader: {sure:'):MAC.index('  variant: {sure:')]
        self.assertIn("presetHeader: {sure: 'disassembly'", block)
        self.assertIn("presetName: {sure: 'hypothesis'", block)
        for cited in ('getCurrentPresetIndexERjS0_+0x0', 'getDevicePresetIndexERiS0_+0x30', 'getMetaDataERK8L6String+0x40',
                      'GetPropERK9L6VariantS2_+0x2f4', 'GetPropERK9L6VariantS2_+0x338'):
            self.assertIn(cited, block)
        # (the packet buffer is no longer read on macOS)
        layout = MAC[MAC.index('function createNamViewLayoutMac() {'):]
        layout = layout[:layout.index('\n}\n')]
        self.assertNotIn('service.add(0x60)', layout)


if __name__ == '__main__':
    unittest.main()
