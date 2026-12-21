"""Putting the Floor's settings back after a firmware install (docs/FLOOR-SETTINGS.md, "Putting settings back after a
firmware install"). Only while changing is turned on (settings.json "floorSettingsChange": true) and the page was read
from the Floor at this start; otherwise nothing here reads or writes a file.

The kept copy: floor-settings.json beside settings.json, the last reading that was the player's own ({version, at,
values by ID, own}), on this PC only (never in trace.log). A change made on the page goes into it too. `own`: which of
our own settings the build had when the copy was kept (floor_settings.own_ids); a value of one it did not have is
whatever the old build answered, never the player's. A copy without it (written before it was added) is read as "none
known". A file that cannot be read, is damaged, or was written by a newer editor is left alone and means "no copy".

Noticing a reset (Keep.at_start, looks_reset): the 0x4f answer has no build number, so the values say it: the stock
settings the kept copy had changed are at their defaults again (two thirds of them are enough when there were three or
more), and when it had changed only one, every stock setting is at its default. Our own settings (kept by the firmware) never count. Until the player answers, the kept copy
is not replaced, across restarts too (the open question is written into the file).

What differs (differences), in three groups: `ok` rows, ticked; `ask` rows that are a whole number or on / off inside
their known range, not ticked, with their reason; everything else (later, no, a float, a range not known, a value of
another type), to set on the Floor, never sent. Our own settings only when both builds have them: the one on the Floor
now and the one the copy was kept from. Which value may go is decided in one place: sendable.

Put back (Keep.message, {"do": "putBack", "ids": [...], "at": copyAt}): only the rows the player ticked, one at a time, each
through floor_settings_change's four steps (Changes.change: its own FLOOR_JOB hold, its read, one write, its read again),
always to the kept copy's value, stopping at the first "not known". Leave them ({"do": "leave", "at": copyAt}) makes the
Floor's values the kept copy. trace.log: counts and IDs, never values.
"""
from datetime import datetime
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time

import floor_settings
import floor_settings_change as fsc

NAME = 'floor-settings.json'
VERSION = 1
TICKED, ASKED, ON_FLOOR = 'ticked', 'asked', 'floor'
GROUPS = (TICKED, ASKED, ON_FLOOR)
MAX_ID = 0xFFFF
# Auto Impedance: the firmware starts it at 0 and its reset gives 1 (GLOBAL_SETTINGS.md), and which of the two an install
# leaves is not known, so it says little about a reset.
UNSURE_AFTER_RESET = frozenset({127})


def default_path():
    """floor-settings.json beside settings.json (the app's own folder in LOCALAPPDATA)."""
    import nam_catalog
    return nam_catalog.SETTINGS.with_name(NAME)


# ---- the one check: what a put-back may send ------------------------------------------------------------------------

def sendable(row, value):
    """Whether a put-back may send `value` (the kept copy's) for this list row. An `ok` row the page may change
    (floor_settings_change.changeable) with a value of its type that has a word; an `ask` row that is a whole number or
    on / off, with a value of its type inside its known range. Never a `later` or `no` row, a float, a row whose range is
    not known, or a value of another type."""
    if not isinstance(row, dict) or row.get('type') not in fsc.TYPES or not fsc.of_type(row, value):
        return False
    if row.get('pc') == 'ok':
        return fsc.changeable(row) and fsc.wire(row, fsc.number(value)) is not None
    if row.get('pc') == 'ask':
        known = row.get('range')
        if not isinstance(known, list) or len(known) != 2 or any(isinstance(v, bool) or not isinstance(v, int) for v in known):
            return False
        low, high = known
        if low > high or (row['type'] == 'bool' and (low, high) != (0, 1)):
            return False
        return low <= fsc.number(value) <= high
    return False


def why_not(row, value):
    """Why a row goes to "set on the Floor" (the page's words key it): later, no, float, range, value."""
    pc = row.get('pc')
    if pc in ('later', 'no'):
        return pc
    if row.get('type') == 'float' or isinstance(value, float):
        return 'float'
    if row.get('type') not in fsc.TYPES or (pc == 'ask' and 'range' not in row):
        return 'range'
    return 'value'


# ---- the file -----------------------------------------------------------------------------------------------------

