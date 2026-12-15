"""A Floor without a capture store (floor_firmware.store_shown false): the library's store records, from a Floor that had
one, are kept in the catalog but none counts as on the Floor. No store numbers or badges, "On the Floor" only from the
User IR slots, and one quiet line that the capture has store records this Floor does not use. With the store shown the
rows are as before. Synthetic captures only; no device, no HX Edit."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import nam_library  # noqa: E402
from nam_library import Library, library_row, render_library  # noqa: E402
from nam_sidebar import sidebar_rows  # noqa: E402
import workbench  # noqa: E402

from test_floor_store_queue import add  # noqa: E402
from test_focus_view import NODE, run_js  # noqa: E402

STORED = {'name': 'Jet City', 'gear': 'amp', 'irSlots': [11], 'slotState': 'verified',
          'floorStore': {'state': 'on-floor', 'idx': 3, 'crc': 1},
          'floorLite': {'light16': {'state': 'on-floor', 'idx': 8, 'cid': 'ab' * 16},
                        'light14': {'state': 'needs-resend', 'idx': 9}}}
STORE_KEYS = ('floorStore', 'floorStoreText', 'floorWhere', 'floorModels', 'onFloor', 'floorLite')


def rows_of(page):
    """The rows JSON of the library page (render_library's $rows)."""
    start = page.index('[{"id": ')
    return json.JSONDecoder().raw_decode(page[start:])[0]


class LibraryRowTests(unittest.TestCase):
    def test_with_the_store_shown_the_row_is_as_before(self):
        row = library_row('k', STORED, store_shown=True)
        self.assertEqual(row, library_row('k', STORED))
        self.assertEqual(row['floorModels'], {'full': 3, 'light16': 8, 'light14': 9})
        self.assertEqual(row['floorStoreText'], 'Model 3')
        self.assertIn('Model 3', row['floorWhere'])
        self.assertTrue(row['onFloor'])
        self.assertEqual(set(row['floorLite']), {'light16', 'light14'})
        self.assertNotIn('storeUnused', row)

    def test_without_a_store_its_records_are_not_on_the_floor(self):
        kept = copy.deepcopy(STORED)
        row = library_row('k', STORED, store_shown=False)
        self.assertEqual((row['floorStore'], row['floorStoreText'], row['floorModels'], row['floorLite']),
                         (None, '', {}, {}))
        self.assertEqual(row['floorWhere'], 'Lite: IR 11')          # (the IR slot only)
        self.assertTrue(row['onFloor'])                              # (in User IR slot 11)
        self.assertIs(row['storeUnused'], True)
        self.assertNotRegex(json.dumps(row), r'Model \d')
        self.assertEqual(STORED, kept)                               # (the records are left as they were)
        # the rest of the row is as with the store shown
        shown = library_row('k', STORED)
        self.assertEqual({k: v for k, v in row.items() if k not in STORE_KEYS + ('storeUnused',)},
                         {k: v for k, v in shown.items() if k not in STORE_KEYS})

    def test_without_a_store_and_no_ir_slot_it_is_only_on_this_pc(self):
        value = dict(STORED, irSlots=[])
        row = library_row('k', value, store_shown=False)
        self.assertFalse(row['onFloor'])
        self.assertEqual(row['floorWhere'], nam_library.FLOOR_NOWHERE)
        self.assertTrue(library_row('k', value)['onFloor'])          # (as before, with the store shown)

    def test_a_capture_with_no_store_number_has_no_unused_line(self):
        for value in ({'name': 'Fig', 'irSlots': [5]}, {'name': 'Fig', 'floorStore': {'state': 'on-floor', 'queued': 'send'}}):
            self.assertNotIn('storeUnused', library_row('k', value, store_shown=False))

    def test_the_library_page_rows(self):
        entries = {'k': STORED, 'm': dict(STORED, irSlots=[])}
        shown = rows_of(render_library(entries))
        self.assertEqual(shown, rows_of(render_library(entries, store_shown=True)))
        self.assertEqual([r['floorModels'] for r in shown], [{'full': 3, 'light16': 8, 'light14': 9}] * 2)
        hidden = rows_of(render_library(entries, store_shown=False))
        self.assertEqual([(r['floorModels'], r['floorStore'], r['onFloor'], r['storeUnused']) for r in hidden],
                         [({}, None, True, True), ({}, None, False, True)])


class FakeLibrary:
    pictures = None

    def __init__(self, entries):
        self._entries = entries

    def entries(self):
        return self._entries


class WorkbenchViewTests(unittest.TestCase):
    def test_the_on_the_floor_count_is_the_ir_slots_without_a_store(self):
        library = FakeLibrary({'a': dict(STORED), 'b': dict(STORED, irSlots=[]), 'c': {'name': 'Plain', 'irSlots': [40]}})
        shown = workbench.library_view(library, shown=True)['rows']
        self.assertEqual(sum(row['onFloor'] for row in shown), 3)
        hidden = workbench.library_view(library, shown=False)['rows']
        self.assertEqual(sum(row['onFloor'] for row in hidden), 2)
        self.assertEqual([row['floorModels'] for row in hidden], [{}, {}, {}])
        self.assertEqual([row.get('storeUnused') for row in hidden], [True, True, None])

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_pages_count_reads_the_rows(self):
        hidden = workbench.library_view(FakeLibrary({'a': dict(STORED), 'b': dict(STORED, irSlots=[])}), shown=False)['rows']
        found = json.loads(run_js(['workbench_layout.js'],
                                  f'JSON.stringify({json.dumps(hidden)}.map(workbenchOnFloor))'))
        self.assertEqual(found, [True, False])

    def test_the_records_are_kept_in_the_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a = add(library, 1)
            library.record_floor_result(a, 'done', state='on-floor', idx=12, crc=1)
            row, = workbench.library_view(library, shown=False)['rows']
            self.assertEqual((row['floorStore'], row['floorStoreText'], row['floorModels'], row['onFloor']),
                             (None, '', {}, False))
            self.assertEqual(library.entries()[a]['floorStore']['idx'], 12)
            again = Library(Path(folder, 'lib'))                        # (and on disk)
            self.assertEqual(again.entries()[a]['floorStore']['idx'], 12)
            row, = workbench.library_view(again, shown=True)['rows']   # (a Floor with a store again: as before)
            self.assertEqual((row['floorStoreText'], row['floorModels'], row['onFloor']), ('Model 12', {'full': 12}, True))
            # (the HX Edit sidebar's rows never read the store records off a store Floor: no store words or numbers)
            side, = sidebar_rows(again, shown=False)
            self.assertNotRegex(json.dumps(side), r'Model \d')
            self.assertEqual(side['verifiedSlots'], [])

    def test_the_capture_panel_says_the_records_are_unused(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("if (row.storeUnused === true) floor.append(el('div', 'note2', "
                      "'In the Floor’s store, not used by this firmware'));", page)


if __name__ == '__main__':
    unittest.main()
