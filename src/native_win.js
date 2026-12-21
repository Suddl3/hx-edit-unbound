'use strict';

// HX Edit 3.82 for Windows (HX Edit.exe, 32-bit x86, no symbols): what the library view (nam_view.js) calls and hooks,
// by role. The addresses are the RVAs found by static study of the pinned build (SHA-256 f7faac49…); each was moved
// here from nam_view.js unchanged (docs/MAC-PLAN.md, phase 1 slice 2). nam_view.js names a role and never an address,
// a register or a calling convention, so the macOS build can hand it the same roles from native_mac.js.
//
// The contract, shared by both platforms:
//   fn.<name>(self, ...)    the editor's own functions, self first (thiscall here)
//   attach(site, {onEnter, onLeave})   a hook; inside it this.self is the object the call is about
//   replace(site, impl)     impl(original, ...args) runs instead; original(...args) calls HX Edit's own code
//   is(pointer, kind)       whether an object is of a class (its vtable) / a return address is a known call site
//   guard(name)             whether code this platform patches around still has the reviewed bytes
//   ...and the operations whose shape is the ABI's: arrays HX Edit takes, its mutexes, its menu text.

function createNamViewNativeWin() {
  if (Process.arch !== 'ia32') throw new Error('Pinned x86 editor required');
  const base = Process.mainModule.base;
  const address = rva => base.add(rva);
  const method = (rva, type, args) => new NativeFunction(address(rva), type, ['pointer', ...args], 'thiscall');

  const fn = {
    findWidget: method(0x3b7ae0, 'pointer', ['uint', 'int']),
    setVisible: method(0x3bcff0, 'void', ['int', 'int']),
    setEnabled: method(0x3b7940, 'void', ['int', 'int']),
    redraw: method(0x3baa40, 'void', []),
    getRadioButton: method(0x389f30, 'pointer', ['uint']),
    isVisible: method(0x3ba100, 'uint8', ['int']),
    getParent: method(0x3b8790, 'pointer', []),
    getValue: method(0x3b8f20, 'int', []),
    setValue: method(0x3bcb20, 'void', ['int', 'int', 'int']),
    handleModelEvent: method(0x26b690, 'void', ['uint', 'pointer', 'pointer']),
    appendRow: method(0x380940, 'void', ['int', 'pointer', 'pointer', 'int', 'int', 'int', 'int', 'int']),
    getSelectedRows: method(0x3808a0, 'uint', ['pointer', 'uint']),
    selectRow: method(0x3821d0, 'void', ['int', 'int', 'int', 'int']),
    clearSelection: method(0x37f690, 'void', ['int', 'int']),
    clearRows: method(0x37f5b0, 'void', ['int']),
    refreshIrSelection: method(0x20df60, 'void', []),
    copyIr: method(0x20afb0, 'void', []),
    pasteIr: method(0x20b7c0, 'void', ['pointer', 'int']),
    importIr: method(0x20b4b0, 'void', []),
    exportIr: method(0x20b080, 'void', []),
    clearIr: method(0x20aef0, 'void', []),
    // The librarian's Clear of an IR array (replaced below by nam_view's protection; both reach the same code)
    clearIrSlots: method(0x3da2b0, 'void', ['pointer']),
    rebuildModelMenu: method(0x26e680, 'void', []),
    configureTab: method(0x1f77e0, 'void', ['int', 'int']),
    layoutTab: method(0x1f7460, 'void', []),
    getAnchor: method(0x3b7f30, 'int', ['int']),
    setAnchor: method(0x3bbef0, 'void', ['int', 'int', 'int']),
    widgetOrigin: method(0x3b7e00, 'pointer', ['pointer']),
    // The IR list's row count; the librarian's export of IR rows to files (manager, indices, paths, mode)
    irRowCount: method(0x379fb0, 'uint', []),
    exportIrRows: method(0x3f5f40, 'void', ['pointer', 'pointer', 'uint8']),
    // HX Edit's favorites: delete by id (thiscall on [owner]+0x104, with an id array)
    deleteFavorites: method(0x3d9f30, 'void', ['pointer']),
  };
  const constructString = method(0x1a1640, 'pointer', ['pointer', 'int']);
  const destroyString = method(0x1a0120, 'void', []);

  // Hook sites. self: which argument the call is about ('ecx': the thiscall object, 'arg0': the first argument).
  const SITES = {
    irNotification: [0x20c3f0, 'ecx'],     // HXIRViewController's notification handler (IR Changed/Deleted/Renamed, progress)
    libraryDestroyed: [0x214ee0, 'ecx'],   // the library view's destructor ([self+0x5c]: its IR controller)
    createWidget: [0x422b10, 'ecx'],       // the widget factory (args[0]: the class id; returns the widget)
    listDestroyed: [0x401500, 'ecx'],      // the list box's destructor
    widgetNotify: [0x3bd120, 'ecx'],       // a widget's event to its listeners (args[0]: the event)
    radioBind: [0x363f00, 'ecx'],          // the radio group's binding (called by the library constructor)
    showLibraryTab: [0x2156a0, 'ecx'],     // the library's tab switch (args[0]: the tab)
    modelMenuBuild: [0x26e680, 'ecx'],     // HXSliderParamView's menu build
    modelDetach: [0x26aa10, 'ecx'],        // HXSliderParamView's destructor
    paramDetach: [0x3baae0, 'arg0'],       // a parameter widget taken off its parent
    paramAttach: [0x3b5e00, 'ecx'],        // a parameter widget laid out on attachment
    modelLayout: [0x26b9b0, 'ecx'],
    modelActivate: [0x26c440, 'ecx'],      // the row's double-click / Enter: edit or popup
    modelEvent: [0x26b690, 'ecx'],         // HXSliderParamView::onEvent
    editorNotification: [0x218a00, 'ecx'], // edit-buffer notifications to the editor's views (args[0]: the name)
    modelCatalog: [0x3c24e0, 'ecx'],       // the model catalog's lookup
    irRowColour: [0x401ec0, 'ecx'],        // the IR list's text colour getter (args[0]: out colour, args[1]: index)
    clearIrSlots: [0x3da2b0, 'ecx'],
    menuInsert: [0x3ac110, 'ecx'],         // XGTextMenuWidget's item insert
  };
  const KINDS = {
    libraryTabs: 0x915358,                 // the library's tab radio group
    customTab: 0x8c35a0,                   // HXCustomTab
    modelSelectController: 0x8d948c,       // HXModelSelectViewController
    editBufferEditor: 0x963dfc,            // the editor that owns the edit buffer
    favorite: 0x919304,                    // FavoriteObj
    // call sites (return addresses)
    libraryConstructorBind: 0x214de1,      // the library constructor's radio binding
    transferDispatcher: 0x2153b4,          // the IR transfer dispatcher asking for the IR tab
  };
  const GUARDS = {
    // The NAM display formatter's call site (Candidate53 text-only ABI)
    displayFormatter: [[0x26bfed, '8b8b440100008d95f0feffff']],
    irRowColour: [[0x401ec0, '558bec538b5d0c568b750857538bf9c7']],
    // HX Edit's own single-favorite Clear: [edi+8] -> 0x3cf540 (lea eax,[ecx+0x104]) -> 0x3d9f30
    favoritesClear: [[0x3d9f30, '558bec6aff68'], [0x3cf540, '8d8104010000c3'], [0x21b0b5, '8b4f088d45cc50e87f441b008bc8']],
  };
  const UINT_ARRAY = 0x8bb0dc, STRING_ARRAY = 0x8b42ac, LOCK = 0x92dc4c;

  const hex = (at, length) => Array.from(new Uint8Array(address(at).readByteArray(length)),
    b => b.toString(16).padStart(2, '0')).join('');
  function site(name) {
    const entry = SITES[name];
    if (!entry) throw new Error(`No Windows hook site "${name}"`);
    return entry;
  }
  // L6Array<T>: {vt, grow, data, capacity, first, end}
  function array(vtable, data, count, grow = 1) {
    const result = Memory.alloc(24);
    result.writePointer(address(vtable)); result.add(4).writeU32(grow);
    result.add(8).writePointer(data); result.add(12).writeU32(count);
    result.add(16).writeU32(0); result.add(20).writeU32(count);
    return result;
  }
  const kernel32 = Process.getModuleByName('kernel32.dll');
  const waitForObject = new NativeFunction(kernel32.getExportByName('WaitForSingleObject'), 'uint32', ['pointer', 'uint32'], 'stdcall');
  const releaseMutex = new NativeFunction(kernel32.getExportByName('ReleaseMutex'), 'int', ['pointer'], 'stdcall');

  const layout = createNamViewLayoutWin();
  const ui = createNamViewWindowsUi();

  return {
    platform: 'windows',
    fn,
    layout,
    ui,
    // A widget's top-left corner in its window's client coordinates.
    widgetOrigin(widget) {
      const point = Memory.alloc(8);
      fn.widgetOrigin(widget, point);
      return {x: point.readS32(), y: point.add(4).readS32()};
    },
    attach(name, callbacks) {
      const [rva, self] = site(name);
      const handlers = {
        onEnter(args) {
          this.self = self === 'arg0' ? args[0] : this.context.ecx;
          if (callbacks.onEnter) callbacks.onEnter.call(this, args);
        },
      };
      if (callbacks.onLeave) handlers.onLeave = function (result) { callbacks.onLeave.call(this, result); };
      return Interceptor.attach(address(rva), handlers);
    },
    // impl.call(invocation, original, ...args): original(...args) is HX Edit's own function.
    replace(name, signature, impl) {
      const [rva] = site(name);
      const original = new NativeFunction(address(rva), signature.result, signature.args, 'thiscall');
      Interceptor.replace(address(rva), new NativeCallback(function (...args) {
        return impl.call(this, original, ...args);
      }, signature.result, signature.args, 'thiscall'));
      return original;
    },
    is(pointer, kind) {
      if (!(kind in KINDS)) throw new Error(`No Windows class or call site "${kind}"`);
      return !pointer.isNull() && pointer.equals(address(KINDS[kind]));
    },
    // An object of a class: its first word is the class's vtable.
    isA(object, kind) { return !object.isNull() && this.is(object.readPointer(), kind); },
    guard(name) {
      return name in GUARDS && GUARDS[name].every(([at, bytes]) => hex(at, bytes.length / 2) === bytes);
    },
    // The library constructor binds its radio to exactly three controllers: for that bind only, a radio that has a
    // fourth button (hasFourth) reports a maximum of 2, then 3 again (moved from nam_view.js unchanged).
    keepFourthLibraryTab(hasFourth) {
      return this.attach('radioBind', {
        onEnter() {
          if (!this.returnAddress.equals(address(KINDS.libraryConstructorBind))) return;
          const radio = layout.bindingRadio(this.self);
          if (radio.isNull()) return;
          if (!hasFourth(radio)) return;
          const maximum = layout.radioMaximum(radio);
          if (maximum.readS32() !== 3) return;
          this.maximum = maximum;
          maximum.writeS32(2);
        },
        onLeave() {
          if (this.maximum) this.maximum.writeS32(3);
        },
      });
    },
    // The IR renderer formats a row's number from its index; for the NAM list it shows the row's slot instead.
    numberRowsBySlot(list) {
      return Interceptor.attach(address(0x1971e0), {
        onEnter(args) {
          if (this.returnAddress.equals(address(0x401a9f)) && this.context.edi.equals(list())) {
            args[2] = ptr(this.context.esi.add(0x100).readU32() + 1);
          }
        },
      });
    },
    // The arguments of the librarian's export of one IR row to a file: {indices, paths, release()}.
    // The slot check's export file (nam_view exportDiscoverySlot): a Windows path to a .wav, as before the split.
    exportPath: path => typeof path === 'string' && /^[A-Za-z]:\\[^\0]+\.wav$/i.test(path),
    exportArguments(slot, path) {
      const index = Memory.alloc(4); index.writeU32(slot - 1);
      const string = Memory.alloc(8), text = Memory.allocUtf8String(path);
      constructString(string, text, 1);
      return {indices: array(UINT_ARRAY, index, 1), paths: array(STRING_ARRAY, string, 1),
        release() { destroyString(string); }, keep: [index, text]};
    },
    // The IR array the librarian's Clear takes, of these 1-based slots.
    slotArray(slots) {
      const index = Memory.alloc(4 * slots.length);
      slots.forEach((slot, i) => index.add(4 * i).writeU32(slot - 1));
      const result = array(UINT_ARRAY, index, slots.length);
      result.keep = index;
      return result;
    },
    // The 1-based slots of a Clear's IR array, or null when it is not one.
    arraySlots(vector) {
      if (vector.isNull() || !vector.readPointer().equals(address(UINT_ARRAY))) return null;
      const begin = vector.add(16).readU32(), end = vector.add(20).readU32();
      const data = vector.add(8).readPointer();
      if (begin >= end || end - begin > 128 || data.isNull()) return null;
      const slots = [];
      for (let index = begin; index < end; index++) slots.push(data.add(index * 4).readU32() + 1);
      return slots;
    },
    // Delete HX Edit favorites by id, as its own Clear… does (owner: the model selector's owner).
    removeFavorites(owner, ids) {
      const data = Memory.alloc(4 * ids.length);
      ids.forEach((id, i) => data.add(4 * i).writeU32(id));
      fn.deleteFavorites(owner.add(0x104), array(UINT_ARRAY, data, ids.length, 8));
    },
    // Try-lock one of the editor's mutexes (timeout 0): the handle to unlock, or an Error ('unexpected-lock', 'preset-busy').
    tryLock(object, held) {
      if (!object.readPointer().equals(address(LOCK))) throw new Error('unexpected-lock');
      const handle = object.add(4).readPointer().readPointer();
      const status = waitForObject(handle, 0);
      if (status === 0 || status === 0x80) held.push(handle);
      if (status !== 0) throw new Error('preset-busy');
    },
    unlock(handle) { releaseMutex(handle); },
    // A value menu's text through its own virtual getter and setter (they must lie in HX Edit's code).
    menuText(menu) {
      const accessors = menuAccessors(menu);
      if (!accessors) return null;
      const text = accessors.get(menu);
      return text.isNull() ? null : text.readCString();
    },
    setMenuText(menu, text) {
      const accessors = menuAccessors(menu);
      if (!accessors) return false;
      accessors.set(menu, Memory.allocUtf8String(text), 0);
      return true;
    },
  };

  function menuAccessors(menu) {
    const table = menu.readPointer(), setter = table.add(0x1b8).readPointer(), getter = table.add(0x1bc).readPointer();
    const end = base.add(Process.mainModule.size);
    if ([setter, getter].some(entry => entry.compare(base) < 0 || entry.compare(end) >= 0)) return null;
    return {get: new NativeFunction(getter, 'pointer', ['pointer'], 'thiscall'),
            set: new NativeFunction(setter, 'void', ['pointer', 'pointer', 'int'], 'thiscall')};
  }
}

