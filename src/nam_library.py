"""NAM captures kept on this PC: original .nam files plus a small JSON catalog."""

from datetime import date
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
from string import Template
from threading import Lock
import time
import uuid

import base64
import capture_icons
from capture_icons import UPLOADED, icon_for, known_icons, pick as pick_icon, picker_groups, small_data_uri
from nam_convert import IR_NAME_LIMIT, ascii_file_stem, keep_end


FOLDER = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'NAM Library'
PAGE = Path(__file__).with_name('library_card.html')
FLOOR_PACKS = Path(__file__).with_name('floor_packs.js')
ENGINE_BADGE = Path(__file__).with_name('engine_badge.js')
GENERIC_PICTURES = Path(__file__).with_name('generic_pictures.js')
GEARS = {'amp': 'Amp', 'amp-cab': 'Amp + cab', 'pedal': 'Pedal', 'preamp': 'Preamp',
         'cab': 'Cab capture', 'studio': 'Studio', 'outboard': 'Outboard', 'experimental': 'Experimental',
         'space': 'Space', 'pedal-amp': 'Pedal + amp', 'amp-pedal-cab': 'Pedal + amp + cab', '': 'Unsorted'}
INSTRUMENTS = {'guitar': 'Guitar', 'bass': 'Bass', 'any': 'Both'}   # 'any' is shown as Both
# Optimized versions of one capture (PRODUCT-VISION "Optimize: versions of one capture"): kept next to
# the original as <identity>.<key><ext>, recorded under the original's catalog entry; the original is
# never replaced. key -> (chip label, file type, the Floor block that plays it)
VERSIONS = {'pedal': ('Pedal', '.wav', 'NAM Pedal'), 'light16': ('Light', '.nam', 'NAM Lite 16'),
            'light14': ('Lighter', '.nam', 'NAM Lite 14')}
VERSION_TAGS = {'pedal': ' PED', 'light16': ' L16', 'light14': ' L14'}     # the end of a version's User IR name (nam_modes.light_name)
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
# (written once: the variants in floor_store_contract, their words in floor_lite_store; named here for this module's users)
from floor_store_contract import LITE_VARIANTS  # noqa: E402
# A version's name on a Floor whose store holds its captures: the block that plays it (engine_badge.js ENGINE_STORE_NAMES)
# (a Floor without the store: the words it always had)
IR_BUILD_NAMES = {'full': 'Full', 'original': 'Lite', 'light16': 'Light 16', 'light14': 'Lighter 14', 'pedal': 'Pedal'}
from floor_lite_store import VARIANT_NAMES as STORE_NAMES  # noqa: E402  (a store Floor: each by its block's name)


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
    """The Lite store id of a converted capture WAV's payload (floor_lite_store.wav_cid), or None."""
    import floor_lite_store
    return floor_lite_store.wav_cid(path)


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


