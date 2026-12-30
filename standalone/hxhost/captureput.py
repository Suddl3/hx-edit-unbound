"""The library page's "Put on the Floor", "Use on the selected block", "Put on block" and "Preview": a capture of the library on the
selected NAM block, by its IR slot or its number in the Floor's store. The block is changed as by a capture dragged onto it
(area_edit.py); a preview is the desk's, the same one as on the TONE3000 page (previewdesk.py)."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, Optional

from .area_edit import NAM
from .editor import module
from .errors import FloorError, in_words
from .floorjobs import JobBusy
from .players import nam_at
from .previewdesk import SELECT as SELECT_LITE
from .previewdesk import Heard, PreviewDesk

log = logging.getLogger(__name__)
SELECT = "Select a NAM A2 Lite, Lite 16, Lite 14 or NAM Pedal block in the chain first (Back to the chain), then come back."
NO_PREVIEW = "NAM A2 Lite blocks of this Floor play from its capture store, so there is no preview. Put the capture on the Floor to hear it."
WAITS = "Waiting. It goes to the Floor after the ones before it."
KNOWN = 10.0                                            # s for a slot just written to be read as a capture


class CapturePut:
    """shelf: the LibraryArea. put({dsp, id, slot, engine}): EditArea's capture, on the session's worker. desk: without it there is no
    preview. say(text): the page's line."""

    def __init__(self, shelf: Any, put: Callable[[dict], None], desk: Optional[PreviewDesk] = None):
        self._shelf, self._put, self._desk = shelf, put, desk
        self.say: Callable[[str], None] = lambda text: None
        self._busy = False
        self.asks = {"load": self._load, "use": self._use, "useVersion": self._use}
        if desk:
            desk.library.tell = self._told
            self.asks |= {"pick": self._hear, "end": lambda _: desk.library.stop(), "replace": lambda slot: desk.library.agreed(int(slot))}

    def why_not(self) -> str:
        """Why no capture can go onto the selected block now, or ""."""
        view = self._shelf.session.view
        if not view.connected or view.preset is None or view.ids is None:
            return "The Floor is not connected."
        if self._shelf.floor()[0] is None:
            return "The Floor has not said yet what its NAM blocks play. Try again in a moment."
        return "" if nam_at(view.preset, view.selected)[0] in NAM else SELECT

    def status(self) -> dict:
        why, unheard = self.why_not(), self._why_unheard()
        found = {"can_install": not why, "can_audition": not why and not unheard, "why": {"install": why, "audition": "" if why else unheard}}
        if not self._desk:
            return found
        library = self._desk.library
        return {**found, "can_install": not why and library.playing is None, "trial": library.playing, "replace": library.replace,
                "busy": self._busy}

    def _why_unheard(self) -> str:
        """Why the selected NAM block can play no preview, or ""."""
        if not self._desk or not self._desk.fits(self._shelf.floor()[0]):
            return NO_PREVIEW
        view = self._shelf.session.view
        return "" if nam_at(view.preset, view.selected)[0] == module("floor_firmware").NAM_SYMBOL else SELECT_LITE

    def leave(self) -> None:
        """The page is closed: the block gets its own capture back."""
        self._busy = False
        if self._desk:
            self._desk.library.leave()

    def _told(self, text: Optional[str], busy: bool) -> None:
        self._busy = busy
        self.say(text or "")

    def _hear(self, identity: str) -> None:
        if why := self.why_not() or self._why_unheard():
            self.say(why)
            return
        store, library = module("floor_lite_store"), self._desk.library
        if not self._shelf.needs(identity, ["original"], "Hearing a capture", lambda: self._hear(identity)):
            return
        self._told("Making the capture ready…", True)
        try:
            name = self._shelf.library.entries()[identity].get("name") or "Capture"
            samples = store.payload_from_file(store.source_path(self._shelf.library, identity, "original"), "original")
        except Exception as error:                      # (whatever it is, the page's buttons come back)
            log.warning("a capture was not made ready: %s", error, exc_info=True)
            self._told(f"It cannot be heard: {in_words(error)}.", False)
            return
        library.caught.clear()                          # (one at a time)
        library.caught[identity] = Heard(name, samples)
        library.play(identity)

    def _use(self, identity: str, version: str = "original") -> None:
        engine = module("floor_firmware").VARIANT_BLOCKS.get(version)
        why, number = self.why_not(), engine and self._shelf.capture_number(identity, version)
        if why or number is None:
            self.say(why or "The Floor does not hold it yet: put it there first.")
            return
        session, view = self._shelf.session, self._shelf.session.view
        block = view.preset.block(view.selected)

        def put() -> None:
            self._put({"dsp": block.dsp, "id": view.ids.name_at(block.grid), "slot": number, "engine": engine})
            self.say("On the selected block. The preset is not saved." if nam_at(session.view.preset, block.grid) == (engine, number)
                     else "It was not put on the block.")
        session.refresh()                               # (the check of the request goes by the state)
        session.ask(put)

    def _load(self, identity: str) -> None:
        """STORAGE: into the lowest free IR slot, on a Floor whose NAM blocks play those."""
        if why := self.why_not():
            self.say(why)
            return
        if module("floor_firmware").lite_store(self._shelf.floor()[0]):
            self.say("This Floor keeps captures in its store: use Put on Floor of the version.")
            return
        if self._shelf.capture_number(identity, "original") is not None:
            self._use(identity)
            return
        self._to_slot(identity, self._block())

    def _to_slot(self, identity: str, block: tuple) -> None:
        if not self._shelf.needs(identity, ["original"], "Putting this capture on the Floor", lambda: self._to_slot(identity, block)):
            return
        self._shelf.in_turn(("slot", identity), lambda: self._bring(identity, block), lambda: self.say(WAITS),
                            lambda why: self.say(f"It was not put on the Floor: {why}"))

    def _block(self) -> tuple:
        view = self._shelf.session.view
        return view.undo.loads, view.selected

    def _bring(self, identity: str, block: tuple) -> None:
        """STORAGE. block: the one it was asked for."""
        store = module("floor_lite_store")
        self.say("Putting the capture on the Floor…")
        try:
            payload = store.payload_from_file(store.source_path(self._shelf.library, identity, "original"), "original")
            slot = self._shelf.put_in_slot(identity, payload)
        except (FloorError, JobBusy, OSError, ValueError, RuntimeError) as error:
            log.warning("a capture was not put on the Floor: %s", error)
            self.say(f"It was not put on the Floor: {in_words(error)}.")
            return
        end = time.monotonic() + KNOWN
        while self._shelf.capture_number(identity, "original") is None:
            if time.monotonic() > end:
                self.say(f"It is in IR slot {slot}. It is not read back yet: press Use on the selected block in a moment.")
                return
            time.sleep(0.05)
        if self._block() != block:
            self.say(f"It is in IR slot {slot}. Another block is selected now: press Use on the selected block to put it there.")
            return
        self._use(identity)
