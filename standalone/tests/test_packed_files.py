"""Tests for the reading and writing of HX Edit's MessagePack files, on bytes put together by hand."""
from __future__ import annotations

import pytest

from hxfiles import nul, picker_entries, read_packed, symbol_of_both_forms, write_packed

LONG_TEXT = b"a text of more than thirty-one bytes\0"
HAND_MADE = (
    b"\x91\x87"
    b"\xa5text\0" b"\xda" + len(LONG_TEXT).to_bytes(2, "big") + LONG_TEXT +
    b"\xa6float\0" b"\xca\x3d\xcc\xcc\xcd"
    b"\xa4big\0" b"\xce\x00\x21\x00\x04"
    b"\xa4neg\0" b"\xd0\xdc"
    b"\xa5none\0" b"\xc0"
    b"\xa3on\0" b"\xc3"
    b"\xa4off\0" b"\xc2"
)


def test_read_then_write_gives_the_same_bytes(tmp_path):
    file = tmp_path / "models.bin"
    file.write_bytes(HAND_MADE)
    data = read_packed(file)
    assert data[0]["text\0"] == LONG_TEXT.decode()
    assert data[0]["float\0"] == pytest.approx(0.1)
    assert (data[0]["big\0"], data[0]["neg\0"], data[0]["none\0"]) == (0x00210004, -36, None)
    write_packed(file, data)
    assert file.read_bytes() == HAND_MADE


def test_nul_is_added_once():
    assert nul("Knob") == nul("Knob\0") == "Knob\0"


@pytest.mark.parametrize(("symbol", "shared"), [("FuzzMono\0", "Fuzz\0"), ("FuzzStereo\0", "Fuzz\0"), ("Fuzz\0", None), ("Mono\0", None)])
def test_symbol_of_both_forms(symbol, shared):
    assert symbol_of_both_forms(symbol) == shared


def test_picker_entries_come_from_categories_and_their_folders():
    catalog = {"categories\0": [
        {"name\0": "Bare\0"},
        {"models\0": [{"id\0": "A\0"}]},
        {"subcategories\0": [{"models\0": [{"id\0": "B\0"}]}, {"models\0": [{"id\0": "C\0"}]}]},
    ]}
    assert [entry["id\0"] for entry in picker_entries(catalog)] == ["A\0", "B\0", "C\0"]
