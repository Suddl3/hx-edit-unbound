"""Changing one of the Floor's Global Settings from the Workbench's Floor settings page (docs/FLOOR-SETTINGS.md,
"Changing a setting").

Off unless settings.json has "floorSettingsChange": true (switch_on). With it off the page has no controls and the
launcher installs nothing that could send a change (no script, no hook).

A change goes through HX Edit's own link (floor_settings_live.js: HX Edit's request sender on its editor service, 6),
with commands 24 (read one) and 25 (write one) and no others, in four steps:

1. Checked on this PC (Changes.checked): the switch, the ID, that the list lets the row be changed (floor_settings_list.json
   `change`, made from the firmware list's `pc` rules), that the page shows it, that the value is one of its words and of
   its type, and that the page showed the value this launch knows.
2. Read the setting (24). A value or type other than the one the page showed: nothing is sent, the row shows the
   Floor's value and says it had changed on the Floor.
3. Write it once (25). Never sent a second time by itself: only a refusal of the script (which sends nothing) is
   tried again.
4. Read it again (24). The row shows what the Floor says, never what was asked for.

The launcher's one-Floor-job lock (FLOOR_JOB) is held for the whole change. trace.log gets one line a change: the ID,
how it ended and how long it took; never a value.
"""
import threading
import time

import msgpack

SWITCH = 'floorSettingsChange'
READ, WRITE = 24, 25
COMMANDS = (READ, WRITE)            # the only commands this module asks the script to send
KEY_ID, KEY_VALUE = 118, 119        # the params' and the answer's keys: the setting's ID, its value
TYPES = ('int', 'bool')
IDLE_WAIT = 1.5                     # how long a request waits for HX Edit's own requests on the editor service to end
IDLE_STEP = 0.02
CALL_TIMEOUT = 8.0                  # one request through HX Edit: its own 5 s wait, and the hand-over around it
JOB_WAIT = 5.0                      # the launcher's one-Floor-job lock
LOCAL_CODES = (-19, -25, -28, -1000, -2000)     # HX Edit's own codes (floor_settings_live.js)
REFUSED_CODES = (-1000,)            # of HX Edit's own, the one that is the Floor's error answer (it has no code)

# What a row says after a change (the words are floor_settings.js's)
SENDING, CHANGED, KEPT, REFUSED, UNKNOWN, NOT_SENT, FLOOR_CHANGED = (
    'sending', 'changed', 'kept', 'refused', 'unknown', 'notSent', 'floorChanged')


def switch_on(settings):
    """settings.json "floorSettingsChange" is exactly true."""
    return isinstance(settings, dict) and settings.get(SWITCH) is True


def changeable(row):
    """Whether the list lets the page offer a change for this row: `change` (build_list: pc ok, a whole number or on /
    off, a word for every value), and words that are all whole numbers. Never a float."""
    if not isinstance(row, dict) or row.get('change') is not True or row.get('pc') != 'ok' or row.get('type') not in TYPES:
        return False
    if row.get('number') or row.get('unit'):
        return False
    words = row.get('words')
    if not isinstance(words, list) or not words:
        return False
    values = [w[0] for w in words if isinstance(w, list) and len(w) == 2]
    if len(values) != len(words) or any(isinstance(v, bool) or not isinstance(v, int) for v in values):
        return False
    return row['type'] != 'bool' or sorted(values) == [0, 1]


def of_type(row, value):
    """Whether a value is of the row's type: on / off for a bool row, a whole number (not on / off) for an int row."""
    if row.get('type') == 'bool':
        return isinstance(value, bool)
    return isinstance(value, int) and not isinstance(value, bool)


def number(value):
    """The page's number for a value (on / off as 1 / 0)."""
    return int(value) if isinstance(value, bool) else value


