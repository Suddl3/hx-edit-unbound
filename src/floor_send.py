"""Send to Floor: every picture on the Floor once, then each look change in seconds (hx-unbound-floor auto/floor_look.py).

The Floor and HX Edit share one USB link, and HX Edit holds it while it runs. So:
  - Send to Floor (about 30 min) runs in its own window (floor_send_window.pyw) after HX Edit closes, and opens HX Edit
    Unbound again when it is done.
  - A look change (a background per kind of block, a preset's own background, set A/B) is kept here and reaches the
    Floor in a few seconds whenever the link is free: when HX Edit Unbound starts (before HX Edit takes the link), or
    at once with "Apply now", which closes HX Edit and opens it again.

What this keeps, next to the NAM library:
  floor-send.json      the file the Floor tool reads (floor_store's, plus "cutout", the look's "stored" presets and "mode")
  floor-sent.json      what the last finished send put on the Floor (the tool writes it)
  floor-look.json      the look last applied to the Floor ({"look": hash}); a different hash = a change still to apply

The Floor tools come from an hx-unbound-floor checkout: HX_UNBOUND_FLOOR, settings "floorTools", or ../hx-unbound-floor
next to this editor's folder (setup.ps1 puts it there, like helix-lt-nam). They need the firmware's developer file
(.live.json, from the firmware builder): settings "floorLiveJson" or HX_LIVE_JSON, else the newest one in Downloads.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile

import floor_store

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM'
STORE_FILE, SENT_FILE, LOOK_FILE = 'floor-send.json', 'floor-sent.json', 'floor-look.json'

# The real-gear art pack (Suddl3/hx-unbound-art, release real-gear-2026-12-02; SHA256SUMS.txt there)
ART_REPO = 'Suddl3/hx-unbound-art'
ART_TAG = 'real-gear-2026-12-02'
ART_FILES = {'named': ('real-gear-named.zip', '7634415b68a5a447598ce5f87ce1d875058bba7e5dad5b30f7b8d20b0808227c', 246505714),
             'plain': ('real-gear-plain.zip', '45cca878aaa041b8617694fc83276b475d1a77e430e369f2fa7e6c5655ed2103', 246317851)}
ART_DIR = DATA / 'art' / 'real-gear'
FLOOR_MODELS = DATA / 'floor-art'


class SendError(Exception):
    pass


HANDED_OVER = False     # Send to Floor / Apply now started the send window this run: it has the Floor's link now


def _settings():
    from nam_catalog import load_settings
    return load_settings()


# ---- the Floor tools --------------------------------------------------------------------------------------------------

def tools_root(settings=None):
    """The hx-unbound-floor checkout, or None."""
    settings = _settings() if settings is None else settings
    for candidate in (os.environ.get('HX_UNBOUND_FLOOR'), settings.get('floorTools'), ROOT.parent / 'hx-unbound-floor'):
        if candidate and (Path(candidate) / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').is_file():
            return Path(candidate).resolve()
    return None


def live_json(settings=None):
    """The firmware's developer file (.live.json), or None."""
    settings = _settings() if settings is None else settings
    for candidate in (settings.get('floorLiveJson'), os.environ.get('HX_LIVE_JSON')):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    downloads = Path.home() / 'Downloads'
    found = sorted(downloads.glob('*.live.json'), key=lambda p: p.stat().st_mtime, reverse=True) if downloads.is_dir() else []
    return found[0] if found else None


