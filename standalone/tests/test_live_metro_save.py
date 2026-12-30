"""live/metro_save.py against the FakeFloor: saved, there after a new start, and put back; a place in use is refused."""
import importlib.util
from pathlib import Path

import preset_samples as S
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST
from fakefloor.floor import StoredPreset
from hxhost.floorfacts import FloorFacts
from hxhost.preset import Preset
from hxhost.protocol import Ed, K
from made_up import floor
from settings_rig import unbound
from test_live_settings1 import Shown

spec = importlib.util.spec_from_file_location('metro_save', Path(__file__).parents[1] / 'live' / 'metro_save.py')
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def with_metronome(number):
    """A preset with this metronome in it."""
    return S.blob({**S.sections(), 13: S.Raw(b'\xb8HXUM' + bytes([number]) + bytes(18) + b'\xff')})


@pytest.fixture
def rig(tmp_path):
    """The made-up Floor, which here keeps a preset's metronome in the preset, as the real one does."""
    fake, said = floor(), []
    fake.presets.update({(0, 0): StoredPreset('First', with_metronome(3)), (0, 1): StoredPreset('Second', with_metronome(0))})
    load, store = fake._editor[Ed.LOAD_PRESET], fake._editor[Ed.STORE_BUFFER]
    settings = unbound(fake)

    def loaded(params):
        settings.load(Preset.decode(fake.presets[params[K.SETLIST], params[K.PRESET]].blob).metronome[4])
        load(params)                                        # (it tells the load: the values are there by then)

    def stored(params):
        store(params)
        at = params[K.SETLIST], params[K.PRESET]
        fake.presets[at] = StoredPreset(fake.presets[at].name, with_metronome(settings.values[238] & 0xff))
    fake.serve(6, Ed.LOAD_PRESET, loaded)
    fake.serve(6, Ed.STORE_BUFFER, stored)

    def run(what, place=(0, 1)):
        transport = fake.transport(FAST)
        return script.run(transport, Shown(tmp_path / what), FloorFacts(transport), what, place, tmp_path / 'kept.json', said.append)
    return fake, said, run


def test_a_place_in_use_is_refused(rig):
    fake, said, run = rig
    before = dict(fake.presets)
    assert run('save') == 1 and 'the place is an empty one' in said[-1]
    assert fake.presets == before


@pytest.mark.parametrize('place', [(0, 1), (1, 3)])          # (of the loaded setlist, and of another)
def test_saved_there_after_a_new_start_and_put_back(rig, place):
    fake, said, run = rig
    fake.presets[1, 2] = StoredPreset('Neighbour', with_metronome(3))
    old = fake.presets[place] = StoredPreset('New Preset', with_metronome(0))
    assert run('save', place) == 0, said[-3:]
    assert fake.presets[place].blob == with_metronome(7)
    assert run('check', place) == 0, said[-3:]
    assert run('back', place) == 0, said[-3:]
    assert fake.presets[place] == old


def test_a_metronome_that_was_lost_is_told(rig):
    fake, said, run = rig
    fake.presets[0, 1] = StoredPreset('New Preset', with_metronome(0))
    assert run('save') == 0, said
    fake.presets[0, 1] = StoredPreset('New Preset', with_metronome(0))
    assert run('check') == 1 and said[-1].startswith('FAIL')
