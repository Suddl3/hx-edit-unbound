"""Changing a Floor setting from the Floor settings page (floor_settings_change.py, floor_settings_live.js, docs/FLOOR-SETTINGS.md
"Changing a setting"). A stand-in for floor_settings_live.js's exports in front of a stand-in Floor; the script itself is
checked by floor_settings_live_probe.cjs against a fake HX Edit; the page's words and states in node. No Floor, no USB,
no HX Edit. The values are the list's stock defaults with a few made-up changes, never anyone's own settings."""
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
import unittest

import msgpack

import floor_settings
import floor_settings_change as fsc
from floor_settings import MAGIC, Reading
from floor_settings_change import Changes

ROOT = Path(__file__).resolve().parents[1] / 'src'
NODE = shutil.which('node')
LISTING = floor_settings.load_list()
ROWS = {row['id']: row for row in LISTING['settings']}
WHEN = datetime(2026, 12, 16, 9, 5)
OWN_MARKER = MAGIC << 20 | 1 << 4 | 1 << 7 | 1 << 12          # a build that declares 61, 74 and 122
BOOLS = {row['id'] for row in LISTING['settings'] if row.get('type') == 'bool'}


def stock_values(**changed):
    """The list's defaults, as the Floor's 85 answer gives them (on / off settings as true / false), then the changes."""
    values = {sid: 0 for sid in list(range(150, 165)) + list(range(137))}
    for row in LISTING['settings']:
        values[row['id']] = bool(row['default']) if row['id'] in BOOLS else row['default']
    values[57] = 0
    values.update({int(k[1:]): v for k, v in changed.items()})
    return values


def reading(values=None, feat=()):
    found = Reading(now=lambda: WHEN)
    found.state, found.values, found.feat, found.at = 'read', values if values is not None else stock_values(), feat, WHEN
    return found


class FakeFloor:
    """floor_settings_live.js's exports in front of a stand-in Floor: floor_setting_status and floor_setting_request
    (command, id, value) as frida hands them over. A read answers {119: value} as msgpack (as HX Edit's encoder writes
    it back); a write stores the value, as the Floor does, unless told otherwise.
      refuse_write: the Floor's error code for a write     keep: the Floor answers a write but keeps its value
      after_write: what every request after the write gets (an answer dict, or 'hang' / 'raise')
      status: the status answer        refusals: answers to give first, one per request (e.g. busy)
      change_on_floor: {id: value} put on the Floor before the first read (turned on the Floor meanwhile)
      read_as: a function value -> the value a read gives (a wrong type)"""

    def __init__(self, values, **behaviour):
        self.values = dict(values)
        self.calls, self.sent = [], []
        self.refuse_write = behaviour.get('refuse_write')
        self.keep = behaviour.get('keep', False)
        self.after_write = behaviour.get('after_write')
        self.status_answer = behaviour.get('status', {'ready': True})
        self.refusals = list(behaviour.get('refusals', ()))
        self.change_on_floor = dict(behaviour.get('change_on_floor', {}))
        self.read_as = behaviour.get('read_as')
        self.written = False
        self.release = threading.Event()

    def __call__(self, name, *args):
        self.calls.append((name, *args))
        if name == 'floor_setting_status':
            return dict(self.status_answer)
        assert name == 'floor_setting_request', name
        command, sid, value = args
        if self.refusals:
            return self.refusals.pop(0)
        if self.written and self.after_write is not None:
            if self.after_write == 'hang':
                self.release.wait(5)
                return {'rc': 0, 'nil': True}
            if self.after_write == 'raise':
                raise RuntimeError('script destroyed')
            self.sent.append((command, sid, value))
            return dict(self.after_write)
        self.sent.append((command, sid, value))
        if command == fsc.READ:
            if self.change_on_floor:
                self.values.update(self.change_on_floor)
                self.change_on_floor = {}
            got = self.values.get(sid)
            if self.read_as is not None:
                got = self.read_as(got)
            return {'rc': 0, 'result': msgpack.packb({119: got}).hex()}
        if command == fsc.WRITE:
            self.written = True
            if self.refuse_write is not None:
                return {'rc': self.refuse_write}
            if not self.keep:
                self.values[sid] = value
            return {'rc': 0, 'nil': True}
        raise AssertionError(f'command {command} reached the Floor')


def changes(floor, values=None, *, lines=None, installed=True, job_lock=None, **more):
    made = Changes(reading(values if values is not None else floor.values, more.pop('feat', ())), floor,
                   listing=LISTING, job_lock=job_lock, trace=(lines.append if lines is not None else None),
                   run=lambda work: work(), sleep=lambda s: None, **more)
    if installed:
        made.note({'type': 'floorSettingsLive', 'event': 'ready'})
    return made


def rows_of(view):
    return {row['id']: row for cat in view['categories'] for page in cat['pages'] for row in page['rows']}


