"""The Floor look file: what the Floor's picture tool (hx-unbound-floor, floor_emmc_art.py write/icons --input FILE) puts
in Focus View and the chain icons, chosen here instead of read from the editor's code. Format 1, agreed on
Suddl3/hx-unbound-floor#10:

  {"format": 1,
   "pictures": {"size": 256, "models_dir": <folder of HX Edit's picture file names, or left out: HX Edit's own>},
   "backgrounds": {"scenes_dir": <folder of <name>.png, 800 x 480>, "assign": {...}, "theme": {...}},
   "nam": {"preset_ids": [380], "slots": {"17": {"picture": <png>, "icon": <png>}}},
   "icons": {"size": 36}}

Paths are absolute; anything left out falls back to what the tool does without the file. nam.slots is keyed by a NAM
block's Model number (1..128): the store Model number on a Floor with a capture store (every NAM block plays from it),
the User IR slot on a Floor without one. Each capture's picture is the one the library shows for it (the user's choice,
else picked from its name); a User IR slot holding a capture the library doesn't keep gets one picked from the slot's
name.

  python floor_store.py --library DIR [--out FILE]     # offline: index the library, then write the file
"""
import argparse
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

import capture_icons

FORMAT = 1
HERE = Path(__file__).resolve().parent
NAM_PRESET_IDS = [380]             # the NAM A2 Lite block's preset id on the Floor firmware
PICTURE_SIZE, ICON_SIZE = 256, 36
ICON_MAX = 44                      # the chain icon is drawn inside the 48 x 48 block frame
FILE_NAME = 'floor-store.json'
MODELS_DIR = HERE / 'helix_model_icons' / 'hxedit'
SCENES_DIR = HERE / 'focus_backgrounds' / 'backgrounds'
REPLACE_TRIES, REPLACE_PAUSE = 5, 0.05   # write(): a replace Windows refuses for a moment is tried again


# The Floor tool's default assignment (hx-unbound-floor helix-floor/floor/auto/assign_default.json, main 8cff2f3): what
# the page starts from. A category the Floor knows: HX Edit's category picture names, lower case.
DEFAULT_ASSIGN = {'default': 'studio', 'category': {
    'amp': 'stage', 'preamp': 'stage', 'distortion': 'studio', 'cab': 'stage', 'impulse response': 'stage',
    'dynamics': 'studio', 'eq': 'studio', 'modulation': 'aurora', 'delay': 'deep_sea', 'reverb': 'cloud_sunset',
    'filter': 'ice_cave', 'pitchsynth': 'space', 'wah': 'studio', 'volumepan': 'studio', 'input': 'foh_desk',
    'output': 'rack', 'sendreturn': 'patch_bay', 'split': 'road_cases', 'merge': 'black', 'looper': 'soft_glow'}}
CATEGORY_LABELS = {'amp': 'Amp', 'preamp': 'Preamp', 'distortion': 'Distortion', 'cab': 'Cab',
                   'impulse response': 'IR', 'dynamics': 'Dynamics', 'eq': 'EQ', 'modulation': 'Modulation',
                   'delay': 'Delay', 'reverb': 'Reverb', 'filter': 'Filter', 'pitchsynth': 'Pitch/Synth', 'wah': 'Wah',
                   'volumepan': 'Volume/Pan', 'input': 'Input', 'output': 'Output', 'sendreturn': 'Send/Return',
                   'split': 'Split', 'merge': 'Merge', 'looper': 'Looper'}
MANIFEST = HERE / 'focus_backgrounds' / 'focus_backgrounds.json'


