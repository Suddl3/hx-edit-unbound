"""One amp, one number: an amp and all its versions under one Floor number (docs/AMP-SEND.md).

Only for a Floor whose own 0x4f answer says its store has the version region (floor_firmware.version_store); every
key and code of that region is a proposal kept in floor_store_contract (its last section). With any other firmware
nothing here is sent or shown: the library is the v0.10.0 one.

An amp is one library row: its original .nam and the versions made from it (A2 Lite, Lite 16, Lite 14, Pedal for a
pedal, Full for an A2 Full capture). Its amp id is the first 4 bytes of the row's identity (the SHA-256 of the original
.nam: nam_library.full_cid), the same on every PC. Each version is a file of its own in the slot of its kind under the
amp's number; file n (the store's file at that number) keeps a v0.10.0 capture where one was sent before.

The catalog keeps one record per amp (nam_library: entry['floorAmp'] = {num, versions, todo}); the v0.10.0 records
(floorStore, floorLite) keep describing file n only, so an editor from before reads the catalog as it always did.
What is still to do is in the record's todo, run one step at a time (amp_queue):
  clear N   a replace: everything at N that is not this amp comes off first (another amp's versions, and file N when
            it holds a capture that is not this amp's). Nothing new goes to N before it is done.
  off N     take this amp off N (its versions there, and its own v0.10.0 copy at file N): Take off the Floor, and the
            first half of a change of number
  send V    one version, its own BEGIN / PUTs / COMMIT and the number's LIST to confirm it (StoreClient.upload_version)
Each step is a session of its own through HX Edit (floor_store_live), so the one-upload watchdog stays as it is, and
what arrived stays when a later version does not ("keep what arrived"). Resume is: read the number, send what is not
there.

Nothing here raises into a page or a launch: every step returns a StoreResult.
"""

import time

import capture_icons
import floor_capture_store
from floor_capture_store import StoreResult
from floor_store_contract import BLOCK_VARIANTS, VARIANTS, VERSION_ORDER, VERSION_PLACES

NAMES = {'original': 'A2 Lite', 'light16': 'Lite 16', 'light14': 'Lite 14', 'pedal': 'Pedal', 'full': 'Full'}
BLOCKS = {'original': 'NAM A2 Lite', 'light16': 'NAM Lite 16', 'light14': 'NAM Lite 14', 'pedal': 'NAM Pedal',
          'full': 'NAM A2 Full'}
SIZES = {'original': 8, 'light16': 8, 'light14': 8, 'pedal': 8, 'full': 48}     # KB on the Floor (8,320 / 48,556 B)
MAKE_TIME = {'light16': 'about 6 minutes', 'light14': 'about 5 minutes', 'pedal': 'about 25 seconds'}
STEP_PREFIX = 'amp:'

OTHER_AMP = 'Another amp is at number {n} now: nothing was sent. Pick another number, or replace it.'
CLEAR_FIRST = 'The amp at number {n} has to come off first: send again to finish replacing it.'
NOT_MADE = 'This version is not made on this PC.'
NOT_ON_FLOOR = 'Not on the Floor'
DAMAGED_AT = 'Number {n} holds damaged files: nothing was sent. Pick another number, or replace them.'
DAMAGED = 'Damaged'
FILE_N_STATES = ('on-floor', 'needs-resend', 'damaged')      # (a floorStore / floorLite record of a file on the Floor)
HELD = ('on-floor', 'damaged')          # (a version the record has in its slot: whole, or damaged there)
OFF_FIRST = 'Number {n} still holds it: it has to come off there first. Nothing was sent.'
FULL_ROOM = ('Number {n} still holds its {name} from before, where the Full goes: the {name} has to get its new place '
             'first. The Full was not sent.')
FULL_NO_COPY = ('Number {n} holds its {name} from before, where the Full goes, and this PC has no copy of that {name} to '
                'move. Send the Full to another amp number, or make the {name} again first.')
FULL_AT = 'Its Full is at number {m} on the Floor. Send it again to move it to number {n}.'
# (what the page says of a Full that is on the Floor but not where a Full block at the amp's number plays it: `note`)
FULL_UNPLAYED = 'On the Floor from an earlier HX Edit Unbound, where no block plays it: send it again'
FULL_MOVES = 'At number {m} now: sending it moves it to number {n}'
NOT_HERE = '{name} is on the Floor but not on this PC, so it could not go to number {n}. Nothing was moved.'


def amp_id(identity, entry=None):
    """The amp id of a library row: the first 4 bytes of its identity (the original .nam's SHA-256, nam_library.full_cid)
    as a number. 0 means "no amp" on the Floor, so a row whose first 4 bytes are 0 takes the next 4 (still the same on
    every PC)."""
    import nam_library
    cid = nam_library.full_cid(identity, entry)
    for at in range(0, 16, 4):
        word = int.from_bytes(cid[at:at + 4], 'big')
        if word:
            return word
    return 1


def is_pedal(entry):
    return isinstance(entry, dict) and entry.get('gear') == 'pedal'


def kinds_for(entry):
    """The versions an amp can have: an amp A2 Lite, Lite 16, Lite 14, Full; a pedal A2 Lite, Pedal, Full (the Pedal fit
    is for pedals, the Lite trainers for amps: docs/AMP-SEND.md)."""
    return ('original', 'pedal', 'full') if is_pedal(entry) else ('original', 'light16', 'light14', 'full')


def made(entry, variant):
    """Whether this PC has the version (a Full is converted at the send from an A2 Full capture's .nam)."""
    if not isinstance(entry, dict) or variant not in kinds_for(entry):
        return False
    if variant == 'original':
        return True
    if variant == 'full':
        return entry.get('fullCapable') is True
    return variant in (entry.get('versions') or {})


