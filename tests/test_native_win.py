"""The library view names what it calls and hooks in HX Edit by role; native_win.js holds the Windows build's
addresses (Mac phase 1, slice 2, docs/MAC-PLAN.md). These tests keep the split honest:
- nam_view.js's installNamView names no address, register or calling convention;
- every role it uses exists in native_win.js;
- every Windows address is the one nam_view.js used before the move (the table below was taken from it, commit
  02a2303), so the move changed nothing on Windows.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

SRC = Path(__file__).resolve().parents[1] / 'src'
VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')
NATIVE = (SRC / 'native_win.js').read_text(encoding='utf-8')
INSTALL = VIEW[VIEW.index('function installNamView('):]
NODE = shutil.which('node')

# readPresetTree as nam_view.js had it before the split (commit 02a2303): the x86 offsets written inline
BEFORE_READER = r'''
function readPresetTreeBefore(root, lenient = false) {
  const limits = { nodes: 512, properties: 512, array: 2048, depth: 24, string: 8192 };
  let budget = 30000;
  const fail = reason => { throw new Error(reason); };
  const present = p => (p.isNull() ? fail('missing-memory') : p);
  const spend = () => { if (--budget < 0) fail('value-budget'); };
  function put(object, key, value) {
    if (typeof key !== 'string' || !key || Object.hasOwn(object, key)) fail('invalid-key');
    Object.defineProperty(object, key, { value, enumerable: true, writable: true, configurable: true });
  }
  function bounds(rep, begin, end, maximum) {
    const first = rep.add(begin).readU32(), last = rep.add(end).readU32();
    if (last < first || first > 8192 || last - first > maximum) fail('invalid-bounds');
    return [first, last];
  }
  function tree(first, left, right, visit) {
    const pending = [first], seen = new Set();
    while (pending.length) {
      const node = pending.pop();
      if (node.isNull()) continue;
      if (seen.has(node.toString()) || seen.size >= limits.nodes) fail('invalid-tree');
      seen.add(node.toString());
      spend();
      visit(node);
      pending.push(node.add(left).readPointer(), node.add(right).readPointer());
    }
  }
  function value(p, depth = 0) {
    present(p);
    spend();
    if (depth > limits.depth) fail('value-depth');
    const tag = p.readU32(), v = p.add(8);
    if (tag === 4) return v.readS32();
    if (tag === 5) return v.readU32();
    if (tag === 8) return v.readFloat();
    if (tag === 9) return v.readU32() === 0 ? null : lenient ? {unread: 9} : fail('opaque-pointer');
    if (tag === 11) return v.readU8() === 1;
    if (tag === 10) {
      const rep = present(v.readPointer()).add(4).readPointer();
      if (rep.isNull()) return '';
      const length = rep.add(4).readU32();
      if (length > limits.string) fail('string-budget');
      return length ? present(rep.add(16).readPointer()).readUtf8String(length) : '';
    }
    if (tag === 12) {
      const rep = present(v.readPointer());
      const [first, last] = bounds(rep, 16, 20, limits.array);
      const data = rep.add(8).readPointer(), out = [];
      for (let i = first; i < last; i++) out.push(value(present(data).add(i * 16), depth + 1));
      return out;
    }
    if (tag === 13) {
      const out = {};
      tree(present(v.readPointer()).add(4).readPointer(), 40, 44,
        node => put(out, value(node.add(8), depth + 1), value(node.add(24), depth + 1)));
      return out;
    }
    // Unknown values are never silently dropped, except for the advisory preset record (lenient),
    // which only looks for IR slot numbers and marks what it could not read.
    if (lenient) return {unread: tag};
    fail('unsupported-variant-' + tag);
  }
  function properties(array) {
    const [first, last] = bounds(array, 20, 24, limits.properties);
    const data = array.add(12).readPointer(), out = {};
    for (let i = first; i < last; i++) {
      const pair = present(present(data).add(i * 4).readPointer());
      put(out, value(pair), value(pair.add(16)));
    }
    return out;
  }
  function nodes(offset) {
    const out = {};
    tree(root.add(offset + 4).readPointer(), 68, 72, node => put(out, value(node.add(8)), properties(node.add(24))));
    return out;
  }
  return { global: properties(root.add(24)), globalNodes: nodes(68), dsp0: nodes(76), dsp1: nodes(84) };
}

// Every IR slot the current preset references, or a reason it cannot be known.
// irParameters maps each model symbol to its ir_select parameters ([] = no IR).
'''

# fn role -> RVA, as nam_view.js had them before the split
FUNCTIONS = {
    'findWidget': 0x3b7ae0, 'setVisible': 0x3bcff0, 'setEnabled': 0x3b7940, 'redraw': 0x3baa40,
    'getRadioButton': 0x389f30, 'isVisible': 0x3ba100, 'getParent': 0x3b8790, 'getValue': 0x3b8f20,
    'setValue': 0x3bcb20, 'handleModelEvent': 0x26b690, 'appendRow': 0x380940, 'getSelectedRows': 0x3808a0,
    'selectRow': 0x3821d0, 'clearSelection': 0x37f690, 'clearRows': 0x37f5b0, 'refreshIrSelection': 0x20df60,
    'copyIr': 0x20afb0, 'pasteIr': 0x20b7c0, 'importIr': 0x20b4b0, 'exportIr': 0x20b080, 'clearIr': 0x20aef0,
    'clearIrSlots': 0x3da2b0, 'rebuildModelMenu': 0x26e680, 'configureTab': 0x1f77e0, 'layoutTab': 0x1f7460,
    'getAnchor': 0x3b7f30, 'setAnchor': 0x3bbef0, 'widgetOrigin': 0x3b7e00,
    'irRowCount': 0x379fb0, 'exportIrRows': 0x3f5f40, 'deleteFavorites': 0x3d9f30,
}
# hook site -> (RVA, whose call it is), as the Interceptor.attach/replace calls had them
SITES = {
    'irNotification': (0x20c3f0, 'ecx'), 'libraryDestroyed': (0x214ee0, 'ecx'), 'createWidget': (0x422b10, 'ecx'),
    'listDestroyed': (0x401500, 'ecx'), 'widgetNotify': (0x3bd120, 'ecx'), 'radioBind': (0x363f00, 'ecx'),
    'showLibraryTab': (0x2156a0, 'ecx'), 'modelMenuBuild': (0x26e680, 'ecx'), 'modelDetach': (0x26aa10, 'ecx'),
    'paramDetach': (0x3baae0, 'arg0'), 'paramAttach': (0x3b5e00, 'ecx'), 'modelLayout': (0x26b9b0, 'ecx'),
    'modelActivate': (0x26c440, 'ecx'), 'modelEvent': (0x26b690, 'ecx'), 'editorNotification': (0x218a00, 'ecx'),
    'modelCatalog': (0x3c24e0, 'ecx'), 'irRowColour': (0x401ec0, 'ecx'), 'clearIrSlots': (0x3da2b0, 'ecx'),
    'menuInsert': (0x3ac110, 'ecx'),
}
KINDS = {
    'libraryTabs': 0x915358, 'customTab': 0x8c35a0, 'modelSelectController': 0x8d948c,
    'editBufferEditor': 0x963dfc, 'favorite': 0x919304, 'libraryConstructorBind': 0x214de1,
    'transferDispatcher': 0x2153b4,
}


def used(pattern):
    return set(re.findall(pattern, INSTALL))


class TheViewNamesRoles(unittest.TestCase):
    def test_no_address_register_or_calling_convention_in_install(self):
        # (Win32 window calls, user32/gdi32, move with part 2c; then 'Interceptor.attach(' goes in this list too)
        for forbidden in ('address(', 'method(', 'Process.mainModule', 'this.context', "'thiscall'",
                          'Interceptor.replace(', 'NativeCallback(', 'Interceptor.attach(', 'NativeFunction(',
                          'user32', 'gdi32', 'winApi', 'stdcall', 'getActiveWindow', 'messageBox'):
            self.assertNotIn(forbidden, INSTALL, forbidden)
        self.assertIn("native = createNamViewNativeWin()", INSTALL)

    def test_no_struct_offset_in_install_or_the_preset_reader(self):
        # (offsets of HX Edit's objects live in native_win.js createNamViewLayoutWin; Win32 structures go with 2c)
        self.assertNotIn('.add(0x', INSTALL)
        reader = VIEW[VIEW.index('function readPresetTree('):VIEW.index('function presetIrSlots(')]
        self.assertFalse(re.search(r'\.add\(\d', reader), 'readPresetTree takes its offsets from T')
        self.assertIn('const L = native.layout;', INSTALL)
        layout = NATIVE[NATIVE.index('function createNamViewLayoutWin('):]
        accessors = set(re.findall(r'^    (\w+)(?:: |\()', layout, re.M))
        self.assertFalse(used(r'\bL\.(\w+)') - accessors, used(r'\bL\.(\w+)') - accessors)

    def test_every_role_the_view_uses_exists_on_windows(self):
        functions = set(re.findall(r'^    (\w+): method\(', NATIVE, re.M))
        destructured = re.search(r'const \{([^}]+)\} = native\.fn;', INSTALL).group(1)
        names = {name.strip() for name in destructured.split(',')} | used(r'native\.fn\.(\w+)')
        self.assertFalse(names - functions, names - functions)
        sites = set(re.findall(r"^    (\w+): \[0x", NATIVE, re.M))
        self.assertFalse(used(r"native\.(?:attach|replace)\('(\w+)'") - sites)
        self.assertFalse(used(r"for \(const site of \[([^\]]+)\]") and
                         {s.strip(" '") for s in used(r"for \(const site of \[([^\]]+)\]").pop().split(',')} - sites)
        kinds = set(re.findall(r'^    (\w+): 0x', NATIVE, re.M))
        self.assertFalse(used(r"native\.isA?\([^,]+, '(\w+)'\)") - kinds)
        guards = set(re.findall(r'^    (\w+): \[\[0x', NATIVE, re.M))
        self.assertFalse(used(r"native\.guard\('(\w+)'\)") - guards)


    def test_every_window_call_the_view_makes_exists_on_windows(self):
        windows = NATIVE[NATIVE.index('function createNamViewWindowsUi('):]
        members = set(re.findall(r'^    (\w+)(?:: |\(|,)', windows, re.M)) | {'EVENTS', 'ESCAPE'}
        self.assertIn('const ui = native.ui;', INSTALL)
        self.assertFalse(used(r'\bui\.(\w+)') - members, used(r'\bui\.(\w+)') - members)
        events = set(re.findall(r'(\w+): (?:0x[0-9a-f]+|\d+)', windows[windows.index('const EVENTS'):windows.index('const ESCAPE')]))
        self.assertFalse(used(r'\bE\.(\w+)') - events, used(r'\bE\.(\w+)') - events)


@unittest.skipUnless(NODE, 'Node is required to load native_win.js')
class WindowsEvents(unittest.TestCase):
    def test_a_dispatched_message_reads_as_an_event_and_swallow_makes_it_wm_null(self):
        script = NATIVE + r'''
let hooked = null;
globalThis.Process = {id: 1, getModuleByName: () => ({getExportByName: name => name})};
globalThis.NativeFunction = function () { return () => 0; };
globalThis.Interceptor = {attach(name, hooks) { hooked = {name, hooks}; return {}; }};
globalThis.Memory = {alloc: () => ({})}; globalThis.NULL = {}; globalThis.ptr = n => n;
const ui = createNamViewWindowsUi();
const fields = {0: 'hwnd', 4: 0x201, 8: 1, 12: ((40 << 16) | (0x10000 - 5)) >>> 0};
const msg = {readPointer: () => fields[0], add: k => ({readU32: () => fields[k], writeU32(v) { fields[k] = v; }})};
let seen = null, left = 0;
ui.onEvent({onEnter(event) { seen = {...event, self: this.tag}; event.swallow(); }, onLeave() { left++; }});
hooked.hooks.onEnter.call({tag: 'invocation'}, [msg]);
hooked.hooks.onLeave.call({});
delete seen.swallow;
console.log(JSON.stringify({name: hooked.name, seen, code: fields[4], left, events: ui.EVENTS, escape: ui.ESCAPE}));
'''
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout)
        self.assertEqual(out['name'], 'DispatchMessageW')
        self.assertEqual(out['seen'], {'code': 0x201, 'window': 'hwnd', 'wparam': 1, 'x': -5, 'y': 40, 'self': 'invocation'})
        self.assertEqual((out['code'], out['left']), (0, 1))                     # WM_NULL; onLeave ran
        self.assertEqual(out['events'], {'keyDown': 0x100, 'mouseMove': 0x200, 'leftDown': 0x201, 'leftUp': 0x202,
            'leftDouble': 0x203, 'rightDown': 0x204, 'rightUp': 0x205, 'rightDouble': 0x206, 'size': 5, 'paint': 0xf,
            'activate': 6, 'activateApp': 0x1c, 'captureChanged': 0x215, 'cancelMode': 0x1f, 'killFocus': 8,
            'destroy': 2, 'ncDestroy': 0x82})
        self.assertEqual(out['escape'], 0x1b)


@unittest.skipUnless(NODE, 'Node is required to load native_win.js')
class WindowsAddressesUnchanged(unittest.TestCase):
    def test_functions_sites_kinds_and_self(self):
        script = NATIVE + r'''
const created = [], attached = [];
class P { constructor(n){this.n=n;} add(k){return new P(this.n+k);} equals(o){return o.n===this.n;} isNull(){return this.n===0;}
  readPointer(){return new P(this.n===0x5000 ? 0x400000+0x915358 : 0);} readByteArray(){return new ArrayBuffer(0);} }
globalThis.Process = {arch:'ia32', mainModule:{base:new P(0x400000), size:0x1000000},
  getModuleByName:()=>({getExportByName:()=>new P(1)})};
globalThis.NULL = new P(0); globalThis.ptr = n => new P(Number(n)); globalThis.Memory = {alloc: () => new P(0x9000)};
globalThis.NativeFunction = function (at, result, args, abi) { created.push({at:at.n-0x400000, args, abi}); return () => 0; };
globalThis.Interceptor = {attach(at, handlers){ attached.push({at:at.n-0x400000, handlers}); return {}; }};
const native = createNamViewNativeWin();
const fns = {};
for (const [name, f] of Object.entries(native.fn)) fns[name] = created.find(c => c.abi === 'thiscall' && created.indexOf(c) === Object.keys(native.fn).indexOf(name)).at;
const selves = {};
for (const site of ''' + json.dumps(list(SITES)) + r''') {
  if (site === 'clearIrSlots' || site === 'menuInsert') { selves[site] = null; continue; }
  let seen = null;
  native.attach(site, {onEnter(){ seen = this.self; }});
  const hook = attached.at(-1);
  hook.handlers.onEnter.call({context:{ecx:new P(11)}}, [new P(22)]);
  selves[site] = [hook.at, seen.n === 11 ? 'ecx' : 'arg0'];
}
const kinds = {};
for (const kind of ''' + json.dumps(list(KINDS)) + r''') {
  for (let rva of ''' + json.dumps(list(KINDS.values())) + r''') if (native.is(new P(0x400000 + rva), kind)) kinds[kind] = rva;
}
console.log(JSON.stringify({fns, selves, kinds, tabs: native.isA(new P(0x5000), 'libraryTabs')}));
'''
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result['fns'], FUNCTIONS)
        for site, (rva, self_) in SITES.items():
            if result['selves'][site] is not None:
                self.assertEqual(result['selves'][site], [rva, self_], site)
        self.assertEqual(result['kinds'], KINDS)
        self.assertTrue(result['tabs'])

    def test_replaced_sites_and_fixed_operations_keep_their_addresses(self):
        for site in ('clearIrSlots', 'menuInsert'):
            self.assertIn(f"    {site}: [{hex(SITES[site][0])}, 'ecx'],", NATIVE)
        # the row-number hook, the L6Array and string helpers, the mutex class and the guards' bytes, as they were
        for text in ('Interceptor.attach(address(0x1971e0)', 'this.returnAddress.equals(address(0x401a9f))',
                     'this.context.edi.equals(list())', 'this.context.esi.add(0x100).readU32() + 1',
                     'UINT_ARRAY = 0x8bb0dc, STRING_ARRAY = 0x8b42ac, LOCK = 0x92dc4c',
                     "method(0x1a1640, 'pointer', ['pointer', 'int'])", "method(0x1a0120, 'void', [])",
                     "displayFormatter: [[0x26bfed, '8b8b440100008d95f0feffff']]",
                     "irRowColour: [[0x401ec0, '558bec538b5d0c568b750857538bf9c7']]",
                     "[0x3cf540, '8d8104010000c3'], [0x21b0b5, '8b4f088d45cc50e87f441b008bc8']",
                     'table.add(0x1b8).readPointer(), getter = table.add(0x1bc).readPointer()'):
            self.assertIn(text, NATIVE)

    def test_the_fourth_library_tab_is_kept_as_the_view_kept_it(self):
        # keepFourthLibraryTab is nam_view.js's radioBind hook moved unchanged: for the constructor's bind only, a radio
        # whose maximum is 3 and that has a fourth button reads 2 during the bind and 3 after it.
        script = NATIVE + r"""
