"""A thing for the session's worker that another thread waits for."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from .errors import FloorError
from .preset import PresetError


def on_worker(session: Any, do: Callable[[], Any], wait: float, refused: type[Exception]) -> Any:
    """What do() gives. refused(in words): the Floor is not there, it did not come to it within `wait` seconds, or do() failed.
    What was said not to be done is not done later either."""
    over, lock, answer = threading.Event(), threading.Lock(), {}

    def job() -> None:
        with lock:
            if "late" in answer:
                return
            answer["begun"] = True
        try:
            answer["value"] = do()
        except (FloorError, PresetError, refused) as error:
            answer["error"] = error
        finally:
            over.set()
    if not session.view.connected or session.view.preset is None:
        raise refused("The Floor is not connected.")
    session.ask(job)
    end = time.monotonic() + wait
    while not over.wait(0.2):
        with lock:
            if "begun" not in answer and (time.monotonic() > end or not session.view.connected):
                answer["late"] = True
                raise refused("The Floor did not answer.")
    if "error" in answer:
        raise refused(str(answer["error"])) from answer["error"]
    return answer.get("value")