def can_make(entry, variant):
    """A version not made yet that HX Edit can make here (Make: trained or fitted on this PC, when asked)."""
    return (variant in ('light16', 'light14', 'pedal') and variant in kinds_for(entry) and not made(entry, variant)
            and entry.get('canTrain', True) is not False)


def step_id(identity, step):
    return f'{STEP_PREFIX}{identity}:{step}'


def split_step(key):
    """(identity, step) of a step id ('amp:<identity>:<clear|off|variant>'), or None."""
    if not isinstance(key, str) or not key.startswith(STEP_PREFIX):
        return None
    identity, _, step = key[len(STEP_PREFIX):].partition(':')
    if len(identity) != 64 or step not in ('clear', 'off', *VERSION_ORDER):
        return None
    return identity, step


# --- the record ---------------------------------------------------------------------------------------------------------

def _blank():
    return {'num': None, 'versions': {}, 'todo': {}}


def _clean(record):
    """A record as kept: todo without empty steps; a record with nothing left in it is dropped (None)."""
    if record is None:
        return None
    todo = {k: v for k, v in (record.get('todo') or {}).items()
            if k in ('clear', 'off', 'send', 'at') and v not in (None, [], {})}
    if not any(k in todo for k in ('clear', 'off', 'send')):
        todo = {}
    record['todo'] = todo
    if record.get('num') is None and not record.get('versions') and not todo and not record.get('message'):
        return None
    return record


def file_n_number(entry):
    """The number of a row's v0.10.0 copies at file n (floorLite / floorStore records), A2 Lite's first."""
    import nam_library
    for variant in VERSION_ORDER:
        record = nam_library._record_of(entry, variant) or {}
        if isinstance(record.get('idx'), int) and record.get('state') in FILE_N_STATES:
            return record['idx']
    return None


def number_of(entry):
    """The amp's number: its record's, else where its v0.10.0 copies are (the migration's rule)."""
    record = entry.get('floorAmp') if isinstance(entry, dict) else None
    if isinstance(record, dict) and isinstance(record.get('num'), int):
        return record['num']
    return file_n_number(entry)


def migrate(library):
    """Give every row with v0.10.0 copies at file n an amp record with that number (and nothing else): the safe
    migration. floorStore / floorLite are left exactly as they are, so a downgrade to an editor from before still reads
    them. Returns how many rows got one."""
    count = 0
    for identity, entry in library.entries().items():
        if isinstance(entry.get('floorAmp'), dict):
            continue
        number = file_n_number(entry)
        if number is not None and library.change_amp(identity, lambda old, n=number: old or {'num': n, 'versions': {},
                                                                                              'todo': {}}):
            count += 1
    return count


def full_at(entry):
    """The number whose file n holds a row's Full (its floorStore record), or None. A Full goes to file n at its amp's
    number, beside the amp's other versions in their places: the Floor plays a Full from file n only (place 5 is stored
    and listed, floor_store_contract, but no block plays it)."""
    import nam_library
    record = nam_library._record_of(entry, 'full') or {}
    return record['idx'] if isinstance(record.get('idx'), int) and record.get('state') in FILE_N_STATES else None


def full_elsewhere(entry, number):
    """The number a row's Full is at when that is not `number` (a v0.10.0 Full kept a number of its own), or None. The
    Floor's store holds one copy of a Full: it goes to `number` only by coming off there."""
    at = full_at(entry)
    return at if at != number else None


def in_the_way(entry, number):
    """The version of the amp itself, other than its Full, whose v0.10.0 copy is at file `number`, where its Full goes;
    None when there is none. It gets its own place first (the send does it), then the Full its file."""
    import nam_library
    for variant in VERSION_ORDER:
        record = nam_library._record_of(entry, variant) or {}
        if variant != 'full' and record.get('idx') == number and record.get('state') in FILE_N_STATES:
            return variant
    return None


def full_silences(entry, number, firmware=None):
    """The versions whose own blocks play the amp's older Lite 16 or Lite 14 at file `number`, where its Full goes: an A2
    Lite block plays both, a Lite 16 block the Lite 14, on a Floor where a block plays more than its own type
    (floor_firmware.block_plays; elsewhere ()). Once that copy has its own place, only the block of
    its own version is sure to play it. Left out: a version whole in its place, which its block plays. () when the copy is
    an A2 Lite or a Pedal, or there is none: no other block plays those."""
    import floor_firmware
    there = in_the_way(entry, number)
    record = entry.get('floorAmp') if isinstance(entry, dict) and isinstance(entry.get('floorAmp'), dict) else {}
    placed = {v for v, value in (record.get('versions') or {}).items()
              if record.get('num') == number and (value or {}).get('state') == 'on-floor'}
    own = {plays[0] for plays in (floor_firmware.block_plays(firmware, block) for block in BLOCK_VARIANTS) if there in plays}
    return tuple(v for v in VERSION_ORDER if v in own - placed - {there})


def full_comes(entry, number, variants):
    """Whether a send of these versions to `number`, or a move there (none), brings the amp's Full: asked for, or with
    what comes off its old number (change_number)."""
    old = number_of(entry)
    if 'full' in (variants or ()) or old in (None, number):
        return 'full' in (variants or ())
    held = (((entry.get('floorAmp') or {}).get('versions') or {}).get('full') or {}).get('state') in HELD
    return made(entry, 'full') and (full_at(entry) == old or (held and full_at(entry) is None))


def on_floor(entry):
    """The versions of an amp that play at its number: whole in their places, or at file n (its Full, a v0.10.0 copy)."""
    record = entry.get('floorAmp') if isinstance(entry, dict) and isinstance(entry.get('floorAmp'), dict) else {}
    found = {v for v, value in (record.get('versions') or {}).items() if v != 'full' and (value or {}).get('state') == 'on-floor'}
    number = number_of(entry)
    return found | set(old_copies(entry, number) if number is not None else ())


