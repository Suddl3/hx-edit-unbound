"""Package HX Edit Unbound for Windows: a version folder with its own Python and everything setup.ps1 puts beside a
clone, and the setup file that installs it (docs/INSTALLER.md).

  python src/build-windows.py 0.12.0                the version folder and the setup file, in src/build/installer/
  python src/build-windows.py 0.12.0 --no-setup     the version folder only

What goes in comes from setup.ps1's own lines (packages, converter, Floor tools, link bridge), so a release changes them
in one place. Everything downloaded is pinned by its SHA-256 (the packages by version). HX Edit is not in it, nor
anything of Line 6's: each launch makes its own copy from the player's install, as a clone does.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from urllib.request import urlopen
from zipfile import ZipFile

from app_install import version_key
from focus_view import prepare_focus
from nam_sidebar import prepare_sidebar
from tone_browser import ROOT, SDK_ASSETS, SDK_VERSION, browser_sdk, prepare_browser

REPO = ROOT.parent
CACHE = ROOT / 'build' / 'package-cache'
SAFE = {'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}        # (Python before 3.11.4 has no filters)

# python-build-standalone: a whole Python, with tkinter (the send window, the first start) and venv and pip (the training
# tools), which python.org's embeddable one leaves out. 3.11, as the tests and the training tools' pins.
PYTHON_URL = ('https://github.com/astral-sh/python-build-standalone/releases/download/20261215/'
              'cpython-3.11.18%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz')
PYTHON_SHA256 = '6d08094757f2f7a0dc7bd6f64bdbd4cab2210c4ba203344cd496b1d506c0379e'
# Inno Setup's compiler, as NuGet has it: files only, nothing is installed on the PC that builds.
INNO_URL = 'https://api.nuget.org/v3-flatcontainer/tools.innosetup/7.1.1/tools.innosetup.7.1.1.nupkg'
INNO_SHA256 = '116cc1548c861f2f9bb9aef9b3017ed834e49804b6435853a8b6ba2e8f76ba67'

APP_FILES = (
    'start-hx-edit-nam.pyw', 'nam_catalog.py', 'real_names.csv', 'nam_convert.py', 'nam_import.js', 'nam_inventory.py',
    'nam_view.js', 'nam_library.py', 'library_card.html', 'tone3000.py', 'tone_browser.py', 'tone_card.html', 'tone_side.html',
    'tone_preview.py', 'tone_view.js', 'nam_light.py', 'nam_modes.py', 'nam_optimize.py', 'nam_level.py', 'nam_level_flow.py',
    'nam_level_measure.py', 'nam_ab.py', 'nam_ab_render.py',
    'floor_reference.py', 'floor_capture.py', 'floor_firmware.py', 'floor_store_contract.py', 'floor_lite_store.py', 'floor_capture_store.py', 'floor_amps.py',
    'floor_store_live.py', 'floor_store_live.js',
    'floor_raw_converter.py', 'nam_navigation.py',
    'navigation_host.py', 'floor_inventory.py', 'device_connection_watch.py',
    'library_slot_state.js', 'automatic_slot_discovery.js', 'native_export_observer.js',
    'nav_resources.py', 'nav_banner.js', 'target_binding.js',
    'nam_sidebar.py', 'nam_sidebar.js', 'NamLibrary.cs', 'floor_memory.py', 'capture_icons.py',
    'dsp_meter.py', 'dsp_meter.js', 'window_keep.js', 'menu_row.js', 'menu_dark.js', 'setlists.js', 'floor_store.py',
    'focus_view.py', 'focus_view.js', 'focus_view.html',
    'pane_controls.js', 'floor_packs.js', 'floor_settings.py', 'floor_settings.js', 'floor_settings_list.json', 'floor_settings_change.py', 'floor_settings_live.js', 'floor_settings_keep.py', 'floor_metronome.py', 'metronome.js', 'floor_unbound.py', 'floor_unbound_files.py', 'workbench.py', 'workbench.html', 'workbench_layout.js', 'engine_badge.js', 'amp_send.js', 'snapshot_amps.js', 'amp_rule.js', 'amp_version_rule.py', 'generic_pictures.js', 'dsp_costs.py', 'window_frame.py',
    # Send to Floor, its window, the live look, look sync and the link bridge (main() imports link_proxy at every start),
    # the training tools' finder (nam_light) and what the launcher imports, followed through (the Lite migration).
    # tests/test_package_files.py and tests/test_macos_library_files.py check the list is complete.
    'floor_lite_migration.py', 'lite_migration_ui.py',
    'floor_send.py', 'floor_send_window.pyw', 'floor_live.py', 'floor_presets.py', 'gear_follow.py', 'link_proxy.py',
    'nam_tools.py',
    # An installed editor's own: where it is, its first start, its updates (docs/INSTALLER.md)
    'app_install.py', 'app_update.py', 'floor_version.py', 'first_start.py', 'hx-edit-unbound.ico', 'unbound-backdrop.png',
)
# Pictures the app's patches and the library read at run time (capture_icons, nam_catalog, nav_resources), and the
# gear renders and Focus View scenes Focus View, the Workbench and the Floor look read (focus_view, floor_store, floor_send).
ASSET_FOLDERS = ('nam_capture_icons', 'nam_category_icons', 'nav_images', 'helix_model_icons', 'focus_backgrounds')
# Kept on the maker's PC only (.gitignore: the art pack's sources and samples), never packaged.
LOCAL_ONLY = {'helix_model_icons': ('full', '128', 'contact-sheet.png'), 'focus_backgrounds': ('plates', 'samples')}
# Of the Floor tools, what the editor never runs
FLOOR_LEFT_OUT = ('helix-floor/docs', 'tests', 'floor-web')


def setup_pins(text=None):
    """setup.ps1's own lines: {'packages', 'converter', 'floorTools', 'bridgeTag', and the two repositories' addresses}."""
    text = (REPO / 'setup.ps1').read_text(encoding='utf-8') if text is None else text

    def value(name):
        return re.search(rf"^\$?{re.escape(name)} = '([^']+)'", text, re.M).group(1)
    listed = re.search(r'^\$Packages = @\((.*?)\)', text, re.M | re.S).group(1)
    return {'packages': re.findall(r"'([^']+)'", listed), 'converter': value('$ConverterCommit'),
            'floorTools': value('$FloorToolsCommit'), 'bridgeTag': value('$LinkBridgeTag'),
            'converterRepo': value('$ConverterRepo'), 'floorToolsRepo': value('$FloorToolsRepo')}


def pinned_packages(pins):
    """setup.ps1's packages, each at one version: the one without its own (numpy) at the training tools'."""
    train = dict(line.split('==') for line in (REPO / 'requirements-train.txt').read_text(encoding='utf-8').splitlines()
                 if re.fullmatch(r'[\w.\-]+==[\w.+]+', line.strip()))
    return [name if '==' in name else f'{name}=={train[name]}' for name in pins['packages']]


def fetch(url, digest):
    """A pinned download, kept in the cache; never used unless its SHA-256 is right."""
    CACHE.mkdir(parents=True, exist_ok=True)
    kept = CACHE / digest
    if not kept.is_file():
        with urlopen(url, timeout=60) as reply:
            kept.with_suffix('.part').write_bytes(reply.read())
        found = sha256(kept.with_suffix('.part').read_bytes()).hexdigest()
        if found != digest:
            raise RuntimeError(f'{url} has SHA-256 {found}, not {digest}')
        kept.with_suffix('.part').replace(kept)
    return kept


def pinned_checkout(given, name, url, *commits):
    """The checkout named on the command line or beside this one; without either, these commits alone from GitHub, in
    the package cache (as GitHub's own build of a release does)."""
    if given or (REPO.parent / name / '.git').exists():
        return Path(given or REPO.parent / name)
    folder = CACHE / name
    if not (folder / '.git').is_dir():
        subprocess.run(['git', 'init', '--quiet', str(folder)], check=True)
    for commit in commits:
        subprocess.run(['git', '-C', str(folder), 'fetch', '--quiet', '--depth', '1', url, commit], check=True)
    return folder


def checkout_files(folder, commit, destination, leave_out=()):
    """The files of one commit of a checkout beside the repository, as git has them (no .git)."""
    destination.mkdir(parents=True)
    archive = CACHE / f'{commit}.tar'
    CACHE.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git', '-c', 'core.autocrlf=false', '-C', str(folder), 'archive', '--format=tar', '-o', str(archive), commit, '.',
                    *(f':(exclude){path}' for path in leave_out)], check=True)
    with tarfile.open(archive) as files:
        files.extractall(destination, **SAFE)
    archive.unlink()


