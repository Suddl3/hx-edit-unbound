"""A Full is stored on the Floor under the same name as a Lite: the library's name of the capture, never the one inside the
.nam (its author may have left it as "wet")."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import floor_amps
import floor_capture_store as fcs
import floor_lite_store
from nam_library import Library

NAME = 'Fender Vibroverb 64 - Fender Vibroverb+Clone+808'


class FullNameTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        data = json.dumps({'version': '0.7.0', 'metadata': {'name': 'wet'}, 'architecture': 'WaveNet', 'config': {},
                           'weights': [0.0]}).encode()
        self.identity = self.library.add_data(data, 'capture.nam', name=NAME, gear='amp')
        if not isinstance(self.identity, str):                     # (the entry, where add_data gives that)
            self.identity = next(iter(self.library._read()))
        made = patch.object(fcs, '_default_convert', lambda path, timeout: (b'raw', {'cid': b'c' * 16, 'name': 'wet'}))
        made.start()
        self.addCleanup(made.stop)

    def sent(self):
        return floor_amps.default_convert(self.library, self.identity, 'full')[1]

    def test_the_librarys_name_goes_to_the_floor(self):
        self.assertEqual(self.sent(), {'cid': b'c' * 16, 'name': NAME})

    def test_it_is_the_name_a_lite_gets(self):
        with patch.object(floor_lite_store, 'payload_from_file', lambda *a, **k: b''), \
                patch.object(floor_lite_store, 'source_path', lambda *a: Path('x.nam')), \
                patch.object(floor_lite_store, 'store_file', lambda payload, variant, name: (b'', {'name': floor_lite_store.store_name(name)})):
            lite = floor_amps.default_convert(self.library, self.identity, 'light16')[1]
        self.assertEqual(self.sent()['name'], lite['name'])

    def test_a_new_name_is_the_one_sent_next(self):
        self.library.update(self.identity, name='Vibroverb')
        self.assertEqual(self.sent()['name'], 'Vibroverb')

    def test_without_a_name_it_is_the_files(self):
        raw = fcs.library_named(type('L', (), {'_read': lambda self: {}})(), 'x', Path('My Amp.nam'), (b'', {'name': 'wet'}))
        self.assertEqual(raw[1]['name'], 'My Amp')


if __name__ == '__main__':
    unittest.main()
