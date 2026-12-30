"""Presets of other devices, all of them made up here, for a Helix Floor."""
import json

import pytest

from hxhost import hxfiles as F
from hxhost import otherdevices as O
from hxhost import tone
from hxhost.preset import Preset
from proven import check_what_is_proven
import tone_models

EFFECTS, STOMP, XL, RACK, LT = 2162693, 2162694, 2162699, 2162690, 2162692
GATE = {'noiseGate': True, 'threshold': -50.0, 'decay': 0.25}


@pytest.fixture
def catalog():
    return tone_models.catalog()


def block(place, model='SYN_One', lane=0, **values):
    return {'@model': model, '@enabled': True, '@path': lane, '@position': place, '@type': 0, **values}


def on(switch, label='One', **more):
    return {'@fs_index': switch, '@fs_enabled': True, '@fs_label': label, '@fs_ledcolor': 5, '@fs_momentary': False, **more}


def moved(number, low=0.0, high=1.0, **more):
    return {'@controller': number, '@min': low, '@max': high, **more}


def shot(name, **values):
    """values: {block: its Gain}"""
    return {'@name': name, '@tempo': 120.0, '@valid': True, '@pedalstate': 2, '@ledcolor': 0,
            'controllers': {'dsp0': {block: {'Gain': {'@fs_enabled': False, '@value': value}} for block, value in values.items()}}}


def made(*blocks, shape='A', send=0, kind=True, **more):
    """An HX Stomp's tone: block0, block1 ... on its one path."""
    return {'dsp0': {'inputA': {'@model': 'HelixStomp_AppDSPFlowInput', '@input': 1, **GATE},
                     'inputB': {'@model': 'HelixStomp_AppDSPFlowInput', '@input': 0, **GATE},
                     'outputA': {'@model': 'HelixStomp_AppDSPFlowOutputMain', '@output': 1, 'pan': 0.5, 'gain': -3.0},
                     'outputB': {'@model': 'HelixStomp_AppDSPFlowOutputSend', '@output': send, 'pan': 0.5, 'gain': 0.0, 'Type': kind},
                     'split': {'@model': 'HD2_AppDSPFlowSplitY', '@enabled': True, '@position': 1},
                     'join': {'@model': 'HD2_AppDSPFlowJoin', '@enabled': True, '@position': 8},
                     **{f'block{n}': one for n, one in enumerate(blocks)}},
            'dsp1': {}, 'global': {'@topology0': shape, '@topology1': 0, '@current_snapshot': 0, '@tempo': 98.0}, **more}


def imported(found, catalog, device=STOMP):
    """(the preset, the one note or None); it is a good one, and the same after an export."""
    preset, notes = F.FilePreset('X', json.loads(json.dumps(found)), device=device).preset(catalog)
    check_what_is_proven(preset)
    again, none = tone.preset_of(json.loads(json.dumps(tone.tone_of(preset, catalog))), catalog)
    assert tone.tone_of(again, catalog) == tone.tone_of(preset, catalog) and not none and len(notes) <= 1
    return preset, notes[0] if notes else None


@pytest.mark.parametrize('device, name, number, count', [(STOMP, 'HX Stomp', 9, 3), (XL, 'HX Stomp XL', 12, 4)])
def test_the_snapshots_values_stay_the_snapshots(catalog, device, name, number, count):
    held = {f'snapshot{n}': shot(f'Part {n}', block0=0.1 * (n + 1)) for n in range(count)}
    preset, note = imported(made(block(0, Gain=0.1), block(1, 'SYN_Two'), controller={'dsp0': {'block0': {'Gain': moved(number)}}}, **held), catalog, device)
    [found] = preset.controllers()
    assert (found.source, found.grid, found.param) == (19, 1, 0)
    shots = preset.snapshots()
    assert [round(one.values[found.number], 3) for one in shots[:count]] == [0.1, 0.2, 0.3, 0.4][:count]
    assert [one.valid for one in shots] == [True] * count + [False] * (8 - count) and preset.value((5, 16)) == 98.0
    assert note == f'made on an {name}, and nothing in it had to be changed.'


