"""Favourites in HX Edit's form and in ours. The files are made here; real ones by HXU_TEST_FAVS (a folder of .fav) and HXU_TEST_PRESETS."""
import json

import pytest

import real_data
import tone_models
from fakefloor.favourites import made_favourite
from hxhost import catalog as C
from hxhost import favfile, hxbackup, hxfiles
from hxhost.preset import Preset
from hxhost.protocol import K

CATALOG = tone_models.catalog()


def data_of(slot, name='Mine', **parts):
    return {'device': hxfiles.FLOOR, 'device_version': 0x03000000, 'favorite': {'slot0': slot, **parts}, 'meta': {'name': name}}


def fav(slot, name='Mine', **parts):
    """A .fav as HX Edit writes one."""
    return favfile.write_one(data_of(slot, name, **parts))


def only(data, catalog=CATALOG):
    [found] = favfile.read(data, catalog)
    return found


def body(found):
    return found.favourite[K.FAVOURITE_MODEL][K.BODY]


def without_ours(data):
    data['meta'].pop(favfile.KEY)
    return favfile.write_one(data)


def test_hx_edits_file_becomes_what_the_floor_takes():
    """The keys are those of the recorded answer of 0x71; a value the file lacks is the model's own."""
    found = only(fav({'@model': 'SYN_Amp', '@enabled': False, '@type': 1, 'Drive': 1}))
    assert (found.name, found.why, found.note) == ('Mine', '', '')
    assert set(found.favourite) == {K.SETTING, K.GROUP, K.NAME, K.FAVOURITE_MODEL, 0x20, 0x21, 0x23}
    assert found.favourite[K.FAVOURITE_MODEL] == {K.TYPE: 6, K.BODY: {
        24: {23: False, 25: 41, 26: -1}, 9: 17, 10: False, 11: {2: 2, 3: 2, 4: [1.0, 0.5]}, 12: {2: 0, 3: 0, 4: []}}}
    assert type(body(found)[11][4][0]) is float


def test_the_stereo_form_and_the_value_that_is_not_counted():
    stereo = only(fav({'@model': 'SYN_Tone', '@stereo': True, 'Spread': 0.25}))
    assert body(stereo)[24][25] == 9 and body(stereo)[11][4] == [0.5, 0.5, 1, 0.25]
    assert body(only(fav({'@model': 'SYN_Echo', '@trails': True})))[11] == {2: 4, 3: 3, 4: [0.5, 0.5, False, True]}


def test_a_footswitch_is_left_out_and_told():
    found = only(fav({'@model': 'SYN_One'}, bypass={'@fs_index': 3, '@fs_momentary': False}))
    assert found.favourite and 'footswitch' in found.note
    assert not only(fav({'@model': 'SYN_One'}, bypass={'@fs_index': 0, '@fs_momentary': False})).note


def test_a_second_part_is_the_cab_when_its_values_are():
    found = only(fav({'@model': 'SYN_Amp'}, slot1={'@model': 'SYN_Cab', 'Row': 3}))
    assert body(found)[24] == {23: True, 25: 41, 26: 60} and body(found)[12][4] == [3, 0.5]
    for wrong in ({'@model': 'SYN_Cab', 'Other': 3}, {'@model': 'SYN_One', 'Gain': 0.5}):
        assert not only(fav({'@model': 'SYN_Amp'}, slot1=wrong)).favourite


@pytest.mark.parametrize('slot, word', [({'@model': 'SYN_Gone'}, 'SYN_Gone'), ({'@model': 'HelixPlugin_AppDSPFlow1Input', '@type': 1}, 'which capture'),
                                        ({}, 'damaged'), (None, 'damaged'), ({'@model': 'SYN_One', 'Gain': 'x'}, 'no number'),
                                        ({'@model': 'HD2_LooperMono'}, 'looper')])
