"""Frames, messages and names."""
import pytest
from hxhost import wire


def test_frame_round_trip():
    for frame in (wire.Frame(0x1080, 0x3ED, wire.DATA | wire.WINDOW, 200, 0x1234, b"abcde"),
                  wire.Frame(0x1080, 0x3ED, wire.SYN | wire.WANT_HEARTBEAT, 1, 0x1000, mtu=512, type=wire.TYPE_SYN),
                  wire.Frame(1, 2, None, data=b"abc")):
        assert wire.parse_frames(frame.encode()) == [frame]


def test_syn_bytes():
    frame = wire.Frame(0x1080, 0x3ED, 0x21, 1, 0x1000, mtu=0x200, type=wire.TYPE_SYN)
    assert frame.encode().hex() == "0c0000288010ed03000000020001002100100000"


def test_several_frames_in_one_transfer_with_any_padding():
    frames = [wire.Frame(1, 2, wire.DATA, n, 0, b"x" * n) for n in range(1, 6)]
    assert wire.parse_frames(b"".join(wire.pad4(f.encode(), b"\xff") for f in frames)) == frames


@pytest.mark.parametrize("data", [wire.Frame(1, 2, 4, 1, 0, b"abcd").encode()[:-1], bytes.fromhex("0000002801000200")])
def test_broken_frames(data):
    with pytest.raises(wire.WireError):
        wire.parse_frames(data)


def test_messages_from_any_cut():
    messages = [wire.Message(1, 6, b"a" * 700), wire.Message(0, 0x2810, b""), wire.Message(1, 2, b"z")]
    data = b"".join(m.encode() for m in messages)
    for size in (1, 7, 256, len(data)):
        reader = wire.MessageReader()
        assert [m for at in range(0, len(data), size) for m in reader.feed(data[at:at + size])] == messages
        assert reader.left == 0


def test_absurd_length_is_an_error():
    with pytest.raises(wire.WireError):
        wire.MessageReader().feed(b"\0\0\0\0\xff\xff\xff\xff")


def test_names_keep_odd_bytes():
    assert wire.from_name(b"Name\0junk") == "Name"
    assert wire.to_name(wire.from_name(b"caf\xe9\0")) == b"caf\xe9\0"
    assert wire.from_name(None) == ""


def test_pack_is_float32_and_old_strings():
    assert wire.pack(0.5) == b"\xca\x3f\x00\x00\x00"
    assert wire.pack(b"x" * 40)[:3] == b"\xda\x00\x28"     # no str8 and no bin
    with pytest.raises(wire.WireError):
        wire.unpack(b"\x01\x02")