const attached = [], memory = new Map();
class P { constructor(n){this.n=n;} add(k){return new P(this.n+k);} equals(o){return !!o && o.n===this.n;} isNull(){return this.n===0;}
  readPointer(){const v=memory.get(this.n); return v instanceof P ? v : new P(v||0);} readS32(){return memory.get(this.n)||0;}
  writeS32(v){memory.set(this.n,v);} readByteArray(){return new ArrayBuffer(0);} }
globalThis.Process = {arch:'ia32', mainModule:{base:new P(0x400000), size:0x1000000}, getModuleByName:()=>({getExportByName:()=>new P(1)})};
globalThis.NULL = new P(0); globalThis.ptr = n => new P(Number(n)); globalThis.Memory = {alloc: () => new P(0x9000)};
globalThis.NativeFunction = function () { return () => 0; };
globalThis.Interceptor = {attach(at, handlers){ attached.push({at:at.n-0x400000, handlers}); return {}; }};
const native = createNamViewNativeWin();
const binding = new P(0x5000), radio = new P(0x6000), data = new P(0x7000);
memory.set(0x5000 + 0x50, radio); memory.set(0x6000 + 0x54, data); memory.set(0x7000 + 0x24, 3);
native.keepFourthLibraryTab(r => r.n === 0x6000);
const hook = attached.at(-1), seen = [];
const bind = (returnAddress) => {
  const frame = {returnAddress: new P(0x400000 + returnAddress), context: {ecx: binding}};
  hook.handlers.onEnter.call(frame, []); seen.push(memory.get(0x7024)); hook.handlers.onLeave.call(frame); seen.push(memory.get(0x7024));
};
bind(0x214de1); bind(0x123456);
console.log(JSON.stringify({at: hook.at, seen}));
"""
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout)
        self.assertEqual(out['at'], SITES['radioBind'][0])
        self.assertEqual(out['seen'], [2, 3, 3, 3])

    def test_layout_reads_the_offsets_it_read_before(self):
        # Each accessor on a recording pointer: the chain of offsets it reads, as nam_view.js read them before the move.
        expected = {
            'rowUsed': 'add(0x10c).readU32', 'rowSlot': 'add(0x100).readS32', 'rowExcluded': 'add(0x114).readU32',
            'rowName': 'readUtf8String', 'rowSignature': 'readCString(256)',
            'irList': 'add(0x3c).readPointer', 'irManager': 'add(0x270).readPointer', 'clipboard': 'add(0x48)',
            'managerBusy': 'add(0x40).readU8', 'managerDevice': 'add(0x44).readU32',
            'libraryWidget': 'add(0x10).readPointer', 'libraryIrController': 'add(0x5c).readPointer',
            'bindingRadio': 'add(0x50).readPointer', 'radioMaximum': 'add(0x54).readPointer.add(0x24)',
            'tabIndex': 'add(0x218).readS32', 'widgetId': 'add(0x54).readPointer.readU32',
            'widgetParent': 'add(0x54).readPointer.add(0x14).readPointer',
            'widgetProxy': 'add(0x54).readPointer.add(0xb4).readPointer',
            'widgetEnabledFlag': 'add(0x54).readPointer.add(0x55)', 'modelMenu': 'add(0x144).readPointer',
            'notificationEditor': 'add(0x34).readPointer', 'favoriteOwner': 'add(0xc).readPointer',
            'ownerCatalog': 'add(0x17c).readPointer',
        }
        script = NATIVE + r'''
const R = path => ({path, add(k){return R(path+'.add(0x'+k.toString(16)+')');}, readPointer(){return R(path+'.readPointer');},
  readU32(){out.push(path+'.readU32');return 1;}, readS32(){out.push(path+'.readS32');return 1;}, readU8(){out.push(path+'.readU8');return 1;},
  readUtf8String(){out.push(path+'.readUtf8String');return '';}, readCString(n){out.push(path+'.readCString('+n+')');return '';},
  writeU32(){}, writeS32(){}, isNull(){return false;}});
let out = [];
const L = createNamViewLayoutWin(), result = {};
for (const name of ''' + json.dumps(list(expected)) + r''') {
  out = [];
  const value = L[name](R(''));
  result[name] = out.length ? out[0].replace(/^\./, '') : value && value.path !== undefined ? value.path.replace(/^\./, '') : null;
}
console.log(JSON.stringify(result));
'''
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), expected)
        # and the larger readers, as they were
        layout = NATIVE[NATIVE.index('function createNamViewLayoutWin('):]
        for text in ('[0x13c, 0x140, 0x144].map(offset => slider.add(offset).readPointer())',
                     'controller.add(0x58).readU32(), end = controller.add(0x5c).readU32()',
                     'controller.add(0x50).readPointer()', 'list.add(0x1bc).writeS32(1)',
                     'list.add(0x98).readU8() === 0xe6 ? [2, 1, 0] : [0, 1, 2]',
                     "slider.add(0x7c).readPointer()", "label.add(0x7c).readPointer()",
                     "slider.add(0x98).readPointer()", "format.add(0x10).readPointer()",
                     "data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String()", 'notification.add(4).readPointer()',
                     'lock(editor.add(0x134));', 'editor.add(0x124).readPointer();', 'lock(engine.add(0x18));',
                     'const root = engine.add(0x30);', 'root.add(4).readU32() === 6',
                     "editor.add(0x140).readPointer()", "holder.add(0x3c).readPointer()",
                     'catalog.add(0x38).readPointer(), first = catalog.add(0x40).readU32(), end = catalog.add(0x44).readU32()',
                     'data.add(4 * (first + i)).readPointer()', "favorite.add(4).readU32(), name: string(favorite.add(8))",
                     "favorite.add(0x10).readPointer()", "string(model.add(0x24))",
                     'presetTree: {value: 8, stringRep: 4, stringLength: 4, stringText: 16, arrayData: 8, arrayBounds: [16, 20],',
                     'element: 16, mapRoot: 4, mapNode: {key: 8, value: 24, left: 40, right: 44},',
                     'properties: {data: 12, bounds: [20, 24], pairValue: 16, stride: 4},',
                     "root: {global: 24, nodes: {globalNodes: 68, dsp0: 76, dsp1: 84}, nodeRoot: 4,",
                     'node: {key: 8, properties: 24, left: 68, right: 72}}},'):
            self.assertIn(text, layout)

    def test_the_preset_reader_reads_the_same_tree(self):
        # A small x86 edit buffer (global properties, a block node with a string, a number, an array and a map) read
        # by readPresetTree with the Windows layout's offsets, against the reader as it was before the move (below).
        reader = VIEW[VIEW.index('function readPresetTree('):VIEW.index('function presetIrSlots(')]
        script = NATIVE + reader + BEFORE_READER + r'''
const mem = new Map(); let next = 0x1000;
const P = n => ({n, add: k => P(n + k), isNull: () => n === 0, toString: () => String(n),
  readU32: () => mem.get(n) || 0, readS32: () => mem.get(n) || 0, readU8: () => mem.get(n) || 0, readFloat: () => mem.get(n) || 0,
  readPointer: () => P(mem.get(n) || 0), readUtf8String: () => mem.get(n)});
const alloc = size => { const at = next; next += size + 64; return at; };
const put = (at, value) => mem.set(at, value);
function str(text) { const textAt = alloc(8), rep = alloc(24), holder = alloc(8); put(textAt, text);
  put(rep + 4, text.length); put(rep + 16, textAt); put(holder + 4, rep); return holder; }
function value(at, v) {
  if (typeof v === 'string') { put(at, 10); put(at + 8, str(v)); }
  else if (Array.isArray(v)) { const rep = alloc(24), data = alloc(16 * v.length); put(at, 12); put(at + 8, rep);
    put(rep + 8, data); put(rep + 16, 0); put(rep + 20, v.length); v.forEach((x, i) => value(data + 16 * i, x)); }
  else if (typeof v === 'object') { const holder = alloc(8); put(at, 13); put(at + 8, holder);
    let prev = 0; for (const [k, x] of Object.entries(v)) { const node = alloc(48); value(node + 8, k); value(node + 24, x);
      if (prev) put(prev + 40, node); else put(holder + 4, node); prev = node; } }
  else { put(at, 4); put(at + 8, v); }
}
function props(at, object) { const entries = Object.entries(object), data = alloc(4 * entries.length);
  put(at + 12, data); put(at + 20, 0); put(at + 24, entries.length);
  entries.forEach(([k, x], i) => { const pair = alloc(32); value(pair, k); value(pair + 16, x); put(data + 4 * i, pair); }); }
const root = alloc(96); props(root + 24, {tempo: 120, name: 'Test'});
const node = alloc(96); value(node + 8, 'block0'); props(node + 24, {model: 'HD2_AmpNAMLite', slots: [3, 9], ir: {index: 126}});
put(root + 76 + 4, node);
const T = createNamViewLayoutWin().presetTree;
console.log(JSON.stringify([readPresetTree(P(root), false, T), readPresetTreeBefore(P(root), false)]));
'''
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        after, before = json.loads(run.stdout)
        self.assertEqual(after, before)
        self.assertEqual(after['dsp0']['block0']['slots'], [3, 9])

    def test_the_windows_build_ships_every_script_the_launcher_reads(self):
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        build = (SRC / 'build-windows.py').read_text(encoding='utf-8')
        app_files = build[build.index('APP_FILES = ('):build.index('\n)\n', build.index('APP_FILES = ('))]
        scripts = set(re.findall(r"'([a-z_0-9]+\.js)'", launcher))
        self.assertIn('native_win.js', scripts)
        self.assertFalse({name for name in scripts if f"'{name}'" not in app_files},
                         'a script the launcher reads is missing from the Windows build')

    def test_the_windows_launcher_loads_the_adapter_before_the_view(self):
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("(ROOT / 'native_win.js').read_text(encoding='utf-8') + '\\n' + (ROOT / 'nam_view.js')", launcher)


if __name__ == '__main__':
    unittest.main()
