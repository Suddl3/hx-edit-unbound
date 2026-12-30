import collections
from dataclasses import replace

import pytest

from hxhost import catalog as C
from hxhost import preset as P
import real_data


@pytest.fixture(scope='module')
def catalog():
    floor = replace(C._editor_modules()[2].FloorFirmware(), pedal=True, lite16=True, lite14=True, full=True, engine=True)
    return C.load(real_data.path_of('HX_EDIT_DIR'), floor)


def test_model_numbers_names_and_forms(catalog):
    model = catalog.find('HD2_DelayTransistorTape')
    assert model.symbol == 'HD2_DelayTransistorTapeMono' and model.stereo is False and model.kind == 8
    assert catalog[model.id] is model and model.category == 'Delay'
    stereo = catalog.find('HD2_DelayTransistorTape', stereo=True)
    assert stereo.stereo and stereo.load > model.load
    assert model.value_ids[-1] == '@trails' and 'Spread' not in model.value_ids and 'Spread' in stereo.value_ids


def test_parameters_have_their_place_range_and_unit(catalog):
    model = catalog.find('HD2_DelayTransistorTape')
    time = next(p for p in model.params if p.id == 'Time')
    assert time.index == 0 and time.kind == 'knob' and time.min < time.default < time.max
    assert catalog.controls[time.display]
    assert model.value_ids[time.sync['switch']] == 'TempoSync1' and model.value_ids[time.sync['note']] == 'SyncSelect1'


def test_the_nam_blocks_are_in(catalog):
    lite = catalog[380]
    assert (lite.symbol, lite.kind, lite.value_ids[0]) == ('HD2_AmpNAMLite', 17, 'Index')
    assert lite.load == 36.0 and len(lite.defaults) == 8


def test_which_nam_blocks_the_floor_has_is_its_own_word(catalog):
    assert {380, 383, 516, 517, 572, 768} <= {m.id for m in catalog.models.values() if 'AmpNAM' in m.symbol}
    assert catalog[517].load == 75.0 and catalog[768].load == 7.5 and catalog[383].kind == 17
    plain = C.load(real_data.path_of('HX_EDIT_DIR'))
    assert {m.id for m in plain.models.values() if 'AmpNAM' in m.symbol} == {380}


def test_new_blocks(catalog):
    amp = next(m for m in catalog.models.values() if m.kind == 17 and m.cab is not None and m.legacy_cab is not None)
    assert catalog.body(amp.id)[20][9] == 17
    assert catalog.body(amp.id, amp.cab)[20][9] == 33 and catalog.body(amp.id, amp.legacy_cab)[20][9] == 18
    dual = next(m for m in catalog.models.values() if m.kind == 32)
    assert catalog.body(dual.id)[20][24] == {23: True, 25: dual.id, 26: dual.id}
    assert catalog.body(catalog.find('HD2_ImpulseResponse1024').id)[20][27] == '\0'


def test_every_listed_model_is_found(catalog):
    listed = [s for group in catalog.lists for folder in group['folders'] for s in folder['models']]
    assert len(listed) > 300
    for symbol in listed:
        assert catalog.find(symbol).params is not None


# Blocks a real preset holds otherwise: old ones with fewer values or an older kind, and the NAM Full's engine, which the
# Floor makes itself, with seven values more than the catalog's one.
OTHERWISE = {'HD2_AmpNAMEngine', 'HD2_SynthSubtractiveStereo', 'VIC_FeedbackSimMono', 'HD2_ReverbNonLinearMono',
             'HD2_Synth3NoteGeneratorMono'}


def shape(body):
    """A block's form without its values: kind, keys, and each half's counts and types."""
    return body[9], list(body), [(half[2], half[3], list(map(type, half[4]))) for half in (body[11], body.get(12)) if half]


def test_new_blocks_look_like_the_floors_own(catalog):
    odd, seen, kinds = collections.Counter(), 0, set()
    for path in real_data.preset_files():
        preset = P.Preset.decode(path.read_bytes())
        for block in preset.blocks():
            model = catalog.get(block.model)
            if block.type != 'block' or model is None:
                continue
            old = preset.value(preset.path_of(block.grid) + (20,))
            new = catalog.body(block.model, block.cab if old[24][23] else None)[20]
            seen += 1
            kinds.add(old[9])
            if shape(new) != shape(old):
                odd[model.symbol] += 1
    assert seen > 3000 and {8, 15, 16, 17, 18, 19, 31, 32, 33} <= kinds
    assert set(odd) <= OTHERWISE, odd


def test_every_model_of_the_picker_has_a_kind_and_a_load(catalog):
    listed = [catalog.find(s, form) for group in catalog.lists for folder in group['folders'] for s in folder['models'] for form in (False, True)]
    assert not [m.symbol for m in listed if m.kind is None or not m.load]
    kinds = [catalog.find(f'HD2_{name}').kind for name in ('ReturnMono4', 'ReturnStereo1_2', 'FXLoopStereo3_4', 'SendMono3', 'SendStereo3_4')]
    assert kinds == [5, 6, 14, 27, 30] and len({m.kind for m in listed if m.kind in range(2, 15) or m.kind in range(25, 31)} - {8}) == 18
    assert all(m.kind == 22 for m in catalog.models.values() if 'Looper' in m.symbol)
    assert {s: len(catalog.body(catalog.find(s).id)[20][7][4]) for s in ('HD2_LooperOneSwitch', 'ShufflingLooper', 'VIC_LooperShuffling')} == {
        'HD2_LooperOneSwitch': 4, 'ShufflingLooper': 13, 'VIC_LooperShuffling': 16}      # (as the Floor's own have)


def test_the_lists_have_hx_edits_folders_for_the_other_forms(catalog):
    folders = {(group['name'], folder['name']): folder for group in catalog.lists for folder in group['folders']}
    stereo = folders['Distortion', 'Stereo']
    assert stereo['form'] == 'stereo' and set(stereo['models']) == set(folders['Distortion', 'Mono']['models'])
    assert folders['Modulation', 'Stereo']['models'] and [f['name'] for g in catalog.lists if g['name'] == 'Modulation' for f in g['folders']] == ['Mono', 'Stereo', 'Legacy']
    assert folders['Cab', 'Dual Legacy']['form'] == 'dual' and folders['Cab', 'Dual Legacy']['models'] == folders['Cab', 'Single Legacy']['models']
    assert folders['Amp+Cab', 'Bass+Legacy'] == {**folders['Amp+Cab', 'Bass'], 'name': 'Bass+Legacy', 'form': 'legacy'}
    for (_, name), folder in folders.items():
        if folder.get('form') in ('legacy', 'dual'):
            assert all(catalog.forms[s] == (folder['form'],) for s in folder['models'])
    loopers = folders['Looper', 'Mono']['models']
    assert len(loopers) == len({catalog.find(s).name for s in loopers}) == 3 and set(folders['Looper', 'Stereo']['models']) == set(loopers)


def test_the_form_of_every_real_block_is_one_that_can_be_made(catalog):
    found = collections.Counter()
    for path in real_data.preset_files():
        for block in P.Preset.decode(path.read_bytes()).blocks():
            if form := catalog.form_of(block):
                assert form in catalog.forms[catalog[block.model].base]
                found[form] += 1
    assert set(found) == {'stereo', 'legacy', 'dual'}


def test_what_no_preset_showed_is_marked(catalog):
    found = {catalog[b.model].base for path in real_data.preset_files() for b in P.Preset.decode(path.read_bytes()).blocks() if catalog.get(b.model)}
    unseen = {m.base for m in catalog.models.values() if not m.seen}
    assert len(unseen) == 16 and not unseen & found
