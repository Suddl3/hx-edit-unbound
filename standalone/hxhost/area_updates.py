"""Help > Check for Updates and Help > Release Notes: the newest firmware for the Floor beside the one it has, in words, and the page of it in
the player's own browser. Asked only when chosen; nothing is downloaded or installed (releases.py)."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Optional

from . import releases
from .area import Area
from .area_device import LINE_6
from .releases import NEWER, OLDER, SAME, NoRelease, Release

log = logging.getLogger(__name__)
ASKING = "Asking GitHub for the newest release…"
INSTALLS = "This editor does not download or install it: its page says how."
NO_FLOOR = "No Floor is connected, so there is nothing to compare it with."
STOCK = "Your Floor has Line 6's own firmware."
UNSAID = "Which release your Floor has is not known: its firmware does not say. The date tells whether this one came out after you made yours."


class UpdatesArea(Area):
    """floor(): what the Floor there says of its firmware (area_device.py): None without a Floor, "" where it is not known. release():
    the release it says it is, or "". newest: releases.newest. program: where this program's own releases are, or ""."""

    def __init__(self, floor: Callable[[], Optional[str]], release: Callable[[], str], newest: Callable[[str], Release] = releases.newest,
                 program: str = releases.PROGRAM):
        super().__init__()
        self._floor, self._release, self._newest, self._program = floor, release, newest, program
        self._asking = threading.Lock()                 # one question at a time
        self.own = {"updates": self._check, "releaseNotes": lambda page, value: self.send({"type": "releasePage", "url": releases.FIRMWARE})}

    def _check(self, page: str, value: Any) -> None:
        """value: this program's version, which only the app knows."""
        if self._asking.acquire(blocking=False):
            self.say(ASKING)
            threading.Thread(target=self._ask, args=(value if isinstance(value, str) else "",), name="updates", daemon=True).start()

    def _ask(self, version: str) -> None:
        try:
            text, detail, firmware = self._firmware()
            own, program = self._own(version)
            self.send({"type": "updates", "text": text, "detail": "\n\n".join(filter(None, (detail, own))),
                       "pages": [{"label": label, "url": url} for label, url in (("Open Release Page", firmware), ("Open Editor's Page", program)) if url]})
        except Exception:
            log.exception("the check for updates")
            self.say("The check for updates did not work. The editor's log says more.")
        finally:
            self._asking.release()

    def _firmware(self) -> tuple[str, str, str]:
        """(the outcome, more of it, the page to open or "")"""
        try:
            found = self._newest(releases.FIRMWARE)
        except NoRelease as error:
            log.warning("the newest firmware: %s", error.__cause__ or error)
            return "The newest firmware is not known.", str(error), releases.FIRMWARE if error.page else ""
        newest, floor = f"The newest release is {_named(found)}.", self._floor()
        there = self._release() if floor else ""
        beside = releases.compared(there, found.tag)
        if floor is None:
            return newest, NO_FLOOR, found.page
        if floor == LINE_6:
            return newest, f"{STOCK} {INSTALLS}", found.page
        if beside == SAME:
            return "Your Floor has the newest firmware.", newest, found.page
        if beside == NEWER:
            return "There is newer firmware for your Floor.", f"{newest} Your Floor has {there}. {INSTALLS}", found.page
        if beside == OLDER:
            return "Your Floor's firmware is newer than the newest release.", f"{newest} Your Floor has {there}.", found.page
        return newest, f"{UNSAID} {INSTALLS}", found.page

    def _own(self, version: str) -> tuple[str, str]:
        """(what is said of this program, the page of a newer one or "")"""
        said = f"This editor is version {version}." if version else ""
        if not self._program:
            return said, ""
        try:
            found = self._newest(self._program)
        except NoRelease as error:
            return f"{said} Whether there is a newer one is not known. {error}".strip(), ""
        beside = releases.compared(version, found.tag)
        if beside == NEWER:
            return f"{said} There is a newer one: {_named(found)}.".strip(), found.page
        return f"{said} {'That is the newest.' if beside in (SAME, OLDER) else f'The newest release is {_named(found)}.'}".strip(), ""


def _named(found: Release) -> str:
    return f"“{found.name}”, of {found.day}{' (marked as a preview there)' if found.early else ''}"
