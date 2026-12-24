"""Move NAM Lite captures from the Floor's User IR slots into its capture store, on the PC (HX Edit Unbound's migration).

On a Floor whose store holds Lite captures (its 0x4f store table lists the Lite kinds: floor_firmware.lite_store), a
Lite block's Model N plays store number N, no longer User IR slot N. Each capture therefore keeps its number: the
payload in IR slot N goes to store number N (BEGIN with that number), so no preset, snapshot or controller value
changes. A Full capture already at such a number is moved to a free number first (READ, a copy on this PC, DELETE, sent
again at the new number, checked); presets with a NAM Full block on its old number then need the new one (said in the
plan and the result). This PC records which IR slots each preset opened in the editor uses (floor-memory.json), not
which Full numbers: the plan and the result name the presets known to use the old number, for you to check each
for a NAM Full block, and say that others may exist. After the run the library's records are brought in line with the
store's LIST (the moved Full's number, the Lites sent), so the editor shows the new numbers at its next start.

The payload read back from an IR slot is the store file as it is (floor_lite_store): no .nam, no converter.

Steps (each only after the one before checked out):
  1. read every IR slot's payload (nam_inventory.read_payloads) and the store's LIST
  2. plan: one row per slot (send, already there, or blocked with the reason), the Full moves; dry-run stops here
  3. a copy of every payload (and every moved Full) in the Migration folder, before anything is written
  4. the Full moves, then the sends, one at a time (a locked / busy / full store stops the rest). A Full that fails to
     go to its new number after its DELETE is put back at its old number by itself (the write gate re-armed first); one
     that cannot be put back is said loudly with its copy, and `--restore <copy>` puts it back later
  5. verify: the LIST shows each capture at its number with its id, kind and CRC; deep: READ compared byte for byte
  6. clear the IR slots: only verified rows, only after a second explicit confirmation, through a clear seam. No wire
     command for clearing a User IR slot is known outside HX Edit (its own Librarian::clearIrSlots), so the command-line
     tool has none: it lists the slots to clear in HX Edit Unbound (Floor slots, Clear). There a slot in use is refused,
     and on this Floor an old Lite capture in an IR slot is cleared only when the store's last LIST shows the same
     capture (store id and kind) at that number; otherwise the Clear says "not in the store yet" (workbench
     checked_clear, old_lites_in_store: the capture's store id from the library or this tool's mapping, lite-to-store.json).
The mapping (lite-to-store.json) is written after each row, so a run that stopped can be run again: rows already
stored are found by the LIST and skipped.

IR slot 128 is the editor's preview slot: never a capture of the user's, never moved.
"""

import argparse
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import sys
import time

import floor_firmware
import floor_lite_store as fls
import user_data
from floor_store_contract import KIND_FULL, VARIANTS

FOLDER = user_data.folder() / 'Migration'       # (the editor's own folder, user_data.py: the same one on Windows)
MAPPING = 'lite-to-store.json'
PREVIEW_SLOT = 128                      # tone_view.js AUDITION_SLOT
STOPPING = ('locked', 'busy', 'time-cap', 'full', 'no-store', 'not-mounted')
CLEAR_WORD = 'FREE'
PRIME_TIMEOUT = 60                      # seconds for naming the library's captures (floor_inventory.prime_library)
# A row a Full is in the way of, when Fulls are not moved (HX Edit Unbound's own migration never moves one)
FULL_IN_THE_WAY = ('Model {n} holds the Full capture "{name}": HX Edit Unbound does not move a Full. Move it with the '
                   'command-line tool floor_lite_migration.py (HX Edit closed; --dry-run first), which can')


@dataclass
class Row:
    """One User IR slot holding a NAM payload. action: send, done (already stored there), skip, blocked."""
    slot: int
    name: str
    variant: str = None
    content: str = ''
    cid: str = ''                       # 32 hex digits
    action: str = 'send'
    why: str = ''
    identity: str = None                # the library capture it is, when this PC knows it
    library_name: str = None
    result: str = ''                    # stored, verified, failed: ..., not sent: ...
    cleared: bool = False


