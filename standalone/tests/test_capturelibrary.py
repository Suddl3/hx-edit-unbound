"""Tests written from capture-library.md. Every library lives in a temporary folder."""
from __future__ import annotations

import codecs
import datetime
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import capturelibrary
from capturelibrary import CaptureLibrary, CatalogError, data_gear


WINDOWS = os.name == "nt"
on_windows = pytest.mark.skipif(not WINDOWS, reason="what Windows does")
elsewhere = pytest.mark.skipif(WINDOWS, reason="what Linux and macOS do")


def nam(gear: str | None = "amp", salt: object = 0) -> bytes:
    """A small stand-in for a capture; `salt` makes the bytes differ."""
    metadata = {} if gear is None else {"gear_type": gear}
    return json.dumps({"version": "0.5.4", "metadata": metadata, "weights": [salt]}).encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_id(wav: bytes) -> str:
    """Stands in for the function of other code: it looks at the samples only, not at the whole file."""
    if not wav.startswith(b"RIFF"):
        raise EOFError("no wav")
    return sha(wav.partition(b"|")[0])


@pytest.fixture
def lib(tmp_path: Path) -> CaptureLibrary:
    return CaptureLibrary(tmp_path / "library", wav_identity=content_id)


def stored(lib: CaptureLibrary) -> dict:
    return json.loads(lib.catalog.read_text("utf-8-sig"))


def backup(lib: CaptureLibrary) -> Path:
    return lib.folder / "catalog.json.bak"


def put_catalog(lib: CaptureLibrary, entries: object) -> bytes:
    lib.folder.mkdir(parents=True, exist_ok=True)
    data = json.dumps(entries).encode()
    lib.catalog.write_bytes(data)
    return data


def edit_entry(lib: CaptureLibrary, identity: str, **fields: object) -> None:
    entries = stored(lib)
    entries[identity].update(fields)
    put_catalog(lib, entries)


def leftovers(folder: Path) -> list[str]:
    return [p.name for p in folder.iterdir() if p.name.endswith(".tmp")]


def keep_wav(lib: CaptureLibrary, wav: bytes = b"RIFF wav", original: bytes | None = None) -> tuple[str, str]:
    """Put a kept converted capture with its original in the library, as another part of the program does."""
    original = nam(salt="original") if original is None else original
    lib.folder.mkdir(parents=True, exist_ok=True)
    identity = content_id(wav)
    (lib.folder / f"{identity}.wav").write_bytes(wav)
    (lib.folder / f"{sha(original)}.nam").write_bytes(original)
    entries = stored(lib) if lib.catalog.exists() else {}
    entries[identity] = {"name": "Kept", "irName": "Kept", "gear": "amp", "format": ".wav", "original": sha(original)}
    put_catalog(lib, entries)
    return identity, sha(original)


# --- type from a file

@pytest.mark.parametrize("gear, expected", [
    ("amp", "amp"), ("preamp", "amp"), ("amp_cab", "amp-cab"), ("amp_pedal_cab", "amp-cab"), ("pedal", "pedal"),
    ("pedal_amp", "pedal"), ("studio", "outboard"), ("spaceship", ""), (None, ""),
])
def test_gear_of_a_file(gear, expected):
    assert data_gear(nam(gear)) == expected


@pytest.mark.parametrize("data", [
    b"", b"RIFF\xff\xfe", b"[]", b"5", b'{"metadata": null}', b'{"metadata": {"gear_type": ["amp"]}}', b"[" * 200_000,
])
def test_gear_of_an_unreadable_file_is_empty(data):
    assert data_gear(data) == ""


# --- places

def test_places(tmp_path, monkeypatch):
    lib = CaptureLibrary(str(tmp_path / "x"))
    assert (lib.folder, lib.catalog) == (tmp_path / "x", tmp_path / "x" / "catalog.json")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert CaptureLibrary().folder == tmp_path / "HX Edit NAM" / "NAM Library"


def test_looking_creates_nothing(lib):
    assert lib._read() == {}
    assert not lib.folder.exists()


# --- reading

def test_byte_order_mark_is_accepted(lib):
    lib.folder.mkdir()
    lib.catalog.write_bytes(codecs.BOM_UTF8 + '{"a": {"name": "Mötley"}}'.encode())
    assert lib._read() == {"a": {"name": "Mötley"}}
    lib.add_data(nam(), "x.nam")
    assert stored(lib)["a"] == {"name": "Mötley"}


