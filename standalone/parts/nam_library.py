"""The library the pages and the Floor's store work with: capturelibrary's captures, with the versions of a capture, its
picture and instrument, and what the catalog remembers of the Floor."""
import base64
import datetime
import hashlib
import json
import logging
import os
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from capture_icons import UPLOADED, icon_for, known_icons
from capture_icons import pick as pick_icon
from capturelibrary import SLOT_NAME_LENGTH as IR_NAME_LIMIT  # noqa: F401  (floor_inventory takes it from here)
from capturelibrary import CaptureLibrary, CatalogError, _delete
from capturelibrary import _patiently as patiently
from floor_inventory import inspect_payload
from floor_lite_store import VARIANT_NAMES as STORE_NAMES
from floor_store_contract import LITE_VARIANTS

FOLDER = CaptureLibrary().folder                        # (the usual one)
_log = logging.getLogger(__name__)

GEARS = {'amp': 'Amp', 'amp-cab': 'Amp + cab', 'pedal': 'Pedal', 'preamp': 'Preamp',
         'cab': 'Cab capture', 'studio': 'Studio', 'outboard': 'Outboard', 'experimental': 'Experimental',
         'space': 'Space', 'pedal-amp': 'Pedal + amp', 'amp-pedal-cab': 'Pedal + amp + cab', '': 'Unsorted'}
INSTRUMENTS = {'guitar': 'Guitar', 'bass': 'Bass', 'any': 'Both'}   # 'any' is shown as Both
# Optimized versions of one capture (PRODUCT-VISION "Optimize: versions of one capture"): kept next to
# the original as <identity>.<key><ext>, recorded under the original's catalog entry; the original is
# never replaced. key -> (chip label, file type, the Floor block that plays it)
VERSIONS = {'pedal': ('Pedal', '.wav', 'NAM Pedal'), 'light16': ('Light', '.nam', 'NAM Lite 16'),
            'light14': ('Lighter', '.nam', 'NAM Lite 14')}
# A version whose fit error (ESR against the original) is above this is shown as "may sound different".
# Upstream measured boosts and overdrives at 0.4-1.7%, a fuzz at 6%, amps at 10-18%.
SOUNDS_SAME_ERROR = 0.03
# Amps, cabs and amp rigs are split by instrument (like HX Edit's own Amp and Preamp categories);
# pedals, studio gear and the rest suit either and default to Any.
AMP_GEARS = {'amp', 'amp-cab', 'preamp', 'cab', 'pedal-amp', 'amp-pedal-cab', ''}
# A capture is for bass only when its name says so: the word "bass" or well-known bass gear. Whole
# words only, so a Fender Bassman or Bassbreaker (guitar amps) stays guitar.
BASS_NAME = re.compile(r'(?<![a-z0-9])(bass|svt|darkglass|aguilar|markbass|gallien[- ]?krueger|b7k)(?![a-z0-9])',
                       re.IGNORECASE)


# The Floor's own-captures store (floor_capture_store.py): what the catalog remembers per capture, as
# entry['floorStore'] = {state, idx, crc, queued, queuedAt, message}.
#   state: pending (a send is queued, nothing on the Floor yet), on-floor, needs-resend (the Floor holds it for another
#          firmware's value map), damaged. idx: the Floor's store number. crc: of the values it was sent as.
#   queued: the action the next start of HX Edit Unbound runs: send, remove, or play (test firmware: SELECT).
#   message: the last result worth saying, shown instead of the waiting text until the action goes through.
# Nothing here talks to the Floor: the launcher's store session does (floor_capture_store.run_store_session).
FLOOR_ACTIONS = ('send', 'remove', 'play')
FLOOR_STATES = ('pending', 'on-floor', 'needs-resend', 'damaged')
FLOOR_WAITING = {'send': 'Waiting: goes to the Floor when HX Edit Unbound closes, or at its next start',
                 'remove': 'Waiting: comes off the Floor when HX Edit Unbound closes, or at its next start',
                 'play': 'Waiting: plays on the Floor from the next start of HX Edit Unbound'}
FLOOR_NOT_A2_FULL = 'Not an A2 Full capture (8 channels needed)'
FILE_GONE = 'The capture file is gone'                  # (the words a Lite send has: floor_lite_store.source_path)
FLOOR_NEEDS_RESEND = 'Made for another firmware: will be re-sent'
FLOOR_DAMAGED = 'Damaged on the Floor: remove it, then send it again'
FLOOR_OLDER = 'Model {idx} holds an older version: remove it, or put this version on the Floor to replace it'


def floor_cid(identity):
    """The capture's id on the Floor: the first 16 bytes of the SHA-256 of its .nam (the library's identity)."""
    return bytes.fromhex(identity)[:16]


def full_cid(identity, entry=None):
    """The store id of this library row's Full: the id the converter gives it, from the .nam it converts (the first 16
    bytes of that file's SHA-256). A .nam row's own identity; a kept WAV's attached original .nam (attach_original), as
    the WAV's own identity is no .nam's. Every place that looks for a row's Full on the Floor goes through this."""
    original = entry.get('original') if isinstance(entry, dict) and entry.get('format', '.nam') == '.wav' else None
    return floor_cid(original if isinstance(original, str) and re.fullmatch('[0-9a-f]{64}', original) else identity)


# NAM Lite captures in the Floor's store (a Floor whose 0x4f store table lists the Lite kinds: floor_firmware.lite_store).
# Each Lite variant of a capture is its own store file with its own number and its own record, beside the Full's
# floorStore (which stays as it is, so a catalog shared with older builds keeps its Full marks):
#   entry['floorLite'] = {variant: {state, idx, crc, cid, queued, queuedAt, message}}
#   variant: 'original' (the capture itself, as A2 Lite), 'light16', 'light14', 'pedal' (floor_store_contract.LITE_VARIANTS)
#   cid: the store file's id (32 hex digits; floor_lite_store.lite_cid of the payload it was sent as)
#   stale: True when the version was made again (other bytes) or removed after it was stored: the Floor's copy is an older
#          version, never this variant's number for a block (tone_preview.stored_number); a LIST that lists it keeps it
#          stale (it can be removed); a send takes it off first (floor_capture_store._run_item), then sends the new one
# A queued action, its progress and its result are keyed by a store key: the identity for the Full, "<identity>:<variant>"
# for a Lite variant (store_key / split_store_key).
# A version's name on a Floor whose store holds its captures: the block that plays it (engine_badge.js ENGINE_STORE_NAMES)
# (a Floor without the store: the words it always had)
IR_BUILD_NAMES = {'full': 'Full', 'original': 'Lite', 'light16': 'Light 16', 'light14': 'Lighter 14', 'pedal': 'Pedal'}


def store_key(identity, variant='full'):
    """The store key of a capture's variant ('full': the identity itself)."""
    return identity if variant in (None, 'full') else f'{identity}:{variant}'


def split_store_key(key):
    """(identity, variant) of a store key; ValueError for a variant this editor does not know."""
    if not isinstance(key, str):
        raise ValueError('Not a capture')
    identity, _, variant = key.partition(':')
    if not variant:
        return identity, 'full'
    if variant not in LITE_VARIANTS:
        raise ValueError(f'Unknown capture version: {variant}')
    return identity, variant


def _wav_store_cid(path):
    """The Lite store id of a converted capture WAV's payload (floor_lite_store.wav_cid), or None. It never raises: one
    damaged file must not hide the library (a WAV cut off inside its samples raises struct.error there)."""
    import floor_lite_store
    try:
        return floor_lite_store.wav_cid(path)
    except Exception:
        return None


def _cid_from_hex(value):
    """A store id kept in a record (32 hex digits) as 16 bytes, or None."""
    if isinstance(value, str) and re.fullmatch('[0-9a-f]{32}', value):
        return bytes.fromhex(value)
    return None


def _record_of(entry, variant):
    """The catalog's record for one variant of an entry (a dict), or None."""
    if not isinstance(entry, dict):
        return None
    if variant == 'full':
        store = entry.get('floorStore')
    else:
        lite = entry.get('floorLite')
        store = lite.get(variant) if isinstance(lite, dict) else None
    return store if isinstance(store, dict) else None


