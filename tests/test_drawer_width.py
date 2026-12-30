"""The Captures drawer's width: dragged by its right edge, held to 300..640 px (and 45% of the window), kept in settings.json
like the layout and the scene pin, and restored at the next launch. No editor process, no device."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbench  # noqa: E402
from test_focus_view import NODE, run_js  # noqa: E402


def page():
    return (ROOT / 'workbench.html').read_text(encoding='utf-8')


def launcher():
    return (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')


def between(text, start, end):
    return text[text.index(start):text.index(end, text.index(start))]


def clamp(width, window):
    return run_js(['workbench_layout.js'], f'workbenchDrawerWidth({width}, {window})')


class SettingTests(unittest.TestCase):
    def test_the_width_is_kept_in_settings_held_to_its_range_and_the_default_is_wider_than_before(self):
        self.assertEqual(workbench.DRAWER_WIDTH, 'workbenchDrawerWidth')
        self.assertEqual(workbench.DRAWER_WIDTH_DEFAULT, 268 + 60)
        self.assertEqual(workbench.drawer_width_of({}), 328)
        self.assertEqual(workbench.drawer_width_of(None), 328)
        self.assertEqual(workbench.drawer_width_of({'workbenchDrawerWidth': 450}), 450)
        self.assertEqual(workbench.drawer_width_of({'workbenchDrawerWidth': 449.6}), 450)
        self.assertEqual(workbench.drawer_width_of({'workbenchDrawerWidth': 100}), 300)
        self.assertEqual(workbench.drawer_width_of({'workbenchDrawerWidth': 5000}), 640)
        for bad in ('450', True, None, [450], {'w': 450}, float('nan'), float('inf')):
            self.assertEqual(workbench.drawer_width_of({'workbenchDrawerWidth': bad}), 328)
            self.assertIsNone(workbench.checked_drawer_width(bad))
        self.assertEqual(workbench.checked_drawer_width(512), 512)
        self.assertEqual(workbench.checked_drawer_width(-3), 300)

    def test_the_launcher_saves_the_drag_and_hands_the_kept_width_to_the_page(self):
        text = launcher()
        handler = between(text, "if name == 'drawerWidth':", "if name == 'menu':")
        for piece in ('choice = checked_drawer_width(value)', 'nam_catalog.save_setting(DRAWER_WIDTH, choice)', 'workbench.show_options(menu_options())'):
            self.assertIn(piece, handler)
        self.assertIn("'drawerWidth': drawer_width_kept(),", text)
        self.assertIn('return drawer_width_of(nam_catalog.load_settings())', between(text, 'def drawer_width_kept():', 'def menu_options():'))
        self.assertIn('DRAWER_WIDTH, checked_drawer_width', between(text, 'from workbench import (LAYOUT,', ')'))

    def test_a_width_saved_then_read_back_is_the_same_width(self):
        settings = {}
        settings[workbench.DRAWER_WIDTH] = workbench.checked_drawer_width(437)     # (the launcher's save_setting)
        self.assertEqual(workbench.drawer_width_of(settings), 437)


@unittest.skipUnless(NODE, 'node is not installed')
class ClampTests(unittest.TestCase):
    def test_held_between_300_and_640_and_45_percent_of_the_window(self):
        self.assertEqual(clamp(400, 1600), 400)
        self.assertEqual(clamp(100, 1600), 300)
        self.assertEqual(clamp(900, 1600), 640)
        self.assertEqual(clamp(900, 1200), 540)           # 45% of 1200
        self.assertEqual(clamp(450, 1000), 450)           # 45% of 1000 is 450
        self.assertEqual(clamp(451, 1000), 450)
        self.assertEqual(clamp(900, 500), 300)            # a small window: the least wins
        self.assertEqual(clamp(420.4, 1600), 420)

    def test_not_a_number_is_the_default_held_the_same_way(self):
        for bad in ('undefined', 'null', '"x"', 'NaN', 'Infinity'):
            self.assertEqual(clamp(bad, 1600), 328)
        self.assertEqual(clamp('undefined', 600), 300)    # (45% of 600 is 270: the least wins)
        self.assertEqual(clamp(500, 'undefined'), 500)    # (window not known: the 640 px only)
        self.assertEqual(clamp(900, 0), 640)

    def test_a_width_nobody_chose_gives_way_to_the_chain(self):
        fn = between(page(), 'function setDrawerWidth(width) {', '\n}') + '\n}'
        fn = fn if fn.startswith('function') else 'function setDrawerWidth(width) {' + fn
        got = run_js(['workbench_layout.js'], '(() => { let innerWidth, said; const document = {documentElement: {style: {setProperty(_, v) { said = v; }}}}; ' + fn +
                     '; return [[328, 1600], [328, 1140], [328, 1139], [328, 1114], [undefined, 1114], [328, 1000], [400, 1114]].map(([w, window]) => { innerWidth = window; setDrawerWidth(w); return said; }); })()')
        self.assertEqual(got, ['328px', '328px', '327px', '302px', '302px', '300px', '400px'])     # (400: dragged, as the player set it)


class PageTests(unittest.TestCase):
    def test_the_page_restores_the_kept_width_and_asks_to_keep_a_dragged_one(self):
        text = page()
        self.assertIn('width: var(--drawer-w, 328px)', text)
        self.assertIn('setDrawerWidth(options.drawerWidth);', between(text, "message.type === 'options'", 'drawFirmwareNote()'))
        self.assertIn("ask('drawerWidth', kept);", text)
        self.assertIn("workbenchDrawerWidth(width, innerWidth) + 'px'", text)
        self.assertIn("addEventListener('resize', () => { setDrawerWidth(options.drawerWidth);", text)

    def test_the_handle_is_a_thin_col_resize_edge_that_ask_only_where_the_drawer_is_that_column(self):
        text = page()
        css = between(text, '.dgrip {', '.drawer[hidden] ~ .dgrip')
        for piece in ('cursor: col-resize', 'width: 8px', 'justify-self: end'):
            self.assertIn(piece, css)
        self.assertIn('<div class="dgrip" id="dgrip"', text)
        self.assertIn('.lay-classicplus .dgrip, .lay-stage .dgrip { display: none; }', text)
        self.assertIn('text-overflow: ellipsis', between(text, '.caprow small {', '}'))


if __name__ == '__main__':
    unittest.main()
