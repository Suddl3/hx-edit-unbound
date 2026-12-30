"""One amp, one number, stage 2: the engine (floor_amps, StoreClient's version operations) against the simulated store
(FakeFloor with versions=True). A library in a temporary folder; made-up captures and bytes; no device."""
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
import zlib

import floor_amps
import floor_capture_store as fcs
from floor_capture_store import P, StoreClient
from floor_firmware import FloorFirmware, FloorStore
import nam_library
from nam_library import Library

from test_floor_capture_store import STORE, FakeFloor
from test_floor_store_queue import add

AMPS = FloorStore(fmt=2, n=128, lo=1, hi=128, layout=STORE.layout, vmap=STORE.vmap, put_max=960, kinds=(1, 2, 3),
                  versions=1)
V010 = FloorStore(fmt=2, n=128, lo=1, hi=128, layout=STORE.layout, vmap=STORE.vmap, put_max=960, kinds=(1, 2, 3))
FIRMWARE = FloorFirmware(store=AMPS, full=True, engine=True, source='floor', pedal=True, lite16=True, lite14=True)


def lite_file(identity, variant, seed=0):
    """A made-up Lite / Pedal store file of one version: (raw, meta)."""
    raw = random.Random(f'{identity}{variant}{seed}').randbytes(8192)
    kind, layers = fcs.VARIANTS[variant]
    import hashlib
    return raw, {'kind': kind, 'layers': layers, 'cid': hashlib.sha256(raw).digest()[:16], 'crc32': zlib.crc32(raw),
                 'name': 'Amp ' + variant}


def full_file(identity):
    raw = random.Random(identity).randbytes(48428)
    return raw, {'layout': STORE.layout, 'vmap': STORE.vmap, 'crc32': zlib.crc32(raw),
                 'cid': bytes.fromhex(identity)[:16], 'name': 'Amp'}


def convert(seen=None, seed=0):
    def make(identity, variant):
        if seen is not None:
            seen.append(variant)
        return full_file(identity) if variant == 'full' else lite_file(identity, variant, seed)
    return make


class Cable(FakeFloor):
    """A Floor whose cable is pulled after `after` requests: no answer to anything from then on."""

    def __init__(self, after, **kw):
        super().__init__(versions=True, **kw)
        self.after, self.pulled = after, False

    def request(self, cmd, params):
        if len(self.log) >= self.after:
            self.pulled = True
            raise fcs.TransportError(None, 'timed out')
        return super().request(cmd, params)


def give(library, identity, *keys, gear=None):
    """Mark versions as made (their files are not needed: the conversion is faked)."""
    with library.lock:
        entries = library._read(for_write=True)
        entries[identity].setdefault('versions', {}).update({k: {} for k in keys})
        if gear:
            entries[identity]['gear'] = gear
        library._write(entries)


