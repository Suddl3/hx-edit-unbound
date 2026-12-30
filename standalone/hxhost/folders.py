"""HX Edit's folder and the Floor tools' folder: one choice each, also under the names the editor's own modules (src/) look for."""
from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from .toolfetch import CONVERTER, FLOOR

from . import platforms

EXE_3_82 = "f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66"      # HX Edit.exe's SHA-256
# The whole installer of it, "HX Edit v3.82 Installer.exe", as Windows says Yamaha Guitar Group signed it
INSTALLER_3_82 = "6ff1ce8f3c36578b74c67808ee14b0f3d5c84fc8f3e2a6ed227413ae0ef744ec"
INSTALLER_FILE = {"name": "HX Edit v3.82 Installer.exe", "size": 38_046_952}         # as Line 6 names it, and its bytes
HX_EDIT = r"C:\Program Files (x86)\Line6\HX Edit"
HX_EDIT_NAMES = ("HX_EDIT_DIR", "HX_EDIT_SOURCE_DIRECTORY")          # this program's, and HX Edit Unbound's and its setup's
TOOLS, TOOLS_NAME = "floorTools", "HX_UNBOUND_FLOOR"                # the choice in settings.json, and the name src/ reads before it
OTHER_VERSION = ("The HX Edit on this PC is not version 3.82, the one this editor knows. Another version can number the models differently, "
                 "and presets would be saved wrong. Install HX Edit 3.82 from Line 6; the editor goes on by itself.")


class OtherVersion(ValueError):
    """HX Edit is there, but not the one the model numbers and the order of the values are known for."""


def hx_edit_folder() -> Path:
    """Where HX Edit is, unless the start says it."""
    return Path(next((found for name in HX_EDIT_NAMES if (found := os.environ.get(name))), None) or (HX_EDIT if platforms.WINDOWS else platforms.wine_hx_edit()))


def top_of(folder: Path) -> Path:
    """HX Edit's own folder, where its res is named (catalog.resources_of takes that folder too)."""
    return folder.parent if folder.name.lower() == "res" else folder


def known_versions() -> dict[str, tuple[int, ...]]:
    """{SHA-256 of HX Edit.exe: its version} of those this editor can work with."""
    return {EXE_3_82: (3, 82)}


def known_installers() -> dict[str, tuple[int, ...]]:
    """{SHA-256 of a whole installer: its version}: what knowninstaller.py goes by where Windows cannot be asked who signed it."""
    return {INSTALLER_3_82: (3, 82)}


def installer_files() -> list[dict]:
    """[{name, size}] of the known installers: what the window looks for among the downloads. What a file is only its content says."""
    return [INSTALLER_FILE]


def version_of(folder: Path) -> tuple[int, ...]:
    """The version of the HX Edit installed there. OtherVersion, or an OSError where its program cannot be read."""
    found = known_versions().get(hashlib.sha256((top_of(folder) / "HX Edit.exe").read_bytes()).hexdigest())
    if found is None:
        raise OtherVersion(OTHER_VERSION)
    return found


def use_hx_edit(folder: Path) -> None:
    """The files of this HX Edit folder from now on, in src/ too."""
    os.environ[HX_EDIT_NAMES[1]] = str(top_of(folder).resolve())


def are_tools(folder: Path) -> bool:
    return (folder / "helix-floor" / "floor" / "auto" / "floor_look.py").is_file()     # (as floor_send.tools_root looks for them)


def are_current(folder: Path) -> bool:
    """Whether these tools are as new as this program's files need."""
    from .editor import module
    send = module("floor_send")
    return send.tools_contract(folder) >= send.TOOLS_CONTRACT


def own_tools() -> Path:
    """Where the program's own Floor tools are when the start names none."""
    from .editor import module
    return module("floor_send").ROOT.parent / "hx-unbound-floor"


class ToolsFolder:
    """Called with the settings at each change of them, and when tools were fetched or removed: the folders in use, for src/ too. Of the
    Floor tools it is the first that is as new as this program needs: the one chosen in Preferences, the one this program was started with,
    the one beside the program, the fetched one. The NAM converter: the one that is there without us, else the fetched one.
    fetched(name): toolfetch.Fetched.folder."""

    def __init__(self, fetched: Callable[[str], Optional[Path]] = lambda name: None) -> None:
        from .editor import module
        self._given, self._fetched = os.environ.get(TOOLS_NAME), fetched
        self._converter = module("floor_lite_store").CONVERTER

    def __call__(self, settings: dict) -> None:
        chosen: Any = settings.get(TOOLS)
        chosen, own = chosen if isinstance(chosen, str) and chosen else None, own_tools()
        there = [Path(each) for each in (chosen, self._given, own, self._fetched(FLOOR)) if each and are_tools(Path(each))]
        folder = next(filter(are_current, there), there[0] if there else self._given)
        if folder and (chosen or folder != own):
            os.environ[TOOLS_NAME] = str(folder)
        else:                                           # (floor_send.tools_root finds that one itself)
            os.environ.pop(TOOLS_NAME, None)
        self._use_converter()
        self._use_rate(folder)

    def _use_rate(self, folder: Any) -> None:
        """The time that is named before a send is that of the tools in use."""
        from .editor import module
        from .toolpipe import CHECK, CHECKED_RATE, READ_BACK_RATE
        module("floor_send").SEND_RATE = CHECKED_RATE if folder and (Path(folder) / CHECK).is_file() else READ_BACK_RATE

    def _use_converter(self) -> None:
        from .editor import module
        store = module("floor_lite_store")
        store.CONVERTER = self._converter
        if not store.converter_path().is_file() and (found := self._fetched(CONVERTER)):
            store.CONVERTER = found / "tools" / "nam2ir.py"


def guide_in(folder: Path) -> str:
    """HX Edit's own guide in its folder, or ''."""
    res = folder if folder.name.lower() == "res" else folder / "res"
    return str(next(iter(sorted(res.glob("*Pilot's Guide*.pdf"))), ""))