def wire(row, value):
    """The value to send for one of the row's word values (a number from the page), in the row's type, or None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value not in [w[0] for w in row.get('words') or ()]:
        return None
    return bool(value) if row.get('type') == 'bool' else value


def same(row, a, b):
    """The same value and the same type."""
    return of_type(row, a) and of_type(row, b) and a == b


class Changes:
    """This launch's changes. reading: floor_settings.Reading (its values are copied; the page shows these, as the
    changes leave them). exports(name, *args): the script's RPC export by its Python name (floor_setting_status,
    floor_setting_request). job_lock: the launcher's FLOOR_JOB. on_change(): the page is drawn again (the launcher's
    menu options). The page shows our own rows only when the build has them (floor_settings.own_ids): only those are
    changed."""

    def __init__(self, reading, exports, detached=None, *, listing=None, job_lock=None, job_wait=JOB_WAIT, trace=None,
                 on_change=None, clock=time.monotonic, sleep=time.sleep, idle_wait=IDLE_WAIT,
                 idle_step=IDLE_STEP, call_timeout=CALL_TIMEOUT, run=None):
        import floor_settings
        self.listing = listing or floor_settings.load_list()
        self.rows = {row['id']: row for row in self.listing['settings']}
        self.values = dict(getattr(reading, 'values', None) or {})
        own = floor_settings.own_ids(self.values, getattr(reading, 'feat', ()))
        self.shown = frozenset(sid for sid, row in self.rows.items() if not row.get('ours') or sid in own)
        self.exports, self.detached = exports, detached or threading.Event()
        self.job_lock, self.job_wait = job_lock, job_wait
        self._trace, self.on_change = trace, on_change
        self.clock, self.sleep, self.idle_wait, self.idle_step, self.call_timeout = clock, sleep, idle_wait, idle_step, call_timeout
        self.run = run or (lambda work: threading.Thread(target=work, name='floor-setting-change', daemon=True).start())
        self.installed = None           # the script said it installed (True) or could not (False)
        self.stuck = None               # a call into HX Edit never came back: nothing more this launch
        self.said = {}                  # ID -> what its row says ({state, was?, why?})
        self.locked = set()             # rows whose last change is not known to have happened or not
        self.busy = False               # a change is running
        self._serial = threading.Lock()
        self.writes = 0                 # writes sent (25), for the tests
        self._asked_write = False       # this change's write was asked of the script, and not refused
        self.link = {}                  # the script's counts at the change's start (trace.log): how busy the link is
        self.on_done = None             # on_done(id, end) after each change (floor_settings_keep: the kept copy follows)

    # ---- the script

    def note(self, payload):
        """The script's own word on its install ({type: floorSettingsLive, event: ready | unavailable})."""
        if isinstance(payload, dict) and payload.get('type') == 'floorSettingsLive' and payload.get('event') in ('ready', 'unavailable'):
            self.installed = payload['event'] == 'ready'
            self.trace({'type': 'floorSettingsLive', 'event': payload['event'], 'error': str(payload.get('error') or '')[:200]})
            self.changed()

    @property
    def offered(self):
        return self.installed is True and not self.detached.is_set() and not self.stuck

    def trace(self, line):
        if self._trace is not None:
            try:
                self._trace(line)
            except Exception:
                pass

    def changed(self):
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:
                pass

    # ---- the page

    def line(self, row, value):
        """The row's extra fields for the page (floor_settings.rows_view): choices [[number, word]] and at (the number
        it shows) when it may be changed now; said (what happened to it this launch); locked."""
        extra = {}
        said = self.said.get(row['id'])
        if said:
            extra['said'] = dict(said)
        if row['id'] in self.locked:
            extra['locked'] = True
            return extra
        if self.offered and row['id'] in self.shown and changeable(row) and value is not None and of_type(row, value) and wire(row, number(value)) is not None:
            extra['choices'] = [[w[0], w[1]] for w in row['words']]
            extra['at'] = number(value)
        return extra

    def checked(self, value):
        """A change the page asked for ({id, to, from}: the number to set, the number the page showed), as (row, to,
        from) in the row's type, or None. Only a row the list lets be changed, the page shows now, not locked, with a
        value the page showed that this launch knows, of its type, and to one of its words."""
        if not isinstance(value, dict) or not self.offered:
            return None
        sid, to, was = value.get('id'), value.get('to'), value.get('from')
        if isinstance(sid, bool) or not isinstance(sid, int) or sid not in self.shown or sid in self.locked:
            return None
        row = self.rows[sid]
        if not changeable(row):
            return None
        current = self.values.get(sid)
        if current is None or not of_type(row, current) or wire(row, number(current)) is None:
            return None
        if isinstance(was, bool) or not isinstance(was, int) or was != number(current):
            return None
        target = wire(row, to)
        if target is None or same(row, target, current):
            return None
        return row, target, current

    def ask(self, value):
        """The page's click: checked, then the change on a thread of its own. Whether it started."""
        found = self.checked(value)
        if found is None:
            return False
        row, target, current = found
        if not self._serial.acquire(blocking=False):
            self.said[row['id']] = {'state': NOT_SENT, 'why': 'serial'}
            self.changed()
            return False
        self.busy = True
        self.said[row['id']] = {'state': SENDING}
        self.changed()

        def work():
            try:
                self.change(row, target, current)
            finally:
                self.busy = False
                self._serial.release()
                self.changed()
        try:
            self.run(work)
        except Exception:
            self.busy = False
            self._serial.release()
            self.said[row['id']] = {'state': NOT_SENT, 'why': 'fault'}
            self.changed()
            return False
        return True

    # ---- one change

    def change(self, row, target, current):
        """The four steps for one row (already checked); what its row says is left in said. Never raises."""
        sid, started = row['id'], self.clock()
        end = 'fault'
        self._asked_write, self.link = False, {}
        try:
            end = self._change(row, target, current)
        except Exception as error:          # (never the launcher's trouble)
            if self._asked_write:           # (the write may have gone)
                end = self._unknown(sid, 'fault')
            else:
                self.said[sid] = {'state': NOT_SENT, 'why': 'fault'}
            self.trace({'type': 'floorSettingsChange', 'event': 'failed', 'id': sid, 'error': f'{type(error).__name__}'[:80]})
        finally:
            self.trace({'type': 'floorSettingsChange', 'id': sid, 'end': end, 'ms': round((self.clock() - started) * 1000),
                        **self.link})
            if self.on_done is not None:
                try:
                    self.on_done(sid, end)
                except Exception:
                    pass
        return end

    def _change(self, row, target, current):
        sid = row['id']
        if self.job_lock is not None and not self.job_lock.acquire(timeout=self.job_wait):
            self.said[sid] = {'state': NOT_SENT, 'why': 'job'}
            return 'not-sent:job'
        try:
            ready, why = self.status()
            if not ready:
                self.said[sid] = {'state': NOT_SENT, 'why': why or 'not-ready'}
                return f'not-sent:{why or "not-ready"}'
            # 2. read it: the Floor's value must be the one the page showed, of the same type
            got, why = self.read(sid)
            if why is not None:
                self.said[sid] = {'state': NOT_SENT, 'why': why}
                return f'not-sent:{why}'
            if not same(row, got, current):
                self.values[sid] = got
                self.said[sid] = {'state': FLOOR_CHANGED}
                return 'changed-on-floor'
            # 3. write it, once
            self._asked_write = True
            answer = self.request(WRITE, sid, target)
            if answer.get('refused') is not None:          # (the script sent nothing)
                self._asked_write = False
                why = self.why(answer)
                self.said[sid] = {'state': NOT_SENT, 'why': why}
                return f'not-sent:{why}'
            self.writes += 1
            rc = answer.get('rc')
            refused = False
            if answer.get('lost') or not isinstance(rc, int) or isinstance(rc, bool):     # (it may have gone)
                return self._unknown(sid, 'no-answer')
            if rc != 0:
                if rc in LOCAL_CODES and rc not in REFUSED_CODES:
                    return self._unknown(sid, f'hx-edit:{rc}')
                refused = True                              # the Floor's own error answer
            # 4. read it again: the row shows what the Floor says (HX Edit's own requests waited for longer: it was sent)
            got, why = self.read(sid, wait=self.call_timeout)
            if why is not None:
                return self._unknown(sid, why)
            self.values[sid] = got
            if same(row, got, target):
                self.said[sid] = {'state': CHANGED, 'was': number(current)}
                return 'changed'
            if refused:
                self.said[sid] = {'state': REFUSED, 'code': rc}
                return 'refused'
            self.said[sid] = {'state': KEPT}
            return 'kept'
        finally:
            if self.job_lock is not None:
                self.job_lock.release()

    def _unknown(self, sid, why):
        self.locked.add(sid)
        self.said[sid] = {'state': UNKNOWN}
        return f'unknown:{why}'

    # ---- the script's exports

    def status(self):
        """(ready, why) of the script now; never waits longer than call_timeout."""
        if self.installed is not True:
            return False, 'unavailable'
        answer = self._call('floor_setting_status')
        self.link = {key: answer[key] for key in ('hx6', 'held', 'heldMs') if isinstance(answer.get(key), int)}
        if answer.get('lost') or answer.get('refused') is not None:
            return False, str(answer.get('why') or 'not-ready')
        if answer.get('ready') is True:
            return True, None
        return False, str(answer.get('why') or 'not-ready')

    def read(self, sid, wait=None):
        """(the Floor's value, None) or (None, why)."""
        answer = self.request(READ, sid, None, wait)
        if answer.get('lost'):
            return None, answer['why']
        if answer.get('refused') is not None:
            return None, self.why(answer)
        rc = answer.get('rc')
        if not isinstance(rc, int) or isinstance(rc, bool) or rc != 0 or answer.get('nil'):
            return None, 'no-answer'
        try:
            result = msgpack.unpackb(bytes.fromhex(answer.get('result') or ''), raw=True, strict_map_key=False)
        except Exception:
            return None, 'unreadable'
        if not isinstance(result, dict) or KEY_VALUE not in result:
            return None, 'unreadable'
        if KEY_ID in result and (isinstance(result[KEY_ID], bool) or result[KEY_ID] != sid):
            return None, 'unreadable'
        value = result[KEY_VALUE]
        if value is not None and not isinstance(value, (bool, int, float)):
            return None, 'unreadable'
        return value, None

    def request(self, command, sid, value, wait=None):
        """One request through the script: its answer ({refused} when nothing was sent), or {lost: True, why} when the
        call failed or never came back (it may have been sent). A refusal for busy (HX Edit's own request in flight, the
        store's sender) is tried again for idle_wait (or wait): the script sent nothing then."""
        if command not in COMMANDS:
            raise ValueError('not a command this module sends')
        deadline = self.clock() + (self.idle_wait if wait is None else wait)
        while True:
            answer = self._call('floor_setting_request', command, sid, value)
            if answer.get('refused') == 'busy' and answer.get('why') != 'backup' and self.clock() < deadline:
                self.sleep(self.idle_step)
                continue
            return answer

    @staticmethod
    def why(answer):
        refused, why = answer.get('refused'), answer.get('why')
        if refused == 'busy':
            return why if why in ('backup', 'link') else 'busy'
        return str(why or refused or 'not-ready')

    def _call(self, name, *args):
        """An export on a thread of its own, so a call that never comes back cannot hold the change: {lost, why} then,
        and nothing more is sent this launch. Not called at all (a refusal: nothing sent) once that happened, or once
        HX Edit's script is gone."""
        if self.stuck:
            return {'refused': 'unavailable', 'why': 'stuck'}
        if self.detached.is_set():
            return {'refused': 'unavailable', 'why': 'detached'}
        box = {}

        def run():
            try:
                box['answer'] = self.exports(name, *args)
            except BaseException as error:          # (the script is gone: HX Edit closed)
                box['error'] = error
        worker = threading.Thread(target=run, name='floor-setting-call', daemon=True)
        worker.start()
        worker.join(self.call_timeout)
        if worker.is_alive():
            self.stuck = 'HX Edit did not answer'
            self.trace({'type': 'floorSettingsLive', 'event': 'stuck'})
            return {'lost': True, 'why': 'stuck'}
        if 'error' in box:
            return {'lost': True, 'why': 'detached'}
        answer = box.get('answer')
        return answer if isinstance(answer, dict) else {'lost': True, 'why': 'no-answer'}
