"""Mac phase 1, slice 5c-2: native.ui on macOS. window_host_macos.m (in pane-host-macos.dylib) sits on
-[NSApplication sendEvent:] as native_win.js sits on DispatchMessageW, and gives each event in HX Edit's XG coordinates
(-[XGView XGPointFromEvent:]); native_mac.js createNamViewMacUiCore turns it into the view's events. The probe runs the
real library in a throwaway app with an offscreen window that is never shown; no HX Edit. The Node replays drive the
core over a recorded host."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
HOST = (SRC / 'window_host_macos.m').read_text(encoding='utf-8')
CLANG = Path('/usr/bin/clang')
NODE = shutil.which('node')
ROBOTO = Path('/Applications/Line6/HX Edit.app/Contents/Resources/fonts/Roboto-Regular.ttf')


def run_probe(probe, dylib, early=False):
    args = [str(probe), str(dylib)] + ([str(ROBOTO)] if ROBOTO.exists() else [])
    env = {**os.environ, 'HX_PROBE_EARLY': '1' if early else '0'}
    run = subprocess.run(args, capture_output=True, text=True, timeout=60, env=env)
    if not run.stdout.strip():
        raise AssertionError(f'probe printed nothing (exit {run.returncode}): {run.stderr[-2000:]}')
    return json.loads(run.stdout.strip().splitlines()[-1]), run.returncode


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class WindowHostRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe = work / 'pane-host-macos.dylib', work / 'probe'
        common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'CoreText', '-framework', 'QuartzCore',
                        str(ROOT / 'tests' / 'window_host_probe.m'), '-o', str(probe)], check=True, capture_output=True)
        cls.result, cls.exit = run_probe(probe, dylib)
        cls.early, cls.earlyExit = run_probe(probe, dylib, early=True)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def entered(self, key):
        return self.entered_in(self.result, key)

    @staticmethod
    def entered_in(result, key):
        return [(e['type'], e['clicks'], e['x'], e['y']) for e in result[key] if e['phase'] == 0]

    def test_a_posted_click_arrives_at_the_point_it_was_posted_to(self):
        self.assertEqual(self.exit, 0, self.result)
        self.assertEqual(self.result['installed'], 1)
        self.assertEqual(self.result['posted'], 1)
        # a move, a press (clickCount 1) and a release, each at XG (40, 30) by HX Edit's own rule, each in our window
        self.assertEqual(self.entered('click'), [(5, 0, 40, 30), (1, 1, 40, 30), (2, 1, 40, 30)])
        self.assertTrue(all(e['ours'] for e in self.result['click']))

    def test_a_handler_set_before_the_app_exists_still_gets_the_events(self):
        # Slice 6b (Floor, 2026-12-07): the hooks install under the start-up hold (5f-3), from Frida's thread, before
        # NSApplicationMain has made NSApp; the host then gave up (installed 0, no sendEvent: taken) and no mouse event
        # ever reached the view. The host takes sendEvent: once the app finishes launching.
        self.assertEqual(self.earlyExit, 0, self.early)
        self.assertFalse(self.early['appBeforeHandler'])
        self.assertEqual(self.early['installed'], 1)
        self.assertEqual(self.entered_in(self.early, 'click'), [(5, 0, 40, 30), (1, 1, 40, 30), (2, 1, 40, 30)])
        self.assertEqual(self.early['clickReached'], [1, 2])
        self.assertEqual(self.entered_in(self.early, 'swallowed'), [(5, 0, 7, 150), (1, 1, 7, 150), (2, 1, 7, 150)])
        self.assertEqual(self.early['swallowedReached'], [2])

    def test_every_event_is_entered_then_left(self):
        phases = [e['phase'] for e in self.result['click']]
        self.assertEqual(phases, [0, 1] * 3)

    def test_a_posted_click_reaches_hx_edits_view(self):
        self.assertEqual(self.result['clickHits'], ['XGView', 'XGView'])

    def test_a_posted_click_reaches_hx_edits_view_under_a_pane(self):
        # (slice 3-6: the Workbench's chain clicks and the TONE3000 steering, posted over the chain while a pane of ours
        # covers it; Floor run 4 of docs/MAC-PLAN.md slice 3-6)
        self.assertTrue(self.result['paneClass'])
        self.assertEqual(self.result['underPane'], ['XGView', 'XGView'])
        # the hooks see it as before (first, at the same point) and HX Edit's own sendEvent: still gets it
        self.assertEqual([(e['type'], e['clicks'], e['x'], e['y']) for e in self.result['underPaneSeen'] if e['phase'] == 0],
                         [(5, 0, 40, 30), (1, 1, 40, 30), (2, 1, 40, 30)])
        self.assertEqual(self.result['underPaneReached'], [1, 2])

    def test_the_users_own_click_over_a_pane_reaches_the_pane(self):
        self.assertEqual(self.result['userOverPane'], ['HXPaneView', 'HXPaneView'])

    def test_the_hooks_never_take_the_users_own_press_over_a_pane(self):
        # (Floor run s49: the Workbench's Close buttons sat on HX Edit's sidebar edge under the pane; nam_view.js took
        # the press for a sidebar resize. Windows' panes are windows of their own: HX Edit's hooks never see them.)
        self.assertEqual(self.result['userOverPaneSwallowing'], ['HXPaneView', 'HXPaneView'])
        self.assertEqual([e for e in self.result['userOverPaneSeen'] if e['type'] in (1, 2)], [])

    def test_the_resize_cursor_is_never_set_while_the_users_pointer_is_on_a_pane(self):
        # (the known gap after d9831a1: nam_view.js asks for it on a move along HX Edit's sidebar edge under the
        # Workbench; on Windows those moves never reach HX Edit's hooks. Moves still reach them, for the window.)
        self.assertEqual([e['type'] for e in self.result['moveOverPaneSeen'] if e['phase'] == 0], [5])
        self.assertFalse(self.result['resizeOverPane'])
        self.assertTrue(self.result['resizeOffPane'])

    def test_a_swallowed_event_never_reaches_the_app(self):
        self.assertEqual(self.result['clickReached'], [1, 2])          # (the app's own sendEvent:, past the host)
        self.assertEqual(self.entered('swallowed'), [(5, 0, 7, 150), (1, 1, 7, 150), (2, 1, 7, 150)])
        self.assertEqual(self.result['swallowedReached'], [2])         # the press swallowed, the release not
        self.assertEqual([e['phase'] for e in self.result['swallowed']], [0, 1] * 3)   # (left even when swallowed)

    def test_a_key_press_says_its_character_its_modifiers_and_whether_a_pane_has_the_keyboard(self):
        COMMAND, SHIFT, OPTION, CONTROL, REPEAT, PANE = 1, 2, 4, 8, 16, 32
        keys = [(e['keyCode'], chr(e['character']) if e['character'] else '', e['keyFlags'])
                for e in self.result['keys'] if e['phase'] == 0]
        self.assertEqual(keys, [(6, 'z', COMMAND | SHIFT), (16, 'y', COMMAND), (16, 'y', COMMAND | REPEAT),
                                (6, 'z', OPTION | CONTROL), (53, '\x1b', 0)])
        self.assertTrue(all(e['time'] > 0 for e in self.result['keys']))
        self.assertEqual(self.result['keysReached'], 5)
        # in a pane: still seen (nam_view.js's Escape), and said to be there
        self.assertTrue(self.result['paneFocused'])
        self.assertEqual([(e['keyCode'], e['keyFlags']) for e in self.result['paneKeys'] if e['phase'] == 0],
                         [(6, COMMAND | SHIFT | PANE)])

    def test_a_swallowed_key_never_reaches_the_app(self):
        self.assertEqual(len([e for e in self.result['swallowedKey'] if e['phase'] == 0]), 1)
        self.assertEqual(self.result['swallowedKeyReached'], 0)

    def test_a_wake_is_seen_by_the_handler_only(self):
        self.assertEqual(self.result['woke'], 1)
        self.assertEqual(self.entered('wake'), [(0x100, 0, 0, 0)])
        self.assertEqual(self.result['wakeReached'], [])

    def test_resize_and_close_arrive_as_events_of_the_window(self):
        self.assertEqual(self.entered('resize'), [(0x101, 0, 0, 0)])
        self.assertIn((0x104, 0, 0, 0), self.entered('close'))
        self.assertTrue(all(e['ours'] for e in self.result['resize'] + self.result['close']))

    def test_window_info_knows_its_windows_only(self):
        self.assertEqual(self.result['info'] & (1 | 2 | 16), 1 | 16)    # ours, no parent, an XGView content
        self.assertEqual(self.result['size'], [300, 200])
        self.assertEqual(self.result['stranger'], 0)                   # a pointer that is no window is never messaged

    def test_pixels_read_the_layer_tree_top_left_first(self):
        green, red, outside = self.result['pixels']
        self.assertEqual(green, [0, 255, 0])                           # the top-left corner layer
        self.assertEqual(red, [255, 0, 0])
        self.assertIsNone(outside)

    def test_text_width_is_the_family_asked_for_or_nothing(self):
        self.assertEqual(self.result['missing'], -1)
        if 'roboto' not in self.result:
            self.skipTest('HX Edit 3.82 for Mac is not installed (its Roboto)')
        self.assertTrue(self.result['registered'])
        self.assertGreater(self.result['roboto'], 40)
        self.assertGreater(self.result['robotoLonger'], 2 * self.result['roboto'])

    def test_a_question_off_the_main_thread_answers_no_without_showing(self):
        self.assertEqual(self.result['offMainQuestion'], 0)

    def test_repaint_and_cursor(self):
        self.assertEqual(self.result['repaint'], 1)
        self.assertEqual(self.result['cursor'], 1)


class TheHostReadsAsHxEdit(unittest.TestCase):
    def test_the_point_rule_is_hx_edits(self):
        self.assertIn('*x = (int32_t)(local.x - 1);', HOST)
        self.assertIn('*y = (int32_t)(view.frame.size.height - local.y - 2);', HOST)
        self.assertIn('NSMakePoint(x + 1.5, view.frame.size.height - y - 2.5)', HOST)   # (its inverse, mid-pixel)

    def test_the_event_layout_is_the_one_the_hooks_read(self):
        self.assertIn('const MAC_UI_EVENT = {type: 0, clickCount: 4, keyCode: 8, buttons: 0xc, x: 0x10, y: 0x14, window: 0x18,\n'
                      '  character: 0x20, keyFlags: 0x24, time: 0x28};', MAC)
        self.assertIn('const MAC_UI_KEY = {command: 1, shift: 2, option: 4, control: 8, repeat: 16, pane: 32};', MAC)
        for field in ('int32_t type;', 'int32_t clickCount;', 'int32_t keyCode;', 'int32_t buttons;', 'int32_t x, y;', 'void *window;',
                      'int32_t character;', 'int32_t keyFlags;', 'double time;'):
            self.assertIn(field, HOST)
        for kind, value in (('WAKE', '0x100'), ('SIZE', '0x101'), ('RESIGN_KEY', '0x102'), ('RESIGN_APP', '0x103'), ('CLOSE', '0x104')):
            self.assertIn(f'HXUI_{kind} = {value}', HOST)
        for flag, value in (('COMMAND', 1), ('SHIFT', 2), ('OPTION', 4), ('CONTROL', 8), ('REPEAT', 16), ('PANE', 32)):
            self.assertIn(f'HXUI_KEY_{flag} = {value}', HOST)

    def test_the_font_is_asked_for_as_hx_edit_asks(self):
        self.assertIn('fontWithFamily:@(family) traits:0 weight:5 size:size', HOST)
        self.assertIn("const MAC_UI_FONT = {family: 'Roboto', size: 12};", MAC)


@unittest.skipUnless(NODE, 'Node is required to load native_mac.js')
class TheViewsEvents(unittest.TestCase):
    def run_ui(self, body):
        script = MAC.replace('const macSymbols = createMacSymbols();', '') + r'''
class P {
  constructor(n) { this.n = n; }
  equals(o) { return !!o && o.n === this.n; } isNull() { return this.n === 0; }
}
const NULL = new P(0), main = new P(0x10), pane = new P(0x20), small = new P(0x30), child = new P(0x40);
const windows = new Map([[0x10, {flags: 1 | 4 | 8 | 16, w: 1200, h: 800}], [0x20, {flags: 1 | 4 | 8, w: 1200, h: 800}],
                         [0x30, {flags: 1 | 4 | 8 | 16, w: 300, h: 200}], [0x40, {flags: 1 | 2 | 8 | 16, w: 1200, h: 800}]]);
const calls = [];
let dispatch = null, active = main;
const host = {
  NULL,
  setHandler(fn) { dispatch = fn; calls.push(['setHandler']); return true; },
  windowInfo: w => windows.get(w.n) || null,
  activeWindow: () => active,
  postClick: (w, x, y) => calls.push(['postClick', w.n, x, y]),
  wake: w => calls.push(['wake', w.n]),
  repaint: w => calls.push(['repaint', w.n]),
  pixel: (w, x, y) => (x < 100 ? [x, y, 0] : null),
  cursor: w => ({x: 5, y: 6}),
  resizeCursor: () => calls.push(['cursor']),
  textWidth: (family, text, size) => (family === 'Roboto' && size === 12 ? text.length * 6.25 : -1),
  alert: (title, text, question) => { calls.push(['alert', title, text, question]); return question; },
};
const ui = createNamViewMacUiCore(host);
const K = MAC_UI_KIND;
const raw = (type, extra = {}) => ({type, clickCount: 0, keyCode: 0, buttons: 0, x: 0, y: 0, window: main, ...extra});
const result = {};
''' + body + '\nconsole.log(JSON.stringify(result));\n'
        run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout.strip().splitlines()[-1])

    def test_the_view_gets_the_windows_names_for_each_event(self):
        out = self.run_ui(r'''
const seen = [];
ui.onEvent({onEnter(e) { seen.push([e.code, e.wparam, e.x, e.y, e.window.n]); }});
const E = ui.EVENTS, name = code => Object.keys(E).find(k => E[k] === code) || code;
for (const r of [raw(K.leftDown, {clickCount: 1, x: 3, y: 4}), raw(K.leftUp, {clickCount: 1}), raw(K.leftDown, {clickCount: 2}),
                 raw(K.leftDown, {clickCount: 3}), raw(K.rightDown, {clickCount: 1}), raw(K.rightDown, {clickCount: 2}),
                 raw(K.rightUp), raw(K.mouseMoved), raw(K.leftDragged, {buttons: 1}), raw(K.rightDragged, {buttons: 2}),
                 raw(K.keyDown, {keyCode: 53}), raw(K.wake), raw(K.size), raw(K.resignKey), raw(K.resignApp), raw(K.close),
                 raw(99)]) {
  dispatch(0, r); dispatch(1, r);
}
result.seen = seen.map(([code, ...rest]) => [name(code), ...rest]);
result.escape = ui.ESCAPE;
result.distinct = new Set(Object.values(E)).size === Object.keys(E).length && !Object.values(E).includes(0);
result.names = Object.keys(E);
''')
        self.assertEqual(out['seen'], [
            ['leftDown', 1, 3, 4, 0x10], ['leftUp', 0, 0, 0, 0x10], ['leftDouble', 1, 0, 0, 0x10], ['leftDown', 1, 0, 0, 0x10],
            ['rightDown', 2, 0, 0, 0x10], ['rightDouble', 2, 0, 0, 0x10], ['rightUp', 0, 0, 0, 0x10],
            ['mouseMove', 0, 0, 0, 0x10], ['mouseMove', 1, 0, 0, 0x10], ['mouseMove', 2, 0, 0, 0x10],
            ['keyDown', 53, 0, 0, 0x10], [0, 0, 0, 0, 0x10], ['size', 0, 0, 0, 0x10], ['activate', 0, 0, 0, 0x10],
            ['activateApp', 0, 0, 0, 0x10], ['destroy', 0, 0, 0, 0x10]])            # (an unknown kind reaches no one)
        self.assertEqual(out['escape'], 53)
        self.assertTrue(out['distinct'])
        win = WIN[WIN.index('const EVENTS = {'):WIN.index('const ESCAPE')]
        import re
        self.assertEqual(set(out['names']), set(re.findall(r'(\w+): (?:0x[0-9a-f]+|\d+)', win)))

    def test_a_key_press_carries_its_character_and_modifiers(self):
        out = self.run_ui(r'''
const seen = [];
ui.onEvent({onEnter(e) { seen.push(e.key); }});
for (const r of [raw(K.keyDown, {keyCode: 6, character: 0x7a, keyFlags: 1 | 2 | 32, time: 12.5}),
                 raw(K.keyDown, {keyCode: 16, character: 0x79, keyFlags: 4 | 8 | 16, time: 13}), raw(K.leftDown, {clickCount: 1})]) {
  dispatch(0, r); dispatch(1, r);
}
result.seen = seen;
''')
        self.assertEqual(out['seen'], [
            {'character': 'z', 'command': True, 'shift': True, 'option': False, 'control': False, 'repeat': False, 'pane': True, 'time': 12500},
            {'character': 'y', 'command': False, 'shift': False, 'option': True, 'control': True, 'repeat': True, 'pane': False, 'time': 13000},
            None])

    def test_each_listener_keeps_its_own_this_from_enter_to_leave_and_nesting_unwinds(self):
        out = self.run_ui(r'''
const log = [];
ui.onEvent({onEnter(e) { this.mark = 'a' + e.code; }, onLeave() { log.push(this.mark); }});
ui.onEvent({onEnter(e) { this.mark = 'b' + e.code; if (e.code === 1) { dispatch(0, raw(K.keyDown, {keyCode: 7})); dispatch(1, null); } },
            onLeave() { log.push(this.mark); }});
dispatch(0, raw(K.leftDown, {clickCount: 1})); dispatch(1, null);
result.log = log;
result.installs = calls.filter(c => c[0] === 'setHandler').length;
''')
        self.assertEqual(out['log'], ['a10', 'b10', 'a1', 'b1'])
        self.assertEqual(out['installs'], 1)

    def test_a_swallow_hides_the_event_from_the_rest_and_is_answered(self):
        out = self.run_ui(r'''
const codes = [];
ui.onEvent({onEnter(e) { if (e.code === 1) e.swallow(); }});
ui.onEvent({onEnter(e) { codes.push(e.code); }});
ui.onEvent({onEnter() { throw new Error('a listener that fails'); }});
const errors = []; console.error = text => errors.push(String(text).split('\n')[0]);
result.down = dispatch(0, raw(K.leftDown, {clickCount: 1})); dispatch(1, null);
result.up = dispatch(0, raw(K.leftUp)); dispatch(1, null);
result.codes = codes; result.errors = errors;
''')
        self.assertTrue(out['down'])
        self.assertFalse(out['up'])
        self.assertEqual(out['codes'], [0, 2])
        self.assertEqual(out['errors'], ['native.ui onEnter: Error: a listener that fails'] * 2)

    def test_windows_are_hx_edits_only_with_an_xgview_and_no_parent(self):
        out = self.run_ui(r'''
result.main = [ui.isRoot(main), ui.isMainWindow(main, 1000), ui.editorRoot(main, 1000, 700) === main];
result.pane = [ui.isRoot(pane), ui.isMainWindow(pane, 1000), ui.editorRoot(pane, 1000, 700)];
result.small = [ui.isMainWindow(small, 1000), ui.editorRoot(small, 1000, 700)];
result.child = [ui.isRoot(child), ui.isMainWindow(child, 1000), ui.editorRoot(child, 1000, 700)];
result.unknown = [ui.isRoot(new P(0x99)), ui.isRoot(NULL), ui.cursorIn(new P(0x99)), ui.pixels(new P(0x99), [[1, 1]])];
result.active = ui.activeEditorWindow(1000, 700).n;
active = pane; result.activePane = ui.activeEditorWindow(1000, 700).n;
''')
        self.assertEqual(out['main'], [True, True, True])
        self.assertEqual(out['pane'], [True, False, None])
        self.assertEqual(out['small'], [False, None])
        self.assertEqual(out['child'], [False, False, None])
        self.assertEqual(out['unknown'], [False, False, None, None])
        self.assertEqual(out['active'], 0x10)
        self.assertEqual(out['activePane'], 0)

    def test_capture_is_one_claim_at_a_time_and_a_close_gives_it_up(self):
        out = self.run_ui(r'''
ui.onEvent({});
result.take = [ui.takeCapture(main), ui.hasCapture(main), ui.takeCapture(small), ui.takeCapture(main)];
ui.releaseCapture(); result.released = ui.hasCapture(main);
ui.takeCapture(main); dispatch(0, raw(K.close, {window: main})); dispatch(1, null);
result.closed = ui.hasCapture(main);
result.unknown = ui.takeCapture(new P(0x99));
''')
        self.assertEqual(out['take'], [True, True, False, True])
        self.assertFalse(out['released'])
        self.assertFalse(out['closed'])
        self.assertFalse(out['unknown'])

    def test_the_calls_pass_to_the_host(self):
        out = self.run_ui(r'''
ui.postClick(main, 40, 30); ui.wake(main); ui.repaintWindow(main); ui.showResizeCursor();
result.pixels = ui.pixels(main, [[1, 2], [200, 2]]);
result.cursor = ui.cursorIn(main);
result.width = ui.textWidth('Clean Amp');
result.yes = ui.confirm('IR slot in use', 'Clear anyway?');
result.alert = ui.alert('IR slot protection', 'Nothing was deleted.') === undefined;
result.calls = calls;
''')
        self.assertEqual(out['pixels'], [[1, 2, 0], None])
        self.assertEqual(out['cursor'], {'x': 5, 'y': 6})
        self.assertEqual(out['width'], 57)                               # 9 x 6.25 = 56.25, rounded up
        self.assertTrue(out['yes'])
        self.assertTrue(out['alert'])                                   # (a notice answers nothing)
        self.assertEqual(out['calls'], [['postClick', 0x10, 40, 30], ['wake', 0x10], ['repaint', 0x10], ['cursor'],
                                        ['alert', 'IR slot in use', 'Clear anyway?', True],
                                        ['alert', 'IR slot protection', 'Nothing was deleted.', False]])

    def test_the_ui_has_every_member_of_the_windows_one(self):
        out = self.run_ui(r'''result.keys = Object.keys(ui);''')
        import re
        body = WIN[WIN.index('function createNamViewWindowsUi()'):]
        body = body[body.index('  return {'):body.index('\n  };\n')]
        win = set(re.findall(r'^    (\w+)(?:\(|: |,)', body, re.M)) | {'EVENTS', 'ESCAPE'}
        self.assertEqual(set(out['keys']), win)

    def test_the_adapter_makes_the_ui_only_when_asked_and_says_it_is_complete(self):
        out = self.run_ui(r'''
globalThis.Interceptor = {attach() { return {detach() {}}; }, replace() {}};
globalThis.NativeFunction = function () { return () => new P(0); };
globalThis.NativeCallback = function () { return {}; };
const asked = [];
globalThis.Process = {getModuleByName(name) { asked.push(name); throw new Error('not loaded here'); }};
const native = createNamViewNativeMac({at: () => new P(0x1000)});
result.complete = native.complete;
result.before = asked.length;
try { native.ui; } catch (error) { result.error = error.message; }
result.asked = asked;
''')
        self.assertTrue(out['complete'])
        self.assertEqual(out['before'], 0)
        self.assertEqual(out['asked'], ['pane-host-macos.dylib'])


if __name__ == '__main__':
    unittest.main()
