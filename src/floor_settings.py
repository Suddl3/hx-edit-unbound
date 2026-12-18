"""The Floor's Global Settings, read only, for the Workbench's Floor settings page (docs/FLOOR-SETTINGS.md).

One request, editor command 85 (0x55, "read all settings"), the one HX Edit's own backup sends. It only reads: nothing
here sends any other command, and nothing changes a setting. It goes on the channel floor_firmware.ask_floor opened for
its 0x4f question, right after a 0x4f answer this editor understands (Reading.take), with its own time limit; any error
means "not read", and the 0x4f answer stays what it was.

The answer (seen in TonePush's capture of HX Edit backing up an HX Stomp on 3.80 firmware): the reply's result (key 0x68)
is a MessagePack string (0xda) whose bytes are a second MessagePack message, a map of five groups:
    {0: [{150: value}, ... {164: value}],      the second store (Mic In Low Cut, USB In 1/2 ...)
     1: [{190: value}, ...],                   the Global EQ (not shown)
     2: [{0: value}, ... {136: value}],        the main table, ours included
     3: [...],                                 the tuner (not shown)
     4: [...] or nil}                          L6 LINK (not shown)
Each item is a map of one ID to its value: nil, true / false, a whole number or a 32-bit float. hx_ctl's Channel.request
unpacks the reply with raw=True, so the string comes back as its bytes, untouched; it is unpacked again here.

Which settings the page lists, and in which words: floor_settings_list.json, made from the firmware repo's
settings_list.json (hx-unbound-floor helix-floor/docs) by `python src/floor_settings.py list <settings_list.json>`.
Our own settings are shown only when the build on the Floor says it has them (own_ids).
"""
from datetime import datetime
import json
from pathlib import Path
import sys
import time

import floor_unbound

LIST = Path(__file__).with_name('floor_settings_list.json')
FIRMWARE = '3.80.0'                 # the stock firmware the list was checked against (every HX Unbound Floor build is on it)
SETTINGS_COMMAND = 0x55             # 85: read all settings (stock; HX Edit's backup). The only command this module sends.
TIME_LIMIT = 1.0                    # seconds for the whole answer, on top of the 0x4f question
GROUPS = {0: range(150, 165), 2: range(0, 137)}     # the groups the page uses, and the IDs each holds
FLOOR_PRODUCT = 'pid_4248'          # the Helix Floor's USB product id, as the device path spells it (nam_inventory)
MARKER_ID, MAGIC = 57, 0x5E7        # hx-unbound-floor floor/settings.py: ID 57 holds MAGIC << 20 | a bit per declared ID
CATEGORIES = ('Ins/Outs', 'Preferences', 'MIDI/Tempo', 'Footswitches', 'EXP Pedals', 'Displays', 'Unbound')

# Our own settings, where the page shows them and what says the build has them. `bit`: the ID's bit in the marker
# (floor/settings.py POOL.index); `feat`: the word the build's 0x4f answer lists for the feature (floor/unbound_info.py
# FEATURES). 118 and 119 are Look A's, which labels and places them itself, outside the marker's framework, and the 0x4f
# answer has no word for Look A: nothing says a build has them, so they stay hidden. (The marker's bit for 118 is the IR
# filter of older builds, which used that ID: it says nothing about Look A.)
OURS = {
    118: {'category': 'Preferences', 'page': '2', 'knob': 5, 'bit': None, 'feat': None},
    119: {'category': 'Preferences', 'page': '2', 'knob': 6, 'bit': None, 'feat': None},
    61: {'category': 'Unbound', 'page': 'IR/NAM Filter', 'knob': 1, 'bit': 4, 'feat': 'irfilter'},
    74: {'category': 'Unbound', 'page': 'DSP Meter', 'knob': 1, 'bit': 7, 'feat': 'meter'},
    122: {'category': 'Unbound', 'page': 'DSP Meter', 'knob': 2, 'bit': 12, 'feat': 'meter'},
}
UNBOUND_PAGES = ('DSP Meter', 'IR/NAM Filter')      # the Floor's order (floor/settings.py: SETTINGS_ORDER, then the module)

