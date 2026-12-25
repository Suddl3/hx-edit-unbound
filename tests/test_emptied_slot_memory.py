"""A User IR slot emptied while HX Edit Unbound was closed is forgotten by the next slot check.

floor-memory.json remembers each slot's capture between launches. A slot emptied during a session is forgotten when
the check sees its row change; one emptied between launches was not (the first snapshot of a launch has nothing to
compare with), so the memory kept captures the Floor no longer had. With the library on this PC emptied, those stale
slots made the Workbench say the library could not be found, and Floor slots kept its Remove from Floor off for every
store capture with no copy on this PC.

These run the production functions (the slot-check coordinator, nam_view.js methods, discoverySnapshot) with native
access replaced by fakes. No device or editor is needed."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'


def _view_span(start, end):
    view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
    return view[view.index(start):view.index(end)]


def _run(code):
    run = subprocess.run(['node'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=15)
    return run.returncode, run.stdout + run.stderr


@unittest.skipUnless(shutil.which('node'), 'Node is required for the slot-check replay')
class EmptiedSlotsAreForgottenTests(unittest.TestCase):
    def test_a_completed_check_hands_over_the_rows_it_read_empty(self):
        code = (ROOT / 'automatic_slot_discovery.js').read_text(encoding='utf-8') + r'''
const assert=require('node:assert/strict');
const settled=[];let now=0;
const memory=new Map([[2,{name:'Room IR',contentId:null}]]);
const automatic=createAutomaticSlotDiscovery({now:()=>now,recallOnConnect:true,status:()=>{},prepare:()=>{},export:()=>true,
  remembered:(slot,name)=>{const m=memory.get(slot);return !!m&&m.name===name;},settled:empty=>settled.push(empty)});
// The launch after slots 71, 121, 125 and 127 were emptied: only slot 2 holds something now.
const names=[[2,'Room IR']];
const snap={device:0x210001,identity:'floor',signature:JSON.stringify(names),slots:[2],slotSignatures:names,
  empty:[71,121,125,127],revision:0};
const tick=(dt=0)=>{now+=dt;automatic.tick(snap);};
automatic.host({generation:0,ready:true,present:true});tick();
assert.deepEqual(settled,[],'not before the list has been steady');
tick(1501);
assert.deepEqual(settled,[[71,121,125,127]],'the completed pass says which rows it read empty');
'''
        code_ok, output = _run(code)
        self.assertEqual(code_ok, 0, output)

    def test_forget_emptied_slots_drops_only_remembered_ones(self):
        code = r'''
const assert=require('node:assert/strict'),sent=[];
const send=message=>sent.push(message);
const C='c'.repeat(64);
const rememberedSlots=new Map([[2,{name:'Room IR',contentId:null}],[71,{name:'Test capture',contentId:C}],
  [121,{name:'Test capture',contentId:C}],[125,{name:'Test capture',contentId:C}],[127,{name:'Lead capture',contentId:C}]]);
''' + _view_span('  function forgetRememberedSlot(slot) {', '  let exportPending') + r'''
const api={
''' + _view_span('    forgetEmptiedSlots(slots) {', '    rememberSlot(slot, status') + r'''
};
api.forgetEmptiedSlots([5,71,121,125,127,'x',0,999]);
assert.deepEqual([...rememberedSlots.keys()],[2],'slot 2 still holds its IR');
assert.deepEqual(sent,[71,121,125,127].map(slot=>({type:'slotMemory',slot,forget:true})));
api.forgetEmptiedSlots([71]);api.forgetEmptiedSlots(null);
assert.equal(sent.length,4,'nothing said twice');
'''
        code_ok, output = _run(code)
        self.assertEqual(code_ok, 0, output)

    def test_snapshot_lists_empty_rows_but_not_excluded_ones(self):
        # Row 1: an IR; row 2: excluded (flag 0x10), so neither occupied nor empty; every other row empty.
        code = r'''
const assert=require('node:assert/strict');
const slotNames=new Map([[3,'stale']]);
const row=i=>({isNull:()=>false,
  add:off=>({readU32:()=>off===0x10c?(i<2?1:0):off===0x114?(i===1?0x10:0):0}),
  readCString:()=>'IR '+i,readUtf8String:()=>'IR '+i});
const fake=v=>({isNull:()=>false,add:()=>fake(v),readPointer:()=>fake(v),readU8:()=>0,readU32:()=>v});
const irController=fake(0x210001),irList=()=>fake(0),getIrRow=(_l,i)=>row(i),discoveryCount=()=>128;
const libraryReady=()=>true,namImportController={isNull:()=>true},flushInventoryPresentation=()=>{},gate=()=>null;
let discoveryLocked=false,exportPending=false,workflowBusy=false,audition=null,toneImport=null;
''' + _view_span('  function discoverySnapshot(revision) {', '  // Which gate keeps the slot check waiting') + r'''
const snap=discoverySnapshot(7);
assert.deepEqual(snap.slots,[1]);assert.equal(snap.excluded,1);
assert.equal(snap.empty.length,125);assert.ok(!snap.empty.includes(1)&&!snap.empty.includes(2));
assert.ok(snap.empty.includes(3)&&snap.empty.includes(127));
assert.ok(!slotNames.has(3));
'''
        code_ok, output = _run(code)
        self.assertEqual(code_ok, 0, output)


class EmptiedSlotsLetTheLibraryBeFoundTests(unittest.TestCase):
    def test_reported_floor_memory_no_longer_says_the_library_is_missing(self):
        # A reported floor-memory.json in shape: 120 remembered slots, four with a capture (71, 121, 125, 127) that the
        # Floor no longer had; the library on this PC emptied on purpose.
        import json
        import workbench
        from floor_memory import FloorMemory
        from nam_library import Library
        c = 'c' * 64
        slots = {str(n): {'name': f'IR {n}', 'contentId': None} for n in range(2, 118)}
        slots.update({str(n): {'name': 'Test capture', 'contentId': c} for n in (71, 121, 125)})
        slots['127'] = {'name': 'Lead capture', 'contentId': c}
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'NAM Library'))
            library.folder.mkdir(parents=True, exist_ok=True)
            (library.folder / 'floor-memory.json').write_text(json.dumps({'slots': slots}), encoding='utf-8')
            memory = FloorMemory(library.folder)
            remembered = lambda: sum(1 for _, _, content in memory.slots() if content)
            self.assertEqual(remembered(), 4)
            self.assertEqual(workbench.library_problem(library, None, remembered())['kind'], 'empty')
            for slot in (71, 121, 125, 127):        # what the completed check sends (forgetEmptiedSlots)
                self.assertTrue(memory.receive({'type': 'slotMemory', 'slot': slot, 'forget': True}))
            self.assertEqual(remembered(), 0)
            self.assertIsNone(workbench.library_problem(library, None, remembered()))
            self.assertEqual(len(FloorMemory(library.folder).slots()), len(slots) - 4, 'kept for the next launch')

    def test_launcher_redraws_the_library_when_the_last_remembered_capture_goes(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        handler = launcher[launcher.index('def on_message(event, _data):'):]
        handler = handler[:handler.index('if sidebar:')]
        self.assertIn('memory.receive(payload)', handler)
        self.assertLess(handler.index('before = remembered_captures(memory)'), handler.index('memory.receive(payload)'))
        self.assertIn('library.changed()', handler)


if __name__ == '__main__':
    unittest.main()
