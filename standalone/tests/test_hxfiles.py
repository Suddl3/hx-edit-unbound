import json
from dataclasses import replace
import os
from pathlib import Path

import pytest

from hxhost import hxbackup as B
from hxhost import hxfiles as F
from hxhost import irfile
from hxhost.preset import Preset
from hxhost.tone import ToneError
import preset_samples as S
import real_data
import same_preset
import tone_models

NOW = 1_700_000_000
BLOB = S.blob({**tone_models.sections(), 13: S.METRONOME})


@pytest.fixture
def catalog():
    return tone_models.catalog()


@pytest.fixture
def one(catalog):
    return F.FilePreset.of('Made Up', BLOB, catalog)


def setlist(name, *presets):
    return F.FileSetlist(name, tuple(presets) + (None,) * (128 - len(presets)))


def test_a_preset_file(one, catalog):
    data = F.write_preset(one, NOW)
    found = json.loads(data)
    assert (found['schema'], found['version'], found['data']['meta']['name'], found['data']['meta']['modifieddate']) == ('L6Preset', 6, 'Made Up', NOW)
    back = F.read_preset(data)
    assert back == one
    preset, _ = back.preset(catalog)
    assert preset.metronome and same_preset.differences(Preset.decode(BLOB), preset) == ['settings']


def test_a_setlist_and_a_bundle(one):
    lists = [setlist('FIRST', one, None, one)] + [setlist(f'L{n}') for n in range(7)]
    assert F.read_setlist(F.write_setlist(lists[0], NOW)) == lists[0]
    assert F.read_bundle(F.write_bundle('All', lists, NOW)) == lists
    assert json.loads(F.write_setlist(lists[0], NOW))['compression']['type'] == 'zlib'


def test_an_unpacked_setlist(one):
    data = F.text_of({'data': setlist('X', one).entry(), 'schema': 'L6Setlist', 'version': 2})
    assert F.read_setlist(data).presets[0] == one


def test_damaged_and_other_files_are_refused(one):
    good = json.loads(F.write_setlist(setlist('X', one), NOW))
    for data in (b'', b'{', b'[]', b'\xff\xfe', F.write_preset(one), F.text_of({**good, 'encoded_data': good['encoded_data'][:-40]}),
                 F.text_of({**good, 'encoded_data': 5}), F.text_of({**good, 'compression': {'crc32': 1}}),
                 F.text_of({'schema': 'L6Setlist', 'data': {'presets': [{}] * 129}})):
        with pytest.raises(F.FileProblem):
            F.read_setlist(data)
    for read in (F.read_preset, F.read_bundle, B.read):
        with pytest.raises(F.FileProblem):
            read(F.text_of(good))


def test_a_preset_is_judged_by_its_device(one, catalog):
    entry = json.loads(F.write_preset(one))
    for device, word in ((2162694, 'second path'), (99, 'number 99')):
        entry['data']['device'] = device
        with pytest.raises(ToneError, match=word):
            F.read_preset(F.text_of(entry)).preset(catalog)
    entry['data']['device'] = 2162692
    assert F.read_preset(F.text_of(entry)).preset(catalog)


def test_a_setlists_presets_without_a_device_are_of_the_one_at_its_head(one):
    entry = setlist('X', one, one).entry()
    del entry['presets'][0]['device']
    for schema, read, data in (('L6Setlist', F.read_setlist, entry), ('L6PresetBundle', lambda data: F.read_bundle(data)[0], {'setlists': [entry]})):
        found = read(F.text_of({'data': data, 'meta': {'device': 2162694}, 'schema': schema}))
        assert [preset.device for preset in found.presets[:2]] == [2162694, F.FLOOR]
        assert read(F.text_of({'data': data, 'schema': schema})).presets[0].device == F.FLOOR


