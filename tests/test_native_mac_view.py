"""Mac phase 1, slice 5: the library view's roles on HX Edit 3.82 for Mac (native_mac.js createNamViewNativeMac), the
counterpart of native_win.js. Every Windows role has a Mac entry with how sure it is, or is listed as unmapped with
what it needs; the adapter gives the view the same calling shapes as on Windows (self, args after the object)."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

SRC = Path(__file__).resolve().parents[1] / 'src'
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')
NODE = shutil.which('node')
SURE = {'name', 'disassembly', 'hypothesis'}


def block(source, start):
    begin = source.index(start)
    return source[begin:source.index('\n};\n', begin)]


def table_keys(source, start, pattern=r'^  (\w+): '):
    return set(re.findall(pattern, block(source, start), re.M))


WIN_FUNCTIONS = set(re.findall(r'^    (\w+): method\(', WIN, re.M))
WIN_SITES = set(re.findall(r"^    (\w+): \[0x", WIN[WIN.index('const SITES = {'):WIN.index('const KINDS = {')], re.M))
WIN_KINDS = set(re.findall(r'^    (\w+): 0x', WIN[WIN.index('const KINDS = {'):WIN.index('const GUARDS = {')], re.M))
MAC_FUNCTIONS = table_keys(MAC, 'const MAC_VIEW_FUNCTIONS = {')
MAC_SITES = table_keys(MAC, 'const MAC_VIEW_SITES = {')
MAC_KINDS = table_keys(MAC, 'const MAC_VIEW_KINDS = {')
UNMAPPED = table_keys(MAC, 'const MAC_VIEW_UNMAPPED = {')
AS_OPERATIONS = table_keys(MAC, 'const MAC_VIEW_AS_OPERATIONS = {')
WIN_GUARDS = set(re.findall(r'^    (\w+): \[\[0x', WIN, re.M))
MAC_GUARDS = table_keys(MAC, 'const MAC_VIEW_GUARDS = {')


class EveryWindowsRoleIsAccountedFor(unittest.TestCase):
    def test_functions(self):
        self.assertEqual(MAC_FUNCTIONS, WIN_FUNCTIONS)

    def test_sites_are_mapped_or_say_what_they_need(self):
        self.assertEqual(WIN_SITES - MAC_SITES, UNMAPPED | AS_OPERATIONS)
        self.assertFalse(MAC_SITES & (UNMAPPED | AS_OPERATIONS))
        self.assertFalse(MAC_SITES - WIN_SITES)
        self.assertEqual(UNMAPPED, set())                              # (5c: every role the view needs is there)
        self.assertEqual(AS_OPERATIONS, {'radioBind'})

    def test_every_guard_the_view_asks_for_stands_for_something_on_macos(self):
        asked = set(re.findall(r"native\.guard\('(\w+)'\)", VIEW))
        self.assertEqual(asked, WIN_GUARDS)
        self.assertEqual(MAC_GUARDS, WIN_GUARDS)

    def test_every_operation_of_the_windows_adapter_is_on_macos(self):
        def operations(source, start):
            body = source[source.index(start):]
            body = body[body.index('  return {'):]
            body = body[:body.index('\n  };\n')]
            return set(re.findall(r'^    (?:get )?(\w+)(?:\(|: |,)', body, re.M))
        win = operations(WIN, 'function createNamViewNativeWin()')
        mac = operations(MAC, 'function createNamViewNativeMac(')
        self.assertFalse(win - mac, win - mac)
        used = set(re.findall(r'\bnative\.(\w+)', VIEW))
        self.assertFalse(used - mac, used - mac)

    def test_kinds(self):
        self.assertEqual(WIN_KINDS - MAC_KINDS, set())
        self.assertEqual(MAC_KINDS - WIN_KINDS, {'libraryController'})   # (the Mac filters the shared tab-controller hooks)

    def test_every_site_the_view_attaches_is_known(self):
        attached = set(re.findall(r"native\.(?:attach|replace)\('(\w+)'", VIEW))
        attached |= {s.strip(" '") for group in re.findall(r"for \(const site of \[([^\]]+)\]", VIEW) for s in group.split(',')}
        self.assertFalse(attached - MAC_SITES - UNMAPPED)

    def test_every_entry_says_how_sure_it_is(self):
        functions = block(MAC, 'const MAC_VIEW_FUNCTIONS = {')
        self.assertEqual(len(re.findall(r"'(name|disassembly|hypothesis)'\],", functions)), len(MAC_FUNCTIONS))
        sites = block(MAC, 'const MAC_VIEW_SITES = {')
        self.assertEqual(set(re.findall(r"sure: '(\w+)'", sites)) - SURE, set())
        self.assertEqual(len(re.findall(r"sure: '", sites)), len(MAC_SITES))
        kinds = block(MAC, 'const MAC_VIEW_KINDS = {')
        self.assertEqual(len(re.findall(r"', '(name|disassembly|hypothesis)'\],", kinds)), len(MAC_KINDS))

    def test_the_replaced_sites_carry_their_arm64_signature(self):
        replaced = set(re.findall(r"native\.replace\('(\w+)'", VIEW))
        sites = block(MAC, 'const MAC_VIEW_SITES = {')
        for name in replaced:
            self.assertRegex(sites, rf"(?m)^  {name}: {{[^}}]*signature: {{result: '\w+', args: \[", name)

    def test_no_windows_offset_was_copied(self):
        mac_view = MAC[MAC.index('const MAC_VIEW_FUNCTIONS = {'):]
        self.assertIsNone(re.search(r'\.add\(0x', mac_view))
        self.assertNotIn('thiscall', mac_view.replace("thiscall's", ''))


@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class MacAdapterShapes(unittest.TestCase):
    def run_adapter(self, body):
        script = MAC.replace('const macSymbols = createMacSymbols();', '') + r'''
const assert = require('node:assert/strict');
class P {
  constructor(n) { this.n = n; }
  add(k) { return new P(this.n + k); } equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; }
  readPointer() { return memory.get(this.n) || new P(0); } toString() { return String(this.n); }
}
const memory = new Map();
const names = new Map();
const at = reference => {
  if (!names.has(reference)) names.set(reference, new P(0x1000 * (names.size + 1)));
  return names.get(reference);
};
const hooks = [], replaced = [], created = [];
globalThis.Interceptor = {
  attach(target, handlers) { const hook = {target, handlers, detached: false}; hooks.push(hook); return {detach() { hook.detached = true; }}; },
  replace(target, callback) { replaced.push({target, callback}); },
};
let packed = 0n;
globalThis.NativeFunction = function (target, result, args) {
  created.push({target, result, args});
  if (result === 'uint64') return () => ({and: m => ({valueOf: () => Number(packed & BigInt(m))}),
                                          shr: s => ({and: m => ({valueOf: () => Number((packed >> BigInt(s)) & BigInt(m))})})});
  return (...a) => a;
};
globalThis.NativeCallback = function (fn, result, args) { return {fn, result, args}; };
const native = createNamViewNativeMac({at});
const result = {};
''' + body + '\nconsole.log(JSON.stringify(result));\n'
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout.strip().splitlines()[-1])

    def test_self_and_args_read_as_on_windows(self):
        out = self.run_adapter(r'''
const seen = [];
native.attach('showLibraryTab', {onEnter(args) { seen.push([this.self.n, args[0].n]); args[0] = new P(3); }});
const library = new P(500); memory.set(500, at('__ZTV25HXLibrarianViewController+0x10'));
const inspector = new P(600); memory.set(600, at('__ZTV25HXInspectorViewController+0x10'));
const hook = hooks.at(-1);
const call = (self, tab) => { const args = [self, new P(tab)]; const frame = {}; hook.handlers.onEnter.call(frame, args); return args[1].n; };
result.library = call(library, 1);            // ours: seen, and the tab it asks for can be changed
result.inspector = call(inspector, 1);        // another tab controller: never seen, never changed
result.seen = seen;
native.attach('paramDetach', {onEnter() { seen.push(['child', this.self.n]); }});
hooks.at(-1).handlers.onEnter.call({}, [new P(7), new P(8)]);
result.child = seen.at(-1);
''')
        self.assertEqual(out['library'], 3)
        self.assertEqual(out['inspector'], 1)
        self.assertEqual(out['seen'][:1], [[500, 1]])
        self.assertEqual(out['child'], ['child', 8])                  # self: the widget taken off, x1

    def test_a_number_where_the_mac_signature_takes_a_pointer_is_passed_as_a_pointer(self):
        # Floor session 2026-12-06: the NAM tab's first render called appendRow(list, -1, text, NULL, 0, slot - 1, 1,
        # 0, 0) with the Windows shape; the Mac InsertItem's data is a void*, and Frida refused the number 1.
        out = self.run_adapter(r'''
globalThis.ptr = n => new P(n);
const list = new P(77), text = new P(88), nil = new P(0);
const passed = native.fn.appendRow(list, -1, text, nil, 0, 4, 1, 0, 0);
result.data = passed[6] instanceof P ? passed[6].n : 'number';
result.kept = [passed[0] === list, passed[2] === text, passed[3] === nil, passed[1], passed[5], passed[7]];
const signature = created.find(entry => entry.target === at('__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb'));
result.signature = signature.args;
const shown = native.fn.setVisible(list, 1, 1);               // no pointer argument after self: numbers kept
result.setVisible = [shown[1], shown[2]];
''')
        self.assertEqual(out['data'], 1)
        self.assertEqual(out['kept'], [True, True, True, -1, 4, 0])
        self.assertEqual(out['signature'][6], 'pointer')
        self.assertEqual(out['setVisible'], [1, 1])

    def test_a_role_on_two_entry_points_hooks_both_and_detaches_both(self):
        out = self.run_adapter(r'''
const before = hooks.length;
const listener = native.attach('modelDetach', {onEnter() {}});
result.hooked = hooks.length - before;
listener.detach();
result.detached = hooks.slice(before).every(hook => hook.detached);
''')
        self.assertEqual(out, {'hooked': 2, 'detached': True})

    def test_the_list_freed_by_its_deleting_destructor_is_forgotten_before_the_models_detach(self):
        # At quit HX Edit frees the NAM list through HXLibrarianListBox's D0 (D1 is not called), then destroys the
        # Model's slider view. The view's own listDestroyed / syncSelection / modelDetach code, on this adapter: the
        # detach must not reach the freed list (slice 6-5's access violation in syncSelection).
        def view_part(start, end):
            begin = VIEW.index(start)
            return VIEW[begin:VIEW.index(end, begin) + len(end)]
        view = '\n'.join([
            view_part("  function syncSelection() {", "\n  }\n"),
            view_part("  native.attach('listDestroyed', {", "\n  });\n"),
            view_part("  native.attach('modelDetach', {", "\n  });\n"),
        ])
        replay = r'''
const NULL = new P(0), list = new P(0x700), model = new P(0x800);
let namList = list, namPanel = new P(0x710), libraryRoot = new P(0x720), buttons = {copy: new P(0x730)};
let activeModel = model, slots = [];
const touched = [];
const hasActiveModel = () => !activeModel.isNull(), getValue = () => 0, refreshDisplayedModelName = () => {};
const clearSelection = widget => touched.push(widget.n), selectRow = widget => touched.push(widget.n);
const refreshButtons = () => { if (!namPanel.isNull()) touched.push('buttons'); };
const fire = (symbol, self) => {
  for (const hook of hooks.filter(hook => hook.target.equals(at(symbol)))) hook.handlers.onEnter.call({}, [self]);
};
VIEW
fire('__ZN18HXLibrarianListBoxD0Ev', list);           // the parent deletes the list
fire('__ZN17HXSliderParamViewD0Ev', model);          // then the Model's slider view
result.touched = touched;
result.forgotten = namList.isNull() && namPanel.isNull();
'''.replace('VIEW', view)
        self.assertEqual(self.run_adapter(replay), {'touched': [], 'forgotten': True})
        # The control: with D1 alone (as before) the detach clears the selection of the freed list
        control = self.run_adapter("MAC_VIEW_SITES.listDestroyed.symbols = ['__ZN18HXLibrarianListBoxD1Ev'];\n" + replay)
        self.assertEqual(control, {'touched': [0x700, 'buttons'], 'forgotten': False})

    def test_operations_are_refused_as_sites_and_unknown_roles_refused(self):
        out = self.run_adapter(r'''
try { native.attach('radioBind', {onEnter() {}}); result.radio = 'accepted'; } catch (error) { result.radio = error.message; }
try { native.attach('nothingLikeThis', {}); result.unknown = 'accepted'; } catch (error) { result.unknown = error.message; }
result.guards = ['displayFormatter', 'irRowColour', 'favoritesClear', 'somethingElse'].map(name => native.guard(name));
''')
        self.assertIn('keepFourthLibraryTab', out['radio'])
        self.assertIn('No Mac hook site', out['unknown'])
        self.assertEqual(out['guards'], [True, True, True, False])

    def test_replace_uses_the_arm64_signature(self):
        out = self.run_adapter(r'''
native.replace('menuInsert', {result: 'pointer', args: ['pointer', 'int', 'pointer', 'int', 'int', 'int']}, () => null);
result.callback = replaced.at(-1).callback.args;
try { native.replace('menuInsert', {result: 'pointer', args: ['pointer']}, () => null); } catch (error) { result.arity = error.message; }
''')
        self.assertEqual(out['callback'], ['pointer', 'int', 'pointer', 'int', 'pointer', 'uint'])
        self.assertIn('takes 6 arguments', out['arity'])

    def test_widget_origin_adds_the_origins_up_the_parents_from_the_proxy(self):
        # GetAbsPos returns through x8, so it is read: the proxy (+0x100 of the data) when there is one, then each
        # data block's origin (+4, +8) and its parent (+0x18).
        out = self.run_adapter(r'''
const values = new Map();
P.prototype.readS32 = function () { return values.get(this.n) || 0; };
const widget = (at, data, x, y, parent, proxy = 0) => {
  memory.set(at + 0x68, new P(data)); values.set(data + 4, x); values.set(data + 8, y);
  memory.set(data + 0x18, new P(parent)); memory.set(data + 0x100, new P(proxy));
};
widget(100, 1000, 5, 7, 200);                 // its own position is not used: it has a proxy
memory.set(1000 + 0x100, new P(300));
widget(300, 3000, 10, 20, 200);
widget(200, 2000, 100, -40, 0);
result.proxied = native.widgetOrigin(new P(100));
widget(400, 4000, 1, 2, 200);
result.plain = native.widgetOrigin(new P(400));
''')
        self.assertEqual(out['proxied'], {'x': 110, 'y': -20})
        self.assertEqual(out['plain'], {'x': 101, 'y': -38})

    def test_kinds_and_call_sites(self):
        out = self.run_adapter(r'''
const tabs = new P(900); memory.set(900, at('__ZTV16HXCustomTabGroup+0x10'));
result.tabs = native.isA(tabs, 'libraryTabs');
result.notTab = native.isA(tabs, 'customTab');
result.dispatcher = native.is(at('__ZN25HXLibrarianViewController9onUIEventERK9L6UIEvent+0x3a0'), 'transferDispatcher');
''')
        self.assertEqual(out, {'tabs': True, 'notTab': False, 'dispatcher': True})



@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class MacOperations(unittest.TestCase):
    """The 5c operations over a recorded memory: what each builds, calls and refuses."""

    def run_operations(self, body):
        script = MAC.replace('const macSymbols = createMacSymbols();', '') + r"""
