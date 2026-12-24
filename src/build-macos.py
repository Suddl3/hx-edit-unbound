"""Build HX Edit Unbound for Apple Silicon and package it for release."""

import argparse
import ast
from pathlib import Path
import lzma
import platform
import plistlib
import re
import shutil
import subprocess
import tempfile
from urllib.request import urlopen

import nam_tools
from prepare_editor_macos import digest, run


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / 'build'
GADGET_HASH = '2b01bde3363912641641933eda2aadaa9f1f7e3d7cc5db8260ce4d6990365e84'
GADGET_URL = ('https://github.com/frida/frida/releases/download/17.5.2/'
              'frida-gadget-17.5.2-macos-universal.dylib.xz')
PYTHON_VERSION = '3.13.7'
FIRMWARE_URL = 'https://github.com/andreidevs/helix-lt-nam.git'
FIRMWARE_REV = 'c94834768546393420692794fdbb27c9cc31d718'
FIRMWARE_FILES = (
    'LICENSE', 'tools/nam2ir.py', 'tools/hx_ctl.py', 'tools/hx_dfu_reboot.py',
    'tools/sharc/nam_lite.py', 'tools/sharc/nam_pack.py', 'tools/sharc/sasm.py',
    'tools/sharc/ssim.py', 'tools/sharc/recips_table.json',
)
# The launcher's entry points; every local module they import (at any depth) is bundled with them, so a module the
# shared code starts importing never leaves the app failing with "No module named ...".
ENTRY_MODULES = ('start-hx-edit-nam-macos.py', 'prepare_editor_macos.py', 'tone_browser_macos.py',
                 'nam_inventory_macos.py', 'workbench_macos.py', 'classic_meter_macos.py',
                 # (slice 4-5a: Level's measurer, a child process nam_level.Meter starts; it imports the shared one)
                 'nam_level_measure_macos.py',
                 # (slice 4-3: Hear's renderer, run by path in the training Python, never imported: Floor run s57)
                 'nam_ab_render.py',
                 # (after Floor run s84: the send window's Mac start, run by path, centred on HX Edit's window)
                 'floor_send_window_macos.py')
# (the launcher's VIEW_SCRIPTS, and what they read beside them)
# The app's Info.plist, beside its executable, icon and version. NSMicrophoneUsageDescription (slice 4-5a): Level
# presets records the Floor's USB input (nam_level_measure_macos.py, a child of the app); without it macOS refuses the
# recording instead of asking.
INFO = {'CFBundleName': 'HX Edit Unbound', 'CFBundlePackageType': 'APPL', 'CFBundleVersion': '1',
        'LSMinimumSystemVersion': '11.0', 'LSUIElement': True,
        'NSMicrophoneUsageDescription': 'Level presets records the Floor’s sound over USB to measure how loud each '
                                        'preset is.'}
DATA_FILES = ('real_names.csv', 'native_mac.js', 'target_binding.js', 'target_binding_macos.js', 'nam_view.js',
              'nam_import.js', 'tone_card.html', 'level_view.js', 'tone_macos.js',
              'library_slot_state.js', 'automatic_slot_discovery.js', 'native_export_observer.js',
              'library_card.html', 'floor_packs.js',
              # (the amp list and the amp per snapshot: the Workbench's and Focus Mode's page scripts)
              'amp_send.js', 'snapshot_amps.js', 'amp_rule.js',
              # (the Workbench's Floor settings page: workbench.html calls FloorSettings as it loads; without it the
              # page's script stops there and the Workbench stays on "Waiting for HX Edit")
              'floor_settings.js',
              # (slice 8-2: its list, and the link through HX Edit for changing a setting: Windows' two scripts for their
              # pure parts, then the Mac's sender)
              'floor_settings_list.json', 'floor_store_live.js', 'floor_settings_live.js', 'floor_link_macos.js',
              # (the library card's scripts beside it, nam_library: main's tests/test_macos_library_files.py)
              'engine_badge.js', 'generic_pictures.js',
              # (slice 4-8b2: Send to Floor's window, started by path from floor_send.start_window, never imported)
              'floor_send_window.pyw',
              # the Workbench and Focus Mode (slice 3-5): their script, the pane bridge, the pages and their scripts, and
              # the model renders' index (the 3D renders themselves stay out: 35 MB; HX Edit's own icons are used)
              'focus_view.js', 'pane_macos.js', 'workbench.html', 'focus_view.html', 'pane_controls.js',
              'workbench_layout.js', 'helix_model_icons/icons.json',
              # TONE3000 over the Workbench (slice 3-6): TonePreview sends its side page (tone_side.html) to the pane
              'tone_side.html',
              # the DSP meter (slice 3-7a): Windows' views, then the Mac's reading
              'dsp_meter.js', 'dsp_meter_macos.js',
              # the Workbench's setlists (slice 3-7b): Windows' pure reading, then the Mac's
              'setlists.js', 'setlists_macos.js',
              # the signal-chain pictures (slice 4-15a): the Mac's script
              'chain_macos.js')
