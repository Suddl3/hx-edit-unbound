"""A model dragged from HX Edit's block picker and dropped BETWEEN two blocks: one Undo puts the chain back as it was.
Seen live on 2026-12-06 (Classic, spare preset): after the drop and one Undo the new block was gone but the block after
the place stayed a place over, Undo greyed out and the preset still unsaved.

HX Edit's own drop (0x412560) inserts by moving the block after the place (editor +0xa0, flags 0: not recorded by
itself) and pasting the new one. It opens an undo step around the two (+0xd4 ... +0xd8) when more than one block moves,
or when the drop is a copy (effect 1) of a new item that has a source (its first argument not null): the case of a drag
from HX Edit's own Favorites panel, whose one Undo puts everything back. Without the step the paste is a step of its
own (flags | 0x80000000) and the move is lost to Undo. The editor's own drags (startChainDrag) reached it with no source
and effect 2. The drop hook now hands HX Edit a source and a copy for those (for the inserts the editor does not do
itself: test_insert_between).

The hook's own onEnter runs here against a fake HX Edit that follows that rule (read from HX Edit.exe 3.82). No HX Edit,
device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TONE = (ROOT / 'src' / 'tone_view.js').read_text(encoding='utf-8')
NODE = shutil.which('node')

HARNESS = r'''
const XGFI = 0x58474649, LBIR = 0x6c626972, REPLACE = 0;
const base = {add: offset => offset};
let hook = null;
const Interceptor = {attach: (target, callbacks) => { if (target === 0x412560) hook = callbacks; }};
const cell = (fields) => ({add: offset => ({readS32: () => fields[offset], readU32: () => fields[offset],
                                             readPointer: () => fields[offset]}), isNull: () => false});
let sent = [], dropRefused = false, dropReplace = false, irReplace = null, dropMode = null, droppingDrag = null;
const send = message => sent.push(message), undim = () => {}, namDropFull = () => null, pickerCaptureDrop = () => false;
// (a case the editor's own insert leaves to HX Edit, test_insert_between: HX Edit's own insert, as here)
const insertBetween = () => null, insertCapture = () => false;
const cellAt = () => ({isNull: () => false, readU32: () => 0}), cellEmpty = () => 0, blockName = () => 'block1';
const targetBinding = {setModel: () => { throw new Error('not a replace'); }, addModel: () => { throw new Error('not empty'); },
                       peekModel: () => null, setIndex: () => {}};
const namView = {isNamSlot: () => false, clearIrPick: () => {}, installedCaptures: () => []};
%(hook)s

// HX Edit's drop for a new item (a favorite file, 'XGFI') inserted after a block, one block to move.
function hxEditDrop(chain, source, effect, undo) {
  const group = !!source && effect === 1;                   // 0x412746: new item, a source, a copy
  const before = JSON.stringify(chain);
  if (group) undo.push(before);                             // +0xd4: the step opens before the move
  chain.splice(2, 0, null);                                 // +0xa0 with flags 0: the next block moves a place over
  if (!group) undo.push(JSON.stringify(chain));             // paste with 0x80000000: a step of its own
  chain[2] = 'Deluxe Comp';                                  // the paste
}
function run(driven) {
  const chain = ['Input', 'Amp', 'IR'], undo = [];
  const info = {byte: 2, readU8() { return this.byte; }, writeU8(value) { this.byte = value; }, isNull: () => false};
  const entry = {isNull: () => false, readU32: () => XGFI};
  const D = cell({0x8: {}, 0x10: 1, 0x14: {}, 0x48: 3, 0x4c: 0, 0x50: 1});
  droppingDrag = driven ? {symbol: 'HD2_CompressorDeluxeComp', window: {name: 'chain window'}} : null;
  const args = [null, 0, entry, info];                      // a drop this editor drives: no source, effect 2 (a move)
  const self = {context: {ecx: D}};
  hook.onEnter.call(self, args);
  hxEditDrop(chain, args[0], info.readU8(), undo);
  if (hook.onLeave) hook.onLeave.call(self);
  const dropped = chain.slice();
  const undone = JSON.parse(undo.pop());
  return {dropped, undone, steps: undo.length + 1, effect: info.readU8(), source: args[0] !== null};
}
'''


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PickerDropBetweenUndoTests(unittest.TestCase):
    def drop(self, driven=True):
        start = TONE.index('    Interceptor.attach(base.add(0x412560), {')
        end = TONE.index('    Interceptor.attach(base.add(0x513620), {', start)
        source = HARNESS % {'hook': TONE[start:end]}
        source += f'\nprocess.stdout.write(JSON.stringify(run({json.dumps(driven)})));'
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'drop.cjs')
            script.write_text(source, encoding='utf-8')
            done = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30)
        if done.returncode:
            self.fail(done.stderr)
        return json.loads(done.stdout)

    def test_the_drop_between_blocks_inserts_the_new_block(self):
        result = self.drop()
        self.assertEqual(result['dropped'], ['Input', 'Amp', 'Deluxe Comp', 'IR'])

    def test_one_undo_puts_the_chain_back(self):
        result = self.drop()
        self.assertEqual(result['steps'], 1)
        self.assertEqual(result['undone'], ['Input', 'Amp', 'IR'])

    def test_hx_edit_sees_a_copy_with_a_source(self):
        result = self.drop()
        self.assertEqual(result['effect'], 1)
        self.assertTrue(result['source'])

    def test_a_drop_from_hx_edits_own_panels_is_left_alone(self):
        # (not this editor's drag: HX Edit's own drop as it came, effect 2 and no source stay as they are)
        result = self.drop(driven=False)
        self.assertEqual(result['effect'], 2)
        self.assertFalse(result['source'])


if __name__ == '__main__':
    unittest.main()
