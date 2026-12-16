"""Putting the Floor's settings back after a firmware install (floor_settings_keep.py, docs/FLOOR-SETTINGS.md "Putting
settings back after a firmware install"). The kept copy in a temporary folder, the changes' sender a stand-in Floor
(test_floor_settings_change.FakeFloor). No Floor, no USB, no HX Edit, never the real LOCALAPPDATA. The values are the
list's stock defaults with a few made-up changes, never anyone's own settings."""
from datetime import datetime
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import floor_settings
import floor_settings_change as fsc
import floor_settings_keep as fsk
from floor_settings_keep import Keep
from test_floor_settings_change import FakeFloor, LISTING, OWN_MARKER, ROWS, changes, reading, stock_values

ROOT = Path(__file__).resolve().parents[1] / 'src'
LATER = datetime(2026, 12, 17, 8, 30)
ALLOWED_TRACE = {'type', 'event', 'ticked', 'asked', 'floor', 'ids', 'ends', 'stopped', 'closed', 'ms', 'why', 'error'}


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='floor-keep-'))
        self.path = self.folder / fsk.NAME
        self.lines = []

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def keep(self, values, feat=(), floor=None, start=True):
        """A launch: this start's reading, the kept copy compared with it, and (floor) the changes' sender attached."""
        found = reading(values, feat)
        made = Keep(found, self.path, listing=LISTING, trace=self.lines.append, now=lambda: LATER)
        if start:
            self.event = made.at_start()
        if floor is not None:
            made.attach(changes(floor, values, feat=feat))
        return made

    def saved(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def keep_lines(self):
        return [line for line in self.lines if line.get('type') == 'floorSettingsKeep']

    def assert_no_values_traced(self):
        for line in self.lines:
            if line.get('type') == 'floorSettingsKeep':
                self.assertLessEqual(set(line), ALLOWED_TRACE, line)
            for key, value in line.items():
                if key in ('ids',):
                    self.assertTrue(all(isinstance(i, int) for i in value))
                elif key == 'ends':
                    self.assertTrue(all(isinstance(n, int) for n in value.values()))


def ids_of(groups):
    return {name: [line['id'] for line in lines] for name, lines in groups.items()}


# a player's own settings, made up: Auto Impedance (ok), Preset Numbering (ok, on / off), Tap Tempo Pitch (ok),
# Guitar In Pad (ask, on / off), Mic In Gain (ask), Sample Rate (later), Phantom (no), Global BPM (a float),
# Volume Knob Controls (a range not known)
OWN = dict(i127=0, i27=True, i65=True, i31=True, i32=3, i7=3, i8=True, i15=96.0, i156=3)


class TableTests(Folder):
    """The design's table: each kind of row in its group."""

    def test_each_kind_of_row_lands_in_its_group(self):
        self.keep(stock_values(**OWN))
        self.assertEqual(self.event, 'first')
        made = self.keep(stock_values())
        self.assertEqual(self.event, 'reset')
        groups = made.view()['groups']
        self.assertEqual(ids_of(groups), {'ticked': [65, 27, 127], 'asked': [31, 32], 'floor': [8, 156, 7, 15]})
        floor = {line['id']: line['because'] for line in groups['floor']}
        self.assertEqual(floor, {8: 'no', 156: 'range', 7: 'later', 15: 'float'})
        auto = next(line for line in groups['ticked'] if line['id'] == 127)
        self.assertEqual((auto['now'], auto['was'], auto['ours']), ('First Enabled', 'First Block', False))
        gain = next(line for line in groups['asked'] if line['id'] == 32)
        self.assertEqual((gain['now'], gain['was']), ('0 dB', '15 dB'))
        self.assertEqual(next(line for line in groups['floor'] if line['id'] == 15)['was'], '96 BPM')
        # the reason stays in the list as data; the page has its own words for it
        self.assertEqual(ROWS[31]['why'], 'changes the input level')
        self.assertNotIn('why', auto)

    def test_ask_values_outside_the_range_or_of_another_type_go_to_the_floor(self):
        self.keep(stock_values(i127=0, i27=True, i32=40, i31=1))      # (40: outside 0 to 18; 31 an on / off as a number)
        made = self.keep(stock_values())
        groups = made.view()['groups']
        self.assertEqual(ids_of(groups)['asked'], [])
        self.assertEqual({line['id']: line['because'] for line in groups['floor']}, {31: 'value', 32: 'value'})

    def test_the_view_has_the_time_of_the_copy(self):
        self.keep(stock_values(**OWN))
        made = self.keep(stock_values())
        view = made.view()
        self.assertEqual((view['state'], view['open'], view['copyAt']), ('asking', True, '2026-12-16T09:05:00'))
        self.assertNotIn('results', view)


class ResetRuleTests(Folder):
    """Noticing a reset: the settings the kept copy had changed are all at their defaults again."""

    def first(self, **changed):
        self.keep(stock_values(**changed))
        self.assertEqual(self.event, 'first')

    def test_one_changed_setting_counts_only_when_every_stock_setting_is_at_its_default(self):
        self.first(i127=0)
        self.keep(stock_values())
        self.assertEqual(self.event, 'reset')
        self.assertTrue(self.saved()['question'])

    def test_one_changed_setting_put_to_its_default_by_hand_with_another_changed_is_not_a_reset(self):
        self.first(i127=0)
        made = self.keep(stock_values(i65=True))                        # (127 back by hand, Tap Tempo Pitch changed)
        self.assertEqual(self.event, 'kept')
        self.assertIsNone(made.view())
        self.assertNotIn('question', self.saved())
        self.assertEqual(self.saved()['values']['65'], True)

    def test_all_changed_ones_reset(self):
        self.first(i127=0, i27=True, i32=3)
        self.keep(stock_values())
        self.assertEqual(self.event, 'reset')

    def test_all_changed_ones_reset_even_with_another_changed_since(self):
        self.first(i127=0, i27=True)
        self.keep(stock_values(i65=True))
        self.assertEqual(self.event, 'reset')

    def test_some_reset_is_not_a_reset(self):
        self.first(i127=0, i27=True, i32=3)
        self.keep(stock_values(i27=True, i32=3))            # (one of three back: the player's own doing)
        self.assertEqual(self.event, 'kept')
        self.assertEqual(self.saved()['values']['127'], 1)              # (the reading is the player's own now)

    def test_one_turned_by_hand_since_the_install_does_not_hide_the_reset(self):
        self.first(i27=True, i32=3, i65=True)
        made = self.keep(stock_values(i32=6))                             # (two of three back, one turned since)
        self.assertEqual(self.event, 'reset')
        self.assertEqual(self.saved()['values']['32'], 3)                # (the copy is not written over)
        self.assertEqual(ids_of(made.view()['groups'])['asked'], [32])
        Path(self.path).unlink()
        self.first(i27=True, i32=3, i65=True)
        self.keep(stock_values(i32=3, i65=True))                          # (one of three: the player's own)
        self.assertEqual(self.event, 'kept')

    def test_auto_impedance_does_not_decide(self):
        self.first(i127=0, i27=True)
        self.keep(stock_values(i127=0))                                   # (an install may leave it at 0)
        self.assertEqual(self.event, 'reset')
        Path(self.path).unlink()
        self.first(i27=True)
        self.keep(stock_values(i127=0))                                   # (one changed, the rest at their defaults)
        self.assertEqual(self.event, 'reset')

    def test_changed_on_the_floor_by_hand(self):
        self.first(i127=0, i27=True, i32=3)
        self.keep(stock_values(i27=True, i32=6))                         # (127 turned back on the Floor, the rest still theirs)
        self.assertEqual(self.event, 'kept')
        self.assertEqual(self.saved()['values']['32'], 6)

    def test_the_same_build_reinstalled(self):
        # stock settings reset, ours kept by the firmware: a reset, and our own ones are not listed (they are the same)
        values = dict(i57=OWN_MARKER, i61=0, i122=2)
        self.first(i127=0, i27=True, **values)
        made = self.keep(stock_values(**values), feat=['meter', 'irfilter'])
        self.assertEqual(self.event, 'reset')
        self.assertEqual(ids_of(made.view()['groups'])['ticked'], [27, 127])

    def test_our_own_settings_never_count(self):
        self.first(i57=OWN_MARKER, i61=0, i122=2)                         # (only ours changed: nothing stock)
        self.keep(stock_values(i57=OWN_MARKER))
        self.assertEqual(self.event, 'kept')
        # ...but a differing one of ours is listed when the build has it, and so did the build the copy was kept from
        self.first_again = None
        self.path.unlink()
        self.keep(stock_values(i127=0, i27=True, i57=OWN_MARKER, i122=2), feat=['meter'])
        self.assertEqual(self.event, 'first')
        made = self.keep(stock_values(i57=OWN_MARKER), feat=['meter'])
        self.assertEqual(self.event, 'reset')
        groups = made.view()['groups']
        self.assertEqual(ids_of(groups)['ticked'], [27, 127, 122])
        self.assertTrue(next(line for line in groups['ticked'] if line['id'] == 122)['ours'])
        # and not when the build lacks it (no marker after a stock install: nothing says it has 122)
        made = self.keep(stock_values(), feat=[])
        self.assertEqual(ids_of(made.view()['groups'])['ticked'], [27, 127])

    def test_an_own_setting_the_old_build_did_not_have_is_not_listed(self):
        # (seen on a Floor 2026-12-16: an install from a build without the IR/NAM Slot Filter to one with it ticked
        # "IR/NAM Slot Filter: On -> Off", the old build's raw 0 for a setting it did not have)
        old = floor_settings.MAGIC << 20 | 1 << 7 | 1 << 12              # (a build that declares 74 and 122, not 61)
        self.keep(stock_values(i127=0, i27=True, i57=old, i61=0, i122=2), feat=['meter'])
        self.assertEqual(self.event, 'first')
        self.assertEqual(self.saved()['own'], [74, 122])
        made = self.keep(stock_values(i57=OWN_MARKER), feat=['meter', 'irfilter'])
        self.assertEqual(self.event, 'reset')
        self.assertEqual(self.saved()['own'], [74, 122])                  # (the question keeps the old build's record)
        groups = made.view()['groups']
        self.assertEqual(ids_of(groups), {'ticked': [27, 127, 122], 'asked': [], 'floor': []})   # (122: both builds)
        # once answered, the copy is the new build's, 61 included
        self.assertTrue(made.leave())
        self.assertEqual(self.saved()['own'], [61, 74, 122])
        self.assertEqual(self.saved()['values']['61'], 1)

    def test_a_copy_without_the_record_lists_none_of_ours(self):
        # (written by the editor before the record: which of ours its build had is not known, so none is ticked)
        self.keep(stock_values(i127=0, i27=True, i57=OWN_MARKER, i61=0, i122=2), feat=['meter', 'irfilter'])
        saved = self.saved()
        del saved['own']
        self.path.write_text(json.dumps(saved), encoding='utf-8')
        made = self.keep(stock_values(i57=OWN_MARKER), feat=['meter', 'irfilter'])
        self.assertEqual(self.event, 'reset')
        self.assertEqual(ids_of(made.view()['groups']), {'ticked': [27, 127], 'asked': [], 'floor': []})
        self.assertNotIn('own', self.saved())                             # (not made up while the question is open)

    def test_nothing_changed_is_never_a_reset(self):
        self.first()
        self.keep(stock_values())
        self.assertEqual(self.event, 'kept')

    def test_a_missing_value_says_nothing(self):
        self.first(i127=0)
        values = stock_values()
        values.pop(127)
        self.keep(values)
        self.assertEqual(self.event, 'kept')                              # (127 not known to be at its default)


class OpenQuestionTests(Folder):
    def test_the_question_stays_open_across_restarts(self):
        self.keep(stock_values(i127=0, i27=True, i32=3))
        self.keep(stock_values())
        self.assertEqual(self.event, 'reset')
        before = self.path.read_bytes()
        # a restart: the same Floor
        made = self.keep(stock_values())
        self.assertEqual(self.event, 'open')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(ids_of(made.view()['groups'])['ticked'], [27, 127])
        # the player turned one of them to another value by hand: by the rule alone no reset, but the question is open,
        # so the copy is not replaced
        made = self.keep(stock_values(i127=0, i65=True))
        self.assertEqual(self.event, 'open')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(ids_of(made.view()['groups']), {'ticked': [65, 27], 'asked': [32], 'floor': []})
        # everything as it was, by hand: nothing differs, the question closes and the reading is kept
        self.keep(stock_values(i127=0, i27=True, i32=3))
        self.assertEqual(self.event, 'closed')
        self.assertNotIn('question', self.saved())

    def test_a_change_on_the_page_updates_the_copy(self):
        self.keep(stock_values(i127=0))
        floor = FakeFloor(stock_values(i127=0))
        made = self.keep(stock_values(i127=0), floor=floor)
        self.assertTrue(made.changes.ask({'id': 27, 'to': 1, 'from': 0}))
        self.assertEqual(self.saved()['values']['27'], True)
        # also while the question is open (a refused change leaves it)
        self.path.unlink()
        self.keep(stock_values(i127=0, i27=True, i32=3))
        floor = FakeFloor(stock_values(), refuse_write=-4)
        made = self.keep(stock_values(), floor=floor)
        self.assertEqual(self.event, 'reset')
        made.changes.ask({'id': 65, 'to': 1, 'from': 0})
        self.assertEqual(self.saved()['values']['65'], False)
        floor.refuse_write = None
        made.changes.ask({'id': 65, 'to': 1, 'from': 0})
        self.assertEqual((self.saved()['values']['65'], bool(self.saved()['question'])), (True, True))
        self.assertEqual(ids_of(made.view()['groups'])['ticked'], [27, 127])

    def test_leave_them_makes_the_floor_the_copy(self):
        self.keep(stock_values(i127=0, i27=True, i32=3))
        made = self.keep(stock_values(), floor=FakeFloor(stock_values()))
        at = made.view()['copyAt']
        self.assertFalse(made.message({'do': 'leave', 'at': 'another time'}))
        self.assertTrue(made.message({'do': 'leave', 'at': at}))
        self.assertIsNone(made.view())
        saved = self.saved()
        self.assertNotIn('question', saved)
        self.assertEqual((saved['values']['127'], saved['values']['27'], saved['at']), (1, False, '2026-12-17T08:30:00'))
        self.keep(stock_values())
        self.assertEqual(self.event, 'kept')
        self.assertFalse(made.message({'do': 'leave', 'at': at}))         # (answered: nothing open)


class FileTests(Folder):
    def test_a_damaged_or_newer_file_is_left_alone_and_means_no_copy(self):
        for text, state in (('{not json', 'damaged'), ('[]', 'damaged'), ('{"version": 1}', 'damaged'),
                            ('{"version": true, "at": "2026-12-16T09:05:00", "values": {}}', 'damaged'),
                            ('{"version": 1, "at": "2026-12-16T09:05:00", "values": {"x": 1}}', 'damaged'),
                            ('{"version": 1, "at": "2026-12-16T09:05:00", "values": {"31": "on"}}', 'damaged'),
                            ('{"version": 1, "at": "2026-12-16T09:05:00", "values": {"31": 1}, "question": 1}', 'damaged'),
                            ('{"version": 1, "at": "2026-12-16T09:05:00", "values": {}, "own": 61}', 'damaged'),
                            ('{"version": 1, "at": "2026-12-16T09:05:00", "values": {}, "own": ["61"]}', 'damaged'),
                            ('{"version": 1, "at": "2026-12-16T09:05:00", "values": {}, "own": [true]}', 'damaged'),
                            ('{"version": 2, "at": "2026-12-16T09:05:00", "values": {}}', 'newer')):
            with self.subTest(text=text):
                self.path.write_text(text, encoding='utf-8')
                floor = FakeFloor(stock_values())
                made = self.keep(stock_values(), floor=floor)
                self.assertEqual((self.event, made.state), (state, state))
                self.assertIsNone(made.view())
                made.changes.ask({'id': 27, 'to': 1, 'from': 0})          # (a change on the page writes nothing either)
                self.assertEqual(self.path.read_text(encoding='utf-8'), text)
                self.assertFalse(made.message({'do': 'leave', 'at': '2026-12-16T09:05:00'}))
                self.assertEqual(self.keep_lines()[-2 if self.keep_lines()[-1]['event'] == 'refused-message' else -1]['event'], state)

    def test_the_file_round_trips_types_and_is_written_whole(self):
        self.keep(stock_values(i27=True, i127=0, i150=40.5))
        saved = self.saved()
        self.assertEqual((saved['version'], saved['at']), (1, '2026-12-16T09:05:00'))
        self.assertIs(saved['values']['27'], True)
        self.assertEqual((saved['values']['127'], saved['values']['150']), (0, 40.5))
        self.assertEqual(set(map(int, saved['values'])), set(ROWS))       # (the page's rows only)
        copy, state = fsk.load(self.path)
        self.assertEqual(state, 'ok')
        self.assertIs(copy['values'][27], True)
        self.assertEqual([p.name for p in self.folder.iterdir()], [fsk.NAME])    # (no temporary file left)

    def test_the_path_is_beside_settings_json(self):
        import nam_catalog
        self.assertEqual(fsk.default_path(), nam_catalog.SETTINGS.parent / 'floor-settings.json')


class PutBackTests(Folder):
    def asking(self, floor=None, own=None, **more):
        self.keep(stock_values(**(own or OWN)))
        floor = floor or FakeFloor(stock_values())
        made = self.keep(stock_values(), floor=floor, **more)
        self.assertEqual(self.event, 'reset')
        return made, floor

    def test_only_the_ticked_rows_go_one_at_a_time_to_the_kept_values(self):
        made, floor = self.asking()
        at = made.view()['copyAt']
        self.assertTrue(made.message({'do': 'putBack', 'ids': [127, 27, 32], 'at': at}))     # (65 not ticked; 32 ticked by the player)
        self.assertEqual(floor.sent, [(24, 32, None), (25, 32, 3), (24, 32, None),            # (in the Floor's menu order)
                                      (24, 27, None), (25, 27, True), (24, 27, None),
                                      (24, 127, None), (25, 127, 0), (24, 127, None)])
        view = made.view()
        self.assertEqual(view['state'], 'done')
        self.assertEqual([(r['id'], r['state']) for r in view['results']], [(32, 'changed'), (27, 'changed'), (127, 'changed')])
        self.assertEqual(view['counts'], {'ticked': 3, 'went': 3, 'same': 0, 'notWent': 0})
        self.assertTrue(view['open'])                                     # (65, 31 and the Floor's own still differ)
        self.assertEqual(ids_of(view['groups']), {'ticked': [65], 'asked': [31], 'floor': [8, 156, 7, 15]})
        self.assertFalse(made.changes.busy)
        self.assert_no_values_traced()
        end = self.keep_lines()[-1]
        self.assertEqual((end['event'], end['ids'], end['ends'], end['stopped']), ('put-back-end', [32, 27, 127], {'changed': 3}, None))

    def test_when_nothing_differs_any_more_the_question_closes(self):
        made, floor = self.asking(own=dict(i127=0, i27=True))
        self.assertTrue(made.message({'do': 'putBack', 'ids': [127, 27], 'at': made.view()['copyAt']}))
        view = made.view()
        self.assertEqual((view['state'], view['open'], view['counts']['went']), ('done', False, 2))
        self.assertNotIn('question', self.saved())
        self.assertEqual((self.saved()['values']['127'], self.saved()['values']['27']), (0, True))
        self.keep(floor.values)
        self.assertEqual(self.event, 'kept')

    def test_after_the_last_one_the_view_keeps_the_day_of_the_copy_it_put_back(self):
        # (seen on a Floor: the closed question's own new time made the page forget the rows it had listed)
        made, floor = self.asking(own=dict(i127=0, i27=True))
        before = made.view()['copyAt']
        made.copy['at'] = before = '2026-12-14T19:42:05'
        made.message({'do': 'putBack', 'ids': [127, 27], 'at': before})
        self.assertEqual((made.view()['open'], made.view()['copyAt']), (False, before))
        self.assertNotEqual(self.saved()['at'], before)                   # (the kept copy itself has moved on)

    def test_setting_the_last_one_from_the_page_closes_the_question(self):
        made, floor = self.asking(own=dict(i127=0, i27=True))
        row = lambda sid: made.rows[sid]
        self.assertTrue(made.changes.change(row(27), True, False).startswith('changed'))
        self.assertTrue(made.asking)                                      # (127 still differs)
        self.assertTrue(made.changes.change(row(127), 0, 1).startswith('changed'))
        self.assertFalse(made.asking)
        self.assertIsNone(made.view())
        self.assertNotIn('question', self.saved())

    def test_the_copy_records_the_new_builds_own_settings_when_it_closes(self):
        # from a build without the IR/NAM Slot Filter (61) to one with it: never listed, and in the record once closed
        old = floor_settings.MAGIC << 20 | 1 << 7 | 1 << 12
        new = dict(i57=OWN_MARKER)
        feat = ['meter', 'irfilter']
        for closing in ('put-back', 'page'):
            with self.subTest(closing=closing):
                self.path.unlink(missing_ok=True)
                self.keep(stock_values(i127=0, i27=True, i57=old, i61=0), feat=['meter'])
                floor = FakeFloor(stock_values(**new))
                made = self.keep(stock_values(**new), floor=floor, feat=feat)
                self.assertEqual(ids_of(made.view()['groups'])['ticked'], [27, 127])
                # a change of 61 from the page while the question is open: the value is the new build's, so it is known
                self.assertTrue(made.changes.change(made.rows[61], 0, 1).startswith('changed'))
                self.assertEqual((self.saved()['own'], self.saved()['values']['61']), ([61, 74, 122], 0))
                self.assertEqual(ids_of(made.view()['groups'])['ticked'], [27, 127])
                if closing == 'put-back':
                    self.assertTrue(made.message({'do': 'putBack', 'ids': [27, 127], 'at': made.view()['copyAt']}))
                else:
                    made.changes.change(made.rows[27], True, False)
                    made.changes.change(made.rows[127], 0, 1)
                self.assertFalse(made.asking)
                self.assertEqual(self.saved()['own'], [61, 74, 122])

    def test_it_stops_at_the_first_not_known(self):
        made, floor = self.asking(FakeFloor(stock_values(), after_write={'lost': True, 'why': 'no-answer'}))
        self.assertTrue(made.message({'do': 'putBack', 'ids': [65, 27, 127], 'at': made.view()['copyAt']}))
        self.assertEqual(floor.sent, [(24, 65, None), (25, 65, True), (24, 65, None)])   # (the read after it lost: nothing more)
        view = made.view()
        self.assertEqual([(r['id'], r['state']) for r in view['results']], [(65, 'unknown'), (27, 'notTried'), (127, 'notTried')])
        self.assertEqual(view['counts'], {'ticked': 3, 'went': 0, 'same': 0, 'notWent': 3})
        self.assertTrue(view['open'] and self.saved()['question'])
        self.assertIn(65, made.changes.locked)
        self.assertEqual(self.keep_lines()[-1]['stopped'], 65)

    def test_refused_and_kept_rows_do_not_stop_the_rest(self):
        class Floor(FakeFloor):
            def __call__(self, name, *args):
                if name == 'floor_setting_request' and args[0] == fsc.WRITE and args[1] in (65, 27):
                    self.calls.append((name, *args))
                    self.sent.append(args)
                    return {'rc': -4} if args[1] == 65 else {'rc': 0, 'nil': True}     # (65 refused; 27 kept its value)
                return super().__call__(name, *args)
        made, floor = self.asking(Floor(stock_values()))
        self.assertTrue(made.message({'do': 'putBack', 'ids': [65, 27, 127], 'at': made.view()['copyAt']}))
        self.assertEqual([(r['id'], r['state']) for r in made.view()['results']], [(65, 'refused'), (27, 'kept'), (127, 'changed')])
        self.assertEqual(made.view()['counts'], {'ticked': 3, 'went': 1, 'same': 0, 'notWent': 2})
        self.assertEqual(self.saved()['values']['65'], True)             # (the kept copy keeps the player's value)

    def test_a_row_changed_on_the_floor_meanwhile_is_not_sent(self):
        made, floor = self.asking(FakeFloor(stock_values(), change_on_floor={27: True}))
        self.assertTrue(made.message({'do': 'putBack', 'ids': [27, 127], 'at': made.view()['copyAt']}))
        self.assertEqual([(r['id'], r['state']) for r in made.view()['results']], [(27, 'floorChanged'), (127, 'changed')])
        self.assertEqual([s for s in floor.sent if s[1] == 27], [(24, 27, None)])

    def test_not_sent_rows_carry_why_and_the_run_goes_on(self):
        made, floor = self.asking(FakeFloor(stock_values(), status={'ready': False, 'why': 'backup'}))
        self.assertTrue(made.message({'do': 'putBack', 'ids': [27, 127], 'at': made.view()['copyAt']}))
        self.assertEqual(made.view()['results'], [{'id': 27, 'name': 'Preset Numbering', 'state': 'notSent', 'why': 'backup'},
                                                  {'id': 127, 'name': 'Auto Impedance', 'state': 'notSent', 'why': 'backup'}])
        self.assertEqual(floor.sent, [])

    def test_floor_job_is_taken_for_each_row(self):
        import threading
        lock = threading.Lock()
        made, floor = self.asking()
        made.changes.job_lock, made.changes.job_wait = lock, 0.01
        taken = []
        real = floor.__call__

        class Watch:
            def __call__(self, name, *args):
                taken.append(lock.locked())
                return real(name, *args)
        made.changes.exports = Watch()
        lock.acquire()
        self.assertTrue(made.message({'do': 'putBack', 'ids': [27], 'at': made.view()['copyAt']}))
        self.assertEqual(made.view()['results'][0], {'id': 27, 'name': 'Preset Numbering', 'state': 'notSent', 'why': 'job'})
        lock.release()
        made.results = None
        self.assertTrue(made.message({'do': 'putBack', 'ids': [27], 'at': made.view()['copyAt']}))
        self.assertTrue(taken and all(taken))                             # (held while the row's requests went)
        self.assertFalse(lock.locked())

    def test_a_pick_on_the_page_waits_while_a_put_back_runs(self):
        made, floor = self.asking()
        held = []
        made.changes.run = lambda work: held.append(work)                 # (the run's thread, held back)
        self.assertTrue(made.message({'do': 'putBack', 'ids': [27], 'at': made.view()['copyAt']}))
        self.assertEqual((made.view()['state'], made.view()['progress']), ('running', {'done': 0, 'of': 1, 'id': 27}))
        self.assertTrue(floor_settings.page_view(reading(), change=made.changes, listing=LISTING)['changing'])
        self.assertFalse(made.changes.ask({'id': 65, 'to': 1, 'from': 0}))
        self.assertEqual(made.changes.said[65], {'state': 'notSent', 'why': 'serial'})
        self.assertFalse(made.message({'do': 'putBack', 'ids': [127], 'at': made.view()['copyAt']}))      # (one run at a time)
        held[0]()
        self.assertEqual(made.view()['state'], 'done')
        self.assertTrue(made.changes.ask({'id': 65, 'to': 1, 'from': 0}))

    def test_nothing_runs_without_the_sender(self):
        made, floor = self.asking()
        made.changes.installed = False
        self.assertFalse(made.message({'do': 'putBack', 'ids': [27], 'at': made.view()['copyAt']}))
        self.assertEqual((made.view()['notice'], floor.sent), ('unavailable', []))
        bare = self.keep(stock_values())
        self.assertFalse(bare.message({'do': 'putBack', 'ids': [27], 'at': bare.view()['copyAt']}))


class GateTests(Folder):
    """No unticked, later, no, float, out-of-range or wrong-type row can reach the sender."""

    def test_sendable_is_the_only_door(self):
        tries = [True, False, 0, 1, 2, 3, 16, 17, 18, 19, -1, 40, 0.0, 1.0, 19.9, 120.0, None, '1', [1]]
        for row in LISTING['settings']:
            for value in tries:
                if not fsk.sendable(row, value):
                    continue
                with self.subTest(id=row['id'], value=value):
                    self.assertIn(row['pc'], ('ok', 'ask'))
                    self.assertIn(row['type'], ('int', 'bool'))
                    self.assertTrue(fsc.of_type(row, value))
                    self.assertNotIsInstance(value, float)
                    if row['pc'] == 'ok':
                        self.assertTrue(row['change'])
                        self.assertIn(fsc.number(value), [w[0] for w in row['words']])
                    else:
                        low, high = row['range']
                        self.assertTrue(low <= fsc.number(value) <= high)
        never = {7, 8, 15, 150, 153, 156, 158, 159, 160, 161, 164}
        self.assertFalse([(i, v) for i in never for v in tries if fsk.sendable(ROWS[i], v)])
        # made-up rows: a later, a no, a float, an ask without its range, a bool with a bad range
        for row in ({**ROWS[31], 'pc': 'later'}, {**ROWS[31], 'pc': 'no'}, {**ROWS[32], 'type': 'float'},
                    {k: v for k, v in ROWS[32].items() if k != 'range'}, {**ROWS[31], 'range': [0, 2]},
                    {**ROWS[32], 'range': [0, True]}, {**ROWS[32], 'range': [5, 1]}, 'not a row', None):
            with self.subTest(row=row):
                self.assertFalse(any(fsk.sendable(row, v) for v in tries))
        self.assertTrue(fsk.sendable(ROWS[31], True) and fsk.sendable(ROWS[32], 18) and not fsk.sendable(ROWS[32], 19))
        self.assertFalse(fsk.sendable(ROWS[31], 1))                       # (an on / off row: true / false only)

    def test_messages_for_rows_that_may_not_go_are_refused_whole(self):
        made, floor = PutBackTests.asking(self)
        at = made.view()['copyAt']
        for bad in ({'do': 'putBack', 'ids': [27, 7], 'at': at}, {'do': 'putBack', 'ids': [27, 8], 'at': at},
                    {'do': 'putBack', 'ids': [15], 'at': at}, {'do': 'putBack', 'ids': [156], 'at': at},
                    {'do': 'putBack', 'ids': [103], 'at': at},            # (not differing)
                    {'do': 'putBack', 'ids': [27, 27], 'at': at}, {'do': 'putBack', 'ids': [True], 'at': at},
                    {'do': 'putBack', 'ids': ['27'], 'at': at}, {'do': 'putBack', 'ids': [], 'at': at},
                    {'do': 'putBack', 'ids': 27, 'at': at}, {'do': 'putBack', 'ids': [27]},
                    {'do': 'putBack', 'ids': [27], 'at': at, 'values': {27: False}} | {'at': 'x'},
                    {'do': 'leave', 'ids': [27], 'at': at}, {'do': 'odd', 'at': at}, [27], None, 'putBack'):
            with self.subTest(bad=bad):
                self.assertFalse(made.message(bad))
        self.assertEqual(floor.sent, [])
        self.assertEqual(self.keep_lines()[-1], {'type': 'floorSettingsKeep', 'event': 'refused-message'})

    def test_the_value_sent_is_always_the_kept_copys(self):
        made, floor = PutBackTests.asking(self)
        # the message carries IDs only: a value in it is never read
        self.assertTrue(made.message({'do': 'putBack', 'ids': [32], 'at': made.view()['copyAt'], 'to': 18, 'values': {'32': 18}}))
        self.assertEqual(floor.sent, [(24, 32, None), (25, 32, 3), (24, 32, None)])

    def test_the_run_checks_again_at_the_moment_of_sending(self):
        # rows that reach the run anyway (the copy changed under it, a row the build lacks, a locked row) are skipped
        made, floor = PutBackTests.asking(self, own=dict(OWN, i57=OWN_MARKER, i122=2))
        made.copy['values'].update({32: 40, 31: 1, 7: 0, 15: 120.0})
        made.changes.locked.add(65)
        self.assertTrue(made.put_back([31, 32, 7, 8, 15, 150, 156, 65, 122, 127]))
        results = {r['id']: r['state'] for r in made.view()['results']}
        self.assertEqual(results, {31: 'skipped', 32: 'skipped', 7: 'skipped', 8: 'skipped', 15: 'skipped', 150: 'skipped',
                                   156: 'skipped', 65: 'skipped', 122: 'skipped', 127: 'changed'})
        self.assertEqual({s[1] for s in floor.sent}, {127})


class SwitchTests(Folder):
    def test_switch_off_means_no_file_is_read_or_written(self):
        from test_startup_problems import launcher_module
        import nam_catalog
        launcher = launcher_module()
        read_page = {'state': 'read', 'categories': []}
        for settings, page, the_reading in (({}, read_page, reading()), ({'floorSettingsChange': 1}, read_page, reading()),
                                            ({'floorSettingsChange': True}, {'state': 'no-answer'}, reading()),
                                            ({'floorSettingsChange': True}, read_page, None)):
            with self.subTest(settings=settings, page=page):
                with patch.object(nam_catalog, 'load_settings', return_value=settings), \
                        patch.object(launcher, 'FLOOR_SETTINGS', page), patch.object(launcher, 'FLOOR_SETTINGS_READ', the_reading), \
                        patch.object(fsk, 'load', side_effect=AssertionError('read')), \
                        patch.object(fsk, 'write', side_effect=AssertionError('written')):
                    self.assertIsNone(launcher.floor_settings_kept())
        # on: the copy is read and kept beside settings.json (here a temporary LOCALAPPDATA)
        with patch.object(nam_catalog, 'load_settings', return_value={'floorSettingsChange': True}), \
                patch.object(launcher, 'FLOOR_SETTINGS', read_page), patch.object(launcher, 'FLOOR_SETTINGS_READ', reading()), \
                patch.object(fsk, 'default_path', return_value=self.path):
            kept = launcher.floor_settings_kept()
        self.assertEqual((kept.state, self.saved()['version']), ('ok', 1))

    def test_the_launcher_wiring(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("            FLOOR_SETTINGS_KEEP = floor_settings_kept()\n", source)
        self.assertLess(source.index('            FLOOR_SETTINGS_READ = settings_read\n'), source.index('FLOOR_SETTINGS_KEEP = floor_settings_kept()'))
        self.assertIn("                if FLOOR_SETTINGS_KEEP is not None:\n", source)
        self.assertIn("FLOOR_SETTINGS_KEEP.attach(settings_change)", source)
        self.assertIn("if name == 'floorSettingsBack':", source)
        self.assertIn("if settings_change is not None and FLOOR_SETTINGS_KEEP is not None:\n                        FLOOR_SETTINGS_KEEP.message(value)", source)
        self.assertIn("view = dict(view, putBack=back)", source)
        build = (ROOT / 'build-windows.py').read_text(encoding='utf-8')
        self.assertIn("'floor_settings_keep.py'", build)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("FloorSettings.Page(change => ask('floorSetting', change), answer => ask('floorSettingsBack', answer))", page)
        # (the kept copy is never in settings.json)
        self.assertNotIn('floor-settings.json', (ROOT / 'nam_catalog.py').read_text(encoding='utf-8'))

    def test_the_page_view_gets_put_back(self):
        self.keep(stock_values(**OWN))
        made = self.keep(stock_values(), floor=FakeFloor(stock_values()))
        view = floor_settings.page_view(reading(), change=made.changes, listing=LISTING)
        view = dict(view, putBack=made.view())
        message = json.dumps({'name': 'floorSettingsBack', 'value': {'do': 'putBack', 'ids': [r['id'] for r in LISTING['settings']],
                                                                    'at': view['putBack']['copyAt']}})
        self.assertLess(len(message), 4096)                               # (every row at once still fits the pane's limit)


class PageWordsTests(Folder):
    def run_js(self, expression, before=''):
        import test_workbench_floor_send as packs_tests
        from test_workbench_floor_send import run_js_source
        if not packs_tests.NODE:
            self.skipTest('node is not installed')
        source = packs_tests.PacksTests.DOC + (ROOT / 'floor_settings.js').read_text(encoding='utf-8') + \
            '\nconst S = window.FloorSettings;\n' + before
        return run_js_source(source, expression)

    def test_every_ask_row_that_may_go_has_player_words(self):
        words = self.run_js('S.WORDS.askWhy')
        asked = {str(r['id']) for r in LISTING['settings'] if r['pc'] == 'ask' and 'range' in r}
        self.assertEqual(set(words), asked)
        for sid, text in words.items():
            with self.subTest(id=sid):
                self.assertTrue(0 < len(text) < 70 and text[0].isupper())
        self.assertNotIn('Path2Spillover', ' '.join(words.values()))

    def test_the_question_and_the_results_in_words(self):
        self.keep(stock_values(**OWN))
        floor = FakeFloor(stock_values(), after_write={'lost': True, 'why': 'no-answer'})
        made = self.keep(stock_values(), floor=floor)
        asking = dict(floor_settings.page_view(reading(), listing=LISTING), putBack=made.view())
        made.message({'do': 'putBack', 'ids': [65, 27], 'at': made.view()['copyAt']})
        done = dict(asking, putBack=made.view())
        got = self.run_js('[S.backView(A), S.backView(D), S.backView({state: "read"}), S.backMessage(A.putBack, "putBack", [27, "x", 65]),'
                          ' S.backMessage(A.putBack, "leave")]', f'const A = {json.dumps(asking)}; const D = {json.dumps(done)};')
        ask, after, none, put, leave = got
        self.assertEqual((ask['title'], ask['lead'], ask['had']),
                         ('Put your settings back?', 'Your Floor’s settings are back at their defaults, as after a firmware install.',
                          'What you had on December 16'))
        self.assertIsNone(ask['status'])
        rows = {r['id']: r for r in ask['rows']}
        self.assertEqual([r['id'] for r in ask['rows']], [65, 27, 127, 31, 32])  # (to put back first, then the ones asked about)
        self.assertEqual((rows[127]['now'], rows[127]['was'], rows[127]['group'], rows[127]['why']), ('First Enabled', 'First Block', 'ticked', ''))
        self.assertEqual((rows[32]['group'], rows[32]['why']), ('asked', 'Changes the input level. Tick it to put it back.'))
        self.assertTrue(all(r['offered'] and r['result'] is None for r in ask['rows']))
        floor = {r['id']: r for r in ask['floor']['rows']}
        self.assertEqual((ask['floor']['heading'], ask['floor']['note']), ('Set these on the Floor', 'HX Edit doesn’t change these.'))
        self.assertEqual(floor[8]['why'], '')                                     # (the column's own line says it)
        self.assertEqual(floor[156]['why'], 'Its values are not all known yet.')
        self.assertEqual((after['state'], after['title'], after['lead'], after['status']),
                         ('done', 'Some settings didn’t go back', 'Done clears this list.', {'words': '0 of 2 put back.', 'kind': 'warn'}))
        self.assertEqual([r['words'] for r in after['results']],
                         ['Not known whether it changed. Look at the Floor, or open HX Edit again.',
                          'Not tried: the one before it is not known.'])
        self.assertIsNone(none)
        self.assertEqual((put, leave), ({'do': 'putBack', 'ids': [27, 65], 'at': '2026-12-16T09:05:00'},
                                        {'do': 'leave', 'at': '2026-12-16T09:05:00'}))
        # Put back / Leave them go through the page's second sender
        sent = self.run_js('(() => { const sent = []; const p = S.Page(() => {}, m => sent.push(m)); p.set(A);'
                           ' p.back(S.backMessage(A.putBack, "leave")); return sent; })()', f'const A = {json.dumps(asking)};')
        self.assertEqual(sent, [{'do': 'leave', 'at': '2026-12-16T09:05:00'}])


if __name__ == '__main__':
    unittest.main()