def test_path_2_is_a_new_presets_whatever_the_file_says_of_it(catalog):
    for shape in (0, '', None):
        found = made(block(0))
        found['global']['@topology1'] = shape
        route = imported(found, catalog)[0].routing()
        assert (route[1].topology, route[1].inputs[0].source, route[1].outputs[0].target, route[1].outputs[1].target) == (0, 0, 1, 0)
        assert (route[0].inputs[0].source, route[0].inputs[0].values, route[0].outputs[0].target, route[0].outputs[0].values) == (1, [True, -50.0, 0.25], 1, [0.5, -3.0])
    with pytest.raises(tone.ToneError, match='second path'):
        imported({**made(block(0)), 'dsp1': {'block0': block(0)}}, catalog)


def test_a_switch_keeps_all_that_is_on_it(catalog):
    found = made(block(0), block(1, 'SYN_Two'), footswitch={'dsp0': {'block1': on(2, 'Two', **{'@fs_primary': True})}},
                 controller={'dsp0': {'block0': {'Gain': moved(4, **on(0))}, 'block1': {'Gain': moved(1)}}})
    del found['controller']['dsp0']['block0']['Gain']['@fs_index']
    preset, note = imported(found, catalog)
    assert [(use.switch + 1, use.kind, use.grid) for use in preset.switches()] == [(2, 'bypass', 2), (2, 'value', 1)]
    assert sorted((one.source, one.grid) for one in preset.controllers()) == [(1, 2), (7, 1)] and 'nothing' in note


def test_switches_that_are_the_floors_own_move_with_all_that_is_on_them(catalog):
    command = {'@command': 15, '@behavior': 0, '@press': 2, '@relhold': 0, '@fs_label': 'Verse', '@fs_ledcolor': 7, '@fs_enabled': False, '@fs_primary': True}
    held = {f'snapshot{n}': {**shot('S'), 'commands': {'commandFS6': {**command, '@fs_enabled': n == 1}}} for n in range(4)}
    found = made(block(0), block(1), block(2), footswitch={'dsp0': {'block0': on(1, 'First'), 'block1': on(8, 'Last')}},
                 **{f'commandFS{n}': command for n in (4, 6)}, **held)
    preset, note = imported(found, catalog, XL)
    assert [(use.switch + 1, use.kind, use.label) for use in preset.switches()] == \
        [(4, 'command', 'Verse'), (8, 'bypass', 'Last'), (9, 'bypass', 'First'), (10, 'command', 'Verse')]
    again = tone.tone_of(preset, catalog)
    assert [again[f'snapshot{n}']['commands']['commandFS10']['@fs_enabled'] for n in range(3)] == [False, True, False] and 'commandFS6' not in again
    assert note == 'made on an HX Stomp XL; changed: footswitch 1 is now footswitch 9, footswitch 6 is now footswitch 10.'


def test_a_value_moves_with_its_switch(catalog):
    entry = moved(3, **on(0))
    del entry['@fs_index']
    preset, note = imported(made(block(0), footswitch={'dsp0': {'block0': on(1, **{'@fs_primary': True})}}, controller={'dsp0': {'block0': {'Gain': entry}}}), catalog)
    assert [(use.switch + 1, use.kind) for use in preset.switches()] == [(8, 'bypass'), (8, 'value')] and preset.controllers()[0].source == 13
    assert 'footswitch 1 is now footswitch 8' in note


def test_a_switch_that_finds_no_place_is_left_out(catalog):
    held = {f'commandFS{n}': {'@command': 15, '@fs_label': str(n)} for n in (2, 3, 4, 5, 6, 8, 9, 10, 11)}
    preset, note = imported(made(block(0), footswitch={'dsp0': {'block0': on(1)}}, **held), catalog, XL)
    assert {use.switch + 1 for use in preset.switches()} == {2, 3, 4, 5, 8, 9, 10, 11}
    assert note == 'made on an HX Stomp XL; left out, because no footswitch is free: what footswitch 1 did, what footswitch 6 did.'


