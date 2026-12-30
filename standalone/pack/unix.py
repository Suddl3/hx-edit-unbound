"""The program folder on Linux (x64) and the app on a Mac (Apple Silicon): what differs from the Windows package. build_package.py calls it.

    Linux   HX Unbound/hx-unbound            starts it (pack/linux)
            HX Unbound/hx-unbound-window     Electron
            HX Unbound/resources/...         as on Windows, with python/bin and python/lib
    Mac     HX Unbound.app/Contents/MacOS/HX Unbound, Contents/Resources/...

The Python the build runs with must be one that works from any folder (python-build-standalone): it is copied."""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import icon

LINUX_FILES = Path(__file__).resolve().parent / "linux"
STARTS = ("hx-unbound", "allow-floor.sh")
LEFT_OUT = ("default_app.asar", "LICENSE", "LICENSES.chromium.html", "version")
NOT_IN_PYTHON = {"site-packages", "__pycache__", "test", "tests", "idlelib", "turtledemo", "pkgconfig"}
IDENTIFIER = "org.hx-unbound.standalone"
ARCHIVE = {"linux": "linux-x64.tar.gz", "darwin": "macos-arm64.zip"}
VERSION = f"python{sys.version_info.major}.{sys.version_info.minor}"


def app_folder(out: Path, name: str, system: str) -> Path:
    return out / (f"{name}.app" if system == "darwin" else name)


def resources_of(root: Path, system: str) -> Path:
    return root / "Contents" / "Resources" if system == "darwin" else root / "resources"


def licences_of(root: Path, system: str) -> Path:
    return resources_of(root, system) / "licenses" if system == "darwin" else root / "licenses"


def site_packages(python: Path) -> Path:
    return python / "lib" / VERSION / "site-packages"


def copy_window(dist: Path, root: Path, name: str, version: str, system: str) -> Path:
    """Electron under our name, with our icon and with English alone. Its licences' folder."""
    if system == "darwin":
        _copy_mac(dist, root, name, version)
    else:
        _copy_linux(dist, root)
    licences = licences_of(root, system)
    for file in ("LICENSE", "LICENSES.chromium.html"):
        (licences / "electron").mkdir(parents=True, exist_ok=True)
        shutil.copy2(dist / file, licences / "electron" / file)
    return licences


def _copy_linux(dist: Path, root: Path) -> None:
    shutil.copytree(dist, root, symlinks=True, ignore=shutil.ignore_patterns(*LEFT_OUT))
    (root / "electron").rename(root / "hx-unbound-window")
    for locale in (root / "locales").glob("*.pak"):
        if locale.name != "en-US.pak":
            locale.unlink()
    for file in LINUX_FILES.iterdir():
        text = file.read_bytes().replace(b"\r\n", b"\n")    # (a shell takes no other line end)
        (root / file.name).write_bytes(text)
        (root / file.name).chmod(0o755 if file.name in STARTS else 0o644)
    (root / "hx-unbound.png").write_bytes(icon.png(256))


def _copy_mac(dist: Path, root: Path, name: str, version: str) -> None:
    shutil.copytree(dist / "Electron.app", root, symlinks=True)
    contents, resources = root / "Contents", root / "Contents" / "Resources"
    (contents / "MacOS" / "Electron").rename(contents / "MacOS" / name)
    for left in (resources / "default_app.asar", resources / "electron.icns"):
        left.unlink(missing_ok=True)
    for locale in resources.glob("*.lproj"):
        if locale.name != "en.lproj":
            shutil.rmtree(locale)
    (resources / "hx-unbound.icns").write_bytes(icon.icns())
    file = contents / "Info.plist"
    about = plistlib.loads(file.read_bytes())
    about.pop("ElectronAsarIntegrity", None)                # (of the asar that is not here)
    about.update(CFBundleExecutable=name, CFBundleName=name, CFBundleDisplayName=name, CFBundleIdentifier=IDENTIFIER,
                 CFBundleIconFile="hx-unbound.icns", CFBundleShortVersionString=version, CFBundleVersion=version)
    file.write_bytes(plistlib.dumps(about))


def wanted_python(relative: PurePosixPath) -> bool:
    """relative: a file of the Python installation, from its folder."""
    top, *rest = relative.parts
    if top == "bin":
        return relative.name in ("python", "python3", VERSION)
    if top != "lib" or not rest or relative.suffix in (".pyc", ".a") or NOT_IN_PYTHON & set(rest):
        return False
    if relative.name.startswith(("_dbm.", "_xxtestfuzz.")):         # (_dbm has Berkeley DB in it, under a licence of its own; nothing here uses either)
        return False
    if len(rest) == 1:
        return not (relative.name.startswith("libpython") and ".so" in relative.name)       # (the program has it in itself)
    return not rest[1].startswith("config-")


def copy_python(base: Path, python: Path) -> None:
    if not (base / "bin" / VERSION).is_file() or base in (Path("/usr"), Path("/usr/local")):
        raise SystemExit(f"{base} is not a Python that can be copied: run the build with one of python-build-standalone")
    for file in sorted(base.rglob("*")):
        relative = PurePosixPath(file.relative_to(base).as_posix())
        if not wanted_python(relative) or not (file.is_file() or file.is_symlink()):
            continue
        to = python / relative
        to.parent.mkdir(parents=True, exist_ok=True)
        if file.is_symlink():
            os.symlink(os.readlink(file), to)
        else:
            shutil.copy2(file, to)


def pack(root: Path, to: Path, system: str, mark: Callable[[], None] = lambda: None) -> None:
    """mark: writes the last file, when no other one changes any more. Signing changes the programs of an app, so it comes after that, and the
    app itself is signed once more round it."""
    if system == "darwin":
        if sys.platform != "darwin":
            raise SystemExit("an app for a Mac is signed and packed on a Mac")
        subprocess.run(["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(root)], check=True)         # (by nobody: "-")
        mark()
        for command in (["/usr/bin/codesign", "--force", "--sign", "-", str(root)],
                        ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(root)],
                        ["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(root), str(to)]):
            subprocess.run(command, check=True)
        return

    mark()

    def plain(entry: tarfile.TarInfo) -> tarfile.TarInfo:
        """Nothing of who built it, and rights that any user can do with."""
        entry.uid = entry.gid = 0
        entry.uname = entry.gname = ""
        if not entry.issym():
            entry.mode = 0o755 if entry.isdir() or entry.mode & 0o100 else 0o644
        return entry
    with tarfile.open(to, "w:gz", compresslevel=6) as packed:
        packed.add(root, root.name, filter=plain)


def names_of_this_pc() -> list[str]:
    """Beside the home folder and the repository: where the Python that is copied was."""
    return [str(Path(at)) for at in {sys.prefix, sys.base_prefix}]
