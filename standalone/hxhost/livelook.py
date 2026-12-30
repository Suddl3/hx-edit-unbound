"""The live look: a look changed here goes to the Floor's screen at once, and to its card once it is a saved one. The work is
done by the Floor tools' own process (src/floor_live.py), which shares our link through the tools' pipe.

It writes the Floor's storage, so nothing here starts by a clock: only a look the player changed or saved does, and one that
waited (another capture's picture, a change made without a Floor) when a Floor has come or its captures are others; only with
settings.json "linkBridge" true, and only where a send from this folder says what is on the Floor (floor_live.wanted): without
that record the Floor's looks are not known here, and a whole table of them would be written over."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Optional

from .choices import Choices
from .editor import module

log = logging.getLogger(__name__)


CLOSING = 35.0                                          # s for the last look at the end: the tool may have to start and read first
AGAIN = 1.0                                             # seconds until a change that found no tool running is tried again


class LiveLooks:
    """library, memory_of: as floor_live.LiveLook's; library.folder must be ours. pipe: a ToolPipe. allowed(end): asked
    before each change, with the pipe up; end() ends the live look's tool, for one that needs the pipe itself (it takes one
    client). turn: held while this uses the pipe. more: LiveLook's own."""

    def __init__(self, pipe: Any, choices: Choices, library: Any, memory_of: Callable[[], Any],
                 allowed: Callable[[Callable], bool] = lambda end: True, turn: Optional[threading.Lock] = None, **more: Any):
        self._pipe, self._choices, self._piped = pipe, choices, False
        self._library, self._allowed, self._turn = library, allowed, turn or threading.Lock()
        self._look = module("floor_live").LiveLook(library, memory_of, settings=choices.settings, trace=lambda line: log.info("%s", line), **more)
        self._wake, self._stop, self._late, self._before = threading.Event(), False, False, None
        self._asked = False                             # a change that was not taken up yet
        self._worker = threading.Thread(target=self._run, name="live-look", daemon=True)
        self._worker.start()

    def view(self) -> dict:
        """What Art packs says of it."""
        return self._look.view()

    def changed(self) -> None:
        """A look is another one now (LooksArea's changed). Does not wait; quick changes become one."""
        self._asked = True
        self._wake.set()

    def waiting(self) -> None:
        """A look can be here that the Floor does not have. Does not wait; nothing is begun when there is none."""
        self._wake.set()

    def unfinished(self) -> bool:
        """Whether the end needs a moment: a look on its way, or one on the Floor's screen that is not saved."""
        look = self._look
        return module("link_proxy").wanted(self._choices.settings) and (self._asked or self._late or look.running() or self._left())

    def _left(self) -> bool:
        return module("floor_send").draft_on_floor(self._library.folder)

    def ending(self) -> bool:
        """The tool was told to end, and no start has been made since."""
        return self._before is not None

    def let_go(self) -> None:
        """By who has the turn: what waits is saved, the tool ends, the pipe is free."""
        look = self._look
        if look.running():
            self._before = look.failures, look.hold_until, look.gave_up
        look.release()
        if self._piped:
            self._pipe.stop()
            self._piped = False

    def close(self, there: bool = True) -> None:
        """Before the link closes: what waits is saved, the saved look takes the place of a draft on the Floor's screen, the
        tool ends. there: a Floor is."""
        self._asked = there and (self._asked or self._late or self._left())
        self._stop = True
        self._wake.set()
        self._worker.join(CLOSING)

    def _run(self) -> None:
        while True:
            self._wake.wait(AGAIN if self._late else None)
            self._wake.clear()
            if self._stop and not self._asked:
                break
            try:
                with self._turn:
                    asked = self._asked or self._late       # (else: whether something waits)
                    self._late = self._asked = False
                    if (asked or self._pending()) and self._ready():
                        self._forgive()
                        self._draft_of_before()
                        self._look.change()
                        self._late = not self._look.running() and not self._look.gave_up and self._wanted()
            except Exception:
                log.exception("the live look failed")
            if self._stop and not self._asked:
                break
        with self._turn:
            self.let_go()

    def _forgive(self) -> None:
        """LiveLook can take the end in let_go() for a failure of the tool, and then waits before it starts one again."""
        if self._before is not None:
            self._look.failures, self._look.hold_until, self._look.gave_up = self._before
            self._before = None

    def _pending(self) -> bool:
        return module("link_proxy").wanted(self._choices.settings) and self._look.pending()

    def _wanted(self) -> bool:
        return module("floor_live").wanted(self._library, self._choices.settings)

    def _draft_of_before(self) -> None:
        """A tool that ended left a look on the Floor's screen that was not saved: the saved one is not there, so it is sent."""
        look = self._look
        if self._left() and look.start() and look.on_floor is None:
            look.on_floor = "not saved"

    def _ready(self) -> bool:
        if not module("link_proxy").wanted(self._choices.settings):
            return False
        if not self._piped:
            try:
                self._pipe.start()
            except OSError as error:                    # HX Edit Unbound has it
                log.warning("no pipe for the Floor tools: %s", error)
                return False
            self._piped = True
        if self._wanted():
            return self._allowed(self._look.release)
        return True                                     # (LiveLook says why it does not run)
