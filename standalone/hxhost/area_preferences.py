"""The Preferences window (app/prefs.html): its answers go to the app as lines of their own, for it works without a page or a Floor.
What a change means is in preferences.py."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from .area import Area
from .choices import Choices
from .preferences import ART_PARTS, Preferences, Refused, of_state
from .tonekey import ToneKey
from .tooldesk import ToolDesk
from .view import SessionView

log = logging.getLogger(__name__)
NOT_KEPT = "This counts until the editor closes: it could not be written to the disk. Is it full?"


class PreferencesArea(Area):
    """gear(choice, then): shows gear as that, then calls then(). tools_changed(): the Floor tools' folder or file is another one.
    key: TONE3000's. desk: the tools that are fetched."""

    def __init__(self, choices: Choices, gear: Callable[[str, Callable[[], None]], None], tools_changed: Callable[[], None] = lambda: None,
                 key: Optional[ToneKey] = None, desk: Optional[ToolDesk] = None):
        super().__init__()
        self._desk = desk
        if desk:
            desk.moved = lambda: self._open and self._show()
        self._choices, self._tools_changed = choices, tools_changed
        self._preferences = Preferences(choices, lambda choice: gear(choice, self._show), key or ToneKey(choices.folder),
                                        desk.view if desk else list)
        self._open, self._shown, self._showing = False, None, threading.Lock()
        self.own = {"preferences": self._asked, "answer:settings": lambda page, value: None}
        self.chooses = {kind: self._chosen for kind in ("prefFolder", "prefFile")}

    def state(self, view: SessionView) -> dict:
        return of_state(self._choices.settings)

    def seen(self, view: SessionView) -> None:
        if told := self._choices.trouble:
            self._choices.trouble = None
            self.send({"type": "ask", "id": "settings:file", "title": "Settings", "buttons": ["OK"], "cancel": 0, "text": told[0], "detail": told[1]})
        if self._open:                                  # (the names and pictures of a Floor that came or went)
            self._show()

    # -- from the window
    def _asked(self, page: str, value: Any) -> None:
        what = value.get("what") if isinstance(value, dict) else None
        if what == "read":
            self._open = True
            self._show(again=True)
        elif what == "close":
            self._open = False
        elif what == "set":
            self._do(lambda: self._preferences.change(value.get("name"), value.get("value")), tools=value.get("name") == "forget")
        elif what == "tools" and self._desk:            # (stop: also from the strip that says how far a download is)
            do, name = value.get("do"), value.get("name")
            if do == "stop":
                self._desk.stop()
            elif do in ("get", "remove"):
                threading.Thread(target=self._fetched, args=(do, name), name="tools-" + do, daemon=True).start()
        elif what == "defaults":
            self._do(self._preferences.defaults, tools=True)

    def _fetched(self, do: str, name: Any) -> None:
        self._show(getattr(self._desk, do)(name) or "", True)

    def _chosen(self, value: dict) -> None:
        def choose() -> list:
            self._preferences.choose(value.get("id"), Path(value["paths"][0]))
            return []
        self._do(choose, tools=value.get("id") not in ART_PARTS)

    def _do(self, change: Callable[[], Optional[list]], tools: bool = False) -> None:
        note = ""
        try:
            messages = change() or []
        except Refused as error:
            self._show(str(error), True)
            return
        except OSError:                                 # (Choices has it all the same)
            log.exception("a choice was not kept")
            messages, note = [self._choices.options(), self._choices.prefs()], NOT_KEPT
        for message in messages:
            self.post(message, "workbench")
        self.refresh()                                  # (the pages' numbers and names are in their state)
        if tools:
            self._tools_changed()
        self._show(note, True)

    def _show(self, note: str = "", again: bool = False) -> None:
        """again: also when nothing is new (the window can show what was refused). From any thread, the last view last."""
        with self._showing:
            view = self._preferences.view()
            if again or view != self._shown:
                self._shown = view
                self.send({"type": "preferences", "preferences": view, "note": note})
