"""live/files1.py on a FakeFloor."""
from pathlib import Path

import pytest
from fakefloor import FAST, FakeFloor, PresetBlobs
from fakefloor.floor import StoredPreset
from hxhost import irfile
from hxhost.area_files import FilesArea
from hxhost.floorfacts import FloorFacts
from hxhost.floorjobs import FloorJobs
from hxhost.kept import Kept
from hxhost.protocol import Lib
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from test_area_files import BLOB, tuned
from test_pages import StandIn
import tone_models

SPOT = (7, 124)


@pytest.mark.parametrize('case', ['read only', 'import', 'empty', 'may stay', 'edited', 'not taken'])
def test_the_live_script_leaves_the_floor_as_it_was(tmp_path, monkeypatch, capsys, case):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'live'))
    import files1
    presets = {(0, 0): StoredPreset('Secret A', tuned(0.3)), (7, 3): StoredPreset('Secret B', tuned(0.4)), SPOT: StoredPreset('Secret C', tuned(0.5))}
    if case in ('empty', 'may stay'):
        del presets[SPOT]
    tools = PresetBlobs()
    fake = FakeFloor(tools, dict(presets), tools.blank(BLOB))
    fake.setlists = [f'SET {n}' for n in range(8)]
    fake.irs, fake.ir_samples = {3: ('Secret D', irfile.digest(bytes(irfile.BYTES)))}, {3: bytes(irfile.BYTES)}
    fake.edited = case == 'edited'
    fake.stores = lambda blob: blob if case != 'not taken' or blob == tuned(0.5) else tuned(0.9)
    transport = fake.transport(FAST)
    jobs = FloorJobs(transport)
    area = FilesArea(jobs, tone_models.catalog(), FloorFacts(transport, jobs.tools, jobs.lock), tmp_path / 'data', Kept(tmp_path / 'kept'))
    good = files1.run(transport, StandIn(), area, lambda: None, tmp_path, case != 'read only', case == 'may stay', 3)
    said = capsys.readouterr().out
    assert good is (case in ('read only', 'import', 'may stay')), said
    assert {spot: held for spot, held in fake.presets.items() if spot != SPOT} == {s: h for s, h in presets.items() if s != SPOT}
    writes = [p for _, cmd, p in fake.requests if cmd == Lib.WRITE_PRESET]
    if case in ('import', 'not taken'):
        assert fake.presets[SPOT].name == 'Secret C' and len(writes) == 2
        assert area._store.same(area_held(fake), area_held(FakeFloor(tools, dict(presets), BLOB)))
    elif case == 'may stay':
        assert fake.presets[SPOT].name == 'Secret A' and len(writes) == 1
    else:
        assert writes == [] and fake.presets == presets
    assert 'Secret' not in said and (fake.setlist, fake.preset) == (0, 0)


def area_held(fake):
    from hxhost.presetstore import Held
    return Held(fake.presets[SPOT].name, fake.presets[SPOT].blob)
