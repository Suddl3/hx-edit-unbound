"""HX Edit Unbound as the Windows installer puts it on a PC (docs/INSTALLER.md); a git clone is not one.

    <install folder>\\                      %LOCALAPPDATA%\\Programs\\HX Edit Unbound
        HX Edit Unbound.exe                starts the version current.txt names (windows-launcher.cs)
        current.txt, previous.txt          a folder name under versions\\ each
        versions\\0.12.0\\
            installed.json                 {"version": "0.12.0", "commit": "..."}
            runtime\\                       its own Python, with the editor's packages
            editor\\                        laid out as the repository is: src\\, link-bridge\\, requirements-train.txt
            helix-lt-nam\\ helix-lt-nam-fit\\ hx-unbound-floor\\      beside it, where setup.ps1 puts them for a clone

A version is never changed once it is in place: an update is a new folder and a new current.txt, so one that stops
half-way leaves the version before it as it was. Captures and settings are in %LOCALAPPDATA%\\HX Edit NAM, not here.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

EDITOR = Path(__file__).resolve().parents[1]
VERSION = re.compile(r'(\d{1,4})\.(\d{1,4})\.(\d{1,4})(?:-test\.(\d{1,4}))?')
LAUNCHER = 'HX Edit Unbound.exe'


def trust_as_windows_does():
    """Windows checks the certificates of what this program downloads, as it does for a browser.

    Python by itself knows only the root certificates already stored on the PC, and a new Windows stores most of them
    when a program of its own first meets them: there GitHub and TONE3000 failed with CERTIFICATE_VERIFY_FAILED (seen in
    Windows Sandbox, 2026-12-28). False where the package is not there: a clone whose setup.ps1 ran before it was added."""
    try:
        import truststore
    except ImportError:
        return False
    truststore.inject_into_ssl()
    return True


def home():
    """%LOCALAPPDATA%\\HX Edit NAM (the editor's own per-user folder)."""
    return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM'


def version_key(text):
    """A version for comparing ("v0.12.0", "0.12.0-test.1" before "0.12.0"), or None for anything else."""
    found = VERSION.fullmatch(text[1:] if text.startswith('v') else text) if isinstance(text, str) else None
    if not found:
        return None
    major, minor, patch, test = found.groups()
    return int(major), int(minor), int(patch), test is None, int(test or 0)


def installed(editor=EDITOR):
    """{'version', 'folder', 'root'} when this editor runs from an install, or None (a clone, a test copy)."""
    folder = Path(editor).parent
    try:
        version = json.loads((folder / 'installed.json').read_text(encoding='utf-8')).get('version')
    except (OSError, ValueError, AttributeError):
        return None
    if version_key(version) is None or folder.parent.name != 'versions':
        return None
    root = folder.parent.parent
    return {'version': version, 'folder': folder, 'root': root} if (root / LAUNCHER).is_file() else None


# The windows' own programs, under src\\ of an install: what each one shows, and whether the editor starts without it
PARTS = (('NamLibrary.exe', 'the NAM library and the DSP meter', False),
         ('build/tone-browser-*/FocusView.exe', 'the Workbench and Focus Mode', True),
         ('build/tone-browser-*/ToneBrowser.exe', 'the TONE3000 window', True))


class PartRemoved(OSError):
    """One of the editor's own programs is gone, or was stopped as it was built: an antivirus, nearly always."""


def removed_words(parts, folder, install):
    """What to do about programs an antivirus took away (they are not signed: Bitdefender calls NamLibrary.exe
    IL:Trojan.MSILZilla, 2026-12-28). parts: [(file name, what it shows)]."""
    lines = '\n'.join(f'{name} (shows {what})' for name, what in parts)
    several = len(parts) > 1
    return (f'{"Parts" if several else "A part"} of HX Edit Unbound {"are" if several else "is"} missing:\n\n{lines}\n\n'
            f'Your antivirus has most likely removed {"them" if several else "it"}. In your antivirus, restore '
            f'{"the files" if several else "the file"} from quarantine and add this folder to its exceptions:\n\n{folder}\n\n'
            'Then start HX Edit Unbound again.'
            + (' If nothing is in quarantine, run the setup file again.' if install else ''))


def part_removed(exe, what, editor=EDITOR):
    here = installed(editor)
    return PartRemoved(removed_words([(Path(exe).name, what)], here['root'] if here else Path(exe).parent, here is not None))


def missing_parts(here):
    """(the words, whether the editor can start without them) for an install that lacks programs of its own, or None."""
    src = Path(here['folder']) / 'editor' / 'src'
    gone = [part for part in PARTS if not any(src.glob(part[0]))]
    if not gone:
        return None
    return (removed_words([(Path(name).name, what) for name, what, _ in gone], here['root'], True),
            all(optional for _, _, optional in gone))


def compile_part(command, exe, what, timeout, editor=EDITOR):
    """Compile one of the windows' own programs. An install carries them all and never compiles one, so there a missing
    program was removed. In a clone a mistake in the source is said as the compiler says it; no program without one
    means it was stopped or taken away."""
    if installed(editor):
        raise part_removed(exe, what, editor)
    result = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=timeout,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode and re.search(r'\(\d+,\d+\): error ', result.stdout):
        raise OSError(f'Could not build {Path(exe).name}.\n\n{result.stdout.strip()}')
    if result.returncode or not Path(exe).is_file():
        raise part_removed(exe, what, editor)


def named(root, which):
    """The version folder current.txt or previous.txt names, or None when it names none that is there."""
    try:
        name = (Path(root) / f'{which}.txt').read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeDecodeError):
        return None
    folder = Path(root) / 'versions' / name
    return folder if version_key(name) and (folder / 'installed.json').is_file() else None


def drop_old_versions(here):
    """Delete the versions that are neither the current one, the one before it, nor this one. Each is renamed first: a
    version something still runs from (its send window) cannot be, and is left for a later start. Returns the names."""
    root, dropped = Path(here['root']), []
    current, previous = named(root, 'current'), named(root, 'previous')
    if current is None:                          # (cannot tell what is in use: nothing is deleted)
        return dropped
    for folder in (root / 'versions').iterdir():
        name = folder.name
        if name.endswith('.old') and version_key(name[:-4]):
            shutil.rmtree(folder, ignore_errors=True)
            continue
        if version_key(name) is None or folder in (current, previous, Path(here['folder'])) or folder.is_symlink():
            continue
        old = folder.with_name(name + '.old')
        try:
            folder.rename(old)
        except OSError:
            continue
        shutil.rmtree(old, ignore_errors=True)
        dropped.append(name)
    return dropped
