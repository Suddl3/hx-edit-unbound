"""The metronome tile (docs/FLOOR-SETTINGS.md, "The metronome tile"): the loaded preset's own beats and accent, read and
written as number 238 through the Floor settings sender (floor_metronome.py), drawn by metronome.js in the Workbench's
layouts and Focus Mode, and the empty undo step that lights HX Edit's Save (focus_view.js). A stand-in Floor; no USB."""
import json
from pathlib import Path
import shutil
import sys
import threading
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_metronome as fm  # noqa: E402
import floor_settings_keep  # noqa: E402
import floor_unbound as unbound  # noqa: E402
from floor_settings_change import Changes  # noqa: E402
from test_floor_settings_change import FakeFloor, LISTING, reading, stock_values  # noqa: E402
from test_floor_unbound import made as made_table  # noqa: E402
from test_focus_view import run_js_source  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / 'src'
NODE = shutil.which('node')
OFF_ON = ('Off', 'On')
SETTINGS = [(0xD1, 58, 6, 2, 0x80, 0, 2, 0, 'Metronome', ('Off', 'On', 'On, No Marker')),
            (0xD6, 58, 22, 4, 0x80, 0, 10, 2, 'Beats', tuple(str(k) for k in range(2, 13))),
            (0xD7, 58, 26, 1, 0x80, 0, 1, 1, 'Accent', OFF_ON)]
PER = (0xED, 62, 23, 2, 0x80, 0, 1, 0, 'Per Preset', OFF_ON)


def table(per=True):
    return unbound.read_table(made_table(SETTINGS + ([PER] if per else [])))


def text(name):
    return (ROOT / name).read_text(encoding='utf-8')


class Floor(FakeFloor):
    """FakeFloor with the preset's number 238. script: what the next requests for 238 answer first ('loading', or a dict);
    on_request(command): called before each of them."""

    def __init__(self, number=0, per=1, **behaviour):
        found = table().settings
        word = unbound.insert(found[0xD1], unbound.EMPTY_WORD, 1)
        super().__init__({**stock_values(), 58: word, 62: unbound.insert(found[0xED], unbound.EMPTY_WORD, per), 238: number}, **behaviour)
        self.script, self.on_request, self.count = [], None, 0

    def load(self, number):
        """Another preset on the Floor (a footswitch): HX Edit has not said anything yet."""
        self.count = (self.count + 1) % 256
        self.values[238] = number

    def __call__(self, name, *args):
        if name == 'floor_setting_request' and args[1] == 238:
            if self.on_request:
                self.on_request(args[0])
            if self.script:
                answer = self.script.pop(0)
                if answer is not None:
                    self.sent.append(args)
                    return {'rc': -3} if answer == 'loading' else dict(answer)
            command, _, value = args
            if command == 25 and (value >> 8 != self.count or (value & 0xff) > 22):
                self.sent.append(args)
                return {'rc': -3}
            self.values[238] |= self.count << 8
            try:
                return super().__call__(name, *args)
            finally:
                self.values[238] &= 0xff
        return super().__call__(name, *args)

    def number_requests(self):
        return [(c, v if v is None else v & 0xff) for c, sid, v in self.sent if sid == 238]

    def words(self):
        return [v for c, sid, v in self.sent if sid == 238 and c == 25]


class World:
    def __init__(self, floor, *, per_table=True, key='0:5', shown='workbench', job_lock=None, offered=True):
        self.now, self.floor, self.views, self.marks, self.lines = 100.0, floor, [], [], []
        found = reading({k: v for k, v in floor.values.items() if k != 238})
        found.table, found.table_state = table(per_table), 'table'
        self.reading = found
        self.changes = Changes(found, floor, threading.Event(), listing=LISTING, job_lock=job_lock, trace=self.lines.append,
                               run=lambda work: work(), sleep=self.sleep, clock=lambda: self.now)
        if offered:
            self.changes.note({'type': 'floorSettingsLive', 'event': 'ready'})
        self.metro = fm.Metronome(self.changes, on_show=self.views.append, on_mark=self.marks.append, trace=None,
                                  clock=lambda: self.now, sleep=self.sleep)
        self.metro.pane(shown)
        self.load(key)

    def sleep(self, seconds):
        self.now += seconds

    def load(self, key):
        """HX Edit says another preset is loaded."""
        self.metro.note({'type': 'presetRound', 'kind': 'loaded', 'key': key})

    def later(self, seconds=1.0, step=.1):
        end = self.now + seconds
        while self.now < end:
            self.metro.step()
            self.now += step
        return self.metro.view()

    def ask(self, to):
        return self.metro.ask({'epoch': self.metro.epoch, 'to': to})


class NumberTests(unittest.TestCase):
    def test_the_code_is_the_floors(self):
        self.assertEqual([fm.code(2, False), fm.code(2, True), fm.code(4, True), fm.code(12, True)], [1, 2, 6, 22])
        for raw in range(1, 23):
            self.assertEqual(fm.code(**fm.values(raw)), raw)
        for raw in (0, 23, 255, None, True):
            self.assertIsNone(fm.values(raw))

    def test_the_build_is_known_by_per_preset_in_its_table(self):
        self.assertTrue(fm.supported(SimpleNamespace(table=table())))
        self.assertFalse(fm.supported(SimpleNamespace(table=table(per=False))))
        self.assertFalse(fm.supported(SimpleNamespace(table=None)))


