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

// --- The meter's place in Classic (slice 4-17): on HX Edit's redo row, as nav_banner.js's dspMeterLayout places it on
// Windows, drawn by pane_host_macos.m's `meter` pane (Windows: NamLibrary.exe --dsp-meter, a child window). The Mac has
// no TONE3000 banner button (TONE3000 is a row of the model list), so the row starts after redo itself.
// - The controller: HXEditorViewController, taken at its constructor's entry (C2; as setlists_macos.js takes its own),
//   used only while its vtable is the controller's. Its root widget (`edvw`, L6ViewController +0x20), the redo button
//   (+0xe8: FindChild('redb') on the root, kept), the tempo controller (+0x90, checked by its own vtable) whose root is
//   the tempo group (`tmvw`, right-anchored at the row's end).
// - The tuner (`tunb`): left of the tempo group in editor.xml, hidden there, and never shown on the Mac
//   (HXEditorViewController::showTuner is a bare ret, tunerVisible answers 0): not looked for.
// - Every read is of memory (no call into HX Edit), on Frida's own thread, every PLACE_MS: a widget's box as GetAbsPos
//   sums it (native_mac.js widgetOrigin) and its rect (+0x68's +4..+0x10), shown as IsVisible(true) reads it.
// - The place in window points (HX Edit's top-left coordinates, as the panes take them), sent as 'dspMeterLayout'
//   {visible, x, y, w, h, compact} only when it changes.
const MAC_DSP_PLACE_SYMBOLS = Object.freeze({
  made: '__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget',
  controllerTable: '__ZTV22HXEditorViewController+0x10',
  tempoTable: '__ZTV21HXTempoViewController+0x10',
});
const MAC_DSP_PLACE_LAYOUT = Object.freeze({
  controller: {root: 0x20, tempo: 0x90, redo: 0xe8},
  tempo: {root: 0x20},
  widget: {data: 0x68},
  data: {rect: 0x4, parent: 0x18, shown: 0x82, proxy: 0x100},
});
// Windows' widths (nav_banner.js dspMeterLayout, NamLibrary.cs DspMeter): 14 after the row's last button, 12 before the
// tempo controls, 10 from the editor's right edge; 220..300 full, 124..150 compact ("DSP1 36%"), else hidden.
const MAC_DSP_PLACE = Object.freeze({gap: 14, edge: 12, margin: 10, max: 300, min: 220, compactMax: 150,
  compactMin: 124, minHeight: 16});