# The second store's menu settings: their ranges are not known (GLOBAL_SETTINGS.md), so only the values seen are listed.
# `number`: a value that is not listed is shown as its number, with nothing more (a frequency, a level).
SECOND_STORE = {
    150: {'words': [[19.9, 'Off']], 'number': True},
    153: {'words': [], 'number': True},
    156: {'words': [[1, 'Multi'], [2, '1/4"+XLR'], [3, '1/4"'], [4, 'XLR'], [5, 'Digital']]},
    158: {'words': [[1, 'Multi'], [2, '1/4"'], [3, 'XLR']]},
    159: {'words': [[1, 'Multi'], [2, '1/4"'], [3, 'XLR'], [4, 'L6 LINK 1/2'], [5, 'L6 LINK 3/4'], [6, 'S/PDIF']]},
    160: {'words': [[1, 'Guitar'], [5, 'Mic']]},
    161: {'words': [[1, 'Guitar'], [5, 'Mic']]},
    164: {'words': [], 'number': True},
}


class Unreadable(ValueError):
    """The Floor answered, but not in the shape this module reads."""


# ---- the list -----------------------------------------------------------------------------------------------------

CHANGE_TYPES = ('int', 'bool')     # the types a change may be sent as (never a float)


def _may_change(pc, kind, low, high, words):
    """Whether a row may be changed from the page (floor_settings_change): the firmware list marks it `ok`, its type is a
    whole number or on / off, and every value of its range has a word."""
    if pc != 'ok' or kind not in CHANGE_TYPES or not words:
        return False
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (low, high)):
        return False
    if kind == 'bool' and (low, high) != (0, 1):
        return False
    return len(words) == high - low + 1


def build_list(source):
    """floor_settings_list.json from the firmware repo's settings_list.json (its parsed contents): the rows of the
    Floor's own menu and our own settings (not the marker), with only what the page needs. pc and type: the firmware
    list's, the fields under `ours` in place of the stock ones for our own settings; change: whether the page may offer
    a change (_may_change)."""
    rows = []
    for item in source['settings']:
        sid = item['id']
        if sid in OURS:
            own = item.get('ours') or {}
            place = OURS[sid]
            row = {'id': sid, 'group': 2, 'name': own['label'], 'category': place['category'], 'page': place['page'],
                   'knob': place['knob'], 'words': [[i, w] for i, w in enumerate(own['words'])],
                   'default': own.get('default', item.get('default')), 'ours': True}
            pc, kind = own.get('pc', item.get('pc')), own.get('type', item.get('type'))
            low, high = own.get('min', 0), own.get('max', item.get('max'))
            row.update(_rules(pc, kind, _may_change(pc, kind, low, high, own['words']), low, high, own.get('why', item.get('why'))))
            rows.append(row)
            continue
        if not item.get('page'):
            continue                                        # (not on the Floor's menu: Variax, the tuner, other models)
        category, _, page = item['page'].rpartition(' ')
        row = {'id': sid, 'group': 0 if item.get('group') == 'dsp' else 2, 'name': item['label'], 'category': category,
               'page': page, 'knob': item['knob'], 'default': item['default']}
        if sid in SECOND_STORE:
            row.update(SECOND_STORE[sid])
        elif item.get('words'):
            row['words'] = [[item['min'] + i, w] for i, w in enumerate(item['words'])]
        else:
            row['number'] = True
        if item.get('unit'):
            row['unit'] = item['unit']
        may = sid not in SECOND_STORE and bool(item.get('words')) and _may_change(
            item.get('pc'), item.get('type'), item.get('min'), item.get('max'), item['words'])
        row.update(_rules(item.get('pc'), item.get('type'), may, item.get('min'), item.get('max'), item.get('why')))
        rows.append(row)
    order = {name: i for i, name in enumerate(CATEGORIES)}
    rows.sort(key=lambda r: (order[r['category']],
                             UNBOUND_PAGES.index(r['page']) if r['category'] == 'Unbound' else int(r['page']), r['knob']))
    return {'about': "The Helix Floor's Global Settings that the Floor settings page shows, in the order of the Floor's "
                     "menu (src/floor_settings.py build_list, from hx-unbound-floor helix-floor/docs/settings_list.json). "
                     "words: [value, the Floor's word]; number: a value without a word is shown as its number.",
            'firmware': FIRMWARE, 'settings': rows}


