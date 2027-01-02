"""The Floor's capture store while HX Edit is open: "Put on Floor as Full (store slot)" / "Remove Full from Floor" at once.

The store session (floor_capture_store.run_store_session) normally runs at the close of HX Edit Unbound or at its next
start, over its own USB link (PrelaunchTransport), because that link cannot be shared with HX Edit. LiveTransport is the
same seam (transport.request(cmd, params) -> result, TransportError) over HX Edit's own link instead: floor_store_live.js
sends each 0x13 request through HX Edit's own request sender on its librarian service, from Frida's JS thread, and hands
the answer back through an RPC export. StoreClient does not know the difference: the same keys, the per-write ARM_WRITES
gate and its lock, BEGIN / PUT / COMMIT, LIST paging, DELETE, and the same refusals (-68 locked, -67 occupied, -61 full,
-46 bad number, -64 refused ...).

A click (LiveStore.click) queues the action first, exactly as before (floor_capture_store.queue_capture_action), then runs
the store session for that one capture over LiveTransport. While the live sender is in place (its script installed),
whatever does not go through (HX Edit not ready or busy too long, another Floor job, no answer, a closed link, the time
cap, a refusal of the Floor) is said on the row, "Not sent through HX Edit: <why>. Click again to retry.", and its queued
action is taken off: a live failure is seen, never sent later by itself at the close. Only when the script never
installed (another HX Edit, a changed function, another platform) does the action wait in the queue, as before.

One request at a time, never two in flight: a lock here, and the script refuses a second one. HX Edit's own requests on
the librarian service are waited for (IDLE_WAIT), so a store request never goes out while one of them is in flight. A
call that does not come back (CALL_TIMEOUT) leaves the transport unusable for the rest of the session: no second request
could be told apart from it. The Floor locks its write gate by itself 20 s after it was opened, on its own timeout, so a
gate that could not be locked again here does not stay open.
"""

import threading
import time

import msgpack

import floor_capture_store
from floor_capture_store import TransportError, UnreadableAnswer
from floor_capture_store import (JOIN_GRACE, LOCK_TIMEOUT, REQUEST_TIMEOUT, SESSION_GRACE)
from floor_store_contract import COMMAND, OP, DEBUG_OPS, P, ERROR_TEXT

IDLE_WAIT = 1.5             # how long one request waits for HX Edit's own requests on the librarian service to end
IDLE_STEP = 0.02
CALL_TIMEOUT = 8.0          # one request through HX Edit: its own 5 s wait for the answer, and the hand-over around it
STATUS_TIMEOUT = CALL_TIMEOUT   # the script's status / pause (asked with no request of ours out): one that does not
                                # come back in this long means the script's thread is held in HX Edit
PAUSE_SECONDS = 50          # Unbound's own slot reads wait at most this long for a click's session (the view's bound)
# The budget of one click's session. LIVE_UPLOAD: one healthy upload through HX Edit (the direct link's UPLOAD_WORST
# is 6 s; HX Edit's hand-over adds to each of its ~55 requests). One timeout in HX Edit (-28, REQUEST_TIMEOUT) and the
# second attempt after it must fit: StoreClient starts a second attempt only before its cap (LIVE_CAP >= one upload, the
# timeout and 1 s), and stops even the capture in hand at its cap + SESSION_GRACE (>= that, one more upload and 1 s).
# run_store_session gives the client client_cap(watchdog - JOIN_GRACE) = watchdog - JOIN_GRACE - SESSION_GRACE -
# REQUEST_TIMEOUT - LOCK_TIMEOUT - 1, so the watchdog is that sum plus LIVE_CAP (34 s; the close's CLICK_WAIT covers it).
LIVE_UPLOAD = 8.0
LIVE_CAP = max(LIVE_UPLOAD + REQUEST_TIMEOUT + 1.0, 2 * LIVE_UPLOAD + REQUEST_TIMEOUT + 2.0 - SESSION_GRACE)
LIVE_WATCHDOG = JOIN_GRACE + SESSION_GRACE + REQUEST_TIMEOUT + LOCK_TIMEOUT + 1.0 + LIVE_CAP
SELF_CHECK = 'HX_UNBOUND_LIVE_SELF_CHECK'       # set to 1: the launch reads the store's LIST at its start and again
SELF_CHECK_WAIT = 90.0                          # through HX Edit once it can, and trace.log compares them
JOB_WAIT = 5.0              # the launcher's one-Floor-job lock (FLOOR_JOB): a click that cannot get it stays queued
BUSY_WAIT = 6.0             # a click waits this long for an IR / NAM transfer of Unbound's own to end (status 'busy')
ALLOWED_OPS = frozenset(value for value in OP.values() if value not in DEBUG_OPS)     # never a developer operation
REGION_KEYS = (P['amp'], P['places'], P['place'])   # the version region's request keys (LiveTransport.versions)
LOCAL_CODES = (-19, -25, -28, -1000, -2000)     # HX Edit's own (the Floor's store never answers with these)
PROGRESS_STEP = 0.1         # the row's progress is said again after each tenth of a send

SENDING = 'Sending to the Floor now'
REMOVING = 'Removing from the Floor now'
STORING = 'Storing on the Floor'
CHECKING = 'Checking the Floor'

# A click that did not go through HX Edit (while its script is in place): the row says so and why, and nothing is left
# queued for the close; clicking again tries again.
LIVE_NOT_SENT = 'Not sent through HX Edit'
RETRY = 'Click again to retry.'
STUCK_RETRY = 'Restart HX Edit Unbound, then click again.'
WHY_WORDS = {
    'busy': 'HX Edit Unbound was still moving IR / NAM data to the Floor',
    'hx-edit': 'HX Edit was busy with the Floor',
    'not-connected': 'HX Edit is not connected to the Floor',
    'offline': 'HX Edit is not connected to the Floor',
    'no-editor': "HX Edit's link to the Floor was not found",
    'no-librarian': "HX Edit's link to the Floor was not found",
    'transport-changed': "HX Edit's link to the Floor changed (it reconnected)",
    'fault': 'the link through HX Edit failed and is off for this launch',
    'unavailable': 'the link through HX Edit is not in place',
    'not-installed': 'the link through HX Edit is not in place',
    'detached': 'HX Edit closed',
    'sending': 'an earlier request is still inside HX Edit',
    'stuck': 'a request never came back from HX Edit, so nothing more goes through it this launch',
    'serial': 'another send through HX Edit was still going',
    'job': 'HX Edit Unbound was busy with another Floor job',
    'link': 'a Floor setting was being changed through HX Edit',
    'not-ready': 'HX Edit could not reach the Floor',
    'no answer': "HX Edit's script did not answer",
    'no answer from the script': "HX Edit's script did not answer",
    'params': 'the request could not be made',
    'decode': 'HX Edit could not read the request',
    'HX Edit could not write to the Floor': 'HX Edit could not write to the Floor',
    'the link closed': "the Floor's link closed (unplugged or switched off?)",
    'not-mounted': 'the Floor could not read its capture store (not mounted)',
}
WHY_PREFIXES = (('HX Edit did not answer', 'a request never came back from HX Edit'),
                ('HX Edit script gone', 'HX Edit closed, or its script went away'),
                ('script:', "HX Edit's script could not be called"),
                ("HX Edit's script did not answer", "HX Edit's script did not answer"))
STATUS_WORDS = {
    'busy': 'no answer from the Floor in time (or HX Edit was busy with it)',
    'locked': 'the Floor would not open its capture store for writing',
    'full': "the Floor's capture store is full",
    'mismatch': 'it was made for another firmware',
    'stale': 'the Floor holds something else at that number now',
    'failed': 'the Floor refused it',
    'time-cap': 'it ran out of time',
    'stopped': 'an earlier step failed',
    'no-converter': 'the hx-unbound-floor tools are not beside the editor',
    'convert-failed': 'it could not be converted',
    'unreadable': "the Floor's answer could not be read through HX Edit",
    'list-incomplete': "the Floor's list came back short or unreadable through HX Edit (live list incomplete), so "
                       "whether it is there is not known",
    'no-store': 'this Floor firmware has no capture store',
    'not-mounted': 'the Floor could not read its capture store (not mounted)',
    'refused': 'it would have changed its Model number (see the row)',
}

