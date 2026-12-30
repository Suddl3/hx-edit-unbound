from dataclasses import replace
import json
import struct

import pytest

import hx_export
from hxhost import catalog as C
from hxhost import hxbackup, tone
from hxhost import edits_assign as assign
from hxhost import edits_route as route
from hxhost.preset import Preset, node_of
from hxhost.protocol import Source
import preset_samples as S
from proven import check_what_is_proven
import real_data
import same_preset
import tone_models

SHARDS = 8
LOST_NAM = set(tone.NAM_AS)                  # HX Edit's names for the NAM blocks: their values are not in its files


@pytest.fixture
def catalog():
    return tone_models.catalog()


@pytest.fixture
def made(catalog):
    return tone.tone_of(Preset.decode(S.blob(tone_models.sections())), catalog)


def again(found, catalog, **more):
    return tone.preset_of(json.loads(json.dumps(found)), catalog, **more)


def test_a_preset_as_a_tone(made):
    first, second = made['dsp0'], made['dsp1']
    assert first['block0'] == {'@model': 'SYN_Tone', '@enabled': True, '@no_snapshot_bypass': False, '@path': 0, '@position': 0, '@type': 0,
                               '@stereo': False, 'Drive': 0.25, 'Tone': 0.5, 'Mode': 3, 'Spread': 0.75}
    assert (first['block2']['@type'], first['block2']['@cab'], first['cab0']['@model']) == (3, 'cab0', 'SYN_Cab')
    assert (second['split']['@position'], second['join']['@position'], made['global']['@topology1']) == (2, 3, 'SABJ')
    assert made['footswitch']['dsp0']['block1'] == {'@fs_index': 2, '@fs_enabled': False, '@fs_label': 'Beta', '@fs_ledcolor': 0x080C00,
                                                    '@fs_momentary': False}
    assert made['footswitch']['dsp1']['block1']['@fs_customlabel'] == 'My Own'
    assert made['controller']['dsp0']['block1']['Mix']['@controller'] == 19
    assert made['snapshot3']['controllers']['dsp0']['block1']['Mix'] == {'@fs_enabled': False, '@value': 0.25}
    assert made['commandVariaxTone'] == {'@command': 12, '@modifier1': 0, '@modifier2': 0, '@modifier3': 0, '@keystroke': 3}


def test_a_tone_gives_the_preset_back(catalog, made):
    preset, notes = again(made, catalog)
    assert same_preset.differences(Preset.decode(S.blob(tone_models.sections())), preset) == ['settings'] and not notes      # (the sample has only a few)
    assert tone.tone_of(preset, catalog) == made
    check_what_is_proven(preset)


def test_what_moves_a_cab_stands_under_the_cabs_own_name(catalog):
    """So in HX Edit's files; under the block's, where only one half has the value, it is read too."""
    preset = Preset.decode(S.blob(tone_models.sections()))
    for make in (lambda p: assign.set_controller(p, 5, 0, Source.SNAPSHOTS, 1, 4, half=1), lambda p: assign.value_in_snapshot(p, 2, 5, 0, 3, half=1)):
        preset = make(preset).do(preset)
    found = tone.tone_of(preset, catalog)
    assert found['controller']['dsp0']['cab0']['Row']['@controller'] == 19 and found['snapshot2']['controllers']['dsp0']['cab0']['Row']['@value'] == 3
    back, _ = again(found, catalog)
    assert same_preset.differences(preset, back) == ['settings'] and tone.tone_of(back, catalog) == found
    for part in (found['controller'], *(found[f'snapshot{n}']['controllers'] for n in range(8))):
        part['dsp0']['block2'] = {**part['dsp0'].get('block2', {}), **part['dsp0'].pop('cab0')}
    assert again(found, catalog)[0].controllers() == back.controllers()


@pytest.mark.parametrize('entry, kind, short', [
    ({'@model': 'SYN_Loop', '@stereo': False, 'Play': -3.0, 'Cut': 80.0}, 22, 0), ({'@model': 'SYN_Loop', '@stereo': True, 'Play': 0.0, 'Cut': 20.0}, 22, 0),
    ({'@model': 'SYN_FXLoop', 'Send': 1.0, 'Mix': 0.5, '@trails': True}, 13, 1), ({'@model': 'SYN_Return', 'Mix': 0.25}, 2, 0)])
def test_blocks_no_preset_at_hand_holds_are_made_and_come_back(catalog, made, entry, kind, short):
    made['dsp0']['block0'] = {'@path': 0, '@position': 0, '@enabled': False, **entry}
    del made['controller'], made['footswitch']
    preset, _ = again(made, catalog)
    block, values = preset.block(1), [value for name, value in entry.items() if name not in ('@model', '@stereo')]
    assert (block.type, block.kind, block.enabled, block.values, block.short) == ('looper' if kind == 22 else 'block', kind, False, values, short)
    back = tone.tone_of(preset, catalog)['dsp0']['block0']
    assert {name: back[name] for name in entry} == entry


