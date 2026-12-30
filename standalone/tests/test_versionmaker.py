"""Tests for versionmaker, with a library, tools and job classes that only remember what they are told."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from versionmaker import VersionMaker


class Job:
    made: list["Job"] = []

    def __init__(self, script, capture, output, layers, steps, on_event) -> None:
        self.script, self.capture, self.output = script, Path(capture), Path(output)
        self.layers, self.steps, self.tell = layers, steps, on_event
        self.cancels = 0
        Job.made.append(self)

    def cancel(self) -> None:
        self.cancels += 1

    def finish(self, **values) -> None:
        self.output.write_text("made")
        self.tell({"layers": self.layers, "step": self.steps, "steps": self.steps, "done": True, **values})

    def fail(self, **values) -> None:
        self.tell({"layers": self.layers, "step": 0, "steps": self.steps, "cancelled": False, "reason": "failed", **values})


class Library:
    def __init__(self) -> None:
        self.added: list = []
        self.refuse: Exception | None = None
        self.no_export: Exception | None = None
        self.items = {
            "a": {"name": "Amp", "gear": "amp"},
            "p": {"name": "Box", "gear": "pedal"},
            "back": {"name": "Read back", "gear": "pedal", "canTrain": False},
        }

    def entries(self) -> dict:
        return self.items

    def export(self, identity, folder, original=False) -> Path:
        assert original is True
        if self.no_export:
            raise self.no_export
        path = Path(folder) / "made.nam"  # a name that must not collide with the output
        path.write_text("original")
        return path

    def add_version(self, identity, key, path, error=None, converter=None) -> None:
        if self.refuse:
            raise self.refuse
        self.added.append((identity, key, Path(path).read_text(), error, converter))


class Tools:
    def converter(self) -> str:
        return "scripts"

    def plan(self, key, converter):
        assert converter == "scripts"
        pedal = key == "pedal"
        return SimpleNamespace(job=Job, script="train.py", layers=0 if pedal else 16, steps=400 if pedal else 3000,
                               suffix=".wav" if pedal else ".nam", mark=f"mark of {key}")

    def for_gear(self, gear):
        return "pedal" if gear == "pedal" else None

    def label(self, key) -> str:
        return "Pedal" if key == "pedal" else "Lite 16"

    def quality(self, error) -> str:
        return f": error {error}."


class Page:
    """The program around the maker: its thread is a queue that the test empties."""

    def __init__(self, **options) -> None:
        Job.made = []
        self.library, self.queue, self.said, self.changes = Library(), [], [], 0
        self.on_changed = None
        self.maker = VersionMaker(self.library, Tools(), lambda f, *a: self.queue.append((f, a)), self.said.append,
                                  self.changed, **options)

    def changed(self) -> None:
        self.changes += 1
        if self.on_changed:
            self.on_changed()

    def run(self) -> None:
        while self.queue:
            function, arguments = self.queue.pop(0)
            function(*arguments)

    def folder(self) -> Path:
        return Job.made[-1].output.parent


def test_nothing_yet():
    page = Page()
    assert page.maker.state() is None and not page.maker.busy
    page.maker.cancel()


@pytest.mark.parametrize("identity, key, about", [("a", "lite16", "10 minutes"), ("p", "pedal", "30 seconds")])
def test_start(identity, key, about):
    page = Page()
    assert page.maker.start(identity, key) is True
    job = Job.made[0]
    assert job.capture.read_text() == "original" and job.capture != job.output and not job.output.exists()
    assert job.output.suffix == (".wav" if key == "pedal" else ".nam")
    assert job.output.parent in job.capture.parents
    assert about in page.said[-1] and page.library.items[identity]["name"] in page.said[-1] and page.changes == 1
    assert page.maker.busy
    assert page.maker.state() == {"running": True, "id": identity, "key": key, "step": 0, "steps": job.steps}
    assert page.maker.state() is not page.maker.state()


def test_only_one_at_a_time_and_quietly():
    page = Page()
    page.maker.start("a", "lite16")
    said = list(page.said)
    assert page.maker.start("p", "pedal") is False
    assert page.said == said and len(Job.made) == 1


@pytest.mark.parametrize("identity, key", [("back", "lite16"), ("a", "pedal")])
def test_refused_with_a_sentence(identity, key):
    page = Page()
    assert page.maker.start(identity, key) is False
    assert page.said[-1].endswith(".") and not Job.made and page.maker.state() is None


def test_unknown_identity():
    with pytest.raises(KeyError):
        Page().maker.start("nobody", "pedal")


def test_original_that_cannot_be_written(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    page = Page()
    page.library.no_export = OSError("disk full")
    assert page.maker.start("a", "lite16") is False
    assert "disk full" in page.said[-1] and not list(tmp_path.iterdir()) and not page.maker.busy


def test_progress_passes_through_the_program_thread():
    page = Page()
    page.maker.start("a", "lite16")
    Job.made[0].tell({"layers": 16, "step": 150, "steps": 3000, "best": 0.1})
    assert page.maker.state()["step"] == 0
    page.run()
    assert page.maker.state()["step"] == 150 and page.changes == 2


@pytest.mark.parametrize("identity, key, values, error", [
    ("a", "lite16", {"after": 0.01, "before": 0.02}, 0.01), ("p", "pedal", {"esr": 0.03}, 0.03), ("a", "lite16", {}, None),
])
def test_done(identity, key, values, error):
    page = Page()
    page.maker.start(identity, key)
    folder = page.folder()
    Job.made[0].finish(**values)
    page.run()
    assert page.library.added == [(identity, key, "made", error, f"mark of {key}")]
    assert "ready" in page.said[-1] and page.said[-1].endswith(f": error {error}." if error is not None else ".")
    assert page.maker.state() == {"running": False, "id": identity, "key": key, "step": Job.made[0].steps, "steps": Job.made[0].steps}
    assert not page.maker.busy and not folder.exists()


@pytest.mark.parametrize("values", [{"error": "It broke."}, {"error": "raw", "text": "It broke."}])
def test_failure(values):
    page = Page()
    page.maker.start("a", "lite16")
    folder = page.folder()
    Job.made[0].fail(**values)
    page.run()
    assert page.said[-1] == "It broke." and page.maker.state()["error"] == "It broke."
    assert not page.library.added and not folder.exists() and not page.maker.busy


@pytest.mark.parametrize("explain", [
    lambda report: {**report, "text": "Get the tools."} if report.get("reason") == "no_python" else report,
    lambda report: "Get the tools." if report.get("reason") == "no_python" else None,
])
def test_explain(explain):
    page = Page(explain=explain)
    page.maker.start("a", "lite16")
    Job.made[0].fail(error="No Python.", reason="no_python")
    page.run()
    assert page.said[-1] == "Get the tools." == page.maker.state()["error"]


def test_cancel():
    page = Page()
    page.maker.start("a", "lite16")
    page.maker.cancel()
    assert Job.made[0].cancels == 1
    Job.made[0].fail(error="Cancelled.", cancelled=True, reason="cancelled")
    page.run()
    assert "ancel" in page.said[-1] and "error" not in page.maker.state() and not page.maker.busy
    page.maker.cancel()
    assert Job.made[0].cancels == 1


def test_cancel_wins_over_a_done_report_still_waiting():
    page = Page()
    page.maker.start("a", "lite16")
    Job.made[0].finish(after=0.01)
    page.maker.cancel()
    page.run()
    assert not page.library.added and "ancel" in page.said[-1]


@pytest.mark.parametrize("refusal", [OSError("full"), ValueError("full"), KeyError("full"), RuntimeError("full")])
def test_library_refuses(refusal):
    page = Page()
    page.library.refuse = refusal
    page.maker.start("a", "lite16")
    folder = page.folder()
    Job.made[0].finish(after=0.01)
    page.run()
    assert "full" in page.said[-1] and "full" in page.maker.state()["error"]
    assert not folder.exists() and not page.maker.busy


def test_next_one_from_within_the_last_change_and_old_reports_ignored():
    page = Page()
    page.maker.start("a", "lite16")
    first = Job.made[0]

    def again():
        if not page.maker.busy:
            page.on_changed = None
            assert page.maker.start("p", "pedal")

    page.on_changed = again
    first.finish(after=0.01)
    page.run()
    assert len(Job.made) == 2 and page.maker.busy
    before = (page.maker.state(), list(page.said), page.changes)
    first.tell({"step": 7, "steps": 9})
    first.fail(error="late")
    page.run()
    assert (page.maker.state(), page.said, page.changes) == before
    assert Job.made[1].capture.exists()


def gone_soon(folder: Path) -> bool:
    end = time.monotonic() + 5
    while folder.exists() and time.monotonic() < end:
        time.sleep(0.01)
    return not folder.exists()


@pytest.mark.parametrize("report_first", [False, True])
def test_cancel_while_closing_still_removes_the_folder(report_first):
    page = Page()  # its queue is never emptied: the program's thread is gone
    page.maker.start("a", "lite16")
    job, folder = Job.made[0], page.folder()
    ending = {"error": "Cancelled.", "cancelled": True, "reason": "cancelled"}
    if report_first:
        job.finish(after=0.01)
        page.maker.cancel()
    else:
        page.maker.cancel()
        time.sleep(0.2)
        assert folder.exists()  # the child may still be writing
        job.fail(**ending)
    assert gone_soon(folder)
    page.run()  # and if the program's thread does run after all
    assert not page.library.added and "ancel" in page.said[-1] and not page.maker.busy


CLOSING = """
import sys, threading, time
from pathlib import Path
from test_versionmaker import Job, Page

page = Page()
page.maker.start("a", "lite16")
job = Job.made[0]
print(page.folder())

def end_of_child():
    time.sleep(0.5)
    (job.output.parent / "late").write_text("still writing")
    job.fail(error="Cancelled.", cancelled=True)

threading.Thread(target=end_of_child, daemon=True).start()
page.maker.cancel()
"""


def test_folder_goes_even_if_the_program_ends_right_after_cancel():
    done = subprocess.run([sys.executable, "-B", "-c", CLOSING], cwd=Path(__file__).parent, capture_output=True, text=True,
                          check=True, timeout=30, env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    assert not Path(done.stdout.strip()).exists()