def writes(floor):
    return [s for s in floor.sent if s[0] == fsc.WRITE]


class FlowTests(unittest.TestCase):
    """The four steps: checked here, read, written once, read again."""

    def test_a_change_goes_and_the_row_shows_the_floors_value(self):
        floor, lines = FakeFloor(stock_values()), []
        made = changes(floor, lines=lines)
        self.assertTrue(made.ask({'id': 127, 'to': 0, 'from': 1}))               # Auto Impedance: First Enabled -> First Block
        self.assertEqual(floor.sent, [(24, 127, None), (25, 127, 0), (24, 127, None)])
        self.assertEqual((made.values[127], made.said[127]), (0, {'state': 'changed', 'was': 1}))
        row = rows_of(floor_settings.page_view(reading(floor.values), change=made, listing=LISTING))[127]
        self.assertEqual((row['value'], row['changed'], row['at'], row['said']), ('First Block', True, 0, {'state': 'changed', 'was': 1}))
        self.assertEqual(lines[-1]['type'], 'floorSettingsChange')
        self.assertEqual(set(lines[-1]), {'type', 'id', 'end', 'ms'})            # (never a value)
        self.assertEqual((lines[-1]['id'], lines[-1]['end']), (127, 'changed'))
        self.assertFalse(made.busy)

    def test_an_on_off_setting_goes_as_true_or_false(self):
        floor = FakeFloor(stock_values())
        made = changes(floor)
        self.assertTrue(made.ask({'id': 27, 'to': 1, 'from': 0}))                # Preset Numbering
        self.assertEqual(writes(floor), [(25, 27, True)])
        self.assertIs(made.values[27], True)
        self.assertEqual(made.said[27], {'state': 'changed', 'was': 0})

    def test_put_back_is_the_same_four_steps_with_the_old_value(self):
        floor = FakeFloor(stock_values())
        made = changes(floor)
        made.ask({'id': 18, 'to': 3, 'from': 0})
        made.ask({'id': 18, 'to': 0, 'from': 3})
        self.assertEqual(floor.sent[3:], [(24, 18, None), (25, 18, 0), (24, 18, None)])
        self.assertEqual((made.values[18], made.said[18]), (0, {'state': 'changed', 'was': 3}))

    def test_changed_on_the_floor_meanwhile_sends_nothing(self):
        floor = FakeFloor(stock_values(), change_on_floor={18: 5})
        made = changes(floor)
        made.ask({'id': 18, 'to': 3, 'from': 0})
        self.assertEqual(floor.sent, [(24, 18, None)])
        self.assertEqual((made.values[18], made.said[18]), (5, {'state': 'floorChanged'}))
        row = rows_of(floor_settings.page_view(reading(), change=made, listing=LISTING))[18]
        self.assertEqual((row['value'], row['at']), ('Snap/Stomp', 5))
        # (the next pick starts from what the Floor said)
        self.assertFalse(made.ask({'id': 18, 'to': 3, 'from': 0}))
        self.assertTrue(made.ask({'id': 18, 'to': 3, 'from': 5}))

    def test_the_wrong_type_from_the_floor_sends_nothing(self):
        floor = FakeFloor(stock_values(), read_as=lambda v: int(v) if isinstance(v, bool) else v)
        made = changes(floor)
        made.ask({'id': 27, 'to': 1, 'from': 0})                                 # the Floor says 0, not false
        self.assertEqual(floor.sent, [(24, 27, None)])
        self.assertEqual(made.said[27], {'state': 'floorChanged'})
        row = rows_of(floor_settings.page_view(reading(), change=made, listing=LISTING))[27]
        self.assertNotIn('choices', row)                                         # (read only: its type is not the list's)

    def test_the_wrong_type_after_the_write_is_kept_not_changed(self):
        floor = FakeFloor(stock_values())
        made = changes(floor)
        floor.read_as = None
        original = floor.__call__

        def odd(name, *args):
            answer = original(name, *args)
            if floor.written and name == 'floor_setting_request' and args[0] == 24:
                answer = {'rc': 0, 'result': msgpack.packb({119: 1}).hex()}      # 1, not true
            return answer
        made.exports = odd
        made.ask({'id': 27, 'to': 1, 'from': 0})
        self.assertEqual(made.said[27], {'state': 'kept'})
        self.assertEqual(made.values[27], 1)

    def test_a_refused_write_shows_the_floors_value(self):
        floor = FakeFloor(stock_values(), refuse_write=-4)
        made = changes(floor)
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual(floor.sent, [(24, 136, None), (25, 136, 1), (24, 136, None)])
        self.assertEqual((made.values[136], made.said[136]['state']), (0, 'refused'))
        self.assertEqual(len(writes(floor)), 1)

    def test_an_error_answer_without_a_code_is_a_refusal(self):
        floor = FakeFloor(stock_values(), refuse_write=-1000)
        made = changes(floor)
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual(made.said[136]['state'], 'refused')

    def test_the_floor_keeping_its_own_value(self):
        floor = FakeFloor(stock_values(), keep=True)
        made = changes(floor)
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual((made.values[136], made.said[136]), (0, {'state': 'kept'}))

    def test_no_answer_after_the_write_is_not_known_and_the_row_takes_no_more(self):
        for after in ({'rc': -28, 'local': 'no answer from the Floor in 5 s'}, {'rc': 0, 'nil': True}, 'raise'):
            with self.subTest(after=after):
                floor = FakeFloor(stock_values(), after_write=after)
                made, lines = changes(floor), []
                made._trace = lines.append
                made.ask({'id': 136, 'to': 1, 'from': 0})
                self.assertEqual(made.said[136], {'state': 'unknown'})
                self.assertIn(136, made.locked)
                self.assertEqual(len(writes(floor)), 1)
                self.assertTrue(lines[-1]['end'].startswith('unknown'))
                self.assertFalse(made.ask({'id': 136, 'to': 0, 'from': 0}))
                self.assertFalse(made.ask({'id': 136, 'to': 1, 'from': 0}))
                row = rows_of(floor_settings.page_view(reading(), change=made, listing=LISTING))[136]
                self.assertTrue(row['locked'])
                self.assertNotIn('choices', row)

    def test_the_write_itself_without_an_answer_is_not_known(self):
        for answer in ({'rc': -28, 'local': 'no answer from the Floor in 5 s'}, {'rc': -25}, {'rc': -19}, {'rc': -2000}):
            with self.subTest(answer=answer):
                floor = FakeFloor(stock_values())
                original = floor.__call__

                def silent(name, *args):
                    if name == 'floor_setting_request' and args[0] == 25:
                        floor.sent.append(args)
                        floor.written = True
                        return dict(answer)
                    return original(name, *args)
                made = changes(floor)
                made.exports = silent
                made.ask({'id': 136, 'to': 1, 'from': 0})
                self.assertEqual(made.said[136], {'state': 'unknown'})
                self.assertEqual(len(writes(floor)), 1)

    def test_the_link_closing_after_the_write(self):
        floor = FakeFloor(stock_values(), after_write={'refused': 'not-ready', 'why': 'not-connected'})
        made = changes(floor)
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual(made.said[136], {'state': 'unknown'})
        self.assertEqual(len(writes(floor)), 1)

    def test_a_call_that_never_comes_back_stops_everything(self):
        floor = FakeFloor(stock_values(), after_write='hang')
        made = changes(floor, call_timeout=0.2)
        made.ask({'id': 136, 'to': 1, 'from': 0})
        floor.release.set()
        self.assertEqual(made.said[136], {'state': 'unknown'})
        self.assertTrue(made.stuck)
        self.assertFalse(made.offered)
        before = len(floor.calls)
        self.assertFalse(made.ask({'id': 18, 'to': 3, 'from': 0}))
        self.assertEqual(len(floor.calls), before)

    def test_busy_or_not_connected_sends_nothing(self):
        cases = [({'status': {'ready': False, 'why': 'hx-edit'}}, 'hx-edit'),
                 ({'status': {'ready': False, 'why': 'not-connected'}}, 'not-connected'),
                 ({'status': {'ready': False, 'why': 'backup', 'backup': 40}}, 'backup'),
                 ({'refusals': [{'refused': 'busy', 'why': 'hx-edit'}] * 1000}, 'busy'),
                 ({'refusals': [{'refused': 'busy', 'why': 'backup'}]}, 'backup'),
                 ({'refusals': [{'refused': 'busy', 'why': 'link'}] * 1000}, 'link'),
                 ({'refusals': [{'refused': 'not-ready', 'why': 'transport-changed'}]}, 'transport-changed'),
                 ({'refusals': [{'rc': -28, 'local': 'no answer'}]}, 'no-answer'),
                 ({'refusals': [{'rc': 0, 'result': 'c1'}]}, 'unreadable'),
                 ({'refusals': [{'rc': 0, 'result': msgpack.packb({118: 5, 119: 0}).hex()}]}, 'unreadable')]
        for behaviour, why in cases:
            with self.subTest(why=why):
                floor = FakeFloor(stock_values(), **behaviour)
                clock = [0.0]
                made = changes(floor, clock=lambda: clock[0], idle_wait=0.5)
                made.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
                made.ask({'id': 136, 'to': 1, 'from': 0})
                self.assertEqual(made.said[136], {'state': 'notSent', 'why': why})
                self.assertEqual(writes(floor), [])
                self.assertNotIn(136, made.locked)

    def test_hx_edit_busy_for_a_moment_is_waited_for(self):
        floor = FakeFloor(stock_values(), refusals=[{'refused': 'busy', 'why': 'hx-edit'}] * 3)
        made = changes(floor)
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual(made.said[136]['state'], 'changed')

    def test_a_refusal_of_the_write_is_not_sent_and_tried_again_only_when_busy(self):
        floor = FakeFloor(stock_values())
        original = floor.__call__
        answers = [{'refused': 'busy', 'why': 'hx-edit'}, {'refused': 'busy', 'why': 'hx-edit'}]

        def busy_write(name, *args):
            if name == 'floor_setting_request' and args[0] == 25 and answers:
                floor.calls.append((name, *args))
                return answers.pop(0)
            return original(name, *args)
        made = changes(floor)
        made.exports = busy_write
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual(len(writes(floor)), 1)                                  # (the two refusals sent nothing)
        self.assertEqual(made.writes, 1)
        self.assertEqual(made.said[136]['state'], 'changed')
        # a refusal that is not busy: not sent, not tried again
        floor = FakeFloor(stock_values())
        original2 = floor.__call__

        def gone(name, *args):
            if name == 'floor_setting_request' and args[0] == 25:
                floor.calls.append((name, *args))
                return {'refused': 'unavailable', 'why': 'fault'}
            return original2(name, *args)
        made = changes(floor)
        made.exports = gone
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertEqual(made.said[136], {'state': 'notSent', 'why': 'fault'})
        self.assertEqual(sum(1 for c in floor.calls if c[0] == 'floor_setting_request' and c[1] == 25), 1)

    def test_a_fault_once_the_write_was_handed_over_is_never_said_to_be_not_sent(self):
        # the script's fault after it called HX Edit's request; and a failure of this module's own after the write
        for how in ('script', 'own'):
            with self.subTest(how=how):
                floor = FakeFloor(stock_values())
                original = floor.__call__

                def faulty(name, *args):
                    if how == 'script' and name == 'floor_setting_request' and args[0] == 25:
                        floor.calls.append((name, *args))
                        return {'lost': True, 'why': 'fault'}
                    return original(name, *args)
                made = changes(floor)
                made.exports = faulty
                if how == 'own':
                    read, reads = made.read, []

                    def second_fails(sid, wait=None):
                        reads.append(sid)
                        if len(reads) == 2:
                            raise RuntimeError('made up')
                        return read(sid, wait)
                    made.read = second_fails
                made.ask({'id': 136, 'to': 1, 'from': 0})
                self.assertEqual(made.said[136], {'state': 'unknown'})
                self.assertIn(136, made.locked)
                self.assertIsNone(made.checked({'id': 136, 'to': 1, 'from': 0}))

    def test_the_write_is_sent_at_most_once_whatever_the_answer(self):
        answers = [{'rc': 0, 'nil': True}, {'rc': -4}, {'rc': -28}, {'rc': 0, 'result': 'zz'}, None, 'raise', {'rc': 0, 'result': 'c0'}]
        for answer in answers:
            with self.subTest(answer=answer):
                floor = FakeFloor(stock_values())
                original = floor.__call__

                def once(name, *args):
                    if name == 'floor_setting_request' and args[0] == 25:
                        floor.sent.append(args)
                        floor.written = True
                        if answer == 'raise':
                            raise RuntimeError('gone')
                        return answer
                    return original(name, *args)
                made = changes(floor)
                made.exports = once
                made.ask({'id': 136, 'to': 1, 'from': 0})
                self.assertEqual(len(writes(floor)), 1)

    def test_the_one_floor_job_lock_is_held_and_waited_for(self):
        lock = threading.Lock()
        floor = FakeFloor(stock_values())
        seen = []
        original = floor.__call__

        def watch(name, *args):
            seen.append(lock.locked())
            return original(name, *args)
        made = changes(floor, job_lock=lock, job_wait=0.05)
        made.exports = watch
        made.ask({'id': 136, 'to': 1, 'from': 0})
        self.assertTrue(seen and all(seen))
        self.assertFalse(lock.locked())
        with lock:                                                               # another Floor job has the link
            made.ask({'id': 136, 'to': 0, 'from': 1})
        self.assertEqual(made.said[136], {'state': 'notSent', 'why': 'job'})

    def test_one_change_at_a_time(self):
        floor = FakeFloor(stock_values())
        made = changes(floor)
        started = []
        made.run = lambda work: started.append(work)                            # (the first is still running)
        self.assertTrue(made.ask({'id': 136, 'to': 1, 'from': 0}))
        self.assertTrue(made.busy)
        view = floor_settings.page_view(reading(), change=made, listing=LISTING)
        self.assertTrue(view['changing'])
        self.assertEqual(rows_of(view)[136]['said'], {'state': 'sending'})
        self.assertFalse(made.ask({'id': 18, 'to': 3, 'from': 0}))
        self.assertEqual(made.said[18], {'state': 'notSent', 'why': 'serial'})
        started[0]()
        self.assertFalse(made.busy)
        self.assertEqual(made.said[136]['state'], 'changed')


