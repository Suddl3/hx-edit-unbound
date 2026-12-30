"""live/compare_floor.py on the made-up Floor: what differs is named, and nothing that was not read passes for the same."""
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import editor_doubles as e
import preset_samples as S
import pytest
import tone_models
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST, FakeFloor, PresetBlobs
from fakefloor.floor import StoredPreset
from hxhost import hxbackup, irfile
from hxhost.client import FloorClient
from hxhost.floorbackup import FloorReader, save_backup
from hxhost.floorjobs import FloorJobs
from hxhost.presetstore import PresetStore
from hxhost.protocol import Ed, K, Lib, Service
from hxhost.toollink import IDENTIFY, STORE

spec = importlib.util.spec_from_file_location("compare_floor", Path(__file__).parents[1] / "live" / "compare_floor.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)
BLOB = S.blob(tone_models.sections())
SAID = "NOTHING CAN BE SAID: "


class Rig:
    def __init__(self, folder):
        tools = PresetBlobs()
        self.fake = FakeFloor(tools, {(s, n): StoredPreset(f"Made {s}-{n}", tools.set_value(BLOB, 1, 0, 0, 0.1 * (n + 1))) for s in (0, 1) for n in (0, 1, 2)},
                              tools.blank(BLOB))
        self.store = e.with_store(self.fake)
        self.store.put_file(3, b"3" * 16, data=b"abc" * 700)
        e.with_identity(self.fake)
        self.saved, self.backup, self.timing = folder / "floor.saved", folder / "floor.hxb", FAST

    def run(self, do, path=None, **more):
        said = []
        self.fake.requests.clear()
        code = script.run(self.fake.transport(self.timing), do, path or self.saved, said.append, catalog=lambda firmware: tone_models.catalog(), **more)
        assert {(service, cmd) for service, cmd, _ in self.fake.requests} <= script.READS
        return code, said

    def back_up(self):
        transport = self.fake.transport(FAST)
        client, jobs = FloorClient(transport), FloorJobs(transport)
        client.connect()
        store = PresetStore(lambda: client, jobs, tone_models.catalog())
        save_backup(self.backup, FloorReader(lambda: client, jobs, tone_models.catalog(), store).everything().backup)
        transport.close()

    def put(self, *spot, blob=None, name=None):
        old = self.fake.presets[spot]
        self.fake.presets[spot] = StoredPreset(name or old.name, blob or old.blob)


@pytest.fixture
def rig(tmp_path):
    rig = Rig(tmp_path)
    code, said = rig.run("save")
    assert (code, said) == (0, ["saved: 6 presets, 1 IRs"])
    rig.back_up()
    return rig


def cut(blob):
    return blob[:len(blob) * 85 // 100]


def test_nothing_changed(rig):
    assert rig.run("compare") == (0, ["all as before"])
    assert {cmd for _, cmd, _ in rig.fake.requests} == {IDENTIFY, Ed.ALL_SETTINGS, Ed.CURRENT, Lib.SETLISTS, Lib.PRESET_NAMES, Lib.READ_PRESET, Lib.IRS, STORE}
    assert len([1 for _, cmd, _ in rig.fake.requests if cmd == Lib.READ_PRESET]) >= 384
    code, said = rig.run("compare", rig.backup)
    assert code == 0 and said[-1] == "all as before" and all(line.startswith("(not compared: ") for line in said[:-1]), said
    assert rig.run("save")[0] == 1 and rig.run("save", force=True)[0] == 0


def test_a_damaged_place(rig):
    rig.put(1, 2, blob=cut(rig.fake.presets[1, 2].blob), name="New Preset")
    size, short = len(BLOB), len(cut(BLOB))
    code, said = rig.run("compare")
    assert code == 1 and said == [f"002 in TWO: named 'New Preset', was 'Made 1-2', holds {short} bytes (damaged), was {size} bytes, others from byte {short} on",
                                  "(002 in TWO is damaged)", "1 difference"]
    code, said = rig.run("compare", rig.backup)
    assert code == 1 and said[-1] == "1 difference" and said[0].startswith(f"002 in TWO: named 'New Preset', was 'Made 1-2', holds {short} bytes (damaged)")
    rig.back_up()                                       # (it was so before)
    assert rig.run("save", force=True)[0] == 0
    for path in (rig.saved, rig.backup):
        code, said = rig.run("compare", path)
        assert code == 0 and said[-2:] == ["(002 in TWO is damaged)", "all as before"]


def test_each_thing_that_can_differ_has_its_line(rig):
    fake = rig.fake
    fake.presets[0, 95] = StoredPreset("More", BLOB)
    del fake.presets[1, 0]
    rig.put(0, 1, name="Other")
    rig.put(0, 2, blob=fake.blobs.set_value(BLOB, 1, 0, 0, 0.9))
    fake.setlists[2] = "DREI"
    fake.irs[0] = ("Room", irfile.digest(b"\1" * irfile.BYTES))
    fake.irs[4] = ("Hall", irfile.digest(bytes(irfile.BYTES)))
    fake.settings[73] = 1
    rig.store.put_file(5, b"5" * 16, data=b"abd" * 700)
    code, said = rig.run("compare")
    starts = ["setlist 3: named 'DREI', was 'THREE'", "001 in ONE: named 'Other', was 'Made 0-1'", "002 in ONE: holds", "095 in ONE: named 'More'",
              "000 in TWO: named 'New Preset', was 'Made 1-0', empty now", "IR slot 1: 'Room' is not the same one", "IR slot 5: new, 'Hall'",
              "capture 5: new", "setting SnapshotEdits: 1, was 0"]
    assert code == 1 and said[-1] == "9 differences" and len(said) == 10, said
    assert all(line.startswith(start) for line, start in zip(said, starts)), said
    code, said = rig.run("compare", rig.backup)
    assert code == 1 and said[-1] == "8 differences", said


def test_what_goes_with_the_loaded_preset(rig):
    rig.fake.settings.update({16: 99.0, 28: 5})
    assert rig.run("compare")[1][-1] == "1 difference"
    rig.fake.preset = 1
    assert rig.run("compare") == (0, ["all as before"])


def test_a_place_that_cannot_be_read_is_no_pass(rig):
    right = rig.fake._read_stored
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, lambda p: None if (p[K.SETLIST], p[K.PRESET]) == (0, 1) else right(p))
    for path in (rig.saved, rig.backup):
        code, said = rig.run("compare", path)
        assert code == 1 and said[0].startswith("001 in ONE: could not be read (") and said[-1] == "1 difference"
    other = rig.saved.with_name("other")
    code, said = rig.run("save", other)
    assert code == 1 and said[-1].startswith(SAID) and not other.exists()


@pytest.mark.parametrize("cmd", [Ed.ALL_SETTINGS, Ed.CURRENT, Lib.SETLISTS, Lib.PRESET_NAMES, Lib.IRS, STORE, "silent"])
def test_a_list_that_cannot_be_read_ends_it(rig, cmd):
    if cmd == "silent":
        rig.fake.serve(Service.EDITOR, IDENTIFY, lambda p: {"strange": 1})
    else:
        rig.fake.refuse(cmd)
    code, said = rig.run("compare")
    assert code == 1 and said[-1].startswith(SAID), said


def test_a_lost_link(rig):
    right, count = rig.fake._read_stored, []

    def pulled(p):
        count.append(1)
        if len(count) == 200:
            rig.fake.lose_link()
        return right(p)
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, pulled)
    code, said = rig.run("compare")
    assert code == 1 and said[-1].startswith(SAID) and len(said) == 1
    count.clear()
    other = rig.saved.with_name("other")
    assert rig.run("save", other)[0] == 1 and not other.exists()