class ReadTests(unittest.TestCase):
    def test_a_preset_with_its_own_values(self):
        world = World(Floor(fm.code(7, False)))
        self.assertIsNone(world.metro.view())                       # (no tile before 238 has answered)
        view = world.later()
        self.assertEqual((view['source'], view['now'], view['global']),
                         ('preset', {'beats': 7, 'accent': False}, {'beats': 4, 'accent': True}))
        self.assertEqual([c for c, _ in world.floor.number_requests()], [24])

    def test_none_of_its_own_shows_the_global_ones(self):
        view = World(Floor(0)).later()
        self.assertEqual((view['source'], view['own'], view['now']), ('global', None, {'beats': 4, 'accent': True}))

    def test_with_per_preset_off_the_global_ones_are_in_force(self):
        view = World(Floor(fm.code(7, False), per=0)).later()
        self.assertEqual((view['perPreset'], view['source'], view['own'], view['now']),
                         (False, 'global', {'beats': 7, 'accent': False}, {'beats': 4, 'accent': True}))

    def test_a_newer_versions_values_are_read_only(self):
        world = World(Floor(255))
        view = world.later()
        self.assertEqual((view['state'], view['source'], view['own']), ('newer', 'global', None))
        self.assertFalse(world.ask(3))
        world.later()
        self.assertNotIn(25, [c for c, _ in world.floor.number_requests()])

    def test_loading_is_asked_again_and_never_said(self):
        floor = Floor(6)
        floor.script = ['loading'] * 3
        world = World(floor)
        view = world.later(4)
        self.assertEqual((view['now'], view['said']), ({'beats': 4, 'accent': True}, None))
        self.assertEqual(len(floor.number_requests()), 4)

    def test_a_build_without_the_number_is_never_asked_again(self):
        for answer in ({'rc': -5}, {'rc': -1000, 'local': 'x'}):
            floor = Floor(6)
            floor.script = [answer] * 3
            world = World(floor)
            self.assertIsNone(world.later(30))
            world.load('0:6')
            world.metro.look({'do': 'open'})
            self.assertIsNone(world.later(30))
            self.assertEqual(len(floor.number_requests()), 3)

    def test_one_bad_answer_at_the_start_does_not_hide_the_tile(self):
        for answer in ({'rc': -5}, {'rc': -1000, 'local': 'x'}, {'rc': -28, 'local': 'x'}, {'lost': True, 'why': 'fault'}):
            floor = Floor(6)
            floor.script = [answer] * 2
            self.assertEqual(World(floor).later(3)['now'], {'beats': 4, 'accent': True})
        floor = Floor(6)
        floor.script = [{'rc': -28, 'local': 'x'}] * 10                # (HX Edit's own codes never mean "no such number")
        self.assertIsNotNone(World(floor).later(30))

    def test_one_error_later_does_not_take_the_tile_away(self):
        floor = Floor(6)
        world = World(floor)
        world.later()
        floor.script = [{'rc': -5}]
        world.load('0:6')
        self.assertEqual(world.later(3)['now'], {'beats': 4, 'accent': True})

    def test_nothing_is_asked_while_no_pane_is_shown_or_the_sender_is_missing(self):
        for world in (World(Floor(6), shown=''), World(Floor(6), offered=False)):
            self.assertIsNone(world.later(20))
            self.assertEqual(world.floor.sent, [])

    def test_reads_stop_when_the_controls_are_closed_and_go_on_slowly_while_open(self):
        world = World(Floor(6))
        world.later(20)
        self.assertEqual(len(world.floor.number_requests()), 1)
        world.metro.look({'do': 'open'})
        world.later(16)
        self.assertEqual(len(world.floor.number_requests()), 5)       # (at once, then every 5 s)
        world.floor.values[238] = fm.code(3, True)                    # turned on the Floor
        self.assertEqual(world.later(6)['now'], {'beats': 3, 'accent': True})
        world.metro.look({'do': 'close'})
        world.later(6)
        count = len(world.floor.number_requests())
        world.later(30)
        self.assertEqual(len(world.floor.number_requests()), count)

    def test_the_focus_reads_the_global_values_again_too(self):
        world = World(Floor(0))
        world.later()
        found = table().settings
        world.floor.values[58] = unbound.insert(found[0xD6], world.floor.values[58], 1)
        for _ in range(5):
            world.metro.look({'do': 'focus'})
        self.assertEqual(world.later()['now'], {'beats': 3, 'accent': True})
        self.assertEqual(len(world.floor.number_requests()), 2)

    def test_the_same_preset_loaded_again_is_read_again(self):
        # (no presetRound comes then: HX Edit's undo history goes back)
        world = World(Floor(6))
        state = lambda at, undo: {'type': 'focusState', 'state': {'preset': {'setlist': 0, 'number': 5}, 'undoAt': at, 'undo': undo}}
        world.metro.note(state(1, True))
        world.later()
        world.floor.values[238] = 0
        world.metro.note(state(1, True))
        self.assertEqual(world.later()['source'], 'preset')
        world.metro.note(state(1, False))
        self.assertEqual(world.later()['source'], 'global')

    def test_an_answer_of_the_preset_before_is_dropped(self):
        floor = Floor(6)
        world = World(floor)
        world.later()
        world.metro.look({'do': 'focus'})
        def another(_command):
            floor.on_request = None
            world.load('0:6')
            floor.values[238] = 0
        floor.script = [{'rc': 0, 'result': '8177cc09'}]
        floor.on_request = another
        world.metro.step()
        self.assertEqual((world.metro.view()['state'], world.metro.view()['now']), ('reading', None))
        self.assertEqual(world.later()['source'], 'global')

    def test_a_busy_floor_job_is_waited_for(self):
        lock = threading.Lock()
        world = World(Floor(6), job_lock=lock)
        with lock:
            world.metro.changes.job_lock = SimpleNamespace(acquire=lambda timeout: False)
            self.assertIsNone(world.later(3))
            self.assertEqual(world.floor.sent, [])
        world.metro.changes.job_lock = lock
        self.assertIsNotNone(world.later(3))
        self.assertFalse(lock.locked())