def shown_models(entry, number):
    """{variant: number} of an amp's versions the Floor holds, for the library's cards and version rows
    (row.floorModels): those in their places are at the amp's own number; a v0.10.0 copy, and its Full, where their file
    is. A Full in place 5 is left out: no block plays it there (full_note)."""
    import nam_library
    entry = entry if isinstance(entry, dict) else {}
    models = nam_library.floor_models(entry)
    record = entry.get('floorAmp') if isinstance(entry.get('floorAmp'), dict) else {}
    if number is not None:
        models.update({v: number for v, value in (record.get('versions') or {}).items()
                       if v in VERSION_ORDER and v != 'full' and (value or {}).get('state') in HELD})
    return models


def old_copies(entry, number):
    """{variant: idx} of a row's copies at file `number` (they play there: a version of the same kind is not sent
    again): its v0.10.0 ones, and its Full."""
    import nam_library
    found = {}
    for variant in VERSION_ORDER:
        record = nam_library._record_of(entry, variant) or {}
        if record.get('idx') == number and record.get('state') == 'on-floor' and not record.get('stale'):
            found[variant] = number
    return found


def copies_at(entry, number):
    """The versions a row has a file of at file `number`, in any state: an older copy of one made again since, one to send
    again and a damaged one too. They come off with the number (old_copies: only what plays there)."""
    import nam_library
    records = {v: nam_library._record_of(entry, v) or {} for v in VERSION_ORDER}
    return [v for v, record in records.items() if record.get('idx') == number and record.get('state') in FILE_N_STATES]


def may_hold(entry, number, summary, listed):
    """The versions that may play at an amp's number, in VERSION_ORDER: what the Floor's last whole SUMMARY and LIST show
    there, and what the amp's record has there; every version while one of the two is not read."""
    import amp_version_rule
    if summary is None or listed is None:
        return VERSION_ORDER
    table = amp_version_rule.table_from(amp_version_rule.versions_from_summary(summary), amp_version_rule.listed_variants(listed))
    record = entry.get('floorAmp') if isinstance(entry.get('floorAmp'), dict) else {}
    there = set(copies_at(entry, number)) | amp_version_rule.holds(table, number)
    there |= {v for v, value in (record.get('versions') or {}).items() if (value or {}).get('state') in HELD}
    return tuple(v for v in VERSION_ORDER if v in there)


def older_copy(entry, variant, number):
    """Whether file `number` holds a copy of this version that is not the one this PC has: made again since (stale), or
    recorded as one that does not play. A send of the version replaces it."""
    return variant in copies_at(entry, number) and variant not in old_copies(entry, number)


# --- queueing -----------------------------------------------------------------------------------------------------------

def _check_number(number):
    return isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= 128


def _with_room(entry, number, variants):
    """The versions to send, with the one whose v0.10.0 copy is where the Full goes (in_the_way): it gets its own place
    before the Full takes the file. (variants, None), or (None, why) when this PC has no copy of it to send."""
    there = in_the_way(entry, number) if 'full' in variants else None
    if there is None or there in variants:
        return variants, None
    if not made(entry, there):
        return None, FULL_NO_COPY.format(n=number, name=NAMES[there])
    return [v for v in VERSION_ORDER if v in {*variants, there}], None


def queue_send(library, identity, number, variants, *, replace=False):
    """Queue a send of these versions to `number` (the dialog's one button). replace: another amp (or a capture that is
    not this amp's) is at `number`: it comes off first (todo.clear). A different number than the amp's own moves it
    (change_number). Returns (ok, words)."""
    entries = library.entries()
    entry = entries.get(identity)
    if not isinstance(entry, dict):
        return False, 'That capture is not in the library'
    if not _check_number(number):
        return False, 'Not a Floor number'
    variants = [v for v in VERSION_ORDER if v in set(variants or ())]
    missing = [v for v in variants if not made(entry, v)]
    if missing:
        return False, f'{NAMES[missing[0]]}: {NOT_MADE}'
    if not variants and not replace:
        return False, 'Nothing to send'
    own = number_of(entry)
    if own is not None and own != number:
        return change_number(library, identity, number, extra=variants, replace=replace)
    variants, why = _with_room(entry, number, variants)
    if why:
        return False, why

    def change(record):
        record = record or _blank()
        record['num'] = number
        todo = record.setdefault('todo', {})
        todo['send'] = [v for v in VERSION_ORDER if v in set(todo.get('send') or ()) | set(variants)]
        if replace:
            todo['clear'] = number
        todo['at'] = time.time()
        return record
    library.change_amp(identity, change)
    return True, f'Going to number {number}'


