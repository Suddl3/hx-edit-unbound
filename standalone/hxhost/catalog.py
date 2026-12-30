"""The models of the Floor, read from the user's own HX Edit folder or the copy of it (savedhx.py): nothing of it is shipped.

A preset names a model by a number: its place in res/Helix.sym, which also gives the order of a block's values. That
file has a row of its own for the mono and the stereo form of a model (HD2_DelayXMono, HD2_DelayXStereo); the names,
ranges, defaults and DSP loads (HelixModelDefs.bin) and the picker's lists (HX_ModelCatalog.bin) know both as HD2_DelayX.

The NAM blocks are added by standalone/parts/namcatalog.py to a copy of the four files: in the user's
folder their numbers belong to models of other devices. floor (floor_firmware.FloorFirmware) says which the Floor has.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import tempfile
from typing import Any, Iterator, Optional

import msgpack

from .editor import module

FILES = ('Helix.sym', 'HelixModelDefs.bin', 'HX_ModelCatalog.bin', 'HelixControls.json')
UNNAMED = ('Transport', 'DirectStop')   # a Shuffling Looper's: only Helix.sym lists them; the Floor keeps them as 0, a file names neither
LAST_VALUES = ('@trails', '@mic')       # kept as one more value after those Helix.sym lists
# Block kinds (a preset block's key 9) that follow from the model alone. Every block of 508 presets agrees, but for one.
OWN_KINDS = {'HD2_ImpulseResponse1024': 19, 'HD2_ImpulseResponse2048': 20, 'HD2_Synth3NoteGenerator': 23,
             'HD2_FXLoopMono1': 9, 'HD2_FXLoopMono2': 10, 'HD2_FXLoopMono3': 11, 'HD2_FXLoopMono4': 12,
             'HD2_SendMono1': 25, 'HD2_SendMono2': 26}
# The kinds HX Edit gives the blocks that no preset at hand holds: known from what it does, not from the Floor (Model.seen).
UNSEEN_KINDS = {**{f'HD2_ReturnMono{n}': 1 + n for n in (1, 2, 3, 4)}, 'HD2_ReturnStereo1_2': 6, 'HD2_ReturnStereo3_4': 7,
                'HD2_FXLoopStereo1_2': 13, 'HD2_FXLoopStereo3_4': 14, 'HD2_ImpulseResponse1024Dual': 21,
                'HD2_SendMono3': 27, 'HD2_SendMono4': 28, 'HD2_SendStereo1_2': 29, 'HD2_SendStereo3_4': 30}
LOOPER = 22                                                                    # every looper's
AMP, LEGACY_CAB, SEND_RETURN, PREAMP, LOOPERS, CAB = 1, 2, 12, 13, 15, 19       # HelixModelDefs.bin's categories

SETTING_PARTS = ('@global_params', '@powercab', '@dt', '@variax')              # the definitions of a preset's own settings


def _editor_modules():
    return tuple(module(name) for name in ('focus_view', 'nam_catalog', 'floor_firmware'))


def resources_of(hx_edit: Path) -> Path:
    """The res folder of HX Edit's folder (or that folder itself)."""
    return Path(hx_edit) / 'res' if (Path(hx_edit) / 'res').is_dir() else Path(hx_edit)


def fill(folder: Path, hx_edit: Path, floor: Any = None) -> None:
    """The four files put into a folder, with the NAM blocks the Floor has in them."""
    _, nam_catalog, floor_firmware = _editor_modules()
    floor = floor or floor_firmware.FloorFirmware()
    for name in FILES:
        shutil.copyfile(resources_of(hx_edit) / name, Path(folder) / name)
    nam_catalog.patch_catalog(Path(folder), False, floor.pedal, **nam_catalog.floor_catalog_loads(floor))


@contextmanager
def prepared(hx_edit: Path, floor: Any = None) -> Iterator[Path]:
    """A folder with the four files and the Floor's NAM blocks in them, gone afterwards."""
    with tempfile.TemporaryDirectory(prefix='hxu-catalog-') as folder:
        (Path(folder) / 'icons_models').mkdir()               # focus_view.catalog looks for pictures: none here
        fill(Path(folder), hx_edit, floor)
        yield Path(folder)