def _set_record(entry, variant, store):
    """Put (store: a dict) or drop (None) one variant's record."""
    if variant == 'full':
        if store is None:
            entry.pop('floorStore', None)
        else:
            entry['floorStore'] = store
        return
    lite = dict(entry.get('floorLite')) if isinstance(entry.get('floorLite'), dict) else {}
    if store is None:
        lite.pop(variant, None)
    else:
        lite[variant] = store
    if lite:
        entry['floorLite'] = lite
    else:
        entry.pop('floorLite', None)


def _write_through(path, data):
    """Write a file and have it on the disk before going on."""
    with path.open('wb') as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def _mark_of(path):
    """The mark that says a file is still to be deleted (Library._delete_or_mark)."""
    return path.with_name(path.name + '.gone')


def _mark_older(entry, key):
    """A version made again or removed: its variant's record of a copy already in the store (one with a store id) is
    marked stale (the module's floorLite note); a send still only waiting converts the new file when it goes."""
    if key not in LITE_VARIANTS:
        return
    held = ((entry.get('floorAmp') or {}).get('versions') or {}).get(key) if isinstance(entry.get('floorAmp'), dict) else None
    if isinstance(held, dict) and held.get('state') == 'on-floor':
        held['stale'] = True                    # (one amp, one number: its slot holds the older one, floor_amps)
    record = _record_of(entry, key)
    if record is not None and record.get('cid') and record.get('state') in ('on-floor', 'needs-resend', 'damaged'):
        _set_record(entry, key, dict(record, stale=True))


def floor_store_text(store):
    """The words on a capture's row for its Floor store state ('' when there is nothing to say). A stored capture is
    "Model N": the number it plays on the Floor's Model knob (the store's user number)."""
    if not isinstance(store, dict):
        return ''
    if store.get('live'):                       # being sent or removed now (Library.set_floor_progress)
        return str(store['live'])
    if store.get('message'):
        return str(store['message'])
    if store.get('queued') in FLOOR_WAITING:
        return FLOOR_WAITING[store['queued']]
    state, idx = store.get('state'), store.get('idx')
    if store.get('stale') and isinstance(idx, int):
        return FLOOR_OLDER.format(idx=idx)
    if state == 'on-floor' and isinstance(idx, int):
        return f'Model {idx}'
    if state == 'needs-resend':
        return FLOOR_NEEDS_RESEND
    if state == 'damaged':
        return FLOOR_DAMAGED
    return ''


FLOOR_NOWHERE = 'Not on the Floor'


def floor_where(entry, lite_store=False):
    """Where a capture is on the Floor, in one line: "Lite: IR 12 · Full: Model 3", "Lite: IR 12, 40", "Full: Model 3
    (to re-send)", or "Not on the Floor". entry: a library entry as Library.entries() decorates it (irSlots: the User IR
    slots read back or remembered; floorStore: the capture store; floorLite: its Lite variants in the store, "Light 16:
    Model 40"). lite_store: the Floor keeps Lite captures in its store (floor_firmware.lite_store), so a capture still in a
    User IR slot is there from before and is said so ("IR 12 (old: move it)")."""
    if not isinstance(entry, dict):
        return FLOOR_NOWHERE
    parts = []
    slots = [slot for slot in entry.get('irSlots') or [] if isinstance(slot, int)]
    if slots:
        parts.append('Lite: IR ' + ', '.join(str(slot) for slot in sorted(slots)) + (' (old: move it)' if lite_store else ''))
    marks = {'needs-resend': ' (to re-send)', 'damaged': ' (damaged)'}
    # (a store build: in the badges' one order, A2 Lite, Lite 16, Lite 14, Pedal, Full; elsewhere the Full first, as before)
    for variant in (LITE_VARIANTS + ('full',) if lite_store else ('full',) + LITE_VARIANTS):
        store = _record_of(entry, variant) or {}
        idx, state = store.get('idx'), store.get('state')
        if isinstance(idx, int) and state in ('on-floor', 'needs-resend', 'damaged'):
            parts.append(f'{(STORE_NAMES if lite_store else IR_BUILD_NAMES)[variant]}: Model {idx}' + (' (older version)' if store.get('stale')
                                                                      else marks.get(state, '')))
    return ' · '.join(parts) or FLOOR_NOWHERE


def floor_models(entry):
    """{variant: store number} of the copies the Floor's capture store holds of a capture ('full', and each Lite variant:
    floor_store_contract.LITE_VARIANTS), from its records (brought in line with each whole LIST: reconcile_floor_list).
    Each version is a store file of its own at its own number; one waiting to go has none yet."""
    models = {}
    for variant in ('full',) + LITE_VARIANTS:
        store = _record_of(entry, variant) or {}
        if isinstance(store.get('idx'), int) and store.get('state') in ('on-floor', 'needs-resend', 'damaged'):
            models[variant] = store['idx']
    return models


_FULL_CAPABLE = {}


def full_capable(path):
    """Whether the NAM A2 Full can play a .nam, at a quick look: it holds an A2 8-channel WaveNet (the first WaveNet, or
    SlimmableContainer submodel, whose first layer array has 8 channels: one layer array, bottleneck 8, input and
    condition size 1, the 16-tap biased 1-channel head). True / False (also for a file that cannot be read, or is not
    shaped as a model; None when it is not there). It never raises: one odd file must not hide the library. The converter
    still decides at Put on Floor (FLOOR_NOT_A2_FULL). Remembered per file, its size and time."""
    try:
        stat = Path(path).stat()
    except (OSError, TypeError):
        return None
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _FULL_CAPABLE:
        try:
            capable = _a2_full_model(json.loads(Path(path).read_bytes().decode('utf-8-sig')))
        except Exception:                   # (unreadable or odd: not offered as a Full, and not read again until it changes)
            capable = False
        _FULL_CAPABLE[key] = capable
    return _FULL_CAPABLE[key]


def _a2_full_model(model):
    if not isinstance(model, dict):
        return False
    subs = ([s.get('model') if isinstance(s, dict) else None for s in (model.get('config') or {}).get('submodels') or []]
            if model.get('architecture') == 'SlimmableContainer' else [model])
    for sub in subs:
        try:
            layers = sub['config']['layers']
            if sub.get('architecture') != 'WaveNet' or layers[0]['channels'] != 8:
                continue
        except (KeyError, IndexError, TypeError, AttributeError):
            continue
        first, head = layers[0], layers[0].get('head') or {}
        return (len(layers) == 1 and first.get('bottleneck') == 8 and first.get('input_size') == 1
                and first.get('condition_size') == 1 and head.get('kernel_size') == 16 and head.get('bias') is True
                and head.get('out_channels') == 1)
    return False


def version_quality(error):
    """'same', 'different', or 'unknown' when the fit reported no error."""
    if not isinstance(error, (int, float)) or error != error or error < 0:
        return 'unknown'
    return 'same' if error <= SOUNDS_SAME_ERROR else 'different'


def instrument_auto(entry):
    """'bass' when the capture's name says bass; else 'guitar' for amps and cabs, 'any' for the rest."""
    if BASS_NAME.search(f"{entry.get('name') or ''} {entry.get('irName') or ''}"):
        return 'bass'
    return 'guitar' if (entry.get('gear') or '') in AMP_GEARS else 'any'


def instrument_of(entry):
    """The user's choice if there is one, else the automatic one."""
    chosen = entry.get('instrument')
    return chosen if chosen in INSTRUMENTS else instrument_auto(entry)


MAX_NAM_FILE = 64 * 1024 * 1024


