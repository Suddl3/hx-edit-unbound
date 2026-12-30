import threading

import pytest

from hxhost import whole


def _two(folder):
    part, target = folder / "a.part", folder / "a.json"
    part.write_text("new"), target.write_text("old")
    return part, target


def test_a_file_somebody_reads_is_replaced_when_they_are_done(tmp_path):
    part, target = _two(tmp_path)
    reader = target.open()
    threading.Timer(0.2, reader.close).start()
    whole.put_in_place(part, target)
    assert target.read_text() == "new" and not part.exists()


def test_it_gives_up_and_says_so(tmp_path, monkeypatch):
    part, target = _two(tmp_path)
    monkeypatch.setattr(whole, "PATIENCE", 0.1)

    def refused(*_):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(whole.os, "replace", refused)
    with pytest.raises(PermissionError):
        whole.put_in_place(part, target)
    assert target.read_text() == "old"


def test_the_library_is_written_while_somebody_reads_it(tmp_path):
    from hxhost.shelf import open_library
    library = open_library(tmp_path / "library")
    library._write({"a": {"name": "One"}})
    reader = library.catalog.open()
    threading.Timer(0.2, reader.close).start()
    library._write({"a": {"name": "Two"}})
    assert "Two" in library.catalog.read_text(encoding="utf-8")