@dataclass
class FullMove:
    """A Full capture at a number a Lite needs: moved to `to` before that Lite is sent."""
    idx: int
    to: int
    cid: str
    name: str
    crc: int = None
    result: str = ''
    presets: list = field(default_factory=list)    # the presets this PC saw using the old number (floor-memory.json)


@dataclass
class Plan:
    rows: list = field(default_factory=list)
    moves: list = field(default_factory=list)
    used_after: int = 0
    capacity: int = 128
    unreadable: list = field(default_factory=list)    # IR slots that could not be read: no Full is moved onto their numbers

    def sends(self):
        return [row for row in self.rows if row.action == 'send']


def _library_names(library):
    if library is None:
        return {}
    try:
        return library.payload_metadata()
    except Exception:
        return {}


AMP_IN_THE_WAY = ('number {n} holds an amp (one amp, one number): change that amp\'s number in the NAM library, '
                  'or set presets that use Model {n} to another number')


def plan(slots, listing, *, store=None, firmware=None, library=None, unreadable=None, presets=None, move_fulls=True,
         amps_at=()):
    """The plan for {slot: (name, payload)} against the store's LIST ([StoreEntry]). store: floor_firmware.FloorStore
    (its numbers); firmware: this Floor's profile (a variant whose block it lacks is blocked); library: names.
    unreadable: the IR slots that could not be read (default: slots.unreadable, nam_inventory.Payloads): said in the plan,
    and no Full is moved onto their numbers (one may hold a Lite that needs its number). presets: floor-memory.json's
    record ([[setlist, preset, name, slots]], FloorMemory.presets): a moved Full names those known to use its number.
    move_fulls False (HX Edit Unbound's migration, lite_migration_ui): no Full is ever moved; a row whose number holds a
    Full is blocked with the Full's name and this tool named (FULL_IN_THE_WAY), and the plan has no moves.
    amps_at: on a Floor whose store has the version region, the numbers SUMMARY says hold an amp's versions: a row whose
    number is one of them is blocked (AMP_IN_THE_WAY), and no Full moves onto one."""
    lo, hi = (store.lo, store.hi) if store is not None else (1, 128)
    by_idx = {e.idx: e for e in listing}
    by_cid = {(e.cid, e.kind): e for e in listing}
    known = _library_names(library)
    result = Plan(capacity=hi - lo + 1)
    if unreadable is None:
        unreadable = getattr(slots, 'unreadable', ())
    result.unreadable = sorted({slot for slot in unreadable if isinstance(slot, int) and slot != PREVIEW_SLOT})
    wanted = {slot for slot in slots if slot != PREVIEW_SLOT}
    for slot in sorted(slots):
        name, payload = slots[slot]
        variant = fls.variant_of(payload)
        row = Row(slot=slot, name=str(name or ''), variant=variant)
        if isinstance(payload, (bytes, bytearray)) and len(payload) == fls.LITE_PLEN:
            row.content, row.cid = fls.content_id(payload), fls.lite_cid(payload).hex()
            meta = known.get(row.content) or {}
            row.identity, row.library_name = meta.get('id'), meta.get('name')
        result.rows.append(row)
        if slot == PREVIEW_SLOT:
            row.action, row.why = 'skip', 'the editor\'s preview slot (not moved)'
            continue
        if not lo <= slot <= hi:
            row.action, row.why = 'blocked', f'the store has no number {slot}'
            continue
        try:
            fls.check_payload(payload, variant if variant else 'original')
        except fls.LiteStoreError as error:
            row.action, row.why = 'blocked', f'not a capture the store takes: {error}'
            continue
        if firmware is not None:
            state, words = floor_firmware.lite_store_status(firmware, variant)
            if state != 'ready':
                row.action, row.why = 'blocked', words or state
                continue
        kind = VARIANTS[variant][0]
        twin = next((r for r in result.rows[:-1] if r.cid == row.cid and r.action in ('send', 'done')), None)
        if twin is not None:                                # (the store refuses a capture stored at another number: -67)
            row.action, row.why = 'blocked', (f'same capture as IR {twin.slot}: set presets that use Model {slot} to '
                                              f'Model {twin.slot}')
            continue
        same = by_cid.get((bytes.fromhex(row.cid), kind))
        there = by_idx.get(slot)
        if same is not None and same.idx == slot and same.state == 'ok':
            row.action, row.why = 'done', 'already in the store at its number'
        elif same is not None and same.idx == slot:
            # (its copy there is damaged or to re-send: never counted as moved, and the migration does not replace it)
            row.action, row.why = 'blocked', (f'Model {slot} holds this capture, but {same.state}: re-send it from the '
                                              'library or remove it, then run the migration again')
        elif same is not None:
            row.action, row.why = 'blocked', (f'already in the store at Model {same.idx}: set presets that use Model '
                                              f'{slot} to Model {same.idx}')
        elif slot in set(amps_at or ()):
            row.action, row.why = 'blocked', AMP_IN_THE_WAY.format(n=slot)
        elif there is None:
            row.action = 'send'
        elif there.kind == KIND_FULL and there.state == 'ok':
            result.moves.append(FullMove(idx=slot, to=0, cid=there.cid.hex(), name=there.name, crc=there.crc))
        elif there.kind == KIND_FULL:
            row.action, row.why = 'blocked', (f'Model {slot} holds a Full capture that cannot be moved as it is '
                                              f'({there.state}): re-send or remove it first')
        else:
            row.action, row.why = 'blocked', f'Model {slot} holds another capture ({fls.kind_name(there.kind, there.layers)})'
    if not move_fulls:                                  # (the editor's migration: a Full stays where it is)
        for move in result.moves:
            row = next(r for r in result.rows if r.slot == move.idx)
            row.action, row.why = 'blocked', FULL_IN_THE_WAY.format(n=move.idx, name=move.name)
        result.moves = []
    # the Full moves: to the lowest number that is free and that no IR slot's capture needs
    taken = set(by_idx) | wanted | set(result.unreadable) | set(amps_at or ())
    for move in result.moves:
        free = next((n for n in range(lo, hi + 1) if n not in taken), None)
        row = next(r for r in result.rows if r.slot == move.idx)
        if free is None:
            row.action, row.why = 'blocked', f'no free number to move the Full at Model {move.idx} to (store full)'
            move.to = None
            continue
        taken.add(free)
        move.to = free
        move.presets = presets_using(presets, move.idx)
        row.why = f'the Full "{move.name}" moves from Model {move.idx} to Model {free} first'
    result.moves = [move for move in result.moves if move.to]
    result.used_after = len(set(by_idx) | {row.slot for row in result.rows if row.action in ('send', 'done')}
                            | {move.to for move in result.moves})
    return result