class WriteTests(unittest.TestCase):
    def ready(self, number=0, **more):
        world = World(Floor(number, **more))
        world.later()
        world.floor.sent.clear()
        return world

    def test_a_change_is_read_written_once_and_read_again_and_marks_the_preset(self):
        world = self.ready()
        self.assertTrue(world.ask(fm.code(7, True)))
        self.assertTrue(world.metro.view()['busy'])
        view = world.later()
        self.assertEqual(world.floor.number_requests(), [(24, None), (25, 12), (24, None)])
        self.assertEqual((view['now'], view['source'], view['busy'], view['said']), ({'beats': 7, 'accent': True}, 'preset', False, None))
        self.assertEqual(world.marks, ['0:5'])

    def test_zero_takes_its_own_values_away(self):
        world = self.ready(12)
        world.ask(0)
        self.assertEqual((world.later()['source'], world.marks), ('global', ['0:5']))

    def test_the_same_value_writes_and_marks_nothing(self):
        world = self.ready(12)
        world.ask(12)
        self.assertFalse(world.later()['busy'])
        self.assertEqual((world.floor.number_requests(), world.marks), ([(24, None)], []))

    def test_reading_and_changing_presets_never_write(self):
        world = World(Floor(12))
        for number in range(8):
            world.load(f'0:{number}')
            world.metro.look({'do': 'open'})
            world.later(12)
        self.assertEqual({c for c, _, _ in world.floor.sent}, {24})
        self.assertEqual(world.marks, [])

    def test_what_is_not_a_change_of_this_preset_is_refused(self):
        world = self.ready(12)
        epoch = world.metro.epoch
        for value in (None, {}, {'epoch': epoch}, {'epoch': epoch, 'to': 23}, {'epoch': epoch, 'to': -1}, {'epoch': epoch, 'to': True},
                      {'epoch': epoch, 'to': '3'}, {'epoch': epoch, 'to': 65535}, {'epoch': epoch - 1, 'to': 3}):
            self.assertFalse(world.metro.ask(value), value)
        off = self.ready(12, per=0)
        self.assertFalse(off.ask(3))
        world.later(), off.later()
        self.assertEqual(world.floor.number_requests() + off.floor.number_requests(), [])

    def test_a_loading_preset_is_waited_for_not_reported(self):
        world = self.ready()
        world.floor.script = [None, 'loading', 'loading']                          # the write, then the next read
        world.ask(5)
        view = world.later()
        self.assertEqual((view['said'], view['own']), (None, {'beats': 4, 'accent': False}))
        self.assertEqual([c for c, _ in world.floor.number_requests()], [24, 25, 24, 24, 25, 24])
        self.assertEqual(world.marks, ['0:5'])

    def test_a_preset_change_while_it_waits_drops_the_change(self):
        world = self.ready()
        world.floor.script = [None, 'loading']
        def another(command):
            if command == 25:
                world.floor.on_request = None
                world.load('0:6')
        world.floor.on_request = another
        world.ask(5)
        view = world.later(3)
        self.assertEqual((world.floor.values[238], world.marks), (0, []))
        self.assertEqual((view['busy'], view['said'], view['source']), (False, None, 'global'))
        self.assertEqual([c for c, _ in world.floor.number_requests()].count(25), 1)

    def test_a_preset_change_before_the_write_sends_nothing(self):
        world = self.ready()
        def another(_command):
            world.floor.on_request = None
            world.load('0:6')
        world.floor.on_request = another
        world.ask(5)
        world.later(3)
        self.assertNotIn(25, [c for c, _ in world.floor.number_requests()])

    def test_changed_on_the_floor_meanwhile_sends_nothing(self):
        world = self.ready(12)
        world.floor.values[238] = 3
        world.ask(5)
        view = world.later()
        self.assertEqual((view['said'], view['own'], world.marks), ('floorChanged', {'beats': 3, 'accent': False}, []))
        self.assertEqual(world.floor.values[238], 3)

    def test_the_last_of_quick_changes_is_what_the_floor_has(self):
        world = self.ready()
        def more(command):
            if command == 25:
                world.floor.on_request = None
                world.ask(9)
        world.floor.on_request = more
        world.ask(5)
        self.assertEqual(world.later()['own'], fm.values(9))
        self.assertEqual([v for c, v in world.floor.number_requests() if c == 25], [5, 9])

    def test_refused_kept_and_unknown_are_said_and_not_marked(self):
        for behaviour, said in (({'refuse_write': -5}, 'refused'), ({'keep': True}, 'kept')):
            world = self.ready(**behaviour)
            world.ask(5)
            self.assertEqual((world.later()['said'], world.marks), (said, []))

    def test_a_lost_answer_is_settled_by_the_next_reading(self):
        for lands, said, marks in ((True, None, ['0:5']), (False, 'unknown', [])):
            world = self.ready()
            world.floor.script = [None, {'lost': True, 'why': 'fault'}]
            world.ask(5)
            world.metro.step()
            self.assertEqual(world.metro.view()['said'], 'unknown')
            if lands:
                world.floor.values[238] = 5
            view = world.later()
            self.assertEqual((view['said'], world.marks), (said, marks))
            self.assertEqual([c for c, _ in world.floor.number_requests()].count(25), 1)      # (never sent twice)

    def test_a_link_that_stays_busy_gives_up_without_a_write(self):
        world = self.ready()
        world.floor.status_answer = {'ready': False, 'why': 'backup'}
        world.ask(5)
        self.assertEqual(world.later()['said'], 'notSent')
        self.assertEqual(world.floor.number_requests(), [])

    def test_238_never_reaches_the_settings_or_the_kept_copy(self):
        world = self.ready()
        ends = []
        world.changes.on_done = lambda *end: ends.append(end)
        world.ask(5)
        world.later()
        self.assertEqual(ends, [])
        self.assertNotIn(238, world.changes.values)
        self.assertNotIn(238, world.changes.rows)
        self.assertNotIn(238, [row['id'] for row in LISTING['settings']])

    def test_per_preset_is_turned_on_as_any_unbound_setting(self):
        world = self.ready(12, per=0)
        world.changes.on_change = world.metro.show
        world.metro.look({'do': 'perPreset'})
        self.assertEqual({(c, sid) for c, sid, _ in world.floor.sent}, {(24, 62), (25, 62)})        # (its pack word, never "237")
        view = world.metro.view()
        self.assertEqual((view['perPreset'], view['source']), (True, 'preset'))
        world.floor.sent.clear()
        world.metro.look({'do': 'perPreset'})                                    # (on already: nothing)
        self.assertEqual(world.floor.sent, [])


