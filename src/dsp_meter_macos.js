'use strict';

// The DSP meter on HX Edit 3.82 for Mac (arm64): dsp_meter.js's twin (Mac phase 3, slice 3-7a; docs/MAC-PLAN.md has
// the disassembly). Each DSP's load as the Floor reports it, every POLL_MS, as {type: 'dspLoad', dsp: [view, view]}
// with dsp_meter.js's views (dspMeterView: used of a 75 budget) and its global dspLoadsNow, which focus_view.js and
// tone_view.js read for room. dsp_meter.js is loaded before this file for those; its installDspMeter (x86) never runs.
//
// What differs from Windows, and why:
// - The device's answer: HelixEditorService::getDspLoad(service, dsp, &out) sends the device request 6/0x17 (the one
//   Windows' meter calls sends the same) and writes its figure / 100, -1 when the figure is 0; it returns < 0 when it cannot ask.
// - When to ask: HX Edit's own HelixEditBufferContext::getDspLoad asks the service only when the edit buffer's preset is
//   for the connected device (the preset's target device = the context's device, and that is not MAC_DSP_NO_DEVICE),
//   and
//   otherwise answers HX Edit's estimate (L6HelixPreset::CalculateDSPLoad). Windows' meter applies the same rule
//   itself (its device's +0x38 = +0x500, not that kind); so does this one, and calls the service directly, so the figures are the
//   Floor's own or nothing.
// - The object: no hook. The editor is the model controller's (+0x60, as cursorBlock's), passed in as editorOf(); its
//   context is editor +0x228 (native_mac.js presetHeader), the service context +0x780. Read afresh at every poll and
//   checked by the editor's vtable, so a rebuilt editor (a replug: slice 2-4) is followed, not kept.
// - The thread: Frida's own, as on Windows (setInterval): the request is synchronous and would hold up HX Edit's UI on
//   the main thread. The service takes its own mutex for the request (isServiceOnline(true) .. unlock).
const MAC_DSP_METER_SYMBOLS = Object.freeze({
  load: '__ZN18HelixEditorService10getDspLoadEiPf',
  editorTable: '__ZTV20HelixEditorLibrarian+0x10',
});
const MAC_DSP_METER_LAYOUT = Object.freeze({
  editor: {context: 0x228},
  context: {preset: 0x60, service: 0x780, device: 0x790},
  preset: {target: 0xc},
});
// The device kind HX Edit treats as no device (HelixEditBufferContext::getDspLoad +0x34 / +0x38; HelixServiceBase::
// isNative compares the service's kind with the same number)
const MAC_DSP_NO_DEVICE = (0x21 << 16) | 0x100;
// Where each number above comes from: [symbol(+offset), the instruction, its word]. tests/test_mac_dsp_meter.py checks
// the words in the installed HX Edit when it is the pinned build.
const MAC_DSP_METER_EVIDENCE = Object.freeze({
  serviceLoad: {sure: 'disassembly', at: [
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x24', 'bl HelixServiceBase::isNative', '94065193'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x3c', 'bl HelixServiceBase::isServiceOnline(bool)', '94065114'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x64', 'mov w1, #0x6', '528000c1'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x68', 'mov w2, #0x17', '528002e2'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x6c', 'bl HelixCmdDispatcher::DispatchCommand', '97f0e65f'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x160', 'ucvtf s0, w0', '1e230000'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x164', 'mov w8, #0x42c80000 (100.0f)', '52a85908'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x16c', 'fdiv s8, s0, s1', '1e211808'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x174', 'fmov s8, #-1.0', '1e3e1008'],
    ['__ZN18HelixEditorService10getDspLoadEiPf+0x2bc', 'str s8, [x19]', 'bd000268'],
  ]},
  liveRule: {sure: 'disassembly', at: [
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x28', 'bl L6EdLibPresetV5::getTargetDeviceId', '97f7beb5'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x2c', 'ldr w8, [x20, #0x790]', 'b9479288'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x34', 'mov w9, #0x100', '52802009'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x38', 'movk w9, #0x21, lsl #16', '72a00429'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x40', 'b.ne (ask the service)', '54000121'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x94', 'tbnz w0, #31 (an error: no figure)', '37f80180'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0xa0', 'b.le (no figure: the estimate)', '540000ad'],
  ]},
  contextFields: {sure: 'disassembly', at: [
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x20', 'add x21, x0, #0x60 (the preset)', '91018015'],
    ['__ZNK15L6EdLibPresetV517getTargetDeviceIdEv', 'ldr w0, [x0, #0xc]', 'b9400c00'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x70', 'ldr x0, [x20, #0x780] (the service)', 'f943c280'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x7c', 'bl HelixServiceBase::isServiceOnline(bool)', '940cd010'],
    ['__ZN22HelixEditBufferContext10getDspLoadEi+0x90', 'bl HelixEditorService::getDspLoad', '94067ee8'],
    ['__ZN20HelixEditorLibrarian20getDevicePresetIndexERiS0_+0x3c', 'ldr x0, [x22, #0x228] (the context)', 'f94116c0'],
  ]},
});

// Whether HX Edit itself would ask the device (HelixEditBufferContext::getDspLoad's rule), with a service to ask.
function macDspLive(target, device, service) {
  return target === device && device !== MAC_DSP_NO_DEVICE && !!service && !service.isNull();
}

// The service's answer as dsp_meter.js's views take it: the figure, or -1 (no figure: dspMeterView gives null).
function macDspFigure(code, value) {
  return code >= 0 && Number.isFinite(value) && value > 0 ? value : -1;
}

function installDspMeterMac(options = {}, editorOf = () => null, symbols = macSymbols) {
  const {at} = symbols, S = MAC_DSP_METER_SYMBOLS, L = MAC_DSP_METER_LAYOUT;
  const load = new NativeFunction(at(S.load), 'int', ['pointer', 'int', 'pointer']);
  const editorTable = at(S.editorTable);
  const out = Memory.alloc(4);
  const POLL_MS = options.pollMs || 2000;
  let last = '', failures = 0;
  function service() {
    // The live service of the editor HX Edit uses now, or null.
    const editor = editorOf();
    if (!editor || editor.isNull() || !editor.readPointer().equals(editorTable)) return null;
    const context = editor.add(L.editor.context).readPointer();
    if (context.isNull()) return null;
    const target = context.add(L.context.preset).add(L.preset.target).readU32();
    const device = context.add(L.context.device).readU32();
    const found = context.add(L.context.service).readPointer();
    return macDspLive(target, device, found) ? found : null;
  }
  function read(found, dsp) {
    out.writeFloat(0);
    return macDspFigure(load(found, dsp, out), out.readFloat());
  }
  function poll() {
    let loads;
    try {
      const found = service();
      loads = found ? [0, 1].map(dsp => read(found, dsp)) : [-1, -1];
      failures = 0;
    } catch (error) {
      if (++failures === 3) send({type: 'dspMeter', event: 'read-failed', error: String(error.message)});
      loads = [-1, -1];
    }
    const views = loads.map(dspMeterView);
    dspLoadsNow = views;
    const key = JSON.stringify(views);
    if (key === last) return;
    last = key;
    send({type: 'dspLoad', dsp: views});
  }
  const timer = setInterval(poll, POLL_MS);
  return {poll, dispose() { clearInterval(timer); }};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {MAC_DSP_METER_SYMBOLS, MAC_DSP_METER_LAYOUT, MAC_DSP_METER_EVIDENCE, macDspLive, macDspFigure,
    installDspMeterMac};
}
