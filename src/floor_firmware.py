"""Which HX Unbound Floor firmware the editor is set up for: one place for what used to be scattered flags.

HX Unbound Floor firmware answers editor command 0x4f with its NAM blocks and costs (from_identity): on in every build
since hx-unbound-floor #18 (NAM_UNBOUND_INFO=0 leaves it out). It was 0x53 before; that stock command wins at boot and
never answered.
Otherwise the profile comes from, first to last:
  - HX_EDIT_FLOOR_FIRMWARE: JSON, e.g. {"namCost": 3250, "pedal": true, "lite16": true, "lite14": true} (builds and tests)
  - settings.json "floorFirmware": the same JSON object
  - the defaults: the standard image (NAM A2 Lite at cost 3600, no NAM Pedal or NAM Lite 16 / 14 block)

HX Edit sums each block's load itself (load = the firmware's cost / 100), so the catalog must carry the
firmware's own costs, or HX Edit greys out blocks that would fit (a PAIR build runs NAM at 3250).

A prepared HX Edit copy records the profile its catalog was built with in res/floor-firmware.json, so what
runs (pedal block offered, pedal files accepted) always matches the catalog HX Edit was given.
"""

from dataclasses import asdict, dataclass, field, replace
import json
import os
from pathlib import Path

from floor_store_contract import (BLOCK_VARIANTS, IDENTIFY_FMT, KIND_FULL, KIND_LITE, KIND_PEDAL, KINDS,
                                  PUT_MAX_LIMIT, STORE_FMT, STORE_KINDS, STORE_VERSIONS, VARIANTS, VERSIONS_FMT)

RECORD = 'floor-firmware.json'
NAM_COSTS = (2000, 5000)       # sane bounds for a declared NAM block cost (the Floor's budget is 9000 a DSP)
PEDAL_COSTS = (300, 3000)
LITE16_COSTS = (1500, 5000)    # NAM Lite 16: 2800 (measured on the Floor 2026-11-29: 0.857 of A2 Lite's cycles x 3250)
LITE14_COSTS = (1500, 5000)    # NAM Lite 14: 2575 (measured the same way: 0.787 x 3250)


BUDGET = 75                    # a DSP on the Floor's meter: 7,500 cost units, 75 load units (a block's load is its cost / 100)


def share(load):
    """A block's load (its firmware cost / 100, as the Floor's 0x4f answer lists it) as the % of a DSP the Floor's meter
    shows: load / 75 * 100, rounded (NAM A2 Lite 3600 -> 48%, NAM Lite 16 2800 -> 37%, NAM Lite 14 2575 -> 34%, NAM Pedal
    750 -> 10%; on the Floor A2 Lite + the Full's 100 read 49% of path 1, the Full's engine 7500 100% of path 2)."""
    return round(load / BUDGET * 100)


@dataclass(frozen=True)
class FloorStore:
    """The capture store a firmware build carries (the `store` table of its 0x4f reply, fixed at build time): the file
    format, how many places, which user numbers they have, and the two ids a capture must have been made for. What
    changes at run time (the write gate's `armed`, whether the store is mounted) is not here: ask 0x13 INFO."""
    fmt: int                   # store format (STORE_FMT)
    n: int                     # places in the store
    lo: int                    # first and last user number a capture can have (hi - lo + 1 == n)
    hi: int
    layout: int                # the image's table layout id (32 bits)
    vmap: int                  # the image's value-map id
    put_max: int               # bytes of capture data one 0x13 PUT carries
    # The kind codes the store takes (the table's STORE_KINDS marker; a store for the Full only has none). A store that takes
    # KIND_LITE holds NAM Lite captures too, in the same 1..128 numbers, and its Lite blocks play from it.
    kinds: tuple = (KIND_FULL,)
    # The version region ("one amp, one number", floor_store_contract STORE_VERSIONS): its format, 0 without one. Only
    # a store that takes the Lite kinds can have it here (the Floor's Full-only builds say versions 1 too: not used); any
    # other value than VERSIONS_FMT is read as none.
    versions: int = 0

    @property
    def lite(self):
        return KIND_LITE in self.kinds

    @property
    def amps(self):
        """The store keeps every version of an amp under one number (the version region this editor writes)."""
        return self.lite and self.versions == VERSIONS_FMT


