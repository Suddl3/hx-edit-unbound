"""The training tools and the listening on each system, told which one it is: a venv's Python, the rename into place, the sound."""
import json
import types
from pathlib import Path

import pytest

from hxhost import platforms, whole

import nam_ab
import nam_tools

SYSTEMS = ("win32", "linux", "darwin")


def made_venv(folder, system):
    python = platforms.venv_python(folder, system)
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    (folder / nam_tools.MARKER).write_text(json.dumps({"requirements": nam_tools.requirements_hash()}), encoding="utf-8")
    return python


@pytest.mark.parametrize("system", SYSTEMS)
def test_the_training_tools_are_found_where_the_system_has_a_venvs_python(system, tmp_path, monkeypatch):
    monkeypatch.setattr(nam_tools, "SYSTEM", system)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("HX_EDIT_NAM_TRAIN_PYTHON", raising=False)
    python = made_venv(nam_tools.venv(), system)
    assert nam_tools.venv_python() == python
    assert nam_tools.whole(nam_tools.venv()) and nam_tools.python_state() == "ready"
    other = tmp_path / "other"                          # (another system's layout is no training Python here)
    made_venv(other, "linux" if system == "win32" else "win32")
    assert not nam_tools.whole(other)


def cloning(tmp_path, monkeypatch, refusals):
    """ToolsJob.scripts with a made-up git, the rename into place refused so many times."""
    refused, replace = [], Path.replace

    def refusing(self, target):
        if len(refused) < refusals:
            refused.append(self)
            raise PermissionError("a scanner has it open")
        return replace(self, target)

    def git(command, on_line=None):
        if command[1] == "clone":
            (Path(command[-1]) / "tools").mkdir(parents=True)

    monkeypatch.setattr(Path, "replace", refusing)
    folder = tmp_path / "scripts"
    monkeypatch.setattr(nam_tools, "fit_folder", lambda converter: folder)
    job = types.SimpleNamespace(converter=None, call=git, say=lambda **changes: None)
    return job, folder, refused


def test_the_scripts_are_put_in_place_though_refused_for_a_moment(tmp_path, monkeypatch):
    job, folder, refused = cloning(tmp_path, monkeypatch, 3)
    nam_tools.ToolsJob.scripts(job)
    assert len(refused) == 3 and (folder / "tools").is_dir() and not nam_tools.part_folder(None).exists()


def test_a_refusal_that_stays_is_still_told(tmp_path, monkeypatch):
    monkeypatch.setattr(whole, "PATIENCE", 0.05)
    job, folder, refused = cloning(tmp_path, monkeypatch, 10 ** 6)
    with pytest.raises(PermissionError):
        nam_tools.ToolsJob.scripts(job)
    assert len(refused) > 1 and not folder.exists()


@pytest.mark.parametrize("system", SYSTEMS)
def test_the_list_each_system_installs_from(system, tmp_path, monkeypatch):
    monkeypatch.setattr(nam_tools, "SYSTEM", system)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    given = []

    def pip(command, on_line=None):
        if "venv" in command:
            Path(command[-1]).mkdir(parents=True)
        else:
            given.append(Path(command[command.index("-r") + 1]))
            given.append(given[0].read_text(encoding="utf-8").splitlines())

    nam_tools.ToolsJob.python(types.SimpleNamespace(call=pip, say=lambda **changes: None, state={}, total=1))
    path, got = given
    original = nam_tools.REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    pinned = [line for line in original if line.startswith("torch==")]
    assert len(pinned) == 1 and pinned[0].endswith("+cpu")
    if system == "darwin":
        assert path != nam_tools.REQUIREMENTS
        assert got == [pinned[0].removesuffix("+cpu") if line == pinned[0] else line for line in original]
    else:
        assert path == nam_tools.REQUIREMENTS and got == original
    kept = json.loads((nam_tools.venv() / nam_tools.MARKER).read_text(encoding="utf-8"))
    assert kept["requirements"] == nam_tools.requirements_hash()     # (of the one file, whatever was installed from)


class Process:
    def __init__(self, command, **options):
        self.command, self.options, self.killed = command, options, False

    def poll(self):
        return None

    def kill(self):
        self.killed = True


@pytest.mark.parametrize("system, there, player", [
    ("darwin", (), "afplay"),
    ("linux", ("aplay", "pw-play", "paplay"), "/usr/bin/paplay"),
    ("linux", ("aplay", "pw-play"), "/usr/bin/pw-play"),
    ("linux", ("aplay",), "/usr/bin/aplay")])
def test_a_sound_is_played_with_the_systems_own_program_and_stopped(system, there, player, monkeypatch):
    monkeypatch.setattr(nam_ab, "SYSTEM", system)
    heard = nam_ab.Player(output_name=lambda: "Speakers", which=lambda name: f"/usr/bin/{name}" if name in there else None, popen=Process)
    heard.play(Path("a.wav"))
    process = heard.process
    assert process.command == [player, "a.wav"] and set(process.options) == {"stdin", "stdout", "stderr"}
    heard.stop()
    assert process.killed and heard.process is None


def test_linux_without_a_player_says_so(monkeypatch):
    monkeypatch.setattr(nam_ab, "SYSTEM", "linux")
    with pytest.raises(OSError, match="No program to play sound"):
        nam_ab.Player(output_name=lambda: None, which=lambda name: None, popen=Process).play(Path("a.wav"))


@pytest.mark.parametrize("system, said", [
    ("linux", "alsa_output.usb-Line_6_HELIX-00.analog-stereo\n"),
    ("darwin", json.dumps({"SPAudioDataType": [{"_items": [{"_name": "Built-in"}, {
        "_name": "HELIX", "coreaudio_default_audio_output_device": "spaudio_yes"}]}]}))])
def test_the_floor_as_the_default_output_is_refused(system, said, monkeypatch):
    monkeypatch.setattr(nam_ab, "SYSTEM", system)
    monkeypatch.setattr(nam_ab, "_asked", lambda command: said)
    with pytest.raises(OSError, match="the Floor") as refused:
        nam_ab.Player(popen=Process).play(Path("a.wav"))
    assert "Windows" not in str(refused.value)


@pytest.mark.parametrize("system", ("linux", "darwin"))
@pytest.mark.parametrize("said", ("", "[]", '{"SPAudioDataType": [1]}'))
def test_an_output_that_cannot_be_read_is_none_or_a_name_without_the_floor(system, said, monkeypatch):
    monkeypatch.setattr(nam_ab, "SYSTEM", system)
    monkeypatch.setattr(nam_ab, "_asked", lambda command: said)
    name = nam_ab.default_output()
    assert name is None or not any(word in name.lower() for word in nam_ab.FLOOR_OUTPUT)


def test_a_program_that_is_not_there_answers_nothing():
    assert nam_ab._asked(["no-such-program-here"]) == ""
