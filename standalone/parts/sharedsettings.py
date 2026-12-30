"""Single choices in the settings.json that HX Edit Unbound and the parts shared with it use."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

SETTINGS = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HX Edit NAM" / "settings.json"

# Windows refuses to open or replace a file for as long as someone else is doing the other.
_PATIENCE = 2.0
_PAUSE = 0.01
# Held from reading to writing, so that two changes cannot start from the same old file. Reentrant for writers that read.
_lock = threading.RLock()
_Result = TypeVar("_Result")


def load_settings() -> dict[str, Any]:
    """All settings; empty when the file is missing, unreadable or not a JSON object."""
    with _lock:
        try:
            raw = _read()
        except OSError:
            return {}
    return (None if raw is None else _parse(raw)) or {}


def _replace_file(mapping: dict[str, Any]) -> None:
    """Replace the whole file in one step, by way of a temporary file beside it."""
    text = json.dumps(mapping, indent=2)
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=SETTINGS.parent, prefix=SETTINGS.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        _patiently(lambda: os.replace(name, SETTINGS))
    finally:
        Path(name).unlink(missing_ok=True)  # already gone when the replacement worked


def save_setting(key: str, value: Any, write: Callable[[dict[str, Any]], None] = _replace_file) -> None:
    """Change one key and keep the rest.

    Raises OSError, changing nothing, when an existing file cannot be read: writing then would drop every other key.
    A damaged file is copied to `<name>.damaged` and started again.
    """
    with _lock:
        raw = _read()
        settings = {} if raw is None else _parse(raw)
        if settings is None:
            shutil.copyfile(SETTINGS, SETTINGS.with_name(SETTINGS.name + ".damaged"))
            settings = {}
        settings[key] = value
        write(settings)


def _read() -> bytes | None:
    """The file's content, or None when there is no file."""
    try:
        return _patiently(SETTINGS.read_bytes)
    except FileNotFoundError:
        return None


def _parse(raw: bytes) -> dict[str, Any] | None:
    """The JSON object in `raw`, or None when there is none."""
    try:
        found = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def _patiently(action: Callable[[], _Result]) -> _Result:
    """Run `action`, trying again for a short while if the file is in use."""
    deadline = time.monotonic() + _PATIENCE
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(_PAUSE)
