"""One HX Edit folder and one Floor tools folder for the host and for the editor's own modules, and no HX Edit but the one that is known."""
import json
import os
from pathlib import Path

import pytest
import real_data
from hxhost import folders
from hxhost import main as host
from hxhost.choices import Choices
from hxhost.editor import module
from hxhost.pagepack import PICTURES
from hxhost.savedhx import SavedHxEdit

INSTALLED = os.environ.get('HX_EDIT_DIR')            # (names() takes it away)


def installed():
    if not INSTALLED:
        pytest.skip('HX_EDIT_DIR is not set')
    return Path(INSTALLED)


@pytest.fixture(autouse=True)
def names(monkeypatch, tmp_path):
    """None of them set, and as they were afterwards."""
    for name in (*folders.HX_EDIT_NAMES, folders.TOOLS_NAME, 'LOCALAPPDATA'):
        monkeypatch.setenv(name, str(tmp_path))
        if name != 'LOCALAPPDATA':
            monkeypatch.delenv(name)
    return monkeypatch


def tools(folder, contract=7):
    for name, text in (('auto/floor_look.py', ''), ('nam_full_raw.py', ''), ('store_input.py', f'CONTRACT = {contract}\n')):
        file = folder / 'helix-floor' / 'floor' / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    return folder


def started(monkeypatch, *arguments):
    """The lines of a start, and what it would have served."""
    out, served = [], []

    class Out:
        write, flush = staticmethod(out.append), staticmethod(lambda: None)
    monkeypatch.setattr(host, '_pipes', lambda: ([], Out()))
    monkeypatch.setattr(host.HxEditSource, 'keep_later', lambda _self: None)        # (test_firststart.py has it)
    monkeypatch.setattr(host, 'serve', lambda transport, shown, *_, **more: served.append(shown))
    code = host.main([str(a) for a in arguments])
    return code, [json.loads(line) for line in out], served


def test_the_guide_is_found_in_hx_edits_folder_or_its_res(tmp_path):
    res = tmp_path / 'res'
    assert folders.guide_in(tmp_path) == ''
    res.mkdir()
    (res / "Other Pilot's Guide.txt").write_text('')
    assert folders.guide_in(tmp_path) == ''
    (res / "Some Pilot's Guide.pdf").write_text('')
    assert folders.guide_in(tmp_path) == folders.guide_in(res) == str(res / "Some Pilot's Guide.pdf")


def test_the_app_is_told_of_the_guide_at_the_start(monkeypatch, tmp_path):
    found = folders.guide_in(installed())
    said = started(monkeypatch, '--fake', real_data.path_of('HXU_TEST_PRESETS'), '--hx-edit', installed(), '--data', tmp_path / 'data')[1]
    assert [line for line in said if line['type'] == 'guide'] == ([{'type': 'guide', 'path': found}] if found else [])


def test_another_version_of_hx_edit_is_refused_and_said(tmp_path, monkeypatch):
    other = tmp_path / 'HX Edit'
    (other / 'res').mkdir(parents=True)
    (other / 'HX Edit.exe').write_bytes(b'made up')
    code, said, served = started(monkeypatch, '--fake', tmp_path, '--hx-edit', other, '--data', tmp_path / 'data')
    assert (code, served) == (2, []) and [line['type'] for line in said] == ['hxfiles'] and said[0]['needed']
    assert 'not version 3.82' in said[0]['why'] and 'Install HX Edit 3.82' in said[0]['why'] and str(tmp_path) not in said[0]['why']
    (other / 'HX Edit.exe').unlink()                    # (half of an installation)
    assert 'Repair or reinstall' in started(monkeypatch, '--fake', tmp_path, '--hx-edit', other, '--data', tmp_path / 'data')[1][0]['why']


