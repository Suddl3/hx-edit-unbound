"""Every test runs without the user's own settings.json and HX_EDIT_NAM_* variables: those turn on the
firmware's extra blocks and the mode chooser, which would open Windows dialogs in the middle of a test.

Nor with the user's own %LOCALAPPDATA%\\HX Edit NAM (the library, settings, trace.log, DSP costs...): test runs were
writing into the player's real trace.log (seen 2026-11-27). LOCALAPPDATA points at a temporary folder before any of the
app's modules is imported, since they work out their paths when they load (nam_library.FOLDER, nam_catalog.SETTINGS,
the launcher's TRACE), and at a fresh one for each test (for what reads it later: a launcher loaded inside a test,
the WebView profiles)."""
import atexit
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid
from unittest.mock import patch

import pytest

LOCAL = Path(tempfile.mkdtemp(prefix='hx-edit-tests-'))
os.environ['LOCALAPPDATA'] = str(LOCAL)
atexit.register(shutil.rmtree, LOCAL, True)

# The app's code lives in src/ (the repository root holds the README, docs and tests).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(autouse=True)
def no_local_captures(monkeypatch):
    """A test reads a .nam file only from the temp folder (one it made itself), never a capture from elsewhere on this PC
    (local_path_guard.guard_open)."""
    import builtins
    import io
    import local_path_guard
    monkeypatch.setattr(builtins, 'open', local_path_guard.guard_open(builtins.open))
    monkeypatch.setattr(io, 'open', local_path_guard.guard_open(io.open))
    # Path.open too: on Python 3.10 it opens through an io.open pathlib took when it loaded, which the line above misses
    monkeypatch.setattr(Path, 'open', local_path_guard.guard_open(Path.open))
    yield

# No test reaches a real link to the Floor, whatever runs on this PC. With HX Edit open with the link bridge, its pipe
# (link_proxy.PIPE) exists, and the Floor tools' auto choice (HX_LINK unset) would take it; the tools also open the
# Floor's own USB. The link settings are pinned before any test module is imported (so the tools a test starts inherit
# them: HXU_LINK_PIPE names a pipe nobody made), and guard_links() below makes the real pipe invisible to the editor and
# to any copy of the Floor tools a test has loaded, and refuses their USB link until a test puts in its own stand-in.
REAL_PIPE = r'\\.\pipe\hx-unbound-floor-link'
LINK_SETTINGS = ('HX_LINK', 'HX_LINK_HOST', 'HX_LINK_PACE')


def none_pipe():
    return r'\\.\pipe\hxu-test-none-' + uuid.uuid4().hex


os.environ['HXU_LINK_PIPE'] = none_pipe()
for _name in LINK_SETTINGS:
    os.environ.pop(_name, None)


class RealLinkTried(AssertionError):
    """A test went for a real link: the real bridge pipe, or the Floor tools' real USB without a stand-in."""


def is_real_pipe(name):
    return str(name).lower() == REAL_PIPE.lower()


def _refuse_usb(*a, **kw):
    raise RealLinkTried("a test tried the Floor's real USB link through the Floor tools: give it a stand-in")


def guard_links(mp):
    import link_proxy
    pipe_up = link_proxy.pipe_up
    mp.setattr(link_proxy, 'pipe_up', lambda name=link_proxy.PIPE: False if is_real_pipe(name) else pipe_up(name))
    for module in list(sys.modules.values()):
        base = Path(getattr(module, '__file__', None) or '').name
        if base == 'hx_link.py' and hasattr(module, 'connect_pipe'):
            exists, connect = module.pipe_exists, module.connect_pipe

            def pipe_exists(name, exists=exists):
                return False if is_real_pipe(name) else exists(name)

            def connect_pipe(name, connect=connect):
                if is_real_pipe(name):
                    raise RealLinkTried('a test tried HX Edit\'s real link bridge pipe ' + REAL_PIPE)
                return connect(name)
            mp.setattr(module, 'pipe_exists', pipe_exists)
            mp.setattr(module, 'connect_pipe', connect_pipe)
        elif base == 'hx_dfu_reboot.py' and hasattr(module, 'UsbLink'):
            mp.setattr(module, 'UsbLink', _refuse_usb)
    # ... and the editor's own USB link (nam_inventory: the start-up readings, floor_presets' preset lists)
    import nam_inventory
    mp.setattr(nam_inventory, 'open_link', _refuse_usb)


@pytest.fixture(autouse=True)
def no_real_links(monkeypatch):
    """Every test: a pipe name nobody made, the link settings cleared, and guard_links(). A test that wants a bridge
    names its own test pipe (HXU_LINK_PIPE); one that wants USB puts in its own stand-in."""
    monkeypatch.setenv('HXU_LINK_PIPE', none_pipe())
    for name in LINK_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    guard_links(monkeypatch)


@pytest.fixture(autouse=True)
def no_user_settings(monkeypatch, tmp_path):
    for name in ('HX_EDIT_NAM_LAYERS', 'HX_EDIT_NAM_PEDAL', 'HX_EDIT_NAM_FIRMWARE'):
        monkeypatch.delenv(name, raising=False)
    local = tmp_path / 'LocalAppData'
    local.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr('nam_modes.CACHE', tmp_path / 'Converted')     # not the user's converted cache
    monkeypatch.setattr('tone3000.LINKS', tmp_path / 'tone-links.json')  # nor their TONE3000 links
    with patch('nam_catalog.load_settings', return_value={}):
        yield