class LoadCountTests(unittest.TestCase):
    """The Floor's load count (bits 8..15): a change made for one preset never lands in another."""

    def ready(self, number=0, count=0):
        floor = Floor(number)
        floor.count = count
        world = World(floor)
        world.metro.look({'do': 'open'})
        world.later()
        floor.sent.clear()
        return world

    def at(self, world, command, act):
        """act() just before the Floor gets the next `command`."""
        def before(got):
            if got == command:
                world.floor.on_request = None
                act()
        world.floor.on_request = before

    def test_a_write_carries_the_count_of_its_reading(self):
        for count in (0, 7, 255):
            world = self.ready(count=count)
            world.ask(5)
            self.assertEqual((world.later()['own'], world.floor.words(), world.marks), (fm.values(5), [count << 8 | 5], ['0:5']))

    def test_a_footswitch_between_the_read_and_the_write(self):
        for count in (3, 255):                                   # (255: the count goes round to 0)
            world = self.ready(12, count)
            epoch = world.metro.epoch
            self.at(world, 25, lambda: world.floor.load(9))
            world.ask(5)
            self.assertEqual(world.later(4)['state'], 'reading')                  # (HX Edit is still on the preset before)
            world.load('0:6')
            view = world.later()
            self.assertEqual((world.floor.values[238], world.floor.words(), world.marks), (9, [count << 8 | 5], []))
            self.assertEqual((view['own'], view['busy'], view['said'], view['state']), (fm.values(9), False, None, 'read'))
            self.assertGreater(view['epoch'], epoch)

    def test_the_new_preset_with_the_same_values_is_another_preset_too(self):
        world = self.ready(12)
        self.at(world, 25, lambda: world.floor.load(12))
        world.ask(5)
        world.later(6)
        self.assertEqual((world.floor.values[238], len(world.floor.words()), world.marks), (12, 1, []))

    def test_a_footswitch_before_the_changes_own_reading(self):
        world = self.ready(12)
        world.floor.load(12)
        world.ask(5)
        world.later(6)
        self.assertEqual((world.floor.values[238], world.floor.words(), world.marks), (12, [], []))

    def test_a_footswitch_after_the_write_marks_nothing(self):
        world = self.ready(12)
        self.at(world, 25, lambda: self.at(world, 24, lambda: world.floor.load(5)))
        world.ask(5)
        view = world.later()
        self.assertEqual((world.floor.words(), world.marks, view['state'], view['said']), ([5], [], 'reading', None))

    def test_a_lost_answer_is_not_settled_by_another_preset(self):
        world = self.ready(12)
        world.floor.script = [None, {'lost': True, 'why': 'fault'}]
        world.ask(5)
        world.metro.step()
        world.floor.load(5)
        view = world.later()
        self.assertEqual((world.marks, view['said']), ([], None))

    def test_changes_queued_behind_one_that_was_refused_are_dropped_too(self):
        world = self.ready(12)
        epoch = world.metro.epoch
        def switch():
            world.floor.load(9)
            self.assertTrue(world.metro.ask({'epoch': epoch, 'to': 7}))       # (the page still shows the preset before)
        self.at(world, 25, switch)
        world.ask(5)
        world.later(6)
        self.assertFalse(world.metro.ask({'epoch': epoch, 'to': 8}))           # (and one that was on its way)
        world.later(6)
        self.assertEqual((world.floor.values[238], world.floor.words(), world.marks), (9, [5], []))
        # a change made on what the new preset shows goes, with its count
        world.load('0:6')
        world.later()
        self.assertTrue(world.ask(8))
        world.later()
        self.assertEqual((world.floor.values[238], world.floor.words()[1:]), (8, [1 << 8 | 8]))

    def test_the_slow_reading_sees_a_footswitch_before_hx_edit_does(self):
        world = self.ready(12)
        epoch = world.metro.epoch
        world.floor.load(3)
        self.assertEqual((world.later(6)['state'], world.metro.view()['own']), ('reading', None))
        self.assertFalse(world.metro.ask({'epoch': epoch, 'to': 5}))
        self.assertFalse(world.ask(5))
        world.load('0:6')                                                       # (then HX Edit notices)
        self.assertEqual((world.later()['own'], world.floor.words()), (fm.values(3), []))

    def test_refused_while_loading_with_the_same_count_is_tried_again(self):
        world = self.ready(12, 4)
        world.floor.script = [None, 'loading']
        world.ask(5)
        world.later()
        self.assertEqual((world.floor.values[238], world.floor.words(), world.marks), (5, [4 << 8 | 5] * 2, ['0:5']))

    def test_a_change_not_yet_begun_leaves_nothing_busy(self):
        world = self.ready(12)
        world.ask(5)
        world.floor.load(9)
        world.load('0:6')
        self.assertFalse(world.metro.view()['busy'])
        self.assertEqual((world.later()['own'], world.floor.words()), (fm.values(9), []))


