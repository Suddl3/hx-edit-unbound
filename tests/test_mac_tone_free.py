"""Mac, after Floor run s48: Classic's ALL CAPTURES (and the TONE3000 row) after the Workbench. The Workbench's
windowless session stays open while the Workbench is hidden (so a scan goes on), and the script turned any open
session to the page asked, so the headless one took it and nothing showed. Now the script answers toneFree and the
launcher closes that session first, as Windows' preview_free does, then opens the pane. No HX Edit, no device."""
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

import workbench_macos  # noqa: E402
from test_mac_workbench_levels import LevelPreview  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402

NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
ROOM = {'visible': True, 'x': 0, 'y': 0, 'w': 400, 'h': 300}


@unittest.skipUnless(NODE, 'node is needed')
class TheScript(unittest.TestCase):
    def run_js(self, body):
        start = TONE.index('function toneLibraryOpen(')
        piece = TONE[start:TONE.index('\n}\n', start) + 3]
        result = subprocess.run([NODE, '-e', piece + body], capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise AssertionError(result.stderr)
        return json.loads(result.stdout)

    def test_the_workbench_session_is_freed_not_focused(self):
        room = json.dumps(ROOM)
        got = self.run_js(f"""const room = {room}, wb = {{id: 2, workbench: true, headless: true}};
console.log(JSON.stringify([toneLibraryOpen(wb, 42, room, 3, true), toneLibraryOpen(wb, 42, room, 3, false),
  toneLibraryOpen(wb, 42, room, 3, true, null, 'level'), toneLibraryOpen({{id: 2}}, 42, room, 3, true)]));""")
        self.assertEqual(got[0], {'type': 'toneFree', 'session': 2, 'page': 'library'})
        self.assertEqual(got[1], {'type': 'toneFree', 'session': 2, 'page': 'catalog'})
        self.assertEqual(got[2], {'type': 'toneFree', 'session': 2, 'page': 'level'})
        self.assertEqual(got[3], {'type': 'toneFocus', 'session': 2, 'page': 'library'})   # (a pane: as before)

    def test_tone_open_opens_the_library_page_too(self):
        listen = TONE[TONE.index('  function listenOpen() {'):]
        listen = listen[:listen.index('\n  }\n')]
        self.assertIn("payload.page === 'library'", listen)
        self.assertIn('startSession(panel, NULL, level || library || look, place,', listen)


class TheLauncher(unittest.TestCase):
    def make(self, preview):
        self.posted, self.traced = [], []
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  FakeView(), FakeView(), trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        if preview is not None:
            self.layouts.attach_preview(preview)
        return self.layouts

    def opened(self):
        return [p for k, p in self.posted if k == 'toneOpen']

    def test_tone_free_closes_the_workbench_session_then_opens_the_pane(self):
        for page in ('library', 'catalog', 'level'):
            preview = LevelPreview(alive=True, open_session=True, workbench_session=True)
            layouts = self.make(preview)
            self.assertIs(layouts.receive({'type': 'toneFree', 'session': 2, 'page': page}), True)
            self.assertEqual(preview.closed, ['workbench'])
            self.assertEqual(self.opened(), [{'page': page}])
            self.assertIn({'type': 'workbench', 'event': 'session-freed', 'page': page}, self.traced)

    def test_an_unknown_page_or_no_preview_opens_nothing(self):
        preview = LevelPreview(alive=True, workbench_session=True)
        layouts = self.make(preview)
        self.assertIs(layouts.receive({'type': 'toneFree', 'page': 'erase'}), True)
        self.assertEqual((preview.closed, self.opened()), ([], []))
        layouts = self.make(None)
        self.assertIs(layouts.receive({'type': 'toneFree', 'page': 'library'}), True)
        self.assertEqual(self.opened(), [])

    def test_the_launcher_passes_it_to_the_layouts(self):
        launcher = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('layouts.receive(payload)', launcher)


if __name__ == '__main__':
    unittest.main()
