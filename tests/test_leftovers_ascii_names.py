"""Captures put on the Floor for good get plain ASCII names, as previews already did (leftovers 2026-12-04, item 7).
HX Edit stores any character outside printable ASCII as "?": "Klon – Bright" was put on the Floor as "Klon ? Bright".
No device or converter required."""
from pathlib import Path
import tempfile
import unittest

from nam_convert import ascii_name, import_name
from nam_library import Library, slot_names


class PermanentNamesTests(unittest.TestCase):
    def test_accents_lose_their_marks_and_the_rest_is_left_out(self):
        self.assertEqual(ascii_name('Bogner Überschall – Crunch'), 'Bogner Uberschall - Crunch')
        self.assertEqual(ascii_name('☃☃'), 'Preview')
        self.assertEqual(ascii_name('☃☃', 'NAM'), 'NAM')

    def test_the_library_names_every_slot_in_ascii(self):
        entries = {
            'a' * 64: {'irName': 'Klon – Bright', 'name': 'Klon – Bright', 'added': '2026-12-01'},
            'b' * 64: {'irName': 'Café Amp', 'name': 'Café Amp', 'added': '2026-12-01'},
            'c' * 64: {'irName': '☃', 'name': '☃', 'added': '2026-12-01'},
        }
        names = slot_names(entries)
        self.assertEqual(names['a' * 64], 'Klon - Bright')
        self.assertEqual(names['b' * 64], 'Cafe Amp')
        self.assertEqual(names['c' * 64], 'NAM')
        for name in names.values():
            self.assertTrue(all(' ' <= ch <= '~' for ch in name), name)

    def test_two_names_that_differ_only_outside_ascii_still_get_their_own_slot_names(self):
        entries = {
            'a' * 64: {'irName': 'Amp ☃', 'name': 'Amp ☃', 'added': '2026-12-01'},
            'b' * 64: {'irName': 'Amp ★', 'name': 'Amp ★', 'added': '2026-12-02'},
        }
        names = slot_names(entries)
        self.assertEqual(sorted(names.values()), ['Amp', 'Amp 2'])

    def test_put_on_the_floor_exports_the_ascii_name(self):
        with tempfile.TemporaryDirectory() as folder:
            capture = Path(folder, 'Klon – Bright.nam')
            capture.write_text('{}', encoding='utf-8')
            library = Library(Path(folder, 'library'))
            identity = library.add(capture)
            exported = library.export(identity, Path(folder, 'export'))
            self.assertEqual(exported.name, 'Klon - Bright.nam')
            # ...and the converted file HX Edit imports keeps that name
            self.assertEqual(import_name(exported), 'Klon - Bright.wav')

    def test_hx_edits_own_import_of_a_nam_file_gets_an_ascii_name(self):
        self.assertEqual(import_name(Path('Klon – Bright [10 layers].nam')), 'Klon - Bright (10 layers).wav')
        self.assertEqual(import_name(Path('☃.nam')), 'NAM.wav')
        # a cabinet IR keeps its own name (not a capture; unchanged)
        self.assertEqual(import_name(Path('Чистый {тон}.HIR')), 'Чистый (тон).HIR')


ILLEGAL = set('<>:"/\\|?*')


class NamesThatBecomeIllegalTests(unittest.TestCase):
    """Review 2026-12-06: the ASCII conversion itself makes characters a file name may not hold (curly double quotes
    become '"', full-width punctuation the plain one), so they are taken out after it, not before."""

    def test_hx_edits_own_import_writes_a_plain_file_name(self):
        self.assertEqual(import_name(Path('5150 “Block Letter”.nam')), '5150 Block Letter.wav')
        self.assertEqual(import_name(Path('A／B.nam')), 'AB.wav')
        self.assertEqual(import_name(Path('．．／x.nam')), '..x.wav')
        self.assertEqual(import_name(Path('Gain： High？ ＊＜＞｜＼.nam')), 'Gain High.wav')
        self.assertEqual(import_name(Path('．．.nam')), 'NAM.wav')

    def test_the_library_names_and_exports_them(self):
        entries = {
            'a' * 64: {'irName': '5150 “Block Letter”', 'name': '5150 “Block Letter”', 'added': '2026-12-01'},
            'b' * 64: {'irName': 'A／B： C？', 'name': 'A／B： C？', 'added': '2026-12-01'},
            'c' * 64: {'irName': '．．／x', 'name': '．．／x', 'added': '2026-12-01'},
        }
        names = slot_names(entries)
        self.assertEqual(names['a' * 64], '5150 Block Letter')
        self.assertEqual(names['b' * 64], 'AB C')
        self.assertEqual(names['c' * 64], '..x')
        for name in names.values():
            self.assertFalse(ILLEGAL & set(name), name)
        with tempfile.TemporaryDirectory() as folder:
            capture = Path(folder, '5150 “Block Letter”.nam')
            capture.write_text('{}', encoding='utf-8')
            library = Library(Path(folder, 'library'))
            identity = library.add(capture)
            exported = library.export(identity, Path(folder, 'export'))
            self.assertEqual(exported.name, '5150 Block Letter.nam')
            self.assertEqual(exported.parent, Path(folder, 'export').resolve())

    def test_names_that_clash_get_plain_names_too(self):
        entries = {
            'a' * 64: {'irName': 'Amp “1”', 'name': 'Amp “1”', 'added': '2026-12-01'},
            'b' * 64: {'irName': 'Amp "1"', 'name': 'Amp ＂1＂', 'added': '2026-12-02'},
        }
        names = slot_names(entries)
        self.assertEqual(sorted(names.values()), ['Amp 1', 'Amp 1 2'])


if __name__ == '__main__':
    unittest.main()
