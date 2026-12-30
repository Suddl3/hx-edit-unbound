"""Turns `.nam` captures into the files a NAM block of the Floor plays, and recognises their data."""
from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Iterable
from pathlib import Path

_PROFILE_BYTES = 8192
_HEADER = struct.Struct("<5f")  # 0.5, -0.5, channels, scale, weights / 1024
_A2_LITE_WEIGHTS = 1871
_PEDAL_WEIGHTS = 627
_SCALES = tuple(2.0**e for e in range(7))  # 1 to 64

_PATH_LIMIT = 259  # characters in a path on Windows without long-path support
_FOLDER_PREFIX = "converted-"
_FOLDER_LENGTH = len(_FOLDER_PREFIX) + 8  # mkdtemp adds eight characters
_SHORTEST_ROOM = 8  # fewer characters than this make no usable name
_PASSED_THROUGH = (".wav", ".hir")
_ROUND_BRACKETS = str.maketrans("[]{}", "()()")
_PLAIN_QUOTES = str.maketrans("\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u201f\u2212", "''''\"\"\"\"-")
_RESERVED_NAMES = re.compile(r"(CON|PRN|AUX|NUL|COM\d|LPT\d) *(\..*)?", re.IGNORECASE)
_CAPTURE = "capture.nam"  # the converter sees only this and _RESULT, never the caller's names
_RESULT = "result.wav"


class ConversionTimeout(ValueError):
    """The converter did not finish in time; the same capture may work later."""


def _weight_count(data: object) -> int | None:
    """The number of weights the header names, or None if `data` is no capture at all."""
    if not isinstance(data, bytes) or len(data) != _PROFILE_BYTES:
        return None
    first, second, channels, scale, thousands = _HEADER.unpack_from(data)
    if (first, second, channels) != (0.5, -0.5, 3.0):
        return None
    if scale not in _SCALES:
        return None
    return next((n for n in (_A2_LITE_WEIGHTS, _PEDAL_WEIGHTS) if thousands == n / 1024), None)


def is_nam_profile(data: object) -> bool:
    """Whether `data` is a converted capture, A2 Lite or pedal."""
    return _weight_count(data) is not None


def is_pedal_profile(data: object) -> bool:
    """Whether `data` is a converted pedal capture."""
    return _weight_count(data) == _PEDAL_WEIGHTS


def _legal_ascii_stem(stem: str) -> str:
    """`stem` in plain ASCII and legal on Windows; what has no such form is left out."""
    plain = unicodedata.normalize("NFKD", stem).translate(_PLAIN_QUOTES).translate(_ROUND_BRACKETS)
    plain = "".join("-" if unicodedata.category(c) == "Pd" else c for c in plain)
    plain = re.sub(r'[^ -~]|[<>:"/\\|?*]', "", plain)
    plain = re.sub(" +", " ", plain).lstrip(" ").rstrip(" .") or "NAM"
    return f"_{plain}" if _RESERVED_NAMES.fullmatch(plain) else plain


def _units(text: str) -> int:
    """The length of `text` as Windows counts it, in UTF-16 units."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _fit(stem: str, room: int) -> str:
    """`stem` cut in the middle if it is longer than `room`, because both ends tell captures apart."""
    if _units(stem) <= room:
        return stem
    head, tail = stem[:room // 2], stem[len(stem) - (room - room // 2):]
    while _units(head + tail) > room:  # characters outside the BMP count twice
        head, tail = (head[:-1], tail) if _units(head) > _units(tail) else (head, tail[1:])
    return head + tail


def _output_name(source: Path, room: int) -> str:
    """The file name `source` gets, at most `room` long. Raises ValueError for a kind that is not taken."""
    kind = source.suffix.lower()
    if kind == ".nam":
        stem, extension = _legal_ascii_stem(source.stem), ".wav"
    elif kind in _PASSED_THROUGH:
        stem, extension = source.stem.translate(_ROUND_BRACKETS), source.suffix
    else:
        raise ValueError(f"Could not convert the files.\n\n{source.name} is not a .nam, .wav or .hir file.")
    if room - len(extension) < min(_SHORTEST_ROOM, _units(stem)):
        raise ValueError("Could not convert the files.\n\nThe work folder's path is too long.")
    return _fit(stem, room - len(extension)) + extension


def _plan(sources: list[Path], room: int) -> list[tuple[Path, str]]:
    """Each input with its output name, after every check that needs nothing to be written."""
    planned = [(source, _output_name(source, room)) for source in sources]
    taken: set[str] = set()
    for source, name in planned:
        if not source.is_file():
            raise FileNotFoundError(f"Input file not found: {source}")
        if name.casefold() in taken:
            raise ValueError(f"Could not convert the files.\n\nTwo files would get the same name: {name}")
        taken.add(name.casefold())
    return planned


def _reason(output: str, folder: str, name: str, code: int) -> str:
    """The converter's last words, with the private folder and file name taken out."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return "The converter wrote no file." if code == 0 else f"The converter stopped without saying why (exit code {code})."
    last = lines[-1]
    quoted = (folder + os.sep).replace("\\", "\\\\")  # as repr() shows it, in an OSError text
    for form in (quoted, folder + os.sep, folder):
        last = last.replace(form, "")
    return last.removeprefix(f"{_CAPTURE}: ").replace(_CAPTURE, name)


def _convert(source: Path, target: Path, converter: Path, workspace: Path, timeout: float) -> None:
    """Runs the converter on a private copy of `source` and moves what it wrote to `target`."""
    with tempfile.TemporaryDirectory(prefix="capture-", dir=workspace) as folder:
        # The copy has a lower-case extension, which the converter needs to check the model's shape.
        shutil.copyfile(source, Path(folder, _CAPTURE))
        try:
            done = subprocess.run(
                [sys.executable, "-B", str(converter), _CAPTURE, "-o", _RESULT],
                cwd=folder, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace", timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise ConversionTimeout(f"Could not convert {source.name}.\n\nThe converter took longer than {timeout:g} s.") from None
        result = Path(folder, _RESULT)
        if done.returncode != 0 or not result.is_file():
            reason = _reason(done.stderr.strip() or done.stdout, folder, source.name, done.returncode)
            raise ValueError(f"Could not convert {source.name}.\n\n{reason}")
        result.replace(target)


def convert_batch(
    files: Iterable[str | os.PathLike[str]], workspace: str | os.PathLike[str],
    converter: str | os.PathLike[str], timeout: float = 30,
) -> list[str]:
    """Converts `.nam` files and copies `.wav`/`.hir` files into a new folder in `workspace`.

    Returns the new paths in input order. `timeout` is in seconds, for each file. If any file fails, nothing is left.
    """
    converter = Path(converter).resolve()
    if not converter.is_file():
        raise FileNotFoundError(f"Converter not found: {converter}")
    workspace = Path(workspace).resolve()
    room = min(255, _PATH_LIMIT - _units(str(workspace)) - _FOLDER_LENGTH - 2)  # 255: one name; 2: separators
    planned = _plan([Path(file) for file in files], room)
    workspace.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=_FOLDER_PREFIX, dir=workspace))
    try:
        for source, name in planned:
            if source.suffix.lower() == ".nam":
                _convert(source, folder / name, converter, workspace, timeout)
            else:
                shutil.copyfile(source, folder / name)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return [str(folder / name) for _, name in planned]
