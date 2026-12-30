"""Tells the Floor's echo of a change of ours from a change made at the unit."""
from __future__ import annotations

import time
from collections.abc import Callable, Hashable
from typing import Any, Optional

KEEP = 2.0                      # seconds an echo is waited for: the Floor does not tell a value it had already


class Echoes:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._sent: dict[Hashable, list] = {}           # key: [(value, when, was)], oldest first

    def sent(self, key: Hashable, value: Any, was: Any = None) -> None:
        """was: what was known there before."""
        self._sent.setdefault(key, []).append((value, self._clock(), was))

    def take(self, key: Hashable, value: Any) -> Optional[bool]:
        """None: not ours. Else whether it is the last one we sent."""
        fresh = [sent for sent in self._sent.pop(key, []) if self._clock() - sent[1] < KEEP]
        found = next((n for n, (v, *_) in enumerate(fresh) if v == value), None)
        rest = fresh if found is None else fresh[found + 1:]
        if rest:
            self._sent[key] = rest
        return None if found is None else not rest

    def waiting(self) -> dict:
        """key: [(value, was)] whose echo is still to come, oldest first. What the Floor tells now was before all of these."""
        return {key: values for key, sent in self._sent.items() if (values := [(v, was) for v, when, was in sent if self._clock() - when < KEEP])}

    def clear(self) -> None:
        self._sent.clear()