@dataclass(frozen=True)
class Param:
    """One value of a block. index: its place in the block's values, the wire's 0x1c."""
    index: int
    id: str
    name: str
    min: Any
    max: Any
    default: Any
    display: str                    # the display type: its unit and format are Catalog.controls[display]
    kind: str                       # knob, switch or steps
    whole: bool = False
    sync: Optional[dict] = None     # {'switch': index, 'note': index, 'min': n}: can follow the tempo


@dataclass(frozen=True)
class Model:
    id: int                         # the preset's number
    symbol: str                     # Helix.sym's
    base: str                       # HelixModelDefs.bin's and the picker's
    name: str
    category: str                   # the picker's, '' for one it does not list
    load: float                     # percent of one DSP, as HX Edit counts it
    stereo: Optional[bool]          # None: the model has one form only
    kind: Optional[int]             # the block kind in a preset, without an added cab; None: not known, never guessed
    value_ids: tuple                # every value of a block in order, by id
    defaults: tuple
    params: tuple                   # the controls in HX Edit's order
    cab: Optional[int] = None       # the cab HX Edit adds to this amp
    legacy_cab: Optional[int] = None
    others: tuple = ()              # (id, default) of values only the model's other form has
    unnamed: tuple = ()             # values a block has after those, which no file names
    seen: bool = True               # False: no preset at hand holds such a block, so its bytes are the Floor's to make

    def index_of(self, param_id: str) -> int:
        return self.value_ids.index(param_id)


class Catalog:
    def __init__(self, models: dict, lists: list, controls: dict, every_control: Optional[dict] = None, settings: Optional[dict] = None):
        self.models = models                                  # {preset number: Model}
        self.lists = lists                                    # [{name, folders: [{name, models: [base symbol]}]}]
        self.controls = controls                              # {display type: HX Edit's rules for showing it}
        self.every_control = every_control or {}              # the whole of HelixControls.json: also the commands' names
        self.settings = settings or {}                        # {SETTING_PARTS: {name: a control as the pages take it}}
        self.by_symbol = {model.symbol: model for model in models.values()}
        self.forms = {}                                       # {base symbol: (form,)}: what form_of() makes beside the plain one
        for model in models.values():
            if form := 'legacy' if model.cab is not None and model.legacy_cab is not None else 'dual' if model.kind == 15 else \
                    'stereo' if model.stereo and self.find(model.base).stereo is False else '':
                self.forms[model.base] = (form,)

    def __getitem__(self, model_id: int) -> Model:
        return self.models[model_id]

    def get(self, model_id: int) -> Optional[Model]:
        return self.models.get(model_id)

    def find(self, symbol: str, stereo: bool = False) -> Model:
        """The model of a picker symbol, mono or stereo where it has both. KeyError without one."""
        for name in (symbol, symbol + ('Stereo' if stereo else 'Mono'), symbol + ('Mono' if stereo else 'Stereo')):
            if name in self.by_symbol:
                return self.by_symbol[name]
        raise KeyError(symbol)

    def rules_of(self, display: str) -> dict:
        """How a display type is shown, for one that no model's control has."""
        return _editor_modules()[0]._control(self.every_control, display)

    def form_of(self, block: Any) -> str:
        """Which form of its model a preset's block is: 'stereo', 'legacy' (an amp with its older cab), 'dual' (two older
        cabs), or '' for the plain one."""
        model = self.get(block.model)
        both = model and 'stereo' in self.forms.get(model.base, ())
        return {16: 'dual', 18: 'legacy'}.get(block.kind, 'stereo' if both and model.stereo else '')

    def body(self, model_id: int, cab_id: Optional[int] = None) -> dict:
        """A new block of this model with its default values, as a preset holds it (edits.change_model's element).
        cab_id: an amp's cab, or a dual cab's second one. The Floor's own answer to a model change is to be preferred."""
        model = self.models[model_id]
        if model.kind == LOOPER:                              # (it is off, and has a form of its own)
            return {19: 7, 20: {8: model_id, 9: LOOPER, 10: False, 7: _values(model)}}
        cab = self.models[cab_id] if cab_id is not None else model if model.kind == 32 else None
        kind = model.kind
        if kind is None:
            raise KeyError(f'no block kind known for {model.symbol}')
        if cab and kind == 17:
            kind = 33 if cab.kind in (31, 32) else 18
        elif cab and kind == 15:
            kind = 16
        elif cab and kind != 32:
            raise ValueError(f'{model.symbol} takes no cab')
        body = {24: {23: bool(cab), 25: model_id, 26: cab.id if cab else -1}, 9: kind, 10: True,
                11: _values(model)}
        body.update({27: '\0'} if kind in (19, 20, 21) else {12: _values(cab) if cab else {2: 0, 3: 0, 4: []}})
        return {19: 6, 20: body}