@dataclass(frozen=True)
class FloorFirmware:
    nam_cost: int = 3600       # HD2_AmpNAMLite, id 380
    pedal: bool = False        # HD2_AmpNAMPedal, id 768 (NAM_PEDAL=1 builds)
    pedal_cost: int = 750      # the Floor's, measured on the faster pedal loop (hx-unbound-floor#15, November 18)
    lite16: bool = False       # HD2_AmpNAMLite16, id 516 (NAM_LAYERS=1 builds): plays captures of at most 16 layers
    lite16_cost: int = 2800
    lite14: bool = False       # HD2_AmpNAMLite14, id 572 (NAM_LAYERS=1 builds since 2026-11-28): at most 14 layers
    lite14_cost: int = 2575
    source: str = 'default'
    # The capture store (FloorStore) from the Floor's own 0x4f answer; None for every other profile (hand-set,
    # remembered, the build record): without it no 0x13 request is ever sent. Never saved, never part of a catalog.
    store: FloorStore = field(default=None, compare=False)
    # Whether the Floor's own 0x4f answer lists the NAM A2 Full (HD2_AmpNAMA2Full, id 383) and its engine (517) as blocks:
    # what a Full-capable build says about itself. Only learned, from a live answer (like `store`); never saved. They
    # decide the library's capture-store actions and (provisionally) put the two blocks in the launch's catalog copy, where
    # the copy's record keeps them (record) so it matches what its catalog was built with.
    full: bool = field(default=False, compare=False)
    engine: bool = field(default=False, compare=False)
    full_cost: int = field(default=100, compare=False)       # their DSP costs as the Floor lists them (the Full's 100, the engine's 7500)
    engine_cost: int = field(default=7500, compare=False)
    # When the Floor has a capture store this editor cannot write to, which side must update: 'floor' (a store of an
    # older format) or 'editor' (a newer format). `store` is then None, so no 0x13 request ever reaches it; the library
    # says why (store_status). Learned only from a live answer, never saved.
    store_update: str = field(default=None, compare=False)
    # Whether a NAM block of this firmware plays captures of its own type only (block_plays). Learned only from a live
    # answer, by its settings table (says_own_types), never remembered; False where it is not known: the wider rule.
    own_types: bool = field(default=False, compare=False)

    @property
    def nam_load(self):
        return self.nam_cost / 100

    @property
    def pedal_load(self):
        return self.pedal_cost / 100

    @property
    def lite16_load(self):
        return self.lite16_cost / 100

    @property
    def lite14_load(self):
        return self.lite14_cost / 100

    @property
    def declared(self):
        """{model symbol: load} the firmware declares for its NAM blocks: what every NAM block counts on the Floor's
        meter, whatever capture it plays (the meter shows declared costs, not measured load: hx-unbound-floor
        floor/dsp_meter.py)."""
        return {NAM_SYMBOL: self.nam_load, **({PEDAL_SYMBOL: self.pedal_load} if self.pedal else {}),
                **({LITE16_SYMBOL: self.lite16_load} if self.lite16 else {}),
                **({LITE14_SYMBOL: self.lite14_load} if self.lite14 else {})}

    def describe(self):
        text = f'NAM A2 Lite {self.nam_load:g}%'
        text += f' + NAM Pedal {self.pedal_load:g}%' if self.pedal else ''
        text += f' + NAM Lite 16 {self.lite16_load:g}%' if self.lite16 else ''
        return text + (f' + NAM Lite 14 {self.lite14_load:g}%' if self.lite14 else '')


def _cost(value, bounds, name):
    if isinstance(value, bool) or not isinstance(value, int) or not bounds[0] <= value <= bounds[1]:
        raise ValueError(f'Floor firmware: {name} must be a whole number from {bounds[0]} to {bounds[1]}.')
    return value


def from_dict(data, source):
    if not isinstance(data, dict):
        raise ValueError('Floor firmware settings must be a JSON object.')
    unknown = set(data) - {'namCost', 'pedal', 'pedalCost', 'lite16', 'lite16Cost', 'lite14', 'lite14Cost'}
    if unknown:
        raise ValueError('Floor firmware: unknown setting ' + ', '.join(sorted(unknown)) + '.')
    pedal, lite16, lite14 = data.get('pedal', False), data.get('lite16', False), data.get('lite14', False)
    for name, value in (('pedal', pedal), ('lite16', lite16), ('lite14', lite14)):
        if not isinstance(value, bool):
            raise ValueError(f'Floor firmware: {name} must be true or false.')
    return FloorFirmware(nam_cost=_cost(data.get('namCost', 3600), NAM_COSTS, 'namCost'), pedal=pedal,
                         pedal_cost=_cost(data.get('pedalCost', 750), PEDAL_COSTS, 'pedalCost'), lite16=lite16,
                         lite16_cost=_cost(data.get('lite16Cost', 2800), LITE16_COSTS, 'lite16Cost'), lite14=lite14,
                         lite14_cost=_cost(data.get('lite14Cost', 2575), LITE14_COSTS, 'lite14Cost'), source=source)


