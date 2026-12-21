"""Which NAM block plays a store capture: the editor follows floor_store_contract.BLOCK_VARIANTS (a NAM Lite n block
plays any capture of at most n layers, so NAM A2 Lite also plays Light 16 and Lighter 14 captures, and NAM Lite 16
plays Lighter 14 ones). A version is offered on a Floor whose store takes its kind when the build has the version's own
block (a Light 16 / Lighter 14 version saves DSP only on NAM Lite 16 / 14); Put on block, the Workbench and a drag from
HX Edit's list keep the selected block when it plays the version, else use the smallest block that does.
Lite-only builds list NAM A2 Lite (380) only; F builds 380 and the Full; Pedal builds 380, NAM Pedal (768), NAM Lite 16
(516) and 14 (572). Offline: no device, no HX Edit; page scripts run in node."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_firmware  # noqa: E402
import floor_lite_migration as mig  # noqa: E402
from floor_store_contract import BLOCK_VARIANTS  # noqa: E402

from test_lite_store_library import payload  # noqa: E402

NODE = shutil.which('node')
A2LITE, LITE16, LITE14, PEDAL = 'HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'
TABLE = {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'put_max': 960, 'layout': 1, 'vmap': 2}


def floor(blocks, kinds=(1, 2, 3)):
    """A builder build's 0x4f answer: its blocks and a store table with the kinds marker, layout and value map."""
    return floor_firmware.from_identity({'fmt': 1, 'ver': 2, 'feat': ['store', 'store_emmc'],
                                         'blocks': [list(b) for b in blocks], 'store': {**TABLE, 'kinds': list(kinds)}})


LITE_ONLY = ((380, 3250),)
P_BUILD = ((380, 3250), (768, 750), (516, 2800), (572, 2500))
F_BUILD = ((380, 3250), (383, 100), (517, 7500))


def source(name):
    return (ROOT / name).read_text(encoding='utf-8')


class ReadyTests(unittest.TestCase):
    def test_a_lighter_14_capture_on_a_pedal_builds_lite_16_block_is_ready(self):
        p = floor(P_BUILD)
        self.assertEqual(floor_firmware.lite_store_status(p, 'light14', block=LITE16), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(p, 'light14', block=A2LITE), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(p, 'light16', block=A2LITE), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(p, 'light14'), ('ready', ''))

    def test_a_block_plays_only_captures_of_at_most_its_layers(self):
        p = floor(P_BUILD)
        self.assertEqual(floor_firmware.lite_store_status(p, 'light16', block=LITE14),
                         ('no-block', 'A NAM Lite 14 block does not play the Lite 16 version.'))
        self.assertEqual(floor_firmware.lite_store_status(p, 'original', block=LITE16),
                         ('no-block', 'A NAM Lite 16 block does not play the original.'))
        self.assertEqual(floor_firmware.lite_store_status(p, 'pedal', block=A2LITE),
                         ('no-block', 'A NAM A2 Lite block does not play the Pedal version.'))

    def test_a_pedal_on_a_lite_only_build_is_no_block(self):
        lite = floor(LITE_ONLY)
        self.assertEqual(floor_firmware.lite_store_status(lite, 'pedal'),
                         ('no-block', 'This Floor firmware has no NAM Pedal block.'))
        self.assertEqual(floor_firmware.lite_store_status(lite, 'pedal', block=PEDAL),
                         ('no-block', 'This Floor firmware has no NAM Pedal block.'))

    def test_light_and_lighter_versions_are_not_offered_without_their_own_block(self):
        # (they save no DSP on NAM A2 Lite, the only Lite block of Lite-only and F builds)
        for blocks in (LITE_ONLY, F_BUILD):
            build = floor(blocks)
            self.assertEqual(floor_firmware.lite_store_status(build, 'original'), ('ready', ''))
            self.assertEqual(floor_firmware.lite_store_status(build, 'light16'),
                             ('no-block', 'This Floor firmware has no NAM Lite 16 block, so the Lite 16 version saves '
                                          'no DSP on it.'))
            self.assertEqual(floor_firmware.lite_store_status(build, 'light14'),
                             ('no-block', 'This Floor firmware has no NAM Lite 14 block, so the Lite 14 version saves '
                                          'no DSP on it.'))
            self.assertEqual(floor_firmware.lite_store_status(build, 'light14', block=A2LITE)[0], 'no-block')

    def test_the_blocks_that_play_each_version_smallest_first(self):
        p, lite = floor(P_BUILD), floor(LITE_ONLY)
        self.assertEqual(floor_firmware.store_blocks(p, 'light14'), (LITE14, LITE16, A2LITE))
        self.assertEqual(floor_firmware.store_blocks(p, 'light16'), (LITE16, A2LITE))
        self.assertEqual(floor_firmware.store_blocks(p, 'original'), (A2LITE,))
        self.assertEqual(floor_firmware.store_blocks(p, 'pedal'), (PEDAL,))
        self.assertEqual(floor_firmware.store_blocks(lite, 'light14'), ())
        self.assertEqual(floor_firmware.store_blocks(lite, 'original'), (A2LITE,))
        self.assertEqual(floor_firmware.store_blocks(lite, 'pedal'), ())
        for variant in ('original', 'light16', 'light14', 'pedal'):     # (each one a block BLOCK_VARIANTS says plays it)
            self.assertTrue(all(variant in BLOCK_VARIANTS[b] for b in floor_firmware.store_blocks(p, variant)))


