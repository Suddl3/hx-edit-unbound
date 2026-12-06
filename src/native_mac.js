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

// One table for the scripts loaded together (nam_macos.js, tone_macos.js); read on first use.
const macSymbols = createMacSymbols();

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

// --- The library view (nam_view.js) on HX Edit 3.82 for Mac: its roles by symbol (Mac phase 1, slice 5).
// native_win.js holds the same roles by Windows address. Each entry says how sure the match is:
//   name         the Mac function's name says it is the role (and its arguments match the Windows call)
//   disassembly  read from the Mac code (otool), not from a name alone
//   hypothesis   the best candidate; to be confirmed in a Floor session before anything relies on it
// A role with no Mac entry yet is listed in MAC_VIEW_UNMAPPED with what it needs; its feature stays off.
// Struct offsets (native.layout), the window layer (native.ui) and the ABI-shaped operations are re-derived for
// arm64 in later steps of slice 5: never copied from native_win.js (32-bit, thiscall).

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
  configureTab: ['__ZN11HXCustomTab16setDetachedStyleEbi', 'void', ['int', 'int'], 'hypothesis'],
  layoutTab: ['__ZN11HXCustomTab21calculateDetachedRectEv', 'void', [], 'hypothesis'],
  getAnchor: ['__ZNK8XGWidget19GetAutoLayoutAnchorENS_12eOrientationE', 'int', ['int'], 'name'],
  setAnchor: ['__ZN8XGWidget19SetAutoLayoutAnchorENS_12eOrientationEib', 'void', ['int', 'int', 'int'], 'name'],
  // (an XGPoint {int x, y} comes back in x0 on arm64, not through a pointer as on Windows: see widgetOrigin)
  widgetOrigin: ['__ZNK8XGWidget9GetAbsPosEv', 'uint64', [], 'hypothesis'],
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
  listDestroyed: {symbols: ['__ZN18HXLibrarianListBoxD1Ev'], sure: 'name'},
  widgetNotify: {symbols: ['__ZN8XGWidget24SignalWidgetNotificationEjPv'], sure: 'name'},
  // HXLibrarianViewController::setActiveTab is inlined into its callers (onUIEvent calls the base directly)
  showLibraryTab: {symbols: ['__ZN19L6TabViewController12setActiveTabEi'], only: 'libraryController', sure: 'disassembly'},
  modelMenuBuild: {symbols: ['__ZN17HXSliderParamView9setupMenuEv'], sure: 'name'},
  // D0 runs the destruction itself instead of calling D1: both
  modelDetach: {symbols: ['__ZN17HXSliderParamViewD1Ev', '__ZN17HXSliderParamViewD0Ev'], sure: 'disassembly'},
  paramDetach: {symbols: ['__ZN8XGWidget11RemoveChildEPS_b'], self: 'x1', sure: 'hypothesis'},
  modelActivate: {symbols: ['__ZN17HXSliderParamView10engageEditEv'], sure: 'hypothesis'},
  modelEvent: {symbols: ['__ZN17HXSliderParamView19OnChildWidgetNotifyEjP8XGWidgetPv'], sure: 'name'},
  editorNotification: {symbols: ['__ZN14L6HelixEditApp23handleEdLibNotificationERK8L6StringRK9L6VariantPv'], sure: 'hypothesis'},
  modelCatalog: {symbols: ['__ZNK14HXModelCatalog9findModelERK8L6String12eModelOption'], sure: 'hypothesis'},
  // (replaced, not only watched: their arm64 signatures. The view's are 32-bit: a void* there is an 'int')
  clearIrSlots: {symbols: ['__ZN22L6HelixLibrarianWorker8clearIRsERK7L6ArrayIjE'], sure: 'name',
    signature: {result: 'void', args: ['pointer', 'pointer']}},
  // InsertItem(int index, char const* label, int id, void* data, unsigned flags): nam_macos.js calls it so
  menuInsert: {symbols: ['__ZN16XGTextMenuWidget10InsertItemEiPKciPvj'], sure: 'name',
    signature: {result: 'pointer', args: ['pointer', 'int', 'pointer', 'int', 'pointer', 'uint']}},
};