def profile(settings=None):
    """The configured profile (see the module text). settings: settings.json's contents (read when None)."""
    if text := os.environ.get('HX_EDIT_FLOOR_FIRMWARE'):
        try:
            data = json.loads(text)
        except ValueError:
            raise ValueError('HX_EDIT_FLOOR_FIRMWARE is not valid JSON.') from None
        return from_dict(data, 'environment')
    if settings is None:
        from nam_catalog import load_settings
        settings = load_settings()
    if 'floorFirmware' in settings:
        return from_dict(settings['floorFirmware'], 'settings')
    return FloorFirmware()


# The setting "Version Knob / Types" (hx-unbound-floor settings.py, version_knob.types), in the settings table of a build
# that has it. Its firmware gives a NAM block captures of its own type only. Nothing else in the 0x4f answer says so: a
# build with that rule but without the setting (one without the version knob) is not recognised, and counts as not known.
OWN_TYPES_SETTING = 0xF2


def says_own_types(reply):
    """Whether a 0x4f reply's settings table ("set", its bytes) has OWN_TYPES_SETTING; False for no table, or one that
    cannot be read."""
    import floor_unbound
    table, _ = floor_unbound.from_identity(reply)
    return table is not None and OWN_TYPES_SETTING in table.settings


NAM_ID, PEDAL_ID, LITE16_ID, LITE14_ID = 380, 768, 516, 572
FULL_ID, ENGINE_ID = 383, 517           # the A2 Full block and its engine, as the Full-capable builds list them in 0x4f
FULL_COSTS = (1, 9000)                  # sane bounds for their declared costs (the Floor's budget is 9000 a DSP): the cost goes
                                        # into HX Edit's DSP sum, so a block with another number is not offered
FULL_SYMBOL, ENGINE_SYMBOL = 'HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine'     # the Full-capable build's blocks 383 and 517
NAM_SYMBOL, PEDAL_SYMBOL = 'HD2_AmpNAMLite', 'HD2_AmpNAMPedal'     # their models (focus_view.NAM_ENGINES)
LITE16_SYMBOL = 'HD2_AmpNAMLite16'      # helix-lt-nam's symbol and preset id (nam_catalog.NAM_LAYER_MODELS)
LITE14_SYMBOL = 'HD2_AmpNAMLite14'      # (likewise)


def _sane_cost(value, bounds):
    """The cost when it is a whole number inside the bounds, else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) and bounds[0] <= value <= bounds[1] else None


def from_identity(reply):
    """The profile from the Floor's own answer to editor command 0x4f (hx-unbound-floor unbound_info.py, format 1):
    {"fmt": 1, "blocks": [[preset id, DSP cost], ...], "feat": [...], "store": {...}}. None for a reply this editor does
    not understand (a newer format, no NAM block): the caller then keeps the configured profile. The `store` table (builds
    with the capture store) is what says there is a store: it becomes FloorFirmware.store when it is the store format this
    editor writes (floor_store_contract.STORE_FMT); a store of another format leaves `store` None and says which side must
    update in FloorFirmware.store_update. The reply's `ver` plays no part. "set" (the settings table) must be the bytes it
    came as (_identity): it says which captures a block plays (own_types)."""
    if not isinstance(reply, dict) or reply.get('fmt') != IDENTIFY_FMT or not isinstance(reply.get('blocks'), list):
        return None
    costs = {}
    for block in reply['blocks']:
        if isinstance(block, list) and len(block) == 2 and all(isinstance(v, int) for v in block):
            costs[block[0]] = block[1]
    if NAM_ID not in costs:
        return None
    try:
        data = {'namCost': costs[NAM_ID], 'pedal': PEDAL_ID in costs, 'lite16': LITE16_ID in costs,
                'lite14': LITE14_ID in costs}
        if PEDAL_ID in costs:
            data['pedalCost'] = costs[PEDAL_ID]
        if LITE16_ID in costs:
            data['lite16Cost'] = costs[LITE16_ID]
        if LITE14_ID in costs:
            data['lite14Cost'] = costs[LITE14_ID]
        store, update = _store_from(reply.get('store')), store_update_of(reply.get('store'))
        full, engine = (_sane_cost(costs.get(block), FULL_COSTS) for block in (FULL_ID, ENGINE_ID))
        return replace(from_dict(data, 'floor'), store=store if update is None else None, full=full is not None,
                       engine=engine is not None, store_update=update, own_types=says_own_types(reply),
                       full_cost=100 if full is None else full, engine_cost=7500 if engine is None else engine)
    except ValueError:
        return None


def store_id(value):
    """A layout or value-map id as one whole number: the Floor may send it as a number or as hex digits (text or the
    bytes of the text), the converter as either too. None for anything else."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value < 1 << 64 else None
    if isinstance(value, bytes):
        try:
            value = value.decode('ascii')
        except ValueError:
            return None
    if isinstance(value, str):
        digits = value[2:] if value[:2].lower() == '0x' else value
        if 1 <= len(digits) <= 16 and all(c in '0123456789abcdefABCDEF' for c in digits):
            return int(digits, 16)
    return None


