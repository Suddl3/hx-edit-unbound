"""Mac phase 1, slice 4: pane_host_macos.m hosts every pane over HX Edit's window (TONE3000, and a local page such as
the library page), each above HX Edit's panel layers. The probe runs the real library in a throwaway app with an
offscreen window that is never shown; no HX Edit, no network."""

import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
HOST = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
CLANG = Path('/usr/bin/clang')

PAGE = r'''<!doctype html><meta charset="utf-8"><title>probe</title><script>
'use strict';
const host = window.chrome && window.chrome.webview;
const say = (name, value) => host.postMessage(JSON.stringify({name, value}));
host.addEventListener('message', event => say('got', event.data));
host.postMessage(JSON.stringify({name: 'long', value: 'x'.repeat(5000)}));   // over 4096 bytes: dropped
host.postMessage('not json');                                                  // dropped
host.postMessage(JSON.stringify({value: 'no name'}));                          // dropped
const read = (name, url) => fetch(url).then(r => r.ok ? r.text() : 'refused ' + r.status)
  .then(text => say(name, text.trim()), () => say(name, 'refused'));
read('traversal', '/..%2Foutside.txt');
read('symlink', 'link.txt');
fetch('sub/data.json').then(r => r.json()).then(j => say('file', j), () => say('file', 'failed'));
setTimeout(() => {
  location.href = 'https://example.com/';
  setTimeout(() => say('still', location.href), 600);
}, 50);
</script>'''


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class PaneHostRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe = work / 'pane-host-macos.dylib', work / 'probe'
        common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', str(ROOT / 'tests' / 'pane_host_probe.m'), '-o', str(probe)],
                       check=True, capture_output=True)
        app = work / 'app'
        (app / 'sub').mkdir(parents=True)
        (app / 'page.html').write_text(PAGE, encoding='utf-8')
        (app / 'sub' / 'data.json').write_text('{"ok": true}', encoding='utf-8')
        (work / 'outside.txt').write_text('secret', encoding='utf-8')
        os.symlink(work / 'outside.txt', app / 'link.txt')
        run = subprocess.run([str(probe), str(dylib), str(app)], capture_output=True, text=True, timeout=60)
        if not run.stdout.strip():
            raise AssertionError(f'probe printed nothing (exit {run.returncode}): {run.stderr[-2000:]}')
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])
        cls.exit = run.returncode

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def actions(self, name):
        return [event['value'] for event in self.result['events'] if event.get('type') == 'action' and event.get('name') == name]

    def test_the_page_loads_and_talks_both_ways(self):
        self.assertEqual(self.exit, 0, self.result)
        page = [event for event in self.result['events'] if event.get('session') == 7]
        self.assertEqual(page[0]['type'], 'ready')
        self.assertEqual(self.actions('got'), [{'hello': 'before load'}, [1, 'after load']])   # queued, then live
        self.assertEqual(self.actions('file'), [{'ok': True}])

    def test_messages_from_the_page_are_bounded_named_json(self):
        self.assertEqual(self.actions('long'), [])
        names = {event.get('name') for event in self.result['events']
                 if event.get('type') == 'action' and event.get('session') == 7}
        self.assertEqual(names, {'got', 'file', 'traversal', 'symlink', 'still'})

    def test_nothing_outside_the_folder_is_served(self):
        self.assertTrue(self.actions('traversal')[0].startswith('refused'), self.actions('traversal'))
        self.assertTrue(self.actions('symlink')[0].startswith('refused'), self.actions('symlink'))
        self.assertNotIn('secret', json.dumps(self.result['events']))

    def test_the_page_cannot_navigate_away(self):
        self.assertEqual(self.actions('still'), ['hxpane://app.test/page.html'])

    def test_only_its_own_session_reaches_a_pane(self):
        self.assertNotIn('another session', json.dumps(self.result['events']))

    def test_each_kind_is_its_own_pane_above_hx_edits_layers(self):
        self.assertEqual(self.result['layers'], [1000, 1000])          # TONE3000 and the page, open together
        self.assertEqual(self.result['afterToneClosed'], [1000])       # closing one kind leaves the other
        self.assertEqual(self.result['afterAllClosed'], [])
        tone = [event for event in self.result['events'] if event.get('session') == 1 and event.get('type') != 'action']
        self.assertEqual(tone, [{'type': 'ready', 'session': 1, 'value': ''}])   # (TONE3000's events as before)

    def test_the_library_page_talks_through_chrome_webview_in_the_whole_pane(self):
        # (slice 6-2: library_card.html's only host is window.chrome.webview; Windows keeps the pane's own drag and
        # dialog signals to itself, and gives the library card the pane's whole height)
        tone = [event['value'] for event in self.result['events'] if event.get('session') == 1 and event.get('type') == 'action']
        self.assertEqual(tone, ['libraryView:{}'])
        self.assertEqual(self.result['libraryHeight'], self.result['paneHeight'])
        self.assertEqual(self.result['plainHeight'], 48)

    def test_bounds_are_hx_edits_top_left_coordinates(self):
        frame = self.result['pageFrame']
        self.assertEqual((frame['x'], frame['w'], frame['h']), (0, 500, 400))
        self.assertEqual(frame['y'], 0 if self.result['flipped'] else 700 - 400)


