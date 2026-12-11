"""Mac phase 4, slice 4-5b: Level presets from the Workbench and the Unbound menu. The Workbench's Levels page runs in
a windowless session (the .pyw's workbench_action 'levels', tone_view.js openBrowser({workbench})), and the menu's
Level presets opens the pane on the Level page (Windows' HX Unbound > Level presets). No HX Edit, no device."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench  # noqa: E402
import workbench_macos  # noqa: E402
from test_workbench_macos import FakePreview, FakeView  # noqa: E402

NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
PANES = (SRC / 'pane_macos.js').read_text(encoding='utf-8')


class LevelPreview(FakePreview):
    def __init__(self, level=True, open_session=False, alive=False, workbench_session=False):
        super().__init__()
        self.level = level
        self.session_open = open_session
        self.workbench = workbench_session
        self.thread = type('Thread', (), {'is_alive': lambda _: alive})()
        self.sent = []

    def workbench_open(self):
        return self.session_open

    def workbench_action(self, action):
        self.sent.append(action)
        return True

    def close_window(self, reason='workbench'):
        self.closed.append(reason)
        self.thread = type('Thread', (), {'is_alive': lambda _: False})()
        return True


class TheLevelsPage(unittest.TestCase):
    def make(self, preview=None, shown=True):
        self.posted, self.traced = [], []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.preview = preview
        if preview is not None:
            self.layouts.attach_preview(preview)
        if shown:
            self.layouts.menu('workbench')
        return self.layouts

    def opened(self):
        return [p for k, p in self.posted if k == 'toneOpen']

    def test_the_levels_button_is_on_with_level(self):
        self.assertIs(self.make(LevelPreview()).options()['level'], True)
        self.assertIs(self.make(LevelPreview(level=False)).options()['level'], False)
        self.assertIs(self.make(None).options()['level'], False)

    def test_open_starts_the_windowless_session(self):
        self.make(LevelPreview()).workbench_action('levels', {'do': 'open', 'page': 'level'})
        self.assertEqual(self.opened(), [{'workbench': 'level'}])

    def test_open_closes_another_session_first(self):
        preview = LevelPreview(alive=True)
        self.make(preview).workbench_action('levels', {'do': 'open'})
        self.assertEqual(preview.closed, ['workbench'])
        self.assertEqual(self.opened(), [{'workbench': 'level'}])

    def test_open_with_its_session_open_turns_its_page(self):
        preview = LevelPreview(open_session=True)
        self.make(preview).workbench_action('levels', {'do': 'open', 'page': 'level'})
        self.assertEqual(preview.sent, ['levelOpen'])
        self.assertEqual(self.opened(), [])

    def test_close_closes_its_session(self):
        preview = LevelPreview(open_session=True)
        self.make(preview).workbench_action('levels', {'do': 'close'})
        self.assertEqual(preview.closed, ['workbench'])

    def test_levels_commands_go_to_the_session_as_windows_checks_them(self):
        preview = LevelPreview(open_session=True)
        layouts = self.make(preview)
        layouts.workbench_action('levels', {'do': 'levelScan', 'arg': '{"presets": [1]}'})
        layouts.workbench_action('levels', {'do': 'levelCancel'})
        layouts.workbench_action('levels', {'do': 'levelScan', 'arg': 'x' * 20001})
        layouts.workbench_action('levels', {'do': 'levelScan', 'arg': 7})
        layouts.workbench_action('levels', {'do': 'eraseFloor'})
        self.assertEqual(preview.sent, ['levelScan:{"presets": [1]}', 'levelCancel'])
        self.assertEqual(set(workbench.LEVEL_COMMANDS), {'levelOpen', 'levelScan', 'levelApply', 'levelUndo',
                                                         'levelGuitar', 'levelGuitarRemove', 'levelCancel'})

    def test_nothing_without_level_or_out_of_sight(self):
        for preview, shown in ((LevelPreview(level=False), True), (None, True), (LevelPreview(), False)):
            self.make(preview, shown).workbench_action('levels', {'do': 'open'})
            self.assertEqual(self.opened(), [])
        self.make(LevelPreview())
        self.layouts.menu('focus')
        self.layouts.workbench_action('levels', {'do': 'open'})
        self.assertEqual(self.opened(), [])

    def test_levels_is_no_longer_refused(self):
        self.assertNotIn('levels', workbench_macos.NOT_ON_MAC)
        self.make(LevelPreview(level=False)).workbench_action('levels', {'do': 'open'})
        self.assertEqual(self.calls('notice'), [])

    def calls(self, name):
        return [call[1:] for call in self.workbench.calls if call[0] == name]


class TheMenu(unittest.TestCase):
    def make(self, preview):
        self.posted = []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=lambda _: None,
                                                  load_settings=dict, save_setting=lambda *_: None,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        if preview is not None:
            self.layouts.attach_preview(preview)
        return self.layouts

    def test_level_presets_opens_the_pane_on_its_page_over_hx_edit(self):
        layouts = self.make(LevelPreview())
        layouts.menu('workbench')
        layouts.menu('level')
        self.assertEqual([p for k, p in self.posted if k == 'toneOpen'], [{'page': 'level'}])
        self.assertFalse(layouts.workbench_on)          # (as Windows' tool without room: on HX Edit's own screen)

    def test_without_level_it_does_nothing(self):
        layouts = self.make(LevelPreview(level=False))
        layouts.menu('level')
        self.assertEqual([p for k, p in self.posted if k == 'toneOpen'], [])

    def test_the_item_is_hidden_unless_level_is_on(self):
        # (the known gap after slice 4-5b: the menu is made at install, before the launcher knows; Windows shows its
        # HX Unbound menu only with navigation, which is when Level is on)
        menus = lambda: [p for k, p in self.posted if k == 'unboundMenu']
        layouts = self.make(LevelPreview())
        self.assertEqual(menus()[-1], {'checked': 'classic', 'hidden': [], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}})       # (sent when the preview is attached)
        layouts.menu('workbench')
        self.assertEqual(menus()[-1], {'checked': 'workbench', 'hidden': [], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}})
        self.make(LevelPreview(level=False))
        self.assertEqual(menus()[-1], {'checked': 'classic', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}})
        layouts = self.make(None)
        layouts.menu('workbench')
        self.assertEqual(menus()[-1], {'checked': 'workbench', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}})

    def test_the_menu_has_the_item(self):
        self.assertIn("['level', 'Level presets…']", PANES)


@unittest.skipUnless(NODE, 'node is not installed')
class TheScript(unittest.TestCase):
    def run_js(self, body):
        start = TONE.index('function toneLibraryOpen(')
        piece = TONE[start:TONE.index('\n}\n', start) + 3]
        start = TONE.index('function toneWorkbenchOpen(')
        piece += TONE[start:TONE.index('\n}\n', start) + 3]
        result = subprocess.run([NODE, '-e', piece + body], capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise AssertionError(result.stderr)
        return json.loads(result.stdout)

    def test_the_workbench_session_starts_without_a_window_of_its_own(self):
        got = self.run_js("""console.log(JSON.stringify([
  toneWorkbenchOpen(null, 42, 3, 'level'), toneWorkbenchOpen(null, 42, 3, 'library'),
  toneWorkbenchOpen({id: 2, workbench: true}, 42, 3, 'level'), toneWorkbenchOpen({id: 2, workbench: true}, 42, 3, 'library'),
  toneWorkbenchOpen({id: 2}, 42, 3, 'level'), toneWorkbenchOpen(null, 0, 3, 'level'), toneWorkbenchOpen(null, 42, 3, 'look')]));""")
        start = {'type': 'toneStart', 'session': 3, 'window': 42, 'bounds': {'visible': True, 'x': 0, 'y': 0, 'w': 0,
                 'h': 0, 'placed': True}, 'navigation': True, 'headless': True, 'workbench': True}
        self.assertEqual(got[0], dict(start, library=False, level=True))
        self.assertEqual(got[1], dict(start, library=True, level=False))
        self.assertEqual(got[2], {'type': 'toneAction', 'session': 2, 'action': 'levelOpen'})
        self.assertEqual(got[3], {'type': 'toneAction', 'session': 2, 'action': 'library'})
        self.assertEqual(got[4], {'type': 'toneTrace', 'reason': 'workbench-session', 'stage': 'busy'})
        self.assertEqual(got[5], {'type': 'toneTrace', 'reason': 'workbench-session', 'stage': 'no-window'})
        self.assertEqual(got[6], {'type': 'toneTrace', 'reason': 'workbench-session', 'stage': 'no-page'})

    def test_the_pane_opens_on_the_level_page(self):
        got = self.run_js("""const room = {visible: true, x: 0, y: 0, w: 400, h: 300};
console.log(JSON.stringify([toneLibraryOpen(null, 42, room, 3, true, null, 'level'),
  toneLibraryOpen({id: 2}, 42, room, 3, true, null, 'level'), toneLibraryOpen(null, 42, room, 3, true)]));""")
        self.assertIs(got[0]['level'], True)
        self.assertIs(got[0]['library'], True)
        self.assertEqual(got[1], {'type': 'toneFocus', 'session': 2, 'page': 'level'})
        self.assertNotIn('level', got[2])

    def test_the_script_opens_either_from_tone_open(self):
        listen = TONE[TONE.index('  function listenOpen() {'):]
        listen = listen[:listen.index('\n  }\n')]
        self.assertIn('payload.workbench', listen)
        self.assertIn('startWorkbench(', listen)
        self.assertIn("payload.page === 'level'", listen)
        follow = TONE[TONE.index('  async function followLayout(state) {'):]
        self.assertIn('if (!state.workbench)', follow[:follow.index('\n  }\n')])


if __name__ == '__main__':
    unittest.main()
