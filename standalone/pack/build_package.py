"""Makes the program folder "HX Unbound" and its portable zip; on Linux a .tar.gz, on a Mac an app (unix.py). No network, nothing
installed.

    python build_package.py --out FOLDER [--electron DIST] [--hx-edit FOLDER] [--art FOLDER]
                            [--with-tools [--tools FOLDER] [--floor-tools COMMIT]]

Run it with a Python that has the host's packages (contents.PACKAGES): that Python's installation and those packages go
into the folder. --electron: node_modules/electron/dist (default: app/'s). --hx-edit: the folder is compared with it, and
the build fails if one of HX Edit's files is in the package (default: HX_EDIT_DIR or the usual place, if it is there).
The program downloads helix-lt-nam and hx-unbound-floor when the player agrees (hxhost/toolfetch.py), so they are not packed.
--with-tools: they are, for tests without a network. --tools: a folder with checkouts of both (default: the one beside this
repository). Of each, the commit that setup.ps1 names goes in, whatever is checked out. --floor-tools: another commit of hx-unbound-floor than that one.
--art: the art folder setup.ps1 fills (large pictures for Focus Mode, Input's and Output's too); without it the small ones are shown.
"""
from __future__ import annotations

import argparse
import compileall
import io
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Mapping
from importlib import metadata
from pathlib import Path, PurePosixPath

import contents
import icon
import mark
import notices
import notices_unix
import unix

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
NAME = "HX Unbound"
HX_EDIT = r"C:\Program Files (x86)\Line6\HX Edit"


def version() -> str:
    """The one place: app/package.json."""
    return json.loads((HERE.parent / "app" / "package.json").read_text(encoding="utf-8"))["version"]


def copy(file: Path, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, to)


def copy_window(dist: Path, root: Path) -> None:
    """Electron, renamed and with our icon, with English alone and its licences aside."""
    shutil.copytree(dist, root, ignore=shutil.ignore_patterns("default_app.asar", "LICENSE", "LICENSES.chromium.html", "version"))
    (root / "electron.exe").rename(root / f"{NAME}.exe")
    icon.put_into(root / f"{NAME}.exe")
    for locale in (root / "locales").glob("*.pak"):
        if locale.name != "en-US.pak":
            locale.unlink()
    for file in ("LICENSE", "LICENSES.chromium.html"):
        copy(dist / file, root / "licenses" / "electron" / file)


def tracked(*which: str) -> list[str]:
    listed = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", *which], capture_output=True, check=True)
    return [path for path in listed.stdout.decode("utf-8").split("\0") if path and contents.wanted_source(path)]


def copy_app(app: Path, system: str = "win32") -> None:
    """Only what git tracks, so nothing of this PC's goes in. A new file not yet added would be left out: refused."""
    if new := tracked("--others", "--exclude-standard"):
        raise SystemExit("not added to git, so it would be missing from the package:\n  " + "\n  ".join(new))
    for path in tracked():
        copy(REPO / path, app / path)
    made = {"name": "hx-unbound", "productName": NAME, "version": version(), "private": True, "main": "standalone/app/main.js"}
    if system == "linux":
        made["desktopName"] = "hx-unbound.desktop"
    (app / "package.json").write_text(json.dumps(made, indent=2) + "\n", encoding="utf-8")


def copy_python(python: Path) -> None:
    base = Path(sys.base_prefix)
    for top in base.iterdir():
        files = top.rglob("*") if top.is_dir() and top.name in contents.PYTHON_TREES else [top]
        for file in files:
            relative = PurePosixPath(file.relative_to(base).as_posix())
            if file.is_file() and contents.wanted_python(relative):
                copy(file, python / relative)


