"""standalone/pack: what goes into the package and what must not."""
import ast
import pytest
from pathlib import Path, PurePosixPath as P
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pack"))

import build_package                                     # noqa: E402
import contents                                          # noqa: E402


def test_the_programs_files_go_in_and_the_rest_does_not():
    for path in ("src/workbench.py", "src/floor_send_window.pyw", "src/nam_capture_icons/icons.json", "standalone/hxhost/main.py",
                 "standalone/app/main.js", "standalone/app/lib/packaged.js", "requirements-train.txt"):
        assert contents.wanted_source(path), path
    for path in ("src/NamLibrary.exe", "src/focus_view.cs", "src/build-macos.py", "src/link_bridge/winusb_proxy.c", "src/nam_macos.js",
                 "standalone/app/tests/menu.test.js", "standalone/app/stub/host.js", "standalone/fakefloor/floor.py",
                 "standalone/tests/test_area.py", "tests/x.py", "README.md"):
        assert not contents.wanted_source(path), path


def test_python_without_its_installed_packages_and_tests():
    for path in ("python.exe", "python312.dll", "vcruntime140.dll", "DLLs/_ssl.pyd", "Lib/venv/__init__.py", "Lib/venv/scripts/nt/python.exe",
                 "Lib/ensurepip/_bundled/pip-24.2-py3-none-any.whl", "tcl/tk8.6/tk.tcl"):
        assert contents.wanted_python(P(path)), path
    for path in ("Lib/site-packages/frida/core.py", "Lib/test/test_os.py", "Scripts/pip.exe", "Doc/x.chm", "Lib/os.pyc", "NEWS.txt"):
        assert not contents.wanted_python(P(path)), path


def test_packages_files():
    assert contents.wanted_package_file(P("_sounddevice_data/portaudio-binaries/libportaudio64bit.dll"))
    for path in ("_sounddevice_data/portaudio-binaries/libportaudio64bit-asio.dll", "numpy/tests/test_x.py",
                 "../../Scripts/f2py.exe", "cffi-2.1.1.dist-info/direct_url.json"):
        assert not contents.wanted_package_file(P(path)), path
    assert contents.is_licence(P("x.dist-info/licenses/COPYING"))


def test_a_copy_of_another_programs_file_is_found(tmp_path: Path):
    ours, theirs = tmp_path / "package", tmp_path / "hx"
    ours.mkdir(), theirs.mkdir()
    (theirs / "amp.png").write_bytes(b"picture")
    (ours / "renamed.bin").write_bytes(b"picture")
    (ours / "own.bin").write_bytes(b"PICTURE")
    assert contents.copies_of(ours, theirs) == ["renamed.bin = amp.png"]


def test_a_folder_of_this_pc_is_found_in_either_form(tmp_path: Path):
    (tmp_path / "a.pyc").write_bytes(b"..C:/Users/Somebody/x..")
    (tmp_path / "b.txt").write_bytes("c:\\users\\somebody".encode("utf-16-le"))
    (tmp_path / "c.txt").write_bytes(b"nothing")
    assert sorted(contents.naming(tmp_path, ["C:\\Users\\Somebody"])) == ["a.pyc", "b.txt"]


def test_the_tools_go_in_at_the_versions_setup_names(tmp_path: Path):
    said = "$ConverterCommit = '" + "a" * 40 + "'\n$FloorToolsCommit = '" + "b" * 40 + "'   # a commit\n"
    assert contents.tool_versions(said) == {"helix-lt-nam": "a" * 40, "hx-unbound-floor": "b" * 40}
    with pytest.raises(ValueError):
        contents.tool_versions("$ConverterCommit = 'main'")
    assert len(contents.tool_versions((Path(__file__).parents[2] / "setup.ps1").read_text(encoding="utf-8"))) == 2
    for path in ("tools/nam2ir.py", "helix-floor/floor/auto/floor_look.py", "LICENSE", "NOTICE", "src/sharc/x.asm"):
        assert contents.wanted_tool(path), path
    for path in ("tests/test_a.py", "docs/a.jpg", "helix-floor/docs/A.md", "web/index.html", "floor-web/a.js", ".github/workflows/a.yml", "helix-floor/floor/tests/a.py"):
        assert not contents.wanted_tool(path), path


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows resources')
def test_the_window_has_our_icon(tmp_path: Path):
    import shutil

    import build_package
    import icon
    dist = tmp_path / 'dist'
    (dist / 'locales').mkdir(parents=True)
    shutil.copy(Path(sys.base_prefix) / 'python.exe', dist / 'electron.exe')
    for name in ('LICENSE', 'LICENSES.chromium.html'):
        (dist / name).write_text('terms')
    build_package.copy_window(dist, tmp_path / 'out')
    assert icon.images()[48] in (tmp_path / 'out' / 'HX Unbound.exe').read_bytes()


