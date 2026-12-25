"""The read-only Floor settings page (docs/FLOOR-SETTINGS.md): command 85's answer unpacked (MessagePack inside a
MessagePack string), joined with floor_settings_list.json, the request on floor_firmware.ask_floor's channel right after
the 0x4f answer, and the page's words (floor_settings.js). No Floor, no USB: a stand-in hx_ctl only. The answers are made
from the list's stock defaults with a few made-up changes, never anyone's own settings."""
import ast
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import msgpack

import floor_firmware
import floor_settings
from floor_settings import MAGIC, Reading

ROOT = Path(__file__).resolve().parents[1] / 'src'
LISTING = floor_settings.load_list()
FLOOR_PATH = r'\\?\usb#vid_0e41&pid_4248&mi_00#test#{fd7bdaab-7d76-b4c8-b9be-209c747294d0}'
LT_PATH = r'\\?\usb#vid_0e41&pid_424a&mi_00#test#{fd7bdaab-7d76-b4c8-b9be-209c747294d0}'
IDENTITY = {'fmt': 1, 'blocks': [[380, 3600]], 'feat': ['mirror', 'meter', 'irfilter'], 'ver': 1}
OWN_MARKER = MAGIC << 20 | 1 << 4 | 1 << 7 | 1 << 12          # a build that declares 61, 74 and 122 (floor/settings.py POOL)
WHEN = datetime(2026, 12, 15, 19, 42)


def stock_values(**changed):
    """{ID: value} for groups 0 and 2: the list's defaults, 0 for the IDs the list leaves out, then the changes
    (changed: {'i31': 1, ...})."""
    defaults = {row['id']: row['default'] for row in LISTING['settings']}
    values = {sid: defaults.get(sid, 0) for sid in list(range(150, 165)) + list(range(137))}
    values[57] = 0
    values.update({int(k[1:]): v for k, v in changed.items()})
    return values


def inner_bytes(values, drop=(), floor_bools=(0, 1, 2)):
    """The settings as the Floor packs them: five groups of one-entry maps (TonePush's capture of HX Edit's backup has
    this shape); booleans for a few on / off settings, as the capture has them."""
    def item(sid):
        value = values[sid]
        return {sid: bool(value) if sid in floor_bools else value}
    groups = {0: [item(s) for s in range(150, 165) if s not in drop],
              1: [{190: 110.0}, {191: 0.707}, {203: False}],
              2: [item(s) for s in range(137) if s not in drop],
              3: [{0: 1}, {3: 440.0}],
              4: None}
    return msgpack.packb(groups, use_single_float=True)


def reply_bytes(inner, seq=1):
    """The whole reply message as the Floor sends it: the settings as a MessagePack string (0xda) under key 0x68."""
    return msgpack.packb({0x66: seq, 0x67: 0, 0x68: inner}, use_bin_type=False)


def read(values=None, **kw):
    reading = Reading(now=lambda: WHEN)
    reading.state, reading.values, reading.feat, reading.at = 'read', values if values is not None else stock_values(), kw.get('feat', ()), WHEN
    return reading


def rows_of(view):
    return {row['id']: row for cat in view['categories'] for page in cat['pages'] for row in page['rows']}


