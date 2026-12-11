'use strict';

// The signal-chain pictures on the Mac (slice 4-15a; Windows: tone_view.js "Signal-chain pictures"). With the Unbound
// menu's "3D pictures in the signal chain" on (settings "chainModelArt"), each model block in HX Edit's own signal
// chain shows its model's 3D render (CHAIN_<the model's picture file>), dimmed when bypassed (CHAIN_OFF_…, and its label
// dimmed), and a NAM block the picture of the capture in its slot (CHAIN_NAMCAP_<icon>.png). Inputs, outputs, splits,
// joins and any block without such a picture keep HX Edit's own.
//
// The pictures are files of the copy (prepare_editor_macos: nam_catalog.patch_chain_art into Resources/icons_models):
// HX Edit registers every PNG it finds in its Resources at start (AddResourcesCallback: SetImageFolder, AddNamedImage),
// so XGImageDB::GetNamedImage finds them by name, as Windows' image cache does. Nothing of HX Edit's is changed.
//
// Evidence (docs/MAC-PLAN.md, slice 4-15 evidence steps 1-2 and Floor run s78; HX Edit 3.82 arm64):
//   HXSFVItem::update(bool)                        the item's refresh: block = item+0xc0 (a previewed one) else
//                                                  item+0xb8 (update+0x2c, +0x34); picture widget item+0xa8, set
//                                                  through its vtable+0x38, XGImageWidget::SetImage (update+0x120..+0x130)
//   HXSFVItem::updateTextColorAndImageOpacity(bool) the label colour item+0xc8 RGBA (its +0x1c) and the opacity from
//                                                  bypassed, block+0x24 (its +0x78); called at the end of update and
//                                                  alone when only the state changes
//   block (HXSignalFlowData::SFObj)                +0x0 kind (0: a model block; 1, 2 input, output; 3, 4 split, join),
//                                                  +0x8 its name (L6String: "block3"), +0x18 its DSP, +0x24 bypassed,
//                                                  +0x30 its ModelObj (s78: 1 on exactly the three bypassed blocks)
//   HXModelCatalog::ModelObj                       +0x30 -> +0x10 its picture file (getImage+0x28, +0x30), +0x40 its
//                                                  id (getID: an L6String)
//   L6String                                       +0x8 its data, data+0x10 the characters (tone_macos.js string)
const CHAIN_NAM_ENGINES = ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'];
const CHAIN_LABEL_OFF = 0.55;            // a bypassed block's label, with the pictures on (tone_view.js LABEL_OFF)

// The picture a block shows, or null for HX Edit's own: a model's CHAIN_ file, a NAM block's capture's (only that: its
// own record is a stock model's), each CHAIN_OFF_ when bypassed; only a file this copy has.
function chainPictureMac(block, files) {
  if (!block || !files) return null;
  let file = null;
  if (CHAIN_NAM_ENGINES.includes(block.id)) {
    const icon = block.capture && block.capture.icon;
    file = typeof icon === 'string' && /^[a-z0-9_]{1,40}$/.test(icon) ? `CHAIN_NAMCAP_${icon}.png` : null;
  } else if (typeof block.picture === 'string' && /^[A-Za-z0-9_ +%.()-]{1,80}\.png$/.test(block.picture)) {
    file = 'CHAIN_' + block.picture;
  }
  if (file && block.bypassed) file = file.replace(/^CHAIN_/, 'CHAIN_OFF_');
  return file && files.has(file) ? file : null;
}

// The label colour (RGBA bytes) to write: dimmed while the pictures are on and the block bypassed, else the category's.
// seen: what was written last time ({base, dimmed}), as a refresh writes the category's colour again. -> {write, seen}
function chainLabelMac(now, on, bypassed, seen) {
  const same = seen && seen.dimmed.every((value, i) => value === now[i]);
  const base = same ? seen.base : now.slice();
  if (on && bypassed) {
    const dimmed = [0, 1, 2].map(i => Math.round(base[i] * CHAIN_LABEL_OFF)).concat([base[3]]);
    return {write: dimmed, seen: {base, dimmed}};
  }
  return {write: seen ? base : null, seen: null};
}

// The slot of a NAM block as read (target_binding_macos.js peekSlot: its Index in the edit buffer; Floor run s79: the
// preset tree nam_view.js reads carries no Index), or null.
function chainSlotMac(value) {
  return Number.isInteger(value) && value >= 1 && value <= 128 ? value : null;
}

