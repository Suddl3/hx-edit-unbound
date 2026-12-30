"""The host as the app starts it, on real presets and a real HX Edit folder (HXU_TEST_PRESETS, HX_EDIT_DIR)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import real_data

HOST = Path(__file__).parents[1] / 'hxhost' / 'main.py'


def run(*arguments, lines='', cwd):
    return subprocess.run([sys.executable, str(HOST), *map(str, arguments)], input=lines.encode(), capture_output=True, cwd=cwd, timeout=25)


def test_the_program_on_its_pipes(tmp_path):
    pytest.importorskip('hxhost.pagepack')
    presets, hx_edit = real_data.path_of('HXU_TEST_PRESETS'), real_data.path_of('HX_EDIT_DIR')
    process = subprocess.Popen([sys.executable, str(HOST), '--fake', presets, '--hx-edit', hx_edit, '--data', tmp_path], cwd=tmp_path,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def tell(**line):
        process.stdin.write(json.dumps(line).encode() + b'\n')
        process.stdin.flush()

    def until(true):
        for text in process.stdout:                             # (every line must be JSON)
            line = json.loads(text)
            message = line.get('message') or {}
            if message.get('type') == 'state' and true(message['state']):
                return message['state']
        raise AssertionError('the host ended')

    try:
        tell(type='ready', page='workbench')
        first = until(lambda s: s['preset'] and s['presets'])
        tell(type='action', page='workbench', name='preset', value='next')
        second = until(lambda s: s['preset'] and s['preset']['number'] == first['preset']['number'] + 1)
        assert second['blocks']
        process.stdin.close()
        assert process.wait(2) == 0
    finally:
        process.kill()
        process.stdout.close()


def test_a_first_start_shows_the_choices_of_the_other_program_and_leaves_its_folder_alone(tmp_path):
    theirs = tmp_path / 'made up' / 'HX Edit NAM'
    (theirs / 'NAM Library').mkdir(parents=True)
    (theirs / 'settings.json').write_text(json.dumps({'presetPins': ['0:3'], 'workbenchLayout': 'stage', 'workbenchDrawerWidth': 444}))
    before = {p: p.read_bytes() for p in theirs.rglob('*') if p.is_file()}
    out = run('--fake', real_data.path_of('HXU_TEST_PRESETS'), '--hx-edit', real_data.path_of('HX_EDIT_DIR'), '--data', tmp_path / 'data',
              '--library', theirs / 'NAM Library', lines=json.dumps({'type': 'ready', 'page': 'workbench'}) + '\n', cwd=tmp_path)
    said = [json.loads(line).get('message') or {} for line in out.stdout.splitlines()]
    options = next(m['options'] for m in said if m.get('type') == 'options')
    assert (options['layout'], options['drawerWidth']) == ('stage', 444)
    assert next(m['pins'] for m in said if m.get('type') == 'pins') == ['0:3']
    assert {p: p.read_bytes() for p in theirs.rglob('*') if p.is_file()} == before


def test_no_hx_edit_is_said_and_ends_it(tmp_path):
    pytest.importorskip('hxhost.pagepack')
    out = run('--hx-edit', tmp_path / 'none', '--data', tmp_path / 'data', '--fake', tmp_path, cwd=tmp_path)
    said = json.loads(out.stdout)
    assert out.returncode == 2 and (said['type'], said['needed']) == ('hxfiles', True)


def test_the_first_page_and_the_installer_on_the_pipes(tmp_path):
    """HXU_TEST_INSTALLER, HX Edit's own: the program starts from it with no HX Edit on the PC."""
    chosen = {'type': 'action', 'page': 'workbench', 'name': 'chosen',
              'value': {'kind': 'hxInstaller', 'id': None, 'paths': [str(real_data.path_of('HXU_TEST_INSTALLER'))]}}
    out = run('--fake', real_data.path_of('HXU_TEST_PRESETS'), '--hx-edit', tmp_path / 'none', '--data', tmp_path / 'data', cwd=tmp_path,
              lines=json.dumps({'type': 'ready', 'page': 'workbench'}) + '\n' + json.dumps(chosen) + '\n')
    said = [json.loads(line) for line in out.stdout.splitlines()]
    assert out.returncode == 0 and [(line['needed'], line.get('busy')) for line in said if line['type'] == 'hxfiles'] == [(True, False), (True, True), (False, None)]
    assert any((line.get('message') or {}).get('type') == 'catalog' for line in said)


def test_the_catalog_follows_the_firmware(tmp_path):
    from hxhost.editor import module
    from hxhost.main import Files
    files, firmware = Files(real_data.path_of('HX_EDIT_DIR'), tmp_path), module('floor_firmware').FloorFirmware
    asked = files.catalog                                   # (as the pages' rules keep it)
    assert 'HD2_AmpNAMA2Full' not in asked()['models']
    assert [m['type'] for m in files.follow(firmware(full=True, engine=True))] == ['folders', 'catalog', 'store', 'dspCosts']
    assert 'HD2_AmpNAMA2Full' in asked()['models'] and files.follow(firmware(full=True, engine=True)) == []
    assert files.follow(None) and 'HD2_AmpNAMA2Full' not in asked()['models']