def add_runtime(destination, packages):
    """The Python and the editor's packages, compiled, so a first start has nothing to write."""
    with tarfile.open(fetch(PYTHON_URL, PYTHON_SHA256)) as files:
        files.extractall(destination.parent, **SAFE)
    (destination.parent / 'python').rename(destination)
    for name in ('include', 'libs', 'Lib/test', 'Lib/idlelib', 'Lib/lib2to3/tests'):
        shutil.rmtree(destination / name, ignore_errors=True)
    python = str(destination / 'python.exe')
    clean = {key: value for key, value in os.environ.items() if not key.startswith(('PYTHON', 'PIP_'))}
    subprocess.run([python, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--no-user',
                    '--only-binary=:all:', *packages], check=True, env=clean)
    subprocess.run([python, '-c', 'import frida, msgpack, numpy, PIL, sounddevice, soundfile, usb, libusb_package, truststore, tkinter, '
                    'venv, ensurepip'], check=True, env=clean)
    subprocess.run([python, '-m', 'compileall', '-q', '-j', '2', '--invalidation-mode', 'unchecked-hash',
                    str(destination / 'Lib')], env=clean, stdout=subprocess.DEVNULL)


def add_editor(editor, bridge_tag):
    """The repository's layout, with the files the app loads: src, requirements-train.txt, link-bridge."""
    src = editor / 'src'
    src.mkdir(parents=True)
    for name in APP_FILES:
        shutil.copyfile(ROOT / name, src / name)
    for name in ASSET_FOLDERS:
        shutil.copytree(ROOT / name, src / name, ignore=lambda folder, names, name=name: [
            entry for entry in names if entry == '__pycache__' or
            Path(folder) == ROOT / name and entry in LOCAL_ONLY.get(name, ())])
    # The windows' own programs, built here so a player's PC never compiles anything
    sidebar = prepare_sidebar()
    shutil.copyfile(sidebar, src / sidebar.name)
    shutil.copyfile(sidebar.with_suffix('.exe.sha256'), src / (sidebar.name + '.sha256'))
    built = ROOT / 'build' / f'tone-browser-{SDK_VERSION}'
    (built / 'ToneBrowser.exe').unlink(missing_ok=True)          # (one built here before has HX Edit's own icon in it)
    helpers = (prepare_browser(ROOT / 'hx-edit-unbound.ico'), prepare_focus())
    target = src / 'build' / built.name
    target.mkdir(parents=True)
    for name in (*(helper.name for helper in helpers), *(Path(asset).name for asset in SDK_ASSETS)):
        shutil.copyfile(built / name, target / name)
    (built / 'ToneBrowser.exe').unlink()                         # (this checkout's own launches build theirs again)
    with browser_sdk() as sdk:
        for name in ('LICENSE.txt', 'NOTICE.txt'):
            (target / name).write_bytes(sdk.read(name))
    for name in ('requirements-train.txt', 'README.md'):
        shutil.copyfile(REPO / name, editor / name)
    import link_proxy
    bridge = fetch(f'https://github.com/Suddl3/hx-edit-unbound/releases/download/{bridge_tag}/{link_proxy.NAME}', link_proxy.PINNED)
    (editor / 'link-bridge').mkdir()
    shutil.copyfile(bridge, editor / 'link-bridge' / link_proxy.NAME)