def _value_ok(value):
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def load(path):
    """(copy, state): copy {at, values: {ID: value}, own: frozenset | None, question: {since} | None} and 'ok'; or
    (None, 'none') without a file, (None, 'damaged' | 'newer' | 'unreadable') for a file that is left alone. own None:
    the file has no record of our own settings (an editor before it), so none of them is known to be the player's."""
    try:
        text = Path(path).read_text(encoding='utf-8')
    except FileNotFoundError:
        return None, 'none'
    except (OSError, UnicodeDecodeError):
        return None, 'unreadable'
    try:
        data = json.loads(text)
    except ValueError:
        return None, 'damaged'
    if not isinstance(data, dict):
        return None, 'damaged'
    version = data.get('version')
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        return None, 'damaged'
    if version > VERSION:
        return None, 'newer'
    at, values, question, own = data.get('at'), data.get('values'), data.get('question'), data.get('own')
    try:
        datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return None, 'damaged'
    if not isinstance(values, dict):
        return None, 'damaged'
    kept = {}
    for key, value in values.items():
        if not isinstance(key, str) or not key.isdigit() or int(key) > MAX_ID or not _value_ok(value):
            return None, 'damaged'
        if value is not None:
            kept[int(key)] = value
    if question is not None:
        if not isinstance(question, dict) or not isinstance(question.get('since'), str):
            return None, 'damaged'
        question = {'since': question['since']}
    if own is not None:
        if not isinstance(own, list) or any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i <= MAX_ID
                                            for i in own):
            return None, 'damaged'
        own = frozenset(own)
    return {'at': at, 'values': kept, 'own': own, 'question': question}, 'ok'


def write(path, copy):
    """The whole file through a temporary file in its folder and a replace (nam_catalog.write_settings): a reader sees
    the old file or the new one, never a part."""
    path = Path(path)
    data = {'version': VERSION, 'about': 'HX Edit Unbound: the Floor\'s settings as they were the player\'s own, to put '
                                         'back after a firmware install (docs/FLOOR-SETTINGS.md). This PC only.',
            'at': copy['at'], 'values': {str(sid): copy['values'][sid] for sid in sorted(copy['values'])}}
    if copy.get('own') is not None:
        data['own'] = sorted(copy['own'])
    if copy.get('question'):
        data['question'] = dict(copy['question'])
    text = json.dumps(data, indent=1, allow_nan=False) + '\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='floor-settings-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            file.write(text)
        for attempt in range(5):
            try:
                os.replace(temp, path)
                return
            except PermissionError:        # (Windows: a reader has the file open for a moment)
                if attempt == 4:
                    raise
                time.sleep(0.02)
    finally:
        if os.path.exists(temp):
            os.remove(temp)


# ---- the rule and the list ------------------------------------------------------------------------------------------

def listed(values, listing):
    """The values of the list's rows (the page's), without those the answer did not have."""
    ids = {row['id'] for row in listing['settings']}
    return {sid: value for sid, value in (values or {}).items() if sid in ids and value is not None and _value_ok(value)}


def at_default(row, value):
    return value is not None and floor_settings._same(value, row['default'])


def looks_reset(kept, values, listing):
    """Whether the Floor's settings look reset since the kept copy: of the stock settings it had changed, one or two are
    all at their defaults again, or of three or more at least two thirds are (one turned by hand since the install must
    not hide it: the kept copy would be written over). When it had changed only one, every other stock setting the Floor
    gave must be at its default too. Our own settings never count (the firmware keeps them), and one of
    UNSURE_AFTER_RESET that is not at its default says nothing either way."""
    stock = [row for row in listing['settings'] if not row.get('ours')]
    had = [row for row in stock if row['id'] in kept and not at_default(row, kept[row['id']])
           and not (row['id'] in UNSURE_AFTER_RESET and not at_default(row, values.get(row['id'])))]
    back = sum(1 for row in had if at_default(row, values.get(row['id'])))
    if not had or back * 3 < len(had) * 2 or (len(had) < 3 and back < len(had)):
        return False
    if len(had) == 1:
        return all(at_default(row, values[row['id']]) for row in stock
                   if values.get(row['id']) is not None and row['id'] not in UNSURE_AFTER_RESET)
    return True