// Where HX Edit for Windows keeps what the library view reads in its objects (32-bit layouts of this build). Pure
// pointer arithmetic on whatever pointers it is given: the Node replays run the view against these exact offsets.
function createNamViewLayoutWin() {
  const string = object => {                      // L6String: rep at +4 {length +4, text +0x10}
    const rep = object.add(4).readPointer();
    if (rep.isNull()) return '';
    const length = rep.add(4).readU32();
    return length > 0 && length < 256 ? rep.add(0x10).readPointer().readUtf8String(length) : '';
  };
  const widgetData = widget => widget.add(0x54).readPointer();
  return {
    // IR list rows (HXIRListItem): the name first, the zero-based slot, whether it holds an IR, flags
    rowUsed: row => row.add(0x10c).readU32() !== 0,
    rowSlot: row => row.add(0x100).readS32() + 1,
    rowExcluded: row => (row.add(0x114).readU32() & 0x10) !== 0,
    rowName: row => row.readUtf8String(),
    rowText: row => row.readCString(),
    rowSignature: (row, length = 256) => row.readCString(length),
    // HXIRViewController: its list, the librarian (IR manager), the clipboard of copied rows
    irList: controller => controller.add(0x3c).readPointer(),
    irManager: controller => controller.add(0x270).readPointer(),
    clipboard: controller => controller.add(0x48),
    clipboardSlots(controller) {
      const start = controller.add(0x58).readU32(), end = controller.add(0x5c).readU32();
      const data = controller.add(0x50).readPointer();
      if (data.isNull() || end < start || end - start > 128) return null;
      return Array.from({length: end - start}, (_, i) => data.add((start + i) * 4).readU32() + 1);
    },
    managerBusy: manager => manager.add(0x40).readU8() !== 0,
    managerDevice: manager => manager.add(0x44).readU32(),
    // ...and its owner, whose editor-librarian (+0x100) the capture store's requests go through (floorStoreEditors)
    managerOwner: manager => manager.add(4).readPointer(),
    ownerEditor: owner => owner.add(0x100).readPointer(),
    // The library view (showLibraryTab's and libraryDestroyed's self) and the radio binding
    libraryWidget: view => view.add(0x10).readPointer(),
    libraryIrController: view => view.add(0x5c).readPointer(),
    bindingRadio: binding => binding.add(0x50).readPointer(),
    radioMaximum: radio => widgetData(radio).add(0x24),          // (an int the caller reads and writes)
    tabIndex: tab => tab.add(0x218).readS32(),
    // Widgets: their data block holds the id, the rectangle, the parent, a geometry proxy and the enabled flag
    widgetHasData: widget => !widgetData(widget).isNull(),
    widgetId: widget => widgetData(widget).readU32(),
    setWidgetId: (widget, id) => widgetData(widget).writeU32(id),
    widgetParent: widget => widgetData(widget).add(0x14).readPointer(),
    widgetProxy: widget => widgetData(widget).add(0xb4).readPointer(),
    widgetBox(widget) {
      const geometry = widgetData(widget);
      const x = geometry.add(4).readS32(), y = geometry.add(8).readS32();
      return { x, y, w: geometry.add(0xc).readS32() - x, h: geometry.add(0x10).readS32() - y };
    },
    widgetEnabledFlag: widget => widgetData(widget).add(0x55),  // (a byte the caller reads and writes)
    setSingleSelection: list => list.add(0x1bc).writeS32(1),
    // colours are stored R,G,B or B,G,R: the list's selected_text_color (0xFFFFA6E6) says which
    listColourOrder: list => list.add(0x98).readU8() === 0xe6 ? [2, 1, 0] : [0, 1, 2],
    // HXSliderParamView: its label's text, its format's display type, its value children (slider, edit box, menu)
    paramLabel(slider) {
      const label = slider.add(0x7c).readPointer();
      if (label.isNull()) return null;
      const text = label.add(0x7c).readPointer();
      return text.isNull() ? null : text.readCString();
    },
    paramDisplayType(slider) {
      const format = slider.add(0x98).readPointer();
      if (format.isNull()) return null;
      const type = format.add(0x10).readPointer();
      return type.isNull() ? null : type.readCString();
    },
    modelMenu: slider => slider.add(0x144).readPointer(),
    modelValueChildren: slider => [0x13c, 0x140, 0x144].map(offset => slider.add(offset).readPointer()),
    // Edit-buffer notifications (editorNotification): the editor, the notification's name
    notificationEditor: view => view.add(0x34).readPointer(),
    notificationName(notification) {
      const data = notification.add(4).readPointer();
      return data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String();
    },
    // The edit buffer: locked (edit buffer, then engine) before its variant tree is read
    presetRoot(editor, lock) {
      lock(editor.add(0x134));
      const engine = editor.add(0x124).readPointer();
      lock(engine.add(0x18));
      const root = engine.add(0x30);
      return root.add(4).readU32() === 6 ? root : null;
    },
    presetHeader(editor) {
      const holder = editor.add(0x140).readPointer();
      return holder.isNull() ? holder : holder.add(0x3c).readPointer();      // (a null holder: null data)
    },
    // The variant tree (Helix Floor library contribution, PR #4): offsets readPresetTree walks
    presetTree: {value: 8, stringRep: 4, stringLength: 4, stringText: 16, arrayData: 8, arrayBounds: [16, 20],
      element: 16, mapRoot: 4, mapNode: {key: 8, value: 24, left: 40, right: 44},
      properties: {data: 12, bounds: [20, 24], pairValue: 16, stride: 4},
      root: {global: 24, nodes: {globalNodes: 68, dsp0: 76, dsp1: 84}, nodeRoot: 4,
        node: {key: 8, properties: 24, left: 68, right: 72}}},
    string,
    // HX Edit favorites: the selector's owner, its model catalog, the catalog's favorites (FavoriteObj)
    favoriteOwner: controller => controller.add(0xc).readPointer(),
    ownerCatalog: owner => owner.add(0x17c).readPointer(),
    catalogFavorites(catalog) {
      const data = catalog.add(0x38).readPointer(), first = catalog.add(0x40).readU32(), end = catalog.add(0x44).readU32();
      if (end < first || end - first > 512 || (data.isNull() && end > first)) return null;
      return Array.from({length: end - first}, (_, i) => data.add(4 * (first + i)).readPointer());
    },
    favoriteEntry(favorite) {
      const model = favorite.add(0x10).readPointer();
      return {id: favorite.add(4).readU32(), name: string(favorite.add(8)), model: model.isNull() ? '' : string(model.add(0x24))};
    },
    // The "index" field of a notification's dictionary (variant tag 13: map nodes, key at +8, value at +24, children
    // at +40/+44), as native_export_observer reads IR notifications; null when absent.
    dictionaryIndex(dictionary) {
      if (dictionary.isNull() || dictionary.readU32() !== 13) return null;
      const rep = dictionary.add(8).readPointer();
      if (rep.isNull()) return null;
      const pending = [rep.add(4).readPointer()];
      for (let seen = 0; pending.length && seen < 64; seen++) {
        const node = pending.pop();
        if (node.isNull()) continue;
        const key = node.add(8);
        if (key.readU32() === 10 && string(key.add(8).readPointer()) === 'index') {
          const value = node.add(24), tag = value.readU32();
          return tag === 4 || tag === 5 ? value.add(8).readS32() : null;
        }
        pending.push(node.add(40).readPointer(), node.add(44).readPointer());
      }
      return null;
    },
  };
}

