"""Real recordings of HX Edit through our framing: every byte must survive. HXU_TEST_RECORDING names one or more .bin
files (os.pathsep between them). A record is {u64 ns, u8 1 = from the host, u32 length} and one USB transfer."""
import os
import struct
from pathlib import Path

import pytest
from hxhost import wire
from hxhost.client import FloorClient
from hxhost.notices import Notice, parse_notice
from hxhost.protocol import Ed, K, Lib, N, Service

PATHS = [p for p in os.environ.get("HXU_TEST_RECORDING", "").split(os.pathsep) if p]
pytestmark = pytest.mark.skipif(not PATHS, reason="HXU_TEST_RECORDING is not set")


@pytest.fixture(scope="module", params=PATHS or [None], ids=lambda p: Path(p).stem if p else "none")
def transfers(request):
    data, at, out = Path(request.param).read_bytes(), 0, []
    while at < len(data):
        _, host, size = struct.unpack_from("<QBI", data, at)
        out.append((bool(host), data[at + 13:at + 13 + size]))
        at += 13 + size
    return out


def messages(transfers, from_host):
    """(port of the Floor, message) of one direction; also the gaps in the sequence numbers."""
    readers, last, out, gaps = {}, {}, [], 0
    for host, data in transfers:
        if host != from_host:
            continue
        for f in wire.parse_frames(data):
            key = f.dst if host else f.src
            if f.flags & wire.SYN or key not in readers:        # (a recording can begin in the middle of a stream)
                readers[key] = wire.MessageReader()
            elif f.seq != last[key] + 1 & 0xFF:
                gaps += 1
            last[key] = f.seq
            if f.flags & wire.DATA:
                out += [(key, m) for m in readers[key].feed(f.data)]
    return out, gaps, sum(r.left for r in readers.values())


def test_every_frame_is_rebuilt(transfers):
    for host, data in transfers:
        built = b"".join(wire.pad4(f.encode()) for f in wire.parse_frames(data))
        if host:
            assert built == data
        else:                                           # the Floor's padding is whatever lay in its memory
            (frame,) = wire.parse_frames(data)
            assert len(built) == len(data) and data.startswith(frame.encode())


def test_every_host_message_is_rebuilt(transfers):
    found, gaps, left = messages(transfers, True)
    assert len(found) > 20 and (gaps, left) == (0, 0)
    for _, m in found:
        assert m.first == 1
        if len(m.body) > 1:
            assert wire.pack(wire.unpack(m.body)) == m.body


def test_every_answer_decodes_and_known_notices_get_types(transfers):
    found, gaps, left = messages(transfers, False)
    assert left == 0 and gaps <= 2                      # the first recording misses two heartbeats
    raw = set()
    for port, m in found:
        if len(m.body) == 1 or port == 0x3EF and m.body[:1] == b"\x05":
            continue                                    # choice of service; HX Edit's version question
        content = wire.unpack(m.body)
        if port == 0x3F0 and type(notice := parse_notice(content)) is Notice:
            raw.add((notice.kind, notice.data.get(K.SUBKIND)))
    storage = {(1, None), (4, 6), (8, 5)}               # a write to storage: done, and two about its place
    assert raw <= {(N.AFTER_SNAPSHOT, None), (N.BLOCK, 47), (N.SETTING, 27)} | storage


def test_a_replayed_answer_finds_its_request(transfers):
    asked = {(p, wire.unpack(m.body)[K.SEQ]) for p, m in messages(transfers, True)[0] if len(m.body) > 1}
    got = [wire.unpack(m.body) for p, m in messages(transfers, False)[0] if p == 0x3ED and len(m.body) > 1]
    assert got and all((0x3ED, a[K.SEQ]) in asked for a in got)


