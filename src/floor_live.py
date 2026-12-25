"""The live look (docs/LIVE_LOOK.md): with settings.json "linkBridge" on and HX Edit holding the Floor with the link
bridge, a look change made here reaches the Floor at once, the way a knob turn does. No Apply now, no window.

One worker per HX Edit session: hx-unbound-floor's `floor_look.py live` (store_input CONTRACT 4), started once the bridge's
pipe is there. It reads the Floor's look once (about 6 s, in the background), then for every change asked here writes the
few RAM bytes that differ at once and saves them to the Floor's eMMC a moment later, quick changes in one save. This module
starts it, asks it, and keeps what it said for Art packs' chip (view()):

    phase   "off" (no worker: today's way, Apply now), "reading" (the Floor's look is being read), "ready", "error"
    ram     the tool's "live" / "next-open" / "restart": where a change shows (now / when Focus View opens / after a restart)
    saving  a change is on the Floor and not saved on it yet
    draft   the Floor's screen shows a preset's look not saved yet (look sync, stage 2: docs/LIVE_LOOK.md section 11)
    missing the capture slots whose picture the Floor doesn't hold (the rest of the look is on the Floor)
    scenes  a background the Floor doesn't hold: nothing changed, it needs Update your Floor

A save that finishes marks the look applied (floor-look.json), as a finished Apply now did, so the chip says in step and
the close leaves it alone. A worker that ends with a change not saved leaves it pending, and the close's look over USB
(or the next live look) puts it on the eMMC: see "A cut between the RAM write and the save" in the design note.
"""
import json
import subprocess
import threading
import time
from pathlib import Path

import floor_send

LIVE_CONTRACT = 4                   # hx-unbound-floor store_input CONTRACT with floor_look.py live
PAINT_CONTRACT = 5                  # ... with live --paint and --hold
# (look sync, stage 2: an ask with "saved" too, floor_send.DRAFTS_CONTRACT. The look shown goes to RAM, the saved one to
# the card. Its name is the saved look's hash, and "<saved>-<shown>" while a draft is shown: the saved part is what is
# marked applied)
PAINTS = ('layer', 'all')           # settings.json "livePaint": a paint asked after each change (docs/LIVE_LOOK.md
                                    # section 9); anything else ("off") asks none
# Unset: "all", the stock firmware's own full repaint (INVALIDATE_ALL, none of our code on the Floor), as every live check
# of 2026-12-10 to 12-14 ran it, so the Floor's screen changes by itself as a knob turn does.
PAINT_DEFAULT = 'all'
QUIT_WAIT = 15.0                    # s release() waits for the worker to save what waits and end
BACKOFF = (10.0, 60.0)              # s before starting a worker again after one ended with a failure (the first, the second)
GIVE_UP = 3                         # ... and after this many in a row, none again this session (today's Apply now)
KEEP = 8                            # the looks answered that a later "saved" may still name


def paint_args(settings):
    """The worker's --paint, from settings.json "livePaint" ("layer" or "all"; unset: PAINT_DEFAULT), when the Floor
    tools take it; [] (no paint: a change shows at the Floor's next repaint) for "off" or anything else, or older tools."""
    how = (settings or {}).get('livePaint', PAINT_DEFAULT)
    root = floor_send.tools_root(settings)
    if how in PAINTS and root and floor_send.tools_contract(root) >= PAINT_CONTRACT:
        return ['--paint', how]
    return []


def tools_live(settings=None):
    root = floor_send.tools_root(settings)
    return bool(root) and floor_send.tools_contract(root) >= LIVE_CONTRACT


def wanted(library, settings=None):
    """The live look can run now: the bridge is up (floor_send.bridge_ready), the Floor tools have `live`, they are
    ready (the developer file: the save writes the eMMC), and a send from here says what is on the Floor. A record
    rebuilt from the Floor's manifest with no look applied since (floor_send.first_look): its look is not known here, so
    the first look goes only when asked (Apply now), as today."""
    settings = floor_send._settings() if settings is None else settings
    if not floor_send.bridge_ready(settings) or not tools_live(settings) or not floor_send.readiness(settings)[0]:
        return False
    _, sent_path, look_path = floor_send.paths(getattr(library, 'folder', None))
    return sent_path.is_file() and not floor_send.first_look(sent_path, look_path)


