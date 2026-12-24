"""HX Edit Unbound's own Lite migration: it finds NAM Lite captures still in User IR slots, asks, and moves them into the
Floor's capture store only when the player says so (floor_lite_migration's engine, through HX Edit's link).

On a Floor whose store lists the Lite kinds (floor_firmware.lite_store), a Lite block's Model N plays store number N, not
User IR slot N: a Lite capture still in IR slot N is silent there until the same capture is in the store at N.

Detection (view, cheap: nothing is asked of the Floor). It uses only what this launch already knows:
  - the slot ledger: which IR slots hold a NAM payload, read back by HX Edit or shown from memory
    (Library.slot_contents(remembered=True));
  - each payload's store id: the library's (content_store_ids, which also reads the engine's lite-to-store.json) and the
    bytes of each slot read back this launch (FloorInventoryService.payload_wavs);
  - the store's last whole LIST (LiveStore.listing: through HX Edit, else this start's).
  A slot counts when the LIST does not show its capture (store id and kind) at the same number. Not counted: IR slot 128
  (the preview slot), and a payload the store cannot take (no Lite variant, or a version this firmware has no block
  for). With no LIST known, nothing is counted (detect: 'unknown').

The page then shows "N Lite captures are still in IR slots" with Review / Not now. Not now lasts for this launch.

Review (no writes). It reads the store's LIST again through HX Edit (run_job, nothing sent; the last one when that cannot
be done). It plans each IR slot read back on this connection with its bytes, through the engine's own plan(...,
move_fulls=False):
  - send, at the same number;
  - already there;
  - blocked, with the reason. A Full already at that number is never moved here: its row says so and names the
    command-line tool (floor_lite_migration.py, HX Edit closed), which can move it.
A slot shown from memory only, or one whose bytes this launch did not keep, is listed to read back first (Check Floor
slots), never planned.

The bytes sent are an IR slot's own payload. Any source is checked against that slot's content id (a SHA-256 of the
bytes): the WAV HX Edit exported when it read the slot, the engine's earlier copy (<contentId>.ir in the Migration folder),
or the library's kept WAV or Pedal version.

Move (only after a Review, only on the player's click). Under the live sender's locks (LiveStore.run_job), it:
  1. reads a fresh LIST and plans again (still no Full moves);
  2. runs the engine's migrate: the copies and lite-to-store.json in the Migration folder beside the library, the INFO
     pre-flight, the sends one at a time (a locked / busy / full store stops the rest), the verify by LIST;
  3. keeps the LIST after the run as the Floor view's, so the Workbench's guarded Clear (checked_clear, oldInStore) can
     take the verified slots.
Clearing the IR slots stays there, unchanged. The mapping is written after each row, so a run that stopped is taken up
by the next Review: what is already stored shows as "already there".
"""
import threading
from pathlib import Path

import floor_capture_store
import floor_firmware
import floor_lite_migration as mig
import floor_lite_store as fls

LAST_SLOT = 127                         # the permanent User IR slots: 128 is the editor's preview slot (never counted)
COMMANDS = ('review', 'notNow', 'move', 'close', 'check', 'stop')
STOPPED = 'stopped (Stop). Review again to send the rest'
NOT_READ = 'shown from memory only, not read back on this connection: Check Floor slots, then Review again'
NOT_HELD = ('its earlier read no longer holds (the IR slots are being checked again): wait for the check to end, '
            'or Check Floor slots, then Review again')
NOT_KEPT = 'its bytes were not read this launch: Check Floor slots, then Review again'
CHECK_DONE = ('complete', 'complete-partial')
CHECK_PAUSED = ('verification-paused', 'waiting-for-editor', 'workflow-paused',
                'preparation-cancelled')       # (a slot read set aside by another HX Edit action: the check goes on)
CHECK_RESET = 'verification-needed'     # (once the check has started: HX Edit dropped it, the slots invalidated as a whole,
                                        # the Floor reconnected or the slot list changed, and it reads no further)
