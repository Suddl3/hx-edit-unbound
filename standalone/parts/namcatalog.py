"""Adds the NAM blocks of the HX Unbound firmware to a copy of HX Edit's data files.

The firmware puts its blocks at numbers that HX Edit gives to placeholder models of other devices. What the blocks share
with HX Edit's own models (knobs, slot control, switch, picture) is copied from the files being patched.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hxfiles import DEFINITIONS_FILE, PICKER_FILE, nul, pack, picker_entries, read_packed, symbol_of_both_forms

SYMBOLS_FILE = "Helix.sym"
HELIX_FLOOR = 0x00210001
HELIX_LT = 0x00210004
FIRST_VERSION = "0x03800000"

KNOBS = ("Drive", "Bass", "Mid", "Treble", "Presence", "ChVol")
SWITCHING = ("@enabled", "@bypassvolume")
PICTURE_AMP = "HD2_AmpLine6Clarity"
SLOT_BLOCK = "HD2_ImpulseResponse1024"
ENGINE_RANGE = {"min": 3, "max": 5, "default": 4}

Item = dict[str, Any]


@dataclass(frozen=True)
class Block:
    """One NAM block; with no load it is not added. `stored`: its captures are in the Floor's store, not in IR slots."""
    symbol: str
    number: int
    name: str
    load: float | None
    stored: bool = False
    engine: bool = False


def patch_catalog(folder: str | Path, layers: bool, pedal: bool, *, nam_load: float | None = None,
                  pedal_load: float | None = None, lite16_load: float | None = None, lite14_load: float | None = None,
                  full_load: float | None = None, engine_load: float | None = None, lite_store: bool = False,
                  pedal_store: bool = False) -> None:
    """Add the NAM blocks to the three data files in the folder, which must be a fresh copy of HX Edit's.

    A block whose load is None is left out, except that Lite is always there and `pedal` decides about the Pedal; for
    these two None means the usual load. Raises ValueError, with nothing written, if the files are not as expected.
    """
    if layers:
        raise ValueError("layers are not supported on the Floor")
    if (full_load is None) != (engine_load is None):
        raise ValueError("NAM A2 Full and its engine only work together: give both loads or none")
    # In the picker's order.
    candidates = (
        Block("HD2_AmpNAMLite", 380, "NAM A2 Lite", 36.0 if nam_load is None else nam_load, stored=lite_store),
        Block("HD2_AmpNAMLite16", 516, "NAM Lite 16", lite16_load, stored=lite_store),
        Block("HD2_AmpNAMLite14", 572, "NAM Lite 14", lite14_load, stored=lite_store),
        Block("HD2_AmpNAMPedal", 768, "NAM Pedal", (7.5 if pedal_load is None else pedal_load) if pedal else None,
              stored=lite_store or pedal_store),
        Block("HD2_AmpNAMA2Full", 383, "NAM A2 Full", full_load, stored=True),
        Block("HD2_AmpNAMEngine", 517, "NAM Engine", engine_load, engine=True),
    )
    blocks = [block for block in candidates if block.load is not None]

    folder = Path(folder)
    symbols = (folder / SYMBOLS_FILE).read_bytes().decode("utf-8")
    definitions = read_packed(folder / DEFINITIONS_FILE)
    picker = read_packed(folder / PICKER_FILE)

    models = {model[nul("symbolicID")]: model for model in definitions}
    amp_category = _amp_category(picker)
    amp, picture = _pattern_amp(amp_category, models)
    picture = _picture_of(PICTURE_AMP, amp_category) or picture
    controls = {block: _controls(block, amp, models) for block in blocks}
    new_symbols = _with_blocks_at_their_numbers(symbols, controls, models)
    definitions += [_definition(block, controls[block], amp) for block in blocks]
    amp_category[nul("subcategories")].append({
        nul("models"): [_picker_entry(block, controls[block], picture) for block in blocks],
        nul("name"): nul("NAM"),
        nul("id"): _next_folder_id(amp_category),
    })

    results = {SYMBOLS_FILE: new_symbols.encode("utf-8"), DEFINITIONS_FILE: pack(definitions), PICKER_FILE: pack(picker)}
    for name, content in results.items():
        (folder / name).write_bytes(content)


def _amp_category(picker: Item) -> Item:
    for category in picker[nul("categories")]:
        if category[nul("name")] == nul("Amp"):
            return category
    raise ValueError(f"{PICKER_FILE} has no category Amp")


def _pattern_amp(amp_category: Item, models: dict[str, Item]) -> tuple[Item, str]:
    """The first amp of the picker with all six knobs, and its picture. The guitar amps are listed first."""
    for entry in picker_entries({nul("categories"): [amp_category]}):
        amp = models.get(entry[nul("id")])
        if amp and nul("image") in entry and all(_find_parameter(amp, knob) for knob in KNOBS):
            return amp, entry[nul("image")]
    raise ValueError(f"{PICKER_FILE} lists no guitar amp with the knobs {', '.join(KNOBS)}")