def test_values_no_file_names_are_added_after_the_others(catalog, made):
    number = catalog.find('SYN_Loop').id
    catalog = type(catalog)({**catalog.models, number: replace(catalog.models[number], unnamed=(0, 0))}, [], {})
    made['dsp0']['block0'] = {'@path': 0, '@position': 0, '@enabled': False, '@model': 'SYN_Loop', '@stereo': False, 'Play': -3.0, 'Cut': 80.0}
    del made['controller'], made['footswitch']
    preset, _ = again(made, catalog)
    assert preset.block(1).values == [-3.0, 80.0, 0, 0] == [-3.0, 80.0, *catalog.body(number)[20][7][4][2:]]
    assert set(tone.tone_of(preset, catalog)['dsp0']['block0']) >= {'Play', 'Cut'} and tone.tone_of(preset, catalog)['dsp0']['block0'].keys().isdisjoint(('Transport', 'DirectStop'))


def test_what_no_tone_holds_stands_beside_it(catalog, made):
    preset, _ = again(made, catalog, build='abc', metronome=bytes(range(24)))
    assert preset.metronome == bytes(range(24)) and preset.value((7, 37)) == 'abc\0'


@pytest.mark.parametrize('value', [0.1, 0.01, 19.9, 0.07000005, -0.1, 1e-7, 20100.0, 0.0, 1 / 3])
def test_a_float_comes_back_to_the_bit(value):
    held = struct.unpack('<f', struct.pack('<f', value))[0]
    assert struct.pack('<f', json.loads(json.dumps(tone.short(held)))) == struct.pack('<f', held)


def test_a_nam_block_hx_edit_misnamed_is_told(catalog, made):
    made['dsp0']['block0'] = {'@model': 'HelixPlugin_AppDSPFlow1Input', '@enabled': True, '@path': 0, '@position': 0, '@type': 1}
    del made['controller'], made['snapshot0']['controllers']
    preset, notes = again(made, catalog)
    assert preset.block(1).model == 380 and len(notes) == 1 and 'capture' in notes[0]


@pytest.mark.parametrize('change, word', [
    (lambda t: t['dsp0']['block0'].update({'@model': 'SYN_Unknown'}), 'no model'),
    (lambda t: t['dsp0']['block0'].update({'@model': 'SYN_Odd'}), 'cannot be made'),
    (lambda t: t['dsp0']['block0'].update({'@model': 'SYN_TwoIRs'}), 'cannot be made'),
    (lambda t: t['dsp0']['block0'].update({'@position': 8}), 'place'),
    (lambda t: t['dsp0']['block0'].update({'@position': 2}), 'same place'),
    (lambda t: t['dsp0']['block0'].update({'Drive': 'x'}), 'number'),
    (lambda t: t['dsp0']['outputA'].update({'@model': 'HelixStomp_AppDSPFlowOutputMain'}), 'has no'),
    (lambda t: t['commandVariaxTone'].update({'@command': 99}), 'command'),
    (lambda t: t.pop('dsp1'), 'no preset'),
    (lambda t: t.update({'dsp0': {**t['dsp0'], 'block0': 5}}), 'damaged')])
def test_what_the_floor_cannot_have_is_refused(catalog, made, change, word):
    change(made)
    with pytest.raises(tone.ToneError, match=word):
        again(made, catalog)


def test_an_old_file_without_the_later_parts(catalog, made):
    for name in [name for name in made if name.startswith(('snapshot', 'dt', 'powercab', 'variax'))]:
        del made[name]
    preset, _ = again(made, catalog)
    check_what_is_proven(preset)
    assert [shot.valid for shot in preset.snapshots()] == [True] + [False] * 7


# ------------------------------------------------------------------ a Floor's presets and HX Edit's files of them

@pytest.fixture(scope='module')
def real():
    floor = C._editor_modules()[2].FloorFirmware(pedal=True, lite16=True, lite14=True, full=True, engine=True)
    return C.load(real_data.path_of('HX_EDIT_DIR'), floor)


@pytest.mark.parametrize('shard', range(SHARDS))
def test_real_presets_come_back(real, shard):
    other_kind = 0
    for n, path in enumerate(real_data.preset_files()[shard::SHARDS]):
        preset = Preset.decode(path.read_bytes())
        back, notes = again(tone.tone_of(preset, real), real, build=preset.value((7, 37)).rstrip('\0'), metronome=preset.metronome)
        where = f'file {shard + n * SHARDS}'
        assert not same_preset.differences(preset, back) and not notes, where
        if preset.value((7, 35)) == tone.FIRMWARE:
            assert not list(same_preset.forms(preset._sections, back._sections)), where
        other_kind += [b.kind for b in preset.blocks()] != [b.kind for b in back.blocks()]
        check_what_is_proven(back)
    assert other_kind <= 1                   # (one block of 4060 has a kind of its own)