# From the repository's root, into Resources beside nam_tools.py (slice 4-3: the training tools' pins for the Mac)
ROOT_FILES = ('requirements-train-macos.txt',)
# (slice 4-8a: libusb_macos, the Floor tools' libusb_package of the Mac's own, floor_tools_macos.SHIM)
# (slice 4-15a: the model renders at the chain's size and bypassed, which prepare_editor_macos copies into a copy made
# at launch, nam_catalog.patch_chain_art; the capture ones are in nam_capture_icons)
# (slice 4-15b, after Floor run s81: the large ones too, with and without the glow; a copy made at launch had only the
# capture ones, so a model block asked for a picture it lacked)
DATA_FOLDERS = ('nam_capture_icons', 'nam_category_icons', 'focus_backgrounds', 'libusb_macos',
                'helix_model_icons/chain', 'helix_model_icons/chain_off', 'helix_model_icons/chain_large',
                'helix_model_icons/chain_large_off', 'helix_model_icons/chain_large_plain')
# The Floor tools (slice 4-8a): the hx-unbound-floor checkout beside the repository, as setup.sh and setup.ps1 put it,
# recorded in the app for floor_tools_macos (floor_send.tools_root's own default is beside src, not the app)
FLOOR_TOOLS = ROOT.parents[1] / 'hx-unbound-floor'


