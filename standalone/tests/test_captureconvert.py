"""Tests for captureconvert, written from the behaviour description."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import time
from pathlib import Path

import pytest

import captureconvert as cc
from hxhost.editor import module

SIZE = 8192
REAL = module("floor_lite_store").converter_path()

# Does what the capture's text says, so that one script covers every outcome.
STAND_IN = """
import struct, sys, time
source, out = sys.argv[1], sys.argv[sys.argv.index("-o") + 1]
text = open(source, encoding="utf-8").read()
if text == "sleep":
    time.sleep(30)
if text == "refuse":
    print("warning: something first", file=sys.stderr)
    print()
    print("progress, still buffered when the refusal is written")
    sys.exit(f"{source}: two channels;\\n\\nnot supported \\u00e9\\n\\n")
if text == "refuse with path":
    import os
    sys.exit(f"cannot read {os.path.abspath(source)}")
if text == "silent":
    sys.exit(3)
if text == "no output":
    sys.exit(0)
data = text.encode("utf-8")
open(out, "wb").write(b"RIFF" + struct.pack("<I", 4 + len(data)) + b"WAVE" + data)
print("wrote " + out)
"""


def profile(weights: int = 1871, scale: float = 4.0, head: tuple[float, float, float] = (0.5, -0.5, 3.0)) -> bytes:
    """Data that starts like a capture and is zero after the header."""
    return struct.pack("<5f", *head, scale, weights / 1024).ljust(SIZE, b"\0")


@pytest.mark.parametrize("scale", [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0])
def test_nam_and_pedal_captures_are_recognised(scale: float) -> None:
    assert cc.is_nam_profile(profile(1871, scale))
    assert cc.is_nam_profile(profile(627, scale))
    assert cc.is_pedal_profile(profile(627, scale))
    assert not cc.is_pedal_profile(profile(1871, scale))


@pytest.mark.parametrize("data", [
    profile(1872),
    profile(scale=3.0),
    profile(scale=0.5),
    profile(scale=128.0),
    profile(627, scale=0.5),
    profile(627, scale=128.0),
    profile(scale=0.0),
    profile(scale=-4.0),
    profile(scale=float("inf")),
    profile(scale=float("nan")),
    profile(head=(0.25, -0.5, 3.0)),
    profile(head=(0.5, 0.5, 3.0)),
    profile(head=(0.5, -0.5, 8.0)),
    profile()[:-1],
    profile() + b"\0",
    b"",
    bytes(SIZE),
    bytearray(profile()),
    memoryview(profile()),
    "x" * SIZE,
    [0] * SIZE,
    None,
    8192,
])
def test_everything_else_is_not_a_capture(data: object) -> None:
    assert cc.is_nam_profile(data) is False
    assert cc.is_pedal_profile(data) is False


@pytest.fixture
def stand_in(tmp_path: Path) -> Path:
    path = tmp_path / "stand in \u00fc.py"
    path.write_text(STAND_IN, encoding="utf-8")
    return path


@pytest.fixture
def work(tmp_path: Path) -> Path:
    path = tmp_path / "work \u65e5\u672c"
    path.mkdir()
    return path


def make(folder: Path, name: str, text: str = "fine") -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def everything(folder: Path) -> set[Path]:
    return set(folder.rglob("*"))


def names(paths: list[str]) -> list[str]:
    return [Path(p).name for p in paths]


def test_outputs_follow_input_order_and_inputs_stay(tmp_path: Path, work: Path, stand_in: Path) -> None:
    src = tmp_path / "in \u00e9"
    files = [make(src, "Zed.NAM"), make(src, "cab.WAV", "w"), make(src, "old.Hir", "h"), make(src, "amp.nam")]
    before = [f.read_bytes() for f in files]
    out = cc.convert_batch([str(f) for f in files], work, stand_in)
    assert all(isinstance(p, str) for p in out)
    assert names(out) == ["Zed.wav", "cab.WAV", "old.Hir", "amp.wav"]
    assert Path(out[0]).read_bytes().startswith(b"RIFF")
    assert Path(out[1]).read_bytes() == b"w" and Path(out[2]).read_bytes() == b"h"
    assert [f.read_bytes() for f in files] == before
    folder = Path(out[0]).parent
    assert folder.parent == work
    assert everything(work) == {folder, *map(Path, out)}


def test_a_second_call_overwrites_nothing(tmp_path: Path, work: Path, stand_in: Path) -> None:
    source = make(tmp_path / "in", "a.nam", "first")
    first = cc.convert_batch([source], work, stand_in)
    source.write_text("second", encoding="utf-8")
    second = cc.convert_batch([source], work, stand_in)
    assert first != second
    assert Path(first[0]).read_bytes().endswith(b"first")


@pytest.mark.parametrize(("given", "expected"), [
    ("Caf\u00e9 [clean] {1}.nam", "Cafe (clean) (1).wav"),
    ("\u65e5\u672c.nam", "NAM.wav"),
    ("What\uff1f now.nam", "What now.wav"),
    ("Caf\u00e9 \u2013 \u00e9 \u2603.nam", "Cafe - e.wav"),
    ("a\u2014b\u2212c \u2018d\u2019 \u201ce\u201d.nam", "a-b-c 'd' e.wav"),
    ("  two \u2603  spaces .nam", "two spaces.wav"),
    ("CON.nam", "_CON.wav"),
    ("lpt1.v2.nam", "_lpt1.v2.wav"),
    ("dots. . .nam", "dots.wav"),
    ("x" * 40 + " END.nam", "x" * 40 + " END.wav"),
    ("\u00dcber [1] {2}.wav", "\u00dcber (1) (2).wav"),
])
def test_output_names(tmp_path: Path, work: Path, stand_in: Path, given: str, expected: str) -> None:
    # CON.nam and trailing dots cannot be made through every Windows path API.
    folder = tmp_path / "in"
    folder.mkdir()
    source = Path("\\\\?\\" + str(folder / given)) if os.name == "nt" and given.startswith(("CON", "lpt")) else folder / given
    source.write_text("fine", encoding="utf-8")
    assert names(cc.convert_batch([source], work, stand_in)) == [expected]


@pytest.mark.parametrize("pair", [("a.nam", "A.NAM"), ("a.nam", "a.wav"), ("[a].wav", "(a).wav"), ("\u00e9.nam", "e.nam")])
def test_clashing_names_are_refused_before_anything_is_made(
        tmp_path: Path, work: Path, stand_in: Path, pair: tuple[str, str]) -> None:
    files = [make(tmp_path / "one", pair[0]), make(tmp_path / "two", pair[1])]
    with pytest.raises(ValueError) as caught:
        cc.convert_batch(files, work, stand_in)
    assert reason_of(caught.value).startswith("Two files would get the same name")
    assert everything(work) == set()


def test_other_kinds_are_refused_before_anything_is_made(tmp_path: Path, work: Path, stand_in: Path) -> None:
    files = [make(tmp_path / "in", "a.nam"), make(tmp_path / "in", "b.mp3")]
    with pytest.raises(ValueError) as caught:
        cc.convert_batch(files, work, stand_in)
    assert reason_of(caught.value) == "b.mp3 is not a .nam, .wav or .hir file."
    assert everything(work) == set()


@pytest.mark.parametrize("missing", ["input", "converter"])
def test_missing_files(tmp_path: Path, work: Path, stand_in: Path, missing: str) -> None:
    files = [make(tmp_path / "in", "a.nam")]
    if missing == "input":
        files.append(tmp_path / "in" / "gone.wav")
    else:
        stand_in = tmp_path / "gone.py"
    with pytest.raises(FileNotFoundError):
        cc.convert_batch(files, work, stand_in)
    assert everything(work) == set()


def test_time_limit(tmp_path: Path, work: Path, stand_in: Path) -> None:
    files = [make(tmp_path / "in", "ok.nam"), make(tmp_path / "in", "slow.nam", "sleep")]
    started = time.monotonic()
    with pytest.raises(cc.ConversionTimeout):
        cc.convert_batch(files, work, stand_in, timeout=3)
    assert time.monotonic() - started < 15  # the 30 s sleeper was stopped, not waited for
    assert issubclass(cc.ConversionTimeout, ValueError)
    assert everything(work) == set()


def reason_of(error: BaseException) -> str:
    """What a caller shows: the part after the last empty line."""
    return str(error).split("\n\n")[-1]


@pytest.mark.parametrize(("text", "expected"), [
    ("refuse", "not supported \u00e9"),
    ("refuse with path", "cannot read bad.nam"),
    ("silent", "The converter stopped without saying why (exit code 3)."),
    ("no output", "The converter wrote no file."),
])
def test_refusal_gives_the_reason_alone(tmp_path: Path, work: Path, stand_in: Path, text: str, expected: str) -> None:
    files = [make(tmp_path / "in", "ok.nam"), make(tmp_path / "in", "bad.nam", text)]
    with pytest.raises(ValueError) as caught:
        cc.convert_batch(files, work, stand_in)
    assert not isinstance(caught.value, cc.ConversionTimeout)
    assert reason_of(caught.value) == expected
    assert everything(work) == set()


@pytest.mark.skipif(os.name != "nt", reason="Windows opens a console")
def test_no_console_window(tmp_path: Path, work: Path, stand_in: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []
    real_run = subprocess.run

    def spy(*args: object, **kwargs: object) -> subprocess.CompletedProcess:
        seen.append(kwargs.get("creationflags", 0))
        return real_run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    cc.convert_batch([make(tmp_path / "in", "a.nam")], work, stand_in)
    assert seen and all(flags & subprocess.CREATE_NO_WINDOW for flags in seen)


def small_capture(folder: Path, name: str, channels: int) -> Path:
    """A .nam file after the public format: one WaveNet layer array of A2's shape as nam2ir.py checks it, all weights zero."""
    layers = {"input_size": 1, "condition_size": 1, "channels": channels, "bottleneck": channels,
              "kernel_sizes": [6] * 14 + [15, 15] + [6] * 7, "dilations": [1, 3, 7, 17, 41, 101, 239] * 2 + [1, 13] + [1, 3, 7, 17, 41, 101, 239],
              "activation": [{"type": "LeakyReLU", "negative_slope": 0.01}] * 23, "layer1x1": {"active": True, "groups": 1},
              "head": {"out_channels": 1, "kernel_size": 16, "bias": True}}
    model = {"version": "0.5.4", "architecture": "WaveNet", "sample_rate": 48000,
             "config": {"layers": [layers], "head": None, "head_scale": 1.0},
             "weights": [0.0] * 1871}
    return make(folder, name, json.dumps(model))


