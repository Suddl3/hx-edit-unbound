"""IR jobs against the FakeFloor, through real frames and streams."""
import struct

import pytest
from fakefloor import FakeFloor
from hxhost import irfile
from hxhost.client import FloorClient
from hxhost.errors import Refused
from hxhost.irs import IrError, IrLibrary, converted
from hxhost.protocol import K, Lib, Service
from test_irfile import wav

BEGIN, END = Lib.JOB_BEGIN, Lib.JOB_END


@pytest.fixture
def floor():
    return FakeFloor()


@pytest.fixture
def client(floor):
    client = FloorClient(floor.transport())
    client.connect()
    yield client
    client.close()


@pytest.fixture
def library(client):
    return IrLibrary(client)


def files(folder, *names):
    paths = []
    for n, name in enumerate(names):
        paths.append(folder / f"{name}.wav")
        paths[-1].write_bytes(wav([1000 + n, -n]))
    return paths


def commands(floor):
    return [cmd for service, cmd, _ in floor.requests if service == Service.LIBRARIAN]


def test_a_write_is_one_job_with_the_checksum(floor, client):
    samples = irfile.ir_from_wav(wav([5, 6]))
    client.write_ir(3, "Mine", samples)
    assert commands(floor) == [BEGIN, Lib.IR_WRITE, END]
    assert floor.requests[1][2][K.CHECKSUM] == irfile.checksum(samples)
    assert client.read_ir(3) == samples
    header = client.read_ir_header(3)
    assert header[K.NAME] == b"Mine\0" and header[K.CHECKSUM] == irfile.checksum(samples)
    client.clear_ir(3)
    assert 3 not in floor.irs


@pytest.mark.parametrize("call", [lambda c: c.read_ir(9), lambda c: c.read_ir_header(9),
                                  lambda c: c.write_ir(0, "used", bytes(8192))],
                         ids=["read", "header", "write"])
def test_the_job_ends_after_an_error_too(floor, client, call):
    with pytest.raises(Refused):
        call(client)
    assert commands(floor)[-1] == END and not floor.in_job


def test_the_first_error_is_told_when_the_end_fails_too(floor, client):
    floor.refuse(Lib.IR_SAMPLES, -7)
    floor.refuse(END, -8)
    with pytest.raises(Refused) as refused:
        client.read_ir(0)
    assert refused.value.error == -7


def test_wrong_length_is_not_sent(floor, client):
    with pytest.raises(ValueError):
        client.write_ir(3, "short", b"\0\0\0\0")
    assert commands(floor) == []


def test_import_takes_the_lowest_free_slots(floor, library, tmp_path):
    floor.irs[2] = ("Kept", b"x")
    assert library.import_files(files(tmp_path, "one", "two", "three")) == [(1, "one"), (3, "two"), (4, "three")]
    assert floor.irs[3] == ("two", irfile.digest(floor.ir_samples[3]))


def test_import_from_a_slot_on_refuses_a_used_one_before_writing(floor, library, tmp_path):
    floor.irs[6] = ("Kept", b"x")
    with pytest.raises(IrError, match="slot 7 is used"):
        library.import_files(files(tmp_path, "one", "two"), first=5)
    assert Lib.IR_WRITE not in commands(floor) and 5 not in floor.irs
    with pytest.raises(IrError):
        library.import_files(files(tmp_path, "one", "two"), first=127)


def test_import_writes_nothing_when_a_file_is_bad_or_slots_are_short(floor, library, tmp_path):
    paths = files(tmp_path, "good") + [tmp_path / "missing.wav"]
    with pytest.raises(IrError, match="missing.wav"):
        library.import_files(paths)
    floor.irs.update({slot: ("full", b"x") for slot in range(127)})
    floor.irs.pop(50)
    with pytest.raises(IrError, match="free slots"):
        library.import_files(files(tmp_path, "one", "two", "three"))
    assert Lib.IR_WRITE not in commands(floor)


def test_a_failed_import_says_what_was_written(floor, library, tmp_path):
    keep = floor._librarian[Lib.IR_WRITE]

    def only_one(params):
        keep(params)
        floor.refuse(Lib.IR_WRITE)
    floor._librarian[Lib.IR_WRITE] = only_one
    with pytest.raises(IrError, match="slot 3") as failed:
        library.import_files(files(tmp_path, "one", "two"))
    assert failed.value.done == [(1, "one")]


def test_a_write_that_does_not_check_out_is_an_error(floor, library, tmp_path):
    floor._librarian[Lib.IR_SAMPLES] = lambda params: bytes(8192)
    with pytest.raises(IrError, match="not what was sent"):
        library.import_files(files(tmp_path, "one"))


def test_clear_a_used_slot_only(floor, library):
    library.clear(0)
    assert floor.irs == {}
    with pytest.raises(IrError):
        library.clear(0)


def test_export_keeps_files_that_are_there(library, tmp_path):
    library.import_files(files(tmp_path, "tone"))
    out = tmp_path / "out"
    out.mkdir()
    first, second = library.export(1, out), library.export(1, out)
    assert (first.name, second.name) == ("tone.wav", "tone 2.wav")
    assert first.read_bytes() == second.read_bytes()
    assert struct.unpack_from("<I", first.read_bytes(), 24)[0] == 48000


def test_export_refuses_samples_the_list_does_not_name(floor, library, tmp_path):
    floor.irs[0] = ("Room", b"0" * 32)
    with pytest.raises(IrError, match="do not match"):
        library.export(0, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_slots_are_told_from_1_as_the_page_counts(floor, library, tmp_path):
    with pytest.raises(IrError, match="slot 10 holds no IR"):
        library.clear(9)
    with pytest.raises(IrError, match="slot 1 is used"):
        library.write(0, "New", bytes(irfile.BYTES))
    with pytest.raises(IrError, match="the slots are 1 to 128"):
        library.import_files(files(tmp_path, "one", "two"), first=127)
    floor.irs[0] = ("Room", b"0" * 32)
    with pytest.raises(IrError, match="slot 1: the samples"):
        library.export(0, tmp_path)


@pytest.mark.parametrize("stem, name", [("A_B", "A/B"), ("A_B 2", "A/B"), ("005 A_B", "A/B"), ("20261230-101112 ab12 slot 128", "A/B"), ("Mine", "Mine"), ("A_Bright", "A_Bright")])
def test_an_exported_ir_keeps_its_name_unless_its_file_got_another(tmp_path, stem, name):
    path = tmp_path / f"{stem}.wav"
    path.write_bytes(irfile.wav_from_ir(b"\1" * irfile.BYTES, "A/B"))
    assert converted(path, "left") == (name, b"\1" * irfile.BYTES)
