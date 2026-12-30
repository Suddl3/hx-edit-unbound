"""The whole program on a PC without the tools of the other projects: the window, the host, a made-up Floor and a made-up GitHub."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import real_data

from hxhost.editor import module
from hxhost.toolfetch import TOOLS

APP = Path(__file__).parents[1] / 'app'
VERSION_PLACES = module('floor_capture_store').VERSION_PLACES
NODE = shutil.which('node')


@pytest.fixture(scope='module')
def seen(tmp_path_factory):
    hx_edit, presets = real_data.path_of('HX_EDIT_DIR'), real_data.path_of('HXU_TEST_PRESETS')
    if not NODE or not (APP / 'node_modules' / 'electron' / 'dist').is_dir():
        pytest.skip('npm ci not done in standalone/app')
    own = tmp_path_factory.mktemp('own')
    host = [sys.executable, str(Path(__file__).with_name('made_tools.py')), '--fake', str(presets), '--hx-edit', str(hx_edit), '--data', str(own / 'data')]
    subprocess.run([NODE, str(APP / 'tests' / 'fetched_tools.js'), str(own / 'profile'), str(own / 'seen.json'), os.environ.get('HXU_TEST_SHOTS', '')],
                   cwd=APP, env={**os.environ, 'HXU_HOST': json.dumps(host), 'HXU_TEST_SLOW': '0.15'}, check=True, timeout=150)
    return {**json.loads((own / 'seen.json').read_text(encoding='utf-8')), 'left': sorted(p.name for p in (own / 'data' / 'tools').rglob('*'))}


@pytest.fixture(scope='module')
def stored(tmp_path_factory):
    """Two captures put on the Floor by clicks. HXU_TEST_TOOLS: a folder with checkouts of both tools that have the commits toolfetch.py names."""
    checkouts, presets = real_data.path_of('HXU_TEST_TOOLS'), real_data.path_of('HXU_TEST_PRESETS')
    real_data.path_of('HX_EDIT_DIR')
    if not NODE or not (APP / 'node_modules' / 'electron' / 'dist').is_dir():
        pytest.skip('npm ci not done in standalone/app')
    own = tmp_path_factory.mktemp('store')
    host = [sys.executable, str(Path(__file__).with_name('made_store_host.py')), '--fake', str(presets), '--checkouts', str(checkouts.resolve())]
    subprocess.run([NODE, str(APP / 'tests' / 'fetched_store.js'), str(own), str(own / 'seen.json'), os.environ.get('HXU_TEST_SHOTS', '')],
                   cwd=APP, env={**os.environ, 'HXU_HOST': json.dumps(host)}, check=True, timeout=170)
    return {**json.loads((own / 'seen.json').read_text(encoding='utf-8')), **json.loads((own / 'data' / 'seen.json').read_text(encoding='utf-8'))}


def test_a_capture_goes_on_to_the_floor_by_itself_once_its_converter_is_there(stored):
    """NAM Lite through helix-lt-nam, NAM Full through hx-unbound-floor: each asked about once, fetched, run, and the capture is in the store."""
    refused, lite, full = stored['asked']
    assert refused == lite and 'the NAM converter' in lite and 'the Floor tools' in full
    assert stored['ran'] == ['nam2ir.py', 'floor_raw_converter.py']
    assert [path.split('/')[-1] for path in stored['asked_of_github']] == [TOOLS['helix-lt-nam'].commit, TOOLS['hx-unbound-floor'].commit]
    # (a Full has the name that is in its file: Made Twin's is Made 5)
    assert {(each['name'], each['place'], each['state']) for each in stored['store']} == {
        ('Made Clean', VERSION_PLACES['original'], 0), ('Made 5', VERSION_PLACES['full'], 0)}
    assert all(each['bytes'] for each in stored['store']) and stored['problems'] == []


def test_nothing_is_asked_until_the_player_wants_it(seen):
    assert seen['unasked'] == 0 and 'Not on this PC' in seen['before'] and seen['liveOff'] is True


def test_the_question_names_the_project_the_licence_and_the_size(seen):
    question = seen['question']
    assert question['buttons'] == ['Download', 'Not now'] and question['cancelId'] == 1
    assert question['message'].startswith('Reading the pictures on your Floor needs the Floor tools from the HX Unbound project (GPL-3), about 1 MB from GitHub.')


def test_not_now_and_cancel_leave_it_as_it_was(seen):
    assert seen['refused'] and seen['cancelled'] and seen['far'].startswith('Downloading the Floor tools')


def test_then_it_goes_on_by_itself(seen):
    assert seen['after'] is False and seen['gone'] and seen['liveOn'] and seen['boxes'] == 3


def test_removed_in_preferences(seen):
    assert seen['left'] == ['hx-unbound-floor']
    assert not [text for text in seen['problems'] if 'unknown message' in text or 'ERROR' in text]
