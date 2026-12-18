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
import floor_settings_keep  # noqa: E402
import floor_unbound as unbound  # noqa: E402
import workbench  # noqa: E402
from floor_unbound_files import Files  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / 'src'
from test_floor_settings_change import (LISTING, OWN_MARKER, WHEN, FakeFloor, changes, reading, rows_of,  # noqa: E402
                                        stock_values, writes)
from test_floor_unbound import BLOCKS, FILTER, MODEL_LIST, NAME_ENTRY, PATHS, TABLES, made as made_table  # noqa: E402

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


def busy_writes(floor, turned, times=1):
    """The Floor's exports with the first `times` writes refused for busy, and `turned` put on the Floor at each."""
    left = [times]

    def call(name, *args):
        if name == 'floor_setting_request' and args[0] == fsc.WRITE and left[0]:
            left[0] -= 1
            floor.values.update(turned)
            return {'refused': 'busy', 'why': 'hx-edit'}
        return floor(name, *args)
    return call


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

    def test_no_table_and_no_rows_of_our_own_is_not_called_old(self):
        # (a build without settings sends no "set" either, so nothing says it is older)
        view = floor_settings.page_view(reading(stock_values()), listing=LISTING)
        self.assertEqual(view['unbound'], 'none')

    def test_a_table_this_editor_cannot_read_shows_no_old_rows(self):
        # (an old backup put the old marker back; the build keeps its settings in the pack words)
        for state in ('bad', 'newer'):
            found = reading(stock_values(k57=OWN_MARKER), ('meter', 'irfilter'))
            found.table_state = state
            view = floor_settings.page_view(found, listing=LISTING)
            self.assertEqual(view['unbound'], state)
            self.assertFalse({61, 74, 122, 118, 119} & set(rows_of(view)))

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

    def test_a_busy_write_is_made_again_from_a_new_read(self):
        floor, made = setup()
        made.exports = busy_writes(floor, {58: word(paths=2, blocks=0)})        # (a knob turned while HX Edit was busy)
        made.ask({'id': PATHS_ROW, 'to': 0, 'from': 2})
        self.assertEqual(len(writes(floor)), 1)
        self.assertEqual(floor.values[58], word(paths=0, blocks=0))
        self.assertEqual(made.said[PATHS_ROW]['state'], fsc.CHANGED)

    def test_a_busy_write_stops_when_its_own_setting_was_turned_meanwhile(self):
        floor, made = setup()
        made.exports = busy_writes(floor, {58: word(paths=1)})
        made.ask({'id': PATHS_ROW, 'to': 0, 'from': 2})
        self.assertEqual(writes(floor), [])
        self.assertEqual(made.said[PATHS_ROW], {'state': fsc.FLOOR_CHANGED})

    def test_a_write_that_stays_busy_ends_not_sent(self):
        floor, made = setup()
        made.idle_wait = 0.05
        made.exports = busy_writes(floor, {}, times=10 ** 9)
        made.ask({'id': PATHS_ROW, 'to': 0, 'from': 2})
        self.assertEqual(writes(floor), [])
        self.assertEqual(made.said[PATHS_ROW], {'state': fsc.NOT_SENT, 'why': 'busy'})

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


class LaterWordTests(unittest.TestCase):
    def test_a_setting_in_a_later_word_is_changed_and_read_again_for_a_backup(self):
        stock = stock_values(k58=0, k62=0x50000000)
        floor = FakeFloor(stock)
        launch = reading(dict(stock))
        launch.table_state = 'table'
        launch.table = unbound.read_table(made_table([(0xD1, 62, 0, 1, 0x80, 0, 1, 0, 'A\nB', ('x', 'y'))],
                                                     pages=[('Unbound: Later', [0xD1])]))
        made = fsc.Changes(launch, floor, listing=LISTING, run=lambda work: work(), sleep=lambda s: None)
        made.note({'type': 'floorSettingsLive', 'event': 'ready'})
        self.assertTrue(made.read_words())
        self.assertEqual({sid for _, sid, _ in floor.sent}, {62})           # (only the words the build uses)
        made.ask({'id': unbound.ROW_BASE + 0xD1, 'to': 1, 'from': 0})
        self.assertEqual(floor.values[62], 0x50000001)
        self.assertEqual([sid for c, sid, _ in floor.sent if c == fsc.WRITE], [62])


