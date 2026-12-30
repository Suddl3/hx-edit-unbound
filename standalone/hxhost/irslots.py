"""What the Floor's IR slots hold: plain IRs, or captures kept there as IRs. Page numbers of slots, from 1.

A slot is read once: the IR list's hash tells whether it holds the same later, also after a restart.
"""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from . import irfile
from .client import FloorClient, ListEntry
from .editor import module
from .errors import FloorError, LinkLost
from .floorjobs import FloorJobs, JobBusy
from .protocol import K
from .whole import put_in_place

log = logging.getLogger(__name__)
PREVIEW = 128                                           # the slot captures are tried in


def hash_of(entry: ListEntry) -> str:
    text = entry.raw.get(K.HASH) or b""
    return (text.decode("ascii", "replace") if isinstance(text, bytes) else str(text)).rstrip("\0")


class IrSlots:
    """told([[slot, name, content, or None for a plain IR]]) gets the slots that are known, each time they are gone through.
    library: the NAM library, which is told the captures' content."""

    def __init__(self, file: Path, library: Any, jobs: FloorJobs, told: Callable[[list], None]):
        self._file, self._library, self._jobs, self._told = Path(file), library, jobs, told
        self._known: dict[str, Optional[dict]] = {}     # hash: None for a plain IR, or {content, cid, variant}
        self._read: dict[str, bytes] = {}               # content: a capture's samples, of the slots read since the start
        self._epoch = 0
        try:
            found = json.loads(self._file.read_text(encoding="utf-8"))
            self._known = {h: v for h, v in found.items() if v is None or isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            pass

    def read(self, client: FloorClient, entries: tuple, stop: threading.Event) -> None:
        """Reads the slots whose hash is new, one job each, so other jobs come between."""
        known = len(self._known)
        for entry in entries:
            if stop.is_set():
                break
            word = hash_of(entry)
            if entry.index + 1 == PREVIEW or not word or word in self._known:
                continue
            self._jobs.give_way(stop)
            try:
                with self._jobs.irs(wait=60):
                    samples = client.read_ir(entry.index)
            except LinkLost:
                raise
            except (FloorError, JobBusy) as error:
                log.warning("IR slot %d could not be read: %s", entry.index + 1, error)
                continue
            if irfile.digest(samples).rstrip(b"\0").decode() == word:
                self._known[word] = held = _capture(samples)
                if held:
                    self._read[held["content"]] = samples
        if len(self._known) != known:
            self._keep()
        self.tell(entries)

    def forget(self) -> None:
        """Every slot is read again next time."""
        self._known.clear()
        self._read.clear()

    def read_captures(self, client: FloorClient, entries: tuple, stop: threading.Event, told: Callable[[int], None]) -> None:
        """The user waits for this: the samples of each capture in these slots, for wavs(). told(how many are read). A slot that
        holds something else by now, or that cannot be read, raises."""
        for done, (slot, held) in enumerate(self._captures(entries), 1):
            if stop.is_set():
                raise LinkLost("the Floor is gone")
            if held["content"] not in self._read:
                with self._jobs.asked(), self._jobs.irs():
                    samples = client.read_ir(slot - 1)
                if module("floor_lite_store").content_id(samples) != held["content"]:
                    raise JobBusy(f"IR slot {slot} holds something else now.")
                self._read[held["content"]] = samples
            told(done)

    def captures(self, entries: tuple) -> dict:
        """{slot: its name on the Floor} of the slots that hold a capture."""
        names = {e.index + 1: e.name for e in entries}
        return {slot: names[slot] for slot, _ in self._captures(entries)}

    def wavs(self) -> dict:
        """{content: the capture as a WAV}, of what was read since the start."""
        return {content: irfile.wav_from_ir(samples, "capture") for content, samples in self._read.items()}

    def tell(self, entries: tuple) -> None:
        """Gives the library the captures in these slots, and told() what is in them."""
        rows, ids = [], {}
        for slot, held in self._captures(entries):
            rows.append([slot, held["content"]])
            if held.get("cid") and held.get("variant"):
                ids[held["content"]] = (bytes.fromhex(held["cid"]), held["variant"])
        self._epoch += 1
        self._library.note_checked_ids(ids)
        self._library.set_slot_inventory({"epoch": self._epoch, "entries": rows, "state": "partial" if self.unread(entries) else "verified"})
        unread = self.unread(entries) | {PREVIEW}
        self._told([[e.index + 1, e.name, (self._known[hash_of(e)] or {}).get("content")] for e in entries if e.index + 1 not in unread])

    def unread(self, entries: tuple) -> set:
        """The slots of which it is not known whether they hold a capture."""
        return {e.index + 1 for e in entries if e.index + 1 != PREVIEW and hash_of(e) not in self._known}

    def shown(self, entries: tuple, metadata: dict) -> dict:
        """The state's captures, otherCaptures and versionCaptures. metadata: the library's payload_metadata()."""
        names = {e.index + 1: e.name for e in entries}
        captures, others, versions = [], [], []
        for slot, held in self._captures(entries):
            of = metadata.get(held["content"])
            if of and not of.get("version"):
                captures.append({"slot": slot, **{key: of.get(key) or "" for key in ("id", "name", "gear", "icon")}})
                continue
            others.append({"slot": slot, "name": str((of or {}).get("name") or names[slot] or "Capture")[:64]})
            if of:
                versions.append({"slot": slot, **{key: of.get(key) or "" for key in ("id", "name", "gear", "icon", "version")}})
        return {"captures": captures, "otherCaptures": others, "versionCaptures": versions}

    def strangers(self, entries: tuple, metadata: dict) -> bool:
        """Whether a slot holds a capture the library does not recognise."""
        return any(held["content"] not in metadata for _, held in self._captures(entries))

    def _captures(self, entries: tuple) -> list:
        return [(e.index + 1, held) for e in entries if e.index + 1 != PREVIEW and (held := self._known.get(hash_of(e)))]

    def _keep(self) -> None:
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            part = self._file.with_suffix(".part")
            part.write_text(json.dumps(self._known), encoding="utf-8")
            put_in_place(part, self._file)
        except OSError as error:                        # (the slots are read again at the next start)
            log.warning("what the IR slots hold was not kept: %s", error)


def _capture(samples: bytes) -> Optional[dict]:
    if not module("nam_inventory").is_nam_profile(samples):
        return None
    store = module("floor_lite_store")
    return {"content": store.content_id(samples), "cid": store.lite_cid(samples).hex(), "variant": store.variant_of(samples)}