def differences(kept, values, listing, shown, had):
    """What differs between the kept copy and the Floor, in the page's order: {ticked, asked, floor}: [{id, name, now,
    was, ours, because?}]. now / was: the values in the Floor's words (now None: not in the Floor's answer). Our own
    rows only when both builds have them: the one on the Floor now (shown) and the one the copy was kept from (had; None,
    not known: none of them)."""
    groups = {name: [] for name in GROUPS}
    for row in listing['settings']:
        sid = row['id']
        if (row.get('ours') and (sid not in shown or had is None or sid not in had)) or sid not in kept:
            continue
        was, now = kept[sid], values.get(sid)
        if now is not None and floor_settings._same(now, was):
            continue
        line = {'id': sid, 'name': row['name'], 'now': None if now is None else floor_settings.value_text(row, now)[0],
                'was': floor_settings.value_text(row, was)[0], 'ours': bool(row.get('ours'))}
        if now is not None and fsc.of_type(row, now) and sendable(row, was):
            groups[TICKED if row['pc'] == 'ok' else ASKED].append(line)
        else:
            line['because'] = 'missing' if now is None else why_not(row, was) if not sendable(row, was) else 'value'
            groups[ON_FLOOR].append(line)
    return groups


def counts(groups):
    return {name: len(groups[name]) for name in GROUPS}


# ---- one launch ---------------------------------------------------------------------------------------------------

