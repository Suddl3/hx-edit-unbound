"""Favourites in the command page: nothing is written for a name the player did not see, and a move never loses one."""
import json

import pytest
import tone_models
from fakefloor.favourites import made_favourite
from fakefloor.floor import Refusal
from hxhost import catalog as C
from hxhost import favfile
from hxhost.area_favourites import (BAD_NAME, CHANGED, DONE_BY_HALF, LIST_CHANGED, LOST_MEANWHILE, NO_BLOCK, NO_SWITCH, NOT_EMPTY, NOT_FULL,
                                    NOT_KNOWN, NOT_SELECTED, NOT_TAKEN, OTHER_BLOCK, FavouritesArea)
from hxhost.area_clip import NOT_THERE, ClipArea
from hxhost.area_edit import EditArea
from hxhost.floorjobs import FloorJobs
from hxhost.preset import Preset, node_of
from hxhost.protocol import Ed, K, Lib
from made_models import models
from test_area_command import Desk

WRITES = (Lib.FAVOURITE_WRITE, Lib.FAVOURITE_DELETE, Lib.FAVOURITE_RENAME, Ed.SAVE_FAVOURITE)
NAMES = ["A", "B", "C"]


class Choices:
    def __init__(self):
        self.settings = {}

    def put(self, values):
        self.settings.update(values)


class Catalog(list):
    """What stands in it first is the catalog; without one no model is known."""
    forms: dict = {}

    def get(self, number):
        return self[0].get(number) if self else None


class KeptHere:
    """kept.Kept's favourites, in memory."""
    def __init__(self):
        self.copies = []

    def keep_favourite(self, number, name, data):
        self.copies.append((number, name, data))


class FavDesk(Desk):
    def __init__(self):
        self.kept = KeptHere()
        jobs = FloorJobs(None)
        self.models = self.catalog()
        self.choices, edit = Choices(), EditArea()
        clip = ClipArea(edit)
        self.areas = lambda: [edit, clip, FavouritesArea(jobs, self.models, clip, self.choices, self.kept)]
        super().__init__()
        self.fake.favourites = [(name, made_favourite(model, 2 + n)) for n, (name, model) in enumerate(zip(NAMES, (380, 13, 12)))]
        self.fav("read")
        self.fake.requests.clear()

    def catalog(self):
        return Catalog()

    def fav(self, what, **more):
        self.ask("fav", {"what": what, **more})

    def names(self):
        return [name for name, _ in self.fake.favourites]

    def shown(self):
        return self.posts("favourites")[-1]["favourites"]

    def written(self):
        return self.sent(*WRITES)

    def choose(self, kind, *paths, **more):
        self.pages.handle({"type": "action", "page": "workbench", "name": "chosen",
                           "value": {"kind": kind, "id": None, "paths": [str(path) for path in paths], **more}})
        self.rest()

    def block(self):
        grid = Preset.decode(self.fake.buffer).blocks()[0].grid
        self.ask("select", None)
        self.session.ask(lambda: self.session.select(grid))
        self.rest()
        self.fake.requests.clear()
        return grid


@pytest.fixture
def desk():
    made = FavDesk()
    yield made
    made.session.close()


def test_the_list_has_every_favourite_and_reading_writes_nothing(desk):
    assert [e["name"] for e in desk.shown()["list"]] == NAMES and not desk.written()


def test_use_is_one_step_of_undo(desk):
    grid = desk.block()
    before = Preset.decode(desk.fake.buffer).block(grid).model
    desk.fav("use", number=2, name="C")
    assert Preset.decode(desk.fake.buffer).block(grid).model == 12
    assert desk.session.view.undo.can_undo and not desk.written()
    desk.ask("undo")
    assert Preset.decode(desk.fake.buffer).block(grid).model == before and not desk.session.view.undo.can_undo


def test_use_and_save_need_a_block(desk):
    desk.session.ask(lambda: desk.session._know(selected=None))
    desk.rest()
    desk.fav("use", number=0, name="A")
    desk.fav("save", new="X")
    assert desk.said() == [NO_BLOCK, NO_BLOCK] and not desk.written()


def test_a_block_that_plays_something_lent_is_not_saved(desk):
    desk.block()
    desk.session.hooks.no_save.append(lambda: "Stop the preview first.")
    desk.fav("save", new="End")
    assert desk.names() == NAMES and desk.written() == []


def test_save_at_the_end_before_and_over(desk):
    desk.block()
    desk.fav("save", new="End")
    desk.fav("save", new="First", number=0, over="A")
    desk.fav("save", new="Over", number=2, over="B", replace=True)
    assert desk.names() == ["First", "A", "Over", "C", "End"]