class AnswerTests(unittest.TestCase):
    def test_the_string_is_unpacked_twice_and_stays_bytes_through_hx_ctl(self):
        values = stock_values(i31=1, i27=1, i103=1, i150=80.0, i161=1)
        message = reply_bytes(inner_bytes(values))
        self.assertEqual(message[message.index(b'\x68') + 1], 0xda)                 # (a str 16, as in the capture)
        # hx_ctl's Channel._reply unpacks with raw=True: the result is the string's bytes, untouched
        result = msgpack.unpackb(message, raw=True, strict_map_key=False)[0x68]
        self.assertIsInstance(result, bytes)
        got = floor_settings.unpack(result)
        self.assertEqual(set(got), set(range(150, 165)) | set(range(137)))
        self.assertEqual((got[31], got[27], got[161], got[0], got[2]), (1, 1, 1, True, False))
        self.assertAlmostEqual(got[150], 80.0)
        # (unpacked as text, the string would not decode: the answer has to be read as bytes)
        with self.assertRaises(UnicodeDecodeError):
            msgpack.unpackb(message, raw=False, strict_map_key=False)

    def test_the_page_rows_follow_the_floor_menu(self):
        values = stock_values(i31=1, i27=1, i103=1, i150=80.0, i15=96.0, i153=-3.5)
        reading = read(floor_settings.unpack(inner_bytes(values)))
        view = floor_settings.page_view(reading, listing=LISTING)
        self.assertEqual((view['state'], view['readAt'], view['firmware']), ('read', '19:42', '3.80.0'))
        self.assertEqual([c['name'] for c in view['categories']],
                         ['Ins/Outs', 'Preferences', 'MIDI/Tempo', 'Footswitches', 'EXP Pedals', 'Displays'])
        rows = rows_of(view)
        self.assertEqual({k for k, r in rows.items() if r['changed']}, {31, 27, 103, 150, 15, 153})
        self.assertEqual((rows[31]['value'], rows[31]['default']), ('On', 'Off'))
        self.assertEqual((rows[27]['value'], rows[103]['value']), ('000-127', 'Toggle Prev'))
        self.assertEqual((rows[150]['value'], rows[150]['default'], rows[150]['unknown']), ('80', 'Off', False))
        self.assertEqual((rows[15]['value'], rows[15]['default']), ('96 BPM', '120 BPM'))
        self.assertEqual(rows[127]['default'], 'First Enabled')     # (its reset value; the Floor's store starts it at 0)
        self.assertEqual((rows[153]['value'], rows[164]['value']), ('-3.5', '0'))
        self.assertEqual((rows[0]['value'], rows[1]['value'], rows[0]['changed']), ('Line', 'Line', False))   # (true = 1)
        self.assertNotIn(57, rows)
        self.assertEqual([[p['name'], [r['id'] for r in p['rows']]] for p in view['categories'][0]['pages']][:1],
                         [['1', [31, 8, 32, 150, 159, 153]]])
        json.dumps(view)                                                            # (what the Workbench is sent)

    def test_a_cut_off_answer_cannot_be_read(self):
        inner = inner_bytes(stock_values())
        for cut in (inner[:len(inner) // 2], inner[:1], b''):
            with self.subTest(length=len(cut)), self.assertRaises(floor_settings.Unreadable):
                floor_settings.unpack(cut)
        for odd in (None, 5, 'text', [1, 2], msgpack.packb([1, 2]), msgpack.packb({0: [], 1: []}),
                    msgpack.packb({0: [{150: 1, 151: 2}], 2: []}), msgpack.packb({0: 'x', 2: []})):
            with self.subTest(odd=odd), self.assertRaises(floor_settings.Unreadable):
                floor_settings.unpack(odd)

    def test_a_missing_setting_has_no_value(self):
        values = floor_settings.unpack(inner_bytes(stock_values(), drop=(31, 159)))
        rows = rows_of(floor_settings.page_view(read(values), listing=LISTING))
        for sid in (31, 159):
            self.assertEqual((rows[sid]['missing'], rows[sid]['value'], rows[sid]['changed']), (True, None, False))
        self.assertFalse(rows[8]['missing'])

    def test_an_unknown_value_shows_its_number(self):
        values = stock_values(i32=40, i159=9, i160=3, i150=19.9, i9=16, i17=2.0)
        values[25] = 'Dim'                                     # (not a value MessagePack carries here: left out)
        packed = floor_settings.unpack(inner_bytes(values, floor_bools=()))
        rows = rows_of(floor_settings.page_view(read(packed), listing=LISTING))
        self.assertEqual((rows[32]['value'], rows[32]['unknown'], rows[32]['changed']), ('40', True, True))
        self.assertEqual((rows[159]['value'], rows[159]['unknown']), ('9', True))
        self.assertEqual((rows[160]['value'], rows[160]['unknown']), ('3', True))
        self.assertEqual((rows[150]['value'], rows[150]['unknown'], rows[150]['changed']), ('Off', False, False))
        self.assertEqual((rows[9]['value'], rows[17]['value']), ('Omni', 'Press'))
        self.assertTrue(rows[25]['missing'])


class OwnRowsTests(unittest.TestCase):
    def view(self, marker, feat):
        values = stock_values(i57=marker, i61=0)
        return rows_of(floor_settings.page_view(read(values, feat=feat), listing=LISTING))

    def test_our_rows_need_the_marker_and_the_feature(self):
        rows = self.view(OWN_MARKER, ['meter', 'irfilter'])
        self.assertTrue({61, 74, 122} <= set(rows))
        self.assertEqual((rows[61]['value'], rows[61]['changed'], rows[74]['value'], rows[122]['value']), ('Off', True, 'Off', 'Meters'))
        self.assertTrue(all(rows[s]['ours'] for s in (61, 74, 122)))
        view = floor_settings.page_view(read(stock_values(i57=OWN_MARKER), feat=['meter', 'irfilter']), listing=LISTING)
        unbound = view['categories'][-1]
        self.assertEqual((unbound['name'], unbound['ours'], [p['name'] for p in unbound['pages']]),
                         ('Unbound', True, ['DSP Meter', 'IR/NAM Filter']))
        for marker, feat, shown in ((OWN_MARKER, ['meter'], {74, 122}), (OWN_MARKER, ['irfilter'], {61}), (OWN_MARKER, [], set()),
                                    (0, ['meter', 'irfilter'], set()),                    # (a stock backup restored: 0)
                                    (OWN_MARKER & 0xFFFFF, ['meter', 'irfilter'], set()),  # (no MAGIC: not the marker)
                                    (MAGIC << 20 | 1 << 7, ['meter', 'irfilter'], {74}),
                                    (True, ['meter'], set()), (None, ['meter'], set())):
            with self.subTest(marker=marker, feat=feat):
                self.assertEqual({61, 74, 122, 118, 119} & set(self.view(marker, feat)), shown)

    def test_look_a_rows_stay_hidden(self):
        # (nothing a build tells says it has Look A; the marker's bit for 118 is the IR filter of older builds)
        everything = MAGIC << 20 | 0xFFFFF
        self.assertFalse({118, 119} & set(self.view(everything, ['meter', 'irfilter', 'blk', 'art', 'focus'])))

    def test_feature_words_as_bytes(self):
        self.assertEqual(floor_settings.own_ids({57: OWN_MARKER}, [b'meter', b'irfilter']), {61, 74, 122})


FAKE_HX_CTL = """
class HxError(Exception):
    pass
EDITOR = dict(local=0x1000, remote=0x03ED, svc=6)
REPLIES = {}
SENT = []
CLOSED = []
class Channel:
    def __init__(self, link, timeout, **stream):
        assert stream == EDITOR and link == 'link'
    def _take(self, n, timeout, what, mid=False):
        return b''
    def request(self, cmd, params=None, timeout=None, pending_wait=1.5):
        SENT.append((cmd, params, timeout, pending_wait))
        reply = REPLIES.get(cmd, HxError('cmd 0x%02x refused: status 255' % cmd))
        if callable(reply) and not isinstance(reply, type):
            reply = reply(self)
        if isinstance(reply, Exception):
            raise reply
        return reply
    def close(self):
        CLOSED.append(True)
"""


class OnTheChannelTests(unittest.TestCase):
    """ask_floor's channel: 0x4f, then command 85 on the same channel, its errors its own."""

    def setUp(self):
        self.tools = tempfile.TemporaryDirectory()
        self.addCleanup(self.tools.cleanup)
        Path(self.tools.name, 'hx_ctl.py').write_text(FAKE_HX_CTL, encoding='utf-8')
        sys.modules.pop('hx_ctl', None)
        self.addCleanup(sys.modules.pop, 'hx_ctl', None)
        sys.path.insert(0, self.tools.name)
        try:
            import hx_ctl
        finally:
            sys.path.pop(0)
        self.hx = hx_ctl
        self.sent = []

    def ask(self, identity, settings=None, path=FLOOR_PATH, then=True):
        hx = self.hx
        hx.SENT.clear()
        hx.CLOSED.clear()
        hx.REPLIES.clear()
        if identity is not None:
            hx.REPLIES[0x4f] = {k.encode(): ([v.encode() for v in val] if k == 'feat' else val) for k, val in identity.items()}
        if settings is not None:
            hx.REPLIES[0x55] = settings

        @contextmanager
        def opener(p):
            yield 'link'
        reading = Reading(now=lambda: WHEN)
        got = floor_firmware.ask_floor(self.tools.name, find=lambda: path, opener=opener,
                                       then=reading.take if then else None)
        self.sent += [s[0] for s in hx.SENT]
        return got, reading, list(hx.SENT), list(hx.CLOSED)

    def test_the_builds_settings_table_comes_through_as_bytes(self):
        tables = json.loads((Path(__file__).parent / 'fixtures' / 'floor_unbound_tables.json').read_text(encoding='utf-8'))
        inner = inner_bytes(stock_values(i57=OWN_MARKER, i58=0x50000000, i59=0))
        _, reading, _, _ = self.ask(dict(IDENTITY, set=bytes.fromhex(tables['SMNIV'])), inner)
        self.assertEqual((reading.state, reading.table_state, len(reading.table.pages)), ('read', 'table', 2))
        view = floor_settings.page_view(reading, listing=LISTING)
        self.assertEqual((view['unbound'], view['categories'][-1]['name']), ('table', 'Unbound'))
        self.assertEqual(reading.trace_line()['unbound'], 'table')
        _, reading, _, _ = self.ask(dict(IDENTITY, set=None), inner)
        self.assertEqual((reading.table, reading.table_state), (None, 'bad'))
        _, reading, _, _ = self.ask(IDENTITY, inner)
        self.assertEqual(reading.table_state, 'none')
        self.assertNotIn('unbound', reading.trace_line())

    def test_the_request_follows_the_0x4f_answer_on_the_same_channel(self):
        inner = inner_bytes(stock_values(i57=OWN_MARKER, i31=1))
        firmware, reading, sent, closed = self.ask(IDENTITY, inner)
        self.assertEqual((firmware.nam_cost, firmware.source), (3600, 'floor'))
        self.assertEqual([s[0] for s in sent], [0x4f, 0x55])
        self.assertEqual(sent[1][1:], ({}, floor_settings.TIME_LIMIT, 0))       # (params {} as HX Edit sends them)
        self.assertEqual(closed, [True])
        self.assertEqual((reading.state, reading.at, reading.feat), ('read', WHEN, ('mirror', 'meter', 'irfilter')))
        self.assertEqual(reading.values[31], 1)
        rows = rows_of(floor_settings.page_view(reading, listing=LISTING))
        self.assertTrue({61, 74, 122} <= set(rows))
        self.assertEqual(reading.trace_line(), {'type': 'floorSettings', 'event': 'read', 'ms': reading.ms,
                                                'values': len(reading.values)})

    def test_a_floor_that_never_answers_the_second_request(self):
        plain, _, _, _ = self.ask(IDENTITY, then=False)
        for answer in (TimeoutError('timed out after 1.0 s waiting for message header'), self.hx.HxError('refused'),
                       OSError('the link went away'), 42):
            with self.subTest(answer=answer):
                firmware, reading, sent, closed = self.ask(IDENTITY, answer)
                self.assertEqual(firmware, plain)
                self.assertEqual((firmware.store, firmware.full, firmware.store_update), (plain.store, plain.full, None))
                self.assertEqual(closed, [True])
                said = 'unreadable' if answer == 42 else 'no-answer'          # (42: an answer, but not a string)
                self.assertEqual(reading.state, said)
                self.assertEqual(floor_settings.page_view(reading, listing=LISTING)['state'], said)
                self.assertNotIn('values', reading.trace_line())
        # (a hook that fails in itself changes nothing either)
        firmware = floor_firmware.ask_floor(self.tools.name, find=lambda: FLOOR_PATH, opener=self.opener(),
                                            then=lambda *a: 1 / 0)
        self.assertEqual(firmware, plain)

    def opener(self):
        @contextmanager
        def opener(p):
            yield 'link'
        return opener

    def test_a_cut_off_answer_is_said_and_the_profile_stays(self):
        inner = inner_bytes(stock_values())
        firmware, reading, _, _ = self.ask(IDENTITY, inner[:200])
        self.assertEqual((firmware.source, reading.state), ('floor', 'unreadable'))
        self.assertEqual(floor_settings.page_view(reading, listing=LISTING), {'state': 'unreadable'})
        self.assertIn('do not unpack', reading.trace_line()['error'])

    def test_no_floor_no_0x4f_answer_or_not_a_floor(self):
        got, reading, sent, _ = self.ask(IDENTITY, inner_bytes(stock_values()), path=None)
        self.assertEqual((got, sent, reading.state), (None, [], 'not-asked'))
        self.assertEqual(floor_settings.page_view(reading), {'state': 'no-answer'})
        got, reading, sent, _ = self.ask(None, inner_bytes(stock_values()))                # (stock firmware: 0x4f refused)
        self.assertEqual((got, [s[0] for s in sent], reading.state), (None, [0x4f], 'not-asked'))
        self.assertEqual(floor_settings.page_view(reading), {'state': 'no-answer'})
        got, reading, sent, _ = self.ask({'fmt': 9, 'blocks': [[380, 3600]]}, inner_bytes(stock_values()))   # (not understood)
        self.assertEqual((got, [s[0] for s in sent]), (None, [0x4f]))
        got, reading, sent, _ = self.ask(IDENTITY, inner_bytes(stock_values()), path=LT_PATH)               # (a Helix LT)
        self.assertEqual((got.source, [s[0] for s in sent], reading.state), ('floor', [0x4f], 'not-floor'))
        self.assertIsNone(floor_settings.page_view(reading))
        self.assertIsNone(reading.trace_line())

    def test_only_0x4f_and_0x55_are_ever_sent(self):
        inner = inner_bytes(stock_values())
        for identity in (IDENTITY, None, {'fmt': 9}):
            for answer in (inner, inner[:10], TimeoutError('slow'), None):
                for path in (FLOOR_PATH, LT_PATH, None):
                    self.ask(identity, answer, path=path)
        self.assertEqual(set(self.sent), {0x4f, 0x55})
        # and in the source: one request each, by these two names
        for name, command in (('floor_settings.py', 'SETTINGS_COMMAND'), ('floor_firmware.py', 'INFO_COMMAND')):
            tree = ast.parse((ROOT / name).read_text(encoding='utf-8'))
            calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and n.func.attr == 'request']
            self.assertEqual([ast.unparse(c.args[0]) for c in calls], [command], name)
        self.assertEqual((floor_settings.SETTINGS_COMMAND, floor_firmware.INFO_COMMAND), (0x55, 0x4f))
        source = (ROOT / 'floor_settings.py').read_text(encoding='utf-8')
        for write in ('0x19', '0x56', '0x4d', '0x4D'):                              # 25, 86, 77: never sent from here
            self.assertNotIn(write, source)

    def test_the_whole_answer_has_one_time_limit(self):
        clock = [100.0]
        asked = []

        class Stream:
            def read(self, n, timeout, what):
                asked.append(timeout)
                clock[0] += min(timeout, 0.4)                                      # (each read takes up to 0.4 s)
                return b'x'

        class Slow:
            # (no _take: the launcher's hx_ctl, helix-lt-nam's, reads its stream itself)
            st = Stream()

            def request(self, cmd, params=None, timeout=None, pending_wait=1.5):
                for _ in range(10):
                    self.st.read(1024, 3.0, 'message body')
                return b''
        channel = Slow()
        with self.assertRaises(TimeoutError):
            floor_settings.ask(channel, limit=1.0, clock=lambda: clock[0])
        self.assertEqual([round(t, 3) for t in asked], [1.0, 0.6, 0.2])
        self.assertLessEqual(clock[0] - 100.0, 1.0 + 1e-9)
        self.assertEqual(channel.st.read.__func__, Stream.read)                    # (put back afterwards)


class AskingTests(unittest.TestCase):
    def test_asking_off_sends_nothing_and_says_so(self):
        hook = Reading().take
        with patch.object(floor_firmware, 'ask_floor') as ask, patch.dict(os.environ, {}, clear=False):
            os.environ.pop('HX_EDIT_FLOOR_ASK', None)
            os.environ.pop('HX_EDIT_FLOOR_FIRMWARE', None)
            got = floor_firmware.detect('tools', settings={'floorFirmwareAsk': False}, then=hook)
            ask.assert_not_called()
            self.assertEqual(got.source, 'assumed')
            ask.return_value = None
            floor_firmware.detect('tools', settings={}, then=hook)
            ask.assert_called_once_with('tools', then=hook)
        self.assertEqual(floor_settings.page_view(Reading(), asked=False), {'state': 'off'})
        self.assertEqual(floor_settings.page_view(read(), asked=False), {'state': 'off'})

    def test_a_given_ask_is_called_as_before(self):
        asked = []
        with patch('nam_catalog.save_setting'):
            floor_firmware.detect('tools', ask=lambda tools: asked.append(tools), settings={}, then=lambda *a: None)
        self.assertEqual(asked, ['tools'])


class ListFileTests(unittest.TestCase):
    def test_the_list_keeps_its_rules(self):
        rows = LISTING['settings']
        self.assertEqual(LISTING['firmware'], '3.80.0')
        ids = [r['id'] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn(57, ids)
        self.assertEqual({r['id'] for r in rows if r.get('ours')}, {61, 74, 118, 119, 122})
        places = [(r['category'], r['page'], r['knob']) for r in rows]
        self.assertEqual(len(places), len(set(places)))
        self.assertEqual({r['id']: (r['category'], r['page'], r['knob']) for r in rows if r.get('ours')},
                         {118: ('Preferences', '2', 5), 119: ('Preferences', '2', 6), 61: ('Unbound', 'IR/NAM Filter', 1),
                          74: ('Unbound', 'DSP Meter', 1), 122: ('Unbound', 'DSP Meter', 2)})
        for r in rows:
            with self.subTest(id=r['id']):
                self.assertIn(r['category'], floor_settings.CATEGORIES)
                self.assertEqual(r['group'], 0 if 150 <= r['id'] <= 164 else 2)
                self.assertTrue(r.get('words') or r.get('number'))
                self.assertTrue(1 <= r['knob'] <= 6)
                if not r.get('number'):
                    self.assertTrue(any(floor_settings._same(r['default'], v) for v, _ in r['words']), 'its default has a word')
        # in the order of the Floor's menu
        order = [(floor_settings.CATEGORIES.index(r['category']), r['page'], r['knob']) for r in rows]
        self.assertEqual(order, sorted(order, key=lambda o: (o[0], floor_settings.UNBOUND_PAGES.index(o[1]) if o[0] == 6 else int(o[1]), o[2])))
        # the second store: only the values known, 150 a frequency, 153 and 164 plain levels
        second = {r['id']: r for r in rows if r['group'] == 0}
        self.assertEqual(set(second), {150, 153, 156, 158, 159, 160, 161, 164})
        self.assertEqual((second[150]['words'], second[150].get('number')), ([[19.9, 'Off']], True))
        self.assertEqual({k for k, r in second.items() if r.get('number')}, {150, 153, 164})
        self.assertEqual(second[160]['words'], [[1, 'Guitar'], [5, 'Mic']])
        # nothing off the menu (Variax, tuner, other models), no Global EQ, no L6 LINK
        self.assertFalse({16, 21, 22, 30, 33, 34, 75, 80, 85, 134, 151, 152, 154, 155, 157, 162, 163} & set(ids))
        self.assertFalse([i for i in ids if i >= 190])

    def test_the_list_is_made_from_the_firmware_list(self):
        def made_up(i, **more):
            return dict({'id': i, 'label': f'Setting {i}', 'type': 'int', 'min': 0, 'max': 1, 'default': 0,
                         'words': ['Off', 'On'], 'pc': 'ok'}, **more)
        source = {'settings': [
            made_up(10, page='MIDI/Tempo 1', knob=2), made_up(31, page='Ins/Outs 1', knob=1),
            made_up(16, words=None),                                              # (off the menu)
            made_up(15, page='MIDI/Tempo 1', knob=6, type='float', min=20.0, max=240.0, default=120.0, words=None, unit='BPM'),
            {'id': 57, 'label': '', 'ours': {'key': 'settings.marker', 'label': 'marker'}},
            {'id': 74, 'label': '', 'default': 1, 'ours': {'key': 'dsp_meter.blocks', 'label': 'DSP Meter Blocks', 'words': ['On', 'Off'], 'default': 1}},
            {'id': 153, 'group': 'dsp', 'label': 'USB In 1/2 Trim', 'page': 'Ins/Outs 1', 'knob': 6, 'default': 0.0}]}
        made = floor_settings.build_list(source)
        self.assertEqual(made['firmware'], '3.80.0')
        self.assertEqual([(r['id'], r['category'], r['page']) for r in made['settings']],
                         [(31, 'Ins/Outs', '1'), (153, 'Ins/Outs', '1'), (10, 'MIDI/Tempo', '1'), (15, 'MIDI/Tempo', '1'),
                          (74, 'Unbound', 'DSP Meter')])
        self.assertEqual(made['settings'][3], {'id': 15, 'group': 2, 'name': 'Setting 15', 'category': 'MIDI/Tempo', 'page': '1',
                                               'knob': 6, 'default': 120.0, 'number': True, 'unit': 'BPM',
                                               'pc': 'ok', 'type': 'float', 'change': False})
        # pc and type from the firmware list (ours: the fields under `ours` first); change only for a whole number or
        # on / off marked ok with a word for every value
        self.assertEqual({r['id']: (r['pc'], r.get('type'), r['change']) for r in made['settings']},
                         {31: ('ok', 'int', True), 153: ('no', None, False), 10: ('ok', 'int', True), 15: ('ok', 'float', False),
                          74: ('no', None, False)})

    def test_which_rows_may_be_changed(self):
        def made_up(i, **more):
            return dict({'id': i, 'label': f'Setting {i}', 'type': 'int', 'min': 0, 'max': 1, 'default': 0,
                         'words': ['Off', 'On'], 'pc': 'ok', 'page': 'Preferences 1', 'knob': i % 6 + 1}, **more)
        source = {'settings': [
            made_up(1), made_up(2, pc='ask'), made_up(3, pc='later'), made_up(4, pc='no'),
            made_up(5, type='bool'), made_up(6, type='bool', max=2, words=['a', 'b', 'c']),
            made_up(7, max=2),                                                  # (a value without a word)
            made_up(8, type='float', min=0.0, max=1.0), made_up(9, type=None),
            made_up(10, min=1, max=3, words=['a', 'b', 'c']),
            {'id': 119, 'label': '', 'type': 'bool', 'max': 1, 'pc': 'ok', 'ours': {'label': 'Own', 'words': ['W', 'Q'], 'default': 1}},
            {'id': 61, 'label': '', 'type': 'int', 'max': 1023, 'pc': 'ok', 'ours': {'label': 'Filter', 'min': 0, 'max': 1, 'words': ['Off', 'On'], 'default': 1}},
            {'id': 74, 'label': '', 'type': 'int', 'max': 1023, 'pc': 'ok', 'ours': {'label': 'Meter', 'words': ['On', 'Off'], 'default': 1}},
            {'id': 159, 'group': 'dsp', 'label': 'Dest', 'page': 'Ins/Outs 1', 'knob': 5, 'default': 1, 'pc': 'ok', 'type': 'int'}]}
        made = {r['id']: r for r in floor_settings.build_list(source)['settings']}
        self.assertEqual({i for i, r in made.items() if r['change']}, {1, 5, 10, 119, 61})
        self.assertEqual((made[119]['type'], made[61]['type'], made[10]['words'][0]), ('bool', 'int', [1, 'a']))

    def test_the_list_file_offers_only_ok_rows(self):
        import floor_settings_change
        rows = {r['id']: r for r in LISTING['settings']}
        offered = {i for i, r in rows.items() if floor_settings_change.changeable(r)}
        self.assertEqual(offered, {i for i, r in rows.items() if r['change']})
        self.assertTrue(offered and all(rows[i]['pc'] == 'ok' and rows[i]['type'] in ('int', 'bool') for i in offered))
        self.assertFalse(offered & {8, 31, 32, 0, 1, 150, 153, 159, 15})          # (phantom power, levels, floats, ask)
        self.assertEqual({i for i in offered if rows[i].get('ours')}, {61, 74, 118, 119, 122})

    def test_ask_rows_carry_what_a_put_back_needs(self):
        """A put-back after a firmware install (floor_settings_keep): an `ask` row that is a whole number or on / off has
        its range and the firmware list's reason; `change` keeps its meaning (ok rows only)."""
        def made_up(i, **more):
            return dict({'id': i, 'label': f'Setting {i}', 'type': 'int', 'min': 0, 'max': 3, 'default': 0,
                         'words': ['a', 'b', 'c', 'd'], 'pc': 'ask', 'why': 'a reason', 'page': 'Preferences 1', 'knob': i % 6 + 1}, **more)
        source = {'settings': [
            made_up(1), made_up(2, type='bool', max=1, words=['Off', 'On']), made_up(3, pc='ok', why=None),
            made_up(4, pc='later'), made_up(5, pc='no'), made_up(6, type='float', min=20.0, max=240.0, words=None),
            made_up(7, type='bool', max=2, words=['a', 'b', 'c']), made_up(8, why=None),
            {'id': 159, 'group': 'dsp', 'label': 'Dest', 'page': 'Ins/Outs 1', 'knob': 5, 'default': 1, 'pc': 'ask', 'why': 'range'}]}
        made = {r['id']: r for r in floor_settings.build_list(source)['settings']}
        self.assertEqual({i: r.get('range') for i, r in made.items()},
                         {1: [0, 3], 2: [0, 1], 3: None, 4: None, 5: None, 6: None, 7: None, 8: [0, 3], 159: None})
        self.assertEqual({i: r.get('why') for i, r in made.items()},
                         {1: 'a reason', 2: 'a reason', 3: None, 4: 'a reason', 5: 'a reason', 6: 'a reason', 7: 'a reason',
                          8: None, 159: 'range'})
        self.assertEqual({i for i, r in made.items() if r['change']}, {3})
        # the file: every ask row of a whole number or on / off has its range and reason; nothing else has a range
        for r in LISTING['settings']:
            with self.subTest(id=r['id']):
                if r['pc'] == 'ask' and r.get('type') in ('int', 'bool'):
                    self.assertTrue(r['range'] and r['why'])
                    self.assertEqual(len(r['words']), r['range'][1] - r['range'][0] + 1)
                else:
                    self.assertNotIn('range', r)
                if r['pc'] == 'ok':
                    self.assertNotIn('why', r)
        self.assertEqual({r['id'] for r in LISTING['settings'] if 'range' in r},
                         {0, 1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14, 31, 32, 68, 69, 70, 76, 77, 79, 128, 135})

    @unittest.skipUnless(os.environ.get('HX_FLOOR_SETTINGS_LIST'), 'set HX_FLOOR_SETTINGS_LIST to the firmware repo\'s settings_list.json')
    def test_the_file_is_what_the_firmware_list_makes(self):
        source = json.loads(Path(os.environ['HX_FLOOR_SETTINGS_LIST']).read_text(encoding='utf-8'))
        self.assertEqual(floor_settings.build_list(source), LISTING)
        seen = {s['id']: s.get('seen', '') for s in source['settings']}
        for sid, known in floor_settings.SECOND_STORE.items():
            for value, word in known['words']:
                with self.subTest(id=sid, word=word):
                    self.assertIn(f'{value:g} = {word}'.lower(), seen[sid].lower())


class PageWordsTests(unittest.TestCase):
    """floor_settings.js, drawn into the stand-in document the Art packs tests use."""

    def run_js(self, expression, before=''):
        import test_workbench_floor_send as packs_tests
        from test_workbench_floor_send import run_js_source
        if not packs_tests.NODE:
            self.skipTest('node is not installed')
        source = packs_tests.PacksTests.DOC + (ROOT / 'floor_settings.js').read_text(encoding='utf-8') + """
const text = n => n.hidden ? '' : [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const buttons = n => [...(n.tag === 'button' ? [n.textContent] : []), ...n.children.flatMap(buttons)];
const find = (n, words) => n.textContent === words && n.tag === 'button' ? n : n.children.map(c => find(c, words)).find(Boolean);
const S = window.FloorSettings;
""" + before
        return run_js_source(source, expression)

    def test_the_states_say_what_the_spec_says(self):
        cases = [{'state': 'no-answer'}, {'state': 'off'}, {'state': 'unreadable'}, {'state': 'odd'}, None]
        got = self.run_js(f'{json.dumps(cases)}.map(d => S.settingsView(d, false))')
        self.assertEqual(got[0]['empty'], ['Your Floor did not answer when HX Edit opened.',
                                           'Check that it is on, connected and running HX Unbound firmware. Then close HX Edit and open it again.'])
        self.assertEqual(got[1]['empty'], ['Asking the Floor is turned off in settings.json (floorFirmwareAsk).'])
        self.assertEqual(got[2]['empty'], ['The Floor’s answer could not be read.'])
        self.assertEqual(got[3]['state'], 'no-answer')
        self.assertIsNone(got[4])
        self.assertFalse(any(g['changedOnly'] or g['sections'] for g in got[:4]))

    def test_the_read_page_and_changed_only(self):
        values = stock_values(i57=OWN_MARKER, i31=1, i32=40, i118=0)
        values.pop(8)
        data = floor_settings.page_view(read(values, feat=['meter', 'irfilter']), listing=LISTING)
        got = self.run_js('[S.settingsView(D, false), S.settingsView(D, true), S.lead(D)]', f'const D = {json.dumps(data)};')
        full, only, lead = got
        self.assertEqual(lead, 'Read from your Floor at 19:42')
        self.assertEqual([s['name'] for s in full['sections']],
                         ['Ins/Outs', 'Preferences', 'MIDI/Tempo', 'Footswitches', 'EXP Pedals', 'Displays', 'Unbound'])
        ins = full['sections'][0]
        self.assertEqual([p['heading'] for p in ins['pages']], ['Page 1', 'Page 2', 'Page 3', 'Page 4'])
        rows = {r['name']: r for s in full['sections'] for p in s['pages'] for r in p['rows']}
        self.assertEqual((rows['Guitar In Pad']['value'], rows['Guitar In Pad']['notes']), ('On', [{'words': 'default: Off', 'kind': 'def'}]))
        self.assertEqual(rows['Mic In Gain']['notes'], [{'words': 'not a value we know', 'kind': 'note'},
                                                        {'words': 'default: 0 dB', 'kind': 'def'}])
        self.assertEqual((rows['Mic In 48V Phantom']['value'], rows['Mic In 48V Phantom']['notes']),
                         ('–', [{'words': 'not in the Floor’s answer', 'kind': 'note'}]))
        self.assertNotIn('Model List View', rows)                                 # (Look A: nothing says the build has it)
        self.assertEqual(full['sections'][-1]['pages'][0]['heading'], 'DSP Meter')
        self.assertEqual([r['tag'] for r in full['sections'][-1]['pages'][0]['rows']], ['', ''])
        self.assertEqual([[s['name'], [r['name'] for p in s['pages'] for r in p['rows']]] for s in only['sections']],
                         [['Ins/Outs', ['Guitar In Pad', 'Mic In Gain']]])
        self.assertEqual(only['sections'][0]['pages'][0]['heading'], 'Page 1')

    def test_the_page_draws_and_switches(self):
        data = floor_settings.page_view(read(stock_values()), listing=LISTING)
        got = self.run_js("(() => { const p = S.Page(); p.set(D); const all = text(p.el); find(p.el, 'Changed only').onclick();"
                          " const only = text(p.el), pressed = find(p.el, 'Changed only').attrs['aria-pressed'];"
                          " p.set({state: 'no-answer'}); return [all, only, pressed, text(p.el), buttons(p.el)]; })()",
                          f'const D = {json.dumps(data)};')
        everything, only, pressed, silent, left = got
        self.assertIn('Floor settings Read from your Floor at 19:42 Changed only Ins/Outs page 1 and 2 Guitar In Pad Off', everything)
        self.assertIn('Global BPM 120 BPM', everything)
        self.assertTrue(everything.endswith('These can only be changed on the Floor. not the Floor’s default'))
        self.assertEqual((only, pressed), ('Floor settings Read from your Floor at 19:42 Changed only Every setting is at its default. '
                                           'These can only be changed on the Floor. not the Floor’s default', 'true'))
        self.assertEqual(silent, 'Floor settings Your Floor did not answer when HX Edit opened. Check that it is on, connected and running '
                                 'HX Unbound firmware. Then close HX Edit and open it again.')
        self.assertEqual(left, [''])                                              # (only Close: its words are its label)

    def test_the_workbench_has_its_own_rail_button_and_nothing_of_the_old_one(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('<script src="floor_settings.js"></script>', page)
        rail = page[page.index('function drawRail() {'):page.index('function drawDrawer() {')]
        # below Library, in the rail and in Classic+'s tools, only with a page from the launcher
        self.assertIn("button('library', 'Library', 'library', 'un', 'The NAM library: every capture you have (the whole work area)'), ...settings('un'));", rail)
        self.assertIn("button('library', 'Library', 'library', '', 'The NAM library: every capture you have'), ...settings('')];", rail)
        self.assertIn("if (!settingsBox.data) return [];", rail)
        self.assertIn('FloorSettings.asking(settingsBox.data)', rail)
        self.assertIn('!!settingsBox.data, FloorSettings.asking(settingsBox.data)]', rail)       # (drawn again when they change)
        self.assertIn("settingsBox.onClose = () => setView('close', 'settings');", page)
        self.assertIn("if (half === 'settings') { settingsBox.frame('half');", page)
        self.assertIn("if (full === 'settings') { settingsBox.frame('full');", page)
        self.assertIn('settingsBox.set(options.floorSettings)', page)
        # (an options message about something else gives the page nothing: an open drop-down stays open)
        self.assertIn('if (settingsNow !== JSON.stringify(settingsBox.data || null)) {', page)
        self.assertIn("if (!settingsBox.data && [view.half, view.full].includes('settings')) setView('close', 'settings');", page)
        # nothing of the old button and page in Floor look
        panel = page[page.index('function lookPanel() {'):page.index('function drawLook() {')]
        self.assertNotIn('settings', panel.lower())
        draw = page[page.index('function drawLook() {'):page.index('// ---- a question before something is done')]
        self.assertNotIn('settings', draw.lower())
        self.assertNotIn('flsettings', page)
        self.assertNotIn("lookScope === 'settings'", page)
        self.assertEqual(page.count('FloorSettings.Page('), 1)
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("'floorSettings': FLOOR_SETTINGS", launcher)
        self.assertNotIn('floorSettings', (ROOT / 'nam_catalog.py').read_text(encoding='utf-8'))     # (never in settings.json)

class PageLookTests(unittest.TestCase):
    """The page's look (docs/FLOOR-SETTINGS.md "What the player sees"): its two arrangements, its controls and what they
    send, the put-back question, the focus kept across a redraw. floor_settings.js in a stand-in document that knows
    focus; the data from page_view with the change tests' stand-in Floor (stock defaults and made-up changes)."""

    DOC = """
const node = tag => ({tag, className: '', textContent: '', children: [], style: {setProperty() {}}, attrs: {}, disabled: false, hidden: false,
  title: '', value: '', append(...k) { this.children.push(...k); }, appendChild(k) { this.children.push(k); },
  replaceChildren(...k) { const a = window.document.activeElement; if (a && this.contains(a)) window.document.activeElement = null; this.children = k; },
  setAttribute(k, v) { this.attrs[k] = v; }, focus() { window.document.activeElement = this; }, contains(n) { return n === this || this.children.some(c => c.contains && c.contains(n)); }});
globalThis.window = {document: {head: node('head'), getElementById: () => null, createElement: node, activeElement: null}};
"""
    HELP = """
const S = window.FloorSettings;
const all = (n, f) => [...(f(n) ? [n] : []), ...(n.children || []).flatMap(c => all(c, f))];
const text = n => n.hidden ? '' : [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const rows = el => all(el, n => n._id !== undefined).map(n => n._id);
const key = (el, k) => all(el, n => n._key === k)[0];
const button = (el, words) => all(el, n => n.tag === 'button' && n.textContent === words)[0];
const tabs = el => all(el, n => n.attrs.role === 'tab');
const ticks = el => all(el, n => n.tag === 'input').map(t => [Number(t.id.slice(8)), t.checked, t.disabled]);
const sent = [], back = [];
const page = () => S.Page(c => sent.push(c), m => back.push(m));
"""

    def run_js(self, expression, before='', extra=''):
        import test_workbench_floor_send as packs_tests
        from test_workbench_floor_send import run_js_source
        if not packs_tests.NODE:
            self.skipTest('node is not installed')
        return run_js_source(self.DOC + (ROOT / 'floor_settings.js').read_text(encoding='utf-8') + self.HELP + extra + before, expression)

    def data(self, values=None, changing=True, said=None, locked=()):
        from test_floor_settings_change import FakeFloor, changes, reading as change_reading, stock_values as stock
        values = values if values is not None else stock(i57=OWN_MARKER)
        found = change_reading(values, ('meter', 'irfilter'))
        made = changes(FakeFloor(values), values, feat=('meter', 'irfilter')) if changing else None
        if made is not None:
            made.said, made.locked = dict(said or {}), set(locked)
        return floor_settings.page_view(found, change=made, listing=LISTING)

    def made_up(self):
        from test_floor_settings_change import stock_values as stock
        return stock(i57=OWN_MARKER, i73=1, i18=3, i25=False)       # (Snapshot Edits, Preset Mode Switches, LED Ring Brightness)

    def test_both_arrangements_hold_the_same_rows_and_the_columns_are_the_drawings(self):
        data = self.data(self.made_up())
        got = self.run_js("(() => { const p = page(); p.set(D); p.arrange('columns'); const cols = rows(p.el);"
                          " const shape = S.columnsView(S.settingsView(D, false)).map(c => c.map(g => g.name + (g.note ? ' ' + g.note : '')));"
                          " p.arrange('groups'); const names = tabs(p.el).map(t => text(t)); const each = [];"
                          " for (const k of names.keys()) { tabs(p.el)[k].onclick(); each.push(...rows(p.el)); }"
                          " return {cols, each, shape, names}; })()", f'const D = {json.dumps(data)};')
        self.assertEqual(got['shape'], [['Ins/Outs page 1 and 2'], ['Ins/Outs page 3 and 4', 'Displays'], ['Preferences', 'Unbound'],
                                        ['MIDI/Tempo'], ['Footswitches', 'EXP Pedals']])
        self.assertEqual(got['names'], ['Ins/Outs', 'Preferences 1 changed', 'MIDI/Tempo', 'Footswitches 1 changed', 'EXP Pedals',
                                        'Displays 1 changed', 'Unbound'])
        shown = [r['id'] for c in data['categories'] for pg in c['pages'] for r in pg['rows']]
        self.assertEqual(sorted(got['cols']), sorted(shown))
        self.assertEqual(got['each'], shown)                                    # (the list by group: the Floor's own order)
        self.assertEqual(len(shown), len(set(shown)))

    def test_changed_only_drops_the_empty_groups_and_keeps_the_columns_order(self):
        data = self.data(self.made_up())
        got = self.run_js("(() => { const p = page(); p.set(D); p.arrange('columns'); button(p.el, 'Changed only').onclick();"
                          " const shape = S.columnsView(S.settingsView(D, true)).map(c => c.map(g => g.name));"
                          " const cols = rows(p.el); p.arrange('groups'); const names = tabs(p.el).map(t => text(t));"
                          " return {shape, cols, names, pressed: button(p.el, 'Changed only').attrs['aria-pressed'], focused: window.document.activeElement._key}; })()",
                          f'const D = {json.dumps(data)};')
        self.assertEqual(got['shape'], [['Displays'], ['Preferences'], ['Footswitches']])
        self.assertEqual(sorted(got['cols']), [18, 25, 73])
        self.assertEqual(got['names'], ['Preferences 1 changed', 'Footswitches 1 changed', 'Displays 1 changed'])
        self.assertEqual((got['pressed'], got['focused']), ('true', 'only'))

    def test_what_each_state_shows(self):
        made_up = self.made_up()
        on, off = self.data(made_up), self.data(made_up, changing=False)
        said = self.data({**made_up, 65: True}, said={65: {'state': 'changed', 'was': 0}, 18: {'state': 'sending'}})
        got = self.run_js("(() => { const out = {}; const p = page();"
                          " for (const [name, d] of Object.entries({noAnswer: {state: 'no-answer'}, off: {state: 'off'}, unreadable: {state: 'unreadable'}})) {"
                          "   p.set(d); out[name] = [text(p.el), !!button(p.el, 'Changed only'), all(p.el, n => n.className === 'fs-foot')[0].children.length]; }"
                          " p.set(ON); out.on = [text(all(p.el, n => n.className === 'fs-foot')[0]), all(p.el, n => n.tag === 'select').length,"
                          "   all(p.el, n => n.attrs.role === 'radiogroup').length, all(p.el, n => n.className === 'fs-v').map(n => n.textContent).length];"
                          " p.set(OFF); out.off2 = [text(all(p.el, n => n.className === 'fs-foot')[0]), all(p.el, n => n.tag === 'select').length,"
                          "   all(p.el, n => n.attrs.role === 'radiogroup').length, all(p.el, n => n.className === 'fs-v').length];"
                          " p.set(SAID); p.arrange('columns'); const row = id => all(p.el, n => n._id === id)[0];"
                          " out.columns = [text(row(65)), text(row(18)), row(18).attrs['aria-busy'], text(row(73))];"
                          " p.arrange('groups'); tabs(p.el)[1].onclick(); out.groups = [text(row(65)), text(row(73))];"
                          " out.dot = all(row(73), n => n.className === 'fs-dot').map(d => d.attrs['aria-label']);"
                          " return out; })()",
                          f'const ON = {json.dumps(on)}; const OFF = {json.dumps(off)}; const SAID = {json.dumps(said)};')
        self.assertEqual(got['noAnswer'], ['Floor settings Your Floor did not answer when HX Edit opened. Check that it is on, connected and '
                                           'running HX Unbound firmware. Then close HX Edit and open it again.', False, 0])
        self.assertEqual(got['off'], ['Floor settings Asking the Floor is turned off in settings.json (floorFirmwareAsk).', False, 0])
        self.assertEqual(got['unreadable'], ['Floor settings The Floor’s answer could not be read.', False, 0])
        # changing on: the ok rows are controls, the rest plain grey words; off: every row plain, and the legend says so
        self.assertEqual(got['on'][0], 'Grey values can only be changed on the Floor. not the Floor’s default')
        self.assertEqual(got['on'][1] + got['on'][2], 23)                         # (the 20 stock ok rows and our three)
        shown = sum(len(pg['rows']) for c in off['categories'] for pg in c['pages'])
        self.assertEqual(got['off2'], ['These can only be changed on the Floor. not the Floor’s default', 0, 0, shown])
        # a row's message: a line under it (columns: without its default; the list by group: its default too)
        self.assertEqual(got['columns'][0], 'Tap Tempo Pitch Authentic Transparent Changed. It was Authentic. Put back')
        self.assertEqual(got['columns'][1], 'Preset Mode Switches 8 Presets Preset/Stomp Stomp/Preset Preset/Snap Snap/Preset Snap/Stomp '
                                            'Stomp/Snap 8 Snapshots Changing it on the Floor…')
        self.assertEqual(got['columns'][2], 'true')
        self.assertEqual(got['columns'][3], 'Snapshot Edits Recall Discard')
        self.assertEqual(got['groups'], ['Tap Tempo Pitch Authentic Transparent default: Authentic Changed. It was Authentic. Put back',
                                         'Snapshot Edits Recall Discard default: Recall'])
        self.assertEqual(got['dot'], ['Not the Floor’s default, default: Recall'])

    def test_what_a_switch_a_drop_down_and_put_back_send(self):
        data = self.data({**self.made_up(), 65: True}, said={65: {'state': 'changed', 'was': 0}})
        busy = dict(data, changing=True)
        got = self.run_js("(() => { const p = page(); p.set(D); p.arrange('columns');"
                          " const sw = id => all(p.el, n => n._key && n._key.startsWith('pick:' + id + ':'));"
                          " sw(73)[0].onclick(); sw(73)[1].onclick();"                    # (Recall; Discard is shown: nothing)
                          " let e = {key: 'ArrowRight', preventDefault() {}}; sw(136)[0].onkeydown(e);"
                          " const moved = window.document.activeElement._key;"
                          " const sel = key(p.el, 'pick:20'); sel.value = '1'; sel.onchange();"
                          " button(p.el, 'Put back').onclick();"
                          " const before = sent.length; p.set(B);"
                          " sw(73)[0].onclick(); sw(136)[1].onkeydown(e);"
                          " return {sent, moved, after: sent.length - before, disabled: [key(p.el, 'pick:20').disabled, sw(73)[0].attrs['aria-disabled'],"
                          "   button(p.el, 'Put back').disabled]}; })()",
                          f'const D = {json.dumps(data)}; const B = {json.dumps(busy)};')
        self.assertEqual(got['sent'], [{'id': 73, 'to': 0, 'from': 1}, {'id': 136, 'to': 1, 'from': 0},
                                       {'id': 20, 'to': 1, 'from': 0}, {'id': 65, 'to': 0, 'from': 1}])
        self.assertEqual(got['moved'], 'pick:136:1')                              # (the arrow moved the focus along and picked)
        self.assertEqual(got['after'], 0)                                          # (while a change runs nothing is sent)
        self.assertEqual(got['disabled'], [True, 'true', True])

    def test_the_focus_survives_a_redraw(self):
        data = self.data(self.made_up())
        after = self.data({**self.made_up(), 136: 1}, said={136: {'state': 'changed', 'was': 0}})
        other = self.data({**self.made_up(), 136: 1, 26: False})
        got = self.run_js("(() => { const p = page(); p.set(D); p.arrange('columns');"
                          " const radio = key(p.el, 'pick:136:1'); radio.onclick(); window.document.activeElement = null;"
                          " p.set(A); const one = window.document.activeElement, fresh = one === key(p.el, 'pick:136:1') && one !== radio;"
                          " const sel = key(p.el, 'pick:20'); sel.focus(); p.set(O); const two = window.document.activeElement;"
                          " return [one && one._key, fresh, two && two._key, two === key(p.el, 'pick:20') && two !== sel]; })()",
                          f'const D = {json.dumps(data)}; const A = {json.dumps(after)}; const O = {json.dumps(other)};')
        self.assertEqual(got, ['pick:136:1', True, 'pick:20', True])

    # what the columns need at each row height (33 px down to 28): made-up, of the size the Workbench's page measures
    NEED = {'w': 1390, 'hs': [490, 479, 466, 455, 442, 431]}

    def test_the_room_decides_the_arrangement_and_the_rows(self):
        """Columns whenever the width has room: tighter rows first, then the columns scroll; the list by group only for a
        width without room, or a height under two thirds of the tightest columns."""
        rooms = {'tall': [1600, 600], 'exact': [1390, 490], 'short20': [1600, 470], 'tightest': [1600, 431],
                 'scroll': [1600, 400], 'twoThirds': [1600, 288], 'tooLow': [1600, 287], 'narrow': [1389, 900],
                 'noBar': [1395, 400], 'unmeasured': [0, 0]}
        got = self.run_js(f"Object.fromEntries(Object.entries({json.dumps(rooms)}).map(([k, [w, h]]) => [k, S.choose({{w, h}}, N)]))"
                          " ", f'const N = {json.dumps(self.NEED)};')
        columns = lambda d, scroll=False: {'arrangement': 'columns', 'density': d, 'scroll': scroll}
        groups = {'arrangement': 'groups', 'density': 0, 'scroll': False}
        self.assertEqual(got['tall'], columns(0))
        self.assertEqual(got['exact'], columns(0))
        self.assertEqual(got['short20'], columns(2))                             # (466 fits 470: the least tightening)
        self.assertEqual(got['tightest'], columns(5))
        self.assertEqual(got['scroll'], columns(5, True))                        # (still short: the columns scroll)
        self.assertEqual(got['twoThirds'], columns(5, True))
        self.assertEqual(got['tooLow'], groups)
        self.assertEqual(got['narrow'], groups)
        self.assertEqual(got['noBar'], groups)                                   # (scrolling needs a scrollbar's width more)
        self.assertIsNone(got['unmeasured'])
        # one way only as the height grows: never back and forth at an edge
        walk = self.run_js(f"Array.from({{length: 400}}, (_, k) => S.choose({{w: 1600, h: 200 + k}}, N)).map(c => c.arrangement + c.density + c.scroll)",
                           f'const N = {json.dumps(self.NEED)};')
        changes = [b for a, b in zip(walk, walk[1:]) if a != b]
        self.assertEqual(changes, ['columns5true', 'columns5false', 'columns4false', 'columns3false', 'columns2false',
                                   'columns1false', 'columns0false'])

    SIZED = """
const H = [490, 479, 466, 455, 442, 431], made = window.document.createElement;
// (the stand-in document's sizes: the columns' copy as wide and tall as NEED says for its row height)
window.document.createElement = t => Object.defineProperties(made(t), {
  offsetWidth: {get() { return /fs-cols/.test(this.className) ? 1390 : 0; }},
  offsetHeight: {get() { const d = /fs-d(\\d)/.exec(this.className); return /fs-cols/.test(this.className) ? H[d ? Number(d[1]) : 0] : 0; }}});
const sized = (w, h) => { const p = page(); p.el.isConnected = true; const body = p.el.children[2]; body.clientWidth = w; body.clientHeight = h; return p; };
const grid = p => key(p.el, 'scroll:cols');
"""

    def test_the_page_measures_each_row_height_and_tightens_in_place(self):
        data = self.data(self.made_up())
        got = self.run_js("(() => { const p = sized(1600, 470); p.set(D); const out = {need: p.need(), first: [p.fit(), grid(p).className]};"
                          " const g = grid(p), sel = key(p.el, 'pick:20'); sel.focus();"
                          " p.el.children[2].clientHeight = 600; p.arrange(null);"
                          " out.taller = [p.fit(), grid(p).className, grid(p) === g, window.document.activeElement === sel];"
                          " p.el.children[2].clientHeight = 400; p.arrange(null); out.scroll = [p.fit(), grid(p).className, grid(p) === g];"
                          " p.el.children[2].clientHeight = 250; p.arrange(null); out.low = [p.fit(), tabs(p.el).length];"
                          " p.el.children[2].clientHeight = 470; p.el.children[2].clientWidth = 1300; p.arrange(null); out.narrow = p.fit().arrangement;"
                          " return out; })()", f'const D = {json.dumps(data)};', self.SIZED)
        self.assertEqual(got['need'], {'w': 1390, 'h': 490, 'hs': [490, 479, 466, 455, 442, 431]})
        self.assertEqual(got['first'], [{'arrangement': 'columns', 'density': 2, 'scroll': False}, 'fs-cols fs-d2'])
        # (a new height: the same columns, their rows changed in place; the focus stays)
        self.assertEqual(got['taller'], [{'arrangement': 'columns', 'density': 0, 'scroll': False}, 'fs-cols fs-d0', True, True])
        self.assertEqual(got['scroll'], [{'arrangement': 'columns', 'density': 5, 'scroll': True}, 'fs-cols fs-d5', True])
        self.assertEqual(got['low'], [{'arrangement': 'groups', 'density': 0, 'scroll': False}, 7])
        self.assertEqual(got['narrow'], 'groups')

    def test_the_scrolled_place_and_the_focus_survive_a_redraw_in_the_scrolling_columns(self):
        data = self.data(self.made_up())
        other = self.data({**self.made_up(), 136: 1, 26: False})
        got = self.run_js("(() => { const p = sized(1600, 400); p.set(D); grid(p).scrollTop = 180; const sel = key(p.el, 'pick:20'); sel.focus();"
                          " const g = grid(p); p.set(O); const now = window.document.activeElement;"
                          " return [p.fit().scroll, grid(p) !== g, grid(p).scrollTop, now && now._key, now !== sel]; })()",
                          f'const D = {json.dumps(data)}; const O = {json.dumps(other)};', self.SIZED)
        self.assertEqual(got, [True, True, 180, 'pick:20', True])

    def test_nothing_is_drawn_again_when_nothing_changed(self):
        data = self.data(self.made_up())
        got = self.run_js("(() => { const p = page(); p.set(D); p.arrange('columns'); const body = p.el.children[2], first = body.children[0];"
                          " p.set(JSON.parse(JSON.stringify(D))); const same = body.children[0] === first;"
                          " const sel = key(p.el, 'pick:20'); p.arrange(null); const still = key(p.el, 'pick:20') === sel;"
                          " p.set(Object.assign({}, D, {readAt: '10:00'})); return [same, still, body.children[0] === first]; })()",
                          f'const D = {json.dumps(data)};')
        self.assertEqual(got, [True, True, False])

    def test_the_groups_list_moves_with_the_arrow_keys(self):
        data = self.data(self.made_up())
        got = self.run_js("(() => { const p = page(); p.set(D); p.arrange('groups'); const e = {key: 'ArrowDown', preventDefault() {}};"
                          " tabs(p.el)[0].onkeydown(e); const one = tabs(p.el).map(t => t.attrs['aria-selected']);"
                          " tabs(p.el)[1].onkeydown({key: 'ArrowUp', preventDefault() {}}); tabs(p.el)[0].onkeydown({key: 'ArrowUp', preventDefault() {}});"
                          " return [one, tabs(p.el).map(t => t.attrs.tabindex), window.document.activeElement._key,"
                          " all(p.el, n => n.attrs.role === 'tabpanel')[0].attrs['aria-labelledby']]; })()",
                          f'const D = {json.dumps(data)};')
        self.assertEqual(got[0], ['false', 'true', 'false', 'false', 'false', 'false', 'false'])
        self.assertEqual(got[1], ['-1', '-1', '-1', '-1', '-1', '-1', '0'])          # (up from the first: the last)
        self.assertEqual(got[2:], ['group:Unbound', 'fs-tab-Unbound'])

    BACK = {'state': 'asking', 'open': True, 'copyAt': '2026-12-14T19:42:05',
            'groups': {'ticked': [{'id': 73, 'name': 'Snapshot Edits', 'now': 'Recall', 'was': 'Discard', 'ours': False},
                                  {'id': 18, 'name': 'Preset Mode Switches', 'now': '8 Presets', 'was': 'Preset/Snap', 'ours': False}],
                       'asked': [{'id': 0, 'name': '1/4" Outputs', 'now': 'Line', 'was': 'Instrument', 'ours': False}],
                       'floor': [{'id': 7, 'name': 'Sample Rate', 'now': '48 kHz', 'was': '96 kHz', 'ours': False, 'because': 'later'}]}}

    def test_the_put_back_question(self):
        data = dict(self.data(), putBack=self.BACK)
        got = self.run_js("(() => { const p = page(); p.set(D); const out = {asking: S.asking(D), text: text(p.el), ticks: ticks(p.el)};"
                          " out.button = button(p.el, 'Put back 2 settings').disabled;"
                          " all(p.el, n => n.id === 'fs-tick-0')[0].checked = true; all(p.el, n => n.id === 'fs-tick-0')[0].onchange();"
                          " button(p.el, 'Put back 3 settings').onclick();"
                          " for (const id of [73, 18, 0]) { const t = all(p.el, n => n.id === 'fs-tick-' + id)[0]; t.checked = false; t.onchange(); }"
                          " out.none = button(p.el, 'Put back 0 settings').disabled;"
                          " button(p.el, 'Leave them as they are').onclick();"
                          " button(p.el, 'Show all settings').onclick(); out.all = [text(p.el.children[1]), rows(p.el).length > 50];"
                          " button(p.el, 'Put your settings back').onclick(); out.again = text(p.el.children[0]);"
                          " out.back = back; return out; })()", f'const D = {json.dumps(data)};')
        self.assertTrue(got['asking'])
        self.assertTrue(got['text'].startswith('Put your settings back? Your Floor’s settings are back at their defaults, as after a '
                                               'firmware install. Show all settings What you had on December 14 '
                                               'Snapshot Edits Recall → Discard Preset Mode Switches 8 Presets → Preset/Snap '
                                               '1/4" Outputs Changes how loud the outputs are. Tick it to put it back. Line → Instrument '
                                               'Put back 2 settings Leave them as they are Set these on the Floor HX Edit doesn’t change these. '
                                               'Sample Rate 96 kHz'), got['text'])
        self.assertEqual(got['ticks'], [[73, True, False], [18, True, False], [0, False, False]])
        self.assertEqual((got['button'], got['none']), (False, True))
        self.assertEqual(got['back'], [{'do': 'putBack', 'ids': [73, 18, 0], 'at': '2026-12-14T19:42:05'},
                                       {'do': 'leave', 'at': '2026-12-14T19:42:05'}])
        self.assertEqual(got['all'], ['Your Floor’s settings are back at their defaults, as after a firmware install. Put your settings back', True])
        self.assertTrue(got['again'].startswith('Put your settings back?'))

    def test_all_of_them_went(self):
        """The rows stay listed as they were, the button keeps the run's count, and the focus goes to Done."""
        base, none = self.data(), {'ticked': [], 'asked': [], 'floor': []}
        ask = dict(self.BACK, groups=dict(none, ticked=self.BACK['groups']['ticked']))
        first = {'id': 73, 'name': 'Snapshot Edits', 'state': 'changed'}
        run = dict(ask, state='running', progress={'done': 1, 'of': 2, 'id': 18}, results=[first],
                   counts={'ticked': 1, 'went': 1, 'same': 0, 'notWent': 0}, groups=dict(none, ticked=ask['groups']['ticked'][1:]))
        done = dict(ask, state='done', open=False, groups=none, results=[first, {'id': 18, 'name': 'Preset Mode Switches', 'state': 'changed'}],
                    counts={'ticked': 2, 'went': 2, 'same': 0, 'notWent': 0})
        got = self.run_js("(() => { const p = page(); p.set(A); button(p.el, 'Put back 2 settings').focus();"
                          " button(p.el, 'Put back 2 settings').onclick(); p.set(R);"
                          " const running = !!button(p.el, 'Put back 2 settings'); window.document.activeElement = window.document.body; p.set(D);"
                          " return {running, text: text(p.el), focused: window.document.activeElement._key}; })()",
                          ' '.join(f'const {n} = {json.dumps(dict(base, putBack=b))};' for n, b in (('A', ask), ('R', run), ('D', done))))
        self.assertTrue(got['running'])
        self.assertTrue(got['text'].startswith('Your settings are back Show all settings What you had on December 14 '
                                               'Snapshot Edits Put back. Recall → Discard '), got['text'])
        self.assertEqual(got['focused'], 'act:done')
        # one left unticked: the heading says only what went
        left = dict(done, open=True, groups=dict(none, asked=[{'id': 0, 'name': '1/4" Outputs', 'now': 'Line', 'was': 'Instrument', 'ours': False}]))
        self.assertEqual(self.run_js('S.backView(L).title', f'const L = {json.dumps(dict(base, putBack=left))};'), 'The settings you ticked are back')

    def test_while_it_runs_and_after(self):
        base = self.data(locked=(20,))
        running = dict(self.BACK, state='running', progress={'done': 1, 'of': 2, 'id': 18},
                       results=[{'id': 73, 'name': 'Snapshot Edits', 'state': 'changed'}], counts={'ticked': 1, 'went': 1, 'same': 0, 'notWent': 0})
        done = dict(self.BACK, state='done', results=[{'id': 73, 'name': 'Snapshot Edits', 'state': 'changed'},
                                                      {'id': 18, 'name': 'Preset Mode Switches', 'state': 'refused'}],
                    counts={'ticked': 2, 'went': 1, 'same': 0, 'notWent': 1},
                    groups=dict(self.BACK['groups'], ticked=[self.BACK['groups']['ticked'][1],
                                                             {'id': 20, 'name': 'Up/Down Switches', 'now': 'Banks', 'was': 'Snapshots', 'ours': False}]))
        closed = dict(done, open=False, groups={'ticked': [], 'asked': [], 'floor': []})
        got = self.run_js("(() => { const out = {}; const p = page(); p.set(A); p.set(R);"
                          " out.running = [text(p.el.children[2]), ticks(p.el), button(p.el, 'Put back 2 settings').disabled, button(p.el, 'Leave them as they are').disabled];"
                          " p.set(F); out.done = [text(p.el.children[2]), ticks(p.el), all(p.el, n => n.tag === 'button').map(b => b.textContent)];"
                          " const t = all(p.el, n => n.id === 'fs-tick-18')[0]; t.checked = true; t.onchange();"
                          " out.again = !!button(p.el, 'Put back 1 setting'); button(p.el, 'Done').onclick(); out.after = [back.slice(), text(p.el.children[0])];"
                          " const q = page(); q.set(A); q.set(C); button(q.el, 'Done').onclick(); out.closed = [back.length, text(q.el.children[0])];"
                          " return out; })()",
                          f'const A = {json.dumps(dict(base, putBack=self.BACK))}; const R = {json.dumps(dict(base, changing=True, putBack=running))};'
                          f' const F = {json.dumps(dict(base, putBack=done))}; const C = {json.dumps(dict(base, putBack=closed))};')
        text, ticks_, put, leave = got['running']
        self.assertIn('Snapshot Edits Put back. Recall → Discard Preset Mode Switches Putting it back… 8 Presets → Preset/Snap', text)
        self.assertIn('Putting back 2 of 2…', text)
        self.assertEqual(ticks_, [[73, True, True], [18, True, True], [0, False, True]])      # (greyed; the run's rows ticked)
        self.assertEqual((put, leave), (True, True))
        text, ticks_, buttons = got['done']
        self.assertIn('Preset Mode Switches The Floor refused the change 8 Presets → Preset/Snap', text)
        self.assertIn('Done 1 of 2 put back.', text)
        # after the results nothing is ticked; a row that did not go may be ticked again, a locked one never
        self.assertEqual(ticks_, [[73, False, True], [18, False, False], [20, False, True], [0, False, False]])
        self.assertEqual([b for b in buttons if b], ['Show all settings', 'Done'])
        self.assertTrue(got['again'])
        self.assertEqual(got['after'][0], [{'do': 'leave', 'at': '2026-12-14T19:42:05'}])        # (Done answers as Leave them)
        self.assertTrue(got['after'][1].startswith('Floor settings Read from your Floor at'))
        self.assertEqual(got['closed'][0], 1)                                     # (a question already closed: nothing to answer)
        self.assertTrue(got['closed'][1].startswith('Floor settings'))


if __name__ == '__main__':
    unittest.main()