# A Remove from Floor of a capture in the store, asked first of HX Edit (namView.storeUsers): refused while a preset plays
# its number with a block that plays it (the loaded one, or one opened in this editor), or when that cannot be told, as
# the IR slots' Remove from Floor is refused. A number asked again this often while the preset is being read.
USERS_TRIES = 3
USERS_STEP = 0.3


NUMBER_UNKNOWN = "Read the Floor's store first (open Floor slots), then remove."
ON_FLOOR_STATES = ('on-floor', 'needs-resend', 'damaged')      # (a record a remove is queued for: nam_library)


def played_here(firmware, variant):
    """Whether a block of this Floor plays this version from its store (floor_firmware.store_models): only then can a
    preset play it there, and only then is a Remove from Floor of it asked about. None (a kind no block plays): no."""
    import floor_firmware
    from floor_store_contract import BLOCK_VARIANTS
    return variant is not None and any(variant in BLOCK_VARIANTS[block] for block in floor_firmware.store_models(firmware))


def users_refusal(answer, number):
    """The words that refuse a Remove from Floor of the capture at store number `number`, from namView.storeUsers's
    answer ({state: 'known', presets, beside} or {state: 'unknown', reason, preset?}, with editing: the preset being
    edited's blocks on it now, unsaved), or None: nothing known plays it."""
    editing = answer.get('editing') if isinstance(answer, dict) else None
    if type(editing) is int and editing > 0:
        return f"The preset you're editing uses Model {number} (unsaved). Change or delete that block first."
    if not isinstance(answer, dict) or answer.get('state') != 'known':
        who = answer.get('preset') if isinstance(answer, dict) and isinstance(answer.get('preset'), str) else ''
        return f'Could not tell whether {who or "a preset"} uses Model {number}. Nothing was removed.'
    if answer.get('beside'):
        return f'The loaded preset uses Model {number}. Nothing was removed.'
    presets = [str(label) for label in answer.get('presets') or () if label]
    if presets:
        more = f' and {len(presets) - 1} more' if len(presets) > 1 else ''
        return f'Model {number} is used by {presets[0]}{more}. Nothing was removed.'
    return None


class LiveTransport:
    """transport.request(cmd, params) -> the reply's result, through HX Edit's own link (floor_store_live.js).
    call(hex) is the script's floorStoreRequest export (exports_sync.floor_store_request). on_progress(op, done) is told what is sent: op its name, done
    the share of a capture's bytes sent so far (PUTs) or None."""

    def __init__(self, call, *, on_progress=None, idle_wait=IDLE_WAIT, idle_step=IDLE_STEP, call_timeout=CALL_TIMEOUT,
                 clock=time.monotonic, sleep=time.sleep, on_hung=None, versions=False):
        self.call, self.on_progress, self.on_hung = call, on_progress, on_hung
        # one amp, one number: SUMMARY and the region's keys (amp, places, place) go through only for a Floor
        # whose 0x4f said it has the version region (floor_firmware.version_store); any other Floor never gets one
        self.versions = bool(versions)
        self.hung = False                      # a call did not come back (it may still be inside HX Edit)
        self.idle_wait, self.idle_step, self.call_timeout = idle_wait, idle_step, call_timeout
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()          # one request in flight, ever
        self._cancelled = threading.Event()
        self._broken = None                    # why nothing more can be sent this session
        self._total = None                     # the capture's size (BEGIN), for the progress of its PUTs
        self.requests = 0
        self.busy_waits = 0                    # requests that had to wait for HX Edit's own

    # -- the seam StoreClient uses

    def request(self, cmd, params, timeout=None):
        if self._cancelled.is_set():
            raise TransportError(None, 'cancelled')
        return self._request(cmd, params)

    def final(self, cmd, params, timeout=None):
        """The write gate's lock at the end of a write: sent although cancel() was called. Never on a transport whose last
        call did not come back (it may still be in HX Edit: a second request could not be told apart from it)."""
        return self._request(cmd, params)

    def cancel(self):
        self._cancelled.set()

    @property
    def cancelled(self):
        return self._cancelled.is_set()

    @property
    def broken(self):
        return self._broken

    def close(self):
        """Nothing to close: the link is HX Edit's."""

    # -- one request

    def _request(self, cmd, params):
        body = dict(params or {})
        op = body.get(P['op'])
        if cmd != COMMAND or op not in ALLOWED_OPS:
            raise TransportError(None, 'not a store request this editor sends')
        if not self.versions and (op == OP['SUMMARY'] or any(key in body for key in REGION_KEYS)):
            raise TransportError(None, 'not a store request this editor sends')
        if not self._lock.acquire(timeout=self.call_timeout + self.idle_wait):
            raise TransportError(None, 'another request is still in HX Edit')
        try:
            if self._broken:
                raise TransportError(None, f'link lost: {self._broken}')
            # bytes go as msgpack str (raw): HX Edit reads a str as data and sends it on as it is
            packed = msgpack.packb(body, use_bin_type=False).hex()
            self._progress(op, body)
            deadline = self._clock() + self.idle_wait
            while True:
                answer = self._call(packed)
                if (isinstance(answer, dict) and answer.get('refused') == 'busy' and self._clock() < deadline
                        and not (self._cancelled.is_set() and op != OP['ARM_WRITES'])):
                    self.busy_waits += 1
                    self._sleep(self.idle_step)
                    continue
                return self._answer(answer)
        finally:
            self._lock.release()

    def _call(self, packed):
        """The script's export, on a thread of its own so a call that never comes back cannot hold the session."""
        box = {}

        def run():
            try:
                box['answer'] = self.call(packed)
            except BaseException as error:          # (the script is gone: HX Edit closed, the session detached)
                box['error'] = error
        self.requests += 1
        worker = threading.Thread(target=run, name='floor-store-live-call', daemon=True)
        worker.start()
        worker.join(self.call_timeout)
        if worker.is_alive():
            self._broken, self.hung = 'HX Edit did not answer', True
            if self.on_hung is not None:
                try:
                    self.on_hung(self._broken)
                except Exception:
                    pass
            raise TransportError(None, self._broken)
        if 'error' in box:
            self._broken = f'HX Edit script gone ({type(box["error"]).__name__})'
            raise TransportError(None, self._broken)
        return box.get('answer')

    def _answer(self, answer):
        if not isinstance(answer, dict):
            self._broken = 'no answer from the script'
            raise TransportError(None, self._broken)
        refused = answer.get('refused')
        if refused is not None:
            why = answer.get('why') or ''
            if refused == 'busy':
                raise TransportError(None, 'HX Edit is busy with the Floor')
            if refused != 'in-flight':
                self._broken = f'{refused} {why}'.strip()
            raise TransportError(None, f'not sent through HX Edit: {refused} {why}'.strip())
        rc = answer.get('rc')
        if not isinstance(rc, int) or isinstance(rc, bool):
            self._broken = 'no answer from the script'
            raise TransportError(None, self._broken)
        if rc != 0:
            if rc in LOCAL_CODES or answer.get('local'):
                if rc == -25:                       # the write itself failed: the link is in trouble
                    self._broken = 'HX Edit could not write to the Floor'
                raise TransportError(None, f'HX Edit: {answer.get("local") or rc}')
            raise TransportError(rc, f'error {rc}: {ERROR_TEXT.get(rc, "refused")}')
        if answer.get('nil'):
            if answer.get('why') == 'encode':       # the Floor answered; HX Edit's encoder could not write it back
                raise UnreadableAnswer(None, "the Floor's answer could not be read through HX Edit (encode)")
            self._broken = 'the link closed'
            raise TransportError(None, 'no result: the link closed')
        try:
            return msgpack.unpackb(bytes.fromhex(answer.get('result') or ''), raw=True, strict_map_key=False)
        except Exception:
            raise UnreadableAnswer(None, "the Floor's answer could not be read through HX Edit") from None

    def _progress(self, op, body):
        if self.on_progress is None:
            return
        done = None
        if op == OP['BEGIN']:
            total = body.get(P['total'])
            self._total = total if isinstance(total, int) and total > 0 else None
            done = 0.0
        elif op == OP['PUT'] and self._total:
            offset, data = body.get(P['offset']), body.get(P['data'])
            if isinstance(offset, int) and isinstance(data, (bytes, bytearray)):
                done = min(1.0, (offset + len(data)) / self._total)
        name = next((key for key, value in OP.items() if value == op), str(op))
        try:
            self.on_progress(name, done)
        except Exception:
            pass