def test_what_the_floor_notes_in_a_saved_block_is_known_here(desk, monkeypatch):
    """A Floor writes into the block which favourite it is (key 28): a later write of the whole buffer must not lose it."""
    save, path = desk.session.client.save_favourite, (0, 22, 1)
    desk.block()

    def noted(block, number, *more):
        save(block, number, *more)
        now = Preset.decode(desk.fake.buffer)
        desk.fake.buffer = now.replace(path, node_of({**now.value(path), 28: number})).encode()
    monkeypatch.setattr(desk.session.client, "save_favourite", noted)
    desk.fav("save", new="End")
    desk.until(lambda: desk.session.view.preset.value(path).get(28) == 3)
    assert desk.names()[-1] == "End"


@pytest.mark.parametrize("what, more", [("delete", {}), ("rename", {"new": "Z"}), ("move", {"by": 1}), ("copy", {}),
                                        ("use", {})])
def test_a_name_that_is_no_longer_there_writes_nothing(desk, what, more):
    desk.fav(what, number=1, name="Gone", **more)
    assert desk.said() == [CHANGED] and not desk.written()


def test_rename_and_delete(desk):
    desk.fav("rename", number=1, name="B", new="Bee")
    desk.fav("delete", number=0, name="A")
    assert desk.names() == ["Bee", "C"] and [e["name"] for e in desk.shown()["list"]] == ["Bee", "C"]
    desk.fav("rename", number=0, name="Bee", new="seventeen letters")
    assert desk.said() == [BAD_NAME]


@pytest.mark.parametrize("number, by, after", [(1, -1, ["B", "A", "C"]), (2, -1, ["A", "C", "B"]),
                                               (0, 1, ["B", "A", "C"]), (1, 1, ["A", "C", "B"])])
def test_a_move_inserts_first_and_keeps_the_values(desk, number, by, after):
    held = dict(desk.fake.favourites)
    desk.fav("move", number=number, name=NAMES[number], by=by)
    assert desk.names() == after and dict(desk.fake.favourites) == held and not desk.said()
    assert [cmd for cmd, _ in desk.written()] == [Lib.FAVOURITE_WRITE, Lib.FAVOURITE_DELETE]


def test_a_move_off_the_list_does_nothing(desk):
    desk.fav("move", number=0, name="A", by=-1)
    desk.fav("move", number=2, name="C", by=1)
    assert desk.names() == NAMES and not desk.written()


def test_a_copy_the_floor_did_not_take_keeps_the_old_one(desk):
    desk.fake.serve(2, Lib.FAVOURITE_WRITE, lambda p: 0)
    desk.fav("move", number=1, name="B", by=-1)
    assert desk.names() == NAMES and desk.said() == [NOT_TAKEN]
    assert [cmd for cmd, _ in desk.written()] == [Lib.FAVOURITE_WRITE]


def test_copy_and_paste(desk):
    desk.fav("copy", number=0, name="A")
    desk.fav("paste")
    desk.fav("paste", number=1, over="B", replace=True)
    assert desk.names() == ["A", "A", "C", "A"]
    assert desk.fake.favourites[1][1] == desk.fake.favourites[0][1]


def several(desk, *numbers):
    names = desk.names()
    desk.fav("delete", several=[[n, names[n]] for n in numbers])


def deletes(desk):
    return [params[K.SETTING] for cmd, params in desk.written() if cmd == Lib.FAVOURITE_DELETE]


@pytest.fixture
def five(desk):
    """With two of the same name."""
    desk.fake.favourites = [(name, made_favourite(12, 2 + n)) for n, name in enumerate("ABCBE")]
    desk.fav("read")
    desk.fake.requests.clear()
    return desk


def test_several_are_deleted_and_the_rest_keep_their_order(five):
    left = [five.fake.favourites[n] for n in (0, 1, 4)]
    several(five, 3, 2)
    assert five.fake.favourites == left and deletes(five) == [3, 2] and five.said() == ["2 favourites deleted."]
    assert [e["name"] for e in five.shown()["list"]] == ["A", "B", "E"]


def test_all_are_deleted(five):
    several(five, 0, 1, 2, 3, 4)
    assert five.names() == [] and five.shown()["list"] == [] and five.said() == ["5 favourites deleted."]


@pytest.mark.parametrize("asked", [[[0, "A"], [1, "Gone"]], [[0, "A"], [7, "B"]], [[0, "A"], [0, "A"]], [], [[True, "B"]], [0], "A",
                                   [[-1, "E"]]])
