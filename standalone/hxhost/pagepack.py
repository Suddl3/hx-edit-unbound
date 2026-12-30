"""What a page is sent when it has loaded: CONTRACT.md section 2, in its order. Everything comes from the user's own HX
Edit folder or the copy of it (savedhx.py), the editor's own modules and the choices kept in the standalone editor's folder."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
import shutil
from typing import Any, Optional

from . import catalog as models
from .choices import Choices
from .editor import module

log = logging.getLogger(__name__)

PICTURES = 'icons_models_3d'                                # the name focus_view.art_folders looks for
PAGES = ('workbench', 'focus')


def prepare(hx_edit: Path, folder: Path, floor: Any = None, real_names: bool = False) -> Path:
    """The folder the catalogs are read from, made new or brought up to date: HX Edit's four files with the Floor's NAM
    blocks, and the model pictures (the editor's 3D ones, HX Edit's own where there is none).
    real_names: the models under the names of the gear they model."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    models.fill(folder, hx_edit, floor)
    module('nam_catalog').name_copy(folder, real_names)
    stock, made = models.resources_of(hx_edit) / 'icons_models', folder / PICTURES
    ours = {p.name: p for p in module('nam_catalog').MODEL_ART.glob('*.png')}
    wanted = {p.name: ours.get(p.name, p) for p in stock.glob('*.png') if not p.name.startswith('CHAIN')}
    word = json.dumps({name: [str(p), p.stat().st_size, p.stat().st_mtime_ns] for name, p in sorted(wanted.items())})
    note = folder / 'pictures.json'
    if not note.is_file() or note.read_text(encoding='utf-8') != word:
        shutil.rmtree(made, ignore_errors=True)
        made.mkdir(exist_ok=True)                           # (a file in it may be held open)
        for name, picture in wanted.items():
            shutil.copyfile(picture, made / name)
        note.write_text(word, encoding='utf-8')             # (last: a copy that was cut short is made again)
    return folder


def small_real_gear(resources: Path, pictures: str, art: Path) -> Path:
    """The model pictures at HX Edit's sizes with the real gear of the pack `art` in place of the renders it has a photo for:
    a folder beside PICTURES, one for each pack (pictures: "named" or "plain"), made once."""
    catalog, renders = module('nam_catalog'), resources / PICTURES
    made, note = resources / f'{PICTURES}_{pictures}', resources / f'pictures_{pictures}.json'
    photos = {name: photo for name, render in catalog.model_renders().items() if (photo := catalog.real_gear_picture(art, render))}
    word = json.dumps([(resources / 'pictures.json').read_text(encoding='utf-8'),
                       {name: [str(p), p.stat().st_size, p.stat().st_mtime_ns] for name, p in sorted(photos.items())}])
    if note.is_file() and note.read_text(encoding='utf-8') == word and made.is_dir():
        return made
    note.unlink(missing_ok=True)
    shutil.rmtree(made, ignore_errors=True)
    made.mkdir(exist_ok=True)                               # (a file in it may be held open)

    def make(render: Path) -> None:
        photo = photos.get(render.name)
        if not (photo and catalog.fit_real_gear(photo, render, made / render.name)):
            shutil.copyfile(render, made / render.name)
    with ThreadPoolExecutor() as several:
        list(several.map(make, sorted(renders.glob('*.png'))))
    note.write_text(word, encoding='utf-8')
    return made


def _addressed(value: Any, pictures: str) -> Any:
    """The catalog with addresses of their own for this pack's pictures: a page keeps a picture by its address."""
    if isinstance(value, dict):
        return {key: _addressed(each, pictures) for key, each in value.items()}
    if isinstance(value, list):
        return [_addressed(each, pictures) for each in value]
    if isinstance(value, str) and value.startswith(tuple(f'https://{module("focus_view").HOSTS[name]}/' for name in ('models', 'realgear'))):
        return f'{value}?{pictures}'
    return value