class LiveStore:
    """What the library's "Put on Floor as Full (store slot)" / "Remove Full from Floor" use while HX Edit Unbound is open.
    exports(name, *args): the script's RPC export by its Python name (floor_store_status, floor_store_request,
    floor_store_pause: frida-python's exports_sync turns them into the script's floorStoreStatus, floorStoreRequest,
    floorStorePause); detached: the session's Event. job_lock: the launcher's one-Floor-job lock (FLOOR_JOB). Nothing here
    raises into a page.

    While the live sender is in place (its script installed), a click never leaves its action in the queue: whatever
    stops it (HX Edit not ready, busy too long, another Floor job, no answer, a closed link, the time cap, a refusal of
    the Floor) is said on the row as "Not sent through HX Edit: <why>. Click again to retry." and the queued action is
    taken off, so nothing goes to the Floor at the close by itself. The queue is only for a launch whose script never
    installed (click() below)."""

    def __init__(self, exports, detached=None, *, job_lock=None, job_wait=JOB_WAIT, trace=None, watchdog=LIVE_WATCHDOG,
                 transport_factory=None, run=None, status_timeout=STATUS_TIMEOUT):
        self.exports, self.detached = exports, detached or threading.Event()
        self.job_lock, self.job_wait, self.watchdog = job_lock, job_wait, watchdog
        self.busy_wait = BUSY_WAIT
        self.status_timeout = status_timeout
        self._trace = trace
        self._serial = threading.Lock()         # one click's session at a time
        self.installed = None                   # the script said it installed (True) or could not (False)
        self.listed = None                      # the store's last whole LIST read through HX Edit ([StoreEntry]), for the Floor view
        self.listed_at = None                   # when that LIST was read (time.monotonic): Put on block checks a fresh one
        self.list_problem = None                # why the last LIST through HX Edit could not be used (shown on the Floor view)
        self.list_stale = False                 # a click changed the store and no LIST was read after it (listing: none)
        self.stuck = None                       # a call into HX Edit never came back: nothing more is sent this launch
        self.summary = None                     # a version Floor: the last whole SUMMARY read through HX Edit ({n: (mask, amp)})
        self.amp_names = None                   # ... and its names of the amps the library does not know ({amp id: name})
        self.transport_factory = transport_factory or (
            lambda progress, versions=False: LiveTransport(self._request, on_progress=progress, on_hung=self._hung,
                                                           versions=versions))
        self.run = run or floor_capture_store.run_store_session

    def _transport(self, progress, firmware):
        """A transport for one session: on a Floor with the version region (and only there) one that lets its requests
        through (LiveTransport.versions)."""
        import floor_firmware
        if floor_firmware.version_store(firmware):
            return self.transport_factory(progress, versions=True)
        return self.transport_factory(progress)

    def note(self, payload):
        """The script's own word on its install ({type: floorStoreLive, event: ready | unavailable})."""
        if isinstance(payload, dict) and payload.get('type') == 'floorStoreLive' and payload.get('event') in ('ready', 'unavailable'):
            self.installed = payload['event'] == 'ready'
            self.trace({'type': 'floorStoreLive', 'event': payload['event'], 'error': str(payload.get('error') or '')[:200]})

    def trace(self, line):
        if self._trace is not None:
            try:
                self._trace(line)
            except Exception:
                pass

    @property
    def offered(self):
        """For the pages: the Send / Remove buttons may say "now" (the script is in place)."""
        return self.installed is True and not self.detached.is_set()

    def _hung(self, why):
        """A call into HX Edit did not come back (LiveTransport): it may still be in there, and the script's thread with
        it, so no call of any kind is made again this launch (a second one would queue behind it)."""
        if not self.stuck:
            self.stuck = why or 'HX Edit did not answer'
            self.trace({'type': 'floorStoreLive', 'event': 'stuck', 'why': self.stuck[:80]})

    def _rpc(self, name, *args):
        """An export other than a request (status, pause), bounded by status_timeout: (answer, None) or (None, why)."""
        if self.stuck:
            return None, 'stuck'
        if self.detached.is_set():
            return None, 'detached'
        box = {}

        def run():
            try:
                box['answer'] = self.exports(name, *args)
            except BaseException as error:
                box['error'] = error
        worker = threading.Thread(target=run, name='floor-store-live-call', daemon=True)
        worker.start()
        worker.join(self.status_timeout)
        if worker.is_alive():
            self._hung("HX Edit's script did not answer")
            return None, 'stuck'
        if 'error' in box:
            return None, f'script: {type(box["error"]).__name__}'
        return box.get('answer'), None

    def _request(self, packed):
        if self.detached.is_set():
            return {'refused': 'unavailable', 'why': 'detached'}
        if self.stuck:
            return {'refused': 'unavailable', 'why': 'stuck'}
        return self.exports('floor_store_request', packed)

    def status(self):
        """(ready, why): can a request go through HX Edit now? Never raises, never waits longer than status_timeout."""
        if self.installed is False:
            return False, 'unavailable'
        answer, why = self._rpc('floor_store_status')
        if why is not None:
            return False, why
        if not isinstance(answer, dict):
            return False, 'no answer'
        self.counts = {key: answer.get(key) for key in ('sent', 'hx2', 'held', 'heldMs', 'heldOut') if key in answer}
        if answer.get('sending') is True and answer.get('ready') is not True:
            return False, 'sending'
        return answer.get('ready') is True, str(answer.get('why') or '')

    counts = None                               # the script's counters as its last status gave them (trace.log)

    def pause(self, on):
        """Unbound's own slot discovery and version rounds wait while a click's session runs (the script's
        floorStorePause; the view lets it go by itself after PAUSE_SECONDS). Whether the script took it."""
        answer, _ = self._rpc('floor_store_pause', bool(on), PAUSE_SECONDS)
        return answer is True

    def listing(self, session=None):
        """What the Floor view shows of the store: (entries, source). The last whole LIST read through HX Edit ('live'),
        else the one of this launch's start session (session: floor_capture_store.SessionReport, 'start'), else (None,
        None)."""
        if self.listed is not None:
            return self.listed, 'live'
        if self.list_stale:                     # (a click changed the store and its LIST was not read: none is known)
            return None, None
        if session is not None and getattr(session, 'listed', None) is not None:
            return session.listed, 'start'
        return None, None

    def read_list(self, library, firmware, done=None, *, check=None):
        """Read the store's LIST through HX Edit now (the Floor view's "Read the Floor's store"), on a thread of its own
        under the same locks as a click; the catalog is brought in line with it and done() is called (the page is drawn
        again). A LIST that comes back short or unreadable (list_problem) changes nothing and is not shown as the store.
        Nothing when the script cannot reach the Floor now: the view keeps what it had. check: {'start': the start
        session's LIST or None}, for the self-check (self_check): its line in trace.log says both counts. Returns the
        thread."""
        def work():
            try:
                store = getattr(firmware, 'store', None)
                if not self._serial.acquire(timeout=self.watchdog):       # (first: see _click)
                    return
                try:
                    ready, why = self.status()
                    if store is None or not ready:
                        self.trace({'type': 'floorStoreLive', 'event': 'list-skipped', 'why': why[:80] if store else 'no store'})
                        if check is not None:
                            self._self_check_line(None, 'not-ready', why, check)
                        return
                    if self.job_lock is not None and not self.job_lock.acquire(timeout=self.job_wait):
                        if check is not None:
                            self._self_check_line(None, 'not-ready', 'job', check)
                        return
                    try:
                        transport = self._transport(None, firmware)
                        client = floor_capture_store.StoreClient(transport, store, time_cap=self.watchdog)
                        listed = client.list()
                        summary = client.summary() if getattr(store, 'amps', False) else None
                        self._read_amp_names(client, library, summary)
                    finally:
                        if self.job_lock is not None:
                            self.job_lock.release()
                finally:
                    self._serial.release()
                self.trace({'type': 'floorStoreLive', 'event': 'list', 'ok': listed.ok, 'status': listed.status,
                            'entries': len(listed.data) if listed.ok else None,
                            'total': getattr(listed.data, 'total', None) if listed.ok else None,
                            'detail': listed.detail[:120] if not listed.ok else None, 'counts': self.counts})
                if check is not None:
                    self._self_check_line(listed, listed.status, listed.detail, check)
                if summary is not None:              # (a version Floor: the amps at every number, one reply)
                    self._keep_summary(library, summary)
                if listed.ok:
                    self.listed, self.list_problem, self.listed_at = listed.data, None, time.monotonic()
                    self.list_stale = False
                    try:
                        library.reconcile_floor_list(listed.data, requeue=False)   # (no send queued by itself)
                    except Exception:
                        pass
                elif listed.status == 'list-incomplete':
                    self.list_problem = 'live list incomplete'
                else:
                    self.list_problem = f'live list not read: {plain(getattr(transport, "broken", None) or listed.status)}'
            except Exception as error:
                self.trace({'type': 'floorStoreLive', 'event': 'list-failed', 'error': f'{type(error).__name__}'})
            finally:
                if done is not None:
                    try:
                        done()
                    except Exception:
                        pass
        thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
        thread.start()
        return thread

    def self_check(self, library, firmware, start_list, done=None, *, wait=SELF_CHECK_WAIT, step=1.0):
        """The read-only self-check (SELF_CHECK): once HX Edit can reach the Floor (up to `wait` s), one LIST
        through HX Edit, compared with this launch's start-session LIST (start_list: its entries; None when it was not
        read). trace.log gets one line, counts only: {event: self-check, status, live, total, start, match}. Writes
        nothing to the Floor. Returns the thread."""
        def work():
            began = time.monotonic()
            ready, why = self.status()
            while not ready and why not in ('stuck', 'unavailable', 'detached') and time.monotonic() - began < wait:
                time.sleep(step)
                ready, why = self.status()
            self.read_list(library, firmware, done, check={'start': start_list}).join(
                self.watchdog + floor_capture_store.LOCK_JOIN)
        thread = threading.Thread(target=work, name='floor-store-self-check', daemon=True)
        thread.start()
        return thread

    self_check_result = None                    # the self-check's trace line, once it ran

    def _self_check_line(self, listed, status, detail, check):
        whole = listed is not None and listed.ok
        live_count = len(listed.data) if whole else None
        start = check.get('start')
        start_count = len(start) if start is not None else None
        line = {'type': 'floorStoreLive', 'event': 'self-check', 'status': status, 'live': live_count,
                'total': getattr(listed.data, 'total', None) if whole else None, 'start': start_count,
                'match': None if live_count is None or start_count is None else live_count == start_count,
                'detail': str(detail or '')[:120]}
        self.self_check_result = line
        self.trace(line)

    def remove_number(self, library, idx, cid, firmware, notice, done=None):
        """The Floor view's Remove from Floor for a store number with no library row on this PC (its library entry deleted,
        or put there from another PC): nothing in the catalog names it, so it does not go through the queue (click); it
        comes off at once through HX Edit, under the same locks as a click (run_job). Only the capture the page showed
        there (cid: its store id) comes off, and only while no library row on this PC is that capture (that one goes
        through its own row's Remove, which keeps its record right). A cid of 4 bytes is an amp id: that amp's versions
        at the number come off (one amp, one number). notice(words) says how it came out, then done() (the
        page is drawn again). On a thread of its own, named as a click's (the close waits for it). Returns the thread."""
        def work():
            try:
                notice(self._remove_number(library, idx, bytes(cid), firmware))
            except Exception as error:
                try:
                    notice(f'Library: {error}')
                except Exception:
                    pass
            finally:
                if done is not None:
                    try:
                        done()
                    except Exception:
                        pass
        thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
        thread.start()
        return thread

    def _remove_number(self, library, idx, cid, firmware):
        def job(client):
            listed = client.list()              # (the Floor's own list now, not the page's)
            if not listed.ok or not isinstance(listed.data, list):
                return 'list', listed
            entry = next((e for e in listed.data if e.idx == idx), None)
            if entry is None:
                return 'empty', None
            if bytes(entry.cid) != cid:
                return 'changed', None
            if library.catalog_problem() is not None:
                return 'unreadable', None       # (its rows cannot be told: none may be taken off as if it had none)
            if library.store_owner(entry.cid, entry.kind) is not None:
                return 'library', None
            import floor_lite_store
            variant = floor_lite_store.variant_of_entry(entry.kind, entry.layers)
            refused = self.number_refusal(idx, variant, firmware)
            if refused:
                return 'users', refused
            result = client.delete(entry, kind=entry.kind)
            if result.ok and getattr(client.store, 'amps', False):
                summary = client.summary()          # (it names file n too: else the number still looks taken)
                if summary.ok:
                    self.summary = summary.data
            return 'delete', result
        def amp_job(client):
            import floor_amps
            amp, listed = int.from_bytes(cid, 'big'), client.list_number(idx)
            if not listed.ok:
                return 'list', listed
            there = [e for e in listed.data if e.place]
            if not there:
                return 'empty', None
            if {e.amp for e in there if e.amp} != {amp}:
                return 'changed', None
            if library.catalog_problem() is not None:
                return 'unreadable', None
            if amp in floor_amps.owners(library):
                return 'library', None
            for entry in there:
                refused = self.number_refusal(idx, entry.variant, firmware) if entry.variant else None
                if refused:
                    return 'users', refused
            for entry in there:
                result = client.delete_version(entry)
                if not result.ok:
                    break
            summary = client.summary()
            if summary.ok:
                self.summary = summary.data
            return 'delete', result
        value, why = self.run_job(firmware, amp_job if len(cid) == 4 else job)
        if value is None:
            return not_sent(why, stuck=bool(self.stuck))
        what, result = value
        self.trace({'type': 'floorStoreLive', 'event': 'remove-number', 'what': what,
                    'status': getattr(result, 'status', None)})
        if what == 'users':
            return result
        if what == 'empty' or (what == 'delete' and result.status == 'absent'):
            return f'Model {idx} was already empty'
        if what == 'changed':
            return f'Model {idx} holds another capture now, so nothing was removed. Pick it again to see what it is.'
        if what == 'unreadable':
            return (f'Model {idx} was not removed: your NAM library on this PC cannot be read now, so whether it is one of '
                    'its captures is not known.')
        if what == 'library':
            return f'Model {idx} is in your library, so nothing was removed: pick it again and use its Remove from Floor.'
        if what == 'delete' and result.ok:
            return f'Removed from the Floor: Model {idx}'
        if what == 'delete' and result.status == 'failed' and result.code == floor_capture_store.BAD_PARAMS:
            return floor_capture_store.REMOVE_REFUSED_MESSAGE
        code = getattr(result, 'code', None)
        if getattr(result, 'status', None) == 'failed' and isinstance(code, int):
            return f'Model {idx} was not removed: the Floor refused it (error {code}: {ERROR_TEXT.get(code, "refused")})'
        return f'Model {idx} was not removed: {STATUS_WORDS.get(getattr(result, "status", None), "it did not go through")}'

    def run_job(self, firmware, work, *, writes=True):
        """A Floor job of many requests through HX Edit (HX Edit Unbound's Lite migration, lite_migration_ui), under the
        same locks as a click: one session at a time (the serial lock first), Unbound's own slot reads paused, HX Edit
        ready (a moment's wait while an import of ours ends), the launcher's one-Floor-job lock. work(client) gets a
        StoreClient over HX Edit's link with no time cap: the job runs as long as its sends do, one request at a time, and
        re-asks the pause between them (pause). Then one LIST, kept as the Floor view's (listing), or none known when it
        cannot be read (list_stale), as after a click. Runs on the caller's thread (give it QUEUE_THREAD's name, so the
        close waits for it). Returns (work's value, None), or (None, why in plain words) when nothing was run.
        writes=False: work only reads (the migration's Review). A LIST after it that cannot be read then changes nothing
        (the list known before stays, as read_list keeps it) and the value comes back with why it was not read."""
        store = getattr(firmware, 'store', None)
        if store is None:
            return None, STATUS_WORDS['no-store']
        if self.stuck:
            return None, plain('stuck')
        if not self._serial.acquire(timeout=self.watchdog + floor_capture_store.LOCK_JOIN):
            return None, plain('serial')
        paused = False
        try:
            paused = self.pause(True)
            ready, why = self.status()
            waited = time.monotonic()
            while not ready and why == 'busy' and time.monotonic() - waited < self.busy_wait:
                time.sleep(0.25)
                ready, why = self.status()
            if not ready:
                return None, plain(why or 'not-ready')
            if self.job_lock is not None and not self.job_lock.acquire(timeout=self.job_wait):
                return None, plain('job')
            try:
                transport = self._transport(None, firmware)
                client = floor_capture_store.StoreClient(transport, store, time_cap=None)
                try:
                    value = work(client)
                finally:
                    try:
                        listed = client.list()
                    except Exception:
                        listed = None
                    if listed is not None and listed.ok:
                        self.listed, self.list_problem, self.listed_at, self.list_stale = (
                            listed.data, None, time.monotonic(), False)
                        unread = None
                    elif not writes:
                        unread = f'its list could not be read: {getattr(listed, "message", "") or getattr(listed, "status", None) or "no answer"}'
                    else:
                        self.listed, self.listed_at, self.list_stale = None, None, True
                        self.list_problem = 'live list not read after a change: read the Floor\'s store again'
                        unread = None
                    self.trace({'type': 'floorStoreLive', 'event': 'job', 'list': getattr(listed, 'status', None),
                                'requests': getattr(transport, 'requests', None),
                                'broken': getattr(transport, 'broken', None)})
            finally:
                if self.job_lock is not None:
                    self.job_lock.release()
        finally:
            if paused:
                self.pause(False)
            self._serial.release()
        return value, unread

    def click(self, library, identity, action, firmware, notice):
        """The button: on a thread of its own (named as floor_capture_store.queue_in_background's, so the close waits for
        it). Returns the thread."""
        def work():
            try:
                self._click(library, identity, action, firmware, notice)
            except Exception as error:
                try:
                    notice(f'Library: {error}')
                except Exception:
                    pass
        thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
        thread.start()
        return thread

    def _click(self, library, identity, action, firmware, notice):
        converted = {}

        def check(path):                        # the converter's check, kept: the session does not convert it twice
            if ':' in identity:                 # a Lite variant's store file (floor_lite_store), kept by its key
                import floor_lite_store
                converted[identity] = floor_lite_store.from_library(library, *identity.split(':', 1))
                return
            converted[str(path)] = floor_capture_store._default_convert(path, 25.0)
        ok, words = floor_capture_store.queue_capture_action(library, identity, action, firmware, check=check)
        if not ok or not any(item['id'] == identity for item in library.floor_queue()):
            notice(words)                       # refused, or a waiting send taken back: nothing for the Floor
            return
        report, reason, transport, paused, refused = None, None, None, False, None
        try:
            if self.stuck:
                reason = 'stuck'
                return
            # the serial lock first: no request of ours is then inside HX Edit, so a status or pause call never waits
            # behind one (the script answers one call at a time) and a slow answer is not taken for a stuck one
            if not self._serial.acquire(timeout=self.watchdog + floor_capture_store.LOCK_JOIN):
                reason = 'serial'
                return
            try:
                paused = self.pause(True)       # (Unbound's own slot reads wait: first, so none starts in the busy wait)
                ready, why = self.status()
                waited = time.monotonic()
                while not ready and why == 'busy' and time.monotonic() - waited < self.busy_wait:
                    time.sleep(0.25)            # (an import or slot check of ours is moving data: it ends in moments)
                    ready, why = self.status()
                if not ready:
                    reason = why or 'not-ready'
                    return
                if action == 'remove':
                    refused = self.users_refusal(library, identity, firmware)
                    if refused:
                        return
                got = self.job_lock.acquire(timeout=self.job_wait) if self.job_lock is not None else True
                if not got:
                    reason = 'job'
                    return
                try:
                    report, transport = self._session(library, identity, action, firmware, converted)
                finally:
                    if self.job_lock is not None:
                        self.job_lock.release()
            finally:
                if paused:
                    self.pause(False)
                self._serial.release()
        finally:
            if refused:                         # (a preset plays it: its queued remove is taken back, the row as it was)
                library.record_floor_result(identity, 'drop')
                self.trace({'type': 'floorStoreLive', 'event': 'remove-refused', 'words': refused[:120]})
                notice(refused)
            else:
                said = self._finish(library, identity, action, report, reason, transport)
                notice(said or words)

    def store_numbers(self, library, identity):
        """The store numbers this capture (a store key) holds on the Floor: its record's, and the last LIST's file of its id
        and kind. () when none is known (never stored)."""
        import nam_library
        try:
            capture, variant = nam_library.split_store_key(identity)
            record = library.floor_record(identity) or {}
        except (ValueError, KeyError):
            return ()
        numbers = set()
        if isinstance(record.get('idx'), int) and not isinstance(record.get('idx'), bool):
            numbers.add(record['idx'])
        try:
            cid = (nam_library.full_cid(capture, library.entries().get(capture)) if variant == 'full'
                   else bytes.fromhex(str(record.get('cid') or '')))
        except ValueError:
            cid = b''
        kind = floor_capture_store.VARIANTS[variant][0]
        for entry in (self.listed or ()) if len(cid) == 16 else ():
            if getattr(entry, 'cid', None) == cid and getattr(entry, 'kind', None) == kind:
                numbers.add(entry.idx)
        return tuple(sorted(n for n in numbers if 1 <= n <= 128))

    def users_refusal(self, library, identity, firmware):
        """Before a Remove from Floor: the words refusing it while a preset plays one of its store numbers with a block
        that plays it, or that cannot be told (users_refusal), else None. Asks HX Edit's script (namView.storeUsers),
        bounded by status_timeout; a preset being read right then is asked again (USERS_TRIES). A capture on the Floor
        whose number is not known (no number in its record, no LIST read) is refused until the store is read
        (NUMBER_UNKNOWN); a send still waiting, taken back, touches nothing on the Floor and is not asked about."""
        import nam_library
        try:
            variant = nam_library.split_store_key(identity)[1]
        except ValueError:
            return None
        if not played_here(firmware, variant):
            return None
        numbers = self.store_numbers(library, identity)
        if not numbers:
            try:
                state = (library.floor_record(identity) or {}).get('state')
            except (ValueError, KeyError):
                state = None
            return NUMBER_UNKNOWN if state in ON_FLOOR_STATES else None
        for number in numbers:
            words = self.number_refusal(number, variant, firmware)
            if words:
                return words
        return None

    def number_refusal(self, number, variant, firmware):
        """users_refusal for one store number and the version of the capture there ('full', 'original', 'light16', …):
        HX Edit's script asked (namView.storeUsers), again while a preset is being read (USERS_TRIES). None at once for a
        version no block on this Floor plays from the store (played_here): no preset can play it there."""
        if not played_here(firmware, variant):
            return None
        for attempt in range(USERS_TRIES):
            answer, why = self._rpc('floor_store_users', number, variant)
            if why is not None:
                answer = {'state': 'unknown', 'reason': why}
            if (attempt + 1 < USERS_TRIES and isinstance(answer, dict) and answer.get('state') != 'known'
                    and answer.get('reason') in ('preset-busy', 'preset-changing', 'no-header')):
                time.sleep(USERS_STEP)
                continue
            break
        words = users_refusal(answer, number)
        if words:
            self.trace({'type': 'floorStoreLive', 'event': 'store-users', 'number': number, 'variant': variant,
                        'state': answer.get('state') if isinstance(answer, dict) else None,
                        'reason': str(answer.get('reason') or '')[:40] if isinstance(answer, dict) else ''})
        return words

    def _finish(self, library, identity, action, report, reason, transport):
        """After a click: the words for the status line, and no queued action left behind. A click that did not go
        through drops its queued action with "Not sent through HX Edit: <why>. Click again to retry." on the row (the
        close does not send it by itself). Never raises."""
        try:
            status = next((status for item, _, status in (report.results if report is not None else ()) if item == identity),
                          None)
            succeeded = status == 'ok' if action == 'send' else status in ('ok', 'absent')
            still = any(item['id'] == identity and item['action'] == action for item in library.floor_queue())
            if succeeded and not still:
                return self.outcome(library, identity, action, report)
            if not still:                       # the session gave it up with its own words (not an A2 Full, file gone)
                return self.outcome(library, identity, action, report)
            why = self._why(report, status, reason, transport, succeeded, identity)
            words = not_sent(why, stuck=bool(self.stuck))
            library.record_floor_result(identity, 'drop', message=words)
            self.trace({'type': 'floorStoreLive', 'event': 'not-sent', 'action': action, 'status': status,
                        'reason': (reason or getattr(transport, 'broken', None) or '')[:80]})
            return words
        except Exception as error:
            self.trace({'type': 'floorStoreLive', 'event': 'finish-failed', 'error': type(error).__name__})
            return None

    def _why(self, report, status, reason, transport, succeeded, identity):
        if reason is not None:
            return plain(reason)
        if report is None:
            return 'it did not start (nothing to send, or no store on this Floor)'
        if succeeded or report.watchdog:
            return (f'it took longer than {int(self.watchdog)} s; Read the Floor\'s store to see whether it is there'
                    if report.watchdog else 'it ended without its result being written')
        if self.stuck:
            return plain('stuck')
        broken = getattr(transport, 'broken', None)
        if broken and status in ('busy', 'failed', 'time-cap', 'stopped', None):
            return plain(broken)
        code = (getattr(report, 'codes', None) or {}).get(identity)
        if status == 'failed' and isinstance(code, int):
            return f'the Floor refused it (error {code}: {ERROR_TEXT.get(code, "refused")})'
        return STATUS_WORDS.get(status, 'it did not go through')

    def _session(self, library, identity, action, firmware, converted):
        said = {'share': -1.0}

        def progress(op, done):
            if op == 'BEGIN' or (op == 'PUT' and done is not None and done - said['share'] >= PROGRESS_STEP):
                said['share'] = done or 0.0
                library.set_floor_progress(identity, f'{SENDING}: {int(round((done or 0.0) * 100))}%')
            elif op == 'COMMIT':
                library.set_floor_progress(identity, STORING)
            elif op == 'DELETE':
                library.set_floor_progress(identity, REMOVING)
        library.set_floor_progress(identity, SENDING if action == 'send' else REMOVING)
        transport = self._transport(progress, firmware)

        def convert(path):
            return converted.get(str(path)) or floor_capture_store._default_convert(path, 25.0)
        lite = {}
        if ':' in identity:                     # (the Full's call is exactly as it always was)
            lite['convert_lite'] = lambda item: (converted.get(item['id'])
                                                 or floor_capture_store._default_convert_lite(library, item))
        started = time.monotonic()
        report = None
        try:
            report = self.run(firmware, library, firmware_tools=None, transport=transport, convert=convert,
                              watchdog=self.watchdog, only=identity, requeue=False, **lite)
            self._keep_list(report)
        finally:
            # (after the list is kept: this is the click's last library change, and the redraw it fires builds the Floor
            # view, the Workbench's oldInStore and the Focus picker's store numbers from listing())
            library.set_floor_progress(identity, None)
        counts = {}
        for _, _, status in (report.results if report is not None else ()):
            counts[status] = counts.get(status, 0) + 1
        self.trace({'type': 'floorStoreLive', 'event': 'session', 'action': action, 'results': counts,
                    'seconds': round(time.monotonic() - started, 1), 'requests': getattr(transport, 'requests', None),
                    'busyWaits': getattr(transport, 'busy_waits', None), 'broken': getattr(transport, 'broken', None),
                    'watchdog': getattr(report, 'watchdog', None), 'list': getattr(report, 'list_status', None),
                    'unconfirmed': len(getattr(report, 'unconfirmed', None) or ()), 'counts': self.counts})
        return report, transport

    def _read_amp_names(self, client, library, summary):
        """The Floor's names of the amps this library does not know (floor_capture_store.amp_names). Never raises."""
        if not getattr(summary, 'ok', False):
            return
        try:
            import floor_amps
            self.amp_names = floor_capture_store.amp_names(client, summary.data, floor_amps.owners(library), self.amp_names)
        except Exception as error:
            self.trace({'type': 'floorStoreLive', 'event': 'names-failed', 'error': f'{type(error).__name__}'})

    def _keep_summary(self, library, summary):
        """A version Floor's SUMMARY read through HX Edit: kept for the amp page, and the amp records brought in line."""
        if getattr(summary, 'ok', False):
            self.summary = summary.data
            try:
                import floor_amps
                floor_amps.reconcile(library, summary.data)
            except Exception:
                pass

    def _keep_list(self, report):
        """A click's session's LIST as the Floor view's (the store as this session left it). A session that tried
        something and has no whole LIST to show for it leaves no list at all (listing() is then (None, None), not the one
        from before the click nor the start's): an old list may still show a capture just removed, and a Clear or a drag
        would trust it."""
        if report is None:
            return
        if report.listed is not None:
            self.listed, self.list_problem, self.listed_at, self.list_stale = report.listed, None, time.monotonic(), False
            return
        if report.list_status == 'list-incomplete':
            self.list_problem = 'live list incomplete'
        if report.results or getattr(report, 'watchdog', False):     # (a watchdog: a write may have landed)
            self.listed, self.listed_at, self.list_stale = None, None, True
            self.list_problem = self.list_problem or 'live list not read after a change: read the Floor\'s store again'

    @staticmethod
    def outcome(library, identity, action, report):
        """The status line after a click's session: plain words (the row says the same or "Model N")."""
        status = next((status for item, _, status in (report.results if report is not None else ()) if item == identity), None)
        try:
            if ':' in identity:                 # a Lite variant's record
                store = library.floor_record(identity)
            else:
                store = (library.entries().get(identity) or {}).get('floorStore')
        except Exception:
            store = None
        import nam_library
        if status == 'ok' and action == 'send' and isinstance(store, dict) and isinstance(store.get('idx'), int):
            if identity in (getattr(report, 'unconfirmed', None) or ()):
                return f'Sent to the Floor: Model {store["idx"]} ({floor_capture_store.STORED_LIST_UNREADABLE})'
            return f'Sent to the Floor: Model {store["idx"]}'
        if status in ('ok', 'absent') and action == 'remove':
            return 'Removed from the Floor' if status == 'ok' else 'It was not on the Floor'
        return nam_library.floor_store_text(store) if store else None


