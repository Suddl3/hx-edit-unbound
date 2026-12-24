"""The Floor's capture store from the library and the launcher: the catalog's floorStore field and its queue, the row
words, the launch's store session (bounded, never fails the launch, the queue persists) and the 0x4f ids. A fake Floor
and a fake converter; no device."""
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

import floor_capture_store as fcs
from floor_capture_store import P, R, StoreEntry, TransportError, run_store_session
import floor_firmware
from floor_firmware import FloorFirmware
import floor_reference
import nam_library
from nam_library import FLOOR_NOT_A2_FULL, Library, floor_cid, floor_store_text, library_row

from test_floor_capture_store import FakeFloor, OPS as OPS_BY_NUMBER, STORE, SplitFloor, capture
from test_startup_problems import launcher_module

FIRMWARE = FloorFirmware(store=STORE, source='floor')


def add(library, n):
    """A kept capture (its bytes are made up) -> its identity."""
    data = json.dumps({'architecture': 'WaveNet', 'weights': [float(n)], 'config': {}, 'n': n}).encode()
    return library.add_data(data, f'Capture {n}.nam', name=f'Capture {n}')[0]


def converter(seen=None):
    """A fake converter: the capture's raw values are made from its file name (the identity), the cid is the library's."""
    def convert(path):
        if seen is not None:
            seen.append(Path(path).name)
        raw, meta = capture(seed=int(Path(path).stem[:2], 16) or 1)
        meta['cid'] = bytes.fromhex(Path(path).stem)[:16]
        return raw, meta
    return convert


class LibraryFloorStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)

    def store(self, identity):
        return self.library.entries()[identity].get('floorStore')

    def test_cid_is_the_first_sixteen_bytes_of_the_identity(self):
        data = Path(self.library.folder, self.a + '.nam').read_bytes()
        self.assertEqual(floor_cid(self.a), hashlib.sha256(data).digest()[:16])

    def test_send_queues_with_the_waiting_words_and_survives_a_reload(self):
        words = self.library.queue_floor_action(self.a, 'send')
        self.assertEqual(words, 'Waiting: goes to the Floor when HX Edit Unbound closes, or at its next start')
        again = Library(self.library.folder)                                  # a new process reads the same catalog
        queue = again.floor_queue()
        self.assertEqual([(q['id'], q['action'], q['state']) for q in queue], [(self.a, 'send', 'pending')])
        self.assertEqual(Path(queue[0]['path']).name, self.a + '.nam')
        row = library_row(self.a, again.entries()[self.a])
        self.assertEqual((row['floorStore'], row['floorStoreText']),
                         ({'state': 'pending', 'idx': None, 'queued': 'send'}, words))

    def test_a_capture_the_converter_refuses_is_refused_at_once(self):
        def check(path):
            raise ValueError('8 channels needed')
        with self.assertRaises(ValueError) as caught:
            self.library.queue_floor_action(self.a, 'send', check=check)
        self.assertEqual(str(caught.exception), FLOOR_NOT_A2_FULL)
        self.assertEqual(FLOOR_NOT_A2_FULL, fcs.NOT_A2_FULL_MESSAGE)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertIsNone(self.store(self.a))

    def test_remove_play_and_their_conditions(self):
        with self.assertRaises(ValueError):
            self.library.queue_floor_action(self.a, 'remove')                 # not on the Floor
        with self.assertRaises(ValueError):
            self.library.queue_floor_action(self.a, 'play')
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=9, crc=5)
        self.assertEqual(floor_store_text(self.store(self.a)), 'Model 9')
        with self.assertRaises(ValueError):
            self.library.queue_floor_action(self.a, 'send')                   # already there
        self.assertTrue(self.library.queue_floor_action(self.a, 'play').startswith('Waiting'))
        self.library.queue_floor_action(self.a, 'remove')                     # replaces the play
        self.assertEqual([q['action'] for q in self.library.floor_queue()], ['remove'])

    def test_taking_back_a_send_that_has_not_gone_is_just_that(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.queue_floor_action(self.a, 'remove')
        self.assertEqual(self.library.floor_queue(), [])
        self.assertIsNone(self.store(self.a))

    def test_the_queue_is_oldest_first(self):
        c = add(self.library, 3)
        with patch('nam_library.time.time', side_effect=[3.0, 1.0, 2.0]):
            for identity in (self.a, self.b, c):
                self.library.queue_floor_action(identity, 'send')
        self.assertEqual([q['id'] for q in self.library.floor_queue()], [self.b, c, self.a])

    def test_results_done_keep_drop(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.record_floor_result(self.a, 'keep', message=fcs.LOCKED_MESSAGE)
        self.assertEqual(self.library.floor_queue()[0]['action'], 'send')
        self.assertEqual(floor_store_text(self.store(self.a)), fcs.LOCKED_MESSAGE)
        self.library.record_floor_result(self.a, 'drop', message=FLOOR_NOT_A2_FULL)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertEqual(floor_store_text(self.store(self.a)), FLOOR_NOT_A2_FULL)
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=8, crc=1)
        self.assertEqual(self.store(self.a), {'state': 'on-floor', 'idx': 8, 'crc': 1})
        self.library.queue_floor_action(self.a, 'remove')
        self.library.record_floor_result(self.a, 'done', state=None)
        self.assertIsNone(self.store(self.a))
        with self.assertRaises(ValueError):
            self.library.record_floor_result(self.a, 'maybe')

    def test_the_rows_say_what_the_plan_says(self):
        self.assertEqual(nam_library.FLOOR_WAITING['send'], 'Waiting: goes to the Floor when HX Edit Unbound closes, or at its next start')
        self.assertEqual(floor_store_text({'state': 'needs-resend', 'idx': 8}), 'Made for another firmware: will be re-sent')
        self.assertEqual(floor_store_text(None), '')
        self.assertEqual(floor_store_text({'state': 'on-floor', 'idx': 8, 'message': fcs.BUSY_MESSAGE}), fcs.BUSY_MESSAGE)
        row = library_row(self.a, self.library.entries()[self.a])
        self.assertEqual((row['floorStore'], row['floorStoreText']), (None, ''))

    def test_the_list_brings_the_catalog_in_line(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.record_floor_result(self.b, 'done', state='on-floor', idx=9, crc=1)
        listed = [StoreEntry(idx=8, cid=floor_cid(self.a), crc=7, state='ok')]
        self.assertEqual(self.library.reconcile_floor_list(listed), 2)       # a: sent and there; b: no longer there
        self.assertEqual(self.store(self.a), {'state': 'on-floor', 'idx': 8, 'crc': 7})
        self.assertIsNone(self.store(self.b))
        self.assertEqual(self.library.reconcile_floor_list(listed), 0)       # nothing to change: nothing written
        # a capture the Floor holds for another value map is re-sent by itself, at its number
        listed = [StoreEntry(idx=8, cid=floor_cid(self.a), crc=7, state='needs-resend')]
        self.library.reconcile_floor_list(listed)
        queue = self.library.floor_queue()
        self.assertEqual([(q['action'], q['state'], q['idx']) for q in queue], [('send', 'needs-resend', 8)])
        self.assertEqual(floor_store_text(self.store(self.a)), nam_library.FLOOR_WAITING['send'])
        # a queued remove of one that is gone is done; a queued send of one that is gone stays pending
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=8, crc=7)
        self.library.queue_floor_action(self.a, 'remove')
        self.library.reconcile_floor_list([])
        self.assertIsNone(self.store(self.a))
        self.library.queue_floor_action(self.b, 'send')
        self.library.reconcile_floor_list([])
        self.assertEqual(self.store(self.b)['state'], 'pending')
        self.assertEqual([q['id'] for q in self.library.floor_queue()], [self.b])


class FloorIdsTests(unittest.TestCase):
    def reply(self, blocks):
        return {'fmt': 1, 'blocks': blocks, 'feat': []}

    def test_the_full_and_its_engine_are_learned_from_the_answer(self):
        self.assertEqual((floor_firmware.FULL_ID, floor_firmware.ENGINE_ID), (383, 517))
        both = floor_firmware.from_identity(self.reply([[380, 3600], [383, 100], [517, 7500]]))
        self.assertEqual((both.full, both.engine, both.nam_cost), (True, True, 3600))
        plain = floor_firmware.from_identity(self.reply([[380, 3600]]))
        self.assertEqual((plain.full, plain.engine), (False, False))

    def test_a_cost_the_floor_gives_the_full_or_its_engine_must_be_sane(self):
        # (the load goes into HX Edit's DSP sum, so a nonsense number is not taken: the block is not offered)
        for bad in (0, -5, 9001, 10 ** 9):
            skewed = floor_firmware.from_identity(self.reply([[380, 3600], [383, bad], [517, 7500]]))
            self.assertEqual((skewed.full, skewed.engine), (False, True), bad)
            skewed = floor_firmware.from_identity(self.reply([[380, 3600], [383, 100], [517, bad]]))
            self.assertEqual((skewed.full, skewed.engine), (True, False), bad)
        sane = floor_firmware.from_identity(self.reply([[380, 3600], [383, 1], [517, 9000]]))
        self.assertEqual((sane.full, sane.engine, sane.full_cost, sane.engine_cost), (True, True, 1, 9000))

    def test_nothing_else_changes(self):
        both = floor_firmware.from_identity(self.reply([[380, 3600], [383, 100], [517, 7500]]))
        self.assertEqual(both, floor_firmware.from_identity(self.reply([[380, 3600]])))     # compare ignores them
        self.assertEqual(both.describe(), 'NAM A2 Lite 36%')
        with tempfile.TemporaryDirectory() as folder:
            floor_firmware.record(folder, both)
            # (the copy's record says it has the Full and its engine, as its catalog does: test_floor_full_catalog)
            self.assertEqual(sorted(json.loads(Path(folder, floor_firmware.RECORD).read_text())),
                             ['engine_cost', 'full', 'full_cost', 'lite14', 'lite14_cost', 'lite16', 'lite16_cost', 'nam_cost',
                              'pedal', 'pedal_cost'])
            floor_firmware.record(folder, floor_firmware.from_identity(self.reply([[380, 3600]])))
            self.assertEqual(sorted(json.loads(Path(folder, floor_firmware.RECORD).read_text())),
                             ['lite14', 'lite14_cost', 'lite16', 'lite16_cost', 'nam_cost', 'pedal', 'pedal_cost'])
        with self.assertRaises(ValueError):                                   # a hand-set profile has no such field
            floor_firmware.from_dict({'full': True}, 'settings')


class OutdatedStoreTests(unittest.TestCase):
    """A Floor whose capture store is another version gets no USB link: every queued row says who must update."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)

    def old_floor(self, side='floor'):
        return FloorFirmware(source='floor', store_update=side)

    def test_the_rows_say_which_side_must_update_and_nothing_is_sent(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.record_floor_result(self.b, 'done', state='on-floor', idx=3, crc=1)
        self.library.queue_floor_action(self.b, 'remove')
        for side in ('floor', 'editor'):
            with self.subTest(side=side):
                floor = RecordingFloor()
                report = run_store_session(self.old_floor(side), self.library, firmware_tools=None, transport=floor,
                                           convert=converter())
                self.assertEqual(floor.log, [])                                # no request at all (a transport was given)
                self.assertEqual(sorted(r[2] for r in report.results), [f'update-{side}'] * 2)
                self.assertEqual((report.requests, report.arms), (0, 0))
                for identity in (self.a, self.b):
                    self.assertEqual(floor_store_text(self.library.entries()[identity]['floorStore']),
                                     fcs.UPDATE_MESSAGES[side])
                self.assertEqual(len(self.library.floor_queue()), 2)           # kept for the next start

    def test_no_link_is_opened_for_an_old_store(self):
        self.library.queue_floor_action(self.a, 'send')
        opened = []

        class Spy(fcs.PrelaunchTransport):
            def _open(self):
                opened.append(1)
                raise AssertionError('opened a link')
        with patch.object(fcs, 'PrelaunchTransport', Spy):
            report = run_store_session(self.old_floor(), self.library, firmware_tools=None, convert=converter())
        self.assertEqual((opened, report.ran, report.listed), ([], True, None))

    def test_an_empty_queue_or_a_floor_without_a_store_says_nothing(self):
        self.assertIsNone(run_store_session(self.old_floor(), self.library, firmware_tools=None))
        self.library.queue_floor_action(self.a, 'send')
        self.assertIsNone(run_store_session(FloorFirmware(source='floor'), self.library, firmware_tools=None))
        self.assertIsNone(self.library.entries()[self.a]['floorStore'].get('message'))

    def test_the_launch_runs_it_for_an_old_store_too(self):
        self.assertTrue(floor_reference.store_session_wanted(floor_reference=True, firmware=self.old_floor()))
        self.assertFalse(floor_reference.store_session_wanted(floor_reference=True, firmware=FloorFirmware(source='floor')))

    def test_status_words_for_the_library(self):
        full = dict(source='floor', full=True, engine=True)
        cases = {'ready': FloorFirmware(store=STORE, **full), 'update-floor': FloorFirmware(store_update='floor', **full),
                 'update-editor': FloorFirmware(store_update='editor', **full),
                 'no-full': FloorFirmware(store=STORE, source='floor'), 'no-store': FloorFirmware(source='floor'),
                 'unknown': FloorFirmware(source='assumed', store=STORE, **{k: v for k, v in full.items() if k != 'source'})}
        for state, firmware in cases.items():
            with self.subTest(state=state):
                got, words = floor_firmware.store_status(firmware)
                self.assertEqual(got, state)
                self.assertEqual(bool(words), state != 'ready')
        self.assertEqual(floor_firmware.store_status(None)[0], 'unknown')
        self.assertIn('Floor firmware', floor_firmware.store_status(cases['update-floor'])[1])


class FullStoreTests(unittest.TestCase):
    """A store for the Full only has 128 places, numbers 1..128 (Model N = place N)."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))

    def test_the_128th_capture_fits_and_the_129th_says_full(self):
        floor = RecordingFloor()
        for i in range(1, 128):                                                # 127 already there
            floor.files[i] = dict(cid=bytes([200 + i % 50, i]) + bytes(14), name=f'n{i}', crc=i, data=b'd', state=0)
        identities = [add(self.library, n) for n in (1, 2)]
        for identity in identities:
            self.library.queue_floor_action(identity, 'send')
        report = run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=floor, convert=converter())
        self.assertEqual([r[2] for r in report.results], ['ok', 'full'])
        self.assertEqual(self.library.entries()[identities[0]]['floorStore']['idx'], 128)
        self.assertEqual(floor_store_text(self.library.entries()[identities[1]]['floorStore']), fcs.FULL_MESSAGE)
        self.assertEqual(len(report.listed), 128)                              # 128 entries, 9 LIST pages, all read
        self.assertGreaterEqual(floor.counts['LIST'], 9)
        self.assertEqual(floor.armed, 0)

    def test_the_numbers_the_firmware_must_match(self):
        self.assertEqual((STORE.fmt, STORE.n, STORE.lo, STORE.hi), (2, 128, 1, 128))