DAMAGED = [b"", b"\0" * 50, b'{"a": {"name": "x"}', b"[]", b"null", b'{"a": 5}', b'{"a": {"name": "\xff"}}', b'{"a":' * 100_000]


@pytest.mark.parametrize("data", DAMAGED, ids=range(len(DAMAGED)))
def test_damaged_catalog_shows_empty_and_refuses_every_change(lib, tmp_path, data):
    wav, _ = keep_wav(lib)
    lib.catalog.write_bytes(data)
    backup(lib).write_bytes(b"the good one")
    before = {p.name: p.read_bytes() for p in lib.folder.iterdir()}
    source = tmp_path / "new.nam"
    source.write_bytes(nam())
    assert lib._read() == {}
    for change in (
        lambda: lib._read(for_write=True), lambda: lib._write({}), lambda: lib.add(source),
        lambda: lib.add_data(nam(), "new.nam"), lambda: lib.update(wav, name="n"), lambda: lib.update(wav, gear="amp"),
        lambda: lib.remove(wav), lambda: lib.remove_many([wav]),
    ):
        with pytest.raises(CatalogError) as caught:
            change()
        assert "nothing was changed" in str(caught.value).lower()
        assert "catalog.json.bak" in str(caught.value)
    after = {p.name: p.read_bytes() for p in lib.folder.iterdir() if not p.name.endswith(".lock")}
    assert after == before
    assert issubclass(CatalogError, ValueError)


def test_unreadable_catalog_refuses_changes(lib):
    lib.catalog.mkdir(parents=True)
    assert lib._read() == {}
    with pytest.raises(CatalogError):
        lib.add_data(nam(), "x.nam")
    assert not list(lib.folder.glob("*.nam"))


# --- writing

def test_replaced_catalog_becomes_the_backup_byte_for_byte(lib):
    lib.folder.mkdir()
    old = b'{ "a":{"name":"x", "n": 1.50} }\r\n'
    lib.catalog.write_bytes(old)
    lib.add_data(nam(), "x.nam")
    assert backup(lib).read_bytes() == old
    assert leftovers(lib.folder) == []


def test_unknown_fields_and_odd_text_are_kept(lib):
    entry = {"name": "\ud800 é 漢", "versions": {"k": {"deep": [1, None, 2**70, 0.1]}}, "floorStore": {"slot": 3}, "icon": ""}
    put_catalog(lib, {"a": entry})
    identity, _ = lib.add_data(nam(), "x.nam")
    lib.update(identity, name="other", gear="pedal")
    lib.update("a", name="new")
    assert stored(lib)["a"] == {**entry, "name": "new"}


def test_backup_without_a_catalog_is_never_lost(lib):
    lib.folder.mkdir()
    backup(lib).write_bytes(b'{"a": {"name": "precious"}}')
    assert lib._read() == {}
    for salt in range(3):
        lib.add_data(nam(salt=salt), "x.nam")
    assert any(b"precious" in p.read_bytes() for p in lib.folder.glob("catalog.json*"))


@pytest.mark.parametrize("target", ["catalog.json", "catalog.json.bak"])
def test_failed_write_changes_nothing(lib, monkeypatch, target):
    wav, original = keep_wav(lib)
    identity, _ = lib.add_data(nam(), "x.nam")
    before = lib.catalog.read_bytes()
    calls = []
    lib.subscribe(lambda: calls.append(1))
    real = os.replace

    def failing(source, destination):
        if Path(destination).name == target:
            raise OSError(28, "disk full")
        real(source, destination)

    monkeypatch.setattr(capturelibrary.os, "replace", failing)
    changes = (lambda: lib.remove_many([wav, identity]), lambda: lib.update(identity, name="n"),
               lambda: lib.add_data(nam(salt=9), "y.nam"))
    for change in changes:
        with pytest.raises(CatalogError, match="nothing was changed"):
            change()
    assert lib.catalog.read_bytes() == before
    names = {p.name for p in lib.folder.iterdir()}
    assert {f"{wav}.wav", f"{original}.nam", f"{identity}.nam"} <= names
    assert f"{sha(nam(salt=9))}.nam" not in names
    assert leftovers(lib.folder) == [] and calls == []


def test_entries_that_cannot_be_stored_leave_the_catalog(lib):
    lib.add_data(nam(), "x.nam")
    before = lib.catalog.read_bytes()
    with lib.lock, pytest.raises(TypeError):
        lib._write({"a": {"name": object()}})
    assert lib.catalog.read_bytes() == before and leftovers(lib.folder) == []


