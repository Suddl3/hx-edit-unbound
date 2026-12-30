"""Tests for modelnames: made-up name lists and made-up data files of HX Edit's form."""
from __future__ import annotations

import pytest

from made_catalog import folder, with_nul, without_nul  # noqa: F401  (folder: a fixture)
from hxfiles import DEFINITIONS_FILE, PICKER_FILE, pack, read_packed, write_packed
from modelnames import read_custom_names, read_names, rename_stock_models


@pytest.fixture(autouse=True)
def no_player_file(monkeypatch):
    monkeypatch.delenv("HX_EDIT_NAM_NAMES", raising=False)


def write_list(path, text, encoding="utf-8"):
    path.write_bytes(text.encode(encoding))
    return path


def test_names_are_read_with_a_nul_at_the_end(tmp_path):
    names = write_list(tmp_path / "n.csv", "note,real_name,internal\r\nx,Grün 50,X_Green\r\n")
    assert read_names(names) == {"X_Green\0": "Grün 50\0"}


def test_a_row_for_one_form_is_given_for_the_shared_model_too(tmp_path):
    names = write_list(tmp_path / "n.csv", "internal,real_name\nX_AMono,A\nX_BStereo,Form\nX_B,Shared\n")
    assert read_names(names) == {"X_AMono\0": "A\0", "X_A\0": "A\0", "X_BStereo\0": "Form\0", "X_B\0": "Shared\0"}


def test_byte_order_mark_is_accepted(tmp_path):
    assert read_names(write_list(tmp_path / "n.csv", "internal,real_name\nX_A,A\n", "utf-8-sig")) == {"X_A\0": "A\0"}


def test_rows_with_an_empty_value_are_skipped(tmp_path):
    names = write_list(tmp_path / "n.csv", "internal,real_name\nX_A,\n,B\nX_C\nX_D,  \n\nX_E,E\n")
    assert read_names(names) == {"X_E\0": "E\0"}


def test_file_that_is_not_there_means_no_names(tmp_path):
    assert read_names(tmp_path / "none.csv") == {}


@pytest.mark.parametrize("text", ["internal,other\nX_A,A\n", "real_name\nA\n", ""])
def test_missing_column_is_an_error(tmp_path, text):
    with pytest.raises(ValueError, match="column"):
        read_names(write_list(tmp_path / "n.csv", text))


@pytest.mark.parametrize("row", ["X_\0B,B", "X_B,B\0"])
def test_nul_in_a_value_is_an_error_that_names_the_line(tmp_path, row):
    with pytest.raises(ValueError, match="line 3"):
        read_names(write_list(tmp_path / "n.csv", f"internal,real_name\nX_A,A\n{row}\n"))


def test_player_file_from_the_environment_goes_before_the_default(tmp_path, monkeypatch):
    default = write_list(tmp_path / "default.csv", "internal,real_name\nX_A,Default\n")
    assert read_custom_names(default) == {"X_A\0": "Default\0"}
    own = write_list(tmp_path / "own.csv", "internal,real_name\nX_A,Own\n")
    monkeypatch.setenv("HX_EDIT_NAM_NAMES", str(own))
    assert read_custom_names(default) == {"X_A\0": "Own\0"}


def test_player_row_for_one_form_wins_over_the_programs_row_for_both(tmp_path):
    program = {"X_Fuzz\0": "Program\0"}
    own = write_list(tmp_path / "own.csv", "internal,real_name\nX_FuzzMono,Own\n")
    assert (program | read_custom_names(own))["X_Fuzz\0"] == "Own\0"


def definitions(folder):
    return without_nul(read_packed(folder / DEFINITIONS_FILE))


def picker(folder):
    return without_nul(read_packed(folder / PICKER_FILE))


def test_a_model_gets_its_name_in_both_files_and_nothing_else_changes(folder):
    before = definitions(folder), picker(folder)
    assert rename_stock_models(folder, {"T_AmpA\0": "Real Amp\0"}) == {"T_AmpA\0": "Amp A\0"}
    before[0][1]["name"] = "Real Amp"
    before[1]["categories"][2]["subcategories"][0]["models"][1]["name"] = "Real Amp"
    assert (folder / DEFINITIONS_FILE).read_bytes() == pack(with_nul(before[0]))
    assert (folder / PICKER_FILE).read_bytes() == pack(with_nul(before[1]))


def test_every_place_in_the_picker_is_renamed_and_its_last_name_returned(folder):
    assert rename_stock_models(folder, {"T_Fuzz\0": "Real\0"}) == {"T_Fuzz\0": "Wide Fuzz\0"}
    mono, stereo = (place["models"] for place in picker(folder)["categories"][1]["subcategories"])
    assert mono[0]["name"] == stereo[1]["name"] == "Real"
    assert stereo[0] == {"use_subcategory": 4, "id": "T_Fuzz"}


def test_a_definition_without_a_name_gets_none(folder):
    unchanged = (folder / DEFINITIONS_FILE).read_bytes()
    assert rename_stock_models(folder, {"T_Nameless\0": "Real\0"}) == {"T_Nameless\0": "Shown Only\0"}
    assert (folder / DEFINITIONS_FILE).read_bytes() == unchanged
    assert picker(folder)["categories"][0]["models"][1]["name"] == "Real"


def test_a_model_only_in_the_definitions_returns_that_name(folder):
    assert rename_stock_models(folder, {"T_Foreign\0": "Real\0"}) == {"T_Foreign\0": "Foreign\0"}


@pytest.mark.parametrize("form", ["Mono", "Stereo"])
def test_a_row_for_one_form_names_the_shared_model(folder, form):
    assert rename_stock_models(folder, {f"T_Fuzz{form}\0": "Real\0"}) == {"T_Fuzz\0": "Wide Fuzz\0"}
    assert definitions(folder)[5]["name"] == "Real"


def test_the_shared_models_own_row_goes_before_that_of_a_form(folder):
    rename_stock_models(folder, {"T_FuzzMono\0": "Form\0", "T_Fuzz\0": "Shared\0"})
    assert definitions(folder)[5]["name"] == "Shared"


@pytest.mark.parametrize("names", [{}, {"T_Unheard\0": "Real\0"}, {"T_AmpA\0": "Amp A\0"}])
def test_nothing_to_rename_leaves_the_files_alone(folder, names):
    before = {file.name: file.read_bytes() for file in folder.iterdir()}
    assert rename_stock_models(folder, names) == {}
    assert {file.name: file.read_bytes() for file in folder.iterdir()} == before


@pytest.mark.parametrize("form", ["", "Mono"])
def test_the_programs_own_lite_block_keeps_its_name(folder, form):
    changed = definitions(folder)
    changed[1]["symbolicID"] = "HD2_AmpNAMLite"
    write_packed(folder / DEFINITIONS_FILE, with_nul(changed))
    assert rename_stock_models(folder, {f"HD2_AmpNAMLite{form}\0": "Real\0"}) == {}
    assert definitions(folder) == changed