def store_update_of(table):
    """Which side must update when the Floor reports a capture store this editor cannot write to, from the store table's
    own `fmt`: 'floor' (older than STORE_FMT), 'editor' (newer), None (no store table, a malformed one, or one that fits)."""
    if not isinstance(table, dict):
        return None
    fmt = table.get('fmt')
    if isinstance(fmt, bool) or not isinstance(fmt, int):
        return None
    if fmt > STORE_FMT:
        return 'editor'
    if fmt < STORE_FMT:
        return 'floor'
    return None


# What the library says about the capture store when it cannot be used (status): one place for the words.
STORE_UPDATE_FLOOR = 'Update your Floor firmware to put captures on it: its capture store is an older version.'
STORE_UPDATE_EDITOR = 'Update HX Edit Unbound to put captures on this Floor: its capture store is newer than this version knows.'
STORE_NONE = 'This Floor firmware has no capture store.'
STORE_NO_FULL = 'This Floor firmware has no NAM Full block, so captures cannot play from its store.'
# (a store that holds Lite / Pedal captures (its kinds marker) but no NAM Full block: a Lite-only or Pedal build. Its Lite
# and Pedal sends are offered (lite_store_status); only the Full is not. {blocks}: the blocks of this build that play
# from its store, no_full_lite_words)
STORE_NO_FULL_LITE = ('This Floor firmware has no NAM Full block, so Full captures cannot play from its store. '
                      'Its {blocks} from it.')
STORE_UNKNOWN = ('The Floor did not answer when HX Edit Unbound started. Close it and start it again once the Floor has been '
                 'on for a minute to put captures on the Floor.')


def store_status(firmware):
    """Whether captures can be put on the Floor from this launch, as (state, words): 'ready' (the Floor itself said it has a
    store this editor writes, the NAM Full block and its engine: words ''), 'update-floor' / 'update-editor' (its store is
    another version), 'no-full' (a store without the Full), 'no-store', or 'unknown' (the Floor did not answer: no store
    session this launch). The words are the row the library shows."""
    if firmware is None or getattr(firmware, 'source', None) != 'floor':
        return 'unknown', STORE_UNKNOWN
    update = getattr(firmware, 'store_update', None)
    if update == 'floor':
        return 'update-floor', STORE_UPDATE_FLOOR
    if update == 'editor':
        return 'update-editor', STORE_UPDATE_EDITOR
    if getattr(firmware, 'store', None) is None:
        return 'no-store', STORE_NONE
    if not (firmware.full and firmware.engine):
        words = no_full_lite_words(firmware) if set(getattr(firmware.store, 'kinds', ())) - {KIND_FULL} else None
        return 'no-full', words or STORE_NO_FULL
    return 'ready', ''


def no_full_lite_words(firmware):
    """STORE_NO_FULL_LITE for this build: the blocks it has that play from its store (a kind the store takes), in the
    order of BLOCK_NAMES. None when there is none."""
    names = [BLOCK_NAMES[block] for block in BLOCK_NAMES
             if has_block(firmware, block) and any(store_takes(firmware, v) for v in BLOCK_VARIANTS[block])]
    if not names:
        return None
    listed = names[0] if len(names) == 1 else f'{", ".join(names[:-1])} and {names[-1]}'
    return STORE_NO_FULL_LITE.format(blocks=f'{listed} block plays' if len(names) == 1 else f'{listed} blocks play')


