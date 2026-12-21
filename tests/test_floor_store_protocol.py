"""At the fake-device protocol level: a REPLACE never overwrites another capture,
a remove of a damaged / foreign file does not fail for ever, the write gate's lock survives a close that cuts the worker
off, and no write is started that could not finish in the time left. Fake Floor, fake converter, no device."""
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import floor_capture_store as fcs
from floor_capture_store import P, R, StoreClient, StoreEntry, TransportError, run_store_session
from nam_library import Library, floor_cid

from test_floor_capture_store import Clock, FakeFloor, STORE, capture
from test_floor_store_queue import FIRMWARE, add, converter

OTHER = b'\x42' * 16


def put(floor, idx, cid, state=0):
    floor.files[idx] = dict(cid=cid, name='x', crc=1, data=b'x' * 10, state=state)


def client(floor, **kw):
    return StoreClient(floor, STORE, token=iter(range(1, 100)).__next__, **kw)


class ReplaceChecksTheOccupantTests(unittest.TestCase):
    """The catalog's number comes from an earlier LIST; the firmware replaces whatever is at a number."""

    def test_a_replace_onto_another_capture_writes_nothing(self):
        raw, meta = capture()
        floor = FakeFloor()
        put(floor, 7, OTHER)
        result = client(floor).upload(raw, meta, replace_idx=7)
        self.assertEqual((result.ok, result.status, result.message), (False, 'stale', fcs.STALE_MESSAGE))
        self.assertTrue(result.keep_queued)
        self.assertEqual(floor.files[7]['cid'], OTHER)                         # untouched
        self.assertFalse({'BEGIN', 'PUT', 'COMMIT'} & set(floor.ops()))
        self.assertEqual(floor.gate_log(), [1, 0])                             # armed for the check, locked again

    def test_a_replace_onto_an_empty_number_writes_nothing(self):
        raw, meta = capture()
        floor = FakeFloor()
        result = client(floor).upload(raw, meta, replace_idx=7)
        self.assertEqual(result.status, 'stale')
        self.assertEqual((floor.ops().count('BEGIN'), floor.files), (0, {}))

    def test_a_replace_onto_the_capture_itself_or_a_damaged_or_needs_fix_file_goes_ahead(self):
        raw, meta = capture()
        for state, cid in ((3, meta['cid']), (0, meta['cid']), (4, OTHER), (1, bytes(16)), (1, OTHER)):
            with self.subTest(state=state, cid=cid[:1]):
                floor = FakeFloor()
                put(floor, 7, cid, state)
                result = client(floor).upload(raw, meta, replace_idx=7)
                self.assertEqual((result.ok, result.idx), (True, 7))
                self.assertEqual(floor.files[7]['data'], raw)

    def test_a_foreign_or_healthy_file_of_another_capture_is_never_replaced(self):
        raw, meta = capture()
        for state in (0, 2, 3):
            floor = FakeFloor()
            put(floor, 7, OTHER, state)
            self.assertEqual(client(floor).upload(raw, meta, replace_idx=7).status, 'stale', state)
            self.assertEqual(floor.files[7]['cid'], OTHER)