def copy_packages(site: Path, licences: Path, system: str = "win32") -> list[notices.Part]:
    """Each package copied, as a part of the notices."""
    parts = []
    for name in contents.PACKAGES:
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            raise SystemExit(f"this Python does not have {name}: run the build with one that has the host's packages")
        said = package.metadata
        licence = said.get("License-Expression") or (said.get("License") or "").strip().split("\n")[0] or "see its folder"
        links = dict(line.split(", ", 1) for line in said.get_all("Project-URL") or [] if ", " in line)
        source = next((links[name] for name in ("Source", "Source Code", "Repository", "Homepage", "homepage") if name in links),
                      said.get("Home-page") or f"https://pypi.org/project/{said['Name']}/{package.version}/")
        files, texts = [], []
        for entry in package.files or []:
            relative = PurePosixPath(str(entry).replace("\\", "/"))
            file = Path(package.locate_file(entry))
            if contents.wanted_package_file(relative, system) and file.is_file():
                copy(file, site / relative)
                if system == "win32" or not notices_unix.of_others(str(relative)):
                    files.append(str(relative))
                if contents.is_licence(relative):
                    texts.append(name + "/" + "/".join(p for p in relative.parts if not p.endswith(".dist-info")))
                    copy(file, licences / texts[-1])
        parts.append(notices.package_part(said["Name"], package.version, licence, source, files, texts))
    return parts


def tool_commits(floor_tools: str = "") -> dict[str, str]:
    versions = contents.tool_versions((REPO / "setup.ps1").read_text(encoding="utf-8"))
    return {**versions, "hx-unbound-floor": floor_tools} if floor_tools else versions


def tool_notes(checkouts: Path, resources: Path, floor_tools: str = "") -> tuple[list[notices.Part], list[str]]:
    """The two checkouts as parts, and what is said of each: in the list, and in its folder (PACKED.md)."""
    addresses = contents.tool_addresses((REPO / "setup.ps1").read_text(encoding="utf-8"))
    parts, notes = [], []
    for name, commit in tool_commits(floor_tools).items():
        git = lambda *asked: subprocess.run(["git", "-C", str(checkouts / name), *asked], capture_output=True, text=True, check=True).stdout
        commit = git("rev-parse", commit + "^{commit}").strip()
        note = notices.packed_note(name, commit, addresses[name])
        if "origin/" not in git("branch", "-r", "--contains", commit):
            note += ". This commit is in no branch of that address that the building PC knows of"
            print(f"WARNING: {name} {commit[:12]} is not public as far as {checkouts / name} knows", file=sys.stderr)
        (resources / name / "PACKED.md").write_text(note + "\n", encoding="utf-8")
        parts.append(notices.tool_part(name, commit, addresses[name]))
        notes.append(note)
    return parts, notes


def fetched_notes() -> tuple[list[notices.Part], list[str]]:
    """As tool_notes, for a package without them: what the program downloads."""
    setup = (REPO / "setup.ps1").read_text(encoding="utf-8")
    addresses = contents.tool_addresses(setup)
    return [], [notices.fetched_note(name, commit, addresses[name]) for name, commit in contents.tool_versions(setup).items()]


def copy_tools(checkouts: Path, resources: Path, licences: Path, floor_tools: str = "") -> None:
    """Beside the app's folder, where the editor looks for them. From git, so nothing of this PC's goes in."""
    for name, commit in tool_commits(floor_tools).items():
        made = subprocess.run(["git", "-C", str(checkouts / name), "archive", "--format=tar", commit], capture_output=True)
        if made.returncode:
            raise SystemExit(f"{checkouts / name} has no commit {commit[:12]}: fetch it, or --tools FOLDER")
        with tarfile.open(fileobj=io.BytesIO(made.stdout)) as archive:
            for entry in archive:
                if entry.isfile() and contents.wanted_tool(entry.name):
                    to = resources / name / entry.name
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(archive.extractfile(entry).read())
        for file in (resources / name).iterdir():
            if contents.is_licence(PurePosixPath(file.name)):
                copy(file, licences / name / file.name)


