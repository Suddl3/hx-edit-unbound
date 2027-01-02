"""The Floor's own-captures store, from the editor's side: command 0x13 on the librarian service (service 2).

A firmware build with the store says so in its 0x4f answer (floor_firmware.FloorFirmware.store); without that table no
0x13 request is ever sent. StoreClient does the work over one seam, transport.request(cmd, params) -> result:

  info()                               the store's run-time state (the write gate `armed`, mounted, free places)
  list()                               what is stored (user numbers 1..128). An empty LIST is taken as "nothing
                                       stored" only when INFO says the store is mounted or blank (never formatted):
                                       an unmounted store answers an empty LIST too
  upload(raw, meta, replace_idx=None)  BEGIN, PUTs of put_max bytes, COMMIT, then LIST to confirm. Any error: ABORT and
                                       one full retry, then report. replace_idx re-sends to a number the capture
                                       already has (COMMIT with REPLACE), so presets that point at it keep working
  select(idx)                          play a stored capture (test firmware only; 0 = the built-in one)
  delete(cid)                          remove a capture
  read(idx)                            its stored bytes

Nothing here raises: every call returns a StoreResult (ok, a short status word, the sentence for the capture's row,
the Floor's error code). The launcher never fails or waits longer than the time cap because of the store.

The write gate. The Floor's store is read-only until a host opens its gate (op 0x48 ARM_WRITES, the word "WRIT" in
key 12, key 13 = 1) and the firmware locks it again by itself after a COMMIT or DELETE, on ABORT, on a timeout and when
the stream closes. The client therefore opens the gate for each write (an upload, a delete: not for LIST, INFO, READ), and
sends the lock in a `finally` when the write is over, whatever came of it: a gate the firmware has already locked is
fine (the lock answers "locked" again). A write refused as locked in the middle (the firmware locked it first) re-opens the
gate once and goes again; a second refusal, or a refusal of the arm itself, is remembered: nothing more is written this
launch (StoreClient.locked). INFO's `armed` is a fact to read, not a reason to stop. The lock bypasses the time cap and a
cancelled transport and is one short request, so it fits inside the watchdog's grace. A link that broke on a timeout
(the arm's reply may be the one that was lost) is opened afresh once for the lock: a new stream has no late reply to
mix up. The firmware's own relock when the stream closes is a backstop only: the paths that depend on it are a Floor
that is gone altogether, a fresh stream that will not open, and a worker the close could not wait for.

The converter (raw values v1: the capture-dependent words of the Full's table, 48,428 bytes) is not here: upload takes
its bytes and the meta {layout, vmap, crc32, cid, name} it returns.

PrelaunchTransport opens the link the way floor_firmware.ask_floor does (before HX Edit takes the USB editor
interface), on the librarian service. It drains what the stream still holds first, as nam_inventory.scan_link does.

A split COMMIT (test firmware: COMMIT answers {idx, phase 1} and the Floor writes one step per INFO it is asked) is
followed by polling INFO until the phase says done or failed; the confirming LIST comes after.

The launcher's store session (run_store_session) converts first, then opens the link, and is bounded as a whole: a
soft path that finishes by itself inside the budget, and a watchdog behind it (SESSION_WATCHDOG). `dev=True` and
`debug()` serve a developer tool that is not part of this repository; the launcher never sends a debug operation
(0x40 and up, except ARM_WRITES: the write gate).
"""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field, replace
import re
import secrets
import threading
import time
import zlib

import floor_firmware
import floor_raw_converter

from floor_store_contract import (  # noqa: F401  (the wire's names, re-exported: callers and tests read them here)
    COMMAND, OP, DEBUG_OPS, ARM_MAGIC, GATE_OPEN, GATE_LOCKED, P, R, FLAG_REPLACE, FLAG_DAMAGED, KIND_FULL, PAGE, STATES,
    BAD_PARAMS, BUSY, BAD_INDEX, NOT_MOUNTED, STORE_FULL, OUT_OF_STEP, CRC_MISMATCH, REFUSED, WRITE_FAILED, READBACK,
    OCCUPIED, LOCKED, ERROR_TEXT, IDLE_PENDING, IDLE_BLANK, IDLE_STATE_MASK, KIND_LITE, KIND_PEDAL, KINDS, LITE_PLEN, LITE_LAYOUT, LITE_VMAP, VARIANTS, kind_word,
    split_kind,
    # one amp, one number: floor_store_contract's last section
    AMP_OTHER, REGION_REQUEST_KEYS, PLACE_FILE_N, VERSION_PLACES, VERSION_ORDER, VERSION_SLOTS, SUMMARY_MAX, BARE_STATES,
    VREGION_NONE, VREGION_MOUNTED, VREGION_BLANK, SLOT_N, LIST_START_MAX)

# The wire is one table, floor_store_contract: the firmware side (hx-unbound-floor's 0x13) is built to the same one.

REQUEST_TIMEOUT = 5.0           # the firmware answers every 0x13 request within 5 s
LOCK_TIMEOUT = 2.0              # the write gate's lock, sent last: one short request (less than the session's JOIN_GRACE)
LINK_TIMEOUT = 5.0              # the stream's connect and the select-service handshake
UPLOAD_WORST = 6.0              # what one healthy upload needs (INFO, arm, BEGIN, ~51 PUTs, COMMIT, LIST pages), with its lock:
DELETE_WORST = 3.0              # a write that would not finish before the hard stop minus this is not started (the lock fits)
DRAIN_SECONDS = 0.5             # how long the stream is read empty before the channel (nam_inventory.scan_link's 0.5 s)
TIME_CAP = 30.0                 # a launch's whole store session (the queue stops after the capture in hand)
HARD_GRACE = 10.0               # past the cap even the capture in hand stops
PHASE_IDLE, PHASE_RUNNING, PHASE_DONE, PHASE_FAILED = 0, 1, 2, 3     # a split COMMIT's phase (INFO key 30)
COMMIT_POLL_LIMIT = 20000       # INFO polls for one split COMMIT; the time bound ends it first (SLOW_COMMIT: 1 sector a poll)
INFO_EXTRAS = ('sel', 'sel_staged', 'staged_len', 'flip_req', 'commit_mode', 'afb_state', 'afb_reason', 'cap',
               'template_ok', 'have', 'push_us', 'pushes', 'push_fails', 'repairs_refused', 'phase', 'written',
               'result', 'commit_idx', 'gen')

# What a capture's row says (nam_library shows it).
LOCKED_MESSAGE = 'The Floor would not open its capture store for writing: will retry next start'
BUSY_MESSAGE = 'The Floor is busy or not ready yet (just switched on, or HX Edit still has it): will try again at the next start'
FULL_MESSAGE = 'Floor store full'
MISMATCH_MESSAGE = 'Made for another firmware: will be re-sent'
FAILED_MESSAGE = 'Upload failed: nothing changed on the Floor; will retry next start'
FAILED_AFTER_COMMIT_MESSAGE = 'Upload failed: will retry next start'
TIME_CAP_MESSAGE = 'Floor store: out of time for this start; will try next start'
STALE_MESSAGE = 'The Floor holds something else at that number now: refreshed, will be sent again'
REMOVE_FAILED_MESSAGE = 'Could not remove it from the Floor: will retry next start'
REMOVE_REFUSED_MESSAGE = 'The Floor will not remove this damaged file: it needs a newer Floor firmware'
# A LIST that came back with fewer entries than its total, or with entries that have no id or name (HX Edit's own link
# may not carry the Floor's binary fields): never used to change anything, never taken to mean "not there".
NOT_MOUNTED_MESSAGE = ('The Floor could not read its capture store (not mounted): nothing was changed from its list; '
                       'will try again at the next start')
LIST_INCOMPLETE_MESSAGE = 'Live list incomplete: the Floor\'s list came back short or unreadable, nothing was changed from it'
STORED_LIST_UNREADABLE = 'stored, list unreadable through HX Edit'
UNREADABLE_MESSAGE = "The Floor's answer could not be read through HX Edit"
ZERO_CID = bytes(16)
NO_STORE_MESSAGE = 'This Floor firmware has no capture store'
NO_LITE_KIND_MESSAGE = 'This Floor firmware keeps NAM Lite captures in User IR slots, not in its store'
TOO_BIG_MESSAGE = 'Too big for a file of the Floor store'
NOT_THERE_MESSAGE = 'The Floor put it at another number than the one asked for'
OTHER_AMP_MESSAGE = 'Another amp is at that number on the Floor: nothing was sent'
NO_VERSIONS_MESSAGE = 'This Floor firmware keeps one version per number'
NOT_OURS_SLOT_MESSAGE = ('The Floor cannot read a version file at that number and will not take it off: '
                         'replace it by sending a version to that place')
UPDATE_MESSAGES = {'floor': 'Update your Floor firmware: its capture store is an older version; will retry next start',
                   'editor': 'Update HX Edit Unbound: this Floor has a newer capture store; will retry next start'}


@dataclass(frozen=True)
class StoreResult:
    """What a store call came to. status: ok, locked, busy, full, mismatch, failed, unsupported, time-cap, no-store,
    not-mounted (list: the Floor has not mounted its store, so its empty LIST says nothing), absent (delete of a capture
    that is not there: nothing to do)."""
    ok: bool
    status: str
    message: str = ''
    code: int = None                    # the Floor's error code behind a failure, when it gave one
    detail: str = ''                    # for the log: what went wrong, in the editor's words
    idx: int = None                     # the user number a capture is (now) stored at
    data: object = None                 # info: dict; list: [StoreEntry]; read: bytes; select: the selected number
    attempts: int = 0                   # upload: how many full attempts were made
    unconfirmed: bool = False           # upload: the COMMIT said it is stored, the LIST to confirm it was incomplete

    @property
    def locked(self):
        return self.status == 'locked'

    @property
    def keep_queued(self):
        """A failed upload stays in the queue for the next start."""
        return not self.ok and self.status != 'no-store'


@dataclass(frozen=True)
class StoreEntry:
    idx: int
    cid: bytes
    name: str = ''
    kind: int = KIND_FULL
    length: int = 0
    crc: int = None
    layout: int = None
    state: str = 'ok'                   # ok, damaged, foreign, needs-resend, needs-fix
    layers: int = None                  # a Lite / Pedal file's layer byte (0 / 16 / 14; key 5's second byte); None: a Full
    place: int = 0                      # 0 file n; 1..5 a version slot (VERSION_PLACES): a version Floor's LIST
    amp: int = 0                        # the amp id of a version file (0: file n, or a slot LIST gives without its header)

    @property
    def variant(self):
        """The version this file is ('full', 'original', 'light16', 'light14', 'pedal'), or None."""
        for name, (kind, layers) in VARIANTS.items():
            if kind == self.kind and (layers or 0) == (self.layers or 0):
                return name
        return None


class TransportError(Exception):
    """The Floor refused a request (code = its error number) or did not answer (code None)."""

    def __init__(self, code=None, text=''):
        super().__init__(text or (f'error {code}' if code is not None else 'no answer'))
        self.code = code


class UnreadableAnswer(TransportError):
    """The Floor answered but its answer could not be read (through HX Edit: its encoder could not write it back, or
    what came back is not msgpack). Not a lost link: StoreClient reads it as an incomplete LIST, or an unreadable
    answer to any other request."""


class _Fail(Exception):
    """One step of an attempt went wrong. kind: error (the Floor's code), silent (no answer), empty (status 0 with
    nothing in it), mismatch, time, bad (the reply made no sense), incomplete (a LIST short of its total, or with
    entries that have no id or name), unmounted (INFO says the store is not mounted, and not blank)."""

    def __init__(self, kind, code=None, text='', committing=False):
        super().__init__(text or kind)
        self.kind, self.code, self.committing = kind, code, committing


