"""No test names a machine path, a home-relative path or a third-party capture, and no test reads a .nam file from
outside the temp folder. The scan covers every text file under tests/; the self-tests show that each spelling is caught."""
import os
from pathlib import Path
import tempfile
import unittest

import local_path_guard as guard

TESTS = Path(__file__).resolve().parent
BS = chr(92)


def spelled(*pieces):
    return ''.join(pieces)


class ScanTests(unittest.TestCase):
    def test_no_test_file_names_a_local_capture_or_a_machine_path(self):
        files = guard.text_files(TESTS)
        self.assertGreater(len(files), 50)
        self.assertTrue(any(not name.endswith('.py') for name in files))      # the probes and fixtures too, not only .py
        found = {name: guard.hits(text) for name, text in files.items()}
        self.assertEqual({name: words for name, words in found.items() if words}, {})

    def test_every_text_file_is_listed_and_a_binary_one_is_not(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'sub').mkdir()
            Path(folder, 'sub', 'probe.cjs').write_text('x', encoding='utf-8')
            Path(folder, 'data.jsonl').write_text('{}', encoding='utf-8')
            Path(folder, 'blob.bin').write_bytes(bytes([0xff, 0xfe, 0x00, 0x80]))
            self.assertEqual(sorted(guard.text_files(folder)), ['data.jsonl', 'sub/probe.cjs'])


class EachSpellingIsCaughtTests(unittest.TestCase):
    """A bite for each form: the escaped path in an ordinary string, lower case, a bare slash form, a home-relative path (four
    ways), the usual download folders and the local capture / folder names."""

    def test_machine_paths(self):
        users = spelled('Us', 'ers')
        for sample in (spelled("p = 'C:", BS, BS, users, BS, BS, "someone", BS, BS, "x.txt'"),        # escaped, as in a normal string
                       spelled("p = r'C:", BS, users, BS, "someone'"),                                    # raw
                       spelled("p = 'c:/", users.lower(), "/someone/x'"),                                 # lower case, slashes
                       spelled("p = 'D:/", users, "/someone'"),                                           # any drive
                       spelled("p = '/", users, "/someone/x'")):                                          # a macOS-style home path
            self.assertTrue(guard.hits(sample), sample)

    def test_home_relative_paths(self):
        for sample in (spelled('Path.', 'home() / "Documents"'),
                       spelled('os.path.', 'expand', 'user("', '~', '/x")'),
                       spelled("p = '", '~', "/captures'"),
                       spelled("p = '%USER", "PROFILE%", BS, "x'"),
                       spelled("os.environ['", "HOME", "']"),
                       spelled('os.getenv("', 'USER', 'PROFILE")'),
                       spelled('os.path.expand', 'vars("%', 'APPDATA', '%")')):
            self.assertTrue(guard.hits(sample), sample)

    def test_download_folders_and_local_captures(self):
        for sample in (spelled("p = Path('/home/x/Down", "loads/amp.nam')"), spelled("p = 'C:", BS, BS, "Down", "loads", BS, BS, "a.nam'"),
                       spelled("Path('A", "2.nam')"), spelled("'a", "2.NAM'"), spelled("work", BS, BS, "downloaded", "_captures"),
                       spelled("nam", "_send/x"), spelled("floor", "Investigation", "/x")):
            self.assertTrue(guard.hits(sample), sample)

    def test_ordinary_test_text_is_not_flagged(self):
        for sample in ("self.assertIn('test_art_packs_downloads_them', name)", "'~35% after a firmware update'",
                       "Path(folder, 'capture.nam').write_bytes(b'x')", "os.environ['LOCALAPPDATA'] = str(LOCAL)",
                       "'a/Plexi.nam', 'b/plexi.nam'", "'https://example.com/file.nam'"):
            self.assertEqual(guard.hits(sample), [], sample)


class NamFilesAreReadFromTempOnlyTests(unittest.TestCase):
    """conftest's autouse guard: reading a .nam from outside the temp folder fails the test at once."""

    def test_a_nam_outside_temp_is_refused_before_it_is_opened(self):
        elsewhere = os.path.join(os.path.abspath(os.sep), 'not-in-temp', 'some-capture.nam')
        for opener in (lambda p: open(p, 'rb'), lambda p: Path(p).read_bytes(), lambda p: Path(p).read_text(), lambda p: Path(p).open()):
            with self.assertRaises(AssertionError) as caught:
                opener(elsewhere)
            self.assertIn('outside the temp folder', str(caught.exception))
        with self.assertRaises(AssertionError):                    # (the extension in capitals too)
            open(elsewhere.upper(), 'rb')

    def test_a_nam_the_test_made_in_temp_is_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'made-here.nam')
            path.write_bytes(b'{}')
            self.assertEqual(path.read_bytes(), b'{}')
            self.assertEqual(open(path, 'rb').read(), b'{}')

    def test_other_files_are_not_affected(self):
        self.assertTrue(Path(__file__).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
