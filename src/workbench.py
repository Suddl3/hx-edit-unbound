"""The Workbench: a modern view of the regular editor, in the same kind of pane as Focus Mode.

A WebView2 pane (FocusView.exe, focus_view.cs) over HX Edit's toolbar, signal flow and edit panel shows workbench.html:
a top bar (preset, save, snapshots, undo, tempo, Editor | Focus, the Unbound menu), both paths of the chain with lane B
between the split and the mixer, the selected block's controls, and a picker for its model or capture. HX Edit's own
screen stays underneath, untouched, so switching the Workbench off is instant.

Everything it reads and writes goes through Focus Mode's own script and checks (focus_view.js, focus_view.FocusView):
the same reading of the preset, the same click on HX Edit's chain to select a block, the same writes. This module only
adds what the page draws with on top of Focus Mode's catalog. Nothing here talks to the device.
"""
import hashlib
import json
import re
import time
from pathlib import Path

import dsp_costs
import focus_view

SETTING = 'workbench'                  # settings.json: the Workbench is on (shown at launch) unless false
# The kinds of NAM capture a model category offers as its own "Captures" tab (the names are focus_view.NAM_KINDS);
# every capture is under "All captures" in any case.
CAPTURE_TABS = {'Amp': ('NAM Amp', 'NAM Amp + cab'), 'Preamp': ('NAM Amp',), 'Cab': ('NAM Cab',),
                'Distortion': ('NAM Pedal',), 'Dynamics': ('NAM Pedal',)}
# The Unbound menu's choices that the launcher's own menu also has (dsp_meter.DspMeter.CHOICES): its tools open on HX
# Edit's own screen (they are panels of it, which the pane would cover), so the Workbench steps aside for them.
TOOLS = ('level', 'look', 'library')


def route_names(resources):
    """HX Edit's own names for where an input takes its signal and an output sends it (HelixControls.json input_type,
    output_type): {"inputs": [...], "outputs": [...]}, by the number the preset keeps."""
    try:
        controls = json.loads((Path(resources) / 'HelixControls.json').read_text(encoding='utf-8', errors='replace'))
    except (OSError, ValueError):
        controls = {}
    names = {}
    # (and the footswitch LED colours, for the Bypass and controllers tab: HelixControls.json footswitchLED)
    for key, kind in (('inputs', 'input_type'), ('outputs', 'output_type'), ('ledColors', 'footswitchLED')):
        found = (controls.get(kind) or {}).get('format') if isinstance(controls.get(kind), dict) else None
        names[key] = [str(name) for name in found] if isinstance(found, list) else []
    return names


def extras(resources):
    """What the Workbench draws with beyond Focus Mode's catalog: each model's DSP cost (HelixModelDefs.bin, the units
    of the Floor's own meter), the input and output names, and which capture kinds each category offers."""
    return {'loads': focus_view.model_loads(resources), **route_names(resources),
            'captureTabs': {name: list(kinds) for name, kinds in CAPTURE_TABS.items()}}


PINS = 'presetPins'                    # settings.json: the pinned presets, "setlist:number" (the Presets view's stars)
SETLISTS, PRESETS = 8, 128             # a Helix Floor's setlists and presets in each


def pinned(settings):
    """The pinned presets kept in settings.json, each "setlist:number"; anything else there is left out."""
    found = settings.get(PINS) if isinstance(settings, dict) else None
    keep = []
    for key in found if isinstance(found, list) else []:
        parts = key.split(':') if isinstance(key, str) else []
        if len(parts) == 2 and all(p.isdigit() for p in parts) and int(parts[0]) < SETLISTS and int(parts[1]) < PRESETS:
            key = f'{int(parts[0])}:{int(parts[1])}'
            if key not in keep:
                keep.append(key)
    return keep


def pins_after(settings, value):
    """The pins once the page's {setlist, number, on} is applied, or None for a request that is not one."""
    if not isinstance(value, dict):
        return None
    setlist, number, on = value.get('setlist'), value.get('number'), value.get('on')
    if any(isinstance(n, bool) or not isinstance(n, int) for n in (setlist, number)) or not isinstance(on, bool):
        return None
    if not (0 <= setlist < SETLISTS and 0 <= number < PRESETS):
        return None
    key, pins = f'{setlist}:{number}', pinned(settings)
    return pins + ([] if key in pins else [key]) if on else [k for k in pins if k != key]


# The Workbench's own Levels page: the library page's Level commands it may send into its session (tone_preview
# browse() checks each one's argument as it does from that page).
LEVEL_COMMANDS = ('levelOpen', 'levelScan', 'levelApply', 'levelUndo', 'levelGuitar', 'levelGuitarRemove', 'levelCancel')
# ... and the NAM library's Floor actions (stage 5 part 2), the library page's own: load / use a capture on the NAM block
# selected in HX Edit, preview one in User IR 128 there (end: put the block back), replace a taken slot.
SESSION_PAGES = ('level', 'library')
VERSION_KEYS = ('original', 'pedal', 'light16', 'light14')   # nam_library.VERSIONS and the original
LIGHT_LAYERS = ('23', '20', '16', '14')                  # the older trainer's choices (library_card.html #layers)
LIGHT_QUALITIES = ('quick', 'standard', 'deep')
CAPTURE_ID = re.compile(r'[0-9a-f]{64}')