def write_licences(root: Path, electron: str, packages: list[notices.Part], tools: tuple[list[notices.Part], list[str]], system: str = "win32") -> None:
    """The texts and THIRD-PARTY.md, or a stop: a packed file that no entry names, a text that is missing or for another version."""
    windows, resources = system == "win32", unix.resources_of(root, system)
    licences, python = unix.licences_of(root, system), resources / "python"
    lib = python / "Lib" if windows else python / "lib" / unix.VERSION
    copy((python if windows else lib) / "LICENSE.txt", licences / "python" / "LICENSE.txt")
    if windows:
        for terms in (python / "tcl").rglob("license.terms"):
            copy(terms, licences / "tcl-tk" / terms.parent.name / terms.name)
    copy(REPO / "docs" / "GEAR-PICTURES.md", licences / "pictures" / "GEAR-PICTURES.md")
    sounds = resources / "hx-unbound-floor" / "helix-floor" / "floor" / "sounds" / "metronome" / "LICENSE.md"
    if sounds.is_file():
        copy(sounds, licences / "metronome-sounds" / "LICENSE.md")
    wheel = next((lib / "ensurepip" / "_bundled").glob("pip-*.whl"))
    with zipfile.ZipFile(wheel) as packed:
        text = next(name for name in packed.namelist() if name.endswith((".dist-info/LICENSE.txt", ".dist-info/licenses/LICENSE.txt")))
        (licences / "pip").mkdir(parents=True)
        (licences / "pip" / "LICENSE.txt").write_bytes(packed.read(text))
    files = [f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()]
    if windows:
        packed_now = {**notices.packed_versions(root, electron), **{p.name: p.version for p in packages}}
        notices.check_versions(packed_now)
        fixed = notices.fixed_parts(packed_now)
    else:
        files = [place for f in files if (place := notices_unix.place(f, system))]
        packed_now = {**notices_unix.packed_versions(electron, wheel.name), **{p.name: p.version for p in packages}}
        notices.check_versions(packed_now, notices_unix.LOOKED_UP)
        fixed = notices_unix.fixed_parts(packed_now)
    parts = notices.check(files, [*fixed, *packages, *tools[0]])
    for name in notices.texts_taken(parts):
        copy(notices.TEXTS / name, licences / re.split(r"[-.]", name)[0] / name)
    if not windows:
        for file in notices_unix.TEXTS.iterdir():
            copy(file, licences / notices_unix.FOLDER / file.name)
    notices.check_texts(licences, parts)
    text = notices.third_party(parts, tools[1])
    (licences / "THIRD-PARTY.md").write_text(text if windows else notices_unix.third_party(text), encoding="utf-8")


def compile_all(resources: Path, lib: str = "Lib") -> None:
    """Compiled once here (the program writes nothing into its folder). The files name no folder of this PC."""
    for folder in (resources / "python" / lib, resources / "app", *(resources / name for name in contents.TOOLS if (resources / name).is_dir())):
        compileall.compile_dir(folder, quiet=2, workers=1, stripdir=str(resources), prependdir="resources",
                               invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)


def zip_up(root: Path, to: Path) -> None:
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as packed:
        for file in sorted(root.rglob("*")):
            if file.is_file():
                packed.write(file, Path(NAME) / file.relative_to(root))


def copy_art(art: Path, app: Path) -> None:
    """The folders of the art pack the pages draw from, where they look for them (src/focus_view.py, LOCAL_ART)."""
    for name in contents.ART:
        if not any((art / name).glob("*.png")):
            raise SystemExit(f"no pictures in {art / name}: setup.ps1 -Art yes")
        for file in sorted((art / name).glob("*.png")):
            copy(file, app / "art" / name / file.name)


def no_strangers(root: Path, hx_edit: Path | None, words: list[str]) -> None:
    if hx_edit and (copies := contents.copies_of(root, hx_edit)):
        raise SystemExit("files of HX Edit are in the package:\n  " + "\n  ".join(copies[:20]))
    if named := contents.naming(root, words):
        raise SystemExit("files that name a folder of this PC:\n  " + "\n  ".join(named[:20]))


def own_folders(environ: Mapping = os.environ) -> list:
    """The folders of this PC that no packed file may name. On GitHub's machines the home folder is everybody's (/Users/runner), and libraries
    of PyPI that were built there name it: there only the repository's own counts."""
    return [str(REPO)] if environ.get("GITHUB_ACTIONS") == "true" else [str(Path.home()), str(REPO)]


