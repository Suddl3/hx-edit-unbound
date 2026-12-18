"""Mac phase 1, slice 6-2: the NAM library page in the pane. The Mac copy's NAM tab gets an ALL CAPTURES footer (`nall`,
which nam_view.js already turns into libraryOpener); tone_macos.js opens a library session (navigation, library) docked
over HX Edit's parameter panel, as the .pyw's setLibraryOpener does on Windows; TonePreview runs it with the Floor
host's library; the TONE3000 pane's card view gives the page window.chrome.webview and its full height."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')
STOCK = Path('/Applications/Line6/HX Edit.app/Contents/Resources/librarian.xml')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(STOCK.is_file(), 'HX Edit 3.82 for macOS is not installed')
class TheFooter(unittest.TestCase):
    def patched(self):
        from nam_catalog import patch_library
        with tempfile.TemporaryDirectory() as folder:
            shutil.copyfile(STOCK, Path(folder) / 'librarian.xml')
            patch_library(Path(folder), False)
            return (Path(folder) / 'librarian.xml').read_bytes()

    def frame(self, source):
        root = ET.fromstring(source)
        frames = root.findall("./panel_widget[@id='livw']/panel_widget[@id='namv']/panel_widget[@id='nmgp']/panel_widget")
        self.assertEqual(len(frames), 1)
        return root, frames[0]

    def test_one_all_captures_button_under_the_nam_list(self):
        from prepare_editor_macos import FOOTER_HEIGHT, library_footer_xml
        root, frame = self.frame(library_footer_xml(self.patched()))
        buttons = [node for node in root.iter() if node.get('id') == 'nall']
        self.assertEqual(len(buttons), 1)
        button = buttons[0]
        self.assertIn(button, list(frame))                       # (nam_view.js finds it under the library root)
        self.assertEqual(button.tag, 'pushbutton_widget')
        self.assertEqual(button.find('text/label').text, 'ALL CAPTURES')
        anchor = button.find('anchor_pos')
        self.assertEqual((anchor.get('left'), anchor.get('right')), ('0', '0'))
        self.assertIsNone(anchor.get('top'))
        # the list and the empty message end above it
        self.assertEqual(frame.find("listbox_widget[@id='nlst']/anchor_pos").get('bottom'), str(FOOTER_HEIGHT))
        self.assertEqual(frame.find("text_widget[@id='nmsg']/anchor_pos").get('bottom'), str(FOOTER_HEIGHT + 8))

    def test_it_is_added_once(self):
        from prepare_editor_macos import library_footer_xml
        once = library_footer_xml(self.patched())
        self.assertEqual(library_footer_xml(once), once)

    def test_an_unpatched_library_is_refused(self):
        from prepare_editor_macos import library_footer_xml
        with self.assertRaises(ValueError):
            library_footer_xml(STOCK.read_bytes())


class TheWiring(unittest.TestCase):
    def test_the_mac_copy_gets_the_footer_after_the_nam_tab(self):
        text = (SRC / 'prepare_editor_macos.py').read_text(encoding='utf-8')
        body = text[text.index('def prepare_editor('):]
        self.assertLess(body.index('patch_library(resources, False)'), body.index('patch_library_footer(resources)'))
        self.assertLess(body.index('patch_library_footer(resources)'), body.index("'/usr/bin/codesign', '--force'"))

    def test_the_build_ships_the_library_page(self):
        build = load('build_macos_62', SRC / 'build-macos.py')
        self.assertIn('library_card.html', build.DATA_FILES)
        # (every file render_library reads beside it: floor_packs.js was missing at the first Floor check)
        import nam_library
        for path in (nam_library.PAGE, nam_library.FLOOR_PACKS):
            self.assertIn(path.name, build.DATA_FILES)

    def test_tone_preview_runs_with_the_floor_hosts_library(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        run = text[text.index('def run_editor('):text.index('def last_firmware(')]
        self.assertIn("library=floor.library if floor is not None else None", run)
        # (without a host there is no library: TONE3000 runs as before)
        self.assertIn('slot_usage=', run)

    def test_a_second_click_reaches_the_open_pane(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("elif kind in {'toneStart', 'toneBounds', 'toneReply', 'toneFocus',", text)

    def test_the_floor_host_gives_slot_usage_and_takes_payload_changes(self):
        from floor_host_macos import MacFloorHost

        class Library:
            folder = None
            def __init__(self, folder):
                self.folder = folder

        class Navigation:
            changed = 0
            def metadata_changed(self):
                self.changed += 1

        with tempfile.TemporaryDirectory() as folder:
            host = MacFloorHost(Path(folder), library=Library(Path(folder)))
            host.payloads_changed({})                   # (no host attached yet: nothing to tell)
            host.memory.presets = lambda: [[0, 1, 'Clean', [3, 200, True]], 'junk']
            self.assertEqual(host.slot_usage(), [{'setlist': 0, 'preset': 1, 'name': 'Clean', 'slots': [3]}])
            host.navigation = Navigation()
            host.payloads_changed({})
            self.assertEqual(host.navigation.changed, 1)

    def test_the_view_gives_its_dock_panel_on_the_ui_thread_only(self):
        body = VIEW[VIEW.index('libraryDockPanel() {'):]
        body = body[:body.index('\n    },')]
        self.assertIn('if (!libraryReady()) return NULL;', body)
        self.assertIn('0x50525657', body)                         # PRVW, HX Edit's parameter pane (nav_banner's dock)

    def test_tone_macos_takes_the_opener_and_the_visibility(self):
        self.assertIn('nam.setLibraryOpener(openLibrary);', TONE)
        self.assertIn("recv('toneLibraryVisibility'", TONE)
        self.assertIn('nam.libraryBrowsing(', TONE)
        self.assertIn('nam.browserSession(true)', TONE)
        self.assertIn('nam.browserSession(false)', TONE)


@unittest.skipUnless(NODE, 'node is not installed')
class TheLibrarySession(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
const calls = [];
const view = new Proxy({}, {get: (_, name) => (...args) => { calls.push([name, ...args]); return 'answer'; }});
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_a_library_session_starts_docked_with_navigation(self):
        layout = {'visible': True, 'x': 300, 'y': 400, 'w': 900, 'h': 300}
        result = self.run_js(f'result.start = toneLibraryOpen(null, 77, {json.dumps(layout)}, 4);')
        self.assertEqual(result['start'], {'type': 'toneStart', 'session': 4, 'window': 77, 'bounds': layout,
                                           'navigation': True, 'library': True})

    def test_an_open_pane_is_brought_to_the_library(self):
        result = self.run_js("result.focus = toneLibraryOpen({id: 3}, 77, {visible: true, w: 900, h: 300}, 4);")
        self.assertEqual(result['focus'], {'type': 'toneFocus', 'session': 3, 'page': 'library'})

    def test_no_window_or_no_room_opens_nothing_and_says_why(self):
        result = self.run_js(r'''
result.window = toneLibraryOpen(null, 0, {visible: true, w: 900, h: 300}, 4);
result.hidden = toneLibraryOpen(null, 77, {visible: false}, 4);
result.small = toneLibraryOpen(null, 77, {visible: true, w: 900, h: 40}, 4);
''')
        self.assertEqual(result['window'], {'type': 'toneTrace', 'reason': 'library-pane', 'stage': 'no-window'})
        for key in ('hidden', 'small'):
            self.assertEqual(result[key]['type'], 'toneTrace')
            self.assertEqual(result[key]['stage'], 'no-panel')
            self.assertNotEqual(result[key].get('type'), 'toneStart')

    def test_a_library_session_saves_nothing_yet(self):
        # (slice 6-4 lets Preview, Load and Use run: tests/test_mac_bound_target.py; 6-5 Remove from Floor:
        # tests/test_mac_floor_remove.py)
        result = self.run_js(r'''
result.close = toneLibraryCommand('close');
result.others = ['install'].map(toneLibraryCommand);   // (save since slice 2-1, target since 3-6: test_mac_tone_steer.py)
''')
        self.assertEqual(result['close'], '')
        self.assertTrue(all(answer.startswith('Not on this Mac yet') for answer in result['others']), result)

    def test_the_bridge_forwards_the_library_calls_to_the_view(self):
        result = self.run_js(r'''
const nam = toneNamFromView(view);
const opener = () => {};
nam.setLibraryOpener(opener); nam.libraryDockPanel(); nam.browserSession(true); nam.libraryBrowsing(false);
result.calls = calls.map(call => [call[0], typeof call[1] === 'function' ? 'fn' : call[1]]);
''')
        self.assertEqual(result['calls'], [['setLibraryOpener', 'fn'], ['libraryDockPanel', None],
                                           ['setBrowserSessionActive', True], ['setLibraryBrowsing', False]])


if __name__ == '__main__':
    unittest.main()