# The call that makes each recorded request, from the request's own parameters.
CALLS = {
    (Service.LIBRARIAN, Lib.HELLO): lambda c, p: c.hello_librarian(),
    (Service.LIBRARIAN, Lib.SETLISTS): lambda c, p: c.setlists(),
    (Service.LIBRARIAN, Lib.PRESET_NAMES): lambda c, p: c.preset_names(p[K.SETLIST]),
    (Service.LIBRARIAN, Lib.IRS): lambda c, p: c.irs(),
    (Service.LIBRARIAN, Lib.FAVOURITES): lambda c, p: c.favourites(),
    (Service.LIBRARIAN, Lib.JOB_BEGIN): lambda c, p: c._librarian(Lib.JOB_BEGIN, p),
    (Service.LIBRARIAN, Lib.IR_WRITE): lambda c, p: c.write_ir(p[K.IR_SLOT], wire.from_name(p[K.NAME]), p[K.BLOB]),
    (Service.LIBRARIAN, Lib.IR_HEADER): lambda c, p: c.read_ir_header(p[K.IR_SLOT]),
    (Service.LIBRARIAN, Lib.IR_SAMPLES): lambda c, p: c.read_ir(p[K.IR_SLOT]),
    (Service.LIBRARIAN, Lib.IR_CLEAR): lambda c, p: c.clear_ir(p[K.IR_SLOT]),
    (Service.EDITOR, Ed.WRITE_BUFFER): lambda c, p: c.write_edit_buffer(p[K.BLOB]),
    (Service.EDITOR, Ed.READ_BUFFER): lambda c, p: c.read_edit_buffer(),
    (Service.EDITOR, Ed.CURRENT): lambda c, p: c.current(),
    (Service.EDITOR, Ed.READ_SETTING): lambda c, p: c.setting(p[K.SETTING]),
    (Service.EDITOR, Ed.CLEAR_BLOCK): lambda c, p: c.clear_block(p[K.BLOCK]),
    (Service.EDITOR, Ed.SET_VALUE): lambda c, p: c.set_value(p[K.BLOCK], p[K.PARAM], p[K.VALUE], p[K.SUB]),
    (Service.EDITOR, Ed.ADD_BLOCK): lambda c, p: c.add_block(
        p[K.BLOCK], (b := p[K.NEW_BLOCK][K.BODY])[K.ENTRY][K.MODEL], b[K.KIND], b[K.ENTRY][K.CAB], b[K.ON]),
    (Service.EDITOR, Ed.SET_MODEL): lambda c, p: c.set_model(
        p[K.BLOCK], p[K.NEW_MODEL][K.MODEL], p[K.NEW_MODEL][K.CAB]),
    (Service.EDITOR, Ed.SET_BYPASS): lambda c, p: c.set_bypass(p[K.BLOCK], p[K.BYPASS_ON]),
    (Service.EDITOR, Ed.STORE_BUFFER): lambda c, p: c.store_edit_buffer(
        p[K.SETLIST], p[K.PRESET], wire.from_name(p[K.NAME])),
    (Service.EDITOR, Ed.GLOBAL_EQ): lambda c, p: c.global_eq(),
    (Service.EDITOR, Ed.SELECT_BLOCK): lambda c, p: c.select_block(p[K.BLOCK], p[K.SUB]),
    (Service.EDITOR, Ed.SELECT_SNAPSHOT): lambda c, p: c.select_snapshot(p[K.SNAPSHOT]),
    (Service.EDITOR, Ed.COPY_SNAPSHOT): lambda c, p: c.copy_snapshot(),
    (Service.EDITOR, Ed.PASTE_SNAPSHOT): lambda c, p: c.paste_snapshot(),
    (Service.EDITOR, Ed.READ_63): lambda c, p: c.read_63(),
}


def _at(p):
    return p[K.BLOCK], p[K.PARAM]


def _controller(c, p):
    if K.BYPASS_OF in p:
        return c.set_bypass_cc(p[K.BLOCK], p[K.CONTROLLER_NUMBER])
    if not p[K.CONTROLLER_SOURCE]:
        return c.remove_controller(*_at(p), p[K.SUB])
    return c.set_controller(*_at(p), p[K.CONTROLLER_SOURCE], p[K.CONTROLLER_NUMBER], p[K.SUB])


