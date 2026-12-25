"""The Floor's Unbound settings (src/floor_unbound.py): the table the firmware sends, the values in its pack words and the
settings file. tests/fixtures/floor_unbound_tables.json holds the tables of six firmware builds."""
import json
import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

import floor_unbound as unbound  # noqa: E402

TABLES = {name: bytes.fromhex(value) for name, value in
          json.loads((Path(__file__).parent / 'fixtures' / 'floor_unbound_tables.json').read_text(encoding='utf-8')).items()
          if name != 'about'}
BLOCKS, PATHS, FILTER, MODEL_LIST, NAME_ENTRY = 0xCC, 0xCD, 0xCE, 0xCF, 0xD0
INTERFACE, ASKED, PICTURES, FOCUS, NAMES = 0xE4, 0xE5, 0xE6, 0xE7, 0xE8       # (word 62, bits 8 to 13)
VERSION_LOCK = 0xE1                                                          # (word 62, bit 0, in older builds too)


def table(name='SMNLIV'):
    return unbound.read_table(TABLES[name])


def made(entries, pages=(), format=1, base=0x1000):
    """A table of made settings: entries (vid, word, lsb, width, flags, minimum, maximum, default, label, choices)."""
    text, packed = b'', []
    for vid, word, lsb, width, flags, low, high, default, label, choices in entries:
        offset = 0xFFFF if label is None else len(text)
        if label is not None:
            text += b''.join(t.encode() + b'\0' for t in (label,) + tuple(choices))
        packed.append(struct.pack('<HBBBBHHHHBB', vid, word, lsb, width, flags, offset, low, high, default, 0, 0))
    body = b''.join(packed)
    strings = 16 + len(body)
    at = strings + len(text)
    at += -at % 4
    tail = b''
    if pages:
        tail = b''.join(struct.pack('<6H', *(list(vids) + [0x17E] * (6 - len(vids)))) for _, vids in pages)
        offset = at + len(tail) + 4 * len(pages)
        titles = b''
        pointers = []
        for title, _ in pages:
            pointers.append(base + offset + len(titles))
            titles += title.encode() + b'\0'
        tail += struct.pack(f'<{len(pages)}I', *pointers) + titles
    head = struct.pack('<BBBBIIHH', format, len(entries), len(entries), len(pages), 0, base, strings, at)
    return head + body + text + bytes(at - strings - len(text)) + tail


NUMBERS = made([(0xD1, 59, 2, 5, 0x81, 10, 30, 12, 'Metronome\nLevel', ())], pages=[('Unbound: Metronome', [0xD1])])