class CheckTests(unittest.TestCase):
    """What never reaches the sender."""

    def test_only_24_and_25_can_leave(self):
        floor = FakeFloor(stock_values())
        made = changes(floor)
        for command in (0x13, 23, 26, 85, 86, 0x4f):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    made.request(command, 18, None)
        self.assertEqual(floor.sent, [])
        source = (ROOT / 'floor_settings_change.py').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r"self\.request\((\w+),", source)), {'WRITE', 'READ'})
        self.assertEqual(fsc.COMMANDS, (24, 25))

    def test_rows_not_ok_unknown_values_and_wrong_types_never_reach_the_sender(self):
        values = stock_values(i32=40, i18=3)
        values.pop(117)
        floor = FakeFloor(values)
        made = changes(floor, values=values)
        bad = [
            {'id': 8, 'to': 1, 'from': 0},            # Mic In 48V Phantom: never from a PC
            {'id': 31, 'to': 1, 'from': 0},           # Guitar In Pad: ask first, not offered
            {'id': 0, 'to': 0, 'from': 1},            # 1/4" Outputs: ask first
            {'id': 150, 'to': 20, 'from': 19},        # Mic In Low Cut: a float
            {'id': 153, 'to': 1, 'from': 0},          # a level, no words
            {'id': 159, 'to': 2, 'from': 1},          # range not known
            {'id': 57, 'to': 0, 'from': 0},           # the marker: not in the list
            {'id': 9999, 'to': 0, 'from': 0},
            {'id': 18, 'to': 8, 'from': 3},           # not one of its words
            {'id': 18, 'to': -1, 'from': 3},
            {'id': 18, 'to': 2.0, 'from': 3},         # not a whole number
            {'id': 18, 'to': '2', 'from': 3},
            {'id': 18, 'to': True, 'from': 3},
            {'id': 18, 'to': 2, 'from': 0},           # not the value the page showed
            {'id': 18, 'to': 3, 'from': 3},           # (no change)
            {'id': 27, 'to': 2, 'from': 0},           # on / off: 0 or 1 only
            {'id': 117, 'to': 1, 'from': 0},          # missing from the answer
            {'id': 61, 'to': 0, 'from': 1},           # our own, not on this build
            {'id': 118, 'to': 0, 'from': 1},          # Look A: nothing says the build has it
            {'id': True, 'to': 1, 'from': 0}, {'id': '18', 'to': 2, 'from': 3}, None, [], 'x', {}]
        for value in bad:
            with self.subTest(value=value):
                self.assertIsNone(made.checked(value))
                self.assertFalse(made.ask(value))
        self.assertEqual(floor.calls, [])
        # a value the list has no word for: shown, never changed
        floor = FakeFloor(stock_values(i18=12))
        made = changes(floor)
        self.assertIsNone(made.checked({'id': 18, 'to': 0, 'from': 12}))
        self.assertNotIn('choices', rows_of(floor_settings.page_view(reading(floor.values), change=made, listing=LISTING))[18])
        # a value of the wrong type in the reading (an int for an on / off setting): read only
        floor = FakeFloor(stock_values(i27=0))
        made = changes(floor)
        self.assertIsNone(made.checked({'id': 27, 'to': 1, 'from': 0}))

    def test_our_own_rows_only_when_the_build_has_them(self):
        values = stock_values(i57=OWN_MARKER)
        floor = FakeFloor(values)
        made = changes(floor, values=values, feat=('meter', 'irfilter'))
        self.assertIsNotNone(made.checked({'id': 61, 'to': 0, 'from': 1}))
        self.assertIsNotNone(made.checked({'id': 122, 'to': 2, 'from': 1}))
        self.assertIsNone(made.checked({'id': 119, 'to': 0, 'from': 1}))        # (Look A's: not shown)
        made = changes(FakeFloor(values), values=values, feat=('meter',))
        self.assertIsNone(made.checked({'id': 61, 'to': 0, 'from': 1}))

    def test_nothing_before_the_script_said_it_is_in_place(self):
        floor = FakeFloor(stock_values())
        made = changes(floor, installed=False)
        self.assertIsNone(made.checked({'id': 136, 'to': 1, 'from': 0}))
        self.assertNotIn('choices', rows_of(floor_settings.page_view(reading(), change=made, listing=LISTING))[136])
        made.note({'type': 'floorSettingsLive', 'event': 'unavailable', 'error': 'native guard failed at 477410'})
        self.assertFalse(made.ask({'id': 136, 'to': 1, 'from': 0}))
        made.note({'type': 'floorSettingsLive', 'event': 'ready'})
        made.detached.set()
        self.assertFalse(made.ask({'id': 136, 'to': 1, 'from': 0}))
        self.assertEqual(floor.calls, [])

    def test_the_page_rows_get_their_choices_in_the_floors_words(self):
        made = changes(FakeFloor(stock_values()))
        rows = rows_of(floor_settings.page_view(reading(), change=made, listing=LISTING))
        offered = {sid for sid, row in rows.items() if 'choices' in row}
        self.assertEqual(offered, {sid for sid in rows if fsc.changeable(ROWS[sid])})
        self.assertEqual(rows[127]['choices'], [[0, 'First Block'], [1, 'First Enabled']])
        self.assertEqual((rows[127]['at'], rows[27]['at']), (1, 0))
        for row in rows.values():
            if 'choices' in row:
                self.assertTrue(all(isinstance(c[0], int) and not isinstance(c[0], bool) for c in row['choices']))


