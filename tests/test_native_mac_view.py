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


class EveryWindowsRoleIsAccountedFor(unittest.TestCase):
    def test_functions(self):
        self.assertEqual(MAC_FUNCTIONS, WIN_FUNCTIONS)

    def test_sites_are_mapped_or_say_what_they_need(self):
        self.assertEqual(WIN_SITES - MAC_SITES, UNMAPPED)
        self.assertFalse(MAC_SITES & UNMAPPED)
        self.assertFalse(MAC_SITES - WIN_SITES)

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

    def test_a_role_on_two_entry_points_hooks_both_and_detaches_both(self):
        out = self.run_adapter(r'''
const before = hooks.length;
const listener = native.attach('modelDetach', {onEnter() {}});
result.hooked = hooks.length - before;
listener.detach();
result.detached = hooks.slice(before).every(hook => hook.detached);
''')
        self.assertEqual(out, {'hooked': 2, 'detached': True})

    def test_unmapped_roles_are_recorded_and_unknown_ones_refused(self):
        out = self.run_adapter(r'''
const before = hooks.length;
native.attach('radioBind', {onEnter() {}});
result.hooked = hooks.length - before;
result.missing = [...native.missing];
try { native.attach('nothingLikeThis', {}); result.unknown = 'accepted'; } catch (error) { result.unknown = error.message; }
result.guard = native.guard('favoritesClear');
''')
        self.assertEqual(out['hooked'], 0)
        self.assertEqual(out['missing'], ['radioBind'])
        self.assertIn('No Mac hook site', out['unknown'])
        self.assertFalse(out['guard'])                               # guarded features stay off until their operation exists

    def test_replace_uses_the_arm64_signature(self):
        out = self.run_adapter(r'''
native.replace('menuInsert', {result: 'pointer', args: ['pointer', 'int', 'pointer', 'int', 'int', 'int']}, () => null);
result.callback = replaced.at(-1).callback.args;
try { native.replace('menuInsert', {result: 'pointer', args: ['pointer']}, () => null); } catch (error) { result.arity = error.message; }
''')
        self.assertEqual(out['callback'], ['pointer', 'int', 'pointer', 'int', 'pointer', 'uint'])
        self.assertIn('takes 6 arguments', out['arity'])

    def test_widget_origin_reads_the_point_returned_in_x0(self):
        out = self.run_adapter(r'''
packed = (BigInt(0x100000000 - 12) << 32n) | 345n;          // y = -12, x = 345
result.origin = native.widgetOrigin(new P(1));
''')
        self.assertEqual(out['origin'], {'x': 345, 'y': -12})

    def test_kinds_and_call_sites(self):
        out = self.run_adapter(r'''
const tabs = new P(900); memory.set(900, at('__ZTV16HXCustomTabGroup+0x10'));
result.tabs = native.isA(tabs, 'libraryTabs');
result.notTab = native.isA(tabs, 'customTab');
result.dispatcher = native.is(at('__ZN25HXLibrarianViewController9onUIEventERK9L6UIEvent+0x3a0'), 'transferDispatcher');
''')
        self.assertEqual(out, {'tabs': True, 'notTab': False, 'dispatcher': True})


if __name__ == '__main__':
    unittest.main()
