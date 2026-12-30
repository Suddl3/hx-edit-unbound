"""Have the renderer play one take through a capture and its version, and put the pair where it can be listened to."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from versionjob import MISSING, NO_PYTHON, ProcessTree

_log = logging.getLogger(__name__)


class _Failure(Exception):
    """Why no pair came of it: the ``reason`` for the program and the words for the player."""

    def __init__(self, reason: str, words: str) -> None:
        super().__init__(words)
        self.reason = reason


class PairJob:
    """One rendering in a thread of its own, ending in exactly one call of ``on_event``.

    The renderer writes into a hidden work folder inside ``folder``; only a finished pair is renamed to ``folder / key``.
    A cancel that comes before the renderer's answer is accepted wins; a later one does nothing.
    """

    def __init__(self, folder: str | os.PathLike, key: str, spec: dict, on_event: Callable[[dict], None],
                 kept: Callable[[str], dict | None], find_python: Callable[[Path], str | None],
                 renderer: str | os.PathLike) -> None:
        self._folder, self._key, self._spec = Path(folder), key, dict(spec)
        self._on_event, self._kept, self._find_python = on_event, kept, find_python
        self._renderer = Path(renderer)
        self._lock = threading.Lock()
        self._cancelled = threading.Event()
        self._settled = False
        self._tree: ProcessTree | None = None
        self._thread = threading.Thread(target=self._work, name="pair-job", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        """Stop the renderer. Any thread, any time, any number of times."""
        with self._lock:
            if self._settled:
                return
            self._cancelled.set()
            if self._tree:
                self._tree.kill()

    def _work(self) -> None:
        try:
            state = {"done": True, "match": self._make()}
        except Exception as error:
            if not isinstance(error, _Failure):
                _log.exception("the pair job broke down")
                error = _Failure("failed", f"The pair could not be made: {error}")
            with self._lock:
                self._settled = True
                cancelled = self._cancelled.is_set()
            if cancelled:
                error = _Failure("cancelled", "Cancelled.")
            state = {"error": str(error), "reason": error.reason, "cancelled": cancelled}
        try:
            self._on_event(state)
        except Exception:
            _log.exception("the listener of a pair job failed")

    def _stop_if_cancelled(self) -> None:
        if self._cancelled.is_set():
            raise _Failure("cancelled", "Cancelled.")

    def _make(self) -> dict:
        fitter = Path(self._spec["fitter"])
        self._stop_if_cancelled()
        if not fitter.is_file():
            raise _Failure("no_script", f"This build lacks the training script {fitter.name}, so there is nothing to listen with.")
        python = self._find_python(fitter)
        self._stop_if_cancelled()
        if not python:
            raise _Failure(NO_PYTHON, MISSING)
        self._folder.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".making-", dir=self._folder))
        try:
            out = work / "out"
            out.mkdir()
            self._render(os.fspath(python), work / "spec.json", out)
            with self._lock:  # from here on a cancel is too late
                self._stop_if_cancelled()
                self._settled = True
            return self._publish(out, work / "old")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _render(self, python: str, spec_file: Path, out: Path) -> None:
        """Run the renderer to its end; raises unless its answer is that it worked."""
        spec_file.write_text(json.dumps({**self._spec, "out": str(out)}, default=os.fspath), encoding="utf-8")
        argv = [python, "-u", "-B", "-X", "utf8", os.fspath(self._renderer), os.fspath(spec_file)]
        with self._lock:  # a cancel waits here until there is something to kill
            self._stop_if_cancelled()
            tree = self._tree = ProcessTree(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace",
            )
        answer, last = None, ""
        for line in tree.lines():
            line = line.strip()
            last = line or last
            try:
                answer = json.loads(line)
            except (ValueError, RecursionError):
                pass
        self._stop_if_cancelled()
        answer = answer if isinstance(answer, dict) else {}
        if answer.get("ok") is not True:
            said = answer.get("error")
            raise _Failure("failed", str(said) if said else last or "The renderer stopped and said nothing.")

    def _publish(self, out: Path, aside: Path) -> dict:
        """Rename the finished folder into place. An older pair is held aside until the new one is known to be good."""
        target = self._folder / self._key
        replaced = target.exists()
        if replaced:
            target.rename(aside)
        placed = False
        try:
            out.rename(target)
            placed = True
            match = self._kept(self._key)
            if match is None:
                raise _Failure("failed", "The pair was made but cannot be read back.")
        except BaseException:
            if placed:
                target.rename(out)
            if replaced:
                aside.rename(target)
            raise
        return match