const memory = new Map();
class P {
  constructor(n) { this.n = n; }
  add(k) { return new P(this.n + k); } equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; }
  readPointer() { const v = memory.get(this.n); return v instanceof P ? v : new P(v || 0); }
  writePointer(v) { memory.set(this.n, v); return this; }
  readU32() { return memory.get(this.n) || 0; } readS32() { return memory.get(this.n) || 0; }
  writeU32(v) { memory.set(this.n, v); return this; } writeS64(v) { memory.set(this.n, v); return this; }
  writeU64(v) { memory.set(this.n, v); return this; }
  readCString() { return memory.get(this.n); } toInt32() { return this.n; } toString() { return String(this.n); }
}
let next = 0x100000;
globalThis.Memory = {
  alloc(size) { const at = new P(next); next += size + 0x100; return at; },
  allocUtf8String(text) { const at = Memory.alloc(text.length + 1); memory.set(at.n, text); return at; },
};
globalThis.ptr = n => new P(Number(n));
const names = new Map(), symbolAt = new Map();
const at = reference => {
  if (!names.has(reference)) { const p = new P(0x1000 * (names.size + 1)); names.set(reference, p); symbolAt.set(p.n, reference); }
  return names.get(reference);
};
const calls = [], results = {}, hooks = [];
globalThis.NativeFunction = function (target) {
  const name = symbolAt.get(target.n);
  return (...args) => { calls.push([name, ...args.map(a => a instanceof P ? a.n : a)]); return results[name] ? results[name](...args) : new P(0); };
};
globalThis.NativeCallback = function () { return {}; };
globalThis.Interceptor = {attach(target, handlers) { hooks.push({name: symbolAt.get(target.n), handlers}); return {detach() {}}; }};
const native = createNamViewNativeMac({at});
const O = MAC_VIEW_OPERATION_SYMBOLS, A = createNamViewAbiMac().ARRAY;
const header = h => ({vtable: symbolAt.get(h.readPointer().n), growth: h.add(A.growth).readU32(), data: h.add(A.data).readPointer(),
  capacity: h.add(A.capacity).readU32(), begin: h.add(A.begin).readU32(), end: h.add(A.end).readU32()});