class SwitchTests(unittest.TestCase):
    def test_changing_is_on_unless_the_switch_is_exactly_false(self):
        for settings, on in (({}, True), ({'floorSettingsChange': True}, True), ({'floorSettingsChange': 0}, True),
                             ({'floorSettingsChange': 'false'}, True), ({'floorSettingsChange': False}, False),
                             (None, False), ([], False)):
            with self.subTest(settings=settings):
                self.assertIs(fsc.switch_on(settings), on)

    def test_switch_off_means_no_controls_and_nothing_installed(self):
        # (the page without Changes: no choices, no changing; and the launcher loads the script only when it is on)
        view = floor_settings.page_view(reading(), listing=LISTING)
        self.assertNotIn('changing', view)
        self.assertFalse(any('choices' in row or 'said' in row for row in rows_of(view).values()))
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        always = source[source.index("('floor_store_live.js', 'library_slot_state.js'"):source.index("'setlists.js', 'focus_view.js'))")]
        self.assertNotIn('floor_settings_live.js', always)                       # (not among the scripts always loaded)
        self.assertIn("            change_settings = floor_settings_changing()\n            if change_settings:\n"
                      "                before += (ROOT / 'floor_settings_live.js').read_text(encoding='utf-8') + '\\n'\n", source)
        self.assertIn('            if change_settings:\n                # (its hook on HX Edit', source)
        self.assertIn('            if change_settings:\n                # A Floor setting changed', source)
        self.assertEqual(source.count('installFloorSettingsLive('), 1)
        self.assertIn("if settings_change is not None:\n                        settings_change.ask(value)", source)
        self.assertIn("'floorSettings': FLOOR_SETTINGS if settings_change is None and unbound_files is None else settings_page()", source)
        # no switch in any menu: the setting is read from settings.json only, here
        for name in ('workbench.html', 'focus_view.html', 'nam_catalog.py', 'workbench.py', 'window_frame.py'):
            self.assertNotIn('floorSettingsChange', (ROOT / name).read_text(encoding='utf-8'), name)

    def test_the_launcher_offers_it_only_with_the_switch_and_a_read_page(self):
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        import nam_catalog
        from unittest.mock import patch
        read_page = {'state': 'read', 'categories': []}
        for settings, page, the_reading, on in (({'floorSettingsChange': True}, read_page, reading(), True),
                                                ({}, read_page, reading(), True),
                                                ({'floorSettingsChange': False}, read_page, reading(), False),
                                                ({'floorSettingsChange': True}, {'state': 'no-answer'}, reading(), False),
                                                ({'floorSettingsChange': True}, None, None, False),
                                                ({'floorSettingsChange': True}, read_page, None, False)):
            with self.subTest(settings=settings, page=page):
                with patch.object(nam_catalog, 'load_settings', return_value=settings), \
                        patch.object(launcher, 'FLOOR_SETTINGS', page), patch.object(launcher, 'FLOOR_SETTINGS_READ', the_reading):
                    self.assertIs(launcher.floor_settings_changing(), on)


