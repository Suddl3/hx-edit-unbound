"""Tests for versionjob. The "programs" are small stand-ins that do what the capture file tells them."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

import versionjob
from versionjob import MISSING, NO_WINDOW, LightJob, OptimizeJob

STAND_IN = r'''
import json, os, subprocess, sys, time
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
here = Path(sys.argv[1]).parent
(here / "argv.json").write_text(json.dumps({"argv": sys.argv[1:], "unbuffered": sys.stdout.write_through}))
BEAT = "import sys,time\nfor _ in range(3000):\n    open(sys.argv[1], 'a').write('.'); time.sleep(0.02)\n"
for action, value in plan:
    if action == "print":
        print(value)
    elif action == "err":
        print(value, file=sys.stderr)
    elif action == "sleep":
        time.sleep(value)
    elif action == "await":
        while not (here / value).exists():
            time.sleep(0.01)
    elif action in ("child", "apart"):  # "apart": in a session of its own, out of the process group (POSIX)
        subprocess.Popen([sys.executable, "-c", BEAT, str(here / value)], stdout=sys.stdout, stderr=sys.stderr,
                         start_new_session=action == "apart")
        while not (here / value).exists():
            time.sleep(0.01)
    elif action == "write":
        Path(sys.argv[sys.argv.index("-o") + 1]).write_text("made")
    elif action == "exit":
        sys.exit(value)
'''


class Run:
    """One job against the stand-in, with every report it made."""

    def __init__(self, folder: Path, plan: list, kind: type = LightJob, layers: int = 16, steps: int = 3000,
                 find_python=lambda script: sys.executable, on_event=None, script: Path | None = None) -> None:
        self.folder = folder
        self.script = script or folder / "stand_in.py"
        if script is None:
            self.script.write_text(STAND_IN, encoding="utf-8")
        self.capture = folder / "capture.nam"
        self.capture.write_text(json.dumps(plan), encoding="utf-8")
        self.output = folder / "out.bin"
        self.events: list[dict] = []
        self.ended = threading.Event()
        self.extra = on_event
        self.job = kind(self.script, self.capture, self.output, layers, steps, self._event, find_python=find_python)

    def _event(self, state: dict) -> None:
        self.events.append(state)
        if "done" in state or "error" in state:
            self.ended.set()
        if self.extra:
            self.extra(state)

    def last(self, timeout: float = 20) -> dict:
        """The last report, after making sure it is the only one of its sort and nothing follows."""
        assert self.ended.wait(timeout), self.events
        self.job._thread.join(timeout)
        assert not self.job._thread.is_alive()
        finals = [e for e in self.events if "done" in e or "error" in e]
        assert finals == [self.events[-1]], self.events
        return finals[0]


def wait_for(condition, timeout: float = 20) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def assert_stopped(beat: Path) -> None:
    """The heartbeat file of a child process no longer grows."""
    time.sleep(0.2)
    size = beat.stat().st_size
    time.sleep(0.3)
    assert beat.stat().st_size == size


OK = [["write", None]]


def test_layers_command_and_result(tmp_path):
    run = Run(tmp_path, [
        ["print", "xx the full Lite: held-out ESR 0.02000; its first 16 layers alone: 0.05678"],
        ["print", "  é step 150/2000: held-out ESR 0.01500 (best 0.01200), 12 s"],
        ["print", "[+] done, error against the teacher 1.23% -> 0.45% (held-out ESR)"],
        ["write", None],
    ])
    final = run.last()
    assert final["done"] is True and "best" not in final and "error" not in final
    assert final["before"] == pytest.approx(0.0123) and final["after"] == pytest.approx(0.0045)
    assert (final["layers"], final["step"], final["steps"]) == (16, 150, 2000)
    assert any(e.get("best") == pytest.approx(0.012) and e["before"] == pytest.approx(0.02) for e in run.events)
    seen = json.loads((tmp_path / "argv.json").read_text())
    assert seen["argv"] == [str(run.capture), "-o", str(run.output), "--layers", "16", "--steps", "3000"]
    assert seen["unbuffered"] is True
    assert len({id(e) for e in run.events}) == len(run.events)


def test_layers_without_comparison_has_no_before(tmp_path):
    final = Run(tmp_path, [["print", "[+] error against the teacher 0.45% (held-out ESR)"], *OK], layers=23).last()
    assert final["after"] == pytest.approx(0.0045) and "before" not in final


def test_pedal_command_and_result(tmp_path):
    run = Run(tmp_path, [
        ["print", "step 50/400: weighted error 0.03000"],
        ["print", "step 100/400: weighted error 0.04000"],
        ["print", "wrote out.wav"],
        ["print", "held-out ESR 0.45%, pre-emphasis ESR 0.67%"],
        ["write", None],
    ], kind=OptimizeJob, layers=0, steps=400)
    final = run.last()
    assert final["done"] and final["esr"] == pytest.approx(0.0045)
    assert (final["layers"], final["step"], final["steps"]) == (0, 100, 400)
    assert [e["best"] for e in run.events if "best" in e][-1] == pytest.approx(0.03)
    seen = json.loads((tmp_path / "argv.json").read_text())
    assert seen["argv"] == [str(run.capture), "-o", str(run.output), "--check", "-v"]


def test_output_is_reported_while_the_program_runs(tmp_path):
    def seen(state):
        if state["step"] == 1:
            (tmp_path / "go").write_text("")

    run = Run(tmp_path, [["print", "step 1/10: held-out ESR 0.5 (best 0.5), 1 s"], ["await", "go"], *OK], on_event=seen)
    assert run.last()["done"]


def test_failure_gives_last_words_without_the_capture_folder(tmp_path):
    capture = str(tmp_path / "capture.nam")
    run = Run(tmp_path, [["print", "working"], ["err", f"Error: cannot read {capture!r} or {capture}"], ["err", ""], ["exit", 3]])
    final = run.last()
    assert final["cancelled"] is False and final["reason"] == "failed" and "done" not in final
    assert "cannot read 'capture.nam' or capture.nam" in final["error"]
    assert tmp_path.name not in final["error"]


def test_failure_without_any_words(tmp_path):
    final = Run(tmp_path, [["exit", 7]]).last()
    assert "7" in final["error"] and final["reason"] == "failed"


def test_success_without_output_file_is_an_error(tmp_path):
    final = Run(tmp_path, [["print", "all fine"]]).last()
    assert final["reason"] == "no_output" and "all fine" in final["error"] and final["cancelled"] is False


def test_missing_script(tmp_path):
    final = Run(tmp_path, OK, script=tmp_path / "gone.py").last()
    assert final["reason"] == "no_script" and "gone.py" in final["error"] and final["error"] != MISSING


@pytest.mark.parametrize("found", [None, ""])
def test_missing_python(tmp_path, found):
    final = Run(tmp_path, OK, find_python=lambda s: found).last()
    assert final["reason"] == versionjob.NO_PYTHON and final["error"] == MISSING and final["cancelled"] is False
    assert MISSING[0].isupper() and MISSING.endswith(".")


@pytest.mark.parametrize("find", [lambda s: 1 / 0, lambda s: str(Path(s).parent / "no-such-python")])
def test_unexpected_trouble_still_ends_with_one_report(tmp_path, find):
    assert Run(tmp_path, OK, find_python=find).last()["reason"] == "failed"


def test_a_failing_listener_does_not_stop_the_job(tmp_path):
    def broken(state):
        raise RuntimeError("listener")

    assert Run(tmp_path, OK, on_event=broken).last()["done"]


def test_cancel_before_the_process_starts(tmp_path):
    release = threading.Event()

    def find(script):
        release.wait(10)
        return sys.executable

    run = Run(tmp_path, OK, find_python=find)
    run.job.cancel()
    run.job.cancel()
    release.set()
    final = run.last()
    assert final["cancelled"] is True and final["reason"] == "cancelled" and final["error"]
    assert not (tmp_path / "argv.json").exists()


@pytest.mark.parametrize("delay", [0, 0.001, 0.005, 0.01, 0.02, 0.05])
def test_cancel_while_the_process_starts(tmp_path, delay):
    run = Run(tmp_path, [["child", "beat"], ["sleep", 30], *OK])
    time.sleep(delay)
    run.job.cancel()
    assert run.last(timeout=10)["cancelled"]
    if (tmp_path / "beat").exists():
        assert_stopped(tmp_path / "beat")


def test_cancel_while_running_stops_the_children_too(tmp_path):
    run = Run(tmp_path, [["child", "beat"], ["sleep", 30], *OK])
    wait_for((tmp_path / "beat").exists)
    threads = [threading.Thread(target=run.job.cancel) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
        assert not thread.is_alive()
    assert run.last(timeout=10)["cancelled"]
    assert_stopped(tmp_path / "beat")


def test_cancel_stops_a_child_that_left_the_group(tmp_path):
    run = Run(tmp_path, [["child", "near"], ["apart", "far"], ["sleep", 30], *OK])
    wait_for((tmp_path / "far").exists)
    run.job.cancel()
    assert run.last(timeout=10)["cancelled"]
    assert_stopped(tmp_path / "near")
    assert_stopped(tmp_path / "far")


ENDING = """
import sys, time
from pathlib import Path
from versionjob import LightJob