def change_number(library, identity, number, *, extra=(), replace=False):
    """Move an amp to another number: what it has on the Floor comes off its old number (off), then goes to the new
    one with `extra` (send), each version as this PC has it now. Presets on the old number lose it: the caller names them first (floor_store_live)."""
    entries = library.entries()
    entry = entries.get(identity)
    if not isinstance(entry, dict) or not _check_number(number):
        return False, 'Not a Floor number'
    old = number_of(entry)
    record = entry.get('floorAmp') if isinstance(entry.get('floorAmp'), dict) else _blank()
    there = [v for v, value in (record.get('versions') or {}).items() if (value or {}).get('state') in HELD]
    copies = copies_at(entry, old) if old is not None else []
    # (a Full in place 5 plays nowhere: losing it loses nothing)
    lost = [v for v in VERSION_ORDER if v in {*copies, *(v for v in there if v != 'full')} and not made(entry, v)]
    there += copies
    if lost:                                    # (it would come off and never be sent again)
        return False, NOT_HERE.format(name=NAMES[lost[0]], n=number)
    if full_elsewhere(entry, old) is not None:  # (it plays at a number of its own, which nobody was asked about: it stays
        there = [v for v in there if v != 'full']   # there; its copy in place 5 comes off with the old number)
    going, why = _with_room(entry, number, [v for v in VERSION_ORDER if v in set(there) | set(extra) and made(entry, v)])
    if why:
        return False, why

    def change(rec):
        rec = rec or _blank()
        todo = rec.setdefault('todo', {})
        if old is not None and old != number:
            todo['off'] = old
        rec['num'] = number
        rec['versions'] = {v: value for v, value in (rec.get('versions') or {}).items()
                           if (value or {}).get('state') not in HELD}
        todo['send'] = [v for v in VERSION_ORDER if v in set(todo.get('send') or ()) | set(going)]
        if replace:
            todo['clear'] = number
        todo['at'] = time.time()
        return rec
    library.change_amp(identity, change)
    return True, f'Moving to number {number}'


def queue_off(library, identity):
    """Take the amp off the Floor (every version at its number, and its own v0.10.0 copy at file n)."""
    entry = library.entries().get(identity)
    number = number_of(entry) if isinstance(entry, dict) else None
    if number is None:
        return False, NOT_ON_FLOOR

    def change(record):
        record = record or _blank()
        record['todo'] = {'off': number, 'at': time.time()}
        return record
    library.change_amp(identity, change)
    return True, f'Taking it off number {number}'


def cancel(library, identity):
    """Drop what is still to do (the stopped dialog's Later keeps it; this is the row's Cancel)."""
    def change(record):
        if record is None:
            return None
        record['todo'] = {}
        return _clean(record)
    return library.change_amp(identity, change)


def amp_queue(library):
    """The steps still to do, oldest amp first: [{id, identity, step, action, variant, num}]: clear, then off, then each
    version in VERSION_ORDER."""
    items = []
    for identity, record in sorted(library.amp_records().items(), key=lambda kv: ((kv[1].get('todo') or {}).get('at') or 0, kv[0])):
        todo = record.get('todo') or {}
        number = record.get('num')
        if _check_number(todo.get('clear')):
            items.append(dict(id=step_id(identity, 'clear'), identity=identity, step='clear', action='clear',
                              variant=None, num=todo['clear']))
        if _check_number(todo.get('off')):
            items.append(dict(id=step_id(identity, 'off'), identity=identity, step='off', action='off', variant=None,
                              num=todo['off']))
        for variant in VERSION_ORDER:
            if variant in (todo.get('send') or ()) and _check_number(number):
                items.append(dict(id=step_id(identity, variant), identity=identity, step=variant, action='send',
                                  variant=variant, num=number))
    return items


# --- the steps on the Floor -----------------------------------------------------------------------------------------------

def owners(library, entries=None):
    """{amp id: identity} of every library row."""
    entries = entries if entries is not None else library.entries()
    found = {}
    for identity in entries:
        try:
            found.setdefault(amp_id(identity, entries[identity]), identity)
        except ValueError:
            pass
    return found


def _file_owner(library, entry):
    try:
        return library.store_owner(entry.cid, entry.kind)
    except Exception:
        return None


def default_convert(library, identity, variant, timeout=None):
    """(raw, meta) of one version as its store file: the Full by the converter of the hx-unbound-floor checkout, a Lite
    / Pedal by floor_lite_store."""
    if variant == 'full':
        path = library.original_path(identity)
        if path is None:
            raise ValueError('The original .nam is gone: cannot send it')
        made = floor_capture_store._default_convert(path, 25.0 if timeout is None else timeout)
        return floor_capture_store.library_named(library, identity, path, made)
    import floor_lite_store
    return floor_lite_store.from_library(library, identity, variant,
                                         timeout=floor_lite_store.CONVERT_TIMEOUT if timeout is None else timeout)


def run_step(client, library, item, *, prepared=None, convert=None, requeue=True, alive=lambda: True):
    """One step of amp_queue against the Floor (StoreClient over either link). Its outcome goes into the amp's record
    (and, for a file-n copy taken off, its v0.10.0 record). requeue False (a click through HX Edit): a failed step is
    taken out of the todo and said on the version ("Did not arrive"), never sent later by itself. prepared: (raw, meta)
    converted before the link was opened. alive(): False once a watchdog stopped the session (nothing more is written)."""
    try:
        if item['step'] == 'clear':
            return _clear(client, library, item, requeue, alive)
        if item['step'] == 'off':
            return _off(client, library, item, requeue, alive)
        return _send(client, library, item, prepared, convert, requeue, alive)
    except Exception as error:                              # (never into a launch or a page)
        return StoreResult(False, 'failed', floor_capture_store.FAILED_MESSAGE, detail=f'{type(error).__name__}: {error}')


def _write(library, identity, change, alive):
    if alive():
        library.change_amp(identity, change)


def _todo_done(key, value=None):
    def change(record):
        if record is None:
            return None
        todo = record.setdefault('todo', {})
        if key == 'send':
            todo['send'] = [v for v in todo.get('send') or () if v != value]
        else:
            todo.pop(key, None)
        return _clean(record)
    return change


def _note_failed(identity, number, message, *, step, requeue, variant=None):
    def change(record):
        record = record or _blank()
        if variant is not None:
            record.setdefault('versions', {})[variant] = {'state': 'failed', 'message': message}
        else:
            record['message'] = message
        if not requeue:
            todo = record.setdefault('todo', {})
            if variant is not None:
                todo['send'] = [v for v in todo.get('send') or () if v != variant]
            else:
                todo.pop(step, None)
        return _clean(record)
    return change


