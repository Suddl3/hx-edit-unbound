"""A TONE3000 or library preview on a Floor whose capture store holds the selected block's captures.

On such a Floor (floor_firmware.lite_store, pedal_store) a NAM block's Model N plays STORE number N, not User IR slot N,
so the usual preview (the capture in User IR 128, the block's Model on 128) is silent there, or plays what the store
holds at 128. A preview there borrows a free store number instead, through HX Edit's own link (floor_store_live):

  the number   128 when the store's LIST says it is free, else the highest free one that is not kept for the Lite
               migration, a send still waiting, or a Model a preset is known to use (a store that takes no number at BEGIN,
               Pedal only, puts it at its lowest free number: refused when that one is kept). The number is checked
               against the presets HX Edit knows (namView.storeUsers) before anything is written. None free: said so.
  the same     the same capture and version already in the store: that number plays, nothing is uploaded or deleted.
  the record   the number and its store id are written to floor-memory.json (floor_memory: storePreviews) before the
               upload, and taken off once the number is empty again. Until then the store's LIST is shown without it
               (LiveStore.borrowed, nam_library.reconcile_floor_list): it is not "on the Floor" in the library, the
               pictures or the migration plan.
  the end      tone_view.js puts the block back on its own Model first, then says so (storePreviewEnded); only then is
               the number emptied, and only while the LIST shows exactly the file put there and no preset HX Edit knows
               (the loaded one included) plays it. A number that cannot be emptied now is tried again before the next
               preview and at the next start (clean).
  kept         a preset saved while it plays the number, or Put on Floor of the same version (keep_on_floor): the
               capture stays where it is and becomes the player's.

Nothing here runs on HX Edit's UI thread or its message thread: the store jobs run on the caller's thread (the TONE3000
worker) or a thread of their own, one at a time, under LiveStore.run_job's locks (FLOOR_JOB, BUSY waits). A Floor
without such a store never gets here: the preview stays in User IR 128, as before.
"""

from pathlib import Path
import threading

import floor_capture_store
import floor_firmware
import floor_lite_store
from floor_store_contract import BLOCK_VARIANTS

FULL_CONVERT_SECONDS = 25.0      # (the Full's table values from a .nam: floor_raw_converter.TIMEOUT)

FULL_MODEL = 'HD2_AmpNAMA2Full'     # (no preview of the Full is offered: its block is never a preview's)
NUMBER_CHECKS = 3                   # free numbers asked about (namView.storeUsers) before giving up
# A preset being read just then (namView.storeUsers: preset-busy, preset-changing, no-header; seen on the Floor right
# after an End, 2026-12-17) is asked again this many times, USERS_STEP (0.3 s) apart, before the next number is tried:
# a moment's wait, so a nearly full store is not refused for it
BUSY_TRIES = 10
PREVIEWING = 'Putting the preview in the Floor’s capture store'
STORING = 'Storing the preview on the Floor…'
NOT_PREVIEWED = 'Not previewed'
UNCHANGED = 'Nothing was changed.'


class PreviewRefused(ValueError):
    """The preview could not borrow a store number: the words say why. Nothing is left on the Floor or the block."""


def matches(entry, record):
    """Whether a LIST entry is exactly the file a record says was put at its number: its number, store id and kind (and
    layer byte, where the entry gives one)."""
    if entry is None or getattr(entry, 'idx', None) != record['number']:
        return False
    if bytes(getattr(entry, 'cid', b'')).hex() != record['cid'] or getattr(entry, 'kind', None) != record['kind']:
        return False
    layers = getattr(entry, 'layers', None)
    return layers is None or record.get('layers') is None or layers == record['layers']


def hide(listed, records):
    """A LIST ([StoreEntry], a floor_capture_store.Listing) without the numbers previews borrowed (records: [{number,
    cid, kind, layers}]); its total less what was taken out, so a whole list stays whole."""
    if listed is None or not records:
        return listed
    kept = floor_capture_store.Listing(e for e in listed if not any(matches(e, r) for r in records))
    total = getattr(listed, 'total', None)
    kept.total = total - (len(listed) - len(kept)) if isinstance(total, int) else total
    return kept