folder = Path(sys.argv[1])
job = LightJob(folder / "stand_in.py", folder / "capture.nam", folder / "out", 16, 10, print, find_python=lambda s: sys.executable)
while not (folder / "beat").exists():
    time.sleep(0.01)
"""


def test_a_program_that_ends_takes_its_job_with_it(tmp_path):
    (tmp_path / "stand_in.py").write_text(STAND_IN, encoding="utf-8")
    (tmp_path / "capture.nam").write_text(json.dumps([["child", "beat"], ["sleep", 30]]), encoding="utf-8")
    subprocess.run([sys.executable, "-B", "-c", ENDING, str(tmp_path)], cwd=Path(versionjob.__file__).parent, check=True,
                   timeout=20, env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}, capture_output=True)
    assert_stopped(tmp_path / "beat")


def test_cancel_from_the_listener(tmp_path):
    holder: list[Run] = []
    ready = threading.Event()

    def stop(state):
        ready.wait(5)
        holder[0].job.cancel()

    holder.append(Run(tmp_path, [["print", "step 1/10: held-out ESR 0.5 (best 0.5), 1 s"], ["sleep", 30]], on_event=stop))
    ready.set()
    assert holder[0].last(timeout=10)["cancelled"]


def test_cancel_after_the_end_changes_nothing(tmp_path):
    run = Run(tmp_path, OK)
    assert run.last()["done"]
    count = len(run.events)
    run.job.cancel()
    run.job.cancel()
    time.sleep(0.1)
    assert len(run.events) == count


def test_a_child_left_behind_neither_blocks_the_end_nor_survives(tmp_path):
    run = Run(tmp_path, [["child", "beat"], *OK])
    assert run.last(timeout=10)["done"]
    assert_stopped(tmp_path / "beat")


def make_venv(folder: Path) -> Path:
    python = folder / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_text("")
    return python


def fake_tools(monkeypatch, path) -> None:
    monkeypatch.setitem(sys.modules, "nam_tools", types.SimpleNamespace(venv_python=lambda: path))


def test_candidates_in_order_and_only_existing(tmp_path, monkeypatch):
    named, downloaded = tmp_path / "named.exe", tmp_path / "downloaded.exe"
    named.write_text("")
    downloaded.write_text("")
    local = make_venv(tmp_path / "checkout")
    monkeypatch.setenv("HX_EDIT_NAM_TRAIN_PYTHON", str(named))
    fake_tools(monkeypatch, downloaded)
    script = tmp_path / "checkout" / "tools" / "nam_refine.py"
    assert versionjob.python_candidates(script) == [str(named), str(downloaded), str(local), sys.executable]
    assert versionjob.python_candidates(tmp_path / "checkout" / "nam_refine.py")[2] == str(local)
    monkeypatch.setenv("HX_EDIT_NAM_TRAIN_PYTHON", str(tmp_path / "absent"))
    fake_tools(monkeypatch, None)
    assert versionjob.python_candidates(tmp_path / "other" / "x.py") == [sys.executable]


def test_candidates_survive_missing_tools_and_frozen_program(tmp_path, monkeypatch):
    monkeypatch.delenv("HX_EDIT_NAM_TRAIN_PYTHON", raising=False)
    monkeypatch.setitem(sys.modules, "nam_tools", None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert versionjob.python_candidates(tmp_path / "x.py") == []


def fake_packages(folder: Path, monkeypatch, torch: str = "", nam: bool = True) -> None:
    """Stand-ins for torch, scipy and nam on the path of the probed Python. Loading nam would fail."""
    bodies = {"torch": torch, "scipy": ""}
    if nam:
        bodies["nam"] = "raise SystemExit(9)"
    for name, body in bodies.items():
        (folder / "site" / name).mkdir(parents=True)
        (folder / "site" / name / "__init__.py").write_text(body)
    monkeypatch.setenv("PYTHONPATH", str(folder / "site"))


def only(monkeypatch, *paths) -> None:
    monkeypatch.setattr(versionjob, "python_candidates", lambda script: list(paths))


def test_usable_python_is_found_without_loading_nam(tmp_path, monkeypatch):
    fake_packages(tmp_path, monkeypatch)
    only(monkeypatch, str(tmp_path / "absent"), sys.executable)
    assert versionjob.training_python(tmp_path / "x.py") == sys.executable


@pytest.mark.parametrize("torch", ["raise ImportError", ""])
def test_unusable_python_is_passed_over(tmp_path, monkeypatch, torch):
    fake_packages(tmp_path, monkeypatch, torch=torch, nam=bool(torch))
    only(monkeypatch, sys.executable)
    if not torch and importlib.util.find_spec("nam"):
        pytest.skip("this Python has a real nam")
    assert versionjob.training_python(tmp_path / "x.py") is None


HANG_ONCE = """
import os, time
flag = os.path.join(os.path.dirname(__file__), "hung")
if not os.path.exists(flag):
    open(flag, "w").close()
    time.sleep(60)
