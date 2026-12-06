"""The editor's own per-user folder: settings.json, trace.log, the NAM Library, DSP costs, the TONE3000 key, ...

Windows: %LOCALAPPDATA%\\HX Edit NAM, as before (the home folder when LOCALAPPDATA is not set).
macOS: ~/Library/Application Support/HX Edit Unbound, the folder the Mac launcher already used for its lock, custom
names and TONE3000 key. A LOCALAPPDATA that is set wins on any system: the tests point it at a temporary folder before
any module works out its paths (tests/conftest.py), so a test run on a Mac never writes into the player's own folder.
"""

import os
from pathlib import Path
import sys

TITLE = 'HX Edit Unbound'


def folder(environ=None, platform=None):
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    local = environ.get('LOCALAPPDATA')
    if local:
        return Path(local) / 'HX Edit NAM'
    if platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / TITLE
    return Path.home() / 'HX Edit NAM'


def logs(environ=None, platform=None):
    """Where the macOS .app writes the launcher's own output (macos-launcher.m names the same folder); on Windows the
    data folder, which holds trace.log."""
    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    if platform == 'darwin' and not environ.get('LOCALAPPDATA'):
        return Path.home() / 'Library' / 'Logs' / TITLE
    return folder(environ, platform)