def scenes(folder=None):
    """[{id, name, group, thumb}]: the backgrounds this editor has (manifest order), each with a small preview
    (focus_backgrounds/thumbs, a data: URI) when there is one. Empty when the editor has no backgrounds."""
    import base64
    folder = Path(folder) if folder else HERE / 'focus_backgrounds'
    try:
        styles = json.loads((folder / 'focus_backgrounds.json').read_text(encoding='utf-8')).get('styles') or []
    except (OSError, ValueError):
        return []
    out = []
    for style in styles:
        ident = Path(str(style.get('background') or '')).stem
        if not re.fullmatch(r'[a-z0-9_]{1,40}', ident) or not (folder / 'backgrounds' / f'{ident}.png').is_file():
            continue
        thumb = folder / 'thumbs' / f'{ident}.jpg'
        out.append({'id': ident, 'name': str(style.get('name') or ident), 'group': str(style.get('group') or ''),
                    'thumb': 'data:image/jpeg;base64,' + base64.b64encode(thumb.read_bytes()).decode('ascii')
                    if thumb.is_file() else ''})
    return out


def assignment(choice, known):
    """The file's backgrounds.assign from the page's choice {default, category: {name: scene}}: only scenes this editor
    has, only the Floor's categories; scenes = the ones used, each once (the Floor stores just those)."""
    choice = choice if isinstance(choice, dict) else {}
    known = set(known)
    default = choice.get('default') if choice.get('default') in known else DEFAULT_ASSIGN['default']
    category = {name: scene for name, scene in (choice.get('category') or {}).items()
                if name in CATEGORY_LABELS and scene in known} if isinstance(choice.get('category'), dict) else {}
    used = list(dict.fromkeys([default, *category.values()]))
    return {'scenes': used, 'default': default, 'category': category, 'preset': {}}


def view(slots, payloads, look=None, saved=None, by_store=False):
    """What the Floor look page shows: the capture slots (with the library capture behind each, if any), the
    backgrounds, the current assignment (the Floor tool's default until one is chosen) and the last save. by_store: the
    slots are store Model numbers (a Floor with a capture store, capture_slots), so the page says "Model N", not
    "User IR N"."""
    look = look if isinstance(look, dict) else {}
    rows = []
    for slot, record in sorted((slots or {}).items()):
        if type(slot) is not int or not 1 <= slot <= 128 or not isinstance(record, dict) or not record.get('contentId'):
            continue
        known = (payloads or {}).get(record['contentId'])
        known = known if isinstance(known, dict) else {}
        rows.append({'slot': slot, 'name': known.get('name') or str(record.get('name') or ''), 'id': known.get('id'),
                     'version': known.get('version'),
                     'icon': known.get('icon') or capture_icons.pick(str(record.get('name') or ''))})
    chosen = look.get('assign') if isinstance(look.get('assign'), dict) else None
    current = chosen or {'default': DEFAULT_ASSIGN['default'], 'category': dict(DEFAULT_ASSIGN['category'])}
    return {'slots': rows, 'by_store': bool(by_store), 'scenes': scenes(), 'assign': {'default': current.get('default'),
                                                         'category': dict(current.get('category') or {})},
            'chosen': chosen is not None, 'categories': [[key, label] for key, label in CATEGORY_LABELS.items()],
            'gear': category_gear(), 'saved': saved,
            'defaults': {'default': DEFAULT_ASSIGN['default'], 'category': dict(DEFAULT_ASSIGN['category'])}}


def category_gear(folder=None):
    """{category or 'default': data: URI}: the one piece of gear the page shows over each kind of block's background
    (focus_backgrounds/category_gear, make_page_pictures.py), so picking a background changes only the background."""
    import base64
    folder = Path(folder) if folder else HERE / 'focus_backgrounds' / 'category_gear'
    out = {}
    for key in ('default', *CATEGORY_LABELS):
        path = folder / f'{key}.png'
        if path.is_file():
            out[key] = 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode('ascii')
    return out


def _folder(value):
    path = Path(value) if isinstance(value, (str, Path)) and str(value) else None
    return path.resolve() if path is not None and path.is_dir() else None