const result = {};
""" + body + '\nconsole.log(JSON.stringify(result));\n'
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout.strip().splitlines()[-1])

    def test_try_lock_takes_only_an_l6mutex_and_says_when_it_is_busy(self):
        out = self.run_operations(r"""
const mutex = Memory.alloc(16); mutex.writePointer(at(O.mutex));
const held = [];
results[O.trylock] = () => 1; native.tryLock(mutex, held);
result.held = held.map(h => h.n === mutex.n);
results[O.trylock] = () => 0;
try { native.tryLock(mutex, held); } catch (error) { result.busy = error.message; }
const other = Memory.alloc(16); other.writePointer(at('__ZTV8L6String+0x10'));
try { native.tryLock(other, held); } catch (error) { result.other = error.message; }
result.count = held.length;
native.unlock(mutex);
result.unlocked = calls.at(-1)[0] === O.unlock && calls.at(-1)[1] === mutex.n;
""")
        self.assertEqual(out, {'held': [True], 'busy': 'preset-busy', 'other': 'unexpected-lock', 'count': 1, 'unlocked': True})

    def test_slot_arrays_have_the_arm64_l6array_shape_and_read_back(self):
        out = self.run_operations(r"""
const vector = native.slotArray([3, 9]);
const h = header(vector);
result.header = {...h, data: [h.data.readU32(), h.data.add(4).readU32()]};
result.back = native.arraySlots(vector);
const other = Memory.alloc(0x28); other.writePointer(at('__ZTV7L6ArrayI8L6StringE+0x10'));
result.other = native.arraySlots(other);
""")
        self.assertEqual(out['header'], {'vtable': '__ZTV7L6ArrayIjE+0x10', 'growth': 1, 'data': [2, 8],
                                         'capacity': 2, 'begin': 0, 'end': 2})
        self.assertEqual(out['back'], [3, 9])
        self.assertIsNone(out['other'])

    def test_export_arguments_are_an_index_array_and_a_string_array(self):
        out = self.run_operations(r"""
