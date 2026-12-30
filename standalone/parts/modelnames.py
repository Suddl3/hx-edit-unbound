"""Other names for HX Edit's models: those of the real gear, or those the player chose.

The names come from CSV files and go into a copy of HX Edit's data files. All symbols and names that pass through here
end with a NUL character, as they do in those files.
"""
from __future__ import annotations

import csv
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from hxfiles import DEFINITIONS_FILE, PICKER_FILE, nul, picker_entries, read_packed, symbol_of_both_forms, write_packed

PLAYER_FILE_VARIABLE = "HX_EDIT_NAM_NAMES"
SYMBOL_COLUMN = "internal"
NAME_COLUMN = "real_name"
NEVER_RENAMED = nul("HD2_AmpNAMLite")


def read_names(path: str | Path) -> dict[str, str]:
    """Model symbol -> name from a CSV file; nothing if there is no such file. A later row for a model wins.

    A row for one form of a model is given for the shared model too. So the player's name for a form also beats the
    program's name for the shared model when the two lists are put together.
    """
    path = Path(path)
    if not path.exists():
        return {}
    names = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        missing = {SYMBOL_COLUMN, NAME_COLUMN} - set(rows.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: no column {' and '.join(sorted(missing))}")
        for row in rows:
            symbol, name = ((row[column] or "").strip() for column in (SYMBOL_COLUMN, NAME_COLUMN))
            if "\0" in symbol + name:
                raise ValueError(f"{path}, line {rows.line_num}: a value holds a NUL character")
            if symbol and name:
                names[nul(symbol)] = nul(name)
    return _with_shared_models(names)


def read_custom_names(default_path: str | Path) -> dict[str, str]:
    """The player's own names, from the file the environment names or else from the default one."""
    return read_names(os.environ.get(PLAYER_FILE_VARIABLE) or default_path)


def _with_shared_models(names: Mapping[str, str]) -> dict[str, str]:
    """The names, with those of a mono or stereo form given to the shared model as well, unless it has its own."""
    result = dict(names)
    for symbol, name in names.items():
        if shared := symbol_of_both_forms(symbol):
            result.setdefault(shared, name)
    return result


def rename_stock_models(folder: str | Path, names: Mapping[str, str]) -> dict[str, str]:
    """Give the models their new names in both data files of the folder; returns symbol -> name before the change.

    The definitions and the picker do not always agree on a name. The one returned is the picker's, as the player saw it,
    and the last one if the picker lists the model under several.
    """
    folder = Path(folder)
    wanted = _with_shared_models(names)
    wanted.pop(NEVER_RENAMED, None)
    definitions = read_packed(folder / DEFINITIONS_FILE)
    picker = read_packed(folder / PICKER_FILE)
    listed = list(picker_entries(picker))

    shown = {entry[nul("id")]: entry[nul("name")] for entry in listed if nul("name") in entry}
    in_definitions = _rename(definitions, nul("symbolicID"), wanted)
    in_picker = _rename(listed, nul("id"), wanted)

    if in_definitions:
        write_packed(folder / DEFINITIONS_FILE, definitions)
    if in_picker:
        write_packed(folder / PICKER_FILE, picker)
    return {symbol: shown.get(symbol, name) for symbol, name in (in_definitions | in_picker).items()}


def _rename(models: Iterable[dict[str, Any]], symbol_key: str, wanted: Mapping[str, str]) -> dict[str, str]:
    """Rename the models in place; returns the old names of those that changed. An entry without a name gets none."""
    old_names = {}
    for model in models:
        symbol, old = model[symbol_key], model.get(nul("name"))
        new = wanted.get(symbol)
        if new and old and new != old:
            model[nul("name")] = new
            old_names[symbol] = old
    return old_names