def check_nam(data):
    """Raise ValueError unless data is a NAM model file (.nam: JSON with an architecture and its weights)."""
    if len(data) > MAX_NAM_FILE:
        raise ValueError('too large for a NAM capture')
    try:
        model = json.loads(data.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError('not a NAM capture (not a .nam model file)') from None
    if not isinstance(model, dict) or not isinstance(model.get('architecture'), str) or not isinstance(model.get('weights'), list):
        raise ValueError('not a NAM capture (no model architecture and weights)')


class Library(CaptureLibrary):
    def __init__(self, folder=None):
        super().__init__(folder, wav_identity=lambda data: inspect_payload(data)['contentId'])
        self.pictures = self.folder / 'pictures'   # uploaded gear pictures, u_<hash>.png
        self._memory = Lock()           # for what is known of this run only, below; the catalog has the core's lock
        self._slot_inventory = {'entries': [], 'state': 'unverified', 'generation': -1, 'remembered': set()}
        self._payload_index = {}
        self._store_cids = {}           # {Lite store id (16 bytes): (identity, None)} of the conversions registered
        self._content_cids = {}         # {payload content id: Lite store id (16 bytes)} of the same conversions
        self._checked_cids = {}         # {payload content id: (store id, variant)} from bytes read back this launch
        self._floor_progress = {}      # a capture being sent to or removed from the Floor now: its row's words
        self._tidy()

    def _tidy(self):
        """What was left undone is ended at the next opening: a re-make of a version stopped half way (add_version), and
        a removed file that could not be deleted (_delete_or_mark). Never raises."""
        try:
            parts = [path for path in self.folder.glob('*.part') if _NEW_VERSION.fullmatch(path.name)]
            marks = [path for folder in (self.folder, self.pictures) for path in folder.glob('*.gone')
                     if _GONE.fullmatch(path.name)]
            if not (parts or marks) or not self.catalog.is_file():
                return
            with self._changing() as entries:
                for path in parts + marks:
                    try:
                        if path.suffix == '.part':
                            self._settle(path, path.name[:64], entries)
                        else:
                            self._delete_marked(path, entries)
                    except OSError as error:            # (still held: the next opening tries again)
                        _log.warning('%s: %s', path, error)
        except (OSError, ValueError) as error:
            _log.warning('what was left undone in the library: %s', error)

    def _delete_marked(self, mark, entries):
        """Delete the file a mark names, unless the catalog names it again; then the mark."""
        target = mark.with_suffix('')
        if mark.parent == self.pictures:
            wanted = any(entry.get('icon') == target.stem for entry in entries.values())
        else:
            identity, key = target.name.split('.')[:2]
            versions = (entries.get(identity) or {}).get('versions')
            wanted = isinstance(versions, dict) and key in versions
        if not wanted:
            target.unlink(missing_ok=True)
        _delete(mark)

    def _delete_or_mark(self, path):
        """Delete a file the catalog no longer names. One that cannot be deleted is marked (<name>.gone) and deleted at
        a later opening."""
        try:
            patiently(lambda: path.unlink(missing_ok=True))
        except OSError as error:
            _log.warning('%s could not be deleted (%s): tried again at the next opening', path, error)
            try:
                _mark_of(path).touch()
            except OSError as failed:
                _log.warning('%s stays: %s', path, failed)

    def _settle(self, part, identity, entries):
        """The new file of a version, left beside it: put in place when the catalog's record is of these bytes (it was
        written, the swap was not done), else thrown away. The caller holds the lock."""
        if not part.is_file():
            return
        entry = entries.get(identity)
        versions = entry.get('versions') if isinstance(entry, dict) else None
        record = versions.get(part.name.split('.')[1]) if isinstance(versions, dict) else None
        if isinstance(record, dict) and record.get('sha256') == hashlib.sha256(part.read_bytes()).hexdigest():
            target = part.with_suffix('')
            try:
                differs = patiently(target.read_bytes) != patiently(part.read_bytes)
            except FileNotFoundError:
                differs = False
            if differs:             # (the old file can have gone to the Floor since the stop: that copy is the older one)
                _mark_older(entry, part.name.split('.')[1])
                self._write(entries)
            patiently(lambda: part.replace(target))
        else:
            _delete(part)

    def remove_many(self, identities):
        """As the core's, and with what is left beside a removed capture's versions (.part, .gone), which it keeps."""
        identities = list(identities)
        removed = super().remove_many(identities)
        try:
            with self.lock:
                entries = self._read(for_write=True)
                for identity in identities:
                    if re.fullmatch('[0-9a-f]{64}', str(identity)) and identity not in entries:
                        for path in (*self.folder.glob(f'{identity}.*.part'), *self.folder.glob(f'{identity}.*.gone')):
                            _delete(path)
        except (OSError, ValueError) as error:          # (they are removed: this must not say otherwise)
            _log.warning('what was left beside removed captures stays: %s', error)
        return removed

    @contextmanager
    def _changing(self) -> Iterator[dict]:
        """The entries, to be changed and given to _write; nobody else changes the library meanwhile."""
        with self.lock:
            yield self._read(for_write=True)

    def catalog_problem(self):
        """Why the catalog cannot be read right now, in plain words, or None (it reads, or there is none yet).
        _read gives a view {} for both, so the Workbench says this instead of "No captures yet"."""
        try:
            self._load()
        except CatalogError as error:
            why = error.__cause__
            if isinstance(why, OSError):
                return f"its list of captures could not be opened: {why.strerror or why}"
            return 'its list of captures is damaged'
        return None

    def entries(self):
        """Local captures, decorated with this running editor's evidence only."""
        entries = self._read()
        versions_by_content = self.version_payloads(entries)
        with self._memory:
            payload_index = {identity: set(payloads) for identity, payloads in self._payload_index.items()}
            slot_inventory = dict(self._slot_inventory)
            floor_progress = dict(self._floor_progress)
        for identity, entry in entries.items():
            original = self.original_path(identity, entry)
            entry['canTrain'] = entry.get('format', '.nam') == '.nam' or original is not None
            # (whether the NAM A2 Full can play it: its original .nam at a quick look, full_capable)
            entry['fullCapable'] = full_capable(original) if original is not None else False
            versions = entry.get('versions')
            entry['versions'] = {key: dict(value, quality=version_quality(value.get('error')))
                                 for key, value in (versions.items() if isinstance(versions, dict) else ())
                                 if key in VERSIONS and isinstance(value, dict)}
            # (a default whose file is gone is not offered; the catalog keeps the choice, should the file come back)
            if 'defaultVersion' in entry and not self._version_there(identity, entry['defaultVersion']):
                del entry['defaultVersion']
            payloads = payload_index.get(identity, set())
            entry['irSlots'] = sorted({slot for slot, content in slot_inventory['entries']
                                       if content in payloads})
            # User IR slots holding a version that plays as an IR (the NAM Pedal model), by version
            entry['versionSlots'] = {key: sorted({slot for slot, content in slot_inventory['entries'] if content == wanted})
                                     for wanted, (owner, key) in versions_by_content.items() if owner == identity}
            entry['slotState'] = slot_inventory['state']
            # Slots shown from this PC's memory, not read back on this connection (R8): read again before Use on Floor.
            entry['rememberedSlots'] = [slot for slot in entry['irSlots'] if slot in slot_inventory['remembered']]
            if identity in floor_progress and isinstance(entry.get('floorStore'), dict):
                entry['floorStore'] = dict(entry['floorStore'], live=floor_progress[identity])
            for variant in LITE_VARIANTS:
                record = _record_of(entry, variant)
                if record is not None and store_key(identity, variant) in floor_progress:
                    _set_record(entry, variant, dict(record, live=floor_progress[store_key(identity, variant)]))
        return entries

    def floor_record(self, key):
        """The catalog's record of one store key (entries(): with its progress while it is being sent), or None."""
        try:
            identity, variant = split_store_key(key)
        except ValueError:
            return None
        return _record_of(self.entries().get(identity), variant)

    def set_floor_progress(self, identity, words):
        """A capture going to the Floor (or coming off it) while HX Edit is open (floor_store_live): its row says `words`
        until this is called again with None. Kept in memory only: the catalog says what is queued and what is stored."""
        with self._memory:
            if words:
                self._floor_progress[identity] = str(words)
            else:
                self._floor_progress.pop(identity, None)
        self.changed()

    def _source(self, identity, entry):
        if not isinstance(identity, str) or len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('Invalid local capture identity')
        extension = entry.get('format', '.nam')
        if extension not in ('.nam', '.wav'):
            raise ValueError('Unsupported local capture format')
        source = self.folder / (identity + extension)
        if source.is_symlink() or source.resolve().parent != self.folder.resolve():
            raise ValueError('Local capture path changed')
        return source, extension

    def original_path(self, identity, entry=None):
        """The capture's original .nam (what Optimize and lighter versions start from): a .nam entry's own file,
        or the original attached to a kept WAV (attach_original). None when there is none."""
        entry = self._read().get(identity) if entry is None else entry
        if not isinstance(entry, dict):
            return None
        if entry.get('format', '.nam') == '.nam':
            try:
                return self._source(identity, entry)[0]
            except ValueError:
                return None
        original = entry.get('original')
        if not isinstance(original, str) or len(original) != 64 or any(c not in '0123456789abcdef' for c in original):
            return None
        path = self.folder / f'{original}.nam'
        return path if path.is_file() and not path.is_symlink() else None

    def register_payload(self, identity, wav):
        """Index a known conversion without changing the user's capture/catalog."""
        entry = self._read().get(identity)
        if entry is None:
            raise ValueError('Library capture identity changed')
        source, extension = self._source(identity, entry)
        if not source.is_file():
            raise ValueError('Library capture identity changed')
        original = source.read_bytes()
        actual = inspect_payload(original)['contentId'] if extension == '.wav' else hashlib.sha256(original).hexdigest()
        if actual != identity:
            raise ValueError('Library capture identity changed')
        found = inspect_payload(Path(wav).read_bytes())
        if found['kind'] != 'nam':
            raise ValueError('Converted capture is not a NAM payload')
        with self._memory:
            self._payload_index.setdefault(identity, set()).add(found['contentId'])
            cid = _wav_store_cid(wav)
            if cid is not None:                 # (its id as a Lite store file: floor_lite_store.lite_cid)
                self._store_cids[cid] = (identity, None)
                self._content_cids[found['contentId']] = cid
        self.changed()
        return found['contentId']

    def payload_metadata(self):
        entries = self._read()
        with self._memory:
            payload_index = {identity: set(payloads) for identity, payloads in self._payload_index.items()}
        metadata = {payload: dict(id=identity, name=entries[identity].get('name', ''),
                                  gear=entries[identity].get('gear', ''), instrument=instrument_of(entries[identity]),
                                  icon=icon_for(entries[identity], self.pictures))
                    for identity, payloads in payload_index.items() if identity in entries
                    for payload in payloads}
        # A version installed in a slot is the same capture to the player, marked with its version, so a slot
        # holding the Pedal model is never taken for the original (nam_view.verifiedCaptureSlot compares both).
        for payload, (identity, key) in self.version_payloads(entries).items():
            entry = entries[identity]
            metadata.setdefault(payload, dict(id=identity, version=key, name=f"{entry.get('name', '')} ({VERSIONS[key][0]})",
                                              gear=entry.get('gear', ''), instrument=instrument_of(entry),
                                              icon=icon_for(entry, self.pictures)))
        # A Floor whose store holds its Lite captures (a catalog with floorLite records; none on every other Floor, whose
        # metadata is exactly as before): a payload's store number, when the catalog's record from the store's last LIST
        # holds the same store id and kind at it (its version's record, on-floor). HX Edit's own drags and picker rows of
        # a User IR slot put that number on a block, never the IR slot's (nam_view liteStoreDrop).
        if any(isinstance(entry, dict) and entry.get('floorLite') for entry in entries.values()):
            ids = self.content_store_ids()
            for payload, meta in metadata.items():
                known = ids.get(payload)
                if known is None or known[1] != (meta.get('version') or 'original'):
                    continue
                record = _record_of(entries.get(meta['id']), known[1])
                if (record and record.get('state') == 'on-floor' and type(record.get('idx')) is int
                        and _cid_from_hex(record.get('cid')) == known[0]):
                    meta['store'] = record['idx']
        return metadata

    def version_payloads(self, entries=None):
        """{payload content id: (identity, version key)} of the kept versions that play as a User IR (.wav: the NAM
        Pedal model). Read from the version files, remembered by size and modification time. A .nam version (Light)
        is known by the payload it was converted to when it was last put on a block (register_version_payload)."""
        entries = self._read() if entries is None else entries
        found = {}
        for identity, entry in entries.items():
            versions = entry.get('versions')
            for key in (versions if isinstance(versions, dict) else ()):
                if key not in VERSIONS:
                    continue
                if VERSIONS[key][1] != '.wav':
                    payload = versions[key].get('payload') if isinstance(versions[key], dict) else None
                    if isinstance(payload, str) and re.fullmatch(r'[0-9a-f]{64}', payload):
                        found[payload] = (identity, key)
                    continue
                try:
                    path = self.version_path(identity, key)
                    status = path.stat()
                except (OSError, ValueError):
                    continue
                stamp = (str(path), status.st_size, status.st_mtime_ns)
                cache = self.__dict__.setdefault('_version_content', {})
                if stamp not in cache:
                    try:
                        cache[stamp] = inspect_payload(path.read_bytes())['contentId']
                    except (OSError, ValueError):
                        cache[stamp] = None
                if cache[stamp]:
                    found[cache[stamp]] = (identity, key)
        return found

    def set_slot_inventory(self, value):
        """Consume the native observer's accepted, atomic view; never load disk mappings."""
        if (not isinstance(value, dict) or type(value.get('epoch')) is not int
                or value['epoch'] < 0
                or value.get('state') not in ('verified', 'refreshing', 'unverified', 'partial')):
            return False
        def rows_of(rows):
            if not isinstance(rows, list):
                return None
            clean = []
            for row in rows:
                if (not isinstance(row, (list, tuple)) or len(row) != 2 or type(row[0]) is not int
                        or not 1 <= row[0] <= 127 or not isinstance(row[1], str)
                        or len(row[1]) != 64 or any(c not in '0123456789abcdef' for c in row[1])
                        or any(slot == row[0] for slot, _ in clean)):
                    return None
                clean.append(list(row))
            return clean
        clean = rows_of(value.get('entries'))
        if clean is None:
            return False
        # What still holds of them (nam_view: the ledger's confirmedEntries, read back on this connection since the last
        # invalidate). After a full invalidate the page keeps showing the earlier reads (entries) until its refresh commits,
        # while none of them holds any more: slot_contents trusts only these. Optional (absent: entries as they are).
        held = None
        if 'verified' in value:
            held = rows_of(value['verified'])
            if held is None:
                return False
            held = dict(held)
        # The slots of entries shown from memory only (nam_view: recalled, not read on this connection). Optional.
        remembered = value.get('remembered', [])
        if not isinstance(remembered, list) or any(type(slot) is not int for slot in remembered):
            return False
        with self._memory:
            if value['epoch'] < self._slot_inventory['generation']:
                return False
            self._slot_inventory = {'generation': value['epoch'], 'state': value['state'], 'entries': clean,
                                    'remembered': set(remembered), 'held': held}
        self.changed()
        return True

    def icon_for(self, entry):
        return icon_for(entry, self.pictures)

    def add_picture(self, data):
        """Keep an uploaded picture (a PNG of at most MAX_PICTURE pixels a side, already shrunk by the
        library page) and return its id. The same picture uploaded twice is kept once."""
        if len(data) > 512 * 1024 or data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
            raise ValueError('The picture must be a PNG made by the library window.')
        width, height = int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')
        if not (0 < width <= MAX_PICTURE and 0 < height <= MAX_PICTURE):
            raise ValueError(f'The picture must be at most {MAX_PICTURE} pixels a side.')
        ident = 'u_' + hashlib.sha256(data).hexdigest()[:16]
        path = self.pictures / f'{ident}.png'
        with self.lock:
            _delete(_mark_of(path))             # (uploaded again: no longer one to delete)
            if not path.is_file():
                self.pictures.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.tmp')
                try:
                    temporary.write_bytes(data)
                    patiently(lambda: temporary.replace(path))
                except BaseException:
                    _delete(temporary)
                    raise
        return ident

    def remove_picture(self, ident):
        """Delete an uploaded picture; the captures that used it go back to their automatic one.
        Built-in pictures cannot be deleted. Returns how many captures changed."""
        if not UPLOADED.fullmatch(str(ident or '')):
            raise ValueError('Only uploaded icons can be deleted.')
        with self._changing() as entries:
            users = [entry for entry in entries.values() if entry.get('icon') == ident]
            for entry in users:
                entry.pop('icon', None)
            if users:
                self._write(entries)
            self._delete_or_mark(self.pictures / f'{ident}.png')
        self.changed()
        return len(users)

    def set_icon(self, identity, icon):
        """The capture's picture, chosen in the library window; '' goes back to the automatic one."""
        if icon and icon not in known_icons() and not (
                UPLOADED.fullmatch(icon) and (self.pictures / f'{icon}.png').is_file()):
            raise ValueError(f'Unknown icon: {icon}')
        with self._changing() as entries:
            if icon:
                entries[identity]['icon'] = icon
            else:
                entries[identity].pop('icon', None)
            self._write(entries)
        self.changed()

    def set_instrument(self, identity, instrument):
        """'guitar', 'bass' or 'any' chosen by the user; '' or None goes back to automatic."""
        if instrument and instrument not in INSTRUMENTS:
            raise ValueError(f'Unknown instrument: {instrument}')
        with self._changing() as entries:
            if instrument:
                entries[identity]['instrument'] = instrument
            else:
                entries[identity].pop('instrument', None)
            self._write(entries)
        self.changed()

    def set_default(self, identity, key):
        """The version Load on Floor puts on a block: a kept version's key, or None / 'original' for the original."""
        if key in (None, '', 'original'):
            key = None
        elif key not in VERSIONS:
            raise ValueError(f'Unknown version: {key}')
        with self._changing() as entries:
            entry = entries[identity]
            if key is not None and key not in (entry.get('versions') or {}):
                raise ValueError('This capture has no such version.')
            if key is not None and not self._version_there(identity, key):
                raise ValueError("That version's file is gone.")
            if key is None:
                entry.pop('defaultVersion', None)
            else:
                entry['defaultVersion'] = key
            self._write(entries)
        self.changed()

    def default_version(self, identity):
        """The capture's default version: a kept version's key, else 'original'."""
        entry = self._read().get(identity) or {}
        key = entry.get('defaultVersion')
        there = key in VERSIONS and key in (entry.get('versions') or {}) and self._version_there(identity, key)
        return key if there else 'original'

    def _version_there(self, identity, key):
        try:
            return self.version_path(identity, key).is_file()
        except (OSError, ValueError, TypeError):
            return False

    def queue_floor_action(self, identity, action, *, check=None):
        """Queue 'send', 'remove' or 'play' for the next start. check(path): for a send, raises ValueError when the
        converter refuses the capture (it is then refused at once: FLOOR_NOT_A2_FULL); nothing is queued. Returns the row's
        words. A queued action replaces an earlier one. A send of a capture that is already on the Floor, a remove of one
        that is not, and a play of one that is not stored are refused (ValueError)."""
        if action not in FLOOR_ACTIONS:
            raise ValueError(f'Unknown Floor action: {action}')
        key = identity
        identity, variant = split_store_key(key)
        if variant != 'full':
            return self._queue_lite_action(identity, variant, action, check)
        path = self.original_path(identity) if action == 'send' else None
        if action == 'send':
            if path is None:
                raise ValueError('Only a capture with its original .nam can be sent to the Floor')
            if not path.is_file():
                raise ValueError(FILE_GONE)
            if check is not None:
                try:
                    check(path)
                except ValueError as error:
                    raise ValueError(FLOOR_NOT_A2_FULL) from error
        with self._changing() as entries:
            entry = entries[identity]
            store = dict(entry.get('floorStore') or {})
            state = store.get('state')
            if action == 'send':
                if state == 'on-floor':
                    raise ValueError('Already on the Floor')
                store['state'] = state if state in ('needs-resend', 'damaged') else 'pending'
            elif action == 'remove':
                if state not in ('on-floor', 'needs-resend', 'damaged'):
                    if state == 'pending':                  # still only waiting to go: taking it back is just that
                        entry.pop('floorStore', None)
                        self._write(entries)
                        store = None
                    else:
                        raise ValueError('Not on the Floor')
            elif state != 'on-floor' or not isinstance(store.get('idx'), int):
                raise ValueError('Not on the Floor')
            if store is not None:
                store.pop('message', None)
                store['queued'], store['queuedAt'] = action, time.time()
                entry['floorStore'] = store
                self._write(entries)
        self.changed()
        return floor_store_text(store)

    def _lite_source(self, identity, variant):
        import floor_lite_store
        return floor_lite_store.source_path(self, identity, variant)

    def _queue_lite_action(self, identity, variant, action, check):
        """queue_floor_action for a Lite variant: 'send' (its source file must be there; check(path) raises ValueError
        with the converter's own words when the variant cannot be a store file) or 'remove'. Not 'play'."""
        if action == 'play':
            raise ValueError('Only a Full capture plays from the store this way')
        if action == 'send':
            path = self._lite_source(identity, variant)          # (LiteStoreError is a ValueError: the words say why)
            if check is not None:
                check(path)
        with self._changing() as entries:
            entry = entries[identity]
            store = dict(_record_of(entry, variant) or {})
            state = store.get('state')
            if action == 'send':
                if state == 'on-floor' and not store.get('stale'):
                    raise ValueError('Already on the Floor')
                # (an older version's copy keeps its state and number: the send takes it off first)
                store['state'] = state if state in ('needs-resend', 'damaged') or store.get('stale') else 'pending'
            elif state not in ('on-floor', 'needs-resend', 'damaged'):
                if state != 'pending':
                    raise ValueError('Not on the Floor')
                _set_record(entry, variant, None)                # still only waiting to go: taken back
                self._write(entries)
                store = None
            if store is not None:
                store.pop('message', None)
                store['queued'], store['queuedAt'] = action, time.time()
                _set_record(entry, variant, store)
                self._write(entries)
        self.changed()
        return floor_store_text(store)

    def floor_queue(self):
        """What the next start has to do: [{id, action, state, idx, crc, path, cid}] oldest first. path: the original .nam
        (for a send; None when it is gone); cid: the Full's store id (full_cid, 32 hex digits). A Lite variant's item has id = its store key ("<identity>:<variant>") and
        also identity, variant and cid (its store id, 32 hex digits, once it was stored); path is its source file."""
        queue = []
        for identity, entry in self._read().items():
            store = entry.get('floorStore') if isinstance(entry, dict) else None
            if isinstance(store, dict) and store.get('queued') in FLOOR_ACTIONS:
                try:
                    path = self.original_path(identity, entry) if store['queued'] == 'send' else None
                    path = path if path is not None and path.is_file() else None
                except (ValueError, OSError):
                    path = None
                queue.append(dict(id=identity, action=store['queued'], state=store.get('state'), idx=store.get('idx'),
                                  crc=store.get('crc'), path=path, at=store.get('queuedAt') or 0,
                                  cid=full_cid(identity, entry).hex()))
            for variant in LITE_VARIANTS:
                record = _record_of(entry, variant)
                if record is None or record.get('queued') not in ('send', 'remove'):
                    continue
                try:
                    path = self._lite_source(identity, variant) if record['queued'] == 'send' else None
                except (ValueError, OSError):
                    path = None
                queue.append(dict(id=store_key(identity, variant), identity=identity, variant=variant,
                                  action=record['queued'], state=record.get('state'), idx=record.get('idx'),
                                  crc=record.get('crc'), cid=record.get('cid'), path=path,
                                  at=record.get('queuedAt') or 0, stale=bool(record.get('stale')),
                                  **({'keepAt': record['keepAt']} if isinstance(record.get('keepAt'), int) else {})))
        return sorted(queue, key=lambda item: (item['at'], item['id']))

    def record_floor_result(self, identity, outcome, *, state=None, idx=None, crc=None, message='', cid=None, keep_at=None):
        """What a queued action came to. outcome: 'done' (the action is over: state / idx / crc are the capture's new
        state; state None means it is no longer on the Floor), 'keep' (it stays queued; message says why) or 'drop' (it is
        given up; message says why). identity: a store key (a Lite variant's "<identity>:<variant>"); cid: a Lite
        variant's store id as sent (16 bytes or 32 hex digits), kept with its record. keep_at: the number a send that stays
        queued must go to (keepAt: its old copy was deleted from there; kept until it is done; False: given up, that number
        is taken)."""
        if outcome not in ('done', 'keep', 'drop'):
            raise ValueError(f'Unknown outcome: {outcome}')
        identity, variant = split_store_key(identity)
        with self._changing() as entries:
            entry = entries.get(identity)
            if not isinstance(entry, dict):
                return False
            store = dict(_record_of(entry, variant) or {})
            if outcome == 'done':
                if state is None:
                    store = None
                else:
                    store.update(state=state, idx=idx if idx is not None else store.get('idx'),
                                 crc=crc if crc is not None else store.get('crc'))
                    if variant != 'full' and cid is not None:
                        store['cid'] = cid.hex() if isinstance(cid, (bytes, bytearray)) else str(cid)
                    for key in ('queued', 'queuedAt', 'message', 'stale', 'keepAt'):
                        store.pop(key, None)
            else:
                if outcome == 'drop':
                    for key in ('queued', 'queuedAt'):
                        store.pop(key, None)
                store.setdefault('state', 'pending')
                if keep_at is False:
                    store.pop('keepAt', None)
                elif keep_at is not None:
                    store['keepAt'] = keep_at
                if message:
                    store['message'] = message
                else:
                    store.pop('message', None)
                if store['state'] == 'pending' and not store.get('queued') and not message:
                    store = None                           # a dropped send: nothing on the Floor, nothing waiting
            _set_record(entry, variant, store)
            self._write(entries)
        self.changed()
        return True

    def reconcile_floor_list(self, listed, *, requeue=True):
        """Bring the catalog in line with what the Floor's store holds ([floor_capture_store.StoreEntry]: cid, idx, crc,
        state). A capture it holds is on-floor, needs-resend (a send is queued for it at its number, so it is re-sent by
        itself) or damaged; one the catalog thought was there and is not loses its mark (a queued send stays pending, a
        queued remove is done). Returns how many captures changed.
        A list that is not whole changes nothing (returns 0): fewer entries than the Floor's total (listed.total, a
        floor_capture_store.Listing), or an entry without a 16-byte id or a number. Taking a short list as the store's
        whole content would clear on-floor marks and finish queued removes for captures that are still there.
        requeue: a capture that needs re-sending is queued to be sent by itself (the start and close sessions); False
        while HX Edit is open (floor_store_live), where nothing goes to the Floor unless it was clicked."""
        if listed is None:
            return 0
        total = getattr(listed, 'total', None)
        listed = list(listed)
        if isinstance(total, int) and len(listed) != total:
            return 0
        for entry in listed:
            cid, idx = getattr(entry, 'cid', None), getattr(entry, 'idx', None)
            if not isinstance(cid, (bytes, bytearray)) or len(cid) != 16 or not isinstance(idx, int):
                return 0
        # the Full is matched by its .nam's id among the Full files only (a Full and a Lite are different files: the
        # Floor's own rule compares the id and the kind)
        found = {bytes(entry.cid): entry for entry in listed if getattr(entry, 'kind', 1) in (None, 1)}
        lite_found = {bytes(entry.cid): entry for entry in listed if getattr(entry, 'kind', 1) not in (None, 1)}
        known = self._lite_contents() if lite_found else {}         # (read before the lock: it reads the catalog)
        changed = 0
        with self._changing() as entries:
            changed += self._reconcile_lite(entries, lite_found, known, requeue)
            for identity, entry in entries.items():
                if not isinstance(entry, dict) or not re.fullmatch('[0-9a-f]{64}', identity):
                    continue
                old = entry.get('floorStore') if isinstance(entry.get('floorStore'), dict) else None
                store = dict(old) if old else None
                on = found.get(full_cid(identity, entry))
                if on is not None:
                    state = {'ok': 'on-floor', 'needs-resend': 'needs-resend'}.get(on.state, 'damaged')
                    arrived = (store or {}).get('state') != 'on-floor'
                    store = dict(store or {}, state=state, idx=on.idx)
                    if on.crc is not None:
                        store['crc'] = on.crc
                    if state == 'on-floor' and store.get('queued') == 'send':
                        store.pop('queued'), store.pop('queuedAt', None)          # it is there: the send is over
                    if state == 'on-floor' and arrived and not store.get('queued'):
                        store.pop('message', None)                                 # (an old failure's words end here)
                    if state == 'needs-resend' and not store.get('queued') and requeue:
                        store['queued'], store['queuedAt'] = 'send', time.time()  # re-sent by itself (REPLACE)
                elif store is not None and store.get('state') != 'pending':
                    if store.get('queued') == 'send':
                        kept = dict(state='pending', queued='send', queuedAt=store.get('queuedAt'))
                        if store.get('message'):                                          # (why it is back in the queue)
                            kept['message'] = store['message']
                        store = kept
                    else:
                        store = None                                              # no longer on the Floor
                if store != old:
                    changed += 1
                    if store is None:
                        entry.pop('floorStore', None)
                    else:
                        entry['floorStore'] = store
            if changed:
                self._write(entries)
        if changed:
            self.changed()
        return changed

    def slot_contents(self, *, remembered=False):
        """{User IR slot: payload content id} of the slots HX Edit read back on this connection (the native observer's last
        view, set_slot_inventory); a slot shown from memory only is left out, unless remembered (the Lite migration's
        banner, which counts it: lite_migration_ui.detect). So is a slot whose read no longer holds (the page's verified
        list: after a full invalidate, until its refresh commits, the earlier reads are still shown but none holds)."""
        with self._memory:
            inventory = self._slot_inventory
            held = inventory.get('held')
            if remembered:
                return {slot: content for slot, content in inventory['entries']}
            return {slot: content for slot, content in inventory['entries']
                    if slot not in inventory['remembered'] and (held is None or held.get(slot) == content)}

    def remembered_slots(self):
        """The User IR slots shown from this PC's memory only (the native observer's last view): not read back on this
        connection."""
        with self._memory:
            return set(self._slot_inventory['remembered'])

    def content_store_ids(self):
        """{payload content id: (Lite store id (16 bytes), variant)}: what a NAM payload in a User IR slot is as a store file,
        for the payloads whose store id is known on this PC: this library's conversions registered this launch, its kept
        WAVs, its versions (a Light / Lighter one's storeCid, a Pedal one's file), and the rows of the migration's mapping
        beside the library (lite-to-store.json in the Migration folder: each row's content and cid, read from the IR slot's
        own bytes). The Workbench's Clear of an old IR-slot Lite asks the store's LIST for exactly that id and kind."""
        found = {}
        mapping = self.folder.parent / 'Migration' / 'lite-to-store.json'
        try:
            rows = json.loads(mapping.read_text(encoding='utf-8')).get('rows', [])
        except (OSError, ValueError, AttributeError):
            rows = []
        for row in rows if isinstance(rows, list) else ():
            if not isinstance(row, dict):
                continue
            content, cid, variant = row.get('content'), _cid_from_hex(row.get('cid')), row.get('variant')
            if (isinstance(content, str) and re.fullmatch('[0-9a-f]{64}', content) and cid is not None
                    and variant in LITE_VARIANTS):
                found[content] = (cid, variant)
        with self._memory:
            registered, checked = dict(self._content_cids), dict(self._checked_cids)
        found.update({content: (cid, 'original') for content, cid in registered.items()})
        files = self._lite_files()
        # (the Pedal versions last, as their own payloads: a kept WAV with the same payload is that Pedal)
        for pedal in (False, True):
            for identity, key, content, cid in files:
                if content is not None and (key is not None and VERSIONS[key][1] == '.wav') == pedal:
                    found[content] = (cid, key or 'original')
        found.update(checked)                                   # (worked out from the slot's own bytes: note_checked_ids)
        return found

    def note_checked_ids(self, ids):
        """Note {payload content id: (Lite store id (16 bytes), variant)} worked out from a User IR slot's own bytes read
        back this launch, each checked against its content id (lite_migration_ui): content_store_ids gives them too, so the
        Clear of an old IR-slot Lite is judged on the slot's bytes even when no file of this PC knows its store id. Memory
        only."""
        clean = {content: (cid, variant) for content, (cid, variant) in (ids or {}).items()
                 if isinstance(content, str) and re.fullmatch('[0-9a-f]{64}', content)
                 and isinstance(cid, bytes) and len(cid) == 16 and variant in LITE_VARIANTS}
        with self._memory:
            self._checked_cids.update(clean)

    def store_owner(self, cid, kind=1):
        """The library row (identity) whose capture the Floor's store holds with this store id and kind, or None: a Full by
        its .nam's id, a Lite or Pedal by its store record or a payload this library knows (as the Floor view matches
        them, workbench.store_slots_view). One this library remembers but no longer lists (deleted) is None."""
        cid, entries = bytes(cid), self.entries()
        if (kind or 1) == 1:
            return next((identity for identity, entry in entries.items() if re.fullmatch('[0-9a-f]{64}', identity)
                         and full_cid(identity, entry) == cid), None)
        found = (self._lite_contents().get(cid) or (None,))[0]
        if found in entries:
            return found
        for identity, value in entries.items():
            for record in (value.get('floorLite') or {}).values() if isinstance(value, dict) else ():
                if isinstance(record, dict) and record.get('cid') == cid.hex():
                    return identity
        return None

    def _lite_contents(self):
        """{store id (16 bytes): (identity, version key or None)} of every Lite payload this library knows: its registered
        conversions, its kept WAVs, its Pedal versions (their files) and its Light / Lighter versions (the store id kept when
        they were converted: register_version_payload). So a Lite the Floor holds is found although this PC did not send
        it (the migration from the IR slots sends what it reads back)."""
        with self._memory:
            known = dict(self._store_cids)
        for identity, key, _, cid in self._lite_files():
            known[cid] = (identity, key)
        return known

    def _lite_files(self):
        """[(identity, version key or None, payload content id or None, store id (16 bytes))] of the Lite payloads kept in
        this library, in catalog order: each kept WAV (its identity is its content id), each Pedal version (its file; its
        content id from version_payloads), each Light / Lighter version converted for the Floor (its storeCid and payload,
        register_version_payload). The one walk of content_store_ids and _lite_contents; files read once per size and
        modification time."""
        cache = self.__dict__.setdefault('_wav_cids', {})

        def cid_of(path):
            try:
                status = path.stat()
            except (OSError, ValueError):
                return None
            stamp = (str(path), status.st_size, status.st_mtime_ns)
            if stamp not in cache:
                cache[stamp] = _wav_store_cid(path)
            return cache[stamp]
        entries = self._read()
        pedal_contents = {(identity, key): content for content, (identity, key) in self.version_payloads(entries).items()
                          if VERSIONS[key][1] == '.wav'}
        files = []
        for identity, entry in entries.items():
            if not isinstance(entry, dict) or not re.fullmatch('[0-9a-f]{64}', identity):
                continue
            if entry.get('format') == '.wav':
                cid = cid_of(self.folder / f'{identity}.wav')
                if cid is not None:
                    files.append((identity, None, identity, cid))
            versions = entry.get('versions') if isinstance(entry.get('versions'), dict) else {}
            for key, value in versions.items():
                if key not in VERSIONS:
                    continue
                if VERSIONS[key][1] == '.wav':
                    cid, content = cid_of(self.version_path(identity, key)), pedal_contents.get((identity, key))
                else:
                    cid = _cid_from_hex(value.get('storeCid')) if isinstance(value, dict) else None
                    content = value.get('payload') if isinstance(value, dict) and isinstance(value.get('payload'), str) else None
                if cid is not None:
                    files.append((identity, key, content, cid))
        return files

    def _reconcile_lite(self, entries, found, known, requeue):
        """reconcile_floor_list for the Lite variants: a record whose store id the Floor lists is on-floor / needs-resend
        / damaged at its number; one the Floor no longer lists loses its mark (a queued send stays pending); a Lite file
        the library knows by its content (known) and has no record for gets one. Returns how many records changed."""
        import floor_lite_store
        changed = 0
        claimed = set()
        for identity, entry in entries.items():
            if not isinstance(entry, dict) or not re.fullmatch('[0-9a-f]{64}', identity):
                continue
            for variant in LITE_VARIANTS:
                old = _record_of(entry, variant)
                store = dict(old) if old else None
                cid = _cid_from_hex((store or {}).get('cid'))
                on = found.get(cid) if cid is not None else None
                if on is not None:
                    claimed.add(cid)
                    store = self._on_floor(store, on, requeue)
                elif store is not None and store.get('state') != 'pending':
                    if store.get('queued') == 'send':
                        kept = dict(state='pending', queued='send', queuedAt=store.get('queuedAt'))
                        if store.get('message'):
                            kept['message'] = store['message']
                        if isinstance(store.get('keepAt'), int):     # (the number its send must go to)
                            kept['keepAt'] = store['keepAt']
                        store = kept
                    elif isinstance(store.get('keepAt'), int) and store.get('queued') != 'remove':
                        # (a send whose old copy was deleted from that number and that is no longer queued: the link
                        # dropped after the DELETE. The next Put on Floor still goes there)
                        store = dict(state='pending', keepAt=store['keepAt'],
                                     **({'message': store['message']} if store.get('message') else {}))
                    else:
                        store = None
                if store != old:
                    changed += 1
                    _set_record(entry, variant, store)
        for cid, on in found.items():                  # Lite files on the Floor this library knows by their content
            if cid in claimed or cid not in known:
                continue
            identity, key = known[cid]
            entry = entries.get(identity)
            variant = floor_lite_store.variant_of_entry(getattr(on, 'kind', None), getattr(on, 'layers', None))
            if key is not None:
                variant = key if key in LITE_VARIANTS else variant
            if not isinstance(entry, dict) or variant not in LITE_VARIANTS:
                continue
            old = _record_of(entry, variant)
            if old is not None and old.get('state') == 'on-floor':
                continue                                # (this variant is already on the Floor under another id)
            store = self._on_floor(dict(old or {}, cid=cid.hex()), on, requeue)
            if store != old:
                changed += 1
                _set_record(entry, variant, store)
        return changed

    @staticmethod
    def _on_floor(store, on, requeue):
        """A record brought in line with the LIST entry that holds it (as the Full's are)."""
        state = {'ok': 'on-floor', 'needs-resend': 'needs-resend'}.get(on.state, 'damaged')
        arrived = (store or {}).get('state') != 'on-floor'
        store = dict(store or {}, state=state, idx=on.idx)
        if on.crc is not None:
            store['crc'] = on.crc
        stale = bool(store.get('stale'))                # (an older version's copy: its send is the new one, still to go)
        if state == 'on-floor' and store.get('queued') == 'send' and not stale:
            store.pop('queued'), store.pop('queuedAt', None)
        if state == 'on-floor' and arrived and not store.get('queued'):
            store.pop('message', None)
        if state == 'needs-resend' and not store.get('queued') and requeue and not stale:
            store['queued'], store['queuedAt'] = 'send', time.time()
        return store

    # -- one amp, one number [proposed firmware side]: the amp's own record (floor_amps) --------------------------------
    # entry['floorAmp'] = {num, versions: {variant: {state: on-floor | failed, cid, crc, message}}, todo: {clear, off,
    # send: [variant], at}}: the amp's number and its versions in the Floor's version region. The v0.10.0 records
    # (floorStore, floorLite: copies at file n) stay as they are and keep their own meaning, so an editor from before
    # reads the catalog as it always did (it does not know floorAmp and leaves it alone).

    def amp_record(self, identity):
        """The amp record of a library row (a dict, a copy), or None."""
        record = (self._read().get(identity) or {}).get('floorAmp')
        return json.loads(json.dumps(record)) if isinstance(record, dict) else None

    def change_amp(self, identity, change):
        """Change one row's amp record under the library's lock: change(record or None) -> the new record (None drops
        it). False when the row is not in the library (deleted meanwhile)."""
        with self._changing() as entries:
            entry = entries.get(identity)
            if not isinstance(entry, dict):
                return False
            old = entry.get('floorAmp') if isinstance(entry.get('floorAmp'), dict) else None
            new = change(json.loads(json.dumps(old)) if old is not None else None)
            if new == old:
                return True
            if new is None:
                entry.pop('floorAmp', None)
            else:
                entry['floorAmp'] = new
            self._write(entries)
        self.changed()
        return True

    def amp_records(self):
        """{identity: amp record} of every row that has one."""
        return {identity: entry['floorAmp'] for identity, entry in self._read().items()
                if isinstance(entry, dict) and isinstance(entry.get('floorAmp'), dict)}

    def progress_of(self, key):
        """The words a row says while a send through HX Edit runs (set_floor_progress), or None."""
        with self._memory:
            return self._floor_progress.get(key)

    def version_path(self, identity, key):
        """Where a version of this capture is kept (it may not exist)."""
        if key not in VERSIONS:
            raise ValueError(f'Unknown version: {key}')
        self._source(identity, {'format': '.nam'})          # validates the identity
        return self.folder / f'{identity}.{key}{VERSIONS[key][1]}'

    def add_version(self, identity, key, made, *, error=None, converter=''):
        """Keep an optimized version of a .nam capture (replacing an older one of the same kind).

        A re-make that fails leaves the old file and its row as they were. The new file is written beside the old one, then
        the catalog, then the files are swapped; a swap that is refused takes the catalog back. Stopped between the two,
        the swap is done at the next opening (_settle)."""
        data = Path(made).read_bytes()
        if not data:
            raise ValueError('The optimized version is empty')
        target = self.version_path(identity, key)
        part = target.with_name(target.name + '.part')
        digest = hashlib.sha256(data).hexdigest()
        with self._changing() as entries:
            entry = entries[identity]
            if self.original_path(identity, entry) is None:
                raise ValueError('Only a capture with its original .nam can be optimized')
            self._settle(part, identity, entries)
            _delete(_mark_of(target))
            before = json.loads(json.dumps(entry))        # (the way back)
            versions = entry.get('versions') if isinstance(entry.get('versions'), dict) else {}
            old = versions.get(key) if isinstance(versions.get(key), dict) else {}
            try:
                there = patiently(target.read_bytes)
            except OSError:
                there = None
            # (made again with other bytes: another capture on the Floor)
            remade = old.get('sha256') != digest if old.get('sha256') else there != data
            if remade:
                _mark_older(entry, key)
            record = {'added': datetime.date.today().isoformat(), 'size': len(data), 'converter': str(converter)[:80],
                      'sha256': digest}
            if not remade:                  # (the same file: a slot or the store that holds it is still known by these)
                record.update({name: old[name] for name in ('payload', 'storeCid') if name in old})
            if isinstance(error, (int, float)) and error == error and error >= 0:
                record['error'] = round(float(error), 6)
            versions[key] = record
            entry['versions'] = versions
            swap = there != data
            try:
                if swap:
                    _write_through(part, data)
                self._write(entries)
            except Exception:       # (not an interrupt: that can come when the catalog already names the new file)
                _delete(part)
                raise
            if swap:
                try:
                    patiently(lambda: part.replace(target))
                except OSError:
                    entries[identity] = before
                    try:
                        self._write(entries)
                    except CatalogError as failed:      # (the new file stays beside: the next opening puts it in place)
                        _log.warning('%s was not put in place, and the catalog could not be taken back: %s', part, failed)
                    else:
                        _delete(part)
                    raise
        self.changed()
        return key

    def remove_version(self, identity, key):
        target = self.version_path(identity, key)
        with self._changing() as entries:
            entry = entries.get(identity)
            versions = entry.get('versions') if entry and isinstance(entry.get('versions'), dict) else {}
            if key not in versions:
                return False
            versions.pop(key)
            _mark_older(entry, key)                    # (a copy in the store is no longer a version of this capture)
            if entry.get('defaultVersion') == key:     # a deleted default: back to the original
                entry.pop('defaultVersion', None)
            if versions:
                entry['versions'] = versions
            else:
                entry.pop('versions', None)
            self._write(entries)              # catalog first, then the file
            _delete(target.with_name(target.name + '.part'))
            self._delete_or_mark(target)
        self.changed()
        return True


MAX_PICTURE = 256
# the new file of a version before it takes the old one's place
_NEW_VERSION = re.compile(r'[0-9a-f]{64}\.(pedal\.wav|light16\.nam|light14\.nam)\.part')
_GONE = re.compile(r'([0-9a-f]{64}\.(pedal\.wav|light16\.nam|light14\.nam)|u_[0-9a-f]{16}\.png)\.gone')


def uploaded_pictures(pictures):
    """Ids of the uploaded pictures in a library's pictures folder, oldest first."""
    try:
        files = [path for path in Path(pictures).glob('u_*.png')
                 if UPLOADED.fullmatch(path.stem) and not _mark_of(path).exists()]     # (a mark: removed, still to delete)
        return [path.stem for path in sorted(files, key=lambda path: (path.stat().st_mtime, path.name))]
    except OSError:
        return []


def uploaded_data_uri(path):
    try:
        return 'data:image/png;base64,' + base64.b64encode(Path(path).read_bytes()).decode('ascii')
    except OSError:
        return ''


def floor_store_row(store):
    """The Floor store state a page may show: {state, idx, queued} (None for a capture the Floor store has not met), and
    live: true while it is being sent or removed now (the buttons wait)."""
    if not isinstance(store, dict) or store.get('state') not in FLOOR_STATES:
        return None
    row = dict(state=store['state'], idx=store.get('idx'),
               queued=store.get('queued') if store.get('queued') in FLOOR_ACTIONS else None)
    if store.get('stale'):                  # an older version's copy: to the pages one to send again (Put on Floor is
        row.update(state='needs-resend', stale=True)    # offered; never a number for a block: those take on-floor only)
    if store.get('live'):
        row['live'] = True
    return row


def library_row(key, value, pictures=None, lite_store=False, store_shown=True):
    """One capture of the library as its pages show it (the library window's and the Workbench's). lite_store: this
    launch's Floor keeps Lite captures in its store (floor_firmware.lite_store); floorLite: {variant: {state, idx,
    queued, live, text}} of the variants in (or on their way to) the store. store_shown: False on a Floor that shows no
    capture store (floor_firmware.store_shown): the capture's store records are kept in the catalog, but none counts as
    on the Floor (its NAM blocks play User IR slots): no store state, numbers or Lite variants, and onFloor from its IR
    slots only; storeUnused says it has such records."""
    if not store_shown:
        row = library_row(key, {k: v for k, v in value.items() if k not in ('floorStore', 'floorLite')}, pictures,
                          lite_store=False)
        if floor_models(value):
            row['storeUnused'] = True
        return row
    icon = icon_for(value, pictures)
    return dict(id=key, name=value.get('name', ''), gear=value.get('gear', ''),
                gearLabel=GEARS.get(value.get('gear', ''), 'Unsorted'), aliases=[value.get('irName', '')],
                added=value.get('added', ''), source=value.get('source', ''),
                irSlots=value.get('irSlots', []), versionSlots=value.get('versionSlots', {}),
                slotState=value.get('slotState', 'unverified'),
                rememberedSlots=value.get('rememberedSlots', []),
                canTrain=value.get('canTrain', True), pendingSlots=value.get('pendingSlots', []),
                fullCapable=value.get('fullCapable'),
                icon=icon, iconChosen=icon == value.get('icon'),
                iconAuto=pick_icon(value.get('name', ''), value.get('gear') or None),
                instrument=instrument_of(value),
                instrumentChosen=value.get('instrument') in INSTRUMENTS,
                floorStore=floor_store_row(value.get('floorStore')),
                floorStoreText=floor_store_text(value.get('floorStore')),
                floorWhere=floor_where(value, lite_store),
                # (on the Floor: in a User IR slot or in its capture store, as floorWhere says it)
                floorModels=floor_models(value),
                onFloor=bool(value.get('irSlots')) or bool(floor_models(value)),
                floorLite={variant: dict(floor_store_row(record) or {}, text=floor_store_text(record))
                           for variant in LITE_VARIANTS if (record := _record_of(value, variant)) is not None},
                versions=[dict(key=k, label=VERSIONS[k][0], block=VERSIONS[k][2],
                               quality=v.get('quality', 'unknown'), error=v.get('error'))
                          for k, v in sorted((value.get('versions') or {}).items()) if k in VERSIONS],
                defaultVersion=value.get('defaultVersion') if value.get('defaultVersion') in
                (value.get('versions') or {}) else 'original')