def _keep_going(result):
    return result.status not in ('locked', 'busy', 'time-cap', 'not-mounted', 'list-incomplete', 'unreadable')


def _take_off(client, library, entries, identity, keep, number, alive):
    """Delete the files at `number` that keep(entry) says go; each one's owner's record follows. First failure: it."""
    rows = library.entries()
    by_amp = owners(library, rows)
    for entry in entries:
        if not keep(entry):
            continue
        result = client.delete_version(entry)
        if not result.ok:
            return result
        if not alive():
            continue
        if entry.place:
            owner = by_amp.get(entry.amp)
            variant = entry.variant
            if owner is not None:
                still = bool(old_copies(library.entries().get(owner), entry.idx))    # (read outside the lock)

                def drop(record, n=entry.idx, v=variant, still=still):
                    if record is None or record.get('num') != n:
                        return record
                    record.setdefault('versions', {}).pop(v, None)
                    left = any((value or {}).get('state') == 'on-floor' for value in record['versions'].values())
                    if not left and not still and not record.get('todo'):
                        record['num'] = None                # (nothing of it at that number any more)
                    return _clean(record)
                library.change_amp(owner, drop)
        else:
            owner = _file_owner(library, entry)
            if owner is not None:
                import nam_library
                variant = entry.variant
                try:
                    library.record_floor_result(nam_library.store_key(owner, variant), 'done', state=None)
                except Exception:
                    pass
                if owner != identity:               # (its own: _off's done() says where it is)
                    _forget_number(library, owner, entry.idx)
    return None


def _forget_number(library, owner, number):
    """An amp that has nothing left at `number` (no version there, no v0.10.0 copy, nothing to do) no longer claims it:
    a migrated v0.10.0 amp whose file n was taken off by a replace."""
    still = bool(old_copies(library.entries().get(owner) or {}, number))       # (read outside the lock)

    def drop(record, still=still):
        if record is None or record.get('num') != number:
            return record
        left = any((value or {}).get('state') == 'on-floor' for value in (record.get('versions') or {}).values())
        if not left and not still and not record.get('todo'):
            record['num'] = None
        return _clean(record)
    library.change_amp(owner, drop)


def _clear(client, library, item, requeue, alive):
    identity, number = item['identity'], item['num']
    listed = client.list_number(number)
    if not listed.ok:
        _write(library, identity, _note_failed(identity, number, listed.message, step='clear', requeue=requeue), alive)
        return listed
    mine = amp_id(identity, library.entries().get(identity))

    def other(entry):
        if entry.place:
            return entry.amp != mine
        return _file_owner(library, entry) != identity
    failed = _take_off(client, library, listed.data, identity, other, number, alive)
    if failed is not None:
        _write(library, identity, _note_failed(identity, number, failed.message, step='clear', requeue=requeue), alive)
        return failed
    _write(library, identity, _todo_done('clear'), alive)
    return StoreResult(True, 'ok', idx=number)


def _off(client, library, item, requeue, alive):
    identity, number = item['identity'], item['num']
    listed = client.list_number(number)
    if not listed.ok:
        _write(library, identity, _note_failed(identity, number, listed.message, step='off', requeue=requeue), alive)
        return listed
    mine = amp_id(identity, library.entries().get(identity))

    def own(entry):
        if entry.place:
            return entry.amp == mine or not entry.amp      # (a damaged slot whose amp id cannot be read: at its number)
        return _file_owner(library, entry) == identity
    failed = _take_off(client, library, listed.data, identity, own, number, alive)
    if failed is not None:
        _write(library, identity, _note_failed(identity, number, failed.message, step='off', requeue=requeue), alive)
        return failed

    def done(record):
        record = record or _blank()
        record.setdefault('todo', {}).pop('off', None)
        if record.get('num') == number:            # (taken off: no number any more; a move keeps its new one)
            record['num'] = None
            record['versions'] = {}
            record['todo'].pop('send', None)
            record.pop('message', None)
        return _clean(record)
    _write(library, identity, done, alive)
    return StoreResult(True, 'ok', idx=number)


