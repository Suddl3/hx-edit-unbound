"""The session's one queue: what the Floor told, in order, then what the pages asked, in order."""
from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Hashable
from typing import Optional

Job = Callable[[], None]


class Inbox:
    def __init__(self) -> None:
        self._items: deque = deque()                    # [is an ask, merge key, job, dropped]
        self._changed = threading.Condition()

    def tell(self, job: Job) -> None:
        """Something of the Floor's: never held back."""
        self._put([False, None, job, lambda: None])

    def ask(self, job: Job, merge: Optional[Hashable] = None, dropped: Job = lambda: None) -> None:
        """A page's request. One with the merge key of the last request still waiting takes its place. dropped(): it was cleared."""
        with self._changed:
            waiting = next((item for item in reversed(self._items) if item[0]), None)
            if merge is not None and waiting is not None and waiting[1] == merge:
                waiting[2] = job
                return
            self._put([True, merge, job, dropped])

    def _put(self, item: list) -> None:
        with self._changed:
            self._items.append(item)
            self._changed.notify_all()

    def take(self, asks: bool = True, timeout: Optional[float] = None) -> Optional[Job]:
        """The first of the Floor's items, else, with asks, the first request (it is made on what the Floor has by now); None after
        timeout seconds."""
        def first():
            return next((item for item in self._items if not item[0]), self._items[0] if asks and self._items else None)
        with self._changed:
            if not self._changed.wait_for(first, timeout):
                return None
            item = first()
            self._items.remove(item)
            return item[2]

    @property
    def empty(self) -> bool:
        return not self._items

    def clear(self) -> None:
        with self._changed:
            gone = list(self._items)
            self._items.clear()
        for item in gone:
            item[3]()
