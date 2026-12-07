"""Mac phase 1, slice 6-1: the Floor's USB presence on macOS (device_watch_macos.py), as device_connection_watch.py
reads it on Windows: the Line 6 Helix Floor (vendor 0x0e41, product 0x4248, as `ioreg -p IOUSB` shows it), counted in
IOKit's registry. Never opens the device. The watch polls the count and reports arrivals and removals the way the
Windows notifications do (action 0 arrival, 1 removal), so ConnectionWatch runs unchanged."""

from pathlib import Path
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from device_connection_watch import ConnectionWatch  # noqa: E402
import device_watch_macos as watch  # noqa: E402


class Counter:
    def __init__(self, *values):
        self.values, self.lock = list(values), threading.Lock()

    def __call__(self):
        with self.lock:
            value = self.values[0]
            if len(self.values) > 1:
                self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


def wait_for(condition, seconds=2.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


class TheWatch(unittest.TestCase):
    def test_the_floor_is_the_line6_helix_floor(self):
        self.assertEqual((watch.VENDOR, watch.PRODUCT), (0x0e41, 0x4248))
        self.assertEqual(watch.DEVICE_CLASS, 'IOUSBHostDevice')

    def test_presence_is_exactly_one_floor(self):
        self.assertFalse(watch.floor_presence(Counter(0)))
        self.assertTrue(watch.floor_presence(Counter(1)))
        self.assertFalse(watch.floor_presence(Counter(2)))   # (as Windows: two Floors are not one Floor)

    def test_arrivals_and_removals_are_reported_as_windows_does(self):
        seen = []
        api = watch.MacNotifications(count=Counter(0, 0, 1, 1, 0, 0, 1), interval=0.01)
        token = api.register(seen.append)
        try:
            self.assertTrue(wait_for(lambda: seen == [0, 1, 0]), seen)
        finally:
            self.assertEqual(api.unregister(token), 0)
        self.assertFalse(token[0].is_alive())

    def test_the_count_at_registration_is_not_a_change(self):
        seen = []
        api = watch.MacNotifications(count=Counter(1), interval=0.01)
        token = api.register(seen.append)
        time.sleep(0.1)
        api.unregister(token)
        self.assertEqual(seen, [])

    def test_registration_fails_when_iokit_cannot_be_read(self):
        api = watch.MacNotifications(count=Counter(OSError('no IOKit')), interval=0.01)
        with self.assertRaises(OSError):
            api.register(lambda _: None)

    def test_a_read_failing_later_is_a_removal_then_stays_quiet(self):
        seen = []
        api = watch.MacNotifications(count=Counter(1, OSError('gone')), interval=0.01)
        token = api.register(seen.append)
        try:
            self.assertTrue(wait_for(lambda: seen == [1]), seen)
            time.sleep(0.05)
            self.assertEqual(seen, [1])
        finally:
            api.unregister(token)

    def test_connection_watch_runs_on_it_unchanged(self):
        delivered = []
        api = watch.MacNotifications(count=Counter(0, 0, 1), interval=0.01)
        connection = ConnectionWatch(delivered.append, api=api, presence=lambda: True)
        self.assertTrue(connection.start())
        try:
            self.assertTrue(wait_for(lambda: len(delivered) >= 2), delivered)
        finally:
            connection.close()
        self.assertEqual(delivered[0], {'generation': 0, 'ready': True, 'present': True})
        self.assertEqual(delivered[1]['generation'], 1)


@unittest.skipUnless(sys.platform == 'darwin', 'IOKit')
class TheRegistry(unittest.TestCase):
    def test_iokit_answers_a_count(self):
        count = watch.iokit_count()
        self.assertIsInstance(count, int)
        self.assertGreaterEqual(count, 0)
        self.assertIsInstance(watch.floor_presence(), bool)


if __name__ == '__main__':
    unittest.main()