def set_record(library, identity, key, value):
    with library.lock:
        entries = library._read(for_write=True)
        entries[identity][key] = value
        library._write(entries)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)
        give(self.library, self.a, 'light16', 'light14', gear='amp')
        give(self.library, self.b, gear='amp')
        patcher = patch.object(nam_library, 'full_capable', lambda path: True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def client(self, floor=None, store=AMPS):
        floor = floor if floor is not None else FakeFloor(versions=True)
        return StoreClient(floor, store, token=iter(range(1, 10000)).__next__, time_cap=None), floor

    def run_all(self, client, *, requeue=False, seen=None, seed=0):
        results = []
        for item in floor_amps.amp_queue(self.library):
            results.append((item['step'], floor_amps.run_step(client, self.library, item, convert=convert(seen, seed),
                                                              requeue=requeue)))
            if not results[-1][1].ok and results[-1][1].status in ('busy', 'locked', 'time-cap', 'not-mounted'):
                break
        return results

    def record(self, identity):
        return self.library.amp_record(identity)


class AmpIdTests(Base):
    def test_the_amp_id_is_the_first_four_bytes_of_the_identity(self):
        self.assertEqual(floor_amps.amp_id(self.a), int(self.a[:8], 16))
        self.assertEqual(floor_amps.amp_id('00000000' + 'ab' * 28), 0xabababab)
        self.assertNotEqual(floor_amps.amp_id(self.a), floor_amps.amp_id(self.b))

    def test_versions_an_amp_and_a_pedal_can_have(self):
        entries = self.library.entries()
        self.assertEqual(floor_amps.kinds_for(entries[self.a]), ('original', 'light16', 'light14', 'full'))
        give(self.library, self.b, 'pedal', gear='pedal')
        entry = self.library.entries()[self.b]
        self.assertEqual(floor_amps.kinds_for(entry), ('original', 'pedal', 'full'))
        self.assertTrue(floor_amps.made(entry, 'pedal'))
        self.assertFalse(floor_amps.made(entries[self.b], 'light16'))
        self.assertTrue(floor_amps.can_make(entries[self.b], 'light16'))


class SendTests(Base):
    def test_every_version_goes_to_one_number_a2_lite_first_each_its_own_commit(self):
        client, floor = self.client()
        ok, words = floor_amps.queue_send(self.library, self.a, 5, ['full', 'light14', 'original', 'light16'])
        self.assertTrue(ok, words)
        seen = []
        results = self.run_all(client, seen=seen)
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual(seen, ['original', 'light16', 'light14', 'full'])
        self.assertEqual(sorted(floor.region), [(5, 1), (5, 2), (5, 3)])
        self.assertEqual({f['amp'] for f in floor.region.values()}, {floor_amps.amp_id(self.a)})
        self.assertEqual(sorted(floor.files), [5])                          # (the Full: its block plays file n only)
        begins = floor.params('BEGIN')
        self.assertEqual([b[P['idx']] for b in begins], [5] * 4)
        self.assertEqual([b.get(P['amp']) for b in begins], [floor_amps.amp_id(self.a)] * 3 + [None])
        self.assertEqual(floor.ops().count('COMMIT'), 4)
        self.assertTrue(all(p.get(P['places']) == 1 and p.get(P['idx']) == 5 for p in floor.params('LIST') if P['places'] in p))
        record = self.record(self.a)
        self.assertEqual(record['num'], 5)
        self.assertEqual({v: r['state'] for v, r in record['versions'].items()},
                         dict.fromkeys(['original', 'light16', 'light14'], 'on-floor'))
        self.assertEqual(floor_amps.old_copies(self.library.entries()[self.a], 5), {'full': 5})
        self.assertEqual(record['todo'], {})
        self.assertEqual(floor.gate_log().count(1), 4)                      # (each write armed for itself, then locked)

    def test_a_version_not_made_is_not_queued(self):
        ok, words = floor_amps.queue_send(self.library, self.b, 3, ['original', 'light16'])
        self.assertFalse(ok)
        self.assertIn('Lite 16', words)
        self.assertIsNone(self.record(self.b))

    def test_a_version_made_again_replaces_its_own_slot(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(client)
        old = floor.region[(5, 1)]['cid']
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(client, seed=1)
        self.assertNotEqual(floor.region[(5, 1)]['cid'], old)
        self.assertEqual(floor.params('BEGIN')[-1][P['flag']], fcs.FLAG_REPLACE)
        self.assertEqual(floor.params('COMMIT')[-1][P['flag']], fcs.FLAG_REPLACE)

    def test_the_same_version_already_there_is_not_sent_again(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(client)
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        before = floor.commits
        self.assertTrue(all(r.ok for _, r in self.run_all(client)))
        self.assertEqual(floor.commits, before)


class FullTests(Base):
    """A NAM A2 Full block plays file n only: a Full in the version region is silent and shows EMPTY."""

    def test_a_full_goes_to_file_n_with_the_lites_beside_it(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 8, ['original', 'light16', 'full'])
        self.assertTrue(all(result.ok for _, result in self.run_all(client)))
        self.assertEqual((sorted(floor.files), floor.files[8]['kind']), ([8], 1))
        self.assertEqual(sorted(place for _, place in floor.region), [1, 2])
        entry = self.library.entries()[self.a]
        self.assertEqual(floor_amps.old_copies(entry, 8), {'full': 8})
        self.assertEqual((self.record(self.a)['num'], sorted(self.record(self.a)['versions'])), (8, ['light16', 'original']))

    def test_a_full_in_the_region_only_is_to_be_sent_and_its_copy_goes(self):
        client, floor = self.client()
        floor.put_version(8, 'full', b'\x05' * 16, amp=floor_amps.amp_id(self.a))
        self.library.change_amp(self.a, lambda _: {'num': 8, 'versions': {'full': {'state': 'on-floor'}}, 'todo': {}})
        floor_amps.reconcile(self.library, client.summary().data)
        entry, record = self.library.entries()[self.a], self.record(self.a)
        self.assertEqual(record['num'], 8)
        self.assertEqual(floor_amps.version_state(entry, record, 'full', 8, {'full'})[0], 'pc')
        floor_amps.queue_send(self.library, self.a, 8, ['full'])
        self.assertTrue(all(result.ok for _, result in self.run_all(client)))
        self.assertEqual((sorted(floor.files), floor.region), ([8], {}))

    def test_a_full_that_plays_at_another_number_stays_there(self):
        client, floor = self.client()
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=6, crc=1)
        self.library.change_amp(self.a, lambda _: {'num': 7, 'versions': {}, 'todo': {}})
        entry = self.library.entries()[self.a]
        self.assertEqual(floor_amps.version_state(entry, self.record(self.a), 'full', 7, {'full'}), ('away', 'On the Floor at number 6'))
        floor_amps.queue_send(self.library, self.a, 7, ['full'])
        self.assertTrue(all(result.ok for _, result in self.run_all(client)))
        self.assertEqual((floor.files, floor.region), ({}, {}))

    def test_an_amp_with_a_full_moves_with_it_and_comes_off_whole(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 8, ['original', 'full'])
        self.run_all(client)
        floor_amps.change_number(self.library, self.a, 11)
        self.assertTrue(all(result.ok for _, result in self.run_all(client)))
        self.assertEqual((sorted(floor.files), sorted(floor.region)), ([11], [(11, 1)]))
        self.assertEqual(floor_amps.old_copies(self.library.entries()[self.a], 11), {'full': 11})
        floor_amps.queue_off(self.library, self.a)
        self.assertTrue(all(result.ok for _, result in self.run_all(client)))
        self.assertEqual((floor.files, floor.region), ({}, {}))
        self.assertIsNone(floor_amps.number_of(self.library.entries()[self.a]))

    def test_a_full_takes_the_place_of_another_amps(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.b, 8, ['original', 'full'])
        self.run_all(client)
        floor_amps.queue_send(self.library, self.a, 8, ['full'])
        self.assertEqual(self.run_all(client)[0][1].status, 'other-amp')
        floor_amps.queue_send(self.library, self.a, 8, ['full'], replace=True)
        self.assertTrue(all(result.ok for _, result in self.run_all(client)))
        self.assertEqual((sorted(floor.files), floor.region), ([8], {}))
        self.assertIsNone(floor_amps.number_of(self.library.entries()[self.b]))
        self.assertEqual(floor_amps.old_copies(self.library.entries()[self.a], 8), {'full': 8})


class StoppedTests(Base):
    def test_a_send_that_stops_keeps_what_arrived_and_resumes_with_what_is_missing(self):
        floor = Cable(after=10 ** 6)
        client, _ = self.client(floor)
        floor_amps.queue_send(self.library, self.a, 9, ['original', 'light14', 'full'])
        items = floor_amps.amp_queue(self.library)
        self.assertEqual([i['step'] for i in items], ['original', 'light14', 'full'])
        floor_amps.run_step(client, self.library, items[0], convert=convert(), requeue=False)
        floor_amps.run_step(client, self.library, items[1], convert=convert(), requeue=False)
        floor.after = len(floor.log) + 9                    # (the cable goes in the middle of the Full's PUTs)
        result = floor_amps.run_step(StoreClient(floor, AMPS, time_cap=None), self.library, items[2], convert=convert(),
                                     requeue=False)
        self.assertFalse(result.ok)
        self.assertNotIn(9, floor.files)                              # (no COMMIT: nothing half-sent stays)
        record = self.record(self.a)
        self.assertEqual({v: r['state'] for v, r in record['versions'].items()},
                         {'original': 'on-floor', 'light14': 'on-floor', 'full': 'failed'})
        self.assertEqual(record['todo'], {})                                # (a click: nothing goes later by itself)
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]['versions']
        self.assertEqual(view['full']['state'], 'bad')
        self.assertEqual(view['full']['words'], 'Did not arrive')
        self.assertEqual(view['light16']['state'], 'pc')
        # plugged back in: Send what is missing
        floor.after = 10 ** 6
        floor_amps.queue_send(self.library, self.a, 9, ['full'])
        results = self.run_all(StoreClient(floor, AMPS, time_cap=None))
        self.assertTrue(all(r.ok for _, r in results))
        self.assertIn(9, floor.files)
        self.assertEqual(floor_amps.old_copies(self.library.entries()[self.a], 9), {'full': 9})

    def test_at_a_start_a_version_that_did_not_go_stays_queued(self):
        floor = FakeFloor(versions=True, fail={('BEGIN', 2): 'silent', ('BEGIN', 3): 'silent'})
        client, _ = self.client(floor)
        floor_amps.queue_send(self.library, self.a, 4, ['original', 'light16'])
        results = self.run_all(client, requeue=True)
        self.assertEqual([r.status for _, r in results], ['ok', 'busy'])
        self.assertEqual(self.record(self.a)['todo']['send'], ['light16'])
        self.assertEqual([i['step'] for i in floor_amps.amp_queue(self.library)], ['light16'])

    def test_a_locked_gate_or_an_unmounted_region_is_said(self):
        client, floor = self.client(FakeFloor(versions=True, arm_refuses=-68))
        floor_amps.queue_send(self.library, self.a, 4, ['original'])
        self.assertEqual(self.run_all(client, requeue=True)[0][1].status, 'locked')
        client, floor = self.client(FakeFloor(versions=True, vmount='unmounted'))
        self.assertEqual(self.run_all(client, requeue=True)[0][1].status, 'not-mounted')
        self.assertEqual(floor.region, {})


class ReplaceTests(Base):
    def setUp(self):
        super().setUp()
        self.floor = FakeFloor(versions=True)
        self.client_, _ = self.client(self.floor)
        floor_amps.queue_send(self.library, self.b, 7, ['original'])
        self.run_all(self.client_)
        # (and B's v0.10.0 A2 Lite at file 7, from before)
        cid = b'\x77' * 16
        self.floor.put_file(7, cid, 'original')
        set_record(self.library, self.b, 'floorLite', {'original': {'state': 'on-floor', 'idx': 7, 'cid': cid.hex()}})

    def test_another_amp_at_the_number_is_refused_without_replace(self):
        floor_amps.queue_send(self.library, self.a, 7, ['original'])
        results = self.run_all(self.client_)
        self.assertEqual(results[0][1].status, 'other-amp')
        self.assertEqual(results[0][1].message, floor_amps.OTHER_AMP.format(n=7))
        self.assertEqual({f['amp'] for f in self.floor.region.values()}, {floor_amps.amp_id(self.b)})

    def test_replace_takes_the_old_amp_off_first_and_it_stays_in_the_library(self):
        floor_amps.queue_send(self.library, self.a, 7, ['original', 'light16'], replace=True)
        self.assertEqual([i['step'] for i in floor_amps.amp_queue(self.library)], ['clear', 'original', 'light16'])
        results = self.run_all(self.client_)
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual(sorted(self.floor.region), [(7, 1), (7, 2)])
        self.assertEqual({f['amp'] for f in self.floor.region.values()}, {floor_amps.amp_id(self.a)})
        self.assertNotIn(7, self.floor.files)                               # (file 7 held the old amp's A2 Lite)
        self.assertIn(self.b, self.library.entries())
        self.assertIsNone(self.record(self.b))                              # (the old amp has no number now)
        self.assertNotIn('floorLite', self.library._read()[self.b])         # (nor its v0.10.0 copy's record)
        self.assertEqual(self.record(self.a)['num'], 7)

    def test_a_replace_that_stopped_taking_the_old_amp_off_is_finished_first(self):
        self.floor.fail[('DELETE', 2)] = 'silent'
        floor_amps.queue_send(self.library, self.a, 7, ['original'], replace=True)
        results = self.run_all(self.client_, requeue=True)
        self.assertFalse(results[0][1].ok)
        self.assertEqual(self.record(self.a)['todo']['clear'], 7)
        self.assertEqual(self.floor.ops().count('BEGIN'), 1)                # (B's own: nothing new went to 7)
        # the send step alone, while the clear is not done, sends nothing
        send = next(i for i in floor_amps.amp_queue(self.library) if i['step'] == 'original')
        self.assertEqual(floor_amps.run_step(self.client_, self.library, send, convert=convert()).status, 'stopped')
        results = self.run_all(self.client_, requeue=True)
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual({f['amp'] for f in self.floor.region.values()}, {floor_amps.amp_id(self.a)})
        self.assertNotIn(7, self.floor.files)

    def test_a_capture_not_in_the_library_is_replaced_too(self):
        self.floor.put_file(30, b'\x31' * 16, 'full')
        view = floor_amps.amps_view(self.library, FIRMWARE, self.client_.summary().data, self.client_.list().data)
        self.assertEqual(view['numbers']['30']['what'], 'unknown')
        floor_amps.queue_send(self.library, self.a, 30, ['original'], replace=True)
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertNotIn(30, self.floor.files)
        self.assertIn((30, 1), self.floor.region)


class OffAndMoveTests(Base):
    def test_take_off_removes_every_version_and_its_own_file_n(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        self.run_all(client)
        cid = b'\x55' * 16
        floor.put_file(5, cid, 'light16')
        set_record(self.library, self.a, 'floorLite', {'light16': {'state': 'on-floor', 'idx': 5, 'cid': cid.hex()}})
        ok, _ = floor_amps.queue_off(self.library, self.a)
        self.assertTrue(ok)
        self.assertTrue(all(r.ok for _, r in self.run_all(client)))
        self.assertEqual((floor.region, floor.files), ({}, {}))
        self.assertIsNone(self.record(self.a))
        self.assertNotIn('floorLite', self.library._read()[self.a])

    def test_take_off_leaves_another_amps_file_n_alone(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(client)
        floor.put_file(5, b'\x66' * 16, 'full')                            # (two amps at one number)
        floor_amps.queue_off(self.library, self.a)
        self.run_all(client)
        self.assertEqual(floor.region, {})
        self.assertIn(5, floor.files)

    def test_change_number_takes_it_off_the_old_one_and_sends_it_to_the_new_one(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'light16'])
        self.run_all(client)
        ok, words = floor_amps.change_number(self.library, self.a, 9)
        self.assertTrue(ok, words)
        self.assertEqual([i['step'] for i in floor_amps.amp_queue(self.library)], ['off', 'original', 'light16'])
        self.assertTrue(all(r.ok for _, r in self.run_all(client)))
        self.assertEqual(sorted(floor.region), [(9, 1), (9, 2)])
        self.assertEqual(self.record(self.a)['num'], 9)

    def test_sending_to_another_number_is_a_move(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(client)
        floor_amps.queue_send(self.library, self.a, 6, ['light14'])
        self.run_all(client)
        self.assertEqual(sorted(floor.region), [(6, 1), (6, 3)])


class OldCaptureTests(Base):
    """v0.10.0 captures already at a number (file n)."""

    def setUp(self):
        super().setUp()
        self.client_, self.floor = self.client()
        self.cid = b'\x20' * 16
        self.floor.put_file(20, self.cid, 'original')
        set_record(self.library, self.a, 'floorLite', {'original': {'state': 'on-floor', 'idx': 20, 'cid': self.cid.hex()}})
        self.before = json.loads(json.dumps(self.library._read()[self.a]))

    def test_the_migration_gives_the_amp_its_number_and_leaves_the_old_records(self):
        self.assertEqual(floor_amps.migrate(self.library), 1)
        self.assertEqual(floor_amps.migrate(self.library), 0)
        self.assertEqual(self.record(self.a), {'num': 20, 'versions': {}, 'todo': {}})
        after = self.library._read()[self.a]
        self.assertEqual({k: v for k, v in after.items() if k != 'floorAmp'}, self.before)

    def test_its_other_versions_go_to_their_slots_and_file_n_stays(self):
        floor_amps.migrate(self.library)
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]
        self.assertEqual(view['num'], 20)
        self.assertTrue(view['old'])
        self.assertEqual(view['versions']['original']['state'], 'old')
        floor_amps.queue_send(self.library, self.a, 20, ['original', 'light16', 'full'])
        results = self.run_all(self.client_)
        self.assertEqual([r.ok for _, r in results], [True, True, False])
        self.assertEqual(sorted(self.floor.region), [(20, 2)])              # (the A2 Lite is file 20's: not sent again)
        self.assertEqual(self.floor.files[20]['cid'], self.cid)             # (and stays: the Full has no place there)
        self.assertEqual(results[2][1].message, floor_amps.FULL_BLOCKED.format(n=20, name='A2 Lite'))

    def test_a_downgrade_reads_the_catalog_as_before(self):
        floor_amps.migrate(self.library)
        floor_amps.queue_send(self.library, self.a, 20, ['light16'])
        self.run_all(self.client_)
        entry = self.library.entries()[self.a]
        stripped = {k: v for k, v in entry.items() if k != 'floorAmp'}
        self.assertEqual(nam_library.library_row(self.a, entry, lite_store=True),
                         nam_library.library_row(self.a, stripped, lite_store=True))
        self.assertEqual(nam_library.floor_models(entry), {'original': 20})
        queue = self.library.floor_queue()
        self.assertEqual(queue, [])                                          # (an old editor finds nothing to do)
        listed = self.client_.list()
        self.assertTrue(listed.ok)
        self.library.reconcile_floor_list(listed.data)                       # (an old editor's LIST: file n only)
        kept = self.library._read()[self.a]['floorLite']['original']
        self.assertEqual({k: kept[k] for k in ('state', 'idx', 'cid')}, self.before['floorLite']['original'])

    def test_two_amps_at_one_number_are_shown(self):
        # (file 20 holds a's v0.10.0 copy; b may go there only by replacing it, item 7: so the old copy is written
        # back after b's versions, as an older editor still can)
        del self.floor.files[20]
        floor_amps.queue_send(self.library, self.b, 20, ['original'])
        self.run_all(self.client_)
        self.floor.put_file(20, self.cid, 'original')
        view = floor_amps.amps_view(self.library, FIRMWARE, self.client_.summary().data, self.client_.list().data)
        self.assertTrue(view['numbers']['20'].get('two'))


class NoVersionRegionTests(Base):
    def test_a_v0_10_0_floor_is_sent_nothing_of_the_region(self):
        floor = FakeFloor()
        client, _ = self.client(floor, store=V010)
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'], replace=True)
        results = self.run_all(client)
        self.assertTrue(all(r.status == 'no-versions' for _, r in results), results)
        self.assertEqual(floor.log, [])
        self.assertEqual(client.summary().status, 'no-versions')
        self.assertEqual(client.list_number(5).status, 'no-versions')
        raw, meta = lite_file(self.a, 'original')
        self.assertEqual(client.upload_version(raw, meta, 5, 1).status, 'no-versions')
        self.assertEqual(client.delete_version(fcs.StoreEntry(5, b'1' * 16, place=1, amp=1)).status, 'no-versions')
        self.assertEqual(floor.log, [])

    def test_no_store_sends_nothing(self):
        floor = FakeFloor()
        client = StoreClient(floor, None)
        self.assertEqual(client.summary().status, 'no-store')
        self.assertFalse(client.upload_version(b'x', {}, 5, 1).ok)
        self.assertEqual(floor.log, [])


class ReconcileTests(Base):
    def test_a_slot_gone_is_dropped_and_one_found_is_added(self):
        client, floor = self.client()
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'light16'])
        self.run_all(client)
        del floor.region[(5, 2)]
        floor.put_version(5, 'light14', b'\x05' * 16, amp=floor_amps.amp_id(self.a))
        floor.put_version(8, 'original', b'\x08' * 16, amp=floor_amps.amp_id(self.b))
        self.assertEqual(floor_amps.reconcile(self.library, client.summary().data), 2)
        self.assertEqual(sorted(self.record(self.a)['versions']), ['light14', 'original'])
        self.assertEqual(self.record(self.b)['num'], 8)
        self.assertEqual(floor_amps.reconcile(self.library, client.summary().data), 0)

    def test_a_summary_that_cannot_be_read_changes_nothing(self):
        class Odd(FakeFloor):
            def do_summary(self, params):
                return {fcs.R['total']: 3, fcs.R['entries']: [{fcs.R['idx']: 5, fcs.R['mask']: 2, fcs.R['amp']: 1}]}
        client, _ = self.client(Odd(versions=True))
        self.assertEqual(client.summary().status, 'list-incomplete')