def test_what_the_floor_cannot_have_is_named_with_the_reason(slot, word):
    catalog = tone_models.catalog()
    looper = tone_models.model(500, 'HD2_LooperMono', ('A',), (0.5,), base='HD2_Looper', kind=C.LOOPER)
    catalog = C.Catalog({**catalog.models, 500: looper}, [], {})
    if slot and 'Looper' in slot['@model']:
        slot = {'@model': 'HD2_Looper'}
    found = only(fav(slot, 'Odd'), catalog)
    assert found.favourite is None and found.name == 'Odd' and word in found.why


def test_one_bad_entry_of_a_backup_does_not_hide_the_others():
    backup = hxbackup.Backup((), favourites=(data_of({'@model': 'SYN_One'}, 'A'), data_of({'@model': 'SYN_Gone'}, 'B'), {}, data_of({'@model': 'SYN_Two'}, 'C')))
    found = favfile.read(hxbackup.write(backup), CATALOG)
    assert [(one.name, bool(one.favourite)) for one in found] == [('A', True), ('B', False), ('Favourite', False), ('C', True)]


def test_ours_has_both_forms():
    made = only(fav({'@model': 'SYN_Amp', 'Drive': 0.3}, 'Lead'))
    data = favfile.entry('Lead', made.favourite, CATALOG)
    assert data['favorite']['slot0'] == {'@model': 'SYN_Amp', '@enabled': True, '@type': 1, '@bypassvolume': 1.0, 'Drive': 0.3, 'Bass': 0.5}
    assert only(favfile.write_one(data)).favourite == made.favourite
    assert favfile.same(only(without_ours(data)).favourite, made.favourite)


def test_ours_keeps_a_favourite_of_an_unknown_model():
    held = {**made_favourite(9999), 0x1C: 1}
    favourite = {K.SETTING: 0, K.FAVOURITE_MODEL: held}
    data = favfile.entry('X', favourite, CATALOG)
    assert data['favorite']['slot0']['@model'] == '' and favfile.same(only(favfile.write_one(data)).favourite, favourite)


def test_a_name_is_cut_to_what_the_floor_holds():
    assert only(fav({'@model': 'SYN_One'}, 'A name that is \u00e4 far too long')).name == 'A name that is a'


@pytest.mark.parametrize('data', [b'', b'nonsense', b'{}', b'[]', json.dumps({'schema': 'L6Preset', 'data': {}}).encode()])
def test_other_files_are_refused(data):
    with pytest.raises(hxfiles.FileProblem):
        favfile.read(data, CATALOG)


# ------------------------------------------------------------------------------------------------- real ones

@pytest.fixture(scope='module')
def real():
    floor = C._editor_modules()[2].FloorFirmware(pedal=True, lite16=True, lite14=True, full=True, engine=True)
    return C.load(real_data.path_of('HX_EDIT_DIR'), floor)


def test_real_files_of_hx_edit(real):
    paths = sorted(real_data.path_of('HXU_TEST_FAVS').rglob('*.fav'))
    assert paths
    for n, path in enumerate(paths):
        his = favfile.json_of(path.read_bytes())['data']['favorite']['slot0']
        found = only(path.read_bytes(), real)
        assert found.favourite, f'file {n}: {found.why}'
        mine = favfile.entry(found.name, found.favourite, real)['favorite']['slot0']
        assert his.keys() <= mine.keys() and all(mine[key] == pytest.approx(value) for key, value in his.items()), f'file {n}'


def test_every_block_of_real_presets_goes_out_as_a_favourite_and_back(real):
    other = 0
    for path in real_data.preset_files():
        preset = Preset.decode(path.read_bytes())
        for block in preset.blocks():
            held = preset.value(Preset.path_of(block.grid))
            if held[19] != favfile.BLOCK:
                continue
            favourite = favfile._held('x', held)
            found = only(without_ours(favfile.entry('x', favourite, real)), real)
            if not favfile.same(found.favourite, favourite):
                there, back = held[20], body(found)     # (a few presets of older firmware write "no cab" as 65535, one block has a kind of its own)
                assert back[11] == favourite[K.FAVOURITE_MODEL][K.BODY][11] and (there[24][26] == 65535 or there[9] != back[9])
                other += 1
    assert other < 10
