"""Shared code stays shared, and a change to it is deliberate (decision 2026-12-08). Every top-level file in src/ that
is not Mac-only is pinned by its SHA-256 in tests/fixtures/windows-files.sha256, so no file Windows runs changes
unnoticed. Mac-only work goes into Mac-only files. A change Windows runs too is welcome where it belongs: make it in its
own commit, say what it changes for Windows, and refresh the list with

    python tests/test_windows_untouched.py --update

Text is hashed with CR LF read as LF, so a Windows checkout (core.autocrlf) gives the same hashes."""

from hashlib import sha256
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
MANIFEST = ROOT / 'tests' / 'fixtures' / 'windows-files.sha256'
# Mac-only: what the Windows build never ships or runs.
MAC_ONLY = re.compile(r'(?:^|[_-])macos(?:[_.-]|$)|^native_mac\.js$')
TEXT = {'.py', '.pyw', '.js', '.html', '.cs', '.ps1', '.csv', '.m', '.sha256', '.json', '.txt', '.md'}


def windows_files():
    return sorted(path for path in SRC.iterdir() if path.is_file() and not MAC_ONLY.search(path.name))


def digest(path):
    data = path.read_bytes()
    if path.suffix in TEXT:
        data = data.replace(b'\r\n', b'\n')
    return sha256(data).hexdigest()


def current():
    return {path.name: digest(path) for path in windows_files()}


def pinned():
    lines = MANIFEST.read_text(encoding='utf-8').splitlines()
    return {name: value for value, name in (line.split('  ', 1) for line in lines if line and not line.startswith('#'))}


class WindowsFilesUntouched(unittest.TestCase):
    def test_mac_only_files_are_told_apart_by_name(self):
        for name in ('tone_macos.js', 'start-hx-edit-nam-macos.py', 'build-macos.py', 'pane_host_macos.m',
                     'macos-launcher.m', 'native_mac.js', 'floor_host_macos.py'):
            self.assertRegex(name, MAC_ONLY)
        for name in ('nam_view.js', 'native_win.js', 'start-hx-edit-nam.pyw', 'tone_preview.py', 'build-windows.py'):
            self.assertNotRegex(name, MAC_ONLY)

    def test_no_windows_file_changed_added_or_removed(self):
        now, then = current(), pinned()
        changed = sorted(name for name in now.keys() & then.keys() if now[name] != then[name])
        added, removed = sorted(now.keys() - then.keys()), sorted(then.keys() - now.keys())
        self.assertEqual((changed, added, removed), ([], [], []),
                         'A file the Windows build runs changed. Mac-only work belongs in Mac-only files; a shared change is '
                         'fine as its own commit (say what it changes for Windows), then run: '
                         'python tests/test_windows_untouched.py --update')


if __name__ == '__main__':
    if sys.argv[1:] == ['--update']:
        MANIFEST.write_text('# SHA-256 of the files the Windows build runs (tests/test_windows_untouched.py)\n' +
                            ''.join(f'{value}  {name}\n' for name, value in current().items()), encoding='utf-8')
        print(f'{len(current())} files pinned in {MANIFEST.relative_to(ROOT)}')
    else:
        unittest.main()
