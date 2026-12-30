"""An area adds requests, messages and state to the pages without a change in pages.py."""

import pytest
from hxhost.area import Area
from hxhost.client import FloorClient
from hxhost.pages import Pages
from hxhost.session import Session
from made_up import floor
from test_pages import StandIn


class Saves(Area):
    def __init__(self):
        super().__init__()
        self.done = []
        self.asks = {'save': lambda value: self.done.append(('save', value, self.rules.state['preset']))}
        self.own = {'tool': lambda page, value: self.post({'type': 'session', 'kind': 'status', 'data': value}, page)}

    def first(self, page):
        return [{'type': 'library', 'library': {}}] if page == 'workbench' else []

    def state(self, view):
        return {'irs': [1]}


def test_an_area_takes_requests_and_adds_messages_and_state():
    lines, area = [], Saves()
    pages = Pages(StandIn(), lines.append, [area])
    session = Session(FloorClient(floor().transport()), pages.changed, pages.say)
    pages.attach(session)
    session.start()
    try:
        assert _until(lambda: session.view.connected)
        pages.handle({'type': 'ready', 'page': 'workbench'})
        types = [line['message']['type'] for line in lines if line['type'] == 'post']
        assert types.index('library') > types.index('catalog')
        assert _until(lambda: any(line['message'].get('state', {}).get('irs') == [1] for line in lines if line['type'] == 'post'))
        pages.handle({'type': 'action', 'page': 'workbench', 'name': 'tool', 'value': 5})
        assert lines[-1]['message'] == {'type': 'session', 'kind': 'status', 'data': 5}
        pages.handle({'type': 'action', 'page': 'workbench', 'name': 'save', 'value': None})
        assert _until(lambda: area.done) and area.done[0][2]['number'] == session.view.place.number
        assert not any(line['message']['type'] == 'notice' for line in lines if line['type'] == 'post')
    finally:
        session.close()


def test_two_areas_for_one_request_are_refused():
    with pytest.raises(ValueError):
        Pages(StandIn(), print, [Saves(), Saves()])


def _until(check, seconds=5):
    import time
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.005)
    return check()
