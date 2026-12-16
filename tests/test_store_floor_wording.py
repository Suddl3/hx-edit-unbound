"""A Floor whose capture store holds its captures: the library's meter counts the store's numbers and the IR slots
apart, and a capture's "On the Floor" section offers no IR-slot action. IR-slot builds keep today's words. No device."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import NODE, run_js  # noqa: E402
from test_lite_store_ui import FAKE_DOM  # noqa: E402


def page():
    return (ROOT / 'workbench.html').read_text(encoding='utf-8')


def ascii_js(files, expression):
    """run_js with non-ASCII words as \\u escapes (the console's code page cannot garble them)."""
    return json.loads(run_js(files, f'JSON.stringify({expression}).replace(/[\\u007f-\\uffff]/g, '
                             "c => '\\\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))"))


@unittest.skipUnless(NODE, 'node is not installed')
class MeterTests(unittest.TestCase):
    def test_the_store_meter(self):
        found = ascii_js(['workbench_layout.js'], '[workbenchStoreMeter({state: "read", lite: true, lo: 1, hi: 128, used: 14}), '
                         'workbenchStoreMeter({state: "not-read", lite: true, lo: 1, hi: 128}), '
                         'workbenchStoreMeter({state: "read", lo: 1, hi: 128, used: 2}), workbenchStoreMeter(null)]')
        self.assertEqual(found[0], {'read': True, 'used': 14, 'total': 128, 'text': '14 of 128 store numbers used'})
        self.assertEqual(found[1], {'read': False, 'used': 0, 'total': 128, 'text': 'Capture store not read yet'})
        self.assertIsNone(found[2])               # (a Full-only store: the IR-slot meter as before)
        self.assertIsNone(found[3])

    def test_the_library_meter_uses_it_and_keeps_the_ir_words_elsewhere(self):
        text = page()
        self.assertIn('const storeMeter = workbenchStoreMeter(lib.storeSlots);', text)
        self.assertIn("'Captures and IRs share the Floor’s 128 IR slots.'", text)
        self.assertNotIn('of 128 IR slots used', text)        # (a store Floor's meter has no IR totals: workbenchStoreMeterLines)


@unittest.skipUnless(NODE, 'node is not installed')
class FloorActionsTests(unittest.TestCase):
    def run_actions(self, store, status, row=None):
        text = page()
        piece = text[text.index('function libFloorActions(row) {'):text.index('// A NAM Full capture on the Floor')]
        source = (FAKE_DOM + 'let asked128 = "", levelSession = "open";\nconst ask = () => {}, ask128 = () => {}, confirmBox = async () => false;\n'
                  'function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }\n'
                  f'let lib = {json.dumps({} if store is None else {"floorStore": store})};\nlet floorStatus = {json.dumps(status)};\n' + piece +
                  f'\nlibFloorActions({json.dumps(row or {"id": "x", "irSlots": [], "floorWhere": "Lite: Model 3"})});\n'
                  'made.map(n => [n.tag, n.text || "", n.title || ""])')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'piece.js').write_text(source, encoding='utf-8')
            return ascii_js([], f'eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8"))')

    STATUS = {'navigation': True, 'can_install': True, 'can_audition': True, 'busy': False, 'trial': None}

    def test_a_store_floor_offers_no_ir_slot_action(self):
        made = self.run_actions({'state': 'ready', 'lite': True, 'variants': {}}, self.STATUS)
        words = ' '.join(t + ' ' + title for _, t, title in made)
        self.assertNotIn('IR slot', words)
        self.assertNotIn('Preview', words)
        self.assertNotIn('Lite: Model 3', words)          # (said once, in the capture's "On the Floor" field)

    def test_a_floor_without_a_store_keeps_todays_buttons(self):
        # (no store table reported, or none answered: the section as before the store, its words and no "Lite:" line)
        loads = 'Load it into the lowest empty User IR slot of the Floor and put it on the selected NAM block (NAM Lite). The preset is not saved.'
        preview = 'Try it on the selected NAM block in User IR 128. Nothing is kept until you put it on the Floor.'
        used = {'id': 'x', 'irSlots': [12], 'slotState': 'verified', 'floorWhere': 'Lite: IR 12'}
        in_slot = 'It is already in IR slot 12: put it on the selected NAM block (NAM Lite). The preset is not saved.'
        for store in (None, {'state': 'no-store', 'words': 'No store', 'shown': False}, {'state': 'unknown', 'words': ''}):
            made = self.run_actions(store, self.STATUS)
            buttons = [m for m in made if m[0] == 'button']
            self.assertEqual(buttons, [['button', 'Put on the Floor', loads], ['button', 'Preview', preview]], store)
            self.assertNotIn('Lite: Model 3', ' '.join(t for _, t, _ in made))              # (no "where" line)
            self.assertFalse(any('Full' in t for _, t, _ in made), store)
            made = self.run_actions(store, self.STATUS, used)
            self.assertEqual([m for m in made if m[0] == 'button'][0], ['button', 'Use on the selected block', in_slot], store)
        # a Floor that reports a store (Full only, no Lite captures in it): the store's words, and where the capture is
        shown = {'state': 'ready', 'words': '', 'shown': True}
        made = self.run_actions(shown, self.STATUS)
        self.assertEqual([m for m in made if m[0] == 'button'], [['button', 'Put on Floor as Lite (IR slot)', loads], ['button', 'Preview', preview]])
        self.assertIn('Lite: Model 3', ' '.join(t for _, t, _ in made))
        made = self.run_actions(shown, self.STATUS, used)
        self.assertEqual([m for m in made if m[0] == 'button'][0], ['button', 'Put on Floor as Lite (IR slot)', in_slot])


