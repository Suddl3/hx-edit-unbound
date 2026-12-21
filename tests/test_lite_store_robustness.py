"""NAM Lite captures in the Floor's store, robustness of the store session and of the versions.
Each class is one guarantee. No device, no HX Edit, no launcher's real folders:
the library on a temporary folder, the Floor a fake, the scripts in node against fakes."""
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_store_live as live  # noqa: E402

from test_floor_store_live_robustness import BinDropped, Harness  # noqa: E402

NODE = shutil.which('node')


class StaleViewAfterClickTests(Harness):
    """1: the last library change a click fires is drawn from the store as that click left it (the Workbench's
    storeSlots.oldInStore and focus_view.STORE_CAPTURES are built from live.listing() in that redraw)."""

    def watch(self, store):
        views = []
        self.library.subscribe(lambda: views.append(store.listing()[0]))
        return views

    def test_the_last_redraw_after_a_remove_no_longer_lists_the_removed_capture(self):
        store = self.store()
        self.click(store)                                                      # Model 1
        self.assertEqual([e.idx for e in store.listed], [1])
        views = self.watch(store)
        held = self.click(store, 'remove')
        self.assertIsNone(held)
        self.assertEqual(store.listed, [])
        self.assertTrue(views)
        self.assertEqual([e.idx for e in views[-1] or ()], [], 'the last redraw still lists the removed capture')

    def test_the_last_redraw_after_a_send_lists_the_new_capture(self):
        store = self.store()
        views = self.watch(store)
        self.click(store)
        self.assertEqual([e.idx for e in views[-1] or ()], [1])

    def test_a_change_whose_list_could_not_be_read_drops_the_old_view(self):
        store = self.store()
        self.click(store)                                                      # Model 1, listed
        self.floor.drop = 'cid'
        self.floor.__class__ = BinDropped                                      # the next LIST comes back short
        views = self.watch(store)
        self.click(store, 'remove')
        self.assertEqual(store.list_problem, 'live list incomplete')
        self.assertEqual(store.listing(), (None, None))                        # not the old list, nor the start's
        self.assertIsNone(views[-1])


class StartSessionRequeueTests(unittest.TestCase):
    """4: the start session of a Floor whose 0x4f marker lists kind 2 or 3 reads the LIST with nothing queued, and a
    capture that LIST says needs re-sending (a firmware update that changed the value map) is queued for the close, as
    on every other Floor: the close session runs only when something is queued."""

    def test_a_capture_the_start_list_says_needs_resending_is_queued(self):
        import tempfile
        from nam_library import Library, floor_cid
        from test_floor_store_queue import LauncherStoreTests, add
        from test_lite_store_client import LITE_READY, LiteFloor
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        a = add(library, 1)
        library.record_floor_result(a, 'done', state='on-floor', idx=3, crc=1)
        lite_cid = bytes([0x4C]) * 16
        library.record_floor_result(f'{a}:original', 'done', state='on-floor', idx=4, crc=2, cid=lite_cid)
        floor = LiteFloor()
        floor.put(3, floor_cid(a))
        floor.put(4, lite_cid, kind=2, layers=0)
        floor.files[3]['state'] = floor.files[4]['state'] = 3                 # needs re-send (another value map)
        self.assertEqual(library.floor_queue(), [])                           # nothing queued at the start
        harness = LauncherStoreTests()
        launcher = harness.launcher()

        def run(firmware, library, **kw):
            kw.pop('firmware_tools')
            return fcs.run_store_session(firmware, library, firmware_tools=None, transport=floor, **kw)
        report = launcher.run_launch_store_session(LITE_READY, library=library, run=run)
        self.assertIsNotNone(report)
        self.assertEqual(sorted((q['id'], q['action'], q['state']) for q in library.floor_queue()),
                         sorted([(a, 'send', 'needs-resend'), (f'{a}:original', 'send', 'needs-resend')]))


