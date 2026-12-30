"""The names and pictures HX Edit's models are shown with, and what a Floor's NAM blocks cost (namcatalog adds the blocks)."""
import json
import os
from pathlib import Path

from modelnames import read_custom_names, read_names, rename_stock_models
from namcatalog import patch_catalog  # noqa: F401  (hxhost/catalog.py takes it from here)
from sharedsettings import SETTINGS, load_settings, save_setting  # noqa: F401  (modules of src/ take them from here)
from sharedsettings import _lock as SETTINGS_LOCK
from sharedsettings import _replace_file as write_settings

ROOT = Path(__file__).resolve().parents[2] / 'src'      # (the lists and pictures shared with HX Edit Unbound)

# The "Real gear names" choice (HX Unbound menu, settings.json "realNames"; off unless turned on): the names the HX
# Unbound Floor firmware can show on the unit (hx-unbound-floor helix-floor/names/real_names.csv).
REAL_NAMES = ROOT / 'real_names.csv'
REAL_NAMES_KEY = 'realNames'

# Optional real-gear pictures for "Real gear names": a folder of <render>.png (the render ids of
# helix_model_icons/icons.json, any size, transparent) kept on this PC only. The pack is never part of this repository
# or its releases; only this code reads it. settings.json "realGearArt": the folder, or {"folder": ..., "variant":
# "named" | "plain"} (a folder holding named/ and plain/ uses the variant's subfolder, "named" unless set);
# HX_EDIT_REAL_GEAR_ART names one for a test build (the same, as a folder or JSON). Used only while "realNames" is
# true; a render the folder lacks keeps its normal picture.
REAL_GEAR_ART_KEY = 'realGearArt'
REAL_GEAR_ART_ENV = 'HX_EDIT_REAL_GEAR_ART'
REAL_GEAR_VARIANTS = ('named', 'plain')

# "Show gear as" (Floor look's Art packs): one choice for the names and the pictures, in HX Edit and on the Floor
# (settings.json "showGearAs", written with "realNames" and "realGearArt" so the three never disagree). The menu's Real
# gear names switch still moves "realNames": with it off the choice is Helix names whatever "showGearAs" says.
GEAR_CHOICE_KEY = 'showGearAs'
GEAR_CHOICES = ('helix-3d', 'real-3d', 'real-named', 'real-plain')
REAL_GEAR_HOME = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'art' / 'real-gear'   # (the download's)


def _chosen_art(settings):
    """settings "realGearArt" (or HX_EDIT_REAL_GEAR_ART): (folder or None, variant or None); False when it is unreadable."""
    chosen = os.environ.get(REAL_GEAR_ART_ENV) or settings.get(REAL_GEAR_ART_KEY)
    if isinstance(chosen, str) and chosen.lstrip().startswith('{'):
        try:
            chosen = json.loads(chosen)
        except ValueError:
            return False
    folder, variant = (chosen.get('folder'), chosen.get('variant')) if isinstance(chosen, dict) else (chosen, None)
    return (folder if isinstance(folder, str) and folder.strip() else None), (variant if variant in REAL_GEAR_VARIANTS else None)


def gear_choice(settings=None):
    """How gear shows: "helix-3d" (Helix names, 3D renders), "real-3d" (real names, 3D renders), "real-named" or
    "real-plain" (real names, the real-gear pictures with or without logos). From "showGearAs"; an older settings file
    without it: real names with a real-gear folder named = that folder's variant, real names alone = "real-3d"."""
    settings = load_settings() if settings is None else settings
    if not isinstance(settings, dict) or settings.get(REAL_NAMES_KEY) is not True:
        return 'helix-3d'
    said = settings.get(GEAR_CHOICE_KEY)
    if said in GEAR_CHOICES[1:]:
        return said
    art = _chosen_art(settings)
    if not art or not art[0]:
        return 'real-3d'
    return 'real-' + (art[1] or REAL_GEAR_VARIANTS[0])


def save_gear_choice(choice):
    """Show gear as: "showGearAs", "realNames" and, for real-gear pictures, "realGearArt"'s variant, in one write (the
    folder stays; the download's own folder when none was named). False for an unknown choice."""
    if choice not in GEAR_CHOICES:
        return False

    def write(settings):
        settings[REAL_NAMES_KEY] = choice != 'helix-3d'
        if choice in ('real-named', 'real-plain'):
            art = settings.get(REAL_GEAR_ART_KEY)
            folder = art.get('folder') if isinstance(art, dict) else art if isinstance(art, str) and not art.lstrip().startswith('{') else None
            settings[REAL_GEAR_ART_KEY] = {'folder': folder or str(REAL_GEAR_HOME), 'variant': choice.split('-', 1)[1]}
        write_settings(settings)
    save_setting(GEAR_CHOICE_KEY, choice, write)
    return True