def picture_file(ident, pictures=None, art_dirs=()):
    """The PNG of a picture id: an uploaded one (u_...) from the library's pictures folder, else the first art folder
    that has it (a bigger set, e.g. the 256 px gear art), else the editor's own. None when there is no file."""
    ident = str(ident or '')
    if capture_icons.UPLOADED.fullmatch(ident):
        path = Path(pictures) / f'{ident}.png' if pictures else None
        return path.resolve() if path is not None and path.is_file() else None
    if not re.fullmatch(r'[a-z0-9_]{1,40}', ident):
        return None
    for folder in [*art_dirs, capture_icons.FOLDER]:
        path = Path(folder) / f'{ident}.png'
        if path.is_file():
            return path.resolve()
    return None


def slot_pictures(slots, payloads, pictures=None, art_dirs=()):
    """{slot: {'picture': path, 'icon': path, 'ident': id}} for the capture slots that hold a NAM capture. ident: the
    picture's id when it is one of the capture picture set (capture_icons; not for an uploaded picture of one's own).

    slots: the Floor's User IR slots as the editor remembers them ({slot: {'name', 'contentId'}}; a contentId only for
    a NAM payload), or its store numbers (store_slots). payloads: library.payload_metadata() ({contentId: {'icon', ...}}),
    or store_slots' own: the library's picture for it."""
    out = {}
    known_ids = set(capture_icons.known_icons())
    for slot, record in sorted((slots or {}).items()):
        if type(slot) is not int or not 1 <= slot <= 128 or not isinstance(record, dict) or not record.get('contentId'):
            continue
        known = (payloads or {}).get(record['contentId'])
        ident = known.get('icon') if isinstance(known, dict) else None
        path = picture_file(ident, pictures, art_dirs) if ident else None
        if path is None:
            ident = capture_icons.pick(str(record.get('name') or ''))
            path = picture_file(ident, pictures, art_dirs)
        if path is not None:
            out[slot] = dict({'picture': str(path), 'icon': str(path)}, **({'ident': ident} if ident in known_ids else {}))
    return out


# The store's last whole LIST of this launch (the launcher hands over how to ask: live_store.listing), or None when it
# has not been read. It is not kept between launches: the catalog keeps only the library captures' own records.
_STORE_LIST = {'ask': None}


def set_store_list(ask):
    """ask(): the store's last whole LIST ([StoreEntry]) or None (not read yet); None: none is known."""
    _STORE_LIST['ask'] = ask if callable(ask) else None


def store_list():
    """The store's last whole LIST as the launcher has it, or None (not read yet, or it could not be asked)."""
    try:
        listed = _STORE_LIST['ask']() if _STORE_LIST['ask'] is not None else None
    except Exception:
        return None
    return list(listed) if isinstance(listed, (list, tuple)) else None


UNKNOWN_KEY = 'store:{n}'      # (the payload key of a number no library capture holds: its LIST name picks the picture)


