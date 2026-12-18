"""Mac slice 4-10: the Workbench's own Save button and the Presets view's Export preset / Export setlist, as Windows has
them (docs/MAC-PLAN.md, "Slice 4-10, scope").

Windows' pane process answers the page's "save" and "export" itself (focus_view.cs: Ctrl+S typed into HX Edit, File ›
Export Preset / Export Setlist posted as its menu posts them). On the Mac the launcher posts "editorMenu" {item} to the
script, pane_macos.js runs pane_host_macos.m's hx_editor_menu on HX Edit's main thread, and that sends HX Edit's own File
menu item (found by its title, HX Edit 3.82 Mac's MainMenu.nib and s68's reading) from the main run loop."""

from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench_macos  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402

PANE_JS = (SRC / 'pane_macos.js').read_text(encoding='utf-8')
HOST = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
NODE = shutil.which('node')


class Base(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced = [], []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.layouts.menu('workbench')
        self.posted.clear()

    def asked(self):
        return [payload for kind, payload in self.posted if kind == 'editorMenu']

    def notices(self, view=None):
        return [call[1] for call in (view or self.workbench).calls if call[0] == 'notice']


class TheLauncher(Base):
    def test_save_asks_hx_edits_own_save_preset(self):
        self.layouts.workbench_action('save', None)
        self.assertEqual(self.asked(), [{'item': 'save'}])
        self.assertEqual(self.notices(), [])                                  # (no "not on the Mac yet")

    def test_export_asks_hx_edits_own_export_preset_or_setlist(self):
        self.layouts.workbench_action('export', 'preset')
        self.layouts.workbench_action('export', 'setlist')
        self.assertEqual(self.asked(), [{'item': 'preset'}, {'item': 'setlist'}])
        self.assertEqual(self.notices(), [])

    def test_any_other_export_asks_nothing(self):
        # (focus_view.cs: only its Exports table's two; anything else is not sent)
        for value in ('bundle', 'save', None, {}, ['preset'], 7, 'Preset'):
            self.layouts.workbench_action('export', value)
        self.assertEqual(self.asked(), [])
        self.assertEqual(self.notices(), [])

    def test_out_of_sight_nothing_is_asked(self):
        self.layouts.menu('classic')
        self.posted.clear()
        self.layouts.workbench_action('save', None)
        self.layouts.workbench_action('export', 'preset')
        self.assertEqual(self.asked(), [])

    def test_focus_mode_is_answered_as_one_pane_process_answers_both_on_windows(self):
        self.layouts.menu('focus')
        self.posted.clear()
        self.layouts.focus_action('save', None)
        self.layouts.focus_action('export', 'setlist')
        self.assertEqual(self.asked(), [{'item': 'save'}, {'item': 'setlist'}])
        self.assertEqual(self.notices(self.focus), [])

    def test_save_and_export_are_on_the_mac_now(self):
        self.assertEqual(workbench_macos.NOT_ON_MAC, {'tool', 'menuBar'})


class TheAnswer(Base):
    def test_how_it_was_sent_is_traced(self):
        self.assertTrue(self.layouts.receive({'type': 'editorMenu', 'item': 'save', 'how': 'menu'}))
        self.assertIn({'type': 'workbench', 'event': 'editor-menu', 'item': 'save', 'how': 'menu'}, self.traced)
        self.assertEqual(self.notices(), [])

    def test_an_item_hx_edit_does_not_offer_now_is_said(self):
        self.layouts.receive({'type': 'editorMenu', 'item': 'preset', 'how': 'disabled'})
        self.layouts.receive({'type': 'editorMenu', 'item': 'setlist', 'how': 'missing'})
        self.layouts.receive({'type': 'editorMenu', 'item': 'save', 'how': 'disabled'})
        self.assertEqual(self.notices(), ["HX Edit's File › Export Preset... is not available right now.",
                                          "HX Edit's File › Export Setlist... is not available right now.",
                                          "HX Edit's File › Save Preset is not available right now."])
        self.assertIn({'type': 'workbench', 'event': 'editor-menu', 'item': 'setlist', 'how': 'missing'}, self.traced)

    def test_a_strange_answer_is_traced_and_says_nothing(self):
        self.assertTrue(self.layouts.receive({'type': 'editorMenu', 'item': 'other' * 20, 'how': 7}))
        self.assertEqual(self.notices(), [])
        self.assertEqual(self.traced[-1]['event'], 'editor-menu')
        self.assertLessEqual(len(self.traced[-1]['item']), 16)


class TheScript(unittest.TestCase):
    def test_the_script_runs_hx_editor_menu_on_the_main_thread(self):
        self.assertIn("new NativeFunction(library.getExportByName('hx_editor_menu'), 'long', ['pointer'])", PANE_JS)
        listen = PANE_JS[PANE_JS.index('function listenEditorMenu('):]
        listen = listen[:listen.index('\n  }\n')]
        self.assertIn("recv('editorMenu'", listen)
        self.assertIn('onMain(() => ', listen)
        self.assertIn("send({type: 'editorMenu'", listen)
        tail = PANE_JS[PANE_JS.rindex('  listenPanes();\n'):PANE_JS.rindex('  return {paneCommand')]
        self.assertIn('  listenEditorMenu();\n', tail)   # (started at install)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_only_the_three_items_are_asked_and_the_answer_says_how(self):
        code = PANE_JS + r"""
const calls = [], handlers = {}, sent = [];
const library = {getExportByName: name => name};
globalThis.Process = {getModuleByName: () => library};
globalThis.Memory = {allocUtf8String: text => ({text})};
globalThis.NativeCallback = function (fn) { return {fn}; };
let onMain = 0;
const answers = [1, -1, 0];
globalThis.NativeFunction = function (name) {
  if (name === 'hx_nam_dispatch') return callback => { onMain += 1; callback.fn(); onMain -= 1; };
  if (name === 'hx_pane_window') return () => ({toNumber: () => 77});
  if (name === 'hx_editor_menu') return item => { calls.push([item.text, onMain]); return answers.shift(); };
  return () => {};
};
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = message => sent.push(message);
installPaneHostMac();
for (const payload of [{item: 'save'}, {item: 'preset'}, {item: 'setlist'}, {item: 'bundle'}, {}, null, {item: 7}])
  handlers.editorMenu({payload});
console.log(JSON.stringify({calls, sent}));"""
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(found['calls'], [['save', 1], ['preset', 1], ['setlist', 1]])
        self.assertEqual(found['sent'], [{'type': 'editorMenu', 'item': 'save', 'how': 'menu'},
                                         {'type': 'editorMenu', 'item': 'preset', 'how': 'disabled'},
                                         {'type': 'editorMenu', 'item': 'setlist', 'how': 'missing'}])


class TheHost(unittest.TestCase):
    def body(self):
        body = HOST[HOST.index('long hx_editor_menu(const char *item) {'):]
        return body[:body.index('\n}\n')]

    def test_hx_edits_own_file_menu_titles(self):
        # (HX Edit 3.82 Mac's MainMenu.nib and s68's live File menu: MAC-PLAN.md, "Slice 4-10, scope")
        for piece in ('@"File"', '@"Save Preset"', '@"Export Preset..."', '@"Export Setlist..."'):
            self.assertIn(piece, HOST)

    def test_sent_as_the_menu_sends_it_from_the_run_loop_after_validation(self):
        body = self.body()
        self.assertIn('[file update]', body)
        self.assertIn('isEnabled', body)
        self.assertIn('performActionForItemAtIndex:', body)
        self.assertIn('CFRunLoopPerformBlock(CFRunLoopGetMain(), kCFRunLoopDefaultMode', body)
        for word in ('NSAppleScript', 'AppleEvent', 'CGEventPost', 'CGEventCreateKeyboardEvent', 'postEvent'):
            self.assertNotIn(word, body)


PROBE = r'''#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
@interface ProbeApp : NSApplication
@property (strong) NSMutableArray *seen;
@end
@implementation ProbeApp
- (void)savePreset:(id)sender { [self.seen addObject:[@"save:" stringByAppendingString:[sender title]]]; }
- (void)exportPreset:(id)sender { [self.seen addObject:[@"preset:" stringByAppendingString:[sender title]]]; }
- (void)exportSetlist:(id)sender { [self.seen addObject:@"setlist"]; }
- (void)decoy:(id)sender { [self.seen addObject:@"decoy"]; }
- (BOOL)validateMenuItem:(NSMenuItem *)item { return item.action != @selector(exportSetlist:); }
@end
int main(int argc, char **argv) {
    @autoreleasepool {
        ProbeApp *app = (ProbeApp *)[ProbeApp sharedApplication];
        app.seen = [NSMutableArray array];
        long (*menu)(const char *) = (long (*)(const char *))dlsym(dlopen(argv[1], RTLD_NOW), "hx_editor_menu");
        NSMutableArray *how = [NSMutableArray array];
        [how addObject:@(menu("save"))];                       // (no menu bar yet)
        NSMenu *bar = [[NSMenu alloc] init];
        NSMenuItem *appItem = [bar addItemWithTitle:@"" action:nil keyEquivalent:@""];
        appItem.submenu = [[NSMenu alloc] initWithTitle:@"Probe"];
        NSMenuItem *otherItem = [bar addItemWithTitle:@"Other" action:nil keyEquivalent:@""];
        otherItem.submenu = [[NSMenu alloc] initWithTitle:@"Other"];
        [otherItem.submenu addItemWithTitle:@"Save Preset" action:@selector(decoy:) keyEquivalent:@""];
        NSMenuItem *fileItem = [bar addItemWithTitle:@"File" action:nil keyEquivalent:@""];
        NSMenu *file = [[NSMenu alloc] initWithTitle:@"File"];
        [file addItemWithTitle:@"Save Preset" action:@selector(savePreset:) keyEquivalent:@"s"];
        [file addItemWithTitle:@"Export Preset..." action:@selector(exportPreset:) keyEquivalent:@"e"];
        [file addItemWithTitle:@"Export Setlist…" action:@selector(exportSetlist:) keyEquivalent:@""];
        fileItem.submenu = file;
        app.mainMenu = bar;
        [how addObject:@(menu("save"))];
        [how addObject:@(menu("preset"))];
        [how addObject:@(menu("setlist"))];
        [how addObject:@(menu("bundle"))];
        [how addObject:@(menu(NULL))];
        NSUInteger before = app.seen.count;
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.3]];
        NSDictionary *result = @{@"how": how, @"beforeRunLoop": @(before), @"seen": app.seen};
        printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:result options:0 error:nil]
                                                encoding:NSUTF8StringEncoding].UTF8String);
    }
    return 0;
}
'''


@unittest.skipUnless(sys.platform == 'darwin' and Path('/usr/bin/clang').exists(), 'macOS compiler')
class TheHostRuns(unittest.TestCase):
    """The pane host's hx_editor_menu in a throwaway app whose File menu records: the File menu's item by its title
    (a decoy of the same title elsewhere left alone), validated first, sent only once the run loop turns."""
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe, source = work / 'pane-host-macos.dylib', work / 'probe', work / 'probe.m'
        source.write_text(PROBE, encoding='utf-8')
        common = ['/usr/bin/clang', '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', str(source), '-o', str(probe)], check=True, capture_output=True)
        run = subprocess.run([str(probe), str(dylib)], capture_output=True, text=True, timeout=60)
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def test_no_file_menu_nothing(self):
        self.assertEqual(self.result['how'][0], 0)

    def test_found_by_title_disabled_by_validation_unknown_none(self):
        self.assertEqual(self.result['how'][1:], [1, 1, -1, 0, 0])

    def test_sent_as_the_menu_sends_it_once_the_run_loop_turns(self):
        self.assertEqual(self.result['beforeRunLoop'], 0)
        self.assertEqual(self.result['seen'], ['save:Save Preset', 'preset:Export Preset...'])


if __name__ == '__main__':
    unittest.main()