class LiveLook:
    """The worker and what it said. library / memory_of: as floor_send.FloorActions'. on_change(): called (on the
    reader's thread) after every answer, so the panes draw the chip again. popen: subprocess.Popen (tests: a fake)."""

    def __init__(self, library, memory_of, settings=None, on_change=None, popen=None, trace=None, clock=time.monotonic):
        self.library, self.memory_of, self.settings = library, memory_of, settings
        self.on_change = on_change or (lambda: None)
        self.popen = popen or subprocess.Popen
        self.trace = trace or (lambda entry: None)
        self.clock = clock
        self.process = None
        self.lock = threading.Lock()
        self.sent = []                  # the looks asked and not answered yet, oldest first: (name, store, its files)
        self.answered = {}              # hash -> (store, the "live" answer) of the last few answered (a "saved" names one)
        self.on_floor = None            # the hash of the look the Floor shows now (the last "live" answer's)
        self.failures = 0               # workers in a row that ended with a failure (BACKOFF, GIVE_UP)
        self.hold_until = None          # no worker starts before this (clock), after a failure
        self.gave_up = False            # none again this session
        self.last_kind = None           # the worker's last event ("gone": it ended because the link went)
        self.held = None                # the setlists a look change waits on (change: floor_send.held_back), traced once
        self.state = {'phase': 'off', 'ram': None, 'icons_ram': None, 'saving': False, 'missing': [], 'scenes': [],
                      'why': None, 'text': '', 'draft': False, 'blocks': None}

    # ---- what Art packs shows
    def view(self):
        with self.lock:
            return dict(self.state, missing=list(self.state['missing']), scenes=list(self.state['scenes']))

    def running(self):
        return self.process is not None and self.process.poll() is None

    def _settings(self):
        return floor_send._settings() if self.settings is None else self.settings

    def folder(self):
        return getattr(self.library, 'folder', None)

    # ---- the worker
    def start(self):
        """Start the worker when it can run and isn't running. True when one runs now. Not after GIVE_UP failures this
        session, nor before the wait after the last failure is over."""
        if self.running():
            return True
        if self.gave_up or (self.hold_until is not None and self.clock() < self.hold_until):
            return False
        settings = self._settings()
        if not wanted(self.library, settings):
            self._set(phase='off')
            return False
        store_path, _ = floor_send.write_store(self.library, self.memory_of(), settings, with_models=False)
        _, sent_path, _ = floor_send.paths(self.folder())
        command = floor_send.tool_command('live', store_path, sent_path, settings) + paint_args(settings)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            self.process = self.popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding='utf-8', errors='replace',
                                      env=floor_send.tool_env(settings, 'pipe'), creationflags=flags)
        except OSError as error:
            self._set(phase='error', why='error', text=str(error))
            return False
        with self.lock:
            old, self.sent = self.sent, []
        self._drop(old)                 # (after sent is cleared: _drop keeps a file a waiting ask still uses)
        self.answered, self.on_floor, self.last_kind = {}, None, None
        self._set(phase='reading', why=None, text='')
        threading.Thread(target=self._read, args=(self.process,), daemon=True).start()
        self.trace({'type': 'liveLook', 'event': 'started'})
        return True

    def _ask(self, what, **more):
        process = self.process
        if process is None or process.poll() is not None or process.stdin is None:
            return False
        try:
            process.stdin.write(json.dumps(dict({'do': what}, **more)) + '\n')
            process.stdin.flush()
        except (OSError, ValueError):
            return False
        return True

    def change(self):
        """A look change was saved here (Change look, the Floor look page, a capture in a slot): it goes to the Floor now.
        True when the live look took it; False: today's way (it waits for Apply now or the close)."""
        if not self.start():
            return False
        settings = self._settings()
        # (a preset look whose setlist was never read, with no number of its own: the worker would write the Floor's
        # preset tables without it and clear it there. Held back, as at Apply now or the close, until a reading works:
        # floor_send.held_back)
        held = floor_send.held_back(settings, floor_send.preset_numbers(self.folder()), shown=True)
        if held is not None:
            if getattr(self, 'held', None) != held['setlists']:     # (getattr: a LiveLook made without __init__ in tests)
                self.trace({'type': 'liveLook', 'event': 'held', 'why': held['why'], 'setlists': held['setlists']})
            self.held = held['setlists']
            return False
        self.held = None
        try:
            store_path, store = floor_send.write_store(self.library, self.memory_of(), settings, with_models=False)
            sent_record = floor_send._read(floor_send.paths(self.folder())[1])
            saved = floor_send.look_hash(store, sent_record)
            shown = self._shown(store, settings)
            look = saved if shown is None else f'{saved}-{floor_send.look_hash(shown, sent_record)}'
            settled = self._settled()
            with self.lock:
                quiet = not self.sent and not self.state['saving']
                on = self.on_floor
                last = self.sent[-1][0] if self.sent else None
            if shown is None and look in settled and quiet and (on is None or on in settled):
                return True             # (already the Floor's, and nothing else on its way there: nothing to send)
            if shown is not None and on == look and quiet and saved in settled:
                return True             # (this draft is on the Floor's screen, and the saved look on its card)
            if look == last:
                return True             # (the same look is the last one asked and on its way: one ask is enough)
            # (this change's own files: the worker reads them when it gets to the ask, by when the next change may have
            # written floor-send.json again)
            path = Path(store_path).with_name(f'floor-live-{saved}.json')
            floor_send.floor_store.write(path, store)
            files = [path]
            if shown is not None:
                files.insert(0, Path(store_path).with_name(f'floor-live-{look}.json'))
                floor_send.floor_store.write(files[0], shown)
        except (floor_send.SendError, OSError, ValueError) as error:
            self.trace({'type': 'liveLook', 'event': 'store-failed', 'error': str(error)})
            return False
        with self.lock:
            self.sent.append((look, store, files))
        more = {'input': str(files[0])} if shown is None else {'input': str(files[0]), 'saved': str(files[1])}
        if not self._ask('look', look=look, **more):
            with self.lock:
                self.sent.pop()
            self._drop([(look, store, files)])
            return False
        self._set(saving=True)
        return True

    def _shown(self, store, settings):
        """The look shown, when it is not the saved one: the store with the presets' own backgrounds as HX Edit shows
        them (a draft: floor_send.stored_scenes(shown=True)). None: the same look (no draft, or tools before two looks)."""
        root = floor_send.tools_root(settings)
        if not root or floor_send.tools_contract(root) < floor_send.DRAFTS_CONTRACT:
            return None
        backgrounds = store.get('backgrounds') or {}
        assign = backgrounds.get('assign') or {}
        # (each look under its preset's own number: floor_send.preset_numbers, the last reading of the Floor's preset lists)
        numbers = floor_send.preset_numbers(getattr(getattr(self, 'library', None), 'folder', None))
        stored = floor_send.stored_scenes(settings, shown=True, numbers=numbers)
        blocks = floor_send.stored_blocks(settings, shown=True, numbers=numbers) if 'blocks' in assign else None
        if stored == floor_send.stored_scenes(settings, numbers=numbers) and (blocks is None or blocks == assign['blocks']):
            return None
        shown = dict(assign, stored=stored)
        if blocks is not None:                              # (a block's own look not saved yet: the draft too)
            shown['blocks'] = blocks
        return dict(store, backgrounds=dict(backgrounds, assign=shown))

    @staticmethod
    def _files(entry):
        return entry[2] if isinstance(entry[2], (list, tuple)) else [entry[2]]

    @staticmethod
    def _saved_part(look):
        """The saved look's hash in a look's name ("<saved>-<shown>" while a draft is shown)."""
        return look.split('-')[0] if isinstance(look, str) else look

    def _drop(self, entries):
        """Delete the asks' files, but not one a look still waiting in sent uses: the same look asked again (A, B, A)
        shares its file, which the worker reads only when it gets to that ask."""
        with self.lock:
            waiting = {str(path) for entry in self.sent for path in self._files(entry)}
        for entry in entries:
            for path in self._files(entry):
                if str(path) in waiting:
                    continue
                try:
                    Path(path).unlink()
                except OSError:
                    pass

    def _take(self, look):
        """The asked look `look` (None: the oldest) out of sent, with every one asked before it (answered or not, they
        are past). -> its (store, file), or (None, None)."""
        with self.lock:
            at = next((k for k, entry in enumerate(self.sent) if entry[0] == look), None) if look is not None else \
                (0 if self.sent else None)
            if at is None:
                return None, None
            gone, self.sent = self.sent[:at + 1], self.sent[at + 1:]
        self._drop(gone)
        return gone[-1][1], gone[-1][0]

    def _settled(self):
        """The looks that need nothing sent: the one marked applied, and the one noted "missing" (on the Floor except
        the capture pictures it lacks, or a background it lacks: sending it again changes nothing), as pending() and
        apply_look decide."""
        _, _, look_path = floor_send.paths(self.folder())
        told = floor_send._read(look_path) or {}
        said = told.get('missing')
        return {h for h in (told.get('look'), said.get('hash') if isinstance(said, dict) else None) if h}

    def pending(self):
        """A look here that the Floor doesn't show yet and wasn't answered "needs Update your Floor" (as apply_look
        decides at start and close): a capture put in a slot, or a look changed while the live look was off."""
        _, sent_path, look_path = floor_send.paths(self.folder())
        sent = floor_send._read(sent_path)
        if not sent:
            return False
        current = floor_send.look_hash(floor_send.store_contents(self.library, self.memory_of(), self._settings()), sent)
        told = floor_send._read(look_path) or {}
        said = told.get('missing')
        return told.get('look') != current and not (isinstance(said, dict) and said.get('hash') == current)

    def watch(self, stop, settle=10.0, every=2.0, poll=5.0, clock=None):
        """The launcher's thread while HX Edit runs: start the worker once the bridge has been up `settle` seconds (HX
        Edit's own connect is done by then), never while a send window has the bridge; every `poll` seconds with the
        worker ready, a look that is pending goes (a capture put in a slot, a look from before). stop: a threading.Event."""
        clock = clock or self.clock
        seen, polled = None, None
        while not stop.wait(every):
            try:
                now = clock()
                if floor_send.window_state() in ('working', 'stopped') or floor_send.HANDED_OVER:    # (stopped: its Resume needs the bridge)
                    seen = None
                    if not self.gave_up:            # (a send window may have fixed what failed: start afresh after)
                        self.failures, self.hold_until = 0, None
                    continue
                if self.running():
                    view = self.view()
                    if view['phase'] == 'ready' and not view['saving'] and (polled is None or now - polled >= poll):
                        polled = now
                        if self.pending():
                            self.change()
                    continue
                if not wanted(self.library, self._settings()):
                    seen = None
                    if self.view()['phase'] != 'off':
                        self._set(phase='off')
                        self.on_change()
                    continue
                if self.gave_up or (self.hold_until is not None and now < self.hold_until):
                    continue
                seen = now if seen is None else seen
                if now - seen >= settle:
                    polled, seen = None, None
                    self.start()
                    self.on_change()
            except Exception as error:          # (the live look only: never the launcher)
                self.trace({'type': 'liveLook', 'event': 'watch-failed', 'error': str(error)})

    def forget(self):
        """The Floor went away and came back (a restart, a firmware flash): read its look again before the next change."""
        if self._ask('forget'):
            self._set(phase='reading')

    def release(self, wait=QUIT_WAIT):
        """Save what waits and end the worker (before a send window takes the bridge, and at close). True when it ended
        by itself in time."""
        process = self.process
        if process is None:
            return True
        self._ask('quit')
        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=wait)
            ended = True
        except subprocess.TimeoutExpired:
            process.kill()
            ended = False
        self.process = None
        self._set(phase='off')
        return ended

    # ---- the answers
    def _read(self, process):
        for line in process.stdout:
            line = line.strip()
            if not line.startswith('{'):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                self.answer(event)
        code = process.wait()
        if self.process is process:
            self.process = None
            with self.lock:
                unsaved = self.state['saving']
                sent, self.sent = self.sent, []
            self._drop(sent)
            # (a change not saved stays pending: floor-look.json was not marked, so the close's look or the next live
            # look saves it)
            self._set(phase='off' if self.state['phase'] != 'error' else 'error', saving=False)
            if code or self.last_kind != 'gone':
                # (ended by itself, not because the link went: a crash, the Floor's look unreadable (4), the bridge
                # lost, or an end with nothing said while the pipe is still there. Each start
                # reads the Floor again (three windows HX Edit's replies wait behind), so not again at once, and after
                # GIVE_UP in a row not this session: today's chip with Apply now)
                self.failures += 1
                if self.failures >= GIVE_UP:
                    self.gave_up = True
                    self._set(phase='error', why='gave-up', text='')
                else:
                    self.hold_until = self.clock() + BACKOFF[min(self.failures, len(BACKOFF)) - 1]
            self.trace({'type': 'liveLook', 'event': 'ended', 'unsaved': unsaved, 'code': code,
                        'failures': self.failures})
            self.on_change()

    def answer(self, event):
        """One line of the worker's (floor_look.py live --json)."""
        kind = event.get('event')
        folder = self.folder()
        self.last_kind = kind
        if kind == 'state':
            self._set(phase='ready', ram=event.get('ram'), icons_ram=event.get('icons_ram'), why=None, blocks=None)
        elif kind == 'live' and event.get('not_saving'):
            # (the worker stopped saving after a save that failed for a reason that stays: the change is on the
            # Floor's screen, not saved there. The look stays pending (Apply now), nothing is marked applied, and the
            # phase stays error so the chip says so; changes keep going to RAM)
            store, look = self._take(event.get('look'))
            with self.lock:
                if store is not None:
                    self.on_floor = look
            self._set(phase='error', why=event['not_saving'], ram=event.get('ram'), icons_ram=event.get('icons_ram'),
                      saving=False, missing=floor_send.missing_slots({'event': 'look', 'missing_captures':
                                                                      event.get('missing_captures')}, store) or [],
                      scenes=[], text=event.get('message') or '', draft=bool(event.get('draft')), blocks=event.get('blocks'))
            floor_send.note_draft(folder, look if event.get('draft') else None)
        elif kind == 'live':
            store, look = self._take(event.get('look'))
            if store is None and event.get('look') in self.answered:
                # (the same look again: the worker's one retry after a stale save)
                look = event['look']
                store = self.answered[look][0]
            if store is not None:
                with self.lock:
                    self.answered[look] = (store, event)
                    for old in list(self.answered)[:-KEEP]:
                        del self.answered[old]
                    self.on_floor = look
            missing = floor_send.missing_slots({'event': 'look', 'missing_captures': event.get('missing_captures')},
                                               store) or []
            self.failures, self.hold_until = 0, None
            self._set(phase='ready', ram=event.get('ram'), icons_ram=event.get('icons_ram'), saving=bool(event.get('saving')),
                      missing=missing, scenes=[], text=event.get('message') or '', draft=bool(event.get('draft')),
                      blocks=event.get('blocks'))     # ("next-open": its block looks wait for Focus View's table)
            # (a draft on the Floor's screen: the close puts the saved look back there, floor_send.apply_look)
            floor_send.note_draft(folder, look if event.get('draft') else None)
            if not event.get('saving'):
                self._done(folder, look)
        elif kind == 'saved':
            self.failures, self.hold_until = 0, None
            self._done(folder, event.get('look'))
            if 'saving' in event:
                # (a newer look went to the Floor during this save and still waits for its own: "saving" stays until
                # the "saved" that names it)
                saving = bool(event['saving'])
            else:
                # (tools before that: still saving while the look on the Floor is another one, not settled yet)
                settled = self._settled()
                with self.lock:
                    saving = self.on_floor is not None and self.on_floor != event.get('look') and \
                        self._saved_part(self.on_floor) not in settled
            self._set(saving=saving, ram=event.get('ram'), icons_ram=event.get('icons_ram'))
            if 'blocks' in (event.get('late') or []):
                self._set(blocks='live')            # (the save caught Focus View's block table up: the look shown is there)
            if isinstance(event.get('manifest'), dict):
                floor_send.note_look({'event': 'look', 'manifest': event['manifest']}, folder)
        elif kind == 'error':
            why = event.get('why')
            if event.get('code') == 3:
                # (a background the Floor doesn't hold: nothing changed on the Floor; one Update your Floor brings it)
                store, _ = self._take(event.get('look'))
                if store is not None:
                    floor_send.note_missing(store, folder, event)
                settled = self._settled()
                with self.lock:
                    # (still saving: a later look asked, or the one on the Floor now waits for its save; a draft's
                    # saved part is what waits)
                    saving = bool(self.sent) or (self.on_floor is not None and self._saved_part(self.on_floor) not in settled)
                self._set(saving=saving, scenes=list(event.get('missing_scenes') or []),
                          missing=floor_send.missing_slots(event, store) or [], text=event.get('message') or '')
            elif why == 'stale':
                self._set(phase='reading')      # (the worker reads the Floor again and tries the look once more)
            else:
                # (stale again, a save that failed (part of it may be written: the worker says which), a store it
                # couldn't read: the look stays pending, today's chip with Apply now; the worker tries again only when
                # the next change is asked)
                if event.get('look') is not None:
                    self._take(event.get('look'))
                self._set(phase='error', why=why or 'error', saving=False, text=event.get('message') or '')
        elif kind == 'gone':
            self._set(phase='off')
        entry = {'type': 'liveLook', 'event': kind, 'why': event.get('why'), 'ram': event.get('ram'),
                 'requests': event.get('requests'), 'ms': event.get('ms'), 'look': event.get('look'),
                 'written': event.get('written'), 'not_written': event.get('not_written')}
        if kind == 'error':
            # (why alone left an error with no why unexplained (2026-12-09): the worker's own words and code)
            entry.update(code=event.get('code'), message=str(event.get('message') or '')[:400])
        if event.get('not_saving'):
            entry['not_saving'] = event['not_saving']
        if event.get('painted'):
            entry['painted'] = event['painted']
        if event.get('waiting'):
            entry['waiting'] = event['waiting']
        if event.get('draft'):
            entry['draft'] = True
        self.trace(entry)
        self.on_change()

    def _done(self, folder, look):
        """The look `look` (the hash the answer names) is on the Floor and saved (or needed no save): applied, as Apply
        now marks it; with capture pictures the Floor lacks, said once, as Apply now says it. Only that look: a later
        one asked meanwhile is not marked by an earlier one's save."""
        with self.lock:
            store, live = self.answered.get(look, (None, None))
        if store is None:
            return
        caps = (live or {}).get('missing_captures')
        if caps:
            floor_send.note_missing(store, folder, {'event': 'look', 'missing_captures': caps})
        else:
            floor_send.mark_applied(store, folder)

    def _set(self, **changes):
        with self.lock:
            self.state.update(changes)