class TargetBlockTests(unittest.TestCase):
    """Put on block's target (floor_firmware.store_block): the selected block when the build has it and it plays the
    version (its Model only changes, its knobs stay), else the smallest block the build has that plays it."""

    def test_the_selected_block_is_kept_when_it_plays_the_version(self):
        p = floor(P_BUILD)
        self.assertEqual(floor_firmware.store_block(p, 'light14', LITE16), LITE16)
        self.assertEqual(floor_firmware.store_block(p, 'light14', A2LITE), A2LITE)
        self.assertEqual(floor_firmware.store_block(p, 'light16', A2LITE), A2LITE)

    def test_else_the_smallest_block_that_plays_it(self):
        p = floor(P_BUILD)
        self.assertEqual(floor_firmware.store_block(p, 'light14', PEDAL), LITE14)
        self.assertEqual(floor_firmware.store_block(p, 'light14', None), LITE14)
        self.assertEqual(floor_firmware.store_block(p, 'light16', LITE14), LITE16)
        self.assertEqual(floor_firmware.store_block(p, 'original', LITE16), A2LITE)
        self.assertEqual(floor_firmware.store_block(p, 'pedal', A2LITE), PEDAL)
        partial = floor(((380, 3250), (516, 2800)))                     # (no NAM Lite 14 block: not offered)
        self.assertEqual(floor_firmware.store_block(partial, 'light16', None), LITE16)
        self.assertIsNone(floor_firmware.store_block(partial, 'light14', LITE16))

    def test_a_block_the_build_lacks_is_never_the_target(self):
        lite = floor(LITE_ONLY)
        self.assertIsNone(floor_firmware.store_block(lite, 'light14', A2LITE))
        self.assertIsNone(floor_firmware.store_block(lite, 'light16', None))
        self.assertIsNone(floor_firmware.store_block(lite, 'pedal', PEDAL))
        self.assertEqual(floor_firmware.store_block(lite, 'original', LITE16), A2LITE)

    def test_put_on_block_sends_the_chosen_block_and_names_it(self):
        preview = source('tone_preview.py')
        self.assertIn("model = floor_firmware.store_block(self.floor, variant, self.navigation_state.get('blockModel'))",
                      preview)
        self.assertIn("values = dict(identity=identity, targetVersion=version, store=number, model=model)", preview)
        self.assertIn("status(store_status_words(variant, floor_firmware.BLOCK_NAMES[model], number))", preview)

    def test_a_light_version_kept_on_a2_lite_says_its_own_block_saves_dsp(self):
        import tone_preview
        self.assertEqual(tone_preview.store_status_words('light16', 'NAM A2 Lite', 5),
                         'The Lite 16 version is Model 5 in the Floor’s capture store; this NAM A2 Lite block plays it now. '
                         'The block stays NAM A2 Lite: a NAM Lite 16 block plays it with less DSP. Preset remains unsaved.')
        self.assertIn('a NAM Lite 14 block plays it with less DSP',
                      tone_preview.store_status_words('light14', 'NAM Lite 16', 6))
        self.assertEqual(tone_preview.store_status_words('light14', 'NAM Lite 14', 6),
                         'The Lite 14 version is Model 6 in the Floor’s capture store; this NAM Lite 14 block plays it '
                         'now. Preset remains unsaved.')
        self.assertNotIn('less DSP', tone_preview.store_status_words('original', 'NAM A2 Lite', 1))

    def test_the_versions_list_goes_by_the_store_on_a_store_floor(self):
        preview = source('tone_preview.py')
        start = preview.index("command == 'useVersion'")
        body = preview[start:preview.index("command == 'floorRemove'", start)]
        self.assertIn("elif floor_firmware.store_variant(self.floor, value):", body)
        self.assertLess(body.index('store_variant'), body.index("value == 'pedal' and not self.pedal_block"))