# The two ways a capture plays on the Floor, as the library's "On the Floor" section names them: Lite in a User IR slot
# (the NAM Lite block reads it there), Full in the Floor's own capture store (the NAM Full block's Model knob).
FLOOR_LITE_ACTION = 'Put on Floor as Lite (IR slot)'
FLOOR_FULL_ACTION = 'Put on Floor as Full (store slot)'
FLOOR_FULL_REMOVE = 'Remove Full from Floor'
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
    condition size 1, the 16-tap biased 1-channel head). True / False (also for a file that cannot be read; None when it
    is not there). The converter still
    decides at Put on Floor (FLOOR_NOT_A2_FULL). Remembered per file, its size and time."""
    try:
        stat = Path(path).stat()
    except (OSError, TypeError):
        return None
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _FULL_CAPABLE:
        try:
            model = json.loads(Path(path).read_bytes().decode('utf-8-sig'))
        except (OSError, UnicodeDecodeError, ValueError):
            model = None                    # (unreadable: not offered as a Full, and not read again until it changes)
        _FULL_CAPABLE[key] = _a2_full_model(model)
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


def capture_gear(path):
    try:
        return data_gear(Path(path).read_bytes())
    except OSError:
        return ''


MAX_NAM_FILE = 64 * 1024 * 1024


def check_nam(data):
    """Raise ValueError unless data is a NAM model file (.nam: JSON with an architecture and its weights)."""
    if len(data) > MAX_NAM_FILE:
        raise ValueError('too large for a NAM capture')
    try:
        model = json.loads(data.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        raise ValueError('not a NAM capture (not a .nam model file)') from None
    if not isinstance(model, dict) or not isinstance(model.get('architecture'), str) or not isinstance(model.get('weights'), list):
        raise ValueError('not a NAM capture (no model architecture and weights)')


def data_gear(data):
    try:
        gear = json.loads(data.decode('utf-8-sig')).get('metadata', {}).get('gear_type')
    except (UnicodeDecodeError, ValueError, AttributeError):
        return ''
    # NAM trainer metadata names -> TONE3000 gear names used by the library.
    return {'amp': 'amp', 'preamp': 'amp', 'amp_cab': 'amp-cab', 'amp_pedal_cab': 'amp-cab',
            'pedal': 'pedal', 'pedal_amp': 'pedal', 'studio': 'outboard'}.get(gear, '')


FILE_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def slot_name(ir_name):
    """One stored irName as a slot name. An irName is a file's stem, so it never holds a character a file name may not:
    one that does was not written by the library (edited catalog metadata) and stays as it is, so export refuses it
    rather than quietly writing something else."""
    return ir_name if FILE_ILLEGAL.search(ir_name) else ascii_file_stem(ir_name, 'NAM')


def slot_names(entries):
    """The User IR name of each kept capture, {identity: name}: its irName. Different captures whose names were cut to the
    same irName would look alike on the Floor, so those get a name that keeps the end of their own, then " 2", " 3" for
    names that are the same all the way through (oldest first). Nothing in the catalog changes.
    Every name is plain ASCII (ascii_name), as preview names are: HX Edit stores any other character as "?", so a
    capture imported as "Klon – Bright" was put on the Floor as "Klon ? Bright". The characters a file name may not
    hold are taken out after that step (ascii_file_stem), which makes some of them ("“" -> '"', "／" -> "/")."""
    names = {identity: keep_end(slot_name(entry['irName']))
             for identity, entry in entries.items() if isinstance(entry.get('irName'), str)}
    groups = {}
    for identity, name in names.items():
        groups.setdefault(name.casefold(), []).append(identity)
    taken = {key for key, group in groups.items() if len(group) == 1}
    for key, group in sorted(groups.items()):
        if len(group) == 1:
            continue
        for identity in sorted(group, key=lambda item: (str(entries[item].get('added') or ''), item)):
            own = str(entries[identity].get('name') or names[identity])
            wanted = ascii_file_stem(own)
            name, number = keep_end(wanted), 2
            while name.casefold() in taken:
                tag = f' {number}'
                name, number = keep_end(wanted, IR_NAME_LIMIT - len(tag)) + tag, number + 1
            taken.add(name.casefold())
            names[identity] = name
    return names


class CatalogError(ValueError):
    """The catalog exists but could not be read, so it must not be written. A ValueError, which every
    caller that reports library failures to the user already handles."""


_FOLDER_LOCKS = {}
_FOLDER_LOCKS_GUARD = Lock()


REPLACE_TRIES, REPLACE_PAUSE = 20, 0.05


def patiently(step):
    """step(), tried again while Windows refuses it because another program (a virus scanner, an indexer) has the file open for
    a moment; one that holds it for over a second is still an error."""
    for left in range(REPLACE_TRIES - 1, -1, -1):
        try:
            return step()
        except PermissionError:
            if not left:
                raise
            time.sleep(REPLACE_PAUSE)


def folder_lock(folder):
    """The one lock for a catalog folder in this process: every Library on it shares it, so a read-modify-write of
    catalog.json is never interleaved with another instance's (the launcher's close session builds its own Library while a
    click's background thread may still hold the editor's)."""
    try:
        key = os.path.normcase(str(Path(folder).resolve()))
    except OSError:
        key = os.path.normcase(os.path.abspath(str(folder)))
    with _FOLDER_LOCKS_GUARD:
        return _FOLDER_LOCKS.setdefault(key, Lock())


class Library:
    def __init__(self, folder=FOLDER):
        self.folder = Path(folder)
        self.catalog = self.folder / 'catalog.json'
        self.pictures = self.folder / 'pictures'   # uploaded gear pictures, u_<hash>.png
        self.editor_pictures = None   # the running HX Edit copy's res/icons_models (publish_pictures)
        self.backup = self.folder / 'catalog.json.bak'
        self.lock = folder_lock(self.folder)      # shared by every Library on this folder (the close session's, a click's)
        self._slot_inventory = {'entries': [], 'state': 'unverified', 'generation': -1, 'remembered': set()}
        self._payload_index = {}
        self._store_cids = {}           # {Lite store id (16 bytes): (identity, None)} of the conversions registered
        self._content_cids = {}         # {payload content id: Lite store id (16 bytes)} of the same conversions
        self._checked_cids = {}         # {payload content id: (store id, variant)} from bytes read back this launch
        self._pending_slots = {}
        self._floor_progress = {}      # a capture being sent to or removed from the Floor now: its row's words
        self._listeners = set()
        self._view = dict(selected=None, query='', filter='*', instrument='*', layout='list', sortKey='name',
                          sortDirection=1, revision=0)
        # Filters, layout and sort as last left (library-view.json); search text and selection start empty.
        self.view_file = self.folder / 'library-view.json'
        self._load_view()

    def subscribe(self, callback):
        """Observe this collection, not a second catalog owned by a presentation."""
        with self.lock:
            self._listeners.add(callback)
        def unsubscribe():
            with self.lock:
                self._listeners.discard(callback)
        return unsubscribe

    def _changed(self):
        with self.lock:
            listeners = tuple(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:
                # A closed presentation must not undo a successfully kept capture.
                pass

    def view_state(self):
        with self.lock:
            return dict(self._view)

    KEPT_VIEW = ('filter', 'instrument', 'layout', 'sortKey', 'sortDirection')

    def _view_valid(self, view):
        return (view['filter'] in (*GEARS, '*') and view['instrument'] in (*INSTRUMENTS, '*')
                and view['layout'] in ('list', 'grid')
                and view['sortKey'] in ('name', 'gear', 'instrument', 'irSlots', 'added')
                and type(view['sortDirection']) is int and view['sortDirection'] in (-1, 1))

    def _load_view(self):
        try:
            saved = json.loads(self.view_file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if not isinstance(saved, dict):
            return
        for key in self.KEPT_VIEW:      # each value on its own: one bad field keeps its default
            if key in saved:
                candidate = dict(self._view, **{key: saved[key]})
                if self._view_valid(candidate):
                    self._view = candidate

    def _save_view(self, view):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = self.view_file.with_name(f'library-view.{os.getpid()}.tmp')
            temporary.write_text(json.dumps({key: view[key] for key in self.KEPT_VIEW}) + '\n', encoding='utf-8')
            temporary.replace(self.view_file)
        except OSError:
            pass                        # a failed write only costs the filters next launch

    def update_view(self, value):
        if not isinstance(value, dict):
            return False
        allowed = {'selected', 'query', 'filter', 'instrument', 'layout', 'sortKey', 'sortDirection',
                   'revision'}
        if set(value) - allowed:
            return False
        candidate = self.view_state()
        candidate.update({key: item for key, item in value.items() if key != 'revision'})
        if (candidate['selected'] is not None and (not isinstance(candidate['selected'], str) or candidate['selected'] not in self._read())
                or not isinstance(candidate['query'], str) or len(candidate['query']) > 300
                or not self._view_valid(candidate)):
            return False
        with self.lock:
            if all(candidate[key] == self._view[key] for key in allowed - {'revision'}):
                return True
            candidate['revision'] = self._view['revision'] + 1
            kept_changed = any(candidate[key] != self._view[key] for key in self.KEPT_VIEW)
            self._view = candidate
        if kept_changed:
            self._save_view(candidate)
        self._changed()
        return True

    def _read(self, for_write=False):
        """The catalog as a dict. A missing catalog is an empty library; an unreadable one is not.

        Readers get {} for a catalog that cannot be read right now, so a view can stay open. A writer
        (for_write) gets CatalogError instead: saving over a catalog we could not read would replace
        every kept name, type, date and source link with the one entry being written."""
        try:
            # utf-8-sig: a catalog saved by another tool with a byte-order mark is still this catalog.
            text = self.catalog.read_text(encoding='utf-8-sig')
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            if for_write:
                raise CatalogError(f'The NAM library catalog could not be read ({error}). Nothing was changed.')
            return {}
        try:
            entries = json.loads(text)
        except ValueError:
            entries = None
        if not isinstance(entries, dict):
            if for_write:
                raise CatalogError('The NAM library catalog is damaged. Nothing was changed; '
                                   f'restore {self.catalog.name} from {self.backup.name} in {self.folder}.')
            return {}
        return entries

    def catalog_problem(self):
        """Why the catalog cannot be read right now, in plain words, or None (it reads, or there is none yet).
        _read gives a view {} for both, so the Workbench says this instead of "No captures yet"."""
        try:
            text = self.catalog.read_text(encoding='utf-8-sig')
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            return f"its list of captures could not be opened: {getattr(error, 'strerror', None) or error}"
        try:
            entries = json.loads(text)
        except ValueError:
            entries = None
        return None if isinstance(entries, dict) else 'its list of captures is damaged'

    def entries(self):
        """Local captures, decorated with this running editor's evidence only."""
        entries = self._read()
        versions_by_content = self.version_payloads(entries)
        with self.lock:
            payload_index = {identity: set(payloads) for identity, payloads in self._payload_index.items()}
            slot_inventory = dict(self._slot_inventory)
            pending_slots = dict(self._pending_slots)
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
            payloads = payload_index.get(identity, set())
            entry['irSlots'] = sorted({slot for slot, content in slot_inventory['entries']
                                       if content in payloads})
            # User IR slots holding a version that plays as an IR (the NAM Pedal model), by version
            entry['versionSlots'] = {key: sorted({slot for slot, content in slot_inventory['entries'] if content == wanted})
                                     for wanted, (owner, key) in versions_by_content.items() if owner == identity}
            entry['slotState'] = slot_inventory['state']
            # Slots shown from this PC's memory, not read back on this connection (R8): read again before Use on Floor.
            entry['rememberedSlots'] = [slot for slot in entry['irSlots'] if slot in slot_inventory['remembered']]
            entry['pendingSlots'] = sorted(slot for slot, capture in pending_slots.items() if capture == identity)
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
        with self.lock:
            if words:
                self._floor_progress[identity] = str(words)
            else:
                self._floor_progress.pop(identity, None)
        self._changed()

    def mark_pending(self, identity, slot):
        """Acknowledge a successful permanent import; amber is not readback proof."""
        if type(slot) is not int or not 1 <= slot <= 127 or identity not in self._read():
            return False
        with self.lock:
            self._pending_slots[slot] = identity
        self._changed()
        return True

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

    def attach_original(self, identity, capture):
        """Keep the original .nam with a kept WAV (a capture known only as the Floor's copy), so it can be optimized
        and made lighter. The entry keeps its identity, so its User IR slots still show. The caller checks it is the
        same capture (its weights convert to this WAV's); the original file is kept unchanged."""
        data = Path(capture).read_bytes()
        original = sha256(data).hexdigest()
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries.get(identity)
            if entry is None:
                raise KeyError(identity)
            if entry.get('format', '.nam') != '.wav':
                raise ValueError('Only a kept WAV takes an original .nam')
            if original in entries or any(other is not entry and other.get('original') == original
                                          for other in entries.values() if isinstance(other, dict)):
                raise ValueError('That .nam is already in the library')
            self.folder.mkdir(parents=True, exist_ok=True)
            target = self.folder / f'{original}.nam'
            if not target.is_file():
                temporary = target.with_name(target.name + '.part')
                temporary.write_bytes(data)
                temporary.replace(target)
            entry['original'] = original
            self._write(entries)
        self._changed()
        return original

    def register_payload(self, identity, wav):
        """Index a known conversion without changing the user's capture/catalog."""
        from floor_inventory import inspect_payload
        entry = self._read().get(identity)
        if entry is None:
            raise ValueError('Library capture identity changed')
        source, extension = self._source(identity, entry)
        if not source.is_file():
            raise ValueError('Library capture identity changed')
        original = source.read_bytes()
        actual = inspect_payload(original)['contentId'] if extension == '.wav' else sha256(original).hexdigest()
        if actual != identity:
            raise ValueError('Library capture identity changed')
        found = inspect_payload(Path(wav).read_bytes())
        if found['kind'] != 'nam':
            raise ValueError('Converted capture is not a NAM payload')
        with self.lock:
            self._payload_index.setdefault(identity, set()).add(found['contentId'])
            cid = _wav_store_cid(wav)
            if cid is not None:                 # (its id as a Lite store file: floor_lite_store.lite_cid)
                self._store_cids[cid] = (identity, None)
                self._content_cids[found['contentId']] = cid
        self._changed()
        return found['contentId']

    def register_version_payload(self, identity, key, wav):
        """Remember the payload a .nam version (Light) was converted to for the Floor, so the slot it goes in is known as
        that version (version_payloads), also after a restart. The version's record keeps it until the version is made
        again or removed."""
        from floor_inventory import inspect_payload
        if key not in VERSIONS or VERSIONS[key][1] != '.nam':
            raise ValueError(f'Not a converted version: {key}')
        found = inspect_payload(Path(wav).read_bytes())
        if found['kind'] != 'nam':
            raise ValueError('Converted version is not a NAM payload')
        with self.lock:
            entries = self._read(for_write=True)
            versions = (entries.get(identity) or {}).get('versions')
            if not isinstance(versions, dict) or not isinstance(versions.get(key), dict):
                raise ValueError('This capture has no such version')
            cid = _wav_store_cid(wav)
            if versions[key].get('payload') != found['contentId'] or (cid and versions[key].get('storeCid') != cid.hex()):
                versions[key]['payload'] = found['contentId']
                if cid is not None:             # (and its id as a Lite store file)
                    versions[key]['storeCid'] = cid.hex()
                self._write(entries)
        self._changed()
        return found['contentId']

    def payload_metadata(self):
        entries = self._read()
        with self.lock:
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
        from floor_inventory import inspect_payload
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
        with self.lock:
            if value['epoch'] < self._slot_inventory['generation']:
                return False
            self._slot_inventory = {'generation': value['epoch'], 'state': value['state'], 'entries': clean,
                                    'remembered': set(remembered), 'held': held}
            if value['state'] in ('verified', 'partial', 'unverified'):
                self._pending_slots.clear()
        self._changed()
        return True

    def _write(self, entries):
        """Replace the catalog in one step, keeping the version it replaces as catalog.json.bak.

        Callers hold self.lock and read with for_write=True first, so the file being backed up is one
        that parsed a moment ago."""
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.catalog.with_name(f'catalog.{os.getpid()}.{uuid.uuid4().hex}.tmp')     # (one of its own per write)
        try:
            with open(temporary, 'w', encoding='utf-8') as handle:
                handle.write(json.dumps(entries, indent=1, ensure_ascii=False) + '\n')
                handle.flush()
                os.fsync(handle.fileno())
            if self.catalog.is_file():
                patiently(lambda: shutil.copy2(self.catalog, self.backup))
            patiently(lambda: temporary.replace(self.catalog))
        finally:
            patiently(lambda: temporary.unlink(missing_ok=True))

    def add(self, capture, *, name=None, gear=None, source=''):
        """Keep a .nam file; the same capture added twice stays one entry with its first date."""
        return self.add_data(Path(capture).read_bytes(), Path(capture).name, name=name, gear=gear, source=source)[0]

    def add_data(self, data, file_name, *, name=None, gear=None, source='', notify=True):
        """Keep a capture given as the bytes of a .nam file and its file name. (identity, True when it was new).
        notify=False leaves telling the library's listeners to the caller (an import of many files: once at the end)."""
        identity = sha256(data).hexdigest()
        stem = Path(file_name).stem
        ir_name = stem[:IR_NAME_LIMIT].rstrip(' .') or 'NAM'
        with self.lock:
            entries = self._read(for_write=True)
            new = identity not in entries
            # (a kept WAV's attached original is this capture already: a row of its own would claim the same Full, full_cid)
            if new and any(isinstance(other, dict) and other.get('format', '.nam') == '.wav' and other.get('original') == identity
                           for other in entries.values()):
                raise ValueError('That .nam is already in the library')
            entry = entries.setdefault(identity, {'added': date.today().isoformat()})
            entry.setdefault('name', name or stem)
            entry.setdefault('irName', ir_name)
            entry.setdefault('gear', gear if gear is not None else data_gear(data))
            if source and (source != 'file' or 'source' not in entry):   # a file import never hides where it came from first
                entry['source'] = source
            self.folder.mkdir(parents=True, exist_ok=True)
            if not (self.folder / f'{identity}.nam').is_file():
                (self.folder / f'{identity}.nam').write_bytes(data)
            self._write(entries)
        if notify:
            self._changed()
        return identity, new

    def changed(self):
        """Tell the library's listeners once, after add_data(..., notify=False) calls."""
        self._changed()

    def update(self, identity, *, gear=None, name=None):
        with self.lock:
            entries = self._read(for_write=True)
            if identity not in entries:
                raise KeyError(identity)
            if gear is not None:
                if gear not in GEARS:
                    raise ValueError(f'Unknown type: {gear}')
                entries[identity].setdefault('sourceGear', entries[identity].get('gear', ''))
                entries[identity]['gear'] = gear
                entries[identity]['gearOverride'] = gear
            if name is not None and name.strip():
                entries[identity]['name'] = name.strip()[:200]
            self._write(entries)
        self._changed()

    def picture_path(self, ident):
        """The PNG file of a built-in or uploaded picture ('' when there is none)."""
        if UPLOADED.fullmatch(str(ident or '')):
            path = self.pictures / f'{ident}.png'
            return str(path) if path.is_file() else ''
        return capture_icons.icon_path('', ident=ident) if ident in known_icons() else ''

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
        ident = 'u_' + sha256(data).hexdigest()[:16]
        path = self.pictures / f'{ident}.png'
        with self.lock:
            if not path.is_file():
                self.pictures.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.tmp')
                temporary.write_bytes(data)
                patiently(lambda: temporary.replace(path))
        self._publish(ident)
        return ident

    def publish_pictures(self, models):
        """Give the running HX Edit copy (its res/icons_models) every uploaded picture, as
        NAMCAP_<id>.png like the built-in ones, and later uploads as they come."""
        self.editor_pictures = Path(models)
        for ident in uploaded_pictures(self.pictures):
            self._publish(ident)

    def _publish(self, ident):
        if self.editor_pictures is None:
            return
        try:
            shutil.copyfile(self.pictures / f'{ident}.png', self.editor_pictures / f'NAMCAP_{ident}.png')
        except OSError:
            pass   # the lists then show the block's own picture for this capture

    def remove_picture(self, ident):
        """Delete an uploaded picture; the captures that used it go back to their automatic one.
        Built-in pictures cannot be deleted. Returns how many captures changed."""
        if not UPLOADED.fullmatch(str(ident or '')):
            raise ValueError('Only uploaded icons can be deleted.')
        with self.lock:
            entries = self._read(for_write=True)
            users = [entry for entry in entries.values() if entry.get('icon') == ident]
            for entry in users:
                entry.pop('icon', None)
            if users:
                self._write(entries)
            (self.pictures / f'{ident}.png').unlink(missing_ok=True)
        if self.editor_pictures is not None:
            try:
                (self.editor_pictures / f'NAMCAP_{ident}.png').unlink(missing_ok=True)
            except OSError:
                pass   # HX Edit may still hold it; nothing uses it any more
        self._changed()
        return len(users)

    def set_icon(self, identity, icon):
        """The capture's picture, chosen in the library window; '' goes back to the automatic one."""
        if icon and icon not in known_icons() and not (
                UPLOADED.fullmatch(icon) and (self.pictures / f'{icon}.png').is_file()):
            raise ValueError(f'Unknown icon: {icon}')
        with self.lock:
            entries = self._read(for_write=True)
            if icon:
                entries[identity]['icon'] = icon
            else:
                entries[identity].pop('icon', None)
            self._write(entries)
        self._changed()

    def set_instrument(self, identity, instrument):
        """'guitar', 'bass' or 'any' chosen by the user; '' or None goes back to automatic."""
        if instrument and instrument not in INSTRUMENTS:
            raise ValueError(f'Unknown instrument: {instrument}')
        with self.lock:
            entries = self._read(for_write=True)
            if instrument:
                entries[identity]['instrument'] = instrument
            else:
                entries[identity].pop('instrument', None)
            self._write(entries)
        self._changed()

    def set_default(self, identity, key):
        """The version Load on Floor puts on a block: a kept version's key, or None / 'original' for the original."""
        if key in (None, '', 'original'):
            key = None
        elif key not in VERSIONS:
            raise ValueError(f'Unknown version: {key}')
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries[identity]
            if key is not None and key not in (entry.get('versions') or {}):
                raise ValueError('This capture has no such version.')
            if key is None:
                entry.pop('defaultVersion', None)
            else:
                entry['defaultVersion'] = key
            self._write(entries)
        self._changed()

    def default_version(self, identity):
        """The capture's default version: a kept version's key, else 'original'."""
        entry = self._read().get(identity) or {}
        key = entry.get('defaultVersion')
        return key if key in VERSIONS and key in (entry.get('versions') or {}) else 'original'

    # -- the Floor's store: the catalog's side (the launcher's session does the talking)

    def _floor_entry(self, entries, identity):
        entry = entries.get(identity)
        if not isinstance(entry, dict):
            raise KeyError(identity)
        return entry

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
            if check is not None:
                try:
                    check(path)
                except ValueError as error:
                    raise ValueError(FLOOR_NOT_A2_FULL) from error
        with self.lock:
            entries = self._read(for_write=True)
            entry = self._floor_entry(entries, identity)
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
        self._changed()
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
        with self.lock:
            entries = self._read(for_write=True)
            entry = self._floor_entry(entries, identity)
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
        self._changed()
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
        with self.lock:
            entries = self._read(for_write=True)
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
        self._changed()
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
        with self.lock:
            entries = self._read(for_write=True)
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
            self._changed()
        return changed

    def slot_contents(self, *, remembered=False):
        """{User IR slot: payload content id} of the slots HX Edit read back on this connection (the native observer's last
        view, set_slot_inventory); a slot shown from memory only is left out, unless remembered (the Lite migration's
        banner, which counts it: lite_migration_ui.detect). So is a slot whose read no longer holds (the page's verified
        list: after a full invalidate, until its refresh commits, the earlier reads are still shown but none holds)."""
        with self.lock:
            inventory = self._slot_inventory
            held = inventory.get('held')
            if remembered:
                return {slot: content for slot, content in inventory['entries']}
            return {slot: content for slot, content in inventory['entries']
                    if slot not in inventory['remembered'] and (held is None or held.get(slot) == content)}

    def remembered_slots(self):
        """The User IR slots shown from this PC's memory only (the native observer's last view): not read back on this
        connection."""
        with self.lock:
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
        with self.lock:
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
        with self.lock:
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
        with self.lock:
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
        with self.lock:
            entries = self._read(for_write=True)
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
        self._changed()
        return True

    def amp_records(self):
        """{identity: amp record} of every row that has one."""
        return {identity: entry['floorAmp'] for identity, entry in self._read().items()
                if isinstance(entry, dict) and isinstance(entry.get('floorAmp'), dict)}

    def progress_of(self, key):
        """The words a row says while a send through HX Edit runs (set_floor_progress), or None."""
        with self.lock:
            return self._floor_progress.get(key)

    def reset_gear(self, identity):
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries[identity]
            if 'sourceGear' in entry:
                entry['gear'] = entry['sourceGear']
            entry.pop('gearOverride', None)
            self._write(entries)
        self._changed()

    def version_path(self, identity, key):
        """Where a version of this capture is kept (it may not exist)."""
        if key not in VERSIONS:
            raise ValueError(f'Unknown version: {key}')
        self._source(identity, {'format': '.nam'})          # validates the identity
        return self.folder / f'{identity}.{key}{VERSIONS[key][1]}'

    def add_version(self, identity, key, made, *, error=None, converter=''):
        """Keep an optimized version of a .nam capture (replacing an older one of the same kind)."""
        data = Path(made).read_bytes()
        if not data:
            raise ValueError('The optimized version is empty')
        target = self.version_path(identity, key)
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries.get(identity)
            if entry is None:
                raise KeyError(identity)
            if self.original_path(identity, entry) is None:
                raise ValueError('Only a capture with its original .nam can be optimized')
            try:
                remade = target.read_bytes() != data      # (made again with other bytes: another capture on the Floor)
            except OSError:
                remade = True
            if remade:
                _mark_older(entry, key)
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.part')
            temporary.write_bytes(data)
            temporary.replace(target)
            record = {'added': date.today().isoformat(), 'size': len(data), 'converter': str(converter)[:80]}
            if isinstance(error, (int, float)) and error == error and error >= 0:
                record['error'] = round(float(error), 6)
            versions = entry.get('versions') if isinstance(entry.get('versions'), dict) else {}
            versions[key] = record
            entry['versions'] = versions
            self._write(entries)
        self._changed()
        return key

    def remove_version(self, identity, key):
        target = self.version_path(identity, key)
        with self.lock:
            entries = self._read(for_write=True)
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
            target.unlink(missing_ok=True)
        self._changed()
        return True

    def remove(self, identity):
        self.remove_many([identity])

    def remove_many(self, identities):
        """Remove these captures from the library on this PC (the Workbench's multi-select Delete): one catalog write,
        then their files, and one change for the pages. Ids not in the library are skipped. Returns how many went."""
        with self.lock:
            entries = self._read(for_write=True)
            gone = [(identity, entries.pop(identity)) for identity in dict.fromkeys(identities) if identity in entries]
            if gone:
                files = []
                for identity, entry in gone:
                    files.append(self._source(identity, entry)[0])
                    if entry.get('format', '.nam') == '.wav':
                        files.append(self.original_path(identity, entry))
                    for key in (entry.get('versions') or {}) if isinstance(entry.get('versions'), dict) else ():
                        if key in VERSIONS:
                            files.append(self.version_path(identity, key))
                # Catalog first: a failed write must not leave a record whose file is already gone.
                self._write(entries)
                for path in files:
                    path.unlink(missing_ok=True)
            if self._view['selected'] in {identity for identity, _ in gone}:
                self._view.update(selected=None, revision=self._view['revision'] + 1)
        self._changed()
        return len(gone)

    def export_pedal(self, identity, directory):
        return self.export_version(identity, 'pedal', directory)

    def export_version(self, identity, key, directory):
        """Copy a kept version for HX Edit, as "<IR name> PED.wav" (Pedal) or "<IR name> L16.nam" (Light, converted
        afterwards like any .nam): HX Edit names the User IR after the file, and the editor hands it files from its
        own working folder only. The kept file is named by the capture's hash."""
        source = self.version_path(identity, key)
        entries = self.entries()
        name = slot_names(entries).get(identity) or str(entries[identity].get('name') or '')
        tag = VERSION_TAGS[key]
        name = keep_end(ascii_file_stem(name), IR_NAME_LIMIT - len(tag)) + tag
        folder = Path(directory).resolve()
        destination = folder / (name + VERSIONS[key][1])
        if destination.is_symlink() or destination.resolve().parent != folder:
            raise ValueError('Local capture export path changed')
        raw = source.read_bytes()
        folder.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        return destination

    def export(self, identity, directory, original=False):
        """Copy a kept capture under its IR name (slot_names) so HX Edit shows a readable slot name. original: its
        original .nam instead (for training), also when the entry is a kept WAV with one attached."""
        entries = self.entries()
        entry = entries[identity]
        source, extension = self._source(identity, entry)
        expected = identity
        if original and extension == '.wav':
            source, extension, expected = self.original_path(identity, entry), '.nam', entry.get('original')
            if source is None:
                raise ValueError('This capture has no original .nam')
        name = slot_names(entries).get(identity)
        if (not isinstance(name, str) or not name or name in ('.', '..') or
                any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name) or name != name.rstrip(' .')):
            raise ValueError('Local capture export name is not a filename')
        folder = Path(directory).resolve()
        destination = folder / (name + extension)
        if destination.is_symlink() or destination.resolve().parent != folder:
            raise ValueError('Local capture export path changed')
        raw = source.read_bytes()
        if extension == '.wav':
            from floor_inventory import inspect_payload
            if inspect_payload(raw) != {'contentId': identity, 'kind': 'nam'}:
                raise ValueError('Kept WAV no longer matches its library identity')
        elif sha256(raw).hexdigest() != expected:
            raise ValueError('Kept NAM no longer matches its library identity')
        folder.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        return destination


