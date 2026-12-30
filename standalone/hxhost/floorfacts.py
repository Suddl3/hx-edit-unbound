"""What the Floor says of itself at each connection, and the one sender of changes to its settings: shared by the areas."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Optional

from .editor import module
from .toollink import ToolLink, read_floor
from .transport import Transport

log = logging.getLogger(__name__)


class FloorFacts:
    """tools, lock: the one ToolLink and the lock of one long job at a time; whoever else sends through them gives its own.

    firmware (floor_firmware.FloorFirmware or None), reading (floor_settings.Reading) and changes
    (floor_settings_change.Changes, None where nothing was read) are new ones after each learn(), which then calls every
    learned(). unsaid: why the Floor did not say its firmware (toollink.read_floor), or "". changed(): something the settings page shows is different; on any thread, so it must not wait."""

    def __init__(self, transport: Transport, tools: Optional[ToolLink] = None, lock: Optional[threading.Lock] = None):
        self._transport = transport
        self.tools = tools or ToolLink(transport)
        self.lock = lock or threading.Lock()
        self.firmware: Any = None
        self.unsaid = ""
        self.reading: Any = None
        self.changes: Any = None
        self.learned: list[Callable[[], None]] = []
        self.changed: list[Callable[[], None]] = []
        self._gone = threading.Event()

    def learn(self) -> Any:
        """Asks the Floor: reads only. Returns the firmware. Raises a FloorError when the link goes."""
        self._gone.set()                                # (what still works for the connection before sends nothing more)
        self._gone = threading.Event()
        self.reading = module("floor_settings").Reading()
        unsaid: list[str] = []
        self.firmware = read_floor(self._transport, self.reading, unsaid.append)
        self.unsaid = unsaid[0] if unsaid else ""
        self.changes = self._new_changes() if self.reading.state == "read" else None
        log.info("the Floor: %s, its settings: %s", "HX Unbound" if self.firmware else self.unsaid or "stock", self.reading.state)
        self._tell(self.learned)
        return self.firmware

    def _new_changes(self) -> Any:
        changes = module("floor_settings_change").Changes(self.reading, self.tools, self._gone, job_lock=self.lock, trace=self.trace)
        changes.note({"type": "floorSettingsLive", "event": "ready"})
        changes.on_change = lambda: changes is self.changes and self._tell(self.changed)
        return changes

    def heard(self, setting: int, value: object) -> None:
        """The Floor's notice that a setting has another value: from its own menu, a pedal or one of our writes."""
        known = self.changes.values if self.changes else {}
        if setting in known and type(value) is type(known[setting]) and value != known[setting]:
            known[setting] = value
            self._tell(self.changed)

    @staticmethod
    def trace(line: dict) -> None:
        """The editor's own trace lines: never a value or a name in them."""
        log.info("%s", line)

    @staticmethod
    def _tell(hooks: list) -> None:
        for hook in hooks:
            try:
                hook()
            except Exception:
                log.exception("a part of the editor failed")