def _values(model: Model) -> dict:
    """One half's values. The second count leaves out the one Helix.sym does not list: by this half's own model, so a
    legacy cab's is short beside an amp's full one. (The unit drops a block with a wrong count.)"""
    n = len(model.defaults) + len(model.unnamed)
    return {2: n, 3: n - (model.value_ids[-1:] != () and model.value_ids[-1] in LAST_VALUES), 4: [*model.defaults, *model.unnamed]}


def _kind(base: str, definition: dict, value_ids: tuple) -> Optional[int]:
    known = {**OWN_KINDS, **UNSEEN_KINDS}
    if base in known:
        return known[base]
    category = definition.get('category')
    if category == LOOPERS:
        return LOOPER
    if category in (AMP, PREAMP):
        return 17
    if category == LEGACY_CAB:
        return 15
    if category == CAB:
        return 32 if base.endswith('WithPan') else 31
    # An input, output, split or join; a send, return or loop not known here: each one has a kind of its own.
    if category is None or category == SEND_RETURN:
        return None
    return 8 if '@trails' in value_ids else 1


def _typed(definition: dict) -> Any:
    """A default in the type its value has in a preset (valueType 0 whole, 1 float, 2 switch)."""
    value = definition.get('default')
    change = {0: int, 1: float, 2: bool}.get(definition.get('valueType'))
    return change(value) if change and value is not None else value


def _params(focus_view: Any, definition: dict, entry: dict, ids: list, controls: dict) -> tuple:
    """focus_view.parameters for one form of a model: only the values this form has, with their places."""
    own = {**definition, 'params': [{k: v for k, v in p.items() if k != 'stereo-only'} for p in definition.get('params') or []
                                    if p.get('symbolicID') in ids]}
    out = []
    for p in focus_view.parameters(own, entry.get('params'), controls):
        sync = p.get('sync')
        out.append(Param(ids.index(p['id']), p['id'], p['name'], p['min'], p['max'], p['default'], p['display'], p['kind'],
                         p.get('whole', False), sync and {'switch': ids.index(sync['switch']), 'note': ids.index(sync['note']),
                                                          'min': sync['min']}))
    return tuple(out)


def _with_forms(lists: list, tree: dict, models: dict) -> list:
    """The picker's lists with what the editor's own page leaves out, a stock HX Edit's folders: Stereo with every model that
    has that form, Dual Legacy, and an amp with its older cab. A folder's form is what a pick there asks for (Catalog.forms).
    A model that HX Edit hides for a newer one of the same name is left out."""
    shelves = {str(c.get('name')): {str(s.get('name')): [m['id'] for m in s.get('models') or [] if m.get('id')]
                                    for s in c.get('subcategories') or []} for c in tree.get('categories') or []}
    hidden = {m['id'] for c in tree.get('categories') or [] for s in c.get('subcategories') or [] for m in s.get('models') or [] if m.get('hidden')}
    known = {model.base: model for model in models.values()}
    both = {m.base for m in models.values() if m.stereo} & {m.base for m in models.values() if m.stereo is False}
    out = []
    for group in lists:
        folders = [dict(folder) for folder in group['folders']]
        shown = [s for folder in folders for s in folder['models']]
        names = [known[s].name for s in shown]
        gone = {s for s in shown if s in hidden and names.count(known[s].name) > 1}
        stock = shelves.get(group['name'], {})
        if any(s in both for s in stock.get('Stereo', ())):
            own = {s for folder in folders if folder['name'] == 'Stereo' for s in folder['models']}
            folders = [folder for folder in folders if folder['name'] != 'Stereo']
            folders.insert(1, {'name': 'Stereo', 'form': 'stereo', 'models': [s for s in stock['Stereo'] if s in both or s in own]})
        if 'Dual Legacy' in stock:
            folders.append({'name': 'Dual Legacy', 'form': 'dual', 'models': [s for s in stock['Dual Legacy'] if s in shown]})
        if group.get('cab'):
            folders += [{'name': folder['name'] + '+Legacy', 'form': 'legacy', 'models': [s for s in folder['models'] if known[s].legacy_cab is not None]}
                        for folder in folders]
        out.append({**group, 'folders': [{**folder, 'models': [s for s in folder['models'] if s not in gone]} for folder in folders]})
    return out