CHECK_FAILURES = {                      # the slot checker's states that end a check without its reads (navigation_host's)
    'disconnected': 'the Floor is not connected', 'closed': 'the slot checker closed',
    'discovery-timeout': 'it took too long', 'preparation-failed': 'a slot read failed',
    'export-unavailable': 'HX Edit could not export a slot',
    'verification-stopped': 'it was stopped', 'inventory-changed-during-discovery': 'the slots changed while it ran',
    'invalid-inventory': 'the slot list could not be read', 'native-discovery-fault': 'the slot checker failed',
    'native-observer-unavailable': 'the slot checker is not available',
    'connection-monitor-failed': 'the connection could not be watched',
    'check-all-unavailable': 'HX Edit could not start it'}
CHECK_FAILED = ('The Floor’s IR slots could not be read ({why}): nothing is planned from them. Check Floor slots again, '
                'or Close.')
CHANGED = 'changed since the Review (or its read no longer holds): not sent. Check Floor slots, then Review again'
CLEAR_WORDS = ('Clear the moved IR slots in the Workbench\'s Floor slots view (Clear): a slot is cleared there only '
               'when the store shows the same capture at its number.')


def checked(value):
    """The page's {do: 'liteMigration', value: <command>} as the command, or None."""
    if not isinstance(value, dict) or value.get('do') != 'liteMigration':
        return None
    return value.get('value') if value.get('value') in COMMANDS else None


def payload_of(raw, content):
    """The 8,192-byte payload of a capture WAV (an export, a kept file) when it is the one with this content id, else None."""
    try:
        data = fls.payload_of_wav(bytes(raw))
    except Exception:
        return None
    return data if len(data) == fls.LITE_PLEN and fls.content_id(data) == content else None


def detect(inventory, content_ids, listed, takes=None):
    """The IR slots whose Lite capture the store does not hold at the same number. inventory: {slot: content id} (the
    ledger); content_ids: {content id: (store id, variant or None)}; listed: the store's LIST ([StoreEntry]) or None;
    takes(variant): whether this Floor's store takes that variant (None: every one). Returns {'state': 'unknown' (no
    LIST) | 'clear' | 'pending', 'slots': [...]}. A slot whose store id is not known counts: it is not known to be there."""
    if listed is None:
        return {'state': 'unknown', 'slots': []}
    pending = []
    for slot, content in sorted((inventory or {}).items()):
        if not isinstance(slot, int) or not 1 <= slot <= LAST_SLOT:
            continue
        known = (content_ids or {}).get(content)
        if known is not None:
            cid, variant = known
            if variant is None or (takes is not None and not takes(variant)):
                continue                                # (no capture the store takes: nothing to move)
            if fls.holds(listed, slot, cid, variant):
                continue
        pending.append(slot)
    return {'state': 'pending' if pending else 'clear', 'slots': pending}


def migration_slots(library, takes, listed):
    """The store numbers the Lite migration still needs, each with the store id of the capture that goes there:
    {slot: store id (16 bytes) or None (not known)}. They are the User IR slots whose Lite capture this Floor's store
    takes (takes(variant)) but does not hold at the same number (detect's pending), from the library's record of the IR
    slots (those shown from memory too) and of their store ids. A capture sent to the store otherwise (Put on Floor, Put
    on block) keeps off them, so each IR-slot capture can still go to the number of its own slot; the capture of such a
    slot itself goes to that number (floor_capture_store.fresh_number). listed: the store's LIST ([StoreEntry]; None:
    as if empty, which gives every such slot). {} when nothing can be read."""
    try:
        inventory = library.slot_contents(remembered=True)
        ids = library.content_store_ids() or {}
    except Exception:
        return {}
    found = {}
    for slot in detect(inventory, ids, listed if listed is not None else [], takes)['slots']:
        cid = (ids.get(inventory.get(slot)) or (None, None))[0]
        found[slot] = bytes(cid) if isinstance(cid, (bytes, bytearray)) and len(cid) == 16 else None
    return found


