"""What goes into the package, and what must never be in it. Pure rules: build_package.py does the copying."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

TOPS = ("src/", "standalone/parts/", "standalone/hxhost/", "standalone/app/")
EXTRA = ("requirements-train.txt",)                       # (parts/nam_tools.py reads it from there)
NOT_IN_APP = ("tests", "stub", ".gitignore", "package.json", "package-lock.json")

# Of src/ only these files go in, and of these folders the pictures and their lists: src/ is HX Edit Unbound's too, and a file
# that nothing here loads, or that standalone/parts/ has a module of its own for, stays out (tests/test_pack_sources.py follows what is loaded)
SOURCES = frozenset((
    "amp_rule.js", "amp_send.js", "amp_version_rule.py", "capture_facts.py", "capture_icons.py", "context_menu.js",
    "dsp_costs.py", "engine_badge.js", "floor_amps.py", "floor_capture.py", "floor_capture_store.py", "floor_firmware.py",
    "floor_inventory.py", "floor_lite_migration.py", "floor_lite_store.py", "floor_live.py", "floor_memory.py",
    "floor_metronome.py", "floor_packs.js", "floor_presets.py", "floor_raw_converter.py", "floor_send.py",
    "floor_send_window.pyw", "floor_settings.js", "floor_settings.py", "floor_settings_change.py", "floor_settings_keep.py",
    "floor_settings_list.json", "floor_store.py", "floor_store_contract.py", "floor_store_live.py", "floor_unbound.py",
    "floor_unbound_files.py", "focus_view.html", "focus_view.py", "gear_follow.py", "generic_pictures.js", "link_proxy.py",
    "lite_migration_ui.py", "metronome.js", "nam_ab_render.py", "nam_level_flow.py", "nam_level_measure.py",
    "pane_controls.js", "panel_keys.js", "real_names.csv", "said_words.js", "snapshot_amps.js", "workbench.html",
    "workbench.py", "workbench_layout.js"))
SOURCE_FOLDERS = ("focus_backgrounds", "helix_model_icons", "nam_capture_icons")
IN_SOURCE_FOLDERS = (".png", ".jpg", ".json")

PACKAGES = ("msgpack", "pyusb", "libusb-package", "importlib-resources", "numpy", "pillow", "sounddevice", "soundfile",
            "cffi", "pycparser", "typing-extensions")
PYTHON_FILES = ("python.exe", "pythonw.exe", "python3.dll", "LICENSE.txt")
PYTHON_TREES = ("DLLs", "Lib", "tcl")
NOT_IN_PYTHON = {"site-packages", "__pycache__", "test", "tests", "idlelib", "turtledemo"}


TOOLS = {"helix-lt-nam": "ConverterCommit", "hx-unbound-floor": "FloorToolsCommit"}      # (setup.ps1's own names)
NOT_IN_TOOLS = {"tests", "docs", "web", "floor-web", ".github"}      # (as hxhost/toolfetch.py: LEFT_OUT)

# Of the art pack setup.ps1 unzips: its ArtFolders
ART = ("helix-gear-art/full", "nam-gear-art/full", "focus-backgrounds/sources")


def tool_versions(setup: str) -> dict[str, str]:
    """{checkout: commit}: the converter and the Floor tools this editor is made for, from the text of setup.ps1."""
    found = {}
    for name, word in TOOLS.items():
        line = re.search(rf"^\${word}\s*=\s*'([0-9a-f]{{40}})'", setup, re.MULTILINE)
        if not line:
            raise ValueError(f"setup.ps1 names no commit in ${word}")
        found[name] = line[1]
    return found


def tool_addresses(setup: str) -> dict[str, str]:
    """{checkout: its public address}, from the text of setup.ps1."""
    found = {}
    for name, word in TOOLS.items():
        word = word.replace("Commit", "Repo")
        line = re.search(rf"^\${word}\s*=\s*'(https://[^']+?)(?:\.git)?'", setup, re.MULTILINE)
        if not line:
            raise ValueError(f"setup.ps1 names no address in ${word}")
        found[name] = line[1]
    return found


def wanted_tool(path: str) -> bool:
    """path: a file of one of the two checkouts."""
    return not NOT_IN_TOOLS & set(PurePosixPath(path).parts)


def wanted_source(path: str) -> bool:
    """path: a file git tracks, from the repository's root, with forward slashes."""
    if path in EXTRA:
        return True
    if not path.startswith(TOPS):
        return False
    if path.startswith("standalone/app/"):
        return path.split("/")[2] not in NOT_IN_APP
    if path.startswith("standalone/parts/"):
        return path.endswith(".py")
    if path.startswith("src/"):
        parts = PurePosixPath(path).parts
        return parts[1] in SOURCES if len(parts) == 2 else parts[1] in SOURCE_FOLDERS and path.endswith(IN_SOURCE_FOLDERS)
    return True


def wanted_python(relative: PurePosixPath) -> bool:
    """relative: a file of the Python installation, from its folder."""
    if len(relative.parts) == 1:
        name = relative.name
        return name in PYTHON_FILES or (name.startswith(("python3", "vcruntime")) and name.endswith(".dll"))
    return relative.parts[0] in PYTHON_TREES and not NOT_IN_PYTHON & set(relative.parts) and relative.suffix != ".pyc"


PORTAUDIO = {"win32": "libportaudio64bit.dll", "darwin": "libportaudio.dylib"}      # (Linux: the system's)


def wanted_package_file(relative: PurePosixPath, system: str = "win32") -> bool:
    """relative: a file of an installed package, from site-packages."""
    parts, name = relative.parts, relative.name
    if ".." in parts or "__pycache__" in parts or "tests" in parts or relative.suffix == ".pyc" or name == "direct_url.json":
        return False
    if "portaudio-binaries" in parts:                     # (only the one in use; the ASIO builds are not passed on)
        return name in (PORTAUDIO.get(system), "README.md")
    return True


def is_licence(relative: PurePosixPath) -> bool:
    return relative.name.upper().startswith(("LICEN", "COPYING", "NOTICE"))


def _digest(file: Path) -> bytes:
    return hashlib.sha256(file.read_bytes()).digest()


def copies_of(package: Path, others: Path) -> list[str]:
    """Files of the package that are byte for byte a file under others (HX Edit's folder)."""
    sizes: dict[int, list[Path]] = {}
    for file in others.rglob("*"):
        if file.is_file() and file.stat().st_size:
            sizes.setdefault(file.stat().st_size, []).append(file)
    found, digests = [], {}
    for file in package.rglob("*"):
        if file.is_file() and (same := sizes.get(file.stat().st_size)):
            mine = _digest(file)
            for other in same:
                if digests.setdefault(other, _digest(other)) == mine:
                    found.append(f"{file.relative_to(package).as_posix()} = {other.name}")
                    break
    return found


def naming(package: Path, words: Iterable[str]) -> list[str]:
    """Files of the package that hold one of the words, in either slash and in UTF-16 too; case does not count."""
    needles = {text.lower().encode(code) for word in words for text in (word, word.replace("\\", "/"), word.replace("/", "\\"))
               for code in ("utf-8", "utf-16-le")}
    return [file.relative_to(package).as_posix() for file in package.rglob("*")
            if file.is_file() and any(needle in file.read_bytes().lower() for needle in needles)]
