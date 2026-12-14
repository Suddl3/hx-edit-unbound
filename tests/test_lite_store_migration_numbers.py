"""A capture sent to the store before the Lite migration keeps off the numbers the migration still needs.

On a Floor whose store holds its Lite captures, an IR-slot Lite moves to the store number of its own slot (presets on
Model N keep it). A fresh capture sent there otherwise (Put on Floor, Put on block) goes to the lowest free number that
is not one of those (floor_capture_store.fresh_number, sent with that number); when every free number is one, the send
is refused with words that say they are kept. The library card and the Workbench show the same number. A fake Floor;
temporary folders."""
import dataclasses
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_firmware  # noqa: E402
import floor_lite_store as fls  # noqa: E402
import lite_migration_ui  # noqa: E402
from nam_library import Library, store_key  # noqa: E402

from test_floor_store_queue import add  # noqa: E402
from test_lite_store_client import LITE_READY, LiteFloor  # noqa: E402
from test_lite_store_block_choice import LITE_ONLY, P_BUILD, floor  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402


class SendTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)
        self.key = store_key(self.a, 'pedal')
        path = self.tmp / 'p.wav'
        path.write_bytes(wav(payload(words=627, seed=4)))
        self.library.add_version(self.a, 'pedal', path)
        self.floor = LiteFloor()
        self.asked = []

    def send(self, pending):
        def numbers(library, firmware, listed):
            self.asked.append(listed)
            return list(pending)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', LITE_READY)[0])
        with patch.object(fcs, '_migration_numbers', numbers):
            report = fcs.run_store_session(LITE_READY, self.library, firmware_tools=None, transport=self.floor)
        return dict((k, s) for k, _, s in report.results)[self.key]

    def test_pending_numbers_are_kept_free(self):
        self.assertEqual(self.send((1, 2, 3)), 'ok')
        self.assertEqual(sorted(self.floor.files), [4])
        self.assertEqual(self.library.floor_record(self.key)['idx'], 4)
        self.assertEqual([p.get(fcs.P['idx']) for p in self.floor.params('BEGIN')], [4])   # (sent with its number)
        self.assertIsNone(self.asked[0])                       # (asked first without a LIST, then with the one read)
        self.assertEqual(self.asked[1], [])

    def test_a_number_already_in_the_store_is_not_kept(self):
        self.floor.put(1, bytes([0xE1]) * 16, kind=1, data=b'f' * 64, name='Full 1')
        self.assertEqual(self.send((2,)), 'ok')
        self.assertEqual(sorted(self.floor.files), [1, 3])

    def test_without_pending_numbers_nothing_changes(self):
        self.assertEqual(self.send(()), 'ok')
        self.assertEqual(sorted(self.floor.files), [1])
        self.assertEqual(self.floor.params('BEGIN')[0][fcs.P['idx']], -1)    # (the Floor's lowest free, as before)
        self.assertEqual(len(self.asked), 1)                                # (and no extra LIST)

    def test_every_free_number_kept_refuses_with_the_words(self):
        for n in range(4, 129):
            self.floor.put(n, bytes([n]) * 16, kind=1, data=b'f' * 64, name=f'Full {n}')
        self.assertEqual(self.send((1, 2, 3)), 'refused')
        self.assertNotIn('BEGIN', self.floor.all_ops())
        message = self.library.floor_record(self.key)['message']
        self.assertEqual(message, fcs.MIGRATION_KEEPS.format(numbers='Models 1, 2 and 3'))
        self.assertIn('are kept for NAM Lite captures still in User IR slots', message)


class FullSendTests(unittest.TestCase):
    """A Full sent fresh to a store with the Lite kinds keeps off the migration's numbers too: a Full there would need
    the command-line tool to move."""

    def test_a_full_goes_past_the_pending_numbers(self):
        from test_floor_store_queue import converter
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a = add(library, 1)
            floor_ = LiteFloor()
            self.assertTrue(fcs.queue_capture_action(library, store_key(a, 'full'), 'send', LITE_READY,
                                                     check=lambda path: None)[0])   # (made-up capture: no converter)
            with patch.object(fcs, '_migration_numbers', lambda library, firmware, listed: [1, 2]):
                report = fcs.run_store_session(LITE_READY, library, firmware_tools=None, transport=floor_,
                                               convert=converter())
            self.assertEqual([s for _, _, s in report.results], ['ok'])
            self.assertEqual(sorted(floor_.files), [3])
            self.assertEqual(floor_.files[3]['kind'], 1)