def _store_from(table):
    """The FloorStore of a 0x4f `store` table, or None when it is missing or anything in it is wrong (a store this
    editor does not understand is no store: no 0x13 request is sent to it)."""
    if not isinstance(table, dict):
        return None
    fields = {name: table.get(name) for name in ('fmt', 'n', 'lo', 'hi', 'layout', 'vmap', 'put_max')}
    whole = ('fmt', 'n', 'lo', 'hi', 'put_max')
    if any(isinstance(fields[k], bool) or not isinstance(fields[k], int) for k in whole):
        return None
    kinds = store_kinds(table)
    if kinds is None:
        return None
    layout, vmap = store_id(fields['layout']), store_id(fields['vmap'])
    if KIND_FULL not in kinds:                  # (a store for Lite captures only has no Full table to name)
        layout = 0 if fields['layout'] is None else layout
        vmap = 0 if fields['vmap'] is None else vmap
    if layout is None or vmap is None or fields['fmt'] != STORE_FMT:
        return None
    if not (1 <= fields['lo'] <= fields['hi'] and fields['n'] == fields['hi'] - fields['lo'] + 1
            and 1 <= fields['put_max'] <= PUT_MAX_LIMIT):
        return None
    return FloorStore(**{**{k: fields[k] for k in whole}, 'layout': layout, 'vmap': vmap, 'kinds': kinds,
                         'versions': store_versions(table, kinds)})


def store_versions(table, kinds):
    """The version region's format a 0x4f `store` table says (floor_store_contract.STORE_VERSIONS): VERSIONS_FMT,
    else 0 (no key, another format, a store without the Lite kinds): the editor then behaves exactly as with v0.10.0."""
    value = table.get(STORE_VERSIONS) if isinstance(table, dict) else None
    if isinstance(value, bool) or value != VERSIONS_FMT or KIND_LITE not in kinds:
        return 0
    return VERSIONS_FMT


def version_store(firmware):
    """Whether this launch's Floor said (its own 0x4f answer) that its store keeps every version of an amp under one
    number: only then is anything of "one amp, one number" sent or shown."""
    store = getattr(firmware, 'store', None)
    return bool(store is not None and getattr(store, 'amps', False))


def store_kinds(table):
    """The kind codes a 0x4f `store` table says its store takes (floor_store_contract.STORE_KINDS), as a sorted tuple:
    (KIND_FULL,) when the table has no marker (a store for the Full only). None for a marker this editor cannot read (not a list of known
    kinds): such a store is no store, as any other malformed table."""
    marker = table.get(STORE_KINDS) if isinstance(table, dict) else None
    if marker is None:
        return (KIND_FULL,)
    if not isinstance(marker, (list, tuple)) or not marker:
        return None
    if any(isinstance(k, bool) or not isinstance(k, int) for k in marker):
        return None
    known = tuple(sorted({k for k in marker if k in KINDS}))
    return known or None


# What a Lite variant needs of the Floor (lite_store_status), by the firmware's own block list: its own block
# (VARIANT_BLOCKS: a Light 16 / Lighter 14 version saves DSP only where the build has NAM Lite 16 / 14, so a build
# without that block does not offer it), and then it plays in every block of the build that plays it
# (block_plays). BLOCK_FLAGS: the
# blocks that play from the store, smallest first, with the FloorFirmware flag that says the build has one (None: NAM
# A2 Lite, which every profile from the Floor has: from_identity needs it); BLOCK_NAMES: the names the editor shows.
VARIANT_BLOCKS = {'original': NAM_SYMBOL, 'light16': LITE16_SYMBOL, 'light14': LITE14_SYMBOL, 'pedal': PEDAL_SYMBOL}
BLOCK_FLAGS = {LITE14_SYMBOL: 'lite14', LITE16_SYMBOL: 'lite16', NAM_SYMBOL: None, PEDAL_SYMBOL: 'pedal'}
BLOCK_NAMES = {NAM_SYMBOL: 'NAM A2 Lite', LITE16_SYMBOL: 'NAM Lite 16', LITE14_SYMBOL: 'NAM Lite 14',
               PEDAL_SYMBOL: 'NAM Pedal'}
VARIANT_WORDS = {'original': 'the original', 'light16': 'the Lite 16 version', 'light14': 'the Lite 14 version',
                 'pedal': 'the Pedal version'}
STORE_NO_LITE = 'This Floor firmware keeps NAM Lite captures in User IR slots.'
STORE_NO_BLOCK = {'light16': 'This Floor firmware has no NAM Lite 16 block, so the Lite 16 version saves no DSP on it.',
                  'light14': 'This Floor firmware has no NAM Lite 14 block, so the Lite 14 version saves no DSP on it.',
                  'pedal': 'This Floor firmware has no NAM Pedal block.'}


def has_block(firmware, block):
    """Whether the firmware lists this store block (BLOCK_FLAGS) in its own block list."""
    if block not in BLOCK_FLAGS:
        return False
    flag = BLOCK_FLAGS[block]
    return flag is None or bool(getattr(firmware, flag, False))


def store_takes(firmware, variant):
    """Whether this Floor's store takes the variant's kind."""
    store = getattr(firmware, 'store', None)
    return VARIANTS[variant][0] in getattr(store, 'kinds', (KIND_FULL,))