def test_own_writer_can_take_the_place_of_write(lib, monkeypatch):
    seen = []
    monkeypatch.setattr(lib, "_write", seen.append)
    identity, _ = lib.add_data(nam(), "x.nam")
    assert list(seen[0]) == [identity] and not lib.catalog.exists()


def test_a_file_held_for_a_moment_is_waited_for(lib):
    identity, _ = lib.add_data(nam(), "x.nam")
    for path in (lib.catalog, backup(lib), lib.folder / f"{identity}.nam"):
        lib.update(identity, name=f"before {path.suffix}")
        held = threading.Event()

        def hold(path=path):
            with path.open("rb"):
                held.set()
                time.sleep(0.3)

        holder = threading.Thread(target=hold)
        holder.start()
        held.wait()
        if path.suffix == ".nam":
            lib.remove(identity)
            assert not path.exists()
        else:
            lib.update(identity, name=f"after {path.suffix}")
            assert stored(lib)[identity]["name"] == f"after {path.suffix}"
        holder.join()


@elsewhere
def test_a_held_catalog_is_replaced_and_its_reader_keeps_the_old_one(lib):
    identity, _ = lib.add_data(nam(), "x.nam")
    before = lib.catalog.read_bytes()
    with lib.catalog.open("rb") as catalog, (lib.folder / f"{identity}.nam").open("rb") as capture:
        lib.remove(identity)
        assert (catalog.read(), capture.read()) == (before, nam())
    assert stored(lib) == {} and backup(lib).read_bytes() == before


@on_windows
def test_a_catalog_held_for_long_fails_whole(lib):
    identity, _ = lib.add_data(nam(), "x.nam")
    before = lib.catalog.read_bytes()
    with lib.catalog.open("rb"), pytest.raises(CatalogError):
        lib.remove(identity)
    assert lib.catalog.read_bytes() == before and (lib.folder / f"{identity}.nam").exists()


def test_an_interrupt_after_the_replacement_loses_no_file(lib, monkeypatch):
    real = lib._write

    def interrupted(entries):
        real(entries)
        raise KeyboardInterrupt

    monkeypatch.setattr(lib, "_write", interrupted)
    with pytest.raises(KeyboardInterrupt):
        lib.add_data(nam(), "x.nam")
    (identity,) = stored(lib)
    assert (lib.folder / f"{identity}.nam").exists()


def test_a_new_folder_keeps_the_spelling_of_its_name(tmp_path):
    CaptureLibrary(tmp_path / "NAM Library").add_data(nam(), "x.nam")
    assert [p.name for p in tmp_path.iterdir()] == ["NAM Library"]


# --- adding

def test_add_makes_a_file_and_an_entry(lib, tmp_path):
    source = tmp_path / "My.Amp v1.2.nam"
    source.write_bytes(nam("amp_cab"))
    identity = lib.add(source)
    assert identity == sha(source.read_bytes())
    assert (lib.folder / f"{identity}.nam").read_bytes() == source.read_bytes()
    assert stored(lib) == {identity: {
        "name": "My.Amp v1.2", "irName": "My.Amp v1.2", "gear": "amp-cab", "added": datetime.date.today().isoformat()}}


def test_given_name_type_and_source_win(lib):
    identity, new = lib.add_data(nam("amp"), "x.nam", name="Mine", gear="space", source="https://example.org/1")
    entry = stored(lib)[identity]
    assert new and (entry["name"], entry["gear"], entry["source"]) == ("Mine", "space", "https://example.org/1")


def test_add_with_unknown_type_is_refused(lib):
    with pytest.raises(ValueError):
        lib.add_data(nam(), "x.nam", gear="banjo")
    assert not lib.catalog.exists()


@pytest.mark.parametrize("name, slot", [
    ("a" * 40, "a" * 31), ("b" * 30 + ". tail", "b" * 30), ("name. . ", "name"), ("AC/DC: live?", "AC_DC_ live_"), ("CON", "CON_"),
])
def test_slot_name_rules(lib, name, slot):
    identity, _ = lib.add_data(nam(), "x.nam", name=name)
    assert stored(lib)[identity]["irName"] == slot


@pytest.mark.parametrize("name", ["...", " ", "\t"])
def test_slot_name_is_never_empty(lib, name):
    identity, _ = lib.add_data(nam(), "", name=name)
    assert stored(lib)[identity]["irName"] and stored(lib)[identity]["name"]