// slotOf(dsp, name): a NAM block's slot (the launcher: targetBinding.peekSlot on toneView's editor), or null.
function installChainMac(view, options = {}, slotOf = () => null) {
  const at = name => macSymbols.at(name);
  macSymbols.check(['__ZN9HXSFVItem6updateEb', '__ZN9HXSFVItem30updateTextColorAndImageOpacityEb',
    '__ZTV9HXSFVItem+0x10', '__ZN9XGImageDB11GetInstanceEv', '__ZN9XGImageDB13GetNamedImageEPKc',
    '__ZN7XGImage6RetainEv', '__ZN13XGImageWidget8SetImageEP7XGImageb']);
  const update = new NativeFunction(at('__ZN9HXSFVItem6updateEb'), 'void', ['pointer', 'bool']);
  const applyLook = new NativeFunction(at('__ZN9HXSFVItem30updateTextColorAndImageOpacityEb'), 'void', ['pointer', 'bool']);
  const itemTable = at('__ZTV9HXSFVItem+0x10');
  const imageDb = new NativeFunction(at('__ZN9XGImageDB11GetInstanceEv'), 'pointer', []);
  const namedImage = new NativeFunction(at('__ZN9XGImageDB13GetNamedImageEPKc'), 'pointer', ['pointer', 'pointer']);
  const retainImage = new NativeFunction(at('__ZN7XGImage6RetainEv'), 'void', ['pointer']);
  const setImage = new NativeFunction(at('__ZN13XGImageWidget8SetImageEP7XGImageb'), 'void', ['pointer', 'pointer', 'bool']);
  const files = new Set((Array.isArray(options.chainArtFiles) ? options.chainArtFiles : [])
    .filter(name => typeof name === 'string' && /^CHAIN[A-Z_]*_[A-Za-z0-9_ +%.()-]{1,90}\.png$/.test(name)));
  let on = options.chainArt === true;
  const images = new Map();          // file -> image, retained once
  const items = new Map();           // item -> {item, block}: blocks seen, to draw again when the choice changes
  const labels = new Map();          // item -> what chainLabelMac wrote
  let reports = 24;
  const reported = new Set();        // block + file + bypassed traced once (a refresh calls look up to four times)

  const text = l6 => { const data = l6.add(8).readPointer(); return data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String(); };
  function blockOf(item) {
    let block = item.add(0xc0).readPointer();
    if (block.isNull()) block = item.add(0xb8).readPointer();
    return block.isNull() || block.readU32() !== 0 ? null : block;              // model blocks only
  }
  function image(file) {
    if (!images.has(file)) {
      let found = NULL;
      try {
        found = namedImage(imageDb(), Memory.allocUtf8String(file));
        if (!found.isNull()) retainImage(found);
      } catch (_) { found = NULL; }
      images.set(file, found);
    }
    return images.get(file);
  }
  function capture(dsp, name) {
    let slot = null;
    try { slot = chainSlotMac(slotOf(dsp, name)); } catch (_) { slot = null; }
    if (slot === null) return {slot: null, found: null};
    try { return {slot, found: view.installedCaptures().find(entry => entry.slot === slot) || null}; }
    catch (_) { return {slot, found: null}; }
  }
  function look(item) {
    // The block's picture and label, before HX Edit applies them (and again after its refresh). Never throws.
    try {
      const block = blockOf(item);
      if (!block) return;
      const key = item.toString();
      if (items.size > 256) items.clear();
      items.set(key, {item, block});
      const bypassed = block.add(0x24).readU8() !== 0;
      const colour = item.add(0xc8);
      const label = chainLabelMac(Array.from(new Uint8Array(colour.readByteArray(4))), on, bypassed, labels.get(key));
      if (label.write) colour.writeByteArray(label.write);
      if (label.seen) labels.set(key, label.seen); else labels.delete(key);
      if (!on) return;
      const model = block.add(0x30).readPointer();
      if (model.isNull()) return;
      const record = model.add(0x30).readPointer();
      const id = text(model.add(0x40)), name = text(block.add(8)), dsp = block.add(0x18).readU32();
      const nam = CHAIN_NAM_ENGINES.includes(id) ? capture(dsp, name) : null;
      const file = chainPictureMac({id, picture: record.isNull() ? null : record.add(0x10).readPointer().readUtf8String(),
        bypassed, capture: nam && nam.found}, files);
      const shown = file ? image(file) : NULL;
      const seen = `${dsp}/${name}/${file}/${bypassed}`;
      if (reports > 0 && !reported.has(seen)) {
        reports--;
        reported.add(seen);
        // (the launcher drops a "file" key from traces: "picture" is the CHAIN name, a file of the build)
        send({type: 'toneTrace', reason: 'chain-art', block: name, dsp, id, picture: file, bypassed,
          shown: !shown.isNull(), ...(nam ? {slot: nam.slot, capture: nam.found ? nam.found.icon || '' : null} : {})});
      }
      const widget = item.add(0xa8).readPointer();
      if (!shown.isNull() && !widget.isNull()) setImage(widget, shown, 1);
    } catch (error) {
      if (reports > 0) { reports--; send({type: 'toneTrace', reason: 'chain-art', error: String(error.message)}); }
    }
  }
  macAttach(at('__ZN9HXSFVItem30updateTextColorAndImageOpacityEb'), {onEnter(args) { look(args[0]); }});
  macAttach(at('__ZN9HXSFVItem6updateEb'), {
    onEnter(args) { this.item = args[0]; },
    onLeave() { if (on) look(this.item); },
  });
  function setChainArt(choice) {
    // HX Edit's thread: every block seen drawn again (HX Edit's refresh puts its own picture back; with the choice on,
    // ours follows). An item no longer the one it was is dropped.
    on = choice === true;
    for (const [key, entry] of [...items]) {
      try {
        if (!entry.item.readPointer().equals(itemTable) || !entry.block.equals(blockOf(entry.item) || NULL)) {
          items.delete(key);
          continue;
        }
        update(entry.item, 1);
        look(entry.item);
        applyLook(entry.item, 1);
      } catch (_) { items.delete(key); }
    }
  }
  function listen() {
    recv('chainArt', ({payload}) => {
      const choice = payload?.on === true;
      const queued = view.queueSidebarAction?.(() => setChainArt(choice)) === true;
      send({type: 'toneTrace', reason: 'chain-art', stage: 'choice', on: choice, queued, files: files.size});
      listen();
    });
  }
  listen();
  send({type: 'toneTrace', reason: 'chain-art', stage: 'installed', on, files: files.size});
  return {setChainArt};
}