class RestoreTests(unittest.TestCase):
    def test_one_write_a_word_keeps_what_the_file_does_not_name(self):
        floor, made = setup(floor_word=word(paths=2, filter=0))
        results = []
        self.assertTrue(made.restore({PATHS: 0, BLOCKS: 0, MODEL_LIST: 1}, results.append))
        self.assertEqual(len(writes(floor)), 1)
        self.assertEqual(floor.values[58], word(paths=0, blocks=0, filter=0))
        self.assertEqual(results, [{'changed': 2, 'same': 1, 'failed': 0, 'notTried': 0, 'why': None}])

    def test_a_busy_write_is_made_again_from_a_new_read(self):
        floor, made = setup()
        made.exports = busy_writes(floor, {58: word(paths=0, filter=0)})
        results = []
        made.restore({PATHS: 0, BLOCKS: 0}, results.append)
        self.assertEqual(floor.values[58], word(paths=0, blocks=0, filter=0))
        self.assertEqual(results, [{'changed': 1, 'same': 1, 'failed': 0, 'notTried': 0, 'why': None}])

    def test_a_write_that_stays_busy_stops_the_restore(self):
        floor, made = setup()
        made.idle_wait = 0.05
        made.exports = busy_writes(floor, {}, times=10 ** 9)
        results = []
        made.restore({PATHS: 0, BLOCKS: 1}, results.append)
        self.assertEqual(writes(floor), [])
        self.assertEqual(results, [{'changed': 0, 'same': 1, 'failed': 0, 'notTried': 1, 'why': 'busy'}])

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
        self.assertEqual((files.notice['state'], files.notice['count'], files.notice['file']), ('confirm', 2, 'mine.json'))
        self.assertEqual(other.calls, [])                       # (nothing before the answer)
        self.assertTrue(files.answer({'do': 'restore', 'seq': files.notice['seq']}))
        self.assertEqual((files.notice['state'], files.notice['changed'], files.notice['same']), ('done', 1, 1))
        self.assertEqual(sorted(files.notice['skipped']), ['IR/NAM Slot Filter', 'Model List View', 'Name Entry Keyboard'])
        self.assertEqual(other.values[58], word('SPMNV', paths=0))

    def asked(self, entries):
        floor, made = setup()
        files = Files(with_table(floor), made)
        self.path.write_text(json.dumps({'kind': unbound.FILE_KIND, 'format': 1, 'settings': entries}), encoding='utf-8')
        files.load(self.path)
        return floor, files

    def test_only_the_answer_to_the_question_on_the_page_restores(self):
        floor, files = self.asked({'0xCD': {'value': 0}})
        seq = files.notice['seq']
        for other in (None, 'restore', {'do': 'putBack', 'ids': [1], 'at': 'x'}, {'do': 'leave', 'at': 'x'}):
            self.assertFalse(files.answer(other))               # (the put-back question's answers are not for this)
        self.assertTrue(files.answer({'do': 'restore', 'seq': seq - 1}))
        self.assertTrue(files.answer({'do': 'restore'}))
        self.assertEqual((files.notice['state'], floor.calls), ('confirm', []))
        self.assertTrue(files.answer({'do': 'cancel', 'seq': seq}))
        self.assertTrue(files.answer({'do': 'restore', 'seq': seq}))
        self.assertEqual((files.notice['state'], floor.calls), ('cancelled', []))

    def test_entries_without_a_usable_value_are_left_and_named(self):
        floor, files = self.asked({'0xCD': {'value': 0}, '0xCC': {'name': 'DSP Meter Blocks'}, '0xCE': {'value': 9}})
        self.assertEqual((files.notice['count'], files.notice['bad']), (1, ['DSP Meter Blocks', '0xCE']))
        files.answer({'do': 'restore', 'seq': files.notice['seq']})
        self.assertEqual(floor.values[58], word(paths=0))
        self.assertEqual((files.notice['changed'], files.notice['bad']), (1, ['DSP Meter Blocks', '0xCE']))
        floor, files = self.asked({'0xCE': {'value': 'on'}})
        self.assertEqual((files.notice['state'], files.notice['bad'], floor.calls), ('nothing', ['0xCE'], []))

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