class FollowTests(unittest.TestCase):
    """HX Edit behind the Floor: never the new preset's values, nor a change of them, under the old preset's name."""

    def ready(self, number=12):
        world = World(Floor(number))
        world.at, world.loads = 3, 0
        world.metro.look({'do': 'open'})
        self.state(world)
        world.later()
        return world

    def state(self, world, key='0:5', at=None, loads=None):
        world.at, world.loads = world.at if at is None else at, world.loads if loads is None else loads
        setlist, number = map(int, key.split(':'))
        world.metro.note({'type': 'focusState', 'state': {'preset': {'setlist': setlist, 'number': number}, 'undoAt': world.at,
                                                          'undo': True, 'loads': world.loads}})

    def locked(self, world, seconds):
        for _ in range(int(seconds * 2)):
            view = world.later(.5)
            self.assertEqual((view['state'], view['own'], world.ask(5)), ('reading', None, False))

    def test_a_footswitch_is_waited_for_until_hx_edit_follows(self):
        for moved in (False, True):                                  # (True: a knob turned before the footswitch)
            world = self.ready()
            if moved:
                self.state(world, at=4)
            world.floor.load(9)
            world.metro.ask_again()
            self.locked(world, 4.6)
            self.state(world, '0:6', loads=1)
            self.assertEqual(world.later()['own'], fm.values(9))
            self.assertTrue(world.ask(5))
            world.later()
            self.assertEqual((world.floor.words(), world.marks), ([1 << 8 | 5], ['0:6']))

    def test_hx_edit_that_never_follows_stays_locked(self):
        world = self.ready()
        world.floor.load(9)
        world.metro.ask_again()
        self.locked(world, 40)
        self.state(world, at=4)                                       # (an edit in HX Edit now explains nothing)
        self.locked(world, 20)

    def test_the_same_preset_loaded_again_on_the_floor(self):
        world = self.ready()
        world.floor.load(12)
        self.state(world, loads=1)
        self.assertEqual(world.later(3)['own'], fm.values(12))
        self.assertTrue(world.ask(5))

    def test_a_whole_preset_hx_edit_sent_is_no_other_preset(self):
        world = self.ready()
        self.state(world, at=4)
        world.floor.load(12)
        world.metro.ask_again()
        self.assertEqual(world.later(12)['own'], fm.values(12))
        # ... and one not read before the next preset holds nothing up
        world = self.ready()
        world.floor.load(12)
        self.state(world, at=4)
        world.floor.load(9)
        self.state(world, '0:6', loads=1)
        self.assertEqual(world.later()['own'], fm.values(9))

    def test_two_presets_on_while_hx_edit_is_at_the_first(self):
        world = self.ready()
        world.floor.load(3)
        world.floor.load(9)
        self.state(world, '0:6', loads=1)
        self.locked(world, 4)
        self.state(world, '0:7', loads=2)
        self.assertEqual(world.later()['own'], fm.values(9))
        # HX Edit that went straight to the last one is waited for once, not for ever
        world.floor.load(3)
        world.floor.load(6)
        self.state(world, '0:9', loads=3)
        self.assertEqual(world.later(10)['own'], fm.values(6))

    def test_quick_arrows_that_leave_hx_edit_on_another_preset(self):
        # (live 2026-12-28: HX Edit stayed on 055, the Floor on 054)
        world = self.ready()
        for number in (6, 7, 6, 5):
            world.metro.asked(number)
            world.floor.load(9)
        self.state(world, '0:6', loads=1)
        self.locked(world, 40)
        self.state(world, '0:5', loads=2)
        self.assertEqual(world.later()['own'], fm.values(9))

    def test_a_footswitch_after_the_arrows_is_still_waited_for(self):
        world = self.ready()
        world.metro.asked(6)
        world.floor.load(3)
        world.floor.load(9)
        self.state(world, '0:6', loads=1)
        self.locked(world, 4.6)
        self.state(world, '0:7', loads=2)
        self.assertEqual(world.later(10)['own'], fm.values(9))

    def test_a_preset_the_floor_did_not_take_locks_nothing(self):
        world = self.ready()
        world.metro.asked(6)
        world.metro.ask_again()
        self.assertEqual(world.later()['own'], fm.values(12))
        self.assertTrue(world.ask(5))
        world.later(10)
        world.floor.load(9)                                            # (a footswitch, long after)
        self.state(world, '0:8', loads=1)
        self.assertEqual(world.later()['own'], fm.values(9))

    def test_a_second_word_about_the_same_preset_keeps_what_is_shown(self):
        world = self.ready()
        world.floor.load(9)
        self.state(world, '0:6', loads=1)
        world.later()
        epoch, read = world.metro.epoch, len(world.floor.number_requests())
        world.views.clear()
        world.load('0:6')
        self.assertEqual(world.later()['own'], fm.values(9))
        self.assertEqual((world.views, world.metro.epoch), ([], epoch))
        self.assertGreater(len(world.floor.number_requests()), read)    # (read again all the same)

    def test_the_launcher_and_the_script_say_it(self):
        source, script = text('start-hx-edit-nam.pyw'), text('focus_view.js')
        self.assertLess(source.index('metronome.asked(number)'), source.index('nam_level.load_preset(number)'))
        self.assertIn('state.loads = loads;', script)
        self.assertLess(script.index("if (name === 'EditBuffer_DevicePresetChanged'"), script.index('loads++;'))


class ThreadTests(unittest.TestCase):
    def test_the_thread_ends_with_hx_edit(self):
        floor = Floor(6)
        world = World(floor)
        world.metro.clock = world.changes.clock = __import__('time').monotonic
        world.metro.sleep = lambda s: None
        world.metro.ask_again()
        done = threading.Event()
        world.metro.on_show = lambda view: done.set() if view and view['now'] else None
        thread = threading.Thread(target=world.metro.run, daemon=True)
        thread.start()
        self.assertTrue(done.wait(5))
        world.changes.detached.set()
        thread.join(3)
        self.assertFalse(thread.is_alive())


