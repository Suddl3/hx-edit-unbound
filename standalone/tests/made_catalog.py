"""A small made-up set of HX Edit's data files. All models, names and values here are invented."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from hxfiles import DEFINITIONS_FILE, PICKER_FILE, write_packed

NUMBER_OF_MODELS = 800
OTHER_DEVICE = 0x00210077
FLOOR = 0x00210001


def with_nul(data: Any) -> Any:
    """The data with a NUL character at the end of every key and text."""
    if isinstance(data, str):
        return data + "\0"
    if isinstance(data, list):
        return [with_nul(item) for item in data]
    if isinstance(data, dict):
        return {with_nul(key): with_nul(value) for key, value in data.items()}
    return data


def without_nul(data: Any) -> Any:
    """The reverse of `with_nul`, to compare results with plain texts."""
    if isinstance(data, str):
        assert data.endswith("\0")
        return data[:-1]
    if isinstance(data, list):
        return [without_nul(item) for item in data]
    if isinstance(data, dict):
        return {without_nul(key): without_nul(value) for key, value in data.items()}
    return data


def knob(symbol: str, name: str, **changes: Any) -> dict[str, Any]:
    return {"symbolicID": symbol, "name": name, "valueType": 1, "min": 0.25, "max": 0.75, "default": 0.375,
            "displayType": "round_thing", "assign": 40} | changes


SWITCH = {"symbolicID": "@enabled", "name": "On", "valueType": 2, "min": False, "max": True, "default": True}
BYPASS = {"symbolicID": "@bypassvolume", "name": "Volume when off", "valueType": 1, "min": 0.0, "max": 1.0, "default": 1.0}
SIX_KNOBS = [knob("Drive", "Dirt"), knob("Bass", "Low"), knob("Mid", "Middle"), knob("Treble", "High"),
             knob("Presence", "Air"), knob("ChVol", "Loudness")]
POLARITY = {"symbolicID": "Polarity", "name": "Phase", "valueType": 2, "min": False, "max": True, "default": False,
            "displayType": "flip"}
SLOT = {"symbolicID": "Index", "name": "Slot", "valueType": 0, "min": 2, "max": 99, "default": 3, "displayType": "slot_list"}

DEFINITIONS = [
    {"symbolicID": "T_BassAmp", "name": "Bass Amp", "category": 71, "load": 9.3, "params": [knob("Drive", "Wrong"), SWITCH, BYPASS]},
    {"symbolicID": "T_AmpA", "name": "Amp A", "category": 70, "load": 11.1, "cablink": "T_Cab", "ircablink": "T_CabIr",
     "params": [*SIX_KNOBS, knob("Sag", "Sag"), SWITCH, BYPASS]},
    {"symbolicID": "T_AmpTwoKnobs", "name": "Two Knobs", "category": 70, "load": 3.3, "params": [knob("Drive", "Wrong"), SWITCH, BYPASS]},
    {"symbolicID": "T_Pre", "name": "Pre", "category": 73, "load": 1.7, "params": [POLARITY, SWITCH, BYPASS]},
    {"symbolicID": "HD2_ImpulseResponse1024", "name": "Room 1024", "category": 74, "load": 2.2, "mono": True, "params": [SLOT, SWITCH]},
    {"symbolicID": "T_Fuzz", "name": "Fuzz with a name of more than 31 letters", "category": 75, "load": 4.4, "mono": True,
     "stereo": True, "params": [knob("Drive", "Fuzz", min=-36, max=128)],
     "devices": [{"version": "0x01230000", "id": FLOOR}]},
    {"symbolicID": "T_Nameless", "params": []},
    {"symbolicID": "T_Foreign", "name": "Foreign", "params": [], "devices": [{"id": OTHER_DEVICE}]},
]


def entry(symbol: str, name: str, **more: Any) -> dict[str, Any]:
    return {"name": name, "params": [{"Drive": None}], "id": symbol, "image": f"{symbol}.png"} | more


PICKER = {"categories": [
    {"name": "Bare", "id": 0, "models": [{"name": "(nothing)", "id": "None", "image": None}, entry("T_Nameless", "Shown Only")]},
    {"name": "Dirt", "id": 1, "subcategories": [
        {"name": "Mono", "id": 4, "models": [entry("T_Fuzz", "Fuzz in the picker")]},
        {"name": "Stereo", "id": 5, "models": [{"use_subcategory": 4, "id": "T_Fuzz"}, entry("T_Fuzz", "Wide Fuzz")]},
    ]},
    {"name": "Amp", "id": 11, "subcategories": [
        {"name": "Guitar", "id": 1, "models": [entry("T_AmpTwoKnobs", "Two Knobs"), entry("T_AmpA", "Amp A")]},
        {"name": "Bass", "id": 2, "models": [entry("T_BassAmp", "Bass Amp")]},
    ]},
    {"name": "Pre", "id": 12, "subcategories": [{"name": "Mic", "id": 3, "models": [entry("T_Pre", "Pre")]}]},
]}

PLACES_OF_OTHER_DEVICES = (380, 383, 516, 517)
PLACES_WITHOUT_DEFINITION = (572, 768)


def symbol_at(number: int) -> str:
    if number in PLACES_OF_OTHER_DEVICES:
        return "T_Foreign"
    return f"T_Unknown{number}" if number in PLACES_WITHOUT_DEFINITION else "T_FuzzMono"


def symbol_item(symbol: str, parameters: list[str]) -> str:
    listed = ", ".join(f'"{parameter}"' for parameter in parameters)
    return f'\t{{\n\t\t"symbol": "{symbol}",\n\t\t"parameters": [ {listed} ]\n\t}}'


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A folder with the three made-up files."""
    place = tmp_path / "res"
    place.mkdir()
    items = ",\n".join(symbol_item(symbol_at(number), ["Drive", "Odd ] } name"]) for number in range(NUMBER_OF_MODELS))
    (place / "Helix.sym").write_bytes(f"[\n{items}\n]\n".encode())
    write_packed(place / DEFINITIONS_FILE, with_nul(DEFINITIONS))
    write_packed(place / PICKER_FILE, with_nul(PICKER))
    return place
