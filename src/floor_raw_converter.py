"""The Floor's own-captures converter, run from the hx-unbound-floor checkout: a NAM A2 Full capture (.nam) -> raw values
v1 (48,428 bytes), the payload floor_capture_store uploads. The converter is not part of this editor: it is
helix-floor/floor/nam_full_raw.py of the hx-unbound-floor checkout that setup.ps1 places beside the editor, found the way
floor_send finds the Floor tools (HX_UNBOUND_FLOOR, the "floorTools" setting, else the folder beside this one), so the
layout and value map it derives are always the ones of the Floor tools the user has, never a frozen copy.

    to_raw_v1(path) -> (bytes, {"layout", "vmap", "crc32", "cid" (16 bytes), "name"})

runs that module in a child Python (`-I -B`, a scrubbed environment): the generator's modules have flat names (nam_floor,
ssim, nam_pedal...) that would collide with other code in the editor's process, and it needs numpy, which the editor's
Python carries (setup.ps1) but never imports itself. It is slow to start (a second or two): callers convert before they
open a USB link. Nothing is written into the checkout (-B).

Raises NamRawError (a ValueError) for a file that is not an A2 Full capture, ConverterMissing (a ConverterError) when the
checkout or its converter is not there, ConverterError for anything else (no Python, a crash, the time limit).

This file is also the child: `python -I -B floor_raw_converter.py FLOOR_FOLDER CAPTURE.nam OUT.raw`."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TIMEOUT = 25.0
SCRUBBED = ('NAM_', 'FN', 'HX_', 'SSIM_')           # the generator's own switches: a stray one in the user's environment
CONVERTER_PATH = ('helix-floor', 'floor', 'nam_full_raw.py')      # inside the hx-unbound-floor checkout
MISSING_MESSAGE = ('The capture converter is missing: keep the hx-unbound-floor checkout (with the NAM Full tools) beside '
                   'this editor, then try again')


class NamRawError(ValueError):
    """The file is not an A2 8-channel Full capture the Floor's store can play."""


class ConverterError(RuntimeError):
    """The converter could not run (no Python with numpy, a crash, the time limit)."""


class ConverterMissing(ConverterError):
    """The hx-unbound-floor checkout, or the converter in it, is not there."""


def converter_folder(settings=None, root=None):
    """The folder of nam_full_raw.py (the checkout's helix-floor/floor), or None. root: a checkout, instead of looking."""
    if root is None:
        try:
            import floor_send
            root = floor_send.tools_root(settings)
        except Exception:
            root = None
    if not root:
        return None
    folder = Path(root).joinpath(*CONVERTER_PATH[:-1])
    return folder if (folder / CONVERTER_PATH[-1]).is_file() else None


def child_env():
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(SCRUBBED)}
    env['PYTHONUTF8'] = '1'
    return env


def _python():
    exe = Path(sys.executable)
    if exe.name.lower() == 'pythonw.exe' and exe.with_name('python.exe').is_file():
        return str(exe.with_name('python.exe'))
    return str(exe)


def run_child(nam_path, *, folder=None, timeout=TIMEOUT, python=None):
    """(answer dict, raw bytes) of one child run. Raises NamRawError / ConverterMissing / ConverterError."""
    folder = Path(folder) if folder else converter_folder()
    if folder is None or not (folder / CONVERTER_PATH[-1]).is_file():
        raise ConverterMissing(MISSING_MESSAGE)
    with tempfile.TemporaryDirectory(prefix='nam-full-raw-') as scratch:
        out = Path(scratch, 'values.raw')
        command = [python or _python(), '-I', '-B', str(Path(__file__).resolve()), str(folder), str(nam_path), str(out)]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=child_env(),
                                  cwd=scratch, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            raise ConverterError(f'the converter did not finish in {timeout:g} s') from None
        except OSError as error:
            raise ConverterError(f'the converter could not start: {error}') from None
        try:
            answer = json.loads(done.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise ConverterError(f'the converter gave no answer (exit {done.returncode}): '
                                 f'{(done.stderr or done.stdout).strip()[-200:]}') from None
        if not answer.get('ok'):
            if answer.get('refused'):
                raise NamRawError(answer.get('error') or 'not an A2 Full capture')
            raise ConverterError(str(answer.get('error')))
        raw = out.read_bytes()
    if len(raw) != answer.get('size'):
        raise ConverterError('the converter wrote a different amount than it reported')
    return answer, raw


def to_raw_v1(nam_path, *, folder=None, timeout=TIMEOUT, python=None):
    answer, raw = run_child(nam_path, folder=folder, timeout=timeout, python=python)
    info = {'layout': answer['layout'], 'vmap': answer['vmap'], 'crc32': answer['crc32'],
            'cid': bytes.fromhex(answer['cid']), 'name': answer['name']}
    return raw, info


def _child(argv):
    """python -I -B floor_raw_converter.py FLOOR_FOLDER CAPTURE.nam OUT.raw: one JSON line on stdout, the raw bytes in OUT."""
    try:
        folder, capture, out = argv[:3]
        sys.path.insert(0, folder)                  # (-I: nothing else, not even this file's folder, is on the path)
        # The generator derives the table's structure (the layout and value-map ids) from an A2 Full model it is pointed at
        # (NAM_FULL_A2, read when it first needs it). Those ids do not depend on a capture's values, so the capture being
        # converted is that model: nothing else has to be on this PC.
        os.environ['NAM_FULL_A2'] = capture
        import nam_full_raw
        try:
            check = getattr(nam_full_raw, 'load_weights', None)
            if check is not None:
                check(capture)                      # (a file that is not an A2 Full is refused here, in the converter's words)
            raw, info = nam_full_raw.to_raw_v1(capture)
        except nam_full_raw.NamRawError as error:
            print(json.dumps({'ok': False, 'refused': True, 'error': str(error)}))
            return 2
        with open(out, 'wb') as written:
            written.write(raw)
        print(json.dumps({'ok': True, 'layout': info['layout'], 'vmap': info['vmap'], 'crc32': info['crc32'],
                          'cid': info['cid'].hex(), 'name': info['name'], 'size': len(raw)}))
        return 0
    except (Exception, SystemExit) as error:        # the parent reads this, whatever went wrong (the generator exits on a bad model)
        print(json.dumps({'ok': False, 'refused': False, 'error': f'{type(error).__name__}: {error}'}))
        return 3


if __name__ == '__main__':
    sys.exit(_child(sys.argv[1:]))
