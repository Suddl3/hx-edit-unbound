"""The player's library (parts/nam_library.py): what could lose or damage their files, or say something that is not so.
Every library lives in a temporary folder; the files are real ones, with made-up content."""
from __future__ import annotations

import base64
import errno
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import editor_doubles as e  # noqa: I001  (first: it keeps the editor's modules away from the user's folder)
import capturelibrary
import floor_lite_store
import nam_library
import pytest
from capturelibrary import CatalogError
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from nam_library import Library, check_nam, floor_cid, library_row, store_key
from test_lite_store_library import Listing, entry, payload, wav

on_windows = pytest.mark.skipif(os.name != "nt", reason="what Windows does")
PNG = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (64).to_bytes(4, "big") * 2 + bytes(9)


def nam(n: object = 1) -> bytes:
    return json.dumps({"architecture": "WaveNet", "weights": [n], "config": {}}).encode()


@pytest.fixture
def lib(tmp_path):
    assert Path(nam_library.__file__).parent == e.PARTS
    return Library(tmp_path / "own" / "NAM Library")


def add(library, n=1, name=None):
    return library.add_data(nam(n), f"{n}.nam", name=name or f"Capture {n}")[0]


def version(library, identity, key="light16", data=b'{"light": 1}', **more):
    made = library.folder.parent / "made"
    made.write_bytes(data)
    library.add_version(identity, key, made, **more)
    return library.version_path(identity, key)


def on_floor(library, key, number=40):
    cid = None if ":" not in key else "ab" * 16
    assert library.record_floor_result(key, "done", state="on-floor", idx=number, crc=5, cid=cid)


def stored(library):
    return json.loads(library.catalog.read_text("utf-8"))


def edit(library, identity, **fields):
    entries = stored(library)
    entries[identity].update(fields)
    library.catalog.write_text(json.dumps(entries), "utf-8")


def files(folder):
    """Everything in a library, to see that nothing changed."""
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file() and p.name != "catalog.lock"}


def told(library):
    calls = []
    library.subscribe(lambda: calls.append(1))
    return calls


def keep_wav(library, original=nam("original")):
    """A converted capture kept as a .wav with its original .nam beside it, as the other editor leaves it."""
    identity = library.add_data(wav(payload(seed=9)), "Kept.wav")[0]
    source = library.add_data(original, "o.nam")[0]
    entries = stored(library)
    del entries[source]
    entries[identity]["original"] = source
    library.catalog.write_text(json.dumps(entries), "utf-8")
    return identity, library.folder / f"{source}.nam"


def disk_is_full():
    raise OSError(errno.ENOSPC, "No space left on device")


def disk_full(monkeypatch):
    """The catalog cannot be replaced; everything else can be written."""
    real = os.replace

    def replace(source, target):
        if Path(target).name == "catalog.json":
            disk_is_full()
        return real(source, target)

    monkeypatch.setattr(capturelibrary.os, "replace", replace)


def furnished(library):
    """A capture with a version, a picture and marks of the Floor."""
    identity = add(library)
    version(library, identity)
    picture = library.add_picture(PNG)
    library.set_icon(identity, picture)
    on_floor(library, identity, 3)
    on_floor(library, identity + ":light16", 40)
    return identity, picture


def changes(library, identity, picture):
    made = library.folder.parent / "made"
    made.write_bytes(b"other bytes")
    full = entry(7, floor_cid(identity), kind=1)
    return {
        "icon": lambda: library.set_icon(identity, ""),
        "instrument": lambda: library.set_instrument(identity, "bass"),
        "default": lambda: library.set_default(identity, "light16"),
        "queue": lambda: library.queue_floor_action(identity, "remove"),
        "queue lite": lambda: library.queue_floor_action(identity + ":light16", "remove"),
        "result": lambda: library.record_floor_result(identity, "done"),
        "list": lambda: library.reconcile_floor_list([full]),
        "amp": lambda: library.change_amp(identity, lambda _: {"num": 1}),
        "add version": lambda: library.add_version(identity, "light16", made),
        "remove version": lambda: library.remove_version(identity, "light16"),
        "remove picture": lambda: library.remove_picture(picture),
        "remove": lambda: library.remove(identity),
    }


# --- a damaged, half-written or unreadable catalog