def own_numbers(library, kept, taken):
    """{store key ("<identity>:<variant>"): number} of the library's Lite captures that are themselves waiting in an IR
    slot for the migration (kept: migration_slots) and whose number is free (not in taken): a send of one goes there
    (floor_capture_store.fresh_number), so the library card and the Workbench show that number for it. {} when unknown."""
    try:
        known = library._lite_contents()
    except Exception:
        return {}
    found = {}
    for number, cid in sorted((kept or {}).items()) if isinstance(kept, dict) else ():
        who = known.get(cid) if cid is not None else None
        if who is not None and number not in taken:
            found.setdefault(f'{who[0]}:{who[1] or "original"}', number)
    return found


def migration_numbers(library, firmware, listed):
    """migration_slots on this Floor (the variants its store takes and its build offers): {slot: store id or None}."""
    def takes(variant):
        return floor_firmware.lite_store_status(firmware, variant)[0] == 'ready'
    return migration_slots(library, takes, listed)


class _Stop(Exception):
    """The move stopped before anything was sent, with the words to show."""


class LiteMigration:
    """The migration's state for one launch, for the Workbench (view / act). library: nam_library.Library; live:
    floor_store_live.LiveStore; firmware: this launch's Floor answer. session(): this start's store session (its LIST);
    payloads(): {content id: exported WAV} (FloorInventoryService.payload_wavs); names(): {IR slot: name as HX Edit lists
    it}; check_slots(): Check Floor slots (False: it could not be started); slot_total(): how many permanent IR slots hold
    something (the check's "of N"; None: not known); changed(): the page is drawn again. background False: Review and Move run on
    the caller's thread (tests). folder: the Migration folder (default: beside the library, where content_store_ids reads
    the mapping)."""

    def __init__(self, library, live, firmware, *, session=None, payloads=None, names=None, check_slots=None,
                 changed=None, folder=None, background=True, slot_total=None):
        self.library, self.live, self.firmware = library, live, firmware
        self.session = session or (lambda: None)
        self.payloads = payloads or dict
        self.names = names or dict
        self.check_slots, self.changed_callback, self.background = check_slots, changed, background
        self.slot_total = slot_total or (lambda: None)
        self.folder = Path(folder) if folder else Path(library.folder).parent / 'Migration'
        self.lock = threading.RLock()
        self.dismissed = False              # Not now: for this launch
        self.state = 'idle'                 # idle | checking | reading | review | moving | done
        self.checking = None                # {checked, of, paused}: Check Floor slots asked from the Review, under way
        self._check_started = False         # (its first status seen: a reset after it ends the wait)
        self.stopping = False               # Stop: asked during a Move, the sends end after the capture in hand
        self.plan = None                    # floor_lite_migration.Plan (Review's, then the run's)
        self.slots = {}                     # {IR slot: (name, payload)} the plan was made from
        self.unread = []                    # [{slot, why}]: not planned
        self.lines, self.progress, self.error, self.note = [], None, None, None
        self._decoded = {}                  # {content id: payload or None}: an exported WAV read once

    # --- what this launch knows -----------------------------------------------------------------------------------------

    def _listed(self):
        if self.live is not None:
            return self.live.listing(self.session())[0]
        return getattr(self.session(), 'listed', None)

    def _exported(self):
        """{content id: payload} of the slots read back this launch (each WAV read once)."""
        found = {}
        try:
            wavs = self.payloads() or {}
        except Exception:
            wavs = {}
        for content, raw in wavs.items():
            if content not in self._decoded:
                self._decoded[content] = payload_of(raw, content)
            if self._decoded[content] is not None:
                found[content] = self._decoded[content]
        return found

    def known_ids(self):
        """{content id: (store id, variant or None)}: the library's, then the bytes read back this launch."""
        try:
            ids = dict(self.library.content_store_ids())
        except Exception:
            ids = {}
        checked = {content: (fls.lite_cid(data), fls.variant_of(data)) for content, data in self._exported().items()}
        ids.update(checked)
        try:
            self.library.note_checked_ids(checked)          # (the Clear guard judges a slot read back on its own bytes)
        except Exception:
            pass
        return ids

    def _takes(self, variant):
        return floor_firmware.lite_store_status(self.firmware, variant)[0] == 'ready'

    def payload_for(self, content):
        """The payload with this content id, from any source checked against it (module text), or None."""
        data = self._exported().get(content)
        if data is not None:
            return data
        try:
            copy = self.folder / f'{content}.ir'
            if copy.is_file():
                data = copy.read_bytes()
                if len(data) == fls.LITE_PLEN and fls.content_id(data) == content:
                    return data
        except OSError:
            pass
        candidates = [Path(self.library.folder) / f'{content}.wav']
        try:
            for found, (identity, key) in self.library.version_payloads().items():
                if found == content:
                    candidates.append(self.library.version_path(identity, key))
        except Exception:
            pass
        for path in candidates:
            try:
                if path.is_file():
                    data = payload_of(path.read_bytes(), content)
                    if data is not None:
                        return data
            except OSError:
                continue
        return None

    # --- the page -------------------------------------------------------------------------------------------------------

    def view(self):
        """What the Workbench draws (None on a Floor whose store does not hold Lite captures)."""
        if not floor_firmware.lite_store(self.firmware):
            return None
        try:
            inventory = self.library.slot_contents(remembered=True)
        except Exception:
            inventory = {}
        found = detect(inventory, self.known_ids(), self._listed(), self._takes)
        with self.lock:
            rows = [self._row(row) for row in self.plan.rows] if self.plan is not None else []
            return {'known': found['state'] != 'unknown', 'pending': found['slots'], 'count': len(found['slots']),
                    'dismissed': self.dismissed, 'state': self.state, 'rows': rows, 'unread': list(self.unread),
                    'sends': sum(row['action'] == 'send' for row in rows), 'folder': str(self.folder),
                    'lines': list(self.lines), 'progress': dict(self.progress) if self.progress else None,
                    'clear': [row['slot'] for row in rows if row['result'] == 'verified'],
                    'summary': self._summary(rows), 'error': self.error, 'note': self.note,
                    'stopping': self.state == 'moving' and self.stopping,
                    'checking': dict(self.checking) if self.state == 'checking' and self.checking else None}

    @staticmethod
    def _row(row):
        return {'slot': row.slot, 'name': row.library_name or row.name, 'kind': fls.VARIANT_NAMES.get(row.variant, '?'),
                'action': row.action, 'to': row.slot if row.action in ('send', 'done') else None, 'why': row.why,
                'result': row.result}

    def _summary(self, rows):
        if self.state == 'done':
            moved = sum(r['action'] == 'send' and r['result'] == 'verified' for r in rows)
            there = sum(r['action'] == 'done' and r['result'] == 'verified' for r in rows)
            failed = sum(r['result'].startswith('failed') for r in rows)
            left = sum(r['result'].startswith('not sent') for r in rows)
            unsure = sum(r['result'].startswith('stored, not verified') for r in rows)
            parts = [f'{moved} moved and verified', f'{there} already there']
            parts += [f'{failed} failed'] if failed else []
            parts += [f'{left} not sent'] if left else []
            parts += [f'{unsure} sent, not verified'] if unsure else []
        else:
            parts = [f'{sum(r["action"] == "send" for r in rows)} to move',
                     f'{sum(r["action"] == "done" for r in rows)} already in the store']
        blocked = sum(r['action'] == 'blocked' for r in rows)
        parts += [f'{blocked} blocked'] if blocked else []
        parts += [f'{len(self.unread)} to read back first'] if self.unread else []
        return ', '.join(parts)

    def _changed(self):
        if self.changed_callback is not None:
            try:
                self.changed_callback()
            except Exception:
                pass

    def act(self, do):
        """The page's command (checked): review, notNow, move, close, check. Nothing is sent but by 'move', and that only
        after a Review whose plan has something to send."""
        with self.lock:
            if do == 'notNow':
                self.dismissed = True
            elif do == 'review':
                if self.state in ('checking', 'reading', 'moving'):
                    return
                self.state, self.error, self.note, self.lines, self.progress = 'reading', None, None, [], None
                self._run(self._review)
            elif do == 'move':
                if self.state != 'review' or self.plan is None or not self.plan.sends():
                    return
                self.state, self.error, self.lines, self.stopping = 'moving', None, [], False
                self.progress = {'done': 0, 'of': len(self.plan.sends())}
                self._run(self._move)
            elif do == 'stop':
                if self.state != 'moving' or self.stopping:
                    return
                self.stopping = True                # (asked before the next send: the capture in hand is finished)
            elif do == 'close':
                if self.state not in ('checking', 'review', 'done'):
                    return
                # (from checking: stops waiting; the check itself goes on in HX Edit)
                self.checking = None
                if self.state == 'done' and not any(row.result.startswith(('not sent', 'failed'))
                                                    for row in (self.plan.rows if self.plan is not None else ())):
                    self.dismissed = True           # (a whole run: what is left is said in the Floor slots view)
                # (a run that stopped or failed part way keeps the banner, so its Review takes up the rest this launch)
                self.state, self.plan, self.slots, self.unread = 'idle', None, {}, []
                self.lines, self.progress, self.error, self.note = [], None, None, None
            elif do == 'check':
                if self.state in ('checking', 'reading', 'moving'):
                    return
                try:
                    started = self.check_slots() is not False if self.check_slots is not None else False
                except Exception:
                    started = False
                self.plan, self.slots, self.lines, self.progress, self.note = None, {}, [], None, None
                if not started:                     # (the slots still to read stay listed: Check Floor slots again)
                    self.state, self.error = 'review', CHECK_FAILED.format(why='it could not be started')
                else:
                    try:
                        total = self.slot_total()
                    except Exception:
                        total = None
                    self.state, self.error = 'checking', None
                    self.checking = {'checked': 0, 'of': total if isinstance(total, int) and total > 0 else None,
                                     'paused': False}
                    self._check_started = False
            else:
                return
        self._changed()

    def slot_status(self, value):
        """The slot checker's status (the page's automaticSlotStatus: state, checked), while a Check Floor slots asked from
        the Review is under way: its progress; when it ends, the Review again from what it read; when it fails, nothing is
        planned from the slots (the Review says why). Ignored otherwise."""
        state = value.get('state') if isinstance(value, dict) else None
        checked = value.get('checked') if isinstance(value, dict) else None
        with self.lock:
            if self.state != 'checking' or not isinstance(state, str):
                return
            if state in CHECK_DONE:
                self.checking = None
                self.state, self.error, self.note, self.lines, self.progress = 'reading', None, None, [], None
                self._run(self._review)
            elif state in CHECK_FAILURES or (state == CHECK_RESET and self._check_started):
                # (nothing planned; the slots still to read stay listed, so Check Floor slots is offered again)
                self.state, self.checking, self.plan, self.slots = 'review', None, None, {}
                self.error = CHECK_FAILED.format(why=CHECK_FAILURES.get(state, 'the slot check was reset by HX Edit'))
            elif state == CHECK_RESET:
                return                              # (from before this check started)
            else:
                self._check_started = True
                if type(checked) is int and checked >= 0:
                    self.checking['checked'] = checked
                    if self.checking['of'] is not None and checked > self.checking['of']:
                        self.checking['of'] = checked
                self.checking['paused'] = state in CHECK_PAUSED
        self._changed()

    def _run(self, work):
        if not self.background:
            work()
            return
        threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True).start()

    # --- Review and Move ------------------------------------------------------------------------------------------------

    def _gather(self):
        """{IR slot: (name, payload)} of the slots read back with their bytes, and [{slot, why}] of the others."""
        read = self.library.slot_contents()
        every = self.library.slot_contents(remembered=True)
        try:
            remembered = self.library.remembered_slots()
        except Exception:
            remembered = set(every)                 # (not known: the words that ask for a check either way)
        try:
            names = self.names() or {}
        except Exception:
            names = {}
        slots, unread = {}, []
        for slot, content in sorted(every.items()):
            if not 1 <= slot <= LAST_SLOT:
                continue
            if slot not in read:
                unread.append({'slot': slot, 'why': NOT_READ if slot in remembered else NOT_HELD})
                continue
            data = self.payload_for(content)
            if data is None:
                unread.append({'slot': slot, 'why': NOT_KEPT})
                continue
            slots[slot] = (str(names.get(slot) or f'IR {slot}'), data)
        return slots, unread

    def _plan(self, slots, unread, listed, amps_at=None):
        if amps_at is None:                         # (a version Floor: the amps' numbers as last read through HX Edit)
            amps_at = set(getattr(self.live, 'summary', None) or ()) if getattr(self.firmware.store, 'amps', False) else ()
        return mig.plan(slots, listed, store=self.firmware.store, firmware=self.firmware, library=self.library,
                        unreadable=[u['slot'] for u in unread], move_fulls=False, amps_at=amps_at)

    def _review(self):
        note = None
        try:
            if self.live is not None:               # (the LIST read again, nothing sent)
                _, why = self.live.run_job(self.firmware, lambda client: None, writes=False)
                if why:
                    note = f'The store was not read again ({why}): the plan uses its last list.'
            listed = self._listed()
            slots, unread = self._gather()
            with self.lock:
                self.note = note
                if listed is None:
                    self.plan, self.slots, self.unread = None, {}, unread
                    self.error = 'The store\'s list could not be read: read the Floor\'s store, then Review again.'
                else:
                    self.plan, self.slots, self.unread = self._plan(slots, unread, listed), slots, unread
                self.state = 'review'
        except Exception as error:
            with self.lock:
                self.state, self.error = 'review', f'The plan could not be made ({type(error).__name__}: {error}).'
        self._changed()

    def _say(self, line):
        with self.lock:
            self.lines.append(str(line))
            if str(line).startswith('IR ') and self.progress is not None:
                self.progress['done'] = min(self.progress['done'] + 1, self.progress['of'])
        try:
            self.live.pause(True)                   # (Unbound's own slot reads keep waiting while the run goes on)
        except Exception:
            pass
        self._changed()

    def _still(self, slots, unread):
        """The Review's slots whose read still holds the same payload (the ledger now), and the others added to unread:
        a slot changed after the Review is not sent with the Review's bytes."""
        try:
            now = self.library.slot_contents()
        except Exception:
            now = {}
        kept, unread = {}, list(unread)
        for slot, (name, data) in sorted(slots.items()):
            if now.get(slot) == fls.content_id(data):
                kept[slot] = (name, data)
            else:
                unread.append({'slot': slot, 'why': CHANGED})
        return kept, sorted(unread, key=lambda u: u['slot'])

    def _move(self):
        slots = dict(self.slots)
        unread = list(self.unread)

        def work(client):
            nonlocal slots, unread
            slots, unread = self._still(slots, unread)
            with self.lock:
                self.slots, self.unread = slots, unread
            listed = client.list()
            if not listed.ok:
                raise _Stop(f'Nothing was sent: the store\'s list could not be read ({listed.message or listed.status}).')
            amps_at = ()
            if getattr(client.store, 'amps', False):     # (one amp, one number: never onto a number holding an amp)
                summary = client.summary()
                if not summary.ok or not isinstance(summary.data, dict):
                    raise _Stop('Nothing was sent: which numbers hold an amp could not be read '
                                f'({summary.message or summary.status}).')
                amps_at = set(summary.data)
            result = self._plan(slots, unread, listed.data, amps_at)
            if result.moves:                        # (never: move_fulls=False)
                raise _Stop('Nothing was sent: the plan would move a Full.')
            with self.lock:
                self.plan, self.progress = result, {'done': 0, 'of': len(result.sends())}
            self._changed()
            if not result.sends():
                return result
            return mig.migrate(result, client, slots, folder=self.folder, library=self.library, say=self._say,
                               halt=lambda: STOPPED if self.stopping else None)
        try:
            value, why = self.live.run_job(self.firmware, work)
        except _Stop as stop:
            value, why = None, str(stop)
        except Exception as error:
            value, why = None, f'Stopped ({type(error).__name__}: {error}). Review again to see what is in the store.'
        with self.lock:
            if value is None:
                self.state = 'review'
                self.error = why if why.startswith(('Nothing was sent', 'Stopped')) else f'Nothing was sent: {why}.'
            else:
                self.plan, self.state = value, 'done'
                if any(row.result == 'verified' for row in value.rows):
                    self.lines.append(CLEAR_WORDS)
        self._changed()