def build_launcher(output, version):
    numbers = '.'.join(map(str, version_key(version)[:3]))
    info = CACHE / 'launcher-version.cs'
    info.write_text(f'[assembly: System.Reflection.AssemblyVersion("{numbers}.0")]\n'
                    '[assembly: System.Reflection.AssemblyProduct("HX Edit Unbound")]\n'
                    '[assembly: System.Reflection.AssemblyTitle("HX Edit Unbound")]\n', encoding='ascii')
    compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework/v4.0.30319/csc.exe'
    subprocess.run([str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/reference:System.Windows.Forms.dll',
                    f'/win32icon:{ROOT / "hx-edit-unbound.ico"}', f'/out:{output}', str(ROOT / 'windows-launcher.cs'),
                    str(info)], check=True)


def package_windows(version, converter=None, floor_tools=None):
    """src/build/installer/<version>/: 'HX Edit Unbound.exe' and versions/<version>/, as the setup file installs them."""
    from nam_tools import FIT_COMMIT
    pins = setup_pins()
    converter = pinned_checkout(converter, 'helix-lt-nam', pins['converterRepo'], pins['converter'], FIT_COMMIT)
    floor_tools = pinned_checkout(floor_tools, 'hx-unbound-floor', pins['floorToolsRepo'], pins['floorTools'])
    stage = ROOT / 'build' / 'installer' / version
    shutil.rmtree(stage, ignore_errors=True)
    folder = stage / 'versions' / version
    folder.mkdir(parents=True)
    add_editor(folder / 'editor', pins['bridgeTag'])
    checkout_files(converter, pins['converter'], folder / 'helix-lt-nam', ('docs', 'tests', 'web'))
    checkout_files(converter, FIT_COMMIT, folder / 'helix-lt-nam-fit', ('docs', 'tests', 'web'))
    checkout_files(floor_tools, pins['floorTools'], folder / 'hx-unbound-floor', FLOOR_LEFT_OUT)
    add_runtime(folder / 'runtime', pinned_packages(pins))
    commit = subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], text=True).strip()
    (folder / 'installed.json').write_text(json.dumps({'version': version, 'commit': commit, **pins}, indent=1) + '\n',
                                           encoding='utf-8')
    build_launcher(stage / 'HX Edit Unbound.exe', version)
    return stage