def block_plays(firmware, block, mixed=False):
    """The versions this block plays from this Floor's store, its own first; () for a block that plays none. On a
    firmware with the rule (own_types) its own only. Any other, or one that is not known: also the lighter Lite ones
    (BLOCK_VARIANTS). mixed: another Lite type is on the block's path: the Floor holds one version a number there, the
    heaviest the lightest of them plays, so with the rule too a block may play a lighter one."""
    plays = BLOCK_VARIANTS.get(block, ())
    return plays[:1] if getattr(firmware, 'own_types', False) and not mixed else plays


def plays_table(firmware):
    """{block: [versions]} (block_plays) for the pages, whose own copy is BLOCK_VARIANTS: None where that is right."""
    return {block: list(block_plays(firmware, block)) for block in BLOCK_VARIANTS} if getattr(firmware, 'own_types', False) else None


def store_blocks(firmware, variant):
    """The blocks of this build that play a store capture of this variant (block_plays), smallest first, so the
    variant's own block leads. None at all when the build lacks the variant's own block (VARIANT_BLOCKS): the version
    is not offered there."""
    if not has_block(firmware, VARIANT_BLOCKS[variant]):
        return ()
    return tuple(block for block in BLOCK_FLAGS if variant in block_plays(firmware, block) and has_block(firmware, block))


def store_block(firmware, variant, bound=None):
    """The block Put on block sets for a store capture of this variant: the bound (selected) block's model when the
    build has it and it plays the variant (its Model alone changes, its knobs stay), else the smallest block of the
    build that plays it (store_blocks). None when none does."""
    blocks = store_blocks(firmware, variant)
    return bound if bound in blocks else (blocks[0] if blocks else None)


def lite_store(firmware):
    """Whether this launch's Floor said (in its own 0x4f answer) that its store holds NAM Lite captures: then a Lite
    goes to the store, not to a User IR slot. False for every other Floor (a store for the Full only, older, no answer): the IR path as before."""
    store = getattr(firmware, 'store', None) if getattr(firmware, 'source', None) == 'floor' else None
    return bool(store is not None and getattr(store, 'lite', False))


STORE_IMPORT_REFUSAL = ('This Floor plays captures from its store: add the file to the NAM library, then drag it onto a NAM '
                        'block or use Put on Floor.')


def refuse_store_import(firmware, files):
    """Raise ValueError(STORE_IMPORT_REFUSAL) when .nam files come through HX Edit's own IR import (dropped on its IR
    list or chosen in its import dialog: nam_import.js "convert") on a Floor whose store holds its Lite captures
    (lite_store): no NAM block there plays a User IR slot, so nothing is converted or written. Any other Floor: nothing."""
    if lite_store(firmware) and any(str(file).lower().endswith('.nam') for file in files or ()):
        raise ValueError(STORE_IMPORT_REFUSAL)


def pedal_store(firmware):
    """Whether this launch's Floor said (in its own 0x4f answer) that its store takes Pedal captures (kind 3) but not the
    Lite kind (2): a marker [3] or [1, 3]. Then the Pedal version goes to the store and its NAM Pedal block's Model is a
    store number, independently of the Lite kind; NAM Lite captures stay in User IR slots (lite_store is False). A store
    that takes both is lite_store, which covers the Pedal already. False for every other Floor."""
    store = getattr(firmware, 'store', None) if getattr(firmware, 'source', None) == 'floor' else None
    kinds = getattr(store, 'kinds', ()) if store is not None else ()
    return bool(store is not None and KIND_PEDAL in kinds and not getattr(store, 'lite', False))


def store_variant(firmware, variant):
    """Whether a capture version goes to this Floor's store rather than a User IR slot: a Lite version on a Lite store
    (lite_store), the Pedal on a store that takes Pedal captures (lite_store or pedal_store), the Full on any store."""
    if variant == 'pedal':
        return lite_store(firmware) or pedal_store(firmware)
    if variant in ('original', 'light16', 'light14'):
        return lite_store(firmware)
    return variant == 'full' and getattr(firmware, 'store', None) is not None


def store_models(firmware):
    """The NAM blocks whose Model is a number of this Floor's capture store (a block that plays a version store_variant
    sends to the store, BLOCK_VARIANTS), in BLOCK_VARIANTS' order; () on a Floor without a store."""
    return tuple(block for block, variants in BLOCK_VARIANTS.items() if any(store_variant(firmware, v) for v in variants))