def presets_using(presets, number):
    """The presets of floor-memory.json's record ([[setlist, preset, name, slots]]) seen using this number, as words:
    'setlist 1, preset 004 "Clean"' (the setlist and preset as the Floor counts them from 0, the preset in three digits
    as the Workbench shows it)."""
    found = []
    for item in presets or ():
        try:
            setlist, preset, name, used = item
        except (TypeError, ValueError):
            continue
        if isinstance(used, (list, tuple, set)) and number in used:
            found.append(f'setlist {setlist}, preset {int(preset):03d} "{name}"')
    return found


def full_preset_lines(move):
    """What to do for a moved Full's presets (the plan and the result): the presets this PC saw using its old
    number, each to check for a NAM Full block, and that presets not opened in this editor are not known."""
    head = (f'  Set every NAM Full block on Model {move.idx} to Model {move.to}. This PC records the IR slots of the '
            f'presets opened in HX Edit Unbound, not their Full blocks: check ')
    if move.presets:
        return [head + f'these presets seen using number {move.idx} (a Lite or IR block there keeps it), and any other '
                       'with a NAM Full block:'] + [f'    {words}' for words in move.presets]
    return [head + f'every preset with a NAM Full block (none opened here was seen using number {move.idx}).']


def describe(result):
    """The plan as lines of text (the dry run prints these)."""
    names = {'send': 'send', 'done': 'already there', 'skip': 'skip', 'blocked': 'BLOCKED'}
    lines = [f'{"IR":>3}  {"to":>5}  {"kind":<10}  {"action":<13}  name / why']
    for row in result.rows:
        kind = fls.VARIANT_NAMES.get(row.variant, '?')
        target = f'M{row.slot}' if row.action in ('send', 'done') else '-'
        label = row.library_name or row.name
        lines.append(f'{row.slot:>3}  {target:>5}  {kind:<10}  {names[row.action]:<13}  {label}'
                     + (f'  ({row.why})' if row.why else ''))
    for move in result.moves:
        lines.append(f'Full "{move.name}": Model {move.idx} -> Model {move.to}. Presets with a NAM Full block on '
                     f'Model {move.idx} must be set to {move.to}.')
        lines.extend(full_preset_lines(move))
    if result.unreadable:
        lines.append('IR slots that could not be read: ' + ', '.join(str(slot) for slot in result.unreadable)
                     + '. What they hold is not known: no Full is moved onto those numbers. Run it again to read them.')
    sends = len(result.sends())
    blocked = sum(row.action == 'blocked' for row in result.rows)
    lines.append(f'{sends} to send, {len(result.moves)} Full to move, {blocked} blocked; store after: '
                 f'{result.used_after} of {result.capacity} used.')
    return lines


