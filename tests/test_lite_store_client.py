"""NAM Lite captures in the Floor's store: the store files (floor_lite_store), the kind-aware StoreClient, the
launcher's session and the live click through HX Edit for a Lite variant. A fake Floor that keeps each file's kind and
layer byte; no device, no HX Edit, no converter (the .nam conversion is faked)."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
from floor_capture_store import P, R, StoreClient  # noqa: E402
from floor_firmware import FloorFirmware, FloorStore  # noqa: E402
from floor_inventory import inspect_payload  # noqa: E402
import floor_lite_store as fls  # noqa: E402
import floor_store_live as live  # noqa: E402
from floor_store_live import LiveStore  # noqa: E402
from nam_library import Library, store_key  # noqa: E402

from test_floor_capture_store import STORE, FakeFloor, capture  # noqa: E402
from test_floor_store_live import FakeScript  # noqa: E402
from test_floor_store_queue import add  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402

LITE = FloorStore(fmt=2, n=128, lo=1, hi=128, layout=STORE.layout, vmap=STORE.vmap, put_max=960, kinds=(1, 2, 3))
LITE_READY = FloorFirmware(store=LITE, full=True, engine=True, source='floor', ver=2, pedal=True, lite16=True, lite14=True)
FULL_ONLY = FloorFirmware(store=STORE, full=True, engine=True, source='floor', ver=2, pedal=True, lite16=True, lite14=True)


class LiteFloor(FakeFloor):
    """FakeFloor whose files keep their kind and layer byte (BEGIN keys 5 and P['layers']), listed back."""

    def __init__(self, file_max=48556, **kw):
        super().__init__(**kw)
        self.file_max = file_max

    def do_info(self, params):
        return {**super().do_info(params), R['file_max']: self.file_max}

    def do_begin(self, params):
        result = super().do_begin(params)
        kind, layers = fcs.split_kind(params[P['kind']])       # (key 5 = kind | layer byte << 8)
        self.staging.update(kind=kind, layers=layers)
        return result

    def do_commit(self, params):
        staging = dict(self.staging)
        result = super().do_commit(params)
        self.files[staging['idx']].update(kind=staging['kind'], layers=staging['layers'])
        return result

    def do_list(self, params):
        result = super().do_list(params)
        for item in result[R['entries']]:
            f = self.files[item[R['idx']]]
            item[R['kind']] = fcs.kind_word(f.get('kind', 1), f.get('layers'))
        return result

    def put(self, idx, cid, kind=1, data=b'x', layers=None, name='There'):
        self.files[idx] = dict(cid=cid, name=name, crc=zlib.crc32(data), data=data, state=0, kind=kind, layers=layers)


def client(floor=None, store=LITE, **kw):
    floor = floor or LiteFloor()
    return StoreClient(floor, store, token=iter(range(1, 100)).__next__, **kw), floor


class StoreFileTests(unittest.TestCase):
    def test_the_cid_is_the_payloads_sha256(self):
        import hashlib
        data = payload(seed=2)
        self.assertEqual(fls.lite_cid(data), hashlib.sha256(data).digest()[:16])
        self.assertEqual(fls.content_id(data), inspect_payload(wav(data))['contentId'])       # (the library's own id)

    def test_variants_differ(self):
        ids = {fls.lite_cid(fls.marked(payload(), v)) for v in ('original', 'light16', 'light14')}
        ids.add(fls.lite_cid(payload(words=627)))
        self.assertEqual(len(ids), 4)

    def test_variant_of_and_the_checks(self):
        self.assertEqual(fls.variant_of(payload()), 'original')
        self.assertEqual(fls.variant_of(payload(23 / 32)), 'original')
        self.assertEqual(fls.variant_of(payload(16 / 32)), 'light16')
        self.assertEqual(fls.variant_of(payload(14 / 32)), 'light14')
        self.assertEqual(fls.variant_of(payload(words=627)), 'pedal')
        self.assertIsNone(fls.variant_of(payload(12 / 32)))
        fls.check_payload(payload(16 / 32), 'light16')
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(payload(16 / 32), 'original')
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(payload(words=627), 'original')
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(payload(), 'pedal')
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(payload()[:-4], 'original')
        big = payload()[:40] + struct.pack('<f', 2e4) + payload()[44:]
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(big, 'original')

    def test_marking_a_light_variant(self):
        self.assertEqual(fls.variant_of(fls.marked(payload(), 'light14')), 'light14')
        self.assertEqual(fls.marked(payload(16 / 32), 'light14'), payload(16 / 32))      # (an existing mark is kept)
        self.assertEqual(fls.marked(payload(), 'original'), payload())

    def test_store_file(self):
        raw, meta = fls.store_file(payload(16 / 32), 'light16', 'Ä' * 40)
        self.assertEqual(len(raw), 8192)
        self.assertEqual((meta['kind'], meta['layers'], meta['variant']), (2, 16, 'light16'))
        self.assertEqual(meta['crc32'], zlib.crc32(raw))
        self.assertLessEqual(len(meta['name'].encode()), 63)
        self.assertEqual(fls.store_file(payload(words=627), 'pedal', 'P')[1]['kind'], 3)

    def test_payload_of_a_wav_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'x.wav')
            path.write_bytes(wav(payload(seed=9)))
            self.assertEqual(fls.payload_from_file(path, 'original'), payload(seed=9))
            self.assertEqual(fls.variant_of(fls.payload_from_file(path, 'light16')), 'light16')

    def test_kind_names(self):
        self.assertEqual([fls.kind_name(k, l) for k, l in ((1, None), (2, 0), (2, 16), (2, 14), (3, 0), (7, None))],
                         ['Full', 'A2 Lite', 'Lite 16', 'Lite 14', 'Pedal', 'Kind 7'])
        self.assertEqual(fls.variant_of_entry(2, 14), 'light14')


class ClientTests(unittest.TestCase):
    def test_a_lite_upload_is_kind_2_with_its_layer_byte_and_no_table_ids(self):
        store, floor = client()
        raw, meta = fls.store_file(payload(16 / 32), 'light16', 'Light one')
        result = store.upload(raw, meta)
        self.assertTrue(result.ok, result)
        self.assertEqual(result.idx, 1)
        begin = floor.params('BEGIN')[0]
        self.assertEqual((begin[P['kind']], begin[P['total']]), (0x1002, 8192))
        self.assertNotIn(P['layout'], begin)
        self.assertNotIn(P['vmap'], begin)
        self.assertEqual(floor.ops().count('PUT'), 9)                    # 8 x 960 + 512
        self.assertEqual(floor.files[1]['data'], raw)
        self.assertEqual(floor.gate_log(), [1, 0])

    def test_the_fulls_begin_is_unchanged(self):
        store, floor = client()
        raw, meta = capture()
        self.assertTrue(store.upload(raw, meta).ok)
        begin = floor.params('BEGIN')[0]
        self.assertEqual(begin[P['kind']], 1)
        self.assertEqual((begin[P['layout']], begin[P['vmap']]), (STORE.layout, STORE.vmap))
        self.assertEqual(set(begin), {P[k] for k in ('op', 'token', 'kind', 'total', 'crc', 'name', 'cid', 'layout',
                                                         'vmap', 'idx')})

    def test_a_full_only_store_takes_no_lite(self):
        store, floor = client(store=STORE)
        raw, meta = fls.store_file(payload(), 'original', 'x')
        result = store.upload(raw, meta)
        self.assertEqual((result.ok, result.status, result.message), (False, 'unsupported', fcs.NO_LITE_KIND_MESSAGE))
        self.assertEqual(floor.log, [])

    def test_wrong_size_or_layer_byte_is_not_sent(self):
        store, floor = client()
        raw, meta = fls.store_file(payload(), 'original', 'x')
        self.assertEqual(store.upload(raw + b'\0' * 4, meta).status, 'failed')
        self.assertEqual(store.upload(raw, dict(meta, layers=12)).status, 'failed')
        self.assertEqual(store.upload(raw, dict(meta, layers=23)).status, 'failed')       # (the original is 0)
        self.assertEqual(store.upload(raw, dict(meta, kind=7)).status, 'failed')
        self.assertEqual(floor.log, [])

    def test_a_file_bigger_than_file_max_is_refused(self):
        store, floor = client(LiteFloor(file_max=4096))
        raw, meta = fls.store_file(payload(), 'original', 'x')
        result = store.upload(raw, meta)
        self.assertEqual((result.ok, result.message), (False, fcs.TOO_BIG_MESSAGE))
        self.assertNotIn('BEGIN', floor.ops())

    def test_a_number_asked_for(self):
        store, floor = client()
        raw, meta = fls.store_file(payload(), 'original', 'x')
        result = store.upload(raw, meta, at=12)
        self.assertEqual((result.ok, result.idx), (True, 12))
        self.assertEqual(floor.params('BEGIN')[0][P['idx']], 12)

    def test_a_number_asked_for_needs_a_lite_store(self):
        store, floor = client(store=STORE)
        raw, meta = capture()
        self.assertEqual(store.upload(raw, meta, at=12).status, 'failed')
        self.assertEqual(floor.log, [])

    def test_a_number_taken_is_never_given_another(self):
        store, floor = client()
        floor.put(12, bytes([9]) * 16)
        raw, meta = fls.store_file(payload(), 'original', 'x')
        result = store.upload(raw, meta, at=12)
        self.assertFalse(result.ok)
        self.assertEqual(sorted(floor.files), [12])
        self.assertNotIn('COMMIT', floor.ops())

    def test_a_full_with_the_same_id_is_not_the_lite(self):
        store, floor = client()
        raw, meta = fls.store_file(payload(), 'original', 'x')
        floor.put(3, meta['cid'], kind=1)
        self.assertEqual(store.delete(meta['cid'], kind=2).status, 'absent')
        self.assertIn(3, floor.files)
        self.assertEqual(store.delete(meta['cid']).status, 'ok')           # (no kind: as before, any)

    def test_the_list_reads_the_layer_byte(self):
        store, floor = client()
        raw, meta = fls.store_file(payload(14 / 32), 'light14', 'x')
        store.upload(raw, meta)
        entry = store.list().data[0]
        self.assertEqual((entry.kind, entry.layers), (2, 14))


class SessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)
        pedal = self.tmp / 'p.wav'
        pedal.write_bytes(wav(payload(words=627, seed=4)))
        self.library.add_version(self.a, 'pedal', pedal)
        self.key = store_key(self.a, 'pedal')

    def run_session(self, floor, firmware=LITE_READY, **kw):
        return fcs.run_store_session(firmware, self.library, firmware_tools=None, transport=floor, **kw)

    def test_a_queued_pedal_goes_to_the_store_and_comes_off_it(self):
        ok, words = fcs.queue_capture_action(self.library, self.key, 'send', LITE_READY)
        self.assertTrue(ok, words)
        floor = LiteFloor()
        report = self.run_session(floor)
        self.assertEqual(report.results, [(self.key, 'send', 'ok')])
        record = self.library.floor_record(self.key)
        cid = fls.lite_cid(payload(words=627, seed=4))
        self.assertEqual((record['state'], record['idx'], record['cid']), ('on-floor', 1, cid.hex()))
        self.assertEqual((floor.files[1]['kind'], floor.files[1]['layers']), (3, 0))
        self.assertIsNone(self.library.entries()[self.a].get('floorStore'))
        # off again
        ok, _ = fcs.queue_capture_action(self.library, self.key, 'remove', LITE_READY)
        self.assertTrue(ok)
        report = self.run_session(floor)
        self.assertEqual(report.results, [(self.key, 'remove', 'ok')])
        self.assertEqual(floor.files, {})
        self.assertIsNone(self.library.floor_record(self.key))

    def test_the_full_and_its_lite_are_two_files(self):
        fcs.queue_capture_action(self.library, self.a, 'send', LITE_READY, check=lambda path: None)
        fcs.queue_capture_action(self.library, self.key, 'send', LITE_READY)
        floor = LiteFloor()

        def full(path):
            raw, meta = capture(seed=5)
            return raw, dict(meta, cid=bytes.fromhex(self.a)[:16])
        report = self.run_session(floor, convert=full)
        self.assertEqual(sorted(status for _, _, status in report.results), ['ok', 'ok'])
        self.assertEqual(sorted(f['kind'] for f in floor.files.values()), [1, 3])
        self.assertEqual(self.library.entries()[self.a]['floorStore']['state'], 'on-floor')
        self.assertEqual(self.library.floor_record(self.key)['state'], 'on-floor')

    def test_on_a_full_only_store_a_lite_is_not_offered_and_a_stray_one_is_given_up(self):
        ok, words = fcs.queue_capture_action(self.library, self.key, 'send', FULL_ONLY)
        self.assertEqual((ok, words), (False, 'This Floor firmware keeps NAM Lite captures in User IR slots.'))
        self.library.queue_floor_action(self.key, 'send')                  # (queued on another launch)
        floor = LiteFloor()
        report = self.run_session(floor, firmware=FULL_ONLY)
        self.assertEqual(report.results, [(self.key, 'send', 'unsupported')])
        self.assertNotIn('BEGIN', floor.ops())
        self.assertEqual(self.library.floor_queue(), [])

    def test_a_variant_that_is_not_a_store_file_is_refused_with_its_words(self):
        def check(path):
            raise fls.LiteStoreError('Not a NAM Pedal model')
        ok, words = fcs.queue_capture_action(self.library, self.key, 'send', LITE_READY, check=check)
        self.assertEqual((ok, words), (False, 'Not a NAM Pedal model'))
        ok, words = fcs.queue_capture_action(self.library, store_key(self.a, 'light16'), 'send', LITE_READY)
        self.assertFalse(ok)
        self.assertIn('no Lite 16 version', words)

    def test_a_conversion_refusal_in_the_session_drops_the_send(self):
        self.library.queue_floor_action(self.key, 'send')

        def refuse(item):
            raise fls.LiteStoreError('Not a NAM Pedal model')
        report = self.run_session(LiteFloor(), convert_lite=refuse)
        self.assertEqual(report.results, [(self.key, 'send', 'refused')])
        self.assertEqual(self.library.floor_queue(), [])


class LiveClickTests(unittest.TestCase):
    """A Lite variant's Put on Floor while HX Edit is open: the same live path as the Full's."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)
        light = self.tmp / 'l.nam'
        light.write_bytes(b'{}')
        self.library.add_version(self.a, 'light16', light)
        self.key = store_key(self.a, 'light16')
        self.floor = LiteFloor()
        self.script = FakeScript(self.floor)
        self.said = []

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return {'ready': True}
        if name == 'floor_store_pause':
            return True
        if name == 'floor_store_users':
            return {'state': 'known', 'presets': [], 'beside': 0}
        return self.script(*args)

    def test_a_light_16_goes_at_once(self):
        store = LiveStore(self.exports)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        converted = []

        def from_nam(path, variant, **kw):
            converted.append((Path(path).name, variant))
            return fls.marked(payload(seed=8), variant)
        with patch.object(fls, 'payload_from_file', from_nam):
            thread = live.click(store, self.library, self.key, 'send', LITE_READY, self.said.append)
            thread.join(30)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.said[-1], 'Sent to the Floor: Model 1')
        self.assertEqual(converted, [(f'{self.a}.light16.nam', 'light16')])          # converted once, kept for the session
        self.assertEqual((self.floor.files[1]['kind'], self.floor.files[1]['layers']), (2, 16))
        self.assertEqual(self.library.floor_record(self.key)['idx'], 1)
        self.assertEqual(self.library.floor_queue(), [])


if __name__ == '__main__':
    unittest.main()
