"""Mac slice 4-17: the DSP meter in Classic. dsp_meter_macos.js finds its place on HX Edit's redo row (the editor view
controller's redo button and tempo group, read from memory), classic_meter_macos.py passes the place and the Floor's
figures to pane_host_macos.m's `meter` pane, only while Classic is what HX Edit's window shows. Windows: nav_banner.js
dspMeterLayout, dsp_meter.py, NamLibrary.cs DspMeter (docs/MAC-PLAN.md "Slice 4-17")."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
NODE = shutil.which('node')
CLANG = Path('/usr/bin/clang')
MAC = (SRC / 'dsp_meter_macos.js').read_text(encoding='utf-8')
WIN = (SRC / 'dsp_meter.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
HX_EDIT = Path('/Applications/Line6/HX Edit.app/Contents/MacOS/HX Edit')
EDITOR_XML = Path('/Applications/Line6/HX Edit.app/Contents/Resources/editor.xml')
PINNED = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'

# HX Edit as the place reader sees it: the editor view controller (its vtable), its root (+0x20), tempo controller
# (+0x90, its own vtable, its root +0x20) and redo button (+0xe8); each widget's data block (+0x68) with its rect (+4),
# parent (+0x18), shown byte (+0x82) and proxy (+0x100).
HARNESS = r'''
const mem = new DataView(new ArrayBuffer(1 << 16));
let top = 0x100;
class P {
  constructor(a) { this.a = a; }
  add(n) { return new P(this.a + Number(n)); }
  isNull() { return this.a === 0; }
  equals(o) { return !!o && o.a === this.a; }
  readU8() { return mem.getUint8(this.a); }
  readS32() { return mem.getInt32(this.a, true); }
  readU32() { return mem.getUint32(this.a, true); }
  readPointer() { if (this.a === 0) throw new Error('access violation'); return new P(Number(mem.getBigUint64(this.a, true))); }
  writeU8(v) { mem.setUint8(this.a, v); return this; }
  writeS32(v) { mem.setInt32(this.a, v, true); return this; }
  writePointer(p) { mem.setBigUint64(this.a, BigInt(p.a), true); return this; }
}
const alloc = n => { const p = new P(top); top += (n + 15) & ~15; return p; };
globalThis.NULL = new P(0);
globalThis.Memory = {alloc};
const sent = [];
globalThis.send = message => sent.push(message);
const timers = [];
globalThis.setInterval = (fn, ms) => { timers.push({fn, ms, on: true}); return timers.length - 1; };
globalThis.clearInterval = id => { timers[id].on = false; };
const hooks = [];
globalThis.macAttach = (target, callbacks) => { const h = {target, callbacks, on: true, detach() { h.on = false; }}; hooks.push(h); return h; };
const made = alloc(16), table = alloc(16), tempoTable = alloc(16);
const symbols = {at: name => ({'__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget': made,
  '__ZTV22HXEditorViewController+0x10': table, '__ZTV21HXTempoViewController+0x10': tempoTable})[name]
  || (() => { throw new Error(name); })()};
function widget(left, top, width, height, parent = NULL) {
  const w = alloc(0x80), d = alloc(0x110);
  w.add(0x68).writePointer(d);
  d.add(4).writeS32(left); d.add(8).writeS32(top); d.add(12).writeS32(left + width); d.add(16).writeS32(top + height);
  d.add(0x18).writePointer(parent); d.add(0x82).writeU8(1);
  return w;
}
const data = w => w.add(0x68).readPointer();
// editor.xml's row in a 1200-point window: the editor (edvw) at 0,52 below the title; undo/redo in udpl at 513,8;
// the tempo group right-anchored (100 wide)
const window_ = widget(0, 0, 1200, 800);
const root = widget(0, 52, 1200, 730, window_);
const undoRow = widget(513, 8, 200, 29, root);
const redo = widget(36, 0, 35, 29, undoRow);
const tempo = widget(1100, 8, 100, 29, root);
const controller = alloc(0x100), tempoController = alloc(0x40);
controller.writePointer(table);
controller.add(0x20).writePointer(root);
controller.add(0x90).writePointer(tempoController);
controller.add(0xe8).writePointer(redo);
tempoController.writePointer(tempoTable);
tempoController.add(0x20).writePointer(tempo);
const construct = object => hooks.filter(h => h.on && h.target.equals(made)).forEach(h => h.callbacks.onEnter([object]));
const places = () => sent.filter(m => m.type === 'dspMeterLayout');
'''


def run_js(body):
    code = WIN + '\n' + MAC + '\n' + HARNESS + '\n' + body
    result = subprocess.run([NODE], input=code, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout.strip().splitlines()[-1])


def place(view, redo, tempo):
    return run_js(f'console.log(JSON.stringify(macDspMeterPlace({json.dumps(view)}, {json.dumps(redo)}, '
                  f'{json.dumps(tempo)})));')


def symbols():
    table = {}
    for line in FIXTURE.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            offset, name = line.split(None, 1)
            table[name] = int(offset, 16)
    return table


def evidence():
    start = 'const MAC_DSP_PLACE_EVIDENCE = Object.freeze({'
    block = MAC[MAC.index(start):MAC.index('\n});\n', MAC.index(start))]
    groups = {}
    for name, sure, body in re.findall(r"^  (\w+): \{sure: '(\w+)', at: \[\n(.*?)\n  \]\},", block, re.M | re.S):
        groups[name] = (sure, re.findall(r"\['(__Z[^'+]+)(?:\+0x([0-9a-f]+))?', '([^']+)', '([0-9a-f]{8})'\]", body))
    return groups


VIEW = {'x': 0, 'y': 52, 'w': 1200, 'h': 730}
REDO = {'x': 549, 'y': 60, 'w': 35, 'h': 29}


@unittest.skipUnless(NODE, 'Node is required')
class ThePlace(unittest.TestCase):
    def test_a_wide_row_gets_the_full_meter_against_the_tempo_controls(self):
        # (nav_banner.js dspMeterLayout: at most 300, right-aligned 12 before the tempo / tuner controls)
        self.assertEqual(place(VIEW, REDO, {'x': 1100, 'y': 60, 'w': 100, 'h': 29}),
                         {'visible': True, 'x': 1088 - 300, 'y': 60, 'w': 300, 'h': 29, 'compact': False})

    def test_a_narrower_row_squeezes_then_goes_compact_then_hides(self):
        # (start: redo's right + 14 = 598; full from 220, compact 124..219 at most 150, else none: NamLibrary.cs)
        start = 549 + 35 + 14
        full = place(VIEW, REDO, {'x': start + 230 + 12, 'y': 60, 'w': 100, 'h': 29})
        self.assertEqual((full['x'], full['w'], full['compact']), (start, 230, False))
        compact = place(VIEW, REDO, {'x': start + 200 + 12, 'y': 60, 'w': 100, 'h': 29})
        self.assertEqual((compact['x'], compact['w'], compact['compact']), (start + 50, 150, True))
        small = place(VIEW, REDO, {'x': start + 130 + 12, 'y': 60, 'w': 100, 'h': 29})
        self.assertEqual((small['x'], small['w'], small['compact']), (start, 130, True))
        self.assertFalse(place(VIEW, REDO, {'x': start + 123 + 12, 'y': 60, 'w': 100, 'h': 29})['visible'])

    def test_the_editors_own_right_edge_bounds_it_too(self):
        out = place({'x': 0, 'y': 52, 'w': 900, 'h': 730}, REDO, {'x': 2000, 'y': 60, 'w': 100, 'h': 29})
        self.assertEqual(out['x'] + out['w'], 900 - 10 - 12)

    def test_missing_or_broken_boxes_hide_it(self):
        tempo = {'x': 1100, 'y': 60, 'w': 100, 'h': 29}
        for args in [(None, REDO, tempo), (VIEW, None, tempo), (VIEW, REDO, None), (VIEW, {**REDO, 'w': 0}, tempo),
                     (VIEW, {**REDO, 'x': 'a'}, tempo)]:
            self.assertEqual(place(*args), {'visible': False, 'x': 0, 'y': 0, 'w': 0, 'h': 0, 'compact': False})

    def test_a_short_row_is_still_16_high(self):
        self.assertEqual(place(VIEW, {**REDO, 'h': 10}, {'x': 1100, 'y': 60, 'w': 100, 'h': 29})['h'], 16)


@unittest.skipUnless(NODE, 'Node is required')
class TheReader(unittest.TestCase):
    def test_the_controller_from_its_constructor_places_the_meter_in_window_points(self):
        out = run_js(r'''
installDspMeterPlaceMac({}, symbols);
timers[0].fn();
construct(controller);
timers[0].fn(); timers[0].fn();
console.log(JSON.stringify({ms: timers[0].ms, places: places(), words: sent.filter(m => m.stage === 'place').map(m => m.word)}));''')
        self.assertEqual(out['ms'], 500)
        hidden = {'type': 'dspMeterLayout', 'visible': False, 'x': 0, 'y': 0, 'w': 0, 'h': 0, 'compact': False}
        # (redo: 513 + 36 = 549 wide 35, at 52 + 8 = 60; tempo at 1100: the meter ends at 1088)
        self.assertEqual(out['places'], [hidden, {'type': 'dspMeterLayout', 'visible': True, 'x': 788, 'y': 60,
                                                  'w': 300, 'h': 29, 'compact': False}])
        self.assertEqual(out['words'], ['no-controller', 'placed'])

    def test_it_follows_the_row_and_says_each_change_once(self):
        out = run_js(r'''
installDspMeterPlaceMac({placeMs: 250}, symbols);
construct(controller);
timers[0].fn();
data(tempo).add(4).writeS32(900); data(tempo).add(12).writeS32(1000);   // (the window narrowed: the group moved)
timers[0].fn(); timers[0].fn();
console.log(JSON.stringify(places().map(p => [p.x, p.w])));''')
        self.assertEqual(out, [[788, 300], [598, 290]])

    def test_a_hidden_redo_or_row_hides_it(self):
        out = run_js(r'''
installDspMeterPlaceMac({}, symbols);
construct(controller);
timers[0].fn();
data(undoRow).add(0x82).writeU8(0); timers[0].fn();
data(undoRow).add(0x82).writeU8(1); timers[0].fn();
console.log(JSON.stringify(places().map(p => p.visible)));''')
        self.assertEqual(out, [True, False, True])

    def test_a_proxy_stands_for_the_widget_as_hx_edit_reads_it(self):
        # (GetAbsPos and IsVisible both follow the data block's +0x100 proxy)
        out = run_js(r'''
installDspMeterPlaceMac({}, symbols);
construct(controller);
const stand = widget(100, 10, 35, 29, root);
data(redo).add(0x100).writePointer(stand);
timers[0].fn();
data(stand).add(0x82).writeU8(0); timers[0].fn();
console.log(JSON.stringify(places().map(p => [p.visible, p.x])));''')
        # (redo now at 100,62 by its stand-in: the row starts at 149)
        self.assertEqual(out, [[True, 788], [False, 0]])

    def test_another_kind_of_object_or_a_missing_part_is_never_read_further(self):
        out = run_js(r'''
installDspMeterPlaceMac({}, symbols);
const words = () => sent.filter(m => m.stage === 'place').map(m => m.word);
const other = alloc(0x100); other.writePointer(tempoTable); construct(other); timers[0].fn();
construct(controller);
tempoController.writePointer(table); timers[0].fn();
tempoController.writePointer(tempoTable); controller.add(0xe8).writePointer(NULL); timers[0].fn();
controller.add(0xe8).writePointer(redo); tempoController.add(0x20).writePointer(NULL); timers[0].fn();
tempoController.add(0x20).writePointer(tempo); data(tempo).add(0x18).writePointer(new P(1 << 20)); timers[0].fn();   // (a parent outside memory)
console.log(JSON.stringify({words: words(), shown: places().filter(p => p.visible).length}));''')
        self.assertEqual(out['words'], ['controller-vtable-differs', 'no-tempo-controller', 'no-redo', 'no-tempo',
                                        'read-failed'])
        self.assertEqual(out['shown'], 0)

    def test_dispose_stops_it_and_lets_the_constructor_go(self):
        out = run_js(r'''
const reader = installDspMeterPlaceMac({}, symbols);
reader.dispose();
console.log(JSON.stringify([timers[0].on, hooks[0].on]));''')
        self.assertEqual(out, [False, False])


class TheEvidence(unittest.TestCase):
    def test_each_group_is_disassembly_and_names_hx_edits_symbols(self):
        groups = evidence()
        self.assertEqual(set(groups), {'controller', 'redo', 'tempo', 'tuner', 'shown', 'rect'})
        table = symbols()
        for name, (sure, rows) in groups.items():
            self.assertEqual(sure, 'disassembly', name)
            self.assertTrue(rows, name)
            for symbol, _, _, _ in rows:
                self.assertIn(symbol, table, name)
        for reference in re.findall(r"'(__Z[A-Za-z0-9_]+)(?:\+0x[0-9a-f]+)?'", MAC[MAC.index('MAC_DSP_PLACE_SYMBOLS'):
                                                                                     MAC.index('MAC_DSP_PLACE_LAYOUT')]):
            self.assertIn(reference, table)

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
        self.assertIn('controller: {root: 0x20, tempo: 0x90, redo: 0xe8}', MAC)
        self.assertIn('tempo: {root: 0x20}', MAC)
        self.assertIn('data: {rect: 0x4, parent: 0x18, shown: 0x82, proxy: 0x100}', MAC)

    def test_no_long_hex_address_in_the_script(self):
        self.assertFalse(re.findall(r'0x[0-9a-fA-F]{5,7}\b', MAC))

    @unittest.skipUnless(EDITOR_XML.exists(), 'HX Edit 3.82 for Mac is not installed')
    def test_the_row_in_editor_xml_is_redo_then_a_hidden_tuner_then_the_tempo_group(self):
        text = EDITOR_XML.read_text(encoding='utf-8')
        self.assertIn('id="redb"', text)
        tuner = text[text.index('id="tunb"'):text.index('</toggle_widget>', text.index('id="tunb"'))]
        self.assertIn('<visible>no</visible>', tuner)
        self.assertLess(text.index('id="tunb"'), text.index('id="tmvw"'))


class TheLauncherSide(unittest.TestCase):
    def meter(self):
        from classic_meter_macos import ClassicMeter
        posted, traced = [], []
        return ClassicMeter(posted.append, traced.append), posted, traced

    PLACE = {'type': 'dspMeterLayout', 'visible': True, 'x': 788, 'y': 60, 'w': 300, 'h': 29, 'compact': False}
    VIEWS = [{'load': 42, 'used': 27, 'budget': 75, 'level': 'green'}, None]

    def test_it_opens_once_a_place_and_a_reading_are_both_there(self):
        meter, posted, _ = self.meter()
        self.assertTrue(meter.receive(dict(self.PLACE)))
        self.assertEqual(posted, [])                          # (no reading: nothing over "No device connected")
        self.assertFalse(meter.receive({'type': 'dspLoad', 'dsp': self.VIEWS}))   # (the layouts get it too)
        self.assertEqual(posted, [{'pane': 'meter', 'type': 'open', 'session': 0,
                                   'bounds': {'visible': True, 'x': 788, 'y': 60, 'w': 300, 'h': 29, 'compact': False},
                                   'dsp': [{'used': 27.0, 'budget': 75.0, 'level': 'green'}, None]}])

    def test_figures_and_places_follow_and_the_floor_gone_hides_it(self):
        meter, posted, _ = self.meter()
        meter.receive({'type': 'dspLoad', 'dsp': self.VIEWS})
        meter.receive(dict(self.PLACE))
        meter.receive(dict(self.PLACE))                        # (the same place: nothing new)
        meter.receive({**self.PLACE, 'x': 640, 'w': 150, 'compact': True})
        meter.receive({'type': 'dspLoad', 'dsp': [None, None]})
        self.assertEqual([command['type'] for command in posted], ['open', 'bounds', 'dsp', 'bounds'])
        self.assertEqual(posted[1]['w'], 150)
        self.assertTrue(posted[1]['compact'])
        self.assertFalse(posted[3]['visible'])

    def test_only_in_classic(self):
        meter, posted, _ = self.meter()
        meter.receive({'type': 'dspLoad', 'dsp': self.VIEWS})
        meter.set_classic(False)
        meter.receive(dict(self.PLACE))
        self.assertEqual(posted, [])
        meter.set_classic(True)
        meter.set_classic(False)
        self.assertEqual([(c['type'], c.get('visible')) for c in posted], [('open', None), ('bounds', False)])

    def test_a_malformed_place_is_hidden_and_a_notice_shows_only_while_shown(self):
        meter, posted, _ = self.meter()
        meter.receive({'type': 'dspLoad', 'dsp': self.VIEWS})
        meter.receive({'type': 'dspNotice', 'text': 'early'})
        meter.receive(dict(self.PLACE))
        self.assertFalse(meter.receive({'type': 'dspNotice', 'text': 'DSP 1 has no room for a NAM block'}))
        meter.receive({**self.PLACE, 'w': True})
        meter.receive({'type': 'dspNotice', 'text': 'hidden'})
        self.assertEqual([(c['type'], c.get('text'), c.get('visible')) for c in posted],
                         [('open', None, None), ('notice', 'DSP 1 has no room for a NAM block', None),
                          ('bounds', None, False)])

    def test_the_panes_error_reopens_it_and_close_closes_it(self):
        meter, posted, traced = self.meter()
        meter.receive({'type': 'dspLoad', 'dsp': self.VIEWS})
        meter.receive(dict(self.PLACE))
        self.assertFalse(meter.receive({'type': 'paneEvent', 'event': {'session': 3, 'type': 'error'}}))
        self.assertTrue(meter.receive({'type': 'paneEvent', 'event': {'session': 0, 'type': 'error',
                                                                      'value': 'The HX Edit window is unavailable.'}}))
        meter.receive({'type': 'dspLoad', 'dsp': self.VIEWS})
        meter.close()
        meter.close()
        self.assertEqual([c['type'] for c in posted], ['open', 'open', 'close'])
        self.assertIn({'type': 'dspMeter', 'event': 'pane-error', 'error': 'The HX Edit window is unavailable.'}, traced)

    def layouts(self, settings):
        import workbench_macos

        class View:
            def __init__(self):
                self.page_ready = True

            def set_on(self, on):
                pass

            def show_look(self, settings):
                pass

            def receive(self, payload):
                return False

        said = []
        layouts = workbench_macos.MacLayouts(lambda kind, payload: None, View(), View(), trace=lambda line: None,
                                             load_settings=lambda: dict(settings),
                                             save_setting=lambda name, value: settings.__setitem__(name, value))
        layouts.on_classic = said.append
        return layouts, said

    def test_the_layouts_say_when_classic_shows(self):
        layouts, said = self.layouts({'workbench': False})
        self.assertTrue(layouts.classic_shown())
        layouts.menu('workbench')
        layouts.menu('focus')
        layouts.menu('classic')
        # (said again on every menu change; the meter acts on a change only)
        self.assertEqual([shown for index, shown in enumerate(said) if index == 0 or said[index - 1] != shown],
                         [False, True])

    def test_with_the_workbench_kept_classic_does_not_show_until_chosen(self):
        layouts, said = self.layouts({'workbench': True})
        self.assertFalse(layouts.classic_shown())            # (before start: the cover and Workbench come)
        self.assertTrue(layouts.start())
        layouts._cover_event({'event': 'shown'})
        layouts._cover_event({'event': 'off'})
        self.assertFalse(layouts.classic_shown())
        layouts.menu('classic')
        self.assertTrue(said[-1])
        self.assertNotIn(True, said[:-1])

    def launcher(self):
        spec = importlib.util.spec_from_file_location('mac_launcher_417', SRC / 'start-hx-edit-nam-macos.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_reader_is_installed_optionally_before_the_hold_is_released(self):
        launcher = self.launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        script = launcher.compose_script(scripts, {}, 0, {}, {})
        install = ("try { installDspMeterPlaceMac(); } catch (error) { "
                   "send({type: 'dspMeter', event: 'place-unavailable', error: String(error.message)}); }")
        self.assertIn(install, script)
        self.assertLess(script.index('function installDspMeterPlaceMac('), script.index(install))
        self.assertLess(script.index(install), script.index('releaseStartupHold();'))

    def test_the_launcher_routes_the_meter_first_and_closes_it(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('meter = ClassicMeter(lambda command: post(\'paneCommand\', command), record)', text)
        self.assertIn('layouts.on_classic = meter.set_classic', text)
        receive = text[text.index('def receive(event, _data):'):]
        self.assertLess(receive.index('if meter.receive(payload):'), receive.index('floor.receive(payload)'))
        self.assertIn('meter.close()', text)

    def test_the_build_ships_the_module(self):
        spec = importlib.util.spec_from_file_location('build_macos_417', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        self.assertIn('classic_meter_macos.py', build.ENTRY_MODULES)


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class TheMeterPane(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe = work / 'pane-host-macos.dylib', work / 'meter'
        common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', str(ROOT / 'tests' / 'pane_meter_probe.m'), '-o', str(probe)],
                       check=True, capture_output=True)
        run = subprocess.run([str(probe), str(dylib)], capture_output=True, text=True, timeout=60)
        if not run.stdout.strip():
            raise AssertionError(f'probe printed nothing (exit {run.returncode}): {run.stderr[-2000:]}')
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def test_a_row_29_points_tall_opens_where_it_was_asked_above_hx_edit(self):
        frame = self.result['opened']
        self.assertEqual((frame['x'], frame['w'], frame['h'], frame['hidden']), (560, 300, 29, False))
        self.assertEqual(frame['y'], 8 if self.result['flipped'] else 700 - 8 - 29)
        self.assertEqual(self.result['layer'], 1000)
        self.assertEqual(self.result['events'], [])

    def test_clicks_pass_to_hx_edit(self):
        self.assertTrue(self.result['passes'])

    def test_it_draws_bars_coloured_by_level_on_its_dark_ground(self):
        r = self.result
        back, track, green, yellow = r['back'], r['empty'], r['bar'], r['yellowBar']
        self.assertLess(sum(back), sum(track))                 # (Back 29 under Track 58)
        self.assertEqual(len(set(back)), 1)
        self.assertEqual(len(set(track)), 1)
        self.assertGreater(green[1], green[0])                 # (green: 92,184,92)
        self.assertGreater(green[1], green[2])
        self.assertGreater(yellow[0], yellow[2])               # (yellow: 222,182,64)
        self.assertGreater(yellow[1], yellow[2])
        self.assertEqual(r['secondBar'], green)                # (DSP 2 reported after the dsp command)

    def test_compact_notice_hidden_and_closed(self):
        r = self.result
        self.assertEqual((r['compact']['x'], r['compact']['w'], r['compact']['hidden']), (400, 140, False))
        self.assertEqual(r['compactBack'], r['back'])          # (no bars in the compact form)
        self.assertGreater(r['notice'][0], r['notice'][1])     # (the notice's 120,52,30)
        self.assertGreater(r['notice'][1], r['notice'][2])
        self.assertTrue(r['othersIgnored'])
        self.assertTrue(r['hidden'])
        self.assertTrue(r['closed'])

    def test_the_labels_are_windows_own(self):
        # (NamLibrary.cs DspMeter Label / CompactLabel)
        self.assertEqual(self.result['labels'], ['DSP 1  27/75', 'DSP 2  42.5/75', 'DSP 2  —', 'DSP1 36%',
                                                 'DSP2 —'])


if __name__ == '__main__':
    unittest.main()
