"""Focus Mode: the selected block shown large in its scene, with its own controls.

A WebView2 pane (focus_view.cs, compiled to FocusView.exe) sits over HX Edit's signal flow and edit panel
and shows focus_view.html. This module builds what the page needs to draw any block, from HX Edit's own
files in the prepared copy's res folder, and drives the pane:

- HelixModelDefs.bin: every model's parameters (name, range, default, display type);
- HelixControls.json: how each display type is shown (format, units, the names of a switch's positions);
- HX_ModelCatalog.bin: the models' names, pictures, categories (with HX Edit's category colours) and the
  order of their parameters, which is also the order of the Floor's parameter pages;
- floor_store: the scene of each category, the same assignment the Floor look page sends to the Floor;
- settings.json "presetLooks": what a preset changes in that (its own background, a block's background or picture).

The live values come from focus_view.js (it reads the edit buffer inside HX Edit). Nothing here talks to
the device.
"""
import json
import os
from pathlib import Path
import user_data
from queue import Empty, Queue
import re
import struct
import subprocess
from threading import Event, Thread
from urllib.parse import quote

import msgpack

import capture_icons
import floor_lite_store
import floor_store

ROOT = Path(__file__).resolve().parent
PAGE = 'focus_view.html'
# The page and its pictures are local folders served under these names (WebView2 virtual hosts).
HOSTS = {'app': 'app.focus.example', 'models': 'models.focus.example', 'full': 'full.focus.example',
         'captures': 'captures.focus.example', 'capturesfull': 'capturesfull.focus.example',
         'scenes': 'scenes.focus.example', 'plates': 'plates.focus.example', 'realgear': 'realgear.focus.example'}
NAM_ENGINES = ('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14')
# The NAM A2 Full block's picker category (nam_catalog.NAM_FULL_CATEGORY) is the one "NAM " category that lists blocks, not
# captures, so it is a list of its own here (the page's "NAM captures" row stands for the others). Only the Full is offered:
# its engine (the "-" row of HX Edit's own list) is placed by the Floor's route, never by a pick.
FULL_LIST = 'NAM Full'
FULL_ENGINE = 'HD2_AmpNAMEngine'
FULL_MODEL = 'HD2_AmpNAMA2Full'       # nam_catalog.NAM_FULL_MODEL's symbol
# Why nothing is added on path 2 while a NAM A2 Full is on path 1: the page's own words (workbench.html FULL_LOCK_SAYS)
FULL_LOCK_SAYS = 'Used by the NAM Full\u2019s engine: nothing else goes on path 2 while the NAM A2 Full is on path 1.'
# Why the engine itself is not changed, moved or removed (FocusView._full_refusal): it comes and goes with the Full; one
# left with no Full on path 1 may be removed ("Remove the unused engine")
FULL_ENGINE_SAYS = ('The NAM Full\u2019s engine comes and goes with the NAM A2 Full on path 1: '
                    'it cannot be changed, moved or removed on its own.')
# (and one left with no Full on path 1: the Workbench's button for it)
FULL_ENGINE_LEFT_SAYS = 'This is the NAM Full engine. Use \u201cRemove the unused engine\u201d to remove it.'
# Why a block does not become a NAM A2 Full there (FocusView._full_room)
FULL_PLACE_SAYS = 'A NAM A2 Full goes only on path 1, with path 2 empty and no other NAM A2 Full in the preset.'
# The Lite kind beside a NAM A2 Full on path 1 (FocusView._full_beside; the Floor's rules, helix-floor/floor/fullnam_cost.py
# PRE_DOC_FN6A with FN6b and PRE_LAYERS_BESIDE_FULL): one NAM A2 Lite, Lite 16 or Lite 14 beside the Full, never a NAM Pedal;
# a Full only while path 1 holds no NAM Pedal and at most one Lite. The page's own words (workbench_layout.js
# WORKBENCH_BESIDE_FULL_WORDS), with a full stop.
VERSION_KINDS = ('HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal')   # (the blocks the Version row switches between)
LITE_KIND = ('HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal')
NAM_PEDAL = 'HD2_AmpNAMPedal'
BESIDE_FULL_SAYS = {
    'pedal': 'A NAM Pedal does not go beside a NAM A2 Full on path 1: use an A2 Lite, Lite 16 or Lite 14 block there.',
    'second': 'One Lite block goes beside a NAM A2 Full on path 1, and this preset has one there already.',
    'fullPedal': 'Not while path 1 holds a NAM Pedal block: delete it first, then add the Full.',
    'fullOwnPedal': 'A NAM Pedal block does not become a NAM A2 Full: delete it, then add the Full.',
    'fullLites': 'Path 1 holds two Lite blocks: a NAM A2 Full takes only one beside it, so delete one first.',
}
# A Floor whose capture store holds its NAM Lite captures (floor_firmware.lite_store; set by the launcher as soon as the
# Floor answered, set_store_captures): a Lite block's capture is then a store number of a variant its kernel plays
# (floor_store_contract.BLOCK_VARIANTS), never an IR slot; list: [(number, variant)] from the store's last whole LIST,
# None while it is not read (then nothing is accepted for a Lite block). lite False: every other Floor, the IR slots.
# pedal: a store that takes Pedal captures without the Lite kind (floor_firmware.pedal_store): the NAM Pedal block's Model
# is a store number there, so a Pedal version's User IR slot is never put on it (_capture_engine); the Lite blocks keep
# their IR slots.
STORE_CAPTURES = {'lite': False, 'list': None, 'pedal': False, 'versions': None, 'versionFloor': False}


def set_store_captures(lite, listed=None, *, pedal=False):
    """lite: this launch's Floor keeps Lite captures in its store; listed: its LIST ([StoreEntry]; None: not read);
    pedal: its store takes the Pedal without the Lite kind (floor_firmware.pedal_store)."""
    import floor_lite_store
    STORE_CAPTURES['lite'] = bool(lite)
    STORE_CAPTURES['pedal'] = bool(pedal) and not lite
    STORE_CAPTURES['list'] = None if not lite or listed is None else [
        (entry.idx, floor_lite_store.variant_of_entry(entry.kind, entry.layers)) for entry in listed
        if getattr(entry, 'state', 'ok') == 'ok']


def set_version_captures(summary, version_floor=None):
    """One amp, one number (docs/AMP-SEND.md): the versions each number holds whole in the version region, from the
    store's last whole SUMMARY ({number: (mask, amp id)}, its `bad` the damaged places), for the Workbench's Version row
    (checked_version). None: not a Floor with the version region, or SUMMARY not read: then no switch is accepted."""
    import amp_version_rule
    STORE_CAPTURES['versions'] = amp_version_rule.versions_from_summary(summary)
    # (version_floor: the launcher says this Floor has the version region even while its SUMMARY is not read, so the
    # Floor's rule applies and nothing falls back to the older store's checks: amp_version_rule's fail closed)
    STORE_CAPTURES['versionFloor'] = bool(version_floor) if version_floor is not None else summary is not None


def rule_table():
    """The table of the Floor's version rule (amp_version_rule.table_from): what each number holds, from the last whole
    SUMMARY and the last whole LIST; None when not read or not a version Floor."""
    import amp_version_rule
    return amp_version_rule.table_from(STORE_CAPTURES.get('versions'), STORE_CAPTURES.get('list'))


# Global Settings > Snapshot Edits as Floor settings read it ('Recall', 'Discard', or None: not read), for the version
# rule's playing snapshot (amp_version_rule.version_check); set by the launcher after each reading of the settings page
SNAPSHOT_EDITS = {'value': None}


def set_snapshot_edits(view):
    import amp_version_rule
    SNAPSHOT_EDITS['value'] = amp_version_rule.snapshot_edits_of(view)


NAM_TINT = (0xB0, 0x70, 0xE0)          # nam_catalog.NAM_CATEGORY_COLOR: HX Edit shows NAM blocks in this colour
# The kinds of NAM capture, as the block picker's NAM categories file them by a capture's gear (tone_view.js
# captureGroup; the names are nam_catalog.NAM_CATEGORY_GROUPS). A gear in none of them is "NAM Other".
NAM_KINDS = (('NAM Amp', ('amp', 'preamp')), ('NAM Amp + cab', ('amp-cab', 'amp-pedal-cab')), ('NAM Cab', ('cab',)),
             ('NAM Pedal', ('pedal', 'pedal-amp')), ('NAM Other', ()))
NEUTRAL = (0x98, 0x98, 0x98)
# A block's own switches that the page shows another way (bypass is the stomp switch) or not at all.
HIDDEN = ('@enabled', '@stereo', '@bypassvolume', '@type', '@model', '@position', '@path')
LABEL_KEYS = {label: key for key, label in floor_store.CATEGORY_LABELS.items()}
# The 800 x 480 backgrounds are already framed for the Floor: the gear's base is at 300 of 480.
SMALL_SCENE = {'w': 800, 'h': 480, 'focus': [0.5, 0.625], 'zoom': 1.0, 'gain': 1.0}


def _clean(value):
    """The msgpack files end every string with a NUL."""
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value.rstrip('\0') if isinstance(value, str) else value


def _control(controls, display):
    """A display type's rules, following aliases (comp_attack -> time_ms)."""
    spec, seen = controls.get(display) or {}, set()
    while isinstance(spec, dict) and 'alias' in spec and spec['alias'] not in seen:
        seen.add(spec['alias'])
        spec = controls.get(spec['alias']) or {}
    if not isinstance(spec, dict):
        return {}
    return {key: spec[key] for key in ('format', 'formatUnits', 'dspToDisplayScale', 'minimumValue', 'maximumValue',
                                       'isDiscrete') if key in spec}


def parameters(model, order, controls):
    """A model's controls, in the order HX Edit lists them: [{id, name, min, max, default, display, kind, sync}].

    order: the catalog's "params" for the model (None: the definition's own order). An entry that is a list,
    [{TempoSyncN}, {SyncSelectN}, {parameter}], is a time or rate control that can follow the tempo: one control
    with a Sync switch. kind: "knob" (a range), "switch" (two positions) or "steps" (a few named positions)."""
    known = {str(p.get('symbolicID', '')): p for p in model.get('params') or [] if isinstance(p, dict)}

    def usable(key):
        p = known[key]
        return not (p.get('stereo-only') or key.startswith(('SyncSelect', 'TempoSync')) or key in HIDDEN)

    keys = []
    for entry in order or []:
        try:
            if isinstance(entry, list):
                sync, note = next(iter(entry[0])), next(iter(entry[1]))
                key, label = next(iter(entry[2].items()))
                keys.append((key, label, (sync, note)))
            else:
                key, label = next(iter(entry.items()))
                keys.append((key, label, None))
        except (AttributeError, IndexError, StopIteration, TypeError):
            continue
    keys = [k for k in keys if k[0] in known and k[0] not in HIDDEN]
    listed = {k[0] for k in keys}
    keys += [(key, None, None) for key in known if key not in listed and usable(key)]
    result = []
    for key, label, sync in keys:
        p = known[key]
        spec = _control(controls, p.get('displayType', ''))
        positions = spec.get('format') if spec.get('isDiscrete') and isinstance(spec.get('format'), list) else None
        kind = 'switch' if p.get('valueType') == 2 or (positions and len(positions) == 2) else 'steps' if positions else 'knob'
        item = {'id': key, 'name': label or p.get('name') or key, 'min': p.get('min'), 'max': p.get('max'),
                'default': p.get('default'), 'display': p.get('displayType', ''), 'kind': kind}
        if p.get('valueType') == 0:
            item['whole'] = True                         # whole numbers only (a slot, a number of semitones)
        if sync and sync[0] in known and sync[1] in known:
            item['sync'] = {'switch': sync[0], 'note': sync[1], 'min': known[sync[1]].get('min', 1)}
        result.append(item)
    return result


def _tint(text):
    try:
        value = int(str(text), 16)
    except ValueError:
        return list(NEUTRAL)
    return [(value >> 16) & 255, (value >> 8) & 255, value & 255]


