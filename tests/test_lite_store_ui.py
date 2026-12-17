"""NAM Lite captures in the Floor's store: the Workbench's library and Floor view on a Floor whose store holds Lite
captures (one "Put on Floor" with the variant and the number it lands on; one store list with kinds), and exactly the
old two ways on every other Floor. The page's script runs in node against a stand-in DOM. No device, no HX Edit."""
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

import nam_library  # noqa: E402
from nam_library import Library, store_key  # noqa: E402
import workbench  # noqa: E402

from test_floor_capture_store import STORE  # noqa: E402
from test_lite_store_client import LITE  # noqa: E402
from test_lite_store_library import add  # noqa: E402

NODE = shutil.which('node')
VARIANTS = {'original': ('ready', ''), 'light16': ('no-block', 'This Floor firmware has no NAM Lite 16 block.'),
            'light14': ('no-block', 'x'), 'pedal': ('ready', '')}


def entry(idx, cid, kind=1, layers=None, name='', state='ok'):
    return SimpleNamespace(idx=idx, cid=cid, kind=kind, layers=layers, name=name, state=state)


class ViewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)

    def test_checked_library_takes_a_variant_for_the_store_actions(self):
        entries = self.library.entries()
        check = workbench.checked_library
        self.assertEqual(check({'do': 'storeSend', 'id': self.a}, entries), ('storeSend', self.a, None))
        self.assertEqual(check({'do': 'storeSend', 'id': self.a, 'value': 'full'}, entries), ('storeSend', self.a, None))
        self.assertEqual(check({'do': 'storeRemove', 'id': self.a, 'value': 'pedal'}, entries), ('storeRemove', self.a, 'pedal'))
        self.assertIsNone(check({'do': 'storeSend', 'id': self.a, 'value': 'light12'}, entries))

    def test_the_store_list_on_a_full_only_store_is_as_before(self):
        listed = [entry(3, bytes.fromhex(self.a)[:16], name='x')]
        view = workbench.store_slots_view(STORE, listed, 'live', self.library.entries())
        self.assertEqual(view['slots'], [{'idx': 3, 'name': 'Capture 1', 'state': 'ok', 'id': self.a}])
        self.assertNotIn('lite', view)

    def test_one_store_list_with_kinds(self):
        key = store_key(self.a, 'pedal')
        self.library.queue_floor_action(self.a, 'send')
        cid = bytes([4]) * 16
        entries = self.library._read()
        entries[self.a]['floorLite'] = {'pedal': {'state': 'on-floor', 'idx': 2, 'cid': cid.hex()}}
        self.library._write(entries)
        listed = [entry(1, bytes.fromhex(self.a)[:16], name='F'), entry(2, cid, kind=3, layers=0, name='P'),
                  entry(5, bytes([9]) * 16, kind=2, layers=16, name='Not mine')]
        view = workbench.store_slots_view(LITE, listed, 'live', self.library.entries())
        self.assertEqual([(s['idx'], s['kind'], s['variant'], s['kindName'], s['id']) for s in view['slots']],
                         [(1, 1, 'full', 'Full', self.a), (2, 3, 'pedal', 'Pedal', self.a), (5, 2, 'light16', 'Lite 16', None)])
        self.assertEqual(view['slots'][2]['name'], 'Not mine')
        self.assertEqual((view['lite'], view['used'], view['free'], view['nextFree']), (True, 3, 125, 3))
        self.assertIsNone(self.library.floor_record(key)['queued'] if 'queued' in self.library.floor_record(key) else None)

    def test_library_view_with_the_lite_variants(self):
        store = ('ready', '', True, (LITE, [], 'live', None), VARIANTS)
        view = workbench.library_view(self.library, None, store)
        self.assertTrue(view['floorStore']['lite'])
        self.assertEqual(view['floorStore']['variants']['light16'],
                         {'state': 'no-block', 'words': 'This Floor firmware has no NAM Lite 16 block.'})
        self.assertEqual(view['storeSlots']['nextFree'], 1)
        self.assertEqual(view['rows'][0]['floorLite'], {})
        # without the fifth value: as before
        view = workbench.library_view(self.library, None, ('ready', '', True, (STORE, [], 'live', None)))
        self.assertNotIn('lite', view['floorStore'])

    def test_the_launcher_routes_the_variant_and_offers_the_lite_choices(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("identity = nam_library.store_key(identity, choice or 'full')", source)
        self.assertIn('floor_firmware.lite_store_status(FLOOR_SEEN, variant)', source)


FAKE_DOM = r'''
const made = [];
function el(tag, cls, text) {
  const node = {tag, cls, text, children: [], style: {}, dataset: {}, disabled: false, title: '', onclick: null, value: '',
    append(...items) { this.children.push(...items); }};
  made.push(node);
  return node;
}
const asked = [];
const libAsk = (doing, row, value) => asked.push([doing, row.id, value === undefined ? null : value]);
'''


@unittest.skipUnless(NODE, 'node is not installed')
class PageScriptTests(unittest.TestCase):
    """A store Floor's version rows: each version its own Put on Floor (its number) or, on the Floor, Put on block and
    Remove from Floor (libStoreRowActs); no section-wide picker."""

    def piece(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        start = page.index('const STORE_VARIANTS')
        acts = page.index('let storeRowAsked = null;')
        return (page[start:page.index("// A capture's versions (stage 5 part 3)", start)] +
                page[acts:page.index('// "Make a lighter version"', acts)])

    def run_page(self, store, row, key, press=None, said=None):
        lib = {'floorStore': store, 'storeSlots': {'state': 'read', 'lite': True, 'nextFree': 7}}
        body = (f'(() => {{ const row = {json.dumps(row)}, acts = el("div"); Object.assign(storeRowSaid, {json.dumps(said or {})}); '
                f'libStoreRowActs(row, storeVariantFacts(row, lib.floorStore).find(f => f.key === {json.dumps(key)}), '
                '{connected: true, busy: false, canInstall: true, reason: ""}, acts); '
                + (f'acts.children.find(b => b.text === {json.dumps(press)}).onclick(); ' if press else '')
                + 'return {buttons: acts.children.filter(n => n.tag === "button").map(b => [b.text, b.disabled]), asked, '
                  'notes: acts.children.filter(n => n.cls === "note2 vwhy").map(n => n.text)}; })()')
        source = (FAKE_DOM + 'const ENGINE_BADGES = {original: ["A2", "NAM A2 Lite"], pedal: ["Pedal", "NAM Pedal"]}, '
                  'ask = () => {}, current = () => null, isChain = () => false, putFull = () => {};\n'
                  'const versionName = key => ({original: "A2 Lite", light16: "Lite 16", light14: "Lite 14", pedal: "Pedal", full: "Full"})[key];\n'
                  f'let lib = {json.dumps(lib)};\n' + self.piece() + f'\nprocess.stdout.write(JSON.stringify({body}));')
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'piece.cjs')
            script.write_text(source, encoding='utf-8')
            run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        if run.returncode:
            raise AssertionError(run.stderr)
        return json.loads(run.stdout)

    STORE = {'state': 'ready', 'words': '', 'live': True, 'lite': True,
             'variants': {k: {'state': v[0], 'words': v[1]} for k, v in VARIANTS.items()}}

    def test_one_put_on_floor_with_the_variant_and_its_number(self):
        row = {'id': 'x', 'versions': [{'key': 'pedal'}, {'key': 'light16'}], 'defaultVersion': 'pedal', 'floorStore': None,
               'floorLite': {}, 'floorWhere': 'Not on the Floor'}
        found = self.run_page(self.STORE, row, 'pedal', press='Put on Floor \u2192 Model 7')
        self.assertEqual(found['buttons'], [['Put on Floor \u2192 Model 7', False]])
        self.assertEqual(found['asked'], [['storeSend', 'x', 'pedal']])
        self.assertEqual(self.run_page(self.STORE, row, 'original')['buttons'], [['Put on Floor \u2192 Model 7', False]])
        found = self.run_page(self.STORE, row, 'light16')                 # (this Floor has no NAM Lite 16 block: said why)
        self.assertEqual(found['buttons'], [['Put on Floor', True]])
        self.assertEqual(found['notes'], [VARIANTS['light16'][1]])
        found = self.run_page(self.STORE, row, 'light14')                 # (not made yet)
        self.assertEqual(found['buttons'], [['Put on Floor', True]])
        self.assertEqual(found['notes'], ['This capture has no Lite 14 version yet (Versions: make one).'])
        found = self.run_page(self.STORE, row, 'full', press='Put on Floor \u2192 Model 7')
        self.assertEqual(found['asked'], [['storeSend', 'x', None]])

    def test_a_stored_variant_shows_its_number_and_can_come_off(self):
        row = {'id': 'x', 'versions': [], 'floorStore': {'state': 'on-floor', 'idx': 3}, 'floorStoreText': 'Model 3',
               'floorLite': {'original': {'state': 'on-floor', 'idx': 12, 'text': 'Model 12'}}, 'floorWhere': 'Full: Model 3 · Lite: Model 12'}
        found = self.run_page(self.STORE, row, 'original', press='Remove from Floor')
        self.assertEqual(found['buttons'], [['Put on block', False], ['Remove from Floor', False]])
        self.assertEqual(found['asked'], [['storeRemove', 'x', 'original']])
        self.assertEqual(found['notes'], [])
        found = self.run_page(self.STORE, row, 'full', press='Remove from Floor')
        self.assertEqual(found['asked'], [['storeRemove', 'x', None]])

    def test_a_refused_remove_says_why_on_its_row(self):
        # (the launcher's guarded remove refuses while a preset plays the number: its notice is said on the row asked)
        row = {'id': 'x', 'versions': [], 'floorLite': {'original': {'state': 'on-floor', 'idx': 12, 'text': 'Model 12'}}}
        words = 'Model 12 was not removed: preset 2B uses it.'
        found = self.run_page(self.STORE, row, 'original', said={'x:original': words})
        self.assertEqual(found['notes'], [words])
        self.assertEqual(self.run_page(self.STORE, row, 'light16', said={'x:original': words})['notes'][-1:] != [words], True)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        notice = page[page.index("else if (message.type === 'notice') {"):]
        self.assertIn("if (storeRowAsked && Date.now() - storeRowAsked.at < 30000) { storeRowSaid[storeRowAsked.id + ':' + storeRowAsked.key] = String(message.text || '');",
                      notice[:600])
        self.assertIn("storeRowAsked = doing === 'storeRemove' ? {id: row.id, key, at: Date.now()} : null;", page)

    def test_without_the_lite_store_the_old_two_buttons_stay(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        # (a Floor without a store shows none of the store's parts, and one without a Lite store keeps the old two buttons)
        self.assertIn("if (!storeShown() || (lib && lib.floorStore && lib.floorStore.lite)) return el('div');", page)
        self.assertIn("function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }", page)
        self.assertIn("'Put on Floor as Full (store slot)'", page)
        self.assertIn("'Put on Floor as Lite (IR slot)'", page)
        self.assertIn("storeShown() ? 'Put on Floor as Lite (IR slot)' : verified ? 'Use on the selected block' : 'Put on the Floor'", page)


if __name__ == '__main__':
    unittest.main()