def real_gear_art(settings=None):
    """The folder of real-gear <render>.png pictures to use now, or None (Show gear as is not a real-gear choice, Real
    gear names off, nothing chosen, or the folder is not there). settings: settings.json's contents (read when None)."""
    settings = load_settings() if settings is None else settings
    if not isinstance(settings, dict) or settings.get(REAL_NAMES_KEY) is not True:
        return None
    choice = gear_choice(settings)
    if choice not in ('real-named', 'real-plain'):
        return None
    art = _chosen_art(settings)
    if art is False:
        return None
    folder = art[0] or (str(REAL_GEAR_HOME) if settings.get(GEAR_CHOICE_KEY) == choice else None)
    if not folder:
        return None
    folder = Path(folder.strip()).expanduser()
    variant = choice.split('-', 1)[1]
    if (folder / variant).is_dir():
        folder = folder / variant
    return folder if folder.is_dir() else None


def real_gear_picture(folder, render):
    """The real-gear picture of one render id in that folder, or None."""
    if not folder or not isinstance(render, str) or not render or '/' in render or '\\' in render:
        return None
    picture = Path(folder) / f'{render}.png'
    return picture if picture.is_file() else None


# What names a prepared copy holds (res/gear-names.json, name_copy): {"names": "real" | "helix", "stock": {symbol: HX
# Edit's own name}} for the models the real gear names renamed, so the Workbench and Focus Mode can show the other names
# when the Floor's differ, without a new copy (names_overlay). HX Edit's own lists change only at its next start.
NAMES_RECORD = 'gear-names.json'


def name_copy(resources, real, custom_path=None):
    """HX Edit's model names in a prepared copy: the real gear names when real, the player's own (custom-names.csv) on
    top; kept in res/gear-names.json. Returns the record."""
    resources = Path(resources)
    real_names = read_names(REAL_NAMES) if real else {}
    custom = read_custom_names(custom_path or ROOT / 'custom-names.csv')
    names = {**real_names, **custom}
    before = rename_stock_models(resources, names) if names else {}
    record = {'names': 'real' if real else 'helix',
              'stock': {symbol.rstrip('\0'): name.rstrip('\0') for symbol, name in before.items()
                        if symbol in real_names and symbol not in custom}}
    (resources / NAMES_RECORD).write_text(json.dumps(record, indent=1) + '\n', encoding='utf-8')
    return record


MODEL_ART = ROOT / 'helix_model_icons' / 'hxedit'   # helix_model_icons/README.md


def model_renders():
    """HX Edit's picture file -> its render id (helix_model_icons/icons.json)."""
    try:
        icons = json.loads((ROOT / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8')).get('icons') or {}
    except (OSError, ValueError):
        return {}
    return {name: entry['render'] for name, entry in icons.items()
            if isinstance(entry, dict) and isinstance(entry.get('render'), str)}


def fit_real_gear(source, like, target):
    """target: the real-gear picture source made at the size of the 3D picture like, filling the box its gear fills
    there (so the stock picture's margins stay), centred in it. Needs Pillow; False when it cannot be made."""
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        with Image.open(like) as shape:
            size, box = shape.size, shape.convert('RGBA').getchannel('A').getbbox()
        with Image.open(source) as art:
            art = art.convert('RGBA')
            cut = art.getchannel('A').getbbox()
            if not cut:
                return False
            art = art.crop(cut)
    except (ValueError, OSError):
        return False
    left, top, right, bottom = box or (0, 0, *size)
    scale = min((right - left) / art.width, (bottom - top) / art.height)
    width, height = max(1, round(art.width * scale)), max(1, round(art.height * scale))
    art = art.resize((width, height), Image.LANCZOS)
    canvas = Image.new('RGBA', size, (0, 0, 0, 0))
    canvas.alpha_composite(art, (left + (right - left - width) // 2, top + (bottom - top - height) // 2))
    target.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(target, optimize=False)
    return True


def floor_catalog_loads(floor):
    """patch_catalog's per-block loads for a Floor's own profile (its costs / 100): a block the Floor does not list is None.
    The NAM A2 Full (383) and its engine (517) only when the Floor's answer lists both."""
    both = floor.full and floor.engine
    import floor_firmware
    loads = dict(nam_load=floor.nam_load, pedal_load=floor.pedal_load,
                 lite16_load=floor.lite16_load if floor.lite16 else None,
                 lite14_load=floor.lite14_load if floor.lite14 else None,
                 full_load=floor.full_cost / 100 if both else None, engine_load=floor.engine_cost / 100 if both else None)
    if floor_firmware.lite_store(floor):        # (only then: every other Floor's catalog is exactly as before)
        loads['lite_store'] = True
    elif floor_firmware.pedal_store(floor):     # (a store that takes Pedal captures, not Lite ones: the Pedal's knob)
        loads['pedal_store'] = True
    return loads
