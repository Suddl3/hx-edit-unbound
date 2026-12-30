"""The client against the FakeFloor, through real frames and streams."""
import threading
import time
from dataclasses import replace

import pytest
from fakefloor import FAST, FakeFloor, SimpleBlobs
from hxhost import irfile
from hxhost import notices as n
from hxhost.client import FloorClient
from hxhost.errors import (AnswerTimeout, FloorError, FloorNotFound, LinkLost, NotConnected, Refused)
from hxhost.protocol import Ed, K, Lib, Service


class Rig:
    def __init__(self, floor, timing=FAST):
        self.floor, self.notices, self.lost = floor, [], []
        self.client = FloorClient(floor.transport(timing), self.notices.append, self.lost.append)

    def wait(self, done, seconds=2.0):
        end = time.monotonic() + seconds
        while not done():
            assert time.monotonic() < end, f"waited in vain; notices {self.notices}, lost {self.lost}"
            time.sleep(0.002)

    def told(self, *kinds):
        """Waits for exactly these notices, then forgets them."""
        self.wait(lambda: len(self.notices) >= len(kinds))
        time.sleep(0.02)
        got, self.notices[:] = list(self.notices), []
        assert [type(x) if type(x) is not n.Notice else x.kind for x in got] == list(kinds)
        return got


@pytest.fixture
def rig():
    rig = Rig(FakeFloor())
    rig.client.connect()
    yield rig
    links = rig.floor.link
    rig.client.close()
    assert links.errors == [] and links.closed


def preset(rig):
    return SimpleBlobs.read(rig.floor.buffer)


# -- reading
def test_lists(rig):
    c = rig.client
    c.hello_librarian()
    assert [(s.index, s.name) for s in c.setlists()] == [(0, "ONE"), (1, "TWO"), (2, "THREE")]
    names = c.preset_names(0)
    assert len(names) == 128 and (names[2].index, names[2].name) == (2, "Made Up 2")
    assert [e.index for e in c.preset_names(2)] == list(range(128))
    assert [(i.index, i.name, i.raw[K.HASH]) for i in c.irs()] == [(0, "Room", irfile.digest(bytes(8192)))]
    assert [(f.name, f.raw[K.FAVOURITE_MODEL]) for f in c.favourites()] == [("Fav", 380)]


def test_reads(rig):
    c = rig.client
    now = c.current()
    assert (now.setlist, now.preset, now.name, now.edited, now.snapshot) == (0, 0, "Made Up 0", False, 0)
    assert c.read_edit_buffer() == rig.floor.buffer
    assert c.read_stored_preset(0, 1) == rig.floor.presets[0, 1].blob
    assert c.read_stored_preset(1, 1) is None
    assert c.setting(33) is True
    assert c.all_settings()[2][14] == 1
    assert c.global_eq().on is False and len(c.global_eq().values) == 13
    assert c.read_63() == {0x3F: False}


# -- changing, with the notices of the recordings
def test_value(rig):
    assert rig.client.set_value(5, 2, 0.25) == 0.25
    (told,) = rig.told(n.ValueChanged)
    assert (told.block, told.param, told.value) == (5, 2, 0.25)
    rig.client.set_value(5, 2, 0.25)
    rig.told()
    assert preset(rig)["blocks"][5]["values"][2] == 0.25 and rig.client.current().edited


@pytest.mark.parametrize("block", [0, 9])
def test_input_and_output(rig, block):
    rig.client.select_block(block)
    assert rig.told(n.Selected)[0].block == block
    rig.client.set_value(block, 0, 0.2)
    assert rig.told(n.ValueChanged)[0].block == block


def test_own_blob_tools_need_own_blobs():
    with pytest.raises(ValueError):
        FakeFloor(SimpleBlobs())


def test_bypass_select_clear(rig):
    c = rig.client
    c.set_bypass(1, False)
    (told,) = rig.told(n.BypassChanged)
    assert (told.block, told.on) == (1, False)
    c.select_block(3)
    assert rig.told(n.Selected)[0].block == 3
    c.clear_block(3)
    gone, _ = rig.told(n.Assigned, n.BlockCleared)
    assert (gone.source, gone.assigned) == (7, False)
    assert 3 not in preset(rig)["blocks"]