# --- The transport seam ---------------------------------------------------------------------------------------------

_ERROR_CODE = re.compile(r'error (-?\d+)')


class PrelaunchTransport:
    """transport.request(cmd, params) -> the reply's result, over the Floor's librarian service (svc 2), on the link
    opened the way floor_firmware.ask_floor opens it: before HX Edit takes the USB editor interface. Opened at the
    first request (a firmware without a store never touches USB) and closed by close() or the end of a `with`. Raises
    TransportError. A link that stopped answering is not used again (a late reply would be taken for the next one's)."""

    def __init__(self, firmware_tools, *, find=None, opener=None, timeout=REQUEST_TIMEOUT, link_timeout=LINK_TIMEOUT,
                 drain=DRAIN_SECONDS):
        self.firmware_tools, self.find, self.opener = firmware_tools, find, opener
        self.timeout, self.link_timeout, self.drain = timeout, link_timeout, drain
        self._stack = self._channel = self._hx_error = self._pending = None
        self._broken = None
        self._was_open = self._reopened = False
        self._cancelled = threading.Event()

    def cancel(self):
        """Stop at once: no further request is sent (one in flight ends by its own timeout). The thread that owns the
        link closes it (close() in its own `finally`); nothing here touches the link, so a read that is blocked in
        another thread is never torn from under it."""
        self._cancelled.set()

    @property
    def cancelled(self):
        return self._cancelled.is_set()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _open(self):
        import nam_inventory
        find = self.find or nam_inventory.device_path
        opener = self.opener or nam_inventory.open_link
        path = find()
        if not path:
            raise TransportError(None, 'no Floor connected')
        import sys
        sys.path.insert(0, str(self.firmware_tools))
        try:
            import hx_ctl
        finally:
            sys.path.pop(0)
        self._hx_error, self._pending = hx_ctl.HxError, getattr(hx_ctl, 'PENDING', None)
        stack = ExitStack()
        try:
            link = stack.enter_context(opener(path))
            # what an earlier session left on the stream (as nam_inventory.scan_link does before its channel)
            deadline = time.monotonic() + self.drain
            while time.monotonic() < deadline and not self._cancelled.is_set() and link.read(50):
                pass
            self._channel = hx_ctl.Channel(link, timeout=self.link_timeout, **hx_ctl.LIBRARIAN)
        except BaseException:
            stack.close()
            raise
        self._stack = stack
        self._was_open = True

    def request(self, cmd, params, timeout=None):
        if self._cancelled.is_set():
            raise TransportError(None, 'cancelled')
        return self._request(cmd, params, timeout)

    def final(self, cmd, params, timeout=LOCK_TIMEOUT):
        """The one request a session owes the Floor at its end (the write gate's lock): sent although cancel() was
        called (the worker that holds the link still closes it itself). On a link that broke it opens a fresh stream, once;
        never on a link that was never opened (nothing to lock) or after the one fresh stream failed too."""
        if self._channel is None:
            if not (self._was_open and self._broken and not self._reopened):
                raise TransportError(None, 'no link to send it on')
            # the link broke on a timeout (the arm's reply may be the one lost): one fresh stream for the lock, which has
            # no late reply to mix up; it is closed with the others by the owner's close()
            self._reopened, self._broken = True, None
        return self._request(cmd, params, timeout)

    def _request(self, cmd, params, timeout):
        if self._broken:
            raise TransportError(None, f'link lost: {self._broken}')
        try:
            if self._channel is None:
                self._open()
            result = self._channel.request(cmd, params, timeout=timeout or self.timeout)
        except TransportError:
            raise
        except Exception as error:
            if self._hx_error is not None and isinstance(error, self._hx_error):     # refused: status 255, error N
                found = _ERROR_CODE.search(str(error))
                raise TransportError(int(found.group(1)) if found else None, str(error)) from None
            self._broken = str(error) or type(error).__name__
            self.close()
            raise TransportError(None, self._broken) from None
        if result is not None and result is self._pending:
            self._broken = 'request left pending'
            self.close()
            raise TransportError(None, 'request left pending')
        return result

    def close(self):
        channel, stack, self._channel, self._stack = self._channel, self._stack, None, None
        try:
            if channel is not None:
                channel.close()
        except Exception:
            pass
        try:
            if stack is not None:
                stack.close()
        except Exception:
            pass


# --- Reading replies ------------------------------------------------------------------------------------------------

def _empty(value):
    return value is None or (isinstance(value, (dict, list, tuple, bytes, bytearray, str)) and len(value) == 0)


def _text(value):
    return value.decode('utf-8', 'replace') if isinstance(value, (bytes, bytearray)) else value


def _get(result, name, default=None):
    """A field of a result map: by its number, else by its name (as text or bytes)."""
    if not isinstance(result, dict):
        return default
    for key in (R[name], name, name.encode('ascii')):
        if key in result:
            return result[key]
    return default


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _flag(value):
    """The 0/1 of a result field (a number or a boolean); None when the Floor did not say."""
    if isinstance(value, bool):
        return int(value)
    return value if isinstance(value, int) else None


class Listing(list):
    """A LIST ([StoreEntry]); total: the count the Floor gave for it (None when it gave none); missing: how many of that
    count did not come (StoreClient._paged). Only a LIST that came back whole (missing 0) is used to change anything
    (StoreClient._list_all): nam_library.reconcile_floor_list checks the count again."""
    total = None
    missing = 0


def mount_state(info):
    """What INFO's data says of the store's mount: 'mounted'; 'blank' (a range that was never formatted: nothing is
    stored, and the first write formats it); 'pending' (the Floor has not looked at its card yet); 'unmounted' (a card it
    could not read, a store of another format, or an INFO that does not say)."""
    if _int(info.get('mounted')):
        return 'mounted'
    idle = _int(info.get('idle_st'))
    if info.get('mounted') != 0 or idle is None:
        return 'unmounted'
    return {IDLE_BLANK: 'blank', IDLE_PENDING: 'pending'}.get(idle & IDLE_STATE_MASK, 'unmounted')


def _entry(item):
    """A LIST entry, or None when it has no number, no 16-byte id or no name (an empty name is a name: a damaged
    file's)."""
    if not isinstance(item, dict):
        return None
    idx, cid = _int(_get(item, 'idx')), _get(item, 'cid')
    if idx is None or not isinstance(cid, (bytes, bytearray)) or len(cid) != 16:
        return None
    if not isinstance(_get(item, 'name'), (bytes, bytearray, str)):
        return None
    state = _get(item, 'state', 0)
    state = STATES.get(state, 'unknown') if isinstance(state, int) else _text(state)
    kind, layers = split_kind(_int(_get(item, 'kind')) or KIND_FULL)
    return StoreEntry(idx=idx, cid=bytes(cid), name=_text(_get(item, 'name', '')) or '',
                      kind=kind or KIND_FULL, length=_int(_get(item, 'length')) or 0,
                      crc=_int(_get(item, 'crc')), layout=floor_firmware.store_id(_get(item, 'layout')), state=state,
                      layers=layers)


DAMAGED_ONLY = 'Only a damaged file can be taken off without its id: read the Floor again.'


def _bare_slot(item):
    """A version slot the Floor lists without its header: damaged or not ours (BARE_STATES), idx, place and state only
    (its kind is its place's; no store id, amp id 0). Any other entry without its fields: None."""
    if not isinstance(item, dict):
        return None
    idx, place, state = _int(_get(item, 'idx')), _int(_get(item, 'place')), _get(item, 'state')
    variant = next((v for v, k in VERSION_PLACES.items() if k == place), None)
    if idx is None or variant is None or state not in BARE_STATES or isinstance(state, bool):
        return None
    if any(_get(item, name) is not None for name in ('cid', 'amp', 'kind', 'name')):
        return None                                     # (a header partly read: read whole, or not at all)
    kind, layers = VARIANTS[variant]
    return StoreEntry(idx=idx, cid=None, name='', kind=kind, state=STATES[state], layers=layers, place=place, amp=0)


def _version_entry(item):
    """A LIST entry of a version Floor (places=1): _entry with its place (0 file n, 1..5) and amp id, or None. A version
    slot that is damaged or not ours, and only that, comes without them (_bare_slot)."""
    entry = _entry(item)
    if entry is None:
        return _bare_slot(item)
    place, amp = _int(_get(item, 'place')), _int(_get(item, 'amp'))
    place, amp = (0 if place is None else place), (0 if amp is None else amp)
    if place not in (PLACE_FILE_N, *VERSION_PLACES.values()) or not 0 <= amp < 1 << 32 or bool(place) != bool(amp):
        return None
    if place and VERSION_PLACES.get(StoreEntry(0, b'', kind=entry.kind, layers=entry.layers).variant) != place:
        return None                                     # (a slot holding a kind that is not its version's)
    return replace(entry, place=place, amp=amp)