def store_slots(entries, pictures=None, listed=None):
    """On a Floor with a capture store, where every NAM block plays from the store: (slots, payloads) for slot_pictures,
    keyed by store Model number. slots: {number: {'name', 'contentId': the store key}} of every copy the store holds of a
    library capture, every kind (nam_library.floor_models: the records as the store's last LIST left them); payloads:
    {store key: {'icon', 'id', 'name', 'version'}}, the library's picture for that capture, its library id and name, and
    the version a Lite copy is (none for the Full). listed: the store's last whole LIST: a number it shows in a good state
    that no library capture holds is here too, by the LIST's name (its picture picked from the name, as an IR-slot
    capture's: id None)."""
    from nam_library import LITE_VARIANTS, floor_models, store_key
    slots, payloads = {}, {}
    for identity, entry in sorted((entries or {}).items()):
        if not isinstance(entry, dict):
            continue
        for variant, number in sorted(floor_models(entry).items()):
            if type(number) is not int or not 1 <= number <= 128 or number in slots:
                continue
            key = store_key(identity, variant)
            slots[number] = {'name': str(entry.get('name') or ''), 'contentId': key}
            payloads[key] = dict({'icon': capture_icons.icon_for(entry, pictures), 'id': identity,
                                  'name': str(entry.get('name') or '')}, **({} if variant == 'full' else {'version': variant}))
    for identity, entry in sorted((entries or {}).items()):
        # (an amp's versions in the version region: its number shows it too, floor_amps)
        amp = entry.get('floorAmp') if isinstance(entry, dict) else None
        number, versions = (amp.get('num'), amp.get('versions') or {}) if isinstance(amp, dict) else (None, {})
        variant = next((v for v in LITE_VARIANTS if (versions.get(v) or {}).get('state') == 'on-floor'), None)
        if variant is None or type(number) is not int or not 1 <= number <= 128 or number in slots:
            continue
        key = store_key(identity, variant)
        slots[number] = {'name': str(entry.get('name') or ''), 'contentId': key}
        payloads[key] = {'icon': capture_icons.icon_for(entry, pictures), 'id': identity,
                         'name': str(entry.get('name') or ''), 'version': variant}
    for found in listed or ():
        number, name = getattr(found, 'idx', None), str(getattr(found, 'name', '') or '')
        if (type(number) is not int or not 1 <= number <= 128 or number in slots
                or getattr(found, 'state', 'ok') != 'ok'):
            continue                                    # (a library capture wins its number; a damaged one shows none)
        import floor_lite_store
        variant = floor_lite_store.variant_of_entry(getattr(found, 'kind', 1), getattr(found, 'layers', None))
        key = UNKNOWN_KEY.format(n=number)
        slots[number] = {'name': name, 'contentId': key}
        payloads[key] = dict({'icon': capture_icons.pick(name), 'id': None, 'name': name},
                             **({} if variant in (None, 'full') else {'version': variant}))
    return slots, payloads


def has_store(settings):
    """Whether the Floor has a capture store (its identify answer carried a store table: floor_firmware.store_shown, from
    the last Floor that answered). Then every NAM block plays from the store and nam.slots goes by store number."""
    import floor_firmware
    return floor_firmware.store_shown(None, settings if isinstance(settings, dict) else {})


def capture_slots(library, memory, store=False, listed=None):
    """(slots, payloads) for slot_pictures: by store number on a Floor with a store (store_slots, from the library's store
    records and the store's last LIST, store_list), else the User IR slots the Floor memory remembers with the library's
    payload index."""
    if store:
        entries = library.entries() if hasattr(library, 'entries') else {}
        return store_slots(entries, getattr(library, 'pictures', None), store_list() if listed is None else listed)
    slots = {slot: {'name': name, 'contentId': content} for slot, name, content in memory.slots()} if memory else {}
    return slots, library.payload_metadata() if library else {}


def page_view(library, memory, settings=None, saved=None):
    """The Floor look page's view: its capture rows go by the numbers the look keys its pictures by (capture_slots: store
    Model numbers on a Floor with a capture store, has_store; else the User IR slots Floor memory remembers)."""
    settings = settings if isinstance(settings, dict) else {}
    by_store = has_store(settings)
    slots, payloads = capture_slots(library, memory, by_store)
    return view(slots, payloads, settings.get('floorLook'), saved, by_store=by_store)


def capture_set(folder):
    """{id: path} of the whole capture picture set in a folder (every capture_icons id it has): what a send puts on the
    Floor, so a slot's picture is chosen afterwards by a look (floor_look.py look), not by sending it."""
    folder = _folder(folder)
    if folder is None:
        return {}
    return {ident: str((folder / f'{ident}.png').resolve()) for ident in capture_icons.known_icons()
            if (folder / f'{ident}.png').is_file()}


