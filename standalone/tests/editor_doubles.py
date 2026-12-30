"""The editor's own code (src/) and its tests' stand-ins (tests/), for the tests that run them over our link.

Import this before any of the editor's modules: tests/conftest.py, loaded here, points LOCALAPPDATA at a temporary
folder and puts src/ and tests/ on the import path. A test module takes its guards by importing GUARDS' names.
"""
import importlib.util
import os
import sys
from pathlib import Path

from fakefloor import FakeFloor, Refusal, Silence
from hxhost.editor import PARTS, module, on_path
from hxhost.protocol import K, Service
from hxhost.toollink import IDENTIFY, READ, STORE, WRITE

ROOT = Path(__file__).resolve().parents[2]
OWN_DATA = "HXU_TEST_LOCALAPPDATA"
_spec = importlib.util.spec_from_file_location("editor_tests_conftest", ROOT / "tests" / "conftest.py")
guards = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = guards
_spec.loader.exec_module(guards)
if OWN_DATA in os.environ:                               # (a whole program in a folder of its own: live/rows_host.py)
    os.environ["LOCALAPPDATA"] = os.environ[OWN_DATA]
on_path()                                                # (that put src/ first)
for _own in PARTS.glob("*.py"):                          # (and so does each of its tests: ours are loaded before them)
    module(_own.stem)
no_real_links, no_user_settings, no_local_captures = (
    guards.no_real_links, guards.no_user_settings, guards.no_local_captures)
GUARDS = ("no_real_links", "no_user_settings", "no_local_captures")

import msgpack  # noqa: E402
import test_floor_capture_store as store_tests  # noqa: E402
import test_floor_metronome as metronome_tests  # noqa: E402
import test_floor_settings as settings_tests  # noqa: E402
from floor_capture_store import TransportError  # noqa: E402
from test_floor_unbound import made as made_table  # noqa: E402

ALL_SETTINGS = 85


def with_store(floor: FakeFloor, store=None):
    """Puts the capture store of tests/test_floor_capture_store.py on the Floor's librarian service."""
    store = store or store_tests.FakeFloor()

    def handler(params):
        try:
            return store.request(STORE, params)
        except TransportError as error:
            raise (Silence if error.code is None else Refusal)(error.code) from None
    floor.serve(Service.LIBRARIAN, STORE, handler)
    return store


def with_settings(floor: FakeFloor, number: int = 12):
    """Puts the settings of tests/test_floor_metronome.py on the editor service; number: the preset's metronome."""
    settings = metronome_tests.Floor(number)

    def one(command):
        def handler(params):
            answer = settings("floor_setting_request", command, params[K.SETTING], params.get(K.VALUE))
            if answer["rc"]:
                raise Refusal(answer["rc"])
            return None if answer.get("nil") else msgpack.unpackb(bytes.fromhex(answer["result"]), strict_map_key=False)
        return handler
    floor.serve(Service.EDITOR, READ, one(READ))
    floor.serve(Service.EDITOR, WRITE, one(WRITE))
    floor.serve(Service.EDITOR, ALL_SETTINGS, lambda _: settings_tests.inner_bytes(settings.values))
    return settings


def with_identity(floor: FakeFloor, ver: str = "test", more: tuple = ()) -> None:
    """An HX Unbound build with the store and the metronome's settings, and `more` settings of its own (test_floor_unbound.made)."""
    s = store_tests.STORE
    names = (0xE8, 62, 13, 1, 0x80, 0, 1, 0, "Model Names", ("Default", "Real"))
    table = made_table(metronome_tests.SETTINGS + [names, metronome_tests.PER, *more])
    floor.serve(Service.EDITOR, IDENTIFY, lambda _: {
        "fmt": 1, "ver": ver, "blocks": [[380, 2800]], "feat": [], "set": table,
        "store": {"fmt": s.fmt, "n": s.n, "lo": s.lo, "hi": s.hi, "layout": s.layout, "vmap": s.vmap,
                  "put_max": s.put_max}})
