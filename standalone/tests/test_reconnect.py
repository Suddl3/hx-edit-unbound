"""The Floor goes away and comes back: nothing is sent twice, and what is shown is what the Floor holds."""

import time

import pytest
from fakefloor.floor import StoredPreset
from hxhost.protocol import Ed
from made_up import floor
from test_session import Rig


@pytest.fixture
def rig():
    rig = Rig(floor())
    yield rig
    link = rig.fake.link
    rig.session.close()
    assert link.errors == []


def writes(rig):
    return [r for r in rig.fake.requests if r[1] in (Ed.SET_VALUE, Ed.SET_BYPASS, Ed.WRITE_BUFFER, Ed.LOAD_PRESET)]


def cut(rig, away=0.05, stale=0.0):
    rig.fake.lose_link(away=60, stale=stale)
    rig.until(lambda v: not v.connected)
    rig.fake._away_until = time.monotonic() + away


def back(rig):
    rig.until(lambda v: v.connected)
    rig.rest()


def test_a_drag_the_link_cuts_is_not_sent_again(rig):
    rig.do('set_value', 1, 1, 0.6, 'begin')
    rig.rest()
    cut(rig)
    rig.fake.requests.clear()
    back(rig)
    rig.do('set_value', 1, 1, 0.7, 'move')
    rig.do('set_value', 1, 1, 0.8, 'end')
    rig.rest()
    assert writes(rig) == [] and rig.value(1, 1) == pytest.approx(0.6)
    rig.do('set_value', 1, 1, 0.3, 'begin')
    rig.do('set_value', 1, 1, 0.4, 'end')
    rig.rest()
    assert rig.value(1, 1) == pytest.approx(0.4)


def test_a_request_under_way_is_not_sent_again(rig):
    rig.fake.answer_late(Ed.SET_VALUE, 1.0)
    rig.do('set_value', 1, 1, 0.75)
    rig.do('set_value', 1, 1, 0.9)
    rig.until(lambda _: writes(rig))
    cut(rig)
    back(rig)
    assert len(writes(rig)) == 1 and rig.value(1, 1) == 0.75


def test_a_restarted_floor_shows_the_stored_preset(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    cut(rig)
    rig.fake._take_stored(0, 0)
    back(rig)
    assert rig.value(1, 1) == 0.5 and not rig.view.changed and not rig.view.undo.can_undo


def test_the_names_are_read_again(rig):
    cut(rig, away=0.2)
    assert rig.view.names is None
    rig.fake.presets[0, 1] = StoredPreset('Renamed', rig.fake.presets[0, 1].blob)
    back(rig)
    assert rig.view.names[:2] == ('First', 'Renamed')


def test_a_floor_that_is_slow_to_listen(rig):
    cut(rig, away=0.05, stale=0.3)
    back(rig)
    assert rig.view.problem == ''


def test_gone_again_and_again(rig):
    for _ in range(3):
        cut(rig)
        back(rig)
    assert writes(rig) == [] and rig.view.place.number == 0


def test_an_odd_answer_while_connecting_does_not_stop_it(rig):
    real, odd = rig.client.setlists, []

    def once():
        if not odd:
            odd.append(1)
            raise TypeError('half started')
        return real()
    rig.client.setlists = once
    cut(rig)
    back(rig)
    assert odd and len(rig.said) == 0