class SessionRefreshTests(unittest.TestCase):
    """I1 through the launcher's session: the row says why, the catalog is brought in line, the next session sends it fresh."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)

    def run_session(self, floor):
        return run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=floor, convert=converter())

    def store(self):
        return self.library.entries()[self.a].get('floorStore')

    def test_a_stale_number_is_refreshed_and_the_capture_goes_again_as_a_new_one(self):
        self.library.reconcile_floor_list([StoreEntry(idx=8, cid=floor_cid(self.a), crc=7, state='needs-resend')])
        floor = FakeFloor()
        put(floor, 8, OTHER)                                   # something else took number 8 since the catalog was made
        report = self.run_session(floor)
        self.assertEqual([r[2] for r in report.results], ['stale'])
        self.assertEqual(floor.files[8]['cid'], OTHER)                          # nobody's capture lost
        self.assertEqual(floor.commits, 0)
        store = self.store()                                                    # catalog refreshed: no number, still queued
        self.assertEqual((store['state'], store['queued'], store.get('idx'), store['message']),
                         ('pending', 'send', None, fcs.STALE_MESSAGE))
        report = self.run_session(floor)                                        # next time: a plain send, to a free number
        self.assertEqual([r[2] for r in report.results], ['ok'])
        self.assertEqual((floor.files[8]['cid'], floor.commits), (OTHER, 1))
        self.assertEqual(self.store()['idx'], 1)

    def test_a_capture_that_moved_is_found_by_the_refresh(self):
        self.library.reconcile_floor_list([StoreEntry(idx=8, cid=floor_cid(self.a), crc=7, state='needs-resend')])
        floor = FakeFloor()
        put(floor, 8, OTHER)
        put(floor, 12, floor_cid(self.a), state=3)             # the capture itself is at 12 now (needs a re-send)
        self.assertEqual([r[2] for r in self.run_session(floor).results], ['stale'])
        self.assertEqual((self.store()['idx'], self.store()['queued']), (12, 'send'))
        self.assertEqual([r[2] for r in self.run_session(floor).results], ['ok'])
        self.assertEqual((floor.files[12]['crc'] != 1, floor.files[8]['cid']), (True, OTHER))


class RemoveOfADamagedFileTests(unittest.TestCase):
    """The firmware clears a damaged file only by number with the damaged flag, and any other file only by its own id."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)
        self.cid = floor_cid(self.a)

    def run_remove(self, floor, listed):
        self.library.reconcile_floor_list(listed) if listed else self.library.record_floor_result(
            self.a, 'done', state='damaged', idx=9)
        self.library.queue_floor_action(self.a, 'remove')
        return run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=floor, convert=converter())

    def store(self):
        return self.library.entries()[self.a].get('floorStore')

    def test_a_needs_fix_or_foreign_file_is_removed_by_its_id(self):
        for state, code in (('needs-fix', 4), ('foreign', 2)):
            with self.subTest(state=state):
                self.library = Library(Path(tempfile.mkdtemp(), 'lib'))
                self.a = add(self.library, 1)
                self.cid = floor_cid(self.a)
                floor = FakeFloor()
                put(floor, 9, self.cid, code)
                report = self.run_remove(floor, [StoreEntry(idx=9, cid=self.cid, state=state)])
                self.assertEqual([r[2] for r in report.results], ['ok'])
                self.assertEqual(floor.files, {})
                self.assertIsNone(self.store())
                (params,) = floor.params('DELETE')
                self.assertEqual((params[P['idx']], params[P['cid']], P['flag'] in params), (9, self.cid, False))

    def test_a_damaged_file_without_an_id_is_cleared_by_number_with_the_flag(self):
        floor = FakeFloor()
        put(floor, 9, bytes(16), 1)
        report = self.run_remove(floor, None)
        self.assertEqual([r[2] for r in report.results], ['ok'])
        self.assertEqual(floor.files, {})
        (params,) = floor.params('DELETE')
        self.assertEqual((params[P['idx']], params[P['flag']], P['cid'] in params), (9, 1, False))

    def test_a_number_that_now_holds_another_capture_is_not_touched(self):
        floor = FakeFloor()
        put(floor, 9, OTHER)                                   # (the catalog still thinks number 9 is this one, damaged)
        report = self.run_remove(floor, None)
        self.assertEqual([r[2] for r in report.results], ['absent'])           # nothing of ours there: nothing to do
        self.assertEqual(floor.files[9]['cid'], OTHER)
        self.assertEqual(floor.params('DELETE'), [])
        self.assertIsNone(self.store())

    def test_a_remove_the_floor_will_not_do_is_given_up_with_its_words_not_retried_for_ever(self):
        floor = FakeFloor(fail={('DELETE', 1): fcs.BAD_PARAMS, ('DELETE', 2): fcs.BAD_PARAMS})
        put(floor, 9, self.cid, 1)
        report = self.run_remove(floor, [StoreEntry(idx=9, cid=self.cid, state='damaged')])
        self.assertEqual([r[2] for r in report.results], ['failed'])
        self.assertEqual(self.library.floor_queue(), [])                        # not queued again
        self.assertEqual(self.store()['message'], fcs.REMOVE_REFUSED_MESSAGE)
        self.assertNotIn('Upload', fcs.REMOVE_REFUSED_MESSAGE)

    def test_another_failure_is_kept_with_remove_words_not_upload_words(self):
        floor = FakeFloor(fail={('DELETE', 1): fcs.WRITE_FAILED})
        put(floor, 9, self.cid, 0)
        report = self.run_remove(floor, [StoreEntry(idx=9, cid=self.cid, state='ok')])
        self.assertEqual([r[2] for r in report.results], ['failed'])
        self.assertEqual([q['action'] for q in self.library.floor_queue()], ['remove'])
        self.assertEqual(self.store()['message'], fcs.REMOVE_FAILED_MESSAGE)

    def test_the_firmware_faithful_fake_refuses_what_the_firmware_refuses(self):
        floor = FakeFloor(armed=1)
        put(floor, 9, OTHER, 0)
        put(floor, 10, bytes(16), 1)
        for params, code in (({P['idx']: 9, P['flag']: 1}, fcs.BAD_PARAMS),                 # the flag: damaged files only
                             ({P['idx']: 10, P['cid']: bytes(16)}, fcs.BAD_PARAMS),         # a damaged file: by flag only
                             ({P['idx']: 9, P['cid']: self.cid}, fcs.BAD_INDEX)):           # not the capture listed there
            floor.armed = 1
            with self.assertRaises(TransportError) as caught:
                floor.do_delete(params) if floor.armed else None
            self.assertEqual(caught.exception.code, code)