def local_imports(entries, root=ROOT):
    """The .py files of `root` that `entries` import, directly or through each other, entries included."""
    local = {path.stem for path in root.glob('*.py')}
    found, pending = set(), [Path(name).stem for name in entries]
    while pending:
        name = pending.pop()
        if name in found:
            continue
        found.add(name)
        for node in ast.walk(ast.parse((root / f'{name}.py').read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                modules = [node.module]
            else:
                continue
            pending += [module.split('.')[0] for module in modules if module.split('.')[0] in local]
    return sorted(f'{name}.py' for name in found)


def add_runtime(resources):
    cache = BUILD / 'python-install'
    # --no-bin: only into the build folder (uv's default also links a python3.13 into ~/.local/bin: MAC-PLAN.md,
    # phase 5, the fresh-clone run)
    run('uv', 'python', 'install', PYTHON_VERSION, '--install-dir', cache, '--no-bin')
    source = cache / f'cpython-{PYTHON_VERSION}-macos-aarch64-none'
    destination = resources / 'runtime'
    (destination / 'bin').mkdir(parents=True)
    shutil.copy2(source / 'bin' / 'python3.13', destination / 'bin')
    shutil.copytree(source / 'lib', destination / 'lib', symlinks=True)
    python = destination / 'bin' / 'python3.13'
    run(python, '-m', 'pip', 'install', '--disable-pip-version-check', '--only-binary=:all:', '--retries', '0',
        '--no-compile', '--no-deps', '--break-system-packages', 'frida==17.5.2', 'msgpack==1.2.4', 'pyusb==1.3.1',
        # (slice 4-8a: the Floor tools' floor_mirror imports numpy, and floor_look.py status reaches it)
        'numpy==2.5.5',
        # (slice 4-8b2, Floor run s62: floor_look.py send and look make the pictures with Pillow; setup.ps1's pin)
        'pillow==13.0.0')
    return python


def add_gadget(destination, work):
    archive = BUILD / 'frida-gadget.dylib.xz'
    if not archive.is_file():
        partial = work / archive.name
        with urlopen(GADGET_URL, timeout=60) as response, partial.open('wb') as handle:
            shutil.copyfileobj(response, handle)
        if digest(partial) != GADGET_HASH:
            raise ValueError('Frida Gadget archive checksum mismatch.')
        partial.replace(archive)
    if digest(archive) != GADGET_HASH:
        raise ValueError(f'Frida Gadget archive checksum mismatch. Remove {archive} and build again.')
    universal = work / 'gadget-universal.dylib'
    with lzma.open(archive) as source, universal.open('wb') as target:
        shutil.copyfileobj(source, target)
    run('/usr/bin/lipo', universal, '-thin', 'arm64', '-output', destination)
    run('/usr/bin/codesign', '--force', '--sign', '-', destination)


def add_converter(destination, checkout):
    if checkout is None:
        checkout = BUILD / 'helix-lt-nam'
        if not (checkout / '.git').exists():
            run('git', 'init', '--quiet', checkout)
        available = subprocess.run(['git', '-C', checkout, 'cat-file', '-e', f'{FIRMWARE_REV}^{{commit}}'],
                                   stderr=subprocess.DEVNULL).returncode == 0
        if not available:
            run('git', '-C', checkout, 'fetch', '--quiet', '--depth=1', FIRMWARE_URL, FIRMWARE_REV)
    for name in FIRMWARE_FILES:
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.check_output(['git', '-C', checkout, 'show', f'{FIRMWARE_REV}:{name}']))
    (destination / 'UPSTREAM.txt').write_text(
        f'https://github.com/andreidevs/helix-lt-nam/tree/{FIRMWARE_REV}\n', encoding='ascii')


def add_fit_tools(destination, checkout, commit=nam_tools.FIT_COMMIT):
    """helix-lt-nam's tools/ at the training tools' pin (nam_tools.FIT_COMMIT), as helix-lt-nam-fit beside the
    converter: the tree nam_tools.ToolsJob would clone there on Windows (slice 4-3). Shipped in the app, so nothing is
    ever written into it. checkout: a helix-lt-nam git checkout that has the commit; None: the build's own, fetched."""
    if checkout is None:
        checkout = BUILD / 'helix-lt-nam'
        if not (checkout / '.git').exists():
            run('git', 'init', '--quiet', checkout)
    available = subprocess.run(['git', '-C', checkout, 'cat-file', '-e', f'{commit}^{{commit}}'],
                               stderr=subprocess.DEVNULL).returncode == 0
    if not available:
        if checkout != BUILD / 'helix-lt-nam':
            raise ValueError(f'{checkout} does not have helix-lt-nam {commit} (the training tools\' pin).')
        run('git', '-C', checkout, 'fetch', '--quiet', '--depth=1', nam_tools.FIT_REPO, commit)
    destination.mkdir(parents=True, exist_ok=True)
    tree = subprocess.check_output(['git', '-C', checkout, 'archive', '--format=tar', commit, 'tools'])
    subprocess.run(['tar', '-x', '-C', destination], input=tree, check=True)
    (destination / 'UPSTREAM.txt').write_text(f'https://github.com/andreidevs/helix-lt-nam/tree/{commit}\n',
                                              encoding='ascii')


def package(source, checkout, release_version):
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='macos-', dir=BUILD) as folder:
        work = Path(folder)
        app = work / 'HX Edit NAM.app'
        resources = app / 'Contents' / 'Resources'
        resources.mkdir(parents=True)
        python = add_runtime(resources)
        if source:
            run(python, '-B', '-c',
                'import sys; from pathlib import Path; from prepare_editor_macos import prepare_editor; '
                'prepare_editor(*map(Path, sys.argv[1:]))',
                source, resources / 'HX Edit.app', work, cwd=ROOT)
        add_gadget(resources / 'gadget.dylib', work)
        add_converter(resources / 'helix-lt-nam', checkout)
        add_fit_tools(resources / 'helix-lt-nam-fit', checkout)
        for name in ROOT_FILES:
            shutil.copyfile(ROOT.parent / name, resources / name)
        for name in (*local_imports(ENTRY_MODULES), *DATA_FILES):
            (resources / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, resources / name)
        for name in DATA_FOLDERS:
            shutil.copytree(ROOT / name, resources / name, ignore=shutil.ignore_patterns('__pycache__'))
        (resources / 'floor-tools.txt').write_text(f'{FLOOR_TOOLS}\n', encoding='utf-8')
        browser = resources / 'pane-host-macos.dylib'
        run('/usr/bin/clang', '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc',
            '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore', '-dynamiclib',
            ROOT / 'pane_host_macos.m', ROOT / 'window_host_macos.m', '-o', browser)
        run('/usr/bin/codesign', '--force', '--sign', '-', browser)
        plist = {}
        if source:
            icon = resources / 'HX Edit.app' / 'Contents' / 'Resources' / 'AppIcon.icns'
            shutil.copyfile(icon, resources / icon.name)
            plist['CFBundleIconFile'] = icon.name
        executable = app / 'Contents' / 'MacOS' / 'HX Edit NAM'
        executable.parent.mkdir()
        run('/usr/bin/clang', '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc',
            '-framework', 'Cocoa', ROOT / 'macos-launcher.m', '-o', executable)
        (app / 'Contents' / 'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleExecutable': executable.name, 'CFBundleIdentifier': 'com.andreidevs.hxeditnam',
            **plist, **INFO,
            'CFBundleShortVersionString': release_version[1:] if release_version else '3.82',
        }))
        run('/usr/bin/codesign', '--force', '--sign', '-', app)
        run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)
        if release_version:
            archive = work / f'HX-Edit-NAM-{release_version}-macOS-arm64.zip'
            run('/usr/bin/ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', app, archive)
            run('/usr/bin/unzip', '-tq', archive)
            return archive.replace(BUILD / archive.name)

        output = BUILD / app.name
        previous = work / 'previous.app'
        if output.exists():
            output.rename(previous)
        try:
            app.rename(output)
        except OSError:
            if previous.exists():
                previous.rename(output)
            raise
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', nargs='?', type=Path, help='Local HX Edit 3.82 app, PKG or DMG')
    parser.add_argument('--release-version', help='Package the launcher without HX Edit for a release, such as v0.2.0')
    parser.add_argument('--firmware-checkout', type=Path, help='Use a local helix-lt-nam git checkout')
    args = parser.parse_args()
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        parser.error('Run on an Apple Silicon Mac using native Python.')
    if not shutil.which('uv'):
        parser.error('Install uv to bundle the Python runtime.')
    if bool(args.source) == bool(args.release_version):
        parser.error('Specify either a local HX Edit source or --release-version.')
    if args.release_version and not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', args.release_version):
        parser.error('Specify a release version such as v0.2.0.')
    source = args.source.expanduser().resolve(strict=True) if args.source else None
    print(package(source, args.firmware_checkout, args.release_version))
