"""What is wrong is told to the app as a line of its own, so it can be shown in the window."""

import json
import time
from types import SimpleNamespace

from hxhost.client import FloorClient
from hxhost.errors import LinkBusy
from hxhost.pages import Pages
from hxhost.session import Pace, Session
from hx_doubles import install, known
from made_up import floor
from test_pages import StandIn
from hxhost import main as host


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.005)
    return check()


def problems(lines):
    return [line['text'] for line in lines if line['type'] == 'problem']


def test_no_floor_is_told_and_taken_back():
    fake, lines = floor(), []
    fake._away_until = time.monotonic() + 0.2
    pages = Pages(StandIn(), lines.append)
    session = Session(FloorClient(fake.transport()), pages.changed, pages.say, Pace(retry=0.05))
    pages.attach(session)
    session.start()
    try:
        assert until(lambda: problems(lines)) and 'No Helix Floor' in problems(lines)[0]
        assert until(lambda: problems(lines)[-1] == '')
    finally:
        session.close()


def test_a_busy_floor_is_told_until_it_is_free():
    fake, lines, free = floor(), [], []
    real = fake.open_link

    def held():
        if not free:
            raise LinkBusy('held')
        return real()
    fake.open_link = held
    pages = Pages(StandIn(), lines.append)
    session = Session(FloorClient(fake.transport()), pages.changed, pages.say, Pace(retry=0.05))
    pages.attach(session)
    session.start()
    try:
        assert until(lambda: problems(lines)) and 'Another program' in problems(lines)[0]
        free.append(1)
        assert until(lambda: problems(lines)[-1] == '')
    finally:
        session.close()


def test_hx_edit_not_installed_is_told(tmp_path, monkeypatch):
    out = []
    monkeypatch.setattr(host, '_pipes', lambda: ([], Out(out)))
    assert host.main(['--hx-edit', str(tmp_path / 'none'), '--data', str(tmp_path)]) == 2
    said = [json.loads(text) for text in out]
    assert said[0]['type'] == 'hxfiles' and 'HX Edit is not installed' in said[0]['why'] and str(tmp_path) not in said[0]['why']


def test_usb_that_cannot_be_used_is_told(tmp_path, monkeypatch):
    out = []

    def no_usb(_fake):
        raise OSError('no backend')
    monkeypatch.setattr(host, '_pipes', lambda: ([], Out(out)))
    monkeypatch.setattr(host, '_transport', no_usb)
    monkeypatch.setattr(host, 'Files', lambda *_: SimpleNamespace(choices=SimpleNamespace(settings={})))
    known(monkeypatch)
    assert host.main(['--hx-edit', str(install(tmp_path / 'HX Edit')), '--data', str(tmp_path / 'data')]) == 2
    assert [json.loads(text) for text in out] == [{'type': 'problem', 'text': host.NO_USB}]


class Out:
    def __init__(self, lines):
        self.lines = lines

    def write(self, text):
        self.lines.append(text)

    def flush(self):
        pass