const call = native.exportArguments(5, '/Volumes/Work/IR 5.wav');
const indices = header(call.indices), paths = header(call.paths);
const string = paths.data;
result.indices = {...indices, data: indices.data.readU32()};
result.paths = {...paths, data: symbolAt.get(string.readPointer().n)};
const assigned = calls.find(c => c[0] === O.assignString);
result.assigned = assigned[1] === string.n && memory.get(assigned[2]) === '/Volumes/Work/IR 5.wav';
call.release();
result.released = calls.at(-1)[0] === O.destroyString && calls.at(-1)[1] === string.n;
""")
        self.assertEqual(out['indices'], {'vtable': '__ZTV7L6ArrayIjE+0x10', 'growth': 1, 'data': 4, 'capacity': 1,
                                          'begin': 0, 'end': 1})
        self.assertEqual(out['paths'], {'vtable': '__ZTV7L6ArrayI8L6StringE+0x10', 'growth': 1,
                                        'data': '__ZTV8L6String+0x10', 'capacity': 1, 'begin': 0, 'end': 1})
        self.assertTrue(out['assigned'])
        self.assertTrue(out['released'])

    def test_favorites_are_cleared_on_the_apps_librarian_worker(self):
        out = self.run_operations(r"""
const app = Memory.alloc(0x400); app.writePointer(at(O.editApp));
results[O.librarianWorker] = owner => owner.add(0x198);
native.removeFavorites(app, [7, 9]);
const clear = calls.at(-1), h = header(new P(clear[2]));
result.clear = [clear[0], clear[1] - app.n];
result.array = {...h, data: [h.data.readU32(), h.data.add(4).readU32()]};
const stranger = Memory.alloc(16); stranger.writePointer(at('__ZTV7L6Mutex+0x10'));
try { native.removeFavorites(stranger, [1]); } catch (error) { result.stranger = error.message; }
""")
        self.assertEqual(out['clear'], ['__ZN22L6HelixLibrarianWorker14clearFavoritesERK7L6ArrayIjE', 0x198])
        self.assertEqual(out['array'], {'vtable': '__ZTV7L6ArrayIjE+0x10', 'growth': 8, 'data': [7, 9],
                                        'capacity': 2, 'begin': 0, 'end': 2})
        self.assertEqual(out['stranger'], 'unexpected-favorites-owner')

    def test_menu_text_goes_through_xgtextwidgets_accessors_only(self):
        out = self.run_operations(r"""