def checked_floor(value, entries):
    """The library page's Floor action as the session's action string, or None: load / use / pick a capture of the
    library, end the preview, or replace slot 1..128."""
    if not isinstance(value, dict):
        return None
    do, argument = value.get('do'), value.get('arg')
    if do in ('load', 'use', 'pick'):
        return f'{do}:{argument}' if isinstance(argument, str) and CAPTURE_ID.fullmatch(argument) and argument in entries else None
    if do == 'end':
        return 'end'
    if do == 'floorPut':
        # Put on the Floor for the library's selection: captures of the library, each once, up to REMOVE_MANY_MAX
        ids = value.get('ids')
        if (isinstance(ids, list) and 1 <= len(ids) <= REMOVE_MANY_MAX and len(set(ids)) == len(ids)
                and all(isinstance(item, str) and CAPTURE_ID.fullmatch(item) and item in entries for item in ids)):
            return 'floorPut:' + ','.join(ids)
        return None
    if do == 'replace':
        return f'replace:{argument}' if isinstance(argument, int) and not isinstance(argument, bool) and 1 <= argument <= 128 else None
    # its versions (stage 5 part 3): the library page's own commands, for a capture of the library
    if do in ('listenStop', 'optimizeCancel', 'lightCancel', 'toolsDownload', 'toolsCancel', 'toolsDismiss',
              'toolsRemove'):
        return do
    key, capture = value.get('key'), argument
    if not (isinstance(capture, str) and CAPTURE_ID.fullmatch(capture) and capture in entries):
        return None
    if do in ('versionDefault', 'useVersion', 'listen') and key in VERSION_KEYS:
        return f'{do}:{capture}:{key}'
    if do == 'versionRemove' and key in VERSION_KEYS[1:]:
        return f'{do}:{capture}:{key}'
    if do == 'floorRemove' and key in VERSION_KEYS:     # Remove from Floor: its slot emptied, the PC copy kept
        return f'{do}:{capture}:{key}'
    if do == 'optimize' and key in VERSION_KEYS[1:]:
        return f'optimize:{capture}:{key}'
    if do == 'light' and isinstance(key, str):
        layers, _, quality = key.partition(':')
        if layers in LIGHT_LAYERS and quality in LIGHT_QUALITIES:
            return f'light:{capture}:{layers}:{quality}'
    return None
PREFS = 'workbenchPrefs'               # settings.json: the page's choices that outlive it (the Levels page's)
UNSAVED = 'workbenchUnsaved'           # settings.json: the preset the page last saw unsaved (checked_unsaved)
LEVEL_KEY = re.compile(r'[^:]{0,4}:\d{1,3}:[^\n]{0,40}:\d{1,2}')


def prefs(settings):
    """The Workbench's kept choices, as settings.json has them, anything malformed left out:
    {"levels": {"metric": "lufs"|"peak", "target": "middle"|"custom"|"preset:<n>", "custom": float|None,
     "snapshots": "all"|"4"|"1", "signal": str, "offsets": {"setlist:preset:name:snapshot": {"dB", "when"}}}}"""
    found = settings.get(PREFS) if isinstance(settings, dict) else None
    levels = found.get('levels') if isinstance(found, dict) and isinstance(found.get('levels'), dict) else {}
    kept = {'metric': 'peak' if levels.get('metric') == 'peak' else 'lufs',
            'target': levels['target'] if isinstance(levels.get('target'), str) and re.fullmatch(r'middle|custom|preset:\d{1,3}', levels['target']) else 'middle',
            'custom': float(levels['custom']) if isinstance(levels.get('custom'), (int, float)) and not isinstance(levels.get('custom'), bool)
                      and -60 <= levels['custom'] <= 0 else None,
            'snapshots': levels['snapshots'] if levels.get('snapshots') in ('all', '4', '1') else 'all',
            'signal': levels['signal'][:64] if isinstance(levels.get('signal'), str) else '',
            'offsets': {}}
    offsets = levels.get('offsets') if isinstance(levels.get('offsets'), dict) else {}
    for key, value in list(offsets.items())[:2000]:
        if not isinstance(key, str) or not LEVEL_KEY.fullmatch(key) or not isinstance(value, dict):
            continue
        db = value.get('dB')
        if isinstance(db, (int, float)) and not isinstance(db, bool) and db and -12 <= db <= 12:
            kept['offsets'][key] = {'dB': round(float(db), 1), 'when': str(value.get('when') or '')[:40]}
    return {'levels': kept, 'unsaved': checked_unsaved(settings.get(UNSAVED) if isinstance(settings, dict) else None)}


def prefs_after(settings, value):
    """The kept choices once the page's {"levels": {...}} replaces them, or None for a request that is not one."""
    if not isinstance(value, dict) or not isinstance(value.get('levels'), dict):
        return None
    return prefs({PREFS: {'levels': value['levels']}, UNSAVED: settings.get(UNSAVED) if isinstance(settings, dict) else None})


def checked_unsaved(value):
    """The page's note of the preset it saw unsaved, {"key": "<setlist>:<number>", "word": 8 hex digits}
    (workbench_layout workbenchChainWord), or None (nothing unsaved, or not such a note). After HX Edit restarts its undo
    position starts again at 0, so this note is how a preset left unsaved on the Floor keeps its dot (leftovers 2026-12-04)."""
    if not isinstance(value, dict):
        return None
    key, word = value.get('key'), value.get('word')
    if not isinstance(key, str) or not re.fullmatch(r'\d{1,2}:\d{1,3}', key) or not isinstance(word, str) or not re.fullmatch(r'[0-9a-f]{8}', word):
        return None
    return {'key': key, 'word': word}


# The Workbench's NAM library (stage 5, part 1): the library on this PC, read and changed here, not in a session.
# Nothing here touches the Floor. A file or a folder is chosen in the pane's own dialog ("choose" -> "chosen").
LIBRARY_EDITS = ('gear', 'instrument', 'icon', 'iconDelete', 'remove', 'removeMany', 'openSource', 'storeSend', 'storeRemove')
REMOVE_MANY_MAX = 50                      # removeMany: ids in one message (64 characters each: the panes take 4096 bytes)
CHOOSE = ('nam', 'namFolder', 'picture', 'export')
TONE3000_HOSTS = ('www.tone3000.com', 'tone3000.com')