class KeptCopyTests(unittest.TestCase):
    def test_an_older_builds_copy_lists_none_of_its_own_rows_on_a_build_with_a_table(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, floor_settings_keep.NAME)
            old = reading(stock_values(k57=OWN_MARKER, k27=1, k26=False, k61=0, k74=1, k122=2), ('meter', 'irfilter'))
            self.assertEqual(floor_settings_keep.Keep(old, path, listing=LISTING).at_start(), 'first')
            # (the install: the stock rows back at their defaults, the marker still there, the build now sends a table)
            floor = FakeFloor(stock_values(k57=OWN_MARKER, k58=0, k59=0))
            new = with_table(floor)
            keep = floor_settings_keep.Keep(new, path, listing=LISTING)
            self.assertEqual(keep.at_start(), 'reset')
            made = fsc.Changes(new, floor, listing=LISTING, run=lambda work: work(), sleep=lambda s: None)
            made.note({'type': 'floorSettingsLive', 'event': 'ready'})
            keep.attach(made)
            made.ask({'id': PATHS_ROW, 'to': 2, 'from': 1})
            listed = [row['id'] for rows in keep.view()['groups'].values() for row in rows]
            self.assertEqual(sorted(listed), [26, 27])


class WiringTests(unittest.TestCase):
    def test_the_buttons_reach_the_panes_dialog_and_the_chosen_file_the_launcher(self):
        read = lambda name: (ROOT / name).read_text(encoding='utf-8')
        self.assertIn("settingsBox.onFile = kind => ask('choose', {kind});", read('workbench.html'))
        helper = read('focus_view.cs')
        self.assertIn('kind == "settingsSave"', helper)
        self.assertIn('kind == "settingsOpen"', helper)
        launcher = read('start-hx-edit-nam.pyw')
        self.assertIn('floor_unbound_files.Files(', launcher)
        chosen = launcher.index("if name == 'chosen':")     # (before the library's own choices: no library is needed)
        self.assertLess(launcher.index('found = checked_settings_chosen(value)', chosen),
                        launcher.index('if library is None:', chosen))
        self.assertIn('unbound_files.save if kind == \'settingsSave\' else unbound_files.load', launcher)
        back = launcher.index("if name == 'floorSettingsBack':")
        self.assertLess(launcher.index('unbound_files.answer(value)', back), launcher.index('FLOOR_SETTINGS_KEEP.message(value)', back))
        for name in ('floor_unbound.py', 'floor_unbound_files.py'):
            self.assertIn(f"'{name}'", read('build-windows.py'))


