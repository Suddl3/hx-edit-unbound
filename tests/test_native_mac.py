"""The Mac scripts name HX Edit's functions instead of carrying offsets (native_mac.js)."""

from pathlib import Path
import json
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
SCRIPTS = ('tone_macos.js', 'native_mac.js', 'target_binding_macos.js', 'dsp_meter_macos.js', 'setlists_macos.js', 'chain_macos.js')   # (the typed binding: slice 3-1)      # (nam_macos.js retired in slice 5e: nam_view.js runs on the Mac)
REFERENCE = re.compile(r"'(__Z[A-Za-z0-9_$.]+)(?:\+0x([0-9a-f]+))?'")
NODE = shutil.which('node')


def symbols():
    table = {}
    for line in FIXTURE.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            offset, name = line.split(None, 1)                        # (Objective-C names have spaces)
            table[name] = int(offset, 16)
    return table


def references():
    return {(script, match.group(1), int(match.group(2) or '0', 16))
            for script in SCRIPTS for match in REFERENCE.finditer((SRC / script).read_text(encoding='utf-8'))}


class MacScriptSymbolTests(unittest.TestCase):
    def test_every_reference_is_a_symbol_of_hx_edit_382_for_mac(self):
        table = symbols()
        found = references()
        self.assertGreater(len(found), 60)
        missing = sorted({name for _, name, _ in found if name not in table})
        self.assertEqual(missing, [])

    def test_the_scripts_carry_no_offsets_of_their_own(self):
        for script in SCRIPTS:
            text = (SRC / script).read_text(encoding='utf-8')
            self.assertNotIn('Process.mainModule.base', text, script)
            # Addresses had 5-7 hex digits; four-character codes such as 0x50525657 ('PRVW') are not addresses.
            self.assertIsNone(re.search(r'\b0x[0-9a-f]{5,7}\b', text), script)
            # Whatever its size, a number never goes where a symbol is expected.
            self.assertIsNone(re.search(r'\b(?:native|hook|at|method|singleItemArray)\(\s*(?:0x)?[0-9]', text), script)

    def test_offsets_inside_a_symbol_stay_inside_it(self):
        table = symbols()
        starts = sorted(table.values())
        for script, name, offset in references():
            if offset:
                following = [start for start in starts if start > table[name]]
                if following:
                    self.assertLess(table[name] + offset, following[0], (script, name))

    def test_the_launcher_and_the_build_load_the_resolver_first(self):
        launcher = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("VIEW_SCRIPTS = ('native_mac.js', 'target_binding.js', 'target_binding_macos.js', 'nam_view.js', "
                      "'nam_import.js',\n                'tone_macos.js', 'focus_view.js', 'pane_macos.js', 'dsp_meter.js', "
                      "'dsp_meter_macos.js',\n                'setlists.js', 'setlists_macos.js', 'chain_macos.js')", launcher)
        self.assertIn('f"{RELEASE_HOLD}{before}{symbols}\\n{shared_binding}\\n{binding}\\n{view}\\n{imports}\\n{tone}\\n{focus}\\n{panes}\\n"',
                      launcher)
        self.assertIn("'native_mac.js'", (SRC / 'build-macos.py').read_text(encoding='utf-8'))

    def test_hx_edit_waits_for_the_hooks(self):
        # Floor test 2026-12-06: HX Edit built its library before the hooks loaded. The gadget's on_load "wait" let go
        # at the client's attach, so since slice 5f-3 the pane host holds HX Edit until the script calls
        # hx_hooks_ready (tests/test_mac_startup_hold.py runs it).
        launcher = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("'HX_UNBOUND_HOLD_MS': str(HOLD_MS)", launcher)
        self.assertLess(launcher.index('installToneMac(toneNamFromView(namView), '), launcher.index('releaseStartupHold();\\n'))

    def test_a_library_the_constructor_missed_is_found_at_a_tab_switch(self):
        # Floor test 2026-12-06: a Floor connecting to an editor started without it gave a library the constructor
        # hook did not see. nam_view.js (the Mac's library view since slice 5e) takes the library and its IR controller
        # from the tab controller at every tab switch, never from a constructor.
        text = (SRC / 'nam_view.js').read_text(encoding='utf-8')
        switch = text[text.index("native.attach('showLibraryTab', {"):]
        switch = switch[:switch.index('\n  });')]
        self.assertIn('this.library = L.libraryWidget(this.self);', switch)
        self.assertIn('irController = L.libraryIrController(this.self);', switch)
        self.assertIn('libraryRoot = this.library;', switch)

    def test_the_trace_is_off_unless_asked_for(self):
        launcher = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("echo = os.environ.get('HX_UNBOUND_MAC_TRACE') == '1'", launcher)
        self.assertIn('if echo:', launcher)