class RemoveNotOfferedTests(unittest.TestCase):
    def test_a_stored_light16_comes_off_a_build_without_its_block(self):
        from test_lite_store_block_choice import LITE_ONLY, floor as build_floor
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            library = Library(tmp / 'lib')
            a = add(library, 1)
            key = store_key(a, 'light16')
            cid = bytes([0x16]) * 16
            entries = library._read()
            entries[a]['floorLite'] = {'light16': {'state': 'on-floor', 'idx': 12, 'cid': cid.hex()}}
            library._write(entries)                     # (sent from a build with the NAM Lite 16 block)
            floor_ = LiteFloor()
            floor_.put(12, cid, kind=2, layers=16, name='Capture 1')
            lite_only = dataclasses.replace(build_floor(LITE_ONLY), store=LITE_READY.store)   # (the fake's store table)
            self.assertEqual(floor_firmware.lite_store_status(lite_only, 'light16')[0], 'no-block')
            ok, words = fcs.queue_capture_action(library, key, 'remove', lite_only)
            self.assertTrue(ok, words)
            report = fcs.run_store_session(lite_only, library, firmware_tools=None, transport=floor_)
            self.assertEqual(dict((k, s) for k, _, s in report.results)[key], 'ok')
            self.assertEqual(floor_.files, {})
            self.assertNotEqual((library.floor_record(key) or {}).get('state'), 'on-floor')


class CardTests(unittest.TestCase):
    def test_the_card_and_the_workbench_show_the_same_number(self):
        import tone_preview
        import workbench
        build = floor(P_BUILD)
        listed = [SimpleNamespace(idx=1, cid=b'\x01' * 16, kind=1, layers=None, state='ok', name='Full', crc=1)]
        with patch.object(fcs, '_migration_numbers', lambda library, firmware, got: [1, 2, 3]):
            view = tone_preview.card_floor_store(build, None, listed, library=object())
        self.assertEqual(view['nextFree'], 4)
        slots = workbench.store_slots_view(build.store, listed, 'live', {}, kept=[1, 2, 3])
        self.assertEqual(slots['nextFree'], 4)
        self.assertEqual(tone_preview.card_floor_store(build, None, listed)['nextFree'], 2)   # (no library: as before)
        full = [SimpleNamespace(idx=n, cid=bytes([n]) * 16, kind=1, layers=None, state='ok', name='F', crc=1)
                for n in range(4, 129)]
        with patch.object(fcs, '_migration_numbers', lambda library, firmware, got: [1, 2, 3]):
            view = tone_preview.card_floor_store(build, None, full, library=object())
        self.assertEqual((view['nextFree'], view.get('keptFree')), (None, True))
        slots = workbench.store_slots_view(build.store, full, 'live', {}, kept=[1, 2, 3])
        self.assertEqual((slots['nextFree'], slots.get('keptFree')), (None, True))


