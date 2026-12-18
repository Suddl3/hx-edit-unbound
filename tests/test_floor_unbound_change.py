"""The Floor's Unbound settings changed, backed up and restored (floor_settings_change.py, floor_unbound_files.py), with
the stand-in Floor of test_floor_settings_change.py. No Floor, no USB."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_firmware  # noqa: E402
import floor_settings  # noqa: E402
import floor_settings_change as fsc  # noqa: E402
import floor_unbound as unbound  # noqa: E402
import workbench  # noqa: E402
from floor_unbound_files import Files  # noqa: E402
from test_floor_settings_change import (LISTING, OWN_MARKER, WHEN, FakeFloor, changes, reading, rows_of,  # noqa: E402
                                        stock_values, writes)
from test_floor_unbound import BLOCKS, FILTER, MODEL_LIST, NAME_ENTRY, PATHS, TABLES  # noqa: E402

BLOCKS_ROW, PATHS_ROW, FILTER_ROW = (unbound.ROW_BASE + v for v in (BLOCKS, PATHS, FILTER))


def table(name='SMNLIV'):
    return unbound.read_table(TABLES[name])


def word(name='SMNLIV', **at):
    out = unbound.EMPTY_WORD
    for key, value in at.items():
        out = unbound.insert(table(name).settings[{'blocks': BLOCKS, 'paths': PATHS, 'filter': FILTER}[key]], out, value)
    return out


def with_table(floor, name='SMNLIV', values=None):
    made = reading(values if values is not None else dict(floor.values), ('meter', 'irfilter'))
    made.table, made.table_state = table(name), 'table'
    return made


def setup(floor_word=None, name='SMNLIV', values=None, **behaviour):
    """(the stand-in Floor, the changes for it): the launch read `values`; the Floor's words are floor_word."""
    stock = stock_values(k57=OWN_MARKER, k58=word(name, paths=2) if floor_word is None else floor_word, k59=0)
    floor = FakeFloor(values if values is not None else stock, **behaviour)
    made = fsc.Changes(with_table(floor, name, stock if floor_word is None else dict(floor.values)), floor,
                       listing=LISTING, run=lambda work: work(), sleep=lambda s: None)
    made.note({'type': 'floorSettingsLive', 'event': 'ready'})
    return floor, made


def page(made):
    return rows_of(floor_settings.page_view(made_reading(made), listing=LISTING, change=made))


def made_reading(made):
    out = reading(made.values)
    out.table, out.table_state = made.table, 'table'
    return out


class PageViewTests(unittest.TestCase):
    def test_the_builds_settings_replace_the_lists_rows_for_ours(self):
        floor, made = setup()
        rows = page(made)
        self.assertNotIn(61, rows)                  # (the old places: the marker still says the build has them)
        self.assertNotIn(74, rows)
        self.assertNotIn(122, rows)
        self.assertEqual((rows[PATHS_ROW]['value'], rows[PATHS_ROW]['choices'], rows[PATHS_ROW]['at']),
                         ('Numbers', [[0, 'Off'], [1, 'Meters'], [2, 'Numbers']], 2))

    def test_a_build_that_does_not_say_keeps_the_lists_rows(self):
        view = floor_settings.page_view(reading(stock_values(k57=OWN_MARKER), ('meter', 'irfilter')), listing=LISTING)
        self.assertEqual(view['unbound'], 'old')
        self.assertIn(61, rows_of(view))

    def test_without_the_switch_no_row_has_a_control(self):
        floor, _ = setup()
        view = floor_settings.page_view(with_table(floor), listing=LISTING)
        self.assertNotIn('choices', rows_of(view)[PATHS_ROW])


