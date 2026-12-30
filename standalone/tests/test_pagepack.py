import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from hxhost import catalog
from hxhost.choices import Choices
from hxhost.editor import module
from hxhost.pagepack import PagePack, prepare
import real_data




def test_choices_are_kept_in_our_own_folder_and_come_back(tmp_path):
    choices = Choices(tmp_path / 'own')
    assert not choices.file.exists()
    assert choices.keep('pin', {'setlist': 2, 'number': 5, 'on': True}) == [{'type': 'pins', 'pins': ['2:5']}]
    assert choices.keep('layout', 'stage')[0]['options']['layout'] == 'stage'
    assert choices.keep('drawerWidth', 5000)[0]['options']['drawerWidth'] == 640
    assert choices.options()['options']['classic'] is False      # (HX Edit's own screen is not here)
    assert choices.keep('scenePin', False)[0]['options']['scenePin'] is False
    assert choices.keep('unsavedNote', {'key': '2:5', 'word': '0123abcd'}) == []
    assert choices.keep('prefs', {'levels': {'metric': 'peak'}})[0]['prefs']['levels']['metric'] == 'peak'
    again = Choices(tmp_path / 'own')
    assert again.pins()['pins'] == ['2:5'] and again.prefs()['prefs']['unsaved'] is None     # (the Floor says it)
    assert again.prefs()['prefs']['levels']['metric'] == 'peak' and again.options()['options']['layout'] == 'stage'
    assert [p.name for p in (tmp_path / 'own').iterdir()] == ['settings.json']


@pytest.mark.parametrize('name, value', [('pin', {'setlist': 9, 'number': 5, 'on': True}), ('layout', 'classic'), ('scenePin', 1),
                                         ('drawerWidth', 'wide'), ('prefs', []), ('save', None)])
def test_a_request_that_is_not_one_is_refused_and_writes_nothing(tmp_path, name, value):
    choices = Choices(tmp_path)
    assert choices.keep(name, value) is None and list(tmp_path.iterdir()) == []


def test_a_broken_settings_file_is_as_none(tmp_path):
    (tmp_path / 'settings.json').write_text('{"presetPins"', encoding='utf-8')
    assert Choices(tmp_path).settings == {}


@pytest.mark.parametrize('damaged', [b'{"presetPins": ["0:3"', b'', b'[]', bytes(40), b'{"a": "\xff"}'])
def test_a_damaged_settings_file_is_put_aside_and_said(tmp_path, damaged):
    file, aside = tmp_path / 'settings.json', tmp_path / 'settings.json.damaged'
    aside.write_bytes(b'an earlier one')
    file.write_bytes(damaged)
    choices = Choices(tmp_path)
    choices.save({'storeSeen': 1})
    assert aside.read_bytes() == b'an earlier one' and (tmp_path / 'settings.json.damaged 2').read_bytes() == damaged
    assert json.loads(file.read_text()) == {'storeSeen': 1} and 'settings.json.damaged 2' in choices.trouble[1]
    assert Choices(tmp_path).trouble is None