class MacTonePaneTests(unittest.TestCase):
    # Floor test 2026-12-06: after Select Tone inserted the NAM block, HX Edit's new parameter panel (a layer added to
    # its content view after the pane's) covered the TONE3000 pane. The pane ran on unseen, the audition stayed on User
    # IR 128, and TONE3000 clicks were ignored while that session lived.
    def test_the_pane_stays_above_hx_edits_panel_layers(self):
        host = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
        # (slice 3-6: 1001 while placed over a layout pane, tests/test_pane_host_macos.py)
        self.assertIn('self.view.layer.zPosition = [self.bounds[@"over"] boolValue] ? 1001 : 1000;', host)
        layout = host[host.index('- (void)layout {'):]
        self.assertIn('[self raise];', layout[:layout.index('}')])

    def test_a_click_while_the_pane_is_open_brings_it_forward(self):
        script = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
        self.assertNotIn('if (active) return;', script)
        # (slice 2-1: startSession -> toneLibraryOpen brings an open pane to the catalog, as tone_view.js openBrowser)
        # (after Floor run s48: the Workbench's windowless session is freed by the launcher instead, toneFree)
        self.assertIn("if (active && active.workbench) return {type: 'toneFree', session: active.id, page: asked};", script)
        self.assertIn("if (active) return {type: 'toneFocus', session: active.id, page: asked};", script)
        self.assertIn('startSession(panel, owner, false);', script)
        host = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
        focus = host[host.index('[type isEqual:@"focus"]'):]
        self.assertIn('[self layout];', focus[:focus.index('} else if')])

    def test_an_abandoned_session_no_longer_blocks_tone3000(self):
        script = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
        self.assertIn("recv('toneAbandon'", script)
        self.assertIn('  listenAbandon();\n  listenLibraryVisibility();\n', script)   # (6-2: the page's listener after it)
        self.assertIn('if (state.abandoned && active === state) active = null;', script)


@unittest.skipUnless(NODE, 'node is not installed')
class ResolverTests(unittest.TestCase):
    def run_resolver(self, body):
        symbols_js = (SRC / 'native_mac.js').read_text(encoding='utf-8').replace(
            'const macSymbols = createMacSymbols();', '')
        script = f'''
const pointer = value => ({{ value, isNull: () => value === 0, add: offset => pointer(value + offset) }});
const module = {{ enumerateSymbols: () => [
  {{ name: '__ZNK8XGWidget9FindChildEjb', address: pointer(0x1000) }},
  {{ name: '_ZTV8L6String', address: pointer(0x2000) }},
  {{ name: '__Zunused', address: pointer(0) }},
] }};
{symbols_js}
const {{ at, check }} = createMacSymbols(module);
const result = {{}};
{body}
console.log(JSON.stringify(result));
'''
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_names_and_offsets_resolve_with_or_without_the_leading_underscore(self):
        result = self.run_resolver('''
result.find = at('__ZNK8XGWidget9FindChildEjb').value;
result.vtable = at('__ZTV8L6String+0x10').value;
''')
        self.assertEqual(result, {'find': 0x1000, 'vtable': 0x2010})

    def test_a_missing_name_fails_with_the_name(self):
        result = self.run_resolver('''
try { at('__Zgone'); } catch (error) { result.one = error.message; }
try { check(['__ZNK8XGWidget9FindChildEjb', '__Zgone', '__Zunused+0x8']); } catch (error) { result.all = error.message; }
try { at('0x1234'); } catch (error) { result.bad = error.message; }
''')
        self.assertIn('__Zgone', result['one'])
        self.assertIn('2 symbol(s): __Zgone, __Zunused+0x8', result['all'])
        self.assertIn('Not a symbol reference', result['bad'])


if __name__ == '__main__':
    unittest.main()