def load(hx_edit: Path, floor: Any = None) -> Catalog:
    """The catalog of this HX Edit folder (the program's folder or its res)."""
    with prepared(hx_edit, floor) as folder:
        return read(folder)


def read(folder: Path) -> Catalog:
    """The catalog of a folder whose files already have the NAM blocks (prepared, or a prepared copy's res)."""
    focus_view = _editor_modules()[0]
    folder = Path(folder)
    symbols = json.loads((folder / 'Helix.sym').read_bytes())
    definitions = {d['symbolicID']: d for d in focus_view._clean(msgpack.unpackb((folder / 'HelixModelDefs.bin').read_bytes()))
                   if isinstance(d, dict) and d.get('symbolicID')}
    controls = json.loads((folder / 'HelixControls.json').read_text(encoding='utf-8', errors='replace'))
    page = focus_view.catalog(folder)                         # the picker's lists and names, by the editor's own rules
    tree = focus_view._clean(msgpack.unpackb((folder / 'HX_ModelCatalog.bin').read_bytes()))
    entries: dict = {}
    for category in tree.get('categories') or []:
        for shelf in [category, *(category.get('subcategories') or [])]:
            for entry in shelf.get('models') or []:
                if isinstance(entry, dict) and entry.get('id'):
                    entries.setdefault(entry['id'], entry)
    numbers = {row['symbol']: n for n, row in enumerate(symbols)}
    models = {}
    for n, row in enumerate(symbols):
        symbol = row['symbol']
        base, stereo = next(((name, form) for name, form in ((symbol, None), (symbol.removesuffix('Mono'), False),
                                                             (symbol.removesuffix('Stereo'), True)) if name in definitions),
                            (None, None))
        if base is None:
            continue
        definition = definitions[base]
        known = {p['symbolicID']: p for p in definition.get('params') or []}
        # A preset has no value for what only Helix.sym lists (a looper's keys, a cab's data): so in every block of 508 presets.
        listed = [p for p in row['parameters'] if p in known]
        ids = tuple(listed + [p for p in LAST_VALUES if p in known])
        shown = page['models'].get(base) or {}
        models[n] = Model(
            id=n, symbol=symbol, base=base, name=shown.get('name') or str(definition.get('name') or base),
            category=shown.get('category', ''), stereo=stereo, kind=_kind(base, definition, ids),
            # (an IR: load_320 is what the Floor counts, load what the older units do)
            load=float(definition.get('load_320') or definition.get('load_stereo' if stereo and 'load_stereo' in definition else 'load')
                       or definition.get('load_stereo') or 0.0),
            value_ids=ids, defaults=tuple(_typed(known[p]) for p in ids),
            params=_params(focus_view, definition, entries.get(base, {}), list(ids), controls),
            others=tuple((p, _typed(known[p])) for p in known if p not in ids),
            unnamed=(0,) * len([p for p in row['parameters'] if p in UNNAMED]) if definition.get('category') == LOOPERS else (),
            seen=base not in UNSEEN_KINDS and (definition.get('category') != LOOPERS or base == 'HD2_Looper'),
            cab=numbers.get(definition.get('ircablink')), legacy_cab=numbers.get(definition.get('cablink')))
    settings = {part: {p['id']: p for p in focus_view.parameters(definitions.get(part) or {}, None, controls)} for part in SETTING_PARTS}
    return Catalog(models, _with_forms(page['lists'], tree, models), page['controls'], controls, settings)