class TableTests(unittest.TestCase):
    def test_every_build_reads_with_its_pages_and_settings(self):
        meter = table('SPMNV')
        self.assertEqual(meter.pages, (('Unbound: DSP Meter', (BLOCKS, PATHS)),))
        self.assertEqual([s.name for s in meter.shown()], ['DSP Meter Blocks', 'DSP Meter Paths'])
        paths = meter.settings[PATHS]
        self.assertEqual((paths.word, paths.lsb, paths.width, paths.choices, paths.default, paths.legacy),
                         (58, 1, 2, ('Off', 'Meters', 'Numbers'), 1, 122))
        self.assertEqual([title for title, _ in table('SMNIV').pages], ['Unbound: DSP Meter', 'Unbound: IR/NAM Filter'])
        self.assertEqual([s.vid for s in table('SMNIV').shown()], [BLOCKS, PATHS, FILTER])
        self.assertEqual([s.vid for s in table('SMNLIV').shown()], [BLOCKS, PATHS, FILTER, MODEL_LIST, NAME_ENTRY])
        self.assertEqual([s.vid for s in table('SPMNLV').shown()], [BLOCKS, PATHS, MODEL_LIST, NAME_ENTRY])

    def test_a_setting_the_build_does_not_have_is_not_one(self):
        self.assertNotIn(FILTER, table('SPMNV').settings)           # (in the table for its old value only)
        self.assertNotIn(MODEL_LIST, [s.vid for s in table('SMNIV').shown()])

    def test_states_of_the_reply(self):
        self.assertEqual(unbound.from_identity({'fmt': 1}), (None, 'none'))
        self.assertEqual(unbound.from_identity(None), (None, 'none'))
        self.assertEqual(unbound.from_identity({'set': None}), (None, 'bad'))
        found, state = unbound.from_identity({'set': TABLES['SMNIV']})
        self.assertEqual((state, len(found.pages)), ('table', 2))
        self.assertEqual(unbound.from_identity({'set': b'\x02' + TABLES['SMNIV'][1:]}), (None, 'newer'))
        for bad in (b'', TABLES['SMNIV'][:40], b'\x00' * 20, 'text', 7):
            self.assertEqual(unbound.from_identity({'set': bad}), (None, 'bad'), repr(bad))

    def test_every_cut_of_a_table_is_refused_or_read_but_never_raises_otherwise(self):
        blob = TABLES['SMNLIV']
        for n in range(len(blob)):
            try:
                unbound.read_table(blob[:n])
            except unbound.Unreadable:
                pass
        self.assertEqual(unbound.read_table(blob + bytes(7)), unbound.read_table(blob))

    def test_entries_that_do_not_hold_together_are_refused(self):
        good = (0xD1, 58, 0, 2, 0x80, 0, 3, 1, 'A\nB', ('w', 'x', 'y', 'z'))
        unbound.read_table(made([good]))
        for change in ({1: 60}, {2: 26}, {3: 0}, {6: 4}, {7: 4}, {9: ('w',)}):
            entry = tuple(change.get(k, v) for k, v in enumerate(good))
            with self.assertRaises(unbound.Unreadable, msg=str(change)):
                unbound.read_table(made([entry]))

    def test_a_pack_word_may_be_any_of_the_firmwares_and_no_other(self):
        order = (58, 59, 62, 63, 120, 121, 123, 124, 125, 130, 131, 132)
        self.assertEqual(unbound.WORDS, order)
        sender = (Path(__file__).resolve().parent.parent / 'src' / 'floor_settings_live.js').read_text(encoding='utf-8')
        self.assertIn(f'const FLOOR_SETTINGS_WORDS = Object.freeze([{", ".join(map(str, order))}]);', sender)
        entry = lambda vid, word: (vid, word, 0, 1, 0x80, 0, 1, 0, 'A\nB', ('x', 'y'))
        found = unbound.read_table(made([entry(0xD1 + k, word) for k, word in enumerate(order)]))
        self.assertEqual(found.words(), sorted(order))
        for word in (0, 57, 60, 61, 64, 74, 117, 118, 119, 122, 126, 129, 133, 204):
            with self.assertRaises(unbound.Unreadable, msg=str(word)):
                unbound.read_table(made([entry(0xD1, word)]))

    def test_a_number_setting(self):
        level = unbound.read_table(NUMBERS).settings[0xD1]
        self.assertEqual((level.number, level.minimum, level.maximum, level.default, level.choices), (True, 10, 30, 12, ()))
        self.assertEqual(unbound.row(level)['range'], [10, 30])
        self.assertEqual(unbound.text(level, 17), '17')