@unittest.skipUnless(NODE, 'node is not installed')
class VersionBlockTests(unittest.TestCase):
    def test_every_row_names_its_block(self):
        found = ascii_js(['workbench_layout.js'], '[["original", "light16", "light14", "pedal"].map(k => workbenchVersionBlock(k, false)), '
                         'workbenchVersionBlock("original", true), workbenchVersionBlock("light16", true)]')
        self.assertEqual(found, [['NAM A2 Lite', 'NAM Lite 16', 'NAM Lite 14', 'NAM Pedal'], 'NAM A2 Lite or NAM A2 Full', 'NAM Lite 16'])

    def test_the_fulls_dsp_as_the_floor_shows_it(self):
        # (loads of a DSP's 75: the Full's 1 -> about 1%, its engine's 75 -> all of DSP 1; 30 -> 40%)
        found = ascii_js(['workbench_layout.js'], '[workbenchFullDsp(1, 75), workbenchFullDsp(1, 30), workbenchFullDsp(null, 75)]')
        self.assertEqual(found, ['1% of DSP 1 + all of DSP 2', '1% of DSP 1 + 40% of DSP 2', ''])   # (the editor's DSP 1 / DSP 2)

    def test_the_pages_show_them(self):
        text = page()
        # (the Full is named, and its DSP said, only for a capture that is a Full on this Floor: its Full is in the store;
        # a store build gives the Full a row of its own: test_store_version_names)
        self.assertIn("const isFull = !storeFloor && Number.isFinite(fs.full_load) && Number.isInteger(models.full);", text)
        self.assertIn("workbenchVersionBlock(v.key, isFull)", text)
        self.assertIn("(v.key === 'original' && isFull) || v.key === 'full' ? workbenchFullDsp(fs.full_load, fs.engine_load) : ''", text)
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("cell('vplace', ...badges, versionBlock(key, capture) + ' \\u00b7 ' + place.text)", card)
        self.assertIn("Number.isFinite(fullLoad) && Number.isInteger(capture?.floorModels?.full)", card)


class FullLoadTests(unittest.TestCase):
    def test_the_fulls_loads_reach_the_pages(self):
        sys.path.insert(0, str(ROOT))
        import floor_firmware
        import tone_preview
        full = floor_firmware.FloorFirmware(full=True, engine=True)
        self.assertEqual(tone_preview.full_loads(full), {'full_load': 1.0, 'engine_load': 75.0})
        self.assertEqual(tone_preview.full_loads(floor_firmware.FloorFirmware()), {})
        self.assertEqual(tone_preview.full_loads(None), {})
        self.assertIn('full_load', tone_preview.WorkbenchSession.SHOWN)
        self.assertIn('engine_load', tone_preview.WorkbenchSession.SHOWN)
        self.assertIn('**full_loads(self.floor)', (ROOT / 'tone_preview.py').read_text(encoding='utf-8'))


