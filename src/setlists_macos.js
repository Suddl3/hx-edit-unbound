'use strict';

// The Workbench's setlists on HX Edit 3.82 for Mac (arm64): setlists.js's twin (Mac phase 3, slice 3-7b; docs/MAC-PLAN.md
// has the disassembly). The Floor's setlist names as HX Edit's own chooser holds them, another setlist looked at, and a
// preset of it loaded, each the way HX Edit's Presets list does it. setlists.js is loaded before this file for its pure
// reading (setlistRead, setlistText, setlistHex) and its device rules (SETLIST_DEVICE_LAST, SETLIST_DEVICE_COUNT,
// SETLIST_ASKS, SETLIST_ASK_MS); its installSetlists (x86) never runs here.
//
// What differs from Windows, and why:
// - The controller: HXPresetViewController, taken at its constructor's entry (C2; C1 is one branch to it), and used only
//   while its vtable is the controller's. Its fields: the chooser +0x78, the setlist its list shows +0xa0, the Librarian
//   worker +0x518, the device kind +0x530 (Windows: +0x40, +0x54, the model +0x29c, +0x2b0). No container hook: that is
//   nam_view's, and the start-up hold has this hook in before HX Edit builds its window.
// - The operations are the worker's, by name: requestPresetInfoSets (Windows' operation 2), requestSetlistNames (9),
//   loadEditBufferFromDevice (29), renamePreset (3; slice 4-16, with Save on the Mac since 4-10). A rename is the list's
//   inline box's own call (OnWidgetNotify's "cbl!"): an L6String made from the text (its vtable, a null rep, then
//   operator=), renamePreset(setlist, row, &string), the String dropped after with L6String's destructor, which does
//   what HX Edit inlines there. Not the edit buffer, no undo: the Workbench asks it only right after HX Edit's Save.
// - The chooser's items: the chooser's popup menu (+0x180), its item array (+0xa0: the items at +0x8, 8 bytes each, the
//   count at +0x10); each item 0x158 zeroed bytes beginning with the name, copied with strncpy(item, name, 0xff) and
//   byte 0xff zeroed, so Windows' setlistText reads its first 256 bytes as it is.
// - A look shows the setlist in HX Edit's chooser with XGWidget::SetVal(chooser, index, 1, 0), as HX Edit's own
//   syncContentsToDevice does: with 0 last, the chooser does not tell the controller (no second ask).
// Every call is made on HX Edit's main thread (focus_view.js runs its commands and reads there), only on the controller
// found by its own constructor and vtable, and only for a setlist the chooser lists.
const MAC_SETLIST_SYMBOLS = Object.freeze({
  made: '__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget',
  controllerTable: '__ZTV22HXPresetViewController+0x10',
  presetNames: '__ZN22L6HelixLibrarianWorker21requestPresetInfoSetsEjjj',
  setlistNames: '__ZN22L6HelixLibrarianWorker19requestSetlistNamesEjj',
  loadPreset: '__ZN22L6HelixLibrarianWorker24loadEditBufferFromDeviceEjj',
  setVal: '__ZN8XGWidget6SetValEibb',
  renamePreset: '__ZN22L6HelixLibrarianWorker12renamePresetEjjRK8L6String',
  string: '__ZTV8L6String+0x10',
  assignString: '__ZN8L6StringaSEPKc',
  destroyString: '__ZN8L6StringD1Ev',
});
const MAC_SETLIST_LAYOUT = Object.freeze({
  controller: {chooser: 0x78, shown: 0xa0, worker: 0x518, kind: 0x530},
  chooser: {menu: 0x180},
  menu: {items: 0xa0},
  items: {data: 0x8, count: 0x10, stride: 8},
  item: {bytes: 0x100},
  string: {size: 16, rep: 0x8},
});
// Where each number above comes from: [symbol(+offset), the instruction, its word]. tests/test_mac_setlists.py checks
// the words in the installed HX Edit when it is the pinned build.
const MAC_SETLIST_EVIDENCE = Object.freeze({
  controller: {sure: 'disassembly', at: [
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x34', 'adrp x8, (the vtable page)', 'b0001e28'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x38', 'add x8, x8, #0x8 (vtable + 0x10)', '91002108'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x58', 'stp x8, x9, [x0]', 'a9002408'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0xf4', 'str x0, [x19, #0x518] (getLibrarianWorker)', 'f9028e60'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x118', 'str w8, [x19, #0x530] (the device kind)', 'b9053268'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x160', "mov w1, #0x746c ('setl')", '528e8d81'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x164', 'movk w1, #0x7365, lsl #16', '72ae6ca1'],
    ['__ZN22HXPresetViewControllerC2ER14L6HelixEditAppP8XGWidget+0x194', 'str x8, [x19, #0x78] (the chooser)', 'f9003e68'],
  ]},
  look: {sure: 'disassembly', at: [
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x1bc', "mov w8, #0x746c ('setl')", '528e8d88'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x1c0', 'movk w8, #0x7365, lsl #16', '72ae6ca8'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x1dc', "mov w8, #0x7663 ('cva!')", '528ecc68'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x1e0', 'movk w8, #0x2161, lsl #16', '72a42c28'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x46c', 'bl XGWidget::GetVal', '97f8f2cd'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x474', 'str w0, [x23, #0xa0] (shown)', 'b900a2e0'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x478', 'ldr x0, [x23, #0x518]', 'f9428ee0'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x47c', 'ldr w8, [x23, #0x530]', 'b94532e8'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x480', 'mov w9, #0x6', '528000c9'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x484', 'movk w9, #0x21, lsl #16', '72a00429'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x48c', 'mov w8, #0x7f', '52800fe8'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x490', 'mov w9, #0x7d', '52800fa9'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x494', 'csel w3, w9, w8, eq (the last preset)', '1a880123'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x498', 'mov w2, #0x0 (the first)', '52800002'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x49c', 'bl L6HelixLibrarianWorker::requestPresetInfoSets', '97fdd0a6'],
  ]},
  load: {sure: 'disassembly', at: [
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x44', "mov w8, #0x7374 ('plst')", '528e6e88'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x48', 'movk w8, #0x706c, lsl #16', '72ae0d88'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x74', "mov w8, #0x6264 ('dbl!')", '528c4c88'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x78', 'movk w8, #0x216c, lsl #16', '72a42d88'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x84', 'ldr x0, [x23, #0x518]', 'f9428ee0'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x88', 'ldr w1, [x23, #0xa0] (the shown setlist)', 'b940a2e1'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x8c', "ldr w2, [x20, #0x100] (the row's preset)", 'b9410282'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x90', 'bl L6HelixLibrarianWorker::loadEditBufferFromDevice', '97fe70fa'],
  ]},
  names: {sure: 'disassembly', at: [
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x6c', 'ldr w8, [x19, #0x530]', 'b9453268'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x70', 'mov w9, #0xfffb', '529fff69'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x74', 'movk w9, #0xffde, lsl #16 (the kind less 0x21 << 16 | 5)', '72bffbc9'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x7c', 'cmp w9, #0x2', '7100093f'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x88', 'add w9, w21, #0x5 (0x21 << 16 | 0xb)', '110016a9'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x8c', 'ccmp w8, w9, #0x4, hs', '7a492104'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x90', 'mov w8, #0x7', '528000e8'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x94', 'csel w2, wzr, w8, eq (the last setlist)', '1a8803e2'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x98', 'mov w1, #0x0 (the first)', '52800001'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x9c', 'bl L6HelixLibrarianWorker::requestSetlistNames', '97fddfbc'],
    ['__ZN22HXPresetViewController9onUIEventERK9L6UIEvent+0x1018', 'ldr x0, [x20, #0x78]', 'f9403e80'],
    ['__ZN22HXPresetViewController9onUIEventERK9L6UIEvent+0x101c', 'bl XGTextMenuWidget::Clear', '97f9ef4e'],
    ['__ZN22HXPresetViewController9onUIEventERK9L6UIEvent+0x13b0', 'mov w1, #-0x1', '12800001'],
    ['__ZN22HXPresetViewController9onUIEventERK9L6UIEvent+0x13b4', "mov x3, x24 (the item's id: the index)", 'aa1803e3'],
    ['__ZN22HXPresetViewController9onUIEventERK9L6UIEvent+0x13c0', 'bl XGTextMenuWidget::InsertItem', '97f9ee40'],
  ]},
  items: {sure: 'disassembly', at: [
    ['__ZN16XGTextMenuWidget14GetItemByIndexEj', 'add x0, x0, #0x180 (the popup menu)', '91060000'],
    ['__ZNK17XGPopupMenuWidget11GetNumItemsEv', 'ldr x8, [x0, #0xa0]', 'f9405008'],
    ['__ZNK17XGPopupMenuWidget11GetNumItemsEv+0x4', 'ldr w0, [x8, #0x10]', 'b9401100'],
    ['__ZNK17XGPopupMenuWidget14GetItemByIndexEj+0x18', 'ldr x8, [x8, #0x8]', 'f9400508'],
    ['__ZNK17XGPopupMenuWidget14GetItemByIndexEj+0x20', 'ldr x0, [x8, w1, uxtw #3]', 'f8615900'],
    ['__ZN17XGPopupMenuWidget10InsertItemEiPKcP7XGImagejiPvj+0x4c', 'mov w0, #0x158 (the item)', '52802b00'],
    ['__ZN17XGPopupMenuWidget10InsertItemEiPKcP7XGImagejiPvj+0x90', 'mov w2, #0xff', '52801fe2'],
    ['__ZN17XGPopupMenuWidget10InsertItemEiPKcP7XGImagejiPvj+0x98', 'strb wzr, [x0, #0xff]', '3903fc1f'],
  ]},
  show: {sure: 'disassembly', at: [
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x50', 'str w1, [x19, #0xa0]', 'b900a261'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x54', 'ldr x0, [x19, #0x78]', 'f9403e60'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x5c', 'mov w2, #0x1', '52800022'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x60', 'mov w3, #0x0', '52800003'],
    ['__ZN22HXPresetViewController20syncContentsToDeviceEv+0x64', 'bl XGWidget::SetVal', '97f8e1c8'],
    ['__ZN8XGWidget6SetValEibb+0x4', "mov w9, #0x7663 ('cva!')", '528ecc69'],
    ['__ZN8XGWidget6SetValEibb+0x8', 'movk w9, #0x2161, lsl #16', '72a42c29'],
    ['__ZN8XGWidget6SetValEibb+0x10', 'cmp w3, #0x0', '7100007f'],
    ['__ZN8XGWidget6SetValEibb+0x14', "csel w2, w9, w10, ne ('cva!' only when told)", '1a8a1122'],
  ]},
  rename: {sure: 'disassembly', at: [
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x64', "mov w8, #0x6263 ('cbl!': the inline box ends)", '528c4c68'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x68', 'movk w8, #0x216c, lsl #16', '72a42d88'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x70', 'b.eq (the rename)', '540002a0'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xc4', 'ldr x24, [x23, #0x518] (the worker)', 'f9428ef8'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xc8', 'ldr w25, [x23, #0xa0] (the shown setlist)', 'b940a2f9'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xcc', "ldr w26, [x20, #0x100] (the row's preset)", 'b941029a'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xd0', 'adrp x27, (the L6String vtable page)', 'b0001d3b'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xd4', 'add x27, x27, #0x650 (__ZTV8L6String+0x10)', '9119437b'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xd8', 'stp x27, xzr, [sp, #0x20] (vtable, null rep)', 'a9027ffb'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xe0', "mov x1, x20 (the row's text)", 'aa1403e1'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xe4', 'bl L6String::operator=(char const*)', '97e5108d'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xe8', 'add x3, sp, #0x20 (the String)', '910083e3'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xf8', 'bl L6HelixLibrarianWorker::renamePreset', '97fdd522'],
    ['__ZN22HXPresetViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0xfc', 'str x27, [sp, #0x20] (the String dropped, inlined)', 'f90013fb'],
    ['__ZN8L6StringD1Ev+0x14', 'add x8, x8, #0x650 (the destructor: the same vtable)', '91194108'],
    ['__ZN8L6StringD1Ev+0x18', 'str x8, [x0]', 'f9000008'],
    ['__ZN8L6StringD1Ev+0x1c', 'ldr x0, [x0, #0x8] (the rep)', 'f9400400'],
  ]},
});

function installSetlistsMac(symbols = macSymbols) {
  if (Process.arch !== 'arm64' || Process.pointerSize !== 8) throw new Error('Setlists on the Mac require HX Edit arm64');
  const S = MAC_SETLIST_SYMBOLS, L = MAC_SETLIST_LAYOUT, {at} = symbols;
  symbols.check(Object.values(S));
  const askPresetNames = new NativeFunction(at(S.presetNames), 'void', ['pointer', 'uint', 'uint', 'uint']);
  const askSetlistNames = new NativeFunction(at(S.setlistNames), 'void', ['pointer', 'uint', 'uint']);
  const loadPreset = new NativeFunction(at(S.loadPreset), 'void', ['pointer', 'uint', 'uint']);
  const setVal = new NativeFunction(at(S.setVal), 'void', ['pointer', 'int', 'bool', 'bool']);
  const renameStored = new NativeFunction(at(S.renamePreset), 'void', ['pointer', 'uint', 'uint', 'pointer']);
  const assignString = new NativeFunction(at(S.assignString), 'pointer', ['pointer', 'pointer']);
  const destroyString = new NativeFunction(at(S.destroyString), 'void', ['pointer']);
  const stringTable = at(S.string);
  const table = at(S.controllerTable);
  let controller = NULL, via = '', asks = 0, askedAt = 0;
  const usable = object => { try { return !object.isNull() && object.readPointer().equals(table); } catch (_) { return false; } };
  // The controller as HX Edit makes it (our hooks are in before HX Edit builds its window: the start-up hold). Taken at
  // the constructor's entry; its vtable is checked at every use, so it is used only once built and while it stands.
  const hook = macAttach(at(S.made), {
    onEnter(args) {
      const object = args[0];
      if (object.isNull() || object.equals(controller)) return;
      controller = object; via = 'constructor'; asks = 0; askedAt = 0;
      send({type: 'toneTrace', reason: 'setlists', stage: 'controller', via});
    },
  });
  function parts() {
    // {worker, chooser, word}: the controller's parts, or a word for what is missing
    if (controller.isNull()) return {word: 'no-controller'};
    if (!usable(controller)) return {word: 'controller-vtable-differs (' + via + ')'};
    const worker = controller.add(L.controller.worker).readPointer(), chooser = controller.add(L.controller.chooser).readPointer();
    if (worker.isNull()) return {word: 'no-worker (' + via + ')'};
    if (chooser.isNull()) return {word: 'no-chooser (' + via + ')'};
    return {worker, chooser, word: ''};
  }
  const itemArray = chooser => chooser.add(L.chooser.menu).add(L.menu.items).readPointer();
  const kind = () => controller.add(L.controller.kind).readU32();
  function read() {
    // {names, word}: the setlists' names as HX Edit's chooser has them, or null and how far the reading got
    try {
      const found = parts();
      if (!found.chooser) return {names: null, word: found.word};
      const array = itemArray(found.chooser);
      if (array.isNull()) return {names: null, word: 'no-item-array (' + via + ')'};
      const count = array.add(L.items.count).readU32(), items = array.add(L.items.data).readPointer();
      if (items.isNull() && count) return {names: null, word: `items-null (count ${count}, ${via})`};
      const bytesOf = index => {
        const item = items.add(L.items.stride * index).readPointer();
        return item.isNull() ? null : new Uint8Array(item.readByteArray(L.item.bytes));
      };
      const result = setlistRead(count, index => {
        const bytes = bytesOf(index);
        return bytes ? setlistText(bytes) ?? false : null;            // (false: no NUL in the item's 256 bytes)
      }, index => { try { const bytes = bytesOf(index); return bytes ? setlistHex(bytes) : 'none'; } catch (_) { return 'unreadable'; } });
      return {names: result.names, word: result.word + ' (' + via + ')'};
    } catch (error) { return {names: null, word: 'read-failed: ' + String(error.message).slice(0, 60)}; }
  }
  const names = () => read().names;
  function shownIndex() {
    const index = controller.add(L.controller.shown).readS32();
    return index >= 0 && index < 32 ? index : null;
  }
  function shown() {
    // The setlist HX Edit's list shows now (its index), or null.
    return parts().chooser ? shownIndex() : null;
  }
  function explain() {
    // How far the readings get, for the trace: "names: ok-8 (constructor); shown: shown-3"
    let shownNow;
    try {
      const found = parts();
      if (!found.chooser) shownNow = found.word;
      else {
        const index = controller.add(L.controller.shown).readS32();
        shownNow = index >= 0 && index < 32 ? 'shown-' + index : 'shown-out-of-range-' + index;
      }
    } catch (error) { shownNow = 'read-failed: ' + String(error.message).slice(0, 60); }
    return 'names: ' + read().word + '; shown: ' + shownNow;
  }
  function askNames(now = Date.now()) {
    // The chooser is still empty although the Presets list has its rows (the caller says so): HX Edit's own
    // "get setlist names" for every setlist, as syncContentsToDevice asks on connecting. Main thread only. True: asked.
    const found = parts();
    if (!found.chooser || asks >= SETLIST_ASKS || (askedAt && now - askedAt < SETLIST_ASK_MS)) return false;
    let count = 0;
    try { const array = itemArray(found.chooser); count = array.isNull() ? 0 : array.add(L.items.count).readU32(); } catch (_) { return false; }
    if (count !== 0) return false;
    const setlists = SETLIST_DEVICE_COUNT[kind()] ?? 8;
    asks++; askedAt = now;
    askSetlistNames(found.worker, 0, setlists - 1);
    send({type: 'toneTrace', reason: 'setlists', stage: 'ask-names', via, last: setlists - 1, ask: asks});
    return true;
  }
  function look(index) {
    // HX Edit's list shows another setlist, as its own chooser does: the Floor is asked for that setlist's names, and
    // the chooser shows it without telling the controller again. Nothing is loaded. Main thread only.
    const found = parts(), listed = names();
    if (!found.chooser || !listed) throw new Error('HX Edit\'s Presets list is not ready');
    if (!Number.isInteger(index) || index < 0 || index >= listed.length) throw new Error('no such setlist');
    if (shownIndex() === index) return false;                              // (already there: nothing to ask)
    controller.add(L.controller.shown).writeS32(index);
    askPresetNames(found.worker, index, 0, SETLIST_DEVICE_LAST[kind()] ?? 0x7f);
    try { setVal(found.chooser, index, 1, 0); } catch (_) { /* HX Edit's own chooser only shows it */ }
    return true;
  }
  function load(setlist, number) {
    // A preset of the setlist HX Edit's list shows, loaded as a double-click in that list loads it. Main thread only.
    const found = parts();
    if (!found.chooser) throw new Error('HX Edit\'s Presets list is not ready');
    if (shownIndex() !== setlist) throw new Error('HX Edit\'s list shows another setlist');
    if (!Number.isInteger(number) || number < 0 || number > 127) throw new Error('no such preset');
    loadPreset(found.worker, setlist, number);
    return true;
  }
  function renamePreset(setlist, number, name) {
    // The copy of a preset stored on the Floor renamed, as HX Edit's list's inline box renames it: setlists.js's checks,
    // the worker's renamePreset with a String made and dropped as HX Edit's own. Only a name the Floor keeps (16
    // printable characters). Main thread only; the caller reads the result back.
    const found = parts();
    if (!found.worker) throw new Error('HX Edit\'s Presets list is not ready');
    if (!Number.isInteger(setlist) || setlist < 0 || setlist > 7 || !Number.isInteger(number) || number < 0 || number > 127) throw new Error('no such preset');
    if (typeof name !== 'string' || !/^[\x20-\x7e]{1,16}$/.test(name)) throw new Error('not a name the Floor keeps');
    const string = Memory.alloc(L.string.size);
    string.writePointer(stringTable);
    string.add(L.string.rep).writePointer(NULL);
    try {
      assignString(string, Memory.allocUtf8String(name));
      renameStored(found.worker, setlist, number, string);
    } finally { destroyString(string); }
    return true;
  }
  return {names, shown, look, load, explain, askNames, renamePreset, canRename: () => !!parts().worker, ready: () => !!parts().chooser,
    dispose() { hook.detach(); }};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {MAC_SETLIST_SYMBOLS, MAC_SETLIST_LAYOUT, MAC_SETLIST_EVIDENCE, installSetlistsMac};
}