// The window system around HX Edit's window, as the library view uses it (user32 and gdi32). Moved from nam_view.js
// unchanged; the view asks for what it needs (an event, the main window, a click, a text width) and never names a
// Windows message, handle or structure. Events are HX Edit's own UI-thread messages (DispatchMessageW).
function createNamViewWindowsUi() {
  const user32 = Process.getModuleByName('user32.dll');
  const winApi = (name, type, args) => new NativeFunction(user32.getExportByName(name), type, args, 'stdcall');
  const getClientRect = winApi('GetClientRect', 'int', ['pointer', 'pointer']);
  const getAncestor = winApi('GetAncestor', 'pointer', ['pointer', 'uint']);
  const getCursorPos = winApi('GetCursorPos', 'int', ['pointer']);
  const screenToClient = winApi('ScreenToClient', 'int', ['pointer', 'pointer']);
  const getWindowOwner = winApi('GetWindowThreadProcessId', 'uint', ['pointer', 'pointer']);
  const getWindowRelative = winApi('GetWindow', 'pointer', ['pointer', 'uint']);
  const getActiveWindow = winApi('GetActiveWindow', 'pointer', []);
  const setCapture = winApi('SetCapture', 'pointer', ['pointer']);
  const getCapture = winApi('GetCapture', 'pointer', []);
  const releaseCapture = winApi('ReleaseCapture', 'int', []);
  const setCursor = winApi('SetCursor', 'pointer', ['pointer']);
  const resizeCursor = winApi('LoadCursorW', 'pointer', ['pointer', 'pointer'])(NULL, ptr(32644)); // IDC_SIZEWE
  const postMessage = winApi('PostMessageW', 'int', ['pointer', 'uint', 'pointer', 'pointer']);
  const redrawWindow = winApi('RedrawWindow', 'int', ['pointer', 'pointer', 'pointer', 'uint']);
  const messageBox = winApi('MessageBoxW', 'int', ['pointer', 'pointer', 'pointer', 'uint']);
  const clientRect = Memory.alloc(16), windowOwner = Memory.alloc(4), cursorPoint = Memory.alloc(8);
  const root = window => getAncestor(window, 2);                                        // GA_ROOT
  const client = window => getClientRect(window, clientRect)
    ? {w: clientRect.add(8).readS32(), h: clientRect.add(12).readS32()} : null;
  const ownProcess = window => { windowOwner.writeU32(0); getWindowOwner(window, windowOwner); return windowOwner.readU32() === Process.id; };
  let captionGdi = null, stripGdi = null;
  const EVENTS = {keyDown: 0x100, mouseMove: 0x200, leftDown: 0x201, leftUp: 0x202, leftDouble: 0x203,
    rightDown: 0x204, rightUp: 0x205, rightDouble: 0x206, size: 5, paint: 0xf, activate: 6, activateApp: 0x1c,
    captureChanged: 0x215, cancelMode: 0x1f, killFocus: 8, destroy: 2, ncDestroy: 0x82};
  const ESCAPE = 0x1b;

  return {
    EVENTS, ESCAPE,
    // HX Edit's UI-thread events: handlers.onEnter.call(invocation, event), handlers.onLeave.call(invocation).
    // event: {code, window, wparam, x, y, swallow()}; swallow() turns it into WM_NULL (the editor never sees it).
    onEvent(handlers) {
      const hooks = {
        onEnter(args) {
          if (!handlers.onEnter) return;
          const msg = args[0];
          const position = msg.add(12).readU32();
          const event = {code: msg.add(4).readU32(), window: msg.readPointer(), wparam: msg.add(8).readU32(),
            x: (position << 16) >> 16, y: position >> 16, swallow() { msg.add(4).writeU32(0); }};
          handlers.onEnter.call(this, event);
        },
      };
      if (handlers.onLeave) hooks.onLeave = function () { handlers.onLeave.call(this); };
      return Interceptor.attach(user32.getExportByName('DispatchMessageW'), hooks);
    },
    isRoot: window => root(window).equals(window),
    // HX Edit's main window, at least this wide (its client area): where the sidebar's edge can be dragged.
    isMainWindow(window, minimumWidth) {
      if (!root(window).equals(window)) return false;
      const size = client(window);
      return !!size && size.w >= minimumWidth;
    },
    // The top-level window of this process that holds HX Edit's editor (no owner: never the start-up cover of
    // window_keep.js, a window of this process of the same size owned by it, J4), at least this big; else null.
    editorRoot(window, minimumWidth, minimumHeight) {
      const top = root(window);
      if (!ownProcess(top) || !getWindowRelative(top, 4).isNull()) return null;
      const size = client(top);
      return size && size.w >= minimumWidth && size.h >= minimumHeight ? top : null;
    },
    // The active window when it is HX Edit's main window of this process, at least this big; else NULL.
    activeEditorWindow(minimumWidth, minimumHeight) {
      const window = getActiveWindow();
      if (window.isNull() || !root(window).equals(window)) return NULL;
      const size = client(window);
      if (!size || !ownProcess(window) || size.w < minimumWidth || size.h < minimumHeight) return NULL;
      return window;
    },
    activeWindow: () => getActiveWindow(),
    hasCapture: window => getCapture().equals(window),
    // Take the mouse for a drag: false when another window holds it or it could not be taken.
    takeCapture(window) {
      const captured = getCapture();
      if (!captured.isNull() && !captured.equals(window)) return false;
      setCapture(window);
      return getCapture().equals(window);
    },
    releaseCapture: () => releaseCapture(),
    showResizeCursor: () => setCursor(resizeCursor),
    // A plain left click at a point of the window's client area, posted as the user's own would arrive.
    postClick(window, x, y) {
      const at = ptr(((y & 0xffff) << 16 | (x & 0xffff)) >>> 0);
      postMessage(window, 0x200, NULL, at);          // WM_MOUSEMOVE
      postMessage(window, 0x201, ptr(1), at);        // WM_LBUTTONDOWN, MK_LBUTTON
      postMessage(window, 0x202, NULL, at);          // WM_LBUTTONUP
    },
    // An empty event to the window, so the UI thread runs the view's work soon.
    wake: window => postMessage(window, 0, NULL, NULL),
    // The window painted now (INVALIDATE | ALLCHILDREN | UPDATENOW of its root).
    repaintWindow: window => redrawWindow(root(window), NULL, NULL, 0x0001 | 0x0080 | 0x0100),
    // Pixels from the window's own picture: [r, g, b] or null (unread) per point; null when it has no picture.
    pixels(window, points) {
      if (!stripGdi) {
        const g = Process.getModuleByName('gdi32.dll');
        stripGdi = {getDC: winApi('GetDC', 'pointer', ['pointer']), releaseDC: winApi('ReleaseDC', 'int', ['pointer', 'pointer']),
                    getPixel: new NativeFunction(g.getExportByName('GetPixel'), 'uint32', ['pointer', 'int', 'int'], 'stdcall')};
      }
      const dc = stripGdi.getDC(window);
      if (dc.isNull()) return null;
      try {
        return points.map(([x, y]) => {
          const c = stripGdi.getPixel(dc, x, y);
          return c === 0xffffffff ? null : [c & 0xff, (c >>> 8) & 0xff, (c >>> 16) & 0xff];   // COLORREF 0x00BBGGRR
        });
      } finally { stripGdi.releaseDC(window, dc); }
    },
    // The pointer in the window's client coordinates, or null.
    cursorIn(window) {
      if (!getCursorPos(cursorPoint) || !screenToClient(window, cursorPoint)) return null;
      return {x: cursorPoint.readS32(), y: cursorPoint.add(4).readS32()};
    },
    // A caption's width as HX Edit draws it (Roboto at 12 px, one to one with widget units), or null.
    textWidth(text) {
      if (!captionGdi) {
        const g = Process.getModuleByName('gdi32.dll'), f = (n, r, a) => new NativeFunction(g.getExportByName(n), r, a, 'stdcall');
        const dc = f('CreateCompatibleDC', 'pointer', ['pointer'])(NULL);
        const font = f('CreateFontW', 'pointer', ['int','int','int','int','int','uint','uint','uint','uint','uint','uint','uint','uint','pointer'])(
          -12, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, Memory.allocUtf16String('Roboto'));
        if (dc.isNull() || font.isNull()) return null;
        f('SelectObject', 'pointer', ['pointer','pointer'])(dc, font);
        captionGdi = {dc, extent: f('GetTextExtentPoint32W', 'int', ['pointer','pointer','int','pointer']), size: Memory.alloc(8)};
      }
      const wide = Memory.allocUtf16String(text);
      if (!captionGdi.extent(captionGdi.dc, wide, text.length, captionGdi.size)) return null;
      return captionGdi.size.readS32();
    },
    // A notice over the active window (MB_ICONWARNING), and a Yes/No question whose default is No.
    alert: (title, text) => { messageBox(getActiveWindow(), Memory.allocUtf16String(text), Memory.allocUtf16String(title), 0x30); },
    confirm: (title, text) => messageBox(getActiveWindow(), Memory.allocUtf16String(text), Memory.allocUtf16String(title), 0x134) === 6,
  };
}

