"""NAM Lite captures in the Floor's store: the editor side.
Each class is one gap. Everything is gated on the Floor's own 0x4f `kinds` marker (floor_firmware.lite_store); on a store
for the Full only and on older Floors the editor is exactly as before. Offline: no device, no HX Edit; page scripts run in node."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402

NODE = shutil.which('node')


def source(name):
    return (ROOT / name).read_text(encoding='utf-8')


def run_node(script, timeout=30):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


class Catalog:
    def __init__(self, models):
        self._models = models

    def __call__(self):
        return {'models': self._models}


def focus(state=None):
    view = focus_view.FocusView.__new__(focus_view.FocusView)
    view.state = state or {}
    view.catalog = Catalog({'HD2_AmpNAMLite': {'params': []}, 'HD2_AmpNAMLite16': {'params': []},
                            'HD2_AmpNAMLite14': {'params': []}, 'HD2_AmpNAMPedal': {'params': []}})
    view.settings, view.resources = {}, Path(tempfile.gettempdir(), 'no-such-res')
    return view


class StoreNumber128Tests(unittest.TestCase):
    """Gap 5: a capture's store number may be 128 on a Lite-store Floor (the Python check already allowed it; the
    scripts in HX Edit said 1..127). An IR block's slot, and every NAM block on any other Floor, stays 1..127."""

    def tearDown(self):
        focus_view.set_store_captures(False)

    def test_the_script_options_say_lite_store_only_on_such_a_floor(self):
        self.assertNotIn('focusLiteStore', focus().frida_options())
        focus_view.set_store_captures(True)
        self.assertIs(focus().frida_options()['focusLiteStore'], True)

    def test_adding_a_capture_at_store_number_128(self):
        block = {'dsp': 0, 'id': 'block1', 'position': 1, 'path': 0}
        listed = [SimpleNamespace(idx=128, kind=2, layers=0, state='ok')]
        add = {'dsp': 0, 'lane': 0, 'place': 3, 'slot': 128}
        view = focus({'blocks': [block], 'captures': [{'slot': 128}]})
        self.assertIsNone(view.checked_add(add))                           # a store for the Full only: 128 is the preview slot
        focus_view.set_store_captures(True, listed)
        view = focus({'blocks': [block]})
        self.assertEqual(view.checked_add(add), {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 3, 'slot': 128})
        self.assertEqual(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 128}),
                         {'action': 'capture', 'dsp': 0, 'id': 'block1', 'slot': 128})
        self.assertIsNone(view.checked_add({**add, 'slot': 129}))
        # (a plain IR on an IR block: never 128, whatever the Floor)
        self.assertIsNone(view.checked_add({**add, 'symbol': 'HD2_ImpulseResponse1024', 'slot': 128}))

    def test_focus_view_js_takes_128_only_for_a_capture_on_such_a_floor(self):
        page = source('focus_view.js')
        self.assertIn("const captureLast = options.focusLiteStore === true ? 128 : 127;", page)
        self.assertIn("(value.action === 'capture' && Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= captureLast &&", page)
        self.assertIn("value.slot <= (value.symbol === undefined ? captureLast : 127)", page)
        # (the plain IR drawer's 'ir' action stays 1..127)
        self.assertIn("Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= 127 && writes.length < 32) {\n"
                      "        writes.push({action: 'ir'", page)

    def test_target_binding_takes_128_for_a_nam_engine_on_such_a_floor_only(self):
        script = source('target_binding.js')
        # (by the block's model, so a Pedal-only store, options.pedalStore, takes 128 for the Pedal block only)
        self.assertIn("const liteStore = options.liteStore === true, pedalStore = options.pedalStore === true;", script)
        self.assertIn("const lastSlot = symbol => (storeModel(symbol) ? 128 : 127);", script)
        self.assertIn("slot > anyLast) fail('unsupported block or slot');", script)                                # setIndex, first
        self.assertIn("if (slot > lastSlot(model.value)) fail('unsupported block or slot');", script)               # setIndex
        self.assertIn("slot > lastSlot(symbol)) fail('unsupported cell, engine or slot');", script)                  # addCapture
        self.assertIn("slot > lastSlot(symbol)) fail('unsupported block, engine or slot');", script)                 # setModelCapture
        self.assertEqual(script.count('lastSlot('), 3)     # (setIndex, addCapture, setModelCapture)
        # the preview binding (User IR 128) is untouched
        self.assertIn("options.expectedSlot === 128 && observed.slot === 128", script)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_last_slot_rule(self):
        script = source('target_binding.js')
        start = script.index('  const liteStore = options.liteStore === true')
        rule = script[start:script.index('\n', script.index('const anyLast', start)) + 1]
        engines = "const engines = new Set(['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16']);"
        body = ('const run = options => {' + engines + rule
                + "return [lastSlot('HD2_AmpNAMLite'), lastSlot('HD2_AmpNAMPedal'), lastSlot('HD2_ImpulseResponse1024'), anyLast]; };\n"
                'process.stdout.write(JSON.stringify([run({}), run({liteStore: true}), run({liteStore: 1}), run({pedalStore: true}),'
                ' run({liteStore: true, pedalStore: true})]));')
        self.assertEqual(run_node(body), [[127, 127, 127, 127], [128, 128, 127, 128], [127, 127, 127, 127],
                                          [127, 128, 127, 128], [128, 128, 127, 128]])

    def test_the_launcher_passes_the_flag_to_the_scripts_only_on_such_a_floor(self):
        launcher = source('start-hx-edit-nam.pyw')
        self.assertIn("        if floor_firmware.lite_store(FLOOR_SEEN):\n"
                      "            # (a Floor whose capture store holds its NAM Lite captures", launcher)
        self.assertIn("            options['liteStore'] = True\n", launcher)
        self.assertIn("        if options.get('liteStore'):          # (a Lite-store Floor: a NAM block's Model may be store number 128 too)\n"
                      "            binding_options['liteStore'] = True\n"
                      "        elif options.get('pedalStore'):       # (a Pedal-only store: the NAM Pedal block's Model may be 128 too, no other's)\n"
                      "            binding_options['pedalStore'] = True\n", launcher)