class PageWordsTests(unittest.TestCase):
    """floor_settings.js with the Unbound settings, drawn into the stand-in document the other page tests use."""

    def run_js(self, data, expression):
        import test_workbench_floor_send as packs_tests
        from test_workbench_floor_send import run_js_source
        if not packs_tests.NODE:
            self.skipTest('node is not installed')
        source = packs_tests.PacksTests.DOC + (ROOT / 'floor_settings.js').read_text(encoding='utf-8') + f"""
const S = window.FloorSettings, D = {json.dumps(data)};
const all = (n, f) => [...(f(n) ? [n] : []), ...(n.children || []).flatMap(c => all(c, f))];
const text = n => n.hidden ? '' : [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const made = () => {{ const asked = [], files = [], p = S.Page(c => asked.push(c)); p.onFile = k => files.push(k); p.set(D); p.arrange('columns'); return {{p, asked, files}}; }};
const button = (n, words) => all(n, x => x.tag === 'button' && x.textContent === words)[0];
"""
        return run_js_source(source, expression)

    def test_the_floors_page_titles_and_the_two_buttons(self):
        floor, made = setup()
        data = floor_settings.page_view(made_reading(made), listing=LISTING, change=made)
        data['files'] = {'restore': True, 'notice': None}
        got = self.run_js(data, """(() => { const {p, files} = made(); button(p.el, 'Back up Unbound…').onclick();
            button(p.el, 'Restore Unbound…').onclick();
            return [all(p.el, x => x.tag === 'h5').map(x => x.textContent), files,
                    S.columnsView(S.settingsView(D, false)).flat().find(g => g.ours).subs.map(s => [s.heading, s.rows.map(r => r.name)])]; })()""")
        self.assertEqual(got[0], ['DSP Meter', 'IR/NAM Filter'])
        self.assertEqual(got[1], ['settingsSave', 'settingsOpen'])
        self.assertEqual(got[2], [['DSP Meter', ['DSP Meter Blocks', 'DSP Meter Paths']], ['IR/NAM Filter', ['IR/NAM Slot Filter']]])
        data['files']['restore'] = False
        self.assertEqual(self.run_js(data, "(() => { const {p} = made(); return [!!button(p.el, 'Back up Unbound…'), !!button(p.el, 'Restore Unbound…')]; })()"),
                         [True, False])

    def test_without_a_table_the_page_says_why_and_has_no_buttons(self):
        old = floor_settings.page_view(reading(stock_values(k57=OWN_MARKER), ('meter', 'irfilter')), listing=LISTING)
        none = floor_settings.page_view(reading(stock_values()), listing=LISTING)
        for data, words in ((old, 'Older firmware: update it to see them all.'),
                            (none, 'This firmware lists no Unbound settings.'),
                            (dict(none, unbound='bad'), 'The Floor’s list of Unbound settings could not be read.')):
            got = self.run_js(data, """(() => { const {p} = made(); return [text(p.el), !!button(p.el, 'Back up Unbound…'),
                S.settingsView(D, true).sections.map(s => s.name)]; })()""")
            self.assertIn(words, got[0])
            self.assertFalse(got[1])
            self.assertNotIn('Unbound', got[2])             # (Changed only: a reason is not a changed setting)

    def test_a_number_is_a_box_with_its_range(self):
        data = {'state': 'read', 'readAt': '09:00', 'unbound': 'table', 'changing': False, 'categories': [
            {'name': 'Unbound', 'ours': True, 'pages': [{'name': 'Unbound: Metronome', 'rows': [
                {'id': 65745, 'name': 'Metronome Level', 'value': '12', 'default': '12', 'changed': False, 'unknown': False,
                 'missing': False, 'ours': True, 'range': [10, 30], 'at': 12}]}]}]}
        got = self.run_js(data, """(() => { const {p, asked} = made();
            const box = () => all(p.el, x => x.tag === 'input')[0];
            const out = [box().value, box().disabled];
            for (const bad of ['31', '9', '1.5', '', 'x', '12']) { box().value = bad; box().onchange(); out.push(box().value); }
            box().value = '30'; box().onchange(); return [out, asked]; })()""")
        self.assertEqual(got[0], ['12', False] + ['12'] * 6)
        self.assertEqual(got[1], [{'id': 65745, 'to': 30, 'from': 12}])
        data['categories'][0]['pages'][0]['rows'][0]['limits'] = [10, 30]
        self.assertIn('Metronome Level 10 to 30', self.run_js(data, 'text(made().p.el)'))

    def test_a_restore_asks_first(self):
        floor, made = setup()
        data = floor_settings.page_view(made_reading(made), listing=LISTING, change=made)
        data['files'] = {'restore': True, 'notice': {'seq': 3, 'doing': 'restore', 'state': 'confirm', 'count': 2,
                                                     'file': 'mine.json', 'skipped': [], 'bad': ['Metronome Level']}}
        got = self.run_js(data, """['Restore', 'Cancel'].map(words => { const sent = [], p = S.Page(() => {}, a => sent.push(a));
            p.set(D); p.arrange('columns'); const shown = text(p.el); button(p.el, words).onclick();
            return [shown, sent, text(p.el).includes('on the Floor?')]; })""")
        for (shown, sent, still), do in zip(got, ('restore', 'cancel')):
            self.assertIn('Put 2 Unbound settings from mine.json on the Floor? Left as they are (the file has no usable '
                          'value): Metronome Level.', shown)
            self.assertEqual((sent, still), ([{'do': do, 'seq': 3}], False))

    def test_what_a_backup_and_a_restore_did(self):
        notices = [{'doing': 'save', 'state': 'saved', 'count': 5, 'file': 'mine.json', 'readAt': None},
                   {'doing': 'restore', 'state': 'done', 'changed': 2, 'same': 1, 'failed': 1, 'notTried': 0, 'why': 'kept',
                    'skipped': ['Model List View']},
                   {'doing': 'restore', 'state': 'failed', 'why': 'off'},
                   {'doing': 'restore', 'state': 'failed', 'why': 'file', 'words': 'it is not a settings file'}]
        got = self.run_js(notices, 'D.map(S.filesWords)')
        self.assertEqual(got[0], 'Backed up 5 Unbound settings to mine.json.')
        self.assertEqual(got[1], 'Restored: 2 changed, 1 already set, 1 not changed. Not on this firmware: Model List View.')
        self.assertEqual(got[2], 'Restoring is turned off (floorSettingsChange in settings.json).')
        self.assertEqual(got[3], 'The file was not restored: it is not a settings file.')


if __name__ == '__main__':
    unittest.main()