def test_a_backup(one):
    samples = bytes(range(256)) * 32
    lists = tuple([setlist('FIRST', one)] + [setlist(f'L{n}') for n in range(7)])
    made = B.Backup(lists, {0: ('Room', samples), 127: ('Käse', samples)}, {'System': {'SampleRate': 1}}, ({'meta': {'name': 'Fav'}},), NOW)
    data = B.write(made)
    assert B.read(data) == made
    assert b'hxu_defaults' not in dict(B.unpack(data)[0])['SL00']
    held = replace(made, defaults={'Amp/cab': {'model': 'Amp', 'on': True, 'values': {'Drive': 0.10000000149011612}}})
    assert B.read(B.write(held)) == held and 'UMDS' not in dict(B.unpack(B.write(held))[0])
    for cut in (10, 60, len(data) - 1):
        with pytest.raises(F.FileProblem):
            B.read(data[:cut])
    with pytest.raises(F.FileProblem, match='another device'):
        B.read(data[:24] + b'\x06' + data[25:])


def test_settings_by_name_and_number():
    held = {(2, 7): 1, (0, 150): 19.899999618530273, (2, 85): 1}
    named = B.settings_file(lambda group, number: held.get((group, number)))
    assert named == {'DSP': {'MicLowCut': 19.9}, 'System': {'SampleRate': 1, 'TunerOutput': 1}}
    assert B.settings_numbers(named) == {(0, 150): 19.9, (2, 7): 1}         # (whose number is not sure is left out)
    places = [place for part in B.SETTINGS.values() for place in part.values()]
    assert len(places) == len(set(places)) == 228


def test_real_backups_are_written_again_byte_for_byte():
    """HXU_TEST_BACKUPS: a folder of HX Edit's own .hxb."""
    files = sorted(real_data.path_of('HXU_TEST_BACKUPS').glob('*.hxb'))
    for path in files[:2] + files[-2:]:
        data = path.read_bytes()
        assert B.pack(*B.unpack(data)) == data
        irs = B.read(data).irs.values()
        assert all(irfile.wav_from_ir(samples, name) in dict.fromkeys(held for tag, held in B.unpack(data)[0] if tag[0] == 'I') for name, samples in irs)


def test_real_preset_files_are_read_or_refused_in_words():
    """HXU_TEST_HLX: a folder of .hlx files of any device and age; a hundred of them."""
    from hxhost import catalog as C
    folder, real, taken = real_data.path_of('HXU_TEST_HLX'), C.load(real_data.path_of('HX_EDIT_DIR')), 0
    files = []
    for where, _, names in os.walk(folder):
        files += [Path(where) / name for name in names if name.lower().endswith('.hlx')]
        if len(files) >= 1000:
            break
    for path in files[::max(1, len(files) // 100)]:
        try:
            F.read_preset(path.read_bytes()).preset(real)
            taken += 1
        except (F.FileProblem, ToneError):
            pass
    assert taken


@pytest.mark.parametrize('name', ['', ' x ', '\u00dcmlaut', '\udcff\udc80'])
def test_a_backup_keeps_every_name_as_it_is(one, name):
    held = B.Backup((setlist(name or 'ONE', replace(one, name=name)),), made=NOW)
    back = B.read(B.write(held))
    assert back == held and back.setlists[0].presets[0].name == name


def test_a_preset_whose_file_says_no_name_is_a_new_one(one):
    entry = one.entry()
    del entry['meta']['name']
    assert F.FilePreset.read(entry).name == 'New Preset'


def test_a_backup_that_lacks_a_setlist_in_its_middle_is_damaged(one):
    parts, made = B.unpack(B.write(B.Backup(tuple(setlist(f'L{n}', one) for n in range(4)), made=NOW)))
    without = lambda *gone: B.pack([part for part in parts if part[0] not in gone], made)
    with pytest.raises(F.FileProblem, match='The backup is damaged: setlist 3 is missing.'):
        B.read(without('SL02'))
    with pytest.raises(F.FileProblem, match='setlist 1 is missing'):
        B.read(without('SL00', 'SL01'))
    assert len(B.read(without('SL02', 'SL03')).setlists) == 2
