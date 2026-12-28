"""The Windows installer's parts that run without one (docs/INSTALLER.md): which version runs and which are deleted, the
update check and its download, the first start's window's choices, and the pins the package is built from."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / 'src'
sys.path.insert(0, str(SRC))

import app_install  # noqa: E402
import app_update  # noqa: E402
import first_start  # noqa: E402

SETUP = b'MZ a setup file' * 1000


def install(root, *versions, current=None, previous=None):
    root = Path(root)
    (root / app_install.LAUNCHER).write_bytes(b'MZ')
    for version in versions:
        folder = root / 'versions' / version
        (folder / 'editor' / 'src').mkdir(parents=True)
        (folder / 'installed.json').write_text(json.dumps({'version': version}), encoding='utf-8')
    for name, value in (('current', current), ('previous', previous)):
        if value:
            (root / f'{name}.txt').write_text(value, encoding='ascii')
    return lambda version: app_install.installed(root / 'versions' / version / 'editor')


def release(version, url=None, data=SETUP, **changes):
    name = f'HX-Edit-Unbound-Setup-{version}.exe'
    asset = {'name': name, 'size': len(data), 'digest': 'sha256:' + sha256(data).hexdigest(),
             'browser_download_url': url or f'https://github.com/{app_update.REPO}/releases/download/v{version}/{name}'}
    return {'tag_name': 'v' + version, 'draft': False, 'prerelease': False, 'assets': [{'name': '1-overview.png'}, {**asset, **changes}]}


class VersionTests(unittest.TestCase):
    def test_versions_compare_as_versions(self):
        key = app_install.version_key
        self.assertLess(key('0.9.0'), key('0.12.0'))
        self.assertLess(key('0.12.0-test.2'), key('0.12.0-test.10'))
        self.assertLess(key('0.12.0-test.10'), key('v0.12.0'))
        for wrong in (None, '', 'v', '0.12', '0.12.0-beta', '..', '0.12.0/..', 12):
            self.assertIsNone(key(wrong), wrong)

    def test_a_clone_is_not_an_install(self):
        self.assertIsNone(app_install.installed())
        self.assertFalse(first_start.needed(app_install.installed(), {}))

    def test_the_versions_kept_are_this_one_the_current_one_and_the_one_before(self):
        with tempfile.TemporaryDirectory() as root:
            here = install(root, '0.12.0', '0.12.1', '0.12.2', '0.13.0', current='0.13.0', previous='0.12.2')('0.13.0')
            self.assertEqual(here['version'], '0.13.0')
            (Path(root) / 'versions' / 'mine').mkdir()                    # (a folder of the player's own stays)
            self.assertEqual(sorted(app_install.drop_old_versions(here)), ['0.12.0', '0.12.1'])
            self.assertEqual(sorted(p.name for p in (Path(root) / 'versions').iterdir()), ['0.12.2', '0.13.0', 'mine'])

    def test_nothing_is_deleted_when_the_current_version_cannot_be_told(self):
        with tempfile.TemporaryDirectory() as root:
            here = install(root, '0.12.0', '0.12.1', current='0.99.0')('0.12.1')
            self.assertEqual(app_install.drop_old_versions(here), [])

    def test_a_version_in_use_is_left(self):
        with tempfile.TemporaryDirectory() as root:
            here = install(root, '0.12.0', '0.12.1', current='0.12.1')('0.12.1')
            with (Path(root) / 'versions' / '0.12.0' / 'editor' / 'open.txt').open('w'):
                self.assertEqual(app_install.drop_old_versions(here), [])
            self.assertTrue((Path(root) / 'versions' / '0.12.0' / 'installed.json').is_file())


class PartsTests(unittest.TestCase):
    """The windows' own programs are not signed, and an antivirus may take one away (Bitdefender, 2026-12-28)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.here = install(self.root, '0.12.0', current='0.12.0')('0.12.0')
        self.editor = self.root / 'versions' / '0.12.0' / 'editor'
        self.parts = [self.editor / 'src' / name.replace('*', '1.0') for name, _, _ in app_install.PARTS]
        for part in self.parts:
            part.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(b'MZ')

    def test_a_whole_install_says_nothing(self):
        self.assertIsNone(app_install.missing_parts(self.here))

    def test_the_editor_stops_without_the_library_and_starts_without_the_others(self):
        self.parts[1].unlink()
        self.parts[2].unlink()
        words, starts = app_install.missing_parts(self.here)
        self.assertTrue(starts)
        for said in ('FocusView.exe', 'ToneBrowser.exe', 'antivirus', 'the files from quarantine', str(self.root)):
            self.assertIn(said, words)
        self.assertNotIn('NamLibrary.exe', words)
        self.parts[0].unlink()
        self.assertFalse(app_install.missing_parts(self.here)[1])

    def test_an_install_never_compiles(self):
        with patch('subprocess.run') as run, self.assertRaises(app_install.PartRemoved) as raised:
            app_install.compile_part(['csc'], self.parts[0], 'the NAM library', 5, self.editor)
        run.assert_not_called()
        self.assertIn(str(self.root), str(raised.exception))

    def test_a_clone_tells_a_mistake_in_the_source_from_a_stopped_build(self):
        exe = self.root / 'made.exe'
        def build(code, said):
            with patch('subprocess.run', return_value=SimpleNamespace(returncode=code, stdout=said)):
                app_install.compile_part(['csc'], exe, 'the NAM library', 5, self.root)
        with self.assertRaisesRegex(OSError, 'CS1002') as raised:
            build(1, "NamLibrary.cs(12,5): error CS1002: ; expected")
        self.assertNotIsInstance(raised.exception, app_install.PartRemoved)
        for code, said in ((1, "error CS0016: Could not write to output file 'made.exe'"), (0, '')):
            with self.assertRaisesRegex(app_install.PartRemoved, 'antivirus'):
                build(code, said)
        exe.write_bytes(b'MZ')
        build(0, '')

    def test_the_package_has_every_part_the_start_looks_for(self):
        made = (SRC / 'build-windows.py').read_text(encoding='utf-8')
        for name in ('prepare_sidebar()', 'prepare_browser(', 'prepare_focus()'):
            self.assertIn(name, made)


