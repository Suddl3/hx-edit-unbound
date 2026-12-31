"""Updates of an installed HX Edit Unbound (docs/INSTALLER.md): is there a newer release, and fetching it.

One question to GitHub at each start, on its own thread: the newest release of Suddl3/hx-edit-unbound. Nothing about the
player, the PC or the Floor goes with it. settings.json "updateCheck": false turns it off (the menu's Check for updates
still asks). A version the player went back from is not offered again by itself.

Nothing is downloaded before the player presses Update. Then the setup file is fetched, its size and SHA-256 are compared
with what GitHub lists for it, HX Edit is asked to close (it asks about an unsaved preset itself), and once the launcher
has finished with the Floor the setup file runs and starts the new version. The Floor's firmware is never touched.

HX_UNBOUND_UPDATE_FEED, for tests: another address for the question, on this PC only (http://127.0.0.1:...).
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Lock, Thread
import urllib.request
from urllib.parse import urlsplit

import app_install

REPO = 'Suddl3/hx-edit-unbound'
FEED = f'https://api.github.com/repos/{REPO}/releases/latest'
DOWNLOADS = f'/{REPO}/releases/download/'
ASSET = re.compile(r'HX-Edit-Unbound-Setup-(.+)\.exe')
LARGEST = 1024 ** 3                              # bytes: a setup file is a tenth of this


class UpdateError(Exception):
    pass


def test_feed(environ=None):
    """The test address, or None. Only this PC's own: a setting left behind can't point the editor anywhere else."""
    given = (os.environ if environ is None else environ).get('HX_UNBOUND_UPDATE_FEED', '')
    where = urlsplit(given)
    return given if where.scheme == 'http' and where.hostname == '127.0.0.1' else None


def allowed(url, feed=None):
    """Whether a setup file may come from this address: our own releases on GitHub (or the test feed's own PC)."""
    where = urlsplit(url if isinstance(url, str) else '')
    if feed:
        return where.scheme == 'http' and where.netloc == urlsplit(feed).netloc
    return where.scheme == 'https' and where.netloc == 'github.com' and where.path.startswith(DOWNLOADS)


def offered(release, mine, feed=None):
    """The update in GitHub's answer, {'version', 'url', 'size', 'sha256', 'page'}, or None: a newer version than mine
    with a setup file whose address, size and SHA-256 are all there."""
    if not isinstance(release, dict) or release.get('draft') or release.get('prerelease'):
        return None
    tag = release.get('tag_name')
    theirs, ours = app_install.version_key(tag), app_install.version_key(mine)
    if theirs is None or ours is None or theirs <= ours:
        return None
    version = tag[1:] if tag.startswith('v') else tag
    for asset in release.get('assets') or []:
        if not isinstance(asset, dict):
            continue
        found = ASSET.fullmatch(str(asset.get('name') or ''))
        digest = re.fullmatch(r'sha256:([0-9a-f]{64})', str(asset.get('digest') or ''))
        size, url = asset.get('size'), asset.get('browser_download_url')
        if (found and found.group(1) == version and digest and allowed(url, feed)
                and type(size) is int and 0 < size <= LARGEST):
            return {'version': version, 'url': url, 'size': size, 'sha256': digest.group(1),
                    'page': f'https://github.com/{REPO}/releases/tag/{tag}'}
    return None


def ask(url, timeout=15):
    request = urllib.request.Request(url, headers={'User-Agent': 'hx-edit-unbound', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read(4 * 1024 * 1024))


def matches(path, update):
    try:
        if path.stat().st_size != update['size']:
            return False
        with path.open('rb') as file:
            return hashlib.file_digest(file, 'sha256').hexdigest() == update['sha256']
    except OSError:
        return False


def download(update, folder, on_part=None):
    """The setup file, checked, in folder; one already there and right is used again. UpdateError in words otherwise."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"HX-Edit-Unbound-Setup-{update['version']}.exe"
    if matches(target, update):
        return target
    for old in folder.glob('HX-Edit-Unbound-Setup-*'):       # (an earlier update's file, or half of one)
        old.unlink(missing_ok=True)
    part, done = target.with_suffix('.part'), 0
    try:
        request = urllib.request.Request(update['url'], headers={'User-Agent': 'hx-edit-unbound'})
        with urllib.request.urlopen(request, timeout=30) as reply, part.open('wb') as out:
            while chunk := reply.read(1 << 20):
                done += len(chunk)
                if done > update['size']:
                    break
                out.write(chunk)
                if on_part:
                    on_part(done / update['size'])
    except OSError as error:
        part.unlink(missing_ok=True)
        raise UpdateError(f'The download did not finish ({getattr(error, "reason", None) or error}). Try again.') from None
    if not matches(part, update):
        part.unlink(missing_ok=True)
        raise UpdateError('The download is not the file GitHub lists, so it was deleted. Try again later.')
    part.replace(target)
    return target


def drop_setups(mine, folder=None):
    """At a start: the setup files this version no longer needs (its own, and older ones) are deleted."""
    for path in Path(folder or app_install.home() / 'updates').glob('HX-Edit-Unbound-Setup-*'):
        found = ASSET.fullmatch(path.name)
        theirs = app_install.version_key(found.group(1)) if found else None
        if theirs is None or theirs <= app_install.version_key(mine):
            try:
                path.unlink()
            except OSError:                      # (the setup file that started this version may still be ending)
                pass


class Updates:
    """The Workbench's update line. view() is what the page shows: {'mine', 'state', 'version', 'part', 'text'}; state:
    '' (nothing to say), 'available', 'downloading', 'ready' (it runs once HX Edit has closed), 'failed', 'current',
    'checking'. on_change() after each change; close(): ask HX Edit to close."""

    def __init__(self, here, on_change, close, *, trace=None, feed=None):
        self.here, self.on_change, self.close = here, on_change, close
        # (after Go back to the previous version, previous.txt names the newer one)
        back = app_install.named(here['root'], 'previous')
        self.skip, self.trace = back.name if back else None, trace or (lambda line: None)
        self.feed = feed or test_feed()
        self.update = self.file = None
        self.state, self.text, self.part = '', '', 0
        self.busy = Lock()

    def view(self):
        return {'mine': self.here['version'], 'state': self.state, 'version': (self.update or {}).get('version'),
                'part': self.part, 'text': self.text}

    def say(self, state, text='', part=0):
        self.state, self.text, self.part = state, text, part
        try:
            self.on_change()
        except Exception as error:               # (the page only: never the session)
            self.trace({'type': 'update', 'event': 'page-failed', 'error': f'{type(error).__name__}'})

    def start(self, work, *args):
        def run():
            if not self.busy.acquire(blocking=False):
                return
            try:
                work(*args)
            finally:
                self.busy.release()
        thread = Thread(target=run, daemon=True)
        thread.start()
        return thread

    def check(self, asked=False):
        """Ask GitHub on a thread. asked: from the menu, so the answer is said either way, a skipped version too."""
        return self.start(self._check, asked)

    def _check(self, asked):
        if self.file is not None:
            return
        if asked:
            self.say('checking')
        try:
            update = offered(ask(self.feed or FEED), self.here['version'], self.feed)
        except (OSError, ValueError) as error:
            self.trace({'type': 'update', 'event': 'check-failed', 'error': str(error)[:200]})
            self.say(*(('failed', 'Could not reach GitHub to look for an update.') if asked else ('',)))
            return
        self.trace({'type': 'update', 'event': 'checked', 'mine': self.here['version'],
                    'found': update['version'] if update else None})
        if update and (asked or update['version'] != self.skip):
            self.update = update
            self.say('available')
        else:
            self.say('current' if asked else '')

    def act(self, value):
        """The page's buttons: 'install', 'later', 'notes', 'check'. True when it was one of them."""
        if value == 'check':
            self.check(asked=True)
        elif value == 'install' and self.update:
            self.start(self._install)
        elif value == 'notes' and self.update:
            import webbrowser
            webbrowser.open(self.update['page'])
        elif value == 'later' and self.state in ('available', 'failed', 'current'):
            self.say('')
        else:
            return False
        return True

    def _install(self):
        shown = [-1]

        def part(done):
            if int(done * 100) != shown[0]:
                shown[0] = int(done * 100)
                self.say('downloading', part=done)
        self.say('downloading')
        try:
            self.file = download(self.update, app_install.home() / 'updates', part)
        except (UpdateError, OSError) as error:
            self.trace({'type': 'update', 'event': 'download-failed', 'error': str(error)[:200]})
            self.say('failed', str(error))
            return
        self.trace({'type': 'update', 'event': 'downloaded', 'version': self.update['version']})
        self.say('ready')
        self.close()

    def run_setup(self, popen=subprocess.Popen):
        """Start the downloaded setup file, checked once more; the launcher ends right after and the setup file waits for
        that. False when there is none. Called when HX Edit has closed and the Floor's jobs are done."""
        if self.file is None or not matches(self.file, self.update):
            return False
        popen([str(self.file), '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/RELAUNCH=1',
               f"/DIR={self.here['root']}"], cwd=str(self.file.parent), close_fds=True,
              creationflags=getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
        self.trace({'type': 'update', 'event': 'setup-started', 'version': self.update['version']})
        return True