def full_less(blocks, kinds=(2, 3)):
    """A Lite-only or Pedal build's 0x4f answer: feat lists store and store_emmc, no afb, no NAM Full block (383) nor
    its engine (517), a store table with the kinds marker and no Full table ids."""
    import floor_firmware
    table = {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'put_max': 960, 'kinds': list(kinds)}
    return floor_firmware.from_identity({'fmt': 1, 'ver': 2, 'feat': ['store', 'store_emmc'],
                                         'blocks': [list(b) for b in blocks], 'store': table})


class FullLessStoreTests(unittest.TestCase):
    """The builds track: Lite-only and Pedal builds carry the store without the NAM Full block. Lite / Pedal store sends
    are offered there (the kinds marker); a Full send still needs the Full block. One test per case."""

    def setUp(self):
        from nam_library import Library
        from test_lite_store_library import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)

    def queue(self, firmware, key, action='send'):
        import floor_capture_store
        return floor_capture_store.queue_capture_action(self.library, key, action, firmware, check=lambda path: None)

    def test_a_lite_only_build_offers_lite_sends_and_refuses_the_full(self):
        import floor_firmware
        from nam_library import store_key
        floor = full_less(((380, 3250),))
        no_full = floor_firmware.STORE_NO_FULL_LITE.format(blocks='NAM A2 Lite block plays')
        self.assertTrue(floor_firmware.lite_store(floor))
        self.assertEqual(floor_firmware.store_status(floor), ('no-full', no_full))
        self.assertEqual(floor_firmware.lite_store_status(floor, 'original'), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(floor, 'pedal')[0], 'no-block')
        ok, words = self.queue(floor, store_key(self.a, 'original'))
        self.assertTrue(ok, words)
        self.assertEqual([item['id'] for item in self.library.floor_queue()], [store_key(self.a, 'original')])
        ok, words = self.queue(floor, self.a)                              # the Full: still needs the Full block
        self.assertEqual((ok, words), (False, no_full))

    def test_a_pedal_build_offers_pedal_and_lite_sends_and_refuses_the_full(self):
        import floor_firmware
        from nam_library import store_key
        floor = full_less(((380, 3250), (768, 750)))
        self.assertEqual(floor_firmware.lite_store_status(floor, 'pedal'), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(floor, 'light16')[0], 'no-block')
        entries = self.library._read()                                    # (a kept Pedal version to send)
        entries[self.a].setdefault('versions', {})['pedal'] = {'quality': 'same'}
        self.library._write(entries)
        self.library.version_path(self.a, 'pedal').parent.mkdir(parents=True, exist_ok=True)
        self.library.version_path(self.a, 'pedal').write_bytes(b'RIFF')
        ok, words = self.queue(floor, store_key(self.a, 'pedal'))
        self.assertTrue(ok, words)
        self.assertEqual(self.queue(floor, self.a),
                         (False, floor_firmware.STORE_NO_FULL_LITE.format(blocks='NAM A2 Lite and NAM Pedal blocks play')))

    def test_the_library_pages_offer_the_lite_choices_without_a_full_block(self):
        import floor_firmware
        import workbench
        floor = full_less(((380, 3250), (768, 750)))
        variants = {v: floor_firmware.lite_store_status(floor, v) for v in ('original', 'light16', 'light14', 'pedal')}
        state, words = floor_firmware.store_status(floor)
        view = workbench.library_view(self.library, None, (state, words, True, (floor.store, [], 'live', None), variants))
        self.assertEqual(view['floorStore']['state'], 'no-full')            # (the Full choice greyed out, with why)
        self.assertTrue(view['floorStore']['lite'])
        self.assertEqual(view['floorStore']['variants']['original'], {'state': 'ready', 'words': ''})
        self.assertEqual(view['floorStore']['variants']['pedal'], {'state': 'ready', 'words': ''})
        self.assertEqual(view['storeSlots']['nextFree'], 1)
        # the launcher shows that store although its Full readiness is not 'ready' (library_store)
        self.assertIn("shown = getattr(FLOOR_SEEN, 'store', None) if state == 'ready' or lite else None",
                      source('start-hx-edit-nam.pyw'))

    def test_without_the_marker_a_full_less_store_is_no_store(self):
        import floor_firmware
        floor = floor_firmware.from_identity({'fmt': 1, 'ver': 2, 'feat': ['store', 'store_emmc'], 'blocks': [[380, 3250]],
                                              'store': {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'put_max': 960}})
        self.assertIsNone(floor.store)
        self.assertFalse(floor_firmware.lite_store(floor))
        self.assertEqual(floor_firmware.lite_store_status(floor, 'original')[0], 'no-store')

    def test_a_full_only_store_without_the_full_block_keeps_its_words(self):
        import floor_firmware
        table = {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'put_max': 960, 'layout': 1, 'vmap': 2}
        floor = floor_firmware.from_identity({'fmt': 1, 'ver': 2, 'blocks': [[380, 3250]], 'store': table})
        self.assertEqual(floor_firmware.store_status(floor), ('no-full', floor_firmware.STORE_NO_FULL))
        self.assertEqual(floor_firmware.lite_store_status(floor, 'original')[0], 'no-lite')



