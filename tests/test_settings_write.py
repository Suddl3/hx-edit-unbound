"""settings.json is changed one save at a time and never left half-written (review 2026-12-06, finding 6): the pages'
handlers save from more than one thread, and load_settings reads a file it cannot parse as {}, so a lost or torn write
could drop every other setting. No HX Edit or device."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

import nam_catalog


class SettingsWriteTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name, 'HX Edit NAM', 'settings.json')
        patcher = mock.patch.object(nam_catalog, 'SETTINGS', self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        # (conftest stands in a mock for load_settings that hands every caller one shared {}: read the real file here)
        reader = mock.patch.object(nam_catalog, 'load_settings', self.read)
        reader.start()
        self.addCleanup(reader.stop)
        self.addCleanup(self.folder.cleanup)

    def read(self):
        try:
            return json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}

    def test_saves_from_many_threads_keep_every_key(self):
        nam_catalog.save_setting('layout', 'stage')
        start = threading.Barrier(8)

        def save(n):
            start.wait()
            for i in range(25):
                nam_catalog.save_setting(f'key{n}', i)

        threads = [threading.Thread(target=save, args=(n,)) for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        settings = json.loads(self.path.read_text(encoding='utf-8'))
        self.assertEqual(settings, {'layout': 'stage', **{f'key{n}': 24 for n in range(8)}})
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ['settings.json'])   # no temporary file left

    def test_two_saves_at_once_do_not_lose_each_others_key(self):
        # Slow reads make the two saves overlap: without the lock the second write was made from a read taken before
        # the first one landed, and dropped its key.
        read = self.read
        start = threading.Barrier(2)

        def slow_read():
            settings = read()
            time.sleep(0.1)
            return settings

        def save(key):
            start.wait()
            nam_catalog.save_setting(key, True)

        with mock.patch.object(nam_catalog, 'load_settings', slow_read):
            threads = [threading.Thread(target=save, args=(key,)) for key in ('pins', 'layout')]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(read(), {'pins': True, 'layout': True})

    def test_a_write_that_fails_leaves_the_old_file_whole(self):
        nam_catalog.save_setting('layout', 'stage')
        before = self.path.read_bytes()
        with mock.patch.object(nam_catalog.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                nam_catalog.save_setting('pins', [1, 2])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ['settings.json'])   # the temporary one gone

    def test_the_gear_choice_goes_through_the_same_write(self):
        nam_catalog.save_setting('layout', 'stage')
        self.assertTrue(nam_catalog.save_gear_choice('helix-3d'))
        settings = nam_catalog.load_settings()
        self.assertEqual(settings['layout'], 'stage')
        self.assertEqual(settings[nam_catalog.GEAR_CHOICE_KEY], 'helix-3d')


if __name__ == '__main__':
    unittest.main()
