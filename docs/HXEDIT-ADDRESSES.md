# What HX Edit Unbound relies on inside HX Edit.exe

Generated from `docs/hxedit-addresses.json` by `python src/hxedit_map.py render`. Edit the JSON, not this file.

Target: HX Edit 3.82 for Windows (32-bit), SHA-256 `f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66`, image base `0x400000`. Every address
is an RVA: an offset from where HX Edit.exe is loaded, as the scripts write it (`base.add(0x3b7ae0)`).

`tests/test_hxedit_addresses.py` checks every row against the installed HX Edit.exe (it is skipped when HX
Edit is not installed; `HX_EDIT_EXE` names another copy), checks the byte guards the scripts carry, and fails
when a script uses an address that is not listed here. To add one: `python src/hxedit_map.py probe 0x……`
prints the entry to fill in.

How sure:

- **high**: the executable confirms what kind of thing it is, and the scripts' code uses it.
- **medium**: the executable confirms what kind of thing it is but only comments name it; or it is a place inside a routine that code uses, known by its bytes.
- **low**: named in a comment only, and only its bytes are recorded.

"Checked by" is what the test proves from the executable. It proves the kind of thing at the address (a
routine's start, the place a named call returns to, a class's table by its class name), not what the
routine does: that comes from the code that uses it and the notes in `what`.

## Routines (hooked or called)

