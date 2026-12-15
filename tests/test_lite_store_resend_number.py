"""A re-made version's send keeps its Model number, or does not go.

On a store without the Lite kinds (Pedal-only), the Floor takes no number at BEGIN, so a re-made Pedal would be put at
the lowest free number after its old copy was deleted: presets on the old number silently lose it. The send is refused
there, before anything is deleted, with words saying how to keep it; it goes when the old number is the lowest free one
anyway. On a store with the Lite kinds, an upload that fails after the old copy's DELETE keeps the old number as the
send's target, so the retry goes there, not to the lowest free number. A session that hit its watchdog drops the
pre-click LIST. A fake Floor; temporary folders."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_lite_store as fls  # noqa: E402
from nam_library import Library, store_key  # noqa: E402

from test_floor_store_queue import add  # noqa: E402
from test_lite_store_client import LITE_READY, LiteFloor  # noqa: E402
from test_lite_store_safeguards import floor_with  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402


class Base(unittest.TestCase):
    firmware = LITE_READY

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)
        self.key = store_key(self.a, 'pedal')
        self.floor = LiteFloor()
        self.make(4)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)[0])
        self.session()
        # the old copy at Model 3, numbers 1 and 2 free
        self.floor.files[3] = self.floor.files.pop(1)
        self.library.reconcile_floor_list(self.listed())
        self.assertEqual(self.library.floor_record(self.key)['idx'], 3)

    def make(self, seed):
        path = self.tmp / f'p{seed}.wav'
        path.write_bytes(wav(payload(words=627, seed=seed)))
        self.library.add_version(self.a, 'pedal', path)

    def session(self):
        return fcs.run_store_session(self.firmware, self.library, firmware_tools=None, transport=self.floor)

    def listed(self):
        return fcs.StoreClient(self.floor, self.firmware.store).list().data

    def remake_and_queue(self):
        self.make(5)
        ok, words = fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)
        self.assertTrue(ok, words)


class PedalOnlyResendTests(Base):
    """A Pedal-only store ([1, 3]): a re-send that would change the Model number is refused before the DELETE."""
    firmware = floor_with((1, 3))

    def test_the_fixture_is_a_pedal_only_store(self):
        self.assertFalse(self.firmware.store.lite)
        self.assertIn(3, self.firmware.store.kinds)

    def test_a_resend_that_would_change_the_number_is_refused_and_the_old_copy_stays(self):
        old = dict(self.floor.files[3])
        self.remake_and_queue()
        report = self.session()
        self.assertNotIn('DELETE', self.floor.all_ops())
        self.assertEqual(sorted(self.floor.files), [3])
        self.assertEqual(self.floor.files[3]['cid'], old['cid'])               # the older version still plays on Model 3
        self.assertEqual(dict((k, s) for k, _, s in report.results)[self.key], 'refused')
        record = self.library.floor_record(self.key)
        self.assertEqual((record['idx'], record.get('stale'), record.get('queued')), (3, True, None))
        self.assertIn('Model 3', record['message'])
        self.assertIn('Model 1', record['message'])                            # where it would have gone
        self.assertIn('still plays on Model 3', record['message'])              # (no control named)

    def test_it_goes_when_the_old_number_is_the_lowest_free_one_anyway(self):
        for n in (1, 2):
            self.floor.put(n, bytes([0xE0 + n]) * 16, kind=1, data=b'f' * 64, name=f'Full {n}')
        self.remake_and_queue()
        report = self.session()
        self.assertEqual(dict((k, s) for k, _, s in report.results)[self.key], 'ok')
        self.assertEqual(self.floor.files[3]['cid'], fls.lite_cid(payload(words=627, seed=5)))
        self.assertEqual(self.library.floor_record(self.key)['idx'], 3)


class FailedUploadAfterDeleteTests(Base):
    """A store with the Lite kinds: the upload after the old copy's DELETE fails; the retry goes to the old number."""

    def test_the_retry_goes_to_the_old_number(self):
        self.remake_and_queue()
        self.floor.fail[('COMMIT', 2)] = -68                                   # (the 2nd COMMIT of the Floor's life)
        self.floor.fail[('COMMIT', 3)] = -68
        self.floor.fail[('COMMIT', 4)] = -68
        first = self.session()
        self.assertNotEqual(dict((k, s) for k, _, s in first.results).get(self.key), 'ok')
        self.assertEqual(self.floor.files, {})                                 # the old copy went, the new did not
        record = self.library.floor_record(self.key)
        self.assertEqual(record.get('queued'), 'send')
        self.assertEqual(record.get('keepAt'), 3)
        self.floor.fail.clear()
        self.session()
        self.assertEqual(sorted(self.floor.files), [3], 'the retry went to the lowest free number')
        record = self.library.floor_record(self.key)
        self.assertEqual((record['state'], record['idx'], 'keepAt' in record), ('on-floor', 3, False))

    def test_the_target_survives_a_list_that_no_longer_shows_the_copy(self):
        self.remake_and_queue()
        for n in range(2, 6):
            self.floor.fail[('COMMIT', n)] = -68
        self.session()
        self.library.reconcile_floor_list(self.listed())                       # (a start's LIST: the copy is gone)
        self.assertEqual(self.library.floor_record(self.key).get('keepAt'), 3)
        self.assertEqual(next(i for i in self.library.floor_queue() if i['id'] == self.key).get('keepAt'), 3)


class KeepListWatchdogTests(unittest.TestCase):
    """A session that ran into its watchdog with no results drops the pre-click LIST (none is known)."""

    def test_a_watchdog_report_marks_the_list_stale(self):
        import floor_store_live
        live = floor_store_live.LiveStore(lambda *a: None)
        live.listed, live.listed_at = ['old'], 1.0
        live._keep_list(SimpleNamespace(listed=None, list_status=None, results=[], watchdog=True))
        self.assertEqual(live.listing(), (None, None))
        self.assertTrue(live.list_stale)


if __name__ == '__main__':
    unittest.main()