@pytest.mark.parametrize('device, entry', [
    (STOMP, moved(13)), (STOMP, moved(8, **{'@cc': 20})), (STOMP, moved(5)), (STOMP, moved(9, **{'@fs_label': 'x'})), (STOMP, moved(8, **{'@fs_label': 'x'})),
    (XL, moved(9)), (XL, moved(4, **{'@fs_label': 'x'})), (EFFECTS, moved(1)), (EFFECTS, moved(19)), (EFFECTS, moved(3, **{'@fs_label': 'x'}))])
def test_a_number_no_file_has_shown_is_left_out_and_told(catalog, device, entry):
    held = {f'snapshot{n}': shot('S', block0=0.3) for n in range(3)}
    preset, note = imported(made(block(0, Gain=0.75), controller={'dsp0': {'block0': {'Gain': entry}}}, **held), catalog, device)
    assert not preset.controllers() and not preset.switches() and preset.block(1).values == [0.75]
    assert note.endswith('; left out, because their numbers there are not known: what moved Gain of SYN_One.')


def test_a_bypass_by_a_pedal_or_by_midi_is_left_out(catalog):
    preset, note = imported(made(block(0), block(1), footswitch={'dsp0': {
        'block0': {'@fs_index': 6, '@position': 5, '@wait': 300}, 'block1': on(3, **{'@cc': 20})}}), catalog)
    assert [(use.switch + 1, use.grid) for use in preset.switches()] == [(3, 2)] and not preset.controllers()
    assert 'left out' in note and note.count('the bypass of SYN_One') == 2


def test_many_left_out_are_counted(catalog):
    found = made(*(block(n, 'SYN_Two') for n in range(4)), controller={'dsp0': {f'block{n}': {name: moved(17) for name in ('Gain', 'Steps')} for n in range(4)}})
    assert imported(found, catalog)[1].endswith('what moved Gain of SYN_Two, what moved Steps of SYN_Two, what moved Gain of SYN_Two and 5 more.')


def test_lane_bs_send(catalog):
    chain = block(0), block(3, lane=1)
    preset, note = imported(made(*chain, shape='SAB', send=6), catalog)
    assert preset.routing()[0].outputs[1].target == 7 and note == "made on an HX Stomp; changed: lane B goes to Send 1/2."
    assert 'Send 1/2, in stereo' in imported(made(*chain, shape='SAB', send=6, kind=False), catalog)[1]
    preset, note = imported(made(*chain, shape='SAB', send=3), catalog)
    assert preset.routing()[0].outputs[1].target == 1 and "lane B's output is Multi" in note
    preset, note = imported(made(block(0), send=6), catalog)
    assert preset.routing()[0].outputs[1].target == 0 and 'nothing' in note


def test_an_input_the_floor_does_not_have_is_multi(catalog):
    found = made(block(0))
    found['dsp0']['inputA']['@input'] = 7
    preset, note = imported(found, catalog, XL)
    assert preset.routing()[0].inputs[0].source == 1 and note.endswith('changed: the input is Multi.')


def test_a_nam_block_with_the_name_of_an_input_stays_one(catalog):
    catalog = type(catalog)({**catalog.models, 516: tone_models.model(516, 'HD2_AmpNAMLite16', ('Index',), (1,), kind=17)}, [], {})
    preset, notes = F.FilePreset('X', made(block(0, 'HelixStomp_AppDSPFlowInput')), device=STOMP).preset(catalog)
    assert preset.block(1).model == 516 and 'HX Stomp' in notes[0] and 'capture' in notes[1]