def lite_store_status(firmware, variant, block=None):
    """store_status for one Lite variant ('original', 'light16', 'light14', 'pedal'): 'ready' when the Floor's store
    takes its kind and the firmware has the variant's own block (then every block of it that plays the variant plays
    it: store_blocks; block: that block, by its symbol); else (state, words) as store_status says them ('no-lite' for a
    store without Lite kinds: the IR path is the way, 'no-block' for a missing block or one that does not play it). The Full's readiness is store_status (it needs the
    Full block and its engine; a Lite does not)."""
    if variant not in VARIANT_BLOCKS:
        return 'unknown-variant', 'Not a NAM Lite version'
    state, words = store_status(firmware)
    if state in ('unknown', 'update-floor', 'update-editor', 'no-store'):
        return state, words
    if not store_takes(firmware, variant):
        return 'no-lite', STORE_NO_LITE
    if not store_blocks(firmware, variant):
        return 'no-block', STORE_NO_BLOCK[variant]
    if block is None:
        return 'ready', ''
    name = BLOCK_NAMES.get(block, block)
    if block in BLOCK_FLAGS and not has_block(firmware, block):
        return 'no-block', f'This Floor firmware has no {name} block.'
    if block not in store_blocks(firmware, variant):
        return 'no-block', f'A {name} block does not play {VARIANT_WORDS[variant]}.'
    return 'ready', ''


INFO_COMMAND = 0x4f                     # hx-unbound-floor #18 (was 0x53, a stock command)


