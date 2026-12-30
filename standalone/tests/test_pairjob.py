"""Tests for pairjob and python_with, with a stand-in renderer that does what its spec says."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import versionjob
from pairjob import PairJob
from versionjob import python_with

RENDERER = r'''
import json, os, subprocess, sys, time
from pathlib import Path

spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
out = Path(spec["out"])
Path(spec["seen"]).write_text(json.dumps({
    "flags": [sys.flags.utf8_mode, sys.flags.dont_write_bytecode, sys.stdout.write_through], "spec": spec}))
for action, value in spec["plan"]:
    if action == "file":
        (out / value).write_text("sound")
    elif action == "say":
        print(value)
    elif action == "raw":
        sys.stdout.buffer.write(b"bad \xff byte\n")
    elif action == "err":
        print(value, file=sys.stderr)
    elif action == "sleep":
        time.sleep(value)
    elif action == "child":
        code = "import sys,time\nfor _ in range(3000):\n    open(sys.argv[1], 'a').write('.'); time.sleep(0.02)\n"
        subprocess.Popen([sys.executable, "-c", code, value], stdout=sys.stdout, stderr=sys.stderr)
        while not os.path.exists(value):
            time.sleep(0.01)
    elif action == "exit":
        sys.exit(value)
'''
GOOD = [["file", "a.wav"], ["say", "working é"], ["raw", None], ["say", '{"ok": true}'], ["err", "a late warning"]]


class Run:
    def __init__(self, tmp_path: Path, plan: list, find_python=lambda fitter: sys.executable, kept=None, fitter: bool = True,
                 key: str = "k") -> None:
        self.folder = tmp_path / "pairs"
        (tmp_path / "renderer.py").write_text(RENDERER, encoding="utf-8")
        if fitter:
            (tmp_path / "fitter.py").write_text("")
        self.seen = tmp_path / "seen.json"
        self.events: list[dict] = []
        self.ended = threading.Event()
        spec = {"fitter": str(tmp_path / "fitter.py"), "plan": plan, "seen": str(self.seen)}
        self.spec = dict(spec)
        self.kept_calls: list[str] = []
        kept = kept or (lambda key: {"files": sorted(p.name for p in (self.folder / key).iterdir())})

        def remember(key):
            self.kept_calls.append(key)
            return kept(key)

        self.job = PairJob(self.folder, key, spec, self._event, remember, find_python, tmp_path / "renderer.py")
        self.given = spec

    def _event(self, state: dict) -> None:
        self.events.append(state)
        self.ended.set()

    def last(self, timeout: float = 20) -> dict:
        assert self.ended.wait(timeout)
        self.job._thread.join(timeout)
        assert not self.job._thread.is_alive() and len(self.events) == 1
        return self.events[0]

    def left(self) -> list[str]:
        return sorted(p.name for p in self.folder.iterdir()) if self.folder.exists() else []


def old_pair(tmp_path: Path) -> None:
    (tmp_path / "pairs" / "k").mkdir(parents=True)
    (tmp_path / "pairs" / "k" / "old.wav").write_text("old")


def wait_for(condition) -> None:
    end = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.01)


def test_pair_is_made_and_replaces_the_old_one(tmp_path):
    old_pair(tmp_path)
    run = Run(tmp_path, GOOD)
    assert run.last() == {"done": True, "match": {"files": ["a.wav"]}}
    assert run.left() == ["k"] and run.kept_calls == ["k"] and run.given == run.spec
    seen = json.loads(run.seen.read_text())
    assert seen["flags"] == [1, 1, True]
    assert Path(seen["spec"]["out"]) != run.folder / "k"


def test_the_pair_appears_only_when_finished(tmp_path):
    run = Run(tmp_path, [["file", "a.wav"], ["sleep", 1], ["say", '{"ok": true}']])
    wait_for(run.seen.exists)
    assert not (run.folder / "k").exists()
    assert run.last()["done"]


@pytest.mark.parametrize("plan, words", [
    ([["say", '{"ok": false, "error": "no take"}'], ["say", "bye"]], "no take"),
    ([["say", "starting"], ["err", "Boom: it fell over"], ["err", ""], ["exit", 1]], "Boom: it fell over"),
    ([["say", '{"ok": true}'], ["say", '{"ok": false}']], '{"ok": false}'),
    ([["say", "[1]"]], "[1]"),
    ([["say", '{"ok": "yes"}']], '{"ok": "yes"}'),
    ([], "nothing"),
])
def test_failures_leave_nothing_new(tmp_path, plan, words):
    old_pair(tmp_path)
    run = Run(tmp_path, [["file", "a.wav"], *plan])
    final = run.last()
    assert words in final["error"] and final["reason"] == "failed" and final["cancelled"] is False and "done" not in final
    assert run.left() == ["k"] and [p.name for p in (run.folder / "k").iterdir()] == ["old.wav"]
    assert not run.kept_calls


@pytest.mark.parametrize("kept", [lambda key: None, lambda key: 1 / 0])
def test_a_pair_that_is_not_known_is_taken_back(tmp_path, kept):
    old_pair(tmp_path)
    run = Run(tmp_path, GOOD, kept=kept)
    assert run.last()["reason"] == "failed"
    assert run.left() == ["k"] and [p.name for p in (run.folder / "k").iterdir()] == ["old.wav"]


def test_missing_fitter_and_python(tmp_path):
    final = Run(tmp_path, GOOD, fitter=False).last()
    assert final["reason"] == "no_script" and "build" in final["error"]
    run = Run(tmp_path, GOOD, find_python=lambda fitter: None)
    final = run.last()
    assert final["reason"] == versionjob.NO_PYTHON and final["error"] == versionjob.MISSING and run.left() == []


def test_python_that_cannot_start(tmp_path):
    run = Run(tmp_path, GOOD, find_python=lambda fitter: str(tmp_path / "absent"))
    assert run.last()["reason"] == "failed" and run.left() == []


def test_cancel_before_start(tmp_path):
    release = threading.Event()

    def find(fitter):
        release.wait(10)
        return sys.executable

    run = Run(tmp_path, GOOD, find_python=find)
    run.job.cancel()
    run.job.cancel()
    release.set()
    final = run.last()
    assert final["cancelled"] and final["reason"] == "cancelled" and not run.seen.exists() and run.left() == []


def test_cancel_while_running(tmp_path):
    beat = tmp_path / "beat"
    run = Run(tmp_path, [["file", "a.wav"], ["child", str(beat)], ["sleep", 30]])
    wait_for(beat.exists)
    run.job.cancel()
    assert run.last(timeout=10)["cancelled"] and run.left() == []
    time.sleep(0.2)
    size = beat.stat().st_size
    time.sleep(0.3)
    assert beat.stat().st_size == size


def test_cancel_after_the_end(tmp_path):
    run = Run(tmp_path, GOOD)
    assert run.last()["done"]
    run.job.cancel()
    assert len(run.events) == 1 and run.left() == ["k"]


def test_python_with(tmp_path, monkeypatch):
    for name, body in {"good_one": "", "bad_one": "raise ImportError", "slow_one": "import time; time.sleep(30)"}.items():
        (tmp_path / f"{name}.py").write_text(body)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    pythons = [str(tmp_path / "absent"), sys.executable]
    assert python_with(["good_one", "json"], pythons) == sys.executable
    assert python_with(["good_one", "bad_one"], pythons) is None
    start = time.monotonic()
    assert python_with(["slow_one"], pythons, timeout=2) is None
    assert 2 <= time.monotonic() - start < 20
    # Remembered, a None too: nothing is started again.
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("asked again"))
    assert python_with(("good_one", "json"), pythons) == sys.executable
    assert python_with(["good_one", "bad_one"], pythons) is None
