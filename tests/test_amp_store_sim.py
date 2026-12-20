"""One amp, one number: the wire of the version region (floor_store_contract, as the Floor builds it: hx-unbound-floor
db94457) and the simulated Floor store that has it (test_floor_capture_store.FakeFloor with versions=True). No device.
Ids and bytes are made up."""
import unittest
import zlib

import floor_capture_store as fcs
import floor_firmware
import floor_store_contract as contract
from floor_capture_store import P, R, TransportError

from test_floor_capture_store import STORE, FakeFloor


def table(**over):
    base = dict(fmt=2, n=128, lo=1, hi=128, layout=STORE.layout, vmap=STORE.vmap, put_max=960, kinds=[1, 2, 3])
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def begin(floor, n, variant='original', amp=0x11223344, cid=b'\x01' * 16, data=b'abc', flag=None, token=7):
    kind, layers = contract.VARIANTS[variant]
    params = {P['op']: fcs.OP['BEGIN'], P['token']: token, P['kind']: contract.kind_word(kind, layers),
              P['total']: len(data), P['crc']: zlib.crc32(data), P['name']: b'Amp', P['cid']: cid, P['idx']: n}
    if amp is not None:
        params[P['amp']] = amp
    if flag:
        params[P['flag']] = flag
    return floor.request(0x13, params)


def store(floor, n, variant='original', amp=0x11223344, cid=b'\x01' * 16, data=b'abc', flag=None):
    begin(floor, n, variant, amp, cid, data, flag)
    floor.request(0x13, {P['op']: fcs.OP['PUT'], P['token']: 7, P['offset']: 0, P['data']: data})
    floor.armed = 1
    commit = {P['op']: fcs.OP['COMMIT'], P['token']: 7}
    if flag:
        commit[P['flag']] = flag
    return floor.request(0x13, commit)


def listing(floor, params=None):
    return floor.request(0x13, {P['op']: fcs.OP['LIST'], P['start']: 0, P['count']: 16, **(params or {})})[R['entries']]


