"""Tests for namcatalog on made-up data files of HX Edit's form, and one on a real folder if HX_EDIT_DIR names it."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import real_data
from made_catalog import BYPASS, POLARITY, SIX_KNOBS, SLOT, SWITCH, folder, symbol_item, with_nul, without_nul  # noqa: F401  (folder: a fixture)
from hxfiles import DEFINITIONS_FILE, PICKER_FILE, pack, read_packed, write_packed
from namcatalog import patch_catalog

CONTROLS = ["Index", "Drive", "Bass", "Mid", "Treble", "Presence", "ChVol", "Polarity"]
NAMES = {
    "HD2_AmpNAMLite": "NAM A2 Lite",
    "HD2_AmpNAMLite16": "NAM Lite 16",
    "HD2_AmpNAMLite14": "NAM Lite 14",
    "HD2_AmpNAMPedal": "NAM Pedal",
    "HD2_AmpNAMA2Full": "NAM A2 Full",
    "HD2_AmpNAMEngine": "NAM Engine",
}
NUMBERS = dict(zip(NAMES, (380, 516, 572, 768, 383, 517)))
EVERYTHING = {"lite16_load": 40, "lite14_load": 38.5, "full_load": 80.0, "engine_load": 0.5}


def contents(folder: Path) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in folder.iterdir()}


def new_definitions(folder: Path) -> dict[str, dict]:
    models = without_nul(read_packed(folder / DEFINITIONS_FILE))
    return {model["symbolicID"]: model for model in models if model["symbolicID"] in NAMES}


def amp_folders(folder: Path) -> list[dict]:
    categories = without_nul(read_packed(folder / PICKER_FILE))["categories"]
    return next(category["subcategories"] for category in categories if category["name"] == "Amp")


def model_control(folder: Path, symbol: str) -> dict:
    return new_definitions(folder)[symbol]["params"][0]


def test_lite_alone_by_default(folder):
    patch_catalog(folder, False, False)
    assert list(new_definitions(folder)) == ["HD2_AmpNAMLite"]
    assert [model["id"] for model in amp_folders(folder)[-1]["models"]] == ["HD2_AmpNAMLite"]


def test_all_blocks_in_the_order_of_the_picker(folder):
    patch_catalog(folder, False, True, **EVERYTHING)
    assert {symbol: model["name"] for symbol, model in new_definitions(folder).items()} == NAMES
    names = [folder_["name"] for folder_ in amp_folders(folder)]
    assert names == ["Guitar", "Bass", "NAM"]
    assert [(model["id"], model["name"]) for model in amp_folders(folder)[-1]["models"]] == list(NAMES.items())


def test_loads(folder):
    patch_catalog(folder, False, True, **EVERYTHING)
    assert [model["load"] for model in new_definitions(folder).values()] == [36.0, 40.0, 38.5, 7.5, 80.0, 0.5]
    assert all(isinstance(model["load"], float) for model in new_definitions(folder).values())


def test_given_loads_replace_those_of_the_table(folder):
    patch_catalog(folder, False, True, nam_load=30.5, pedal_load=6.25)
    assert [model["load"] for model in new_definitions(folder).values()] == [30.5, 6.25]


def test_a_pedal_load_alone_does_not_add_the_pedal(folder):
    patch_catalog(folder, False, False, pedal_load=6.0)
    assert "HD2_AmpNAMPedal" not in new_definitions(folder)


def test_controls_have_the_look_of_the_guitar_amps_knobs(folder):
    patch_catalog(folder, False, False)
    model, *knobs, polarity, switch, bypass = new_definitions(folder)["HD2_AmpNAMLite"]["params"]
    assert [knob["symbolicID"] for knob in knobs] == CONTROLS[1:7]
    expected = [{key: value for key, value in knob.items() if key != "assign"} | {"default": 0.5} for knob in SIX_KNOBS]
    expected[0]["name"] = "Input"
    assert knobs == expected
    assert (polarity, switch, bypass) == (POLARITY, SWITCH, BYPASS)
    assert model == {**SLOT, "name": "Model"}


def test_blocks_are_guitar_amps_without_a_cab_on_lt_and_floor(folder):
    patch_catalog(folder, False, True, **EVERYTHING)
    for model in new_definitions(folder).values():
        assert model["category"] == 70
        assert not {"cablink", "ircablink"} & set(model)
        assert model["devices"] == [{"version": "0x03800000", "id": 0x00210004}, {"version": "0x03800000", "id": 0x00210001}]


@pytest.mark.parametrize(("stores", "stored"), [
    ({}, {"HD2_AmpNAMA2Full"}),
    ({"pedal_store": True}, {"HD2_AmpNAMA2Full", "HD2_AmpNAMPedal"}),
    ({"lite_store": True}, {"HD2_AmpNAMA2Full", "HD2_AmpNAMPedal", "HD2_AmpNAMLite", "HD2_AmpNAMLite16", "HD2_AmpNAMLite14"}),
])
def test_model_control_is_a_slot_or_a_plain_number(folder, stores, stored):
    patch_catalog(folder, False, True, **EVERYTHING, **stores)
    for symbol in NAMES.keys() - {"HD2_AmpNAMEngine"}:
        control = model_control(folder, symbol)
        assert control["displayType"] == ("integer_slider" if symbol in stored else "slot_list")
        assert (control["min"], control["max"], control["default"]) == (2, 99, 3)


def test_engine_has_the_model_control_alone(folder):
    patch_catalog(folder, False, False, full_load=80.0, engine_load=1.0)
    model, *rest = new_definitions(folder)["HD2_AmpNAMEngine"]["params"]
    assert rest == [SWITCH, BYPASS]
    assert model == {**SLOT, "name": "Model", "min": 3, "max": 5, "default": 4, "displayType": "integer_slider"}
    entry = amp_folders(folder)[-1]["models"][-1]
    assert entry["params"] == [{"Index": "Model"}]


def test_picker_entry_names_only_the_controls_shown_under_another_name(folder):
    patch_catalog(folder, False, False)
    nam = amp_folders(folder)[-1]
    assert nam["id"] == 3  # one more than the highest in its category; other categories have higher ones
    assert nam["models"] == [{
        "name": "NAM A2 Lite",
        "params": [{"Index": "Model"}, {"Drive": "Input"}, {"Bass": "Low"}, {"Mid": "Middle"}, {"Treble": "High"},
                   {"Presence": "Air"}, {"ChVol": "Loudness"}, {"Polarity": "Phase"}],
        "id": "HD2_AmpNAMLite",
        "image": "T_AmpA.png",
    }]


def test_blocks_have_the_picture_of_line_6_clarity_even_if_it_was_renamed(folder):
    picker = read_packed(folder / PICKER_FILE)
    amps = next(category for category in picker["categories\0"] if category["name\0"] == "Amp\0")["subcategories\0"]
    amps[0]["models\0"].append(with_nul({"name": "Other Name", "params": [], "id": "HD2_AmpLine6Clarity", "image": "clear.png"}))
    write_packed(folder / PICKER_FILE, picker)
    patch_catalog(folder, False, True, **EVERYTHING)
    assert [model["image"] for model in amp_folders(folder)[-1]["models"]] == ["clear.png"] * len(NAMES)


def test_symbol_list_has_the_blocks_at_their_numbers_and_is_otherwise_the_same(folder):
    items = (folder / "Helix.sym").read_text(encoding="utf-8")[2:-3].split(",\n\t{")
    patch_catalog(folder, False, True, **EVERYTHING)
    for symbol, number in NUMBERS.items():
        items[number] = symbol_item(symbol, ["Index"] if symbol == "HD2_AmpNAMEngine" else CONTROLS).removeprefix("\t{")
    assert (folder / "Helix.sym").read_bytes() == ("[\n" + ",\n\t{".join(items) + "\n]\n").encode()


def check_rest_is_unchanged(folder: Path, before: dict[str, bytes]) -> None:
    """Take the new models out again; what is left must be the bytes of the original files."""
    definitions = read_packed(folder / DEFINITIONS_FILE)
    picker = read_packed(folder / PICKER_FILE)
    added = len(new_definitions(folder))
    assert pack(definitions[:-added]) == before[DEFINITIONS_FILE]
    next(category for category in picker["categories\0"] if category["name\0"] == "Amp\0")["subcategories\0"].pop()
    assert pack(picker) == before[PICKER_FILE]


def test_everything_else_is_byte_for_byte_the_same(folder):
    before = contents(folder)
    patch_catalog(folder, False, True, **EVERYTHING)
    check_rest_is_unchanged(folder, before)


def check_refused(folder: Path, *arguments, match: str, **options) -> None:
    before = contents(folder)
    with pytest.raises(ValueError, match=match):
        patch_catalog(folder, *arguments, **options)
    assert contents(folder) == before


@pytest.mark.parametrize("symbol", ["T_AmpA", "T_FuzzMono"])
@pytest.mark.parametrize("number", [380, 768])
def test_another_kind_of_model_at_a_number_is_refused(folder, symbol, number):
    symbols = json.loads((folder / "Helix.sym").read_text(encoding="utf-8"))
    symbols[number]["symbol"] = symbol
    (folder / "Helix.sym").write_text(json.dumps(symbols), encoding="utf-8")
    check_refused(folder, False, True, match=str(number))


def test_a_list_that_is_too_short_is_refused(folder):
    (folder / "Helix.sym").write_text(json.dumps([{"symbol": "T_Unknown", "parameters": []}] * 500), encoding="utf-8")
    check_refused(folder, False, True, match="516|768")


def test_a_folder_that_was_patched_before_is_refused(folder):
    patch_catalog(folder, False, False)
    check_refused(folder, False, False, match="380")


@pytest.mark.parametrize("options", [{"full_load": 80.0}, {"engine_load": 1.0}])
def test_full_and_engine_only_together(folder, options):
    check_refused(folder, False, False, match="together", **options)


def test_layers_are_not_supported(folder):
    check_refused(folder, True, False, match="layers")


def test_an_amp_with_all_knobs_is_needed(folder):
    definitions = read_packed(folder / DEFINITIONS_FILE)
    definitions[1]["params\0"] = []
    write_packed(folder / DEFINITIONS_FILE, definitions)
    check_refused(folder, False, False, match="amp")


def test_a_copy_of_the_real_folder(tmp_path):
    for name in ("Helix.sym", DEFINITIONS_FILE, PICKER_FILE):
        shutil.copy(real_data.path_of("HX_EDIT_DIR") / "res" / name, tmp_path)
    before = contents(tmp_path)
    old_symbols = json.loads(before["Helix.sym"])
    patch_catalog(tmp_path, False, True, **EVERYTHING)
    check_rest_is_unchanged(tmp_path, before)
    symbols = json.loads((tmp_path / "Helix.sym").read_bytes())
    for symbol, number in NUMBERS.items():
        assert symbols[number]["symbol"] == symbol
        symbols[number] = old_symbols[number]
    assert symbols == old_symbols
