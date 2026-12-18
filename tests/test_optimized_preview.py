"""E3 part 1 (2026-12-17): a TONE3000 preview on a NAM Lite 16 / 14 or NAM Pedal block, behind settings.json
"optimizedPreview" (off unless true; not run on a Floor yet). No HX Edit, no Floor: the pieces each side runs."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_memory  # noqa: E402
import floor_store_preview  # noqa: E402
import nam_modes  # noqa: E402
from test_reveal_polish import PreviewTargetTests, between, text  # noqa: E402
from test_focus_view import NODE, run_js_source  # noqa: E402

LITE16, LITE14, PEDAL = 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'


class ModesTests(unittest.TestCase):
    def test_the_versions_each_block_plays_and_their_times(self):
        self.assertEqual(nam_modes.OPTIMIZED_MODES, {LITE16: ('16-quick', '16-standard', '14-standard'), LITE14: ('14-standard',),
                                                     PEDAL: ('pedal',)})
        options = nam_modes.optimized_options('NAM Lite 16', list(nam_modes.OPTIMIZED_MODES[LITE16]))
        self.assertEqual([o[0] for o in options], ['16-quick', '16-standard', '14-standard', nam_modes.AS_LITE])
        self.assertEqual(options[0][1], 'Make the Lite 16 version (fast) · about 3 minutes')
        self.assertEqual(options[1][1], 'Make the Lite 16 version (best) · about 7 minutes')
        self.assertEqual(options[2][1], 'Make the Lite 14 version · about 6-7 minutes')
        self.assertIn('goes back to NAM Lite 16', options[3][2])
        self.assertEqual(nam_modes.optimized_options('NAM Pedal', ['pedal'])[0][1], 'Make the Pedal version · about 40 seconds')
        for key in ('pedal', '16-quick', '16-standard', '14-standard'):
            self.assertIn(nam_modes.VARIANT_OF[key], ('pedal', 'light16', 'light14'))

    def test_the_trays_question_puts_the_instant_choice_first(self):
        got = nam_modes.tray_choices('NAM Lite 16', list(nam_modes.OPTIMIZED_MODES[LITE16]))
        self.assertEqual([c['key'] for c in got], [nam_modes.AS_LITE, '16-quick', '16-standard', '14-standard'])
        self.assertEqual(got[0]['title'], 'Preview as Lite · now')
        self.assertEqual(got[1]['title'], 'Make the Lite 16 version (fast) · about 3 minutes')
        self.assertEqual([c['key'] for c in nam_modes.tray_choices('NAM Lite 14', ['14-standard'])], [nam_modes.AS_LITE, '14-standard'])
        for c in got:
            self.assertLess(len(c['detail']), 80)                       # (one short line each)

    def test_a_version_made_before_plays_at_once(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(nam_modes, 'CACHE', Path(folder)):
            self.assertIsNone(nam_modes.cached_mode(b'capture', ['16-quick', '14-standard']))
            digest = nam_modes.sha256(b'capture').hexdigest()[:32]
            (Path(folder) / '14-standard').mkdir()
            (Path(folder) / '14-standard' / (digest + '.nam')).write_bytes(b'x')
            self.assertEqual(nam_modes.cached_mode(b'capture', ['16-quick', '14-standard']), '14-standard')
            (Path(folder) / 'pedal').mkdir()
            (Path(folder) / 'pedal' / (digest + '.wav')).write_bytes(b'x')
            self.assertEqual(nam_modes.cached_mode(b'capture', ['pedal']), 'pedal')


class RecordTests(unittest.TestCase):
    RECORD = {'number': 120, 'cid': 'a' * 32, 'kind': 2, 'layers': None, 'variant': 'original'}

    def test_the_as_lite_record_round_trips_and_odd_ones_are_dropped(self):
        lite = {'dsp': 0, 'block': 'block2', 'model': LITE16, 'slot': 33}
        self.assertEqual(floor_memory.store_preview_record({**self.RECORD, 'asLite': lite}), {**self.RECORD, 'asLite': lite})
        self.assertEqual(floor_memory.store_preview_record({**self.RECORD, 'asLite': {**lite, 'block': 'inputA'}}), self.RECORD)
        self.assertEqual(floor_memory.store_preview_record(self.RECORD), self.RECORD)

    def test_a_leftover_is_said_at_the_next_start(self):
        preview = floor_store_preview.StorePreview(None, None, None)
        self.assertEqual(preview.leftover_words(), '')
        preview._add(dict(self.RECORD))
        preview.as_lite(120, 0, 'block2', LITE16, 33)
        self.assertEqual(preview.records[0]['asLite'], {'dsp': 0, 'block': 'block2', 'model': LITE16, 'slot': 33})
        words = preview.leftover_words()
        self.assertIn('still a NAM A2 Lite', words)
        self.assertIn('path 1, NAM Lite 16 on Model 33', words)
        preview.as_lite(99, 0, 'block2', LITE16, 33)        # (not borrowed: nothing)
        self.assertEqual(len(preview.records), 1)


@unittest.skipUnless(NODE, 'node is not installed')
class SteerTests(unittest.TestCase):
    def steer(self, on):
        piece = between(text('tone_view.js'), '  let previewHold = null;', '  function parameterPanel(')
        stubs = (PreviewTargetTests.STUBS.replace('optimizedTargets = false', f'optimizedTargets = {str(on).lower()}') +
                 'let selectedController = null; const controllerReady = () => false, block = () => "", releaseTarget = () => {}; let targetVersion = 0;\n')
        return run_js_source(stubs + piece, '''(() => {
          steerPreview({nams: [{dsp: 0, id: 'block1', slot: 9, pedal: true, light: true}], cursor: {dsp: 0, id: 'block0'}});
          const r = {target: active.steer.target && active.steer.target.id, none: active.steer.none};
          try { chooseTarget({dsp: 0, block: 'block1'}); r.refused = ''; } catch (error) { r.refused = error.message; }
          return r;
        })()''')

    def test_off_an_optimized_block_is_never_a_target(self):
        got = self.steer(False)
        self.assertEqual((got['target'], got['none']), (None, True))
        self.assertIn('plays lighter versions only', got['refused'])

    def test_on_it_is_one(self):
        got = self.steer(True)
        self.assertEqual((got['target'], got['none'], got['refused']), ('block1', False, ''))


class SourceTests(unittest.TestCase):
    def test_wired_behind_the_switch(self):
        launcher = text('start-hx-edit-nam.pyw')
        self.assertIn("if nam_catalog.load_settings().get('optimizedPreview') is True:\n                options['optimizedTargets'] = True", launcher)
        tone = text('tone_view.js')
        self.assertIn("const optimizedTargets = profile.optimizedTargets === true && liteStore;", tone)
        preview = text('tone_preview.py')
        self.assertIn("nam_catalog.load_settings().get('optimizedPreview') is not True", preview)
        # (as Lite: the model and the number as one step, and put back by Undo or as one step again)
        self.assertIn("targetBinding.setModelCapture(editor, dsp, name, 'HD2_AmpNAMLite', number);", tone)
        self.assertIn("targetBinding.setModelCapture(transfer.editor, transfer.dsp, transfer.block, origin.model, origin.slot);", tone)
        self.assertIn("invalidate('saved-as-lite');", tone)


class FullPreviewTests(unittest.TestCase):
    """E3 part 2: a NAM A2 Full block: the .nam converted to the Full's values and sent to a free number as a Full."""
    def harness(self):
        from test_store_preview import Harness
        case = type('H', (Harness,), {'runTest': lambda self: None})()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def convert(self, path, timeout):
        from test_floor_capture_store import STORE
        raw = b'full values ' * 50
        return raw, {'layout': STORE.layout, 'vmap': STORE.vmap, 'crc32': __import__('zlib').crc32(raw), 'cid': b'F' * 16,
                     'name': 'Full preview'}

    def test_it_borrows_a_number_as_a_full_and_gives_it_back(self):
        h = self.harness()
        nam = h.tmp / 'Tone.nam'
        nam.write_text('{}')
        number = h.preview.start_full(nam, h.status, convert=self.convert)
        self.assertEqual(h.floor.files[number]['kind'], 1)               # (KIND_FULL)
        self.assertEqual(h.preview.current['variant'], 'full')
        self.assertTrue(any('about 8 seconds' in said for said in h.said))
        self.assertEqual([r['variant'] for r in h.records()], ['full'])

    def test_refusals_change_nothing(self):
        h = self.harness()
        def broken(path, timeout):
            raise RuntimeError('no torch')
        with self.assertRaises(floor_store_preview.PreviewRefused) as caught:
            h.preview.start_full(h.tmp / 'Tone.nam', h.status, convert=broken)
        self.assertIn('could not be converted for the NAM A2 Full', str(caught.exception))
        self.assertEqual(h.writes(), [])
        none = floor_store_preview.StorePreview(h.live, h.library, h.preview.floor.__class__(store=None), h.memory)
        with self.assertRaises(floor_store_preview.PreviewRefused):
            none.start_full(h.tmp / 'Tone.nam', h.status, convert=self.convert)

    def test_wired_behind_the_switch(self):
        preview = text('tone_preview.py')
        self.assertIn("and nam_catalog.load_settings().get('optimizedPreview') is True)", preview)
        self.assertIn("    store_number = self.store_preview.start_full(nam, status, end_previous)", preview)
        self.assertIn("full_source[0] = lambda: read_url(models[index]['model_url'], token=token)", preview)
        focus = text('focus_view.js')
        self.assertIn("const steer = toneView.steerPreview({nams, fulls, cursor: mine});", focus)
        tone = text('tone_view.js')
        self.assertIn("concat(optimizedTargets ? (reading.fulls || []).map(b => ({...b, full: true})) : [])", tone)


if __name__ == '__main__':
    unittest.main()
