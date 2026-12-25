"""DEVELOPER ONLY, never shipped: puts the simulated Floor store of the tests (test_floor_capture_store.FakeFloor, with the
proposed version region: "one amp, one number", docs/AMP-SEND.md) behind the real engine of a test copy, so the amp list,
the send dialog, the stopped-partway view and the block panel can be tried without a Floor that has the new firmware.

Neither build script lists this file (test_dev_sim_store checks it, and test_package_files says why it is left out), so a
packaged HX Edit Unbound cannot import it and has no way to turn it on. In a test copy it is on only when all three hold:
  - the environment has HX_UNBOUND_DEV_SIM_STORE set to the exact words PHRASE;
  - the copy's src folder has a file DEV-SIM-STORE.txt whose text is the same words;
  - the tests folder with FakeFloor is found: HX_UNBOUND_DEV_SIM_TESTS, else the repository's tests beside src.
Anything else (a typo, the file missing, a packaged build) leaves the launcher as it is. When it is on, the launcher says
so in trace.log and on the console, and the Floor's firmware answer is replaced by one with the version region: the real
Floor is not asked for its store and nothing is written to it. The simulated store is kept between launches in
dev-sim-store.pickle beside DEV-SIM-STORE.txt (delete it to start empty)."""
import os
from pathlib import Path
import pickle
import sys
import threading

ENV = 'HX_UNBOUND_DEV_SIM_STORE'
TESTS_ENV = 'HX_UNBOUND_DEV_SIM_TESTS'
PHRASE = 'simulated store, not a Floor'
MARKER = 'DEV-SIM-STORE.txt'
STATE = 'dev-sim-store.pickle'


def asked(root, environ=None):
    """Whether this copy asks for the simulated store (the environment's words and the marker file's, both exact)."""
    environ = os.environ if environ is None else environ
    if environ.get(ENV) != PHRASE:
        return False
    try:
        return Path(root, MARKER).read_text(encoding='utf-8').strip() == PHRASE
    except OSError:
        return False


def tests_folder(root, environ=None):
    environ = os.environ if environ is None else environ
    for folder in (environ.get(TESTS_ENV), Path(root).parent / 'tests'):
        if folder and Path(folder, 'test_floor_capture_store.py').is_file():
            return Path(folder)
    return None


class SimStore:
    """The simulated store: a transport for StoreClient (request(cmd, body), as FakeFloor is in the tests) kept in a
    pickle between launches, and the firmware answer of a Floor that has the version region."""

    def __init__(self, root, floor_class, default_store=None):
        self.path, self.default_store = Path(root, STATE), default_store
        self.lock = threading.Lock()
        self.floor = None
        try:
            with open(self.path, 'rb') as file:
                self.floor = pickle.load(file)
        except (OSError, pickle.PickleError, EOFError, AttributeError, ImportError):
            self.floor = None
        if not isinstance(self.floor, floor_class):
            self.floor = floor_class(versions=True)
        self.floor.versions = True

    def request(self, cmd, body):
        with self.lock:
            try:
                return self.floor.request(cmd, body)
            finally:
                self.save()

    def close(self):
        pass

    def cancel(self):
        pass

    def transport(self, *_, **__):
        return self

    def save(self):
        try:
            with open(self.path, 'wb') as file:
                pickle.dump(self.floor, file)
        except OSError:
            pass

    def firmware(self, seen=None):
        """The Floor's answer as a Floor with the version region gives it: the Lite, Pedal and Full kinds, every block
        (the real Floor's layout and value map when it answered, else the simulated store's)."""
        import dataclasses
        import floor_firmware
        from floor_store_contract import KIND_LITE, KIND_PEDAL, KIND_FULL
        base = seen if isinstance(seen, floor_firmware.FloorFirmware) else floor_firmware.FloorFirmware(source='dev-sim')
        known = getattr(base, 'store', None) or self.default_store
        store = floor_firmware.FloorStore(fmt=known.fmt, n=128, lo=1, hi=128, layout=known.layout, vmap=known.vmap,
                                          put_max=known.put_max, kinds=(KIND_FULL, KIND_LITE, KIND_PEDAL), versions=1)
        return dataclasses.replace(base, store=store, full=True, engine=True, pedal=True, lite16=True, lite14=True,
                                   source='dev-sim')


def open_if_asked(root, environ=None, trace=None):
    """The simulated store when this copy asks for it (asked) and the tests' FakeFloor is found, else None. Never
    raises."""
    try:
        if not asked(root, environ):
            return None
        folder = tests_folder(root, environ)
        if folder is None:
            if trace:
                trace({'type': 'devSimStore', 'event': 'no-tests-folder'})
            return None
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
        from test_floor_capture_store import STORE, FakeFloor
        store = SimStore(root, FakeFloor, STORE)
        if trace:
            trace({'type': 'devSimStore', 'event': 'on', 'state': str(store.path)})
        print('DEVELOPER: the Floor store is SIMULATED (dev_sim_store); nothing is sent to a Floor.')
        return store
    except Exception as error:
        if trace:
            trace({'type': 'devSimStore', 'event': 'failed', 'error': f'{type(error).__name__}: {error}'[:200]})
        return None