class ValueTests(unittest.TestCase):
    def test_an_invalid_word_reads_as_every_default(self):
        for word in (None, 0, 0x3FF, 0x50000000, 0xD0000000, -1, True, 1.5):
            for setting in table().shown():
                self.assertEqual(unbound.value(setting, word), setting.default, f'{word!r} {setting.name}')

    def test_every_value_goes_in_and_comes_back_and_leaves_the_others(self):
        settings = table().shown() + [unbound.read_table(NUMBERS).settings[0xD1]]
        for setting in settings:
            for start in (0, 0x50000000, 0x57FFFFFF, 0xFFFFFFFF):
                for new in range(setting.minimum, setting.maximum + 1):
                    word = unbound.insert(setting, start, new)
                    self.assertTrue(unbound.valid(word))
                    self.assertEqual(unbound.value(setting, word), new)
                    base = start if unbound.valid(start) else unbound.EMPTY_WORD
                    self.assertEqual(word & ~(setting.mask << setting.lsb), base & ~(setting.mask << setting.lsb))

    def test_the_default_is_a_field_of_zero(self):
        paths = table().settings[PATHS]
        self.assertEqual(unbound.insert(paths, 0, 1), 0x50000000)
        self.assertEqual(unbound.insert(paths, 0, 2), 0x50000000 | (1 ^ 2) << 1)

    def test_a_field_above_the_range_reads_as_the_default(self):
        paths = table().settings[PATHS]                             # 2 bits, choices 0..2, default 1: field 2 is 3
        self.assertEqual(unbound.value(paths, 0x50000000 | 2 << 1), 1)

    def test_insert_refuses_a_value_outside_the_range(self):
        paths = table().settings[PATHS]
        for new in (-1, 3, True, None, 1.0):
            with self.assertRaises(ValueError):
                unbound.insert(paths, 0, new)

    def test_a_signed_word_is_read_as_its_bits(self):
        paths = table().settings[PATHS]
        word = unbound.insert(paths, 0, 2)
        self.assertEqual(unbound.value(paths, word - (1 << 32)), 2)
        self.assertEqual(unbound.current(paths, {58: word}), 2)
        self.assertIsNone(unbound.current(paths, {59: word}))