class NoFullWordsTests(unittest.TestCase):
    """A store build without the NAM Full block names the blocks that do play from its store, and only those."""
    HEAD = 'This Floor firmware has no NAM Full block, so Full captures cannot play from its store. '

    def test_a_lite_only_build(self):
        self.assertEqual(floor_firmware.store_status(floor(LITE_ONLY)),
                         ('no-full', self.HEAD + 'Its NAM A2 Lite block plays from it.'))

    def test_a_pedal_build(self):
        self.assertEqual(floor_firmware.store_status(floor(P_BUILD)),
                         ('no-full', self.HEAD + 'Its NAM A2 Lite, NAM Lite 16, NAM Lite 14 and NAM Pedal blocks play '
                                                 'from it.'))

    def test_only_blocks_whose_kind_the_store_takes(self):
        self.assertEqual(floor_firmware.store_status(floor(P_BUILD, kinds=(1, 2)))[1],
                         self.HEAD + 'Its NAM A2 Lite, NAM Lite 16 and NAM Lite 14 blocks play from it.')
        self.assertEqual(floor_firmware.store_status(floor(P_BUILD, kinds=(1, 3)))[1],
                         self.HEAD + 'Its NAM Pedal block plays from it.')

    def test_a_full_build_is_ready(self):
        self.assertEqual(floor_firmware.store_status(floor(F_BUILD)), ('ready', ''))