// --- The export observer's view of HX Edit (native_export_observer.js): the three entry points it watches and how
// the Windows build lays out the variants they carry. Needs nativeExportRead / NativeExportDecodeError from that file.
function createNativeExportObserverApiWin() {
  if (Process.arch !== 'ia32') throw Error('Pinned x86 editor required');
  const base=Process.mainModule.base;
  const offsets={submit:0x3f5f40,worker:0x3e2b60,inventory:0x20c3f0};
  const keys={indices:'indices',index:'index',paths:'filePaths',result:'result',details:'detailedResults',
    setting:'setting',value:'value',onDevice:'onDevice',isUndo:'isUndo',resetAll:'resetAll'};
  function requireTag(value,tags) {
    if(value.isNull())throw new NativeExportDecodeError('null-variant');
    const tag=value.readU32();
    if(!tags.includes(tag))throw new NativeExportDecodeError('unexpected-variant-tag',tag);
  }
  function field(value,key,optional=false) {
    return nativeExportRead('field.'+key,()=>{
    requireTag(value,[13]);
    // Do not call 5a6ea0: its missing-key path INSERTS an empty variant.
    // Pinned map layout: variant+8 -> rep, rep+4 -> root; node key+8,
    // value+24, children+40/+44. Walk bounded nodes without calling native code.
    const rep=value.add(8).readPointer();
    if(rep.isNull())throw new NativeExportDecodeError('dictionary-storage-missing');
    const pending=[rep.add(4).readPointer()],seen=new Set();let found=null;
    while(pending.length) {
      const node=pending.pop();if(node.isNull())continue;
      const identity=node.toString();
      if(seen.has(identity))throw new NativeExportDecodeError('dictionary-cycle');
      if(seen.size>=128)throw new NativeExportDecodeError('dictionary-too-large');
      seen.add(identity);
      if(nativeExportRead('node-key',()=>string(node.add(8)))===keys[key]) {
        if(found!==null)throw new NativeExportDecodeError('duplicate-dictionary-key');
        found=node.add(24);
      }
      pending.push(node.add(40).readPointer(),node.add(44).readPointer());
    }
    if(found!==null)return found;
    if(optional)return null;
    throw new NativeExportDecodeError('missing-dictionary-field');
    });
  }
  function array(value) {
    requireTag(value,[12]);
    const rep=value.add(8).readPointer();
    if(rep.isNull())throw new NativeExportDecodeError('array-storage-missing');
    const begin=rep.add(16).readU32(),end=rep.add(20).readU32();
    if(end<begin || end-begin>128 || begin>4096)throw new NativeExportDecodeError('invalid-array-bounds');
    const data=rep.add(8).readPointer();
    if(data.isNull() && end>begin)throw new NativeExportDecodeError('array-data-missing');
    return Array.from({length:end-begin},(_,i)=>data.add((begin+i)*16));
  }
  function integer(value) {
    requireTag(value,[4,5]);
    return value.add(8).readS32();
  }
  function boolean(value, optional=false) {
    // Only resetAll may be absent or an explicit empty (tag 9) variant.
    // Candidate20 observed tag 9 here; pinned native bool conversion returns
    // false for it. Do not extend this exemption to required fields.
    if(optional && value===null)return false;
    if(optional && !value.isNull() && value.readU32()===9)return false;
    requireTag(value,[11]);
    const n=value.add(8).readU8();
    if(n!==0 && n!==1)throw new NativeExportDecodeError('invalid-boolean');
    return n===1;
  }
  function stringObject(value) {
    const rep=value.add(4).readPointer();
    if(rep.isNull())return '';
    const length=rep.add(4).readU32();
    if(length>32767)throw new NativeExportDecodeError('string-too-long');
    return rep.add(16).readPointer().readUtf8String(length);
  }
  function string(value) {
    requireTag(value,[10]);
    const text=value.add(8).readPointer();
    if(text.isNull())throw new NativeExportDecodeError('string-missing');
    return stringObject(text);
  }
  function vector(value,stride,read) {
    const begin=value.add(16).readU32(),end=value.add(20).readU32();
    if(end<begin || end-begin>128 || begin>4096)throw new NativeExportDecodeError('invalid-vector-bounds');
    const data=value.add(8).readPointer();
    if(data.isNull() && end>begin)throw new NativeExportDecodeError('vector-data-missing');
    return Array.from({length:end-begin},(_,i)=>read(data.add((begin+i)*stride)));
  }
  return {
    // this.self: the IR manager the hooked method runs on (thiscall: ecx).
    attach:(name,handlers)=>Interceptor.attach(base.add(offsets[name]),{
      onEnter(args){this.self=this.context.ecx;if(handlers.onEnter)handlers.onEnter.call(this,args);},
      ...(handlers.onLeave?{onLeave(retval){handlers.onLeave.call(this,retval);}}:{})}),
    emit:event=>send(event), now:()=>Date.now(),identity:p=>p.toString(),
    setTimer:(fn,ms)=>setTimeout(fn,ms),clearTimer:id=>clearTimeout(id),
    device:p=>p.add(0x44).readU32(),cancelled:p=>p.add(0x40).readU8()!==0,
    submission:args=>({indices:nativeExportRead('submission.indices',()=>vector(args[0],4,p=>p.readU32())),
      paths:nativeExportRead('submission.paths',()=>vector(args[1],8,stringObject))}),
    notification:args=>nativeExportRead('notification.name',()=>stringObject(args[0])),
    changedSlot:args=>nativeExportRead('notification.index',()=>{
      // HX Edit3.82 branches 60c471/60c676/60c700 read dictionary "index"
      // (ccab04), convert it with5a2450, and pass it directly to row methods.
      const index=integer(field(args[1],'index'));
      if(index<0||index>=128)throw new NativeExportDecodeError('invalid-notification-index',index);
      return index+1;
    }),
    setting:args=>{
      const name=nativeExportRead('setting.name',()=>string(field(args[1],'setting')));
      // Do not log arbitrary setting values (they can contain private data).
      const safeName=/^[A-Za-z0-9_.:-]{1,80}$/.test(name)?name:'(unclassified)';
      if(name!=='UILockout')return {name:safeName};
      return {name,value:nativeExportRead('setting.value',()=>boolean(field(args[1],'value'))),
        onDevice:nativeExportRead('setting.onDevice',()=>boolean(field(args[1],'onDevice'))),
        isUndo:nativeExportRead('setting.isUndo',()=>boolean(field(args[1],'isUndo'))),
        resetAll:nativeExportRead('setting.resetAll',()=>boolean(field(args[1],'resetAll',true),true))};
    },
    job:value=>({indices:nativeExportRead('job.indices',()=>array(field(value,'indices')).map(integer)),
      paths:nativeExportRead('job.paths',()=>array(field(value,'paths')).map(string))}),
    result:value=>({result:nativeExportRead('result.overall',()=>integer(field(value,'result'))),
      details:nativeExportRead('result.details',()=>array(field(value,'details')).map(item=>integer(field(item,'result'))))})
  };
}