def build(slots, payloads, *, pictures=None, look=None):
    """The file's contents. look: settings.json "floorLook" (all optional): {"gearArt": folder of bigger capture
    pictures, "pictureSize", "iconSize", "modelsDir", "scenesDir", "assign", "theme"}; and from Send to Floor,
    "captureSet": the folder of the whole capture picture set (nam.set: every one goes to the Floor; a slot of the set
    then names its picture by id only)."""
    look = look if isinstance(look, dict) else {}
    art = [folder for folder in [_folder(look.get('gearArt'))] if folder]
    size = look.get('pictureSize', PICTURE_SIZE)
    icon = look.get('iconSize', ICON_SIZE)
    if type(size) is not int or not 16 <= size <= 256:
        raise ValueError(f'Picture size {size!r}: 16..256')
    if type(icon) is not int or not 1 <= icon <= ICON_MAX:
        raise ValueError(f'Icon size {icon!r}: 1..{ICON_MAX}')
    store = {'format': FORMAT, 'pictures': {'size': size}}
    models = _folder(look.get('modelsDir')) or _folder(MODELS_DIR)
    if models:
        store['pictures']['models_dir'] = str(models)
    scenes = _folder(look.get('scenesDir')) or _folder(SCENES_DIR)
    chosen = look.get('assign') if isinstance(look.get('assign'), dict) else None
    known = sorted(path.stem for path in scenes.glob('*.png')) if scenes else []
    if scenes and (chosen or known):
        # The Floor tool needs an assignment with the scenes folder: with none chosen on the page ("Use the
        # defaults"), its own default one, limited to the scenes this folder has.
        store['backgrounds'] = {'scenes_dir': str(scenes), 'assign': chosen or assignment(DEFAULT_ASSIGN, known)}
        if isinstance(look.get('theme'), dict):
            store['backgrounds']['theme'] = look['theme']
    whole = capture_set(look.get('captureSet')) if look.get('captureSet') else {}
    # A slot names a picture of the set by its id alone (the Floor takes the set's own file); a picture of one's own,
    # or any picture when this PC has no set, goes by its files. The Floor tool takes one or the other, never both.
    store['nam'] = {'preset_ids': list(NAM_PRESET_IDS),
                    'slots': {str(slot): {'ident': value['ident']} if value.get('ident') in whole
                              else {'picture': value['picture'], 'icon': value['icon']}
                              for slot, value in slot_pictures(slots, payloads, pictures, art).items()}}
    if whole:
        store['nam']['set'] = whole
    store['icons'] = {'size': icon}
    return store


def write(path, store):
    """Replace the file in one step (a reader never sees half of it). Safe from several threads at once: each write
    has its own temporary file, and a replace that Windows refuses for a moment (another writer's replace, or a
    scanner holding the fresh file) is tried again."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.stem}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp')
    try:
        temporary.write_text(json.dumps(store, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(REPLACE_PAUSE)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return path


def write_for(library, memory, look=None, path=None, by_store=False):
    """Write the file next to the library from a running editor's library (its payload index, or its store records on a
    Floor with a store) and Floor memory."""
    slots, payloads = capture_slots(library, memory, by_store)
    store = build(slots, payloads, pictures=library.pictures, look=look)
    return write(path or Path(library.folder) / FILE_NAME, store), store


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--library', required=True, help="the editor's NAM library folder (catalog.json, floor-memory.json)")
    ap.add_argument('--out', default='')
    ap.add_argument('--gear-art', default='', help='a folder of bigger capture pictures (overrides floorLook.gearArt)')
    ap.add_argument('--converter', default=str(HERE.parent.parent / 'helix-lt-nam' / 'tools' / 'nam2ir.py'),
                    help="helix-lt-nam's tools/nam2ir.py, to match .nam captures to the Floor's slots")
    a = ap.parse_args(argv)
    import tempfile
    from floor_inventory import prime_library
    from floor_memory import FloorMemory
    from nam_catalog import load_settings
    from nam_library import Library
    library = Library(Path(a.library))
    with tempfile.TemporaryDirectory() as workspace:
        indexed = prime_library(library, Path(a.converter), workspace)
    settings = load_settings()
    look = dict(settings.get('floorLook') or {})
    if a.gear_art:
        look['gearArt'] = a.gear_art
    path, store = write_for(library, FloorMemory(library.folder), look, a.out or None,
                            by_store=has_store(settings))
    print(f"{len(store['nam']['slots'])} capture slots with pictures ({indexed['indexed']} library captures indexed, "
          f"{len(indexed['unsupported'])} not): {path}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