class WiringTests(unittest.TestCase):
    def test_the_names_reach_the_scripts_exports(self):
        """frida-python's exports_sync turns snake_case into camelCase (the store's own test checks the rule with frida)."""
        def camel(name):
            head, *rest = name.split('_')
            return head + ''.join(part.capitalize() for part in rest)
        source = (ROOT / 'floor_settings_change.py').read_text(encoding='utf-8')
        called = set(re.findall(r"self\._call\('([a-z_]+)'", source))
        self.assertEqual(called, {'floor_setting_status', 'floor_setting_request'})
        script = (ROOT / 'floor_settings_live.js').read_text(encoding='utf-8')
        exported = set(re.findall(r'^    (floorSetting[A-Za-z]+)\(', script, re.M))
        self.assertEqual({camel(name) for name in called}, exported)

    def test_the_launcher_wires_it_beside_the_store(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("const floorLinkGate = {owner: ''};", source)
        self.assertIn('" gate: floorLinkGate});"', source)                       # (the store's sender gets the gate)
        self.assertIn('installFloorSettingsLive({editors: () => namView.floorStoreEditors(),"\n'
                      '                          " gate: floorLinkGate, guard: floorSettingsGuard});', source)
        # its byte check runs before any hook goes in (the store's hook changes the bytes of the function both use)
        self.assertLess(source.index('const floorSettingsGuard = floorSettingsLiveGuard();'), source.index("after = (f'\\nconnectNative"))
        self.assertIn("initialize = '\\nconst floorSettingsGuard = floorSettingsLiveGuard();' + initialize", source)
        self.assertIn("Object.assign(rpc.exports, floorSettingsLiveExports(() => floorSettingsLive));", source)
        self.assertLess(source.index('rpc.exports = floorStoreLiveExports('), source.index('Object.assign(rpc.exports, floorSettingsLiveExports('))
        self.assertIn('job_lock=FLOOR_JOB, trace=trace)', source)
        self.assertIn('settings_change.note(payload)', source)
        self.assertIn('settings_change.on_change = lambda: workbench.show_options(menu_options())', source)
        build = (ROOT / 'build-windows.py').read_text(encoding='utf-8')
        self.assertIn("'floor_settings_change.py', 'floor_settings_live.js'", build)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("FloorSettings.Page(change => ask('floorSetting', change),", page)

    def test_the_script_against_a_fake_hx_edit(self):
        if not NODE:
            self.skipTest('node not installed')
        result = subprocess.run([NODE, str(ROOT.parent / 'tests' / 'floor_settings_live_probe.cjs')], capture_output=True,
                                text=True, timeout=60, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('floor settings live probe passed', result.stdout)

    def test_a_page_message_fits_the_panes_limit(self):
        message = json.dumps({'name': 'floorSetting', 'value': {'id': 65535, 'to': 65535, 'from': 65535}})
        self.assertLess(len(message), 4096)


class PageTests(unittest.TestCase):
    """floor_settings.js with changes, drawn into the stand-in document the Art packs tests use."""

    def run_js(self, expression, before=''):
        import test_workbench_floor_send as packs_tests
        from test_workbench_floor_send import run_js_source
        if not packs_tests.NODE:
            self.skipTest('node is not installed')
        source = packs_tests.PacksTests.DOC + (ROOT / 'floor_settings.js').read_text(encoding='utf-8') + """
const text = n => n.hidden ? '' : [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const all = (n, tag) => [...(n.tag === tag ? [n] : []), ...n.children.flatMap(c => all(c, tag))];
const S = window.FloorSettings;
""" + before
        return run_js_source(source, expression)

    def view(self, made, values=None):
        return floor_settings.page_view(reading(values or made.values), change=made, listing=LISTING)

    def test_the_words_of_each_state(self):
        made = changes(FakeFloor(stock_values()))
        made.values[127] = 0
        made.said = {127: {'state': 'changed', 'was': 1}, 136: {'state': 'sending'}, 18: {'state': 'kept'},
                     20: {'state': 'refused', 'code': -4}, 17: {'state': 'floorChanged'},
                     117: {'state': 'notSent', 'why': 'backup'}, 26: {'state': 'notSent', 'why': 'odd'}, 104: {'state': 'unknown'}}
        made.locked = {104}
        data = self.view(made)
        got = self.run_js('(() => { const v = S.settingsView(D, false); const r = {};'
                          ' for (const s of v.sections) for (const p of s.pages) for (const x of p.rows) r[x.id] = x; return r; })()',
                          f'const D = {json.dumps(data)};')
        notes = {int(k): [n['words'] for n in r['notes']] for k, r in got.items()}
        self.assertEqual(notes[127], ['default: First Enabled', 'Changed. It was First Enabled.'])
        self.assertEqual(got['127']['back'], {'id': 127, 'to': 1, 'from': 0})
        self.assertEqual(notes[136], ['Changing it on the Floor…'])
        self.assertTrue(got['136']['busy'] and got['136']['pick']['disabled'])
        self.assertEqual(notes[18], ['The Floor kept its own value'])
        self.assertEqual(notes[20], ['The Floor refused the change'])
        self.assertEqual(notes[17], ['It had changed on the Floor. Nothing was sent.'])
        self.assertEqual(notes[117], ['Not sent: HX Edit is backing up or restoring. Nothing was written.'])
        self.assertEqual(notes[26], ['Not sent: it could not go. Nothing was written.'])
        self.assertEqual(notes[104], ['Not known whether it changed. Look at the Floor, or open HX Edit again.'])
        self.assertIsNone(got['104']['pick'])
        self.assertEqual(got['127']['pick'], {'kind': 'switch', 'label': 'Change Auto Impedance', 'at': 0, 'disabled': False,
                                              'choices': [{'value': 0, 'words': 'First Block'}, {'value': 1, 'words': 'First Enabled'}]})
        self.assertIsNone(got['31']['pick'])                                    # (ask first: read only)

    def test_the_why_words_cover_every_reason_the_launcher_gives(self):
        source = (ROOT / 'floor_settings_change.py').read_text(encoding='utf-8')
        script = (ROOT / 'floor_settings_live.js').read_text(encoding='utf-8')
        reasons = set(re.findall(r"why: '([a-z-]+)'", script)) | {'busy', 'job', 'serial', 'no-answer', 'unreadable', 'stuck',
                                                                  'detached', 'unavailable', 'not-ready', 'fault'}
        reasons -= {'params', 'decode', 'sending', 'encode'}                    # (never a click's: refused before, a status, a nil)
        words = self.run_js('Object.keys(S.WORDS.why)')
        self.assertEqual(reasons - set(words) - {'not-ready'}, set())
        self.assertIn("'job'", source)

    def test_the_control_is_a_switch_or_a_drop_down_that_sends_the_pick(self):
        made = changes(FakeFloor(stock_values()))
        data = self.view(made)
        got = self.run_js("(() => { const sent = []; const p = S.Page(c => sent.push(c)); p.set(D);"
                          " const picks = all(p.el, 'select'), groups = all(p.el, 'div').filter(d => d.attrs.role === 'radiogroup');"
                          " const one = picks.find(s => s.attrs['aria-label'] === 'Change Stomp Select');"
                          " const options = one.children.map(o => [o.value, o.textContent, !!o.selected]);"
                          " one.value = '2'; one.onchange(); one.value = '1'; one.onchange();"
                          " const sw = groups.find(g => g.attrs['aria-label'] === 'Auto Impedance');"
                          " const radios = sw.children.map(r => [r.textContent, r.attrs['aria-checked'], r.attrs.tabindex]);"
                          " sw.children[0].onclick(); sw.children[1].onclick();"
                          " return {selects: picks.length, switches: groups.length, options, value: one.value, sent, disabled: one.disabled,"
                          " cls: one.className, radios}; })()",
                          f'const D = {json.dumps(data)};')
        self.assertEqual(got['selects'] + got['switches'], 25 - 5)               # (every ok row but our own five)
        self.assertEqual(got['selects'], 6)                                      # (three or more choices, or long words)
        self.assertEqual(got['options'], [['0', 'Off', False], ['1', 'Touch', True], ['2', 'Press', False], ['3', 'Touch+Press', False]])
        self.assertEqual(got['radios'], [['First Block', 'false', '-1'], ['First Enabled', 'true', '0']])
        # (picking the value shown sends nothing)
        self.assertEqual(got['sent'], [{'id': 17, 'to': 2, 'from': 1}, {'id': 127, 'to': 0, 'from': 1}])
        self.assertEqual((got['disabled'], got['cls']), (False, 'fs-sel'))

    def test_put_back_and_a_change_in_progress(self):
        made = changes(FakeFloor(stock_values()))
        made.ask({'id': 127, 'to': 0, 'from': 1})
        data = self.view(made)
        got = self.run_js("(() => { const sent = []; const p = S.Page(c => sent.push(c)); p.set(D);"
                          " const back = all(p.el, 'button').find(b => b.textContent === 'Put back'); back.onclick();"
                          " const shown = text(p.el); p.set(B); const busy = all(p.el, 'select').every(s => s.disabled)"
                          " && all(p.el, 'div').filter(d => d.attrs.role === 'radiogroup').every(g => g.attrs['aria-disabled'] === 'true');"
                          " const backs = all(p.el, 'button').filter(b => b.textContent === 'Put back');"
                          " return {sent, shown, busy, backDisabled: backs.map(b => b.disabled)}; })()",
                          f'const D = {json.dumps(data)}; const B = {json.dumps(dict(data, changing=True))};')
        self.assertEqual(got['sent'], [{'id': 127, 'to': 1, 'from': 0}])
        self.assertIn('Auto Impedance First Block First Enabled Changed. It was First Enabled. Put back', got['shown'])
        self.assertTrue(got['busy'])
        self.assertEqual(got['backDisabled'], [True])

    def test_the_mark_and_changed_only_follow_the_new_value(self):
        made = changes(FakeFloor(stock_values()))
        before = self.view(made)
        made.ask({'id': 127, 'to': 0, 'from': 1})
        after = self.view(made)
        made.ask({'id': 127, 'to': 1, 'from': 0})
        back = self.view(made)
        got = self.run_js('[D, E, F].map(d => S.settingsView(d, true).sections.flatMap(s => s.pages.flatMap(p => p.rows.map(r => r.name))))',
                          f'const D = {json.dumps(before)}; const E = {json.dumps(after)}; const F = {json.dumps(back)};')
        self.assertEqual(got, [[], ['Auto Impedance'], []])
        self.assertEqual((rows_of(after)[127]['changed'], rows_of(back)[127]['changed']), (True, False))


if __name__ == '__main__':
    unittest.main()