def test_the_large_pictures_go_where_the_pages_look(tmp_path: Path):
    import re

    import build_package
    from hxhost.editor import module
    setup = (Path(__file__).parents[2] / "setup.ps1").read_text(encoding="utf-8")
    listed = re.search(r"^\$ArtFolders = @\((.+)\)", setup, re.M)[1]
    assert {name.replace("\\", "/") for name in re.findall(r"'([^']+)'", listed)} == set(contents.ART)
    view = module("focus_view")
    assert {(view.PACK / name) for name in contents.ART} <= {folder for folders in view.LOCAL_ART.values() for folder in folders}
    with pytest.raises(SystemExit):
        build_package.copy_art(tmp_path / "none", tmp_path / "app")
    for name in contents.ART:
        (tmp_path / "art" / name).mkdir(parents=True)
        (tmp_path / "art" / name / "a.png").write_bytes(b"a")
        (tmp_path / "art" / name / "b.txt").write_bytes(b"b")
    build_package.copy_art(tmp_path / "art", tmp_path / "app")
    assert sorted(f.relative_to(tmp_path / "app" / "art").as_posix() for f in (tmp_path / "app").rglob("*.*")) == sorted(f"{n}/a.png" for n in contents.ART)


def test_no_packed_module_starts_a_python_of_the_pc():
    """Each is started by sys.executable or a path; py, python and the like would be looked for on the PC's own PATH."""
    root = Path(__file__).resolve().parents[2]
    names = re.compile(r"(?i)(py|pythonw?[\d.]*|pip[\d.]*)(\.exe)?")
    found = []
    for file in [*(root / "src").glob("*.py*"), *(root / "standalone" / "hxhost").glob("*.py")]:
        if not contents.wanted_source(file.relative_to(root).as_posix()):
            continue
        nodes = list(ast.walk(ast.parse(file.read_text(encoding="utf-8"))))
        found += [f"{file.name}:{node.lineno}" for node in nodes if isinstance(node, ast.Constant) and node.value in ("py", "py.exe")]
        for call in (node for node in nodes if isinstance(node, ast.Call)):
            what = getattr(call.func, "attr", getattr(call.func, "id", ""))
            first = call.args[0] if call.args else None
            first = first.elts[0] if isinstance(first, ast.List) and first.elts else first
            if what in ("which", "Popen", "run", "call", "check_output", "startfile") and isinstance(first, ast.Constant) \
                    and isinstance(first.value, str) and names.fullmatch(first.value.split(" ")[0]):
                found.append(f"{file.name}:{call.lineno}")
    assert found == []


def test_the_downloaded_tools_are_what_a_package_with_them_would_have():
    from hxhost import toolfetch
    assert contents.NOT_IN_TOOLS == toolfetch.LEFT_OUT and set(contents.TOOLS) == set(toolfetch.TOOLS)


@pytest.mark.parametrize("with_tools", [False, True])
def test_the_tools_are_packed_only_when_that_is_asked_for(tmp_path: Path, monkeypatch, with_tools: bool):
    done, electron = [], tmp_path / "electron"
    electron.mkdir()
    for name in ("electron.exe", "version"):
        (electron / name).write_text("1")
    for name in ("copy_window", "copy_app", "copy_python", "copy_packages", "copy_tools", "write_licences", "tool_notes", "fetched_notes", "compile_all", "zip_up"):
        monkeypatch.setattr(build_package, name, lambda *_, name=name: done.append(name))
    monkeypatch.setattr(build_package.mark, "write", lambda *_: None)
    build_package.build(tmp_path / "out", electron, None, tmp_path, with_tools=with_tools)
    assert ("copy_tools" in done, "tool_notes" in done, "fetched_notes" in done) == (with_tools, with_tools, not with_tools)


def test_other_floor_tools_than_the_ones_setup_names(tmp_path: Path, monkeypatch):
    asked = []

    def git(command, **_):
        asked.append((Path(command[2]).name, command[-1]))
        return SimpleNamespace(returncode=0, stdout=bytes(10240))
    monkeypatch.setattr(build_package.subprocess, "run", git)
    for name in contents.TOOLS:
        (tmp_path / name).mkdir()
    build_package.copy_tools(tmp_path, tmp_path, tmp_path / "licences", "1234567")
    versions = contents.tool_versions((Path(__file__).parents[2] / "setup.ps1").read_text(encoding="utf-8"))
    assert dict(asked) == {**versions, "hx-unbound-floor": "1234567"}