def store_slots_view(store, listed, source, entries, problem=None, contents=None, kept=()):
    """The Floor view's Full store (the NAM Full block's Model numbers): {state, source, lo, hi, slots}. state: 'none' (the
    Floor has no store this editor writes), 'not-read' (no LIST this launch: nothing is claimed about its numbers) or
    'read'; source: 'live' (read through HX Edit now) or 'start' (this launch's start session). slots: the stored ones,
    [{idx, name, state, id}] (id: the library's capture, by its Floor id; name: the library's, else the Floor's own).
    problem: why the last LIST through HX Edit could not be used ("live list incomplete"), said in the header; what is
    shown is then the last whole LIST, or nothing.
    A store that holds NAM Lite captures too (FloorStore.lite: one list of every kind) adds lite: True, used / free /
    nextFree (the number a capture sent now lands on: the lowest free one that the Lite migration does not still need,
    kept: its pending IR-slot numbers, floor_capture_store.fresh_number; keptFree when every free one is kept) and, per
    slot, kind (1 Full, 2 Lite, 3 Pedal),
    variant and kindName ("Lite 16"); a Lite slot's id is the library's capture by its store id (the record's cid, or
    contents: {store id: (identity, version key)}, Library._lite_contents). A Full is matched among Full files only."""
    import floor_lite_store
    import nam_library
    if store is None:
        return {'state': 'none', 'source': None, 'lo': None, 'hi': None, 'slots': [], 'problem': None}
    view = {'state': 'not-read' if listed is None else 'read', 'source': source if listed is not None else None,
            'lo': store.lo, 'hi': store.hi, 'slots': [], 'problem': str(problem) if problem else None}
    lite = bool(getattr(store, 'lite', False))
    ids, lite_ids = {}, {}
    for identity in entries:
        try:
            ids[nam_library.full_cid(identity, entries[identity])] = identity
        except ValueError:
            pass
    if lite:
        for cid, (identity, _) in (contents or {}).items():
            lite_ids[bytes(cid)] = identity
        for identity, value in entries.items():
            for record in (value.get('floorLite') or {}).values() if isinstance(value, dict) else ():
                if isinstance(record, dict) and isinstance(record.get('cid'), str) and len(record['cid']) == 32:
                    lite_ids[bytes.fromhex(record['cid'])] = identity
    for entry in listed or ():
        if not store.lo <= entry.idx <= store.hi:
            continue
        kind = getattr(entry, 'kind', 1) or 1
        identity = (ids if kind == 1 else lite_ids).get(bytes(entry.cid)) if (kind == 1 or lite) else None
        name = (entries.get(identity) or {}).get('name') if identity else None
        slot = {'idx': entry.idx, 'name': str(name or entry.name or ''), 'state': entry.state, 'id': identity}
        if identity not in entries:
            # (no library row on this PC: its store id, which the page's Remove from Floor sends back, so only the
            # capture it showed at that number comes off: checked_store_remove, floor_store_live.remove_number)
            slot['cid'] = bytes(entry.cid).hex()
            # (and its picture and kind picked from the LIST's name, as an IR-slot capture's: floor_store.store_slots)
            import capture_icons
            slot.update(icon=capture_icons.pick(slot['name']), gear=capture_icons.gear_of(slot['name']) or '')
        if lite:
            layers = getattr(entry, 'layers', None)
            slot.update(kind=kind, variant=floor_lite_store.variant_of_entry(kind, layers),
                        kindName=floor_lite_store.kind_name(kind, layers))
        view['slots'].append(slot)
    view['slots'].sort(key=lambda slot: slot['idx'])
    if lite:
        taken = {slot['idx'] for slot in view['slots']}
        import floor_capture_store
        view.update(lite=True, used=len(taken), free=store.hi - store.lo + 1 - len(taken),
                    nextFree=floor_capture_store.fresh_number(store, taken, kept or {})
                    if listed is not None else None)
        if listed is not None and view['nextFree'] is None and set(kept or ()) - taken:
            view['keptFree'] = True
    return view


def old_lites_in_store(slot_contents, content_ids, listed):
    """The User IR slots holding an old Lite capture (a NAM payload from before this Floor's store held them) whose
    capture the store's last whole LIST shows at the same number: its store id and kind (floor_lite_store.holds). Only
    such a slot may be cleared on a Floor whose store holds its Lite captures; any other one is "not in the store yet".
    slot_contents: {slot: payload content id} (Library.slot_contents); content_ids: {content id: (store id, variant)}
    (Library.content_store_ids); listed: [StoreEntry] or None (not read: none)."""
    import floor_lite_store
    if listed is None:
        return []
    found = []
    for slot, content in (slot_contents or {}).items():
        known = (content_ids or {}).get(content)
        if known is not None and floor_lite_store.holds(listed, slot, known[0], known[1]):
            found.append(slot)
    return sorted(found)