class CardTests(unittest.TestCase):
    def test_the_card_lists_the_blocks_each_version_plays_in(self):
        import tone_preview
        view = tone_preview.card_floor_store(floor(P_BUILD))
        self.assertEqual(view['variants']['light14']['blocks'], [LITE14, LITE16, A2LITE])
        self.assertEqual(view['variants']['pedal']['blocks'], [PEDAL])
        view = tone_preview.card_floor_store(floor(LITE_ONLY))
        self.assertEqual(view['variants']['light16']['blocks'], [])
        self.assertEqual(view['variants']['light16']['state'], 'no-block')
        self.assertEqual(view['variants']['pedal']['blocks'], [])

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_card_names_those_blocks(self):
        card = source('library_card.html')
        end = card.index('\n  }\n', card.index('  function storeBlockWords(')) + 4
        piece = card[card.index('  const STORE_BLOCKS'):end]
        store = {'variants': {'light14': {'state': 'ready', 'words': '', 'blocks': [LITE14, LITE16, A2LITE]},
                              'light16': {'state': 'ready', 'words': '', 'blocks': [LITE16, A2LITE]}}}

        def words(key, model):
            body = (f'let floorStore = {json.dumps(store)}, blockModel = {json.dumps(model)};\n' + piece +
                    f'\nprocess.stdout.write(JSON.stringify([storeBlockWords({json.dumps(key)}, false), '
                    f'storeBlockWords({json.dumps(key)}, true)]));')
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder, 'piece.cjs')
                path.write_text(body, encoding='utf-8')
                run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
            if run.returncode:
                raise AssertionError(run.stderr)
            return json.loads(run.stdout)
        self.assertEqual(words('light14', LITE16), ['NAM Lite 14, NAM Lite 16 or NAM A2 Lite', 'NAM Lite 16'])
        self.assertEqual(words('light14', PEDAL), ['NAM Lite 14, NAM Lite 16 or NAM A2 Lite', 'NAM Lite 14'])
        self.assertEqual(words('light16', None), ['NAM Lite 16 or NAM A2 Lite', 'NAM Lite 16'])
        self.assertEqual(words('light16', A2LITE), ['NAM Lite 16 or NAM A2 Lite', 'NAM A2 Lite'])
        self.assertEqual(words('full', None), ['NAM Full', 'NAM Full'])       # (no blocks listed: its own block)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_versions_list_goes_by_the_store_on_a_store_floor(self):
        card = source('library_card.html')
        piece = card[card.index('  function notYet(key) {'):card.index('  function effectiveDefault(')]
        import tone_preview
        lite_only = tone_preview.card_floor_store(floor(LITE_ONLY))

        def why(store):
            body = (f'let floorStore = {json.dumps(store)}, pedalBlock = false, lite16Block = false, lite14Block = false;\n'
                    + piece + '\nprocess.stdout.write(JSON.stringify(["original", "light16", "light14", "pedal"].map(notYet)));')
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder, 'piece.cjs')
                path.write_text(body, encoding='utf-8')
                run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
            if run.returncode:
                raise AssertionError(run.stderr)
            return json.loads(run.stdout)
        self.assertEqual(why(lite_only), ['', floor_firmware.STORE_NO_BLOCK['light16'], floor_firmware.STORE_NO_BLOCK['light14'],
                                          'This Floor firmware has no NAM Pedal block.'])
        self.assertEqual(why(tone_preview.card_floor_store(floor(P_BUILD))), ['', '', '', ''])
        self.assertEqual(why({'state': 'ready'}), ['', 'Needs a firmware that skips layers',      # (no Lite store: as before)
                                                   'Needs a firmware with the NAM Lite 14 block', 'Needs the pedal firmware'])
        self.assertIn("(pedalBlock || lite16Block || lite14Block || floorStore.lite)) host?.postMessage('useVersion:'", card)


class InstallStoreScriptTests(unittest.TestCase):
    def test_the_pages_copy_of_block_variants_is_the_contracts(self):
        view = source('tone_view.js')
        line = view[view.index('  const STORE_BLOCK_VERSIONS = '):]
        line = line[:line.index(';')]
        table = {block: tuple(re.findall(r"'(\w+)'", versions))
                 for block, versions in re.findall(r'(HD2_\w+): \[([^\]]*)\]', line)}
        self.assertEqual(table,
                         {block: v for block, v in BLOCK_VARIANTS.items() if block != 'HD2_AmpNAMA2Full'})


class MigrationRowTests(unittest.TestCase):
    """The migration's rows on a Pedal build's store (blocks 768, 516, 572 listed, kinds 1, 2, 3) and on a Lite-only
    build's (380 only): IR slot N to store number N, by what the build plays."""

    def slots(self):
        return {3: ('Plexi', payload(seed=3)), 4: ('Plexi L16', payload(16 / 32, seed=4)),
                5: ('Fuzz PED', payload(words=627, seed=5)), 6: ('Plexi L14', payload(14 / 32, seed=6))}

    def plan(self, build):
        return mig.plan(self.slots(), [], store=build.store, firmware=build)

    def test_a_pedal_builds_store_takes_every_row(self):
        result = self.plan(floor(P_BUILD))
        self.assertEqual({row.slot: (row.variant, row.action) for row in result.rows},
                         {3: ('original', 'send'), 4: ('light16', 'send'), 5: ('pedal', 'send'), 6: ('light14', 'send')})

    def test_a_lite_only_builds_store_takes_the_original_only(self):
        result = self.plan(floor(LITE_ONLY))
        self.assertEqual({row.slot: row.action for row in result.rows}, {3: 'send', 4: 'blocked', 5: 'blocked', 6: 'blocked'})
        why = {row.slot: row.why for row in result.rows}
        self.assertEqual(why[5], 'This Floor firmware has no NAM Pedal block.')
        self.assertEqual(why[4], floor_firmware.STORE_NO_BLOCK['light16'])