def _send(client, library, item, prepared, convert, requeue, alive):
    identity, number, variant = item['identity'], item['num'], item['variant']
    record = library.amp_record(identity) or {}
    if (record.get('todo') or {}).get('clear'):
        return StoreResult(False, 'stopped', CLEAR_FIRST.format(n=number))
    if (record.get('todo') or {}).get('off'):
        return StoreResult(False, 'stopped', OFF_FIRST.format(n=record['todo']['off']))
    entries = library.entries()
    entry = entries.get(identity)
    if not isinstance(entry, dict):
        return StoreResult(False, 'failed', 'That capture is not in the library')
    mine = amp_id(identity, entry)
    listed = client.list_number(number)
    if not listed.ok:
        if requeue and listed.status in ('busy', 'time-cap', 'locked', 'not-mounted', 'list-incomplete'):
            return listed                                   # (kept as it is: the next session tries again)
        _write(library, identity, _note_failed(identity, number, listed.message, step='send', requeue=requeue,
                                               variant=variant), alive)
        return listed
    others = [e for e in listed.data if e.place and e.amp and e.amp != mine]
    own = (any(e.place and e.amp == mine for e in listed.data) or bool(old_copies(entry, number))
           or any((v or {}).get('state') in HELD for v in (record.get('versions') or {}).values()))
    if not others and not own:
        # (file n holding a capture that is not this amp's, or damaged slots whose amp cannot be read: presets playing
        # that number would change sound unannounced)
        others = [e for e in listed.data if (not e.place and _file_owner(library, e) != identity)
                  or (e.place and not e.amp)]
    if others:
        words = (DAMAGED_AT if all(e.place and not e.amp for e in others) else OTHER_AMP).format(n=number)
        _write(library, identity, _note_failed(identity, number, words, step='send', requeue=False, variant=variant), alive)
        return StoreResult(False, 'other-amp', words, code=floor_capture_store.AMP_OTHER)
    if variant == 'full':
        return _send_full(client, library, item, entry, listed.data, prepared, convert, requeue, alive)
    place = VERSION_PLACES[variant]
    at_slot = next((e for e in listed.data if e.place == place), None)
    at_file = next((e for e in listed.data if not e.place), None)
    copy = at_file if at_file is not None and at_file.variant == variant and _file_owner(library, at_file) == identity else None
    # (an older copy of a version made again since, or one that does not play: the new one goes to its place, then it comes off)
    older = copy is not None and (copy.state != 'ok' or older_copy(entry, variant, number))
    if (copy is not None and not older
            and 'full' not in ((record.get('todo') or {}).get('send') or ())):      # (its Full is to take that file)
        _write(library, identity, _todo_done('send', variant), alive)       # (its v0.10.0 copy plays it at file n)
        return StoreResult(True, 'ok', 'At file n from before', idx=number)
    try:
        raw, meta = prepared or (convert or (lambda i, v: default_convert(library, i, v)))(identity, variant)
    except Exception as error:
        words = str(error) or floor_capture_store.FAILED_MESSAGE
        _write(library, identity, _note_failed(identity, number, words, step='send', requeue=False, variant=variant), alive)
        return StoreResult(False, 'refused', words)
    cid = floor_capture_store._cid_bytes(meta.get('cid'))
    if at_slot is not None and at_slot.cid == cid and at_slot.state == 'ok':
        result = StoreResult(True, 'ok', idx=number)                       # (it is there already)
    else:
        result = client.upload_version(raw, meta, number, mine, replace=at_slot is not None)
    if result.ok and older:                 # (left there it would play on, before the one in its place: still to send)
        result = _take_off(client, library, [copy], identity, lambda e: True, number, alive) or result
    if result.ok:
        def arrived(record):
            record = record or _blank()
            record['num'] = number
            record.setdefault('versions', {})[variant] = {'state': 'on-floor', 'cid': cid.hex() if cid else None,
                                                          'crc': meta.get('crc32')}
            record.pop('message', None)
            todo = record.setdefault('todo', {})
            todo['send'] = [v for v in todo.get('send') or () if v != variant]
            return _clean(record)
        _write(library, identity, arrived, alive)
        return result
    keep = requeue and result.status in ('busy', 'time-cap', 'locked', 'not-mounted', 'list-incomplete', 'failed')
    _write(library, identity, _note_failed(identity, number, result.message, step='send', requeue=keep,
                                           variant=variant), alive)
    return result


def _send_full(client, library, item, entry, listed, prepared, convert, requeue, alive):
    """The Full to file n at its amp's number: the only file a NAM A2 Full block plays (full_at). What is there comes off
    first: the amp's own v0.10.0 copy of another version, once that version is in its own place; its Full at another
    number (the Floor holds a Full once), only when the record had it there, so the click asked who plays it. Another
    capture's file is never touched (a replace's clear took it off before). A Full an earlier editor put in place 5 comes
    off last, when the new one is stored."""
    import nam_library
    identity, number = item['identity'], item['num']

    def failed(status, words, *, keep=False, code=None, result=None):
        _write(library, identity, _note_failed(identity, number, words, step='send', requeue=keep, variant='full'), alive)
        return result if result is not None else StoreResult(False, status, words, code=code)

    def broke(result):
        return failed(None, result.message, result=result, keep=requeue and result.status in (
            'busy', 'time-cap', 'locked', 'not-mounted', 'list-incomplete', 'failed'))
    mine, known = amp_id(identity, entry), full_at(entry)
    at_file = next((e for e in listed if not e.place), None)
    owner = _file_owner(library, at_file) if at_file is not None else None
    here = at_file is not None and ((at_file.variant == 'full' and owner == identity)
                                    or (at_file.state == 'damaged' and owner is None and known == number))
    off = []
    if at_file is not None and not here:
        if owner != identity:
            return failed('other-amp', OTHER_AMP.format(n=number), code=floor_capture_store.AMP_OTHER)
        place = VERSION_PLACES.get(at_file.variant)
        if not any(e.place == place and e.amp == mine and e.state == 'ok' for e in listed):
            waiting = at_file.variant in ((library.amp_record(identity) or {}).get('todo') or {}).get('send', ())
            return failed('refused', FULL_ROOM.format(n=number, name=NAMES.get(at_file.variant, 'capture')),
                          keep=requeue and waiting)
        off.append(at_file)
    if here and at_file.state == 'ok':
        result, crc = StoreResult(True, 'ok', idx=number), at_file.crc
    else:
        everywhere = client.list()
        if not everywhere.ok:
            return broke(everywhere)
        cid = nam_library.full_cid(identity, entry)
        other = next((e for e in everywhere.data if e.cid == cid and e.variant == 'full' and e.idx != number), None)
        if other is not None:
            if known != other.idx:
                return failed('refused', FULL_AT.format(m=other.idx, n=number))
            off.append(other)
        try:                                                    # (before anything comes off)
            raw, meta = prepared or (convert or (lambda i, v: default_convert(library, i, v)))(identity, 'full')
        except Exception as error:
            return failed('refused', str(error) or floor_capture_store.FAILED_MESSAGE)
        for old in off:
            stuck = _take_off(client, library, [old], identity, lambda e: True, old.idx, alive)
            if stuck is not None:
                return broke(stuck)
        result = client.upload(raw, meta, number) if here else client.upload(raw, meta, at=number)
        crc = meta.get('crc32')
    if not result.ok:
        return broke(result)

    def arrived(record):
        record = record or _blank()
        record['num'] = number
        if ((record.setdefault('versions', {}).get('full')) or {}).get('state') == 'failed':
            record['versions'].pop('full')
        record.pop('message', None)
        todo = record.setdefault('todo', {})
        todo['send'] = [v for v in todo.get('send') or () if v != 'full']
        return _clean(record)
    if alive():
        library.record_floor_result(nam_library.store_key(identity, 'full'), 'done', state='on-floor', idx=number, crc=crc)
    _write(library, identity, arrived, alive)
    # (one that does not come off now plays nowhere and is in nobody's way: a Take off clears it)
    _take_off(client, library, [e for e in listed if e.place == VERSION_PLACES['full'] and e.amp == mine], identity,
              lambda e: True, number, alive)
    return result