def test_model_add_move(rig):
    c = rig.client
    assert c.set_model(5, 591)[K.BODY][K.ENTRY] == {K.HAS_CAB: False, K.MODEL: 591, K.CAB: -1}
    assert rig.told(49, n.ModelChanged)[1].block == 5
    assert c.add_block(2, 510, kind=1)[K.BODY][K.KIND] == 1
    rig.told(n.ModelChanged, 22, 22)
    c.move_block(2, 7)
    assert preset(rig)["blocks"][7]["model"] == 510


def test_snapshots(rig):
    c = rig.client
    change = (n.SnapshotBegins, n.BypassChanged, 23, n.SnapshotDone)
    c.copy_snapshot()
    rig.told(n.SnapshotPasted)
    c.select_snapshot(2)
    assert rig.told(*change)[1].on is True
    assert c.current().snapshot == 2
    c.paste_snapshot()
    assert rig.told(n.SnapshotPasted, *change)[2].on is False


@pytest.mark.parametrize("late", [False, True])
def test_whole_buffer_waits_for_the_finish(rig, late):
    rig.floor.finish_late = late
    blob = SimpleBlobs().make({n: 1 for n in range(1, 300)})
    assert len(blob) > 10000
    rig.client.write_edit_buffer(blob)
    assert rig.floor.buffer == rig.client.read_edit_buffer() == blob
    assert rig.client.current().edited
    rig.told(n.SettingChanged, n.Finished, n.BufferLoaded)


def test_load_and_store(rig):
    c = rig.client
    c.load_preset(0, 1)
    rig.told(n.PresetLoads, n.SettingChanged, n.Finished, n.Assigned, n.Assigned, n.SettingChanged, n.PresetLoaded)
    assert c.current().name == "Made Up 1"
    c.set_value(1, 0, 0.75)
    rig.told(n.ValueChanged)
    c.store_edit_buffer(1, 9, "Näme")
    stored, named, *_ = rig.told(n.PresetStored, n.PresetNamed, n.SettingChanged, n.SettingChanged, n.PresetLoads,
                                 n.PresetLoaded)    # (another place)
    assert (stored.setlist, stored.preset, named.name) == (1, 9, "Näme")
    assert c.read_stored_preset(1, 9) == rig.floor.buffer
    assert not c.current().edited


# -- the unit's own changes
def test_by_foot(rig):
    f = rig.floor
    f.foot_bypass(1, False)
    f.foot_value(1, 0, 0.1)
    f.foot_setting(16, 90.0)
    assert rig.told(n.BypassChanged, n.ValueChanged, n.SettingChanged)[2].value == 90.0
    f.foot_snapshot(3)
    rig.told(n.SnapshotBegins, n.BypassChanged, 23, n.SnapshotDone)
    f.foot_preset(0, 2)
    rig.told(n.PresetLoads, n.SettingChanged, n.Assigned, n.Assigned, n.SettingChanged, n.PresetLoaded)
    assert rig.client.current().preset == 2


@pytest.mark.parametrize("body", [{0x69: 99, 0x6A: {1: 2}}, {0x69: 49, 0x6A: None}, {0x69: 30, 0x6A: {0x79: 20}},
                                  {0x69: 20, 0x6A: None}, {5: 5}, [1, 2], None])
def test_unknown_notices_are_passed_on(rig, body):
    rig.floor.tell(body)
    (told,) = rig.told(body.get(0x69) if isinstance(body, dict) else None)
    assert told.data == (body[0x6A] if isinstance(body, dict) and 0x69 in body else body)


def test_a_notice_that_does_not_decode(rig):
    rig.floor._tell_raw(b"\xc1\xc1")
    assert rig.told(None)[0].data == b"\xc1\xc1"


