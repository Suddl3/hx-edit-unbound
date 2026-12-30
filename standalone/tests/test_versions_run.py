"""The versions of a capture through parts/ as the program puts it together: the real jobs, with small scripts in place of the training
scripts and the renderer; and the training tools' download, with a program of our own in place of git and pip."""
import json
import sys
import threading
import time
from pathlib import Path

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import nam_ab
import nam_level
import nam_optimize
import nam_tools
import pytest
import versionjob
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.editor import PARTS
from test_area_levels import Player, rigs  # noqa: F401
from test_floor_store_queue import add

SCRIPT = '''
import json, pathlib, sys, time
out = pathlib.Path(sys.argv[sys.argv.index("-o") + 1])
pathlib.Path(__file__).with_suffix(".seen").write_text(json.dumps(sys.argv[1:]))
print("%s", flush=True)
if pathlib.Path(__file__).with_name("wait").exists(): time.sleep(60)
out.write_%s
print("%s")
'''
LIGHT = SCRIPT % ("step 5/3000: held-out ESR 0.01 (best 0.01)", 'text(json.dumps({"architecture": "WaveNet", "weights": [2.0], "config": {}}))',
                  "[+] error against the teacher 0.10%")
PEDAL = SCRIPT % ("step 5/400: weighted error 0.5", 'bytes(b"RIFF" + bytes(60))', "held-out ESR 0.10%, pre-emphasis 0.2%")
RENDER = '''
import json, pathlib, sys
spec = json.loads(pathlib.Path(sys.argv[1]).read_text())
out = pathlib.Path(spec["out"])
for name in ("original", "pedal"): (out / (name + ".wav")).write_text("sound")
(out / "match.json").write_text(json.dumps({"lufs": -18}))
print(json.dumps({"ok": True}))
'''


@pytest.fixture
def rig(rigs, monkeypatch, tmp_path):  # noqa: F811
    tools = tmp_path / "fit" / "tools"
    tools.mkdir(parents=True)
    (tools / "nam_refine.py").write_text(LIGHT)
    (tools / "nam_pedal.py").write_text(PEDAL)
    (tmp_path / "renderer.py").write_text(RENDER)
    (tmp_path / "take.wav").write_bytes(b"take")
    monkeypatch.setattr(nam_optimize, "fit_folder", lambda converter: tools.parent)
    monkeypatch.setattr(versionjob, "training_python", lambda script, stop=None: sys.executable)
    monkeypatch.setattr(nam_tools, "view", lambda converter: {"ready": True, "removable": False})
    monkeypatch.setattr(nam_ab, "RENDERER", tmp_path / "renderer.py")
    monkeypatch.setattr(nam_ab, "RENDERS", tmp_path / "renders")
    monkeypatch.setattr(nam_ab, "pick_source", lambda *a, **k: {"path": str(tmp_path / "take.wav"), "name": "Made Up", "start": 0.0,
                                                                  "seconds": None, "peak": None})
    player = Player()
    rig = rigs(player=player)
    rig.player, rig.tools, rig.one = player, tools, add(rig.library, 1)
    rig.library.update(rig.one, gear="pedal")
    rig.ask("open", page="library")
    rig.until(lambda: rig.status().get("can_optimize"))
    return rig


@pytest.mark.parametrize("key, script, seen", [("light14", "nam_refine", ["--layers", "14", "--steps", "3000"]), ("pedal", "nam_pedal", ["--check", "-v"])])
def test_a_version_is_made_kept_and_heard(rig, key, script, seen):
    rig.ask("optimize", rig.one, key=key)
    rig.until(lambda: "is ready: it sounds the same" in rig.status()["text"], 20)
    version = rig.library.entries()[rig.one]["versions"][key]
    assert version["converter"].startswith(script + " ") and rig.library.version_path(rig.one, key).is_file()
    given = json.loads((rig.tools / f"{script}.seen").read_text())
    assert given[-len(seen):] == seen and not Path(given[2]).parent.exists()
    rig.ask("listen", rig.one, key="original")
    rig.until(lambda: rig.player.played == ["original"], 20)
    assert rig.status()["listen"]["match"]["lufs"] == -18
    rig.ask("listen", rig.one, key=key)                   # (kept: nothing is rendered again)
    rig.until(lambda: rig.player.played == ["original", "pedal"])


def test_a_version_that_is_cancelled(rig):
    (rig.tools / "wait").touch()
    rig.ask("optimize", rig.one, key="light16")
    rig.until(lambda: (rig.status()["optimize"] or {}).get("step") == 5, 20)
    assert rig.status()["busy"]
    rig.ask("optimizeCancel")
    rig.until(lambda: not rig.status()["busy"], 10)
    assert "Cancelled" in rig.status()["text"] and "error" not in rig.status()["optimize"]
    folder = Path(json.loads((rig.tools / "nam_refine.seen").read_text())[2]).parent
    assert not folder.exists() and not rig.library.entries()[rig.one].get("versions")


def test_what_parts_takes_from_src_is_there():
    assert nam_ab.RENDERER.is_file() and nam_level.MEASURER.is_file() and nam_tools.REQUIREMENTS.is_file() and nam_tools.requirements_hash()
    for module in (nam_ab, nam_level, nam_optimize, nam_tools):
        assert Path(module.__file__).parent == PARTS


class Download(nam_tools.ToolsJob):
    """One command in place of the whole download."""
    program = ""

    def work(self):
        self.lines, self.ended, self.problem = [], threading.Event(), None
        try:
            self.call([sys.executable, "-u", "-c", self.program], self.lines.append)
        except (RuntimeError, nam_tools.Cancelled) as error:
            self.problem = error
        self.ended.set()


@pytest.mark.parametrize("program, problem", [("print('one'); print('two')", None), ("print('errno 28'); raise SystemExit(1)", "disk is full")])
def test_a_command_of_the_download(monkeypatch, tmp_path, program, problem):
    monkeypatch.setattr(Download, "program", program)
    job = Download(tmp_path, lambda state: None)
    assert job.ended.wait(20)
    assert problem in str(job.problem) if problem else job.problem is None and job.lines == ["one\n", "two\n"]


def test_a_download_is_cancelled_with_all_it_started(monkeypatch, tmp_path):
    beat = tmp_path / "beat"
    child = f"import time\nwhile True: open({str(beat)!r}, 'a').write('.'); time.sleep(0.02)"
    monkeypatch.setattr(Download, "program", f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])")
    job, end = Download(tmp_path, lambda state: None), time.monotonic() + 20
    while not beat.exists():
        assert time.monotonic() < end
        time.sleep(0.01)
    job.cancel()
    assert job.ended.wait(10) and isinstance(job.problem, nam_tools.Cancelled)
    size = beat.stat().st_size
    time.sleep(0.3)
    assert beat.stat().st_size == size