def build_unix(out: Path, electron: Path, hx_edit: Path | None, checkouts: Path, art: Path | None = None, floor_tools: str = "",
               with_tools: bool = False, system: str = sys.platform) -> tuple[Path, Path]:
    if not (electron / ("Electron.app" if system == "darwin" else "electron")).exists():
        raise SystemExit(f"no Electron at {electron}: npm ci in app/, or --electron")
    out.mkdir(parents=True, exist_ok=True)
    root, packed = unix.app_folder(out, NAME, system), out / f"HX-Unbound-{version()}-{unix.ARCHIVE[system]}"
    if root.exists():
        shutil.rmtree(root)
    packed.unlink(missing_ok=True)
    resources = unix.resources_of(root, system)
    licences = unix.copy_window(electron, root, NAME, version(), system)
    copy_app(resources / "app", system)
    if art:
        copy_art(art, resources / "app")
    python = resources / "python"
    unix.copy_python(Path(sys.base_prefix), python)
    packages = copy_packages(unix.site_packages(python), licences, system)
    if with_tools:
        copy_tools(checkouts, resources, licences, floor_tools)
    write_licences(root, (electron / "version").read_text(), packages,
                   tool_notes(checkouts, resources, floor_tools) if with_tools else fetched_notes(), system)
    compile_all(resources, "lib")
    no_strangers(root, hx_edit, [*own_folders(), *unix.names_of_this_pc()])
    unix.pack(root, packed, system, lambda: mark.write(root, resources, with_tools))
    return root, packed


def build(out: Path, electron: Path, hx_edit: Path | None, checkouts: Path, art: Path | None = None,
          floor_tools: str = "", with_tools: bool = False) -> tuple[Path, Path]:
    if not (electron / "electron.exe").is_file():
        raise SystemExit(f"no Electron at {electron}: npm ci in app/, or --electron")
    out.mkdir(parents=True, exist_ok=True)
    root, packed = out / NAME, out / f"HX-Unbound-{version()}-win64.zip"
    if root.exists():
        shutil.rmtree(root)
    packed.unlink(missing_ok=True)
    resources, licences = root / "resources", root / "licenses"
    copy_window(electron, root)
    copy_app(resources / "app")
    if art:
        copy_art(art, resources / "app")
    copy_python(resources / "python")
    packages = copy_packages(resources / "python" / "Lib" / "site-packages", licences)
    if with_tools:
        copy_tools(checkouts, resources, licences, floor_tools)
    write_licences(root, (electron / "version").read_text(), packages, tool_notes(checkouts, resources, floor_tools) if with_tools else fetched_notes())
    compile_all(resources)
    no_strangers(root, hx_edit, own_folders())
    mark.write(root, resources, with_tools)              # (last: nothing of it changes any more)
    zip_up(root, packed)
    return root, packed


def main(arguments: list | None = None) -> int:
    parser = argparse.ArgumentParser(description="Makes the program folder and its portable zip.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--electron", type=Path, default=HERE.parent / "app" / "node_modules" / "electron" / "dist")
    parser.add_argument("--hx-edit", type=Path, default=Path(os.environ.get("HX_EDIT_DIR") or HX_EDIT))
    parser.add_argument("--with-tools", action="store_true")
    parser.add_argument("--tools", type=Path, default=REPO.parent)
    parser.add_argument("--floor-tools", default="", metavar="COMMIT")
    parser.add_argument("--art", type=Path)
    asked = parser.parse_args(arguments)
    if asked.floor_tools and not asked.with_tools:
        parser.error("--floor-tools goes with --with-tools: the program downloads only what hxhost/toolfetch.py names")
    hx_edit = asked.hx_edit if asked.hx_edit.is_dir() else None
    make = build if sys.platform == "win32" else build_unix
    root, packed = make(asked.out.resolve(), asked.electron.resolve(), hx_edit, asked.tools.resolve(),
                        asked.art and asked.art.resolve(), asked.floor_tools, asked.with_tools)
    size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file() and not f.is_symlink())
    print(f"{root}  {size / 1e6:.0f} MB")
    print(f"{packed}  {packed.stat().st_size / 1e6:.0f} MB")
    print("compared with HX Edit: none of its files" if hx_edit else "NOT compared with HX Edit: its folder is not here")
    return 0


if __name__ == "__main__":
    sys.exit(main())