def test_callbacks_may_ask_and_may_fail(rig):
    seen = []

    def on_notice(notice):
        seen.append(rig.client.current().name)
        raise RuntimeError("a bug in the callback")
    rig.client.on_notice = on_notice
    rig.client.set_bypass(1, False)
    rig.client.set_bypass(1, True)
    rig.wait(lambda: len(seen) == 2)
    assert rig.client.connected


# -- trouble
def test_refusals(rig):
    rig.floor.refuse(Ed.SET_BYPASS, 7)
    with pytest.raises(Refused) as caught:
        rig.client.set_bypass(1, False)
    assert (caught.value.cmd, caught.value.error) == (Ed.SET_BYPASS, 7)
    for wrong in (lambda c: c.set_value(8, 0, 0.1), lambda c: c.write_edit_buffer(b"no preset"),
                  lambda c: c.load_preset(9, 0), lambda c: c.paste_snapshot()):
        with pytest.raises(Refused):
            wrong(rig.client)
    rig.told()
    assert not rig.client.current().edited


def test_a_late_answer_is_not_taken_for_the_next(rig):
    rig.floor.answer_late(Ed.READ_SETTING, 0.8)
    with pytest.raises(AnswerTimeout):
        rig.client._transport.request(6, Ed.READ_SETTING, {K.SETTING: 14}, timeout=0.03)
    for _ in range(50):
        assert rig.client.setting(33) is True
        time.sleep(0.02)
    rig.floor.answer_late(Ed.READ_SETTING, 0.1)
    assert rig.client.setting(14) == 1


def test_a_finish_that_overtakes_the_answer(rig):
    rig.floor.answer_late(Ed.WRITE_BUFFER, 0.1)
    rig.client.write_edit_buffer(rig.floor.buffer)
    time.sleep(0.12)
    assert rig.client.setting(14) == 1


def test_no_answer(rig):
    rig.floor.never_answer(Lib.SETLISTS)
    with pytest.raises(AnswerTimeout):
        rig.client.setlists()
    assert len(rig.client.setlists()) == 3 and rig.client.connected


@pytest.mark.parametrize("how", [lambda f: f.lose_link(), lambda f: f.link.skip_frame(4),
                                 lambda f: f.link.hang_up(6)], ids=["cable", "gap", "hang up"])
def test_a_lost_link_is_told_once_and_connect_brings_it_back(rig, how):
    how(rig.floor)
    rig.wait(lambda: rig.lost)
    assert not rig.client.connected
    with pytest.raises(LinkLost):
        rig.client.current()
    rig.client.connect()
    assert rig.client.current().name == "Made Up 0"
    rig.client.set_bypass(1, False)
    rig.told(n.BypassChanged)
    assert len(rig.lost) == 1


def test_silence_is_a_loss():
    rig = Rig(FakeFloor(), replace(FAST, silence=0.3))
    rig.client.connect()
    rig.floor.go_silent()
    rig.wait(lambda: rig.lost)
    rig.client.connect()
    assert rig.client.setting(14) == 1
    rig.client.close()


def test_a_pc_that_did_not_listen_for_a_while_keeps_the_link(monkeypatch):
    """Too busy, or asleep: the first look after that may find nothing yet."""
    rig = Rig(FakeFloor(), replace(FAST, silence=0.3))
    rig.client.connect()
    link, over = rig.floor.link, threading.Event()
    read = link.read

    def stalled(timeout):
        monkeypatch.setattr(link, "read", read)
        time.sleep(0.5)
        over.set()
        return b""
    monkeypatch.setattr(link, "read", stalled)
    assert over.wait(5)
    time.sleep(0.1)
    assert rig.lost == [] and rig.client.setting(14) == 1
    rig.client.close()


def test_an_answer_that_came_in_time_counts_though_it_is_read_late(monkeypatch):
    rig = Rig(FakeFloor(), replace(FAST, answer=0.2))
    rig.client.connect()
    link, go = rig.floor.link, threading.Event()
    read = link.read
    monkeypatch.setattr(link, "read", lambda timeout: (go.wait(5), read(timeout))[1])
    threading.Timer(0.35, go.set).start()               # (all of this program stood still meanwhile)
    assert rig.client.setting(14) == 1 and rig.lost == []
    rig.client.close()


