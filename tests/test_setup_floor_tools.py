"""setup.ps1 steps 5b and 5c, run for real in Windows PowerShell against a local Git origin and a file:// download.

5b puts the Floor tools on the commit this editor was tested with ($FloorToolsCommit): a new clone on it, an older
checkout brought up to it, a newer one left as it is, a checkout that can't get there left alone with a warning.
5c downloads the link bridge file (link-bridge\\WinUSB.dll) and keeps it only with src\\link_proxy.py's PINNED SHA-256."""
from hashlib import sha256
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SETUP = (REPO / 'setup.ps1').read_text(encoding='utf-8')
# Windows PowerShell only: setup.ps1 is Windows's. A macOS runner's `powershell` is PowerShell 7, whose download refuses
# the file:// URL these steps are fed (run 50283265024: "The 'file' scheme is not supported.").
POWERSHELL = shutil.which('powershell') if os.name == 'nt' else None
GIT = shutil.which('git')

PREAMBLE = r"""
$ErrorActionPreference = 'Continue'
function Say([string]$text) { Write-Output $text }
function Done([string]$text) { Write-Output "  OK  $text" }
function Skip([string]$text) { Write-Output "  --  $text" }
"""


def step(start, end):
    return SETUP[SETUP.index(start):SETUP.index(end)]


def setup_function(name):
    found = re.search(r'^function %s\(.*?^\}\n' % re.escape(name), SETUP, re.M | re.S)
    assert found, 'setup.ps1 has no function %s' % name
    return found.group(0)


# PowerShell 7's own module folder, when it is installed. A Windows PowerShell started from PowerShell 7 (CI's shell,
# or `powershell .\setup.ps1` typed in a PowerShell 7 terminal) inherits a PSModulePath with this folder first, and its
# Microsoft.PowerShell.Utility then hides 5.1's Get-FileHash: run 49375745275 lost it in step 5c. (A stand-in module
# does not do the same: 5.1 falls back to its own copy as soon as a built-in Utility cmdlet runs, so only the real
# folder is used.)
PWSH = shutil.which('pwsh')
POWERSHELL_7_MODULES = Path(PWSH).resolve().parent / 'Modules' if PWSH else None


def powershell_7_environ():
    """os.environ with PSModulePath as PowerShell 7 hands it to a child: 7's own module folder first."""
    import os
    environ = {name: value for name, value in os.environ.items() if name.upper() != 'PSMODULEPATH'}   # (os.environ
    environ['PSModulePath'] = ';'.join([str(POWERSHELL_7_MODULES), os.environ.get('PSModulePath', '')])  # names it
    return environ                                                                                      # PSMODULEPATH)


def ps_quote(text):
    return "'" + str(text).replace("'", "''") + "'"


class PinTextTests(unittest.TestCase):
    def test_the_pin_is_one_line_with_a_full_commit(self):
        found = re.findall(r"^\$FloorToolsCommit = '([0-9a-f]{40})'$", SETUP, re.M)
        self.assertEqual(len(found), 1)
        self.assertEqual(SETUP.count('$FloorToolsCommit = '), 1)
        self.assertIn("$LinkBridgeTag = 'link-bridge-2026-12-07'", SETUP)
        self.assertIsNone(re.search(r'git clone[^\n]*--depth', SETUP))   # (no new shallow clones: ShallowCheckoutTests)

    def test_setup_reads_the_hash_the_launcher_checks(self):
        import sys
        sys.path.insert(0, str(REPO / 'src'))
        import link_proxy
        line = re.search(r"^PINNED = '([0-9a-f]{64})'$", (REPO / 'src' / 'link_proxy.py').read_text(encoding='utf-8'), re.M)
        self.assertIsNotNone(line, 'setup.ps1 reads PINNED with this pattern')
        self.assertEqual(line.group(1), link_proxy.PINNED)
        self.assertIn('''-Pattern "^PINNED = '([0-9a-f]{64})'"''', SETUP)