def test_python_on_linux_and_a_mac():
    import unix
    version = unix.VERSION
    for path in (f"bin/{version}", "bin/python3", f"lib/{version}/LICENSE.txt", f"lib/{version}/venv/__init__.py", f"lib/{version}/lib-dynload/_ctypes.so",
                 "lib/libtcl9.0.so", "lib/tcl9.0/init.tcl", "lib/libpython3.12.dylib", f"lib/{version}/ensurepip/_bundled/pip.whl"):
        assert unix.wanted_python(P(path)), path
    for path in ("bin/pip3", f"bin/{version}-config", f"lib/{version}/site-packages/pip/x.py", f"lib/{version}/test/test_os.py", "include/Python.h", "share/man/x.1",
                 "lib/libpython3.12.so.1.0", f"lib/{version}/config-3.12-x86_64-linux-gnu/Makefile", f"lib/{version}/os.pyc", "lib/pkgconfig/x.pc"):
        assert not unix.wanted_python(P(path)), path
    assert contents.wanted_package_file(P("_sounddevice_data/portaudio-binaries/libportaudio.dylib"), "darwin")
    assert not contents.wanted_package_file(P("_sounddevice_data/portaudio-binaries/libportaudio.dylib"))
    with pytest.raises(SystemExit):
        unix.copy_python(Path("/usr"), Path("nowhere"))


def made_electron(dist: Path, system: str) -> Path:
    import plistlib
    dist.mkdir()
    for name in ("LICENSE", "LICENSES.chromium.html", "version"):
        (dist / name).write_text("1")
    if system == "linux":
        (dist / "locales").mkdir()
        (dist / "resources").mkdir()
        for name in ("electron", "chrome-sandbox", "locales/en-US.pak", "locales/de.pak", "resources/default_app.asar"):
            (dist / name).write_text(name)
        return dist
    inside = dist / "Electron.app" / "Contents"
    for name in ("MacOS/Electron", "Resources/default_app.asar", "Resources/electron.icns", "Resources/en.lproj/x", "Resources/de.lproj/x",
                 "Frameworks/Electron Helper.app/x"):
        (inside / name).parent.mkdir(parents=True, exist_ok=True)
        (inside / name).write_text(name)
    (inside / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "Electron", "ElectronAsarIntegrity": {}, "NSPrincipalClass": "AtomApplication"}))
    return dist


def test_the_window_on_linux(tmp_path: Path):
    import unix
    root = tmp_path / "HX Unbound"
    assert unix.copy_window(made_electron(tmp_path / "dist", "linux"), root, "HX Unbound", "1.2.3", "linux") == root / "licenses"
    there = {file.relative_to(root).as_posix() for file in root.rglob("*") if file.is_file()}
    assert there == {"hx-unbound", "hx-unbound-window", "hx-unbound.png", "chrome-sandbox", "allow-floor.sh", "70-hx-unbound.rules", "locales/en-US.pak",
                     "licenses/electron/LICENSE", "licenses/electron/LICENSES.chromium.html"}
    assert all(b"\r" not in (root / name).read_bytes() for name in ("hx-unbound", "allow-floor.sh", "70-hx-unbound.rules"))
    assert (root / "hx-unbound.png").read_bytes().startswith(b"\x89PNG")


def test_the_app_on_a_mac(tmp_path: Path):
    import plistlib
    import struct
    import unix
    root = unix.app_folder(tmp_path, "HX Unbound", "darwin")
    licences = unix.copy_window(made_electron(tmp_path / "dist", "darwin"), root, "HX Unbound", "1.2.3", "darwin")
    inside, resources = root / "Contents", unix.resources_of(root, "darwin")
    assert root.name == "HX Unbound.app" and licences == resources / "licenses" and (licences / "electron" / "LICENSE").is_file()
    assert (inside / "MacOS" / "HX Unbound").is_file() and (inside / "Frameworks" / "Electron Helper.app").is_dir()
    assert sorted(file.name for file in resources.iterdir()) == ["en.lproj", "hx-unbound.icns", "licenses"]
    about = plistlib.loads((inside / "Info.plist").read_bytes())
    assert about["CFBundleExecutable"] == about["CFBundleName"] == "HX Unbound" and about["CFBundleShortVersionString"] == "1.2.3"
    assert about["NSPrincipalClass"] == "AtomApplication" and "ElectronAsarIntegrity" not in about
    icns = (resources / "hx-unbound.icns").read_bytes()
    assert icns[:4] == b"icns" and struct.unpack(">I", icns[4:8])[0] == len(icns)


