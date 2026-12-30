"""The scripts of live/ for Save and the chain, on FakeFloor."""
import importlib.util
import sys
from pathlib import Path

import pytest

import real_data
from fakefloor import FAST
from fakefloor.floor import StoredPreset
from fakefloor.presets import PresetBlobs
from hxhost import main
from hxhost.preset import Preset
from hxhost.session import _content
from made_up import floor

LIVE = Path(__file__).parents[1] / 'live'


def script(name):
    spec = importlib.util.spec_from_file_location(name, LIVE / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_save_and_rename_put_the_place_back(tmp_path, capsys):
    fake = floor()
    before, backup = dict(fake.presets), tmp_path / '1_003.bin'
    backup.write_bytes(fake.presets[1, 3].blob)
    script('save_rename').run(fake.transport(FAST), backup, 1, 3)
    out = capsys.readouterr().out
    assert 'FAIL' not in out and out.count('ok ') >= 10, out
    assert {k: v.name for k, v in fake.presets.items()} == {k: v.name for k, v in before.items()}
    for place, stored in fake.presets.items():          # (but for the labels, which the Floor writes its own way)
        assert _content(Preset.decode(stored.blob)) == _content(Preset.decode(before[place].blob))


def test_chain_edits_on_a_real_preset_store_nothing(tmp_path, capsys):
    shown = main.Files(real_data.path_of('HX_EDIT_DIR'), tmp_path)

    def element(number, cab, kind, on):
        body = shown.models.body(number, cab if cab != -1 else None)
        body[20][10] = on
        return body
    from fakefloor.folder import read_folder
    fake = read_folder(real_data.path_of('HXU_TEST_PRESETS'), PresetBlobs(element))
    before = dict(fake.presets)
    script('chain_edits').run(fake.transport(FAST), shown)
    out = capsys.readouterr().out
    assert 'FAIL' not in out and out.count('ok ') > 10, out
    assert fake.presets == before


@pytest.mark.parametrize('kind', [None, 1])
def test_blocks_as_an_import_makes_them_store_nothing_and_a_difference_is_told(tmp_path, capsys, monkeypatch, kind):
    """kind: what this Floor makes of a stereo FX loop."""
    shown = main.Files(real_data.path_of('HX_EDIT_DIR'), tmp_path)

    def element(number, cab, wanted, on):
        body = shown.models.body(number, cab if cab != -1 else None)
        body[20].update({10: on, 9: kind if kind and wanted == 13 else body[20][9]})
        return body
    tools = PresetBlobs(element)
    fake = floor(tools)
    fake.presets[0, 1] = StoredPreset('New Preset', tools.blank(fake.presets[0, 0].blob))
    before, blocks1 = dict(fake.presets), script('blocks1')
    monkeypatch.setattr(sys.modules['desk'], 'PAUSE', 0.01)
    blocks1.LOADED = blocks1.SETTLE = 0.05
    failed = blocks1.run(fake.transport(FAST), shown, (0, 1))
    out = capsys.readouterr().out
    assert failed == bool(kind) and out.count('FAIL ') == failed, out
    assert out.count('as it was sent') == 1 and out.count('it is there') == 18 and 'footswitch 1 is now footswitch 8' in out
    assert fake.presets == before and not fake.edited