class PolicyTests(unittest.TestCase):
    def test_the_store_opens_only_for_the_floor_reference_profile_with_a_store(self):
        self.assertTrue(floor_reference.store_session_wanted(floor_reference=True, firmware=FIRMWARE))
        self.assertFalse(floor_reference.store_session_wanted(floor_reference=False, firmware=FIRMWARE))
        self.assertFalse(floor_reference.store_session_wanted(floor_reference=True, firmware=FloorFirmware()))
        self.assertFalse(floor_reference.store_session_wanted(floor_reference=True, firmware=None))

    def test_the_policy_text_is_in_the_module(self):
        text = floor_reference.__doc__
        for words in ('empty queue', 'never blocks or fails the launch', '30 s', 'write gate (op 0x48)'):
            self.assertIn(words, text)


class RecordingFloor(FakeFloor):
    """FakeFloor that also refuses to be sent anything but a plain store operation."""

    def request(self, cmd, params):
        assert params[P['op']] < 0x40 or params[P['op']] == fcs.OP['ARM_WRITES'], 'a debug operation from the launcher'
        return super().request(cmd, params)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a, self.b, self.c = (add(self.library, n) for n in (1, 2, 3))

    def run_session(self, floor, **kw):
        kw.setdefault('convert', converter())
        return run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=floor, **kw)

    def store(self, identity):
        return self.library.entries()[identity].get('floorStore')

    def test_a_full_from_a_kept_wav_with_its_original_is_found_on_the_floor(self):
        # the converter's id is the attached .nam's, not the WAV's: send, list, reconcile, the Floor view, remove
        import workbench
        from floor_store_live import LiveStore
        identity = 'ab' * 32
        Path(self.library.folder, identity + '.wav').write_bytes(b'RIFF floor copy')
        entries = self.library._read()
        entries[identity] = dict(name='Klon', irName='Klon', format='.wav')
        self.library._write(entries)
        original = Path(self.folder.name, 'Klon.nam')
        original.write_text('{"weights": [7]}', encoding='utf-8')
        kept = self.library.attach_original(identity, original)
        cid = floor_cid(kept)
        self.assertNotEqual(cid, floor_cid(identity))
        self.assertEqual(nam_library.full_cid(identity, self.library.entries()[identity]), cid)
        self.assertEqual(nam_library.full_cid(self.a, self.library.entries()[self.a]), floor_cid(self.a))
        self.library.queue_floor_action(identity, 'send')
        self.assertEqual(self.library.floor_queue()[0]['cid'], cid.hex())
        floor = RecordingFloor()
        report = self.run_session(floor)
        self.assertEqual(report.results, [(identity, 'send', 'ok')])
        (idx, stored), = floor.files.items()
        self.assertEqual(stored['cid'], cid)                                   # (the wire id stays the converter's)
        self.assertEqual((self.store(identity)['state'], self.store(identity)['idx']), ('on-floor', idx))
        listed = fcs.StoreClient(floor, STORE).list().data
        self.library.record_floor_result(identity, 'done', state=None)        # (forgotten: the LIST alone finds it)
        self.assertEqual(self.library.reconcile_floor_list(listed), 1)
        self.assertEqual((self.store(identity)['state'], self.store(identity)['idx']), ('on-floor', idx))
        self.assertEqual(self.library.store_owner(cid), identity)
        view = workbench.store_slots_view(STORE, listed, 'start', self.library.entries())
        self.assertEqual([(slot['idx'], slot['id'], 'cid' in slot) for slot in view['slots']], [(idx, identity, False)])
        live = LiveStore(None)
        live.listed = listed
        self.assertEqual(live.store_numbers(self.library, identity), (idx,))
        self.assertEqual(fcs.queue_capture_action(self.library, identity, 'remove', FloorFirmware(
            store=STORE, full=True, engine=True, source='floor'))[0], True)
        report = self.run_session(floor)
        self.assertEqual((report.results, floor.files), ([(identity, 'remove', 'ok')], {}))
        self.assertIsNone(self.store(identity))

    def test_an_unmounted_store_takes_no_write_and_keeps_the_marks_and_the_queue(self):
        floor = RecordingFloor()
        self.library.queue_floor_action(self.a, 'send')
        self.assertEqual(self.run_session(floor).results, [(self.a, 'send', 'ok')])
        floor.mount = 'foreign'                                 # (a card read error at the next start)
        self.library.queue_floor_action(self.a, 'remove')
        self.library.queue_floor_action(self.b, 'send')
        floor.log.clear()
        report = self.run_session(floor)
        self.assertFalse({'ARM_WRITES', 'BEGIN', 'DELETE'} & set(floor.all_ops()), floor.all_ops())
        self.assertEqual(report.results, [(self.a, 'remove', 'not-mounted'), (self.b, 'send', 'stopped')])
        self.assertEqual(report.list_status, 'not-mounted')
        self.assertEqual(self.store(self.a)['state'], 'on-floor')
        self.assertEqual(sorted((item['id'], item['action']) for item in self.library.floor_queue()),
                         sorted([(self.a, 'remove'), (self.b, 'send')]))

    def test_a_blank_store_takes_a_queued_full(self):
        floor = RecordingFloor(mount='blank')
        self.library.queue_floor_action(self.a, 'send')
        report = self.run_session(floor)
        self.assertEqual((report.results, report.list_status), ([(self.a, 'send', 'ok')], 'ok'))
        self.assertEqual((floor.mount, self.store(self.a)['state']), ('mounted', 'on-floor'))

    def test_an_empty_queue_touches_nothing(self):
        floor = RecordingFloor()
        self.assertIsNone(self.run_session(floor))
        self.assertEqual(floor.log, [])

    def test_a_firmware_without_a_store_touches_nothing(self):
        self.library.queue_floor_action(self.a, 'send')
        floor = RecordingFloor()
        self.assertIsNone(run_store_session(FloorFirmware(), self.library, firmware_tools=None, transport=floor,
                                            convert=converter()))
        self.assertIsNone(run_store_session(None, self.library, firmware_tools=None, transport=floor))
        self.assertEqual(floor.log, [])
        self.assertEqual(len(self.library.floor_queue()), 1)                  # still queued

    def test_a_send_goes_up_and_the_list_confirms_it(self):
        self.library.queue_floor_action(self.a, 'send')
        floor = RecordingFloor()
        report = self.run_session(floor)
        self.assertEqual(report.results, [(self.a, 'send', 'ok')])
        # the upload's own confirming LIST, then the session's one LIST
        self.assertEqual(floor.ops(), ['INFO', 'BEGIN'] + ['PUT'] * 51 + ['COMMIT', 'LIST', 'LIST'])
        self.assertEqual([e.idx for e in report.listed], [1])
        self.assertEqual(self.store(self.a)['state'], 'on-floor')
        self.assertEqual(self.store(self.a)['idx'], 1)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertEqual(floor_store_text(self.store(self.a)), 'Model 1')

    def test_a_split_commit_firmware_works_through_the_session(self):
        self.library.queue_floor_action(self.a, 'send')
        report = self.run_session(SplitFloor(steps=8))
        self.assertEqual(report.results, [(self.a, 'send', 'ok')])
        self.assertEqual(self.store(self.a)['state'], 'on-floor')

    def test_conversion_comes_before_the_link_is_opened(self):
        order = []

        class Floor(RecordingFloor):
            def request(self, cmd, params):
                order.append('request')
                return super().request(cmd, params)
        for identity in (self.a, self.b):
            self.library.queue_floor_action(identity, 'send')

        def convert(path):
            order.append('convert')
            return converter()(path)
        self.run_session(Floor(), convert=convert)
        self.assertEqual(order[:2], ['convert', 'convert'])
        self.assertEqual(order[2], 'request')

    def test_a_floor_that_will_not_open_its_gate_is_one_attempt_per_launch(self):
        for identity in (self.a, self.b, self.c):
            self.library.queue_floor_action(identity, 'send')
        for launch in range(2):                                                # two launches: each asks once
            floor = RecordingFloor(arm_refuses=fcs.BAD_PARAMS)
            report = self.run_session(floor)
            self.assertEqual(floor.all_ops(), ['INFO', 'ARM_WRITES', 'ARM_WRITES', 'LIST', 'INFO', 'LIST'])    # arm, lock; no BEGIN at all
            self.assertEqual((report.arms, report.lock_unconfirmed), (1, 0))
            self.assertEqual(len(report.results), 3)
            self.assertEqual({r[2] for r in report.results}, {'locked', 'stopped'})
            self.assertEqual(len(self.library.floor_queue()), 3)               # the queue is intact
            for identity in (self.a, self.b, self.c):
                self.assertEqual(floor_store_text(self.store(identity)), fcs.LOCKED_MESSAGE)

    def test_a_gate_the_firmware_keeps_locking_is_two_tries_in_the_whole_launch(self):
        for identity in (self.a, self.b):
            self.library.queue_floor_action(identity, 'send')
        floor = RecordingFloor(drop_gate={('PUT', 10), ('PUT', 70)})
        report = self.run_session(floor)
        self.assertEqual(floor.ops().count('BEGIN'), 2)                        # the first item: two tries; the second: none
        self.assertEqual(floor.ops().count('COMMIT'), 2)
        self.assertEqual((floor.commits, floor.armed, floor.gate_log()[-1]), (0, 0, 0))
        self.assertEqual(len(self.library.floor_queue()), 2)
        self.assertEqual([r[2] for r in report.results], ['locked', 'stopped'])

    def test_every_write_of_a_queue_is_armed_and_locked_for_itself(self):
        for auto in (True, False):
            with self.subTest(auto_relock=auto):
                floor = RecordingFloor(auto_relock=auto)
                for action in ('send', 'remove'):
                    for identity in (self.a, self.b, self.c):
                        self.library.queue_floor_action(identity, action)
                    floor.log.clear()
                    report = self.run_session(floor)
                    self.assertEqual([r[2] for r in report.results], ['ok'] * 3)
                    self.assertEqual((floor.gate_log(), floor.armed, report.arms, report.lock_unconfirmed),
                                     ([1, 0] * 3, 0, 3, 0))
                    self.assertEqual(self.library.floor_queue(), [])

    def test_a_floor_not_ready_stops_the_queue_and_keeps_it(self):
        for identity in (self.a, self.b, self.c):
            self.library.queue_floor_action(identity, 'send')
        floor = RecordingFloor(uptime_ok=0)
        report = self.run_session(floor)
        self.assertEqual(floor.ops(), ['INFO', 'LIST', 'INFO', 'LIST'])     # (the empty LIST checked: mounted, listed again)
        self.assertEqual(report.results[0][2], 'busy')
        self.assertEqual(len(self.library.floor_queue()), 3)
        self.assertEqual(floor_store_text(self.store(self.c)), fcs.BUSY_MESSAGE)

    def test_no_floor_at_all_keeps_everything_queued(self):
        class Gone:
            def request(self, cmd, params):
                raise TransportError(None, 'no Floor connected')
        self.library.queue_floor_action(self.a, 'send')
        report = self.run_session(Gone())
        self.assertEqual(report.results[0][2], 'busy')
        self.assertEqual(len(self.library.floor_queue()), 1)
        self.assertIsNone(report.listed)

    def test_a_capture_the_converter_refuses_is_dropped_and_never_sent(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.queue_floor_action(self.b, 'send')

        def convert(path):
            if Path(path).stem == self.a:
                raise fcs.floor_raw_converter.NamRawError('not an A2 Full capture')
            return converter()(path)
        floor = RecordingFloor()
        report = self.run_session(floor, convert=convert)
        self.assertEqual({r[0]: r[2] for r in report.results}, {self.a: 'refused', self.b: 'ok'})
        self.assertEqual(floor_store_text(self.store(self.a)), FLOOR_NOT_A2_FULL)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertEqual(len(floor.params('BEGIN')), 1)

    def test_the_busy_words_fit_a_close_as_well_as_a_start(self):
        # (at the close a link that will not open is HX Edit still holding the Floor, not "just switched on" alone)
        self.assertIn('HX Edit still has it', fcs.BUSY_MESSAGE)
        self.assertIn('next start', fcs.BUSY_MESSAGE)

    def test_any_other_value_error_is_a_failure_not_a_refusal(self):
        # (a bad id or an undecodable file in the converter's wrapper is not "not an A2 Full capture")
        self.library.queue_floor_action(self.a, 'send')

        def convert(path):
            raise ValueError('non-hexadecimal number found')
        floor = RecordingFloor()
        report = self.run_session(floor, convert=convert)
        self.assertEqual(report.results, [(self.a, 'send', 'convert-failed')])
        self.assertEqual([q['action'] for q in self.library.floor_queue()], ['send'])      # kept, not dropped
        self.assertNotEqual(floor_store_text(self.store(self.a)), FLOOR_NOT_A2_FULL)

    def test_a_converter_that_crashes_keeps_the_send_queued(self):
        self.library.queue_floor_action(self.a, 'send')

        def convert(path):
            raise RuntimeError('no python')
        floor = RecordingFloor()
        report = self.run_session(floor, convert=convert)
        self.assertEqual(report.results, [(self.a, 'send', 'convert-failed')])
        self.assertEqual(len(self.library.floor_queue()), 1)
        self.assertNotIn('BEGIN', floor.ops())

    def test_a_missing_converter_keeps_the_send_and_names_this_computers_setup_script(self):
        self.library.queue_floor_action(self.a, 'send')

        def convert(path):
            raise fcs.floor_raw_converter.ConverterMissing('no checkout')
        report = self.run_session(RecordingFloor(), convert=convert)
        self.assertEqual(report.results, [(self.a, 'send', 'no-converter')])
        self.assertEqual(len(self.library.floor_queue()), 1)
        script = './setup.sh' if sys.platform == 'darwin' else 'setup.ps1'
        words = f'Needs the hx-unbound-floor tools beside the editor ({script} gets them); will retry next start'
        self.assertEqual(fcs.CONVERTER_MISSING_MESSAGE, words)
        self.assertEqual(self.store(self.a)['message'], words)

    def test_remove_and_play(self):
        floor = RecordingFloor()
        self.library.queue_floor_action(self.a, 'send')
        self.run_session(floor)
        self.library.queue_floor_action(self.a, 'play')
        report = self.run_session(floor)
        self.assertEqual(report.results, [(self.a, 'play', 'ok')])
        self.assertEqual(floor.params('SELECT'), [{P['op']: 9, P['idx']: 1}])
        self.library.queue_floor_action(self.a, 'remove')
        report = self.run_session(floor)
        self.assertEqual(report.results, [(self.a, 'remove', 'ok')])
        self.assertEqual(floor.files, {})
        self.assertIsNone(self.store(self.a))

    def test_a_release_build_refusing_select_drops_the_play(self):
        class Release(RecordingFloor):
            def do_select(self, params):
                raise TransportError(fcs.BAD_PARAMS)
        floor = Release()
        self.library.queue_floor_action(self.a, 'send')
        self.run_session(floor)
        self.library.queue_floor_action(self.a, 'play')
        report = self.run_session(floor)
        self.assertEqual(report.results[0][2], 'unsupported')
        self.assertEqual(self.library.floor_queue(), [])
        self.assertEqual(floor_store_text(self.store(self.a)), 'This Floor firmware cannot play from the store')

    def test_the_launcher_never_sends_a_debug_operation(self):
        floor = RecordingFloor()                                               # (it asserts on any op >= 0x40)
        for identity in (self.a, self.b):
            self.library.queue_floor_action(identity, 'send')
        self.run_session(floor)
        self.library.queue_floor_action(self.a, 'play')
        self.library.queue_floor_action(self.b, 'remove')
        self.run_session(floor)
        self.assertFalse(fcs.DEBUG_OPS & {params[P['op']] for _, params in floor.log})

    def test_the_soft_budget_fits_inside_the_watchdog(self):
        soft = fcs.SESSION_WATCHDOG - fcs.JOIN_GRACE
        self.assertEqual(fcs.SESSION_WATCHDOG, 30.0)
        for tenth in range(0, int((fcs.CONVERT_BUDGET + 1.5) * 10)):
            spent = tenth / 10
            cap = fcs.client_cap(soft - spent)
            if cap is None:
                continue
            first = fcs.CONNECT_MAX + fcs.REQUEST_TIMEOUT + fcs.LOCK_TIMEOUT                    # connect, drain, one request
            last = cap + fcs.SESSION_GRACE + fcs.REQUEST_TIMEOUT + fcs.LOCK_TIMEOUT   # the last request, and the lock after it
            self.assertLessEqual(spent + max(first, last), soft, spent)
        self.assertIsNotNone(fcs.client_cap(soft - 2.0))                        # a couple of conversions still leave time
        self.assertIsNone(fcs.client_cap(5.0))

    def test_a_transport_that_never_returns_cannot_hold_the_launch(self):
        self.library.queue_floor_action(self.a, 'send')
        self.library.queue_floor_action(self.b, 'send')
        before = json.dumps(self.library.entries(), sort_keys=True)
        release = threading.Event()
        calls = []

        class Stuck:
            def request(self, cmd, params):
                release.wait(30)
                raise TransportError(None, 'late')

            def cancel(self):
                calls.append('cancel')

            def close(self):
                calls.append('close')
        with patch.object(fcs, 'JOIN_GRACE', 0.3), patch.object(fcs, 'LOCK_JOIN', 0.3), \
                patch.object(fcs, 'client_cap', lambda left: 5.0):
            started = time.monotonic()
            report = run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=Stuck(),
                                       convert=converter(), watchdog=1.2)
            took = time.monotonic() - started
        self.assertLess(took, 3.0)
        self.assertTrue(report.watchdog)
        self.assertEqual(calls[0], 'cancel')
        release.set()                                                          # the worker wakes up late
        for thread in threading.enumerate():
            if thread.name == 'floor-store-session':
                thread.join(10)
        self.assertEqual(json.dumps(self.library.entries(), sort_keys=True), before)       # nothing written late
        self.assertEqual(len(self.library.floor_queue()), 2)
        self.assertIn('close', calls)                                           # the worker closed its own link

    def test_a_session_never_raises(self):
        class Broken:
            def floor_queue(self):
                raise RuntimeError('catalog')
        self.assertIsNone(run_store_session(FIRMWARE, Broken(), firmware_tools=None, transport=RecordingFloor()))
        self.library.queue_floor_action(self.a, 'send')

        def refuse(*a, **k):
            raise OSError('disk full')
        self.library.record_floor_result = refuse
        report = self.run_session(RecordingFloor())                              # recording fails: swallowed
        self.assertTrue(report.ran)