class WiringTests(unittest.TestCase):
    def test_the_launchers_own_lines_run(self):
        # the block that makes it and the request branch, run as they are written
        import textwrap
        source = text('start-hx-edit-nam.pyw').replace('\r\n', '\n')
        make = source[source.index('            if settings_change is not None:\n                import floor_metronome'):]
        make = textwrap.dedent(make[:make.index('            if (workbench is not None and FLOOR_SETTINGS_READ')])
        pane = source[source.index('            def metronome_pane():'):source.index('            def workbench_mode(')]
        branch = source[source.index("                elif name in ('metronome', 'metronomeView'):"):]
        branch = branch[:branch.index('                elif ', 20)].replace('elif', 'if', 1)
        world = World(Floor(6))
        shown, posted, started = [], [], []
        class Made(fm.Metronome):
            def start(self):
                started.append(self)
                return self
        space = {'settings_change': world.changes, 'FLOOR_SETTINGS_READ': world.reading, 'trace': lambda line: None, 'metronome': None,
                 'floor_panes': lambda: [SimpleNamespace(show_metronome=shown.append)], 'detached': threading.Event(),
                 'nam_catalog': SimpleNamespace(load_settings=lambda: {}), 'script': SimpleNamespace(post=posted.append),
                 'focus_on': [False], 'workbench_on': [True]}
        real, fm.Metronome = fm.Metronome, Made
        try:
            exec(textwrap.dedent(pane) + '\n' + make, space)
        finally:
            fm.Metronome = real
        made = space['metronome']
        self.assertEqual((started, made.shown), ([made], 'workbench'))
        made.clock, made.sleep = lambda: world.now, world.sleep
        made.note({'type': 'presetRound', 'kind': 'loaded', 'key': '0:5'})
        world.metro = made
        world.later()
        self.assertEqual(shown[-1]['now'], {'beats': 4, 'accent': True})
        def ask(name, value, on=True):
            exec(textwrap.dedent(branch), dict(space, name=name, value=value, shown=on))
        ask('metronomeView', {'do': 'open'})
        self.assertTrue(made.open)
        ask('metronome', {'epoch': made.epoch, 'to': 9}, on=False)
        world.later()
        self.assertEqual(world.floor.values[238], 6)
        ask('metronome', {'epoch': made.epoch, 'to': 9})
        world.later()
        self.assertEqual((world.floor.values[238], posted),
                         (9, [{'type': 'focusCommand', 'payload': {'action': 'markMetronome', 'key': '0:5'}}]))

    def test_the_launcher(self):
        source = text('start-hx-edit-nam.pyw')
        self.assertIn('if floor_metronome.supported(FLOOR_SETTINGS_READ):', source)
        self.assertIn("(metronome.ask if name == 'metronome' else metronome.look)(value)", source)
        self.assertIn('if metronome is not None and shown:', source)
        self.assertIn("'payload': {'action': 'markMetronome', 'key': key}", source)
        self.assertIn('floor_metronome.marks_on(nam_catalog.load_settings())', source)
        self.assertTrue(fm.marks_on({}) and fm.marks_on(None) and not fm.marks_on({'metronomeMarksPreset': False}))

    def test_the_files_go_with_the_app(self):
        self.assertIn("'floor_metronome.py', 'metronome.js'", text('build-windows.py'))
        for page in ('workbench.html', 'focus_view.html'):
            source = text(page)
            self.assertIn('<script src="metronome.js"></script>', source)
            self.assertLess(source.index('src="pane_controls.js"'), source.index('src="metronome.js"'))
            self.assertIn("else if (message.type === 'metronome') { metro.set(message.metronome); return; }", source)

    def test_a_reading_while_the_tile_is_closed_leaves_the_blocks_knobs(self):
        # (a knob held while the metronome's answer comes: the deck is made again only when it was the metronome's)
        source = text('focus_view.html')
        made = source[source.index('const metro = Metronome.Controls('):source.index("let metroAt = '';")]
        self.assertIn("if (!metro.open && shownKey.startsWith('metro')) {", made)
        self.assertEqual(made.count("shownKey = ''"), 1)

    def test_a_pane_that_comes_up_later_gets_the_view(self):
        from focus_view import FocusView
        written = []
        view = FocusView.__new__(FocusView)
        view.page_ready, view.metronome = False, None
        view._write = lambda prefix, value: written.append((prefix, value))
        view._handle('metronome', {'epoch': 1})
        self.assertEqual((written, view.metronome), ([], {'epoch': 1}))
        view.page_ready = True
        view._handle('metronome', None)
        self.assertEqual(written, [('P', {'type': 'metronome', 'metronome': None})])



