"""The editor's store, settings and metronome code over our link, unchanged, beside a hand on a knob."""
import threading
import time

import editor_doubles as e
import floor_metronome
import floor_settings
import floor_unbound
import msgpack
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST, FakeFloor
from floor_send import fresh_numbers
from floor_settings_change import Changes
from floor_store_live import LiveStore
from hxhost import notices
from hxhost.client import FloorClient
from hxhost.errors import NoTurn
from hxhost.protocol import Ed, K, Lib, Service
from hxhost.toollink import (NO_ANSWER, NOT_CONNECTED, PACKS, READ, STORE, WRITE, ToolLink, preset_lists, read_floor)
from floor_store_contract import OP
from test_floor_capture_store import P, capture
from test_floor_settings_change import LISTING


class Rig:
    def __init__(self):
        self.floor = FakeFloor()
        self.store, self.settings = e.with_store(self.floor), e.with_settings(self.floor)
        e.with_identity(self.floor)
        self.transport = self.floor.transport(FAST)
        self.told = []                                  # (when, notice)
        self.client = FloorClient(self.transport, lambda n: self.told.append((time.perf_counter(), n)), lambda _: None)
        self.client.connect()
        self.tools = ToolLink(self.transport)
        self.reading = floor_settings.Reading()
        self.firmware = read_floor(self.transport, self.reading)

    def live_store(self, **more):
        live = LiveStore(self.tools, **more)
        live.note({"type": "floorStoreLive", "event": "ready"})
        return live

    def changes(self, **more):
        changes = Changes(self.reading, self.tools, listing=LISTING, run=lambda work: work(), **more)
        changes.note({"type": "floorSettingsLive", "event": "ready"})
        return changes


@pytest.fixture
def rig():
    rig = Rig()
    yield rig
    rig.client.close()
    assert rig.floor.link.errors == []


def packed(**params):
    return msgpack.packb({P[k]: v for k, v in params.items()}, use_bin_type=False).hex()


INFO = {"op": OP["INFO"]}


# -- what the Floor says of itself
def test_identity_and_settings(rig):
    assert (rig.firmware.source, rig.firmware.nam_cost, rig.firmware.store.n) == ("floor", 2800, 128)
    assert rig.reading.state == "read" and rig.reading.table_state == "table"
    assert floor_metronome.supported(rig.reading)


def test_stock_firmware():
    floor = FakeFloor()
    transport = floor.transport(FAST)
    transport.connect()
    reading = floor_settings.Reading()
    assert read_floor(transport, reading) is None and reading.state == "not-asked"
    transport.close()


def test_preset_lists(rig, tmp_path):
    lists = preset_lists(rig.transport)([0, 2, 7])      # no setlist 7 on this Floor
    assert sorted(lists) == [0, 2] and lists[0][1] == (6, "Made Up 1") and lists[2][0][0] == 261   # (the Floor's own numbers, not places)
    assert fresh_numbers({}, tmp_path, read=preset_lists(rig.transport), keep=lambda numbers: None) is not None


# -- the store
def test_store_list_send_read(rig):
    live, (raw, meta) = rig.live_store(), capture()
    listed, why = live.run_job(rig.firmware, lambda c: c.list(), writes=False)
    assert why is None and listed.ok and listed.data == []
    sent, _ = live.run_job(rig.firmware, lambda c: c.upload(raw, meta))
    assert sent.ok and rig.store.files[sent.idx]["data"] == raw and rig.store.armed == 0
    assert [(s.idx, s.name) for s in live.listed] == [(sent.idx, "Capture 1")]
    got, _ = live.run_job(rig.firmware, lambda c: c.read(sent.idx), writes=False)
    assert got.ok and got.data == raw


def test_a_refusal_keeps_the_floors_number(rig):
    rig.store.fail[("INFO", 1)] = -61
    assert rig.tools("floor_store_request", packed(**INFO)) == {"rc": -61}


def test_no_answer_is_not_said_to_be_not_sent(rig, monkeypatch):
    monkeypatch.setattr("hxhost.toollink.ANSWER", 0.05)
    rig.store.fail[("INFO", 1)] = "silent"
    assert rig.tools("floor_store_request", packed(**INFO)) == NO_ANSWER
    assert rig.tools("floor_store_request", packed(**INFO))["rc"] == 0          # and the next one has its own answer


def test_busy_waits_and_gives_up(rig, monkeypatch):
    monkeypatch.setattr("hxhost.toollink.TURN", 0.05)
    rig.floor.answer_late(Lib.IRS, 0.4)
    reader = threading.Thread(target=rig.client.irs)
    reader.start()
    time.sleep(0.05)
    before = len(rig.floor.requests)
    assert rig.tools("floor_store_request", packed(**INFO)) == {"refused": "busy", "why": "editor"}
    assert len(rig.floor.requests) == before
    reader.join()
    busy = ToolLink(rig.transport, busy=lambda: True)
    assert busy("floor_store_request", packed(**INFO))["refused"] == "busy"
    assert busy("floor_store_status")["why"] == "busy" and busy("floor_setting_status") == {"ready": True}


