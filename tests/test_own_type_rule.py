"""A NAM block plays captures of its own type only, on a Floor whose firmware has that rule: the firmware with the setting
"Version Knob / Types" in its settings table (floor_firmware.OWN_TYPES_SETTING). Every other Floor: a Lite block plays
the lighter Lite versions too. Both rules, in the launcher and in the pages. No device, no HX Edit."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import capture_facts  # noqa: E402
import floor_amps  # noqa: E402
import floor_firmware  # noqa: E402
import floor_store_live as live  # noqa: E402
from floor_store_contract import BLOCK_VARIANTS  # noqa: E402

from test_floor_unbound import TABLES, made  # noqa: E402
from test_lite_store_block_choice import A2LITE, LITE14, LITE16, P_BUILD, PEDAL, TABLE  # noqa: E402
import test_amp_live  # noqa: E402
import test_floor_only_amps as only_amps  # noqa: E402
import test_snapshot_amps as snaps  # noqa: E402
import test_store_remove_presets as scan  # noqa: E402

NODE = shutil.which('node')
FULL = 'HD2_AmpNAMA2Full'
PLACE = (0xF1, 63, 3, 1, 0x80, 0, 1, 0, 'Version Knob\nPlace', ('Second Page', 'Double Press'))
TYPES = (0xF2, 63, 4, 1, 0x80, 0, 1, 0, 'Version Knob\nTypes', ('In Capture', 'All'))
NEW, BEFORE = made([PLACE, TYPES]), made([PLACE])
OWN = {block: [plays[0]] for block, plays in BLOCK_VARIANTS.items()}


def reply(**more):
    return {'fmt': 1, 'ver': 2, 'feat': ['store'], 'blocks': [list(b) for b in P_BUILD] + [[383, 100], [517, 7500]],
            'store': {**TABLE, 'kinds': [1, 2, 3], 'versions': 1}, **more}


def floor(table=None):
    return floor_firmware.from_identity(reply() if table is None else reply(set=table))


class WhichRuleTests(unittest.TestCase):
    def test_the_settings_table_says_it(self):
        self.assertIs(floor(NEW).own_types, True)
        self.assertIs(floor(BEFORE).own_types, False)
        for name, table in TABLES.items():
            self.assertIs(floor(table).own_types, False, name)

    def test_not_known_is_the_rule_of_before(self):
        gone = made([PLACE, TYPES[:8] + (None, ())])                # (in the table, but not in this build)
        newer = b'\x02' + NEW[1:]
        for table in (None, b'', NEW[:30], newer, gone, 'text', 7):
            self.assertIs(floor(table).own_types, False, repr(table)[:40])
        self.assertIs(floor_firmware.from_identity(reply(set=None)).own_types, False)
        for firmware in (None, floor_firmware.FloorFirmware(), SimpleNamespace()):
            self.assertEqual(floor_firmware.block_plays(firmware, A2LITE), ('original', 'light16', 'light14'))

    def test_the_question_at_the_start_gives_it_the_table_as_bytes(self):
        raw = {k.encode(): v for k, v in reply(set=NEW).items()}
        self.assertIs(floor_firmware.from_identity(floor_firmware._identity(raw)).own_types, True)
        source = (ROOT / 'floor_firmware.py').read_text(encoding='utf-8')
        self.assertNotIn('from_identity(_text(', source)

    def test_it_is_never_kept_for_a_floor_that_did_not_answer(self):
        self.assertNotIn('ownTypes', json.dumps(floor_firmware.from_dict({}, 'remembered').__dict__, default=str))
        self.assertEqual(floor(NEW), floor(BEFORE))                  # (no part of what a catalog is made for)


class BlockPlaysTests(unittest.TestCase):
    def test_each_block_its_own_type_only(self):
        new, old = floor(NEW), floor(BEFORE)
        for block, before in BLOCK_VARIANTS.items():
            self.assertEqual(floor_firmware.block_plays(new, block), before[:1], block)
            self.assertEqual(floor_firmware.block_plays(old, block), before, block)
            # (several Lite types on its path: the Floor holds one version a number there, which a lighter one may be)
            self.assertEqual(floor_firmware.block_plays(new, block, mixed=True), before, block)

    def test_put_on_block_takes_the_versions_own_block(self):
        new, old = floor(NEW), floor(BEFORE)
        self.assertEqual(floor_firmware.store_blocks(new, 'light14'), (LITE14,))
        self.assertEqual(floor_firmware.store_block(new, 'light14', A2LITE), LITE14)
        self.assertEqual(floor_firmware.store_block(new, 'light16', LITE16), LITE16)
        self.assertEqual(floor_firmware.store_block(old, 'light14', A2LITE), A2LITE)
        self.assertEqual(floor_firmware.lite_store_status(new, 'light16', block=A2LITE),
                         ('no-block', 'A NAM A2 Lite block does not play the Lite 16 version.'))
        self.assertEqual(floor_firmware.lite_store_status(new, 'light16'), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(old, 'light16', block=A2LITE), ('ready', ''))
        card = lambda f: capture_facts.card_floor_store(f)['variants']['light14']['blocks']      # noqa: E731
        self.assertEqual((card(new), card(old)), ([LITE14], [LITE14, LITE16, A2LITE]))

    def test_what_blocks_and_versions_a_floor_has_is_the_same_under_both(self):
        new, old = floor(NEW), floor(BEFORE)
        self.assertEqual(floor_firmware.store_models(new), floor_firmware.store_models(old))
        self.assertEqual(floor_amps.blocks_here(new), floor_amps.blocks_here(old))
        for variant in ('full', 'original', 'light16', 'light14', 'pedal'):
            self.assertIs(live.played_here(new, variant), True)

    def test_the_pages_are_given_the_table_only_where_it_differs(self):
        self.assertEqual(floor_firmware.plays_table(floor(NEW)), OWN)
        self.assertIsNone(floor_firmware.plays_table(floor(BEFORE)))
        self.assertIsNone(floor_firmware.plays_table(None))
        library = SimpleNamespace(entries=dict)
        view = lambda f: floor_amps.amps_view(library, f, {}, [])                                 # noqa: E731
        self.assertEqual(view(floor(NEW))['plays'], OWN)
        source = (ROOT / 'workbench.py').read_text(encoding='utf-8')        # (and the library's message carries it whole)
        self.assertIn("**({'amps': amps} if isinstance(amps, dict) else {})}", source)
        self.assertNotIn('plays', view(floor(BEFORE)))
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("options['storePlays'] = floor_firmware.plays_table(FLOOR_SEEN)", launcher)


class AmpComesOffTests(test_amp_live.AmpSenderTests):
    """Take off, a move and a Full over an older copy, on a Floor with the rule."""
    NEW = floor_firmware.replace(test_amp_live.FIRMWARE, own_types=True)

    def off(self, held, firmware):
        """Which versions' players are asked about before amp a comes off number 5, which holds `held` (None: not read)."""
        self.library.change_amp(self.a, lambda _old: {'num': 5, 'versions': {}, 'todo': {}})
        sender, store = self.sender()
        places = floor_amps.VERSION_PLACES
        store.summary = None if held is None else {5: (sum(1 << places[v] for v in held), 1)}
        store.listed = []
        self.asked = []
        sender._refusal(self.library, self.a, firmware)
        return [variant for _, variant in self.asked]

    def test_only_what_the_number_holds_is_asked_about(self):
        self.assertEqual(self.off(['light16'], self.NEW), ['light16'])       # (an A2 Lite block there is silent already)
        self.assertEqual(self.off(['original', 'light14'], self.NEW), ['original', 'light14'])
        everything = list(floor_amps.VERSION_ORDER)
        self.assertEqual(self.off(None, self.NEW), everything)               # (not read: every one)
        self.assertEqual(self.off(['light16'], test_amp_live.FIRMWARE), everything)

    def test_a_version_only_the_record_knows_is_asked_about_too(self):
        self.off([], self.NEW)
        sender, store = self.sender()
        store.summary, store.listed, self.asked = {}, [], []
        self.library.change_amp(self.a, lambda old: {**old, 'versions': {'light14': {'state': 'on-floor'}}})
        self.older('light16')
        sender._refusal(self.library, self.a, self.NEW)
        self.assertEqual([v for _, v in self.asked], ['light16', 'light14'])

    def test_a_full_over_an_old_lighter_copy_silences_no_other_block(self):
        self.older('light16')
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}
        words, _ = self.click({'do': 'send', 'num': 5, 'variants': ['full']}, firmware=self.NEW)
        self.assertEqual((words, self.asked), ('Sent to the Floor: number 5', []))


