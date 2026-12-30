"""The menu's scripts of live/, on FakeFloor."""
import shutil
import sys

import pytest
import real_data
from fakefloor import FAST
from fakefloor.floor import StoredPreset
from fakefloor.presets import PresetBlobs
from hxhost import main
from hxhost.preset import Preset
from made_models import Shown, blobs
from made_up import floor
from test_live_edits import script


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    script('places')                                    # (it puts live/ on the path)
    monkeypatch.setattr(sys.modules['desk'], 'PAUSE', 0.04)


def eight():
    fake = floor(blobs())
    fake.setlists = [f'S{n}' for n in range(8)]
    fake.presets[7, 124] = StoredPreset('Was Here', fake.presets[0, 1].blob)
    return fake


def test_places_puts_its_place_back(tmp_path, capsys):
    fake = eight()
    before = dict(fake.presets)
    script('places').run(fake.transport(FAST), Shown(), tmp_path)
    out = capsys.readouterr().out
    assert 'FAIL' not in out and out.count('ok ') > 20, out
    assert fake.presets == before and (fake.setlist, fake.preset, fake.edited) == (0, 0, False)


@pytest.mark.parametrize('spoil', [lambda f: f.presets.pop((7, 124)), lambda f: setattr(f, 'edited', True),
                                   lambda f: f._take_stored(7, 124)])
def test_places_refuses_to_start(tmp_path, spoil):
    fake = eight()
    spoil(fake)
    before, module = dict(fake.presets), script('places')
    with pytest.raises(module.Failed):
        module.run(fake.transport(FAST), Shown(), tmp_path)
    assert fake.presets == before and not {0x47} & {c for s, c, _ in fake.requests if s == 6} \
        and not {0x06, 0x08} & {c for s, c, _ in fake.requests if s == 2}


def fits(preset, models):
    lane = [b for b in preset.blocks() if b.dsp == 0 and b.lane == 0]
    return 2 <= len(lane) == len(preset.blocks()) <= 5 and all(b.type == 'block' and 'NAM' not in models[b.model].base for b in lane) \
        and sum(models[b.model].load for b in lane) < 40


def test_clip_edits_on_a_real_preset_store_nothing(tmp_path, capsys):
    shown = main.Files(real_data.path_of('HX_EDIT_DIR'), tmp_path)

    def element(number, cab, kind, on):
        body = shown.models.body(number, cab if cab != -1 else None)
        body[20][10] = on
        return body
    from fakefloor.folder import read_folder
    for file in sorted(real_data.path_of('HXU_TEST_PRESETS').glob('0_0[0467]*.bin')):
        shutil.copy(file, tmp_path)
    fake = read_folder(tmp_path, PresetBlobs(element))
    before = dict(fake.presets)
    place = next(p for p, s in fake.presets.items() if fits(Preset.decode(s.blob), shown.models))
    script('clip_edits').run(fake.transport(FAST), shown, *place)
    out = capsys.readouterr().out
    assert 'FAIL' not in out and out.count('ok ') > 20, out
    assert fake.presets == before


def test_paste_before_and_after_puts_its_places_back(tmp_path, capsys):
    fake = eight()
    held, blank = fake.presets[0, 1].blob, PresetBlobs().blank(fake.presets[0, 1].blob)
    for number, name in ((124, 'A'), (125, 'B'), (126, 'C')):
        fake.presets[7, number] = StoredPreset(name, held)
    fake.presets[7, 127] = StoredPreset('New Preset', blank)
    before = dict(fake.presets)
    script('insert1').run(fake.transport(FAST), Shown(), tmp_path)
    out = capsys.readouterr().out
    assert 'FAIL' not in out, out
    assert fake.presets == before