def test_several_of_which_one_is_not_as_shown_deletes_none(five, asked):
    five.fav("delete", several=asked)
    assert five.said() == [CHANGED] and not five.written()


def in_parts(desk):
    desk.fav("delete", several=[[2, "C"], [4, "E"]], more=True)
    assert not desk.written() and not desk.said()
    desk.fav("delete", several=[[0, "A"], [1, "B"]])


def test_a_long_list_comes_in_parts_and_is_one_deletion_with_one_count(five):
    in_parts(five)
    assert five.names() == ["B"] and deletes(five) == [4, 2, 1, 0] and five.said() == ["4 favourites deleted."]


def test_a_failure_in_the_first_part_ends_all_of_it(five):
    once_then(five, refuse)
    in_parts(five)
    assert five.names() == ["A", "B", "C", "B"] and five.said() == [DONE_BY_HALF.format(done=1, asked=4)]


def test_a_part_without_its_end_is_forgotten(five):
    five.fav("delete", several=[[2, "C"]], more=True)
    five.fav("read")
    several(five, 0)
    assert five.names() == ["B", "C", "B", "E"] and five.said() == ["1 favourite deleted."]


def once_then(desk, then):
    """The first delete is done, the next is `then`'s."""
    real, count = desk.fake._librarian[Lib.FAVOURITE_DELETE], []

    def delete(params):
        count.append(params)
        return real(params) if len(count) == 1 else then(params)
    desk.fake.serve(2, Lib.FAVOURITE_DELETE, delete)


def refuse(params):
    raise Refusal(1)


@pytest.mark.parametrize("then", [refuse, lambda params: 0])
def test_a_delete_the_floor_does_not_do_ends_it_and_the_count_is_said(five, then):
    once_then(five, then)
    several(five, 1, 2, 4)
    assert five.names() == ["A", "B", "C", "B"] and deletes(five) == [4, 2]
    assert five.said() == [DONE_BY_HALF.format(done=1, asked=3)]
    assert [e["name"] for e in five.shown()["list"]] == five.names()


def test_a_delete_without_an_answer_counts_if_it_was_done(five):
    real = five.fake._librarian[Lib.FAVOURITE_DELETE]

    def unanswered(params):
        five.fake.never_answer(Lib.FAVOURITE_DELETE)
        return real(params)
    once_then(five, unanswered)
    several(five, 1, 2, 4)
    five.until(lambda: five.said(), 20)
    assert five.names() == ["A", "B"] and five.said() == ["3 favourites deleted."]


def test_a_list_that_cannot_be_read_back_is_no_proof(five):
    once_then(five, lambda params: five.fake.never_answer(Lib.FAVOURITES) or 0)
    several(five, 1, 2, 4)
    five.until(lambda: five.said(), 20)
    assert five.names() == ["A", "B", "C", "B"] and five.said() == [LOST_MEANWHILE.format(done=1, asked=3)]


def test_a_change_at_the_unit_meanwhile_ends_it(five):
    once_then(five, lambda params: five.fake.favourites.pop(0) and 0)
    several(five, 1, 2, 4)
    assert five.names() == ["B", "C", "B"] and five.said() == [LIST_CHANGED.format(done=1, asked=3)]


def test_a_lost_link_is_said_when_the_list_is_there_again(five):
    once_then(five, lambda params: five.fake.lose_link())
    five.pages.handle({"type": "action", "page": "command", "name": "fav",
                       "value": {"what": "delete", "several": [[1, "B"], [2, "C"], [4, "E"]]}})
    five.until(lambda: any("at least" in text for text in five.said()), 8)
    assert five.names() == ["A", "B", "C", "B"]
    assert five.said()[-1] == LOST_MEANWHILE.format(done=1, asked=3) and [e["name"] for e in five.shown()["list"]] == five.names()


def test_a_change_at_the_unit_is_shown(desk):
    desk.fake.favourite_commands.foot_rename(0, "Unit")
    desk.until(lambda: desk.shown()["list"][0]["name"] == "Unit")


def test_export_and_import_add_at_the_end(desk, tmp_path):
    path = tmp_path / "f.json"
    desk.choose("exportFavourites", path)
    desk.choose("importFavourites", path)
    assert desk.names() == NAMES * 2
    assert desk.fake.favourites[3:] == desk.fake.favourites[:3]


def test_a_file_that_is_not_ours_adds_nothing(desk, tmp_path):
    path = tmp_path / "f.json"
    for data in (b"{}", b"nonsense", favfile.write([])):
        path.write_bytes(data)
        desk.choose("importFavourites", path)
    assert desk.names() == NAMES and not desk.written() and len(desk.said()) == 3