for name in dir(AmpComesOffTests):                  # (its own tests only, not its parent's again)
    if name.startswith('test_') and name not in vars(AmpComesOffTests):
        setattr(AmpComesOffTests, name, None)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PageTests(unittest.TestCase):
    """amp_send.js and snapshot_amps.js: an amp only the Floor knows, at a number without the block's type."""

    def on(self, model, table):
        amps = {**only_amps.AMPS_VIEW, 'numbers': {'9': {'id': None, 'name': 'Old one', 'what': 'unknown'}},
                'held': {'9': ['light16']}, **({'plays': table} if table else {})}
        slots = {'state': 'read', 'slots': [{'idx': 9, 'name': 'Old one', 'variant': 'light16', 'state': 'ok'}]}
        code = (f"const A = require({json.dumps(str(ROOT / 'amp_send.js'))}); const on = A.ampOnBlock({json.dumps(amps)}, [], "
                f"{{model: {json.dumps(model)}, slot: 9, dsp: 0, id: 'block0'}}, {json.dumps(slots)});"
                "console.log(JSON.stringify([on.name, on.state, on.missing, A.ampTileWords(on, {held: {}})]))")
        done = subprocess.run([NODE, '-e', code], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_panel_and_the_tile_say_its_type_is_missing(self):
        self.assertEqual(self.on(A2LITE, OWN), ['Old one', 'absent', True, 'No A2 Lite'])
        self.assertEqual(self.on(LITE16, OWN), ['Old one', 'floor', False, ''])
        self.assertEqual(self.on(A2LITE, None), ['Old one', 'floor', False, ''])

    def test_the_snapshots_say_it(self):
        table = f'lib.amps.plays = {json.dumps(OWN)};\n'
        ask = "['original', 'light16'].map(v => { const a = snapAt(lib.amps, [], 11, v, lib.storeSlots); return [a.state, snapStateWords(a.state, v, 11, a.floorOnly).words]; })"
        self.assertEqual(snaps.page(table, ask, **snaps.floor_only()),
                         [['absent', 'No A2 Lite (not in your library)'], ['floor', 'On Floor, not in library']])
        self.assertEqual(snaps.page('', ask, **snaps.floor_only())[0], ['floor', 'On Floor, not in library'])


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PresetScanTests(unittest.TestCase):
    """nam_view.js: who plays a store number, before a capture comes off the Floor."""
    HEADER = {'setlist': 3, 'preset': 30, 'name': 'New Preset'}

    def js(self, expression):
        source = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        code = '\n'.join(scan.js(name, source) for name in (
            'STORE_BLOCK_PLAYS', 'STORE_LITES', 'storeModelsOf', 'presetIrSlotsLenient', 'presetStoreNumbers', 'storeModelsPlaying',
            'storeModelsBeside', 'storeRecordUses', 'presetLabel', 'slotRefsBeside', 'storeUsersOf', 'editStoreUses'))
        run = subprocess.run([NODE, '-e', code + f'\nconst ALL = {json.dumps(scan.ALL)}, OWN = {json.dumps(OWN)};'
                              f'\nconsole.log(JSON.stringify({expression}));'], capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return json.loads(run.stdout)

    def users(self, variant, tree=None, entries=(), saved=None, own=True):
        found = self.js(f"storeUsersOf(5, storeModelsPlaying('{variant}', ALL{', OWN' if own else ''}), {json.dumps(self.HEADER)}, "
                        f"{json.dumps(list(entries))}, {json.dumps(tree or {})}, {json.dumps(saved)}, '', storeModelsPlaying('{variant}', ALL))")
        return found['beside'], found['presets']

    def test_the_loaded_preset(self):
        alone = {'dsp0': {'block0': {'@model': A2LITE, 'Index': 5}}, 'dsp1': {'block0': {'@model': LITE14, 'Index': 6}}}
        self.assertEqual(self.users('light16', alone), (0, []))
        self.assertEqual(self.users('original', alone), (1, []))
        self.assertEqual(self.users('light16', alone, own=False), (1, []))
        # (another Lite type on the same path: the A2 Lite block may be given the lighter version)
        together = {'dsp0': {**alone['dsp0'], 'block1': {'@model': LITE14, 'Index': 6}}, 'dsp1': {}}
        self.assertEqual(self.users('light16', together), (1, []))
        # (two of one type, or a Pedal beside it, are not several Lite types)
        same = {'dsp0': {**alone['dsp0'], 'block1': {'@model': A2LITE, 'Index': 6}, 'block2': {'@model': PEDAL, 'Index': 6}}, 'dsp1': {}}
        self.assertEqual(self.users('light16', same), (0, []))

    def test_a_snapshot_counts_by_its_path(self):
        tree = {'globalNodes': {'snapshot1': {'controllers': {'dsp1': {'block0': {'Index': {'@value': 5}}}}}}, 'dsp0': {},
                'dsp1': {'block0': {'@model': LITE16, 'Index': 9}}}
        self.assertEqual((self.users('light14', tree), self.users('light16', tree)), ((0, []), (1, [])))
        tree['dsp1']['block1'] = {'@model': A2LITE, 'Index': 9}
        self.assertEqual(self.users('light14', tree), (1, []))

    def test_the_opened_presets_and_the_loaded_one_as_saved(self):
        entry = lambda n, store: [f'3:{n}', {'setlist': 3, 'preset': n, 'name': 'P', 'slots': [], 'store': store}]      # noqa: E731
        entries = [entry(1, {A2LITE: [5]}), entry(2, {LITE16: [5]}), entry(3, {A2LITE: [5], LITE14: [7]}), entry(4, {A2LITE: [5], PEDAL: [5]})]
        # (a record does not say the paths: several Lite types in one preset may be on one path, so it counts)
        self.assertEqual(self.users('light16', entries=entries), (0, ['002 P', '003 P']))
        self.assertEqual(self.users('light16', entries=entries, own=False), (0, ['001 P', '002 P', '003 P', '004 P']))
        saved = {'key': '3:30', 'store': {A2LITE: [5]}}
        self.assertEqual((self.users('light16', saved=saved), self.users('original', saved=saved)),
                         ((0, []), (0, ['030 New Preset (as saved)'])))

    def test_the_edit_buffer(self):
        chain = {0: {'block0': {'@model': A2LITE, 'Index': 5}}, 1: {'block1': {'@model': A2LITE + 'Mono', 'Index': 5}, 'block2': {'@model': LITE14, 'Index': 1}}}
        peek = f'((c => (dsp, place, key) => (c[dsp] && c[dsp][place] || {{}})[key])({json.dumps(chain)}))'
        ask = lambda v, own: self.js(f"editStoreUses({peek}, 5, storeModelsPlaying('{v}', ALL{own}), storeModelsPlaying('{v}', ALL))")      # noqa: E731
        self.assertEqual([ask('light16', ', OWN'), ask('original', ', OWN'), ask('light16', '')], [1, 2, 2])

    def test_the_question_uses_this_floors_table(self):
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        users = view[view.index('    storeUsers(number, variant, peek = null) {'):]
        users = users[:users.index('\n    },')]
        self.assertIn('storeModelsPlaying(variant, storeModels, profile.storePlays)', users)
        self.assertEqual(len(re.findall(r'\bable\b', users)), 3)          # (made, and given to both scans)


if __name__ == '__main__':
    unittest.main()