# --- one amp, one number (a Floor whose 0x4f says its store has the version region: floor_firmware.version_store) -----

AMP_ACTIONS = ('send', 'off', 'move')
AMP_WHY = {'busy': 'the Floor stopped answering (cable out, or switched off?)',
           'other-amp': 'another amp is at that number now', 'stopped': 'the amp at that number has to come off first',
           'no-versions': 'this Floor firmware keeps one version per number'}
AMP_STOPPING = ('locked', 'busy', 'time-cap', 'not-mounted', 'list-incomplete', 'unreadable', 'stopped', 'other-amp')
AMP_USED = 'Number {n} is played by {who}. Nothing was taken off: change those presets first, or pick them on the Floor.'
AMP_EDITING = "The preset you're editing plays number {n} (unsaved). Change or delete that block first."
AMP_UNKNOWN = 'Could not tell whether {who} plays number {n}. Nothing was taken off.'
AMP_SENT = 'Sent to the Floor: number {n}'
AMP_PART = '{got} of {of} versions on the Floor at number {n}'
AMP_OFF = 'Taken off the Floor: number {n}'
AMP_FULL_STAYS = 'Its Full stays at number {n}. {why}'
AMP_FULL_WAITS = 'Its Full was not sent: it goes where its {name} from before is, at number {n}. {why}'
AMP_NOTHING = 'Nothing was sent: {why}'
AMP_NOT_OFF = 'Not taken off number {n}: {why}'