// --- The NAM import gate's view of HX Edit (nam_import.js installNamImport): the import entry and its completion,
// the IR list's rows, the Win32 file dialog and OLE drops. Moved from nam_import.js unchanged (docs/MAC-PLAN.md,
// slice 5d).
function writeToneImportFile(buffer, capacity, file) {
  if (buffer.isNull() || typeof file !== 'string' || file.includes('\0') || file.length + 2 > capacity) {
    throw new Error('The TONE3000 file path does not fit the import dialog.');
  }
  // HX Edit scans a double-NUL-terminated list even for one selected file.
  // Frida stops writeUtf16String at the first embedded NUL; appending '\0'
  // leaves the second word dirty and can turn old buffer data into a filename.
  buffer.writeUtf16String(file);
  buffer.add((file.length + 1) * 2).writeU16(0);
}

function createNamImportApiWin() {
  if (Process.arch !== 'ia32') throw new Error('Expected the 32-bit HX Edit executable.');
  // OPENFILENAMEW is the 32-bit Windows layout used by HX Edit 3.82.
  const fields = { owner: 4, filter: 12, file: 28, capacity: 32, title: 36,
    titleCapacity: 40, fileOffset: 56, extensionOffset: 58 };
  const openFile = Process.getModuleByName('comdlg32.dll').getExportByName('GetOpenFileNameW');
  const openFileDialog = new NativeFunction(openFile, 'int', ['pointer'], 'stdcall');
  const user32 = Process.getModuleByName('user32.dll');
  const getActiveWindow = new NativeFunction(user32.getExportByName('GetActiveWindow'), 'pointer', [], 'stdcall');
  const messageBox = new NativeFunction(
    user32.getExportByName('MessageBoxW'),
    'int', ['pointer', 'pointer', 'pointer', 'uint'], 'stdcall');
  const base = Process.mainModule.base;
  const importAddress = base.add(0x2123c0);
  const importTypes = ['pointer', 'pointer', 'int'];
  const importFiles = new NativeFunction(importAddress, 'void', importTypes, 'thiscall');
  const L = createNamViewLayoutWin();

  function readStrings(buffer, capacity) {
    const strings = [];
    for (let index = 0; index < capacity;) {
      const end = index;
      while (index < capacity && buffer.add(index * 2).readU16() !== 0) index++;
      if (index === capacity || end === index) break;
      strings.push(buffer.add(end * 2).readUtf16String(index - end));
      index++;
    }
    return strings;
  }
  const alert = (owner, text, title) =>
    messageBox(owner, Memory.allocUtf16String(text), Memory.allocUtf16String(title), 0x10);

  // HX Edit's IDropTarget refuses .nam files (DragEnter 0x368cf0, DragLeave 0x368d70,
  // Drop 0x368ec0). When a drag carries captures, convert them on DragEnter and
  // give HX Edit a shell data object with the WAVs instead, so its own drop
  // handling imports them into the row under the cursor through the import gate.
  function installDrop(drop) {
    const ole32 = Process.getModuleByName('ole32.dll');
    const shell32 = Module.load('shell32.dll');
    const shell = (name, type, args) => new NativeFunction(shell32.getExportByName(name), type, args, 'stdcall');
    const releaseMedium = new NativeFunction(ole32.getExportByName('ReleaseStgMedium'), 'void', ['pointer'], 'stdcall');
    const dragQueryFile = shell('DragQueryFileW', 'uint', ['pointer', 'uint', 'pointer', 'uint']);
    const parseName = shell('SHParseDisplayName', 'int32', ['pointer', 'pointer', 'pointer', 'uint', 'pointer']);
    const lastId = shell('ILFindLastID', 'pointer', ['pointer']);
    const freeId = shell('ILFree', 'void', ['pointer']);
    const createDataObject = shell('SHCreateDataObject', 'int32', ['pointer', 'uint', 'pointer', 'pointer', 'pointer', 'pointer']);
    const dataObjectId = Memory.alloc(16); // IID_IDataObject {0000010e-0000-0000-C000-000000000046}
    dataObjectId.writeByteArray([0x0e, 0x01, 0, 0, 0, 0, 0, 0, 0xc0, 0, 0, 0, 0, 0, 0, 0x46]);
    let dragData = NULL;
    let dragError = null;

    function comCall(object, slot, type, args, ...values) {
      return new NativeFunction(object.readPointer().add(slot * 4).readPointer(), type, ['pointer', ...args], 'stdcall')(object, ...values);
    }

    function draggedFiles(data) {
      const format = Memory.alloc(20); // FORMATETC: CF_HDROP, DVASPECT_CONTENT, TYMED_HGLOBAL
      format.writeU32(15);
      format.add(4).writePointer(NULL);
      format.add(8).writeU32(1);
      format.add(12).writeS32(-1);
      format.add(16).writeU32(1);
      const medium = Memory.alloc(12);
      if (comCall(data, 3, 'int32', ['pointer', 'pointer'], format, medium) !== 0) return [];
      try {
        const files = [];
        const path = Memory.alloc(2 * 1024);
        const hdrop = medium.add(4).readPointer();
        for (let index = 0, count = dragQueryFile(hdrop, 0xffffffff, NULL, 0); index < count; index++) {
          if (dragQueryFile(hdrop, index, path, 1024)) files.push(path.readUtf16String());
        }
        return files;
      } finally {
        releaseMedium(medium);
      }
    }

    function itemId(path) {
      const id = Memory.alloc(Process.pointerSize);
      if (parseName(Memory.allocUtf16String(path), NULL, id, 0, NULL) !== 0) throw new Error(`Could not open ${path}.`);
      return id.readPointer();
    }

    function filesDataObject(files) {
      // convert_batch writes every file of a batch into one folder.
      const ids = [itemId(files[0].slice(0, files[0].lastIndexOf('\\')))];
      try {
        const children = Memory.alloc(Process.pointerSize * files.length);
        files.forEach((file, index) => {
          ids.push(itemId(file));
          children.add(index * Process.pointerSize).writePointer(lastId(ids[ids.length - 1]));
        });
        const object = Memory.alloc(Process.pointerSize);
        if (createDataObject(ids[0], files.length, children, NULL, dataObjectId, object) !== 0) {
          throw new Error('Could not hand the converted captures to HX Edit.');
        }
        return object.readPointer();
      } finally {
        ids.forEach(id => freeId(id));
      }
    }

    function releaseDragData() {
      if (!dragData.isNull()) comCall(dragData, 2, 'uint', []);
      dragData = NULL;
    }

    Interceptor.attach(base.add(0x368cf0), {
      onEnter(args) {
        releaseDragData();
        try {
          const converted = drop.convert(draggedFiles(args[1]));
          if (!converted) return;
          dragData = filesDataObject(converted);
          args[1] = dragData;
        } catch (error) {
          dragError = String(error.message); // shown once the drag has ended
        }
      },
    });
    Interceptor.attach(base.add(0x368ec0), {
      onEnter(args) {
        if (!dragData.isNull()) args[1] = dragData;
      },
      onLeave() { releaseDragData(); },
    });
    Interceptor.attach(base.add(0x368d70), {
      onLeave() {
        releaseDragData();
        if (!dragError) return;
        const text = dragError;
        dragError = null;
        alert(getActiveWindow(), text, 'HX Edit Unbound Import');
      },
    });
  }

  return {
    irRow: new NativeFunction(base.add(0x380610), 'pointer', ['pointer', 'int'], 'thiscall'),
    irList: L.irList,
    rowUsed: L.rowUsed,
    convertsInBatch: false,
    // L6Array<L6String>: data +8 (8-byte entries, the string at +4, its text at string+0x10), first +0x10, end +0x14
    batchFiles(batch) {
      const array = batch.add(8).readPointer();
      const begin = batch.add(0x10).readU32();
      const end = batch.add(0x14).readU32();
      if (end === begin) return [];
      if (array.isNull()) throw new Error('Could not read the import batch.');
      if (end < begin || end - begin > 128) throw new Error('Select enough consecutive slots within User IR 1–128.');
      const files = [];
      for (let i = begin; i < end; i++) {
        const file = array.add(i * 8 + 4).readPointer();
        if (file.isNull()) throw new Error('Could not read the file or destination slot.');
        files.push(file.add(0x10).readPointer().readUtf8String());
      }
      return files;
    },
    onImportBatch(gate) {
      // (convertsInBatch is false: the gate never hands back other files, so HX Edit gets its own batch)
      Interceptor.replace(importAddress, new NativeCallback(function (controller, batch, first) {
        gate(controller, batch, first, at => importFiles(controller, batch, at));
      }, 'void', importTypes, 'thiscall'));
    },
    onImportDone(done) {
      Interceptor.attach(base.add(0x20e020), {
        onEnter() { this.after = done(this.context.ecx); },
        onLeave() { if (this.after) this.after(); },
      });
    },
    onFileDialog(dialog) {
      Interceptor.replace(openFile, new NativeCallback(function (info) {
        if (info.isNull() || info.readU32() < 76) return openFileDialog(info);
        const filterField = info.add(fields.filter);
        const filters = filterField.readPointer();
        if (filters.isNull()) return openFileDialog(info);
        const entries = readStrings(filters, 2048);
        const wav = entries.findIndex((entry, index) => index % 2 && entry.toLowerCase().split(';').includes('*.wav'));
        if (wav < 0) return openFileDialog(info);

        const { nam, tone } = dialog.plan();
        const buffer = info.add(fields.file).readPointer();
        const capacity = info.add(fields.capacity).readU32();
        const title = info.add(fields.title).readPointer();
        const titleCapacity = info.add(fields.titleCapacity).readU32();
        if (tone) {
          const file = tone.file;
          try {
            writeToneImportFile(buffer, capacity, file);
          } catch (error) {
            tone.error = String(error.message);
            return 0;
          }
          const offset = file.lastIndexOf('\\') + 1;
          info.add(fields.fileOffset).writeU16(offset);
          info.add(fields.extensionOffset).writeU16(file.length - 3);
          if (!title.isNull() && file.length - offset < titleCapacity) title.writeUtf16String(file.slice(offset));
          tone.supplied = true;
          return 1;
        }

        if (nam) {
          entries.splice(0, entries.length, 'NAM A2 Lite profiles (*.nam;*.wav)', '*.nam;*.wav', 'All files (*.*)', '*.*');
        } else {
          entries[wav] += ';*.nam';
          entries[wav - 1] = 'Cabinet IRs and NAM profiles (' + entries[wav] + ')';
        }
        const replacement = Memory.allocUtf16String(entries.join('\0') + '\0');
        filterField.writePointer(replacement);
        let result;
        try {
          result = openFileDialog(info);
        } finally {
          filterField.writePointer(filters);
        }
        if (!result) return 0;

        const first = buffer.readUtf16String();
        const multiple = info.add(fields.fileOffset).readU16() > first.length;
        const selected = multiple
          ? readStrings(buffer, capacity).slice(1).map(name => first + '\\' + name)
          : [first];
        try {
          const files = dialog.chosen(selected, { nam, multiple, owner: info.add(fields.owner).readPointer().toUInt32() });
          if (!files) return 0;
          if (files === selected) return result;
          const slash = files[0].lastIndexOf('\\');
          const folder = files[0].slice(0, slash);
          const names = files.map(file => file.slice(slash + 1));
          const value = multiple ? [folder, ...names].join('\0') : files[0];
          if (value.length + 2 > capacity || (!multiple && !title.isNull() && names[0].length + 1 > titleCapacity)) {
            throw new Error('The converted file names are too long for the HX Edit import dialog.');
          }
          buffer.writeUtf16String(value + '\0');
          info.add(fields.fileOffset).writeU16(slash + 1);
          info.add(fields.extensionOffset).writeU16(multiple ? 0 : value.length - 3);
          if (!multiple && !title.isNull()) title.writeUtf16String(names[0]);
        } catch (error) {
          alert(info.add(fields.owner).readPointer(), String(error.message), 'NAM A2 Lite import');
          return 0;
        }
        return result;
      }, 'int', ['pointer'], 'stdcall'));
    },
    onDrop: installDrop,
    alert: (text, title) => { alert(getActiveWindow(), text, title); },
  };
}

