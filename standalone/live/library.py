"""The library area on the real Floor: one capture into its store and off again, IRs into free slots, out and cleared again.

    python library.py --nam FILE --wav FILE [--wav FILE] [--hx-edit FOLDER]

Close HX Edit first. The capture goes to the lowest free number that no stored preset and not the loaded one plays: from another it
could not be taken off again. It stops before it writes when there is none, or when the loaded preset plays the free slots. STORAGE is written: free numbers and free slots only, and all of it is taken off again, also after a
failure. The capture must not be on the Floor yet. The library is a new one in a temporary folder. No names are printed.
The first run reads every IR slot. At the end the store's list and the IR list must be what they were.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
HX_EDIT = Path(os.environ.get("HX_EDIT_DIR") or r"C:\Program Files (x86)\Line6\HX Edit")


class Run:
    """The pages' side: asks, and keeps the last message of each type."""

    def __init__(self, transport: Any, shown: Any, area: Any, wait: float, ask_firmware: Callable[[], Any] = lambda: None):
        from hxhost.client import FloorClient
        from hxhost.pages import Pages
        from hxhost.session import Session
        self.last: dict = {}
        self.notices: list = []
        self.good = True
        self._wait, self.long = wait, 5 * wait          # (long: every slot or every preset is read)
        areas = area if isinstance(area, list) else [area]
        self.area = areas[-1]
        self.pages = Pages(shown, self._line, areas)
        self.session = Session(FloorClient(transport), self.pages.changed, self.pages.say, ask_firmware=ask_firmware)
        self.pages.attach(self.session)
        self.session.start()
        self.pages.handle({"type": "ready", "page": "workbench"})

    def _line(self, line: dict) -> None:
        message = line.get("message") or {}
        if line.get("type") == "post" and message.get("type") == "notice":
            self.notices.append(message.get("text"))
        elif line.get("type") == "post":
            self.last[message.get("type")] = message

    def ask(self, name: str, value: dict) -> None:
        self.pages.handle({"type": "action", "page": "workbench", "name": name, "value": value})

    def check(self, name: str, true: Callable[[], Any], wait: float = 0) -> bool:
        """Waits for it and says how long that took."""
        start = time.monotonic()
        while not (found := bool(true())) and time.monotonic() - start < (wait or self._wait):
            time.sleep(0.02)
        self.good &= found
        print(f"{'ok   ' if found else 'FAIL '}{name} ({time.monotonic() - start:.1f} s)", flush=True)
        return found

    # -- what is there
    def store(self) -> dict:
        """{number: content id} as last read."""
        live = self.area._store.live
        return {entry.idx: bytes(entry.cid).hex() for entry in (live.listing()[0] or ())} if live else {}

    def store_read(self) -> bool:
        return ((self.last.get("library", {}).get("library") or {}).get("storeSlots") or {}).get("state") == "read"

    def irs(self) -> dict:
        from hxhost.irslots import hash_of
        return {entry.index + 1: hash_of(entry) for entry in self.session.view.irs}

    def ready(self) -> bool:
        view = self.session.view
        return bool(view.connected and view.preset and "state" in self.last and not self.area._slots.unread(view.irs))


def run(transport: Any, shown: Any, area: Any, library: Any, nam: Path, wavs: list, out: Path, wait: float = 60) -> bool:
    """True when everything held and the Floor has what it had."""
    pages = Run(transport, shown, area, wait)
    try:
        if not (pages.check("connected, the store's list read", pages.store_read)
                and pages.check("every IR slot read", pages.ready, pages.long)):
            return False
        place, store, irs = (pages.session.view.place, pages.session.view.changed), pages.store(), pages.irs()
        print(f"     {len(store)} captures in the store, {len(irs)} IR slots used")
        try:
            _capture(pages, library, nam, store)
            _irs(pages, wavs, irs, out)
        finally:
            _back(pages, library, store, irs)
        pages.check("the loaded preset is as it was", lambda: (pages.session.view.place, pages.session.view.changed) == place)
        return pages.good
    finally:
        area.close()
        pages.session.close()
        print("     notices:", len(pages.notices))


def _list(pages: Run) -> bool:
    live = pages.area._store.live
    before = live.listed_at if live else None
    pages.ask("library", {"do": "storeList"})
    return pages.check("the store's list read again", lambda: live and live.listed_at != before)


def _unplayed(area: Any, number: int) -> bool:
    from hxhost.editor import module
    contract, facts = module("floor_store_contract"), module("floor_firmware")
    kinds = {kind for model in facts.store_models(area._store.firmware) for kind in contract.BLOCK_VARIANTS[model]}
    answers = [area._players.users(number, kind) for kind in kinds]
    return bool(answers) and all(a["state"] == "known" and not a["presets"] and not a["beside"] for a in answers)


