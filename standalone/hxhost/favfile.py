"""Favourites in files: HX Edit's own of one favourite (.fav), those in its backup (.hxb), and a file of our own with several (.json).

HX Edit's entry has the favourite's block as a preset's file has one ("slot0"; "slot1": its cab), and the footswitch of its
bypass ("bypass"). Beside that ours has, under KEY in "meta", all that the Floor gave (FloorClient.read_favourite): what it
takes back. The form of "slot0" is that of 40 files of HX Edit; none of them had a "slot1", so of that only the name is known:
it is taken for a cab when every value in it is one of the cab's.
What the Floor holds of a footswitch was never seen (0x20, 0x21, 0x23), so a file's is left out, and that is told.
"""
from __future__ import annotations

import base64
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Optional

from . import hxbackup, wire
from .floornames import floor_name
from .hxfiles import FLOOR, VERSION, FileProblem, json_of, text_of
from .protocol import K
from .tone import ToneError, block_entry, element_of

SCHEMA, FORMAT = "HXUFavourites", 1
KEY = "hxu_floor"                                       # in an entry's meta: the favourite, packed, in hex
NOT_OURS = "This file holds no favourites that can be put on the Floor."
NO_LOOPER = "a looper cannot be a favourite here"
SWITCH = (0x23, 0x20, 0x21)                             # beside the block: taken for its footswitch; only ever seen empty
CABS = (15, 31, 32)                                     # the kinds of block a cab has
LONGEST, MOST = 16, 128                                 # a name's letters; favourites on a Floor
BLOCK, IR = 6, 27                                       # the type of a block, and where its body names its IR, as in a preset


@dataclass(frozen=True)
class Found:
    """An entry of a file. favourite: None when the Floor cannot have it, and why. note: what of it is left out."""
    name: str
    favourite: Optional[dict]
    why: str = ""
    note: str = ""


def packed(favourite: dict) -> bytes:
    return wire.pack(favourite)


def unpacked(data: bytes) -> dict:
    """FileProblem for what is not a favourite."""
    try:
        found = wire.unpack(data)
        if K.BODY not in found[K.FAVOURITE_MODEL]:
            raise ValueError
    except (wire.WireError, ValueError, KeyError, TypeError):
        raise FileProblem(NOT_OURS) from None
    return found


def same(one: dict, other: dict) -> bool:
    """The same favourite, wherever it stands."""
    def content(held: dict) -> dict:
        return {key: value for key, value in held[K.FAVOURITE_MODEL].items() if key != K.PARAM}
    return content(one) == content(other)


def element(favourite: dict) -> dict:
    """Its block as a preset holds one."""
    held = favourite[K.FAVOURITE_MODEL]
    body = dict(held[K.BODY])
    if isinstance(body.get(IR), bytes):                 # (the wire gives every text as bytes)
        body[IR] = body[IR].decode("ascii", "replace")
    return {19: held.get(K.TYPE, BLOCK), 20: body}


# ------------------------------------------------------------------------------------------------- one favourite

def entry(name: str, favourite: dict, catalog: Any) -> dict:
    """HX Edit's "data" of a favourite. One of a model the catalog does not know has no values there, only in ours."""
    try:
        slot, cab = block_entry(element(favourite), catalog)
    except (ToneError, KeyError, TypeError):
        slot, cab = {"@model": "", "@enabled": True, "@type": 0}, None
    return {"device": FLOOR, "device_version": VERSION, "favorite": {"slot0": slot, **({"slot1": cab} if cab else {})},
            "meta": {"name": name, KEY: packed(favourite).hex()}}


def found_in(data: Any, catalog: Any) -> Found:
    """The favourite of HX Edit's "data", or of ours in it."""
    name = name_of(data)
    try:
        meta = data["meta"]
        if KEY in meta:
            return Found(name, unpacked(bytes.fromhex(meta[KEY])))
        slots = data["favorite"]
        made, notes = _made(slots, catalog)
        if notes:                                       # (HX Edit does not write what a NAM block plays)
            return Found(name, None, "HX Edit left out which capture it plays")
        switch = (slots.get("bypass") or {}).get("@fs_index")
        return Found(name, _held(name, made), note="its footswitch is left out" if switch else "")
    except (ToneError, FileProblem) as error:
        return Found(name, None, str(error).rstrip("."))
    except (AttributeError, KeyError, TypeError, ValueError):
        return Found(name, None, "it is damaged")


def name_of(data: Any) -> str:
    """The name in HX Edit's "data", as the Floor can have it."""
    meta = data.get("meta") if isinstance(data, dict) else None
    given = meta.get("name") if isinstance(meta, dict) else None
    return floor_name(str(given or "")).strip()[:LONGEST].rstrip() or "Favourite"


def _made(slots: dict, catalog: Any) -> tuple[dict, list]:
    cab = slots.get("slot1") or None
    made, notes = element_of(slots["slot0"], cab, catalog)
    if made[19] != BLOCK:
        raise ToneError(NO_LOOPER)
    if cab:
        second = catalog.get(made[20][24][26])
        if second.kind not in CABS or not all(key in second.value_ids for key in cab if key[0] != "@"):
            raise ToneError("its second part is not known")
    return made, notes


def _held(name: str, made: dict) -> dict:
    """As read_favourite gives one; through the wire's form, so that it can be compared with what the Floor gives."""
    return wire.unpack(wire.pack({K.SETTING: 0, K.GROUP: 0, K.NAME: wire.to_name(name),
                                  K.FAVOURITE_MODEL: {K.TYPE: made[19], K.BODY: made[20]}, **dict.fromkeys(SWITCH)}))


# ------------------------------------------------------------------------------------------------- files

def write_one(data: dict) -> bytes:
    """A .fav of an entry()."""
    return text_of({"data": data, "schema": hxbackup.FAVOURITE, "version": 1})


def write(favourites: Iterable[tuple[str, dict]]) -> bytes:
    """Our own file. favourites: (name, favourite)."""
    entries = [{"name": name, "data": base64.b64encode(packed(held)).decode("ascii")} for name, held in favourites]
    return json.dumps({"schema": SCHEMA, "version": FORMAT, "favourites": entries}, indent=1).encode("utf-8")


def read_all(backup: hxbackup.Backup, catalog: Any) -> list[Found]:
    return [found_in(held, catalog) for held in backup.favourites]


def read(data: bytes, catalog: Any) -> list[Found]:
    """All of a .fav, a backup or our own file, also those the Floor cannot have. FileProblem for anything else."""
    if data[:4] == hxbackup.MAGIC:
        return read_all(hxbackup.read(data), catalog)
    found = json_of(data)
    if found.get("schema") == hxbackup.FAVOURITE:
        return [found_in(found.get("data"), catalog)]
    if found.get("schema") != SCHEMA or found.get("version") != FORMAT:
        raise FileProblem(NOT_OURS)
    try:
        out = [Found(held["name"], unpacked(base64.b64decode(held["data"], validate=True))) for held in found["favourites"]]
        if not all(isinstance(one.name, str) for one in out):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise FileProblem(NOT_OURS) from None
    return out