def test_a_request_under_way_fails_at_once(rig):
    rig.floor.never_answer(Ed.CURRENT)
    threading.Timer(0.05, rig.floor.lose_link).start()
    start = time.monotonic()
    with pytest.raises(LinkLost):
        rig.client.current()
    assert time.monotonic() - start < 0.5


def test_connect_waits_for_the_old_streams_to_die(rig):
    rig.floor.lose_link(stale=0.7)
    rig.wait(lambda: rig.lost)
    rig.client.connect()
    assert rig.client.setting(14) == 1


def test_connect_while_the_floor_is_away(rig):
    rig.floor.lose_link(away=0.2)
    rig.wait(lambda: rig.lost)
    with pytest.raises(FloorNotFound):
        rig.client.connect()
    time.sleep(0.5)
    rig.client.connect()
    assert rig.client.connected


def test_reconnect_from_the_lost_callback(rig):
    back = threading.Event()
    rig.client.on_lost = lambda error: (rig.client.connect(), back.set())
    rig.floor.lose_link()
    assert back.wait(2) and rig.client.setting(14) == 1


# -- the link itself
def test_closed_and_never_connected():
    floor = FakeFloor()
    client = FloorClient(floor.transport())
    with pytest.raises(NotConnected):
        client.current()
    client.close()
    others = set(threading.enumerate())                 # (of tests before this one: they may end at any time)
    client.connect()
    ours = set(threading.enumerate()) - others
    client.close()
    client.close()
    assert len(ours) == 2 and not any(thread.is_alive() for thread in ours) and floor.link.closed
    with pytest.raises(NotConnected):
        client.current()


def test_heartbeats_keep_an_idle_link(rig):
    time.sleep(2.5)                                     # longer than the silence limit of either side
    assert rig.client.setting(14) == 1 and rig.lost == []


def test_many_threads(rig):
    failures = []

    def work(number):
        try:
            for i in range(60):
                if number % 2:
                    assert rig.client.setting(33) is True
                    assert rig.client.read_edit_buffer()
                else:
                    assert rig.client.read_stored_preset(0, i % 3) == rig.floor.presets[0, i % 3].blob
        except Exception as error:
            failures.append(error)
    threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert failures == []


def test_a_reordered_setlist_lists_each_preset_at_its_place(rig, monkeypatch):
    """The number of an entry is the Floor's own of the preset; after a reorder only the order says the places."""
    client = rig.client
    answer = [{0 + 1: {K.NAME: b'B\0'}}, {0 + 0: {K.NAME: b'A\0'}}, {0 + 2: {K.NAME: b'C\0'}}]
    monkeypatch.setattr(client, '_librarian', lambda cmd, params=None: answer)
    assert [(e.index, e.name) for e in client.preset_names(0)] == [(0, 'B'), (1, 'A'), (2, 'C')]


@pytest.mark.parametrize('answers, given', [([None, b'P' * 7000], b'P' * 7000), ([None, None], None), ([b'P' * 7000], b'P' * 7000)])
def test_a_place_is_empty_only_when_the_floor_says_so_twice(rig, monkeypatch, answers, given):
    left = list(answers)
    monkeypatch.setattr(rig.client, '_librarian', lambda cmd, params=None: left.pop(0))
    assert rig.client.read_stored_preset(0, 0) == given and left == []


class Watched:
    """A transport that takes its time, and notes what ran at the same time and when."""
    between, settle, connected = 0.03, 0.0, True

    def __init__(self):
        self.running, self.together, self.reads, self.changed = 0, 0, [], threading.Lock()

    def request(self, service, cmd, params=None, timeout=None, turn=None):
        with self.changed:
            self.running += 1
            self.together = max(self.together, self.running)
        begun = time.monotonic()
        time.sleep(0.005)
        with self.changed:
            self.running -= 1
        if cmd == Lib.READ_PRESET and service == Service.LIBRARIAN:
            self.reads.append((begun, time.monotonic()))
        return b"x" * 7000