class OfferTests(unittest.TestCase):
    def test_only_a_newer_release_with_its_whole_setup_file(self):
        offered = app_update.offered
        self.assertEqual(offered(release('0.12.0'), '0.11.0')['version'], '0.12.0')
        self.assertEqual(offered(release('0.12.0'), '0.12.0-test.1')['version'], '0.12.0')
        self.assertIsNone(offered(release('0.12.0'), '0.12.0'))
        self.assertIsNone(offered(release('0.12.0'), '0.13.0'))
        self.assertIsNone(offered({**release('0.12.0'), 'prerelease': True}, '0.11.0'))
        self.assertIsNone(offered({**release('0.12.0'), 'assets': []}, '0.11.0'))      # (v0.11.0 has pictures only)
        for change in ({'digest': None}, {'digest': 'md5:00'}, {'size': 0}, {'size': 2 ** 40}, {'size': '5'},
                       {'name': 'HX-Edit-Unbound-Setup-0.13.0.exe'}):
            self.assertIsNone(offered(release('0.12.0', **change), '0.11.0'), change)
        for wrong in (None, [], {}, {'tag_name': 'nightly'}):
            self.assertIsNone(offered(wrong, '0.11.0'))

    def test_only_from_our_own_releases(self):
        own = f'https://github.com/{app_update.REPO}/releases/download/v0.12.0/a.exe'
        self.assertTrue(app_update.allowed(own))
        for url in (own.replace('https', 'http'), own.replace('github.com', 'github.com.example.org'),
                    own.replace('Suddl3', 'someone'), own.replace('github.com', 'x@example.org'), None, ''):
            self.assertFalse(app_update.allowed(url), url)

    def test_the_test_feed_is_this_pc_only(self):
        feed = lambda value: app_update.test_feed({'HX_UNBOUND_UPDATE_FEED': value})
        self.assertEqual(feed('http://127.0.0.1:8000/latest'), 'http://127.0.0.1:8000/latest')
        for value in ('', 'https://example.org/latest', 'http://127.0.0.1.example.org/', 'http://127.0.0.1@example.org/'):
            self.assertIsNone(feed(value), value)


class Server:
    """GitHub's two answers, on this PC."""

    def __enter__(self):
        outer = self
        self.release, self.data = {}, SETUP

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(outer.release).encode() if self.path == '/latest' else outer.data
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


class UpdatesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'app'
        self.root.mkdir()
        self.here = install(self.root, '0.12.0', '0.12.1', current='0.12.0')('0.12.0')
        home = patch.object(app_install, 'home', lambda: Path(folder.name) / 'home')
        home.start()
        self.addCleanup(home.stop)
        self.states, self.closed = [], []

    def updates(self, server):
        made = app_update.Updates(self.here, lambda: self.states.append(made.view()['state']), lambda: self.closed.append(1),
                                  feed=server.base + '/latest')
        return made

    def test_found_fetched_checked_and_run_after_the_close(self):
        with Server() as server:
            server.release = release('0.12.1', server.base + '/setup')
            updates = self.updates(server)
            updates.check().join(10)
            self.assertEqual((updates.view()['state'], updates.view()['version'], self.closed), ('available', '0.12.1', []))
            self.assertFalse(updates.run_setup(lambda *a, **k: self.fail('nothing was asked for')))
            updates.start(updates._install).join(10)
        self.assertEqual((updates.view()['state'], self.closed), ('ready', [1]))
        self.assertEqual(updates.file.read_bytes(), SETUP)
        ran = []
        self.assertTrue(updates.run_setup(lambda command, **options: ran.append(command)))
        self.assertEqual(ran[0][0], str(updates.file))
        self.assertIn('/RELAUNCH=1', ran[0])
        self.assertIn(f'/DIR={self.root}', ran[0])
        updates.file.write_bytes(b'MZ something else')              # (changed since: never run)
        self.assertFalse(updates.run_setup(lambda *a, **k: self.fail('a changed file was run')))

    def test_a_wrong_download_is_deleted_and_hx_edit_stays_open(self):
        with Server() as server:
            server.release = release('0.12.1', server.base + '/setup')
            for data in (SETUP[:-1] + b'?', SETUP[:50], SETUP + b'more'):
                server.data = data
                updates = self.updates(server)
                updates.check().join(10)
                updates.start(updates._install).join(10)
                self.assertEqual((updates.view()['state'], updates.file, self.closed), ('failed', None, []))
                self.assertEqual(list((app_install.home() / 'updates').iterdir()), [])

    def test_setup_files_no_longer_needed_are_deleted(self):
        folder = app_install.home() / 'updates'
        folder.mkdir(parents=True)
        for version in ('0.11.0', '0.12.0', '0.12.1'):
            (folder / f'HX-Edit-Unbound-Setup-{version}.exe').write_bytes(b'MZ')
        (folder / 'HX-Edit-Unbound-Setup-0.12.1.part').write_bytes(b'MZ')
        app_update.drop_setups('0.12.0')
        self.assertEqual([p.name for p in folder.iterdir()], ['HX-Edit-Unbound-Setup-0.12.1.exe'])

    def test_no_connection_is_quiet_unless_asked(self):
        with Server() as server:
            updates = self.updates(server)
        updates.check().join(10)
        self.assertEqual(updates.view()['state'], '')
        updates.check(asked=True).join(10)
        self.assertEqual(updates.view()['state'], 'failed')

    def test_a_version_gone_back_from_is_offered_only_when_asked(self):
        (self.root / 'previous.txt').write_text('0.12.1', encoding='ascii')
        with Server() as server:
            server.release = release('0.12.1', server.base + '/setup')
            updates = self.updates(server)
            updates.check().join(10)
            self.assertEqual(updates.view()['state'], '')
            updates.check(asked=True).join(10)
            self.assertEqual(updates.view()['state'], 'available')
            self.assertTrue(updates.act('later'))
            self.assertEqual(updates.view()['state'], '')
        self.assertFalse(updates.act('anything'))
        self.assertFalse(updates.act(['install']))

    @unittest.skipUnless(shutil.which('node'), 'Node is not here')
    def test_the_page_has_words_and_buttons_for_every_state(self):
        script = ("const {workbenchUpdateNote: note} = require(process.argv[1]);"
                  "console.log(JSON.stringify(['', 'checking', 'current', 'available', 'downloading', 'ready', 'failed']"
                  ".map(state => note({state, mine: '0.12.0', version: '0.12.1', part: 0.426, text: 'No.'})).concat([note(null), note(undefined)])));")
        out = subprocess.run(['node', '-e', script, str(SRC / 'workbench_layout.js')], capture_output=True, text=True,
                             encoding='utf-8', check=True).stdout
        idle, checking, current, available, downloading, ready, failed, clone, none = json.loads(out)
        self.assertEqual((idle, clone, none), (None, None, None))
        self.assertEqual([b[1] for b in available['buttons']], ['install', 'notes', 'later'])
        self.assertIn('42%', downloading['text'])
        self.assertEqual((checking['buttons'], downloading['buttons'], ready['buttons']), ([], [], []))
        self.assertEqual([b[1] for b in failed['buttons']], ['install', 'later'])
        self.assertIn('0.12.0 is the newest', current['text'])


