"""Reading and writing HX Edit's two MessagePack files, and what their contents have in common.

All keys and texts in these files end with a NUL character. They keep it in memory too, so that what is read can be
written back unchanged.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import msgpack

DEFINITIONS_FILE = "HelixModelDefs.bin"
PICKER_FILE = "HX_ModelCatalog.bin"


def nul(text: str) -> str:
    """The text with the one NUL character at its end that the files want."""
    return text if text.endswith("\0") else text + "\0"


def read_packed(path: Path) -> Any:
    """The contents of one of the MessagePack files."""
    return msgpack.unpackb(path.read_bytes(), raw=False, strict_map_key=False)


def pack(data: Any) -> bytes:
    """The data as HX Edit packs it: 32-bit decimals, and the older MessagePack form without the short text header."""
    return msgpack.packb(data, use_single_float=True, use_bin_type=False)


def write_packed(path: Path, data: Any) -> None:
    """Write data that `read_packed` gave; parts that were not changed come out byte for byte as they were."""
    path.write_bytes(pack(data))


def picker_entries(catalog: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Every model entry of the picker, from the categories themselves and from their folders."""
    for category in catalog[nul("categories")]:
        for place in (category, *category.get(nul("subcategories"), ())):
            yield from place.get(nul("models"), ())


def symbol_of_both_forms(symbol: str) -> str | None:
    """The symbol under which HX Edit lists the mono and the stereo form together; None if this is not one form."""
    for form in (nul("Mono"), nul("Stereo")):
        if symbol.endswith(form) and symbol != form:
            return nul(symbol.removesuffix(form))
    return None