def _text(value):
    if isinstance(value, bytes):
        return value.decode('ascii', 'replace')
    if isinstance(value, dict):
        return {_text(k): _text(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_text(v) for v in value]
    return value


def _identity(reply):
    """The 0x4f reply with its text as text, but "set" (the Floor's settings table) as the bytes it came as."""
    said = _text(reply)
    if isinstance(reply, dict):
        for key in (b'set', 'set'):
            if key in reply:
                said['set'] = reply[key]
    return said


def ask_floor(firmware_tools, *, find=None, opener=None, timeout=1.5, then=None):
    """Ask the connected Floor which firmware it runs (editor command 0x4f), before HX Edit takes the USB editor
    interface: one request on the editor service through the same WinUSB link the LT profile scan uses. The profile
    from its reply, or None (no Floor, stock firmware or a build without the command, no answer in time: right after
    a power-on the Floor does not answer USB for about a minute). Never raises: the caller keeps the configured profile.

    then(channel, path, reply): run on the same open channel right after a 0x4f answer this editor understands, before
    the channel closes (floor_settings.Reading.take: the read-only settings request, with its own time limit). Its
    errors are caught here on their own, and the profile is the same with or without it."""
    try:
        import nam_inventory
        find = find or nam_inventory.device_path
        opener = opener or nam_inventory.open_link
        path = find()
        if not path:
            return None
        import sys
        sys.path.insert(0, str(firmware_tools))
        try:
            from hx_ctl import Channel, EDITOR, HxError
        finally:
            sys.path.pop(0)
        with opener(path) as link:
            channel = Channel(link, timeout=timeout, **EDITOR)
            try:
                reply = channel.request(INFO_COMMAND)
                found = from_identity(_identity(reply))
                if found is not None and then is not None:
                    try:
                        then(channel, path, _identity(reply))
                    except Exception as error:      # (the settings reading is its own: never the firmware's answer)
                        print(f'Could not read the Floor settings: {error}')
            except HxError:
                return None
            finally:
                channel.close()
        return found
    except Exception as error:                  # a probe: any failure means "not known", never a failed launch
        print(f'Could not ask the Floor which firmware it runs: {error}')
        return None


SEEN = 'floorFirmwareSeen'      # settings.json: what the Floor answered last time ({namCost, pedal, pedalCost, ...})
STORE_SEEN = 'floorStoreSeen'   # settings.json: whether the last Floor that answered reported a capture store (true / false)


def remembered(settings=None):
    """The Floor's last answer, or None."""
    if settings is None:
        from nam_catalog import load_settings
        settings = load_settings()
    try:
        return from_dict(settings[SEEN], 'remembered') if SEEN in settings else None
    except ValueError:
        return None


def remember(firmware):
    from nam_catalog import save_setting
    data = {'namCost': firmware.nam_cost, 'pedal': firmware.pedal}
    if firmware.pedal:
        data['pedalCost'] = firmware.pedal_cost
    if firmware.lite16:
        data.update(lite16=True, lite16Cost=firmware.lite16_cost)
    if firmware.lite14:
        data.update(lite14=True, lite14Cost=firmware.lite14_cost)
    save_setting(SEEN, data)
    save_setting(STORE_SEEN, store_reported(firmware))


def store_reported(firmware):
    """Whether the Floor's own answer at this launch carried a capture store table: one this editor writes, or one of
    another version (store_update). A store is told by that table alone."""
    return (getattr(firmware, 'source', None) == 'floor'
            and (getattr(firmware, 'store', None) is not None or getattr(firmware, 'store_update', None) is not None))


def store_shown(firmware, settings=None):
    """Whether the pages show the capture store's parts (its buttons, menu items, notes and words): the Floor answered at
    this launch with a store table (store_reported); or it did not answer, and the last Floor that did had one
    (STORE_SEEN, written by remember). Every other Floor sees the library as it was before the store: no store parts,
    and "Load on Floor" / "Use on Floor"."""
    if getattr(firmware, 'source', None) == 'floor':
        return store_reported(firmware)
    if settings is None:
        try:
            from nam_catalog import load_settings
            settings = load_settings()
        except Exception:
            return False
    return settings.get(STORE_SEEN) is True


def asking(settings):
    """Whether a launch asks the Floor (settings "floorFirmwareAsk": false or HX_EDIT_FLOOR_ASK=0 turn it off)."""
    return settings.get('floorFirmwareAsk') is not False and os.environ.get('HX_EDIT_FLOOR_ASK') != '0'


# Where a launch's profile came from, in the four words trace.log and the Workbench use (the profile's source):
# the Floor's own answer, its last answer, a profile set by hand, or the basic firmware.
ORIGINS = {'floor': 'floor', 'remembered': 'remembered', 'environment': 'configured', 'settings': 'configured',
           'assumed': 'assumed', 'default': 'assumed'}


def origin(firmware):
    """'floor', 'remembered', 'configured' or 'assumed' (ORIGINS); None without a profile, or for a copy's record."""
    return ORIGINS.get(getattr(firmware, 'source', None)) if firmware is not None else None


def detect(firmware_tools, *, ask=None, settings=None, then=None):
    """The firmware the Floor runs, for this launch: its own answer (kept for next time); without one (no Floor, the
    first minute after power-on, a build without command 0x4f), a profile set by hand (HX_EDIT_FLOOR_FIRMWARE or
    settings "floorFirmware"), else its last answer, else the basic NAM firmware (no NAM Pedal block, no layer
    skipping): what the Floor cannot be shown to play is never offered. settings "floorFirmwareAsk": false skips
    asking. Never raises. then: ask_floor's (the settings reading on the same channel), only when asking."""
    if settings is None:
        from nam_catalog import load_settings
        settings = load_settings()
    asked = None
    if asking(settings):
        asked = ask(firmware_tools) if ask is not None else ask_floor(firmware_tools, then=then)
    if asked is not None:
        try:
            remember(asked)
        except Exception as error:                # remembering is a convenience: never a failed launch
            print(f'Could not remember the Floor firmware: {error}')
        return asked
    try:
        configured = profile(settings)
    except ValueError:
        configured = FloorFirmware()
    if configured.source != 'default':
        return configured
    return remembered(settings) or FloorFirmware(source='assumed')


def record(resources, firmware):
    """Write the profile a prepared copy's catalog was built with into its res folder."""
    data = {k: v for k, v in asdict(firmware).items()
            if k not in ('source', 'store', 'full', 'engine', 'full_cost', 'engine_cost', 'store_update', 'own_types')}
    if firmware.full and firmware.engine:      # (only then: a copy for any other Floor keeps the record it always had)
        data.update(full=True, full_cost=firmware.full_cost, engine_cost=firmware.engine_cost)
    Path(resources, RECORD).write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def recorded(resources):
    """The profile a prepared copy was built with, or the default for a copy prepared before records existed
    (a res/nam-pedal.flag from those builds still means the pedal block is in its catalog)."""
    path = Path(resources, RECORD)
    if path.is_file():
        data = json.loads(path.read_text(encoding='utf-8'))
        built = from_dict({'namCost': data['nam_cost'], 'pedal': data['pedal'], 'pedalCost': data['pedal_cost'],
                           # (a record from before NAM Lite 16 has neither: no Lite 16 block in its catalog)
                           'lite16': data.get('lite16', False), 'lite16Cost': data.get('lite16_cost', 2800),
                           'lite14': data.get('lite14', False), 'lite14Cost': data.get('lite14_cost', 2575)}, 'build')
        if data.get('full') is True:           # (a copy made for a Floor with the NAM A2 Full: its catalog has 383 and 517)
            built = replace(built, full=True, engine=True, full_cost=data.get('full_cost', 100),
                            engine_cost=data.get('engine_cost', 7500))
        return built
    return FloorFirmware(pedal=Path(resources, 'nam-pedal.flag').is_file(), source='build')
