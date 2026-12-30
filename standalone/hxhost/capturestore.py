"""The Floor's capture store as the pages see it: HX Unbound's own store code (src/floor_store_live.py) over our link,
made anew for each connection, so nothing of one link goes on over the next."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from typing import Any, Optional

from .capturelist import problem_words
from .editor import module
from .floorjobs import FloorJobs
from .toollink import read_floor
from .words import said_at

log = logging.getLogger(__name__)
LIST_TIME = 30                                          # s
LITE_VERSIONS = ("original", "light16", "light14", "pedal")


NO_FLOOR = "The Floor is not connected, or its store is not read yet."
NO_SAYING = "This Floor did not say that it has a capture store. HX Unbound's firmware has one."


class CaptureStore:
    """library: a nam_library.Library. settings: ours, with what the last Floor said (floor_firmware.STORE_SEEN). live: the
    store's floor_store_live.LiveStore while a Floor is there."""

    def __init__(self, jobs: FloorJobs, library: Any, settings: dict):
        self._jobs, self._library, self._settings = jobs, library, settings
        self.said = False                               # this Floor said what it is: HX Unbound's firmware, or a stock one's refusal
        self.firmware: Any = None                       # a floor_firmware.FloorFirmware; None: not known
        self.live: Any = None
        self._gone = threading.Event()

    def arrive(self, firmware: Any = None) -> None:
        """A Floor is there. firmware: what it said of itself, if that was asked already."""
        self.leave()
        unsaid: list = []
        self.firmware = firmware or read_floor(self._jobs.transport, unsaid=unsaid.append)
        self.said = not unsaid
        if module("floor_firmware").version_store(self.firmware):
            module("floor_amps").migrate(self._library)     # (our records only: older copies give their amp its number)
        self._gone = threading.Event()
        self.live = module("floor_store_live").LiveStore(self._jobs.tools, self._gone, job_lock=self._jobs.lock, trace=log.debug)
        self.live.note({"type": "floorStoreLive", "event": "ready"})

    def leave(self) -> None:
        self._gone.set()
        self.live = self.firmware = None

    @property
    def there(self) -> bool:
        """Whether this Floor has a store this program can use."""
        return self.live is not None and getattr(self.firmware, "store", None) is not None

    def status(self) -> tuple:
        """floor_firmware.store_status's (state, words)."""
        if self.live is None or self.firmware is None:
            return "unknown", NO_FLOOR if self.live is None else NO_SAYING
        state, words = module("floor_firmware").store_status(self.firmware)
        return state, words

    def read(self, done: Callable[[], None]) -> None:
        """Reads the store's list, between two IR slots where those are being read (its own code gives up on a busy link).
        Waits for that, and for the list."""
        live, firmware = self.live, self.firmware
        if live is None or getattr(firmware, "store", None) is None:
            return
        with self._jobs.first():
            live.read_list(self._library, firmware, done=done).join(LIST_TIME)

    def view(self, moving: Optional[dict] = None, sends: Iterable[tuple[str, int, bool]] = ()) -> dict:
        """The `library` message (workbench.library_view). moving: LiteMigration.view(). sends: (amp, the number it goes to, whether it
        can be taken back) of what was asked and is not over. The editor's checks learn from it what the store holds."""
        facts, pages = module("floor_firmware"), module("focus_view")
        firmware, live = self.firmware, self.live
        listed, source = live.listing() if live else (None, None)
        lite = facts.lite_store(firmware)
        pages.set_store_captures(lite, listed, pedal=facts.pedal_store(firmware))
        state, words = self.status()
        store: tuple = (state, words)
        if live:
            shown = getattr(firmware, "store", None) if state == "ready" or lite else None
            store += (bool(live.offered), (shown, listed, source, live.list_problem))
        if live and lite:
            store += ({version: (*facts.lite_store_status(firmware, version), list(facts.store_blocks(firmware, version)))
                       for version in LITE_VERSIONS},)
        workbench = module("workbench")
        if problem := workbench.library_problem(self._library):
            problem = problem_words(problem, self._library.folder, f"{workbench.LIBRARY_KEPT} {workbench.LIBRARY_AFTER}")
        view = workbench.library_view(self._library, problem, store, moving,
                                      shown=facts.store_shown(firmware, self._settings), amps=self._amps(firmware, live, listed, sends))
        return said_at(view, "problem.text")

    def _amps(self, firmware: Any, live: Any, listed: Any, sends: Iterable[tuple[str, int, bool]]) -> Optional[dict]:
        pages = module("focus_view")
        if live is None or not module("floor_firmware").version_store(firmware):
            pages.set_version_captures(None)
            return None
        pages.set_version_captures(live.summary, version_floor=True)
        entries = self._library.entries()               # (once for all: it looks at the file of every capture)
        view = module("floor_amps").amps_view(self._library, firmware, live.summary, listed, entries=entries, names=live.amp_names or {})
        view["inTurn"] = True                           # (the page then counts a number as taken from the click on)
        for identity, number, waits in sends:
            if row := view["rows"].get(identity):       # (a number that is spoken for is not offered)
                view["numbers"].setdefault(str(number), {"id": identity, "name": entries[identity].get("name", ""), "what": "amp"})
                if waits:
                    row["takeBack"] = number
        return view


def focus_store(view: dict) -> dict:
    """The `store` message of a `library` message's content, as FocusView.show_store makes it."""
    pages = module("focus_view")
    held = pages.STORE_CAPTURES
    return {"storeSlots": view["storeSlots"], "variants": view["floorStore"].get("variants"),
            "rows": [{key: row[key] for key in pages.FocusView.STORE_ROW_KEYS if key in row} for row in view["rows"]],
            "lite": bool(held["lite"]), "pedal": bool(held["pedal"])}
