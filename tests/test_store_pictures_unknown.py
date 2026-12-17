"""A Floor with a capture store: a store number that the store's last whole LIST shows, held by no library capture
(a capture put there from another PC, or moved from an IR slot by the Lite migration), keeps a picture picked from
the LIST's name, as an IR-slot capture had: in the look that is written, on the Floor look page and in the Workbench's
store captures. A library capture still wins its number; a damaged entry and a number not in the LIST are not there.
With no LIST yet a look names no number it has not heard about (it never clears one). No device, no HX Edit."""
import json
from pathlib import Path
import tempfile
import unittest

import capture_icons
import floor_send
import floor_store
import nam_library
import workbench

from test_floor_capture_store import StoreEntry
from test_lite_store_client import LITE
from test_store_floor_views import NODE, js

ON = lambda idx: {'idx': idx, 'state': 'on-floor'}          # noqa: E731
KLON = 'a' * 64


def entry(idx, name, kind=2, layers=0, state='ok'):
    return StoreEntry(idx=idx, cid=bytes([idx]) * 16, name=name, kind=kind, layers=layers, state=state)


KLON_ENTRY = {'name': 'Klon', 'icon': capture_icons.known_icons()[0], 'floorStore': ON(5)}
LISTED = [StoreEntry(idx=5, cid=nam_library.full_cid(KLON, KLON_ENTRY), name='Klon on the Floor', kind=1),   # (the library's)
          entry(21, 'Deluxe Reverb L16', layers=16),                     # (not in the library: a Lite 16)
          entry(23, 'Plexi Lead', layers=0),
          entry(29, 'Big Muff PED', kind=3, layers=None),
          entry(40, 'Broken thing', state='damaged')]


class Library:
    pictures = None

    def __init__(self, folder):
        self.folder = Path(folder)

    def entries(self):
        return {KLON: dict(KLON_ENTRY)}

    def payload_metadata(self):
        return {}


class Memory:
    def slots(self):
        return [[3, 'Old IR-slot capture', 'ab' * 32]]


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(folder.name)
        self.addCleanup(floor_store.set_store_list, None)

    def heard(self, listed):
        floor_store.set_store_list(lambda: listed)


class StoreSlotsTests(Base):
    def test_numbers_in_the_list_held_by_no_library_capture_are_there_by_their_name(self):
        slots, payloads = floor_store.store_slots(self.library.entries(), listed=LISTED)
        self.assertEqual(sorted(slots), [5, 21, 23, 29])
        self.assertEqual(slots[5]['contentId'], KLON)                      # (the library wins its number)
        pictures = floor_store.slot_pictures(slots, payloads)
        self.assertEqual(pictures[21]['ident'], capture_icons.pick('Deluxe Reverb L16'))
        self.assertEqual(pictures[29]['ident'], capture_icons.pick('Big Muff PED'))
        self.assertEqual(payloads[slots[21]['contentId']]['version'], 'light16')
        self.assertIsNone(payloads[slots[21]['contentId']]['id'])

    def test_without_a_list_only_the_librarys(self):
        slots, _ = floor_store.store_slots(self.library.entries())
        self.assertEqual(sorted(slots), [5])


class LookTests(Base):
    def look(self):
        return floor_send.store_contents(self.library, Memory(), {'floorStoreSeen': True})['nam']['slots']

    def test_the_look_names_them_and_clears_only_numbers_the_list_says_are_empty(self):
        self.heard(LISTED)
        slots = self.look()
        self.assertEqual(set(slots), {str(n) for n in range(1, 129)})
        self.assertEqual({k for k, v in slots.items() if v is not None}, {'5', '21', '23', '29'})
        self.assertEqual(slots['21'].get('ident') or Path(slots['21']['picture']).stem, capture_icons.pick('Deluxe Reverb L16'))
        self.assertIsNone(slots['40'])                                     # (damaged: the model's picture)
        self.assertIsNone(slots['3'])

    def test_with_no_list_yet_a_look_clears_nothing_it_has_not_heard_about(self):
        self.heard(None)
        slots = self.look()
        self.assertEqual(set(slots), {'5'})                               # (every other number keeps what it shows)

    def test_a_list_that_cannot_be_asked_is_no_list(self):
        def broken():
            raise RuntimeError('no')
        floor_store.set_store_list(broken)
        self.assertEqual(set(self.look()), {'5'})

    def test_the_floor_look_page(self):
        self.heard(LISTED)
        view = floor_store.page_view(self.library, Memory(), {'floorStoreSeen': True})
        rows = {row['slot']: row for row in view['slots']}
        self.assertEqual(sorted(rows), [5, 21, 23, 29])
        self.assertEqual((rows[21]['name'], rows[21]['id'], rows[21]['icon']),
                         ('Deluxe Reverb L16', None, capture_icons.pick('Deluxe Reverb L16')))

    def test_a_floor_without_a_store_is_unchanged(self):
        self.heard(LISTED)
        got = floor_send.store_contents(self.library, Memory(), {})['nam']['slots']
        self.assertEqual(set(got), {'3'})

    def test_the_launcher_hands_over_the_list(self):
        source = (Path(floor_store.__file__).parent / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('floor_store.set_store_list(lambda: live_store.listing(FLOOR_STORE_SESSION)[0])', source)


class WorkbenchTests(Base):
    def test_the_store_slots_view_gives_a_picture_and_a_kind(self):
        view = workbench.store_slots_view(LITE, LISTED, 'live', self.library.entries())
        slot = next(s for s in view['slots'] if s['idx'] == 21)
        self.assertIsNone(slot['id'])
        self.assertEqual(slot['icon'], capture_icons.pick('Deluxe Reverb L16'))
        self.assertEqual(slot['gear'], capture_icons.gear_of('Deluxe Reverb L16'))
        muff = next(s for s in view['slots'] if s['idx'] == 29)
        self.assertEqual(muff['gear'], 'pedal')
        mine = next(s for s in view['slots'] if s['idx'] == 5)
        self.assertNotIn('icon', mine)                                     # (the library row's own picture is used)

    def test_the_kind_is_read_from_the_same_pick(self):
        self.assertEqual(capture_icons.gear_of('Big Muff PED'), 'pedal')
        self.assertIsNone(capture_icons.gear_of('qqqq zzzz'))              # (no word matched: NAM Other)
        group = {'amp': 'amp', 'rig': 'amp-cab', 'cab': 'cab', 'pedal': 'pedal'}
        for name in ('Deluxe Reverb L16', 'Plexi Lead', 'Marshall 4x12 cab'):
            gear = capture_icons.gear_of(name)
            self.assertIn(gear, set(group.values()) | {None}, name)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_workbenchs_store_captures_use_it(self):
        ss = {'state': 'read', 'lite': True, 'slots': [
            {'idx': 21, 'name': 'Deluxe Reverb L16', 'state': 'ok', 'id': None, 'variant': 'light16', 'icon': 'amp_x', 'gear': 'amp'},
            {'idx': 5, 'name': 'Klon', 'state': 'ok', 'id': 'k', 'variant': 'full', 'icon': 'ignored', 'gear': 'pedal'}]}
        rows = [{'id': 'k', 'name': 'Klon', 'icon': 'klon', 'gear': 'pedal'}]
        found = js(f'workbenchStoreCaptures({json.dumps(ss)}, {json.dumps(rows)})')['items']
        self.assertEqual([(c['slot'], c['icon'], c['gear']) for c in found], [(5, 'klon', 'pedal'), (21, 'amp_x', 'amp')])


if __name__ == '__main__':
    unittest.main()
