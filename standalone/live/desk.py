"""What the live scripts of the menu share: the host's own parts over one transport, asked as the app asks them."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.pages import Pages                              # noqa: E402
from hxhost.session import Session                          # noqa: E402


PAUSE = 0.15                                                # seconds after each request, for what the Floor tells of it


class Failed(Exception):
    pass


def ok(what, true, stop=False):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    if stop and not true:
        raise Failed(what)
    return true


class Desk:
    def __init__(self, transport, shown, areas, ask_firmware=lambda: None):
        self.lines, self.client, self.shown = [], FloorClient(transport), shown
        self.pages = Pages(shown, self.lines.append, areas)
        self.session = Session(self.client, self.pages.changed, self.pages.say, ask_firmware=ask_firmware)
        self.pages.attach(self.session)

    def start(self):
        self.session.start()
        end = time.monotonic() + 15
        while not self.session.view.connected and time.monotonic() < end:
            time.sleep(0.05)
        ok("connected", self.session.view.connected, stop=True)
        ok("nothing unsaved on the Floor", not self.client.current().edited, stop=True)
        self.pages.handle({"type": "ready", "page": "workbench"})
        self.rest()

    def rest(self):
        """Until what was asked, and the readings after it, are done."""
        for _ in range(3):
            done = threading.Event()
            self.session.ask(done.set)
            done.wait(20)
            time.sleep(PAUSE)

    def ask(self, name, value=None):
        self.pages.handle({"type": "action", "page": "workbench", "name": name, "value": value})
        self.rest()

    def posts(self, kind):
        return [line["message"] for line in self.lines if line["type"] == "post" and line["message"]["type"] == kind]

    def load(self, place):
        self.session.ask(lambda: self.session.load(place.setlist, place.number))
        time.sleep(10 * PAUSE)
        self.rest()