const table = Memory.alloc(0x400), menu = Memory.alloc(0x100);
menu.writePointer(table); table.add(0x378).writePointer(at(O.setText)); table.add(0x380).writePointer(at(O.getText));
results[O.getText] = () => Memory.allocUtf8String('12: NAM Plexi');
result.text = native.menuText(menu);
result.set = native.setMenuText(menu, '12: Plexi');
const set = calls.at(-1);
result.setCall = [set[0], set[1] === menu.n, memory.get(set[2]), set[3]];
table.add(0x380).writePointer(at('__ZN16XGTextMenuWidget5ClearEv'));
table.add(0x378).writePointer(at('__ZN16XGTextMenuWidget5ClearEv'));
result.overridden = [native.menuText(menu), native.setMenuText(menu, 'x')];
""")
        self.assertEqual(out['text'], '12: NAM Plexi')
        self.assertTrue(out['set'])
        self.assertEqual(out['setCall'], ['__ZN12XGTextWidget7SetTextEPKcb', True, '12: Plexi', 0])
        self.assertEqual(out['overridden'], [None, False])

    def test_row_numbers_show_the_slot_in_the_nam_list_only(self):
        out = self.run_operations(r"""
const list = Memory.alloc(0x300), other = Memory.alloc(0x300), row = Memory.alloc(0x128);
row.add(0x100).writeU32(41);                               // slot 42
native.numberRowsBySlot(() => list);
const hook = hooks.at(-1);
result.site = hook.name;
const draw = (x23, format) => {
  const sp = Memory.alloc(16); sp.writeS64(7);
  hook.handlers.onEnter.call({context: {x23, x24: row, x1: Memory.allocUtf8String(format), sp}});
  return memory.get(sp.n);
};
result.nam = draw(list, '%d');
result.ir = draw(other, '%d');
result.preset = draw(list, '%03d');
""")
        self.assertEqual(out['site'], MAC_ROW_NUMBER)
        self.assertEqual((out['nam'], out['ir'], out['preset']), (42, 7, 7))

    def test_the_library_bind_sees_three_tabs_only_for_the_library(self):
        out = self.run_operations(r"""
