"""A pipe for the tools that is none."""
import time


class Pipe:
    def __init__(self):
        self.up, self.starts, self.taken = False, 0, False

    def start(self):
        self.starts += 1
        if self.taken:
            raise OSError('the pipe is there already')
        self.up = True

    def stop(self):
        self.up = False


def until(true, seconds=3):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, 'waited in vain'
        time.sleep(0.005)