MAPPING_TRIES, MAPPING_WAIT = 20, 0.05     # a file just written may be held a moment on Windows (a scanner): tried again


def _earlier(path):
    """The rows and Full moves an earlier run wrote to lite-to-store.json ([], [] when there is none), or None when there
    is one that cannot be read: held by another program for longer than the write waits (tried again as the write is), or
    not a record this tool wrote. That one is left as it is: overwriting it with this run's rows would lose the rest."""
    for attempt in range(MAPPING_TRIES):
        try:
            text = path.read_text(encoding='utf-8')
            break
        except FileNotFoundError:
            return [], []
        except OSError:
            if attempt + 1 < MAPPING_TRIES:
                time.sleep(MAPPING_WAIT)
    else:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    rows, moves = data.get('rows'), data.get('moves')
    return ([r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else [],
            [m for m in moves if isinstance(m, dict)] if isinstance(moves, list) else [])


def _write_mapping(folder, result):
    """lite-to-store.json as the run stands (each write has every row, so a write that failed is made good by the next),
    merged with what earlier runs wrote: their rows for a payload this run has no row for, and their Full moves (the name
    restore puts back) other than this run's. So a later run that reads fewer slots (the editor's Move reads only the
    slots read back that launch) does not lose what an earlier one found. Returns whether it was written; a file held by
    another program is tried again for about a second first, and an earlier record that cannot be read is not
    overwritten (False)."""
    path = Path(folder) / MAPPING
    rows, moves = [asdict(row) for row in result.rows], [asdict(move) for move in result.moves]
    earlier = _earlier(path)
    if earlier is None:
        return False
    earlier_rows, earlier_moves = earlier
    contents = {row['content'] for row in rows if row['content']}
    kept_moves = {(move['cid'], move['idx']) for move in moves}
    data = {'written': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'rows': [r for r in earlier_rows if r.get('content') and r.get('content') not in contents] + rows,
            'moves': [m for m in earlier_moves if (m.get('cid'), m.get('idx')) not in kept_moves] + moves}
    temporary = path.with_name(path.name + '.part')
    for attempt in range(MAPPING_TRIES):
        try:
            temporary.write_text(json.dumps(data, indent=1), encoding='utf-8')
            temporary.replace(path)
            return True
        except PermissionError:
            if attempt + 1 < MAPPING_TRIES:
                time.sleep(MAPPING_WAIT)
    return False


def _save(folder, name, data):
    path = Path(folder) / name
    if not path.is_file() or path.read_bytes() != data:
        path.write_bytes(data)
    return path


def migrate(result, client, slots, *, folder=FOLDER, deep_verify=False, confirm_clear=None, clear=None, say=print,
            library=None, halt=None):
    """Carry out a plan (steps 3 to 6 of the module text) with a StoreClient (its store: client.store). confirm_clear(slots)
    -> True only on the user's second, explicit yes; clear(slots) clears User IR slots (None: no way to clear them here,
    the slots are said instead). Returns the plan with each row's and move's result. Never sends anything for a row
    that is not 'send'. library: this PC's NAM library, brought in line with the store's LIST at the end (the moved Full's
    number, the Lites sent: nam_library.reconcile_floor_list, nothing queued by it). halt() -> why the sends stop here
    (the editor's Stop), or None: asked before each send, so the capture in hand is finished first; the rest are 'not sent'
    and the next run takes them up."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for row in result.rows:                                 # step 3: the copies, before any write
        name, payload = slots[row.slot]
        if row.content:
            _save(folder, f'{row.content}.ir', bytes(payload))
    _write_mapping(folder, result)
    stop = _not_ready(client)                               # (nothing is written to a store that is not ready: right after a
    if stop:                                                # firmware install the Floor waits two minutes before writes)
        say(f'Nothing sent: {stop}')
    for move in result.moves:                               # step 4a: the Full moves
        row = next(r for r in result.rows if r.slot == move.idx)
        if stop:
            move.result = row.result = f'not done: {stop}'
            row.action = 'blocked'
            continue
        move.result = _move_full(client, move, folder)
        if not move.result.startswith('moved'):
            row.action, row.result = 'blocked', f'not sent: the Full at Model {move.idx} could not be moved'
            stop = move.result if '(stopped)' in move.result else None
        say(f'Full "{move.name}": {move.result}')
        if move.result.startswith('moved'):
            for line in full_preset_lines(move):
                say(line)
        _write_mapping(folder, result)
    for row in result.sends():                              # step 4b: the sends
        if not stop and halt is not None:
            stop = halt() or None
        if stop:
            row.result = f'not sent: {stop}'
            continue
        raw, meta = fls.store_file(slots[row.slot][1], row.variant, row.library_name or row.name)
        sent = client.upload(raw, meta, at=row.slot)
        if sent.ok and sent.idx == row.slot:
            row.result = 'stored'
        else:
            row.result = f'failed: {sent.message or sent.status}'
            if sent.status in STOPPING:
                stop = sent.message or sent.status
        say(f'IR {row.slot} -> Model {row.slot}: {row.result}')
        _write_mapping(folder, result)
    listed = _verify(result, client, slots, deep_verify)    # step 5
    _write_mapping(folder, result)
    if library is not None and listed is not None:          # (the library's records: the Full's new number, the Lites)
        try:
            library.reconcile_floor_list(listed, requeue=False)
        except Exception as error:
            say(f'The library on this PC was not updated ({type(error).__name__}): it reads the Floor\'s store at the next '
                'start of HX Edit Unbound.')
    ready = [row.slot for row in result.rows if row.result == 'verified']
    if ready:                                               # step 6: only verified rows, only on a second yes
        if clear is None:
            say('Verified in the store. To free their IR slots, clear these in HX Edit Unbound (Floor slots, Clear): '
                + ', '.join(str(slot) for slot in ready))
        elif confirm_clear is not None and confirm_clear(ready):
            cleared = clear(ready) or ready
            for row in result.rows:
                if row.slot in cleared and row.result == 'verified':
                    row.cleared = True
            say('IR slots cleared: ' + ', '.join(str(slot) for slot in sorted(cleared)))
        else:
            say('IR slots kept (not confirmed).')
    if not _write_mapping(folder, result):
        say(f'The record of this run ({Path(folder) / MAPPING}) could not be written: the record there could not be read '
            'or replaced (another program held it, or it is not one this tool wrote), so it was left as it is. The '
            'captures sent are in the store; run it again to write the record.')
    return result


def _move_full(client, move, folder):
    """One Full moved from move.idx to move.to: READ (checked against its CRC), a copy on this PC, DELETE, the upload at
    move.to. From the DELETE on, any failure puts the Full back at its old number by itself (_put_back). Returns the
    words of how it went ('moved ...' on success; '(stopped)' in them: nothing more is to be written this run)."""
    store = client.store
    cid = bytes.fromhex(move.cid)
    got = client.read(move.idx)
    if not got.ok:
        return f'not moved: could not read it ({got.message or got.status})'
    saved = _save(folder, f'full-{move.cid}-{move.idx}.raw', got.data)
    why = _not_ready(client)                                # (again just before the DELETE: never off the Floor, then busy)
    if why:
        return f'not moved: {why} (stopped)'
    meta = {'layout': store.layout, 'vmap': store.vmap, 'cid': cid, 'name': move.name, 'kind': KIND_FULL}
    gone = client.delete(cid, move.idx, kind=KIND_FULL)
    if gone.ok and gone.status == 'absent':
        return f'not moved: could not remove it from Model {move.idx}'
    if not gone.ok:                                         # (a DELETE whose reply was lost may have run: the LIST says)
        where = _full_at(client, cid)
        if where is False:
            return (f'NOT KNOWN WHETHER IT IS ON THE FLOOR: the DELETE at Model {move.idx} did not answer '
                    f'({gone.message or gone.status}) and the store\'s list could not be read. Its copy: {saved}. If the '
                    f'Floor no longer lists it, put it back with: python floor_lite_migration.py --restore "{saved}" (stopped)')
        if where is not None:
            stopped = ' (stopped)' if gone.status in STOPPING else ''
            return f'not moved: could not remove it from Model {move.idx}{stopped}'
        # (it is gone: the DELETE ran and only its reply was lost. The move goes on, with its way back)
    try:                                                    # (off the Floor from here until it is stored again)
        sent = client.upload(got.data, meta, at=move.to)
    except Exception as error:                              # (StoreClient answers, never raises: any other client may)
        sent = _Failed(f'{type(error).__name__}: {error}')
    if sent.ok and sent.idx == move.to:
        return f'moved to Model {move.to}'
    return _put_back(client, move, got.data, meta, saved, sent)


@dataclass
class _Failed:
    """A write that raised instead of answering, as a StoreResult reads."""
    message: str
    ok: bool = False
    status: str = 'failed'
    idx: int = None


def _full_at(client, cid):
    """Where the store's LIST shows this Full now: its number, None when it is not there, False when the LIST could
    not be read."""
    try:
        listed = client.list()
    except Exception:
        return False
    if not listed.ok:
        return False
    return next((e.idx for e in listed.data if e.cid == cid and e.kind in (None, KIND_FULL)), None)


def _put_back(client, move, data, meta, saved, sent):
    """The move's upload failed after the DELETE: the Full goes back at its old number. The LIST first (a lost reply may
    mean it is stored after all); then the write gate re-armed (a store that locked refused the move: StoreClient keeps
    `locked` and would send nothing more) and the upload at move.idx. When even that fails it says so loudly, with the
    copy and the command that puts it back (--restore). '(stopped)' when the store refused as a stopping store does
    (locked, busy, full) or the Full is not back where it was: nothing more is written this run."""
    why = sent.message or sent.status
    stopped = ' (stopped)' if getattr(sent, 'status', None) in STOPPING else ''
    cid = meta['cid']
    where = _full_at(client, cid)
    if where == move.to:
        return f'moved to Model {move.to}'
    if where == move.idx:
        return f'not moved (still at Model {move.idx}): {why}{stopped}'
    if isinstance(where, int) and where is not False:
        return f'not moved as planned: it is at Model {where} now, not {move.to}: {why} (stopped)'
    client.locked = False                                   # re-arm: the put-back opens the write gate afresh
    try:
        back = client.upload(data, meta, at=move.idx)
    except Exception as error:
        back = _Failed(f'{type(error).__name__}: {error}')
    if (back.ok and back.idx == move.idx) or _full_at(client, cid) == move.idx:
        return f'not moved (put back at Model {move.idx}): {why}{stopped}'
    return (f'NOT ON THE FLOOR NOW: removed from Model {move.idx}, not stored again ({why}; put back: '
            f'{back.message or back.status}). Its copy: {saved}. Put it back with: python floor_lite_migration.py '
            f'--restore "{saved}" (stopped)')


def restore(client, copy, *, folder=None, say=print, ask=None):
    """Put a Full this tool removed back on the Floor from its copy (full-<id>-<number>.raw, written before its DELETE),
    at its old number. The name comes from the mapping's move (lite-to-store.json beside it), the table ids from the
    Floor's store as it is now. Refused when the copy is not one of this tool's, the Floor already holds that Full, the
    number holds something else, or the store is not ready for writes. ask(question) -> the answer (None: no question).
    Returns 0 when the Full is on the Floor at its number afterwards (or was already there), else 1."""
    import re
    copy = Path(copy)
    found = re.fullmatch(r'full-([0-9a-f]{32})-(\d{1,3})\.raw', copy.name)
    if not found or not copy.is_file():
        say(f'Not a copy this tool made (full-<id>-<number>.raw in the Migration folder): {copy}')
        return 1
    cid, idx, data = bytes.fromhex(found.group(1)), int(found.group(2)), copy.read_bytes()
    name = 'Full capture'
    try:
        mapping = json.loads((Path(folder or copy.parent) / MAPPING).read_text(encoding='utf-8'))
        name = next(m['name'] for m in mapping.get('moves', []) if m.get('cid') == found.group(1)) or name
    except (OSError, ValueError, StopIteration, KeyError, TypeError, AttributeError):
        pass
    listed = client.list()
    if not listed.ok:
        say(f'The store\'s list could not be read: {listed.message or listed.status}. Nothing was sent.')
        return 1
    there = next((e for e in listed.data if e.cid == cid and e.kind in (None, KIND_FULL)), None)
    if there is not None:
        say(f'"{name}" is on the Floor already, at Model {there.idx}. Nothing was sent.')
        return 0
    taken = next((e for e in listed.data if e.idx == idx), None)
    if taken is not None:
        say(f'Model {idx} holds another capture now ("{taken.name}"). Nothing was sent: remove it there first.')
        return 1
    why = _not_ready(client)
    if why:
        say(f'Nothing sent: {why}')
        return 1
    if ask is not None and ask(f'Put "{name}" back at Model {idx}? Type YES: ').strip() != 'YES':
        say('Nothing sent.')
        return 1
    store = client.store
    meta = {'layout': store.layout, 'vmap': store.vmap, 'cid': cid, 'name': name, 'kind': KIND_FULL}
    sent = client.upload(data, meta, at=idx)
    if (sent.ok and sent.idx == idx) or _full_at(client, cid) == idx:
        say(f'"{name}" is back at Model {idx}.')
        return 0
    say(f'Not put back: {sent.message or sent.status}. The copy stays: {copy}')
    return 1


def _not_ready(client):
    """Why the store cannot take a write now (INFO: not mounted, the uptime wait, no answer), or None. A blank store (never
    formatted) takes the write: the Floor formats it on the first one."""
    info = client.info()
    if not info.ok:
        return info.message or info.status
    state = info.data.get('store')
    if state == 'pending':
        return 'the Floor has not read its capture store yet (just switched on): run it again in a minute'
    if state not in ('mounted', 'blank'):
        return 'the Floor\'s capture store is not mounted'
    if info.data.get('uptime_ok') == 0:
        return 'the Floor is not ready for writes yet (switched on less than two minutes ago): run it again in a minute'
    return None


def _verify(result, client, slots, deep):
    """Step 5: each stored or already-there row is 'verified' when the LIST shows its id and kind at its number, with
    the CRC of its payload; deep: READ gives the payload back byte for byte."""
    listed = client.list()
    if not listed.ok:
        for row in result.rows:
            if row.result == 'stored' or row.action == 'done':
                row.result = 'stored, not verified: the store\'s list could not be read'
        return None
    by_idx = {e.idx: e for e in listed.data}
    for row in result.rows:
        if row.result != 'stored' and row.action != 'done':
            continue
        raw, meta = fls.store_file(slots[row.slot][1], row.variant, row.name)
        entry = by_idx.get(row.slot)
        good = (entry is not None and entry.cid == meta['cid'] and entry.kind == meta['kind'] and entry.state == 'ok'
                and entry.crc in (None, meta['crc32']))
        if good and deep:
            back = client.read(row.slot)
            good = back.ok and back.data == raw
        row.result = 'verified' if good else 'stored, not verified: the store does not show it as sent'
    return listed.data


# --- the command-line tool (HX Edit closed: it opens the Floor's USB link itself) ----------------------------------------

def _tools():
    root = Path(__file__).resolve().parent
    for base in (root.parent, root.parent.parent):
        if (base / 'helix-lt-nam' / 'tools' / 'hx_ctl.py').is_file():
            return base / 'helix-lt-nam' / 'tools'
    return root.parent.parent / 'helix-lt-nam' / 'tools'


def _open_library():
    """This PC's NAM library with its payload index built (floor_inventory.prime_library: each capture's converted payload,
    a kept WAV's own), so the plan names the IR slots' captures; None when it cannot be opened. The index is the
    library's memory for this run only: nothing is written to the library or the Migration folder."""
    try:
        import nam_library
        library = nam_library.Library()
    except Exception:
        return None
    try:
        import tempfile
        from floor_inventory import prime_library
        with tempfile.TemporaryDirectory() as workspace:
            prime_library(library, fls.converter_path(), workspace, timeout=PRIME_TIMEOUT)
    except Exception:
        pass                                            # (names only: a plan without them is still right)
    return library


