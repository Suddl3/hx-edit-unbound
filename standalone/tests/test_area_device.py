"""Which Floor is connected, for the window's title: told to the app when it changes."""
import types

import pytest
from hxhost.area_device import HX_UNBOUND, LINE_6, DeviceArea
from hxhost.view import SessionView


class Told:
    def __init__(self):
        self.facts = types.SimpleNamespace(firmware=None, unsaid='', learned=[])
        self.area, self.lines = DeviceArea(self.facts), []
        self.area.send = self.lines.append

    def learn(self, firmware=None, unsaid=''):
        self.facts.firmware, self.facts.unsaid = firmware, unsaid
        for hook in self.facts.learned:
            hook()

    def see(self, connected):
        self.area.seen(SessionView(connected=connected))
        return self.lines[-1]


def line(connected, firmware=''):
    return {'type': 'device', 'name': 'Helix Floor', 'connected': connected, 'firmware': firmware}


@pytest.mark.parametrize('firmware, unsaid, said', [(object(), '', HX_UNBOUND), (None, '', LINE_6), (None, 'silent', ''), (None, 'strange', '')])
def test_the_firmware_is_said_as_far_as_it_is_known(firmware, unsaid, said):
    told = Told()
    assert told.see(False) == line(False) and told.area.firmware() is None
    told.learn(firmware, unsaid)
    assert told.see(True) == line(True, said) and told.area.firmware() == said


def test_it_is_told_once_and_again_when_it_changes():
    told = Told()
    told.learn(object())
    for connected in (True, True, False, False):
        told.see(connected)
    assert told.lines == [line(True, HX_UNBOUND), line(False)]


def test_what_the_floor_before_said_is_not_said_of_the_next():
    told = Told()
    told.learn(object())
    told.see(True)
    told.see(False)
    assert told.see(True) == line(True)                 # (this one was not asked, or the question failed)
    told.see(False)
    told.learn()
    assert told.see(True) == line(True, LINE_6)