def test_an_hx_effects_file(catalog):
    found = made(block(0))
    for name in ('inputA', 'inputB'):
        found['dsp0'][name] = {'@model': 'HelixFx_AppDSPFlowInput', '@input': int(name == 'inputA')}
    for name in ('outputA', 'outputB'):
        found['dsp0'][name] = {'@model': 'HelixFx_AppDSPFlowOutput', '@output': int(name == 'outputA'), 'pan': 0.5, 'gain': 0.0}
    found['commandFS2'] = {'@command': 7, '@select': 3, '@fs_label': 'Amp'}
    preset, note = imported(found, catalog, EFFECTS)
    assert preset.routing()[0].inputs[0].values[0] is False and not preset.commands() and not preset.switches()
    assert note == 'made on an HX Effects; left out, because their numbers there are not known: a command for an amp.'
    found['footswitch'] = {'dsp0': {'block0': {'@fs_index': 2, '@fs_label': 'Drive', '@fs_enabled': True, '@fs_primary': True}}}
    assert 'look at its footswitches: their numbers were never checked' in imported(found, catalog, EFFECTS)[1]
    assert 'never checked' not in imported(found, catalog)[1]
    found['dsp0']['block0']['@position'] = 8
    with pytest.raises(tone.ToneError, match='ninth place'):
        imported(found, catalog, EFFECTS)


def test_a_variax_is_left_as_a_new_preset_has_it(catalog):
    assert 'nothing' in imported(made(block(0), variax={'@variax_customtuning': True}), catalog)[1]
    preset, note = imported(made(block(0), variax={'@variax_str2tuning': -2, '@variax_model': 3}), catalog)
    assert preset.value((5, 45)) == 0 and preset.value((5, 51)) == 0 and 'the Variax settings are those of a new preset' in note


def test_what_does_not_fit_the_floor_is_refused(catalog):
    heavy = tone_models.model(99, 'SYN_Heavy', ('Gain',), (0.5,))
    catalog = type(catalog)({**catalog.models, 99: type(heavy)(**{**vars(heavy), 'load': 40.0})}, [], {})
    assert imported(made(block(0, 'SYN_Heavy')), catalog)
    with pytest.raises(tone.ToneError, match='Path 1 needs 107% of a DSP'):
        imported(made(block(0, 'SYN_Heavy'), block(1, 'SYN_Heavy')), catalog)


def test_other_devices_are_refused_by_name_or_number(catalog):
    for device, word in ((2162945, 'HX Native'), (1234567, 'number 1234567'), (None, 'does not say'), ([], 'does not say')):
        with pytest.raises(tone.ToneError, match=word):
            F.FilePreset('X', {}, device=device).preset(catalog)


@pytest.mark.parametrize('change', [
    lambda t: t.pop('dsp0'), lambda t: t.update({'dsp0': 5}), lambda t: t.update({'global': 5}), lambda t: t.update({'controller': {'dsp0': {'block0': 5}}}),
    lambda t: t.update({'footswitch': [1]}), lambda t: t['dsp0'].update({'block0': None}), lambda t: t['dsp0']['block0'].update({'@position': 'x'})])
def test_a_damaged_file_is_refused_in_words(catalog, change):
    found = made(block(0))
    change(found)
    with pytest.raises(tone.ToneError):
        F.FilePreset('X', found, device=STOMP).preset(catalog)


@pytest.mark.parametrize('device, name', [(LT, 'Helix LT'), (RACK, 'Helix Rack')])
def test_a_helix_lt_is_read_as_a_floor_and_its_assignments_are_named_as_unchecked(catalog, device, name):
    preset = Preset.decode(tone_models.S.blob(tone_models.sections()))
    held = tone.tone_of(preset, catalog)
    floors, none = F.FilePreset('X', held).preset(catalog)
    same, notes = F.FilePreset('X', held, device=device).preset(catalog)
    assert same == floors and not none and len(notes) == 1 and f'made on a {name}' in notes[0]
    del held['controller']
    assert not F.FilePreset('X', held, device=device).preset(catalog)[1]


def test_the_file_given_is_not_changed(catalog):
    found = made(block(0), footswitch={'dsp0': {'block0': on(1)}})
    before = json.dumps(found)
    O.translated(found, STOMP, catalog)
    assert json.dumps(found) == before