@pytest.mark.parametrize("bad", ["", "zz", "c0", "93010203", None])
def test_no_params_no_request(rig, bad):
    before = len(rig.floor.requests)
    assert rig.tools("floor_store_request", bad) == {"refused": "bad", "why": "params"}
    assert len(rig.floor.requests) == before


# -- settings
def test_a_setting_is_changed_and_read_back(rig):
    changes = rig.changes()
    row = next(sid for sid, r in changes.rows.items() if sid in changes.shown and r.get("type") == "int"
               and r.get("change") is True and not r.get("pack") and len(r["words"]) > 1 and r.get("pc") == "ok")
    now = changes.values[row]
    to = next(w[0] for w in changes.rows[row]["words"] if w[0] != now)
    assert changes.request(WRITE, row, to) == {"rc": 0, "nil": True}
    assert changes.read(row) == (to, None) and rig.settings.values[row] == to


def test_only_known_settings_go_out(rig):
    before, word = len(rig.floor.requests), 0xA << 27 | 1
    for args in [(0x15, 1, 1), (WRITE, 1, None), (WRITE, 1, 1.5), (WRITE, 1, -1), (WRITE, 1, 0x10000), (READ, 1, 5),
                 (READ, True, None), (WRITE, 1, word), (WRITE, 58, 0xB << 27)]:
        assert rig.tools("floor_setting_request", *args) == {"refused": "bad", "why": "params"}, args
    assert len(rig.floor.requests) == before
    assert rig.tools("floor_setting_request", WRITE, 58, word) == {"rc": 0, "nil": True}
    assert PACKS == set(floor_unbound.WORDS)


def test_metronome(rig):
    metronome = floor_metronome.Metronome(rig.changes())
    metronome.pane("workbench")
    metronome.note({"type": "presetRound", "kind": "loaded", "key": "0:5"})

    def step_until(done):
        end = time.perf_counter() + 3
        while not (metronome.view() and done(metronome.view())):
            assert time.perf_counter() < end
            metronome.step()
            time.sleep(0.02)
    step_until(lambda view: view["state"] == "read")
    assert metronome.view()["own"] == floor_metronome.values(12)
    assert metronome.ask({"epoch": metronome.epoch, "to": 5})
    step_until(lambda view: view["own"] == floor_metronome.values(5))
    assert rig.settings.words() == [5] and metronome.view()["said"] is None


def test_the_floors_refusal_while_a_preset_loads(rig):
    rig.settings.script.append("loading")
    assert rig.tools("floor_setting_request", READ, 238, None) == {"rc": -3}


# -- the link goes
def test_no_link(rig):
    rig.client.close()
    assert rig.tools("floor_store_status")["why"] == "not-connected"
    assert rig.tools("floor_store_request", packed(**INFO)) == NOT_CONNECTED
    assert rig.tools("floor_setting_request", READ, 1, None) == NOT_CONNECTED
    assert rig.live_store().run_job(rig.firmware, lambda c: c.list())[0] is None


def test_link_lost_under_a_request(rig):
    rig.store.fail[("INFO", 1)] = "silent"
    threading.Timer(0.1, rig.floor.lose_link).start()
    assert rig.tools("floor_store_request", packed(**INFO)) == {"rc": 0, "nil": True}
    rig.client.connect()
    rig.floor.never_answer(READ)
    threading.Timer(0.1, rig.floor.lose_link).start()
    assert rig.tools("floor_setting_request", READ, 1, None) == {"lost": True, "why": "link"}


# -- turns
def test_turns_are_given_in_order(rig):
    """A row of quick requests on the same service does not keep another caller waiting."""
    stop = threading.Event()

    def row():
        while not stop.is_set():
            rig.transport.request(Service.LIBRARIAN, Lib.HELLO, {})
    rows = [threading.Thread(target=row) for _ in range(2)]
    [t.start() for t in rows]
    try:
        longest = 0.0
        for _ in range(50):
            began = time.perf_counter()
            rig.tools("floor_store_request", packed(**INFO))
            longest = max(longest, time.perf_counter() - began)
    finally:
        stop.set()
        [t.join() for t in rows]
    assert longest < 0.25


def test_no_turn_sends_nothing(rig):
    turns = rig.transport.life._one_at_a_time[Service.LIBRARIAN]
    assert turns.take(5)                                # (as a request under way has it, until its answer)
    with pytest.raises(NoTurn):
        rig.transport.request(Service.LIBRARIAN, Lib.HELLO, {}, turn=0.05)
    turns.give_back()
    rig.transport.request(Service.LIBRARIAN, Lib.HELLO, {}, turn=5)
    assert [cmd for _, cmd, _ in rig.floor.requests].count(Lib.HELLO) == 1


# -- beside a drag
RATE, VALUES = 60, 150


