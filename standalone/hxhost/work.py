"""What runs that must not be cut off when the window closes: sends, moves, imports. Each says itself in words for the player
while it runs; the app asks before it closes (CONTRACT.md 2, work)."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Optional

log = logging.getLogger(__name__)
LONGEST = 120.0                                         # s for what runs to stop, or to end, once the window closes
SETTLE = 45.0                                           # s for the rest after it: a look that is saved, the areas, the link
STEP = 0.1
CLOSING = "The editor is closing."


class JobBusy(Exception):
    """Another job has the Floor, or no new one may begin."""


class _Job:
    def __init__(self, text: str, detail: str, stop: Optional[Callable[[], None]]):
        self.text, self.detail, self.stop = text, detail, stop


class Work:
    """send(line) goes to the app, from any thread. unfinished: asked at the end, whether something short is still to be
    done that nobody is asked about."""

    def __init__(self) -> None:
        self.send: Callable[[dict], None] = lambda line: None
        self.unfinished: list[Callable[[], bool]] = []
        self.closing = False                            # nothing new begins
        self._jobs: list[_Job] = []
        self._lock, self._none = threading.Lock(), threading.Event()
        self._none.set()

    @property
    def busy(self) -> bool:
        return bool(self._jobs)

    @contextmanager
    def doing(self, text: str, detail: str = "", stop: Optional[Callable[[], None]] = None) -> Iterator[None]:
        """Round a job. stop(): its own orderly stop, which must not wait; without one it is waited for. JobBusy once the
        window has closed."""
        job = _Job(text, detail, stop)
        with self._lock:
            if self.closing:
                raise JobBusy(CLOSING)
            self._add(job)
        try:
            yield
        finally:
            self._remove(job)

    def follow(self, runs: Callable[[], bool], text: str, detail: str = "", stop: Optional[Callable[[], None]] = None) -> None:
        """A job that has been started on a thread of its own, for as long as runs()."""
        job = _Job(text, detail, stop)
        with self._lock:
            self._add(job)
            closing = self.closing

        def wait() -> None:
            try:
                while runs():
                    time.sleep(STEP)
            finally:
                self._remove(job)
        threading.Thread(target=wait, name="work", daemon=True).start()
        if closing:
            _stop(job)

    def ask(self, session: Any, job: Callable[[], None], text: str, detail: str = "") -> None:
        """A job for the session's worker that is not dropped when the window closes: it counts from now until it has run, or cannot
        run any more as the Floor is gone."""
        over = threading.Event()

        def do() -> None:
            try:
                job()
            finally:
                over.set()
        self.follow(lambda: not over.is_set(), text, detail)
        session.ask(do, dropped=over.set)

    def close(self) -> None:
        """The window has closed: the app is told how long the end may take, what runs stops in its own way and is waited for."""
        with self._lock:
            self.closing, jobs = True, list(self._jobs)
        if jobs or any(ask() for ask in self.unfinished):
            self.send({"type": "closing", "seconds": SETTLE + (LONGEST if jobs else 0)})
        for job in jobs:
            _stop(job)
        if not self._none.wait(LONGEST):
            log.error("cut off at the end: %s", " ".join(job.text for job in self._jobs))

    @property
    def busy(self) -> bool:
        return bool(self._jobs)

    def check(self) -> None:
        """Between two parts of a job that has no other stop: JobBusy once the window has closed."""
        if self.closing:
            raise JobBusy(CLOSING)

    # -- inside the lock, so the app hears of them in their order
    def _add(self, job: _Job) -> None:
        self._jobs.append(job)
        self._none.clear()
        self._tell()

    def _remove(self, job: _Job) -> None:
        with self._lock:
            self._jobs.remove(job)
            self._tell()
            if not self._jobs:
                self._none.set()

    def _tell(self) -> None:
        texts, details = ([*dict.fromkeys(filter(None, words))] for words in
                          ((job.text for job in self._jobs), (job.detail for job in self._jobs)))
        self.send({"type": "work", "text": " ".join(texts), "detail": " ".join(details), "stops": all(job.stop for job in self._jobs)})


def _stop(job: _Job) -> None:
    try:
        if job.stop:
            job.stop()
    except Exception:
        log.exception("a job was not told to stop")