def build_setup(stage, version):
    """The setup file, by Inno Setup (installer/hx-edit-unbound.iss)."""
    inno = CACHE / 'inno'
    if not (inno / 'tools' / 'ISCC.exe').is_file():
        with ZipFile(fetch(INNO_URL, INNO_SHA256)) as package:
            package.extractall(inno)
    subprocess.run([str(inno / 'tools' / 'ISCC.exe'), '/Q', f'/DVersion={version}',
                    f'/DNumbers={".".join(map(str, version_key(version)[:3]))}', f'/DStage={stage}',
                    f'/O{stage.parent}', str(REPO / 'installer' / 'hx-edit-unbound.iss')], check=True)
    return stage.parent / f'HX-Edit-Unbound-Setup-{version}.exe'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('version', help='such as 0.12.0, or 0.12.0-test.1 for a test version')
    parser.add_argument('--no-setup', action='store_true', help='the version folder only')
    parser.add_argument('--converter', help='the helix-lt-nam checkout (default: beside this one, else GitHub)')
    parser.add_argument('--floor-tools', help='the hx-unbound-floor checkout (default: beside this one, else GitHub)')
    args = parser.parse_args()
    if os.name != 'nt' or version_key(args.version) is None or args.version.startswith('v'):
        parser.error('Run on Windows and give a version such as 0.12.0.')
    made = package_windows(args.version, args.converter, args.floor_tools)
    if not args.no_setup:
        made = build_setup(made, args.version)
        print(f'{made.stat().st_size / 1e6:.0f} MB, SHA-256 {sha256(made.read_bytes()).hexdigest()}')
    print(made)