CALLS |= {(Service.EDITOR, command): call for command, call in {
    Ed.READ_SWITCH: lambda c, p: c.switch(p[K.SWITCH] - 1),
    Ed.ASSIGN_SWITCH: lambda c, p: c.assign_switch(p[K.BLOCK], p[K.SWITCH]),
    Ed.SWITCH_LABEL: lambda c, p: c.set_switch_label(p[K.SWITCH], wire.from_name(p[K.NAME])),
    Ed.SWITCH_COLOUR: lambda c, p: c.set_switch_colour(p[K.SWITCH], p[K.COLOUR]),
    Ed.SWITCH_MOMENTARY: lambda c, p: c.set_switch_momentary(p[K.SWITCH], p[K.MOMENTARY]),
    Ed.READ_CONTROLLER: lambda c, p: c.controller(*_at(p), p[K.SUB]),
    Ed.SET_CONTROLLER: _controller,
    Ed.CONTROLLER_LOW: lambda c, p: c.set_controller_low(*_at(p), p[K.VALUE], p[K.SUB]),
    Ed.CONTROLLER_HIGH: lambda c, p: c.set_controller_high(*_at(p), p[K.VALUE], p[K.SUB]),
    Ed.CONTROLLER_CC: lambda c, p: c.set_controller_cc(*_at(p), p[K.CONTROLLER_NUMBER], p[K.SUB]),
    Ed.NAME_SNAPSHOT: lambda c, p: c.name_snapshot(p[K.SNAPSHOT], wire.from_name(p[K.NAME])),
    Ed.SNAPSHOT_COLOUR: lambda c, p: c.set_snapshot_colour(p[K.SNAPSHOT], p[K.COLOUR]),
    Ed.MOVE_BLOCK: lambda c, p: c.move_block(p[K.MOVE_FROM], p[K.MOVE_TO]),
    Ed.PLACE_SPLIT: lambda c, p: c.place_split(p[K.BLOCK]),
    Ed.PLACE_JOIN: lambda c, p: c.place_join(p[K.BLOCK]),
    Ed.SET_ENDPOINT: lambda c, p: c.set_input(p[K.BLOCK], p[K.INPUT_SOURCE]) if K.INPUT_SOURCE in p
    else c.set_output(p[K.BLOCK], p[K.OUTPUT_TARGET]),
}.items()}

# Recorded, but left out of the client: they write the Floor's storage.
LEFT_OUT = {(Service.EDITOR, 0x19), (Service.LIBRARIAN, 0x06)}         # write a setting, rename a preset


class Replay:
    """A Transport that notes the one request made and gives the recorded result; the job around it is not noted."""
    on_notice = on_lost = None
    settle = 0.0

    def __init__(self, wanted, result):
        self.wanted, self.result, self.made = wanted, result, None

    def request(self, service, cmd, params=None, timeout=None):
        if cmd in (Lib.JOB_BEGIN, Lib.JOB_END) and (service, cmd) != self.wanted:
            return None
        assert self.made is None
        self.made = (service, cmd, wire.pack(params))
        return self.result


def test_the_client_sends_what_hx_edit_sent_and_reads_what_it_got(transfers):
    service_of = {0x3ED: Service.EDITOR, 0x3EF: Service.LIBRARIAN}
    answers = {(p, a[K.SEQ]): a for p, m in messages(transfers, False)[0]
               if p in service_of and len(m.body) > 1 and m.body[:1] != b"\x05" for a in [wire.unpack(m.body)]}
    for port, message in messages(transfers, True)[0]:
        if len(message.body) == 1:
            continue
        asked = wire.unpack(message.body)
        service, cmd, params = service_of[port], asked[K.CMD], asked[K.PARAMS]
        if (service, cmd) in LEFT_OUT:
            continue
        replay = Replay((service, cmd), answers[port, asked[K.SEQ]].get(K.RESULT))
        CALLS[service, cmd](FloorClient(replay), params)
        assert replay.made == (service, cmd, wire.pack(params))
