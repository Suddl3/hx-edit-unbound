"""PresetBlobs: FakeFloor on presets in the Floor's own format."""
import time

import pytest
import real_data
from fakefloor import FakeFloor, PresetBlobs
from fakefloor.folder import read_folder
from hxhost.client import FloorClient
from hxhost.errors import Refused
from hxhost.preset import Preset
from made_up import floor, pair
from recorded import blobs

TOOLS = PresetBlobs()


@pytest.fixture
def client():
    fake = floor()
    client = FloorClient(fake.transport())
    client.connect()
    yield fake, client
    link = fake.link
    client.close()
    assert link.errors == []


def test_the_floor_serves_and_changes_real_presets(client):
    fake, c = client
    assert Preset.decode(c.read_edit_buffer()).block(1).model == 10
    c.set_value(1, 0, 0.75)
    c.set_bypass(3, True)
    now = Preset.decode(c.read_edit_buffer())
    assert now.block(1).values[0] == 0.75 and now.block(3).enabled
    entry = c.add_block(2, 99, 1)
    assert entry[0x14][0x18][0x19] == 99 and Preset.decode(fake.buffer).block(2).model == 99
    c.set_model(2, 98)
    c.move_block(2, 4)
    c.clear_block(4)
    assert Preset.decode(fake.buffer).block(4) is None


def test_what_does_not_fit_is_refused(client):
    fake, c = client
    before = fake.buffer
    for call in (lambda: c.set_value(2, 0, 1.0), lambda: c.set_value(1, 77, 1.0), lambda: c.set_bypass(2, True),
                 lambda: c.add_block(1, 5, 1), lambda: c.write_edit_buffer(b'junk'), lambda: c.select_snapshot(9)):
        with pytest.raises(Refused):
            call()
    assert fake.buffer == before


def test_a_snapshot_brings_its_bypass_and_values_back():
    one, _ = pair()
    changed = TOOLS.set_value(TOOLS.set_bypass(one, 1, False), 1, 0, 0, 0.9)      # block 1's first value has a controller
    second = TOOLS.select_snapshot(changed, 1)
    assert TOOLS.snapshot(second) == 1 and TOOLS.is_on(second, 1) and TOOLS.value(second, 1, 0, 0) == 0.25
    back = TOOLS.select_snapshot(second, 0)
    assert not TOOLS.is_on(back, 1) and TOOLS.value(back, 1, 0, 0) == pytest.approx(0.9)
    assert TOOLS.snapshot_blocks(back) == [1]
    pasted = TOOLS.paste_snapshot(second, back, 0)
    assert TOOLS.snapshot(pasted) == 1 and not TOOLS.is_on(pasted, 1)


def test_a_blank_has_no_blocks():
    assert Preset.decode(TOOLS.blank(pair()[0])).blocks() == []


def test_a_recorded_snapshot_change_is_the_floors():
    found = [(t, Preset.decode(b)) for t, _, b in blobs(real_data.path_of('HXU_TEST_RECORDING'))]
    before, after = (next(p for t, p in found if abs(t - at) < 0.06) for at in (104.2, 105.4))
    assert TOOLS.select_snapshot(before.encode(), after.current_snapshot) == after.encode()


def test_a_folder_of_presets(tmp_path):
    one, two = pair()
    (tmp_path / '0_000.bin').write_bytes(one)
    (tmp_path / '2_005.bin').write_bytes(two)
    fake = read_folder(tmp_path)
    assert set(fake.presets) == {(0, 0), (2, 5)} and len(fake.setlists) == 8 and fake.buffer == one
    assert isinstance(fake, FakeFloor)


def test_real_presets_are_served():
    fake = read_folder(real_data.path_of('HXU_TEST_PRESETS'))
    c = FloorClient(fake.transport())
    c.connect()
    started = time.monotonic()
    for (setlist, number), stored in list(fake.presets.items())[::60]:
        c.load_preset(setlist, number)
        assert c.read_edit_buffer() == stored.blob
        for n in range(3):
            c.select_snapshot(n)
            assert Preset.decode(c.read_edit_buffer()).current_snapshot == n
    c.close()
    assert time.monotonic() - started < 20


SPILLOVER_START = bytes.fromhex("01 82 15 00 16 dc 00 14 82 13")      # (as read from a Floor)


def test_the_loaded_preset_is_read_with_preset_spillover_on(client):
    """With Preset Spillover on the stock firmware reads the stored preset's path 2 into the memory the answer is built in,
    after the name is written there: path 2's first bytes stand where the name belongs, the rest is whole."""
    fake, c = client
    whole = c.read_edit_buffer()
    fake.buffer = SPILLOVER_START + whole[10:]
    assert c.read_edit_buffer() == whole
    assert Preset.decode(c.read_edit_buffer()).encode() == whole            # (and so it is written back)


def test_only_a_preset_gets_its_name_back(client):
    fake, c = client
    whole = c.read_edit_buffer()
    for other in (SPILLOVER_START + whole[11:], SPILLOVER_START + whole[10:13] + b"\0" * 48 + whole[61:], b"\1" * 4000):
        fake.buffer = other
        assert c.read_edit_buffer() == other
