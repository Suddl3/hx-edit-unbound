"""Tests for sharedsettings. Every test works in a temporary LOCALAPPDATA."""

from __future__ import annotations

import importlib
import json
import os
import threading
from pathlib import Path

import pytest


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """The module, loaded afresh so that its path lies under the temporary folder."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    import sharedsettings

    module = importlib.reload(sharedsettings)
    assert module.SETTINGS.is_relative_to(tmp_path)
    return module


def put(settings, content: bytes) -> None:
    settings.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    settings.SETTINGS.write_bytes(content)


def test_the_file_is_under_localappdata(settings, tmp_path):
    assert settings.SETTINGS == tmp_path / "HX Edit NAM" / "settings.json"


@pytest.mark.parametrize("value", [None, ""])
def test_the_home_folder_serves_without_localappdata(tmp_path, monkeypatch, value):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    if value is None:
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
    else:
        monkeypatch.setenv("LOCALAPPDATA", value)
    import sharedsettings

    assert importlib.reload(sharedsettings).SETTINGS == tmp_path / "HX Edit NAM" / "settings.json"


# Reading


def test_reading_gives_the_mapping(settings):
    put(settings, '{"name": "Zoë", "n": 2}'.encode())
    assert settings.load_settings() == {"name": "Zoë", "n": 2}


def test_a_byte_order_mark_is_accepted(settings):
    put(settings, b'\xef\xbb\xbf{"n": 2}')
    assert settings.load_settings() == {"n": 2}


DAMAGED = [b"", b'{"a": 1', b"\xff\xfe\x00garbage", b"[1, 2]", b"null", b'"text"', b"[" * 100_000]


@pytest.mark.parametrize("content", DAMAGED, ids=range(len(DAMAGED)))
def test_a_damaged_file_reads_as_empty(settings, content):
    put(settings, content)
    assert settings.load_settings() == {}


def test_a_missing_or_unreadable_file_reads_as_empty(settings):
    assert settings.load_settings() == {}
    settings.SETTINGS.mkdir(parents=True)
    assert settings.load_settings() == {}


# Saving


def test_saving_creates_the_folder_and_keeps_other_keys(settings):
    settings.save_setting("a", 1)
    settings.save_setting("b", {"deep": [True, None, "é"]})
    settings.save_setting("a", 2)
    assert json.loads(settings.SETTINGS.read_text(encoding="utf-8")) == {"a": 2, "b": {"deep": [True, None, "é"]}}
    assert os.listdir(settings.SETTINGS.parent) == ["settings.json"]


def test_the_path_can_be_replaced(settings, tmp_path):
    settings.SETTINGS = tmp_path / "else" / "other.json"
    settings.save_setting("a", 1)
    assert settings.load_settings() == {"a": 1}
    assert settings.SETTINGS.exists()


def test_the_writer_can_be_replaced(settings):
    put(settings, b'{"kept": 1}')
    written = []
    settings.save_setting("a", 2, write=written.append)
    assert written == [{"kept": 1, "a": 2}]


@pytest.mark.parametrize("content", [b'{"a": 1', b"[1]"])
def test_a_damaged_file_is_set_aside_before_it_is_replaced(settings, content):
    put(settings, content)
    settings.save_setting("b", 2)
    assert settings.load_settings() == {"b": 2}
    assert settings.SETTINGS.with_name("settings.json.damaged").read_bytes() == content


def test_a_file_that_cannot_be_read_is_not_overwritten(settings, monkeypatch):
    put(settings, b'{"kept": 1}')

    def locked(self):
        raise PermissionError("in use")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", locked)
        written = []
        with pytest.raises(PermissionError):
            settings.save_setting("a", 2, write=written.append)
    assert written == [] and settings.load_settings() == {"kept": 1}


def test_a_short_lock_on_the_file_is_waited_out(settings, monkeypatch):
    put(settings, b'{"kept": 1}')
    real_read, real_replace, left = Path.read_bytes, os.replace, {"read": 3, "replace": 3}

    def busy(kind):
        if left[kind]:
            left[kind] -= 1
            raise PermissionError("in use")

    monkeypatch.setattr(Path, "read_bytes", lambda self: busy("read") or real_read(self))
    monkeypatch.setattr(os, "replace", lambda a, b: busy("replace") or real_replace(a, b))
    settings.save_setting("a", 2)
    assert settings.load_settings() == {"kept": 1, "a": 2}


@pytest.mark.parametrize("failing", ["fsync", "replace"])
def test_a_failed_write_leaves_the_old_file_and_nothing_else(settings, monkeypatch, failing):
    put(settings, b'{"kept": 1}')

    def full(*_):
        raise OSError("disk full")

    monkeypatch.setattr(os, failing, full)
    with pytest.raises(OSError):
        settings.save_setting("a", 2)
    assert settings.load_settings() == {"kept": 1}
    assert os.listdir(settings.SETTINGS.parent) == ["settings.json"]


def test_a_value_that_is_not_json_changes_nothing(settings):
    put(settings, b'{"kept": 1}')
    with pytest.raises(TypeError):
        settings.save_setting("a", object())
    assert settings.SETTINGS.read_bytes() == b'{"kept": 1}'
    assert os.listdir(settings.SETTINGS.parent) == ["settings.json"]


# Several threads


def test_threads_lose_nothing_and_readers_see_whole_files(settings):
    settings.save_setting("seed", "x" * 20_000)
    workers, rounds = 8, 15
    start, done = threading.Barrier(workers + 2), threading.Event()
    failures: list[BaseException] = []

    def guarded(action):
        def run():
            try:
                start.wait(10)
                action()
            except BaseException as error:  # a thread's failure must fail the test
                failures.append(error)

        return threading.Thread(target=run)

    def save(worker):
        for round_ in range(rounds):
            settings.save_setting(f"{worker}-{round_}", round_)

    def read_through_the_module():
        while not done.is_set():
            assert "seed" in settings.load_settings()

    def read_as_another_program():
        while not done.wait(0.001):
            try:
                raw = settings.SETTINGS.read_bytes()
            except PermissionError:  # Windows refuses for the instant of the replacement
                continue
            assert "seed" in json.loads(raw)

    writers = [guarded(lambda worker=worker: save(worker)) for worker in range(workers)]
    readers = [guarded(read_through_the_module), guarded(read_as_another_program)]
    for thread in writers + readers:
        thread.start()
    for thread in writers:
        thread.join(60)
    done.set()
    for thread in readers:
        thread.join(10)

    assert failures == []
    assert len(settings.load_settings()) == 1 + workers * rounds