def test_the_archive_for_linux_says_nothing_of_who_made_it(tmp_path: Path):
    import tarfile

    import unix
    root = tmp_path / "HX Unbound"
    root.mkdir()
    (root / "hx-unbound").write_text("#!/bin/sh\n")
    (root / "hx-unbound").chmod(0o700)
    unix.pack(root, tmp_path / "x.tar.gz", "linux")
    with tarfile.open(tmp_path / "x.tar.gz") as packed:
        entries = packed.getmembers()
    assert [entry.name for entry in entries] == ["HX Unbound", "HX Unbound/hx-unbound"]
    assert all((entry.uid, entry.gid, entry.uname, entry.gname) == (0, 0, "", "") for entry in entries)
    if sys.platform != "win32":
        assert [entry.mode for entry in entries] == [0o755, 0o755]


def test_a_unix_package_names_every_part_of_others():
    import notices_unix as unix_notices
    site = "resources/python/lib/python3.12/site-packages/"
    package = build_package.notices.package_part("numpy", "2.5.5", "BSD", "https://x", ["numpy/core.cpython-312.so"], ["numpy/licenses/LICENSE.txt"])
    parts = [*unix_notices.fixed_parts({"Electron": "1", "Python": "3", "OpenSSL": "3", "expat": "2", "pip": "26"}), package]

    def named(system, *files):
        places = [place for file in files if (place := unix_notices.place(file, system))]
        return [part.name.split(" (")[0].split(",")[0] for part in build_package.notices.check(places, parts)]
    assert named("linux", "hx-unbound", "hx-unbound-window", "libffmpeg.so", "resources/python/bin/python3.12", site + "numpy/core.cpython-312.so",
                 "resources/python/lib/python3.12/lib-dynload/_ssl.so", site + "numpy.libs/libscipy_openblas64_-1.so", site + "libusb_package/libusb-1.0.so",
                 site + "pillow.libs/libjpeg-1.so.62.4.0", "resources/python/lib/libtcl9.0.so", "resources/app/src/a.py", "licenses/x") == \
        ["FFmpeg", "Electron", "Python", "libusb", "OpenBLAS and the GCC runtime", "Picture libraries", "numpy"]
    assert named("darwin", "Contents/Info.plist", "Contents/MacOS/HX Unbound", "Contents/Frameworks/Electron Framework.framework/Versions/A/Libraries/libffmpeg.dylib",
                 site.replace("resources", "Contents/Resources", 1) + "_sounddevice_data/portaudio-binaries/libportaudio.dylib", "Contents/Resources/licenses/x",
                 "Contents/Resources/hx-unbound.icns") == ["FFmpeg", "Electron", "PortAudio"]
    for new in ("libnew.so", "resources/python/lib/libnew.so.1", site + "numpy/new.so", site + "new/a.py", "resources/new/a.py"):
        with pytest.raises(SystemExit, match="in no entry"):
            named("linux", new)
    for part in parts:
        assert part.texts
    assert unix_notices.of_others("pillow.libs/libjpeg-6dc8d115.so.62.4.0") and unix_notices.of_others("PIL/.dylibs/libtiff.6.dylib")
    assert not unix_notices.of_others("PIL/_imaging.cpython-312-x86_64-linux-gnu.so")


def test_the_tools_are_fetched_from_where_setup_does():
    import fetch_tools
    found = fetch_tools.wanted((Path(__file__).parents[2] / "setup.ps1").read_text(encoding="utf-8"))
    assert set(found) == set(contents.TOOLS)
    assert all(address.startswith("https://") and address.endswith(f"{name}.git") and len(commit) == 40 for name, (address, commit) in found.items())


def test_the_versions_for_a_build_name_each_package_once():
    lines = (Path(build_package.__file__).parent / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert sorted(line.split("==")[0] for line in lines if not line.startswith("#")) == sorted(contents.PACKAGES)


def test_a_shared_home_folder_is_nobodys_name():
    home, here = str(Path.home()), str(build_package.REPO)
    assert build_package.own_folders({}) == [home, here]
    assert build_package.own_folders({"GITHUB_ACTIONS": "true"}) == [here]
