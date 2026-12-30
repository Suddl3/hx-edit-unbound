"""What each system has a place or a name of its own for. The system is an argument, so that each can be tested on any."""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Optional

WINDOWS = sys.platform == "win32"
WINE = Path("drive_c") / "Program Files (x86)" / "Line6" / "HX Edit"    # HX Edit for Windows, installed with Wine


def data_home(system: str = sys.platform, env: Mapping[str, str] = os.environ, home: Optional[Path] = None) -> Path:
    """The folder in which each program of the user has one for its data."""
    home = home or Path.home()
    if system == "win32":
        return Path(env.get("LOCALAPPDATA") or home)
    if system == "darwin":
        return home / "Library" / "Application Support"
    given = env.get("XDG_DATA_HOME") or ""                  # (one that is not absolute counts for nothing: its own rule)
    return Path(given) if given.startswith("/") else home / ".local" / "share"


def wine_hx_edit(env: Mapping[str, str] = os.environ, home: Optional[Path] = None) -> Path:
    """Where Wine has HX Edit, if it is installed there."""
    return Path(env.get("WINEPREFIX") or (home or Path.home()) / ".wine") / WINE


def venv_python(venv: Path, system: str = sys.platform) -> Path:
    """The Python of a venv."""
    return venv / "Scripts" / "python.exe" if system == "win32" else venv / "bin" / "python"


def open_file(path: str, system: str = sys.platform) -> None:
    """Opens a file or a web page with the user's own program for it."""
    if system == "win32":
        os.startfile(path)
        return
    subprocess.Popen(["open" if system == "darwin" else "xdg-open", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


CERTIFICATES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
                "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem")          # Debian and Arch; Fedora, old and new; openSUSE; a Mac


def certificates(system: str = sys.platform, env: MutableMapping[str, str] = os.environ, places: Sequence[str] = CERTIFICATES) -> None:
    """The bundled Python looks for the certificates of https where the PC that built it had them. Where this system has its own is named
    to it, unless the user did. Windows gives Python its own."""
    if system != "win32" and not (env.get("SSL_CERT_FILE") or env.get("SSL_CERT_DIR")):
        if found := next((place for place in places if os.path.isfile(place)), None):
            env["SSL_CERT_FILE"] = found
