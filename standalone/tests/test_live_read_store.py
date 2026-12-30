"""live/read_store.py against the FakeFloor: every step runs, and nothing but reads gets out."""
import importlib.util
import os
from pathlib import Path

import editor_doubles as e
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST, FakeFloor
from floor_store_contract import OP
from hxhost.protocol import Ed, Lib, Service
from hxhost.toollink import STORE, WRITE

spec = importlib.util.spec_from_file_location("read_store", Path(__file__).parents[1] / "live" / "read_store.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


@pytest.fixture
def floor():
    floor = FakeFloor()
    floor.tool_port = True
    floor.setlists = [str(n) for n in range(8)]
    floor.store = e.with_store(floor)
    floor.store.put_file(3, b"3" * 16, data=b"abc" * 700)
    e.with_settings(floor)
    e.with_identity(floor)
    return floor


@pytest.fixture
def transport(floor):
    transport = floor.transport(FAST)
    transport.connect()
    yield transport
    transport.close()


def test_every_step_and_only_reads(floor, transport):
    said = []
    assert script.run(transport, said.append, seconds=0.3), said
    assert len([line for line in said if line.startswith("ok")]) == 10
    assert {(service, cmd) for service, cmd, _ in floor.requests} <= script.READS
    assert set(floor.store.all_ops()) == {"INFO", "LIST", "READ"}


def test_the_guard(floor, transport):
    guard = script.ReadOnly(transport)
    assert script.STORE_READS == {OP[name] for name in ("INFO", "LIST", "READ", "SUMMARY")}
    for service, cmd, params in [
            (Service.EDITOR, WRITE, {}), (Service.EDITOR, Ed.WRITE_BUFFER, {}), (Service.EDITOR, Ed.LOAD_PRESET, {}),
            (Service.LIBRARIAN, Lib.READ_PRESET + 1, {}), (Service.LIBRARIAN, STORE, None),
            *[(Service.LIBRARIAN, STORE, {1: op}) for op in OP.values() if op not in script.STORE_READS]]:
        with pytest.raises(script.NotARead):
            guard.request(service, cmd, params)
    assert floor.requests == []


@pytest.mark.skipif(os.name != "nt", reason="a Windows pipe")
def test_through_the_pipe(transport, monkeypatch):
    root = os.environ.get("HX_UNBOUND_FLOOR")
    if not root:
        pytest.skip("HX_UNBOUND_FLOOR names no checkout of the Floor tools")
    said = []
    assert script.through_the_pipe(transport, Path(root), said.append), said
