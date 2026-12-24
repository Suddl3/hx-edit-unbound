"""One amp, one number, stage 5: the developer-only simulated store behind the real engine of a test copy
(dev_sim_store). On only with the exact words in the environment and in the copy's marker file; never in a package."""
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import dev_sim_store
from dev_sim_store import ENV, MARKER, PHRASE, STATE, asked, open_if_asked
import floor_amps
from floor_capture_store import StoreClient, run_store_session
import floor_firmware
import nam_library
from nam_library import Library

from test_floor_amps import convert, give
from test_floor_capture_store import STORE, FakeFloor
from test_floor_store_queue import add

ROOT = Path(__file__).resolve().parents[1] / 'src'
TESTS = str(Path(__file__).resolve().parent)


class AskedTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name, 'src')
        self.root.mkdir()

    def test_off_unless_both_say_the_exact_words(self):
        env = {ENV: PHRASE, dev_sim_store.TESTS_ENV: TESTS}
        self.assertFalse(asked(self.root, env))                                    # (no marker file)
        Path(self.root, MARKER).write_text(PHRASE + '\n', encoding='utf-8')
        self.assertTrue(asked(self.root, env))
        for words in ('1', 'true', PHRASE.upper(), PHRASE + '!', ''):
            self.assertFalse(asked(self.root, {ENV: words}), words)
        self.assertFalse(asked(self.root, {}))
        Path(self.root, MARKER).write_text('yes', encoding='utf-8')
        self.assertFalse(asked(self.root, env))
        self.assertIsNone(open_if_asked(self.root, env))

    def test_on_it_gives_a_version_floor_and_keeps_the_store(self):
        Path(self.root, MARKER).write_text(PHRASE, encoding='utf-8')
        said = []
        with patch('builtins.print'):
            store = open_if_asked(self.root, {ENV: PHRASE, dev_sim_store.TESTS_ENV: TESTS}, said.append)
        self.assertIsNotNone(store)
        self.assertEqual(said[0]['event'], 'on')
        firmware = store.firmware(None)
        self.assertTrue(floor_firmware.version_store(firmware))
        self.assertEqual(firmware.source, 'dev-sim')
        old = floor_firmware.FloorFirmware(store=STORE, full=True, engine=True, source='floor')
        self.assertEqual(store.firmware(old).store.layout, STORE.layout)
        # the engine sends through it, and the next launch finds what was sent
        raw, meta = convert()('a' * 64, 'original')
        self.assertTrue(StoreClient(store.transport(), firmware.store, time_cap=None).upload_version(raw, meta, 5, 0x1234).ok)
        self.assertTrue(Path(self.root, STATE).is_file())
        with patch('builtins.print'):
            again = open_if_asked(self.root, {ENV: PHRASE, dev_sim_store.TESTS_ENV: TESTS})
        self.assertIn((5, 1), again.floor.region)

    def test_the_real_session_runs_on_it(self):
        Path(self.root, MARKER).write_text(PHRASE, encoding='utf-8')
        with patch('builtins.print'):
            store = open_if_asked(self.root, {ENV: PHRASE, dev_sim_store.TESTS_ENV: TESTS})
        library = Library(Path(self.root, 'lib'))
        a = add(library, 1)
        give(library, a, 'light16', gear='amp')
        floor_amps.queue_send(library, a, 3, ['original', 'light16'])
        with patch.object(nam_library, 'full_capable', lambda path: True):
            report = run_store_session(store.firmware(None), library, firmware_tools=None, transport=store.transport(),
                                       convert_amp=lambda identity, variant: convert()(identity, variant))
        self.assertIsNotNone(report)
        self.assertEqual(sorted(store.floor.region), [(3, 1), (3, 2)])
        self.assertEqual(floor_amps.amp_queue(library), [])


class NeverShippedTests(unittest.TestCase):
    def test_no_build_lists_it(self):
        for build in ('build-windows.py', 'build-macos.py'):
            self.assertNotIn('dev_sim_store', (ROOT / build).read_text(encoding='utf-8'), build)

    def test_the_launcher_only_imports_it_where_a_package_lacks_it(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r'import dev_sim_store', source)), 1)
        body = source[source.index('def dev_sim_store():'):source.index('def run_launch_store_session(')]
        self.assertIn('    try:\n        import dev_sim_store\n    except ImportError:\n        return None', body)
        # (and it is used only when it gave a store: the firmware answer, the start and close sessions, the live sender)
        self.assertEqual(source.count('SIM_STORE is not None'), 3)


if __name__ == '__main__':
    unittest.main()