class FakeLive:
    """HX Edit's link (floor_store_live.LiveStore) as Put on block uses it. Its LIST shows exactly what the catalog says
    is on the Floor (each on-floor Lite record at its number): Put on block checks a fresh LIST before it sets a block
    (test_lite_store_safeguards.PutOnBlockListTests)."""
    installed = True
    offered = True
    listed = None
    listed_at = None

    def read_list(self, library, firmware, done=None):
        import time
        from floor_store_contract import VARIANTS
        self.listed = []
        for value in library.entries().values():
            for variant, record in (value.get('floorLite') or {}).items():
                if record.get('state') == 'on-floor':
                    kind, layers = VARIANTS[variant]
                    self.listed.append(SimpleNamespace(idx=record['idx'], cid=bytes.fromhex(record['cid']), kind=kind,
                                                       layers=layers, state='ok'))
        self.listed_at = time.monotonic()
        return None


class PutOnBlockTests(unittest.TestCase):
    """Gap 2: the Lite block's Load / Use inside HX Edit on a Lite-store Floor: the capture goes into the store (the
    live sender, waited for), then the block's model and Model knob go to its store number. Older Floors: the IR path."""

    def setUp(self):
        from nam_library import Library
        from test_lite_store_library import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)
        self.floor = full_less(((380, 3250), (768, 750)))
        self.said = []

    def hold(self, variant, idx, state='on-floor'):
        entries = self.library._read()
        entries[self.a].setdefault('floorLite', {})[variant] = {'state': state, 'idx': idx, 'cid': '00' * 16}
        self.library._write(entries)

    def put(self, live=None, variant='original', click=None, wait=5.0):
        import tone_preview
        return tone_preview.put_in_store(live, self.library, self.floor, self.a, variant,
                                         lambda words, busy=False: self.said.append(words), wait=wait, click=click)

    def test_a_capture_in_the_store_goes_on_the_block_at_once(self):
        self.hold('original', 7)
        clicks = []
        self.assertEqual(self.put(FakeLive(), click=lambda *a: clicks.append(a)), 7)
        self.assertEqual(clicks, [])

    def test_one_not_in_the_store_is_sent_first_and_waited_for(self):
        import threading
        from nam_library import store_key
        asked = []

        def click(live, library, key, action, floor, notice):
            asked.append((key, action))
            def work():
                self.hold('original', 12)
                notice('Model 12')
            thread = threading.Thread(target=work)
            thread.start()
            return thread
        self.assertEqual(self.put(FakeLive(), click=click), 12)
        self.assertEqual(asked, [(store_key(self.a, 'original'), 'send')])
        self.assertIn('Putting the A2 Lite version in the Floor’s capture store…', self.said)

    def test_a_send_that_did_not_arrive_leaves_the_block_alone(self):
        import threading
        def click(live, library, key, action, floor, notice):
            thread = threading.Thread(target=lambda: notice('Not sent through HX Edit: Floor busy. Click again to retry.'))
            thread.start()
            return thread
        self.assertIsNone(self.put(FakeLive(), click=click))
        self.assertEqual(self.said[-1], 'Not sent through HX Edit: Floor busy. Click again to retry.')
        gate = threading.Event()
        def slow(live, library, key, action, floor, notice):
            thread = threading.Thread(target=gate.wait)
            thread.start()
            return thread
        self.assertIsNone(self.put(FakeLive(), click=slow, wait=0.05))
        gate.set()
        self.assertIn('still going', self.said[-1])

    def test_without_the_live_link_nothing_is_queued_for_the_block(self):
        self.assertIsNone(self.put(None, click=lambda *a: self.fail('no send')))
        self.assertIn('needs HX Edit’s link', self.said[-1])
        self.assertEqual(self.library.floor_queue(), [])

    def test_a_variant_this_floor_cannot_play_is_refused_with_why(self):
        self.assertIsNone(self.put(FakeLive(), variant='light16', click=lambda *a: self.fail('no send')))
        self.assertEqual(self.said, ['This Floor firmware has no NAM Lite 16 block, so the Lite 16 version saves no DSP '
                                     'on it.'])

    def test_the_status_line(self):
        import tone_preview
        self.assertEqual(tone_preview.store_status_words('pedal', 'NAM Pedal', 9),
                         'The Pedal version is Model 9 in the Floor’s capture store; this NAM Pedal block plays it now. '
                         'Preset remains unsaved.')

    def test_install_local_takes_the_store_path_only_on_such_a_floor(self):
        preview = source('tone_preview.py')
        self.assertIn("            if floor_firmware.lite_store(self.floor):\n"
                      "                # (a Floor whose capture store holds its NAM Lite captures: the store number, never an IR slot)\n"
                      "                install_store(identity, capture_version or 'original', version)\n", preview)
        self.assertIn("result = self.command(session, 'use', **values)", preview)
        self.assertIn("if result.get('storeSlot') != number:", preview)
        self.assertIn("variant = value or self.library.default_version(identity)", preview)

    def test_the_block_is_set_by_the_edit_buffer_not_the_ir_popup(self):
        view = source('tone_view.js')
        self.assertIn("    if (request.store !== undefined) return installStore(request);", view)
        start = view.index('  function installStore(request) {')
        body = view[start:view.index('  function installPermanent(request) {')]
        # (a Pedal-only store takes the Pedal version too: test_lite_store_safeguards.PedalStoreTests)
        self.assertIn("if (!liteStore && !(pedalStore && request.version === 'pedal')) throw new Error(", body)
        self.assertIn("targetBinding.setModelCapture(editor, dsp, name, model, number);", body)
        self.assertIn("targetBinding.setIndex(editor, dsp, name, number);", body)
        self.assertIn("return {storeSlot: number};", body)
        for ir in ('importPreview', 'registerProfile', 'checkCaptureLater', 'setSlot('):
            self.assertNotIn(ir, body)
        # a Lite block there is a target by its store number (namView.modelSlot reads only an IR slot popup)
        self.assertIn("if (!Number.isInteger(slot) && liteStore) { slot = storeSlotOf(selectedController); storeTarget = slot !== null; }", view)
        self.assertIn("if (active.onPreviewSlot || active.storeTarget) { releaseTarget(); }", view)
        self.assertIn("const liteStore = profile.liteStore === true;", view)