class QueuedLiteSend(unittest.TestCase):
    """A library with one .nam capture whose original (A2 Lite) send was queued on an earlier launch."""

    def setUp(self):
        import tempfile
        from nam_library import Library, store_key
        from test_floor_store_queue import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)                                  # a .nam: its original goes through nam2ir
        self.key = store_key(self.a, 'original')
        self.library.queue_floor_action(self.key, 'send')              # (queued on an earlier launch)
        self.tool = self.tmp / 'nam2ir.py'
        self.tool.write_text('# stand-in', encoding='utf-8')

    def run_session(self):
        from unittest.mock import patch
        import floor_lite_store as fls
        from test_lite_store_client import LITE_READY, LiteFloor
        floor = LiteFloor()
        with patch.object(fls, 'CONVERTER', self.converter):
            report = fcs.run_store_session(LITE_READY, self.library, firmware_tools=None, transport=floor)
        self.assertNotIn('BEGIN', floor.ops())
        return report

    def kept(self, report, status):
        self.assertEqual(report.results, [(self.key, 'send', status)])
        queue = self.library.floor_queue()
        self.assertEqual([(q['id'], q['action']) for q in queue], [(self.key, 'send')], 'the send was given up')
        return self.library.floor_record(self.key)



class TransientLiteConversionTests(QueuedLiteSend):
    """3: a queued Lite send whose conversion could not run (helix-lt-nam's nam2ir missing, or it did not finish in time)
    stays queued with why, as the Full's does; only "not a store file of this variant" gives it up."""

    def test_a_missing_converter_keeps_the_send(self):
        self.converter = self.tmp / 'no-such' / 'nam2ir.py'
        record = self.kept(self.run_session(), 'no-converter')
        self.assertIn('helix-lt-nam', record['message'])
        self.assertIn('will retry', record['message'])

    def test_a_conversion_that_did_not_finish_in_time_keeps_the_send(self):
        import subprocess
        from unittest.mock import patch
        import nam_convert
        self.converter = self.tool

        def slow(*args, **kw):
            raise subprocess.TimeoutExpired(args[0], kw.get('timeout'))
        with patch.object(nam_convert.subprocess, 'run', slow):
            record = self.kept(self.run_session(), 'convert-failed')
        self.assertEqual(record['message'], fcs.FAILED_MESSAGE)

    def test_a_converter_gone_during_the_conversion_keeps_the_send(self):
        from unittest.mock import patch
        import nam_convert
        self.converter = self.tool

        def gone(files, workspace, converter, *args, **kw):
            raise FileNotFoundError('The neighboring helix-lt-nam checkout is missing tools/nam2ir.py.')
        with patch.object(nam_convert, 'convert_batch', gone):
            self.kept(self.run_session(), 'no-converter')

    def test_a_capture_nam2ir_refuses_is_still_given_up(self):
        import subprocess
        from types import SimpleNamespace
        from unittest.mock import patch
        import nam_convert
        self.converter = self.tool
        refused = SimpleNamespace(returncode=1, stderr='Unsupported architecture\n', stdout='')
        with patch.object(nam_convert.subprocess, 'run', lambda *a, **k: refused):
            report = self.run_session()
        self.assertEqual(report.results, [(self.key, 'send', 'refused')])
        self.assertEqual(self.library.floor_queue(), [])

    def test_the_timeout_is_a_value_error_for_every_other_caller(self):
        import nam_convert
        self.assertTrue(issubclass(nam_convert.ConversionTimeout, ValueError))

    def test_a_click_with_no_converter_is_still_refused_at_once_with_why(self):
        from unittest.mock import patch
        import floor_lite_store as fls
        from nam_library import store_key
        from test_lite_store_client import LITE_READY
        with patch.object(fls, 'CONVERTER', self.tmp / 'no-such' / 'nam2ir.py'):
            ok, words = fcs.queue_capture_action(self.library, store_key(self.a, 'light16'), 'send', LITE_READY)
            self.assertFalse(ok)                                       # (no Light 16 version: refused before converting)
            self.library.queue_floor_action(self.key, 'remove')        # (take the queued send back, then click it)
            ok, words = fcs.queue_capture_action(self.library, self.key, 'send', LITE_READY)
        self.assertEqual((ok, 'helix-lt-nam' in words), (False, True))


