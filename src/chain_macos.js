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
// Large pictures (slice 4-15b; MAC-PLAN "Slice 4-15b, evidence"):
//   HXSFVItem::HXSFVItem (its constructor)         the item an XGPanelWidget; the picture an XGImageWidget at item
//                                                  +0xa8, square (31 for a model block), centred (SetRelativeXPos,
//                                                  SetRelativeYPos 50), scale mode 2; the label an XGTextWidget at
//                                                  +0xa0 (font 11) anchored to the item's sides and bottom
//   XGWidget::GetRect() const                      -> its XGRect in the parent: four int32, left, top, right, bottom
//                                                  (SetRectNS compares them at +0, +4, +8, +0xc)
//   XGWidget::SetRect(XGRect const&, bool)         the widget's rect; AutoLayout(bool) places it again by its anchors
//                                                  (its relative position /100), AutoLayoutChildren(bool) its children
//   updateTextColorAndImageOpacity                 the label colour from item +0xc8 by XGTextCell::SetTextColor (its
//                                                  +0x168): alpha 0 draws no name, as Windows' "Block names" off
const CHAIN_NAM_ENGINES = ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'];
const CHAIN_LABEL_OFF = 0.55;            // a bypassed block's label, with the pictures on (tone_view.js LABEL_OFF)
const CHAIN_LARGE_BOX = {w: 68, h: 56};  // a large picture's box (tone_view.js LARGE_BOX; make_chain_pictures.py LARGE)
const CHAIN_LABEL_DROP = 2;              // a large block grows this much above and below, the label lower (LABEL_DROP)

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

// The picture of the chosen size (tone_view.js chainSet): CHAIN_x / CHAIN_OFF_x, or large CHAINL_x, a large one that is
// on without its glow CHAINP_x where the copy has it ("Glow behind them" off; a bypassed one has no glow either way).
// A large one the copy lacks: the small one (Floor run s81: a copy without the large model sets showed none).
function chainSizedMac(file, large, glow, files) {
  if (!file || !large) return file;
  const name = file.slice('CHAIN_'.length);
  const plain = 'CHAINP_' + name, glowing = 'CHAINL_' + name;
  if (!glow && !name.startsWith('OFF_') && files && files.has(plain)) return plain;
  return !files || files.has(glowing) ? glowing : file;
}

// The large picture's size in a block of the given size: the whole box where it fits, the same shape smaller in a
// narrow or low block (room kept beside it for the bypass and delete buttons), or null (tone_view.js sizePicture).
function chainLargeSizeMac(block) {
  if (!block || !(block.w > 0) || !(block.h > 0)) return null;
  const scale = Math.min(1, (block.w - 36) / CHAIN_LARGE_BOX.w, block.h / CHAIN_LARGE_BOX.h);
  if (!(scale > 0)) return null;
  return {w: Math.max(1, Math.round(CHAIN_LARGE_BOX.w * scale)), h: Math.max(1, Math.round(CHAIN_LARGE_BOX.h * scale))};
}

