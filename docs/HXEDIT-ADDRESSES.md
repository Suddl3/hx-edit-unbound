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
| `0x1a1b30` | Variant::destroy | Destroys a Variant (the 16-byte typed value the editor reads and writes). | target_binding.js (call/guard) | high | called directly; bytes `568bf18b0683c0f6` |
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
| `0x291b20` | undoHistoryClear | Editor history clear (comment only). | workbench_layout.js (comment) | medium | called directly; bytes `558bec6aff682dcb` |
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
| `0x412560` | HXSignalFlowViewController::onEvent | Signal-flow controller event handler (vtable slot 1). | tone_view.js (hook/guard) | high | slot +0x4 of `HXSignalFlowViewController`; bytes `558bec6aff687ca7` |
| `0x413a90` | HXSignalFlowViewController::dragLeave | Signal-flow controller drag leave (vtable slot 3). | tone_view.js (hook/guard) | high | slot +0xc of `HXSignalFlowViewController`; bytes `558bec6aff68b5a7` |
| `0x413d70` | HXSignalFlowViewController::dragOver | Signal-flow controller drag over (vtable slot 2). | tone_view.js (hook/guard) | high | slot +0x8 of `HXSignalFlowViewController`; bytes `558bec6aff6855a8` |
| `0x422b10` | HXWidgetFactory::create | Widget factory: makes the class for an XML widget by its id (vtable slot 17). | nam_view.js (hook) | high | slot +0x44 of `HXWidgetFactory`; bytes `558bec6aff687bc0` |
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
| `0x5123c0` | HelixEditorLibrarian::moveBlock | Editor: move a block (vtable +0xa0). | focus_view.js (ref), target_binding.js (call) | high | slot +0xa0 of `HelixEditorLibrarian`; bytes `558bec6aff684828` |
| `0x513620` | HelixEditorLibrarian::paste | Editor: paste a store at a cell (vtable +0xc4). | focus_view.js (ref), target_binding.js (call), tone_view.js (hook/guard) | high | slot +0xc4 of `HelixEditorLibrarian`; bytes `558bec6aff688d29` |
| `0x514bb0` | HelixEditorLibrarian::redo | Editor: redo (vtable +0xe0). | target_binding.js (call) | high | slot +0xe0 of `HelixEditorLibrarian`; bytes `5181c170020000e8` |
| `0x514bc0` | HelixEditorLibrarian::removeBlock | Editor: remove a block (vtable +0xb0). | focus_view.js (ref), target_binding.js (call) | high | slot +0xb0 of `HelixEditorLibrarian`; bytes `558bec6aff68852b` |
| `0x5159b0` | HelixEditorLibrarian::savePreset | Editor: store the edit buffer at a preset address (vtable +0x118). | tone_view.js (ref) | high | slot +0x118 of `HelixEditorLibrarian`; bytes `558bec6aff68e52c` |
| `0x5178c0` | HelixEditorLibrarian::writeValue | Editor: write a value (dsp, group, key, Variant, flags) (vtable +0x7c). | focus_view.js (ref), target_binding.js (call/class-check/guard), tone_view.js (ref) | high | slot +0x7c of `HelixEditorLibrarian`; bytes `558bec6aff686630` |
| `0x51aaf0` | HelixEditorLibrarian::undo | Editor: undo (vtable +0xdc). | target_binding.js (call/class-check), tone_view.js (class-check) | high | slot +0xdc of `HelixEditorLibrarian`; bytes `5181c170020000e8` |
| `0x54fac0` | blockTypeFromCategory | Derives a block's "@type" from the model definition's category (comment in nam_catalog.py). | nam_catalog.py (comment) | medium | called directly; bytes `558bec8b450883f8` |
| `0x5b4200` | menuFindCommand | Searches a native menu for a command id (menu, id). | menu_row.js (hook/guard) | high | called directly; bytes `558bec83ec305356` |
| `0x5b4740` | menuCommandHandler | The window's command handler (comment only). | menu_row.js (comment) | medium | called directly; bytes `558bec518b4510b9` |
| `0x60ccc0` | showWindowHelper | Framework helper (hwnd, show, activate) that shows a window. | window_keep.js (hook/guard) | high | called directly; bytes `558bec568b750885` |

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
| `0x8b42ac` | L6Array<L6String>::vtable | Class table of an array of strings. | nam_view.js (ref) | high | class name `?$L6Array@VL6String@@@@` |
| `0x8bb0dc` | L6Array<int>::vtable | Class table of an array of ints; written into arrays we build. | nam_view.js (class-check/ref) | high | class name `?$L6Array@I@@` |
| `0x8c35a0` | HXCustomTab::vtable | Class table of a library tab. | nam_view.js (class-check) | high | class name `HXCustomTab` |
| `0x8d948c` | HXModelSelectViewController::vtable | Class table of the block picker controller. | nam_view.js (class-check), target_binding.js (class-check) | high | class name `HXModelSelectViewController` |
| `0x8e0b24` | HXPresetViewController::vtable | Class table of the Presets list controller. | setlists.js (ref) | high | class name `HXPresetViewController` |
| `0x8e942c` | HXSliderParamView::vtable | Class table of a parameter slider row. | target_binding.js (class-check) | high | class name `HXSliderParamView` |
| `0x915358` | XGRadioWidget::vtable | Class table of a radio group. | nam_view.js (class-check) | high | class name `XGRadioWidget` |
| `0x9176e8` | XGTextMenuWidget::vtable | Class table of a text menu button (the Guitar / Bass menu). | tone_view.js (class-check) | high | class name `XGTextMenuWidget` |
| `0x919304` | HXModelCatalog::FavoriteObj::vtable | Class table of a favorite record. | nam_view.js (class-check), tone_view.js (ref) | high | class name `HXModelCatalog::FavoriteObj` |
| `0x91ebb4` | HXLibrarianListBox::vtable | Class table of the Librarian lists (presets, IRs, NAM). | nam_view.js (comment), tone_view.js (ref) | high | class name `HXLibrarianListBox` |
| `0x91fcd0` | HXModelBrowserListBox::vtable | Class table of the block picker lists. | tone_view.js (class-check/ref) | high | class name `HXModelBrowserListBox` |
| `0x924324` | HXSFVItem::vtable | Class table of a chain block widget. | tone_view.js (hook) | high | class name `HXSFVItem` |
| `0x92dc4c` | L6Mutex::vtable | Class table of a mutex. | nam_view.js (class-check) | high | class name `L6Mutex` |
| `0x962930` | HelixEditBufferContext::vtable | Class table of the device object the DSP meter reads. | dsp_meter.js (ref) | high | class name `HelixEditBufferContext` |
| `0x963dfc` | HelixEditorLibrarian::vtable | Class table of the editor (read / write / add / move / undo). | focus_view.js (ref), nam_view.js (ref), target_binding.js (class-check), tone_view.js (ref) | high | class name `HelixEditorLibrarian` |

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