# --- what the Floor says: the catalog brought in line ------------------------------------------------------------------

def reconcile(library, summary):
    """Bring the amp records in line with a whole SUMMARY ({number: (mask, amp id)}): a version the record has on the
    Floor whose slot is empty (or holds another amp) is no longer there; a slot of this amp with no record is (sent from
    this library on another PC, or a record lost). An amp the record has no number for takes the number its versions are
    at. Returns how many records changed. todo is not touched."""
    if not isinstance(summary, dict):
        return 0
    entries = library.entries()
    bad = getattr(summary, 'bad', None) or {}
    where = {}
    for number, (mask, amp) in summary.items():
        if amp:
            where.setdefault(amp, []).append((number, mask))
    changed = 0
    for identity, entry in entries.items():
        mine = amp_id(identity, entry)
        record = entry.get('floorAmp') if isinstance(entry.get('floorAmp'), dict) else None
        spots = where.get(mine, [])
        own = (record or {}).get('num')
        if own in summary and not summary[own][1] and summary[own][0] & ~1:
            spots = spots + [(own, summary[own][0])]    # (only damaged slots whose amp id cannot be read: its own)
        number = (record or {}).get('num')
        if number is None and spots:
            number = spots[0][0]
        mask = next((m for n, m in spots if n == number), 0)
        moved = False
        if (record is not None and number is not None and not mask and spots and not (record.get('todo') or {})
                and not old_copies(entry, number)):
            number, mask, moved = spots[0][0], spots[0][1], True    # (nothing of it where it was: where SUMMARY has it)
        if record is None and not mask:
            continue

        def change(rec, number=number, mask=mask, moved=moved, broken=bad.get(number, 0)):
            rec = rec or _blank()
            if (rec.get('num') is None or moved) and mask:
                rec['num'] = number
            versions = rec.setdefault('versions', {})
            for variant, place in VERSION_PLACES.items():
                state = (versions.get(variant) or {}).get('state')
                there = bool(mask & (1 << place)) and rec.get('num') == number
                damaged = there and bool(broken & (1 << place))
                if state in HELD and not there:
                    versions.pop(variant, None)
                elif damaged and state != 'damaged':
                    versions[variant] = {'state': 'damaged'}       # (never On the Floor: SUMMARY's bad)
                elif there and not damaged and state != 'on-floor' and not (variant == 'full' and state == 'failed'):
                    # (place 5 is not where the Full plays: a send of it that failed stays said)
                    versions[variant] = {'state': 'on-floor'}
            return _clean(rec)
        before = json_copy(record)
        library.change_amp(identity, change)
        if json_copy(library.amp_record(identity)) != before:
            changed += 1
    return changed


def json_copy(value):
    import json
    return json.loads(json.dumps(value)) if value is not None else None


# --- the page's view ------------------------------------------------------------------------------------------------------

def blocks_here(firmware):
    """The versions this Floor build has the own block for (floor_firmware.store_blocks): a version no block plays is
    not sent."""
    import floor_firmware
    found = set()
    for variant in VERSION_ORDER:
        try:
            if variant == 'full':                       # (the NAM A2 Full block and its engine: store_status)
                ready = floor_firmware.store_status(firmware)[0] == 'ready'
            else:
                ready = floor_firmware.store_takes(firmware, variant) and bool(floor_firmware.store_blocks(firmware, variant))
            if ready:
                found.add(variant)
        except Exception:
            pass
    return found


def version_state(entry, record, variant, number, offered, live=None):
    """(state, words) of one version of an amp for the list. state: floor (on the Floor at its number), old (its
    v0.10.0 copy at file n), going (being sent now or queued), bad (did not arrive), pc (made, not on the Floor),
    make (can be made here), no (not for this amp), noblock (this Floor build has no block for it)."""
    if variant not in kinds_for(entry):
        return 'no', ''
    held = ((record or {}).get('versions') or {}).get(variant) or {}
    if variant == 'full' and held.get('state') in HELD:
        held = {}                                       # (in place 5, which no block plays: as not on the Floor, full_note)
    # (an older copy still at file n plays before the one in its place: to send again, which takes it off)
    if (held.get('state') == 'on-floor' and number is not None and not held.get('stale')
            and not older_copy(entry, variant, number)):
        return 'floor', 'On the Floor'
    if number is not None and variant in old_copies(entry, number):
        return 'old', 'On the Floor'
    if live:
        return 'going', live
    if variant in ((record or {}).get('todo') or {}).get('send', ()):
        return 'going', 'Waiting to go'
    if held.get('state') == 'damaged' and number is not None:
        # (damaged in its slot: to send again when made here, the send replaces it; else nothing to offer)
        return ('damaged' if made(entry, variant) and variant in offered else 'damagedx'), DAMAGED
    if held.get('state') == 'failed':
        return 'bad', 'Did not arrive'
    if held.get('stale') and made(entry, variant) and variant in offered and number is not None:
        return 'pc', 'To send (made again)'
    if not made(entry, variant):
        return ('make', 'Make') if can_make(entry, variant) else ('no', '')
    if variant not in offered:
        return 'noblock', 'Not on this Floor'
    return 'pc', 'To send' if number is not None else 'On this PC'