def library_view(library, problem=None, store=None, migration=None, shown=False, amps=None):
    """What the Workbench's NAM library draws: each capture (nam_library.library_row), the pictures uploaded by the
    player (as data: URIs: the pane cannot reach the library's folder), the picture picker's groups and the choices.
    problem: library_problem's, said in place of "No captures yet" (None: the library can be used). store: the Floor's
    capture store as this launch found it, (state, words) from floor_firmware.store_status: "Put on Floor as Full (store slot)" and
    "Remove Full from Floor" are offered when the state is 'ready', the words are the row that says why not; a third
    value, live, says they go at once through HX Edit's own link (floor_store_live) rather than at the close. migration:
    the Lite migration's view (lite_migration_ui.LiteMigration.view), given only on a Floor whose store holds Lite
    captures: the page's "N Lite captures are still in IR slots" and its Review. shown: whether the page shows the store's
    parts at all (floor_firmware.store_shown): False on a Floor without a store, which sees the library as before it.
    amps: "one amp, one number" (floor_amps.amps_view), given only on a Floor whose 0x4f says its store has the version
    region: the page then shows each amp with its number and versions. Without it the view is exactly as before."""
    import capture_icons
    import nam_library
    pictures = getattr(library, 'pictures', None)
    entries = library.entries()
    # (a fifth value: the Lite variants this Floor's store takes, {variant: (state, words[, blocks])}:
    # floor_firmware.lite_store_status and store_blocks; given only when the Floor said its store holds Lite captures. The
    # library then offers one "Put on Floor" per capture, and a capture goes on the block Put on block would choose)
    lite = store[4] if isinstance(store, tuple) and len(store) == 5 and isinstance(store[4], dict) else None
    store = store[:4] if isinstance(store, tuple) and len(store) == 5 else store
    # (a Floor without a store: the catalog's store records are kept, but none is on the Floor: library_row's store_shown)
    rows = [nam_library.library_row(key, value, pictures, lite_store=lite is not None, store_shown=bool(shown))
            for key, value in entries.items()]
    # (the numbers the Lite migration still needs, its pending IR slots, are kept off a fresh capture's number: worked
    # out afresh from this LIST, as the card and the send do: lite_migration_ui.migration_slots)
    kept = {}
    if lite is not None and isinstance(store, tuple) and len(store) == 4 and store[3][1] is not None:
        import lite_migration_ui
        kept = lite_migration_ui.migration_slots(
            library, lambda variant: (lite.get(variant) or (None,))[0] == 'ready', store[3][1])
    slots_view = (store_slots_view(*store[3][:3], entries, *store[3][3:4],
                                   **({'contents': getattr(library, '_lite_contents', dict)(), 'kept': kept}
                                      if lite is not None else {}))
                  if isinstance(store, tuple) and len(store) == 4 else None)
    if slots_view is not None and kept:
        # (a Lite waiting in IR slot N goes to N when it is free: per capture version, its own number, as on the card)
        slots_view['ownFree'] = lite_migration_ui.own_numbers(
            library, kept, {getattr(entry, 'idx', None) for entry in store[3][1]})
    if slots_view is not None and slots_view.get('lite'):
        # (the old IR-slot Lites whose capture the last LIST shows at the same number: only these may be cleared)
        try:
            slot_contents, content_ids = library.slot_contents(), library.content_store_ids()
            slots_view['oldInStore'] = old_lites_in_store(slot_contents, content_ids, store[3][1])
            # (and those whose version this build does not offer: its store cannot hold it, so the slot keeps the only
            # copy on the Floor; the Clear says so rather than "not in the store yet")
            slots_view['oldNotOffered'] = sorted(
                slot for slot, content in slot_contents.items()
                if (content_ids.get(content) or (None, None))[1] in (lite or {})
                and lite[content_ids[content][1]][0] != 'ready')
        except Exception:
            slots_view['oldInStore'], slots_view['oldNotOffered'] = [], []
    if isinstance(amps, dict):
        amps = amps_with_store(amps, slots_view, kept, entries)
        # (one amp, one number: where an amp is, said as its number on every row's "On the Floor")
        for row in rows:
            amp = (amps.get('rows') or {}).get(row.get('id')) or {}
            number = amp.get('num')
            # (floorNumbers: {version: number} of what is on the Floor, read before floorModels, a v0.10.0 copy to be sent again
            # with it; a number alone, as a send that waits has, is not on the Floor yet)
            there = [v for v, held in (amp.get('versions') or {}).items() if held.get('state') in ('floor', 'old', 'damaged', 'damagedx')]
            row['floorNumbers'] = {**(row.get('floorModels') or {}), **({v: number for v in there} if number else {})}
            row['onFloor'] = bool(row.get('irSlots')) or bool(row['floorNumbers'])
            held = ', '.join(str(n) for n in sorted(set(row['floorNumbers'].values())))
            row['floorWhere'] = (f'Number {held}' if held else f'Goes to number {number}'
                                 if number and (amp.get('todo') or {}).get('send') else 'Not on the Floor yet')
    uploaded = nam_library.uploaded_pictures(pictures) if pictures else []
    return {'rows': rows, 'problem': problem if isinstance(problem, dict) else None,
            'pictures': {ident: nam_library.uploaded_data_uri(Path(pictures) / f'{ident}.png') for ident in uploaded},
            'groups': ([{'label': 'Your pictures', 'ids': uploaded[::-1], 'uploaded': True}] if uploaded else [])
                      + capture_icons.picker_groups(),
            'gears': dict(nam_library.GEARS), 'instruments': dict(nam_library.INSTRUMENTS),
            'floorStore': ({'state': store[0], 'words': store[1], 'shown': bool(shown),
                            **({'live': bool(store[2])} if len(store) >= 3 else {}),
                            **({'lite': True, 'variants': {v: {'state': w[0], 'words': w[1],
                                                                **({'blocks': list(w[2])} if len(w) > 2 else {})}
                                                            for v, w in lite.items()}}
                               if lite is not None else {})}
                           if isinstance(store, tuple) and len(store) in (2, 3, 4)
                           else {'state': 'unknown', 'words': '', 'shown': bool(shown)}),
            # (a fourth value: the store and its last LIST, (FloorStore, [StoreEntry] or None, source), for the Floor view)
            'storeSlots': slots_view, **({'liteMigration': migration} if isinstance(migration, dict) else {}),
            **({'amps': amps} if isinstance(amps, dict) else {})}


# What the Workbench says when the library on this PC cannot be used (2026-11-27: Nick saw "0 captures" and "Not in the
# NAM library" and thought his captures were lost; the library was in another folder, and an editor started from inside
# another app refused every file). Plain words: the player is not told about catalogs or paths, only what happened and
# what to do. The details go to trace.log (the launcher's "startup" line).
LIBRARY_AFTER = 'Close the editor and start it again from its usual shortcut. If this message stays, the details are in trace.log.'
LIBRARY_KEPT = 'their files are still in the library folder, and the ones on the Floor still play there.'


def library_problem(library, primed=None, remembered=0):
    """Why the NAM library on this PC cannot be used, as {kind, text, folder}; None when it can (an empty library is
    fine when nothing says it had captures). kind: 'unreadable' (its catalog), 'unopened' (the index this launch opened
    none of its captures: floor_inventory.prime_library's result, primed), 'empty' (nothing in it while floor-memory.json
    names captures from it on the Floor's slots: remembered, how many). No capture names."""
    folder = str(getattr(library, 'folder', ''))
    reason = library.catalog_problem()
    if isinstance(reason, str):
        return {'kind': 'unreadable', 'folder': folder,
                'text': f'Your NAM library could not be read ({reason}). Your captures are not lost: {LIBRARY_KEPT} {LIBRARY_AFTER}'}
    entries = library.entries()
    if not isinstance(entries, dict):
        return None
    failed = primed.get('unsupported') if isinstance(primed, dict) else None
    failed = [item for item in failed or () if isinstance(item, dict)]
    if entries and failed and primed.get('indexed') == 0 and set(entries) <= {item.get('id') for item in failed}:
        # (every capture the library has now was refused: one added since that works clears it)
        first = str(failed[0].get('reason') or 'unknown reason')[:120]
        count = len(entries)
        opened = 'its one capture could not be opened' if count == 1 else f'none of its {count} captures could be opened'
        text = f'Your NAM library could not be read ({opened}: {first}). Your captures are not lost: {LIBRARY_KEPT} {LIBRARY_AFTER}'
        return {'kind': 'unopened', 'folder': folder, 'text': text}
    if not entries and isinstance(remembered, int) and remembered > 0:
        return {'kind': 'empty', 'folder': folder,
                'text': (f"Your NAM library could not be found (the library folder is empty, but this PC remembers {remembered} "
                         f"capture{'' if remembered == 1 else 's'} from it on the Floor). Your captures are not lost: the ones "
                         f'on the Floor still play there. {LIBRARY_AFTER}')}
    return None