| Address | Name | What it is | Used by | How sure | Checked by |
|---|---|---|---|---|---|
| `0x1971e0` | listTextHelper | Text routine the Librarian list painter calls; hooked only for the call returning to 0x401a9f (the NAM list rows). | nam_view.js (hook) | high | called directly; bytes `558bec83e4f88d45` |
| `0x1a0120` | String::destroy | Destroys an HX Edit string (L6String). | nam_view.js (call), setlists.js (call/guard), tone_view.js (call) | high | called directly; bytes `558bec6aff68909d` |
| `0x1a1640` | String::fromText | Makes an HX Edit string from a C text: (this, text, copy = 1). | nam_view.js (call), setlists.js (call/guard), tone_view.js (call) | high | called directly; bytes `558bec8a450c538b` |
| `0x1a1b30` | Variant::destroy | Destroys a Variant (the 16-byte typed value the editor reads and writes). | floor_settings_live.js (call), floor_store_live.js (call), target_binding.js (call/guard) | high | called directly; bytes `568bf18b0683c0f6` |
| `0x1a5b20` | showEditorOnConnect | Routine that shows the editor window when a device connects. | window_keep.js (comment) | medium | called directly; bytes `558bec6aff68d7a2` |
| `0x1a6ac0` | String::construct | Constructs an HX Edit string used as a Variant argument. | target_binding.js (call/guard) | high | called directly; bytes `558bec6aff68c4a4` |
| `0x1f7460` | HXCustomTab::layout | Lays out a custom tab strip (the library tabs). | nam_view.js (call) | high | called directly; bytes `558bec83ec208d45` |
| `0x1f77e0` | HXCustomTab::configure | Configures one tab of a custom tab strip (index, value). | nam_view.js (call) | high | called directly; bytes `558bec8a55088b45` |
| `0x20aef0` | HXIRViewController::clear | Clear the selected IR slots (HX Edit's own Clear). | nam_view.js (call) | high | called directly; bytes `558bec6aff68bd2c` |
| `0x20afb0` | HXIRViewController::copy | Copy the selected IR. | nam_view.js (call) | high | called directly; bytes `558bec51568bf183` |
| `0x20b080` | HXIRViewController::export | Export the selected IRs. | nam_view.js (call) | high | called directly; bytes `558bec6aff68432d` |
| `0x20b4b0` | HXIRViewController::import | Import IRs (opens HX Edit's file dialog). | nam_view.js (call) | high | called directly; bytes `558bec6aff68cd1f` |
| `0x20b7c0` | HXIRViewController::paste | Paste an IR. | nam_view.js (call) | high | called directly; bytes `558bec6aff68b52d` |
| `0x20c3f0` | HXIRViewController::inventory | IR list refresh from the device inventory; hooked to observe the slot list. | nam_view.js (hook), native_export_observer.js (ref) | high | called directly; bytes `558bec6aff68752e` |
| `0x20df60` | HXIRViewController::refreshSelection | Refreshes the IR view for the current selection. | nam_view.js (call) | high | called directly; bytes `578bf98b4f3c85c9` |
| `0x20e020` | HXIRViewController::onEvent | IR view controller event handler (its vtable slot 8). | nam_import.js (hook) | high | slot +0x20 of `HXIRViewController`; bytes `558bec6aff688730` |
| `0x2123c0` | irImportFiles | IR import of a list of files; called to import converted captures. | nam_import.js (ref) | high | called directly; bytes `558bec6aff684c33` |
| `0x214ee0` | HXLibrarianViewController::dtor | Library container destructor (vtable slot 0); hooked to drop our state. | nam_view.js (hook), nav_banner.js (hook/guard) | high | slot +0x0 of `HXLibrarianViewController`; bytes `558bec568bf1c706` |
| `0x215130` | HXLibrarianViewController::refresh | Library refresh (first paint); hooked for the navigation banner. | nav_banner.js (ref/guard) | high | called directly; bytes `558bec83ec08568b` |
| `0x2156a0` | HXLibrarianViewController::showTab | Library tab switch (tab index); hooked by nam_view, nav_banner and setlists. | nam_view.js (hook), nav_banner.js (ref/guard), setlists.js (hook) | high | called directly; bytes `558bec538b5d0856` |
| `0x216e00` | HXModelSelectViewController::dtor | Block picker controller destructor (vtable slot 0). | tone_view.js (hook) | high | slot +0x0 of `HXModelSelectViewController`; bytes `558bec6aff68c0f4` |
| `0x217120` | HXModelSelectViewController::onEvent | Block picker event handler (vtable slot 1): "cva!", "sbl!", "srg!"... | tone_view.js (ref) | high | slot +0x4 of `HXModelSelectViewController`; bytes `558bec6aff686839` |
| `0x218a00` | pickerNotification | Block picker notification handler (editor notifications); hooked by nam_view, tone_view and focus_view. | focus_view.js (hook), nam_view.js (hook), tone_view.js (hook) | high | called directly; bytes `558bec6aff689e3a` |
| `0x21a470` | pickerChooseModel | Block picker: "this model for the block" (a click on a model row). | target_binding.js (comment), tone_view.js (ref/guard) | high | called directly; bytes `558bec6aff68bd3c` |
| `0x21e500` | HXModelSelectViewController::syncToCursor | Block picker: show the selected block's category and model. | tone_view.js (hook) | high | called directly; bytes `558bec6aff687743` |
| `0x23cb50` | HXParamView::sliderValue | Reads a parameter slider's value as a Variant (vtable slot 120). | target_binding.js (call/guard) | high | slot +0x1e0 of `HXParamView`; bytes `558bec6aff68b671` |
| `0x240210` | HXPresetViewController::ctor | Presets list controller constructor. | setlists.js (hook/guard) | high | called directly; bytes `558bec6aff682e76` |
| `0x244a60` | HXPresetViewController::onEvent | Presets list command handler (vtable slot 1). | setlists.js (hook/guard) | high | slot +0x4 of `HXPresetViewController`; bytes `558bec6aff68357a` |
| `0x25f3d0` | favoriteDialogSetup | Sets up the "add favorite" dialog with a category for the new entry. | tone_view.js (hook/guard) | high | called directly; bytes `558bec56ff75088b` |
| `0x263fa0` | SignalFlowModel::planMoves | Signal-flow drop: the blocks an insert moves (name, row, column), worked out on a copy of the path into a move list; called by the chain drop 0x4127b0. | tone_view.js (call/guard) | medium | called directly; bytes `558bec6aff683d94` |
| `0x264e70` | SignalFlowModel::cellAt | Signal-flow model: the cell at (row, column). | tone_view.js (call/guard) | high | called directly; bytes `558bec568b750883` |
| `0x265df0` | SignalFlowModel::openGap | Opens a gap at a drop position during a drag; replaced so REPLACE zones open none. | tone_view.js (replace/call/guard) | high | called directly; bytes `558bec53578bf98b` |
| `0x265e50` | SignalFlowModel::cellEmpty | True when a cell holds no block. | tone_view.js (call/guard) | high | called directly; bytes `83390075128b410c` |
| `0x269540` | HXSignalFlowData::resolve | Resolves one path object (SFObj): reads "@model" and sets SFObj+0x24. | tone_view.js (hook) | high | called directly; bytes `558bec6aff68e498` |
| `0x26aa10` | HXSliderParamView::dtor | Parameter slider row destructor (vtable slot 0). | nam_view.js (hook) | high | slot +0x0 of `HXSliderParamView`; bytes `558bec568bf18b86` |
| `0x26b690` | HXSliderParamView::onEvent | Parameter slider row event handler (vtable slot 93): every user change goes through it. | nam_view.js (hook/call) | high | slot +0x174 of `HXSliderParamView`; bytes `558bec538b5d0c56` |
| `0x26b9b0` | HXSliderParamView::refresh | Parameter slider row refresh (vtable slot 68). | nam_view.js (hook) | high | slot +0x110 of `HXSliderParamView`; bytes `558bec6aff68b99a` |
| `0x26c440` | sliderRowActivate | The row's double-click / Enter: inline edit or popup. | nam_view.js (hook) | high | called directly; bytes `566a018bf1e8a6db` |
| `0x26e680` | HXSliderParamView::rebuildModelMenu | Rebuilds the row's popup menu (the NAM capture list). | nam_view.js (hook/call) | high | called directly; bytes `558bec6aff68d99c` |
| `0x26f870` | HXSnapshotsViewController::onEvent | Snapshot control handler, incl. rename (comment only). | target_binding.js (comment) | medium | slot +0x4 of `HXSnapshotsViewController`; bytes `558bec6aff688d9e` |
| `0x291b20` | undoHistoryClear | The undo buffer's clear (this = editor+0x270), as a preset load calls it: empties the records, keeps the position, posts the buffer's change; takes a look mark back with nothing sent (lookMarksPreset). | target_binding.js (call/guard), workbench_layout.js (comment) | medium | called directly; bytes `558bec6aff682dcb` |
| `0x2929d0` | undoRecordAtPosition | The undo record at the undo position (comment only). | target_binding.js (comment) | medium | called directly; bytes `568bf1578d7e088b` |
| `0x35e800` | appCommand | Application command entry (menu commands); used to run HX Edit's own commands. | tone_view.js (ref) | high | called directly; bytes `558bec568bf1807e` |
| `0x363f00` | librarianCtorHelper | Called by the library container constructor; hooked for the call returning to 0x214de1. | nam_view.js (hook) | high | called directly; bytes `558bec83ec14568b` |
| `0x368cf0` | CDropTarget::DragEnter | OLE drop target DragEnter (vtable slot 3). | nam_import.js (hook) | high | slot +0xc of `CDropTarget`; bytes `558bec8b550c83ec` |
| `0x368d70` | CDropTarget::DragLeave | OLE drop target DragLeave (vtable slot 5). | nam_import.js (hook) | high | slot +0x14 of `CDropTarget`; bytes `558bec83ec20a140` |
| `0x368ec0` | CDropTarget::Drop | OLE drop target Drop (vtable slot 6). | nam_import.js (hook) | high | slot +0x18 of `CDropTarget`; bytes `558bec8b550c83ec` |
| `0x3776a0` | DragItems::add | Adds an item to a drag's item list. | tone_view.js (call/guard) | high | called directly; bytes `558bec538bd95657` |
| `0x377740` | DragItems::clear | Clears a drag's item list. | tone_view.js (call/guard) | high | called directly; bytes `558bec83ec088bc1` |
| `0x3777f0` | DragItems::find | Finds an item of a drag by type. | tone_view.js (call/guard) | high | called directly; bytes `558bec8b0185c074` |
| `0x379fb0` | ItemArray::count | Count of a list's / grid's rows. | nam_view.js (call), tone_view.js (call) | high | called directly; bytes `8b417c8b4008c3cc` |
| `0x37a010` | HXCommandGrid::selected | Grid view: its clicked tile. | tone_view.js (call) | high | called directly; bytes `558bec5156578bf9` |
| `0x37a1d0` | HXCommandGrid::append | Grid view: add a tile (index, label, picture, 0, row, model, flags, redraw). | tone_view.js (call) | high | called directly; bytes `558bec538bd983bb` |
| `0x37a460` | HXCommandGrid::hitTest | Grid view: the tile under a point. | tone_view.js (call/guard) | high | called directly; bytes `558bec83ec105356` |
| `0x37ab70` | XGGridWidget::onDoubleClick | Grid view double-click (vtable slot 82), sends "drg!" (comment only). | tone_view.js (comment) | medium | slot +0x148 of `XGGridWidget`; bytes `558bec837d0c0056` |
| `0x37aba0` | XGGridWidget::onMouseDown | Grid view mouse-down (vtable slot 80), sends "srg!". | tone_view.js (hook/guard) | high | slot +0x140 of `XGGridWidget`; bytes `558bec5156576a00` |
| `0x37c8a0` | Image::retain | Image reference count +1. | tone_view.js (call) | high | called directly; bytes `ff411cc3cccccccc` |
| `0x37d2f0` | imageCache | Returns HX Edit's image cache (plain function, no this). | tone_view.js (call) | high | called directly; bytes `558bec6aff68362b` |
| `0x37d3e0` | ImageCache::named | Image cache: image for a bare file name. | tone_view.js (call) | high | called directly; bytes `558bec6aff68702b` |
| `0x37f5b0` | XGListBoxWidget::clearRows | List: remove all rows. | nam_view.js (call) | high | called directly; bytes `558bec83ec145356` |
| `0x37f690` | XGListBoxWidget::clearSelection | List: clear the selection. | nam_view.js (call), tone_view.js (call) | high | called directly; bytes `558bec83ec2c5356` |
| `0x37fc20` | XGListBoxWidget::drawItem | List row painter (gfx, RECT*, row, index) (vtable slot 111). | tone_view.js (hook/guard) | high | slot +0x1bc of `XGListBoxWidget`; called directly; bytes `558bec81eccc0100` |
| `0x3804f0` | XGListBoxWidget::indexOfUserData | List: row index of a user-data pointer (comment only). | tone_view.js (comment) | medium | called directly; bytes `558bec53568b717c` |
| `0x380610` | XGListBoxWidget::itemAt | List: row record at an index. | nam_import.js (call) | high | called directly; bytes `558bec8b417c8b4d` |
| `0x380780` | XGListBoxWidget::selectedRow | List: the selected row record. | tone_view.js (call) | high | called directly; bytes `558bec5156578bf9` |
| `0x3808a0` | XGListBoxWidget::selectedRows | List: fills a buffer with the selected row indexes. | nam_view.js (call) | high | called directly; bytes `558bec51568b717c` |
| `0x380940` | XGListBoxWidget::addItem | List: add a row (insertAt, text, image, aux, id, userData, flags, redraw). | nam_view.js (call), tone_view.js (hook/call) | high | called directly; bytes `558bec515356578b` |
| `0x380b50` | XGListBoxWidget::hitTest | List: the row under a point. | tone_view.js (call/guard) | high | called directly; bytes `558bec83ec14538b` |
| `0x3814c0` | XGListBoxWidget::onDoubleClick | List double-click (vtable slot 82), sends "dbl!" (comment only). | tone_view.js (comment) | medium | slot +0x148 of `XGListBoxWidget`; bytes `558bec51837d0c00` |
| `0x3821d0` | XGListBoxWidget::selectRow | List: select a row (index, select, notify, redraw). | nam_view.js (call), tone_view.js (call) | high | called directly; bytes `558bec51568bf183` |
| `0x386220` | Chooser::itemAt | Chooser (menu button) item array: item at an index. | setlists.js (guard) | high | called directly; bytes `558bec8b417c8b4d` |
| `0x386590` | Chooser::appendItem | Chooser: append an item (comment only). | setlists.js (comment) | medium | called directly; bytes `558bec6aff683730` |
| `0x389f30` | XGRadioWidget::button | Radio group: the button with an id. | nam_view.js (call) | high | called directly; bytes `558bec8b417c8b4d` |
| `0x38ad60` | Window::focusedWidget | A window's focused widget ([window+0x78]). | tone_view.js (call/guard) | high | called directly; bytes `8b4178c3cccccccc` |
| `0x38ae50` | Window::dragDrop | Window drag-and-drop: drop (sameSource, POINT*, Item*, DropInfo*). | tone_view.js (call/guard) | high | called directly; bytes `558bec83ec1032c0` |
| `0x38aec0` | Window::dragLeave | Window drag-and-drop: leave. | tone_view.js (call/guard) | high | called directly; bytes `558bec568bf18b96` |
| `0x38af00` | Window::dragOver | Window drag-and-drop: over (sameSource, POINT*, mods, dd, allowed, DropInfo*). | tone_view.js (call/guard) | high | called directly; bytes `558bec8b451c83ec` |
| `0x3ac030` | HXPopupMenu::itemAt | Chooser's item: add ecx, 0x150; jmp 0x386220. | setlists.js (guard) | high | called directly; bytes `558bec81c1500100` |
| `0x3ac110` | HXPopupMenu::append | Popup menu: append an entry (index, label, id, options, disabled); replaced to restyle NAM entries. | nam_view.js (replace/call) | high | called directly; bytes `558bec5657ff7518` |
| `0x3ac940` | HXPopupMenu::select | Popup menu: select a value (value, event, redraw) (vtable slot 68). | tone_view.js (call/ref) | high | slot +0x110 of `HXPopupMenu`; bytes `558bec56578bf1e8` |
| `0x3b5cc0` | Widget::glideTo | Animated move of a widget (RECT*, ms, easing, flag): the block glide. | tone_view.js (hook/guard) | high | called directly; bytes `558bec6aff68e445` |
| `0x3b5e00` | Widget::relayout | Lays a widget out again by its anchors. | nam_view.js (ref), tone_view.js (call) | high | called directly; bytes `558bec83ec208bc1` |
| `0x3b7940` | Widget::setEnabled | Widget: enabled (enabled, redraw). | nam_view.js (call) | high | called directly; bytes `558bec538b5d0856` |
| `0x3b7ae0` | Widget::find | Widget: find a descendant by four-character id (id, deep). | nam_view.js (call), nav_banner.js (call/guard), tone_view.js (call) | high | called directly; bytes `558bec518bc15389` |
| `0x3b7e00` | Widget::origin | Widget: its origin in the window (POINT* out). | focus_view.js (call/guard), nam_view.js (call), nav_banner.js (call/guard), tone_view.js (call) | high | called directly; bytes `558bec83ec08568b` |
| `0x3b7f30` | Widget::anchor | Widget: read an anchor (side). | nam_view.js (call) | high | called directly; bytes `558bec8b41548b80` |
| `0x3b8790` | Widget::parent | Widget: its parent. | nam_view.js (call), nav_banner.js (call/guard) | high | called directly; bytes `8b41548b80b40000` |
| `0x3b8a60` | Widget::bounds | Widget: pointer to its bounds rectangle (left, top, right, bottom). | tone_view.js (call) | high | called directly; bytes `8b41548b88b40000` |
| `0x3b8bf0` | Widget::window | Widget: the window it is in. | tone_view.js (call/guard) | high | called directly; bytes `53568bd9578b7b54` |
| `0x3b8f20` | Widget::value | Widget: its integer value. | nam_view.js (call) | high | called directly; bytes `8b41548b401cc3cc` |
| `0x3ba100` | Widget::isVisible | Widget: visible (recursive flag). | nam_view.js (call), nav_banner.js (call/guard), tone_view.js (call) | high | called directly; bytes `558bec8b41548b80` |
| `0x3baa40` | Widget::redraw | Widget: invalidate / redraw. | nam_view.js (call), tone_view.js (call) | high | called directly; bytes `568bf18b46548b88` |
| `0x3baae0` | Widget::relayoutByParent | Widget layout pass driven by the parent; hooked with 0x3b5e00 to keep our panes placed. | nam_view.js (ref) | high | called directly; bytes `558bec83ec088b51` |
| `0x3bbef0` | Widget::setAnchor | Widget: set an anchor (side, value, redraw). | nam_view.js (call), nav_banner.js (call/guard) | high | called directly; bytes `558bec8bd18b4254` |
| `0x3bc160` | Widget::setFocus | Widget: give or take keyboard focus (focus, why). | tone_view.js (call/guard) | high | called directly; bytes `558bec568bf18b46` |
| `0x3bcb20` | Widget::setValue | Widget: set its integer value (value, notify, redraw). | nam_view.js (call), setlists.js (call/guard) | high | called directly; bytes `558bec807d1000b8` |
| `0x3bcb50` | Widget::setValueBase | Base setValue many classes share (comment only). | tone_view.js (comment) | medium | called directly; in a table; bytes `558bec83ec108b55` |
| `0x3bcff0` | Widget::setVisible | Widget: show or hide (visible, redraw). | nam_view.js (call), nav_banner.js (call/guard) | high | called directly; bytes `558bec83ec10568b` |
| `0x3bd120` | Widget::notify | Widget event dispatch (event, sender, data): every "xxx!" event passes here. | nam_view.js (hook), nav_banner.js (hook/guard) | high | called directly; bytes `558bec53568b7508` |
| `0x3c0fb0` | HXModelCatalog::buildAmpCab | Builds the Amp+Cab category when the catalog loads. | tone_view.js (hook/guard) | high | called directly; bytes `558bec6aff68454b` |
| `0x3c24e0` | HXModelCatalog::findModel | Catalog: model record by symbolic id (id, variant). | nam_view.js (hook), tone_view.js (hook) | high | called directly; bytes `558bec6aff68b54b` |
| `0x3c2710` | ModelObj::category | Model record -> its category record (comment only). | tone_view.js (comment) | medium | called directly; bytes `8b413085c074048b` |
| `0x3c2f70` | CategoryObj::image | Category record -> its picture (lazy, cached). | tone_view.js (call) | high | called directly; bytes `568bf1837e1c0075` |
| `0x3c2fb0` | ModelObj::image | Model record -> its picture (lazy, cached). | tone_view.js (hook/guard) | high | called directly; bytes `568bf1837e200075` |
| `0x3c90c0` | HXModelCatalog::loadFavorites | Rebuilds the favorites from the device answer. | nam_view.js (comment), tone_view.js (hook/guard) | high | called directly; bytes `558bec6aff68e252` |
| `0x3cf540` | App::librarian | lea eax, [ecx+0x104]: the Librarian object inside the app object. | nam_view.js (ref/guard) | high | called directly; bytes `8d8104010000c3cc` |
| `0x3d9f30` | Librarian::deleteFavorites | Librarian: delete a list of favorites on the device. | nam_view.js (call/ref/guard) | high | called directly; bytes `558bec6aff68dd6d` |
| `0x3da2b0` | Librarian::clearIrSlots | Librarian: clear a list of IR slots on the device; replaced so the slot check is told. | nam_view.js (replace/call) | high | called directly; bytes `558bec6aff684d6e` |
| `0x3e2b60` | Librarian::worker | Librarian worker routine; observed for the IR export. | native_export_observer.js (ref) | high | handed on as a callback; bytes `558bec6aff68b279` |
| `0x3f5f40` | Librarian::submit | Librarian: submit an operation (operation*, callback*, flag). | nam_view.js (call), native_export_observer.js (ref) | high | called directly; bytes `558bec6aff68ec8c` |
| `0x3f89c0` | Librarian::loadPreset | Librarian model: load preset (setlist, index) (operation 29). | setlists.js (call/guard) | high | called directly; bytes `558bec6aff687d6d` |
| `0x3fb7a0` | Librarian::renamePreset | Librarian model: rename a stored preset (setlist, index, String*) (operation 3). | setlists.js (call/guard) | high | called directly; bytes `558bec6aff683c93` |
| `0x3fc720` | Librarian::getPresetNames | Librarian model: ask preset names (setlist, first, last) (operation 2). | setlists.js (call/guard) | high | called directly; bytes `558bec6aff68ad90` |
| `0x3fcbc0` | Librarian::getSetlistNames | Librarian model: ask setlist names (first, last) (operation 9). | setlists.js (call/guard) | high | called directly; bytes `558bec6aff687d6d` |
| `0x401500` | HXLibrarianListBox::dtor | Librarian list destructor (vtable slot 0). | nam_view.js (hook) | high | slot +0x0 of `HXLibrarianListBox`; bytes `558bec568bf18d8e` |
| `0x401580` | HXLibrarianListBox::drawRow | Librarian list row painter (comment only). | tone_view.js (comment) | medium | called directly; bytes `558bec81eca80100` |
| `0x401ec0` | HXLibrarianListBox::rowColour | Librarian list: a row's text colour (out colour*, index) (vtable slot 112). | nam_view.js (hook/guard) | high | slot +0x1c0 of `HXLibrarianListBox`; bytes `558bec538b5d0c56` |
| `0x402e70` | HXModelBrowserListBox::onMouseDown | Picker list mouse-down (vtable slot 80), sends "sbl!". | tone_view.js (hook/guard) | high | slot +0x140 of `HXModelBrowserListBox`; bytes `558bec83ec0c5357` |
| `0x40a780` | HXSFVItem::drawFrame | Chain block: draws its tile and outline at the picture's bounds; replaced for large pictures. | tone_view.js (replace/call) | high | called directly; bytes `558bec83ec1c538b` |
| `0x40ac90` | HXSFVItem::pictureRect | Chain block: the rectangle its hover buttons are placed by. | tone_view.js (hook) | high | called directly; bytes `558bec83ec10568b` |
| `0x40adc0` | HXSFVItem::setReplaceHighlight | Chain block: dim to show it will be replaced. | tone_view.js (call/guard) | high | called directly; bytes `558bec8a4508568b` |
| `0x40ae70` | HXSFVItem::refresh | Chain block: refresh icon, label and colour from its model. | tone_view.js (hook/call) | high | called directly; bytes `558bec6aff683ea1` |
| `0x40b790` | HXSFVItem::applyLook | Chain block: label colour and picture opacity from the block's state. | tone_view.js (hook/call) | high | called directly; bytes `558bec83ec0cf30f` |
| `0x40c6b0` | DropZones::push | Signal-flow view: add a drop zone. | tone_view.js (call/guard) | high | called directly; bytes `558bec568bf1578b` |
| `0x40e730` | HXSignalFlowView::buildDropZones | Builds the drop zones for a drag over the chain. | tone_view.js (hook/guard) | high | called directly; bytes `558bec83ec605357` |
| `0x40eff0` | HXSignalFlowView::itemAt | The chain item at (row, column). | tone_view.js (call/guard) | high | called directly; bytes `558bec8b417c3d05` |
| `0x411ab0` | L6Array<MoveOperation>::~L6Array | Frees a move list and its names (the chain drop frees its own at 0x412d51). | tone_view.js (call/guard) | medium | called directly; bytes `558bec6aff6860bf` |
| `0x411cb0` | L6Array<MoveOperation> table entry | First entry of the move list's table (checked before a list is built). | tone_view.js (ref) | medium | in a table; bytes `558bec568bf1e8f5` |
| `0x412560` | HXSignalFlowViewController::onEvent | Signal-flow controller event handler (vtable slot 1). | tone_view.js (hook/guard) | high | slot +0x4 of `HXSignalFlowViewController`; bytes `558bec6aff687ca7` |
| `0x413a90` | HXSignalFlowViewController::dragLeave | Signal-flow controller drag leave (vtable slot 3). | tone_view.js (hook/guard) | high | slot +0xc of `HXSignalFlowViewController`; bytes `558bec6aff68b5a7` |
| `0x413d70` | HXSignalFlowViewController::dragOver | Signal-flow controller drag over (vtable slot 2). | tone_view.js (hook/guard) | high | slot +0x8 of `HXSignalFlowViewController`; bytes `558bec6aff6855a8` |
| `0x422b10` | HXWidgetFactory::create | Widget factory: makes the class for an XML widget by its id (vtable slot 17). | nam_view.js (hook) | high | slot +0x44 of `HXWidgetFactory`; bytes `558bec6aff687bc0` |
| `0x477410` | Transport::request | The request sender of a service's transport (thiscall: transport, service, command, params Variant, result Variant): one message out, waits up to 5 s for the answer with its sequence number; 0 (result filled), the device's error code, or HX Edit's own (-19, -25, -28, -1000, -2000). Hooked to count HX Edit's own requests; called for the Floor's capture store. | floor_settings_live.js (hook/call), floor_store_live.js (hook/call) | high | called directly |
| `0x483e40` | editorAddJoin | Adds a mixer (join) (comment only). | target_binding.js (comment) | medium | called directly; bytes `558bec6aff688842` |
| `0x484970` | editorAddSplit | Adds a split (comment only). | target_binding.js (comment) | medium | called directly; bytes `558bec6aff684844` |
| `0x495f90` | HelixEditBufferContext::dspLoad | DSP load of one DSP as a float (device, dsp). | dsp_meter.js (call/guard) | high | called directly; bytes `558bec515356578b` |
| `0x4972b0` | HelixEditBufferContext::readProperty | Property reader the DSP meter learns the device object from. | dsp_meter.js (hook/guard) | high | called directly; bytes `558bec6aff688b63` |
| `0x4c7d60` | mixerMove | The mixer's own move code (comment only). | target_binding.js (comment) | medium | called directly; bytes `558bec6aff687eb5` |
| `0x4c8800` | splitMove | The split's own move code (comment only). | target_binding.js (comment) | medium | called directly; bytes `558bec6aff687eb5` |
| `0x4d5cf0` | joinRemove | Remove of a join (comment only). | target_binding.js (comment) | medium | called directly; bytes `558bec6aff6872c8` |
| `0x4d66b0` | splitRemove | Remove of a split (comment only). | target_binding.js (comment) | medium | called directly; bytes `558bec6aff68bac9` |
| `0x4ff300` | HelixEditorLibrarian::addBlock | Editor: add a block (dsp, &symbol, &cell, flags) (vtable +0xa8). | focus_view.js (ref), target_binding.js (call/ref) | high | slot +0xa8 of `HelixEditorLibrarian`; bytes `558bec6aff68dd0b` |
| `0x4ffa80` | HelixEditorLibrarian::undoOpen | Editor: open an undo group (vtable +0xd4). | target_binding.js (call) | high | slot +0xd4 of `HelixEditorLibrarian`; bytes `558bec6aff68ddd0` |
| `0x500320` | HelixEditorLibrarian::canPaste | Editor: can the store be pasted here (vtable +0xc8). | target_binding.js (call), tone_view.js (call/guard) | high | slot +0xc8 of `HelixEditorLibrarian`; bytes `558bec6aff682d22` |
| `0x5034b0` | HelixEditorLibrarian::copyBlock | Editor: copy a block to a store (vtable +0xb8). | target_binding.js (call) | high | slot +0xb8 of `HelixEditorLibrarian`; bytes `558bec6aff68750c` |
| `0x503b60` | HelixEditorLibrarian::slot99 | Editor routine hooked with the picker press (vtable slot 99). | tone_view.js (hook/guard) | high | slot +0x18c of `HelixEditorLibrarian`; bytes `558bec6aff68ee12` |
| `0x5044b0` | HelixEditorLibrarian::undoClose | Editor: close an undo group (vtable +0xd8). | target_binding.js (call) | high | slot +0xd8 of `HelixEditorLibrarian`; bytes `558bec6aff68ddd0` |
| `0x504630` | HelixEditorLibrarian::canUndoRedo | Editor: is there a step to undo (0) / redo (1) (vtable +0xe4). | target_binding.js (call) | high | slot +0xe4 of `HelixEditorLibrarian`; bytes `558bec81c1700200` |
| `0x504f50` | HelixEditorLibrarian::readValue | Editor: read a value (dsp, group, key, out Variant) (vtable +0x88). | target_binding.js (call/class-check/guard), tone_view.js (ref) | high | slot +0x88 of `HelixEditorLibrarian`; bytes `558bec6aff684c14` |
| `0x511c80` | HelixEditorLibrarian::isChanged | Editor: does the loaded preset have unsaved changes (vtable +0x5c): one byte of its edit buffer. Save Preset (0x64) is dropped without a word while it is 0; the yellow dot asks it too. | target_binding.js (call) | high | slot +0x5c of `HelixEditorLibrarian`; bytes `53568bf1578d8e34` |
| `0x5123c0` | HelixEditorLibrarian::moveBlock | Editor: move a block (vtable +0xa0). | focus_view.js (ref), target_binding.js (call) | high | slot +0xa0 of `HelixEditorLibrarian`; bytes `558bec6aff684828` |
| `0x513620` | HelixEditorLibrarian::paste | Editor: paste a store at a cell (vtable +0xc4). | focus_view.js (ref), target_binding.js (call), tone_view.js (hook/guard) | high | slot +0xc4 of `HelixEditorLibrarian`; bytes `558bec6aff688d29` |
| `0x514aa0` | HelixEditorLibrarian::recordFloorChange | Editor: file a change made on the Floor as an undo record of the whole preset (kind 11, begun and committed at once; replaces an open step). Held back while a step of ours is open. | target_binding.js (hook/guard) | high | called directly; bytes `558bec6aff68e52a` |
| `0x514bb0` | HelixEditorLibrarian::redo | Editor: redo (vtable +0xe0). | focus_view.js (hook/guard), target_binding.js (call) | high | slot +0xe0 of `HelixEditorLibrarian`; bytes `5181c170020000e8` |
| `0x514bc0` | HelixEditorLibrarian::removeBlock | Editor: remove a block (vtable +0xb0). | focus_view.js (ref), target_binding.js (call) | high | slot +0xb0 of `HelixEditorLibrarian`; bytes `558bec6aff68852b` |
| `0x5159b0` | HelixEditorLibrarian::savePreset | Editor: store the edit buffer at a preset address (vtable +0x118). | tone_view.js (ref) | high | slot +0x118 of `HelixEditorLibrarian`; bytes `558bec6aff68e52c` |
| `0x517880` | HelixEditorLibrarian::setChanged | Editor: sets that changed state (vtable +0x60) under its lock; nothing else, nothing sent. | target_binding.js (call) | high | slot +0x60 of `HelixEditorLibrarian`; bytes `558bec568bf1578d` |
| `0x5178c0` | HelixEditorLibrarian::writeValue | Editor: write a value (dsp, group, key, Variant, flags) (vtable +0x7c). | focus_view.js (ref), target_binding.js (call/class-check/guard), tone_view.js (ref) | high | slot +0x7c of `HelixEditorLibrarian`; bytes `558bec6aff686630` |
| `0x51aaf0` | HelixEditorLibrarian::undo | Editor: undo (vtable +0xdc). | focus_view.js (hook/guard), target_binding.js (call/class-check), tone_view.js (class-check) | high | slot +0xdc of `HelixEditorLibrarian`; bytes `5181c170020000e8` |
| `0x54fac0` | blockTypeFromCategory | Derives a block's "@type" from the model definition's category (comment in nam_catalog.py). | nam_catalog.py (comment) | medium | called directly; bytes `558bec8b450883f8` |
| `0x554010` | HelixServiceBase::isOfflineDevice | Is the service's device the legacy offline one (a struct path, not msgpack)? | floor_settings_live.js (call), floor_store_live.js (call) | high | called directly |
| `0x554020` | HelixServiceBase::isReady | Connected, open and with a transport (thiscall, argument 0: a non-zero one returns with the service's lock held). | floor_settings_live.js (call), floor_store_live.js (call) | high | called directly |
| `0x5a7dc0` | Variant::fromMsgpack | Reads msgpack bytes into a Variant (cdecl: bytes, length, out Variant, flags 0: a str becomes data). | floor_settings_live.js (call), floor_store_live.js (call) | high | called directly |
| `0x5a7ed0` | Variant::toMsgpack | Writes a Variant as msgpack into a growable buffer (cdecl: Variant, buffer, flags 0). | floor_settings_live.js (call), floor_store_live.js (call) | high | called directly |
| `0x5b4200` | menuFindCommand | Searches a native menu for a command id (menu, id). | menu_row.js (hook/guard) | high | called directly; bytes `558bec83ec305356` |
| `0x5b4740` | menuCommandHandler | The window's command handler (comment only). | menu_row.js (comment) | medium | called directly; bytes `558bec518b4510b9` |
| `0x60ccc0` | showWindowHelper | Framework helper (hwnd, show, activate) that shows a window. | window_keep.js (hook/guard) | high | called directly; bytes `558bec568b750885` |
| `0x61bcb3` | crt::free | The C runtime's free (the msgpack buffer's memory). | floor_settings_live.js (call), floor_store_live.js (call) | high | called directly; in a table |
| `0x61bcce` | operator new | HX Edit's allocator (the move list's items, as the chain drop allocates them at 0x412772). | tone_view.js (call/guard) | high | called directly; in a table; bytes `8bff558bec5de997` |

## Return addresses (how a hook tells one caller from another)

| Address | Name | What it is | Used by | How sure | Checked by |
|---|---|---|---|---|---|
| `0x1a603e` | showEditorOnConnect.return | Return address of that call: how window_keep tells this show from the others. | window_keep.js (ref) | high | follows a call to `0x60ccc0` |
| `0x204924` | sidebarRow.return | Return address of the list append that adds a favorites row in the sidebar. | tone_view.js (ref) | high | follows a call to `0x380940` |
| `0x214de1` | librarianCtor.return | Return address inside the library container constructor after call 0x363f00. | nam_view.js (return-check) | high | follows a call to `0x363f00` |
| `0x2153b4` | tabSwitch.return | Return address of HX Edit's own call of the tab switch 0x2156a0. | nam_view.js (return-check) | high | follows a call to `0x2156a0` |
| `0x21dbf3` | pickerGridLoop.pictureReturn | Return address of that call: how the 0x3c2fb0 hook knows it is a grid tile. | tone_view.js (ref) | high | follows a call to `0x3c2fb0` |
| `0x21f55b` | syncToCursor.findModelReturn | Return address of that call. | tone_view.js (return-check) | high | follows a call to `0x3c24e0` |
| `0x25df6a` | newFavoriteRow.return | Return address of the list append that adds a new favorite's row. | tone_view.js (ref) | high | follows a call to `0x380940` |
| `0x26bfed` | sliderDisplay.return | Return address of the display-text call (0x421010) inside the slider row. | nam_view.js (ref) | high | follows a call to `0x421010` |
| `0x401a9f` | HXLibrarianListBox::drawRow.textReturn | Return address of its text call (0x1971e0). | nam_view.js (return-check) | high | follows a call to `0x1971e0` |
| `0x40c12c` | placeBypassButton.rectReturn | Return address of its pictureRect call. | tone_view.js (ref) | high | follows a call to `0x40ac90` |
| `0x40c1e5` | placeDeleteButton.rectReturn | Return address of its pictureRect call. | tone_view.js (ref) | high | follows a call to `0x40ac90` |
| `0x5b4781` | menuCommandHandler.find1Return | Return address of the first search call. | menu_row.js (ref) | high | follows a call to `0x5b4200` |
| `0x5b479d` | menuCommandHandler.find2Return | Return address of the second search call. | menu_row.js (ref) | high | follows a call to `0x5b4200` |

## Class tables (how an object is recognised)

| Address | Name | What it is | Used by | How sure | Checked by |
|---|---|---|---|---|---|
| `0x8ac12c` | L6Buffer::vtable | Class table of the growable buffer the msgpack writer fills. | floor_settings_live.js (ref), floor_store_live.js (ref) | high | class name `L6Buffer` |
| `0x8b42ac` | L6Array<L6String>::vtable | Class table of an array of strings. | nam_view.js (ref) | high | class name `?$L6Array@VL6String@@@@` |
| `0x8bb0dc` | L6Array<int>::vtable | Class table of an array of ints; written into arrays we build. | nam_view.js (class-check/ref) | high | class name `?$L6Array@I@@` |
| `0x8c35a0` | HXCustomTab::vtable | Class table of a library tab. | nam_view.js (class-check) | high | class name `HXCustomTab` |
| `0x8d948c` | HXModelSelectViewController::vtable | Class table of the block picker controller. | nam_view.js (class-check), target_binding.js (class-check) | high | class name `HXModelSelectViewController` |
| `0x8e0b24` | HXPresetViewController::vtable | Class table of the Presets list controller. | setlists.js (ref) | high | class name `HXPresetViewController` |
| `0x8e942c` | HXSliderParamView::vtable | Class table of a parameter slider row. | target_binding.js (class-check) | high | class name `HXSliderParamView` |
| `0x8fa0a4` | L6EdLib_UndoMgr::vtable | Class table of the editor's undo buffer (editor+0x270); checked before its clear. | target_binding.js (class-check) | high | class name `L6EdLib_UndoMgr` |
| `0x915358` | XGRadioWidget::vtable | Class table of a radio group. | nam_view.js (class-check) | high | class name `XGRadioWidget` |
| `0x9176e8` | XGTextMenuWidget::vtable | Class table of a text menu button (the Guitar / Bass menu). | tone_view.js (class-check) | high | class name `XGTextMenuWidget` |
| `0x919304` | HXModelCatalog::FavoriteObj::vtable | Class table of a favorite record. | nam_view.js (class-check), tone_view.js (ref) | high | class name `HXModelCatalog::FavoriteObj` |
| `0x91ebb4` | HXLibrarianListBox::vtable | Class table of the Librarian lists (presets, IRs, NAM). | nam_view.js (comment), tone_view.js (ref) | high | class name `HXLibrarianListBox` |
| `0x91fcd0` | HXModelBrowserListBox::vtable | Class table of the block picker lists. | tone_view.js (class-check/ref) | high | class name `HXModelBrowserListBox` |
| `0x924324` | HXSFVItem::vtable | Class table of a chain block widget. | tone_view.js (hook) | high | class name `HXSFVItem` |
| `0x926bd8` | L6Array<HXSignalFlowData::MoveOperation> table | The move list's table, written into a list built for 0x263fa0. | tone_view.js (ref) | high | class name `?$L6Array@UMoveOperation@HXSignalFlowData@@@@` |
| `0x92dc4c` | L6Mutex::vtable | Class table of a mutex. | nam_view.js (class-check) | high | class name `L6Mutex` |
| `0x962930` | HelixEditBufferContext::vtable | Class table of the device object the DSP meter reads. | dsp_meter.js (ref) | high | class name `HelixEditBufferContext` |
| `0x963dfc` | HelixEditorLibrarian::vtable | Class table of the editor (read / write / add / move / undo). | floor_settings_live.js (class-check), floor_store_live.js (class-check), focus_view.js (ref), nam_view.js (ref), target_binding.js (class-check), tone_view.js (ref) | high | class name `HelixEditorLibrarian` |
| `0x965244` | HelixEditorService::vtable | Class table of the editor service (service 6: the edit buffer, Global Settings 24 / 25 / 85 / 86). The editor-librarian's connect (its slot +0x1c, 0x502510) builds it (constructor 0x51acb0) and keeps it at editor-librarian +0x140; its transport is at +0x38, as for the librarian service. | floor_settings_live.js (class-check) | high | class name `HelixEditorService` |
| `0x966244` | HelixLibrarianService::vtable | Class table of the librarian service (service 2: presets, IRs, the Floor's capture store); its transport is at +0x38. | floor_store_live.js (class-check) | high | class name `HelixLibrarianService` |

## Places inside routines

| Address | Name | What it is | Used by | How sure | Checked by |
|---|---|---|---|---|---|
| `0x1a6034` | showEditorOnConnect.callBytes | push 1; push 1; push hwnd; call 0x60ccc0 inside 0x1a5b20. | window_keep.js (guard) | medium | bytes `6a016a0153e8826c4600` |
| `0x1a6039` | showEditorOnConnect.call | The call to the show-window helper 0x60ccc0 on device connect. | window_keep.js (comment) | low | bytes `e8826c460057c645` |
| `0x1b72cd` | controllerAssignRead | Where the controller-assign view reads "dsp0.block1.Gain.@controller" (comment only). | target_binding.js (comment) | low | bytes `ff90880000008b85` |
| `0x214c14` | libraryContainer.keepPresets | mov [edi+0x58], eax: the library container stores the Presets controller. | setlists.js (guard) | medium | bytes `894758` |
| `0x214e0c` | librarianCtor.refreshCall | Where the library container constructor calls the library refresh 0x215130 (comment only). | nav_banner.js (comment) | low | bytes `e81f0300008b5f50` |
| `0x2172e3` | pickerOnEvent.sideMenuTest | In the handler: sender is the Guitar/Bass menu and event is "cva!". | tone_view.js (guard) | medium | bytes `3bde0f854d06000081fa63766121` |
| `0x2172eb` | pickerOnEvent.sideMenu | Same place, named in comments. | tone_view.js (comment) | low | bytes `81fa637661210f85` |
| `0x2177ff` | pickerOnEvent.keepModel1.args | push row; mov ecx, edi before the call at 0x217802. | tone_view.js (guard) | medium | bytes `568bcf` |
| `0x217802` | pickerOnEvent.keepModel1 | Call of 0x21a470 in the "cva!" loop; redirected through our stub. | tone_view.js (ref) | medium | bytes `e8692c00008b4f58` |
| `0x217908` | pickerOnEvent.keepModel2.args | push row; mov ecx, edi before the call at 0x21790b. | tone_view.js (guard) | medium | bytes `568bcf` |
| `0x21790b` | pickerOnEvent.keepModel2 | Second call of 0x21a470 in the "cva!" loop; redirected. | tone_view.js (ref) | medium | bytes `e8602b00008b4f58` |
| `0x2179e0` | pickerOnEvent.keepModel3.args | mov ecx, edi; push row before the call at 0x2179e3. | tone_view.js (guard) | medium | bytes `8bcf50` |
| `0x2179e3` | pickerOnEvent.keepModel3 | Call of 0x21a470 on "sbl!" (selection change); redirected. | tone_view.js (ref) | medium | bytes `e8882a00008bf3e9` |
| `0x217d3c` | pickerOnEvent.gridClick | Where the handler reads the clicked grid tile on "srg!" (comment only). | tone_view.js (comment) | low | bytes `8b57603bda0f8575` |
| `0x21a565` | pickerChooseModel.none | Where the picker removes the block when "None" is chosen (comment only). | target_binding.js (comment) | low | bytes `ff90b00000008d4d` |
| `0x21aab1` | pickerChooseModel.ret | Its "ret 4" (one stack argument). | tone_view.js (guard) | medium | bytes `c20400` |
| `0x21b0b5` | pickerClearFavorite | HX Edit's own single-favorite Clear call sequence; byte-checked before deleteFavorites is used. | nam_view.js (ref/guard) | medium | bytes `8b4f088d45cc50e87f441b008bc8` |
| `0x21c56f` | pickerRowPicture | Where the picker computes a row's picture from the model (comment only). | tone_view.js (comment) | low | bytes `e89c611a0085c074` |
| `0x21db23` | pickerGridLoop | Loop that builds the grid tiles from the model column's rows (comment only). | tone_view.js (comment) | low | bytes `8b4b5856e8e42a16` |
| `0x21dbda` | pickerGridLoop.tileBytes | Bytes of the tile-building call sequence in that loop. | tone_view.js (guard) | medium | bytes `8b4dec426a010fb6c05056ffb1000100008bcf52e8bd531a00` |
| `0x21dbee` | pickerGridLoop.pictureCall | Call of ModelObj::image (0x3c2fb0) for a tile. | tone_view.js (comment) | low | bytes `e8bd531a008b75ec` |
| `0x21dbfd` | pickerGridLoop.append | Where a tile is appended (comment only). | tone_view.js (comment) | low | bytes `e8cec5150080be10` |
| `0x21f54f` | syncToCursor.findModelBytes | 12 bytes before the findModel call at 0x21f556, read as a guard. | tone_view.js (ref) | medium | bytes `8b4dc88d45ac50e8` |
| `0x21f556` | syncToCursor.findModelCall | The findModel(id, variant) call for the selected block. | tone_view.js (comment) | low | bytes `e8852f1a008bf889` |
| `0x229c47` | paramViewWrite | Where HX Edit's own parameter view writes a value (comment only). | target_binding.js (comment) | low | bytes `ff507c8d4d8cc645` |
| `0x22a602` | strncpy_s | C runtime strncpy_s, called by Chooser::appendItem at 0x3865fd (setlists.js names it, mistyped as 0xa2a602). | setlists.js (comment) | low | bytes `f464890d00000000` |
| `0x240238` | HXPresetViewController::ctor.this | mov esi, ecx in that constructor. | setlists.js (guard) | medium | bytes `8bf1` |
| `0x240341` | HXPresetViewController::ctor.model | mov [esi+0x29c], eax: stores its Librarian model. | setlists.js (guard) | medium | bytes `89869c020000` |
| `0x2403cc` | HXPresetViewController::ctor.setl | Its lookup of the "setl" chooser widget (comment only). | setlists.js (comment) | low | bytes `686c746573e80a77` |
| `0x244ac8` | presetsOnEvent.doubleClick | Its "plst" "dbl!" branch: load preset (comment only). | setlists.js (comment) | low | bytes `8b45108b8e9c0200` |
| `0x244ad1` | presetsOnEvent.loadCall | push row; push [esi+0x54]; call 0x3f89c0. | setlists.js (guard) | medium | bytes `ffb000010000ff7654e8e13e1b` |
| `0x244ae4` | presetsOnEvent.renameString | String(text, 1) made at the end of the list's inline rename. | setlists.js (guard) | medium | bytes `6a01ff75108d4dece84fcbf5ff` |
| `0x244be8` | presetsOnEvent.setlistChosen | Its "setl" "cva!" branch (comment only). | setlists.js (comment) | low | bytes `81ff637661217567` |
| `0x244bfd` | presetsOnEvent.setlistStore | mov [esi+0x54], edx: stores the chosen setlist index. | setlists.js (guard) | medium | bytes `8bd089565481f905` |
| `0x244c23` | presetsOnEvent.modelLoad | mov ecx, [esi+0x29c] before the call of 0x3fc720. | setlists.js (guard) | medium | bytes `8b8e9c020000` |
| `0x2552e5` | setlistNamesAnswer.start | Start of the "get setlist names" answer handler (comment only). | setlists.js (comment) | low | bytes `81f9050021007505` |
| `0x255437` | setlistNamesAnswer.end | End of that handler (comment only). | setlists.js (comment) | low | bytes `e9230100008b4ddc` |
| `0x2555b2` | setlistRenamedEvent | Device event after a setlist rename (comment only). | setlists.js (comment) | low | bytes `e809761a008b45d8` |
| `0x25596d` | setlistNamesAsk | dec eax; push eax; push 0; call 0x3fcbc0: HX Edit's own ask for all setlist names. | setlists.js (guard) | medium | bytes `48506a00e84a721a00` |
| `0x255971` | setlistNamesAsk.call | The call in that sequence (comment only). | setlists.js (comment) | low | bytes `e84a721a008b8eb0` |
| `0x3748ab` | windowSizeGetMenu | HX Edit's own GetMenu for its window size (comment only). | menu_row.js (comment) | low | bytes `7884c900f7d81bc0` |
| `0x37fe09` | XGListBoxWidget::drawItem.textColour | Where the row painter picks the text colour (comment only). | tone_view.js (comment) | low | bytes `8d8f980000008985` |
| `0x3865e0` | Chooser::appendItem.alloc | memset(item, 0, 0x140): an item is 0x140 bytes. | setlists.js (guard) | medium | bytes `68400100008bf86a0057` |
| `0x3865ef` | Chooser::appendItem.name | strncpy_s(item, 0x100, name, 0xff): the name is at +0. | setlists.js (guard) | medium | bytes `68ff000000ff750c680001000057e8` |
| `0x386608` | Chooser::appendItem.terminator | item[0xff] = 0. | setlists.js (guard) | medium | bytes `c687ff00000000` |
| `0x38b3d7` | inputDispatch.focusOnPress | Where a press gives a widget focus (comment only). | tone_view.js (comment) | low | bytes `e8840d03008b5d14` |
| `0x3c101c` | HXModelCatalog::buildAmpCab.categoryTest | cmp dword [edi+0x24], 0xa: the category-10 test in it. | tone_view.js (guard) | medium | bytes `837f240a` |
| `0x3c9519` | HXModelCatalog::loadFavorites.findModel | Its findModel call for each favorite. | tone_view.js (guard) | medium | bytes `e8c28fffff8945f0` |
| `0x3d3bf4` | favoriteDialog.findModel | findModel of the block's model for the add-favorite dialog (comment only). | tone_view.js (comment) | low | bytes `e8e7e8feff85c074` |
| `0x3fb80b` | Librarian::renamePreset.operation | mov [..], 3: the operation number. | setlists.js (guard) | medium | bytes `c745d803000000` |
| `0x3fb8a8` | Librarian::renamePreset.arg1 | Its first argument, the setlist. | setlists.js (guard) | medium | bytes `8b4508c745c00500` |
| `0x3fb93c` | Librarian::renamePreset.arg2 | Its second argument, the preset index. | setlists.js (guard) | medium | bytes `8b450cc745b00500` |
| `0x3fb9f2` | Librarian::renamePreset.arg3 | Its third argument, the name. | setlists.js (guard) | medium | bytes `ff75108bce` |
| `0x3fcc2b` | Librarian::getSetlistNames.operation | mov [..], 9: the operation number. | setlists.js (guard) | medium | bytes `c745d809000000` |
| `0x40b203` | HXSFVItem::refresh.setImage | In refresh: where the picture is set on the icon widget (comment only). | tone_view.js (comment) | low | bytes `8b8b800000006a00` |
| `0x40b225` | HXSFVItem::refresh.labelBrackets | In refresh: where SFObj+0x1e brackets the label (comment only). | tone_view.js (comment) | low | bytes `8b83880000008078` |
| `0x40c0e7` | HXSignalFlowView::placeBypassButton | Where the view places the bypass button (comment only). | tone_view.js (comment) | low | bytes `8b8fb00000006a01` |
| `0x40c192` | HXSignalFlowView::placeDeleteButton | Where the view places the delete button (comment only). | tone_view.js (comment) | low | bytes `8b8fb40000006a01` |
| `0x41200b` | chainDragEnd | End of a chain drag (comment only). | target_binding.js (comment) | low | bytes `ff90b00000008d4d` |
| `0x412932` | chainMoveCall | Where the chain calls the editor's move (comment only). | target_binding.js (comment) | low | bytes `ff90a00000008b8d` |
| `0x412af1` | chainDropFromOtherPath | Chain drop of a block from the other path (comment only). | target_binding.js (comment) | low | bytes `ff92c40000008bf0` |
| `0x4131b2` | chainDropSplitCheck | Check for a split / mixer after a drop (comment only). | target_binding.js (comment) | low | bytes `68881dcb008d4dac` |
| `0x41324f` | chainDropSelectSplit | Selects a moved split or mixer (comment only). | target_binding.js (comment) | low | bytes `68742fcb008d8d7c` |
| `0x416de7` | chainDragStart | Start of a chain drag (comment only). | target_binding.js (comment) | low | bytes `ff90b80000008bd8` |
| `0x41b224` | splitMenuClear | The split / mixer menu's clear (comment only). | target_binding.js (comment) | low | bytes `ff90b00000008d4d` |
| `0x504f78` | HelixEditorLibrarian::readValue.body | Bytes inside readValue checked as a guard. | target_binding.js (guard) | medium | bytes `8bf9897df08b751483cbffc745a40900` |
| `0x5178e8` | HelixEditorLibrarian::writeValue.body | Bytes inside writeValue checked as a guard. | target_binding.js (guard) | medium | bytes `8bf9897de88b4d188bc12500000040c7` |
| `0x5181d0` | HelixEditorLibrarian::writeValue.cursorWrite | push "@cursor_dsp": where the setter writes the cursor keys (focus_view.js names it by its loaded address, 0x9181d0). | focus_view.js (comment) | low | bytes `68742fcb008d4dc0` |
| `0x5b477b` | menuCommandHandler.find1Bytes | push eax; call 0x5b4200. | menu_row.js (guard) | medium | bytes `50e87ffaffff` |
| `0x5b477c` | menuCommandHandler.find1 | Its first search call (comment only). | menu_row.js (comment) | low | bytes `e87ffaffff83c408` |
| `0x5b4797` | menuCommandHandler.find2Bytes | push eax; call 0x5b4200 for its other window. | menu_row.js (guard) | medium | bytes `50e863faffff` |
| `0x5b4798` | menuCommandHandler.find2 | Its second search call (comment only). | menu_row.js (comment) | low | bytes `e863faffff83c408` |
| `0x5b558e` | showWindowGetMenu | GetMenu on WM_SHOWWINDOW (comment only). | menu_row.js (comment) | low | bytes `ff157884c90085c0` |
| `0x5b6039` | devicesMenuSet | Where HX Edit sets its Devices menu (comment only). | menu_row.js (comment) | low | bytes `ff151485c9005f5b` |
| `0x60c3f0` | irChangedDispatch | Handler that only dispatches "IR Changed" (named in a comment). | native_export_observer.js (comment) | low | bytes `837918017553c741` |

## Numbers that look like addresses and are not

- `0x100000`: Windows DrawText flag (DT_HIDEPREFIX) in menu_dark.js.
- `0x210001`: Device id: Helix Floor.
- `0x210004`: Device id: Helix LT.
- `0x210005`: Device id (9 blocks per path in the layout pass).
- `0x210006`: Device id (8 blocks per path, 6 below firmware 0x2990000).
- `0x21000b`: Device id (one setlist).
- `0x210100`: Device-type value the DSP meter refuses.
- `0x400000`: Lower bound of a pointer-range test in focus_view.js.
- `0x600000`: Upper bound of that range test.
- `0x800000`: Sign bit of a 24-bit sample in nam_ab_render.py.
- `0x9181d0`: A loaded address (image base included) in a focus_view.js comment: the place meant is 0x5181d0, inside writeValue.
- `0xa2a602`: Mistyped in a setlists.js comment: the routine meant is strncpy_s at 0x22a602 (the call at 0x3865fd).
- `0xb070e0`: A colour (the NAM categories' purple), named in Python comments.

## Object layouts (field offsets)

Compiled on 2026-12-04 by reading every script line by line (two reading passes by helper agents, spot-checked): the names and meanings are the scripts' own words, and the same HX Edit object can appear under two names. "in_hx_edit" says where the value was found in HX Edit 3.82 (a resource XML, or the executable; "-" for the project's own ids, patterns and lists); the test checks those again. Field offsets, slot offsets without a named routine and command numbers are listed, not checked.

### catalog category

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | category name (L6String, e.g. 'NAM Amp') | read | yes | none stated | tone_view.js:2876, tone_view.js:2919, tone_view.js:3249, tone_view.js:3405 |
| `+0x24` | category id (S32; 10 = Amp+Cab) | read | yes | comment 2832 | tone_view.js:2843 |
| `+0x34` | pointer to subcategory (side) pointer array | read | yes | none stated | tone_view.js:2846 |
| `+0x3c` | first index of the side array | read | yes | none stated | tone_view.js:2845, tone_view.js:2846 |
| `+0x40` | end index of the side array | read | yes | none stated | tone_view.js:2845 |

### catalog subcategory (side)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | side name (L6String); its rep pointer (+0x4 of it) is replaced to rename Amp+Cab's legacy All | write | yes | comment 2832-2836 | tone_view.js:2852 |
| `+0xc` | subcategory id (S32; 99 All) | read | yes | comment 2832-2835 | tone_view.js:2847, tone_view.js:2853, tone_view.js:3408 |
| `+0x14` | the model's category object (passed to 0x3c2f70 for its picture) | read | yes | comment | tone_view.js:1224, tone_view.js:2919, tone_view.js:3254, tone_view.js:3404 |
| `+0x20` | pointer to model record (ModelObj) pointer array | read | yes | none stated | tone_view.js:2881, tone_view.js:3419 |
| `+0x28` | first index of the model record array | read | yes | none stated | tone_view.js:2880, tone_view.js:2881 |
| `+0x2c` | end index of the model record array | read | yes | none stated | tone_view.js:2880 |

### chain drop delegate D (per-DSP; comment: controller + 0x34)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x8` | editor | read | yes | comment 1470-1473 | tone_view.js:1471, tone_view.js:1614, tone_view.js:1677, tone_view.js:1731 |
| `+0xc` | path view (passed to itemAt 0x40eff0 to find a cell's chain item) | read | yes | comment 1471 | tone_view.js:1471, tone_view.js:1665 |
| `+0x10` | DSP index | read | yes | comment 1471 | tone_view.js:1604, tone_view.js:1677, tone_view.js:1731, tone_view.js:1825 |
| `+0x14` | path model (passed to cellAt 0x264e70 with row, col) | read | yes | comment 1471 | tone_view.js:1609, tone_view.js:1659, tone_view.js:1732, tone_view.js:1827 |
| `+0x18` | preview clone of the path model (null when no drag preview) | read | yes | comment 1472 | tone_view.js:1633, tone_view.js:1664, tone_view.js:1677, tone_view.js:1713 |
| `+0x1c` | drop zones vector (zone records of 0x20 bytes) | read | yes | comment 1472 | tone_view.js:1472, tone_view.js:1580 |
| `+0x34` | the chosen zone (comment only; code reads the chosen zone's object at +0x44) | read | comment | comment 1472 | tone_view.js:1472 |
| `+0x44` | chosen zone's object | read | yes | none stated | tone_view.js:1583 |
| `+0x48` | chosen zone's mode (0 = REPLACE, our centre zone) | read | yes | comment 1472 | tone_view.js:1583, tone_view.js:1657, tone_view.js:1713, tone_view.js:1851 |
| `+0x4c` | chosen zone's row | read | yes | comment 1472 | tone_view.js:1583, tone_view.js:1604, tone_view.js:1732, tone_view.js:1826 |
| `+0x50` | chosen zone's column | read | yes | comment 1473 | tone_view.js:1583, tone_view.js:1604, tone_view.js:1732, tone_view.js:1826 |

### chain item (path block widget)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x97` | replace-highlight (dim) flag set by 0x40adc0 (comment only) | write | comment | comment 1587 | tone_view.js:1587 |

### Chooser item (0x140 bytes)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | setlist name, NUL-terminated C string within first 0x100 bytes (strncpy_s) | read | yes | live check 2026-11-24 09:44; static: append 0x386590 | setlists.js:90, setlists.js:158 |
| `+0xff` | forced 0 terminator byte | read | comment | static study (byte guard 0x386608) | setlists.js:54 |

### Chooser item array

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | pointer to array of item pointers | read | yes | static study; byte guard 0x386220 | setlists.js:10, setlists.js:156 |
| `+0x8` | item count | read | yes | static study; byte guard 0x386220 | setlists.js:10, setlists.js:156, setlists.js:191 |

### Chooser item container (chooser+0x150)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x7c` | pointer to the item array | read | yes | static study; byte guard 0x386220 | setlists.js:10, setlists.js:154, setlists.js:191 |

### Device object (vtable 0x962930)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x962930 before the load call runs on it | read | yes | reader only ever seen on this object | dsp_meter.js:42, dsp_meter.js:46 |
| `+0x38` | connected device id | read | yes | none stated | dsp_meter.js:53, dsp_meter.js:58 |
| `+0x4f8` | query object pointer (null = cannot ask the device) | read | yes | none stated | dsp_meter.js:55, dsp_meter.js:58 |
| `+0x500` | device id the figures are for (must equal +0x38 and not be 0x210100) | read | yes | seen: 36/36 offline estimate with the Floor off | dsp_meter.js:54, dsp_meter.js:57 |

### drag data entry (from find 0x3777f0(dd, type))

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | drag type four-char code (lbir, XGFI...) | read | yes | none stated | tone_view.js:1602, tone_view.js:1821, tone_view.js:1850 |
| `+0x4` | pointer to the payload (for lbir: U32 IR slot index, 0-based) | read | yes | none stated | tone_view.js:1603, tone_view.js:1729, tone_view.js:1852 |

### drop zone record (0x20 bytes; pushed with 0x40c6b0)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | left | both | yes | none stated | tone_view.js:1573, tone_view.js:1695, tone_view.js:1699 |
| `+0x4` | top | both | yes | none stated | tone_view.js:1573, tone_view.js:1699 |
| `+0x8` | right | both | yes | none stated | tone_view.js:1573, tone_view.js:1695, tone_view.js:1699 |
| `+0xc` | bottom | both | yes | none stated | tone_view.js:1573, tone_view.js:1699 |
| `+0x10` | zone's object | both | yes | none stated | tone_view.js:1574, tone_view.js:1700 |
| `+0x14` | mode (-1 off; 2 left edge, 3 right edge of a cell as the code expects; 0 = our REPLACE) | both | yes | code; comment calls the edges before/after | tone_view.js:1574, tone_view.js:1687, tone_view.js:1700 |
| `+0x18` | row | both | yes | none stated | tone_view.js:1574, tone_view.js:1701 |
| `+0x1c` | column | both | yes | none stated | tone_view.js:1574, tone_view.js:1701 |

### drop zones vector (D+0x1c, or 0x40e730's 4th argument)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x8` | pointer to zone record array | read | yes | none stated | tone_view.js:1569 |
| `+0x10` | begin index (S32) | read | yes | none stated | tone_view.js:1569 |
| `+0x14` | end index (S32) | read | yes | none stated | tone_view.js:1569 |

### DropInfo (drag over/drop info)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | effect byte (1 or 2 = drop allowed; we write 0 so HX Edit's own drop only tidies up) | both | yes | comment 1738 | tone_view.js:1655, tone_view.js:1738, tone_view.js:1819, tone_view.js:1965 |
| `+0x4` | drag type of the allowed entry (U32, passed to find) | read | yes | none stated | tone_view.js:1967 |

### editor (controller+0x34)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x294` | undo position (index into HX Edit's undo history) | read | yes | none stated | tone_view.js:942 |

### Editor / edit buffer (vtable 0x963dfc)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x963dfc; vtable pointer, checked equal to base+0x963dfc by editorReady | read | yes | none stated | nam_view.js:1655, nam_view.js:1683, nam_view.js:1790, target_binding.js:80 |
| `+0x124` | pointer to the engine object (holds the preset tree) | read | yes | none stated | nam_view.js:1696 |
| `+0x134` | edit buffer lock object (vtable 0x92dc4c), try-locked first | read | yes | none stated | nam_view.js:1695 |
| `+0x140` | holder of the loaded preset header (MessagePack at holder+0x3c) | read | yes | Floor, November 14 | nam_view.js:1732, nam_view.js:1791 |
| `+0x290` | number of records in HX Edit's undo ring (33); comment: holds 33, the size of HX Edit's undo ring (32 steps) | read | yes | sweep 2026-11-24 23:35 | focus_view.js:888, focus_view.js:1143, focus_view.js:1146, workbench_layout.js:214 |
| `+0x294` | HX Edit's undo position: index of the last step in its undo ring (a preset load leaves it) | read | yes | live: sweep fixes check 2026-11-25 00:47:20 | focus_view.js:742, focus_view.js:888, focus_view.js:1142, focus_view.js:1145 |

### Engine (editor+0x124)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x18` | engine lock object (vtable 0x92dc4c), try-locked after the edit buffer | read | yes | none stated | nam_view.js:1697 |
| `+0x30` | preset tree root | read | yes | none stated | nam_view.js:1698 |

### FavoriteObj (vtable 0x919304)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x919304 | read | yes | none stated | nam_view.js:2003 |
| `+0x4` | favorite id (u32) | read | yes | none stated | nam_view.js:1963, nam_view.js:2005 |
| `+0x8` | favorite name L6String | read | yes | none stated | nam_view.js:1963, nam_view.js:2005 |
| `+0x8` | favorite's name (L6String, read with l6text) | read | yes | none stated | tone_view.js:1188 |
| `+0x10` | pointer to the ModelObj | read | yes | none stated | nam_view.js:1963, nam_view.js:2004 |
| `+0x10` | the favorite's model record (ModelObj); repointed to the NAM model of the capture's category | both | yes | comment 1152-1160 | tone_view.js:1153, tone_view.js:1185, tone_view.js:1204, tone_view.js:1218 |

### HX Edit window object (windowOf 0x3b8bf0)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x78` | the window's focused widget (read by 0x38ad60) | read | comment | comment 2083; guard bytes 8b4178c3 | tone_view.js:2083 |
| `+0x84` | current drop target (cleared after our drag) | write | yes | comment 1989 | tone_view.js:1989 |

### HXModelSelectViewController (vtable 0x8d948c)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer, checked against base+0x8d948c | read | yes | none stated | nam_view.js:1668 |
| `+0xc` | owner object (holds the model catalog and favorites list) | read | yes | Floor, Nov 14 | nam_view.js:1995, nam_view.js:2111 |
| `+0x34` | pointer to the editor / edit buffer | read | yes | none stated | nam_view.js:1654 |

### HXSFVItem (chain block widget / path item)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable (remembered and compared to know the item is still the same object; class vtable 0x924324) | read | yes | none stated | tone_view.js:2007, tone_view.js:2933, tone_view.js:3161 |
| `+0x54` | widget geometry record; [+0x54]+0x14 is the path view holding the item | read | yes | none stated | tone_view.js:2008, tone_view.js:3379 |
| `+0x80` | the block's picture (icon) widget | read | yes | none stated | tone_view.js:3124, tone_view.js:3333 |
| `+0x88` | the block's own signal-flow object (SFObj) | read | yes | comment 2981 | tone_view.js:2928, tone_view.js:2981, tone_view.js:3088 |
| `+0x8c` | the incoming (previewed) object while a drag hovers the block; null otherwise | read | yes | comment 2981 | tone_view.js:2927, tone_view.js:2981, tone_view.js:3087 |
| `+0x90` | label colour (U32 R,G,B,A), set from the category by each refresh | both | yes | comment 2994 | tone_view.js:2994, tone_view.js:3110, tone_view.js:3117, tone_view.js:3121 |
| `+0x94` | selected flag (U8): block frame drawn white with a coloured tile when selected | read | yes | comment 3323 | tone_view.js:3323, tone_view.js:3345 |

### HXSliderParamView (Model parameter row / slider)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x7c` | label widget pointer | read | yes | none stated | nam_view.js:526, nam_view.js:1588 |
| `+0x98` | format object pointer | read | yes | none stated | nam_view.js:526, nam_view.js:1589 |
| `+0x13c` | value child: slider (sldr) | read | yes | none stated | nam_view.js:1313, nam_view.js:1414 |
| `+0x140` | value child: number edit box | read | yes | none stated | nam_view.js:1313, nam_view.js:1414 |
| `+0x144` | value child: value menu / popup | read | yes | none stated | nam_view.js:536, nam_view.js:1266, nam_view.js:1313, nam_view.js:1597 |

### IR import batch (2nd argument of HX Edit's IR import routine)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x8` | pointer to the array of file entries (8 bytes each) | read | yes | none stated | nam_import.js:97 |
| `+0x10` | first index | read | yes | none stated | nam_import.js:98 |
| `+0x14` | end index | read | yes | none stated | nam_import.js:99 |

### IR import batch entry (8 bytes)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | pointer to the file's path object | read | yes | none stated | nam_import.js:113 |

### IR import file path object

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x10` | pointer to the UTF-8 file path | read | yes | none stated | nam_import.js:117 |

### IR library controller (irController)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x3c` | the IR list widget | read | yes | none stated | nam_view.js:1074, nam_import.js:101 |
| `+0x48` | passed to HX Edit's IR paste routine | read | yes | none stated | nam_view.js:1126 |
| `+0x50` | IR clipboard: pointer to array of copied slot indexes | read | yes | none stated | nam_view.js:1087 |
| `+0x58` | IR clipboard first index | read | yes | none stated | nam_view.js:1085 |
| `+0x5c` | IR clipboard end index | read | yes | none stated | nam_view.js:1086 |
| `+0x270` | IR manager / librarian object (clear, export submission) | read | yes | none stated | nam_view.js:580, nam_view.js:631, nam_view.js:2798, nam_view.js:2825 |

### IR manager / librarian (irController+0x270)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x40` | busy byte (nonzero = native storage busy); cancelled flag byte (nonzero = export cancelled) | read | yes | none stated | nam_view.js:581, nam_view.js:634, native_export_observer.js:385, native_export_observer.js:164 |
| `+0x44` | connected device id (0x210001 expected) | read | yes | none stated | nam_view.js:635, native_export_observer.js:385, native_export_observer.js:108 |

### L6String (native string object)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | pointer to the string representation (null = empty); pointer to the string representation (null = empty string); pointer to representation | read | yes | none stated | nam_view.js:55, nam_view.js:1986, target_binding.js:53, focus_view.js:422 |

### L6String / HX Edit String {vtable, rep}

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | pointer to the string rep (null = empty) | read | yes | comments 1556, 2329 | tone_view.js:1557, tone_view.js:2330, tone_view.js:2829 |

### L6String rep

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | reference count (we write 0x40000000 so it never reaches zero) | write | yes | comment 2849 | tone_view.js:2849 |
| `+0x4` | length (U32) | read | yes | comments 1556, 2329 | tone_view.js:1559, tone_view.js:2332 |
| `+0x8` | not stated (we write 0 when building a rep) | write | yes | none stated | tone_view.js:2850 |
| `+0xc` | not stated (we write 11 for the 10-character 'All+Legacy') | write | yes | none stated | tone_view.js:2850 |
| `+0x10` | pointer to the characters | read | yes | comments 1556, 2329 | tone_view.js:1559, tone_view.js:2332, tone_view.js:2375, tone_view.js:2829 |

### L6String representation

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | string length in bytes; string length in bytes (code bounds it at 256); length (<= 32767) | read | yes | none stated | nam_view.js:57, nam_view.js:1988, target_binding.js:55, focus_view.js:422 |
| `+0x10` | pointer to UTF-8 character data; pointer to the UTF-8 character data; character data pointer | read | yes | none stated | nam_view.js:59, nam_view.js:1989, target_binding.js:57, focus_view.js:422 |

### Librarian tab controller (this of tab-select routine 0x2156a0 / 0x214ee0)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x10` | library root widget; library root widget (also in library refresh 0x215130 and teardown 0x214ee0) | read | yes | owner-tested NAM library hooks | nam_view.js:1543, nav_banner.js:225, nav_banner.js:239 |
| `+0x50` | library tab radio widget (in 0x363f00 constructor call) | read | yes | none stated | nam_view.js:1527 |
| `+0x58` | Presets list controller (library container keeps it) | read | yes | static study; byte guard 0x214c14 mov [edi+0x58],eax | setlists.js:9, setlists.js:138 |
| `+0x5c` | IR library controller; IR list controller (comment) | read | yes | static study | nam_view.js:1447, nam_view.js:1544, setlists.js:9 |

### Library radio group (lbtb, vtable 0x915358)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x915358 | read | yes | none stated | nam_view.js:691 |

### list row (LISTBOXITEM)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | the row's label text (UTF-8, read straight from the row pointer) | read | yes | none stated | tone_view.js:104, tone_view.js:253, tone_view.js:949, tone_view.js:1024 |
| `+0x100` | row's index argument passed to append (S32; the 'row index' in appendRow / gridAppend) | read | yes | comment at 235: (index, label, picture, 0, row index, model, flags, 1) | tone_view.js:259, tone_view.js:1037 |
| `+0x104` | the row's picture (image object); block picker bakes it in, drawn by 0x37fc20 | both | yes | comment 1247 | tone_view.js:259, tone_view.js:1036, tone_view.js:1255, tone_view.js:1257 |
| `+0x10c` | the row's model / object pointer (ModelObj; FavoriteObj in the favorites lists) | read | yes | none stated | tone_view.js:260, tone_view.js:1037, tone_view.js:1252 |
| `+0x110` | selected flag (U8): picks text colour +0x98 vs +0x90 | read | yes | comment 2541 | tone_view.js:2542 |
| `+0x114` | item flags; bit 1 (value 2) draws a one-pixel line along the row's bottom edge in its text colour | both | yes | comment 3533 | tone_view.js:3533, tone_view.js:3537 |

### List row (LISTBOXITEM, IR list row)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | row text: the slot / preset name (C string, inline) | read | yes | none stated | nam_view.js:535, nam_view.js:645, nam_view.js:1166, nam_view.js:2661 |
| `+0x100` | row's slot index (slot-1), s32 | read | yes | none stated | nam_view.js:917, nam_view.js:1070, nam_view.js:1208, nam_view.js:1481 |
| `+0x10c` | nonzero when the slot is occupied | read | yes | none stated | nam_view.js:534, nam_view.js:598, nam_view.js:643, nam_view.js:2693 |
| `+0x114` | row flags; bit 0x10 = excluded from the slot check | read | yes | none stated | nam_view.js:644 |

### list row container (list+0x7c)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | pointer to the array of row pointers | read | yes | none stated | tone_view.js:241 |
| `+0x8` | row count (S32) | read | yes | none stated | tone_view.js:241 |

### List widget (IR list class, vtable 0x91ebb4)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x98` | selected_text_color; first byte 0xe6 tells byte order of stored colours | read | yes | librarian.xml gives 0xFFFFA6E6 | nam_view.js:1213 |
| `+0x1bc` | selection mode; written 1 = single selection | write | yes | none stated | nam_view.js:1574 |
| `+0x1d4` | drawing mode (= 1 for the IR list) | read | comment | none stated | nam_view.js:1195 |

### list widget (model column, grid view, category list, favorites lists)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x7c` | pointer to the row container ([[list+0x7c]+4] items, count at +8) | read | yes | comment: model column and grid view store them alike | tone_view.js:238, tone_view.js:239 |
| `+0x90` | text colour (R,G,B,A) for unselected rows, read by painter 0x37fc20 | both | yes | comment 2523, 2541 (0x37fe09) | tone_view.js:2523, tone_view.js:2542 |
| `+0x98` | text colour (R,G,B,A) for the selected row | both | yes | comment 2541 | tone_view.js:2541, tone_view.js:2542 |
| `+0x180` | current row index (arrow and lighter background) | both | yes | comment 2615 (Floor, November 13) | tone_view.js:2615, tone_view.js:2621 |
| `+0x184` | current row index (second copy, kept with +0x180) | both | yes | comment 2615 | tone_view.js:2616, tone_view.js:2621 |
| `+0x1d8` | not stated (logged as 'mode' at a press) | read | yes | none stated | tone_view.js:2424, tone_view.js:3515 |

### Lock object (vtable 0x92dc4c)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x92dc4c | read | yes | none stated | nam_view.js:1688 |
| `+0x4` | pointer to the Win32 mutex handle (read through one more pointer) | read | yes | none stated | nam_view.js:1689 |

### menu command event (0x35e800 second argument)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | command number (U32; 0x1b blocked while a preview plays, saving a preset) | read | yes | message text says 'before saving the preset' | tone_view.js:4442 |

### Model catalog

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x30` | comment: FavoriteObj list here | read | comment | none stated | nam_view.js:1963 |
| `+0x38` | pointer to array of FavoriteObj pointers | read | yes | none stated | nam_view.js:1998 |
| `+0x40` | first index | read | yes | none stated | nam_view.js:1998 |
| `+0x44` | end index (at most 512 entries read) | read | yes | none stated | nam_view.js:1998 |

### model catalog (loaded by 0x3c0fb0)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0xc` | pointer to category pointer array | read | yes | none stated | tone_view.js:2842 |
| `+0x14` | first index of the category array | read | yes | none stated | tone_view.js:2841, tone_view.js:2842 |
| `+0x18` | end index of the category array | read | yes | none stated | tone_view.js:2841 |
| `+0x38` | pointer to the favorites (FavoriteObj) pointer array, rebuilt by 0x3c90c0 | read | yes | comment 3206 | tone_view.js:3224 |
| `+0x40` | first index of the favorites array | read | yes | none stated | tone_view.js:3224 |
| `+0x44` | end index of the favorites array | read | yes | none stated | tone_view.js:3224 |

### Model selector controller (vtable 0x8d948c)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer, checked equal to base+0x8d948c ('unknown model selector' otherwise) | read | yes | none stated | target_binding.js:120 |
| `+0x34` | pointer to the editor / edit buffer (vtable 0x963dfc) | read | yes | none stated | target_binding.js:123 |
| `+0x80` | DSP (path) number of the selected block, 0 or 1 | read | yes | none stated | target_binding.js:125 |
| `+0x84` | block name as an L6String ('block<n>') | read | yes | none stated | target_binding.js:125 |

### Model selector owner (HXModelSelectViewController+0xc)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x104` | favorites list object; HX Edit's delete-favorites routine runs on it with a list of favorite ids | read | yes | static: HX Edit's single-favorite Clear uses lea eax,[ecx+0x104] (byte guard) | nam_view.js:1967, nam_view.js:2118 |
| `+0x17c` | model catalog pointer | read | yes | Floor, Nov 14 | nam_view.js:1993, nam_view.js:1996 |

### Model slider (parameter slider, vtable 0x8e942c)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer, checked equal to base+0x8e942c ('unknown Model slider' otherwise) | read | yes | none stated | target_binding.js:121 |
| `+0xf8` | parameter name as an L6String (must be 'Index') | read | yes | none stated | target_binding.js:126 |
| `+0x104` | byte: nonzero = global parameter (cannot be bound as a block) | read | yes | none stated | target_binding.js:122 |

### model-select view controller (the selected block's parameter view; 'controller')

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x34` | editor object pointer (HX Edit's editor / edit buffer owner); its vtable is checked to know the controller is live | read | yes | none stated | tone_view.js:498, tone_view.js:511, tone_view.js:912, tone_view.js:1432 |
| `+0x50` | the Guitar / Bass subcategory menu above the model column (class vtable 0x9176e8) | read | yes | comment; code-byte guard at 0x2172e3 compares sender with +0x50 | tone_view.js:66, tone_view.js:75, tone_view.js:186 |
| `+0x58` | the model column list widget (model rows of the selected category) | read | yes | none stated | tone_view.js:126, tone_view.js:151, tone_view.js:960, tone_view.js:1402 |
| `+0x60` | the block picker's grid view list (tiles built from the model column's rows) | read | yes | none stated | tone_view.js:251 |
| `+0x80` | DSP index of the selected block (0 or 1) | read | yes | none stated | tone_view.js:366, tone_view.js:507, tone_view.js:737, tone_view.js:1058 |
| `+0x84` | block key value (string Variant, e.g. 'block3'), read through stringValue | read | yes | none stated | tone_view.js:917 |
| `+0x98` | not stated (third part of the position key with editor, DSP and +0x9c) | read | yes | none stated | tone_view.js:913 |
| `+0x9c` | not stated (fourth part of the position key) | read | yes | none stated | tone_view.js:913 |
| `+0xa4` | the model record HX Edit itself selects the row by (0x3804f0) | read | yes | comment 2153 | tone_view.js:2153, tone_view.js:2267 |
| `+0x40-0xa0 (scan)` | scanned 4 bytes at a time for the category list pointer, to know this selector owns it | read | yes | none stated | tone_view.js:2584 |

### ModelObj

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x24` | model id L6String (e.g. HD2_AmpNAMLite) | read | yes | none stated | nam_view.js:1963, nam_view.js:2005 |

### ModelObj (model record)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x18` | the model's own picture file name (L6String) | read | yes | comment 2977 'ModelObj +0x18' | tone_view.js:2977 |
| `+0x1c` | picture file name string rep (rep+0x10 characters), from res/icons_models | read | yes | comment 2374 | tone_view.js:2374 |
| `+0x24` | model id (L6String, e.g. HD2_AmpNAMLite) | read | yes | none stated | tone_view.js:1186, tone_view.js:1204 |
| `+0x28` | rep of the symbol String at +0x24 (String {vtable, rep}) | read | yes | comment 2329 | tone_view.js:2329, tone_view.js:2330 |
| `+0x30` | the model's subcategory (side) record; [[model+0x30]+0x14] is the category (as 0x3c2710 reads it) | read | yes | comment names 0x3c2710 | tone_view.js:1154, tone_view.js:1224 |
| `+0x70` | stereo flag (U8; probe only) | read | yes | probe field name | tone_view.js:3408 |

### Native string vector (vtable 0x8b42ac)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer 0x8b42ac (vector of path strings for IR export) | write | yes | none stated | nam_view.js:673, nam_view.js:680 |
| `+0x8` | data pointer (one native string); data pointer (submission paths: 8-byte string objects) | both | yes | none stated | nam_view.js:674, native_export_observer.js:377, native_export_observer.js:387 |
| `+0x10` | first index | read | yes | none stated | native_export_observer.js:375 |
| `+0x14` | end index | read | yes | none stated | native_export_observer.js:375 |

### Native u32 vector (vtable 0x8bb0dc)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer 0x8bb0dc (u32 list) | both | yes | comment: {vt, grow, data, capacity, first, end} | nam_view.js:673, nam_view.js:2116, nam_view.js:2129, nam_view.js:2804 |
| `+0x4` | grow (written 1 or 8) | write | yes | comment layout | nam_view.js:673, nam_view.js:2116, nam_view.js:2805 |
| `+0x8` | data pointer; data pointer (submission indices: stride 4) | both | yes | comment layout | nam_view.js:674, nam_view.js:2116, nam_view.js:2131, native_export_observer.js:377 |
| `+0xc` | capacity | write | yes | comment layout | nam_view.js:674, nam_view.js:2117 |
| `+0x10` | first index | both | yes | comment layout | nam_view.js:675, nam_view.js:2117, nam_view.js:2130, native_export_observer.js:375 |
| `+0x14` | end index | both | yes | comment layout | nam_view.js:675, nam_view.js:2117, nam_view.js:2130, native_export_observer.js:375 |

### Notification arguments (0x218a00 handler)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | args[0]+4: pointer to notification data | read | yes | none stated | nam_view.js:1659, focus_view.js:1316 |

### Notification data

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x10` | pointer to the notification name C string (e.g. EditBuffer_PresetSavedToDevice); pointer to the notification name string | read | yes | none stated | nam_view.js:1660, focus_view.js:1317 |

### notification string value (0x218a00 first argument)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | string data record read by stringValue (event name such as EditBuffer_PresetSavedToDevice) | read | yes | none stated | tone_view.js:3657 |

### Parameter format object (slider+0x98)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x10` | pointer to display type C string ('ir_select') | read | yes | none stated | nam_view.js:528, nam_view.js:1592 |

### Parameter label widget (slider+0x7c)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x7c` | pointer to label text C string ('Model') | read | yes | none stated | nam_view.js:528, nam_view.js:1591 |

### path cell object (from cellAt 0x264e70)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | first dword; must be 0 for a block (non-zero treated as empty) | read | yes | none stated | tone_view.js:1610, tone_view.js:1689, tone_view.js:1734 |
| `+0x8` | block id String {vtable, rep} (e.g. 'block3'); code reads rep at +0xc | read | yes | comment 1556 | tone_view.js:1556, tone_view.js:1557 |

### path view (chain item's parent, [item+0x54]+0x14)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0xb0` | hover bypass button widget | read | yes | comment 3376 | tone_view.js:3381 |
| `+0xb4` | hover delete button widget | read | yes | comment 3376 | tone_view.js:3381 |

### Preset group node (tree node of dsp/global nodes)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x8` | group name Variant (e.g. block0, snapshot0) | read | yes | PR #4 layout | nam_view.js:90 |
| `+0x18` | property array of the group | read | yes | PR #4 layout | nam_view.js:90 |
| `+0x44` | left child node | read | yes | PR #4 layout | nam_view.js:90 |
| `+0x48` | right child node | read | yes | PR #4 layout | nam_view.js:90 |

### Preset header holder (editor+0x140)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x3c` | pointer to the preset header bytes as MessagePack {0x66,0x67,0x68:{0x6b setlist,0x6c preset,0x6d name}} | read | yes | Floor, November 14: 3 / 30 / 'New Preset' | nam_view.js:1732, nam_view.js:1792 |

### Preset property array

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0xc` | pointer to array of pair pointers | read | yes | PR #4 layout | nam_view.js:81 |
| `+0x14` | first index | read | yes | PR #4 layout | nam_view.js:80 |
| `+0x18` | end index | read | yes | PR #4 layout | nam_view.js:80 |

### Preset property pair

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | key Variant | read | yes | PR #4 layout | nam_view.js:84 |
| `+0x10` | value Variant | read | yes | PR #4 layout | nam_view.js:84 |

### Preset tree root (SF variant tree, engine+0x30)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | must equal 6, else 'unsupported-preset' | read | yes | none stated | nam_view.js:1699 |
| `+0x18` | global properties array (@-keys of the preset) | read | yes | PR #4 layout | nam_view.js:93 |
| `+0x48` | root node of the global group nodes tree (snapshotN, footswitch, ...) (offset 68+4) | read | yes | PR #4 layout | nam_view.js:90, nam_view.js:93 |
| `+0x50` | root node of dsp0 block nodes tree (offset 76+4) | read | yes | PR #4 layout | nam_view.js:90, nam_view.js:93 |
| `+0x58` | root node of dsp1 block nodes tree (offset 84+4) | read | yes | PR #4 layout | nam_view.js:90, nam_view.js:93 |

### Presets list controller (vtable 0x8e0b24)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x8e0b24 | read | yes | static study 2026-11-24 (PRESETS-FINDINGS.md) | setlists.js:65, setlists.js:122 |
| `+0x40` | setlist chooser widget ('setl') | read | yes | static study 2026-11-24 | setlists.js:7, setlists.js:144 |
| `+0x54` | index of the setlist the list shows; written to show another setlist | both | yes | static study 2026-11-24; byte guard 0x244bfd | setlists.js:7, setlists.js:170, setlists.js:207 |
| `+0x29c` | its Librarian model object | read | yes | static study 2026-11-24; byte guard 0x240341 | setlists.js:7, setlists.js:144 |
| `+0x2b0` | kind of device (device id, e.g. 0x210005) | read | yes | static study 2026-11-24 | setlists.js:7, setlists.js:193, setlists.js:206 |

### Radio tab button (HXCustomTab, vtable 0x8c35a0)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer checked against base+0x8c35a0 | read | yes | none stated | nam_view.js:694 |
| `+0x218` | visual tab index (layout order) | read | yes | none stated | nam_view.js:695 |

### Setlist chooser widget

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x150` | item container sub-object (chooser +0x150) | read | yes | static study; byte guard 0x3ac030 add ecx,0x150 | setlists.js:10, setlists.js:154, setlists.js:191 |

### SFObj (signal-flow path object)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | kind (S32): 0 = a block (anything else is skipped) | read | yes | comment 'blocks only' | tone_view.js:2929, tone_view.js:3089, tone_view.js:3440 |
| `+0x8` | block name / id (L6String, e.g. 'block3') | read | yes | none stated | tone_view.js:2934, tone_view.js:2973, tone_view.js:3131 |
| `+0x1c` | bypassed flag (U8) | read | yes | comment 2995 | tone_view.js:2995, tone_view.js:3107 |
| `+0x1e` | only brackets the label (0x40b225) (comment only) | read | comment | comment 2996 | tone_view.js:2996 |
| `+0x24` | the catalog model record (ModelObj) the block draws from; swapped to the capture's category's record | both | yes | comment 2813-2821 (probes November 13) | tone_view.js:2930, tone_view.js:2937, tone_view.js:2968, tone_view.js:3441 |

### signal-flow data (this of 0x269540, resolves a path object)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0xc` | DSP index (S32) | read | yes | none stated | tone_view.js:3310, tone_view.js:3437 |

### Status strip panel (stbw)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x18` | strip colour as 0xAABBGGRR word (found by scanning 0..0x400; offset 24 preferred) | both | yes | live run of 1309bfc 2026-11-25 22:28:25 | nam_view.js:800, nam_view.js:805, nam_view.js:854, nam_view.js:2282 |

### string Variant (value read by stringValue)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | pointer to the string data record (null = empty) | read | yes | none stated | tone_view.js:907 |

### string Variant data record (value+4)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x10` | pointer to the UTF-8 characters | read | yes | none stated | tone_view.js:908 |

### subcategory menu value holder (menu+0x54)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x1c` | current subcategory id (Guitar 1, Bass 2, All 99) | read | yes | comment: HX Edit reads it on cva! | tone_view.js:80 |

### subcategory menu widget (vtable 0x9176e8)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x54` | pointer to the menu's value holder (value read at +0x1c) | read | yes | none stated | tone_view.js:80 |

### Variant (16 bytes, editor property get/set)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | type (U32): 0 s8, 1 u8, 4 s32, 8 float, 9 empty, 0xa L6String*, 0xb bool | both | yes | comment 3714 (research/editor-control-20261115) | tone_view.js:3714, tone_view.js:3838, tone_view.js:3861 |
| `+0x8` | value (s32, float, byte, or L6String pointer by type) | both | yes | comment 3714 | tone_view.js:3714, tone_view.js:3838, tone_view.js:3861 |

### Variant (16-byte native value)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | type tag: 4 int, 5 uint, 8 float, 9 opaque pointer (0 = null), 10 string, 11 bool (==1), 12 array, 13 map/dictionary; type tag (4,5,8,10,11 read by the chain probe) | both | yes | Layout from Helix Floor library contribution (PR #4), pinned to HX Edit 3.82 x86; type 1 seen 2026-11-23; type 6/7 seen 2026-11-22; comment: as target_binding decode; pinned layout | nam_view.js:48, nam_view.js:2012, target_binding.js:62, target_binding.js:166 |
| `+0x8` | value; for tag 10 pointer to L6String, for 12/13 pointer to array/map representation; value: int/uint/float/byte/64-bit/double, or pointer to L6String for type 10; cell (row<<16)\|col for type 5 | both | yes | PR #4 layout; pinned layout | nam_view.js:48, nam_view.js:55, nam_view.js:62, nam_view.js:2013 |

### Variant array representation (tag 12)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x8` | pointer to the element data (16-byte Variants) | read | yes | PR #4 layout | nam_view.js:64, native_export_observer.js:342 |
| `+0x10` | first index | read | yes | PR #4 layout | nam_view.js:63, native_export_observer.js:340 |
| `+0x14` | end index | read | yes | PR #4 layout | nam_view.js:63, native_export_observer.js:340 |

### Variant map node

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x8` | key Variant; key Variant (string) | read | yes | PR #4 layout; comment: pinned map layout | nam_view.js:71, nam_view.js:2019, native_export_observer.js:314, native_export_observer.js:325 |
| `+0x18` | value Variant | read | yes | PR #4 layout; comment: pinned map layout | nam_view.js:71, nam_view.js:2021, native_export_observer.js:314, native_export_observer.js:327 |
| `+0x28` | left child node | read | yes | PR #4 layout; comment: pinned map layout | nam_view.js:70, nam_view.js:2024, native_export_observer.js:314, native_export_observer.js:329 |
| `+0x2c` | right child node | read | yes | PR #4 layout; comment: pinned map layout | nam_view.js:70, nam_view.js:2024, native_export_observer.js:314, native_export_observer.js:329 |

### Variant map representation (tag 13, dictionary)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | root node of the map's binary tree | read | yes | PR #4 layout; comment: as native_export_observer reads IR notifications; comment: pinned map layout | nam_view.js:70, nam_view.js:2015, native_export_observer.js:314, native_export_observer.js:318 |

### Widget base

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | vtable pointer (compared for list class: Presets list vs IR list) | read | yes | none stated | nam_view.js:2654 |
| `+0x54` | pointer to the widget's data/geometry record | read | yes | none stated | nam_view.js:729, nam_view.js:739, nam_view.js:835, nam_view.js:2239 |
| `+0x54` | pointer to the widget's geometry/node record (rect at +4..+0x10, parent at +0x14) | read | yes | none stated | tone_view.js:852, tone_view.js:889 |

### widget bounds rect (returned by 0x3b8a60 / passed to setBounds)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | left | both | yes | none stated | tone_view.js:3025, tone_view.js:3029, tone_view.js:3361 |
| `+0x4` | top | both | yes | none stated | tone_view.js:3025, tone_view.js:3361, tone_view.js:3385 |
| `+0x8` | right | both | yes | none stated | tone_view.js:3025, tone_view.js:3384 |
| `+0xc` | bottom | both | yes | none stated | tone_view.js:3025, tone_view.js:3361 |

### Widget data record (widget+0x54)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x0` | widget id (four-character code); written to make an 'ilst' list carry 'nlst'; widget id (sfvc / edvw / main); widget id (compared with edvw) | both | yes | none stated | nam_view.js:1462, nam_view.js:2241, focus_view.js:924, nav_banner.js:101 |
| `+0x4` | left | read | yes | none stated | nam_view.js:740, nam_view.js:836, focus_view.js:916, nav_banner.js:93 |
| `+0x8` | top | read | yes | none stated | nam_view.js:741, nam_view.js:836, focus_view.js:916, nav_banner.js:93 |
| `+0xc` | right | read | yes | none stated | nam_view.js:742, nam_view.js:836, focus_view.js:916, nav_banner.js:96 |
| `+0x10` | bottom | read | yes | none stated | nam_view.js:742, nam_view.js:836, focus_view.js:916, nav_banner.js:96 |
| `+0x14` | parent widget pointer | read | yes | none stated | nam_view.js:2242, focus_view.js:928 |
| `+0x24` | radio group maximum (3 for the library tabs); temporarily written 2 | both | yes | none stated | nam_view.js:1530, nam_view.js:1533 |
| `+0x55` | enabled flag byte; temporarily written 0 to refuse a double-click | both | yes | none stated | nam_view.js:1338, nam_view.js:1401, nam_view.js:1403 |
| `+0xb4` | proxy widget that holds the geometry (null = none); proxy widget holding the geometry | read | yes | none stated (also visible in byte guards of widget routines 0x3bcff0/0x3ba100) | nam_view.js:731, nav_banner.js:85 |

### widget geometry record (widget+0x54)

| Offset | Meaning | Access | In code | Known from | Used in |
|---|---|---|---|---|---|
| `+0x4` | rectangle left | read | yes | none stated | tone_view.js:891 |
| `+0x8` | rectangle top | read | yes | none stated | tone_view.js:892 |
| `+0xc` | rectangle right | read | yes | none stated | tone_view.js:891 |
| `+0x10` | rectangle bottom | read | yes | none stated | tone_view.js:892 |
| `+0x14` | parent widget (walked up to find PRVW) | read | yes | none stated | tone_view.js:852 |

## Methods reached through an object's class table

| class_or_vtable | slot_offset | expected_function | meaning | used_in |
|---|---|---|---|---|
| block picker list, vtable 0x91fcd0 (PICKER_LIST) | vtable pointer (+0x0 of object) |  | list's vtable compared to know it is the block picker's model column | tone_view.js:1249, tone_view.js:1267 |
| editor (controller+0x34) | 0xdc | 0x51aaf0 | undo one step (called in restore / rollBack); its address 0x51aaf0 also checked to know the editor is live | tone_view.js:499, tone_view.js:4416, tone_view.js:5080 |
| Editor / edit buffer (vtable 0x963dfc) | 0x8c..0x138 (31 slots: 0x8c,0x90,0x94,0x98,0x9c,0xcc,0xd0,0xdc,0xe0,0xe4,0xe8..0x138) |  | research chain probe: each entry read from the vtable and hooked to trace calls a controller assignment may go through | focus_view.js:471, focus_view.js:472, focus_view.js:475 |
| Editor / edit buffer (vtable 0x963dfc) | 0x20 | 0x291b20 | HX Edit's history clear: empties the undo records and keeps the index | workbench_layout.js:216 |
| Editor / edit buffer (vtable 0x963dfc) | 0x5c | 0x511c80 | has the loaded preset unsaved changes (a byte) | target_binding.js |
| Editor / edit buffer (vtable 0x963dfc) | 0x60 | 0x517880 | set the changed state (1 changed, 0 not) | target_binding.js |
| Editor / edit buffer (vtable 0x963dfc) | 0x7c | 0x5178c0 | typed parameter write (editor, dsp, &group/block, &key, &Variant, flags) | target_binding.js:82, target_binding.js:35 |
| Editor / edit buffer (vtable 0x963dfc) | 0x80 |  | comment: same write as +0x7c with flags 0 (used by HX Edit's snapshot rename and chain drop) | target_binding.js:386, target_binding.js:627 |
| Editor / edit buffer (vtable 0x963dfc) | 0x84 |  | comment: a reader that runs all the time (not probed) | focus_view.js:469 |
| Editor / edit buffer (vtable 0x963dfc) | 0x88 | 0x504f50 | typed parameter read (editor, dsp, &block, &key, &Variant out); comment: a reader that runs all the time (not probed) | target_binding.js:83, target_binding.js:34, focus_view.js:469 |
| Editor / edit buffer (vtable 0x963dfc) | 0xa0 | 0x5123c0 | move block (dsp, &Variant(name), &Variant{5,(lane<<16)\|place}, flags); split/join gap move | target_binding.js:576, target_binding.js:656 |
| Editor / edit buffer (vtable 0x963dfc) | 0xa8 | 0x4ff300 | add block (dsp, &Variant(symbol), &Variant{5,(row<<16)\|col}, flags) | target_binding.js:481, target_binding.js:534, target_binding.js:611 |
| Editor / edit buffer (vtable 0x963dfc) | 0xb0 | 0x514bc0 | remove block (dsp, &Variant(block name), flags); also removes 'split'/'join' | target_binding.js:562, target_binding.js:595, target_binding.js:691 |
| Editor / edit buffer (vtable 0x963dfc) | 0xb8 | 0x5034b0 | copy block to a store (store, dsp, &name); store 2 = the drag's own store | target_binding.js:688 |
| Editor / edit buffer (vtable 0x963dfc) | 0xc4 | 0x513620 | paste (store, dsp, &cell, flags); flag 0x100 takes the block from its own path | target_binding.js:690 |
| Editor / edit buffer (vtable 0x963dfc) | 0xc8 | 0x500320 | can paste (store, dsp, &cell, flags); <0 refused | target_binding.js:689 |
| Editor / edit buffer (vtable 0x963dfc) | 0xd4 | 0x4ffa80 | open an undo step (flags) | target_binding.js:368, target_binding.js:482, target_binding.js:692 |
| Editor / edit buffer (vtable 0x963dfc) | 0xd8 | 0x5044b0 | close an undo step with the outcome | target_binding.js:369, target_binding.js:483, target_binding.js:693 |
| Editor / edit buffer (vtable 0x963dfc) | 0xdc | 0x51aaf0 | Undo (Edit menu command 0xd0); 'app.err.undo' on failure | target_binding.js:84, target_binding.js:456 |
| Editor / edit buffer (vtable 0x963dfc) | 0xe0 | 0x514bb0 | Redo (Edit menu command 0xd1); 'app.err.redo' on failure | target_binding.js:448 |
| Editor / edit buffer (vtable 0x963dfc) | 0xe4 | 0x504630 | can undo/redo: arg 1 = redo, 0 = undo; nonzero when a step exists | target_binding.js:463, target_binding.js:470 |
| editor, vtable 0x963dfc | vtable pointer (+0x0 of object) |  | editor vtable must equal 0x963dfc before level get/set | tone_view.js:3823 |
| editor, vtable 0x963dfc (selector +0x34) | 0x7c | 0x5178c0 | property set(dsp, group, key, value, flags); each set one undo step | tone_view.js:3713, tone_view.js:3823, tone_view.js:3849 |
| editor, vtable 0x963dfc (selector +0x34) | 0x88 | 0x504f50 | property get(dsp, group, key, out) | tone_view.js:3713, tone_view.js:3824, tone_view.js:3858 |
| editor, vtable 0x963dfc (selector +0x34) | 0x118 | 0x5159b0 | store the edit buffer at a preset address (l6device URI); File > Save Preset | tone_view.js:3720, tone_view.js:4171, tone_view.js:4187 |
| FavoriteObj, vtable 0x919304 | vtable pointer (+0x0 of object) |  | object's vtable compared with 0x919304 to know it is a favorite | tone_view.js:1184, tone_view.js:1271 |
| graphics context | 0x70 |  | rounded-rect outline (rect, colour, thickness, 3, 0xf) | tone_view.js:3325, tone_view.js:3338 |
| graphics context | 0x74 |  | filled rounded rect (rect, colour, 3, 0xf) (comment only) | tone_view.js:3325 |
| grid view (double-click handler 0x37ab70) | 0x148 | 0x37ab70 | grid view's double-click handler; sends drg! with the tile | tone_view.js:2143 |
| icon (picture) widget | 0x18 |  | setImage(image, 0) | tone_view.js:2944, tone_view.js:3134 |
| L6String (Variant type 0xa value) | 0x0 |  | first vtable slot called with (text, 1) after reading the string; purpose not stated | tone_view.js:3871 |
| list (double-click handler 0x3814c0) | 0x148 | 0x3814c0 | list's double-click handler; sends dbl! with the row under the pointer | tone_view.js:2142 |
| small list, vtable 0x91ebb4 (SMALL_LIST) | vtable pointer (+0x0 of object) |  | list's vtable compared to know it is the sidebar / Save dialog favorites list | tone_view.js:1262, tone_view.js:1268 |
| subcategory menu, class vtable 0x9176e8 | vtable pointer (+0x0 of object) |  | object's vtable compared with 0x9176e8 to confirm controller+0x50 is the Guitar/Bass menu | tone_view.js:76 |
| Value menu widget (slider+0x144) | 0x1b8 |  | set text (menu, utf8 text, 0) | nam_view.js:538, nam_view.js:562 |
| Value menu widget (slider+0x144) | 0x1bc |  | get text, returns char* | nam_view.js:538, nam_view.js:541 |
| widget (picture widget, chain item); path item vtable 0x924324 | 0x38 |  | setBounds(rect, 0): the widget's own size; hooked on the path item's vtable 0x924324 | tone_view.js:3033, tone_view.js:3046, tone_view.js:3355 |

## Event codes

| code | fourcc | in_hx_edit | meaning | used_in |
|---|---|---|---|---|
| 0x21617663 | cva! | exe | child value changed by the user (cva!); sent to HXSliderParamView onEvent to apply the Model popup value; cva!: setlist chosen in the chooser 'setl' (handled at 0x244be8) / subcategory (Guitar/Bass) menu value changed; HX Edit's handler 0x217120 refills the model column | nam_view.js:1273, nam_view.js:1312, nam_view.js:1418, target_binding.js:169, tone_view.js:73, tone_view.js:157, tone_view.js:186 |
| 0x2162705f | _pb! | exe | _pb!: push button pressed; _pb!: push button pressed (opens the browser from our banner buttons) | nam_view.js:1491, nav_banner.js:273 |
| 0x21677264 | drg! | exe | grid view double-click; data = the tile | tone_view.js:2143, tone_view.js:2159 |
| 0x21677273 | srg! | exe | a tile clicked in the block picker's grid view | tone_view.js:64 |
| 0x216c6263 | cbl! | exe | cbl!: end of the Presets list inline rename box | setlists.js:22 |
| 0x216c6264 | dbl! | exe | dbl!: double-click on a preset in 'plst' loads it / model list double-click; data = the row under the pointer; HX Edit's 0x217120 has no handling of its own | setlists.js:19, tone_view.js:2142, tone_view.js:2159 |
| 0x216c6273 | sbl! | exe | sbl!: list selection changed / model list selection changed; sent to the model handler 0x217120 to act like a click on a row | nam_view.js:1490, tone_view.js:63, tone_view.js:964, tone_view.js:1343, tone_view.js:1400 |
| 0x21707663 | cvp! | exe | pva!: what a child sends when set by the program; the view ignores it | nam_view.js:1416 |
| 0x21766362 | bcv! | exe | bcv! value-change begin event refused while Model locked | nam_view.js:1312 |
| 0x21766365 | ecv! | exe | ecv! value-change end event refused while Model locked | nam_view.js:1312 |

## Widget ids

| id | fourcc | stock_or_ours | in_hx_edit | meaning | used_in |
|---|---|---|---|---|---|
| 0x63617677 | cavw | stock | editor.xml | cavw: BYPASS/CONTROLLER ASSIGN view | nam_view.js:2225, nam_view.js:2294 |
| 0x65647677 | edvw | stock | editor.xml, main.xml | edvw: editor view; edvw: editor view root (resource patch requires exactly one) | nam_view.js:705, focus_view.js:321, focus_view.js:512, focus_view.js:926 |
| 0x656d7462 | emtb | stock | editor.xml | emtb: edit panel tab row (EDIT \| BYPASS/CONTROLLER ASSIGN) | nam_view.js:2224, nam_view.js:2307 |
| 0x65747677 | etvw | stock | editor.xml | etvw: EDIT view in insp (model list and parameter pane) | nam_view.js:2225, nam_view.js:2294 |
| 0x66767677 | fvvw | stock | librarian.xml | fvvw: library Favorites view | nam_view.js:370 |
| 0x69626172 | ibar | stock | librarian.xml | ibar: stock IR toolbar (copied to nbar; its buttons i* renamed n*) | nam_catalog.py:694 |
| 0x696c7374 | ilst | stock | librarian.xml | ilst: stock IR list class/id used to instantiate the NAM list; ilst: stock IR listbox (copied to nlst) | nam_view.js:1459, nam_catalog.py:702 |
| 0x696e7370 | insp | stock | editor.xml | insp: HX Edit edit panel (res/editor.xml) | nam_view.js:2224, nam_view.js:2292, nam_view.js:2306 |
| 0x69726770 | irgp | stock | librarian.xml | irgp: stock IR group panel | nam_catalog.py:691 |
| 0x69727677 | irvw | stock | librarian.xml | irvw: library IR view; irvw: stock IR view copied to make namv | nam_view.js:370, nam_catalog.py:688 |
| 0x6c627462 | lbtb | stock | librarian.xml | lbtb: library tab radio group; lbtb: library tab radio widget; patch adds button id 4 'NAM Profiles Button' | nam_view.js:690, nam_catalog.py:677 |
| 0x6c697677 | livw | stock | librarian.xml, main.xml | livw: librarian (sidebar) view; livw: librarian view (res XML panel the NAM view is added to) | nam_view.js:705, nav_resources.py:115, nam_catalog.py:676 |
| 0x6d61696e | main | stock | aboutDialog.xml, commandcenter.xml, explodebackup.xml | main: window root view (res/main.xml) | nam_view.js:2241, focus_view.js:322, focus_view.js:512, focus_view.js:927 |
| 0x6d656e75 | menu | stock | slider.xml | menu: stock text menu widget in the slider view | nam_catalog.py:349 |
| 0x6e616c6c | nall | ours | - | nall: NAM tab 'all captures' button; nall: local-library footer widget in the patched NAM frame | nam_view.js:1559, nav_resources.py:126 |
| 0x6e616d76 | namv | ours | - | namv: NAM library tab panel; namv: NAM Profiles view (copy of irvw) | nam_view.js:370, nam_view.js:1571, nam_catalog.py:689 |
| 0x6e626172 | nbar | ours | - | nbar: NAM tab widget hidden when the child pane is ready; nbar: NAM toolbar (copy of ibar) | nam_view.js:938, nam_catalog.py:695 |
| 0x6e636c72 | nclr | ours | - | nclr: NAM clear button | nam_view.js:373 |
| 0x6e636f70 | ncop | ours | - | ncop: NAM copy button | nam_view.js:372 |
| 0x6e657272 | nerr | ours | - | nerr: NAM tab error message; nerr: NAM library failure message (copy of nmsg) | nam_view.js:942, nav_resources.py:142 |
| 0x6e657870 | nexp | ours | - | nexp: NAM export button | nam_view.js:373 |
| 0x6e696d70 | nimp | ours | - | nimp: NAM import button | nam_view.js:372 |
| 0x6e6c6b64 | nlkd | ours | - | nlkd: Model padlock (locked) push button added to slider.xml; nlkd: Model locked padlock push button added to slider view | nam_view.js:1314, nam_catalog.py:313 |
| 0x6e6c7374 | nlst | ours | - | nlst: NAM list (created as an ilst); nlst: NAM listbox (copy of ilst) | nam_view.js:371, nam_view.js:1457, nam_view.js:1569, nam_catalog.py:703 |
| 0x6e6d6770 | nmgp | ours | - | nmgp: NAM group (copy of irgp) | nam_catalog.py:692, nav_resources.py:115 |
| 0x6e6d7367 | nmsg | ours | - | nmsg: NAM tab empty-list message; nmsg: NAM empty-list message | nam_view.js:939, nam_view.js:1147, nam_catalog.py:705 |
| 0x6e706173 | npas | ours | - | npas: NAM paste button | nam_view.js:372 |
| 0x6e756c6b | nulk | ours | - | nulk: Model padlock (unlocked) push button; nulk: Model unlocked padlock push button | nam_view.js:1314, nam_catalog.py:313 |
| 0x706c7374 | plst | stock | librarian.xml, savetolibrary.xml | plst: HX Edit's Presets list | nam_view.js:2652, setlists.js:19, setlists.js:22 |
| 0x70727677 | prvw | stock | librarian.xml | prvw: library Presets view | nam_view.js:370 |
| 0x50525657 | PRVW | stock | editView.xml | PRVW: parameter pane in the EDIT view; PRVW: native parameter pane / parameter preview pane beside the model selector in the edit view (editView.xml); where the navigation window docks | nam_view.js:2225, nam_view.js:2295, nav_banner.js:283, tone_view.js:847, tone_view.js:850 |
| 0x72656462 | redb | stock | editor.xml | redb: HX Edit redo button (banner placed right of it); redb: stock redo push button (patch checks it exists) | nav_banner.js:157, nav_resources.py:43 |
| 0x7365746c | setl | stock | librarian.xml, savetolibrary.xml | setl: setlist chooser of the Presets list (string only in comments) | setlists.js:8, setlists.js:15 |
| 0x73663078 | sf0x | stock | editor.xml | sf0x: DSP 0 chain panel (editor.xml) | nam_view.js:790, nam_view.js:2220 |
| 0x73663178 | sf1x | stock | editor.xml | sf1x: DSP 1 chain panel (editor.xml) | nam_view.js:790 |
| 0x73667663 | sfvc | stock | editor.xml | sfvc: signal flow view | focus_view.js:321, focus_view.js:512, focus_view.js:925 |
| 0x736c7677 | slvw | stock | slider.xml | slvw: stock slider view (Model lock buttons added to it) | nam_catalog.py:348 |
| 0x73746277 | stbw | stock | main.xml | stbw: HX Edit status strip (res/main.xml) | nam_view.js:794, nam_view.js:2244 |
| 0x74336263 | t3bc | ours | - | t3bc: TONE3000 banner button, compact (150) | nav_banner.js:25, nav_banner.js:69, nav_resources.py:15 |
| 0x74336266 | t3bf | ours | - | t3bf: TONE3000 banner button, full width (196) | nav_banner.js:25, nav_banner.js:69, nav_resources.py:15 |
| 0x74336269 | t3bi | ours | - | t3bi: TONE3000 banner button, icon only (32) | nav_banner.js:25, nav_banner.js:69, nav_resources.py:15 |
| 0x746d7677 | tmvw | stock | editor.xml | tmvw: tempo control; tmvw: stock tempo panel | nav_banner.js:158, nav_resources.py:44 |
| 0x74756e62 | tunb | stock | editor.xml | tunb: tuner control; tunb: stock tuner toggle | nav_banner.js:159, nav_resources.py:44 |
| 0x7564706c | udpl | stock | editor.xml | udpl: stock panel checked by the patch (meaning not stated) | nav_resources.py:43 |

## Command, operation and device numbers

| number | space | meaning | used_in |
|---|---|---|---|
| giveFocus(list, 1, 1) | 0x3bc160 (widget; focus, why) arguments | give the widget focus as a press does; values not otherwise stated | tone_view.js:2083, tone_view.js:2103 |
| 15 | DSP base load | reported DSP load includes a base of 15 (1500 of 9000) | dsp_meter.js:13, dsp_meter.js:16 |
| 75 | DSP budget units | DSP budget on the Floor meter; NAM declared cost 36 of 75 on 3600 firmware, 32.5 on 3250; blocks may use 75 of a DSP's 100 (1500 + block costs <= 9000 per DSP) | focus_view.js:228, focus_view.js:308, dsp_meter.js:13, dsp_meter.js:16 |
| 0 / 1 | DSP index | DSP 0 / DSP 1 (Path 1 / Path 2) | tone_view.js:297, tone_view.js:508 |
| 1 / 2 | DropInfo effect byte | drop allowed (any other value: none) | tone_view.js:1656, tone_view.js:1820, tone_view.js:1966 |
| 0xaf (175 ms) | HX Edit block glide duration | HX Edit's own block glide time (0x3b5cc0 argument), shortened to 110 during our drags | tone_view.js:1548, tone_view.js:1721 |
| 11 / +4 | HX Edit chain layout | label pinned to the block's bottom, 11 high; a row is the block plus 4 | tone_view.js:3037, tone_view.js:3039 |
| 0.66 | HX Edit chain picture opacity | picture opacity of a bypassed block applied by 0x40b790 | tone_view.js:2995 |
| 31 x 31 | HX Edit chain picture widget size | HX Edit's own chain picture widget size, centred in the block (anchors 50/50) | tone_view.js:3002 |
| 0xd0 | HX Edit menu command | Edit menu Undo | target_binding.js:454 |
| 0xd1 | HX Edit menu command | Edit menu Redo | target_binding.js:443 |
| 32779 | HX Edit menu command | WM_COMMAND id of Save Preset (menu_row.js); commands run only if found in the window's menu | menu_row.js:6 |
| 0x1b | HX Edit menu command (0x35e800 event +0) | refused while a preview plays; message says it saves the preset | tone_view.js:4442 |
| flags & ~0xf | HX Edit paste flags (0x513620 4th argument) | low nibble 0 = the paste replaces the block | tone_view.js:1884, tone_view.js:1885 |
| 0xff1d1d1d | HX Edit resource colour | status strip colour in main.xml; panel stores it as 0xAABBGGRR | nam_view.js:796, nam_view.js:797 |
| 0xFFFFA6E6 | HX Edit resource colour | librarian.xml selected_text_color; first stored byte 0xe6 reveals colour byte order | nam_view.js:1212 |
| 380 | Helix.sym model id | NAM A2 Lite (HD2_AmpNAMLite); stock symbol there must be HelixPlugin_AppDSPFlow1Input | nam_catalog.py:21, nam_catalog.py:226 |
| 382 | Helix.sym model id | NAM Lite 20 (LT firmware) | nam_catalog.py:26 |
| 516 | Helix.sym model id | NAM Lite 16 | nam_catalog.py:26 |
| 555 | Helix.sym model id | HX NAM (HD2_DistNAMLite) donor | nam_catalog.py:38, nam_catalog.py:620 |
| 572 | Helix.sym model id | NAM Lite 14 | nam_catalog.py:27 |
| 768 | Helix.sym model id | NAM Pedal | nam_catalog.py:32 |
| 128 | IR list row count | IR list must have 128 rows; slot 128 = audition/preview slot / slot 128 = preview slot; permanent slots 1-127 / AUDITION_SLOT: TONE3000 auditions use the last User IR; imports/saves stay in 1-127; notification index 0..127; slot 128 = preview storage, not invalidated / User IR 128: the preview (audition) slot | nam_view.js:633, nam_view.js:2700, target_binding.js:19, target_binding.js:111, nam_import.js:68, nam_import.js:69, nam_import.js:108, native_export_observer.js:228 |
| 0x10 | IR list row flag | row flag bit: excluded from the slot check | nam_view.js:644 |
| 31 | IR name length | HX Edit keeps 31 characters of a longer User IR name; non-ASCII stored as '?' | nam_view.js:7, nam_view.js:11 |
| 29 | Librarian operation | load preset (0x3f89c0(setlist, index)) | setlists.js:20, setlists.js:46 |
| 1-5 | NAM category group (ours, nam_catalog.NAM_CATEGORY_GROUPS) | 1 Amp, 2 Amp + cab, 3 Cab, 4 Pedal, 5 Other | tone_view.js:1100 |
| 0 / 1 / 2 (record position) | NAM model record index per category | record index = side position: All 0, Guitar 1, Bass 2 (namRecords key) | tone_view.js:2882, tone_view.js:2903, tone_view.js:2905 |
| 0x4245 | USB product id | HX Effects | nam_inventory.py:16 |
| 0x4246 | USB product id | HX Stomp | nam_inventory.py:15 |
| 0x4248 | USB product id | Helix Floor | nam_inventory.py:13 |
| 0x424A | USB product id | Helix LT | nam_inventory.py:13 |
| 1-127 | User IR slot | permanent capture slots | tone_view.js:22, tone_view.js:298 |
| 0 / 1 / 4 / 8 / 9 / 0xa / 0xb | Variant type | 0 s8, 1 u8 (controller number), 4 s32, 8 float, 9 empty, 0xa L6String*, 0xb bool | tone_view.js:3714, tone_view.js:3839, tone_view.js:3874 |
| 4 | Variant type | signed int; signed 32-bit integer / outputA of path 1 = 4 sends it into Path 2A+B | nam_view.js:49, nam_view.js:2022, target_binding.js:63, target_binding.js:337, workbench_layout.js:16, workbench_layout.js:18 |
| 5 | Variant type | unsigned int; unsigned 32-bit integer; also block cell (row<<16)\|col | nam_view.js:50, nam_view.js:2022, target_binding.js:67, target_binding.js:488 |
| 7 | Variant type | unsigned 64-bit ('kind 7', snapshot list choice) or double | target_binding.js:69, target_binding.js:71 |
| 8 | Variant type | float; 32-bit float / setlists HX Edit asks names of on a Floor (default) / a chain panel is ten cells wide: input, eight blocks, output; two paths high / @position 8 = after the last place (the mixer/split gap) | nam_view.js:51, target_binding.js:68, target_binding.js:335, setlists.js:13, setlists.js:67, setlists.js:193, focus_view.js:151, focus_view.js:158 |
| 9 | Variant type | opaque pointer; 0 = null; native null/opaque pointer value (empty Variant); empty variant; accepted only for optional resetAll (Candidate20) / get setlist names (0x3fcbc0(0, setlists-1)) | nam_view.js:52, target_binding.js:43, native_export_observer.js:351, native_export_observer.js:355, setlists.js:12, setlists.js:47, setlists.js:48 |
| 10 | Variant type | string; string (value = pointer to L6String) / Amp+Cab | nam_view.js:54, nam_view.js:2020, target_binding.js:75, target_binding.js:290, tone_view.js:2832, tone_view.js:2843 |
| 11 | Variant type | boolean (value byte == 1); switch / boolean (@enabled, Polarity); boolean (0/1) | nam_view.js:53, target_binding.js:76, target_binding.js:336, native_export_observer.js:356 |
| 12 | Variant type | array of 16-byte Variants | nam_view.js:61, native_export_observer.js:337 |
| 13 | Variant type | map / dictionary (tree of key/value nodes) | nam_view.js:68, nam_view.js:2012, native_export_observer.js:312 |
| (row<<16)\|col | block cell encoding | Variant type 5 cell: lane in high 16 bits, place in low; split at place 0, join at place 8 | target_binding.js:488, target_binding.js:581, target_binding.js:616 |
| 11 / 12 | catalog subcategory id | Amp+Cab current cabs: Guitar 1 -> 11, Bass 2 -> 12 | tone_view.js:2833 |
| 98 | catalog subcategory id | All+Legacy (ours): the second 'All' side of Amp+Cab | tone_view.js:2835 |
| 0x140 | chooser item size | each chooser item is a zeroed 0x140-byte block; name copied with strncpy_s(item,0x100,name,0xff) | setlists.js:52, setlists.js:53 |
| 0..19 (no 11,17) | controller number | @controller values: 0 None, 1-3 EXP Pedal 1-3, 4 Variax Volume, 5 Variax Tone, n+5 Footswitch n (no FS6/FS11), 18 MIDI CC, 19 Snapshots | focus_view.py:946, focus_view.py:949 |
| 19 | controller number (@controller) | Snapshots controller; 0 removes the controller; valid 1-255 | tone_view.js:3732, tone_view.js:3734, tone_view.js:3970 |
| 0x0B | device USB command | GET_IR_DATA {0x70: slot, 0x65: 2} | nam_inventory.py:19, nam_inventory.py:56 |
| 0x0C | device USB command | GET_IR_INFO {0x70: slot}; reply 0x70 slot, 0x72 == 1 when used, 0x6D name ('<EMPTY>' when empty) | nam_inventory.py:19, nam_inventory.py:48 |
| 0xFE | device USB command | END_EXPORT | nam_inventory.py:18, nam_inventory.py:60 |
| 0xFF | device USB command | BEGIN_EXPORT (before reading IR slots) | nam_inventory.py:18, nam_inventory.py:44 |
| 0x24 | device command | device command whose catalog handler 0x3c90c0 rebuilds the favorites from the Floor | tone_view.js:3206 |
| 0x4f | device editor command | HX Unbound Floor firmware info: NAM blocks and costs (was 0x53, a stock command, before hx-unbound-floor #18) | floor_firmware.py:3, floor_firmware.py:152, start-hx-edit-nam.pyw:1219 |
| 0x53 | device editor command | stock command formerly used for the info answer; stock wins at boot | floor_firmware.py:4, floor_firmware.py:152 |
| 0x210001 | device id | the IR manager's connected device id the slot check requires (Helix Floor per context); device id an automatic export request must carry / device id written in a one-block L6ModelFavorite file | nam_view.js:636, native_export_observer.js:267, automatic_slot_discovery.js:98, floor_inventory.py:17, tone_view.js:2339, tone_view.js:3722, tone_view.js:3723, tone_view.js:4182 |
| 0x210004 | device id | Helix LT | nam_catalog.py:40 |
| 0x210005 | device id | device kind: last preset 0x7f, 1 setlist; HX Effects (HX_NAM_DEVICES 'effects') | setlists.js:66, setlists.js:67, nam_inventory.py:16 |
| 0x210006 | device id | device kind: last preset 0x7d, 1 setlist; HX Stomp (HX_NAM_DEVICES 'stomp') | setlists.js:66, setlists.js:67, nam_inventory.py:15 |
| 0x21000b | device id | device kind with 1 setlist | setlists.js:67 |
| 0x210100 | device id | value of device+0x500 for which HX Edit's own offline estimate is returned instead of the device's figure | dsp_meter.js:54, dsp_meter.js:58 |
| 0x65 | device message key | GET_IR_DATA argument, value 2 (meaning not stated) | nam_inventory.py:56 |
| 0x70 | device message key | IR slot (0-based) in GET_IR_INFO / GET_IR_DATA | nam_inventory.py:48, nam_inventory.py:56 |
| 0x72 | device message key | GET_IR_INFO reply field; must be 1 to read the slot (meaning not stated) | nam_inventory.py:51 |
| 1 / 7 | drag data add arguments (0x3776a0) | favorite item: flag 1, file type 7 (L6ModelFavorite); lbir uses 0, 0 | tone_view.js:2045, tone_view.js:2047, tone_view.js:2050 |
| 0x58474649 | drag data type | XGFI: HX Edit's favorite item (path as UTF-8 with NUL) | tone_view.js:2106, tone_view.js:2047, tone_view.js:1821 |
| 0x6c626972 | drag data type | 'lbir': an IR-list slot (payload U32 slot-1) | tone_view.js:1483, tone_view.js:1602, tone_view.js:2050 |
| 0x73666f4c | drag data type | 'sfoL': a block being moved on the chain | tone_view.js:1483, tone_view.js:1565 |
| -1 / 2 / 3 | drop zone mode | -1 zone off; 2 and 3 expected on a cell's left / right (before / after) zones | tone_view.js:1580, tone_view.js:1687 |
| 6/0x17 | editor device request | request the DSP load routine asks the connected device (per comment) | dsp_meter.js:5 |
| -1 | editor dsp number | dsp -1 addresses the preset-level groups (global, snapshotN, controller, footswitch) / load routine returns -1 when it cannot read; figure is load / 100 / global / controller / snapshot groups (no DSP) | target_binding.js:234, target_binding.js:244, target_binding.js:264, dsp_meter.js:5, dsp_meter.js:59, tone_view.js:3738, tone_view.js:3788, tone_view.js:3814 |
| 0x100 | editor paste flags | paste that takes the block from its own path (drag between paths) | target_binding.js:718 |
| -8611 | editor result code | HX Edit refused an add/model change: no room on the DSP by its own count | focus_view.js:229, focus_view.js:258, focus_view.js:261 |
| -4 | editor result code | refusal result seen for second removal / paste on missing lane B | target_binding.js:593, target_binding.js:701, target_binding.js:719 |
| 0x0 | editor write flags | write not kept for undo (used inside an opened undo step or for cursor/controller writes) | target_binding.js:299, target_binding.js:374, target_binding.js:636 |
| 0x40000000 | editor write flags | undo-style write: views follow it, not kept for undo ('refresh'); comment: with this flag the setter also writes global @cursor_dsp/@cursor_group (moves HX Edit's selection to the block) / a reference count that never reaches zero (string kept for the session) | target_binding.js:319, target_binding.js:313, focus_view.js:895, focus_view.js:896, tone_view.js:2849 |
| 0x80000000 | editor write flags | single change by the user: one undo step / plain set used for @output, @input, @current_snapshot | target_binding.js:171, target_binding.js:318, target_binding.js:522, target_binding.js:566, tone_view.js:3911, tone_view.js:3938, tone_view.js:4000 |
| 0x80000001 | editor write flags | slider drag begin (value as it is) | target_binding.js:318 |
| 0x80000002 | editor write flags | slider drag end (last value); whole drag = one undo step | target_binding.js:318 |
| 0x80000003 | editor write flags | slider drag each change | target_binding.js:318 |
| 0x80000001 / 0x80000003 / 0x80000002 | editor write flags (property set) | as HX Edit's own Level control: the old value (…01), then the new one twice (…03, …02) | tone_view.js:3741, tone_view.js:3743, tone_view.js:3990 |
| 0..11 | footswitch LED colour | @fs_customcolor: index into HX Edit's colour list | focus_view.py:963 |
| 1..12 | footswitch index | @fs_index values offered | focus_view.py:961 |
| 3, 0xf | graphics rounded-rect arguments | corner and flags arguments HX Edit passes to its frame and outline calls (not otherwise stated) | tone_view.js:3325, tone_view.js:3340 |
| 0x7f | last preset index | last preset HX Edit asks names for (default, Floor) | setlists.js:16, setlists.js:66, setlists.js:208 |
| 0 | library tab index | Presets tab (prvw) / REPLACE (our centre zone) / used when assigning/removing a controller / no input (None) | nam_view.js:370, tone_view.js:1529, tone_view.js:1550, tone_view.js:3973, tone_view.js:4081, tone_view.js:3717, tone_view.js:3756 |
| 1 | library tab index | IR tab; transfer dispatcher requests it / small whole number (only low byte meaningful); how HX Edit writes @controller, @cc, @fs_index / Guitar (stock Amp's and ours) | nam_view.js:1548, nam_view.js:1565, target_binding.js:64, target_binding.js:66, target_binding.js:282, tone_view.js:67, tone_view.js:84 |
| 2 | library tab index | Favorites tab / store 2 = the chain drag's own store, not the clipboard / get preset names (model 0x3fc720(setlist, 0, last)) / outputA of path 1 = 2 sends it into Path 2A / Bass | nam_view.js:692, target_binding.js:699, target_binding.js:705, target_binding.js:718, setlists.js:16, setlists.js:45, workbench_layout.js:16, workbench_layout.js:18 |
| 3 | library tab index | NAM tab (fourth radio) / rename preset stored on the Floor (0x3fb7a0(setlist, index, &String)) / outputA of path 1 = 3 sends it into Path 2B / allowed effects passed when driving HX Edit's drag-over | nam_view.js:693, nam_view.js:935, nam_view.js:1548, setlists.js:24, setlists.js:56, setlists.js:57, workbench_layout.js:16, workbench_layout.js:18 |
| selectRow args (1, index, 0, 0\|1) | list select call arguments | not stated (last argument 1 used for the category list, 0 elsewhere) | tone_view.js:135, tone_view.js:951, tone_view.js:1399 |
| 0x03800000 | model definition device version | device version written in model definitions' devices list (3.80) / device_version in the favorite file (3.80) | nam_catalog.py:245, nam_catalog.py:641, tone_view.js:2339 |
| 1-10 | output block @output value | 1 Multi ... 10 USB 1/2 (traced on both paths) | tone_view.js:3718, tone_view.js:3723 |
| 2 / 3 / 4 | output block @output value (path 1) | into path 2: Path 2A / 2B / 2A+B | tone_view.js:3732, tone_view.js:3734 |
| -120 .. 20 | output gain (dB) | output block gain range clamp | tone_view.js:3734, tone_view.js:3742 |
| 5 / 0 / (row<<16)\|col / 0; canPaste(editor, 2, dsp, target, 0) | paste target record for 0x500320 (dry run) | not stated (target record and kind values used for HX Edit's dry-run replace check) | tone_view.js:1690, tone_view.js:1691 |
| setlist 0-31, preset 0-127 | preset address | ranges accepted for l6device://0x00210001:/preset/<setlist>/<preset> | tone_view.js:4180, tone_view.js:4181 |
| 0x66 | preset header MessagePack key | top-level header field (meaning not stated) | nam_view.js:1732 |
| 0x67 | preset header MessagePack key | top-level header field (meaning not stated) | nam_view.js:1732 |
| 0x68 | preset header MessagePack key | map holding setlist/preset/name | nam_view.js:1732, nam_view.js:1771 |
| 0x6b | preset header MessagePack key | setlist number (0-31) | nam_view.js:1732, nam_view.js:1776 |
| 0x6c | preset header MessagePack key | preset number (0-255) | nam_view.js:1732, nam_view.js:1776 |
| 0x6d | preset header MessagePack key | preset name (zero-terminated, <=48 bytes) / GET_IR_INFO reply: IR name | nam_view.js:1732, nam_view.js:1777, nam_inventory.py:53 |
| 16 | preset name length | Floor keeps 16 printable characters per preset name; Floor keeps 16 characters for a preset name, 10 for a snapshot name (printable ASCII) / block0..block15 read per DSP / USB 7/8 | setlists.js:227, workbench_layout.js:548, workbench_layout.js:550, focus_view.js:22, tone_view.js:3717, tone_view.js:3941 |
| 6 | preset root type | preset tree root +4 must be 6 / signed 64-bit (snapshot list choice) or double | nam_view.js:1699, target_binding.js:71 |
| 0-7 | snapshot index | @current_snapshot / snapshot<i> groups, 8 snapshots | tone_view.js:3814, tone_view.js:3880, tone_view.js:4000 |
| 99 | subcategory menu value | All (nam_catalog.PICKER_SIDES) | tone_view.js:82, tone_view.js:84 |
| 33 | undo ring size | undo position indexes a ring of 33 records not reset by preset load; HX Edit's ring of undo records (editor+0x290); undo position is an index into a ring of 33 records; a preset load leaves it | target_binding.js:468, focus_view.js:1143, focus_view.js:1170, workbench_layout.js:214 |

## Key strings

| text | in_hx_edit | meaning | used_in |
|---|---|---|---|
| <EMPTY> | exe | device's name for an empty IR slot | nam_inventory.py:54 |
| @cc | exe | MIDI CC value (Variant type 1); controller / footswitch MIDI CC | target_binding.js:64, focus_view.js:269, focus_view.js:286 |
| @controller | exe | controller assignment key suffix; controller assignment field | target_binding.js:64, target_binding.js:278, focus_view.js:269, focus_view.js:278, tone_view.js:3738, tone_view.js:3960 |
| @current_snapshot | exe | current snapshot (0..7) in group global; global: snapshot on | target_binding.js:255, target_binding.js:262, focus_view.js:698, focus_view.js:808, tone_view.js:3814, tone_view.js:3878, tone_view.js:4000 |
| @cursor_dsp | exe | selected path in global (written flags 0); global: selected path | target_binding.js:629, target_binding.js:634, focus_view.js:72, focus_view.js:902 |
| @cursor_group | exe | selected block/split/join name in global; global: selected block name | target_binding.js:638, focus_view.js:72, focus_view.js:902, focus_view.js:1071 |
| @custom_name | exe | snapshot key | nam_view.js:121 |
| @enabled | exe | block on/off switch; block bypass on/off | target_binding.js:76, target_binding.js:219, focus_view.js:40, focus_view.js:130 |
| @fs_customcolor | exe | footswitch custom colour key | target_binding.js:276, focus_view.js:270, focus_view.js:285 |
| @fs_customlabel | exe | footswitch custom label key | target_binding.js:276, focus_view.js:270, focus_view.js:285 |
| @fs_enabled | exe | footswitch enabled | focus_view.js:270, focus_view.js:286 |
| @fs_index | exe | footswitch index | focus_view.js:270, focus_view.js:285 |
| @fs_ledcolor | exe | footswitch LED colour | focus_view.js:285 |
| @fs_momentary | exe | footswitch momentary | focus_view.js:270, focus_view.js:286 |
| @input | exe | input block's source (input_type list); inputB: where lane B takes its signal | focus_view.js:43, focus_view.js:1433, workbench_layout.js:10, tone_view.js:3756, tone_view.js:3887, tone_view.js:3914 |
| @ledcolor | exe | snapshot key | nam_view.js:121 |
| @max | exe | controller max (float 0..1) | target_binding.js:276, focus_view.js:269, focus_view.js:278 |
| @min | exe | controller min (float 0..1) | target_binding.js:276, focus_view.js:269, focus_view.js:278 |
| @model | exe | block's model symbol in the preset tree; block's model symbol (Variant string); block model symbol | nam_view.js:108, nam_view.js:168, target_binding.js:108, target_binding.js:195, tone_view.js:147, tone_view.js:171 |
| @name | exe | snapshot key; snapshot name in snapshotN (10 printable chars); snapshotN name | nam_view.js:121, target_binding.js:395, target_binding.js:401, focus_view.js:595 |
| @name, @custom_name, @valid | - | snapshot name, renamed-by-player flag, set-up flag | tone_view.js:3881, tone_view.js:3884, tone_view.js:3885 |
| @output | exe | output block's destination (output_type list); outputB/outputA: where the lane goes | focus_view.js:43, focus_view.js:1433, workbench_layout.js:11, workbench_layout.js:16, tone_view.js:3718, tone_view.js:3752, tone_view.js:3911 |
| @path | exe | block lane (0/1); block lane (1 = lower); block lane: 0 lane A, 1 lane B | target_binding.js:320, target_binding.js:675, focus_view.js:37, workbench_layout.js:7 |
| @pedalstate | exe | snapshot key | nam_view.js:121 |
| @position | exe | block place in lane; block place on its path; block place 0..7; split/join: gap 0..8 | target_binding.js:320, target_binding.js:675, focus_view.js:37, workbench_layout.js:7 |
| @snapshot_disable | exe | controller field | focus_view.js:269, focus_view.js:278 |
| @stereo | exe | fixed key never written | target_binding.js:320 |
| @tempo | exe | snapshot key; global: preset tempo | nam_view.js:121, focus_view.js:590 |
| @topology0 / @topology1 | - | global: each path's routing word ('A','SABJ','SAB','ABJ','AB'); global: path shape word 'A','SABJ','SAB','ABJ','AB' | focus_view.js:591, focus_view.js:593, workbench_layout.js:12, workbench_layout.js:29, tone_view.js:3783, tone_view.js:3788 |
| @type | exe | fixed key never written | target_binding.js:320, tone_view.js:2340 |
| @valid | exe | snapshot key | nam_view.js:121 |
| @value | exe | snapshot-controlled value key | nam_view.js:134, nam_view.js:166 |
| A Level / B Level | - | mixer (join) lane level parameters | workbench_layout.js:125 |
| All+Legacy | - | name given to Amp+Cab's legacy All side (ours) | tone_view.js:2848 |
| Amp, Amp+Cab, Preamp | - | stock category names compared with the selected category row (sided categories) | tone_view.js:85 |
| app.err.redo | exe | HX Edit error string when redo fails | target_binding.js:443 |
| app.err.undo | exe | HX Edit error string when undo fails | target_binding.js:454 |
| BalanceA / BalanceB | - | Split Y parameters | workbench_layout.js:97 |
| block<n> | - | block group name, block0..block31 | target_binding.js:129, target_binding.js:673 |
| block<N> (regex ^block\d{1,2}$) | - | edit-buffer block key format | tone_view.js:297, tone_view.js:508, tone_view.js:768 |
| blocks | - | snapshot group key | nam_view.js:149 |
| blocks.dsp<n>.<block> | - | snapshotN key: block on/off in that snapshot | focus_view.js:271, focus_view.js:294 |
| CHAIN_<picture>, CHAIN_OFF_, CHAINL_, CHAINP_, CHAIN_NAMCAP_<icon>.png | - | project chain picture file names looked up in HX Edit's image cache | tone_view.js:2975, tone_view.js:2978, tone_view.js:3021, tone_view.js:3128 |
| Change Model | exe | HX Edit's undo step name for a model change | tone_view.js:148, tone_view.js:172 |
| controller | exe | preset controller section (dsp -1) | target_binding.js:240, target_binding.js:279, focus_view.js:269, focus_view.js:279, tone_view.js:3738, tone_view.js:3960, tone_view.js:3973 |
| controllers | exe | snapshot group key holding snapshot-controlled values | nam_view.js:146, nam_view.js:178 |
| controllers.dsp<n>.<block>.<param>.@value | - | snapshotN key: snapshot-controlled value | focus_view.js:271, focus_view.js:293 |
| detailedResults | exe | export result dictionary key: per-item results | native_export_observer.js:303 |
| Device_SettingChanged | exe | notification carrying a setting dictionary | native_export_observer.js:210 |
| Drive | exe | example parameter key | target_binding.js:219 |
| Drive, Bass, Mid, Treble, Presence, ChVol, Polarity, @enabled, @bypassvolume | - | NAM block parameter keys kept across a model switch (Input is 'Drive') | tone_view.js:4923 |
| dsp0 / dsp1 | - | preset tree paths | nam_view.js:106 |
| dsp0.block0.@fs_index | - | footswitch assignment key (Variant{1,N}) | target_binding.js:276 |
| dsp0.block1.Drive.@controller | - | controller assignment key; Variant{1,1} = EXP Pedal 1 | target_binding.js:275 |
| dsp0.block1.Gain.@controller | - | example key path in controller group | target_binding.js:238 |
| dsp<N> / <block> / @model (preset tree) | - | path read from namView.presetTree() for the bound block's model symbol | tone_view.js:4902, tone_view.js:4903 |
| dsp<N>.outputA.gain.@controller / dsp<N>.outputA.pan.@controller | - | controller key of an output block's Level / Pan | tone_view.js:3738, tone_view.js:3960, tone_view.js:4081 |
| dspLoad0 | exe | HX Edit property name for DSP 0 load | dsp_meter.js:4 |
| dspLoad1 | exe | HX Edit property name for DSP 1 load | dsp_meter.js:4 |
| dspToDisplayScale | exe | HelixControls.json display rule key | pane_controls.js:29 |
| dt0 / dt1 / dtdual | - | global group node names | nam_view.js:122 |
| EditBuffer_DevicePresetChanged | exe | notification: device preset changed; notification: preset loaded; notification (benign) | nam_view.js:1667, nam_view.js:1736, focus_view.js:1325, native_export_observer.js:209 |
| EditBuffer_DevicePresetIrReport | exe | notification: device preset IR report | nam_view.js:1736 |
| EditBuffer_HelixBlockAdded | exe | notification (benign) | native_export_observer.js:203 |
| EditBuffer_HelixBlockRemoved | exe | notification (benign) | native_export_observer.js:203 |
| EditBuffer_HelixCursorChange | exe | notification: cursor (selected block) changed; notification (benign) | nam_view.js:1671, native_export_observer.js:197, tone_view.js:3702, tone_view.js:3703 |
| EditBuffer_HelixSnapshotDidChange | exe | notification (benign) | native_export_observer.js:208 |
| EditBuffer_HelixSnapshotWillChange | exe | notification (benign) | native_export_observer.js:208 |
| EditBuffer_ParamChanged | exe | notification: a plain value change; notification (benign for IR storage) | focus_view.js:1324, native_export_observer.js:196 |
| EditBuffer_PresetContentsDidChange | exe | notification: preset contents changed; notification (benign) | nam_view.js:1736, native_export_observer.js:204 |
| EditBuffer_PresetContentsWillChange | exe | notification: preset will change (a load sends only this); notification (benign) | nam_view.js:1667, nam_view.js:1736, native_export_observer.js:204 |
| EditBuffer_PresetSavedToDevice | exe | notification: preset saved | nam_view.js:1662, nam_view.js:1736, tone_view.js:3660, tone_view.js:3661, tone_view.js:4168 |
| EditBuffer_TargetDeviceChanged | exe | notification: target device changed; notification: device changed | nam_view.js:1667, focus_view.js:1325 |
| EditBuffer_TargetDeviceChanged\|DevicePresetChanged\|PresetChanged\|PresetContentsWillChange\|HelixSnapshotWillChange\|HelixSignalFlowWillChange\|HelixBlockAdded\|HelixBlockRemoved | - | edit-buffer notification names that invalidate the preview context | tone_view.js:286 |
| EdLib_TaskProgress | exe | notification: task progress (benign) | native_export_observer.js:179, native_export_observer.js:196 |
| Failed to load model. (Out of memory condition.) | - | HX Edit's refusal when a DSP cannot fit the block (comment only) | tone_view.js:1387 |
| filePaths | exe | export job dictionary key: file paths | native_export_observer.js:303 |
| footswitch | exe | global group node name; preset footswitch section (dsp -1) | nam_view.js:122, target_binding.js:240, target_binding.js:279, focus_view.js:270 |
| format | exe | HelixControls.json display rule key: printf format or list of positions/ranges | pane_controls.js:17, pane_controls.js:30, pane_controls.js:31 |
| formatUnits | exe | HelixControls.json display rule key | pane_controls.js:30, pane_controls.js:33 |
| Frequency | exe | Split crossover parameter | workbench_layout.js:101 |
| gain | exe | output block Level (dB, float) | tone_view.js:3735, tone_view.js:3743, tone_view.js:4072 |
| global | exe | global group node name (metadata); preset-level group, dsp -1 | nam_view.js:122, target_binding.js:255, target_binding.js:262, target_binding.js:634, tone_view.js:3788, tone_view.js:3814, tone_view.js:3878 |
| Guitar+Legacy, Bass+Legacy, All | - | Amp+Cab side names HX Edit builds (comment) | tone_view.js:2833, tone_view.js:2834 |
| HD2_AmpNAMLite | - | NAM model id (amp); patched NAM engine model symbol (default supported engine) | nam_view.js:1970, target_binding.js:37, focus_view.js:305, focus_view.js:509 |
| HD2_AmpNAMLite, HD2_DistNAMLite | - | model ids of NAM favorites' models | tone_view.js:1162, tone_view.js:1203 |
| HD2_AmpNAMLite14 | - | NAM Lite 14 engine model | focus_view.js:305, focus_view.js:1228 |
| HD2_AmpNAMLite16 | - | NAM Lite 16 engine model | focus_view.js:305, focus_view.js:1228 |
| HD2_AmpNAMPedal | - | NAM Pedal engine model (plays pedal versions only) | focus_view.js:305, focus_view.js:1227 |
| HD2_AmpNAMPedal, HD2_AmpNAMLite16, HD2_AmpNAMLite14 | - | model ids of the NAM Pedal / NAM Lite 16 / NAM Lite 14 blocks (firmware builds) | tone_view.js:4889, tone_view.js:4891, tone_view.js:5195 |
| HD2_AppDSPFlowSplit(Y\|AB\|XOver\|Dyn) | - | split type models | focus_view.js:1424 |
| HD2_AppDSPFlowSplitAB | exe | split model A/B | target_binding.js:513, workbench_layout.js:100 |
| HD2_AppDSPFlowSplitDyn | - | split model dynamic | target_binding.js:513, workbench_layout.js:102 |
| HD2_AppDSPFlowSplitXOver | exe | split model crossover | target_binding.js:513, workbench_layout.js:101 |
| HD2_AppDSPFlowSplitY | exe | split model Y | target_binding.js:513, workbench_layout.js:96 |
| HD2_DistNAMLite | - | NAM model id (distortion) | nam_view.js:1970 |
| HD2_ImpulseResponse1024, HD2_ImpulseResponse2048 | - | IR model ids (a NAM slot picked from the IR list gives the block one of these) | tone_view.js:1419 |
| HD2_ImpulseResponse<NNN> | - | IR block model symbols; IR block models | target_binding.js:415, focus_view.js:24 |
| HelixModelDefs.bin | exe | HX Edit model definitions (MessagePack) read for IR-slot parameters | nam_catalog.py:721 |
| HelixPlugin_ | - | model symbol prefix treated as unknown block | nam_view.js:109 |
| index | exe | key in a notification's dictionary: the favorite's position; notification dictionary key: zero-based IR row | nam_view.js:2020, native_export_observer.js:303, native_export_observer.js:392 |
| Index | exe | NAM/IR block capture/IR slot parameter; NAM/IR block slot; IR/NAM slot parameter id (named by slot label) | target_binding.js:129, target_binding.js:197, target_binding.js:430, focus_view.js:54, tone_view.js:4922 |
| indices | exe | export job dictionary key: slot indexes | native_export_observer.js:303 |
| inputA / inputB / outputA / outputB | - | routing item names | target_binding.js:221, target_binding.js:593 |
| inputA / inputB / outputA / outputB / split / join | - | chain ends and routing items | focus_view.js:21 |
| inputA, inputB | - | input block groups of each DSP | tone_view.js:3727 |
| ir_select | exe | display type of the Model parameter for IR/NAM blocks | nam_view.js:530, nam_view.js:1594 |
| isDiscrete | exe | HelixControls.json display rule key: control has named positions | pane_controls.js:17 |
| isUndo | exe | Device_SettingChanged dictionary key | native_export_observer.js:304 |
| join | exe | mixer/merge item name | target_binding.js:594, target_binding.js:615 |
| l6device://0x00210001:/preset/<setlist>/<preset> | - | preset address the editor's save (vtable +0x118) stores the edit buffer at | tone_view.js:3721, tone_view.js:4182 |
| L6ModelFavorite | exe | favorite file schema (one-block favorite for HX Edit's drop) | tone_view.js:2339 |
| Librarian_HelixAllFavoritesDeleted | exe | favorite notification | nam_view.js:1969 |
| Librarian_HelixFavoriteAdded | exe | favorite notification (carries index) | nam_view.js:1965, nam_view.js:1969 |
| Librarian_HelixFavoriteChanged | exe | favorite notification (carries index) | nam_view.js:1965, nam_view.js:1969 |
| Librarian_HelixFavoriteDeleted | exe | favorite notification | nam_view.js:1969 |
| Librarian_HelixFavoriteMoved | exe | favorite notification | nam_view.js:1969 |
| Librarian_HelixFavoriteRenamed | exe | favorite notification (carries only new name) | nam_view.js:1969 |
| Librarian_HelixIRChanged | exe | notification with dictionary 'index' of the changed IR row | native_export_observer.js:226 |
| Librarian_HelixIRDeleted | exe | notification with 'index' | native_export_observer.js:226 |
| Librarian_HelixIRRenamed | exe | notification with 'index' | native_export_observer.js:226 |
| Looper | exe | last stock category row in the category column (divider placed after it) | tone_view.js:3515 |
| lowerBound | exe | HelixControls.json format range key | pane_controls.js:32 |
| maximumValue | exe | HelixControls.json display rule key: display range high | pane_controls.js:28 |
| minimumValue | exe | HelixControls.json display rule key: display range low | pane_controls.js:27, pane_controls.js:28 |
| Model | exe | label text of the IR-select parameter row | nam_view.js:529, nam_view.js:1593 |
| NAM A2 Lite | - | NAM block row label in the model column (tiles[0].block) | tone_view.js:38, tone_view.js:1403 |
| NAM Amp, NAM Amp + cab, NAM Cab, NAM Pedal, NAM Other | - | the project's NAM category names in the category list | tone_view.js:85 |
| NAM Pedal, NAM Lite 16, NAM Lite 14 | - | model list row labels of those blocks; 'NAM Pedal' is also the category listing every NAM block | tone_view.js:4889, tone_view.js:4968 |
| NAMCAP_<id>.png | - | capture picture file name looked up in HX Edit's image cache (res/icons_models, added by the build) | tone_view.js:1130, tone_view.js:1141 |
| New Preset | exe | name of an empty preset place | workbench_layout.js:596, workbench_layout.js:599 |
| onDevice | exe | Device_SettingChanged dictionary key | native_export_observer.js:304 |
| outputA | exe | output block group of a DSP | tone_view.js:3743, tone_view.js:3752, tone_view.js:3911 |
| pan | exe | output block Pan | tone_view.js:3735 |
| Polarity | exe | example switch parameter | target_binding.js:76 |
| powercab0 / powercab1 / powercabdual | - | global group node names | nam_view.js:122 |
| resetAll | exe | Device_SettingChanged dictionary key (optional) | native_export_observer.js:304 |
| result | exe | export result dictionary key | native_export_observer.js:303 |
| Roboto | exe | font HX Edit draws the Model value in (12 px) | nam_view.js:487, nam_view.js:497 |
| RouteTo | - | Split A/B parameter | workbench_layout.js:100 |
| setting | exe | Device_SettingChanged dictionary key: setting name | native_export_observer.js:304 |
| slot0 / meta.name / device / device_version / schema / version / data / favorite | - | keys of the L6ModelFavorite JSON written for a drag | tone_view.js:2339, tone_view.js:2340 |
| snapshot0..snapshot7 | - | preset snapshot groups (dsp -1) | target_binding.js:230, target_binding.js:394 |
| snapshot<i> (0-7) | - | snapshot property group | tone_view.js:3881, tone_view.js:3884 |
| snapshot<n> | - | global group node names snapshot0.. | nam_view.js:144 |
| split | exe | split item name (dsp group) | target_binding.js:594, target_binding.js:615 |
| sync_note | - | HelixControls.json control whose format lists the tempo-synced note names | pane_controls.js:58 |
| Threshold | - | Split dynamic parameter | workbench_layout.js:102 |
| UILockout | exe | setting name: local UI lock set true then false by the export worker | native_export_observer.js:212, native_export_observer.js:216 |
| unitsMultiplier | exe | HelixControls.json format range key | pane_controls.js:33 |
| upperBound | exe | HelixControls.json format range key | pane_controls.js:32 |
| value | exe | Device_SettingChanged dictionary key | native_export_observer.js:304 |
| variax | exe | global group node name | nam_view.js:122 |

## Things the readers of the scripts noticed

- tone_view.js: Event fourcc values are given as the comments write them (sbl!, cva!...). For events the comments read the 4 bytes least-significant first (0x216c6273 MSB-first is '!lbs'); widget ids (0x50525657 PRVW) are read MSB first. The two conventions differ.
- tone_view.js: Row label is read directly from the row pointer (row.readUtf8String()), so the label text sits at row+0.
- tone_view.js: PRVW: comment says editView.xml puts it beside the model selector; the file does not say whether it is stock or added by patched resources.
- tone_view.js: Drop delegate D: comment at 1471 says 'D (controller + 0x34)', while elsewhere controller+0x34 is called the editor (lockKey, undoPosition). In code D is the 'this' (ecx) of 0x413d70/0x412560, never read from controller+0x34.
- tone_view.js: Drop delegate chosen zone: comment says at D+0x34 (mode D+0x48, row D+0x4c, col D+0x50); code reads the chosen zone's object at D+0x44. If the record were at D+0x34 the obj (+0x10) would be at D+0x44, consistent with the record layout.
- tone_view.js: ModelObj symbol: l6text(model+0x24) and modelSymbol (rep at model+0x28) read the same String {vtable, rep} at +0x24; l6text reads the characters with readCString, modelSymbol with the rep length.
- tone_view.js: Window +0x78 focused widget is known from the guard bytes of 0x38ad60 (mov eax,[ecx+0x78]; ret), not read directly.
- tone_view.js: File length: the task said about 5400 lines; the file has 5382 lines (PowerShell Measure-Object reported 5250, it skips blank lines). All 5382 were read.
- tone_view.js: Editor vtable slot +0xdc (0x51aaf0) is used two ways: as an identity check that the controller's editor is live (controllerReady, line 499, 3608) and called as Undo one step (restore 4416, rollBack 5080).
- tone_view.js: ModelObj+0x30: the comment at 1154 calls [[model+0x30]+0x14] 'the category'; the probe (3403-3408) treats [model+0x30] as the subcategory (side) with its id at +0xc, its category at +0x14. Listed under 'catalog subcategory (side)'.
- tone_view.js: ModelObj picture: +0x18 is the picture file L6String (comment 2977); code at 2374 reads +0x1c as 'its picture's file name' rep directly, i.e. the rep of that same L6String.
- tone_view.js: Variant types: the comment at 3714 lists 4 s32, 9 empty, 0xa L6String*, 0xb bool; the code also writes type 8 (float) and type 1 (controller number) and reads type 0 as s8 and type 1 as u8.
- tone_view.js: Graphics colour bytes are written B, G, R, A (comment 3331) while item/list colours are described as R, G, B, A (2541, 3115).
- tone_view.js: 0x24 'device command' (3206) is named only in a comment; whether it is a device protocol command number is not further stated.
- tone_view.js: Menu command 0x1b: the code does not name it; its meaning comes from the refusal message text (saving a preset).
- other scripts: nam_view.js: Model catalog: comment (line 1963) says favorites at catalog +0x30; code reads data/first/end at +0x38/+0x40/+0x44.
- other scripts: nam_view.js: irController+0x270 is called the IR 'manager' in discoverySnapshot (busy byte +0x40, device +0x44) and the 'librarian' in clearSlot/clearSlotsChecked (passed to clear 0x3da2b0).
- other scripts: nam_view.js: Event four-character names in comments read the 32-bit value least-significant byte first (0x21617663 -> 'cva!'); widget ids read most-significant first (0x6e6c7374 -> 'nlst'). Events here record both.
- other scripts: nam_view.js: getIrRow and AUDITION_SLOT are used but not defined in nam_view.js (defined in another file).
- other scripts: target_binding.js: vtable slot +0x80 is described in comments as '+0x7c with flags 0'; code always calls +0x7c with explicit flags.
- other scripts: setlists.js: SETLIST_DEVICE_LAST/COUNT give special values for 0x210005/0x210006/0x21000b; the file does not name these devices.
- other scripts: focus_view.js: Chain-probe comment (line 469) calls vtable +0x84 and +0x88 'readers that run all the time'; target_binding uses +0x88 as the typed read (0x504f50); +0x84 is not used elsewhere.
- other scripts: nam_import.js: getIrRow (row by index, routine 0x380610) and AUDITION_SLOT = 128 are defined here and used by nam_view.js.
- other scripts: dsp_meter.js: menu_dark.js and window_keep.js depend only on Windows APIs and HX Edit code addresses (no HX Edit object fields, events, widget ids or command numbers); their colours are the project's own.
- other scripts: dsp_meter.js: menu_row.js: only HX Edit dependency besides code addresses is menu command 32779 (Save Preset) named in a comment.
- other scripts: native_export_observer.js: IR manager +0x40: nam_view.js calls it a busy byte (storage unavailable/busy); native_export_observer.js reads it as 'cancelled'.
- other scripts: native_export_observer.js: Notification handler 0x20c3f0 receives the notification name as a bare L6String in args[0] and the dictionary Variant in args[1]; nam_view's 0x218a00 handler instead reads args[0]+4 -> data -> +0x10 name.
- other scripts: pane_controls.js: automatic_slot_discovery.js, library_slot_state.js and nam_sidebar.js hold no HX Edit offsets, vtable slots, events or widget ids; their only HX Edit-side numbers are device id 0x210001 and slot limits 1-127/128.
- other scripts: floor_packs.js: floor_packs.js is page UI (Art packs tab); it has no HX Edit object fields, vtable slots, events, widget ids or command numbers.
- other scripts: python: floor_store.py and floor_memory.py: grep found no HX Edit/device command numbers or device ids.
- other scripts: python: floor_capture.py / nam_inventory.py float signature words (0x3F000000, 0xBF000000, 0x40400000, 0x3FE9E000, 0x3F1CC000) describe the project's NAM-in-IR payload format, not HX Edit: not listed as commands.
- other scripts: python: Device ids 0x210005/0x210006 are HX Effects/HX Stomp per nam_inventory.py; setlists.js gives them last-preset 0x7f/0x7d and 1 setlist without naming them.

## macOS scripts (not checked)

`nam_macos.js` and `tone_macos.js` are for the macOS build of HX Edit, another executable that is not on
this PC. Their addresses are listed as written; nothing checks them.

| Address | File | Line of code |
|---|---|---|
| `0x511fc8` | nam_macos.js:24 | `const find = native(0x511fc8, 'pointer', ['uint', 'bool']);` |
| `0x511fb0` | nam_macos.js:25 | `const getID = native(0x511fb0, 'uint');` |
| `0x511fbc` | nam_macos.js:26 | `const setID = native(0x511fbc, 'void', ['uint']);` |
| `0x515168` | nam_macos.js:27 | `const show = native(0x515168, 'void', ['bool', 'bool']);` |
| `0x514ddc` | nam_macos.js:28 | `const enable = native(0x514ddc, 'void', ['bool', 'bool']);` |
| `0x513644` | nam_macos.js:29 | `const redraw = native(0x513644, 'void');` |
| `0x512178` | nam_macos.js:30 | `const parent = native(0x512178, 'pointer');` |
| `0x5128d0` | nam_macos.js:31 | `const visible = native(0x5128d0, 'bool', ['bool']);` |
| `0x514734` | nam_macos.js:32 | `const getValue = native(0x514734, 'int');` |
| `0x51470c` | nam_macos.js:33 | `const setValue = native(0x51470c, 'void', ['int', 'bool', 'bool']);` |
| `0x499f04` | nam_macos.js:34 | `const setText = native(0x499f04, 'void', ['pointer', 'bool']);` |
| `0x49a13c` | nam_macos.js:35 | `const getText = native(0x49a13c, 'pointer');` |
| `0x271ef4` | nam_macos.js:36 | `const getItem = native(0x271ef4, 'pointer', ['uint']);` |
| `0x272a4c` | nam_macos.js:37 | `const selected = native(0x272a4c, 'pointer');` |
| `0x2725ec` | nam_macos.js:38 | `const clearSelection = native(0x2725ec, 'void', ['bool', 'bool']);` |
| `0x272cc0` | nam_macos.js:39 | `const selectItem = native(0x272cc0, 'bool', ['bool', 'int', 'bool', 'bool']);` |
| `0x2725c4` | nam_macos.js:40 | `const singleSelection = native(0x2725c4, 'void', ['int', 'bool', 'bool']);` |
| `0x272174` | nam_macos.js:41 | `const clearItems = native(0x272174, 'void', ['bool']);` |
| `0x271af8` | nam_macos.js:42 | `const appendItem = native(0x271af8, 'void', ['int', 'pointer', 'pointer', 'uint', 'int', 'pointer', 'uint', 'b` |
| `0x387f68` | nam_macos.js:43 | `const setupMenu = native(0x387f68, 'void');` |
| `0x5ae3a4` | nam_macos.js:44 | `const displayType = native(0x5ae3a4, 'pointer');` |
| `0x38b2a4` | nam_macos.js:45 | `const modelNotify = native(0x38b2a4, 'void', ['uint', 'pointer', 'pointer']);` |
| `0x775aa4` | nam_macos.js:46 | `const selectIR = native(0x775aa4, 'void');` |
| `0x776950` | nam_macos.js:47 | `const copyIR = native(0x776950, 'void');` |
| `0x776a5c` | nam_macos.js:48 | `const pasteIR = native(0x776a5c, 'void', ['pointer', 'int']);` |
| `0x775b20` | nam_macos.js:49 | `const chooseIR = native(0x775b20, 'void');` |
| `0x775fb4` | nam_macos.js:50 | `const exportIR = native(0x775fb4, 'void');` |
| `0x7774d0` | nam_macos.js:51 | `const clearIR = native(0x7774d0, 'void');` |
| `0x1baac` | nam_macos.js:52 | `const assignString = native(0x1baac, 'pointer', ['pointer']);` |
| `0x66421c` | nam_macos.js:54 | `const importTone = native(0x66421c, 'void', ['uint', 'pointer']);` |
| `0x663080` | nam_macos.js:55 | `const clearTone = native(0x663080, 'void', ['pointer']);` |
| `0x7a4928` | nam_macos.js:202 | `hook(0x7a4928, {` |
| `0x51474c` | nam_macos.js:211 | `hook(0x51474c, {` |
| `0x419328` | nam_macos.js:212 | `onEnter() { this.binding = this.returnAddress.equals(at(0x419328)) && getID(this.context.x0) === id('lbtb'); }` |
| `0x6a0fa4` | nam_macos.js:225 | `hook(0x6a0fa4, {` |
| `0x646db8` | nam_macos.js:242 | `hook(0x646db8, {` |
| `0x774b54` | nam_macos.js:245 | `hook(0x774b54, {` |
| `0x64722c` | nam_macos.js:255 | `hook(0x64722c, {` |
| `0x4195bc` | nam_macos.js:260 | `hook(0x4195bc, {` |
| `0x518834` | nam_macos.js:270 | `hook(0x518834, {` |
| `0x77c1e4` | nam_macos.js:282 | `hook(0x77c1e4, {` |
| `0x77867c` | nam_macos.js:286 | `hook(0x77867c, {` |
| `0x7748d0` | nam_macos.js:295 | `hook(0x7748d0, { onLeave() { refreshButtons(); } });` |
| `0x557010` | nam_macos.js:298 | `const insertMenu = native(0x557010, 'pointer', ['int', 'pointer', 'int', 'pointer', 'uint']);` |
| `0x387f68` | nam_macos.js:299 | `hook(0x387f68, {` |
| `0x557010` | nam_macos.js:315 | `Interceptor.replace(at(0x557010), new NativeCallback(function (menu, index, text, item, data, flags) {` |
| `0x38729c` | nam_macos.js:326 | `hook(0x38729c, {` |
| `0x38b570` | nam_macos.js:329 | `hook(0x38b570, {` |
| `0x276dec` | nam_macos.js:344 | `hook(0x276dec, {` |
| `0x775dec` | nam_macos.js:346 | `if (!this.returnAddress.equals(at(0x775dec))) return;` |
| `0x780148` | nam_macos.js:354 | `hook(0x780148, {` |
| `0x77dc4c` | nam_macos.js:359 | `const importIR = native(0x77dc4c, 'void', ['pointer', 'int']);` |
| `0x77dc4c` | nam_macos.js:360 | `Interceptor.replace(at(0x77dc4c), new NativeCallback(function (instance, batch, first) {` |
| `0xa7c650` | nam_macos.js:434 | `string.writePointer(at(0xa7c650));` |
| `0xa7c8d8` | nam_macos.js:438 | `importTone(librarian, slot - 1, singleItemArray(0xa7c8d8, string));` |
| `0xa82310` | nam_macos.js:455 | `clearTone(transfer.worker, singleItemArray(0xa82310, index));` |
| `0x511fc8` | tone_macos.js:33 | `const find = method(0x511fc8, 'pointer', ['uint', 'bool']);` |
| `0x512178` | tone_macos.js:34 | `const parent = method(0x512178, 'pointer');` |
| `0x5141ec` | tone_macos.js:35 | `const getRect = method(0x5141ec, 'pointer');` |
| `0x5128d0` | tone_macos.js:36 | `const visible = method(0x5128d0, 'bool', ['bool']);` |
| `0x271ef4` | tone_macos.js:37 | `const getItem = method(0x271ef4, 'pointer', ['uint']);` |
| `0x2722a4` | tone_macos.js:38 | `const getCount = method(0x2722a4, 'uint');` |
| `0x272a4c` | tone_macos.js:39 | `const selected = method(0x272a4c, 'pointer');` |
| `0x2725ec` | tone_macos.js:40 | `const clearSelection = method(0x2725ec, 'void', ['bool', 'bool']);` |
| `0x271af8` | tone_macos.js:41 | `const append = method(0x271af8, 'void', ['int', 'pointer', 'pointer', 'uint', 'int', 'pointer', 'uint', 'bool'` |
| `0x6c38c0` | tone_macos.js:42 | `const chooseModel = method(0x6c38c0, 'void', ['pointer']);` |
| `0x234e08` | tone_macos.js:43 | `const undo = method(0x234e08, 'int');` |
| `0x6c0dac` | tone_macos.js:44 | `const modelEvent = method(0x6c0dac, 'void', ['uint', 'pointer', 'pointer', 'pointer']);` |
| `0x50525657` | tone_macos.js:78 | `const panel = find(item, 0x50525657, 1);` |
| `0x6c3220` | tone_macos.js:101 | `Interceptor.attach(at(0x6c3220), {` |
| `0x6c0dac` | tone_macos.js:106 | `Interceptor.replace(at(0x6c0dac), new NativeCallback(function (controller, event, sender, data, flags) {` |
| `0x216c6273` | tone_macos.js:107 | `if (event !== 0x216c6273 \|\| sender.isNull() \|\| !sender.equals(modelList(controller))) {` |
| `0x216c6273` | tone_macos.js:109 | `if (event === 0x216c6273 \|\| event === 0x21617663) ensureEntry(controller);` |
| `0x21617663` | tone_macos.js:109 | `if (event === 0x216c6273 \|\| event === 0x21617663) ensureEntry(controller);` |
| `0xa8c978` | tone_macos.js:122 | `if (editor.isNull() \|\| !editor.readPointer().equals(at(0xa8c978)) \|\|` |
| `0x6c0d54` | tone_macos.js:134 | `Interceptor.attach(at(0x6c0d54), {` |
| `0x6bd424` | tone_macos.js:142 | `Interceptor.attach(at(0x6bd424), {` |
| `0x23e350` | tone_macos.js:169 | `const savePreset = method(0x23e350, 'int', ['pointer']);` |
| `0x23e350` | tone_macos.js:170 | `Interceptor.replace(at(0x23e350), new NativeCallback(function (editor, destination) {` |