def _rules(pc, kind, may, low=None, high=None, why=None):
    """pc, type and change; for a row other than `ok` the firmware list's reason (why, written for developers: the page
    has its own words, floor_settings.js WORDS); for an `ask` row that is a whole number or on / off, its range when the
    firmware list knows it ([min, max], what a put-back after a firmware install checks: floor_settings_keep.sendable)."""
    rules = {'pc': pc or 'no'}
    if kind:
        rules['type'] = kind
    rules['change'] = bool(may)
    if rules['pc'] != 'ok' and isinstance(why, str) and why:
        rules['why'] = why
    if rules['pc'] == 'ask' and kind in CHANGE_TYPES and all(isinstance(v, int) and not isinstance(v, bool) for v in (low, high)) \
            and low <= high and (kind != 'bool' or (low, high) == (0, 1)):
        rules['range'] = [low, high]
    return rules


def load_list(path=LIST):
    return json.loads(Path(path).read_text(encoding='utf-8'))


# ---- the request and the answer -----------------------------------------------------------------------------------

def ask(channel, limit=TIME_LIMIT, clock=time.monotonic):
    """Send command 85 on an open hx_ctl Channel and return the reply's result. The whole answer has `limit` seconds:
    hx_ctl gives each read of the stream its own timeout, so each read here gets only what is left. (The stream's own
    read, which every hx_ctl goes through: the launcher's is helix-lt-nam's, older than hx-unbound-floor's.) Raises what
    the channel raises (a refusal, a timeout, a broken link)."""
    end = clock() + limit
    stream = getattr(channel, 'st', None)
    read = getattr(stream, 'read', None)
    if callable(read):
        def bounded(n, timeout, what):
            left = end - clock()
            if left <= 0:
                raise TimeoutError(f'no whole answer within {limit:g} s')
            return read(n, min(timeout, left), what)
        stream.read = bounded
    try:
        # (params {} as HX Edit sends them; pending_wait 0: a "completes later" status is not waited for)
        return channel.request(SETTINGS_COMMAND, {}, timeout=limit, pending_wait=0)
    finally:
        if callable(read):
            stream.read = read


def unpack(result):
    """{ID: value} of groups 0 and 2 from the reply's result: the bytes of the MessagePack string (an already unpacked
    map is taken as it is). Raises Unreadable for anything else. A value that is not nil, true / false or a number is
    left out (shown as missing); an ID outside its group's range is ignored."""
    import msgpack
    if isinstance(result, (bytes, bytearray)):
        try:
            inner = msgpack.unpackb(bytes(result), raw=True, strict_map_key=False)
        except Exception as error:
            raise Unreadable(f'the settings do not unpack: {type(error).__name__}: {error}') from None
    elif isinstance(result, dict):
        inner = result
    else:
        raise Unreadable(f'the answer is {type(result).__name__}, not a MessagePack string')
    if not isinstance(inner, dict):
        raise Unreadable(f'the settings are {type(inner).__name__}, not a map of groups')
    values = {}
    for group, ids in GROUPS.items():
        items = inner.get(group)
        if not isinstance(items, list):
            raise Unreadable(f'group {group} is missing')
        for item in items:
            if not isinstance(item, dict) or len(item) != 1:
                raise Unreadable(f'group {group} has an item that is not one ID and its value')
            (sid, value), = item.items()
            if isinstance(sid, bool) or not isinstance(sid, int) or sid not in ids:
                continue
            if value is None or isinstance(value, (bool, int, float)):
                values[sid] = value
    return values