def firmware_notice(firmware, asked=True):
    """One line for the Workbench when the Floor did not say which firmware it runs this launch (no answer to command
    0x4f: typical in the first minute after it is switched on), so the editor uses its last answer, a profile set by
    hand or the basic firmware (floor_firmware.detect); None when it answered, or when asking is turned off (asked)."""
    import floor_firmware
    what = {'remembered': "the Floor's last known firmware settings", 'configured': 'the firmware settings set by hand',
            'assumed': 'basic firmware settings'}.get(floor_firmware.origin(firmware))
    if not asked or what is None:
        return None
    # As the Floor's meter shows it: a DSP is 7,500 cost units, so a block's share is cost / 75 (3600 -> 48%)
    blocks = (f'NAM blocks at {floor_firmware.share(firmware.nam_load)}% of a DSP, '
              + (f'NAM Pedal at {floor_firmware.share(firmware.pedal_load)}%' if firmware.pedal else 'no NAM Pedal'))
    return (f'The Floor did not answer when the editor started, so it is using {what} ({blocks}). '
            'If the Floor was just switched on, close the editor and start it again in a minute.')


def checked_library(value, entries):
    """The page's library edit as (do, capture id, value), or None: a known edit, of a capture in the library."""
    import nam_library
    if not isinstance(value, dict) or value.get('do') not in LIBRARY_EDITS:
        return None
    do, identity, choice = value['do'], value.get('id'), value.get('value')
    if do == 'iconDelete':
        return (do, None, choice) if isinstance(choice, str) and nam_library.UPLOADED.fullmatch(choice) else None
    if do == 'removeMany':
        # (the multi-select Delete, in messages of up to REMOVE_MANY_MAX: captures in the library, each once)
        if (not isinstance(choice, list) or not 1 <= len(choice) <= REMOVE_MANY_MAX
                or not all(isinstance(one, str) and one in entries for one in choice) or len(set(choice)) != len(choice)):
            return None
        return do, None, tuple(choice)
    if not isinstance(identity, str) or identity not in entries:
        return None
    if do == 'gear':
        return (do, identity, choice) if choice in nam_library.GEARS else None
    if do == 'instrument':
        return (do, identity, choice or '') if choice in ('', None, *nam_library.INSTRUMENTS) else None
    if do == 'icon':
        return (do, identity, choice or '') if choice in ('', None) or (isinstance(choice, str) and len(choice) <= 40) else None
    if do == 'openSource':
        source = str((entries[identity] or {}).get('source') or '')
        from urllib.parse import urlsplit
        where = urlsplit(source)
        return (do, identity, source) if where.scheme == 'https' and where.netloc in TONE3000_HOSTS else None
    if do in ('storeSend', 'storeRemove'):
        # the variant to send or remove: the Full (no value, as always) or a Lite variant (a Floor whose store holds them)
        if choice in (None, '', 'full'):
            return do, identity, None
        return (do, identity, choice) if choice in nam_library.LITE_VARIANTS else None
    return do, identity, None


def amps_with_store(amps, slots_view, kept, entries):
    """One amp, one number: the amps view and the Floor slots tab agree on what is taken. The next free number skips the
    numbers the Lite migration still needs (kept, as the v0.10.0 view's nextFree does); a number that holds an amp's
    versions only (no file n) is listed in the Floor slots tab as taken (versions: True), and the tab's used / free /
    nextFree count it."""
    amps = dict(amps)
    numbers = {int(n) for n in (amps.get('numbers') or {})}
    keep = set(kept or ())
    amps['nextFree'] = next((n for n in range(amps.get('lo') or 1, (amps.get('hi') or 128) + 1)
                             if n not in numbers and n not in keep), None)
    if isinstance(slots_view, dict) and slots_view.get('state') == 'read' and slots_view.get('lite'):
        there = {slot['idx'] for slot in slots_view['slots']}
        for n in sorted(numbers - there):
            spot = amps['numbers'][str(n)]
            slots_view['slots'].append({'idx': n, 'name': str((entries.get(spot.get('id')) or {}).get('name') or spot.get('name')
                                                            or ('Damaged versions' if spot.get('what') == 'damaged'
                                                                else 'An amp this library does not know')),
                                        'state': 'damaged' if spot.get('what') == 'damaged' else 'ok',
                                        'id': spot.get('id') if spot.get('id') in entries else None,
                                        'kind': 0, 'variant': None, 'kindName': 'Amp versions', 'versions': True,
                                        # (no library row: its amp id, which Remove from Floor sends back as a store id)
                                        **({'cid': spot['amp']} if spot.get('amp') and spot.get('id') not in entries else {})})
        slots_view['slots'].sort(key=lambda slot: slot['idx'])
        taken = there | numbers
        span = (slots_view.get('hi') or 128) - (slots_view.get('lo') or 1) + 1
        slots_view.update(used=len(taken), free=span - len(taken), nextFree=amps['nextFree'])
        slots_view.pop('keptFree', None)
    return amps


AMP_EDITS = ('ampSend', 'ampOff', 'ampMove', 'ampUsers', 'ampCancel')


def checked_amp(value, entries):
    """The amp page's own message ({do: ampSend | ampOff | ampMove | ampCancel, id, value} or {do: ampUsers, value:
    {num}}), checked: (do, identity or None, request), or None. ampSend: {num 1..128, variants: a list of versions, each
    once, replace: bool}; ampMove: {num, replace}; ampUsers: {num} (who plays that number, for the send dialog)."""
    import floor_store_contract
    if not isinstance(value, dict) or value.get('do') not in AMP_EDITS:
        return None
    do, identity, request = value['do'], value.get('id'), value.get('value')
    request = request if isinstance(request, dict) else {}
    number = request.get('num')
    good_number = isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= 128
    if do == 'ampUsers':
        return (do, None, {'num': number}) if good_number else None
    if not isinstance(identity, str) or identity not in entries:
        return None
    if do in ('ampOff', 'ampCancel'):
        return do, identity, {}
    replace = request.get('replace', False)
    if not good_number or not isinstance(replace, bool):
        return None
    if do == 'ampMove':
        return do, identity, {'num': number, 'replace': replace}
    variants = request.get('variants')
    if (not isinstance(variants, list) or not 1 <= len(variants) <= 5 or len(set(variants)) != len(variants)
            or not all(v in floor_store_contract.VERSION_ORDER for v in variants)):
        if not (replace and variants == []):
            return None
    return do, identity, {'num': number, 'variants': list(variants), 'replace': replace}