// --- Focus Mode and the Workbench (focus_view.js): what its script reads of HX Edit for Windows, by role. Moved from
// focus_view.js unchanged (docs/MAC-PLAN.md, phase 3 slice 3-4: the same addresses, guard, offsets, hook and order);
// native_mac.js createFocusViewNativeMac gives the Mac's. focus_view.js names no address or offset.
// (The notification handler 0x218a00 is hooked by nam_view and tone_view before this script installs, so its
// first bytes are already Frida's jump: it is guarded there, and by the launcher's check of the whole exe.)
// (a function, as everything in this file: a replay may load it more than once)
function focusViewGuardsWin() {
  return Object.freeze({
    '3b7e00': '558bec83ec08568b7508578bf9c70600',   // a widget's origin in the window (as nav_banner uses it)
  });
}

// Research only (options.chainProbe, a copy with res/chain-probe.flag): the edit buffer's chain entries HX Edit itself
// calls go to the trace with their arguments and outcome, so a change made on HX Edit's own screen (its menu's
// "Restore Split", say) can be done the same way here. Reads only; changes nothing; a few hundred lines at most.
function focusChainProbe(base) {
  let budget = 900;
  // A Variant as the edit buffer passes them (target_binding decode): type at +0, the value at +8; a string is a
  // String object there (its representation at +4: length at +4, characters at +16). Else a bare String object.
  const chars = object => {
    const rep = object.add(4).readPointer(); if (rep.isNull()) return null;
    const length = rep.add(4).readU32(); if (length < 1 || length > 128) return null;
    const s = rep.add(16).readPointer().readUtf8String(length); return /^[\x20-\x7e]{1,128}$/.test(s) ? s : null;
  };
  const text = p => {
    try {
      const type = p.readU32();
      if (type === 10) return chars(p.add(8).readPointer());
      if (type === 4) return p.add(8).readS32();
      if (type === 5) return p.add(8).readU32();
      if (type === 8) return Math.round(p.add(8).readFloat() * 1e4) / 1e4;
      if (type === 11) return p.add(8).readU8() !== 0;
      return chars(p);
    } catch (_) { return null; }
  };
  const cell = p => { try { return {type: p.readU32(), value: p.add(8).readU32()}; } catch (_) { return null; } };
  const entries = {
    remove: [0x514bc0, a => ({dsp: a[0].toInt32(), item: text(a[1]), flags: a[2].toUInt32()})],
    add: [0x4ff300, a => ({dsp: a[0].toInt32(), item: text(a[1]), at: cell(a[2]), flags: a[3].toUInt32()})],
    move: [0x5123c0, a => ({dsp: a[0].toInt32(), item: text(a[1]), at: cell(a[2]), flags: a[3].toUInt32()})],
    paste: [0x513620, a => ({store: a[0].toInt32(), dsp: a[1].toInt32(), at: cell(a[2]), flags: a[3].toUInt32()})],
    write: [0x5178c0, a => ({dsp: a[0].toInt32(), group: text(a[1]), key: text(a[2]), value: text(a[3]) ?? cell(a[3]), flags: a[4].toUInt32()})],
  };
  for (const [name, [rva, read]] of Object.entries(entries)) {
    Interceptor.attach(base.add(rva), {
      onEnter(args) {
        this.seen = null;
        if (budget <= 0) return;
        try {
          const seen = read(args);
          // (a value write is kept only for the routing — the path's shape, its ends, positions, the cursor — and for
          // what the Bypass and controllers / Snapshot values tabs show: the controller, footswitch and snapshot sections)
          // (any write to the preset's own tree, dsp -1, is kept too)
          if (name === 'write' && seen.dsp !== -1 && !(typeof seen.key === 'string' && /^@(topology|input|output|position|path|cursor)/.test(seen.key)) &&
              !(typeof seen.group === 'string' && /^(controller|footswitch|snapshot[0-7])$/.test(seen.group)) &&
              !(typeof seen.key === 'string' && /@(controller|min|max|cc|snapshot_disable|fs_)/.test(seen.key))) return;
          this.seen = seen;
        } catch (_) { /* unreadable: not reported */ }
      },
      onLeave(result) {
        if (!this.seen || budget-- <= 0) return;
        send({type: 'toneTrace', reason: 'chain-probe', call: name, ...this.seen, result: result.toInt32()});
      },
    });
  }
  // The edit buffer's other entries a controller assignment may go through (not readers: +0x84/+0x88 run all the
  // time): each call with its first arguments as numbers and text, 25 per entry at most.
  const table = base.add(0x963dfc), plain = [0x8c, 0x90, 0x94, 0x98, 0x9c, 0xcc, 0xd0, 0xdc, 0xe0, 0xe4, 0xe8, 0xec, 0xf0, 0xf4, 0xf8, 0xfc,
    0x100, 0x104, 0x108, 0x10c, 0x110, 0x114, 0x118, 0x11c, 0x120, 0x124, 0x128, 0x12c, 0x130, 0x134, 0x138];
  const hooked = new Set(Object.values(entries).map(([rva]) => rva));
  for (const slot of plain) {
    const target = table.add(slot).readPointer(), rva = target.sub(base).toInt32();
    if (hooked.has(rva) || rva < 0x400000 || rva > 0x600000) continue;
    hooked.add(rva);
    let left = 60;
    try { Interceptor.attach(target, {
      onEnter(args) {
        if (left <= 0 || budget <= 0) { this.skip = true; return; }
        this.skip = false;
        const seen = [];
        for (let i = 0; i < 5; i++) { try { const t = text(args[i]); seen.push(t !== null ? t : args[i].toInt32()); } catch (_) { seen.push(null); } }
        this.seen = seen;
      },
      onLeave(result) {
        if (this.skip || left-- <= 0 || budget-- <= 0) return;
        send({type: 'toneTrace', reason: 'chain-probe', call: '+0x' + slot.toString(16), rva: '0x' + rva.toString(16), args: this.seen, result: result.toInt32()});
      },
    }); } catch (error) { send({type: 'toneTrace', reason: 'chain-probe', stage: 'not-hooked', slot: '+0x' + slot.toString(16), error: String(error.message)}); }
  }
  send({type: 'toneTrace', reason: 'chain-probe', stage: 'on'});
}

