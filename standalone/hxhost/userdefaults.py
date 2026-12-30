"""The player's own defaults of models ("User Default"), kept on this PC with the choices of the pages.

What is known of HX Edit's (its guide, its program and eight of its backups):
- They are the Floor's: HX Edit reads and writes them there for a backup and a restore, and has none in its own files. No command
  for one was ever recorded, so the Floor's are neither read nor changed here.
- One stands for a model with all its values and its bypass, not for its assignments. A backup's part UMDS has an entry for each
  mono and stereo form, and more than one for an amp, by the cab that goes with it. None at hand has values, so their form there is
  not known, and nothing is taken from that part or written as one.
- It counts for a block that is made afterwards. The Floor itself fills in the values of a block added or of a changed model:
  the requests name the model only.
So here too there is one for each form, with the values by their ids, and the cab's. The number of a NAM capture is left out, and
so is a dual IR block's second IR; an IR is kept by its hash and found again in whichever slot it is.
"""
from __future__ import annotations

import json
import math
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Optional

from .catalog import LOOPER
from .errors import in_words
from .players import NUMBER, SECOND
from .preset import Block
from .protocol import K
from .wire import from_name

KEY = "userDefaults"                                    # in settings.json: {name: record}
IRS = (19, 20, 21)                                      # block kinds
FORMS = {16: "dual", 18: "legacy", 33: "cab"}           # of a block kind; every other form is a model of its own


@dataclass(frozen=True)
class Start:
    """What a new block begins with. cab: another one than the model's own, or None. slot: the IR's number, from 1, or None."""
    on: bool
    cab: Optional[int]
    values: tuple                                       # (parameter, value, half)
    slot: Optional[int]


def name_of(model: Any, kind: int) -> str:
    return f"{model.symbol}/{FORMS.get(kind, '')}"


def record_of(block: Block, models: Any) -> Optional[dict]:
    """The block as a default; None where a new one could not be given its values."""
    model, cab = models.get(block.model), models.get(block.cab) if block.cab >= 0 else None
    if model is None or block.cab_values and cab is None or model.kind == LOOPER and not model.seen:
        return None
    record = {"model": model.symbol, "on": block.enabled, "values": _named(model, block.values)}
    if cab:
        record.update(cab=cab.symbol, cabValues=_named(cab, block.cab_values))
    if block.kind in IRS and block.ir_hash:
        record["ir"] = block.ir_hash
    return record


def _named(model: Any, values: Iterable) -> dict:
    return {name: value for name, value in zip(model.value_ids, values) if name not in (NUMBER, SECOND) and value is not None}


def start_of(record: dict, model: Any, kind: int, models: Any, irs: Iterable) -> Start:
    """irs: the Floor's list. What does not fit the model any more is left out."""
    cab, own = models.by_symbol.get(record.get("cab")), None
    if cab is not None:
        try:
            own = cab.id if models.body(model.id, cab.id)[20][9] == kind else None
        except (KeyError, ValueError):
            pass
    values = [(n, value, 0) for n, value in _fitting(model, record.get("values"))]
    if own is not None:
        values += [(n, value, 1) for n, value in _fitting(cab, record.get("cabValues"))]
    wanted = record.get("ir")
    slot = next((ir.index + 1 for ir in irs if from_name(ir.raw.get(K.HASH)) == wanted), None) if wanted and kind in IRS else None
    return Start(record.get("on") is not False, own, tuple(values), slot)


def _fitting(model: Any, values: Any) -> list[tuple]:
    """[(parameter, value)] of the values that are of the type the model has there."""
    found = []
    for n, (name, default) in enumerate(zip(model.value_ids, model.defaults)):
        value = values.get(name) if isinstance(values, dict) and name not in (NUMBER, SECOND) else None
        if type(default) is float and type(value) is int:
            value = float(value)
        if value is not None and type(value) is type(default) and (type(value) is not float or math.isfinite(value)):
            found.append((n, value))
    return found


def checked(found: Any) -> dict:
    """{name: record} of what a file says, without what is no record."""
    return {name: record for name, record in found.items() if isinstance(record, dict) and isinstance(record.get("model"), str)
            and isinstance(record.get("values"), dict) and _writable(record)} if isinstance(found, dict) else {}


def _writable(record: dict) -> bool:
    """(one number that is none would keep a backup from being written)"""
    try:
        json.dumps(record, allow_nan=False)
    except ValueError:
        return False
    return True


class UserDefaults:
    """choices: choices.Choices, or what has its settings and save(). From any thread."""

    def __init__(self, choices: Any):
        self._choices, self._changing = choices, threading.Lock()

    def all(self) -> dict:
        return checked(self._choices.settings.get(KEY))

    def start(self, model: Any, kind: int, models: Any, irs: Iterable) -> Optional[Start]:
        record = self.all().get(name_of(model, kind))
        return record and start_of(record, model, kind, models, irs)

    def put(self, name: str, record: Optional[dict]) -> bool:
        """None takes it away. Whether there was one before. OSError: it is not on the disk, but counts until the end."""
        with self._changing:
            held = self.all()
            was = held.pop(name, None)
            if record is not None:
                held[name] = record
            if record != was:
                self._choices.save({KEY: held})
            return was is not None

    def restore(self, name: str, record: dict, was: Optional[dict]) -> str:
        """One of a backup's. was: the one that may be replaced. "" or why it was not done."""
        now = self.all().get(name)
        if now not in (was, record):
            return "it was changed in the meantime"
        try:
            self.put(name, record)
        except OSError as error:
            return in_words(error)
        return ""