const library = Memory.alloc(0x100); library.writePointer(at('__ZTV25HXLibrarianViewController+0x10'));
const inspector = Memory.alloc(0x100); inspector.writePointer(at('__ZTV25HXInspectorViewController+0x10'));
const radio = Memory.alloc(0x100), plain = Memory.alloc(0x100);
native.keepFourthLibraryTab(r => r.n === radio.n);
const hook = hooks.at(-1);
result.site = hook.name;
const bind = at('__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x28');
const ask = (returnAddress, controller, r, answer) => {
  const frame = {returnAddress, context: {x19: controller, x0: r}};
  hook.handlers.onEnter.call(frame);
  let replaced = null;
  hook.handlers.onLeave.call(frame, {toInt32: () => answer, replace(v) { replaced = v.n; }});
  return replaced;
};
result.library = ask(bind, library, radio, 3);
result.notFour = ask(bind, library, plain, 3);
result.inspector = ask(bind, inspector, radio, 3);
result.elsewhere = ask(at('__ZN11HXCustomTab21calculateDetachedRectEv+0x38'), library, radio, 3);
result.notThree = ask(bind, library, radio, 2);
""")
        self.assertEqual(out['site'], '__ZNK8XGWidget9GetMaxValEv')
        self.assertEqual(out['library'], 2)
        for case in ('notFour', 'inspector', 'elsewhere', 'notThree'):
            self.assertIsNone(out[case], case)

    def test_row_colour_and_notifications_take_their_arguments_as_on_windows(self):
        out = self.run_operations(r"""
native.attach('irRowColour', {onEnter(args) { result.colour = {self: this.self.n, out: args[0].n, index: args[1].n}; }});
let hook = hooks.at(-1);
result.colourSite = hook.name;
hook.handlers.onEnter.call({context: {x8: new P(0x7770)}}, [new P(11), new P(4)]);
native.attach('editorNotification', {onEnter(args) { result.notification = {self: this.self.n, name: args[0].n, data: args[1].n}; }});
hook = hooks.at(-1);
result.notificationSite = hook.name;
hook.handlers.onEnter.call({context: {}}, [new P(21), new P(22), new P(23)]);
""")
        self.assertEqual(out['colourSite'], '__ZNK18HXLibrarianListBox16GetItemTextColorEi')
        self.assertEqual(out['colour'], {'self': 11, 'out': 0x7770, 'index': 4})
        self.assertEqual(out['notificationSite'],
                         '__ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant')
        self.assertEqual(out['notification'], {'self': 21, 'name': 22, 'data': 23})


MAC_ROW_NUMBER = ('__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib'
                  '+0x3f4')

if __name__ == '__main__':
    unittest.main()