def test_same_bytes_make_no_second_entry(lib):
    first = lib.add_data(nam(), "x.nam", name="Mine", gear="pedal", source="https://example.org/1")
    edit_entry(lib, first[0], added="2020-01-02")
    second = lib.add_data(nam(), "y.nam", name="Other", gear="amp", source="https://example.org/2")
    assert (first[1], second) == (True, (first[0], False))
    entry = stored(lib)[first[0]]
    assert (entry["name"], entry["gear"], entry["added"]) == ("Mine", "pedal", "2020-01-02")
    assert entry["source"] == "https://example.org/2"
    lib.add_data(nam(), "y.nam", source="file")
    lib.add_data(nam(), "y.nam")
    assert stored(lib)[first[0]]["source"] == "https://example.org/2"


def test_source_file_gives_way_to_an_address(lib):
    identity, _ = lib.add_data(nam(), "x.nam")
    assert "source" not in stored(lib)[identity]
    for source in ("file", "https://example.org/1"):
        lib.add_data(nam(), "x.nam", source=source)
        assert stored(lib)[identity]["source"] == source


@pytest.mark.parametrize("damage", [lambda p: p.unlink(), lambda p: p.write_bytes(b"half")])
def test_adding_again_repairs_the_kept_file(lib, damage):
    identity, _ = lib.add_data(nam(), "x.nam")
    kept = lib.folder / f"{identity}.nam"
    damage(kept)
    assert lib.add_data(nam(), "x.nam") == (identity, False)
    assert kept.read_bytes() == nam()


def test_attached_original_is_not_added_again(lib):
    _, original = keep_wav(lib)
    before = lib.catalog.read_bytes()
    with pytest.raises(ValueError):
        lib.add_data(nam(salt="original"), "x.nam")
    assert lib.catalog.read_bytes() == before and (lib.folder / f"{original}.nam").exists()


def test_a_wav_is_known_by_its_samples(lib):
    identity, new = lib.add_data(b"RIFF s|tag", "Room.WAV")
    assert (identity, new) == (content_id(b"RIFF s"), True)
    assert (lib.folder / f"{identity}.wav").read_bytes() == b"RIFF s|tag"
    assert stored(lib)[identity]["format"] == ".wav"
    assert lib.add_data(b"RIFF s|other tag", "x.wav") == (identity, False)
    assert (lib.folder / f"{identity}.wav").read_bytes() == b"RIFF s|tag"
    (lib.folder / f"{identity}.wav").write_bytes(b"broken")
    lib.add_data(b"RIFF s", "x.wav")
    assert (lib.folder / f"{identity}.wav").read_bytes() == b"RIFF s"


def test_a_wav_that_cannot_be_identified_is_not_added(lib):
    with pytest.raises(ValueError):
        lib.add_data(b"broken", "x.wav")
    with pytest.raises(ValueError, match="cannot be checked"):
        CaptureLibrary(lib.folder).add_data(b"RIFF s", "x.wav")
    assert not lib.catalog.exists()


@pytest.mark.parametrize("result", ["../outside", "", None, "CON", "A" * 64, "a" * 63, "a" * 64 + "\n"])
def test_an_odd_wav_identity_is_refused(tmp_path, result):
    lib = CaptureLibrary(tmp_path / "library", wav_identity=lambda data: result)
    with pytest.raises(ValueError):
        lib.add_data(b"RIFF s", "x.wav")
    assert not lib.catalog.exists() and not list(tmp_path.rglob("*.wav"))


# --- name and type

def test_rename(lib):
    identity, _ = lib.add_data(nam(), "x.nam")
    lib.update(identity, name="  " + "n" * 250)
    assert stored(lib)[identity]["name"] == "n" * 200
    before = lib.catalog.read_bytes()
    for name in ("", "   ", None):
        lib.update(identity, name=name)
    assert lib.catalog.read_bytes() == before


def test_first_type_is_remembered(lib):
    identity, _ = lib.add_data(nam("amp"), "x.nam")
    lib.update(identity, gear="pedal")
    lib.update(identity, gear="")
    entry = stored(lib)[identity]
    assert (entry["sourceGear"], entry["gearOverride"], entry["gear"]) == ("amp", "", "")


