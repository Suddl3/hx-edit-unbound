"""A preset, an IR or a favourite dragged out of the window: the host makes the export's own file in a folder of the app's and
then says `dragMade`."""
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
import settings_rig
import test_area_files as F
import test_area_favourites as V
from hxhost import hxfiles, irfile
from test_area_files import places, rig                     # noqa: F401  (rig: the fixture)
from test_area_favourites import known                      # noqa: F401
from test_area_library import rigs                          # noqa: F401


@pytest.fixture(autouse=True)
def one_time(monkeypatch):
    """A file says in which second it was made: here all in the same one."""
    monkeypatch.setattr(hxfiles, "time", SimpleNamespace(time=lambda: 1_766_000_000.0))


def made(lines):
    return [line["id"] for line in list(lines) if line.get("type") == "dragMade"]


def drag(rig, kind, path, **more):
    before = len(made(rig.out.lines))
    rig.ask("chosen", {"kind": kind, "id": f"drag:{before}", "paths": [str(path)], **more})
    rig.until(lambda: len(made(rig.out.lines)) > before, 10)
    assert made(rig.out.lines)[-1] == f"drag:{before}"


def folder(rig, name):
    path = rig.folder / name
    path.mkdir()
    return path


def test_one_preset_is_the_file_its_export_makes_and_no_word_says_exported(rig):
    exported, dragged = rig.folder / "a.hlx", folder(rig, "out") / "a.hlx"
    rig.pick("exportStored", exported, places=places((1, 2)))
    before = len(rig.posts("notice"))
    drag(rig, "dragPreset", dragged, places=places((1, 2)))
    assert dragged.read_bytes() == exported.read_bytes()
    assert len(rig.posts("notice")) == before and not rig.written()


def test_several_presets_go_under_the_names_of_the_folder_export(rig):
    exported, dragged = folder(rig, "exported"), folder(rig, "dragged")
    picked = places((0, 1), (1, 2))
    rig.pick("exportSeveral", exported, places=picked)
    drag(rig, "dragPreset", dragged, places=picked)
    assert [p.name for p in sorted(dragged.iterdir())] == ["001 Made 0-1.hlx", "002 Made 1-2.hlx"]
    assert all(p.read_bytes() == (exported / p.name).read_bytes() for p in dragged.iterdir())


def test_an_empty_place_makes_no_file_and_is_said(rig):
    out = folder(rig, "out")
    before = len(rig.posts("notice"))
    drag(rig, "dragPreset", out / "New Preset.hlx", places=places((1, 90)))
    rig.until(lambda: len(rig.posts("notice")) > before)
    assert not list(out.iterdir()) and "empty" in rig.posts("notice")[-1]["text"]


def test_while_another_file_job_runs_nothing_is_said_and_no_file_made(rig):
    out = folder(rig, "out")
    before = len(rig.posts("notice"))
    with rig.files._running:
        drag(rig, "dragPreset", out / "a.hlx", places=places((0, 1)))
    assert not list(out.iterdir()) and len(rig.posts("notice")) == before


def test_no_stored_preset_is_read_while_the_floor_settles(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_rig, "FAST", replace(settings_rig.FAST, settle=0.8))
    rig = F.Rig(tmp_path)
    try:
        time.sleep(1.0)
        rig.files.session.client._stirred_at = began = time.monotonic()      # (a load or a changed setting, just now)
        drag(rig, "dragPreset", folder(rig, "out") / "a.hlx", places=places((0, 1)))
        assert time.monotonic() - began >= 0.8 and (tmp_path / "out" / "a.hlx").exists()
    finally:
        rig.end()


def test_favourites_are_the_files_their_export_makes(known, tmp_path):
    exported, one, several = tmp_path / "B.fav", tmp_path / "one", tmp_path / "several"
    one.mkdir(), several.mkdir()
    known.choose("exportFavourite", exported, picked=[[1, "B"]])
    lists = len(known.posts("favourites"))
    known.choose("dragFav", one / "B.fav", picked=[[1, "B"]])
    known.until(lambda: made(known.lines))
    assert (one / "B.fav").read_bytes() == exported.read_bytes() and len(known.posts("favourites")) == lists
    known.choose("dragFav", several, picked=[[0, "A"], [2, "C"]])
    known.until(lambda: len(made(known.lines)) == 2)
    assert sorted(p.name for p in several.iterdir()) == ["A.fav", "C.fav"] and not known.written()


def test_a_favourite_that_is_another_by_now_makes_no_file(known, tmp_path):
    known.choose("dragFav", tmp_path / "Gone.fav", picked=[[1, "Gone"]])
    known.until(lambda: made(known.lines))
    assert not list(tmp_path.glob("*.fav")) and known.said()[-1] == V.CHANGED


def test_irs_are_the_files_their_export_makes(rigs, tmp_path):
    rig = rigs(irs={0: ("Room", b"\x01" * irfile.BYTES), 4: ("Hall", b"\x02" * irfile.BYTES)})
    rig.listed()
    exported, dragged = tmp_path / "exported", tmp_path / "dragged"
    exported.mkdir(), dragged.mkdir()
    rig.ask("chosen", {"kind": "irExport", "slots": [1, 5], "paths": [str(exported)]})
    rig.until(lambda: any("exported" in text for text in rig.notices()))
    said = len(rig.notices())
    rig.ask("chosen", {"kind": "dragIr", "id": "drag:1", "slots": [1, 5], "paths": [str(dragged)]})
    rig.until(lambda: made(rig.lines) == ["drag:1"])
    assert sorted(p.name for p in dragged.iterdir()) == ["Hall.wav", "Room.wav"] and len(rig.notices()) == said
    assert all(p.read_bytes() == (exported / p.name).read_bytes() for p in dragged.iterdir())
