"""A picture asked for by several threads: the last one sent is the newest."""
import threading

import pytest
from hxhost.newest import Newest


def test_one_that_is_late_with_an_older_picture_sends_the_new_one_after_it():
    now, sent, made, go = [0], [], threading.Event(), threading.Event()

    def draw():
        picture = now[0]
        if not made.is_set():
            made.set()
            go.wait(5)                                  # (it has made its picture and is held up before it sends it)
        sent.append(picture)
    show = Newest(draw)
    late = threading.Thread(target=show)
    late.start()
    assert made.wait(5)
    now[0] = 1
    show()                                              # (does not wait for the other)
    go.set()
    late.join(5)
    assert sent == [0, 1]
    show()
    assert sent == [0, 1, 1]


def test_a_drawing_that_fails_or_asks_again_does_not_stop_the_next():
    sent = []

    def draw():
        sent.append(len(sent))
        if len(sent) == 1:
            raise ValueError
        if len(sent) == 2:
            show()
    show = Newest(draw)
    with pytest.raises(ValueError):
        show()
    show()
    assert sent == [0, 1, 2]
