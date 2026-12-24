"""Mac slice 4-14: Floor look… over Classic (docs/MAC-PLAN.md, "Slice 4-14, scope"). Windows' HX Unbound button opens
TonePreview's Floor look page (nam_sidebar.js openBrowser({look})); the Mac's Unbound menu does the same through the
pane's own session (tone_macos.js toneLibraryOpen page 'look'). Art packs' Send / Apply / Check on that page go the
Mac's way (MacLayouts._hand_over), never TonePreview's FloorActions with Windows' defaults."""

from pathlib import Path
import json
import shutil
import subprocess
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench_macos  # noqa: E402
from tone_browser_macos import MacToneBrowser  # noqa: E402
from test_mac_launcher import mac_launcher  # noqa: E402
from test_mac_unbound_menu import Base  # noqa: E402
from test_mac_workbench_levels import LevelPreview  # noqa: E402

TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
PANE = (SRC / 'pane_macos.js').read_text(encoding='utf-8')
NODE = shutil.which('node')


class TheMenu(Base):
    def test_floor_look_opens_over_classic_as_the_library(self):
        self.layouts.attach_preview(LevelPreview())
        self.layouts.menu('workbench')
        self.posted.clear()
        self.layouts.menu('look')
        self.assertFalse(self.layouts.workbench_on)
        self.assertEqual(self.sent('toneOpen'), [{'page': 'look'}])
        self.assertIs(self.settings.get('workbench'), True)               # (the layout kept is not changed)

    def test_without_the_preview_it_opens_nothing(self):
        self.layouts.menu('look')
        self.assertEqual(self.sent('toneOpen'), [])

    def test_the_workbench_session_is_freed_first_for_the_look(self):
        self.layouts.attach_preview(LevelPreview())
        self.posted.clear()
        self.assertTrue(self.layouts.receive({'type': 'toneFree', 'page': 'look'}))
        self.assertEqual(self.sent('toneOpen'), [{'page': 'look'}])
        self.assertIn({'type': 'workbench', 'event': 'session-freed', 'page': 'look'}, self.traced)

    def test_the_bridge_has_the_item_before_the_library(self):
        install = PANE[PANE.index('menuCommand({items: '):]
        install = install[:install.index('});') + 3]
        self.assertLess(install.index("['look', 'Floor look…']"), install.index("['library', 'NAM library…']"))


class Handed:
    def __init__(self, kept=True):
        self.kept, self.asked = kept, []

    def hand_over(self, kind):
        self.asked.append(kind)
        return self.kept


class TheHandOver(Base):
    def test_the_look_pages_send_apply_and_check_go_the_macs_way(self):
        actions = Handed()
        self.layouts.library = object()
        self.layouts.floor_actions = lambda library, say, post: actions
        self.layouts.timer = lambda delay, run: type('T', (), {'daemon': False, 'start': lambda self: run()})()
        for kind in ('send', 'apply', 'check'):
            self.layouts.look_hand_over(kind)
        self.assertEqual(actions.asked, ['send', 'apply', 'check'])
        self.assertEqual(self.sent('editorQuit'), [{}, {}, {}])            # (HX Edit's own Quit, from inside)
        self.assertIn({'type': 'floorLook', 'event': 'look-hand-over', 'do': 'send'}, self.traced)

    def test_nothing_else_and_nothing_without_a_library(self):
        actions = Handed()
        self.layouts.floor_actions = lambda library, say, post: actions
        self.layouts.look_hand_over('send')                                 # (no library)
        self.layouts.library = object()
        self.layouts.look_hand_over('erase')
        self.assertEqual(actions.asked, [])
        self.assertEqual(self.sent('editorQuit'), [])

    def test_a_window_that_did_not_start_quits_nothing(self):
        actions = Handed(kept=False)
        self.layouts.library = object()
        self.layouts.floor_actions = lambda library, say, post: actions
        self.layouts.look_hand_over('apply')
        self.assertEqual(actions.asked, ['apply'])
        self.assertEqual(self.sent('editorQuit'), [])

    def test_why_the_window_did_not_start_is_answered_to_the_page_that_asked(self):
        words = 'Floor: Missing: the Floor tools (run ./setup.sh again).'
        made = []

        class Refusing:
            def __init__(self, say, says):
                self.say, self.says = say, says

            def hand_over(self, kind):
                if self.says:
                    self.say(words)
                return False
        self.layouts.library = object()
        self.layouts.floor_actions = lambda library, say, post: made.append(Refusing(say, True)) or made[-1]
        self.assertEqual(self.layouts.look_hand_over('send'), words)
        self.assertIn({'type': 'floorLook', 'event': 'hand-over-refused', 'do': 'send', 'why': words}, self.traced)
        made[0].says = False                                                # (an older line is never given as the reason)
        self.assertIsNone(self.layouts.look_hand_over('send'))
        made[0].hand_over = lambda kind: True
        self.assertIsNone(self.layouts.look_hand_over('send'))
        self.assertIsNone(self.layouts.look_hand_over('erase'))


class Script:
    def __init__(self):
        self.posted = []

    def post(self, message):
        self.posted.append(message)