function createFocusViewNativeWin() {
  if (Process.arch !== 'ia32' || Process.pointerSize !== 4) throw new Error('Focus Mode requires HX Edit x86');
  const base = Process.mainModule.base;
  for (const [rva, hex] of Object.entries(focusViewGuardsWin())) {
    const bytes = new Uint8Array(base.add(parseInt(rva, 16)).readByteArray(hex.length / 2));
    const actual = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    if (actual !== hex) throw new Error(`Focus Mode native byte guard failed at ${rva}`);
  }
  const widgetOrigin = new NativeFunction(base.add(0x3b7e00), 'pointer', ['pointer', 'pointer'], 'thiscall');
  const point = Memory.alloc(8);
  const geometryOf = widget => widget.add(0x54).readPointer();   // a widget's data: its id, rectangle and parent
  function eventName(value) {
    const data = value.add(4).readPointer();
    return data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String();
  }
  return {
    platform: 'windows',
    // HX Edit's undo position: the index of the last step in its ring of undo records (editor +0x294), the ring's
    // length (+0x290, 33)
    undoIndex: editor => editor.add(0x294).readS32(),
    undoSize: editor => editor.add(0x290).readS32(),
    // A widget's id (its view's four letters; null when it has no data), its parent, its box in the window
    widgetId(widget) {
      const geometry = geometryOf(widget);
      return geometry.isNull() ? null : geometry.readU32();
    },
    widgetParent: widget => geometryOf(widget).add(0x14).readPointer(),
    widgetBox(widget) {
      const geometry = geometryOf(widget);
      widgetOrigin(widget, point);
      return {x: point.readS32(), y: point.add(4).readS32(),
              w: geometry.add(12).readS32() - geometry.add(4).readS32(), h: geometry.add(16).readS32() - geometry.add(8).readS32()};
    },
    // The editor's notifications as the model selector gets them: onEnter(name) with name() reading the notification's
    // name (it throws when it cannot), onLeave(). Returns the hook (detach()).
    onNotification(callbacks) {
      return Interceptor.attach(base.add(0x218a00), {
        onEnter(args) { callbacks.onEnter(() => eventName(args[0])); },
        onLeave() { callbacks.onLeave(); },
      });
    },
    // HX Edit's own Undo (vtbl+0xdc = 0x51aaf0) and Redo (+0xe0 = 0x514bb0), however asked (its menu, keys, toolbar,
    // the Workbench): onEnter(what, self) with the editor it was called on (ecx), its answer kept for onLeave(what,
    // kept). Returns the hooks (look sync, focus_view.js followUndo; upstream #67).
    onUndoRedo(callbacks) {
      return [['undo', 0x51aaf0], ['redo', 0x514bb0]].map(([what, rva]) => Interceptor.attach(base.add(rva), {
        onEnter() { this.kept = callbacks.onEnter(what, this.context.ecx); },
        onLeave() { callbacks.onLeave(what, this.kept); },
      }));
    },
    // HX Edit's message loop: each message where it translates its accelerators (TranslateAcceleratorW, its 3rd
    // argument) and where it dispatches (DispatchMessageW, its 1st), as take(key, via) sees it: key.isNull(),
    // key.down() ({key, lParam, time} of a WM_KEYDOWN, else null) and key.held() ({ctrl, shift, alt}, GetKeyState).
    // A message take() answers true for is not written over (no memory of HX Edit's is written): the call is given an
    // empty message instead, and TranslateAcceleratorW answers 1, so HX Edit's loop neither dispatches it nor runs its
    // own accelerator. Returns the hooks (focus_view.js's redo keys; upstream #67).
    onKeyMessages(take) {
      const user = Process.getModuleByName('user32.dll');
      const keyState = new NativeFunction(user.getExportByName('GetKeyState'), 'int16', ['int'], 'stdcall');
      const noMessage = Memory.alloc(64);        // (an empty MSG: all zero, hwnd NULL, WM_NULL)
      const held = code => (keyState(code) & 0x8000) !== 0;
      const view = message => ({
        isNull: () => message.isNull(),
        down: () => message.add(4).readU32() !== 0x100 ? null :
          {key: message.add(8).readU32(), lParam: message.add(12).readU32(), time: message.add(16).readU32()},
        held: () => ({ctrl: held(0x11), shift: held(0x10), alt: held(0x12)}),
      });
      const hooks = [];
      for (const [name, at] of [['TranslateAcceleratorW', 2], ['DispatchMessageW', 0]]) {
        const accelerator = name === 'TranslateAcceleratorW';
        hooks.push(Interceptor.attach(user.getExportByName(name), {
          onEnter(args) {
            this.taken = false;
            try { this.taken = take(view(args[at]), accelerator ? 'accelerator' : 'dispatch'); } catch (_) { this.taken = false; }
            if (this.taken) args[at] = noMessage;
          },
          onLeave(result) { if (this.taken && accelerator) result.replace(ptr(1)); },
        }));
      }
      return hooks;
    },
    // Research only (options.chainProbe): Windows' chain probe
    chainProbe: () => focusChainProbe(base),
  };
}

