"""A store build's capture page: the tick moves between the Lite rows (a click asks the library, the redraw ticks the
row); the Full row has no tick (a Full goes on from the Captures panel), and no empty "On the Floor" heading."""
import json
import unittest

import test_store_version_names as names
from test_store_version_names import AC30, NODE, STATUS, node_value, page, page_prelude


C30 = {'id': 'c30', 'name': 'Matchless C-30', 'gear': 'amp', 'irSlots': [], 'versionSlots': {}, 'canTrain': True,
       'versions': [], 'defaultVersion': 'original', 'fullCapable': True, 'floorModels': {'original': 16, 'full': 15},
       'floorLite': {'original': {'state': 'on-floor', 'idx': 16, 'text': 'Model 16'}},
       'floorStore': {'state': 'on-floor', 'idx': 15}, 'floorStoreText': 'Model 15'}


@unittest.skipUnless(NODE, 'node is not installed')
class TickTests(unittest.TestCase):
    def rows(self, row, then=''):
        return names.StorePageTests.rows(names.StorePageTests(), row, then=then)

    def radios(self, row, then=''):
        lib = dict(names.StorePageTests.LIB, rows=[row])
        return node_value(page_prelude(lib, STATUS), f'(() => {{ const row = {json.dumps(row)}; libVersions(row); '
                          'const rows = made.filter(n => /^ver( |$)/.test(n.cls || "")); '
                          f'{then} return rows.map(n => ({{on: / on( |$)/.test(n.cls), hidden: n.children[0].style.visibility === "hidden", '
                          'disabled: n.children[0].disabled, text: all(n)})).concat([askedAll]); })()')

    def test_a_click_on_a_lite_rows_tick_asks_the_library(self):
        found = self.radios(AC30, then='rows[1].children[0].onclick(); rows[0].children[0].onclick();')
        asked = found.pop()
        self.assertEqual(asked, [['levels', {'do': 'versionDefault', 'arg': 'ac', 'key': 'light16'}],
                                 ['levels', {'do': 'versionDefault', 'arg': 'ac', 'key': 'original'}]])
        self.assertEqual([r['disabled'] for r in found[:3]], [False, False, False])
        # (the library's answer redraws the page: the row it names is ticked)
        redrawn = self.radios(dict(AC30, defaultVersion='light16'))[:-1]
        self.assertEqual([r['on'] for r in redrawn], [False, True, False, False])

    def test_the_full_row_has_no_tick_and_says_where_a_full_comes_from(self):
        found = self.radios(C30)[:-1]
        self.assertEqual([(r['on'], r['hidden']) for r in found], [(True, False), (False, True)])
        self.assertIn('Drag the Full from the Captures panel.', found[1]['text'])
        self.assertNotIn('Drag the Full', found[0]['text'])


@unittest.skipUnless(NODE, 'node is not installed')
class FloorHeadingTests(unittest.TestCase):
    def test_no_empty_on_the_floor_heading_on_a_store_build(self):
        lib = dict(names.StorePageTests.LIB, rows=[C30])
        # (HX Edit's link to the store in place, live: the section is the store preview's Preview row alone, no heading)
        found = node_value(page_prelude(lib, dict(STATUS, text='')) + '\n' + _piece('function libFloorActions(row) {'),
                           f'libFloorActions({json.dumps(C30)}).children.map(c => c.tag).join(",")')
        self.assertEqual(found, 'div')
        lib = dict(lib, floorStore=dict(lib['floorStore'], live=False))
        found = node_value(page_prelude(lib, dict(STATUS, text='')) + '\n' + _piece('function libFloorActions(row) {'),
                           f'libFloorActions({json.dumps(C30)}).children.length')
        self.assertEqual(found, 0)
        side = page()
        side = side[side.index('function libSide(row) {'):]
        self.assertIn('const floorShown = floorBox.childElementCount > 0 || storeBox.childElementCount > 0;', side)
        self.assertIn('body.append(h, kv, ...(floorShown ? [floorBox] : []), versBox);', side)

    def test_the_library_window_full_row_too(self):
        card = (names.ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("if (key === 'full') { pick.style.visibility = 'hidden'; verdict.textContent = 'Drag the Full from the Captures panel.'; }", card)


def _piece(start):
    text = page()
    begin = text.index(start)
    return text[begin:text.index('\n}\n', begin) + 3]


if __name__ == '__main__':
    unittest.main()