def checked_store_remove(value):
    """The Floor view's Remove from Floor for a store number with no library row on this PC ({do: storeRemoveNumber,
    value: {idx, cid}}: the number and the store id the page showed there), checked: (number, store id as 16 bytes), or
    None. For a number that holds an amp's versions only, cid is the amp id (4 bytes). Which capture that is, and that it
    has no library row, is checked again against the Floor's own list when it runs (floor_store_live.remove_number)."""
    if not isinstance(value, dict) or value.get('do') != 'storeRemoveNumber' or not isinstance(value.get('value'), dict):
        return None
    idx, cid = value['value'].get('idx'), value['value'].get('cid')
    if isinstance(idx, bool) or not isinstance(idx, int) or not 1 <= idx <= 128:
        return None
    if not isinstance(cid, str) or not re.fullmatch('[0-9a-f]{32}|[0-9a-f]{8}', cid):
        return None
    return idx, bytes.fromhex(cid)


SETTINGS_CHOICES = ('settingsSave', 'settingsOpen')       # the Floor settings page's Back up and Restore


def checked_settings_chosen(value):
    """The settings file the pane's own dialog chose ({kind, paths}), checked: (kind, Path), or None. settingsSave: a
    .json path in a folder that is there; settingsOpen: a .json file."""
    if not isinstance(value, dict) or value.get('kind') not in SETTINGS_CHOICES:
        return None
    paths = value.get('paths')
    if not isinstance(paths, list) or len(paths) != 1 or not isinstance(paths[0], str):
        return None
    path = Path(paths[0])
    if path.suffix.lower() != '.json' or not path.is_absolute():
        return None
    if not (path.parent.is_dir() if value['kind'] == 'settingsSave' else path.is_file()):
        return None
    return value['kind'], path


def checked_chosen(value, entries, temp_folder):
    """What the pane's own dialog chose ({kind, id, paths}), checked: (kind, capture id or None, [Path]), or None.
    nam: .nam files (as many as were picked, and those that cannot be reached too: import_files says so); namFolder: one folder; picture: the PNG the pane made in the temp folder; export: one folder."""
    if not isinstance(value, dict) or value.get('kind') not in CHOOSE:
        return None
    kind, identity, paths = value['kind'], value.get('id'), value.get('paths')
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths) or len(paths) > 500 and kind != 'nam':
        return None
    paths = [Path(p) for p in paths]
    if kind in ('picture', 'export') and (not isinstance(identity, str) or identity not in entries):
        return None
    if kind == 'nam':
        paths = [p for p in paths if p.suffix.lower() == '.nam' and not p.is_dir()]
    elif kind in ('namFolder', 'export'):
        paths = [p for p in paths[:1] if p.is_dir()]
    elif kind == 'picture':
        folder = Path(temp_folder).resolve()
        paths = [p for p in paths[:1] if p.is_file() and p.resolve().parent == folder and p.name.startswith('workbench-picture-')
                 and p.suffix.lower() == '.png']
    return (kind, identity if kind in ('picture', 'export') else None, paths) if paths else None


def in_library(library, data):
    """Whether these bytes of a .nam file are in the library: as a capture of their own or as a kept WAV's original."""
    identity, entries = hashlib.sha256(data).hexdigest(), library.entries()
    return identity in entries or any(isinstance(entry, dict) and entry.get('original') == identity for entry in entries.values())


def import_files(library, paths, limit=2000, step=None):
    """Add the .nam files (a folder: every .nam in it and its subfolders) to the library, as the library window's
    Import does: nothing is converted, nothing goes on the Floor. {added, same, bad, more, unread, failed, why, left}.
    bad: the names of the files that are no captures, or could not be read (these in unread too). failed: how many were
    not added as the library itself could not take them, why: that error; it ends there, the next ones would fare alike.
    step(done, of), if given, is called before each file: True stops, and left is how many were not looked at.
    At most limit files: a folder's files are taken as the walk finds them and the walk stops there, so a huge folder
    (a drive, a synced cloud folder) does not hold the worker until all of it is walked; more: there were more files.
    A file larger than a capture can be (nam_library.MAX_NAM_FILE) is not read. (Review of PR #7.)"""
    from itertools import islice
    import nam_library
    stats = {'added': 0, 'same': 0, 'bad': [], 'more': False, 'unread': [], 'failed': 0, 'why': None, 'left': 0}
    files = []
    for path in paths:
        if len(files) > limit:
            break
        files += sorted(islice(path.rglob('*.nam'), limit + 1 - len(files))) if path.is_dir() else [path]
    stats['more'] = len(files) > limit
    files = files[:limit]
    for done, path in enumerate(files):
        if step is not None and step(done, len(files)):
            stats['left'] = len(files) - done
            break
        try:
            if path.stat().st_size > nam_library.MAX_NAM_FILE:
                raise ValueError('larger than a NAM capture')
            data = path.read_bytes()
            nam_library.check_nam(data)
        except (OSError, ValueError, RecursionError) as error:      # (RecursionError: JSON of thousands of nested brackets)
            stats['bad'].append(path.name)
            if isinstance(error, OSError):
                stats['unread'].append(path.name)
            continue
        try:
            new = library.add_data(data, path.name, source='file', notify=False)[1]
        except (OSError, ValueError) as error:
            if not in_library(library, data):       # (else it is a kept WAV's original, add_data)
                stats.update(failed=len(files) - done, why=error)
                break
            new = False
        stats['added' if new else 'same'] += 1
    library.changed()
    return stats


def usage_view(presets):
    """The presets this editor has seen use each IR slot (floor_memory presets(): only presets opened here), for the
    Floor slots view: [{setlist, preset, name, slots}] with the slots known; the others (not read) are left out."""
    rows = []
    for entry in presets if isinstance(presets, list) else []:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 4 and isinstance(entry[3], list)):
            continue
        setlist, preset, name, slots = entry
        if all(isinstance(n, int) and not isinstance(n, bool) for n in (setlist, preset)) and isinstance(name, str):
            rows.append({'setlist': setlist, 'preset': preset, 'name': name[:48],
                         'slots': [s for s in slots if isinstance(s, int) and not isinstance(s, bool) and 1 <= s <= 128]})
    return rows