def _picture_of(symbol: str, category: Item) -> str | None:
    """The picture of a model in the category. It goes by symbol, as the model may have been given another name."""
    entries = picker_entries({nul("categories"): [category]})
    return next((entry.get(nul("image")) for entry in entries if entry[nul("id")] == nul(symbol)), None)


def _find_parameter(model: Item, symbol: str) -> Item | None:
    return next((item for item in model[nul("params")] if item[nul("symbolicID")] == nul(symbol)), None)


def _parameter(model: Item, symbol: str, **changes: Any) -> Item:
    """A copy of a model's parameter with some fields changed."""
    found = _find_parameter(model, symbol)
    if found is None:
        raise ValueError(f"{DEFINITIONS_FILE}: {model[nul('symbolicID')][:-1]} has no parameter {symbol}")
    return found | {nul(key): nul(value) if isinstance(value, str) else value for key, value in changes.items()}


def _controls(block: Block, amp: Item, models: dict[str, Item]) -> list[Item]:
    """The block's controls in the order of a preset's values."""
    slot_block = models.get(nul(SLOT_BLOCK))
    if slot_block is None:
        raise ValueError(f"{DEFINITIONS_FILE} has no model {SLOT_BLOCK}")
    model_control = _parameter(slot_block, "Index", name="Model")
    if block.stored or block.engine:
        model_control[nul("displayType")] = nul("integer_slider")
    if block.engine:
        return [model_control | {nul(key): value for key, value in ENGINE_RANGE.items()}]

    knobs = [_parameter(amp, knob, default=0.5) for knob in KNOBS]
    for knob in knobs:
        knob.pop(nul("assign"), None)
    knobs[0][nul("name")] = nul("Input")
    with_polarity = next((model for model in models.values() if _find_parameter(model, "Polarity")), None)
    if with_polarity is None:
        raise ValueError(f"{DEFINITIONS_FILE} has no preamp with a Polarity")
    return [model_control, *knobs, _parameter(with_polarity, "Polarity")]


def _definition(block: Block, controls: list[Item], amp: Item) -> Item:
    return {
        nul("name"): nul(block.name),
        nul("load"): float(block.load),
        nul("symbolicID"): nul(block.symbol),
        nul("params"): controls + [_parameter(amp, symbol) for symbol in SWITCHING],
        nul("category"): amp[nul("category")],
        nul("devices"): [{nul("version"): nul(FIRST_VERSION), nul("id"): device} for device in (HELIX_LT, HELIX_FLOOR)],
    }


def _picker_entry(block: Block, controls: list[Item], picture: str) -> Item:
    """The block's entry in the picker. It gives a control's name only where that differs from the control's id."""
    names = [(control[nul("symbolicID")], control[nul("name")]) for control in controls]
    return {
        nul("name"): nul(block.name),
        nul("params"): [{symbol: None if name == symbol else name} for symbol, name in names],
        nul("id"): nul(block.symbol),
        nul("image"): picture,
    }


def _next_folder_id(category: Item) -> int:
    """One more than the highest folder id in the category. Other categories may use the same id."""
    return 1 + max(place[nul("id")] for place in category[nul("subcategories")])


def _with_blocks_at_their_numbers(text: str, controls: dict[Block, list[Item]], models: dict[str, Item]) -> str:
    """The symbol list's text with the items at the blocks' numbers replaced, and every other character kept."""
    spans = _item_spans(text)
    for block in sorted(controls, key=lambda block: block.number, reverse=True):  # from the end, so that the spans stay right
        if block.number >= len(spans):
            raise ValueError(f"{SYMBOLS_FILE} has no model {block.number}: this is not the expected version of HX Edit")
        start, end = spans[block.number]
        found = json.loads(text[start:end])["symbol"]
        if not _is_placeholder(nul(found), models):
            raise ValueError(f"{SYMBOLS_FILE}: model {block.number} is {found}: this is not the expected version of HX Edit")
        ids = ", ".join(json.dumps(control[nul("symbolicID")][:-1]) for control in controls[block])
        item = f'{{\n\t\t"symbol": {json.dumps(block.symbol)},\n\t\t"parameters": [ {ids} ]\n\t}}'
        text = text[:start] + item + text[end:]
    return text


def _item_spans(text: str) -> list[tuple[int, int]]:
    """Where each item of a JSON list starts and ends in its text."""
    decoder = json.JSONDecoder()
    between = re.compile(r"[\s,]*")
    spans = []
    position = between.match(text, text.index("[") + 1).end()
    while text[position] != "]":
        _, end = decoder.raw_decode(text, position)
        spans.append((position, end))
        position = between.match(text, end).end()
    return spans


def _is_placeholder(symbol: str, models: dict[str, Item]) -> bool:
    """Whether neither the Floor nor the LT has the model: it has no definition, or one for other devices alone.

    A definition without a list of devices is for all of them.
    """
    model = models.get(symbol) or models.get(symbol_of_both_forms(symbol) or "")
    if model is None:
        return True
    devices = {device[nul("id")] for device in model.get(nul("devices"), ())}
    return bool(devices) and not devices & {HELIX_FLOOR, HELIX_LT}