class PagePack:
    """resources: prepare()'s folder. firmware: what the Floor said of itself (floor_firmware.FloorFirmware). known: the
    models of that folder (catalog.Catalog), where they are read already."""

    def __init__(self, resources: Path, choices: Choices, firmware: Any = None, known: Any = None):
        self.resources, self.choices, self._known = Path(resources), choices, known
        self._focus, self._workbench = module('focus_view'), module('workbench')
        firmware = firmware or module('floor_firmware').FloorFirmware()
        costs = module('dsp_costs')
        self.costs = costs.DspCosts(choices.folder / 'dsp-costs.json', costs.firmware_of(firmware), costs.declared_of(firmware))
        facts = module('floor_firmware')
        self.store = {'storeSlots': None, 'rows': [], 'variants': None, 'lite': bool(facts.lite_store(firmware)),
                      'pedal': bool(facts.pedal_store(firmware)) and not facts.lite_store(firmware)}
        self._catalog: Optional[dict] = None
        self._folders: Optional[dict] = None

    def catalog(self) -> dict:
        """The pages' catalog; Focus Mode's has less in it but reads the same."""
        if self._catalog is None:
            known = self._models()
            self._catalog = {**self._focus.catalog(self.resources, self.choices.settings, self._shown()), **self._workbench.extras(self.resources),
                             'lists': known.lists, 'forms': known.forms, 'loads': self._loads(), 'stereoLoads': self._stereo_loads()}
            if 'realgear' in self.folders():
                self._catalog = _addressed(self._catalog, self.choices.pictures or 'real')
        return self._catalog

    def _models(self) -> Any:
        if self._known is None:
            self._known = models.read(self.resources)
        return self._known

    def _loads(self) -> dict:
        """What each model takes of a DSP, in the form a new block of it gets: as dspload.py counts it for the Floor. (HX Edit's
        list has none for a model with a stereo form only, and an older unit's for an IR.)"""
        known = self._models()
        return {base: known.find(base).load for base in {model.base for model in known.models.values()}}

    def _stereo_loads(self) -> dict:
        """What a model's stereo form takes, where that is not its loads."""
        known, loads = self._models(), self._loads()
        return {base: load for base in loads if (load := known.find(base, True).load) != loads[base]}

    def _shown(self) -> Optional[dict]:
        """The pictures worked out from the Floor's and the ones chosen here (Choices.follow)."""
        pictures = self.choices.pictures
        return None if pictures is None else {'pictures': pictures}

    def folders(self) -> dict:
        """{name: folder} of the pictures the catalog names; the pages' own folder is the app's to know."""
        if self._folders is None:
            found = self._focus.art_folders(self.resources, self.choices.settings, self._shown())
            if 'realgear' in found and (self.resources / 'pictures.json').is_file():
                try:
                    found['models'] = small_real_gear(self.resources, self.choices.pictures or 'real', Path(found['realgear']))
                except OSError as error:                    # (the renders stay)
                    log.warning('no small pictures of the real gear: %s', error)
            self._folders = {name: str(folder) for name, folder in found.items() if name != 'app'}
        return dict(self._folders)

    def of_firmware(self) -> list:
        """The messages that differ from one firmware to another."""
        return [{'type': 'folders', 'folders': self.folders()}, {'type': 'catalog', 'catalog': self.catalog()},
                {'type': 'store', 'store': self.store}, self._costs()]

    def _costs(self) -> dict:
        return {'type': 'dspCosts', 'costs': dict(self.costs.costs)}

    def first(self, page: str, state: Optional[dict] = None, dsp: Optional[list] = None) -> list:
        """The lines for the app when a page is ready. state, dsp: as they stand, where they are known; without a state the
        page draws nothing until one is sent."""
        if page not in PAGES:
            raise ValueError(f'no such page: {page}')
        messages = [{'type': 'catalog', 'catalog': self.catalog()},
                    {'type': 'look', 'look': self._focus.look_view(self.choices.settings)}, {'type': 'store', 'store': self.store}]
        if state is not None:
            messages.append({'type': 'state', 'state': state})
        if dsp is not None:
            messages.append({'type': 'dsp', 'dsp': dsp})
        if page == 'workbench':
            messages += [self.choices.options(), self.choices.pins(), self.choices.prefs(),
                         {'type': 'previews', 'previews': []}, self._costs()]
        return [{'type': 'folders', 'folders': self.folders()}, *({'type': 'post', 'page': page, 'message': m} for m in messages)]