def _held_open(file):
    """As a program that shares it with nobody; gives how to let it go."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    kernel.CreateFileW.restype = wintypes.HANDLE
    handle = kernel.CreateFileW(str(file), 0x80000000, 0, None, 3, 0, None)
    return lambda: kernel.CloseHandle(wintypes.HANDLE(handle))


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows refuses to read a file that another program keeps for itself')
def test_a_settings_file_held_by_another_program_is_read_later_or_left(tmp_path, monkeypatch):
    Choices(tmp_path).save({'presetPins': ['0:3']})
    file = tmp_path / 'settings.json'
    before, free = file.read_bytes(), _held_open(file)
    threading.Timer(0.2, free).start()
    choices = Choices(tmp_path)
    assert choices.settings == {'presetPins': ['0:3']} and choices.trouble is None
    monkeypatch.setattr('hxhost.whole.PATIENCE', 0.1)
    free = _held_open(file)
    choices = Choices(tmp_path)
    assert choices.settings == {} and choices.trouble
    choices.save({'storeSeen': 2})
    free()
    choices.save({'storeSeen': 3})
    assert choices.settings == {'storeSeen': 3} and file.read_bytes() == before and [p.name for p in tmp_path.iterdir()] == ['settings.json']


def test_the_settings_are_on_the_disk_before_they_take_the_others_place(tmp_path, monkeypatch):
    did, sync, replace = [], os.fsync, os.replace
    monkeypatch.setattr(os, 'fsync', lambda handle: (did.append('sync'), sync(handle))[1])
    monkeypatch.setattr(os, 'replace', lambda one, other: (did.append('replace'), replace(one, other))[1])
    Choices(tmp_path).save({'storeSeen': 1})
    assert did == ['sync', 'replace']


def test_no_frida_and_nothing_of_the_owners_settings_is_touched():
    code = ("import sys; opened = []\n"
            "sys.addaudithook(lambda e, a: opened.append(str(a[0])) if e == 'open' else None)\n"
            "import hxhost.pagestate, hxhost.pagepack as p; from hxhost.choices import Choices; from pathlib import Path\n"
            "import tempfile\n"
            "with tempfile.TemporaryDirectory() as t:\n"
            "    pack = p.PagePack(Path(t), Choices(t)); pack.folders(); pack.choices.options(); pack.choices.prefs()\n"
            "    try: pack.first('workbench')\n"
            "    except FileNotFoundError: pass\n"      # (no HX Edit files there)
            "assert 'frida' not in sys.modules\n"
            "assert not [o for o in opened if o.endswith(('settings.json', 'dsp-costs.json')) and 'HX Edit NAM' in o]\n")
    subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).parents[1], check=True, timeout=30)


@pytest.fixture(scope='module')
def pack(tmp_path_factory):
    folder = tmp_path_factory.mktemp('own')
    firmware = module('floor_firmware').FloorFirmware(pedal=True, lite16=True, lite14=True, full=True, engine=True)
    return PagePack(prepare(real_data.path_of('HX_EDIT_DIR'), folder / 'catalog', firmware), Choices(folder), firmware)


def test_the_whole_first_send_opens_nothing_of_the_owners_editor(pack):
    opened = []
    sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == 'open' else None)
    fresh = PagePack(pack.resources, Choices(pack.choices.folder / 'fresh'))
    assert len(fresh.first('workbench')) == 9 and len(fresh.first('focus')) == 4
    assert any('HelixModelDefs' in name for name in opened) and not [name for name in opened if 'HX Edit NAM' in name]


def test_the_messages_come_in_the_contracts_order(pack):
    lines = pack.first('workbench', state={'blocks': []}, dsp=[None, None])
    assert lines[0]['type'] == 'folders' and 'app' not in lines[0]['folders'] and {'models', 'captures', 'scenes'} <= set(lines[0]['folders'])
    assert all(line['type'] == 'post' and line['page'] == 'workbench' for line in lines[1:])
    order = ['catalog', 'look', 'store', 'state', 'dsp', 'options', 'pins', 'prefs', 'previews', 'dspCosts']
    assert [line['message']['type'] for line in lines[1:]] == order
    assert [line['message']['type'] for line in pack.first('focus')[1:]] == ['catalog', 'look', 'store']
    json.dumps(lines, allow_nan=False)
    with pytest.raises(ValueError):
        pack.first('else')


def test_every_picture_the_catalog_names_is_there(pack):
    folders, catalog = pack.folders(), pack.catalog()
    from urllib.parse import unquote, urlsplit
    urls = {u for m in catalog['models'].values() for u in m['pictures']} | {u for s in catalog['scenes'].values() for u in s['pictures']}
    assert len(urls) > 200
    missing = [u for u in urls if not (Path(folders[urlsplit(u).hostname.split('.')[0]]) / unquote(urlsplit(u).path[1:])).is_file()]
    assert missing == []
    assert catalog['inputs'] and catalog['outputs'] and catalog['loads']['HD2_AmpNAMLite'] == 36.0


def test_every_model_has_what_the_floor_counts_for_it(pack):
    known, loads = catalog.read(pack.resources), pack.catalog()['loads']
    offered = [s for l in known.lists for f in l['folders'] for s in f['models']]
    assert offered and [s for s in offered if loads.get(s) != known.find(s).load] == []
    assert round(loads['HD2_ReverbHall'], 2) == 7.93 and loads['HD2_ImpulseResponse1024'] == 2.5      # (stereo only; not an older unit's 7)


def test_every_model_has_what_it_takes_in_place_of_a_stereo_block(pack):
    known, shown = catalog.read(pack.resources), pack.catalog()
    both = [s for l in known.lists for f in l['folders'] for s in f['models'] if known.find(s).stereo is False and known.find(s, True).stereo]
    assert len(both) > 20 and any(shown['loads'][s] != known.find(s, True).load for s in both)
    assert [s for s in both if shown['stereoLoads'].get(s, shown['loads'][s]) != known.find(s, True).load] == []
    assert all(known.find(s, True).stereo for s in shown['stereoLoads'])               # (a model with one form has one figure)


def test_the_pictures_are_copied_once(pack):
    picture = next((pack.resources / 'icons_models_3d').iterdir())
    before = picture.stat().st_ctime_ns
    prepare(real_data.path_of('HX_EDIT_DIR'), pack.resources)
    assert picture.stat().st_ctime_ns == before
    (pack.resources / 'pictures.json').write_text('', encoding='utf-8')
    picture.unlink()
    prepare(real_data.path_of('HX_EDIT_DIR'), pack.resources)
    assert picture.is_file()


def test_real_gear_names_are_there_at_the_next_start(tmp_path):
    choices = Choices(tmp_path / 'own')
    assert choices.keep('realNames', 'realNames')[0]['options']['realNames'] is True
    assert Choices(tmp_path / 'own').settings['realNames'] is True
    folder = tmp_path / 'catalog'
    prepare(real_data.path_of('HX_EDIT_DIR'), folder)
    symbol = 'HD2_AmpA30FawnBrt'
    plain = PagePack(folder, choices).catalog()['models'][symbol]['name']
    prepare(real_data.path_of('HX_EDIT_DIR'), folder, None, True)
    assert PagePack(folder, choices).catalog()['models'][symbol]['name'] != plain
    prepare(real_data.path_of('HX_EDIT_DIR'), folder)
    assert PagePack(folder, choices).catalog()['models'][symbol]['name'] == plain
    assert choices.keep('realNames', 'realNames')[0]['options']['realNames'] is False


def _real_gear(folder: Path, colour: str) -> Path:
    """An art pack of two pictures: of the Weeper, and of a render no model has."""
    from PIL import Image
    folder.mkdir(parents=True)
    for name in ('wah_weeper', 'nothing'):
        Image.new('RGBA', (300, 200), colour).save(folder / f'{name}.png')
    return folder


def _weeper(pack) -> list:
    return next(m['pictures'] for m in pack.catalog()['models'].values() if any('Weeper.png' in url for url in m['pictures']))


def test_real_gear_is_shown_in_the_chain_too(pack, tmp_path):
    from PIL import Image
    first, small = 'FX_HX_WAH_Weeper.png', 'VOL_HX_VolumePedal.png'
    seen = {}
    for pictures, colour in (('named', 'red'), ('plain', 'blue'), ('3d', None)):
        choices = Choices(tmp_path / pictures)
        choices.pictures = pictures
        if colour:
            folder = _real_gear(tmp_path / 'art' / pictures, colour).parent
            choices.settings.update(realNames=True, showGearAs='real-' + pictures, realGearArt={'folder': str(folder), 'variant': pictures})
        shown = PagePack(pack.resources, choices)
        models = Path(shown.folders()['models'])
        with Image.open(models / first) as picture, Image.open(pack.resources / 'icons_models_3d' / first) as render:
            assert picture.size == render.size
            seen[pictures] = picture.convert('RGBA').getpixel((picture.width // 2, picture.height // 2))
        assert (models / small).read_bytes() == (pack.resources / 'icons_models_3d' / small).read_bytes()       # (no photo of it)
        seen[pictures + ' url'] = _weeper(shown)
    assert seen['named'] == (255, 0, 0, 255) and seen['plain'] == (0, 0, 255, 255) and seen['3d'] not in (seen['named'], seen['plain'])
    # (a page keeps a picture by its address: each choice has its own)
    addresses = [set(seen[f'{p} url']) for p in ('named', 'plain', '3d')]
    assert len(addresses[0]) == len(addresses[1]) == 2 and not addresses[0] & addresses[1] and not addresses[2] & (addresses[0] | addresses[1])


def test_the_small_real_gear_is_made_once_for_each_pack(pack, tmp_path, monkeypatch):
    choices = Choices(tmp_path / 'own')
    choices.pictures = 'named'
    folder = _real_gear(tmp_path / 'art' / 'named', 'red')
    choices.settings.update(realNames=True, showGearAs='real-named', realGearArt={'folder': str(folder.parent), 'variant': 'named'})
    catalog, made = module('nam_catalog'), []
    fit = catalog.fit_real_gear
    monkeypatch.setattr(catalog, 'fit_real_gear', lambda *given: (made.append(given[0].name), fit(*given))[1])
    PagePack(pack.resources, choices).folders()
    count = len(made)
    assert set(made) == {'wah_weeper.png'}
    PagePack(pack.resources, choices).folders()
    assert len(made) == count
    from PIL import Image
    Image.new('RGBA', (320, 200), 'green').save(folder / 'wah_weeper.png')       # (another version of the pack)
    PagePack(pack.resources, choices).folders()
    assert len(made) == 2 * count


def test_small_pictures_that_cannot_be_made_leave_the_catalog_as_it_is(pack, tmp_path, monkeypatch):
    choices = Choices(tmp_path / 'own')
    choices.pictures = 'named'
    folder = _real_gear(tmp_path / 'art' / 'named', 'red')
    choices.settings.update(realNames=True, showGearAs='real-named', realGearArt={'folder': str(folder.parent), 'variant': 'named'})

    def full(*_):
        raise OSError('no space')
    monkeypatch.setattr('hxhost.pagepack.small_real_gear', full)
    shown = PagePack(pack.resources, choices)
    assert shown.folders()['models'] == str(pack.resources / 'icons_models_3d') and shown.catalog()['models']


def test_a_folder_of_small_pictures_that_could_not_be_emptied_is_filled_again(pack, tmp_path, monkeypatch):
    folder = _real_gear(tmp_path / 'art' / 'plain', 'blue')
    (pack.resources / 'icons_models_3d_other').mkdir()
    monkeypatch.setattr('hxhost.pagepack.shutil.rmtree', lambda *_, **__: None)      # (a file in it is held open)
    from hxhost.pagepack import small_real_gear
    assert len(list(small_real_gear(pack.resources, 'other', folder).glob('*.png'))) > 200