class FileTests(unittest.TestCase):
    def values(self, t, **at):
        word = unbound.EMPTY_WORD
        for name, new in at.items():
            word = unbound.insert(t.settings[{'blocks': BLOCKS, 'paths': PATHS, 'filter': FILTER, 'view': MODEL_LIST}[name]],
                                  word, new)
        return {58: word, 59: 0}

    def test_the_file_is_keyed_by_vid_with_names_beside(self):
        t = table()
        found = unbound.export(t, self.values(t, paths=2, filter=0))
        self.assertEqual((found['kind'], found['format']), (unbound.FILE_KIND, 1))
        self.assertEqual(found['settings']['0xCD'],
                         {'value': 2, 'name': 'DSP Meter Paths', 'page': 'Unbound: DSP Meter', 'legacy': 122})
        self.assertEqual(found['settings']['0xCF']['page'], 'Preferences')
        self.assertEqual(sorted(found['settings']), ['0xCC', '0xCD', '0xCE', '0xCF', '0xD0'])
        self.assertEqual(unbound.export(t, {})['settings'], {})      # (no word known: nothing made up)

    def test_a_file_goes_to_a_build_with_fewer_settings(self):
        full, small = table('SMNLIV'), table('SPMNV')
        data = json.dumps(unbound.export(full, self.values(full, paths=2, blocks=0, filter=0, view=0))).encode()
        targets, skipped, _ = unbound.plan(small, unbound.read_file(data))
        self.assertEqual(targets, {BLOCKS: 0, PATHS: 2})
        self.assertEqual(skipped, ['IR/NAM Slot Filter', 'Model List View', 'Name Entry Keyboard'])

    def test_a_file_from_a_build_with_fewer_settings_leaves_the_rest_alone(self):
        small, full = table('SPMNV'), table('SMNLIV')
        data = json.dumps(unbound.export(small, self.values(small, paths=0))).encode()
        targets, skipped, bad = unbound.plan(full, unbound.read_file(data))
        self.assertEqual((sorted(targets), skipped, bad), ([BLOCKS, PATHS], [], []))

    def test_values_out_of_range_and_bad_ones_are_left_out_and_named(self):
        t = table()
        entries = [('0xCD', 9, 'a'), ('0xCC', -4, 'b'), ('0xCE', 'on', 'c'), ('0xCF', True, 'd'), ('0xD0', 0, 'e'),
                   ('nonsense', 1, 'f')]
        targets, skipped, bad = unbound.plan(t, entries + [('0xCC', None, 'g')])
        self.assertEqual(targets, {NAME_ENTRY: 0})
        self.assertEqual((skipped, bad), (['f'], ['a', 'b', 'c', 'd', 'g']))

    def test_a_file_from_an_older_build_leaves_the_interface_and_its_question_alone(self):
        # (word 62: an older build's one setting there is put back in its bit; bits 8 to 13 stay as the Floor has them, so
        # the first start's question is neither answered nor asked again)
        old, new = table('NO-PAGE'), table('SWITCHES')
        self.assertIn(VERSION_LOCK, old.settings)
        data = json.dumps(unbound.export(old, {58: 0x57FFFFFF, 59: unbound.EMPTY_WORD, 62: unbound.EMPTY_WORD | 3})).encode()
        targets, _, _ = unbound.plan(new, unbound.read_file(data))
        self.assertIn(VERSION_LOCK, targets)
        self.assertFalse(targets.keys() & {INTERFACE, ASKED, PICTURES, FOCUS, NAMES})
        ours = 0x3F << 8
        for start in (unbound.EMPTY_WORD, unbound.EMPTY_WORD | ours, unbound.EMPTY_WORD | 0x1500, 0x57FFFFFF):
            word = unbound.insert(new.settings[VERSION_LOCK], start, targets[VERSION_LOCK])
            self.assertEqual(word & ours, start & ours, hex(start))

    def test_the_record_that_the_question_was_answered_is_never_in_a_file_or_put_back(self):
        new = table('SWITCHES')
        asked = new.settings[ASKED]
        self.assertFalse(asked.shown)
        answered = unbound.insert(asked, unbound.EMPTY_WORD, 1)
        found = unbound.export(new, {58: unbound.EMPTY_WORD, 59: unbound.EMPTY_WORD, 62: answered})
        self.assertNotIn(unbound.key(ASKED), found['settings'])
        self.assertIn(unbound.key(INTERFACE), found['settings'])
        self.assertEqual(unbound.plan(new, [(unbound.key(ASKED), 1, 'Interface Asked')]), ({}, ['Interface Asked'], []))
        # (a word the Floor never marked starts at the defaults: not answered)
        self.assertEqual(unbound.value(asked, unbound.insert(new.settings[PICTURES], 0, 0)), 0)

    def test_a_file_that_is_not_one(self):
        good = {'kind': unbound.FILE_KIND, 'format': 1, 'settings': {}}
        self.assertEqual(unbound.read_file(json.dumps(good).encode()), [])
        for data in (b'', b'\xff\xfe', b'[1]', b'{"settings": {}}', b'x' * 70000, b'[' * 60000,
                     json.dumps(dict(good, kind='other')).encode(), json.dumps(dict(good, settings=[])).encode()):
            with self.assertRaises(ValueError, msg=data[:40]):
                unbound.read_file(data)
        with self.assertRaisesRegex(ValueError, 'newer'):
            unbound.read_file(json.dumps(dict(good, format=2)).encode())