@unittest.skipUnless(NODE, 'node is not installed')
class SaveTests(unittest.TestCase):
    """HX Edit saves only a preset whose own changed state is on, and the values' dot stays until it has saved."""
    # HX Edit as far as it matters here: its changed byte, undo position, saves, and what each of its actions does to them
    HX = """
      const said = [], send = m => said.push(m.event);
      const hx = {flag: false, at: 4, saves: 0, stored: 0};
      const editor = {isNull: () => false, add: () => ({readS32: () => hx.at})};
      const toneView = {savedAt: () => hx.saves}, header = {preset: {setlist: 0, number: 5}};
      const targetBinding = {setChanged: () => (hx.flag = true), isChanged: () => hx.flag};
      let changed = false;
      const save = () => { if (hx.flag) { hx.flag = false; hx.saves++; hx.stored++; } };      // (off: dropped without a word)
      const mark = (key = '0:5') => metronomeMarkCommand({key});
      const read = () => { const state = {preset: header.preset, undoAt: hx.at, changed: hx.flag}; metronomeMarkFollow(state); return state.metronomeUnsaved; };
    """

    def run_mark(self, steps):
        source = text('focus_view.js')
        rule = source[source.index('function focusMetronomeMark('):]
        code = source[source.index('  let metronomeMark = null;'):source.index("  // The page's Undo / Redo of an alone mark")]
        return run_js_source(rule[:rule.index('\n}') + 2] + self.HX + code + 'const out = [];' + steps, '[out, hx.stored, hx.at, said]')

    def test_a_metronome_change_alone_is_saved_and_the_dot_goes_only_then(self):
        found = self.run_mark("out.push(read()); mark(); out.push(read(), read()); save(); out.push(read()); save();")
        self.assertEqual(found, [[False, True, True, False], 1, 4, ['marked', 'saved']])      # (no undo step: still at 4)

    def test_hx_edits_undo_does_not_lose_the_values(self):
        # (the knob's step kept "not changed"; its Undo puts that back)
        found = self.run_mark("hx.at = 5; mark(); read(); hx.at = 4; hx.flag = false; out.push(read(), hx.flag); save(); out.push(read());")
        self.assertEqual(found, [[True, True, False], 1, 4, ['marked', 'again', 'saved']])

    def test_a_save_and_an_undo_between_two_readings(self):
        found = self.run_mark("hx.at = 5; mark(); save(); hx.at = 4; out.push(read(), hx.flag);")
        self.assertEqual(found, [[False, False], 1, 4, ['marked', 'saved']])

    def test_a_change_after_a_save_is_unsaved_again(self):
        found = self.run_mark("mark(); save(); mark(); out.push(read()); save(); out.push(read());")
        self.assertEqual(found, [[True, False], 2, 4, ['marked', 'marked', 'saved']])

    def test_another_preset_and_the_same_one_again_have_nothing_unsaved(self):
        found = self.run_mark("mark(); header.preset = {setlist: 0, number: 6}; hx.flag = false; out.push(read(), hx.flag);"
                              " mark('0:5'); out.push(read(), hx.flag);"           # (a mark for the preset before)
                              " mark('0:6'); hx.flag = false; out.push(read(), hx.flag);")      # (loaded again)
        self.assertEqual(found, [[False] * 6, 0, 4, ['marked', 'other', 'skipped', 'marked', 'saved']])

    def test_what_cannot_be_read_keeps_the_dot(self):
        found = self.run_mark("mark(); header.preset = null; hx.flag = false; out.push(read()); hx.flag = null;"
                              " header.preset = {setlist: 0, number: 5}; out.push(read());")
        self.assertEqual(found[0], [True, True])

    def test_the_mark_adds_no_undo_step(self):
        source = text('focus_view.js')
        body = source[source.index('  function metronomeMarkCommand(command) {'):source.index("  // The page's Undo / Redo of an alone mark")]
        for other in ('lookMark', 'markChanged', 'clearUndo', 'setValue', 'recordFloor'):
            self.assertNotIn(other, body)
        self.assertLess(source.index('state.changed = targetBinding.isChanged(editor)'), source.index('      metronomeMarkFollow(state);'))

    def test_the_binding_asks_and_sets_hx_edits_own_state(self):
        source = text('target_binding.js')
        code = source[source.index('  function isChanged(editor) {'):source.index('  function clearUndo(editor) {')]
        world = """
          const calls = []; let ready = true, flag = 0;
          const fail = m => { throw new Error(m); }, editorReady = () => ready;
          const editorEntry = (e, slot, rva) => slot.toString(16) + ':' + rva.toString(16);
          function NativeFunction(entry, result, takes) { return (...a) => { calls.push([entry, a.slice(1)]);
            if (entry === '60:517880') flag = a[1]; else return 0x7a3c00 | flag; }; }
        """
        found = run_js_source(world + code + "const out = [isChanged(1), setChanged(1), isChanged(1)]; ready = false; out.push(isChanged(1));"
                              " try { setChanged(1); } catch (e) { out.push(e.message); }", '[out, calls]')
        self.assertEqual(found, [[False, True, True, None, 'no editor'],
                                 [['5c:511c80', []], ['60:517880', [1]], ['5c:511c80', []], ['5c:511c80', []]]])


