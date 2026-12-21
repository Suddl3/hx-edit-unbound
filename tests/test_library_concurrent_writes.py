"""Two Library instances on one catalog folder (the close session's own and a late click thread's) must not lose an update or
tear catalog.json: the lock is shared by folder and every write has its own temporary file."""
import collections
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from nam_library import Library  # noqa: E402

IDS = ['a' * 64, 'b' * 64]


def seeded_folder(test):
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    Path(folder.name, 'catalog.json').write_text(json.dumps({i: {'name': i[:1]} for i in IDS}), encoding='utf-8')
    return Path(folder.name)


class ConcurrentWriteTests(unittest.TestCase):
    ROUNDS = 150

    def test_two_instances_writing_at_once_lose_nothing_and_leave_valid_json(self):
        for run in range(3):
            folder = seeded_folder(self)
            errors = collections.Counter()

            def work(library, identity):
                for n in range(self.ROUNDS):
                    try:
                        library.record_floor_result(identity, 'keep', message=f'm{n}')
                    except Exception as error:                     # (any failure of a write is a failure of this test)
                        errors[type(error).__name__] += 1
            threads = [threading.Thread(target=work, args=(Library(folder), identity)) for identity in IDS]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(120)
            self.assertEqual(dict(errors), {}, run)
            catalog = json.loads(Path(folder, 'catalog.json').read_text(encoding='utf-8'))        # valid JSON, every time
            for identity in IDS:                                                                   # no lost update
                self.assertEqual(catalog[identity]['floorStore']['message'], f'm{self.ROUNDS - 1}', (run, identity[:1]))
            self.assertEqual(sorted(p.name for p in folder.glob('catalog.*.tmp')), [])               # no temporary left behind

    def test_the_lock_is_shared_by_every_instance_on_a_folder_and_only_there(self):
        folder, other = seeded_folder(self), seeded_folder(self)
        self.assertIs(Library(folder).lock, Library(folder).lock)
        self.assertIs(Library(folder).lock, Library(str(folder) + '/').lock)         # (the same folder spelled another way)
        self.assertIsNot(Library(folder).lock, Library(other).lock)

    def test_a_write_has_a_temporary_file_of_its_own(self):
        folder = seeded_folder(self)
        names = []
        library = Library(folder)
        real = Path.replace

        def spy(self, target):
            if self.name.startswith('catalog.') and self.suffix == '.tmp':
                names.append(self.name)
            return real(self, target)
        with patch.object(Path, 'replace', spy):
            for n in range(3):
                library.record_floor_result(IDS[0], 'keep', message=f'm{n}')
        self.assertEqual(len(names), 3)
        self.assertEqual(len(set(names)), 3)


class CloseWaitsForClicksTests(unittest.TestCase):
    """close_floor_jobs joins a Send / Remove click's thread that is still converting before it touches the catalog."""

    def test_an_in_flight_click_finishes_before_the_close_work_starts(self):
        import types
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        launcher.trace = lambda payload: None
        events, release = [], threading.Event()
        self.addCleanup(release.set)

        def click():
            events.append('click-start')
            release.wait(10)
            events.append('click-end')
        thread = threading.Thread(target=click, name='floor-store-queue', daemon=True)
        thread.start()
        while not events:
            time.sleep(0.01)
        threading.Timer(0.3, release.set).start()
        with patch.object(launcher, 'apply_floor_look', lambda closing=False: events.append('close-work')):
            self.assertTrue(launcher.close_floor_jobs())
        self.assertEqual(events, ['click-start', 'click-end', 'close-work'])

    def test_a_click_that_never_ends_is_waited_for_only_within_the_bound(self):
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        traces = []
        launcher.trace = traces.append
        stuck = threading.Event()
        self.addCleanup(stuck.set)
        thread = threading.Thread(target=lambda: stuck.wait(30), name='floor-store-queue', daemon=True)
        thread.start()
        ran = []
        with patch.object(launcher, 'apply_floor_look', lambda closing=False: ran.append(1)):
            began = time.monotonic()
            with patch.object(launcher, 'CLICK_WAIT', 0.3):
                launcher.close_floor_jobs(bound=1.5)
            took = time.monotonic() - began
        self.assertLess(took, 3.0)
        self.assertEqual(ran, [1])                          # the close work still ran (rows already queued go out)
        stuck.set()


if __name__ == '__main__':
    unittest.main()