def node(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30, cwd=ROOT)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


def store_variants(build):
    """lib.floorStore.variants as the launcher feeds the Workbench (state, words, blocks per version)."""
    import workbench
    lite = {v: (*floor_firmware.lite_store_status(build, v), list(floor_firmware.store_blocks(build, v)))
            for v in ('original', 'light16', 'light14', 'pedal')}

    class Library:
        def entries(self):
            return {}
    view = workbench.library_view(Library(), None, ('no-full', '', True, (build.store, [], 'live', None), lite))
    return view['floorStore']['variants']


@unittest.skipUnless(NODE, 'node is not installed')
class SameBlockEverywhereTests(unittest.TestCase):
    """The Workbench (storeCaptureVersion) and HX Edit's own IR-list drag (liteStoreDropOf, then liteBlockDrop /
    chooseStoreCapture) put a stored version on the block Put on block chooses (floor_firmware.store_block)."""

    def workbench(self, build, want, model, held=('original', 'light14')):
        page = source('workbench.html')
        piece = page[page.index('function storeCaptureVersion('):page.index('function pickCapture(')]
        held_line = page[page.index('function storeHeld(row, variant)'):]
        held_line = held_line[:held_line.index('\n')]
        row = {'id': 'x', 'name': 'Plexi', 'defaultVersion': want,
               'floorLite': {k: {'state': 'on-floor', 'idx': 10 + i} for i, k in enumerate(held)}}
        script = (f"const {{workbenchStoreEngine, workbenchStoreNote, WORKBENCH_VERSION_ENGINES}} = require({json.dumps(str(ROOT / 'workbench_layout.js'))});\n"
                  f"const lib = {{rows: [{json.dumps(row)}], floorStore: {{lite: true, variants: {json.dumps(store_variants(build))}}}}};\n"
                  "const VERSION_INFO = {light14: {name: 'Lighter'}, light16: {name: 'Light'}, pedal: {name: 'Pedal'}};\n"
                  "const toasts = [], toast = t => toasts.push(t);\n" + held_line + '\n' + piece +
                  f"\nprocess.stdout.write(JSON.stringify([storeCaptureVersion({{id: 'x', name: 'Plexi'}}, {json.dumps(model)}), toasts]));")
        return node(script)

    def test_the_workbench_picks_the_block_put_on_block_picks(self):
        p = floor(P_BUILD)
        for model in (A2LITE, LITE16, LITE14, PEDAL, 'HD2_AmpSoldano', None):
            (chosen, toasts) = self.workbench(p, 'light14', model)
            engine = floor_firmware.store_block(p, 'light14', model)
            self.assertEqual(chosen, {'slot': 11, 'engine': engine}, model)
            # (kept on a larger block: its own block would save the DSP, as Put on block says)
            self.assertEqual(toasts, [] if engine == LITE14 else
                             [f'The Lite 14 version of Plexi goes on as Model 11. It stays a '
                              f'{floor_firmware.BLOCK_NAMES[engine]} block: a NAM Lite 14 block plays it with less DSP.'])
        self.assertEqual(self.workbench(p, 'light14', A2LITE)[0]['engine'], A2LITE)      # (kept: its model, knobs and all)

    def test_on_a_lite_only_build_a_lighter_default_goes_on_as_the_original(self):
        chosen, toasts = self.workbench(floor(LITE_ONLY), 'light14', A2LITE)
        self.assertEqual(chosen, {'slot': 10, 'engine': A2LITE})
        self.assertEqual(toasts, ['The Lite 14 version of Plexi is not offered on this Floor’s firmware, so its A2 Lite '
                                  'version (Model 10) is used.'])

    def drop(self, build, version):
        view = source('nam_view.js')
        piece = view[view.index('const LITE_DROP_BLOCKS = '):view.index('function installNamView(')]
        blocks = {v: list(floor_firmware.store_blocks(build, v)) for v in ('original', 'light16', 'light14', 'pedal')}
        capture = {'id': 'a' * 64, 'name': 'Plexi', 'store': 40, **({'version': version} if version else {})}
        return node(piece + f'\nprocess.stdout.write(JSON.stringify(liteStoreDropOf(21, "{"c" * 64}", '
                            f'{json.dumps(capture)}, true, {json.dumps(blocks)})));')

    def test_the_ir_list_drag_names_the_blocks_put_on_block_uses(self):
        p = floor(P_BUILD)
        self.assertEqual(self.drop(p, 'light14'), {'slot': 40, 'engine': LITE14, 'blocks': [LITE14, LITE16, A2LITE],
                                                   'name': 'Plexi'})
        self.assertEqual(self.drop(p, None)['blocks'], [A2LITE])
        refused = self.drop(floor(LITE_ONLY), 'light16')['refused']
        self.assertIn('its Lite 16 version, which this Floor’s firmware does not offer', refused)

    def test_a_drop_or_a_chosen_row_keeps_a_block_that_plays_the_version(self):
        view = source('tone_view.js')
        drop = view[view.index('    function liteBlockDrop('):view.index('    function liteCaptureDrop(')]
        choose = view[view.index('  function chooseStoreCapture('):view.index('  function finishPendingCapture() {')]
        script = ('let calls = [], sent = [], dropRefused = false;\n'
                  'const controller = {add: o => ({readPointer: () => "editor", readS32: () => 0})};\n'
                  'const block = () => "block1", clearSelection = () => calls.push("deselected"), send = m => sent.push(m);\n'
                  'let model = null;\nconst namRoomOn = () => null;\n'
                  f'const NAM_BLOCKS = {{"{A2LITE}": "NAM A2 Lite", "{LITE16}": "NAM Lite 16", "{LITE14}": "NAM Lite 14", "{PEDAL}": "NAM Pedal"}};\n'
                  'const targetBinding = {peekModel: () => ({model}), peekSlot: () => 3,\n'
                  '  setIndex: (e, d, n, s) => calls.push(`setIndex ${s}`),\n'
                  '  setModelCapture: (e, d, n, m, s) => calls.push(`setModelCapture ${m} ${s}`)};\n'
                  + drop + choose +
                  f'\nconst lite = {{slot: 40, engine: "{LITE14}", blocks: ["{LITE14}", "{LITE16}", "{A2LITE}"]}};\n'
                  'const out = [], notices = () => sent.filter(x => x.type === "dspNotice").map(x => x.text);\n'
                  f'for (const m of ["{LITE16}", "{A2LITE}", "{PEDAL}"]) {{\n'
                  '  calls = []; sent = []; model = m; liteBlockDrop(lite, "editor", 0, "block1", {model: m}, 21);'
                  ' out.push([calls, notices()]);\n'
                  '  calls = []; sent = []; chooseStoreCapture(controller, {}, {slot: 21}, lite); out.push([calls, notices()]);\n}\n'
                  'process.stdout.write(JSON.stringify(out));')
        note16 = 'It stays a NAM Lite 16 block: a NAM Lite 14 block plays it with less DSP.'
        note380 = 'It stays a NAM A2 Lite block: a NAM Lite 14 block plays it with less DSP.'
        self.assertEqual(node(script), [[['setIndex 40'], [note16]], [['setIndex 40'], [note16]],
                                        [['setIndex 40'], [note380]], [['setIndex 40'], [note380]],
                                        [[f'setModelCapture {LITE14} 40'], []], [[f'setModelCapture {LITE14} 40'], []]])

    def test_the_launcher_feeds_the_blocks(self):
        launcher = source('start-hx-edit-nam.pyw')
        self.assertIn("result += ({variant: (*floor_firmware.lite_store_status(FLOOR_SEEN, variant),\n"
                      "                              list(floor_firmware.store_blocks(FLOOR_SEEN, variant)))", launcher)
        self.assertIn("options['storeBlocks'] = {variant: list(floor_firmware.store_blocks(FLOOR_SEEN, variant))", launcher)
        self.assertIn('liteStoreDropOf(slot, content, content ? payloadMetadata[content] : null, true, profile.storeBlocks)',
                      source('nam_view.js'))


