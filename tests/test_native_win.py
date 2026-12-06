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
                          'Interceptor.replace(', 'NativeCallback('):
            self.assertNotIn(forbidden, INSTALL, forbidden)
        self.assertIn("native = createNamViewNativeWin()", INSTALL)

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


@unittest.skipUnless(NODE, 'Node is required to load native_win.js')
class WindowsAddressesUnchanged(unittest.TestCase):
    def test_functions_sites_kinds_and_self(self):
        script = NATIVE + r'''
const created = [], attached = [];
class P { constructor(n){this.n=n;} add(k){return new P(this.n+k);} equals(o){return o.n===this.n;} isNull(){return this.n===0;}
  readPointer(){return new P(this.n===0x5000 ? 0x400000+0x915358 : 0);} readByteArray(){return new ArrayBuffer(0);} }
globalThis.Process = {arch:'ia32', mainModule:{base:new P(0x400000), size:0x1000000},
  getModuleByName:()=>({getExportByName:()=>new P(1)})};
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

    def test_the_windows_launcher_loads_the_adapter_before_the_view(self):
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("(ROOT / 'native_win.js').read_text(encoding='utf-8') + '\\n' + (ROOT / 'nam_view.js')", launcher)


if __name__ == '__main__':
    unittest.main()