class LiteConvertTimeoutTests(QueuedLiteSend):
    """8: a queued Lite's nam2ir gets what is left of the session's CONVERT_BUDGET (as the Full's converter does: at most
    25 s, at least 1 s), not a fixed 30 s, so converting cannot run into the link's time."""

    def timeouts(self, elapsed):
        import subprocess
        from unittest.mock import patch
        import floor_lite_store as fls
        import nam_convert
        from test_lite_store_client import LITE_READY, LiteFloor
        seen = []

        def slow(*args, **kw):
            seen.append(kw.get('timeout'))
            raise subprocess.TimeoutExpired(args[0], kw.get('timeout'))
        times = iter([0.0])
        clock = lambda: next(times, elapsed)                           # noqa: E731 (started at 0, then `elapsed` on)
        with patch.object(fls, 'CONVERTER', self.tool), patch.object(nam_convert.subprocess, 'run', slow):
            fcs.run_store_session(LITE_READY, self.library, firmware_tools=None, transport=LiteFloor(), clock=clock)
        return seen

    def test_the_conversion_gets_what_is_left_of_the_budget(self):
        self.assertEqual(self.timeouts(10.0), [fcs.CONVERT_BUDGET - 10.0])
        self.assertEqual(self.library.floor_record(self.key)['message'], fcs.FAILED_MESSAGE)   # (and is kept)

    def test_at_least_one_second(self):
        self.assertEqual(self.timeouts(fcs.CONVERT_BUDGET - 0.5), [1.0])

    def test_the_timeout_words_say_the_time_given(self):
        import subprocess
        from unittest.mock import patch
        import nam_convert
        nam = self.tmp / 'x.nam'
        nam.write_text('{}', encoding='utf-8')

        def slow(*args, **kw):
            raise subprocess.TimeoutExpired(args[0], kw.get('timeout'))
        with patch.object(nam_convert.subprocess, 'run', slow):
            for timeout, words in ((30, 'in 30 seconds'), (2.5, 'in 2.5 seconds')):
                with self.assertRaises(nam_convert.ConversionTimeout) as caught:
                    nam_convert.convert_batch([nam], self.tmp, self.tool, **({} if timeout == 30 else {'timeout': timeout}))
                self.assertIn(words, str(caught.exception))


