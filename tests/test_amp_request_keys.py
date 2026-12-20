"""One amp, one number: the request keys of the version region (15 amp, 16 places, 17 place) never leave the editor
for a Floor whose 0x4f does not say versions 1. Today's firmware ignores request keys 16 and up (savedadodo, #76): a
DELETE with a place would delete file n there. Reply keys place / amp are 42 / 43 (36 and 37 are INFO's on Lite
builds). No device."""
from dataclasses import replace
import unittest

import floor_capture_store as fcs
import floor_store_contract as contract
from floor_capture_store import P, R, StoreClient, StoreEntry
from floor_store_live import LiveTransport

from test_floor_amps import AMPS, V010, convert
from test_floor_capture_store import FakeFloor
from test_floor_store_live import FakeScript

KEYS = (15, 16, 17)


class Recorder(FakeFloor):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.bodies = []

    def request(self, cmd, params):
        self.bodies.append(dict(params))
        return super().request(cmd, params)


class KeyTests(unittest.TestCase):
    def test_the_reply_keys_moved(self):
        self.assertEqual((R['place'], R['amp'], R['mask'], R['vmounted'], R['vfree'], R['bad']), (42, 43, 38, 39, 40, 41))
        self.assertEqual((P['amp'], P['places'], P['place']), KEYS)
        text = open(contract.__file__, encoding='utf-8').read()
        self.assertIn('v0.10.0 firmware ignored 16 and up', text)       # (the Floor now parses 0..23: PR_KEYS 24)

    def every_call(self, client):
        raw, meta = convert()('a' * 64, 'original')
        client.info()
        client.list()
        client.list_number(5)
        client.summary()
        client.upload_version(raw, meta, 5, 0x1234)
        client.delete_version(StoreEntry(idx=5, cid=b'\x01' * 16, place=2, amp=0x1234, kind=2, layers=16))
        client.delete_version(StoreEntry(idx=5, cid=None, place=1, state='damaged', kind=2, layers=0))
        client.upload(raw, meta)
        client.debug('LIST', {P['start']: 0, P['count']: 16, P['places']: 1})
        client.debug('DELETE', {P['idx']: 5, P['place']: 1})
        client.debug(0x13, {P['amp']: 7})

    def test_nothing_with_the_keys_leaves_store_client_without_versions_1(self):
        for store in (V010, replace(AMPS, versions=2), replace(AMPS, versions=None)):
            floor = Recorder()
            floor.put_file(5, b'\x05' * 16, 'original')
            self.every_call(StoreClient(floor, store, token=iter(range(1, 999)).__next__, time_cap=None))
            self.assertTrue(floor.bodies)                       # (the old operations still go)
            leaked = [body for body in floor.bodies if any(key in body for key in KEYS)]
            self.assertEqual(leaked, [], store)
            self.assertIn(5, floor.files)                       # (file n never deleted by a stray place)

    def test_with_versions_1_they_go(self):
        floor = Recorder(versions=True)
        self.every_call(StoreClient(floor, AMPS, token=iter(range(1, 999)).__next__, time_cap=None))
        self.assertTrue(any(P['places'] in body for body in floor.bodies))

    def test_nor_the_live_transport(self):
        script = FakeScript(FakeFloor())
        transport = LiveTransport(script)
        for key in KEYS:
            with self.assertRaises(fcs.TransportError):
                transport.request(0x13, {P['op']: fcs.OP['LIST'], key: 1})
        self.assertEqual(script.calls, 0)


if __name__ == '__main__':
    unittest.main()