def test_a_file_with_one_bad_name_adds_nothing(desk, tmp_path):
    path = tmp_path / "f.json"
    desk.choose("exportFavourites", path)
    path.write_bytes(path.read_bytes().replace(b'"B"', b'"much too long a name"'))
    before = len(desk.said())
    desk.choose("importFavourites", path)
    assert desk.names() == NAMES and not desk.written()
    assert [BAD_NAME in text and "much too long" in text for text in desk.said()[before:]] == [True]


def test_a_save_after_another_preset_was_loaded_stores_nothing(desk):
    """The question was opened for a block of the preset before; the same place holds a block there too."""
    desk.block()
    block = desk.shown()["block"]
    desk.fake.foot_preset(0, 1)
    desk.until(lambda: desk.session.view.place.number == 1)
    desk.block()
    desk.fav("save", new="Mine", block=block, number=1, over="B", replace=True)
    assert desk.names() == NAMES and not desk.written() and desk.said() == [OTHER_BLOCK]


# ------------------------------------------------------------------------------------------------- HX Edit's files

class RealDesk(FavDesk):
    """With models that HX Edit's form can name."""

    def catalog(self):
        return tone_models.catalog()


@pytest.fixture
def known():
    made = RealDesk()
    yield made
    made.session.close()


def test_the_list_says_which_favourite_is_the_stereo_form_of_a_model_with_both(desk):
    both = [tone_models.model(n, "SYN_Hall" + end, (), (), kind=8, base="SYN_Hall", stereo=end == "Stereo") for n, end in ((380, "Stereo"), (13, "Mono"))]
    only = tone_models.model(12, "SYN_Wide", (), (), kind=8, stereo=True)
    desk.models.append(C.Catalog({m.id: m for m in (*both, only)}, [], {}))
    desk.models.forms = desk.models[0].forms
    desk.fav("read")
    assert [(f["symbol"], f["form"]) for f in desk.shown()["list"]] == [("SYN_Hall", "stereo"), ("SYN_Hall", ""), ("SYN_Wide", "")]


def fav_file(folder, name, symbol):
    path = folder / f"{name}.fav"
    path.write_bytes(favfile.write_one({"favorite": {"slot0": {"@model": symbol}}, "meta": {"name": name}}))
    return path


def test_several_fav_files_are_added_and_the_bad_one_is_named(known, tmp_path):
    (tmp_path / "bad.fav").write_bytes(b"nonsense")
    known.choose("importFavourites", fav_file(tmp_path, "One", "SYN_One"), fav_file(tmp_path, "Gone", "SYN_Gone"), tmp_path / "bad.fav",
                 fav_file(tmp_path, "Two", "SYN_Two"))
    assert known.names() == [*NAMES, "One", "Two"]
    said = known.said()[-1]
    assert said.startswith("2 favourites added at the end.") and "\u201cGone\u201d is left out" in said and "bad.fav" in said
    assert known.fake.favourites[3][1][K.BODY][K.ENTRY][K.MODEL] == 12


def test_more_than_the_floor_holds_adds_nothing(known, tmp_path):
    known.fake.favourites = [("A", made_favourite(12))] * (favfile.MOST - 1)
    known.choose("importFavourites", fav_file(tmp_path, "One", "SYN_One"), fav_file(tmp_path, "Two", "SYN_Two"))
    assert not known.written() and "128" in known.said()[-1]


def test_one_goes_out_and_in_again(known, tmp_path):
    path = tmp_path / "Mine.fav"
    known.choose("exportFavourite", path, picked=[[1, "B"]])
    data = json.loads(path.read_bytes())
    assert data["schema"] == "L6ModelFavorite" and data["data"]["meta"]["name"] == "B"
    known.choose("importFavourites", path)
    assert known.fake.favourites[3] == known.fake.favourites[1]


def test_several_go_into_a_folder_and_replace_no_file(known, tmp_path):
    (tmp_path / "A.fav").write_bytes(b"mine")
    known.choose("favExport", tmp_path, picked=[[0, "A"], [2, "C"]])
    assert sorted(path.name for path in tmp_path.iterdir()) == ["A 2.fav", "A.fav", "C.fav"] and (tmp_path / "A.fav").read_bytes() == b"mine"
    known.choose("favExport", tmp_path, picked=[[0, "Gone"]])
    assert known.said()[-1] == CHANGED and len(list(tmp_path.iterdir())) == 3


# ------------------------------------------------------------------------------------------------- into an empty place