def test_choosing_the_present_type_is_a_choice_too(lib):
    identity, _ = lib.add_data(nam("pedal"), "x.nam")
    lib.update(identity, gear="pedal")
    entry = stored(lib)[identity]
    assert (entry["sourceGear"], entry["gearOverride"], entry["gear"]) == ("pedal", "pedal", "pedal")
    before = backup(lib).read_bytes()
    lib.update(identity, gear="pedal")
    assert backup(lib).read_bytes() == before


def test_update_refusals(lib):
    identity, _ = lib.add_data(nam(), "x.nam")
    before = lib.catalog.read_bytes()
    with pytest.raises(ValueError):
        lib.update(identity, gear="banjo", name="n")
    with pytest.raises(KeyError):
        lib.update("0" * 64, name="n")
    assert lib.catalog.read_bytes() == before


# --- removing

def test_remove_takes_entry_capture_original_and_versions(lib):
    wav, original = keep_wav(lib)
    other, _ = lib.add_data(nam(), "x.nam")
    (lib.folder / f"{wav}.lite.v2.nam").write_bytes(b"v")
    (lib.folder / f"{wav}.lite.wav").write_bytes(b"v")
    (lib.folder / f"{other}.lite.nam").write_bytes(b"v")
    assert lib.remove_many([wav, "0" * 64, wav]) == 1
    assert list(stored(lib)) == [other]
    assert {p.name for p in lib.folder.iterdir() if p.suffix in (".nam", ".wav")} == {f"{other}.nam", f"{other}.lite.nam"}
    lib.remove("0" * 64)
    lib.remove(other)
    assert stored(lib) == {} and not (lib.folder / f"{original}.nam").exists()


def test_entry_goes_before_its_files(lib, monkeypatch):
    identity, _ = lib.add_data(nam(), "x.nam")
    real, seen = lib._write, []

    def watching(entries):
        seen.append((lib.folder / f"{identity}.nam").exists())
        real(entries)

    monkeypatch.setattr(lib, "_write", watching)
    lib.remove(identity)
    assert seen == [True] and not (lib.folder / f"{identity}.nam").exists()


def test_files_another_entry_needs_stay(lib):
    original = nam(salt="shared")
    first, shared = keep_wav(lib, b"RIFF one", original)
    second, _ = keep_wav(lib, b"RIFF two", original)
    lib.remove(first)
    assert (lib.folder / f"{shared}.nam").exists()
    entries = stored(lib)
    entries[shared] = {"name": "itself"}
    put_catalog(lib, entries)
    lib.remove(shared)
    assert (lib.folder / f"{shared}.nam").exists()
    lib.remove(second)
    assert not (lib.folder / f"{shared}.nam").exists()


def test_odd_identities_never_reach_other_files(lib, tmp_path):
    outside = tmp_path / "outside.nam"
    outside.write_bytes(b"mine")
    inside = lib.folder / "catalog.nam"
    put_catalog(lib, {"../outside": {"original": "../outside"}, "catalog": {}, "": {}})
    inside.write_bytes(b"mine")
    assert lib.remove_many(["../outside", "catalog", ""]) == 3
    assert outside.exists() and inside.exists() and lib.catalog.exists()


# --- exporting

def test_export_under_the_capture_name(lib, tmp_path):
    identity, _ = lib.add_data(nam(), "x.nam", name="Lead. ")
    target = lib.export(identity, tmp_path / "out")
    assert target == tmp_path / "out" / "Lead.nam" and target.read_bytes() == nam()
    assert lib.export(identity, tmp_path / "out") == target


def test_export_keeps_long_names_whole(lib, tmp_path):
    names = [f"Same rig with a very long name mic {mic}" for mic in (57, 121)]
    for salt, name in enumerate(names):
        identity, _ = lib.add_data(nam(salt=salt), "x.nam", name=name)
        assert lib.export(identity, tmp_path / "out").name == f"{name}.nam"


