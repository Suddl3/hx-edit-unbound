"""Mac phase 1, slice 5b: native.layout on arm64 (native_mac.js createNamViewLayoutMac), the Mac counterpart of
native_win.js createNamViewLayoutWin. Every Windows member is there or listed as unused, each group of offsets names the
instructions it was read from, and those instructions are in the installed HX Edit 3.82 when it is the pinned build."""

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
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
HX_EDIT = Path('/Applications/Line6/HX Edit.app/Contents/MacOS/HX Edit')
PINNED = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'
NODE = shutil.which('node')
LOADED = MAC.replace('const macSymbols = createMacSymbols();', '')


def node(body):
    run = subprocess.run([NODE], input=LOADED + '\n' + body, capture_output=True, text=True, timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout.strip().splitlines()[-1])


def evidence(table='MAC_VIEW_LAYOUT_EVIDENCE'):
    start = f'const {table} = {{'
    block = MAC[MAC.index(start):MAC.index('\n};\n', MAC.index(start))]
    groups = {}
    for name, sure, body in re.findall(r"^  (\w+): \{sure: '(\w+)', at: \[\n(.*?)\n  \]\},", block, re.M | re.S):
        groups[name] = (sure, re.findall(r"\['((?:__Z|____Z|-\[)[^'+]+)(?:\+0x([0-9a-f]+))?', '([^']+)', '([0-9a-f]{8})'\]", body))
    return groups


def symbols():
    table = {}
    for line in FIXTURE.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            offset, name = line.split(None, 1)                        # (Objective-C names have spaces)
            table[name] = int(offset, 16)
    return table


@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class EveryWindowsMemberIsAccountedFor(unittest.TestCase):
    def test_members(self):
        out = node(r'''
const win = ''' + json.dumps(WIN[WIN.index('function createNamViewLayoutWin('):WIN.index('// The window system around')]) + r''';
const keys = new Function(win + '\nreturn Object.keys(createNamViewLayoutWin());')();
console.log(JSON.stringify({win: keys, mac: Object.keys(createNamViewLayoutMac()), unused: Object.keys(MAC_LAYOUT_UNUSED)}));
''')
        self.assertEqual(set(out['mac']) | set(out['unused']), set(out['win']))
        self.assertFalse(set(out['mac']) & set(out['unused']))

    def test_the_view_reads_no_unused_member(self):
        # bindingRadio and radioMaximum are read only by native_win.js keepFourthLibraryTab (5c: an operation on both
        # platforms); the Mac one changes what GetMaxVal answers and reads neither.
        for member in ('bindingRadio', 'radioMaximum'):
            self.assertNotIn(f'L.{member}', VIEW, member)
            self.assertIn(f'layout.{member}(', WIN[WIN.index('keepFourthLibraryTab(hasFourth)'):], member)
        self.assertIn('radioBind', block_keys('const MAC_VIEW_AS_OPERATIONS = {'))

    def test_the_adapter_hands_the_layout_to_the_view(self):
        self.assertIn('layout = createNamViewLayoutMac();', MAC)
        self.assertRegex(MAC, r'\n    layout,\n')


def block_keys(start):
    begin = MAC.index(start)
    return set(re.findall(r'^  (\w+): ', MAC[begin:MAC.index('\n};\n', begin)], re.M))


