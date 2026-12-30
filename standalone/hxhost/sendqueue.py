"""What the player asked of the Floor's store, one after another in the order of his clicks: the store's own code gives a click up
that waits long for another one (src/floor_store_live.py)."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from typing import Optional

from .work import Work

log = logging.getLogger(__name__)
STORING, STORING_STOPS = "The captures on your Floor are being changed.", "The capture in hand is finished first, the others are not begun."
STEP = 0.1


@dataclass(eq=False)
class Turn:
    """key: the same one twice is one. run(): returns when it is over. taken(): it has its place, the first one too, and has not begun.
    waits(): it is not the first, so its row says that it waits. A ValueError, KeyError or OSError of these two takes the turn back.
    ends(why): it does not come to it, why in words."""
    key: Hashable
    run: Callable[[], None]
    waits: Callable[[], None] = lambda: None
    ends: Callable[[str], None] = lambda why: None
    taken: Callable[[], None] = lambda: None
    marked: threading.Event = field(default_factory=threading.Event)


class SendQueue:
    """hold(): something else has the store for long, nothing begins meanwhile. closing: the word for what waits when the program ends."""

    def __init__(self, work: Work, hold: Callable[[], bool], closing: str):
        self._work, self._hold, self._closing = work, hold, closing
        self._turns: list[Turn] = []
        self._now: Optional[Turn] = None
        self._changed = threading.Condition()
        self._over = False
        self._thread: Optional[threading.Thread] = None

    @property
    def busy(self) -> bool:
        with self._changed:
            return bool(self._now or self._turns)

    def keys(self) -> tuple[list[Hashable], list[Hashable]]:
        """(of the one in hand, of those that wait)."""
        with self._changed:
            return [self._now.key] if self._now else [], [turn.key for turn in self._turns]

    def add(self, turn: Turn) -> bool:
        """False: it waits or runs already, or the program ends."""
        with self._changed:
            if self._over or any(turn.key == other.key for other in (self._now, *self._turns) if other):
                return False
            first = not (self._now or self._turns)
            self._turns.append(turn)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="library-sends", daemon=True)
                self._thread.start()
        try:
            turn.taken()
            if not first or self._hold():
                turn.waits()
        except (ValueError, KeyError, OSError):
            self.take(lambda key: key == turn.key)
            raise
        finally:
            with self._changed:
                turn.marked.set()
                self._changed.notify_all()
        if first:
            self._work.follow(lambda: self.busy, STORING, STORING_STOPS, lambda: self.end(self.take(), self._closing))
        return True

    def take(self, wanted: Callable[[Hashable], bool] = lambda key: True) -> list[Turn]:
        """Takes out those that still wait and whose key is wanted. The one in hand goes on."""
        with self._changed:
            gone = [turn for turn in self._turns if wanted(turn.key)]
            self._turns = [turn for turn in self._turns if turn not in gone]
            return gone

    @staticmethod
    def end(gone: list[Turn], why: str) -> None:
        """Tells each of them that it does not come to it."""
        for turn in gone:
            turn.marked.wait()
            try:
                turn.ends(why)
            except Exception:
                log.exception("a send that waited")

    def close(self) -> None:
        self.end(self.take(), self._closing)
        with self._changed:
            self._over = True
            self._changed.notify_all()

    def _run(self) -> None:
        while True:
            with self._changed:
                while not self._turns or not self._turns[0].marked.is_set() or self._hold():
                    if self._over:
                        return
                    self._changed.wait(STEP if self._turns else None)
                self._now = self._turns.pop(0)
            try:
                self._now.run()
            except Exception:
                log.exception("a send")
            finally:
                with self._changed:
                    self._now = None
