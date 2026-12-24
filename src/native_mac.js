'use strict';

// HX Edit 3.82 arm64 keeps its symbol table (about 43,000 named functions), so the Mac scripts name what they use
// instead of carrying offsets: "__ZNK8XGWidget9FindChildEjb" is XGWidget::FindChild(unsigned int, bool) const
// (c++filt shows the C++ name). A call site or vtable entry is a name plus an offset: "__ZTV8L6String+0x10" is the
// L6String vtable an object points to. The launcher still pins the executable's hash; names keep the scripts readable
// and make a new HX Edit build a matter of checking names, not of finding every address again.
// tests/test_native_mac.py checks every name the Mac scripts use against tests/fixtures/hx-edit-3.82-macos-arm64.symbols.

function createMacSymbols(module = Process.mainModule) {
  let table = null;
  const load = () => {
    table = new Map();
    for (const symbol of module.enumerateSymbols()) {
      if (symbol.address.isNull() || !symbol.name) continue;
      // The scripts use Mach-O names as nm prints them ("__Z..."); Frida may give a name with its Mach-O "_" taken off.
      for (const name of [symbol.name, `_${symbol.name}`]) {
        if (!table.has(name)) table.set(name, symbol.address);
      }
    }
    return table;
  };
  const parse = reference => {
    const match = /^(_[A-Za-z0-9_$.]+)(?:\+0x([0-9a-f]+))?$/.exec(reference);
    if (!match) throw new Error(`Not a symbol reference: ${reference}`);
    return [match[1], match[2] ? parseInt(match[2], 16) : 0];
  };
  const at = reference => {
    const [name, offset] = parse(reference);
    const address = (table || load()).get(name);
    if (address === undefined) throw new Error(`HX Edit has no symbol ${name}: is this HX Edit 3.82 for Mac?`);
    return address.add(offset);
  };
  // Every reference the scripts use, checked at once so a different HX Edit build names all it lacks.
  const check = references => {
    const missing = references.filter(reference => {
      try { at(reference); return false; } catch (error) { return true; }
    });
    if (missing.length) throw new Error(`HX Edit lacks ${missing.length} symbol(s): ${missing.join(', ')}`);
  };
  return { at, check };
}

// One table for the scripts loaded together (this file's adapters, tone_macos.js); read on first use.
const macSymbols = createMacSymbols();

// --- One Frida listener per hooked function. Frida 17.5.2 runs no onLeave at all, for any listener of a function,
// when that function's third listener has one (experiment, docs/MAC-PLAN.md slice 3-6, Floor runs 2 and 3: E E L,
// L E L, E L L and L L L lose every leave, in one script or across scripts; L L E, two listeners and four keep them).
// HX Edit's handleEdLibNotification had three (nam_view.js, tone_macos.js, focus_view.js), so nam_view.js's
// presetNotifying never came down and every preset read after the first notifications said 'preset-changing'.
// Every hook goes through one listener that calls each in turn: entered in the order attached, left in the reverse
// (as calls unwind), each with an invocation state of its own that also reads Frida's context, returnAddress,
// threadId and depth. A hook attached during a call is not left by that call. A hook that throws stops no other one;
// the first error is thrown again once all have run, so Frida still reports it. attach -> {detach}.
function createMacHooks(interceptor) {
  const tables = new Map();   // String(target) -> {hooks: [{callbacks}], listener}
  function own(invocation) {
    return {
      get context() { return invocation.context; },
      get returnAddress() { return invocation.returnAddress; },
      get threadId() { return invocation.threadId; },
      get depth() { return invocation.depth; },
    };
  }
  function each(list, run) {
    let failure = null;
    for (const item of list) {
      try { run(item); } catch (error) { if (failure === null) failure = error; }
    }
    if (failure !== null) throw failure;
  }
  function attach(target, callbacks) {
    const key = String(target);
    let table = tables.get(key);
    if (!table) {
      const hooks = [];
      table = {hooks, listener: interceptor.attach(target, {
        onEnter(args) {
          const entered = this.macHooks = [];
          each(hooks.slice(), hook => {
            const state = own(this);
            entered.push({hook, state});
            if (hook.callbacks.onEnter) hook.callbacks.onEnter.call(state, args);
          });
        },
        onLeave(retval) {
          const entered = this.macHooks || [];
          each(entered.slice().reverse(), ({hook, state}) => {
            if (hook.callbacks.onLeave && !hook.detached) hook.callbacks.onLeave.call(state, retval);
          });
        },
      })};
      tables.set(key, table);
    }
    const hook = {callbacks, detached: false};
    table.hooks.push(hook);
    return {
      detach() {
        if (hook.detached) return;
        hook.detached = true;
        const at = table.hooks.indexOf(hook);
        if (at >= 0) table.hooks.splice(at, 1);
        if (!table.hooks.length && tables.get(key) === table) {
          tables.delete(key);
          table.listener.detach();
        }
      },
    };
  }
  return {attach};
}
// The script's one table (Interceptor.attach's place in the Mac scripts: tests/test_mac_hooks.py).
function macAttach(target, callbacks) {
  return (macAttach.hooks || (macAttach.hooks = createMacHooks(Interceptor))).attach(target, callbacks);
}

// --- When automatic slot discovery (automatic_slot_discovery.js) runs: on the main thread, where HX Edit's widgets
// live (AppKit). The Windows build posts a window message and runs on its dispatch (native_win.js); here the work goes
// on the main dispatch queue (dispatch_async_f on _dispatch_main_q: Frida 17 has no ObjC bridge built in). One block
// at most is queued: a wake asked for while one waits is the same wake. That the main queue drains during HX Edit's
// own modal loops (an IR-list drag) as it does on Windows is a hypothesis until a Floor session (docs/MAC-PLAN.md).
function createSlotDiscoveryWakerMac() {
  const mainQueue = Module.getGlobalExportByName('_dispatch_main_q');
  const dispatchAsync = new NativeFunction(Module.getGlobalExportByName('dispatch_async_f'), 'void',
    ['pointer', 'pointer', 'pointer']);
  let handler = null, queued = false;
  const work = new NativeCallback(() => {
    queued = false;
    const wake = handler;
    try {
      if (!wake || !wake.ready()) return;
      wake.woke();
      wake.run();
    } catch (_) { /* the discovery's own faults are caught inside run() */ }
  }, 'void', ['pointer']);
  return {
    onWake(ready, woke, run) {
      handler = {ready, woke, run};
      return {detach() { handler = null; }};
    },
    canPost: () => handler !== null,
    post() {
      if (!queued) { queued = true; dispatchAsync(mainQueue, NULL, work); }
      return true;
    },
    // (kept alive with the waker: a collected callback would leave a queued block pointing at freed code)
    callback: work,
  };
}

// --- Work for HX Edit's main thread, run once the current hook's callback has returned (slice 5f-2). Frida runs no
// hook nested inside a hook's callback on that thread: measured with Frida 17.5.2's gadget (a throwaway program, not HX
// Edit), a replaced function called from an onLeave runs its original code, and the same call queued here reaches the
// replacement (and, from there, a second replacement and its original). Floor test 4a: the NAM tab's Import, called
// from widgetNotify's callback, opened HX Edit's own "wav|hir" dialog. One block per call, run in order; the callback
// is kept with the runner so a queued block never points at freed code.
function createMainQueueMac() {
  const mainQueue = Module.getGlobalExportByName('_dispatch_main_q');
  const dispatchAsync = new NativeFunction(Module.getGlobalExportByName('dispatch_async_f'), 'void',
    ['pointer', 'pointer', 'pointer']);
  const waiting = [];
  const work = new NativeCallback(() => {
    const run = waiting.shift();
    if (run) run();
  }, 'void', ['pointer']);
  return {
    run(fn) {
      waiting.push(fn);
      dispatchAsync(mainQueue, NULL, work);
    },
    callback: work,
  };
}

// --- native.layout on arm64 (Mac phase 1, slice 5b): where HX Edit 3.82 for Mac keeps what the library view reads,
// the counterpart of native_win.js createNamViewLayoutWin. Every offset was read again from the Mac code (otool), never
// copied from the 32-bit build; MAC_VIEW_LAYOUT_EVIDENCE names, for each group, the instructions it comes from (symbol
// + offset, the instruction, its 32-bit word). tests/test_native_mac_layout.py reads those words from the installed
// HX Edit 3.82 when its hash matches. "hypothesis": the field is read from the code, but that it is the field the
// Windows build reads is matched by position only; to confirm in a Floor session (docs/MAC-PLAN.md, slice 5b).
// Pure pointer arithmetic on the pointers it is given (no Frida globals), so the Node replays load it.

