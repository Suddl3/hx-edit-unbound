"""The Floor slots list's heading box (select all): it ticks every shown slot the loaded preset does not use, and unticks
them all once all are ticked, so many slots can go to "Clear N selected…" at once instead of one tick at a time."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import run_js  # noqa: E402


def pick(shown, checked):
    return run_js(['workbench_layout.js'], f'workbenchSlotsPickAll({shown}, new Set({checked}))')


class TheHeadingBox(unittest.TestCase):
    ROWS = '[{slot: 1}, {slot: 2, here: true}, {slot: 7}, {slot: 12}]'

    def test_it_offers_every_shown_slot_but_the_loaded_presets(self):
        self.assertEqual(pick(self.ROWS, '[]'), {'slots': [1, 7, 12], 'state': 'none'})

    def test_some_ticked_and_all_ticked(self):
        self.assertEqual(pick(self.ROWS, '[7]')['state'], 'some')
        self.assertEqual(pick(self.ROWS, '[1, 7, 12]')['state'], 'all')
        # (a tick on a slot not shown, after a search or a filter, does not count)
        self.assertEqual(pick('[{slot: 1}, {slot: 7}]', '[1, 7, 40]')['state'], 'all')

    def test_nothing_to_select(self):
        self.assertEqual(pick('[{slot: 2, here: true}]', '[]'), {'slots': [], 'state': 'none'})
        self.assertEqual(pick('[]', '[]'), {'slots': [], 'state': 'none'})


class ThePage(unittest.TestCase):
    def setUp(self):
        self.page = (ROOT / 'workbench.html').read_text(encoding='utf-8')

    def test_the_heading_starts_with_the_box_over_the_rows_shown(self):
        at = self.page.index("const pickAll = workbenchSlotsPickAll(slotFilter === 'free' || listView.store ? [] : rows.filter(r => r.slot <= 127 && match(r)), slotChecked);")
        self.assertLess(self.page.index('const match = r =>', at - 400), at)
        self.assertLess(at, self.page.index("header.append(listView.store ? el('span', '', '') : all);"))
        self.assertIn("for (const w of [listView.number, '', 'Name', 'Kind', listView.use, '']) header.append(el('span', '', w));",
                      self.page)

    def test_no_box_over_a_store_floors_store_list(self):
        # (its rows are store numbers, removed one at a time: a box there would tick IR slots the list does not show)
        self.assertIn("header.append(listView.store ? el('span', '', '') : all);", self.page)

    def test_a_click_ticks_all_or_none(self):
        self.assertIn('for (const slot of pickAll.slots) { if (pickAll.state === \'all\') slotChecked.delete(slot); '
                      'else slotChecked.add(slot); }', self.page)


if __name__ == '__main__':
    unittest.main()