const MAC_DSP_PLACE_EVIDENCE = Object.freeze({
  controller: {sure: 'disassembly', at: [
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x2c', 'adrp x9, (the vtable page)', 'f0004909'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x30', 'add x9, x9, #0x7d0 (vtable + 0x10)', '911f4129'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x44', 'stp x9, x10, [x0]', 'a9002809'],
    ['__ZN16L6ViewControllerC2ER5L6AppP8XGWidgetb+0x30', 'str x2, [x0, #0x20] (the root widget)', 'f9001002'],
  ]},
  redo: {sure: 'disassembly', at: [
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x354', 'ldr x0, [x19, #0x20]', 'f9401260'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x360', 'mov w1, #0x6462 (redb)', '528c8c41'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x364', 'movk w1, #0x7265, lsl #16', '72ae4ca1'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x36c', 'bl XGWidget::FindChild', '940ebd8f'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x38c', 'str x0, [x19, #0xe8] (the redo button)', 'f9007660'],
  ]},
  tempo: {sure: 'disassembly', at: [
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x130', 'mov x0, x20 (the root)', 'aa1403e0'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x134', 'mov w1, #0x7677 (tmvw)', '528ecee1'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x138', 'movk w1, #0x746d, lsl #16', '72ae8da1'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x140', 'bl XGWidget::FindChild', '940ebe1a'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x144', 'mov x2, x0', 'aa0003e2'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x150', 'bl HXTempoViewController::HXTempoViewController', '94135680'],
    ['__ZN22HXEditorViewControllerC2ER14L6HelixEditAppP8XGWidget+0x154', 'str x22, [x19, #0x90] (the tempo controller)', 'f9004a76'],
    ['__ZN21HXTempoViewControllerC1ER14L6HelixEditAppP8XGWidget+0x18', 'bl L6ViewController::L6ViewController (x2 kept: its root)', '97f0f77c'],
    ['__ZN21HXTempoViewControllerC1ER14L6HelixEditAppP8XGWidget+0x1c', 'adrp x8, (the vtable page)', '90002308'],
    ['__ZN21HXTempoViewControllerC1ER14L6HelixEditAppP8XGWidget+0x20', 'add x8, x8, #0x698 (vtable + 0x10)', '911a6108'],
    ['__ZN21HXTempoViewControllerC1ER14L6HelixEditAppP8XGWidget+0x28', 'stp x8, x9, [x0]', 'a9002408'],
  ]},
  tuner: {sure: 'disassembly', at: [
    ['__ZN22HXEditorViewController9showTunerEb', 'ret (nothing shown)', 'd65f03c0'],
    ['__ZN22HXEditorViewController12tunerVisibleEv', 'mov w0, #0x0', '52800000'],
  ]},
  shown: {sure: 'disassembly', at: [
    ['__ZNK8XGWidget9IsVisibleEb+0x4', 'ldr x9, [x0, #0x68]', 'f9403409'],
    ['__ZNK8XGWidget9IsVisibleEb+0x8', 'ldr x0, [x9, #0x100] (the proxy)', 'f9408120'],
    ['__ZNK8XGWidget9IsVisibleEb+0x10', 'ldrb w10, [x9, #0x82] (shown)', '3942092a'],
    ['__ZNK8XGWidget9IsVisibleEb+0x28', 'ldr x0, [x9, #0x18] (the parent)', 'f9400d20'],
  ]},
  rect: {sure: 'disassembly', at: [
    ['__ZNK8XGWidget7GetRectEv+0x10', 'add x0, x8, #0x4', '91001100'],
  ]},
});

// Where the meter goes, from the editor's root, redo and tempo boxes (window points), or hidden.
function macDspMeterPlace(view, redo, tempo) {
  const P = MAC_DSP_PLACE, hidden = {visible: false, x: 0, y: 0, w: 0, h: 0, compact: false};
  const box = b => !!b && [b.x, b.y, b.w, b.h].every(Number.isFinite);
  if (!box(view) || !box(redo) || !box(tempo) || redo.w <= 0 || redo.h <= 0 || view.w <= 0) return hidden;
  const right = Math.min(view.x + view.w - P.margin, tempo.x);
  const start = Math.ceil(redo.x + redo.w + P.gap), end = Math.floor(right - P.edge), room = end - start;
  const w = room >= P.min ? Math.min(P.max, room) : room >= P.compactMin ? Math.min(P.compactMax, room) : 0;
  if (!w) return hidden;
  return {visible: true, x: end - w, y: Math.round(redo.y), w, h: Math.max(P.minHeight, Math.round(redo.h)),
          compact: w < P.min};
}

// A widget's data block, box in the window and whether it is shown, read as HX Edit reads them.
function macDspWidgetData(widget) {
  return widget.add(MAC_DSP_PLACE_LAYOUT.widget.data).readPointer();
}
function macDspWidgetShown(widget) {
  const D = MAC_DSP_PLACE_LAYOUT.data;
  let at = widget;
  for (let depth = 0; !at.isNull() && depth < 64; depth++) {
    let data = macDspWidgetData(at);
    for (let hops = 0; hops < 8; hops++) {
      const proxy = data.add(D.proxy).readPointer();
      if (proxy.isNull()) break;
      data = macDspWidgetData(proxy);
    }
    if (data.add(D.shown).readU8() === 0) return false;
    at = data.add(D.parent).readPointer();
  }
  return true;
}
function macDspWidgetBox(widget) {
  const D = MAC_DSP_PLACE_LAYOUT.data;
  const own = macDspWidgetData(widget), proxy = own.add(D.proxy).readPointer();
  let at = proxy.isNull() ? widget : proxy, x = 0, y = 0;
  for (let depth = 0; !at.isNull() && depth < 64; depth++) {
    const data = macDspWidgetData(at);
    x += data.add(D.rect).readS32(); y += data.add(D.rect + 4).readS32();
    at = data.add(D.parent).readPointer();
  }
  const rect = own.add(D.rect);
  return {x, y, w: rect.add(8).readS32() - rect.readS32(), h: rect.add(12).readS32() - rect.add(4).readS32()};
}

function installDspMeterPlaceMac(options = {}, symbols = macSymbols) {
  const {at} = symbols, S = MAC_DSP_PLACE_SYMBOLS, L = MAC_DSP_PLACE_LAYOUT;
  const table = at(S.controllerTable), tempoTable = at(S.tempoTable);
  const PLACE_MS = options.placeMs || 500;
  let controller = NULL, last = '', word = '';
  const hook = macAttach(at(S.made), {
    onEnter(args) {
      if (args[0].isNull() || args[0].equals(controller)) return;
      controller = args[0];
      send({type: 'toneTrace', reason: 'dsp-meter', stage: 'controller'});
    },
  });
  const is = (object, vtable) => !object.isNull() && object.readPointer().equals(vtable);
  function read() {
    // {place} or {word}: where the meter goes, or why it is hidden
    if (!is(controller, table)) return {word: controller.isNull() ? 'no-controller' : 'controller-vtable-differs'};
    const root = controller.add(L.controller.root).readPointer(), redo = controller.add(L.controller.redo).readPointer();
    const tempoController = controller.add(L.controller.tempo).readPointer();
    if (root.isNull() || redo.isNull()) return {word: 'no-redo'};
    if (!is(tempoController, tempoTable)) return {word: 'no-tempo-controller'};
    const tempo = tempoController.add(L.tempo.root).readPointer();
    if (tempo.isNull()) return {word: 'no-tempo'};
    if (!macDspWidgetShown(redo) || !macDspWidgetShown(tempo)) return {word: 'not-shown'};
    return {place: macDspMeterPlace(macDspWidgetBox(root), macDspWidgetBox(redo), macDspWidgetBox(tempo)), word: 'placed'};
  }
  function poll() {
    let found;
    try { found = read(); } catch (error) { found = {word: 'read-failed'}; }
    if (found.word !== word) {
      word = found.word;
      send({type: 'toneTrace', reason: 'dsp-meter', stage: 'place', word});
    }
    const place = found.place || macDspMeterPlace(null, null, null);
    const key = JSON.stringify(place);
    if (key === last) return;
    last = key;
    send({type: 'dspMeterLayout', ...place});
  }
  const timer = setInterval(poll, PLACE_MS);
  return {poll, dispose() { clearInterval(timer); hook.detach(); }};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {MAC_DSP_METER_SYMBOLS, MAC_DSP_METER_LAYOUT, MAC_DSP_METER_EVIDENCE, macDspLive, macDspFigure,
    installDspMeterMac, MAC_DSP_PLACE_SYMBOLS, MAC_DSP_PLACE_LAYOUT, MAC_DSP_PLACE, MAC_DSP_PLACE_EVIDENCE, macDspMeterPlace,
    installDspMeterPlaceMac};
}
