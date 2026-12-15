"""No test session can choose a real link to the Floor, whatever runs on this PC (conftest.py): with a pipe named like
HX Edit's real link bridge there (HX Edit open with the bridge), neither this editor nor the Floor tools a test loads
see it, choose it or connect to it; their USB is refused until a test puts in its own stand-in."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

import conftest
import floor_send
import link_proxy


def _tools():
    for place in (os.environ.get('HX_UNBOUND_FLOOR'), Path(__file__).resolve().parents[2] / 'hx-unbound-floor'):
        if place and (Path(place) / 'helix-floor' / 'floor' / 'auto' / 'hx' / 'hx_link.py').is_file():
            return Path(place) / 'helix-floor' / 'floor' / 'auto' / 'hx'
    return None


HX = _tools()


@pytest.fixture
def real_pipe_there(monkeypatch):
    """As with HX Edit open: the real pipe's name among the PC's pipes."""
    # (Windows' named pipes. Skipped first, before os.name is set to 'nt': with it set, any report of the test (a
    # failure, or a later fixture's skip) made pytest itself stop on macOS's Python 3.11, "cannot instantiate
    # 'WindowsPath'". Every test that uses this fixture skips off Windows.)
    if sys.platform != 'win32':
        pytest.skip("Windows' named pipes")
    listdir = os.listdir
    prefix = '\\\\.\\pipe\\'

    def with_real(path):
        if str(path).lower() == prefix.lower():
            return [conftest.REAL_PIPE[len(prefix):]]
        return listdir(path)
    monkeypatch.setattr(os, 'listdir', with_real)
    monkeypatch.setattr(os, 'name', 'nt')


def test_the_editor_never_sees_the_real_bridge(real_pipe_there):
    assert link_proxy.PIPE.lower() == conftest.REAL_PIPE.lower()
    assert not link_proxy.pipe_up()
    assert not floor_send.bridge_ready({'linkBridge': True})
    assert os.environ['HXU_LINK_PIPE'].lower() != conftest.REAL_PIPE.lower()
    assert not any(os.environ.get(n) for n in conftest.LINK_SETTINGS)
    assert floor_send.tool_env({}, 'pipe')['HXU_LINK_PIPE'].lower() != conftest.REAL_PIPE.lower()


@pytest.fixture
def hx_link(monkeypatch):
    """The Floor tools' hx_link and hx_dfu_reboot, loaded as a test would, then guarded as the conftest guards every
    test."""
    if HX is None:
        pytest.skip('needs a checkout of the Floor tools (HX_UNBOUND_FLOOR or ../hx-unbound-floor)')
    monkeypatch.syspath_prepend(str(HX))
    for name in ('hx_link', 'hx_dfu_reboot'):
        if name not in sys.modules:
            spec = importlib.util.spec_from_file_location(name, HX / f'{name}.py')
            module = importlib.util.module_from_spec(spec)
            monkeypatch.setitem(sys.modules, name, module)
            spec.loader.exec_module(module)
    conftest.guard_links(monkeypatch)
    return sys.modules['hx_link']


def test_the_floor_tools_never_choose_the_real_bridge(real_pipe_there, hx_link):
    assert hx_link.PIPE.lower() == conftest.REAL_PIPE.lower()
    assert not hx_link.pipe_exists(hx_link.PIPE)
    assert hx_link.choose().kind == 'usb'
    pipe = hx_link.choose(dict(os.environ, HX_LINK='pipe'))
    assert pipe.pipe.lower() != hx_link.PIPE.lower()
    with pytest.raises(conftest.RealLinkTried):
        hx_link.connect_pipe(hx_link.PIPE)
    with pytest.raises(conftest.RealLinkTried):
        sys.modules['hx_dfu_reboot'].UsbLink(None, 1000, False)


def test_without_the_pin_the_real_pipe_would_be_taken(hx_link, monkeypatch):
    """(The tests above mean something: with no pipe setting, the real pipe there is the one the tools take.)"""
    monkeypatch.delenv('HXU_LINK_PIPE')
    assert hx_link.choose(exists=lambda name: name.lower() == conftest.REAL_PIPE.lower()).pipe == hx_link.PIPE


def test_a_tool_started_by_a_test_inherits_the_pinned_link():
    if HX is None:
        pytest.skip('needs a checkout of the Floor tools')
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import hx_link, os; "
            "print(hx_link.choose(dict(os.environ, HX_LINK='pipe')).pipe)")
    out = subprocess.run([sys.executable, '-c', code, str(HX)], capture_output=True, text=True, timeout=60,
                         env=floor_send.tool_env({}, 'pipe'))
    assert out.returncode == 0, out.stderr
    assert 'hxu-test-none-' in out.stdout and out.stdout.strip().lower() != conftest.REAL_PIPE.lower()