def full_note(entry, record, number):
    """What the page adds about a Full to send that is on the Floor, but not where its amp's number plays it; else ''."""
    if number is None:
        return ''
    at = full_elsewhere(entry, number)
    if at is not None:
        return FULL_MOVES.format(m=at, n=number)
    held = ((record or {}).get('versions') or {}).get('full') or {}
    return FULL_UNPLAYED if held.get('state') in HELD else ''


def amps_view(library, firmware, summary=None, listed=None, *, problem=None, kept=(), entries=None, names=None):
    """What the library page draws for "one amp, one number" (only on a Floor with the version region). summary: the
    last whole SUMMARY ({number: (mask, amp id)}) or None (not read: the numbers come from the catalog only); listed: the
    last whole LIST of file n ([StoreEntry]) or None; kept: numbers the Lite migration still needs; names: the Floor's own
    names of the amps this library does not know ({amp id: name}, floor_capture_store.amp_names)."""
    import floor_firmware
    import nam_library
    entries = entries if entries is not None else library.entries()
    offered = blocks_here(firmware)
    by_amp = owners(library, entries)
    numbers = {}
    for identity, entry in entries.items():
        number = number_of(entry)
        if number is not None:
            numbers.setdefault(number, {'id': identity, 'name': entry.get('name', ''), 'what': 'amp'})
    if listed is None:                              # (not read: the records say which other numbers hold a file of an amp)
        for identity, entry in entries.items():
            for number in nam_library.floor_models(entry).values():
                numbers.setdefault(number, {'id': identity, 'name': entry.get('name', ''), 'what': 'amp'})
    file_owner = {}
    for entry in listed or ():
        owner = _file_owner(library, entry)
        file_owner[entry.idx] = owner
        spot = numbers.setdefault(entry.idx, {'id': owner, 'name': (entries.get(owner) or {}).get('name') or entry.name,
                                              'what': 'amp' if owner else 'unknown'})
        if owner is None and spot.get('id'):
            spot['two'] = True                      # (file n holds a capture this library does not know, beside an amp)
    floor_name = lambda owner, amp: ((entries.get(owner) or {}).get('name') if owner else (names or {}).get(amp)) or ''
    for number, (mask, amp) in (summary or {}).items():
        owner = by_amp.get(amp) if amp else file_owner.get(number)
        spot = numbers.get(number)
        if spot is None:
            numbers[number] = {'id': owner, 'name': floor_name(owner, amp),
                               'what': 'amp' if owner else 'damaged' if not amp and not mask & 1 else 'unknown'}
        elif amp and owner != spot.get('id'):
            spot.update(id=owner, name=floor_name(owner, amp), what='amp' if owner else 'unknown')
        if amp and owner is None:
            numbers[number]['amp'] = f'{amp:08x}'   # (whose versions they are, for the Floor slots tab's Remove from Floor)
        if amp and mask & 1 and file_owner.get(number) not in (None, owner):
            numbers[number]['two'] = True           # (file n holds another amp's v0.10.0 capture: two amps at one number)
    # (an amp no library capture here holds: its picture and kind from its name, as the store's list gives them:
    # workbench.store_slots_view)
    for spot in numbers.values():
        if spot['what'] == 'unknown' and spot['name']:
            spot.update(icon=capture_icons.pick(spot['name']), gear=capture_icons.gear_of(spot['name']) or '')
    rows = {}
    for identity, entry in entries.items():
        record = entry.get('floorAmp') if isinstance(entry.get('floorAmp'), dict) else None
        number = number_of(entry)
        live = library.progress_of(step_id(identity, 'live')) if hasattr(library, 'progress_of') else None
        versions = {}
        for variant in VERSION_ORDER:
            state, words = version_state(entry, record, variant, number, offered, live if live and variant in
                                         ((record or {}).get('todo') or {}).get('send', ()) else None)
            versions[variant] = {'state': state, 'words': words}
            if state == 'bad':
                versions[variant]['why'] = ((record or {}).get('versions') or {}).get(variant, {}).get('message', '')
            if variant == 'full' and state == 'pc' and full_note(entry, record, number):
                versions[variant]['note'] = full_note(entry, record, number)
        todo = (record or {}).get('todo') or {}
        rows[identity] = {'num': number, 'id': f'{amp_id(identity, entry):08x}', 'versions': versions,
                          'old': bool(number is not None and set(old_copies(entry, number)) - {'full'}),
                          'todo': {k: todo[k] for k in ('clear', 'off', 'send') if todo.get(k)},
                          'message': (record or {}).get('message') or '', 'live': live or ''}
    used = set(numbers)
    free = next((n for n in range(1, 129) if n not in used and n not in set(kept or ())), None)
    import amp_version_rule
    plays = floor_firmware.plays_table(firmware)    # (what each block plays here, where it is not the page's own table)
    return {**({'plays': plays} if plays else {}), 'shown': True, 'read': summary is not None, 'problem': str(problem) if problem else None,
            'lo': 1, 'hi': 128, 'rows': rows,
            # (the Floor's version rule's table, amp_version_rule / amp_rule.js: what each number holds; None not read)
            'held': amp_version_rule.held_view(summary, listed),
            'numbers': {str(n): spot for n, spot in sorted(numbers.items())},
            'nextFree': free, 'used': len(used), 'offered': sorted(offered, key=VERSION_ORDER.index)}