MAX_PICTURE = 256


def uploaded_pictures(pictures):
    """Ids of the uploaded pictures in a library's pictures folder, oldest first."""
    try:
        files = [path for path in Path(pictures).glob('u_*.png') if UPLOADED.fullmatch(path.stem)]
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


def render_library(entries, view_state=None, pictures=None, lite_store=False, store_shown=True):
    """The library page. pictures: the library's folder of uploaded pictures, if any. lite_store: this launch's Floor
    keeps its Lite captures in its store (library_row: the where-line marks a Lite still in an IR slot as old).
    store_shown: False on a Floor that shows no capture store (library_row: its store records are not on the Floor)."""
    uploaded = uploaded_pictures(pictures) if pictures else []
    rows = [library_row(key, value, pictures, lite_store=lite_store, store_shown=store_shown)
            for key, value in entries.items()]
    # Every gear picture once, as a small data: URI (the picker shows them all); rows refer to them by id.
    icons = {ident: small_data_uri(ident) for ident in known_icons()}
    icons.update({ident: uploaded_data_uri(Path(pictures) / f'{ident}.png') for ident in uploaded})
    options = ''.join(f'<option value="{escape(key)}">{escape(label)}</option>' for key, label in GEARS.items())
    # JSON inside <script>: escape "<" so a capture name cannot close the element.
    data = json.dumps(rows, ensure_ascii=False).replace('<', '\\u003c')
    view = json.dumps(view_state or {}, ensure_ascii=False).replace('<', '\\u003c')
    pictures = json.dumps(icons).replace('<', '\\u003c')
    groups = ([dict(label='Your icons', ids=uploaded[::-1], uploaded=True)] if uploaded else []) + picker_groups()
    groups = json.dumps(groups)   # fixed labels and [a-z0-9_] ids: nothing to escape
    # (the Floor look's "On your Floor" strip: the same script as the Workbench's and Focus Mode's, inline here)
    packs = FLOOR_PACKS.read_text(encoding='utf-8').replace('</', r'<\/')
    badges = ENGINE_BADGE.read_text(encoding='utf-8').replace('</', r'<\/')   # (the store's block badges, inline too)
    generic = GENERIC_PICTURES.read_text(encoding='utf-8').replace('</', r'<\/')   # (the drawing of a capture with no picture, inline too)
    return Template(PAGE.read_text(encoding='utf-8')).substitute(rows=data, gears=options, view=view, icons=pictures,
                                                                 iconGroups=groups, floorPacks=packs, engineBadge=badges,
                                                                 genericPictures=generic)
