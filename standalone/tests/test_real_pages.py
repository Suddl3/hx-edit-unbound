"""The real Workbench and Focus Mode in the app's window, off the screen, with the user's catalog and real presets. What they
show is compared with the presets themselves, not with the page state. HXU_TEST_SHOTS: a folder for two pictures."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from hxhost import catalog
from hxhost.preset import Preset
from page_host import firmware
import real_data

APP = Path(__file__).parents[1] / 'app'
NODE = shutil.which('node')
COUNT = 40


def of_different_shapes(files):
    """COUNT presets, the shapes seen least first, each with a block to select, another one in turn."""
    shapes = {}
    for file in files:
        preset = Preset.decode(file.read_bytes())
        blocks = preset.blocks()
        shape = (tuple(r.topology for r in preset.routing()), tuple(sum(b.dsp == d for b in blocks) for d in (0, 1)),
                 any(b.type == 'looper' for b in blocks), any(b.cab >= 0 for b in blocks), any(b.ir_hash for b in blocks))
        if blocks:
            shapes.setdefault(shape, []).append((file, preset))
    chosen = [group[0] for group in sorted(shapes.values(), key=len)][:COUNT]
    return [(file, preset, preset.blocks()[n % len(preset.blocks())]) for n, (file, preset) in enumerate(chosen)]


@pytest.fixture(scope='module')
def shown(tmp_path_factory):
    hx_edit, files = real_data.path_of('HX_EDIT_DIR'), real_data.preset_files()
    if not NODE or not (APP / 'node_modules' / 'electron' / 'dist').is_dir():
        pytest.skip('npm ci not done in standalone/app')
    own, picked = tmp_path_factory.mktemp('own'), of_different_shapes(files)
    (own / 'shown.json').write_text(json.dumps([[str(file), block.grid] for file, _, block in picked]), encoding='utf-8')
    host = [sys.executable, str(Path(__file__).with_name('page_host.py')), str(hx_edit), str(own), str(own / 'shown.json')]
    subprocess.run([NODE, str(APP / 'tests' / 'real_pages.js'), str(own / 'profile'), str(len(picked)), str(own / 'seen.json'),
                    os.environ.get('HXU_TEST_SHOTS', '')], cwd=APP, env={**os.environ, 'HXU_HOST': json.dumps(host)}, check=True, timeout=100)
    return picked, json.loads((own / 'seen.json').read_text(encoding='utf-8')), catalog.load(hx_edit, firmware())


def plain(model):
    """Whether a block shows its model's own name: a NAM block shows its capture's, an IR block its IR's."""
    return 'AmpNAM' not in model.base


def test_there_are_40_shapes_and_no_errors(shown):
    picked, seen, _ = shown
    assert len(picked) == len(seen['workbench']) == len(seen['focus']) == COUNT
    assert seen['problems'] == []


def test_the_workbench_shows_every_block_in_its_place(shown):
    picked, seen, models = shown
    for (_, preset, chosen), page in zip(picked, seen['workbench']):
        tiles = {(t['dsp'], t['lane'], t['place']): t for t in page['tiles'] if t['id'].startswith('block')}
        blocks = {(b.dsp, b.lane, b.place): b for b in preset.blocks()}
        assert set(tiles) == set(blocks) and len(tiles) == sum(t['id'].startswith('block') for t in page['tiles'])
        for at, block in blocks.items():
            model = models[block.model]
            assert tiles[at]['on'] == block.enabled and tiles[at]['chosen'] == (block.grid == chosen.grid)
            assert not plain(model) or tiles[at]['name'] == model.name


def test_focus_mode_shows_the_blocks_in_the_order_of_the_signal(shown):
    picked, seen, models = shown
    for (_, preset, chosen), page in zip(picked, seen['focus']):
        wanted = [b for d in (0, 1) for b in sorted((b for b in preset.blocks() if b.dsp == d), key=lambda b: (b.place, b.lane))]
        ends = {m.name for m in models.models.values() if 'AppDSPFlow' in m.symbol}
        tiles = [t for t in page['tiles'] if t['name'] not in ends]
        assert [t['on'] for t in tiles] == [b.enabled for b in wanted]
        assert [t['chosen'] for t in tiles] == [b.grid == chosen.grid for b in wanted]
        assert [t['name'] for t, b in zip(tiles, wanted) if plain(models[b.model])] == [models[b.model].name for b in wanted if plain(models[b.model])]


@pytest.mark.parametrize('page', ['workbench', 'focus'])
def test_the_chosen_blocks_controls_have_values(shown, page):
    picked, seen, models = shown
    for (_, _, chosen), now in zip(picked, seen[page]):
        # (a choice among named positions shows it in its own list)
        knobs = {p.id for p in models[chosen.model].params if p.kind == 'knob'}
        found = {id: value for id, value in now['knobs'] if id in knobs}
        assert found or not knobs, models[chosen.model].symbol
        assert all(value.strip() and 'NaN' not in value and 'undefined' not in value for value in found.values())


def test_tools_that_are_not_here_yet_have_no_tile(shown):
    _, seen, _ = shown
    for now in seen['workbench']:
        assert now['metronome'] is False and now['rail'] and 'Floor settings' not in now['rail'] and 'Levels' in now['rail']


def test_focus_mode_is_no_wider_than_its_window(shown):
    _, seen, _ = shown
    assert max(now['over'] for now in seen['focus']) <= 1


def test_every_block_has_its_picture(shown):
    _, seen, _ = shown
    assert [t['name'] for now in seen['workbench'] for t in now['tiles'] if t['id'].startswith('block') and not t['picture']] == []
    # (Focus Mode has none for an input or an output)
    assert {t['name'] for now in seen['focus'] for t in now['tiles'] if not t['picture']} <= {'Input', 'Output'}