def moves(do, before, number):
    """Whether an amp action takes the amp off its number: Take off, Change number, and a send to another number."""
    return do in ('off', 'ampOff', 'move', 'ampMove') or (do in ('send', 'ampSend') and before is not None
                                                          and number != before)


def _broke(error, notice, outcome, touched=False):
    """A click that ended in an error: said in the notice, and the send dialog told it is over."""
    words = f'Library: {error}'
    for tell, what in ((notice, words), (outcome, {'ok': False, 'words': words, 'queued': False, 'touched': touched})):
        try:
            if tell is not None:
                tell(what)
        except Exception:
            pass


def amp_queued(live, library, identity, request, firmware, notice, outcome=None):
    """The amp page's Send / Take off / Change number when HX Edit's link is not there: queued for the close or the
    next start, as the library's Remove from Floor is (click): with a LiveStore in place (its script not installed),
    the presets that play the amp's number are asked first all the same and name themselves; without one nothing can
    be asked, and it is queued as Remove from Floor is. Returns the thread."""
    import floor_amps

    def work():
        try:
            do = request.get('do')
            entry = library.entries().get(identity) or {}
            before = floor_amps.number_of(entry)
            said = lambda words, ok: (notice(words), outcome is not None and outcome({'ok': ok, 'words': words, 'queued': ok,
                                                                                              'touched': False}))
            wanted, stays = request, None
            if live is not None:
                sender = AmpSender(live)
                if moves(do, before, request.get('num')):
                    refused = sender._refusal(library, identity, firmware)
                    if refused:
                        said(refused, False)
                        return
                wanted, stays = sender._full_stays(library, identity, request, firmware)
                if stays and not wanted.get('variants'):        # (nor a replace: nothing would take the old amp's place)
                    said(stays, False)
                    return
            if do == 'send':
                ok, words = floor_amps.queue_send(library, identity, wanted.get('num'), wanted.get('variants') or (),
                                                  replace=bool(wanted.get('replace')))
            elif do == 'move':
                ok, words = floor_amps.change_number(library, identity, request.get('num'), replace=bool(request.get('replace')))
            else:
                ok, words = floor_amps.queue_off(library, identity)
            said(words if not ok else f'{AMP_WAITING}. {stays}' if stays else AMP_WAITING, ok)
        except Exception as error:
            _broke(error, notice, outcome)
    thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
    thread.start()
    return thread


