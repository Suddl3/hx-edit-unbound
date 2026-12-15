"""What keeps a machine path or a third-party capture out of the tests. `hits(text)` names every banned spelling in one
file's text (`text_files` lists every text file under tests/, which test_no_local_paths.py scans); `guard_open` is the
run-time half: a .nam file is only ever read from the system temp folder (a test's own, made by the test), never from
anywhere else on the PC.

The words are written in pieces so that this file passes its own scan."""
import os
from pathlib import Path
import re
import tempfile

BS = chr(92)
# plain words, on the normalised text (lower case, every backslash run one slash)
WORDS = ('/us' + 'ers/', '/down' + 'loads/', 'path.' + 'home()', 'expand' + 'user', 'expand' + 'vars', 'user' + 'profile',
         'a2' + '.nam', 'downloaded' + '_captures', 'nam' + '_send/', 'floor' + 'investigation')
# patterns on the normalised text: a drive-letter users folder, a tilde path as a home-relative path, the home variables
PATTERNS = (re.compile(r'\b[a-z]:/us' + r'ers\b'),
            re.compile(r"""['"]""" + chr(126) + '/'),
            re.compile(r"""(environ\[|getenv\()\s*['"](home|homepath|homedrive|user""" + r"""profile)['"]"""))


def normal(text):
    """Lower case, an escaped (doubled) backslash as one, every backslash a slash: the spellings of one path become one."""
    return text.lower().replace(BS + BS, BS).replace(BS, '/')


def hits(text):
    text = normal(text)
    found = [word for word in WORDS if word in text]
    found += [pattern.pattern for pattern in PATTERNS if pattern.search(text)]
    return found


def inside_temp(path):
    try:
        root = Path(tempfile.gettempdir()).resolve()
        target = Path(os.path.abspath(os.fspath(path))).resolve()
    except (OSError, ValueError, TypeError):
        return False
    return target == root or root in target.parents


def text_files(root):
    """{path relative to root, with slashes: text} for every file under root that reads as UTF-8 (a binary file does
    not, and is left out), outside __pycache__."""
    found = {}
    for path in sorted(Path(root).rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts:
            continue
        try:
            found[path.relative_to(root).as_posix()] = path.read_bytes().decode('utf-8')
        except UnicodeDecodeError:
            continue
    return found


def guard_open(real):
    """open() that refuses a .nam file outside the system temp folder (before touching it)."""
    def checked(file, *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)):
            name = os.fsdecode(file)
            if name.lower().endswith('.nam') and not inside_temp(name):
                raise AssertionError(f'a test read a .nam file outside the temp folder: {name}')
        return real(file, *args, **kwargs)
    return checked