class Summary(dict):
    """SUMMARY's data: {number: (mask, amp id)}, and bad: {number: mask of its damaged or not-ours version slots}."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.bad = {}


def _short_words(entries):
    """What a short Listing lacks, in words."""
    words = f'{len(entries)} of the {entries.total} entries the Floor reported came, {entries.missing} missing'
    if entries.total > LIST_START_MAX:
        words += f' (the Floor\'s LIST does not page past position {LIST_START_MAX})'
    return words


def _whole(entries):
    """A Listing that must be whole: _Fail('incomplete') naming what is missing when it is short."""
    if entries.missing:
        raise _Fail('incomplete', text=f'LIST: {_short_words(entries)}')
    return entries


def _cid_bytes(value):
    if isinstance(value, (bytes, bytearray)) and len(value) == 16:
        return bytes(value)
    if isinstance(value, str) and re.fullmatch(r'[0-9a-fA-F]{32}', value):
        return bytes.fromhex(value)
    return None


def _failure_result(fail, *, after_commit, attempts):
    """The row for a failed attempt."""
    return replace(_row_for(fail, after_commit, attempts), detail=str(fail))


def _row_for(fail, after_commit, attempts):
    if fail.kind == 'time':
        return StoreResult(False, 'time-cap', TIME_CAP_MESSAGE, attempts=attempts)
    if fail.kind == 'mismatch':
        return StoreResult(False, 'mismatch', MISMATCH_MESSAGE, attempts=attempts)
    if fail.kind == 'arm' or (fail.kind == 'error' and fail.code == LOCKED):
        return StoreResult(False, 'locked', LOCKED_MESSAGE, code=fail.code, attempts=attempts)
    if fail.kind == 'silent' or (fail.kind == 'error' and fail.code == BUSY):
        return StoreResult(False, 'busy', BUSY_MESSAGE, code=fail.code, attempts=attempts)
    if fail.kind == 'error' and fail.code == STORE_FULL:
        return StoreResult(False, 'full', FULL_MESSAGE, code=STORE_FULL, attempts=attempts)
    if fail.kind == 'error' and fail.code == AMP_OTHER:
        return StoreResult(False, 'other-amp', OTHER_AMP_MESSAGE, code=AMP_OTHER, attempts=attempts)
    if fail.kind == 'incomplete':
        return StoreResult(False, 'list-incomplete', LIST_INCOMPLETE_MESSAGE, attempts=attempts)
    if fail.kind == 'unmounted':
        return StoreResult(False, 'not-mounted', NOT_MOUNTED_MESSAGE, attempts=attempts)
    if fail.kind == 'unreadable':
        return StoreResult(False, 'unreadable', UNREADABLE_MESSAGE, attempts=attempts)
    return StoreResult(False, 'failed', FAILED_AFTER_COMMIT_MESSAGE if after_commit else FAILED_MESSAGE,
                       code=fail.code, attempts=attempts)


@dataclass
class _Capture:
    raw: bytes
    crc: int
    cid: bytes
    name: bytes
    layout: int
    vmap: int
    kind: int = KIND_FULL
    layers: int = None                  # the Lite kind's layer byte (VARIANTS); None for the Full
    amp: int = None                     # a version of an amp: its amp id (the file goes to the version region)
    place: int = None                   # ... and the slot the Floor puts it in (VERSION_PLACES)
    at: int = None                      # ... at this number


_UNREADABLE = object()                  # (StoreClient._look_for: the LIST came back incomplete)


# --- The client -----------------------------------------------------------------------------------------------------

class StoreClient:
    """One launch's session with the Floor's capture store. store: floor_firmware.FloorStore from the 0x4f answer
    (None: the firmware has none, so every call answers `no-store` and nothing is sent). time_cap: seconds for the
    whole session; an upload that has not started by then does not (callers stop their queue after the capture in
    hand), a capture in hand stops HARD_GRACE seconds later."""

    def __init__(self, transport, store=None, *, time_cap=TIME_CAP, clock=time.monotonic, token=None,
                 hard_grace=HARD_GRACE, dev=False):
        self.transport, self.store = transport, store
        self.time_cap, self._clock, self._token = time_cap, clock, token or (lambda: secrets.randbits(32) or 1)
        self.hard_grace = hard_grace
        # dev: the developer tool's client. The Floor's refusals are shown, not remembered (a locked store is asked
        # again, so its own -68 can be seen), there is one attempt with no retry, and a failed upload leaves the
        # Floor's RAM staging as it is (no ABORT), so SELECT_STAGED can still use it. Never set by the launcher.
        self.dev = dev
        self._started = clock()
        self.locked = False                 # the Floor refused to open its write gate, or a write twice: nothing more is written
        self.requests = 0
        self.arms = 0                       # write gates opened this launch (one per write)
        self.lock_unconfirmed = 0           # locks whose reply did not show the gate locked (the firmware's own lock follows)

    # -- plumbing

    def _expired(self, grace=0.0):
        return self.time_cap is not None and self._clock() - self._started >= self.time_cap + grace

    def _region_keys_ok(self, params):
        """Keys 15 / 16 / 17 go only to a Floor whose 0x4f says versions 1: the v0.10.0 firmware ignores request keys 16
        and up, so a DELETE with a place would delete file n there."""
        return getattr(self.store, 'amps', False) or not any(key in params for key in REGION_REQUEST_KEYS)

    def _send(self, op, params=None, *, committing=False, final=False):
        """One request; returns the result. _Fail on a refusal, no answer or an empty result. final: the session's last
        word (the write gate's lock): not stopped by the time cap, sent although the transport was cancelled (when it has
        a `final`), and short."""
        if not final and self._expired(self.hard_grace):
            raise _Fail('time', committing=committing)
        body = {P['op']: OP[op], **(params or {})}
        if not self._region_keys_ok(body):
            raise _Fail('bad', text=NO_VERSIONS_MESSAGE, committing=committing)
        self.requests += 1
        try:
            if final:
                send = getattr(self.transport, 'final', None)
                result = send(COMMAND, body) if send is not None else self.transport.request(COMMAND, body)
            else:
                result = self.transport.request(COMMAND, body)
        except UnreadableAnswer as error:
            raise _Fail('incomplete' if op == 'LIST' else 'unreadable', text=str(error), committing=committing) from None
        except TransportError as error:
            if error.code is None:
                raise _Fail('silent', text=str(error), committing=committing) from None
            raise _Fail('error', code=error.code, text=str(error), committing=committing) from None
        if _empty(result):
            raise _Fail('empty', text=f'{op}: status 0 with an empty result', committing=committing)
        return result

    def _guard(self, work, *args, writes=False):
        """Run one public call: nothing raises, no store means nothing sent, a locked store takes no more writes."""
        try:
            if self.store is None:
                return StoreResult(False, 'no-store', NO_STORE_MESSAGE)
            if writes and self.locked:
                return StoreResult(False, 'locked', LOCKED_MESSAGE, code=LOCKED)
            return work(*args)
        except _Fail as fail:
            return self._failed(fail)
        except Exception as error:                       # a library call: any failure is a result, never a failed launch
            return StoreResult(False, 'failed', FAILED_MESSAGE, detail=f'{type(error).__name__}: {error}')

    def _failed(self, fail, attempts=0):
        result = _failure_result(fail, after_commit=fail.committing, attempts=attempts)
        self.locked = self.locked or (result.locked and not self.dev)
        return result

    # -- the write gate

    def _arm(self):
        """Open the Floor's write gate (ARM_WRITES). _Fail('arm') when the Floor refuses (a busy Floor is _Fail error
        BUSY) or its reply does not show the gate open."""
        self.arms += 1
        try:
            result = self._send('ARM_WRITES', {P['magic']: ARM_MAGIC, P['flag']: GATE_OPEN})
        except _Fail as fail:
            if fail.kind == 'error' and fail.code != BUSY:
                raise _Fail('arm', fail.code, f'ARM_WRITES refused: {fail}') from None
            raise
        if _flag(_get(result, 'armed')) != GATE_OPEN:
            raise _Fail('arm', LOCKED, 'ARM_WRITES: the reply does not show the gate open')

    def _lock(self):
        """Lock the gate again: one short request, past the time cap and a cancelled transport, never raising. Whether
        the reply showed it locked (the firmware also locks it itself, so a lost reply is not an emergency)."""
        try:
            result = self._send('ARM_WRITES', {P['magic']: ARM_MAGIC, P['flag']: GATE_LOCKED}, final=True)
            confirmed = _flag(_get(result, 'armed')) == GATE_LOCKED
        except Exception:
            confirmed = False
        if not confirmed:
            self.lock_unconfirmed += 1
        return confirmed

    @contextmanager
    def _writing(self):
        """One write (an upload, a delete): the gate is opened before it and locked after it in a `finally`, even when the
        arm itself was refused or its reply was lost (it may have taken effect). The developer tool's client (dev) arms
        by hand and is not bracketed."""
        if self.dev:
            yield
            return
        try:
            self._arm()
            yield
        finally:
            self._lock()

    def _check_index(self, idx, *, builtin=False):
        return (isinstance(idx, int) and not isinstance(idx, bool)
                and ((idx == 0 and builtin) or self.store.lo <= idx <= self.store.hi))

    # -- reading

    def info(self):
        """The store's run-time state. data: {fmt, n, file_max, put_max, layout, vmap, mounted, free, staging,
        uptime_ok, armed}; armed is the write gate as the Floor says it (0 locked: normal between writes)."""
        return self._guard(self._info)

    def _info(self):
        result = self._send('INFO')
        if not isinstance(result, dict):
            raise _Fail('bad', text='INFO: not a map')
        data = {name: _get(result, name) for name in ('fmt', 'n', 'file_max', 'put_max', 'mounted', 'free', 'staging',
                                                      'uptime_ok', 'armed')}
        data['layout'], data['vmap'] = (floor_firmware.store_id(_get(result, k)) for k in ('layout', 'vmap'))
        data.update({name: _get(result, name) for name in INFO_EXTRAS})
        for name in ('uptime_ok', 'armed'):
            data[name] = _flag(data[name])
        data['idle_st'] = _int(_get(result, 'idle_st'))
        data['store'] = mount_state(data)
        if getattr(self.store, 'amps', False):          # the version region's own mount (VREGION_*) and room
            data['vmounted'], data['vfree'] = _int(_get(result, 'vmounted')), _int(_get(result, 'vfree'))
            data['region'] = {VREGION_MOUNTED: 'mounted', VREGION_BLANK: 'blank'}.get(data['vmounted'], 'unmounted')
        return StoreResult(True, 'ok', data=data)

    def list(self):
        """Every stored capture: data = [StoreEntry] in the Floor's order (see _list_all: an empty LIST is checked)."""
        return self._guard(lambda: StoreResult(True, 'ok', data=self._list_all()))

    def _list_all(self):
        """The whole LIST, as every reader here takes it. An unmounted store answers LIST with no entries, so an empty LIST
        is checked with INFO: a mounted store is listed again (its mount may be INFO's own, made after the LIST); a blank
        one (never formatted) is empty; one the Floor has not looked at yet is busy (_Fail error BUSY); anything else is
        _Fail('unmounted') (status not-mounted), never "nothing on the Floor"."""
        entries = self._list_raw()
        if not entries:
            state = self._info().data['store']
            if state == 'mounted':
                entries = self._list_raw()
            elif state == 'pending':
                raise _Fail('error', BUSY, 'the store is not read yet (mounted 0, pending)')
            elif state != 'blank':
                raise _Fail('unmounted', text='LIST: empty, and INFO says the store is not mounted')
        return entries

    def _list_raw(self):
        """The whole LIST (a Listing), or _Fail('incomplete') when an entry has no id or name or fewer entries came
        than the Floor's total: a short list is never read as "these are all"."""
        return _whole(self._paged({}, _entry, self.store.n // PAGE + 2))

    def _paged(self, params, read, pages):
        """A LIST from position 0, PAGE entries a request (params: its other keys), read(item) -> StoreEntry or None.
        Ends at a page shorter than PAGE, at the Floor's total, or at a page that brings no entry not already held: the
        Floor clamps LIST's start to LIST_START_MAX (128), so past it every page is the one at 128 again, never anything
        new. Returns a Listing whose `missing` says how many of the Floor's total did not come (0: whole); an entry read()
        refuses is _Fail('incomplete'), more than `pages` requests _Fail('bad')."""
        entries, start, said = Listing(), 0, None
        for _ in range(pages):
            result = self._send('LIST', {P['start']: start, P['count']: PAGE, **params})
            items = result if isinstance(result, list) else _get(result, 'entries')
            if not isinstance(items, list):
                raise _Fail('bad', text='LIST: no entries')
            page = [read(item) for item in items]
            if any(e is None for e in page):
                raise _Fail('incomplete', text=f'LIST: {sum(e is None for e in page)} of {len(page)} entries without id or name')
            total = _int(_get(result, 'total'))
            if total is not None:
                said = total
            new = [e for e in page if e not in entries]
            entries += new
            start += len(items)
            if len(items) < PAGE or not new or (said is not None and start >= said):
                entries.total = said
                entries.missing = max(0, said - len(entries)) if said is not None else 0
                if said is not None and len(entries) > said:
                    raise _Fail('incomplete', text=f'LIST: {len(entries)} entries, more than the {said} the Floor reported')
                return entries
        raise _Fail('bad', text='LIST: does not end')

    # -- writing

    def upload(self, raw, meta, replace_idx=None, *, stage_only=False, at=None):
        """Store a capture: raw = the converter's bytes, meta = {layout, vmap, crc32, cid, name}. replace_idx: the number
        it already has on the Floor (re-send after a value-map change). On success result.idx is its number.
        Dev only: stage_only = BEGIN and the PUTs only, the capture stays in the Floor's RAM staging (no COMMIT); at = the
        number asked for at BEGIN (any number, so the Floor's own refusal of a wrong one can be seen)."""
        return self._guard(self._upload, raw, meta, replace_idx, stage_only, at, writes=True)

    def upload_queue(self, items):
        """upload() for each (raw, meta, replace_idx) in turn; the time cap or a locked store stop the rest (they come
        back as the same kind of result, nothing sent). One StoreResult per item."""
        results = []
        for raw, meta, replace_idx in items:
            results.append(self.upload(raw, meta, replace_idx))
        return results

    def _capture(self, raw, meta):
        """The capture to send, or a StoreResult that says why not (nothing is sent for it)."""
        if not isinstance(raw, (bytes, bytearray)) or not raw or not isinstance(meta, dict):
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        kind = meta.get('kind', KIND_FULL)
        if kind != KIND_FULL:
            return self._lite_capture(raw, meta, kind)
        cid, layout, vmap = _cid_bytes(meta.get('cid')), floor_firmware.store_id(meta.get('layout')), \
            floor_firmware.store_id(meta.get('vmap'))
        if cid is None or layout is None or vmap is None:
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        if layout != self.store.layout or vmap != self.store.vmap:
            return StoreResult(False, 'mismatch', MISMATCH_MESSAGE)
        crc = zlib.crc32(raw) & 0xFFFFFFFF
        if meta.get('crc32') is not None and floor_firmware.store_id(meta['crc32']) != crc:
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        name = str(meta.get('name') or '').encode('utf-8', 'replace')[:63].decode('utf-8', 'ignore').encode('utf-8')   # whole letters
        return _Capture(bytes(raw), crc, cid, name, layout, vmap)

    def _lite_capture(self, raw, meta, kind):
        """_capture for a Lite or Pedal store file (floor_lite_store.store_file): exactly LITE_PLEN bytes, its kind one
        the Floor's store takes (FloorStore.kinds), a layer byte of its kind; no table ids (they name the Full's table)."""
        if kind not in KINDS or isinstance(kind, bool):
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        if kind not in getattr(self.store, 'kinds', (KIND_FULL,)):
            return StoreResult(False, 'unsupported', NO_LITE_KIND_MESSAGE)
        layers = meta.get('layers')
        allowed = {VARIANTS[v][1] for v in VARIANTS if VARIANTS[v][0] == kind}
        cid = _cid_bytes(meta.get('cid'))
        if len(raw) != LITE_PLEN or cid is None or layers not in allowed:
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        crc = zlib.crc32(raw) & 0xFFFFFFFF
        if meta.get('crc32') is not None and floor_firmware.store_id(meta['crc32']) != crc:
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        name = str(meta.get('name') or '').encode('utf-8', 'replace')[:63].decode('utf-8', 'ignore').encode('utf-8')
        return _Capture(bytes(raw), crc, cid, name, LITE_LAYOUT, LITE_VMAP, kind, layers)

    def _upload(self, raw, meta, replace_idx, stage_only=False, at=None):
        capture = self._capture(raw, meta)
        if isinstance(capture, StoreResult):
            return capture
        return self._upload_prepared(capture, replace_idx, at, stage_only)

    def _upload_prepared(self, capture, replace_idx, at, stage_only=False):
        if replace_idx is not None and not self.dev and not self._check_index(replace_idx):
            return StoreResult(False, 'failed', 'Not a number the Floor store has')
        if capture.amp is not None and (at is None or not self._check_index(at) or not getattr(self.store, 'amps', False)):
            return StoreResult(False, 'failed', 'Not a number the Floor store has')     # (a version goes to its number only)
        if at is not None and not self.dev and (not getattr(self.store, 'lite', False) or not self._check_index(at)):
            # a number asked for at BEGIN: the developer tool's, and (release) a store with the Lite kinds (the migration
            # keeps each capture's number: IR slot N -> store number N)
            return StoreResult(False, 'failed', 'Not a number the Floor store has')
        if self._expired(self.hard_grace - UPLOAD_WORST):        # not started when it could not finish (with its lock)
            return StoreResult(False, 'time-cap', TIME_CAP_MESSAGE)
        info = self._info()
        file_max = _int(info.data.get('file_max'))
        if file_max and len(capture.raw) > file_max:
            return StoreResult(False, 'failed', TOO_BIG_MESSAGE)
        if info.data['uptime_ok'] == 0:
            return _failure_result(_Fail('error', BUSY), after_commit=False, attempts=0)
        if info.data['store'] == 'pending':                     # (blank: the armed mount formats it at the BEGIN)
            return _failure_result(_Fail('error', BUSY), after_commit=False, attempts=0)
        if info.data['store'] not in ('mounted', 'blank'):
            return _failure_result(_Fail('unmounted'), after_commit=False, attempts=0)
        if capture.amp is not None and info.data.get('vmounted') == 0:
            return _failure_result(_Fail('unmounted'), after_commit=False, attempts=0)
        if info.data['phase'] == PHASE_RUNNING:                  # a split COMMIT of an earlier session is still writing
            self._settle(info.data.get('commit_idx'))
        with self._writing():                                    # the gate: open now, locked again when this is over
            if replace_idx is not None and not self.dev and not self._holds(capture, replace_idx):
                return StoreResult(False, 'stale', STALE_MESSAGE)
            return self._attempts(capture, replace_idx, stage_only, at)

    def _holds(self, capture, idx):
        """Is what the Floor holds at this number the capture (or a damaged file it may replace)? The catalog's number comes
        from an earlier LIST and goes stale when anything else changed the store; the firmware replaces whatever is there, so
        this is read here, after the gate's rescan, before anything is sent."""
        if capture.amp is not None:                     # a version: its own slot at that number, of this amp
            at = next((e for e in self._list_at(idx) if e.place == capture.place), None)
            # (or a slot listed without its header, damaged or not ours: REPLACE writes over it)
            return at is not None and (at.amp == capture.amp or (at.state in ('damaged', 'foreign') and not at.amp))
        at = next((e for e in self._list_all() if e.idx == idx), None)
        return at is not None and ((at.cid == capture.cid and at.kind == capture.kind)
                                   or at.state in ('damaged', 'needs-fix'))

    def _attempts(self, capture, replace_idx, stage_only, at):
        last, made, committed, rearm = None, 0, False, not self.dev      # rearm: one more go if the firmware locks first
        for attempt in (1,) if self.dev else (1, 2):
            if attempt == 2 and self._expired():
                break
            made = attempt
            if attempt == 2:                          # the firmware locks the gate after a COMMIT, done or not
                try:
                    self._arm()
                except _Fail as again:
                    last, self.locked = again, self.locked or again.kind == 'arm'
                    break
            token = self._token()
            try:
                return self._attempt(capture, replace_idx, token, attempt, stage_only, at)
            except _Fail as fail:
                last, committed = fail, committed or fail.committing
                if self.dev:                      # one attempt; the staging stays for SELECT_STAGED / a look
                    break
                if fail.kind == 'error' and fail.code == AMP_OTHER:
                    self._abort(token)                # (another amp at the number: a refusal, never tried again)
                    break
                if fail.kind == 'error' and fail.code == LOCKED:
                    if rearm:                         # the firmware locked the gate in the middle (a timeout): once more
                        rearm = False                 # (the next attempt opens it again before its BEGIN)
                    else:
                        self.locked = True
                recovered, link_alive = None, True
                if fail.kind != 'time':
                    link_alive = self._abort(token)
                    if not self.locked and (fail.committing or (fail.kind == 'error' and fail.code == OCCUPIED)):
                        recovered = self._look_for(capture, attempt)
                if isinstance(recovered, StoreResult):
                    return recovered
                if recovered is _UNREADABLE:          # where it is cannot be known: no second try (it may be stored)
                    last, committed = _Fail('incomplete', text='LIST unreadable after a failed attempt',
                                            committing=committed), committed
                    break
                if isinstance(recovered, int):
                    if at is not None and recovered != at and not self.dev:
                        # stored at another number than the one asked for: never moved there by a REPLACE
                        return StoreResult(False, 'elsewhere', NOT_THERE_MESSAGE, idx=recovered, attempts=made)
                    replace_idx = recovered
                if fail.kind in ('time', 'mismatch', 'incomplete') or self.locked or (fail.kind in ('silent', 'bad') and not link_alive):
                    break
        return _failure_result(last, after_commit=committed, attempts=made)

    def _abort(self, token):
        """Drop the Floor's RAM staging (best effort). Whether the link still answered."""
        try:
            self._send('ABORT', {P['token']: token})
            return True
        except _Fail as fail:
            return fail.kind not in ('silent', 'time')

    def _look_for(self, capture, attempt):
        """After an error at or after COMMIT, or a number already taken: is the capture on the Floor? A StoreResult when
        it is there and good; its number when it is there but needs re-sending (the next attempt replaces it); _UNREADABLE
        when the LIST came back incomplete (no second attempt then); else None."""
        try:
            entries = self._list_at(capture.at) if capture.amp is not None else self._list_all()
        except _Fail as fail:
            return _UNREADABLE if fail.kind in ('incomplete', 'unmounted') else None
        for entry in entries:
            if capture.amp is not None and (entry.place != capture.place or entry.amp != capture.amp):
                continue
            if entry.cid == capture.cid and entry.kind == capture.kind:
                layout_ok = capture.kind != KIND_FULL or entry.layout in (None, capture.layout)
                if entry.state == 'ok' and entry.crc in (None, capture.crc) and layout_ok:
                    return StoreResult(True, 'ok', f'Model {entry.idx}', idx=entry.idx, attempts=attempt)
                return entry.idx
        return None

    def _attempt(self, capture, replace_idx, token, attempt, stage_only=False, at=None):
        put_max = self.store.put_max
        begin = {P['token']: token, P['kind']: capture.kind, P['total']: len(capture.raw), P['crc']: capture.crc,
                 P['name']: capture.name, P['cid']: capture.cid, P['layout']: capture.layout, P['vmap']: capture.vmap,
                 P['idx']: replace_idx if replace_idx is not None else (-1 if at is None else at)}
        if capture.kind != KIND_FULL:                   # (the Full's BEGIN is exactly as it always was)
            begin = {k: v for k, v in begin.items() if v is not None}
            begin[P['kind']] = kind_word(capture.kind, capture.layers)      # (the layer byte in key 5's second byte)
        if capture.amp is not None:                     # a version of an amp: the version region at `at`
            begin[P['amp']] = capture.amp
        if replace_idx is not None:
            begin[P['flag']] = FLAG_REPLACE
        result = self._send('BEGIN', begin)
        idx = _int(_get(result, 'idx'))
        said = _int(_get(result, 'put_max'))
        if idx is None or (replace_idx is not None and idx != replace_idx) or not self._check_index(idx):
            raise _Fail('bad', text='BEGIN: no usable number')
        if at is not None and replace_idx is None and idx != at and not self.dev:
            raise _Fail('bad', text='BEGIN: not the number asked for')
        if said is not None and 1 <= said < put_max:
            put_max = said
        for offset in range(0, len(capture.raw), put_max):
            chunk = capture.raw[offset:offset + put_max]
            reply = self._send('PUT', {P['token']: token, P['offset']: offset, P['data']: chunk})
            if _int(_get(reply, 'next_offset')) != offset + len(chunk):
                raise _Fail('error', OUT_OF_STEP, 'PUT: the Floor is not at the offset sent')
        if stage_only:
            return StoreResult(True, 'staged', 'In the Floor\'s RAM staging (not stored)', idx=idx, attempts=attempt)
        commit = {P['token']: token}
        if replace_idx is not None:
            commit[P['flag']] = FLAG_REPLACE
        reply = self._send('COMMIT', commit, committing=True)
        if _int(_get(reply, 'phase')) == PHASE_RUNNING:      # split COMMIT: the Floor writes a step per INFO
            reply = self._settle(idx)
        stored_idx, stored_crc = _int(_get(reply, 'idx')), _int(_get(reply, 'crc'))
        if (stored_idx is not None and stored_idx != idx) or (stored_crc is not None and stored_crc != capture.crc):
            raise _Fail('bad', text='COMMIT: not the capture sent', committing=True)
        try:
            entries = self._list_at(idx) if capture.amp is not None else self._list_all()
        except _Fail as fail:
            if fail.kind == 'incomplete' and (stored_idx == idx or stored_crc == capture.crc):
                # the COMMIT's own reply says it is stored there: so it is, though the LIST could not show it
                return StoreResult(True, 'ok', f'Model {idx}', idx=idx, attempts=attempt, unconfirmed=True,
                                   detail=f'{STORED_LIST_UNREADABLE}: {fail}')
            raise _Fail(fail.kind, fail.code, str(fail), committing=True) from None
        for entry in entries:
            if capture.amp is not None and (entry.place != capture.place or entry.amp != capture.amp):
                continue
            if (entry.idx == idx and entry.cid == capture.cid and entry.kind == capture.kind and entry.state == 'ok'
                    and entry.crc in (None, capture.crc)):
                return StoreResult(True, 'ok', f'Model {idx}', idx=idx, attempts=attempt)
        raise _Fail('bad', text='LIST does not show the capture', committing=True)

    def _settle(self, idx):
        """A split COMMIT is running: poll INFO (each poll lets the Floor write one more step) until its phase says done
        or failed. Returns what the finished COMMIT stands for: {idx}. _Fail on a failed write (key 32's code), no
        answer, or time: the bound is the clock, COMMIT_POLL_LIMIT only a backstop for a clock that never moves."""
        for _ in range(COMMIT_POLL_LIMIT):
            result = self._send('INFO', committing=True)
            phase = _int(_get(result, 'phase'))
            if phase == PHASE_FAILED:
                code = _int(_get(result, 'result'))
                raise _Fail('error', code if code is not None and code < 0 else WRITE_FAILED,
                            f'COMMIT: the Floor reports its write failed ({code})', committing=True)
            if phase != PHASE_RUNNING:                     # done (2), or idle: nothing running any more
                done = _int(_get(result, 'commit_idx'))
                return {R['idx']: done if done else idx}
        raise _Fail('time', text='COMMIT: still running after the poll limit', committing=True)

    # -- one amp, one number: the version region (only on a Floor whose 0x4f says it has one: store.amps)

    def _amps_guard(self, work, *args, writes=False):
        if self.store is not None and not getattr(self.store, 'amps', False):
            return StoreResult(False, 'no-versions', NO_VERSIONS_MESSAGE)      # (nothing of the region is ever sent)
        return self._guard(self._region, work, *args, writes=writes)

    def _region(self, work, *args):
        """A region operation: the region's NOT_MOUNTED (a version COMMIT or DELETE) is the store's not-mounted."""
        try:
            return work(*args)
        except _Fail as fail:
            if fail.kind == 'error' and fail.code == NOT_MOUNTED:
                raise _Fail('unmounted', text=f'the version region is not mounted: {fail}',
                            committing=fail.committing) from None
            raise

    def summary(self):
        """Which places are filled at each used number, and the amp id there, in one reply (SUMMARY): data = {number:
        (mask, amp id)}; mask bit 0 = file n, bit k = version slot k (VERSION_PLACES); amp 0 = no version file there."""
        return self._amps_guard(self._summary)

    def _mounted_or_fail(self, what):
        """SUMMARY and LIST list what is mounted and never say when the store or the region is not: before a reply with
        no version file is taken as such, INFO must show both mounted or blank. Else _Fail as _list_all's."""
        data = self._info().data
        if data['store'] == 'pending':
            raise _Fail('error', BUSY, f'{what}: the store is not read yet (mounted 0, pending)')
        if data['store'] not in ('mounted', 'blank'):
            raise _Fail('unmounted', text=f'{what}: INFO says the store is not mounted')
        if data.get('region') not in ('mounted', 'blank'):
            raise _Fail('unmounted', text=f'{what}: INFO says the version region is not mounted '
                                          f'(vmounted {data.get("vmounted")})')

    def _summary(self):
        result = self._send('SUMMARY')
        items = _get(result, 'entries') if isinstance(result, dict) else result
        if not isinstance(items, list) or len(items) > SUMMARY_MAX:
            raise _Fail('bad', text='SUMMARY: no entries')
        found = Summary()
        for item in items:
            idx, mask, amp, bad = (_int(_get(item, name)) for name in ('idx', 'mask', 'amp', 'bad'))
            bad = bad or 0
            versions = (mask or 0) & ~1
            # (an amp id with every filled version slot; none only when every one of them is damaged: bad)
            if (idx is None or not self._check_index(idx) or mask is None or not 0 < mask < 1 << 6 or idx in found
                    or (amp or 0) < 0 or (amp or 0) >= 1 << 32 or bad < 0 or bad & ~versions
                    or (bool(amp) and not versions) or (versions and not amp and versions & ~bad)):
                raise _Fail('incomplete', text='SUMMARY: an entry that cannot be read')
            found[idx] = (mask, amp or 0)
            if bad:
                found.bad[idx] = bad
        total = _int(_get(result, 'total')) if isinstance(result, dict) else None
        if total is not None and total != len(found):
            raise _Fail('incomplete', text=f'SUMMARY: {len(found)} entries of {total}')
        if not any(mask & ~1 for mask, _ in found.values()):     # (no version anywhere: or no region mounted?)
            self._mounted_or_fail('SUMMARY')
        return StoreResult(True, 'ok', data=found)

    def list_number(self, idx):
        """The files at one number: file n (place 0) and its version slots, data = [StoreEntry] with place and amp."""
        if self.store is not None and getattr(self.store, 'amps', False) and not self._check_index(idx):
            return StoreResult(False, 'failed', 'Not a number the Floor store has')
        return self._amps_guard(lambda: StoreResult(True, 'ok', idx=idx, data=self._list_at(idx)))

    def _list_at(self, idx):
        def read(item):                                  # (an entry of another number: as one that cannot be read)
            entry = _version_entry(item)
            return entry if entry is not None and entry.idx == idx else None
        entries = _whole(self._paged({P['places']: 1, P['idx']: idx}, read, 4))     # (at most 6 files: one page)
        places = [e.place for e in entries]
        if len(set(places)) != len(places) or len({e.amp for e in entries if e.place and e.amp}) > 1:
            raise _Fail('incomplete', text='LIST: the number lists a place twice, or two amps')
        if not any(e.place for e in entries):            # (no version at the number: or no region mounted?)
            self._mounted_or_fail(f'LIST of number {idx}')
        return entries

    def list_region(self):
        """Every file of the store and of the version region, all numbers (LIST places 1 without idx), paged. The
        launcher reads SUMMARY and one number's LIST instead; this is for the developer tool and the tests. data: a
        Listing. When the Floor reported more entries than came (its LIST cannot page past position LIST_START_MAX):
        status list-incomplete, data = the entries that came, and the message and detail say how many are missing."""
        def work():
            entries = self._paged({P['places']: 1}, _version_entry, (SLOT_N * 6) // PAGE + 2)
            if entries.missing:
                words = _short_words(entries)
                return StoreResult(False, 'list-incomplete', f'{LIST_INCOMPLETE_MESSAGE} ({words})', detail=words,
                                   data=entries)
            return StoreResult(True, 'ok', data=entries)
        return self._amps_guard(work)

    def upload_version(self, raw, meta, idx, amp, *, replace=False):
        """Store one version of an amp at number idx: BEGIN with the amp id (the Floor picks its slot from the kind word),
        PUTs, COMMIT (REPLACE when that version of this amp is there already), then the number's LIST to confirm it.
        meta as upload's (a Lite / Pedal store file's, or the Full's). status other-amp: another amp's versions are at idx
        (refused, never retried); no-versions: this Floor has no version region (nothing sent)."""
        return self._amps_guard(self._upload_version, raw, meta, idx, amp, replace, writes=True)

    def _upload_version(self, raw, meta, idx, amp, replace):
        if not isinstance(amp, int) or isinstance(amp, bool) or not 0 < amp < 1 << 32 or not self._check_index(idx):
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        capture = self._capture(raw, meta)
        if isinstance(capture, StoreResult):
            return capture
        variant = next((v for v, (kind, layers) in VARIANTS.items()
                        if kind == capture.kind and (layers or 0) == (capture.layers or 0)), None)
        if variant is None:
            return StoreResult(False, 'failed', 'Not a capture this editor can send')
        capture.amp, capture.place, capture.at = amp, VERSION_PLACES[variant], idx
        return self._upload_prepared(capture, idx if replace else None, idx)

    def delete_version(self, entry):
        """Take one file at a number off the Floor: a version slot (entry.place 1..5: by its number, place and id) or
        file n (place 0: delete as before). entry: a StoreEntry of list_number."""
        if isinstance(entry, StoreEntry) and not entry.place:
            if self.store is not None and not getattr(self.store, 'amps', False):
                return StoreResult(False, 'no-versions', NO_VERSIONS_MESSAGE)
            return self.delete(entry, kind=entry.kind)
        return self._amps_guard(self._delete_version, entry, writes=True)

    def _delete_version(self, entry):
        if not isinstance(entry, StoreEntry) or entry.place not in VERSION_PLACES.values() or not self._check_index(entry.idx):
            return StoreResult(False, 'failed', 'Not a version file')
        if self._expired(self.hard_grace - DELETE_WORST):
            return StoreResult(False, 'time-cap', TIME_CAP_MESSAGE)
        there = next((e for e in self._list_at(entry.idx) if e.place == entry.place), None)
        if there is None:
            return StoreResult(True, 'absent', idx=entry.idx)
        if entry.cid is None:
            # by number and place: without a store id only a slot the LIST calls damaged, and still has no id. One not
            # ours the Floor never deletes (-3): only a version sent to its place with REPLACE writes over it
            if there.state == 'foreign' and there.cid is None:
                return StoreResult(False, 'refused', NOT_OURS_SLOT_MESSAGE)
            if there.state != 'damaged' or there.cid is not None:
                return StoreResult(False, 'refused', DAMAGED_ONLY)
        elif there.cid != entry.cid:
            return StoreResult(True, 'absent', idx=entry.idx)
        params = {P['idx']: entry.idx, P['place']: entry.place, **({P['cid']: entry.cid} if entry.cid is not None else {})}
        with self._writing():
            try:
                self._send('DELETE', params)
            except _Fail as fail:
                if fail.kind != 'error' or fail.code != LOCKED:
                    raise
                self._arm()                       # the firmware locked the gate first (a timeout): open it once more
                self._send('DELETE', params)
        return StoreResult(True, 'ok', idx=entry.idx)

    # -- the developer tool's raw ops (test firmware; the launcher never calls these)

    def debug(self, op, params=None):
        """One operation, whatever its number (an OP name or a number), for the developer tool: data = the Floor's
        result, whole. Nothing is latched or retried here. A refusal is a result (code), never an exception."""
        number = OP.get(op, op) if isinstance(op, str) else op
        if self.store is None:
            return StoreResult(False, 'no-store', NO_STORE_MESSAGE)
        if not self._region_keys_ok(params or {}):
            return StoreResult(False, 'no-versions', NO_VERSIONS_MESSAGE)
        try:
            self.requests += 1
            result = self.transport.request(COMMAND, {P['op']: number, **(params or {})})
        except TransportError as error:
            return StoreResult(False, 'silent' if error.code is None else 'error', str(error), code=error.code,
                               detail=str(error))
        except Exception as error:
            return StoreResult(False, 'failed', f'{type(error).__name__}: {error}', detail=str(error))
        if _empty(result):
            return StoreResult(False, 'empty', 'status 0 with an empty result')
        return StoreResult(True, 'ok', data=result)

    # -- the rest

    def select(self, idx):
        """Play a stored capture (0: the built-in one). Test firmware only: a release build refuses it."""
        return self._guard(self._select, idx)

    def _select(self, idx):
        if not self._check_index(idx, builtin=True):
            return StoreResult(False, 'failed', 'Not a number the Floor store has')
        try:
            result = self._send('SELECT', {P['idx']: idx})
        except _Fail as fail:
            if fail.kind == 'error' and fail.code == BAD_PARAMS:
                return StoreResult(False, 'unsupported', 'This Floor firmware cannot play from the store', code=fail.code)
            raise
        selected = _int(_get(result, 'idx'))
        if selected != idx:
            raise _Fail('bad', text='SELECT: not the number sent')
        return StoreResult(True, 'ok', idx=idx, data=selected)

    def delete(self, cid, idx=None, *, kind=None):
        """Remove the capture with this id (16 bytes or 32 hex digits). One that is not on the Floor: ok, status
        `absent`. A damaged file has no readable id: idx (or a StoreEntry for it) names the number to clear, and only a
        file this session's LIST shows damaged, there, with no id or ours, is cleared that way. kind: only a file of this
        kind is the capture (a Full and a Lite are different files; None: any kind, as before)."""
        return self._guard(self._delete, cid, idx, kind, writes=True)

    def _delete(self, target, idx=None, kind=None):
        if self._expired(self.hard_grace - DELETE_WORST):
            return StoreResult(False, 'time-cap', TIME_CAP_MESSAGE)
        if isinstance(target, StoreEntry):
            target, idx = (None if target.cid == ZERO_CID else target.cid), target.idx
        cid = None if target is None else _cid_bytes(target)
        if cid is None and target is not None:
            return StoreResult(False, 'failed', 'Not a capture id')
        entries = self._list_all()
        entry = next((e for e in entries if cid is not None and e.cid == cid and kind in (None, e.kind)), None)
        if entry is None and idx is not None:             # no file with its id: a damaged one at its number may be it
            at = next((e for e in entries if e.idx == idx), None)
            if at is not None and at.state == 'damaged' and at.cid in (ZERO_CID, cid):
                entry = at
        if entry is None:
            return StoreResult(True, 'absent')
        params = {P['idx']: entry.idx, P['cid']: entry.cid}          # (the firmware compares the id with the file's)
        if entry.state == 'damaged':
            params = {P['idx']: entry.idx, P['flag']: FLAG_DAMAGED}  # (the only file it clears without one)
        with self._writing():
            try:
                result = self._send('DELETE', params)
            except _Fail as fail:
                if self.dev or fail.kind != 'error' or fail.code != LOCKED:
                    raise
                self._arm()                       # the firmware locked the gate first (a timeout): open it once more
                result = self._send('DELETE', params)
        return StoreResult(True, 'ok', idx=_int(_get(result, 'idx')) if _int(_get(result, 'idx')) is not None else entry.idx)

    def read(self, idx):
        """A stored capture's bytes (data); checked against the length and CRC its LIST entry gives."""
        return self._guard(self._read, idx)

    def _read(self, idx):
        if not self._check_index(idx):
            return StoreResult(False, 'failed', 'Not a number the Floor store has')
        entry = next((e for e in self._list_all() if e.idx == idx), None)
        if entry is None or entry.length <= 0:
            return StoreResult(False, 'absent', 'Nothing stored at that number', idx=idx)
        out = bytearray()
        while len(out) < entry.length:
            want = min(self.store.put_max, entry.length - len(out))
            piece = self._send('READ', {P['idx']: idx, P['offset']: len(out), P['length']: want})
            if isinstance(piece, str):
                piece = piece.encode('latin-1')
            if not isinstance(piece, (bytes, bytearray)) or not 0 < len(piece) <= want:
                raise _Fail('bad', text='READ: wrong amount of data')
            out += piece
        if entry.crc is not None and zlib.crc32(out) & 0xFFFFFFFF != entry.crc:
            return StoreResult(False, 'failed', 'Stored capture does not match its CRC', idx=idx)
        return StoreResult(True, 'ok', idx=idx, data=bytes(out))


# --- The launcher's store session ------------------------------------------------------------------------------------

SESSION_WATCHDOG = 30.0             # the launch's whole store session; after a watchdog the launch also waits for the worker's
                                    # lock (LOCK_JOIN), so the store work can hold the launch about 46.5 s at the very most
CLOSE_WATCHDOG = 30.0               # the session at the close of HX Edit Unbound (the budgets inside need about this much:
                                    # client_cap wants 16.5 s after the conversions; a shorter one times every send out)
JOIN_GRACE = 3.0                    # the soft path ends this long before the watchdog (the soft budget is watchdog - this)
SESSION_LINK_TIMEOUT = 2.0          # the stream's connect (four tries) and handshake in a launch: 8 s at worst
SESSION_GRACE = 5.0                 # a capture in hand stops this long past the soft cap (StoreClient hard_grace)
CONVERT_BUDGET = 12.0               # of the session, for converting the queued sends (before any link is opened)
CONNECT_MAX = 4 * SESSION_LINK_TIMEOUT + DRAIN_SECONDS         # the first request's connect tries and drain, at worst
LOCK_JOIN = REQUEST_TIMEOUT + CONNECT_MAX + LOCK_TIMEOUT + 1.0  # after a watchdog: the worker's request in flight, a fresh
                                                                # stream for the lock, the lock (then the session returns)
CONVERTER_MISSING_MESSAGE = 'Needs the hx-unbound-floor tools beside the editor (setup.ps1 gets them); will retry next start'
NOT_A2_FULL_MESSAGE = 'Not an A2 Full capture (8 channels needed)'     # nam_library.FLOOR_NOT_A2_FULL says the same


def client_cap(left):
    """The StoreClient's soft cap for `left` seconds of the session's soft budget, or None when too little is left to
    talk to the Floor at all. The soft path then ends inside `left`: the first request (connect, drain, one request
    timeout) fits, and so does the last one the client starts (the cap, its grace, one request timeout) with the write
    gate's lock after it (LOCK_TIMEOUT: sent past the cap)."""
    if left - CONNECT_MAX - REQUEST_TIMEOUT - LOCK_TIMEOUT - 1.0 <= 0:
        return None
    cap = left - SESSION_GRACE - REQUEST_TIMEOUT - LOCK_TIMEOUT - 1.0
    return cap if cap > 1.0 else None


@dataclass
class SessionReport:
    """What the launch's store session did (never raises, never says a capture's name). results: [(id, action, status)]."""
    ran: bool = False
    results: list = field(default_factory=list)
    listed: list = None                 # the one LIST of the session (StoreEntry list), None when it was not read
    watchdog: bool = False              # the watchdog had to stop the worker
    worker_alive: bool = False          # ... and it was still running after LOCK_JOIN more seconds (its lock may not have gone)
    seconds: float = 0.0
    requests: int = 0
    arms: int = 0                       # write gates opened (one per write)
    lock_unconfirmed: int = 0           # locks whose reply did not show the gate locked (the firmware locks it too)
    list_status: str = None             # the session's LIST: ok, list-incomplete (nothing reconciled from it), ...
    unconfirmed: list = field(default_factory=list)     # ids stored by their COMMIT's word whose LIST was incomplete
    codes: dict = field(default_factory=dict)           # id -> the Floor's error code behind a failed action, when it gave one
    summary: dict = None                # a version Floor: the session's SUMMARY ({number: (mask, amp id)}), None when not read
    amp_names: dict = None              # ... and its names of the amps the library does not know ({amp id: name}, amp_names)


def amp_names(client, summary, known, names=None):
    """The Floor's own names of the amps this library does not know: {amp id: name}. SUMMARY says which versions a number
    holds but no name, and an amp sent as versions only is in no LIST of file n, so without this it had no name here (seen
    on a Floor 2026-12-23: "Nothing at number 100"). Asked (list_region, a few pages) only when such an amp is there and
    its name is not known yet; names: those of an earlier reading. A LIST that failed changes nothing."""
    found = dict(names or {})
    if not any(amp and amp not in known and amp not in found for _mask, amp in (summary or {}).values()):
        return found
    listed = client.list_region()
    for entry in (listed.data if listed.ok or listed.status == 'list-incomplete' else None) or ():
        if entry.place and entry.amp and entry.name:
            found.setdefault(entry.amp, entry.name)
    return found


def _default_convert(path, timeout):
    """The converter of the hx-unbound-floor checkout beside the editor (floor_raw_converter), not a copy of it."""
    return floor_raw_converter.to_raw_v1(path, timeout=timeout)


def library_named(library, identity, path, made):
    """(raw, meta) of a Full as the converter made it, named as a Lite is (floor_lite_store.from_library): the library's
    name of the capture, else its file's. Never the name inside the .nam, which the converter gives: authors leave it as
    "wet", or the same in every file."""
    import floor_lite_store
    raw, meta = made
    name = (library._read().get(identity) or {}).get('name') or path.stem
    return raw, dict(meta, name=floor_lite_store.store_name(name))


def _default_convert_lite(library, item, timeout=None):
    """A Lite variant's store file (raw, meta) from the library (floor_lite_store.from_library: its source converted, in at
    most `timeout` seconds; None: floor_lite_store.CONVERT_TIMEOUT)."""
    import floor_lite_store
    return floor_lite_store.from_library(library, item['identity'], item['variant'],
                                         timeout=floor_lite_store.CONVERT_TIMEOUT if timeout is None else timeout)


def _variant(item):
    return item.get('variant') or 'full'


def _amp_step(item):
    """An amp's step (floor_amps.amp_queue: 'amp:<identity>:<step>')."""
    return str(item.get('id', '')).startswith('amp:')


def run_store_session(floor, library, *, firmware_tools, transport=None, convert=None, watchdog=SESSION_WATCHDOG,
                      clock=time.monotonic, only=None, read_anyway=False, requeue=True, convert_lite=None,
                      convert_amp=None):
    """The launch's store session: what the catalog has queued (send / remove / play) goes to the Floor's store, then one
    LIST (kept in the report, and the catalog is brought in line with it). Returns None without touching anything when
    the Floor has no store or nothing is queued; a Floor whose store is another version (floor.store_update) opens no link
    either: the queued rows are kept with the sentence that says which side must update. Never raises. Bounded as a whole:
      - the queued sends are converted first, before any link is opened (CONVERT_BUDGET);
      - the StoreClient gets what is left of the soft budget, less its grace and one request, so the soft path ends by
        itself before the watchdog (watchdog - JOIN_GRACE);
      - the watchdog cancels the transport and the worker (it writes nothing to the catalog afterwards) and waits LOCK_JOIN
        for it: its request in flight ends, the write gate's lock goes out (on a fresh stream when the old one broke) and it
        closes its own link. Only a worker that is still running after that is left behind (report.worker_alive).
    only: one capture's id: only its queued action runs (a click while HX Edit is open, floor_store_live); the rest of the
    queue waits for the close or the next start.
    read_anyway: the LIST is read although nothing is queued (the live sender's self-check needs this start's LIST to
    compare with; floor_store_live.SELF_CHECK). It writes nothing then.
    requeue: the LIST may queue a re-send by itself (a capture the Floor says needs re-sending); False for a click
    through HX Edit, which leaves nothing queued.
    A Lite variant's queued item (item['variant']: floor_store_contract.LITE_VARIANTS) is converted by convert_lite(item)
    -> (raw, meta) (default: floor_lite_store.from_library) and sent as its kind; a store without that kind gives it up
    with the words that say so (the Lite then goes to a User IR slot as before).
    One amp, one number: on a Floor whose 0x4f says its store has the version region (store.amps, and only there) the
    amps' steps (floor_amps.amp_queue: clear, off, one per version) follow the queue, each converted first as a send is
    (convert_amp(identity, variant) -> (raw, meta), default floor_amps.default_convert), then one SUMMARY brings the amp
    records in line (report.summary)."""
    store = getattr(floor, 'store', None)
    update = getattr(floor, 'store_update', None)
    if floor is None or (store is None and update not in UPDATE_MESSAGES):
        return None
    try:
        queue = library.floor_queue()
        if getattr(store, 'amps', False):                   # (never on any other Floor: nothing of the region is read)
            import floor_amps
            queue += floor_amps.amp_queue(library)
    except Exception:
        return None
    if only is not None:
        queue = [item for item in queue if item['id'] == only]
    if not queue and not (read_anyway and store is not None):
        return None
    report = SessionReport(ran=True)
    if store is None:                       # a store of another version: every queued row says who must update; no USB
        for item in queue:
            try:
                library.record_floor_result(item['id'], 'keep', message=UPDATE_MESSAGES[update])
            except Exception:
                pass
            report.results.append((item['id'], item['action'], f'update-{update}'))
        return report
    cancelled = threading.Event()
    started = clock()
    soft = watchdog - JOIN_GRACE

    def record(item, outcome, **fields):
        if cancelled.is_set():
            return
        try:
            library.record_floor_result(item['id'], outcome, **fields)
        except Exception:
            pass

    def budget_left():
        """Seconds one conversion may take: what is left of CONVERT_BUDGET, at most 25, at least 1 (the Full's and a
        Lite's alike)."""
        return min(25.0, max(1.0, CONVERT_BUDGET - (clock() - started)))

    def work():
        held = []
        converter = convert or (lambda path: _default_convert(path, budget_left()))
        for item in queue:                                              # convert before any link is opened
            if item['action'] != 'send' or cancelled.is_set():
                continue
            if clock() - started >= CONVERT_BUDGET:
                held.append(item)
                continue
            if _amp_step(item):
                _convert_amp(item)
                continue
            if _variant(item) != 'full':
                _convert_lite(item)
                continue
            if item['path'] is None:
                record(item, 'drop', message='The original .nam is gone: cannot send it')
                report.results.append((item['id'], 'send', 'gone'))
                continue
            try:
                converted[item['id']] = library_named(library, item['id'], item['path'], converter(item['path']))
            except floor_raw_converter.NamRawError:                      # not an A2 Full (another ValueError is a failure, not this)
                record(item, 'drop', message=NOT_A2_FULL_MESSAGE)
                report.results.append((item['id'], 'send', 'refused'))
            except floor_raw_converter.ConverterMissing:                 # no hx-unbound-floor checkout: kept, with the reason
                record(item, 'keep', message=CONVERTER_MISSING_MESSAGE)
                report.results.append((item['id'], 'send', 'no-converter'))
            except Exception:
                record(item, 'keep', message=FAILED_MESSAGE)
                report.results.append((item['id'], 'send', 'convert-failed'))
        link = transport or PrelaunchTransport(firmware_tools, link_timeout=SESSION_LINK_TIMEOUT)
        if transport is None:
            holder.append(link)
            if cancelled.is_set():                                      # the watchdog came while converting
                link.cancel()
        client = None
        try:
            cap = client_cap(soft - (clock() - started))
            client = StoreClient(link, store, time_cap=cap, hard_grace=SESSION_GRACE) if cap is not None else None
            stop = None
            for item in queue:
                if cancelled.is_set():
                    return
                if item['id'] not in converted and item['action'] == 'send' and not _amp_step(item):
                    if item in held:
                        record(item, 'keep', message=TIME_CAP_MESSAGE)
                        report.results.append((item['id'], 'send', 'time-cap'))
                    continue                                           # refused / gone above
                if client is None or stop:
                    record(item, 'keep', message=stop or TIME_CAP_MESSAGE)
                    report.results.append((item['id'], item['action'], 'time-cap' if client is None else 'stopped'))
                    continue
                if _amp_step(item):
                    if item in held:                                   # (out of the conversions' time: next session)
                        report.results.append((item['id'], item['action'], 'time-cap'))
                        continue
                    import floor_amps
                    prepared = converted.get(item['id'])
                    result = floor_amps.run_step(
                        client, library, item, prepared=prepared if isinstance(prepared, tuple) else None,
                        convert=(lambda i, v, e=prepared: (_ for _ in ()).throw(e)) if isinstance(prepared, Exception)
                        else (convert_amp or (lambda i, v: floor_amps.default_convert(library, i, v, budget_left()))),
                        requeue=requeue, alive=lambda: not cancelled.is_set())
                else:
                    result = _run_item(client, item, converted.get(item['id']), record,
                                       kept=lambda listed: _migration_numbers(library, floor, listed))
                report.results.append((item['id'], item['action'], result.status))
                if result.unconfirmed:
                    report.unconfirmed.append(item['id'])
                if not result.ok and result.code is not None:
                    report.codes[item['id']] = result.code
                if result.status in ('locked', 'busy', 'time-cap', 'not-mounted'):
                    stop = result.message
            if client is not None and not cancelled.is_set() and getattr(store, 'amps', False):
                summary = client.summary()                              # (one reply: the amps at every number)
                if summary.ok and not cancelled.is_set():
                    report.summary = summary.data
                    try:
                        import floor_amps
                        floor_amps.reconcile(library, summary.data)
                    except Exception:
                        pass
            if client is not None and not cancelled.is_set():
                listed = client.list()
                report.list_status = listed.status
                if listed.ok and not cancelled.is_set():
                    report.listed = listed.data
                    try:
                        library.reconcile_floor_list(listed.data, requeue=requeue)
                    except Exception:
                        pass
            # (last, and not for a click: the names of amps only the Floor knows; the session is whole without them)
            if client is not None and not cancelled.is_set() and only is None and report.summary:
                try:
                    import floor_amps
                    names = amp_names(client, report.summary, floor_amps.owners(library))
                    if not cancelled.is_set():
                        report.amp_names = names
                except Exception:
                    pass
        finally:
            if client is not None:
                report.requests, report.arms, report.lock_unconfirmed = client.requests, client.arms, client.lock_unconfirmed
            close = getattr(link, 'close', None)                        # the worker closes its own link
            if callable(close):
                close()

    def _convert_lite(item):
        import floor_lite_store
        kind = VARIANTS[_variant(item)][0]
        if kind not in getattr(store, 'kinds', (KIND_FULL,)):          # (a store for the Full only: the Lite goes to a User IR slot)
            record(item, 'drop', message=NO_LITE_KIND_MESSAGE)
            report.results.append((item['id'], 'send', 'unsupported'))
            return
        try:
            converted[item['id']] = (convert_lite or (lambda item: _default_convert_lite(library, item, budget_left())))(item)
        except floor_lite_store.LiteStoreError as error:              # not a store file of that variant: its own words
            record(item, 'drop', message=str(error))
            report.results.append((item['id'], 'send', 'refused'))
        except floor_lite_store.LiteConvertUnavailable as error:      # nam2ir missing or too slow now: kept, as the Full's
            if error.missing:
                record(item, 'keep', message=f'{error}; will retry next start')
                report.results.append((item['id'], 'send', 'no-converter'))
            else:
                record(item, 'keep', message=FAILED_MESSAGE)
                report.results.append((item['id'], 'send', 'convert-failed'))
        except Exception:
            record(item, 'keep', message=FAILED_MESSAGE)
            report.results.append((item['id'], 'send', 'convert-failed'))

    def _convert_amp(item):
        if item['action'] != 'send':
            return
        import floor_amps
        try:
            converted[item['id']] = (convert_amp or (lambda i, v: floor_amps.default_convert(library, i, v, budget_left())))(
                item['identity'], item['variant'])
        except Exception as error:                                     # (run_step says it on the version's row)
            converted[item['id']] = error

    converted = {}
    holder = []
    worker = threading.Thread(target=work, name='floor-store-session', daemon=True)
    worker.start()
    worker.join(max(0.0, soft - (clock() - started)))
    if worker.is_alive():
        report.watchdog = True
        cancelled.set()
        for link in (transport, *holder):
            cancel = getattr(link, 'cancel', None)
            if callable(cancel):
                cancel()
        worker.join(LOCK_JOIN)                  # its in-flight request ends, and the lock (one fresh stream) goes out
        report.worker_alive = worker.is_alive()
    report.seconds = clock() - started
    return report


QUEUE_THREAD = 'floor-store-queue'           # a click's thread (the launcher's close waits for these: CLICK_THREAD)
CAPTURE_ACTIONS = ('send', 'remove')            # what the library offers: "Put on Floor as Full (store slot)" / "Remove Full from Floor"


def _waiting_to_go(library, identity):
    """A send queued for a capture that is not on the Floor: taking it back touches nothing on the Floor, so it is allowed
    whatever the Floor said at this launch (a store to update, or no answer, must not trap the row). identity: a store
    key (a Lite variant's too)."""
    try:
        if ':' in identity:
            store = library.floor_record(identity) or {}
        else:
            store = (library.entries().get(identity) or {}).get('floorStore') or {}
    except Exception:
        return False
    return store.get('state') == 'pending' and store.get('queued') == 'send'


def queue_capture_action(library, identity, action, firmware, *, check=None):
    """The library's "Put on Floor as Full (store slot)" / "Remove Full from Floor": queue it for the store session of this
    launch's close or the next start (run_store_session). Returns (ok, words); nothing raises. It is offered whenever the
    Floor itself said (at this launch) that it has a store this editor writes, and the NAM Full block with its engine
    (floor_firmware.store_status); not queued otherwise, and the words say why. A send is refused at once when the
    converter says the file is not an A2 Full capture (check(path), default: the converter itself, 1-2 s: call this off
    the UI thread); a converter that is missing or fails to run does not refuse it, the session says so on the row."""
    if action not in CAPTURE_ACTIONS:
        return False, 'Unknown action'
    if isinstance(identity, str) and ':' in identity:
        return _queue_lite_action(library, identity, action, firmware, check)
    state, words = floor_firmware.store_status(firmware)
    if state != 'ready' and not (action == 'remove' and _waiting_to_go(library, identity)):
        return False, words

    def convert(path):
        try:
            (check or (lambda path: _default_convert(path, 25.0)))(path)
        except floor_raw_converter.ConverterError:        # no tools yet, or it did not run: the session decides
            pass
        except floor_raw_converter.NamRawError:
            raise                                         # (a refusal: the library refuses it at once)
        except ValueError:                                # any other ValueError is a failure, not "not an A2 Full capture"
            pass
    try:
        return True, library.queue_floor_action(identity, action, check=convert if action == 'send' else None)
    except KeyError:
        return False, 'That capture is not in the library'
    except (ValueError, OSError) as error:
        return False, str(error)


def _queue_lite_action(library, key, action, firmware, check=None):
    """queue_capture_action for a Lite variant's store key ("<identity>:<variant>"): offered when the Floor itself said
    its store takes that variant's kind and it has the block (floor_firmware.lite_store_status). A send is refused at once
    when the variant cannot be a store file (check(path), default: its conversion and check, about 1-2 s for a .nam:
    off the UI thread), with the converter's own words."""
    import floor_lite_store
    try:
        identity, variant = key.split(':', 1)
    except ValueError:
        return False, 'Unknown action'
    state, words = floor_firmware.lite_store_status(firmware, variant)
    # (a remove goes for a send still waiting, and for a copy of a version this build does not offer, 'no-block': its
    # store takes the kind, so the copy can come off and stop taking one of the numbers)
    if state != 'ready' and not (action == 'remove' and (state == 'no-block' or _waiting_to_go(library, key))):
        return False, words

    def convert(path):
        try:
            if check is not None:
                return check(path)
            payload = floor_lite_store.payload_from_file(path, variant)
            floor_lite_store.check_payload(payload, variant)
        except floor_lite_store.LiteConvertUnavailable as error:      # (a click: refused now, with why; nothing queued)
            raise ValueError(str(error)) from None
    try:
        return True, library.queue_floor_action(key, action, check=convert if action == 'send' else None)
    except KeyError:
        return False, 'That capture is not in the library'
    except (ValueError, OSError) as error:
        return False, str(error)


def queue_in_background(library, identity, action, firmware, notice):
    """queue_capture_action on a thread of its own (its converter check takes 1-2 s, so not on a page's message thread);
    notice(words) says how it came out. Never raises. Returns the thread."""
    def work():
        try:
            notice(queue_capture_action(library, identity, action, firmware)[1])
        except Exception as error:
            try:
                notice(f'Library: {error}')
            except Exception:
                pass
    thread = threading.Thread(target=work, name=QUEUE_THREAD, daemon=True)
    thread.start()
    return thread


# (a store without the Lite kinds: the editor has no remove for a Pedal copy there, only the Full's, so nothing it can do
# frees Model {old} for the new version; the words say so rather than name a control that is not there)
NUMBER_WOULD_CHANGE = ('Not sent: Model {old} holds an older version, and this Floor\'s store puts a capture sent again '
                       'at its lowest free number (Model {new}), not back at Model {old}, so presets on Model {old} '
                       'would lose it. Nothing was changed: the older version still plays on Model {old}. HX Edit '
                       'Unbound cannot send the new one to Model {old} on this Floor.')


# (a fresh capture sent to a store whose free numbers are all ones the Lite migration still needs: the IR-slot captures go
# to the numbers of their own slots, so presets on Model N keep playing what they played)
MIGRATION_KEEPS = ('Not sent: the free store numbers left ({numbers}) are kept for NAM Lite captures still in User IR '
                   'slots, which move to the number of their own slot. Move those first (the Workbench’s Lite captures '
                   'notice, Review), or remove a capture from the store.')


def models_words(numbers):
    """'Model 3' / 'Models 1, 2 and 5'."""
    numbers = sorted(numbers)
    if len(numbers) == 1:
        return f'Model {numbers[0]}'
    return 'Models ' + ', '.join(str(n) for n in numbers[:-1]) + f' and {numbers[-1]}'


AMPS_UNREAD = 'Which numbers hold an amp could not be read: nothing was sent. It goes at the next try.'
AMPS_FULL = 'Every number holds an amp or a capture: nothing was sent.'


def amps_taken(client):
    """The numbers in use on a Floor whose store has the version region: file n (LIST) and every number SUMMARY has
    (an amp's versions). None when either cannot be read."""
    listed = client.list()
    if not listed.ok or not isinstance(listed.data, list):
        return None, listed
    summary = client.summary()
    if not summary.ok or not isinstance(summary.data, dict):
        return None, listed
    return {entry.idx for entry in listed.data} | set(summary.data), listed


def amps_fresh_number(client, kept=None, cid=None):
    """(number, None) a fresh capture goes to on a version Floor, or (None, why)."""
    taken, listed = amps_taken(client)
    if taken is None:
        return None, AMPS_UNREAD
    keep = kept(listed.data) if callable(kept) else {}
    at = fresh_number(client.store, taken, keep, cid)
    return (at, None) if at is not None else (None, AMPS_FULL)


def fresh_number(store, taken, kept, cid=None):
    """The number a fresh capture goes to. kept: the numbers the Lite migration still needs (lite_migration_ui.
    migration_numbers: {number: store id of the IR-slot capture that goes there, or None}; a list: none known). The
    capture of such a slot itself (cid: its store id) goes to that number when it is free (the lowest such one: the
    migration moves a capture to its first IR slot), so its migration row is then done; any other capture to the lowest
    free number that is not kept. None when there is none."""
    owners = kept if isinstance(kept, dict) else dict.fromkeys(kept or ())
    if cid is not None:
        own = next((n for n in sorted(owners) if owners[n] is not None and bytes(owners[n]) == bytes(cid)
                    and n not in taken and store.lo <= n <= store.hi), None)
        if own is not None:
            return own
    return next((n for n in range(store.lo, store.hi + 1) if n not in taken and n not in owners), None)


def _migration_numbers(library, firmware, listed):
    """lite_migration_ui.migration_numbers ({number: store id or None}), or {} when it cannot be asked."""
    try:
        import lite_migration_ui
        return dict(lite_migration_ui.migration_numbers(library, firmware, listed))
    except Exception:
        return {}


KEPT_NUMBER_TAKEN = ('Not sent: Model {n} was kept for this capture (its older copy was removed from there), but Model '
                     '{n} now holds "{name}". Put on Floor again to send it to the lowest free number, then set presets '
                     'that used Model {n} to the number it gets.')


def _number_would_change(client, old):
    """On a store that takes no number at BEGIN: the refusal's words when a capture sent after the one at `old` is deleted
    would not land at `old` (the lowest free number then), else None. A LIST that cannot be read refuses too."""
    listed = client.list()
    if not listed.ok:
        return f'Not sent: the store\'s list could not be read, so whether Model {old} would be kept is not known.'
    store = client.store
    taken = {entry.idx for entry in listed.data} - {old}
    lowest = next((n for n in range(store.lo, store.hi + 1) if n not in taken), None)
    return None if lowest == old else NUMBER_WOULD_CHANGE.format(old=old, new=lowest)


def _run_item(client, item, prepared, record, kept=None):
    """One queued action against the Floor; what it came to goes into the catalog through `record`. kept(listed): the
    store numbers the Lite migration still needs (lite_migration_ui.migration_numbers): a fresh capture (a Full too) on a
    store with the Lite kinds goes to the lowest free number that is not one of them, or a Lite waiting in an IR slot
    to the number of that slot (fresh_number), sent with that number."""
    action = item['action']
    lite = _variant(item) != 'full'
    if action == 'send':
        raw, meta = prepared
        replace = item['idx'] if item['state'] in ('needs-resend', 'damaged') and isinstance(item['idx'], int) else None
        at = None
        if lite and item.get('stale'):
            # a version made again: the store's copy is the older one (another store id, so no REPLACE): off first, then
            # the new one at the same number when the store takes a number at BEGIN (one with the Lite kinds: presets on
            # Model N keep it). A store that takes no number (Pedal-only) puts it at the lowest free one: the send goes
            # only when that is the old number anyway, else it is refused before anything is deleted (presets on
            # Model N would silently lose their capture). A copy already gone is fine
            replace = None
            if getattr(client.store, 'lite', False) and isinstance(item['idx'], int):
                at = item['idx']
            elif isinstance(item['idx'], int) and item.get('cid'):
                moved = _number_would_change(client, item['idx'])
                if moved is not None:
                    record(item, 'drop', message=moved)
                    return StoreResult(False, 'refused', moved)
            if item.get('cid'):
                old = client.delete(item['cid'], item['idx'] if isinstance(item['idx'], int) else None,
                                    kind=VARIANTS[_variant(item)][0])
                if not old.ok:
                    record(item, 'keep', message=REMOVE_FAILED_MESSAGE if old.status == 'failed' else old.message)
                    return old
        if (at is None and lite and replace is None and getattr(client.store, 'lite', False)
                and isinstance(item.get('keepAt'), int)):
            at = item['keepAt']                     # (the number an earlier try deleted its old copy from)
            listed = client.list()
            there = (next((entry for entry in listed.data if entry.idx == at), None)
                     if listed.ok and isinstance(listed.data, list) else None)
            if there is not None and there.cid == meta.get('cid'):
                record(item, 'done', state='on-floor', idx=at, crc=meta.get('crc32'), cid=meta.get('cid'))
                return StoreResult(True, 'ok', f'Model {at}', idx=at)
            if there is not None:
                # (taken since, by a migration's Move or another capture: the send stops trying it and says so)
                words = KEPT_NUMBER_TAKEN.format(n=at, name=there.name or 'another capture')
                record(item, 'drop', message=words, keep_at=False)
                return StoreResult(False, 'refused', words)
        if (at is None and replace is None and getattr(client.store, 'lite', False) and kept is not None
                and not getattr(client.store, 'amps', False) and kept(None)):
            # (Lites still in IR slots: their numbers stay free for the migration; one LIST says which are still needed)
            listed = client.list()
            if not listed.ok or not isinstance(listed.data, list):
                record(item, 'keep', message=listed.message)
                return listed
            taken, keep = {entry.idx for entry in listed.data}, kept(listed.data)
            at = fresh_number(client.store, taken, keep, meta.get('cid') if lite else None)
            if at is None and set(keep) - taken:
                words = MIGRATION_KEEPS.format(numbers=models_words(set(keep) - taken))
                record(item, 'drop', message=words)
                return StoreResult(False, 'refused', words)
        if at is None and replace is None and getattr(client.store, 'amps', False):
            # (one amp, one number: a number holding only an amp's versions is not free; the Floor's own choice looks
            # at file n only, so the number is chosen here from LIST and SUMMARY, or the send waits)
            at, words = amps_fresh_number(client, kept, meta.get('cid') if lite else None)
            if at is None:
                record(item, 'keep', message=words)
                return StoreResult(False, 'refused', words)
        result = client.upload(raw, meta, replace, at=at)
        if result.ok:
            record(item, 'done', state='on-floor', idx=result.idx, crc=meta.get('crc32'),
                   **({'cid': meta.get('cid')} if lite else {}))
        elif result.status == 'unsupported':
            record(item, 'drop', message=result.message)
        else:
            # (a send that targets a number keeps it: after its old copy's DELETE the store's LIST no longer shows that
            # number, and the retry must not go to the lowest free one)
            record(item, 'keep', message=result.message, **({'keep_at': at} if at is not None else {}))
        return result
    if action == 'remove':
        if lite:
            cid = item.get('cid')
            if cid is None and not isinstance(item['idx'], int):
                result = StoreResult(True, 'absent')            # (never stored: nothing on the Floor to remove)
            else:
                result = client.delete(cid, item['idx'] if isinstance(item['idx'], int) else None,
                                       kind=VARIANTS[_variant(item)][0])
        else:
            result = client.delete(_full_cid(item), item['idx'] if isinstance(item['idx'], int) else None)
        if result.ok:
            record(item, 'done', state=None)
        elif result.status == 'failed' and result.code == BAD_PARAMS:
            # the Floor will not clear this file by id or as damaged: not worth asking again at every start
            record(item, 'drop', message=REMOVE_REFUSED_MESSAGE)
        else:
            record(item, 'keep', message=REMOVE_FAILED_MESSAGE if result.status == 'failed' else result.message)
        return result
    result = client.select(item['idx']) if isinstance(item['idx'], int) else StoreResult(False, 'failed', 'Not on the Floor')
    if result.ok:
        record(item, 'done', state='on-floor', idx=item['idx'])
    elif result.status == 'unsupported':
        record(item, 'drop', message=result.message)
    else:
        record(item, 'keep', message=result.message)
    return result


def _full_cid(item):
    """A queued Full's store id: the queue's (nam_library.full_cid: a kept WAV's is its original .nam's), else its
    identity's."""
    cid = item.get('cid')
    return bytes.fromhex(cid) if isinstance(cid, str) and len(cid) == 32 else bytes.fromhex(item['id'])[:16]