def hx_edit_res():
    """HX Edit's own res folder (its model list and pictures), as nam_catalog.prepare_copy finds HX Edit."""
    for base in (ROOT / 'build' / 'HX Edit', os.environ.get('HX_EDIT_SOURCE_DIRECTORY'),
                 Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Line6' / 'HX Edit'):
        if base and (Path(base) / 'res' / 'Helix.sym').is_file():
            return Path(base) / 'res'
    return None


def python():
    """A console-less python.exe of this environment (pythonw cannot give the tool's lines back)."""
    exe = Path(sys.executable)
    console = exe.with_name('python.exe')
    return console if console.is_file() else exe


def readiness(settings=None):
    """(ready, what is missing in words) for the Floor tools."""
    settings = _settings() if settings is None else settings
    missing = []
    if not tools_root(settings):
        missing.append('the Floor tools (hx-unbound-floor next to this editor: run setup.ps1 again)')
    if not live_json(settings):
        missing.append("your firmware's developer file (.live.json from the firmware builder)")
    if not hx_edit_res():
        missing.append('Line 6 HX Edit 3.82')
    try:
        import usb  # noqa: F401
        import libusb_package  # noqa: F401
    except ImportError:
        missing.append('the USB packages (pyusb, libusb-package: run setup.ps1 again)')
    return not missing, missing


def tool_command(action, store, record, settings=None):
    root = tools_root(settings)
    if not root:
        raise SendError('The Floor tools are not there: run setup.ps1 again.')
    return [str(python()), str(root / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py'), action, '--input', str(store),
            '--record', str(record), '--json']


def tool_env(settings=None):
    env = dict(os.environ)
    live = live_json(settings)
    if live:
        env['HX_LIVE_JSON'] = str(live)
    res = hx_edit_res()
    if res:
        env['HX_EDIT_RES'] = str(res)
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def run_tool(action, store, record, on_event=None, settings=None, timeout=None):
    """Run floor_look.py; on_event(dict) for each line it says. The last event (done / look / error / cancelled)."""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    process = subprocess.Popen(tool_command(action, store, record, settings), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                               env=tool_env(settings), creationflags=flags)
    last = {'event': 'error', 'message': 'The Floor tool ended without a word.'}
    timer = threading.Timer(timeout, process.kill) if timeout else None
    if timer:
        timer.start()
    try:
        for line in process.stdout:
            line = line.strip()
            if not line.startswith('{'):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            last = event
            if on_event:
                on_event(event)
        process.wait()
    finally:
        if timer:
            timer.cancel()
    if process.returncode and last.get('event') not in ('error', 'cancelled'):
        last = {'event': 'error', 'message': f'The Floor tool stopped (code {process.returncode}).'}
    return last


# ---- what goes on the Floor -------------------------------------------------------------------------------------------

def library_folder():
    from nam_library import FOLDER
    return Path(FOLDER)


def paths(folder=None):
    folder = Path(folder) if folder else library_folder()
    return folder / STORE_FILE, folder / SENT_FILE, folder / LOOK_FILE


def gear_folder(settings=None):
    """The real-gear pictures the Floor gets, or None for the 3D set only: settings "floorGear" ("real" / "3d"; real when
    a pack is there), the pack from realGearArt or the downloaded one."""
    settings = _settings() if settings is None else settings
    look = settings.get('floorLook') if isinstance(settings.get('floorLook'), dict) else {}
    if look.get('gear') == '3d':
        return None
    from nam_catalog import REAL_GEAR_ART_KEY, REAL_GEAR_VARIANTS
    chosen = settings.get(REAL_GEAR_ART_KEY)
    folder, variant = (chosen.get('folder'), chosen.get('variant')) if isinstance(chosen, dict) else (chosen, None)
    variant = variant if variant in REAL_GEAR_VARIANTS else REAL_GEAR_VARIANTS[0]
    for base in (folder, ART_DIR):
        if isinstance(base, (str, Path)) and str(base):
            base = Path(base)
            if (base / variant).is_dir():
                return base / variant
            if base.is_dir() and any(base.glob('*.png')):
                return base
    return None


def models_folder(settings=None, out=None):
    """A folder of every model picture under HX Edit's file names, real gear first (when chosen) and the 3D set after it,
    as hx-unbound-floor's hxart_from_pack.py makes it. Only files that changed are copied."""
    table = json.loads((HERE / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8'))['icons']
    real = gear_folder(settings)
    out = Path(out) if out else FLOOR_MODELS / ('models-' + (real.name if real else '3d'))
    out.mkdir(parents=True, exist_ok=True)
    stock = HERE / 'helix_model_icons' / 'hxedit'
    sharp = ROOT / 'art' / 'helix-gear-art'          # setup.ps1's art pack: the 3D renders at full size
    counts = {'real': 0, '3d': 0}
    for name, entry in table.items():
        source = real / f"{entry['render']}.png" if real else None
        kind = 'real'
        if not source or not source.is_file():
            source, kind = sharp / str(entry.get('full') or ''), '3d'
        if not entry.get('full') or not source.is_file():
            source = stock / name
        if not source.is_file():
            continue
        target = out / name
        if not target.is_file() or target.stat().st_size != source.stat().st_size or \
                target.stat().st_mtime < source.stat().st_mtime:
            shutil.copyfile(source, target)
        counts[kind] += 1
    return out, counts


def stored_scenes(settings=None):
    """{"<setlist * 128 + preset>": scene} from Focus Mode's preset looks (a whole preset's own background); a block's
    own background inside one preset has no place on the Floor yet."""
    from focus_view import preset_looks
    settings = _settings() if settings is None else settings
    out = {}
    for key, entry in preset_looks(settings).items():
        setlist, preset = (int(x) for x in key.split(':'))
        if entry.get('scene'):
            out[str(setlist * 128 + preset)] = entry['scene']
    return out


def store_contents(library, memory, settings=None, models=None):
    """The file the Floor tool reads for a send or a look: floor_store's, with every gear picture see-through ("cutout"),
    the preset looks ("stored") and set A/B ("mode")."""
    settings = _settings() if settings is None else settings
    look = dict(settings.get('floorLook') or {})
    if models:
        look['modelsDir'] = str(models)
    slots = {slot: {'name': name, 'contentId': content} for slot, name, content in memory.slots()} if memory else {}
    store = floor_store.build(slots, library.payload_metadata() if library else {},
                              pictures=getattr(library, 'pictures', None), look=look)
    backgrounds = store.get('backgrounds')
    if not backgrounds:
        raise SendError('This editor has no backgrounds folder (src/focus_backgrounds).')
    backgrounds['cutout'] = True
    assign = backgrounds['assign']
    if not isinstance(assign.get('scenes'), list):              # (a choice kept without its scenes list)
        assign = floor_store.assignment(assign, [scene['id'] for scene in floor_store.scenes()])
    backgrounds['assign'] = dict(assign, stored=stored_scenes(settings))
    backgrounds['mode'] = 1 if look.get('mode') == 1 and backgrounds.get('theme') else 0
    return store


def look_hash(store):
    """What a look change changes (the assignment, theme, mode and stored presets): equal hashes = nothing to apply."""
    bg = store.get('backgrounds') or {}
    part = {key: bg.get(key) for key in ('assign', 'theme', 'mode')}
    return hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()[:16]


def write_store(library, memory, settings=None, with_models=True):
    """Write floor-send.json (with the merged models folder for a send); its path and contents."""
    store_path, _, _ = paths(getattr(library, 'folder', None))
    models = models_folder(settings)[0] if with_models else None
    store = store_contents(library, memory, settings, models)
    floor_store.write(store_path, store)
    return store_path, store


def mark_applied(store, folder=None):
    _, _, look_path = paths(folder)
    look_path.write_text(json.dumps({'look': look_hash(store)}) + '\n', encoding='utf-8')


def unsent(sent, store, settings=None):
    """What the look chosen here needs that the last send did not put on the Floor, in words ([] for nothing): a capture
    slot's picture (floor_look.py's record keeps each slot's picture: "nam"), the gear pictures (real gear or 3D: the
    record's "models_dir"), a background this editor has that was not sent. Only Send to Floor puts pictures there."""
    settings = _settings() if settings is None else settings
    out = []
    if isinstance(sent.get('nam'), dict):
        slots = (store.get('nam') or {}).get('slots') or {}
        now = {str(k): v.get('picture') for k, v in slots.items() if isinstance(v, dict) and v.get('picture')}
        changed = sorted((k for k, picture in now.items() if sent['nam'].get(k) != picture), key=lambda k: int(k) if k.isdigit() else 0)
        if changed:
            out.append(('the capture picture for slot ' if len(changed) == 1 else 'the capture pictures for slots ') + ', '.join(changed))
    if sent.get('models_dir'):
        real = gear_folder(settings)
        want = 'models-' + (real.name if real else '3d')
        if Path(str(sent['models_dir'])).name != want:
            out.append({'named': 'the real-gear pictures with brand names', 'plain': 'the plain real-gear pictures'}.get(
                real.name, 'the real-gear pictures') if real else 'the 3D gear pictures')
    if isinstance(sent.get('scenes'), list) and sent['scenes']:
        new = [scene['id'] for scene in floor_store.scenes() if scene['id'] not in sent['scenes']]
        if new:
            out.append(f'{len(new)} new background' + ('s' if len(new) != 1 else ''))
    return out


def floor_state(library=None, memory=None, settings=None):
    """What the page shows under "On your Floor": {sent: {...} or None, partial, pending, stale: [what the chosen look
    needs that was not sent, in words], ready, missing, gear}."""
    settings = _settings() if settings is None else settings
    folder = getattr(library, 'folder', None)
    store_path, sent_path, look_path = paths(folder)
    sent = None
    try:
        sent = json.loads(sent_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    pending, stale = False, []
    if isinstance(sent, dict) and library is not None:
        try:
            applied = json.loads(look_path.read_text(encoding='utf-8')).get('look')
        except (OSError, ValueError):
            applied = None
        try:
            store = store_contents(library, memory, settings)
            pending = applied != look_hash(store)
            stale = unsent(sent, store, settings)
        except (SendError, ValueError, OSError):
            pending = False
    ready, missing = readiness(settings)
    real = gear_folder(settings)
    return {'sent': None if not sent else {
                'when': sent.get('written'), 'pictures': sent.get('pictures'), 'backgrounds': len(sent.get('scenes') or []),
                'size': sent.get('size'), 'lookA': sent.get('look_a'), 'gear': 'real' if 'models-' in str(sent.get('models_dir'))
                and not str(sent.get('models_dir')).endswith('models-3d') else '3d', 'scenes': sent.get('scenes') or []},
            'partial': Path(str(sent_path) + '.partial').is_file(), 'pending': pending, 'stale': stale, 'ready': ready,
            'missing': missing, 'gear': {'real': str(real) if real else None, 'pack': pack_state(settings)}}


# ---- applying a look while the link is free ----------------------------------------------------------------------------

def apply_look(library, memory, settings=None, timeout=90):
    """Send the current look to the Floor (floor_look.py look). Only when something was sent from here and the look
    changed. The tool's last event, or None when there was nothing to do."""
    settings = _settings() if settings is None else settings
    store_path, sent_path, _ = paths(getattr(library, 'folder', None))
    if not sent_path.is_file() or not readiness(settings)[0]:
        return None
    store = store_contents(library, memory, settings)
    state = floor_state(library, memory, settings)
    if not state['pending']:
        return None
    floor_store.write(store_path, store)
    event = run_tool('look', store_path, sent_path, settings=settings, timeout=timeout)
    if event.get('event') == 'look':
        mark_applied(store, getattr(library, 'folder', None))
    return event


# ---- the real-gear art pack ---------------------------------------------------------------------------------------------

def pack_state(settings=None):
    """{variant: True} for the packs unzipped here."""
    return {variant: (ART_DIR / variant).is_dir() and any((ART_DIR / variant).glob('*.png')) for variant in ART_FILES}


def _token():
    """A GitHub token for a private release (someone invited to the art repository): GITHUB_TOKEN, else GitHub CLI's."""
    if os.environ.get('GITHUB_TOKEN'):
        return os.environ['GITHUB_TOKEN']
    gh = shutil.which('gh')
    if not gh:
        return None
    try:
        out = subprocess.run([gh, 'auth', 'token'], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _open_asset(name):
    """An HTTP response for the release file: the public download (HX Unbound Art is public since 2026-12-02), else,
    should it ever be private again, through the API with a token. SendError with words a person can act on."""
    public = f'https://github.com/{ART_REPO}/releases/download/{ART_TAG}/{name}'
    try:
        return urllib.request.urlopen(urllib.request.Request(public, headers={'User-Agent': 'hx-edit-unbound'}), timeout=30)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise SendError(f'The download was refused ({error.code}). Try again later.') from None
    except OSError as error:
        raise SendError(f'No connection to GitHub ({error}).') from None
    token = _token()
    if not token:
        raise SendError(f"GitHub has no real-gear pack at HX Unbound Art's release {ART_TAG} (it may have moved). Update "
                        "HX Edit Unbound and try again, or unzip the pack yourself and set realGearArt to its folder.")
    headers = {'User-Agent': 'hx-edit-unbound', 'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json'}
    try:
        with urllib.request.urlopen(urllib.request.Request(
                f'https://api.github.com/repos/{ART_REPO}/releases/tags/{ART_TAG}', headers=headers), timeout=30) as reply:
            assets = json.load(reply).get('assets') or []
    except urllib.error.HTTPError as error:
        raise SendError(f"GitHub has no real-gear pack at HX Unbound Art's release {ART_TAG} ({error.code}). Update "
                        "HX Edit Unbound and try again, or unzip the pack yourself and set realGearArt to its folder.") from None
    except OSError as error:
        raise SendError(f'No connection to GitHub ({error}).') from None
    asset = next((a for a in assets if a.get('name') == name), None)
    if not asset:
        raise SendError(f'The release {ART_TAG} has no {name}.')
    try:
        return urllib.request.urlopen(urllib.request.Request(asset['url'], headers=dict(
            headers, Accept='application/octet-stream')), timeout=30)
    except OSError as error:
        raise SendError(f'The download failed ({error}).') from None


def download_pack(variant='named', on_progress=None, cancel=None):
    """Download, check (SHA-256) and unzip one real-gear pack into ART_DIR/<variant>, then make it the editor's
    realGearArt. on_progress(done, total) while downloading; cancel: a threading.Event."""
    if variant not in ART_FILES:
        raise SendError(f'No pack {variant!r}.')
    name, digest, size = ART_FILES[variant]
    ART_DIR.mkdir(parents=True, exist_ok=True)
    part = ART_DIR / (name + '.part')
    hasher = hashlib.sha256()
    done = 0
    with _open_asset(name) as reply, open(part, 'wb') as out:
        total = int(reply.headers.get('Content-Length') or size)
        while True:
            if cancel is not None and cancel.is_set():
                raise SendError('Download stopped.')
            chunk = reply.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            hasher.update(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(done, total)
    if hasher.hexdigest() != digest:
        part.unlink(missing_ok=True)
        raise SendError('The download came out wrong (its checksum differs). Try again.')
    if on_progress:
        on_progress(total, total, 'unzipping')
    target = ART_DIR / variant
    staging = ART_DIR / (variant + '.new')
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(part) as archive:
        for member in archive.infolist():
            path = Path(member.filename)
            if member.is_dir() or path.is_absolute() or '..' in path.parts or path.suffix.lower() != '.png':
                continue
            if len(path.parts) != 2 or path.parts[0] != variant:
                continue
            (staging / path.name).parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, open(staging / path.name, 'wb') as out:
                shutil.copyfileobj(source, out)
    shutil.rmtree(target, ignore_errors=True)
    staging.rename(target)
    part.unlink(missing_ok=True)
    from nam_catalog import REAL_GEAR_ART_KEY, save_setting
    save_setting(REAL_GEAR_ART_KEY, {'folder': str(ART_DIR), 'variant': variant})
    return target, sum(1 for _ in target.glob('*.png'))


# ---- Send to Floor / Apply now: hand over to the window ------------------------------------------------------------------

def start_window(kind, library, memory, relaunch, settings=None):
    """kind "send": write the file (with the models folder) and start the send window; "apply": the look only. The window
    waits for HX Edit to close, does the work, and opens HX Edit Unbound again with `relaunch` (the launcher's own command
    line). The window's process."""
    settings = _settings() if settings is None else settings
    ready, missing = readiness(settings)
    if not ready and not (len(missing) == 1 and 'developer file' in missing[0]):    # (the window asks for that one)
        raise SendError('Missing: ' + '; '.join(missing) + '.')
    _, sent_path, _ = paths(getattr(library, 'folder', None))
    if kind == 'apply' and not sent_path.is_file():
        raise SendError('Nothing has been sent to the Floor from here yet: Send to Floor first.')
    store_path, _ = write_store(library, memory, settings, with_models=kind == 'send')
    window = HERE / 'floor_send_window.pyw'
    exe = Path(sys.executable)
    windowed = exe.with_name('pythonw.exe') if exe.with_name('pythonw.exe').is_file() else exe
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    return subprocess.Popen([str(windowed), str(window), '--store', str(store_path), '--record', str(sent_path),
                             '--relaunch', json.dumps(relaunch or []), *(['--apply'] if kind == 'apply' else [])],
                            cwd=str(HERE), creationflags=flags, close_fds=True)


def close_hx_edit():
    """Ask HX Edit's main window to close, as its own close button does (it asks about unsaved changes itself)."""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    buffer = ctypes.create_unicode_buffer(256)
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):       # GW_OWNER: top level
            user32.GetWindowTextW(hwnd, buffer, 256)
            if buffer.value.startswith(('HX Edit - ', 'HX Edit Unbound - ')) or buffer.value in ('HX Edit', 'HX Edit Unbound'):
                found.append(hwnd)
        return True
    user32.EnumWindows(visit, 0)
    for hwnd in found:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)                                    # WM_CLOSE
    return bool(found)


# ---- the "On your Floor" strip's actions (the classic Floor look page and the Workbench's Floor look) -----------------

def relaunch_command():
    """The launcher's own command line, to open HX Edit Unbound again after the send window's work."""
    return [sys.executable, os.path.abspath(sys.argv[0]), *sys.argv[1:]] if sys.argv and sys.argv[0] else []


class FloorActions:
    """What the "On your Floor" strip does, for either page: its state (floor_state plus the art download), Send to
    Floor / Apply now (the send window, then HX Edit closes), and the real-gear download. Each page routes the answers
    its own way: say(words, busy) for its status line, post(art) for a download's progress (called on the download's
    thread; the page's own thread then hands it to art_event)."""

    def __init__(self, library, memory_of=None, say=None, post=None, relaunch=None, settings=None, close_after=1.5):
        self.library = library
        # (the Floor's slots as this PC remembers them: a FloorMemory for the library's folder, made when it is needed)
        self.memory_of = memory_of or (lambda: _memory(library))
        self.say = say or (lambda words, busy=False: None)
        self.post = post or (lambda art: self.art_event(art))
        self.relaunch = relaunch
        self.settings = settings          # (tests: the settings to use; None reads settings.json each time)
        self.close_after = close_after
        self.art = None                   # {variant, done, total, phase, running, stop, count?, error?}
        self.base = None                  # the last floor_state (state() refreshes it; art_event reuses it)

    def state(self, fresh=True):
        """The strip's state: floor_state with "art" (the download), or the last one with the download's progress."""
        if fresh or self.base is None:
            try:
                self.base = floor_state(self.library, self.memory_of(), self.settings)
            except (OSError, ValueError, SendError) as error:
                self.base = {'sent': None, 'error': str(error), 'ready': False, 'missing': [], 'pending': False}
        return dict(self.base, art={k: v for k, v in self.art.items() if k != 'stop'} if self.art else None)

    def hand_over(self, kind):
        """Send to Floor ("send") or Apply now ("apply"): the send window starts and HX Edit closes a moment later (it
        asks about unsaved changes itself). True when the window started."""
        if kind not in ('send', 'apply'):
            return False
        try:
            start_window(kind, self.library, self.memory_of(), relaunch_command() if self.relaunch is None else self.relaunch,
                         self.settings)
        except (SendError, OSError, ValueError) as error:
            self.say(f'Floor: {error}')
            return False
        global HANDED_OVER
        HANDED_OVER = True
        self.say('Sending to the Floor in its own window. HX Edit closes now and opens again when it is done.'
                 if kind == 'send' else 'Putting the look on the Floor. HX Edit closes now and opens again in a moment.')
        if self.close_after is not None:
            threading.Timer(self.close_after, close_hx_edit).start()
        return True

    def art_get(self, variant, download=None):
        """Get real-gear pictures: the pack downloads on its own thread. False when one is already downloading or the
        variant is unknown."""
        if variant not in ART_FILES or (self.art and self.art.get('running')):
            return False
        stop = threading.Event()
        self.art = {'variant': variant, 'done': 0, 'total': ART_FILES[variant][2], 'phase': 'download',
                    'running': True, 'stop': stop}
        download = download or download_pack

        def run():
            def progress(done, total, phase='download'):
                self.post({'done': done, 'total': total, 'phase': phase, 'running': True})
            try:
                folder, count = download(variant, progress, stop)
                self.post({'running': False, 'count': count, 'folder': str(folder)})
            except (SendError, OSError, ValueError) as error:
                self.post({'running': False, 'error': str(error)})
        threading.Thread(target=run, daemon=True).start()
        self.say('Downloading the real-gear pictures (246 MB) …', True)
        return True

    def art_stop(self):
        if self.art and self.art.get('running'):
            self.art['stop'].set()
            return True
        return False

    def art_event(self, art):
        """A download's progress or end (from post): kept for state(), and said on the status line. The words said."""
        if self.art is None or not isinstance(art, dict):
            return None
        self.art.update(art)
        if art.get('running'):
            mb = (art.get('done') or 0) / 1e6
            words, busy = ('Unzipping the real-gear pictures …' if art.get('phase') == 'unzipping' else
                           f'Downloading the real-gear pictures: {mb:.0f} of {(art.get("total") or 0) / 1e6:.0f} MB'), True
        elif art.get('error'):
            words, busy = art['error'], False
        else:
            words, busy = f'Real-gear pictures ready ({art.get("count")} pictures). Send to Floor puts them on the Floor.', False
        self.say(words, busy)
        return words


def _memory(library):
    from floor_memory import FloorMemory
    return FloorMemory(library.folder)