def previews_view(previews, leftover=None):
    """The previews this editor put in User IR 128 (floor_memory previews(): {slot name: day}), for the page:
    [{name, when, onBlock}]. onBlock: the one floor_memory's leftover record says a block still plays (HX Edit closed
    during that preview; the next launch puts the block back): clearing it first would leave that block silent."""
    playing = leftover.get('name') if isinstance(leftover, dict) else None
    return [{'name': name, 'when': when, 'onBlock': name == playing} for name, when in (previews or {}).items()
            if isinstance(name, str) and name and isinstance(when, str)][-64:]


LAYOUT = 'workbenchLayout'             # settings.json: the Workbench's layout (Batch 4), kept from one launch to the next
# The layouts of the Workbench's own page (workbench_layout.js WORKBENCH_LAYOUTS; the page shows one only once it is
# built there). Classic, HX Edit's own screen, is not one of them: it is the Workbench switched off ("workbench": false),
# so coming back from it finds the layout chosen before.
LAYOUTS = ('workbench', 'classicplus', 'stage')


# (Floor look's "On your Floor" strip: the same checks for either pane, focus_view's)
checked_floor_ask, floor_view = focus_view.checked_floor_ask, focus_view.floor_view


def layout_of(settings):
    """The layout kept in settings.json, or "workbench" (the default) for anything else."""
    found = settings.get(LAYOUT) if isinstance(settings, dict) else None
    return found if isinstance(found, str) and found in LAYOUTS else 'workbench'


def checked_layout(value):
    """A layout the page's chooser asked for, or None for anything that is not one."""
    return value if isinstance(value, str) and value in LAYOUTS else None


DRAWER_WIDTH = 'workbenchDrawerWidth'  # settings.json: the Captures drawer's width in px, dragged by its right edge
DRAWER_WIDTHS = (300, 640)             # (its least and most: workbench_layout.js WORKBENCH_DRAWER, which also holds it to 45% of the window)
DRAWER_WIDTH_DEFAULT = 328


def drawer_width_of(settings):
    """The drawer width kept in settings.json, held to its range, or the default for anything else."""
    found = settings.get(DRAWER_WIDTH) if isinstance(settings, dict) else None
    return checked_drawer_width(found) or DRAWER_WIDTH_DEFAULT


def checked_drawer_width(value):
    """A width the page asked to keep, in px and held to its range, or None for anything that is not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value in (float('inf'), float('-inf')):
        return None
    return int(min(max(round(value), DRAWER_WIDTHS[0]), DRAWER_WIDTHS[1]))


SCENE_PIN = 'workbenchScenePin'       # settings.json: Rig on stage's scene pin (Reveal B11): one scene for the preset


def scene_pin_of(settings):
    """Whether Rig on stage keeps one scene for the preset (the default) rather than the picked block's."""
    found = settings.get(SCENE_PIN) if isinstance(settings, dict) else None
    return found if isinstance(found, bool) else True


def checked_scene_pin(value):
    """The pin's state the page asked for, or None for anything that is not one."""
    return value if isinstance(value, bool) else None


def setting_on(settings):
    """Whether the Workbench is shown at launch: yes on a first launch (no settings, or no "workbench" in them: Nick,
    2026-11-25, a new player starts in the Workbench) and once switched on; no only when Classic was chosen
    (settings.json "workbench": false)."""
    return not (isinstance(settings, dict) and settings.get(SETTING) is False)


def declared(resources):
    """{NAM model: load} the firmware a prepared copy was built for declares (floor_firmware.recorded: what every NAM
    A2 Lite and NAM Pedal block counts on the Floor's meter); {} when its record cannot be read."""
    import floor_firmware
    try:
        return dsp_costs.declared_of(floor_firmware.recorded(resources))
    except (OSError, ValueError, KeyError, TypeError):
        return {}


