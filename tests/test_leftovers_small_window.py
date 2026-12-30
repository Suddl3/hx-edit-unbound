"""Smaller windows: the chain fits the board's room (leftovers 2026-12-04, item 6). Rig on stage at 1280x720 with a
drawer open has about 738 px for the chain; it was drawn at least 800 px wide (its places at least 868 px) and the
board hides what is wider, so the right end (the last places and the output) was cut off. No HX Edit or browser: the
rooms below are worked out from workbench.html's own CSS numbers, and the page's text is checked to use the rule."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
LAYOUT = ROOT / 'workbench_layout.js'
PAGE = (ROOT / 'workbench.html').read_text(encoding='utf-8')
NODE = shutil.which('node')
WINDOW = 1280


def px(pattern):
    return [float(x) for x in re.search(pattern, PAGE).groups()]


def rooms():
    """The chain's room in a 1280 px wide window, for each layout, with and without a drawer: the board's width less
    its padding and the path's name tag (sizes.TAG), as drawChain works it out."""
    stage_top, stage_right, stage_bottom, stage_left = px(
        r'\.lay-stage > \.board \{[^}]*padding: (\d+)px (\d+)px (\d+) (\d+)px;')
    stage_drawer_left, = px(r'\.lay-stage\.with-drawer > \.board \{ padding-left: (\d+)px; \}')
    stage_tag, = px(r'TILE_W: Math\.round\(Math\.max\(76, H \* 1\.15\)\), TAG: (\d+)\}')
    rail, = px(r'\.app \{ height: 100%; display: grid; grid-template: 58px auto minmax\(0, 1fr\) / (\d+)px auto')
    drawer, = px(r'  \.drawer \{ grid-column: 2; grid-row: 2 / 4; width: var\(--drawer-w, (\d+)px\); border-right: 1px')
    board_x, = px(r'  \.board \{ position: relative; padding: 12px (\d+)px 10px;')
    work_tag, = px(r'workbench: \{[^}]*TAG: (\d+)\}')
    classic_side, = px(r'\.app\.lay-classicplus \{ grid-template: 58px auto minmax\(0, 1fr\) / (\d+)px')
    classic_margin, classic_pad = px(r'\.lay-classicplus > \.board \{ margin: 10px (\d+)px 0; padding: 0 (\d+)px 8px;')
    return {
        'stage': WINDOW - stage_left - stage_right - stage_tag,
        'stage + drawer': WINDOW - stage_drawer_left - stage_right - stage_tag,
        'workbench': WINDOW - rail - 2 * board_x - work_tag,
        'workbench + drawer': WINDOW - rail - (drawer + 1) - 2 * board_x - work_tag,
        'classicplus': WINDOW - classic_side - 2 * classic_margin - 2 - 2 * classic_pad,
    }


@unittest.skipUnless(NODE, 'Node.js is not installed')
class SmallWindowTests(unittest.TestCase):
    def chain(self, room, tile):
        source = (f'const L = require({json.dumps(str(LAYOUT))}); const w = L.workbenchChainWidth({room});'
                  f'console.log(JSON.stringify({{width: w, ...L.workbenchChainPlaces(w, {tile}, 74)}}));')
        done = subprocess.run([NODE, '-e', source], capture_output=True, text=True, check=True, timeout=10)
        return json.loads(done.stdout)

    def test_the_rooms_at_1280(self):
        found = rooms()
        self.assertAlmostEqual(found['stage + drawer'], 738)   # (the window the fault was seen in)
        for name, room in found.items():
            self.assertGreater(room, 600, name)

    def test_every_layout_fits_its_chain_at_1280(self):
        for name, room in rooms().items():
            with self.subTest(name):
                g = self.chain(room, 105)
                self.assertLessEqual(g['width'], room)             # (the output's button: the last 64 px of it)
                self.assertLessEqual(g['end'], g['width'] - 64)     # (the last place ends before the output)
                self.assertGreater(g['tile'], 40)

    def test_wide_rooms_are_drawn_as_before(self):
        for room in (900, 1028, 1600):
            g = self.chain(room, 105)
            self.assertEqual(g['width'], room)
            self.assertEqual(g['end'], room - 74)
            self.assertEqual(g['tile'], min(105, (room - 74 - 74) / 8 - 18))

    def test_a_tiny_room_keeps_eight_usable_places(self):
        g = self.chain(300, 105)
        self.assertEqual(g['step'], 60)
        self.assertEqual(g['tile'], 42)

    def test_the_page_uses_the_rule(self):
        self.assertIn('room = board.clientWidth - parseFloat(style.paddingLeft)', PAGE)
        self.assertIn('width = workbenchChainWidth(room);', PAGE)
        # (a chain wider than its room scrolls, however wide the window: a drawer can take the room)
        self.assertIn("board.classList.toggle('wider', width > Math.ceil(room));", PAGE)
        self.assertIn('.board.wider { overflow-x: auto;', PAGE)
        self.assertIn('const {end, step, tile} = workbenchChainPlaces(width, TILE_W, X0);', PAGE)
        self.assertNotIn('Math.max(800, board.clientWidth', PAGE)


if __name__ == '__main__':
    unittest.main()