def test_stored_presets_are_read_with_a_rest_and_never_during_a_load():
    transport = Watched()
    client = FloorClient(transport)
    jobs = [threading.Thread(target=lambda: [client.read_stored_preset(0, n) for n in range(8)]) for _ in range(2)]
    jobs.append(threading.Thread(target=lambda: [client.load_preset(0, n) for n in range(20)]))
    for job in jobs:
        job.start()
    for job in jobs:
        job.join(10)
    assert len(transport.reads) == 16 and transport.together == 1
    assert all(later[0] - earlier[1] >= 0.029 for earlier, later in zip(transport.reads, transport.reads[1:]))


@pytest.mark.parametrize("stir", ["load", "setting", "whole buffer", "at the unit", "a setting at the unit"])
@pytest.mark.parametrize("touch", [lambda c: c.read_stored_preset(0, 1), lambda c: c.preset_names(0), lambda c: c.irs(), lambda c: c.read_ir(3),
                                   lambda c: c.write_ir(5, "x", bytes(8192)), lambda c: c.write_stored_preset(1, 1, "x", b"P" * 7000),
                                   lambda c: c.store_edit_buffer(1, 1, "x"), lambda c: c.rename_preset(0, 1, "x"),
                                   lambda c: c.rename_ir(3, "x"), lambda c: c.favourites(),
                                   lambda c: c.read_favourite(0), lambda c: c.use_favourite(1, 0), lambda c: c.delete_favourite(0),
                                   lambda c: c.rename_setlist(1, "x")],
                         ids=["read", "names", "irs", "samples", "write IR", "write", "save", "rename", "rename IR", "favourites",
                              "read favourite", "use favourite", "delete favourite", "rename setlist"])
def test_no_file_is_opened_until_the_floor_has_saved_its_settings(stir, touch):
    rig, asked = Rig(FakeFloor(), replace(FAST, settle=0.25)), []
    rig.client.connect()
    rig.client.hello_librarian()
    request = rig.client._transport.request
    rig.client._transport.request = lambda service, cmd, *more, **named: (asked.append((service, cmd, time.monotonic())), request(service, cmd, *more, **named))[1]
    told, began = len(rig.notices), time.monotonic()
    {"load": lambda: rig.client.load_preset(0, 1), "setting": lambda: rig.client.write_setting(3, 1),
     "whole buffer": lambda: rig.client.write_edit_buffer(rig.client.read_edit_buffer()),
     "at the unit": lambda: rig.floor.foot_preset(0, 1), "a setting at the unit": lambda: rig.floor.foot_setting(3, 1)}[stir]()
    rig.wait(lambda: len(rig.notices) > told or stir in ("setting", "whole buffer"))
    asked.clear()
    try:
        touch(rig.client)
    except FloorError:                          # (an empty slot, a made-up blob: only the time counts)
        pass
    assert asked and asked[0][2] - began >= 0.23


class Answers(Watched):
    """Gives these answers, one after another."""
    between = 0.0

    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)

    def request(self, service, cmd, params=None, timeout=None, turn=None):
        return self.answers.pop(0)


WHOLE, STUB = b"p" * 7000, b"b" * 561


@pytest.mark.parametrize("read", [lambda c: c.read_stored_preset(5, 10), lambda c: c.read_edit_buffer()])
def test_an_empty_or_blank_answer_counts_only_when_it_comes_twice(read):
    for answers, right in ([[WHOLE], WHOLE], [[STUB, WHOLE], WHOLE], [[None, STUB, WHOLE], WHOLE], [[STUB, STUB], STUB]):
        transport = Answers(*answers)
        assert read(FloorClient(transport)) == right and not transport.answers


def test_an_empty_place_that_was_read_as_blank_once_is_empty():
    assert FloorClient(Answers(STUB, None, None)).read_stored_preset(5, 10) is None


def test_an_answer_that_never_comes_twice_running_is_no_answer():
    with pytest.raises(FloorError):
        FloorClient(Answers(*[None, STUB] * 10)).read_stored_preset(5, 10)


