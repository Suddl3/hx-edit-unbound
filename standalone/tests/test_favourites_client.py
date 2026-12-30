"""The favourites', the setlist's and the IR's names commands, against the made-up Floor."""
import pytest

from fakefloor.favourites import made_favourite
from fakefloor.floor import FakeFloor
from hxhost.client import FloorClient
from hxhost.notices import FavouritesChanged, SetlistNamed
from hxhost.protocol import K, Lib


@pytest.fixture
def floor():
    floor = FakeFloor()
    floor.favourites = [("One", made_favourite(380)), ("Two", made_favourite(41))]
    return floor


@pytest.fixture
def client(floor):
    seen = []
    client = FloorClient(floor.transport(), seen.append)
    client.seen = seen
    client.connect()
    yield client
    client.close()


def names(client):
    return [f.name for f in client.favourites()]


def until(check):
    import time
    end = time.monotonic() + 2
    while not check():
        assert time.monotonic() < end
        time.sleep(0.01)


def test_read_then_write_keeps_every_value(client, floor):
    held = client.read_favourite(1)
    client.write_favourite(2, "Copy", held, True)
    assert names(client) == ["One", "Two", "Copy"]
    again = client.read_favourite(2)
    assert again[K.FAVOURITE_MODEL] == held[K.FAVOURITE_MODEL]
    client.write_favourite(0, "In place", again, False)
    assert names(client) == ["In place", "Two", "Copy"]
    sent = [p for _, cmd, p in floor.requests if cmd == Lib.FAVOURITE_WRITE][0]
    assert K.PARAM not in sent[K.FAVOURITE_DATA][K.FAVOURITE_MODEL]


def test_rename_and_delete_are_told(client):
    client.rename_favourite(0, "New")
    client.delete_favourite(1)
    assert names(client) == ["New"]
    until(lambda: sum(isinstance(n, FavouritesChanged) for n in client.seen) == 2)


def test_setlist_and_ir_names(client, floor):
    client.rename_setlist(1, "TWOZ")
    client.rename_ir(0, "Room Z")
    assert floor.setlists[1] == "TWOZ" and client.irs()[0].name == "Room Z"
    until(lambda: any(isinstance(n, SetlistNamed) and n.name == "TWOZ" for n in client.seen))
