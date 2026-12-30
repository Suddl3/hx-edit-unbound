"""Make another version of a capture of the library, one at a time, and keep the page told about it."""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

PEDAL = "pedal"
CLOSING_WAIT = 60  # seconds a cancelled job gets to end before its folder is left alone
_log = logging.getLogger(__name__)


@dataclass(eq=False)
class _Run:
    """The version being made. Its identity tells its reports from those of an earlier one."""

    identity: str
    key: str
    name: str
    label: str
    folder: Path
    output: Path
    mark: str
    job: object = None
    cancelled: bool = False
    ended: threading.Event = field(default_factory=threading.Event)  # the last report is in


class VersionMaker:
    """All runs on the program's thread, but for ``_hear`` (a job's thread) and ``_discard`` (its own)."""

    def __init__(self, library, tools, later: Callable, say: Callable[[str], None], changed: Callable[[], None], *,
                 explain: Callable[[dict], object] | None = None) -> None:
        self._library, self._tools, self._later = library, tools, later
        self._say, self._changed, self._explain = say, changed, explain
        self._run: _Run | None = None
        self._state: dict | None = None

    @property
    def busy(self) -> bool:
        return self._run is not None

    def state(self) -> dict | None:
        """A copy of what is known of the latest version made or being made."""
        return dict(self._state) if self._state else None

    def start(self, identity: str, key: str) -> bool:
        """Begin making version ``key`` of a capture. False if that cannot be done; KeyError for an unknown capture."""
        if self.busy:
            return False
        entry = self._library.entries()[identity]
        name = entry["name"]
        if not entry.get("canTrain", True):
            self._say(f"{name} was read back from a device, so there is no original file to train on.")
            return False
        if key == PEDAL and self._tools.for_gear(entry.get("gear")) is None:
            self._say(f"{name} is not a pedal, so a pedal version would make no sense.")
            return False
        folder = None
        try:
            folder = Path(tempfile.mkdtemp(prefix="version-"))
            (folder / "original").mkdir()  # apart from the output, whatever the original is called
            original = self._library.export(identity, folder / "original", original=True)
            plan = self._tools.plan(key, self._tools.converter())
            run = _Run(identity, key, name, self._tools.label(key), folder, folder / f"version{plan.suffix}", plan.mark)
            self._run, previous = run, self._state
            self._state = {"running": True, "id": identity, "key": key, "step": 0, "steps": plan.steps}
            try:
                run.job = plan.job(plan.script, original, run.output, plan.layers, plan.steps,
                                   lambda report: self._hear(run, report))
            except BaseException:
                self._run, self._state = None, previous
                raise
        except Exception as error:
            _log.exception("a version could not be started")
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            self._say(f"Making a version of {name} could not start: {error}")
            return False
        duration = "30 seconds" if key == PEDAL else "10 minutes"
        self._say(f"Making the {run.label} version of {name}. This takes about {duration}.")
        self._changed()
        return True

    def cancel(self) -> None:
        """Stop the running one. A result that has not been taken into the library yet is dropped."""
        run = self._run
        if not run:
            return
        if not run.cancelled:
            run.cancelled = True
            # Not left to ``later``, which may never run again. Not a daemon: a closing program waits for it.
            threading.Thread(target=self._discard, args=(run,), name="version-discard", daemon=False).start()
        run.job.cancel()

    def _discard(self, run: _Run) -> None:
        """Remove a cancelled run's folder once its job has ended, so that nothing still writes there."""
        if run.ended.wait(CLOSING_WAIT):
            shutil.rmtree(run.folder, ignore_errors=True)

    def _hear(self, run: _Run, report: dict) -> None:
        if "done" in report or "error" in report:
            run.ended.set()  # a job says this only when its processes are gone
        self._later(self._take, run, report)

    def _take(self, run: _Run, report: dict) -> None:
        """One report of a job, on the program's thread."""
        if run is not self._run:
            return
        report = self._explained(report)
        for key in ("step", "steps"):
            if key in report:
                self._state[key] = report[key]
        if "done" in report or "error" in report:
            self._finish(run, report)
        else:
            self._changed()

    def _explained(self, report: dict) -> dict:
        """The report with the program's own words in it; ``explain`` may answer with a report or just the text."""
        if not self._explain:
            return report
        try:
            answer = self._explain(dict(report))
        except Exception:
            _log.exception("a report could not be explained")
            return report
        if isinstance(answer, str):
            return {**report, "text": answer}
        return answer if isinstance(answer, dict) else report

    def _finish(self, run: _Run, report: dict) -> None:
        failure = None
        if run.cancelled or report.get("cancelled"):
            words = f"Cancelled the {run.label} version of {run.name}."
        elif report.get("done"):
            try:
                words = self._keep(run, report)
            except Exception as error:  # OSError, ValueError and KeyError are refusals; anything else must end the run too
                _log.exception("the library did not take a version")
                words = failure = f"The {run.label} version of {run.name} could not be kept: {error}"
        else:
            words = failure = report.get("text") or report.get("error")
        shutil.rmtree(run.folder, ignore_errors=True)
        self._run = None
        self._state["running"] = False
        if failure:
            self._state["error"] = failure
        self._say(words)
        self._changed()  # last: the next one may be started from in here

    def _keep(self, run: _Run, report: dict) -> str:
        """Put the result into the library; returns the sentence that says so."""
        error = report.get("esr", report.get("after"))
        self._library.add_version(run.identity, run.key, run.output, error=error, converter=run.mark)
        ending = "." if error is None else self._tools.quality(error)
        return f"The {run.label} version of {run.name} is ready{ending}"