const MAC_VIEW_LAYOUT_EVIDENCE = {
  row: {sure: 'disassembly', at: [
    ['__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb+0x58', 'strb wzr, [x0, #0xff]', '3903fc1f'],
    ['__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb+0x5c', 'str w26, [x0, #0x100]', 'b901001a'],
    ['__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb+0x74', 'str x23, [x19, #0x118]', 'f9008e77'],
    ['__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb+0x7c', 'str w22, [x19, #0x124]', 'b9012676'],
    ['__ZN18HXIRViewController19UpdateSelectedItemsEv+0x48', 'ldr x10, [x10, #0x118]', 'f9408d4a'],
  ]},
  irList: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController19UpdateSelectedItemsEv+0x10', 'ldr x0, [x0, #0x70]', 'f9403800'],
  ]},
  irManager: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController10DoPasteIRsERKNS_11IRClipboardEi+0x4b4', 'ldr x0, [x19, #0x4c8]', 'f9426660'],
    ['__ZN18HXIRViewController13OnPrepareDragEP14XGDragDropData+0x3d4', 'ldr x0, [x21, #0x4c8]', 'f94266a0'],
  ]},
  clipboard: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController14OnWidgetNotifyEjP8XGWidgetPvS2_+0x7f4', 'add x1, x23, #0x88', '910222e1'],
    ['__ZN18HXIRViewController10DoPasteIRsERKNS_11IRClipboardEi+0x2c', 'ldp w8, w9, [x1, #0x1c]', '2943a428'],
    ['__ZN18HXIRViewController9DoCopyIRsEv+0x94', 'ldr x0, [x19, #0x98]', 'f9404e60'],
  ]},
  string: {sure: 'disassembly', at: [
    ['__ZN8L6String20truncateToByteLengthEj+0x14', 'ldr x8, [x0, #0x8]', 'f9400408'],
    ['__ZN8L6String20truncateToByteLengthEj+0xe0', 'ldr x9, [x8, #0x10]', 'f9400909'],
    ['__ZN8L6String20truncateToByteLengthEj+0xf8', 'str w10, [x8, #0x4]', 'b900050a'],
  ]},
  managerDevice: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker11setDeviceIDEj', 'str w1, [x0, #0x88]', 'b9008801'],
  ]},
  managerBusy: {sure: 'hypothesis', at: [
    ['__ZN22L6HelixLibrarianWorkerC2ER14L6HelixEditApp+0x24', 'add x20, x0, #0x10', '91004014'],
    ['__ZN21L6ThreadDispatchQueueI22L6HelixLibrarianWorkerE5abortEj+0x2c', 'strb w23, [x0, #0x70]', '3901c017'],
  ]},
  libraryWidget: {sure: 'disassembly', at: [
    ['__ZN16L6ViewControllerC2ER5L6AppP8XGWidgetb+0x30', 'str x2, [x0, #0x20]', 'f9001002'],
  ]},
  libraryIrController: {sure: 'disassembly', at: [
    ['__ZN25HXLibrarianViewControllerC2ER14L6HelixEditAppP8XGWidget+0xfc', 'str x22, [x19, #0xa8]', 'f9005676'],
  ]},
  tabIndex: {sure: 'disassembly', at: [
    ['__ZN11HXCustomTab16setDetachedStyleEbi+0x14', 'str w2, [x0, #0x260]', 'b9026002'],
  ]},
  widget: {sure: 'disassembly', at: [
    ['__ZNK8XGWidget5GetIDEv', 'ldr x8, [x0, #0x68]', 'f9403408'],
    ['__ZNK8XGWidget5GetIDEv+0x4', 'ldr w0, [x8]', 'b9400100'],
    ['__ZN8XGWidget5SetIDEj+0x4', 'str w1, [x8]', 'b9000101'],
    ['__ZNK8XGWidget7GetRectEv+0x10', 'add x0, x8, #0x4', '91001100'],
    ['__ZNK8XGWidget9GetParentEv+0x4', 'ldr x0, [x8, #0x100]', 'f9408100'],
    ['__ZNK8XGWidget9GetParentEv+0xc', 'ldr x0, [x8, #0x18]', 'f9400d00'],
    ['__ZNK8XGWidget9IsEnabledEb+0x8', 'ldrb w8, [x8, #0x81]', '39420508'],
  ]},
  setSingleSelection: {sure: 'disassembly', at: [
    ['__ZNK15XGListBoxWidget20GetSelectionBehaviorEv', 'ldr w0, [x0, #0x200]', 'b9420000'],
  ]},
  listColourOrder: {sure: 'disassembly', at: [
    ['__ZN8XGScript28CreateXGWidgetFromWidgetDescEjPK14XGS_WidgetDescP24XGS_WidgetCreateDelegateP14IXGS_XMLEngine+0x23ec', 'lsr w9, w8, #16', '53107d09'],
    ['__ZN8XGScript28CreateXGWidgetFromWidgetDescEjPK14XGS_WidgetDescP24XGS_WidgetCreateDelegateP14IXGS_XMLEngine+0x23f4', 'strb w9, [sp, #0x100]', '390403e9'],
  ]},
  paramLabel: {sure: 'disassembly', at: [
    ['__ZN17HXSliderParamView7setNameEPKcb+0x28', 'ldr x8, [x19, #0xa0]', 'f9405268'],
    ['__ZN11HXParamView7setNameEPKcb+0x1c', 'add x0, x8, #0x98', '91026100'],
    ['__ZN10XGTextCell7SetTextEPKcb+0x50', 'str x0, [x20, #0x8]', 'f9000680'],
  ]},
  paramDisplayType: {sure: 'disassembly', at: [
    ['__ZN17HXSliderParamView15updateMenuColorEb+0x30', 'ldr x8, [x0, #0x238]', 'f9411c08'],
    ['__ZN17HXSliderParamView15updateMenuColorEb+0x34', 'add x9, x8, #0x20', '91008109'],
    ['__ZN17HXSliderParamView15updateMenuColorEb+0x38', 'add x10, x0, #0xc8', '9103200a'],
    ['__ZNK21HXWidgetDisplayFormat14getDisplayTypeEv', 'add x0, x0, #0x8', '91002000'],
  ]},
  modelValueChildren: {sure: 'disassembly', at: [
    ['__ZN17HXSliderParamView16setDisplayTraitsEffffRK21HXWidgetDisplayFormatPFvbRiRfffiiPK8XGWidgetPvE+0x4c', 'ldr x0, [x19, #0x1e0]', 'f940f260'],
    ['__ZN17HXSliderParamView16setDisplayTraitsEffffRK21HXWidgetDisplayFormatPFvbRiRfffiiPK8XGWidgetPvE+0x74', 'ldr x0, [x19, #0x1e8]', 'f940f660'],
    ['__ZN17HXSliderParamView16setDisplayTraitsEffffRK21HXWidgetDisplayFormatPFvbRiRfffiiPK8XGWidgetPvE+0x94', 'ldr x0, [x19, #0x1f0]', 'f940fa60'],
  ]},
  // (5c: the model selector's +0x60 is getEdLib(), the app's +0x190, which initialize sets to CreateEditor(1): a new
  // HelixEditorLibrarian; onUIEvent hands it on as the IL6EditorLibrarian* of updateModelLoadability)
  notificationEditor: {sure: 'disassembly', at: [
    ['__ZN27HXModelSelectViewControllerC2ER5L6AppP8XGWidget+0xa8', 'bl __ZN14L6HelixEditApp8getEdLibEv', '97e8bc52'],
    ['__ZN27HXModelSelectViewControllerC2ER5L6AppP8XGWidget+0xac', 'str x0, [x19, #0x60]', 'f9003260'],
    ['__ZN14L6HelixEditApp8getEdLibEv', 'ldr x0, [x0, #0x190]', 'f940c800'],
    ['__ZN14L6HelixEditApp10initializeEPN5L6App13AppInitParamsE+0xbe0', 'bl __ZN7L6EdLib12CreateEditorE11eEdLibClassb', '941ad796'],
    ['__ZN14L6HelixEditApp10initializeEPN5L6App13AppInitParamsE+0xbe4', 'str x0, [x19, #0x190]', 'f900ca60'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0xa4', 'ldr x1, [x20, #0x60]', 'f9403281'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0xc0', 'bl __ZN14HXModelCatalog22updateModelLoadabilityEP18IL6EditorLibrarianiRK8L6Stringj', '9400f110'],
  ]},
  presetRoot: {sure: 'disassembly', at: [
    ['__ZN20HelixEditorLibrarian37handleDeviceNotify_GlobalParamChangedERK9L6Variant+0x370', 'add x20, x19, #0x248', '91092274'],
    ['__ZN20HelixEditorLibrarian37handleDeviceNotify_GlobalParamChangedERK9L6Variant+0x37c', 'ldr x0, [x19, #0x228]', 'f9411660'],
    ['__ZN22HelixEditBufferContext22handleDeviceBlockClearEj+0x28', 'add x20, x0, #0x60', '91018014'],
    ['__ZN22HelixEditBufferContext22handleDeviceBlockClearEj+0xf8', 'add x21, x19, #0x30', '9100c275'],
    ['__ZN13L6HelixPresetC2EjjP16L6EdLibModelDefs+0x24', 'mov w1, #0x6', '528000c1'],
    ['__ZN15L6EdLibPresetV5C2Ej+0x1c', 'str w1, [x0, #0x8]', 'b9000801'],
  ]},
  // The loaded preset's position (slice 7a): the edit buffer context keeps it (setCurrentPresetIndex, called by
  // handleDeviceNotify_PresetLoaded; -1 when none) and the editor reads it under its own lock (getDevicePresetIndex).
  // (5b-5c read the editor service's last incoming packet, editor +0x260 / +0x60: any later packet overwrote it, and
  // the Floor found no header at all, test 7a.)
  presetHeader: {sure: 'disassembly', at: [
    ['__ZN22HelixEditBufferContext21getCurrentPresetIndexERjS0_+0x0', 'ldr w8, [x0, #0x7c8]', 'b947c808'],
    ['__ZN22HelixEditBufferContext21getCurrentPresetIndexERjS0_+0x8', 'ldr w8, [x0, #0x7cc]', 'b947cc08'],
    ['__ZN22HelixEditBufferContext21setCurrentPresetIndexEjj+0x30', 'str w22, [x20, #0x7c8]', 'b907ca96'],
    ['__ZN22HelixEditBufferContext21setCurrentPresetIndexEjj+0x34', 'str w21, [x20, #0x7cc]', 'b907ce95'],
    ['__ZN20HelixEditorLibrarian20getDevicePresetIndexERiS0_+0x30', 'add x23, x0, #0x248', '91092017'],
    ['__ZN20HelixEditorLibrarian20getDevicePresetIndexERiS0_+0x3c', 'ldr x0, [x22, #0x228]', 'f94116c0'],
    ['__ZN20HelixEditorLibrarian20getDevicePresetIndexERiS0_+0x50', 'bl __ZN22HelixEditBufferContext21getCurrentPresetIndexERjS0_', '940138e4'],
    // The metadata: getMetaData(key) is the preset's (+0x60) GetProp(group 2, key) under the context's lock (+0x30);
    // GetProp walks the groups from preset +0x20 (node key +8, children +0x68 when less / +0x70) to the
    // L6EdLibParamGroup at node +0x18 and asks it for the key.
    ['__ZN22HelixEditBufferContext11getMetaDataERK8L6String+0x30', 'add x20, x0, #0x30', '9100c014'],
    ['__ZN22HelixEditBufferContext11getMetaDataERK8L6String+0x40', 'mov w9, #0x2', '52800049'],
    ['__ZN22HelixEditBufferContext11getMetaDataERK8L6String+0x48', 'str w9, [sp, #0x18]', 'b9001be9'],
    ['__ZN22HelixEditBufferContext11getMetaDataERK8L6String+0x74', 'add x0, x21, #0x60', '910182a0'],
    ['__ZN22HelixEditBufferContext11getMetaDataERK8L6String+0x8c', 'bl __ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_', '97f7beaf'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x2f4', 'ldr x23, [x22, #0x20]', 'f94012d7'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x2fc', 'mov w24, #0x70', '52800e18'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x300', 'mov w25, #0x68', '52800d19'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x304', 'add x22, x23, #0x8', '910022f6'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x328', 'csel x8, x25, x24, lt', '9a98b328'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x338', 'add x0, x23, #0x18', '910062e0'],
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x344', 'bl __ZNK17L6EdLibParamGroup8GetParamERK9L6VariantRS0_', '97fff449'],
  ]},
  // That group 2 holds the preset's name under "name": GetProp answers group 2's "device" and "device_version" itself,
  // the keys of a .hlx file's "meta" object, whose name is "name". Not read in the code; the Floor settles it.
  presetName: {sure: 'hypothesis', at: [
    ['__ZNK15L6EdLibPresetV57GetPropERK9L6VariantS2_+0x58', 'add x1, x1, #0x369 ; "device"', '910da421'],
  ]},
  variant: {sure: 'disassembly', at: [
    ['__ZNK9L6VariantixEj+0x1c', 'ldr w8, [x0]', 'b9400008'],
    ['__ZNK9L6VariantixEj+0x28', 'ldr x8, [x0, #0x8]', 'f9400408'],
    ['__ZNK9L6VariantixEj+0x30', 'ldp w10, w9, [x8, #0x1c]', '2943a50a'],
    ['__ZNK9L6VariantixEj+0x40', 'ldr x8, [x8, #0x10]', 'f9400908'],
    ['__ZNK9L6VariantixEj+0x54', 'add x0, x8, w10, uxtw #4', '8b2a5100'],
    ['__ZNK9L6VariantixEPKc+0x68', 'str x20, [sp, #0x8]', 'f90007f4'],
    ['__ZNK9L6Variant17getDictionaryKeysER7L6ArrayIS_E+0x30', 'ldr x8, [x8, #0x8]', 'f9400508'],
    ['__ZNK9L6Variant17getDictionaryKeysER7L6ArrayIS_E+0x3c', 'ldr x8, [x8, #0x28]', 'f9401508'],
    ['__ZNK9L6Variant17getDictionaryKeysER7L6ArrayIS_E+0xc0', 'add x1, x20, #0x8', '91002281'],
    ['__ZNK9L6Variant17getDictionaryKeysER7L6ArrayIS_E+0xd8', 'ldr x9, [x20, #0x30]', 'f9401a89'],
    ['__ZN14BinaryTreeBaseI9L6VariantS0_E7SetItemERKS0_S3_+0x98', 'add x0, x19, #0x18', '91006260'],
  ]},
  presetTree: {sure: 'disassembly', at: [
    ['__ZN15L6EdLibPresetV5C2Ej+0x34', 'add x0, x0, #0x28', '9100a000'],
    ['__ZN15L6EdLibPresetV5C2Ej+0x3c', 'stp x20, xzr, [x19, #0x78]', 'a907fe74'],
    ['__ZN15L6EdLibPresetV5C2Ej+0x40', 'stp x20, xzr, [x19, #0x88]', 'a908fe74'],
    ['__ZN15L6EdLibPresetV5C2Ej+0x44', 'stp x20, xzr, [x19, #0x98]', 'a909fe74'],
    ['__ZNK17L6EdLibParamGroup15GetParamByIndexEjR9L6VariantS1_+0xc4', 'ldp w10, w9, [x22, #0x24]', '2944a6ca'],
    ['__ZNK17L6EdLibParamGroup15GetParamByIndexEjR9L6VariantS1_+0xd4', 'ldr x8, [x22, #0x18]', 'f9400ec8'],
    ['__ZNK17L6EdLibParamGroup15GetParamByIndexEjR9L6VariantS1_+0xe8', 'ldr x21, [x8, w10, uxtw #3]', 'f86a5915'],
    ['__ZNK17L6EdLibParamGroup15GetParamByIndexEjR9L6VariantS1_+0x140', 'add x20, x21, #0x10', '910042b4'],
    ['__ZN14BinaryTreeBaseI9L6Variant17L6EdLibParamGroupE4NodeC2ERKS0_RKS1_+0x24', 'str x8, [x22], #0x18', 'f80186c8'],
    ['__ZN14BinaryTreeBaseI9L6Variant17L6EdLibParamGroupE4NodeC2ERKS0_RKS1_+0x28', 'add x20, x0, #0x8', '91002014'],
    ['__ZN14BinaryTreeBaseI9L6Variant17L6EdLibParamGroupE4NodeC2ERKS0_RKS1_+0x40', 'stp xzr, xzr, [x19, #0x68]', 'a906fe7f'],
  ]},
  favoriteOwner: {sure: 'disassembly', at: [
    ['__ZN16L6ViewControllerC2ER5L6AppP8XGWidgetb+0x2c', 'stp x8, x1, [x0, #0x10]', 'a9010408'],
  ]},
  ownerCatalog: {sure: 'disassembly', at: [
    ['__ZN14L6HelixEditApp10initializeEPN5L6App13AppInitParamsE+0xbd4', 'str x0, [x19, #0x270]', 'f9013a60'],
  ]},
  catalogFavorites: {sure: 'disassembly', at: [
    ['__ZNK14HXModelCatalog24getFavoriteAtDeviceIndexEj+0x8', 'ldp w8, w9, [x0, #0x74]', '294ea408'],
    ['__ZNK14HXModelCatalog24getFavoriteAtDeviceIndexEj+0x20', 'ldr x11, [x0, #0x68]', 'f940340b'],
    ['__ZNK14HXModelCatalog24getFavoriteAtDeviceIndexEj+0x38', 'ldr x0, [x11, w13, uxtw #3]', 'f86d5960'],
  ]},
  favoriteEntry: {sure: 'disassembly', at: [
    ['__ZN14HXModelCatalog16rebuildFavoritesERK7L6ArrayI9L6VariantEjj+0x278', 'str w25, [x0, #0x8]', 'b9000819'],
    ['__ZN14HXModelCatalog16rebuildFavoritesERK7L6ArrayI9L6VariantEjj+0x27c', 'str x23, [x0, #0x10]!', 'f8010c17'],
    ['__ZN14HXModelCatalog16rebuildFavoritesERK7L6ArrayI9L6VariantEjj+0x28c', 'str x27, [x28, #0x20]', 'f900139b'],
    ['__ZNK14HXModelCatalog8ModelObj5getIDEv', 'add x0, x0, #0x40', '91010000'],
  ]},
};

// Windows layout members the Mac view never reads, and why.
const MAC_LAYOUT_UNUSED = {
  bindingRadio: 'radioBind is an operation on macOS (slice 5c): GetMaxVal at setTabControllers+0x28, no radio write',
  radioMaximum: 'radioBind is an operation on macOS (slice 5c)',
  // (main's capture store while HX Edit is open, floor_store_live.js: Windows only so far; nam_view's floorStoreEditors
  // then finds no editor-librarian beside the preset editor here)
  managerOwner: 'the capture store through HX Edit (floor_store_live.js) is not on macOS yet',
  ownerEditor: 'the capture store through HX Edit (floor_store_live.js) is not on macOS yet',
};

function createNamViewLayoutMac() {
  // L6String: rep at +8 {byte length +4, text +0x10} (evidence: string)
  const string = object => {
    const rep = object.add(8).readPointer();
    if (rep.isNull()) return '';
    const length = rep.add(4).readU32();
    return length > 0 && length < 256 ? rep.add(0x10).readPointer().readUtf8String(length) : '';
  };
  const widgetData = widget => widget.add(0x68).readPointer();               // (evidence: widget)
  // The preset's metadata name (evidence: presetHeader, presetName): group 2 among the groups at preset +0x20, then
  // its "name" pair (L6EdLibParamGroup: PARAM pointers data +0x18, bounds +0x24 / +0x28; a PARAM's key variant +0,
  // value +0x10; variants: tag +0, value +8, 10 a string, 4 / 5 an integer). '' when anything else is found.
  const presetMetaName = preset => {
    // (every node visited, at most 64: the search does not rest on the order L6Variant::compare gives)
    const pending = [preset.add(0x20).readPointer()], seen = new Set();
    let node = null;
    while (pending.length && !node) {
      const at = pending.pop();
      if (at.isNull() || seen.has(at.toString())) continue;
      if (seen.size >= 64) return '';
      seen.add(at.toString());
      const tag = at.add(8).readU32();
      if ((tag === 4 || tag === 5) && at.add(0x10).readS32() === 2) node = at;
      else pending.push(at.add(0x68).readPointer(), at.add(0x70).readPointer());
    }
    if (!node) return '';
    const group = node.add(0x18), data = group.add(0x18).readPointer();
    const first = group.add(0x24).readU32(), end = group.add(0x28).readU32();
    if (data.isNull() || end < first || end - first > 64) return '';
    for (let i = first; i < end; i++) {
      const pair = data.add(8 * i).readPointer();
      if (pair.isNull() || pair.readU32() !== 10 || string(pair.add(8).readPointer()) !== 'name') continue;
      if (pair.add(0x10).readU32() !== 10) return '';
      const name = string(pair.add(0x18).readPointer()).trim();
      return name.length <= 48 ? name : '';
    }
    return '';
  };
  return {
    // IR list rows (LISTBOXITEM, 0x128 bytes): text +0, slot +0x100, item data +0x118 (an IR when set), flags +0x124
    rowUsed: row => !row.add(0x118).readPointer().isNull(),
    rowSlot: row => row.add(0x100).readS32() + 1,
    rowExcluded: row => (row.add(0x124).readU32() & 0x10) !== 0,
    rowName: row => row.readUtf8String(),
    rowText: row => row.readCString(),
    rowSignature: (row, length = 256) => row.readCString(length),
    // HXIRViewController: its list, the librarian worker (IR manager), the clipboard of copied rows
    irList: controller => controller.add(0x70).readPointer(),
    irManager: controller => controller.add(0x4c8).readPointer(),
    clipboard: controller => controller.add(0x88),
    clipboardSlots(controller) {                       // (its L6Array<unsigned>: data +0x10, begin +0x1c, end +0x20)
      const clipboard = controller.add(0x88);
      const start = clipboard.add(0x1c).readU32(), end = clipboard.add(0x20).readU32();
      const data = clipboard.add(0x10).readPointer();
      if (data.isNull() || end < start || end - start > 128) return null;
      return Array.from({length: end - start}, (_, i) => data.add((start + i) * 4).readU32() + 1);
    },
    // The worker's dispatch queue (+0x10) abort byte (queue +0x70); the device id the worker serves
    managerBusy: manager => manager.add(0x80).readU8() !== 0,
    managerDevice: manager => manager.add(0x88).readU32(),
    // The library view controller: its root widget (L6ViewController +0x20), its IR controller
    libraryWidget: view => view.add(0x20).readPointer(),
    libraryIrController: view => view.add(0xa8).readPointer(),
    tabIndex: tab => tab.add(0x260).readS32(),         // HXCustomTab: the index setDetachedStyle stores
    // Widgets: the data block holds the id, the rectangle, the parent, a geometry proxy and the enabled flag
    widgetHasData: widget => !widgetData(widget).isNull(),
    widgetId: widget => widgetData(widget).readU32(),
    setWidgetId: (widget, id) => widgetData(widget).writeU32(id),
    widgetParent: widget => widgetData(widget).add(0x18).readPointer(),
    widgetProxy: widget => widgetData(widget).add(0x100).readPointer(),
    widgetBox(widget) {
      const geometry = widgetData(widget);
      const x = geometry.add(4).readS32(), y = geometry.add(8).readS32();
      return { x, y, w: geometry.add(0xc).readS32() - x, h: geometry.add(0x10).readS32() - y };
    },
    widgetEnabledFlag: widget => widgetData(widget).add(0x81),  // (a byte the caller reads and writes)
    setSingleSelection: list => list.add(0x200).writeS32(1),     // XGListBoxWidget's eSelType
    // Every XGColor is stored R,G,B,A: the widget factory puts red (value >> 16) in byte 0 (evidence: listColourOrder)
    listColourOrder: () => [0, 1, 2],
    // HXSliderParamView: its label's text (XGTextCell at +0x98 keeps it at +8), its display type, its value children
    paramLabel(slider) {
      const label = slider.add(0xa0).readPointer();
      if (label.isNull()) return null;
      const text = label.add(0xa0).readPointer();
      return text.isNull() ? null : text.readCString();
    },
    paramDisplayType(slider) {                         // the format updateMenuColor uses; its type an L6String at +8
      const override = slider.add(0x238).readPointer();
      const format = override.isNull() ? slider.add(0xc8) : override.add(0x20);
      return string(format.add(8)) || null;
    },
    modelMenu: slider => slider.add(0x1f0).readPointer(),
    modelValueChildren: slider => [0x1e0, 0x1e8, 0x1f0].map(offset => slider.add(offset).readPointer()),
    // Edit-buffer notifications: the editor a view keeps (after L6HelixEditApp::getEdLib), the notification's name
    notificationEditor: view => view.add(0x60).readPointer(),
    notificationName(notification) {
      const rep = notification.add(8).readPointer();
      return rep.isNull() ? '' : rep.add(0x10).readPointer().readUtf8String();
    },
    // The edit buffer: locked (the editor's L6Mutex, then the context's) before its preset is read
    presetRoot(editor, lock) {
      lock(editor.add(0x248));
      const context = editor.add(0x228).readPointer();               // HelixEditBufferContext
      lock(context.add(0x30));
      const root = context.add(0x60);                                // L6HelixPreset (an L6EdLibPresetV5)
      return root.add(8).readU32() === 6 ? root : null;              // the version L6HelixPreset gives its base
    },
    // The loaded preset's {setlist, preset, name}, where HX Edit keeps them (slice 7a), or null when no preset is
    // loaded. Not a packet to unpack (Windows' header): the position under the editor's lock as getDevicePresetIndex
    // reads it, the name from the metadata (group 2, "name") under the context's lock as getMetaData reads it; ''
    // when the name cannot be read. lock(mutex): the view's try-lock (it throws when busy).
    presetHeader(editor, lock) {
      lock(editor.add(0x248));
      const context = editor.add(0x228).readPointer();
      if (context.isNull()) return null;
      const setlist = context.add(0x7c8).readS32(), preset = context.add(0x7cc).readS32();
      if (setlist < 0 || setlist > 31 || preset < 0 || preset > 255) return null;
      lock(context.add(0x30));
      return {setlist, preset, name: presetMetaName(context.add(0x60))};
    },
    // The variant tree readPresetTree walks (L6Variant: tag +0, value +8, 16 bytes; L6String rep +8; L6Array data
    // +0x10, bounds +0x1c/+0x20; map: tree root +8, nodes key +8, value +0x18, children +0x28/+0x30;
    // L6EdLibParamGroup: its L6Array at +8 of PARAM pointers, value at +0x10; L6EdLibPresetV5: version +8, global
    // group +0x28, node dictionaries +0x78/+0x88/+0x98, their nodes key +8, group +0x18, children +0x68/+0x70)
    presetTree: {value: 8, stringRep: 8, stringLength: 4, stringText: 0x10, arrayData: 0x10, arrayBounds: [0x1c, 0x20],
      element: 0x10, mapRoot: 8, mapNode: {key: 8, value: 0x18, left: 0x28, right: 0x30},
      properties: {data: 0x18, bounds: [0x24, 0x28], pairValue: 0x10, stride: 8},
      root: {global: 0x28, nodes: {globalNodes: 0x78, dsp0: 0x88, dsp1: 0x98}, nodeRoot: 8,
        node: {key: 8, properties: 0x18, left: 0x68, right: 0x70}}},
    string,
    // HX Edit favorites: the selector's app (L6ViewController +0x18), its model catalog, the catalog's favorites
    favoriteOwner: controller => controller.add(0x18).readPointer(),
    ownerCatalog: owner => owner.add(0x270).readPointer(),
    catalogFavorites(catalog) {
      const data = catalog.add(0x68).readPointer(), first = catalog.add(0x74).readU32(), end = catalog.add(0x78).readU32();
      if (end < first || end - first > 512 || (data.isNull() && end > first)) return null;
      return Array.from({length: end - first}, (_, i) => data.add(8 * (first + i)).readPointer());
    },
    favoriteEntry(favorite) {                          // FavoriteObj: device index +8, name +0x10, model +0x20
      const model = favorite.add(0x20).readPointer();
      return {id: favorite.add(8).readU32(), name: string(favorite.add(0x10)), model: model.isNull() ? '' : string(model.add(0x40))};
    },
    // The "index" field of a notification's dictionary (tag 13: tree root at rep +8, nodes key +8, value +0x18,
    // children +0x28/+0x30); null when absent.
    dictionaryIndex(dictionary) {
      if (dictionary.isNull() || dictionary.readU32() !== 13) return null;
      const rep = dictionary.add(8).readPointer();
      if (rep.isNull()) return null;
      const pending = [rep.add(8).readPointer()];
      for (let seen = 0; pending.length && seen < 64; seen++) {
        const node = pending.pop();
        if (node.isNull()) continue;
        const key = node.add(8);
        if (key.readU32() === 10 && string(key.add(8).readPointer()) === 'index') {
          const value = node.add(0x18), tag = value.readU32();
          return tag === 4 || tag === 5 ? value.add(8).readS32() : null;
        }
        pending.push(node.add(0x28).readPointer(), node.add(0x30).readPointer());
      }
      return null;
    },
  };
}

// --- The operations on arm64 (Mac phase 1, slice 5c): the shapes HX Edit 3.82 for Mac gives the objects the view
// builds or reads through an operation (native_win.js has the 32-bit ones), and the instructions each comes from, as in
// MAC_VIEW_LAYOUT_EVIDENCE. MAC_VIEW_VTABLE_EVIDENCE: vtable entries (the class's table + offset, the function there),
// checked against the binary's pointers by tests/test_native_mac_layout.py like the words.
const MAC_VIEW_OPERATION_EVIDENCE = {
  // L6Mutex {vtable, platform object +8}; trylock: pthread_mutex_trylock on platform+0x10, true when taken; recursive
  tryLock: {sure: 'disassembly', at: [
    ['__ZN7L6Mutex7trylockEv+0x8', 'ldr x8, [x0, #0x8]', 'f9400408'],
    ['__ZN7L6Mutex7trylockEv+0xc', 'add x0, x8, #0x10', '91004100'],
    ['__ZN7L6Mutex7trylockEv+0x18', 'cset w0, eq', '1a9f17e0'],
    ['__ZN7L6Mutex6unlockEv', 'ldr x8, [x0, #0x8]', 'f9400408'],
    ['__ZN7L6MutexC2Ev+0x14', 'add x8, x8, #0xb38', '912ce108'],
    ['__ZN7L6MutexC2Ev+0x18', 'str x8, [x0]', 'f9000008'],
    ['__ZN7L6MutexC2Ev+0x30', 'mov w1, #0x2', '52800041'],
  ]},
  // L6Array<unsigned> {vtable, growth +8, data +0x10, capacity +0x18, begin +0x1c, end +0x20}: as Clear… of the
  // favorites builds one for clearFavorites (growth 8, malloc'd data, capacity 8 and begin 0 from one double word)
  uintArray: {sure: 'disassembly', at: [
    ['__ZN7L6ArrayIjED1Ev+0x14', 'add x8, x8, #0x310', '910c4108'],
    ['__ZN7L6ArrayIjED1Ev+0x18', 'str x8, [x0]', 'f9000008'],
    ['__ZN7L6ArrayIjED1Ev+0x1c', 'ldr x0, [x0, #0x10]', 'f9400800'],
    ['__ZN7L6ArrayIjED1Ev+0x24', 'stp wzr, wzr, [x19, #0x1c]', '2903fe7f'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x84', 'add x23, x23, #0x310', '910c42f7'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x88', 'str x23, [sp, #0x8]', 'f90007f7'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x90', 'str w8, [sp, #0x10]', 'b90013e8'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x9c', 'str x0, [sp, #0x18]', 'f9000fe0'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0xb0', 'str d0, [sp, #0x20]', 'fd0013e0'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x140', 'str w24, [sp, #0x28]', 'b9002bf8'],
  ]},
  // L6Array<L6String>: the same header, its elements L6String objects of 16 bytes; L6String {vtable, rep +8}, made
  // empty (rep null) and then assigned, as exportIRs copies each path
  stringArray: {sure: 'disassembly', at: [
    ['__ZN7L6ArrayI8L6StringED1Ev+0x1c', 'add x8, x8, #0x8d8', '91236108'],
    ['__ZN7L6ArrayI8L6StringED1Ev+0x20', 'str x8, [x0]', 'f9000008'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x554', 'ldp w8, w9, [x21, #0x1c]', '2943a6a8'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x564', 'ldr x28, [x21, #0x10]', 'f9400abc'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x588', 'add x1, x28, w20, uxtw #4', '8b345381'],
  ]},
  string: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x540', 'add x26, x26, #0x650', '9119435a'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x57c', 'mov w0, #0x10', '52800200'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x58c', 'stp x26, xzr, [x0]', 'a9007c1a'],
    ['__ZN18HXIRViewController11DoExportIRsEv+0x64', 'stp x21, xzr, [sp, #0x20]', 'a9027ff5'],
    ['__ZN18HXIRViewController11DoExportIRsEv+0x74', 'bl __ZN8L6StringaSEPKc', '97e296a1'],
    ['__ZN8L6StringD1Ev+0x14', 'add x8, x8, #0x650', '91194108'],
  ]},
  // Clear… of the favorites: clearFavorites on the app's librarian worker (getLibrarianWorker: app+0x198), which the
  // favorites view keeps at +0xb0; the app is an L6HelixEditApp itself (HXSuperApp news 0x350 bytes and runs its C1)
  removeFavorites: {sure: 'disassembly', at: [
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x158', 'ldr x0, [x20, #0xb0]', 'f9405a80'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x15c', 'add x1, sp, #0x8', '910023e1'],
    ['__ZN24HXFavoriteViewController11msgBoxEndedEiN8McDialog13eMsgBoxRetValEbPv+0x160', 'bl __ZN22L6HelixLibrarianWorker14clearFavoritesERK7L6ArrayIjE', '94010e59'],
    ['__ZN24HXFavoriteViewControllerC2ER14L6HelixEditAppP8XGWidget+0x90', 'bl __ZN14L6HelixEditApp18getLibrarianWorkerEv', '97eb24f9'],
    ['__ZN24HXFavoriteViewControllerC2ER14L6HelixEditAppP8XGWidget+0x94', 'stp x0, xzr, [x19, #0xb0]', 'a90b7e60'],
    ['__ZN14L6HelixEditApp18getLibrarianWorkerEv', 'add x0, x0, #0x198', '91066000'],
    ['__ZN10HXSuperApp16initAppForDeviceEjjb+0x25c', 'mov w0, #0x350', '52806a00'],
    ['__ZN10HXSuperApp16initAppForDeviceEjjb+0x268', 'bl __ZN14L6HelixEditAppC1Ev', '97ff1368'],
    ['__ZN14L6HelixEditAppC2Ev+0x20', 'add x8, x8, #0xd88', '91362108'],
    ['__ZN14L6HelixEditAppC2Ev+0x28', 'stp x8, x9, [x0]', 'a9002408'],
  ]},
  // A value menu shows its text in its XGTextCell (+0x98, text +0xa0): XGTextWidget::SetText copies it there,
  // GetText reads it; both are the menu's virtual text accessors (MAC_VIEW_VTABLE_EVIDENCE)
  menuText: {sure: 'disassembly', at: [
    ['__ZNK12XGTextWidget7GetTextEv', 'ldr x8, [x0, #0xa0]', 'f9405008'],
    ['__ZN12XGTextWidget7SetTextEPKcb+0x14', 'add x0, x0, #0x98', '91026000'],
    ['__ZN12XGTextWidget7SetTextEPKcb+0x1c', 'bl __ZN10XGTextCell7SetTextEPKcb', '97f12033'],
    ['__ZN10XGTextCell7SetTextEPKcb+0x48', 'bl 0x100927b24 (_malloc)', '942116bc'],
    ['__ZN10XGTextCell7SetTextEPKcb+0x50', 'str x0, [x20, #0x8]', 'f9000680'],
    ['__ZN16XGTextMenuWidget14SetValInternalEijb+0x7c', 'add x0, x22, #0x98', '910262c0'],
    ['__ZN16XGTextMenuWidget14SetValInternalEijb+0x94', 'bl __ZN10XGTextCell7SetTextEPKcb', '97ee2e65'],
  ]},
  // The IR list draws a row's number as sprintf("%d", index + 1); at +0x3f4 (reached only by branches to it) the list
  // is x23, the row x24 and the number the variadic word at [sp]
  rowNumber: {sure: 'disassembly', at: [
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x2c', 'mov x24, x3', 'aa0303f8'],
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x38', 'mov x23, x0', 'aa0003f7'],
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x328', 'add w8, w22, #0x1', '110006c8'],
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x32c', 'str x8, [sp]', 'f90003e8'],
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x334', 'add x1, x1, #0xc3c ("%d")', '9130f021'],
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x3f4', 'add x0, sp, #0x60', '910183e0'],
    ['__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x3f8', 'bl 0x100927ed8 (_sprintf)', '940b822d'],
  ]},
  // GetItemTextColor(index) returns its XGColor through x8: the list x0, the index w1, the colour written at [x8]
  rowColour: {sure: 'disassembly', at: [
    ['__ZNK18HXLibrarianListBox16GetItemTextColorEi+0x10', 'mov x21, x1', 'aa0103f5'],
    ['__ZNK18HXLibrarianListBox16GetItemTextColorEi+0x18', 'mov x19, x8', 'aa0803f3'],
    ['__ZNK18HXLibrarianListBox16GetItemTextColorEi+0x20', 'str w8, [x19]', 'b9000268'],
  ]},
  // setTabControllers checks the radio's GetMaxVal() + 1 against the controllers given: the controller is x19 and the
  // radio x0 when GetMaxVal is entered; the library constructor has stored its vtable and passes 3. The tabs lay
  // themselves out from the radio's own maximum (calculateDetachedRect), which the binding never changes here.
  tabBinding: {sure: 'disassembly', at: [
    ['__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x14', 'mov x19, x0', 'aa0003f3'],
    ['__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x18', 'ldr x0, [x0, #0x90]', 'f9404800'],
    ['__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x24', 'bl __ZNK8XGWidget9GetMaxValEv', '9403ed0a'],
    ['__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x28', 'add w10, w0, #0x1', '1100040a'],
    ['__ZN25HXLibrarianViewControllerC2ER14L6HelixEditAppP8XGWidget+0x60', 'add x8, x8, #0xf0', '9103c108'],
    ['__ZN25HXLibrarianViewControllerC2ER14L6HelixEditAppP8XGWidget+0x68', 'stp x8, x9, [x19]', 'a9002668'],
    ['__ZN25HXLibrarianViewControllerC2ER14L6HelixEditAppP8XGWidget+0x18c', 'mov w8, #0x3', '52800068'],
    ['__ZN25HXLibrarianViewControllerC2ER14L6HelixEditAppP8XGWidget+0x19c', 'bl __ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE', '97f5e070'],
    ['__ZN11HXCustomTab21calculateDetachedRectEv+0x34', 'bl __ZNK8XGWidget9GetMaxValEv', '941295c2'],
  ]},
  // configureTab / layoutTab: setDetachedStyle stores the tab's index, calculateDetachedRect places the tab by it
  tabs: {sure: 'disassembly', at: [
    ['__ZN11HXCustomTab16setDetachedStyleEbi+0x14', 'str w2, [x0, #0x260]', 'b9026002'],
    ['__ZN11HXCustomTab21calculateDetachedRectEv+0x60', 'ldr w8, [x19, #0x260]', 'b9426268'],
  ]},
  // Edit-buffer notifications: the app posts each as UI event 0xe; L6App::onL6UIEvent hands it to every view
  // controller's onUIEvent (vtable +0x38), and the model selector's calls its handleEdLibNotification(what, data)
  editorNotification: {sure: 'disassembly', at: [
    ['__ZN5L6App11onL6UIEventERK9L6UIEvent+0x80', 'ldr x8, [x8, #0x38]', 'f9401d08'],
    ['__ZN5L6App11onL6UIEventERK9L6UIEvent+0x88', 'blr x8', 'd63f0100'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0x38', 'cmp w8, #0xe', '7100391f'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0x108', 'bl __ZNK9L6VariantixEPKc ("what")', '97e60ad5'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0x118', 'mov x0, x20', 'aa1403e0'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0x11c', 'mov x2, x21', 'aa1503e2'],
    ['__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent+0x120', 'bl __ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant', '940007c7'],
  ]},
  // The editor is a HelixEditorLibrarian: CreateEditor(1) news 0x430 bytes and returns them after C1, which stores the
  // class's vtable first (editBufferEditor)
  editBufferEditor: {sure: 'disassembly', at: [
    ['__ZN7L6EdLib12CreateEditorE11eEdLibClassb+0x24', 'mov w0, #0x430', '52808600'],
    ['__ZN7L6EdLib12CreateEditorE11eEdLibClassb+0x30', 'bl __ZN20HelixEditorLibrarianC1Ev', '97e9d1bb'],
    ['__ZN7L6EdLib12CreateEditorE11eEdLibClassb+0x34', 'mov x0, x19', 'aa1303e0'],
    ['__ZN20HelixEditorLibrarianC2Ev+0x28', 'add x8, x8, #0x978', '9125e108'],
    ['__ZN20HelixEditorLibrarianC2Ev+0x3c', 'stp x8, x9, [x0]', 'a9002408'],
  ]},
  // GetAbsPos returns its XGPoint through x8 (not x0): the proxy's position when the widget has one, else the sum of
  // the data block's origin (+4) up the parents (+0x18). widgetOrigin reads it so, without the call.
  widgetOrigin: {sure: 'disassembly', at: [
    ['__ZNK8XGWidget9GetAbsPosEv', 'ldr x9, [x0, #0x68]', 'f9403409'],
    ['__ZNK8XGWidget9GetAbsPosEv+0x4', 'ldr x9, [x9, #0x100]', 'f9408129'],
    ['__ZNK8XGWidget11GetAbsPosNSEv+0x18', 'mov x19, x8', 'aa0803f3'],
    ['__ZNK8XGWidget11GetAbsPosNSEv+0x28', 'ldr x0, [x8, #0x18]', 'f9400d00'],
    ['__ZNK8XGWidget11GetAbsPosNSEv+0x58', 'ldur d1, [x8, #0x4]', 'fc404101'],
    ['__ZNK8XGWidget11GetAbsPosNSEv+0x5c', 'add.2s v0, v0, v1', '0ea18400'],
  ]},
  // modelActivate: engageEdit starts by asking whether the row is enabled (IsEnabled reads the data's +0x81)
  modelActivate: {sure: 'disassembly', at: [
    ['__ZN17HXSliderParamView10engageEditEv+0x10', 'mov w1, #0x1', '52800021'],
    ['__ZN17HXSliderParamView10engageEditEv+0x14', 'bl __ZNK8XGWidget9IsEnabledEb', '94062994'],
  ]},
  // paramDetach / paramAttach: the parameter view's rows are taken off and put back with RemoveChild / AddChild
  // (the child in x1). That the Model row itself is the child (not a container) is to be seen on the Floor.
  paramAttach: {sure: 'hypothesis', at: [
    ['__ZN25HXParameterViewController27syncModelParamsToEditBufferEv+0x68', 'bl __ZN8XGWidget11RemoveChildEPS_b', '97fe8578'],
    ['__ZN25HXParameterViewController27syncModelParamsToEditBufferEv+0x1320', 'bl __ZN8XGWidget8AddChildEPS_b', '97fe77a4'],
    ['__ZN8XGWidget8AddChildEPS_b+0x34', 'mov x21, x1', 'aa0103f5'],
  ]},
  // modelLayout (the view: "a hook on the Model's value setter"): every SetVal reaches SetValInternal through the
  // vtable (+0x228 from the address point), the edit buffer's setParameterValue too. Matched by the view's comment,
  // not by the Windows code.
  modelLayout: {sure: 'hypothesis', at: [
    ['__ZN8XGWidget6SetValEibb+0x1c', 'ldr x4, [x9, #0x228]', 'f9411524'],
    ['__ZN8XGWidget6SetValEibb+0x24', 'br x4', 'd61f0080'],
    ['__ZN17HXSliderParamView17setParameterValueERK9L6Variantb+0xd0', 'b __ZN8XGWidget6SetValEibb', '14062c8d'],
  ]},
  // listDestroyed: HXLibrarianListBox's deleting destructor (D0, the vtable's second destructor) runs the whole
  // destruction and frees the list without calling D1; nothing calls D0, D1 or D2 directly (the vtable only)
  listDestroyed: {sure: 'disassembly', at: [
    ['__ZN18HXLibrarianListBoxD0Ev+0x28', 'bl __ZN15XGListBoxWidgetD2Ev', '97f0aa1c'],
    ['__ZN18HXLibrarianListBoxD0Ev+0x34', 'b operator delete', '140b8227'],
  ]},
  // modelCatalog: only its self is used (the catalog); the parameter view looks models up through it on every block
  modelCatalog: {sure: 'disassembly', at: [
    ['__ZN25HXParameterViewController27syncModelParamsToEditBufferEv+0x1184', 'bl __ZNK14HXModelCatalog9findModelERK8L6String12eModelOption', '94060dc3'],
  ]},
};

// [vtable symbol + offset from its start, the function found there]
const MAC_VIEW_VTABLE_EVIDENCE = [
  ['__ZTV16XGTextMenuWidget+0x388', '__ZN12XGTextWidget7SetTextEPKcb'],       // the menu's setter, address point + 0x378
  ['__ZTV16XGTextMenuWidget+0x390', '__ZNK12XGTextWidget7GetTextEv'],         // the menu's getter, address point + 0x380
  ['__ZTV27HXModelSelectViewController+0x48', '__ZN27HXModelSelectViewController9onUIEventERK9L6UIEvent'],
  ['__ZTV17HXSliderParamView+0x238', '__ZN17HXSliderParamView14SetValInternalEijb'],
  ['__ZTV18HXLibrarianListBox+0x10', '__ZN18HXLibrarianListBoxD1Ev'],  // the list's destructors: D1, then D0
  ['__ZTV18HXLibrarianListBox+0x18', '__ZN18HXLibrarianListBoxD0Ev'],
];

// The arm64 shapes the operations build and read. Pure pointer arithmetic on the pointers it is given (no Frida
// globals), so the Node replays load it.
function createNamViewAbiMac() {
  const ARRAY = {growth: 8, data: 0x10, capacity: 0x18, begin: 0x1c, end: 0x20, size: 0x28};
  return {
    ARRAY,
    STRING_SIZE: 0x10,
    MENU_TEXT: {set: 0x378, get: 0x380},              // from the vtable's address point
    // An L6Array header at `at` over `count` elements at `data`.
    writeArray(at, vtable, data, count, growth = 1) {
      at.writePointer(vtable); at.add(ARRAY.growth).writeU32(growth);
      at.add(ARRAY.data).writePointer(data); at.add(ARRAY.capacity).writeU32(count);
      at.add(ARRAY.begin).writeU32(0); at.add(ARRAY.end).writeU32(count);
      return at;
    },
    // The 1-based slots of an L6Array<unsigned> (null when it is not one, empty, or longer than 128).
    arraySlots(vector, vtable) {
      if (vector.isNull() || !vector.readPointer().equals(vtable)) return null;
      const begin = vector.add(ARRAY.begin).readU32(), end = vector.add(ARRAY.end).readU32();
      const data = vector.add(ARRAY.data).readPointer();
      if (begin >= end || end - begin > 128 || data.isNull()) return null;
      const slots = [];
      for (let index = begin; index < end; index++) slots.push(data.add(index * 4).readU32() + 1);
      return slots;
    },
    // An empty L6String at `at` (rep null), ready for operator=.
    emptyString(at, vtable) { at.writePointer(vtable); at.add(8).writeU64(0); return at; },
    // The menu's own text accessors (its vtable's entries), whatever function they are.
    menuAccessors(menu) {
      const table = menu.readPointer();
      return {set: table.add(0x378).readPointer(), get: table.add(0x380).readPointer()};
    },
    // A widget's top-left corner in its window (XGWidget::GetAbsPos, read instead of called: evidence widgetOrigin).
    widgetOrigin(widget) {
      const proxy = widget.add(0x68).readPointer().add(0x100).readPointer();
      let at = proxy.isNull() ? widget : proxy, x = 0, y = 0;
      for (let depth = 0; !at.isNull() && depth < 64; depth++) {
        const data = at.add(0x68).readPointer();
        x += data.add(4).readS32(); y += data.add(8).readS32();
        at = data.add(0x18).readPointer();
      }
      return {x, y};
    },
  };
}

// --- The library view (nam_view.js) on HX Edit 3.82 for Mac: its roles by symbol (Mac phase 1, slice 5).
// native_win.js holds the same roles by Windows address. Each entry says how sure the match is:
//   name         the Mac function's name says it is the role (and its arguments match the Windows call)
//   disassembly  read from the Mac code (otool), not from a name alone
//   hypothesis   the best candidate; to be confirmed in a Floor session before anything relies on it
// A role with no Mac entry yet is listed in MAC_VIEW_UNMAPPED with what it needs; its feature stays off.
// Struct offsets (native.layout) are createNamViewLayoutMac above (5b). The window layer (native.ui) and the
// ABI-shaped operations are re-derived for arm64 in 5c: never copied from native_win.js (32-bit, thiscall).

const MAC_VIEW_FUNCTIONS = {
  // role: [symbol, result, arguments after self, how sure]
  findWidget: ['__ZNK8XGWidget9FindChildEjb', 'pointer', ['uint', 'int'], 'name'],
  setVisible: ['__ZN8XGWidget4ShowEbb', 'void', ['int', 'int'], 'name'],
  setEnabled: ['__ZN8XGWidget6EnableEbb', 'void', ['int', 'int'], 'name'],
  redraw: ['__ZN8XGWidget6RedrawEv', 'void', [], 'name'],
  getRadioButton: ['__ZN13XGRadioWidget9GetButtonEj', 'pointer', ['uint'], 'name'],
  isVisible: ['__ZNK8XGWidget9IsVisibleEb', 'uint8', ['int'], 'name'],
  getParent: ['__ZNK8XGWidget9GetParentEv', 'pointer', [], 'name'],
  getValue: ['__ZNK8XGWidget6GetValEv', 'int', [], 'name'],
  setValue: ['__ZN8XGWidget6SetValEibb', 'void', ['int', 'int', 'int'], 'name'],
  handleModelEvent: ['__ZN17HXSliderParamView19OnChildWidgetNotifyEjP8XGWidgetPv', 'void', ['uint', 'pointer', 'pointer'], 'name'],
  appendRow: ['__ZN15XGListBoxWidget10InsertItemEiPKcP7XGImagejiPvjb', 'void',
    ['int', 'pointer', 'pointer', 'uint', 'int', 'pointer', 'uint', 'int'], 'name'],
  getSelectedRows: ['__ZNK15XGListBoxWidget16GetSelectedItemsEPPNS_11LISTBOXITEMEj', 'uint', ['pointer', 'uint'], 'name'],
  selectRow: ['__ZN15XGListBoxWidget10SelectItemEbibb', 'void', ['int', 'int', 'int', 'int'], 'name'],
  clearSelection: ['__ZN15XGListBoxWidget14ClearSelectionEbb', 'void', ['int', 'int'], 'name'],
  clearRows: ['__ZN15XGListBoxWidget5ClearEb', 'void', ['int'], 'name'],
  refreshIrSelection: ['__ZN18HXIRViewController19UpdateSelectedItemsEv', 'void', [], 'name'],
  copyIr: ['__ZN18HXIRViewController9DoCopyIRsEv', 'void', [], 'name'],
  pasteIr: ['__ZN18HXIRViewController10DoPasteIRsERKNS_11IRClipboardEi', 'void', ['pointer', 'int'], 'name'],
  importIr: ['__ZN18HXIRViewController11DoImportIRsEv', 'void', [], 'name'],
  exportIr: ['__ZN18HXIRViewController11DoExportIRsEv', 'void', [], 'name'],
  clearIr: ['__ZN18HXIRViewController10DoClearIRsEv', 'void', [], 'name'],
  clearIrSlots: ['__ZN22L6HelixLibrarianWorker8clearIRsERK7L6ArrayIjE', 'void', ['pointer'], 'name'],
  rebuildModelMenu: ['__ZN17HXSliderParamView9setupMenuEv', 'void', [], 'name'],
  // (orderTabs: configureTab(tab, 1, index) then layoutTab(tab); the Windows call has setDetachedStyle's shape)
  // (5c: setDetachedStyle stores the index calculateDetachedRect places the tab by: MAC_VIEW_OPERATION_EVIDENCE.tabs)
  configureTab: ['__ZN11HXCustomTab16setDetachedStyleEbi', 'void', ['int', 'int'], 'disassembly'],
  layoutTab: ['__ZN11HXCustomTab21calculateDetachedRectEv', 'void', [], 'disassembly'],
  getAnchor: ['__ZNK8XGWidget19GetAutoLayoutAnchorENS_12eOrientationE', 'int', ['int'], 'name'],
  setAnchor: ['__ZN8XGWidget19SetAutoLayoutAnchorENS_12eOrientationEib', 'void', ['int', 'int', 'int'], 'name'],
  // (never called: it returns its XGPoint through x8, which a NativeFunction cannot give it. 5a read x0, wrongly;
  // native.widgetOrigin reads the same fields instead, MAC_VIEW_OPERATION_EVIDENCE.widgetOrigin)
  widgetOrigin: ['__ZNK8XGWidget9GetAbsPosEv', 'void', [], 'disassembly'],
  irRowCount: ['__ZNK15XGListBoxWidget11GetNumItemsEv', 'uint', [], 'name'],
  exportIrRows: ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb', 'void',
    ['pointer', 'pointer', 'uint8'], 'name'],
  // (on Windows reached through [owner]+0x104: that member is the librarian worker)
  deleteFavorites: ['__ZN22L6HelixLibrarianWorker14clearFavoritesERK7L6ArrayIjE', 'void', ['pointer'], 'name'],
};

const MAC_VIEW_SITES = {
  // role: {symbols (every entry point the role's code runs through), self ('x0': the object, 'x1': the first
  // argument), only (the call is the role's only when self is of this kind), how sure}
  irNotification: {symbols: ['__ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant'], sure: 'name'},
  // The deleting destructor calls the base's D2 directly (D1 is a 4-byte branch to it): hooked there, for the library only
  libraryDestroyed: {symbols: ['__ZN19L6TabViewControllerD2Ev'], only: 'libraryController', sure: 'disassembly'},
  // (Windows: one factory, the id first; Mac: the list's own factory, the id its second argument: args[0] below)
  createWidget: {symbols: ['__ZN15HXWidgetFactory21CreateXGListBoxWidgetEjj'], sure: 'name'},
  // D0 (the deleting destructor: how a parent frees the list) runs the destruction itself instead of calling D1, as
  // modelDetach's does: both. With D1 alone the NAM list's end went unseen and the model's detach at quit read the
  // freed list in syncSelection (access violation, slice 6-5 Floor check; MAC_VIEW_OPERATION_EVIDENCE.listDestroyed)
  listDestroyed: {symbols: ['__ZN18HXLibrarianListBoxD1Ev', '__ZN18HXLibrarianListBoxD0Ev'], sure: 'disassembly'},
  widgetNotify: {symbols: ['__ZN8XGWidget24SignalWidgetNotificationEjPv'], sure: 'name'},
  // HXLibrarianViewController::setActiveTab is inlined into its callers (onUIEvent calls the base directly)
  showLibraryTab: {symbols: ['__ZN19L6TabViewController12setActiveTabEi'], only: 'libraryController', sure: 'disassembly'},
  modelMenuBuild: {symbols: ['__ZN17HXSliderParamView9setupMenuEv'], sure: 'name'},
  // D0 runs the destruction itself instead of calling D1: both
  modelDetach: {symbols: ['__ZN17HXSliderParamViewD1Ev', '__ZN17HXSliderParamViewD0Ev'], sure: 'disassembly'},
  // (paramDetach / paramAttach: the parameter view takes its rows off and puts them back with these, the child in x1;
  // MAC_VIEW_OPERATION_EVIDENCE.paramAttach)
  paramDetach: {symbols: ['__ZN8XGWidget11RemoveChildEPS_b'], self: 'x1', sure: 'hypothesis'},
  paramAttach: {symbols: ['__ZN8XGWidget8AddChildEPS_b'], self: 'x1', sure: 'hypothesis'},
  // (the Model's value setter: MAC_VIEW_OPERATION_EVIDENCE.modelLayout)
  modelLayout: {symbols: ['__ZN17HXSliderParamView14SetValInternalEijb'], sure: 'hypothesis'},
  modelActivate: {symbols: ['__ZN17HXSliderParamView10engageEditEv'], sure: 'disassembly'},
  modelEvent: {symbols: ['__ZN17HXSliderParamView19OnChildWidgetNotifyEjP8XGWidgetPv'], sure: 'name'},
  // Every edit-buffer notification, as the model selector gets it (5a hooked the app's handler, whose self is the app:
  // no editor at +0x60 and never the model selector). args: [what, data] (MAC_VIEW_OPERATION_EVIDENCE.editorNotification)
  editorNotification: {symbols: ['__ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant'],
    sure: 'disassembly'},
  modelCatalog: {symbols: ['__ZNK14HXModelCatalog9findModelERK8L6String12eModelOption'], sure: 'disassembly'},
  // args as on Windows: [the out colour (x8, the indirect result), the index (x1)] (MAC_VIEW_OPERATION_EVIDENCE.rowColour)
  irRowColour: {symbols: ['__ZNK18HXLibrarianListBox16GetItemTextColorEi'], args: ['x8', 'x1'], sure: 'disassembly'},
  // (replaced, not only watched: their arm64 signatures. The view's are 32-bit: a void* there is an 'int')
  clearIrSlots: {symbols: ['__ZN22L6HelixLibrarianWorker8clearIRsERK7L6ArrayIjE'], sure: 'name',
    signature: {result: 'void', args: ['pointer', 'pointer']}},
  // InsertItem(int index, char const* label, int id, void* data, unsigned flags): nam_macos.js (retired in 5e) called it so
  menuInsert: {symbols: ['__ZN16XGTextMenuWidget10InsertItemEiPKciPvj'], sure: 'name',
    signature: {result: 'pointer', args: ['pointer', 'int', 'pointer', 'int', 'pointer', 'uint']}},
};

const MAC_VIEW_KINDS = {
  // vtables: an object's first word is its class's vtable + 0x10 (Itanium C++ ABI)
  libraryTabs: ['__ZTV16HXCustomTabGroup+0x10', 'disassembly'],        // HXWidgetFactory::CreateXGRadioWidget stores it
  customTab: ['__ZTV11HXCustomTab+0x10', 'name'],
  modelSelectController: ['__ZTV27HXModelSelectViewController+0x10', 'name'],
  editBufferEditor: ['__ZTV20HelixEditorLibrarian+0x10', 'disassembly'],     // (MAC_VIEW_OPERATION_EVIDENCE.editBufferEditor)
  favorite: ['__ZTVN14HXModelCatalog11FavoriteObjE+0x10', 'name'],
  libraryController: ['__ZTV25HXLibrarianViewController+0x10', 'name'],
  // call sites (return addresses)
  libraryConstructorBind: ['__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x28', 'disassembly'],
  // onUIEvent, UI events 0x12-0x19 (IR transfers): setActiveTab(1) returns here
  transferDispatcher: ['__ZN25HXLibrarianViewController9onUIEventERK9L6UIEvent+0x3a0', 'disassembly'],
};

// Roles that cannot be a plain hook or call on arm64; what each needs before its feature can run on macOS (none left
// after slice 5c).
const MAC_VIEW_UNMAPPED = {
};

// Windows hook sites that are an operation of the adapter on both platforms since 5c (the view calls the operation).
const MAC_VIEW_AS_OPERATIONS = {
  radioBind: 'keepFourthLibraryTab: GetMaxVal answers 2 for the library\'s bind at setTabControllers+0x28 ' +
    '(MAC_VIEW_OPERATION_EVIDENCE.tabBinding), as nam_macos.js did; no radio field is written',
};

// What each of the view's guards stands for on macOS (native_win.js checks reviewed bytes; the Mac build is pinned by
// its hash in prepare_editor_macos.py and resolved by name). A guard not here is false.
const MAC_VIEW_GUARDS = {
  displayFormatter: 'nothing the view hooks: the check stands for "the reviewed build", which the pinned hash gives',
  irRowColour: 'MAC_VIEW_SITES.irRowColour (GetItemTextColor, the colour through x8)',
  favoritesClear: 'removeFavorites: clearFavorites on the app\'s librarian worker, as Clear… of the favorites does',
};

// The symbols the operations call or compare with (each in MAC_VIEW_OPERATION_EVIDENCE).
const MAC_VIEW_OPERATION_SYMBOLS = {
  mutex: '__ZTV7L6Mutex+0x10', trylock: '__ZN7L6Mutex7trylockEv', unlock: '__ZN7L6Mutex6unlockEv',
  uintArray: '__ZTV7L6ArrayIjE+0x10', stringArray: '__ZTV7L6ArrayI8L6StringE+0x10', string: '__ZTV8L6String+0x10',
  assignString: '__ZN8L6StringaSEPKc', destroyString: '__ZN8L6StringD1Ev',
  editApp: '__ZTV14L6HelixEditApp+0x10', librarianWorker: '__ZN14L6HelixEditApp18getLibrarianWorkerEv',
  setText: '__ZN12XGTextWidget7SetTextEPKcb', getText: '__ZNK12XGTextWidget7GetTextEv',
  rowNumber: '__ZNK18HXLibrarianListBox8DrawItemEP13XGDrawContextRK6XGRectPKN15XGListBoxWidget11LISTBOXITEMEib+0x3f4',
  maximum: '__ZNK8XGWidget9GetMaxValEv',
};

// --- native.ui on macOS: the window system, what createNamViewWindowsUi is on Windows. The AppKit half is
// src/window_host_macos.m (in pane-host-macos.dylib); here the view's event codes and the calls it makes.
// Each fact the window layer rests on, from HX Edit 3.82's own Mac code (symbol+offset, instruction, word):
const MAC_VIEW_UI_EVIDENCE = {
  // XGInitPlatformWindow: alloc an XGView, initWithFrame: the window's content rect, setContentView: it. A window's
  // XG coordinates are its content view's.
  contentView: {sure: 'disassembly', at: [
    ['__Z20XGInitPlatformWindowPv+0x24', 'ldr x0, [x8, #0xd10]', 'f9468900'],
    ['__Z20XGInitPlatformWindowPv+0x70', 'ldr x1, [x8, #0xaf8]', 'f9457d01'],
    ['__Z20XGInitPlatformWindowPv+0x98', 'bl 0x100927c14', '941efb25'],
    ['__Z20XGInitPlatformWindowPv+0xb0', 'bl 0x100927c14', '941efb1f'],
  ]},
  // -[XGView XGPointFromEvent:]: local = [self convertPoint:locationInWindow fromView:nil]; x = (int)(local.x - 1),
  // y = (int)(frame.height - local.y - 2), stored through x8. Points, no backing scale.
  eventPoint: {sure: 'disassembly', at: [
    ['-[XGView XGPointFromEvent:]+0x2c', 'ldr x1, [x8, #0x2d0]', 'f9416901'],
    ['-[XGView XGPointFromEvent:]+0x44', 'bl 0x100927c14', '940c847e'],
    ['-[XGView XGPointFromEvent:]+0x5c', 'bl 0x100927c14', '940c8478'],
    ['-[XGView XGPointFromEvent:]+0x60', 'fmov d0, #-1.00000000', '1e7e1000'],
    ['-[XGView XGPointFromEvent:]+0x64', 'fadd d0, d8, d0', '1e602900'],
    ['-[XGView XGPointFromEvent:]+0x68', 'fsub d1, d3, d9', '1e693861'],
    ['-[XGView XGPointFromEvent:]+0x6c', 'fmov d2, #-2.00000000', '1e701002'],
    ['-[XGView XGPointFromEvent:]+0x74', 'fadd d0, d1, d2', '1e622820'],
    ['-[XGView XGPointFromEvent:]+0x7c', 'stp w8, w9, [x20]', '29002688'],
  ]},
  // -[XGView mouseDown:] / rightMouseDown: hand the event's clickCount (x1) to HandleMouseDown(int, bool right, …):
  // a double click is the press with clickCount 2.
  clickCount: {sure: 'disassembly', at: [
    ['-[XGView mouseDown:]+0x1c8', 'bl 0x100927c14', '940c8ec7'],
    ['-[XGView mouseDown:]+0x1cc', 'mov x1, x0', 'aa0003e1'],
    ['-[XGView mouseDown:]+0x1e0', 'bl __ZN18XGWindowPortXGView15HandleMouseDownEibRK7XGPointh', '97effea5'],
    ['-[XGView rightMouseDown:]+0x98', 'mov w2, #0x1', '52800022'],
    ['-[XGView rightMouseDown:]+0xa0', 'bl __ZN18XGWindowPortXGView15HandleMouseDownEibRK7XGPointh', '97effe2b'],
  ]},
  // -[XGView keyDown:] reads the event's keyCode for HandleKeyDown: Escape arrives as kVK_Escape (53).
  keyCode: {sure: 'disassembly', at: [
    ['-[XGView keyDown:]+0x5c', 'bl 0x100927c14', '940c8c2a'],
    ['-[XGView keyDown:]+0xdc', 'bl __ZN18XGWindowPortXGView13HandleKeyDownE6eXGKeyhb', '97effc5a'],
  ]},
  // NSFontFromXGFont: [NSFontManager fontWithFamily:traits:weight:size:], weight 5 (10 when bold), the size the XG
  // font gives (w2) as points.
  font: {sure: 'disassembly', at: [
    ['__ZN18XGWindowPortXGView16NSFontFromXGFontERK6XGFontj+0x20', 'mov x20, x2', 'aa0203f4'],
    ['__ZN18XGWindowPortXGView16NSFontFromXGFontERK6XGFontj+0x90', 'mov w8, #0x5', '528000a8'],
    ['__ZN18XGWindowPortXGView16NSFontFromXGFontERK6XGFontj+0x98', 'csel x4, x9, x8, gt', '9a88c124'],
    ['__ZN18XGWindowPortXGView16NSFontFromXGFontERK6XGFontj+0x9c', 'ucvtf s0, w20', '1e230280'],
    ['__ZN18XGWindowPortXGView16NSFontFromXGFontERK6XGFontj+0xb4', 'bl 0x100927c14', '941c8a69'],
  ]},
};
// What the window layer assumes and only the Floor session settles (MAC-PLAN.md, Floor list).
const MAC_VIEW_UI_HYPOTHESES = [
  'Clicks posted to the queue (postClick) reach HX Edit\'s views as the user\'s own do.',
  'The content view\'s layer tree, rendered (pixels), shows HX Edit\'s panels as the screen does.',
  'The captions the view fits are Roboto 12 (Windows: CreateFontW(-12, "Roboto")).',
  'Mouse moves reach -[NSApplication sendEvent:] while the pointer is over the sidebar\'s edge (the resize cursor).',
];

// HXUIEvent of window_host_macos.m, and its kinds: AppKit's NSEventType numbers, and the host's own above 0xff.
const MAC_UI_EVENT = {type: 0, clickCount: 4, keyCode: 8, buttons: 0xc, x: 0x10, y: 0x14, window: 0x18,
  character: 0x20, keyFlags: 0x24, time: 0x28};
const MAC_UI_KEY = {command: 1, shift: 2, option: 4, control: 8, repeat: 16, pane: 32};
const MAC_UI_KIND = {leftDown: 1, leftUp: 2, rightDown: 3, rightUp: 4, mouseMoved: 5, leftDragged: 6, rightDragged: 7,
  keyDown: 10, wake: 0x100, size: 0x101, resignKey: 0x102, resignApp: 0x103, close: 0x104};
const MAC_UI_INFO = {window: 1, parent: 2, canBeMain: 4, visible: 8, xgView: 16};
const MAC_UI_FONT = {family: 'Roboto', size: 12};

// The window system over a host (the dylib's calls, or a test's), free of Frida globals so replays load it.
// host: setHandler(dispatch(phase, raw) -> swallow), windowInfo(w) -> {flags, w, h} | null, activeWindow(), NULL,
// postClick(w, x, y), wake(w), repaint(w), pixel(w, x, y) -> [r, g, b] | null, cursor(w) -> {x, y} | null,
// resizeCursor(), textWidth(family, text, size) -> number (< 0: no such family), alert(title, text, question) -> bool.
function createNamViewMacUiCore(host) {
  const K = MAC_UI_KIND, I = MAC_UI_INFO;
  // The view's codes (Mac numbers; only the names are shared with Windows). paint, captureChanged, cancelMode,
  // killFocus and ncDestroy never arrive on macOS: AppKit has no such events (a drag ends on resignation of the key
  // window or the app, a close, or a move with the button up).
  const EVENTS = {keyDown: 10, mouseMove: 5, leftDown: 1, leftUp: 2, leftDouble: 0x201, rightDown: 3, rightUp: 4,
    rightDouble: 0x203, size: 0x101, paint: 0x301, activate: 0x102, activateApp: 0x103, captureChanged: 0x302,
    cancelMode: 0x303, killFocus: 0x304, destroy: 0x104, ncDestroy: 0x305};
  const ESCAPE = 53;                                                           // kVK_Escape
  // raw -> {code, wparam} as on Windows: a press with an even clickCount is the double click; a move carries the
  // buttons held (1 left, 2 right); a key its keyCode; a wake is the empty event (code 0); resignations carry 0.
  function translate(raw) {
    switch (raw.type) {
      case K.leftDown: return {code: raw.clickCount > 1 && raw.clickCount % 2 === 0 ? EVENTS.leftDouble : EVENTS.leftDown, wparam: 1};
      case K.rightDown: return {code: raw.clickCount > 1 && raw.clickCount % 2 === 0 ? EVENTS.rightDouble : EVENTS.rightDown, wparam: 2};
      case K.leftUp: return {code: EVENTS.leftUp, wparam: 0};
      case K.rightUp: return {code: EVENTS.rightUp, wparam: 0};
      case K.mouseMoved: case K.leftDragged: case K.rightDragged: return {code: EVENTS.mouseMove, wparam: raw.buttons};
      case K.keyDown: return {code: EVENTS.keyDown, wparam: raw.keyCode};
      case K.wake: return {code: 0, wparam: 0};
      case K.size: return {code: EVENTS.size, wparam: 0};
      case K.resignKey: return {code: EVENTS.activate, wparam: 0};
      case K.resignApp: return {code: EVENTS.activateApp, wparam: 0};
      case K.close: return {code: EVENTS.destroy, wparam: 0};
      default: return null;
    }
  }
  // A key press beyond its code (macOS only; onKeyMessages reads it), null for every other event.
  const keyOf = raw => {
    if (raw.type !== K.keyDown) return null;
    const flag = bit => ((raw.keyFlags || 0) & bit) !== 0, F = MAC_UI_KEY;
    return {character: raw.character ? String.fromCharCode(raw.character) : '', command: flag(F.command), shift: flag(F.shift),
      option: flag(F.option), control: flag(F.control), repeat: flag(F.repeat), pane: flag(F.pane), time: Math.round((raw.time || 0) * 1000)};
  };
  const listeners = [], frames = [];
  let installed = false, captured = null;
  // phase 0 before HX Edit sees the event (each listener's onEnter with a `this` of its own; true: swallow it),
  // phase 1 after (each onLeave with the same `this`). Nested events (a modal loop in a handler) nest their frames.
  function dispatch(phase, raw) {
    if (phase === 1) {
      const frame = frames.pop();
      if (frame) for (const [listener, context] of frame) {
        if (listener.onLeave) try { listener.onLeave.call(context); } catch (error) { console.error('native.ui onLeave: ' + error.stack); }
      }
      return false;
    }
    const frame = [];
    frames.push(frame);
    const known = translate(raw);
    if (!known) return false;
    if (known.code === EVENTS.destroy && captured && raw.window && captured.equals(raw.window)) captured = null;
    let swallowed = false;
    const key = keyOf(raw);
    for (const listener of listeners.slice()) {
      const context = {};
      frame.push([listener, context]);
      if (!listener.onEnter) continue;
      // (after a swallow the rest see the empty event, as on Windows, where it became WM_NULL)
      const event = {code: swallowed ? 0 : known.code, window: raw.window, wparam: known.wparam, x: raw.x, y: raw.y, key,
                     swallow() { swallowed = true; }};
      try { listener.onEnter.call(context, event); } catch (error) { console.error('native.ui onEnter: ' + error.stack); }
    }
    return swallowed;
  }
  const info = window => (window && !window.isNull() ? host.windowInfo(window) : null);
  // An HX Edit window: one of this app's, its content an XGView, no parent window (the J4 rule's "no owner": a pane,
  // an alert or a menu is never taken for it), at least this big.
  const editorWindow = (window, minimumWidth = 0, minimumHeight = 0) => {
    const about = info(window);
    return !!about && (about.flags & (I.xgView | I.parent | I.canBeMain)) === (I.xgView | I.canBeMain) &&
      about.w >= minimumWidth && about.h >= minimumHeight;
  };
  return {
    EVENTS, ESCAPE,
    onEvent(handlers) {
      listeners.push(handlers);
      if (!installed) installed = host.setHandler(dispatch);
      return {detach() { const at = listeners.indexOf(handlers); if (at >= 0) listeners.splice(at, 1); }};
    },
    isRoot: window => { const about = info(window); return !!about && !(about.flags & I.parent); },
    isMainWindow: (window, minimumWidth) => editorWindow(window, minimumWidth),
    editorRoot: (window, minimumWidth, minimumHeight) => editorWindow(window, minimumWidth, minimumHeight) ? window : null,
    activeEditorWindow(minimumWidth, minimumHeight) {
      const window = host.activeWindow();
      return editorWindow(window, minimumWidth, minimumHeight) ? window : host.NULL;
    },
    activeWindow: () => host.activeWindow(),
    // AppKit sends a press's drags and release to its window by itself: capture is the view's claim on the drag,
    // kept here, so another claim fails while one holds, and a closed window gives it up.
    hasCapture: window => !!captured && !!window && captured.equals(window),
    takeCapture(window) {
      if (captured && !captured.equals(window)) return false;
      if (!info(window)) return false;
      captured = window;
      return true;
    },
    releaseCapture() { captured = null; },
    showResizeCursor: () => host.resizeCursor(),
    postClick: (window, x, y) => host.postClick(window, x, y),
    wake: window => host.wake(window),
    repaintWindow: window => host.repaint(window),
    pixels(window, points) {
      if (!info(window)) return null;
      return points.map(([x, y]) => host.pixel(window, x, y));
    },
    cursorIn: window => (info(window) ? host.cursor(window) : null),
    // A caption's width as HX Edit draws it (Roboto, 12 points: one to one with widget units), rounded up; null when
    // Roboto is not there.
    textWidth(text) {
      const width = host.textWidth(MAC_UI_FONT.family, String(text), MAC_UI_FONT.size);
      return width >= 0 ? Math.ceil(width - 1e-9) : null;
    },
    alert: (title, text) => { host.alert(title, text, false); },
    confirm: (title, text) => host.alert(title, text, true) === true,
  };
}

// The core over window_host_macos.m's calls in pane-host-macos.dylib (loaded with the hooks).
function createNamViewMacUi(library = Process.getModuleByName('pane-host-macos.dylib')) {
  const call = (name, result, args) => new NativeFunction(library.getExportByName(name), result, args);
  const setHandler = call('hx_ui_set_handler', 'int', ['pointer']), windowInfo = call('hx_ui_window_info', 'int', ['pointer', 'pointer']);
  const activeWindow = call('hx_ui_active_window', 'pointer', []), postClick = call('hx_ui_post_click', 'int', ['pointer', 'int', 'int']);
  const wake = call('hx_ui_wake', 'int', ['pointer']), repaint = call('hx_ui_repaint', 'int', ['pointer']);
  const pixel = call('hx_ui_pixel', 'int', ['pointer', 'int', 'int', 'pointer']), cursor = call('hx_ui_cursor', 'int', ['pointer', 'pointer']);
  const resizeCursor = call('hx_ui_resize_cursor', 'void', []), textWidth = call('hx_ui_text_width', 'double', ['pointer', 'pointer', 'double']);
  const alert = call('hx_ui_alert', 'int', ['pointer', 'pointer', 'int']);
  const size = Memory.alloc(16), point = Memory.alloc(8), rgb = Memory.alloc(4), E = MAC_UI_EVENT;
  let handler = null;                                   // (kept: the host calls it for as long as HX Edit runs)
  const read = event => ({type: event.add(E.type).readS32(), clickCount: event.add(E.clickCount).readS32(),
    keyCode: event.add(E.keyCode).readS32(), buttons: event.add(E.buttons).readS32(), x: event.add(E.x).readS32(),
    y: event.add(E.y).readS32(), window: event.add(E.window).readPointer(), character: event.add(E.character).readS32(),
    keyFlags: event.add(E.keyFlags).readS32(), time: event.add(E.time).readDouble()});
  return createNamViewMacUiCore({
    NULL,
    setHandler(dispatch) {
      handler = new NativeCallback((phase, event) => (dispatch(phase, read(event)) ? 1 : 0), 'int', ['int', 'pointer']);
      return setHandler(handler) === 1;
    },
    windowInfo(window) {
      const flags = windowInfo(window, size);
      return flags ? {flags, w: size.readDouble(), h: size.add(8).readDouble()} : null;
    },
    activeWindow: () => activeWindow(),
    postClick: (window, x, y) => postClick(window, x, y) === 1,
    wake: window => wake(window) === 1,
    repaint: window => repaint(window) === 1,
    pixel: (window, x, y) => (pixel(window, x, y, rgb) ? [rgb.readU8(), rgb.add(1).readU8(), rgb.add(2).readU8()] : null),
    cursor: window => (cursor(window, point) ? {x: point.readS32(), y: point.add(4).readS32()} : null),
    resizeCursor: () => resizeCursor(),
    textWidth: (family, text, points) => textWidth(Memory.allocUtf8String(family), Memory.allocUtf8String(text), points),
    alert: (title, text, question) => alert(Memory.allocUtf8String(title), Memory.allocUtf8String(text), question ? 1 : 0) === 1,
  });
}

// The one window layer of this script: the host has one handler, so the view (native.ui) and the redo keys share it.
let macWindowLayer = null;
const macUi = () => macWindowLayer || (macWindowLayer = createNamViewMacUi());

// The view calls with the Windows shapes, where a data word is a 32-bit int (appendRow's data: 1 marks a NAM row).
// Where the arm64 signature takes a pointer, a number is passed as that pointer: Frida refuses a number there
// ("expected a pointer", Floor session 2026-12-06, the NAM tab's first render).
function pointerArguments(call, args) {
  const at = args.map((type, index) => (type === 'pointer' ? index + 1 : -1)).filter(index => index > 0);
  if (!at.length) return call;
  return (...values) => {
    for (const index of at) {
      if (typeof values[index] === 'number') values[index] = ptr(values[index]);
    }
    return call(...values);
  };
}

function createNamViewNativeMac(symbols = macSymbols) {
  const { at } = symbols;
  const fn = {};
  for (const [role, [symbol, result, args]] of Object.entries(MAC_VIEW_FUNCTIONS)) {
    if (role === 'widgetOrigin') continue;           // (read, not called: see its entry)
    fn[role] = pointerArguments(new NativeFunction(at(symbol), result, ['pointer', ...args]), args);
  }
  const kind = name => {
    if (!(name in MAC_VIEW_KINDS)) throw new Error(`No Mac class or call site "${name}"`);
    return at(MAC_VIEW_KINDS[name][0]);
  };
  const isA = (object, name) => !object.isNull() && object.readPointer().equals(kind(name));
  const O = MAC_VIEW_OPERATION_SYMBOLS, abi = createNamViewAbiMac(), layout = createNamViewLayoutMac();
  const call = (name, result, args) => new NativeFunction(at(O[name]), result, args);
  const trylock = call('trylock', 'uint8', ['pointer']), unlock = call('unlock', 'void', ['pointer']);
  const assignString = call('assignString', 'pointer', ['pointer', 'pointer']);
  const destroyString = call('destroyString', 'pointer', ['pointer']);
  const librarianWorker = call('librarianWorker', 'pointer', ['pointer']);
  const getText = call('getText', 'pointer', ['pointer']), setText = call('setText', 'void', ['pointer', 'pointer', 'int']);
  const array = (vtable, data, count, growth) => abi.writeArray(Memory.alloc(abi.ARRAY.size), at(O[vtable]), data, count, growth);
  const words = values => {
    const data = Memory.alloc(4 * Math.max(1, values.length));
    values.forEach((value, i) => data.add(4 * i).writeU32(value));
    return data;
  };
  // The view reads args as on Windows: the call's arguments after its object (thiscall's ecx is not in args there).
  // A site with its own `args` names where each comes from ('x8': the indirect result register).
  const after = (args, site, context) => new Proxy({}, {
    get: (_, key) => {
      if (!/^\d+$/.test(key)) return undefined;
      const from = site.args ? site.args[Number(key)] : `x${Number(key) + 1}`;
      return from === 'x8' ? context.x8 : args[Number(from.slice(1))];
    },
    set: (_, key, value) => {
      if (/^\d+$/.test(key) && !site.args) args[Number(key) + 1] = value;
      return true;
    },
  });
  const missing = new Set();
  let mainQueue = null;
  return {
    platform: 'macos',
    complete: true,                // every role, operation and native.ui (5c)
    // The window system, made when the view first asks (it needs pane-host-macos.dylib, loaded with the hooks).
    get ui() { return macUi(); },
    fn,
    layout,
    missing,
    unmapped: MAC_VIEW_UNMAPPED,
    widgetOrigin: widget => abi.widgetOrigin(widget),
    // Run fn on the main queue once the hook's callback that asks has returned (createMainQueueMac): the NAM tab's
    // actions, so HX Edit's code they call reaches the hooks (the import dialog's above all).
    later(fn) { (mainQueue || (mainQueue = createMainQueueMac())).run(fn); },
    attach(name, callbacks) {
      const site = MAC_VIEW_SITES[name];
      if (!site) {
        if (name in MAC_VIEW_AS_OPERATIONS) throw new Error(`"${name}" is an operation on macOS: ${MAC_VIEW_AS_OPERATIONS[name]}`);
        if (!(name in MAC_VIEW_UNMAPPED)) throw new Error(`No Mac hook site "${name}"`);
        missing.add(name);
        return {detach() {}};
      }
      const listeners = site.symbols.map(symbol => macAttach(at(symbol), {
        onEnter(args) {
          this.self = site.self === 'x1' ? args[1] : args[0];
          this.skip = !!site.only && !isA(this.self, site.only);
          if (!this.skip && callbacks.onEnter) callbacks.onEnter.call(this, after(args, site, this.context));
        },
        ...(callbacks.onLeave ? {onLeave(result) { if (!this.skip) callbacks.onLeave.call(this, result); }} : {}),
      }));
      return {detach() { for (const listener of listeners) listener.detach(); }};
    },
    // impl.call(invocation, original, ...args): args as on Windows, self first. The view's signature is the Windows
    // one; the site's own arm64 signature is used, with the same number of arguments.
    replace(name, windows, impl) {
      const site = MAC_VIEW_SITES[name];
      if (!site || !site.signature || site.symbols.length !== 1 || site.only)
        throw new Error(`No single Mac function to replace for "${name}"`);
      const signature = site.signature;
      if (windows.args.length !== signature.args.length) throw new Error(`"${name}" takes ${signature.args.length} arguments on Mac`);
      const target = at(site.symbols[0]);
      const original = new NativeFunction(target, signature.result, signature.args);
      Interceptor.replace(target, new NativeCallback(function (...args) {
        return impl.call(this, original, ...args);
      }, signature.result, signature.args));
      return original;
    },
    is(pointer, name) { return !pointer.isNull() && pointer.equals(kind(name)); },
    isA,
    // A guarded feature runs once its arm64 operation exists (MAC_VIEW_GUARDS says what each stands for).
    guard: name => Object.hasOwn(MAC_VIEW_GUARDS, name),

    // --- Operations (MAC_VIEW_OPERATION_EVIDENCE) ---
    // The library's bind sees a maximum of 2 when its radio has a fourth button (hasFourth(radio)): GetMaxVal, called
    // from setTabControllers+0x28 with the library controller in x19 and the radio in x0, answers 2 instead of 3.
    keepFourthLibraryTab(hasFourth) {
      const bind = kind('libraryConstructorBind');
      return macAttach(at(O.maximum), {
        onEnter() {
          this.bind = this.returnAddress.equals(bind) && isA(this.context.x19, 'libraryController') &&
            hasFourth(this.context.x0);
        },
        onLeave(result) { if (this.bind && result.toInt32() === 3) result.replace(ptr(2)); },
      });
    },
    // Windows numbers the NAM list's rows by their IR slot (native_win.js). The Mac does not: its hook in the middle of
    // HXLibrarianListBox::DrawItem (+0x3f4, the row number's sprintf) broke that routine on a Floor. In Classic, right-click
    // an IR slot > Import closed HX Edit every time before the file dialog opened ("pointer being freed was not
    // allocated" in XGTextCell::SetText under DrawItem, once a null rect in DrawItem), and stock HX Edit 3.82 did not;
    // without the hook it opens. The NAM list's rows keep HX Edit's own numbers (1, 2, 3 ...), and nothing is hooked.
    numberRowsBySlot() {
      return null;
    },
    // The slot check's export file (nam_view exportDiscoverySlot): an absolute POSIX path to a .wav with no '..'
    // segment (the Windows rule asks for a drive letter, so no Mac path passed it: slice 5e-2).
    exportPath: path => typeof path === 'string' && /^\/[^\0]+\.wav$/i.test(path) && !path.split('/').includes('..'),
    // The arguments of the librarian's export of one IR row to a file: {indices, paths, release()}.
    exportArguments(slot, path) {
      const index = words([slot - 1]);
      const string = abi.emptyString(Memory.alloc(abi.STRING_SIZE), at(O.string)), text = Memory.allocUtf8String(path);
      assignString(string, text);
      return {indices: array('uintArray', index, 1), paths: array('stringArray', string, 1),
        release() { destroyString(string); }, keep: [index, text]};
    },
    // The IR array the librarian's Clear takes, of these 1-based slots.
    slotArray(slots) {
      const index = words(slots.map(slot => slot - 1));
      const result = array('uintArray', index, slots.length);
      result.keep = index;
      return result;
    },
    // The 1-based slots of a Clear's IR array, or null when it is not one.
    arraySlots: vector => abi.arraySlots(vector, at(O.uintArray)),
    // Delete HX Edit favorites by id, as its own Clear… does (owner: the model selector's app).
    removeFavorites(owner, ids) {
      if (owner.isNull() || !owner.readPointer().equals(at(O.editApp))) throw new Error('unexpected-favorites-owner');
      fn.deleteFavorites(librarianWorker(owner), array('uintArray', words(ids), ids.length, 8));
    },
    // Try-lock one of the editor's L6Mutexes (recursive, like the Windows mutex): it goes on `held` to be unlocked,
    // or an Error ('unexpected-lock', 'preset-busy').
    tryLock(object, held) {
      if (object.isNull() || !object.readPointer().equals(at(O.mutex))) throw new Error('unexpected-lock');
      if (!trylock(object)) throw new Error('preset-busy');
      held.push(object);
    },
    unlock(object) { unlock(object); },
    // A value menu's text through its own text accessors, when they are XGTextWidget's (a class that overrides them
    // is left alone).
    menuText(menu) {
      const accessors = abi.menuAccessors(menu);
      if (!accessors.get.equals(at(O.getText))) return null;
      const text = getText(menu);
      return text.isNull() ? null : text.readCString();
    },
    setMenuText(menu, text) {
      const accessors = abi.menuAccessors(menu);
      if (!accessors.set.equals(at(O.setText))) return false;
      setText(menu, Memory.allocUtf8String(text), 0);
      return true;
    },
  };
}

// --- The NAM import gate's view of HX Edit for Mac (nam_import.js installNamImport), what createNamImportApiWin is on
// Windows. Each fact from the Mac code (symbol+offset, instruction, word):
// --- Focus Mode and the Workbench (focus_view.js) on HX Edit 3.82 for Mac: its reads by role, the Mac twin of
// native_win.js createFocusViewNativeWin (docs/MAC-PLAN.md, phase 3 slice 3-4).
// The undo manager (L6EdLib_UndoMgr) sits at the editor's +0x3d0, built with 32: it keeps 32 + 1 (the ring's length)
// at its +0x28 and the index of the last step at its +0x2c, so the editor's +0x3f8 and +0x3fc (the index: Floor-read
// since 2-1; Windows' +0x290 / +0x294).
const MAC_FOCUS_EVIDENCE = {
  undoRing: {sure: 'disassembly', at: [
    ['__ZN20HelixEditorLibrarianC2Ev+0x1a8', 'add x27, x20, #0x3d0', '910f429b'],
    ['__ZN20HelixEditorLibrarianC2Ev+0x1b0', 'mov w1, #0x20', '52800401'],
    ['__ZN15L6EdLib_UndoMgrC2EjP13IUndoDelegateP25L6EdLibNotificationCenter+0x48', 'str w8, [x21, #0x18]!', 'b8018ea8'],
    ['__ZN15L6EdLib_UndoMgrC2EjP13IUndoDelegateP25L6EdLibNotificationCenter+0x54', 'add w8, w25, #0x1', '11000728'],
    ['__ZN15L6EdLib_UndoMgrC2EjP13IUndoDelegateP25L6EdLibNotificationCenter+0x58', 'str w8, [x21, #0x10]', 'b90012a8'],
    ['__ZN15L6EdLib_UndoMgr23getCurrentUndoOperationEv+0x20', 'ldr w1, [x19, #0x2c]', 'b9402e61'],
  ]},
  // The look sync (docs/MAC-PLAN.md, "A look change marks the preset unsaved"). undoEditBuffer and redoEditBuffer are
  // three instructions each, side by side: too short to hook, so the functions they branch
  // to, with the editor in x1.
  undoRedo: {sure: 'disassembly', at: [
    ['__ZN20HelixEditorLibrarian14undoEditBufferEv', 'mov x1, x0', 'aa0003e1'],
    ['__ZN20HelixEditorLibrarian14undoEditBufferEv+0x8', 'b __ZN15L6EdLib_UndoMgr6doUndoEP18IL6EditorLibrarian', '140fe657'],
    ['__ZN20HelixEditorLibrarian14redoEditBufferEv', 'mov x1, x0', 'aa0003e1'],
    ['__ZN20HelixEditorLibrarian14redoEditBufferEv+0x8', 'b __ZN15L6EdLib_UndoMgr6doRedoEP18IL6EditorLibrarian', '140fe89c'],
  ]},
  // clearUndoStack: L6EdLib_UndoMgr::clearStack on the undo manager at +0x3d0
  undoClear: {sure: 'disassembly', at: [
    ['__ZN20HelixEditorLibrarian14clearUndoStackEv', 'add x0, x0, #0x3d0', '910f4000'],
    ['__ZN20HelixEditorLibrarian14clearUndoStackEv+0x4', 'b __ZN15L6EdLib_UndoMgr10clearStackEv', '140fe50c'],
  ]},
  // The modified flag: Save Preset asks the editor's vtable +0xc0 (isEditBufferModified); an Undo sets it through +0xc8
  // (setEditBufferModified), which writes one byte of the edit buffer's context.
  modified: {sure: 'disassembly', at: [
    ['__ZN22HXEditorViewController18queryMenuItemStateEiRN5L6App13MenuItemStateE+0x21c', 'ldr x8, [x8, #0xc0]', 'f9406108'],
    ['__ZN15L6EdLib_UndoMgr6doUndoEP18IL6EditorLibrarian+0x4f8', 'ldr x8, [x8, #0xc8]', 'f9406508'],
    ['__ZN15L6EdLib_UndoMgr6doUndoEP18IL6EditorLibrarian+0x500', 'mov w1, #0x1', '52800021'],
    ['__ZN20HelixEditorLibrarian21setEditBufferModifiedEb+0x30', 'bl __ZN22HelixEditBufferContext17setPresetModifiedEb', '94019fd2'],
    ['__ZN22HelixEditBufferContext17setPresetModifiedEb+0x24', 'strb w19, [x20, #0x108]', '39042293'],
  ]},
  // The preset name's unsaved style: updateModifiedState asks +0xc0 too and picks the font. The app posts the undo
  // buffer's change (UndoBuffer_Changed) as UI event 0x2f; the name view's onUIEvent gets it (the id in *x1) and only
  // hands it on.
  presetName: {sure: 'disassembly', at: [
    ['__ZN26HXPresetNameViewController19updateModifiedStateEv+0x9c', 'ldr x8, [x8, #0xc0]', 'f9406108'],
    ['__ZN26HXPresetNameViewController19updateModifiedStateEv+0xb8', 'csel x1, x9, x10, ne', '9a8a1121'],
    ['__ZN14L6HelixEditApp23handleEdLibNotificationERK8L6StringRK9L6VariantPv+0x42c', 'mov w8, #0x2f', '528005e8'],
    ['__ZN14L6HelixEditApp23handleEdLibNotificationERK8L6StringRK9L6VariantPv+0x448', 'bl __ZN5L6App9postEventERK9L6UIEvent', '97febeac'],
    ['__ZN26HXPresetNameViewController9onUIEventERK9L6UIEvent+0x38', 'ldr w8, [x1]', 'b9400028'],
    ['__ZN26HXPresetNameViewController9onUIEventERK9L6UIEvent+0x628', 'bl __ZN16L6ViewController9onUIEventERK9L6UIEvent', '97ed0414'],
  ]},
};
// (cabTabs: HXParameterViewController's Cab A / Cab B tab group, as its handleEdLibNotification's pageslot branch reads it)
const MAC_FOCUS_LAYOUT = Object.freeze({undoIndex: 0x3fc, undoSize: 0x3f8, cabTabs: 0x90, undoChanged: 0x2f});

function createFocusViewNativeMac(symbols = macSymbols) {
  if (Process.arch !== 'arm64' || Process.pointerSize !== 8) throw new Error('Focus Mode requires HX Edit arm64');
  const abi = createNamViewAbiMac(), layout = createNamViewLayoutMac();
  // (the model selector's handler, as the library view's editorNotification site: MAC_VIEW_OPERATION_EVIDENCE)
  const notification = symbols.at('__ZN27HXModelSelectViewController23handleEdLibNotificationERK8L6StringRK9L6Variant');
  return {
    platform: 'macos',
    undoIndex: editor => editor.add(MAC_FOCUS_LAYOUT.undoIndex).readS32(),
    undoSize: editor => editor.add(MAC_FOCUS_LAYOUT.undoSize).readS32(),
    // A widget's id (null when it has no data), its parent, its box in the window (the origin as GetAbsPos sums it)
    widgetId: widget => (layout.widgetHasData(widget) ? layout.widgetId(widget) : null),
    widgetParent: widget => layout.widgetParent(widget),
    widgetBox(widget) {
      const origin = abi.widgetOrigin(widget), size = layout.widgetBox(widget);
      return {x: origin.x, y: origin.y, w: size.w, h: size.h};
    },
    // handleEdLibNotification(this, L6String const& name, L6Variant const& data): the name in x1
    onNotification(callbacks) {
      return macAttach(notification, {
        onEnter(args) { callbacks.onEnter(() => layout.notificationName(args[1])); },
        onLeave() { callbacks.onLeave(); },
      });
    },
    // Classic's Cab A / Cab B tabs of a dual cab (#86). HX Edit keeps which cab is open for editing only in its parameter
    // view's tab group (HXParameterViewController +0x90, an HXCustomTabGroup), not in the edit buffer: the Floor's
    // switch arrives as Device_UIStateChanged {object: "pageslot", attr: 0 | 1} and is put there with SetVal(attr, true,
    // true); a click on Classic's tab sets it too. Either way the view then calls syncToEditBufferFor(dsp, block, cab
    // group, ..., tab), as it does when a block is selected: read() is that call's last word, never memory.
    // choose(tab) is the Floor's own SetVal, on the view that call came from, once its vtable and its tab group's are
    // checked (a closed view is never called). Run on HX Edit's main thread (the Workbench's writes are).
    cabTabs() {
      const sync = symbols.at('__ZN25HXParameterViewController19syncToEditBufferForEiRK8L6StringS2_S2_j');
      const setVal = new NativeFunction(symbols.at('__ZN8XGWidget6SetValEibb'), 'void', ['pointer', 'int', 'bool', 'bool']);
      const viewTable = symbols.at('__ZTV25HXParameterViewController+0x10'), tabsTable = symbols.at('__ZTV16HXCustomTabGroup+0x10');
      let view = null, seen = null;
      const hook = macAttach(sync, {
        onEnter(args) {
          const cab = layout.notificationName(args[3]);
          view = args[0];
          seen = /^cab\d{1,2}$/.test(cab || '') ? {dsp: args[1].toInt32(), block: layout.notificationName(args[2]), cab, tab: args[5].toUInt32() ? 1 : 0} : null;
        },
      });
      return {
        read: () => (seen ? {...seen} : null),
        choose(tab) {
          if (!seen || !view || ![0, 1].includes(tab)) return false;
          if (!view.readPointer().equals(viewTable)) return false;
          const tabs = view.add(MAC_FOCUS_LAYOUT.cabTabs).readPointer();
          if (tabs.isNull() || !tabs.readPointer().equals(tabsTable)) return false;
          setVal(tabs, tab, 1, 1);
          return true;
        },
        detach() { hook.detach(); view = seen = null; },
      };
    },
    chainProbe() { throw new Error('The chain probe is Windows only'); },
    // HX Edit's own Undo and Redo, however asked: onEnter(what, self) with the editor, its answer kept for onLeave(what,
    // kept), as Windows' (look sync, focus_view.js followUndo: at the first look mark only). With them the preset name
    // is drawn again at each change of the undo buffer: after a look mark nothing else in HX Edit for Mac would.
    onUndoRedo(callbacks) {
      const redraw = new NativeFunction(symbols.at('__ZN26HXPresetNameViewController19updateModifiedStateEv'), 'void', ['pointer']);
      const steps = [['undo', '__ZN15L6EdLib_UndoMgr6doUndoEP18IL6EditorLibrarian'],
        ['redo', '__ZN15L6EdLib_UndoMgr6doRedoEP18IL6EditorLibrarian']].map(([what, symbol]) => macAttach(symbols.at(symbol), {
        onEnter(args) { this.kept = callbacks.onEnter(what, args[1]); },
        onLeave() { callbacks.onLeave(what, this.kept); },
      }));
      return [...steps, macAttach(symbols.at('__ZN26HXPresetNameViewController9onUIEventERK9L6UIEvent'), {
        onEnter(args) { this.view = args[1].readU32() === MAC_FOCUS_LAYOUT.undoChanged ? args[0] : null; },
        onLeave() { if (this.view) redraw(this.view); },
      })];
    },
    // The redo keys (upstream #67, focus_view.js redoKey) as native_win.js onKeyMessages gives them: a y or z pressed in
    // HX Edit's main window, seen where the window host sits (-[NSApplication sendEvent:]), before the menu matches it.
    // HX Edit for Mac's own keys (MainMenu.nib): Cmd+Z Undo, Cmd+Shift+Z Redo, no Cmd+Y. Cmd is given as Windows' Ctrl;
    // Option or Control held as its Alt, so neither makes a redo key. A key pressed while one of our panes has the
    // keyboard is the page's own (its undoKey; a text box keeps its own Redo). A key take() answers true for is
    // swallowed: neither HX Edit's view nor its menu gets it.
    onKeyMessages(take, ui = macUi()) {
      const KEYS = {y: 0x59, z: 0x5a};                         // (focusRedoKey's codes: Windows' virtual keys)
      return [ui.onEvent({
        onEnter(event) {
          const key = event.key;
          if (event.code !== ui.EVENTS.keyDown || !key || key.pane || !Object.hasOwn(KEYS, key.character)) return;
          if (!ui.isMainWindow(event.window, 0)) return;
          let taken = false;
          try {
            taken = take({
              isNull: () => false,
              down: () => ({key: KEYS[key.character], lParam: key.repeat ? 0x40000000 : 0, time: key.time}),
              held: () => ({ctrl: key.command, shift: key.shift, alt: key.option || key.control}),
            }, 'send-event');
          } catch (_) { taken = false; }
          if (taken) event.swallow();
        },
      })];
    },
  };
}

const MAC_IMPORT_EVIDENCE = {
  // HXIRViewController::importIRs(const L6Array<L6String>&, int first): the batch in x1 (kept in x20), its bounds at
  // +0x1c / +0x20, its data at +0x10, 16-byte L6Strings (data + index << 4).
  batch: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0x24', 'mov x20, x1', 'aa0103f4'],
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0x2c', 'ldp w8, w9, [x1, #0x1c]', '2943a428'],
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0x2b4', 'ldr x8, [x20, #0x10]', 'f9400a88'],
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0x2bc', 'ldp w9, w10, [x20, #0x1c]', '2943aa89'],
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0x2d4', 'add x25, x8, w9, uxtw #4', '8b295119'],
  ]},
  // Its rows: the controller's list (+0x70) and XGListBoxWidget::GetItemByIndex.
  rows: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0x50', 'ldr x0, [x0, #0x70]', 'f9403800'],
    ['__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi+0xc4', 'bl __ZNK15XGListBoxWidget14GetItemByIndexEj', '97ebd079'],
  ]},
  // DoImportIRs: the dialog's FileDialogInfo at sp+0x40, its extensions ("wav|hir") at +0x20; doFileDialog is its last
  // call (the return address is the epilogue), so the TONE3000 import can be handed over in its place.
  dialog: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2ac', 'add x8, x8, #0x885', '91221508'],
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2b0', 'str x8, [sp, #0x60]', 'f90033e8'],
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2bc', 'add x1, sp, #0x40', '910103e1'],
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2c8', 'bl __ZN16L6ViewController12doFileDialogERKN8McDialog14FileDialogInfoEi', '97ec0401'],
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2cc', 'ldp x29, x30, [sp, #0xa0]', 'a94a7bfd'],
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2dc', 'ret', 'd65f03c0'],
  ]},
  // The dialog's files and a drop both reach importIRs: fileDialogEnded_UIThread with the selected row's slot
  // (+0x100) as first, OnDrop with the row under the pointer. One gate for both, as on Windows.
  callers: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x660', 'ldr x8, [x19, #0xb0]', 'f9405a68'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x664', 'ldr w2, [x8, #0x100]', 'b9410102'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x670', 'bl __ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi', '97fff525'],
    ['__ZN18HXIRViewController6OnDropEP8XGWidgetPK14XGDragDropItemRK12XGDragActioniRb+0x300', 'bl __ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi', '94000060'],
  ]},
  // A cancelled dialog (slice 5f-2, Floor test 4b) reaches importIRs too, with an empty batch. McDialog's completion
  // block calls the delegate (vtable +0x10: L6ViewController::fileDialogEnded through its thunk) with result = (answer
  // == 1, OK) and fills the selection only for OK; an answer of -9999 calls no delegate. fileDialogEnded stores
  // "result" and adds "files" only when it is set, then posts UI event 1 << 16 | 2. HXIRViewController::onUIEvent
  // passes it to L6ViewController::onUIEvent, which calls vtable +0x58 (fileDialogEnded_UIThread) with "dlgID" and the
  // selection, whatever "result" is. DoImportIRs's dialog is id 0; for id 0 with IR rows selected (+0x4b0, the count
  // onUIEvent stores) and no file (selection count +8 = 0), it branches straight to the importIRs call (+0x670), with
  // its empty array: the return address +0x674 marks the cancel.
  cancel: {sure: 'disassembly', at: [
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x28', 'mov x8, #-0x270f', '9284e1c8'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x2c', 'cmp x20, x8', 'eb08029f'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x44', 'cmp x20, #0x1', 'f100069f'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x48', 'b.ne 0x10083fa84', '540000e1'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x64', 'cmp x20, #0x1', 'f100069f'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x68', 'cset w2, eq', '1a9f17e2'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x74', 'ldr x8, [x8, #0x10]', 'f9400908'],
    ['____ZN8McDialog10FileDialogERKNS_14FileDialogInfoEiPNS_26IFileDlgCompletionDelegateE_block_invoke+0x7c', 'blr x8', 'd63f0100'],
    ['__ZN16L6ViewController15fileDialogEndedEibRKN8McDialog19FileDialogSelectionE+0x20', 'mov x21, x2', 'aa0203f5'],
    ['__ZN16L6ViewController15fileDialogEndedEibRKN8McDialog19FileDialogSelectionE+0x27c', 'strb w21, [sp, #0x10]', '390043f5'],
    ['__ZN16L6ViewController15fileDialogEndedEibRKN8McDialog19FileDialogSelectionE+0x284', 'add x1, x1, #0x4e2', '91138821'],
    ['__ZN16L6ViewController15fileDialogEndedEibRKN8McDialog19FileDialogSelectionE+0x328', 'cbz w21, 0x1002773cc', '340013d5'],
    ['__ZN16L6ViewController15fileDialogEndedEibRKN8McDialog19FileDialogSelectionE+0x5c8', 'bl __ZN5L6App9postEventERK9L6UIEvent', '97f8c673'],
    ['__ZN18HXIRViewController9onUIEventERK9L6UIEvent+0x7c', 'cmp w9, #0x10, lsl #12', '7140413f'],
    ['__ZN18HXIRViewController9onUIEventERK9L6UIEvent+0x80', 'b.ne 0x100778224', '54005281'],
    ['__ZN18HXIRViewController9onUIEventERK9L6UIEvent+0x88', 'str w0, [x20, #0x4b0]', 'b904b280'],
    ['__ZN18HXIRViewController9onUIEventERK9L6UIEvent+0xad8', 'bl __ZN16L6ViewController9onUIEventERK9L6UIEvent', '97ebf887'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0x24', 'mov w9, #0x2', '52800049'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0x28', 'movk w9, #0x1, lsl #16', '72a00029'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0x2c', 'cmp w8, w9', '6b09011f'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0xbc', 'add x1, x1, #0x4e2', '91138821'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0xcc', 'cbz w0, 0x100276688', '34000ba0'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0x244', 'add x1, x1, #0x4dc', '91137021'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0x25c', 'ldr x8, [x8, #0x58]', 'f9402d08'],
    ['__ZN16L6ViewController9onUIEventERK9L6UIEvent+0x268', 'blr x8', 'd63f0100'],
    ['__ZN18HXIRViewController11DoImportIRsEv+0x2c4', 'mov w2, #0x0', '52800002'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x11c', 'cbnz w21, 0x100780884', '35003115'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x120', 'ldr w8, [x19, #0x4b0]', 'b944b268'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x124', 'cbz w8, 0x100780884', '340030c8'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x15c', 'ldr w8, [x20, #0x8]', 'b9400a88'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x160', 'cbz w8, 0x1007807a8', '34002808'],
    ['__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x674', 'add x0, sp, #0x58', '910163e0'],
  ]},
};
// [vtable + offset, the function there], as MAC_VIEW_VTABLE_EVIDENCE: the two calls the cancel takes through a vtable.
const MAC_IMPORT_VTABLE_EVIDENCE = [
  ['__ZTV18HXIRViewController+0x68', '__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE'],
  ['__ZTV18HXIRViewController+0xe0', '__ZThn16_N16L6ViewController15fileDialogEndedEibRKN8McDialog19FileDialogSelectionE'],
];
// What the Mac import assumes and only the Floor session settles (MAC-PLAN.md, Floor list).
const MAC_IMPORT_HYPOTHESES = [
  'handleIrImportResults runs on the IR controller as HX Edit\'s import ends (the NAM tab\'s import is over then).',
  'HX Edit\'s drag into the IR list takes .nam files (else a drop of captures never reaches the gate).',
  'The import dialog offers .nam files with the extensions "nam|wav".',
  'Cancel in the import dialog ends as the code reads (fileDialogEnded_UIThread+0x674, an empty batch): the NAM tab\'s Import is free again.',
];
const MAC_IMPORT_SYMBOLS = {
  importIRs: '__ZN18HXIRViewController9importIRsERK7L6ArrayI8L6StringEi',
  doFileDialog: '__ZN16L6ViewController12doFileDialogERKN8McDialog14FileDialogInfoEi',
  dialogReturn: '__ZN18HXIRViewController11DoImportIRsEv+0x2cc',
  dialogEnded: '__ZN18HXIRViewController24fileDialogEnded_UIThreadEiRKN8McDialog19FileDialogSelectionE+0x674',
  importDone: '__ZN18HXIRViewController21handleIrImportResultsERK9L6UIEvent',
  getItem: '__ZNK15XGListBoxWidget14GetItemByIndexEj',
  string: '__ZTV8L6String+0x10',
  stringArray: '__ZTV7L6ArrayI8L6StringE+0x10',
  assignString: '__ZN8L6StringaSEPKc',
  destroyString: '__ZN8L6StringD1Ev',
};
const MAC_IMPORT_DIALOG = {extensions: 0x20, nam: 'nam|wav', ir: 'wav|hir|nam'};
const MAC_IMPORT_STRING = {size: 0x10, rep: 8, length: 4, text: 0x10};

// The paths of an L6Array<L6String> import batch (16-byte strings, rep +8 {byte length +4, text +0x10}: evidence
// string). Free of Frida globals, so replays load it.
function macImportBatchFiles(batch) {
  const A = createNamViewAbiMac().ARRAY, R = MAC_IMPORT_STRING;
  const begin = batch.add(A.begin).readU32(), end = batch.add(A.end).readU32();
  if (end === begin) return [];
  const data = batch.add(A.data).readPointer();
  if (data.isNull()) throw new Error('Could not read the import batch.');
  if (end < begin || end - begin > 128) throw new Error('Select enough consecutive slots within User IR 1–128.');
  const files = [];
  for (let index = begin; index < end; index++) {
    const rep = data.add(index * R.size).add(R.rep).readPointer();
    const length = rep.isNull() ? 0 : rep.add(R.length).readU32();
    const text = rep.isNull() ? NULL : rep.add(R.text).readPointer();
    if (!length || length > 4096 || text.isNull()) throw new Error('Could not read the file or destination slot.');
    files.push(text.readUtf8String(length));
  }
  return files;
}

function createNamImportApiMac(symbols = macSymbols) {
  const { at } = symbols, S = MAC_IMPORT_SYMBOLS, abi = createNamViewAbiMac(), L = createNamViewLayoutMac();
  const native = (name, result, args) => new NativeFunction(at(S[name]), result, args);
  // (inside its own replacement a call to importIRs reaches HX Edit's code; from anywhere else, the gate)
  const importIRs = native('importIRs', 'void', ['pointer', 'pointer', 'int']);
  const doFileDialog = native('doFileDialog', 'void', ['pointer', 'pointer', 'int']);
  const assignString = native('assignString', 'pointer', ['pointer', 'pointer']);
  const destroyString = native('destroyString', 'void', ['pointer']);
  let alertCall = null, dialogEvents = null;
  const strings = paths => {
    const data = Memory.alloc(abi.STRING_SIZE * paths.length), keep = [];
    paths.forEach((path, i) => {
      const text = Memory.allocUtf8String(path);
      keep.push(text);
      assignString(abi.emptyString(data.add(i * abi.STRING_SIZE), at(S.string)), text);
    });
    return {data, keep, release() { paths.forEach((_, i) => destroyString(data.add(i * abi.STRING_SIZE))); }};
  };
  return {
    irRow: native('getItem', 'pointer', ['pointer', 'uint']),
    irList: L.irList,
    rowUsed: L.rowUsed,
    convertsInBatch: true,
    batchFiles: macImportBatchFiles,
    onImportBatch(gate) {
      const cancelled = at(S.dialogEnded);
      Interceptor.replace(at(S.importIRs), new NativeCallback(function (controller, batch, first) {
        // An empty batch from the dialog's end is a cancel (MAC_IMPORT_EVIDENCE.cancel): the gate learns it there, as
        // Windows learns it from GetOpenFileNameW's answer. HX Edit's importIRs is not run with it (as before).
        const A = abi.ARRAY;
        if (this.returnAddress.equals(cancelled) && batch.add(A.end).readU32() === batch.add(A.begin).readU32()) {
          if (dialogEvents) dialogEvents.cancelled(controller);
          return;
        }
        gate(controller, batch, first, (start, files) => {
          // Converted captures go in place of the batch's own paths (L6String operator=), so HX Edit reads the WAVs.
          const given = macImportBatchFiles(batch), A = abi.ARRAY;
          const data = batch.add(A.data).readPointer(), begin = batch.add(A.begin).readU32();
          (files || []).forEach((file, i) => {
            if (file !== given[i]) assignString(data.add((begin + i) * abi.STRING_SIZE), Memory.allocUtf8String(file));
          });
          importIRs(controller, batch, start);
        });
      }, 'void', ['pointer', 'pointer', 'int']));
    },
    onImportDone(done) {
      macAttach(at(S.importDone), {
        onEnter(args) { this.after = done(args[0]); },
        onLeave() { if (this.after) this.after(); },
      });
    },
    // Only the dialog DoImportIRs opens (its return address). The TONE3000 import is handed to importIRs in its place
    // (through the gate, at the transfer's slot); otherwise the dialog offers captures too. Captures chosen there are
    // converted in the gate (convertsInBatch): the dialog's selection is not read here.
    onFileDialog(dialog) {
      dialogEvents = dialog;
      const fromImport = at(S.dialogReturn);
      const nam = Memory.allocUtf8String(MAC_IMPORT_DIALOG.nam), ir = Memory.allocUtf8String(MAC_IMPORT_DIALOG.ir);
      Interceptor.replace(at(S.doFileDialog), new NativeCallback(function (controller, info, flags) {
        if (!this.returnAddress.equals(fromImport)) { doFileDialog(controller, info, flags); return; }
        const plan = dialog.plan();
        if (plan.tone) {
          const tone = plan.tone, files = strings([tone.file]);
          tone.supplied = true;
          try {
            const batch = abi.writeArray(Memory.alloc(abi.ARRAY.size), at(S.stringArray), files.data, 1);
            importIRs(controller, batch, tone.slot - 1);
          } catch (error) {
            tone.error = String(error.message);
          } finally {
            files.release();
          }
          return;
        }
        const field = info.add(MAC_IMPORT_DIALOG.extensions), previous = field.readPointer();
        field.writePointer(plan.nam ? nam : ir);
        try { doFileDialog(controller, info, flags); } finally { field.writePointer(previous); }
      }, 'void', ['pointer', 'pointer', 'int']));
    },
    // Nothing to hook: OnDrop hands the dropped files to importIRs, where the gate converts captures.
    onDrop() {},
    alert(text, title) {
      if (!alertCall) {
        const library = Process.getModuleByName('pane-host-macos.dylib');
        alertCall = new NativeFunction(library.getExportByName('hx_ui_alert'), 'int', ['pointer', 'pointer', 'int']);
      }
      alertCall(Memory.allocUtf8String(title), Memory.allocUtf8String(text), 0);
    },
  };
}

// --- The export observer's view of HX Edit (native_export_observer.js), slice 5e-2: the three entry points it watches
// and how HX Edit 3.82 for Mac lays out what they carry, each from the Mac code (MAC_EXPORT_EVIDENCE: symbol+offset,
// instruction, word; checked against the installed binary by tests/test_mac_export_observer.py, which also reads the
// jump tables of L6Variant's conversions that tie each tag to its read). Needs nativeExportRead and
// NativeExportDecodeError from native_export_observer.js.
const MAC_EXPORT_EVIDENCE = {
  // exportIRs(this, const L6Array<unsigned>& indices, const L6Array<L6String>& paths, bool): x1, x2 (the Windows
  // submission's args[0], args[1]). Bounds +0x1c/+0x20, data +0x10; indices 4 bytes apart, paths 16-byte L6Strings.
  submission: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x20', 'ldp w8, w9, [x1, #0x1c]', '2943a428'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x30', 'ldp w8, w9, [x2, #0x1c]', '2943a448'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x434', 'ldr x10, [x22, #0x10]', 'f9400aca'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x448', 'ldr w8, [x10, w8, uxtw #2]', 'b8685948'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x564', 'ldr x28, [x21, #0x10]', 'f9400abc'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x588', 'add x1, x28, w20, uxtw #4', '8b345381'],
  ]},
  // The job it queues: a dictionary (tag 13) whose "indices" are tag-5 variants (value +8) and "filePaths" tag-10
  // variants holding an L6String* at +8, in variant arrays (tag 12: L6Array at +8, data +0x10, 16-byte elements).
  job: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x4c', 'mov w8, #0xd', '528001a8'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x410', 'mov w25, #0x5', '528000b9'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x450', 'str w8, [sp, #0x18]', 'b9001be8'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x538', 'mov w25, #0xa', '52800159'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x594', 'str x23, [sp, #0x18]', 'f9000ff7'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x458', 'cmp w8, #0xc', '7100311f'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x460', 'ldr x27, [x23, #0x8]', 'f94006fb'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x468', 'ldr x0, [x27, #0x10]', 'f9400b60'],
    ['__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb+0x4e4', 'add x0, x0, w8, uxtw #4', '8b285000'],
  ]},
  // doExportIRs(this, int, const L6Variant& job, L6Variant& result): x2, x3 (args[1], args[2] as on Windows). The
  // result is the job's copy plus "result" (tag 4): -6 when the byte at worker +0x80 is set (the abort flag:
  // "cancelled"), and "detailedResults", an array of dictionaries whose "result" is tag 4 (doExportIRsHelper).
  worker: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x20', 'mov x19, x3', 'aa0303f3'],
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x24', 'mov x21, x2', 'aa0203f5'],
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x3d0', 'ldrb w8, [x20, #0x80]', '39420288'],
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x3d8', 'mov w8, #-0x6', '128000a8'],
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x3e0', 'mov w9, #0x4', '52800089'],
    ['__ZN22L6HelixLibrarianWorker17doExportIRsHelperERK9L6VariantS2_RS0_S3_+0x4f8', 'mov w8, #0x4', '52800088'],
    ['__ZN22L6HelixLibrarianWorker17doExportIRsHelperERK9L6VariantS2_RS0_S3_+0x5ac', 'cmp w8, #0xc', '7100311f'],
  ]},
  // The device the worker talks to: setDeviceID stores it at +0x88; the export reads it there for its
  // "l6device://0x%08x:/ir/%d" address.
  device: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker11setDeviceIDEj', 'str w1, [x0, #0x88]', 'b9008801'],
    ['__ZN22L6HelixLibrarianWorker17doExportIRsHelperERK9L6VariantS2_RS0_S3_+0x4a4', 'ldr w26, [x23, #0x88]', 'b9408afa'],
  ]},
  // L6Variant's tags, read from its conversions: a string is tag 10 (L6String* at +8); int: tag 4 is read as a signed
  // word, tag 5 as an unsigned one (each clamped by the other's conversion); bool: tag 11 is the byte at +8, tag 9 (the
  // empty variant) false. The jump tables these go through are checked by the test, not cited here.
  tags: {sure: 'disassembly', at: [
    ['__ZNK9L6Variantcv8L6StringEv+0x14', 'cmp w8, #0xa', '7100291f'],
    ['__ZNK9L6VariantcviEv+0x78', 'ldr w0, [x8, #0x8]', 'b9400900'],
    ['__ZNK9L6VariantcviEv+0x88', 'ldr w8, [x8, #0x8]', 'b9400908'],
    ['__ZNK9L6VariantcvbEv+0x3c', 'ldrb w8, [x0, #0x8]', '39402008'],
    ['__ZNK9L6VariantcvjEv+0x18', 'cmp w9, #0xb', '71002d3f'],
    ['__ZNK9L6VariantcvjEv+0x9c', 'ldr w0, [x8, #0x8]', 'b9400900'],
  ]},
  // Every notification (UI event 0xe) reaches HandleEdLibNotification(this, const L6String& what, const L6Variant&
  // data): the name's rep +8 {length +4, text +0x10}; the changed row is data's "index" (operator unsigned).
  notification: {sure: 'disassembly', at: [
    ['__ZN18HXIRViewController9onUIEventERK9L6UIEvent+0x104', 'bl __ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant', '94001263'],
    ['__ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant+0x30', 'ldr x22, [x1, #0x8]', 'f9400436'],
    ['__ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant+0x38', 'ldr w9, [x22, #0x4]', 'b94006c9'],
    ['__ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant+0x7c', 'ldr x0, [x22, #0x10]', 'f9400ac0'],
    ['__ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant+0x1cc', 'bl __ZNK9L6VariantcvjEv', '97e2f0cc'],
  ]},
  // The export's UI lock: doExportIRs sets "UILockout" (a tag-11 true) through the editor's vtable +0x88
  // (MAC_EXPORT_VTABLE_EVIDENCE: IL6EditorLibrarian::setDeviceSetting, which calls +0x90 with 0:
  // HelixEditorLibrarian::setDeviceSetting). That posts the string at its +0xdc8 with "onDevice" (false), "isUndo",
  // "setting" and "value"; no "resetAll" (optional, as on Windows). The string is "Device_SettingChanged":
  // HelixEditorLibrarian.cpp's static initialiser assigns it to the object 0x10 past +0x264's address.
  setting: {sure: 'disassembly', at: [
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x1c4', 'mov w8, #0xb', '52800168'],
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x1d0', 'strb w8, [sp, #0x18]', '390063e8'],
    ['__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_+0x1d8', 'ldr x8, [x8, #0x88]', 'f9404508'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xb88', 'strb wzr, [sp, #0x38]', '3900e3ff'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xb90', 'add x1, x1, #0x77e ("onDevice")', '911df821'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xc4c', 'add x1, x1, #0xf49 ("isUndo")', '913d2421'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xcf4', 'add x1, x1, #0x7cc ("setting")', '911f3021'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xd5c', 'add x1, x1, #0x7c2 ("value")', '911f0821'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xdc8', 'add x1, x1, #0xdf0', '9137c021'],
    ['__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j+0xdd8', 'bl __ZN25L6EdLibNotificationCenter16postNotificationERK8L6StringPvRK9L6Variantb', '9408b1ae'],
    ['__GLOBAL__sub_I_HelixEditorLibrarian.cpp+0x264', 'add x19, x19, #0xde0', '91378273'],
    ['__GLOBAL__sub_I_HelixEditorLibrarian.cpp+0x278', 'str x20, [x19, #0x10]!', 'f8010e74'],
    ['__GLOBAL__sub_I_HelixEditorLibrarian.cpp+0x284', 'add x1, x1, #0xef6 ("Device_SettingChanged")', '913bd821'],
  ]},
};
// [vtable + offset, the function there], as MAC_VIEW_VTABLE_EVIDENCE.
const MAC_EXPORT_VTABLE_EVIDENCE = [
  ['__ZTV20HelixEditorLibrarian+0x98', '__ZN18IL6EditorLibrarian16setDeviceSettingERK9L6VariantS2_'],
  ['__ZTV20HelixEditorLibrarian+0xa0', '__ZN20HelixEditorLibrarian16setDeviceSettingERK9L6VariantS2_j'],
];
// What only the Floor settles (MAC-PLAN.md, Floor list).
const MAC_EXPORT_HYPOTHESES = [
  'The Floor\'s device id at worker +0x88 is the one the shared observer\'s automaticSubmit requires.',
  'Device_SettingChanged reaches the IR controller\'s HandleEdLibNotification as UI event 0xe during an export.',
];
const MAC_EXPORT_SYMBOLS = {
  submit: '__ZN22L6HelixLibrarianWorker9exportIRsERK7L6ArrayIjERKS0_I8L6StringEb',
  worker: '__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_',
  inventory: '__ZN18HXIRViewController23HandleEdLibNotificationERK8L6StringRK9L6Variant',
};
const MAC_EXPORT_VARIANT = {value: 8, size: 0x10, empty: 9, string: 10, bool: 11, array: 12, dictionary: 13,
  int: 4, uint: 5, root: 8, node: {key: 8, value: 0x18, left: 0x28, right: 0x30},
  list: {data: 0x10, begin: 0x1c, end: 0x20}, text: {rep: 8, length: 4, chars: 0x10}};
const MAC_EXPORT_WORKER = {cancelled: 0x80, device: 0x88};

// How the observer reads what the entry points carry, free of Frida globals (replays load it).
function createNativeExportDecoderMac() {
  const V = MAC_EXPORT_VARIANT, W = MAC_EXPORT_WORKER;
  const keys = {indices: 'indices', index: 'index', paths: 'filePaths', result: 'result', details: 'detailedResults',
    setting: 'setting', value: 'value', onDevice: 'onDevice', isUndo: 'isUndo', resetAll: 'resetAll'};
  function requireTag(value, tags) {
    if (value.isNull()) throw new NativeExportDecodeError('null-variant');
    const tag = value.readU32();
    if (!tags.includes(tag)) throw new NativeExportDecodeError('unexpected-variant-tag', tag);
  }
  function stringObject(object) {                 // an L6String: rep +8 {length +4, text +0x10}
    const rep = object.add(V.text.rep).readPointer();
    if (rep.isNull()) return '';
    const length = rep.add(V.text.length).readU32();
    if (length > 32767) throw new NativeExportDecodeError('string-too-long');
    const text = rep.add(V.text.chars).readPointer();
    if (text.isNull()) {
      if (length) throw new NativeExportDecodeError('string-missing');
      return '';
    }
    return text.readUtf8String(length);
  }
  function string(value) {
    requireTag(value, [V.string]);
    const object = value.add(V.value).readPointer();
    if (object.isNull()) throw new NativeExportDecodeError('string-missing');
    return stringObject(object);
  }
  // Never call operator[]: its missing-key path inserts an empty variant. Walk bounded nodes without native code.
  function field(value, key, optional = false) {
    return nativeExportRead('field.' + key, () => {
      requireTag(value, [V.dictionary]);
      const rep = value.add(V.value).readPointer();
      if (rep.isNull()) throw new NativeExportDecodeError('dictionary-storage-missing');
      const pending = [rep.add(V.root).readPointer()], seen = new Set();
      let found = null;
      while (pending.length) {
        const node = pending.pop();
        if (node.isNull()) continue;
        const identity = node.toString();
        if (seen.has(identity)) throw new NativeExportDecodeError('dictionary-cycle');
        if (seen.size >= 128) throw new NativeExportDecodeError('dictionary-too-large');
        seen.add(identity);
        if (nativeExportRead('node-key', () => string(node.add(V.node.key))) === keys[key]) {
          if (found !== null) throw new NativeExportDecodeError('duplicate-dictionary-key');
          found = node.add(V.node.value);
        }
        pending.push(node.add(V.node.left).readPointer(), node.add(V.node.right).readPointer());
      }
      if (found !== null) return found;
      if (optional) return null;
      throw new NativeExportDecodeError('missing-dictionary-field');
    });
  }
  function bounds(list, code) {
    const begin = list.add(V.list.begin).readU32(), end = list.add(V.list.end).readU32();
    if (end < begin || end - begin > 128 || begin > 4096) throw new NativeExportDecodeError(code);
    const data = list.add(V.list.data).readPointer();
    return {begin, end, data};
  }
  function array(value) {
    requireTag(value, [V.array]);
    const rep = value.add(V.value).readPointer();
    if (rep.isNull()) throw new NativeExportDecodeError('array-storage-missing');
    const {begin, end, data} = bounds(rep, 'invalid-array-bounds');
    if (data.isNull() && end > begin) throw new NativeExportDecodeError('array-data-missing');
    return Array.from({length: end - begin}, (_, i) => data.add((begin + i) * V.size));
  }
  function integer(value) {
    requireTag(value, [V.int, V.uint]);
    return value.readU32() === V.int ? value.add(V.value).readS32() : value.add(V.value).readU32();
  }
  function boolean(value, optional = false) {
    // Only resetAll may be absent or the empty variant (tag 9, false in operator bool).
    if (optional && value === null) return false;
    if (optional && !value.isNull() && value.readU32() === V.empty) return false;
    requireTag(value, [V.bool]);
    const n = value.add(V.value).readU8();
    if (n !== 0 && n !== 1) throw new NativeExportDecodeError('invalid-boolean');
    return n === 1;
  }
  function vector(list, stride, read) {
    const {begin, end, data} = bounds(list, 'invalid-vector-bounds');
    if (data.isNull() && end > begin) throw new NativeExportDecodeError('vector-data-missing');
    return Array.from({length: end - begin}, (_, i) => read(data.add((begin + i) * stride)));
  }
  return {
    device: worker => worker.add(W.device).readU32(),
    cancelled: worker => worker.add(W.cancelled).readU8() !== 0,
    submission: args => ({indices: nativeExportRead('submission.indices', () => vector(args[0], 4, p => p.readU32())),
      paths: nativeExportRead('submission.paths', () => vector(args[1], V.size, stringObject))}),
    notification: args => nativeExportRead('notification.name', () => stringObject(args[0])),
    changedSlot: args => nativeExportRead('notification.index', () => {
      const index = integer(field(args[1], 'index'));
      if (index < 0 || index >= 128) throw new NativeExportDecodeError('invalid-notification-index', index);
      return index + 1;
    }),
    setting: args => {
      const name = nativeExportRead('setting.name', () => string(field(args[1], 'setting')));
      // Do not log arbitrary setting values (they can contain private data).
      const safeName = /^[A-Za-z0-9_.:-]{1,80}$/.test(name) ? name : '(unclassified)';
      if (name !== 'UILockout') return {name: safeName};
      return {name, value: nativeExportRead('setting.value', () => boolean(field(args[1], 'value'))),
        onDevice: nativeExportRead('setting.onDevice', () => boolean(field(args[1], 'onDevice'))),
        isUndo: nativeExportRead('setting.isUndo', () => boolean(field(args[1], 'isUndo'))),
        resetAll: nativeExportRead('setting.resetAll', () => boolean(field(args[1], 'resetAll', true), true))};
    },
    job: value => ({indices: nativeExportRead('job.indices', () => array(field(value, 'indices')).map(integer)),
      paths: nativeExportRead('job.paths', () => array(field(value, 'paths')).map(string))}),
    result: value => ({result: nativeExportRead('result.overall', () => integer(field(value, 'result'))),
      details: nativeExportRead('result.details', () => array(field(value, 'details')).map(item => integer(field(item, 'result'))))}),
  };
}

function createNativeExportObserverApiMac(symbols = macSymbols) {
  const { at } = symbols;
  return {
    ...createNativeExportDecoderMac(),
    // this.self: the object the hooked method runs on (x0); args: its arguments after it, as on Windows.
    attach: (name, handlers) => macAttach(at(MAC_EXPORT_SYMBOLS[name]), {
      onEnter(args) {
        this.self = args[0];
        if (handlers.onEnter) handlers.onEnter.call(this, [args[1], args[2], args[3]]);
      },
      ...(handlers.onLeave ? {onLeave(retval) { handlers.onLeave.call(this, retval); }} : {}),
    }),
    emit: event => send(event), now: () => Date.now(), identity: p => p.toString(),
    setTimer: (fn, ms) => setTimeout(fn, ms), clearTimer: id => clearTimeout(id),
  };
}
