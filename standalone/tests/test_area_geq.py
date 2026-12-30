"""The Global EQ: every setting is written within its range, read back and shown; a change at the unit is followed."""
import pytest
from fakefloor.floor import Refusal
from hxhost import geq
from hxhost.area_geq import NOT_TAKEN, GeqArea
from hxhost.client import FloorClient
from made_models import blobs
from made_up import floor
from hxhost.protocol import Ed, Service
from test_area_command import WRITES, Desk

DEFAULTS = [110, 0.707, 0, 2000, 0.707, 0, 8000, 0.707, 0, 19.9, 20100, 0]


class EqDesk(Desk):
    areas = staticmethod(lambda: [GeqArea()])

    def set(self, setting, value):
        self.ask('geq', {'what': 'set', 'id': setting, 'value': value})

    def shown(self, setting):
        return self.posts('geq')[-1]['geq']['values'][setting]

    def written(self):
        return [(params[0x76], params[0x77]) for _, params in self.sent(*WRITES)]


@pytest.fixture
def desk():
    made = EqDesk()
    made.ask('geq', {'what': 'read'})
    made.fake.requests.clear()
    yield made
    made.session.close()


def test_the_whole_eq_is_read_with_its_ranges_and_nothing_is_written(desk):
    message = desk.posts('geq')[-1]['geq']
    assert sorted(message['values']) == list(range(190, 204))
    assert message['ranges'][199] == [19.9, 1000.0] and message['ranges'][202] == [1, 3] and 203 not in message['ranges']
    desk.ask('geq', {'what': 'read'})
    assert not desk.written()


@pytest.mark.parametrize('setting', range(190, 202))
def test_each_setting_takes_the_ends_of_its_range(desk, setting):
    lo, hi = geq.SETTINGS[setting].lo, geq.SETTINGS[setting].hi
    for value in (lo, hi):
        desk.set(setting, value)
        assert desk.written()[-1] == (setting, pytest.approx(value)) and desk.shown(setting) == pytest.approx(value)
    assert desk.session.view.undo.can_undo is False and not desk.said()


def test_apply_eq_and_on_are_a_whole_number_and_a_switch(desk):
    desk.set(202, 1)
    desk.set(203, True)
    assert desk.written() == [(202, 1), (203, True)]
    assert (desk.shown(202), desk.shown(203)) == (1, True)


@pytest.mark.parametrize('setting, value', [
    (190, 19.9), (190, 500.1), (191, 0.09), (192, 12.1), (192, -12.1), (193, 124), (196, 18001), (199, 19.8), (199, 1001),
    (200, 999), (200, 20101), (201, -60.1), (201, 12.1), (202, 0), (202, 4), (202, 2.0), (202, True), (203, 1),
    (192, float('nan')), (192, float('inf')), (192, '1'), (192, True), (204, 0), (189, 0), ('192', 0), (None, 0),
])
def test_what_is_outside_its_range_is_never_written(desk, setting, value):
    desk.set(setting, value)
    assert not desk.written() and desk.said()


@pytest.mark.parametrize('value', [{'what': 'midGain', 'value': 1}, {'what': 'set'}, None])
def test_nothing_else_is_asked_for(desk, value):
    desk.ask('geq', value)
    assert not desk.written() and desk.said()


def test_reset_writes_the_defaults_and_leaves_apply_and_on(desk):
    desk.set(202, 2)
    desk.set(203, True)
    desk.set(192, 6)
    desk.fake.requests.clear()
    desk.ask('geq', {'what': 'reset'})
    assert [number for number, _ in desk.written()] == list(range(190, 202))
    assert [value for _, value in desk.written()] == pytest.approx(DEFAULTS)
    assert (desk.shown(192), desk.shown(202), desk.shown(203)) == (0.0, 2, True)


def test_a_refusal_ends_a_reset_and_the_page_shows_what_the_floor_has(desk):
    def refuse(params):
        if params[0x76] == 192:
            raise Refusal(1)
        desk.fake.settings[params[0x76]] = params[0x77]
    desk.set(190, 300)
    desk.set(193, 400)
    desk.fake.requests.clear()
    desk.fake.serve(Service.EDITOR, Ed.WRITE_SETTING, refuse)
    desk.ask('geq', {'what': 'reset'})
    assert [number for number, _ in desk.written()] == [190, 191, 192] and desk.said()
    assert (desk.shown(190), desk.shown(193)) == (110.0, 400.0)


def test_a_value_the_floor_does_not_keep_is_said(desk):
    desk.fake.serve(Service.EDITOR, Ed.WRITE_SETTING, lambda params: None)
    desk.set(192, 3)
    assert desk.said() == [NOT_TAKEN] and desk.shown(192) == 0.0


def test_the_floors_32_bit_floats_are_the_same_values():
    assert geq.same(19.9, 19.899999618530273) and geq.same(0.707, 0.7070000171661377) and geq.same(20100.0, 20100.0)
    assert not geq.same(0.707, 0.708) and not geq.same(1, 2)


def test_a_change_at_the_unit_is_shown_and_others_read_nothing(desk):
    desk.fake.foot_setting(194, 4.0)
    desk.until(lambda: desk.shown(194) == 4.0)
    desk.rest()
    desk.fake.requests.clear()
    desk.fake.foot_setting(14, 2)
    desk.rest()
    assert not desk.sent(Ed.GLOBAL_EQ)


def test_a_page_that_is_ready_again_gets_the_eq(desk):
    before = len(desk.posts('geq'))
    desk.pages.handle({'type': 'ready', 'page': 'command'})
    desk.rest()
    assert len(desk.posts('geq')) == before + 1


def test_the_fake_floor_of_a_folder_follows_a_write_too():
    fake = floor(blobs())
    client = FloorClient(fake.transport())
    client.connect()
    try:
        client.write_setting(195, 4.5)
        assert client.global_eq().values[5] == 4.5
    finally:
        client.close()