class TheBrowser(unittest.TestCase):
    def browser(self, hand_over):
        return MacToneBrowser(Script(), 5, 77, {}, threading.Event(), hand_over=hand_over)

    def test_the_hand_overs_never_reach_tone_preview(self):
        asked = []
        browser = self.browser(asked.append)
        for value in ('floorSend', 'floorApply', 'floorCheck'):
            browser.receive({'session': 5, 'type': 'action', 'value': value})
        self.assertEqual(asked, ['send', 'apply', 'check'])
        self.assertTrue(browser.actions.empty())

    def test_without_a_hand_over_they_go_nowhere(self):
        browser = self.browser(None)
        browser.receive({'session': 5, 'type': 'action', 'value': 'floorSend'})
        self.assertTrue(browser.actions.empty())

    def test_a_refusal_is_the_pages_line_with_the_rest_of_its_status_kept(self):
        browser = self.browser(lambda kind: 'Floor: Missing: the Floor tools.')
        browser.send('status', text='Floor look: the pictures.', busy=True, trial=7, free_slots=[3], look={'floor': {}})
        browser.send('chrome', targetBar=False)
        browser.receive({'session': 5, 'type': 'action', 'value': 'floorSend'})
        said = [m['payload'] for m in browser.script.posted if m['payload']['type'] == 'status']
        self.assertEqual(said[1], {'type': 'status', 'session': 5, 'text': 'Floor: Missing: the Floor tools.', 'busy': False,
                                   'trial': 7, 'free_slots': [3], 'look': {'floor': {}}})
        self.assertEqual(len(said), 2)

    def test_a_send_that_started_or_a_page_not_drawn_yet_says_nothing(self):
        browser = self.browser(lambda kind: None)
        browser.send('status', text='Floor look.', busy=False)
        browser.receive({'session': 5, 'type': 'action', 'value': 'floorApply'})
        self.assertEqual(len(browser.script.posted), 1)
        browser = self.browser(lambda kind: 'why')
        browser.receive({'session': 5, 'type': 'action', 'value': 'floorApply'})
        self.assertEqual(browser.script.posted, [])

    def test_the_rest_of_the_page_is_tone_previews(self):
        asked = []
        browser = self.browser(asked.append)
        for value in ('lookSave', 'lookAssign:{}', 'floorUse:real-named', 'artGet:named', 'floorRestarted', 'look',
                      {'close': 'x'}):
            browser.receive({'session': 5, 'type': 'action', 'value': value})
        self.assertEqual(asked, [])
        self.assertEqual(browser.actions.qsize(), 7)

    def test_another_sessions_action_is_ignored(self):
        asked = []
        browser = self.browser(asked.append)
        browser.receive({'session': 6, 'type': 'action', 'value': 'floorSend'})
        self.assertEqual(asked, [])


class TheLauncher(unittest.TestCase):
    def test_the_launcher_gives_the_browser_the_layouts_hand_over(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        make = text[text.index('def make_browser('):]
        make = make[:make.index('\n\n')]
        self.assertIn('hand_over=', make)
        self.assertIn('look_hand_over', make)

    def test_shared_files_are_unchanged_by_this_slice(self):
        self.assertNotIn('look_hand_over', (SRC / 'tone_preview.py').read_text(encoding='utf-8'))
        self.assertNotIn('look_hand_over', (SRC / 'floor_send.py').read_text(encoding='utf-8'))


@unittest.skipUnless(NODE, 'node is not installed')
class TheScript(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
const view = new Proxy({}, {get: () => () => 'answer'});
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_the_look_starts_on_the_librarys_session(self):
        layout = {'visible': True, 'x': 300, 'y': 400, 'w': 900, 'h': 300}
        result = self.run_js(f"result.start = toneLibraryOpen(null, 77, {json.dumps(layout)}, 4, true, null, 'look');")
        self.assertEqual(result['start'], {'type': 'toneStart', 'session': 4, 'window': 77, 'bounds': layout,
                                           'navigation': True, 'library': True, 'look': True})

    def test_an_open_pane_comes_to_the_look_and_the_workbench_one_is_freed(self):
        result = self.run_js(r'''
result.focus = toneLibraryOpen({id: 3}, 77, {visible: true, w: 900, h: 300}, 4, true, null, 'look');
result.free = toneLibraryOpen({id: 2, workbench: true}, 77, null, 4, true, null, 'look');
result.library = toneLibraryOpen({id: 3}, 77, null, 4, true, null, '');
''')
        self.assertEqual(result['focus'], {'type': 'toneFocus', 'session': 3, 'page': 'look'})
        self.assertEqual(result['free'], {'type': 'toneFree', 'session': 2, 'page': 'look'})
        self.assertEqual(result['library'], {'type': 'toneFocus', 'session': 3, 'page': 'library'})

    def test_listen_open_takes_the_look(self):
        start = TONE.index('  function listenOpen() {')
        listen = TONE[start:TONE.index('  watchLeftover();', start)]
        self.assertIn("payload.page === 'look'", listen)
        self.assertIn("'look'", listen[listen.index('startSession('):])


if __name__ == '__main__':
    unittest.main()