@unittest.skipUnless(NODE, 'node is not installed')
class StaleNumberTests(unittest.TestCase):
    """Right after one version is sent (Lighter 14 at Model 8) the page may still hold the LIST read before it (next free
    8): no other version of the capture may then be offered "-> Model 8", which read as both being there."""
    ROW = {'id': 'x', 'versions': [{'key': 'light16'}, {'key': 'light14'}], 'floorStore': None,
           'floorLite': {'light14': {'state': 'on-floor', 'idx': 8}}}

    def test_the_workbench_never_offers_a_number_the_capture_holds(self):
        text = page()
        piece = text[text.index('const STORE_VARIANTS'):text.index('function libStoreActions(row) {')]
        lib = {'storeSlots': {'state': 'read', 'lite': True, 'nextFree': 8}}
        source = (f'let lib = {json.dumps(lib)};\n' + piece +
                  f'\nstoreVariantFacts({json.dumps(self.ROW)}, {{variants: {{}}}}).map(f => [f.key, f.lands])')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'piece.js').write_text(source, encoding='utf-8')
            found = dict(ascii_js([], f'eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8"))'))
        self.assertEqual(found['light14'], 'Model 8')
        self.assertNotIn('8', found['light16'])
        self.assertEqual(found['light16'], '→ next free Model')

    def test_the_library_card_too(self):
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        start = card.index('  const STORE_VARIANTS = ')
        piece = card[start:card.index('  function renderLiteStore(capture) {', start)]
        source = ('let floorStore = {lite: true, listRead: true, nextFree: 8, variants: {}};\n' + piece +
                  f'\nstoreVariantFacts({json.dumps(self.ROW)}).map(f => [f.key, f.lands])')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'piece.js').write_text(source, encoding='utf-8')
            found = dict(ascii_js([], f'eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8"))'))
        self.assertEqual(found['light14'], 'Model 8')
        self.assertEqual(found['light16'], '→ next free Model')


class SidebarStoreTests(unittest.TestCase):
    """The HX Edit NAM tab's sidebar on a Floor whose store holds its captures: no IR-slot words (its button is Put on
    Floor; a row's detail says where the capture is in the store)."""

    def test_rows_on_a_store_floor(self):
        sys.path.insert(0, str(ROOT))
        from nam_library import Library
        from nam_sidebar import sidebar_rows
        from test_lite_store_editor import STORE_VIEW
        from test_lite_store_library import add
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            add(library, 1)
            plain = sidebar_rows(library, can_load=True)[0]
            row = sidebar_rows(library, can_load=True, store=STORE_VIEW)[0]
        self.assertNotIn('liteStore', plain)
        self.assertTrue(row['liteStore'])
        self.assertNotIn('IR slot', row['locationDetail'])


class FallbackCostTests(unittest.TestCase):
    """Without the Lite 16 / Lite 14 blocks in the Floor's 0x4f answer, their costs are the Floor's own 2800 / 2575."""

    def test_the_firmware_profile(self):
        import floor_firmware
        firmware = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3600]], 'feat': []})
        self.assertEqual((firmware.lite16, firmware.lite16_cost, firmware.lite14, firmware.lite14_cost), (False, 2800, False, 2575))
        self.assertEqual((firmware.lite16_load, firmware.lite14_load), (28.0, 25.75))

    def test_the_session_and_the_launcher(self):
        import inspect
        import tone_preview
        defaults = inspect.signature(tone_preview.TonePreview.__init__).parameters
        self.assertEqual((defaults['lite16_load'].default, defaults['lite14_load'].default), (28.0, 25.75))
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('lite16_load=running.lite16_load if floor_reference else 28.0,', launcher)
        self.assertIn('lite14_load=running.lite14_load if floor_reference else 25.75,', launcher)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_workbench_reads_them_when_the_status_has_none(self):
        text = page()
        lines = text[text.index('  const lite16Load = Number.isFinite(fs.lite16_load)'):]
        lines = lines[:lines.index('lite14Block = fs.lite14_block === true;') + len('lite14Block = fs.lite14_block === true;')]
        none = run_js([], f'(() => {{ const fs = {{}};\n{lines}\nreturn JSON.stringify([lite16Load, lite14Load]); }})()')
        given = run_js([], f'(() => {{ const fs = {{lite16_load: 27.5, lite14_load: 25.5}};\n{lines}\nreturn JSON.stringify([lite16Load, lite14Load]); }})()')
        self.assertEqual(json.loads(none), [28, 25.75])
        self.assertEqual(json.loads(given), [27.5, 25.5])
        self.assertIn('function chooseLighter(row, {namLoad, pedalLoad, pedalBlock, lite16Load = 28, lite16Block = false, '
                      'lite14Load = 25.75, lite14Block = false, tools = null}) {', text)

    def test_the_library_window_starts_on_them(self):
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn('let namLoad = 36, pedalLoad = 7.5, lite16Load = 28, lite14Load = 25.75;', card)
        self.assertIn("if (typeof data.lite16_load === 'number') lite16Load = data.lite16_load;", card)
        self.assertIn("if (typeof data.lite14_load === 'number') lite14Load = data.lite14_load;", card)


if __name__ == '__main__':
    unittest.main()