class WorkbenchView(focus_view.FocusView):
    """The Workbench's pane: Focus Mode's driver with workbench.html. on: shown (the launcher hides it while Focus Mode
    is shown, so the two panes never fight over the top place)."""
    PAGE_NAME = 'workbench.html'
    PROFILE = 'Workbench WebView'

    def __init__(self, resources, *, costs_file=dsp_costs.FILE, clock=time.monotonic, firmware=None, **options):
        # (firmware: the Floor's own answer this launch, dsp_costs.firmware_of; costs measured on another are dropped)
        self.options = {}
        self.pins = []
        self.usage = []                # usage_view: the presets seen using each slot (Batch 3, Floor slots)
        self.previews = []             # previews_view: the previews of ours in User IR 128
        self.prefs = prefs({})
        self.library = None
        # (what every NAM block costs: the firmware this copy's catalog was built for, res/floor-firmware.json, which
        # the launcher prepares for the detected one: floor_firmware.detect)
        self.costs = dsp_costs.DspCosts(costs_file, firmware, declared(resources))
        self.clock = clock
        self._seen = None
        super().__init__(resources, **options)
        if self.costs.dropped:
            self.trace({'type': 'workbench', 'event': 'dsp-costs-dropped', 'firmware': firmware})

    def catalog(self):
        if self._catalog is None:
            self._catalog = {**focus_view.catalog(self.resources, self.settings, self.shown, self.names), **extras(self.resources)}
        return self._catalog

    def show_options(self, options):
        """The Unbound menu's state for the page ({"level": the Level tool is in this build, ...})."""
        self.queue.put(('options', dict(options) if isinstance(options, dict) else {}))

    @staticmethod
    def checked_menu(value):
        """A choice from the page's Unbound menu, or None: "classic" (HX Edit's own screen), "focus" (Focus Mode), or a
        tool of the launcher's own menu, "checkSlots" (Check Floor slots: every slot read back, R8) or "realNames" (the
        Real gear names choice)."""
        return value if value in ('classic', 'focus', 'checkSlots', 'realNames', *TOOLS) else None

    def show_pins(self, pins):
        """The pinned presets ("setlist:number") for the page."""
        self.queue.put(('pins', [str(k) for k in pins] if isinstance(pins, list) else []))

    def show_library(self, view):
        """The NAM library (library_view) for the page."""
        self.queue.put(('library', view if isinstance(view, dict) else {}))

    def show_prefs(self, kept):
        """The Workbench's kept choices (prefs) for the page."""
        self.queue.put(('prefs', kept if isinstance(kept, dict) else prefs({})))

    def show_usage(self, rows):
        """Which presets this editor has seen use each slot (usage_view), for the Floor slots view."""
        self.queue.put(('usage', rows if isinstance(rows, list) else []))

    def show_previews(self, rows):
        """The previews this editor put in User IR 128 (previews_view), for the Floor slots view's slot 128."""
        self.queue.put(('previews', rows if isinstance(rows, list) else []))

    def checked_clear(self, value):
        """The Floor slots view's Clear ({slots: [...]}), asked of the player there, as the command for focus_view.js,
        or None: only slots the page was shown in use (a capture, a plain IR, or what User IR 128 holds), none of them
        one the loaded preset's blocks use (HX Edit's own Clear refuses those too; focus_view.js checks again). A capture the
        library does not list (otherCaptures) is in use too. On a Floor whose store holds its Lite captures, a capture in an
        IR slot (an old Lite) is cleared only when the store's last LIST shows it at that number (oldInStore)."""
        state = self.state if isinstance(self.state, dict) else {}
        slots = value.get('slots') if isinstance(value, dict) else None
        if not isinstance(slots, list) or not 1 <= len(slots) <= 128 or len(set(map(repr, slots))) != len(slots):
            return None
        if any(isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 128 for s in slots):
            return None
        used = {c.get('slot') for key in ('captures', 'irs', 'otherCaptures') for c in state.get(key) or [] if isinstance(c, dict)}
        if state.get('slot128'):
            used.add(128)
        here = {b.get('slot') for b in state.get('blocks') or [] if isinstance(b, dict) and isinstance(b.get('slot'), int)
                # (a Floor whose store holds its Lite captures: a NAM block's Model is a store number, not an IR slot)
                and not (focus_view.STORE_CAPTURES['lite'] and b.get('model') in focus_view.NAM_ENGINES)}
        if not set(slots) <= used or set(slots) & here:
            return None
        if focus_view.STORE_CAPTURES['lite']:
            # (there a capture in an IR slot is an old Lite capture, which no block plays now: it may be its only copy on
            # the Floor. Cleared only when the store's last LIST shows the same capture, id and kind, at that number:
            # library_view's oldInStore, from this PC's library and the migration's mapping)
            old = {c.get('slot') for key in ('captures', 'otherCaptures', 'versionCaptures') for c in state.get(key) or []
                   if isinstance(c, dict)}
            view = getattr(self, 'library', None) if isinstance(getattr(self, 'library', None), dict) else {}
            safe = set((view.get('storeSlots') or {}).get('oldInStore') or ())
            if (set(slots) & old) - safe:
                return None
        return {'action': 'clear', 'slots': sorted(slots)}

    def show_session(self, kind, data):
        """What the Workbench's own session shows (TonePreview.WorkbenchSession): "status" with the Level view, or
        "closed" when the session has ended. Only what JSON carries."""
        try:
            data = json.loads(json.dumps(data if isinstance(data, dict) else {}, default=str))
        except (TypeError, ValueError):
            data = {}
        self.queue.put(('session', {'kind': str(kind), 'data': data}))

    def tool_closed(self):
        """The tool's window over the page closed by itself (its own Close, Esc): the page closes its frame."""
        self.queue.put(('toolClosed', None))

    def _handle(self, kind, value):
        if kind == 'toolClosed':
            if self.page_ready:
                self._write('P', {'type': 'toolClosed'})
            return
        if kind == 'prefs':
            self.prefs = value
            if self.page_ready:
                self._write('P', {'type': 'prefs', 'prefs': value})
            return
        if kind == 'library':
            self.library = value
            if self.page_ready:
                self._write('P', {'type': 'library', 'library': value})
            return
        if kind == 'session':
            if self.page_ready:
                self._write('P', {'type': 'session', **value})
            return
        if kind == 'pins':
            self.pins = value
            if self.page_ready:
                self._write('P', {'type': 'pins', 'pins': value})
            return
        if kind in ('usage', 'previews'):
            setattr(self, kind, value)
            if self.page_ready:
                self._write('P', {'type': kind, kind: value})
            return
        if kind == 'deviceLost':
            self.costs.lost(self.clock())
            self.trace({'type': 'workbench', 'event': 'dsp-device-lost'})
            return
        if kind == 'options':
            self.options = value
            if self.page_ready:
                self._write('P', {'type': 'options', 'options': value})
            return
        super()._handle(kind, value)
        if kind == 'pane' and isinstance(value, dict) and value.get('type') == 'ready':
            self._write('P', {'type': 'options', 'options': self.options})
            self._write('P', {'type': 'pins', 'pins': self.pins})
            self._write('P', {'type': 'prefs', 'prefs': self.prefs})
            self._write('P', {'type': 'usage', 'usage': self.usage})
            self._write('P', {'type': 'previews', 'previews': self.previews})
            if self.library is not None:
                self._write('P', {'type': 'library', 'library': self.library})
            self._show_costs()
        if kind in ('state', 'dsp'):
            # (the meter's figures and each path's block count, as the measuring sees them, for the trace)
            seen = [[dsp_costs._used(self.dsp, k), sum(dsp_costs._models(self.state, k).values())] for k in (0, 1)]
            if seen != self._seen:
                self._seen = seen
                self.trace({'type': 'workbench', 'event': 'dsp-seen', 'paths': seen})
            self._idle()

    def receive(self, value):
        # (every script message reaches the pane: one saying the Floor is not answering stops the measuring, on the
        # pane's own thread; dsp_costs.device_lost. Live check 2026-11-24 17:53.)
        if dsp_costs.device_lost(value):
            self.queue.put(('deviceLost', None))
        return super().receive(value)

    def _idle(self):
        # Each block's real DSP cost, from the path's meter as blocks come and go (dsp_costs).
        found = self.costs.observe(self.state, self.dsp, self.clock())
        for model, cost in found:
            self.trace({'type': 'workbench', 'event': 'dsp-cost', 'model': model, 'cost': cost})
        for model, cost in self.costs.held:
            self.trace({'type': 'workbench', 'event': 'dsp-cost-held', 'model': model, 'cost': cost, 'kept': self.costs.costs.get(model)})
        if found:
            self._show_costs()

    def _show_costs(self):
        # to the page, and to focus_view.js (the launcher posts them: its room checks then use them too)
        if self.page_ready:
            self._write('P', {'type': 'dspCosts', 'costs': self.costs.costs})
        self._act('costs', dict(self.costs.costs))