const MAC_VIEW_KINDS = {
  // vtables: an object's first word is its class's vtable + 0x10 (Itanium C++ ABI)
  libraryTabs: ['__ZTV16HXCustomTabGroup+0x10', 'disassembly'],        // HXWidgetFactory::CreateXGRadioWidget stores it
  customTab: ['__ZTV11HXCustomTab+0x10', 'name'],
  modelSelectController: ['__ZTV27HXModelSelectViewController+0x10', 'name'],
  editBufferEditor: ['__ZTV20HelixEditorLibrarian+0x10', 'hypothesis'],
  favorite: ['__ZTVN14HXModelCatalog11FavoriteObjE+0x10', 'name'],
  libraryController: ['__ZTV25HXLibrarianViewController+0x10', 'name'],
  // call sites (return addresses)
  libraryConstructorBind: ['__ZN19L6TabViewController17setTabControllersER7L6ArrayIP16L6ViewControllerE+0x28', 'disassembly'],
  // onUIEvent, UI events 0x12-0x19 (IR transfers): setActiveTab(1) returns here
  transferDispatcher: ['__ZN25HXLibrarianViewController9onUIEventERK9L6UIEvent+0x3a0', 'disassembly'],
};

// Roles that cannot be a plain hook or call on arm64; what each needs before its feature can run on macOS.
const MAC_VIEW_UNMAPPED = {
  radioBind: 'operation: the Mac limits the library to three tab controllers through GetMaxVal at setTabControllers+0x28 ' +
    '(nam_macos.js), not by writing the radio maximum in the bind',
  irRowColour: 'operation: GetItemTextColor returns its XGColor in registers, not through an out pointer',
  paramAttach: 'no Mac function found for "laid out on attachment" yet',
  modelLayout: 'no Mac function found yet',
};

function createNamViewNativeMac(symbols = macSymbols) {
  const { at } = symbols;
  const fn = {};
  for (const [role, [symbol, result, args]] of Object.entries(MAC_VIEW_FUNCTIONS)) {
    if (role === 'widgetOrigin') continue;
    fn[role] = new NativeFunction(at(symbol), result, ['pointer', ...args]);
  }
  const getAbsPos = new NativeFunction(at(MAC_VIEW_FUNCTIONS.widgetOrigin[0]), 'uint64', ['pointer']);
  const kind = name => {
    if (!(name in MAC_VIEW_KINDS)) throw new Error(`No Mac class or call site "${name}"`);
    return at(MAC_VIEW_KINDS[name][0]);
  };
  const isA = (object, name) => !object.isNull() && object.readPointer().equals(kind(name));
  // The view reads args as on Windows: the call's arguments after its object (thiscall's ecx is not in args there).
  const after = args => new Proxy({}, {
    get: (_, key) => /^\d+$/.test(key) ? args[Number(key) + 1] : undefined,
    set: (_, key, value) => { if (/^\d+$/.test(key)) args[Number(key) + 1] = value; return true; },
  });
  const missing = new Set();
  return {
    platform: 'macos',
    complete: false,               // layout, ui and the operations come in the next steps of slice 5
    fn,
    missing,
    unmapped: MAC_VIEW_UNMAPPED,
    widgetOrigin(widget) {
      const packed = getAbsPos(widget);          // XGPoint {int32 x, int32 y} in x0
      const low = Number(packed.and(0xffffffff)), high = Number(packed.shr(32).and(0xffffffff));
      return {x: low | 0, y: high | 0};
    },
    attach(name, callbacks) {
      const site = MAC_VIEW_SITES[name];
      if (!site) {
        if (!(name in MAC_VIEW_UNMAPPED)) throw new Error(`No Mac hook site "${name}"`);
        missing.add(name);
        return {detach() {}};
      }
      const listeners = site.symbols.map(symbol => Interceptor.attach(at(symbol), {
        onEnter(args) {
          this.self = site.self === 'x1' ? args[1] : args[0];
          this.skip = !!site.only && !isA(this.self, site.only);
          if (!this.skip && callbacks.onEnter) callbacks.onEnter.call(this, after(args));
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
    // The byte guards of native_win.js check what an RVA holds; the Mac build is pinned by its hash and resolved by
    // name. A guarded feature stays off here until its arm64 operation exists (MAC_VIEW_UNMAPPED, next steps).
    guard: () => false,
  };
}
