"""The live look (docs/LIVE_LOOK.md): with settings.json "linkBridge" on and HX Edit holding the Floor with the link
bridge, a look change made here reaches the Floor at once, the way a knob turn does. No Apply now, no window.

One worker per HX Edit session: hx-unbound-floor's `floor_look.py live` (store_input CONTRACT 4), started once the bridge's
pipe is there. It reads the Floor's look once (about 6 s, in the background), then for every change asked here writes the
few RAM bytes that differ at once and saves them to the Floor's eMMC a moment later, quick changes in one save. This module
starts it, asks it, and keeps what it said for Art packs' chip (view()):

    phase   "off" (no worker: today's way, Apply now), "reading" (the Floor's look is being read), "ready", "error"
    ram     the tool's "live" / "next-open" / "restart": where a change shows (now / when Focus View opens / after a restart)
    saving  a change is on the Floor and not saved on it yet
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
QUIT_WAIT = 15.0                    # s release() waits for the worker to save what waits and end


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

    def __init__(self, library, memory_of, settings=None, on_change=None, popen=None, trace=None):
        self.library, self.memory_of, self.settings = library, memory_of, settings
        self.on_change = on_change or (lambda: None)
        self.popen = popen or subprocess.Popen
        self.trace = trace or (lambda entry: None)
        self.process = None
        self.lock = threading.Lock()
        self.sent = []                  # the stores of the looks asked, oldest first (each "live" answer takes one)
        self.current = None             # the store of the look the last "live" answer was for (a "saved" one marks it)
        self.last_live = None
        self.state = {'phase': 'off', 'ram': None, 'icons_ram': None, 'saving': False, 'missing': [], 'scenes': [],
                      'why': None, 'text': ''}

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
        """Start the worker when it can run and isn't running. True when one runs now."""
        if self.running():
            return True
        settings = self._settings()
        if not wanted(self.library, settings):
            self._set(phase='off')
            return False
        store_path, _ = floor_send.write_store(self.library, self.memory_of(), settings, with_models=False)
        _, sent_path, _ = floor_send.paths(self.folder())
        command = floor_send.tool_command('live', store_path, sent_path, settings)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            self.process = self.popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding='utf-8', errors='replace',
                                      env=floor_send.tool_env(settings, 'pipe'), creationflags=flags)
        except OSError as error:
            self._set(phase='error', why='error', text=str(error))
            return False
        self.sent, self.current = [], None
        self._set(phase='reading', why=None, text='')
        threading.Thread(target=self._read, args=(self.process,), daemon=True).start()
        self.trace({'type': 'liveLook', 'event': 'started'})
        return True

    def _ask(self, what):
        process = self.process
        if process is None or process.poll() is not None or process.stdin is None:
            return False
        try:
            process.stdin.write(json.dumps({'do': what}) + '\n')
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
        try:
            _, store = floor_send.write_store(self.library, self.memory_of(), settings, with_models=False)
        except (floor_send.SendError, OSError, ValueError) as error:
            self.trace({'type': 'liveLook', 'event': 'store-failed', 'error': str(error)})
            return False
        if floor_send.look_hash(store, floor_send._read(floor_send.paths(self.folder())[1])) == self._applied():
            return True                 # (already the Floor's: nothing to send)
        with self.lock:
            self.sent.append(store)
        if not self._ask('look'):
            with self.lock:
                self.sent.pop()
            return False
        self._set(saving=True)
        return True

    def _applied(self):
        _, _, look_path = floor_send.paths(self.folder())
        return (floor_send._read(look_path) or {}).get('look')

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

    def watch(self, stop, settle=10.0, every=2.0, poll=5.0, clock=time.monotonic):
        """The launcher's thread while HX Edit runs: start the worker once the bridge has been up `settle` seconds (HX
        Edit's own connect is done by then), never while a send window has the bridge; every `poll` seconds with the
        worker ready, a look that is pending goes (a capture put in a slot, a look from before). stop: a threading.Event."""
        seen, polled = None, None
        while not stop.wait(every):
            try:
                now = clock()
                if floor_send.window_running() or floor_send.HANDED_OVER:
                    seen = None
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
                seen = now if seen is None else seen
                if now - seen >= settle:
                    polled = None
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
        process.wait()
        if self.process is process:
            self.process = None
            with self.lock:
                unsaved = self.state['saving']
            # (a change not saved stays pending: floor-look.json was not marked, so the close's look or the next live
            # look saves it)
            self._set(phase='off' if self.state['phase'] != 'error' else 'error', saving=False)
            self.trace({'type': 'liveLook', 'event': 'ended', 'unsaved': unsaved})
            self.on_change()

    def answer(self, event):
        """One line of the worker's (floor_look.py live --json)."""
        kind = event.get('event')
        folder = self.folder()
        if kind == 'state':
            self._set(phase='ready', ram=event.get('ram'), icons_ram=event.get('icons_ram'), why=None)
        elif kind == 'live':
            with self.lock:
                self.current = self.sent.pop(0) if self.sent else self.current
            self.last_live = event
            missing = floor_send.missing_slots({'event': 'look', 'missing_captures': event.get('missing_captures')},
                                               self.current) or []
            self._set(phase='ready', ram=event.get('ram'), icons_ram=event.get('icons_ram'), saving=bool(event.get('saving')),
                      missing=missing, scenes=[], text=event.get('message') or '')
            if not event.get('saving'):
                self._done(folder)
        elif kind == 'saved':
            self._set(saving=False, ram=event.get('ram'), icons_ram=event.get('icons_ram'))
            self._done(folder)
            if isinstance(event.get('manifest'), dict):
                floor_send.note_look({'event': 'look', 'manifest': event['manifest']}, folder)
        elif kind == 'error':
            why = event.get('why')
            if event.get('code') == 3:
                # (a background the Floor doesn't hold: nothing changed on the Floor; one Update your Floor brings it)
                with self.lock:
                    store = self.sent.pop(0) if self.sent else self.current
                if store is not None:
                    floor_send.note_missing(store, folder, event)
                self._set(saving=False, scenes=list(event.get('missing_scenes') or []),
                          missing=floor_send.missing_slots(event, store) or [], text=event.get('message') or '')
            elif why == 'stale':
                self._set(phase='reading')      # (the worker reads the Floor again and goes on by itself)
            else:
                self._set(phase='error', why=why or 'error', text=event.get('message') or '')
        elif kind == 'gone':
            self._set(phase='off')
        self.trace({'type': 'liveLook', 'event': kind, 'why': event.get('why'), 'ram': event.get('ram'),
                    'requests': event.get('requests'), 'ms': event.get('ms')})
        self.on_change()

    def _done(self, folder):
        """The look the last answer was for is on the Floor and saved (or needed no save): applied, as Apply now marks it;
        with capture pictures the Floor lacks, said once, as Apply now says it."""
        store = self.current
        if store is None:
            return
        caps = (self.last_live or {}).get('missing_captures')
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
    if live.get('saving') or (chip_now or {}).get('key') == 'look':
        return {'key': 'live', 'tone': 'ok', 'saving': True, 'ram': live.get('ram')}
    if live.get('ram') in ('next-open', 'restart') and (chip_now or {}).get('key') == 'in-step':
        return dict(chip_now, ram=live['ram'])
    return chip_now
