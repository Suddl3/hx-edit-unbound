"""standalone/pack/notices.py: every packed part of others is in the notices, or the build stops."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pack"))

import build_package                                     # noqa: E402
import contents                                          # noqa: E402
import notices                                           # noqa: E402

VERSIONS = {**{name: "1.2.3" for name in ("Chromium", "SQLite", "libmpdec", "zlib", "bzip2", "Tcl/Tk", "pip", "libsndfile", "libusb")},
            **notices.LOOKED_UP}
SETUP = (Path(__file__).parents[2] / "setup.ps1").read_text(encoding="utf-8")


def parts() -> list:
    return [*notices.fixed_parts(VERSIONS), notices.package_part("pyusb", "1.3.1", "BSD", "https://x", ["usb/core.py"], ["pyusb/LICENSE"]),
            *(notices.tool_part(name, "a" * 40, "https://x") for name in contents.TOOLS)]


def names(*files: str) -> list[str]:
    return [part.name.split(" (")[0].split(",")[0] for part in notices.check(files, parts())]


def test_a_packed_file_is_found_under_its_part():
    assert names("ffmpeg.dll", "locales/en-US.pak", "resources/python/DLLs/libssl-3.dll", "resources/python/Lib/os.py",
                 "resources/python/Lib/site-packages/usb/core.py", "resources/hx-unbound-floor/build.py",
                 "resources/app/standalone/hxhost/main.py", "licenses/THIRD-PARTY.md") == \
        ["FFmpeg", "Electron", "OpenSSL", "Python", "pyusb", "hx-unbound-floor"]


@pytest.mark.parametrize("new", [
    "new.dll", "resources/python/DLLs/libnew.dll", "resources/python/DLLs/_new.pyd", "resources/python/Lib/new.exe",
    "resources/python/Lib/site-packages/new/__init__.pyd", "resources/python/Lib/site-packages/usb/new.dll",
    "resources/app/src/new.ttf", "resources/app/standalone/app/new.png", "resources/new-tool/run.py",
    "resources/hx-unbound-floor/helix-floor/floor/sounds/metronome/bongo_normal.wav", "resources/helix-lt-nam/new.woff2"])
def test_a_new_part_without_an_entry_stops_the_build(new: str):
    with pytest.raises(SystemExit) as stop:
        notices.check(["ffmpeg.dll", new], parts())
    assert new in str(stop.value) and "notices.py" in str(stop.value)


def test_a_python_package_nobody_named_stops_the_build():
    with pytest.raises(SystemExit, match="new_package"):
        notices.check(["resources/python/Lib/site-packages/new_package/__init__.py"], parts())


def test_a_dll_in_a_package_is_not_taken_for_the_packages_own():
    made = notices.package_part("pyusb", "1", "BSD", "https://x", ["usb/core.py", "usb/other.dll"], ["pyusb/LICENSE"])
    assert notices.part_of(notices.SITE + "usb/core.py", [made]) and not notices.part_of(notices.SITE + "usb/other.dll", [made])


def test_a_package_without_a_licence_text_stops_the_build():
    with pytest.raises(SystemExit, match="new 1.0 brings no licence text"):
        notices.package_part("new", "1.0", "MIT", "https://x", ["new.py"], [])


def test_another_version_than_the_one_looked_up_stops_the_build():
    notices.check_versions(VERSIONS)
    with pytest.raises(SystemExit, match="OpenSSL: packed 3.9.9"):
        notices.check_versions({**VERSIONS, "OpenSSL": "3.9.9"})


def test_a_text_that_is_named_and_not_there_stops_the_build(tmp_path: Path):
    some = [part for part in parts() if part.name.startswith(("PortAudio", "SQLite"))]
    with pytest.raises(SystemExit, match="PortAudio.*portaudio.txt"):
        notices.check_texts(tmp_path, some)
    (tmp_path / "portaudio").mkdir()
    (tmp_path / "portaudio" / "portaudio.txt").write_text("text")
    notices.check_texts(tmp_path, some)


def test_each_text_here_says_where_it_was_taken_from():
    assert {file.name for file in notices.TEXTS.iterdir()} == set(notices.TAKEN)
    named = {text.split("/")[-1] for part in parts() for text in part.texts}
    assert set(notices.TAKEN) <= named


def test_the_list_has_version_text_source_and_the_tools_note():
    note = notices.packed_note("hx-unbound-floor", "b" * 40, contents.tool_addresses(SETUP)["hx-unbound-floor"])
    text = notices.third_party(parts(), [note])
    assert re.search(r"\| OpenSSL .*\| 3\.0\.15 \| Apache-2\.0 \| \[openssl/openssl\.txt\]", text)
    assert re.search(r"\| FFmpeg .*LGPL-2\.1-or-later.*third_party/ffmpeg", text)
    assert "docs, floor-web, tests, web" in text and "https://github.com/Suddl3/hx-unbound-floor/tree/" + "b" * 40 in text
    assert "Gear pictures from [HX Unbound](https://github.com/Suddl3/hx-edit-unbound)" in text


def test_a_package_without_the_tools_says_that_they_are_downloaded():
    packed = notices.check(["ffmpeg.dll", "resources/python/DLLs/libssl-3.dll"], [part for part in parts() if part.name not in contents.TOOLS])
    _, notes = build_package.fetched_notes()
    text = notices.third_party(packed, notes)
    assert "## Not in this folder" in text and "The two tool folders" not in text and "roboto" not in text and "openssl.txt: https" in text
    for name in contents.TOOLS:
        assert re.search(rf"- {name}, GPL-3\.0-or-later: commit [0-9a-f]{{40}} of https://github\.com/", text)
    assert not [part.name for part in packed if "hx-unbound-floor" in part.name]


def test_a_commit_that_is_not_public_is_said(tmp_path: Path, monkeypatch, capsys):
    def git(command, **_):
        return type("Done", (), {"stdout": "c" * 40 + "\n" if "rev-parse" in command else "  fork/own\n"})
    monkeypatch.setattr(build_package.subprocess, "run", git)
    for name in contents.TOOLS:
        (tmp_path / name).mkdir()
    found, notes = build_package.tool_notes(tmp_path, tmp_path, "ccccccc")
    assert [part.version for part in found] == ["c" * 40] * 2
    assert all("in no branch of that address" in note for note in notes) and "WARNING" in capsys.readouterr().err
    assert (tmp_path / "hx-unbound-floor" / "PACKED.md").read_text(encoding="utf-8").strip() == notes[1]
