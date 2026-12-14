"""Build the link bridge's proxy WinUSB.dll (32-bit, like HX Edit) and its offline test pieces, with MSVC's x86 tools.

    python src/link_bridge/build.py [--out DIR] [--tests]

WinUSB.dll is built with /Brepro and without debug information, so the same source and the same MSVC version give the
same bytes. Its SHA-256 is printed and written to DIR/WinUSB.dll.sha256 with the compiler version. --tests also builds the stub WinUSB
(stub_winusb.dll) and the harness (bridge_harness.exe) that tests/test_link_bridge.py uses. docs/LINK_SHARING.md
explains the bridge."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
COMMON = ['/nologo', '/W4', '/O1', '/GS', '/MT', '/Brepro', '/D_CRT_SECURE_NO_WARNINGS', '/DUNICODE', '/D_UNICODE']
LINK = ['/link', '/Brepro', '/DEBUG:NONE', '/NXCOMPAT', '/DYNAMICBASE', '/SAFESEH', '/INCREMENTAL:NO']


class BuildToolsMissing(RuntimeError):
    pass


def vcvars():
    """vcvarsall.bat of the newest Visual Studio with the C++ x86/x64 tools."""
    program_files = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
    vswhere = Path(program_files) / 'Microsoft Visual Studio' / 'Installer' / 'vswhere.exe'
    if os.name != 'nt' or not vswhere.is_file():
        raise BuildToolsMissing('Visual Studio (vswhere.exe) not found')
    found = subprocess.run([str(vswhere), '-latest', '-products', '*', '-requires',
                            'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
                           capture_output=True, text=True).stdout.strip()
    bat = Path(found) / 'VC' / 'Auxiliary' / 'Build' / 'vcvarsall.bat' if found else None
    if not bat or not bat.is_file():
        raise BuildToolsMissing('the MSVC C++ x86/x64 build tools are not installed')
    return bat


def _cl(bat, out, args, check=True):
    """One cl run for x86 in `out` (its objects go there too)."""
    with tempfile.NamedTemporaryFile('w', suffix='.cmd', delete=False) as script:
        script.write('@echo off\r\ncall "%s" x86 >nul || exit /b 1\r\ncl %s\r\n' % (bat, subprocess.list2cmdline(args)))
    try:
        done = subprocess.run(['cmd', '/d', '/c', script.name], cwd=out, capture_output=True, text=True)
    finally:
        os.unlink(script.name)
    if check and done.returncode:
        raise RuntimeError('cl failed:\n' + done.stdout + done.stderr)
    return done.stdout + done.stderr


def compiler(bat, out):
    """cl's version banner, e.g. 'Microsoft (R) C/C++ Optimizing Compiler Version 19.32.31332 for x86'."""
    banner = _cl(bat, out, [], check=False)
    return next((line.strip() for line in banner.splitlines() if 'Version' in line), 'unknown compiler')


def build(out, tests=False):
    """Build into `out`; returns {name: path} (WinUSB.dll, and with tests stub_winusb.dll and bridge_harness.exe)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bat = vcvars()
    made = {}
    _cl(bat, out, [*COMMON, '/LD', str(HERE / 'winusb_proxy.c'), '/Fe:WinUSB.dll', *LINK,
                   '/DEF:' + str(HERE / 'winusb_proxy.def')])
    made['WinUSB.dll'] = out / 'WinUSB.dll'
    digest = hashlib.sha256(made['WinUSB.dll'].read_bytes()).hexdigest()
    (out / 'WinUSB.dll.sha256').write_text('%s  WinUSB.dll\n# %s\n' % (digest, compiler(bat, out)))
    if tests:
        _cl(bat, out, [*COMMON, '/LD', str(HERE / 'test' / 'stub_winusb.c'), '/Fe:stub_winusb.dll', *LINK,
                       '/DEF:' + str(HERE / 'test' / 'stub_winusb.def')])
        _cl(bat, out, [*COMMON, str(HERE / 'test' / 'harness.c'), '/Fe:bridge_harness.exe', *LINK])
        made['stub_winusb.dll'] = out / 'stub_winusb.dll'
        made['bridge_harness.exe'] = out / 'bridge_harness.exe'
    for leftover in out.glob('*.obj'):
        leftover.unlink()
    return made


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', default=str(HERE / 'out'))
    parser.add_argument('--tests', action='store_true')
    args = parser.parse_args(argv)
    try:
        made = build(args.out, args.tests)
    except BuildToolsMissing as error:
        sys.exit('error: %s' % error)
    for name, path in made.items():
        print('%s  %s' % (hashlib.sha256(path.read_bytes()).hexdigest(), path))


if __name__ == '__main__':
    main()
