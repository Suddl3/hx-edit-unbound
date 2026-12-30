"""The command page's Global EQ: the Floor's settings, not the preset's, so no step of undo.

Each write is checked against the setting's range, read back and then shown; a change at the unit is followed.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from . import geq
from .area import Area
from .view import SessionView

log = logging.getLogger(__name__)

PAGE = "command"
NOT_THIS = "That does not fit here. Nothing was changed."
NOT_TAKEN = "The Floor did not take this value."
_READ = "geq read"                  # reads that wait are one


class GeqArea(Area):
    def __init__(self) -> None:
        super().__init__()
        self.asks = {"geq": self._asked}
        self._shown: Optional[dict] = None
        self._watching = self._connected = False

    def first(self, page: str) -> list[dict]:
        return [self._message()] if page == PAGE and self._shown is not None else []

    def state(self, view: SessionView) -> dict:
        if view.connected and not self._connected and self._shown is not None:
            self._read_soon()
        self._connected = view.connected
        return {}

    def _asked(self, value: Any) -> None:
        what = value.get("what") if isinstance(value, dict) else None
        if what == "read":
            self._watch()
            self._read()
        elif what == "set":
            number = value.get("id")
            fitting = geq.fits(number, value.get("value"))
            if fitting is None:
                self.say(NOT_THIS)
            else:
                self._write({number: fitting})
        elif what == "reset":
            self._write({s.number: s.default for s in geq.SETTINGS.values() if s.default is not None})
        else:
            self.say(NOT_THIS)

    def _write(self, values: dict) -> None:
        """WRITES STORAGE, one setting after the other, up to the first the Floor does not take."""
        try:
            for number, value in values.items():
                took = self.session.write_setting(number, value)
                if not geq.same(value, took):
                    log.warning("setting %d: asked %r, the Floor has %r", number, value, took)
                    self.say(NOT_TAKEN)
                    break
        finally:                                    # (also after a refusal: the page shows what the Floor has)
            self._watch()
            self._read_soon()

    def _watch(self) -> None:
        if not self._watching:
            self._watching = True
            self.session.watch_settings(self._told)

    def _told(self, setting: int) -> None:
        if setting in geq.SETTINGS:
            self._read_soon()

    def _read_soon(self) -> None:
        self.session.ask(self._read, merge=_READ)

    def _read(self) -> None:
        now = self.session.global_eq()
        self._shown = {"values": geq.held(now.on, now.values),
                       "ranges": {s.number: [s.lo, s.hi] for s in geq.SETTINGS.values() if not s.switch}}
        self.post(self._message(), PAGE)

    def _message(self) -> dict:
        return {"type": "geq", "geq": self._shown}