"""


def test_hanging_python_is_passed_over(tmp_path, monkeypatch):
    fake_packages(tmp_path, monkeypatch, torch=HANG_ONCE)
    monkeypatch.setattr(versionjob, "PROBE_SECONDS", 3)
    only(monkeypatch, sys.executable, sys.executable)
    start = time.monotonic()
    assert versionjob.training_python(tmp_path / "x.py") == sys.executable
    assert 3 <= time.monotonic() - start < 30
    assert versionjob.PROBE_SECONDS == 3


def test_cancel_during_the_default_search(tmp_path, monkeypatch):
    fake_packages(tmp_path, monkeypatch, torch=HANG_ONCE)
    only(monkeypatch, sys.executable)
    run = Run(tmp_path, OK, find_python=None)
    wait_for((tmp_path / "site" / "torch" / "hung").exists)
    run.job.cancel()
    assert run.last(timeout=10)["cancelled"]


def test_probe_limit_and_window_flag():
    assert versionjob.PROBE_SECONDS == 180
    assert NO_WINDOW == getattr(subprocess, "CREATE_NO_WINDOW", 0)


def test_import_does_not_need_the_training_tools():
    code = "import sys; sys.modules['nam_tools'] = None; import versionjob"
    subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(versionjob.__file__).parent, check=True)