class ContractTests(unittest.TestCase):
    def test_the_new_keys_do_not_reuse_a_number_of_their_table(self):
        for name in ('amp', 'places', 'place'):
            self.assertEqual(list(contract.P.values()).count(contract.P[name]), 1, name)
        for name in ('place', 'amp', 'mask', 'vmounted', 'vfree'):
            self.assertEqual(list(contract.R.values()).count(contract.R[name]), 1, name)
        self.assertEqual(list(contract.OP.values()).count(contract.OP['SUMMARY']), 1)
        self.assertNotIn(contract.OP['SUMMARY'], contract.DEBUG_OPS)
        self.assertNotIn(contract.AMP_OTHER, (-3, -32, -46, -60, -61, -62, -63, -64, -65, -66, -67, -68, -19, -25, -28))

    def test_each_version_has_its_own_place_and_the_send_order_starts_with_a2_lite(self):
        self.assertEqual(sorted(contract.VERSION_PLACES.values()), [1, 2, 3, 4, 5])
        self.assertEqual(set(contract.VERSION_PLACES), set(contract.VARIANTS))
        self.assertEqual(contract.VERSION_ORDER[0], 'original')
        self.assertEqual(contract.VERSION_ORDER[-1], 'full')
        self.assertEqual(contract.VERSION_SLOTS, 128 * 5)
        # (savedadodo, #76 part 3: file 0 is the region's descriptor, first as in the store; 640 usable after it)
        start, end = contract.VERSION_REGION
        self.assertEqual(contract.VERSION_FILES, contract.VERSION_SLOTS + 1)
        self.assertEqual((end - start) // contract.VERSION_SLOT_SECTORS, contract.VERSION_FILES)
        self.assertEqual((end - start) % contract.VERSION_SLOT_SECTORS, 0)
        self.assertEqual(end - start, 164096)
        self.assertLess(end, 0x400000)                  # (below the picture store)

    def test_the_section_is_settled_and_names_the_floor_it_was_matched_to(self):
        text = open(contract.__file__, encoding='utf-8').read()
        section = text[text.index('One amp, one number'):]
        self.assertNotIn('PROPOSED', section)
        self.assertNotIn('[proposed]', section)
        self.assertIn('db94457', section)
        self.assertEqual((contract.VREGION_NONE, contract.VREGION_MOUNTED, contract.VREGION_BLANK), (0, 1, 2))
        self.assertEqual(contract.LIST_START_MAX, 128)


class IdentifyTests(unittest.TestCase):
    def test_a_v0_10_0_store_table_has_no_version_region(self):
        store = floor_firmware._store_from(table())
        self.assertEqual(store.versions, 0)
        self.assertFalse(store.amps)
        self.assertFalse(floor_firmware.version_store(floor_firmware.FloorFirmware(store=store)))

    def test_the_marker_turns_it_on_only_with_the_lite_kinds_and_the_one_format(self):
        on = floor_firmware._store_from(table(versions=1))
        self.assertTrue(on.amps)
        self.assertTrue(floor_firmware.version_store(floor_firmware.FloorFirmware(store=on)))
        for odd in (2, 0, True, '1', [1], None):
            self.assertFalse(floor_firmware._store_from(table(versions=odd)).amps, odd)
        self.assertFalse(floor_firmware._store_from(table(versions=1, kinds=None)).amps)     # (a store for the Full only)
        self.assertFalse(floor_firmware.version_store(floor_firmware.FloorFirmware()))
        self.assertFalse(floor_firmware.version_store(None))

    def test_an_unknown_marker_keeps_the_store_itself(self):
        self.assertEqual(floor_firmware._store_from(table(versions=9)), floor_firmware._store_from(table()))


class SimulatedStoreTests(unittest.TestCase):
    def test_a_v0_10_0_store_ignores_the_new_keys_and_refuses_summary(self):
        floor = FakeFloor()
        store(floor, 5, amp=0x1234)
        self.assertIn(5, floor.files)                    # (as the old firmware: the file went to file n)
        self.assertEqual(floor.region, {})
        self.assertEqual(len(listing(floor, {P['places']: 1})), 1)
        with self.assertRaises(TransportError) as said:
            floor.request(0x13, {P['op']: fcs.OP['SUMMARY']})
        self.assertEqual(said.exception.code, fcs.BAD_PARAMS)
        self.assertNotIn(R['vmounted'], floor.request(0x13, {P['op']: fcs.OP['INFO']}))

    def test_versions_go_to_their_slots_and_file_n_stays(self):
        floor = FakeFloor(versions=True)
        floor.put_file(5, b'\x09' * 16, 'original')
        store(floor, 5, 'original', cid=b'\x01' * 16)
        store(floor, 5, 'full', cid=b'\x02' * 16, data=b'full!')
        store(floor, 5, 'light16', cid=b'\x03' * 16)
        self.assertEqual(sorted(floor.region), [(5, 1), (5, 2), (5, 5)])
        self.assertIn(5, floor.files)
        listed = listing(floor, {P['places']: 1, P['idx']: 5})
        self.assertEqual([(e[R['idx']], e[R['place']], e.get(R['amp'])) for e in listed],
                         [(5, 0, None), (5, 1, 0x11223344), (5, 2, 0x11223344), (5, 5, 0x11223344)])
        self.assertEqual(len(listing(floor)), 1)            # (without places: file n only, as v0.10.0 lists it)
        summary = floor.request(0x13, {P['op']: fcs.OP['SUMMARY']})
        self.assertEqual(summary[R['entries']], [{R['idx']: 5, R['mask']: 0b100111, R['bad']: 0, R['amp']: 0x11223344}])
        info = floor.request(0x13, {P['op']: fcs.OP['INFO']})
        self.assertEqual((info[R['vmounted']], info[R['vfree']]), (1, 637))

    def test_another_amp_at_the_number_is_refused_at_begin_only(self):
        floor = FakeFloor(versions=True)
        floor.put_version(5, 'original', b'\x01' * 16, amp=0xAAAA)
        with self.assertRaises(TransportError) as said:
            begin(floor, 5, 'full', amp=0xBBBB)
        self.assertEqual(said.exception.code, fcs.AMP_OTHER)
        floor2 = FakeFloor(versions=True)
        begin(floor2, 6, 'full', amp=0xBBBB, data=b'x')
        floor2.put_version(6, 'original', b'\x01' * 16, amp=0xAAAA)     # (written meanwhile)
        floor2.request(0x13, {P['op']: fcs.OP['PUT'], P['token']: 7, P['offset']: 0, P['data']: b'x'})
        floor2.armed = 1
        floor2.request(0x13, {P['op']: fcs.OP['COMMIT'], P['token']: 7})   # (the Floor's COMMIT does not look again)
        self.assertEqual((floor2.region[(6, 5)]['amp'], floor2.region[(6, 1)]['amp']), (0xBBBB, 0xAAAA))

    def test_a_refused_plain_begin_leaves_a_version_session_alone(self):
        floor = FakeFloor(versions=True)
        floor.put_file(1, b'\x09' * 16)
        begin(floor, 1, 'original', data=b'v')
        floor.request(0x13, {P['op']: fcs.OP['PUT'], P['token']: 7, P['offset']: 0, P['data']: b'v'})
        with self.assertRaises(TransportError) as said:                  # (a plain BEGIN at an occupied number)
            begin(floor, 1, 'original', amp=None, cid=b'\x02' * 16, token=8)
        self.assertEqual(said.exception.code, fcs.OCCUPIED)
        floor.armed = 1
        floor.request(0x13, {P['op']: fcs.OP['COMMIT'], P['token']: 7})
        self.assertIn((1, 1), floor.region)                              # (the version went to its slot ...)
        self.assertEqual(floor.files[1]['cid'], b'\x09' * 16)            # (... and file n is as it was)

    def test_a_needs_fix_place_needs_replace_and_says_out_of_step(self):
        floor = FakeFloor(versions=True)
        floor.put_version(5, 'original', b'\x01' * 16, amp=0x11223344, state=4)
        with self.assertRaises(TransportError) as said:
            begin(floor, 5, 'original')
        self.assertEqual(said.exception.code, fcs.OUT_OF_STEP)
        store(floor, 5, 'original', flag=1)
        self.assertEqual(floor.region[(5, 1)]['state'], 0)

    def test_file_n_of_another_amp_is_not_checked(self):
        floor = FakeFloor(versions=True)
        floor.put_file(7, b'\x08' * 16, 'original')
        store(floor, 7, 'light14', amp=0xCCCC)            # (two amps at one number: the Floor cannot tell)
        self.assertIn((7, 3), floor.region)

    def test_replace_takes_the_same_slot_and_an_occupied_slot_needs_it(self):
        floor = FakeFloor(versions=True)
        store(floor, 5, 'original', cid=b'\x01' * 16)
        with self.assertRaises(TransportError) as said:
            begin(floor, 5, 'original', cid=b'\x05' * 16)
        self.assertEqual(said.exception.code, fcs.OCCUPIED)
        store(floor, 5, 'original', cid=b'\x05' * 16, flag=1)
        self.assertEqual(floor.region[(5, 1)]['cid'], b'\x05' * 16)

    def test_bad_begins(self):
        floor = FakeFloor(versions=True)
        for n, amp, code in ((-1, 1, fcs.BAD_PARAMS), (0, 1, fcs.BAD_INDEX), (129, 1, fcs.BAD_INDEX),
                             (5, 0, fcs.BAD_PARAMS)):
            with self.assertRaises(TransportError) as said:
                begin(floor, n, amp=amp)
            self.assertEqual(said.exception.code, code)
        params = {P['op']: fcs.OP['BEGIN'], P['token']: 1, P['kind']: contract.kind_word(2, 9), P['total']: 1,
                  P['crc']: 0, P['name']: b'', P['cid']: b'\x01' * 16, P['idx']: 5, P['amp']: 1}
        with self.assertRaises(TransportError) as said:
            floor.request(0x13, params)
        self.assertEqual(said.exception.code, fcs.REFUSED)

    def test_delete_by_place_and_id(self):
        floor = FakeFloor(versions=True)
        floor.put_version(5, 'light16', b'\x03' * 16, amp=0xAAAA)
        floor.armed = 1
        with self.assertRaises(TransportError):
            floor.request(0x13, {P['op']: fcs.OP['DELETE'], P['idx']: 5, P['place']: 2, P['cid']: b'\x04' * 16})
        floor.armed = 1
        floor.request(0x13, {P['op']: fcs.OP['DELETE'], P['idx']: 5, P['place']: 2, P['cid']: b'\x03' * 16})
        self.assertEqual(floor.region, {})

    def test_an_unmounted_region_lists_nothing_of_it_and_only_info_and_commit_say_so(self):
        floor = FakeFloor(versions=True, vmount='unmounted')
        floor.put_file(4, b'\x04' * 16)
        floor.region[(5, 1)] = dict(cid=b'\x01' * 16, name='V', crc=0, data=b'', state=0, kind=2, layers=0, amp=1)
        summary = floor.request(0x13, {P['op']: fcs.OP['SUMMARY']})
        self.assertEqual([e[R['idx']] for e in summary[R['entries']]], [4])       # (file n only, no refusal)
        self.assertEqual([e[R['idx']] for e in listing(floor, {P['places']: 1})], [4])
        info = floor.request(0x13, {P['op']: fcs.OP['INFO']})
        self.assertEqual((info[R['vmounted']], info[R['vfree']]), (fcs.VREGION_NONE, 0))
        begin(floor, 5, 'light16', data=b'x')                                       # (the session starts ...)
        floor.request(0x13, {P['op']: fcs.OP['PUT'], P['token']: 7, P['offset']: 0, P['data']: b'x'})
        floor.armed = 1
        with self.assertRaises(TransportError) as said:                             # (... its COMMIT says)
            floor.request(0x13, {P['op']: fcs.OP['COMMIT'], P['token']: 7})
        self.assertEqual(said.exception.code, fcs.NOT_MOUNTED)

    def test_a_blank_region_says_so_and_the_first_armed_write_formats_it(self):
        floor = FakeFloor(versions=True, vmount='blank')
        info = floor.request(0x13, {P['op']: fcs.OP['INFO']})
        self.assertEqual((info[R['vmounted']], info[R['vfree']]), (fcs.VREGION_BLANK, fcs.VERSION_SLOTS))
        store(floor, 5, 'original')
        info = floor.request(0x13, {P['op']: fcs.OP['INFO']})
        self.assertEqual((info[R['vmounted']], info[R['vfree']]), (fcs.VREGION_MOUNTED, fcs.VERSION_SLOTS - 1))

    def test_list_clamps_its_start_to_128_as_the_floor(self):
        floor = FakeFloor(versions=True)
        for n in range(1, 31):
            for variant in ('original', 'light16', 'light14', 'pedal', 'full'):
                floor.put_version(n, variant, bytes([n, contract.VERSION_PLACES[variant]]) * 8, amp=n)
        at_128 = listing(floor, {P['places']: 1, P['start']: 128})
        self.assertEqual(listing(floor, {P['places']: 1, P['start']: 144}), at_128)
        self.assertEqual(floor.request(0x13, {P['op']: fcs.OP['LIST'], P['start']: 0, P['count']: 16,
                                              P['places']: 1})[R['total']], 150)

    def test_the_old_faults_reach_the_new_operations(self):
        floor = FakeFloor(versions=True, fail={('SUMMARY', 1): 'silent', ('SUMMARY', 2): 'lost'})
        for _ in range(2):
            with self.assertRaises(TransportError) as said:
                floor.request(0x13, {P['op']: fcs.OP['SUMMARY']})
            self.assertIsNone(said.exception.code)
        floor = FakeFloor(versions=True)
        begin(floor, 5, data=b'x')
        floor.request(0x13, {P['op']: fcs.OP['PUT'], P['token']: 7, P['offset']: 0, P['data']: b'x'})
        with self.assertRaises(TransportError) as said:                 # (the gate is locked: as for file n)
            floor.request(0x13, {P['op']: fcs.OP['COMMIT'], P['token']: 7})
        self.assertEqual(said.exception.code, fcs.LOCKED)
        self.assertEqual(floor.region, {})


if __name__ == '__main__':
    unittest.main()