def _number(area: Any, before: dict) -> Any:
    """The lowest free number no preset plays, or None. The presets are read already."""
    from hxhost.editor import module
    live, firmware = area._store.live, area._store.firmware
    store = firmware.store
    taken = set(before) | set(live.summary or ())       # (a number can hold only an amp's versions)
    kept = module("floor_capture_store")._migration_numbers(area.library, firmware, live.listing()[0])
    free = [n for n in range(store.lo, store.hi + 1) if n not in taken]
    number = next((n for n in free if n not in kept and _unplayed(area, n)), None)
    if number is None or getattr(store, "lite", False) or getattr(store, "amps", False):
        return number
    return number if number == free[0] else None        # (this store takes no number: a capture goes to the lowest free one)


@contextmanager
def _only(number: int) -> Iterator[None]:
    """While it lasts the editor's send code keeps every other number free, as it does for captures that wait to move there."""
    from hxhost.editor import module
    code = module("floor_capture_store")
    real = code._migration_numbers
    code._migration_numbers = lambda *_: dict.fromkeys(n for n in range(1, 129) if n != number)
    try:
        yield
    finally:
        code._migration_numbers = real


def _landed(pages: Run, before: dict) -> set:
    return set(pages.store()) - set(before)


def _capture(pages: Run, library: Any, nam: Path, before: dict) -> None:
    pages.ask("chosen", {"kind": "nam", "paths": [str(nam)]})
    if not pages.check("the .nam is in the library", lambda: library.entries()):
        return
    [identity] = library.entries()
    if not _list(pages):                                # (marks it, if the Floor has it)
        return
    if library.entries()[identity].get("floorStore"):
        pages.good = False
        print("FAIL this capture is on the Floor already: give another")
        return
    pages.area._players.read(pages.session.client, threading.Event())
    number = _number(pages.area, before)
    if not pages.check("a free number that no preset plays (all presets read)", lambda: number is not None, 0.01):
        return
    with _only(number):
        pages.ask("library", {"do": "storeSend", "id": identity})
        sent = pages.check("sent to a free number", lambda: len(pages.store()) == len(before) + 1)
    if not sent:
        print("     ", *pages.notices[-1:])
        return
    landed = _landed(pages, before)
    pages.check(f"it is number {number}", lambda: landed == {number}, 0.01)
    pages.check("the other numbers are as they were", lambda: before.items() <= pages.store().items())
    pages.ask("library", {"do": "storeRemove", "id": identity})
    if not pages.check("all presets read, then taken off", lambda: pages.store() == before, pages.long):
        print("     ", *pages.notices[-1:])


def _irs(pages: Run, wavs: list, before: dict, out: Path) -> None:
    from hxhost.players import numbers_played
    if not pages.check("which presets use the IR slots", lambda: pages.area._use.complete, pages.long):
        return
    free = [slot for slot in range(1, 128) if slot not in before and not pages.area._use.users([slot], pages.area._use.message())][:len(wavs)]
    played = numbers_played(pages.session.view.preset, pages.area._catalog, pages.area._plays_slot)
    if not pages.check("free slots that no preset plays", lambda: len(free) == len(wavs) and not played & set(free), 0.01):
        return
    pages.ask("chosen", {"kind": "irs", "paths": [str(wav) for wav in wavs]})
    if not pages.check(f"{len(wavs)} IRs into free slots", lambda: len(pages.irs()) == len(before) + len(wavs)):
        return
    new = sorted(set(pages.irs()) - set(before))
    pages.check("the other slots are as they were", lambda: before.items() <= pages.irs().items())
    pages.ask("chosen", {"kind": "irExport", "slots": new, "paths": [str(out)]})
    pages.check("exported again", lambda: len(list(out.glob("*.wav"))) == len(wavs))
    pages.check("the slots are read", pages.ready)
    pages.ask("clear", {"slots": new})
    pages.check("cleared", lambda: pages.irs() == before)


def _back(pages: Run, library: Any, store: dict, irs: dict) -> None:
    """Takes off what this run put there and has not taken off."""
    for slot in sorted(set(pages.irs()) - set(irs)):
        pages.check("the slots are read", pages.ready)
        pages.check("the presets too", lambda: pages.area._use.complete, pages.long)
        pages.ask("clear", {"slots": [slot]})
        pages.check("put back: a slot cleared", lambda: slot not in pages.irs())
    if set(pages.store()) - set(store):                 # (the library of this run has one capture)
        pages.ask("library", {"do": "storeRemove", "id": next(iter(library.entries()))})
        pages.check("put back: the capture taken off", lambda: pages.store() == store, pages.long)
    _list(pages)
    pages.check("the store is as it was", lambda: pages.store() == store)
    pages.check("the IR slots are as they were", lambda: pages.irs() == irs)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--nam", type=Path, required=True)
    parser.add_argument("--wav", type=Path, action="append", required=True)
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    asked = parser.parse_args()
    if missing := [file for file in (asked.nam, *asked.wav) if not file.is_file()]:
        parser.error(f"{len(missing)} of the files are not there")
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.main import Files, make_areas
        from hxhost.floorusb import usb_transport
        (data / "out").mkdir()
        files, transport = Files(asked.hx_edit, data), usb_transport()
        jobs = FloorJobs(transport)
        area = make_areas(jobs, FloorFacts(transport, jobs.tools, jobs.lock), files, data)[-1]
        good = run(transport, files, area, area.library, asked.nam, asked.wav, data / "out")
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