def test_with_the_copy_all_is_as_with_hx_edit_and_none_is_needed(tmp_path, monkeypatch):
    hx_edit, send, saved = installed(), module('floor_send'), SavedHxEdit(tmp_path / 'data')
    saved.keep_folder(hx_edit, (3, 82))
    monkeypatch.setenv('ProgramFiles(x86)', str(tmp_path))
    monkeypatch.setattr(send, 'ROOT', tmp_path)
    given = '--fake', real_data.path_of('HXU_TEST_PRESETS'), '--hx-edit'
    code, said, served = started(monkeypatch, *given, tmp_path / 'none', '--data', tmp_path / 'data')
    assert code == 0 and said == [{'type': 'guide', 'path': folders.guide_in(saved.folder)}]
    assert send.hx_edit_res() == saved.folder.resolve() / 'res'
    theirs = started(monkeypatch, *given, hx_edit, '--data', tmp_path / 'other')[2]
    assert served[0].catalog() == theirs[0].catalog()
    pictures = [{p.name: p.read_bytes() for p in (data / 'catalog' / PICTURES).iterdir()} for data in (tmp_path / 'data', tmp_path / 'other')]
    assert pictures[0] == pictures[1] and len(pictures[0]) > 300


@pytest.mark.parametrize('name', folders.HX_EDIT_NAMES)
def test_hx_edit_is_found_by_either_name_and_used_by_all(tmp_path, monkeypatch, name):
    hx_edit, send = installed(), module('floor_send')
    monkeypatch.setenv(name, str(hx_edit))
    monkeypatch.setenv('ProgramFiles(x86)', str(tmp_path))                   # (not in its usual place)
    for where in (host, folders):
        monkeypatch.setattr(where, 'HX_EDIT', str(tmp_path / 'none'))
    monkeypatch.setattr(send, 'ROOT', tmp_path)
    code, said, served = started(monkeypatch, '--fake', real_data.path_of('HXU_TEST_PRESETS'), '--data', tmp_path / 'data')
    assert (code, [line for line in said if line['type'] != 'guide'], len(served)) == (0, [], 1)
    assert send.hx_edit_res() == hx_edit.resolve() / 'res'


def test_the_tools_folder_chosen_counts_for_the_conversion_too(tmp_path, monkeypatch):
    first, second, given = (tools(tmp_path / name) for name in ('first', 'second', 'given'))
    monkeypatch.setenv(folders.TOOLS_NAME, str(given))
    choices, used = Choices(tmp_path / 'own'), lambda: module('floor_raw_converter').converter_folder()
    choices.followed = folders.ToolsFolder()
    for chosen, wanted in ((first, first), (second, second), (tmp_path / 'gone', given), (first, first), (None, given)):
        choices.save({folders.TOOLS: chosen and str(chosen)})
        assert used() == wanted.resolve() / 'helix-floor' / 'floor'
        assert module('floor_send').tools_root(choices.settings) == wanted.resolve()


def test_a_start_uses_the_tools_folder_kept_and_follows_it(tmp_path, monkeypatch):
    first, second = tools(tmp_path / 'first'), tools(tmp_path / 'second')
    Choices(tmp_path / 'data').save({folders.TOOLS: str(first)})
    hx_edit, used = installed(), lambda: module('floor_raw_converter').converter_folder()
    _, _, served = started(monkeypatch, '--fake', real_data.path_of('HXU_TEST_PRESETS'), '--hx-edit', hx_edit, '--data', tmp_path / 'data')
    assert used() == first.resolve() / 'helix-floor' / 'floor'
    served[0].choices.save({folders.TOOLS: str(second)})
    assert used() == second.resolve() / 'helix-floor' / 'floor'


def test_a_chosen_tools_folder_that_is_too_old_counts_for_nothing(tmp_path, names):
    own, old = tools(tmp_path / 'own'), tools(tmp_path / 'old', contract=1)
    names.setenv(folders.TOOLS_NAME, str(own))
    chosen = folders.ToolsFolder()
    chosen({folders.TOOLS: str(old)})
    assert os.environ[folders.TOOLS_NAME] == str(own)
    names.delenv(folders.TOOLS_NAME)                    # (a start that names none: the folder beside the program)
    names.setattr(folders, 'own_tools', lambda: own)
    chosen = folders.ToolsFolder()
    chosen({folders.TOOLS: str(old)})
    assert os.environ[folders.TOOLS_NAME] == str(own)
    chosen({})
    assert folders.TOOLS_NAME not in os.environ
