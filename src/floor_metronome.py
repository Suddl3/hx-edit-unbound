"""The loaded preset's own metronome values (beats and accent) for the panes' metronome tile (docs/FLOOR-SETTINGS.md,
"The metronome tile"; metronome.js draws it).

A Floor whose settings table (the 0x4f answer's "set") lists Per Preset (237) keeps a preset's own beats and accent in the
preset. They are read and written as number 238 through the Floor settings sender (floor_settings_live.js, commands 24
and 25). Bits 0..7: 0 = none, the global settings play; 1 + 2 x (beats - 2) + accent, so 1 to 22; 255 = a newer
version's, read only. Bits 8..15: the Floor's load count, another one with every preset it takes. A write carries the count
of the reading the player saw, and the Floor refuses any other (-3): no write reaches another preset. 238 is no setting: it is in no settings list, backup or kept copy, so it never goes through Changes.ask or
Changes.values. A write changes the edit buffer only; the Floor keeps it when the preset is saved.

Every read and every write belongs to the preset it was asked for: `epoch` goes up with each preset HX Edit loads, and with
each reading that has another load count (a footswitch, before HX Edit has noticed). An answer or a change of an earlier one is dropped.
While HX Edit still names a preset the Floor has left (_behind), no values are shown and no change is taken. Nothing is written but on the player's own change. -3 while a preset
loads means "ask again", never a failure. The launcher's one-Floor-job lock is held for each exchange; Changes' own
serial lock is not, so a slow read never makes a click on the settings page fail."""
import threading
import time

import floor_unbound
from floor_settings_change import LOCAL_CODES, READ, REFUSED_CODES, WRITE

NUMBER = 238
NONE, HIGHEST, NEWER = 0, 22, 255
LEAST_BEATS, MOST_BEATS = 2, 12
ON, BEATS, ACCENT, PER_PRESET = 0xD1, 0xD6, 0xD7, 0xED      # the Unbound settings' vids
LOADING = -3                        # the Floor's code while a preset loads (and for a write it does not take)
MARK_SWITCH = 'metronomeMarksPreset'
ABSENT = 3                          # errors to the first read, one after another, that mean a build without the number
AFTER_LOAD = .3                     # s after a preset change before its values are asked for
AGAIN = .5                          # ... and between tries while the Floor or the link is busy
TRIES = 20                          # tries at that pace, then at the slow one
SLOW = 5.0                          # while the controls are open: a change made on the Floor itself shows
FOCUS_GAP = 1.0                     # the page's focus asks at most this often
FOLLOW = 8.0                        # HX Edit follows a preset change on the Floor within this (4.6 s was seen)
EVENT_LAG = 1.0                     # its load event, or its undo position, can come this long before its preset's name
WRITE_WAIT = 5.0                    # how long a change waits for a Floor that is loading or busy


def code(beats, accent):
    return 1 + 2 * (beats - LEAST_BEATS) + (1 if accent else 0)