class PedalOnlyFocusTests(unittest.TestCase):
    """7 (pre-existing): on a Floor whose store takes Pedal captures without the Lite kind (marker [3] or [1, 3]:
    floor_firmware.pedal_store) the NAM Pedal block's Model is a store number, so a Pedal version still in User IR slot N
    is not put on a Pedal block as N (it would play store number N, or nothing): Focus and the Workbench refuse it. The
    Lite versions keep their IR slots there."""

    def tearDown(self):
        import focus_view
        focus_view.set_store_captures(False)

    def requests(self):
        from test_lite_store_editor import focus
        block = {'dsp': 0, 'id': 'block1', 'position': 1, 'path': 0, 'model': 'HD2_AmpNAMPedal'}
        view = focus({'blocks': [block], 'captures': [{'slot': 21}],
                      'versionCaptures': [{'slot': 40, 'version': 'pedal'}, {'slot': 41, 'version': 'light16'}]})
        pedal = view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 40, 'engine': 'HD2_AmpNAMPedal'})
        add = view.checked_add({'dsp': 0, 'lane': 0, 'place': 3, 'slot': 40, 'engine': 'HD2_AmpNAMPedal'})
        light = view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 41, 'engine': 'HD2_AmpNAMLite16'})
        original = view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 21})
        return pedal, add, light, original

    def test_a_pedal_in_an_ir_slot_is_refused_for_the_pedal_block_there(self):
        import focus_view
        pedal, add, light, original = self.requests()                   # every other Floor: as before
        self.assertEqual(pedal['slot'], 40)
        self.assertEqual(add['slot'], 40)
        focus_view.set_store_captures(False, pedal=True)
        pedal, add, light2, original2 = self.requests()
        self.assertIsNone(pedal)
        self.assertIsNone(add)
        self.assertEqual(light2, light)                                  # (a Lite version: its IR slot, on its own block, as before)
        self.assertIsNotNone(original)
        # (an original with no engine stays on the Pedal block, focus_view.js keeps its model: slot 21 would be its store
        # number 21 there, so it is refused too)
        self.assertIsNone(original2)

    def test_the_launcher_says_so_at_both_places(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('focus_view.set_store_captures(lite, listed, pedal=floor_firmware.pedal_store(FLOOR_SEEN))', launcher)
        self.assertIn('focus_view.set_store_captures(floor_firmware.lite_store(floor), pedal=floor_firmware.pedal_store(floor))',
                      launcher)


class ListEncodingTests(unittest.TestCase):
    """6: the LIST's key 5 is the header's kind | layer byte << 8 (verified: the firmware's list_entry reads it with ldrh
    under NAM_STORE_LITE; store_tool lists "kind 2 layer 16" from the Floor). The matcher still leans on the store id
    (content-addressed, so it fixes the layer count) and the kind; a layer byte only refuses when it names another
    variant, and one it does not know names no variant ('original' is layer byte 0 only)."""

    def entry(self, idx, cid, kind, layers, state='ok'):
        from floor_capture_store import StoreEntry
        return StoreEntry(idx=idx, cid=cid, kind=kind, layers=layers, state=state)

    def test_the_contract_states_the_verified_list_encoding(self):
        import floor_store_contract
        text = (ROOT / 'floor_store_contract.py').read_text(encoding='utf-8')
        self.assertNotIn('a LIST that gives the kind alone reads as layer 0', text)
        self.assertIn('[verified', text[text.index('def split_kind'):text.index('LITE_LAYOUT')])
        self.assertEqual(floor_store_contract.split_kind(0x1002), (2, 16))

    def test_variant_of_entry_knows_only_the_layer_bytes_the_firmware_takes(self):
        import floor_lite_store as fls
        self.assertEqual([fls.variant_of_entry(2, b) for b in (0, 16, 14, 12, None)],
                         ['original', 'light16', 'light14', None, None])
        self.assertEqual((fls.variant_of_entry(3, 0), fls.variant_of_entry(1, None), fls.variant_of_entry(9, 0)),
                         ('pedal', 'full', None))

    def test_holds_matches_the_store_id_and_kind(self):
        import floor_lite_store as fls
        cid = bytes([7]) * 16
        self.assertTrue(fls.holds([self.entry(40, cid, 2, 16)], 40, cid, 'light16'))
        self.assertTrue(fls.holds([self.entry(40, cid, 2, 0)], 40, cid, 'light16'))      # (a layer byte not given)
        self.assertFalse(fls.holds([self.entry(40, cid, 2, 14)], 40, cid, 'light16'))    # (another variant named)
        self.assertFalse(fls.holds([self.entry(40, cid, 3, 0)], 40, cid, 'light16'))     # another kind
        self.assertFalse(fls.holds([self.entry(40, cid, 1, None)], 40, cid, 'original'))
        self.assertFalse(fls.holds([self.entry(40, bytes(16), 2, 16)], 40, cid, 'light16'))
        self.assertFalse(fls.holds([self.entry(40, cid, 2, 16, 'damaged')], 40, cid, 'light16'))
        self.assertTrue(fls.holds([self.entry(40, cid, 3, 0)], 40, cid.hex(), 'pedal'))


class RemadeVersionTests(unittest.TestCase):
    """2: a version made again (Optimize again for Pedal / Light 16 / Lighter 14) is another capture: the store's copy of
    the old one is no longer this variant's number. Put on block does not set the old one, the send is not refused as
    "Already on the Floor", a LIST that still lists the old copy does not make it this variant again, and the send takes
    the old copy off the Floor before the new one goes (one file per variant; REPLACE cannot: another store id)."""

    def setUp(self):
        import tempfile
        from nam_library import Library, store_key
        from test_floor_store_queue import add
        from test_lite_store_client import LITE_READY, LiteFloor
        from test_lite_store_library import payload, wav
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.a = add(self.library, 1)
        self.key = store_key(self.a, 'pedal')
        self.firmware, self.floor = LITE_READY, LiteFloor()
        self.make = lambda seed: self.version(wav(payload(words=627, seed=seed)), f'p{seed}.wav')
        self.make(4)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)[0])
        self.session()
        self.old = self.library.floor_record(self.key)
        self.assertEqual((self.old['state'], self.old['idx']), ('on-floor', 1))

    def version(self, data, name):
        path = self.tmp / name
        path.write_bytes(data)
        self.library.add_version(self.a, 'pedal', path)

    def session(self):
        return fcs.run_store_session(self.firmware, self.library, firmware_tools=None, transport=self.floor)

    def listed(self):
        return fcs.StoreClient(self.floor, self.firmware.store).list().data

    def put(self):
        import tone_preview
        said = []
        number = tone_preview.put_in_store(None, self.library, self.firmware, self.a, 'pedal', lambda words, **kw: said.append(words),
                                           listing=self.listed)
        return number, said

    def test_put_on_block_does_not_set_the_old_version_after_a_remake(self):
        import tone_preview
        self.assertEqual(self.put()[0], 1)                                   # (before: the stored number, checked)
        self.make(5)
        number, said = self.put()
        self.assertIsNone(number, 'the block was set to the old version')
        self.assertIsNone(tone_preview.stored_number(self.library, self.key))
        from nam_library import floor_store_text
        self.assertIn('older version', floor_store_text(self.library.floor_record(self.key)))

    def test_the_send_is_not_refused_and_replaces_the_old_copy(self):
        import floor_lite_store as fls
        from test_lite_store_library import payload
        self.make(5)
        ok, words = fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)
        self.assertTrue(ok, words)
        self.library.reconcile_floor_list(self.listed())                     # a LIST still listing the old copy
        record = self.library.floor_record(self.key)
        self.assertEqual((record.get('stale'), record.get('queued')), (True, 'send'), 'the old copy came back as this variant')
        report = self.session()
        self.assertEqual(report.results, [(self.key, 'send', 'ok')])
        new = fls.lite_cid(payload(words=627, seed=5))
        self.assertEqual([f['cid'] for f in self.floor.files.values()], [new])   # the old copy is off the Floor
        record = self.library.floor_record(self.key)
        self.assertEqual((record['state'], record['cid'], 'stale' in record), ('on-floor', new.hex(), False))
        self.assertTrue(fls.holds(self.listed(), record['idx'], record['cid'], 'pedal'))
        self.assertEqual(self.put()[0], record['idx'])

    def test_the_new_version_keeps_the_old_copys_model_number(self):
        self.floor.files[3] = self.floor.files.pop(1)                        # the old copy at 3, numbers 1 and 2 free
        self.library.reconcile_floor_list(self.listed())
        self.assertEqual(self.library.floor_record(self.key)['idx'], 3)
        self.make(5)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)[0])
        self.session()
        record = self.library.floor_record(self.key)
        self.assertEqual((record['idx'], sorted(self.floor.files)), (3, [3]), 'presets on Model 3 would lose it')

    def test_the_pages_see_an_older_copy_as_one_to_send_again(self):
        # (library_card.html / workbench.html: Put on Floor is offered for needs-resend; the Workbench's
        # storeCaptureVersion takes only an on-floor record's number for a block)
        from nam_library import floor_store_row
        self.make(5)
        row = floor_store_row(self.library.floor_record(self.key))
        self.assertEqual((row['state'], row['idx'], row.get('stale')), ('needs-resend', 1, True))
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("if (engine && held && held.state === 'on-floor' && Number.isInteger(held.idx)) {", page)

    def test_a_byte_identical_remake_changes_nothing(self):
        from test_lite_store_library import payload, wav
        self.version(wav(payload(words=627, seed=4)), 'same.wav')
        self.assertEqual(self.library.floor_record(self.key), self.old)
        self.assertEqual(self.put()[0], 1)

    def test_a_removed_version_is_not_put_on_a_block(self):
        self.library.remove_version(self.a, 'pedal')
        number, said = self.put()
        self.assertIsNone(number)
        record = self.library.floor_record(self.key)
        self.assertEqual((record['state'], record['idx'], record.get('stale')), ('on-floor', 1, True))   # (still removable)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'remove', self.firmware)[0])
        self.session()
        self.assertEqual(self.floor.files, {})
        self.assertIsNone(self.library.floor_record(self.key))