STORE_VIEW = {'state': 'no-full', 'words': 'x', 'live': True, 'lite': {'state': 'ready', 'words': ''}, 'listRead': True,
              'nextFree': 7, 'variants': {'original': {'state': 'ready', 'words': ''},
                                          'light16': {'state': 'no-block', 'words': 'This Floor firmware has no NAM Lite 16 block.'},
                                          'light14': {'state': 'no-block', 'words': 'This Floor firmware has no NAM Lite 14 block.'},
                                          'pedal': {'state': 'ready', 'words': ''}}}


class LibraryCardTests(unittest.TestCase):
    """Gap 1: the library card window and the NAM tab (NamLibrary.cs): one Put on Floor with the version chosen and its
    store number, as the Workbench library has it, on a Lite-store Floor; the old two actions everywhere else."""

    def setUp(self):
        from nam_library import Library
        from test_lite_store_library import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)
        entries = self.library._read()
        entries[self.a]['floorLite'] = {'original': {'state': 'on-floor', 'idx': 12, 'cid': '00' * 16}}
        self.library._write(entries)

    def test_the_cards_store_view(self):
        import tone_preview
        full_only = SimpleNamespace(source='floor', store=SimpleNamespace(kinds=(1,), lite=False, lo=1, hi=128), store_update=None,
                              full=True, engine=True)
        self.assertEqual(tone_preview.card_floor_store(full_only, None, []), {'state': 'ready', 'words': '', 'shown': True})
        floor = full_less(((380, 3250), (768, 750)))
        view = tone_preview.card_floor_store(floor, FakeLive(), None)
        self.assertIs(view['shown'], True)                                  # (a Floor that reports a store table)
        self.assertEqual(view['variants']['pedal'], {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMPedal']})
        self.assertEqual(view['lite'], {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMLite']})  # (tone_card / tone_side)
        self.assertNotIn('nextFree', view)                                  # (the LIST not read: nothing claimed)
        listed = [SimpleNamespace(idx=n) for n in (1, 2, 4)]
        view = tone_preview.card_floor_store(floor, None, listed)
        self.assertEqual((view['nextFree'], view['listRead']), (3, True))
        view = tone_preview.card_floor_store(floor, None, [SimpleNamespace(idx=n) for n in range(1, 129)])
        self.assertIsNone(view['nextFree'])

    def test_the_sidebar_rows_get_the_version_menu_only_on_such_a_floor(self):
        from nam_sidebar import sidebar_rows
        self.assertNotIn('storeVariants', sidebar_rows(self.library, can_load=True)[0])
        row = sidebar_rows(self.library, can_load=True, store=STORE_VIEW)[0]
        self.assertEqual(row['storeVariants'], [
            {'key': 'original', 'label': 'A2 Lite · Model 12', 'enabled': True, 'why': ''},
            {'key': 'light16', 'label': 'Lite 16 · → Model 7', 'enabled': False,
             'why': 'This capture has no Lite 16 version yet (Versions: make one).'},
            {'key': 'light14', 'label': 'Lite 14 · → Model 7', 'enabled': False,
             'why': 'This capture has no Lite 14 version yet (Versions: make one).'},
            {'key': 'pedal', 'label': 'Pedal · → Model 7', 'enabled': False,
             'why': 'This capture has no Pedal version yet (Versions: make one).'}])

    def test_the_sidebar_names_a_store_builds_versions_by_their_blocks(self):
        from nam_sidebar import sidebar_rows
        entries = self.library._read()
        entries[self.a]['versions'] = {'light16': {'quality': 'same'}, 'light14': {'quality': 'same'}}
        self.library._write(entries)
        self.assertEqual([v['label'] for v in sidebar_rows(self.library, can_load=True)[0]['versions']], ['Lighter', 'Light'])
        row = sidebar_rows(self.library, can_load=True, store=STORE_VIEW)[0]
        self.assertEqual([v['label'] for v in row['versions']], ['Lite 14', 'Lite 16'])
        for words in (row['storeVariants'][0]['label'], row['storeVariants'][1]['label']):
            self.assertNotIn('Light', words)

    def test_store_build_pages_name_the_blocks_not_light(self):
        self.assertIn("lite ? 'Put on Floor · A2 Lite'", source('tone_side.html'))
        self.assertIn("A Lite 16 or Lite 14 version also plays in a larger NAM Lite block", source('library_card.html'))
        self.assertIn("const LITE_DROP_NAMES = {original: 'A2 Lite', light16: 'Lite 16', light14: 'Lite 14', pedal: 'Pedal'}", source('nam_view.js'))
        self.assertIn("liteSlotPage() ? 'Make another version of", source('workbench.html'))

    def test_the_sidebar_sends_the_version_chosen(self):
        from threading import Event
        from nam_sidebar import NamSidebar
        handled, sent = [], []

        class Script:
            def post(self, value):
                pass
        bridge = NamSidebar(Script(), self.library, Event(), action_handler=lambda *a: handled.append(a),
                            process_factory=lambda *a, **k: self.fail('no helper'), store_view=lambda: STORE_VIEW)
        try:
            bridge.send = lambda message: sent.append(message) or True
            bridge.layout = {'visible': True, 'targetReady': True}
            self.assertEqual(bridge._state()['rows'][0]['storeVariants'][0]['key'], 'original')
            bridge._handle_action({'type': 'action', 'action': 'load', 'contentId': self.a, 'variant': 'light12'})
            self.assertEqual((handled, sent[-1]['error']), ([], 'Unknown version.'))
            self.assertFalse(bridge.operation_busy)
            bridge._handle_action({'type': 'action', 'action': 'load', 'contentId': self.a, 'variant': 'pedal'})
            self.assertEqual(handled, [('load', self.a, 'pedal')])
        finally:
            bridge.close()
        launcher, js = source('start-hx-edit-nam.pyw'), source('nam_sidebar.js')
        self.assertIn("**({'variant': variant} if variant else {})}})", launcher)
        self.assertIn("const version=/^(original|light16|light14|pedal)$/.test(value.variant||'')?':'+value.variant:'';", js)

    def test_the_card_routes_the_version_to_the_store(self):
        preview = source('tone_preview.py')
        self.assertIn("                                identity = nam_library.store_key(identity, value)\n", preview)
        self.assertIn("floor_store=card_floor_store(self.floor, self.live_store, self.store_listing(), self.library),", preview)
        self.assertIn("render_library(entries, self.library.view_state(), self.library.pictures, lite_store=True),", preview)
        card = source('library_card.html')
        self.assertIn("if (variant !== 'full' && canInstall) host?.postMessage('load:' + selected + ':' + variant);", card)
        self.assertIn("else host?.postMessage('storeSend:' + selected + (variant === 'full' ? '' : ':' + variant));", card)
        self.assertIn("if (variant && variant !== 'full') host?.postMessage('storeRemove:' + selected + ':' + variant);", card)
        self.assertIn("q('#install').hidden = lite;", card)
        self.assertIn("q('#storeSend').hidden = remove.hidden = q('#storeRule').hidden = lite || !storeShown();", card)
        # every old label and id stays (the old two actions on every other Floor; the store's two only on a Floor with a
        # store, floorStore.shown: hidden until then)
        for words in ('<button id="install" disabled>Load on Floor</button>',
                      '<button id="storeSend" hidden disabled>Put on Floor as Full (store slot)</button>',
                      '<button id="storeRemove" hidden disabled>Remove Full from Floor</button>'):
            self.assertIn(words, card)
        new = card[card.index('const STORE_VARIANTS'):card.index("q('#storePut').onclick")]
        self.assertNotIn('$', new)                                          # (the page is a string.Template)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_cards_versions_and_numbers(self):
        card = source('library_card.html')
        piece = card[card.index('  const STORE_VARIANTS'):card.index('  function renderLiteStore(capture) {')]

        def facts(store, capture):
            body = (f'let floorStore = {json.dumps(store)};\n' + piece +
                    f'\nprocess.stdout.write(JSON.stringify(storeVariantFacts({json.dumps(capture)}).map(f => [f.key, f.lands, f.has, f.ready, f.why])));')
            return run_node(body)
        capture = {'id': 'x', 'versions': [{'key': 'pedal'}], 'floorStore': None,
                   'floorLite': {'original': {'state': 'on-floor', 'idx': 12}}}
        found = facts(STORE_VIEW, capture)
        self.assertEqual(found[0], ['original', 'Model 12', True, True, ''])
        self.assertEqual(found[1][:3], ['light16', '→ Model 7', False])
        self.assertEqual(found[3], ['pedal', '→ Model 7', True, True, ''])
        self.assertEqual(found[4], ['full', '→ Model 7', True, False, 'x'])  # (no Full block: greyed with why)
        unread = {k: v for k, v in STORE_VIEW.items() if k not in ('nextFree', 'listRead')}
        self.assertEqual(facts(unread, capture)[3][1], '→ first free Model')

    def test_the_nam_tab_offers_one_put_on_floor_and_its_menu(self):
        cs = source('NamLibrary.cs')
        self.assertIn('public const string StoreLoadLabel="Put on Floor";', cs)
        self.assertIn('output.WriteLine(json.Serialize(new{type="action",action="load",contentId=TextOf(row,"contentId"),variant=key}));', cs)
        self.assertIn('public const string LiteLoadLabel="Put on Floor as Lite", LiteUseLabel="Use as Lite (IR slot)";', cs)
        import hashlib
        stamp = (ROOT / 'NamLibrary.exe.sha256').read_text(encoding='ascii').strip()
        # (the stamp is of the source as a Windows checkout has it, CR LF; a macOS or Linux checkout has LF, so the
        # line ends are made CR LF before hashing, as tests/test_windows_untouched.py normalises them)
        text = (ROOT / 'NamLibrary.cs').read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        self.assertEqual(stamp, hashlib.sha256(text).hexdigest())



TONE_OFFER = {'state': 'no-full', 'words': 'No Full block.', 'live': True, 'lite': {'state': 'ready', 'words': ''},
              'nextFree': 5, 'listRead': True,
              'variants': {'original': {'state': 'ready', 'words': ''}, 'light16': {'state': 'ready', 'words': ''},
                           'light14': {'state': 'no-block', 'words': 'This Floor firmware has no NAM Lite 14 block.'},
                           'pedal': {'state': 'ready', 'words': ''}}}


class ToneThousandTests(unittest.TestCase):
    """Gap 6: TONE3000's Put on Floor (the Workbench tray, the popped-out side panel, the window's card) offers every
    version (Lite / Light 16 / Lighter 14 / Pedal / Full) with its number, as the library card and side panel do."""

    def helper(self, page):
        text = source(page)
        start = text.index('const TONE_PUT = ')
        return text[start:text.index('\n}\n', text.index('function tonePutChoices', start)) + 3]

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_every_version_with_its_number_and_why(self):
        for page in ('workbench.html', 'tone_card.html'):      # (the side panel: the tray's buttons, test_store_version_names)
            body = self.helper(page) + (f'\nprocess.stdout.write(JSON.stringify([tonePutChoices({json.dumps(TONE_OFFER)}, []), '
                                        f'tonePutChoices({json.dumps(TONE_OFFER)}, ["light16", "light14", "pedal"]), '
                                        'tonePutChoices({state: "ready", words: "", lite: {state: "ready", words: ""}}, [])]));')
            fresh, kept, old = run_node(body)
            self.assertEqual([(c['key'], c['label'], c['ok']) for c in fresh],
                             [('original', 'A2 Lite · → Model 5', True), ('light16', 'Lite 16 · → Model 5', False),
                              ('light14', 'Lite 14 · → Model 5', False), ('pedal', 'Pedal · → Model 5', False),
                              ('full', 'Full · → Model 5', False)], page)
            self.assertIn('no Lite 16 version yet', fresh[1]['why'])
            self.assertEqual(fresh[4]['why'], 'No Full block.')
            self.assertEqual([c['ok'] for c in kept], [True, True, False, True, False])
            self.assertEqual(kept[2]['why'], 'This Floor firmware has no NAM Lite 14 block.')
            self.assertEqual([(c['label'], c['ok']) for c in old][:1], [('A2 Lite', True)])   # (an offer of the first pass)

    def test_the_pages_send_the_version_chosen(self):
        # (the Workbench's tray: one button a version, as the library's rows: test_store_version_names)
        self.assertIn("put.onclick = () => ask('tray', {do: 'put', trial: t.trial, variant: b.key});", source('workbench.html'))
        self.assertIn("put.onclick = () => say('put:' + t.trial + ':' + b.key);", source('tone_side.html'))
        card = source('tone_card.html')
        self.assertIn("save.onclick = () => host.postMessage('put:' + trial + ':' + pick.value);", card)
        start = card.index('const TONE_PUT = ')
        self.assertNotIn('$', card[start:card.index('</script>', start)])      # (the card is a string.Template)
        launcher = source('start-hx-edit-nam.pyw')
        self.assertIn("""preview.tone_action(f"put:{trial}:{value['variant']}")""", launcher)
        preview = source('tone_preview.py')
        self.assertIn("re.fullmatch(r'put:\\d{1,6}:(light16|light14|pedal|full)', action)", preview)
        self.assertIn("and argument.partition(':')[2] in TONE_PUT_VARIANTS):", preview)
        # every other Floor: the old buttons and their words
        self.assertIn("'Put on Floor as Full (store slot)'", source('tone_side.html'))
        self.assertIn('Save + Put on Floor as Lite (IR slot)', card)

    def test_the_offer_carries_every_version(self):
        import tone_preview
        preview = tone_preview.TonePreview.__new__(tone_preview.TonePreview)
        preview.floor, preview.live_store = full_less(((380, 3250), (768, 750))), None
        preview.store_listing = lambda: [SimpleNamespace(idx=1)]
        offer = preview.full_offer()
        self.assertEqual((offer['state'], offer['lite']['state'], offer['nextFree']), ('no-full', 'ready', 2))
        self.assertEqual(set(offer['variants']), {'original', 'light16', 'light14', 'pedal'})
        preview.floor = SimpleNamespace(source='floor', store=None, store_update=None)
        self.assertIs(offer['shown'], True)
        self.assertEqual(preview.full_offer(), {'state': 'no-store', 'words': 'This Floor firmware has no capture store.',
                                                'live': False, 'shown': False})

    def test_kept_versions(self):
        import tone_preview
        from nam_library import Library
        from test_lite_store_library import add
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a = add(library, 1)
            self.assertEqual(tone_preview.kept_versions(library, {'id': a}), [])
            entries = library._read()
            entries[a]['versions'] = {'pedal': {}, 'light16': {}, 'odd': {}}
            library._write(entries)
            self.assertEqual(tone_preview.kept_versions(library, {'id': a}), ['light16', 'pedal'])
            self.assertEqual(tone_preview.kept_versions(None, {'id': a}), [])
            self.assertEqual(tone_preview.kept_versions(library, {'path': str(Path(folder, 'gone.nam'))}), [])


class ToneBrowserTests(unittest.TestCase):
    """Gap 7: the TONE3000 window (tone_browser.cs) lets the side panel's put:<trial>:<version> through; compiled
    offline with the project's own compiler and WebView2 SDK (skips without them, as its other compile tests do)."""

    def test_the_window_lets_every_version_through(self):
        import os
        cs = source('tone_browser.cs')
        self.assertIn(r'Regex.IsMatch(action, @"^put:\d{1,6}:(original|light16|light14|pedal|full)$")', cs)
        self.assertIn(r'keep:\d{1,6}|full:\d{1,6}|save:', cs)
        compiler = Path(os.environ.get('WINDIR', r'C:\Windows'), 'Microsoft.NET/Framework/v4.0.30319/csc.exe')
        import tone_browser
        sdk = ROOT / 'build' / f'tone-browser-{tone_browser.SDK_VERSION}'
        assemblies = [sdk / f'Microsoft.Web.WebView2.{name}.dll' for name in ('Core', 'WinForms')]
        if os.name != 'nt' or not compiler.is_file() or not all(path.is_file() for path in assemblies):
            self.skipTest('Local C# compiler/WebView2 SDK unavailable; no download')
        harness = r"""
using System;
class SideActionChecks {
    static void Main() {
        foreach (var ok in new[]{"put:12:original", "put:12:light16", "put:3:light14", "put:3:pedal", "put:3:full", "keep:4", "full:4", "end"})
            if (!ToneBrowser.IsSideAction(ok)) throw new Exception("refused " + ok);
        foreach (var bad in new[]{"put:12:light12", "put:x:original", "put:12:original:1", "put:1234567:pedal", "load:1"})
            if (ToneBrowser.IsSideAction(bad)) throw new Exception("let through " + bad);
        Console.WriteLine("side actions passed");
    }
}
"""
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / 'checks.cs').write_text(harness, encoding='utf-8')
            for assembly in assemblies:
                shutil.copy2(assembly, folder / assembly.name)
            exe = folder / 'checks.exe'
            references = ['System.Windows.Forms.dll', 'System.Drawing.dll', 'System.Web.Extensions.dll', *map(str, assemblies)]
            built = subprocess.run([str(compiler), '/nologo', '/target:exe', '/platform:x86', '/codepage:65001',
                                    '/main:SideActionChecks', f'/out:{exe}', *(f'/reference:{r}' for r in references),
                                    str(ROOT / 'tone_browser.cs'), str(folder / 'checks.cs')],
                                   capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout[-2000:])
            ran = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn('side actions passed', ran.stdout)



class IrListTests(unittest.TestCase):
    """Gap 3: the Floor slots view on a Lite-store Floor lists the User IR slots as IRs: a NAM payload in one is an old
    Lite capture to migrate (not a capture), and a NAM block's Model (a store number) is no IR slot of "This preset"."""

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_old_lite_captures_and_the_slots_this_preset_uses(self):
        layout = source('workbench_layout.js')
        rows = [{'slot': 3, 'name': 'Deluxe', 'kind': 'capture'}, {'slot': 9, 'name': 'Cab IR', 'kind': 'ir'}]
        blocks = [{'slot': 3, 'nam': True}, {'slot': 9, 'nam': False}, {'slot': None, 'nam': False}]
        body = (layout + f'\nprocess.stdout.write(JSON.stringify([workbenchLiteSlots({json.dumps(rows)}, {json.dumps(blocks)}, true), '
                f'workbenchLiteSlots({json.dumps(rows)}, {json.dumps(blocks)}, false), module.exports.workbenchLiteSlots === workbenchLiteSlots]));')
        lite, full_only, exported = run_node(body)
        self.assertEqual(lite['rows'], [{**rows[0], 'old': True}, rows[1]])
        self.assertEqual(lite['here'], [9])                                   # (the NAM block's 3 is a store number)
        self.assertEqual(full_only, {'rows': rows, 'here': [3, 9]})                 # every other Floor: as before
        self.assertTrue(exported)

    def test_the_page_says_old_lite_capture_and_migrate(self):
        page = source('workbench.html')
        self.assertIn("const OLD_LITE = 'Old Lite capture \\u00b7 migrate';", page)
        self.assertIn("if (row.old) { kind.replaceChildren(dot, OLD_LITE); kind.title = OLD_LITE_WHY;", page)
        self.assertIn("fr(liteSlotPage() ? 'Old Lite captures' : 'Captures',", page)
        self.assertIn("const liteSlots = workbenchLiteSlots(rows, (state.blocks || []).map(b => ({slot: b.slot, nam: isNam(b)})), liteSlotPage());", page)
        self.assertNotIn('floor_lite_migration', page)                  # (no command-line tool in the page's words)



class PresetIrSlotsTests(unittest.TestCase):
    """Gap 4: on a Lite-store Floor a Lite block's Model N is store number N, not User IR slot N: the preset's IR slots
    (presetIrSlots: the Clear protection, the record of opened presets, a slot's users) leave Lite blocks out, so Clear
    never refuses a migrated IR slot because a loaded preset's Lite block has that number."""

    TREE = {'global': {'@model': '@global'}, 'globalNodes': {},
            'dsp0': {'block0': {'@model': 'HD2_AmpNAMLite', 'Index': 12}, 'block1': {'@model': 'HD2_ImpulseResponse1024', 'Index': 5}},
            'dsp1': {}}

    def slots(self, ir_parameters, lite):
        view = source('nam_view.js')
        piece = view[view.index('function presetIrSlots(tree, irParameters) {'):view.index('// The IR slots a preset uses, for the record')]
        lite_piece = view[view.index('const LITE_STORE_MODELS'):view.index('function installNamView(')]
        body = (piece + lite_piece + f'\nconst params = liteStoreIrParameters({json.dumps(ir_parameters)}, {json.dumps(lite)});'
                f'\nconst found = presetIrSlots({json.dumps(self.TREE)}, params);'
                '\nprocess.stdout.write(JSON.stringify(found.slots ? [...found.slots].sort((a, b) => a - b) : found));')
        return run_node(body)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_a_lite_blocks_model_is_no_ir_slot_there(self):
        stock = {'HD2_AmpNAMLite': ['Index'], 'HD2_ImpulseResponse1024': ['Index']}
        self.assertEqual(self.slots(stock, False), [5, 12])                  # every other Floor: as before
        self.assertEqual(self.slots(stock, True), [5])                        # the IR block's slot only

    def test_the_view_applies_it_from_the_start(self):
        view = source('nam_view.js')
        self.assertIn("  irParameters = liteStoreIrParameters(irParameters, profile.liteStore);\n", view)
        self.assertIn("const LITE_STORE_MODELS = ['HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'];", view)

    def test_the_lite_store_catalog_already_lists_no_ir_parameter_for_lite_blocks(self):
        from test_floor_full_catalog import BASE, patched
        if not BASE:
            self.skipTest('needs the HX Edit 3.82 catalog files')
        from nam_catalog import ir_parameters
        for lite, expected in ((False, ['Index']), (True, [])):
            temp, res = patched(pedal=True, lite16_load=28.0, lite_store=lite)
            self.addCleanup(temp.cleanup)
            found = ir_parameters(res)
            for symbol in ('HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMPedal'):
                self.assertEqual(found[symbol], expected, (symbol, lite))
            self.assertEqual(found['HD2_ImpulseResponse1024'], ['Index'])

    def test_the_workbench_clear_is_not_held_back_by_a_lite_blocks_model(self):
        import workbench
        view = workbench.WorkbenchView.__new__(workbench.WorkbenchView)
        view.state = {'captures': [{'slot': 21}], 'irs': [{'slot': 5}],
                      'blocks': [{'dsp': 0, 'id': 'block0', 'model': 'HD2_AmpNAMLite', 'slot': 21},
                                 {'dsp': 0, 'id': 'block1', 'model': 'HD2_ImpulseResponse1024', 'slot': 5}]}
        self.addCleanup(focus_view.set_store_captures, False)
        self.assertIsNone(view.checked_clear({'slots': [21]}))                # a store for the Full only: the Lite block plays IR slot 21
        focus_view.set_store_captures(True)
        # (an old IR-slot Lite is cleared only when the store's last LIST shows it at its number:
        # test_lite_store_safeguards.ClearOldLiteTests. Here it does: the block's Model 21 does not hold it back.)
        view.library = {'storeSlots': {'lite': True, 'oldInStore': [21]}}
        self.assertEqual(view.checked_clear({'slots': [21]}), {'action': 'clear', 'slots': [21]})
        self.assertIsNone(view.checked_clear({'slots': [5]}))                 # an IR block's slot still counts



class PreviewTests(unittest.TestCase):
    """Gap 8: previews stay in User IR 128 (no new firmware op is invented). On a Lite-store Floor the Lite blocks do not
    read IR slots, so a preview there would be silent: it is not offered yet (TONE3000's Select Tone keeps the tone in
    the NAM library instead, test_tone_store_keep), the script's backstop says so calmly, and the library card's Preview
    is greyed out. Every other Floor: previews as before. (A preview from the store would need firmware support that is
    not there.)"""

    def test_a_preview_on_a_store_number_block_is_refused_with_why(self):
        view = source('tone_view.js')
        self.assertIn("if (request.action === 'audition' && active.storeTarget) {", view)
        # (a Lite store's blocks, and a Pedal-only store's NAM Pedal block: words that fit both)
        self.assertIn("throw new Error('Preview on this Floor comes later: this block plays from the Floor’s capture store, "
                      "not from User IR 128. Put the capture on the Floor from the NAM library.');", view)
        self.assertNotIn('would be silent. Put it on the Floor', view)      # (no red text sending to a missing button)
        # (the IR 128 path itself is untouched: it is still the preview slot everywhere else)
        self.assertIn("const transfer = namView.importPreview(request.file, slot, true);", view)

    def test_the_cards_preview_is_greyed_out_there_only(self):
        card = source('library_card.html')
        self.assertIn("if (floorStore.lite) { audition.disabled = true; audition.title = PREVIEW_NOT_ON_STORE; } else audition.title = '';", card)
        start = card.index('const PREVIEW_NOT_ON_STORE')
        self.assertNotIn('$', card[start:card.index('\n', start)])


if __name__ == '__main__':
    unittest.main()
