"""What the pages are told of a capture, its versions and the Floor's store, and the saved TONE3000 key: used by the
TONE3000 window (tone_preview.py) and by the standalone editor, which has no such window."""

import os
from pathlib import Path

import floor_capture_store
import floor_firmware

TONE_PUT_VARIANTS = ('original', 'light16', 'light14', 'pedal', 'full')     # TONE3000's Put on Floor on a Lite-store Floor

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
        action, name, fallback = 'Drags', f'the {nam_library.STORE_NAMES[key]} version', 'the A2 Lite version'
    else:
        action, fallback = 'Put on Floor as Lite (IR slot)' if shown else 'Load on Floor', 'the original'
        name = 'the original' if key == 'original' else f'the {nam_library.VERSIONS[key][0]} version'
    uses = 'use' if store else 'uses'                 # (Drags use, Put on Floor ... uses)
    return (f'{action} now {uses} {name} of this capture.' if playable else
            f'{action} will use {name} once the Floor can play it; until then {fallback}.')


def full_loads(floor):
    """The NAM A2 Full's loads as the Floor's 0x4f answer lists them (its block's cost / 100 on path 1, its engine's on
    path 2), for the pages' Original row: {'full_load', 'engine_load'}; {} when this Floor has no Full."""
    if floor is None or not getattr(floor, 'full', False) or not getattr(floor, 'engine', False):
        return {}
    return {'full_load': floor.full_cost / 100, 'engine_load': floor.engine_cost / 100}


def import_summary(stats):
    """The status line after "Import NAM files": what was added, what was there already, what was not a capture."""
    added, same, unread = stats['added'], stats['same'], stats.get('unread') or []
    bad = list(stats['bad'])
    for name in unread:
        bad.remove(name)
    parts = []
    if added:
        parts.append(f'Added {added} capture{"s" * (added != 1)} to your NAM library on this PC. Nothing was put on the Floor.')
    if same:
        parts.append(f'{same} {"were" if same != 1 else "was"} already in the library.')
    if bad:
        names = ', '.join(bad[:3]) + (f' and {len(bad) - 3} more' if len(bad) > 3 else '')
        parts.append(f'{len(bad)} file{"s" * (len(bad) != 1)} could not be added (not a NAM capture): {names}.')
    if unread:
        names = ', '.join(unread[:3]) + (f' and {len(unread) - 3} more' if len(unread) > 3 else '')
        parts.append(f'{len(unread)} file{"s" * (len(unread) != 1)} could not be read (gone, locked, or its path is too long): {names}.')
    if failed := stats.get('failed'):
        parts.append(f'{failed} file{"s were" if failed != 1 else " was"} not added, so keep {"them" if failed != 1 else "it"}: '
                     f'{str(stats.get("why")).rstrip(".")}.')
    if left := stats.get('left'):
        parts.append(f'Stopped: {left} file{"s were" if left != 1 else " was"} not looked at. What was added stays.')
    if stats.get('more'):
        parts.append('There are more .nam files than one import takes: the rest were not looked at. '
                     'Import them, or the folder\'s subfolders, a part at a time.')
    return ' '.join(parts) or 'No NAM files were found to import.'


def capture_icon(name, gear=None):
    """The picture id the Workbench gives a capture of this name (capture_icons.pick); '' when it cannot tell."""
    try:
        import capture_icons
        return capture_icons.pick(name or '', gear or None) or ''
    except (OSError, ValueError, KeyError, IndexError):
        return ''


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
        kept = floor_capture_store._migration_numbers(library, floor, listed) if library is not None else {}
        view.update(listRead=True, nextFree=floor_capture_store.fresh_number(store, taken, kept))
        if floor_firmware.version_store(floor):
            # (one amp, one number: a number holding an amp's versions is taken too; not read yet: no number offered)
            summary = getattr(live_store, 'summary', None)
            if not isinstance(summary, dict):
                view.update(nextFree=None, amps='unread')
                return view
            taken |= set(summary)
            view['nextFree'] = floor_capture_store.fresh_number(store, taken, kept)
        if view['nextFree'] is None and set(kept) - taken:
            view['keptFree'] = True
        if kept and library is not None:
            # (a Lite waiting in IR slot N goes to N when it is free: per capture version, its own number)
            import lite_migration_ui
            view['ownFree'] = lite_migration_ui.own_numbers(library, kept, taken)
    return view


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
