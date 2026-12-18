"""Run the catalog off the HX Edit GUI thread and show the active audition."""

import base64
from html import escape
import json
import os
import re
from pathlib import Path
from queue import Empty, Full, Queue
from string import Template
from threading import Event, Lock, RLock, Thread, current_thread
from time import monotonic, sleep
from urllib.parse import unquote, urlsplit

import sys
import tempfile
import threading
import traceback

import floor_capture_store
import floor_firmware
from floor_store_preview import FULL_MODEL

QUESTION = object()     # (optimized_mode: the question is open in the tray; the tone plays once it is answered)
from nam_convert import IR_NAME_LIMIT, convert_batch, keep_end
from nam_library import check_nam, render_library
import nam_light
from tone3000 import (API_HOSTS, ORIGIN, ToneError, get_tone, prepare_model, read_url, remember_link, select_tone,
                      tone_link, tone_url)
from tone_browser import ToneBrowser


CARD = Path(__file__).with_name('tone_card.html')
KEY_HELP = ('Set T3K_PUBLISHABLE_KEY to the publishable key from TONE3000 → Settings → API Keys '
            'and restart HX Edit Unbound.')
# The key saved once (setup.ps1 asks for it), read when T3K_PUBLISHABLE_KEY is not set: as the macOS launcher reads its
# own (start-hx-edit-nam-macos.py, Application Support).
KEY_FILE = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'tone3000-publishable-key'


def publishable_key(environ=None, key_file=None):
    """The TONE3000 Publishable Key: T3K_PUBLISHABLE_KEY when it is set (it wins), else the saved key file. Only a
    "t3k_pub_" key with no whitespace in it is returned; '' otherwise (never a Secret Key)."""
    environ = os.environ if environ is None else environ
    key = (environ.get('T3K_PUBLISHABLE_KEY') or '').strip()
    if not key:
        try:
            key = Path(key_file or KEY_FILE).read_text(encoding='utf-8-sig').strip()
        except (OSError, UnicodeDecodeError):
            key = ''
    return key if key.startswith('t3k_pub_') and not any(c.isspace() for c in key) else ''



def default_version_words(value, store, playable, shown=True):
    """The status line after a version is ticked in the library. store: the Floor keeps its captures in its store (a
    version is named by the block that plays it there, nam_library.STORE_NAMES, and drags use the ticked one), else the
    IR-slot words: the store's on a Floor that has one (shown: floor_firmware.store_shown), else as before it."""
    import nam_library
    key = value if value in nam_library.VERSIONS else 'original'
    if store:            # (each version row has its own Put on block; drags and the Captures drawer use the ticked one)
        action, name, fallback = 'Drags', f'the {nam_library.STORE_NAMES[key]} version', 'the Lite version'
    else:
        action, fallback = 'Put on Floor as Lite (IR slot)' if shown else 'Load on Floor', 'the original'
        name = 'the original' if key == 'original' else f'the {nam_library.VERSIONS[key][0]} version'
    uses = 'use' if store else 'uses'                 # (Drags use, Put on Floor ... uses)
    return (f'{action} now {uses} {name} of this capture.' if playable else
            f'{action} will use {name} once the Floor can play it; until then {fallback}.')


class _LibraryActionSession:
    """Run a sidebar action through the existing workflow without a WebView.

    This is an event queue, not a second device client. TonePreview's same
    target-version, export serialization and native completion guards apply.
    """
    error = None
    close_reason = None

    def __init__(self, action, detached, status_callback=None):
        self.actions = Queue()
        self.actions.put(action)
        self.actions.put('finish')
        self.detached = detached
        self.status_callback = status_callback

    def wait_ready(self):
        return True

    def send(self, kind, **data):
        if kind == 'status' and self.status_callback:
            self.status_callback(data)

    def next_action(self):
        return None if self.detached.is_set() else self.actions.get(timeout=1)

    def is_set(self):
        return self.detached.is_set()

    def close(self):
        pass


def full_loads(floor):
    """The NAM A2 Full's loads as the Floor's 0x4f answer lists them (its block's cost / 100 on path 1, its engine's on
    path 2), for the pages' Original row: {'full_load', 'engine_load'}; {} when this Floor has no Full."""
    if floor is None or not getattr(floor, 'full', False) or not getattr(floor, 'engine', False):
        return {}
    return {'full_load': floor.full_cost / 100, 'engine_load': floor.engine_cost / 100}


class WorkbenchSession:
    """The Workbench's own pages (its Levels) running a session's work without a window: the page's requests come in
    as the session's actions (TonePreview.workbench_action), the same strings the library page posts, and what the
    session would show its window ("status": the Level view, the message) goes to the Workbench page (forward). The
    session stays open until the Workbench closes it (close_window) or HX Edit ends it."""
    error = None
    close_reason = None
    # (what of a status the Workbench page draws; the rest is the library window's)
    SHOWN = ('text', 'busy', 'level', 'can_level', 'levelPage',
             # (the library page's Floor actions: the NAM block it is bound to, Preview, Load / Use, Replace)
             'can_install', 'can_audition', 'trial', 'free_slots', 'replace', 'installed', 'navigation',
             'block_model', 'block_slot', 'inventory',
             # (its versions: making them, hearing them on this PC, what the Floor's firmware plays)
             'light', 'optimize', 'listen', 'listen_source', 'can_train', 'can_optimize', 'pedal_block', 'nam_load', 'pedal_load',
             'lite16_block', 'lite16_load', 'lite14_block', 'lite14_load', 'full_load', 'engine_load',
             # (the training tools those need: an offer to download them, the download, Remove)
             'tools')

    def __init__(self, detached, forward):
        self.actions = Queue()
        self.detached = detached
        self.forward = forward

    def wait_ready(self):
        return True

    def send(self, kind, **data):
        if kind == 'status' and self.forward:
            self.forward('status', {key: data[key] for key in self.SHOWN if key in data})

    def next_action(self):
        while not self.detached.is_set():
            try:
                return self.actions.get(timeout=1)
            except Empty:
                continue
        return None

    def is_set(self):
        return self.detached.is_set()

    def close(self):
        pass


def import_summary(stats):
    """The status line after "Import NAM files": what was added, what was there already, what was not a capture."""
    added, same, bad = stats['added'], stats['same'], stats['bad']
    parts = []
    if added:
        parts.append(f'Added {added} capture{"s" * (added != 1)} to your NAM library on this PC. Nothing was put on the Floor.')
    if same:
        parts.append(f'{same} {"were" if same != 1 else "was"} already in the library.')
    if bad:
        names = ', '.join(bad[:3]) + (f' and {len(bad) - 3} more' if len(bad) > 3 else '')
        parts.append(f'{len(bad)} file{"s" * (len(bad) != 1)} could not be added (not a NAM capture): {names}.')
    if stats.get('more'):
        parts.append('That folder has more .nam files than one import takes: the rest were not looked at. '
                     'Import its subfolders one at a time for those.')
    return ' '.join(parts) or 'No NAM files were found to import.'


# The popped-out window's side panel (T4, 2026-11-25): the same Plays on row and tone card as the Workbench's tray.
SIDE = Path(__file__).with_name('tone_side.html')
CAPTURE_ICONS = Path(__file__).with_name('nam_capture_icons')
_picture_uris = {}


def start_failure(error):
    """What the Workbench's TONE3000 view says when the window could not be made or started, in plain words."""
    if isinstance(error, PermissionError):
        return ('One of its files is in use by another window of HX Edit Unbound. Try again; if it keeps happening, '
                'close HX Edit Unbound and start it again.')
    if isinstance(error, ToneError):
        return str(error)
    return f'Its window could not be prepared on this PC ({error}). Try again.'


def picture_uri(icon):
    """A capture picture (nam_capture_icons/<icon>.png) as a data: URI for the window's side page; '' if none."""
    if not isinstance(icon, str) or not re.fullmatch(r'[a-z0-9_]{1,48}', icon):
        return ''
    if icon not in _picture_uris:
        try:
            _picture_uris[icon] = 'data:image/png;base64,' + base64.b64encode(
                (CAPTURE_ICONS / f'{icon}.png').read_bytes()).decode('ascii')
        except OSError:
            _picture_uris[icon] = ''
    return _picture_uris[icon]


def capture_icon(name, gear=None):
    """The picture id the Workbench gives a capture of this name (capture_icons.pick); '' when it cannot tell."""
    try:
        import capture_icons
        return capture_icons.pick(name or '', gear or None) or ''
    except (OSError, ValueError, KeyError, IndexError):
        return ''


def tone_full(keep, kept, tray, trial, live_store, library, floor, status):
    """A TONE3000 preview's "Put on Floor as Full (store slot)": kept on this PC first (keep(), as Keep on this PC), then
    the library's own action for it, as for an imported .nam (floor_store_live.click: at once through HX Edit when it
    can, else queued; one that is not an A2 Full capture is refused there, with why). Returns the click's thread, or
    None when nothing could be kept."""
    if not keep() or not kept or not kept.get('id'):
        status('This preview\'s original capture is no longer available, so nothing was added. '
               'Preview the tone again, then choose Put on Floor as Full (store slot).')
        return None
    for item in tray:
        if item.get('trial') == trial:
            item['kept'] = True
    import floor_store_live
    return floor_store_live.click(live_store, library, kept['id'], 'send', floor, status)


def tone_put(keep, kept, tray, trial, live_store, library, floor, status, variant):
    """A TONE3000 preview's "Put on Floor" on a Floor whose store holds Lite captures: the variant chosen ('full' as
    tone_full, or a Lite variant of the capture: a fresh download has its original, 'original') kept on this PC first,
    then the library's own action for that variant (its store key, nam_library.store_key). Returns the click's thread."""
    import nam_library
    if variant == 'full':
        return tone_full(keep, kept, tray, trial, live_store, library, floor, status)
    if variant not in nam_library.LITE_VARIANTS:
        return None
    if not keep() or not kept or not kept.get('id'):
        status('This preview\'s original capture is no longer available, so nothing was added. '
               'Preview the tone again, then choose Put on Floor.')
        return None
    for item in tray:
        if item.get('trial') == trial:
            item['kept'] = True
    import floor_store_live
    return floor_store_live.click(live_store, library, nam_library.store_key(kept['id'], variant), 'send', floor, status)