def kept_block(symbol, on=True, value=0.75):
    """A favourite of one of the desk's own models."""
    catalog = models()
    body = catalog.body(catalog.find(symbol).id)[20]
    values = {**body[11], 4: [value, *body[11][4][1:]]}
    return {K.TYPE: 6, K.BODY: {**body, 10: on, 11: values}}


def blocks(desk):
    return {b.grid: (b.model, b.enabled, b.values) for b in Preset.decode(desk.fake.buffer).blocks()}


@pytest.fixture
def placed(desk):
    desk.fake.favourites = [("On", kept_block("Two")), ("Off", kept_block("Four", on=False)), ("Odd", made_favourite(9999)), ("Full", kept_block("HD2_AmpNAMA2Full"))]
    desk.fav("read")
    desk.fake.requests.clear()
    return desk


@pytest.mark.parametrize("number, name", [(0, "On"), (1, "Off")])
def test_a_favourite_goes_into_an_empty_place_with_its_values_and_bypass(placed, number, name):
    before = blocks(placed)
    kept = placed.fake.favourites[number][1][K.BODY]
    placed.fav("add", number=number, name=name, at={"dsp": 0, "lane": 0, "place": 6})
    now = blocks(placed)
    assert now.pop(7) == (kept[24][25], kept[10], pytest.approx(kept[11][4])) and now == before and not placed.written() and not placed.said()
    placed.ask("undo")
    assert blocks(placed) == before and not placed.session.view.undo.can_undo


def test_between_two_blocks_the_others_make_room(placed):
    before = blocks(placed)
    first = min(before)
    placed.fav("add", number=0, name="On", at={"dsp": 0, "lane": 0, "place": first - 1, "insert": True})
    now = blocks(placed)
    assert now[first][0] == placed.fake.favourites[0][1][K.BODY][24][25] and len(now) == len(before) + 1
    placed.ask("undo")
    assert blocks(placed) == before


def test_what_cannot_go_there_changes_nothing(placed):
    before, taken = blocks(placed), min(blocks(placed)) - 1
    for number, name, at, word in ((0, "On", {"dsp": 0, "lane": 0, "place": taken}, NOT_EMPTY), (0, "On", None, NOT_THERE), (0, "Gone", {}, CHANGED),
                                   (2, "Odd", {"dsp": 0, "lane": 0, "place": 6}, NOT_KNOWN), (3, "Full", {"dsp": 0, "lane": 0, "place": 6}, NOT_FULL)):
        placed.fav("add", number=number, name=name, at=at)
        assert placed.said()[-1] == word
    assert blocks(placed) == before and not placed.session.view.undo.can_undo


def test_a_footswitch_the_floor_kept_is_told(placed, monkeypatch):
    client = placed.session.client
    read = client.read_favourite
    monkeypatch.setattr(client, "read_favourite", lambda number: {**read(number), favfile.SWITCH[0]: {1: 2}})
    placed.fav("add", number=0, name="On", at={"dsp": 0, "lane": 0, "place": 6})
    assert placed.said() == [NO_SWITCH] and 7 in blocks(placed)


def test_use_from_the_model_list_is_on_the_block_it_showed(placed):
    grid = placed.block()
    id = placed.session.view.ids.name_at(grid)
    placed.fav("use", number=0, name="On", at={"dsp": 0, "id": "block99"})
    assert placed.said() == [NOT_SELECTED] and not placed.session.view.undo.can_undo
    placed.fav("use", number=0, name="On", at={"dsp": 0, "id": id})
    assert blocks(placed)[grid][0] == placed.fake.favourites[0][1][K.BODY][24][25]


def test_the_empty_place_selected_at_the_floor_is_shown(desk):
    desk.session.ask(lambda: desk.session._know(selected=7))
    desk.rest()
    assert desk.shown()["place"] == {"dsp": 0, "lane": 0, "place": 6} and desk.shown()["block"] is None
    desk.block()
    assert desk.shown()["place"] is None and desk.shown()["block"]


def test_the_order_of_the_list_is_kept_on_this_pc(desk):
    assert desk.shown()["by"] == "device"
    desk.fav("sort", by="name")
    assert desk.shown()["by"] == "name" and desk.choices.settings == {"favouritesBy": "name"} and not desk.fake.requests
    desk.fav("sort", by="other")
    assert desk.shown()["by"] == "name"


def test_the_workbench_is_told_too(desk):
    desk.pages.handle({"type": "ready", "page": "workbench"})
    desk.fav("read")
    got = [line["message"] for line in desk.lines if line.get("page") == "workbench"]
    assert [m["favourites"]["list"][0]["name"] for m in got if m["type"] == "favourites"][-1] == "A"
    assert [m["state"]["canFavourites"] for m in got if m["type"] == "state"][-1] is True