// The Windows names tone_view.js (Windows only until phase 2) reads from the script's top level: before slice 5d
// nam_import.js declared them there; the Windows launcher declares them now.
function createToneViewNativesWin() {
  const user32 = Process.getModuleByName('user32.dll');
  return {
    base: Process.mainModule.base,
    user32,
    getActiveWindow: new NativeFunction(user32.getExportByName('GetActiveWindow'), 'pointer', [], 'stdcall'),
    messageBox: new NativeFunction(user32.getExportByName('MessageBoxW'), 'int', ['pointer', 'pointer', 'pointer', 'uint'], 'stdcall'),
  };
}

// --- When automatic slot discovery (automatic_slot_discovery.js) runs: on HX Edit's UI thread, after a registered
// message posted to HX Edit's main window is dispatched. onWake(ready, woke, run): woke() when the message arrives
// (ready(): the library view is up), run() once it has been dispatched; post() is true when the message was posted.
function createSlotDiscoveryWakerWin() {
  const win=Process.getModuleByName('user32.dll');
  const fn=(name,result,args)=>new NativeFunction(win.getExportByName(name),result,args,'stdcall');
  const post=fn('PostMessageW','int',['pointer','uint','uint','uint']);
  const wake=fn('RegisterWindowMessageW','uint',['pointer'])(Memory.allocUtf16String('HX NAM slot discovery'));
  const activeWindow=fn('GetActiveWindow','pointer',[]);
  let window=ptr(0);
  return {
    onWake(ready,woke,run){
      return Interceptor.attach(win.getExportByName('DispatchMessageW'),{
        onEnter(args){
          this.run=false;
          if(!ready())return;
          const hwnd=args[0].readPointer();
          if(window.isNull() && !hwnd.isNull() && hwnd.equals(activeWindow()))window=hwnd;
          this.run=!window.isNull() && hwnd.equals(window) && args[0].add(4).readU32()===wake;
          if(this.run)woke();
        },
        onLeave(){if(this.run)run();}
      });
    },
    canPost:()=>!window.isNull(),
    post:()=>post(window,wake,0,0)!==0
  };
}
