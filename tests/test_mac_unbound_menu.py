"""Mac slice 4-13: the Mac's Unbound menu gains what Windows' Classic "HX Unbound" button has and the Mac's shared code
already does (docs/MAC-PLAN.md, "Slice 4-13, scope"): NAM library…, Check Floor slots, Mark NAM slots (a tick, settings
"irNamDots", nam_view setIrDots) and Real gear names (a tick, 4-11). Not in it: the chain pictures (tone_view.js's drawing hooks:
new offsets). Floor look… over Classic came in slice 4-14 (tests/test_mac_floor_look_page.py)."""

import os
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench_macos  # noqa: E402
from test_mac_launcher import mac_launcher  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402
from test_mac_workbench_levels import LevelPreview  # noqa: E402

PANE = (SRC / 'pane_macos.js').read_text(encoding='utf-8')
TONE_JS = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
HOST = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
NODE = shutil.which('node')
ITEMS = [['workbench', 'Workbench'], ['focus', 'Focus Mode'], ['classic', 'Classic'], ['level', 'Level presets…'],
         ['-', ''], ['look', 'Floor look…'], ['library', 'NAM library…'], ['checkSlots', 'Check Floor slots'], ['-', ''],
         ['chainLarge', 'Larger gear pictures', 'tick'], ['realNames', 'Real gear names (next start)', 'tick'], ['-', ''],
         ['irDots', 'Classic: Mark NAM slots', 'tick'], ['chainArt', 'Classic: 3D pictures in the signal chain', 'tick'],
         ['chainNames', 'Classic: Block names under large pictures', 'tick'], ['chainGlow', 'Classic: Glow behind them', 'tick']]


def function(text, name):
    start = text.index(f'function {name}(')
    return text[start:text.index('\n}\n', start) + 3]


class Base(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__,
                                                  sleep=lambda _: None, run_apart=lambda run: run())

    def sent(self, kind):
        return [payload for k, payload in self.posted if k == kind]


class TheLauncher(Base):
    def test_the_menus_ticks_follow_the_settings(self):
        self.layouts.menu('classic')
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked'], {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False})
        self.settings.update(irNamDots=False, realNames=True)
        self.layouts.menu('workbench')
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked'], {'irDots': False, 'realNames': True, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False})
        self.assertEqual(self.sent('unboundMenu')[-1]['checked'], 'workbench')

    def test_mark_nam_slots_flips_the_setting_and_tells_the_script(self):
        self.layouts.menu('irDots')
        self.assertIs(self.settings['irNamDots'], False)                  # (on unless turned off: now off)
        self.assertEqual(self.sent('irDots'), [{'on': False}])
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked']['irDots'], False)
        self.layouts.menu('irDots')
        self.assertIs(self.settings['irNamDots'], True)
        self.assertEqual(self.sent('irDots'), [{'on': False}, {'on': True}])
        self.assertIn({'type': 'workbench', 'event': 'ir-dots', 'on': True}, self.traced)

    def test_check_floor_slots_from_the_menu_in_any_layout(self):
        self.layouts.menu('classic')
        self.layouts.menu('checkSlots')
        self.assertEqual(self.sent('checkSlots'), [{}])
        self.assertIn({'type': 'workbench', 'event': 'check-slots'}, self.traced)

    def test_real_gear_names_from_the_menu(self):
        self.layouts.menu('realNames')
        self.assertIs(self.settings['realNames'], True)
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked']['realNames'], True)

    def test_real_gear_names_from_the_workbench_ticks_the_menu_bar(self):
        self.layouts.menu('classic')
        self.layouts.workbench_action('menu', 'realNames')
        self.assertIs(self.settings['realNames'], True)
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked']['realNames'], True)

    def test_larger_gear_pictures_is_one_switch_for_classic_and_the_workbench(self):
        self.layouts.menu('classic')
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked']['chainLarge'], True)   # (on unless turned off)
        self.assertIs(self.layouts.options()['fillPictures'], True)
        self.layouts.workbench_action('fillPictures', False)                   # (the Workbench's menu)
        self.assertIs(self.settings['chainLarge'], False)
        self.assertEqual(self.sent('chainOption')[-1], {'name': 'chainLarge', 'on': False})
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked']['chainLarge'], False)
        self.assertIs(self.layouts.options()['fillPictures'], False)
        self.workbench.calls.clear()
        self.layouts.menu('chainLarge')                                         # (the menu bar's)
        self.assertIs(self.settings['chainLarge'], True)
        self.assertEqual(self.sent('chainOption')[-1], {'name': 'chainLarge', 'on': True})
        told = [call[1] for call in self.workbench.calls if call[0] == 'show_options']
        self.assertIs(told[-1]['fillPictures'], True)                          # (the Workbench's menu told at once)
        self.workbench.calls.clear()
        self.layouts.menu('chainGlow')                                          # (a Classic-only switch: not told)
        self.assertEqual([call for call in self.workbench.calls if call[0] == 'show_options'], [])
        self.assertNotIn('workbenchFillPictures', self.settings)

    def test_the_nam_library_opens_over_classic_as_all_captures(self):
        self.layouts.attach_preview(LevelPreview())
        self.layouts.menu('workbench')
        self.posted.clear()
        self.layouts.menu('library')
        self.assertFalse(self.layouts.workbench_on)
        self.assertEqual(self.sent('toneOpen'), [{'page': 'library'}])
        self.assertIs(self.settings.get('workbench'), True)               # (the layout kept is not changed)

    def test_without_the_preview_the_library_opens_nothing(self):
        self.layouts.menu('library')
        self.assertEqual(self.sent('toneOpen'), [])

    def test_an_unknown_name_does_nothing(self):
        for name in ('floorLook', 'chainArt', 'irdots', None, 7):
            self.layouts.menu(name)
        self.assertEqual(self.sent('irDots') + self.sent('checkSlots') + self.sent('toneOpen'), [])
        self.assertFalse({'irNamDots', 'realNames'} & set(self.settings))


