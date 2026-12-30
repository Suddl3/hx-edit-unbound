"""When the live look runs and when it does not; the tool itself is a stand-in."""
import threading
import time
from types import SimpleNamespace

import floor_live_doubles as doubles
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.choices import Choices
from hxhost.livelook import LiveLooks


@pytest.fixture
def made(tmp_path, monkeypatch):
    import floor_live
    asked = []

    class Look:
        def __init__(self, library, memory_of, settings, trace):
            self.settings, self.busy, self.ended = settings, threading.Event(), False
            self.busy.set()
            self.failures, self.hold_until, self.gave_up, self.runs, self.waits = 0, None, False, True, True

        def running(self):
            return self.runs

        def change(self):
            self.busy.wait(2)
            asked.append(dict(self.settings))

        def pending(self):
            return self.waits

        def view(self):
            return {'phase': 'off'}

        def release(self):
            self.ended = True
    monkeypatch.setattr(floor_live, 'LiveLook', Look)
    choices, pipe = Choices(tmp_path), doubles.Pipe()
    live = LiveLooks(pipe, choices, SimpleNamespace(folder=tmp_path), dict)
    yield SimpleNamespace(live=live, choices=choices, pipe=pipe, asked=asked)
    live.close()
    assert live._look.ended and not pipe.up


def test_nothing_runs_unless_it_is_turned_on(made):
    made.live.changed()
    time.sleep(0.1)
    assert made.asked == [] and made.pipe.starts == 0


def test_what_waits_goes_only_when_it_is_turned_on_and_something_waits(made):
    made.live.waiting()
    time.sleep(0.1)
    assert made.asked == [] and made.pipe.starts == 0
    made.choices.save({'linkBridge': True})
    made.live._look.waits = False
    made.live.waiting()
    time.sleep(0.1)
    assert made.asked == [] and made.pipe.starts == 0
    made.live._look.waits = True
    made.live.waiting()
    doubles.until(lambda: made.asked)
    time.sleep(0.05)
    assert len(made.asked) == 1


def test_quick_changes_become_one_with_the_newest_look(made):
    made.choices.save({'linkBridge': True})
    made.live._look.busy.clear()
    made.live.changed()
    doubles.until(lambda: made.pipe.starts == 1)
    for n in range(5):
        made.choices.save({'n': n})
        made.live.changed()
    made.live._look.busy.set()
    doubles.until(lambda: made.asked and made.asked[-1].get('n') == 4)
    assert len(made.asked) <= 2 and made.pipe.starts == 1


def test_a_draft_left_on_the_screen_is_not_taken_for_the_saved_look(made):
    import floor_send
    floor_send.note_draft(made.live._library.folder, 'a-b')
    made.live._look.start, made.live._look.on_floor = lambda: True, None
    made.choices.save({'linkBridge': True})
    made.live.changed()
    doubles.until(lambda: made.asked)
    assert made.live._look.on_floor == 'not saved'


def test_at_the_end_the_saved_look_takes_the_place_of_a_draft(made):
    import floor_send
    made.choices.save({'linkBridge': True})
    floor_send.note_draft(made.live._library.folder, 'a-b')
    made.live._look.start, made.live._look.on_floor = lambda: True, None
    assert made.live.unfinished()
    made.live.close()
    assert len(made.asked) == 1 and made.live._look.on_floor == 'not saved' and made.live._look.ended


def test_a_change_just_before_the_end_still_goes(made):
    made.choices.save({'linkBridge': True, 'n': 1})
    made.live._look.busy.clear()
    made.live.changed()
    doubles.until(lambda: made.pipe.starts == 1)
    made.choices.save({'n': 2})
    made.live.changed()
    threading.Timer(0.1, made.live._look.busy.set).start()
    made.live.close()
    assert len(made.asked) == 2 and made.asked[-1]['n'] == 2


def test_without_a_floor_or_the_live_look_the_end_does_nothing(made):
    made.live._look.runs = False
    made.live.changed()
    doubles.until(lambda: not made.live._asked)
    assert not made.live.unfinished()
    made.choices.save({'linkBridge': True})
    made.live.close(there=False)
    assert made.asked == []


def test_a_pipe_of_hx_edit_is_left_alone(made):
    made.choices.save({'linkBridge': True})
    made.pipe.taken = True
    made.live.changed()
    doubles.until(lambda: made.pipe.starts == 1)
    made.pipe.taken = False
    made.live.changed()
    doubles.until(lambda: made.asked)


def test_without_a_send_of_ours_no_tool_is_started(tmp_path, monkeypatch):
    """The real LiveLook, everything else ready: the Floor's looks are not known here."""
    import floor_live
    import floor_send
    monkeypatch.setattr(floor_send, 'bridge_ready', lambda settings: True)
    monkeypatch.setattr(floor_live, 'tools_live', lambda settings: True)
    monkeypatch.setattr(floor_send, 'readiness', lambda settings: (True, []))
    choices, pipe, started = Choices(tmp_path), doubles.Pipe(), []
    choices.save({'linkBridge': True})
    live = LiveLooks(pipe, choices, SimpleNamespace(folder=tmp_path), dict, popen=lambda *a, **k: started.append(a))
    live.changed()
    doubles.until(lambda: pipe.starts == 1)
    live.close()
    assert started == [] and live.view()['phase'] == 'off'


def test_a_tool_ended_on_purpose_is_not_a_failure(made):
    """floor_live can count the end as a crash, and after three starts none again."""
    made.choices.save({'linkBridge': True})
    made.live.changed()
    doubles.until(lambda: len(made.asked) == 1)
    look = made.live._look
    with made.live._turn:
        made.live.let_go()
        look.failures, look.hold_until, look.gave_up = 3, float('inf'), True
    made.live.changed()
    doubles.until(lambda: len(made.asked) == 2)
    assert (look.failures, look.hold_until, look.gave_up) == (0, None, False)


def test_a_change_that_found_no_tool_running_is_tried_again(made, monkeypatch):
    import floor_live
    from hxhost import livelook
    monkeypatch.setattr(livelook, 'AGAIN', 0.02)
    monkeypatch.setattr(floor_live, 'wanted', lambda library, settings: True)
    made.choices.save({'linkBridge': True})
    made.live._allowed, look = lambda end: True, made.live._look
    look.runs = False
    made.live.changed()
    doubles.until(lambda: len(made.asked) >= 3)
    look.runs = True
    time.sleep(0.1)
    now = len(made.asked)
    time.sleep(0.1)
    assert len(made.asked) == now
