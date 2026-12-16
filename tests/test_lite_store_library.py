"""NAM Lite captures in the Floor's store: the catalog's per-variant records beside the Full's floorStore, the store
keys, the queue, the results, the LIST reconcile (by kind and content id) and the where-line. Synthetic captures only."""
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import floor_lite_store  # noqa: E402
import nam_library  # noqa: E402
from nam_library import Library, floor_where, library_row, split_store_key, store_key  # noqa: E402

FORMAT = (3, 1, 48000, 192000, 4, 32)


def payload(layers=0.0, words=1871, seed=0):
    return struct.pack('<8f', .5, -.5, 3, 2.0, words / 1024, 1.0, 0, layers) + struct.pack('<f', seed) + bytes(8192 - 36)


def wav(data):
    body = (b'WAVE' + b'fmt ' + struct.pack('<I', 16) + struct.pack('<HHIIHH', *FORMAT) + b'data'
            + struct.pack('<I', len(data)) + data)
    return b'RIFF' + struct.pack('<I', len(body)) + body


def add(library, n):
    data = json.dumps({'architecture': 'WaveNet', 'weights': [float(n)], 'config': {}, 'n': n}).encode()
    return library.add_data(data, f'Capture {n}.nam', name=f'Capture {n}')[0]


def entry(idx, cid, kind=2, layers=0, state='ok', crc=7):
    return SimpleNamespace(idx=idx, cid=cid, kind=kind, layers=layers, state=state, crc=crc)


class Listing(list):
    total = None


class KeyTests(unittest.TestCase):
    def test_keys(self):
        a = 'ab' * 32
        self.assertEqual(store_key(a), a)
        self.assertEqual(store_key(a, 'full'), a)
        self.assertEqual(store_key(a, 'light16'), a + ':light16')
        self.assertEqual(split_store_key(a + ':pedal'), (a, 'pedal'))
        self.assertEqual(split_store_key(a), (a, 'full'))
        with self.assertRaises(ValueError):
            split_store_key(a + ':twelve')


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)
        light = self.tmp / 'light.nam'
        light.write_bytes(b'{"light": 16}')
        self.library.add_version(self.a, 'light16', light)

    def record(self, variant):
        return nam_library._record_of(self.library.entries()[self.a], variant)

    def test_a_lite_send_is_queued_beside_the_full(self):
        self.library.queue_floor_action(self.a, 'send')                  # the Full, as before
        words = self.library.queue_floor_action(store_key(self.a, 'light16'), 'send')
        self.assertEqual(words, nam_library.FLOOR_WAITING['send'])
        queue = {item['id']: item for item in self.library.floor_queue()}
        self.assertEqual(set(queue), {self.a, self.a + ':light16'})
        lite = queue[self.a + ':light16']
        self.assertEqual((lite['identity'], lite['variant'], lite['action'], lite['state']),
                         (self.a, 'light16', 'send', 'pending'))
        self.assertEqual(lite['path'].name, f'{self.a}.light16.nam')
        self.assertNotIn('variant', queue[self.a])                       # (the Full's item is as it always was)
        self.assertEqual(self.record('full')['state'], 'pending')

    def test_a_variant_the_capture_does_not_have_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            self.library.queue_floor_action(store_key(self.a, 'light14'), 'send')
        self.assertIn('no Lite 14 version', str(caught.exception))
        self.assertIsNone(self.record('light14'))

    def test_the_check_refuses_with_its_own_words(self):
        def check(path):
            raise floor_lite_store.LiteStoreError('Marked for another layer count than Light 16')
        with self.assertRaises(ValueError) as caught:
            self.library.queue_floor_action(store_key(self.a, 'light16'), 'send', check=check)
        self.assertEqual(str(caught.exception), 'Marked for another layer count than Light 16')

    def test_play_is_full_only(self):
        with self.assertRaises(ValueError):
            self.library.queue_floor_action(store_key(self.a, 'original'), 'play')

    def test_a_result_is_recorded_on_its_variant(self):
        key = store_key(self.a, 'light16')
        self.library.queue_floor_action(key, 'send')
        cid = bytes(range(16))
        self.library.record_floor_result(key, 'done', state='on-floor', idx=5, crc=99, cid=cid)
        self.assertEqual(self.record('light16'), {'state': 'on-floor', 'idx': 5, 'crc': 99, 'cid': cid.hex()})
        self.assertIsNone(self.record('full'))
        where = floor_where(self.library.entries()[self.a])
        self.assertEqual(where, 'Light 16: Model 5')
        row = library_row(self.a, self.library.entries()[self.a])
        self.assertEqual(row['floorLite']['light16']['idx'], 5)
        self.assertEqual(row['floorLite']['light16']['text'], 'Model 5')
        self.assertIsNone(row['floorStore'])
        # a remove, then its result
        self.library.queue_floor_action(key, 'remove')
        self.assertEqual(self.library.floor_queue()[0]['cid'], cid.hex())
        self.library.record_floor_result(key, 'done', state=None)
        self.assertIsNone(self.record('light16'))
        self.assertNotIn('floorLite', self.library._read()[self.a])

    def test_a_waiting_lite_send_can_be_taken_back(self):
        key = store_key(self.a, 'original')
        self.library.queue_floor_action(key, 'send')
        self.library.queue_floor_action(key, 'remove')
        self.assertIsNone(self.record('original'))
        self.assertEqual(self.library.floor_queue(), [])

    def test_progress_shows_on_the_variant(self):
        key = store_key(self.a, 'light16')
        self.library.queue_floor_action(key, 'send')
        self.library.set_floor_progress(key, 'Sending to the Floor now: 40%')
        self.assertEqual(self.library.floor_record(key)['live'], 'Sending to the Floor now: 40%')
        self.assertTrue(library_row(self.a, self.library.entries()[self.a])['floorLite']['light16']['live'])
        self.assertIsNone(self.library.floor_record(self.a))
        self.library.set_floor_progress(key, None)
        self.assertNotIn('live', self.library.floor_record(key))

    def test_where_line_with_the_old_ir_slots(self):
        entry = {'irSlots': [12], 'floorStore': {'state': 'on-floor', 'idx': 3},
                 'floorLite': {'pedal': {'state': 'on-floor', 'idx': 41}}}
        self.assertEqual(floor_where(entry), 'Lite: IR 12 · Full: Model 3 · Pedal: Model 41')
        self.assertEqual(floor_where(entry, lite_store=True), 'Lite: IR 12 (old: move it) · Pedal: Model 41 · Full: Model 3')   # (store: A2, L16, L14, Pedal, Full)
        self.assertEqual(floor_where({'irSlots': [12]}), 'Lite: IR 12')