def is_floor(path):
    return FLOOR_PRODUCT in str(path or '').lower()


def own_ids(values, feat):
    """Our own settings the build on the Floor has: its marker (ID 57: MAGIC and the ID's bit) and its 0x4f answer's
    feature word both say so. Anything else (a marker of 0 after a stock backup was restored, a feature without its
    word) leaves the row out."""
    marker = values.get(MARKER_ID)
    if isinstance(marker, bool) or not isinstance(marker, int) or marker >> 20 != MAGIC:
        return set()
    words = {w.decode('ascii', 'replace') if isinstance(w, bytes) else w for w in feat or () if isinstance(w, (str, bytes))}
    return {sid for sid, own in OURS.items() if own['bit'] is not None and marker >> own['bit'] & 1 and own['feat'] in words}


def own_of(reading):
    """Which of the list's rows for our own settings a reading shows (own_ids): none for a build that describes its
    settings itself, also when this editor cannot read what it says (floor_unbound: such a build stores them elsewhere,
    so the old IDs' values are not the settings' values, whatever marker an old backup left)."""
    if getattr(reading, 'table', None) is not None or getattr(reading, 'table_state', 'none') != 'none':
        return set()
    return own_ids(getattr(reading, 'values', None) or {}, getattr(reading, 'feat', ()))


# ---- the rows -----------------------------------------------------------------------------------------------------

def _number(value):
    return int(value) if isinstance(value, bool) else value


def _same(a, b):
    a, b = _number(a), _number(b)
    if isinstance(a, float) or isinstance(b, float):
        return abs(a - b) < 1e-3                         # (a float comes as 32 bits: 19.9 is 19.8999996)
    return a == b


def number_text(value, unit=None):
    value = _number(value)
    text = f'{round(value, 2) + 0.0:g}' if isinstance(value, float) else str(value)      # (+ 0.0: no "-0")
    return f'{text} {unit}' if unit else text


def value_text(row, value):
    """(the value in the Floor's words, whether it is a value we know)"""
    for known, word in row.get('words') or ():
        if _same(value, known):
            return word, True
    return number_text(value, row.get('unit')), bool(row.get('number'))


def rows_view(values, listing, shown_own=(), change=None):
    """The page's categories: [{name, ours, pages: [{name, rows: [{id, name, value, default, changed, unknown, missing,
    ours}]}]}], in the Floor's order. A setting the answer does not have is missing (no value); our own settings only
    when shown_own has them. change (floor_settings_change.Changes, when changing is on): a row it may change gets its
    choices and what happened to it this launch (Changes.line)."""
    categories = []
    for row in listing['settings']:
        if row.get('ours') and row['id'] not in shown_own:
            continue
        value = values.get(row['id'])
        default, _ = value_text(row, row['default'])
        line = {'id': row['id'], 'name': row['name'], 'value': None, 'default': default, 'changed': False,
                'unknown': False, 'missing': value is None, 'ours': bool(row.get('ours'))}
        if value is not None:
            line['value'], known = value_text(row, value)
            line['unknown'] = not known
            line['changed'] = not _same(value, row['default'])
        if change is not None:
            line.update(change.line(row, value))
        if not categories or categories[-1]['name'] != row['category']:
            categories.append({'name': row['category'], 'ours': row['category'] == 'Unbound', 'pages': []})
        pages = categories[-1]['pages']
        if not pages or pages[-1]['name'] != row['page']:
            pages.append({'name': row['page'], 'rows': []})
        pages[-1]['rows'].append(line)
    return categories


# ---- one launch's reading -----------------------------------------------------------------------------------------