class FirstStartTests(unittest.TestCase):
    def test_once_and_for_an_install_only(self):
        self.assertTrue(first_start.needed({'version': '0.12.0'}, {}))
        self.assertFalse(first_start.needed({'version': '0.12.0'}, {first_start.DONE: True}))
        self.assertFalse(first_start.needed(None, {}))

    def test_the_key_is_a_publishable_one_or_nothing(self):
        for fine in ('', '  ', 't3k_pub_abc', ' t3k_pub_abc \n'):
            self.assertEqual(first_start.key_problem(fine), '')
        self.assertIn('Secret', first_start.key_problem('t3k_sec_abc'))
        self.assertTrue(first_start.key_problem('hello'))
        self.assertTrue(first_start.key_problem('t3k_pub_a b'))
        with tempfile.TemporaryDirectory() as folder:
            import tone_preview
            saved = Path(folder) / 'new' / 'key'
            first_start.save_key(' t3k_pub_abc ', saved)
            self.assertEqual(tone_preview.publishable_key({}, saved), 't3k_pub_abc')

    def test_windows_checks_the_certificates_and_an_older_clone_still_starts(self):
        asked = []
        with patch.dict(sys.modules, {'truststore': SimpleNamespace(inject_into_ssl=lambda: asked.append(1))}):
            self.assertTrue(app_install.trust_as_windows_does())
        self.assertEqual(asked, [1])
        with patch.dict(sys.modules, {'truststore': None}):
            self.assertFalse(app_install.trust_as_windows_does())
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertLess(launcher.index('app_install.trust_as_windows_does()'), launcher.index('import first_start'))

    def test_the_window_and_the_setup_share_one_backdrop(self):
        self.assertEqual(first_start.side(432).size, (first_start.SIDE_WIDTH, 432))
        tall, short = first_start.side(520), first_start.side(432)
        self.assertEqual(tall.crop((0, 418, 202, 520)).tobytes(), short.crop((0, 330, 202, 432)).tobytes())   # the chain stays at the bottom
        self.assertEqual(first_start.mixed('#ffffff', '#000000', .5), '#808080')
        script = (SRC.parent / 'installer' / 'hx-edit-unbound.iss').read_text(encoding='utf-8')
        self.assertIn('WizardBackImageFile=..\\src\\unbound-backdrop.png', script)
        # (the box on the first page decides itself: Inno's own tasks do not exist yet there, and it changed nothing)
        self.assertIn('Check: WantShortcut', script)
        self.assertNotIn('[Tasks]', script)
        # (Inno's script divides whole numbers to a whole number: without 1.0 the bar stood still until the end)
        self.assertIn('Round(1.0 * Track.Width * Cur / Max)', script)

    def test_the_pictures_are_the_art_pack_and_only_what_is_missing(self):
        import floor_send
        self.assertEqual(first_start.PACKS[1][:3], floor_send.CAPTURE_FILE)
        with tempfile.TemporaryDirectory() as folder, patch.object(floor_send, '_fetch_unzip') as fetch:
            Path(folder, 'nam-gear-art', 'full').mkdir(parents=True)
            parts = []
            first_start.get_pictures(parts.append, Event(), folder)
            self.assertEqual([call.args[0] for call in fetch.call_args_list], ['helix-gear-art.zip', 'focus-backgrounds.zip'])
            for call in fetch.call_args_list:
                call.args[5](call.args[2], call.args[2], 'unzipping')
            self.assertAlmostEqual(parts[-1], 1)
        # (read as text: other tests empty focus_view.LOCAL_ART so they never see this PC's pictures)
        source = (SRC / 'focus_view.py').read_text(encoding='utf-8')
        for pack in first_start.PACKS:
            self.assertIn("HOME_PACK / '%s' / '%s'" % pack[3], source)


class PackageTests(unittest.TestCase):
    def test_the_pins_are_setup_ps1s_own(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_windows', SRC / 'build-windows.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        pins = build.setup_pins()
        for name in ('converter', 'floorTools'):
            self.assertRegex(pins[name], r'^[0-9a-f]{40}$')
        packages = build.pinned_packages(pins)
        self.assertEqual(len(packages), 9)
        self.assertIn('truststore==0.10.5', packages)
        self.assertTrue(all(re.fullmatch(r'[\w\-]+==[\w.]+', name) for name in packages), packages)

    def test_the_setup_file_and_the_launchers_agree(self):
        script = (REPO / 'installer' / 'hx-edit-unbound.iss').read_text(encoding='utf-8')
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        lock = re.search(r"LAUNCH_LOCK = r'([^']+)'", launcher).group(1)
        self.assertIn(f"Launch = '{lock}'", script)
        self.assertIn('PrivilegesRequired=lowest', script)
        self.assertIn(f'#define Name "{app_install.LAUNCHER[:-4]}"', script)
        # current.txt last, after every file is there
        self.assertIn('if CurStep <> ssPostInstall then exit;', script)
        # an uninstall takes the versions, never the captures and settings
        uninstall = script[script.index('[UninstallDelete]'):script.index('[Code]')]
        self.assertEqual(re.findall(r'Name: "([^"]+)"', uninstall),
                         ['{app}\\versions', '{app}\\current.txt', '{app}\\previous.txt', '{app}'])
        self.assertIn('Type: dirifempty; Name: "{app}"', uninstall)


if __name__ == '__main__':
    unittest.main()