// The label colour (RGBA bytes) to write: dimmed while the pictures are on and the block bypassed, clear (alpha 0)
// when unnamed (a large picture with "Block names" off), else the category's. seen: what was written last time
// ({base, dimmed}), as a refresh writes the category's colour again. -> {write, seen}
function chainLabelMac(now, on, bypassed, seen, unnamed = false) {
  const same = seen && seen.dimmed.every((value, i) => value === now[i]);
  const base = same ? seen.base : now.slice();
  if ((on && bypassed) || unnamed) {
    const dim = on && bypassed ? CHAIN_LABEL_OFF : 1;
    const dimmed = [0, 1, 2].map(i => Math.round(base[i] * dim)).concat([unnamed ? 0 : base[3]]);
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
    '__ZN7XGImage6RetainEv', '__ZN13XGImageWidget8SetImageEP7XGImageb', '__ZNK8XGWidget7GetRectEv',
    '__ZN8XGWidget7SetRectERK6XGRectb', '__ZN8XGWidget10AutoLayoutEb', '__ZN8XGWidget18AutoLayoutChildrenEb']);
  const update = new NativeFunction(at('__ZN9HXSFVItem6updateEb'), 'void', ['pointer', 'bool']);
  const applyLook = new NativeFunction(at('__ZN9HXSFVItem30updateTextColorAndImageOpacityEb'), 'void', ['pointer', 'bool']);
  const itemTable = at('__ZTV9HXSFVItem+0x10');
  const imageDb = new NativeFunction(at('__ZN9XGImageDB11GetInstanceEv'), 'pointer', []);
  const namedImage = new NativeFunction(at('__ZN9XGImageDB13GetNamedImageEPKc'), 'pointer', ['pointer', 'pointer']);
  const retainImage = new NativeFunction(at('__ZN7XGImage6RetainEv'), 'void', ['pointer']);
  const setImage = new NativeFunction(at('__ZN13XGImageWidget8SetImageEP7XGImageb'), 'void', ['pointer', 'pointer', 'bool']);
  const getRect = new NativeFunction(at('__ZNK8XGWidget7GetRectEv'), 'pointer', ['pointer']);
  const setRect = new NativeFunction(at('__ZN8XGWidget7SetRectERK6XGRectb'), 'void', ['pointer', 'pointer', 'bool']);
  const autoLayout = new NativeFunction(at('__ZN8XGWidget10AutoLayoutEb'), 'void', ['pointer', 'bool']);
  const layoutChildren = new NativeFunction(at('__ZN8XGWidget18AutoLayoutChildrenEb'), 'void', ['pointer', 'bool']);
  const files = new Set((Array.isArray(options.chainArtFiles) ? options.chainArtFiles : [])
    .filter(name => typeof name === 'string' && /^CHAIN[A-Z_]*_[A-Za-z0-9_ +%.()-]{1,90}\.png$/.test(name)));
  let on = options.chainArt === true;
  // (as Windows' first launch: large, with block names, no glow; settings chainLarge, chainNames, chainGlow)
  const choices = {chainLarge: options.chainLarge !== false, chainNames: options.chainNames !== false,
    chainGlow: options.chainGlow === true};
  const sized = new Map();           // item -> {w, h} the picture's own size, and the block's own top and bottom
  const rect = Memory.alloc(16);
  let resizing = false;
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
  function rectOf(widget) {
    const r = getRect(widget);
    return {left: r.readS32(), top: r.add(4).readS32(), right: r.add(8).readS32(), bottom: r.add(12).readS32()};
  }
  function place(widget, left, top, right, bottom) {
    rect.writeS32(left); rect.add(4).writeS32(top); rect.add(8).writeS32(right); rect.add(12).writeS32(bottom);
    setRect(widget, rect, 0);
  }
  function sizePicture(item, picture, large) {
    // Large: the block grows CHAIN_LABEL_DROP above and below (its label lower), the picture takes the large box in it,
    // centred again by HX Edit's own anchors. Not large: what was changed put back. HX Edit's layout of the chain may
    // put the block back; the next look grows it again.
    const key = item.toString();
    resizing = true;
    try {
      if (large) {
        if (!sized.has(key)) {
          if (sized.size > 256) sized.clear();
          const own = rectOf(picture);
          sized.set(key, {w: own.right - own.left, h: own.bottom - own.top, grown: null, block: null});
        }
        const entry = sized.get(key), now = rectOf(item);
        if (!entry.grown || entry.grown.top !== now.top || entry.grown.bottom !== now.bottom) {
          entry.block = {top: now.top, bottom: now.bottom};
          entry.grown = {top: now.top - CHAIN_LABEL_DROP, bottom: now.bottom + CHAIN_LABEL_DROP};
          place(item, now.left, entry.grown.top, now.right, entry.grown.bottom);
          layoutChildren(item, 0);
        }
        const block = rectOf(item), size = chainLargeSizeMac({w: block.right - block.left, h: block.bottom - block.top});
        const own = rectOf(picture);
        if (size && (own.right - own.left !== size.w || own.bottom - own.top !== size.h)) {
          place(picture, own.left, own.top, own.left + size.w, own.top + size.h);
          autoLayout(picture, 0);
        }
      } else if (sized.has(key)) {
        const entry = sized.get(key), now = rectOf(item), own = rectOf(picture);
        if (entry.grown && now.top === entry.grown.top && now.bottom === entry.grown.bottom) {
          place(item, now.left, entry.block.top, now.right, entry.block.bottom);
          layoutChildren(item, 0);
        }
        place(picture, own.left, own.top, own.left + entry.w, own.top + entry.h);
        autoLayout(picture, 0);
        sized.delete(key);
      }
    } finally { resizing = false; }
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
      const widget = item.add(0xa8).readPointer();
      let file = null, nam = null, id = '', name = '', dsp = 0;
      const model = on ? block.add(0x30).readPointer() : NULL;
      if (!model.isNull()) {
        const record = model.add(0x30).readPointer();
        id = text(model.add(0x40)); name = text(block.add(8)); dsp = block.add(0x18).readU32();
        nam = CHAIN_NAM_ENGINES.includes(id) ? capture(dsp, name) : null;
        file = chainSizedMac(chainPictureMac({id, bypassed, capture: nam && nam.found,
          picture: record.isNull() ? null : record.add(0x10).readPointer().readUtf8String()}, files),
        choices.chainLarge, choices.chainGlow, files);
        if (file && !files.has(file)) file = null;
      }
      const shown = file ? image(file) : NULL;
      const large = on && choices.chainLarge && !shown.isNull() && !/^CHAIN_/.test(file);
      const colour = item.add(0xc8);
      const label = chainLabelMac(Array.from(new Uint8Array(colour.readByteArray(4))), on, bypassed, labels.get(key),
        large && !choices.chainNames);
      if (label.write) colour.writeByteArray(label.write);
      if (label.seen) labels.set(key, label.seen); else labels.delete(key);
      if (!widget.isNull()) sizePicture(item, widget, large);
      if (!on) return;
      const seen = `${dsp}/${name}/${file}/${bypassed}`;
      if (reports > 0 && !reported.has(seen)) {
        reports--;
        reported.add(seen);
        // (the launcher drops a "file" key from traces: "picture" is the CHAIN name, a file of the build)
        send({type: 'toneTrace', reason: 'chain-art', block: name, dsp, id, picture: file, bypassed,
          shown: !shown.isNull(), ...(nam ? {slot: nam.slot, capture: nam.found ? nam.found.icon || '' : null} : {})});
      }
      if (!shown.isNull() && !widget.isNull()) setImage(widget, shown, 1);
    } catch (error) {
      if (reports > 0) { reports--; send({type: 'toneTrace', reason: 'chain-art', error: String(error.message)}); }
    }
  }
  macAttach(at('__ZN9HXSFVItem30updateTextColorAndImageOpacityEb'), {onEnter(args) { if (!resizing) look(args[0]); }});
  macAttach(at('__ZN9HXSFVItem6updateEb'), {
    onEnter(args) { this.item = args[0]; },
    onLeave() { if (!resizing && (on || sized.size)) look(this.item); },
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
  function setChainOption(name, choice) {
    // HX Edit's thread: a size choice changed ("Large pictures", "Block names", "Glow behind them"); drawn again.
    if (!Object.hasOwn(choices, name)) return;
    choices[name] = choice === true;
    setChainArt(on);
  }
  function listenOption() {
    recv('chainOption', ({payload}) => {
      const name = String(payload?.name || ''), choice = payload?.on === true;
      const known = Object.hasOwn(choices, name);
      const queued = known && view.queueSidebarAction?.(() => setChainOption(name, choice)) === true;
      send({type: 'toneTrace', reason: 'chain-art', stage: 'option', option: known ? name : 'unknown', on: choice, queued});
      listenOption();
    });
  }
  listenOption();
  function listen() {
    recv('chainArt', ({payload}) => {
      const choice = payload?.on === true;
      const queued = view.queueSidebarAction?.(() => setChainArt(choice)) === true;
      send({type: 'toneTrace', reason: 'chain-art', stage: 'choice', on: choice, queued, files: files.size});
      listen();
    });
  }
  listen();
  send({type: 'toneTrace', reason: 'chain-art', stage: 'installed', on, ...choices, files: files.size});
  return {setChainArt, setChainOption};
}