LAYOUT_PAGE = r'''<!doctype html><meta charset="utf-8"><title>layouts</title><script>
'use strict';
const host = window.chrome.webview;
host.addEventListener('message', event => host.postMessage(JSON.stringify({name: 'got', value: event.data})));
</script>'''


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class LayoutPanesRun(unittest.TestCase):
    """Slice 3-5: the Workbench and Focus Mode as page panes of their own kinds, as focus_view.cs's window behaves."""
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe = work / 'pane-host-macos.dylib', work / 'layouts'
        common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', str(ROOT / 'tests' / 'pane_layouts_probe.m'),
                        '-o', str(probe)], check=True, capture_output=True)
        app = work / 'app'
        app.mkdir()
        (app / 'page.html').write_text(LAYOUT_PAGE, encoding='utf-8')
        run = subprocess.run([str(probe), str(dylib), str(app)], capture_output=True, text=True, timeout=60)
        if not run.stdout.strip():
            raise AssertionError(f'probe printed nothing (exit {run.returncode}): {run.stderr[-2000:]}')
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])
        cls.exit = run.returncode

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def test_the_workbench_focus_mode_and_a_page_are_open_together_above_hx_edit(self):
        self.assertEqual(self.exit, 0, self.result)
        self.assertEqual(self.result['layers'], [1000, 1000, 1000])
        self.assertEqual(self.result['afterFocusClosed'], [1000, 1000])
        self.assertEqual(self.result['afterAllClosed'], [])

    def test_the_page_hears_each_change_of_shown_and_the_hooks_the_first(self):
        # (focus_view.cs Arrange: {"type":"shown","shown":…} to the page on each change; {"type":"shown"} out once)
        self.assertEqual(self.result['got'], [{'type': 'shown', 'shown': True}, {'type': 'shown', 'shown': False},
                                              {'type': 'shown', 'shown': True}])
        self.assertEqual([event['type'] for event in self.result['shownEvents']], ['shown'])
        self.assertEqual(self.result['focusShown'], [])       # (never shown)

    def test_a_hidden_pane_gives_the_keyboard_back(self):
        self.assertTrue(self.result['focused'])
        self.assertTrue(self.result['keyboardBack'])

    def test_the_pane_is_dark_and_where_it_was_asked(self):
        self.assertEqual(self.result['colour'], [0, 0, 0])
        frame = self.result['frame']
        self.assertEqual((frame['x'], frame['w'], frame['h']), (0, 880, 600))
        self.assertEqual(frame['y'], 24 if self.result['flipped'] else 700 - 24 - 600)

    def test_the_unbound_menu_is_made_once_and_its_check_follows(self):
        items = [{'title': 'Workbench', 'on': False, 'hidden': False}, {'title': 'Focus Mode', 'on': False, 'hidden': False},
                 {'title': 'Classic', 'on': True, 'hidden': False}]
        self.assertEqual(self.result['menuFirst'], {'tops': 1, 'items': items})
        self.assertEqual(self.result['menuSecond']['tops'], 1)
        self.assertEqual([item['on'] for item in self.result['menuSecond']['items']], [True, False, False])
        self.assertEqual(self.result['menuAt'], 1)            # (before Help, after the app's own menus)

    def test_the_items_named_hidden_are_hidden_and_the_rest_shown(self):
        # (the known gap after slice 4-5b: Level presets… hidden while Level is off; a check alone keeps what is hidden)
        hidden = lambda state: [item['hidden'] for item in state['items']]
        self.assertEqual(hidden(self.result['menuHiddenOne']), [False, True, False])
        self.assertEqual(hidden(self.result['menuHiddenKept']), [False, True, False])
        self.assertEqual(hidden(self.result['menuHiddenNone']), [False, False, False])

    def test_the_menu_comes_back_when_hx_edit_builds_its_menu_bar_again(self):
        # (Floor run 3-5, s35-1: made during the start-up hold, before HX Edit had a menu bar, it never showed)
        self.assertTrue(self.result['rebuilt'])

    def test_a_choice_in_the_menu_is_an_event(self):
        self.assertEqual(self.result['chosen'], [{'type': 'menu', 'name': 'focus'}])

    def test_tone3000_over_the_workbench_is_above_it_and_back_over_hx_edits_panel_is_not(self):
        # (slice 3-6: the TONE3000 pane placed over the Workbench's lower panel; Windows' set_raise(False) / (True))
        self.assertEqual(self.result['toneOver'], 1001)
        self.assertEqual(self.result['toneDocked'], 1000)
        self.assertTrue(self.result['toneAboveBefore'])
        self.assertTrue(self.result['workbenchOnTop'])         # (a layout pane shown again comes to the top)

    def test_each_action_says_the_windows_scale(self):
        # (slice 3-6: the page measures its frame in device pixels; the launcher places a tool in points)
        self.assertTrue(self.result['scales'])
        self.assertEqual(set(self.result['scales']), {self.result['backing']})