def chip(live, chip_now, pending):
    """Art packs' chip with the live look running (packs_state): live (the LiveLook's view()) over today's chip.
    -> the chip, or chip_now when the live look has nothing to say."""
    if not live or live.get('phase') in (None, 'off'):
        return chip_now
    if live.get('phase') == 'error':
        return dict(chip_now or {'key': 'in-step', 'tone': 'ok'}, live_error=live.get('why'))
    if live.get('scenes'):
        return {'key': 'needs-send', 'tone': 'wait', 'slots': [], 'scenes': live['scenes'], 'live': True}
    if live.get('missing'):
        return {'key': 'live-missing', 'tone': 'ok', 'slots': live['missing'], 'saving': bool(live.get('saving'))}
    if live.get('phase') == 'reading' and (pending or live.get('saving')):
        return {'key': 'live', 'tone': 'wait', 'reading': True}
    # (block looks waiting for Focus View's block table: not on the Floor's screen yet, as a header not read yet)
    ram = 'next-open' if live.get('blocks') == 'next-open' and live.get('ram') == 'live' else live.get('ram')
    if live.get('saving') or (chip_now or {}).get('key') == 'look':
        return {'key': 'live', 'tone': 'ok', 'saving': True, 'ram': ram}
    if live.get('ram') in ('next-open', 'restart') and (chip_now or {}).get('key') == 'in-step':
        return dict(chip_now, ram=live['ram'])
    return chip_now