@pytest.mark.skipif(not REAL.is_file(), reason="no helix-lt-nam beside this repository")
def test_real_converter_refusal(tmp_path: Path, work: Path) -> None:
    source = small_capture(tmp_path / "in \u00e9", "two [ch] \u65e5.NAM", channels=2)
    with pytest.raises(ValueError) as caught:
        cc.convert_batch([source], work, REAL)
    reason = reason_of(caught.value)
    assert reason and "\n" not in reason and str(tmp_path) not in str(caught.value)
    assert everything(work) == set()


@pytest.mark.skipif(not (REAL.parent / "sharc" / "nam_lite.py").is_file(),
                    reason="nam2ir.py needs sharc/nam_lite.py and sharc/nam_pack.py beside it")
def test_real_converter_result_is_recognised(tmp_path: Path, work: Path) -> None:
    source = small_capture(tmp_path / "in", "small \u00e9.NAM", channels=3)
    out = Path(cc.convert_batch([source], work, REAL)[0]).read_bytes()
    assert out[:4] == b"RIFF" and out[36:40] == b"data"
    assert cc.is_nam_profile(out[44:]) and not cc.is_pedal_profile(out[44:])


@pytest.mark.parametrize(("kind", "output"), [(".nam", ".wav"), (".hir", ".hir")])
def test_a_long_name_is_shortened_only_to_fit_the_path(tmp_path: Path, stand_in: Path, kind: str, output: str) -> None:
    deep = tmp_path / ("d" * 40)
    source = Path(("\\\\?\\" if os.name == "nt" else "") + str(tmp_path / ("start " + "x" * 150 + " END" + kind)))
    source.write_text("fine", encoding="utf-8")
    result = Path(cc.convert_batch([source], deep, stand_in)[0])
    assert len(str(result)) == 259 and result.is_file()
    assert result.name.startswith("start x") and result.name.endswith("x END" + output)


def test_a_work_folder_too_deep_for_any_name_is_refused(tmp_path: Path, stand_in: Path) -> None:
    source = make(tmp_path / "in", "a long enough name.nam")
    deep = tmp_path / ("d" * (230 - len(str(tmp_path))))
    with pytest.raises(ValueError) as caught:
        cc.convert_batch([source], deep, stand_in)
    assert reason_of(caught.value) == "The work folder's path is too long."
    assert not deep.exists()