class LockSurvivesTheCloseTests(unittest.TestCase):
    """The watchdog cuts the worker off in the middle of a write; the lock still goes out before the session returns."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)

    def test_the_watchdog_during_a_request_in_flight_still_sends_the_lock_before_returning(self):
        library = self.library
        library.queue_floor_action(self.a, 'send')
        library.queue_floor_action(self.b, 'send')
        floor = FakeFloor()
        cancelled = threading.Event()
        order = []

        class Slow:
            """A transport whose third PUT takes a while to time out (the in-flight request of a cut-off worker)."""
            def request(self, cmd, params):
                if cancelled.is_set():
                    raise TransportError(None, 'cancelled')
                if floor.counts.get('PUT', 0) == 2 and params[P['op']] == fcs.OP['PUT']:
                    time.sleep(0.8)
                    raise TransportError(None, 'timed out')
                return floor.request(cmd, params)

            def final(self, cmd, params, timeout=None):
                order.append('lock')
                return floor.request(cmd, params)

            def cancel(self):
                cancelled.set()

            def close(self):
                order.append('close')
        with patch.object(fcs, 'JOIN_GRACE', 0.1), patch.object(fcs, 'LOCK_JOIN', 5.0), \
                patch.object(fcs, 'client_cap', lambda left: 20.0):
            report = run_store_session(FIRMWARE, library, firmware_tools=None, transport=Slow(), convert=converter(),
                                       watchdog=0.6)
        self.assertTrue(report.watchdog)
        self.assertFalse(report.worker_alive)                       # waited for: not left running
        self.assertEqual(order, ['lock', 'close'])                  # the lock went out, then the worker closed its link
        self.assertEqual((floor.armed, floor.gate_log()), (0, [1, 0]))
        self.assertEqual(len(library.floor_queue()), 2)             # nothing written to the catalog by the cut-off worker

    def test_a_worker_that_never_returns_is_reported_as_still_running(self):
        self.library.queue_floor_action(self.a, 'send')
        release = threading.Event()

        class Stuck:
            def request(self, cmd, params):
                release.wait(30)
                raise TransportError(None, 'late')

            def cancel(self):
                pass

            def close(self):
                pass
        with patch.object(fcs, 'JOIN_GRACE', 0.1), patch.object(fcs, 'LOCK_JOIN', 0.2), \
                patch.object(fcs, 'client_cap', lambda left: 5.0):
            report = run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=Stuck(), convert=converter(),
                                       watchdog=0.5)
        self.assertEqual((report.watchdog, report.worker_alive), (True, True))
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'floor-store-session':
                thread.join(10)

    def test_the_join_covers_a_request_in_flight_a_fresh_stream_and_the_lock(self):
        self.assertGreaterEqual(fcs.LOCK_JOIN, fcs.REQUEST_TIMEOUT + fcs.CONNECT_MAX + fcs.LOCK_TIMEOUT)


class NoWriteThatCannotFinishTests(unittest.TestCase):
    """Start no write when the time left (to the hard stop) is under what one healthy write needs, with its lock."""

    def test_an_upload_is_not_started_late(self):
        raw, meta = capture()
        clock = Clock()
        floor = FakeFloor()
        c = client(floor, time_cap=10.0, hard_grace=5.0, clock=clock)
        clock.now += 15.0 - fcs.UPLOAD_WORST - 0.5               # still enough left
        self.assertTrue(c.upload(raw, meta).ok)
        floor2 = FakeFloor()
        clock2 = Clock()
        c = client(floor2, time_cap=10.0, hard_grace=5.0, clock=clock2)
        clock2.now += 15.0 - fcs.UPLOAD_WORST + 0.5              # not enough: nothing is sent at all, not even the gate
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status), (False, 'time-cap'))
        self.assertEqual(floor2.log, [])

    def test_a_remove_is_not_started_late_either(self):
        clock = Clock()
        floor = FakeFloor()
        put(floor, 5, OTHER)
        c = client(floor, time_cap=10.0, hard_grace=5.0, clock=clock)
        clock.now += 15.0 - fcs.DELETE_WORST + 0.5
        result = c.delete(OTHER)
        self.assertEqual((result.ok, result.status), (False, 'time-cap'))
        self.assertEqual((floor.log, len(floor.files)), ([], 1))

    def test_what_is_started_finishes_with_its_lock_even_past_the_cap(self):
        raw, meta = capture()
        clock = Clock()
        floor = FakeFloor()
        c = client(floor, time_cap=10.0, hard_grace=5.0, clock=clock)
        original = floor.request

        def slow(cmd, params):
            if floor.params('PUT') and params[P['op']] == fcs.OP['PUT']:
                clock.now += 20.0                                 # the clock runs past even the hard stop
            return original(cmd, params)
        floor.request = slow
        result = c.upload(raw, meta)
        self.assertEqual(result.status, 'time-cap')
        self.assertEqual((floor.armed, floor.gate_log()), (0, [1, 0]))


if __name__ == '__main__':
    unittest.main()