class WorkbenchTests(unittest.TestCase):
    def test_library_view_works_the_kept_numbers_out_from_its_list(self):
        """The Workbench's next number comes from the same records and LIST as the card's and the send's (not the
        migration notice's last result)."""
        import workbench
        build = floor(P_BUILD)
        lite = {v: (*floor_firmware.lite_store_status(build, v), list(floor_firmware.store_blocks(build, v)))
                for v in ('original', 'light16', 'light14', 'pedal')}
        listed = [SimpleNamespace(idx=1, cid=b'\x01' * 16, kind=1, layers=None, state='ok', name='Full', crc=1)]
        c = {n: f'{n:064x}' for n in (2, 3)}
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            library.slot_contents = lambda remembered=False: {2: c[2], 3: c[3]}
            library.content_store_ids = lambda: {c[2]: (b'\x02' * 16, 'original'), c[3]: (b'\x03' * 16, 'pedal')}
            store = ('ready', '', True, (build.store, listed, 'live', None), lite)
            view = workbench.library_view(library, None, store, {'pending': [], 'dismissed': True})
            self.assertEqual(view['storeSlots']['nextFree'], 4)
            import tone_preview                                                    # (the card: the same answer)
            self.assertEqual(tone_preview.card_floor_store(build, None, listed, library=library)['nextFree'], 4)
            library.slot_contents = lambda remembered=False: {}
            self.assertEqual(workbench.library_view(library, None, store, None)['storeSlots']['nextFree'], 2)