class ViewTests(Base):
    def test_the_next_free_number_skips_numbers_in_use_and_kept_ones(self):
        floor_amps.queue_send(self.library, self.a, 1, ['original'])
        view = floor_amps.amps_view(self.library, FIRMWARE, kept={2})
        self.assertEqual(view['nextFree'], 3)
        self.assertEqual(view['numbers']['1']['id'], self.a)
        self.assertEqual(view['rows'][self.b]['num'], None)
        self.assertEqual(view['rows'][self.b]['versions']['original']['words'], 'On this PC')
        self.assertEqual(view['rows'][self.b]['versions']['light16']['state'], 'make')
        self.assertEqual(view['rows'][self.a]['versions']['original']['state'], 'going')

    def test_a_version_this_build_has_no_block_for_is_not_offered(self):
        firmware = FloorFirmware(store=AMPS, full=True, engine=True, source='floor', lite16=False, lite14=True)
        view = floor_amps.amps_view(self.library, firmware)
        self.assertEqual(view['rows'][self.a]['versions']['light16']['state'], 'noblock')
        self.assertNotIn('light16', view['offered'])


if __name__ == '__main__':
    unittest.main()


class SessionTests(Base):
    """The launcher's store session (start, close, a click's): the amps' steps follow the queue on a version Floor only."""

    def session(self, floor, firmware=FIRMWARE, **kw):
        return fcs.run_store_session(firmware, self.library, firmware_tools=None, transport=floor,
                                     convert_amp=convert(), **kw)

    def test_the_session_sends_the_steps_then_reads_the_summary(self):
        floor = FakeFloor(versions=True)
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        report = self.session(floor)
        self.assertEqual([status for _, _, status in report.results], ['ok', 'ok'])
        self.assertEqual(sorted(floor.region), [(5, 1)])
        self.assertEqual(sorted(floor.files), [5])
        self.assertEqual(report.summary[5][1], floor_amps.amp_id(self.a))
        self.assertEqual(floor_amps.amp_queue(self.library), [])

    def test_one_step_alone(self):
        floor = FakeFloor(versions=True)
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        report = self.session(floor, only=floor_amps.step_id(self.a, 'original'), requeue=False)
        self.assertEqual(report.results, [(floor_amps.step_id(self.a, 'original'), 'send', 'ok')])
        self.assertEqual([i['step'] for i in floor_amps.amp_queue(self.library)], ['full'])

    def test_a_v0_10_0_floor_never_sees_the_steps_or_a_summary(self):
        floor = FakeFloor()
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        old = FloorFirmware(store=V010, full=True, engine=True, source='floor', pedal=True, lite16=True, lite14=True)
        self.assertIsNone(self.session(floor, old))                          # (nothing of today's queue: no link)
        self.assertEqual(floor.log, [])
        report = self.session(floor, old, read_anyway=True)
        self.assertNotIn('SUMMARY', floor.ops())
        self.assertFalse(any(P['amp'] in p or P['places'] in p for _, p in floor.log))
        self.assertIsNone(report.summary)

    def test_a_conversion_that_fails_is_said_on_the_version(self):
        floor = FakeFloor(versions=True)
        floor_amps.queue_send(self.library, self.a, 5, ['light16'])

        def broken(identity, variant):
            raise ValueError('The Lite 16 file is gone')
        report = fcs.run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=floor, convert_amp=broken)
        self.assertEqual(report.results[0][2], 'refused')
        self.assertEqual(self.record(self.a)['versions']['light16'],
                         {'state': 'failed', 'message': 'The Lite 16 file is gone'})