def kept_capture(library, kept, item=None):
    """What the library calls the capture Load on Floor writes (M1, live 2026-11-26 10:30: the block was named by the
    slot's raw IR name until the slot check read it back): its entry's name and picture when this PC keeps it already
    (the same file is one entry, with its first name), else what keep() is about to give it; with no library, the
    tray's. {name, icon, gear, instrument}, or {} when unknown."""
    try:
        if library is not None and kept:
            from hashlib import sha256
            import nam_library
            identity = kept.get('id')
            if not identity and Path(kept['path']).is_file():
                identity = sha256(Path(kept['path']).read_bytes()).hexdigest()
            entry = (library.entries().get(identity) if identity else None) or {
                'name': kept.get('name') or Path(kept['path']).stem, 'gear': kept.get('gear') or ''}
            return {'name': str(entry.get('name') or '')[:96], 'icon': str(library.icon_for(entry) or ''),
                    'gear': str(entry.get('gear') or ''), 'instrument': nam_library.instrument_of(entry)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if isinstance(item, dict) and item.get('name'):
        return {'name': str(item['name'])[:96], 'icon': str(item.get('icon') or ''), 'gear': str(item.get('gear') or '')}
    return {}


def render_card(tone=None, models=(), library=False, tray=False):
    """tray: the window sits in the Workbench (docked or popped out): the tone, its Profile list and its actions are
    in the side panel (the Workbench's tray, or the popped window's own side page), so the card is only its footer:
    the status line, NAM library and Close (T4, 2026-11-25)."""
    visible = tone is not None and not tray
    tone = tone or {}
    cover = (tone.get('images') or [''])[0]
    image = f'<img src="{escape(cover)}" alt="">' if urlsplit(cover).scheme == 'https' else ''
    return Template(CARD.read_text(encoding='utf-8')).substitute(
        hidden='' if visible else 'hidden',
        title=escape(tone.get('title', '')), author=escape('@' + tone.get('user', {}).get('username', '')),
        gear=escape(tone.get('gear', '')), license=escape(tone.get('license', '')), cover=image,
        options=''.join(f'<option value="{int(model["id"])}">{escape(model["name"])}</option>'
                        for model in models),
        library='' if library else 'hidden',
        tray='data-tray' if tray else '',
    )


STORE_SEND_WAIT = 60.0      # seconds Put on block waits for its capture to reach the store before it gives up on the block


def stored_number(library, key):
    """The store number one store key holds on the Floor as the catalog last saw it (state 'on-floor'), or None."""
    try:
        record = library.floor_record(key) or {}
    except Exception:
        return None
    idx = record.get('idx')
    if record.get('stale'):                     # (an older version's copy: nam_library's floorLite note)
        return None
    return idx if record.get('state') == 'on-floor' and type(idx) is int and 1 <= idx <= 128 else None


STORE_LIST_FRESH = 20.0     # seconds a LIST read through HX Edit counts as fresh for Put on block


def fresh_listing(live_store, library, floor, listing=None, *, wait=STORE_SEND_WAIT):
    """The store's LIST a store number is checked against before a block is set to it, or None when none can be had now.
    Through HX Edit's link: its last LIST when read within STORE_LIST_FRESH seconds, else read now (read_list, which
    also brings the catalog in line with it) and waited for. Without that link nothing has written to the store since
    this launch's own LIST (listing(): the start session's), so that one is used."""
    if live_store is not None and getattr(live_store, 'installed', None) is True:
        before = getattr(live_store, 'listed_at', None)
        if getattr(live_store, 'listed', None) is not None and before is not None and monotonic() - before <= STORE_LIST_FRESH:
            return live_store.listed
        try:
            thread = live_store.read_list(library, floor)
        except Exception:
            return None
        if thread is not None:
            thread.join(wait)
            if thread.is_alive():
                return None
        after = getattr(live_store, 'listed_at', None)
        return live_store.listed if after is not None and after != before else None
    try:
        return listing() if listing is not None else None
    except Exception:
        return None


def _checked_number(library, key, variant, listed):
    """The store number the catalog gives this store key when the LIST shows its capture (store id, kind and layer
    byte) there; None otherwise."""
    import floor_lite_store
    number = stored_number(library, key)
    try:
        record = library.floor_record(key) or {}
    except Exception:
        return None
    return number if number is not None and floor_lite_store.holds(listed, number, record.get('cid'), variant) else None


def put_in_store(live_store, library, floor, identity, variant, status, *, wait=STORE_SEND_WAIT, click=None,
                 listing=None):
    """Put on block on a Floor whose capture store holds its NAM Lite captures (floor_firmware.lite_store): the variant's
    store number, sending it first through HX Edit's link when it is not in the store yet (floor_store_live.click, the
    library's own Put on Floor, waited for here). None when it is not there afterwards; status(words) then said why and
    the caller leaves the block as it is. Nothing is queued for later: the block needs the number now.
    The number is the catalog's memory: before it is given for a block, a fresh LIST (fresh_listing; listing: the
    launch's last whole LIST, used without HX Edit's link) must show the capture's store id, kind and layer byte there.
    A catalog number the Floor no longer shows is put right by that LIST, and the capture sent again when it is gone."""
    import nam_library
    state, words = floor_firmware.lite_store_status(floor, variant)
    if state != 'ready':
        status(words)
        return None
    key = nam_library.store_key(identity, variant)
    number = stored_number(library, key)
    if number is not None:
        listed = fresh_listing(live_store, library, floor, listing, wait=wait)
        if listed is None:
            status(f'Model {number} could not be checked against the Floor’s capture store just now. The block was not '
                   'changed: try again in a moment.')
            return None
        checked = _checked_number(library, key, variant, listed)
        if checked is not None:
            return checked
        number = stored_number(library, key)            # (that LIST has put the catalog right)
        if number is not None:
            status(f'The Floor’s capture store does not show this capture at Model {number}. The block was not changed: '
                   'read the store again in the Floor view, then try again.')
            return None
    if live_store is None or getattr(live_store, 'installed', None) is not True:
        status('Putting it in the Floor’s capture store needs HX Edit’s link to the Floor, which is not ready in this '
               'session. Use Put on Floor in the NAM library (it goes at the close), then choose it for the block. '
               'Nothing was changed.')
        return None
    name = f'the {nam_library.STORE_NAMES[variant]} version'          # (a store build: named by its block)
    status(f'Putting {name} in the Floor’s capture store…', busy=True)
    said = []
    if click is None:
        import floor_store_live
        click = floor_store_live.click
    thread = click(live_store, library, key, 'send', floor, said.append)
    if thread is not None:
        thread.join(wait)
        if thread.is_alive():
            status('It is still going to the Floor’s capture store. The block was not changed: choose it for the block '
                   'again once the library says "Model N".')
            return None
    number = stored_number(library, key)
    if number is None:
        status(said[-1] if said else 'It did not reach the Floor’s capture store. The block was not changed.')
        return None
    listed = fresh_listing(live_store, library, floor, listing, wait=wait)   # (the send's own LIST, fresh)
    checked = _checked_number(library, key, variant, listed) if listed is not None else None
    if checked is None:
        status(f'The Floor’s capture store does not show it at Model {number} after the send. The block was not changed.')
    return checked


def card_floor_store(floor, live_store=None, listed=None, library=None):
    """The library card's floor_store: {state, words} (floor_firmware.store_status: the Full), live (Send / Remove go at
    once through HX Edit). A Floor whose store holds its Lite captures (floor_firmware.lite_store) adds lite (the
    original's readiness, as tone_card / tone_side read it), variants ({version: {state, words, blocks}}:
    lite_store_status, and the blocks of this build that play it, smallest first: floor_firmware.store_blocks) and,
    once the store's LIST is read (listed: [StoreEntry]), nextFree (the number a capture sent now lands on, the lowest
    free one that the Lite migration does not still need for an IR-slot capture of this library: floor_capture_store.
    fresh_number; None when there is none; keptFree: the free numbers are all kept for the migration) with listRead."""
    view = dict(zip(('state', 'words'), floor_firmware.store_status(floor)), shown=floor_firmware.store_shown(floor))
    if live_store is not None:
        view['live'] = bool(live_store.offered)
    if not floor_firmware.lite_store(floor):
        return view
    import nam_library
    statuses = {variant: dict(zip(('state', 'words'), floor_firmware.lite_store_status(floor, variant)),
                              blocks=list(floor_firmware.store_blocks(floor, variant)))
                for variant in nam_library.LITE_VARIANTS}
    view.update(lite=statuses['original'], variants=statuses)
    if listed is not None:
        store = floor.store
        taken = {entry.idx for entry in listed}
        # (a number a preview borrowed is left out of the list shown, floor_store_preview.hide, but no send lands on it)
        taken |= {record['number'] for record in getattr(live_store, 'borrowed', None) or ()}
        kept = floor_capture_store._migration_numbers(library, floor, listed) if library is not None else {}
        view.update(listRead=True, nextFree=floor_capture_store.fresh_number(store, taken, kept))
        if view['nextFree'] is None and set(kept) - taken:
            view['keptFree'] = True
        if kept and library is not None:
            # (a Lite waiting in IR slot N goes to N when it is free: per capture version, its own number)
            import lite_migration_ui
            view['ownFree'] = lite_migration_ui.own_numbers(library, kept, taken)
    return view


TONE_PUT_VARIANTS = ('original', 'light16', 'light14', 'pedal', 'full')     # TONE3000's Put on Floor on a Lite-store Floor
# Select Tone on a Lite-store Floor (no preview there yet): the tone is kept in the NAM library, nothing goes to the Floor
STORE_READY_WORDS = 'Pick a tone on the site: it goes to your NAM library. Then choose a version and Put on Floor.'
STORE_KEPT_WORDS = ('In your NAM library on this PC. Preview on this Floor needs HX Edit’s link to its capture store, which is '
                    'not ready now: choose a version and Put on Floor. '
                    'Nothing was sent to the Floor.')


def kept_row(library, kept):
    """The library's row (nam_library.library_row: id, floorStore, floorStoreText, floorLite) of a TONE3000 preview's
    kept capture, for the popped-out window's Put on Floor buttons (tone_side.html); None when none is kept."""
    try:
        if library is None or not isinstance(kept, dict) or not kept.get('id'):
            return None
        import nam_library
        entry = library.entries().get(kept['id'])
        if entry is None:
            return None
        row = nam_library.library_row(kept['id'], entry, lite_store=True)
        return {key: row[key] for key in ('id', 'floorStore', 'floorStoreText', 'floorLite')}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def kept_versions(library, kept):
    """The version keys (Pedal, Light 16, Lighter 14) the library keeps of a TONE3000 preview's capture: none for a fresh
    download (TONE3000's Put on Floor then greys those out with why); [] when unknown."""
    try:
        if library is None or not kept:
            return []
        identity = kept.get('id')
        if not identity:
            from hashlib import sha256
            path = Path(kept['path'])
            identity = sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        import nam_library
        entry = library.entries().get(identity) if identity else None
        return sorted(key for key in ((entry or {}).get('versions') or {}) if key in nam_library.VERSIONS)
    except (OSError, ValueError, KeyError, TypeError):
        return []


def store_status_words(variant, block, number):
    """The status line after Put on block on a Floor whose store holds its Lite captures. A Light / Lighter version
    kept on a NAM A2 Lite block (floor_firmware.store_block: the block keeps its model and knobs) says that its own
    block would save the DSP."""
    import nam_library
    what = f'The {nam_library.STORE_NAMES[variant]} version'              # (a store build: named by its block)
    own = nam_library.VERSIONS[variant][2] if variant in ('light16', 'light14') else block
    saves = f' The block stays {block}: a {own} block plays it with less DSP.' if own != block else ''
    return (f'{what} is Model {number} in the Floor’s capture store; this {block} block plays it now.{saves} '
            'Preset remains unsaved.')


def version_status(what, block, destination):
    """The status line after Put on block of a capture's version (what: 'the Light version', 'the original'). It goes
    in a slot of its own; the slot the block played before is cleared at save time when nothing else uses it (nam_view
    versionRoundPlan), so a discarded preset still finds what it saved."""
    return f'{what[0].upper()}{what[1:]} plays in User IR {destination} on a {block} block. Preset remains unsaved.'


def floor_removed_words(what, slots):
    """After Remove from Floor: which slots are empty now, and that the PC copy stays."""
    slots = sorted(slot for slot in slots if type(slot) is int)
    where = f'slot {slots[0]} is' if len(slots) == 1 else f'slots {", ".join(map(str, slots))} are'
    return f'{what[0].upper()}{what[1:]} is off the Floor: {where} empty now. It stays on this PC.'


SYMBOL = re.compile(r'\bHD2_[A-Za-z0-9_]+')


def plain_notice(text):
    """The words of a notice as the page shows them: never a raw model symbol ("HD2_AmpNAMLite16" reached the Workbench's
    notice on its own, Floor run 2026-12-18). A symbol in a sentence becomes its block's name; a notice that is nothing
    but a symbol is no notice ('')."""
    words = str(text or '').strip()
    if not words or SYMBOL.sub('', words).strip(' .:\'"') == '':
        return ''
    return SYMBOL.sub(lambda m: floor_firmware.BLOCK_NAMES.get(m.group(0), 'NAM A2 Full' if m.group(0) == FULL_MODEL else 'the block'),
                      words)


class TonePreview:
    def __init__(self, script, workspace, converter, detached, message, *, browser_factory=ToneBrowser, client_id='',
                 library=None, payload_callback=None, trace_callback=None, optimize=False, pedal_block=False,
                 level=False, level_di=None, level_files=None, listen_folder=None, nam_load=36.0, pedal_load=7.5,
                 lite16_block=False, lite16_load=28.0, lite14_block=False, lite14_load=25.75, slot_usage=None, floor=None):
        self.script = script
        # What this launch's Floor said about itself (floor_firmware.FloorFirmware, its own 0x4f answer): whether the library
        # may queue "Put on Floor as Full (store slot)" / "Remove Full from Floor" (floor_firmware.store_status); None: not known.
        self.floor = floor
        self.live_store = None         # Send / Remove capture to Floor at once (floor_store_live.LiveStore; the launcher sets it)
        # A Floor whose capture store holds a NAM block's captures: a preview on such a block borrows a free store number
        # (floor_store_preview.StorePreview; the launcher sets it). None: every preview goes to User IR 128, as before.
        self.store_preview = None
        # The store's last whole LIST ([StoreEntry] or None: not read), for the card's "→ Model N" on a Lite-store Floor
        # (the launcher sets it: through HX Edit, else this start's session)
        self.store_listing = lambda: None
        # Which presets this editor has seen use each IR slot (workbench.usage_view of floor_memory), for the library
        # card's "On the Floor: slot 11 · 3 presets" under each version; None: not known here.
        self.slot_usage = slot_usage
        self.nam_load, self.pedal_load = float(nam_load), float(pedal_load)   # the Floor firmware's DSP shares (%)
        # The Floor's firmware has the NAM Lite 16 block (floor_firmware.FloorFirmware.lite16): a Light version (16
        # layers) goes on a block of its own there, at its declared load.
        self.lite16_block, self.lite16_load = bool(lite16_block), float(lite16_load)
        # (and NAM Lite 14: a Lighter version, 14 layers)
        self.lite14_block, self.lite14_load = bool(lite14_block), float(lite14_load)
        # Level presets (HX Unbound): the player's recorded playing (or NAM's input file, when found)
        # played through each snapshot to bring every preset to one output standard (nam_level_flow).
        # level_di: one more place a build says NAM's input file is.
        self.level = bool(level)
        self.level_di = Path(level_di) if level_di else None
        self.level_files = level_files or {}     # restore_file / records_file (tests use their own)
        self.level_flow = None
        self.optimize = bool(optimize)   # Optimize (versions of a capture): experiment builds only for now
        # The Floor's firmware has the NAM Pedal block (builds for it: res/nam-pedal.flag); until a
        # firmware marker can be read, the build says so.
        self.pedal_block = bool(pedal_block)
        # Optimize A/B: where the Listen renders are kept (nam_ab.RENDERS; tests use their own).
        self.listen_folder = Path(listen_folder) if listen_folder else None
        self.library = library  # nam_library.Library on Windows; None hides the library
        self.import_stats = {'added': 0, 'same': 0, 'bad': []}   # "Import NAM files" in progress (importNam/importDone)
        self.payload_callback = payload_callback
        self.workspace = workspace
        self.converter = converter
        self.detached = detached
        self.message = message
        self.browser_factory = browser_factory
        self.client_id = client_id
        self.replies = Queue()
        self.command_lock = RLock()
        self.thread = None
        self.lifecycle_lock = Lock()
        self._library_notification_lock = Lock()
        self._library_notification_pending = None
        self.browser = None
        self.bounds = None
        # Where the Workbench wants the tool's window instead of HX Edit's panel (its lower panel), or None: set by
        # the launcher while a tool is opened from the Workbench's rail (place_over), cleared when the window closes.
        self.bounds_override = None
        self.on_browser_closed = None
        # The window's own Pop out / Dock while it sits in the Workbench: on_presentation('floating' | 'embedded'),
        # so the Workbench goes back to the chain while the window is out (dock_tool brings it back in).
        self.on_presentation = None
        # The Workbench's own session (its Levels page, WorkbenchSession): what it shows goes to workbench_sink(kind,
        # data); on_workbench_closed() when it ends.
        self.workbench = False
        self.workbench_sink = None
        self.on_workbench_closed = None
        self.session = None
        self.tile = None
        self.profile = ''
        self.closing = False
        self.queued = None
        self.sequence = 0
        self.navigation = False
        self.navigation_state = {}
        self.initial_library = False
        self.initial_level = False     # opened from the Level button: the Level page, not the library
        self.initial_look = False      # opened from HX Unbound > Floor look: that page, not the library
        self.initial_action = None
        self.headless = False
        self.close_reason = None
        self.close_intent = Event()
        self.sidebar_status = None
        self.drop_handler = None       # (identity, x, y): the NAM tab's drop onto the chain (nam_sidebar)
        self.native_drag_handler = None   # (identity): a drag of a capture on the Floor, run by HX Edit (nam_sidebar)
        self.target_ready = Event()
        # The trace sink may do disk I/O. Never run it on a Frida callback or the
        # audition worker, and bound memory even when the sink stops responding.
        self._trace_queue = Queue(maxsize=128) if trace_callback else None
        self._trace_stop = Event()
        self._trace_thread = None
        if trace_callback:
            self._trace_thread = Thread(target=self._write_diagnostics, args=(trace_callback,), daemon=True)
            self._trace_thread.start()
        self._library_unsubscribe = library.subscribe(self.library_changed) if library else None

    def _write_diagnostics(self, callback):
        while not self._trace_stop.is_set() or not self._trace_queue.empty():
            try:
                event = self._trace_queue.get(timeout=0.1)
            except Empty:
                continue
            try:
                callback(event)
            except Exception:
                pass  # Diagnostics must not change the audition's outcome.

    def close_diagnostics(self):
        """Launcher shutdown only: drain briefly, with a daemon fallback for a stuck sink."""
        self._trace_stop.set()
        if self._trace_thread and self._trace_thread is not current_thread():
            self._trace_thread.join(timeout=0.25)
        if self._library_unsubscribe:
            self._library_unsubscribe()
            self._library_unsubscribe = None

    def _trace(self, phase, stage, session, *, request=None, action=None, started=None):
        if self._trace_queue is None or self._trace_stop.is_set():
            return
        # Strict values, not just safe field names: never serialize a payload,
        # exception, catalog identity, local path, URL, or token into this trace.
        if phase not in {'browser', 'selection', 'metadata', 'prepare', 'native-command'} or stage not in {
                'started', 'ready', 'unavailable', 'received', 'completed', 'failed',
                'queued', 'replied', 'reply-error', 'timeout', 'detached', 'helper-failed', 'closing', 'closed'}:
            return
        event = {'type': 'tonePreviewPhase', 'phase': phase, 'stage': stage}
        if type(session) is int:
            event['session'] = session
        if type(request) is int:
            event['request'] = request
        if action in {'audition', 'save', 'load', 'use', 'bind', 'end', 'close'}:
            event['action'] = action
        if started is not None:
            event['elapsedMs'] = max(0, round((monotonic() - started) * 1000))
        try:
            self._trace_queue.put_nowait(event)
        except Full:
            pass

    def _trace_call(self, phase, session, operation):
        started = monotonic()
        self._trace(phase, 'started', session)
        try:
            result = operation()
        except Exception:
            self._trace(phase, 'failed', session, started=started)
            raise
        self._trace(phase, 'completed', session, started=started)
        return result

    def inventory_changed(self):
        """Notify the browser after the shared library accepts an atomic inventory."""
        if self.browser:
            self.browser.actions.put({'inventory': True})

    def library_changed(self):
        """Shared sidebar edits also update an already-open expanded view."""
        with self._library_notification_lock:
            browser = self.browser
            if browser and self._library_notification_pending is not browser:
                self._library_notification_pending = browser
                browser.actions.put({'libraryChanged': True})

    def close_requested(self):
        # Browser's IPC reader records Escape/X immediately, while this worker
        # may still be downloading/converting. Do not wait for its queued close
        # action before cancelling a prepared edit. Native-focused Escape sets
        # the same intent in receive(), without depending on helper focus.
        reason = getattr(self.browser, 'close_reason', None)
        return self.close_intent.is_set() or (isinstance(reason, str) and bool(reason))

    def register_payload(self, identity, path):
        if self.navigation and self.library:
            self.library.register_payload(identity, path)
            if self.payload_callback:
                self.payload_callback(self.library.payload_metadata())

    def placed(self):
        """Where the tool's window goes: over the Workbench's lower panel while it asks (bounds_override), else over
        HX Edit's own panel as tone_view reports it."""
        return dict(self.bounds_override) if isinstance(self.bounds_override, dict) else self.bounds

    def _in_workbench(self):
        """The window is one the Workbench placed (docked in its view or popped out from it)."""
        return self.bounds_override is not None and not self.workbench and not self.headless

    def front_tool(self):
        """The chain's banner "Back to TONE3000" while the window is popped out: the window comes forward."""
        browser = self.browser
        if self._in_workbench() and browser is not None and isinstance(self.session, int):
            try:
                # (HX Edit's window is the one in front: it lets the window come forward, then the window's own focus)
                self.script.post({'type': 'toneFront', 'payload': {'session': self.session}})
                return True
            except Exception:
                return browser.send('focus') is not False
        return False

    def place_over(self, bounds):
        """The Workbench's lower panel in HX Edit's window ({visible, x, y, w, h}), or None for HX Edit's own panel."""
        self.bounds_override = dict(bounds) if isinstance(bounds, dict) else None
        if self.browser and isinstance(self.placed(), dict):
            self.browser.send('bounds', **self.placed())

    def _presentation(self, mode):
        """The window's own Pop out or Dock (tone_browser on_presentation): told to the Workbench while the window is
        one the Workbench placed (bounds_override)."""
        if self.bounds_override is not None and self.on_presentation:
            self.on_presentation(mode)

    def dock_tool(self):
        """The Workbench's TONE3000 button while the window it placed is popped out: the window goes back into its
        frame (the window's own Dock). True when asked."""
        browser = self.browser
        if (not self.workbench and self.bounds_override is not None and browser is not None
                and getattr(browser, 'window_mode', None) == 'floating'):
            return browser.send('presentation', mode='embedded', focus=True) is not False
        return False

    def _to_workbench(self, kind, data):
        if self.workbench_sink:
            try:
                self.workbench_sink(kind, data)
            except Exception:    # (the page's copy only: the session goes on)
                pass

    def full_offer(self):
        """Put on Floor as Full (store slot) for a TONE3000 preview, as the library offers it: {state, words, live}
        (floor_firmware.store_status: 'ready' lets it go; the words say why not; live: at once through HX Edit)."""
        state, words = floor_firmware.store_status(self.floor)
        offer = {'state': state, 'words': words, 'live': bool(self.live_store is not None and self.live_store.offered),
                 'shown': floor_firmware.store_shown(self.floor)}
        if floor_firmware.lite_store(self.floor):     # (its store holds Lite captures: a Lite goes there, not to an IR slot)
            lite, why = floor_firmware.lite_store_status(self.floor, 'original')
            offer['lite'] = {'state': lite, 'words': why}
            # (and every version, Lite / Light 16 / Lighter 14 / Pedal / Full, with the number it lands on: the same
            # Put on Floor as the library card's and the Workbench library's)
            listing = getattr(self, 'store_listing', None)
            extra = card_floor_store(self.floor, None, listing() if listing is not None else None,
                                     getattr(self, 'library', None))
            offer.update({key: extra[key] for key in ('variants', 'nextFree', 'listRead', 'keptFree', 'ownFree') if key in extra})
        return offer

    def tone_action(self, action):
        """The Workbench tray's request for the TONE3000 window sitting in it: Keep on this PC, Put on Floor as Lite (IR slot)
        or Put on Floor as Full (store slot) for the preview now (the window's own "keep:<trial>" / "save:<trial>:<slot>" /
        "full:<trial>", checked there as from its card), or
        Stop preview (the window's own "end": the block gets its own capture back), or the block the next preview
        plays on ("target:<dsp>:<block>", as the window's own chooser sends it)."""
        browser = self.browser
        if (not self.workbench and self.bounds_override is not None and browser is not None and isinstance(action, str)
                and (re.fullmatch(r'keep:\d{1,6}|full:\d{1,6}|save:\d{1,6}:\d{1,3}|end|target:[01]:block\d{1,2}|model:\d{1,12}|'
                                  r'again:\d{1,12}:\d{1,12}|choose:[a-z0-9-]{1,20}|'
                                  r'replace:\d{1,3}|auditionSelected|retry|source', action)
                     or re.fullmatch(r'put:\d{1,6}:original', action)          # (a Lite-store Floor's Put on Floor: Lite,
                     or re.fullmatch(r'put:\d{1,6}:(light16|light14|pedal|full)', action))):   # or another version)
            browser.actions.put(action)
            return True
        return False

    def workbench_open(self):
        """Whether the Workbench's own session is running (its Levels page)."""
        return (self.workbench and self.thread is not None and self.thread.is_alive() and self.browser is not None
                and not self.close_intent.is_set())

    def workbench_action(self, action):
        """One of the Workbench page's requests, as the session's action (the library page's own strings)."""
        browser = self.browser
        if self.workbench and isinstance(browser, WorkbenchSession) and isinstance(action, str):
            browser.actions.put(action)
            return True
        return False

    def close_window(self, reason='workbench'):
        """Close the tool's window as its own Close does (the Workbench closed the frame it sat in)."""
        browser = self.browser
        if browser:
            self.close_intent.set()
            browser.actions.put({'close': reason})
            return True
        return False

    def target_words(self, payload):
        """The session's target for the TONE3000 window's banner, with the tone playing now (playing_name: the tray's
        playing row) while a preview plays: "Playing <tone> on <block> · Path n"."""
        words = {key: value for key, value in payload.items() if key != 'type'}
        name = getattr(self, 'playing_name', None)
        if payload.get('preview') and name:
            words['playing'] = name
        return words

    def optimized_on(self):
        """settings.json "optimizedPreview" on a Floor whose store holds its Lite captures (previews on NAM Lite 16 / 14 and
        Pedal blocks too)."""
        import nam_catalog
        return bool(floor_firmware.lite_store(self.floor) and nam_catalog.load_settings().get('optimizedPreview') is True)

    def optimized_target(self):
        """settings.json "optimizedPreview" (off unless true), E3: the bound block's model when it is a NAM Lite 16 / 14 or
        NAM Pedal block on a Floor whose store holds its Lite captures and a store preview can play; else None."""
        import nam_catalog
        import nam_modes
        state = self.navigation_state if self.navigation else {}
        model = state.get('blockOwnModel') or state.get('blockModel')      # (an "as Lite" preview playing: its own model)
        if (model not in nam_modes.OPTIMIZED_MODES or self.store_preview is None or not self.store_preview.offered
                or not floor_firmware.lite_store(self.floor) or nam_catalog.load_settings().get('optimizedPreview') is not True):
            return None
        return model

    def as_lite_playing(self):
        """A preview "as Lite" plays now on the bound block (tone_view.js blockOwnModel: the block was made a NAM A2 Lite for
        it). The next tone or profile then plays as Lite too, on the same temporary block, with no question and no trip
        back to its own model in between (tone_view.js swapAsLite); Floor run 2026-12-18."""
        state = self.navigation_state if self.navigation else {}
        return bool(state.get('bound') and state.get('preview') and state.get('blockOwnModel')
                    and self.optimized_target() is not None)

    def full_target(self):
        """settings.json "optimizedPreview", E3 part 2: whether the bound block is a NAM A2 Full on a Floor whose store holds
        its Lite captures and a store preview can play (the tone goes to a borrowed Full number)."""
        import nam_catalog
        state = self.navigation_state if self.navigation else {}
        return (state.get('blockModel') == FULL_MODEL and self.store_preview is not None and self.store_preview.offered
                and floor_firmware.lite_store(self.floor) and floor_firmware.store_variant(self.floor, 'full')
                and nam_catalog.load_settings().get('optimizedPreview') is True)

    def store_keeps(self):
        """A Floor whose capture store holds its NAM Lite captures where a preview cannot borrow a store number this launch
        (floor_store_preview: HX Edit's link to the store is not in place): Select Tone keeps the tone in the NAM library
        instead (keep_download). False wherever a preview can play."""
        return bool(self.library and floor_firmware.lite_store(self.floor)
                    and not (self.store_preview is not None and self.store_preview.offered))

    def receive(self, payload):
        if payload['type'] == 'toneReply':
            self.replies.put(payload)
        elif payload['type'] == 'storePreviewEnded':
            # (tone_view.js: the block is off a borrowed store number, or keeps it: the number is emptied on a thread)
            if self.store_preview is not None:
                self.store_preview.ended(payload.get('number'), payload.get('cid'), payload.get('state'))
        elif payload['type'] == 'storePreviewAsLite':
            # (settings optimizedPreview: the preview's block made a NAM A2 Lite for it: kept with its borrowed number)
            if self.store_preview is not None:
                try:
                    self.store_preview.as_lite(int(payload['number']), int(payload['dsp']), str(payload['block']),
                                               str(payload['model']), int(payload['slot']))
                except (KeyError, TypeError, ValueError):
                    pass
        elif payload['type'] == 'toneTarget':
            if payload['session'] == self.session and self.navigation:
                if (self.library and self.store_keeps() and payload.get('text')
                        and not payload.get('preview') and not payload.get('quarantined')):
                    # (a Lite-store Floor: no preview there yet and no block needed, Select Tone keeps the tone in the
                    # NAM library: the session's words about hearing it on a block do not apply)
                    payload = dict(payload, text=STORE_READY_WORDS)
                self.navigation_state = dict(payload)
                self.target_ready.set()
                if self.browser:
                    self.browser.send('target', **self.target_words(payload))
                    self.browser.actions.put({'navigation': payload})
        elif payload['type'] == 'toneFocus':
            if payload['session'] == self.session and self.browser:
                self.browser.send('focus')
                if payload.get('page') in ('library', 'catalog', 'level', 'look'):
                    self.browser.actions.put(payload['page'])
            else:
                self._abandon_if_gone(payload['session'])
        elif payload['type'] == 'toneAction':
            if payload['session'] == self.session and self.browser:
                self.browser.actions.put(payload['action'])
            else:
                self._abandon_if_gone(payload['session'])
        elif payload['type'] == 'toneBounds':
            if payload['session'] == self.session:
                self.bounds = payload['bounds']
                if self.browser:
                    self.browser.send('bounds', **self.placed())
        elif payload['type'] == 'toneDismiss':
            # HX Edit picked another model or tile under the pane: close it like Close does
            if payload['session'] == self.session and self.browser:
                self.close_intent.set()
                self.browser.actions.put({'close': payload.get('reason', 'selection-changed')})
        else:
            with self.lifecycle_lock:
                if self.closing and self.thread and self.thread.is_alive():
                    self.queued = payload       # a tile picked as the last pane closes: opens next
                    return
                if not self.thread or not self.thread.is_alive():
                    self.closing = False
                    self.session = payload['session']
                    self.tile = payload.get('tile')  # the TONE3000 tile it was opened from: its block and modes
                    self.profile = payload.get('profile') or ''  # the block's profile name (its tone opens first)
                    self.navigation = bool(payload.get('navigation'))
                    self.navigation_state = {}
                    self.target_ready.clear()
                    self.initial_level = bool(payload.get('level'))
                    self.initial_look = bool(payload.get('look'))
                    self.initial_library = bool(payload.get('library')) or self.initial_level or self.initial_look
                    self.initial_action = payload.get('libraryAction')
                    self.headless = bool(payload.get('headless'))
                    self.workbench = bool(payload.get('workbench')) and self.headless
                    self.close_reason = None
                    self.close_intent.clear()
                    self.bounds = payload['bounds']
                    self.thread = Thread(target=self.run, args=(self.session, payload['window']), daemon=True)
                    self.thread.start()
                    return
            self.script.post({'type': 'toneCommand', 'payload': {
                'session': payload['session'], 'action': 'close', 'id': 0}})

    def _abandon(self, session):
        """Tell HX Edit that this session has no supervisor any more. It edits nothing there: an
        unconfirmed preview stays on the device for review."""
        if self.detached.is_set():
            return
        self._trace('browser', 'abandoned', session)
        try:
            self.script.post({'type': 'toneAbandon', 'payload': {'session': session}})
        except Exception:
            pass

    def _abandon_if_gone(self, session):
        """HX Edit addressed a session that is not running here (its helper or worker ended without a
        confirmed close). Release it there, so the next Browse click starts a new one."""
        with self.lifecycle_lock:
            running = self.thread is not None and self.thread.is_alive()
            current = running and session == self.session
        if not current:
            self._abandon(session)

    def command(self, session, action, **data):
        with self.command_lock:
            return self._command(session, action, **data)

    def _command(self, session, action, **data):
        started = monotonic()

        def check_helper(request=None):
            # Closing an already-exited helper still owes native preview cleanup.
            # Its process health is irrelevant to that one idempotent request.
            if action == 'close':
                return
            error = getattr(self.browser, 'error', None)
            if isinstance(error, str) and error:
                self._trace('native-command', 'helper-failed', session, request=request,
                            action=action, started=started)
                raise ToneError(error + '\n\nThis operation is unconfirmed; no command was retried.')

        if self.detached.is_set():
            self._trace('native-command', 'detached', session, action=action, started=started)
            raise ToneError('HX Edit closed during the TONE3000 audition.')
        check_helper()
        if action not in ('close', 'end') and self.close_requested():
            raise ToneError('Preview cancelled before the pending edit was sent.')
        self.sequence += 1
        sequence = self.sequence
        self._trace('native-command', 'queued', session, request=sequence, action=action)
        try:
            self.script.post({'type': 'toneCommand', 'payload': {
                'id': sequence, 'session': session, 'action': action, **data}})
        except Exception:
            self._trace('native-command', 'failed', session, request=sequence, action=action, started=started)
            raise
        deadline = monotonic() + 35
        while monotonic() < deadline and not self.detached.is_set():
            check_helper(sequence)
            try:
                reply = self.replies.get(timeout=0.25)
            except Empty:
                continue
            if reply['id'] == sequence:
                if reply.get('session', session) != session:
                    continue
                check_helper(sequence)
                self._trace('native-command', 'replied', session, request=sequence, action=action, started=started)
                if reply.get('error'):
                    self._trace('native-command', 'reply-error', session, request=sequence, action=action)
                if reply.get('error') and action == 'close':
                    raise ToneError(reply['error'])
                return reply
        self._trace('native-command', 'detached' if self.detached.is_set() else 'timeout', session,
                    request=sequence, action=action, started=started)
        raise ToneError('HX Edit did not confirm the operation. Check the IRs tab before retrying.')

    def run(self, session, window):
        browser = None
        notice = None
        calm = False                # (the notice is plain information: a toast on the page)
        slot = None
        opened = False
        started = monotonic()
        self._trace('browser', 'started', session)
        try:
            client_id = (self.client_id or publishable_key()).strip()
            if not client_id.startswith('t3k_pub_'):
                if not self.library:
                    raise ToneError(KEY_HELP)
                client_id = ''  # the local library still works without a TONE3000 key
            browser = self.browser = (WorkbenchSession(self.detached, self._to_workbench) if self.workbench else
                                      _LibraryActionSession(self.initial_action, self.detached, self.sidebar_status)
                                      if self.headless else self.browser_factory(window, self.placed(), self.detached))
            if not self.workbench and not self.headless:
                try:
                    browser.on_presentation = self._presentation
                except AttributeError:
                    pass
            # Native HX Edit grants foreground permission only on an explicit
            # Browse click. This carries identity; it never focuses a window.
            browser_pid = getattr(getattr(browser, 'process', None), 'pid', None)
            if self.navigation and isinstance(browser_pid, int) and browser_pid > 0:
                self.script.post({'type': 'toneBrowserProcess', 'payload': {'session': session, 'pid': browser_pid}})
            if browser.wait_ready():
                opened = True
                self._trace('browser', 'ready', session, started=started)
                if not self.workbench and self.bounds_override is not None:
                    self._to_workbench('toolOpen', {'ready': True})   # (the Workbench's view stops waiting for it)
                if not (self.library and (self.initial_library or not client_id)):  # browse() sends the library card
                    browser.send('card', html=render_card(library=bool(self.library), tray=self._in_workbench()), has_tone=False)
                if self.navigation:
                    if self.headless and not self.workbench and not self.target_ready.wait(5):
                        raise ToneError('HX Edit did not report the selected NAM block. Nothing was loaded.')
                    browser.send('target', **{key: value for key, value in self.navigation_state.items() if key != 'type'})
                try:
                    slot = self.browse(browser, session, '' if self.headless else client_id)
                finally:
                    flow, self.level_flow = self.level_flow, None
                    if flow is not None:
                        flow.close()   # a scan or Apply stops, the routing goes back, the watcher ends
            else:
                self._trace('browser', 'unavailable', session, started=started)
                if self._in_workbench():
                    self._to_workbench('toolFailed', {'text': 'Its window did not start. Check that the Microsoft Edge '
                                                              'WebView2 Runtime is installed, then try again.'})
        except (ToneError, ValueError, OSError) as error:
            self._trace('browser', 'failed', session, started=started)
            traceback.print_exc()            # the local launch log only; the trace never holds exceptions
            if self.headless and self.sidebar_status:
                self.sidebar_status({'text':str(error), 'error':str(error), 'busy':False})
            if self._in_workbench() and not opened:
                # (the Workbench's view says it, in place of "HX Edit had no place to open it"; its Try again builds
                # the window again; no second, raw notice: fresh install 2026-11-25, J2)
                self._to_workbench('toolFailed', {'text': start_failure(error)})
            elif not self.detached.is_set():
                notice = (str(error), 0x10)
        except Exception:
            self._trace('browser', 'failed', session, started=started)
            traceback.print_exc()            # the local launch log only
            if self.headless and self.sidebar_status:
                self.sidebar_status({'text':'Could not complete the library action. Nothing was retried.', 'busy':False})
            if not self.detached.is_set():
                notice = ('Could not complete the TONE3000 audition. Check the IRs tab before retrying.', 0x10)
        finally:
            # (a session of the Workbench, or a window sitting in it: its closing word goes to the page, which keeps it
            # on screen until OK, never a box of the launcher's own: live check 2026-11-24 10:43, that box blocked the
            # Workbench's clicks and ended up minimized)
            to_page = bool(self.workbench_sink) and (self.workbench or self.bounds_override is not None)
            helper_error = getattr(browser, 'error', None)
            if isinstance(helper_error, str) and helper_error:
                notice = notice or (helper_error + '\n\nThe operation is unconfirmed; check HX Edit before another audition.', 0x10)
            # Preserve the native binding until restoration is confirmed. Closing
            # a docked helper first can destroy its parameter view/controller.
            # Native restoration addresses the original block, never the visible
            # caption, and remains required if the helper has already exited.
            if not self.detached.is_set():
                self.closing = True
                try:
                    reason = self.close_reason or getattr(browser, 'close_reason', None)
                    if not isinstance(reason, str):
                        reason = 'helper-disconnected'
                    reply = self.command(session, 'close', reason=reason)
                    if reply.get('notice'):
                        calm = not notice and reply.get('calm') is True
                        notice = notice or (reply['notice'], 0x40)
                except (ToneError, OSError) as error:
                    notice = notice or (str(error), 0x10)
                    # No confirmed close: HX Edit may still hold this session, and would then ignore
                    # Browse TONE3000 until it restarts. Tell it this side has gone.
                    self._abandon(session)
            if browser:
                self._trace('browser', 'closing', session, started=started)
                browser.close()
                self.browser = None
                self._trace('browser', 'closed', session, started=started)
                if self.workbench and self.on_workbench_closed:
                    try:
                        self.on_workbench_closed()
                    except Exception:    # (the Workbench's own bookkeeping: never the session's close)
                        pass
                if self.bounds_override is not None:
                    self._to_workbench('toneEnded', {'session': session})   # (the page's tray, banner and tag go)
                    self.bounds_override = None
                    if self.on_browser_closed:
                        try:
                            self.on_browser_closed()
                        except Exception:    # (the Workbench's own bookkeeping: never the browser's close)
                            pass
                if self.sidebar_status and not self.headless:
                    # A cancelled download sends no final status of its own; do not leave the NAM
                    # sidebar showing "Downloading…" with Load/Use disabled.
                    self.sidebar_status({'text': '', 'busy': False})
                error = getattr(browser, 'error', None)
                if isinstance(error, str) and error:
                    notice = notice or (error + '\n\nThe operation is unconfirmed; check HX Edit before another audition.', 0x10)
            if self.detached.is_set() and slot is not None:
                notice = notice or (f'Check User IR {slot}. The audition profile may still be on Helix.', 0x40)
            # Device cleanup and close acknowledgement have finished. A modal
            # notice can remain open indefinitely; it must not reject new starts.
            # An old notice thread must never clear a newer session's ownership.
            with self.lifecycle_lock:
                queued = None
                if self.thread is current_thread():
                    self.thread = None
                    self.closing = False
                    queued, self.queued = self.queued, None
            if queued:
                self.receive(queued)
            notice = notice and plain_notice(notice[0]) and (plain_notice(notice[0]), notice[1])
            if notice and to_page:
                # (calm: plain information, "Back to NAM Lite 16.": the page's toast, gone by itself; else the notice
                # with OK, for what must not be missed)
                self._to_workbench('notice', {'text': notice[0], **({'calm': True} if calm else {})})
            elif notice:
                self.message(*notice)

    def browse(self, browser, session, client_id):
        current = None
        slot = None
        selected = 0
        worker = None
        free_slots = []
        trial = 0
        kept = None  # the current trial's capture for Add to library / Save to Helix
        text = ''
        library = False
        library_content = None
        light = None  # the lighter-capture training shown on the library page
        light_job = None
        optimizing = None    # Optimize: the version being made for one capture, shown on the library page
        optimize_job = None
        listening = None     # Optimize A/B on this PC (nam_ab): {id, key, which, running, match, source, error}
        listen_job = None
        tools = None        # the training tools (nam_tools): {ask: {do, id, key, n}} or the download's state
        tools_job = None
        tools_then = None    # what the user asked for when the download was offered: ('optimize'|'listen', id, key)
        tools_asked = [0]

        def tools_view():
            """The training tools for the page: ready or not, an offer to download them, or the download's progress."""
            if not self.optimize or not self.converter:
                return None
            import nam_tools
            try:
                seen = nam_tools.view(self.converter)
            except OSError:
                seen = {'ready': False, 'scripts': False, 'python': 'missing', 'removable': False}
            return dict(seen, **(tools or {}))

        player = None        # nam_ab.Player, made at the first Listen
        leveling = None      # Level presets: a nam_level_flow.LevelFlow while the Level page has been opened
        level_page = False   # the page shows Level instead of the library
        look_page = False    # the page shows the Floor look instead of the library
        floor_actions = None   # Art packs' actions (floor_send.FloorActions), made when first used
        tone_modes = {}  # TONE3000 tone ID -> the conversion chosen for it (nam_modes.MODES key)
        mode_now = None  # the conversion of the profile being auditioned
        taken = None     # every User IR slot taken: [slot, name] pairs to choose one to replace from
        retry = None     # the audition that found no free slot, run again with the chosen slot
        loaded_now = False  # the profile shown was just loaded on the Floor: it needs no Preview button

        reopen = tone_link(self.profile)  # the block's profile came from this tone: its page opens first
        # The Workbench's TONE3000 tray (while this window sits in the Workbench): each profile picked on the site and
        # where it is now: "getting" (downloading, converting), "ready" (previewing on the selected block: Keep on
        # this PC or Load on Floor), "floor" (loaded into a slot), "failed". Newest first; this window's session only.
        tray = []
        tray_now = None

        def tray_mark(item, **values):
            if item is not None:
                item.update(values)
                tray_out()

        waiting_tone = [False]      # a tone clicked while the tray asked which block plays it
        said = ['', False]          # the last status line and whether it is a busy one (the side panel shows it, U1)
        browse_failed = [False]     # TONE3000's catalog did not open: the side panel offers Try again
        play_mode = ['original']    # the conversion of the audition being played (a NAM Pedal block takes 'pedal' only)
        as_lite = [False]           # (settings optimizedPreview: this audition plays "as Lite" on an optimized block)
        swap = [False]              # (and an "as Lite" plays already: the block only changes number, tone_view swapAsLite)
        full_source = [None]        # (settings optimizedPreview: the profile's .nam bytes, for a NAM A2 Full block)
        question = [None]           # (optimizedPreview: the tray's open question for an optimized block, and what it plays)
        kept_trial = [None]         # the trial kept in the library with no preview (a Lite-store Floor: keeps_download)
        prepared_files = {}         # (tone:profile, conversion) -> the file prepared for it this session
        if self._in_workbench():
            browser.send('sidePage', html=SIDE.read_text(encoding='utf-8'))   # (shown when popped out)
        ends_seen = [0]             # previews ended, as the session counts them (tone_view.js "ends")
        nav_said = ['']             # the last unbound line the session gave (replaced once a block is bound)

        def tray_out():
            # (the banner names the tone playing: sent again when the playing row changes)
            now = next((str(item.get('name') or '') for item in tray
                        if item.get('state') == 'ready' and trial and item.get('trial') == trial), None)
            if now != getattr(self, 'playing_name', None):
                self.playing_name = now
                if self.navigation and self.navigation_state:
                    browser.send('target', **self.target_words(self.navigation_state))
            if self.workbench or self.bounds_override is None or not self.workbench_sink:
                return
            state = self.navigation_state
            # the tone picked now, with its profiles when it has several (the Profile list lives in the tray's card)
            picked = None
            if current is not None:
                tone, models, _ = current
                picked = {'title': str(tone.get('title') or 'TONE3000 tone'), 'gear': str(tone.get('gear') or ''),
                          'profiles': [{'id': int(model['id']), 'name': str(model.get('name') or '')}
                                       for model in models[:40] if isinstance(model.get('id'), int)],
                          'profile': selected if isinstance(selected, int) and selected >= 0 else None}
            # (the library's id of the capture kept from the tone playing now: its versions on the Floor, in the tray)
            for item in tray:
                if item.get('trial') == trial and trial is not None and isinstance(kept, dict) and kept.get('id'):
                    item['libId'] = kept['id']
            data = {'tray': [dict(item) for item in tray[:20]], 'text': text, 'trial': trial,
                    'free_slots': list(free_slots), 'current': tray_now['key'] if tray_now else None,
                    'bound': bool(state.get('bound')),
                    # which block a preview plays on (tone_view.js steerPreview): the preset's NAM
                    # blocks, the one it goes to, and the tray's question or "no NAM block"
                    'choices': list(state.get('choices') or [])[:16], 'target': state.get('target'),
                    'ask': bool(state.get('ask')), 'none': bool(state.get('none')),
                    'preview': bool(state.get('preview')), 'tone': picked,
                    # (the window's bottom bar is gone in the Workbench, U1: its line, its slot to replace when every
                    # User IR slot is taken, Try again after a failed catalog)
                    'said': said[0], 'busy': said[1],
                    # (optimizedPreview: the question for an optimized block, answered in the tray: 'choose:<key>')
                    'question': ({k: question[0][k] for k in ('heading', 'tone', 'choices')} if question[0] else None),
                    'optimized': self.optimized_on(),
                    # a Lite-store Floor: no preview there yet (keeps_download): no Plays on, the library's words
                    'storeBuild': keeps_download(),
                    'replace': [[int(n), str(name)] for n, name in (taken or [])][:128],
                    'can_retry': browse_failed[0],
                    # Put on Floor as Full (store slot): offered as the library offers it (floor_firmware.store_status)
                    # (the versions the library keeps of the capture playing: TONE3000's Put on Floor on a Lite-store Floor)
                    'keptVersions': kept_versions(self.library, kept),
                    'full': self.full_offer()}
            # (a Lite-store Floor: the kept row's card says "In your NAM library…" itself, so the line is not repeated)
            data.update({key: '' for key in ('text', 'said') if data[key] == STORE_KEPT_WORDS})
            self._to_workbench('tone', data)
            # the popped-out window's own side panel: the same, with its pictures (tone_side.html)
            side = dict(data)
            side['tray'] = [dict(item, pic=picture_uri(item.get('icon'))) for item in data['tray']]
            side['choices'] = [dict(choice, pic=picture_uri(capture_icon(choice.get('name'))))
                               for choice in data['choices'] if isinstance(choice, dict)]
            # (a Lite-store Floor: the kept capture's row, for the versions already on the Floor: kept_row)
            if data['storeBuild']:
                side['keptRow'] = kept_row(self.library, kept)
            browser.send('side', data=side)

        def select():
            nonlocal reopen
            page, reopen = reopen, None
            try:
                result = self._trace_call('selection', session, lambda: select_tone(
                    client_id, browser, open_browser=lambda url: browser.navigate(url, page)))
                browser.actions.put((result, None))
            except (ToneError, ValueError, OSError, KeyError) as error:
                browser.actions.put((None, str(error)))

        def start_selection():
            nonlocal worker
            worker = Thread(target=select, daemon=True)
            worker.start()

        def target():
            """What the pane loads into: the tile's block, and the conversion of the current audition."""
            if self.navigation:
                return self.navigation_state.get('label') or 'No audition target selected'
            import nam_modes
            block = (self.tile or {}).get('block', 'NAM A2 Lite')
            title = next((t for k, *_, t, _ in nam_modes.MODES if k == mode_now), None)
            return f'{block} · {title.rpartition(" · ")[0]}' if title else block

        listen_source_seen = [0.0, None]

        def listen_source_name():
            """The guitar "Hear on this PC" would play ('' when there is none), looked up at most every 2 s."""
            import time
            if time.monotonic() - listen_source_seen[0] > 2.0:
                import nam_ab
                try:
                    source = nam_ab.pick_source(extra=[self.level_di] if self.level_di else [])
                except Exception:
                    source = None
                listen_source_seen[:] = [time.monotonic(), source['name'] if source else '']
            return listen_source_seen[1]

        def status(message, busy=False):
            nonlocal text
            if not busy:
                text = message
            said[0], said[1] = str(message or ''), bool(busy)
            if not self.headless and self.sidebar_status:
                self.sidebar_status({'text':message, 'busy':busy})
            tray_out()
            inventory = None
            if self.navigation and self.library:
                inventory = {'rows': [dict(id=identity, irSlots=entry.get('irSlots', []), pendingSlots=entry.get('pendingSlots', []),
                                           versionSlots=entry.get('versionSlots', {}),
                                           slotState=entry.get('slotState', 'unverified'))
                                      for identity, entry in self.library.entries().items()]}
            browser.send('status', text=message, busy=busy,
                         trial=trial if slot is not None or (trial and kept_trial[0] == trial) else None,
                         free_slots=free_slots, model=selected, keep=bool(self.library) and kept is not None and 'id' not in kept,
                         light=light, target=target(), replace=taken or [],
                         navigation=self.navigation, inventory=inventory,
                         libraryView=self.library.view_state() if self.library else None,
                         can_audition=not self.navigation or bool(self.navigation_state.get('bound')),
                         installed=loaded_now,
                         can_train=not self.navigation,
                         optimize=optimizing, can_optimize=self.optimize, pedal_block=self.pedal_block,
                         nam_load=self.nam_load, pedal_load=self.pedal_load,
                         lite16_block=self.lite16_block, lite16_load=self.lite16_load,
                         lite14_block=self.lite14_block, lite14_load=self.lite14_load,
                         **full_loads(self.floor),
                         listen=listening, listen_source=listen_source_name() if self.optimize else None,
                         tools=tools_view(), usage=slot_usage_now(),
                         # (a Floor whose store holds Lite captures: the card's one Put on Floor with every version)
                         floor_store=card_floor_store(self.floor, self.live_store, self.store_listing(), self.library),
                         kept_versions=kept_versions(self.library, kept) if floor_firmware.lite_store(self.floor) else [],
                         store_build=keeps_download(),      # (no Preview there yet: the card hides it)
                         block_model=self.navigation_state.get('blockModel'),
                         block_slot=self.navigation_state.get('blockSlot'),
                         level=leveling.view() if leveling else None, can_level=self.level,
                         levelPage=level_page, lookPage=look_page,
                         look=look_view() if look_page else None,
                         can_install=self.navigation and bool(self.navigation_state.get('bound')) and
                         not self.navigation_state.get('preview') and not self.navigation_state.get('quarantined'))

        def slot_usage_now():
            try:
                return self.slot_usage() if self.slot_usage and self.navigation else []
            except (OSError, ValueError, TypeError):
                return []

        def show_card():
            nonlocal library_content
            if library:
                entries = self.library.entries()
                library_content = library_signature(entries)
                # (a Floor whose store holds its Lite captures: the where-line marks a Lite still in an IR slot as old)
                # (a Floor without a store: its store records are not on the Floor, library_row's store_shown)
                browser.send('card', html=render_library(entries, self.library.view_state(), self.library.pictures,
                                                         store_shown=floor_firmware.store_shown(self.floor))
                             if not floor_firmware.lite_store(self.floor) else
                             render_library(entries, self.library.view_state(), self.library.pictures, lite_store=True),
                             has_tone=False, library=True)
            elif current:
                browser.send('card', html=render_card(*current[:2], library=bool(self.library), tray=self._in_workbench()), has_tone=not self._in_workbench())
            else:
                browser.send('card', html=render_card(library=bool(self.library), tray=self._in_workbench()), has_tone=False)
            status(text)

        def library_signature(entries):
            # Slot proof and view selection update in place. Rebuild only when
            # rows or persistent metadata change, preserving search input focus
            # through scans and ordinary sidebar selection/filter changes.
            transient = {'irSlots', 'pendingSlots', 'slotState'}
            return json.dumps({identity:{key:value for key,value in entry.items() if key not in transient}
                               for identity,entry in entries.items()}, sort_keys=True)

        def library_visibility():
            # Whether the library is what the player sees: the slot check then reads back a changed slot while it is
            # open (nam_view setLibraryBrowsing). The Workbench's session is headless (the Workbench draws the page):
            # it says so too, for its Library view only, not Levels or Floor look (live check 2026-11-25 00:53: never
            # said, so Put on the Floor stayed at "verifying" until the Library was closed).
            if self.navigation and (not self.headless or self.workbench):
                shown = bool(library) and not (self.workbench and (level_page or look_page))
                self.script.post({'type': 'toneLibraryVisibility',
                                  'payload': {'session': session, 'visible': shown}})

        def play(prepare, capture, replace=None, again=None):
            """Audition a converted profile; return the status text, or None when already reported.
            No free User IR slot: the card lists the taken ones, and again(slot) auditions into the chosen one."""
            nonlocal slot, free_slots, trial, kept, taken, retry, loaded_now
            taken = retry = None
            loaded_now = False
            try:
                target_version = self.navigation_state.get('version') if self.navigation else None
                if self.navigation and not self.navigation_state.get('bound'):
                    return 'Select a NAM block in HX Edit to audition this tone.'
                path = self._trace_call('prepare', session, prepare)
                if browser.is_set() or self.close_requested():
                    return None
                slot = None
                if self.navigation and (not self.navigation_state.get('bound') or
                                        self.navigation_state.get('version') != target_version):
                    return 'The selected block changed during download. Select the tone again to audition on the new block.'
                store_number = None
                swap[0] = False
                block_model = self.navigation_state.get('blockModel') if self.navigation else None
                if as_lite[0]:
                    block_model = 'HD2_AmpNAMLite'      # (as Lite: the preview's file is the A2 Lite's, the block is made one)
                elif self.navigation and self.navigation_state.get('blockOwnModel'):
                    block_model = self.navigation_state['blockOwnModel']   # (an "as Lite" playing ends first: its own model)
                if self.store_preview is not None and block_model == FULL_MODEL and self.full_target():
                    # (settings optimizedPreview: a NAM A2 Full block plays it from a borrowed Full number, about 8 s to
                    # send; its own number back, and the borrowed one emptied, at the end, as any store preview)
                    def end_previous():
                        ended = self.command(session, 'storeRestore', targetVersion=target_version)
                        if ended.get('error'):
                            raise ToneError(ended['error'])
                    if full_source[0] is None:
                        return 'This preview plays on a NAM A2 Full block from a TONE3000 profile only.'
                    with tempfile.TemporaryDirectory(prefix='tone-full-', dir=self.workspace) as folder:
                        nam = Path(folder, Path(path).stem + '.nam')
                        nam.write_bytes(full_source[0]())
                        store_number = self.store_preview.start_full(nam, status, end_previous)
                    if self.navigation_state.get('version') != target_version:
                        self.store_preview.unplayed(store_number)
                        return 'The selected block changed while the preview was sent. Select the tone again to hear it there.'
                elif self.store_preview is not None and self.store_preview.target(block_model):
                    # (a block whose Model is a store number on this Floor: the preview borrows a free one first, through
                    # HX Edit's link; the one playing now ends before it: floor_store_preview)
                    def end_previous():
                        ended = self.command(session, 'storeRestore', targetVersion=target_version)
                        if ended.get('error'):
                            raise ToneError(ended['error'])
                    # (as Lite after as Lite: the playing one is not ended, the block keeps the temporary A2 Lite and
                    # moves to the new number, swap; its earlier number is given back once it is off it)
                    swap[0] = bool(as_lite[0] and self.as_lite_playing())
                    store_number = self.store_preview.start(path, block_model, status, None if swap[0] else end_previous)
                    if self.navigation_state.get('version') != target_version:
                        self.store_preview.unplayed(store_number)
                        return 'The selected block changed while the preview was sent. Select the tone again to hear it there.'
                reply = self.command(session, 'audition', file=path,
                                     **({'targetVersion': target_version} if self.navigation else {}),
                                     **({'pedal': True} if play_mode[0] == 'pedal' else {}),
                                     **({'asLite': True} if as_lite[0] else {}),
                                     **({'swap': True} if swap[0] else {}),
                                     **({'replace': replace} if replace else {}),
                                     **({'store': store_number, 'cid': self.store_preview.current['cid'],
                                         'variant': self.store_preview.current['variant']}
                                        if store_number is not None else {}))
                if store_number is not None and reply.get('storeFree'):
                    self.store_preview.unplayed(store_number)       # (the block never played it: it comes off again)
                slot = reply.get('slot')
                free_slots = reply.get('freeSlots', [])
                if reply.get('replace') and again:
                    taken, retry = reply['replace'], again
                    status(reply['error'])
                    return None
                if reply.get('error'):
                    raise ToneError(reply['error'])
                trial += 1
                # (an end that came before this preview played, e.g. the one a store preview gives the earlier tone,
                # end_previous: its message, still queued, must not take this new one's card away; Floor run 2026-12-17)
                ends_now = self.navigation_state.get('ends') if self.navigation else None
                if isinstance(ends_now, int) and not isinstance(ends_now, bool):
                    ends_seen[0] = max(ends_seen[0], ends_now)
                kept = capture(path) if self.library else None
                message = ('Previewing. Nothing is saved yet.' if self.navigation else
                           f'Auditioning in User IR {slot}.')
                if store_number is not None:
                    message = f'Previewing from Model {store_number} of the Floor’s capture store. Nothing is saved yet.'
                elif not free_slots:
                    message += ' No other free slot to save to.'
            except (ValueError, ToneError, OSError) as error:
                message = str(error)
                if slot is not None:
                    status(message)
                    return None
            return message

        def keeps_download():
            """A Floor whose capture store holds its NAM Lite captures (floor_firmware.lite_store) with no store preview
            this launch (store_keeps: HX Edit's link to the store is not in place). Select Tone downloads and
            converts it, then keeps it in the NAM library (keep_download); Put on Floor sends the version chosen."""
            return bool(self.navigation and self.store_keeps())

        def keep_download(prepare, capture):
            """keeps_download's Select Tone: the profile downloaded and converted (prepare), then kept in the NAM library
            on this PC (its original .nam, which is also the Full, with its converted Lite registered as the original's
            payload: keep). Nothing goes to the Floor and no block changes. The status text; None when the window is
            closing, or when it failed (said here, as play() says a failure: the card and its Put on Floor stay on the
            tone kept before, so Put on Floor always sends the tone shown)."""
            nonlocal slot, free_slots, trial, kept, taken, retry, loaded_now
            taken = retry = None
            loaded_now = False
            slot, free_slots = None, []
            before = kept          # (the row before keeps its own capture for Put on Floor when this one fails)
            try:
                path = self._trace_call('prepare', session, prepare)
                if browser.is_set() or self.close_requested():
                    return None
                kept = capture(path)
                if not keep():
                    kept = before
                    status('The downloaded capture could not be kept on this PC. Pick it again on the site.')
                    return None
            except (ValueError, ToneError, OSError) as error:
                kept = before
                status(str(error))
                return None
            trial += 1
            kept_trial[0] = trial
            return STORE_KEPT_WORDS

        def tone_mode(key, name):
            """How to convert a profile for the TONE3000 tile this card was opened from: the tile's only
            mode, or asked once per tone / library capture among its modes. None: cancelled."""
            import nam_modes
            nonlocal mode_now
            keys = (self.tile or {}).get('modes') or ['original']
            if key not in tone_modes:
                mode = nam_modes.choose_tile_mode(name, keys)
                if mode is None:
                    return None
                tone_modes[key] = mode
            mode_now = tone_modes[key]
            return mode_now

        def optimized_mode(key, name, block_model, download, candidate=None, index=None):
            """optimizedPreview's choice for a tone on an optimized block: the version already made (its conversion in
            the cache: plays at once, no question), the one picked before for this tone and block, or the question, in
            the Workbench's tray when it sits there (QUESTION: asked, the tone plays once it is answered, 'choose:<key>')."""
            import nam_modes
            keys = [k for k in nam_modes.OPTIMIZED_MODES.get(block_model, ())
                    if floor_firmware.store_variant(self.floor, nam_modes.VARIANT_OF.get(k, ''))]
            remembered = tone_modes.get(f'{key}@{block_model}')
            if remembered:
                return remembered
            try:
                found = nam_modes.cached_mode(download(), keys)
            except (OSError, ValueError, KeyError, ToneError):
                found = None
            if found:
                return found
            block_name = floor_firmware.BLOCK_NAMES.get(block_model, 'NAM')
            if candidate is not None and self.bounds_override is not None and self.workbench_sink:
                question[0] = {'key': f'{key}@{block_model}', 'heading': f'This is a {block_name} block', 'tone': name,
                               'choices': nam_modes.tray_choices(block_name, keys), 'candidate': candidate, 'index': index}
                return QUESTION
            chosen = nam_modes.choose_optimized(name, block_name, keys)
            if chosen:
                tone_modes[f'{key}@{block_model}'] = chosen
            return chosen

        def audition(candidate, index, replace=None):
            nonlocal current, selected, tray_now
            if self.close_requested():
                return
            tone, models, token = candidate
            store_keep = keeps_download()      # (a Lite-store Floor: no block is needed, none is changed)
            if self.navigation and not store_keep and not self.navigation_state.get('bound'):
                current, selected = candidate, index
                if not library:
                    browser.send('card', html=render_card(tone, models, library=bool(self.library), tray=self._in_workbench()), has_tone=not self._in_workbench())
                # (two or more NAM blocks and none picked: the tray and the strip ask which; the tone plays once one is)
                state = self.navigation_state
                if state.get('ask'):
                    waiting_tone[0] = True
                status(state.get('text') if state.get('ask') or state.get('none') else
                       'Tone selected for browsing. Select a NAM block in HX Edit, then audition this profile.')
                tray_out()
                return
            as_lite[0] = False
            question[0] = None              # (another tone picked: an open question is for the earlier one)
            optimized = self.optimized_target()
            if self.full_target():
                mode = 'original'       # (a NAM A2 Full block: the capture as it is, sent as a Full; no question)
            elif optimized and self.as_lite_playing():
                as_lite[0], mode = True, 'original'     # (the choice carries over while the temporary A2 Lite plays)
            elif optimized:
                # (settings optimizedPreview, E3: a NAM Lite 16 / 14 or NAM Pedal block: a version it plays, made or
                # already made, or the tone "as Lite"; asked once per tone and block)
                mode = optimized_mode(f'tone:{tone.get("id")}', tone.get('title') or 'TONE3000 profile', optimized,
                                      lambda: read_url(models[index]['model_url'], token=token), candidate, index)
                if mode == QUESTION:
                    status('Choose how it plays on this block, in the tray.')
                    tray_out()
                    return
                import nam_modes
                if mode == nam_modes.AS_LITE:
                    as_lite[0], mode = True, 'original'
            else:
                mode = tone_mode(f'tone:{tone.get("id")}', tone.get('title') or 'TONE3000 profile')
            if mode is None:
                status('Cancelled: choose the conversion to audition this tone.')
                return
            key = f'{tone.get("id")}:{models[index].get("id")}'
            if not store_keep:
                tray[:] = [item for item in tray if item['key'] != key]
            # (a Lite-store Floor: the same profile's kept row goes only once this one is kept, so a failed re-select
            # leaves it and its Put on Floor)
            picked = ' – '.join(part for part in (tone.get('title', ''), models[index].get('name', '')) if part)
            try:
                import capture_icons
                icon = capture_icons.pick(picked, tone.get('gear') or None)
            except (OSError, ValueError, KeyError, IndexError):
                icon = ''
            tray_now = {'key': key, 'name': picked or 'TONE3000 profile', 'gear': tone.get('gear', ''), 'icon': icon,
                        'state': 'getting', 'slot': None, 'kept': False, 'trial': None, 'text': ''}
            tray.insert(0, tray_now)
            trial_before = trial
            status('Downloading and loading the selected profile…' if mode == 'original' else
                   'Downloading and converting the selected profile…', busy=True)

            def capture(path):
                source = tone.get('url') or f'{ORIGIN}/tones/{int(tone["id"])}'
                name = ' – '.join(part for part in (tone.get('title', ''), models[index]['name']) if part)
                return dict(path=Path(self.workspace, 'captures', Path(path).stem + '.nam'),
                            name=name, gear=tone.get('gear', ''), source=source, wav=path)

            remember_link(models[index]['id'], tone_url(tone))   # the profile's name ends with this model ID
            play_mode[0] = mode
            full_source[0] = lambda: read_url(models[index]['model_url'], token=token)

            def prepared():
                # (the same profile and conversion again, e.g. a preview moved to another block: the file made before)
                found = prepared_files.get((key, mode))
                if found and Path(found).is_file():
                    return found
                found = prepare_model(models[index], token, self.workspace, self.converter, mode)
                prepared_files[(key, mode)] = found
                return found

            if store_keep:
                message = keep_download(prepared, capture)
            else:
                message = play(prepared, capture, replace, lambda chosen: audition(candidate, index, chosen))
            if trial != trial_before:
                if store_keep:                  # (kept in the library at once, and not playing: the tray draws it so)
                    tray_now.update(kept=True, noPreview=True)
                    tray[:] = [item for item in tray if item['key'] != key or item is tray_now]
                else:                           # (played again: its earlier "heard" row is this one now)
                    tray_now['kept'] = tray_now.get('kept') or any(item.get('kept') for item in tray
                                                                   if item['key'] == key and item is not tray_now)
                    tray[:] = [item for item in tray if item['key'] != key or item is tray_now or item['state'] == 'floor']
                tray_mark(tray_now, state='ready', trial=trial, text='')
            elif tray_now is not None and tray_now['state'] == 'getting':
                tray_mark(tray_now, state='failed', text=message or text)
            if message is None:
                return
            if current is not candidate:
                current = candidate
                if not library:
                    browser.send('card', html=render_card(tone, models, library=bool(self.library), tray=self._in_workbench()), has_tone=not self._in_workbench())
            selected = index
            status(message)

        def audition_local(identity, replace=None):
            nonlocal current
            entry = self.library.entries().get(identity, {})
            mode = tone_mode(f'library:{identity}', entry.get('name') or 'Library capture')
            if mode is None:
                status('Cancelled: choose the conversion to audition this capture.')
                return
            status('Loading the capture from the library…', busy=True)
            play_mode[0] = mode
            as_lite[0], full_source[0] = False, None    # (a library capture: no TONE3000 source, never "as Lite")

            def prepare():
                folder = tempfile.mkdtemp(prefix='library-', dir=self.workspace)
                capture = self.library.export(identity, folder)
                if mode != 'original':                  # the tile's block: a pedal model or a lighter copy
                    import nam_modes
                    out = nam_modes.train([capture], mode, self.workspace, Path(self.converter).with_name('nam_refine.py'))
                    if not out:
                        raise ToneError('Conversion cancelled.')
                    capture = out[0]
                path = convert_batch([capture], self.workspace, self.converter)[0]
                self.register_payload(identity, path)
                return path

            message = play(prepare, lambda _path: dict(id=identity), replace,
                           lambda chosen: audition_local(identity, chosen))
            if message is not None:
                current = None  # the TONE3000 card no longer describes the audition
                status(message)

        def install_local(identity, use_only=False, capture_version=None, version_pick=False):
            """capture_version 'pedal': the kept NAM Pedal version instead of the original; 'light16': the kept Light
            version (16 layers); 'light14' the Lighter one (14). On a NAM Pedal or NAM Lite 16 / 14 firmware the block's model follows what goes on it (a
            Pedal model in a NAM A2 Lite block is silent, a full capture in a NAM Lite 16 block too, and the other way
            round for the pedal), so HX Edit changes the block's model first when it differs."""
            nonlocal current
            version = self.navigation_state.get('version')
            if not self.navigation_state.get('bound'):
                status('Select a NAM block in HX Edit to load this capture.')
                return
            if self.navigation_state.get('preview') or self.navigation_state.get('quarantined'):
                status('End the current preview before loading a library capture.')
                return
            if floor_firmware.lite_store(self.floor):
                # (a Floor whose capture store holds its NAM Lite captures: the store number, never an IR slot)
                install_store(identity, capture_version or 'original', version)
                return
            if capture_version == 'pedal' and floor_firmware.pedal_store(self.floor):
                # (a store that takes Pedal captures without the Lite kind: the Pedal goes there, independently)
                install_store(identity, 'pedal', version)
                return
            status('Using the installed capture…' if use_only else 'Putting the capture on the Floor…', busy=True)
            try:
                values = dict(identity=identity, targetVersion=version)
                if version_pick:      # (the Versions list's Put on block: its new slot is remembered for the preset's round)
                    values['versionPick'] = True
                import nam_library
                import nam_optimize
                if self.pedal_block or self.lite16_block or self.lite14_block:
                    values['model'] = {'pedal': 'HD2_AmpNAMPedal',
                                       **{key: block for key, (_, block) in nam_optimize.LAYER_VERSIONS.items()}
                                       }.get(capture_version, 'HD2_AmpNAMLite')
                if capture_version in nam_optimize.LAYER_VERSIONS:
                    label = nam_library.VERSIONS[capture_version][0]
                    if not self.library.version_path(identity, capture_version).is_file():
                        raise ToneError(f'This capture has no {label} version yet. Make it first.')
                    # Converted like any .nam, then marked with its layers (IR word 7) so the NAM Lite n block plays it
                    made = self.library.export_version(identity, capture_version,
                                                       tempfile.mkdtemp(prefix='library-', dir=self.workspace))
                    path = convert_batch([made], self.workspace, self.converter)[0]
                    from floor_capture import mark_layers, validate_floor_capture_files
                    mark_layers(path, nam_optimize.LAYER_VERSIONS[capture_version][0])
                    validate_floor_capture_files([path], pedal=self.pedal_block, lite16=capture_version == 'light16',
                                                 lite14=capture_version == 'light14')
                    self.library.register_version_payload(identity, capture_version, path)
                    values.update(version=capture_version, file=str(path))
                    if self.payload_callback is not None:      # its slot is then recognized as this capture's Light version
                        self.payload_callback(self.library.payload_metadata())
                elif capture_version == 'pedal':
                    if not self.library.version_path(identity, 'pedal').is_file():
                        raise ToneError('This capture has no Pedal version yet. Optimize it first.')
                    # (a copy in the working folder: HX Edit is given no file from the library's own folder)
                    made = self.library.export_pedal(identity, tempfile.mkdtemp(prefix='library-', dir=self.workspace))
                    from floor_capture import validate_floor_capture_files
                    validate_floor_capture_files([made], pedal=True)
                    values.update(version='pedal', file=str(made))
                    if self.payload_callback is not None:      # its slot is then recognized as this capture's Pedal version
                        self.payload_callback(self.library.payload_metadata())
                elif not use_only:
                    folder = tempfile.mkdtemp(prefix='library-', dir=self.workspace)
                    capture = self.library.export(identity, folder)
                    path = convert_batch([capture], self.workspace, self.converter)[0]
                    self.register_payload(identity, path)
                    values['file'] = path
                if not self.navigation_state.get('bound') or self.navigation_state.get('version') != version:
                    status('The selected block changed. Load this capture again to use the new block.')
                    return
                result = self.command(session, 'use' if use_only else 'load', **values)
                if result.get('error'):
                    raise ToneError(result['error'])
                destination = result.get('loadedSlot') or result.get('usedSlot')
                if not isinstance(destination, int) or not 1 <= destination <= 127:
                    raise ToneError('HX Edit did not confirm the library destination.')
                current = None
                if capture_version == 'pedal':
                    status(version_status('the Pedal version', 'NAM Pedal', destination))
                elif capture_version in nam_optimize.LAYER_VERSIONS:
                    label, _, block = nam_library.VERSIONS[capture_version]
                    status(version_status(f'the {label} version', block, destination))
                elif result.get('loadedSlot'):
                    self.library.mark_pending(identity, destination)
                    status(f'Loaded into User IR {destination}; verifying capture content. Preset remains unsaved.')
                else:
                    status(f'Using the verified capture in User IR {destination}. Preset remains unsaved.')
            except (OSError, ValueError, ToneError) as error:
                status(str(error))

        def install_store(identity, variant, version):
            """Put on block (Use / Load, the sidebar, a drop, the Versions list) on a Floor whose capture store holds its
            NAM Lite captures: the variant's store number (put_in_store: sent through HX Edit first when it is not in the
            store), then the block's model and Model knob to it (tone_view installStore). No IR slot is used. The block
            keeps its model when it plays the variant (a Lighter 14 capture on a NAM Lite 16 or NAM A2 Lite block), else
            it becomes the smallest block of this build that does (floor_firmware.store_block)."""
            try:
                number = put_in_store(self.live_store, self.library, self.floor, identity, variant, status,
                                      listing=getattr(self, 'store_listing', None))
                if number is None:
                    return
                if not self.navigation_state.get('bound') or self.navigation_state.get('version') != version:
                    status(f'The selected block changed. It is Model {number} in the Floor’s capture store: '
                           'choose it again for the new block.')
                    return
                model = floor_firmware.store_block(self.floor, variant, self.navigation_state.get('blockModel'))
                if model is None:
                    raise ToneError(floor_firmware.lite_store_status(self.floor, variant)[1] or 'No block plays it.')
                values = dict(identity=identity, targetVersion=version, store=number, model=model)
                if variant != 'original':
                    values['version'] = variant
                result = self.command(session, 'use', **values)
                if result.get('error'):
                    raise ToneError(result['error'])
                if result.get('storeSlot') != number:
                    raise ToneError('HX Edit did not confirm the store number on the block.')
                status(store_status_words(variant, floor_firmware.BLOCK_NAMES[model], number))
            except (OSError, ValueError, ToneError) as error:
                status(str(error))

        def floor_remove(identity, key):
            """Remove from Floor (a version in the library card): empties the slots holding this version of the capture
            when no preset is known to use them (tone_view floorRemove checks again). The PC copy stays."""
            import nam_library
            entry = self.library.entries().get(identity, {})
            slots = entry.get('irSlots', []) if key == 'original' else (entry.get('versionSlots') or {}).get(key, [])
            what = 'the original' if key == 'original' else f'the {nam_library.VERSIONS[key][0]} version'
            if not slots:
                status(f'{what[0].upper()}{what[1:]} is not on the Floor.')
                return
            status(f'Taking {what} off the Floor…', busy=True)
            try:
                result = self.command(session, 'floorRemove', identity=identity, version=key, slots=list(slots))
                if result.get('error'):
                    raise ToneError(result['error'])
                status(floor_removed_words(what, result.get('cleared') or slots))
            except (OSError, ValueError, ToneError) as error:
                status(str(error))

        def keep_store_preview():
            """Put on Floor of the original while its preview plays from a borrowed store number: kept on this PC (keep),
            then the block keeps the number (tone_view.js storeKeep) and the library records it there."""
            current = self.store_preview.current
            if not keep() or not kept or not kept.get('id'):
                status('This preview\'s original capture is no longer available, so nothing was added. '
                       'Preview the tone again, then choose Put on Floor.')
                return
            for item in tray:
                if item.get('trial') == trial:
                    item['kept'] = True
            try:
                reply = self.command(session, 'storeKeep', store=current['number'],
                                     targetVersion=self.navigation_state.get('version'))
            except ToneError as error:
                status(str(error))
                return
            if reply.get('error'):
                status(reply['error'])
                return
            status(self.store_preview.keep_on_floor(self.library, kept['id'], current))

        def keep():
            """Keep the auditioned capture on this PC. False: its original is not available to keep."""
            if not kept:
                return False
            if 'id' not in kept:
                if not kept['path'].is_file():
                    return False
                kept['id'] = self.library.add(kept['path'], name=kept['name'], gear=kept['gear'],
                                              source=kept['source'])
                self.register_payload(kept['id'], kept['wav'])
            return True

        if client_id:
            start_selection()
        if self.library and (not client_id or self.initial_library):
            library = True
            show_card()
        # (a Workbench session opened on Levels or Floor look says so when that page opens, below: never "shown" first)
        if not (self.workbench and ((self.initial_level and self.level) or (self.initial_look and self.library))):
            library_visibility()
        def start_light(identity, layers, quality):
            nonlocal light, light_job
            entry = self.library.entries()[identity]
            if self.navigation:
                status('This Floor build uses the original A2 Lite engine. Shortened layer variants require a separately compatible firmware build.')
                return
            if not entry.get('canTrain', True):
                status('A lighter version needs the original .nam capture. This library entry contains a converted device capture.')
                return
            layers, steps = int(layers), nam_light.STEPS[quality]
            if layers not in nam_light.LAYERS:
                raise ValueError(f'Unknown layer count: {layers}')
            folder = Path(tempfile.mkdtemp(prefix='light-', dir=self.workspace))
            capture = self.library.export(identity, folder, original=True)
            suffix = f' L{layers}'
            output = folder / 'out' / (keep_end(capture.stem, IR_NAME_LIMIT - len(suffix)) + suffix + '.nam')
            output.parent.mkdir()
            light = {'running': True, 'id': identity, 'layers': layers, 'step': 0, 'steps': steps,
                     'name': f'{entry["name"]} [{layers} layers]', 'gear': entry.get('gear', ''),
                     'source': entry.get('source', ''), 'output': str(output)}
            light_job = nam_light.LightJob(Path(self.converter).with_name('nam_refine.py'), capture, output, layers,
                                           steps, lambda state: browser.actions.put({'light': state}))
            status(f'Training a {layers}-layer version…')

        def start_optimize(identity, kind='pedal'):
            """Make a lighter version: kind 'pedal' (the NAM Pedal fit, ~30 s, pedal captures) or 'light16'
            (16 of the A2 Lite's 23 layers, trained against the capture's own bigger model, ~7 min, any capture)."""
            nonlocal optimizing, optimize_job
            import nam_light
            import nam_optimize
            entry = self.library.entries()[identity]
            if not self.optimize:
                status('Optimize is not available in this build.')
                return
            if not entry.get('canTrain', True):
                status('A lighter version needs the original .nam capture. This library entry is a converted device capture.')
                return
            if not tools_ready(('optimize', identity, kind)):
                return
            if kind in nam_optimize.LAYER_VERSIONS:
                layers = nam_optimize.LAYER_VERSIONS[kind][0]
                folder = Path(tempfile.mkdtemp(prefix='optimize-', dir=self.workspace))
                capture = self.library.export(identity, folder, original=True)
                output = folder / 'out' / 'version.nam'
                output.parent.mkdir()
                trainer = nam_optimize.light_trainer(self.converter)
                optimizing = {'running': True, 'id': identity, 'key': kind, 'step': 0, 'steps': nam_optimize.LIGHT_STEPS,
                              'output': str(output), 'converter': nam_optimize.converter_id(trainer)}
                optimize_job = nam_light.LightJob(trainer, capture, output, layers,
                                                  nam_optimize.LIGHT_STEPS,
                                                  lambda state: browser.actions.put({'optimize': state}))
                import nam_library
                named = (nam_library.STORE_NAMES[kind] if floor_firmware.lite_store(self.floor) else nam_library.VERSIONS[kind][0])
                status(f'Making a {named} version of "{entry.get("name", "")}" (about 10 minutes)…',
                       busy=True)
                return
            key = nam_optimize.version_for(entry.get('gear', ''))
            if key is None:
                status('A Pedal version is for pedal captures (set the type to Pedal). Any capture can have a '
                       + ('Lite 16 version.' if floor_firmware.lite_store(self.floor) else 'Light version.'))
                return
            folder = Path(tempfile.mkdtemp(prefix='optimize-', dir=self.workspace))
            capture = self.library.export(identity, folder, original=True)
            output = folder / 'out' / 'version.wav'
            output.parent.mkdir()
            fitter = nam_optimize.fitter_path(self.converter)
            optimizing = {'running': True, 'id': identity, 'key': key, 'step': 0, 'steps': 400,
                          'output': str(output), 'converter': nam_optimize.converter_id(fitter)}
            optimize_job = nam_optimize.OptimizeJob(fitter, capture, output, 0, 400,
                                                    lambda state: browser.actions.put({'optimize': state}))
            status(f'Optimizing "{entry.get("name", "")}" (about 30 seconds)…', busy=True)

        def optimize_event(state):
            nonlocal optimizing, optimize_job
            optimizing.update(state)
            if 'error' in state:
                optimizing['running'] = False
                optimize_job = None
                status('Optimize cancelled.' if state.get('cancelled') else f'Optimize failed: {state["error"]}')
            elif state.get('done'):
                optimizing['running'] = False
                optimize_job = None
                try:
                    pedal = optimizing['key'] == 'pedal'
                    error = state.get('esr') if pedal else state.get('after')
                    self.library.add_version(optimizing['id'], optimizing['key'], optimizing['output'],
                                             error=error, converter=optimizing['converter'])
                    import nam_library
                    quality = nam_library.version_quality(error)
                    # (a store build: named by its block, nam_library.STORE_NAMES)
                    label = (nam_library.STORE_NAMES if floor_firmware.lite_store(self.floor) else
                             {k: v[0] for k, v in nam_library.VERSIONS.items()})[optimizing['key']] + ' version'
                    block = nam_library.VERSIONS[optimizing['key']][2]
                    on_floor = self.lite14_block if optimizing['key'] == 'light14' else self.lite16_block
                    message = (f'{label} ready: it sounds the same as the original.' if quality == 'same' else
                               f'{label} ready, but it may sound different from the original. Hear both '
                               'before using it.' if quality == 'different' else f'{label} ready.')
                    message += ((' It plays in a NAM Pedal block.' if self.pedal_block else
                                 ' It plays in a NAM Pedal block, which needs Floor firmware with that block.') if pedal else
                                (f' It plays in a {block} block.' if on_floor else
                                 ' It saves DSP once the Floor firmware skips the unused layers.'))
                except (OSError, ValueError, KeyError) as error:
                    optimizing['error'] = str(error)
                    message = f'Could not keep the optimized version: {error}'
                if library:
                    show_card()
                status(message)
            else:
                status(text, busy=True)

        def listen_renders():
            import nam_ab
            return nam_ab.Renders(self.listen_folder or nam_ab.RENDERS)

        def listen(identity, which):
            """Hear on this PC: 'original', or a version's key (pedal, light16). The original and one version are
            rendered as a level-matched pair (nam_ab); the kept pair plays at once."""
            nonlocal listening, listen_job
            import nam_ab
            import nam_library
            import nam_optimize
            if not self.optimize:
                status('Optimize is not available in this build.')
                return
            entry = self.library.entries()[identity]
            kept = [key for key in nam_library.VERSIONS if key in (entry.get('versions') or {})]
            same = listening is not None and listening.get('id') == identity and listening.get('key') in kept
            if which == 'original':     # against the version heard last for this capture, else the first one
                version_key = listening['key'] if same else (kept[0] if kept else None)
            else:
                version_key = which if which in kept else None
            if version_key is None or not entry.get('canTrain'):
                status('This capture has no lighter version to compare yet. Make one first.')
                return
            if listen_job is None and not tools_ready(('listen', identity, which)):
                return
            which = 'original' if which == 'original' else 'pedal'      # the pair's two files
            label = (nam_library.STORE_NAMES[version_key] if floor_firmware.lite_store(self.floor)
                     else nam_library.VERSIONS[version_key][0]) + ' version'
            if listen_job is not None:
                if listening and listening.get('id') == identity and listening.get('key') == version_key:
                    listening['which'] = which          # plays this one when the render is done
                    status(text, busy=True)
                return
            source = nam_ab.pick_source(extra=[self.level_di] if self.level_di else [])
            if source is None:
                status('Listen needs a guitar to play through both: record your guitar on the Level page '
                       '(HX Unbound menu), or put NAM\'s v3 input file in Downloads.')
                return
            capture = self.library.original_path(identity)
            version = self.library.version_path(identity, version_key)
            renders = listen_renders()
            key = nam_ab.cache_key(source, capture, version)
            listening = {'id': identity, 'key': version_key, 'label': label, 'which': which, 'running': False,
                         'match': None, 'source': source['name'], 'error': None, 'playing': None}
            match = renders.lookup(key)
            if match is not None:
                listening['match'] = match
                listen_play()
                return
            listening['running'] = True
            spec = {'fitter': str(nam_optimize.fitter_path(self.converter)), 'capture': str(capture),
                    'version': str(version), 'source': source['path'], 'start': source['start'],
                    'seconds': source['seconds'], 'peak': source['peak']}
            listen_job = nam_ab.RenderJob(renders, key, spec, lambda state: browser.actions.put({'listen': state}))
            status(f'Rendering {source["name"]} through the original and the {label} (about 10 seconds)…', busy=True)

        def listen_play():
            nonlocal player
            import nam_ab
            which = listening['which']
            try:
                player = player or nam_ab.Player()
                player.play(listen_renders().path(listening['match']['key'], which))
                listening['playing'] = which
                # (named: Windows' default output may not be what the player listens on; Floor, 2026-11-29: it played
                # on a Behringer interface's OUT 1-2 and was taken for silence)
                device = nam_ab.default_output()
                status(f'Playing the {"original" if which == "original" else listening.get("label", "version")} on this PC '
                       f'({listening["source"]}){f" through {device}" if device else ""}.')
            except (OSError, RuntimeError, ImportError) as error:
                listening['playing'] = None
                status(f'Could not play on this PC: {error}')

        def listen_event(state):
            nonlocal listen_job
            listen_job = None
            listening['running'] = False
            if 'error' in state:
                listening['error'] = None if state.get('cancelled') else state['error']
                status('Listen cancelled.' if state.get('cancelled') else f'Listen failed: {state["error"]}')
            else:
                listening['match'] = state['match']
                listen_play()

        def tools_ready(then):
            """True when the training tools are there; else offer the download (the page asks) and keep what to do
            once they are."""
            nonlocal tools, tools_then
            import nam_tools
            if tools_job is not None:
                tools_then = then
                status('The training tools are still downloading; this starts when they are ready.', busy=True)
                return False
            if nam_tools.view(self.converter)['ready']:
                return True
            tools_then = then
            tools_asked[0] += 1
            tools = {'ask': {'do': then[0], 'id': then[1], 'key': then[2], 'n': tools_asked[0]}}
            status('Making lighter versions and hearing them needs a one-time download of the training tools.')
            return False

        def tools_download():
            nonlocal tools, tools_job
            import nam_tools
            if tools_job is not None:
                return
            tools = {'running': True, 'text': 'Starting the download'}
            tools_job = nam_tools.ToolsJob(self.converter, lambda state: browser.actions.put({'tools': state}))
            status('Downloading the training tools (a few minutes)…', busy=True)

        def tools_event(state):
            nonlocal tools, tools_job, tools_then
            tools = dict(state)
            if state.get('running'):
                status(state.get('text') or 'Downloading the training tools…', busy=True)
                return
            tools_job = None
            then, tools_then = tools_then, None
            if 'error' in state:
                status(state['error'])
                return
            tools = None
            status('The training tools are ready.')
            if then and then[1] in self.library.entries():
                if then[0] == 'optimize' and optimize_job is None:
                    start_optimize(then[1], then[2])
                elif then[0] == 'listen':
                    listen(then[1], then[2])

        def level_command(action, **data):
            reply = self.command(session, action, **data)
            if reply.get('error'):
                raise ToneError(reply['error'])
            return reply

        def look_view():
            # (its capture rows go by the numbers the look keys its pictures by: store Model numbers on a Floor with a
            # capture store, else User IR slots)
            import floor_store
            from floor_memory import FloorMemory
            from nam_catalog import load_settings
            view = floor_store.page_view(self.library, FloorMemory(self.library.folder), load_settings())
            view['floor'] = floor_view()
            return view

        def floor():
            # Art packs (floor_send.FloorActions, the same as the Workbench's Floor look): its state, Send to
            # Floor / Apply now (HX Edit holds the Floor's only USB link, so the work runs in its own window,
            # floor_send_window.pyw, once HX Edit has closed, and that window opens HX Edit Unbound again), and the
            # real-gear download, whose progress comes back through the session's actions ("floorArt": art_event).
            nonlocal floor_actions
            if floor_actions is None:
                import floor_send
                floor_actions = floor_send.FloorActions(self.library, say=status,
                                                        post=lambda art: browser.actions.put({'floorArt': art}))
            return floor_actions

        def floor_view():
            # (during a download only its row moves: the full reading waits for its end)
            return floor().state(fresh=not (floor().art or {}).get('running'))

        def look_open():
            # The Floor look page (HX Unbound menu): each capture slot's picture and the backgrounds, which go to the
            # Floor with the look (the live look, else when HX Edit closes). Its own window, like Level.
            nonlocal look_page, level_page, library
            if not look_page:
                browser.send('chrome', targetBar=False, title='Floor look · HX Unbound')
                # (its own window; over the Workbench's lower panel when the Workbench placed it there: place_over)
                browser.send('presentation', mode='embedded' if self.bounds_override is not None else 'floating', focus=True)
            look_page, level_page = True, False
            if not library:
                library = True
                show_card()          # the page's library rows: a capture's picture is chosen on its library row
            library_visibility()
            status('Floor look: the pictures and backgrounds Focus View shows.')

        def look_assign(choice):
            import floor_store
            from nam_catalog import load_settings, save_setting
            look = dict(load_settings().get('floorLook') or {})
            if choice is None:
                look.pop('assign', None)
            else:
                look['assign'] = floor_store.assignment(choice, [scene['id'] for scene in floor_store.scenes()])
            save_setting('floorLook', look)
            status(('Backgrounds changed.' if choice is not None else 'Backgrounds back to the defaults.') +
                   # (this page's Floor actions don't run the live look, so it can't say which: both, without the term)
                   ' On your Floor at once while HX Edit shares its Floor link, else when HX Edit closes.')

        def level_open():
            # The Level page: the current preset, after putting right a measurement cut short. It is a
            # tool of its own (HX Unbound menu), so it opens in its own window without the NAM-block bar.
            nonlocal leveling, level_page, look_page
            if not level_page:
                browser.send('chrome', targetBar=False, title='Level presets · HX Unbound')
                # (its own window; over the Workbench's lower panel when the Workbench placed it there: place_over)
                browser.send('presentation', mode='embedded' if self.bounds_override is not None else 'floating', focus=True)
            level_page, look_page = True, False
            library_visibility()
            from nam_level_flow import LevelFlow
            if leveling is None:
                leveling = LevelFlow(level_command, lambda: browser.actions.put({'levelChanged': True}),
                                     di=self.level_di, **self.level_files)
                self.level_flow = leveling      # closed by run() too, if browse() ends with an error
            leveling.open()
            status(leveling.view()['message'])

        def level_do(name, *args):
            from nam_level_flow import LevelError
            try:
                getattr(leveling, name)(*args)
                status(leveling.view()['message'], busy=True)
            except (LevelError, ToneError, ValueError, TypeError, KeyError) as failure:
                status(f'Level: {failure}')

        def light_event(state):
            nonlocal light, light_job
            light.update(state)
            if 'error' in state:
                light['running'] = False
                light_job = None
                status('Training cancelled.' if state.get('cancelled') else f'Training failed: {state["error"]}')
            elif state.get('done'):
                light['running'] = False
                light_job = None
                try:
                    light['result'] = self.library.add(light['output'], name=light['name'], gear=light['gear'],
                                                       source=light['source'])
                    message = f'Added "{light["name"]}" to the library. Audition it or save it to Helix.'
                except (OSError, ValueError) as error:
                    light['error'] = str(error)
                    message = f'Could not add the trained capture to the library: {error}'
                if library:
                    show_card()  # the new row
                status(message)
            else:
                status(text)

        # The tray's first word: the session's target word may have come before this window was up (live 2026-11-25
        # 20:25:44: the first open's tray said "no NAM block" while the strip asked which block)
        tray_out()

        if self.initial_look and self.library:     # opened from HX Unbound > Floor look
            try:
                look_open()
            except (OSError, ValueError) as failure:
                status(f'Floor look: {failure}')
        if self.initial_level and self.level:     # opened from the Level button
            try:
                level_open()
            except (ToneError, OSError) as failure:
                status(f'Level: {failure}')

        while (action := browser.next_action()) is not None:
            if isinstance(action, dict):
                if 'close' in action:
                    self.close_intent.set()
                    self.close_reason = action['close'] if isinstance(action['close'], str) else 'close-button'
                    break
                if action.get('inventory'):
                    status(text)
                if action.get('libraryChanged'):
                    with self._library_notification_lock:
                        if self._library_notification_pending is browser:
                            self._library_notification_pending = None
                    if library and library_signature(self.library.entries()) != library_content:
                        show_card()
                    else:
                        status(text)
                if 'navigation' in action:
                    state = action['navigation']
                    ends = state.get('ends')
                    if isinstance(ends, int) and not isinstance(ends, bool) and ends > ends_seen[0]:
                        # a preview ended, by Stop or by itself (another block selected, a snapshot, a preset): the
                        # tray's card is no longer "Playing on" (live 2026-11-25 15:50:21 it still was after an auto-end)
                        ends_seen[0] = ends
                        # (the session's state now, not only this message's: a preview that started since plays on)
                        if (not state.get('preview') and not self.navigation_state.get('preview')
                                and not (trial and kept_trial[0] == trial)):
                            slot, free_slots, kept = None, [], None
                            if tray_now is not None:
                                tray_now['trial'] = None
                            tray_out()
                    if state.get('version') == self.navigation_state.get('version'):
                        if not state.get('bound'):
                            free_slots = []
                            if not state.get('preview'):
                                slot = None
                        if keeps_download():
                            pass        # (a Lite-store Floor: nothing plays on the block, its audition words do not apply)
                        elif not state.get('bound'):
                            nav_said[0] = state.get('text') or ''
                            status(nav_said[0])
                        else:
                            # (bound now: an earlier "Select a NAM block…" line gives way to the session's own)
                            stale = not text or text == nav_said[0] or text.startswith('Select a NAM block') or \
                                text.startswith('Tone selected for browsing')
                            status(state.get('text') or '' if stale else text)
                    tray_out()
                    # The tone clicked while the tray asked which block plays it: heard once one is chosen (and bound:
                    # tone_view binds only the chosen block while it steers to it).
                    if (waiting_tone[0] and state.get('version') == self.navigation_state.get('version') and state.get('bound')
                            and not state.get('preview') and current is not None and slot is None):
                        waiting_tone[0] = False
                        audition(current, max(0, selected))
                if light is not None and 'light' in action:
                    light_event(action['light'])
                if optimizing is not None and 'optimize' in action:
                    optimize_event(action['optimize'])
                if listening is not None and 'listen' in action:
                    listen_event(action['listen'])
                if 'floorArt' in action and floor_actions is not None:
                    floor_actions.art_event(action['floorArt'])
                if 'tools' in action:
                    tools_event(action['tools'])
                if leveling is not None and 'levelChanged' in action:
                    view = leveling.view()
                    status(view['progress'] or view['message'], busy=bool(view['running']))
                continue
            if self.navigation and isinstance(action, str) and re.fullmatch(r'target:[01]:block\d{1,2}', action):
                # the Plays on row (the tray, the popped window's side panel): the block the preview plays on. While a
                # preview plays it moves there (T2): the block playing it gets its own capture back (the usual clean-up,
                # End preview), then the same tone plays on the other block (the file prepared before: no download).
                _, dsp, block = action.split(':')
                aim = self.navigation_state.get('target') or {}
                if aim.get('dsp') == int(dsp) and aim.get('id') == block:
                    continue
                try:
                    moving = bool(self.navigation_state.get('preview')) and current is not None
                    if moving:
                        reply = self.command(session, 'end')
                        if reply.get('error') or not reply.get('ended'):
                            status(reply.get('error') or reply.get('notice') or 'The preview could not be moved.')
                            continue
                        slot, free_slots, kept = None, [], None
                        if tray_now is not None:
                            tray_now['trial'] = None
                        tray_out()
                    reply = self.command(session, 'target', dsp=int(dsp), block=block)
                    if reply.get('error'):
                        status(reply['error'])
                    elif current is not None and slot is None and not keeps_download():
                        waiting_tone[0] = True
                        if moving:
                            status('Moving the preview: the other block gets its own capture back, then it plays here.')
                except ToneError as error:
                    status(str(error))
                continue
            if self.navigation and action in ('bind', 'end'):
                try:
                    reply = self.command(session, action)
                    if reply.get('error'):
                        status(reply['error'])
                    elif action == 'end':
                        # (a tone kept with no preview, a Lite-store Floor: nothing played, so its Put on Floor stays)
                        if reply.get('ended') and not (trial and kept_trial[0] == trial):
                            slot, free_slots, kept = None, [], None
                            if tray_now is not None:                 # (the tray: it is no longer the one playing)
                                tray_now['trial'] = None
                        if not (trial and kept_trial[0] == trial) or reply.get('notice'):
                            status(reply.get('notice') or 'Preview ended. Choose another tone to audition.')
                    else:
                        status('Target selected. Choose a profile to audition.')
                except ToneError as error:
                    status(str(error))
                continue
            if action == 'auditionSelected' and current is not None:
                audition(current, max(0, selected))
                continue
            if isinstance(action, tuple):
                selection, error = action
                worker = None
                self._trace('selection', 'received', session)
                if error:
                    browser.send('browseError', text=error)
                    browse_failed[0] = True
                    status(error)
                    continue
                if selection is None:
                    break
                else:
                    start_selection()
                    tone_id, token = selection
                    try:
                        tone, models = self._trace_call('metadata', session, lambda: get_tone(tone_id, token))
                        converts = any(m != 'original' for m in (self.tile or {}).get('modes') or ['original'])
                        if converts and len(models) > 1:
                            # a conversion takes a while: the user picks the profile first (the card's list)
                            current, selected = (tone, models, token), -1
                            if not library:
                                browser.send('card', html=render_card(tone, models, library=bool(self.library), tray=self._in_workbench()),
                                             has_tone=not self._in_workbench())
                            status(f'{len(models)} profiles in this tone. Pick one under Profile to convert it.')
                            tray_out()
                        else:
                            audition((tone, models, token), 0)
                    except (ToneError, ValueError, OSError) as error:
                        status(str(error))
                    continue
            if action == 'cancel':
                self.close_reason = 'window-close'
                break
            if action == 'finish':
                self.close_reason = 'library-action-completed' if self.headless else 'close-button'
                break
            if action.startswith('choose:'):          # (the tray's answer to an optimized block's question)
                asked, question[0] = question[0], None
                if asked is not None:
                    chosen = action.partition(':')[2]
                    if chosen in [c['key'] for c in asked['choices']]:
                        tone_modes[asked['key']] = chosen
                        audition(asked['candidate'], asked['index'])
                    else:
                        status('Cancelled: nothing plays. Pick a tone again to hear it.')
                tray_out()
                continue
            if action.startswith('replace:'):          # the taken User IR slot the user chose to audition in
                chosen = action.partition(':')[2]
                if retry and any(chosen == str(taken_slot) for taken_slot, _ in taken or []):
                    retry(int(chosen))
                continue
            if action.startswith('save:'):
                if slot is None:
                    continue
                prefix, _, destination = action.rpartition(':')
                if prefix != f'save:{trial}' or not any(destination == str(free) for free in free_slots):
                    continue
                status(f'Saving to User IR {destination}…', busy=True)
                try:
                    # (the capture's own name and picture, as the library has it, for the block now holding it: M1)
                    playing = next((item for item in tray if item.get('trial') == trial), None)
                    reply = self.command(session, 'save', slot=int(destination),
                                         capture=kept_capture(self.library, kept, playing),
                                         **({'targetVersion': self.navigation_state.get('version')} if self.navigation else {}))
                    slot = reply.get('slot')
                    free_slots = reply.get('freeSlots', [])
                    message = ''
                    if reply.get('savedSlot'):
                        loaded_now = True
                        message = (f'Saved to this PC and loaded on the Floor in User IR {reply["savedSlot"]}. '
                                   'The preset is not saved yet.' if self.navigation else
                                   f'Saved in User IR {reply["savedSlot"]}.')
                    if reply.get('savedSlot'):
                        for item in tray:
                            if item.get('trial') == trial:
                                tray_mark(item, state='floor', slot=reply['savedSlot'], kept=True)
                    if reply.get('savedSlot') and self.library:
                        try:
                            if not keep():
                                message += ' It could not be added to the library on this PC.'
                            if self.navigation and kept and kept.get('id'):
                                self.library.mark_pending(kept['id'], reply['savedSlot'])
                        except (OSError, ValueError) as error:
                            message += f' Could not add it to the library: {error}'
                    if reply.get('error'):
                        message = f'{message} {reply["error"]}'.strip()
                    if reply.get('notice'):
                        message = f'{message} {reply["notice"]}'.strip()
                    status(message)
                except ToneError as error:
                    status(str(error))
                continue
            if self.library:
                command, _, argument = action.partition(':')
                identity, _, value = argument.partition(':')
                try:
                    if command == 'libraryView':
                        self.library.update_view(json.loads(argument))
                        status(text)
                    elif command in {'library', 'catalog'}:
                        if command == 'catalog' and not client_id:
                            status(KEY_HELP)
                            continue
                        library = command == 'library'
                        if level_page or look_page:
                            browser.send('chrome', targetBar=True, title='TONE3000 · HX Edit Unbound')
                        level_page = look_page = False
                        library_visibility()
                        show_card()
                    elif command == 'full' and argument == str(trial):
                        # Put on Floor as Full (store slot): kept on this PC first (as Keep on this PC), then the same
                        # action as the library's for an imported .nam (floor_store_live.click: at once through HX
                        # Edit when it can, else queued; a capture that is not an A2 Full is refused there, with why)
                        tone_full(keep, kept, tray, trial, self.live_store, self.library, self.floor, status)
                    elif (command == 'put' and argument.partition(':')[0] == str(trial)
                          and argument.partition(':')[2] in TONE_PUT_VARIANTS and slot is not None
                          and self.store_preview is not None and self.store_preview.promotes(argument.partition(':')[2])):
                        # (the same version's preview plays from a borrowed store number: that number becomes the
                        # capture's, the block keeps it, no second upload: floor_store_preview.keep_on_floor)
                        keep_store_preview()
                    elif (command == 'put' and argument.partition(':')[0] == str(trial)
                          and argument.partition(':')[2] in TONE_PUT_VARIANTS):
                        # Put on Floor on a Floor whose store holds Lite captures: the version chosen (Lite, Light 16,
                        # Lighter 14, Pedal, Full), kept on this PC, then the library's own action for it (tone_put;
                        # a version the capture does not have yet is refused there with why)
                        tone_put(keep, kept, tray, trial, self.live_store, self.library, self.floor, status,
                                 argument.partition(':')[2])
                    elif command == 'keep' and argument == str(trial):
                        made = keep()
                        if made:
                            for item in tray:
                                if item.get('trial') == trial:
                                    item['kept'] = True
                        status('Saved to your NAM library on this PC. Nothing changed on the Floor.' if made else
                               'This preview\'s original capture is no longer available, so nothing was added. '
                               'Preview the tone again, then choose Save to PC.')
                    elif command == 'pick' and identity in self.library.entries():
                        audition_local(identity)
                    elif (self.navigation and command in ('use', 'load') and identity in self.library.entries()
                          and floor_firmware.lite_store(self.floor)):
                        # A Floor whose capture store holds its NAM Lite captures: the variant chosen with it (the
                        # card's and the sidebar's Put on Floor), else the default version where this Floor plays it
                        import nam_library
                        variant = value or self.library.default_version(identity)
                        if variant not in nam_library.LITE_VARIANTS:
                            status('Unknown version.')
                        else:
                            if not value and floor_firmware.lite_store_status(self.floor, variant)[0] != 'ready':
                                variant = 'original'
                            install_local(identity, capture_version=None if variant == 'original' else variant)
                    elif self.navigation and command in ('use', 'load') and identity in self.library.entries():
                        # The capture's default version, where the Floor's firmware plays it (a Pedal version needs
                        # the NAM Pedal block; a Light one the NAM Lite 16 block, a firmware that skips layers).
                        default = self.library.default_version(identity)
                        if default == 'pedal' and self.pedal_block:
                            install_local(identity, capture_version='pedal')
                        elif (default == 'light16' and self.lite16_block) or (default == 'light14' and self.lite14_block):
                            install_local(identity, capture_version=default)
                        else:
                            install_local(identity, use_only=command == 'use')
                    elif self.navigation and command == 'nativeDrag' and identity in self.library.entries():
                        if self.native_drag_handler:
                            self.native_drag_handler(identity)
                    elif self.navigation and command == 'drop' and identity in self.library.entries():
                        # Dragged from this page onto HX Edit's chain: the NAM tab's drop does the rest
                        # (the block under the pointer, made a NAM block if need be, then Use or Load).
                        x, _, y = value.partition(':')
                        if not self.drop_handler or not re.fullmatch(r'-?\d{1,5}', x) or not re.fullmatch(r'-?\d{1,5}', y):
                            status('Open the NAM tab once, then drag the capture again.')
                        else:
                            self.drop_handler(identity, int(x), int(y))
                    elif self.navigation and command == 'useVersion' and identity in self.library.entries():
                        # Optimize: put the Pedal or Light version (or the original again) on the selected NAM block
                        if value not in ('pedal', 'light16', 'light14', 'original'):
                            status('Unknown version.')
                        elif floor_firmware.store_variant(self.floor, value):
                            # (a Floor whose store plays this version: Put on block says why when no block of it does)
                            install_local(identity, capture_version=None if value == 'original' else value,
                                          version_pick=True)
                        elif value == 'pedal' and not self.pedal_block:
                            status('The Pedal version needs NAM Pedal firmware on the Floor.')
                        elif value == 'light16' and not self.lite16_block:
                            status(f'The {"Lite 16" if floor_firmware.lite_store(self.floor) else "Light"} version needs Floor firmware with the NAM Lite 16 block.')
                        elif value == 'light14' and not self.lite14_block:
                            status(f'The {"Lite 14" if floor_firmware.lite_store(self.floor) else "Lighter"} version needs Floor firmware with the NAM Lite 14 block.')
                        elif value == 'original' and not (self.pedal_block or self.lite16_block or self.lite14_block):
                            status('The Pedal version needs NAM Pedal firmware on the Floor.')
                        else:
                            install_local(identity, capture_version=None if value == 'original' else value, version_pick=True)
                    elif self.navigation and command == 'floorRemove' and identity in self.library.entries():
                        # Remove from Floor: a version (or the original) that no preset uses; the PC copy stays
                        if value in ('original', 'pedal', 'light16', 'light14'):
                            floor_remove(identity, value)
                        else:
                            status('Unknown version.')
                    elif command in ('storeSend', 'storeRemove') and identity in self.library.entries():
                        # Put on Floor as Full (store slot) / Remove Full from Floor: at once through HX Edit's link when it can
                        # (floor_store_live), else queued for the close or the next start. A Lite version on a Floor
                        # whose store holds them ("storeSend:<id>:<variant>", the card's Put on Floor): its store key
                        import floor_store_live
                        import nam_library
                        if value and value != 'full' and value not in nam_library.LITE_VARIANTS:
                            status('Unknown version.')
                        else:
                            if value and value != 'full':
                                identity = nam_library.store_key(identity, value)
                            floor_store_live.click(self.live_store, self.library, identity,
                                                   'send' if command == 'storeSend' else 'remove', self.floor, status)
                    elif command == 'gear':
                        self.library.update(identity, gear=value)
                    elif command == 'versionDefault' and identity in self.library.entries():
                        self.library.set_default(identity, value)
                        store = floor_firmware.lite_store(self.floor)
                        if store:
                            # (a Floor whose store holds its Lite captures: Put on block's default, where this Floor offers it)
                            playable = (value in ('', 'original')
                                        or floor_firmware.lite_store_status(self.floor, value)[0] == 'ready')
                        else:
                            playable = (value in ('', 'original') or (value == 'pedal' and self.pedal_block)
                                        or (value == 'light16' and self.lite16_block) or (value == 'light14' and self.lite14_block))
                        status(default_version_words(value, store, playable, floor_firmware.store_shown(self.floor)))
                    elif command == 'instrument' and identity in self.library.entries():
                        self.library.set_instrument(identity, value or None)
                    elif command == 'icon' and identity in self.library.entries():
                        self.library.set_icon(identity, value)
                    elif command == 'iconUpload' and identity in self.library.entries():
                        try:
                            picture = base64.b64decode(value, validate=True)
                        except ValueError:
                            raise ValueError('The picture could not be read.')
                        self.library.set_icon(identity, self.library.add_picture(picture))
                    elif command == 'importNam':
                        # Import NAM files (button, or files and folders dropped on the page): one file a message,
                        # kept on this PC only (no conversion, nothing on the Floor); importDone reports and refreshes.
                        file_name = unquote(identity)[:255]
                        stats = self.import_stats
                        try:
                            data = base64.b64decode(value, validate=True)
                            check_nam(data)
                        except ValueError:
                            stats['bad'].append(file_name)
                        else:
                            try:
                                new = self.library.add_data(data, file_name, source='file', notify=False)[1]
                            except ValueError:      # (already in the library: a kept WAV's original, add_data)
                                new = False
                            stats['added' if new else 'same'] += 1
                    elif command == 'importDone':
                        stats, self.import_stats = self.import_stats, {'added': 0, 'same': 0, 'bad': []}
                        self.library.changed()
                        status(import_summary(stats))
                    elif command == 'iconDelete':
                        self.library.remove_picture(identity)   # identity: the uploaded icon's id
                    elif command == 'light' and identity in self.library.entries() and light_job is None:
                        layers, _, quality = value.partition(':')
                        start_light(identity, layers, quality)
                    elif command == 'lightCancel' and light_job is not None:
                        light_job.cancel()
                    elif command == 'optimize' and identity in self.library.entries() and optimize_job is None:
                        start_optimize(identity, value or 'pedal')
                    elif command == 'optimizeCancel' and optimize_job is not None:
                        optimize_job.cancel()
                    elif command == 'toolsDownload' and self.optimize:
                        tools_download()
                    elif command == 'toolsCancel' and tools_job is not None:
                        tools_job.cancel()
                    elif command == 'toolsDismiss' and tools_job is None:
                        tools, tools_then = None, None
                        status('No download. Making a lighter version asks again next time.')
                    elif command == 'toolsRemove' and self.optimize and tools_job is None and optimize_job is None \
                            and listen_job is None:
                        import nam_tools
                        try:
                            nam_tools.remove()
                            status('Removed the training tools (about 1.4 GB). Making a lighter version downloads them '
                                   'again.')
                        except OSError as error:
                            status(f'Could not remove the training tools: {error}')
                    elif command == 'listen' and identity in self.library.entries():
                        listen(identity, value)
                    elif command == 'listenStop' and listening is not None:
                        if listen_job is not None:
                            listen_job.cancel()
                        if player is not None:
                            player.stop()
                        listening['playing'] = None
                        status('Stopped.')
                    elif command in ('look', 'lookOpen'):
                        look_open()
                    elif command == 'lookAssign':
                        look_assign(json.loads(argument) if argument else None)
                    elif command in ('floorSend', 'floorApply', 'floorCheck') and self.library:
                        floor().hand_over({'floorSend': 'send', 'floorApply': 'apply', 'floorCheck': 'check'}[command])
                    elif command == 'floorUse' and self.library:
                        # Art packs' Show gear as (names and pictures together; HX Edit shows the names from its next start)
                        floor().use(argument)
                        status('Kept. HX Edit shows the new names and pictures the next time it starts.')
                    elif command == 'artGet' and argument in ('named', 'plain', 'captures') and self.library:
                        floor().art_get(argument)
                    elif command == 'artStop' and floor_actions is not None:
                        floor_actions.art_stop()
                    elif command == 'floorRestarted' and self.library:
                        floor().restarted()
                    elif command in ('level', 'levelOpen') and self.level:
                        try:
                            level_open()
                        except (ToneError, OSError) as failure:
                            status(f'Level: {failure}')
                    elif command == 'levelScan' and leveling:
                        spec = json.loads(argument)
                        signal = spec.get('signal')
                        level_do('scan', spec.get('presets') or [], spec.get('snapshots') or 'all',
                                 str(signal)[:40] if signal else None)
                    elif command == 'levelApply' and leveling:
                        spec = json.loads(argument)
                        # {changes, target: {value, metric}}; a bare {preset: {snapshot: dB}} still works.
                        changes = spec.get('changes', spec) if isinstance(spec, dict) else {}
                        # (not named "target": browse() has a target() of its own that status() calls)
                        leveled_to = spec.get('target') if isinstance(spec.get('target'), dict) else None
                        if leveled_to:
                            leveled_to = {'value': float(leveled_to['value']) if isinstance(leveled_to.get('value'), (int, float)) else None,
                                          'metric': 'peak' if leveled_to.get('metric') == 'peak' else 'lufs'}
                        level_do('apply', {int(k): {int(n): float(v) for n, v in snaps.items()}
                                           for k, snaps in changes.items() if k not in ('changes', 'target')}, leveled_to)
                    elif command == 'levelUndo' and leveling:
                        level_do('undo')
                    elif command == 'levelGuitarRemove' and leveling:
                        level_do('remove_guitar', argument[:40])
                    elif command == 'levelGuitar' and leveling:
                        level_do('measure_guitar', 10.0, argument[:40])
                    elif command == 'levelCancel' and leveling:
                        leveling.cancel()
                    elif command == 'versionRemove' and identity in self.library.entries():
                        if listening is not None and listening.get('id') == identity and listen_job is None:
                            if player is not None:
                                player.stop()
                            listening = None
                        if self.library.remove_version(identity, value):
                            if library:
                                show_card()
                            status('Removed the optimized version. The original capture is kept.')
                    elif command == 'remove':
                        self.library.remove(identity)
                except (OSError, ValueError, KeyError) as error:
                    status(f'Library: {error}')
            if action == 'retry' and worker is None and client_id:
                browse_failed[0] = False
                start_selection()
            if current is None:
                continue
            tone, models, _ = current
            if action == 'source':
                original = tone.get('url') or ''
                location = urlsplit(original)
                if location.scheme != 'https' or location.netloc not in API_HOSTS:
                    original = f'{ORIGIN}/tones/{int(tone["id"])}'
                browser.send('source', url=original)
            elif action.startswith('model:'):
                for index, model in enumerate(models):
                    if action[6:] == str(model['id']):
                        audition(current, index)
                        break
            elif action.startswith('again:'):
                # (the tray's "Play again" on a tone heard earlier this session, its key "<tone>:<profile>": the same
                # file as before when it is still here, prepared_files; Floor run 2026-12-17)
                tone_id, _, model_id = action[6:].partition(':')
                try:
                    again_tone, again_models = (tone, models) if str(tone.get('id')) == tone_id else \
                        self._trace_call('metadata', session, lambda: get_tone(int(tone_id), current[2]))
                    index = next(i for i, m in enumerate(again_models) if str(m.get('id')) == model_id)
                except (ToneError, ValueError, OSError, StopIteration) as error:
                    status(str(error) or 'That tone could not be found again on TONE3000.')
                    continue
                audition((again_tone, again_models, current[2]), index)
        if light_job is not None:
            light_job.cancel()
        if optimize_job is not None:
            optimize_job.cancel()
        if listen_job is not None:
            listen_job.cancel()
        if tools_job is not None:
            tools_job.cancel()
        if player is not None:
            player.stop()
        if leveling is not None:
            leveling.close()      # a scan stops and puts the routing back (never left on USB 7/8)
        return slot