def _png_size(path):
    with open(path, 'rb') as file:
        head = file.read(24)
    if head[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG')
    return struct.unpack('>II', head[16:24])


def _folder(value):
    path = Path(value) if isinstance(value, str) and value else None
    return path if path and path.is_dir() else None


# Larger pictures found without any setting, when they are there: the art pack (release gear-art-*, three zips unzipped
# into the clone's art/ folder, which git ignores) and the checkout's own full-size folders. Named folders come first.
PACK = ROOT.parent / 'art'
LOCAL_ART = {'full': (ROOT / 'helix_model_icons' / 'full', PACK / 'helix-gear-art' / 'full'),
             # (and the capture pictures Art packs downloads: floor_send.CAPTURE_DIR)
             'capturesfull': (PACK / 'nam-gear-art' / 'full',
                              user_data.folder() / 'art' / 'nam-gear-art' / 'full'),
             'plates': (ROOT / 'focus_backgrounds' / 'plates', PACK / 'focus-backgrounds' / 'sources')}


def art_folders(resources, settings=None, shown=None):
    """The folders the page's pictures come from: {name: folder}. Always: the prepared copy's model pictures
    (256 px), the capture pictures (128 px) and the Floor's backgrounds (800 x 480). Larger ones when this PC has
    them (settings.json "focusArt": {"models", "captures", "scenes"}, the same as JSON in HX_EDIT_FOCUS_ART, else
    LOCAL_ART: the art pack unzipped into art/, or the checkout's own full-size renders). With "Real gear names" on, the
    real-gear pictures this PC has (settings.json "realGearArt", nam_catalog.real_gear_art) as "realgear". shown: what HX
    Edit shows ({"names", "pictures"}, gear_follow: the Floor's where it can follow them); its real-gear pictures, if
    any, take the setting's place (floor_send.shown_folder)."""
    art = (settings or {}).get('focusArt') if isinstance((settings or {}).get('focusArt'), dict) else {}
    try:                                           # a test build names this PC's folders without touching settings.json
        named = json.loads(os.environ.get('HX_EDIT_FOCUS_ART') or '{}')
        art = {**art, **named} if isinstance(named, dict) else art
    except ValueError:
        pass
    look = (settings or {}).get('floorLook') if isinstance((settings or {}).get('floorLook'), dict) else {}
    # (floorLook.gearArt counts only when it is a full-size set, the same rule as the Floor's send (floor_send.capture_art):
    # an older setting may still name the 256 px flash-day set, which would show the old pictures before the re-keyed ones)
    from floor_send import full_captures
    gear_art = look.get('gearArt') if full_captures(look.get('gearArt')) else None
    # (the model pictures as the panes show them: the 3D set kept beside HX Edit's own (nam_catalog.patch_model_art),
    # whichever set HX Edit itself shows (Classic's "Chain pictures", Reveal B12); HX Edit's own folder without it)
    gear = Path(resources) / 'icons_models_3d'
    folders = {'app': ROOT, 'models': gear if gear.is_dir() else Path(resources) / 'icons_models', 'captures': ROOT / 'nam_capture_icons',
               'scenes': ROOT / 'focus_backgrounds' / 'backgrounds'}
    for name, choices in (('full', (art.get('models'),)),
                          ('capturesfull', (art.get('captures'), gear_art)),
                          ('plates', (art.get('scenes'),))):
        choices = (*choices, *(str(folder) for folder in LOCAL_ART.get(name, ())))
        found = next((folder for folder in map(_folder, choices) if folder), None)
        if found:
            folders[name] = found
    from nam_catalog import real_gear_art          # (only the settings given: a test or pane never reads this PC's)
    if isinstance(shown, dict):
        from floor_send import shown_folder
        real = shown_folder(shown.get('pictures'), settings if isinstance(settings, dict) else {})
    else:
        real = real_gear_art(settings if isinstance(settings, dict) else {})
    if real:
        folders['realgear'] = real
    return {name: folder for name, folder in folders.items() if Path(folder).is_dir()}


def _url(host, name):
    return f'https://{HOSTS[host]}/{quote(name)}'


# The Workbench's Larger gear pictures (workbench.FILL_PICTURES): each gear picture cut to its gear's own outline before it
# is fitted in its block. The picture files are square, the gear in the middle (a rack unit fills its width and a fifth of
# its height), so fitting the whole file leaves the gear small. The outline is measured once per file, kept with the file's
# size and time (BOXES_FILE), and sent to the page as {url: [x, y, w, h, aspect]}: fractions of the file, its width/height.
BOX_HOSTS = ('models', 'full', 'realgear', 'captures', 'capturesfull')
BOXES_FILE = 'picture-boxes.json'


def picture_box(path):
    """[x, y, w, h, aspect] of a picture's opaque part (alpha above 8), as fractions of the picture; None for a picture
    that cannot be read, has no transparency or nothing opaque."""
    try:
        from PIL import Image
        with Image.open(path) as image:
            if image.mode not in ('RGBA', 'LA', 'PA') and 'transparency' not in image.info:
                return None
            alpha = (image if image.mode in ('RGBA', 'LA') else image.convert('RGBA')).getchannel('A')
            width, height = image.size
            found = alpha.point(lambda a: 255 if a > 8 else 0).getbbox()
    except Exception:
        return None
    if not found or not width or not height:
        return None
    left, top, right, bottom = found
    return [round(left / width, 4), round(top / height, 4), round((right - left) / width, 4),
            round((bottom - top) / height, 4), round(width / height, 4)]


def picture_boxes(folders, cache_path, measure=picture_box):
    """{url: box} for every picture of the gear folders (BOX_HOSTS of art_folders). A file's box is measured once and
    kept in cache_path by its path, size and time; the cache is written again only when something was measured."""
    cache_path = Path(cache_path)
    try:
        kept = json.loads(cache_path.read_text(encoding='utf-8'))
        kept = kept if isinstance(kept, dict) else {}
    except (OSError, ValueError):
        kept = {}
    boxes, fresh, changed = {}, {}, False
    for host in BOX_HOSTS:
        folder = folders.get(host)
        if not folder:
            continue
        for path in sorted(Path(folder).glob('*.png')):
            try:
                stat = path.stat()
            except OSError:
                continue
            stamp, entry = [stat.st_size, stat.st_mtime_ns], kept.get(str(path))
            if isinstance(entry, dict) and entry.get('stamp') == stamp:
                box = entry.get('box')
            else:
                box, changed = measure(path), True
            fresh[str(path)] = {'stamp': stamp, 'box': box}
            if isinstance(box, list) and len(box) == 5:
                boxes[_url(host, path.name)] = box
    if changed or len(fresh) != len(kept):
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache_path.with_name(cache_path.name + '.tmp')
            temporary.write_text(json.dumps(fresh), encoding='utf-8')
            os.replace(temporary, cache_path)
        except OSError:
            pass
    return boxes


def scenes(folders):
    """{scene: {name, pictures: [urls, best first], w, h, focus, zoom, gain}}: where the gear stands in each."""
    try:
        styles = json.loads((ROOT / 'focus_backgrounds' / 'styles.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        styles = {}
    result = {}
    for entry in floor_store.scenes():
        ident, style = entry['id'], styles.get(entry['id']) if isinstance(styles.get(entry['id']), dict) else {}
        scene = {'name': entry['name'], 'pictures': [_url('scenes', f'{ident}.png')], **SMALL_SCENE}
        plate = folders.get('plates') and folders['plates'] / str(style.get('plate') or f'{ident}.png')
        if plate and plate.is_file():
            try:
                width, height = _png_size(plate)
            except (OSError, ValueError, struct.error):
                width = height = 0
            if width and height:
                focus = style.get('focus') if isinstance(style.get('focus'), list) and len(style['focus']) == 2 else [0.5, 0.56]
                scene.update(pictures=[_url('plates', plate.name), *scene['pictures']], w=width, h=height, focus=focus,
                             zoom=float(style.get('zoom', 1.0)), gain=float(style.get('gain', 1.0)))
                scene['small'] = {**SMALL_SCENE, 'picture': _url('scenes', f'{ident}.png')}
        result[ident] = scene
    return result


def assignment(settings=None):
    """Category -> scene, as the Floor look page has it (floor_store: the Floor tool's defaults until changed)."""
    look = (settings or {}).get('floorLook') if isinstance((settings or {}).get('floorLook'), dict) else {}
    chosen = look.get('assign') if isinstance(look.get('assign'), dict) else {}
    category = dict(floor_store.DEFAULT_ASSIGN['category'])
    category.update({key: value for key, value in (chosen.get('category') or {}).items()
                     if isinstance(key, str) and isinstance(value, str)})
    default = chosen.get('default') if isinstance(chosen.get('default'), str) else floor_store.DEFAULT_ASSIGN['default']
    return {'default': default, 'category': category}


# ---- looks: one background per kind of block (the defaults), and what a preset changes ----------------------------
# settings.json "presetLooks": {"<setlist>:<preset>": {"name": the preset's name when its look was chosen,
#   "scene": one background for the whole preset (optional),
#   "blocks": {<model symbol> or "slot:<capture slot>": {"scene": ..., "picture": ..., "default": true}},
#   "floor": the Floor's own number for that preset, once a reading of its preset list said it (optional)}}
# <preset> is the place in the setlist, as HX Edit's header says it; "floor" is the number the Floor keeps the preset
# under, which stays with the preset when it is moved (floor_presets: the look goes to the Floor under it, and moves
# to the preset's new place at the next reading).
# The most specific choice wins: the block's own in this preset, then the preset's, then the default for its kind.
# "default": the block keeps the default for its kind even in a preset with a background of its own (the Floor's block
# table says so with 0xfe: hx-unbound-floor docs/PICTURE_STORE.md "The block table").
# A block is known by its model (a NAM block by its capture slot), not by its place in the chain: the Floor can look
# that up, and it stays with the block when the chain is rearranged.
LOOKS_KEY = 'presetLooks'
PRESET_KEY = re.compile(r'(\d{1,2}):(\d{1,3})')
SCENE_ID = re.compile(r'[a-z0-9_]{1,40}')
SLOT_KEY = re.compile(r'slot:(\d{1,3})')
MODEL_KEY = re.compile(r'[A-Za-z0-9_]{1,64}')
PICTURE_ID = re.compile(r'(?:model|capture):[A-Za-z0-9_. -]{1,80}')


def _block_key(key):
    if not isinstance(key, str):
        return False
    slot = SLOT_KEY.fullmatch(key)
    return 1 <= int(slot[1]) <= 128 if slot else bool(MODEL_KEY.fullmatch(key))


def _choice(value):
    """A block's own look as it is kept: {"scene"? or "default"?: true, "picture"?}, each only if well formed."""
    value = value if isinstance(value, dict) else {}
    kept = {}
    if isinstance(value.get('scene'), str) and SCENE_ID.fullmatch(value['scene']):
        kept['scene'] = value['scene']
    elif value.get('default') is True:
        kept['default'] = True
    if isinstance(value.get('picture'), str) and PICTURE_ID.fullmatch(value['picture']):
        kept['picture'] = value['picture']
    return kept


def _preset_key(key):
    """"<setlist>:<preset>" as kept, or None for anything else."""
    where = PRESET_KEY.fullmatch(key) if isinstance(key, str) else None
    if not where or int(where[1]) > 31 or int(where[2]) > 127:
        return None
    return f'{int(where[1])}:{int(where[2])}'


def _look_entry(value):
    """One preset's look as it is kept ({name, scene?, blocks}), or None when it is malformed or says nothing."""
    if not isinstance(value, dict):
        return None
    blocks = value.get('blocks') if isinstance(value.get('blocks'), dict) else {}
    entry = {'name': str(value.get('name') or '')[:32],
             'blocks': {block: _choice(choice) for block, choice in blocks.items() if _block_key(block) and _choice(choice)}}
    if isinstance(value.get('scene'), str) and SCENE_ID.fullmatch(value['scene']):
        entry['scene'] = value['scene']
    if type(value.get('floor')) is int and 0 <= value['floor'] < 1016:     # (floor_presets.STORED_MAX)
        entry['floor'] = value['floor']
    return entry if 'scene' in entry or entry['blocks'] else None


def preset_looks(settings=None):
    """The looks saved with presets, as settings.json keeps them (presetLooks); anything malformed is left out. A look
    not saved yet (the draft) is not one of them: shown_looks."""
    stored = (settings or {}).get(LOOKS_KEY)
    looks = {}
    for key, value in stored.items() if isinstance(stored, dict) else ():
        key, entry = _preset_key(key), _look_entry(value)
        if key and entry:
            looks[key] = entry
    return looks


# ---- look sync, stage 2: a preset's own look is a draft until the preset is saved (docs/LIVE_LOOK.md section 11) ------
# settings.json "presetLookDraft": {"key": "<setlist>:<preset>", "look": the whole presetLooks entry as changed and not
#   saved yet, or null (the preset's own look taken off)}; null or missing: none. One at a time: only the loaded preset's
#   look can be changed, and loading another preset without saving it drops it. HX Edit shows it (shown_looks) and the
#   live look puts it on the Floor's screen; the card, the close's look and Apply now use presetLooks alone. Save preset
#   moves it into presetLooks (draft_saved); a discard, the close and the next start drop it.
DRAFT_KEY = 'presetLookDraft'


def look_draft(settings=None, name=DRAFT_KEY):
    """(key, the draft's look or None) of the draft kept, or None with none. (name=PARKED_KEY: the parked one,
    look_follow)"""
    found = (settings or {}).get(name)
    if not isinstance(found, dict):
        return None
    key = _preset_key(found.get('key'))
    if key is None or ('look' in found and found['look'] is not None and not isinstance(found['look'], dict)):
        return None
    return key, _look_entry(found.get('look'))


def shown_looks(settings=None):
    """The looks HX Edit shows: the saved ones with the draft over its preset's."""
    looks = preset_looks(settings)
    draft = look_draft(settings)
    if draft is not None:
        key, entry = draft
        if entry is None:
            looks.pop(key, None)
        else:
            looks[key] = entry
    return looks


def _draft(key, entry, saved, assign, scenes, models):
    """The draft to keep: None when it is the saved look again (nothing waits for Save preset)."""
    tidy = lambda e: (tidy_looks({key: json.loads(json.dumps(e))}, assign, scenes, models).get(key) if e else None)
    return None if tidy(entry) == tidy(saved) else {'key': key, 'look': entry}


def draft_change(settings, change, preset, scenes, pictures, models):
    """look_change with the draft (the settings.json keys to save, {} when refused): a preset's or a block's change is
    made on what HX Edit shows and kept as the draft; a default changes the saved looks as before, and the draft follows
    it the same way (tidy_looks)."""
    settings = settings if isinstance(settings, dict) else {}
    draft = look_draft(settings)
    if isinstance(change, dict) and change.get('scope') == 'default':
        keys = look_change(settings, change, preset, scenes, pictures, models)
        if keys and draft is not None and draft[1] is not None:
            key, entry = draft
            after = {**settings, **keys}
            moved = tidy_looks(tidy_looks({key: json.loads(json.dumps(entry))}, assignment(settings), scenes, models),
                               assignment(after), scenes, models).get(key)
            keys[DRAFT_KEY] = _draft(key, moved, preset_looks(after).get(key), assignment(after), scenes, models)
        return keys
    keys = look_change(dict(settings, **{LOOKS_KEY: shown_looks(settings)}), change, preset, scenes, pictures, models)
    if LOOKS_KEY not in keys:
        return {}
    key = f"{preset['setlist']}:{preset['number']}"
    made = {DRAFT_KEY: _draft(key, keys[LOOKS_KEY].get(key), preset_looks(settings).get(key), assignment(settings),
                              scenes, models)}
    # (a new draft while one is parked by HX Edit's Undo: its new mark ends what HX Edit could redo, so the parked one
    # can't come back: look_follow)
    if made[DRAFT_KEY] is not None and look_draft(settings, PARKED_KEY) is not None:
        made[PARKED_KEY] = None
    return made


def draft_saved(settings, key, name=None):
    """Save preset: the draft is kept with the preset saved (key: where it was saved, which Save As makes another
    place; name: its name there). -> the settings.json keys to save ({}: no draft)."""
    draft = look_draft(settings)
    key = _preset_key(key)
    if draft is None or key is None:
        return {}
    looks = preset_looks(settings)
    entry = draft[1]
    if entry is None:
        looks.pop(key, None)
    else:
        looks[key] = dict(entry, name=str(name)[:32] if isinstance(name, str) and name else entry['name'])
        if key != draft[0]:                         # (Save As: another preset, under a number of its own)
            looks[key].pop('floor', None)
    return {LOOKS_KEY: looks, DRAFT_KEY: None}


LOOK_MARK_KEY = 'lookMarksPreset'


def look_marks_on(settings):
    """Look sync stage 2 (on by default since 2026-12-11, live try of 82b5c0a): a look change marks the preset
    changed in HX Edit and HX Edit's Undo and Redo drive the look. settings.json "lookMarksPreset": false turns it off."""
    return isinstance(settings, dict) and settings.get(LOOK_MARK_KEY) is not False


def look_mark_step(before, after, state=None):
    """Look sync (settings.json "lookMarksPreset", on unless false: look_marks_on): a look change alone leaves the
    preset unchanged in HX Edit (Save greyed, no yellow dot: they follow its undo history), so a draft could not be
    kept without another change. -> the focus_view.js command for a look change (the settings before and after it), or
    None:
    - a draft made on the loaded preset (none before, or another preset's): {"action": "markLook", key} (one empty
      undo step, nothing written: target_binding markChanged);
    - the draft gone (the look back to the saved one): {"action": "unmarkLook", key} (that step undone, only while
      nothing came after it: focusLookUnmark).
    state: the pane's view of HX Edit (its loaded preset): a mark only for the preset HX Edit has loaded."""
    if not look_marks_on(after):
        return None
    was, now = look_draft(before if isinstance(before, dict) else {}), look_draft(after)
    if now is not None and (was is None or was[0] != now[0]):
        state = state if isinstance(state, dict) else {}
        preset = state.get('preset') if isinstance(state.get('preset'), dict) else {}
        if f"{preset.get('setlist')}:{preset.get('number')}" != now[0]:
            return None
        return {'action': 'markLook', 'key': now[0]}
    if was is not None and now is None:
        return {'action': 'unmarkLook', 'key': was[0]}
    return None


# ---- look sync: HX Edit's Undo and Redo drive the look ("lookMarksPreset", docs/LIVE_LOOK.md section 11) ----------
# settings.json "presetLookParked": the draft as {"key", "look"} while HX Edit's Undo has taken its mark back. It is not
# shown (shown_looks: the saved look is, on the Floor's screen too) and not saved; HX Edit's Redo of the mark brings it
# back as the draft. A new edit (HX Edit then has nothing to redo), a new draft, a save, a discard, another preset, the
# close and the next start drop it.
PARKED_KEY = 'presetLookParked'


def look_follow(settings, event, key):
    """focus_view.js's lookFollow (what HX Edit's Undo or Redo did to the look mark of preset key) -> the settings.json
    keys to save ({}: nothing to do):
    - "park": the mark undone: the draft of that preset is parked (the saved look shown again);
    - "restore": the mark redone: the parked draft is the draft again (shown again), only with no draft made since;
    - "drop": the mark can't be redone any more: the parked draft is dropped."""
    settings = settings if isinstance(settings, dict) else {}
    key = _preset_key(key)
    if not look_marks_on(settings) or key is None:
        return {}
    draft, parked = look_draft(settings), look_draft(settings, PARKED_KEY)
    if event == 'park' and draft is not None and draft[0] == key:
        return {DRAFT_KEY: None, PARKED_KEY: {'key': key, 'look': settings[DRAFT_KEY].get('look')}}
    if event == 'restore' and parked is not None and parked[0] == key and draft is None:
        return {DRAFT_KEY: {'key': key, 'look': settings[PARKED_KEY].get('look')}, PARKED_KEY: None}
    if event == 'drop' and parked is not None:
        return {PARKED_KEY: None}
    return {}


def draft_round(settings, payload, loaded):
    """nam_view.js's presetRound (its look round, docs/LIVE_LOOK.md section 11) against the draft -> (the settings.json
    keys to save, or None: nothing to do; the preset loaded now, as the launcher knows it). loaded: the preset loaded
    before this message, as the earlier rounds said ("<setlist>:<preset>", or None: not known).
    - "loaded" / "discard": another preset is loaded; a discard drops the draft. So does any round that says a preset
      other than the draft's is loaded: the draft never outlives its preset.
    - "save": the draft is kept, at the place it was saved (Save As: another place), only when the draft's preset was
      the one loaded, as both the save ("from") and the launcher know it; a save of any other preset drops it, never
      saving it under the wrong preset."""
    kind = payload.get('kind') if isinstance(payload, dict) else None
    if kind not in ('loaded', 'discard', 'save'):
        return None, loaded
    now = _preset_key(payload.get('to') if kind == 'discard' else payload.get('key'))
    after = now or (None if kind == 'discard' else loaded)
    # (a draft parked by HX Edit's Undo, look_follow: never outlives a save, a discard or its preset)
    parked = look_draft(settings, PARKED_KEY)
    unpark = {PARKED_KEY: None} if parked is not None and (kind != 'loaded' or (now is not None and now != parked[0])) else {}
    draft = look_draft(settings)
    if draft is None:
        return unpark or None, after
    if kind == 'save':
        if loaded == draft[0] and payload.get('from') == draft[0]:
            return {**draft_saved(settings, now or draft[0], payload.get('name')), **unpark}, after
        return {DRAFT_KEY: None, **unpark}, after
    if kind == 'discard' or (now is not None and now != draft[0]):
        return {DRAFT_KEY: None, **unpark}, after
    return unpark or None, after


def _kind_scene(assign, kind, scenes):
    """The default background of a kind of block, as the page works it out: the kind's, else "everything else"."""
    chosen = assign['category'].get(kind)
    return chosen if chosen in scenes else assign['default'] if assign['default'] in scenes else None


def tidy_looks(looks, assign, scenes, models):
    """The looks without what says nothing: a block's own background that is the one it would have anyway (the
    preset's, else the default for its kind) is not a choice of its own, so it is not kept, and it does not hold the
    block back when that default is changed later. A NAM block (kept by its capture slot) is an amp to the Floor."""
    for key in list(looks):
        entry = looks[key]
        whole = entry.get('scene') if entry.get('scene') in scenes else None
        for block in list(entry['blocks']):
            own = entry['blocks'][block]
            kind = 'amp' if SLOT_KEY.fullmatch(block) else str((models.get(block) or {}).get('key') or '')
            if 'scene' in own and own['scene'] == (whole or _kind_scene(assign, kind, scenes)):
                del own['scene']
            if own.get('default') and not whole:       # (the default for its kind is what it has anyway)
                del own['default']
            if not own:
                del entry['blocks'][block]
        if 'scene' not in entry and not entry['blocks']:
            del looks[key]
    return looks


FLOOR_ASKS = ('refresh', 'send', 'apply', 'check', 'use', 'artGet', 'artStop', 'restarted')
ART_VARIANTS = ('named', 'plain', 'captures')   # floor_send.ART_FILES (the real-gear pack with brand names, or plain), or the full-size capture pictures
GEAR_CHOICES = ('helix-3d', 'real-3d', 'real-named', 'real-plain')     # nam_catalog.GEAR_CHOICES: Show gear as


def checked_floor_ask(value):
    """Floor look's Art packs tab or its chip asking (floor_packs.js, in either pane: {do, variant?, choice?}), as (do,
    argument) or None: "refresh" (its state again), "send" (Update your Floor, asked on the page first: HX Edit closes),
    "apply" (Apply now), "check" (Check the Floor again: HX Edit closes for a moment), "use" with a Show gear as choice,
    "artGet" with the variant ("named", "plain" or "captures"), "artStop", "restarted" (Done on "Restart your Floor")."""
    if not isinstance(value, dict) or value.get('do') not in FLOOR_ASKS:
        return None
    if value['do'] == 'artGet':
        return ('artGet', value['variant']) if value.get('variant') in ART_VARIANTS else None
    if value['do'] == 'use':
        return ('use', value['choice']) if value.get('choice') in GEAR_CHOICES else None
    return value['do'], None


def floor_view(state):
    """Art packs' state for the page (floor_send.FloorActions.state, with what it last said): only what JSON carries;
    {} for anything else."""
    try:
        found = json.loads(json.dumps(state if isinstance(state, dict) else {}, default=str))
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def look_view(settings=None):
    """What the page's Change look panel works with: the defaults in force, the Floor tool's own defaults (for the
    "Default" marks and for putting them back), the kinds of block, and every preset's look."""
    return {'assign': assignment(settings),
            'factory': {'default': floor_store.DEFAULT_ASSIGN['default'], 'category': dict(floor_store.DEFAULT_ASSIGN['category'])},
            'categories': [[key, label] for key, label in floor_store.CATEGORY_LABELS.items()],
            'presets': shown_looks(settings)}         # (a preset's look not saved yet included: HX Edit shows it)


def look_change(settings, change, preset, scenes, pictures, models):
    """One change asked for in the Change look panel, as the settings.json keys to save ({} when it is refused).

    preset: the loaded preset {setlist, number, name} (HX Edit's own header), which a preset's or a block's change
    must name. scenes / pictures / models: what this editor has (the catalog's), so nothing unknown is kept.
      {"scope": "block", "preset": {setlist, number}, "key": model or "slot:n", "scene": id | None}   (or "picture")
      {"scope": "block", ..., "default": True}       the default for its kind, even in a preset with a background
      {"scope": "preset", "preset": {...}, "scene": id | None}     one background for the whole preset, or none
      {"scope": "preset", "preset": {...}, "clear": True}          back on the defaults
      {"scope": "preset", "preset": {...}, "adopt": True}          a look kept under another name here is this preset's
      {"scope": "default", "category": kind or "default", "scene": id}
      {"scope": "default", "reset": True}"""
    settings = settings if isinstance(settings, dict) else {}
    if not isinstance(change, dict):
        return {}
    scope = change.get('scope')

    def scene(value):
        return value if isinstance(value, str) and SCENE_ID.fullmatch(value) and value in scenes else None

    # What showed as a default before this change follows the default (tidy_looks), before and after it.
    before = preset_looks(settings)
    looks = tidy_looks(preset_looks(settings), assignment(settings), scenes, models)

    def kept(extra=None):
        changed = dict(extra or {})
        after = tidy_looks(looks, assignment({**settings, **changed}), scenes, models)
        if after != before:
            changed[LOOKS_KEY] = after
        return changed

    if scope == 'default':
        look = dict(settings.get('floorLook')) if isinstance(settings.get('floorLook'), dict) else {}
        if change.get('reset') is True:
            look.pop('assign', None)
            return kept({'floorLook': look})
        chosen, kind = scene(change.get('scene')), change.get('category')
        if not chosen or (kind != 'default' and kind not in floor_store.CATEGORY_LABELS):
            return {}
        now = assignment(settings)
        if kind == 'default':
            now['default'] = chosen
        else:
            now['category'][kind] = chosen
        look['assign'] = floor_store.assignment(now, list(scenes))
        return kept({'floorLook': look})

    if scope not in ('block', 'preset') or not isinstance(preset, dict) or not isinstance(change.get('preset'), dict):
        return {}
    setlist, number = preset.get('setlist'), preset.get('number')
    if type(setlist) is not int or type(number) is not int or not 0 <= setlist <= 31 or not 0 <= number <= 127:
        return {}
    if change['preset'].get('setlist') != setlist or change['preset'].get('number') != number:
        return {}                                      # asked for a preset that is no longer the loaded one
    name = str(preset.get('name') or '')[:32]
    key = f'{setlist}:{number}'
    saved = looks.get(key)
    if scope == 'preset' and change.get('adopt') is True:
        if not saved or saved['name'] == name:
            return {}
        saved['name'] = name
        saved.pop('floor', None)                       # (another preset's number: this one's comes at the next reading)
        return kept()
    if scope == 'preset' and change.get('clear') is True:
        if key not in looks:
            return {}
        del looks[key]
        return kept()
    # A look kept under another name was another preset's (this number has been written over or the presets moved).
    entry = saved if saved and saved['name'] == name else {'name': name, 'blocks': {}}
    if scope == 'preset':
        if 'scene' not in change or (change['scene'] is not None and not scene(change['scene'])):
            return {}
        if change['scene'] is None:
            entry.pop('scene', None)
        else:
            entry['scene'] = change['scene']
    else:
        block = change.get('key')
        slot = SLOT_KEY.fullmatch(block) if isinstance(block, str) else None
        if not _block_key(block) or (not slot and block not in models):
            return {}
        own = dict(entry['blocks'].get(block) or {})
        touched = False
        if 'scene' in change:
            if change['scene'] is not None and not scene(change['scene']):
                return {}
            touched = True
            own.pop('default', None)
            own.pop('scene', None) if change['scene'] is None else own.update(scene=change['scene'])
        elif change.get('default') is True:
            touched = True
            own.pop('scene', None)
            own['default'] = True
        if 'picture' in change:
            if change['picture'] is not None and change['picture'] not in pictures:
                return {}
            touched = True
            own.pop('picture', None) if change['picture'] is None else own.update(picture=change['picture'])
        if not touched:
            return {}
        if own:
            entry['blocks'][block] = own
        else:
            entry['blocks'].pop(block, None)
    if 'scene' in entry or entry['blocks']:
        looks[key] = entry
    else:
        looks.pop(key, None)
    return kept()


def picture_symbols(resources):
    """{HX Edit's picture file: the first model symbol that shows it} (HX_ModelCatalog.bin): a block's picture
    "model:<file>" as the Floor's block table names it, "model:<symbol>" (floor_send.stored_blocks). {} without it."""
    try:
        tree = _clean(msgpack.unpackb((Path(resources) / 'HX_ModelCatalog.bin').read_bytes()))
    except (OSError, TypeError, ValueError, msgpack.exceptions.ExtraData):
        return {}
    out = {}
    for category in tree.get('categories') or []:
        for folder in [category, *(category.get('subcategories') or [])]:
            for entry in folder.get('models') or []:
                if isinstance(entry, dict) and entry.get('id') and entry.get('image'):
                    out.setdefault(str(entry['image']), str(entry['id']))
    return out


def catalog(resources, settings=None, shown=None, names=None):
    """Everything the page needs to draw any block of this copy of HX Edit.

    {"models": {symbol: {name, category, key, tint, pictures, picture, scene, params}}, "controls": {display type: rules},
     "scenes": {...}, "captures": {"pictures": [url templates with {icon}]}, "nam": [NAM engine symbols],
     "pictures": {picture id: {name, group, urls}}: every picture a block can be given in place of its own (the models'
     renders as "model:<HX Edit's picture file>", the capture pictures as "capture:<id>"),
     "nam_kinds": [{name, gears}]: the kinds of NAM capture, in the block picker's order (the last takes the rest)}
    shown: what HX Edit shows (art_folders); names: {symbol: name} over the copy's own names (nam_catalog.names_overlay:
    the Floor's names, while HX Edit's own lists keep the copy's until its next start)."""
    resources = Path(resources)
    definitions = _clean(msgpack.unpackb((resources / 'HelixModelDefs.bin').read_bytes()))
    tree = _clean(msgpack.unpackb((resources / 'HX_ModelCatalog.bin').read_bytes()))
    controls = json.loads((resources / 'HelixControls.json').read_text(encoding='utf-8', errors='replace'))
    folders = art_folders(resources, settings, shown)
    names = names if isinstance(names, dict) else {}
    from nam_catalog import real_gear_picture
    try:
        renders = json.loads((ROOT / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8')).get('icons') or {}
    except (OSError, ValueError):
        renders = {}
    assigned = assignment(settings)
    known_scenes = scenes(folders)

    def scene_for(key):
        scene = assigned['category'].get(key, assigned['default'])
        return scene if scene in known_scenes else assigned['default'] if assigned['default'] in known_scenes else None

    # A model's entry in the catalog: the first category that lists it (the NAM categories list the NAM block again).
    listed = {}
    for category in tree.get('categories') or []:
        name = str(category.get('name') or '')
        if name in ('Favorites', 'Connected Devices') or name.startswith('NAM ') and name != FULL_LIST:
            continue
        for folder in [category, *(category.get('subcategories') or [])]:
            for entry in folder.get('models') or []:
                if isinstance(entry, dict) and entry.get('id'):
                    listed.setdefault(entry['id'], (category, entry))
    models, used, gallery = {}, set(), {}
    for model in definitions:
        if not isinstance(model, dict) or not model.get('symbolicID'):
            continue
        symbol = model['symbolicID']
        category, entry = listed.get(symbol, ({}, {}))
        label = str(category.get('name') or '')
        key = LABEL_KEYS.get(label, '')
        nam = symbol in NAM_ENGINES
        if nam:
            label, key = 'NAM', 'amp'                     # the Floor files it under Amp: the same scene
        elif label == FULL_LIST:
            key = 'amp'                                   # (the Full too; its own list name, so a Full block opens on it)
        image = str(entry.get('image') or '')
        pictures = []
        render = renders.get(image) if isinstance(renders.get(image), dict) else None
        real = render and real_gear_picture(folders.get('realgear'), render.get('render'))
        if real:
            pictures.append(_url('realgear', real.name))  # Real gear names: the real gear's picture first
        if render and 'full' in folders and (folders['full'] / Path(str(render.get('full'))).name).is_file():
            pictures.append(_url('full', Path(str(render['full'])).name))
        if image and not image.startswith('icon-') and (folders['models'] / image).is_file():
            pictures.append(_url('models', image))        # (the stock input/output pictures are strips of glyphs)
        params = parameters(model, entry.get('params'), controls)
        used.update(p['display'] for p in params)
        title = str(names.get(symbol) or entry.get('name') or model.get('name') or symbol).strip()
        own = f'model:{image}' if pictures and PICTURE_ID.fullmatch(f'model:{image}') else None
        if own and not nam:
            gallery.setdefault(own, {'name': title, 'group': label, 'urls': pictures})
        models[symbol] = {'name': title, 'category': label, 'key': key,
                          'tint': list(NAM_TINT) if nam else _tint(category.get('color')) if category else list(NEUTRAL),
                          'pictures': pictures, 'picture': own, 'scene': scene_for(key), 'params': params,
                          # what HX Edit can bypass has an "@enabled" switch of its own (an input or an output has none)
                          'bypass': any(isinstance(p, dict) and p.get('symbolicID') == '@enabled' for p in model.get('params') or [])}
    used.add('sync_note')
    # The models a block can be changed to, as HX Edit's own picker groups them. "All" repeats the folders beside it.
    # A folder HX Edit's picker gives a flag of its own (picker_flags: Stereo, IR's Dual, Cab's Dual and Dual Legacy)
    # lists models of another folder again, as the same model with that flag (a stereo block, a dual cab): it is kept
    # whole, borrowed tiles too, and carries its flag (issue #86). Inputs, outputs, splits and merges are not models.
    lists = []
    for category in tree.get('categories') or []:
        name = str(category.get('name') or '')
        if name in ('None', 'Favorites', 'Connected Devices', 'Input', 'Output', 'Split', 'Merge') \
                or name.startswith('NAM ') and name != FULL_LIST:
            continue
        shelves, seen = [], set()
        for folder in category.get('subcategories') or [category]:
            if name == FULL_LIST:                          # (the Full is on every side: one "All" tab, not Guitar and Bass too)
                if str(folder.get('name') or '') != 'All':
                    continue
            elif str(folder.get('name') or '') == 'All' and len(category.get('subcategories') or []) > 1:
                continue
            flags = picker_flags(name, folder) if folder is not category else 0
            # (a tile may borrow another folder's tile: no name of its own, "use_subcategory" naming the folder whose
            # tile HX Edit shows for it, as Distortion's 44 Stereo tiles and Cab's Dual Legacy are listed)
            symbols = [entry['id'] for entry in folder.get('models') or []
                       if isinstance(entry, dict) and entry.get('id') in models
                       and (entry.get('name') or (flags and entry.get('use_subcategory') is not None))
                       and entry['id'] not in NAM_ENGINES and entry['id'] != FULL_ENGINE
                       and (entry['id'] not in seen or flags)]
            symbols = list(dict.fromkeys(symbols))
            seen.update(symbols)
            if symbols:
                shelf = {'name': str(folder.get('name') or '') if folder is not category else '', 'models': symbols}
                shelves.append({**shelf, 'flags': flags} if flags else shelf)
        if shelves:
            lists.append({'name': name, 'tint': _tint(category.get('color')), 'folders': shelves})
    # Amp+Cab is not in the catalog file: HX Edit makes it as it loads the catalog, a copy of Amp put before it
    # (0x3c6c50: id 10, "Amp+Cab", "A+C"), and its rows are the amps, added with their cabs (amp_cab_list).
    amp = next((group for group in lists if group['name'] == 'Amp'), None)
    if amp:
        lists.insert(lists.index(amp), amp_cab_list(amp))
    capture_pictures = [_url(host, '{icon}.png').replace('%7Bicon%7D', '{icon}')
                        for host in ('capturesfull', 'captures') if host in folders]
    try:
        icons = capture_icons.known_icons()
    except (OSError, ValueError, KeyError):
        icons = ()
    for icon in icons if capture_pictures else ():
        gallery[f'capture:{icon}'] = {'name': icon.replace('_', ' ').capitalize(), 'group': 'NAM',
                                      'urls': [url.replace('{icon}', quote(icon)) for url in capture_pictures]}
    return {'models': models, 'controls': {display: _control(controls, display) for display in sorted(used) if display},
            'scenes': known_scenes, 'captures': {'pictures': capture_pictures}, 'nam': list(NAM_ENGINES), 'lists': lists,
            'pictures': gallery, 'nam_kinds': [{'name': name, 'gears': list(gears)} for name, gears in NAM_KINDS]}


AMP_CAB = 'Amp+Cab'
# The flags HX Edit's own block picker adds to a model's add and "@model" write for the folder its tile is in
# (HXModelSelectViewController::handleUIModelChange, read in HX Edit 3.82 Mac and watched on a Floor 2026-12-18,
# issue #86): Cab's Dual (id 10) 0x200 and Dual Legacy (id 8) 0x100; in any other category a folder of id 5 (Stereo,
# IR's Dual) 0x300. Amp+Cab's 0x200 is the cab request's own (target_binding AMP_CAB_FLAG).
PICKER_FLAGS = (0x100, 0x200, 0x300)
CAB_FOLDER_FLAGS = {10: 0x200, 8: 0x100}


def picker_flags(category, folder):
    """The flag HX Edit's picker gives a tile of this folder (0: none)."""
    number = folder.get('id') if isinstance(folder, dict) else None
    if not isinstance(number, int) or isinstance(number, bool):
        return 0
    if category == 'Cab':
        return CAB_FOLDER_FLAGS.get(number, 0)
    return 0x300 if number == 5 else 0


def amp_cab_list(amp):
    """HX Edit's Amp+Cab category from the picker's Amp list: the same amps, in the same folders (Guitar, Bass), marked
    cab: a pick there asks for the amp with its cab (target_binding AMP_CAB_FLAG, the current cabs: its Guitar and Bass
    sides; the Guitar+Legacy and Bass+Legacy sides HX Edit also shows are not offered)."""
    return {'name': AMP_CAB, 'tint': list(amp['tint']), 'cab': True,
            'folders': [{'name': folder['name'], 'models': list(folder['models'])} for folder in amp['folders']]}


def model_loads(resources):
    """{model: DSP load} as HX Edit counts it (HelixModelDefs.bin), for checking a DSP's room before a model is changed."""
    try:
        definitions = _clean(msgpack.unpackb((Path(resources) / 'HelixModelDefs.bin').read_bytes()))
    except (OSError, ValueError, msgpack.exceptions.ExtraData):
        return {}
    return {model['symbolicID']: float(model['load']) for model in definitions
            if isinstance(model, dict) and model.get('symbolicID') and isinstance(model.get('load'), (int, float))}


def frida_options(models):
    """What focus_view.js needs: the value names to read for each model, and the NAM engines."""
    names = {}
    for symbol, model in models.items():
        keys = []
        for p in model['params']:
            keys.append(p['id'])
            if p.get('sync'):
                keys += [p['sync']['switch'], p['sync']['note']]
        names[symbol] = keys
    return {'focusParameters': names, 'focusNamEngines': list(NAM_ENGINES)}


def write_notify(settings=None):
    """Whether HX Edit's own sliders are shown a value set in the pane (a second write for its views only; on
    unless settings.json has "focusWriteNotify": false, which leaves exactly a stock slider's write)."""
    return (settings or {}).get('focusWriteNotify') is not False


def prepare_focus():
    """FocusView.exe, built beside the TONE3000 pane with the same WebView2 SDK (compiled once per source)."""
    from tone_browser import SDK_ASSETS, SDK_VERSION, place_sdk
    source = ROOT / 'focus_view.cs'
    build = ROOT / 'build' / f'tone-browser-{SDK_VERSION}'
    exe = build / 'FocusView.exe'
    if exe.is_file() and (not source.is_file() or exe.stat().st_mtime_ns >= source.stat().st_mtime_ns):
        return exe
    place_sdk(build)                      # (shared with the TONE3000 window: only what is missing or differs)
    compiler = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'Framework' / 'v4.0.30319' / 'csc.exe'
    references = ['System.Windows.Forms.dll', 'System.Drawing.dll', 'System.Web.Extensions.dll',
                  *(str(build / Path(name).name) for name in SDK_ASSETS[:2])]
    temporary = build / 'FocusView-new.exe'
    result = subprocess.run(
        [str(compiler), '/nologo', '/target:winexe', '/platform:x86', '/codepage:65001', f'/out:{temporary}',
         *(f'/reference:{assembly}' for assembly in references), str(source)],
        capture_output=True, text=True, errors='replace', timeout=45, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise OSError(f'Could not build the Focus Mode pane.\n\n{result.stdout.strip()}')
    temporary.replace(exe)
    return exe


def pane_command(exe, parent, profile, folders, page=PAGE):
    """FocusView.exe <parent window> <profile folder> <page url> <host=folder>… (the Workbench: page workbench.html)"""
    return [str(exe), str(int(parent)), str(profile), _url('app', page),
            *(f'{HOSTS[name]}={folder}' for name, folder in folders.items())]


class FocusView:
    """The pane's process and what it shows. Lines to the pane: "P <json>" goes to the page as it is,
    "C <json>" is for the pane itself (its place, shown or hidden). Lines from it: {type: ready | action | error}.

    on_action(name, value): what the page asks for ("exit": back to the normal editor).

    The Workbench (workbench.WorkbenchView) is the same pane with another page: PAGE_NAME and PROFILE say which."""
    PAGE_NAME = PAGE
    PROFILE = 'Focus WebView'

    def __init__(self, resources, *, settings=None, on_action=None, trace=None, process_factory=subprocess.Popen, exe=None,
                 shown=None):
        self.resources = Path(resources)
        self.settings = settings if isinstance(settings, dict) else {}
        self.shown = shown if isinstance(shown, dict) else None  # what HX Edit shows (gear_follow; show_gear follows the Floor)
        self.names = {}                                          # names over the copy's own (nam_catalog.names_overlay)
        self.on_action = on_action
        self.trace = trace or (lambda value: None)
        self.process_factory = process_factory
        self.exe = exe
        self.process = None
        self.on = False
        self.on_ready = None          # called once when the page next reports ready (the launcher's switch, S3)
        self.on_shown = None          # called once when the pane's window is first shown over HX Edit (the start-up cover, J4)
        self.window = None
        self.bounds = None
        self.raised = True            # the pane above HX Edit's other child windows (set_raise)
        self.state = None
        self.names_seen = None        # HX Edit's Presets list as last read in full (_keep_names)
        self.page_ready = False
        self.failed = None
        self.queue = Queue()
        self.closed = Event()
        self._catalog = None
        self._pictures = {}
        self.boxes = None                                # picture_boxes, once measured (measure_pictures)
        self._measuring = False
        self.dsp = None
        self.look = look_view(self.settings)             # the defaults and every preset's look (show_look after a change)
        self.floor = None                                # floor_view: Floor look's Art packs (show_floor)
        self.store = {}                                  # the capture store as the library sees it (show_store)
        self.worker = Thread(target=self._run, daemon=True)
        self.worker.start()

    def catalog(self):
        if self._catalog is None:
            self._catalog = catalog(self.resources, self.settings, self.shown, self.names)
        return self._catalog

    def measure_pictures(self):
        """The gear pictures' outlines (picture_boxes), measured once on a thread of their own (about 9 ms a new
        picture), then sent to the page: the Workbench's Larger gear pictures cuts each picture to its gear with them."""
        if self._measuring or self.boxes is not None:
            return
        self._measuring = True

        def run():
            try:
                found = picture_boxes(art_folders(self.resources, self.settings, self.shown), user_data.folder() / BOXES_FILE)
            except Exception as error:
                self.trace({'type': 'focusView', 'event': 'boxes-failed', 'error': str(error)[:200]})
                found = {}
            self.queue.put(('boxes', found))
        Thread(target=run, daemon=True).start()

    def show_gear(self, shown, names=None):
        """The gear as HX Edit now shows it (gear_follow: the Floor's names and pictures): the catalog again, drawn at once.
        names: {symbol: name} over the copy's own (nam_catalog.names_overlay)."""
        self.queue.put(('gear', (dict(shown) if isinstance(shown, dict) else None, dict(names) if isinstance(names, dict) else {})))

    def frida_options(self):
        # (focusLiteStore: a Floor whose store holds its Lite captures, STORE_CAPTURES, set as soon as the Floor answered,
        # before HX Edit starts: focus_view.js then takes a capture's store number up to 128; absent on every other Floor)
        return {**frida_options(self.catalog()['models']), 'focusWriteNotify': write_notify(self.settings),
                'focusLoads': model_loads(self.resources), **({'focusLiteStore': True} if STORE_CAPTURES['lite'] else {})}

    def receive(self, value):
        """A message from focus_view.js. True when it was one of this pane's."""
        kind = value.get('type')
        if kind == 'focusBounds':
            self.queue.put(('bounds', (value.get('window'), value.get('bounds'))))
        elif kind == 'focusState':
            self.queue.put(('state', value.get('state')))
        elif kind == 'dspLoad':                          # the DSP meter's figures (dsp_meter.js), for the pane's own meters
            self.queue.put(('dsp', list(value.get('dsp') or [None, None])[:2]))
        elif kind == 'focusPreset':                      # focus_view.js is ready for the preset the page chose
            self.queue.put(('load', value.get('number')))
        elif kind == 'dspNotice':                        # a refusal the DSP meter would show: it is hidden under the pane
            if not self.on:
                return False
            self.notice(value.get('text'))
        else:
            return False
        return True

    def show_floor(self, state):
        """Floor look's Art packs and its one line (floor_send.FloorActions.state) for the page (floor_packs.js)."""
        self.queue.put(('floor', floor_view(state)))

    def show_look(self, settings=None):
        """The looks as settings.json has them now, to the page (after a change here or on the Floor look page)."""
        self.queue.put(('look', look_view(settings)))

    def changed_look(self, value, settings=None):
        """The page's Change look request as the settings.json keys to save ({}: refused): look_change, for the preset
        HX Edit has loaded and with only the scenes, pictures and models this editor has. With the Floor tools of look
        sync (floor_send.drafts_on) a preset's own look is a draft until the preset is saved (draft_change)."""
        import floor_send
        state = self.state if isinstance(self.state, dict) else {}
        found = self.catalog()
        change = draft_change if floor_send.drafts_on(settings) else look_change
        return change(settings, value, state.get('preset'), found['scenes'], found['pictures'], found['models'])

    def notice(self, text):
        """A line for the page to show for a moment (something asked for in the pane did not happen)."""
        if isinstance(text, str) and text.strip():
            self.queue.put(('notice', text.strip()[:200]))

    def set_on(self, on):
        self.queue.put(('on', bool(on)))

    def set_raise(self, on):
        """Whether the pane keeps itself above HX Edit's other child windows (False while a tool's window is placed over
        the Workbench's lower panel)."""
        self.queue.put(('raise', bool(on)))

    def with_pictures(self, state):
        """The state with a picture for every capture: its own when it has one of the pack's, else the one the library
        picks from its name and gear (capture_icons.pick), as the NAM tab and the chain do."""
        captures = state.get('captures') if isinstance(state, dict) else None
        if not isinstance(captures, list):
            return state
        known = set(capture_icons.known_icons())
        for capture in captures:
            if not isinstance(capture, dict) or capture.get('icon') in known:
                continue
            key = (str(capture.get('name') or ''), str(capture.get('gear') or ''))
            if key not in self._pictures:
                try:
                    self._pictures[key] = capture_icons.pick(key[0], key[1] or None)
                except (OSError, ValueError, KeyError, IndexError):
                    self._pictures[key] = ''
            capture['icon'] = self._pictures[key]
        return state

    def _block(self, value):
        state = self.state if isinstance(self.state, dict) else {}
        if not isinstance(value, dict):
            return None
        return next((b for b in state.get('blocks') or [] if isinstance(b, dict) and b.get('dsp') == value.get('dsp')
                     and b.get('id') == value.get('id')), None)

    def checked_snapshot(self, value):
        """The page's request to recall a snapshot, as the command for focus_view.js, or None: one of the preset's
        snapshots, by its place (0 = snapshot 1)."""
        state = self.state if isinstance(self.state, dict) else {}
        count = len(state.get('snapshots') or [])
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < min(count, 8):
            return None
        return {'action': 'snapshot', 'index': value}

    NAME = re.compile(r'[\x20-\x7e]{1,10}')

    def checked_rename(self, value):
        """The Workbench's name box, as the command for focus_view.js, or None. Only a snapshot of the loaded preset,
        renamed in the edit buffer ({what: 'snapshot', index, name}: the Floor's 10 printable characters, not the name
        it has now). A preset's own name ({what: 'preset', ...}): HX Edit renames a preset only on the Floor's stored
        copy (its Librarian, "rename preset"), never in the edit buffer, so the page keeps it pending and asks for it
        right after HX Edit's own Save (_checked_preset_rename)."""
        state = self.state if isinstance(self.state, dict) else {}
        names = state.get('snapshots') or []
        if isinstance(value, dict) and value.get('what') == 'preset':
            return self._checked_preset_rename(state, value)
        if not isinstance(value, dict) or value.get('what') != 'snapshot':
            return None
        index, name = value.get('index'), value.get('name')
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < min(len(names), 8):
            return None
        if not isinstance(name, str) or not self.NAME.fullmatch(name) or name != name.rstrip() or name == names[index]:
            return None
        return {'action': 'rename', 'what': 'snapshot', 'index': index, 'name': name}

    SNAPSHOT_COLORS = 12                 # HX Edit's snapshot colours: 0 Auto, 1 White ... 10 Pink, 11 Off (footswitchLED)

    def checked_snapshot_color(self, value):
        """The Workbench's colour list on a snapshot's button, as the command for focus_view.js, or None: a snapshot of
        the loaded preset ({index, color}) and one of HX Edit's snapshot colours (its place in footswitchLED, 0 Auto),
        not the one it has now. Only where the reading found a colour there (state snapshotColors)."""
        state = self.state if isinstance(self.state, dict) else {}
        names, colors = state.get('snapshots') or [], state.get('snapshotColors') or []
        if not isinstance(value, dict):
            return None
        index, color = value.get('index'), value.get('color')
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < min(len(names), len(colors), 8):
            return None
        now = colors[index]
        if isinstance(now, bool) or not isinstance(now, int):
            return None
        if isinstance(color, bool) or not isinstance(color, int) or not 0 <= color < self.SNAPSHOT_COLORS or color == now:
            return None
        return {'action': 'snapColor', 'index': index, 'color': color}

    PRESET_NAME = re.compile(r'[\x20-\x7e]{1,16}')

    def _checked_preset_rename(self, state, value):
        # The Workbench's pending preset name (Nick, 2026-11-24: "rename at the next Save"), asked right after HX Edit's
        # own Save: {what: 'preset', setlist, number, name}. Only the loaded preset (the one just saved), only a name the
        # Floor keeps (16 printable characters, no space at its end) that differs from its name now, and only when the
        # script says it can (state "presetRenameReady": its guards held, HX Edit's Librarian model is there).
        preset = state.get('preset') if isinstance(state.get('preset'), dict) else {}
        setlist, number, name = value.get('setlist'), value.get('number'), value.get('name')
        if state.get('presetRenameReady') is not True:
            return None
        if any(isinstance(n, bool) or not isinstance(n, int) for n in (setlist, number)):
            return None
        if (setlist, number) != (preset.get('setlist'), preset.get('number')) or not 0 <= setlist <= 7 or not 0 <= number <= 127:
            return None
        if not isinstance(name, str) or not self.PRESET_NAME.fullmatch(name) or name != name.rstrip() or name == preset.get('name'):
            return None
        return {'action': 'presetRename', 'setlist': setlist, 'number': number, 'name': name}

    def checked_preset(self, value):
        """The page's request for another preset of the loaded setlist, as the command for focus_view.js, or None:
        'previous' or 'next' of the loaded one (around the ends, as the Floor's own footswitches), or a preset's
        number from the list the page was given."""
        state = self.state if isinstance(self.state, dict) else {}
        preset = state.get('preset') if isinstance(state.get('preset'), dict) else {}
        now = preset.get('number')
        if isinstance(now, bool) or not isinstance(now, int) or not 0 <= now <= 127:
            return None
        if value == 'previous':
            number = (now - 1) % 128
        elif value == 'next':
            number = (now + 1) % 128
        elif isinstance(value, int) and not isinstance(value, bool) and (isinstance(state.get('presets'), list) or state.get('looking')):
            # (while the Workbench looks at another setlist, HX Edit's list shows that one and the loaded setlist's
            # names are not read: a number of the loaded setlist is then one of the Floor's 128)
            number = value
            count = len(state['presets']) if isinstance(state.get('presets'), list) else 128
            if not 0 <= number < count or number > 127 or number == now:
                return None
        elif isinstance(value, dict):
            # The Workbench's setlists (Batch 3): {setlist, number}. Of the loaded setlist: as a number. Of another:
            # only the one HX Edit's list shows now, the Workbench having looked at it (state "looking", read): loaded as
            # a double-click in that list loads it (setlists.js), never by guessing at what the Floor has.
            setlist, number = value.get('setlist'), value.get('number')
            if any(isinstance(n, bool) or not isinstance(n, int) for n in (setlist, number)) or not 0 <= number <= 127:
                return None
            if setlist == preset.get('setlist'):
                return self.checked_preset(number)
            looking = state.get('looking') if isinstance(state.get('looking'), dict) else {}
            names = looking.get('names') if looking.get('state') == 'ok' and looking.get('setlist') == setlist else None
            if not 0 <= setlist <= 7 or not isinstance(names, list) or number >= len(names):
                return None
            return {'action': 'presetIn', 'setlist': setlist, 'number': number}
        else:
            return None
        return {'action': 'preset', 'number': number}

    def checked_look(self, value):
        """The Workbench's look at another setlist ({setlist}), as the command for focus_view.js, or None: one of the
        setlists HX Edit's chooser lists (state "setlists"). Looking loads nothing: HX Edit's list is asked for that
        setlist's names (the Librarian's "get preset names"), as its own chooser does."""
        state = self.state if isinstance(self.state, dict) else {}
        lists = state.get('setlists') if isinstance(state.get('setlists'), dict) else {}
        names = lists.get('names') if isinstance(lists.get('names'), list) else []
        setlist = value.get('setlist') if isinstance(value, dict) else None
        if isinstance(setlist, bool) or not isinstance(setlist, int) or not 0 <= setlist < min(len(names), 8):
            return None
        return {'action': 'look', 'setlist': setlist}

    def checked_model(self, value):
        """The page's request to change a block's model, as the command for focus_view.js, or None: only a block
        of the chain (not an input, an output, the split or the join), and only a model HX Edit's picker offers."""
        block = self._block(value)
        symbol = value.get('symbol') if isinstance(value, dict) else None
        cab = self._cab(value)
        flags = self._picked(value, symbol, cab)
        if not block or not str(block.get('id', '')).startswith('block') or not isinstance(symbol, str) or cab is None \
                or flags is None:
            return None
        # (the same model is still a change when the picker's flag makes it the other kind: a mono block from a Stereo
        # tile, a stereo one from a Mono tile; a Dual or Dual Legacy cab's kind is not read, so its pick is always asked)
        same = symbol == block.get('model') and cab == bool(block.get('cab')) and flags not in (0x100, 0x200) \
            and (flags == 0x300) == bool(block.get('stereo'))
        if symbol not in self._offered(cab) or same:
            return None
        if self._full_refused(block['dsp'], block=block, becomes=symbol):
            return None
        command = {'action': 'model', 'dsp': block['dsp'], 'id': block['id'], 'symbol': symbol}
        if flags:
            return {**command, 'flags': flags}
        return {**command, 'cab': True} if cab else command

    @staticmethod
    def _cab(value):
        """Whether a request asks for an amp with its cab (an Amp+Cab row: cab true), False when it does not say, None
        when what it says is not that."""
        cab = value.get('cab', False) if isinstance(value, dict) else False
        return cab if isinstance(cab, bool) else None

    def _offered(self, cab=False):
        """The models HX Edit's picker offers (cab: the amps of its Amp+Cab category)."""
        return {s for group in self.catalog()['lists'] if not cab or group.get('cab')
                for folder in group['folders'] for s in folder['models']}

    def _picked(self, value, symbol, cab, slot=None):
        """A request's picker flag: 0 when it names none, the flag when a folder offers the model with it, else None
        (not one of PICKER_FLAGS, with a cab or a capture, or a model no folder with that flag offers)."""
        flags = value.get('flags', 0) if isinstance(value, dict) else 0
        if not isinstance(flags, int) or isinstance(flags, bool):
            return None
        if flags == 0:
            return 0
        if flags not in PICKER_FLAGS or cab or not isinstance(symbol, str) or slot is not None:
            return None
        offered = any(folder.get('flags') == flags and symbol in folder['models']
                      for group in self.catalog()['lists'] for folder in group['folders'])
        return flags if offered else None

    # The NAM block each version of a capture plays in (floor_lite_store.VARIANT_BLOCKS, the Full left out; the pages'
    # copies, workbench_layout WORKBENCH_VERSION_ENGINES and nam_view LITE_DROP_BLOCKS, are pinned to it by the tests)
    VERSION_ENGINES = {variant: block for variant, block in floor_lite_store.VARIANT_BLOCKS.items() if variant != 'full'}

    def _capture_engine(self, slot, engine, plays=None):
        """The NAM engine a capture's slot is put on the chain with, or None when the pair is not one the page was shown:
        the original's slot (state.captures) on NAM A2 Lite, or a version's verified slot (state.versionCaptures) on
        that version's block, when this HX Edit has it. engine None: an older page's request, the original's slot."""
        state = self.state if isinstance(self.state, dict) else {}
        if STORE_CAPTURES['lite']:              # a Lite-store Floor: a store number of a variant the block plays
            stored = STORE_CAPTURES['list'] or ()                     # (not read yet: nothing)
            from floor_store_contract import BLOCK_VARIANTS
            block = engine or self.VERSION_ENGINES['original']
            if (isinstance(slot, bool) or not isinstance(slot, int) or block not in BLOCK_VARIANTS
                    or (engine is not None and engine not in self.catalog()['models'])):
                return None
            if STORE_CAPTURES.get('versions') is not None or STORE_CAPTURES.get('versionFloor'):
                # (a version Floor: the Floor's rule, a block's Model only an amp that has the block's version,
                # amp_version_rule; never the lighter version a bigger block could play. plays: the block the capture
                # ends on, as focus_view.js takes it; not read: refused, said)
                import amp_version_rule
                variant = self._variant(plays or block)
                table = rule_table()
                if table is None:
                    self.notice(self.SNAP_NOT_READ)
                    return None
                if amp_version_rule.may_use(table, slot, variant):
                    return engine or False
                if amp_version_rule.holds(table, slot):
                    self.notice(self.RULE_NO_VERSION.format(n=slot, name=amp_version_rule.name_of(variant)))
                return None
            return (engine or False) if slot in {i for i, v in stored if v in BLOCK_VARIANTS[block]} else None
        if isinstance(slot, bool) or not isinstance(slot, int) or not 1 <= slot <= 127:
            return None
        if engine is None or engine == self.VERSION_ENGINES['original']:
            on_floor = {c.get('slot') for c in state.get('captures') or [] if isinstance(c, dict)}
            return (engine or False) if slot in on_floor else None
        if engine not in self.VERSION_ENGINES.values() or engine not in self.catalog()['models']:
            return None
        if engine == self.VERSION_ENGINES['pedal'] and STORE_CAPTURES['pedal']:
            return None                         # (a Pedal-only store: that block's Model is a store number, not slot N)
        held = {(v.get('slot'), self.VERSION_ENGINES.get(v.get('version'))) for v in state.get('versionCaptures') or []
                if isinstance(v, dict)}
        return engine if (slot, engine) in held else None

    def checked_capture(self, value):
        """The page's request to put a capture on a block, or None: a capture that is on the Floor (by its slot), on a
        block of the chain. A NAM block changes capture; another block becomes a NAM block with that capture.
        engine (leftovers 2026-12-04): the NAM block the capture's version plays in (_capture_engine); the block is
        changed to it first when it is another (as Load on Floor does for a version)."""
        block = self._block(value)
        slot = value.get('slot') if isinstance(value, dict) else None
        asked = value.get('engine') if isinstance(value, dict) else None
        if not block or not str(block.get('id', '')).startswith('block'):
            return None
        # (the block it ends as, as focus_view.js takes a capture: the engine named, else a NAM block's own, else A2 Lite)
        model = block.get('model')
        plays = asked if isinstance(asked, str) and asked in NAM_ENGINES else model if model in NAM_ENGINES else LITE_KIND[0]
        if model in VERSION_KINDS and plays in VERSION_KINDS and plays != model and self._version_floor():
            # (a capture never switches a NAM Lite block's version: the Version row does, keeping every snapshot's amp)
            self.notice(self.CAPTURE_KEEPS_VERSION.format(name=self.VERSION_NAMES[self._variant(model)]))
            return None
        engine = self._capture_engine(slot, asked, plays)
        if engine is None:
            return None
        if model in NAM_ENGINES + (FULL_MODEL,) and plays != model and not self._rule_lets(block, plays, slot):
            return None             # (a capture that changes a NAM block's type is a version change: the Floor's rule)
        if self._full_refused(block['dsp'], block=block, becomes=engine or (None if block.get('model') in LITE_KIND else LITE_KIND[0])):
            return None
        if engine is False and STORE_CAPTURES['pedal'] and block.get('model') == self.VERSION_ENGINES['pedal']:
            return None                 # (a Pedal-only store: a NAM Pedal block's Model is a store number, not IR slot N)
        command = {'action': 'capture', 'dsp': block['dsp'], 'id': block['id'], 'slot': slot}
        return {**command, 'engine': engine} if engine else command

    CAPTURE_KEEPS_VERSION = ('A capture keeps this block\u2019s version ({name}). Switch the version with the Version row, '
                             'which keeps every snapshot\u2019s amp. Nothing was changed.')

    @staticmethod
    def _version_floor():
        return STORE_CAPTURES.get('versions') is not None or bool(STORE_CAPTURES.get('versionFloor'))

    def _rule_lets(self, block, model, number):
        """Whether the Floor's version rule lets this NAM block become `model` playing `number` now (a capture that
        names another engine): as checked_version, with the number as the playing snapshot's amp; said when not. Only on
        a version Floor; elsewhere the older checks stand."""
        if not self._version_floor():
            return True
        import amp_version_rule
        facts = self.rule_facts(block)
        if facts is None:
            self.notice(self.ASSIGN_NOT_READ)
            return False
        if facts['per_snapshot'] and model == FULL_MODEL:
            self.notice(self.SNAP_FULL_VERSION)
            return False
        check = amp_version_rule.version_check(self._variant(model), table=rule_table(), **dict(facts, live=number))
        if not check['ok']:
            self.notice(check['text'] + ('' if check['text'].endswith('.') else '. Nothing was changed.'))
        return check['ok']

    # Why a Version switch is not made (checked_version), as the page's row says it
    VERSION_NOT_READ = 'The Floor\u2019s numbers are not read yet, so the version could not be switched. Nothing was changed.'
    VERSION_NOT_THERE = 'The {name} version is not at number {n} on the Floor. Nothing was changed.'
    VERSION_NAMES = {'original': 'A2 Lite', 'light16': 'Lite 16', 'light14': 'Lite 14', 'pedal': 'Pedal', 'full': 'Full'}

    def checked_version(self, value):
        """The Workbench's Version row (amp_send.js): a NAM block of the chain switched to another version of the amp at
        its number, the number kept and the type changed (the same change the Floor's knob makes), as the command for
        focus_view.js: a capture swap whose knobs are kept in the same undo step (keep, target_binding setModelCapture).
        Only on a Floor whose store keeps every version at a number (set_version_captures from its SUMMARY), only to a
        version that is whole at that number (or the number's v0.10.0 file n of that kind), on a block HX Edit has, and
        within the NAM A2 Full's rules. None (and the reason said, where there is one) for anything else."""
        from floor_store_contract import BLOCK_VARIANTS
        import floor_lite_store
        versions = STORE_CAPTURES.get('versions')
        block = self._block(value)
        if not isinstance(value, dict) or not block or not re.fullmatch(r'block\d{1,2}', str(block.get('id', ''))):
            return None
        engine, slot, model = value.get('engine'), value.get('slot'), block.get('model')
        variant = {b: v for v, b in floor_lite_store.VARIANT_BLOCKS.items()}.get(engine)
        if (variant is None or model not in BLOCK_VARIANTS or engine == model or isinstance(slot, bool)
                or not isinstance(slot, int) or not 1 <= slot <= 128 or engine not in (self.catalog().get('models') or {})):
            return None
        number = block.get('fullModel') if model == FULL_MODEL else block.get('slot')
        if number != slot:
            return None                 # (the number stays: a block on another number is not this switch)
        if versions is None:
            self.notice(self.VERSION_NOT_READ)
            return None
        # The Floor's rule (amp_version_rule, the owner's decisions 2 and 3): every snapshot's amp (all eight) and the min /
        # max amps of the Model on EXP 1, EXP 2 or a footswitch must have the version; a NAM A2 Full holds one amp only
        if self._full_refused(block['dsp'], block=block, becomes=engine):
            return None                 # (the Full's place and company first: they do not depend on the snapshots)
        facts = self.rule_facts(block)
        if facts is None:
            self.notice(self.ASSIGN_NOT_READ)
            return None
        if facts['per_snapshot'] and engine == FULL_MODEL:
            self.notice(self.SNAP_FULL_VERSION)
            return None
        import amp_version_rule
        check = amp_version_rule.version_check(variant, table=rule_table(), **facts)
        if not check['ok']:
            self.notice(check['text'] + ('' if check['text'].endswith('.') else '. Nothing was changed.'))
            return None
        return {'action': 'capture', 'dsp': block['dsp'], 'id': block['id'], 'slot': slot, 'engine': engine, 'keep': True}

    # Amp per snapshot (snapshot_amps.js, docs/AMP-SEND.md "Amp per snapshot")
    SNAPSHOTS = 19                       # the controller number of Snapshots (CONTROLLERS)
    SNAP_FULL = 'A NAM A2 Full holds one amp at a time, so its amp cannot change per snapshot. Nothing was changed.'
    SNAP_FULL_VERSION = 'Turn Amp per snapshot off first: a NAM A2 Full holds one amp at a time. Nothing was changed.'
    SNAP_VERSION_MISSING = 'The {name} version is not on the Floor for number {numbers}. Nothing was changed.'
    SNAP_NOT_READ = 'The Floor\u2019s numbers are not read yet, so the amp could not be set. Nothing was changed.'
    SNAP_NOT_THERE = 'Number {n} has no {name} on the Floor. Nothing was changed.'
    TOKEN = re.compile(r'[A-Za-z0-9-]{1,24}')

    def _assign_of(self, block):
        """The assignments the last reading has for this block (state.assign), or None."""
        state = self.state if isinstance(self.state, dict) else {}
        assign = state.get('assign') if isinstance(state.get('assign'), dict) else None
        if not assign or (assign.get('dsp'), assign.get('id')) != (block.get('dsp'), block.get('id')):
            return None
        return assign

    RULE_NO_VERSION = 'Number {n} has no {name}. Nothing was changed.'
    ASSIGN_NOT_READ = 'This block\u2019s snapshots are not read yet, so the version could not be switched. Nothing was changed.'

    def rule_facts(self, block):
        """What the version rule needs of a block (amp_version_rule.version_check), as the last reading has it: the eight
        snapshots' saved amps (state.assign; None where not read), whether Snapshots move the Model, the snapshot being
        played and the block's amp now, Snapshot Edits, and the Model's controller with its min / max."""
        state = self.state if isinstance(self.state, dict) else {}
        assign = self._assign_of(block)
        if assign is None:
            return None                 # (this block's snapshots and controllers not read: nothing is judged)
        model = (assign.get('controls') or {}).get('Index') or {}
        amps = [((s or {}).get('values') or {}).get('Index') for s in (assign.get('snapshots') or [])[:8]]
        playing = state.get('snapshot')
        live = block.get('fullModel') if block.get('model') == FULL_MODEL else block.get('slot')
        # (the Model's EXP / footswitch ends: amp numbers in HX Edit's reading, on its catalog range)
        import amp_version_rule
        index = next((p for p in (self.catalog()['models'].get(block.get('model')) or {}).get('params') or []
                      if p.get('id') == 'Index'), {})
        controllers = amp_version_rule.controllers_of(model, index.get('min'), index.get('max'))
        return {'amps': amps, 'per_snapshot': model.get('controller') == self.SNAPSHOTS,
                'playing': playing if isinstance(playing, int) and not isinstance(playing, bool) else None,
                'live': live, 'snapshot_edits': SNAPSHOT_EDITS['value'], 'controllers': controllers}

    def _snapshot_numbers(self, block):
        """The amps (numbers) a NAM block plays in the preset's snapshots when its Model (Index) is snapshot-controlled,
        as the last reading has them (state.assign); an empty set when it is not, or not read."""
        assign = self._assign_of(block)
        state = self.state if isinstance(self.state, dict) else {}
        if not assign or ((assign.get('controls') or {}).get('Index') or {}).get('controller') != self.SNAPSHOTS:
            return set()
        count = min(len(state.get('snapshots') or []), 8)
        found = set()
        for snapshot in (assign.get('snapshots') or [])[:count]:
            number = ((snapshot or {}).get('values') or {}).get('Index')
            if isinstance(number, float) and number.is_integer():
                number = int(number)
            if isinstance(number, int) and not isinstance(number, bool):
                found.add(number)
        return found

    def _number_plays(self, number, model):
        """Whether a number holds, whole on the Floor, a version a NAM block of this model plays (the last SUMMARY, or a
        v0.10.0 copy of that kind at file n). None when the numbers are not read."""
        import floor_lite_store
        if STORE_CAPTURES.get('versions') is None:
            return None
        variant = {b: v for v, b in floor_lite_store.VARIANT_BLOCKS.items()}.get(model)
        # (the Floor's rule, amp_version_rule: the number holds this block's own version, in its version places or as a
        # v0.10.0 copy at file n; never a lighter version a bigger block could play)
        import amp_version_rule
        return variant is not None and amp_version_rule.may_use(rule_table(), number, variant)

    def checked_snap_job(self, value):
        """Amp per snapshot (snapshot_amps.js): values of the selected block written into some of its snapshots, as the
        command for focus_view.js (focusSnapJobStep: each snapshot recalled, written, the next; back: the snapshot that was
        on comes back), or None. controllers {key: 0 | 19}: a control's controller set first (Snapshots or None). A step's
        values: the Model (Index) of a NAM Lite, Lite 16, Lite 14 or Pedal block, a number that holds the version that
        block plays (never a NAM A2 Full: said); any other control only where snapshots move it (Snapshots, after the
        job's own controllers), checked as a knob's value is (checked_set); the block's on/off. The Model in another
        snapshot than the one on only while snapshots move it. Nothing else is ever written."""
        state = self.state if isinstance(self.state, dict) else {}
        block = self._block(value)
        if not isinstance(value, dict) or not block or not re.fullmatch(r'block\d{1,2}', str(block.get('id', ''))):
            return None
        selected = state.get('selected') or {}
        assign = self._assign_of(block)
        if (block.get('dsp'), block.get('id')) != (selected.get('dsp'), selected.get('id')) or assign is None:
            return None
        token, back = value.get('token'), value.get('back', False)
        if not isinstance(token, str) or not self.TOKEN.fullmatch(token) or not isinstance(back, bool):
            return None
        model = block.get('model')
        params = {p.get('id') for p in (self.catalog()['models'].get(model) or {}).get('params') or []}
        controllers = value.get('controllers', {})
        if not isinstance(controllers, dict) or len(controllers) > 16:
            return None
        for key, code in controllers.items():
            if key not in params or isinstance(code, bool) or code not in (0, self.SNAPSHOTS):
                return None
        touches_model = 'Index' in controllers or any(isinstance(s, dict) and isinstance(s.get('values'), dict) and 'Index' in s['values']
                                                      for s in value.get('steps') or [] if isinstance(value.get('steps'), list))
        if touches_model and model == FULL_MODEL:
            self.notice(self.SNAP_FULL)
            return None
        if touches_model and model not in NAM_ENGINES:
            return None
        now = (assign.get('controls') or {})
        after = {key: controllers.get(key, (now.get(key) or {}).get('controller')) for key in params}
        steps, count, seen = value.get('steps'), min(len(state.get('snapshots') or []), 8), set()
        if not isinstance(steps, list) or len(steps) > 8:
            return None
        checked_steps = []
        for step in steps:
            snapshot = step.get('snapshot') if isinstance(step, dict) else None
            values = step.get('values') if isinstance(step, dict) else None
            if isinstance(snapshot, bool) or not isinstance(snapshot, int) or not 0 <= snapshot < count or snapshot in seen:
                return None
            if not isinstance(values, dict) or not 1 <= len(values) <= 16:
                return None
            seen.add(snapshot)
            kept = {}
            for key, new in values.items():
                if key == 'Index':
                    if isinstance(new, bool) or not isinstance(new, int) or not 1 <= new <= 128:
                        return None
                    if after.get('Index') != self.SNAPSHOTS and snapshot != state.get('snapshot'):
                        return None                 # (one amp for every snapshot: only the snapshot that is on)
                    plays = self._number_plays(new, model)
                    if plays is None:
                        self.notice(self.SNAP_NOT_READ)
                        return None
                    if not plays:
                        self.notice(self.SNAP_NOT_THERE.format(n=new, name=self.VERSION_NAMES.get(self._variant(model), 'version')))
                        return None
                    kept[key] = new
                elif key == '@enabled':
                    checked = self.checked_set({'dsp': block['dsp'], 'id': block['id'], 'key': key, 'value': new, 'phase': 'single'})
                    if not checked:
                        return None
                    kept[key] = checked['value']
                else:
                    if after.get(key) != self.SNAPSHOTS:
                        return None                 # (a value the same in every snapshot is never rewritten here)
                    checked = self.checked_set({'dsp': block['dsp'], 'id': block['id'], 'key': key, 'value': new, 'phase': 'single'})
                    if not checked:
                        return None
                    kept[key] = checked['value']
            checked_steps.append({'snapshot': snapshot, 'values': kept})
        if not checked_steps and not controllers:
            return None
        return {'action': 'snapJob', 'dsp': block['dsp'], 'id': block['id'], 'token': token, 'controllers': dict(controllers),
                'steps': checked_steps, 'back': back}

    @staticmethod
    def _variant(model):
        import floor_lite_store
        return {b: v for v, b in floor_lite_store.VARIANT_BLOCKS.items()}.get(model)

    def _empty(self, dsp, lane, place):
        """Whether a place of a path's lane is empty in the state the page was shown."""
        state = self.state if isinstance(self.state, dict) else {}
        return not any(isinstance(b, dict) and b.get('dsp') == dsp and str(b.get('id', '')).startswith('block')
                       and b.get('position') == place and b.get('path') == lane for b in state.get('blocks') or [])

    @staticmethod
    def _cell(value):
        """(dsp, lane, place) of a request, or None: a path, its lane A or B, one of its eight places."""
        if not isinstance(value, dict):
            return None
        found = tuple(value.get(key) for key in ('dsp', 'lane', 'place'))
        if any(isinstance(x, bool) or not isinstance(x, int) for x in found):
            return None
        dsp, lane, place = found
        return found if dsp in (0, 1) and lane in (0, 1) and 0 <= place <= 7 else None

    def checked_add(self, value):
        """The Workbench's request to add a block on an empty place, as the command for focus_view.js, or None: a model
        HX Edit's picker offers, or a capture that is on the Floor (a NAM block with that capture)."""
        where = self._cell(value)
        if not where or not self._empty(*where):
            return None
        if where[0] == 1 and self._full_locked():
            self.notice(FULL_LOCK_SAYS)
            return None
        command = {'action': 'add', 'dsp': where[0], 'lane': where[1], 'place': where[2]}
        symbol, slot, cab = value.get('symbol'), value.get('slot'), self._cab(value)
        if cab is None or (cab and (not isinstance(symbol, str) or slot is not None)):
            return None
        # (flags: the picker's flag for the folder the model was picked in, as HX Edit's own picker adds it; issue #86)
        flags = self._picked(value, symbol, cab, slot)
        if flags is None:
            return None
        if isinstance(symbol, str) and slot is None:
            if symbol not in self._offered(cab) or self._full_refused(where[0], becomes=symbol):
                return None
            if flags:
                return {**command, 'symbol': symbol, 'flags': flags}
            return {**command, 'symbol': symbol, 'cab': True} if cab else {**command, 'symbol': symbol}
        whole = not isinstance(slot, bool) and isinstance(slot, int) and 1 <= slot <= 127
        # (a Lite-store Floor: a capture's store number may be 128 too; _capture_engine checks it against the store's LIST)
        stored = STORE_CAPTURES['lite'] and not isinstance(slot, bool) and isinstance(slot, int) and 1 <= slot <= 128
        if symbol is None and (whole or stored):
            # (a capture: its original on NAM A2 Lite, or its default version on that version's block: _capture_engine)
            engine = self._capture_engine(slot, value.get('engine'))
            if engine is None or self._full_refused(where[0], becomes=engine or LITE_KIND[0]):
                return None
            return {**command, 'slot': slot, 'engine': engine} if engine else {**command, 'slot': slot}
        # a NAM A2 Full with a Full of the capture store as its Model (the Captures drawer, workbench_layout workbenchFullDrop)
        if symbol == FULL_MODEL and stored and (slot, 'full') in (STORE_CAPTURES['list'] or ()):
            if self._full_refused(where[0], becomes=symbol) or not self._full_fits(where[0], slot):
                return None
            return {**command, 'symbol': symbol, 'slot': slot}
        # an IR block with one of the Floor's plain IRs (the IRs drawer)
        if symbol == self.IR_BLOCK and whole and slot in self._plain_irs():
            return {**command, 'symbol': symbol, 'slot': slot}
        return None

    def _full_locked(self):
        """Whether path 2 is the NAM A2 Full's engine's (the page's workbenchFullLock): this HX Edit has the NAM Full and
        a NAM A2 Full block is on path 1. The Floor refuses another block on DSP 2 then (HX Edit's add gives -2)."""
        state = self.state if isinstance(self.state, dict) else {}
        return FULL_MODEL in (self.catalog().get('models') or {}) and any(
            isinstance(b, dict) and b.get('dsp') == 0 and re.fullmatch(r'block\d{1,2}', str(b.get('id', '')))
            and b.get('model') == FULL_MODEL for b in state.get('blocks') or [])

    def _full_fits(self, dsp, slot):
        """Whether a new NAM A2 Full block with store number slot as its Model may go on path dsp+1: path 1 only, on a Floor
        whose block picker offers the Full, slot a Full in the store's last LIST, no Full in the preset yet (the Floor
        holds one) and nothing on path 2 but the Full's engine (the Floor puts the engine there; it takes all of DSP 2)."""
        return (dsp == 0 and FULL_MODEL in self._offered() and (slot, 'full') in (STORE_CAPTURES['list'] or ())
                and self._full_room(dsp))

    def _full_room(self, dsp, block=None):
        """Whether a block on path dsp+1 may become a NAM A2 Full (block: the block changed, None: a new one): path 1
        only, no other Full in the preset (the Floor holds one) and nothing on path 2 but the Full's engine."""
        state = self.state if isinstance(self.state, dict) else {}
        chain = [b for b in state.get('blocks') or [] if isinstance(b, dict) and str(b.get('id', '')).startswith('block')
                 and not (block is not None and (b.get('dsp'), b.get('id')) == (block.get('dsp'), block.get('id')))]
        return (dsp == 0 and not any(b.get('model') == FULL_MODEL for b in chain)
                and not any(b.get('dsp') == 1 and b.get('model') != FULL_ENGINE for b in chain))

    def _full_beside(self, dsp, block, becomes):
        """Why a block on path dsp+1 may not become becomes beside a NAM A2 Full (BESIDE_FULL_SAYS), None when it may:
        block: the block changed (None: a new one). workbench_layout.js workbenchFullBeside, the same rules and words."""
        if dsp != 0 or (block is not None and block.get('model') == becomes):
            return None
        state = self.state if isinstance(self.state, dict) else {}
        others = [b for b in state.get('blocks') or [] if isinstance(b, dict) and b.get('dsp') == 0
                  and re.fullmatch(r'block\d{1,2}', str(b.get('id', ''))) and not (block is not None and b.get('id') == block.get('id'))]
        lites = [b for b in others if b.get('model') in LITE_KIND]
        if becomes == FULL_MODEL:
            if block is not None and block.get('model') == NAM_PEDAL:
                return BESIDE_FULL_SAYS['fullOwnPedal']
            if any(b.get('model') == NAM_PEDAL for b in lites):
                return BESIDE_FULL_SAYS['fullPedal']
            return BESIDE_FULL_SAYS['fullLites'] if len(lites) > 1 else None
        if becomes not in LITE_KIND or not any(b.get('model') == FULL_MODEL for b in others):
            return None
        if becomes == NAM_PEDAL:
            return BESIDE_FULL_SAYS['pedal']
        return BESIDE_FULL_SAYS['second'] if lites else None

    def _full_refused(self, dsp, *, block=None, becomes=None, remove=False):
        """The NAM A2 Full's rules, for every request that changes a block's model, adds, moves or removes a block (Focus
        Mode, the Workbench and its layouts alike): True, with the words shown, when the request breaks one. dsp: the
        path the block is (or goes) on; block: the block changed, moved or removed (None: a new one); becomes: the model
        it is changed to (None: it keeps its own). Only on a build with the NAM Full: every other build is unchanged.
        - the engine (HD2_AmpNAMEngine, path 2) is never changed or moved; it is removed only when no Full is on path 1
          (the Workbench's "Remove the unused engine")
        - nothing is added, changed or moved onto path 2 while a Full is on path 1 (_full_locked)
        - a block becomes a NAM A2 Full only on path 1, with path 2 empty and no other Full (_full_room)
        - beside a Full on path 1: one Lite, no NAM Pedal; a Full not beside a NAM Pedal or two Lites (_full_beside)"""
        if FULL_MODEL not in (self.catalog().get('models') or {}):
            return False
        words = None
        if block is not None and block.get('model') == FULL_ENGINE and (not remove or self._full_locked()):
            words = FULL_ENGINE_SAYS if self._full_locked() else FULL_ENGINE_LEFT_SAYS
        elif dsp == 1 and not remove and self._full_locked():
            words = FULL_LOCK_SAYS
        elif (becomes == FULL_MODEL and not (block is not None and block.get('model') == FULL_MODEL)
              and not self._full_room(dsp, block)):
            words = FULL_PLACE_SAYS
        elif becomes is not None:
            words = self._full_beside(dsp, block, becomes)
        if words:
            self.notice(words)
        return bool(words)

    # The IR block the IRs drawer adds (HX Edit's IR 1024, the one its IR list's drag puts in the chain), and the IR
    # models whose IR a drawer's IR may replace.
    IR_BLOCK = 'HD2_ImpulseResponse1024'
    IR_MODEL = re.compile(r'HD2_ImpulseResponse\d{3,4}[A-Za-z]*')

    def _plain_irs(self):
        state = self.state if isinstance(self.state, dict) else {}
        return {i.get('slot') for i in state.get('irs') or [] if isinstance(i, dict)}

    def cab_b_choices(self, block):
        """The cabs Cab B of a dual cab may be (#86): a Dual cab's from Cab's Dual folder, a Dual Legacy cab's from its
        Dual Legacy folder (the legacy cabs), as HX Edit's own picker offers them; [] for any other block."""
        if not isinstance(block, dict) or not isinstance(block.get('cabB'), dict):
            return []
        cab = next((group for group in self.catalog()['lists'] if group['name'] == 'Cab'), None)
        folders = {folder.get('flags'): folder['models'] for folder in (cab or {}).get('folders') or []}
        for flags in (0x200, 0x100):
            if block.get('model') in folders.get(flags, ()):
                return list(folders[flags])
        return []

    def checked_cab_b(self, value):
        """The page's request for another Cab B on a dual cab, as the command for focus_view.js ({action: cabModel,
        dsp, id: the block's cab group, symbol}), or None: a block with a Cab B, and a cab of its kind."""
        block = self._block(value)
        symbol = value.get('symbol') if isinstance(value, dict) else None
        if not block or not str(block.get('id', '')).startswith('block') or not isinstance(symbol, str):
            return None
        second = block.get('cabB')
        if not isinstance(second, dict) or not re.fullmatch(r'cab\d{1,2}', str(second.get('id', ''))) \
                or symbol == second.get('model') or symbol not in self.cab_b_choices(block):
            return None
        return {'action': 'cabModel', 'dsp': block['dsp'], 'id': second['id'], 'symbol': symbol}

    def checked_cab_tab(self, value):
        """The card's Cab A / Cab B tab of a dual cab, as the command for focus_view.js ({action: cabTab, dsp, id, tab: 0
        or 1}), or None: a block with a Cab B only. Classic's tabs and the Floor follow it (#86)."""
        block = self._block(value)
        tab = value.get('tab') if isinstance(value, dict) else None
        if not block or not str(block.get('id', '')).startswith('block') or not isinstance(block.get('cabB'), dict) \
                or isinstance(tab, bool) or tab not in (0, 1):
            return None
        return {'action': 'cabTab', 'dsp': block['dsp'], 'id': block['id'], 'tab': tab}

    def checked_ir(self, value):
        """The IRs drawer's request to put another of the Floor's plain IRs on an IR block, as the command for
        focus_view.js, or None: only an IR block of the chain, and only an IR the drawer was shown."""
        block = self._block(value)
        slot = value.get('slot') if isinstance(value, dict) else None
        if (not block or not str(block.get('id', '')).startswith('block') or not self.IR_MODEL.fullmatch(str(block.get('model', '')))
                or isinstance(slot, bool) or not isinstance(slot, int) or slot not in self._plain_irs() or slot == block.get('slot')):
            return None
        return {'action': 'ir', 'dsp': block['dsp'], 'id': block['id'], 'slot': slot}

    def checked_remove(self, value):
        """The Workbench's request to remove a block, or None: only a block of the chain the page was shown."""
        block = self._block(value)
        if not block or not str(block.get('id', '')).startswith('block'):
            return None
        if self._full_refused(block['dsp'], block=block, remove=True):
            return None
        return {'action': 'remove', 'dsp': block['dsp'], 'id': block['id']}

    def checked_move(self, value):
        """The Workbench's request to move a block to an empty place (lane A or B) of its own path, or of the other
        path ("to": that path's DSP), or None."""
        block = self._block(value)
        if not block or not str(block.get('id', '')).startswith('block'):
            return None
        to = value.get('to', block['dsp'])
        where = self._cell({**value, 'dsp': to}) if isinstance(to, int) and not isinstance(to, bool) else None
        if not where or not self._empty(*where) or (where[0] == block['dsp'] and (where[1], where[2]) == (block.get('path'), block.get('position'))):
            return None
        if self._full_refused(where[0], block=block):
            return None
        command = {'action': 'move', 'dsp': block['dsp'], 'id': block['id'], 'lane': where[1], 'place': where[2]}
        return {**command, 'to': to} if to != block['dsp'] else command

    def checked_split(self, value):
        """The Workbench's request to move the split or the mixer of a path with a lane B to another gap of lane A
        (0 = before place 1, 8 = after place 8), or None. Lane B's blocks stay between them: the split no later than
        the first of them, the mixer no earlier than after the last, and the split before the mixer."""
        node = self._block(value)
        place = value.get('place') if isinstance(value, dict) else None
        if (not node or node.get('id') not in ('split', 'join') or isinstance(place, bool) or not isinstance(place, int)
                or not 0 <= place <= 8 or place == node.get('position')):
            return None
        state = self.state if isinstance(self.state, dict) else {}
        dsp = node['dsp']
        lane_b = [b.get('position') for b in state.get('blocks') or [] if isinstance(b, dict) and b.get('dsp') == dsp
                  and str(b.get('id', '')).startswith('block') and b.get('path') == 1 and isinstance(b.get('position'), int)]
        topology = (state.get('topology') or [None, None])[dsp] if isinstance(state.get('topology'), list) else None
        if not lane_b and not (isinstance(topology, str) and 'B' in topology):
            return None                                                          # one lane: no split or mixer shown
        other = self._block({'dsp': dsp, 'id': 'join' if node['id'] == 'split' else 'split'})
        other_at = other.get('position') if other and isinstance(other.get('position'), int) else None
        if node['id'] == 'split':
            if (lane_b and place > min(lane_b)) or (other_at is not None and place >= other_at):
                return None
        elif (lane_b and place < max(lane_b) + 1) or (other_at is not None and place <= other_at):
            return None
        return {'action': 'moveSplit', 'dsp': dsp, 'id': node['id'], 'place': place}

    # The controllers the Bypass and controllers tab offers: HX Edit's own numbers, checked against its tab
    # (2026-11-22/23): 0 None (the assignment taken away), 1-3 EXP Pedal 1-3, 4 Variax Volume, 5 Variax Tone,
    # Footswitch n = n + 5 (HX Edit offers no Footswitch 6, 11, and nothing at 17), 18 MIDI CC, 19 Snapshots.
    CONTROLLERS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19)

    def checked_assign(self, value):
        """The Bypass and controllers tab's request, as the command for focus_view.js, or None: a block's footswitch
        (its number 1-12, LED colour 0-11 of HX Edit's list, a label of up to 16 plain characters, latching or
        momentary) or one of its controls' controller (EXP Pedal 1, EXP Pedal 2, Snapshots) and range (0-1; a capture's
        or an IR's number: that number)."""
        block = self._block(value)
        if not block or not isinstance(value, dict):
            return None
        field, new, key = value.get('field'), value.get('value'), value.get('key')
        command = {'action': 'assign', 'dsp': block['dsp'], 'id': block['id'], 'field': field}
        whole = isinstance(new, int) and not isinstance(new, bool)
        if field == 'fsIndex':
            return {**command, 'value': new} if whole and 1 <= new <= 12 else None
        if field == 'fsColor':
            return {**command, 'value': new} if whole and 0 <= new <= 11 else None
        if field == 'fsLabel':
            ok = isinstance(new, str) and len(new) <= 16 and all(32 <= ord(c) < 127 for c in new)
            return {**command, 'value': new} if ok else None
        if field == 'fsMomentary':
            return {**command, 'value': new} if isinstance(new, bool) else None
        if field == 'fsCc':                                                     # the bypass's MIDI In: 0 is Off
            return {**command, 'value': new} if whole and 0 <= new <= 127 else None
        model = self.catalog()['models'].get(block.get('model')) or {}
        if not isinstance(key, str) or key not in {p.get('id') for p in model.get('params') or []}:
            return None
        command['key'] = key
        if field == 'controller' and key == 'Index' and new == self.SNAPSHOTS and block.get('model') == FULL_MODEL:
            self.notice(self.SNAP_FULL)                 # (Amp per snapshot: a NAM A2 Full holds one amp at a time)
            return None
        if field == 'controller':
            return {**command, 'value': new} if whole and new in self.CONTROLLERS else None
        if field == 'cc':                                                       # a control's CC number on MIDI CC
            return {**command, 'value': new} if whole and 0 <= new <= 127 else None
        if field in ('min', 'max'):
            number = isinstance(new, (int, float)) and not isinstance(new, bool)
            if key == 'Index':                          # (a capture's or an IR's number: the ends are numbers, not 0-1)
                own = next((p for p in model.get('params') or [] if p.get('id') == key), {})
                return {**command, 'value': float(new)} if (whole or (number and float(new).is_integer())) and (
                    own.get('min') is not None and own.get('max') is not None and own['min'] <= new <= own['max']) else None
            return {**command, 'value': float(new)} if number and 0.0 <= new <= 1.0 else None
        return None

    def checked_snap_value(self, value):
        """The Snapshot values grid's request: a value of the selected block in one snapshot, or its on/off there, as
        the command for focus_view.js (which recalls that snapshot, writes, and recalls the one that was on), or None.
        Only a control that snapshots move (its controller is Snapshots, 19, as the tab read it) or the block's
        on/off, checked as a knob's value is (checked_set)."""
        state = self.state if isinstance(self.state, dict) else {}
        snapshot = value.get('snapshot') if isinstance(value, dict) else None
        count = min(len(state.get('snapshots') or []), 8)
        if isinstance(snapshot, bool) or not isinstance(snapshot, int) or not 0 <= snapshot < count:
            return None
        selected, assign = state.get('selected') or {}, state.get('assign') or {}
        if (value.get('dsp'), value.get('id')) != (selected.get('dsp'), selected.get('id')) or \
                (assign.get('dsp'), assign.get('id')) != (selected.get('dsp'), selected.get('id')):
            return None
        key = value.get('key')
        controls = assign.get('controls') if isinstance(assign.get('controls'), dict) else {}
        if key != '@enabled' and (controls.get(key) or {}).get('controller') != 19:
            return None
        checked = self.checked_set({'dsp': value.get('dsp'), 'id': value.get('id'), 'key': key, 'value': value.get('value'), 'phase': 'single'})
        if not checked:
            return None
        return {'action': 'snapValue', 'dsp': checked['dsp'], 'id': checked['id'], 'snapshot': snapshot, 'key': key, 'value': checked['value']}

    # The split's types, as HX Edit's panel offers them (Split > Split Y, Split A/B, Split Crossover, Split Dynamic).
    SPLIT_TYPES = ('HD2_AppDSPFlowSplitY', 'HD2_AppDSPFlowSplitAB', 'HD2_AppDSPFlowSplitXOver', 'HD2_AppDSPFlowSplitDyn')

    def checked_split_type(self, value):
        """The Workbench's request to change the split's type, as the command for focus_view.js, or None: only a split
        the page was shown, and only one of the four types HX Edit's panel offers, other than the one it has."""
        node = self._block(value)
        symbol = value.get('symbol') if isinstance(value, dict) else None
        if not node or node.get('id') != 'split' or symbol not in self.SPLIT_TYPES or symbol == node.get('model'):
            return None
        return {'action': 'splitType', 'dsp': node['dsp'], 'symbol': symbol}

    # An input's or an output's place in HX Edit's own lists (HelixControls.json input_type: 17 names, output_type: 13);
    # path 2's outputs cannot go to Path 2A / 2B / 2A+B (2, 3, 4). (R7)
    ROUTES = {'input': 17, 'output': 13}

    def checked_endpoint(self, value):
        """The Workbench's request to set where an input takes its signal or an output sends it ({dsp, id, value}: the
        number the preset keeps as @input / @output), or None: only an input or output that is there, a number of HX
        Edit's own list for it."""
        node = self._block(value)
        new = value.get('value') if isinstance(value, dict) else None
        if not node or node.get('id') not in ('inputA', 'inputB', 'outputA', 'outputB') or node.get('dsp') not in (0, 1):
            return None
        kind = 'input' if node['id'].startswith('input') else 'output'
        if isinstance(new, bool) or not isinstance(new, int) or not 0 <= new < self.ROUTES[kind]:
            return None
        if kind == 'output' and node['dsp'] == 1 and new in (2, 3, 4):
            return None
        return {'action': 'endpoint', 'dsp': node['dsp'], 'id': node['id'], 'key': '@' + kind, 'value': new}

    def checked_route(self, value):
        """The Workbench's request to give lane B its own input or output in place of the split or the mixer (HX Edit's
        "Create Input" / "Create Output"), or to put the split or the mixer back, or None: only what the path's shape
        (global @topology0/1) says is there. "SABJ" has both nodes, "ABJ" an input B, "SAB" an output B, "AB" both."""
        node = self._block(value)
        state = self.state if isinstance(self.state, dict) else {}
        topology = state.get('topology') if isinstance(state.get('topology'), list) else []
        if not node or node.get('id') not in ('split', 'join', 'inputB', 'outputB') or node.get('dsp') not in (0, 1):
            return None
        word = topology[node['dsp']] if len(topology) > node['dsp'] else None
        if not isinstance(word, str) or 'B' not in word:
            return None
        present = {'split': word.startswith('S'), 'join': word.endswith('J'),
                   'inputB': not word.startswith('S'), 'outputB': not word.endswith('J')}
        # HX Edit's way back ("Restore Split" / "Restore Merge", seen with the chain probe) adds the split or the mixer
        # again ("back"); a removal on input B / output B, or on the split again, is refused (-4, seen).
        if not present[node['id']]:
            return None
        if node['id'] in ('inputB', 'outputB'):
            return {'action': 'route', 'dsp': node['dsp'], 'id': 'split' if node['id'] == 'inputB' else 'join', 'back': True}
        return {'action': 'route', 'dsp': node['dsp'], 'id': node['id']}

    def checked_set(self, value):
        """The page's request to set a value, as the command for focus_view.js, or None when it is not one of the
        selected kind: a control of that block's model (kept inside its range), its tempo switch or note, or its
        bypass. {dsp, id, key, value, phase}."""
        state = self.state if isinstance(self.state, dict) else {}
        if not isinstance(value, dict) or value.get('phase') not in ('single', 'begin', 'move', 'end'):
            return None
        block = next((b for b in state.get('blocks') or [] if isinstance(b, dict) and b.get('dsp') == value.get('dsp')
                      and b.get('id') == value.get('id')), None)
        # (cab: a value of the dual cab's Cab B, its own group block.cabB, with that cab's controls; #86)
        second = block.get('cabB') if block and value.get('cab') is True else None
        if value.get('cab') is True and not (isinstance(second, dict) and re.fullmatch(r'cab\d{1,2}', str(second.get('id', '')))):
            return None
        model = self.catalog()['models'].get(second['model'] if second else block.get('model')) if block else None
        key, new = value.get('key'), value.get('value')
        if not model or not isinstance(key, str) or isinstance(new, str) or new is None:
            return None
        command = {'action': 'set', 'dsp': block['dsp'], 'id': second['id'] if second else block['id'], 'key': key, 'phase': value['phase']}
        if key == '@enabled' and second:
            return None                                                          # (the block's bypass is Cab A's card)
        if key == '@enabled':
            return {**command, 'value': bool(new)} if model.get('bypass') and isinstance(new, bool) else None
        if key == 'Index' and block.get('model') in NAM_ENGINES:
            return None                                                          # a capture is chosen from the list
        if (key == 'Index' and block.get('model') == FULL_MODEL and STORE_CAPTURES['lite'] and not isinstance(new, bool)
                and not any(new == n for n, v in STORE_CAPTURES['list'] or () if v == 'full')):
            return None              # (a Lite-store Floor: the Full's Model is a Full of the store's last LIST, as _full_fits)
        for p in model['params']:
            sync = p.get('sync') or {}
            if key == sync.get('switch'):
                return {**command, 'value': bool(new)} if isinstance(new, bool) else None
            if key == sync.get('note'):
                notes = self.catalog()['controls'].get('sync_note', {}).get('format') or []
                low = sync.get('min', 1)
                if isinstance(new, bool) or not isinstance(new, (int, float)) or not notes:
                    return None
                return {**command, 'value': int(min(max(round(new), low), low + len(notes) - 1))}
            if key != p['id']:
                continue
            low, high = p.get('min'), p.get('max')
            if isinstance(low, bool) or isinstance(high, bool):                  # a switch
                return {**command, 'value': bool(new)} if isinstance(new, bool) else None
            if isinstance(new, bool) or not isinstance(new, (int, float)) or new != new:
                return None
            if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
                return None
            new = min(max(new, low), high)
            return {**command, 'value': int(round(new)) if p.get('whole') else float(new)}
        return None

    def close(self):
        self.closed.set()
        self.queue.put(('close', None))

    # -- the worker: the only thread that touches the pane's process ---------------------------------------------
    def _start(self):
        exe = self.exe or prepare_focus()
        profile = user_data.folder() / self.PROFILE
        profile.mkdir(parents=True, exist_ok=True)
        command = pane_command(exe, self.window, profile, art_folders(self.resources, self.settings), self.PAGE_NAME)
        self.process = self.process_factory(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding='utf-8',
                                            errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        Thread(target=self._read, args=(self.process.stdout,), daemon=True).start()

    def _read(self, output):
        try:
            for line in output:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    self.queue.put(('pane', event))
        except (OSError, ValueError):
            pass
        self.queue.put(('pane', {'type': 'gone'}))

    def _write(self, prefix, value):
        if self.process is None or self.process.poll() is not None:
            return False
        try:
            self.process.stdin.write(prefix + ' ' + json.dumps(value, separators=(',', ':')) + '\n')
            self.process.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def _place(self):
        bounds = self.bounds if isinstance(self.bounds, dict) else None
        self._write('C', {'visible': bool(self.on and bounds), 'raise': self.raised,
                          **({key: int(bounds[key]) for key in ('x', 'y', 'w', 'h')} if bounds else {})})

    def _show_state(self):
        if self.page_ready and self.state is not None:
            self._write('P', {'type': 'state', 'state': self.state})

    def shown_dsp(self):
        """The DSP figures the pages draw (Workbench, Classic+, Rig on stage, Focus Mode): the meter's reading (self.dsp,
        kept as read for dsp_costs' measuring), except path 2 while a NAM A2 Full is on path 1 (_full_locked). The Floor
        inserts the Full's engine there itself and HX Edit's figure for path 2 stays 0 until it reads the chain again
        (trace 2026-12-13 18:28:48: [1.0, 0.0] after a Full add; the Floor's own meter showed path 2 at 100%): the engine
        takes all of DSP 2, so path 2 is shown all used. Every other build and reading is passed on as it is."""
        views = self.dsp
        if not isinstance(views, list) or len(views) < 2 or not self._full_locked():
            return views
        two = views[1]
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        if not isinstance(two, dict) or not number(two.get('used')) or not number(two.get('budget')) or two['used'] >= two['budget']:
            return views
        budget = two['budget']
        return [views[0], {**two, 'used': budget, 'load': round(budget + 15, 1), 'level': 'red', 'engine': True}] + list(views[2:])

    def _show_dsp(self):
        shown = self.shown_dsp()
        self._dsp_sent = shown
        if self.page_ready and shown is not None:
            self._write('P', {'type': 'dsp', 'dsp': shown})

    def _show_look(self):
        if self.page_ready and self.look is not None:
            self._write('P', {'type': 'look', 'look': self.look})

    def _keep_names(self, state):
        """HX Edit's Presets list as last read in full (the state's "presets": one name per place of the loaded preset's
        setlist) -> names_seen {"setlist", "presets"}. Kept while a reading has none (the loaded preset's name changed and
        its row not yet, around a save): the launcher checks a save or a rename against it (floor_presets.note_name)."""
        preset = state.get('preset') if isinstance(state, dict) else None
        names = state.get('presets') if isinstance(state, dict) else None
        setlist = preset.get('setlist') if isinstance(preset, dict) else None
        if type(setlist) is int and isinstance(names, list) and len(names) == 128:
            self.names_seen = {'setlist': setlist, 'presets': list(names)}

    # What of the NAM library (workbench.library_view) the page needs to name, picture and offer the store's captures
    # as the Workbench does (workbench_layout.js workbenchStoreCaptures, workbenchFullOnBlock, workbenchStoreEngine)
    STORE_ROW_KEYS = ('id', 'name', 'icon', 'gear', 'floorModels')

    def show_store(self, view):
        """The NAM library's view (workbench.library_view) as the store's captures for the page: its storeSlots, each
        row's name, picture and store numbers, and the blocks each Lite variant plays in (floorStore.variants)."""
        view = view if isinstance(view, dict) else {}
        floor = view.get('floorStore') if isinstance(view.get('floorStore'), dict) else {}
        self.queue.put(('store', {
            'storeSlots': view.get('storeSlots') if isinstance(view.get('storeSlots'), dict) else None,
            'rows': [{key: row.get(key) for key in self.STORE_ROW_KEYS if key in row}
                     for row in view.get('rows') or () if isinstance(row, dict)],
            'variants': floor.get('variants') if isinstance(floor.get('variants'), dict) else None}))

    def _show_store(self):
        # (whether this Floor's capture store holds its NAM captures, STORE_CAPTURES: a NAM block's Model is then a store
        # number, so the page never offers a User IR slot's capture for it; and what the store holds, show_store)
        if self.page_ready:
            self._write('P', {'type': 'store', 'store': {**(getattr(self, 'store', None) or {}), 'lite': bool(STORE_CAPTURES['lite']),
                                                         'pedal': bool(STORE_CAPTURES['pedal'])}})

    def _handle(self, kind, value):
        if kind == 'raise':
            self.raised = bool(value)
            self._place()
        elif kind == 'on':
            self.on = value
            if value:
                self.failed = None
            self._place()
            self._show_store()
            self._show_state()
        elif kind == 'bounds':
            window, bounds = value
            if isinstance(window, int) and window:
                self.window = window
            self.bounds = bounds if isinstance(bounds, dict) else None
            if self.on and self.process is None and self.window and self.bounds and not self.failed:
                try:
                    self._start()
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    self.failed = str(error)
                    self.trace({'type': 'focusView', 'event': 'start-failed', 'error': self.failed})
                    self._act('failed', self.failed)
            self._place()
        elif kind == 'state':
            self.state = self.with_pictures(value)
            self._keep_names(value)
            self._show_state()
            if self.dsp is not None and self.shown_dsp() != getattr(self, '_dsp_sent', None):
                self._show_dsp()                         # (a Full came or went on path 1: path 2's figure with it, shown_dsp)
        elif kind == 'dsp':
            self.dsp = value
            self._show_dsp()
        elif kind == 'look':
            self.look = value
            self._show_look()
        elif kind == 'store':
            self.store = value
            self._show_store()
        elif kind == 'gear':
            self.shown, self.names = value
            self._catalog = None
            if self.page_ready:
                self._write('P', {'type': 'catalog', 'catalog': self.catalog()})
        elif kind == 'floor':
            self.floor = value
            if self.page_ready:
                self._write('P', {'type': 'floor', 'floor': value})
        elif kind == 'boxes':
            self.boxes = value if isinstance(value, dict) else {}
            if self.page_ready:
                self._write('P', {'type': 'boxes', 'boxes': self.boxes})
        elif kind == 'load':
            if self.on and isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 127:
                self._act('load', value)
        elif kind == 'notice':
            if self.on and self.page_ready:
                self._write('P', {'type': 'notice', 'text': value})
        elif kind == 'pane':
            event = value.get('type')
            if event == 'shown':                       # the pane's own (dark) window is up over HX Edit, page or not
                self.trace({'type': 'focusView', 'event': 'shown'})
                shown, self.on_shown = self.on_shown, None
                if shown:
                    try:
                        shown()
                    except Exception:    # (the launcher's own bookkeeping: never the pane's)
                        pass
            elif event == 'ready':                       # the page has loaded: what it draws with, then what to draw
                self.page_ready = True
                self._write('P', {'type': 'catalog', 'catalog': self.catalog()})
                self._show_look()
                self._show_store()
                if getattr(self, 'floor', None) is not None:
                    self._write('P', {'type': 'floor', 'floor': self.floor})
                if getattr(self, 'boxes', None):
                    self._write('P', {'type': 'boxes', 'boxes': self.boxes})
                self._place()
                self._show_state()
                self._show_dsp()
                self.trace({'type': 'focusView', 'event': 'ready'})
                ready, self.on_ready = self.on_ready, None
                if ready:
                    try:
                        ready()
                    except Exception:    # (the launcher's own bookkeeping: never the pane's)
                        pass
            elif event == 'action':
                self._act(str(value.get('name') or ''), value.get('value'))
            elif event == 'error':
                self.failed = str(value.get('text') or 'The Focus Mode pane failed.')
                self.trace({'type': 'focusView', 'event': 'error', 'error': self.failed})
                self._act('failed', self.failed)
            elif event == 'gone':
                self.process, self.page_ready = None, False
                if self.on and not self.closed.is_set():
                    self._act('failed', self.failed or 'The Focus Mode pane closed.')

    def _idle(self):
        """Half a second with nothing to do (the Workbench measures its blocks' DSP then)."""

    def _act(self, name, value):
        if self.on_action:
            try:
                self.on_action(name, value)
            except Exception as error:               # the pane keeps running whatever the launcher does
                self.trace({'type': 'focusView', 'event': 'action-failed', 'error': str(error)})

    def _run(self):
        while not self.closed.is_set():
            try:
                kind, value = self.queue.get(timeout=.5)
            except Empty:
                self._idle()
                continue
            if kind == 'close':
                break
            try:
                self._handle(kind, value)
            except Exception as error:
                self.trace({'type': 'focusView', 'event': 'worker-failed', 'error': str(error)})
        if self.process is not None:
            self._write('C', {'close': True})
            try:
                self.process.wait(timeout=2)
            except (subprocess.TimeoutExpired, OSError):
                try:
                    self.process.kill()
                except OSError:
                    pass
