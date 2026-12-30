"""HX Edit's installer where Windows is not there to say who signed it: only a file that is known, byte for byte, is taken.

Its names are signature.py's, for installer.py. The digest covers all of the file, and what is read later are the very bytes it was made of."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

from . import folders

YAMAHA = "Yamaha Guitar Group, Inc."
MOST = 1 << 30                                          # bytes of a file that is read at all


class NotSigned(ValueError):
    """This file is none of the known ones. damaged: never known here, only Windows can tell."""

    def __init__(self, text: str, damaged: bool = False):
        super().__init__(text)
        self.damaged = damaged


def held(path: Path) -> io.BytesIO:
    """The file's bytes: what changes in it afterwards changes nothing here."""
    with path.open("rb") as file:
        return io.BytesIO(file.read(MOST + 1))


def signer_of(file: io.BytesIO, path: Path) -> str:
    """The organisation whose installer this is (held). NotSigned where it is not one of folders.known_installers()."""
    digest = hashlib.sha256(file.getbuffer()).hexdigest()
    if digest not in folders.known_installers():
        raise NotSigned(f"not a known installer: SHA-256 {digest}")
    return YAMAHA
