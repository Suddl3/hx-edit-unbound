"""Which Floor is connected and what firmware it runs, as far as it says so: one line for the app, whose window shows it (CONTRACT.md 1)."""
from __future__ import annotations

from typing import Optional

from .area import Area
from .floorfacts import FloorFacts
from .view import SessionView

NAME = "Helix Floor"                                    # (the one device floorusb looks for)
HX_UNBOUND, LINE_6 = "HX Unbound", "Line 6"


class DeviceArea(Area):
    """The Floor gives no version number that is read here, so none is said."""

    def __init__(self, facts: FloorFacts):
        super().__init__()
        self._facts = facts
        self._asked = False                             # the Floor of this connection was asked for its firmware
        self._told: Optional[dict] = None
        facts.learned.append(self._learned)

    def _learned(self) -> None:
        self._asked = True

    def seen(self, view: SessionView) -> None:
        if not view.connected and self._told and self._told["connected"]:
            self._asked = False
        line = {"type": "device", "name": NAME, "connected": view.connected, "firmware": self._firmware() if view.connected else ""}
        if line != self._told:
            self._told = line
            self.send(line)

    def firmware(self) -> Optional[str]:
        """What was told of the Floor that is there; None without one."""
        return self._told["firmware"] if self._told and self._told["connected"] else None

    def _firmware(self) -> str:
        """'' : not known."""
        if not self._asked or self._facts.unsaid:
            return ""
        return LINE_6 if self._facts.firmware is None else HX_UNBOUND