def _presets(library):
    """floor-memory.json's record of the presets opened in the editor and the IR slots each uses (FloorMemory.presets),
    beside the library; [] when there is none."""
    if library is None:
        return []
    try:
        from floor_memory import FloorMemory
        return FloorMemory(library.folder).presets()
    except Exception:
        return []


def main(argv=None, *, ask=input, say=print):
    parser = argparse.ArgumentParser(description='Move NAM Lite captures from the Floor\'s User IR slots into its '
                                                 'capture store (IR slot N -> store number N). Close HX Edit first.')
    parser.add_argument('--dry-run', action='store_true', help='read and print the plan only; nothing is written')
    parser.add_argument('--deep-verify', action='store_true', help='read every sent capture back and compare it')
    parser.add_argument('--folder', default=str(FOLDER), help='where the copies and the mapping go')
    parser.add_argument('--tools', default=str(_tools()), help="helix-lt-nam's tools folder (hx_ctl.py)")
    parser.add_argument('--restore', metavar='COPY', help='put a Full capture this tool removed back at its old number, '
                                                          'from its copy (full-<id>-<number>.raw in the Migration folder)')
    args = parser.parse_args(argv)
    import floor_capture_store
    import nam_inventory
    firmware = floor_firmware.ask_floor(Path(args.tools))
    if firmware is None or not floor_firmware.lite_store(firmware):
        say('This Floor does not keep NAM Lite captures in its store (or did not answer): nothing to move.')
        return 1
    if args.restore:                                    # (before the IR slots are read: the Full only)
        with floor_capture_store.PrelaunchTransport(Path(args.tools)) as transport:
            client = floor_capture_store.StoreClient(transport, firmware.store, time_cap=None)
            return restore(client, args.restore, say=say, ask=ask)
    slots = nam_inventory.scan_payloads(Path(args.tools))
    library = _open_library()                           # (before the store's link is opened: naming may take a while)
    with floor_capture_store.PrelaunchTransport(Path(args.tools)) as transport:
        client = floor_capture_store.StoreClient(transport, firmware.store, time_cap=None)
        listed = client.list()
        if not listed.ok:
            say(f'The store\'s list could not be read: {listed.message or listed.status}')
            return 1
        result = plan(slots, listed.data, store=firmware.store, firmware=firmware, library=library,
                      presets=_presets(library))
        for line in describe(result):
            say(line)
        if args.dry_run or not (result.sends() or result.moves):
            return 0
        if ask('Send these to the store? Type YES: ').strip() != 'YES':
            say('Nothing sent.')
            return 0
        migrate(result, client, slots, folder=args.folder, deep_verify=args.deep_verify, say=say, library=library,
                confirm_clear=lambda ready: ask(f'Clear IR slots {ready}? Type {CLEAR_WORD}: ').strip() == CLEAR_WORD)
    return 0


if __name__ == '__main__':
    sys.exit(main())