class TheBridge(unittest.TestCase):
    def test_the_items(self):
        install = PANE[PANE.index('menuCommand({items: '):]
        install = install[:install.index('});') + 3]
        for name, title, *_ in ITEMS:
            if name != '-':
                self.assertIn(f"'{title}'", install)
        self.assertNotIn('chainOutline', install)                         # (4-15b: the sizes; outline, buttons are 4-15c)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_menu_is_made_with_them_and_ticks_pass_through(self):
        code = PANE + r"""
const calls = [], handlers = {};
const library = {getExportByName: name => name};
globalThis.Process = {getModuleByName: () => library};
globalThis.Memory = {allocUtf8String: text => ({text})};
globalThis.NativeCallback = function (fn) { return {fn}; };
globalThis.NativeFunction = function (name) {
  if (name === 'hx_nam_dispatch') return callback => callback.fn();
  if (name === 'hx_pane_window') return () => ({toNumber: () => 77});
  return (json, events) => calls.push([name, JSON.parse(json.text)]);
};
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = () => {};
installPaneHostMac();
handlers.unboundMenu({payload: {checked: 'classic', ticked: {irDots: true, realNames: false}}});
handlers.unboundMenu({payload: {ticked: {irDots: 'yes', realNames: false}}});
console.log(JSON.stringify(calls.filter(call => call[0] === 'hx_unbound_menu').map(call => call[1])));"""
        result = subprocess.run([NODE], input=code, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = json.loads(result.stdout)
        self.assertEqual(calls[0]['items'], ITEMS)
        self.assertEqual(calls[1], {'checked': 'classic', 'ticked': {'irDots': True, 'realNames': False}})
        self.assertEqual(calls[2], {'ticked': {'realNames': False}})          # (only booleans pass)


class TheScript(unittest.TestCase):
    def test_mark_nam_slots_is_answered_as_nam_sidebar_answers_it(self):
        body = function(TONE_JS, 'listenIrDotsMac')
        self.assertIn("recv('irDots'", body)
        self.assertIn('queueSidebarAction?.(() => view.setIrDots(on))', body)
        self.assertIsNone(re.search(r'0x[0-9a-fA-F]{5,7}\b', body))

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_each_message_is_queued_traced_and_listened_for_again(self):
        code = function(TONE_JS, 'listenIrDotsMac') + r"""
const handlers = {}, sent = [], set = [];
let room = true;
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = message => sent.push(message);
listenIrDotsMac({queueSidebarAction: fn => { if (!room) return false; fn(); return true; }, setIrDots: on => set.push(on)});
handlers.irDots({payload: {on: false}});
handlers.irDots({payload: {on: true}});
room = false;
handlers.irDots({payload: {on: 'yes'}});
console.log(JSON.stringify({set, sent}));"""
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(found['set'], [False, True])
        self.assertEqual(found['sent'], [{'type': 'toneTrace', 'reason': 'ir-dots', 'on': False, 'queued': True},
                                         {'type': 'toneTrace', 'reason': 'ir-dots', 'on': True, 'queued': True},
                                         {'type': 'toneTrace', 'reason': 'ir-dots', 'on': False, 'queued': False}])

    def compose(self, settings):
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        return launcher.compose_script(scripts, {}, 0, {}, launcher.view_options({}, settings))

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_launchers_script_listens_and_passes_the_setting(self):
        script = self.compose({})
        view, listen = script.index('namView = installNamView('), script.index('listenIrDotsMac(namView)')
        self.assertLess(view, listen)
        self.assertLess(listen, script.rindex('} finally {'))
        self.assertIn('"irDots": true', script[view:listen])
        self.assertIn('"irDots": false', self.compose({'irNamDots': False})[view - 200:])

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_view_options_keep_the_floors(self):
        launcher = mac_launcher()
        self.assertEqual(launcher.view_options({'nativeDiscovery': True}, {'irNamDots': False}),
                         {'nativeDiscovery': True, 'irDots': False, 'chainArt': False, 'chainLarge': True,
                          'chainNames': True, 'chainGlow': False, 'chainArtFiles': []})


HOST_PROBE = r'''#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
static NSMutableArray *events;
static void Event(const char *json) { [events addObject:[NSString stringWithUTF8String:json]]; }
static NSArray *State(void) {
    NSMutableArray *out = [NSMutableArray array];
    for (NSMenuItem *item in [NSApp.mainMenu itemWithTitle:@"Unbound"].submenu.itemArray)
        [out addObject:item.isSeparatorItem ? @"-" : [NSString stringWithFormat:@"%@=%ld%@", item.representedObject,
                                                       (long)item.state, item.tag ? @" tagged" : @""]];
    return out;
}
int main(int argc, char **argv) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        events = [NSMutableArray array];
        NSApp.mainMenu = [[NSMenu alloc] initWithTitle:@"Main"];
        [NSApp.mainMenu addItemWithTitle:@"HX Edit" action:nil keyEquivalent:@""];
        [NSApp.mainMenu addItemWithTitle:@"Help" action:nil keyEquivalent:@""];
        void (*menu)(const char *, void (*)(const char *)) =
            (void (*)(const char *, void (*)(const char *)))dlsym(dlopen(argv[1], RTLD_NOW), "hx_unbound_menu");
        menu(argv[2], Event);
        NSArray *made = State();
        menu("{\"checked\": \"classic\"}", Event);
        NSArray *checked = State();
        menu("{\"ticked\": {\"irDots\": false, \"realNames\": true, \"classic\": false}}", Event);
        NSArray *ticked = State();
        NSMenu *unbound = [NSApp.mainMenu itemWithTitle:@"Unbound"].submenu;
        [unbound performActionForItemAtIndex:[unbound indexOfItemWithRepresentedObject:@"irDots"]];
        NSDictionary *result = @{@"made": made, @"checked": checked, @"ticked": ticked, @"events": events};
        printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:result options:0 error:nil]
                                                encoding:NSUTF8StringEncoding].UTF8String);
    }
    return 0;
}
'''


@unittest.skipUnless(sys.platform == 'darwin' and Path('/usr/bin/clang').exists(), 'macOS compiler')
class TheHostRuns(unittest.TestCase):
    """pane_host_macos.m's Unbound menu in a throwaway app: separators, ticks of their own, the check among the rest."""
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe, source = work / 'pane-host-macos.dylib', work / 'probe', work / 'probe.m'
        source.write_text(HOST_PROBE, encoding='utf-8')
        common = ['/usr/bin/clang', '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', str(source), '-o', str(probe)], check=True, capture_output=True)
        made = json.dumps({'items': ITEMS, 'checked': 'workbench', 'ticked': {'irDots': True, 'realNames': False}})
        run = subprocess.run([str(probe), str(dylib), made], capture_output=True, text=True, timeout=60)
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def test_made_with_separators_and_ticks(self):
        self.assertEqual(self.result['made'], ['workbench=1', 'focus=0', 'classic=0', 'level=0', '-', 'look=0', 'library=0',
                                               'checkSlots=0', '-', 'chainLarge=0', 'realNames=0', '-', 'irDots=1', 'chainArt=0', 'chainNames=0', 'chainGlow=0'])

    def test_the_check_moves_among_the_layouts_and_leaves_the_ticks(self):
        self.assertEqual(self.result['checked'], ['workbench=0', 'focus=0', 'classic=1', 'level=0', '-', 'look=0', 'library=0',
                                                  'checkSlots=0', '-', 'chainLarge=0', 'realNames=0', '-', 'irDots=1', 'chainArt=0', 'chainNames=0', 'chainGlow=0'])

    def test_ticks_are_set_by_name_only_on_ticks(self):
        self.assertEqual(self.result['ticked'], ['workbench=0', 'focus=0', 'classic=1', 'level=0', '-', 'look=0', 'library=0',
                                                 'checkSlots=0', '-', 'chainLarge=0', 'realNames=1', '-', 'irDots=0', 'chainArt=0', 'chainNames=0', 'chainGlow=0'])

    def test_a_tick_is_chosen_as_any_item(self):
        self.assertEqual([json.loads(e) for e in self.result['events']], [{'type': 'menu', 'name': 'irDots'}])

    def test_no_item_carries_a_tag(self):
        # (Floor run s75: HX Edit 3.82 Mac answers a menu item by its tag; a tick tagged 1 opened HX Edit's About window
        # and its own action never ran. Every item keeps tag 0; the ticks are known by name.)
        for state in (self.result['made'], self.result['checked'], self.result['ticked']):
            self.assertFalse([entry for entry in state if 'tagged' in entry], state)
        body = HOST[HOST.index('@implementation HXUnboundMenu'):HOST.index('static HXUnboundMenu *unboundMenu;')]
        self.assertNotIn('.tag', body)

    def test_hx_edits_own_menus_are_never_touched(self):
        body = HOST[HOST.index('@implementation HXUnboundMenu'):HOST.index('static HXUnboundMenu *unboundMenu;')]
        self.assertNotIn('removeAllItems', body)
        self.assertIn('separatorItem', body)


if __name__ == '__main__':
    unittest.main()