class EveryOffsetNamesItsInstructions(unittest.TestCase):
    def test_every_group_says_how_sure_it_is_and_cites_instructions(self):
        groups = evidence()
        self.assertGreaterEqual(len(groups), 25)
        for name, (sure, rows) in groups.items():
            self.assertIn(sure, {'disassembly', 'hypothesis'}, name)
            self.assertTrue(rows, name)

    def test_the_position_matches_are_the_hypotheses(self):
        hypotheses = {name for name, (sure, _) in evidence().items() if sure == 'hypothesis'}
        # (5c: notificationEditor read through getEdLib to a HelixEditorLibrarian. 7a: the header's position is read
        # where getDevicePresetIndex reads it; only the metadata key of its name is a hypothesis)
        self.assertEqual(hypotheses, {'managerBusy', 'presetName'})
        operations = {name for name, (sure, _) in evidence('MAC_VIEW_OPERATION_EVIDENCE').items() if sure == 'hypothesis'}
        self.assertEqual(operations, {'paramAttach', 'modelLayout'})

    def test_every_cited_function_is_a_symbol_of_hx_edit_382(self):
        table = symbols()
        for name, (_, rows) in {**evidence(), **evidence('MAC_VIEW_OPERATION_EVIDENCE'), **evidence('MAC_VIEW_UI_EVIDENCE'),
                             **evidence('MAC_IMPORT_EVIDENCE'), **evidence('MAC_FOCUS_EVIDENCE')}.items():
            for symbol, _, _, _ in rows:
                self.assertIn(symbol, table, name)
        for entry, target in vtable_evidence():
            self.assertIn(entry.split('+')[0], table)
            self.assertIn(target, table)

    def test_the_window_layer_cites_hx_edits_appkit_code(self):
        groups = evidence('MAC_VIEW_UI_EVIDENCE')
        self.assertEqual(set(groups), {'contentView', 'eventPoint', 'clickCount', 'keyCode', 'font'})
        self.assertEqual({sure for sure, _ in groups.values()}, {'disassembly'})
        self.assertEqual(sum(len(rows) for _, rows in groups.values()), 25)
        # what only the Floor settles is listed, and each is on MAC-PLAN.md's Floor list
        block = MAC[MAC.index('const MAC_VIEW_UI_HYPOTHESES = ['):MAC.index('\n];\n', MAC.index('const MAC_VIEW_UI_HYPOTHESES = ['))]
        hypotheses = re.findall(r"^  '(.+)',$", block, re.M)
        self.assertEqual(len(hypotheses), 4)
        plan = (ROOT / 'docs' / 'MAC-PLAN.md').read_text(encoding='utf-8')
        floor = plan[plan.index('### Floor list'):]
        for key in ('postClick', 'pixels', 'Roboto 12', 'resize cursor'):
            self.assertIn(key, floor)

    def test_the_import_cites_hx_edits_import_code(self):
        groups = evidence('MAC_IMPORT_EVIDENCE')
        self.assertEqual(set(groups), {'batch', 'rows', 'dialog', 'callers', 'cancel'})   # (cancel: slice 5f-2)
        self.assertEqual({sure for sure, _ in groups.values()}, {'disassembly'})
        self.assertEqual(sum(len(rows) for _, rows in groups.values()), 17 + 32)

    def test_the_look_mark_cites_what_it_calls_and_hooks(self):
        groups = evidence('MAC_FOCUS_EVIDENCE')
        self.assertEqual(set(groups), {'undoRing', 'undoRedo', 'undoClear', 'modified', 'presetName'})
        self.assertEqual({sure for sure, _ in groups.values()}, {'disassembly'})

    def test_every_operation_group_cites_instructions(self):
        groups = evidence('MAC_VIEW_OPERATION_EVIDENCE')
        self.assertEqual(len(groups), 18)   # (listDestroyed: slice 6-5's quit)
        for name, (sure, rows) in groups.items():
            self.assertIn(sure, {'disassembly', 'hypothesis'}, name)
            self.assertTrue(rows, name)

    @unittest.skipUnless(HX_EDIT.exists(), 'HX Edit 3.82 for Mac is not installed')
    def test_the_instructions_are_in_the_installed_hx_edit(self):
        data = HX_EDIT.read_bytes()
        if hashlib.sha256(data).hexdigest() != PINNED:
            self.skipTest('the installed HX Edit is not the pinned 3.82 build')
        (count,) = struct.unpack('>I', data[4:8])
        slices = [struct.unpack('>5I', data[8 + 20 * i:28 + 20 * i]) for i in range(count)]
        arm64 = next(offset for cpu, _, offset, _, _ in slices if cpu == 0x0100000c)
        table = symbols()
        checked = 0
        for name, (_, rows) in {**evidence(), **evidence('MAC_VIEW_OPERATION_EVIDENCE'), **evidence('MAC_VIEW_UI_EVIDENCE'),
                             **evidence('MAC_IMPORT_EVIDENCE'), **evidence('MAC_FOCUS_EVIDENCE')}.items():
            for symbol, offset, instruction, word in rows:
                at = arm64 + table[symbol] + int(offset or '0', 16)
                self.assertEqual(data[at:at + 4][::-1].hex(), word, f'{name}: {symbol}+0x{offset} {instruction}')
                checked += 1
        self.assertGreaterEqual(checked, 212 + 32 + 6)       # (+6: the Workbench's undo ring, slice 3-4)

    @unittest.skipUnless(HX_EDIT.exists(), 'HX Edit 3.82 for Mac is not installed')
    def test_the_vtable_entries_are_in_the_installed_hx_edit(self):
        # Each entry is a pointer the binary's chained fixups resolve (DYLD_CHAINED_PTR_64: target in the low 36 bits).
        data = HX_EDIT.read_bytes()
        if hashlib.sha256(data).hexdigest() != PINNED:
            self.skipTest('the installed HX Edit is not the pinned 3.82 build')
        (count,) = struct.unpack('>I', data[4:8])
        slices = [struct.unpack('>5I', data[8 + 20 * i:28 + 20 * i]) for i in range(count)]
        arm64 = next(offset for cpu, _, offset, _, _ in slices if cpu == 0x0100000c)
        image = data[arm64:]
        commands, = struct.unpack('<I', image[16:20])
        at, segments = 32, []
        for _ in range(commands):
            command, size = struct.unpack('<II', image[at:at + 8])
            if command == 0x19:                                      # LC_SEGMENT_64
                segments.append(struct.unpack('<QQQQ', image[at + 24:at + 56]))
            at += size
        def word(address):
            for vmaddr, vmsize, fileoff, _ in segments:
                if vmaddr <= address < vmaddr + vmsize:
                    return struct.unpack('<Q', image[fileoff + address - vmaddr:fileoff + address - vmaddr + 8])[0]
            raise AssertionError(hex(address))
        table = symbols()
        for entry, target in vtable_evidence():
            name, offset = entry.split('+')
            pointer = word(0x100000000 + table[name] + int(offset, 16))
            self.assertEqual(pointer >> 63, 0, entry)                # a rebase, not a bind
            self.assertEqual((pointer & 0xfffffffff) - 0x100000000, table[target], entry)