@pytest.mark.parametrize("letter", ["n", "\U0001f3b8"])
def test_export_shortens_very_long_names_in_the_middle(lib, tmp_path, letter):
    files = []
    for salt, mic in enumerate((57, 121)):
        identity, _ = lib.add_data(nam(salt=salt), "x.nam", name=f"Start {letter * 300} mic {mic}")
        files.append(lib.export(identity, tmp_path / "out").name)
    for name, mic in zip(files, (57, 121)):
        assert name.startswith("Start ") and name.endswith(f" mic {mic}.nam")
        length, most = (len(name.encode("utf-16-le")) // 2, 150) if WINDOWS else (len(os.fsencode(name)), 255)
        assert most - 30 < length <= most


def test_export_shortens_more_in_a_deep_folder(lib, tmp_path):
    deep = tmp_path / ("d" * (200 - len(str(tmp_path))))
    identity, _ = lib.add_data(nam(), "x.nam", name="n" * 140 + " 57")
    target = lib.export(identity, deep)
    assert target.name.endswith(" 57.nam") and target.read_bytes() == nam()
    assert len(str(target)) < 260 if WINDOWS else target.name == "n" * 140 + " 57.nam"


def test_export_of_a_name_with_broken_text(lib, tmp_path):
    identity, _ = lib.add_data(nam(), "x.nam", name="\ud800 lead")
    target = lib.export(identity, tmp_path)
    assert target.name.endswith(" lead.nam") and target.read_bytes() == nam()


@pytest.mark.parametrize("name, file_name", [
    ("AC/DC: live?", "AC_DC_ live_.nam"), ("CON", "CON_.nam"), ("CON.fusion 57", "CON_.fusion 57.nam"), ("C:\\x", "C__x.nam"),
])
def test_export_cleans_the_name_for_windows(lib, tmp_path, name, file_name):
    identity, _ = lib.add_data(nam(), "x.nam", name=name)
    target = lib.export(identity, tmp_path / "out")
    assert target == tmp_path / "out" / file_name and target.read_bytes() == nam()


def test_export_without_a_name_uses_the_slot_name(lib, tmp_path):
    identity, _ = lib.add_data(nam(), "x.nam")
    edit_entry(lib, identity, name="", irName="Slot")
    assert lib.export(identity, tmp_path).name == "Slot.nam"


def test_export_never_overwrites_a_different_file(lib, tmp_path):
    identity, _ = lib.add_data(nam(), "x.nam")
    (tmp_path / "x.nam").write_bytes(b"the player's")
    target = lib.export(identity, tmp_path)
    assert target.name == "x (2).nam" and target.read_bytes() == nam()
    assert (tmp_path / "x.nam").read_bytes() == b"the player's" and leftovers(tmp_path) == []


@pytest.fixture
def no_hard_links(monkeypatch):
    """A folder such as one on a USB stick. (Windows needs no hard links: nothing changes there.)"""
    def refused(*_, **__):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(capturelibrary.os, "link", refused)


def test_export_without_hard_links_never_overwrites(lib, tmp_path, no_hard_links):
    identity, _ = lib.add_data(nam(), "x.nam")
    out = tmp_path / "out"
    started = time.monotonic()
    assert lib.export(identity, out) == lib.export(identity, out) == out / "x.nam"
    assert time.monotonic() - started < 0.9
    (out / "x.nam").write_bytes(b"the player's")
    assert lib.export(identity, out).name == "x (2).nam"
    assert {p.name: p.read_bytes() for p in out.iterdir()} == {"x.nam": b"the player's", "x (2).nam": nam()}


@elsewhere
def test_a_failed_export_without_hard_links_leaves_no_part(lib, tmp_path, no_hard_links, monkeypatch):
    identity, _ = lib.add_data(nam(), "x.nam")
    real, calls = os.fsync, []

    def full(handle):
        calls.append(handle)
        if len(calls) > 1:
            raise OSError(28, "disk full")
        real(handle)

    monkeypatch.setattr(capturelibrary.os, "fsync", full)
    with pytest.raises(OSError, match="disk full"):
        lib.export(identity, tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())


@elsewhere
def test_export_never_writes_through_a_link(lib, tmp_path):
    identity, _ = lib.add_data(nam(), "x.nam")
    try:
        (tmp_path / "x.nam").symlink_to(tmp_path / "nowhere")
    except OSError:
        pytest.skip("this disk has no links")
    assert lib.export(identity, tmp_path).name == "x (2).nam"
    assert not (tmp_path / "nowhere").exists()


def test_a_name_in_other_letter_case_is_not_lost(lib, tmp_path):
    """Whether "LEAD" and "lead" are one file is up to the folder; either way both captures must be there."""
    targets = []
    for salt, name in enumerate(("LEAD", "lead")):
        identity, _ = lib.add_data(nam(salt=salt), "x.nam", name=name)
        targets.append(lib.export(identity, tmp_path / "out"))
    assert [target.read_bytes() for target in targets] == [nam(salt=0), nam(salt=1)]


def test_export_of_a_kept_wav_and_its_original(lib, tmp_path):
    wav, _ = keep_wav(lib)
    plain, _ = lib.add_data(nam(), "x.nam")
    assert lib.export(wav, tmp_path).name == "Kept.wav"
    original = lib.export(wav, tmp_path, original=True)
    assert original.name == "Kept.nam" and original.read_bytes() == nam(salt="original")
    assert lib.export(plain, tmp_path, original=True).read_bytes() == nam()
    edit_entry(lib, wav, original=None)
    with pytest.raises(ValueError):
        lib.export(wav, tmp_path, original=True)


def test_export_refuses_a_changed_file(lib, tmp_path):
    identity, _ = lib.add_data(nam(), "x.nam")
    (lib.folder / f"{identity}.nam").write_bytes(nam() + b" ")
    with pytest.raises(ValueError):
        lib.export(identity, tmp_path / "out")
    assert not list(tmp_path.glob("out/*"))


@pytest.mark.parametrize("content", [b"RIFF other", b"broken"])
def test_export_refuses_a_changed_wav(lib, tmp_path, content):
    wav, _ = keep_wav(lib)
    (lib.folder / f"{wav}.wav").write_bytes(content)
    with pytest.raises(ValueError):
        lib.export(wav, tmp_path / "out")
    assert not list(tmp_path.glob("out/*"))


def test_export_of_a_wav_needs_the_function_but_its_original_does_not(lib, tmp_path):
    wav, _ = keep_wav(lib)
    plain = CaptureLibrary(lib.folder)
    with pytest.raises(ValueError, match="cannot be checked"):
        plain.export(wav, tmp_path / "out")
    assert not list(tmp_path.glob("out/*"))
    assert plain.export(wav, tmp_path / "out", original=True).read_bytes() == nam(salt="original")
    plain.remove(wav)
    assert not list(lib.folder.glob("*.wav"))


@pytest.mark.parametrize("name", ["../x", "..", ".", "a/../../x", "..\\x", "C:\\..\\x"])
def test_export_refuses_a_name_that_leads_outside(lib, tmp_path, name):
    identity, _ = lib.add_data(nam(), "x.nam")
    edit_entry(lib, identity, name=name)
    with pytest.raises(ValueError):
        lib.export(identity, tmp_path / "out")
    assert not (tmp_path / "x.nam").exists()


def test_export_refuses_odd_identities_and_formats(lib, tmp_path):
    (tmp_path / "secret.nam").write_bytes(b"s")
    identity, _ = lib.add_data(nam(), "x.nam")
    put_catalog(lib, {"../secret": {"irName": "s"}, identity: {"irName": "s", "format": "/../../x"}})
    for bad in ("../secret", identity):
        with pytest.raises(ValueError):
            lib.export(bad, tmp_path / "out")
    with pytest.raises(KeyError):
        lib.export("0" * 64, tmp_path / "out")


# --- subscribers

def test_every_subscriber_is_called_once_for_a_change(lib, tmp_path):
    calls = []
    lib.subscribe(lambda: calls.append("a"))
    stop = lib.subscribe(lambda: calls.append("b"))
    path = tmp_path / "x.nam"
    path.write_bytes(nam())
    identity = lib.add(path)
    assert calls == ["a", "b"]
    stop()
    lib.update(identity, name="n", gear="pedal")
    lib.remove_many([identity])
    assert calls == ["a", "b", "a", "a"]
    lib.remove(identity)
    assert len(calls) == 4


def test_import_of_many_tells_once(lib):
    calls = []
    lib.subscribe(lambda: calls.append(1))
    for salt in range(5):
        lib.add_data(nam(salt=salt), "x.nam", notify=False)
    assert calls == []
    lib.changed()
    assert calls == [1]


def test_a_failing_subscriber_does_not_stop_the_rest(lib):
    calls = []
    lib.subscribe(lambda: 1 / 0)
    lib.subscribe(lambda: calls.append(len(lib._read())))
    lib.add_data(nam(), "x.nam")
    assert calls == [1]


# --- threads and processes

def test_threads_with_their_own_objects_lose_nothing(tmp_path):
    failures = []

    def work(number):
        try:
            own = CaptureLibrary(tmp_path / "library")
            for step in range(8):
                own.add_data(nam(salt=f"{number}-{step}"), "x.nam")
        except Exception as error:
            failures.append(error)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == []
    assert len(CaptureLibrary(tmp_path / "library")._read()) == 48


def run_python(code: str, *arguments: object) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-B", "-c", code, *map(str, arguments)], cwd=Path(capturelibrary.__file__).parent,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_processes_lose_nothing_and_readers_see_whole_catalogs(lib):
    code = ("import sys; from capturelibrary import CaptureLibrary\n"
            "lib = CaptureLibrary(sys.argv[1])\n"
            "for n in range(25): lib.add_data(f'{sys.argv[2]}-{n}'.encode(), 'x.nam')\n")
    workers = [run_python(code, lib.folder, n) for n in range(3)]
    highest = 0
    while any(worker.poll() is None for worker in workers):
        count = len(lib._read(for_write=True))
        assert count >= highest
        highest = count
    for worker in workers:
        assert worker.communicate()[1] == ""
        assert worker.returncode == 0
    assert len(lib._read()) == 75


@pytest.mark.parametrize("links", [True, False])
def test_processes_exporting_the_same_name_lose_nothing(lib, tmp_path, links):
    code = ("import os, sys, capturelibrary\n"
            "def refused(*a, **k): raise PermissionError(1, 'no links')\n"
            "if sys.argv[3] == 'False': os.link = refused\n"
            "lib = capturelibrary.CaptureLibrary(sys.argv[1])\n"
            "print('ready', flush=True); sys.stdin.readline()\n"
            "for identity in sys.argv[4:]: lib.export(identity, sys.argv[2])\n")
    data = [nam(salt=salt) for salt in range(24)]
    identities = [lib.add_data(one, "x.nam", name="Same")[0] for one in data]
    workers = [run_python(code, lib.folder, tmp_path / "out", links, *identities[n::3]) for n in range(3)]
    for worker in workers:
        assert worker.stdout.readline().strip() == "ready"
    for worker in workers:
        worker.stdin.write("\n")
        worker.stdin.flush()
    for worker in workers:
        assert worker.communicate()[1] == ""
    assert sorted(p.read_bytes() for p in (tmp_path / "out").iterdir()) == sorted(data)


HOLDER = ("import sys; from capturelibrary import CaptureLibrary\n"
          "with CaptureLibrary(sys.argv[1]).lock:\n    print('held', flush=True); sys.stdin.readline()\n")


def test_lock_of_another_process_is_respected_and_ends_with_it(lib, monkeypatch):
    holder = run_python(HOLDER, lib.folder)
    try:
        assert holder.stdout.readline().strip() == "held"
        monkeypatch.setattr(capturelibrary, "LOCK_WAIT", 0.3)
        with pytest.raises(CatalogError, match="nothing was changed"):
            lib.add_data(nam(), "x.nam")
        assert not lib.catalog.exists()
    finally:
        holder.kill()
        holder.communicate()
    monkeypatch.setattr(capturelibrary, "LOCK_WAIT", 10)
    lib.add_data(nam(), "x.nam")
    assert len(stored(lib)) == 1


def test_a_program_started_by_the_holder_does_not_keep_the_lock(lib):
    code = HOLDER.replace("    print(", "    import subprocess; child = subprocess.Popen([sys.executable, '-c', "
                          "'import time; time.sleep(20)'], close_fds=False); print(child.pid, flush=True); print(")
    holder = run_python(code, lib.folder)
    child = int(holder.stdout.readline())
    try:
        assert holder.stdout.readline().strip() == "held"
        holder.kill()
        holder.wait()
        lib.add_data(nam(), "x.nam")
    finally:
        os.kill(child, signal.SIGTERM)
        holder.communicate()


@elsewhere
def test_a_lock_file_deleted_by_somebody_does_not_split_the_lock(lib, monkeypatch):
    """Windows does not let a held lock file be deleted; elsewhere a waiting program could end up with the deleted file."""
    holder = run_python(HOLDER, lib.folder)
    assert holder.stdout.readline().strip() == "held"
    waiter = run_python(HOLDER, lib.folder)
    time.sleep(0.5)
    (lib.folder / "catalog.lock").unlink()
    holder.communicate("\n")
    assert waiter.stdout.readline().strip() == "held"
    monkeypatch.setattr(capturelibrary, "LOCK_WAIT", 0.3)
    with pytest.raises(CatalogError):
        lib.add_data(nam(), "x.nam")
    waiter.communicate("\n")


def test_lock_can_be_taken_again_by_its_holder(lib):
    with lib.lock, lib.lock, CaptureLibrary(lib.folder).lock:
        lib.add_data(nam(), "x.nam")
    done = threading.Event()
    threading.Thread(target=lambda: (lib.add_data(nam(salt=1), "y.nam"), done.set())).start()
    assert done.wait(5)