class Keep:
    """This launch's kept copy and its question. reading: floor_settings.Reading (read at this start). attach(changes):
    floor_settings_change.Changes, which sends; without it nothing is sent. Never raises to the launcher."""

    def __init__(self, reading, path=None, *, listing=None, trace=None, now=datetime.now):
        self.path = Path(path) if path is not None else default_path()
        self.listing = listing or floor_settings.load_list()
        self.rows = {row['id']: row for row in self.listing['settings']}
        self.reading = reading
        self.read_values = listed(getattr(reading, 'values', None), self.listing)
        self.shown = frozenset(floor_settings.own_ids(getattr(reading, 'values', None) or {}, getattr(reading, 'feat', ())))
        at = getattr(reading, 'at', None)
        self.read_at = (at if isinstance(at, datetime) else now()).isoformat(timespec='seconds')
        self._trace, self.now = trace, now
        self.state = 'none'             # the file: 'ok' (a copy kept here), 'damaged' | 'newer' | 'unreadable' (left alone)
        self.copy = None
        self.changes = None
        self.lock = threading.RLock()
        self.running = False
        self.progress = None            # {done, of, id} while a put-back runs
        self.results = None             # [{id, name, state, why?}] of this launch's last put-back
        self.asked_at = None            # the kept copy's time that put-back was for (the copy's own moves on when it closes)
        self.notice = None              # why a Put back did not start ('serial', 'unavailable')

    # ---- helpers

    def trace(self, line):
        if self._trace is not None:
            try:
                self._trace(line)
            except Exception:
                pass

    def changed(self):
        if self.changes is not None:
            self.changes.changed()

    def current(self):
        """The Floor's values as this launch knows them: the reading, then this launch's changes."""
        if self.changes is not None:
            return listed(self.changes.values, self.listing)
        return dict(self.read_values)

    def groups(self):
        if self.copy is None:
            return {name: [] for name in GROUPS}
        return differences(self.copy['values'], self.current(), self.listing, self.shown, self.copy.get('own'))

    def fresh(self, at, values):
        """A new kept copy of the Floor as this launch knows it: its values and the own settings this build has."""
        return {'at': at, 'values': values, 'own': self.shown, 'question': None}

    @property
    def asking(self):
        return self.state == 'ok' and self.copy is not None and bool(self.copy.get('question'))

    def _write(self):
        try:
            write(self.path, self.copy)
            return True
        except Exception as error:
            self.trace({'type': 'floorSettingsKeep', 'event': 'write-failed', 'error': type(error).__name__})
            return False

    # ---- the start

    def at_start(self):
        """Read the kept copy and compare this start's reading with it: keep the reading (no copy yet, or no reset),
        notice a reset (the question opens), or keep an open question (closed when nothing differs any more). One
        trace.log line: what happened and how many rows of each group, never a value. Returns the event."""
        try:
            return self._at_start()
        except Exception as error:
            self.state, self.copy = 'unreadable', None
            self.trace({'type': 'floorSettingsKeep', 'event': 'failed', 'error': type(error).__name__})
            return 'failed'

    def _at_start(self):
        with self.lock:
            copy, self.state = load(self.path)
            if self.state != 'ok' and self.state != 'none':
                self.trace({'type': 'floorSettingsKeep', 'event': self.state})
                return self.state
            if not self.read_values:
                self.state = 'none'
                return 'empty'
            if copy is None:
                event = 'first'
                self.copy = self.fresh(self.read_at, dict(self.read_values))
            elif copy['question']:
                self.copy = copy
                event = 'open' if any(self.groups().values()) else 'closed'
                if event == 'closed':
                    self.copy = self.fresh(self.read_at, dict(self.read_values))
            elif looks_reset(copy['values'], self.read_values, self.listing):
                event = 'reset'
                self.copy = dict(copy, question={'since': self.read_at})
            else:
                event = 'kept'
                self.copy = self.fresh(self.read_at, dict(self.read_values))
            self.state = 'ok'
            if event != 'open':
                self._write()
            self.trace({'type': 'floorSettingsKeep', 'event': event, **counts(self.groups())})
            return event

    def attach(self, changes):
        """The sender (floor_settings_change.Changes): a change it makes from the page goes into the kept copy."""
        self.changes = changes
        if changes is not None:
            changes.on_done = self.done

    def done(self, sid, end):
        """A change ended (Changes.on_done): when the Floor took it, the kept copy has its new value."""
        if end != 'changed' or self.changes is None:
            return
        with self.lock:
            value = self.changes.values.get(sid)
            if self.state != 'ok' or self.copy is None or sid not in self.rows or value is None or not _value_ok(value):
                return
            had = self.copy['values'].get(sid)
            same = had is not None and had == value and type(had) is type(value)
            self.copy['values'][sid] = value
            # (one of ours set from the page: the value is this build's, which has it, so it is known from now on)
            own = self.copy.get('own')
            if self.rows[sid].get('ours') and sid in self.shown and own is not None and sid not in own:
                self.copy['own'], same = own | {sid}, False
            # (the last one that differed, set from the page: nothing is left to ask)
            closed = self.asking and not self.running and not any(self.groups().values())
            if closed:
                self.copy = self.fresh(self.now().isoformat(timespec='seconds'), self.current())
            if closed or not same:
                self._write()
        if closed:
            self.trace({'type': 'floorSettingsKeep', 'event': 'closed', 'id': sid})
            self.changed()

    # ---- the page

    def view(self):
        """The page's putBack, or None when there is nothing to ask or say: {state: 'asking' | 'running' | 'done', open,
        copyAt, groups: {ticked, asked, floor}, progress?, results?, counts?, notice?}."""
        with self.lock:
            if self.state != 'ok' or self.copy is None or (not self.asking and self.results is None):
                return None
            groups = self.groups() if self.asking else {name: [] for name in GROUPS}
            view = {'state': 'running' if self.running else 'done' if self.results is not None else 'asking',
                    'open': self.asking, 'copyAt': self.copy['at'] if self.asking else self.asked_at or self.copy['at'],
                    'groups': groups}
            if self.running and self.progress:
                view['progress'] = dict(self.progress)
            if self.results is not None:
                view['results'] = [dict(r) for r in self.results]
                # (went: the Floor took it; same: it already had the kept value, nothing was sent; notWent: the rest)
                went = sum(1 for r in self.results if r['state'] == fsc.CHANGED)
                same = sum(1 for r in self.results if r['state'] == 'same')
                view['counts'] = {'ticked': len(self.results), 'went': went, 'same': same, 'notWent': len(self.results) - went - same}
            if self.notice:
                view['notice'] = self.notice
            return view

    def checked(self, value):
        """The page's answer ({do: 'putBack', ids, at} or {do: 'leave', at}) as ('putBack', ids) or ('leave', None), or
        None. Only while the question is open and nothing runs, for this copy (at), and for Put back only IDs listed now
        as ticked or asked, each once; never a row to set on the Floor."""
        if not isinstance(value, dict) or not self.asking or self.running or value.get('at') != self.copy['at']:
            return None
        doing = value.get('do')
        if doing == 'leave':
            return ('leave', None) if value.get('ids') in (None, []) else None
        if doing != 'putBack':
            return None
        ids = value.get('ids')
        if not isinstance(ids, list) or not ids or any(isinstance(i, bool) or not isinstance(i, int) for i in ids):
            return None
        if len(set(ids)) != len(ids):
            return None
        groups = self.groups()
        offered = {line['id'] for line in groups[TICKED] + groups[ASKED]}
        if not set(ids) <= offered:
            return None
        return 'putBack', ids

    def message(self, value):
        """The page's {"floorSettingsBack": ...}: checked, then Leave them or Put back. Whether it was taken."""
        try:
            found = self.checked(value)
            if found is None:
                self.trace({'type': 'floorSettingsKeep', 'event': 'refused-message'})
                return False
            if found[0] == 'leave':
                return self.leave()
            return self.put_back(found[1])
        except Exception as error:
            self.trace({'type': 'floorSettingsKeep', 'event': 'failed', 'error': type(error).__name__})
            return False

    def leave(self):
        """Leave them: the Floor's values as this launch knows them become the kept copy; the question closes."""
        with self.lock:
            if not self.asking or self.running:
                return False
            left = counts(self.groups())
            self.copy = self.fresh(self.now().isoformat(timespec='seconds'), self.current())
            self.results, self.notice = None, None
            self._write()
        self.trace({'type': 'floorSettingsKeep', 'event': 'left', **left})
        self.changed()
        return True

    # ---- Put back

    def put_back(self, ids):
        """The ticked rows, one at a time on a thread of their own (Changes.run), each through Changes.change. Holds
        Changes' own one-change-at-a-time lock for the whole run, so a pick on the page waits its turn ("another change
        was still going"); FLOOR_JOB is taken by each change, as for a pick."""
        changes = self.changes
        if changes is None or not changes.offered:
            self.notice = 'unavailable'
            self.trace({'type': 'floorSettingsKeep', 'event': 'not-started', 'why': 'unavailable'})
            self.changed()
            return False
        if not changes._serial.acquire(blocking=False):
            self.notice = 'serial'
            self.trace({'type': 'floorSettingsKeep', 'event': 'not-started', 'why': 'serial'})
            self.changed()
            return False
        order = [row['id'] for row in self.listing['settings'] if row['id'] in set(ids)]
        with self.lock:
            self.running, self.notice, self.results, self.asked_at = True, None, [], self.copy['at']
            self.progress = {'done': 0, 'of': len(order), 'id': order[0] if order else None}
        changes.busy = True
        self.trace({'type': 'floorSettingsKeep', 'event': 'put-back', 'ids': order})
        self.changed()

        def work():
            try:
                self._run(order)
            finally:
                with self.lock:
                    self.running, self.progress = False, None
                changes.busy = False
                changes._serial.release()
                self.changed()
        try:
            changes.run(work)
        except Exception:
            with self.lock:
                self.running, self.progress, self.results, self.notice = False, None, None, 'unavailable'
            changes.busy = False
            changes._serial.release()
            self.changed()
            return False
        return True

    def _run(self, order):
        changes, stopped, started = self.changes, None, time.monotonic()
        try:
            for index, sid in enumerate(order):
                row = self.rows[sid]
                result = {'id': sid, 'name': row['name']}
                if stopped is not None:
                    result['state'] = 'notTried'
                    self.results.append(result)
                    continue
                with self.lock:
                    self.progress = {'done': index, 'of': len(order), 'id': sid}
                    was = self.copy['values'].get(sid)
                self.changed()
                now = changes.values.get(sid)
                # (the check again, at the moment of sending: the kept copy's own value, a row the page shows, not locked)
                if not sendable(row, was) or sid not in changes.shown or sid in changes.locked or now is None \
                        or not fsc.of_type(row, now):
                    result['state'] = 'skipped'
                elif fsc.same(row, now, was):
                    result['state'] = 'same'
                else:
                    end = changes.change(row, was, now)
                    said = changes.said.get(sid) or {}
                    result['state'] = said.get('state') or 'notSent'
                    if said.get('why'):
                        result['why'] = said['why']
                    if end.startswith('unknown'):
                        stopped = sid
                self.results.append(result)
        finally:
            with self.lock:
                closed = self.asking and not any(self.groups().values())
                if closed:          # (nothing differs any more: the Floor's values are the kept copy again)
                    self.copy = self.fresh(self.now().isoformat(timespec='seconds'), self.current())
                    self._write()
                tally = {}
                for result in self.results:
                    tally[result['state']] = tally.get(result['state'], 0) + 1
            self.trace({'type': 'floorSettingsKeep', 'event': 'put-back-end', 'ids': list(order), 'ends': tally,
                        'stopped': stopped, 'closed': closed, 'ms': round((time.monotonic() - started) * 1000)})