class StorePreview:
    """The previews of one launch on a Floor whose store holds a NAM block's captures. live: floor_store_live.LiveStore;
    memory: floor_memory.FloorMemory (the records on disk); trace(line): trace.log."""

    def __init__(self, live, library, firmware, memory=None, *, trace=None):
        self.live, self.library, self.floor, self.memory = live, library, firmware, memory
        self._trace = trace
        self._lock = threading.Lock()           # one store-preview job at a time (FLOOR_JOB orders it with the rest)
        self._records_lock = threading.Lock()
        self.records = list(memory.store_previews()) if memory is not None else []
        self.current = None                     # the preview playing: {number, cid, kind, layers, variant, ours}
        self._publish()

    # -- what it plays on

    def target(self, block_model):
        """Whether a preview on a block of this model borrows a store number: its Model is a store number on this Floor
        (floor_firmware.store_models). The NAM A2 Full is not previewed."""
        return block_model != FULL_MODEL and block_model in floor_firmware.store_models(self.floor)

    @property
    def offered(self):
        """HX Edit's link to the store is in place (floor_store_live): a preview can be tried."""
        return self.live is not None and self.live.offered and not self.live.stuck

    # -- the records (floor-memory.json) and what the pages are shown

    def trace(self, line):
        if self._trace is not None:
            try:
                self._trace({'type': 'storePreview', **line})
            except Exception:
                pass

    def _publish(self):
        with self._records_lock:
            records = [dict(r) for r in self.records]
        if self.live is not None:
            self.live.borrowed = records
        if self.memory is not None:
            self.memory.set_store_previews(records)

    def _add(self, record):
        with self._records_lock:
            self.records = [r for r in self.records if r['number'] != record['number']] + [record]
        self._publish()

    def _drop(self, record):
        with self._records_lock:
            self.records = [r for r in self.records if not (r['number'] == record['number'] and r['cid'] == record['cid'])]
        self._publish()

    def _ours(self, number, cid=None):
        with self._records_lock:
            return next((r for r in self.records if r['number'] == number and (cid is None or r['cid'] == cid)), None)

    def _known_numbers(self):
        """The store numbers the presets HX Edit has seen play (floor_memory preset_stores), and those a send still waiting
        keeps (its number, or the one it must go back to)."""
        numbers = set()
        try:
            for _, _, store in (self.memory.preset_stores() if self.memory is not None else ()):
                for values in (store or {}).values():
                    numbers.update(n for n in values if type(n) is int)
        except Exception:
            pass
        try:
            for item in self.library.floor_queue():
                for key in ('idx', 'keepAt'):
                    if type(item.get(key)) is int:
                        numbers.add(item[key])
        except Exception:
            pass
        return numbers

    # -- a preview

    def start(self, path, block_model, status, end_previous=None):
        """Put the preview's file (a converted capture WAV) in the store for a block of block_model: the number it plays
        from. end_previous(): the preview playing now ends first (tone_view.js puts its block back; its number is then
        emptied here before the new one is chosen). PreviewRefused with the words when nothing could be borrowed:
        nothing is left changed."""
        if not self.target(block_model):
            raise PreviewRefused(f'This block does not play from the Floor’s capture store. {UNCHANGED}')
        name = Path(path).stem
        try:
            payload = floor_lite_store.payload_of_wav(Path(path).read_bytes(), Path(path).name)
        except (OSError, ValueError):
            raise PreviewRefused(f'The preview’s file could not be read. {UNCHANGED}') from None
        variant = floor_lite_store.variant_of(payload)
        block = floor_firmware.BLOCK_NAMES.get(block_model, 'NAM')
        if variant not in BLOCK_VARIANTS.get(block_model, ()) or not floor_firmware.store_variant(self.floor, variant):
            raise PreviewRefused(f'A {block} block does not play this version from the Floor’s capture store. {UNCHANGED}')
        try:
            raw, meta = floor_lite_store.store_file(payload, variant, name)
        except floor_lite_store.LiteStoreError as error:
            raise PreviewRefused(f'{error}. {UNCHANGED}') from None
        if self.live is None or self.live.installed is not True:
            raise PreviewRefused(f'{NOT_PREVIEWED}: {floor_capture_store_words("unavailable")}. {UNCHANGED}')
        if self.current is not None and end_previous is not None:
            end_previous()                      # (raises with the words when the block could not be put back)
            self.current = None                 # (its block is back: its number is emptied below with the rest)
        with self._lock:
            self._release_all(keep=bytes(meta['cid']).hex())      # (the same capture borrowed before: played again)
            return self._borrow(raw, meta, variant, status)

    def start_full(self, nam_path, status, end_previous=None, convert=None):
        """A preview on a NAM A2 Full block (settings optimizedPreview, E3 part 2): the capture's .nam converted to the
        Full's table values (floor_raw_converter, as Put on Floor as Full does) and sent to a free store number as a Full
        (about 8 s), the number it plays from. Ends, empties and refuses as start() does."""
        if self.live is None or self.live.installed is not True:
            raise PreviewRefused(f'{NOT_PREVIEWED}: {floor_capture_store_words("unavailable")}. {UNCHANGED}')
        if not floor_firmware.store_variant(self.floor, 'full'):
            raise PreviewRefused(f'This Floor’s store takes no Full captures. {UNCHANGED}')
        status('Converting it for the NAM A2 Full…', busy=True)
        try:
            raw, meta = (convert or floor_capture_store._default_convert)(Path(nam_path), FULL_CONVERT_SECONDS)
        except Exception as error:           # (the converter's own errors: said, nothing changed)
            raise PreviewRefused(f'It could not be converted for the NAM A2 Full ({str(error)[:120]}). {UNCHANGED}') from None
        meta = {**meta, 'kind': floor_capture_store.KIND_FULL, 'layers': None, 'variant': 'full'}
        if self.current is not None and end_previous is not None:
            end_previous()
            self.current = None
        status('Sending it to the Floor’s capture store as a Full: about 8 seconds…', busy=True)
        with self._lock:
            self._release_all(keep=bytes(meta['cid']).hex())
            return self._borrow(raw, meta, 'full', status)

    def _borrow(self, raw, meta, variant, status):
        status(f'{PREVIEWING}…', busy=True)
        said = {'share': -1.0}

        def progress(op, done):
            if op == 'BEGIN' or (op == 'PUT' and done is not None and done - said['share'] >= 0.25):
                said['share'] = done or 0.0
                status(f'{PREVIEWING}: {int(round((done or 0.0) * 100))}%', busy=True)
            elif op == 'COMMIT':
                status(STORING, busy=True)
        held = self._known_numbers()
        cid, kind = bytes(meta['cid']), meta['kind']

        def job(client):
            listed = client.list()
            if not listed.ok or not isinstance(listed.data, list):
                return 'list', listed
            entries = list(listed.data)
            same = next((e for e in entries if bytes(e.cid) == cid and e.kind == kind and e.state == 'ok'), None)
            if same is not None:
                return 'same', same.idx
            store = client.store
            with self._records_lock:
                taken = {e.idx for e in entries} | {r['number'] for r in self.records}
            kept = set(floor_capture_store._migration_numbers(self.library, self.floor, entries))
            if getattr(store, 'lite', False):
                free = [n for n in range(store.hi, store.lo - 1, -1) if n not in taken]
            else:                               # (no number at BEGIN: the store puts it at its lowest free one)
                free = [n for n in range(store.lo, store.hi + 1) if n not in taken][:1]
            if not free:
                return 'full', None
            choices = [n for n in free if n not in kept and n not in held]
            if not choices:
                return 'held', sorted(set(free) & (kept | held))
            chosen = refused = None
            for number in choices[:NUMBER_CHECKS]:
                refused = self.live.number_refusal(number, variant, self.floor, tries=BUSY_TRIES)
                if not refused:
                    chosen = number
                    break
            if chosen is None:
                return 'users', refused
            record = {'number': chosen, 'cid': cid.hex(), 'kind': kind, 'layers': meta.get('layers'), 'variant': variant}
            self._add(record)                   # (on disk before anything is written: a crash leaves it known)
            result = client.upload(raw, meta, at=chosen if getattr(store, 'lite', False) else None)
            if result.ok and result.idx == chosen:
                return 'stored', record
            # (not stored, or not where asked: the file is ours and nothing played it, so it comes off again wherever it is)
            gone = client.delete(cid, result.idx if result.ok else None, kind=kind)
            if gone.ok:
                self._drop(record)
            return 'upload', (result, gone.ok)
        value, why = self.live.run_job(self.floor, job, progress=progress)
        if value is None:
            raise PreviewRefused(f'{NOT_PREVIEWED}: {why}. {UNCHANGED}')
        what, detail = value
        self.trace({'event': 'borrow', 'what': what, 'variant': variant})
        if what == 'same':
            ours = self._ours(detail, cid.hex()) is not None
            self.current = {'number': detail, 'cid': cid.hex(), 'kind': kind, 'layers': meta.get('layers'),
                            'variant': variant, 'ours': ours}
            return detail
        if what == 'stored':
            self.current = dict(detail, ours=True)
            return detail['number']
        if what == 'list':
            raise PreviewRefused(f'{NOT_PREVIEWED}: the Floor’s capture store could not be read '
                                 f'({floor_capture_store_words(detail.status)}). {UNCHANGED}')
        if what == 'full':
            raise PreviewRefused(f'{NOT_PREVIEWED}: the Floor’s capture store has no free number for it. {UNCHANGED} '
                                 'Remove a capture from the store to preview here.')
        if what == 'held':
            raise PreviewRefused(f'{NOT_PREVIEWED}: the free store numbers left ({floor_capture_store.models_words(detail)}) '
                                 'are kept for captures still to go to the store, or a preset plays them. ' + UNCHANGED)
        if what == 'users':
            raise PreviewRefused(f'{NOT_PREVIEWED}: no free store number could be checked against your presets just now '
                                 f'({detail}). {UNCHANGED}')
        result, cleaned = detail
        words = floor_capture_store_words(result.status, getattr(result, 'code', None))
        raise PreviewRefused(f'{NOT_PREVIEWED}: {words}. ' + (UNCHANGED if cleaned else
                             'Its file is taken off the Floor’s capture store again later.'))

    def promotes(self, variant):
        """Put on Floor of this version while its preview plays: the number becomes the capture's (keep_on_floor), with
        no second upload. Only the original: the converted file a preview plays is the one the library makes of it."""
        current = self.current
        return current is not None and variant == 'original' and current['variant'] == 'original'

    def keep_on_floor(self, library, identity, current):
        """After tone_view.js kept the block on the preview's number (storeKeep): the library's record of this capture's
        version is that number, on the Floor. Returns the words."""
        import nam_library
        self._drop(current)
        library.record_floor_result(nam_library.store_key(identity, current['variant']), 'done', state='on-floor',
                                    idx=current['number'], cid=bytes.fromhex(current['cid']))
        return (f'Put on Floor: Model {current["number"]} in the Floor’s capture store. This block plays it now; '
                'save the preset to keep it there.')

    def as_lite(self, number, dsp, block, model, slot):
        """tone_view.js (settings optimizedPreview): the preview at number plays on a block made a NAM A2 Lite for it, which
        was model on slot. Kept in its record until the preview ends, for the words after a close or a crash during it."""
        record = self._ours(number)
        if record is None:
            return
        self._add({**record, 'asLite': {'dsp': dsp, 'block': block, 'model': model, 'slot': slot}})

    def leftover_words(self):
        """After a close or a crash during a preview "as Lite": what was left changed in the Floor's edit buffer ('' when
        nothing was). Its borrowed number stays while that preset plays it."""
        with self._records_lock:
            lefts = [r['asLite'] for r in self.records if isinstance(r.get('asLite'), dict)]
        if not lefts:
            return ''
        names = floor_firmware.BLOCK_NAMES
        parts = [f'path {x["dsp"] + 1}, {names.get(x["model"], "NAM")} on Model {x["slot"]}' for x in lefts[:3]]
        return ('HX Edit Unbound closed while a preview played “as Lite”: the block it played on is still a NAM A2 Lite in '
                'the preset loaded then (it was ' + '; '.join(parts) + '). Load that preset again without saving to get it '
                'back, or change the block back in HX Edit.')

    def ended(self, number, cid, state):
        """tone_view.js: the block no longer plays the preview (state 'restored' or 'detached'), or it keeps it ('kept': a
        preset saved while it played, or Put on Floor). From Frida's message thread: the number is emptied on a thread
        of its own (named as a click's, so the close waits for it). Returns that thread, or None."""
        current = self.current
        if current is not None and current['number'] == number:
            self.current = None
        record = self._ours(number, cid if isinstance(cid, str) else None)
        self.trace({'event': 'ended', 'state': str(state)[:20], 'ours': record is not None})
        if record is None:
            return None                         # (the same capture was in the store already: it stays, the player's)
        if state == 'kept':
            self._drop(record)
            return None
        return self.release_later()

    def unplayed(self, number):
        """The block never moved to the number (tone_view.js refused, or put it back at once): it comes off again."""
        current = self.current
        if current is not None and current['number'] == number:
            self.current = None
        return self.release_later() if self._ours(number) is not None else None

    def release_later(self, delay=0.0):
        def work():
            if delay:
                threading.Event().wait(delay)
            with self._lock:
                self._release_all()
        thread = threading.Thread(target=work, name=floor_capture_store.QUEUE_THREAD, daemon=True)
        thread.start()
        return thread

    def clean(self, delay=5.0):
        """The numbers left borrowed by an earlier launch (it closed or crashed during a preview): emptied once HX Edit
        has read the loaded preset (delay), each only while it still holds exactly that file and no preset it knows plays
        it. Returns the thread, or None when there is nothing to do."""
        return self.release_later(delay) if self.records else None

    def _release_all(self, keep=None):
        """Empty every borrowed number but the one playing (and keep's: the store id of the capture about to play). The
        caller holds self._lock."""
        playing = self.current['number'] if self.current is not None else None
        with self._records_lock:
            todo = [dict(r) for r in self.records if r['number'] != playing and r['cid'] != keep]
        if not todo or not self.offered:
            return
        free = [r for r in todo if not self.live.number_refusal(r['number'], r['variant'], self.floor)]
        if not free:
            self.trace({'event': 'release', 'what': 'in-use', 'left': len(todo)})
            return

        def job(client):
            listed = client.list()
            if not listed.ok or not isinstance(listed.data, list):
                return []
            done = []
            for record in free:
                entry = next((e for e in listed.data if e.idx == record['number']), None)
                if not matches(entry, record):
                    done.append(record)         # (empty, or something else there now: not ours to delete)
                    continue
                result = client.delete(bytes.fromhex(record['cid']), record['number'], kind=record['kind'])
                if result.ok:
                    done.append(record)
            return done
        value, why = self.live.run_job(self.floor, job)
        for record in value or ():
            self._drop(record)
        self.trace({'event': 'release', 'what': 'done' if value is not None else 'not-run', 'released': len(value or ()),
                    'left': len(todo) - len(value or ()), 'why': (why or '')[:60]})


def floor_capture_store_words(status, code=None):
    """A store status (or a reason code of floor_store_live) in plain words."""
    import floor_store_live
    if status == 'failed' and isinstance(code, int):
        return f'the Floor refused it (error {code}: {floor_store_live.ERROR_TEXT.get(code, "refused")})'
    return floor_store_live.STATUS_WORDS.get(status) or floor_store_live.plain(status)