class LitePayloadIdsTests(unittest.TestCase):
    """9: content_store_ids and _lite_contents read the same kept files (one walk, Library._lite_files); what each returns
    is pinned here, from every source either reads, so the shared walk changes neither."""

    def test_both_mappings_from_every_source(self):
        import json
        import tempfile
        import floor_lite_store as fls
        from nam_library import Library
        from test_floor_store_queue import add
        from test_lite_store_library import payload, wav
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = Path(folder.name)
        library = Library(tmp / 'NAM Library')
        a = add(library, 1)
        # a kept WAV (its identity is its payload's content id), registered as prime_library does
        kept_data = payload(seed=21)
        kept = fls.content_id(kept_data)
        (library.folder / f'{kept}.wav').write_bytes(wav(kept_data))
        entries = library._read()
        entries[kept] = {'name': 'Plexi', 'format': '.wav'}
        library._write(entries)
        library.register_payload(kept, library.folder / f'{kept}.wav')
        # a Pedal version (its file) and a Light 16 version (its conversion, registered)
        pedal_data, light_data = payload(words=627, seed=22), payload(16 / 32, seed=23)
        (tmp / 'p.wav').write_bytes(wav(pedal_data))
        library.add_version(a, 'pedal', tmp / 'p.wav')
        (tmp / 'l16.nam').write_text('{"weights": [16]}', encoding='utf-8')
        library.add_version(a, 'light16', tmp / 'l16.nam')
        (tmp / 'l16.wav').write_bytes(wav(light_data))
        library.register_version_payload(a, 'light16', tmp / 'l16.wav')
        # a light 14 version never converted (no store id), an original's conversion registered this launch
        (tmp / 'l14.nam').write_text('{"weights": [14]}', encoding='utf-8')
        library.add_version(a, 'light14', tmp / 'l14.nam')
        orig_data = payload(seed=24)
        library._content_cids[fls.content_id(orig_data)] = fls.lite_cid(orig_data)
        library._store_cids[fls.lite_cid(orig_data)] = (a, None)
        # the migration's mapping beside the library
        stranger = payload(seed=25)
        (tmp / 'Migration').mkdir()
        (tmp / 'Migration' / 'lite-to-store.json').write_text(json.dumps({'rows': [
            {'slot': 30, 'content': fls.content_id(stranger), 'cid': fls.lite_cid(stranger).hex(), 'variant': 'light14'}]}),
            encoding='utf-8')
        cid = fls.lite_cid
        self.assertEqual(library.content_store_ids(), {
            fls.content_id(stranger): (cid(stranger), 'light14'),
            fls.content_id(orig_data): (cid(orig_data), 'original'),
            kept: (cid(kept_data), 'original'),
            fls.content_id(light_data): (cid(light_data), 'light16'),
            fls.content_id(pedal_data): (cid(pedal_data), 'pedal')})
        self.assertEqual(library._lite_contents(), {
            cid(orig_data): (a, None),
            cid(kept_data): (kept, None),
            cid(light_data): (a, 'light16'),
            cid(pedal_data): (a, 'pedal')})