@unittest.skipUnless(NODE, 'node is not installed')
class StoreFloorWordsTests(unittest.TestCase):
    """The Workbench's Versions list on a Lite-store Floor, a stored version this build does not offer, and the card's
    words for the block a version goes on."""

    def test_the_workbench_versions_list_says_put_on_block_with_the_stores_reasons(self):
        page = source('workbench.html')
        start = page.index('  const storeFloor = ')
        piece = page[start:page.index('\n', page.index('  const usesWord = ', start))]

        def run(store):
            return node(f'const lib = {json.dumps(store)}, pedalBlock = false, lite16Block = false, lite14Block = false;\n'
                        "function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }\n"
                        + piece + '\nprocess.stdout.write(JSON.stringify([usesWord, ["original", "light16", "light14", "pedal"].map(notYet)]));')
        import tone_preview
        lite_only = {'floorStore': tone_preview.card_floor_store(floor(LITE_ONLY))}
        self.assertEqual(run(lite_only), ['Put on block', ['', floor_firmware.STORE_NO_BLOCK['light16'],
                                                           floor_firmware.STORE_NO_BLOCK['light14'],
                                                           'This Floor firmware has no NAM Pedal block.']])
        self.assertEqual(run({'floorStore': tone_preview.card_floor_store(floor(P_BUILD))}), ['Put on block', ['', '', '', '']])
        self.assertEqual(run({'floorStore': {'state': 'ready', 'shown': True}}),   # (no Lite store: as before)
                         ['Put on Floor as Lite (IR slot)', ['', 'Needs a firmware that skips layers',
                                                             'Needs a firmware with the NAM Lite 14 block', 'Needs the pedal firmware']])
        self.assertEqual(run({'floorStore': {'state': 'no-store', 'shown': False}})[0], 'Put on the Floor')   # (no store at all)
        self.assertEqual(run({})[0], 'Put on the Floor')
        self.assertIn("box.append(el('h5', '', storeFloor ? 'Versions \\u00b7 drags use the ticked one' : 'Versions \\u00b7 ' + usesWord + ' uses the ticked one'));", page)
        self.assertIn(": reason || (storeFloor ? 'Drags and the Captures drawer use the ' + name + ' version' : usesWord + ' uses the '", page)
        self.assertIn("reason.charAt(0).toLowerCase() + (reason.endsWith('.') ? reason.slice(1, -1) : reason.slice(1))", page)

    def test_a_stored_version_this_build_does_not_offer_can_be_removed(self):
        import tone_preview
        store = tone_preview.card_floor_store(floor(LITE_ONLY))
        capture = {'id': 'x', 'versions': [{'key': 'light16'}], 'floorStore': None,
                   'floorLite': {'light16': {'state': 'on-floor', 'idx': 12}}}
        for name, start, end in (('library_card.html', '  const STORE_VARIANTS', '  function renderLiteStore(capture) {'),
                                 ('workbench.html', 'const STORE_VARIANTS', 'function libStoreActions(row) {')):
            page = source(name)
            piece = page[page.index(start):page.index(end)]
            call = 'storeVariantFacts(capture)' if name == 'library_card.html' else 'storeVariantFacts(capture, floorStore)'
            facts = node(f'let floorStore = {json.dumps(store)}, capture = {json.dumps(capture)}, lib = null, blockModel = null;\n'
                         'const el = () => null;\n' + piece +
                         f'\nprocess.stdout.write(JSON.stringify({call}.map(f => [f.key, f.ready, !!f.removable])));')
            self.assertEqual(dict((k, (r, m)) for k, r, m in facts)['light16'], (False, True), name)
            self.assertEqual(dict((k, (r, m)) for k, r, m in facts)['pedal'], (False, False), name)   # (not stored)
            # (the card's picker; the Workbench's version rows: libStoreRowActs)
            self.assertIn('!(f.removable || cancels)' if name == 'library_card.html' else "const offWhy = f.removable ? '' :", page, name)
        self.assertIn("const ready = ['ready', 'no-block'].includes(", source('workbench.html'))

    def test_the_card_names_the_block_as_it_is_or_as_it_becomes(self):
        card = source('library_card.html')
        end = card.index('\n  }\n', card.index('  function storeBlockWords(')) + 4
        piece = card[card.index('  const STORE_BLOCKS'):end]
        store = {'variants': {'light14': {'state': 'ready', 'words': '', 'blocks': [LITE14, LITE16, A2LITE]}}}
        kept = node(f'let floorStore = {json.dumps(store)}, blockModel = null;\n' + piece +
                    f'\nconst out = [];\nfor (const m of ["{LITE16}", "{PEDAL}"]) {{ blockModel = m; out.push([storeBlockKept("light14"), storeBlockWords("light14", true)]); }}\n'
                    'process.stdout.write(JSON.stringify(out));')
        self.assertEqual(kept, [[True, 'NAM Lite 16'], [False, 'NAM Lite 14']])
        self.assertIn("'block, which becomes a ' + storeBlockWords(f.key, true) + ' block.'", card)
        self.assertIn("use.title = reason ? (reason.endsWith('.') ? reason : reason + '.') :", card)          # (no double period)
        self.assertIn("(['light16', 'light14'].some(k => ((floorStore.variants || {})[k] || {}).state === 'ready') ? ' A Lite 16 or "
                      "Lite 14 version also plays in a larger NAM Lite block.' : '')", card)


