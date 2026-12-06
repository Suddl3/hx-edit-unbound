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

  return {
    platform: 'windows',
    fn,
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