def drag(rig, beside=lambda stop: None):
    """Turns a knob 60 times a second, with beside(stop) on another thread; the answers' and the notices' delays, and how many requests
    of others the Floor got between the moment each value stood in line and the value: all, and the most in the same line."""
    stop, trouble, stood, me = threading.Event(), [], [], threading.get_ident()
    turns = rig.transport.life._one_at_a_time[Service.EDITOR]

    def of_the_editor():
        return [cmd for service, cmd, _ in list(rig.floor.requests) if service == Service.EDITOR]
    take = type(turns).take

    def noted(timeout=None):
        if threading.get_ident() != me:
            return take(turns, timeout)
        with turns._changed:                            # (nobody gets in line between the two)
            stood.append((len(rig.floor.requests), len(of_the_editor())))
            return take(turns, timeout)
    turns.take = noted

    def run():
        try:
            beside(stop)
        except BaseException as error:
            trouble.append(error)
    other = threading.Thread(target=run)
    rig.told.clear()
    before, start_at = len(rig.floor.requests), len(of_the_editor())
    other.start()
    start, due, answered = time.perf_counter() + 0.05, [], []
    for n in range(VALUES):
        due.append(start + n / RATE)
        time.sleep(max(0.0, due[-1] - time.perf_counter()))
        rig.client.set_value(5, 2, (n + 1) / 1024)
        answered.append(time.perf_counter() - due[-1])
    del turns.take
    stop.set()
    other.join(20)
    assert not other.is_alive() and trouble == []
    time.sleep(0.1)
    want = [(n + 1) / 1024 for n in range(VALUES)]
    assert [p[K.VALUE] for _, cmd, p in rig.floor.requests[before:] if cmd == Ed.SET_VALUE] == want
    values = [(when, n.value) for when, n in rig.told if isinstance(n, notices.ValueChanged)]
    assert [value for _, value in values] == want
    all_of_them = [cmd for _, cmd, _ in rig.floor.requests]
    came = [(n, one) for n, one in zip([n for n, cmd in enumerate(all_of_them) if n >= before and cmd == Ed.SET_VALUE],
                                       [n for n, cmd in enumerate(of_the_editor()) if n >= start_at and cmd == Ed.SET_VALUE])]
    assert len(stood) == len(came)
    return sorted(answered), sorted(when - d for (when, _), d in zip(values, due)), sorted(at[0] - n[0] for at, n in zip(came, stood)), max(at[1] - n[1] for at, n in zip(came, stood))


def tools_at_work(rig, done):
    """Store jobs one after another for the whole drag (send, read back, LIST), and settings reads beside them."""
    job = threading.Lock()                              # one for both, as the host gives it
    live, changes = rig.live_store(job_lock=job), rig.changes(job_lock=job)

    def work(stop):
        def settings():
            while not stop.is_set():
                assert changes.read(1)[1] is None
                assert changes.read(238) == (12, None)
                done["settings"] += 2
                time.sleep(0.02)
        reader = threading.Thread(target=settings)
        reader.start()
        while not stop.is_set():
            raw, meta = capture(done["jobs"] + 1)
            sent, why = live.run_job(rig.firmware, lambda c: c.upload(raw, meta))
            assert sent and sent.ok, why or sent.message
            got, why = live.run_job(rig.firmware, lambda c: c.read(sent.idx), writes=False)
            assert got and got.ok and got.data == raw, why or got.message
            done["jobs"] += 1
        reader.join()
    return work


@pytest.mark.parametrize("takes", [0.0, 0.005], ids=["quick", "5ms a store request"])
def test_a_drag_beside_the_tools(rig, takes, record_property):
    alone, *_ = drag(rig)
    rig.floor.takes[STORE] = takes                      # the Floor does nothing else meanwhile
    done, before = {"settings": 0, "jobs": 0}, len(rig.floor.requests)
    answers, told, others, ahead = drag(rig, tools_at_work(rig, done))
    commands = [cmd for _, cmd, _ in rig.floor.requests[before:]]
    first, last = commands.index(STORE), len(commands) - commands[::-1].index(STORE)
    assert commands[first:last].count(Ed.SET_VALUE) > VALUES * 0.95 and commands.count(STORE) > 100
    assert done["jobs"] >= 1 and done["settings"] > 20
    middle, late = answers[len(answers) // 2], answers[int(len(answers) * 0.98)]
    print(f"{done['jobs']} sends, {commands.count(STORE)} store requests, {done['settings']} settings reads; alone: middle {alone[len(alone) // 2] * 1e3:.1f} ms, last {alone[-1] * 1e3:.1f}; beside: middle "
          f"{middle * 1e3:.1f}, 98 % {late * 1e3:.1f}, last {answers[-1] * 1e3:.1f}; notices last {told[-1] * 1e3:.1f}; {others[-1]} others before one at the most, {ahead} in its line")
    # By order, which holds on a busy machine too: one under way and one in line are before it, never a whole send (over 100 requests).
    assert ahead <= 2 and others[int(len(others) * 0.9)] <= 10