class OwnSlotTests(unittest.TestCase):
    """A capture that is itself waiting in IR slot N for the migration goes to store number N when it is free, so the
    migration's row for N is then done; any other capture keeps off N."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.x, self.other = add(self.library, 1), add(self.library, 2)
        self.payloads = {}
        for identity, seed in ((self.x, 4), (self.other, 5)):
            self.payloads[identity] = payload(words=627, seed=seed)
            path = self.tmp / f'p{seed}.wav'
            path.write_bytes(wav(self.payloads[identity]))
            self.library.add_version(identity, 'pedal', path)
        # (IR 1 and 2 hold other Lites; IR 3 holds X's Pedal: the migration keeps 1, 2 and 3)
        c = {n: f'{n:064x}' for n in (1, 2)}
        cx = fls.content_id(self.payloads[self.x])
        self.contents = {1: c[1], 2: c[2], 3: cx}
        self.ids = {c[1]: (b'\x11' * 16, 'original'), c[2]: (b'\x12' * 16, 'original'),
                    cx: (fls.lite_cid(self.payloads[self.x]), 'pedal')}
        self.library.slot_contents = lambda remembered=False: dict(self.contents)
        self.library.content_store_ids = lambda: dict(self.ids)
        self.floor = LiteFloor()

    def send(self, identity):
        key = store_key(identity, 'pedal')
        self.assertTrue(fcs.queue_capture_action(self.library, key, 'send', LITE_READY)[0])
        report = fcs.run_store_session(LITE_READY, self.library, firmware_tools=None, transport=self.floor)
        self.assertEqual(dict((k, s) for k, _, s in report.results)[key], 'ok')
        return self.library.floor_record(key)['idx']

    def listed(self):
        return fcs.StoreClient(self.floor, LITE_READY.store).list().data

    def test_the_capture_goes_to_its_own_slots_number_and_another_keeps_off_it(self):
        self.assertEqual(sorted(lite_migration_ui.migration_numbers(self.library, LITE_READY, [])), [1, 2, 3])
        self.assertEqual(self.send(self.other), 4)
        self.assertEqual(self.send(self.x), 3)
        self.assertEqual(sorted(self.floor.files), [3, 4])
        # (its migration row is then done, not blocked, and the migration no longer needs number 3)
        import floor_lite_migration
        plan = floor_lite_migration.plan({3: ('X', self.payloads[self.x])}, self.listed(), store=LITE_READY.store,
                                         firmware=LITE_READY, move_fulls=False)
        self.assertEqual([(row.slot, row.action) for row in plan.rows], [(3, 'done')])
        self.assertEqual(sorted(lite_migration_ui.migration_numbers(self.library, LITE_READY, self.listed())), [1, 2])

    def test_the_card_and_the_workbench_show_its_own_number(self):
        import json
        import tone_preview
        import workbench
        from test_lite_store_block_choice import NODE, node, source
        listed = self.listed()
        view = tone_preview.card_floor_store(LITE_READY, None, listed, library=self.library)
        own = {store_key(self.x, 'pedal'): 3}
        self.assertEqual((view['nextFree'], view['ownFree']), (4, own))
        lite = {v: (*floor_firmware.lite_store_status(LITE_READY, v), list(floor_firmware.store_blocks(LITE_READY, v)))
                for v in ('original', 'light16', 'light14', 'pedal')}
        slots = workbench.library_view(self.library, None, ('ready', '', True, (LITE_READY.store, listed, 'live', None),
                                                            lite), None)['storeSlots']
        self.assertEqual((slots['nextFree'], slots['ownFree']), (4, own))
        if not NODE:
            return
        capture = {'id': self.x, 'versions': [{'key': 'pedal'}], 'floorStore': None, 'floorLite': {}}
        for name, start, end, call in (
                ('library_card.html', '  const STORE_VARIANTS', '  function renderLiteStore(capture) {', 'storeVariantFacts(capture)'),
                ('workbench.html', 'const STORE_VARIANTS', 'function libStoreActions(row) {', 'storeVariantFacts(capture, floorStore)')):
            page = source(name)
            lib = {'storeSlots': {**slots, 'state': 'read'}}
            facts = node(f'let floorStore = {json.dumps(view)}, capture = {json.dumps(capture)}, lib = {json.dumps(lib)}, '
                         'blockModel = null;\nconst el = () => null;\n' + page[page.index(start):page.index(end)] +
                         f'\nprocess.stdout.write(JSON.stringify({call}.map(f => [f.key, f.lands])));')
            self.assertEqual(dict(facts)['pedal'], '\u2192 Model 3', name)
            self.assertEqual(dict(facts)['original'], '\u2192 Model 4', name)

    def test_when_its_number_is_taken_it_goes_as_any_other(self):
        self.floor.put(3, bytes([0xE3]) * 16, kind=1, data=b'f' * 64, name='Full 3')
        self.assertEqual(self.send(self.x), 4)

    def test_fresh_number(self):
        store = LITE_READY.store
        kept = {1: None, 2: b'\x02' * 16, 3: b'\x03' * 16}
        self.assertEqual(fcs.fresh_number(store, set(), kept, b'\x03' * 16), 3)
        self.assertEqual(fcs.fresh_number(store, set(), kept, b'\x09' * 16), 4)
        self.assertEqual(fcs.fresh_number(store, {3}, kept, b'\x03' * 16), 4)
        self.assertEqual(fcs.fresh_number(store, set(), [1, 2, 3]), 4)          # (numbers only: as before)


class NumbersTests(unittest.TestCase):
    """lite_migration_ui.migration_numbers: detect's pending IR slots, from the library's records."""

    def library(self, contents, ids):
        return SimpleNamespace(slot_contents=lambda remembered=False: contents, content_store_ids=lambda: ids)

    def test_the_numbers(self):
        c = {n: f'{n:064x}' for n in range(1, 6)}
        cid = {n: bytes([n]) * 16 for n in range(1, 6)}
        lib = self.library({1: c[1], 2: c[2], 3: c[3], 5: c[5]},
                           {c[1]: (cid[1], 'original'), c[3]: (cid[3], 'light16'), c[5]: (cid[5], 'pedal')})
        held = [SimpleNamespace(idx=1, cid=cid[1], kind=2, layers=0, state='ok')]
        # (P build: 1 already there; 2 unknown counts; 3 and 5 still to move)
        self.assertEqual(lite_migration_ui.migration_numbers(lib, floor(P_BUILD), held), {2: None, 3: cid[3], 5: cid[5]})
        # (Lite-only: the Light 16 and the Pedal cannot go to this store, so the migration needs no number for them)
        self.assertEqual(lite_migration_ui.migration_numbers(lib, floor(LITE_ONLY), held), {2: None})
        self.assertEqual(sorted(lite_migration_ui.migration_numbers(lib, floor(P_BUILD), None)), [1, 2, 3, 5])
        broken = SimpleNamespace(slot_contents=None, content_store_ids=None)
        self.assertEqual(lite_migration_ui.migration_numbers(broken, floor(P_BUILD), held), {})
        self.assertEqual(fcs._migration_numbers(lib, floor(P_BUILD), held), {2: None, 3: cid[3], 5: cid[5]})


if __name__ == '__main__':
    unittest.main()
