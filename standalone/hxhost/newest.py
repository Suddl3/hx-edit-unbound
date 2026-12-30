"""A picture that several threads ask for: whoever is late must not send an older one after a newer one."""
from __future__ import annotations

import threading
from collections.abc import Callable


class Newest:
    """Called after each change of what draw() shows: draw() then runs once more, begun after the change, on this thread or on the one
    that is at it. One at a time, and without a lock held, so draw() may ask others and wait for them."""

    def __init__(self, draw: Callable[[], None]):
        self._draw, self._lock = draw, threading.Lock()
        self._asked, self._at_it = 0, False

    def __call__(self) -> None:
        with self._lock:
            self._asked += 1
            if self._at_it:
                return
            self._at_it = True
        while True:
            with self._lock:
                drawn = self._asked
            try:
                self._draw()
            except BaseException:
                with self._lock:
                    self._at_it = False
                raise
            with self._lock:
                if self._asked == drawn:
                    self._at_it = False
                    return
