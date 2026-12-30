"""The NAM library this program works on: its own copy of the one HX Edit Unbound keeps.

That one is only read. A capture that is new there is copied at the next start, once: what is changed or removed here
stays so, and nothing goes back. What Unbound still has to send to the Floor is not taken over.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any, Optional

from .editor import module
from .whole import patiently, put_in_place

log = logging.getLogger(__name__)

IDENTITY = re.compile(r"[0-9a-f]{64}")
PICTURE = re.compile(r"u_[0-9a-f]{16}\.png")
TAKEN = "taken-over.json"                               # the captures copied so far, those removed here since included
THERE = ("on-floor", "needs-resend", "damaged")         # states of a capture that is on the Floor
QUEUE = ("queued", "queuedAt", "message", "keepAt")


def open_library(folder: Path, source: Optional[Path] = None) -> Any:
    """The nam_library.Library in `folder`, with what is new in `source`."""
    library = module("nam_library").Library(folder)
    write = library._write                              # (the whole file, as a new one each time)
    library._write = lambda entries: patiently(lambda: write(entries))
    try:
        _nothing_waits(library)
    except (OSError, ValueError) as error:              # (the pages say what is wrong with it)
        log.warning("the library: %s", error)
    if source is not None and Path(source).resolve() != Path(folder).resolve():
        try:
            _take_over(library, Path(source))
        except (OSError, ValueError) as error:
            log.warning("the library of HX Edit Unbound was not read: %s", error)
    return library


def _nothing_waits(library: Any) -> None:
    """A send or remove cut off by the program's end is over: nothing goes to the Floor that is not asked for."""
    if library.floor_queue() or any(record.get("todo") for record in library.amp_records().values()):
        with library.lock:
            library._write({identity: _settled(entry) if isinstance(entry, dict) else entry for identity, entry in library._read(for_write=True).items()})


def _take_over(library: Any, source: Path) -> None:
    if not (source / "catalog.json").is_file():
        return
    theirs = json.loads((source / "catalog.json").read_text(encoding="utf-8-sig"))
    if not isinstance(theirs, dict):
        raise ValueError("its catalog is damaged")
    note = library.folder / TAKEN
    taken = set(json.loads(note.read_text(encoding="utf-8"))) if note.is_file() else set()
    new = {identity: entry for identity, entry in theirs.items()
           if identity not in taken and IDENTITY.fullmatch(identity) and isinstance(entry, dict)}
    library.folder.mkdir(parents=True, exist_ok=True)
    for picture in (source / "pictures").glob("u_*.png"):
        if new and PICTURE.fullmatch(picture.name):
            _copy(picture, library.pictures / picture.name)
    ready = {}
    for identity, entry in new.items():
        try:
            for file in source.glob(identity + ".*"):
                _copy(file, library.folder / file.name)
        except OSError as error:                        # (tried again at the next start)
            log.warning("a capture was not copied: %s", error)
            continue
        ready[identity] = _settled(entry)
    if not ready:
        return
    with library.lock:
        entries = library._read(for_write=True)
        library._write({**ready, **entries})
    part = note.with_suffix(".part")
    part.write_text(json.dumps(sorted(taken | set(ready))), encoding="utf-8")
    put_in_place(part, note)


def _settled(entry: dict) -> dict:
    """The entry with what it says is on the Floor, and nothing that is to go there or come off."""
    def there(record: Any) -> Optional[dict]:
        if not isinstance(record, dict) or record.get("state") not in THERE:
            return None
        return {key: value for key, value in record.items() if key not in QUEUE}

    def all_there(records: Any) -> dict:
        return {key: kept for key, record in (records if isinstance(records, dict) else {}).items() if (kept := there(record))}
    out = {key: value for key, value in entry.items() if key not in ("floorStore", "floorLite", "floorAmp")}
    amp = entry.get("floorAmp") if isinstance(entry.get("floorAmp"), dict) else {}
    found = {"floorStore": there(entry.get("floorStore")), "floorLite": all_there(entry.get("floorLite")),
             "floorAmp": (versions := all_there(amp.get("versions"))) and {"num": amp.get("num"), "versions": versions, "todo": {}}}
    return {**out, **{key: value for key, value in found.items() if value}}


def _copy(source: Path, target: Path) -> None:
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    shutil.copyfile(source, part)
    put_in_place(part, target)