@unittest.skipUnless(NODE, 'node is not installed')
class PageTests(unittest.TestCase):
    """metronome.js: its words and what its knobs send."""
    WORLD = "const window = {}, sent = [], catalog = {controls: {}}, state = {values: {}}, ask = (...a) => sent.push(['ask', ...a]);\n"

    def run_page(self, before, expression):
        return run_js_source(self.WORLD + text('pane_controls.js').replace("'use strict';", '') + '\n'
                             + text('metronome.js').replace("'use strict';", '') + '\nconst M = window.Metronome;\n' + before, expression)

    @staticmethod
    def view(number=0, per=1, **more):
        return {**World(Floor(number, per)).later(), **more}

    def test_the_tile_says_whose_values_are_in_force(self):
        views = [self.view(12), self.view(0), self.view(12, 0), self.view(255), self.view(0, state='reading', source=None, now=None), None]
        found = self.run_page(f'const V = {json.dumps(views)};', 'V.map(v => { const t = M.tileView(v); return t && [t.beats, t.accent, t.whose === M.WORDS.preset, t.whose === M.WORDS.global]; })')
        self.assertEqual(found, [['7', True, True, False], ['4', True, False, True], ['4', True, False, True], ['4', True, False, True],
                                 [found[4][0], False, False, False], None])

    def test_the_lines_and_the_button(self):
        views = [self.view(12), self.view(0), self.view(12, 0), self.view(255), self.view(12, said='notSent'), self.view(12, metronome=False)]
        found = self.run_page(f'const V = {json.dumps(views)}, W = M.WORDS, name = w => Object.keys(W).find(k => W[k] === w) || w;',
                              'V.map(v => { const p = M.panelView(v); return [p.locked, p.button && p.button.do, p.lines.map(l => name(l.words)), p.small.map(name)]; })')
        always = ['undo', 'copies']
        self.assertEqual(found[0], [False, 'global', ['own'], always])
        self.assertEqual(found[1], [False, None, ['shared'], always])
        self.assertEqual(found[2], [True, 'perPreset', ['off', 'This preset has its own, 7 beats, accent on, for when Per Preset is on.'], always])
        self.assertEqual(found[3], [True, None, ['newer'], always])
        self.assertEqual(found[4][2], ['own', 'Not changed: the Floor or HX Edit was busy. Try again.'])
        self.assertEqual(found[5][2], ['own', 'silent'])
        self.assertIn('Exports, copies and backups do not hold these values yet.', text('metronome.js'))

    def test_every_end_has_words(self):
        source = text('floor_metronome.py')
        words = self.run_page('', '[Object.keys(M.WORDS.said), Object.keys(M.WORDS.turning)]')
        self.assertEqual(set(words[0]), {'floorChanged', 'kept', 'refused', 'unknown', 'notSent'})
        self.assertIn("('floorChanged', 'kept', 'refused', 'unknown') else 'notSent'", source)
        self.assertEqual(set(words[1]), {'sending', 'notSent', 'refused', 'kept', 'floorChanged', 'unknown'})

    CONTROLS = "const got = [], c = M.Controls((...a) => got.push(a), () => {}); c.set(V);"

    def test_a_drag_sends_its_end_only_with_the_accent_in_force(self):
        found = self.run_page(f'const V = {json.dumps(self.view(0))};' + self.CONTROLS +
                              "setValue(c.block, 'metronome:beats', 4, 'begin'); setValue(c.block, 'metronome:beats', 6, 'move');"
                              " const during = [text(c.params()[0]), got.length]; setValue(c.block, 'metronome:beats', 7, 'end');",
                              '[during, got, sent, text(c.params()[0])]')
        self.assertEqual(found, [['6', 0], [['metronome', {'epoch': 1, 'to': 12}]], [], '7'])      # (never a block's "set")

    def test_a_knob_held_over_a_preset_change_sends_nothing(self):
        for state in ({}, {'state': 'reading', 'source': None, 'now': None}):
            other = self.view(12, epoch=2, **state)
            found = self.run_page(f'const V = {json.dumps(self.view(0))}, O = {json.dumps(other)};' + self.CONTROLS +
                                  "const old = c.block, key = c.key(); setValue(old, 'metronome:beats', 4, 'begin'); setValue(old, 'metronome:beats', 9, 'move');"
                                  " c.set(O); const again = key !== c.key() && old !== c.block;"      # (the page makes its knobs again)
                                  " setValue(old, 'metronome:beats', 10, 'move'); setValue(old, 'metronome:beats', 11, 'end');"
                                  " setValue(old, 'metronome:accent', false, 'single'); c.press('global', 1);",
                                  "[again, got, valueOf('metronome:beats') ?? null]")
            self.assertEqual(found, [True, [], None if state else 7])

    def test_the_new_presets_own_drag_goes_while_an_old_keys_last_step_comes(self):
        found = self.run_page(f'const V = {json.dumps(self.view(0))}, O = {json.dumps(self.view(12, epoch=2))};' + self.CONTROLS +
                              "const old = c.block; setValue(old, 'metronome:beats', 5, 'begin'); c.set(O);"
                              " setValue(c.block, 'metronome:beats', 7, 'begin'); setValue(old, 'metronome:beats', 5, 'end');"
                              " setValue(c.block, 'metronome:beats', 8, 'end');", 'got')
        self.assertEqual(found, [['metronome', {'epoch': 2, 'to': fm.code(8, True)}]])

    def test_back_to_where_it_was_sends_nothing(self):
        found = self.run_page(f'const V = {json.dumps(self.view(0))};' + self.CONTROLS +
                              "setValue(c.block, 'metronome:beats', 4, 'begin'); setValue(c.block, 'metronome:beats', 4, 'end');", 'got')
        self.assertEqual(found, [])

    def test_locked_controls_send_nothing(self):
        for view in (self.view(12, 0), self.view(255)):
            found = self.run_page(f'const V = {json.dumps(view)};' + self.CONTROLS + "setValue(c.block, 'metronome:accent', false, 'single');", 'got')
            self.assertEqual(found, [])

    def test_the_floors_answer_replaces_what_the_hand_set(self):
        busy, after = self.view(0, busy=True), self.view(0, said='notSent')
        found = self.run_page(f'const V = {json.dumps(self.view(0))}, B = {json.dumps(busy)}, A = {json.dumps(after)};' + self.CONTROLS +
                              "setValue(c.block, 'metronome:beats', 7, 'end'); const seen = []; c.set(B); seen.push(valueOf('metronome:beats'));"
                              " c.set(A); seen.push(valueOf('metronome:beats'));", 'seen')
        self.assertEqual(found, [7, 4])

    def test_a_block_value_is_untouched_by_the_metronome(self):
        found = self.run_page(f'const V = {json.dumps(self.view(0))};' + self.CONTROLS + "state.values.Drive = .5;"
                              " setValue({dsp: 0, id: 'block1'}, 'Drive', .6, 'single');", "[sent, got]")
        self.assertEqual(found, [[['ask', 'set', {'dsp': 0, 'id': 'block1', 'key': 'Drive', 'value': .6, 'phase': 'single'}]], []])


if __name__ == '__main__':
    unittest.main()
