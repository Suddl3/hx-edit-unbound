"""NAM Lite captures in the Floor's store: clearing an old IR slot keeps HX Edit's favourites.
On such a Floor a NAM favourite's Index N plays store number N, not User IR slot N, so clearing IR slot N (the
Workbench's Floor slots, or HX Edit's own Clear of its IR list) must leave those favourites on the Floor. On every other
Floor a favourite plays the IR slot, and the Clear removes it with the slot as before.
Offline: no device, no HX Edit; the functions run in node with fakes."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
NODE = shutil.which('node')


def piece(text, start, end):
    at = text.index(start)
    return text[at:text.index(end, at + len(start))]


def run_node(script, timeout=30):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


# A fake HX Edit: three favourites noted on slot 7 (two NAM A2 Lite ones; one of HX devices' NAM block, which plays a
# User IR slot on any device), one on slot 9; deleteFavorites records the ids it was given, as HX Edit's own Clear… of
# favourites would delete them on the Floor.
FAKES = r'''
const sent = [], deleted = [], remembered = [];
const favorites = [{id: 11, name: 'Plexi crunch', model: 'HD2_AmpNAMLite', slot: 7}, {id: 12, name: 'Plexi lead', model: 'HD2_AmpNAMLite', slot: 7},
                   {id: 14, name: 'Fuzz', model: 'HD2_DistNAMLite', slot: 7}, {id: 13, name: 'Deluxe', model: 'HD2_AmpNAMLite', slot: 9}];
const favoritesOnSlots = slots => favorites.filter(f => slots.includes(f.slot));
const favoritesGuarded = () => true;
class P {
  constructor(v) { this.v = v; }
  add(n) { return new P(this.v + n); } isNull() { return this.v === 0; } readPointer() { return new P(this.v + 0x1000); }
  writePointer(value) { mem.set(this.v, value); return this; } writeU32(value) { mem.set(this.v, value); return this; }
}
const mem = new Map();
let next = 0x9000;
const favoriteController = new P(0x5000);
const Memory = {alloc: size => { const at = new P(next); next += size + 0x100; return at; }};
const address = n => new P(n);
const deleteFavorites = (owner, list) => {
  const data = mem.get(list.v + 8).v;
  for (let i = 0; i < mem.get(list.v + 0xc); i++) deleted.push(mem.get(data + 4 * i));
};
const rememberFavorite = (name, slot) => remembered.push([name, slot]);
// (the Mac branch: nam_view.js reaches HX Edit through native.layout and native operations, docs/MAC-PLAN.md; these
// are native_win.js's, with deleteFavorites as HX Edit's delete given the ids)
const L = {favoriteOwner: controller => controller.add(0xc).readPointer()};
const native = {removeFavorites: (owner, ids) => { for (const id of ids) deleted.push(id); }};
const send = message => sent.push(message);
'''


@unittest.skipUnless(NODE, 'node is not installed')
class ClearKeepsStoreFavoritesTests(unittest.TestCase):
    def run_clear(self, profile, slots):
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        functions = (piece(view, 'const LITE_STORE_MODELS = ', 'function liteStoreIrParameters(') +
                     piece(view, '  function favoritesNote(slots) {', '  function confirmClearUsed(') +
                     piece(view, '  function favoritePlaysIrSlot(favorite) {', '  function selectedClearSlots('))
        return run_node('const profile = ' + json.dumps(profile) + ';\n' + FAKES + functions +
                        '\nconst note = favoritesNote(' + json.dumps(slots) + ');'
                        '\nconst count = removeFavoritesOnSlots(' + json.dumps(slots) + ');'
                        '\nprocess.stdout.write(JSON.stringify({note, count, deleted, remembered, sent}));')

    def test_a_store_floor_keeps_the_favourites_of_a_cleared_slot(self):
        out = self.run_clear({'liteStore': True}, [9])
        self.assertEqual(out['deleted'], [])          # nothing deleted on the Floor
        self.assertEqual(out['count'], 0)
        self.assertEqual(out['remembered'], [])       # and its note (Index 9 = store number 9) stays
        self.assertEqual(out['note'], '')             # HX Edit's Clear does not say it will be removed
        self.assertEqual(out['sent'], [{'type': 'favoritesRemoved', 'slots': [9], 'count': 0, 'kept': 1}])

    def test_only_a_favourite_that_plays_the_ir_slot_goes_with_it(self):
        out = self.run_clear({'liteStore': True}, [7])
        self.assertEqual(out['deleted'], [14])
        self.assertEqual(out['count'], 1)
        self.assertEqual(out['remembered'], [['Fuzz', None]])
        self.assertEqual(out['note'], '\n\nIts HX Edit favorite on this capture will be removed too.')
        self.assertEqual(out['sent'], [{'type': 'favoritesRemoved', 'slots': [7], 'count': 1, 'kept': 2}])

    def test_other_floors_remove_them_with_the_slot_as_before(self):
        for profile in ({}, {'liteStore': False}, {'pedalStore': True}):
            out = self.run_clear(profile, [7])
            self.assertEqual(out['deleted'], [11, 12, 14], profile)
            self.assertEqual(out['count'], 3)
            self.assertEqual(out['remembered'], [['Plexi crunch', None], ['Plexi lead', None], ['Fuzz', None]])
            self.assertEqual(out['note'], '\n\n3 HX Edit favorites on this capture will be removed too.')
            self.assertEqual(out['sent'], [{'type': 'favoritesRemoved', 'slots': [7], 'count': 3}])

    def test_both_clears_go_through_the_one_guarded_removal(self):
        # The Workbench's Clear (clearSlotsChecked) and HX Edit's own Clear both submit through submitClear.
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        # (the Mac branch: HX Edit's Clear is replaced through native.replace('clearIrSlots'), and favourites are
        # deleted through native.removeFavorites, native_win.js / native_mac.js)
        submit = piece(view, '  function submitClear(librarian, vector, selected) {', "  clearIrSlotsOriginal = native.replace('clearIrSlots'")
        self.assertIn('removeFavoritesOnSlots(selected || []);', submit)
        self.assertEqual(view.count('native.removeFavorites('), 1)
        self.assertIn('submitClear(librarian, vector, sorted);', piece(view, '    clearSlotsChecked(slots) {', '    previewSlotEmpty('))


if __name__ == '__main__':
    unittest.main()
