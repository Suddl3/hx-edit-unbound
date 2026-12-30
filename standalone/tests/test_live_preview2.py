"""live/preview2.py against the made-up Floor: every way a preview ends, all given back; and a Floor that has no preview."""
import importlib.util
from pathlib import Path

import editor_doubles as e
import floor_lite_store
import pytest
import real_data
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.preset import Preset
from hxhost.protocol import Service
from hxhost.toollink import IDENTIFY
from nam_library import Library
from test_floor_store_queue import add
from test_lite_store_library import payload

spec = importlib.util.spec_from_file_location('preview2', Path(__file__).parents[1] / 'live' / 'preview2.py')
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))       # (the script sets its own: put back afterwards)
    monkeypatch.setattr(floor_lite_store, 'payload_from_file', lambda path, variant: payload(seed=9))
    add(Library(tmp_path / 'library'), 1)
    hx_edit, presets = real_data.path_of('HX_EDIT_DIR'), real_data.path_of('HXU_TEST_PRESETS')
    blank = next(f.stem for f in real_data.preset_files() if not Preset.decode(f.read_bytes()).blocks() and f.stem != '0_000')
    fake = script.made_up(presets)

    was = dict(fake.irs), dict(fake.ir_samples), {place: (p.name, p.blob) for place, p in fake.presets.items()}

    def go(good=True):
        bad = script.main(hx_edit, tmp_path / 'library', tuple(int(n) for n in blank.split('_')), tmp_path / 'data', fake, 0.3)
        said = capsys.readouterr().out
        assert (bad == 0 and 'FAIL' not in said) == good, said
        assert (was == (fake.irs, fake.ir_samples, {place: (p.name, p.blob) for place, p in fake.presets.items()})) == good
        assert (tmp_path / 'data').exists() != good
        return said
    go.fake = fake
    return go


def test_every_end_of_a_preview_gives_all_back(run):
    said = run()
    for how in ('End', 'the page closed', 'another preset', 'the next start'):
        assert f'ok   {how}: the IR slots are as before' in said, said


def test_a_floor_that_plays_its_lites_from_the_store(run):
    e.with_store(run.fake)
    s = e.store_tests.STORE
    table = {'fmt': s.fmt, 'n': s.n, 'lo': s.lo, 'hi': s.hi, 'layout': s.layout, 'vmap': s.vmap, 'put_max': s.put_max, 'kinds': [1, 2]}
    run.fake.serve(Service.EDITOR, IDENTIFY, lambda _: {'fmt': 1, 'ver': 1, 'feat': [], 'blocks': [[380, 2800], [383, 100], [517, 7500]], 'store': table})
    said = run()
    assert 'this Floor has no preview' in said and 'it is heard' not in said


def test_a_run_that_was_cut_off_is_given_back_by_the_next(run, monkeypatch):
    real = script.Run.hear

    def pulled(self, capture):
        real(self, capture)
        run.fake.lose_link(away=3600)
        self.until('the link is lost', lambda: not self.session.view.connected)
        raise script.Failed('the cable')
    monkeypatch.setattr(script.Run, 'hear', pulled)
    assert 'NOT ALL GIVEN BACK' in run(good=False)
    run.fake.lose_link()
    assert 'ok   what was left is given back' in run()
    monkeypatch.setattr(script.Run, 'hear', real)
    run.fake.foot_preset(0, 0)
    assert 'ok   the next start: the IR slots are as before' in run()