def values(raw):
    """{beats, accent} of a number 1 to 22, else None."""
    if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= HIGHEST:
        return None
    return {'beats': LEAST_BEATS + (raw - 1) // 2, 'accent': bool((raw - 1) % 2)}


def marks_on(settings):
    """A change marks the preset changed in HX Edit, unless settings.json "metronomeMarksPreset" is false."""
    return not isinstance(settings, dict) or settings.get(MARK_SWITCH) is not False


def supported(reading):
    """Whether the build on the Floor keeps metronome values in its presets: its table lists Per Preset with its two
    global values beside it."""
    table = getattr(reading, 'table', None)
    return table is not None and all(vid in table.settings for vid in (PER_PRESET, BEATS, ACCENT)) \
        and table.settings[PER_PRESET].shown


class Metronome:
    """changes: floor_settings_change.Changes (its sender, its values of the global settings, its lock). on_show(view):
    the pages draw it again. on_mark(key): a change of the preset `key` reached the Floor. now / wait: the clock."""

    def __init__(self, changes, *, on_show=None, on_mark=None, trace=None, clock=time.monotonic, sleep=time.sleep):
        self.changes, self.on_show, self.on_mark = changes, on_show, on_mark
        self._trace, self.clock, self.sleep = trace, clock, sleep
        self.settings = changes.table.settings
        self.wake = threading.Condition()
        self.key, self.epoch = None, 0
        self.raw = None                 # the preset's number as last read, None: not read yet
        self.count = None               # the Floor's load count in that reading
        self.seen = False               # 238 has answered: the build has it (the tile is shown from then on)
        self.absent = False             # only errors though no preset was loading (ABSENT): never asked again
        self.nones = 0                  # such errors one after another
        self.shown, self.open = '', False
        self.due, self.tries, self.globals_due = None, 0, True
        self.want = None                # a change waiting: (epoch, number)
        self.busy, self.said = False, None
        self.unsure = None              # a write whose answer was lost: (epoch, number); the next reading settles it
        self.focused = None
        self.undo = (None, None)        # HX Edit's undo position and whether it can undo, at the last reading
        self.sent = None
        self.closed = False
        # Whether HX Edit names the preset the Floor has (_behind): the load count of the last reading that was shown, and since
        # then the presets HX Edit has gone to, whether it loaded the same one again, and whether its undo position moved
        self.known, self.keys, self.reloaded, self.moved = None, 0, False, False
        self.stood = None               # HX Edit's undo position at that reading
        self.loads = None               # HX Edit's load events as last told (focus_view.js state.loads)
        self.behind = None              # since when HX Edit has been behind the Floor
        self.goal = None                # a preset our pages asked the Floor for: (number, when), until HX Edit is there
        self.reached = False            # HX Edit has gone there since
        self.asks = 0                   # how many they asked for since that reading (HX Edit can skip those in between)

    # ---- what the launcher tells it

    def note(self, payload):
        """A script message: another preset loaded (presetRound, or the pane's own reading of it), or HX Edit's undo
        history gone back (an Undo, or the same preset loaded again): the values are read again."""
        if not isinstance(payload, dict):
            return
        kind = payload.get('type')
        if kind == 'presetRound' and payload.get('kind') in ('loaded', 'discard'):
            self.preset(payload.get('key') or payload.get('to'), again=True)
        elif kind == 'focusState' and isinstance(payload.get('state'), dict):
            state = payload['state']
            preset, epoch = state.get('preset'), self.epoch
            if isinstance(preset, dict) and isinstance(preset.get('setlist'), int) and isinstance(preset.get('number'), int):
                self.preset(f"{preset['setlist']}:{preset['number']}")
            before, self.undo = self.undo, (state.get('undoAt'), state.get('undo'))
            with self.wake:
                if self.undo[0] != self.stood and (self.behind is None or self.clock() - self.behind <= EVENT_LAG):
                    self.moved = True
                loads, self.loads = self.loads, state.get('loads')
                if isinstance(loads, int) and isinstance(self.loads, int) and loads != self.loads and epoch == self.epoch:
                    self._reload()
            back = isinstance(before[0], int) and isinstance(self.undo[0], int) and self.undo[0] < before[0]
            if back or (before[1] is True and self.undo[1] is False):
                self.ask_again(AFTER_LOAD)

    def asked(self, number):
        """A page of ours asks the Floor for this preset (its number in the loaded setlist)."""
        with self.wake:
            self.goal, self.reached, self.asks = (number, self.clock()), False, self.asks + 1

    def preset(self, key, again=False):
        """HX Edit has the preset `key`. again: it says so once more (it can come 2 s after the first word): the values are
        read again, and the ones shown stay meanwhile."""
        if not isinstance(key, str):
            return
        with self.wake:
            if key == self.key:
                if again and self.raw is not None:
                    self._due(AFTER_LOAD)
                return
            self.key, self.epoch = key, self.epoch + 1
            self.keys += 1
            if self.reached:
                self.goal, self.reached = None, False                  # (it was there, and has gone on)
            self.reached = self._there()
            self._followed()
            self.raw, self.count, self.want, self.busy, self.said, self.unsure = None, None, None, False, None, None
            self._due(AFTER_LOAD)
        self.show()

    def _reload(self):
        """(with the lock) A load event of HX Edit's, the preset's name as it was: the same preset again, or the name comes next."""
        self.reloaded = True
        self._followed()
        self._due(EVENT_LAG)

    def _there(self):
        return self.goal is not None and (self.key or '').split(':')[-1] == str(self.goal[0])

    def _followed(self):
        self.behind = None
        if self.goal is not None and not self._there() and self.clock() - self.goal[1] > FOLLOW:
            self.goal = None                        # (a load of its own, long after ours)

    def _behind(self, count):
        """(with the lock) Whether HX Edit still names another preset than the one these values are of. The Floor's load count
        goes up by one with each preset it loads, and with each whole preset HX Edit sends it (some chain edits and Undos:
        the undo position moves then, and the preset stays)."""
        rose = 0 if self.known is None else (count - self.known) % 256
        there = self._there()
        elsewhere = self.goal is not None and not there and rose > 0
        told = max(self.keys, 1 if self.reloaded else 0, self.asks if there else 0)
        if not elsewhere and (rose <= told or (told and self.moved)):
            return False
        now = self.clock()
        if self.behind is None:
            self.behind = now
            self.trace({'event': 'hx-edit-behind', 'rose': rose, 'told': told})
        if elsewhere or now - self.behind < FOLLOW:
            return True
        return not told and not self.moved          # (nothing but a preset change explains it: until HX Edit has loaded one)

    def _settled(self, count):
        self.known, self.keys, self.reloaded, self.moved, self.behind = count, 0, False, False, None
        self.stood, self.asks = self.undo[0], 0
        if self._there():
            self.goal, self.reached = None, False

    def _another(self, got):
        """(with the lock) A reading with another load count: the Floor has taken another preset, or this one anew. Whatever was
        asked for the preset before is dropped, and nothing is shown until a reading says what is there (_read, _behind)."""
        self.epoch += 1
        self.raw, self.count, self.want, self.busy, self.said, self.unsure = None, got[1], None, False, None, None
        self._due(AFTER_LOAD)                       # (read once more: the count goes up before the values are taken)
        self.trace({'event': 'another-preset'})

    def pane(self, shown):
        """Which pane of ours is shown, 'workbench' or 'focus', or '' (HX Edit's own screen: nothing is asked). Each pane's
        controls start closed."""
        with self.wake:
            came = bool(shown) and shown != self.shown
            if came and not self.shown:
                self.known = None                   # (nothing was followed meanwhile)
            if shown != self.shown:
                self.open = False
            self.shown = shown
        if came:
            self.ask_again()

    def look(self, value):
        """The page: {do: open | close | focus | perPreset}."""
        do = value.get('do') if isinstance(value, dict) else None
        if do in ('open', 'close'):
            self.open = do == 'open'
            if self.open:
                self.ask_again()
        elif do == 'focus':
            now = self.clock()
            if self.focused is None or now - self.focused >= FOCUS_GAP:
                self.focused = now
                self.ask_again()
        elif do == 'perPreset' and self.seen and self.per_preset() is False:
            row = floor_unbound.row_id(self.settings[PER_PRESET])
            self.changes.ask({'id': row, 'to': 1, 'from': self._global(PER_PRESET)})
            self.show()

    def ask(self, value):
        """The page's change: {epoch, to}, `to` 0 to 22, for the preset it was drawn for. Whether it was taken."""
        epoch, to = (value.get('epoch'), value.get('to')) if isinstance(value, dict) else (None, None)
        with self.wake:
            taken = all(isinstance(v, int) and not isinstance(v, bool) for v in (epoch, to)) and NONE <= to <= HIGHEST \
                and epoch == self.epoch and self.raw not in (None, NEWER) and self.seen and self.per_preset() is True
            if taken:
                self.want, self.busy, self.said = (epoch, to), True, None
                self.wake.notify_all()
            else:
                self.sent = None                    # (the page is told again what is there, over what the hand set)
        self.show()
        return taken

    def ask_again(self, after=0.0):
        """Read the preset's values and the global ones again."""
        with self.wake:
            self.globals_due = True
            self._due(after)

    def _due(self, after):
        self.due, self.tries = self.clock() + after, 0
        self.wake.notify_all()

    # ---- what the pages draw

    def _global(self, vid):
        setting = self.settings.get(vid)
        return None if setting is None else floor_unbound.current(setting, self.changes.values)

    def per_preset(self):
        now = self._global(PER_PRESET)
        return None if now is None else now == 1

    def view(self):
        """The tile and its controls, or None: no tile. raw: the preset's number (None: being read)."""
        if not self.seen or self.absent or not self.changes.offered:
            return None
        beats, accent = self._global(BEATS), self._global(ACCENT)
        on = self._global(ON)
        common = None if beats is None or accent is None else {'beats': beats + LEAST_BEATS, 'accent': accent == 1}
        asked = self.changes.said.get(floor_unbound.row_id(self.settings[PER_PRESET])) or {}
        own, per = values(self.raw), self.per_preset()
        state = 'reading' if self.raw is None else 'newer' if self.raw == NEWER else 'read'
        source = None if state == 'reading' and per else 'preset' if own and per else 'global'
        return {'epoch': self.epoch, 'state': state, 'own': own, 'global': common, 'perPreset': per, 'source': source,
                'now': own if source == 'preset' else common if source == 'global' else None,
                'metronome': None if on is None else on != 0, 'busy': self.busy, 'said': self.said,
                'turning': asked.get('state')}

    def show(self):
        view = self.view()
        if view != self.sent:
            self.sent = view
            if self.on_show is not None:
                self.on_show(view)

    # ---- the exchanges, on the module's own thread

    def run(self):
        while not self.closed and not self.changes.detached.is_set():
            try:
                self.step()
            except Exception as error:              # (the tile only: never the launcher)
                self.busy, self.due = False, None
                self.trace({'event': 'failed', 'error': type(error).__name__})
            with self.wake:
                now = self.clock()
                if self.want is None or not self.changes.offered:
                    self.wake.wait(.5 if self.due is None or not self.shown else min(.5, max(.01, self.due - now)))

    def start(self):
        threading.Thread(target=self.run, name='floor-metronome', daemon=True).start()
        return self

    def step(self):
        """One thing that is due: a change, or a reading."""
        if self.absent or not self.changes.offered:
            if self.sent is not None:
                self.show()
            return
        if self.want is not None:
            epoch, _ = self.want
            self._change(epoch)
        elif self.shown and self.due is not None and self.clock() >= self.due:
            self._read()

    def _read(self):
        epoch, with_globals = self.epoch, self.globals_due
        self.tries += 1
        got, why = self._job(lambda: self._number(with_globals))
        key = None
        with self.wake:
            if epoch != self.epoch:
                return                              # (of the preset before; the new one has its own reading due)
            self.nones = self.nones + 1 if why == 'none' else 0
            if self.nones >= ABSENT and not self.seen:
                self.absent, self.due = True, None
                self.trace({'event': 'no-number'})
                return
            if why is None:
                self.seen = True
                if with_globals:
                    self.globals_due = False
            if why is None and self.count is not None and got[1] != self.count:
                self._another(got)
            elif why is None and self._behind(got[1]):
                self.raw, self.count = None, got[1]
                left = self.behind + FOLLOW - self.clock()
                self.due = self.clock() + left if left > 0 else self.clock() + SLOW if self.open else None
            elif why is None:
                self.raw, self.count = got
                self._settled(self.count)
                self.due = self.clock() + SLOW if self.open else None
                if self.unsure is not None:
                    if self.unsure == (epoch, self.raw):
                        key, self.said = self.key, None
                    self.unsure = None
            else:
                self.due = self.clock() + (AGAIN if self.tries < TRIES else SLOW)
        if key is not None and self.on_mark is not None:
            self.on_mark(key)
        self.show()

    def _change(self, epoch):
        """The page's change: read, write once, read again. Tried again only while nothing has been written, and always
        with the load count of the values the page showed."""
        deadline, end, got = self.clock() + WRITE_WAIT, None, None
        with self.wake:
            shown = (self.raw, self.count)
        while end is None:
            with self.wake:
                if self.want is None or self.want[0] != epoch or epoch != self.epoch:
                    break
                to = self.want[1]
            got, end = self._job(lambda: self._exchange(epoch, shown, to))
            if end in ('loading', 'busy', 'job', 'link') and self.clock() < deadline:
                end = None
                self.sleep(AGAIN)
        key = None
        with self.wake:
            if end == 'another' and epoch == self.epoch:
                self._another(got)
            elif epoch != self.epoch or end is None:              # (another preset meanwhile: nothing said about it)
                if self.want is None or self.want[0] != self.epoch:
                    self.want, self.busy = None, False
                end = 'dropped'
            else:
                if got is not None:
                    self.raw = got[0]
                if self.want is not None and self.want[1] == to:
                    self.want, self.busy = None, False
                self.said = None if end in ('changed', 'same') else end if end in ('floorChanged', 'kept', 'refused', 'unknown') else 'notSent'
                self.unsure = (epoch, to) if end == 'unknown' else None
                if end == 'changed':
                    key = self.key
                self._due(0 if got is None else SLOW)
        self.trace({'event': 'change', 'end': end})
        if key is not None and self.on_mark is not None:
            self.on_mark(key)
        self.show()

    def _exchange(self, epoch, shown, to):
        got, why = self._number()
        if why is not None:
            return None, why
        if got[1] != shown[1]:
            return got, 'another'
        if got[0] == NEWER or got != shown:
            return got, 'floorChanged'
        if got[0] == to:
            return got, 'same'
        if epoch != self.epoch:
            return None, 'dropped'
        answer = self.changes.request(WRITE, NUMBER, shown[1] << 8 | to)
        if answer.get('refused') is not None:
            return None, self.changes.why(answer)
        rc = answer.get('rc')
        if answer.get('lost') or isinstance(rc, bool) or not isinstance(rc, int) or (rc in LOCAL_CODES and rc not in REFUSED_CODES):
            return None, 'unknown'
        if rc == LOADING:
            return None, 'loading'                  # (or another count: the reading of the next try tells)
        until = self.clock() + WRITE_WAIT
        while True:
            got, why = self._number()
            if why is None or self.clock() >= until or epoch != self.epoch:
                break
            self.sleep(AGAIN)
        if why is not None:
            return None, 'unknown'
        if got[1] != shown[1]:
            return got, 'another'
        return got, 'changed' if got[0] == to else 'kept' if rc == 0 else 'refused'

    def _job(self, work):
        lock = self.changes.job_lock
        if lock is not None and not lock.acquire(timeout=AGAIN):
            return None, 'job'
        try:
            ready, why = self.changes.status()
            return work() if ready else (None, why or 'busy')
        finally:
            if lock is not None:
                lock.release()

    def _number(self, with_globals=False):
        """((the preset's number, the load count), None) or (None, why): 'loading', 'none' (this build does not know the number), or
        what kept the request from going. with_globals: the global settings' words first."""
        if with_globals:
            fresh = {}
            for word in sorted({self.settings[v].word for v in (ON, BEATS, ACCENT, PER_PRESET) if v in self.settings}):
                raw, why = self.changes.read(word)
                if why is None and isinstance(raw, int) and not isinstance(raw, bool):
                    fresh[word] = raw
            if any(self.changes.values.get(word) != raw for word, raw in fresh.items()):
                self.changes.values.update(fresh)
                self.changes.changed()              # (the settings page shows them too)
        answer = self.changes.request(READ, NUMBER, None)
        rc = answer.get('rc')
        if answer.get('refused') is None and not answer.get('lost') and isinstance(rc, int) and not isinstance(rc, bool) and rc != 0:
            return None, 'loading' if rc == LOADING else 'none' if rc not in LOCAL_CODES or rc in REFUSED_CODES else 'no-answer'
        raw, why = self.changes.value_of(answer, NUMBER)
        if why is not None:
            return None, why
        if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= 0xffff:
            return None, 'unreadable'
        number, count = raw & 0xff, raw >> 8
        return (number if number <= HIGHEST else NEWER, count), None

    def trace(self, line):
        self.changes.trace({'type': 'floorMetronome', **line})