class RemoveNotOfferedTests(unittest.TestCase):
    def test_the_library_queues_the_remove_and_refuses_the_send(self):
        import floor_capture_store as fcs
        from nam_library import Library, store_key
        from test_lite_store_library import add
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a = add(library, 1)
            entries = library._read()
            entries[a]['floorLite'] = {'light16': {'state': 'on-floor', 'idx': 12, 'cid': '00' * 16}}
            library._write(entries)
            lite = floor(LITE_ONLY)
            ok, words = fcs.queue_capture_action(library, store_key(a, 'light16'), 'remove', lite)
            self.assertTrue(ok, words)
            self.assertEqual([item['action'] for item in library.floor_queue()], ['remove'])
            self.assertEqual(fcs.queue_capture_action(library, store_key(a, 'light14'), 'send', lite),
                             (False, floor_firmware.STORE_NO_BLOCK['light14']))


@unittest.skipUnless(NODE, 'node is not installed')
class ClearKeepsTests(unittest.TestCase):
    def test_a_slot_whose_version_this_build_cannot_hold_is_kept_with_true_words(self):
        script = (f"const L = require({json.dumps(str(ROOT / 'workbench_layout.js'))});\n"
                  "process.stdout.write(JSON.stringify(L.workbenchOldLiteClear([{slot: 3, old: true}, {slot: 4, old: true}, "
                  "{slot: 5, old: true}, {slot: 6}], {oldInStore: [5], oldNotOffered: [4]})));")
        split = node(script)
        self.assertEqual(split['held'], [{'slot': 3, 'old': True}, {'slot': 4, 'old': True, 'cannot': True}])
        self.assertEqual([r['slot'] for r in split['clear']], [5, 6])
        page = source('workbench.html')
        self.assertIn("' · this firmware cannot store or play it'", page)
        self.assertIn("' (it has no block for it), so ' + (once ? 'that slot keeps' : 'those slots keep') + ' the only copy on the Floor", page)

    def test_the_workbench_lists_those_slots(self):
        import workbench
        from nam_library import Library
        build = floor(LITE_ONLY)
        c = {n: f'{n:064x}' for n in (3, 4)}
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            library.slot_contents = lambda remembered=False: {3: c[3], 4: c[4]}
            library.content_store_ids = lambda: {c[3]: (b'\x03' * 16, 'original'), c[4]: (b'\x04' * 16, 'light16')}
            lite = {v: (*floor_firmware.lite_store_status(build, v), list(floor_firmware.store_blocks(build, v)))
                    for v in ('original', 'light16', 'light14', 'pedal')}
            view = workbench.library_view(library, None, ('no-full', '', True, (build.store, [], 'live', None), lite))
        self.assertEqual((view['storeSlots']['oldInStore'], view['storeSlots']['oldNotOffered']), ([], [4]))


if __name__ == '__main__':
    unittest.main()