class Reading:
    """What this launch learned of the Floor's settings, in memory only (never settings.json, so an old reading is never
    shown as today's). state: 'not-asked' (no 0x4f answer, or asking is off), 'not-floor', 'no-answer' (refused, no
    whole answer in time, the link failed), 'unreadable', or 'read' (values, at, ms)."""

    def __init__(self, limit=TIME_LIMIT, clock=time.monotonic, now=datetime.now):
        self.limit, self.clock, self.now = limit, clock, now
        self.state, self.values, self.feat, self.at, self.ms, self.error = 'not-asked', None, (), None, None, None
        # the Unbound settings the 0x4f answer describes (floor_unbound.from_identity: a Table, and 'table', 'none',
        # 'newer' or 'bad')
        self.table, self.table_state = None, 'none'

    def take(self, channel, path, identity):
        """floor_firmware.ask_floor's `then`: the settings request on its open channel, right after the 0x4f answer
        (identity: that answer, its keys as text). Never raises."""
        try:
            if not is_floor(path):
                self.state = 'not-floor'
                return
            self.feat = tuple((identity or {}).get('feat') or ()) if isinstance(identity, dict) else ()
            self.table, self.table_state = floor_unbound.from_identity(identity)
            started = self.clock()
            try:
                result = ask(channel, self.limit, self.clock)
            except Exception as error:
                self.state, self.error = 'no-answer', f'{type(error).__name__}: {error}'[:200]
                return
            finally:
                self.ms = round((self.clock() - started) * 1000)
            try:
                self.values = unpack(result)
            except Unreadable as error:
                self.state, self.error = 'unreadable', str(error)[:200]
                return
            self.state, self.at = 'read', self.now()
        except Exception as error:                  # (never the launch's trouble)
            self.state, self.error = 'no-answer', f'{type(error).__name__}: {error}'[:200]

    def trace_line(self):
        """trace.log's line for this reading (no values), or None when no request was sent."""
        if self.state in ('not-asked', 'not-floor'):
            return None
        line = {'type': 'floorSettings', 'event': self.state, 'ms': self.ms}
        if self.state == 'read':
            line['values'] = len(self.values or {})
            if self.table_state != 'none':
                line['unbound'] = self.table_state
        else:
            line['error'] = self.error
        return line


def page_view(reading, asked=True, listing=None, change=None):
    """What the Workbench's Floor settings page shows (the launcher's menu options, floorSettings), or None when it is
    not shown (not a Helix Floor). {state: 'read' | 'no-answer' | 'unreadable' | 'off', readAt, firmware, categories}.
    change (floor_settings_change.Changes): the values as this launch's changes left them, the rows' controls, and
    `changing` while a change runs.
    No answer to 0x4f is "no answer" too: the page shows values only from a Floor whose HX Unbound firmware said so
    (stock firmware does not answer 0x4f, and the list is checked against 3.80.0 only)."""
    if not asked:
        return {'state': 'off'}
    if reading is None or reading.state in ('not-asked', 'no-answer'):
        return {'state': 'no-answer'}
    if reading.state == 'not-floor':
        return None
    if reading.state != 'read':
        return {'state': 'unreadable'}
    try:
        listing = listing or load_list()
        values = change.values if change is not None else reading.values
        table = reading.table
        own = own_of(reading)
        categories = rows_view(values, listing, own, change)
        if table is not None:
            categories = floor_unbound.merge(categories, table, values, change)
    except Exception:
        return {'state': 'unreadable'}
    view = {'state': 'read', 'readAt': reading.at.strftime('%H:%M'), 'firmware': listing.get('firmware', FIRMWARE),
            'categories': categories,
            # (no table but rows of our own: an older build, which a newer one would list in full)
            'unbound': 'old' if reading.table_state == 'none' and own else reading.table_state}
    if change is not None:
        view['changing'] = bool(change.busy)
    return view


def main(argv):
    """python src/floor_settings.py list <hx-unbound-floor>/helix-floor/docs/settings_list.json: write the list again."""
    if len(argv) != 2 or argv[0] != 'list':
        print(main.__doc__)
        return 2
    data = build_list(json.loads(Path(argv[1]).read_text(encoding='utf-8')))
    LIST.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'{LIST.name}: {len(data["settings"])} settings')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