class PaneHostSource(unittest.TestCase):
    def test_tone3000_keeps_its_entry_points_and_the_launcher_loads_the_shared_host(self):
        for export in ('void hx_nam_dispatch(', 'NSInteger hx_tone_window(', 'void hx_tone_browser(',
                       'void hx_pane(', 'NSInteger hx_pane_window('):
            self.assertIn(export, HOST)
        self.assertIn("ROOT / 'pane-host-macos.dylib'", (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8'))
        build = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        self.assertIn("ROOT / 'pane_host_macos.m', ROOT / 'window_host_macos.m', '-o', browser", build)
        self.assertIn("resources / 'pane-host-macos.dylib'", build)
        self.assertIn("Process.getModuleByName('pane-host-macos.dylib')", (SRC / 'tone_macos.js').read_text(encoding='utf-8'))
        self.assertFalse((SRC / 'tone_browser_macos.m').exists())

    def test_the_page_contract_matches_the_windows_pane(self):
        self.assertIn('PageMessageLimit = 4096, PageWaitingLimit = 64', HOST)          # focus_view.cs: 4096, 64
        self.assertIn('decide(response.canShowMIMEType ? WKNavigationResponsePolicyAllow : WKNavigationResponsePolicyCancel);', HOST)
        self.assertIn('window.chrome.webview = {', HOST)


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class StartCoverRuns(unittest.TestCase):
    """Slice 3-7c: the start-up cover over HX Edit's first window until the Workbench's page is up."""
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        dylib, probe = work / 'pane-host-macos.dylib', work / 'cover'
        common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
                        str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'), '-o', str(dylib)],
                       check=True, capture_output=True)
        subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'QuartzCore', str(ROOT / 'tests' / 'pane_cover_probe.m'),
                        '-o', str(probe)], check=True, capture_output=True)
        run = subprocess.run([str(probe), str(dylib)], capture_output=True, text=True, timeout=60)
        if not run.stdout.strip():
            raise AssertionError(f'probe printed nothing (exit {run.returncode}): {run.stderr[-2000:]}')
        cls.result = json.loads(run.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def test_it_waits_for_hx_edits_window_and_covers_it_before_it_is_shown(self):
        self.assertEqual(self.result['beforeWindow'], [])
        self.assertFalse(self.result['panelCovered'])                  # (a panel is not HX Edit's main window)
        self.assertEqual(self.result['made'], {'present': True, 'z': 999, 'rgb': '14161b', 'fills': True})
        self.assertFalse(self.result['visibleWhenCovered'])
        self.assertEqual(self.result['shownBeforeShow'], 0)

    def test_it_sits_under_every_pane(self):
        self.assertLess(self.result['made']['z'], 1000)                  # (panes are 1000 and 1001)

    def test_it_follows_a_replaced_content_view_and_the_windows_size(self):
        self.assertEqual(self.result['replaced'], {'present': True, 'z': 999, 'rgb': '14161b', 'fills': True})
        self.assertTrue(self.result['resized']['fills'])

    def test_it_says_when_the_window_is_shown(self):
        self.assertTrue(self.result['shownWindow'])

    def test_it_wakes_the_hooks_on_hx_edits_window_while_shown_and_covered(self):
        # (Floor run s37c-4: HX Edit not the active app gets no UI event, so the script never learned its window and the
        # Workbench's work waited 21 s; the window host's own wake, which HX Edit never sees, every 200 ms)
        self.assertEqual(self.result['wakesBeforeShow'], 0)
        self.assertGreaterEqual(self.result['wakesWhileShown'], 2)
        self.assertLessEqual(self.result['wakesAfterOff'], 1)            # (one may already be on its way)

    def test_it_comes_off_when_told_and_at_its_own_limit(self):
        self.assertEqual(self.result['afterOff'], {'present': False})
        self.assertEqual(self.result['off'], [{'event': 'off', 'why': 'page-ready'}])
        self.assertEqual([event['event'] for event in self.result['again']], ['on', 'shown', 'off'])
        self.assertEqual(self.result['again'][-1], {'event': 'off', 'why': 'timeout'})
        self.assertEqual(self.result['afterLimit'], {'present': False})
        self.assertEqual(self.result['offWhenNone'], [])

    def test_the_host_exports_it(self):
        self.assertIn('void hx_start_cover(const char *json, PaneMessage message)', HOST)
