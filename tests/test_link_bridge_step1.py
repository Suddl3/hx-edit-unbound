"""The link bridge's step 1 script (src/link_bridge/step1_four_streams.py): its HX Edit guard. Nothing here opens USB or
runs the script against a Floor: the live path is stopped by the guard before it loads any Floor tool."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'link_bridge'))
import step1_four_streams as step1  # noqa: E402

TASKLIST = '\n'.join([
    '"System Idle Process","0","Services","0","8 K"',
    '"explorer.exe","5120","Console","1","210,312 K"',
    '"HX Edit NAM.exe","9312","Console","1","402,100 K"',
    '"python.exe","7300","Console","1","40,100 K"',
])


def test_tasklist_names_reads_the_image_names():
    assert step1.tasklist_names(TASKLIST) == ['System Idle Process', 'explorer.exe', 'HX Edit NAM.exe', 'python.exe']


@pytest.mark.parametrize('name', ['HX Edit.exe', 'HX Edit NAM.exe', 'HX Edit NAM test.exe', 'hx edit.exe', 'HX Edit'])
def test_every_hx_edit_counts(name):
    assert step1.hx_edit_names(['explorer.exe', name]) == [name]


@pytest.mark.parametrize('name', ['HX Unbound.exe', 'HXEdit.exe', 'Line 6 HX Edit.exe', 'python.exe', 'Helix Native.exe'])
def test_other_programs_do_not(name):
    assert step1.hx_edit_names([name]) == []


def test_nicks_install_is_seen_in_tasklist_output():
    assert step1.hx_edit_names(step1.tasklist_names(TASKLIST)) == ['HX Edit NAM.exe']


def _no_floor(*_args, **_kwargs):
    raise AssertionError('the live run went past the HX Edit guard')


@pytest.mark.parametrize('running, why', [(['HX Edit NAM.exe'], 'HX Edit NAM.exe'), (None, 'process list')])
def test_the_live_run_refuses_while_hx_edit_runs_or_cannot_be_checked(monkeypatch, capsys, running, why):
    monkeypatch.setattr(step1, 'running_hx_edits', lambda: running)
    monkeypatch.setattr(step1, 'floor_tools', _no_floor)
    monkeypatch.setattr(step1, 'load_tools', _no_floor)
    assert step1.main(['--live']) == 2
    assert why in capsys.readouterr().err


def test_the_dry_run_does_not_check(monkeypatch):
    monkeypatch.setattr(step1, 'running_hx_edits', _no_floor)
    monkeypatch.setattr(step1, 'floor_tools', lambda given=None: None)
    assert step1.main(['--dry-run']) == 2           # stops at "no Floor tools", never at the guard


@pytest.mark.skipif(sys.platform != 'win32', reason='tasklist is Windows only')
def test_the_process_list_can_be_read_here():
    assert step1.running_hx_edits() is not None


# ---- --pipe (step 2: through the proxy's pipe while HX Edit runs) ------------------------------------------------------

def test_the_pipe_run_needs_the_pipe_not_a_closed_hx_edit(monkeypatch, capsys):
    monkeypatch.setattr(step1, 'running_hx_edits', _no_floor)          # HX Edit may be open: not checked
    monkeypatch.setattr(step1, 'pipe_exists', lambda name: False)
    monkeypatch.setattr(step1, 'floor_tools', _no_floor)
    assert step1.main(['--pipe', '--pipe-name', r'\\.\pipe\hxu-none']) == 2
    assert 'no link bridge pipe' in capsys.readouterr().err


@pytest.mark.parametrize('extra', [['--streams', 'editor'], ['--streams', 'editor,bridge'], ['--bridge-host', '0x1001']])
def test_the_pipe_run_opens_the_bridge_stream_only(extra):
    with pytest.raises(SystemExit) as stopped:
        step1.main(['--pipe', *extra])
    assert stopped.value.code == 2


@pytest.mark.skipif(sys.platform != 'win32', reason='named pipes are Windows only')
def test_a_missing_pipe_is_seen_without_connecting():
    assert step1.pipe_exists(r'\\.\pipe\hxu-surely-not-' + 'x' * 20) is False
    assert step1.pipe_exists('not a pipe name') is False
