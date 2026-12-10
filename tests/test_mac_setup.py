"""Mac phase 5: setup.sh and start.sh, the Mac's setup.ps1 and start.ps1. Checks only: nothing is built, started or
downloaded here (setup.sh --check stops before the build; start.sh --dry-run starts nothing). The key is written only
into a temporary HOME."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SETUP, START = ROOT / 'setup.sh', ROOT / 'start.sh'
HX_EDIT = Path('/Applications/Line6/HX Edit.app')
MAC = sys.platform == 'darwin'


def run(script, *args, env=None):
    return subprocess.run(['/bin/bash', str(script), *args], capture_output=True, text=True, timeout=120, cwd=ROOT,
                          env={**os.environ, **(env or {})}, stdin=subprocess.DEVNULL)


class TheScripts(unittest.TestCase):
    def test_they_parse_and_are_executable(self):
        for script in (SETUP, START):
            self.assertEqual(subprocess.run(['/bin/bash', '-n', str(script)]).returncode, 0, script.name)
            self.assertTrue(os.access(script, os.X_OK), script.name)

    def test_the_hash_is_the_one_the_build_checks(self):
        pinned = re.search(r"EDITOR_HASH = '([0-9a-f]{64})'", (ROOT / 'src' / 'prepare_editor_macos.py').read_text()).group(1)
        self.assertIn('EDITOR_HASH', SETUP.read_text())
        self.assertNotIn(pinned, SETUP.read_text())       # (read from prepare_editor_macos.py: one place)

    def test_the_key_is_never_read_or_shown(self):
        text = SETUP.read_text()
        self.assertNotRegex(text, r'cat [^\n]*KEY_FILE|<\s*"\$KEY_FILE"|echo "\$\(cat')


@unittest.skipUnless(MAC and HX_EDIT.is_dir() and shutil.which('git') and shutil.which('uv'),
                     'needs this Mac with HX Edit 3.82, git and uv')
class OnThisMac(unittest.TestCase):
    def test_check_passes_and_builds_nothing(self):
        result = run(SETUP, '--check')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('HX Edit 3.82 found', result.stdout)
        self.assertNotIn('Building', result.stdout)

    def test_another_hx_edit_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / 'HX Edit.app' / 'Contents' / 'MacOS'
            fake.mkdir(parents=True)
            (fake / 'HX Edit').write_bytes(b'not 3.82')
            result = run(SETUP, '--check', env={'HX_EDIT_SOURCE': str(fake.parents[1])})
        self.assertEqual(result.returncode, 1)
        self.assertIn('is not version 3.82', result.stdout)

    def test_a_key_is_checked_then_saved_privately(self):
        with tempfile.TemporaryDirectory() as home:
            bad = run(SETUP, '--check', '--key', 'sk_secret', env={'HOME': home})
            self.assertEqual(bad.returncode, 1)
            self.assertIn('starts with t3k_pub_', bad.stdout)
            good = run(SETUP, '--check', '--key', 't3k_pub_example', env={'HOME': home})
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
            saved = Path(home) / 'Library' / 'Application Support' / 'HX Edit Unbound' / 'tone3000-publishable-key'
            self.assertEqual(saved.read_text(), 't3k_pub_example')
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            self.assertNotIn('t3k_pub_example', good.stdout)


@unittest.skipUnless(MAC, 'macOS only')
class TheStart(unittest.TestCase):
    def test_dry_run_names_the_app_and_starts_nothing(self):
        result = run(START, '--dry-run')
        if (ROOT / 'src' / 'build' / 'HX Edit NAM.app').is_dir():
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Would start: open', result.stdout)
        else:
            self.assertEqual(result.returncode, 1)
            self.assertIn('Run ./setup.sh first', result.stdout)


if __name__ == '__main__':
    unittest.main()