AMP_WAITING = 'Waiting: goes to the Floor when HX Edit Unbound closes, or at its next start'


def amp_users_words(answer, number):
    """The words refusing a Take off (or a change of number) while a preset plays `number` (namView.storeUsers's
    answer, as users_refusal reads it), or None."""
    editing = answer.get('editing') if isinstance(answer, dict) else None
    if type(editing) is int and editing > 0:
        return AMP_EDITING.format(n=number)
    if not isinstance(answer, dict) or answer.get('state') != 'known':
        who = answer.get('preset') if isinstance(answer, dict) and isinstance(answer.get('preset'), str) else ''
        return AMP_UNKNOWN.format(who=who or 'a preset', n=number)
    if answer.get('beside'):
        return AMP_USED.format(n=number, who='the loaded preset')
    presets = [str(label) for label in answer.get('presets') or () if label]
    if presets:
        return AMP_USED.format(n=number, who=', '.join(presets[:3]) + (f' and {len(presets) - 3} more' if len(presets) > 3 else ''))
    return None


class AmpSender:
    """The amp page's one button, through HX Edit's link (LiveStore's script): Send (versions to a number, replacing
    what is there when asked), Take off, Change number. Each step (floor_amps.amp_queue: clear, off, one per version) is a
    session of its own (LiveStore.run, one-upload watchdog), under the same locks as a click, so no watchdog is made
    longer. What arrived stays when a later step does not go; every step that did not go is said on its version ("Did not
    arrive", with why) and taken out of the todo: nothing goes later by itself. A preset known to play the number is named
    before a Take off or a change of number, which are then refused, as Remove from Floor is today."""

    def __init__(self, live):
        self.live, self.ok = live, False
        self.touched = False        # (a clear or off of this click began: some versions may be off the Floor already)

    def click(self, library, identity, request, firmware, notice, done=None, outcome=None):
        """outcome({ok, words, queued, touched}): the page's send dialog is told how the click came out (ok only when
        every version asked for arrived, or the amp came off; touched: a clear or off began, so the Floor may hold less
        than before even when nothing was sent). Told after an error too: the dialog must not wait for ever."""
        def work():
            try:
                self.ok = self.touched = False
                words = self._click(library, identity, request, firmware)
                notice(words)
                if outcome is not None:
                    outcome({'ok': bool(self.ok), 'words': words, 'queued': False, 'touched': self.touched})
            except Exception as error:
                _broke(error, notice, outcome, touched=self.touched)
            finally:
                if done is not None:
                    try:
                        done()
                    except Exception:
                        pass
        thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
        thread.start()
        return thread

    def users(self, number, firmware, variants=None):
        """{state, presets} of the presets known to play `number` with a block of this Floor (namView.storeUsers, asked
        per version a block here plays): for the send dialog's "N presets play number 7"."""
        import floor_amps
        found, state = [], 'known'
        for variant in variants or floor_amps.VERSION_ORDER:
            if not played_here(firmware, variant):
                continue
            answer, why = self.live._rpc('floor_store_users', number, variant)
            if why is not None or not isinstance(answer, dict) or answer.get('state') != 'known':
                state = 'unknown'
                continue
            if answer.get('beside') or (type(answer.get('editing')) is int and answer['editing'] > 0):
                found.append('the loaded preset')
            found += [str(p) for p in answer.get('presets') or () if p and str(p) not in found]
        return {'state': state, 'presets': list(dict.fromkeys(found))}

    def _refusal(self, library, identity, firmware):
        """Before a Take off or a change of number: the words while a preset plays the amp's number, or None. Where a
        block plays its own type only (firmware.own_types), a block whose type is not there is silent already: only the
        versions the number may hold are asked about."""
        import floor_amps
        entry = library.entries().get(identity) or {}
        number, variants = floor_amps.number_of(entry), floor_amps.VERSION_ORDER
        if number is not None and getattr(firmware, 'own_types', False):
            variants = floor_amps.may_hold(entry, number, self.live.summary, self.live.listing()[0])
        return self._played(number, variants, firmware)

    def _full_stays(self, library, identity, request, firmware):
        """A Full that takes something from a preset: one at another number now (a v0.10.0 Full kept its own; the Floor
        holds it once, so it comes off there), or one that goes where the amp's older Lite 16 or Lite 14 is, which a block
        of another version plays (full_silences). (request, None), or while a preset plays it the request without the
        Full, and why; without any version when the Full would come along with a move: then nothing goes."""
        import floor_amps
        if not isinstance(request, dict) or request.get('do') not in ('send', 'move'):
            return request, None
        entry, number, variants = library.entries().get(identity) or {}, request.get('num'), request.get('variants') or ()
        if not floor_amps.full_comes(entry, number, variants):
            return request, None
        at, own = floor_amps.full_elsewhere(entry, number), floor_amps.number_of(entry)
        left = [v for v in variants if v != 'full']
        if at is not None and at != own:                            # (its amp's own number: a move, asked already)
            why = self._played(at, ('full',), firmware)
            if why:
                return dict(request, variants=left), AMP_FULL_STAYS.format(n=at, why=why)
        why = self._played(number, floor_amps.full_silences(entry, number, firmware), firmware)
        if why:
            along = floor_amps.full_comes(entry, number, left)
            return dict(request, variants=[] if along else left), AMP_FULL_WAITS.format(
                n=number, name=floor_amps.NAMES[floor_amps.in_the_way(entry, number)], why=why)
        return request, None

    def _played(self, number, variants, firmware):
        """The words refusing to take these versions off `number` while a preset plays one there, or None."""
        if number is None:
            return None
        for variant in variants:
            if not played_here(firmware, variant):
                continue
            answer, why = self.live._rpc('floor_store_users', number, variant)
            words = amp_users_words({'state': 'unknown', 'reason': why} if why is not None else answer, number)
            if words:
                return words
        return None

    def _click(self, library, identity, request, firmware):
        import floor_amps
        import floor_firmware
        if not floor_firmware.version_store(firmware):
            return floor_capture_store.NO_VERSIONS_MESSAGE
        if not isinstance(request, dict) or request.get('do') not in AMP_ACTIONS:
            return 'Unknown action'
        do = request['do']
        before = floor_amps.number_of(library.entries().get(identity) or {})
        if moves(do, before, request.get('num')):        # (off, a move, and a send to another number than its own)
            refused = self._refusal(library, identity, firmware)
            if refused:
                return refused
        request, stays = self._full_stays(library, identity, request, firmware)
        if stays and not request['variants']:           # (nor a replace: nothing would take the old amp's place)
            return stays
        snapshot = floor_amps.json_copy(library.amp_record(identity))     # (a clear or off that fails: as never asked)
        if do == 'send':
            ok, words = floor_amps.queue_send(library, identity, request.get('num'), request.get('variants') or (),
                                              replace=bool(request.get('replace')))
        elif do == 'off':
            ok, words = floor_amps.queue_off(library, identity)
        else:
            ok, words = floor_amps.change_number(library, identity, request.get('num'), replace=bool(request.get('replace')))
        if not ok:
            return words
        steps = [item for item in floor_amps.amp_queue(library) if item['identity'] == identity]
        why = None
        for item in steps:
            if why is not None:                                     # (an earlier step stopped: this one never went)
                self._not_sent(library, item, why)
                continue
            if self.live.detached.is_set() or self.live.stuck:
                why = plain('detached' if self.live.detached.is_set() else 'stuck')
                self._not_sent(library, item, why)
                continue
            result, reason = self._step(library, item, firmware)
            if item['step'] in ('clear', 'off') and (reason is not None or result is None or not result.ok):
                # (any clear or off that did not go stops the click: the amp is left as it was before it, and the
                # records follow what the Floor now holds)
                why = plain(reason) if reason is not None else (
                    AMP_WHY.get(result.status) or STATUS_WORDS.get(result.status) or 'it did not go through'
                    if result is not None else 'it did not start')
                self._undo(library, identity, snapshot)
                return AMP_NOTHING.format(why=why) if do != 'off' else AMP_NOT_OFF.format(n=before, why=why)
            if reason is not None:
                why = plain(reason)
                self._not_sent(library, item, why)
            elif result is not None and not result.ok:
                words = AMP_WHY.get(result.status) or STATUS_WORDS.get(result.status) or 'it did not go through'
                if result.status in AMP_STOPPING:
                    why = words
                if result.status != 'refused':          # (a conversion's own words stay on the version)
                    self._not_sent(library, item, words)
        record = library.amp_record(identity) or {}
        number = record.get('num') if record.get('num') is not None else request.get('num')
        if do == 'off' and why is None:
            self.ok = True
            return AMP_OFF.format(n=before)
        if why is not None:
            return not_sent(why, stuck=bool(self.live.stuck))
        got = len(floor_amps.on_floor(library.entries().get(identity) or {}))
        failed = [floor_amps.NAMES[v] for v, value in (record.get('versions') or {}).items()
                  if (value or {}).get('state') == 'failed']
        if failed:
            return AMP_PART.format(got=got, of=got + len(failed), n=number) + ': ' + ', '.join(failed) + ' did not arrive'
        if stays:
            return f'{AMP_SENT.format(n=number)}. {stays}'
        self.ok = True
        return AMP_SENT.format(n=number)

    def _undo(self, library, identity, snapshot):
        import floor_amps
        library.change_amp(identity, lambda _old: floor_amps.json_copy(snapshot))
        if self.live.summary is not None:
            try:
                floor_amps.reconcile(library, self.live.summary)
            except Exception:
                pass

    def _not_sent(self, library, item, why):
        import floor_amps
        words = f'Did not arrive: {why}'
        library.change_amp(item['identity'], floor_amps._note_failed(item['identity'], item['num'], words, step=item['step'],
                                                                     requeue=False, variant=item['variant']))

    def _step(self, library, item, firmware):
        """One step's session under a click's locks: (StoreResult or None, None) or (None, why it did not start)."""
        import floor_amps
        live = self.live
        if live.stuck:
            return None, 'stuck'
        if not live._serial.acquire(timeout=live.watchdog + floor_capture_store.LOCK_JOIN):
            return None, 'serial'
        paused = False
        try:
            paused = live.pause(True)
            ready, why = live.status()
            waited = time.monotonic()
            while not ready and why == 'busy' and time.monotonic() - waited < live.busy_wait:
                time.sleep(0.25)
                ready, why = live.status()
            if not ready:
                return None, why or 'not-ready'
            if live.job_lock is not None and not live.job_lock.acquire(timeout=live.job_wait):
                return None, 'job'
            try:
                key = floor_amps.step_id(item['identity'], 'live')
                name = floor_amps.NAMES.get(item['variant'], '')
                said = {'share': -1.0}

                def progress(op, done):
                    if item['action'] != 'send':
                        library.set_floor_progress(key, 'Taking it off the Floor')
                    elif op == 'BEGIN' or (op == 'PUT' and done is not None and done - said['share'] >= PROGRESS_STEP):
                        said['share'] = done or 0.0
                        library.set_floor_progress(key, f'Sending {name}: {int(round((done or 0.0) * 100))}%')
                    elif op == 'COMMIT':
                        library.set_floor_progress(key, f'Storing {name}')
                transport = live._transport(progress, firmware)
                self.touched = self.touched or item['step'] in ('clear', 'off')
                try:
                    report = live.run(firmware, library, firmware_tools=None, transport=transport, watchdog=live.watchdog,
                                      only=item['id'], requeue=False)
                    live._keep_list(report)
                    if report is not None and report.summary is not None:
                        live.summary = report.summary
                finally:
                    # (after what the Floor now holds is kept: this draws the page again, and nothing after the last step
                    # does; drawn before it, the Version row did not know the version just sent)
                    library.set_floor_progress(key, None)
                status = next((st for got, _, st in (report.results if report is not None else ()) if got == item['id']),
                              None)
                live.trace({'type': 'floorStoreLive', 'event': 'amp-step', 'step': item['step'], 'status': status,
                            'watchdog': getattr(report, 'watchdog', None), 'requests': getattr(transport, 'requests', None)})
                if report is not None and report.watchdog:
                    return None, f'it took longer than {int(live.watchdog)} s'
                if status is None:
                    return None, getattr(transport, 'broken', None) or 'it did not start'
                return floor_capture_store.StoreResult(status == 'ok', status, STATUS_WORDS.get(status, status)), None
            finally:
                if live.job_lock is not None:
                    live.job_lock.release()
        finally:
            if paused:
                live.pause(False)
            live._serial.release()


