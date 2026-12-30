"""HX Edit's installer as the player downloaded it: checked, and the needed files taken out of it. It is never run."""
from __future__ import annotations

import hashlib
import logging
import sys
from pathlib import Path

from . import folders
from .nsis import Nsis, NotReadable
from .savedhx import NotEnough, Version, check, needed

if sys.platform == "win32":
    from .signature import YAMAHA, NotSigned, held, signer_of
else:
    from .knowninstaller import YAMAHA, NotSigned, held, signer_of

log = logging.getLogger(__name__)

TOP = "HX Edit/"                                        # its folder in the installer
MOST = 1 << 30                                          # bytes of a file that is read at all
UNSIGNED = ("This file is not signed by Line 6 (Yamaha Guitar Group), so nothing was taken from it. Download the installer from Line 6's own page."
            if sys.platform == "win32" else
            "This is not the installer this editor knows, that of HX Edit 3.82 for Windows, so nothing was taken from it. Download it from Line 6's own page. "
            "(Who signed another one can be checked on Windows only.)")
DAMAGED = "This file is damaged or was changed after Line 6 signed it. Download it again."
OTHER_PROGRAM = "This file is not the installer of HX Edit for Windows. Choose the one called HX Edit on Line 6's page."
OTHER_VERSION = "This is the installer of another version of HX Edit. Download version 3.82, the one this editor knows."
UNREADABLE = "HX Edit's files could not be read from this installer. Download it again, or install HX Edit 3.82: the editor then finds it by itself."


class WrongFile(ValueError):
    """Why nothing is taken from the file, in words for the player."""


def read_installer(path: Path) -> tuple[Version, list[tuple[str, bytes]]]:
    """HX Edit's version and its needed files, each as (name in HX Edit's folder, bytes). WrongFile, or an OSError where the file
    cannot be opened."""
    with held(path) as file:
        try:
            signer = signer_of(file, path)
        except NotSigned as error:
            log.warning("the installer: %s", error)
            raise WrongFile(DAMAGED if error.damaged else UNSIGNED) from error
        if signer != YAMAHA:
            log.warning("the installer is signed by %s", signer)
            raise WrongFile(UNSIGNED)
        data = file.read(MOST)
    try:
        inside = Nsis(data)
        program = inside.read(TOP + "HX Edit.exe")
    except NotReadable as error:
        log.warning("the installer: %s", error)
        raise WrongFile(OTHER_PROGRAM) from error
    version = folders.known_versions().get(hashlib.sha256(program).hexdigest())
    if version is None:
        raise WrongFile(OTHER_VERSION)
    names = [name.removeprefix(TOP) for name in inside.names if name.startswith(TOP)]
    try:
        files = [(name, inside.read(TOP + name)) for name in sorted(filter(needed, names))]
        check(name for name, _data in files)
    except (NotReadable, NotEnough) as error:
        log.warning("the installer: %s", error)
        raise WrongFile(UNREADABLE) from error
    return version, files