class PageTests(unittest.TestCase):
    CATEGORIES = [{'name': 'Preferences', 'ours': False, 'pages': [{'name': '1', 'rows': [{'id': 1}]},
                                                                  {'name': '2', 'rows': [{'id': 2}]}]},
                  {'name': 'Displays', 'ours': False, 'pages': [{'name': '1', 'rows': [{'id': 3}]}]}]

    def test_the_floors_pages_and_titles_and_look_a_on_preferences(self):
        t = table()
        out = unbound.merge(self.CATEGORIES, t, {58: unbound.insert(t.settings[PATHS], 0, 2), 59: 0})
        self.assertEqual([c['name'] for c in out], ['Preferences', 'Displays', 'Unbound'])
        self.assertEqual([r['id'] for r in out[0]['pages'][1]['rows']], [2, 0x100CF, 0x100D0])
        self.assertEqual([(p['name'], [r['name'] for r in p['rows']]) for p in out[2]['pages']],
                         [('Unbound: DSP Meter', ['DSP Meter Blocks', 'DSP Meter Paths']),
                          ('Unbound: IR/NAM Filter', ['IR/NAM Slot Filter'])])
        paths = out[2]['pages'][0]['rows'][1]
        self.assertEqual((paths['value'], paths['default'], paths['changed'], paths['missing']),
                         ('Numbers', 'Meters', True, False))
        self.assertEqual(len(self.CATEGORIES[0]['pages'][1]['rows']), 1)       # (the list's rows are not written into)

    def places(self, out):
        """{row ID: [(category, page), ...]} of the page's rows."""
        found = {}
        for category in out:
            for page in category['pages']:
                for row in page['rows']:
                    found.setdefault(row['id'], []).append((category['name'], page['name']))
        return found

    def test_look_a_is_shown_once_on_the_page_the_floor_has_it(self):
        words = {58: unbound.EMPTY_WORD, 59: unbound.EMPTY_WORD, 62: unbound.EMPTY_WORD}
        for name, place in (('SWITCHES', ('Unbound', 'Unbound: Look A')), ('NO-PAGE', ('Preferences', '2')),
                            ('SMNLIV', ('Preferences', '2'))):
            with self.subTest(name):
                out = unbound.merge(self.CATEGORIES, table(name), words)
                found = self.places(out)
                self.assertEqual([found[0x10000 + v] for v in (MODEL_LIST, NAME_ENTRY)], [[place], [place]])
                self.assertEqual({k for k, v in found.items() if len(v) > 1}, set())
                self.assertEqual(sorted(k - 0x10000 for k in found if k > 0x10000), sorted(s.vid for s in table(name).shown()))
        self.assertEqual([p['name'] for p in unbound.merge(self.CATEGORIES, table('SWITCHES'), words)[2]['pages']][-4:],
                         ['Unbound: Interface (restart to apply)', 'Unbound: Look A', 'Unbound: Pictures', 'Unbound: Model Names'])

    def test_without_the_word_a_row_is_missing(self):
        row = unbound.merge([], table('SPMNV'), {})[0]['pages'][0]['rows'][0]
        self.assertEqual((row['value'], row['missing'], row['changed']), (None, True, False))


class ModelNamesTests(unittest.TestCase):
    def test_the_names_the_setting_says(self):
        new = table('SWITCHES')
        setting = new.settings[NAMES]
        self.assertEqual((setting.name, setting.choices), ('Model Names', ('Default', 'Real')))
        self.assertEqual(unbound.model_names(new, {62: unbound.EMPTY_WORD}), 'helix')
        self.assertEqual(unbound.model_names(new, {62: unbound.insert(setting, unbound.EMPTY_WORD, 1)}), 'real')
        self.assertEqual(unbound.model_names(new, {62: 0}), 'helix')                # (never set: the default)
        self.assertIsNone(unbound.model_names(new, {}))
        self.assertIsNone(unbound.model_names(table('SMNLIV'), {62: unbound.EMPTY_WORD}))
        self.assertIsNone(unbound.model_names(None, {62: unbound.EMPTY_WORD}))

    def test_whether_the_firmware_can_switch_its_names(self):
        def said(table_state, found=None, state='read'):
            return unbound.names_switch(SimpleNamespace(state=state, table_state=table_state, table=found))
        self.assertIs(said('table', table('SWITCHES')), True)
        self.assertIs(said('table', table('SMNLIV')), False)
        self.assertIs(said('none'), False)                      # (it answered, and lists no settings: an older build)
        self.assertIs(said('none', state='no-answer'), False)   # (the settings request failed after that answer)
        for unknown in (said('none', state='not-asked'), said('none', state='not-floor'), said('newer'), said('bad'),
                        unbound.names_switch(None)):
            self.assertIsNone(unknown)


if __name__ == '__main__':
    unittest.main()