class OneVariantTableTests(unittest.TestCase):
    """10: the variants, their words and their blocks are written once (floor_store_contract, floor_lite_store); the
    modules that name them take them from there, and the pages' copies (JavaScript) are pinned to them."""

    def test_python_takes_them_from_one_place(self):
        import floor_lite_store
        import floor_store_contract
        import focus_view
        import nam_library
        self.assertIs(nam_library.LITE_VARIANTS, floor_store_contract.LITE_VARIANTS)
        self.assertIs(nam_library.STORE_NAMES, floor_lite_store.VARIANT_NAMES)
        self.assertEqual(focus_view.FocusView.VERSION_ENGINES,
                         {v: b for v, b in floor_lite_store.VARIANT_BLOCKS.items() if v != 'full'})
        source = (ROOT / 'focus_view.py').read_text(encoding='utf-8')
        self.assertNotIn("'light14': 'HD2_AmpNAMLite14'}", source)

    def test_the_pages_copies_match(self):
        import json
        import re
        import floor_lite_store
        wanted = {v: b for v, b in floor_lite_store.VARIANT_BLOCKS.items() if v != 'full'}
        for name, const in (('nam_view.js', 'LITE_DROP_BLOCKS'), ('workbench_layout.js', 'WORKBENCH_VERSION_ENGINES')):
            text = (ROOT / name).read_text(encoding='utf-8')
            body = re.search(r'const ' + const + r' = (\{[^}]*\});', text).group(1)
            self.assertEqual(json.loads(re.sub(r'(\w+):', r'"\1":', body).replace("'", '"')), wanted, name)


if __name__ == '__main__':
    unittest.main()
