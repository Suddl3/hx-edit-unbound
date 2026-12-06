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
