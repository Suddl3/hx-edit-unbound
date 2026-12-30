"""What every long job on the Floor shares: the editor's own Floor code over our link, and one job at a time."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from .toollink import ToolLink
from .transport import Transport
from .work import JobBusy, Work


class FloorJobs:
    """tools: the one ToolLink. lock: held for a whole job (a store session, a change of a setting, one IR); the editor's
    own classes take it as their job_lock. work: what must not be cut off. users: set by who can tell which blocks play a store number."""

    def __init__(self, transport: Transport):
        self.transport = transport
        self.lock, self.work = threading.Lock(), Work()
        self.users: Callable[[int, str], dict] = lambda number, variant: {"state": "unknown", "reason": "no-view"}
        self.tools = ToolLink(transport, busy=lambda: self._moving, pause=self._pause, closing=lambda: self.work.closing,
                              users=lambda number, variant: self.users(number, variant))
        self._moving = False                            # an IR job runs: no store request may come between its messages
        self._paused_until = 0.0
        self._asked, self._count = 0, threading.Lock()  # jobs the user waits for, now

    @contextmanager
    def irs(self, wait: float = 5.0) -> Iterator[None]:
        """For a job of IR messages. JobBusy if something else has the Floor all this time."""
        with self.turn(wait):
            self._moving = True
            try:
                yield
            finally:
                self._moving = False

    @contextmanager
    def turn(self, wait: float = 5.0) -> Iterator[None]:
        """Has the lock. JobBusy if something else has it all this time."""
        if not self.lock.acquire(timeout=wait):
            raise JobBusy("The Floor is busy with something else. Try again in a moment.")
        try:
            yield
        finally:
            self.lock.release()

    @contextmanager
    def asked(self) -> Iterator[None]:
        """Round a job the user waits for: one in the background gives way to all of it."""
        with self._count:
            self._asked += 1
        try:
            yield
        finally:
            with self._count:
                self._asked -= 1

    def give_way(self, stop: Any) -> None:
        """Between two parts of a job in the background: lets what the user asked for, and a store session, go first.
        stop: a threading.Event, or what has its is_set() and wait()."""
        while not stop.is_set() and (self._asked or time.monotonic() < self._paused_until):
            stop.wait(0.05)

    @contextmanager
    def first(self, wait: float = 5.0) -> Iterator[None]:
        """For a short store job: the IR job in the background lets it go before its next slot."""
        with self.asked():
            end = time.monotonic() + wait
            while self._moving and time.monotonic() < end:
                time.sleep(0.01)
            yield

    def _pause(self, on: bool, seconds: float) -> None:
        self._paused_until = time.monotonic() + seconds if on else 0.0