class Loading(Rig):
    """A Floor that takes a while to load a preset, and meanwhile answers every read of a whole one with nothing."""

    def __init__(self, answer=None):
        floor = FakeFloor()
        floor.load_takes, self.busy, self.meanwhile = 0.25, 0.0, 0
        super().__init__(floor, replace(FAST, between=0.01))
        load, stored = floor._load_stored, floor._read_stored

        def loads(*given):
            self.busy = time.monotonic() + floor.load_takes
            load(*given)

        def during(right):
            def read(p):
                if time.monotonic() >= self.busy:
                    return right(p)
                self.meanwhile += 1
                return answer
            return read
        floor._load_stored = loads
        floor.serve(Service.LIBRARIAN, Lib.READ_PRESET, during(stored))
        floor.serve(Service.EDITOR, Ed.READ_BUFFER, during(lambda p: floor.buffer))
        floor.serve(Service.EDITOR, Ed.LOAD_PRESET, floor._load)
        self.client.connect()


@pytest.fixture(params=[None, STUB[:200]])
def loading(request, monkeypatch):
    monkeypatch.setattr("hxhost.client.SHORTEST", 300)          # (the made-up presets have 332 bytes)
    rig = Loading(request.param)
    yield rig
    rig.client.close()


def test_a_load_at_the_unit_does_not_make_a_stored_preset_empty(loading):
    loading.floor.foot_preset(0, 2)
    assert loading.client.read_stored_preset(0, 1) == loading.floor.presets[0, 1].blob


def test_no_stored_preset_is_read_before_a_load_of_ours_has_ended(loading):
    loading.client.load_preset(0, 2)
    assert loading.client.read_stored_preset(0, 1) == loading.floor.presets[0, 1].blob
    assert loading.meanwhile == 0


def test_the_edit_buffer_is_not_read_as_blank_while_a_preset_is_loaded(loading):
    loading.floor.foot_preset(0, 2)
    assert loading.client.read_edit_buffer() == loading.floor.presets[0, 2].blob


def test_a_load_whose_end_is_not_told_holds_the_reading_up_only_once(loading, monkeypatch):
    monkeypatch.setattr("hxhost.client.LOAD_TAKES", 1.0, raising=False)
    loading.floor.load_takes = 60
    loading.client.load_preset(0, 2)
    loading.busy, begun = 0.0, time.monotonic()
    for number in range(3):
        assert loading.client.read_stored_preset(0, number) == loading.floor.presets[0, number].blob
    assert 0.9 < time.monotonic() - begun < 1.9


def test_presets_loaded_one_after_another_are_all_waited_for(loading, monkeypatch):
    monkeypatch.setattr("hxhost.client.LOAD_TAKES", 0.5, raising=False)
    loading.floor.load_takes, client = 0.3, loading.client
    held = loading.floor.presets[0, 1].blob
    tell, ends = loading.floor._tell_after, []
    loading.floor._tell_after = lambda seconds, *notice: ends.append(notice)      # (only the last one's end is told)
    taps = threading.Thread(target=lambda: [(loading.floor.foot_preset(0, 2), time.sleep(0.2)) for _ in range(4)] and tell(0.15, *ends[-1]))
    taps.start()
    loading.wait(lambda: not client._calm.is_set())
    assert client.read_stored_preset(0, 1) == held and loading.meanwhile == 0
    taps.join()


def test_a_place_with_a_name_of_its_own_is_never_empty():
    """The Floor lists an empty place as "New Preset"."""
    with pytest.raises(FloorError, match="^the preset at 010 in setlist 6 reads as empty, but is listed as Mine$"):
        FloorClient(Answers(None, None)).read_stored_preset(5, 10, "Mine")
    assert FloorClient(Answers(None, None)).read_stored_preset(5, 10, "New Preset") is None


IR_LIST = [{K.IR_SLOT: 3, K.NAME: b'Made\0'}]