def test_the_pictures_follow_the_floors(tmp_path, monkeypatch):
    from hxhost.editor import module
    from hxhost.main import Files
    pack = tmp_path / 'packs' / 'named'
    pack.mkdir(parents=True)
    (pack / 'x.png').write_bytes(b'')
    monkeypatch.setattr(module('floor_send'), 'ART_DIR', tmp_path / 'packs')
    files = Files(real_data.path_of('HX_EDIT_DIR'), tmp_path / 'data')
    has = {'pictures': 'named', 'names': 'helix', 'follows': {'pictures': True}}
    assert files.choices.follow(None) is False and files.follow(None) == []             # (not worked out: what was chosen here)
    assert files.choices.follow(has) is True and files.choices.follow(has) is False
    assert files.follow(None)[0]['folders']['realgear'] == str(pack) and files.follow(None) == []
    assert files.choices.follow({'pictures': '3d', 'follows': {'pictures': True}}) is True
    assert 'realgear' not in files.follow(None)[0]['folders']


def test_the_catalog_follows_the_floors_model_names(tmp_path):
    from hxhost.main import Files
    files, symbol = Files(real_data.path_of('HX_EDIT_DIR'), tmp_path), 'HD2_AmpA30FawnBrt'
    name = lambda: files.catalog()['models'][symbol]['name']                        # noqa: E731
    helix = name()
    files.keep('realNames', 'realNames')                    # (chosen here: at the next start)
    assert files.follow(None) == [] and name() == helix
    files.choices.floor_names = lambda: 'real'
    assert files.follow(None) and name() != helix and files.follow(None) == []
    files.choices.floor_names = lambda: 'helix'
    assert files.follow(None) and name() == helix
    files.choices.floor_names = lambda: None                # (a firmware without the setting: as it last said of itself)
    assert files.choices.follow({'names': 'real', 'pictures': '3d', 'follows': {'names': True}}) is True
    assert files.follow(None) and name() != helix and files.choices.options()['options']['namesFromFloor'] is True
    assert files.choices.follow({'names': 'helix', 'pictures': '3d', 'follows': {'names': False}}) is True
    assert files.follow(None) and name() == helix           # (nothing known of the Floor: as at the start here)


def test_the_app_is_told_which_floor_there_is(tmp_path):
    out = run('--fake', real_data.path_of('HXU_TEST_PRESETS'), '--hx-edit', real_data.path_of('HX_EDIT_DIR'), '--data', tmp_path / 'data',
              lines=json.dumps({'type': 'ready', 'page': 'workbench'}) + '\n', cwd=tmp_path)
    device = [line for line in map(json.loads, out.stdout.splitlines()) if line['type'] == 'device']
    assert device and all(line['name'] == 'Helix Floor' for line in device)


def test_the_other_programs_training_tools_are_used_only_if_they_are_whole_and_start(tmp_path, monkeypatch):
    from hxhost import versions
    from hxhost.main import _use_training_tools
    from hxhost.platforms import venv_python
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'ours'))
    monkeypatch.setattr(versions, 'borrowed', None)
    monkeypatch.setenv('HX_EDIT_NAM_TRAIN_PYTHON', '')
    monkeypatch.delenv('HX_EDIT_NAM_TRAIN_PYTHON')
    venv, base = tmp_path / 'train-venv', tmp_path / 'base'
    python = venv_python(venv)
    python.parent.mkdir(parents=True)
    python.write_bytes(b'')
    (venv / 'pyvenv.cfg').write_text(f'home = {base}\n', encoding='utf-8')

    def used():
        _use_training_tools(tmp_path)
        return os.environ.get('HX_EDIT_NAM_TRAIN_PYTHON')
    base.mkdir()
    (base / 'python.exe').write_bytes(b'')
    assert used() is None                               # (half made: its marker comes last)
    (venv / 'hx-edit-unbound-tools.json').write_text('{}', encoding='utf-8')
    (base / 'python.exe').unlink()
    assert used() is None                               # (made from a Python that is gone from this PC)
    (base / 'python.exe').write_bytes(b'')
    assert used() == str(python)
    assert versions.borrowed == str(python)
    monkeypatch.delenv('HX_EDIT_NAM_TRAIN_PYTHON')
    own = tmp_path / 'ours' / 'HX Edit NAM' / 'train-venv'      # (once ours is there, it is the one)
    venv_python(own).parent.mkdir(parents=True)
    venv_python(own).write_bytes(b'')
    (own / 'hx-edit-unbound-tools.json').write_text('{}', encoding='utf-8')
    assert used() is None


def test_the_word_of_a_damaged_settings_file_outlives_an_hx_edit_that_cannot_be_used(tmp_path, monkeypatch):
    from hxhost import folders, main
    from hxhost.choices import DAMAGED
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / 'settings.json').write_text('{bad')
    source, tried = main.source_of(tmp_path / 'data', tmp_path / 'HX Edit'), []

    def make(files, firmware):
        tried.append(files.choices)
        if len(tried) == 1:
            raise ValueError('a damaged copy')
        return 'made', None, None
    monkeypatch.setattr(main.Files, '_make', make)
    monkeypatch.setattr(folders, 'use_hx_edit', lambda folder: None)
    monkeypatch.setattr(folders, 'version_of', lambda folder: (3, 82))
    monkeypatch.setattr(source._saved, 'version', lambda: (3, 82))
    assert source.open().choices.trouble[0] == DAMAGED and len(tried) == 2 and tried[0] is tried[1]
