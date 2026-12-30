"""standalone/parts/: the modules of the old names, where the new ones and the moved functions meet."""
import json
import struct
import sys
from pathlib import Path

import editor_doubles  # noqa: F401, I001  (its tests of src/ put src/ first)
import floor_inventory
import nam_catalog
import nam_inventory
import nam_library
import pytest
import sharedsettings
from captureconvert import _HEADER
from hxhost.editor import PARTS


def wav():
    data = _HEADER.pack(0.5, -0.5, 3, 4, 1871 / 1024).ljust(8192, b"\0")
    return b"RIFF" + struct.pack("<I4s4sIHHIIHH4sI", 36 + len(data), b"WAVE", b"fmt ", 16, 3, 1, 48000, 192000, 4, 32, b"data", len(data)) + data


def nam(gear="amp"):
    return json.dumps({"architecture": "WaveNet", "metadata": {"gear_type": gear}, "weights": []}).encode()


@pytest.fixture
def library(tmp_path):
    return nam_library.Library(tmp_path / "library")


def test_they_come_from_parts():
    for own in PARTS.glob("*.py"):
        assert Path(sys.modules[own.stem].__file__) == own


def test_a_kept_wav_is_known_by_its_samples(library, tmp_path):
    identity, new = library.add_data(wav(), "Made.wav")
    assert new and identity == floor_inventory.inspect_payload(wav())["contentId"]
    assert library.register_payload(identity, library.folder / f"{identity}.wav") == identity
    assert library.export(identity, tmp_path / "out").read_bytes() == wav()


def test_versions_and_the_floors_words_go_with_their_capture(library, tmp_path):
    identity, _ = library.add_data(nam(), "Made.nam")
    made, told = tmp_path / "light.nam", []
    made.write_bytes(nam("pedal"))
    library.subscribe(lambda: told.append(1))
    library.add_version(identity, "light16", made, error=0.01)
    library.set_default(identity, "light16")
    assert library.queue_floor_action(identity, "send") == nam_library.FLOOR_WAITING["send"]
    assert len(told) == 3 and [item["id"] for item in library.floor_queue()] == [identity]
    row = nam_library.library_row(identity, library.entries()[identity])
    assert (row["defaultVersion"], row["versions"][0]["quality"], row["gearLabel"]) == ("light16", "same", "Amp")
    with pytest.raises(KeyError):
        library.add_version("0" * 64, "light16", made)
    library.remove(identity)
    assert not list(library.folder.glob(identity + "*")) and library.entries() == {}


def test_what_is_wrong_with_the_catalog(library):
    assert library.catalog_problem() is None
    library.add_data(nam(), "Made.nam")
    assert library.catalog_problem() is None
    for damaged in (b"{", b"[]", b"\xff"):
        library.catalog.write_bytes(damaged)
        assert library.catalog_problem() == "its list of captures is damaged" and library.entries() == {}
        with pytest.raises(nam_library.CatalogError):
            library.set_instrument("0" * 64, "bass")
        assert library.catalog.read_bytes() == damaged
    library.catalog.unlink()
    library.catalog.mkdir()
    assert library.catalog_problem().startswith("its list of captures could not be opened: ")


def test_show_gear_as_is_one_write_and_keeps_the_rest(tmp_path, monkeypatch):
    file, writes = tmp_path / "settings.json", []
    write = nam_catalog.write_settings
    monkeypatch.setattr(sharedsettings, "SETTINGS", file)
    monkeypatch.setattr(nam_catalog, "write_settings", lambda settings: (writes.append(1), write(settings)))
    file.write_text('{"other": 1, "realGearArt": "D:/art"}', encoding="utf-8")
    assert nam_catalog.save_gear_choice("real-plain") and not nam_catalog.save_gear_choice("none")
    assert writes == [1] and json.loads(file.read_text(encoding="utf-8")) == {
        "other": 1, "showGearAs": "real-plain", "realNames": True, "realGearArt": {"folder": "D:/art", "variant": "plain"}}


def test_no_module_opens_a_link_of_its_own():
    assert nam_inventory.device_path() is None