def test_files_that_are_none(rig, tmp_path):
    whole = rig.saved.read_bytes()
    for data in (b"", b"no such thing", whole[:-20], hxbackup.MAGIC + b"\0" * 60):
        (tmp_path / "x").write_bytes(data)
        code, said = rig.run("compare", tmp_path / "x")
        assert code == 1 and said[-1].startswith(SAID) and not rig.fake.requests
    assert rig.run("compare", tmp_path / "none")[1][-1].startswith(SAID)


def test_the_rest_between_two_presets_is_kept(rig):
    times, right, rest = [], rig.fake._read_stored, 0.01

    def timed(p):
        times.append(time.monotonic())
        return right(p)
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, timed)
    rig.timing = type(FAST)(**{**FAST.__dict__, "between": rest})
    assert rig.run("compare")[0] == 0
    assert min(b - a for a, b in zip(times, times[1:])) >= rest - 0.001


def test_the_guard(rig):
    transport = rig.fake.transport(FAST)
    script.only_reads(transport)
    transport.connect()
    rig.fake.requests.clear()
    for service, cmd, params in [(Service.EDITOR, Ed.LOAD_PRESET, {}), (Service.EDITOR, Ed.WRITE_SETTING, {}), (Service.LIBRARIAN, Lib.WRITE_PRESET, {}),
                                 (Service.LIBRARIAN, Lib.JOB_BEGIN, {}), (Service.LIBRARIAN, STORE, None),
                                 *((Service.LIBRARIAN, STORE, {1: op}) for op in range(2, 12))]:
        with pytest.raises(script.NotARead):
            transport.request(service, cmd, params)
    assert rig.fake.requests == []
    transport.close()


def test_usb_stays_shut_in_checks(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("HXU_NO_USB", "1")
    monkeypatch.setattr("sys.argv", ["compare_floor.py", "save", str(tmp_path / "x")])
    assert script.main() == 1 and capsys.readouterr().out.startswith(SAID)


def test_it_finds_its_own_modules(tmp_path):
    """In a program of its own, without the paths the tests have."""
    here = Path(script.__file__)
    code = (f"import sys; sys.path[:0] = [{str(here.parent)!r}, {str(here.parents[1])!r}]\nimport compare_floor\nfrom fakefloor import FAST, FakeFloor\n"
            f"from pathlib import Path\nsys.exit(compare_floor.run(FakeFloor(presets={{}}).transport(FAST), 'save', Path({str(tmp_path / 'x')!r}), print))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.splitlines()[-1].startswith("saved: 0 presets"), done.stdout + done.stderr