class LauncherStoreTests(unittest.TestCase):
    """start-hx-edit-nam.pyw: the store session runs on the Floor-work thread (apply_floor_look), after the Floor's firmware
    answer, before the Floor read; whatever it does the launch goes on."""

    def launcher(self):
        launcher = launcher_module()
        self.traces = []
        launcher.trace = self.traces.append
        return launcher

    def test_a_session_that_raises_is_one_trace_line_and_no_failure(self):
        launcher = self.launcher()

        def boom(floor, library, **kw):
            raise RuntimeError('USB exploded')
        self.assertIsNone(launcher.run_launch_store_session(FIRMWARE, library=object(), run=boom))
        self.assertEqual(self.traces[0]['event'], 'floor-store-failed')
        self.assertIn('USB exploded', self.traces[0]['error'])

        class Weird(BaseException):
            pass

        def weird(floor, library, **kw):
            raise Weird("a worker's last word")
        self.assertIsNone(launcher.run_launch_store_session(FIRMWARE, library=object(), run=weird))
        self.assertEqual(self.traces[-1]['event'], 'floor-store-failed')

        def interrupt(floor, library, **kw):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            launcher.run_launch_store_session(FIRMWARE, library=object(), run=interrupt)

    def test_no_store_means_no_session_at_all(self):
        launcher = self.launcher()
        calls = []
        self.assertIsNone(launcher.run_launch_store_session(FloorFirmware(), library=object(),
                                                            run=lambda *a, **k: calls.append(1)))
        self.assertIsNone(launcher.run_launch_store_session(None, library=object(), run=lambda *a, **k: calls.append(1)))
        self.assertEqual((calls, self.traces), ([], []))

    def test_a_session_is_traced_without_names_and_kept(self):
        launcher = self.launcher()
        report = fcs.SessionReport(ran=True, results=[('a' * 64, 'send', 'ok'), ('b' * 64, 'send', 'locked')], listed=[],
                                   seconds=1.234, requests=9)
        self.assertIs(launcher.run_launch_store_session(FIRMWARE, library=object(), run=lambda *a, **k: report), report)
        self.assertIs(launcher.FLOOR_STORE_SESSION, report)
        line = self.traces[0]
        self.assertEqual((line['event'], line['results'], line['listed'], line['watchdog'], line['seconds']),
                         ('floor-store', {'ok': 1, 'locked': 1}, 0, False, 1.2))
        self.assertNotIn('a' * 64, json.dumps(line))

    def look_events(self, closing, handed_over=False, store_report=None):
        """What apply_floor_look (the Floor-work thread's body) does, in order, with everything it calls faked."""
        import floor_send
        launcher = self.launcher()
        events = []
        with patch.object(launcher, 'FLOOR_SEEN', FIRMWARE),                 patch.object(launcher, 'run_launch_store_session', lambda floor, **kw: events.append(('store', floor, kw.get('closing', False))) or store_report),                 patch.object(launcher, 'read_floor', lambda sender, library, cap: events.append(('read', cap))),                 patch.object(floor_send, 'apply_look', lambda *a, **k: events.append(('look',))),                 patch.object(floor_send, 'HANDED_OVER', handed_over),                 patch('nam_library.Library'), patch('floor_memory.FloorMemory'), patch.object(launcher.time, 'sleep'):
            launcher.apply_floor_look(closing=closing)
        return events

    def test_the_store_session_runs_first_at_the_start_and_again_at_the_close(self):
        # one USB link at a time: the capture queue, then main's Floor read and look change (the launch-time order)
        self.assertEqual(self.look_events(closing=False), [('store', FIRMWARE, False), ('read', 6), ('look',)])
        # at the close (HX Edit has let the link go): the queue again, then the look change and the reading
        self.assertEqual(self.look_events(closing=True), [('store', FIRMWARE, True), ('look',), ('read', 20)])

    def test_a_session_cut_off_at_the_close_leaves_the_tools_after_it_for_the_next_start(self):
        # its worker may still hold the link for a moment: the look change and the reading run again at the next start
        cut = fcs.SessionReport(ran=True, watchdog=True, worker_alive=True)
        self.assertEqual(self.look_events(closing=True, store_report=cut), [('store', FIRMWARE, True)])
        self.assertEqual(self.traces[-1]['event'], 'skipped')
        # a worker the close waited for (its lock went out, its link is closed) is no reason to leave the tools
        waited = fcs.SessionReport(ran=True, watchdog=True, worker_alive=False)
        self.assertEqual(self.look_events(closing=True, store_report=waited), [('store', FIRMWARE, True), ('look',), ('read', 20)])
        done = fcs.SessionReport(ran=True)
        self.assertEqual(self.look_events(closing=True, store_report=done), [('store', FIRMWARE, True), ('look',), ('read', 20)])
        # (at the start the order does not depend on it: the tools follow whatever the session did)
        self.assertEqual(self.look_events(closing=False, store_report=cut), [('store', FIRMWARE, False), ('read', 6), ('look',)])

    def test_nothing_touches_the_floor_when_the_send_window_has_the_link(self):
        self.assertEqual(self.look_events(closing=True, handed_over=True), [])      # (the store session included)

    def test_the_close_runs_the_session_with_its_own_watchdog_and_traces_it_as_the_close(self):
        launcher = self.launcher()
        seen = []
        report = fcs.SessionReport(ran=True, results=[('a' * 64, 'send', 'ok')], listed=[], seconds=2.0, requests=7)

        def run(floor, library, **kw):
            seen.append(kw)
            return report
        self.assertIs(launcher.run_launch_store_session(FIRMWARE, library=object(), run=run, closing=True), report)
        self.assertEqual(seen, [{'firmware_tools': launcher.CONVERTER.parent, 'watchdog': fcs.CLOSE_WATCHDOG}])
        self.assertEqual(self.traces[0]['event'], 'floor-store-close')
        launcher.run_launch_store_session(FIRMWARE, library=object(), run=run)           # the start: the default watchdog
        self.assertEqual(seen[-1], {'firmware_tools': launcher.CONVERTER.parent})
        self.assertEqual(self.traces[1]['event'], 'floor-store')
        self.assertLessEqual(fcs.CLOSE_WATCHDOG, fcs.SESSION_WATCHDOG)                   # never longer than the start's

    def test_a_lite_store_start_reads_the_list_with_nothing_queued_and_a_full_only_store_does_not(self):
        from floor_firmware import FloorStore, KIND_FULL, KIND_LITE, KIND_PEDAL
        launcher = self.launcher()
        report = fcs.SessionReport(ran=True, listed=[])
        # (requeue left at its default, True: test_lite_store_robustness.StartSessionRequeueTests)
        for kinds, extra in (((KIND_FULL, KIND_LITE), {'read_anyway': True}),
                             ((KIND_PEDAL,), {'read_anyway': True}),
                             ((KIND_FULL, KIND_PEDAL), {'read_anyway': True}),
                             ((KIND_FULL,), {})):                       # (a store for the Full only: no marker, kinds is the Full alone)
            seen = []
            floor = FloorFirmware(store=FloorStore(fmt=2, n=128, lo=1, hi=128, layout=0x1234ABCD, vmap=0x00C0FFEE5EED,
                                                   put_max=960, kinds=kinds), source='floor')
            launcher.run_launch_store_session(floor, library=object(), run=lambda f, l, **kw: seen.append(kw) or report)
            self.assertEqual(seen, [{'firmware_tools': launcher.CONVERTER.parent, **extra}], kinds)
        seen.clear()                                                    # the close never reads anyway
        floor = FloorFirmware(store=FloorStore(fmt=2, n=128, lo=1, hi=128, layout=0x1234ABCD, vmap=0x00C0FFEE5EED,
                                               put_max=960, kinds=(KIND_FULL, KIND_LITE)), source='floor')
        launcher.run_launch_store_session(floor, library=object(), closing=True, run=lambda f, l, **kw: seen.append(kw) or report)
        self.assertNotIn('read_anyway', seen[0])

    def close_run(self, floor, queue=True, convert=True):
        """apply_floor_look(closing=True) through the real session, with a fake link in place of the USB one: what the
        Floor was sent, what was left queued, and the order of the tools after it."""
        import floor_send
        launcher = self.launcher()
        events, opened = [], []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        identity = add(library, 1)
        if queue:
            library.queue_floor_action(identity, 'send')

        class Link:
            def __init__(self, *a, **k):
                opened.append(1)
                self.cancelled = False

            def request(self, cmd, params):
                events.append(('request', OPS_BY_NUMBER.get(params[P['op']], params[P['op']])))
                return floor.request(cmd, params)

            def cancel(self):
                self.cancelled = True

            def close(self):
                events.append(('link closed',))
        converted = converter()
        with patch.object(launcher, 'FLOOR_SEEN', FIRMWARE), patch.object(fcs, 'PrelaunchTransport', Link), \
                patch.object(fcs, '_default_convert', lambda path, timeout: converted(path)), \
                patch.object(launcher, 'read_floor', lambda sender, lib, cap: events.append(('read', cap))), \
                patch.object(floor_send, 'apply_look', lambda *a, **k: events.append(('look',))), \
                patch.object(floor_send, 'HANDED_OVER', False), patch('nam_library.Library', lambda *a: library), \
                patch('floor_memory.FloorMemory'), patch.object(launcher.time, 'sleep'):
            launcher.apply_floor_look(closing=True)
        return events, opened, library, identity

    def test_at_the_close_the_queue_goes_to_the_floor_then_the_look_and_the_reading(self):
        floor = RecordingFloor()
        events, opened, library, identity = self.close_run(floor)
        names = [e[1] for e in events if e[0] == 'request']
        self.assertEqual(names[:3], ['INFO', 'ARM_WRITES', 'BEGIN'])
        self.assertEqual(names[-3:], ['LIST', 'ARM_WRITES', 'LIST'])                  # confirm, lock, the session's LIST
        self.assertEqual([e for e in events if e[0] != 'request'], [('link closed',), ('look',), ('read', 20)])
        self.assertEqual((floor.gate_log(), floor.armed, floor.commits), ([1, 0], 0, 1))
        self.assertEqual((opened, library.floor_queue()), ([1], []))
        self.assertEqual(self.traces[0]['event'], 'floor-store-close')

    def test_an_empty_queue_opens_no_link_at_the_close(self):
        events, opened, library, identity = self.close_run(RecordingFloor(), queue=False)
        self.assertEqual((opened, events), ([], [('look',), ('read', 20)]))

    def test_a_link_that_will_not_open_keeps_the_rows_sends_no_arm_and_the_tools_still_run(self):
        # (HX Edit still holding the USB interface at the close)
        class Absent(RecordingFloor):
            def request(self, cmd, params):
                self.log.append(('refused', params))
                raise TransportError(None, 'no Floor connected')
        floor = Absent()
        events, opened, library, identity = self.close_run(floor)
        self.assertEqual([p[P['op']] for _, p in floor.log], [0, 1])                 # INFO and the closing LIST: no arm, no BEGIN
        self.assertEqual([q['action'] for q in library.floor_queue()], ['send'])      # kept for the next start
        self.assertEqual(floor_store_text(library.entries()[identity]['floorStore']), fcs.BUSY_MESSAGE)
        self.assertEqual([e for e in events if e[0] != 'request'], [('link closed',), ('look',), ('read', 20)])

    def fake_tools(self, launcher, events, hold=None):
        """The Floor jobs of apply_floor_look, faked: each logs (name, 'enter') and (name, 'exit') around a pause, so a test
        can see whether two runs overlapped on the link."""
        import floor_send

        def job(name):
            def run(*a, **k):
                events.append((name, 'enter'))
                if hold is not None and name == hold[0]:
                    hold[1].wait(10)
                time.sleep(0.05)
                events.append((name, 'exit'))
            return run

        def store(floor, **kw):
            job('close-store' if kw.get('closing') else 'start-store')()
        return (patch.object(launcher, 'FLOOR_SEEN', FIRMWARE), patch.object(launcher, 'run_launch_store_session', store),
                patch.object(launcher, 'read_floor', job('read')), patch.object(floor_send, 'apply_look', job('look')),
                patch.object(floor_send, 'HANDED_OVER', False), patch('nam_library.Library'), patch('floor_memory.FloorMemory'),
                patch.object(launcher, 'time', types.SimpleNamespace(sleep=lambda seconds: None, monotonic=time.monotonic)))

    def test_the_close_work_runs_on_a_thread_of_its_own_never_the_launch_thread(self):
        launcher = self.launcher()
        seen = []
        with patch.object(launcher, 'apply_floor_look', lambda closing=False: seen.append((closing, threading.current_thread()))):
            self.assertTrue(launcher.close_floor_jobs())
        (closing, thread), = seen
        self.assertTrue(closing)
        self.assertIsNot(thread, threading.main_thread())
        self.assertTrue(thread.daemon)
        self.assertEqual(thread.name, 'floor-close-work')
        source = (Path(__file__).resolve().parents[1] / 'src' / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        main = source[source.index('def main():'):]
        self.assertIn('close_floor_jobs()', main)
        self.assertNotIn('apply_floor_look(closing=True)', main)             # (the launch thread only waits for it)

    def test_a_close_run_waits_for_another_floor_job_and_never_interleaves_with_it(self):
        launcher = self.launcher()
        events, release = [], threading.Event()
        patches = self.fake_tools(launcher, events, hold=('start-store', release))
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], \
                patch.object(launcher, 'FLOOR_JOB_WAIT', 5.0):
            start = threading.Thread(target=launcher.apply_floor_look, name='start-work')
            start.start()
            while not events:
                time.sleep(0.01)                              # the start's store session holds the link
            closer = threading.Thread(target=launcher.close_floor_jobs, name='close-caller')
            closer.start()
            time.sleep(0.2)
            self.assertEqual(events, [('start-store', 'enter')])                # the close has not touched the link
            release.set()
            start.join(10)
            closer.join(10)
        self.assertFalse(start.is_alive() or closer.is_alive())
        depth = 0
        for name, what in events:                               # no job starts while another one is in it
            depth += 1 if what == 'enter' else -1
            self.assertIn(depth, (0, 1), events)
        self.assertEqual([n for n, w in events if w == 'enter'],
                         ['start-store', 'read', 'look', 'close-store', 'look', 'read'])

    def test_a_close_run_that_cannot_get_the_link_in_time_opens_no_link_and_leaves_the_queue_for_the_next_start(self):
        # the real chain with a link spy: another Floor job holds FLOOR_JOB, so the close sends nothing and records nothing
        import floor_send
        launcher = self.launcher()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        identity = add(library, 1)
        library.queue_floor_action(identity, 'send')
        opened = []

        class Spy:
            def __init__(self, *a, **k):
                opened.append(1)

            def request(self, cmd, params):
                raise AssertionError('the close talked to the Floor while another job had the link')

            def cancel(self):
                pass

            def close(self):
                pass
        with patch.object(launcher, 'FLOOR_SEEN', FIRMWARE), patch.object(fcs, 'PrelaunchTransport', Spy),                 patch.object(launcher, 'read_floor', lambda *a: opened.append('read')),                 patch.object(floor_send, 'apply_look', lambda *a, **k: opened.append('look')),                 patch.object(floor_send, 'HANDED_OVER', False), patch('nam_library.Library', lambda *a: library),                 patch('floor_memory.FloorMemory'), patch.object(launcher, 'FLOOR_JOB_WAIT', 0.2):
            self.assertTrue(launcher.FLOOR_JOB.acquire(timeout=1))             # (the other Floor job)
            try:
                began = time.monotonic()
                self.assertTrue(launcher.close_floor_jobs())                   # (the work thread gave up; the close returns)
                self.assertLess(time.monotonic() - began, 3.0)
            finally:
                launcher.FLOOR_JOB.release()
        self.assertEqual(opened, [])                                           # no link, no reading, no look
        self.assertEqual(self.traces[-1]['event'], 'skipped')
        self.assertIn('next start', self.traces[-1]['why'])
        self.assertEqual([q['action'] for q in library.floor_queue()], ['send'])      # still queued
        self.assertEqual(floor_store_text(library.entries()[identity]['floorStore']), floor_store_text({'queued': 'send'}))

    def test_a_floor_that_stops_answering_at_the_close_cannot_hold_it_and_the_row_stays_queued(self):
        # the real chain: close_floor_jobs -> thread -> apply_floor_look -> run_launch_store_session -> run_store_session, over a
        # link whose request never returns (the Floor's USB hung); the session's watchdog, then the close, give up in time
        import floor_send
        launcher = self.launcher()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        identity = add(library, 1)
        library.queue_floor_action(identity, 'send')
        release, events = threading.Event(), []
        self.addCleanup(release.set)

        class Hung:
            def __init__(self, *a, **k):
                pass

            def request(self, cmd, params):
                events.append('request')
                release.wait(30)
                raise TransportError(None, 'late')

            def cancel(self):
                events.append('cancel')

            def close(self):
                events.append('close')
        converted = converter()
        with patch.object(launcher, 'FLOOR_SEEN', FIRMWARE), patch.object(fcs, 'PrelaunchTransport', Hung),                 patch.object(fcs, '_default_convert', lambda path, timeout: converted(path)),                 patch.object(fcs, 'CLOSE_WATCHDOG', 1.5), patch.object(fcs, 'JOIN_GRACE', 0.3), patch.object(fcs, 'LOCK_JOIN', 0.3),                 patch.object(fcs, 'client_cap', lambda left: 5.0),                 patch.object(launcher, 'read_floor', lambda *a: events.append('read')),                 patch.object(floor_send, 'apply_look', lambda *a, **k: events.append('look')),                 patch.object(floor_send, 'HANDED_OVER', False), patch('nam_library.Library', lambda *a: library),                 patch('floor_memory.FloorMemory'), patch.object(launcher, 'time', types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic)):
            began = time.monotonic()
            self.assertTrue(launcher.close_floor_jobs(bound=10.0))
            took = time.monotonic() - began
        self.assertLess(took, 5.0)
        self.assertEqual(events[:2], ['request', 'cancel'])                   # it asked, then the watchdog cut the link off
        self.assertNotIn('look', events)                                      # the worker was still running: the tools wait
        self.assertEqual([q['action'] for q in library.floor_queue()], ['send'])      # the row stays queued for the next start
        self.assertEqual(self.traces[0]['event'], 'floor-store-close')
        self.assertTrue(self.traces[0]['watchdog'])
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'floor-store-session':
                thread.join(10)

    def test_the_close_wait_itself_is_bounded(self):
        # (the launcher's own wait: a job that never ends does not hold it. The row staying queued is the test above this one.)
        launcher = self.launcher()
        stuck = threading.Event()
        self.addCleanup(stuck.set)
        with patch.object(launcher, 'apply_floor_look', lambda closing=False: stuck.wait(30)):
            began = time.monotonic()
            self.assertFalse(launcher.close_floor_jobs(bound=0.3))      # not finished in its time: the launcher goes on
            self.assertLess(time.monotonic() - began, 3.0)
        self.assertEqual(self.traces[-1]['event'], 'close-timeout')
        # the bound never cuts the store session short: it covers the waits, the session and its lock, the look and the reading
        self.assertGreaterEqual(launcher.CLOSE_BOUND, launcher.CLICK_WAIT + launcher.FLOOR_JOB_WAIT + 1.5 + fcs.CLOSE_WATCHDOG + fcs.LOCK_JOIN + 60 + 20)

    def test_main_starts_the_floor_work_thread_after_the_ask_and_does_not_run_the_session_itself(self):
        class Stop(Exception):
            pass

        class Frida:
            @staticmethod
            def get_local_device():
                return type('Device', (), {'enumerate_processes': staticmethod(lambda: [])})()

        events = []
        launcher = self.launcher()
        with tempfile.TemporaryDirectory() as folder:
            converter_file = Path(folder, 'nam2ir.py')
            converter_file.write_text('', encoding='utf-8')

            def detect(tools, **kw):
                events.append('detect')
                return FIRMWARE

            def prepare(*a, **kw):
                events.append('prepare_copy')
                raise Stop
            with patch.dict(sys.modules, {'frida': Frida}), patch.object(sys, 'argv', ['x', '--unbound']),                     patch.object(launcher, 'claim_launch', return_value=True),                     patch.object(launcher, 'CONVERTER', converter_file), patch.object(launcher, 'ROOT', Path(folder)),                     patch.object(launcher, 'prepared_workspace', lambda: nullcontext('workspace')),                     patch.object(launcher, 'floor_start_work', lambda: events.append('floor_work')),                     patch.object(launcher, 'run_launch_store_session', lambda *a, **k: events.append('store')),                     patch('floor_firmware.detect', detect), patch('nam_catalog.prepare_copy', prepare):
                with self.assertRaises(Stop):                              # the launch reached prepare_copy
                    launcher.main()
        self.assertEqual(events, ['detect', 'floor_work', 'prepare_copy'])

    def test_the_session_is_called_from_the_floor_work_body_before_the_reading(self):
        source = (Path(__file__).resolve().parents[1] / 'src' / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        source = source.replace('\r\n', '\n')
        body = source[source.index('def apply_floor_look('):source.index('def read_floor(')]
        self.assertIn('run_launch_store_session(FLOOR_SEEN)', body)
        self.assertLess(body.index('run_launch_store_session(FLOOR_SEEN)'), body.index('read_floor(floor_send'))
        main = source[source.index('def main():'):]
        self.assertNotIn('run_launch_store_session', main)                 # (main only starts the thread)
        self.assertLess(main.index('floor_work = floor_start_work()'), main.index('prepare_copy(workspace'))


if __name__ == '__main__':
    unittest.main()