class GitSteps:
    """A test origin, its clones, and step 5b run against them."""

    def git(self, *args, cwd):
        done = subprocess.run([GIT, '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=cwd, capture_output=True,
                              text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, repo, name):
        (repo / name).write_text(name)
        self.git('add', name, cwd=repo)
        self.git('commit', '--quiet', '-m', name, cwd=repo)
        return self.git('rev-parse', 'HEAD', cwd=repo)

    def run_step(self, pin):
        script = self.folder / 'step.ps1'
        script.write_text(PREAMBLE + '$Here = %s\n$FloorToolsRepo = %s\n$FloorToolsCommit = %s\n' % (
            ps_quote(self.editor), ps_quote(self.url), ps_quote(pin)) + step('# 5b. The Floor tools', '# 5c. '),
            encoding='utf-8')
        done = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)],
                              capture_output=True, text=True, timeout=120)
        return done.stdout + done.stderr

    def head(self):
        return self.git('rev-parse', 'HEAD', cwd=self.tools)


@unittest.skipUnless(POWERSHELL and GIT, 'Windows PowerShell and Git are needed')
class FloorToolsStepTests(GitSteps, unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.origin = self.folder / 'origin'
        self.git('init', '--quiet', '--initial-branch=main', str(self.origin), cwd=self.folder)
        self.commits = [self.commit(self.origin, name) for name in ('a', 'pin', 'newer')]
        self.git('checkout', '--quiet', '-b', 'other', self.commits[0], cwd=self.origin)  # (origin's main is free to move)
        self.url = self.origin.as_uri()
        self.editor = self.folder / 'editor'
        self.editor.mkdir()
        self.tools = self.folder / 'hx-unbound-floor'

    def test_a_new_clone_is_put_on_the_pin(self):
        said = self.run_step(self.commits[1])
        self.assertIn('OK  The Floor tools are in', said)
        self.assertEqual(self.head(), self.commits[1])

    def test_an_older_checkout_on_main_is_brought_up_to_the_pin_and_stays_on_main(self):
        self.git('clone', '--quiet', self.url, str(self.tools), cwd=self.folder)
        self.git('checkout', '--quiet', 'main', cwd=self.tools)
        self.git('reset', '--quiet', '--hard', self.commits[0], cwd=self.tools)
        said = self.run_step(self.commits[1])
        self.assertIn('OK  The Floor tools are up to date', said)
        self.assertEqual(self.head(), self.commits[1])
        self.assertEqual(self.git('symbolic-ref', '--short', 'HEAD', cwd=self.tools), 'main')

    def test_an_older_detached_checkout_is_put_on_the_pin(self):
        self.run_step(self.commits[0])
        self.assertEqual(self.head(), self.commits[0])
        said = self.run_step(self.commits[1])                    # (the next release's pin)
        self.assertIn('OK  The Floor tools are up to date', said)
        self.assertEqual(self.head(), self.commits[1])

    def test_a_newer_checkout_is_left_as_it_is(self):
        self.git('clone', '--quiet', self.url, str(self.tools), cwd=self.folder)
        self.git('checkout', '--quiet', 'main', cwd=self.tools)
        said = self.run_step(self.commits[1])
        self.assertIn('newer than this editor', said)
        self.assertEqual(self.head(), self.commits[2])

    def test_a_checkout_of_ones_own_that_cannot_get_there_is_left_alone_with_a_warning(self):
        self.git('clone', '--quiet', self.url, str(self.tools), cwd=self.folder)
        self.git('checkout', '--quiet', 'main', cwd=self.tools)
        self.git('reset', '--quiet', '--hard', self.commits[0], cwd=self.tools)
        own = self.commit(self.tools, 'mine')
        said = self.run_step(self.commits[1])
        self.assertIn('!!  Could not bring', said)
        self.assertEqual(self.head(), own)

    def test_a_folder_that_is_not_a_checkout_is_left_alone(self):
        self.tools.mkdir()
        (self.tools / 'keep').write_text('x')
        said = self.run_step(self.commits[1])
        self.assertIn('is not a Git checkout', said)
        self.assertEqual([p.name for p in self.tools.iterdir()], ['keep'])


@unittest.skipUnless(POWERSHELL and GIT, 'Windows PowerShell and Git are needed')
class ShallowCheckoutTests(GitSteps, unittest.TestCase):
    """Every install from before v0.9.0 has a shallow clone: setup.ps1 made it with `git clone --depth 1` (main only).
    The origin grows after the clone, as hx-unbound-floor's main does."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.origin = self.folder / 'origin'
        self.git('init', '--quiet', '--initial-branch=main', str(self.origin), cwd=self.folder)
        self.base, self.old = self.commit(self.origin, 'base'), self.commit(self.origin, 'old')
        self.url = self.origin.as_uri()
        self.editor = self.folder / 'editor'
        self.editor.mkdir()
        self.tools = self.folder / 'hx-unbound-floor'

    def shallow_clone(self):
        self.git('clone', '--quiet', '--depth', '1', '--branch', 'main', self.url, str(self.tools), cwd=self.folder)
        self.assertEqual(self.git('rev-parse', '--is-shallow-repository', cwd=self.tools), 'true')

    def offline(self):
        self.origin.rename(self.folder / 'gone')

    def test_an_older_shallow_checkout_is_brought_up_to_the_pin_on_main(self):
        self.shallow_clone()
        pin = self.commit(self.origin, 'pin')
        self.commit(self.origin, 'newer')
        said = self.run_step(pin)
        self.assertIn('Getting the history of the Floor tools', said)
        self.assertIn('OK  The Floor tools are up to date', said)
        self.assertNotIn('!!', said)
        self.assertEqual(self.head(), pin)
        self.assertEqual(self.git('symbolic-ref', '--short', 'HEAD', cwd=self.tools), 'main')
        print('\n[shallow, older]\n' + said.strip())

    def test_a_newer_shallow_checkout_is_left_as_it_is_without_a_warning(self):
        pin = self.commit(self.origin, 'pin')
        newer = self.commit(self.origin, 'newer')
        self.shallow_clone()                                    # (installed after main moved past the pin)
        said = self.run_step(pin)
        self.assertIn('newer than this editor', said)
        self.assertNotIn('!!', said)
        self.assertEqual(self.head(), newer)
        print('\n[shallow, newer]\n' + said.strip())

    def test_a_shallow_checkout_offline_is_left_alone_and_says_why(self):
        self.shallow_clone()
        pin = self.commit(self.origin, 'pin')
        self.offline()
        said = self.run_step(pin)
        self.assertIn('!!  Could not get commit', said)
        self.assertIn('no internet?', said)
        self.assertNotIn('of its own', said)
        self.assertEqual(self.head(), self.old)
        print('\n[shallow, offline]\n' + said.strip())

    def test_a_newer_shallow_checkout_offline_is_not_called_ones_own(self):
        pin = self.commit(self.origin, 'pin')
        newer = self.commit(self.origin, 'newer')
        self.shallow_clone()
        self.offline()
        said = self.run_step(pin)
        self.assertIn('no internet?', said)
        self.assertNotIn('of its own', said)
        self.assertEqual(self.head(), newer)


class ContractTextTests(unittest.TestCase):
    def test_setup_names_the_contract_this_editor_uses_up_to(self):
        import sys
        sys.path.insert(0, str(REPO / 'src'))
        import floor_send
        self.assertIn('$FloorToolsContract = %d ' % floor_send.BLOCKS_CONTRACT, SETUP)


@unittest.skipUnless(POWERSHELL, 'Windows PowerShell is needed')
class LinkBridgeStepTests(unittest.TestCase):
    TAG = 'link-bridge-test'
    BUILD = b'MZ the pinned build'

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.editor = self.folder / 'editor'
        (self.editor / 'src').mkdir(parents=True)
        (self.editor / 'src' / 'link_proxy.py').write_text(
            "PINNED = '%s'\n" % sha256(self.BUILD).hexdigest(), encoding='utf-8')
        self.served = self.folder / 'site' / 'releases' / 'download' / self.TAG / 'WinUSB.dll'
        self.served.parent.mkdir(parents=True)
        self.placed = self.editor / 'link-bridge' / 'WinUSB.dll'

    environ = None                                              # (the environment as it is)

    def run_step(self, link_bridge='yes'):
        script = self.folder / 'step.ps1'
        script.write_text(PREAMBLE + setup_function('Get-Sha256')
            + '$Here = %s\n$ArtRepo = %s\n$LinkBridgeTag = %s\n$LinkBridge = %s\n' % (
            ps_quote(self.editor), ps_quote((self.folder / 'site').as_uri()), ps_quote(self.TAG), ps_quote(link_bridge))
            + step('# 5c. ', '# 6. '), encoding='utf-8')
        done = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)],
                              capture_output=True, text=True, timeout=120, env=self.environ)
        return done.stdout + done.stderr

    def test_the_pinned_build_is_downloaded_and_kept(self):
        self.served.write_bytes(self.BUILD)
        said = self.run_step()
        self.assertIn('OK  The link bridge file is in', said)
        self.assertEqual(self.placed.read_bytes(), self.BUILD)
        self.assertEqual(sorted(p.name for p in self.placed.parent.iterdir()), ['WinUSB.dll'])
        self.served.unlink()                                    # (a second run downloads nothing)
        self.assertIn('--  The link bridge file is already there', self.run_step())

    def test_any_other_file_is_not_kept(self):
        self.served.write_bytes(b'MZ another build')
        said = self.run_step()
        self.assertIn('!!  The link bridge file was not kept', said)
        self.assertIn('not the expected', said)
        self.assertEqual(list(self.placed.parent.iterdir()), [])

    def test_a_wrong_file_already_there_is_replaced_only_by_the_right_one(self):
        self.placed.parent.mkdir()
        self.placed.write_bytes(b'MZ an old build')
        said = self.run_step()                                  # (nothing served: the old file stays, unused)
        self.assertIn('!!  The link bridge file was not kept', said)
        self.assertEqual(self.placed.read_bytes(), b'MZ an old build')
        self.served.write_bytes(self.BUILD)
        self.run_step()
        self.assertEqual(self.placed.read_bytes(), self.BUILD)

    def test_no_means_no_download(self):
        self.served.write_bytes(self.BUILD)
        said = self.run_step('no')
        self.assertIn('-LinkBridge no', said)
        self.assertFalse(self.placed.parent.exists())


@unittest.skipUnless(POWERSHELL and PWSH, 'Windows PowerShell and PowerShell 7 are needed')
class LinkBridgeStepFromPowerShell7Tests(LinkBridgeStepTests):
    """Step 5c again, in a Windows PowerShell started from PowerShell 7: every test above must pass there as well."""

    def setUp(self):
        super().setUp()
        self.environ = powershell_7_environ()

    def test_this_powershell_has_no_get_filehash(self):
        """Whether the case is real here (it was on CI's runner): the commands step 5c ran before Get-FileHash, then it."""
        done = subprocess.run([POWERSHELL, '-NoProfile', '-Command',
                               "Select-String -Pattern x -InputObject y | Out-Null; Write-Output x | Out-Null; "
                               "Get-FileHash -LiteralPath $PSHOME\\powershell.exe"],
                              capture_output=True, text=True, timeout=120, env=self.environ)
        if "The term 'Get-FileHash' is not recognized" not in done.stdout + done.stderr:
            self.skipTest('this PowerShell 7 (%s) leaves Get-FileHash to Windows PowerShell' % POWERSHELL_7_MODULES)


class Sha256Tests(unittest.TestCase):
    def test_setup_and_start_hash_files_without_get_filehash(self):
        for script in ('setup.ps1', 'start.ps1'):
            code = [line for line in (REPO / script).read_text(encoding='utf-8').splitlines()
                    if not line.lstrip().startswith('#')]
            self.assertFalse([line for line in code if 'Get-FileHash' in line], script)

    @unittest.skipUnless(POWERSHELL, 'Windows PowerShell is needed')
    def test_get_sha256_matches_hashlib(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        data = bytes(range(256)) * 1000
        (folder / 'some file.bin').write_bytes(data)
        script = folder / 'hash.ps1'
        script.write_text(setup_function('Get-Sha256') + 'Set-Location -LiteralPath %s\nGet-Sha256 %s\n' % (
            ps_quote(folder), ps_quote('.\\some file.bin')), encoding='utf-8')   # (a relative path, from the location)
        environ = powershell_7_environ() if PWSH else None
        done = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)],
                              capture_output=True, text=True, timeout=120, env=environ)
        self.assertEqual(done.stdout.strip(), sha256(data).hexdigest(), done.stderr)


if __name__ == '__main__':
    unittest.main()