def plain(why):
    """A reason code (the script's why, a transport's broken words, a click's own) in plain words."""
    why = str(why or '').strip()
    if why in WHY_WORDS:
        return WHY_WORDS[why]
    last = why.split()[-1] if why else ''
    if last in WHY_WORDS:
        return WHY_WORDS[last]
    for prefix, words in WHY_PREFIXES:
        if why.startswith(prefix):
            return words
    return why or 'it did not go through'


def not_sent(why, *, stuck=False):
    """The row's words for a click that did not go through HX Edit."""
    return f'{LIVE_NOT_SENT}: {why}. {STUCK_RETRY if stuck else RETRY}'


def click(live, library, identity, action, firmware, notice):
    """The library's Send / Remove: at once through HX Edit when the live sender is in place (live: a LiveStore whose
    script installed; whatever stops it is said on the row and nothing is left queued), else queued for the close or the
    next start (floor_capture_store.queue_in_background), as before: only a launch whose script never installed queues."""
    if live is not None and live.installed is True:
        return live.click(library, identity, action, firmware, notice)
    if live is not None and action == 'remove':
        # (queued for the close: the presets that play it are asked first all the same, as a click through HX Edit asks)
        def work():
            try:
                refused = live.users_refusal(library, identity, firmware)
                notice(refused or floor_capture_store.queue_capture_action(library, identity, action, firmware)[1])
            except Exception as error:
                try:
                    notice(f'Library: {error}')
                except Exception:
                    pass
        thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
        thread.start()
        return thread
    return floor_capture_store.queue_in_background(library, identity, action, firmware, notice)


def remove_number(live, library, idx, cid, firmware, notice, done=None):
    """The Floor view's Remove from Floor for a store number with no library row (LiveStore.remove_number): only through
    HX Edit, while its script is in place. Without it nothing is queued (no catalog record names that capture): the words
    say so. Returns the thread, or None."""
    if live is not None and live.installed is True:
        return live.remove_number(library, idx, cid, firmware, notice, done)
    notice(not_sent(plain('unavailable')))
    return None