def leaves(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from leaves(value, path + (key,))
    else:
        yield path, node


def nam_blocks(his):
    return {(dsp, name) for dsp in ('dsp0', 'dsp1') for name, entry in his[dsp].items() if entry.get('@model') in LOST_NAM}


def same_tone(his, mine):
    """All but the NAM blocks."""
    nam = nam_blocks(his)
    a, b = ({path: value for path, value in leaves(t) if not any(pair in nam for pair in zip(path, path[1:]))} for t in (his, mine))
    return a.keys() == b.keys() and all(same_preset.close(a[path], b[path]) for path in a)


def test_real_tones_are_hx_edits(real):
    """The bundle may be older than the presets: at most three of them were changed since."""
    changed = [key for key, his, preset in hx_export.pairs() if not same_tone(his, tone.tone_of(preset, real))]
    assert len(changed) <= 3, changed


@pytest.mark.parametrize('shard', range(SHARDS))
def test_a_real_backup_holds_the_floors_presets(real, shard):
    """HXU_TEST_BACKUP: a .hxb of the same Floor. Compared where HX Edit's bundle and the presets say nothing was changed since."""
    setlists, compared = hxbackup.read(real_data.path_of('HXU_TEST_BACKUP').read_bytes()).setlists, 0
    for (setlist, number), his, preset in hx_export.pairs()[shard::SHARDS]:
        held = setlists[setlist].presets[number]
        if held is None or held.tone != his or nam_blocks(his) or not same_tone(his, tone.tone_of(preset, real)):
            continue
        back, notes = held.preset(real)
        assert not notes and not same_preset.differences(preset, back, same_preset.close), (setlist, number)
        compared += 1
    assert compared > 50


def test_what_the_snapshots_leave_alone_and_lane_bs_own_ends_come_back(catalog):
    """HX Edit's names for them; that it writes lane B's under "inputB" and "outputB" is a guess."""
    preset = Preset.decode(S.blob(tone_models.sections()))
    for make in (lambda p: assign.set_snapshot_bypass(p, 3, False), lambda p: assign.set_controller(p, 5, 0, Source.MIDI, 0.0, 1.0, 20),
                 lambda p: assign.set_snapshot_control(p, 5, 0, False), lambda p: route.set_input(p, 20, 1), lambda p: route.own_input(p, 1), lambda p: route.own_output(p, 1),
                 lambda p: assign.set_controller(p, 30, 1, Source.SNAPSHOTS, -96.0, 0.0, half=1),
                 lambda p: assign.value_in_snapshot(p, 2, 30, 1, -20.0, half=1),
                 lambda p: assign.set_controller(p, 39, 1, 13, -120.0, 20.0, half=1, label='gain')):
        preset = make(preset).do(preset)
    found = tone.tone_of(preset, catalog)
    assert (found['dsp0']['block1']['@no_snapshot_bypass'], found['dsp0']['block0']['@no_snapshot_bypass']) == (True, False)
    assert found['controller']['dsp0']['block2']['Drive']['@snapshot_disable'] is True
    assert set(found['controller']['dsp1']) == {'block0', 'inputB', 'outputB'}
    assert found['snapshot2']['controllers']['dsp1']['inputB']['threshold']['@value'] == -20.0
    back, notes = again(found, catalog)
    assert same_preset.differences(preset, back) == ['settings'] and not notes and tone.tone_of(back, catalog) == found
    assert back.left_out(3) and {(c.grid, c.half, c.param, c.left_out) for c in back.controllers()} == \
        {(c.grid, c.half, c.param, c.left_out) for c in preset.controllers()}
    # (one that names them by the split and the join is read too)
    for part in (found['controller'], *(found[f'snapshot{n}']['controllers'] for n in range(8))):
        part['dsp1'].update(split=part['dsp1'].pop('inputB'), join=part['dsp1'].pop('outputB'))
    assert again(found, catalog)[0].controllers() == back.controllers()


def test_a_splits_own_flag_is_not_lost_to_lane_bs_input_at_its_place(catalog):
    preset = Preset.decode(S.blob(tone_models.sections()))
    preset = preset.replace((10, 13, 30), node_of(False))
    found = tone.tone_of(preset, catalog)
    assert found['dsp1']['split']['@no_snapshot_bypass'] is True and again(found, catalog)[0].left_out(30)
