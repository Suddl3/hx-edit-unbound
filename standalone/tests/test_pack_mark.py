"""standalone/pack: a package is only right when its build came to its end and it holds what that build meant."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parents[1] / "pack"
sys.path.insert(0, str(PACK))

import build_package                                     # noqa: E402
import contents                                          # noqa: E402

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="no node")


@pytest.fixture
def build(tmp_path, monkeypatch):
    """build(with_tools, stops=False): build_package.build with small made-up parts. -> the package's folder"""
    electron = tmp_path / "electron"
    electron.mkdir()
    for name in ("electron.exe", "version"):
        (electron / name).write_text("1")

    def put(*files):
        for file in files:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(file.name)

    def tools(checkouts, resources, *_):
        put(resources / "helix-lt-nam" / "tools" / "nam2ir.py")
        if stopping:
            raise SystemExit("hx-unbound-floor has no such commit")
        put(resources / "hx-unbound-floor" / "helix-floor" / "x.py")
    stopping = []
    for name, make in {"copy_window": lambda electron, root: put(root / "HX Unbound.exe"), "copy_app": lambda app: put(app / "src" / "a.py", app / "b.js"),
                       "copy_python": lambda to: put(to / "python.exe"), "copy_packages": lambda *_: [], "copy_tools": tools, "tool_notes": lambda *_: None,
                       "write_licences": lambda root, *_: put(root / "licenses" / "THIRD-PARTY.md"), "compile_all": lambda *_: None}.items():
        monkeypatch.setattr(build_package, name, make)

    def made(with_tools, stops=False):
        stopping[:] = [1] if stops else []
        try:
            build_package.build(tmp_path / "out", electron, None, tmp_path, with_tools=with_tools)
        except SystemExit:
            assert stops
        return tmp_path / "out" / build_package.NAME
    return made


def wrong(root):
    done = subprocess.run([NODE, str(PACK / "packed.js"), str(root), str(root / "resources")], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == bool(done.stdout), done.stderr
    return done.stdout.splitlines()


@pytest.mark.parametrize("with_tools", [False, True])
def test_a_whole_package_is_right_also_out_of_its_zip(build, tmp_path, with_tools):
    root = build(with_tools)
    assert json.loads((root / "resources" / "packed.json").read_text())["withTools"] is with_tools
    shutil.unpack_archive(next((tmp_path / "out").glob("*.zip")), tmp_path / "unpacked")
    assert wrong(root) == wrong(tmp_path / "unpacked" / build_package.NAME) == []


def test_a_stopped_build_is_not_a_package_and_has_no_mark_of_the_one_before(build):
    build(True)
    root = build(True, stops=True)
    assert (root / "resources" / "helix-lt-nam").is_dir()
    assert wrong(root) == ["its build did not come to its end: no whole resources/packed.json"]


@pytest.mark.parametrize("name", contents.TOOLS)
def test_with_tools_and_one_is_missing(build, name):
    root = build(True)
    shutil.rmtree(root / "resources" / name)
    assert wrong(root)[0] == f"made --with-tools, but {name} is not in it"


@pytest.mark.parametrize("name", contents.TOOLS)
def test_without_the_tools_and_one_is_in_it(build, name):
    root = build(False)
    (root / "resources" / name).mkdir()
    assert wrong(root) == [f"made without the tools, but {name} is in it"]


def test_a_file_that_is_gone_or_another_is_seen(build):
    root = build(False)
    (root / "resources" / "app" / "b.js").unlink()
    (root / "HX Unbound.exe").write_text("another one")
    assert {line.split(":")[0] for line in wrong(root)} == {"app", "the rest"}


def test_the_check_itself_fails_and_starts_nothing(build, tmp_path):
    modules = PACK.parent / "app" / "node_modules"
    if not (modules / "playwright").is_dir():
        pytest.skip("npm ci not done in standalone/app")
    root = build(True, stops=True)
    done = subprocess.run([NODE, str(PACK / "check_package.js"), str(root), "--presets", str(tmp_path / "electron"), "--work", str(tmp_path / "work")],
                          env={**os.environ, "NODE_PATH": str(modules)}, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 1 and "all ok" not in done.stdout and done.stdout.startswith("FAIL it is as its build meant it")


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_the_mark_of_the_other_systems_packages(tmp_path, system):
    import mark
    import unix
    root = unix.app_folder(tmp_path, "HX Unbound", system)
    resources = unix.resources_of(root, system)
    for file in (resources / "app" / "a.js", resources / "python" / "bin" / "python3.12", root / "Contents" / "Frameworks" / "F" / "Versions" / "A" / "F"):
        file.parent.mkdir(parents=True)
        file.write_text(file.name)
    if sys.platform != "win32":
        os.symlink("python3.12", resources / "python" / "bin" / "python3")
        os.symlink("A", root / "Contents" / "Frameworks" / "F" / "Versions" / "Current")
        os.symlink("nowhere", root / "broken")
    mark.write(root, resources, False)
    assert mark.parts(root, resources) == {"app": [1, 4], "python": [1, 10], "": [1, 1]}

    def said():
        done = subprocess.run([NODE, str(PACK / "packed.js"), str(root), str(resources)], capture_output=True, text=True, encoding="utf-8")
        return done.stdout.splitlines()
    assert said() == []
    if system == "darwin":                               # (the seal is made anew after the mark)
        (root / "Contents" / "_CodeSignature").mkdir()
        (root / "Contents" / "_CodeSignature" / "CodeResources").write_text("x")
        assert said() == []
    (resources / "app" / "new").write_text("x")
    assert [line.split(":")[0] for line in said()] == ["app"]


def test_an_app_is_marked_between_its_two_signatures(tmp_path, monkeypatch):
    import unix
    done = []
    monkeypatch.setattr(unix.sys, "platform", "darwin")
    monkeypatch.setattr(unix.subprocess, "run", lambda command, check: done.append(command[1:3]))
    unix.pack(tmp_path / "x.app", tmp_path / "x.zip", "darwin", lambda: done.append("mark"))
    assert done == [["--force", "--deep"], "mark", ["--force", "--sign"], ["--verify", "--deep"], ["-c", "-k"]]