class ChangeTests(unittest.TestCase):
    def test_one_field_is_read_written_into_the_fresh_word_and_read_again(self):
        floor, made = setup()
        # (the Floor's knob turned another field of the same word since the page was read)
        floor.values[58] = word(paths=2, blocks=0)
        self.assertTrue(made.ask({'id': PATHS_ROW, 'to': 0, 'from': 2}))
        self.assertEqual([(c, s) for c, s, _ in floor.sent], [(fsc.READ, 58), (fsc.WRITE, 58), (fsc.READ, 58)])
        self.assertEqual(floor.values[58], word(paths=0, blocks=0))
        rows = page(made)
        self.assertEqual((rows[PATHS_ROW]['value'], rows[BLOCKS_ROW]['value']), ('Off', 'On'))
        self.assertEqual(rows[PATHS_ROW]['said'], {'state': fsc.CHANGED, 'was': 2})

    def test_nothing_is_sent_when_the_field_changed_on_the_floor(self):
        floor, made = setup()
        floor.values[58] = word(paths=0)
        made.ask({'id': PATHS_ROW, 'to': 1, 'from': 2})
        self.assertEqual(writes(floor), [])
        self.assertEqual(made.said[PATHS_ROW], {'state': fsc.FLOOR_CHANGED})
        self.assertEqual(page(made)[PATHS_ROW]['value'], 'Off')

    def test_an_invalid_word_is_written_from_all_defaults(self):
        floor, made = setup(floor_word=0)
        made.ask({'id': PATHS_ROW, 'to': 2, 'from': 1})
        self.assertEqual(floor.values[58], word(paths=2))

    def test_a_word_that_is_not_a_number_sends_nothing(self):
        floor, made = setup(read_as=lambda value: None)
        made.ask({'id': PATHS_ROW, 'to': 0, 'from': 2})
        self.assertEqual(writes(floor), [])
        self.assertEqual(made.said[PATHS_ROW]['state'], fsc.NOT_SENT)

    def test_a_write_that_may_have_gone_locks_the_row(self):
        floor, made = setup(after_write={'lost': True, 'why': 'no-answer'})
        made.ask({'id': PATHS_ROW, 'to': 0, 'from': 2})
        self.assertIn(PATHS_ROW, made.locked)
        self.assertFalse(made.ask({'id': PATHS_ROW, 'to': 1, 'from': 2}))

    def test_values_outside_the_choices_are_refused_on_this_pc(self):
        floor, made = setup()
        for bad in (3, -1, True, '0'):
            self.assertFalse(made.ask({'id': PATHS_ROW, 'to': bad, 'from': 2}), repr(bad))
        self.assertFalse(made.ask({'id': unbound.ROW_BASE + 0x99, 'to': 0, 'from': 0}))
        self.assertEqual(floor.calls, [])

    def test_only_the_pack_words_are_ever_written(self):
        floor, made = setup()
        for row_id, was, to in ((PATHS_ROW, 2, 0), (BLOCKS_ROW, 1, 0), (FILTER_ROW, 1, 0),
                                (unbound.ROW_BASE + NAME_ENTRY, 1, 0)):
            made.ask({'id': row_id, 'to': to, 'from': was})
        self.assertEqual({sid for _, sid, _ in floor.sent}, {58})


class RestoreTests(unittest.TestCase):
    def test_one_write_a_word_keeps_what_the_file_does_not_name(self):
        floor, made = setup(floor_word=word(paths=2, filter=0))
        results = []
        self.assertTrue(made.restore({PATHS: 0, BLOCKS: 0, MODEL_LIST: 1}, results.append))
        self.assertEqual(len(writes(floor)), 1)
        self.assertEqual(floor.values[58], word(paths=0, blocks=0, filter=0))
        self.assertEqual(results, [{'changed': 2, 'same': 1, 'failed': 0, 'notTried': 0, 'why': None}])

    def test_nothing_is_written_when_the_floor_already_has_it(self):
        floor, made = setup()
        results = []
        made.restore({PATHS: 2, BLOCKS: 1}, results.append)
        self.assertEqual(writes(floor), [])
        self.assertEqual(results[0]['same'], 2)

    def test_a_write_not_known_stops_the_restore(self):
        floor, made = setup(after_write={'lost': True, 'why': 'no-answer'})
        results = []
        made.restore({PATHS: 0}, results.append)
        self.assertEqual((results[0]['failed'], results[0]['why']), (1, 'unknown'))
        self.assertIn(PATHS_ROW, made.locked)

    def test_a_kept_value_is_a_failure(self):
        floor, made = setup(keep=True)
        results = []
        made.restore({PATHS: 0}, results.append)
        self.assertEqual((results[0]['failed'], results[0]['why']), (1, 'kept'))


class FilesTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'mine.json'

    def test_back_up_reads_the_floor_again_and_restores_on_another_build(self):
        floor, made = setup()
        floor.values[58] = word(paths=0, filter=0)              # (turned on the Floor since the start)
        lines = []
        files = Files(with_table(floor, values=stock_values(k58=word(paths=2), k59=0)), made, trace=lines.append)
        files.save(self.path)
        self.assertEqual((files.notice['state'], files.notice['count'], files.notice['readAt']), ('saved', 5, None))
        saved = json.loads(self.path.read_text(encoding='utf-8'))['settings']
        self.assertEqual((saved['0xCD']['value'], saved['0xCE']['value']), (0, 0))
        self.assertNotIn('value', json.dumps(lines))            # (trace.log: never a value)

        other, on_other = setup(name='SPMNV')
        files = Files(with_table(other, 'SPMNV'), on_other)
        files.load(self.path)
        self.assertEqual((files.notice['state'], files.notice['changed'], files.notice['same']), ('done', 1, 1))
        self.assertEqual(sorted(files.notice['skipped']), ['IR/NAM Slot Filter', 'Model List View', 'Name Entry Keyboard'])
        self.assertEqual(other.values[58], word('SPMNV', paths=0))

    def test_without_the_switch_a_backup_is_made_from_the_start_and_nothing_is_put_back(self):
        floor, _ = setup()
        files = Files(with_table(floor), None)
        files.save(self.path)
        self.assertEqual((files.notice['state'], files.notice['readAt']), ('saved', WHEN.strftime('%H:%M')))
        files.load(self.path)
        self.assertEqual((files.notice['state'], files.notice['why']), ('failed', 'off'))
        self.assertFalse(files.restoring)
        self.assertEqual(floor.calls, [])

    def test_bad_files_say_why_and_send_nothing(self):
        floor, made = setup()
        files = Files(with_table(floor), made)
        self.path.write_text('{"kind": "x"}', encoding='utf-8')
        files.load(self.path)
        self.assertEqual((files.notice['why'], files.notice['words']), ('file', 'it is not a settings file'))
        files.load(Path(self.folder.name) / 'gone.json')
        self.assertEqual(files.notice['why'], 'read')
        self.assertEqual(floor.calls, [])


class ChoiceTests(unittest.TestCase):
    def test_the_chosen_file_is_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'a.json')
            self.assertEqual(workbench.checked_settings_chosen({'kind': 'settingsSave', 'paths': [str(path)]}),
                             ('settingsSave', path))
            self.assertIsNone(workbench.checked_settings_chosen({'kind': 'settingsOpen', 'paths': [str(path)]}))
            path.write_text('{}')
            self.assertIsNotNone(workbench.checked_settings_chosen({'kind': 'settingsOpen', 'paths': [str(path)]}))
            for bad in ({'kind': 'nam', 'paths': [str(path)]}, {'kind': 'settingsOpen', 'paths': []},
                        {'kind': 'settingsOpen', 'paths': ['a.json']}, {'kind': 'settingsSave', 'paths': [str(path) + '.exe']},
                        None):
                self.assertIsNone(workbench.checked_settings_chosen(bad), repr(bad))


class IdentifyTests(unittest.TestCase):
    def test_the_tables_bytes_are_not_read_as_text(self):
        reply = {b'fmt': 1, b'blocks': [[380, 3600]], b'feat': [b'meter'], b'set': TABLES['SPMNV']}
        said = floor_firmware._identity(reply)
        self.assertEqual(said['set'], TABLES['SPMNV'])
        self.assertEqual(said['feat'], ['meter'])
        self.assertIsNone(floor_firmware._identity({b'set': None})['set'])
        self.assertNotIn('set', floor_firmware._identity({b'fmt': 1}))

    def test_the_reading_takes_the_table(self):
        got = floor_settings.Reading()
        got.table, got.table_state = unbound.from_identity(floor_firmware._identity({b'set': TABLES['SMNIV']}))
        self.assertEqual((got.table_state, len(got.table.pages)), ('table', 2))


if __name__ == '__main__':
    unittest.main()