@pytest.mark.parametrize('answers, slots', [([IR_LIST], [3]), ([[], IR_LIST], [3]), ([[], []], []), ([None, IR_LIST], [3])])
def test_an_empty_list_counts_only_when_it_comes_twice(answers, slots):
    transport = Answers(*answers)
    assert [entry.index for entry in FloorClient(transport).irs()] == slots and not transport.answers


def test_a_list_read_while_a_load_was_told_is_read_again():
    transport = Answers([], IR_LIST, IR_LIST)
    client = FloorClient(transport)
    ask = transport.request

    def request(*given, **more):
        client._loads += len(transport.answers) == 2        # (a load is told during the second)
        return ask(*given, **more)
    transport.request = request
    assert [entry.index for entry in client.irs()] == [3] and not transport.answers


def test_a_list_waits_for_the_end_of_a_load(loading):
    loading.client.load_preset(0, 2)
    assert [entry.name for entry in loading.client.preset_names(0)]
    assert loading.client._calm.is_set()


@pytest.mark.parametrize('job', [lambda client: client.read_ir_header(3), lambda client: client.clear_ir(3),
                                 lambda client: client.write_stored_preset(5, 10, "Mine", b"x" * 700)])
def test_no_job_begins_while_a_preset_is_loaded(job):
    transport = Answers(*[{}] * 3)
    client, begun = FloorClient(transport), []
    ask = transport.request
    transport.request = lambda *given, **more: (begun.append(client._calm.is_set()), ask(*given, **more))[1]
    client._calm.clear()
    client._load_at = time.monotonic()
    threading.Timer(0.2, client._calm.set).start()
    job(client)
    assert begun == [True] * 3


@pytest.mark.parametrize('job', [lambda client: client.clear_ir(3), lambda client: client.delete_favourite(1)])
def test_no_preset_is_loaded_while_storage_is_written(job):
    transport = Answers(*[{}] * 4)
    client, asked = FloorClient(transport), []
    ask = transport.request

    def request(service, cmd, params=None):
        asked.append(cmd)
        if len(asked) == 2:                                 # (the write itself: a load is asked for meanwhile)
            loader.start()
            time.sleep(0.2)
            assert len(asked) == 2
        return ask(service, cmd, params)
    transport.request = request
    loader = threading.Thread(target=client.load_preset, args=(0, 2))
    job(client)
    loader.join(5)
    assert asked.count(Ed.LOAD_PRESET) == 1 and asked.index(Ed.LOAD_PRESET) >= 2


@pytest.mark.parametrize('job', [lambda client: client.clear_ir(3), lambda client: client.write_ir(3, "Mine", bytes(irfile.BYTES)),
                                 lambda client: client.delete_favourite(1), lambda client: client.write_stored_preset(5, 10, "Mine", b"x" * 700)])
def test_a_load_asked_for_as_a_write_begins_waits_for_its_end(job):
    transport = Answers(*[{}] * 4)
    client, asked = FloorClient(transport), []
    ask = transport.request

    def request(service, cmd, params=None):
        asked.append(cmd)
        if len(asked) == 1:                                 # (the job has begun, nothing is written yet)
            loader.start()
            time.sleep(0.2)
        return ask(service, cmd, params)
    transport.request = request
    loader = threading.Thread(target=client.load_preset, args=(0, 2))
    job(client)
    loader.join(5)
    assert asked.index(Lib.JOB_END) == 2 and asked[3] == Ed.LOAD_PRESET


def test_a_job_that_waited_for_another_does_not_begin_in_a_load():
    transport = Answers(*[{}] * 6)
    client, begun = FloorClient(transport), []
    ask = transport.request
    transport.request = lambda service, cmd, params=None: (begun.append(client._calm.is_set()) if cmd == Lib.JOB_BEGIN else None, ask(service, cmd, params))[1]
    client._ir_job.acquire()                                # (another job)
    waits = threading.Thread(target=client.read_ir_header, args=(3,))
    waits.start()
    time.sleep(0.1)
    client._load_at = time.monotonic()
    client._calm.clear()                                    # (a load begins at the unit)
    client._ir_job.release()
    time.sleep(0.2)
    assert begun == []
    client._calm.set()
    waits.join(5)
    assert begun == [True]