@pytest.mark.parametrize("damage", [lambda data: data[:len(data) // 2], lambda data: bytes(len(data)), lambda data: b"[]"],
                         ids=["half written", "zeros", "not a catalog"])
def test_a_damaged_catalog_refuses_every_change_and_keeps_every_file(lib, damage):
    identity, picture = furnished(lib)
    assert lib.catalog_problem() is None
    lib.catalog.write_bytes(damage(lib.catalog.read_bytes()))
    before, calls = files(lib.folder), told(lib)
    assert lib.catalog_problem() == "its list of captures is damaged"
    assert lib.entries() == {} and lib.floor_queue() == []
    for what, change in changes(lib, identity, picture).items():
        with pytest.raises(CatalogError):
            change()
        assert files(lib.folder) == before, what
    assert calls == []


def test_a_catalog_that_cannot_be_opened_is_not_called_damaged(lib, monkeypatch):
    assert lib.catalog_problem() is None                    # (none yet is no problem)
    lib.catalog.mkdir(parents=True)
    monkeypatch.setattr(capturelibrary, "FILE_WAIT", 0.05)
    assert lib.catalog_problem().startswith("its list of captures could not be opened: ")


def test_a_change_keeps_the_catalog_from_before_as_the_backup(lib):
    identity, _ = furnished(lib)
    before = lib.catalog.read_bytes()
    lib.remove_version(identity, "light16")
    assert (lib.folder / "catalog.json.bak").read_bytes() == before


# --- removing a capture

def test_removing_a_capture_takes_its_versions_and_nothing_of_another(lib):
    identity, picture = furnished(lib)
    lib.set_default(identity, "light16")
    other = add(lib, 2)
    keep = version(lib, other)
    lib.remove(identity)
    assert list(lib.entries()) == [other] and keep.is_file()
    assert not list(lib.folder.glob(identity + "*"))
    assert (lib.pictures / f"{picture}.png").is_file()      # (an uploaded picture is for any capture)
    assert lib.store_owner(floor_cid(identity)) is None
    assert lib.store_owner(bytes.fromhex("ab" * 16), 2) is None
    assert add(lib) == identity                             # added again: nothing of the old one comes back
    row = lib.entries()[identity]
    assert row["versions"] == {} and lib.default_version(identity) == "original"
    assert not {"floorStore", "floorLite", "icon"} & set(row)


@pytest.mark.parametrize("call", [
    lambda lib, gone: lib.record_floor_result(gone, "done", state="on-floor", idx=1),
    lambda lib, gone: lib.change_amp(gone, lambda _: {"num": 1}),
    lambda lib, gone: lib.remove_version(gone, "light16"),
], ids=["a result", "an amp record", "a version removed"])
def test_what_arrives_for_a_removed_capture_does_not_bring_it_back(lib, call):
    gone = add(lib)
    lib.remove(gone)
    before = files(lib.folder)
    assert call(lib, gone) is False
    assert files(lib.folder) == before


def test_a_version_made_for_a_capture_removed_meanwhile_leaves_no_file(lib):
    gone = add(lib)
    lib.remove(gone)
    with pytest.raises(KeyError):
        version(lib, gone)
    assert not list(lib.folder.glob(gone + "*"))


def test_removing_a_capture_takes_what_was_left_beside_it(lib):
    identity, other = add(lib), add(lib, 2)
    for name in (f"{identity}.light16.nam.part", f"{identity}.nam.part", f"{identity}.pedal.wav.gone",
                 f"{other}.light16.nam.part"):
        (lib.folder / name).write_bytes(b"left")
    assert lib.remove_many(iter([identity, "*"])) == 1
    assert not list(lib.folder.glob(identity + "*"))
    assert (lib.folder / f"{other}.light16.nam.part").is_file()


def test_a_picture_that_cannot_be_written_leaves_nothing(lib, monkeypatch):
    real = Path.write_bytes

    def half(self, data):
        real(self, data[:3])
        disk_is_full()

    monkeypatch.setattr(Path, "write_bytes", half)
    with pytest.raises(OSError):
        lib.add_picture(PNG)
    assert list(lib.pictures.iterdir()) == []


# --- versions: making, replacing, removing

@pytest.mark.parametrize("identity, key, data", [
    (None, "light16", b""), (None, "light12", b"x"), ("../../made", "light16", b"x"),
], ids=["empty", "unknown kind", "a path as the identity"])
def test_a_version_that_is_refused_changes_nothing(lib, identity, key, data):
    real = add(lib)
    version(lib, real)
    before = files(lib.folder)
    with pytest.raises(ValueError):
        version(lib, identity or real, key, data)
    assert files(lib.folder) == before


def test_only_a_capture_with_its_original_gets_a_version(lib):
    identity = lib.add_data(wav(payload()), "w.wav")[0]
    with pytest.raises(ValueError, match="original"):
        version(lib, identity)
    assert not lib.version_path(identity, "light16").exists()


def as_before_the_hash(lib, identity):
    """The version's record as the catalogs players have now keep it: without the hash of its file."""
    record = dict(stored(lib)[identity]["versions"]["light16"])
    del record["sha256"]
    edit(lib, identity, versions={"light16": record})


@pytest.mark.parametrize("old_record", [False, True], ids=["with the hash", "without"])
def test_a_slot_stays_recognised_when_a_version_is_made_again_with_the_same_bytes(lib, old_record):
    identity = add(lib)
    version(lib, identity)
    if old_record:
        as_before_the_hash(lib, identity)
    known = {"payload": "c" * 64, "storeCid": "ab" * 16}             # (as noted when it was last put on a block)
    edit(lib, identity, versions={"light16": dict(stored(lib)[identity]["versions"]["light16"], **known)})
    version(lib, identity)
    assert lib.version_payloads() == {"c" * 64: (identity, "light16")}
    assert lib.content_store_ids()["c" * 64] == (bytes.fromhex("ab" * 16), "light16")
    version(lib, identity, data=b'{"light": 2}')                    # other bytes: not what the slot holds
    assert lib.version_payloads() == {} and not set(known) & set(stored(lib)[identity]["versions"]["light16"])


@pytest.mark.parametrize("old_record", [False, True], ids=["with the hash", "without"])
def test_the_same_bytes_again_leave_the_stored_copy_current_and_other_bytes_make_it_older(lib, old_record):
    identity, _ = furnished(lib)
    if old_record:
        as_before_the_hash(lib, identity)
    lib.change_amp(identity, lambda _: {"num": 4, "versions": {"light16": {"state": "on-floor"}}})
    version(lib, identity, data=b'{"light": 1}')
    assert "stale" not in stored(lib)[identity]["floorLite"]["light16"]
    assert "stale" not in lib.amp_record(identity)["versions"]["light16"]
    path = version(lib, identity, data=b'{"light": 2}', error=0.2)
    assert path.read_bytes() == b'{"light": 2}'
    assert stored(lib)[identity]["floorLite"]["light16"]["stale"] is True
    assert lib.amp_record(identity)["versions"]["light16"]["stale"] is True
    row = library_row(identity, lib.entries()[identity], lite_store=True)
    assert "Model 40 (older version)" in row["floorWhere"]
    assert row["floorLite"]["light16"]["state"] == "needs-resend"       # (no number for a block)
    assert row["versions"][0]["quality"] == "different"
    lib.queue_floor_action(identity + ":light16", "send")               # an older copy may be sent again
    assert stored(lib)[identity]["floorLite"]["light16"]["queued"] == "send"


OLD, NEW = b'{"light": 1}', b'{"light": 2}'


class Stop(BaseException):
    """The program ends here: nothing of it runs any further."""


def break_at(monkeypatch, lib, where):
    """One step of a re-make fails ("refused"), or the program stops there. -> what was reached."""
    reached = []
    write, swap, catalog, rename = nam_library._write_through, Path.replace, lib._write, os.replace

    def new_file(path, data):
        reached.append(where)
        write(path, data[:3])
        raise Stop if where == "stop in the new file" else OSError(errno.ENOSPC, "No space left on device")

    def refuse_swap(self, target):
        if self.name.endswith(".part"):
            reached.append(where)
            raise PermissionError(errno.EACCES, "held by another program")
        return swap(self, target)

    def around_catalog(entries):
        reached.append(where)
        if where == "stop before the catalog":
            raise Stop
        catalog(entries)
        if where == "stop before the swap":
            raise Stop

    def stop_after_swap(self, target):
        swap(self, target)
        if self.name.endswith(".part"):
            reached.append(where)
            raise Stop

    def catalog_once(source, target):
        if Path(target).name == "catalog.json" and reached:
            raise OSError(errno.ENOSPC, "No space left on device")
        return rename(source, target)

    if where in ("new file refused", "stop in the new file"):
        monkeypatch.setattr(nam_library, "_write_through", new_file)
    elif where == "catalog refused":
        monkeypatch.setattr(capturelibrary.os, "replace", lambda s, t: (reached.append(where), disk_is_full())
                            if Path(t).name == "catalog.json" else rename(s, t))
    elif where in ("swap refused", "swap and way back refused"):
        monkeypatch.setattr(Path, "replace", refuse_swap)
        if where != "swap refused":
            monkeypatch.setattr(capturelibrary.os, "replace", catalog_once)
    elif where == "stop after the swap":
        monkeypatch.setattr(Path, "replace", stop_after_swap)
    else:
        monkeypatch.setattr(lib, "_write", around_catalog)
    return reached


@pytest.mark.parametrize("where", ["new file refused", "catalog refused", "swap refused", "swap and way back refused",
                                   "stop in the new file", "stop before the catalog", "stop before the swap",
                                   "stop after the swap"])
def test_a_re_make_that_breaks_off_never_leaves_a_false_row(lib, where):
    identity, _ = furnished(lib)
    path, before, calls = lib.version_path(identity, "light16"), stored(lib)[identity], told(lib)

    def sound():
        entry = stored(lib)[identity]
        assert path.read_bytes() in (OLD, NEW)
        if path.read_bytes() == NEW:                            # the Floor's copy is then an older one, and said so
            assert entry["floorLite"]["light16"]["stale"] and entry["versions"]["light16"]["size"] == len(NEW)
        return entry

    with pytest.MonkeyPatch.context() as patch:
        reached = break_at(patch, lib, where)
        with pytest.raises((OSError, CatalogError, Stop)):
            version(lib, identity, data=NEW)
    assert reached and calls == []
    sound()
    if where in ("new file refused", "catalog refused", "swap refused"):
        assert (path.read_bytes(), stored(lib)[identity]) == (OLD, before)
        assert not list(lib.folder.glob("*.part"))
    Library(lib.folder)                                         # the next opening
    entry = sound()
    assert not list(lib.folder.glob("*.part"))
    finished = where in ("swap and way back refused", "stop before the swap", "stop after the swap")
    assert (path.read_bytes(), entry == before) == ((NEW, False) if finished else (OLD, True))


def test_a_copy_sent_between_a_stop_and_the_next_opening_is_then_shown_as_older(lib):
    identity, _ = furnished(lib)
    path = lib.version_path(identity, "light16")
    with pytest.MonkeyPatch.context() as patch:
        break_at(patch, lib, "stop before the swap")
        with pytest.raises(Stop):
            version(lib, identity, data=NEW)
    on_floor(lib, identity + ":light16")                        # the old file goes to the Floor meanwhile
    assert path.read_bytes() == OLD and "stale" not in stored(lib)[identity]["floorLite"]["light16"]
    Library(lib.folder)
    assert path.read_bytes() == NEW and stored(lib)[identity]["floorLite"]["light16"]["stale"] is True


@pytest.mark.parametrize("data", [b"", b"abc", wav(payload())[:50], b"RIFF\xff\xff\xff\xffWAVEfmt "],
                         ids=["empty", "three bytes", "cut off", "only a header"])
def test_a_damaged_wav_in_the_library_does_not_hide_it(lib, data):
    identity, _ = furnished(lib)
    version(lib, identity, "pedal", wav(payload(words=627))).write_bytes(data)
    kept = lib.add_data(wav(payload(seed=3)), "kept.wav")[0]
    (lib.folder / f"{kept}.wav").write_bytes(data)
    assert set(lib.entries()) == {identity, kept}
    lib.payload_metadata()
    lib.content_store_ids()
    lib.reconcile_floor_list(listing(entry(12, bytes(16), kind=3)))
    assert lib.store_owner(bytes(16), 3) is None


def test_a_removal_is_not_called_failed_when_what_is_beside_it_cannot_be_looked_for(lib, monkeypatch):
    identity = add(lib)
    real = Path.glob

    def glob(self, pattern, *args, **more):
        if pattern.endswith(".part"):
            raise OSError(errno.EIO, "the disk does not answer")
        return real(self, pattern, *args, **more)

    monkeypatch.setattr(Path, "glob", glob)
    assert lib.remove_many([identity]) == 1 and stored(lib) == {}


@contextmanager
def held(path, seconds=0.3):
    """Another program reads the file for a moment."""
    opened = threading.Event()

    def hold():
        with path.open("rb"):
            opened.set()
            time.sleep(seconds)

    thread = threading.Thread(target=hold)
    thread.start()
    assert opened.wait(5)
    try:
        yield
    finally:
        thread.join()


@on_windows
def test_a_version_held_for_a_moment_is_replaced(lib):
    identity = add(lib)
    path = version(lib, identity)
    with held(path):
        version(lib, identity, data=b'{"light": 2}')
    assert path.read_bytes() == b'{"light": 2}'


@on_windows
def test_a_version_held_for_a_moment_is_removed(lib):
    identity = add(lib)
    path = version(lib, identity)
    with held(path):
        lib.remove_version(identity, "light16")
    assert not path.exists()


@on_windows
def test_a_version_held_for_long_keeps_the_old_one(lib, monkeypatch):
    identity, _ = furnished(lib)
    path, before = lib.version_path(identity, "light16"), stored(lib)[identity]
    monkeypatch.setattr(capturelibrary, "FILE_WAIT", 0.05)
    with held(path, 1.0), pytest.raises(PermissionError):
        version(lib, identity, data=NEW)
    assert (path.read_bytes(), stored(lib)[identity]) == (OLD, before)
    assert not list(lib.folder.glob("*.part"))


def test_removing_a_version_takes_that_one_only(lib):
    identity, _ = furnished(lib)
    pedal = version(lib, identity, "pedal", wav(payload(words=627)))
    lib.set_default(identity, "light16")
    light = lib.version_path(identity, "light16")
    assert lib.remove_version(identity, "light16") is True
    assert not light.exists() and pedal.is_file()
    assert list(lib.entries()[identity]["versions"]) == ["pedal"] and lib.default_version(identity) == "original"
    assert "defaultVersion" not in stored(lib)[identity]
    assert "(older version)" in library_row(identity, lib.entries()[identity])["floorWhere"]
    before, calls = files(lib.folder), told(lib)
    assert lib.remove_version(identity, "light16") is False
    assert files(lib.folder) == before and calls == []


def refuse_unlink(monkeypatch, name):
    real = Path.unlink

    def unlink(self, *args, **more):
        if self.name == name:
            raise PermissionError(errno.EACCES, "held by another program")
        return real(self, *args, **more)

    monkeypatch.setattr(Path, "unlink", unlink)


def furnished_removal(lib, what):
    """-> (the file a removal of `what` deletes, the removal)"""
    identity, picture = furnished(lib)
    if what == "version":
        return lib.version_path(identity, "light16"), lambda: lib.remove_version(identity, "light16")
    return lib.pictures / f"{picture}.png", lambda: lib.remove_picture(picture)


@pytest.mark.parametrize("what", ["version", "picture"])
def test_a_removal_whose_file_stays_is_told_and_the_file_goes_later(lib, monkeypatch, caplog, what):
    path, removal = furnished_removal(lib, what)
    monkeypatch.setattr(capturelibrary, "FILE_WAIT", 0.05)
    calls = told(lib)
    with pytest.MonkeyPatch.context() as patch:
        refuse_unlink(patch, path.name)
        assert removal()
        assert calls == [1] and path.is_file() and path.name in caplog.text
        assert what == "version" or nam_library.uploaded_pictures(lib.pictures) == []
        Library(lib.folder)                                     # still held: it waits for the next one
        assert path.is_file()
    Library(lib.folder)
    assert not path.exists() and not list(lib.folder.rglob("*.gone"))


@pytest.mark.parametrize("what", ["version", "picture"])
def test_a_file_that_is_wanted_again_is_not_deleted_later(lib, monkeypatch, what):
    identity, picture = furnished(lib)
    path, removal = furnished_removal(lib, what)
    monkeypatch.setattr(capturelibrary, "FILE_WAIT", 0.05)
    with pytest.MonkeyPatch.context() as patch:
        refuse_unlink(patch, path.name)
        removal()
    if what == "version":
        version(lib, identity)
    else:
        assert lib.add_picture(PNG) == picture
        assert nam_library.uploaded_pictures(lib.pictures) == [picture]
    Library(lib.folder)
    assert path.is_file() and not list(lib.folder.rglob("*.gone"))


def test_a_version_whose_file_is_gone_is_not_the_default_and_stays_known_on_the_floor(lib):
    identity, _ = furnished(lib)
    path = version(lib, identity)
    lib.set_default(identity, "light16")
    data = path.read_bytes()
    path.unlink()
    before = files(lib.folder)
    row = library_row(identity, lib.entries()[identity])
    assert (lib.default_version(identity), row["defaultVersion"]) == ("original", "original")
    assert row["floorLite"]["light16"]["idx"] == 40 and row["versions"][0]["key"] == "light16"
    with pytest.raises(ValueError, match="gone"):
        lib.set_default(identity, "light16")
    assert files(lib.folder) == before
    path.write_bytes(data)                                      # the file is back: so is the choice
    assert lib.default_version(identity) == "light16"


# --- a capture file that is missing or changed

def test_a_kept_wav_without_its_original_is_not_offered_for_training_or_sending(lib):
    identity, original = keep_wav(lib)
    assert lib.entries()[identity]["canTrain"] and lib.original_path(identity) == original
    original.unlink()
    row = lib.entries()[identity]
    assert (row["canTrain"], row["fullCapable"], lib.original_path(identity)) == (False, False, None)
    before = files(lib.folder)
    with pytest.raises(ValueError, match="original"):
        lib.queue_floor_action(identity, "send")
    with pytest.raises(ValueError, match="original"):
        version(lib, identity)
    assert files(lib.folder) == before


def test_a_capture_whose_file_is_gone_is_not_queued(lib):
    identity = add(lib)
    lib.original_path(identity).unlink()
    before = files(lib.folder)
    with pytest.raises(ValueError, match="The capture file is gone"):
        lib.queue_floor_action(identity, "send")
    assert files(lib.folder) == before


def test_the_queue_has_no_path_for_a_file_that_is_gone(lib):
    identity = add(lib)
    path = lib.original_path(identity)
    lib.queue_floor_action(identity, "send")
    path.unlink()
    assert lib.floor_queue()[0]["path"] is None


@pytest.mark.parametrize("variant", ["original", "light16"])
def test_a_lite_whose_file_is_gone_is_refused_and_has_no_path(lib, variant):
    identity = add(lib)
    path = version(lib, identity) if variant == "light16" else lib.original_path(identity)
    lib.queue_floor_action(store_key(identity, variant), "send")
    path.unlink()
    assert [item["path"] for item in lib.floor_queue()] == [None]
    before = files(lib.folder)
    with pytest.raises(ValueError, match="gone"):
        lib.queue_floor_action(store_key(identity, variant), "send")
    assert files(lib.folder) == before


@pytest.mark.parametrize("now", [None, nam("changed and longer"), b""], ids=["gone", "changed", "emptied"])
def test_a_conversion_is_not_tied_to_a_capture_that_is_no_longer_what_it_was(lib, now):
    identity = add(lib)
    converted = lib.folder.parent / "converted.wav"
    converted.write_bytes(wav(payload()))
    path = lib.original_path(identity)
    path.unlink() if now is None else path.write_bytes(now)
    with pytest.raises(ValueError, match="identity changed"):
        lib.register_payload(identity, converted)
    assert lib.payload_metadata() == {}


def test_a_slot_is_said_to_hold_a_capture_only_when_its_content_is_known(lib):
    identity = add(lib, name="Brit")
    version(lib, identity, "pedal", wav(payload(words=627)))
    converted = lib.folder.parent / "converted.wav"
    converted.write_bytes(wav(b"\0" * 8192))
    with pytest.raises(ValueError):                             # a plain IR is not this capture
        lib.register_payload(identity, converted)
    converted.write_bytes(wav(payload()))
    content = lib.register_payload(identity, converted)
    pedal = next(iter(lib.version_payloads()))
    assert lib.set_slot_inventory({"epoch": 1, "state": "verified", "entries": [[3, content], [4, pedal], [5, "0" * 64]]})
    row = lib.entries()[identity]
    assert (row["irSlots"], row["versionSlots"]) == ([3], {"pedal": [4]})
    known = lib.payload_metadata()
    assert set(known) == {content, pedal}
    assert (known[content]["name"], known[pedal]["name"]) == ("Brit", "Brit (Pedal)")


# --- renaming

def test_renaming_changes_the_name_and_nothing_else(lib):
    identity, _ = furnished(lib)
    version(lib, identity, "pedal", wav(payload(words=627)))
    lib.set_default(identity, "light16")
    converted = lib.folder.parent / "converted.wav"
    converted.write_bytes(wav(payload()))
    content = lib.register_payload(identity, converted)
    before, kept = stored(lib)[identity], files(lib.folder)
    lib.update(identity, name="Plexi")
    assert stored(lib)[identity] == dict(before, name="Plexi")
    now = files(lib.folder)
    assert {name for name in kept.keys() | now.keys() if kept.get(name) != now.get(name)} == {"catalog.json", "catalog.json.bak"}
    assert lib.payload_metadata()[content]["name"] == "Plexi"
    assert "Plexi (Pedal)" in [meta["name"] for meta in lib.payload_metadata().values()]


# --- import and export

@pytest.mark.parametrize("data", [b"", b"RIFF", wav(payload())[:-1], wav(payload()) + b"x"],
                         ids=["empty", "header only", "cut off", "bytes after the end"])
def test_a_damaged_wav_is_not_taken_into_the_library(lib, data):
    with pytest.raises(ValueError):
        lib.add_data(data, "x.wav")
    assert not list(lib.folder.glob("*.wav")) and not lib.catalog.exists()


def test_export_gives_the_capture_back_and_refuses_one_that_was_cut_off(lib, tmp_path):
    identity, original = keep_wav(lib)
    kept = lib.folder / f"{identity}.wav"
    assert lib.export(identity, tmp_path / "out").read_bytes() == wav(payload(seed=9))
    assert lib.export(identity, tmp_path / "out", original=True).read_bytes() == original.read_bytes()
    kept.write_bytes(kept.read_bytes()[:100])
    with pytest.raises(ValueError, match="damaged|usable"):
        lib.export(identity, tmp_path / "empty")
    assert not (tmp_path / "empty").exists()


@pytest.mark.parametrize("data", [
    b"", b"\xff\xfe", nam()[:20], b"[]", b'{"architecture": "WaveNet"}', b'{"weights": []}',
])
def test_what_is_no_nam_file_is_refused(data):
    with pytest.raises(ValueError):
        check_nam(data)


def test_a_nam_file_with_a_byte_order_mark_is_taken_and_a_huge_one_is_not(monkeypatch):
    check_nam(b"\xef\xbb\xbf" + nam())
    monkeypatch.setattr(nam_library, "MAX_NAM_FILE", 10)
    with pytest.raises(ValueError, match="too large"):
        check_nam(nam())


def test_a_deeply_nested_file_is_refused_like_any_other():
    with pytest.raises(ValueError):
        check_nam(b"[" * 200_000)


def a2(channels=8):
    layer = {"channels": channels, "bottleneck": 8, "input_size": 1, "condition_size": 1,
             "head": {"kernel_size": 16, "bias": True, "out_channels": 1}}
    return {"architecture": "WaveNet", "weights": [], "config": {"layers": [layer]}}


@pytest.mark.parametrize("model, capable", [
    (a2(), True), (a2(16), False),
    ({"architecture": "SlimmableContainer", "weights": [], "config": {"submodels": [{"model": a2(3)}, {"model": a2()}]}}, True),
])
def test_which_captures_the_full_is_offered_for(lib, model, capable):
    identity = lib.add_data(json.dumps(model).encode(), "x.nam")[0]
    assert lib.entries()[identity]["fullCapable"] is capable


ODD = {
    "config is a list": {"architecture": "SlimmableContainer", "weights": [], "config": [1]},
    "submodels is a number": {"architecture": "SlimmableContainer", "weights": [], "config": {"submodels": 1}},
    "head is a number": {"architecture": "WaveNet", "weights": [], "config": {"layers": [
        {"channels": 8, "bottleneck": 8, "input_size": 1, "condition_size": 1, "head": 1}]}},
}


@pytest.mark.parametrize("data", [*(json.dumps(model).encode() for model in ODD.values()), b"[" * 200_000],
                         ids=[*ODD, "nested without end"])
def test_one_odd_capture_does_not_hide_the_library(lib, data):
    good = lib.add_data(json.dumps(a2()).encode(), "good.nam")[0]
    odd = lib.add_data(data, "odd.nam")[0]                  # (as one already in a player's library)
    rows = lib.entries()
    assert (rows[good]["fullCapable"], rows[odd]["fullCapable"]) == (True, False)
    assert library_row(odd, rows[odd])["name"] == "odd"


def places(node, path=()):
    yield path
    for key, child in node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ():
        yield from places(child, (*path, key))


@pytest.mark.parametrize("value", [None, 1, "x", [], {}, True], ids=repr)
def test_no_part_of_a_model_can_be_so_odd_that_the_look_raises(tmp_path, value):
    nested = {"architecture": "SlimmableContainer", "config": {"submodels": [{"model": a2()}]}}
    for number, (model, path) in enumerate((model, path) for model in (a2(), nested) for path in places(model) if path):
        odd = json.loads(json.dumps(model))
        node = odd
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
        file = tmp_path / f"{number}.nam"
        file.write_text(json.dumps(odd))
        assert nam_library.full_capable(file) in (True, False), path


# --- choices and pictures

@pytest.mark.parametrize("call, error", [
    (lambda lib, a: lib.set_instrument(a, "banjo"), ValueError),
    (lambda lib, a: lib.set_instrument("0" * 64, "bass"), KeyError),
    (lambda lib, a: lib.set_default(a, "pedal"), ValueError),
    (lambda lib, a: lib.set_default(a, "turbo"), ValueError),
    (lambda lib, a: lib.set_icon(a, "u_0123456789abcdef"), ValueError),
    (lambda lib, a: lib.set_icon(a, "../catalog"), ValueError),
    (lambda lib, a: lib.set_icon("0" * 64, ""), KeyError),
    (lambda lib, a: lib.remove_picture("../catalog"), ValueError),
    (lambda lib, a: lib.remove_picture(None), ValueError),
])
def test_a_refused_choice_changes_nothing(lib, call, error):
    identity, _ = furnished(lib)
    before = files(lib.folder)
    with pytest.raises(error):
        call(lib, identity)
    assert files(lib.folder) == before


def test_choices_are_kept_and_can_be_taken_back(lib):
    identity = add(lib, name="SVT Classic")
    version(lib, identity)
    again = Library(lib.folder)
    assert nam_library.instrument_of(again.entries()[identity]) == "bass"
    lib.set_instrument(identity, "guitar")
    lib.set_default(identity, "light16")
    row = library_row(identity, again.entries()[identity])
    assert (row["instrument"], row["instrumentChosen"], row["defaultVersion"]) == ("guitar", True, "light16")
    lib.set_instrument(identity, None)
    lib.set_default(identity, "original")
    assert not {"instrument", "defaultVersion"} & set(stored(lib)[identity])


def test_removing_a_picture_returns_only_its_captures_to_their_own(lib):
    identity, picture = furnished(lib)
    other = add(lib, 2)
    built_in = nam_library.known_icons()[0]
    lib.set_icon(other, built_in)
    assert lib.add_picture(PNG) == picture and len(list(lib.pictures.iterdir())) == 1
    assert lib.remove_picture(picture) == 1
    assert "icon" not in stored(lib)[identity] and stored(lib)[other]["icon"] == built_in
    assert not (lib.pictures / f"{picture}.png").exists()


def test_a_picture_stays_when_the_catalog_cannot_be_written(lib, monkeypatch):
    identity, picture = furnished(lib)
    catalog = lib.catalog.read_bytes()
    disk_full(monkeypatch)
    with pytest.raises(CatalogError):
        lib.remove_picture(picture)
    assert lib.catalog.read_bytes() == catalog and (lib.pictures / f"{picture}.png").read_bytes() == PNG


@pytest.mark.parametrize("data", [b"GIF89a" + bytes(30), PNG[:16] + bytes(8) + PNG[24:],
                                  PNG[:16] + (4096).to_bytes(4, "big") * 2 + PNG[24:], PNG + bytes(600_000)],
                         ids=["no PNG", "no size", "too many pixels", "too many bytes"])
def test_what_is_no_picture_is_not_kept(lib, data):
    with pytest.raises(ValueError):
        lib.add_picture(data)
    assert not lib.pictures.exists()


def test_uploaded_pictures_are_listed_oldest_first(lib):
    assert nam_library.uploaded_pictures(lib.pictures) == []
    first, second = lib.add_picture(PNG), lib.add_picture(PNG + b"2")
    os.utime(lib.pictures / f"{second}.png", (1, 1))
    (lib.pictures / "u_other.png").write_bytes(PNG)
    assert nam_library.uploaded_pictures(lib.pictures) == [second, first]
    uri = nam_library.uploaded_data_uri(lib.pictures / f"{first}.png")
    assert base64.b64decode(uri.split(",")[1]) == PNG
    assert nam_library.uploaded_data_uri(lib.pictures / "gone.png") == ""


# --- two at once

def test_threads_with_their_own_objects_lose_no_change(lib):
    identities = [add(lib, n) for n in range(6)]
    failures = []

    def work(identity):
        try:
            own = Library(lib.folder)
            made = lib.folder.parent / f"made-{identity}"
            made.write_bytes(b"x")
            own.set_instrument(identity, "bass")
            own.add_version(identity, "light16", made)
            own.set_default(identity, "light16")
            own.queue_floor_action(identity, "send")
        except Exception as error:
            failures.append(error)

    threads = [threading.Thread(target=work, args=(identity,)) for identity in identities]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == []
    for row in stored(lib).values():
        assert (row["instrument"], row["defaultVersion"], row["floorStore"]["queued"]) == ("bass", "light16", "send")


def program(code, *arguments):
    """Another program on this library's code (parts/ first, as conftest.py has it)."""
    paths = [str(e.PARTS), *sys.path]
    head = f"import sys; sys.path[:0] = {paths!r}\nfrom nam_library import Library\n"
    return subprocess.Popen([sys.executable, "-B", "-c", head + code, *map(str, arguments)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_two_programs_lose_no_change(lib):
    identities = [add(lib, n) for n in range(12)]
    code = ("library = Library(sys.argv[1]); print('ready', flush=True); sys.stdin.readline()\n"
            "for identity in sys.argv[3:]: library.set_instrument(identity, sys.argv[2])\n")
    workers = [program(code, lib.folder, word, *identities[n::2]) for n, word in enumerate(("bass", "any"))]
    for worker in workers:
        assert worker.stdout.readline().strip() == "ready"
    for worker in workers:
        worker.stdin.write("\n")
        worker.stdin.flush()
    for worker in workers:
        assert worker.communicate(timeout=60)[1] == ""
    assert [stored(lib)[identity]["instrument"] for identity in identities] == ["bass", "any"] * 6


def test_nothing_is_changed_while_another_program_holds_the_library(lib, monkeypatch):
    identity, picture = furnished(lib)
    holder = program("with Library(sys.argv[1]).lock:\n    print('held', flush=True); sys.stdin.readline()\n", lib.folder)
    try:
        assert holder.stdout.readline().strip() == "held"
        monkeypatch.setattr(capturelibrary, "LOCK_WAIT", 0.1)
        todo = changes(lib, identity, picture)
        before = files(lib.folder)
        for what, change in todo.items():
            with pytest.raises(CatalogError, match="Another program"):
                change()
            assert files(lib.folder) == before, what
    finally:
        holder.kill()
        holder.communicate()


# --- what is queued for the Floor, and what came of it

@pytest.mark.parametrize("suffix", ["", ":light16"])
def test_floor_requests_that_make_no_sense_are_refused_and_a_waiting_send_can_be_taken_back(lib, suffix):
    identity = add(lib)
    version(lib, identity)
    key = identity + suffix
    before = files(lib.folder)
    for action in ("remove", "play", "burn"):
        with pytest.raises(ValueError):
            lib.queue_floor_action(key, action)
    assert files(lib.folder) == before
    lib.queue_floor_action(key, "send")
    assert lib.queue_floor_action(key, "remove") == ""
    assert lib.floor_queue() == [] and lib.floor_record(key) is None
    on_floor(lib, key)
    with pytest.raises(ValueError, match="Already"):
        lib.queue_floor_action(key, "send")
    lib.queue_floor_action(key, "remove")
    assert [(item["id"], item["action"], item["idx"]) for item in lib.floor_queue()] == [(key, "remove", 40)]


def test_a_failed_send_and_a_failed_removal_say_why_and_keep_what_is_true(lib):
    identity = add(lib)
    lib.queue_floor_action(identity, "send")
    lib.record_floor_result(identity, "drop", message="Not sent: unplugged")
    assert lib.floor_queue() == []
    assert library_row(identity, lib.entries()[identity])["floorStoreText"] == "Not sent: unplugged"
    lib.record_floor_result(identity, "drop")
    assert "floorStore" not in stored(lib)[identity]
    on_floor(lib, identity)
    lib.queue_floor_action(identity, "remove")
    lib.record_floor_result(identity, "drop")
    row = library_row(identity, lib.entries()[identity])
    assert (row["onFloor"], row["floorStore"]) == (True, {"state": "on-floor", "idx": 40, "queued": None})
    with pytest.raises(ValueError):
        lib.record_floor_result(identity, "lost")


def test_progress_words_are_shown_but_never_written(lib):
    identity, _ = furnished(lib)
    lib.set_floor_progress(identity, "Sending")
    lib.set_floor_progress(identity + ":light16", "Removing")
    row = library_row(identity, lib.entries()[identity])
    assert (row["floorStoreText"], row["floorLite"]["light16"]["text"]) == ("Sending", "Removing")
    lib.set_instrument(identity, "bass")
    assert b"Sending" not in lib.catalog.read_bytes() and b"Removing" not in lib.catalog.read_bytes()
    lib.set_floor_progress(identity, None)
    assert library_row(identity, lib.entries()[identity])["floorStoreText"] == "Model 3"


def test_a_floor_without_a_store_is_not_said_to_hold_the_capture(lib):
    identity, _ = furnished(lib)
    row = library_row(identity, lib.entries()[identity], store_shown=False)
    assert (row["onFloor"], row["floorStore"], row["floorModels"], row["floorLite"]) == (False, None, {}, {})
    assert row["storeUnused"] is True
    assert "floorStore" in stored(lib)[identity]


# --- what the Floor lists

def listing(*entries, total=None):
    found = Listing(entries)
    found.total = len(entries) if total is None else total
    return found


@pytest.mark.parametrize("listed", [None, listing(total=2), listing(entry(1, b"short", kind=1)),
                                    listing(entry(None, bytes(16), kind=1))],
                         ids=["no list", "fewer than the total", "a bad id", "no number"])
def test_a_list_that_is_not_whole_takes_no_mark_away(lib, listed):
    identity, _ = furnished(lib)
    lib.queue_floor_action(identity, "remove")
    before = files(lib.folder)
    assert lib.reconcile_floor_list(listed) == 0
    assert files(lib.folder) == before


def test_an_empty_floor_ends_marks_and_removals_but_not_a_waiting_send(lib):
    identity, _ = furnished(lib)
    lib.queue_floor_action(identity, "remove")
    waiting = add(lib, 2)
    lib.queue_floor_action(waiting, "send")
    calls = told(lib)
    assert lib.reconcile_floor_list(listing()) == 2 and calls == [1]
    assert not {"floorStore", "floorLite"} & set(stored(lib)[identity])
    assert [(item["id"], item["action"]) for item in lib.floor_queue()] == [(waiting, "send")]
    assert lib.reconcile_floor_list(listing()) == 0 and calls == [1]


@pytest.mark.parametrize("requeue", [True, False])
def test_copies_the_floor_cannot_play_are_said_so_and_sent_again_only_when_asked_for(lib, requeue):
    identity, _ = furnished(lib)
    lib.reconcile_floor_list(listing(entry(3, floor_cid(identity), kind=1, state="needs-resend"),
                                     entry(40, bytes.fromhex("ab" * 16), state="broken")), requeue=requeue)
    row = library_row(identity, lib.entries()[identity])
    assert (row["floorStore"]["state"], row["floorLite"]["light16"]["state"]) == ("needs-resend", "damaged")
    assert [item["id"] for item in lib.floor_queue()] == ([identity] if requeue else [])


def test_a_queued_send_survives_a_list_without_it_and_ends_with_a_list_that_has_it(lib):
    identity, _ = furnished(lib)
    version(lib, identity, data=b'{"light": 2}')                 # the Floor's copy is now older
    key = identity + ":light16"
    lib.queue_floor_action(key, "send")
    lib.record_floor_result(key, "keep", keep_at=40, message="waits")
    old = entry(40, bytes.fromhex("ab" * 16))
    full = entry(3, floor_cid(identity), kind=1)
    lib.reconcile_floor_list(listing(full, old))
    assert [item["id"] for item in lib.floor_queue()] == [key]      # the older copy is not the send
    lib.reconcile_floor_list(listing(full))                         # deleted there, and then the link dropped
    item = lib.floor_queue()[0]
    assert (item["state"], item["keepAt"], item["idx"]) == ("pending", 40, None)
    lib.record_floor_result(key, "drop", message="Not sent")
    lib.reconcile_floor_list(listing(full))
    assert lib.floor_record(key)["keepAt"] == 40                    # the next send still goes to that number
    lib.queue_floor_action(key, "send")
    lib.record_floor_result(key, "done", state="on-floor", idx=40, crc=1, cid=bytes(16))
    assert lib.floor_record(key) == {"state": "on-floor", "idx": 40, "crc": 1, "cid": "00" * 16}


def test_a_copy_the_catalog_lost_track_of_is_found_by_its_content(lib):
    identity = add(lib)
    data = payload(words=627)
    version(lib, identity, "pedal", wav(data))
    cid = floor_lite_store.lite_cid(data)
    assert lib.reconcile_floor_list(listing(entry(12, cid, kind=3))) == 1
    assert lib.floor_record(identity + ":pedal")["idx"] == 12
    assert lib.store_owner(cid, 3) == identity
    content = next(iter(lib.version_payloads()))
    assert lib.content_store_ids()[content] == (cid, "pedal")
    lib.set_slot_inventory({"epoch": 0, "state": "verified", "entries": []})
    assert lib.payload_metadata()[content]["store"] == 12


def test_a_damaged_mapping_file_beside_the_library_is_passed_over(lib):
    identity = lib.add_data(wav(payload()), "w.wav")[0]
    mapping = lib.folder.parent / "Migration" / "lite-to-store.json"
    mapping.parent.mkdir()
    for damaged in (b'{"rows": [', b"[]", b'{"rows": 5}', b'{"rows": [5, {"content": 1}]}'):
        mapping.write_bytes(damaged)
        assert list(lib.content_store_ids()) == [identity], damaged


# --- what the slots are said to hold

GOOD = {"epoch": 5, "state": "verified", "entries": [[3, "a" * 64]]}


@pytest.mark.parametrize("value", [
    None, dict(GOOD, epoch=4, entries=[]), dict(GOOD, epoch=True), dict(GOOD, state="maybe"), dict(GOOD, entries="x"),
    dict(GOOD, entries=[[0, "a" * 64]]), dict(GOOD, entries=[[128, "a" * 64]]), dict(GOOD, entries=[[3, "short"]]),
    dict(GOOD, entries=[[3, "a" * 64], [3, "b" * 64]]), dict(GOOD, verified=[[1]]), dict(GOOD, remembered=["3"]),
])
def test_an_older_or_broken_view_of_the_slots_is_not_taken(lib, value):
    assert lib.set_slot_inventory(GOOD)
    assert lib.set_slot_inventory(value) is False
    assert lib.slot_contents() == {3: "a" * 64}


def test_only_slots_read_on_this_connection_count_as_read(lib):
    rows = [[1, "a" * 64], [2, "b" * 64], [3, "c" * 64]]
    assert lib.set_slot_inventory({"epoch": 1, "state": "partial", "entries": rows, "verified": rows[:2], "remembered": [2]})
    assert lib.slot_contents() == {1: "a" * 64}
    assert lib.slot_contents(remembered=True) == dict(map(tuple, rows))
    assert lib.remembered_slots() == {2}


# --- kept links

@pytest.mark.skipif(os.name == "nt", reason="making a link needs a right on Windows")
def test_a_capture_that_became_a_link_is_not_followed(lib):
    identity = add(lib)
    path = lib.original_path(identity)
    outside = lib.folder.parent / "outside.nam"
    path.replace(outside)
    path.symlink_to(outside)
    assert lib.original_path(identity) is None
    with pytest.raises(ValueError, match="path changed"):
        lib.register_payload(identity, outside)
    lib.remove(identity)
    assert outside.read_bytes() == nam()