class ReconcileTests(LibraryTests):
    def test_a_lite_record_follows_the_list(self):
        key = store_key(self.a, 'light16')
        cid = bytes([7]) * 16
        self.library.queue_floor_action(key, 'send')
        self.library.record_floor_result(key, 'done', state='on-floor', idx=5, crc=1, cid=cid)
        self.assertEqual(self.library.reconcile_floor_list(Listing([entry(9, cid, layers=16, crc=2)])), 1)
        self.assertEqual(self.record('light16'), {'state': 'on-floor', 'idx': 9, 'crc': 2, 'cid': cid.hex()})
        # gone from the Floor: the mark goes
        self.assertEqual(self.library.reconcile_floor_list(Listing([])), 1)
        self.assertIsNone(self.record('light16'))

    def test_a_lite_that_needs_resending_is_queued_again(self):
        key = store_key(self.a, 'light16')
        cid = bytes([7]) * 16
        self.library.queue_floor_action(key, 'send')
        self.library.record_floor_result(key, 'done', state='on-floor', idx=5, cid=cid)
        self.library.reconcile_floor_list(Listing([entry(5, cid, layers=16, state='needs-resend')]), requeue=False)
        self.assertNotIn('queued', self.record('light16'))
        self.library.reconcile_floor_list(Listing([entry(5, cid, layers=16, state='needs-resend')]))
        self.assertEqual(self.record('light16')['queued'], 'send')

    def test_a_kept_wav_is_found_as_its_lite(self):
        # a kept WAV's identity is its payload's library content id; its store id is the payload's own SHA-256
        data = payload(seed=3)
        kept = floor_lite_store.content_id(data)
        (self.library.folder / f'{kept}.wav').write_bytes(wav(data))
        entries = self.library._read()
        entries[kept] = {'name': 'Kept', 'format': '.wav'}
        self.library._write(entries)
        from floor_inventory import inspect_payload
        self.assertEqual(kept, inspect_payload(wav(data))['contentId'])
        cid = floor_lite_store.lite_cid(data)
        self.assertNotEqual(cid, bytes.fromhex(kept)[:16])
        self.library.reconcile_floor_list(Listing([entry(4, cid, kind=2, layers=0),
                                                   entry(5, bytes.fromhex(kept)[:16], kind=2, layers=0)]))
        stored = self.library.entries()[kept]
        self.assertIsNone(stored.get('floorStore'))                       # not its Full
        self.assertEqual(nam_library._record_of(stored, 'original')['idx'], 4)   # its Lite, found by its store id
        self.assertEqual(floor_where(stored), 'Lite: Model 4')

    def test_a_full_file_is_never_taken_for_a_lite(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.reconcile_floor_list(Listing([entry(3, bytes.fromhex(self.a)[:16], kind=1, layers=None)]))
        self.assertEqual(self.record('full')['idx'], 3)
        self.assertIsNone(self.library._read()[self.a].get('floorLite'))

    def test_a_lite_the_library_knows_by_its_content_is_found(self):
        cid = floor_lite_store.lite_cid(payload(16 / 32, seed=5))
        light = self.tmp / 'light.wav'
        light.write_bytes(wav(payload(16 / 32, seed=5)))
        self.library.register_version_payload(self.a, 'light16', light)        # (when it was converted)
        self.assertEqual(self.library._read()[self.a]['versions']['light16']['storeCid'], cid.hex())
        self.assertEqual(self.library.reconcile_floor_list(Listing([entry(40, cid, layers=16)])), 1)
        self.assertEqual(self.record('light16'), {'state': 'on-floor', 'idx': 40, 'crc': 7, 'cid': cid.hex()})
        # the original's registered conversion likewise
        ocid = floor_lite_store.lite_cid(payload(seed=6))
        self.library._store_cids[ocid] = (self.a, None)                        # (register_payload of its conversion)
        self.library.reconcile_floor_list(Listing([entry(40, cid, layers=16), entry(12, ocid, layers=0)]))
        self.assertEqual(self.record('original')['idx'], 12)
        self.assertEqual(floor_where(self.library.entries()[self.a]), 'Lite: Model 12 · Light 16: Model 40')

    def test_a_short_list_changes_nothing(self):
        key = store_key(self.a, 'light16')
        self.library.queue_floor_action(key, 'send')
        self.library.record_floor_result(key, 'done', state='on-floor', idx=5, cid=bytes(16))
        short = Listing([])
        short.total = 3
        self.assertEqual(self.library.reconcile_floor_list(short), 0)
        self.assertEqual(self.record('light16')['idx'], 5)


if __name__ == '__main__':
    unittest.main()