def vtable_evidence():
    found = []
    for table in ('MAC_VIEW_VTABLE_EVIDENCE', 'MAC_IMPORT_VTABLE_EVIDENCE'):         # (the import's: slice 5f-2)
        start = f'const {table} = ['
        block = MAC[MAC.index(start):MAC.index('\n];\n', MAC.index(start))]
        found += re.findall(r"\['(__ZTV[^']+\+0x[0-9a-f]+)', '(__Z[^']+)'\]", block)
    return found


@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class TheLayoutReadsArm64Objects(unittest.TestCase):
    def test_accessors_read_the_mac_offsets(self):
        expected = {
            'rowUsed': 'add(0x118).readPointer', 'rowSlot': 'add(0x100).readS32', 'rowExcluded': 'add(0x124).readU32',
            'irList': 'add(0x70).readPointer', 'irManager': 'add(0x4c8).readPointer', 'clipboard': 'add(0x88)',
            'managerBusy': 'add(0x80).readU8', 'managerDevice': 'add(0x88).readU32',
            'libraryWidget': 'add(0x20).readPointer', 'libraryIrController': 'add(0xa8).readPointer',
            'tabIndex': 'add(0x260).readS32', 'widgetId': 'add(0x68).readPointer.readU32',
            'widgetParent': 'add(0x68).readPointer.add(0x18).readPointer',
            'widgetProxy': 'add(0x68).readPointer.add(0x100).readPointer',
            'widgetEnabledFlag': 'add(0x68).readPointer.add(0x81)', 'modelMenu': 'add(0x1f0).readPointer',
            'notificationEditor': 'add(0x60).readPointer', 'favoriteOwner': 'add(0x18).readPointer',
            'ownerCatalog': 'add(0x270).readPointer',
        }
        out = node(r'''
const R = path => ({path, add(k){return R(path+'.add(0x'+k.toString(16)+')');}, readPointer(){out.push(path+'.readPointer');return R(path+'.readPointer');},
  readU32(){out.push(path+'.readU32');return 1;}, readS32(){out.push(path+'.readS32');return 1;}, readU8(){out.push(path+'.readU8');return 1;},
  isNull(){return false;}});
let out = [];
const L = createNamViewLayoutMac(), result = {};
for (const name of ''' + json.dumps(list(expected)) + r''') {
  out = [];
  const value = L[name](R(''));
  result[name] = (value && value.path !== undefined ? value.path : out.at(-1) || '').replace(/^\./, '') || null;
}
console.log(JSON.stringify(result));
''')
        self.assertEqual(out, expected)

    def test_the_preset_tree_and_the_header_read_through_the_editor(self):
        # An arm64 edit buffer as HX Edit builds it (see MAC_VIEW_LAYOUT_EVIDENCE): an editor with its L6Mutex at
        # +0x248 and its HelixEditBufferContext at +0x228; the context's L6Mutex at +0x30 and its L6HelixPreset at
        # +0x60 (version 6 at +8); the global group at +0x28, a block in DSP 0's dictionary (+0x88).
        reader = VIEW[VIEW.index('function readPresetTree('):VIEW.index('function presetIrSlots(')]
        out = node(reader + r'''
const mem = new Map(); let next = 0x10000;
const P = n => ({n, add: k => P(n + k), isNull: () => n === 0, toString: () => String(n), equals: o => o.n === n,
  readU32: () => mem.get(n) || 0, readS32: () => mem.get(n) || 0, readU8: () => mem.get(n) || 0, readFloat: () => mem.get(n) || 0,
  readPointer: () => P(mem.get(n) || 0), readUtf8String: () => mem.get(n), readCString: () => mem.get(n)});
const alloc = size => { const at = next; next += size + 64; return at; };
const put = (at, value) => mem.set(at, value);
function str(text) {                          // L6String {vtable, rep +8}; rep {refs, length +4, text +0x10}
  const textAt = alloc(16), rep = alloc(0x18), object = alloc(0x10);
  put(textAt, text); put(rep + 4, text.length); put(rep + 0x10, textAt); put(object + 8, rep); return object;
}
function value(at, v) {                       // L6Variant {tag, value +8}
  if (typeof v === 'string') { put(at, 10); put(at + 8, str(v)); }
  else if (Array.isArray(v)) {                // L6Array {vtable, growth, data +0x10, capacity, begin +0x1c, end +0x20}
    const rep = alloc(0x28), data = alloc(16 * v.length); put(at, 12); put(at + 8, rep);
    put(rep + 0x10, data); put(rep + 0x1c, 0); put(rep + 0x20, v.length); v.forEach((x, i) => value(data + 16 * i, x));
  } else if (typeof v === 'object') {         // L6Dictionary {vtable, root +8}; node {key +8, value +0x18, children +0x28/+0x30}
    const rep = alloc(0x10); put(at, 13); put(at + 8, rep);
    let prev = 0;
    for (const [k, x] of Object.entries(v)) {
      const n = alloc(0x40); value(n + 8, k); value(n + 0x18, x);
      if (prev) put(prev + 0x30, n); else put(rep + 8, n); prev = n;
    }
  } else { put(at, 4); put(at + 8, v); }
}
function group(at, object) {                  // L6EdLibParamGroup {id, L6Array at +8: data +0x18, begin +0x24, end +0x28}
  const entries = Object.entries(object), data = alloc(8 * entries.length);
  put(at + 0x18, data); put(at + 0x24, 0); put(at + 0x28, entries.length);
  entries.forEach(([k, x], i) => { const pair = alloc(0x20); value(pair, k); value(pair + 0x10, x); put(data + 8 * i, pair); });
}
const editor = alloc(0x300), context = alloc(0x800), preset = context + 0x60;
put(editor + 0x228, context); put(preset + 8, 6);
group(preset + 0x28, {tempo: 120, name: 'Test'});
const block = alloc(0x80); value(block + 8, 'block0');
group(block + 0x18, {model: 'HD2_AmpNAMLite', slots: [3, 9], ir: {index: 126}});
put(preset + 0x88 + 8, block);
put(context + 0x7c8, 2); put(context + 0x7cc, 30);   // (the position: the name is tests/test_mac_preset_header.py's)
const L = createNamViewLayoutMac(), locked = [];
const root = L.presetRoot(P(editor), object => locked.push(object.n - (object.n >= context ? context : editor)));
put(preset + 8, 5);
const wrongVersion = L.presetRoot(P(editor), () => {});
const header = L.presetHeader(P(editor), () => {});
put(context + 0x7cc, -1);
const short = L.presetHeader(P(editor), () => {});
console.log(JSON.stringify({tree: readPresetTree(root, false, L.presetTree), locked, wrongVersion, header, short}));
''')
        self.assertEqual(out['locked'], [0x248, 0x30])                      # the editor's own order
        self.assertIsNone(out['wrongVersion'])
        self.assertEqual(out['header'], {'setlist': 2, 'preset': 30, 'name': ''})
        self.assertIsNone(out['short'])                                       # no preset loaded: no header
        self.assertEqual(out['tree']['global'], {'tempo': 120, 'name': 'Test'})
        self.assertEqual(out['tree']['dsp0'], {'block0': {'model': 'HD2_AmpNAMLite', 'slots': [3, 9], 'ir': {'index': 126}}})
        self.assertEqual(out['tree']['globalNodes'], {})
        self.assertEqual(out['tree']['dsp1'], {})

    def test_favorites_clipboard_strings_and_the_notification_index(self):
        out = node(r'''
const mem = new Map(); let next = 0x10000;
const P = n => ({n, add: k => P(n + k), isNull: () => n === 0, toString: () => String(n),
  readU32: () => mem.get(n) || 0, readS32: () => mem.get(n) || 0, readU8: () => mem.get(n) || 0,
  readPointer: () => P(mem.get(n) || 0), readUtf8String: length => length === undefined ? mem.get(n) : mem.get(n).slice(0, length),
  readCString: () => mem.get(n)});
const alloc = size => { const at = next; next += size + 64; return at; };
const put = (at, value) => mem.set(at, value);
function str(at, text) { const textAt = alloc(16), rep = alloc(0x18); put(textAt, text); put(rep + 4, text.length);
  put(rep + 0x10, textAt); put(at + 8, rep); return at; }
const L = createNamViewLayoutMac(), result = {};
// favorites: app +0x270 -> catalog; catalog favorites data +0x68, begin +0x74, end +0x78 (8-byte pointers)
const controller = alloc(0x100), app = alloc(0x300), catalog = alloc(0x100), data = alloc(16);
const favorite = alloc(0x30), model = alloc(0x60);
put(controller + 0x18, app); put(app + 0x270, catalog);
put(catalog + 0x68, data); put(catalog + 0x74, 1); put(catalog + 0x78, 2); put(data + 8, favorite);
put(favorite + 8, 7); str(favorite + 0x10, 'Lead'); put(favorite + 0x20, model); str(model + 0x40, 'HD2_AmpNAMLite');
const owner = L.favoriteOwner(P(controller)), list = L.catalogFavorites(L.ownerCatalog(owner));
result.favorites = list.map(f => L.favoriteEntry(f));
// the IR clipboard: controller +0x88, slots data +0x10, begin +0x1c, end +0x20 (zero-based)
const ir = alloc(0x500), slots = alloc(16);
put(ir + 0x88 + 0x10, slots); put(ir + 0x88 + 0x1c, 1); put(ir + 0x88 + 0x20, 3); put(slots + 4, 4); put(slots + 8, 126);
result.clipboard = L.clipboardSlots(P(ir));
// a notification dictionary {"what": ..., "index": 5}
const dict = alloc(16), rep = alloc(16), first = alloc(0x40), second = alloc(0x40);
put(dict, 13); put(dict + 8, rep); put(rep + 8, first); put(first + 0x30, second);
put(first + 8, 10); put(first + 16, str(alloc(16), 'what')); put(first + 0x18, 10); put(first + 0x20, str(alloc(16), 'x'));
put(second + 8, 10); put(second + 16, str(alloc(16), 'index')); put(second + 0x18, 4); put(second + 0x20, 5);
result.index = L.dictionaryIndex(P(dict));
// a slider's label text and display type (format override absent: the one at +0xc8)
const slider = alloc(0x300), label = alloc(0x100), text = alloc(16);
put(slider + 0xa0, label); put(label + 0xa0, text); put(text, 'Model'); str(slider + 0xc8 + 8, 'ir_select');
result.label = L.paramLabel(P(slider)); result.type = L.paramDisplayType(P(slider));
const override = alloc(0x60); put(slider + 0x238, override); str(override + 0x20 + 8, 'footswitchLED');
result.overridden = L.paramDisplayType(P(slider));
// a notification name (an L6String)
result.name = L.notificationName(P(str(alloc(16), 'EditBuffer_PresetSavedToDevice')));
console.log(JSON.stringify(result));
''')
        self.assertEqual(out['favorites'], [{'id': 7, 'name': 'Lead', 'model': 'HD2_AmpNAMLite'}])
        self.assertEqual(out['clipboard'], [5, 127])
        self.assertEqual(out['index'], 5)
        self.assertEqual(out['label'], 'Model')
        self.assertEqual(out['type'], 'ir_select')
        self.assertEqual(out['overridden'], 'footswitchLED')
        self.assertEqual(out['name'], 'EditBuffer_PresetSavedToDevice')

    def test_colours_are_stored_red_first(self):
        self.assertEqual(node('console.log(JSON.stringify(createNamViewLayoutMac().listColourOrder()));'), [0, 1, 2])


if __name__ == '__main__':
    unittest.main()
