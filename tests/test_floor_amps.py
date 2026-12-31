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
        self.assertEqual({n: f['kind'] for n, f in floor.files.items()}, {5: 1})    # (the Full: file 5, which plays it)
        begins = floor.params('BEGIN')
        self.assertEqual([b[P['idx']] for b in begins], [5] * 4)
        self.assertEqual([b.get(P['amp']) for b in begins], [floor_amps.amp_id(self.a)] * 3 + [None])
        self.assertEqual(floor.ops().count('COMMIT'), 4)
        record = self.record(self.a)
        self.assertEqual(record['num'], 5)
        self.assertEqual({v: r['state'] for v, r in record['versions'].items()},
                         dict.fromkeys(['original', 'light16', 'light14'], 'on-floor'))
        entry = self.library.entries()[self.a]
        self.assertEqual((entry['floorStore']['state'], entry['floorStore']['idx']), ('on-floor', 5))
        self.assertEqual(floor_amps.on_floor(entry), {'original', 'light16', 'light14', 'full'})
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
        self.assertEqual(floor.files, {})                                   # (no COMMIT: nothing half-sent stays)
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
        self.assertNotIn('full', self.record(self.a)['versions'])            # (the failure's words end there)
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]['versions']
        self.assertEqual(view['full'], {'state': 'old', 'words': 'On the Floor'})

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
        floor_amps.queue_send(self.library, self.b, 7, ['original', 'full'])
        self.run_all(self.client_)
        self.assertEqual(self.floor.files[7]['kind'], 1)                     # (B's Full: file 7)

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
        self.assertNotIn(7, self.floor.files)                               # (file 7 held the old amp's Full)
        self.assertIn(self.b, self.library.entries())
        self.assertIsNone(self.record(self.b))                              # (the old amp has no number now)
        self.assertNotIn('floorStore', self.library._read()[self.b])        # (nor its Full's record)
        self.assertEqual(self.record(self.a)['num'], 7)

    def test_a_replace_that_stopped_taking_the_old_amp_off_is_finished_first(self):
        self.floor.fail[('DELETE', 2)] = 'silent'
        floor_amps.queue_send(self.library, self.a, 7, ['original'], replace=True)
        results = self.run_all(self.client_, requeue=True)
        self.assertFalse(results[0][1].ok)
        self.assertEqual(self.record(self.a)['todo']['clear'], 7)
        self.assertEqual(self.floor.ops().count('BEGIN'), 2)                # (B's two: nothing new went to 7)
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
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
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
        floor_amps.queue_send(self.library, self.a, 20, ['original', 'light16'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual(sorted(self.floor.region), [(20, 2)])               # (the A2 Lite is file 20's: not sent again)
        self.assertEqual(self.floor.files[20]['cid'], self.cid)

    def test_its_full_takes_file_n_once_the_old_copy_has_its_own_place(self):
        floor_amps.migrate(self.library)
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]
        self.assertEqual(view['num'], 20)
        self.assertTrue(view['old'])
        self.assertEqual(view['versions']['original']['state'], 'old')
        floor_amps.queue_send(self.library, self.a, 20, ['light16', 'full'])
        # (the A2 Lite is file 20's, where the Full goes: it is sent to its place too, first)
        self.assertEqual([i['step'] for i in floor_amps.amp_queue(self.library)], ['original', 'light16', 'full'])
        results = self.run_all(self.client_)
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual(sorted(self.floor.region), [(20, 1), (20, 2)])
        self.assertEqual((sorted(self.floor.files), self.floor.files[20]['kind']), ([20], 1))
        entry = self.library.entries()[self.a]
        self.assertNotIn('floorLite', entry)                                 # (its old copy is off)
        self.assertEqual(floor_amps.on_floor(entry), {'original', 'light16', 'full'})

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


class FullTests(Base):
    """The Full goes to file n at its amp's number, the only file a NAM A2 Full block plays; never to place 5."""

    def full(self, identity=None):
        return bytes.fromhex(identity or self.a)[:16]

    def held(self):
        return floor_amps.amps_view(self.library, FIRMWARE, self.client_.summary().data, self.client_.list().data)['held']

    def row(self):
        return floor_amps.amps_view(self.library, FIRMWARE, self.client_.summary().data,
                                    self.client_.list().data)['rows'][self.a]

    def setUp(self):
        super().setUp()
        self.client_, self.floor = self.client()

    def from_before(self, number):
        """a's v0.10.0 Full, at a number of its own."""
        self.floor.put_file(number, self.full(), 'full')
        self.library.reconcile_floor_list(self.client_.list().data)

    def test_the_number_holds_the_full_beside_the_lites(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual(self.held(), {'5': ['original', 'full']})
        self.assertFalse(self.row()['old'])                                 # (a Full there is not "sent before versions")
        before = self.floor.commits
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual(self.floor.commits, before)                        # (there already: not sent again)

    def shown(self):
        """a's library row as the page gets it: (its versions on the Floor, on the Floor at all, its "On the Floor" line)."""
        import workbench
        view = workbench.library_view(self.library, amps=floor_amps.amps_view(
            self.library, FIRMWARE, self.client_.summary().data, self.client_.list().data))
        row = next(row for row in view['rows'] if row['id'] == self.a)
        return row['floorModels'], row['onFloor'], row['floorWhere']

    def test_the_library_row_says_which_versions_are_on_the_floor(self):
        self.assertEqual(self.shown(), ({}, False, 'Not on the Floor yet'))
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.assertEqual(self.shown(), ({'original': 5}, True, 'Number 5'))
        self.floor.put_version(5, 'full', self.full(), amp=floor_amps.amp_id(self.a))
        floor_amps.reconcile(self.library, self.client_.summary().data)
        self.assertEqual(self.shown()[0], {'original': 5})                  # (in place 5 no block plays it)
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        self.run_all(self.client_)
        self.assertEqual(self.shown()[0], {'original': 5, 'full': 5})

    def test_the_library_row_keeps_a_v0_10_0_full_at_its_own_number(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.from_before(9)
        self.assertEqual(self.shown()[0], {'original': 5, 'full': 9})

    def test_one_an_earlier_editor_sent_to_place_5_is_to_send_again_and_comes_off(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.floor.put_version(5, 'full', self.full(), amp=floor_amps.amp_id(self.a))
        floor_amps.reconcile(self.library, self.client_.summary().data)
        self.assertEqual(self.held(), {'5': ['original']})                  # (never counted as a Full that plays)
        self.assertEqual(self.row()['versions']['full'], {'state': 'pc', 'words': 'To send', 'note': floor_amps.FULL_UNPLAYED})
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual((sorted(self.floor.region), sorted(self.floor.files)), ([(5, 1)], [5]))
        self.assertNotIn('full', self.record(self.a)['versions'])
        self.assertEqual(self.row()['versions']['full'], {'state': 'old', 'words': 'On the Floor'})

    def test_a_send_that_failed_stays_said_while_place_5_holds_the_old_one(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.floor.put_version(5, 'full', self.full(), amp=floor_amps.amp_id(self.a))
        self.floor.fail[('BEGIN', 2)] = self.floor.fail[('BEGIN', 3)] = 'silent'
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        self.assertFalse(self.run_all(self.client_)[0][1].ok)
        floor_amps.reconcile(self.library, self.client_.summary().data)
        self.assertEqual(self.row()['versions']['full']['state'], 'bad')
        self.assertIn((5, 5), self.floor.region)                            # (nothing comes off before the new one is in)

    def test_a_v0_10_0_full_at_its_own_number_moves_to_its_amps(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.from_before(40)
        self.assertEqual(self.row()['num'], 5)
        self.assertEqual(self.row()['versions']['full']['note'], floor_amps.FULL_MOVES.format(m=40, n=5))
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual(sorted(self.floor.files), [5])                     # (the Floor holds one copy of a Full)
        self.assertEqual(self.library.entries()[self.a]['floorStore']['idx'], 5)

    def test_one_at_a_number_the_record_did_not_know_is_not_taken_off(self):
        self.floor.put_file(40, self.full(), 'full')                        # (nobody was asked who plays 40)
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        results = self.run_all(self.client_)
        self.assertEqual((results[1][1].status, results[1][1].message), ('refused', floor_amps.FULL_AT.format(m=40, n=5)))
        self.assertEqual(sorted(self.floor.files), [40])

    def test_a_full_only_amp_from_v0_10_0_keeps_its_number_and_its_full(self):
        self.from_before(40)
        floor_amps.migrate(self.library)
        self.assertEqual(self.record(self.a)['num'], 40)
        floor_amps.queue_send(self.library, self.a, 40, ['original'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual(self.held(), {'40': ['original', 'full']})

    def test_another_captures_file_at_the_number_is_never_touched(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.floor.put_file(5, b'\x66' * 16, 'original')
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        self.assertEqual(self.run_all(self.client_)[0][1].status, 'other-amp')
        self.assertEqual(self.floor.files[5]['cid'], b'\x66' * 16)

    def test_the_old_copy_stays_while_its_version_has_no_place(self):
        cid = b'\x20' * 16
        self.floor.put_file(5, cid, 'original')
        set_record(self.library, self.a, 'floorLite', {'original': {'state': 'on-floor', 'idx': 5, 'cid': cid.hex()}})
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        full = floor_amps.amp_queue(self.library)[-1]
        result = floor_amps.run_step(self.client_, self.library, full, convert=convert(), requeue=False)
        self.assertEqual((result.status, result.message), ('refused', floor_amps.FULL_ROOM.format(n=5, name='A2 Lite')))
        self.assertEqual(self.floor.files[5]['cid'], cid)

    def test_an_old_copy_this_pc_cannot_send_again_is_not_taken_off_for_the_full(self):
        set_record(self.library, self.b, 'floorLite', {'light16': {'state': 'on-floor', 'idx': 5, 'cid': '20' * 16}})
        ok, words = floor_amps.queue_send(self.library, self.b, 5, ['full'])
        self.assertEqual((ok, words), (False, floor_amps.FULL_NO_COPY.format(n=5, name='Lite 16')))

    def test_a_conversion_that_fails_takes_nothing_off(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_all(self.client_)
        self.from_before(40)
        floor_amps.queue_send(self.library, self.a, 5, ['full'])

        def broken(identity, variant):
            raise ValueError('The original .nam is gone')
        result = floor_amps.run_step(self.client_, self.library, floor_amps.amp_queue(self.library)[0], convert=broken)
        self.assertEqual(result.status, 'refused')
        self.assertEqual(sorted(self.floor.files), [40])

    def test_a_damaged_full_is_replaced(self):
        self.from_before(5)
        self.floor.files[5]['state'] = 1
        self.library.reconcile_floor_list(self.client_.list().data)
        set_record(self.library, self.a, 'floorStore', {'state': 'damaged', 'idx': 5})
        floor_amps.queue_send(self.library, self.a, 5, ['full'])
        results = self.run_all(self.client_)
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual(self.floor.files[5]['state'], 0)

    def test_a_move_and_a_take_off_carry_the_full(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original', 'full'])
        self.run_all(self.client_)
        floor_amps.change_number(self.library, self.a, 9)
        self.assertEqual([i['step'] for i in floor_amps.amp_queue(self.library)], ['off', 'original', 'full'])
        self.assertTrue(all(r.ok for _, r in self.run_all(self.client_)))
        self.assertEqual(self.held(), {'9': ['original', 'full']})
        floor_amps.queue_off(self.library, self.a)
        self.run_all(self.client_)
        self.assertEqual((self.floor.region, self.floor.files), ({}, {}))
        self.assertIsNone(floor_amps.number_of(self.library.entries()[self.a]))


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
        floor.put_version(5, 'full', b'\x05' * 16, amp=floor_amps.amp_id(self.a))
        floor.put_version(8, 'original', b'\x08' * 16, amp=floor_amps.amp_id(self.b))
        self.assertEqual(floor_amps.reconcile(self.library, client.summary().data), 2)
        self.assertEqual(sorted(self.record(self.a)['versions']), ['full', 'original'])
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
        self.assertEqual((sorted(floor.region), sorted(floor.files)), ([(5, 1)], [5]))
        self.assertEqual(report.summary, {5: (0b000011, floor_amps.amp_id(self.a))})
        # (and the LIST of the same session leaves the Full's record as the send wrote it)
        self.assertEqual(self.library.entries()[self.a]['floorStore']['idx'], 5)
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
