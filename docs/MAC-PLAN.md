# HX Edit Unbound on macOS: plan

Branch `mac-support`, started 2026-12-05 from `main` at `56f6a75`. Target: Apple Silicon, macOS 11+, HX Edit 3.82 for
Mac, Helix Floor on HX Unbound Floor firmware. Intel Macs are out of scope (the Windows build itself targets 32-bit
HX Edit; one Mac architecture is enough to start).

## What we start from

| | Windows (today's product) | macOS (in the repo, from the hx-edit-nam fork) |
|---|---|---|
| HX Edit binary | `HX Edit.exe` 3.82, **32-bit x86, no symbols**, SHA-256 `f7faac49…` | `HX Edit` 3.82, universal, we use **arm64**, SHA-256 `92d22d28…` (matches this Mac's install) |
| How hooks find code | ~300 hard-coded RVAs found by static study, byte guards | 53 hard-coded offsets in `nam_macos.js`, 17 in `tone_macos.js` |
| Hook scripts | ~15,000 lines (`nam_view`, `tone_view`, `target_binding`, `focus_view`, `setlists`, …) | ~830 lines: NAM import and TONE3000 only |
| Panes | WebView2 in separate C# processes placed over HX Edit's window (`focus_view.cs`, `tone_browser.cs`, `NamLibrary.cs`) | One in-process WKWebView dylib (`tone_browser_macos.m`) |
| Launcher | `start-hx-edit-nam.pyw` (1,100 lines) | `start-hx-edit-nam-macos.py` (229 lines) |
| Tests | 1,150 Python tests, CI on `windows-latest` | On this Mac: **1,101 pass, 2 fail, 49 skip** (fails: `.pyw` launcher can't be imported off Windows; skips: missing pinned fixtures, sibling checkouts, a Windows mutex) |

**The finding that shapes the plan:** the Mac binary keeps its C++ symbol table — about 43,000 named functions, e.g.
`XGWidget::FindChild(unsigned int, bool) const`, `HelixEditBufferContext::getDspLoad(int)`,
`L6App::handleMenuCommand(int)`. Every offset in `nam_macos.js` checked so far is the start of a named function.
So on Mac, hooks can be **resolved by name at launch** instead of by address. That makes the port mostly a matter of
mapping each Windows hook to the Mac function with the same role (found by name, not by disassembly), and it means a
new HX Edit release should not move most Mac hooks.

What still needs care:
- **Pointer size.** Windows hooks read 32-bit structures (`thiscall`, 4-byte pointers). On arm64 every struct offset
  the scripts read (`L6String`, lists, widget fields) must be re-derived. This is the real work, and it only shows
  itself at runtime.
- **UI threading.** Windows calls are queued onto HX Edit's UI thread via its message loop; on Mac they go to the AppKit
  main thread (the existing Mac scripts already do this).
- **Frida on macOS 27.** Frida 17.5.2 is pinned. It must attach to the re-signed HX Edit on this macOS before
  anything else is worth doing (phase 0).

## Approach

1. **One logic, two native layers.** Keep the feature logic (state machines, slot evidence, plans, pages) shared, and put
   every native call behind an adapter object: `native_win.js` (today's RVAs and guards, unchanged behaviour) and
   `native_mac.js` (names resolved at launch). Some files already work this way (`automatic_slot_discovery.js`:
   "Native calls belong to the UI-thread adapter"). Without this, each Windows feature has to be re-ported by hand and
   the Mac build falls behind within days.
2. **Same pages.** `workbench.html`, `focus_view.html`, `library_card.html`, `tone_card.html` and their scripts run
   unchanged; only the host differs (WebView2 process on Windows, WKWebView inside HX Edit on Mac).
3. **Mac doesn't copy Windows-only work-arounds.** The Mac menu bar is global, so `menu_row.js`, `menu_dark.js` and the
   title-bar work in `window_frame.py` have no Mac counterpart.
4. **Evidence per feature.** Each phase ends with a live check on the Floor, logged in `FLOOR-WORKFLOW.md`'s style
   (date, macOS, HX Edit build, firmware build, what ran, what didn't). Offline tests are not a pass.
5. **Shared code stays shared; changing it is a deliberate step** (decision 2026-12-08, from slice 6-2 on). The view,
   the import gate, the slot check and the pages stay one copy for both platforms. Mac-only work goes into Mac-only
   files (`*_macos*`, `*-macos*`, `native_mac.js`). A change to a file Windows runs is welcome when it is the right
   place, but it is its own commit, saying what it changes for Windows. `tests/test_windows_untouched.py` pins those files
   by SHA-256 (`tests/fixtures/windows-files.sha256`) so none changes unnoticed; refresh with
   `python tests/test_windows_untouched.py --update`. The shared changes made before this (21 files and `native_win.js`)
   are on branch `mac-groundwork` as their own PR for the maintainers, so the Mac PR itself touches only Mac files.

## Phases

Estimates are agent working time plus the owner's Floor sessions, which set the pace.

### 0. Groundwork (1–2 days, 1 Floor session)
- Fork to the owner's account and open a draft PR early, so the maintainers see the direction (needs the owner's OK).
- Run today's Mac build (`build-macos.py`) on this Mac: confirm Frida attaches to re-signed HX Edit 3.82 on macOS 27,
  the NAM import and TONE3000 audition work on the Floor. The owner ran hx-edit-nam v0.3.0 here on 2026-11-11.
- `native_mac.js`: a symbol resolver (`sym('XGWidget::FindChild(unsigned int, bool) const')`), cached per binary
  hash, failing loudly with the names it could not find. Convert `nam_macos.js` and `tone_macos.js` to names; a test
  asserts every name exists in a symbol list checked into `tests/fixtures/` (generated from `nm`, no binary bytes).
- Tests: make the two launcher tests import the launcher on any OS; add a `macos-latest` job to CI.

**Status, 2026-12-05** (macOS 27.0.1, HX Edit 3.82 arm64 `92d22d28…`):
- Done: the Mac build ran from `main`, once it bundled every module the launcher imports (`build-macos.py` named a fixed
  list, and the shared code had since started importing 14 more modules: the app failed with
  `No module named 'nam_light'`). Frida 17.5.2 attaches to the re-signed HX Edit and both Mac scripts load with no error.
- Done: `native_mac.js` resolves every Mac hook by name (63 references; each checked against its old address, no
  mismatch); `tests/test_native_mac.py` and the symbol list in `tests/fixtures/`; the launcher tests load the `.pyw` on
  any OS; CI runs on `macos-latest` too. Full suite on this Mac: 1,109 passed, 49 skipped, none failed.
- Still to do: see CI pass on GitHub.

**Floor test, 2026-12-06** (Helix Floor on the owner's NAM build, macOS 27.0.1, HX Edit 3.82 arm64; the build traced with
`HX_UNBOUND_MAC_TRACE=1`):

| Test | Steps | Result |
|---|---|---|
| A. Floor on before launch | Launch, presets show, click IRs, NAM, Favorites, Presets | **Pass** (after fix 1) |
| B. Floor on after launch | Launch with the Floor off, switch it on, presets show, click each tab | **Pass** (after fix 2) |
| C. TONE3000 audition | Empty block, Amp > NAM > TONE3000, catalogue opens signed in, Select Tone | Loads and plays; then stuck (below) |
| C2. TONE3000 audition | As C, then Close, check User IR 128, reopen, click TONE3000 with the pane open | **Pass** (after fix 3) |

- **Fix 1, the cause of the stuck tabs.** The gadget config had no `on_load`, and HX Edit was not held while the hooks
  loaded: it could build its library first, the NAM script never saw it, and with four tabs the script is what swaps
  the panels, so none swapped (traced: tab radio at IRs, Presets panel still shown, `library=0x0`). Whether the tabs
  worked was a race, which is why the Floor's connect timing looked like the cause. Now `'on_load': 'wait'`.
- **Fix 2.** Started without a device, HX Edit can build the library without passing the constructor the script hooks.
  A tab switch on a panel holding the NAM view now adopts it (`adoptLibrary`).
- The earlier "Clear User IR 128" refusal came with fix 1's bug (the script could not read the IR list); slot 128 was
  empty.
- **Fix 3, TONE3000.** After Select Tone the pane seemed to close, the audition kept User IR 128, and TONE3000 then
  opened on no block. The pane had not closed: HX Edit draws its panels as layers added straight to its content view's
  layer, and the NAM panel it built when Select Tone inserted the block went on top of the pane (read from the running
  editor: the pane's view was shown, on top of the subviews, and under a `CAScrollLayer` at the same place). The session
  went on unseen, so nothing ended the audition, and the script ignored TONE3000 clicks while a session lived. Now the
  pane's layer sits above HX Edit's (`zPosition`), a click while a pane is open brings it forward (as on Windows), and
  `toneAbandon` lets a session the launcher has given up on go. C2: the pane stays with the tone's card; Close puts the
  block back and empties User IR 128; TONE3000 opens again.
- Closing a pane long after its audition began (the stuck one from C, after other edits) refused to undo and said
  "Check User IR 128": the safe answer when the undo history no longer matches. The slot was cleared by hand.
- Not HX Edit: after the Floor is switched on, this Mac sees it on USB only once the cable is replugged (three times
  in a row, through a USB hub).

### 1. Launcher and library (3–5 days, 1–2 sessions)
- One launcher with a platform layer: settings in `~/Library/Application Support/HX Edit Unbound`, single launch with a
  lock file, the firmware question, startup notices, `trace.log`.
- Port the NAM library and Floor slots (`nam_view.js` with `library_slot_state.js`, `automatic_slot_discovery.js`,
  `native_export_observer.js`, `nam_import.js`): the Captures tab, Use on Floor, slot read-back, versions' slot rules.
- Library page in a WKWebView pane (generalize `tone_browser_macos.m` into a `pane_host_macos.m` that any page can use).

**Phase 1 decisions and slices** (owner, 2026-12-06): the full split. `installNamView`'s native calls move behind
`native_win.js` (today's RVAs, Windows behaviour unchanged) and `native_mac.js`; the Windows tests that pin
`nam_view.js` by its text follow the code to its new place. Slices, each with tests and a local commit:
1. Launcher platform layer. 2. `native_win.js` split of `nam_view.js`. 3. Observer env and discovery waker per
platform. 4. `pane_host_macos.m`. 5. Mac adapter: Captures tab, slot read-back, Use on Floor (Floor session).
6. Library page in the pane, versions' slot rules (Floor session).

**Slice 1, 2026-12-06: done, offline.**
- `user_data.py`: the editor's own folder. Windows `%LOCALAPPDATA%\HX Edit NAM` as before; macOS
  `~/Library/Application Support/HX Edit Unbound` (the folder the Mac launcher already used). A set `LOCALAPPDATA` wins
  on any system, so tests stay in their temporary folder on a Mac too. Every module that worked the folder out itself
  now asks `user_data`.
- `launch_core.py`: what both launchers share: `trace.log`, the `startup` line, the firmware question. The `.pyw`
  imports them (its `trace` still writes to its own `TRACE`).
- macOS: the firmware question replaces the yes/no "Is NAM A2 Lite available?" gate (`nam_modes.ask` is a list
  chooser on macOS; Cancel keeps the last answer, as on Windows); asked after the single-launch lock. `--lt-nam` now
  skips the question and keeps the last answer. The answer is saved and traced but **not yet applied** to the Mac
  copy's catalog (phase 2: tiles and NAM blocks). A failed profile scan is a start-up notice (dialog beside HX Edit,
  logged), not a silent stderr line. Failures are traced.
- The `.app` writes the launcher's stdout and stderr to `~/Library/Logs/HX Edit Unbound/launcher.log` (the run before
  is kept as `launcher.previous.log`).
- Not in this slice: the Floor's own firmware answer (`floor_firmware.detect`, 0x4f) and the Workbench's notices; they
  come with the library page.
- Checked: suite 1,131 passed, 49 skipped; the Mac build bundles the new modules and imports them in its runtime; the
  chooser's AppleScript compiles. Not yet seen on screen: the chooser and the log file from a real `.app` start.

**Slice 2, 2026-12-06: done, offline (Windows checked by tests and Node replays only; no Windows run yet).**
- `installNamView` takes a `native` adapter (default `createNamViewNativeWin()`, `native_win.js`, loaded before
  `nam_view.js` by the `.pyw`). The view names roles only: `native.fn` (HX Edit functions), `native.attach` /
  `native.replace` (hook sites, `this.self` set from `ecx` or the first argument), `native.is` / `native.isA` (vtables
  and call sites), `native.guard` (byte guards), a few ABI-shaped operations, `native.layout` (struct offsets) and
  `native.ui` (the window system).
- 2a: functions, sites, kinds and guards by role. 2b: every struct offset behind `native.layout`
  (`createNamViewLayoutWin`, free of Frida globals, so replays load it). 2c: user32/gdi32 behind `native.ui`
  (`createNamViewWindowsUi`): `onEvent` for the three `DispatchMessageW` hooks (sidebar drag, right-click on a locked
  model, version-round work), `isMainWindow` / `editorRoot` / `activeEditorWindow` (the J4 cover rule kept: no owner),
  capture and resize cursor, `postClick`, `wake`, `repaintWindow`, `pixels`, `cursorIn`, `textWidth`, `alert`,
  `confirm`.
- Guards: `test_native_win.py` pins every Windows function, site, `self` register and vtable to the pre-split
  table (02a2303), checks the layout reads the same offsets and the preset reader the same tree, decodes a dispatched
  message through `onEvent`, and forbids addresses, registers, calling conventions, `.add(0x…)`,
  `Interceptor.attach`, `NativeFunction` and Win32 names inside `installNamView`. The sidebar capture probe now runs
  the hook over the real `createNamViewWindowsUi` with stand-ins for user32. Text pins of Windows facts moved to
  `native_win.js`.
- Left for later slices: `nam_import.js` (14 Windows-specific lines), `native_export_observer.js` (4) and
  `automatic_slot_discovery.js` (2) are slice 3 and 5 work (slice 3 below); `native_mac.js` has no view adapter yet (slice 5).
- Checked: suite 1,141 passed, 49 skipped.

**Slice 3, 2026-12-06: done, offline (Windows by tests and Node replays only; the Mac waker not yet run in HX Edit).**
- Fix to slice 2 first (87c73bc): `build-windows.py` did not ship `native_win.js`, so a packaged Windows build would
  have failed to install the library view. A test now checks that every script the launcher reads is in `APP_FILES`.
- `native_export_observer.js`: its three hooks read the IR manager as `this.self`, set by the platform's `attach`
  (Windows: `ecx`). The Windows API (entry points 0x3f5f40 / 0x3e2b60 / 0x20c3f0 and the x86 variant layouts it
  decodes) moved to `native_win.js` as `createNativeExportObserverApiWin`, the default; macOS will hand in its own.
- `automatic_slot_discovery.js`: how the check gets onto HX Edit's UI thread is a waker (`onWake(ready, woke, run)`,
  `canPost`, `post`), given as `options.waker`. Windows (`createSlotDiscoveryWakerWin`, `native_win.js`): the
  registered message posted to HX Edit's main window, as before. macOS (`createSlotDiscoveryWakerMac`,
  `native_mac.js`): `dispatch_async_f` on the main queue through libdispatch (Frida 17 has no ObjC bridge built in),
  one block queued at most.
- Hypothesis for the Floor session: the main queue drains during HX Edit's own modal loops (an IR-list drag), as the
  1 s re-post covers on Windows.
- Not in this slice: the Mac observer API (entry points by symbol and the arm64 variant layouts, re-derived) and the
  Mac view adapter: slice 5. `nam_import.js` is still Windows-only (14 lines); it goes with slice 5's Captures tab.
- Guards: `tests/test_platform_seams.py` (no register, address, Frida global or window system in the three shared
  files; Windows entry points unchanged and `self` is `ecx`; the Mac waker drives a discovery pass on the main queue,
  with no pile-up and no read while the view is down). The discovery and observer replays load `native_win.js`.
- Checked: suite 1,147 passed, 49 skipped.

**Slice 4, 2026-12-06: done, offline (run in a throwaway app, not yet in HX Edit).**
- `tone_browser_macos.m` is now `pane_host_macos.m` (built as `pane-host-macos.dylib`): one `HXPane` base for what
  every pane needs (HX Edit's content view, its top-left bounds, `zPosition` 1000 above HX Edit's panel layers: fix 3
  kept, events under the pane's session) and two kinds on it. `tone`: TONE3000 as before (same commands, events and
  entry points `hx_tone_browser`, `hx_tone_window`, `hx_nam_dispatch`). `page`: one local page through `hx_pane`
  with the contract of `focus_view.cs`: `hxpane://<host>/<file>` served from the folder each host name maps to
  (WebView2's virtual hosts), nothing outside it (`..` and symlinks refused); only that page as a document, no new
  window, download or other address; messages from the page JSON `{name, value}` up to 4096 bytes; messages to it
  wait (64 at most) until it has loaded; `window.chrome.webview` provided, so the Windows pages run unchanged.
- One pane per kind: opening TONE3000 never closes the library page, and the reverse.
- Checked: `tests/test_pane_host_macos.py` builds the real dylib and a probe app (`tests/pane_host_probe.m`), opens
  both kinds over an offscreen window that is never shown and drives a test page: messages both ways (queued before
  load, live after), the 4096-byte limit, refused traversal and symlink, navigation away cancelled, other sessions
  ignored, both layers at 1000, closing one kind leaves the other. The Mac build ships `pane-host-macos.dylib`.
  Suite 1,156 passed, 49 skipped.
- For slice 6: pages that build picture URLs (`focus_view.py` HOSTS, `https://<name>.focus.example/`) must use
  `hxpane://<name>/` on macOS. The `shown` event of `focus_view.cs` (first time visible) is not in the page pane yet.

**Slice 5, steps.** 5a roles by symbol (below). 5b `native.layout` for arm64: every struct offset the view reads,
re-derived from the Mac code (otool), each with the function and instruction it comes from. 5c the operations and
`native.ui` on macOS: the four unmapped roles below, `exportArguments` / `slotArray` / `arraySlots` (`L6Array` and
`L6String` on arm64; `L6String` has no named constructor here), `removeFavorites`, `tryLock`, `menuText`,
`numberRowsBySlot`, and the window layer (AppKit events, the pane host for the library page). 5d `nam_import.js` split.
5e the Mac launcher installs `nam_view.js` with the Mac adapter in place of `nam_macos.js`'s NAM tab. Then the Floor
session: Captures tab, slot read-back, Use on Floor.

**Slice 5a, 2026-12-06: done, offline (no Mac run of the view yet).**
- `native_mac.js` `createNamViewNativeMac()`: every role of `native_win.js` by Mac symbol, each labelled `name`,
  `disassembly` or `hypothesis`. Functions: 32 (3 hypotheses: `configureTab` = `HXCustomTab::setDetachedStyle`,
  `layoutTab` = `calculateDetachedRect`, `widgetOrigin` = `XGWidget::GetAbsPos`). Sites: 15 (4 hypotheses:
  `paramDetach`, `modelActivate`, `editorNotification`, `modelCatalog`). Kinds: 8 (1 hypothesis: `editBufferEditor`).
  The export observer's three entry points are `L6HelixLibrarianWorker::exportIRs` / `doExportIRs` and
  `HXIRViewController::HandleEdLibNotification`.
- Read from the Mac code, not names: `HXLibrarianViewController::setActiveTab` is inlined; `onUIEvent` calls
  `L6TabViewController::setActiveTab` directly, so the library-tab hook is there, passed on only when `self` is the
  library controller (other tab controllers share it). The IR-transfer request for the IR tab returns to
  `onUIEvent+0x3a0` (UI events 0x12-0x19). The library controller's deleting destructor calls the base's D2 directly
  (D1 is a 4-byte branch), so its destruction is hooked there with the same filter. `HXSliderParamView`'s D0 runs the
  destruction itself: both D0 and D1 are hooked; so does `HXLibrarianListBox`'s, the list's (`listDestroyed`: both,
  since slice 6-5's quit below). The library's tab radio is an `HXCustomTabGroup`
  (`CreateXGRadioWidget` stores that vtable).
- Same calling shapes as Windows: `this.self` (x0, or x1 for a site about its first argument), `args[i]` the call's
  arguments after its object, readable and writable. Replaced sites use their own arm64 signature (the view's are
  32-bit: a `void*` is an `'int'` there). `widgetOrigin` reads the `XGPoint` returned in x0.
- Unmapped, feature off on macOS until 5c: `radioBind` (the Mac limits the library to three tab controllers through
  `GetMaxVal`, as `nam_macos.js` does), `irRowColour` (the colour comes back in registers), `paramAttach`,
  `modelLayout`. `native.guard()` is false on macOS until each guarded feature has its arm64 operation.
- Guards: `tests/test_native_mac_view.py` (every Windows role mapped or listed as unmapped, a label on every entry,
  arm64 signatures for replaced sites, no Windows offset copied; Node replays of self, args, the library filter,
  two entry points, unmapped and unknown roles, replace, `widgetOrigin`, kinds). The 21 new symbols are in
  `tests/fixtures/hx-edit-3.82-macos-arm64.symbols` (from `nm`), checked by `test_native_mac.py`, which now scans
  `native_mac.js` too. Suite 1,169 passed, 49 skipped; the Mac build passes.

**Slice 5b, 2026-12-06: done, offline (no Mac run of the view yet).**
- `native_mac.js` `createNamViewLayoutMac()`: every member of `createNamViewLayoutWin` read again from the arm64 code
  (otool), none copied; `createNamViewNativeMac()` hands it out as `native.layout` (`complete` stays false until 5c).
  `bindingRadio` and `radioMaximum` are not on the Mac (`MAC_LAYOUT_UNUSED`): only the radioBind hook reads them, and
  radioBind is a 5c operation.
- `MAC_VIEW_LAYOUT_EVIDENCE`: 26 groups, 77 instructions, each as symbol+offset, the instruction and its 32-bit word.
  The main ones:
  - IR rows (`XGListBoxWidget::InsertItem`): text +0, slot +0x100, data +0x118 (an IR when set), flags +0x124.
  - `HXIRViewController`: list +0x70, librarian worker +0x4c8, clipboard +0x88 (slots: data +0x10, begin +0x1c,
    end +0x20).
  - `L6String`: rep +8 {length +4, text +0x10}. Library controller: root widget +0x20, IR controller +0xa8.
    `HXCustomTab` index +0x260.
  - Widget data block +0x68: id +0, rect +4..+0x10, parent +0x18, proxy +0x100, enabled byte +0x81. List box selection
    type +0x200.
  - Colours are stored R,G,B,A (the widget factory puts red in byte 0), so `listColourOrder` is a fixed [0,1,2].
  - `HXSliderParamView`: label +0xa0 (its text at label+0xa0), value children +0x1e0/+0x1e8/+0x1f0, display type: the
    format `updateMenuColor` picks ([+0x238]+0x20, else +0xc8), an `L6String` at format+8.
  - Edit buffer: editor `L6Mutex` +0x248, then `HelixEditBufferContext*` +0x228, whose `L6Mutex` +0x30 is held while
    `handleDeviceBlockClear` reads the `L6HelixPreset` at +0x60 (version 6 at +8, `L6EdLibPresetV5`).
  - Variant tree: `L6Variant` tag +0, value +8 (16 bytes); `L6Array` data +0x10, bounds +0x1c/+0x20; map root +8, node
    key +8, value +0x18, children +0x28/+0x30; `L6EdLibParamGroup` array at +8 (data +0x18, bounds +0x24/+0x28, 8-byte
    PARAM pointers, value at +0x10); preset global group +0x28, node dictionaries +0x78/+0x88/+0x98, their nodes key +8,
    group +0x18, children +0x68/+0x70.
  - Favorites: the selector's app (L6ViewController +0x18), its catalog +0x270 (`L6HelixEditApp::initialize`),
    favorites data +0x68, bounds +0x74/+0x78 (8-byte pointers); `FavoriteObj` index +8, name +0x10, model +0x20;
    `ModelObj` id +0x40.
- Three hypotheses (the field is read from the code; that it is the field Windows reads is matched by position only):
  `managerBusy` (the worker's dispatch-queue abort byte, worker +0x80, set by `abort()`; the Windows observer calls the
  byte before the device id "cancelled"), `notificationEditor` (+0x60: where `HXModelSelectViewController`,
  `HXParameterViewController` and `HXSnapshotsViewController` keep the editor; there is no shared base) and
  `presetHeader` (editor +0x260 is the `HelixEditorService`, its +0x60 the last incoming packet `handleInPacket`
  stores, length at +0x68).
- For 5c:
  - Edit-buffer notifications have no single Mac entry point like Windows 0x218a00: each view's `onUIEvent`
    unpacks "what" and calls its own `handleEdLibNotification`. 5a's `editorNotification` (`L6HelixEditApp`, the app
    as `self`) cannot feed `notificationEditor` or the `modelSelectController` check: it needs per-view sites or the
    app's editor through `getEdLib` (+0x190).
  - `L6Mutex::trylock()` exists (`pthread_mutex_trylock` on platform+0x10, recursive), so `tryLock` can call it.
  - `GetItemTextColor` returns its colour through x8, which is how `irRowColour` can be hooked.
  - `presetHeader` reads 128 bytes from a packet that may be shorter: check the length at +0x68 when the operation
    comes in.
- Guards: `tests/test_native_mac_layout.py`. Every Windows member is mapped or listed as unused. Every group carries a
  label and its instructions, and the hypotheses are exactly the three above. With the pinned HX Edit 3.82
  installed, every word is read from the binary (a changed word fails the test; checked by corrupting one). Node
  replays cover the accessors' offsets, `readPresetTree` on an arm64 edit buffer through `presetRoot` (locks in the
  editor's order, version check), the header, favorites, the clipboard, the notification index, the slider's label
  and display type, and the notification name. 33 new symbols are in the fixture (from `nm`).
- Checked: suite 1,180 passed, 49 skipped; the Mac build passes.

**Slice 5c-1, 2026-12-06: done, offline (no Mac run of the view yet).** The operations and the four unmapped roles.
- `native_mac.js`: `MAC_VIEW_OPERATION_EVIDENCE` (17 groups, 93 instructions, each symbol+offset, instruction, word) and
  `MAC_VIEW_VTABLE_EVIDENCE` (4 vtable entries); `createNamViewAbiMac()`, the arm64 shapes, free of Frida globals.
- Operations, each from the Mac code:
  - `tryLock` / `unlock`: `L6Mutex::trylock()` / `unlock()` on an object whose vtable is `L6Mutex`'s (recursive:
    `pthread_mutexattr_settype(2)` in its constructor). It goes on `held` only when taken.
  - `L6Array` header: vtable, growth +8, data +0x10, capacity +0x18, begin +0x1c, end +0x20 (0x28 bytes), as Clear… of
    the favorites builds one. `slotArray` / `arraySlots` (`L6Array<unsigned>`), `exportArguments` (that and an
    `L6Array<L6String>` of 16-byte `L6String`s, each made empty, then `operator=(const char*)`, released with D1: there
    is no named constructor, `exportIRs` and `DoExportIRs` build them so).
  - `removeFavorites`: `clearFavorites` on `getLibrarianWorker(app)` with growth 8, as
    `HXFavoriteViewController::msgBoxEnded` does; the owner must be an `L6HelixEditApp` (HXSuperApp creates exactly one).
  - `menuText` / `setMenuText`: the menu's own vtable accessors (address point +0x378 / +0x380), used only when they are
    `XGTextWidget::SetText` / `GetText` (the text is copied into the menu's text cell).
  - `numberRowsBySlot`: an instruction hook at `HXLibrarianListBox::DrawItem(…, bool)+0x3f4`, just before
    `sprintf(buf, "%d", index + 1)`: for the NAM list (x23) with the "%d" format (x1), the word at [sp] becomes the
    row's slot (row x24). Only branches to its start reach that instruction.
- The four roles 5a left unmapped:
  - `radioBind` is now an operation on both platforms, `native.keepFourthLibraryTab(hasFourth)`. Windows: the hook
    moved from `nam_view.js` unchanged (a Node replay checks it writes 2 for the constructor's bind and 3 after).
    macOS: `GetMaxVal` called from `setTabControllers+0x28`, with the library controller in x19 and the radio in x0,
    answers 2; nothing is written (the tabs size themselves from the radio's own maximum).
  - `irRowColour`: `GetItemTextColor` with the arguments the view expects, `[x8, x1]` (the colour through x8).
  - `paramAttach`: `XGWidget::AddChild` (child x1), the counterpart of `RemoveChild` for paramDetach; both called by
    `HXParameterViewController::syncModelParamsToEditBuffer`. Hypothesis: that the Model row itself is the child.
  - `modelLayout`: `HXSliderParamView::SetValInternal`, which every `SetVal` reaches through the vtable. Hypothesis:
    matched by the view's own comment ("a hook on the Model's value setter"), not by the Windows code.
- `editorNotification` fixed: `HXModelSelectViewController::handleEdLibNotification(what, data)`. The app posts each
  notification as UI event 0xe; `L6App::onL6UIEvent` hands it to every view controller's `onUIEvent`; the model
  selector's calls its handler for every one. So `self` is the model selector (its +0x60 the editor, the favorites
  check works) and `data` is the notification's dictionary ("index" read as before). One call per notification, where
  Windows had one per view: the view only counts them.
- `presetHeader`: +0x68 of the service is the receive buffer's **capacity** (rounded up to 1 KiB), not the packet's
  length, which is not kept. The header is read only when the buffer holds 128 bytes; past the packet the bytes are an
  older packet's, which the unpacker refuses when they do not parse. (The 5b note "length at +0x68" was wrong.)
- 5a hypotheses re-checked: `configureTab` / `layoutTab` (setDetachedStyle stores +0x260, calculateDetachedRect reads
  it), `modelActivate` (engageEdit starts with `IsEnabled(true)`), `modelCatalog` (only its self is used; the parameter
  view calls `findModel` on every block), `editBufferEditor` (`CreateEditor(1)` returns a new `HelixEditorLibrarian`)
  and 5b's `notificationEditor` (the model selector's +0x60 is `getEdLib()`, app+0x190) are now `disassembly`.
  `paramDetach` stays a hypothesis.
- **5a error fixed:** `XGWidget::GetAbsPos` returns its `XGPoint` through x8, not x0, so `widgetOrigin` read a
  register the function never set. It is now read without the call: the proxy (data +0x100) when there is one, then the
  data's origin (+4) summed up the parents (+0x18), as `GetAbsPosNS` does.
- `native.guard`: true for `displayFormatter` (the view only checks for the reviewed build: on the Mac the hash pinned
  by `prepare_editor_macos.py`), `irRowColour` and `favoritesClear` (their operations exist); false otherwise.
- `MAC_VIEW_UNMAPPED` is empty. `complete` stays false: `native.ui` is slice 5c-2.
- For 5d/5e: `exportDiscoverySlot` in `nam_view.js` refuses any path that is not `X:\…\*.wav`, so the slot check
  cannot export on macOS until it takes a POSIX path.
- Guards: `test_native_mac_layout.py` reads the 93 new words and the 4 vtable entries (chained-fixup pointers) from the
  installed HX Edit; hypotheses are exactly `managerBusy`, `presetHeader`, `paramAttach`, `modelLayout`.
  `test_native_mac_view.py`: every Windows operation and guard has a Mac one, Node replays of each operation (the
  arrays' bytes, the string's construction and release, the worker, the accessors check, the row number for the NAM
  list only, the bind for the library only, x8 as `args[0]`). `test_native_win.py`: the moved bind. 25 new symbols.
- Checked: suite 1,193 passed, 49 skipped; the Mac build passes.

**Slice 5c-2, 2026-12-06: done, offline (no Mac run of the view yet).** `native.ui` on macOS; `complete: true`.
- `src/window_host_macos.m`, built into `pane-host-macos.dylib` with the pane host (one library loaded with the hooks):
  a handler on `-[NSApplication sendEvent:]` (the method of NSApp's own class: added to it when only inherited, so
  NSApplication itself never changes), where Windows hooks `DispatchMessageW`. Before HX Edit sees an event (enter, may
  swallow it) and after it (leave). Window notifications arrive the same way: resize, the window resigning key, the app
  resigning active (once per window) and close. Plus click (posted move, press, release), wake (an
  application-defined event HX Edit never sees), repaint, pixels, cursor position, text width, alert and confirm.
- From HX Edit's own Mac code (`MAC_VIEW_UI_EVIDENCE`, 25 instructions, each checked against the binary):
  `XGInitPlatformWindow` makes an `XGView` the window's content view, so a window's XG coordinates are its content
  view's; `-[XGView XGPointFromEvent:]` gives x = (int)(x − 1), y = (int)(height − y − 2) in view points, no backing
  scale (the host uses that rule, and `postClick` its inverse, so a posted click comes back at the same point);
  `mouseDown:` / `rightMouseDown:` hand `clickCount` to `HandleMouseDown`, so a double click is the press with an even
  `clickCount`; `keyDown:` reads `keyCode` (Escape is 53); `NSFontFromXGFont` asks `NSFontManager` for the family at
  weight 5 and the XG size in points (`textWidth`: Roboto 12, `null` when Roboto is not there).
- `native_mac.js`: `createNamViewMacUiCore(host)` (free of Frida globals, so Node replays load it) gives the view the
  Windows names for each event: `EVENTS` has every Windows name, with Mac numbers. `paint`, `captureChanged`,
  `cancelMode`, `killFocus` and `ncDestroy` never arrive: a drag ends when the key window or the app resigns, the window
  closes, or a move comes with the button up. Several `onEvent` listeners share one handler, each with its own `this`
  from enter to leave; nested events (a modal loop inside a handler) nest. After a swallow the rest see the empty event,
  as WM_NULL on Windows. A failing listener is logged, never thrown into AppKit.
- Windows: an HX Edit window is one of this app's, its content an `XGView`, able to be main, with no parent window
  (the J4 rule's "no owner": a pane, alert or menu is never taken for it). Pointers are messaged only while they are
  one of `NSApp.windows` (never a stale one). Capture is the view's claim on a drag, kept in JS: AppKit already sends a
  press's drags and release to its window. A closed window gives the claim up.
- Threads: repaint, pixels and the resize cursor act only on the main thread. Clicks and wakes are posted from any
  thread. An alert off the main thread is shown later; a question there answers No without showing.
- `createNamViewMacUi()` binds the core to the dylib's calls. `native.ui` is made on first use (the adapter itself
  still loads without the library, as the replays do). The library page goes through the pane host's `page` kind
  (slice 4), in the same content-view coordinates.
- For 5e: the view's `sidebarSink` gets the `NSWindow` pointer; the pane host's `open` takes HX Edit's top-left bounds
  and finds the window itself (`hx_pane_window`).
- Guards: `test_window_host_macos.py` runs the real library in a throwaway app with an offscreen window. A posted click
  arrives at the point it was posted to, every event is entered then left, a swallowed press never reaches the app's
  own `sendEvent:` (an `NSApplication` subclass that defines it: the host takes its method), a wake reaches the handler
  only, resize and close arrive, a pointer that is no window is never messaged, pixels read top-left first, Roboto from
  HX Edit's own font file, a question off the main thread answers No. Node replays: every event's name and wparam,
  `this` per listener and nesting, swallow, windows, capture, the calls, every member of the Windows `ui`, `ui` made
  only when asked. `test_native_mac_layout.py` reads the 25 words; Objective-C names are in the symbol fixture (8 new).
- Checked: suite 1,215 passed, 49 skipped; the Mac build passes and its library exports the 11 `hx_ui_*` calls.

**Slice 5d, 2026-12-06: done, offline (Windows by tests and Node replays only; the Mac import not yet run in HX Edit).**
`nam_import.js` split.
- `nam_import.js` is now the gate both platforms share, `installNamImport(api)`: the checks every import batch passes
  before HX Edit starts a transfer (the NAM tab's slots, occupied slots, captures, the TONE3000 file and slot,
  `validateImport`, `trackImport`), the end of HX Edit's import freeing the NAM tab, the dialog's plan (the NAM tab's,
  and the TONE3000 file to supply) and its captures (converted with the mode chooser), and drops of captures (converted
  once per drag). It keeps the names the view and `tone_view.js` share with it at the script's top level
  (`namImportController`, `toneImport`, `AUDITION_SLOT`, `getIrRow`, `firstFreeSlot`, `requestImport`). There is no
  address, register, symbol, Frida global or window system in it (`tests/test_nam_import_split.py`).
- Windows: `createNamImportApiWin()` in `native_win.js` holds what was Windows-specific, moved unchanged: the import entry
  0x2123c0 and its completion 0x20e020 (`ecx`), the row getter 0x380610, the batch layout, `GetOpenFileNameW` with the
  OPENFILENAMEW fields and `writeToneImportFile`, the OLE drop (0x368cf0 / 0x368ec0 / 0x368d70) and `MessageBoxW`. The
  `.pyw` installs it where the old script ran (between `nam_import.js` and `tone_view.js`). It also declares `base`,
  `user32`, `getActiveWindow` and `messageBox`, which `tone_view.js` (Windows only until phase 2) read from the old
  file's top level (`createToneViewNativesWin`). The TONE3000 import replay (`tone_import_pipeline_probe.cjs`) now runs
  the launcher's composition, its negative control included.
- macOS: `createNamImportApiMac()` in `native_mac.js`, from the Mac code (`MAC_IMPORT_EVIDENCE`, 17 instructions):
  `HXIRViewController::importIRs(const L6Array<L6String>&, int)` reads its batch at +0x10 / +0x1c / +0x20 with 16-byte
  `L6String`s and its rows through the list (+0x70) and `GetItemByIndex`. Both the dialog's files
  (`fileDialogEnded_UIThread`, first = the selected row's slot) and a drop (`OnDrop`) reach it, so one gate serves both.
  `DoImportIRs` fills a `FileDialogInfo` at sp+0x40 with its extensions ("wav|hir") at +0x20, and `doFileDialog` is its
  last call. So the dialog it opens (that return address only) offers "nam|wav" on the NAM tab and "wav|hir|nam"
  elsewhere. The TONE3000 import is handed to `importIRs` in place of the dialog (through the gate, at the transfer's
  slot), with no dialog shown.
- One difference, named in the api (`convertsInBatch`): on Windows captures are converted before HX Edit sees them (in
  the dialog or the drop) and a batch with captures is refused. On macOS the batch's own `L6String`s are rewritten (only
  the changed ones, `operator=`), so the gate converts captures there, the dialog's selection is never read, and there
  is no drop hook. The Mac conversion asks no mode chooser (as `nam_macos.js` today); 5e decides whether it should.
- Not in this slice: the Mac launcher still runs `nam_macos.js`; installing `nam_view.js` and `nam_import.js` with the
  Mac apis is 5e (`build-macos.py` ships neither yet).
- Checked: suite 1,238 passed, 49 skipped; the Mac build passes.

**Slice 5e-1, 2026-12-06: done, offline (not yet run in HX Edit).** The Mac launcher installs the shared view.
- 5e is two slices: 5e-1 the composition (this), 5e-2 the slot check's Mac parts (the export observer api, the
  discovery waker in place, `exportDiscoverySlot` on a POSIX path).
- `start-hx-edit-nam-macos.py` composes, in the `.pyw`'s order: `native_mac.js`, `nam_view.js`, `nam_import.js`,
  `installNamImport(createNamImportApiMac())`, `tone_macos.js`, then
  `installNamView(profiles, sidebarWidth, irParameters, {}, createNamViewNativeMac())` and
  `installToneMac(toneNamFromView(namView))` (`VIEW_SCRIPTS`, `compose_script`). `irParameters` come from the Mac copy's
  own `Contents/Resources/HelixModelDefs.bin`. The view runs without the navigation options, as the `.pyw` without a
  library: the library page and Floor memory are slice 6.
- **`nam_macos.js` is retired** (removed; git keeps it). Fix 2 (a library the constructor missed) has no separate
  counterpart: the view takes the library and its IR controller from the tab controller at every tab switch
  (`showLibraryTab`). Its start-up text for a failed scan ("Connect your Helix and restart…") is no longer set at run
  time; the start-up notice still says it.
- **`tone_macos.js` stays** (`tone_view.js` is Windows-only until phase 2) and reaches the view through
  `toneNamFromView(view)`: the same calls it made on nam_macos.js's object, answered by `namView`. The view imports
  through HX Edit's own import (`importPreview` → `DoImportIRs` → the 5d dialog hook hands the staged file to
  `importIRs` at the slot) and keeps no reservation (a filled slot protects itself). `release()` ends the gate's
  TONE3000 import, as `tone_view.js` `finishTransfer` does; a confirmed upload is released at once, so the slot check
  and the NAM tab's Import are not held up. A refusal by the gate (`transfer.error`) ends the upload at once instead of
  after 12 s.
- Python side: `view_message` records `toneTrace`, `versionRound`, `presetUsage`, `favoritesRemoved` and
  `slotVerificationEvent` in `trace.log` without names, paths or text; saves `sidebarWidth`; leaves `favoriteSlot`,
  `slotMemory` and `floorInventory` to slice 6 (Floor memory). `convert`, `validateImport` and `stageTone` were already
  handled. `HX_UNBOUND_MAC_TRACE=1` now echoes what the view records to stderr (its JS flag had no reader left).
- **Decision: the Mac import asks no mode chooser.** The lighter versions need the training tools on Apple Silicon
  (phase 4); until then captures are converted as they are, as nam_macos.js did. The chooser comes with phase 4.
- `build-macos.py` ships `nam_view.js` and `nam_import.js` (and no longer `nam_macos.js`).
- Guards: `tests/test_mac_view_launcher.py`: the order of the composition; no Windows adapter in it; it parses with no
  name declared twice (`node --check`); it **installs under stand-ins** for Frida's globals with every symbol from the
  checked-in list (29 hooks, then `ready`; with `createNamViewNativeWin()` in its place it fails with a
  ReferenceError, checked); the build ships every script the launcher reads; the bridge answers every call
  `tone_macos.js` makes, releases only its own import, reports a refusal; the messages' records keep structure only.
  `test_native_mac.py` follows the retired script.
- Checked: suite 1,252 passed, 49 skipped; the Mac build passes and its own runtime composes the script from its copy
  (682 models, 4 with IR parameters).

**Slice 5e-2, 2026-12-06: done, offline (not yet run in HX Edit).** The slot check's Mac parts.
- `native_mac.js` `createNativeExportObserverApiMac()`: the export observer's three entry points by symbol
  (`L6HelixLibrarianWorker::exportIRs`, `doExportIRs`, `HXIRViewController::HandleEdLibNotification`), `this.self` = x0
  and `args` = the arguments after it (as Windows after `ecx`). Its reads are `createNativeExportDecoderMac()`, free of
  Frida globals. `MAC_EXPORT_EVIDENCE`: 7 groups, 48 instructions, all disassembly, each symbol+offset, instruction and
  word; `MAC_EXPORT_VTABLE_EVIDENCE`: 2 entries. From the Mac code:
  - `exportIRs(this, L6Array<unsigned>&, L6Array<L6String>&, bool)`: bounds +0x1c/+0x20, data +0x10, indices 4 bytes
    apart, paths 16-byte `L6String`s.
  - The job it queues is a dictionary (tag 13): `indices` tag-5 variants, `filePaths` tag-10 variants holding an
    `L6String*` at +8, in variant arrays (tag 12: an `L6Array` at +8, 16-byte elements). Same keys as Windows.
  - `doExportIRs(this, int, job, result)`: x2, x3. The result is the job's copy plus `result` (tag 4), -6 when the byte
    at worker +0x80 is set (**the abort flag, `cancelled`**: 5b's `managerBusy` hypothesis reads the same byte), and
    `detailedResults`, dictionaries whose `result` is tag 4 (`doExportIRsHelper`).
  - **Device id at worker +0x88** (`setDeviceID` stores it; the export's `l6device://0x%08x:/ir/%d` reads it).
  - Tags, from `L6Variant`'s conversions and their jump tables (read by the test): string 10, int 4 (signed) and 5
    (unsigned), bool 11 (byte at +8), 9 the empty variant (false). Dictionary nodes as 5b/5c read them.
  - Every notification (UI event 0xe) reaches `HandleEdLibNotification(this, what, data)`; its name's rep +8 {length +4,
    text +0x10}; the changed row is `index`.
  - The export's UI lock: `doExportIRs` sets `UILockout` through the editor's vtable +0x88
    (`IL6EditorLibrarian::setDeviceSetting` → +0x90 `HelixEditorLibrarian::setDeviceSetting`), which posts
    `Device_SettingChanged` (the name read from `HelixEditorLibrarian.cpp`'s static initialiser) with `setting`,
    `value`, `onDevice` false and `isUndo`; no `resetAll` (optional, as on Windows). So the observer's lock pair holds.
- `exportDiscoverySlot` asks the platform for the file rule: `native.exportPath`. Windows keeps its rule (`X:\…\*.wav`,
  moved unchanged to `native_win.js`); macOS takes an absolute POSIX path to a `.wav` with no `..` segment.
- `connectNativeExportLibrary(config, namView, env, discovery)` hands `discovery` (the waker) to the slot check;
  Windows passes nothing and keeps its default.
- The Mac launcher composes the slot check (`SLOT_CHECK_SCRIPTS`, before the view; then
  `connectNativeExportLibrary(config, namView, createNativeExportObserverApiMac(), {waker: createSlotDiscoveryWakerMac()})`)
  when `compose_script` is given it. **Off in `run_editor` until slice 6:** it needs the library page's host
  (`hostDeviceChange`, the prepared export files, Floor memory), which the Mac launcher does not have yet. The build ships
  the three scripts.
- Guards: `tests/test_mac_export_observer.py`: the 48 words, the 2 vtable entries and the conversions' jump tables in the
  installed HX Edit; Node replays of the decoder over a byte-accurate arm64 heap (submission with a non-zero begin, job,
  result with -6, worker fields, notification, row index, the UI lock, a private setting kept unnamed, coded refusals
  with a cycle and bad bounds); **an export observed end to end through the shared observer** (submitted,
  awaiting-unlock, completed with the device id); `attach`'s self and arguments; the path rules on both platforms; the
  slot check in the composition (installs under stand-ins, the observer's hooks in place; off by default).
  `test_floor_inventory_js.py`'s hand-made Windows adapter carries the rule. 11 new symbols in the fixture (from `nm`).
- 5e is done. Still open for the Floor session: the items below; the library page and Floor memory are slice 6.

### Floor list (the slice 5 session, after 5d and 5e)

Each is settled only on the Floor; until then the code treats it as a hypothesis.
- The Model row is the child `AddChild` / `RemoveChild` take (paramAttach, paramDetach): the NAM list's selection follows
  a block change.
- `SetValInternal` is where the Model's value changes reach (modelLayout): the NAM list follows a capture picked in
  HX Edit's own menu and a change from the Floor.
- The NAM list draws its numbers with "%d" (numbering mode 1, like the IR list): slots, not row numbers, show.
- The header read from the service's buffer is the loaded preset's (presetHeader), and `managerBusy` is the worker's
  abort flag.
- The main queue drains during HX Edit's own modal loops (slot discovery's waker, slice 3).
- The window layer (5c-2): clicks posted to the queue (`postClick`) reach HX Edit's views as the user's own do (the chain
  drop, the Edit tab); `pixels` (the content view's layer tree, rendered) shows the status strip as the screen does;
  the captions the view fits are Roboto 12; mouse moves reach `sendEvent:` over the sidebar's edge (the resize cursor
  shows before the press); the sidebar drag holds when the pointer leaves the window, and ends on release outside it.
- The slot check (5e-2, when slice 6 turns it on): the Floor's device id at worker +0x88 is the one the shared
  observer's `automaticSubmit` requires; `Device_SettingChanged` reaches the IR controller's
  `HandleEdLibNotification` during an export (the UI lock pair), so an export completes instead of timing out.
- The TONE3000 audition through the view (5e-1): `importPreview` reaches `DoImportIRs`, the dialog hook hands the
  staged file to `importIRs` at User IR 128 with no dialog shown, the gate names it, and `previewName` confirms it;
  Close undoes and empties 128 as before (C2 again, now on the view).
- The NAM tab on the view (5e-1): the captures from the scan are listed, Import fills free slots, the Model menu
  shows capture names.
- The import (5d): `handleIrImportResults` runs on the IR controller as HX Edit's import ends (the NAM tab is free
  again); HX Edit's drag into the IR list takes .nam files (else a drop of captures never reaches the gate); the import
  dialog offers .nam files with the extensions "nam|wav"; the TONE3000 import handed to `importIRs` without the dialog
  lands in its slot.

**Floor test, slice 5 session, 2026-12-06** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not
stock 3.80; macOS 27.0.1; HX Edit 3.82 (3.8.2) arm64; the build traced with `launch-traced.sh`,
`HX_UNBOUND_MAC_TRACE=1`). Build from c356fe8; suite 1,268 passed, 49 skipped before the session. The slot check is off
(slice 6), so slot read-back and Use on Floor are not tested.

| Test | Steps | Result |
|---|---|---|
| 0. USB | Floor switched on; `ioreg -p IOUSB` shows no HELIX; cable replugged | HELIX on USB after the replug (as before) |
| 1. Start-up | Launch traced | **Pass**: HX Edit resumed (only after `ready` with no error), no hook error; `ir-marks` marked 9 slots = 9 scanned profiles; `presetUsage` `no-header` at start (test 7) |
| 2. NAM tab | Click the NAM tab | **Fail**: empty. `Error: expected a pointer` at `renderProfiles` → `appendRow` (fix 5f-1) |

- **Fix 5f-1, the empty NAM tab.** The view calls `appendRow(list, -1, text, NULL, 0, slot - 1, 1, 0, 0)` in the
  Windows shape, where the row's data is a 32-bit int; the Mac `XGListBoxWidget::InsertItem` takes it as `void*`
  (name: `…jiPvjb`; the retired `nam_macos.js` passed `ptr(1)`), and Frida refuses a number for a pointer argument. The
  throw left the tab hook's `onLeave` half done. Fix in the Mac adapter only (`pointerArguments`): every `fn` role
  passes a number given where its arm64 signature takes a pointer as that pointer. A comparison of every role's
  Windows and Mac signatures finds this the only int-vs-pointer position. Test: Node replay of `appendRow` (fails
  without the wrapper). Suite 1,269 passed, 49 skipped.

| Test | Steps | Result |
|---|---|---|
| 2 (after 5f-1). NAM tab | Click the NAM tab | Captures listed by name (first "001 1966 AC30 Bril PD"). **Fail**: the number column is empty |
| 2b. IR tab after NAM | NAM tab, then IRs | Stays open (no probe). The IR list shows numbers 1, 2, 3… |
| (probe crash) | A second Frida client hooked `HXLibrarianListBox::DrawItem`'s entry while the view's hook sat at +0x3f4; IRs clicked | HX Edit crashed (SIGSEGV in `XGTextCell::SetText`, x0 = 0, DrawItem's saved registers trashed). Not the view: the same click without the probe passes. **Rule: never hook a function from a second client while the view has a hook inside it** |

- **Why the numbers are empty (traced, temporary traces not committed).** The NAM list is a plain `XGListBoxWidget`
  (vtable read at run time; id `nlst`, mode +0x21c 0), not an `HXLibrarianListBox`. That class draws no number, so
  `numberRowsBySlot` never runs for it. From the Mac code: `XGScript::CreateXGWidgetFromWidgetDesc` asks the delegate
  (vtable +0x90 = `HXWidgetFactory::CreateXGListBoxWidget`, read from the vtable's fixups at 0x100AA0120) and builds a
  plain list when it returns null, which it does for any id but `flst`, `ilst`, `plst`, `sfls`; its only
  `HXLibrarianListBox` constructor call is there, and the constructor sets mode 1 for `ilst`, 2 for `flst` / `sfls`,
  0 otherwise (disassembly). The view's `createWidget` hook (`nlst` → `ilst`) is installed (the entry is patched) but
  never fired: **HX Edit builds its library before the hooks are in.**
- **Fix 1's hold does not hold (Frida 17.5.2 gadget).** Traced at the composed script's first line: 3 threads, main
  waiting; at `installNamView`: 21-22 threads, main idle in its run loop. Standalone (the build's gadget,
  `on_load: wait`, pane host first as the launcher does): HX Edit stays at 6 threads for 5 s with no client;
  `enumerate_processes` keeps it held; **`attach` alone releases it** (27 threads within ~3 s, no script loaded). So
  every hook that must see start-up (the `createWidget` swap; the library constructor, which fix 2's `adoptLibrary`
  covers) races HX Edit. Earlier passes of test A rested on fix 2, not on the hold.

Owner's decision after test 2: carry on with tests 3–7, fix afterwards. Tests 3–7 ran on the clean build (ac29b56, no
temporary trace except where named).

| Test | Steps | Result |
|---|---|---|
| 3a. Block change | NAM tab; click a block with a NAM capture | **Pass**: its row selected, the same capture as the block's Model row |
| 3b. Block change | Click a non-NAM block (Teemah!) | **Pass**: no row selected |
| 3c. HX Edit's menu | NAM block again; pick another capture in its Model menu | **Pass**: the selection moves to it (`modelLayout` = `SetValInternal` holds) |
| 3d. From the Floor | Same block; change its Model on the Floor | **Pass**: the selection moves to it |
| 4a. Import dialog | User IR 128 checked empty; NAM tab → Import | **Fail**: the dialog offers .wav, not .nam |
| 4b. After Cancel | Cancel; look at the NAM toolbar | **Fail**: Import stays greyed (the gate still holds `namImportController`) |
| 4c. HX Edit's own Import | IR tab → Import (state from 4b) | Offers .nam: the dialog hook ran (traced: return address `DoImportIRs+0x2cc`, match, plan `nam: true`, extensions "wav|hir" swapped). Cancelled, no file picked |
| 5. TONE3000 audition | — | **Not run**: it reaches `DoImportIRs` the same way as 4a (blocked by the same defect) |
| 6a. Resize cursor | Pointer over the sidebar's edge, no press | **Pass**: the resize cursor shows before the press |
| 6b. Drag outside | Press on the edge, drag past the window's right edge | **Fail**: the sidebar stops following outside the window |
| 6c. Release outside | Release outside; move back in, no button | **Pass**: the drag has ended, the sidebar stays |
| 6d. Captions | A NAM block with a long capture name: its Model row | **Fail**: the name is cut off at the edge (not fitted) |
| 7a. presetHeader | Load another preset in HX Edit | **Fail**: `presetUsage` `no-header` after all six tries (and at every start): the header is not read where the hypothesis says |
| 7b. managerBusy | — | **Not tested**: read only by the slot check and the inventory flush, both off until slice 6 |

- **Why 4a (traced with a temporary hook, not committed).** `DoImportIRs` has one dialog call, `bl doFileDialog` at
  +0x2c8 (disassembly; the only "wav|hir" user), and the replacement is installed there (entry patched, read without a
  hook). From HX Edit's own Import button it runs; from the NAM tab it never does. The NAM tab calls `importIr`
  (`DoImportIRs`) from inside the `widgetNotify` hook's callback, and Frida does not run hooks nested inside a hook's
  callback on that thread, so HX Edit's own "wav|hir" dialog opens. `importPreview` (the TONE3000 audition) calls it the
  same way. Hypothesis for the fix: run the NAM tab's actions (and `importPreview`) on the main queue after the
  callback returns, not inside it.
- **Why 4b.** On the Mac the dialog is answered later (`fileDialogEnded_UIThread`); a cancel never reaches `importIRs`,
  so `handleIrImportResults` never frees the NAM tab. The gate needs the cancel (Windows learns it from
  `GetOpenFileNameW`'s answer).
- 6b, 6d and 7a are not diagnosed yet.
- Second-client probes: reading memory is safe; hooking a function the view already hooks inside crashed HX Edit (above).

**Fix slices from this session, in order:** 5f-2 the NAM tab's import and the audition (actions off the hook's
callback; the cancel frees the NAM tab), then a Floor check of tests 4–5; 5f-3 a real start-up hold (the pane host
keeps the main thread until the script says the hooks are in, with a logged timeout; the gadget's `on_load: wait`
does not survive `attach`), then a Floor check of test 2's numbers; then 6b, 6d, 7a.

**Slice 5f-2, 2026-12-06: done, offline (not yet run in HX Edit; the Floor check is below).** The NAM tab's Import and
the TONE3000 audition. Each fact is labelled: *disassembly* (otool -arch arm64 -tV of HX Edit 3.82, `92d22d28…`),
*experiment* (run, not on HX Edit), *code* (read from our scripts), *hypothesis* (the Floor settles it).
- **The rule behind 4a, measured** (*experiment*: Frida 17.5.2's gadget, the build's own, injected into a throwaway C
  program with a dispatch main loop; scratch only, not committed). A replaced function called from an `onLeave` runs
  its original code (the replacement is skipped), as the Floor saw. The same call queued on the main dispatch queue
  from that `onLeave` (`dispatch_async_f` to a `NativeCallback`, or straight to the native function) reaches the
  replacement; from there a call into a second replaced function reaches that replacement, and its call back into its
  own function reaches the original. So queueing is enough; no native trampoline is needed.
- **Fix 4a (macOS only).** `createMainQueueMac()` in `native_mac.js` runs work on the main queue (`dispatch_async_f` on
  `_dispatch_main_q`, one block per call, in order; its callback kept alive), and `createNamViewNativeMac()` gives the
  view `later(fn)`. `nam_view.js` runs a NAM-tab button's action through `afterCallback`: `native.later` where the
  platform has it, at once otherwise. Windows' adapter has no `later` (checked by test), so Windows runs the actions in
  the callback as before.
- **Which calls need it** (*disassembly*, the direct calls of each `HXIRViewController` action; the view's hooks and
  replacements are the ones in `MAC_VIEW_SITES`, the import api, the export observer, `tone_macos.js`):
  - Import: `DoImportIRs` → `doFileDialog` (replaced, `DoImportIRs+0x2c8`). **Needs it** (and the Floor saw it).
  - Export: `DoExportIRs` → `doFileDialog` twice; the replacement passes any other return address through unchanged,
    and `exportIRs` (the observer's hook) is called later, from `fileDialogEnded_UIThread`. Not needed today.
  - Clear: `DoClearIRs` → `doMsgBoxPrompt` only; `clearIRs` (the view's replacement) comes after the prompt's answer.
    Paste: `DoPasteIRs` → `L6HelixLibrarianWorker::pasteIRs`, `doMsgBoxPrompt`, list calls; none hooked. Copy:
    `DoCopyIRs` → `EnableDisableActions`. Not needed today; *hypothesis* that their `blr` (virtual) calls reach no hook.
  - All five run through `afterCallback` anyway, so no NAM-tab action calls into HX Edit inside a hook's callback.
  - `importPreview` (the audition) needs no change (*code*): `tone_macos.js` calls it only inside `main()`
    (`hx_nam_dispatch`, a block on the main queue), never inside a hook's callback. That is the queued case the
    experiment shows reaching the replacement, so **"Why 4a"'s "importPreview calls it the same way" was wrong**: test 5
    was not run, and should now pass the dialog hook. (Test guards the single call inside `main()`.)
- **Why 4b, corrected** (*disassembly*, `MAC_IMPORT_EVIDENCE.cancel`, 32 instructions, and
  `MAC_IMPORT_VTABLE_EVIDENCE`, 2 entries). A cancel **does** reach `importIRs`, with an empty batch; the gate's
  `if (!files.length) return;` dropped it without freeing the NAM tab. The path: McDialog's completion block calls the
  delegate (vtable +0x10, the thunk to `L6ViewController::fileDialogEnded` at `__ZTV18HXIRViewController+0xe0`) with
  result = (answer == 1) and fills the selection only for OK; `fileDialogEnded` stores `result`, adds `files` only when
  set, and posts UI event 1 << 16 | 2; `HXIRViewController::onUIEvent` passes it to `L6ViewController::onUIEvent`, which
  calls vtable +0x58 (`fileDialogEnded_UIThread`, `__ZTV18HXIRViewController+0x68`) with `dlgID` and the selection
  whatever the result; for `dlgID` 0 (`DoImportIRs+0x2c4` `mov w2, #0x0`) with IR rows selected (+0x4b0, the count
  `onUIEvent` stores from `GetNumSelectedItems`) and no file (selection +8 = 0), `+0x160` branches straight to the
  `importIRs` call at +0x670. The return address `fileDialogEnded_UIThread+0x674` marks the cancel. One exception
  (*disassembly*): an answer of -9999 calls no delegate at all (what sends it is not traced); the NAM tab would stay
  held then, as before.
- **Fix 4b.** The Mac api's `importIRs` replacement reports an empty batch returning to `+0x674` to the gate's new
  `dialog.cancelled(controller)` (and runs nothing, as before); any other batch goes to the gate as before. The gate
  (`nam_import.js`): for the NAM tab's controller it frees `namImportController` and refreshes the tab (Import enabled
  again); with a TONE3000 import it sets the transfer's error ("No file was picked…"), so `tone_macos.js` ends the
  upload at once and `release()` frees both; any other controller (HX Edit's own IR tab) only traces
  `import-dialog-cancelled`. Windows never calls `cancelled` (its dialog answer is read in `GetOpenFileNameW`'s hook).
- Guards: `tests/test_mac_import_dialog.py`, Node replays under a Frida stand-in that enforces the measured rule:
  an Import started inside a callback reaches the dialog hook (`nam|wav`) once the callback has returned and the main
  queue drains; the negative control (the same call inside the callback) opens HX Edit's `wav|hir`; queued actions run
  in order, one block each; the audition queued the same way is handed to the gate at slot 128 with no dialog; a cancel
  frees the NAM tab (no import run); a cancel ends the TONE3000 import and `release` frees both; an empty batch from
  elsewhere, HX Edit's own IR tab cancelled, and a picked file are not cancels; the view queues where the platform can;
  Windows has no `later` and never reports a cancel. The 32 instructions and 2 vtable entries are checked in the
  installed HX Edit (`test_native_mac_layout.py`, whose evidence reader now takes a block's `____Z` symbol); 5 symbols
  added to the fixture from `nm`. `test_nam_import_split.py`'s Mac replays call the replacement with a return address.
  Windows: `test_native_win.py` and the TONE3000 import replay (`tone_import_pipeline_probe.cjs`) pass unchanged.
- New hypothesis (`MAC_IMPORT_HYPOTHESES`, 4 now): Cancel ends as the code reads (`fileDialogEnded_UIThread+0x674`,
  an empty batch) and the NAM tab's Import is free again.
- Checked: suite 1,281 passed, 49 skipped; the Mac build passes. HX Edit not launched for this slice.

### Floor check, slice 5f-2 (run 2026-12-06, results below the list)

On the owner's Helix Floor with the **third-party NAM Lite build from 3.80.0** (not stock 3.80); build from the 5f-2
commit, launched with `src/build/mac-trace/launch-traced.sh LOGFILE` (`HX_UNBOUND_MAC_TRACE=1`). No second Frida client
hooks anything the view hooks (reading memory is fine). Test 2's numbers stay empty until 5f-3.
1. Start-up: `ready` with no hook error; the NAM tab lists the captures.
2. **4a**: note a free slot; NAM tab → Import. The dialog offers .nam (and .wav), not "wav|hir". Pick one capture: it
   lands in the first free slot 1–127 and is listed in the NAM tab; Import is enabled again after HX Edit's import ends
   (`handleIrImportResults`).
3. **4b**: NAM tab → Import → Cancel. The trace shows `import-dialog-cancelled` with `nam: true`; Import is enabled
   again at once. Then IR tab → Import → Cancel: the trace shows `nam: false`, nothing else changes.
4. **4c** (regression): IR tab → Import still offers .nam; pick a .wav IR: it imports at the selected slot as before.
5. Other NAM-tab buttons (each runs from the main queue now): Copy then Paste a capture to a free slot; Export one
   capture to a file (HX Edit's save dialog); Clear one (HX Edit's confirm prompt; Cancel there leaves it). Each does
   what HX Edit's own button does on the IR tab.
6. **5, TONE3000 audition**: User IR 128 empty; Model menu → TONE3000, audition a tone. No dialog opens; the trace
   shows the dialog hook supplied the staged file (`import-batch-check` `accepted`) and the tone lands in User IR 128;
   Close undoes and empties 128 (C2). Then Import from the NAM tab works (the audition released the gate).
7. Afterwards: close HX Edit; keep the log; note any script error in the log or a dialog that showed "wav|hir".

**Floor test, slice 5f-2, 2026-12-06** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; build from c603e11 traced with `launch-traced.sh`, `HX_UNBOUND_MAC_TRACE=1`; the
UI driven by Claude through computer use; no second Frida client).

| Test | Steps | Result |
|---|---|---|
| 1. Start-up | Launch traced | **Pass**: no hook error; NAM tab lists the 9 captures (`ir-marks` 9) |
| 4a. Import dialog | NAM tab → Import; go to a capture folder | **Pass**: .nam files selectable, .zip greyed (the "nam\|wav" dialog). One .nam opened: `import-batch` `namOnly: true`, converted, listed as the 10th row (`ir-marks` 10); Import enabled again |
| 4b. Cancel | NAM tab → Import → Cancel | **Pass**: `import-dialog-cancelled` `nam: true`; Import enabled at once |
| 4b'. IR tab Cancel | IRs → select a row → Import → Cancel | **Pass**: `import-dialog-cancelled` `nam: false`; nothing else changed |
| 4c. IR tab import | — | **Not re-run** (passed in the slice 5 session; the IR tab's path is unchanged but for the cancel) |
| 5a. Copy / Paste | NAM tab: select a capture, Copy, Paste | **Pass**: the copy lands in the first free slot (11), listed (`ir-marks` 11) |
| 5b. Export | Select a capture, Export | **Pass**: HX Edit's save dialog with the capture's name (cancelled, no file written) |
| 5c. Clear | Select the pasted copy, Clear → HX Edit's prompt | Prompt shown (the action runs). **Yes is refused** by the view's IR slot protection: "Could not check which IR slots the current preset uses (unsupported-global-mode)… Nothing was deleted." The protection cannot read the preset (the 7a defect), not a 5f-2 fault. The copy stays in slot 11 |
| 5. TONE3000 audition | Amp block → NAM list → TONE3000; Friedman BE-100 Deluxe → Select Tone | **Pass**: no dialog; `import-batch` `tone: true`, `import-batch-check` `accepted` (`dialogSupplied`, `pathMatches`); the pane shows "Auditioning in User IR 128" on NAM A2 Lite. Close: the block back on A30 Fawn Nrm, User IR 128 `<EMPTY>`, NAM tab Import enabled |
| End | Quit HX Edit | Closed; no script error in the log |

- One stray click during 5c landed on the Amp's Ch Vol slider (a prompt had already closed); undone with HX Edit's
  Undo ("Undo Set Parameter"), the value back as before. The preset was not saved.
- Left on the Floor: the imported capture "FNDR BFSR VB Edge WRM2 CAB FREE" in slot 10 and the pasted copy of
  "008 64 Fender Vib?N Bright…" in slot 11 (Clear refused, above).
- 5c's Clear joins 7a (the preset header): the IR slot protection needs the preset's IR usage before it lets any Clear go.

**Slice 5f-3, 2026-12-06: done, offline (not yet run in HX Edit; the Floor check is below).** A real start-up hold, so
the view's hooks (the `createWidget` swap `nlst` → `ilst`) are in before HX Edit builds its library. Labels as in 5f-2:
*disassembly*, *experiment* (run, not on HX Edit), *code*, *hypothesis*.
- **Where the hold sits.** `pane_host_macos.m` has an initializer (`HoldUntilHooks`) that, when `HX_UNBOUND_HOLD_MS` is
  set, keeps the main thread on a semaphore until `hx_hooks_ready()` is called, or until the timeout passes; it unsets
  the variable at once. stderr gets one line when it starts waiting and one when it ends: "released by the hooks after
  N ms" or "timed out after N ms: HX Edit starts before the hooks are in (the NAM list may show no slot numbers)".
  `hx_hooks_ready()` answers the milliseconds held, -1 when nothing is held (or it was already released), -2 after a
  timeout. An initializer, not the first run-loop turn: it runs before any of HX Edit's own code, its static
  initializers included, so nothing HX Edit builds can come before the hooks.
- **What runs first, and when** (*experiment*: a throwaway C program standing for HX Edit, an initializer of its own and a
  `main` that calls a "build the library" function at once; the build's own gadget, Frida 17.5.2, driven as the launcher
  drives it; scratch only, not committed):
  - dyld runs inserted libraries' initializers **in `DYLD_INSERT_LIBRARIES` order**, all before the program's own
    initializers and `main` (with the pane host first, the gadget only listens once the hold has timed out: attach
    failed for 8 s). So **the launcher now inserts the gadget first**, then the pane host.
  - With the hold, the script's hook on the "library" function fires (the function is called once the script released
    the hold, 1–7 ms after it began on a warm run); without the hold (the control) the function had run before the
    hook was in, as on the Floor; with a timeout and no release, `main` started at the timeout and the log said so.
  - **One trap, measured**: `Module#getExportByName` on the program's own module, while it is held, makes Frida
    `dlopen` it, and dyld runs the program's initializers **on Frida's thread** (backtrace: `dlopen` from inside
    `gadget.dylib`). `enumerateSymbols`, `Module.getGlobalExportByName`, `Interceptor.attach` by address and the pane
    host's own exports do not (bisected one call at a time; the program's initializer stays on the main thread).
    *Code*: the composed script never asks HX Edit's module for an export (`createMacSymbols` enumerates symbols;
    every `getExportByName` is on `pane-host-macos.dylib`, already initialized). A new script must keep that rule.
  - `on_load` `wait` or `resume` both work with the hold; the gadget now uses **`resume`**: its `wait` let go at the
    client's attach (slice 5), so the pane host is the only hold, and the launcher no longer calls `device.resume`.
- **The release** (`compose_script`): the installs (`installNamImport`, `installNamView`, `installToneMac`, the slot
  check when on) run in `try { … } finally { releaseStartupHold(); }`, then `send ready`. So HX Edit is released once
  every hook is in, and also after a failed install (Frida reports the error; the launcher closes HX Edit as before).
  `releaseStartupHold` sends `startupHold` {stage `released` with `ms`, `timed-out`, `none`, or `unavailable` when the
  pane host lacks the export}; the launcher records it in `trace.log` (and on stderr with `HX_UNBOUND_MAC_TRACE=1`).
- **Timeout: 15 s** (`HOLD_MS`): the launcher gives attach 10 s and the hooks 5 s more, so HX Edit starts by itself
  only after the launcher would have given up.
- **Decision: no fallback for the `createWidget` swap.** If the hold times out, HX Edit builds its own plain
  `XGListBoxWidget` (mode 0) once; replacing a live widget is out of reach. The NAM list still lists the captures, with
  no numbers. Instead the view records which list it got: `toneTrace` `nam-list` `built-as-ir-list` when the swap fires,
  then at the first NAM-tab switch `numbered` (the list the swap built) or `plain`. Fix 2 (`adoptLibrary`: the library
  and IR controller taken at every tab switch) stays as the library's fallback.
- Guards: `tests/test_mac_startup_hold.py`. The real pane host inserted into a throwaway program with a stand-in for
  the gadget (a library inserted before it whose thread "installs", then calls `hx_hooks_ready`): `main` and the
  program's own initializer wait until the install is done, the release is logged with its time and happens once;
  the control without the hold runs `main` first; a timeout lets the program start, says so and answers -2; a slow
  install is told the hold timed out; with the pane host inserted first the "gadget" starts only at the timeout; no
  hold without the variable or with a bad one, and the variable is not passed on. Node replays of the composed script
  under the stand-ins: `hx_hooks_ready` is called once, after every hook (with the slot check too), then `startupHold`
  and `ready`; a throwing `installToneMac` still releases (no `ready`); timed-out, none and a missing export are
  recorded and the hooks go on. The launcher (mocked Frida and process): gadget first, `HX_UNBOUND_HOLD_MS`,
  `on_load` `resume`, no `device.resume`. The view's two traces. Older guards follow the composition
  (`test_native_mac.py`'s "waits for the hooks" now checks the hold). No HX Edit symbol is new (`hx_hooks_ready` is
  the pane host's), so the fixture is unchanged. Windows: `test_native_win.py` and the TONE3000 import replay pass
  unchanged; the view's `nam-list` records reach the `.pyw`'s trace as any `toneTrace` does.
- *Hypothesis* (the Floor settles it): HX Edit's start-up, held in the pane host's initializer, goes on normally once
  released (its own initializers and `main` on the main thread), and its NAM list is built by the swap.
- Checked: suite 1,295 passed, 49 skipped; the Mac build passes (`hx_hooks_ready` exported). **HX Edit not launched**:
  the Floor was on USB, and this slice runs no Floor.

### Floor check, slice 5f-3 (prepared, not run)

On the owner's Helix Floor with the **third-party NAM Lite build from 3.80.0** (not stock 3.80); build from the 5f-3
commit, launched with `src/build/mac-trace/launch-traced.sh LOGFILE` (`HX_UNBOUND_MAC_TRACE=1`). No second Frida client
hooks anything the view hooks (reading memory is fine).
1. Start-up: the log has "start-up hold: HX Edit waits for the hooks (up to 15000 ms)", then "released by the hooks
   after N ms" (note N; expect well under 15 s), the `startupHold` record with stage `released`, and no "timed out".
   HX Edit's window opens normally, with no visible delay beyond N; `ready` with no hook error.
2. The log has `nam-list` `built-as-ir-list` during start-up.
3. **Test 2's numbers**: click the NAM tab. The log has `nam-list` `numbered` (not `plain`); each capture row shows its
   User IR slot number (the 9 scanned captures, plus slots 10 and 11 from the 5f-2 check), not 1, 2, 3… and not empty.
4. IR tab: still numbers its rows 1, 2, 3… as before; its dots beside the NAM slots (`ir-marks`) as before.
5. Back to the NAM tab: numbers still there; select a row, then a NAM block: the selection follows as in test 3a.
6. Afterwards: close HX Edit; keep the log. If any step fails, note whether the log said `plain` or "timed out".

**Floor test, slice 5f-3, 2026-12-06** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; launched with `launch-traced.sh`, `HX_UNBOUND_MAC_TRACE=1`; the UI driven by
Claude through computer use; one read-only second Frida client, no hooks). Run 1 on the build from 92efa8b, run 2 on
the same build with the trace fix below.

| Test | Steps | Result |
|---|---|---|
| 1. Start-up hold | Launch traced | **Pass**: "waits for the hooks (up to 15000 ms)", then "released by the hooks after 769 ms" (run 2: 697 ms); `startupHold` `released`; no "timed out"; window opened normally; no script error in either log |
| 2. Swap at start-up | — | **Pass**: `nam-list` `built-as-ir-list` 1.2 s after the release (both runs) |
| 3. Test 2's numbers | NAM tab | **Pass**: the 11 captures numbered 1–11 (slots 1–11 are all filled, so slot and row numbers coincide here). Run 1 recorded `plain`: **a fault of the new record, not of the list** (below). Run 2: `numbered` |
| 4. IR tab | IRs | **Pass**: rows numbered 1, 2, 3… through 31; slots 1–11 marked (`ir-marks` 11) |
| 5. Back to NAM | NAM tab again | **Pass**: numbers still there. Following a NAM block **not re-run**: preset 01A has no NAM block, and the preset was left unchanged (passed as 3a in the slice 5 session) |
| End | Quit HX Edit (both runs) | Closed; no error in either log |

- **The NAM list is the swap's** (*memory read*, run 1, a second client calling only `GetParent` / `FindChild`, no hooks):
  from the IR list up to the library root, `FindChild('nlst')` is an `HXLibrarianListBox` (vtable named by
  `DebugSymbol`) with mode +0x21c = 1, the same class and mode as `ilst`. In slice 5 it was a plain `XGListBoxWidget`
  in mode 0. (A heap scan for the two vtables found `plst`, `ilst` and `flst` but missed `nlst`; the tree walk is the
  reading that counts.)
- **Why run 1 said `plain`** (*experiment*, the throwaway program): a Frida `retval` kept past its `onLeave` reads
  `0x0` afterwards; a copy (`ptr(retval.toString())`) keeps the value. The view kept `result` itself, so the comparison
  at the NAM-tab switch was against null. Fix: `namListBuilt = ptr(result.toString())` (test updated); run 2 recorded
  `numbered`.
- Not settled here: numbers that differ from row numbers (a gap between filled slots) were not seen, because slots 1–11
  are contiguous. Hypothesis unchanged: `numberRowsBySlot` writes the slot (it ran for the IR list's class before).
- The hold is settled: test 2's empty numbers are fixed. Left open from slice 5: 7a (preset header; Clear refused),
  6b, 6d. The Floor still has the 5f-2 captures in slots 10 and 11.

**Slice 7a, 2026-12-06: done, offline (not yet run in HX Edit; the Floor check is below).** The loaded preset's header
on macOS. Labels as in 5f-2: *disassembly* (otool of HX Edit 3.82, `92d22d28…`), *code*, *hypothesis*.
- **Why `no-header`** (*disassembly*): the 5b/5c read took the editor service's last incoming packet (editor +0x260,
  its +0x60). That buffer holds whatever packet came last, so the preset's header is long gone by the time the view
  reads it, 1.5 s after a load. On the Floor, the read failed after every load and at every start.
- **Where HX Edit 3.82 for Mac keeps the header's contents** (*disassembly*, `MAC_VIEW_LAYOUT_EVIDENCE.presetHeader`, 19
  instructions):
  - Position: `handleDeviceNotify_PresetLoaded` calls `HelixEditBufferContext::setCurrentPresetIndex(setlist,
    preset)`, which stores them at context +0x7c8 / +0x7cc (-1 when none); `getCurrentPresetIndex` reads them back,
    and `HelixEditorLibrarian::getDevicePresetIndex` does so under the editor's lock (+0x248) through the context at
    +0x228.
  - Name: `HelixEditBufferContext::getMetaData(key)` is the preset's (+0x60) `GetProp(group 2, key)` under the
    context's lock (+0x30). `L6EdLibPresetV5::GetProp` walks the groups from preset +0x20: node key +8, children
    +0x68 / +0x70, and the `L6EdLibParamGroup` at node +0x18, the same group shape the view's tree reader reads.
  - Not used: `HelixEditorService::getCurrentPreset` / `getPresetName` ask the device (a command), so the view never
    calls them; the context's +0x7b8 string is the preset's `l6device://…/preset/%d/%d` address, not its name.
- **The fix.** The Mac layout's `presetHeader(editor, lock)` answers `{setlist, preset, name}` itself. It takes the
  editor's lock, reads the position (null when -1, or past setlist 31 / preset 255), then takes the context's lock
  and reads the name from group 2's `"name"`. The name is `''` when it can't be read or is over 48 characters; the
  position still stands. The group tree is searched in full (bounded at 64 nodes, cycles stop), not by
  `L6Variant::compare`'s order. `nam_view.js` `currentPresetHeader` passes the view's try-lock and releases what it
  took in reverse. A busy edit buffer gives no header yet (the callers already try again); any other error still
  reaches the caller. A non-pointer answer is taken as the header; Windows' packet (a pointer) is unpacked as before.
- *Hypothesis* (`presetName`, the only new one): group 2 is the preset's metadata and its name key is `"name"`.
  `GetProp` answers group 2's `"device"` and `"device_version"` itself, the keys of a `.hlx` file's `meta` object,
  whose name key is `"name"`. With a wrong key the header still gives the position, and the record shows the name as
  empty.
- **The NAM tab's Clear refusal (5f-2, 5c) is a separate question.** Its alert's reason comes from the strict
  preset read (`presetIrSlots`); the logged "unsupported-global-mode" is most likely `unsupported-global-node` misread,
  since no such reason exists in the code. The header does not feed that check. The Floor check below records the
  reason; if Clear is still refused, that is its own slice.
- Guards: `tests/test_mac_preset_header.py`. Node replays over an arm64 heap of the read:
  - position and name, under the editor's lock then the context's
  - no preset (the metadata not read), no context, an out-of-range position
  - no metadata, no groups, no name, a long name, a non-text name, string-keyed groups
  - a cyclic group tree, and group 2 on either side of another group

  The view's read: a position is the header and its locks are released in reverse; a busy edit buffer is no header;
  other errors pass through; the Windows packet is unpacked as before. The evidence: position and lock *disassembly*,
  name key *hypothesis*, no packet read left. `test_native_mac_layout.py`: the hypotheses are now `managerBusy` and
  `presetName`, and its replay reads the position; the 19 words are checked in the installed HX Edit. The fixture
  gains 5 symbols from `nm` and loses `handleInPacket` (no longer referenced). Windows: `test_native_win.py` and the
  TONE3000 import replay pass unchanged.
- Checked: suite 1,305 passed, 49 skipped; the Mac build passes. HX Edit not launched for this slice.

### Floor check, slice 7a (run 2026-12-07, results below the list)

On the owner's Helix Floor with the **third-party NAM Lite build from 3.80.0** (not stock 3.80); build from the 7a
commit, launched with `src/build/mac-trace/launch-traced.sh LOGFILE` (`HX_UNBOUND_MAC_TRACE=1`). No second Frida client
hooks anything the view hooks (reading memory is fine). Change no preset content and save nothing.
1. Start-up: `startupHold` `released`, no hook error. Within a few seconds the log has a `presetUsage` record with the
   loaded preset's `setlist`, `preset` and `name` (01A "AC30 WT IR" → setlist and preset as HX Edit numbers them), and
   **no** `no-header`.
2. Load another preset in HX Edit's Presets list (one click): a new `presetUsage` record with its position and name,
   matching HX Edit's preset name box. Load it from the Floor's own switches too: the same.
3. The name: if `name` is empty while the position is right, the `"name"` key hypothesis is wrong. Note it, then read
   group 2's keys with a read-only second client (no hooks).
4. Clear's reason: NAM tab → select the 5f-2 copy in slot 11 → Clear → HX Edit's prompt → Yes. Either it clears (the
   preset doesn't use slot 11), or note the alert's exact reason in brackets (expected: the strict read's, not
   `no-header`). Only slot 11's copy, never a capture from the scan.
5. Afterwards: close HX Edit; keep the log.

**Floor test, slice 7a, 2026-12-07** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; build from cc38acc launched with `launch-traced.sh`, `HX_UNBOUND_MAC_TRACE=1`;
the UI driven by Claude through computer use; two read-only second Frida clients, no hooks, no locks, no calls into
HX Edit). A first launch had no Floor on USB (logged "Floor not on USB at launch"); it was closed and relaunched with
the Floor connected. Labels as in 5f-2: *memory read*, *disassembly*, *code*.

| Test | Steps | Result |
|---|---|---|
| 1. Start-up | Launch traced (01A "AC30 WT IR", setlist "Worship - Guitar") | **Pass**: "released by the hooks after 741 ms", `startupHold` `released`, no hook error; `presetUsage` setlist 2, preset 0, slots [30, 31], 8.8 s after the release; no `no-header` |
| 2a. From HX Edit's list | Double-click 01C, then 01B | **Pass**: `presetUsage` 2 / 2 slots [] and 2 / 1 slots [3], each 1.5–2 s after the load |
| 2b. From the Floor | Owner's footswitches: 01A, then 01D | **Pass**: back on 01A no new record (its entry was unchanged, and the view sends only a changed one); 01D gave `presetUsage` 2 / 3 slots [] |
| 3. The name | Read at each load with a second client, where `presetHeader` reads it | **Pass**: group 2's `"name"` was "AC30 WT IR", "New Preset", "Manual Preset", "AC30 WT IR", "New Preset", each matching HX Edit's name box |
| 4. Clear's reason | NAM tab → row 11 (the 5f-2 copy) → Clear → Yes | **Refused**: "Could not check which IR slots the current preset uses (unsupported-global-node)… Nothing was deleted." Not `no-header`. The copy stays in slot 11 |
| End | Quit HX Edit | Closed; no error in the log |

- **The header is read where HX Edit keeps it** (*memory read*): the position at context +0x7c8 / +0x7cc matched every
  load (setlist 2 is "Worship - Guitar", preset 0 = 01A), and the `presetName` hypothesis holds: group 2 holds
  `"name"`. On the loaded presets group 2 also had `build_sha`; HX Edit's empty buffer before the Floor connected had
  `application`, `appversion`, `build_sha`, `modifieddate` and `"name"` = "New Preset" (position -1 / -1, no header).
- **The checklist expected the name in the log; it never is** (*code*): `start-hx-edit-nam-macos.py` `view_message`
  drops `name` (and `text`, `path`, `file`, `files`) from every traced record, so `trace.log` holds no preset names.
  The name was checked with the second client instead.
- **Presets load with a double-click** in HX Edit's list here; a single click on an already selected row opens its
  rename field. One did; it was closed with Return, name unchanged ("Manual Preset"), Undo still greyed.
- **Why Clear is refused** (*memory read*: the strict reader of `nam_view.js`, lines 16–160 unchanged, replayed by a
  second client on 01A without locks): the variant read passes; `presetIrSlots` refuses at the global nodes. 01A has
  `irUuidTable` (128 keys) and `controller`, neither in the reader's metadata list, and `footswitch` with nested
  values (`dsp0`, `dsp1`) where scalars are allowed. Any one of them gives `unsupported-global-node`. The 5f-2
  log's "unsupported-global-mode" was this reason misread; no such reason exists in the code. The NAM tab's Clear
  (`clearIrSlots`) uses the strict reader; the Workbench's `clearSlotsChecked` already uses the lenient one.
- **Also seen** (*memory read*, HX Edit's empty buffer before the Floor connected): the strict read refuses there
  earlier, `unsupported-variant-7`. HX Edit for Mac stores `@guitarpad` as tag 7 and the snapshots' `@ledcolor`,
  `@pedalstate`, `@tempo`, `variax`'s tunings and split/join `@position` as tag 6, tags the shared reader does not
  read (it knows 4, 5, 8–13). On 01A from the Floor every value read, so this only touches the empty buffer.
- One stray click: the click that closed the alert also reached the Amp's Bass slider (3.1 → 2.7); undone with HX
  Edit's Undo ("Undo Set Parameter"), Bass back at 3.1, the Edit menu then "Nothing to Undo". Nothing was saved.
- 7a is settled. Clear's refusal is its own slice (the strict preset reader's global nodes, shared with Windows):
  decide whether `irUuidTable`, `controller` and a nested `footswitch` are read (an IR's UUID table may hold slot
  references) or the NAM tab's Clear moves to the lenient reader as the Workbench's did. Left open: 6b, 6d, 7b. The
  Floor still has the 5f-2 captures in slots 10 and 11.

**Slice 7a-2, 2026-12-07: done, and checked on the Floor the same evening.** The strict preset reader reads a Floor
preset's per-block global nodes instead of refusing them (owner's decision: read them properly, not fall back to the
lenient reader). Shared code (`nam_view.js`), so Windows gets it too. Labels: *experiment* (a survey of the 166 `.hlx`
files on the owner's Mac, read as data), *code*, *memory read*.
- **The shapes** (*experiment*): `footswitch` dsp → block → `{@fs_index, @fs_label, @fs_enabled, @fs_ledcolor,
  @fs_momentary}`, plain values only, never a slot. `controller` dsp → block → parameter → `{@controller, @min, @max,
  @cc, @snapshot_disable}`. Every block either names is in that DSP's signal flow (612 controller and 1,159
  footswitch entries). `irUuidTable` `"000"`–`"127"` → a 32-digit hex UUID or `""` (40 files): the whole IR library
  at the preset's save, every slot, so it says nothing about which slots the preset plays. None of the 58 IR blocks
  surveyed has a controller on its `Index`, but HX Edit allows one, and then the block plays every slot in between.
- **The reader** (`presetIrSlots`): `irUuidTable` is accepted when every key is a slot index 0–127 and every value
  text; `controller` and `footswitch` when every dsp is `dsp0` / `dsp1`, every block is in its signal flow and every
  field is a plain value (controllers: each parameter a record of plain values). A controller on an IR parameter adds
  every slot from `@min` to `@max`, either way round; a bound that is not a slot 1–128 is `invalid-slot-value`. Any
  other shape, and any global node it does not know, is still refused, and the reason now names the node:
  `unsupported-global-node (irUuidTable)` and so on. `footswitch` left the plain metadata list (its values are nested).
- **The lenient reader** (`presetIrSlotsLenient`: the record of opened presets, the Workbench's Clear) counts a
  controller's range too, up to its `last`; a bad range is skipped there, as it skips anything it cannot read.
- `slotRefsBeside` (a version swap's count of the slot's other uses) counts a controller range over the slot as one
  use, leaving out the selected block as it does its value (follow-up commit; `tests/test_version_slots.py`).
- Not changed: the tag 6 / 7 values of HX Edit's empty buffer (7a's log) still stop the strict read there; no Floor
  preset showed them.
- Guards: `tests/test_clear_protection.py` (a preset shaped as 01A reads, empty nodes read, controller ranges both
  ways, bad bounds, every malformed shape and unknown node refused with its name) and the lenient replay in
  `tests/test_floor_memory.py`. Suite 1,308 passed, 49 skipped.

**Floor test, slice 7a-2, 2026-12-07** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not
stock 3.80; macOS 27.0.1; HX Edit 3.82 arm64; the build from this slice's working tree, launched with
`launch-traced.sh`, `HX_UNBOUND_MAC_TRACE=1`; the UI driven by Claude through computer use; one read-only second
client, no hooks, no locks).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (Floor on 01D) | **Pass**: released after 730 ms; `presetUsage` 2 / 3; no hook error |
| The reader on 01A | Load 01A from HX Edit's list; replay the new `presetIrSlots` from a second client | **Pass**: slots [30, 31], the same as the record's (*memory read*) |
| Clear | NAM tab → row 11 (the 5f-2 copy) → Clear → Yes (Return) | **Pass**: cleared, no alert; the NAM list 10 rows, `ir-marks` 11 → 10. The preset untouched (Undo greyed) |
| End | Quit HX Edit | Closed; no error in the log |

- HX Edit's prompt was answered with Return (its default button) this time: 7a's stray slider click came from a click
  on an alert's button.
- Left on the Floor: the imported capture in slot 10 (5f-2); slot 11 is empty again. Left open: 6b, 6d, 7b.

**Slices 6b and 6d, 2026-12-07: done, Floor-checked.** Each fact is labelled: *experiment*, *memory read*, *code*,
*Floor*.
- **6b: no event reached the view at all, so leaving the window was not the cause.** With a temporary trace at the top of the
  view's `onEvent` listener, no press was ever reported (*Floor*). Read from a second client
  (`pane-host-macos.dylib` statics, *memory read*): the handler pointer set, `installed` 0, the original `sendEvent:`
  NULL. `hx_ui_set_handler` gave up when `NSApp` was nil (*code*), and since 5f-3 the hooks install under the start-up
  hold, from Frida's thread, before `NSApplicationMain` has made `NSApp`. Nothing retried. So the sidebar drag, its
  double click and the resize cursor were all dead on the Mac (6a's pass in slice 5 came before 5f-3's hold).
- **Fix 6b** (`window_host_macos.m`): the swizzle and the window notifications moved into `Install()`. When `NSApp`
  does not exist yet, `hx_ui_set_handler` (now callable from any thread) installs on
  `NSApplicationWillFinishLaunchingNotification` (posted on the main thread before the first event is sent) and
  answers 1. Test: the probe's `HX_PROBE_EARLY=1` run sets the handler from another thread before `NSApp` exists, then
  finishes launching: the posted click arrives, and a swallowed press never reaches the app (failed before the fix
  with `installed` 0).
- **What the drag gets outside the window** (*Floor*, temporary trace): left-mouse-dragged events below the window's
  bottom edge arrive for HX Edit's window with window-relative XG points (y 966–975, past the content height), and
  the width follows. AppKit sends a press's drags to its window as 5c-2 assumed. The window fills the DELL display, so
  "past the right edge" cannot be reached. The width also stops at its 600 cap well inside the window. The check
  drags below the window instead.
- **6d: the Mac caption was never measured.** `captionSpace` measured only beside the NAM categories' padlock, and the
  Mac passes no `namCategory`, so only `friendlyNamCaption`'s glyph estimate (room 21) applied. On 01B's NAM A2 Lite
  block it cut HX Edit's "3: TF JTM50 3 - Normal 9080 390e63" (200 units by Roboto 12) to "3: TF JTM50 3 - Norma…"
  (132) in a Model menu 227 units wide (*Floor*, temporary trace).
- **Fix 6d** (`nam_view.js`): `fitNamCaption(caption, measure, fit)`, top level. Without a padlock the room is the
  value menu's own (its width less the 12-unit right margin and a 4-unit gap), and the caption starts from an
  estimated room of 64 and is shortened until it measures within it. Beside a padlock nothing changes (never longer
  than the estimate's 21; 19 when unmeasured). This also applies to Windows NAM blocks without a padlock (a plain
  NAM A2 Lite, or a build without the categories), which were estimate-only before. Test: Node replay in
  `tests/test_floor_inventory_js.py` (fails without the function).
- Suite 1,311 passed, 49 skipped.

**Floor test, slices 6b and 6d, 2026-12-07** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**,
not stock 3.80; macOS 27.0.1; HX Edit 3.82 arm64; the clean build from this slice's working tree (no temporary
trace), launched with `launch-traced.sh`, `HX_UNBOUND_MAC_TRACE=1`; the UI driven by Claude through computer use with
full-screen control; earlier diagnosis runs used temporary traces and one read-only second client, no hooks).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (Floor on 01B, saved `sidebarWidth` 387 from a diagnosis run) | **Pass**: no hook error; the first click restored the width to 387 |
| 6d. Caption | 01B's NAM A2 Lite block (slot 3), its Model row | **Pass**: "3: TF JTM50 3 - Normal 9080 390e63", whole; `caption-fit` width 200, space 211, padlock false |
| 6b. Drag outside | NAM tab; press on the sidebar's edge, drag below the window's bottom edge, right to the cap and back left | **Pass**: the sidebar follows the whole way outside the window (grows to 600, shrinks back) |
| 6c. Release outside | Release below the window; move back in, no button | **Pass**: the drag ends there; the sidebar stays; `sidebarWidth` 492 saved |
| Reset | Double-click the sidebar's edge | **Pass**: back to the minimum, 220 saved (as before the session) |
| End | Load 01A again (double-click); quit HX Edit | Closed; no error in the log; no preset changed (Undo greyed throughout), nothing saved on the Floor |

- Not checked: a name too long for the menu's room on the Mac (shortened with "…"); the Floor has no such capture
  and picking another changes the preset. The Node replay covers it.
- Left on the Floor: the imported capture in slot 10 (5f-2); slot 11 is empty. Left open: 7b.

**Slice 6 split** (2026-12-07): 6-1 the slot check's host (connection watch, Floor memory, the slot check on); 6-2 the
library page in the pane; 6-3 the versions' slot rules. (Numbered 6-1… so they are not taken for tests 6a–6d.)

**Slice 6-1, 2026-12-07: done, Floor-checked.** The slot check runs on the Mac.
- `device_watch_macos.py`: the Floor's USB presence from IOKit's registry (`IOUSBHostDevice`, vendor 0x0e41, product
  0x4248, as `ioreg -p IOUSB` shows the Floor). It counts and never opens the device. `MacNotifications` polls the count
  every 0.5 s and reports rises as arrivals (0) and falls as removals (1), as the Windows PnP callback does, so
  `ConnectionWatch` runs unchanged. A failed first read fails the registration (the watch then says not ready).
- `NavigationHost` takes the platform's `presence` (Windows' PnP list by default) and `tone_events` (`tone_macos.js` has no
  `toneDeviceChange` listener; Windows keeps posting it).
- `floor_host_macos.py` `MacFloorHost`: the library, Floor memory (read at launch, kept from `favoriteSlot`,
  `slotMemory`, `presetUsage`), the view options `nam_view.js` reads (`nativeDiscovery`, `payloadMetadata`,
  `rememberedSlots`, `presetUsage`, `favoriteSlots`), the slot check's config as Windows' navigation mode has it (a fresh
  `request`, `repeat`, `automatic`, `requireHostMonitor`) and `NavigationHost` on the Mac watch. Records structure only
  (no names, paths, tokens). A failing handler is logged, never raised into Frida's message thread.
- The Mac launcher composes the slot check with those options, attaches the host before the script loads, starts the
  watch once the hooks are in and closes it at the end. Without a host (an unreadable catalog, say) HX Edit runs as
  before, and a start-up notice says the slots cannot be checked. `view_message` no longer drops Floor memory.
- Guards: `tests/test_device_watch_macos.py` (arrivals and removals, presence is exactly one Floor, failures,
  `ConnectionWatch` on it, a real IOKit read), `tests/test_floor_host_macos.py` (options from memory, config, the host
  on the Mac watch without tone events, routing, structure-only records, a failing handler), the launcher's order of
  attach / load / start, and the stand-in install of the composition with the slot check and memory options on.
  Suite 1,330 passed, 49 skipped.

**Floor test, slice 6-1, 2026-12-07** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; the build from this slice's working tree, launched with `launch-traced.sh`,
`HX_UNBOUND_MAC_TRACE=1`; Claude drove the UI through computer use; no second client).

| Test | Steps | Result |
|---|---|---|
| IOKit | `iokit_count()` with the Floor on USB | **Pass**: 1; `floor_presence()` true |
| Start-up | Launch traced (01A), no Floor memory yet | **Pass**: `libraryConnectionGuard` ready, generation 0; `automaticSlotStatus` `verification-needed`; no error |
| First check | NAM tab | **Pass**: `verification-requested`, then slots 1–10, 30 and 31 exported and checked one by one (about 0.5 s each, `librarySlotEvidenceResult` accepted); `floorInventory` `verified` with 10; `complete`, checked 12. The NAM list shows the 10 captures with their numbers |
| 7b. managerBusy | (the inventory flush reads it before it renders) | **Pass, idle case**: the flush ran at once after the check (no busy retry loop) and filled the list. Not observed: a flush during an export |
| Floor memory | Quit; `floor-memory.json` | **Pass**: 12 slots and 1 preset remembered (counts only read) |
| Second launch | Launch traced again; no click | **Pass**: `complete`, checked 12, `verified` 10 from memory, with no export, 2.7 s after the preset report |
| End | Quit HX Edit | Closed; no error in either log; no preset changed, nothing saved on the Floor |

- Not checked: unplugging the Floor while HX Edit runs (`hostDeviceChange` not ready, then ready at a new generation).
  It needs the owner at the Floor.
- Before 6-1 the NAM list showed the launch scan's names at once. With the slot check on, as on Windows, it shows only
  verified captures, so the list is empty until the first check finishes (about 10 s on this Floor) or memory answers.
- Left open: 6-2, 6-3. 7b's busy case comes with Use on Floor.

**Slice 6-2, 2026-12-08: done, Floor-checked.** The NAM library page opens in the pane from the NAM tab.
- **Finding (code):** the Mac copy had no way in. On Windows the library's "All captures" is the rich sidebar's
  (`nam_sidebar.js` → `openExpandedLibrary`, in its own WebView2 window); the old `nall` footer under the NAM list is
  taken out by `nav_resources.library_navigation_xml`. The Mac copy has neither. **Decision:** a Mac-only footer,
  `prepare_editor_macos.library_footer_xml` (after `patch_library`): an ALL CAPTURES pushbutton `nall` under the NAM
  list (list and empty message end 26 px higher). `nam_view.js` already turns a `nall` click into `libraryOpener`.
  Windows unchanged.
- `nam_view.js`: one read-only method, `libraryDockPanel()`: PRVW in the editor view (nav_banner.js `dockPanel()`'s
  panel), UI thread only. Not used on Windows.
- `tone_macos.js`: `toneLibraryOpen` opens a library session (`navigation`, `library`) docked over PRVW, as the .pyw's
  `setLibraryOpener` does (`toneView.openBrowser(window, {library: true, dockPanel})`); a pane already open is brought to
  the library; no window or no room opens nothing and traces why. The session tells the slot check
  (`setBrowserSessionActive`, and `toneLibraryVisibility` → `setLibraryBrowsing`, as tone_view.js does). With no block
  bound on the Mac yet, the page keeps Preview / Load / Use off and `toneLibraryCommand` refuses everything but close.
- `pane_host_macos.m`: the tone pane's card view gets `window.chrome.webview` (library_card.html's only host), the
  whole pane for a library card (tone_browser.cs `DetailHeight`), and keeps `dialog:*` / `dragStart:` to itself
  (tone_browser.cs `HandleCardAction`).
- Launcher: TonePreview gets the Floor host's library, `payload_callback` and `slot_usage` (MacFloorHost
  `payloads_changed`, `slot_usage`); `toneFocus` now reaches it (a second click on an open pane). Without a host there is
  no library and TONE3000 runs as before. Note: with a library, TONE3000's card now has its "NAM library" button (as on
  Windows); not checked on the Floor.
- Build ships `library_card.html` and `floor_packs.js` (the latter found missing at the Floor check, below).
- Guards: `tests/test_mac_library_page.py` (the footer on the installed HX Edit's `librarian.xml`, once only, refused
  on an unpatched one; the wiring; every file render_library reads is shipped; the session's open / focus / refusal
  messages and command rule; the bridge forwards to the view; the Floor host's slot usage); `test_pane_host_macos.py`'s
  probe drives a library card through `window.chrome.webview` (only the session's action comes out) at the pane's full
  height, 48 for a plain card. Suite 1,346 passed, 49 skipped.

**Floor test, slice 6-2, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; the build from this slice's working tree, launched with `launch-traced.sh`,
`HX_UNBOUND_MAC_TRACE=1`; Claude drove the UI with full-screen computer use; no second client).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01A), Floor on USB | **Pass**: `complete`, checked 12, `verified` 10 from memory |
| Footer | NAM tab | **Pass**: the 10 captures with their numbers; ALL CAPTURES under the list |
| Open (first build) | ALL CAPTURES | **Fail**: the session started, `render_library` stopped: `floor_packs.js` not in the build. Fixed (DATA_FILES, a test), rebuilt, relaunched |
| Open | ALL CAPTURES | **Pass**: the library page over the parameter pane (search, filters, Import, TONE3000, Preview, Load on Floor, X); `library-shown` sent to the slot check. It lists no captures: this Mac's library has 0 entries (the Floor's 10 came in through HX Edit's Import, which keeps nothing on the computer), so "No captures kept on this PC" is right |
| Close / open again | X; ALL CAPTURES; X | **Pass**: closes, opens again (`library-shown` again), closes |
| End | Quit HX Edit | Closed; no traceback or error in the log; Undo greyed throughout, no preset changed, nothing saved on the Floor |

- **Experiment, 6-1 left open:** the first launch was made with the Floor not on USB (`libraryConnectionGuard` ready,
  generation 0, `disconnected`); the Floor was plugged in while HX Edit ran: guard ready at **generation 1**, then the check
  completed with 10 verified. The arrival half of `hostDeviceChange` passes; a removal while running is still not checked.
- Not checked: the page with captures in this Mac's library (their slots and pictures): none are kept here, and adding
  some changes the owner's library. TONE3000's new "NAM library" button. The page's wording says "PC" (Windows' text).
- Left open: Preview / Load / Use from the page need a bound block on the Mac (tone_view.js's target binding); 6-3.

**Floor re-check after merging upstream `main`, 2026-12-08** (`07bbe08`: v0.8.1 and #49, which change `library_card.html`,
`tone_preview.py` and `nam_library.py`; same Floor, owner's **third-party NAM Lite build from 3.80.0**; the build from
`bc47888`; launched traced; full-screen computer use). Start-up: `complete`, checked 12, `verified` 10. NAM tab → ALL
CAPTURES: the page opens over the parameter pane (`library-shown`), X closes it, it opens again (`library-shown`) and
closes. Quit: no traceback or error in the log; Undo greyed throughout, nothing saved on the Floor. **Pass.**

**Slice 6-3, scope (2026-12-08, from the code before coding).** The versions' slot rules: `nam_view.js`'s version
round (`versionRoundPlan`, `versionRoundWords`, `noteRound`, `roundSaveRead`, `runRoundWork`).
- **What the round does** (*code*): a round runs from a preset's load or save to the next. *Save*
  (`EditBuffer_PresetSavedToDevice`, read 600 ms later): slots Put on block of a version filled that the saved preset no
  longer plays, and slots it played before that now hold another version of a capture it plays now, are cleared with
  HX Edit's Clear (`clearSlotsChecked`). *Discard* (another preset loaded unsaved): the filled slots neither preset
  plays. Only when the slot was read back holding that version and no opened preset or favorite uses it; never 128.
  It ends with `versionRound` `done` and a sentence ("Saved. Slot 34 (Light) was cleared: nothing else uses it.").
- **Already live on the Mac** (*code*): all of it. It is shared `nam_view.js`; `editorNotification` (5c), `ui.onEvent`
  (6b), `slotHolder`, `slotUsers` and `clearSlotsChecked` (7a-2's Clear) are on the Mac adapter. The library's
  `versionSlots` (`nam_library.py`) come with 6-1's `MacFloorHost`. No `versionRound` has ever been traced on this Mac
  (no save yet).
- **What the Mac cannot do yet** (*code*): fill a round. `noteVersionFill` is called only by `tone_view.js`'s Put on
  block of a version (Windows' bound target); the Mac makes no versions (phase 4) and binds no target. So a discard
  never has work, and a save can clear only through its second rule: a block moved from the slot of a capture's
  original to a slot holding a version of it (made on Windows), then saved. That needs library entries with versions;
  this Mac's library has none.
- **The gap** (*code*): Windows shows the `done` sentence on the Workbench (`.pyw` → `workbench.notice`). The Mac has
  no Workbench, and `view_message` only traces it (without the text), so a save that clears a slot says nothing.
- **6-3 does:** the Mac launcher shows a non-empty `done` sentence in an informational alert beside HX Edit (as its
  other notices), still keeping the text out of `trace.log`. Mac-only (`start-hx-edit-nam-macos.py`); Windows unchanged.
- **Floor check:** start-up; load another preset and back (a discard with nothing filled: no work, nothing cleared);
  a save of the loaded preset unchanged, only with the owner's agreement (the round's `done` with nothing cleared,
  and no alert). The clearing itself is not reachable on this Floor (no versions in the library); the Node replays in
  `tests/test_version_slots.py` cover the rules.

**Slice 6-3, 2026-12-08: done, Floor-checked.** The version round's sentence is said on the Mac.
- `start-hx-edit-nam-macos.py`: `view_message` hands a `versionRound` `done` with a non-empty `text` to
  `version_notice`, an informational alert beside HX Edit (`dialog(..., note=True)`: `as informational`, off Frida's
  message thread). The trace still leaves the text out; any other stage, an empty or non-text sentence shows nothing; a
  failing alert is printed, never raised into Frida's thread. Start-up notices stay critical alerts. Windows unchanged
  (no file Windows runs changed; `tests/test_windows_untouched.py` passes).
- Guards: `tests/test_mac_version_round.py` (shown and kept out of the trace, nothing else shown, a failing alert, the
  alert's kind, the view's `done` message carries `text`). Suite 1,434 passed, 53 skipped, 1 failed (the known
  `test_workbench_floor_send`, no Tk).

**Floor test, slice 6-3, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; the build from this slice's working tree, launched with `launch-traced.sh`,
`HX_UNBOUND_MAC_TRACE=1`; Claude drove the UI with computer use, full-screen for the list and the save; no second
client).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01A), Floor on USB | **Pass**: hold released after 803 ms; `complete`, checked 12, `verified` 10 |
| Discard, nothing filled | Double-click 01B, then 01A | **Pass**: both loaded; no `versionRound` message (no round work), nothing cleared; the slot check re-ran to `verified` 10 each time |
| Save, unchanged | File → Save Preset on 01A as loaded | **Not possible**: HX Edit greys Save Preset while the preset has no edit (background and in front) |
| Save, zero-net edit | (owner agreed) the amp block's power off, then on (01A as before); Cmd-S | **Pass**: `EditBuffer_PresetSavedToDevice` → `versionRound` `done`, kind `save`, `cleared` [], `kept` [] 0.66 s later; no alert (empty sentence, no `osascript`); the name left italics |
| End | Quit HX Edit | Closed; no traceback or error in the log |

- **Experiment:** the save reaches the round on the Mac (`editorNotification` → `roundSaveRead` → `runRoundWork` on the
  UI thread → `done`). **Code:** the alert path is covered offline only: no save on this Floor can clear or keep a slot
  (no library entries with versions).
- **Change on the Floor:** 01A was saved once, with the owner's agreement, its content as before (the amp's power off and
  on again). HX Edit's undo history held the two toggles until quit. Nothing else saved.
- **Experiment:** HX Edit greys Save Preset for an unedited preset, so "save unchanged" needs a zero-net edit first.
- Left on the Floor: the 5f-2 capture in slot 10; slot 11 empty. Left open: the alert with a real sentence (needs a
  library entry with a version, made on Windows or after phase 4); a bound target on the Mac (Preview / Load / Use).

**Slice 6-4, scope (2026-12-08, from the code before coding).** A bound target on the Mac: Preview, Load on Floor and Use
on Floor from the library page (ALL CAPTURES) on the NAM block selected in HX Edit.
- **How Windows does it** (*code*, `tone_view.js`): a navigation session binds the NAM block selected in HX Edit
  (`selectedTarget` / `autoBindSelected` on every model-controller notification) and tells TonePreview with
  `toneTarget` {`session`, `version`, `bound`, `label`, `text`, `preview`, `quarantined`, …}. TonePreview turns the
  page's Preview (`can_audition`) and Load / Use (`can_install`) on while `bound`, and sends `targetVersion` with each
  command. `installPermanent`: Use = a slot read back holding the capture (`verifiedCaptureSlot`, waiting up to 10 s
  for a remembered slot's read back), else refused; Load = that slot, or a free slot 1–127 (never 128), uploaded
  (`importPreview`), registered, then set on the block; replies `usedSlot` / `loadedSlot`. Preview = `audition` into
  128, undone by `end` / `close`.
- **What the Mac has** (*code*, `tone_macos.js`): a library session with no block (`controller` NULL); every command
  but close refused (`toneLibraryCommand`). The TONE3000 pane's session already binds a block (the model controller
  the TONE3000 row was picked in) and has the whole audition path (`upload`, `apply`, `restore` by HX Edit's Undo),
  Floor-checked in slice 5. The launcher does not pass `toneTarget` to TonePreview.
- **6-4 does** (Mac-only: `tone_macos.js`, the launcher):
  - The library session binds the selected NAM block: the model controller from `setupModelList` (already hooked),
    when `modelSlot()` reads a slot (a NAM block is selected). Checked on the existing 125 ms layout poll, on HX Edit's
    thread; another block gives a new `version`. No rebinding while a preview plays. `toneTarget` is sent when what it
    says changes, as Windows sends it.
  - `load` / `use`: the original capture only. A version, or a request for another block model, is refused (the Mac
    makes no versions until phase 4 and has no model switch). Use: `verifiedCaptureSlot`, with the 10 s wait for a
    remembered slot; Load: that slot, else the first free slot 1–127, through `upload` and `apply` (the Mac's confirmed
    import and slot change); replies `usedSlot` / `loadedSlot`.
  - `audition` / `end`: the TONE3000 pane's audition path on the bound block; `end` undoes it (`restore`) and replies
    `ended`. `floorRemove` and `save` stay refused on a library session.
  - Launcher: `toneTarget` goes to TonePreview.
- **Floor check** (needs the owner's agreement: it adds a capture to this Mac's library and edits a preset): ALL
  CAPTURES with a NAM block selected → the page is bound, Preview / Load / Use on; Preview plays in 128, Stop undoes
  it; Load on Floor puts it in free slot 11 and on the block; Use on Floor on another NAM block; then Undo the preset's
  edits and clear slot 11 (or keep it, as the owner says).

**Slice 6-4, 2026-12-08: done, Floor-checked.** Preview, Load on Floor and Use on Floor from the library page on the
selected NAM block.
- `tone_macos.js`: `selectedController` (kept from `setupModelList`, dropped at `onViewWillDestroy`); `bindLibrary` on
  the layout poll (`toneLibraryBind`, `toneLibraryLabel`, `toneLibraryTarget`); `toneLibraryCommand` lets close, end,
  bind, audition, load and use run; `toneLibraryRequest` checks the bound block, its version and the original
  capture; `install` (Use: the read-back slot with the 10 s wait; Load: that slot, else the first free 1–127, behind
  `setWorkflowBusy`) and `place`; `end` undoes a preview (`restore`), replies `ended`. The bridge forwards
  `verifiedCaptureSlot`, `shownCaptureSlots`, `setSlot`, `inventoryBusy`, `setWorkflowBusy`, `profileLabel`.
- Launcher: `toneTarget` goes to TonePreview.
- **Found at the Floor check, fixed (both Mac-only):**
  - *Experiment / code:* TonePreview closed the library session as soon as the first `toneTarget` arrived. It hands the
    pane the payload with its own `session` (`browser.send('target', **payload)`), and `MacToneBrowser.send` built
    `dict(type=kind, session=…, **data)`: the duplicate keyword raised, the bare `except` marked the browser closed,
    the run loop ended and sent `close`. Seen as a blank first page and page clicks reaching nothing (temporary
    traces, removed). Fix: `{**data, 'type': kind, 'session': self.session}`.
  - *Experiment / code:* the page's Import (an `<input type=file>`) opened nothing: a WKWebView shows no file panel
    without a UI delegate. `pane_host_macos.m`: the card's `UIDelegate` runs `NSOpenPanel` (files or a folder, as the
    input asks; the catalog gets none). Not seen in 6-2 (Import was not tried there).
- Guards: `tests/test_mac_bound_target.py` (binding and versions, the target message, commands and request checks,
  the bridge, the wiring, the launcher route, the open panel, `MacToneBrowser.send` with a target's session);
  `test_mac_library_page.py` follows the new command rule. No file Windows runs changed (`tone_preview.py` held only
  temporary traces, removed). Suite 1,449 passed, 53 skipped, 1 failed (the known `test_workbench_floor_send`, no Tk).

**Floor test, slice 6-4, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; builds from this slice's working tree (with temporary traces while
diagnosing; the committed tree has none), launched with `launch-traced.sh`; Claude drove the UI with full-screen
computer use; no second client. The owner agreed to adding a capture to this Mac's library and editing a preset).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced, Floor on USB | **Pass**: `complete`, checked 12, `verified` 10 |
| Open (first builds) | 01B, its NAM A2 Lite block selected (slot 3; 01A has no NAM block); NAM tab → ALL CAPTURES | **Fail**: blank page, session closed at once (above); Import opened no panel. Both fixed, rebuilt |
| Open | ALL CAPTURES | **Pass**: page drawn, `toneTarget` bound (version 1), "Ready on the selected NAM block." |
| Import | Import → NAM files… → `AmpgSVTClassic_SweetSpot_FullRig.nam` (the owner's file) | **Pass**: "Added 1 capture to your NAM library on this PC. Nothing was put on the Floor."; one row |
| Preview | Select the row → Preview | **Pass**: `audition`, the gate accepted the file, the page says "Previewing. Nothing is saved yet." Preview again plays it again |
| End by close | The page's X | **Pass**: `close` undid it: Model back on 3, Undo greyed, nothing left in 128 |
| Load on Floor | ALL CAPTURES → row → Load on Floor | **Pass**: "Loaded into User IR 11; verifying capture content. Preset remains unsaved."; the NAM list's row 11; the slot check `verified` 11 |
| Use on Floor | Edit → Undo (Model back on 3) → Use on Floor | **Pass**: `use`, no upload: "Using the verified capture in User IR 11. Preset remains unsaved."; the block on 11 |
| Clean-up | X; Edit → Undo; select the reverb; NAM row 11 → Clear → Return | **Pass**: slot 11 cleared, `verified` 10; Undo greyed, the block back on slot 3 |
| End | Quit HX Edit | Closed; no traceback; nothing saved on the Floor |

- **Experiment:** clicking a NAM-list row while a NAM block is selected puts that capture on the block (an edit). The
  first Clear of row 11 did so; the slot protection then refused the Clear ("User IR 11 is used by the current
  preset… Nothing was deleted."); the edit was undone with HX Edit's Undo, and row 11 cleared with the reverb
  selected. HX Edit's clear prompt takes no Escape or Cmd-period; Return (Yes) was safe because the protection asks
  again.
- **Experiment:** the library page has no Stop of its own (on Windows a preview ends from the tray, the Workbench or a
  block change); on the Mac it ends when the page closes.
- Not checked: Use on Floor on a second NAM block (01B has one); the 10 s wait for a remembered slot; a version or
  NAM Pedal block (refused by design); a block change while previewing.
- Left: the SVT capture stays in this Mac's library (the owner's agreement covered adding it). On the Floor: the 5f-2
  capture in slot 10; slot 11 empty. 01B unchanged, unsaved edits undone.

**Slice 6-5, scope (2026-12-08, from the code before coding).** Remove from Floor on a library session, and 7b's busy
case (a library command while the slot check exports).
- **Remove from Floor, how Windows does it** (*code*): `library_card.html` posts `floorRemove:<id>:<key>` after its own
  confirm; `tone_preview.py` `floor_remove` takes the slots from the library entry (`irSlots` for the original,
  `versionSlots[key]` for a version) and sends `floorRemove` {identity, version, slots}; `tone_view.js` `floorRemove`
  checks each slot (1–127, at most 8, no repeats): read back holding that capture and version (`slotHolder`, `checked`),
  no preset known to use it (`slotUsers`: known, not the loaded one, no opened preset, no favorite), then HX Edit's own
  Clear (`clearSlotsChecked`), and replies `cleared`. No block is involved, and it is not held behind the export wait.
- **Remove from Floor is not reachable from the Mac's page** (*code*): the button lives in the Versions panel, drawn only
  when `can_optimize` and the capture has a version (`renderOptimize`). The Mac launcher passes no `optimize` (phase 4),
  and this Mac's library has no versions. Even on Windows, a capture with no versions shows no Remove from Floor for its
  original. Owner's decision (2026-12-08): port `floorRemove` into `tone_macos.js` now, tested offline; no change to the
  shared page. It becomes reachable on the Mac with versions (phase 4).
- **7b, how Windows does it** (*code*, `tone_view.js` `run`): every library-session command except `bind` / `target`
  first sets `setWorkflowBusy(true)` (no new slot-check export starts), then waits up to 12 s while `inventoryBusy()`
  (an export pending or discovery locked), else "The current device export has not finished. No new edit was sent.";
  the hold ends with the reply. Use's / Load's wait for a remembered slot's read-back lets the hold go for that wait and
  takes it again before anything is written.
- **The Mac's gap** (*code*, `tone_macos.js`): only Load's upload waits for the export and holds the check off. Use
  (`setSlot`), Preview (an upload into 128) and the Undo of a preview (`end` / `close`, which also clears 128) run at
  once, during an export, and the slot check may start a new one in the middle.
- **6-5 does** (Mac-only, `tone_macos.js`):
  - `floorRemove` on a library session, as `tone_view.js` does it, on HX Edit's thread; the bridge forwards
    `slotHolder`, `slotUsers` and `clearSlotsChecked`.
  - The export hold for every library command that edits: Preview, Load, Use, and End / Close when a preview is to be
    undone. Wait up to 12 s for `inventoryBusy()` to clear with `setWorkflowBusy(true)` taken, Windows' sentence on
    expiry; let go at the reply. Install's 10 s read-back wait lets the hold go and takes it again (as Windows). A Close
    with nothing to undo does not wait (it edits nothing; Windows waits there too).
- **Floor check:** start-up; Load on Floor of the SVT capture started while the slot check exports (load another
  preset, then Load at once): the trace shows the wait, then `loadedSlot`; Undo the block's edit; clear slot 11 from the
  NAM tab (reverb selected) so the Floor is as before. Remove from Floor is not reachable on the Mac's page (above).

**Slice 6-5, 2026-12-08: done, Floor-checked (the hold; Remove from Floor offline only).**
- `tone_macos.js`: `toneFloorRemove` (tone_view.js `floorRemove`'s checks and sentences, on HX Edit's thread; `original`
  or a known version key, slots 1–127, at most 8; every slot checked before any is cleared); `floorRemove` joins the
  library session's commands; the bridge forwards `slotHolder`, `slotUsers`, `clearSlotsChecked`.
- The export hold: `operate` takes it before a library command that edits (`toneLibraryHolds`: Preview, Load, Use, and
  End / Close of a preview still to be undone): `setWorkflowBusy(true)` first, then up to 12 s while `inventoryBusy()`,
  else Windows' sentence; let go before the reply. Install lets it go for the 10 s read-back wait and takes it again
  before `place` or the upload; Load's upload no longer takes the check itself. Traces: `toneTrace` `export-hold`
  `waiting` / `held` / `expired` (with ms), only when an export was under way.
- Guards: `tests/test_mac_floor_remove.py` (Node replays of every check, refusal and sentence against a fake Floor,
  Windows' wording kept, the bridge, which commands hold, the wiring order in `operate`, `hold` and `install`);
  `test_mac_bound_target.py` and `test_mac_library_page.py` follow the new command list. No file Windows runs changed
  (`tests/test_windows_untouched.py` passes). Suite 1,461 passed, 53 skipped, 1 failed (the known
  `test_workbench_floor_send`, no Tk).

**Floor test, slice 6-5, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; the build from this slice's working tree, launched with `launch-traced.sh`,
`HX_UNBOUND_MAC_TRACE=1`; Claude drove the UI with full-screen computer use; no second client. The owner agreed to
loading the SVT capture into slot 11, editing 01B unsaved, then undoing and clearing slot 11).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB | **Pass**: hold released after 832 ms; `complete`, checked 12, `verified` 10 |
| Load during the page's read, 1 | 01B's NAM A2 Lite block (slot 3); ALL CAPTURES; row → Load on Floor ~1.0 s after `library-shown` | **Pass**: `workflow-paused` (the hold stopped the read while it settled, before its export); no wait; "Loaded into User IR 11…"; on release `workflow-ended`, the check resumed and `verified` 11 |
| Clean-up 1 | Edit → Undo; X; reverb selected; NAM row 11 → Clear → Return | **Pass**: block back on 3, Undo greyed; slot 11 cleared, `verified` 10 |
| Load during the page's read, 2 | As 1, Load ~2.0 s after `library-shown` | **Pass**: the read had finished 50 ms before (`verified` 10); the hold took the check idle; loaded into 11. Clean-up as 1 |
| Load during the page's read, 3 | As 1, Load ~1.7 s after `library-shown` | **Pass**: `workflow-paused` again before the export; loaded into 11. Clean-up as 1 (Undo, Clear, Return) |
| Export wait (`export-hold` `waiting`) | — | **Not observed**: none of the three Loads found `inventoryBusy()` true. The read's export is the last ~0.5 s of a ~2–2.4 s pass; by hand the hold either paused it first or came after |
| End | Quit HX Edit | Closed. One `access violation` in `syncSelection` at quit (below); nothing saved on the Floor |

- **Experiment:** opening the library page requests a read of the Floor (`library-shown` → `verification-requested`,
  `verified` 2.0–2.4 s later); a Load that lands in its settling pauses it (`workflow-paused`) and the check resumes at
  the reply (`workflow-ended`), then verifies the new slot. No Load raced an export. **Code:** the wait itself (an
  export already pending) is covered by the offline wiring tests only.
- **Experiment, not from this slice:** at quit, `Error: access violation accessing 0x535 at syncSelection` from
  `modelDetach`'s `onEnter` (shared `nam_view.js`). The same error is in slice 5's logs `s5-10` and `s5-11` (at quit,
  2026-12-06), none in slice 6's. *Hypothesis:* the NAM list widget is freed before the model controller detaches
  during teardown, and `syncSelection` reads it. Harmless so far (HX Edit was quitting).
  **Code (after 6-5):** the stack maps to `syncSelection`'s `clearSelection(namList, …)` with `activeModel` already
  NULL, so `namList` was stale. `nam_view.js` does clear it in `listDestroyed`, as on Windows, but the Mac hooked only
  `HXLibrarianListBox`'s D1: its D0 (the deleting destructor, how a parent frees the list) runs the destruction itself
  and nothing calls D0/D1/D2 except through the vtable, so the hook never fired. Fixed in `native_mac.js` alone (D0
  hooked too, cited in `MAC_VIEW_OPERATION_EVIDENCE.listDestroyed` and the vtable evidence); `nam_view.js` and
  Windows unchanged. A Node replay of the view's own code checks the quit order.
  **Experiment (2026-12-08, after merging the fix, `001796b`; same Floor and firmware build):** a traced launch (hold
  released after 688 ms, `complete`), 01B with its NAM block selected, NAM tab shown (row 3 selected), then Quit HX Edit:
  closed with no access violation, traceback or error in the log. One quit only; the error came at some quits before
  (`s5-10`, `s5-11`, `s65-1`), not all, so this is a pass on the case that failed, not proof it cannot recur.
- Remove from Floor: not run on the Floor (not reachable from the Mac's page, scope above).
- Left on the Floor: the 5f-2 capture in slot 10; slot 11 empty. 01B unchanged (each Load undone with HX Edit's Undo;
  Undo greyed at the end). The SVT capture stays in this Mac's library.

### 2. TONE3000 to today's level (2–4 days, 1 session)
- Port `tone_view.js` (5,400 lines on Windows, 356 on Mac): the tray, previews on any NAM block, borrowing User IR 128
  and giving it back, recovery after a crash mid-preview.

**Phase 2 split** (2026-12-08, from the code before coding; waiting for the owner's confirmation).
- **The finding that shapes it** (*code*): Windows has two TONE3000 modes. `tone_view.js` without `profile.navigation`
  is the old tile mode (a TONE3000 row in the model list, `ensureEntry`; the session is the block the row was picked
  in; Close undoes). That is what `tone_macos.js`'s TONE3000 pane still is. Today's Windows product runs
  `--navigation` (`start.ps1`): a session bound to the NAM block selected in HX Edit (`openBrowser`, `autoBindSelected`,
  `publishTarget`'s `toneTarget`), with `strictPreview` and `lastPermanentSlot: 127` (`floor_reference.py`). The Mac's
  library session (6-4 / 6-5) is already a navigation session. So phase 2 is mostly: make the TONE3000 pane's session
  the same kind as the library session, then port the navigation mode's preview rules, endings and recovery into
  `tone_macos.js`. `tone_preview.py` (TonePreview) already has the whole navigation flow; it is shared and should need
  no change.
- **Differences** (Windows `tone_view.js` → Mac `tone_macos.js` today):
  1. *Session kind.* `openBrowser` starts `toneStart` with `navigation: true`; the target is the selected NAM block,
     rebound on every selection (`selectedTarget`, `autoBindSelected`, `bindSelectedTarget`), published as `toneTarget`
     (`publishTarget`: `bound`, `version`, `label`, `blockModel`, `blockSlot`, `preview`, `quarantined`, `ends`,
     `text`); commands carry `targetVersion`. Mac: the `OnWidgetNotify` replacement starts a tile-mode `toneStart` (no
     `navigation`) bound once to the block the row was picked in; TonePreview then shows tile mode (Save in any slot,
     its own replace question, no Load / Use).
  2. *Which blocks may preview* (`floorPreviewPlan`, `run`): only an existing NAM A2 Lite block on a permanent slot
     1–127 ("Select an existing compatible NAM block…"); a block on 128 is refused ("…still on the preview slot…");
     NAM Pedal and NAM Lite 16 / 14 blocks refused by `boundModel()` (the preset tree's `@model`). Mac: any block; an
     empty cell or another model gets a NAM A2 Lite inserted (`apply`, `chooseModel`); a Pedal / Lite block would get
     a full capture.
  3. *User IR 128 before a preview* (`floorPreviewPlan`, `audition`): empty, or a preview of ours by name
     (`ownPreviews`, from Floor memory, `previewOwned`), is used at once; anything else is asked once ("Slot 128 is in
     use. Replace it to preview?", reply `replace`), and never replaced while the preset uses it (`slotUse`). Mac:
     refuses unless 128 is empty ("Clear User IR 128…").
  4. *Giving 128 back* (`restoreOwnedPreview`, `slotGone`, `slotTaken`, `slotKept`): the block is set back to its own
     slot as a new edit (`setSlot(origin.slot)`), then 128 is cleared only when still ours and unused by the preset
     (`previewUse`), else kept and named as ours. The next tone does the same, then uploads (no Undo between tones).
     Mac: restores by HX Edit's Undo (at most 2 steps) and clears 128.
  5. *Save of an audition* (`run` save, `keepSaved`): upload to a free slot 1–127, register, put it on the block
     without Undo, clear 128 as in 4; TonePreview keeps it in the library (`mark_pending`). Mac: upload, Undo the
     audition, then apply the saved slot.
  6. *A preview that ends by itself* (`watchPreviewLeft`, `invalidate`, `autoEnd`, `releaseDetachedPreview`): an Undo
     or Model change off 128, another block, a snapshot or preset change ends it; on the same block it is restored as
     in 4, after a preset change 128 is cleared when ours and unused. Mac: the session is only marked invalid
     (`handleEdLibNotification`); Close then reports "Check User IR 128".
  7. *Crash or closed window mid-preview* (`rememberPreview`, `tonePreviewState`, `recoverLeftover`): Floor memory
     keeps {dsp, block, originalSlot, name}; the next launch puts that block back and releases 128. Mac: nothing is
     sent; `floor_host_macos.py` already stores `tonePreviewState` / `previewOwned` but `view_options` passes no
     `leftoverPreview` / `ownPreviews`.
  8. *Unconfirmed uploads and the connection* (`pendingTransfer`, `orphanTransfer`, `quarantined`, `connectionChanged`
     on `toneDeviceChange`, `queuedClose`, `abandonSession`): an upload not confirmed or a device change holds the
     session (no new edit until End); a Close during another step runs after it. Mac: an unconfirmed audition stays in
     `state.trial`; `NavigationHost(tone_events=False)`; a Close while a command runs is answered "no longer active".
  9. *Saving the preset while previewing*: Windows' sentence names Load on Floor / End preview; Mac's still says "Use
     Save to Helix in TONE3000" (`saveEditBufferTo` replacement). Wording only.
  10. *Not phase 2* (*code*): the tray and its Stop / Save live in the Workbench and the popped-out window's side panel
      (`tone_side.html`, `workbench_layout.js`); the Plays on row, `chooseTarget` (`target`), `steerPreview`, `pagePick`
      and `previewSteps` serve the Workbench: phase 3. Versions, `switchModel` and `rollBack`: phase 4. The docked
      TONE3000 card on Windows has no End preview either: a preview there ends by Close, the next tone, or by itself.
- **Slices** (each Floor-checkable on its own; all Mac-only: `tone_macos.js`, the Mac launcher, `floor_host_macos.py`;
  no file Windows runs is expected to change):
  - **2-1, the TONE3000 pane as a navigation session** (differences 1, 2, 9).
  - **2-2, borrowing User IR 128 and giving it back** (3, 4, 5): the 128 rules and question, restore by the block's
    own slot instead of Undo, Save without Undo.
  - **2-3, previews that end by themselves, and recovery** (6, 7): auto-end on Undo / block / snapshot / preset change,
    the leftover record and its recovery at the next launch (a quit mid-preview on the Floor).
  - **2-4, unconfirmed uploads and the connection** (8): quarantine, `toneDeviceChange` on the Mac, a queued Close.
    Its Floor check unplugs the Floor mid-preview, so it can take the unplug check open since 6-1 (owner at the Floor).

**Slice 2-1, scope (2026-12-08, from the code before coding).** The TONE3000 pane's session becomes a navigation
session, as the library session already is.
- `tone_macos.js`:
  - The TONE3000 row (kept as the Mac's way in: the Windows banner that opens TONE3000 is not on the Mac) starts
    `toneStart` with `navigation: true`, docked over PRVW as now, with the library session's state (`bound`,
    `version`, `ends`, `published`); a session already open is brought forward on its catalog page. The block is bound
    on the 125 ms layout poll (`bindLibrary`, renamed for both kinds), not fixed at the click; no rebinding while a
    preview plays or a command runs.
  - Commands: the library session's list (close, end, bind, audition, load, use, floorRemove) for both kinds, plus
    save for now (the existing Mac save path, replaced in 2-2). The export hold (6-5) covers both.
  - Preview rules (`toneLibraryRequest` for audition): a bound NAM A2 Lite block on slot 1–127 only, with Windows'
    sentences; a block on 128 refused; NAM Pedal / Lite 16 / Lite 14 refused by the bound block's `@model` (the view's
    `presetTree`). No NAM block is inserted and no model is switched any more (Windows' strict mode).
  - `toneTarget` as `publishTarget` words it (no steering fields: phase 3), with `blockModel` / `blockSlot`.
  - The save-preset guard's sentence as on Windows.
  - Audition, restore by Undo and the 128-empty rule stay as they are until 2-2.
- Tests first: Node replays of the binding, the target message, the preview rules and sentences, the command list for
  both kinds; the existing `test_mac_bound_target.py` / `test_mac_library_page.py` follow; `test_windows_untouched.py`.
- **Floor check** (needs the owner's agreement: it auditions in 128 and edits 01B, unsaved, undone): start-up; 01B's
  NAM A2 Lite block (slot 3) → Model → TONE3000: the pane opens bound ("Ready to audition on this NAM block"); pick a
  tone: it plays from 128; a second tone replaces it; Close: block back on 3, 128 empty, Undo greyed. Then 01A (no NAM
  block): an amp block's model list → NAM category → TONE3000 (the click is taken, nothing is edited): the pane opens
  unbound and a tone is refused with the sentence; load 01B with the pane open and select its NAM block: it binds.
  Not checkable here unless the Floor's build has them: NAM Pedal / Lite blocks (Node replays only).

**Slice 2-1, 2026-12-08: done, Floor-checked.**
- `tone_macos.js`: the TONE3000 row's click is taken (no edit) and starts `startSession(panel, owner, false)`, the
  library page's path too (`openLibrary`): `toneStart` with `navigation: true`, `library` false / true, docked on
  `libraryDockPanel()` (the editor's first PRVW), else the clicked view's own PRVW (`owner`: only that view going hides
  the pane; before, the bound block's view going hid a library pane too). The session binds at its start and on the
  layout poll (`bindLibrary`); an open pane is brought to the catalog (`toneFocus` `catalog`, as `openBrowser`).
- `toneTarget` in `publishTarget`'s words, with `blockModel` (the preset tree's `@model`, read through the bridge's new
  `presetTree` when the block or its slot changes) and `blockSlot`. Trace `navigation-target` (`bound` / `slot` /
  `unbound`: version, dsp, slot, model; no names).
- `tonePreviewRefusal`, before the export hold and before anything is undone: NAM Pedal, NAM Lite 16 / 14, a block on
  128, a block on no permanent slot, in Windows' sentences (while our preview plays, the slot it had before counts).
  `apply` no longer inserts a NAM block or switches a model (`chooseModel` / `handleUIModelChange` gone).
- One command list for both kinds (Save added, held for the export like the other edits); Save's slot and the replies'
  free slots stop at 127; the save-preset guard says Windows' navigation sentence.
- *Hypothesis (layout):* the model controller's DSP is the int at +0xf0 (Windows reads it at +0x80, just before the
  block name at +0x84; on arm64 the name is at +0xf8). The Floor check reads it back: `navigation-target` should give
  01B's NAM block `model: HD2_AmpNAMLite`; a wrong DSP gives `null` (previews still allowed, as on Windows, but the
  Pedal / Lite refusals would not fire).
- Guards: `tests/test_mac_tone_navigation.py` (the session start and focus, the preview rules and sentences against
  `tone_view.js`, the target words, the bridge, the wiring order); `test_mac_bound_target.py`,
  `test_mac_library_page.py` and `test_native_mac.py` follow (Save allowed, catalog focus). No file Windows runs
  changed. Suite 1,478 passed, 53 skipped, 1 failed (the known `test_workbench_floor_send`, no Tk).

**Floor test, slice 2-1, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's builds, launched with `launch-traced.sh` (`s21-1.log`, then
`s21-2.log` after the fix below); Claude drove the UI with full-screen computer use; no second client. The owner agreed
to auditioning in 128 and unsaved edits to 01B, undone).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB | **Pass**: hold released after 742 / 769 ms; `complete`, checked 12, `verified` 10 |
| Open bound | 01B's NAM A2 Lite block (slot 3) → Model → TONE3000 | **Pass**: pane docked, "Ready to audition on this NAM block."; `navigation-target` `bound` dsp 0, slot 3, `model: HD2_AmpNAMLite` |
| First tone | Friedman BE-100 Deluxe → Select Tone | **Pass**: gate `accepted` (`dialogSupplied`, `pathMatches`), plays from 128, "Previewing. Nothing is saved yet." |
| Second tone (first build) | Gibson GA-9 → Select Tone | **Fail**: "The target changed. Select TONE3000 again…" (below); nothing edited. Close then: block on 3, 128 empty, Nothing to Undo |
| Second tone (fixed build) | As above, after the fix | **Pass**: replaces the first; 128 holds the Gibson capture |
| Close | The pane's Close | **Pass**: block back on 3, 128 `<EMPTY>`, Edit shows "Nothing to Undo" |
| Unbound | 01A, amp A30 Fawn Nrm → NAM subcategory → TONE3000 (no edit) → a tone | **Pass**: "Select a NAM block to audition."; the tone: "Tone selected for browsing. Select a NAM block in HX Edit, then audition this profile.", Preview greyed, no command sent |
| Rebind | Load 01B with the pane open, select its NAM block | **Pass**: binds ("Ready to audition…", Preview on); the pane stayed docked through the preset load and block change |
| End | Close, Quit HX Edit | Nothing to Undo; closed, no access violation or traceback in either log; nothing saved on the Floor |

- **Experiment / code, fixed:** the new check before a tone called `requireTarget`, which also compares HX Edit's undo
  position with the one before the preview; a playing preview is one step past it, so every second tone was refused.
  The check now asks for the same block only (`sameTarget`); `restore` checks the preview's steps itself. Guard:
  `test_the_next_tone_is_not_refused_while_a_preview_plays`.
- **Memory read (trace):** the DSP at +0xf0 is confirmed: 01B's NAM block read `dsp 0`, and the preset tree gave
  `HD2_AmpNAMLite` for it.
- Stray click: a double-click meant for 01A landed on an empty IR row (the sidebar was on the IR list); nothing changed
  (Nothing to Undo, block still on 3).
- Not checked: NAM Pedal / Lite 16 / 14 blocks (Node replays only); a block on 128; Save of an audition; Load / Use from
  the TONE3000 card.
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged.

**Slice 2-2, scope (2026-12-08, from the code before coding).** Borrowing User IR 128 and giving it back (differences
3, 4, 5), as `tone_view.js` does it in navigation mode with `strictPreview`. All Mac-only: `tone_macos.js`,
`start-hx-edit-nam-macos.py`, `floor_host_macos.py`; `tone_preview.py` and `nam_view.js` already have what is needed
and do not change.
- *Code, what the Mac needs:*
  - The bridge (`toneNamFromView`) forwards `slotName`, `slotEmpty`, `slotUse`, `previewUse`, `clearSlot` and
    `noteCapture` (all already in `nam_view.js`'s api), plus `importBusy` (a TONE3000 import still running) in place of
    `auditionSlotEmpty`. `setSlot`, `selectProfile`, `clearPreview`, `previewSlotEmpty` are forwarded already.
  - `ownPreviews` reaches `tone_macos.js` as `installToneMac`'s second argument: `floor_host_macos.py`'s new
    `tone_options()` gives `FloorMemory.previews()`, `compose_script` writes it into the call. The view sends
    `previewOwned` with the preview's name once an audition plays (`FloorMemory` already keeps the newest 32).
    No `tonePreviewState` yet: the leftover record and its recovery are 2-3.
  - `tone_preview.py` needs nothing new: a reply with `replace: [[128, name]]` makes the card ask (`replace:128` → the
    audition again with `replace: 128`); Save sends `save` with `slot`, `capture`, `targetVersion`, and reads
    `savedSlot`, `freeSlots`, `notice`, `error`, then keeps the capture in the library (`mark_pending`).
- `tone_macos.js`:
  - *User IR 128 before a preview* (`toneSlot128Plan`, Node-testable, from `floorPreviewPlan` and `audition`): empty →
    used at once; a name in `ownPreviews` → cleared without asking, then used; anything else → the reply carries
    `replace: [[128, name]]` and Windows' "Slot 128 is in use. Replace it to preview?" sentence; with
    `request.replace === 128` it is cleared; never while the preset uses it (`slotUse` 'used': Windows' sentence). The
    Clear is confirmed (3.5 s) before the upload. A TONE3000 import still running is refused as the view refuses it.
  - *Giving 128 back* (`restore`, with `toneGiveBack` and `toneReleaseStep`, Node-testable, from
    `restoreOwnedPreview`, `slotGone`, `slotTaken`, `slotKept`): 128 emptied meanwhile → ended, no note; something else
    in 128 → ended, both left, Windows' note; the bound block on 128 → `setSlot(originalSlot)` as a new edit,
    confirmed (3.5 s); on its own slot already → nothing set; on a third slot → the preview stays, Windows' "edited
    independently" sentence. Then 128 is cleared only while it still holds our preview and `previewUse` says
    'unused' ('unknown' asked again until 6 s); otherwise kept, with Windows' slotKept sentence (ours by name, so the
    next preview replaces it). No HX Edit Undo any more; `state.index` is re-read after the block is back.
  - *The next tone*: the same give-back, then the 128 plan (a kept 128 with a note stops it, as on Windows), then the
    upload. *Close* and *End* run the same give-back; its note goes in the reply's `notice`.
  - *Save of an audition* (`keepSaved`): while the preview plays, upload the converted file (`trial.source`, as Windows:
    the saved capture's name carries no preview tag) to the chosen free slot 1–127, register it, `noteCapture`, put it
    on the block with `selectProfile` (a new edit, no Undo; refused with Windows' sentence if the block or version
    changed), then release 128 as above (kept: Windows' save sentence). The block's own slot is now the saved one.
    Difference kept until 2-4: Windows quarantines a session whose 128 could not be cleared after a Save; the Mac
    ends the preview and keeps 128 named as ours.
  - Traces `preview-cleanup` (stages, slots, reasons; no names) as Windows' `cleanupTrace`.
- Tests first: Node replays of the 128 plan, the give-back and release steps and their sentences (checked against
  `tone_view.js`); the bridge's new members; the launcher's `installToneMac(…, options)`; `tone_options()`; the wiring
  (no `undoEditBuffer` call in the preview paths, give-back before the upload, Save without restore-by-Undo).
- Not in 2-2: auto-end, the leftover record and recovery (2-3); quarantine, the connection, a queued Close (2-4).
- **Floor check** (needs the owner's agreement: auditions in 128, unsaved edits to 01B, undone): two tones on 01B's NAM
  block, then Close (block back on 3 as a new edit, 128 empty, the preview's name in Floor memory); a preview while
  128 holds our own earlier preview (used without asking); only if the owner agrees, a non-preview capture in 128 for
  the "Replace it to preview?" question, and a Save to free slot 11 (then undone and slot 11 cleared).

**Slice 2-2, 2026-12-08: done, Floor-checked.**
- `tone_macos.js`: `toneSlot128Plan` (128 before a first preview), `toneGiveBack` and `toneReleaseStep` (giving it
  back), `toneSlotKept`, `TONE_SAVE_KEPT`, all in Windows' sentences. `restore(state, request)` sets the bound block
  back to its own slot with `setSlot` (a new edit), re-reads `state.index`, then `release128` clears 128 only while
  ours and unused (`previewUse`); its note goes in the reply's `notice` (Close, End). The next tone gives back first,
  then plans 128 (own name → cleared unasked; anything else → `replace: [[128, name]]`; `request.replace === 128` →
  cleared; never while `slotUse` says 'used'), then uploads. Save uploads `trial.source` (no preview tag), registers,
  `noteCapture`, then `keepSaved` moves the block with `selectProfile` and releases 128. No `undoEditBuffer` any more;
  `state.scratch` and `undoIssued` gone. The view sends `previewOwned` once a preview plays. Traces `preview-slot` and
  `preview-cleanup` (no names).
- Bridge: `slotName`, `slotEmpty`, `slotUse`, `previewUse`, `clearSlot`, `noteCapture`, `importBusy` (replacing
  `auditionSlotEmpty`). `floor_host_macos.py` `tone_options()` → `compose_script(…, tone_options=…)` →
  `installToneMac(nam, {ownPreviews})`.
- Guards: `tests/test_mac_tone_slot128.py` (17: the plan, give-back and release steps against `tone_view.js`'s
  sentences, the bridge, the wiring); `test_floor_host_macos.py`, `test_mac_view_launcher.py`, `test_native_mac.py`,
  `test_mac_startup_hold.py`, `test_mac_tone_navigation.py` follow. No file Windows runs changed
  (`test_windows_untouched.py` passes unchanged). Suite 1,498 passed, 53 skipped, 1 failed (the known
  `test_workbench_floor_send`, no Tk).
- Not replayed offline: the native sequencing (it needs a model of HX Edit's controller memory); the Floor check
  covers it.

**Floor test, slice 2-2, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build, launched with `launch-traced.sh` (`s22-1.log`); Claude drove
the UI with full-screen computer use; no second client. The owner agreed to auditioning in 128, unsaved edits to 01B
(undone), a non-preview capture in 128 for the replace question, and a Save to slot 11 (cleared afterwards)).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB | **Pass**: hold released after 939 ms; `complete`, checked 12; Undo greyed |
| Open bound | 01B's NAM A2 Lite block (slot 3) → Model → TONE3000 | **Pass**: "Ready to audition on this NAM block."; `navigation-target` bound dsp 0, slot 3, `HD2_AmpNAMLite` |
| First tone | Gibson GA-9 → Select Tone | **Pass**: `preview-slot` `use` (128 empty); plays from 128, "Previewing. Nothing is saved yet." |
| Second tone | Friedman BE-100 → Select Tone | **Pass**: `preview-cleanup` observed 128 → `restore-accepted` (block on 3) → `completed` (128 cleared), then `use` and the upload; no Undo; 128 holds the Friedman capture |
| Close | The pane's Close | **Pass**: observed 128 → restore-accepted 3 → completed; block on 3, 128 `<EMPTY>`; Undo now offered (the give-backs are new edits, as on Windows); Floor memory `previewNames` 2 |
| Our own preview in 128 | Dyn block selected; IRs tab, row 128 → Import the earlier tagged Gibson preview file from the workspace; NAM block → TONE3000 → Peavey 5150 → Select Tone | **Pass**: `preview-slot` `clear`, `own: true`; no question; 128 cleared, then the Peavey preview plays |
| Save | Save to PC + Floor while the Peavey preview plays | **Pass**: "Saved to this PC and loaded on the Floor in User IR 11. The preset is not saved yet."; `saved-on-block` slot 11 → `completed` (128 `<EMPTY>`); the block on 11; no Undo; the NAM tab names slot 11 as the library does ("Peavey 5150 Block Letter …": `noteCapture`) |
| Replace question | Dyn selected; IRs row 128 → Import the converted Friedman capture (untagged name, not in Floor memory); NAM block → TONE3000 → Gibson → Select Tone | **Pass**: "Slot 128 is in use. Replace it to preview? It holds FMAN B100D II Drive2 BAL 949515. HX Edit Unbound has no record of putting it there." with a Replace button; nothing uploaded. Replace: `preview-slot` `clear`, `allowed: true`; the Gibson preview plays |
| Close after Save | The pane's Close | **Pass**: observed 128 → restore-accepted **11** (the block's own slot since the Save) → completed; 128 `<EMPTY>` |
| Clean-up | HX Edit's Undo ×8; Dyn selected, NAM tab → slot 11 → Clear (Return) | Block back on 3, "Nothing to Undo"; slot 11 empty; Quit HX Edit: closed, no traceback, access violation or `toneError` in the log; nothing saved on the Floor |

- **Experiment:** the owner's suggested SVT capture is kept in this Mac's library only as a `.nam`, which HX Edit's IR
  import does not take; the replace question used the converted Friedman `.wav` from the session's workspace instead
  (a capture in 128 that is not one of our previews by name: the same case).
- **Experiment:** our own earlier preview was put back into 128 by importing its tagged staged copy (still in the
  workspace) through the IRs tab: the stand-in for a preview left after a crash, whose recovery is 2-3.
- **Code / memory read:** Floor memory (`floor-memory.json` `previewNames`) held 2 names after the first Close and 4 at
  the end (one per preview played); `preview` stayed `null` (no leftover record before 2-3).
- *Observation:* `app_menu`'s Edit list lags one step behind an Undo pressed from it; the block's slot read on screen
  is the check.
- Left on this Mac: the Peavey 5150 capture stays in the NAM library (the Save's `mark_pending`; the owner agreed).
  Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged.

**Slice 2-3, scope (2026-12-08, from the code before coding).** Previews that end by themselves, and recovery after a
crash or quit mid-preview (differences 6, 7). All Mac-only: `tone_macos.js`, `floor_host_macos.py` (and the
launcher's tests); `tone_preview.py`, `nam_view.js` and `floor_memory.py` already have what is needed.
- *Code, what the Mac sees today:*
  - `handleEdLibNotification` is hooked on the model selector (`HXModelSelectViewController`) only; `tone_macos.js`
    listens to the bound block's controller only and marks the session invalid. Every open model selector receives the
    editor's events (`nam_view.js` reads the same hook for preset usage), so listening to all of them gives the
    preset / device / signal-flow / block add-remove changes (Windows' `contextEvent`), the snapshot recall
    (`HelixSnapshotWillChange`) and `PresetSavedToDevice`, whichever block is selected. *Hypothesis:* a model selector
    exists whenever a block is selected (the Floor check's preset load reads it back in the trace).
  - Block selection: `setupModelList` (the selected block's controller) and `onViewWillDestroy` (its view going); the
    125 ms layout poll already reads the selected NAM block (`readSelected`). Undo / a Model change: the poll's
    `nam.modelSlot()` on the bound block.
  - *Ours or the player's?* Windows tells its own give-back from the player's move by `active.applying` /
    `restoring`. On the Mac every edit of ours runs inside a command (`state.busy`); the poll only looks while no
    command runs, so a move off 128 it sees is the player's (Undo, Model change).
  - *Code (limit):* Windows restores a block that is no longer on screen through the typed edit-buffer binding
    (`targetBinding.restore`). The Mac has no typed binding yet (`target_binding.js`, phase 3): it writes a block's slot
    only through the Model control of the block shown (`nam.setSlot`). So on the Mac, another block selected ends the
    preview as soon as that block is shown again, not at once (below).
  - Recovery: Windows runs it from the `DispatchMessageW` hook a few times a second; the Mac runs it from its own
    250 ms loop on the main queue (`main`), from the start, while a record exists. The bridge adds
    `releaseLeftoverPreview` and `libraryReady` (both in `nam_view.js`'s api).
  - `tone_preview.py` on a preview that ends by itself: a `toneTarget` with `ends` raised and `preview` false clears
    the tray's trial; its `text` is the status line. No `toneReply` for the automatic end (Windows sends the trace
    `automatic-preview-cleanup`).
- `tone_macos.js`:
  - *Auto-end requested* (`requestCleanup`, as `invalidate` with a preview playing; the first reason kept): an Undo or
    Model change that leaves the bound block off 128 for 300 ms (`model-left-preview`, `watchPreviewLeft`); the bound
    block no longer shown (`selection-changed`); a snapshot recall (`snapshot-changed`, settles 400 ms); a preset,
    device, signal-flow or block add / remove change (the event's name, settles 1.5 s; `contextVersion` goes up, so the
    block is detached). `PresetSavedToDevice` with a preview playing sets `deviceSaved` (End / Close then keep 128 with
    Windows' sentence, nothing restored). While a cleanup is due the page shows Windows' "Restoring the previous block
    and clearing its preview…" and Preview is off (`bound` false in `toneTarget`).
  - *Auto-end run* (`toneAutoEndStep`, Node-testable: wait / run), from the layout poll when no command runs, as an
    internal `autoEnd` command (held for the slot check's export as End is; no `toneReply`, a `toneTrace`
    `automatic-preview-cleanup` instead):
    - the bound block shown, same preset: 2-2's give-back (`restore`); with `model-left-preview` the block keeps the
      slot it plays now when that is 1–127 (`kept-new-capture`), else as 2-2;
    - detached (the preset changed): `releaseDetached` (`toneDetachedStep`, from `releaseDetachedPreview`): 128 cleared
      only while ours by name and unused by the new preset (`previewUse`), 4 s; else kept, Windows' sentences;
    - another block shown, same preset: 128 is cleared at once if the preset no longer uses it (the block left it);
      otherwise the cleanup waits for the block (Mac sentence: "The preview stays on that block in User IR 128 until
      you select it again: it then gets its own capture back."), checked again every 2 s and run when the block is
      shown again (the poll re-attaches the session to the block's new controller: same position and block key, same
      `contextVersion`).
    - After it: `ends` + 1, `preview` false, the note as the page's text until the next command; the session then
      binds the selected block as usual. Retained (a detached 128 still used, a refused write): the preview stays,
      the note says why, no new preview until End / Close (Windows quarantines; the Mac's quarantine is 2-4).
  - *End / Close* on a detached preview: `releaseDetached` explicit (6 s), with `adoptable`: the selected NAM block
    plays 128 → set back to the original slot first, then 128 released. Close with the bound block not shown: the
    session closes, the preview and its record stay, and recovery gives the block back when it is selected (Mac
    sentence as above, no "choose End preview").
  - *Leftover record* (`rememberPreview` / `forgetPreview`, `leftoverRecord` as Windows): `tonePreviewState`
    {dsp, block, originalSlot, name} once each preview plays (with `previewOwned`); `null` whenever a preview ends
    (`endTrial`: given back, gone, taken, detached release, Save).
  - *Recovery* (`recoverLeftover`, from Windows): while a record exists and no preview, command or TONE3000 import
    runs: nothing until the library is ready and the original slot's name shows; 128 no longer holds the name →
    forgotten (`preview-gone`); the recorded block selected (dsp, block key) on 128 → `setSlot(originalSlot)`, then
    `releaseLeftoverPreview` for up to 8 s (`recovered` / `restored-slot-kept`); on another slot 1–127 → only 128
    released (`block-moved-on`). Traces `leftover-preview` (stages, dsp, block key, slots; no names).
- `floor_host_macos.py`: `tone_options()` adds `leftoverPreview: FloorMemory.preview()`.
- Tests first: Node replays of `toneAutoEndStep`, `toneGiveBack` with the kept capture, `toneDetachedStep` (Windows'
  sentences checked against `tone_view.js`), `toneLeftoverRecord`, `toneRecoveryStep`, the target's texts; the bridge;
  the wiring (the poll requests and runs the cleanup, `endTrial` forgets, the record sent after `apply`, recovery's
  loop); `tone_options()`.
- Not in 2-3 (2-4): quarantine, `toneDeviceChange`, a queued Close, an unplug mid-preview. Phase 3: an immediate end
  on another block (typed binding).
- **Floor check** (needs the owner's agreement: auditions in 128, unsaved edits to 01B, undone): on 01B's NAM block
  (slot 3) a preview, then HX Edit's Undo (ends: block on 3, 128 cleared); a preview, then the Dyn block selected (the
  page waits), then the NAM block again (given back, 128 cleared); a preview, then a snapshot change (ends on the same
  block); a preview, then 01A loaded (answer the save prompt with Don't Save: 128 cleared, unused by 01A); only if the
  owner agrees, Quit HX Edit with a preview playing (Don't Save), relaunch, select 01B's NAM block: back on 3, 128
  cleared, the record forgotten.

**Slice 2-3, 2026-12-08: done, Floor-checked.**
- `tone_macos.js`: `toneAutoEndStep`, `toneDetachedStep`, `toneLeftoverRecord`, `toneRecoveryStep`, `toneGiveBack`'s
  `kept` (model-left-preview) and its Close sentence away from the block, `TONE_AWAY` / `TONE_ENDING` /
  `TONE_DEVICE_SAVED`. Every model selector's `handleEdLibNotification` raises `contextVersion` on Windows' context
  events; with a preview playing a snapshot recall, a context change or a save asks for the end (`requestCleanup`,
  a new version). The layout poll (`watchPreview`) asks for it on a move off 128 (300 ms) or another block shown,
  re-attaches the session to its block shown again, and runs `autoEnd` (held for the export except while it only
  checks a block not shown). `restore` releases a detached preview (`releaseDetached`, with `adoptable` on End /
  Close); a kept preview (`retained`) blocks new edits until End / Close. `rememberPreview` sends `tonePreviewState`
  once a preview plays; `endTrial` forgets it; `recoverLeftover` runs on HX Edit's thread every 250 ms while a record
  exists. Traces `navigation-target-invalidated`, `preview-left`, `automatic-preview-cleanup`, `leftover-preview`
  (no names).
- Bridge: `libraryReady`, `releaseLeftoverPreview`. `floor_host_macos.py` `tone_options()` adds `leftoverPreview`.
- Guards: `tests/test_mac_tone_autoend.py` (17: the steps and Windows' sentences, the record, recovery, the target
  texts, the bridge, the wiring); `test_floor_host_macos.py`, `test_mac_tone_navigation.py`, `test_mac_tone_slot128.py`
  follow. No file Windows runs changed. Suite 1,516 passed, 53 skipped, 1 failed (the known `test_workbench_floor_send`,
  no Tk).

**Floor test, slice 2-3, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build, launched with `launch-traced.sh` (`s23-1.log`, then
`s23-2.log` after the quit); Claude drove the UI with full-screen computer use; no second client. The owner agreed to
steps 1–5: auditions in 128, unsaved edits to 01B, a quit mid-preview).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB | **Pass**: hold released after 732 ms; Floor memory `preview` null, 4 preview names |
| Record | 01B's NAM block (slot 3) → TONE3000 → Gibson GA-9 → Select Tone | **Pass**: plays from 128; `floor-memory.json` `preview` {dsp 0, block4, originalSlot 3, name} |
| 1. Undo | HX Edit's Edit → Undo Set Parameter | **Pass**: `preview-left` slot 3 → `model-left-preview` → observed 3 → restore-accepted → completed (0.25 s); 128 `<EMPTY>`, the card back to "Ready to audition", Preview on; record `null` |
| 2. Another block | Preview again; select the Dyn block; then the NAM block | **Pass**: `selection-changed`; the page: "The preview stays on that block in User IR 128 until you select it again…", Save to PC + Floor greyed; 4 waiting checks; on the NAM block: observed 128 → restore-accepted 3 → completed; 128 `<EMPTY>` |
| 3. Snapshot | Preview again; Snapshots → 2 | **Pass**: `snapshot-changed`; 0.5 s later observed 128 → restore-accepted 3 → completed on the same block. Snapshot 1 recalled again afterwards |
| 4. Preset change | Preview again; load 01A | **Pass**: no save prompt; `EditBuffer_PresetContentsWillChange` (`sameContext` false); the page "Restoring the previous block…"; 1.75 s later `completed-detached`; the session unbound (01A has no NAM block); 128 cleared |
| 5. Quit mid-preview | Load 01B, NAM block, preview; HX Edit Unbound → Quit HX Edit | **Pass**: no save prompt; closed, no traceback or access violation; the record stayed in Floor memory |
| 5. Recovery | Relaunch traced (`s23-2.log`) | **Pass**: `leftover-preview` remembered → restoring (dsp 0, block4, originalSlot 3) → recovered 0.26 s later; the block on "3: TF JTM50 3…", 128 `<EMPTY>`, record `null` |
| Clean-up | Reload 01B (drops the recovery's unsaved edit); Quit HX Edit | Block on 3, "Nothing to Undo"; closed, no traceback, access violation or `toneError` in either log; nothing saved on the Floor |

- **Code / memory read:** the block key is `blockN` (`block4` for 01B's NAM block), so the record passes
  `leftoverRecord`; the hypothesis in the scope holds.
- **Experiment:** a preset load reaches every model selector as `EditBuffer_PresetContentsWillChange` (the
  hypothesis that a selector is there to hear it holds); HX Edit asked nothing at the preset change or the quit with
  the unsaved preview edit (no save prompt on this build).
- **Experiment:** HX Edit relaunched with 01B's NAM block selected, so recovery ran without a click (8 s after the
  hold's release, once the IR list showed slot 3's name).
- **Experiment / code (2-1 rule, not 2-3):** a Preview click right after Snapshot 1 was recalled again was refused,
  "The target changed. Select TONE3000 again on the desired block.": the recall marks the binding stale and the click
  came before the 125 ms poll rebound it (`navigation-target` bound, version 5, logged just after). The next click
  played.
- **Code, fixed after the run:** while the cleanup waited for the block, `automatic-preview-cleanup` was traced on
  every 2 s check; it is now traced once while it waits (trace only; not run on the Floor again).
- Stray click: a double-click meant for 01B landed on an empty IR row (the sidebar had gone back to the IR list after
  the clear); nothing changed (01A still loaded, Undo greyed).
- Not checked: `PresetSavedToDevice` mid-preview (a save on the Floor itself); a detached 128 still used by the new
  preset and End's `adoptable`; Close away from the block followed by recovery in the same launch.
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged. Floor memory
  holds 9 preview names, `preview` null.

**Slice 2-4, scope (2026-12-08, from the code before coding).** Unconfirmed uploads and the connection (difference 8):
quarantine, `toneDeviceChange` on the Mac, a queued Close, the Floor unplugged mid-preview. All Mac-only:
`tone_macos.js`, `floor_host_macos.py`; `navigation_host.py`, `tone_preview.py` and `nam_view.js` already have what is
needed and do not change.
- *Code, what the Mac does today:*
  - `floor_host_macos.py` builds `NavigationHost(…, tone_events=False)`, so only `hostDeviceChange` (the slot check's,
    `library_slot_state.js`) is posted; `NavigationHost` already posts `toneDeviceChange` first when `tone_events` is
    true, and nothing on the Mac receives it yet (a second `recv` of `hostDeviceChange` would take the slot check's
    messages: Frida gives each message to one waiting `recv`). The value is `ConnectionWatch`'s
    `{generation, ready, present}` from IOKit's count (0.5 s poll); generation 0 is posted once at `start()`.
  - **The unplug (code, found now):** HX Edit's `EditBuffer_TargetDeviceChanged` (and any preset event on the way) is a
    2-3 context event: with a preview playing it asks for the automatic end, which after 1.5 s runs `releaseDetached`.
    With the Floor gone the IR list shows no names, so `previewName` is '' and `previewSlotEmpty` true: `toneDetachedStep`
    says `done`, `endTrial` forgets the record, and the Floor (which keeps running) still plays 128 on that block with
    nothing left to give it back. `toneGiveBack` has the same hole (`gone`). After a replug the IR controller may be a
    new one (*hypothesis*), and then `previewName(trial)` is '' and `previewSlotEmpty(trial)` false: `taken`, the same
    loss. So a preview whose connection changed must be released by name (as recovery does), not through its transfer.
  - An audition whose import HX Edit does not confirm keeps `state.trial` (never applied: the block was not changed) and
    the gate's import (`toneImport`), so the next tone is refused "Wait for the current NAM import to finish." for the
    rest of the session; Save / Load leave no trace of their unconfirmed slot. Windows keeps it as `orphanTransfer` and
    quarantines the session.
  - A command arriving while another one (or the internal `autoEnd`) runs is answered "This TONE3000 selection is no
    longer active."; for a Close TonePreview then sends `toneAbandon`, so the session drops while its preview may still
    be ending. TonePreview sends one command at a time (`command_lock`), so this is a Close during `autoEnd`, or after
    TonePreview's own 35 s wait gave up.
- `floor_host_macos.py`: `attach` builds the host with `tone_events=True`.
- `tone_macos.js`:
  - *The connection* (`listenConnection`, `toneConnectionChange`, Node-testable, from `connectionChanged`): on Frida's
    message thread, JS state only (no native call). A generation not newer than the last is ignored; generation 0 is the
    start's baseline (presence kept, nothing invalidated: the Mac's selection is already read by then; Windows'
    listener starts at −1). A newer one: `contextVersion` + 1, `selectedController` NULL, the session unbound (a new
    version). With a preview (or an unconfirmed upload) the session is **quarantined** (`quarantine: 'connection'`; a
    requested automatic end is dropped); otherwise the page says Windows' "Connection refreshed. Select a NAM block to
    audition." / "Device unavailable. Browsing is still available." until a block binds. HX Edit's own
    `EditBuffer_TargetDeviceChanged` with a preview playing quarantines the same way (whichever arrives first).
  - *Quarantine* (`toneLibraryTarget`): `quarantined` true, `bound` false, `preview` true while a preview or an
    unconfirmed upload is held; texts: Floor gone → "The Floor was disconnected while this preview was playing.
    Reconnect it, then press Close: the block gets its own capture back."; back → "The Floor's connection
    changed while this preview was playing. Press Close: the block gets its own capture back." ("choose End preview"
    at first; changed after the Floor check); unconfirmed →
    Windows' "Preview cleanup needs attention. No new block will be changed." No automatic end, no rebinding, and every
    new edit (Preview, Save, Load, Use) refused with that text, until End or Close. 2-3's `retained` counts as quarantined
    in `toneTarget` too (Windows' `afterRestore` with `retained`).
  - *End / Close of a connection quarantine* (`toneConnectionEndStep`, Node-testable; by name, as `recoverLeftover`):
    Floor not connected → End refused with the text above, nothing changed; Close closes, the preview and its record stay
    for recovery ("…once the Floor is back, select that block: it gets its own capture back."). Connected: wait up to 8 s
    for the IR list (the original slot's name shows); 128 no longer holds the preview by name → ended (empty: no note;
    something else: Windows' note); the recorded block selected (dsp, block key) on 128 → `setSlot(originalSlot)`,
    confirmed, then `releaseLeftoverPreview(name)` up to 6 s (kept: `toneSlotKept`'s sentence); on another slot 1–127 →
    only 128 released; not selected → the session lets go of it and recovery gives the block back when it is selected
    (`TONE_AWAY`). The list not read in 8 s → kept, "…choose End preview again in a moment."
  - *The list-read guard* (`toneGiveBack`, `toneDetachedStep`: `unread`): while the original slot's name does not show,
    "128 empty" means nothing: the step waits (detached) or keeps the preview (give-back), never `gone` / `done`. Any
    give-back or release running when the connection changes stops and keeps the preview (quarantined).
  - *Unconfirmed upload* (`toneOrphanNotice`, Node-testable, from `awaitImport`'s `orphanTransfer` and End's notices):
    the gate's import is released (Windows' `finishTransfer`); an audition's `state.trial` goes (the block was not
    changed) and the upload becomes `state.orphan` {slot, transfer}; Save / Load keep theirs the same way; the session is
    quarantined (`quarantine: 'unconfirmed'`); the reply keeps Windows' "HX Edit did not confirm the import. Check User IR
    N before retrying." End / Close then: a preview still playing (Save's) is given back as usual; then the orphan's slot
    is read: 128 holding the upload by name → marked as ours (`previewOwned`: the next preview replaces it unasked),
    "User IR 128 holds the preview HX Edit did not confirm. It is marked as ours, so the next preview replaces it.";
    128 empty → "HX Edit did not finish the preview's upload: User IR 128 is empty."; another slot holding it → Windows'
    "No preview is active. The completed library upload remains in User IR N." (with a preview ended: "Preview ended.
    The completed library upload remains in User IR N."); anything else → "User IR N holds something else now, so it was
    left as it is." End lifts the quarantine (Windows keeps a 128 orphan quarantined until Close; the Mac's 128 plan
    already asks before replacing anything not ours, so End is enough).
  - *Queued Close* (`listenCommands`, from `queuedClose`): a Close for the current session while a command or `autoEnd`
    runs is kept (one) and run as soon as that one has replied; any other command then gets Windows' "HX Edit is still
    finishing the previous preview step. Try again in a moment."; "…no longer active." stays for another session's.
  - Traces `connection-change` (generation, present, ready, preview, quarantined), `preview-quarantine` (stages,
    slots, reasons; no names), `close-queued`.
- *Decision kept from 2-2:* a Save whose 128 could not be cleared ends the preview and keeps 128 named as ours
  (`TONE_SAVE_KEPT`); Windows quarantines it. The block already plays the saved capture and the next preview replaces a
  128 of ours (or refuses while the preset uses it), so a quarantine would only add an End.
- Tests first (`tests/test_mac_tone_connection.py`): Node replays of `toneConnectionChange`, `toneConnectionEndStep`,
  `toneOrphanNotice`, the `unread` guard in `toneGiveBack` / `toneDetachedStep`, the target's quarantine texts
  (Windows' sentences checked against `tone_view.js`); the wiring (`recv('toneDeviceChange')` touches no native call,
  `TargetDeviceChanged` quarantines, the poll asks no end while quarantined, the unconfirmed upload releases the gate,
  the queued Close runs after `operate` / `autoEnd`, the busy sentence); `floor_host_macos.py` posts `toneDeviceChange`.
- **Floor check** (needs the owner at the Floor and their agreement: auditions in 128, unsaved edits to 01B, undone):
  a preview on 01B's NAM block, then the owner unplugs USB (the page holds: "…disconnected…", Preview off; End refused
  while unplugged; `iokit_count()` 0, the log's USB line); replug (count 1; the page: "…connection changed…"); select
  the NAM block if needed, End: block back on 3, 128 cleared (or kept with the sentence), the record `null`. A preview,
  unplug, Close while unplugged, replug, select the block: recovery gives it back. A Close pressed while a tone uploads
  (it runs after the upload). Only if the owner agrees: an unconfirmed upload (unplug during the upload).

**Slice 2-4, 2026-12-08: done, Floor-checked.**
- `floor_host_macos.py`: `NavigationHost(…, tone_events=True)`, so `toneDeviceChange` reaches `tone_macos.js`
  (`navigation_host.py` unchanged).
- `tone_macos.js`: `toneConnectionChange`, `toneQuarantineText`, `toneConnectionEndStep`, `toneOrphanNotice`, the
  `unread` guard in `toneGiveBack` / `toneDetachedStep`. `listenConnection` (JS state only) and HX Edit's
  `EditBuffer_TargetDeviceChanged` hold the session (`connectionLost`: `quarantine`, the trial marked `byName`, a
  requested automatic end dropped); `toneTarget` says `quarantined` (also for 2-3's `retained`); new edits are refused
  with its text; `restore` gives a `byName` preview back by name (`releaseByName`: offline / unread / gone / taken /
  restore / release / away, the last leaving the record to recovery: `endTrial(state, true)`); `release128` and
  `releaseDetached` stop on a connection change. An unconfirmed upload releases the gate's import and becomes
  `state.orphan` (the audition's never-applied trial goes); End / Close read it (`settleOrphan`: 128 holding it is
  marked as ours). A Close during another step is queued and run after it (`runQueued`, from `operate` and `autoEnd`);
  other commands then get Windows' "still finishing" sentence. Traces `connection-change`, `preview-quarantine`,
  `close-queued` (no names).
- **Changed after the first Floor run:** the quarantine lines said "choose End preview"; the Mac's docked pane has no
  End preview (it is the Workbench's, phase 3), so they now say "press Close" (`TONE_DISCONNECTED`, `TONE_RECONNECTED`,
  `TONE_UNREAD`). Close and End run the same release by name.
- Guards: `tests/test_mac_tone_connection.py` (17: the steps and sentences against `tone_view.js`, the target, the
  wiring, the host); `test_floor_host_macos.py`, `test_mac_tone_autoend.py`, `test_mac_tone_slot128.py`,
  `test_mac_view_launcher.py` follow. No file Windows runs changed (`test_windows_untouched.py` passes unchanged). Suite
  1,533 passed, 53 skipped, 1 failed (the known `test_workbench_floor_send`, no Tk).

**Floor test, slice 2-4, 2026-12-08** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's builds, launched with `launch-traced.sh` (`s24-1.log`, then
`s24-2.log` after the wording fix); Claude drove the UI with full-screen computer use; the owner unplugged and replugged
USB at the Floor; no second client. The owner agreed to all four steps: auditions in 128, unsaved edits to 01B, the
unplugs, an unconfirmed upload).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB | **Pass**: hold released after 669 / 671 ms; `connection-change` generation 0 (baseline, present) |
| Preview | 01B's NAM block (slot 3) → TONE3000 → Gibson GA-9 → Select Tone | **Pass**: plays from 128; record {dsp 0, block4, originalSlot 3} |
| 1. Unplug / replug | The owner unplugged (log: Floor left USB 23:09:47) and replugged 6 s later | **Pass**: `connection-change` generation 1 `present: false`, then 2 `present: true`, each `quarantined: true`; no automatic end ran, the record stayed; the page "The Floor's connection changed while this preview was playing…", Save to PC + Floor greyed |
| 1. Close after the replug | The pane's Close (the NAM block selected) | **Pass**: `preview-quarantine` restore → restore-accepted (3) → completed in 0.1 s; block on "3: TF JTM50 3…", 128 `<EMPTY>`, record `null` |
| 2. Unplug (fixed build) | Preview again; unplugged (23:12:54; `iokit_count()` 0) | **Pass**: quarantined the same second. HX Edit showed "No device connected" and no editor, so the pane went with it: no Close to press while unplugged |
| 2. Replug, Close away | Replugged (23:13:40; `iokit_count()` 1); the page "…Press Close: the block gets its own capture back."; Dyn block selected; Close | **Pass**: `preview-quarantine` `away`; the pane closed; the record kept |
| 2. Recovery | The NAM block selected | **Pass**: `leftover-preview` restoring → recovered 0.27 s later; block on 3; `Librarian_HelixIRDeleted` 128; record `null` |
| 3. Close during an upload | Select Tone, Close 1.5 s later | **Not reached**: the Close came while TONE3000 still downloaded, before any command (no `preview-slot`); nothing edited. The upload itself lasts 0.7 s (`preview-slot` → 128 filled), too short to hit by hand |
| 4. Unconfirmed upload | — | **Not run**: it needs an unplug inside that same 0.7 s |
| End | Quit HX Edit | Closed; no traceback, access violation or `toneError` in either log; nothing saved on the Floor |

- **Experiment:** an unplug sends nothing to the model selectors (no `EditBuffer_TargetDeviceChanged`, no
  `navigation-target-invalidated` in either run): the launcher's IOKit watch (`toneDeviceChange`) is what holds the
  session. Before this slice nothing on the Mac would have heard the unplug while it lasted.
- **Experiment:** HX Edit removes its whole editor while the Floor is gone ("No device connected") and rebuilds it on
  the replug, back on 01B with the NAM block selected and the docked pane shown again; the Floor's edit buffer kept the
  block on 128 through it.
- **Code / experiment:** the replug's IR list held the preview by name ("128: Gibson GA-9 Overdrive2 …" in the caption
  trace), so the release by name found it; whether the IR controller was a new one was not needed.
- **Code, fixed between runs:** the "choose End preview" wording (above).
- Not checked on the Floor: a Close queued behind a running command (Node / wiring guards only); an unconfirmed upload
  and its End; End refused while unplugged (no pane then; End is the Workbench's).
- Stray click: the first click meant for the TONE3000 row selected the "NAM A2 Lite" row of the block's own model;
  nothing changed ("Nothing to Undo").
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged (the last
  recovery's "back to slot 3" is the saved slot, not saved). Floor memory: `preview` null.

### 3. Edit buffer and the Workbench (1–2 weeks, 2–3 sessions)
- `target_binding.js`: the typed EditBuffer access everything else uses (Focus, Workbench, Levels, versions' knobs).
- Workbench and Classic+ layouts, Focus Mode and Rig on stage, docked over HX Edit's window as child views; the
  snapshot values grid; DSP meter via `HelixEditBufferContext::getDspLoad`; setlists; keep the window as it is on
  reconnect (Cocoa, replacing `window_keep.js`).

**Phase 3 split** (2026-12-08, from the code before coding; confirmed by the owner as written, 2026-12-08).
- **The finding that shapes it** (*code*): almost everything phase 3 shows goes through one object. `focus_view.js`
  (the Workbench, Classic+, Focus Mode and Rig on stage all run it) calls `targetBinding` 54 times through 24 of its
  methods, and `tone_view.js` uses it for the immediate end of a preview, the picker's captures and the versions' knobs.
  On Windows that object calls two entries of HX Edit's editor (`HelixEditorLibrarian`, vtable +0x88 read, +0x7c write)
  and a few more beside them; on the Mac those entries keep their names
  (`HelixEditorLibrarian::getEditBufferParam` / `setEditBufferParam`, below), with the same arguments, the same value
  tags and the same write flags. So the binding is a Mac twin with the same API, and the pages' logic can stay as it
  is. What does not carry over is the window work: Windows draws the panes in separate WebView2 processes over HX
  Edit's window; the Mac has one docked WKWebView.
- **Differences** (Windows → Mac today):
  1. *The typed binding* (`target_binding.js`, 840 lines): 7 RVAs with byte guards, thiscall, 4-byte pointers; throws
     unless `Process.arch === 'ia32'`. Read `0x504f50` (editor +0x88), write `0x5178c0` (+0x7c, flags: bit 31 one undo
     step, bit 30 refresh the views), Variant destroy `0x1a1b30`, string Variant `0x1a6ac0`, slider value `0x23cb50`,
     and the editor's entries +0xa0..+0xe4 (move, add, remove, copy, paste, can-paste, undo-open / close, undo, redo,
     can-undo/redo). Mac: nothing; 2-3 / 2-4 write a block's slot only through the Model control of the block shown
     (`nam.setSlot`). *Code:* every one has a named Mac function (3-1's mapping below for the five the reads and
     `setIndex` need; for the chain edits by name: `moveEditBufferItem`, `addEditBufferItem`, `removeEditBufferItem`,
     `copyEditBufferItem`, `pasteEditBufferItem`, `canPasteEditBufferItem`, `undoEditBuffer`, `redoEditBuffer`).
     *Hypothesis:* undo-open / close are `beginCompoundOperation` / `endCompoundOperation`, and can-undo/redo is
     `getCurrentUndoRedoOperation`; each needs its disassembly before use. Blocks everything below.
  2. *The Workbench script* (`focus_view.js`, 1,461 lines): logic over the binding, plus a few x86 reads of its own: the
     `Process.arch` check and byte guard, a widget's origin (`0x3b7e00`), the model selector's notification hook
     (`0x218a00`), the editor's undo index and size (+0x294 / +0x290), widget geometry (+0x54, +0x14), the chain probe.
     Mac: nothing. *Code:* the Mac has these by name or Floor-checked layout already (`handleEdLibNotification`, the
     editor's undo index +0x3fc from 2-1); the undo size is *hypothesis* (+0x3f8, beside the index). Blocks: running the
     script on the Mac at all means moving those reads behind the native adapter (Approach 1), which changes a file
     Windows runs.
  3. *The pane host*: Windows runs `focus_view.cs` (369 lines) as its own WebView2 process placed over HX Edit's
     window, driven by `focus_view.py` (1,290) and `workbench.py` (570); the layouts (Workbench, Classic+, Rig on stage)
     cover HX Edit's screen, Focus Mode docks. Mac: `pane_host_macos.m` docks one WKWebView over a PRVW
     (`hx_pane`, `hx_tone_browser`); `window_host_macos.m` has the window queries. *Code:* `FocusView` starts its pane
     with a `process_factory` (default `subprocess.Popen` of the C# exe) and talks to it by messages, so a Mac pane can
     stand in for the process without changing the Python logic (*hypothesis* until the message set is read through).
     *Experiment (2-1):* a pane must sit above HX Edit's layers (`zPosition`), else HX Edit's panels draw over it.
  4. *The snapshot values grid* (`focusGridStep`, `focusValues`): `recallSnapshot`, `setValue` (single / begin / move
     / end / refresh), `peekTree`, `peekGlobal`, the snapshot rename. Mac: nothing. *Code:* the Mac write tests the
     same two flag bits (below), so the drag-as-one-undo-step scheme should hold; Floor-checked only once a write runs.
  5. *Chain edits* (add, insert, remove, move, across the paths, the split and the mixer, model change, undo / redo):
     the editor's entries of difference 1. Depends on 1–3.
  6. *The DSP meter* (`dsp_meter.js`, 73 lines): hooks `0x4972b0` to learn the device object and calls `0x495f90`
     (device, dsp) → load / 100; `dsp_meter.py` (shared) words it. Mac: nothing. *Code:*
     `HelixEditBufferContext::getDspLoad(int)` and `HelixEditorService::getDspLoad(int, float*)` exist by name.
     *Hypothesis:* they ask the device as `0x495f90` does (each read is a device request; needs its disassembly).
  7. *Setlists* (`setlists.js`, 239 lines): the Presets list's controller (constructor `0x240210`, its handler
     `0x244a60`, fields +0x54 / +0x29c / +0x2b0 / +0x40) and the setlist chooser's items. Mac: nothing. *Code:*
     `HXPresetViewController`'s constructor, `onUIEvent` and `OnWidgetNotify` exist by name; the arm64 fields are to be
     derived.
  8. *The window on reconnect* (`window_keep.js`, 138 lines): stops HX Edit's `ShowWindow(SW_SHOWNORMAL)` at one call
     site so a maximized window stays maximized, and covers HX Edit's screen at start-up while a pane layout loads.
     Mac: nothing. *Experiment (2-4):* on a replug HX Edit removes its whole editor and rebuilds it in the same window;
     whether the Mac window moves, un-zooms or leaves full screen was not watched (*hypothesis:* nothing to stop on the
     Mac; the start-up cover is still needed once a pane layout is saved).
  9. *The way in*: `nav_banner.js` (Windows' banner that opens TONE3000 and the library) has no Mac counterpart: the Mac
     opens them from the TONE3000 row and the library tab (2-1, 6-4). `nam_sidebar.js` is host / model work only, no
     native call (*code*): it may load on the Mac as it is.
  10. *Left from phase 2* (*code*): the tray and its Stop / Save (`tone_side.html`, `workbench_layout.js`); the Plays on
      row (`chooseTarget` / `target`, `steerPreview`, `pagePick`, `previewSteps`); End preview, which is the
      Workbench's (the Mac's docked pane ends a preview by Close); the immediate end of a preview on a block not shown,
      which needs difference 1 (today the Mac waits for the block: `TONE_AWAY`); the Mac's End keeps the session bound
      (Windows' `afterRestore` unbinds it and raises the version).
  11. *Not on the Mac* (Approach 3): `menu_row.js`, `menu_dark.js`, `window_frame.py`'s title-bar work.
- **Slices** (in order of dependency; each Floor-checkable on its own):
  - **3-1, the typed binding: reads, and a block's slot** (difference 1, the part phase 2 needs). Mac-only: a new
    `target_binding_macos.js` with `installTargetBinding`'s API (`peekSlot`, `peekModel`, `peekValue`, `peekGlobal`,
    `peekTree`, `setIndex`, `capture` / `read` / `restore` / `release`), the launcher loading it, a read-only check in
    `tone_macos.js`'s trace. Floor: reads against HX Edit's screen, one `setIndex` on a block not shown.
  - **3-2, a preview ends at once on a block not shown** (difference 10, its last two items). Mac-only
    (`tone_macos.js`): the give-back, the release by name and Close away write the block's slot through the binding;
    `TONE_AWAY`'s wait goes (recovery stays, for a quit).
  - **3-3, the rest of the binding** (differences 1, 4, 5): `setValue` / `setValues`, `recallSnapshot`,
    `renameSnapshot`, `writeTree`, the chain edits, undo / redo / can-undo. Mac-only; each write is Floor-checked once
    by a trace-driven test (the owner's agreement per write), as Windows' were.
  - **3-4, the Workbench script on the Mac** (difference 2). **Shared change:** `focus_view.js`'s native reads move
    behind the adapter (`native_win.js` keeps today's RVAs and guards; `native_mac.js` gets the Mac's), its own commit
    saying what it changes for Windows (nothing in behaviour), asked of the owner first; `mac-groundwork` would need
    rebuilding. Floor: none on its own (the script runs, nothing shown yet); it lands with 3-5.
  - **3-5, the pane host for the layouts** (difference 3): a full-window child WKWebView over HX Edit's content view
    (Workbench, Classic+, Rig on stage) and Focus Mode docked, in `pane_host_macos.m`; `FocusView` / `WorkbenchView`
    driven from the Mac launcher through a Mac pane in place of the C# process. Mac-only if `process_factory` is
    enough; otherwise a small shared change to `focus_view.py` / `workbench.py`, asked first. Floor: the Workbench shows
    01B's chain and values, a knob edit, the snapshot grid, a chain edit, Undo.
  - **3-6, the Workbench's preview controls** (difference 10's first three items): tray Stop / Save, Plays on, End
    preview, End's unbinding as on Windows. Mac-only (`tone_macos.js`: the steering fields in `toneTarget`).
  - **3-7, the DSP meter, setlists and the window on reconnect** (differences 6–8): Mac twins
    (`dsp_meter_macos.js`, `setlists_macos.js`) and, if the replug moves the window, a Cocoa keeper. Mac-only.
- **Not phase 3:** versions, `switchModel`, `rollBack`, `setModelCapture`'s use by versions (phase 4); Level presets,
  training, Send to Floor (phase 4); packaging (phase 5). The chain-probe research mode stays Windows-only.

**Slice 3-1, scope (2026-12-08, from the code before coding).** The typed EditBuffer binding on the Mac: reads, and a
block's slot. Mac-only.
- *The mapping* (Windows RVA → Mac, each with its evidence; *disassembly* of HX Edit 3.82 arm64 `92d22d28…`):
  | Windows | Role | Mac | Evidence |
  |---|---|---|---|
  | `0x504f50` (editor +0x88) | read a value (dsp, &group, &key, &out) → <0 refused | `HelixEditorLibrarian::getEditBufferParam(int, L6Variant const&, L6Variant const&, L6Variant&)` | vtable `__ZTV20HelixEditorLibrarian` +0x10 +0x118 holds it; +0x30..+0x38 empty `out` to {9, 0}; +0xd0 locks the editor's mutex (+0x248); +0x1f0 `HelixEditBufferContext::getParam(dsp, group, key)` on the context at +0x228; returns 0, −4 when the value is empty (tag 9 / a null string), −8002 with no context (+0x334, +0x448) |
  | `0x5178c0` (editor +0x7c) | write a value (dsp, &group, &key, &value, flags) | `HelixEditorLibrarian::setEditBufferParam(int, L6Variant const&, L6Variant const&, L6Variant const&, unsigned int)` | vtable +0x108; the flags in w5: `tbnz w5, #30` (+0x38, refresh) and `tbnz w25, #31` (+0x60, the undo step): the same two bits as Windows' `WRITE_FLAGS` |
  | `0x1a1b30` | destroy a Variant | `L6Variant::~L6Variant()` (`__ZN9L6VariantD1Ev`) | tags 10..14 own an object at +8, deleted through its vtable +8 (the same `sub 10; cmp 4` as Windows' bytes `83c0f683f804`) |
  | `0x1a6ac0` | a string Variant from C text | inline on the Mac: tag 10 at +0, at +8 a 16-byte `L6String` {`__ZTV8L6String`+0x10, rep null} assigned with `L6String::operator=(char const*)` | `L6HelixPreset::ReadNativePreset…`+0x88..+0xb4 (`mov w8, #0xa; str w8, [sp,#0x50]`, `operator new(0x10)`, `stp vtable, xzr`, `bl operator=`, `str x24, [sp,#0x58]`). The binding keeps the `L6String` in its own memory and ends it with `~L6String`, never `~L6Variant` (the read only takes `const&`; a copy shares the refcounted rep) |
  | `0x23cb50` (slider +0x1e0) | the slider's value as a Variant | `HXParamView::getParameterValue() const`, **not called**: it returns through x8, which a `NativeFunction` cannot give (as `GetAbsPosNS`, `native_mac.js`). The slot the Model control shows comes from `nam.modelSlot()` (the view's own read since phase 1) as `config.slot` | +0x14..+0x1c empties the result to {9, 0}; with the value type +0x190 = 0 it writes {4, rounded `GetParamVal`} (Windows: "valueType 0 emits signed integers") |
  | slider +0xf8 / +0x104 | its parameter's name ("Index"); a global (device) setting | `HXParamView` +0x180 (`getDspID`: `add x0, x0, #0x180`), +0x194 (`isDeviceSetting`: `ldrb w0, [x0, #0x194]`) | disassembly |
  | controller +0x34 / +0x80 / +0x84 | the editor, the block's dsp, its name | `HXModelSelectViewController` +0x60 / +0xf0 / +0xf8 | `tone_macos.js` since 2-1; +0xf0 *memory read* on the Floor (2-1's log) |
  | Variant tags | 1 u8, 4 s32, 5 u32, 6/7 64-bit, 8 float, 9 empty, 10 string, 11 bool; value at +8, 16 bytes | the same | `L6Variant::operator int()`'s jump table (tags 0..11: +0x38 `ldrb`, +0x78 `ldr w0`, …); `toString`+0x294 / `compare`+0x230 read tag 8 as `ldr s0, [x0, #8]` (a single float) |
  | editor +0x294 | the undo index | +0x3fc | `tone_macos.js` since 2-1, Floor-checked |
- `src/target_binding_macos.js` (new): `installTargetBindingMac(options)`, the same API as `installTargetBinding` for
  `peekSlot`, `peekModel`, `peekValue`, `peekGlobal`, `peekTree`, `setIndex`, `capture`, `read`, `restore`, `release`
  (the rest of its methods: 3-3). The same checks and sentences as Windows: places, keys, engines and IR models,
  slots 1–127, the stored value's own tag kept on a write. `editorReady`: the editor's vtable is
  `__ZTV20HelixEditorLibrarian`+0x10 and its +0x108 / +0x118 hold the write and read above. `capture(controller,
  model, config)`: the controller's vtable is the model selector's, the slider's is `HXSliderParamView`'s, not a global
  setting, named "Index" (*hypothesis* for the Mac's Model control: +0x180 is `HXParamView`'s DSP id; 3-2's Floor run reads
  it), and the edit buffer's Index equal to `config.slot` (the shown control's, from the caller). Writes only
  on HX Edit's main thread (`pthread_main_np`, in place of Windows' captured thread); reads anywhere (the editor's own
  mutex). `restore` uses `targetBindingRestoreAllowed` itself: `target_binding.js` is loaded on the Mac for that pure
  function (declaring it does nothing; its `installTargetBinding` is never called there). Pure, Node-testable parts:
  `macBindingDecode` (a Variant's tag and value), `macBindingEncode` (the write's tag and value for a stored tag).
- The launcher: `VIEW_SCRIPTS` gains `target_binding.js` and `target_binding_macos.js` after `native_mac.js`; the
  install is optional (a throw sends `targetBinding` `unavailable` and the rest runs, as on Windows); `installToneMac`
  gets it as a third argument.
- `tone_macos.js` (read-only): when the session binds a block, `navigation-target` adds what the binding reads for it
  (`typed`: slot, model) and whether that agrees with the Model control and the preset tree. Nothing else uses it yet
  (3-2).
- Tests first: `tests/test_mac_target_binding.py`: Node replays of `macBindingDecode` / `macBindingEncode`,
  `targetBindingRestoreAllowed` as the Mac's `restore` calls it, the guards' refusals (place, key, engine, slot,
  thread) under stand-ins; every symbol in the fixture list (`test_native_mac.py` reads the new file too); the
  launcher's order and the optional install; the trace's fields. `test_windows_untouched.py` unchanged.
- **Floor check** (needs the owner's agreement for the write): start-up on 01B; the NAM block selected →
  `navigation-target` `typed` {slot 3, `HD2_AmpNAMLite`}, agreeing. With the Dyn block selected (the NAM block not
  shown), from a second client (calls only, nothing hooked; HX Edit's main thread through the pane host's dispatch):
  `peekSlot` / `peekModel` of block4 (3, `HD2_AmpNAMLite`), `peekValue` of its `@enabled`, `peekGlobal`'s current
  snapshot and its name, against HX Edit's screen. With the owner's agreement: `setIndex` block4 → 10 while the Dyn
  block is shown; select the NAM block: slot 10 on screen; Undo once: back on 3, "Nothing to Undo". `restore` /
  `capture` are Node-replayed only (they need a preview: 3-2 checks them on the Floor).

**Slice 3-1, 2026-12-09: done, Floor-checked.**
- `src/target_binding_macos.js` (new): `installTargetBindingMac(options)` with `peekSlot`, `peekModel`, `peekValue`,
  `peekGlobal`, `peekTree`, `setIndex`, `capture` / `read` / `restore` / `release`; Windows' checks and sentences; the
  string Variant built inline (an `L6String` in Frida memory, ended with `~L6String`); writes only on HX Edit's main
  thread (`pthread_main_np`). Pure parts `macBindingDecode` / `macBindingEncode`; exports `MAC_BINDING_SYMBOLS`,
  `MAC_BINDING_LAYOUT`, `MAC_BINDING_TAGS`, `MAC_WRITE_FLAGS`.
- `start-hx-edit-nam-macos.py`: `VIEW_SCRIPTS` loads `target_binding.js` (for `targetBindingRestoreAllowed` only) and
  `target_binding_macos.js` after `native_mac.js`; the install is optional (a throw traces `target-binding`
  `unavailable`); `installToneMac` gets it as a third argument. `build-macos.py` ships both files.
- `tone_macos.js` (read-only through the binding): `toneTypedCheck`; `navigation-target` adds `typed` {slot, model,
  index} and `typedCheck` (`agrees` / `differs` / `unread`).
- The fixture list gains `~L6Variant`, `setEditBufferParam`, `getEditBufferParam`.
- Guards: `tests/test_mac_target_binding.py` (8: decode / encode, reads and string ownership, `setIndex`'s tag, flags and
  refusals, capture / read / restore / release with Windows' sentences, the API, the launcher, the read-only trace,
  `toneTypedCheck`); `test_native_mac.py`, `test_mac_view_launcher.py`, `test_mac_startup_hold.py`,
  `test_mac_tone_slot128.py` follow. No file Windows runs changed (`test_windows_untouched.py` passes unchanged).
- Process note: the code was written before its tests this slice (the brief asked tests first); the tests were then
  written against the scope above, not the code's output.

**Floor test, slice 3-1, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build with a temporary `editorAt` field in the trace, launched with
`launch-traced.sh` (`s31-1.log`, abandoned, then `s31-2.log`); Claude drove the UI with full-screen computer use; a
**second Frida client with calls only** (nothing hooked; each call run on HX Edit's main thread through
`hx_nam_dispatch`), loading `native_mac.js`, `target_binding.js`, `target_binding_macos.js` and a probe tail. The owner
agreed to the reads and one write: `setIndex` block4 3 → 10, then Undo, nothing saved).

| Test | Steps | Result |
|---|---|---|
| Start-up (1) | Launch traced (01B) | **Abandoned**: hold released after 683 ms, then the Floor left and rejoined USB five times in 6 s (launcher's IOKit watch, `connection-change` generations 1–7) and dropped off; HX Edit "Connection Interrupted", its Reconnect did nothing. No binding call had run. The owner replugged the cable (cause: a hardware fault, fixed by the owner after the run) |
| Start-up (2) | Quit, relaunch traced | **Pass**: hold released after 767 ms; three more drops in the first 10 s, then steady (`iokit` 1); 01B loaded, `target-binding` not `unavailable` |
| Typed read in the trace | 01B's NAM block selected, TONE3000 pane opened | **Pass**: `navigation-target` bound, dsp 0, slot 3, `HD2_AmpNAMLite`, `typed` {slot 3, `HD2_AmpNAMLite`, index 3}, `typedCheck` `agrees` |
| Reads, block not shown | Pane closed, Dyn block (Deluxe Comp) shown; second client `peekSlot` / `peekModel` / `peekValue(@enabled)` / `peekGlobal` / `peekModel` of every block | **Pass**: block4 slot 3, `HD2_AmpNAMLite`, enabled true; snapshot 0, names "SNAPSHOT 1"–"SNAPSHOT 4" (the screen: SNAPSHOT 1); dsp 0 blocks 0–6 Deluxe Comp, Minotaur, Teemah, Volume, NAM Lite, Vintage Digital, Dyn Plate: the chain on screen in order; undo index 0 |
| Write, block not shown | `setIndex(editor, 0, block4, 10)` with Dyn shown | **Pass**: returned true; read back slot 10, undo index 1; Edit menu "Undo Set Parameter"; NAM block selected: Model "10: FNDR BFSR VB Edge WRM2 CAB FREE" (the 5f-2 capture) |
| Undo | Edit → Undo Set Parameter | **Pass**: Model "3: TF JTM50 3…" on screen, read back slot 3, undo index 0; Edit menu "Nothing to Undo" / "Redo Set Parameter" |
| End | Quit HX Edit | Closed, no save prompt; no traceback, access violation, crash or `toneError` in either log; nothing saved on the Floor |

- **Experiment:** a typed write from outside the Model control (flags 0x80000000, the undo bit only) makes one undo step
  that HX Edit names "Set Parameter", and the Model control redraws when the block is selected: the Mac write path is
  the one Windows' `setIndex` uses.
- **Experiment:** the stored Index's tag is kept on the write (read back with the same decode, `index` 10 then 3).
- **Memory read:** the edit buffer holds the block's slot as its Index (3 / 10) and the preset's model names
  (`HD2_AmpNAMLite`, `HD2_CompressorDeluxeComp`, …) as string Variants; `peekModel`'s decode of tag 10 reads them.
- **Experiment:** reads from a second client (calls of `getEditBufferParam`, the editor's own mutex) and one write on the
  main thread did not disturb the view's hooks (the session's trace went on; the caption trace followed both changes).
- **Hypothesis, not checked:** the Model slider's DSP id at `HXParamView` +0x180 reads "Index" (`capture` is
  Node-replayed only; 3-2 reads it with a preview).
- **Experiment:** the Floor's USB drops at launch came before any binding call; the binding ran only after the
  connection settled. Cause: a hardware fault on the USB connection, found and fixed by the owner after this run (not
  this slice). No retest needed: every check ran on a steady connection.
- HX Edit kept the preset name in italics (edited) after the Undo; the quit asked nothing and saved nothing.
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged. Floor memory:
  `preview` null.

**Slice 3-2, scope (2026-12-09, from the code before coding).** A preview ends at once on a block not shown. Mac-only
(`tone_macos.js`; no file Windows runs changes: `nam_view.js` already gives `nativeModel()`, the Model slider Windows'
`captureTarget` binds).
- *Today* (*code*): `restore` with the bound block not shown (`where === 'away'`) goes through `toneGiveBack` with
  `same` false → `stay` (Close: `TONE_AWAY`; End: "Return to the original NAM block…"); an automatic end goes to
  `releaseDetached(…, away)` → `away` → waits every 2 s until the block is shown; `releaseByName`'s `away` leaves it to
  recovery. The block's slot is written only through the shown Model control (`nam.setSlot`).
- *Windows* (*code*, `tone_view.js` `captureTarget` / `restoreOwnedPreview`): the block is captured as a typed target
  when it binds; the give-back reads it (`targetBinding.read`) and, unless its own Model control is on screen on 128,
  writes it back with `targetBinding.restore(target, originalSlot, {context, expectedSlot: 128})`; the poll confirms by
  `read`, and when the block comes back on screen with its control still on 128 sets the control too (`refreshed`).
- *The Mac, this slice:*
  - `apply` (an audition), on HX Edit's main thread before `playPreview`: `binding.capture(state.controller,
    nam.nativeModel(), {context: contextVersion, slot})` → `state.target`; a throw (no binding, the slider's name not
    "Index", …) leaves `state.target` null and today's behaviour stands (`TONE_AWAY`, the wait). Traced `typed-target`
    {stage `captured` | `unavailable`, reason} (no names). `endTrial` releases it.
  - `restore`, block not shown and `state.target` valid in this context: `toneGiveBack` with the block addressed by its
    typed read (`same` true, `slot` from `binding.read`); `set` → `binding.restore` (main thread; refused unless the
    block still reads 128, its engine and value type unchanged) → confirmed by `binding.read` (3.5 s) → `release128`.
    `kept` / `back` / `gone` / `taken` / `stay` as today. If the block comes on screen during the confirm with its
    Model control on 128, `nam.setSlot(keep)` once (Windows' `refreshed`). Close, End, the next tone and the automatic
    end all take this path, so `TONE_AWAY`'s wait goes while a target exists.
  - `releaseByName`'s `away` (a connection change: the typed target's context has gone, as on Windows): the record's
    block read with `peekModel` (a supported NAM engine) and `peekSlot` = 128 while 128 holds the preview by name →
    `setIndex(record.originalSlot)` and confirmed by `peekSlot`, then 128 released as today; otherwise left to
    recovery as today. Pure step: `toneConnectionEndStep` gains `typed` (the record block's slot, or null) → kind
    `typed` when not selected and `typed === 128`.
  - Recovery at the next launch stays selection-based (a quit: no session, no target).
- *Hypothesis to check on the Floor:* `capture`'s slider name check: `HXParamView` +0x180 reads "Index" for the NAM
  block's Model control (3-1 did not run `capture`). If it reads something else, `typed-target` says `unavailable`
  and the slice stops there for a decision.
- Tests first (`tests/test_mac_tone_typed_end.py`): Node replays of `toneConnectionEndStep`'s `typed`; the wiring
  (`apply` captures before `playPreview` on the main thread, `endTrial` releases, `restore`'s away branch uses
  `binding.read` / `binding.restore` and falls back to today's without a target, the automatic end's away no longer
  waits with a target, the `refreshed` step, `releaseByName` uses `peekSlot` / `setIndex`); `toneNamFromView` passes
  `nativeModel`. `test_windows_untouched.py` unchanged.
- **Floor check** (the owner's agreement: auditions in 128, unsaved edits to 01B, undone): a preview on 01B's NAM block
  → `typed-target` `captured`; select the Dyn block, Close → block4 back on 3 at once (the trace `restore-accepted`,
  128 `<EMPTY>`, record `null`), checked by selecting the NAM block. (The next tone needs a NAM block bound, and 01B has
  one, so it is Node-replayed only.) A preview, Dyn selected, unplug / replug (if the owner agrees),
  Close → typed by name. HX Edit's Undo list afterwards: say what it shows.

**Slice 3-2, 2026-12-09: done, Floor-checked.**
- `tone_macos.js`: `toneGiveBackRoute` (saved / detached / same / typed / away); `toneConnectionEndStep` gains
  `typed` (the recorded block's edit-buffer slot: 128 → `typed`, 1–127 → `release`). `captureTarget` in `apply` (an
  audition, main thread, before `playPreview`), traced `typed-target` `captured` / `unavailable`; `endTrial` releases
  it. `restoreTyped`: `binding.read` → `toneGiveBack` (`same` true) → `binding.restore` → confirmed by `binding.read`
  (with Windows' `refreshed` step) → `release128`. `autoEnd` holds the export and no longer waits while a typed target
  is valid. `releaseByName` reads the record block with `peekSlot` (Floor present, 128 holding the preview by name) and
  writes `setIndex(originalSlot)`, confirmed by `peekSlot`. The bridge passes `nativeModel`. `TONE_AWAY` and the wait
  stay for a preview without a target.
- Guards: `tests/test_mac_tone_typed_end.py` (9); `test_mac_tone_autoend.py` (the route's string) and
  `test_mac_target_binding.py` (the calls the tone script may make: 3-1's reads plus capture / read / restore / release /
  setIndex) follow. No file Windows runs changed (`test_windows_untouched.py` passes unchanged). Suite 1,550 passed,
  53 skipped, 1 failed (the known `test_workbench_floor_send`, no Tk).

**Floor test, slice 3-2, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build, launched with `launch-traced.sh` (`s32-1.log`); USB
hardware fixed by the owner before the run; Claude drove the UI with full-screen computer use; the owner unplugged and
replugged USB at the Floor; no second client. The owner agreed to auditions in 128, unsaved edits to 01B and the
unplug).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB | **Pass**: hold released after 887 ms; `connection-change` generation 0; no drops |
| Capture | 01B's NAM block → TONE3000 → Friedman BE-100 Deluxe → Select Tone | **Pass**: `typed-target` `captured` dsp 0, originalSlot 3; the preview plays from 128 |
| 1. Block not shown | Dyn block selected (then the pane's Close) | **Pass**: the selection change's automatic end ran at once (`selection-changed`): `observed` 128 → `restore-accepted` 3 → `completed` in 0.14 s, `ended`, not waiting. The NAM block selected: "3: TF JTM50 3…"; 128 `<EMPTY>` |
| 2. Preview, unplug / replug | A second preview (captured again); the owner unplugged (16:26:39) and replugged 6 s later | **Pass**: `connection-change` 1 / 2 with the preview `quarantined`; the page "The Floor's connection changed…Press Close…" |
| 2. Close away, by name | Dyn selected (no automatic end while quarantined), Close | **Pass**: `preview-quarantine` `typed` → `restore-accepted` (typed) → `completed` within 40 ms; the NAM block selected: slot 3; 128 `<EMPTY>` |
| End | Quit HX Edit | Closed, no save prompt; no traceback, access violation, crash or `toneError`; Floor memory `preview` null |

- **Experiment:** `capture` accepts the Mac's NAM Model slider: `HXParamView` +0x180 reads "Index" (3-1's
  *hypothesis*, now checked), and the edit buffer's Index agreed with the control (3).
- **Experiment:** a preview whose block is deselected ends at the selection change itself (the automatic end's
  `selection-changed`), not at a later Close: a Close with the block not shown and a valid target is not reached by
  hand; the same `restoreTyped` runs for both (Node / wiring guards for the Close).
- **Experiment:** after a reconnect the record block read 128 through the edit buffer (`peekSlot`) with the editor
  pointer from before the unplug: HX Edit's `HelixEditorLibrarian` outlives its editor UI's rebuild.
- HX Edit's Edit menu after each give-back: "Undo Set Parameter" (the preview's two steps, as in 2-2); not undone, since
  undoing would put the block back on 128 (now empty).
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged (the block's
  slot back to 3 is its saved slot; nothing saved). Floor memory: `preview` null.

**Slice 3-3, split (2026-12-09, from the code).** The Workbench (`focus_view.js`) calls 24 of the binding's methods;
half of them are chain edits, each with its own native entry and checks. 3-3 goes in two Floor-checkable parts:
**3-3a** values, snapshots, the controller / footswitch tree, undo / redo / can-undo (one native write already
Floor-checked, plus the editor's undo entries); **3-3b** the chain edits (`setModel`, `setModelCapture`, `addModel`,
`addCapture`, `insertBlock`, `removeBlock`, `moveBlock`, `moveAcross`, `moveSplit`, `selectNode`, `removeNode`,
`restoreNode`). Both Mac-only.

**Slice 3-3a, scope (2026-12-09, from the code before coding).**
- *The mapping* (Windows → Mac; *disassembly* of HX Edit 3.82 arm64 `92d22d28…`; the vtable `__ZTV20HelixEditorLibrarian`
  +0x10 read by name, its order Windows' one for one, one slot later from +0x88):
  | Windows | Role | Mac | Evidence |
  |---|---|---|---|
  | editor +0x7c, flags | every value write | `setEditBufferParam` (+0x108, 3-1) | the flags' low nibble: 1 / 2 / 3 → the drag's begin / end / move (`and w8, w25, #0xf; cmp #3 / #2 / #1` at +0x1c..+0x2c), bit 31 the undo step, bit 30 refresh: Windows' `WRITE_FLAGS` |
  | +0xd4 / +0xd8 | open / close one undo step (`setValues`) | +0x1b0 `beginCompoundOperation(unsigned)` / +0x1b8 `endCompoundOperation(int)` | begin: bit 31 → `L6EdLib_UndoMgr::beginUndoableAction(10, …)`; end: `aggregateBlockMoves`, then `completeUndoableAction` only for a result ≥ 0 (`tbnz w20, #31`) |
  | +0xdc / +0xe0 | Undo / Redo | +0x1c0 `undoEditBuffer()` / +0x1c8 `redoEditBuffer()` | tail calls of `L6EdLib_UndoMgr::doUndo` / `doRedo` on the editor +0x3d0; an int, −4 seen as a refusal |
  | +0xe4 (0 / 1), a pointer | can Undo / Redo | +0x1d0 `getCurrentUndoRedoOperation(bool)` → **an int** | `getCurrentUndoOperation` / `getCurrentRedoOperation`: the record at the undo position, its "operation" as an int (`operator int`). *Hypothesis:* 0 = none (an empty record's int); checked on the Floor against the Edit menu |
- `target_binding_macos.js` gains Windows' `writeTree`, `recallSnapshot`, `renameSnapshot`, `setValue`, `setValues`,
  `undo`, `redo`, `canUndo`, `canRedo`, with Windows' checks, kinds, flags and sentences (`storedType`, `fixedKeys`,
  32 keys at most, the name's 10 printable characters, read back); the entries called through the editor's vtable
  after checking each holds the named function (Windows' `editorEntry`); writes on the main thread only (as 3-1).
  Pure parts for Node: `macTreeType(kind, stored)` and `macStoredType(stored, value)`.
- Nothing calls them yet on the Mac (the Workbench is 3-4 / 3-5): Floor-checked from a second client (calls only, on
  the main thread through `hx_nam_dispatch`, as 3-1), each write with the owner's agreement and undone.
- Tests first (`tests/test_mac_target_binding.py` grows): the new symbols in the fixture; Node replays of the pure
  parts; under stand-ins: each method's refusals, the Variant it writes (tag, value, flags), `setValues` inside one
  begin / end with flags 0 then a refresh pass, `endCompoundOperation` given the result, `renameSnapshot`'s read-back,
  `canUndo` / `canRedo` from the int; the API now Windows' minus the chain edits.
- **Floor check** (the owner's agreement per write; 01B; nothing saved; each undone): from a second client, with the
  Edit menu checked each time: `canUndo` / `canRedo` at "Nothing to Undo"; `setValue` of the Dyn block's Threshold
  (single) → on screen, `canUndo` true; `undo` → back, `canRedo` true; `redo` → again; `undo`. A drag-style
  `setValue` begin / move / end → one Undo step. `setValues` of two Dyn knobs → one step, both on screen. `recallSnapshot`
  1 then 0 (no undo step on Windows; say what the Mac's menu shows). `renameSnapshot` 0 → a test name, read back and
  on screen, then Undo. `writeTree` only read (`peekTree`), unless the owner wants a controller write tried.

**Slice 3-3a, 2026-12-09: done, Floor-checked.**
- `target_binding_macos.js`: `writeTree`, `recallSnapshot`, `renameSnapshot`, `setValue`, `setValues`, `undo`, `redo`,
  `canUndo`, `canRedo`, with Windows' checks, kinds, flags and sentences; `editorEntry` checks each vtable slot holds
  its named function; every write on the main thread. `MAC_WRITE_FLAGS` gains begin / move / end; pure
  `macTreeType`, `macStoredType`. The fixture list gains the five undo entries.
- Guards: `tests/test_mac_target_binding.py` grows by `TheRestOfTheValues` (6: values and drag flags, `setValues`' one
  step and refresh, snapshots, the tree's kinds, undo / redo / can-undo through named entries, the API = Windows' minus
  the chain edits). No file Windows runs changed. Suite 1,556 passed, 53 skipped, 1 failed (the known Tk one).

**Floor test, slice 3-3a, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not
stock 3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build with the temporary `editorAt` field, launched with
`launch-traced.sh` (`s33a-1.log`); a **second Frida client with calls only** (each on HX Edit's main thread through
`hx_nam_dispatch`); Claude drove the UI with full-screen computer use. The owner agreed to every write on 01B; each was
undone; nothing saved).

| Test | Steps (Dyn block shown) | Result |
|---|---|---|
| can-undo at rest | `canUndo` / `canRedo` | **Pass**: false / false; the Edit menu "Nothing to Undo" / "Nothing to Redo" |
| `setValue` single | Threshold −37.1 → −20 | **Pass**: read −20, undo index 0 → 1, `canUndo` true, menu "Undo Set Parameter"; the slider stayed at −37.1 (Windows' note: a slider-style write leaves HX Edit's views) |
| `setValue` refresh | −20 with `refresh` | **Pass**: the slider −20.0 dB; undo index still 1 (not kept for undo) |
| `undo` / `redo` / `undo` | through the binding | **Pass**: −37.1 on screen, `canUndo` false / `canRedo` true, menu "Nothing to Undo" / "Redo Set Parameter"; redo −20.0; undo −37.1 |
| Drag | begin −37.1, move −30, move −25, end −22, refresh | **Pass**: undo index 0 through begin and the moves, 1 at end; −22.0 on screen; one `undo` → −37.1 |
| `setValues` | Threshold −25, Mix 0.30 | **Pass**: one step (index 0 → 1); −25.0 dB and 30 % on screen; menu "Undo Move Item"; one `undo` → −37.1 dB, 59 % |
| `recallSnapshot` | 1, then 0 | **Pass**: the snapshot button "SNAPSHOT 2", then back; each recall one undo step ("Undo Set Parameter"); both undone → Snapshot 1, index 0 |
| `renameSnapshot` | 0 → "TEST 33A" | **Pass**: read back; the snapshot button "TEST 33A"; one step; `undo` → "SNAPSHOT 1" on screen |
| Tree | `peekTree` of the Dyn block's controller and footswitch keys | Nothing assigned on 01B (undefined); `writeTree` not written (Node only) |
| End | Quit HX Edit | Closed; no traceback, access violation, crash or `toneError` |

- **Experiment:** `getCurrentUndoRedoOperation(bool)`'s int is 0 when HX Edit's menu says "Nothing to …" and nonzero
  when it offers the step (the scope's *hypothesis*, checked at every step above).
- **Experiment:** the flags behave as on Windows: bit 31 one undo step; bit 30 alone redraws HX Edit's views and keeps
  no step; the low nibble's begin / move / end keep a drag as one step.
- **Experiment:** HX Edit labels a `beginCompoundOperation` step "Move Item" in its Edit menu (its compound op, 10);
  Undo takes the whole step back.
- **Experiment:** on the Mac a snapshot recall is an undo step ("Set Parameter"); whether Windows' is was not read.
- Left on the Floor: as before. 01B unchanged (every write undone; HX Edit's Redo list still held the last step at the
  quit; nothing saved).

**Slice 3-3b, scope (2026-12-09, from the disassembly and the code before coding).** The chain edits: `setModel`,
`setModelCapture`, `addModel`, `addCapture`, `insertBlock`, `removeBlock`, `moveBlock`, `moveAcross`, `moveSplit`,
`selectNode`, `removeNode`, `restoreNode`. Mac-only (`target_binding_macos.js`, its tests, the symbol fixture).
- *The mapping* (Windows → Mac; *disassembly* of HX Edit 3.82 arm64 `92d22d28…`, the vtable `__ZTV20HelixEditorLibrarian`
  +0x10 read by name; arm64 arguments in x0.., `this` first, no thiscall):
  | Windows | Role | Mac | Evidence |
  |---|---|---|---|
  | +0xa0 `0x5123c0` | move (dsp, &name, &cell, flags) | +0x148 `moveEditBufferItem(int, L6Variant const&, L6Variant const&, unsigned)` | the cell through `operator int`: a block → `HelixEditBufferContext::moveBlock(dsp, name, cell >> 16, cell & 0xffff, …)`; "split" → `moveSplit(dsp, cell & 0xffff)`, "join" → `moveJoin(dsp, cell & 0xffff)` (Windows' gap); `tbz w4, #31`: the undo record only with bit 31 |
  | +0xa8 `0x4ff300` | add (dsp, &symbol, &cell, flags) | +0x158 `addEditBufferItem(int, L6Variant&, L6Variant const&, unsigned)` | "join" → `addJoin(dsp, cell & 0xffff)`, "split" → `addSplit`, else `addBlock(dsp, symbol, cell >> 16, cell & 0xffff, &name, flags)`. **The item is not const:** after the add it is emptied (its object deleted through the object's vtable +8, the deleting destructor) and given a new string Variant: the new item's name on success (+0x60c..+0x65c), "" on a refusal (+0x78c..+0x828) |
  | +0xb0 `0x514bc0` | remove (dsp, &name, flags) | +0x168 `removeEditBufferItem(int, L6Variant const&, unsigned)` | "split" → `removeSplit`, "join" → `removeJoin`, else `removeBlock(dsp, name)`; `completeUndoableAction` only for a result ≥ 0 with bit 31 |
  | +0xb8 `0x5034b0` | copy (store, dsp, &name) | +0x178 `copyEditBufferItem(unsigned, int, L6Variant const&)` | → `copyObject(store, dsp, name)` under the editor's mutex |
  | +0xc4 `0x513620` | paste (store, dsp, &cell, flags) | +0x190 `pasteEditBufferItem(unsigned, int, L6Variant const&, unsigned)` | → `pasteObject(store, dsp, cell, low nibble = 0, low nibble = 1, &name, false, bit 8)`: bit 8 is Windows' 0x100 (the block taken from its own path) |
  | +0xc8 `0x500320` | can paste | +0x198 `canPasteEditBufferItem(unsigned, int, L6Variant const&, unsigned)` | the same `pasteObject` with its dry-run argument 1 (+0x78: `mov w7, #1`) |
  | +0xd4 / +0xd8 | one undo step | +0x1b0 / +0x1b8 (3-3a) | Floor-checked in 3-3a |
  | `@model`, `@cursor_dsp` / `@cursor_group` writes | setModel, setModelCapture, selectNode | `setEditBufferParam` (3-1) | Floor-checked in 3-1 / 3-3a |
- *HX Edit's own callers* (*disassembly*, `HXSignalFlowViewController::OnDrop`): the move at +0x5a8 with the name in a
  string Variant whose `L6String` is `operator new`'d (`bl __Znwm`, vtable, `operator=`) and the cell
  `{5, (row << 16) | col}` (`orr w8, w20, w19, lsl #16; mov w9, #5`); the add at +0xb64 with the symbol the same way, the
  cell `{5, …}` and flags 0x80000000 (`mov w4, #-0x80000000`); the paste at +0x10d0 / +0x110c from store 2 (`mov w1, #2`),
  inside `beginCompoundOperation` / `endCompoundOperation`. The same shapes and flags as Windows' (BOUND-TARGET.md).
- *What differs, and why:* the add's item must be HX Edit's to delete. 3-1's string Variant keeps its `L6String` in
  Frida's memory and ends it with `~L6String`; given to the add, HX Edit would `delete` that memory. So the add's item
  (`addModel`, `addCapture`, `insertBlock`, `restoreNode`) is made as HX Edit's `OnDrop` makes it: the `L6String` from
  `operator new` (libc++'s `_Znwm`, the one HX Edit imports: `U __Znwm`, no operator new of its own), and the Variant is
  ended afterwards with `~L6Variant`, which deletes whatever the add left in it. Every other argument stays 3-1's
  (const: the entries copy it; their records share the refcounted text). *Hypothesis:* the add's written-back name is
  the new block's name ("block7"); the Floor reads it (the binding finds the block as Windows does, from the edit
  buffer's cells, and does not rely on it).
- `target_binding_macos.js` gains the twelve methods with Windows' checks, cells, flags, undo steps and sentences; each
  entry called through the editor's vtable after checking it holds the named function (`editorEntry`); every one a write
  on the main thread only. `MAC_BINDING_SYMBOLS` / `MAC_BINDING_LAYOUT` gain move, add, remove, copy, paste, can-paste;
  the fixture gains the six names. The API is then Windows' whole.
- Tests first (`tests/test_mac_target_binding.py`, `TheChainEdits`): under stand-ins of the six entries over a model of
  the chain (blocks with `@path` / `@position`): each method's cells, flags, store and undo steps (begin / end with the
  outcome), its refusals with Windows' sentences, nothing written for a refusal; the add's item made with `operator new`
  and ended with `~L6Variant` after HX Edit replaced it (no Frida memory ever deleted by HX Edit); `insertBlock`'s null
  when the moves do not add up; `moveAcross`'s lane-B fallback and its `{down, …}`; the API equal to Windows'.
- **Floor check** (the owner's agreement per structural edit; 01B; nothing saved; each undone and checked on screen),
  from a second client (calls only, on HX Edit's main thread through `hx_nam_dispatch`), the Edit menu read each time.
  Too many writes for one pass, so two parts in one session:
  - *Part 1, single entries:* `setModel` of the Dyn block (block0) to another compressor → on screen, Undo;
    `addModel` on an empty cell of path 0 → a block there (and the add's written-back name read), Undo; `moveBlock` of
    the Volume block one place on → Undo; `removeBlock` of the Volume block → Undo; `selectNode` (only if 01B has a
    split / mixer: read first; nothing changes in the preset); `moveSplit` / `removeNode` / `restoreNode` only on a
    preset with lane B, so on 01B read only (`peekValue` of "split" / "join") unless the owner offers one.
  - *Part 2, one undo step each:* `setModelCapture` of the NAM block (block4) to `HD2_AmpNAMLite` slot 10 → one Undo
    puts slot 3 back; `addCapture` of a NAM block with slot 10 on an empty cell → one Undo removes it; `insertBlock` of
    a Gain-style model between two blocks with its moves → one Undo; `moveAcross` of the Volume block to path 1 (DSP 1)
    → one Undo puts it back on path 0.
  - Each refusal HX Edit gives is logged as it is (Windows' `-4` cases).


**Slice 3-3b, 2026-12-09: done, Floor-checked.**
- `target_binding_macos.js`: `setModel`, `setModelCapture`, `addModel`, `addCapture`, `insertBlock`, `removeBlock`,
  `moveBlock`, `moveAcross`, `moveSplit`, `selectNode`, `removeNode`, `restoreNode`, with Windows' checks, cells, flags,
  undo steps and sentences; each entry checked by name through the editor's vtable; every one on the main thread. The
  add's item made with `operator new` (`_Znwm`) and ended with `~L6Variant` (`heldString`); `blockCells` as Windows'.
  `MAC_BINDING_SYMBOLS` / `MAC_BINDING_LAYOUT` gain move, add, remove, copy, paste, can-paste; the fixture the six
  names. The API is now Windows' whole.
- Guards: `tests/test_mac_target_binding.py` `TheChainEdits` (6: models and a model with its capture, adds and the
  item HX Edit replaces, remove / move / split and mixer, the insert, across the paths, named entries and the main
  thread, the whole API), written first and seen failing; the harness models the add's write-back and counts any of the
  script's own memory HX Edit would delete (none). 3-3a's "minus the chain edits" check became the whole-API one. No file
  Windows runs changed (`test_windows_untouched.py` passes unchanged). Suite 1,562 passed, 53 skipped, 1 failed (the
  known `test_workbench_floor_send`, no Tk).

**Floor test, slice 3-3b, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build with temporary `editorAt` and add write-back traces, launched
with `launch-traced.sh` (`s33b-1.log`); a **second Frida client with calls only** (nothing hooked; each call on HX Edit's
main thread through `hx_nam_dispatch`); Claude drove the UI with full-screen computer use. The owner agreed to every
structural edit on 01B; each was undone and checked; nothing saved).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), Floor on USB; NAM block → TONE3000 pane once | **Pass**: `navigation-target` bound, slot 3, `typedCheck` `agrees`; the editor's address read; pane closed |
| Chain read | `chain` (both paths' cells, split / join, cursor) | DSP 0 lane A: Deluxe Comp, Minotaur, Teemah, Volume, NAM Lite (slot 3), Vintage Digital (`…V2`), Dyn Plate (`VIC_DynPlate`) at places 0–6; DSP 1 empty; both DSPs: split `HD2_AppDSPFlowSplitY` at 0, join at 8 (no lane B on either); undo index 0 |
| `setModel` on DSP 0 | block0 → Red Squeeze, then Kinky Comp | **Refused by HX Edit**: −8611 both ("Operation failed due to DSP overload", its error table): nothing changed, no step. The binding's sentence carries the code (`focus_view.js` already words −8611 as no room) |
| `addModel` | DSP 1, lane A place 0, Deluxe Comp | **Pass**: one step (index 1), on screen on path 2 |
| `setModel` | that block → Red Squeeze | **Pass**: read back, menu "Undo Change Model"; `undo` → Deluxe Comp; `undo` → DSP 1 empty, "Nothing to Undo" / "Redo Add Item" |
| `moveBlock` | Volume (block3) 3 → 7 | **Pass**: read back at 7, on screen last on the path, "Undo Move Item"; `undo` → place 3 |
| `removeBlock` | Volume | **Pass**: gone from the edit buffer and the screen (a gap at 3), "Undo Remove Item"; `undo` → back at 3 |
| `selectNode` | DSP 0, "join" | **Not shown on 01B**: both writes accepted (≥ 0), the cursor still read `[0, "block0"]` and the screen kept Deluxe Comp. HX Edit's own selection of the path's output writes the cursor (`[0, "outputA"]`), so the key is right; with no lane B HX Edit shows no split or mixer. Not judged; needs a preset with lane B |
| `moveSplit` / `removeNode` / `restoreNode` | — | Not run: 01B has no lane B (read only, as the scope said); Node-replayed |
| `setModelCapture` | NAM block (block4) → `HD2_AmpNAMLite` slot 10 | **Pass**: one step ("Undo Move Item", the compound op); the Model control "10: FNDR BFSR VB Edge WRM2 CAB FREE"; one `undo` → slot 3, "Nothing to Undo" |
| `addCapture` | DSP 1, place 0, NAM Lite slot 10 | **Pass**: returned "block0"; on screen on path 2 with "10: FNDR …"; one step; `undo` → DSP 1 empty |
| `insertBlock` | DSP 1 with Deluxe Comp (0) and Parametric EQ (1) added first; insert NAM Lite slot 10 at 1, the EQ moved to 2 | **Pass**: returned "block2"; Dyn, Amp, EQ on screen; one step ("Undo Move Item"); one `undo` → Deluxe Comp, EQ at 0 / 1; two more → DSP 1 empty |
| `moveAcross` | Volume DSP 0 → DSP 1, lane A place 0 | **Pass**: one step; on path 2 at once, gone from path 1; one `undo` → back at DSP 0 place 3, DSP 1 empty, "Nothing to Undo" |
| End | NAM block selected: "3: TF JTM50 3…"; quit | Closed, no save prompt; no traceback, access violation, crash or `toneError` in the log |

- **Experiment:** the add writes the new item's name back into its item, a string Variant (`{10, "block0"}`, `"block1"`,
  `"block2"`), the name the binding found from the cells each time (the scope's *hypothesis*). The `operator new`'d item
  given to HX Edit and ended with `~L6Variant` ran five times (four adds and the insert's) without a fault.
- **Experiment:** the chain entries' undo names: "Change Model", "Add Item", "Move Item", "Remove Item"; a
  `beginCompoundOperation` step reads "Move Item" whatever it holds (3-3a). Each Undo also puts HX Edit's selection back
  (after `setModelCapture`'s undo the Deluxe Comp was shown again).
- **Experiment:** HX Edit refuses a model change on a DSP it counts as full with −8611 before anything changes (DSP 0
  of 01B, with a NAM block); DSP 1 took the same models.
- **Experiment:** `moveAcross`'s paste took the block from its own path (gone from DSP 0 after the one step); whether
  the paste's 0x100 did it or the binding's removal after it was not told apart (the step was one either way).
- **Disassembly:** a refused add inside `insertBlock` (−8611, say) closes the step with the refusal;
  `endCompoundOperation` then skips `completeUndoableAction` and does nothing else (+0x40: `tbnz w20, #31` straight to
  `return 0`), and `L6EdLib_UndoMgr` has no way to cancel a step (begin / complete / undo / redo / clear only). So the
  moves before the add stayed done with no Undo for them. Windows' `insertBlock` is the same logic (*hypothesis* for its
  `0x5044b0`: no Windows binary on this Mac); `test_insert_between.py`'s fake HX Edit put the chain back on a refusal,
  which hid it. Fixed after this run (below).
- Seen in passing, not fixed (less likely than −8611 on an insert): `setValues` with a write refused part-way keeps the
  writes before it with no step; `moveAcross` with its removal refused after the paste would leave the block on both
  paths.

**Slice 3-3b follow-up, 2026-12-09: a refused insert puts the moved blocks back** (owner's agreement for the shared
change). `insertBlock` in `target_binding.js` (Windows) and `target_binding_macos.js`: when the add or a move inside the
step is refused, the blocks already moved go back to their places, in the reverse order, with flags 0, before the step is
closed, so a refusal changes nothing (as the function's comment promised). Only the move entry it already calls; no new
RVA or guard. Tests first: `test_insert_between.py`'s fake HX Edit no longer puts the chain back on a refusal (as HX Edit),
and a capture dropped between blocks on a full DSP leaves the chain as it was with no step
(`test_a_refused_add_puts_the_moved_blocks_back`); the Mac twin in `TheChainEdits`. Windows' caller (`tone_view.js`
`insertCapture`) already says "HX Edit did not take the capture there."; unchanged.

**Floor test, slice 3-3b follow-up, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**,
not stock 3.80; macOS 27.0.1; HX Edit 3.82 arm64; the fixed build with the temporary `editorAt` field, `s33b-2.log`; a
second Frida client with calls only, on the main thread; full-screen computer use; the owner agreed; nothing saved).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced (01B), NAM block → TONE3000 once | **Pass**: `typedCheck` `agrees`; editor address read |
| Refused insert | DSP 0: `insertBlock` of a Parametric EQ at place 4 (between Volume and the NAM block), moves block6 → 7, block5 → 6, block4 → 5 | **Pass**: "the insert was rejected (−8611)"; the edit buffer's cells as before (NAM block at 4, slot 3; Vintage Digital 5; Dyn Plate 6); the chain on screen unchanged; Edit menu "Nothing to Undo" / "Nothing to Redo", undo index 0 |
| End | Quit | Closed, no prompt; no traceback, access violation, crash or `toneError` |

- **Experiment:** HX Edit refused the add on DSP 0 after the three moves were sent, and the chain ended where it began
  with no undo step: the moves back ran. (That each move was made and then undone was not seen separately: no trace of
  the moves; the Node replays check the order.)
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged (every edit
  undone; nothing saved). No preview was made (Floor memory not read this run).

**Slice 3-3c, scope (2026-12-09, from the disassembly and the code before coding).** Amp+Cab on the Mac binding.
Mac-only (`target_binding_macos.js`, its tests). Upstream #60 (v0.8.2, merged at 842d44a) gave Windows' `setModel` /
`addModel` a fifth argument `withCab`: flag 0x200 OR'd into 0x80000000, refused for the split (`AMP_CAB_FLAG`). The
Mac twins took four arguments, so an Amp+Cab pick from the Workbench would add or change to the amp alone.
- *Disassembly* (HX Edit 3.82 arm64 `92d22d28…`):
  - HX Edit's own picker, `HXModelSelectViewController::handleUIModelChange` (+0x5fc..+0x624): for a model of the
    Amp+Cab category (`CategoryObj::getID` 0xa) the kind is `SubcategoryObj::isIRAmpCab` ? 0x200 : 0x100 (the current /
    the legacy cabs; a dual-cab model the same test; another category's subcategory 5: 0x300), else 0; then `orr w5, w23, #0x80000000` →
    the editor's vtable +0x108 (`setEditBufferParam`, +0x788) and `orr w4, w23, #0x80000000` → +0x158
    (`addEditBufferItem`, +0x89c). The same two writes and flags as Windows' comment (sides 11 / 12, 0x200 the current
    cabs).
  - `setEditBufferParam` passes its flags whole (`mov x4, x25`, +0x87c) to `HelixEditBufferContext::loadModel(int,
    L6String const&, L6Variant const&, unsigned, bool)`, which reads `flags & 0xf00` (+0x1ca0: `and w8, w28, #0xf00;
    cmp #0x200 / #0x100`). `addEditBufferItem` passes them (`mov x6, x20`, +0x5c8) to `HelixEditBufferContext::addBlock(…,
    unsigned, bool)`, the same `and w8, w27, #0xf00; cmp #0x300 / #0x200 / #0x100` (+0x4c4). Both replace the caller's
    kind only for an item that carries its own (`slot1model` / `stereo`, a pasted block): a plain symbol keeps it.
  - The undo record keeps the low 30 bits of the flags (`bfxil w9, w25, #0, #30`), so a Redo adds the cab again
    (*hypothesis* from the code; not Floor-checked).
- *The Mac, this slice:* `setModel(editor, dsp, blockName, symbol, withCab = false)` and `addModel(editor, dsp, row, col,
  symbol, withCab = false)` as Windows': flags `(0x80000000 | (withCab ? 0x200 : 0)) >>> 0`, `withCab` with the split
  refused ("unsupported block or model"). `MAC_WRITE_FLAGS` gains `ampCab` 0x200. Nothing else changes (`addCapture`,
  `insertBlock`, `setModelCapture` take no cab on Windows either).
- Tests first (`TheChainEdits`): `setModel` / `addModel` with `withCab` send 0x80000200, without it 0x80000000; the
  split with `withCab` refused, nothing written; the Mac's parameter lists equal Windows' (`length` and names).
- **Floor check** (the owner's agreement; 01B, DSP 1 only, since DSP 0 refuses model changes and adds with −8611;
  nothing saved; each undone): from a second client (calls only, main thread), the Edit menu read each time: `addModel`
  of an amp with `withCab` on DSP 1 lane A place 0 → amp and cab on screen, one Undo step; Undo → DSP 1 empty. Then
  `addModel` of a plain block there, `setModel` of it to the amp with `withCab` → amp and cab, one step; two Undos →
  empty.

**Slice 3-3c, 2026-12-09: done, Floor-checked.**
- `target_binding_macos.js`: `setModel(…, withCab = false)` and `addModel(…, withCab = false)` with Windows' parameter
  lists; flags `0x80000000 | 0x200` for an amp with its cab; `withCab` with the split refused. `MAC_WRITE_FLAGS.ampCab`.
- Guards: `TheChainEdits` gains `test_an_amp_with_its_cab_as_hx_edits_picker_asks` and
  `test_the_model_methods_take_windows_arguments` (written first, seen failing: 0x80000000 sent, four parameters). No
  file Windows runs changed (`test_windows_untouched.py` passes unchanged). Suite 1,577 passed, 53 skipped, 1 failed
  (the known `test_workbench_floor_send`, no Tk).

**Floor test, slice 3-3c, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not
stock 3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build with the temporary `editorAt` field, launched with
`launch-traced.sh` (`s33c-1.log`, abandoned; `s33c-2.log`, abandoned; `s33c-3.log`); a **second Frida client with calls
only** (nothing hooked; each call on HX Edit's main thread through `hx_nam_dispatch`); Claude drove the UI with
full-screen computer use. The owner agreed to the edits on 01B's DSP 1; each undone; nothing saved).

| Test | Steps | Result |
|---|---|---|
| Start-up (1) | Launch traced (01B); NAM block → TONE3000 once; pane closed | **Abandoned before any write**: `typedCheck` `agrees` at 20:08; the session then sat idle ~40 min; at 20:51 HX Edit showed "Connection Interrupted" (Reconnect) with the Floor still on USB (`ioreg`), no USB change in the launcher's watch, no `connection-change`. Reads still worked (01B as expected, undo index 0). Quit (no prompt) |
| Start-up (2) | Relaunch traced | **Abandoned**: hold released after 805 ms, but HX Edit "No device connected" for 25 s with HELIX on USB. Quit; the owner replugged the Floor's USB |
| Start-up (3) | Relaunch traced | **Pass**: hold released after 842 ms, `connection-change` generation 0, slot check complete (12); `navigation-target` bound, slot 3, `typedCheck` `agrees` |
| `addModel` with its cab | DSP 1, lane A place 0, `HD2_AmpBritPlexiBrt`, `withCab` | **Pass**: one step (undo index 0 → 1); the block's `@type` 3; on screen one Amp+Cab block "Brit Plexi Brt" with cab "4x12 Greenback 25" (Guitar); menu "Undo Add Item" |
| Undo | `undo` | **Pass**: DSP 1 empty, an empty place on screen; "Nothing to Undo" / "Redo Add Item" |
| `setModel` with its cab | `addModel` Deluxe Comp there (index 1), then `setModel` block0 → `HD2_AmpBritPlexiBrt`, `withCab` | **Pass**: one step (index 1 → 2); `@type` 3; on screen Amp+Cab "Brit Plexi Brt" / "4x12 Greenback 25"; menu "Undo Change Model" |
| Undo × 2 | `undo`, `undo` | **Pass**: Deluxe Comp, then DSP 1 empty; "Nothing to Undo"; the NAM block still "3: TF JTM50 3…" |
| End | Quit HX Edit | Closed, no prompt; no traceback, access violation, crash or `toneError` in the log |

- **Experiment:** flag 0x200 on the model write and on the add gives HX Edit's Amp+Cab block (one block, `@type` 3)
  with the current Guitar cab, as its picker's Amp+Cab row does (the scope's *disassembly*, now seen). The cab came
  from HX Edit's defaults for that amp.
- **Experiment:** each is one undo step with HX Edit's own names ("Add Item", "Change Model").
- **Hypothesis, not checked:** a Redo of such a step adds the cab again (the record keeps the flags' low 30 bits).
- **Experiment:** the lost connection in the first launch came while HX Edit sat idle with nothing written and no USB
  change seen by macOS; a fresh launch could not find the Floor until the owner replugged it. Not this slice's code
  (no write had run); cause not known (3-1 saw a USB fault the owner fixed; this one cleared with a replug).
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged (every edit
  undone; nothing saved). No preview was made.

**Slice 3-4, scope (2026-12-09, from the code and the disassembly before coding).** The Workbench script
(`focus_view.js`) with its native reads behind the platform adapter. **A shared change** (files Windows runs), asked of
the owner first; its own commit.
- *What the seam commit already moved* (*code*, `mac-groundwork` 56c19cb): nothing of `focus_view.js` (it is not in that
  commit). `native_win.js` already has the roles `nam_view.js` uses, among them `fn.widgetOrigin` (0x3b7e00), the
  `editorNotification` site (0x218a00) and `layout.notificationName`; `native_mac.js` the same roles by symbol
  (`handleEdLibNotification`, `widgetOrigin` read from the data block, `widgetId` / `widgetParent` / `widgetBox`).
- *Its native reads today* (*code*; Windows → Mac):
  | Read | Windows (stays, moved unchanged) | Mac | Evidence (Mac) |
  |---|---|---|---|
  | the platform check | `Process.arch === 'ia32'`, pointer size 4, "Focus Mode requires HX Edit x86" | `arm64`, 8 | — |
  | its byte guard | `focusViewGuards` {`3b7e00`} (as `nav_banner.js`'s) | none: nothing patched; symbols resolved by name | — |
  | a widget's origin | `0x3b7e00` (thiscall, POINT out) | `native_mac.js` `widgetOrigin` (data +0x68, +4 / +8 up the parents +0x18, the proxy +0x100) | *disassembly* (phase 1) |
  | a widget's id, rectangle, parent | data +0x54: id +0, rect +4..+0x10, parent +0x14 | data +0x68: id +0, rect +4..+0x10, parent +0x18 | *disassembly* (`GetID`, `GetRect`, `GetParent`, phase 1) |
  | the notifications | `Interceptor.attach(0x218a00)`, the name at arg0 +4 → +0x10 | `HXModelSelectViewController::handleEdLibNotification` (x1: the name, an `L6String`, rep +8 → +0x10) | *code* (`nam_view.js` / `tone_macos.js` hook it), *experiment* (2-3) |
  | the undo index | editor +0x294 | +0x3fc | *experiment* (2-1, 3-3a) |
  | the undo ring's size | editor +0x290 (33) | **+0x3f8** | *disassembly*: `HelixEditorLibrarian::HelixEditorLibrarian()`+0x1a8 builds the undo manager at +0x3d0 with 32 (`mov w1, #0x20`); `L6EdLib_UndoMgr`'s constructor stores 32 + 1 at its +0x28 (`add w8, w25, #1; str w8, [x21, #0x10]`, x21 = this +0x18) and `getCurrentUndoOperation` reads the index at its +0x2c: +0x3d0 + 0x28 = +0x3f8, beside the index (the scope's *hypothesis*, now from the code; the value 33 is read on the Floor in 3-5) |
  | the chain probe (research, `res/chain-probe.flag`) | `focusChainProbe(base)`: RVAs and the editor's vtable 0x963dfc | none: Windows-only (phase 3 split) | — |
- *The change:*
  - `native_win.js` gains `createFocusViewNativeWin()`: the platform check, the guard table (`focusViewGuardsWin()`) and its check (the same
    sentences), `widgetBox(widget)` / `widgetId(widget)` (null without data) / `widgetParent(widget)`, `undoIndex(editor)`,
    `undoSize(editor)`, `onNotification({onEnter(name), onLeave})` (the hook on 0x218a00 with today's decoding),
    `chainProbe()` (`focusChainProbe` moved as it is). Every address and offset moved unchanged.
  - `focus_view.js`: `installFocusView(options, parts, native = createFocusViewNativeWin())`; every read above through
    `native`; no address, offset, `Process` or `Interceptor` left in it. `focusPaneBounds`, the pure parts and the
    logic unchanged.
  - `native_mac.js` (Mac-only) gains `createFocusViewNativeMac(symbols)` with the Mac column; `chainProbe` throws
    ("Windows only"), so the probe flag traces `chain-probe` `failed` as a failure does today.
  - The address map (`docs/hxedit-addresses.json`, `HXEDIT-ADDRESSES.md`): 0x218a00, 0x3b7e00 and the probe's
    entries name `native_win.js` instead of `focus_view.js`.
  - *What changes for Windows:* nothing in behaviour. The same addresses, guard, decoding, hook and order (the adapter is
    made where the reads were: at install, before the hook). The Windows launcher is unchanged: `native_win.js` is in
    the same script as `focus_view.js` (`view` + `before`), so the default argument finds it.
  - Not in 3-4: the Mac launcher loading `focus_view.js` (3-5, with its pane, where it is Floor-checked); `sfvc` /
    `edvw` / `main` as the Mac's view ids and the pane's coordinates (points) are 3-5's.
- Tests first: Node replays of `installFocusView` under a stand-in adapter (its reads go only through it; a stand-in
  with the Mac's offsets gives the Mac's undo index / size); `createFocusViewNativeWin` replayed on fake memory with
  today's offsets and guard; `createFocusViewNativeMac` the same with the Mac's and the symbols in the fixture;
  `focus_view.js` names no address (`0x…` outside comments), no `Process.` / `Interceptor.` / `NativeFunction`; the
  existing tests that pinned the moved lines follow them to `native_win.js`. Then `test_windows_untouched.py --update`
  in that commit, and the same commit cherry-picked onto `mac-groundwork` (which has no pin list).
- **Floor check:** none on its own (nothing on the Mac runs it yet); it lands with 3-5.

**Slice 3-4, 2026-12-09: done (no Floor check: it lands with 3-5).** A shared change, agreed by the owner.
- `native_win.js`: `createFocusViewNativeWin()` with `undoIndex` / `undoSize`, `widgetId` / `widgetParent` /
  `widgetBox`, `onNotification`, `chainProbe`; `focusViewGuardsWin()` (a function, not a `const`: the file holds only
  functions, and replays load it twice); `focusChainProbe` moved as it was. Every address, offset and sentence as
  `focus_view.js` had them.
- `focus_view.js`: `installFocusView(options, parts, native = createFocusViewNativeWin())`; every native read through
  `native`. No address, offset, `Process`, `Interceptor`, `NativeFunction` or memory read is left in it.
- `native_mac.js` (Mac-only): `createFocusViewNativeMac(symbols)`; `MAC_FOCUS_EVIDENCE` (the undo ring, 6 instructions,
  checked against the pinned HX Edit), `MAC_FOCUS_LAYOUT` {undoIndex 0x3fc, undoSize 0x3f8}. The fixture gains the two
  `L6EdLib_UndoMgr` symbols it cites.
- The address map: eight entries name `native_win.js` instead of `focus_view.js` (0x218a00, 0x3b7e00, the probe's
  entries and the editor's table); `HXEDIT-ADDRESSES.md` rendered again.
- *What changes for Windows:* nothing in behaviour. The same guard is checked first, then the probe, then the same
  hook on 0x218a00 with the same decoding; the reads are the same offsets. The Windows launcher is unchanged.
- Guards: `tests/test_focus_view_native.py` (11, written first and seen failing): the script names no address and
  installs under a stand-in with no Frida globals; the Windows adapter on fake x86 memory reads the old offsets,
  hooks the old address and checks the old guard with the old sentences; the probe hooks the same five entries; the
  Mac adapter on fake arm64 memory reads +0x3fc / +0x3f8 and the data block +0x68, hooks `handleEdLibNotification` and
  reads the name from x1; its evidence rows. Existing tests that pinned the moved lines follow them
  (`test_workbench.py`, `test_undo_after_load.py`, `test_focus_view.py`'s guard, `test_swap_one_undo.py`'s harness);
  `test_native_mac_layout.py` checks the new evidence. `test_windows_untouched.py --update` in this commit.

**Slice 3-5, scope (2026-12-09, from the code before coding).** The pane host for the layouts: the Workbench (with its
Classic+ and Rig on stage layouts, which are `workbench.html`'s own) and Focus Mode in WKWebViews over HX Edit's
window, driven by the shared `FocusView` / `WorkbenchView`. **Mac-only** (no file Windows runs changes).
- *Is `process_factory` enough?* (*code*, yes): `FocusView._start` calls `process_factory(pane_command(exe, window,
  profile, folders, page), stdin=…, stdout=…, …)` and then only writes `"P <json>"` / `"C <json>"` lines to
  `process.stdin`, reads JSON lines from `process.stdout`, and calls `poll()`, `wait(timeout)`, `kill()`. `exe` given
  (any path) means `prepare_focus` (csc.exe) never runs. The command carries everything the Mac pane needs: the page
  (`https://app.focus.example/workbench.html`) and `host=folder` for each picture folder. So a Mac stand-in for the
  process can be handed in as `process_factory`, and `focus_view.py` / `workbench.py` stay as they are.
- *The one difference in what the page is sent* (*code*): the catalog's picture URLs are
  `https://<host>.focus.example/…` (`focus_view._url`, WebView2's virtual hosts); a WKWebView cannot serve `https`
  itself, and the Mac pane serves `hxpane://<host>/…` (`pane_host_macos.m`, slice 4). The stand-in rewrites
  `https://<name>.focus.example/` to `hxpane://<name>.focus.example/` in the page address and in every `P` line. The
  pages build no such address themselves (*code*: none in `workbench.html`, `focus_view.html` or their scripts).
- *What `focus_view.cs` does that the Mac pane must do too* (*code*, its 369 lines): the pane starts hidden and is
  shown only with `visible` and a place over 60 × 60; each change of shown is posted to the page as
  `{"type":"shown","shown":…}` and the first showing is told to the launcher (`{"type":"shown"}`); a hidden pane gives
  the keyboard back to HX Edit; a dark background. Kept in the pane itself on Windows (not forwarded): `save` (Ctrl+S
  into HX Edit), `choose` (file dialogs), `export` (HX Edit's File menu); on the Mac these come up as actions and the
  launcher says "Not on this Mac yet" (below). `raise` has no Mac meaning: the pane is above HX Edit's layers by
  `zPosition` (2-1), always.
- *The view ids and the coordinates* (*code*): `main.xml` / `editor.xml` in the Mac app's Resources carry the same ids
  (`main`, `edvw`, `sfvc`); `createFocusViewNativeMac`'s `widgetBox` sums the data blocks' origins as `tone_macos.js`
  `bounds()` does for the TONE3000 pane over PRVW, which is Floor-checked to land in place (2-1): HX Edit's units are
  the content view's points, top-left, as `HXPane layout` takes them. *Hypothesis* until seen: the Workbench covers the
  window from its top to the edit panel's bottom, HX Edit's status strip below it.
- *The change:*
  - `pane_host_macos.m`: kinds `workbench` and `focus` are page panes (one of each at a time, beside `tone` and
    `page`); a page pane posts `shown` to the page on each change and emits `{"type":"shown"}` the first time, gives
    the keyboard back to HX Edit's content view when hidden, and has a black background. An "Unbound" menu in HX
    Edit's menu bar (`hx_unbound_menu`): Workbench, Focus Mode, Classic, a check on the one shown; a choice is an event
    to the hooks. (The way in: Windows has its menu row and banner, which are not on the Mac, phase 3 split 9 / 11.)
  - `pane_macos.js` (new): `installPaneHostMac()`: `paneCommand` messages run `hx_pane` on HX Edit's main thread
    (`hx_nam_dispatch`), an `open` with `hx_pane_window()`; the pane's events come back as `paneEvent`; the menu's as
    `unboundMenu`.
  - `tone_macos.js`: `installToneMac` returns the `toneView` part `focus_view.js` needs: `cursorBlock()` → `{editor,
    dsp, block}` of the block HX Edit has selected (the model controller `setupModelList` last ran for: +0x60, +0xf0,
    +0xf8, as today), null with none. The preview's steering (`steerPreview`, `pagePick`, `previewing`,
    `previewEnded`, `previewSteps`) is 3-6; `focus_view.js` tests for each before calling it.
  - `start-hx-edit-nam-macos.py`: the script gains `focus_view.js` and `pane_macos.js`; `installFocusView(options,
    {targetBinding, namView: …, toneView, setlists: null}, createFocusViewNativeMac())` is optional (a throw traces
    `focus-view` `unavailable`) and needs the typed binding. `namView` is handed over without `statusStrip` (the status
    strip's colour write searches HX Edit's widget memory for Windows' colours; not looked at on the Mac). The launcher
    builds `WorkbenchView` / `FocusView` on the Mac copy's Resources with the Mac stand-in.
  - `workbench_macos.py` (new): `MacPaneProcess` (the stand-in: `P` → `post`, `C` → `bounds` / `close`, the URL rewrite,
    events by session to its `stdout`), `MacLayouts` (what the Windows launcher's pane code does, for what the Mac has):
    the menu's choices and the page's `menu` (classic, focus) turn the panes on and off and post `focusMode`; the
    page's requests checked by the view's own checks (`checked_set`, `checked_add`, …) and posted as `focusCommand`;
    `undo` / `redo`; `layout` and `scenePin` kept in settings.json; `costs`; `failed` / `exit`. The undo ring's size
    from the first reading goes to the trace (`workbench` `undo-ring`).
  - The build ships `focus_view.js`, `pane_macos.js`, `workbench.html`, `focus_view.html`, `pane_controls.js`,
    `workbench_layout.js`, `focus_backgrounds/`, `helix_model_icons/icons.json` (the 3D renders stay out: 35 MB).
- *Not in 3-5:* Save (HX Edit's own File > Save, by the user), a preset load by Program Change (`load`, phase 4's
  MIDI), the file dialogs and exports, the tools over the Workbench (TONE3000, Level) and the preview controls (3-6),
  setlists, the DSP meter and the window on reconnect (3-7), Floor look / Art packs, the library, pins and prefs kept.
  Each says "Not on this Mac yet" on the page. The Workbench is not remembered across launches (HX Edit starts in
  Classic): remembering it needs the start-up cover (3-7).
- Tests first: the stand-in (open from `pane_command`, `P` / `C` / close, the rewrite, events by session, `stdout` ends
  on close and on an error); `WorkbenchView` end to end on the stand-in (on, bounds → open; ready → the catalog with
  `hxpane` addresses); `MacLayouts`' routes (a checked `set` posted, an unchecked one not, `undo`, `save` refused with
  the notice, classic turns it off and posts `focusMode`); the probe: `workbench` and `focus` panes open beside `tone`
  and `page`, `shown` to the page and once to the hooks, the menu's items and their event; the composed script installs
  under stand-ins with `installFocusView` and `createFocusViewNativeMac`; `cursorBlock` from the controller.
- **Floor check** (the owner's agreement; 01B; nothing saved; every edit undone and checked on screen and in the Edit
  menu): Unbound → Workbench: the Workbench covers HX Edit's screen and shows 01B's chain and its values (the trace's
  undo ring size 33); a knob edit on a block (one step, Undo); the snapshot grid shows the snapshots; a chain edit on
  DSP 1 (an add on the empty path, one step, Undo); Undo from the Workbench's own button; Classic → HX Edit's screen
  as before.

**Slice 3-5, 2026-12-09: done, Floor-checked.** Mac-only (no file Windows runs changed; `test_windows_untouched.py`
passes unchanged).
- `pane_host_macos.m`: kinds `workbench` / `focus` as page panes (black, `shown` to the page on each change and once to
  the hooks, the keyboard given back when hidden); `hx_unbound_menu`, the Unbound menu before Help, looked at every
  second and put back where it is missing (it is made during the start-up hold, before HX Edit has a menu bar: the
  Floor run's first launch showed no menu), taken out of a bar HX Edit replaced before it is put in the new one.
- `pane_macos.js` (new): `installPaneHostMac()`, `focusNamViewMac(view)`. `tone_macos.js`: `toneCursorBlock`;
  `installToneMac` returns `{cursorBlock}`. `workbench_macos.py` (new): `MacPaneProcess`, `MacPanes`, `MacLayouts`,
  `mac_layouts`. The launcher loads `focus_view.js` and `pane_macos.js`, installs `installFocusView` with
  `createFocusViewNativeMac()` (optional, needs the typed binding). The build ships the pages, `pane_macos.js`,
  `focus_backgrounds/` and `helix_model_icons/icons.json`.
- Guards (written first, seen failing): `tests/test_workbench_macos.py` (the stand-in, the shared `WorkbenchView` on it,
  `MacLayouts`' routes, the build), `tests/test_mac_workbench_launcher.py` (the composition and its install under
  stand-ins, `toneCursorBlock`, the bridge), `tests/pane_layouts_probe.m` with `LayoutPanesRun` in
  `test_pane_host_macos.py` (three page kinds open together at zPosition 1000, `shown`, the keyboard, the colour, the
  menu made once, its check, its choice, the menu put back in a rebuilt bar: this last one first crashed the probe
  with "Item to be inserted into menu already is in another menu", which would have been HX Edit). Older Mac tests
  that pinned the script list and `installToneMac`'s last lines follow them. Suite 1,632 passed, 53 skipped, 1 failed
  (the known `test_workbench_floor_send`, no Tk).

**Floor test, slice 3-5, 2026-12-09** (Helix Floor on the owner's **third-party NAM Lite build from 3.80.0**, not stock
3.80; macOS 27.0.1; HX Edit 3.82 arm64; this slice's build with the temporary `editorAt` field (not used: every check
was made through the Workbench itself, no second Frida client), launched with `launch-traced.sh` (`s35-1.log`,
abandoned; `s35-2.log`); computer use in the background (the WKWebView took background clicks and drags); the owner
agreed; every edit undone; nothing saved).

| Test | Steps | Result |
|---|---|---|
| Start-up (1) | Launch traced (01B; HX Edit selected the NAM block itself) | **Abandoned**: hold released after 817 ms, no `focus-view` / `pane-host` `unavailable`, but no Unbound menu in the bar. Quit (no prompt). Fixed (below), rebuilt |
| Start-up (2) | Relaunch traced | **Pass**: hold released, slot check complete (12); Unbound menu: Workbench, Focus Mode, Classic |
| The Workbench | Unbound → Workbench | **Pass**: a black pane at once from the window's top to the edit panel's bottom, HX Edit's status strip below; ~1 s later the page (`ready`): Setlist 3 001 Manual Preset, Snapshot 1, 120 bpm; Path 1 / DSP 1: Deluxe Comp, Minotaur, Teemah!, Volume, the NAM block (shown as "IR slot 3", NAM A2 Lite, selected), Vintage Digital, Dynamic Plate; Path 2 empty; the NAM block's Input, Bass, Mid, Treble, Presence, Ch Vol 5.0, Polarity Normal, as HX Edit's panel; 19 blocks read in 91 ms; trace `undo-ring` size **33** |
| Knob edit | Drag the Input knob up | **Pass**: Input 5.0 → 6.3; `write` Drive begin / move / end; undo index 0 → 1; the unsaved dot; menu "Undo Set Parameter" |
| Undo (Workbench) | The Workbench's Undo | **Pass**: Input 5.0, no dot; index 1 → 0 (`undo-shown` 79 ms); "Nothing to Undo" / "Redo Set Parameter" |
| Snapshot grid | Snapshot values tab | **Pass**: Snapshot 1–8, the block on in each, every control "5.0 in every snapshot" with "Let snapshots change it" |
| Chain edit | Path 2 (DSP 1) first "+", Kinky Boost | **Pass**: picker "Path 2 · lane A · place 1", "Room on DSP 2"; Kinky Boost on Path 2; `chain-add` dsp 1 place 0; index 0 → 1; menu "Undo Add Item" |
| Undo (Workbench) | The Workbench's Undo | **Pass**: Path 2 empty; index 1 → 0; "Nothing to Undo" / "Redo Add Item" |
| Classic | Unbound → Classic | **Pass**: HX Edit's own screen as before (01B, NAM block selected, path 2 empty, Redo lit); `focus-view` `off` |
| End | Quit HX Edit | Closed, no prompt; no traceback, access violation, crash or `toneError` in the log |

- **Memory read:** the undo ring's size at editor +0x3f8 is 33 (the 3-4 disassembly's value).
- **Experiment:** the shared drivers run unchanged on the Mac stand-in; the view ids `sfvc` / `edvw` / `main` are
  found; the pane's place in points is right (the scope's *hypothesis*, now seen: from the window's top to the edit
  panel's bottom, HX Edit's status strip below); the pane is above HX Edit's layers.
- **Experiment:** a knob drag is one undo step and a chain add one step, with HX Edit's own names; the Workbench's
  Undo undoes each, as HX Edit's Edit menu shows.
- **Experiment (fixed in this slice):** the Unbound menu asked for during the start-up hold never showed (HX Edit had
  no menu bar yet); the menu now puts itself back. The page asks for Art packs' state by itself when it loads, which
  came up as "Not on this Mac yet" (`not-on-mac` `floor`); it is now left quietly.
- **Seen, not judged:** the NAM block is named "IR slot 3" / "Not in the NAM library" (the capture in slot 3 is not one
  of this Mac's library entries); the Workbench numbers 01B "001" (as Windows' Workbench, *hypothesis*); just after
  the add, the new block's Snapshot values said "Reading what HX Edit keeps for this block…" for the moment it was shown.
- Left on the Floor: as before (the 5f-2 capture in slot 10; 11 and 128 empty). 01A and 01B unchanged (every edit
  undone; nothing saved). No preview was made.

**Slice 3-6, scope (2026-12-09, from the code before coding).** The Workbench's preview controls (difference 10's
first three items): TONE3000 over the Workbench's lower panel with its tray (Stop, Load on Floor, Keep on this PC),
the Plays on row, End preview, and End's unbinding as on Windows. **Mac-only** (no file Windows runs changes).
- *Is a shared change needed?* (*code*, no): what the Windows launcher does for the tool is all in the shared drivers:
  `TonePreview.place_over` (the window over the Workbench's lower panel, `bounds_override`), `tone_action` (the
  tray's `end`, `keep:`, `save:`, `target:`, `model:`, `replace:`, `auditionSelected`, `retry`, `source`, checked
  there), `close_window`, `workbench_sink` (the tray's `tone` data, `toolOpen`, `toolFailed`, `toneEnded`,
  `notice` → `WorkbenchView.show_session`), `on_browser_closed` (→ `WorkbenchView.tool_closed`); and in
  `browse()`, the Plays on choice (`target:` → the session's `target` command, the preview moved by `end` first).
  `focus_view.js` already asks `toneView` for `steerPreview`, `pagePick`, `previewing`, `previewEnded`,
  `previewSteps`, `forgetPreviewSteps` when they are there. `workbench.html` sends `tool` / `toolPlace` /
  `toolDock` with its frame in device pixels (`frameRect`: × `devicePixelRatio`); the Mac divides by the pane's own
  scale (below), so the page stays as it is.
- *The pieces* (Windows → Mac):
  - `start-hx-edit-nam.pyw` `workbench_action`'s `tool` (TONE3000 only; Level, the library and Floor look stay "Not on
    this Mac yet"), `tray`, `toolClose`, `toolPlace`, `toolDock`, `toolFront`, `workbench_panel`, and
    `workbench_show`'s `place_over(None)` → `workbench_macos.MacLayouts` (`preview` handed in by the launcher once
    `TonePreview` exists; `workbench_sink` = `show_session`). No pop out on the Mac (`toolFront` / presentation:
    quiet); no Levels session, so no `preview_free`. Without a place (or before TonePreview), `tool` 'tone' goes back
    to Classic and opens TONE3000 over HX Edit's own panel, as Windows does.
  - Windows' `sidebar_action('catalog', 'workbench|…')` (the script opens a session with no HX Edit panel needed) →
    a `toneOpen` message to `tone_macos.js` with the place: a session already open comes to its catalog
    (`toneFocus`), else one starts at the place (`toneLibraryOpen`'s new `place`), docked on HX Edit's PRVW as before
    for what follows (its first poll reports the PRVW, so Classic puts the pane back there).
  - `tone_view.js` `steerPreview` / `pagePick` / `chooseTarget` / `publishTarget`'s steering fields and sentences /
    `autoBindSelected`'s aim → `tone_macos.js`: `createToneSteer(host)` (pure, Node-replayed: Windows' rules
    line for line on the Mac's session state), `toneLibraryTarget` with `choices`, `target`, `ask`, `none`, `held`
    and the unbound sentences, `toneSteerAllows` (a session aimed at another block does not bind the selected one),
    the command `target`. HX Edit's selected block is the model controller's {+0xf0, +0xf8}, as `cursorBlock`.
  - `previewSteps` / `previewEnded` / `forgetPreviewSteps` (`restoreOwnedPreview`'s finish, `audition`'s taint) →
    `tonePreviewBack` (pure): the first preview's undo index, the give-back's index, tainted when the next preview
    does not start where the last one ended or a Save kept a capture; kept per context (`contextVersion`), at most 16.
    `previewing`: a preview or an unconfirmed upload.
  - `afterRestore` for End (not Close): unbound, a new version; the next poll binds the selected block again as a new
    target (Windows' `autoBindSelected`). A kept (retained) End stays as today (*difference kept*: Windows also unbinds
    it; on the Mac a kept preview's Close needs the binding).
  - The pane host: an `action` from a layout pane carries the window's `backingScaleFactor` (`scale`;
    `MacPaneProcess` keeps the latest), so the page's device pixels become HX Edit's points. The TONE3000 pane goes
    above the layout panes while placed over one (`over` in its bounds: zPosition 1001; otherwise 1000), and a layout
    pane that shows comes to the top of the panes at 1000 (Windows' `set_raise(True)`: a TONE3000 pane docked over
    HX Edit's PRVW goes under a Workbench shown later).
- Tests first: `tests/test_mac_tone_steer.py` (Node: the steering rules against Windows' — a single NAM block is the
  target, two ask, a Pedal / Lite block never a target, a block picked in the Workbench, the hold and its give-back,
  moved outside, `chooseTarget`'s refusals in Windows' words and its unbinding; the target message's fields and
  sentences; `toneSteerAllows`; `tonePreviewBack`; the command list with `target`; the wiring: `toneView`'s parts,
  End's unbinding, `toneOpen`); `tests/test_workbench_macos.py` (the routes on a stand-in TonePreview: `tool` 'tone'
  placed in points from the scale, `tray`'s checks as Windows', `toolClose`, `toolPlace` with `hide`, Classic puts the
  tool back, the sink and `tool_closed`, the other tools still not here); the probe (the action's `scale`, the tone
  pane's zPosition, a shown layout pane on top); the launcher (`layouts.preview`, the sink). `test_windows_untouched.py`
  unchanged.
- **Floor check** (the owner's agreement; 01B; nothing saved; every edit undone): Unbound → Workbench; TONE3000 from
  the rail: the pane over the Workbench's lower panel, the tray beside the chain (Plays on: the NAM block, the only
  one); audition a capture: plays from User IR 128; Load on Floor not pressed; Stop: block back on 3, 128 empty;
  audition again, End preview from the tray's Stop… (the same `end`); the session unbound then bound again (trace
  `navigation-target`, a new version); the Workbench's Undo as the Edit menu shows (the preview's steps stepped over
  as one); Close (the frame's Close): the pane goes, the Workbench stays; Classic.

**Slice 3-6, Floor run (2026-12-09, 22:03–22:12; the owner's agreement).** The owner's Floor runs the third-party NAM
Lite build from 3.80.0, not stock 3.80. 01B; nothing saved; every edit undone. Two launches (`s36-1.log`,
`s36-2.log`).

| Test | Steps | Result |
|---|---|---|
| Start-up (s36-1) | Launch traced, Floor on USB | **Pass**: hold released after 778 ms; `complete`, checked 12 |
| Workbench, first try | Unbound → Workbench | *Abandoned start*: the trace says `focus-view` `on`, but the page did not load while HX Edit's window sat on another Space behind a full-screen app (the window cannot be brought into a full-screen Space). The owner moved to a regular desktop; the Workbench then read the preset (19 blocks, the NAM block selected) |
| TONE3000 from the rail (s36-1) | The rail's TONE3000 | **Fail** (build): the pane opened over the lower panel and the session bound (dsp 0, slot 3, typed read agrees), but `TonePreview.browse` raised `FileNotFoundError` on `tone_side.html` (not in the app), and the session restarted in a loop (433 `tool` events, 360 tracebacks) until the pane's Back to the chain. Nothing edited: "Nothing to Undo". Quit |
| Fix | `tone_side.html` added to `build-macos.py`'s `DATA_FILES` (test first: `test_workbench_macos.py`); rebuilt | — |
| Start-up (s36-2) | Launch traced | **Pass**: hold released after 846 ms; `complete`, checked 12 |
| TONE3000 from the rail | The rail's TONE3000 | **Pass**: one `tool` event, place `{x 68, y 110, w 1496, h 836, over}` in a 1920×946 pane (device pixels ÷ the scale); the site in the Workbench's lower panel, the tray beside it: Plays on, the NAM block ("plays here", IR slot 3, Path 1), "Ready to audition on this NAM block."; `navigation-target` bound version 1, dsp 0, slot 3, typed `HD2_AmpNAMLite` agrees; no traceback |
| Audition | Friedman BE-100 Deluxe → Select Tone | **Pass**: `preview-slot` `use` (128 empty); the tray: "Playing on IR slot 3, Path 1. Nothing is saved yet." with Stop, Load on Floor – slot 11, Keep on this PC; Edit menu "Undo Set Parameter" |
| Stop | The tray's Stop | **Pass**: `preview-cleanup` observed 128 → `restore-accepted` (block on 3); `preview-steps` from 0 to 2, not tainted; the session unbound and bound again as **version 3** (End's unbinding: version 2, then the rebind). The tray: "Heard this session: Friedman … amp-cab · heard, not kept" |
| Stop: 128 | (the same Stop) | **Fail**: `slot-kept`, `clear-refused`: `previewUse` answered 'unknown' for the whole wait (about 6 s), so 128 still holds the preview. The tray said so in Windows' words ("HX Edit could not say whether this preset uses it. It stays marked as ours, so the next preview replaces it") |
| Undo | The Workbench's Undo, once | **Pass**: `undo-preview-steps` count 2 (the preview's two steps stepped over as one); ring at 0; Edit menu "Nothing to Undo" / "Redo Set Parameter"; the block on IR slot 3 |
| Close, Classic, quit | Back to the chain; Unbound → Classic; Quit HX Edit | **Pass**: the pane went and the Workbench stayed; Classic; Edit menu still "Nothing to Undo"; HX Edit closed, no traceback, access violation or `toneError` in s36-2 |

- **Code:** `tone_preview.py` reads `tone_side.html` beside itself (`SIDE`) whenever a session starts with a browser
  (for the tray's popped-out side page); the Mac's build never shipped it because no Mac session had a browser in the
  Workbench before. Fixed in the build list.
- **Code / experiment:** the 128 clear-up was never kept in any earlier Mac run (s21-1 to s35-2: every Close cleared
  128); s36-2 is the first preview ended while the Workbench was shown. `previewUse` is `presetSlotUse`
  (`nam_view.js`), which reads the preset with try-locks only (`readCurrentPreset`, timeout 0) and answers 'unknown'
  on `preset-changing` or a lock it cannot take.
- *Hypothesis:* the Workbench's own reads of the preset after the give-back (its `read-values` bursts and the undo
  ring's re-read, `focus_view.js`) hold the edit buffer or engine at each moment the release step tries, or keep
  `presetRevision` moving, so every try in the 6 s fails. Not yet checked: the trace does not say which `reason`
  `readCurrentPreset` gave. Next: trace that reason (TEMP-TRACE), and if it is contention, retry the release once the
  Workbench's reads settle (or let the release ask the Workbench to pause its reads), on another Floor run.
- Not run this time (the 128 failure stopped the run at one preview): the second audition ended from End preview, and
  the steering with two NAM blocks (01B has one).
- Left on the Floor: User IR 128 holds the Friedman preview (marked as ours in Floor memory; the next preview replaces
  it, the Floor slots' Clear can clear it). The 5f-2 capture in slot 10; 11 empty. 01B unchanged on the Floor (nothing
  saved); 01A untouched.

**Slice 3-6, Floor runs 2 and 3: why 128 was kept (2026-12-09, 22:31–22:50; the owner's agreement).** The owner's Floor
runs the third-party NAM Lite build from 3.80.0, not stock 3.80. 01B; nothing saved; every edit undone. Two launches
with TEMP-TRACEs (removed before any commit): `s36-3.log` (the release loop's `slotUsers` reason), `s36-4.log` (plus
`nam_view.js`'s notification count, revision and the names left open).

| Test | Steps | Result |
|---|---|---|
| Start-up (s36-3) | Launch traced | **Pass**: hold released after 825 ms; `complete`, checked 12 |
| Workbench | Unbound → Workbench | *Abandoned start, then pass*: the window again sat on another Space behind a full-screen app and the page waited (about 12 minutes) until the owner showed that desktop |
| Audition | TONE3000 from the rail; Friedman BE-100 → Select Tone | **Pass**: `preview-slot` `clear`, `own: true` (s36-2's leftover replaced unasked), then playing on IR slot 3 |
| Stop | The tray's Stop | **Pass** for the block (restore-accepted 3, unbound, bound as version 3); **fail** for 128 again: `slot-kept` `clear-refused`; all 76 tries in the 6 s said `preset-changing`; the Workbench read nothing in that time |
| Undo, quit | The Workbench's Undo once; Back to the chain; Classic; Quit | **Pass**: `undo-preview-steps` count 2; "Nothing to Undo"; closed, no traceback |
| Start-up (s36-4) | Launch traced | **Pass**: hold released after 819 ms; the Workbench loaded at once (the desktop shown) |
| Audition, Stop | As in s36-3 | The same: block back on 3, rebound as version 3; 128 kept. The probe, on all 73 tries: `notifying` 18, `revision` 18, depth 18, open `Device_SettingChanged`, `EdLib_TaskProgress`, `EditBuffer_ParamChanged` ×2 |
| Undo, quit | As in s36-3 | **Pass**: "Nothing to Undo"; closed, no traceback |

- **Memory read:** `presetRevision` goes up on each notification's enter *and* leave; 18 = 18 open means 18 enters
  and no leave since launch. `nam_view.js`'s `onLeave` never ran, so `presetNotifying` only grows and every preset
  read after the first notifications says `preset-changing` (the audition's own Clear passed because no notification
  had come before it).
- **Code:** three listeners sit on `HXModelSelectViewController::handleEdLibNotification` in the one script, in this
  order: `nam_view.js`'s `editorNotification` (onEnter + onLeave), `tone_macos.js`'s (onEnter only, slice 2-3),
  `focus_view.js`'s `onNotification` through `createFocusViewNativeMac` (onEnter + onLeave, slice 3-5, attached at
  install whether or not a pane is shown). Before 3-5 there were two: every earlier Mac run cleared 128.
- **Experiment** (off the Floor: a small C program and Frida 17.5.2 from the repo's `.venv`, one script, listeners on
  one function): with exactly three listeners, when the third has an `onLeave`, no `onLeave` runs for any of them
  (E E L, L E L, E L L, L L L); L L E, two listeners, and four (L E E L, L L E L, E E E L) all run every leave.
- *Hypothesis:* a Frida 17.5.2 bug in how the listener list grows. Whatever the cause, one listener per function
  avoids it: the fix to make is a single Interceptor listener per hooked function in the Mac scripts, handing each
  call to every hook (`native_mac.js`), with a test that replays the three hooks. Also to check: other functions
  hooked three times.
- Left on the Floor: User IR 128 holds the Friedman preview again (marked as ours). Slot 10, 11, 01A, 01B as before.

**Slice 3-6, Floor run 4: the one-listener fix (2026-12-10, 20:27–20:31; the owner's agreement).** The owner's Floor
runs the third-party NAM Lite build from 3.80.0, not stock 3.80. 01B. The build with `macAttach` (one listener per
hooked function) and the run-3 TEMP-TRACEs. `s36-5.log`. *Abandoned starts:* twice the Floor was not on USB (`ioreg`
found no HELIX device; the owner reconnected it).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced | **Pass**: hold released after 983 ms; `complete`, checked 12 |
| Workbench | Unbound → Workbench | **Pass**: loaded at once (the desktop shown); the Minotaur selected this time |
| Plays on, steered | The rail's TONE3000 | **Pass** for the tray: "Pick a tone to hear it on TF JTM50 3 … Path 1" (the preset's one NAM block, with the Minotaur selected). **Fail** for the steering's select: `preview-target` `select` block4, three tries, each a `preview-select` chain click sent (`clickChainPoint` true), HX Edit's selection never moved |
| Select by hand | Unbound → Classic; HX Edit's chain: the NAM block | **Pass**: `navigation-target` bound, dsp 0, slot 3, `HD2_AmpNAMLite`; "Ready to audition on this NAM block." |
| Connection | — | **Stopped**: HX Edit's status strip showed "Connection Interrupted" (Reconnect), with the Floor still on USB (`ioreg`: 3). Nothing auditioned, nothing written. Quit HX Edit: hung about a minute in `applicationWillTerminate` → `L6HelixDeviceManager::doDeviceDisconnect`, waiting on the device center's lock, held by its USB watch thread in `L6HelixDevice::open` → `L6HelixMsgPort::open` (re-enumerating the Floor). Then closed by itself; no traceback |

- **Code:** the steering's click is `namView.clickChainPoint` → the host's `hx_ui_post_click`, a mouse move, press and
  release posted to the window (`NSApp postEvent`). AppKit sends a posted click to the view under that point, and
  over the chain that is now our Workbench pane (its WKWebView at zPosition 1000), not HX Edit's XGView. So on the Mac
  neither the steering's select nor a block picked in the Workbench's chain strip reaches HX Edit while the Workbench
  is shown (s35-2: two `select`, no `select-shown`). Windows posts to HX Edit's own window handle, under the pane.
- **Trace:** nothing of ours ran between 20:28:01 (the last select try) and 20:29:28 (`preset-names` `rows-0`, then
  the IR list re-read at 20:29:39); HX Edit's own device thread was moving the Floor back to its connected list.
  *Hypothesis:* a USB drop (the Floor had just been reconnected), short enough that the trace's USB poll missed it.
- Not checked: the 128 release under the fix (the run stopped before an audition). Left on the Floor: as after run 3
  (128 holds the Friedman preview, ours).

**Slice 3-6, Floor run 5: the one-listener fix checked (2026-12-10, 20:37–20:43; the owner's agreement).** The
owner's Floor runs the third-party NAM Lite build from 3.80.0, not stock 3.80. 01B; nothing saved; every edit undone.
The build with `macAttach` and run 3's TEMP-TRACEs (removed before the commit).

| Test | Steps | Result |
|---|---|---|
| Start-up (s36-6) | Launch traced | *Abandoned*: "Connecting…", then "No device connected" with the Floor on USB (`ioreg` HELIX). Quit at once, nothing written |
| Start-up (s36-7) | The owner power-cycled the Floor; launch traced | *Abandoned*: "No device connected" again. Quit |
| Stock HX Edit | `com.line6.hxedit`, none of our code | Connected at once (01B shown; the NAM Lite block shows as an empty block in stock HX Edit). Nothing touched; "Nothing to Undo"; quit. (The owner had power-cycled the Floor once more meanwhile) |
| Start-up (s36-8) | Launch traced, straight after | **Pass**: hold released after 735 ms; `complete`, checked 12; 01B's NAM A2 Lite block selected (HX Edit's own selection, so no steering click was needed) |
| TONE3000 from the rail | Unbound → Workbench; the rail's TONE3000 | **Pass**: one `tool` event; `navigation-target` bound version 1, dsp 0, slot 3, `HD2_AmpNAMLite`, typed agrees; "Ready to audition on this NAM block." |
| Audition | Friedman BE-100 → Select Tone | **Pass**: `preview-slot` `clear` `own: true` (run 3's leftover replaced unasked), then playing on IR slot 3 |
| Stop | The tray's Stop | **Pass**: `preview-cleanup` observed 128 → `restore-accepted` 3 → **`completed`** 0.3 s later (128 cleared); `preview-steps` 0 → 2; bound again as version 3. No `temp-release-use` line: `previewUse` never answered 'unknown' |
| Undo | The Workbench's Undo once | **Pass**: `undo-preview-steps` count 2; `undo-can` false; Edit menu "Nothing to Undo" / "Redo Set Parameter" (read twice: the list lags a step) |
| On screen, quit | Back to the chain; Classic; Quit | **Pass**: the IR list's 128 `<EMPTY>`; the block on "3: TF JTM50 3"; closed, no traceback, access violation or `toneError` |

- **Experiment:** with one listener per hooked function, `nam_view.js`'s notification count comes back down: the
  release's preset read answered at once. Fixed.
- *Observation:* stock HX Edit connected where our build had twice failed, but the Floor was power-cycled between
  them, and our build then connected straight after stock HX Edit. Run 4's interruption and these two failed starts
  look like the Floor's USB link; not shown to be ours. To keep an eye on.
- Still open, not part of this fix: the steering's click (and a block picked in the Workbench's chain strip) does not
  reach HX Edit while the Workbench pane covers the chain (run 4). Left on the Floor: as before run 2 (slot 10 the
  5f-2 capture; 11 and 128 empty). 01A and 01B unchanged.

**Slice 3-6, the chain clicks under the panes: scope (2026-12-10, from the code before coding).** All Mac-only:
`window_host_macos.m`, `pane_host_macos.m` (one library), their probe and tests. No shared file changes.
- *Code:* `namView.clickChainPoint` (nam_view.js, shared) → `ui.postClick` → `hx_ui_post_click`: a move, a press and a
  release posted to HX Edit's window. AppKit's window hit-tests each one; our panes (`HXPane.view`, in HX Edit's
  content view at zPosition 1000 / 1001) are on top over the chain while the Workbench is shown, so they take it.
  Windows posts to HX Edit's own window handle, which no pane of ours is part of.
- The fix: the host notes the clicks it posts (window and timestamp: the timestamp comes back to within nanoseconds, while AppKit
  keeps only the low 16 bits of an `eventNumber`, experiment); while `sendEvent:` passes a noted one on, every pane's view answers no hit test (`HXPaneView hitTest:` → nil), so AppKit finds HX Edit's XGView
  under it, as on Windows. HX Edit's own `sendEvent:` still sees the click, and the hooks still see it first (and may
  still swallow it). A click of the user's own is unmarked: the panes take it as before.
- Tests first: the window probe puts a pane view (`HXPaneView`) over the point: a posted click reaches the XGView, not
  the pane; an unmarked click at the same point reaches the pane; the hooks' view of the posted click is unchanged.
- Floor check (01B, nothing saved): with the Minotaur selected, Workbench → TONE3000: the steering selects the NAM
  block in HX Edit (`preview-target` `select`, the cursor moves, `navigation-target` bound); a block picked in the
  Workbench's chain strip (another session-less moment) is selected in HX Edit (`select-shown`). Then Classic, quit.

**Slice 3-6, Floor run 6: the chain clicks under the panes (2026-12-10, 20:58–21:02; the owner's agreement).** The
owner's Floor runs the third-party NAM Lite build from 3.80.0, not stock 3.80. 01B; nothing edited or saved; no
audition. `s36-9.log`.

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced | **Pass**: hold released after 723 ms; `complete`, checked 12 |
| Capture | — | *Abandoned start*: macOS gave no picture of the window (four tries) until the owner had it on screen |
| Minotaur | HX Edit's chain (Classic): the Minotaur | Selected (HX Edit's own click; nothing of ours) |
| Workbench pick | Unbound → Workbench; the chain strip: Deluxe Comp | **Pass**: `focus-view` `select` block0 → `select-shown` after 197 ms (the posted click reached HX Edit under the Workbench pane; s35-2 had none) |
| Steering | The rail's TONE3000 (Deluxe Comp selected, one NAM block in the preset) | **Pass**: `preview-target` `select` block4, `tries` 1; `navigation-target` bound 357 ms later, dsp 0, slot 3, `HD2_AmpNAMLite`, typed agrees; the tray "Ready to audition on this NAM block." (run 4: three tries, never selected) |
| Give-back | Back to the chain | **Pass**: `hold-back` block0 → `preview-select` block0: HX Edit had Deluxe Comp selected again (Classic shows it) |
| Quit | Classic; Quit | **Pass**: "Nothing to Undo"; closed, no traceback, access violation or `toneError` |

- **Experiment** (the probe and a scratch program): AppKit keeps only the low 16 bits of a posted event's
  `eventNumber`; the timestamp comes back, but not always bit for bit (some posts matched exactly and some not, in the
  same run). The host knows its clicks by window and timestamp within a microsecond.
- **Code:** the probe's window is never shown, so AppKit delivers no press into it; the probe checks the window's hit
  test as HX Edit's own `sendEvent:` passes the press on: HX Edit's XGView for a posted click under an `HXPaneView`,
  the pane for an unposted one.
- Left on the Floor: unchanged (slot 10 the 5f-2 capture; 11 and 128 empty). 01A and 01B unchanged.

**Slice 3-6, Floor run 7: the two checks left (plan, 2026-12-10, the owner's agreement).** No code change; the build
at 06048bf. 01B; nothing saved; every edit undone, checked on screen and in the Edit menu.
- *End preview from the panel:* Workbench → TONE3000, audition a capture on the NAM block; Back to the chain with it
  playing: the bar over the chain (Back to TONE3000, Load on Floor, Stop; `workbench.html` `previewBanner`); its Stop
  (`tray` `end`, as the tray's): the block back on IR slot 3, 128 cleared (`completed`), bound again as a new version.
  The Workbench's Undo once: the preview's steps as one; "Nothing to Undo".
- *Two NAM blocks:* in Classic, a second NAM Lite block added on Path 2 (DSP 1; DSP 0 is full), the test's only
  preset edit. Workbench → TONE3000 with a non-NAM block selected: the tray asks which block ("Which block should play
  it?"), no `navigation-target` bound until one is picked; pick the Path 2 block: bound there (dsp 1); audition: plays
  on it; Plays on → the Path 1 block while playing: the preview moves (`end`, then the same tone, no download), the
  Path 2 block back on its own IR; Stop. Then the Workbench's Undo for the preview steps, and the added block removed
  by HX Edit's Undo; the Edit menu "Nothing to Undo", 01B's chain as before on screen. Classic, quit.

**Slice 3-6, Floor run 7: results (2026-12-10, 21:10–21:17; the owner's agreement).** The owner's Floor runs the
third-party NAM Lite build from 3.80.0, not stock 3.80. 01B; nothing saved; every edit undone. One launch,
`s36-10.log`, the build at 06048bf (no TEMP-TRACE).

| Test | Steps | Result |
|---|---|---|
| Start-up | Launch traced, Floor on USB (`ioreg` 3) | **Pass**: hold released after 833 ms; `complete`, checked 12 |
| Steering, one NAM block | Unbound → Workbench (Deluxe Comp selected); the rail's TONE3000 | **Pass**: `preview-target` `select` block4, `tries` 1; `navigation-target` bound version 1, dsp 0, slot 3, typed agrees |
| Audition | Friedman BE-100 → Select Tone | **Pass**: `preview-slot` `use` (128 empty); playing on IR slot 3, Path 1 |
| End preview from the panel | Back to the chain with it playing | *Not reachable on the Mac* (code, below): the pane closed and the preview ended as Close ends it: `preview-cleanup` `close` observed 128 → `restore-accepted` 3 → `completed` 0.4 s later (128 cleared); `preview-steps` 0 → 2; `hold-back` block0, Deluxe Comp selected again. No banner (nothing left playing) |
| Undo | The Workbench's Undo once | **Pass**: ring 2 → 0 in one press; Edit menu "Nothing to Undo" / "Redo Set Parameter" |
| Second NAM block | Classic: an empty spot on Path 2, Amp → NAM → NAM A2 Lite | *Abandoned starts, then pass*: in the background the sub-list (Guitar / Bass / NAM, a pop-up menu) did not open; Copy Block refused by the driving tool (the clipboard); the Workbench's own picker has no NAM Lite model and its "NAM captures" list is empty on the Mac ("No capture on the Floor yet": the library is phase 4). Each left "Nothing to Undo". With the owner's agreement, full-screen control for this step: the block added on Path 2 (IR slot 1); Edit menu "Undo Add Item" |
| Two blocks: the ask | Deluxe Comp selected; Workbench → TONE3000 | **Pass**: the tray "Which block should play it? Click one." with both blocks (IR slot 3 Path 1, IR slot 1 Path 2); nothing bound until a pick |
| Pick Path 2 | Plays on: the Path 2 block | **Pass**: `preview-target` `chosen` dsp 1 block0, `select` `tries` 1; `navigation-target` bound dsp 1, slot 1, typed agrees |
| Audition on Path 2 | Friedman → Select Tone | **Pass**: `preview-slot` `use`; `typed-target` captured dsp 1, original slot 1; "Playing on IR slot 1, Path 2" |
| Move while playing | Plays on: the Path 1 block | **Pass**: `end` on Path 2 (restore-accepted 1, 128 cleared, `completed`); chosen dsp 0 block4, selected at once; bound version 3, slot 3; the same tone on 128 again 0.9 s later with no download; "Playing on IR slot 3, Path 1" |
| Stop | The tray's Stop | **Pass**: restore-accepted 3 → `completed` (128 cleared); `preview-steps` 3 → 5, not tainted, 2 kept; bound again as version 5 (End's unbinding) |
| Undo all | Back to the chain; the Workbench's Undo once | **Pass**: `undo-preview-steps` count 4 (both previews), `more`: the change before them (the added block) undone in the same press, ring 5 → 0; Path 2 empty on screen; Edit menu "Nothing to Undo" / "Redo Add Item" |
| On screen, quit | Classic; the Path 1 NAM block; Quit | **Pass**: Path 2 empty; the block on "3: TF JTM50 3 …"; IR list 128 `<EMPTY>`; "Nothing to Undo"; closed, no traceback, access violation or `toneError`; the Floor stayed on USB throughout |

- **Code:** the bar with its own Stop (`previewBanner`) shows only while a preview plays and TONE3000 is not over the
  chain but still open: popped out, or its view closed with the window open (`previewNow` needs `toolShown` 'tone').
  On Windows and on the Mac, Back to the chain, Close and Esc send `toolClose`, which closes the window
  (`close_window('workbench')`), so the preview ends there. The Mac has no pop out (`on_presentation` None), so the
  banner never shows on the Mac. End preview on the Mac is the tray's Stop (runs 1, 5 and here), and Back to the
  chain ends a preview by Close. Same as Windows when not popped out; no change.
- **Code:** one Undo after the previews took back the added block too. `focus_view.js` (the Undo's preview steps)
  steps over a preview's own steps together with the change before them, when nothing else changed during it
  (Windows' rule, live 2026-11-25). As designed; the Edit menu agreed.
- *Observation:* HX Edit's own preset dot (edited) came and went in the Workbench's title during the run, with the
  Edit menu at "Nothing to Undo" at the end. Not looked at further; nothing was saved.
- Slice 3-6's Floor list is now complete. Left on the Floor: slot 10 the 5f-2 capture; 11 and 128 empty. 01A and
  01B unchanged (nothing saved). **Slice 3-6 closed** (the owner, 2026-12-10).

**Slice 3-7, scope (2026-12-10, from the code before coding).** The DSP meter, setlists and the window on reconnect
(differences 6–8). **Mac-only**: no file Windows runs changes (each part below says why). Three parts, each built,
Floor-checked and committed on its own, in this order: 3-7a, 3-7b, 3-7c.
- **3-7a, the DSP meter.**
  - *What Windows does* (*code*): `dsp_meter.js` hooks the device's property reader (`0x4972b0`) only to learn the
    device object, then every 2 s calls `0x495f90` (device, dsp) → the Floor's own load (editor request 6/0x17) ÷ 100,
    and only while the device is live (`+0x38` = `+0x500`, not `0x210100`, `+0x4f8` set): otherwise HX Edit answers
    its own offline estimate, which the meter never shows. Each DSP becomes `dspMeterView` {load, used = load − 15,
    budget 75, level}; the script keeps them in the global `dspLoadsNow` and sends `dspLoad` when they change. Users of
    it: `focus_view.js` (`focusRoom`: room before an add, a model change, a capture, a move: four call sites, through
    `typeof dspLoadsNow`), `tone_view.js` (the room check before an audition), `focus_view.py` (`dspLoad` → the panes'
    own meters, "Room on DSP n"), `workbench.py` (`dsp-seen`, the costs learned from the meter: `dsp_costs.py`), and
    `dsp_meter.py` (the Classic meter beside the TONE3000 button, a NamLibrary.exe child window).
  - *On the Mac today* (*code / trace*): nothing sends `dspLoad`, so `dspLoadsNow` is undefined, `focusRoom` always
    answers "fits or cannot be known" (HX Edit's own −8611 refusal still stops an add), the Workbench shows "Room on
    DSP 2 —", and `dsp-seen` has `null` loads (s36-10: `[[null, 13], [null, 7]]`).
  - *The Mac's entries* (*disassembly* still to do, before coding): `HelixEditBufferContext::getDspLoad(int)`
    (0x1002d3e54) and `HelixEditorService::getDspLoad(int, float*)` (0x100473a84). *Hypothesis:* the second is the
    twin of `0x495f90` (asks the device, an out float, an error code when it cannot); the first reads the edit
    buffer's estimate. To settle from the disassembly: which one asks the device, what it answers offline or with
    another device, which thread it may run on, and where the Mac finds the service object (the editor's +0x228
    context is known from 3-1; the service is to be found). Windows' rule holds: the meter shows the Floor's own
    figures or nothing.
  - *The piece:* `src/dsp_meter_macos.js` (new): `installDspMeterMac(options)` with the Windows script's pure parts
    reused as they are (`dspMeterView`, `DSP_BASE`, `DSP_BUDGET`: the file is loaded after `dsp_meter.js`'s pure part,
    or the three are copied with a test pinning them equal), the global `dspLoadsNow`, `dspLoad` on a change, 2 s
    polling on Frida's thread as on Windows (the disassembly below), `dspMeter` `read-failed` after 3 failures, `dispose`. No
    hook on a function the view already hooks (`macAttach` if a hook is needed at all). The launcher loads it
    (optional: a throw traces `dspMeter` `unavailable`); `dspLoad` already reaches `FocusView` / `WorkbenchView`
    through `MacLayouts.receive` (*code*, to confirm by test). The Classic meter beside the TONE3000 button
    (`dsp_meter.py`'s helper window) is **not** in 3-7a: on the Mac it would be a pane of its own, the Mac's Classic
    has no banner row (difference 9); asked of the owner before any work on it.
  - *Tests first:* the Mac script under Node stand-ins (a device answer → `dspLoad` with Windows' views; offline /
    another device → `[null, null]`; a throw ×3 → `read-failed`; no send when unchanged); `dspLoadsNow` seen by
    `focusRoom` in the composed script; the launcher composes it; `dspLoad` → the Workbench's `dsp` queue.
  - *Floor check* (01B, nothing edited): the Workbench's "Room on DSP" figures beside the Floor's own meter (DSP 0
    full, about 75 / 75; DSP 1 the 15 base); `dsp-seen` with loads; the Floor switched off: the figures go (`null`),
    back on: they return.
  - *Disassembly* (2026-12-10, HX Edit 3.82 arm64 `92d22d28…`; settles the hypothesis above):
    - `HelixEditorService::getDspLoad(int dsp, float *out)` is the twin of `0x495f90`. It returns −3 when the
      service is native (+0x24 `isNative`: service +0x30 = 0x210100) and −0x200f when it is offline (+0x3c
      `isServiceOnline(true)`, which keeps the service's mutex +0x10 held only when it answers online; the call unlocks
      it after the request). Otherwise it sends the device request 6/0x17 (+0x64 `mov w1, #0x6`, +0x68 `mov w2,
      #0x17`, +0x6c `HelixCmdDispatcher::DispatchCommand`, synchronous), reads the answer's array at `dsp` as an
      unsigned number and writes `number / 100` (+0x160 `ucvtf`, +0x164 100.0f, +0x16c `fdiv`), or −1 when the number
      is 0 (+0x174), into `*out` (+0x2bc). Other errors map to negative codes, `*out` 0.
    - `HelixEditBufferContext::getDspLoad(int dsp)` (what the "dspLoad0" / "dspLoad1" parameters read, from
      `getParam`) asks the service only when the edit buffer's preset is for the connected device: the preset's
      target device (context +0x60 → `L6EdLibPresetV5::getTargetDeviceId`, preset +0xc) equals the context's device
      (+0x790), and that device is not 0x210100 (+0x34 / +0x38). That is Windows' live rule (`+0x38` = `+0x500`, not
      0x210100). The service is context +0x780 (+0x70). If the device answers 0 or less, it falls back to
      `L6HelixPreset::CalculateDSPLoad` (HX Edit's own estimate), which it also answers offline. If the service is
      offline or the request fails, it answers 0.
    - So the context's answer mixes the Floor's figure with HX Edit's estimate. The meter calls the service itself,
      only when the live rule holds, and shows only an answer ≥ 0 with a positive figure. The editor's context is
      editor +0x228 (native_mac.js `presetHeader`, 7a). The editor comes from the model controller (+0x60), as
      `cursorBlock`'s does: a new `toneView.editor()` in `tone_macos.js`.
    - The thread: Windows polls from Frida's JS thread (`setInterval`), not HX Edit's UI thread. The request is
      synchronous, so on the main thread it would hold up HX Edit's UI for each round trip. The Mac does what Windows
      does: Frida's thread, with the service's own mutex taken by the call itself. (The context's own path also holds
      the context's mutex +0x40 around it; Windows' meter does not take the device's lock either.)
  - **Floor run 1 (2026-12-10, 21:34–21:40; the owner's agreement).** The owner's Floor runs the third-party NAM Lite
    build from 3.80.0, not stock 3.80. 01B; nothing edited or saved. `s37a-1.log`, the build with
    `dsp_meter_macos.js` (no TEMP-TRACE).

    | Test | Steps | Result |
    |---|---|---|
    | Start-up | Launch traced, Floor on USB (`ioreg` 3) | **Pass**: hold released after 1010 ms; `complete`, checked 12; no `dspMeter` `unavailable` |
    | Figures | Unbound → Workbench | **Pass** (against the trace): `dsp-seen` DSP 1 `69.1` from 21:34:39 (run 7 had `null`), DSP 2 `null`; the Workbench: Path 1 "DSP 1 · 92%" with a red bar, the block panel "DSP 1 in all 92% in use". The Floor's own meter reading was asked for and not given, so the figure is checked against the trace, not against the Floor's screen |
    | Off and on, first asks | The owner asked to switch the Floor off and on | *Abandoned twice*: the USB watcher (running throughout) recorded no disconnect, the Floor's USB session stayed the same, the figure did not change. The Floor did not go off |
    | Off | The Floor switched off (21:38:48) | **Pass**: `connection-change` present false; `dsp-seen` DSP 1 `null` at 21:38:49 (the next poll) |
    | On | Switched on (21:39:03) | **Pass**: present again; DSP 1 `69.1` at 21:39:11 once HX Edit had read the preset again |
    | A second drop | — | 21:39:21 the Floor left USB for 2 s (21:39:23 back), unasked; DSP 1 `null` at once. HX Edit then stayed at "No device connected" (editor gone, `preset-names` `no-library`, the figures `null`) with the Floor on USB (`ioreg` 3). Stopped by the rules: nothing written, quit at 21:39:59, closed by itself, no traceback, access violation or `toneError` |

    - **Experiment:** the meter follows the connection both ways. Off: no figure within one poll. On: the Floor's
      figure again once the edit buffer is the device's preset (8 s after USB came back, at the poll after HX Edit's
      own preset read). With the Floor gone the meter shows nothing, never HX Edit's estimate.
    - **Code / experiment:** an empty DSP (01B's Path 2) has no figure: HX Edit's service turns a 0 answer into −1
      (+0x174), so `dspMeterView` gives `null`; the trace never had a figure for DSP 2. The plan's "DSP 1 the 15 base"
      was wrong. *Hypothesis:* Windows shows nothing there too (its comment says 0x495f90 answers −1 "when it cannot";
      its 0 case is not read).
    - *Hypothesis:* the 2 s drop after the power-on is the Floor's USB link, as in runs 4 and 5 of slice 3-6 (an
      unasked drop, then "No device connected" with the Floor on USB). The meter reads nothing while no live service is
      there; nothing in the trace points at it. To keep watching.
    - The Floor's own meter (the owner, after the run): it shows no number, only a bar, "mostly full but not 100%";
      the owner judged the Workbench's 92% fair. **Slice 3-7a's Floor check passed** (*observation*: the Floor's
      bar against the Workbench's figure, by eye).
- **3-7b, setlists.**
  - *What Windows does* (*code*): `setlists.js` finds the Presets list's controller (`0x240210`, its handler
    `0x244a60`, or the library container +0x58 on a tab switch), reads the setlist chooser's names (+0x40 → +0x150 →
    +0x7c items, each a NUL-ended name), the setlist the list shows (+0x54), asks the names when the chooser is empty
    (the model's operation 9, at most 3 times), `look` (+0x54 = index, operation 2 "get preset names", the chooser
    shown it), `load` (operation 29, the list's double-click) and `renamePreset` (operation 3, only right after the
    page's Save). `focus_view.js` takes it as `parts.setlists` and checks for each method; `focus_view.py`
    `checked_look` / `checked_preset` route the page's `setlist` and a preset of another setlist (`presetIn`).
  - *On the Mac today:* `setlists: null`; `setlist` and `look` are in `NOT_ON_MAC` ("Not on this Mac yet"). The
    loaded preset's setlist and number are already read (`native_mac.js`, slice 7a: the context's +0x7c8 / +0x7cc).
  - *The Mac's entries* (*disassembly* still to do): `HXPresetViewController` (its constructor 0x1006d7618 /
    0x1006d658c, `OnWidgetNotify` 0x1006d7794, `onUIEvent` 0x1006da350, `HandleEdLibNotification`), the chooser
    widget and its items, the field for the shown setlist, and the Librarian calls behind "get setlist names"
    (`L6HelixLibrarianWorker::requestSetlistNames(unsigned, unsigned)` 0x100653f14, by name), "get preset names",
    "load preset" and "rename preset" (by the operations' numbers 2, 29, 3 as on Windows, found from the controller's
    own calls). *Alternative to weigh in the disassembly:* `HelixLibrarianService::getSetlistName` /
    `getSetlistCount` / `getPresetName` read the cache by name, so the names may be read without the chooser's
    memory.
  - *The piece:* `src/setlists_macos.js` (new): `installSetlistsMac()` with `setlists.js`'s API (`names`, `shown`,
    `look`, `load`, `explain`, `askNames`, `canRename`, `ready`; `renamePreset` left out while Save is not on the Mac,
    so `canRename` is false), its pure parts (`setlistRead`, `setlistText`) reused. The launcher passes it as
    `setlists`; `setlist` leaves `NOT_ON_MAC` and is checked by `checked_look` as on Windows; `look` (Floor look) stays.
  - *Tests first:* the pure reads against Windows' (`setlistRead` on the Mac's item layout); the controller found by
    its own constructor only; each call on the main thread; the routes (`setlist` checked and posted, an unlisted one
    not); the composed script with `setlists`.
  - *Floor check* (nothing saved; the owner chooses the setlists): the Workbench's setlist names as HX Edit's chooser
    has them; another setlist looked at (nothing loaded, HX Edit's list shows it); a preset of it loaded and then 01B
    loaded back (both unchanged, "Nothing to Undo").
  - *Disassembly* (2026-12-10, HX Edit 3.82 arm64 `92d22d28…`; settles "the Mac's entries" above; the words are in
    `MAC_SETLIST_EVIDENCE`, checked by `tests/test_mac_setlists.py`):
    - **The controller.** `HXPresetViewController` is 0x538 bytes, made only by `HXLibrarianViewController`'s
      constructor, which keeps it at +0xa0 (beside the IR list's controller at +0xa8, nam_view's, and the favorites'
      at +0xb0): the twin of Windows' container +0x58. C1 (`…C1…`) is one `b` to C2, so every construction passes
      C2's entry. Its vtable is `__ZTV22HXPresetViewController+0x10` (C2 +0x34..+0x58). Fields, from C2 and
      `OnWidgetNotify`: +0x70 the Presets list (`plst`), **+0x78 the setlist chooser** (`setl`, cast to `HXPopupMenu`,
      an `XGTextMenuWidget`), **+0xa0 the setlist the list shows** (Windows +0x54), **+0x518 the Librarian worker**
      (`L6HelixEditApp::getLibrarianWorker()`; Windows' model +0x29c), **+0x530 the device kind** (Windows +0x2b0;
      0x210001 until a device is seen).
    - **The operations are the worker's, by name** (Windows' operation numbers are not needed): the chooser's `cva!`
      (`OnWidgetNotify` +0x1bc..+0x1e0, +0x46c..+0x49c): +0xa0 = the chooser's value, then
      `L6HelixLibrarianWorker::requestPresetInfoSets(setlist, 0, last)` with last 0x7d for kind 0x210006, else 0x7f
      (Windows' operation 2, the same rule as `SETLIST_DEVICE_LAST`); then the list's vtable +0x168 with a zero point
      and 0 (a scroll to the top, *hypothesis*, not done by Windows' `look` nor by ours). The list's `dbl!` (+0x44..+0x90):
      `loadEditBufferFromDevice(+0xa0, row +0x100)` (operation 29; row +0x100 is the row's preset index, as
      `MAC_VIEW_LAYOUT_EVIDENCE.row`). `cbl!`: `renamePreset(+0xa0, row +0x100, L6String)` (operation 3: not used,
      no Save on the Mac). The chooser's `c0u!`: `renameSetlist` (not used).
    - **The names** (`onUIEvent` +0x1018..+0x13c0): on the "get setlist names" answer covering the device's last
      setlist, HX Edit `Clear`s the chooser and inserts each name with `InsertItem(-1, name, id = index)`; until then
      the chooser is empty (Windows' `chooser-empty`, so `askNames` carries over). An item
      (`XGPopupMenuWidget::InsertItem` +0x4c..+0x98) is 0x158 zeroed bytes with the name `strncpy`'d into its first
      0xff and byte 0xff zeroed: `setlistText` on its first 256 bytes reads it as on Windows. The items: chooser +0x180
      (the embedded `XGPopupMenuWidget`, `XGTextMenuWidget::GetItemByIndex`) → +0xa0 an array with the item pointers
      at +0x8 (8 bytes each) and the count at +0x10 (`GetNumItems`, `GetItemByIndex`).
    - **HX Edit's own ask and show** (`syncContentsToDevice` +0x50..+0x9c, on connecting): +0xa0 = 0,
      `XGWidget::SetVal(chooser, 0, 1, 0)`, then `requestSetlistNames(0, last)` with last 0 for kinds 0x210005,
      0x210006 and 0x21000b, else 7 (Windows' `SETLIST_DEVICE_COUNT`). `SetVal`'s third argument picks the notification
      (+0x4..+0x14: `cva!` when set, another code when not): with 0, as here, the chooser shows the setlist and the
      controller is not told (its `OnWidgetNotify` handles no other code for `setl`). Ours does the same after a look.
      `SetVal`'s value is the item's id, which HX Edit makes the setlist's index.
    - **Not the service's cache.** `HelixLibrarianService::getSetlistName` / `getSetlistCount` / `getPresetName` read
      the Librarian service's cache, but take the service's mutex (`isServiceOnline(true)` .. unlock), refill a stale
      cache with `updateSetlistCache()` (a device read) and answer through an `L6String` out-parameter; and the
      service object would have to be found. The chooser is what HX Edit's own list shows, filled by the same answer,
      read as memory only, and is what Windows reads: kept.
    - **The thread and the hook.** Every call (`look`, `load`, `askNames`) is what HX Edit's own UI does, on its main
      thread: `focus_view.js` runs its commands and reads there (`namView.queueSidebarAction`). The controller is taken
      at C2's entry (`macAttach`; no other script hooks it) and used only while its vtable is the controller's, as
      Windows; no container hook (Windows' third source, `0x2156a0`, is nam_view's hook and would need `nam_view.js`
      to hand over the library controller: a shared change, not needed while the start-up hold has our hooks in
      before HX Edit builds its window).
  - *Code* (2026-12-10): `src/setlists_macos.js` as scoped (`installSetlistsMac`, `canRename` false, no
    `renamePreset`); the launcher loads `setlists.js` then it, installs it optionally before the Workbench and passes
    `setlists`; `setlist` → `checked_look` (`workbench_macos.CHECKS`), out of `NOT_ON_MAC`. `tests/test_mac_setlists.py`
    (the replays, the evidence words in the installed HX Edit, the launcher, the route); suite 1722 passed (the Tk-only
    `test_a_send_says_how_long_from_what_it_writes` deselected).
  - **Floor run 1 (2026-12-10, 21:55–21:57; the owner's agreement). Abandoned.** The owner's Floor runs the
    third-party NAM Lite build from 3.80.0, not stock 3.80. The owner replugged USB first (`ioreg` 3). `s37b-1.log`, the
    build with `setlists_macos.js` (no TEMP-TRACE).

    | Test | Steps | Result |
    |---|---|---|
    | Start-up | Launch traced, Floor on USB | **Pass**: hold released after 1071 ms; `setlists` `controller` `via` `constructor` at 21:55:28.657 (0.7 s after the release: the hook is in before HX Edit builds its Presets list) |
    | Names, look, load | — | *Not reached.* 21:56:57 the Floor left USB, back 21:56:58, left again 21:56:59, back 21:57:00 (the watcher and `connection-change` generations 1–4), unasked; only screenshots had been taken. HX Edit then showed "Connection interrupted" with Reconnect, its Presets list empty. Stopped by the rules: nothing written, the Workbench never opened, quit by the menu (closed 21:57:24), no traceback, access violation or `toneError` |

    - *Observation:* a third run in a row (3-6 runs 4 and 5, 3-7a run 1, now this) where the Floor's USB drops by
      itself soon after it comes up and HX Edit is left without its device. Nothing of 3-7b had run when it dropped
      (no `focus-view` `setlists` reading, no call). *Hypothesis:* the Floor's USB link or cable, not the scripts; to
      keep watching.
  - **Floor run 2 (2026-12-10, 21:57–22:01; the owner's agreement).** The owner's Floor runs the third-party NAM Lite
    build from 3.80.0, not stock 3.80. The owner replugged again; `s37b-2.log`, the same build. Nothing edited or saved;
    the presets loaded were the owner's go-ahead to the plan (another setlist's first preset, then 01B back).

    | Test | Steps | Result |
    |---|---|---|
    | Start-up | Launch traced | HX Edit started with the Floor **not** on USB (the launch was sent before `ioreg`'s 0 was read: our slip). Hold released after 1073 ms; `setlists` `controller` `via` `constructor` at 21:58:01.836. The Floor came on USB at 21:58:38, left for 1 s at 21:58:39, back 21:58:40, then stayed; HX Edit read 01B ("Helix Floor", setlist "Worship - Guitar") |
    | Names | Unbound → Workbench (it read once HX Edit's window became active, 21:59:42) | **Pass**: `setlists` `names: ok-8 (constructor); shown: shown-2`, no `ask-names` needed (HX Edit had filled its chooser on the connect, after start-up without the Floor). The Workbench's picker: FACTORY 1, FACTORY 2, Worship - Guitar (marked as the loaded one), USER 2, USER 3, USER 4, USER 5, TEMPLATES. Read from HX Edit's chooser memory itself; HX Edit's chooser shows "Worship - Guitar" |
    | Look | The picker's USER 2 | **Pass**: `look` setlist 3 `asked` true, `shown-3`, `look-ok` in 814 ms; the Workbench listed USER 2's presets (000 AC30 FREE WT HB, 001 AC30 FREE WT IR, …, from HX Edit's own list's rows); the loaded preset stayed 001 Manual Preset; Edit menu "Nothing to Undo" |
    | Load | USER 2's 000 | **Pass**: `preset-in` 3:0, undo at `0@3:0`; the Workbench's title "USER 2 · 000 AC30 FREE WT HB" with its chain; "Nothing to Undo" |
    | Back | The picker's Worship - Guitar, then its 001 | **Pass**: `look` 2, `look-ok` 666 ms (the page said "Reading Worship - Guitar from the Floor…" meanwhile); `preset-in` 2:1, undo at `0@2:1`; the Workbench "Worship - Guitar · 001 Manual Preset"; "Nothing to Undo". Classic: HX Edit's chooser "Worship - Guitar", its list on 01B Manual Preset |
    | End | Quit by the menu | Closed; no traceback, access violation or `toneError`; no USB drop after 21:58:40 |

    - **Experiment:** the Mac's look and load are HX Edit's own: a look asks the Floor and HX Edit's list follows
      (0.7–0.8 s, as Windows' 0.6–0.9 s), with nothing loaded and no undo step; a load from the shown setlist is the
      list's double-click; the chooser shows the setlist we looked at (Classic, after going back).
    - **Experiment:** started without the Floor, the names are there once it connects: HX Edit's own
      `syncContentsToDevice` asks for them (Windows' 2026-11-24 case did not arise; `askNames` stays for it).
    - *Observation:* the Workbench read nothing until HX Edit's window became active (`applicationDidBecomeActive`,
      21:59:42, 33 s after "focus-view on"); in 3-7a's run it became active with the menu choice. Not looked at further.
    - **Slice 3-7b's Floor check passed.** The Floor left as it was: 01B loaded, nothing saved.
- **3-7c, the window on reconnect and the start-up cover.**
  - *What Windows does* (*code*): `window_keep.js` stops one `ShowWindow(SW_SHOWNORMAL)` call (0x1a6039) on a
    reconnect so a maximized window stays maximized, and at start-up covers HX Edit's screen with a dark window until
    the saved pane layout's page is up (`startCover`, 10 s at most).
  - *On the Mac today:* not known whether a replug moves, un-zooms or takes the window out of full screen
    (*hypothesis* from 2-4: nothing to stop). The Workbench is not remembered across launches (3-5): it needs the cover.
  - *First an experiment* (Floor, the owner replugs; nothing edited): the window's frame, zoom and full-screen state
    before and after a replug, from `window_host_macos.m`'s queries in the trace. Only if it changes: a Cocoa keeper in
    `window_host_macos.m` (what Windows stops, done the Mac way), scoped then.
  - *Experiment plan* (2026-12-10, before any code): no new trace needed: the computer-use window list gives the
    frame (x, y, w, h) and whether it is off-Space (a full-screen Space), a screenshot the state of HX Edit's screen
    and the panes. Launch traced on 01B; the frame as the owner keeps it; Unbound → Workbench; the owner replugs USB
    (the watcher logs it); the frame, the window's Space and the Workbench again after HX Edit has read the Floor;
    then Classic and quit. Nothing edited. Only if something moves: a keeper, scoped then.
  - **Floor experiment 1 (2026-12-10, 22:02–22:04; the owner's agreement).** The owner's Floor runs the third-party
    NAM Lite build from 3.80.0, not stock 3.80. `s37c-1.log`, the 3-7b build; 01B, nothing edited.

    | When | Window (computer-use list) | Seen |
    |---|---|---|
    | Start-up, "Connecting…" | 1034×684 at (694, 120), main display | HX Edit's empty screen, title "(No device connected)" |
    | Connected (22:02:06), before the replug | 1920×996 at (1792, 37), the Dell, on the Space, not minimized | HX Edit moved and sized its own window on connecting (its start-up, not ours); the Workbench on 01B from 22:02:21 |
    | The owner's replug (left 22:03:26, back 22:03:35), 20 s after | 1920×996 at (1792, 37), the same Space | The Workbench back on 01B by itself: `preset-names` `rows-0` while away, `ok` at 22:03:42; no `focusView` event |

    - **Experiment:** in a window (not full screen), a replug leaves HX Edit's frame and Space as they were and the
      Workbench up: nothing like Windows' un-maximize to stop.
    - *Observation:* `applicationDidBecomeActive` twice at 22:03:46, 11 s after the Floor came back: HX Edit may
      bring itself forward on a reconnect (Windows' helper also activates), or the owner clicked it; to ask.
    - **Experiment 2, full screen** (the same launch; the owner's agreement): HX Edit put in full screen with its own
      button (22:04:43: 1920×1080 at (1728, 0), on the current Space, the Workbench up). The owner replugged (left
      22:05:31, back 22:05:40). 20 s after: still full screen, 1920×1080 at (1728, 0); the Workbench on 01B again
      (`preset-names` `rows-0`, then `ok` at 22:05:48). `applicationDidBecomeActive` at 22:05:49.477, 0.75 s after HX
      Edit had read the Floor, as 11 s after the first replug: **HX Edit brings itself forward when a device
      reconnects** (*observation* twice; Windows' 0x60ccc0 activates too). The list then gave the window off the
      current Space and not main, and the computer-use key for Exit Full Screen did not reach it; the owner took it out
      of full screen. Whether the owner had moved to another Space during the replug was asked, not answered.
      Quit by the menu, closed 22:06:35, no traceback, access violation or `toneError`.
    - **Experiment (conclusion):** a reconnect on the Mac neither moves, resizes nor takes the window out of full
      screen: nothing like Windows' un-maximize to stop, **no keeper**. Left: HX Edit coming forward on a reconnect
      (asked of the owner whether it matters before any work on it).
  - *The cover, scope* (2026-12-10, after the experiments, before code; *code* read: `start-hx-edit-nam.pyw`'s
    `workbench_mode` and `workbench_start`, `window_keep.js`, `workbench.setting_on`, `pane_host_macos.m`):
    - *Remembered:* as Windows' `workbench_mode(on)`, the Unbound menu's Workbench saves settings.json
      `"workbench": true` and Classic `false` (`MacLayouts.menu`); Focus Mode saves nothing. At launch
      `workbench.setting_on` (shared, unchanged) says whether to start in the Workbench: yes unless Classic was
      chosen, so a first launch starts in it, as Windows (Nick 2026-11-25). The Workbench's own layout (Classic+, Rig
      on stage) is already kept by the page (`workbenchLayout`).
    - *When:* the Workbench's pane opens over HX Edit's window (`hx_pane_window`, a visible main window), which does
      not exist while the hooks load. So the launcher, once the script says `ready` and only when `setting_on`,
      posts `startCover` {on: true}; the pane host waits on HX Edit's main thread for its window and covers it; once
      the window is visible it says `shown`, and only then the launcher opens the Workbench (`menu('workbench')`).
    - *The cover* (`pane_host_macos.m`, `hx_start_cover`): a plain view of the panes' gray (#14161B) filling HX
      Edit's content view, put in as soon as HX Edit has made its main window (before it is first ordered front where
      the timing allows: a 20 ms main-thread timer), kept above HX Edit's own subviews and below every pane (re-placed
      on each tick, as HX Edit may add views or replace its content view), so the Workbench's pane is over it and
      its page loads while covered (on Windows the cover over the pane stopped WebView2 loading, 2026-11-25). Off
      when the launcher says so (`startCover` {on: false}: the page's `ready`), or 10 s at the latest (the host's
      own limit; the launcher's is 8 s, as Windows). Clicks HX Edit is sent through the panes pass it too
      (`hx_ui_through_panes`). Events back: `on`, `shown` {window}, `off` {why}.
    - *Classic saved:* no cover, no Workbench, nothing posted.
    - *Floor check:* launch with the Workbench saved: HX Edit's own screen never seen (screenshots from the first
      window on), the Workbench up and reading the Floor, the cover off at `page-ready`; Classic chosen, quit,
      launch: HX Edit's own screen, no cover; Workbench chosen again for the owner's next launch only if they want.
    - *Hypothesis to check there:* the window HX Edit shows while "Connecting…" is the one it later moves to the
      Dell (same window id 56449 in experiment 1), so one cover follows it.
  - *Code* (as scoped, tests first): `MacLayouts.menu` keeps `"workbench"`; `MacLayouts.start` / `startCover` events;
    `pane_macos.js` `listenCover` → `hx_start_cover`; the launcher's `layouts.start()` after the script's `ready`;
    `tests/pane_cover_probe.m` (a throwaway app: no window → nothing; a panel → not covered; covered before shown,
    z 999, #14161B, filling; a replaced content view; `shown`; resize; off when told, at its limit; nothing when off).
  - **Floor run, start-up cover (2026-12-10, 22:14–22:21; the owner's agreement).** The owner's Floor runs the
    third-party NAM Lite build from 3.80.0, not stock 3.80. Nothing edited, loaded or saved; 01B throughout.

    | Run | Saved | What happened |
    |---|---|---|
    | `s37c-2` | none (first launch: Workbench) | cover `on`/`shown` 1.4 s after the hooks (window 1034×684, "Connecting…" never seen: a plain gray window); HX Edit became active at +4.4 s; the pane over it at +7.1 s, the page ready at +8.4 s; the cover off at the launcher's **8 s limit**, 0.4 s before the page, 1.3 s after the pane. The Workbench on 01B. Classic chosen (saved `false`), quit |
    | `s37c-3` | Classic | HX Edit's own screen, no `start`, no cover event. Workbench chosen (saved `true`), quit |
    | `s37c-4` | Workbench (pane-shown build) | cover on and shown; **HX Edit never became active**; no Workbench read; the cover off at 8 s (`launcher-timeout`) and HX Edit's Classic screen seen; the pane only at +21 s. Quit |
    | `s37c-5` | Workbench (wake build) | cover on and shown; HX Edit not active; the pane at +7.1 s, the cover off at **`pane-shown`**, the page ready 1 s later; the Workbench on 01B. Quit |

    - **Observation (s37c-2):** the pane is opaque (black layer, `pane_host_macos.m`) from its first show, as Windows'
      pane window: the cover now also comes off at the pane's `shown` (`pane-shown`, Windows' `on_shown`).
    - **Code / observation (s37c-4):** `nam_view.js` learns HX Edit's window (`sidebarHost`) from a UI event in it, and
      runs the queued main-thread work (`queueSidebarAction`: every Workbench read) only then. A launched HX Edit that is
      not the active app gets no UI event, so nothing ran (s37c-2 worked because it became active). Fix in the Mac
      host only: while shown and covered, `hx_ui_wake` on HX Edit's window every 200 ms (the window host's own event,
      never passed to HX Edit); the probe counts the wakes (none before shown, ≥ 2 while shown, none after off).
    - **Observation:** one caught `access violation` in `native.ui onLeave` (`widgetProxy` ← `sidebar`) in s37c-5 as HX
      Edit became active for the Quit, 9 s after the cover (and its wakes) were off; the same caught error at the same
      moment in s5-10, s5-11 and s65-1, before 3-7c. Not from this slice; left as it was.
    - *Not seen:* a launch where the Floor connects late (the cover's 8 s would end before the pane: HX Edit's
      "Connecting…" screen would show, as on Windows); left as Windows has it.
    - Settings left: `"workbench": true` (set by the Workbench chosen in s37c-3); the owner's next launch starts in it.
    - Closed by the menu each time; no traceback or `toneError`.
  - **Slice 3-7c's Floor check passed.**
- *Not in 3-7:* the Classic DSP meter beside the TONE3000 button (asked first), renaming a stored preset (needs Save
  on the Mac), the library, Levels and Floor look (phase 4).

### 4. Audio, training and the Floor tools (3–5 days, 1–2 sessions)
- Level presets: `sounddevice` on CoreAudio with the Helix's USB channels; MIDI Program Change on CoreMIDI.
- Lighter versions: the training tools on Apple Silicon (PyTorch, CPU or MPS), Hear on the Mac's output.
- Send to Floor and Art packs: the hx-unbound-floor tools over libusb on macOS, HX Edit closing and reopening.

**Phase 4, scope** (2026-12-10, from the code before coding; slice order to be confirmed by the owner). Also what
phase 3 left here: the library page's versions, `switchModel`, `rollBack`, `setModelCapture`'s use by versions, the
Workbench's Levels / library / Floor look tools, the preset load by Program Change.
- **The finding that shapes it** (*code*): almost all of phase 4 is Python that both launchers can share, and it
  already takes its platform pieces from outside. `LevelFlow` takes `meter_factory` and `load_preset`, and
  `TonePreview` passes its `level_files` dict through to `LevelFlow` (`tone_preview.py` `level_open`), so the Mac can
  give its own measurer and Program Change without touching the shared flow. `floor_firmware.detect` takes `ask`, and
  `ask_floor` takes `find` / `opener`. `nam_modes.ask` and `nam_ab.Player` already have macOS branches (osascript,
  `afplay`). The parts that do not carry over are three kinds: Windows-only calls inside shared modules (winmm,
  WDM-KS, `Scripts\python.exe`, `pythonw`, `WM_CLOSE`), x86 native code inside `tone_view.js` (Level's 450 lines,
  `switchModel`, `rollBack`), and the Mac launcher not passing what the `.pyw` passes (`FLOOR_SEEN`, `optimize`,
  `level`, the block flags).
- **What Windows does / what the Mac has today**:
  1. *The Floor's firmware* (*code*): before HX Edit starts, the `.pyw` asks the Floor which NAM blocks it has
     (`floor_firmware.detect`: editor command 0x4f through helix-lt-nam's `hx_ctl` over the WinUSB link the profile
     scan uses), keeps the answer in settings (`floorFirmwareSeen`), and gives TonePreview `pedal_block`,
     `lite16_block`, `lite14_block` and their loads. Versions are offered only for blocks the Floor has. Mac: never
     asked. The startup line says `firmware: null`, `firmwareAnswer: "plain"` (this Mac's trace.log), so TonePreview
     runs with no version block. The Mac already has the editor link over HX Edit's own libusb
     (`nam_inventory_macos.scan_profiles`, pyusb), and the build ships `tools/hx_ctl.py`. *Hypothesis:* the owner's
     NAM Lite build from 3.80.0 does not answer 0x4f (an hx-unbound-floor command), so the Mac would fall back to
     "assumed", which is NAM A2 Lite only. Then no version could be played on this Floor (difference 6).
  2. *Program Change* (*code*): `nam_level.load_preset` opens the first winmm MIDI output whose name contains "Helix"
     and sends `0xC0 | channel`, the preset number. Used by the Workbench's preset load (`focus_load`, footswitch
     clicks) and by Level's scan (`LevelFlow._goto`). Mac: `'load'` is in `workbench_macos.NOT_ON_MAC`.
     *Experiment* (read-only CoreMIDI listing, 2026-12-10, nothing sent): this Mac has one MIDI destination for the
     Floor, display name `"HELIX   "` (upper case, trailing spaces). Windows' case-sensitive `'Helix' in name` would
     not match it.
  3. *The training tools* (*code*): `nam_tools.ToolsJob` clones helix-lt-nam-fit at a pinned commit and makes a venv
     from `requirements-train.txt` in the user folder. `nam_light` / `nam_modes.PedalJob` / `nam_optimize` /
     `nam_ab_render` run in it. On the Mac, `home()` already gives Application Support, but `venv_python()` is always
     `Scripts/python.exe`, `base_python()` accepts only a file named `python.exe` (else `py`), and the requirements pin
     `torch==2.15.0+cpu`, a tag the macOS wheels do not carry (*hypothesis*, to be checked with
     `pip download --dry-run`). So the download cannot work on the Mac as it is. `nam_light.python_candidates`
     already tries `.venv/bin/python`. Which device helix-lt-nam's `nam_refine.py` / `nam_pedal.py` train on
     (CPU, CUDA, MPS) is *not read yet*: the checkout is not on this Mac (`src/build/helix-lt-nam` is empty). MPS
     would need a change in helix-lt-nam, which is outside this repository, so CPU comes first.
  4. *Hear* (*code*): `nam_ab.RenderJob` renders an A/B pair in the training Python, and `nam_ab.Player` plays it
     with `afplay` on macOS already. Windows refuses to play when the default output is the Floor
     (`default_output`, winmm). On the Mac `default_output` returns None, so nothing is refused. Mac:
     `TonePreview(optimize=False)`, so neither Versions nor Hear is shown.
  5. *Level presets* (*code*): the editor side is `tone_view.js` `levelAction` (lines ~3880–4345): reads and writes
     through the editor's +0x88 / +0x7c (`levelGet` / `levelSet`, the Variants built by hand), the preset's output
     and input routing (USB 7/8 in, USB 1/2 out while measuring), per-snapshot output gain through the Snapshots
     controller, Undo records, and the save through vtable +0x118 at `l6device://0x00210001:/preset/<s>/<p>`.
     Mac: none of it. Every native it needs has a Mac twin already: `getEditBufferParam` / `setEditBufferParam`
     (`target_binding_macos.js`, the same tags and flags, 3-1 / 3-3), and `HelixEditorLibrarian::saveEditBufferTo(L6String
     const&)` is in the checked-in symbol list. The audio side is `nam_level_measure.py` in the training Python:
     `sounddevice.playrec` on 8 channels, 48 kHz, the device found by host API `"Windows WDM-KS"` and the names
     `"Digital Audio Interface (Line 6 Helix)"` / `"Line 6 Helix"`. *Experiment* (`sounddevice.query_devices()`,
     2026-12-10, nothing played): on this Mac the Floor is one Core Audio device, `"HELIX Audio"`, 8 in / 8 out,
     48 kHz. Mac: `TonePreview(level=False)`, and `'levels'` is in `NOT_ON_MAC`.
  6. *Versions on a block* (*code*, `tone_view.js` 5054–5260): `switchModel` changes the bound NAM block's model by
     picking its row in HX Edit's model list (opening the NAM Pedal category when needed), writes the player's knobs
     back (`keepKnobs` through the binding), then sets the slot. `rollBack` undoes at most three steps through vtable
     +0xdc. Mac: `tone_macos.js` refuses every version (`request.version !== undefined`). The Mac binding already has
     `setModel`, `setModelCapture`, `setValues`, `undo` and the undo index (+0x3fc), so the Mac twin can change the
     model by the binding (one step) instead of the list. Remove from Floor is ported already (6-4), and it becomes
     reachable once `optimize` is on.
  7. *The Workbench's tools* (*code*): Windows opens Level, the library and Floor look over the Workbench
     (`tool` with name `level` / `library` / `look`), and the Workbench's own Levels and library pages
     (`levels`, `SESSION_PAGES`). Mac: `TOOLS = {'tone'}`; `tool`, `levels`, `library`, `look`, `lookSave` are in
     `NOT_ON_MAC`; `options()` says `level: False`.
  8. *Floor look, Art packs, Send to Floor* (*code*, `floor_send.py`, `floor_send_window.pyw`): the tools are an
     hx-unbound-floor checkout (`floor_look.py`), run with the launcher's Python. They need pyusb + `libusb_package`,
     the firmware's `.live.json`, and HX Edit's `res` (`Helix.sym`). Send to Floor (about 40 min) and Apply now run in a
     tkinter window started with `pythonw` (`DETACHED_PROCESS`), HX Edit is closed by `WM_CLOSE`, and the window
     relaunches the launcher's own command line. At start-up the `.pyw` reads the Floor and applies a waiting look
     before HX Edit takes the link (`apply_floor_look`), and again after HX Edit closes. Mac: none of it. Missing on
     this Mac: no hx-unbound-floor checkout, no `.live.json` in Downloads, no `libusb_package` in the bundled Python
     (it has pyusb, and tkinter). `hx_edit_res()` looks only in Windows places (the Mac app has
     `Contents/Resources/Helix.sym`), `python()` wants `python.exe`, and `close_hx_edit` does nothing off Windows.
- **Slices** (in order; each Floor-checkable on its own unless said):
  - **4-1, the Floor's firmware on the Mac** (difference 1). Mac-only: the Mac launcher asks 0x4f before HX Edit
    starts, through `floor_firmware.detect(ask=...)` with an opener over the libusb link the profile scan uses. It
    passes `pedal_block` / `lite16_block` / `lite14_block` and the loads to TonePreview, and the firmware to the
    startup line and the Workbench's firmware notice. Floor: one launch, read-only. The trace says `floor` or
    `assumed`, and which blocks. That answer decides whether 4-6 can be checked on this Floor.
  - **4-2, Program Change on CoreMIDI** (difference 2). Mac-only `midi_macos.py` (CoreMIDI through ctypes: the
    destination whose name holds "helix" in any case, `MIDISend` of one Program Change). The Workbench's `load` is
    routed as the `.pyw`'s `focus_load` does it. Floor (with the owner's agreement): load one preset from the
    Workbench by PC, HX Edit follows, nothing edited. If it does not follow, the MIDI PC Receive setting is the first
    suspect, as on Windows.
  - **4-3, the training tools and Hear on Apple Silicon** (differences 3, 4). **Shared change**
    (`nam_tools.py`, asked first, its own commit): `bin/python` and a `python3` base off Windows, and a requirements
    file per platform. A new `requirements-train-macos.txt` (torch from PyPI, CPU). Optionally `nam_ab.default_output`
    on macOS, so Hear refuses when the Mac's output is the Floor (also shared). The Mac launcher turns `optimize` on.
    No Floor needed: download, train one Light version of a library capture on CPU (the time is logged), Hear on the
    Mac's speakers (asked before playing). MPS is an experiment only, after CPU works.
  - **4-4, Level presets: the editor side** (difference 5, `levelAction`). Two ways: (a) **shared change**, Level's
    logic moved out of `tone_view.js` behind a small native adapter (get / set / save / the editor), as 3-4 did for
    `focus_view.js`, with one copy for both; or (b) a Mac twin in a new `level_macos.js` (about 450 lines copied onto
    the Mac binding). Recommended: (a). It is the plan's rule 1, and Level is still changing on Windows. Floor (with
    the owner's agreement): `levelState` read on one preset, then `levelPrepare` and `levelRestore`. The routing
    changes and comes back, checked on screen and in the Edit menu. Nothing saved.
  - **4-5, Level presets: measuring and applying** (difference 5, audio). Mac-only: a
    `nam_level_measure_macos.py` wrapper (Core Audio, `"HELIX Audio"`, 8 channels), a Mac `Meter` given through
    `level_files`, and `load_preset` from 4-2. The Mac launcher turns `level` on; the Unbound menu and the Workbench
    get Level (difference 7's `level` tool and `levels` page). Needs 4-3's Python (numpy, sounddevice, soundfile).
    Floor (with the owner's agreement, and audio): Record my guitar, scan one preset's snapshots, Apply, Undo. The
    output stays USB-only while measuring, so nothing comes out of the amp. A save only if the owner agrees.
  - **4-6, versions on a block** (difference 6). Mac-only (`tone_macos.js`): Put on block / Use / Load of a version.
    The model is changed through the binding (`setModel` or `setModelCapture`), the knobs are written back, and
    rollBack works by the undo index. The version round is filled (`noteVersionFill`), so 6-3's alert gets a real
    sentence. Floor: only if 4-1 shows a NAM Pedal / Lite 16 / 14 block on this Floor. Otherwise the tests are
    offline only, and the log says so.
  - **4-7, the Workbench's library page and tools** (difference 7, the rest): the `library` tool and page, the Unbound
    menu's Library item, `look` (the classic Floor look page and its file, `lookSave`). Mac-only
    (`workbench_macos.py`). Floor: open each over the Workbench, then close it. Nothing written.
  - **4-8, Floor look on the Floor: Art packs and Send to Floor** (difference 8). Needs from the owner: an
    hx-unbound-floor checkout and the firmware's `.live.json`, and whether `floor_look.py` runs on macOS at all
    (*not read*: outside this repository). **Shared change** (asked first): `floor_send.py`'s `hx_edit_res`,
    `python()`, `start_window` and `close_hx_edit` get macOS branches (Resources path, `python3`, a detached
    `Popen`, quitting HX Edit by its menu or an AppleEvent); `libusb_package` becomes optional when HX Edit's libusb
    is given. Mac-only: the read and look apply before HX Edit starts and after it quits, the relaunch command (the
    app bundle), and `caffeinate` during a send. Split for the Floor: **4-8a** reads only (Check the Floor again, the
    start-up read, Art packs' state). **4-8b** writes the Floor (Apply now with one look change, then Send to Floor,
    about 40 min). Each is asked first, since they write to the Floor.
- **Touches files Windows runs**: 4-3 (`nam_tools.py`, maybe `nam_ab.py`), 4-4 if way (a) (`tone_view.js` plus a
  new shared file), 4-8 (`floor_send.py`, maybe `floor_send_window.pyw` for keeping the Mac awake). Each is its own
  commit, asked first, with `--update` and a cherry-pick onto `mac-groundwork`. The rest is Mac-only. No new Frida
  hook is expected before 4-4 / 4-6, and both use the existing binding.
- **Not phase 4:** packaging (phase 5); the chain-probe research mode (Windows-only).
- Slice order confirmed by the owner as written, with way (a) for 4-4 (2026-12-10).

**Slice 4-1, scope (2026-12-10, from the code before coding).** The Floor's firmware asked at launch. Mac-only.
- *How Windows does it* (*code*, `.pyw` `main` / `run_editor`): with `--floor-reference`, `floor_firmware.detect` runs
  before HX Edit's copy is prepared. It asks 0x4f through `ask_floor` (helix-lt-nam's `hx_ctl.Channel` on the WinUSB
  editor link, 1.5 s). A Floor answer is remembered (`floorFirmwareSeen`). Without one, it uses a profile set by hand,
  else the last answer, else "assumed" (NAM A2 Lite at 3600). The answer goes to the startup line, to
  `WorkbenchView(firmware=dsp_costs.firmware_of(...))`, to the Workbench's `firmware_notice`, and to TonePreview's
  `nam_load` and `*_block` / `*_load`. A block counts only when the copy's catalog has it too (`built.pedal and
  running.pedal`). Windows also patches the copy's catalog with the Floor's costs (`prepare_copy(floor=...)`).
- **4-1 does**: a new `floor_firmware_macos.py` with `find_floor` (the one Helix on HX Edit's libusb), `open_link`
  (interface 0 claimed through `nam_inventory_macos.UsbLink`, always let go) and `detect`: the shared `detect` and
  `ask_floor` with those two, never raising. The Mac launcher asks after the firmware question and before the profile
  scan (not with `--hx-nam`), and traces a `floorFirmware` line (source, blocks, seconds). The firmware goes to the
  startup line, to `mac_layouts(firmware=...)` (the measured costs' firmware, the page's notice), and to TonePreview
  through `preview_options`. "The copy has the block" is read from the copy's own `HelixModelDefs.bin`
  (`nam_catalog.model_loads`), since the Mac copy records no `floor-firmware.json`.
- *Not in 4-1* (*code*): the Mac copy's catalog stays as `prepare_editor` makes it (`patch_catalog(nam_layers(),
  nam_pedal())`, from the firmware question). It does not follow the Floor's answer as Windows' Floor launch does.
  That only matters for 4-6, when the Floor has a version block.
- Tests: `tests/test_mac_floor_firmware.py` (the device found, the link let go on failure, the shared question, the
  fallbacks, asking off, never raising, the block rule, the trace line); `test_mac_launcher.py` (the order: firmware
  question, Floor, scan, run; `--hx-nam` asks no Floor); `test_mac_startup_hold.py` (TonePreview's keywords);
  `test_workbench_macos.py` (the notice).
- *Floor check*: one traced launch, read-only. Expected (*hypothesis*): the owner's NAM Lite build does not answer
  0x4f, so `assumed` after a 1.5 s wait, and the Workbench shows the notice. Also expected: the profile scan and the
  slot check still work after the question (the link is let go).

**Floor check, slice 4-1** (run 2026-12-10; Helix Floor on the owner's third-party NAM Lite build from 3.80.0, not
stock 3.80; macOS 27.0.1, HX Edit 3.82 arm64 `92d22d28…`; the build from `python3 src/build-macos.py`, launched with
`launch-traced.sh`, `--lt-nam`; log `src/build/mac-trace/s41-1.log`)

| Run | Steps | Result |
|---|---|---|
| s41-1 | Floor on USB (`ioreg` 3), traced launch, look at the screen, Quit by the menu | **Pass**: the Floor answered 0x4f |

- **Observation (refutes the hypothesis):** the owner's Floor answers 0x4f. trace.log: `floorFirmware` `source: floor`,
  "NAM A2 Lite 32.5% + NAM Pedal 7.5%", no Lite 16 / 14, **0.08 s**. The startup line says the same
  (`firmwareSource: floor`). settings.json now holds `floorFirmwareSeen` `{namCost: 3250, pedal: true, pedalCost: 750}`,
  as Windows keeps it.
- **Observation:** the link was let go. The profile scan read 10 profiles after the question, HX Edit connected
  ("Helix Floor", preset 001, the Workbench under its cover as 3-7c), and the slot check verified 10 slots
  (`automaticSlotStatus` complete, 12 checked). No "No device connected", no firmware notice (correct: the Floor
  answered), no traceback or `toneError`. Quit by the menu at 22:40:35.
- **Memory read** (the copy's `HelixModelDefs.bin` through `nam_catalog.model_loads`): the copy has `HD2_AmpNAMLite` at
  36.0 only. So TonePreview got `pedal_block: False` (the block rule: the Floor has NAM Pedal, this copy does not), and
  `nam_load` 32.5.
- **Finding, for the owner (*code* + the reading above):** the Mac copy's catalog does not match the Floor. HX Edit
  counts NAM A2 Lite at 36% of a DSP where the Floor declares 32.5%, and it has no NAM Pedal block. On Windows a Floor
  launch prepares the copy from the Floor's answer (`prepare_copy(floor=...)`), and it asks **before** preparing the
  copy. The Mac asks after `working_editor` (it needs the copy's libusb path), and the bundled copy's catalog is made at
  build time. Matching Windows means asking first (with the installed HX Edit's libusb) and re-patching the catalog at
  launch when it differs (ditto and ad-hoc signing, as `working_editor` already does for custom names). That changes
  HX Edit's model list (NAM Pedal appears) and its DSP sums. It is needed before 4-6 can put a Pedal version on a
  block. Proposed as **4-1b**, asked first.
- Nothing edited, saved or played. Floor content unchanged.
- **Slice 4-1's Floor check passed.**

**Slice 4-1b, scope (2026-12-10, from the code before coding; the owner asked for it now, before 4-2).** The copy's NAM
blocks follow the Floor. Mac-only (`prepare_editor_macos.py`, `floor_firmware_macos.py`, the launcher).
- *How Windows does it* (*code*, `nam_catalog.prepare_copy(floor=...)`): a Floor launch asks first, then makes the copy
  from the installed HX Edit with `patch_catalog(res, False, floor.pedal, nam_load=..., pedal_load=...,
  lite16_load=..., lite14_load=...)` and records it (`floor-firmware.json`), whatever the profile's source.
- *On the Mac* (*code*): `patch_catalog` cannot run twice on one copy (it checks model 380 is still Line 6's own), so
  the bundled copy cannot be re-patched. *Experiment:* `prepare_editor` from the installed HX Edit (hash check,
  signature check, `ditto`, patches, ad-hoc signing) took **1.27 s** on this Mac.
- **4-1b does**: the Floor is asked before the copy is made, through `editor_libusb` (the source app's libusb, else
  the bundled copy's, else the installed HX Edit's). `catalog_profile` keeps the profile only when it is known:
  `floor`, `remembered`, or set by hand (`environment`, `settings`). The bundled copy is used while its NAM blocks
  are exactly the profile's at its loads (`copy_matches`). Otherwise `working_editor` makes the copy from the
  installed HX Edit through `prepare_editor(floor=...)` → `patch_floor_catalog`, Windows' call, recorded in the copy.
  With no known profile (`assumed`, or `--hx-nam`) nothing changes: the catalog follows the firmware question as
  before. **Difference from Windows, on purpose:** Windows' Floor launch uses even an assumed profile. The Mac
  launcher also serves an LT, which never answers 0x4f, and an assumed profile would take away its layer blocks.
- Tests: `test_mac_floor_firmware.py` (which sources the catalog follows; the match rule; the patched catalog on the
  installed HX Edit's own three files: Pedal floor, Lite floor, none); `test_mac_launcher.py` (asked before the copy,
  the bundle kept when it matches, a copy made when it does not, the libusb chosen).
- *Floor check*: one traced launch, read-only. Expected: `floorFirmware` `floor` (as s41-1), the copy made from the
  installed HX Edit (the bundle has NAM A2 Lite at 36 only), its catalog NAM A2 Lite 32.5 and NAM Pedal 7.5 (read
  from the workspace copy while it runs), and HX Edit's DSP sum for preset 001 lower by 3.5 than s41-1's 69.1
  (its one NAM A2 Lite block at 32.5 instead of 36). Nothing added or edited: the model list is not opened.

**Floor check, slice 4-1b** (run 2026-12-10; Helix Floor on the owner's third-party NAM Lite build from 3.80.0, not
stock 3.80; macOS 27.0.1, HX Edit 3.82 arm64 `92d22d28…`; launched with `launch-traced.sh`, `--lt-nam`; log
`src/build/mac-trace/s41b-1.log`)

| Run | Steps | Result |
|---|---|---|
| s41b-1 | Floor on USB (`ioreg` 3), traced launch, the running copy's catalog read, the screen, Quit by the menu | **Pass** |

- **Observation:** asked before the copy (`floor`, NAM A2 Lite 32.5% + NAM Pedal 7.5%), then the copy made from the
  installed HX Edit in the launch's workspace (the log's "replacing existing signature" line for
  `…/hx-edit-nam-…/HX Edit.app`), not the bundled one. HX Edit was released by the hooks after 926 ms (s41-1: 872).
- **Memory read** (the running copy's Resources, found from HX Edit's process path): `floor-firmware.json`
  `{nam_cost: 3250, pedal: true, pedal_cost: 750, lite16: false, lite14: false}`; `HelixModelDefs.bin` NAM blocks
  `{HD2_AmpNAMLite: 32.5, HD2_AmpNAMPedal: 7.5}`. Windows' Floor launch makes the same catalog.
- **Observation, the expectation was wrong:** the Workbench's DSP reading for preset 001 stayed 69.1 (as s41-1).
  *Code* (`dsp_meter_macos.js`, 3-7a): that number is the Floor's own answer (device request 6/0x17), not HX Edit's
  sum of the catalog's loads, so the catalog cannot move it. The catalog's loads matter where HX Edit and the Workbench
  add them up themselves (which blocks fit). The reading was the right check to drop, not a failure.
- **Observation:** HX Edit connected ("Helix Floor", preset 001, the Workbench under its cover), the slot check
  verified (`automaticSlotStatus` complete, 12 checked), no traceback or `toneError`. Quit by the menu at 22:47:01.
- *Not checked on screen* (left on purpose: opening a model list risks adding a block): NAM Pedal in HX Edit's
  Amp > NAM list. The catalog read above is the evidence. 4-6 will show it when it puts a Pedal version on a block.
- Nothing edited, saved or played. Floor content unchanged. Settings: `floorFirmwareSeen` as s41-1.
- **Slice 4-1b's Floor check passed.**

**Slice 4-2, scope (2026-12-10, from the code before coding).** Program Change on CoreMIDI. Mac-only
(`midi_macos.py` new, `workbench_macos.py`).
- *How Windows does it* (*code*): `nam_level.load_preset(number, device='Helix', channel=1)` checks 0–127, takes the
  first winmm MIDI output whose name contains `'Helix'` (case-sensitive), opens it, sends one short message
  `0xC0 | (channel - 1)` with the number, and closes it. Errors are sentences: port not found, port busy, not sent.
  The `.pyw`'s `pane_request` takes `load` from either pane (Workbench or Focus Mode) only while that pane is shown and
  only for a whole number 0–127 (not a bool), and runs `focus_load(number, view)` on its own thread. `focus_load`: on an
  error, trace `preset-load-failed` and the notice "Preset NNN did not load. <error>". Otherwise poll the pane's
  `state.preset.number` every 0.1 s, 30 times. If HX Edit never follows and the pane is still on, trace
  `preset-load-unseen` and the notice "The Floor did not load preset NNN. Check MIDI PC Receive in its Global
  Settings." Nothing is saved: as with HX Edit's own list, unsaved edits of the preset left are lost.
- *Mac today* (*code*): `MacLayouts._request` sends `load` to `_not_here` ("Not on this Mac yet."), and `load` is in
  `NOT_ON_MAC`.
- *Experiment* (read-only CoreMIDI through ctypes, 2026-12-10, nothing sent): `MIDIGetNumberOfDestinations`,
  `MIDIGetDestination`, `MIDIObjectGetStringProperty`, `MIDIClientCreate`, `MIDIOutputPortCreate`, `MIDISend`,
  `MIDIPacketListInit` / `MIDIPacketListAdd` and the `kMIDIPropertyDisplayName` / `kMIDIPropertyName` keys are all
  in this macOS 27's CoreMIDI. One destination; display name and name both `"HELIX   "`. `MIDIPacketListAdd` on a
  64-byte buffer with `C0 05` lays it out as `numPackets` u32 at 0, `timeStamp` u64 at 4, `length` u16 at 12, data at
  14 (`01000000 0000000000000000 0200 c005`): MIDIServices.h's 4-byte packing, the same as `struct` `'<IQH'`.
- **4-2 does**: `midi_macos.py`: `program_change(number, channel)` (the two bytes, checked as Windows checks),
  `packet_list(data)` (the bytes above, built by hand: no deprecated `MIDIPacketList*` call), and
  `load_preset(number, device='helix', channel=1)`: the first destination whose display name (else name) holds
  `device` in any case, one CoreMIDI client and output port per process (made at first use, kept), `MIDISend` with
  timestamp 0 (now). Windows' sentences when there is no Floor or the send fails. The CoreMIDI calls sit behind a small
  backend (`destinations()`, `send(ref, data)`) so tests run without a device. `workbench_macos.MacLayouts` takes
  `load_preset` (default `midi_macos.load_preset`) and a thread starter, and routes `load` from either pane exactly as
  the `.pyw`'s `focus_load` (same checks, traces and notices). `load` leaves `NOT_ON_MAC`.
- *Not in 4-2*: Level's scan (`LevelFlow(load_preset=...)`) gets `midi_macos.load_preset` in 4-5, through
  `level_files`. Footswitch clicks in Focus Mode use the same `load` request, so they work once this does.
- Tests: `tests/test_midi_macos.py` (the bytes, the range checks, the packet layout against CoreMIDI's own
  `MIDIPacketListAdd` on darwin, the destination found in any case and with trailing spaces, none found, the client
  made once, a failed send); `test_workbench_macos.py` (a load from either pane sent off its thread; not while hidden;
  bad numbers refused; a failure's notice; HX Edit following ends quietly; not following gives the MIDI PC notice).
- *Floor check* (asked first: it changes the Floor's loaded preset): one traced launch (s42-1). Note the loaded preset,
  load one other preset from the Workbench by PC, see HX Edit and the Workbench follow, nothing edited, then load the
  first preset back the same way. Expected: no `preset-load-*` trace, no notice, HX Edit's title shows each preset.
- Tests before the Floor: the two files above, 65 passed; the whole suite 1786 passed, 53 skipped (the usual
  deselect). The build ships `midi_macos.py` (found by `build-macos.py`'s import walk from `workbench_macos.py`).

**Floor check, slice 4-2** (run 2026-12-10, asked first; Helix Floor on the owner's third-party NAM Lite build from
3.80.0, not stock 3.80; macOS 27.0.1, HX Edit 3.82 arm64 `92d22d28…`; launched with `launch-traced.sh`, `--lt-nam`;
log `src/build/mac-trace/s42-1`)

| Run | Steps | Result |
|---|---|---|
| s42-1 | Floor on USB (`ioreg` 3), traced launch, Edit menu checked, the Workbench's "›" (001 → 002), Edit menu, its "‹" (002 → 001), Edit menu, Quit by the menu | **Pass** |

- **Observation:** the launch as s41b-1: `floorFirmware` `source: floor`, "NAM A2 Lite 32.5% + NAM Pedal 7.5%",
  0.08 s; the Workbench under its cover on setlist "Worship - Guitar", preset 001 "Manual Preset". Edit menu
  "Nothing to Undo" before the load, so nothing unsaved could be lost.
- **Observation:** the Workbench's "›" loaded preset 002 ("New Preset", an empty preset). trace: focus_view.js's
  `preset` stage with number 2 (22:56:09.133), then HX Edit's `presetUsage` setlist 2, preset 2 (22:56:12.233). The
  Workbench and HX Edit's window showed 002, its empty chain, DSP 0.0. The "‹" loaded 001 back (focus_view.js number 1,
  22:56:32), with the same chain as before. Edit menu "Nothing to Undo" after each load.
- *Code* (why this is the Program Change and not another path): the arrows ask `preset`; `checked_preset` hands
  focus_view.js the number, and focus_view.js answers `focusPreset`, which the driver turns into `load`
  (`focus_view.py` `receive` / `_act`). Before 4-2 that `load` ended in "Not on this Mac yet." Only `midi_macos`
  makes the Floor change preset now.
- **Observation:** no `preset-load-failed` / `preset-load-unseen`, no `not-on-mac`, no notice, no traceback or
  `toneError`. The first screenshot right after the click still showed 001; one taken a few seconds later showed 002.
  HX Edit follows within the 3 s the launcher waits, but not instantly. Quit by the menu at 22:56.
- *Note* (*code*): a load that works leaves no trace line of its own, as on Windows; the evidence is HX Edit's
  `presetUsage` and focus_view.js's `preset` stage.
- Nothing edited, saved or played. The Floor is back on preset 001, as before. Floor content unchanged.
- **Slice 4-2's Floor check passed.**

**Slice 4-3, scope (2026-12-10, from the code before coding; the shared change agreed by the owner).** The training
tools and Hear on Apple Silicon.
- *How Windows does it* (*code*, `nam_tools.py`): `ToolsJob` clones helix-lt-nam at `FIT_COMMIT` into
  `fit_folder(converter)` (`<converter>/../../../helix-lt-nam-fit`, beside the install), then makes
  `%LOCALAPPDATA%\HX Edit NAM\train-venv` with `base_python()` (a file named `python.exe`, else `py`) and installs
  `requirements-train.txt` (pinned on Windows with Python 3.11, torch from PyTorch's CPU index). A marker keeps the
  file's hash. `nam_light.python_candidates` tries `venv_python()` (`Scripts\python.exe`) first. Hear
  (`nam_ab.RenderJob`) renders in that Python with `nam_ab_render.py`; `nam_ab.Player` plays with `afplay` on macOS
  already, and refuses when Windows' default output is the Floor (`default_output`, winmm; `None` off Windows).
- *What breaks on the Mac* (*code*): `venv_python()` is never `bin/python`; `base_python()` falls to `py`, which the
  Mac does not have; `torch==2.15.0+cpu` has no macOS wheel. And a finding the plan did not have: the Mac's converter
  is inside the signed app (`Resources/helix-lt-nam/tools/nam2ir.py`), so `fit_folder` is
  `Resources/helix-lt-nam-fit`. A clone there would write into the app bundle and break its seal.
- *Code* (helix-lt-nam at `FIT_COMMIT`, fetched into the build checkout): `nam_refine.py` and `nam_pedal.py` choose
  no device (no `torch.device`, `.cuda`, `.to(...)`); they train on CPU, with `torch.set_num_threads(min(8, cpus))`.
  `nam_pedal.py` looks for NAM's reamp file in `%LOCALAPPDATA%` / `~/HX Edit NAM`, else beside itself; the repository
  ships it there (`tools/nam_v3_input.wav`, 27 MB). `tools/` at that commit is 46 files, 28 MB.
- *Experiment* (`pip install --dry-run --only-binary=:all: --platform macosx_14_0_arm64 --python-version 3.13`,
  metadata only, nothing installed): every one of the 92 Windows pins has a macOS arm64 cp313 wheel, with
  `torch==2.15.0` from PyPI (`torch-2.15.0-cp313-cp313-macosx_14_0_arm64.whl`). Resolved with dependencies, Python
  3.13 needs five more: `setuptools==84.2.1` (torch on 3.12+), `audioop-lts==0.2.2`, `standard-aifc==3.13.0`,
  `standard-chunk==3.13.0`, `standard-sunau==3.13.0` (the modules 3.13 removed, for librosa / audioread). No pin
  resolves to another version.
- **4-3 does**:
  - **Shared** (`nam_tools.py`, `nam_ab.py`; one commit, `--update`, cherry-picked onto `mac-groundwork`). What it
    changes for Windows: nothing it runs. `venv_python()` is `bin/python` off Windows. `base_python()` off Windows is
    the launcher's own base Python (`sys._base_executable`), else `python3`. `REQUIREMENTS` is
    `requirements-train-macos.txt` on macOS, looked for beside the module first (the Mac app keeps it in
    `Resources`), then at the repository root. `nam_ab.default_output()` asks `audio_macos.default_output()` on
    macOS, and the Player's refusal names the Mac's Sound settings there.
  - **Mac-only**: `requirements-train-macos.txt` (the Windows pins, torch from PyPI, the five above, no extra
    index). `audio_macos.py`: the default output device's name through CoreAudio
    (`kAudioHardwarePropertyDefaultOutputDevice`, then `kAudioObjectPropertyName`). `build-macos.py` ships
    helix-lt-nam's `tools/` at `nam_tools.FIT_COMMIT` as `Resources/helix-lt-nam-fit/tools` (the same tree a Windows
    clone checks out), so `scripts_ready` is true and nothing is written into the app. It also ships the
    requirements file. The Mac launcher passes `optimize` (as the `.pyw`: with a Floor host, unless
    `HX_EDIT_NO_OPTIMIZE=1`) and `level_di` (the shipped `nam_v3_input.wav`, for Hear's test guitar).
- *Not in 4-3*: MPS (an experiment only, after CPU works; it would be a helix-lt-nam change). Putting a version on a
  block (4-6).
- Tests: `test_training_tools.py` (the venv's Python and base Python per platform, the requirements file per
  platform and beside the module), `test_optimize_ab.py` (the Mac's output check and refusal), a new
  `test_mac_training.py` (the Mac requirements are the Windows pins plus exactly the five, no `+cpu`, no extra index;
  `audio_macos` with a stand-in; the build ships the fit tree and the requirements; the launcher's `optimize` and
  `level_di`).
- *Check* (no Floor; each asked first): the download (about 1.4 GB into Application Support), one Light or Pedal
  version of a library capture trained on CPU (time logged), and Hear on the Mac's own speakers.
- **Done, before the check** (2026-12-10):
  - Shared commit `534137d` on `mac-support`, cherry-picked onto `mac-groundwork` as `2dd1e78`. The manifest
    (`windows-files.sha256`) is left out there: `mac-groundwork` has no `test_windows_untouched.py`. On
    `mac-groundwork`, `test_training_tools.py` + `test_optimize_ab.py`: 43 passed, 1 skipped, in four runs. A fifth,
    cold run (11.8 s instead of 1.6 s) failed `test_cancel_cleans_up` once (*observation*: that test waits 10 s for
    the job; it passes alone, before and after the commit). Logged as a flaky test, not a regression.
  - Full suite: 1804 passed, 53 skipped (the usual deselect).
  - *Experiment* (read-only CoreAudio, `audio_macos.default_output()`): this Mac's default output reads as
    `"MacBook Pro Speakers"`.
  - *Experiment* (the built app's own runtime, nothing installed): `nam_tools.REQUIREMENTS` is
    `Resources/requirements-train-macos.txt`; `scripts_ready` is true with `helix-lt-nam-fit/tools` in `Resources`
    (27 MB, the signature still verifies with `codesign --verify --deep`); `fitter_path` finds `nam_pedal.py` there;
    `venv_python()` is `~/Library/Application Support/HX Edit Unbound/train-venv/bin/python`; `base_python()` is the
    app's `runtime/bin/python3.13`, which has `venv` and `ensurepip`; `python_state()` is `missing`. 45 GB free.

- **Check, the Light training (2026-12-10 23:11 to 2026-12-11 01:27; no Floor, nothing played).** *Experiment*: the
  download through `ToolsJob` from the built app's runtime took 61.7 s (train-venv 1.4 GB). Then one Light version (16
  layers, 3000 steps) of the library's amp capture, on CPU (no device choice; about 3.5 cores), with the shipped
  `nam_refine.py` in the train-venv: **8184.5 s (2 h 16 min), about 2.7 s per step**. Held-out ESR: 0.01153 for the
  capture's own Lite before training, best 0.01084, **0.0108 after**. The output `.nam` is 34,952 bytes, written to
  the session's scratch folder, not added to the library. The app was rebuilt once during the run (23:39). The run
  had already loaded its files and went on unharmed; still, a rebuild should wait until training ends.

**Slice 4-4, scope and record (2026-12-10/11, overnight; way (a), as the owner chose).** Level presets, the editor
side.
- *How Windows does it* (*code*, `tone_view.js` 3877–4345 before this slice): `levelAction` serves the `level*`
  requests (`levelState`, `levelBegin`, `levelPrepare`, `levelTies`, `levelTie`, `levelPut`, `levelRecall`,
  `levelRestore`, `levelDrop`, `levelRecover`, `levelApplyPlan`, `levelApplyHere`, `levelUndoPlan`, `levelUndoHere`,
  `levelApplyEnd`, `levelUndoLoad`, `levelSave`) on HX Edit's UI thread (the wake message). Its natives are four: the
  editor (the cursor controller's +0x34, else the icon editor; vtable 0x963dfc checked), its property set (+0x7c) and
  get (+0x88) with hand-built Variants, and the save (+0x118). Everything else is logic over `levelGet` / `levelSet`,
  the preset header (`namView.presetHeader`), the device connection's generation, a preview playing, and the time the
  Floor last confirmed a save (`EditBuffer_PresetSavedToDevice`).
- **Shared commit** (`10f90a7` on `mac-support`, `8f79b26` on `mac-groundwork`): the logic moves unchanged to a new
  `src/level_view.js`, `createLevelView(native)`, which names no address or offset. `tone_view.js` keeps its natives as
  Windows' adapter, made at first use. The Windows launcher loads `level_view.js` just before `tone_view.js` in the
  same script, and `build-windows.py` ships it. Text substitutions only, checked by script: `namView.presetHeader` →
  `levelHeader()`, `connectionGeneration` → `levelConnection()`, `active?.transfer` → `levelTransfer()`,
  `levelSavedAt` → `levelSavedTime()`, the vtable +0x118 check → `levelCanSave(editor)`, the save call →
  `levelSaveTo(editor, uri)`. The Floor's device id is written `0x00210001` (as in its URI) so the shared file carries
  no 5–7 digit hex. `tests/level_native_probe.cjs` (the code review's R1–R4) runs the moved functions from
  `level_view.js`: passed, on both branches. Full suite 1806 passed.
- **Mac commit**: the binding (`target_binding_macos.js`) gains `editBufferRead` / `editBufferWrite` over its existing
  `parameter` / `writeOne` (getEditBufferParam / setEditBufferParam, the groups Level uses only: `global`,
  `snapshot0-7`, `controller`, `inputA/B`, `outputA/B`), `macLevelValue` (Level's values as the binding's tags) and
  `macLevelRead` (a bool read as 0 / 1, as Windows reads it), and `saveEditBufferTo` (by symbol, not through the
  vtable, on HX Edit's main thread, the URI checked). `tone_macos.js` gains `toneLevelNative` (the adapter, Windows'
  sentences for a missing editor or another build) and runs `level*` requests in `operate` on HX Edit's thread, before
  the library's refusal. The editor is `toneEditor(selectedController)`, the one the Mac DSP meter uses (the model
  selector's +0x60, getEdLib's). `toneNamFromView` passes `presetHeader`. The Mac launcher loads `level_view.js` just
  before `tone_macos.js` (`TONE_SCRIPTS`, through `script_text`; `VIEW_SCRIPTS` unchanged), and the build ships it.
- *Disassembly* (`otool -tV`, the installed pinned HX Edit 3.82 arm64), `HelixEditorLibrarian::saveEditBufferTo(L6String
  const&)` at 0x23e350 (in the checked-in symbol list): `mov x21, x1` / `mov x20, x0` (+0x18 / +0x1c: the address and
  the editor), the editor's mutex at +0x248 locked (+0x20..+0x28), `cbz x8` on the context at +0x228 (+0x30) to
  `mov w21, #-0x1f42` (+0x2a4), `ParseURI` failing (`cbz w0`, +0x4c) to `mov w21, #-0x1fa4` (+0x2ac). So it answers
  < 0 when refused, as Windows' +0x118 does. The script uses no offset of it: it calls the symbol.
- *Hypothesis, not checked on the Floor*: `toneEditor(selectedController)` needs a model selector to have been set up
  (a block selected once since launch); with none, Level says "Select a block in HX Edit first.", as Windows does
  without a cursor controller and an icon editor. Level's Mac flow (4-5) opens from the Workbench, where a block is
  selected.
- Tests: `tests/test_mac_level.py` (the values and reads, the adapter's refusals and pass-through, the binding's API and
  save symbol, `level*` before the library's refusal on HX Edit's thread, the launcher and build carry `level_view.js`,
  no address in it); `test_nam_level.py` (the split, the Windows launcher and build).
- **Floor check skipped overnight** (needs HX Edit driven on screen, which the owner asked not to do while away):
  `levelState` read on one preset, then `levelPrepare` and `levelRestore` (routing to USB and back, checked on screen
  and in the Edit menu). On the Mac the requests come only from Level (`TonePreview(level=...)`, 4-5), so the check
  runs with 4-5's.

**Slice 4-5, scope (2026-12-11, overnight; Mac-only).** Level presets: measuring and applying.
- *How Windows does it* (*code*): `TonePreview(level=True, level_di=..., level_files=...)` (the `.pyw` turns it on
  with navigation). The library page's Level button, or HX Unbound > Level presets, opens the Level page in the
  pane (`level_open`), which makes a `nam_level_flow.LevelFlow(level_command, ..., di=level_di, **level_files)`.
  `level_command` sends the `level*` requests to the script (4-4). LevelFlow measures with `nam_level.Meter` (a
  child `nam_level_measure.py --serve`, in the first Python with numpy, sounddevice and soundfile:
  `nam_light.python_candidates`, which off Windows includes the training venv's `bin/python`). It loads presets with
  `nam_level.load_preset` (winmm). `nam_level_measure.find_device` looks for WDM-KS devices named "Digital Audio
  Interface (Line 6 Helix)" (in) and "Line 6 Helix" (out), 8 channels. The Workbench's own Levels page is a
  windowless session (`TonePreview.WorkbenchSession`, the `levels` requests), opened through the script.
- *Observation* (sounddevice 0.5.6 in the training venv, enumeration only, nothing opened): on this Mac the Floor is
  one Core Audio device, `'HELIX Audio'`, 8 in / 8 out, 48 kHz. numpy, sounddevice and soundfile import there.
- **4-5a (tonight)**: a Mac-only `src/nam_level_measure_macos.py`, which sets the shared measurer's `find_device` to
  Core Audio's "HELIX Audio" (8 channels each way) and runs its `main`. It is shipped beside `nam_level_measure.py`.
  The Mac launcher's `level_options` gives `level=True` with the library (unless `HX_EDIT_NO_LEVEL=1`) and
  `level_files = {meter_factory: Meter(di, measurer=<the Mac wrapper>), load_preset: midi_macos.load_preset}`;
  `level_di` is 4-3's reamp file. So Level opens from the library pane's Level button, as on Windows. Nothing
  shared changes: `level_files` already reaches LevelFlow's keywords.
- *Hypothesis* (not checked: it needs a recording, so a permission prompt): macOS asks for the microphone the first
  time the measurer records from HELIX Audio, and it charges that to the app that started it. An app without
  `NSMicrophoneUsageDescription` in its Info.plist is refused (or stopped) rather than asked. So the build adds that
  key to `HX Edit NAM.app`'s Info.plist. Started from a terminal (the traced launch), the terminal is asked instead.
- **4-5b (after 4-5a)**: the Workbench's Levels page and the Unbound menu's Level item. The Workbench needs a
  windowless session from `tone_macos.js` (Windows `openBrowser({headless, workbench})`) and the `levels` requests
  in `workbench_macos.py`; `options()['level']` turns its Levels button on.
- **Floor checks skipped overnight** (both need the owner): Record my guitar (the owner playing, and the microphone
  prompt), a scan of one preset's snapshots (a recording, so the same prompt), Apply and Undo (Apply saves other
  presets on the Floor). Offline tests only tonight.

**Slice 4-5b, record (2026-12-11, overnight; Mac-only).** The Workbench's Levels page and the Unbound menu's Level
presets.
- *Code* (Windows): the Workbench page shows its Levels button with `options.level` and asks `levels` {do: open |
  close | a `LEVEL_COMMANDS` command, arg ≤ 20000 characters}. The `.pyw` opens a windowless session
  (`sidebar_action('workbench', page)` → `openBrowser({headless, workbench: page})`, which sends `toneStart` with
  `headless`, `workbench`, `level` / `library` and bounds `{placed: true}`), closing any other session first
  (`preview_free`). With its session open, `open` sends `levelOpen` / `library` to it (`TonePreview.workbench_action`).
- **Mac**: `tone_macos.js` gains `toneWorkbenchOpen` (pure, as `openBrowser`'s workbench branch) and `startWorkbench`
  (`toneOpen {workbench: page}`): a session with no panel. `followLayout` skips the bounds for it and still binds the
  selected block. `toneLibraryOpen` takes a `page`: `'level'` opens the pane on the Level page (`toneStart` with
  `level: true`; nothing new in the message otherwise), or turns an open one to it (`toneFocus` page `level`).
  `pane_macos.js`'s Unbound menu gains "Level presets…" (never checked). `workbench_macos.py`: `options()['level']`
  follows `TonePreview.level`; the options are sent again when the preview is attached. `levels` is served (`_levels`,
  as the `.pyw`), with `_preview_free` as the `.pyw`'s. `menu('level')` leaves Focus Mode and the Workbench (not the
  layout kept) and opens the pane on the Level page over HX Edit's own screen. The Workbench rail's `tool` `level`
  stays refused (the Levels view is the page's own).
- *Known gap*: the Unbound menu is made at install, before the launcher knows whether Level is on. With Level off
  (`HX_EDIT_NO_LEVEL=1`, or an HX Stomp / Effects launch without the library), "Level presets…" does nothing.
- Pinned tests updated: the menu's items (`test_mac_workbench_launcher.py`), `toneLibraryOpen`'s focus line
  (`test_native_mac.py`). New: `tests/test_mac_workbench_levels.py`. Full suite 1840 passed.
- **Floor check skipped overnight** (needs HX Edit driven on screen): open Level presets from the menu, and the
  Workbench's Levels view; each shows the Level page with the current preset; close each. Nothing measured.

**Slice 4-6, scope and record (2026-12-11, overnight; Mac-only).** Versions on a block.
- *Code* (Windows, `tone_view.js` 4667–4925): Load / Use / Put on block of a library capture (`installPermanent`)
  carries `version` (`pedal` / `light16` / `light14`, or none for the original) and, when the Floor has any version
  block, `model`, the NAM block it plays in (`tone_preview.install_local`: `HD2_AmpNAMLite` for an original).
  Checked first: an unknown version, or a model that is not the version's block, is refused. The slot is found by
  version (`verifiedCaptureSlot(identity, , version)`, `shownCaptureSlots(identity, version)`), or the version is
  uploaded to a free slot (`noteVersionFill` with `versionPick`). Then, if the bound block's model differs,
  `switchModel` picks the model row in HX Edit's model list (one Undo step), writes the player's knobs back
  (`VERSION_KNOBS`, a second step), and sets the slot (a third). A failure after the switch undoes up to three steps
  (`rollBack`).
- *Code* (Mac, finding): since 4-1 the Mac launcher gives TonePreview the Floor's version blocks (`floorFirmwareSeen`
  says NAM Pedal), so every Load / Use, of an original too, carries `model`. `toneLibraryRequest` refuses any request
  with `model` ("Versions do not play from this Mac yet"). So Load / Use from the library pane is refused on this
  Floor since 4-1. 4-6 fixes that as well.
- **Mac way**: the same checks (`toneVersionOf`, pure), the view asked by version (the bridge passes it), and
  `noteVersionFill`. The model changes through the typed binding instead of the model list: `setModelCapture`
  writes `@model` and `Index` as **one** Undo step (3-3a's), then the knobs as a second (`setValues`, the same
  `VERSION_KNOBS` rule, `toneVersionKnobs`). It is confirmed by reading the block back (`peekModel`: model and Index),
  not by the shown Model control. A failure after the switch undoes at most two steps (the binding's `undo`), with
  Windows' sentences. Auditions of versions stay refused (Hear and preview of versions are not in 4-6).
- *Hypothesis, not checked*: the block's model selector (the session's controller) stays the same view across a model
  change written through the binding, as it does across Windows' model-list pick. If HX Edit rebuilds it, the session
  sees the target change and rebinds; the write is already done and confirmed by the block's own values.
- **Floor check skipped overnight**: it needs HX Edit driven on screen, and a version put on the Floor (a write to the
  Floor's storage). This Mac's library has no versions yet (4-3's Light run went to scratch). Plain Load / Use of an
  original on a NAM A2 Lite block (no switch) is the first check, then a Pedal version on the NAM Pedal block, when
  the owner agrees.
- Done (offline): `toneVersionOf`, `toneVersionKnobs`, `placeVersion`, `rollBack` in `tone_macos.js`; the bridge asks
  by version and passes `noteVersionFill`. Pinned tests updated for the new rule (`test_mac_bound_target.py`,
  `test_mac_floor_remove.py`, `test_mac_target_binding.py`, `test_mac_tone_typed_end.py`). New:
  `tests/test_mac_versions.py`. Full suite 1846 passed.

**Slice 4-7, scope (2026-12-11, overnight; Mac-only).** The Workbench's NAM library view and its kept choices.
- *Code* (Windows `.pyw` 776–1010): the library view is the page's own (`view.full === 'library'`), not a tool window.
  The launcher sends `show_library(library_view(library, library_trouble()))` at start and on every library change
  (`library.subscribe`). The page's `library` requests: `view`, and the edits `checked_library` allows (gear,
  instrument, icon, iconDelete, remove, openSource: a TONE3000 page in the player's browser). Its Floor actions
  (load / use / pick / end / replace) run in the Workbench's windowless session (`levels` with page `library`,
  `checked_floor`). `prefs` (the Levels page's target, metric, offsets) and `pin` (pinned presets) are kept in
  settings.json and shown again (`show_prefs`, `show_pins`). `on_workbench_closed` tells the page the session ended.
- **4-7 does** (`workbench_macos.py`, the Mac launcher): `attach_library` (the view now and on each change, with
  `library_problem`), `library` requests (`open` for openSource), the library page's Floor actions through the
  session, `prefs` and `pin`, the pins and prefs at attach, and `on_workbench_closed` (a 4-5b gap: the page never
  heard its Levels session end).
- **Not in 4-7**: `chosen` / `choose` (import, picture, export through the pane's own file dialog: the Mac's pane host
  has none yet); `look`, `lookSave`, `floor` (Floor look: their effect is on the Floor, 4-8); the rail's `tool`
  library / look windows (the views are the page's own).
- **Floor check skipped overnight** (needs HX Edit driven on screen): open the library view, edit a capture's
  instrument and put it back, pin and unpin a preset. Use from it is s46-1's.

**Floor run s48 (2026-12-11 08:18–08:40; checks s45b-1, s47-1, s46-1).** The owner's Floor runs the third-party NAM
Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3); launched
traced (`src/build/mac-trace/run-s48.log`); no "No device connected"; the inventory `verified` 10 slots. Preset 01B
(Worship - Guitar, "Manual Preset"), its NAM A2 Lite block on IR slot 3. Nothing measured, auditioned, sent or saved.

| Check | What was done | Result |
|---|---|---|
| s45b-1 Workbench Levels | rail's Levels | **Pass** (*observation*): the windowless session bound the NAM block (`navigation-target` bound, `typedCheck` agrees); "Nothing measured yet", Bring to The middle of the scan, LUFS, Scan offered |
| s45b-1 close | the view's own Close button (twice, by element and by point) | **Fail** (*observation*): nothing happened; the rail's Levels button closed the view. Not yet looked into |
| s45b-1 Level presets… | Unbound > Level presets… | **Pass** (*observation*): switched to Classic and opened the pane on the Level page ("HX Edit is on preset 001 Manual Preset", Scan, Apply off); Close closed it |
| Edit menu | after each | **Pass**: Nothing to Undo / Nothing to Redo throughout |
| s47-1 pin | full presets grid, side panel Pin, then Unpin | **Pass**: shown at once; settings.json `presetPins` `['2:1']`, then `[]` |
| s47-1 instrument | library view, AmpgSVTClassic: Automatic (Guitar) → Bass → Automatic | **Pass**: catalog.json gained `instrument: 'bass'`, then the entry was back as before (no `instrument`) |
| s46-1 Use | Workbench Change capture; library Floor slots; Classic NAM tab → ALL CAPTURES | **Not run**: the library's 2 captures are neither on the Floor ("On the Floor 0"; "No capture on the Floor yet"); the Floor's 10 came from HX Edit's Import. A Use first needs Load on Floor, a write the owner has not agreed. Floor slots offers only Clear (not touched) |
| ALL CAPTURES in Classic | twice, after the Workbench | **Fail** (*observation*): no pane opened; the trace shows `nam-list` numbered and a slot verification, no session message |

- *Observation*: the instrument list labels Automatic with the current choice ("Automatic (Bass)" while Bass was
  chosen), then "Automatic (Guitar)" again: `workbench.html` 4790 shows `row.instrument`, the effective one. Shared
  page behaviour; minor.
- *Code*, the ALL CAPTURES failure: Unbound > Classic (`workbench_macos.menu('classic')` → `_workbench_mode(False)`)
  does not close the Workbench's windowless session opened by the Levels / library views (`_levels` open, 4-5b). In
  Classic, ALL CAPTURES runs `startSession` in `tone_macos.js` → `toneLibraryOpen`, which with any `active` session
  sends `toneFocus` to it; the headless session has no pane, so nothing shows. Level presets… does not hit this:
  `_preview_free(..., keep_pane=True)` closes a Workbench session first. *Hypothesis*: Windows avoids it because its
  opens go through the `.pyw`'s `preview_free` (`start-hx-edit-nam.pyw` 701); not checked on Windows.
- *Observation*: background clicks could not open the page's `<select>` (instrument) nor reach the pins; full-screen
  control did, after Window > Fill brought HX Edit's window (mostly off this display) on screen.

**Fixes after s48 (2026-12-11; Mac-only files).**
- *ALL CAPTURES / the TONE3000 row after the Workbench.* The Workbench's windowless session stays open while the
  Workbench is hidden (`workbench.html` `syncLevels`: "it stays open while it is hidden, so a scan goes on"; Windows
  the same). Windows opens its library pane through the `.pyw`'s `preview_free` (701), which closes that session
  first. The Mac's Classic entries (`openLibrary` for ALL CAPTURES, the TONE3000 row) start in the script, and
  `toneLibraryOpen` turned any open session to the page asked, so the headless one took it and nothing showed.
  **Fix**: with the Workbench's session open, `toneLibraryOpen` answers `toneFree` {page} (no session started); the
  Mac launcher (`workbench_macos.receive`) frees it as Level presets… does (`_preview_free`, the session's own Close)
  and sends `toneOpen` {page}; `listenOpen` opens `library` as well as `level` and the catalog. The pane then docks
  on HX Edit's first PRVW (`libraryDockPanel`), as ALL CAPTURES did; the TONE3000 row's fallback panel (the model
  list's own) is not kept: without the PRVW the trace says `no-panel`.
- *The Levels view's Close* (and Floor look's: the same place). *Experiment* (run s49, a TEMP-TRACE in the built
  page only, removed): a real click on Close at screen x 185 failed too, and no `pointerdown` reached the page at
  all; at x 192 on the same button it closed, and Full view (left of it) worked; Esc always worked. So the press
  never reached the pane. *Code*: every event passes the window host (`window_host_macos.m` SendEvent) to the hooks
  first, and `nam_view.js`'s sidebar edge (`sidebarEdge`, the resizable HX Edit preset sidebar, Unbound's) takes a
  left press on HX Edit's sidebar edge for a resize and swallows it (`message.swallow()`, 1009). On the Mac the
  Workbench is a view in HX Edit's own window over that sidebar, so presses on its line (x ≈ 185 here, any height)
  went to the resize; on Windows the pane is a window of its own and HX Edit's hooks never see it.
  **Fix** (Mac-only, `window_host_macos.m`): the user's own press, release or drag that lands on one of our panes
  (`HXPaneView`, `HXStartCover`, by AppKit's hit test) is passed to the app without the hooks seeing it; clicks we
  post for HX Edit (through the panes) and mouse moves are seen as before (the hooks learn the window from UI
  events). Only `nam_view.js` listens to mouse events, all for HX Edit's own screen (the NAM tab, the IR list, a
  drop's click, the sidebar edge). *Not changed*: a mouse move over a pane on that line still lets `nam_view.js` set
  the resize cursor for a moment. Test: `window_host_probe.m` swallows the user's press over a pane; the pane gets
  it and the hooks see no press or release (`test_the_hooks_never_take_the_users_own_press_over_a_pane`).

**Floor run s49 (2026-12-11 08:52–09:06; the two fixes above).** The owner's Floor runs the third-party NAM Lite
build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3) before each of four
traced launches (`run-s49*.log`); no "No device connected". 01B, its NAM A2 Lite block on IR slot 3. Nothing
measured, auditioned, sent or saved; Edit menu Nothing to Undo / Nothing to Redo at the end.

| Check | What was done | Result |
|---|---|---|
| Close, before the fix | real clicks (full-screen control) on Levels' Close at x 185, then 192; Full view; Esc | x 185: **Fail**, no `pointerdown` in the page (TEMP-TRACE, built copy only); x 192, Full view, Esc: work. Led to the cause above |
| Levels Close (d9831a1) | Levels, Close at x 185 | **Pass**: closed |
| Floor look Close | Floor look, its Close | **Pass**: closed |
| Clicks posted for HX Edit | chain: Volume, then the NAM block | **Pass**: `focus-view` select block3, then block4 (through the pane, as before) |
| ALL CAPTURES after the Workbench (8231ea1) | Levels open (its session), Unbound > Classic, NAM tab, ALL CAPTURES | **Pass**: `session-freed` {page: library}; the library pane over the parameter pane ("Ready to audition on this NAM block."); X closed it |
| Left as found | Unbound > Workbench, then quit | settings.json `workbench` true again |

**Floor run s50 (2026-12-11 09:06–09:08; check s46-1, the owner agreed to load one capture).** The owner's Floor runs
the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the
Floor (3); launched traced (`run-s50.log`); no "No device connected"; slots 11–29 free. 01B, its NAM A2 Lite block on
IR slot 3, selected. Classic, NAM tab → ALL CAPTURES. Nothing auditioned, nothing saved.

| Step | What was done | Result |
|---|---|---|
| Load on Floor | AmpgSVTClassic_SweetSpot_FullRig (amp, from a file) → Load on Floor | **Pass**: "Loaded into User IR 11; verifying capture content. Preset remains unsaved."; `librarySlotEvidenceResult` accepted 11; inventory `verified` 11 slots; the NAM list's row 11; the button became Use on Floor. **Kept on the Floor (agreed): User IR 11 = AmpgSVTClassic** |
| Undo of the load's block change | Edit > Undo Set Parameter | **Pass**: the block on slot 3 again (the list's row 3); Nothing to Undo |
| s46-1 Use (the 4-1 regression) | Use on Floor, same row | **Pass**: "Using the verified capture in User IR 11. Preset remains unsaved."; `navigation-target` slot 11, model HD2_AmpNAMLite, `typedCheck` agrees (no model switch); not refused as before 4-6; one Undo step |
| Undo | Edit > Undo Set Parameter | **Pass**: Nothing to Undo / Redo Set Parameter; `navigation-target` slot 3 again; row 3 shown |
| Left as found | X; Unbound > Workbench; quit | no save prompt; HX Edit closed |

- Still waiting: a version put on the NAM Pedal block (model switch, knobs kept, one Undo): the library has no
  versions yet (4-3's Light run went to scratch).

**Two known gaps, scope (2026-12-11, the owner chose them; Mac-only files).**
- *Level presets… with Level off.* *Code* (Windows): the HX Unbound button and its menu exist only with navigation
  (`start-hx-edit-nam.pyw` 355–370: `level=bool(navigation)`, the `DspMeter` with `on_choice` made in the same
  branch), so whenever Windows shows "Level presets…" (`NamLibrary.cs` 1402) Level is on. *Code* (Mac): the Unbound
  menu is the way to the layouts and is made at install (`pane_macos.js` 79), before the launcher knows; with Level off
  (`HX_EDIT_NO_LEVEL=1`, or a launch without the library) the item does nothing (`workbench_macos.menu('level')`).
  **Way**: the item starts hidden (`hidden: ['level']` with the items); the launcher's `unboundMenu` message carries
  `hidden` beside `checked` (`MacLayouts._checked`: `['level']` unless `preview.level`), and is sent again when the
  preview is attached. The host (`pane_host_macos.m` `hx_unbound_menu`) hides exactly the items named in `hidden`
  (`NSMenuItem.hidden`); a message without `hidden` leaves them as they are.
- *The resize cursor along the hidden sidebar edge.* *Code*: `nam_view.js` 1004 sets the resize cursor
  (`ui.showResizeCursor`, Mac `hx_ui_resize_cursor`) on a mouse move within the grip of HX Edit's sidebar edge, and
  again as it leaves the event (`onLeave`, `this.cursor`). Since d9831a1 the user's own presses over a pane never
  reach the hooks, but moves still do (the hooks learn the window from them), so a move over the Workbench on that
  line sets the resize cursor until the web view sets its own. On Windows the pane is a window of its own and those
  moves never reach HX Edit's hooks. **Way** (`window_host_macos.m`): the host notes whether the user's latest pointer
  event (move, press, release, drag; never one we posted) landed on one of our panes (the same hit test as `OnPane`),
  and `hx_ui_resize_cursor` does nothing while it did. Moves still reach the hooks as before.
- Tests first: the menu (`test_mac_workbench_launcher.py`: the item made hidden; the host gets `hidden`), the launcher
  (`test_mac_workbench_levels.py`: `hidden` follows Level, sent at attach), the host (`pane_host_probe.m` or its
  test: `hidden` hides and shows), the cursor (`window_host_probe.m`: a user move over a pane, then
  `hx_ui_resize_cursor`, leaves the cursor; off the pane it sets it).
- **Record**: done as scoped (Mac-only: `pane_host_macos.m`, `pane_macos.js`, `workbench_macos.py`,
  `window_host_macos.m`). The tests above failed first, for the reason named, then passed. Pinned tests that checked
  `unboundMenu` {checked} alone now carry `hidden` (`test_workbench_macos.py`: no preview, so `['level']`). Built;
  full suite 1873 passed. *Not checked on the Floor*: the menu without Level (`HX_EDIT_NO_LEVEL=1`) and with it, and a
  move along the sidebar edge under the Workbench (no resize cursor) and off it (the edge still resizes HX Edit's
  sidebar in Classic). Neither edits anything on the Floor.

**Floor run s51 (2026-12-11 09:22–09:26; the two known gaps, 2c503ee).** The owner's Floor runs the third-party NAM
Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3) before each of
two traced launches (`run-s51a.log` with `HX_EDIT_NO_LEVEL=1`, `run-s51b.log` without); no "No device connected"; the
inventory `verified` 11 slots each time. 01B, its NAM A2 Lite block on IR slot 3. Nothing edited, measured, auditioned,
sent or saved. The cursor was read with a scratch tool outside the app (`NSCursor.currentSystemCursor` every 20 ms,
with the pointer's place), since screenshots do not show it; the pointer moved by full-screen control, 2 frame units
(about 2.5 points) at a time, 0.4 s apart.

| Check | What was done | Result |
|---|---|---|
| Level off | `HX_EDIT_NO_LEVEL=1`; Unbound menu listed | **Pass**: Workbench, Focus Mode, Classic only; the Workbench rail has no Levels button |
| Level on | plain launch; Unbound menu listed | **Pass**: Workbench, Focus Mode, Classic, Level presets…; the rail's Levels button back |
| Classic, sidebar edge | moves at screen y 462 from x 222 to 249 | **Pass** (the edge still works): the resize cursor (30×24, hot spot 15,12) at x 229–237, the arrow either side |
| Workbench over the edge | the same moves, then x 233 at y 739 and 235 | **Pass**: the arrow at every point |
| Edit menu, left as found | after the checks; Unbound > Workbench, quit | Nothing to Undo / Nothing to Redo; settings.json `workbench` true; HX Edit closed |

- *Not done*: a sidebar drag in Classic (it would change the kept sidebar width); the hover shows the edge is still
  found there, and the press path is the one s49 checked.

**Floor run s52 (2026-12-11 12:12–12:21; Level: s44-1, a scan, Apply and Undo on 01B; the owner agreed to each).**
The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock
3.80. `ioreg` saw the Floor (3). Launched the way a player does, through LaunchServices (`open -n --env
HX_UNBOUND_MAC_TRACE=1 "src/build/HX Edit NAM.app" --args --lt-nam`), so the app, not a terminal, is the one macOS
asks for the microphone; the trace went to `~/Library/Logs/HX Edit Unbound/launcher.log` (copied to
`src/build/mac-trace/run-s52.log.launcher`). No "No device connected"; inventory `verified` 11. 01B (Worship - Guitar,
"Manual Preset"), its NAM A2 Lite block on IR slot 3. Nothing saved; nothing written to the Floor's storage.

| Step | What was done | Result |
|---|---|---|
| Levels view | Workbench rail Levels, Full view | Shown; "What plays through them" offers "No guitar recorded yet" (disabled) and NAM input file (found) |
| Record my guitar | — | **Not run** (finding 1): the button is hidden |
| A hardware change, 12:13:04 | (the owner, at the pedal) | The NAM block went to IR slot 1, the preset marked changed ("Undo All Hardware Changes"). With the owner's agreement: Edit > Undo All Hardware Changes; slot 3 again (`navigation-target` slot 3), Nothing to Undo, no changed mark |
| Scan | This preset, snapshots 1 to 4, NAM input file | **Pass**: measured −24.0 / −17.5 / −17.4 / −17.5 LUFS; target −17.5; "Apply 1 change" (+6.5 dB on snapshot 1). After it the input (Multi) and output (Path 2A) as before, snapshot 1 current (s44-1's prepare / restore) |
| Microphone prompt | the first recording by the app | **Not seen**: the measurer recorded without an error; whether macOS asked, and whom it named, the owner was asked (no answer yet) |
| Apply | Apply 1 change | **Pass**: "Applied to this preset. Not saved: save it in HX Edit to keep it, or Undo."; snapshot 1 −17.5; Edit menu Undo Set Parameter |
| Level's Undo | Undo last Apply (001) | **Pass**: "Undone: 1 preset(s) are back as they were."; snapshot 1 −24.0 again |
| HX Edit's history | Edit > Undo, one step at a time (12 steps) | Nothing to Undo; but snapshot 1 then showed Minotaur, Teemah! and Vintage Digital **on** (off before the scan), no changed mark (finding 3) |
| Reload 01B | the presets panel's 001 (the current preset); a Program Change 1 (`midi_macos.load_preset`) | Neither reloaded (Redo still there, nothing in the trace). The owner reloaded 01B on the pedal: snapshot 1 as before (those three off) |
| Left as found | quit | settings.json `workbench` true; HX Edit closed, no save prompt |

- **Finding 1** (*code*, shared): with NAM's input file found and no guitar recorded, `levelSignal()` (`workbench.html`
  4203–4208; `library_card.html` 1007) picks `'nam'`, and "Record my guitar…" is hidden whenever the signal is `'nam'`
  (`workbench.html` 4353, `library_card.html` 1031). "No guitar recorded yet" is a disabled option, so the first
  recording cannot be started from either page. Shared files: the owner decides.
- **Finding 2** (*observation*): the scan left 11 undo steps (`undo-at` 1 → 11; the menu said "Undo All Hardware
  Changes" or "Undo Set Parameter"), Apply one more, Level's Undo one more (it writes the old values back rather than
  stepping back). Whether Windows leaves the same: not checked.
- **Finding 3** (*observation*): stepping HX Edit's own Undo back through the scan's steps reached "Nothing to Undo"
  with snapshot 1's three blocks on. *Hypothesis*: the scan's snapshot recalls are in that history, and undoing them
  one by one writes snapshot values into the current one; Level's own restore (levelRestore, `_home`) had already put
  01B back, and the extra undos were not needed. Not checked further. The Edit menu after Level's Undo is not the
  measure of "put back" for a scan.
- *Observation*: clicking the current preset in the Workbench's presets panel does not reload it, and a Program Change
  to the current preset changed nothing in HX Edit.

**Fix after s52, scope (2026-12-11; shared `workbench.html`, the owner agreed).** Record my guitar on the Workbench.
- *Code*: the Classic pane (`library_card.html` 1015–1031) offers "Record a new guitar…" (`'new'`) in its test-signal
  list, so a first recording can start there whatever the signal; its button is hidden on `'nam'` too. The Workbench
  page (`workbench.html` 4346–4354) has no such entry and hides its button on `'nam'`, which `levelSignal()` picks
  when NAM's input file is found and no guitar is recorded: no way to record. So finding 1 of s52 is the Workbench's
  alone (the pane was not looked at on the Floor; its code has the entry).
- **Way**: the Workbench's list gains the pane's last entry, "Record a new guitar…" (`'new'`); choosing it starts
  `levelRecord('')` and keeps the signal as it was (the list shows the current one again). The button stays as it is.
  Windows runs the same page: its behaviour changes the same way (a shared file: own commit, the untouched manifest,
  cherry-picked onto `mac-groundwork`).
- Test (`test_workbench.py`, node): the page's level panel drawn with NAM's file and no guitar lists the entry, and
  choosing it asks `levels` {do: levelGuitar}.
- **Record**: done as scoped. The test runs the page's own test-signal lines (cut from `workbench.html`) in node with
  stand-ins: it lists the entry, choosing it records (`levelRecord('')`) and shows the signal again, choosing the file
  saves it. Failed first (no entry), then passed. Shared commit `040685e` (manifest updated), cherry-picked onto
  `mac-groundwork` without the manifest (`test_workbench.py` 98 passed there). Built; full suite 1874 passed. *Not
  checked on the Floor*: recording a guitar from the Workbench (needs the owner playing).

**Floor run s53 (2026-12-11 12:35–12:43; Record my guitar from the Workbench (040685e) and a scan with it; the owner
agreed and played).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal
7.5%), not stock 3.80. `ioreg` saw the Floor (3). Launched through LaunchServices as in s52 (trace in
`launcher.log`, copied to `src/build/mac-trace/run-s53.log.launcher`); no "No device connected"; inventory `verified`
11. 01B as before s52 (snapshot 1: Minotaur, Teemah!, Vintage Digital off), Nothing to Undo at the start. Nothing
applied or saved.

| Step | What was done | Result |
|---|---|---|
| The list's new entry | Levels full view, "What plays through them" | **Pass**: No guitar recorded yet (disabled), NAM input file, Record a new guitar…; choosing the last opened the recording dialog, the list still on NAM input file |
| First take | Record (the dialog had waited about two minutes) | **Not kept**: a scan of 01B (snapshots 1–4, NAM input file) ran from 12:38:51 instead, then ended "Cancelled. 1 sound(s) measured; nothing was changed." The owner says the take did not go right; what started the scan is not known (no Level step is traced). No guitar was kept |
| Second take | the entry again; Record at once (the owner named it "Strat Neck") | **Pass**: "Recorded "Strat Neck"… (it peaks at −17.2 dBFS). It stays on this PC."; the list shows it with Record again… and Delete; `level-guitars.json` holds it, one take file |
| Scan with the take | This preset, 1 to 4, Strat Neck | **Pass** (path): "Measured 3 different sound(s) in 1 preset(s)…"; snapshots 1, 3 and 2 + 4 (alike) all −28.1 LUFS, on target; nothing to Apply |
| After | back to the chain | snapshot 1 current, its blocks as before, input Multi, output Path 2A; the scans' steps left in HX Edit's history (Undo Set Parameter, the changed mark), not stepped back (s52 finding 3) |
| Microphone prompt | both recordings | not seen from here; the owner was asked in s52 (no answer yet) |
| Left as found | quit | settings.json `workbench` true; HX Edit closed, no save prompt |

- *Observation*: with NAM's input file (s52) snapshot 1 measured 6.5 dB under 2–4; with this take all measured the
  same, −28.1. Snapshot 1 bypasses the drives and the delay, so a match is not what one expects. *Hypothesis*: the take
  is quiet in the two seconds Level keeps (playing softly, or the loudest two seconds not chosen), so every snapshot
  reads near the floor of the chain. Not checked: the take could be played back or its two seconds read offline.
- **The take, analysed offline (after s53; a scratch script over the saved file and `nam_level_measure.loudness`).**
  *Code*: `guitar_level` records 10 s, keeps the whole take's peak (−17.2 dBFS, the number Level shows), and writes only
  two seconds of it, `typical_take`: among the 2 s windows with playing all through, the one at the median level (not
  the loudest strum). A scan plays those two seconds as recorded (`peak` None). *Observation*, the kept file: 2.00 s,
  peak −29.1 dBFS, RMS −39.8 dBFS, −40.2 LUFS, crest 10.7 dB; every 100 ms between −38 and −43 dBFS (steady playing,
  no gap); 92% of its energy at 150 Hz–1 kHz, none under 150 Hz, no mains hum. What s52 played, NAM's file from 64 s
  at the default −14 dBFS peak (no guitar then): peak −14.0, −30.2 LUFS. So the scan with the take fed the Floor about
  10 dB (LUFS) or 15 dB (peak) less than s52's. It is guitar playing, only soft in the part kept.
- *Hypothesis, not checked*: with that much less in, what comes out of 01B reads the same in every snapshot (−28.1)
  because something in the chain levels it, e.g. a gate on the input block or the amp's compression, rather than the
  snapshots' own differences. s52's hotter signal showed 6.5 dB between snapshot 1 and the others. The measurer keeps
  no recording of the Floor's output, so this cannot be told offline; a scan at a hotter take (playing harder, or
  "Record again…") would show whether snapshot 1 separates again.
- *Closed (the owner, later)*: the owner pressed Scan during the first take, having not read the dialog's
  instructions through; nothing started on its own. The owner also confirmed that macOS asked for the microphone
  during the recordings (which app the prompt named was not said). FLOOR-SETUP's microphone step now says macOS asks
  the first time.

**Floor run s54 (2026-12-11 12:44–12:50; Record again, the owner playing harder, then a scan; the owner agreed).** The
owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80.
`ioreg` saw the Floor (3); launched through LaunchServices (`run-s54.log.launcher`); no "No device connected";
inventory `verified` 11. 01B clean at the start (snapshot 1 as before, Nothing to Undo). Nothing applied or saved.

| Step | What was done | Result |
|---|---|---|
| Record again… | the button (a plain click in the background), name kept "Strat Neck", Record pressed at once | **Pass**: "Getting ready…", then "Recorded "Strat Neck"… (it peaks at −14.7 dBFS)"; the old take replaced (one file) |
| Scan | This preset, 1 to 4, Strat Neck | **Pass** (path): "Measured 1 different sound(s)…"; snapshots 1–4 alike, −28.7 LUFS, on target; nothing to Apply |
| After | back to the chain | snapshot 1 current, its blocks as before; the scan's steps left in HX Edit's history, not stepped back |
| Left as found | quit | settings.json `workbench` true; HX Edit closed, no save prompt |

- *Observation* (offline, the new kept file): peak −28.3 dBFS, −40.8 LUFS, every 100 ms −38 to −42 dBFS: no hotter
  than s53's (−40.2 LUFS) though the whole take peaked 2.5 dB higher. Its strongest partials are 294, 392, 440/444
  and 494 Hz, changing every quarter second, nothing under 150 Hz: single notes (D, G, A, B), not strums. Level's
  `typical_take` keeps the median-loud two seconds, which here are a single-note passage; the strums are the peaks.
- *Observation*: the output followed the input: −0.6 dB in (−40.2 → −40.8 LUFS), −0.6 dB out (−28.1 → −28.7), the
  same in every snapshot. So nothing in the chain levelled it (s53's gate / compression hypothesis does not fit),
  yet at this input the four snapshots read alike, where s52's 10 dB hotter signal put snapshot 1 6.5 dB under the
  others. *Hypothesis, not checked*: at this level the snapshots' differences (drives on, a delay) do not change the
  loudness; or the recall has not taken effect when the take, which is short, is measured. A check would need a hot
  take (strums all through the ten seconds), or NAM's file again for comparison in the same run.

**Floor run s55 (2026-12-11 12:50–12:58; a strummed take and NAM's file, each a scan of 01B snapshots 1–4, in one
run; the owner agreed).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM
Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3); launched through LaunchServices (`run-s55.log.launcher`); no
"No device connected"; inventory `verified` 11. 01B clean at the start (Nothing to Undo). Nothing applied or saved.
Full-screen control for the signal list (a web `<select>`; the owner approved it).

| Step | What was done | Result |
|---|---|---|
| Record again… | "Strat Neck", the owner strumming full chords for the ten seconds | **Pass**: peaks at −21.3 dBFS; kept two seconds −36.5 LUFS, peak −21.3, 18% at 80–150 Hz (strums, low strings), 4 dB hotter than s54's |
| Scan, the take | This preset, 1 to 4 | snapshots 1–4 alike, **−26.1 LUFS**; nothing to Apply |
| Scan, NAM's file | the signal list → NAM input file, Scan again | snapshots 1–4 alike, **−27.3 LUFS**; nothing to Apply |
| After | back to the chain | snapshot 1 current, its blocks as before; the scans' steps left in HX Edit's history |
| Left as found | quit | settings.json `workbench` true; HX Edit closed. *Not put back*: Levels' signal is left at "NAM input file" (the click back to Strat Neck missed; a preference only) |

- *Observation*: the signal is not why the snapshots read alike: NAM's file, which separated snapshot 1 by 6.5 dB in
  s52, reads alike too. It plays at the last guitar's peak (`nam_level_flow` 358: −21.3 here, s52 had no guitar so
  −14.0), 7.3 dB less than s52; the output is 9.8 dB under s52's snapshots 2–4 (−17.5).
- *Observation*: during s54's scan the header showed SNAPSHOT 3 when the status said "SNAPSHOT 3 (3 of 4)", so the
  recall (`levelRecall`, `_land` waits for HX Edit's `levelState` snapshot) reaches HX Edit. Whether the Floor's
  blocks follow was not seen.
- *Hypothesis, not checked*: in s52 snapshot 1 differed because of the Floor's state then (the owner's hardware IR
  slot change at 12:13 and its undo, then the hand undos and the reload): s52's −24.0 vs −17.5 may not be the
  snapshots' own difference. Or the drives' bypass changes do not reach the Floor during a scan now. A check: switch
  snapshots by hand while the scan's test signal plays (Hear), or read the blocks' bypass per snapshot on screen.
- *Owner's answer (after s55)*: on the pedal, snapshots 2–4 sound no louder than snapshot 1. So the alike readings
  of s53–s55 are right, and s52's 6.5 dB on snapshot 1 came from the Floor's state during s52 (the hardware IR slot
  change, its undo, then the hand undos before the reload), not from the preset. Closed: Level measures 01B
  correctly with a recorded take and with NAM's file.

### 5. Packaging (2–3 days)
- `HX Edit Unbound.app` built from the owner's own HX Edit (never distributed), ad-hoc signed; `setup.sh` / `start.sh`
  with the same checks as `setup.ps1`; Gatekeeper and quarantine steps in the setup doc; README's firmware table gains
  a macOS column.

**Phase 5, record so far (2026-12-11, overnight; Mac-only files).** `setup.sh` and `start.sh` at the repository's
root, the Mac's `setup.ps1` / `start.ps1`. *Code* (`setup.ps1`): it checks the OS, HX Edit 3.82 by digest, Python,
Git, puts the converter next to the folder, makes `.venv`, offers the art pack, asks once for the TONE3000 key. The
Mac app carries its own Python and fetches the converter itself (`build-macos.py`), so `setup.sh` checks Apple
Silicon, the Xcode Command Line Tools, HX Edit 3.82 (the build's own digest, read from `prepare_editor_macos.py`),
Python 3.10+, Git and uv; builds the app; and saves the key readable by the user only (mode 600, never shown).
`--check` stops before the build. `start.sh` opens the built app (`--dry-run` starts nothing) and refuses while HX
Edit is open. Tests: `tests/test_mac_setup.py` (`--check` on this Mac, a fake HX Edit refused, the key written into a
temporary HOME only). Not done, waiting for the owner: the setup doc's Gatekeeper and quarantine steps and README's
macOS column (`README.md`, `docs/FLOOR-SETUP.md` are upstream documents); the art pack on the Mac; hx-unbound-floor
(4-8).

**Floor run s56 (2026-12-11 13:27–13:32; a Pedal version on the NAM Pedal block, s46-1's last part; the owner
agreed to each step, the TONE3000 audition included).** The owner's Floor runs the third-party NAM Lite build from
3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3); launched through
LaunchServices (`run-s56.log.launcher`); no "No device connected"; inventory `verified` 11; `floorFirmware` pedal
true. 01B clean at the start (snapshot 4 current, the owner's switch on the pedal; Nothing to Undo). Nothing saved.

| Step | What was done | Result |
|---|---|---|
| A pedal capture | TONE3000 (Workbench), Pedal filter, Ibanez TS9 Tube Screamer (Mad Hatter Amp Lab), Select Tone | **Pass**: previewed "Ibanez-TS9-D3-T5-L5" on IR slot 3's block (User IR 128); Keep on this PC: "Saved to your NAM library on this PC. Nothing changed on the Floor."; Stop: "Preview ended" |
| Pedal version | Library, the TS9, Make a lighter version… → Pedal version | **Pass**: about 40 s, step n of 400; "Pedal version ready, but it may sound different…"; 10% of a DSP instead of 43%; catalog `versions.pedal` error 0.033 (`nam_pedal 98d34354d5ec`) |
| Put on block | the Pedal row's Put on block | **Pass**: `versionRound` filled slot 12, `version-model` HD2_AmpNAMLite → HD2_AmpNAMPedal; "The Pedal version plays in User IR 12 on a NAM Pedal block. Preset remains unsaved."; the block NAM Pedal, IR slot 12, knobs as before (5.0), DSP 1 92% → 59% |
| Undo | Edit › Undo (one step, "Move Item") | **Pass**: the block back to IR slot 3, NAM A2 Lite, DSP 1 92%, no changed mark: the switch was **one** Undo step (the knobs equal, no second step) |
| Left | quit | settings.json `workbench` true; HX Edit closed. Left on purpose: the TS9 and its Pedal version in this Mac's library; the version in **User IR 12** on the Floor (the owner's to keep or clear); Edit still listed an older "Set Parameter" step from the preview, not stepped back (the screen showed 01B as before, s52's lesson) |

- s46-1 is complete on the Mac: an original (s50) and a Pedal version with the model switch (s56).
- *Observation*: the Pedal fit's error 3.3% sits between upstream's overdrive range (0.4–1.7%) and its fuzz (6%):
  "may sound different" is fair. Not heard: Hear of the version was not part of the agreed steps.

**Floor runs s57 and s58 (2026-12-11 13:32–13:37; Hear, slice 4-3's last check; the owner agreed to play out loud
on the Mac's speakers).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM
Pedal 7.5%), not stock 3.80; the Floor is not used by Hear (connected, `ioreg` 3, inventory `verified` 12). Default
output: MacBook Pro Speakers (`audio_macos.default_output()`), so the Floor refusal does not apply. Nothing on the
Floor or in 01B changed (Edit: Nothing to Undo before and after).

| Step | What was done | Result |
|---|---|---|
| s57 Hear, original | Library, the TS9, Original's Hear | **Fail**: "Listen failed: …/train-venv/bin/python: can't open file '…/HX Edit NAM.app/Contents/Resources/nam_ab_render.py' [Errno 2]"; nothing played. Quit |
| Fix | `build-macos.py` ENTRY_MODULES gains `nam_ab_render.py` | *Cause* (code): `nam_ab.RENDERER` is run by path (`Path(__file__).with_name`), never imported, so `local_imports` left it out (as it would have `nam_level_measure_macos.py`, which is listed for that reason). Test first, `test_mac_training` `test_every_script_a_bundled_module_starts_by_path_is_bundled` (failed on `['nam_ab_render.py']`); build exit 0, signed; offline: the app's renderer in the training Python rendered the pair from Strat Neck in 3 s, matched at −18 LUFS, the Pedal 0.8 dB quieter before matching; full suite 1876 passed (`37100df`) |
| s58 Hear, original | Original's Hear | **Pass**: "Playing the original on this PC (Strat Neck) through MacBook Pro Speakers."; the button became Stop |
| s58 Hear, Pedal | the Pedal row's Hear | **Pass**: "Playing the Pedal version on this PC (Strat Neck) through MacBook Pro Speakers." |
| Heard | the owner | both clips heard on the speakers (the owner, after the run) |
| Left | quit | settings.json `workbench` true; HX Edit closed |

**4-8's two missing things (2026-12-11, the owner asked to get them).**
- *hx-unbound-floor checkout*: `git clone --depth 1 https://github.com/Suddl3/hx-unbound-floor.git` into
  `../hx-unbound-floor` (beside this folder, where `setup.ps1` puts it and `floor_send.tools_root` looks), at
  `9a20bfc` (main, "Merge pull request #66"). `helix-floor/floor/store_input.py` `CONTRACT = 2` (this editor's
  `TOOLS_CONTRACT`); `helix-floor/floor/auto/floor_look.py` present. Read only; nothing built or run.
- *The firmware's .live.json*: found by Spotlight, not in `~/Downloads` itself but in
  `~/Downloads/Helix/NAM Firmware/HX Unbound Floor/Helix_Floor_v3.80.0_UNBOUND_SPMN.hxf.live.json` (2026-11-28,
  175 bytes; keys `mirror`, `fm_ptr`, `meter`, `dm_imgs`, `dm_cfg`, `hxf_md5`). Its `hxf_md5`
  (`build_floor2.py` 104: the MD5 of the built .hxf) equals the MD5 of the `.hxf` beside it. So it is that build's
  Developer file. The owner confirmed (2026-12-11) that this build, UNBOUND_SPMN, is the one on the Floor. `floor_send.live_json`
  looks only at the top of `~/Downloads` (`glob('*.live.json')`), so as things are it would not find this one: it
  needs settings `floorLiveJson`, `HX_LIVE_JSON`, or a copy at the top of Downloads (or `floor/auto/live.json` in the
  checkout, for the tools run by hand). Stock 3.80.0 `.hxf` (the tools' unpack needs it):
  `~/Downloads/Helix/Line 6 Firmware/Helix_Floor_v3.80.0_0x7d01f5efb.hxf`.

**Slice 4-8a, scope (2026-12-11, the owner chose it; reads only).**
- *Code* (Windows): the `.pyw` reads the Floor (`floor_send.read_floor` → `floor_look.py status --record … --json`,
  capped at `FLOOR_READ_CAP` 6 s) on a thread before HX Edit takes the USB link (`floor_start_work`, joined before
  `run_editor`), applies a waiting look (`apply_look`), and after HX Edit quits applies again and reads again (20 s).
  The reading is kept in `floor-seen.json`; with no `floor-sent.json`, one is rebuilt from the Floor's manifest
  (`adopt_floor_record`). Art packs (`floor_packs.js`, in the Workbench and Focus) shows `FloorActions.state()` =
  `packs_state` (files only: the library, `floor-seen.json`, `floor-sent.json`, the art folders, `readiness`).
  "Check the Floor again" is `hand_over('check')`: the send window, HX Edit closed and relaunched (4-8b's machinery).
  `can_read` needs only the tools and `import usb, libusb_package`; status needs no `.live.json` (hx-unbound-floor #47).
- *Code* (hx-unbound-floor at 9a20bfc, read only): `floor_look.py status` imports `floor_emmc_art` → `floor_peek` →
  `floor_mirror`, which imports **numpy** at the top; `hx_ctl` needs **msgpack**; every USB tool imports
  `usb_backend`, which loads `libusb_package.find_library` when it can and otherwise leaves pyusb to find libusb on
  its own (none on a Mac without Homebrew's).
- *Code* (Mac): the app's Python has frida, msgpack, pyusb (no numpy, no libusb_package); the launcher already opens
  the Floor before HX Edit starts with HX Edit's own `libusb-1.0.0.dylib` (`editor_libusb`, 4-1b). In the app
  `floor_send.ROOT` is `Contents`, so `tools_root`'s `../hx-unbound-floor` is not the checkout beside the repository.
  HX Edit's `Helix.sym` is at `HX Edit.app/Contents/Resources/Helix.sym`: no `res` folder, so `hx_edit_res()` (Windows
  places, `base/res/Helix.sym`) finds nothing on the Mac.
- **Mac way** (Mac-only unless said):
  1. The app finds the tools: the build records the checkout beside the repository (`../hx-unbound-floor`, as
     `setup.ps1` puts it; `setup.sh` gains the same shallow clone) in the app, and the launcher sets
     `HX_UNBOUND_FLOOR` (one of `tools_root`'s own ways) when the folder has `floor_look.py`.
  2. libusb: a small `libusb_package` module of the Mac's own in the app (`find_library` → HX Edit's libusb), put on
     `PYTHONPATH` for the tool and on `sys.path` for `can_read`: hx-unbound-floor's `usb_backend` then loads HX Edit's
     libusb as it loads the package's on Windows. Nothing in hx-unbound-floor changes.
  3. numpy in the app's Python (`build-macos.py`'s pip line, pinned; a wheel, about 20 MB).
  4. The start-up read and the read after HX Edit quits, in the Mac launcher, as the `.pyw`'s (`read_floor` with the
     same caps, traced as `floorLook` `read`); no look apply (4-8b).
  5. Art packs' state in the Workbench: the page's `floor` request (now QUIET) answered with `FloorActions.state()`;
     its Send / Apply / Check stay "not on the Mac yet" (4-8b).
  6. **Shared** (asked first): `floor_send.hx_edit_res()` also finds a Mac HX Edit (`Contents/Resources/Helix.sym`,
     the Resources folder as `res`), or else Art packs lists "Line 6 HX Edit 3.82" as missing on every Mac. Without
     it, 1–5 still read; only that line is wrong.
- *Hypothesis, not checked*: `floor_look.py status` runs on macOS with HX Edit's libusb once numpy is there (the
  tools are written for Windows; nothing seen in the read files is Windows-only). First experiment, asked first:
  the tool's status run by hand with HX Edit closed (a read: the 0x4f identify query, then the eMMC manifest).
- Floor check (asked first): launch, the start-up read traced; Art packs' rows in the Workbench; quit and the closing
  read traced. Nothing written to the Floor.

**Slice 4-8a, first experiment (2026-12-11 13:42, the owner agreed: one status read, HX Edit closed).** `ioreg` saw
the Floor (3). The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%),
not stock 3.80. `floor_look.py status --record <scratch>/floor-sent.json --full --json` from hx-unbound-floor 9a20bfc in a
scratch Python 3.13 with numpy 2.5.5, msgpack and pyusb 1.3.1, and a `libusb_package` stand-in naming HX Edit's
`Contents/MacOS/libusb-1.0.0.dylib` on `PYTHONPATH`: exit 0 in about 6 s, one line: `"no picture store"`, via `emmc`,
`manifest_state` none, `verified` true; firmware `answers` true, `identify` false, `feat` pair / mirror / meter /
focus / art / clk, `artPacks` true. **Hypothesis confirmed**: the tools read the Floor on macOS with HX Edit's libusb;
nothing on the Floor yet (no Send to Floor was ever made from this Mac or, by the store, from Windows). Nothing written.

**Slice 4-8a, done (code).** Shared, asked first: `floor_send.hx_edit_res()` finds a Mac HX Edit's
`Contents/Resources` (the app's copy, `HX_EDIT_SOURCE`, `/Applications/Line6`); the two tests that run the Floor tools
give them `HX_EDIT_RES` from it (art_map's default is the Windows path; a checkout beside the repository now runs them
on the Mac). Mac-only: `floor_tools_macos.py` (`prepare`: the build's `floor-tools.txt` as `HX_UNBOUND_FLOOR` unless one
is chosen, `HX_UNBOUND_LIBUSB`, the stand-in `libusb_macos/libusb_package.py` first on `PYTHONPATH` and `sys.path`;
`read` / `start_read` / `read_after_close`, traced `floorLook` `read` as the `.pyw`); the launcher prepares before the
firmware question, reads beside the copy and joins before the profile scan, reads again 1.5 s after HX Edit closes
(20 s cap); `workbench_macos` answers Art packs' `refresh` with `FloorActions.state()` (files only) and says "not on the
Mac yet" for send / apply / check / art downloads / Show gear as / restarted (4-8b); the build adds numpy 2.5.5, the
stand-in and `floor-tools.txt`; `setup.sh` gets the Floor tools beside the repository as `setup.ps1` does. Tests:
`tests/test_mac_floor_look.py` (18). Built app: `can_read` true, `hx_edit_res` the copy's Resources, the stand-in
names the copy's libusb. Full suite 1906 passed. Floor check: asked first.

**Floor run s59 (2026-12-11 13:55–13:56; 4-8a's check, the owner agreed: reads only).** The owner's Floor runs the
third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3);
launched traced (`HX_UNBOUND_MAC_TRACE=1`, `--lt-nam`) from 8cf490b's build.

| Check | What was done | Result |
|---|---|---|
| Start-up read | launch | **Pass**: `floorFirmware` at 13:55:14 (0.06 s), `floorLook` `read` ok true at 13:55:27 (beside the copy), then the profile scan found 12 (`startup` profiles 12, scanFailed false): the read left the USB link free. `NAM Library/floor-seen.json`: ok, via emmc, store false, manifest none, verified, artPacks true; no `floor-sent.json` made (no manifest to rebuild it from) |
| Art packs | Floor look on the rail, its Art packs tab | **Pass**: the chip "Floor is behind"; the table "On your Floor: read from the Floor today at 13:55", every pack "Not on the Floor"; on this PC: 3D renders and 25 scenes built in, the real-gear packs and the capture art not downloaded; no "not on the Mac" notice for the page's own `refresh`, no `packs-state-failed` |
| Closing read | Floor look's Close, then HX Edit › Quit HX Edit | **Pass**: `floor_look.py status` ran in the app's Python after HX Edit closed; `floorLook` `read` ok true at 13:56:19; the launcher ended |
| Left as found | Edit menu, settings | Nothing to Undo; settings.json `workbench` true; nothing written to the Floor |

**Slice 4-8b, scope (2026-12-11, the owner chose it: Floor look's writes).**
- *Code* (Windows): Art packs' `floor` asks go to `floor_send.FloorActions`: `hand_over('send' | 'apply' | 'check')`
  writes the store file (`start_window`: `write_store`, with the models folder for a send) and starts
  `floor_send_window.pyw` (tkinter) with `--store`, `--record`, `--relaunch` (the launcher's command line) and
  `--apply` / `--check`; `HANDED_OVER` is set and, 1.5 s later, `close_hx_edit` posts WM_CLOSE to HX Edit's window (HX
  Edit asks about unsaved changes itself). The window waits up to 180 s for the USB link (`busy` errors), runs
  `floor_look.py send | look | status`, keeps the record (`note_send`, `note_look`, `mark_applied`, `keep_reading`),
  asks for the `.live.json` with a file dialog when none is found (saves `floorLiveJson`), keeps Windows awake
  (`SetThreadExecutionState`), offers Cancel / Resume, and opens HX Edit Unbound again. The `.pyw` also applies a
  waiting look change (`apply_look`, 60 s) after its start-up read and at close (unless `HANDED_OVER`). `artGet` /
  `artStop` download the real-gear packs (247 / 246 MB) or the capture art (36 MB) on a thread with progress posted to
  the page; `use` (Show gear as) saves `showGearAs` / `realNames`, which HX Edit's copy shows from its next start;
  `restarted` clears the "Restart your Floor" note (`floor_restarted`). Floor look's own `look` changes save
  `floorLook` settings (`changed_look`, then `show_look` and Art packs again); `lookSave` writes the file for the
  Floor's picture tool (`floor_store.write_for`).
- *Code* (Mac): the app's Python has tkinter (Tk 8.6, in uv's CPython: `runtime/lib/tk8.6`), so
  `floor_send_window.pyw` can run as it is: its Windows calls are guarded (`ctypes.windll` caught, `getattr(subprocess,
  'DETACHED_PROCESS', 0)`, `pythonw.exe` falls back to `sys.executable`). `relaunch_command()` would start the
  launcher script without the app (no `macos-launcher.m`, no bundle): the Mac passes its own (`/usr/bin/open -n <the
  app> --args --lt-nam`). `close_hx_edit()` returns False off Windows: the Mac closes HX Edit itself, through the
  script (`NSApplication terminate:` on the main thread, as HX Edit's own Quit: it asks about unsaved changes; no
  Apple Events, so no Automation prompt). The Mac's HX Edit copy shows HX Edit's own names and pictures only
  (`realNames` false, workbench_macos 331; Windows patches the copy's `res` at launch): `use` stays "not on the Mac".
- **Split** (each with its own Floor check, asked first):
  - **4-8b1, nothing written to the Floor**: `look` (Floor look's choices, settings only) and `lookSave` (a file in
    the library folder); `artGet` / `artStop` (downloads into the data folder, progress on the page); `restarted`.
  - **4-8b2, the Floor written**: `check` (a reading in the send window), `apply` (the look, seconds), `send` (every
    picture, about 40 min); the start-up and closing `apply_look`; the launcher skips its closing read and apply when
    `HANDED_OVER`; the build bundles `floor_send_window.pyw`; keeping the Mac awake during a send
    (`/usr/bin/caffeinate -i -w <the window's pid>`, Mac-side). The `.live.json` sits in a subfolder of Downloads, so
    the window's own "Choose ..." dialog (or `floorLiveJson`) names it.
- *Shared files*: none expected (FloorActions already takes `relaunch` and `close_after`). If the window needs a change
  on the Mac (fonts, its file dialog), the owner is asked first.
- *Hypotheses, not checked*: (1) `floor_send_window.pyw` opens and runs from the app's Python while HX Edit runs (a
  second process with a Tk window; macOS gives it its own Dock icon); (2) `terminate:` through the script closes HX
  Edit as its Quit does, with its unsaved-changes question; (3) a send from the Mac takes about as long as on Windows
  (the Floor's USB speed).

**Slice 4-8b, the owner's answers (2026-12-11).** Only 4-8b1 for now; 4-8b2 (the Floor written) is decided later.
When it comes, HX Edit is closed from inside HX Edit (as its own Quit, no Automation prompt), not by Apple Events.

**Slice 4-8b1, done (code; Mac-only).** `workbench_macos`: `look` (the Workbench's This block / This preset /
Defaults and Focus Mode's Change look: `changed_look`, saved, `show_look`, Art packs again) and `lookSave`
(`floor_store.write_for`, its notice as the `.pyw`'s) leave `NOT_ON_MAC`; Art packs' `artGet` / `artStop` /
`restarted` go to one `FloorActions` per library (made with `say` and `post`: a download's progress and words reach
both panes; `close_after` None), each followed by the state in both panes; Focus Mode's `floor`, `look` and
`lookSave` are answered too; `send` / `apply` / `check` (4-8b2) and `use` (the Mac's copy shows HX Edit's own names
and pictures) say "not on the Mac yet". Tests: `tests/test_mac_floor_look.py` (27; two older tests now expect `look`
handled). Full suite 1915 passed. Floor check: asked first (a download fetches 36 MB from HX Edit Unbound's release).

**Floor run s60 (2026-12-11 14:07–14:09; 4-8b1's check, the owner agreed, with the 36 MB download).** The owner's
Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg`
saw the Floor (3); launched traced from 792de02's build. The title read "(No device connected)" for a moment at
start-up; seconds later it read "Helix Floor" and `floorInventory` verified 12 slots, so the run went on.

| Check | What was done | Result |
|---|---|---|
| A default changed | Floor look › Defaults › Amp: Ice Cave | **Pass**: Ice Cave marked, Amp's dot, "Put every default back" shown; settings.json `floorLook.assign.category.amp` `ice_cave` |
| Put back | "Put every default back" | **Pass**: Stage the Amp default again on screen; `floorLook` `{}` (was absent: an empty look is the defaults, as on Windows) |
| Save for the Floor | its button | **Pass**: `look-saved` slots 12; `NAM Library/floor-store.json` written (4.7 KB) |
| Gear art for captures | Art packs › Download Gear art for captures | **Pass**: "Downloading 0 of 36 MB" with Stop, then the row "Installed · today · 36 MB" in under 30 s; 108 pictures in `art/nam-gear-art/full`; the banner then offered "Send to your Floor" (not clicked: 4-8b2) |
| Closing read | Close, HX Edit › Quit HX Edit | **Pass**: `floorLook` `read` ok at 14:09:09, the launcher ended |
| Left as found | Edit menu, settings | Nothing to Undo; `workbench` true; the only settings change is `floorLook` absent → `{}`; nothing written to the Floor |

**Slice 4-8b2, scope (2026-12-11, the owner decided it: Floor look's writes).**
- *Code read* (Windows): `FloorActions.hand_over(kind)` → `start_window` (readiness: a check needs only the tools and
  the USB packages; send / apply may lack only the `.live.json`, which the window asks for; apply needs
  `floor-sent.json`; a send with capture slots needs the capture art), `write_store`, then `Popen([pythonw or
  sys.executable, HERE/floor_send_window.pyw, --store, --record, --relaunch JSON, --apply | --check], cwd=HERE)`
  with no `env` (the window inherits the launcher's environment), sets `HANDED_OVER`, says its line, and with
  `close_after` (1.5 s) runs `close_hx_edit` (WM_CLOSE; `False` off Windows). `relaunch_command()` is
  `[sys.executable, argv[0], *argv[1:]]`. The window (`floor_send_window.pyw`): Tk, waits up to 180 s for the link
  (`busy`, every 3 s), runs `floor_look.py send | look | status` through `run_tool` (`tool_env`: `os.environ` plus
  `HX_LIVE_JSON`, `HX_EDIT_RES`), keeps the record (`keep_reading`, `note_send`, `note_look`, `note_missing`,
  `mark_applied`), asks for the `.live.json` (Tk's `askopenfilename`, then `save_setting('floorLiveJson')`), Cancel /
  Resume (`<record>.cancel`), and relaunches with the given command. `keep_awake` is `ctypes.windll`, caught off
  Windows. The `.pyw`'s `apply_floor_look`: at start, read (6 s) then `apply_look` (60 s); at close, nothing when
  `HANDED_OVER`, else 1.5 s, `apply_look` (60 s), read (20 s); each traced `floorLook` with the event's `event`,
  `ram`, `message`. `apply_look` itself does nothing without `floor-sent.json`, readiness, a pending look change, or
  when the record was rebuilt from the Floor and no look went from here (`first_look`).
- *Code read* (Mac): the app's launcher (`macos-launcher.m`) runs `runtime/bin/python3.13 -E -s -B` as an NSTask and
  quits when it ends; the window started from it (no `-E`) sees `PYTHONPATH` with the libusb stand-in (prepared by
  `floor_tools_macos.prepare` in `os.environ`), `HX_UNBOUND_FLOOR` and `HX_UNBOUND_LIBUSB` (HX Edit's own libusb in
  the app or `/Applications`, not the launch's temporary copy, which goes when the launcher ends). The app's runtime has
  `_tkinter`, `libtcl8.6`, `libtk8.6`. `floor_send.HERE` is `Contents/Resources`, where the window must be; the build
  bundles `.py` files by import only, so `floor_send_window.pyw` is not in the app yet. HX Edit for Mac has no Qt / JUCE
  frameworks in its bundle; its binary names `terminate:`. The pane host (`pane_host_macos.m`) already runs work on
  HX Edit's main queue (`hx_nam_dispatch`).
- **Mac way** (Mac-only files):
  1. `workbench_macos`: `send` / `apply` / `check` (Workbench and Focus Mode) go to `FloorActions.hand_over` (made with
     `relaunch` = the Mac's command and `close_after=None`); when it started the window, HX Edit is asked to quit
     1.5 s later (the `.pyw`'s `close_after`); then Art packs' state again (its line is the hand-over's words). `use`
     stays "not on the Mac".
  2. Closing HX Edit from inside: the launcher posts `editorQuit` to the script; `pane_macos.js` runs the pane host's
     new `hx_editor_quit` on the main thread: HX Edit's own Quit item (the app menu's item whose action is
     `terminate:`, sent as its menu sends it), else `[NSApp terminate:nil]`. It answers which, traced
     `workbench` `editor-quit`. No Apple Events.
  3. Relaunch: `floor_tools_macos.relaunch_command()` = `/usr/bin/open -n <the app> --args --lt-nam` (the app is the
     `.app` around Resources; outside an app, `[]`: the window opens nothing).
  4. Awake: the window's process gets `/usr/bin/caffeinate -i -w <its pid>` (until the window closes). `hand_over`
     does not return the process, so `floor_tools_macos.keep_awake_during_sends(floor_send)` wraps
     `floor_send.start_window` in this process only (the launcher's; nothing in the shared file changes).
  5. The launcher: at start, after the read, `apply_look` (60 s, the `.pyw`'s trace) on the same thread; at close,
     nothing when `floor_send.HANDED_OVER`, else 1.5 s, `apply_look` (60 s), read (20 s).
  6. The build bundles `floor_send_window.pyw`.
- *Shared files*: none.
- *Not changed*: the window's look on the Mac (Segoe UI falls back to Tk's default font); `.live.json`'s place: the
  window's "Choose ..." dialog names it (saved as `floorLiveJson`) or the setting is set first, asked of the owner.
  The window keeps the Mac awake until it is closed, as Windows' (its `keep_awake(False)` comes at finish).
- *Hypotheses, to check on the Floor and record*: (1) the Tk window opens from the app's Python while HX Edit runs
  (its own Dock icon); (2) the Quit item / `terminate:` closes HX Edit as its own Quit, with its unsaved-changes
  question; (3) a send from the Mac takes about as long as on Windows (`send_minutes`, the Floor's USB speed).
- *Floor check* (each step asked first): Check the Floor again (a read; HX Edit closes and opens again); Send to Floor
  (about 40 min; restart the Floor after); Apply now.

**Slice 4-8b2, done (code; Mac-only).** `workbench_macos`: Art packs' `send` / `apply` / `check` (Workbench and Focus
Mode) go to `FloorActions.hand_over` (made with `relaunch` = `floor_tools_macos.relaunch_command()` and
`close_after=None`); when the window started, `floorLook` `handed-over` is traced and `editorQuit` is posted 1.5 s
later (`QUIT_AFTER`); `use` stays "not on the Mac". `pane_host_macos.m` `hx_editor_quit` (HX Edit's app-menu item whose
action is `terminate:`, sent as the menu sends it, else `[NSApp terminate:nil]`, from the main run loop once it
returns); `pane_macos.js` runs it on the main thread on `editorQuit` and answers `{how: menu | terminate}`, traced
`workbench` `editor-quit`. `floor_tools_macos`: `apply` (the `.pyw`'s `apply_look`, 60 s, its trace), the start
thread reads then applies, `read_after_close` traces `handed-over-skip` and does nothing when `HANDED_OVER`, else
1.5 s, apply, read; `relaunch_command` (`/usr/bin/open -n <the app> --args --lt-nam`, `[]` outside an app);
`keep_awake_during_sends` wraps `floor_send.start_window` in the launcher's process so the window's process gets
`/usr/bin/caffeinate -i -w <pid>` (the launcher calls it after `prepare`). The build bundles `floor_send_window.pyw`.
Tests: `tests/test_mac_floor_look.py` (59; a probe app compiled against the pane host checks the Quit item and
`terminate:` paths and that nothing runs before the run loop turns). Offline, in the built app's Python: a Tk 8.6
window opened and closed, `floor_send_window.pyw` loads, its `keep_awake` is a no-op, `relaunch_command()` names the
built app. Shared files: none. Floor check: asked first, each step.

**Floor run s61 (2026-12-11 14:19–14:25; 4-8b2's first check, Check the Floor again, the owner agreed).** The owner's
Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg`
saw the Floor (3); launched traced from 2ddb30e's build. Nothing was written to the Floor (a reading only).

| Check | What was done | Result |
|---|---|---|
| First launch | launch | Start-up read ok (14:20:55, inside the copy's preparation, which took about a minute: the first launch after the rebuild), 12 profiles. **Observation**: the Workbench page did not appear (cover off by `launcher-timeout`, no WebKit process for this HX Edit, no `focusView` `shown`); the focus view's stalled main-thread work ran only when HX Edit quit. Unbound › Workbench did nothing. Quit (Nothing to Undo); closing read ok, no look waiting, so no apply |
| Second launch | launch again | **Pass**: page shown at 14:23:32 (`pane-shown`); start-up read ok. The first launch's stall was not seen again; cause not found (not in 4-8b2's code paths: the cover and menu use the same bridge and worked) |
| Check the Floor again | Floor look › Art packs › Check the Floor again | **Pass**: `floorLook` `handed-over` `check` (14:23:58); 1 s later `workbench` `editor-quit` `how` `menu` (HX Edit's own "Quit HX Edit" item: hypothesis 2's path; no unsaved changes, so its question was not shown); the launcher traced `handed-over-skip` (no closing read or apply); `floor_send_window.pyw` ran in the app's Python (its own Dock icon; the window itself not in my screenshots, Python not being a granted app) with `/usr/bin/caffeinate -i -w <its pid>`, and `floor_look.py status` as its child: hypothesis 1 holds for the process; that the Tk window showed on screen is the owner's to confirm |
| The reading | `floor-seen.json` | **Pass**: ok, via emmc, store false, manifest none, verified, artPacks true (the Floor still holds no picture store); no `floor-sent.json` (no manifest to rebuild one from); `floor-send.json` (1.3 KB) written by `start_window`, as on Windows |
| Relaunch | the window's `/usr/bin/open -n <app> --args --lt-nam` | **Pass**: HX Edit running again 7 s after the hand-over; the window and caffeinate ended; firmware asked of the Floor, read ok, Workbench shown; Art packs "read from the Floor today at 14:24" |
| Left as found | Close, Edit menu, Quit HX Edit | Nothing to Undo; closing read ok (14:25:00); settings.json unchanged (`workbench` true); nothing written to the Floor |

**Floor run s62 (2026-12-11 14:26–14:58; 4-8b2's second check, Send to Floor, the owner agreed).** The owner's Floor
runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the
Floor (3) each launch. Three sends were started; none reached the tool's writes, so **nothing was written to the Floor**
(no `floor-sent.json`, no partial file). Settings changed with the owner's OK: `floorLiveJson`, first to the Downloads
file, then to a byte-identical copy in the app's data folder (`firmware/`).

| Check | What was done | Result |
|---|---|---|
| Send 1 (14:27) | Art packs › Send to your Floor › Close HX Edit and send | **Fail, found**: hand-over, HX Edit's own Quit and the window all worked, but no tool ran. An offline `floor_look.py plan` in the app's Python said `No module named 'PIL'`: Windows' setup.ps1 installs `pillow==13.0.0`, the Mac build did not. Fixed in cc71ac0 (test first, the build pins the same Pillow). With it the plan passes: 298 pieces, 81.3 MB, 520 pictures, 25 scenes, icons |
| Send 2 (14:35) | the same, after the rebuild | **Fail**: hand-over 14:35:53, `editor-quit` `menu` 14:35:54, `handed-over-skip`; no tool process. The owner's Resume did nothing either; macOS asked the owner whether HX Edit Unbound may open Downloads (the `.live.json` was there: TCC guards ~/Downloads per app). Worked around by the copy in the app's data folder |
| Send 3 (14:45) | the same, with the copy | **Fail, found**: the window (read through lldb in its own Python: title "Not finished") showed the tool's first line, `cannot claim interface 0 ([Errno 13] Access denied (insufficient permissions))`. The window had started the tool while HX Edit was still letting go of the link; the tool's first contact (the Look A peek, before its connect) says so without a busy flag, and the window retried only on `busy`. Fixed in the shared files (3c9a531, on mac-groundwork a7e4290, the owner chose it): `floor_send.link_held` names every way the tools say it, and the window waits up to `WAIT_FOR_LINK` on it. From the shell, with HX Edit closed, Look A (2.6 s), connect (0.9 s) and the probe (18 s) all passed |
| The window | `floor_send_window.pyw` in the app's Python | **Pass** (hypothesis 1): opened while HX Edit ran, with its own Dock icon, at the screen's top left (behind other windows: the owner did not see it at first); its labels and buttons ("Resume", "Open HX Edit Unbound") fitted its 520x250 (192 px wanted); caffeinate `-w` its pid ended with it |
| Left as found | the owner closed the window | HX Edit closed, no window or caffeinate left; settings `workbench` true; `floorLiveJson` names the copy |

Still to check: the send itself (hypothesis 3: about as long as on Windows), then Apply now; hypothesis 2 (HX Edit's
own Quit with unsaved changes) not yet exercised.

**Floor run s63 (2026-12-11 15:05–15:55; Send to Floor again with 3c9a531's build, the owner agreed).** The owner's
Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw
the Floor (3) both launches. This run wrote the Art packs store to the Floor's eMMC.

| Check | What was done | Result |
|---|---|---|
| Hand-over | Art packs › Send to your Floor › Close HX Edit and send | **Pass**: `handed-over` `send` 15:06:14; `editor-quit` `menu` 15:06:16; `handed-over-skip` 15:06:17; window with caffeinate `-w` its pid |
| The link still held | the window's first try | **Pass (the s62 fix)**: the first `floor_look.py send` (15:06:15) ended within a second, HX Edit still closing; the window waited and the second (15:06:19) ran to the end. First piece written 15:06:56 (the fast transfer took: the right firmware and `.live.json`) |
| The send | `floor_look.py send` in the app's Python | **Pass** (hypothesis 3): 2638 s, the window's "Sent and checked in 44 min: 520 pictures and 25 scenes" (Windows' estimate about 40 min); `floor-sent.json` (16 KB) at 15:50:19, no partial file left; the window then offered "Open HX Edit Unbound" / "Close" (as on Windows after a send: restart the Floor first); the owner closed it |
| After the Floor's restart | the owner turned it off and on; launch | **Pass**: start-up read 15:53:48: via emmc, store, 520 pictures, 25 backgrounds, matches the record, not partial, manifest ok, verified. Art packs: "HX Edit and your Floor show the same pictures"; 3D renders on the Floor (showing now); 108 capture pictures, all 12 captures linked; 25 scenes |
| Restart note | Done | The note stayed after a restart made with the app closed (Windows clears it only when the Floor leaves USB while the app runs: the same); Done cleared it |
| Left as found | Edit menu, Quit HX Edit | Nothing to Undo; closing read ok 15:54:41; settings `workbench` true, `floorLiveJson` the copy; nothing else changed |

Still to check: Apply now (asked first); hypothesis 2 (HX Edit's own Quit with unsaved changes) not yet exercised.

**Floor run s64 (2026-12-11 16:00–18:14; Apply now, the owner agreed).** The owner's Floor runs the third-party NAM
Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3). Apply now is
offered only when the look changed; the Floor cannot show one block's look (This block says so), so the change was
This preset's background on 001 Manual Preset (a Floor look choice, kept in settings `presetLooks`, not preset content).

| Check | What was done | Result |
|---|---|---|
| Launch | launch traced | Start-up read ok (16:00:53), page shown 16:01:03; Nothing to Undo |
| A look change | Floor look › This preset › Background: Deep Sea | "Look changed · goes to the Floor when you close", Apply now |
| Apply now | Apply now › Apply now (HX Edit closes for a few seconds) | **Pass**: `handed-over` `apply` 18:09:56; `editor-quit` `menu` 18:09:58; `handed-over-skip`; the window put the look on and opened the app again by itself (start-up read ok 18:10:29, page 18:10:40, about 44 s in all); `floor-look.json` written 18:10; This preset: Deep Sea, "Floor up to date" |
| The look at close | Put this preset back on the defaults (By kind of block); Quit HX Edit | **Pass** (the launcher's closing apply, 4-8b2 item 5): `floorLook` `look` `ram` `next-open`, "Saved on the Floor: it shows when Focus View opens." (18:14:29), then the closing read (18:14:32) |
| Left as found | Edit menu, files | Nothing to Undo; `floor-look.json` back to its checksum from before the run (the Floor holds the original look again); settings unchanged but for an empty `presetLooks` the app now keeps; `floor-send.json` and `floor-seen.json` rewritten by the apply and the reads |

4-8b2's Floor checks are done (s61 Check the Floor again, s63 Send to Floor, s64 Apply now and the look at close).
Hypothesis 2 (HX Edit's own Quit with unsaved changes) is still not exercised: every hand-over so far had nothing to save.

**Floor run s65 (2026-12-11 18:37–19:07; hypothesis 2, HX Edit's own Quit with an unsaved change, the owner asked for
it).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock
3.80. `ioreg` saw the Floor (3). The hand-over was Check the Floor again (a reading only).

| Check | What was done | Result |
|---|---|---|
| An unsaved change | 001 Manual Preset, Volume block: Curve Linear → Logarithmic | The preset name showed its modified dot; Edit: "Undo Set Parameter" |
| The quit | Art packs › Check the Floor again | **Hypothesis 2 does not hold**: `handed-over` `check` 19:02:30; `editor-quit` `menu` 19:02:31 (the "Quit HX Edit" item, as the player's own Cmd-Q); HX Edit closed at once, **no unsaved-changes question**. `handed-over-skip`; the window read the Floor (ok, emmc, store, 520 pictures, verified) and opened the app again (page 19:02:55) |
| The change after the quit | Volume block after the relaunch | Still Logarithmic: HX Edit writes each change to the Floor's edit buffer as it is made, so the quit lost nothing; the preset name had no modified dot (HX Edit no longer knew the buffer differs from the saved preset). Art packs' confirmation already says "Save your preset first." |
| Left as found | Curve back to Linear; Quit HX Edit | The buffer matches the saved preset again (the modified dot HX Edit showed for the flip back went with the quit; nothing saved); closing read ok 19:07:06; settings unchanged |

**Slice 4-9, scope (2026-12-11, the owner chose it: the NAM library's files and the Floor slots' Clear).** *Code
read (Windows)*: the Workbench page asks `choose` {kind, id} (`workbench.html`: Import menu's `nam` / `namFolder`, a
capture's picture `picture`, its Export `export`); on Windows the pane process answers it itself (`focus_view.cs`
`Choose`: OpenFileDialog / FolderBrowserDialog over HX Edit, a picture made a PNG of at most 256 px in the temp
folder as `workbench-picture-<guid>.png`) and sends `chosen` {kind, id, paths}; the `.pyw` checks it
(`workbench.checked_chosen`) and on a thread imports (`workbench.import_files`, `tone_preview.import_summary`), sets
the picture (`library.add_picture`, `set_icon`, the PNG removed) or exports (`library.export`), each said with
`workbench.notice`. The Floor slots' Clear: the page asks `clear` {slots} after its own confirmation; the `.pyw` checks
it (`WorkbenchView.checked_clear`) and posts `focusCommand` {action: clear}; `focus_view.js` runs
`namView.clearSlotsChecked` (shared `nam_view.js`, already the Mac's: `focusNamViewMac`). *Code read (Mac)*:
`workbench_macos.NOT_ON_MAC` answers `choose`, `clear` (and `save`, `export` (HX Edit's File › Export Preset /
Setlist), `tool`, `menuBar`) with "not on the Mac yet"; the pane host has the main-thread call pattern
(`hx_start_cover(json, message)`, `onMain`).

*Mac way (Mac-only files)*:
1. `choose`: `workbench_macos` checks the kind (`workbench.CHOOSE`) and, for picture / export, that the id is a
   library capture; posts `choose` {kind, id} to the script.
2. `pane_macos.js` `listenChoose`: on HX Edit's main thread, `hx_choose(json, message)`; its answer goes back as
   `chosen` {kind, id, paths} (nothing on Cancel; `notice` on an error).
3. `pane_host_macos.m` `hx_choose`: NSOpenPanel as a sheet on HX Edit's main window (the window a pane opens over):
   `nam` .nam files, several; `namFolder` / `export` one folder, with Windows' words as its message; `picture` one
   image (png, jpg, jpeg, webp, gif, bmp).
4. `chosen` in `workbench_macos`: a picture is made the 256 px PNG in the temp folder with Pillow (bundled since
   cc71ac0), as `focus_view.cs` makes it; then `workbench.checked_chosen` and the `.pyw`'s same three actions and
   notices, on a thread.
5. `clear`: `checked_clear` and `focusCommand`, as the `.pyw`.
6. `NOT_ON_MAC` keeps `save`, `export`, `tool`, `menuBar`. README's "Not on macOS yet" loses the library's four.
No shared file changes.

*Floor checks (each asked first)*: import a `.nam` file and a folder (the library only; nothing on the Floor); a
picture and its removal; an export to a folder; Clear of a slot the owner names (it takes the capture off the Floor).

**Slice 4-9, done (code; Mac-only).** `workbench_macos`: `choose` checked (kind, a library capture for picture /
export) and posted to the script; the script's `chosen` (`receive`): a picture made the 256 px PNG in the temp folder
with Pillow (`picture_png`, bicubic, at most 256 a side, `workbench-picture-<hex>.png`), then `workbench.checked_chosen`
and the `.pyw`'s import / picture / export with its notices on a thread, the PNG removed after; an unreadable picture
says focus_view.cs's "That file could not be read: ..."; `clear` through `checked_clear` to `focusCommand`.
`NOT_ON_MAC` keeps save, export (HX Edit's File › Export Preset / Setlist), tool, menuBar. `pane_macos.js`
`listenChoose` and `chooseEvents`; `pane_host_macos.m` `hx_choose`: NSOpenPanel as a sheet on HX Edit's main window
(`hx_pane_window`), Windows' titles as its message, `allowedFileTypes` (the target is macOS 11). README's "Not on macOS
yet" loses the library's four. Tests: `tests/test_mac_library_files.py` (20); the pane host still compiles with
`-Werror`. Full suite: 1972 passed. Floor checks: waiting (each asked first).

**Floor run s66 (2026-12-11 20:29–20:41; slice 4-9's checks 1–3, the owner agreed; nothing on the Floor).** The
owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80.
`ioreg` saw the Floor (3); launched traced from 9885b16's build. The library held 3 captures; the TS9 (icon automatic)
was used throughout.

| Check | What was done | Result |
|---|---|---|
| Export | TS9 › Export… › a scratch folder › Export | **Pass**: the panel opened as a sheet on HX Edit's window, "Export the capture to this folder", New Folder, Export; "Exported to …/Ibanez-TS9-D3-T5-L5 733130.nam" (295 KB, the capture's JSON) |
| Import .nam files | Import .nam files › NAM files… › that file › Import | **Pass**: "Import NAM files", only `.nam` files selectable (the folder's .json and .log greyed out); "1 was already in the library." (no new entry) |
| Import a folder | Import .nam files › A folder… › the scratch folder › Import | **Pass**: "Import every .nam file in this folder and its subfolders"; "1 was already in the library." |
| A capture's picture | Change picture… › Upload a picture… › a 900×600 JPEG › Choose | **Pass**: "Choose a picture"; the TS9 shows it at once; the library keeps `pictures/u_….png`, PNG 256×171 (the 256 px side, as focus_view.cs makes it); the temp PNG removed |
| Back as found | Change picture… › Automatic; Your pictures › × › Delete | The TS9's icon automatic again; the uploaded picture deleted ("Captures that use it go back to their automatic picture"); `catalog.json` the same as before the run (3 entries, no field changed) |
| Close | Edit menu, Quit HX Edit | Nothing to Undo; closing read ok 20:41:09; settings unchanged; no error in the launcher log |

Still to check: Clear of a slot the owner names (it takes that capture off the Floor).

**Floor run s67 (2026-12-11 20:50–20:53; slice 4-9's Clear, the owner agreed and named User IR 12).** The owner's
Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg`
saw the Floor (3). User IR 12 held the TS9's Pedal version (from s56), "Unused version" (no preset known to use it).

| Check | What was done | Result |
|---|---|---|
| Launch | launch traced | Start-up read ok; the cover ended on `launcher-timeout` (20:51:14) and the page showed in the same second (`focusView` `shown` 20:51:14, `ready` :15): slow by a moment, not s61's stall (that page never came) |
| Clear | Library › Floor slots › slot 12 › Clear… › "Clear slot 12 on the Floor?" › Clear slot 12 | **Pass**: the page's own confirmation (taken off the Floor, stays in the library, Undo does not bring it back); `focus-view` `clear` [12] `{cleared: [12]}` 20:52:11, `cleared` [12] 20:52:12; the list: "Slots 12 to 29 are free", 13 of 128 used, 11 captures |
| The library | Captures › TS9 | The Pedal version "Only on this PC" (kept, Put on block offered); `catalog.json` unchanged (3 entries) |
| Close | Edit menu, Quit HX Edit | Nothing to Undo; at close the launcher applied the look the cleared slot changed (`floorLook` `look` `next-open`, "Saved on the Floor", 20:52:50: 4-8b2's look at close), then the closing read ok; settings unchanged |

Slice 4-9's Floor checks are done (s66, s67). User IR 12 stays empty (the owner's choice to clear it).

**Slice 4-10, scope (2026-12-11, the owner chose it: the Workbench's own Save button and Export preset / Export
setlist).** *Code read (Windows)*: the page's Save (`workbench.html` `savePreset`: refuses with a `stickyNote` while a
preview plays from slot 128 in the session, or ends a library / tray preview first and saves once it has ended,
`holdSave`; then `saveNow` keeps `savedMark` and asks `save`; "Save, then load" in the unsaved-changes question asks the
same) and the Presets view's `exporter` (`ask('export', 'preset' | 'setlist')`). Windows' pane process answers both
itself, never the `.pyw` (`focus_view.cs` `WebMessageReceived`): `save` → `PressInEditor(0x53)`, Ctrl+S typed into HX
Edit's window (its File › Save Preset key, so HX Edit saves and undoes as for the player); `export` → `MenuInEditor`
with its `Exports` table (HX Edit 3.82's menu resource: "Export Preset...", "Export Setlist..."), a `WM_COMMAND` posted
to HX Edit's top window, as its menu sends it; HX Edit then opens its own save dialog. Anything else is not sent. Focus
Mode's page asks neither. *Code read (Mac)*: `workbench_macos.NOT_ON_MAC` answers `save`, `export` (with `tool`,
`menuBar`) with "not on the Mac yet"; the page-side save logic (the preview checks, `savedMark`) is the shared page's
and runs on the Mac as it is. 4-8b2's `hx_editor_quit` is the model: HX Edit's own `NSMenuItem`, sent from the main run
loop (`CFRunLoopPerformBlock`) once the main-queue block returns. The panes are subviews of HX Edit's own window
(`pane_host_macos.m` `addSubview`), so an item whose target is nil reaches HX Edit's responder chain from a pane as it
does from HX Edit's own views.

*Evidence: HX Edit 3.82 Mac's File menu* (titles, the menu shipped and the one live in the copy; no offsets):

| Source | What was read | Found |
|---|---|---|
| `Contents/Resources/Base.lproj/MainMenu.nib` (`strings`) | the File menus (one per device family, same order) | "Save Preset" (key `s`), "Save Preset As..." (`S`), "Import Preset..." (`i`), "Export Preset..." (`e`), "Import Setlist...", "Export Setlist..." (no key), "Import Bundle..." / "Export Bundle..." (`I` / `E`, one family only), "Extract Files From Backup..."; three ASCII dots. Their actions are not in the nib (set in code); the app menu's Quit is `terminate:` (4-8b2) |
| `Contents/MacOS/HX Edit` (`strings`) | words near the commands | "Export Preset File", "Export Setlist File", "Save Preset File" (its save dialogs' titles, likely); "Failed to export preset." / "Failed to export setlist." |
| Traced launch s68 (2026-12-11 20:57–21:02, a reading only, below) | `app_menu` list of File on the Floor's copy | "Save Preset", "Save Preset As...", "Import Preset...", "Export Preset...", "Import Setlist...", "Export Setlist...", "Import Bundle...", "Export Bundle...", "Create Backup...", "Restore From Backup...", "Extract Files From Backup..." |

**Floor run s68 (2026-12-11 20:57–21:02; slice 4-10's menu reading, the owner asked for it).** The owner's Floor runs
the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor
(3); launched traced from 042b4eb's build. The title said "HX Edit Unbound - Helix Floor"; the Workbench page showed
(001 Manual Preset). Only the menu bar was read (File as in the table above; the top level: Apple, HX Edit Unbound, File,
Edit, Snapshots, Window, Unbound, Help, Devices). Edit: Nothing to Undo. Closed with HX Edit's own Quit; settings
`workbench` true. Nothing pressed in File, nothing written to the Floor.

*Mac way (Mac-only files)*:
1. `workbench_macos`: `save` and `export` ('preset' | 'setlist'; anything else nothing, as `Exports.TryGetValue`)
   leave `NOT_ON_MAC`; shown, each posts `editorMenu` {item: 'save' | 'preset' | 'setlist'} to the script (Workbench
   and, as on Windows where one pane process answers both, Focus Mode). Out of sight: nothing.
2. `pane_macos.js` `listenEditorMenu`: on HX Edit's main thread (`onMain`), the pane host's new `hx_editor_menu(item)`;
   its answer back as `editorMenu` {item, how: 'menu' | 'missing' | 'disabled'}.
3. `pane_host_macos.m` `hx_editor_menu`: the menu bar's "File" menu, the item titled "Save Preset", "Export Preset..."
   or "Export Setlist..." (the dots `...` or `…` both accepted); `[menu update]` first (HX Edit's validation), then: none
   0, disabled or hidden -1, else sent as the menu sends it (`performActionForItemAtIndex:`) from the main run loop
   once the main-queue block returns (as `hx_editor_quit`: HX Edit's save dialog runs its own modal loop, and our
   queued pane commands must not wait behind it), 1. No Apple Events, no synthetic keys.
4. The launcher traces `workbench` `editor-menu` {item, how}; on missing / disabled the page says "HX Edit's File ›
   <title> is not available right now." (Windows says nothing: its key or command just does nothing then.)
5. `NOT_ON_MAC` keeps `tool`, `menuBar`. README's "Not on macOS yet" loses Save and Export.
No shared file changes.

*Hypotheses, to check on the Floor and record*: (1) the items are enabled while a preset is loaded and HX Edit's
validation says so through `[menu update]`; (2) Save Preset from inside saves as the player's Cmd-S does (the modified dot
goes, Edit's undo list is not changed by the save itself); (3) Export Preset / Setlist open HX Edit's own save dialog
(a sheet or a window) while the Workbench shows, and our panes keep working after it closes; (4) the save while a
library preview plays is refused or held by the page as on Windows (shared page code; `previewOn` on the Mac).

*Floor checks (each asked first)*: Export preset and Export setlist to a scratch folder (HX Edit's own dialog; nothing
on the Floor changes); Save on a preset the owner names, saved unchanged (Edit's undo and the modified dot before and
after); Save refused while a preview plays.

**Slice 4-10, done (code; Mac-only).** `workbench_macos`: `save` and `export` ('preset' | 'setlist' only) leave
`NOT_ON_MAC` (now `tool`, `menuBar`); shown (Workbench, or Focus Mode as one pane process answers both on Windows),
`_editor_menu` posts `editorMenu` {item}; out of sight nothing. The script's answer (`receive` `editorMenu`) is traced
`workbench` `editor-menu` {item, how}; `disabled` / `missing` says "HX Edit's File › <title> is not available right
now." (`EDITOR_MENU`). `pane_macos.js` `listenEditorMenu`: only the three items, `hx_editor_menu` on the main thread
(`onMain`), the answer `menu` | `disabled` | `missing`. `pane_host_macos.m` `hx_editor_menu`: the menu bar's File menu,
the item by its title (`MenuWords`: three dots or an ellipsis), `[file update]`, disabled or hidden -1, else
`performActionForItemAtIndex:` from the main run loop (`CFRunLoopPerformBlock`) once the call returns, 1. README's
"Not on macOS yet" keeps only Show gear as. Tests: `tests/test_mac_save_export.py` (16; a probe app compiled against the
pane host with `-Werror`: a decoy "Save Preset" outside File left alone, an "Export Setlist…" disabled by validation is
-1, nothing sent before the run loop turns, then each item sent with itself as sender); `test_workbench_macos` and
`test_mac_library_files` follow `NOT_ON_MAC`. Shared files: none. Full suite: 1988 passed. Floor checks: waiting (each
asked first).

**Floor run s69 (2026-12-11 21:10–21:13; slice 4-10's check 1, Export preset and Export setlist, the owner agreed;
nothing on the Floor).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM
Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3); launched traced from 1719a98's build. Start-up read ok, the
Workbench page shown on 001 Manual Preset (Worship - Guitar); Edit: Nothing to Undo.

| Check | What was done | Result |
|---|---|---|
| Export preset | Presets drawer › the whole-setlist view › Export preset… | **Pass**: `workbench` `editor-menu` `preset` `menu` (21:10:57); HX Edit's own save sheet on its window, "Save As: Manual Preset.hlx" (hypotheses 1, 3); saved to the session scratchpad's `export-s69`: `Manual Preset.hlx`, 16,694 bytes, HX Edit's preset JSON (`meta.name` "Manual Preset") |
| Export setlist | the same view › Export setlist… | **Pass**: `editor-menu` `setlist` `menu` (21:12:25); the sheet "Save As: Worship - Guitar.hls", the last folder kept; `Worship - Guitar.hls`, 7,182 bytes, JSON (`meta.name` "Worship - Guitar") |
| The panes after | Back to the chain; the Presets drawer closed again | **Pass**: the page answered at once after each sheet closed (hypothesis 3) |
| Left as found | Edit menu, Quit HX Edit | Nothing to Undo; closing read ok 21:13:05; settings unchanged (`workbench` true); nothing written to the Floor |

Observations: the sheet's Cmd+Shift+G and type-select are refused to the computer-use tools while a save sheet is
open, so the folder was reached by clicking through its columns (a tool limit, not the app's). Both files'
`meta.application` say "HX Edit Unbound": HX Edit writes the app's name, which the Mac copy carries. Not checked:
what stock HX Edit writes there, and whether HX Edit reads the field on import.

Still to check (each asked first): Save on a preset the owner names; Save refused while a preview plays.

**Floor run s70 (2026-12-11 21:14–21:15; slice 4-10's check 2, Save on 001 Manual Preset unchanged, the owner agreed
and named it).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal
7.5%), not stock 3.80. `ioreg` saw the Floor (3); launched traced from 1719a98's build. This run saved 001 Manual Preset
(Worship - Guitar) to the Floor with no change in it.

| Check | What was done | Result |
|---|---|---|
| Before | launch; 001 Manual Preset loaded | No modified dot on the name; Edit: Nothing to Undo / Nothing to Redo |
| Save | the Workbench's top-bar Save | **Pass** (hypotheses 1, 2): `workbench` `editor-menu` `save` `menu` (21:14:43); in the same second HX Edit's librarian said `Librarian_HelixPresetChanged`, `EditBuffer_PropChanged`, `Librarian_HelixPresetRenamed` (the hooks' slot checks invalidated and verified again, 11 slots, 21:14:45) and `versionRound` `save` (nothing cleared or kept): HX Edit's own Save Preset ran, as the player's Cmd-S |
| After | name, Edit menu | No modified dot; Edit: Nothing to Undo / Nothing to Redo (the save added no undo step and cleared none) |
| Left as found | Quit HX Edit | Closing read ok 21:15:03; settings unchanged (`workbench` true) |

Still to check (asked first): Save refused while a preview plays (hypothesis 4).

**Floor run s71 (2026-12-11 21:15–21:17; slice 4-10's check 3, Save while a library preview plays, the owner agreed;
stopped before the preview, nothing written).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM
A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3) before and during the run; launched traced
from 1719a98's build. The page's rule read first (`workbench_layout.js` `workbenchPreviewOn`): a library preview is
`'library'`, so Save ends it first and saves once it has ended (`workbenchSaveHold`); the plain refusal is only for a
preview the page cannot end (`'session'`).

| Check | What was done | Result |
|---|---|---|
| Before | 001 Manual Preset, the NAM A2 Lite block (IR slot 3) selected | No modified dot; Edit: Nothing to Undo |
| Preview | NAM library › Ibanez TS9 › Preview (21:16:1x) | **Stopped**: the page asked "Slot 128 is in use. Replace it to preview?", "Right now it holds **something**. HX Edit Unbound has no record of putting it there." (`tone_macos.js` `toneSlot128Plan`: not empty, no name, not ours). At the same moment HX Edit's own status bar said "Connection interrupted" (Reconnect) and the library read "0 of 128 slots used". Not in what the owner agreed (it would take an unknown IR off the Floor): **Don't preview**, nothing written |
| The link | `ioreg`, trace, the library | The Floor stayed on USB (3). Trace: HX Edit's view read empty at 21:16:16–18 (`dsp-seen` without figures, `preset-names` `rows-0`, the slot check `workflow-paused`), then `EditBuffer_DevicePresetIrReport` 21:16:29 and the slots verified again (11); the bar showed "Helix Floor" again and the library 13 of 128 used |
| Slot 128 | Library › Floor slots (a reading) | "128 Preview slot - empty": the question's "something" came from a reading taken while the link was interrupted (most likely; not proven) |
| Left as found | Edit menu, Quit HX Edit | Nothing to Undo; closing read ok 21:17:00; settings unchanged (`workbench` true); nothing written to the Floor, nothing saved |

**Finding (not fixed; the owner decides)**: a preview asked while HX Edit's link is interrupted can see slot 128 as "in
use, no name" and offer to replace "something". Replacing would clear an empty slot (harmless) or, if the reading was
wrong the other way, an unknown IR. Whether Windows' `tone_view.js` `floorPreviewPlan` has the same window not checked.
Hypothesis 4 is still open; the check can run again once the link is steady.

*The s71 finding on Windows (code read 2026-12-11, the owner asked; nothing changed).* The gap is in the shared code and
Windows has it too:
- `nam_view.js` (shared): `slotEmpty(slot)` is `previewSlotEmpty`, which answers **false** when HX Edit's IR list is
  not there (`irList()` null: a link drop, the Floor still loading); `slotName(slot)` answers `''` then. So an unread list
  reads as "in use, no name".
- Windows `tone_view.js` `audition` (strict preview): `floorPreviewPlan({empty128: namView.slotEmpty(128), name128:
  namView.slotName?.(128) || '', ...})` throws the same "Slot 128 is in use. Replace it to preview?" with `replace`
  [[128, '']]; the page words it "holds **something**" (`workbench.html` 4517). The Mac's `toneSlot128Plan` is its copy
  (same inputs from the same `nam_view.js`), so both platforms ask the same false question.
- "Replace it and preview" then: `plan.replace` (not empty) → `namView.slotUse(128)`: `presetSlotUse` answers
  `'unknown'` when the preset cannot be read, and only `'used'` refuses, so it goes on → `clearSlot(128)` (trusted: no
  "used by this preset" check; `false` only without HX Edit's IR controller) → polls `slotEmpty(128)` for 3.5 s, which
  stays false while the list is unread → "User IR 128 could not be cleared for the preview. Nothing was uploaded." If
  the link is back within 3.5 s the preview goes on as after a real replace.
- What it can cost: with 128 truly empty, nothing (a clear of an empty slot, or the timeout's words). With 128 truly
  holding something during the drop: the player is asked "something" without its name, and a Replace clears it without
  the "used by this preset" check that the readable case has (`'unknown'` passes). That last part is not new with the
  drop: any `'unknown'` preset read lets Replace clear 128.
- A fix would be shared (`nam_view.js` or both plans): an unread IR list (`irList()` null) said as its own case
  ("HX Edit is not showing the Floor's IR slots right now; try again in a moment"), no Replace offered, and perhaps
  `'unknown'` refused for 128 as `'used'` is. Not done: the owner decides (shared files are asked first).

*Fixed (2026-12-11, the owner asked for it; shared d85a414, on mac-groundwork bc402a5 without the manifest; Mac
b5972e6).* `nam_view.js` `slotsRead()` (`!irList().isNull()`); Windows `tone_view.js` `audition` passes `unread128` and
`floorPreviewPlan` refuses with "HX Edit is not showing the Floor's IR slots right now, so slot 128 could not be checked.
Nothing was uploaded: try the preview again in a moment.", with no `replace` (so no "Replace it and preview"), before
the 128 decision and whatever `ours128` / `allowed128` say. The Mac's `toneSlot128Plan` gets `unread` from the same
`slotsRead` and says the same. Tests: `test_floor_reference.py` (2, the plan and the audition's input),
`test_mac_tone_slot128.py` (2). Full suite: 1992 passed. **Not changed** (the owner decided, 2026-12-11: leave it):
Replace still goes on when the preset's use of 128 is `'unknown'` (only `'used'` refuses). Floor check (asked first): not run; the drop itself
cannot be made to order.

**Floor run s72 (2026-12-11 21:17–21:19; slice 4-10's check 3 again, Save while a library preview plays, the owner
agreed).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not
stock 3.80. `ioreg` saw the Floor (3); launched traced from 1719a98's build. This run put the TS9 on slot 128 for the
preview (taken off again by its end) and saved 001 Manual Preset (Worship - Guitar) with the block on its own slot 3.
Preview was pressed only after the library's slot check had settled (verified 21:18:23; the bar "Helix Floor").

| Check | What was done | Result |
|---|---|---|
| Before | 001 Manual Preset, the NAM A2 Lite block on IR slot 3 | No modified dot; Edit: Nothing to Undo; 13 of 128 slots used |
| Preview | NAM library › Ibanez TS9 › Preview (21:18:40) | Slot 128 read empty (`preview-slot` `use`, `empty` true: no question this time, the link steady); TS9 written to 128 (`Librarian_HelixIRChanged` 128), the block on 128; the name's modified dot; "Previewing. Nothing is saved yet."; 14 of 128 |
| Save | the Workbench's top-bar Save while it played | **Pass** (hypothesis 4, the library case): "Ending the preview first (the block gets its own capture back), then saving…"; the preview's end (`preview-steps` 0→2, `Librarian_HelixIRDeleted` 128, `preview-cleanup` `completed`, the block bound to slot 3 again) at 21:18:51, then `editor-menu` `save` `menu` 21:18:51 and HX Edit's `EditBuffer_PresetSavedToDevice` 21:18:52 (`versionRound` `save`) |
| After | the name, the block, Library › Floor slots | No modified dot; the block IR slot 3, knobs as before (all 5.0, Polarity Normal); "128 Preview slot - empty"; slot 3 used by this preset; 13 of 128 |
| Edit menu | | "Undo Set Parameter": the preview's own steps (the block to 128 and back). Not undone: that step would put the block on the now-empty slot 128; the saved preset is the one from before the preview |
| Left as found | Quit HX Edit | Closing read ok 21:19:18; settings unchanged (`workbench` true) |

Not exercised: the plain refusal (`'session'`, a preview the page cannot end), which needs a preview HX Edit's script
reports and neither the library nor the tray shows. Slice 4-10's Floor checks are done (s69, s70, s72).

**Slice 4-11, scope (2026-12-11, the owner chose it: Floor look's Art packs "Show gear as" on the Mac).** *Code read
(Windows)*: Art packs' `use` {choice} (`floor_packs.js` 487: the click shows at once, `send('use', ...)`, the hint "HX
Edit shows the new names and pictures the next time it starts") reaches the `.pyw`'s `floor_ask` (596):
`FloorActions.use(choice)` (`floor_send` 1500) → `nam_catalog.save_gear_choice`: `showGearAs`, `realNames` (`choice !=
'helix-3d'`) and, for `real-named` / `real-plain`, `realGearArt` {folder (the download's when none), variant} in one
write; kept → `meter.set_real_names` (the DSP meter window's Tools tick, `NamLibrary.cs` 1438) and
`workbench.show_options(menu_options())` (the page's "Real gear names" switch, `options.realNames` =
`real_names_on()`), then `floor_refresh()`. The page's Unbound menu switch "Real gear names" (`workbench.html` 3068,
`ask('menu', 'realNames')`) flips `realNames` alone (`.pyw` 379: `save_setting`, the meter, `show_options`,
`floor_refresh`; with it off `gear_choice` is `helix-3d` whatever `showGearAs` says). What reads the choice: (1) **HX
Edit's names**, at the next launch only: `model_names` (real names when `realNames`, the player's `custom-names.csv` on
top) → `rename_stock_models` rewrites the copy's `HelixModelDefs.bin` and `HX_ModelCatalog.bin` (msgpack resource
files); (2) **HX Edit's own pictures**: `patch_model_art(res, real_gear_art())` puts the 3D renders, or the real-gear
pictures where the folder has them, into the copy's `icons_models` and keeps `icons_models_stock` / `icons_models_3d`;
then `choose_model_art(res, chainModelArt)` puts HX Edit's stock pictures back unless Classic's "Chain pictures" chose
3D gear (only with `--nam-category`). So by default HX Edit's own block pictures stay Line 6's whatever Show gear as
says; (3) **the panes' pictures**: `focus_view.art_folders(resources, settings)` adds `realgear` (`real_gear_art`) and
`catalog` puts that picture first; the models folder is `icons_models_3d`; read once when the view is made (the next
start); (4) **the Floor**: `floor_send.gear_folder` / `write_store` (`names`: helix or real, the real-gear overlay) and
`packs_state`'s rows and headline (`names_off`: "Use real gear in HX Edit"). No hook script (`tone_view.js`,
`nam_view.js`, `focus_view.js`) reads `realNames` or `showGearAs`: names and pictures are files of the copy, not code.

*Code read (Mac)*: `start-hx-edit-nam-macos.py` `working_editor` (213) already calls `model_names(APP_SUPPORT /
'custom-names.csv')` and, when it gives names, copies the bundled HX Edit (`ditto`, 95 MB), runs `rename_stock_models`
on its Resources and re-signs it (`prepare_editor_macos.prepare_editor` does the same for a fresh copy); the build
bundles `real_names.csv` (`build-macos.py` `DATA_FILES`). HX Edit 3.82 Mac ships both files in
`Contents/Resources` (`HelixModelDefs.bin`, `HX_ModelCatalog.bin`) and an `icons_models` folder of 433 PNGs, the
layout Windows patches. `mac_layouts` makes FocusView and WorkbenchView with the settings read at launch, so
`art_folders` gives them `realgear` as on Windows. The Mac never calls `patch_model_art` / `choose_model_art` (no "Chain
pictures" on the Mac), so HX Edit's own pictures stay Line 6's: Windows' default. The Floor side (send, Apply, the
headline) is the shared `floor_send` and already follows `gear_choice`. What is missing is only the asking:
`workbench_macos._floor_ask` answers `use` with "not on the Mac yet" (`floor-use`), `options()` says `realNames` False
whatever the settings say, and the menu's `realNames` is `_not_here`. The Mac hooks (`focus_view.js`, `tone_macos.js`,
`native_mac.js`, `nam_view.js`) read neither key, and need not.

*Evidence*: no HX Edit offsets (names and pictures are resource files the launcher already rewrites; no Mac script
changes). Not checked on the Mac: whether HX Edit 3.82 Mac shows the renamed `HelixModelDefs.bin` names (hypothesis 1).

*Mac way (Mac-only files: `workbench_macos.py`)*:
1. `_floor_ask` `use`: `FloorActions.use(choice)` (the shared `save_gear_choice`); kept → `workbench.show_options(
   options())`; then Art packs' state again (`_floor_refresh`), as the `.pyw`. Traced `floorLook` `use` {choice, kept}.
   Out of sight or without a library: nothing (as every other `floor` ask).
2. `options()` `realNames`: `settings.get('realNames') is True` (`nam_catalog.real_names_on` on the launcher's settings).
3. The menu's `realNames` (the Workbench's switch): flip `realNames` (`save_setting`), `show_options`, `_floor_refresh`,
   as `.pyw` 379; no meter call (the Mac has no DSP meter window with that tick).
4. Words: the page's own hint says "the next time it starts"; nothing new.
5. README's "Not on macOS yet" column loses Show gear as (it was the last item). Not on the Mac and not new: HX Edit's
   own block pictures as 3D or real gear (Windows' "Chain pictures", off by default there).
No shared file changes; the pane host is not touched.

*Hypotheses, to check on the Floor and record*: (1) after "Real names · 3D" and a restart, HX Edit 3.82 Mac shows the
real names in its model list and block titles (from the copy's renamed resources), and the Workbench's chain and
picker show the same; (2) the launch with names makes a copy (`ditto` and re-sign) and starts a few seconds later,
with no Gatekeeper or signing prompt; (3) presets are unchanged by it (names are display only: a preset stores the
models' symbolic ids), so 001 Manual Preset shows no modified dot; (4) Art packs says the Floor shows Helix names
(its record from s63) and offers a send, which is not pressed; (5) back to "Helix names · 3D" and a restart puts HX
Edit's own names back (the bundled copy, no rename).

*Floor checks (each asked first; nothing written to the Floor, nothing saved)*: Show gear as → Real names · 3D, quit
with HX Edit's own Quit, launch traced, read the names (HX Edit's model list, a block title, the Workbench) and Edit
(Nothing to Undo), then back to Helix names · 3D and a restart, and settings `showGearAs` / `realNames` read before
and after. The real-gear pictures (`real-named` / `real-plain`) need the 247 MB real-gear pack downloaded first: only if
the owner asks.

**Slice 4-11, done (code; Mac-only, bde3509).** `workbench_macos`: `_floor_ask` `use` → `_use`: `FloorActions.use`
(the launcher's FloorActions has no settings of its own, so it is `nam_catalog.save_gear_choice` on settings.json),
traced `floorLook` `use` {choice, kept}; kept → `show_options(options())`; then Art packs' state in both panes
(`_floor_refresh`); an error is `packs-action-failed` as the other asks. `options()` `realNames`: the settings'
`realNames is True`. The menu's `realNames` → `_real_names`: flips `realNames` (`save_setting`), traced `workbench`
`real-names` {on}, `show_options`, `_floor_refresh`; the Workbench stays. Nothing else: the launcher's `working_editor`
and the panes' `art_folders` already read the settings at start. README's "Not on macOS yet": "Nothing in this table:
it all runs on macOS too". Tests: `tests/test_mac_show_gear_as.py` (18: the choice and the switch through MacLayouts
with FakeView; the Mac's FloorActions writing a temporary settings.json; `working_editor` copying, renaming and
re-signing when `model_names` gives names; real names only with `realNames` true; `art_folders`' `realgear`; no Mac
hook script reads either key; the README row); `test_mac_floor_look` `test_show_gear_as_goes_to_floor_actions_then_its_state`
replaces the "not on the Mac yet" test. Shared files: none; the pane host not touched. Build signed; full suite 2010
passed. Floor checks: waiting (asked first).

**Floor run s73 (2026-12-11 21:40–21:44; slice 4-11's check, Show gear as, the owner agreed; nothing written to the
Floor, nothing saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM
Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3) before each of the three launches; launched traced from
bde3509's build. Settings before: no `showGearAs`, no `realNames`, `workbench` true.

| Check | What was done | Result |
|---|---|---|
| Before | launch 1; 001 Manual Preset (Worship - Guitar) | Workbench chain: Deluxe Comp, Minotaur, Teemah!, Volume, IR slot 3, Vintage Digital, Dynamic Plate; Edit: Nothing to Undo |
| Choose | Floor look › Art packs › Show gear as › Real names · 3D (21:41:19) | **Pass**: `floorLook` `use` `real-3d` `kept` true; settings `showGearAs` real-3d, `realNames` true; the hint "HX Edit shows the new names and pictures the next time it starts."; the Workbench menu's Real gear names switch on; no "not on the Mac yet" |
| Restart | HX Edit's own Quit (closing read ok 21:41:39), launch 2 (21:41:42; HX Edit's process at 21:41:48, the page at 21:41:58) | **Pass** (hypothesis 2): the copy made and signed, no prompt |
| Names | the Workbench; then Classic (the Unbound menu), the first Distortion block selected | **Pass** (hypothesis 1): Workbench chain "Klon Centaur", "Timmy OD" (the others have no row in `real_names.csv`); HX Edit's own block title "Klon Centaur", its Distortion list "Xotic EP Booster, Rangemaster, Klon Centaur, Timmy OD, …, Ibanez TS808, …"; Art packs shows Real names · 3D selected |
| The preset | the name, Edit | **Pass** (hypothesis 3): no modified dot; Edit: Nothing to Undo in the Workbench and in Classic |
| Art packs' headline | read | "HX Edit and your Floor show the same pictures" (hypothesis 4 **not as written**): the Floor's reading has `firmware.names` None (`floor-seen.json`: its firmware does not say which names it shows), and `packs_state` compares names only when the Floor says them (`names_off`, shared). The same on Windows with this firmware; nothing to fix here |
| Back | Workbench (the Unbound menu), Art packs › Helix names · 3D (21:42:39) | `use` `helix-3d` `kept` true; settings `showGearAs` helix-3d, `realNames` false |
| Restart | HX Edit's own Quit (closing read ok 21:42:51), launch 3 | **Pass** (hypothesis 5): Minotaur, Teemah! again; Edit: Nothing to Undo |
| Left as found | HX Edit's own Quit | Closing read ok 21:44:06; settings `workbench` true, `showGearAs` helix-3d, `realNames` false (Helix names, as before the run; the two keys are now written); nothing written to the Floor, nothing saved |

Observations: every launch here ran from a copy made in a temporary workspace (the bundled copy does not match this
Floor's profile, slice 4-1b), so a launch with names cost no extra copy. In the real-3d launch the Workbench's
picture of the Klon Centaur is the 3D render (as chosen); the real-gear pictures (`real-named` / `real-plain`, the 247
MB pack) were not tried. Slice 4-11's Floor check is done.

**Slice 4-12, scope (2026-12-11, after 4-11, the owner said continue: the Workbench menu's "Check Floor slots").** Not
in README's table, found while looking for what the Mac still answers "not on the Mac yet": the page's Unbound menu
item "Check Floor slots" (`workbench.html` 3070, `ask('menu', 'checkSlots')`) reaches `MacLayouts.workbench_action`
`menu` → `_not_here`. *Code read (Windows)*: `.pyw` 965 (`checkSlots`: "not a panel: the Workbench stays") →
`unbound_choice` 375: while the script is attached, `script.post({'type': 'checkSlots', 'payload': {}})`; the script's
`nam_sidebar.js` `checkSlots` listener (118): `namView.checkAllSlots()` (shared `nam_view.js` 2330:
`discoveryControls.requestVerification({allowWhileBrowsing: true, fresh: true})`: every permanent slot read back,
ignoring what this PC remembers, R8), traced `toneTrace` `slot-check` `check-all` | `check-all-unavailable`, and listens
again. Its progress is the slot check's usual "Checking Floor slots… n of m". *Code read (Mac)*: the launcher does not
load `nam_sidebar.js` (Windows' sidebar actions); `nam_view.js` and the slot check (`library_slot_state.js`,
`automatic_slot_discovery.js`, `native_export_observer.js`, connected with the Mac observer and waker, slice 5e-2) run
on the Mac, and `requestVerification` is the same code the automatic check uses at every start (`automaticSlotStatus`
`complete`, checked 13, in s73). Nothing listens for `checkSlots`.

*Mac way (Mac-only files)*:
1. `workbench_macos`: the menu's `checkSlots`, shown → `post('checkSlots', {})`, traced `workbench` `check-slots`; the
   Workbench stays (no `_not_here`). Out of sight: nothing.
2. `tone_macos.js` `listenCheckSlotsMac(view)`: `recv('checkSlots')` → `view.checkAllSlots?.() === true`, traced as
   `nam_sidebar.js` traces it, then listens again. The launcher's script calls it once `installNamView` has returned
   (optional: a throw is traced `slot-check` `unavailable`, the rest runs).
3. Not added: a "Check Floor slots" item in the Mac's own Unbound menu bar menu (Windows has it in Classic's HX Unbound
   button); the Workbench's menu is the one the page shows.
No offsets (the check is the shared view's), no shared file, the pane host not touched.

*Hypotheses, to check on the Floor and record*: (1) the check runs while the Workbench shows (`allowWhileBrowsing`),
traced `check-all` and then the slot check's `floorInventory` `refreshing` → `verified` with every used slot read back
(11 on this Floor); (2) nothing changes on the Floor or in the preset (reads only; Edit: Nothing to Undo).

*Floor check (asked first; reads only)*: Workbench › Unbound menu › Check Floor slots; the trace and Library ›
Floor slots before and after; Edit menu.

**Slice 4-12, done (code; Mac-only, fe85a14).** `workbench_macos`: the menu's `checkSlots`, shown → traced `workbench`
`check-slots`, `post('checkSlots', {})`; the Workbench stays; out of sight nothing. `tone_macos.js`
`listenCheckSlotsMac(view)`: `recv('checkSlots')` → `view.checkAllSlots?.() === true`, `toneTrace` `slot-check`
`check-all` | `check-all-unavailable` (Windows' words), listens again. `start-hx-edit-nam-macos.py`: the script calls
it right after `installNamView`, in its own try (`slot-check` `unavailable` on a throw). Tests:
`tests/test_mac_check_slots.py` (7: the launcher's ask, the Workbench staying, out of sight; the listener under Node,
asked twice and with a view that lacks it; its place in the composed script; no addresses);
`test_workbench_macos`'s "not on the Mac yet" test uses the launcher menu's `library` in place of `checkSlots`. Shared
files: none. Build signed; full suite 2017 passed. Floor check: waiting (asked first; reads only).

**Floor run s74 (2026-12-11 21:52–21:53; slice 4-12's check, Check Floor slots, the owner agreed; reads only, nothing
written to the Floor, nothing saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite
32.5% + NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3); launched traced from fe85a14's build.

| Check | What was done | Result |
|---|---|---|
| Before | launch; 001 Manual Preset (Worship - Guitar); the Workbench's NAM library | The start-up check complete (`floorInventory` verified 11, `automaticSlotStatus` complete, checked 13, 21:52:56); "13 of 128 slots used" (11 captures, 2 IRs); Edit: Nothing to Undo |
| Check | Workbench › Unbound menu › Check Floor slots (21:53:10), the library shown | **Pass** (hypothesis 1): `workbench` `check-slots`, `toneTrace` `slot-check` `check-all` in the same second (no "not on the Mac yet"); the slot check read every used slot back one by one (`automaticSlotStatus` `verifying`, about a slot a second), then `floorInventory` verified 11 and `complete`, checked 13, at 21:53:26 (16 s) |
| After | the library, Edit | **Pass** (hypothesis 2): "13 of 128 slots used", the same; Edit: Nothing to Undo / Nothing to Redo. Edit's other items now named IRs ("Copy IR", "Clear IRs", "Rename IR"): the read-back works through HX Edit's IR list, which keeps its focus afterwards; nothing pressed there |
| Left as found | Back to the chain; HX Edit's own Quit | Closing read ok 21:53:43; settings `workbench` true |

Slice 4-12's Floor check is done.

**Slice 4-13, scope (2026-12-11, the owner said continue: the Mac's Unbound menu against Windows' Classic "HX
Unbound" button).** *Code read (Windows)*: `NamLibrary.cs` `Choices` (1401: "Level presets…", "Floor look…", "NAM
library…", "Check Floor slots") and its options (1436–1480: "Chain pictures" HX Edit's icons / 3D gear, "Large
pictures", "Block names under them", "Glow behind them"; "Mark NAM slots"; "Real gear names (next start)"), answered
by the `.pyw`'s `unbound_choice` (368–400): `level` / `look` / `library` → `sidebar_action` (`nam_sidebar.js`: the Level
page, a look window, the sidebar library); `checkSlots` (4-12); `realNames` (4-11); `irDots` → `irNamDots` saved, the
meter's tick, `script.post('irDots', {on})` → `nam_sidebar.js` `namView.queueSidebarAction(() =>
namView.setIrDots(on))` (shared `nam_view.js` 2105: the NAM slots' marks in HX Edit's IR list redrawn); at launch
`options.irDots = irNamDots is not False` (`.pyw` 258); the chain options → `toneView.setChainArt` / `setChainOption`
(`tone_view.js`'s drawing of HX Edit's signal chain). *Code read (Mac)*: the Unbound menu (`pane_macos.js` 120,
`pane_host_macos.m` `HXUnboundMenu`) has Workbench, Focus Mode, Classic (one check among them) and Level presets…;
`MacLayouts.menu` answers those. The IR list's marks run on the Mac (`ir-marks` `marked` 11 `on` true in s73 and
s74's traces) but the launcher never passes `irDots`, so they cannot be turned off. ALL CAPTURES opens the NAM library
pane over Classic (`toneOpen` `page` `library`, s48).

*Mac way (Mac-only files)*:
1. `pane_macos.js`: the items gain, after Level presets…, a separator, "NAM library…" (`library`), "Check Floor slots"
   (`checkSlots`), a separator, "Mark NAM slots" (`irDots`, a tick) and "Real gear names (next start)" (`realNames`, a
   tick); `unboundMenu` passes `ticked` {name: bool}.
2. `pane_host_macos.m` `HXUnboundMenu`: an item `["-", ""]` is a separator; `[name, title, "tick"]` is a tick of its
   own: `checked` moves only among the others (the layouts), `ticked` sets the ticks. Compiled with `-Werror`.
3. `workbench_macos`: `menu('library')` as Level presets… (Focus Mode and the Workbench leave, the pane opens on the
   library page, `toneOpen` `page` `library`); `checkSlots` → `post('checkSlots', {})` (4-12's listener); `realNames`
   → 4-11's `_real_names`; `irDots` → `irNamDots` flipped and saved, traced, `post('irDots', {on})`; `_checked` sends
   `ticked` {irDots: `irNamDots is not False`, realNames: `realNames is True`} with the check.
4. `tone_macos.js` `listenIrDotsMac(view)`: `recv('irDots')` → `view.queueSidebarAction(() => view.setIrDots(on))`, as
   `nam_sidebar.js`; traced `ir-dots` {on, queued}. The launcher's script installs it beside 4-12's, and passes
   `irDots` (settings `irNamDots is not False`) in the view's options, as the `.pyw`.
5. **Not in it**: "Floor look…" over Classic (Windows opens a look window through `toneView.openBrowser({look})`; the
   Mac's pane opens only the library, catalog and Level pages: its own slice); the chain pictures and their options
   (`tone_view.js` draws HX Edit's signal chain through hooks in HX Edit's own code: new Mac offsets, a big slice, the
   owner is asked first).
No offsets; no shared file.

*Hypotheses, to check on the Floor and record*: (1) the new items show in the Unbound menu with the ticks as the
settings say, and HX Edit's own menus are untouched; (2) Mark NAM slots off removes the marks from HX Edit's IR list at
once (`ir-marks` `on` false), on brings them back; it is kept for the next launch; whether `queueSidebarAction` runs on
the Mac (its pump is the sidebar's) is open: if the trace says `queued` false or no `ir-marks` follows, the Mac needs
its own way onto the main thread; (3) NAM library… opens the library pane over Classic as ALL CAPTURES does; (4) Check
Floor slots and Real gear names from the menu do as 4-12 and 4-11.

*Floor check (asked first; nothing written to the Floor, nothing saved)*: the Unbound menu read; Mark NAM slots off
and on again with HX Edit's IR list shown (the marks, the trace); NAM library… from Classic; Check Floor slots from the
menu; Real gear names ticked and unticked (no restart); settings before and after.

**Slice 4-13, done (code; Mac-only, 9b285fb).** `pane_macos.js`: the items (Workbench, Focus Mode, Classic, Level presets…,
a separator, NAM library…, Check Floor slots, a separator, Mark NAM slots and Real gear names (next start) as ticks);
`unboundMenu` passes `ticked` (booleans only). `pane_host_macos.m` `HXUnboundMenu`: `["-", ""]` a separator, a third
`"tick"` makes an item a tick (`tag` 1) that `checked` leaves alone and `ticked` sets. `workbench_macos.menu`:
`library` (Focus Mode and the Workbench leave, `toneOpen` `page` `library` after `_preview_free`, the layout kept as it
is; nothing without TonePreview), `checkSlots` (`_check_slots`, shared with 4-12's Workbench item), `realNames` (4-11's
`_real_names`, then the ticks), `irDots` (`irNamDots` flipped, traced `workbench` `ir-dots`, `post('irDots', {on})`,
the ticks); `_checked` sends `ticked` {irDots, realNames} from the settings. `tone_macos.js` `listenIrDotsMac`:
`queueSidebarAction?.(() => view.setIrDots(on))`, traced `ir-dots` {on, queued}. The launcher: `view_options` adds
`irDots` (settings `irNamDots is not False`) to the view's options; the listener installed beside 4-12's. Tests:
`tests/test_mac_unbound_menu.py` (18, among them a probe app against the pane host built with `-Werror`: separators,
the check among the layouts only, ticks by name, a tick chosen as any item); `test_workbench_macos`,
`test_mac_workbench_levels`, `test_mac_workbench_launcher` follow the menu message's `ticked` and the items;
`test_mac_startup_hold`'s `nam_catalog` stand-in gains `load_settings` (`run_editor` reads the settings now; one run
errored once in it and passed three times after: not seen again); `test_mac_show_gear_as` lets `pane_macos.js` name
the item. Shared files: none. Build signed; full suite 2035 passed. Floor check: waiting (asked first).

**Floor run s75 (2026-12-11 22:04–22:08; slice 4-13's check, the owner agreed; nothing written to the Floor, nothing
saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not
stock 3.80. `ioreg` saw the Floor (3); launched traced from 9b285fb's build. Settings before: `workbench` true,
`irNamDots` unset, `realNames` false.

| Check | What was done | Result |
|---|---|---|
| The menu | `app_menu` list of Unbound; later the menu open on screen | **Pass** in part (hypothesis 1): Workbench, Focus Mode, Classic (checked), Level presets…, a separator, NAM library…, Check Floor slots, a separator, Mark NAM slots, Real gear names (next start); HX Edit's own menus as before. **But Mark NAM slots showed no tick** though `irNamDots` unset means on |
| The marks | Classic (Unbound › Classic), HX Edit's IRs tab | NAM slots 1–11 marked (purple), the two IRs (30, 31) plain; `ir-marks` `marked` 11 `on` true |
| Mark NAM slots | Unbound › Mark NAM slots | **Fail**: no `ir-dots` traced, `irNamDots` unchanged; HX Edit's own About window ("Helix Floor 3.80", "HX Edit Unbound 3.82") opened instead, which then disabled the menus (the background tool read the ticks as disabled). Closed with its CLOSE; pressed again on screen: About again, nothing of ours. **Cause**: the tick items were the only ones with `tag` 1 (slice 4-13's way of knowing a tick); HX Edit 3.82 Mac answers a menu item by its tag (1 = About, most likely its own command number; its `-[AppDelegate validateMenuItem:]` is the only validation in the binary), so neither the item's action nor its tick state is ours while it carries that tag |
| Real gear names | Unbound › Real gear names | Not pressed (the menu disabled by the About window at the time; the same tag) |
| Check Floor slots | Unbound › Check Floor slots (22:06:07) | **Pass** (hypothesis 4): `workbench` `check-slots`, `slot-check` `check-all` |
| NAM library… | Unbound › NAM library… from Classic (on screen) | **Pass** (hypothesis 3): the library pane over HX Edit's panel (the three captures); closed with its ✕ |
| Left as found | Edit; Unbound › Workbench; HX Edit's own Quit | Edit: Nothing to Undo; closing read ok 22:08:11; settings `workbench` true, `irNamDots` unset, `realNames` false |

Full-screen control was asked for (and given) once, to see the menu and the About window: the background tool could
not press a menu item while the About window was open. Hypothesis 2 (the marks off and on at once) not reached.

*Fixed (Mac-only, af24175)*: `pane_host_macos.m` `HXUnboundMenu` keeps the ticks' names in a set of its own (`ticks`); every
item keeps tag 0; `checked` and `ticked` choose by that set. Test first (`test_mac_unbound_menu`
`test_no_item_carries_a_tag`, failing before: the probe saw the two ticks tagged). Build signed; full suite 2036 passed. Floor check again: asked first.

**Floor run s76 (2026-12-11 22:12–22:14; slice 4-13's check again on af24175's build, the owner agreed; nothing written
to the Floor, nothing saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% +
NAM Pedal 7.5%), not stock 3.80. `ioreg` saw the Floor (3); the slot check verified 11 at 22:13:01. Settings before:
`workbench` true, `irNamDots` unset, `realNames` false.

| Check | What was done | Result |
|---|---|---|
| The marks | Classic (Unbound › Classic), HX Edit's IRs tab | NAM slots 1–11 marked (purple); `ir-marks` `marked` 11 `on` true |
| Mark NAM slots off | Unbound › Mark NAM slots (background) | **Pass** (hypothesis 2): `workbench` `ir-dots` `on` false, `toneTrace` `ir-dots` `queued` true, `ir-marks` `marked` 0 `on` false, all at 22:13:12; slots 1–11 plain on screen at once; `irNamDots` false. The sidebar pump runs on the Mac |
| Mark NAM slots on | the same | **Pass**: `ir-dots` `on` true, `queued` true, `ir-marks` 11 `on` true (22:13:28); purple again; `irNamDots` true |
| Real gear names | Unbound › Real gear names (background), then unticked from the menu open on screen | **Pass**: `real-names` `on` true (22:13:36), then `on` false (22:13:54); `realNames` true then false. No About window (s75's fault gone) |
| The ticks | the menu open on screen (full-screen control asked for once, given, released) | **Pass** (hypothesis 1): Classic checked among the layouts; Mark NAM slots and Real gear names both ticked while on; Real gear names unticked after, Mark NAM slots still ticked, Classic still checked |
| Left as found | Edit; Unbound › Workbench; HX Edit's own Quit | Edit: Nothing to Undo; closing read ok 22:14:15; settings `workbench` true, `irNamDots` true (was unset: the same, marks on), `realNames` false, `showGearAs` helix-3d |

NAM library… and Check Floor slots passed in s75 and are unchanged by the fix. **Slice 4-13 passes.**

### Slice 4-14, scope: Floor look… over Classic

What Windows has: the Classic HX Unbound button's "Floor look…" (`NamLibrary.cs` `Choices`, between Level presets… and
NAM library…) → the `.pyw`'s `unbound_choice('look')` → `nam_sidebar.js` `toneView.openBrowser({look: true,
dockPanel})` → `TonePreview` opens with `look` (`initial_look`) and runs `look_open`: its own window ("Floor look · HX
Unbound", `presentation` floating, as Level), the capture pictures, the backgrounds, Save for the Floor, and Art packs.
A session already open is told `toneFocus` `page` `look`, and its page comes up (`TonePreview.receive`).

The Mac: the pane opens only library, catalog and Level (`tone_macos.js` `toneLibraryOpen`, `listenOpen`). Everything
the page does is shared and already runs on the Mac (TonePreview's look page, `floor_store`, the Workbench's Floor look
uses the same files) except one thing: Art packs' Send to Floor, Apply now and Check the Floor again on this page go to
`TonePreview`'s own `floor_send.FloorActions`, made with Windows' defaults (`relaunch_command()`, this launcher's
Python command line; `close_after` 1.5 → `close_hx_edit`, Windows' `WM_CLOSE`, `False` here). On the Mac they must go
the Mac's way (`MacLayouts._hand_over`: the Mac's relaunch, then HX Edit's own Quit through the script's `editorQuit`).

1. `pane_macos.js`: "Floor look…" (`look`) before NAM library….
2. `workbench_macos.menu('look')`: as `library` (4-13): Focus Mode and the Workbench leave, then `_preview_free(…
   toneOpen {page: 'look'}, keep_pane=True)`; nothing without TonePreview. `receive` `toneFree` takes `page` `look` too.
3. `tone_macos.js`: `toneLibraryOpen(…, page 'look')` → `toneStart` with `library: true, look: true`, `toneFocus` /
   `toneFree` with `page` `look`; `listenOpen` takes `page` `look` (the library's dock panel, as library).
4. `tone_browser_macos.py` `MacToneBrowser`: the page's `floorSend` / `floorApply` / `floorCheck` are not handed to
   TonePreview; they go to `hand_over(kind)` given by the launcher (`MacLayouts.look_hand_over`: the Workbench's own
   FloorActions and `_hand_over`, traced `floorLook` `look-hand-over`). Without one they go nowhere (traced), never
   to Windows' defaults. Everything else the page asks (Save, the defaults, art downloads, Show gear as, Done on
   restart) stays TonePreview's: it does not touch HX Edit's link.
5. **Not in it**: the chain pictures (new offsets, the owner is asked first). The page's own status line after a
   hand-over (TonePreview's `status`): HX Edit quits ~1.5 s later and the send window shows its own progress.
No offsets; no shared file (`tone_preview.py`, `floor_send.py` unchanged).

*Hypotheses, to check on the Floor and record*: (1) Unbound › Floor look… from Classic opens the Floor look page in
its own window (the capture pictures and backgrounds, Art packs' headline) as Level presets… does; (2) with the
library pane open, Floor look… brings its page up in the same session (`toneFocus` `look`); (3) closing it leaves
HX Edit as it was (Nothing to Undo). Send / Apply / Check are not pressed in the check (a Floor write and a quit):
their route is tested off the Floor; one press later only if the owner asks.

*Floor check (asked first; nothing written to the Floor, nothing saved)*: Classic, Unbound › Floor look…, the page
read and closed; NAM library…, then Floor look… over it; Edit menu; settings before and after.

**Slice 4-14, done (code; Mac-only, a6cb8fc).** As the scope: `pane_macos.js` "Floor look…" (`look`) before NAM library…;
`workbench_macos.menu('look')` as `library`, `toneFree` takes `look`, `look_hand_over(kind)`; `tone_macos.js`
`toneLibraryOpen` / `listenOpen` page `look`; `MacToneBrowser` `hand_over` (`HAND_OVERS`); the launcher's
`make_browser` passes `layouts.look_hand_over`. Tests: `tests/test_mac_floor_look_page.py` (16);
`test_mac_unbound_menu` (the item), `test_mac_tone_free` (`look` is now freed; its unknown-page case uses another
name). Shared files: none. Build signed; full suite 2052 passed. Floor check: waiting (asked first).

**Floor run s77 (2026-12-11 23:13–23:14; slice 4-14's check, the owner agreed; nothing written to the Floor, nothing
saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not
stock 3.80. `ioreg` saw the Floor (3); launched traced from a6cb8fc's build; the slot check verified 11 at 23:13:48.
Settings before: `workbench` true, `irNamDots` true, `realNames` false, `showGearAs` helix-3d, `floorLook` {}.

| Check | What was done | Result |
|---|---|---|
| Floor look… from Classic | Unbound › Classic, Unbound › Floor look… | **Pass** (hypothesis 1): the Floor look page over HX Edit's panel: "11 User IR slots hold a NAM capture" with each one's picture, Backgrounds, Use the defaults, the Look / Art packs tabs, "Floor up to date", Save for the Floor, Close. Art packs (read only): "HX Edit and your Floor show the same pictures", read from the Floor at 23:13. Closed with its Close: HX Edit's panel back |
| Over the library | Unbound › NAM library…, then Floor look… | **Pass** (hypothesis 2): the library pane (the three captures), then its page turned to Floor look in the same pane, with its status line; closed with Close |
| Left as found | Edit; Unbound › Workbench; HX Edit's own Quit | **Pass** (hypothesis 3): Edit: Nothing to Undo; settings as before (`floorLook` {} unchanged); closing read ok 23:14:45 |

The page sits over HX Edit's panel, as Level presets… does on the Mac (TonePreview's `presentation` floating), not
in a window of its own as on Windows. Send / Apply / Check not pressed (their route is tested off the Floor).
**Slice 4-14 passes.**

### Slice 4-15, scope: the chain pictures (a big slice: new HX Edit offsets; the owner is asked before any code)

What Windows has (`tone_view.js` "Signal-chain pictures", settings `chainModelArt`, `chainLarge`, `chainNames`,
`chainGlow`; the HX Unbound menu's Options): each block in HX Edit's own signal chain shows its model's 3D render
(`CHAIN_<model picture>.png`; a NAM block the picture chosen for its slot's capture, `CHAIN_NAMCAP_<icon>.png`; a
bypassed block `CHAIN_OFF_…` with a dimmed label), optionally large (`CHAINL_`, 85 × 70, the widget grown to the
block's height; with or without a glow, `CHAINP_`; names on or off), the selected large block outlined its own way,
the hover buttons moved beside the picture. The pictures are shared and already made (`src/helix_model_icons/chain*`,
427 each; `src/nam_capture_icons/chain`, 108; `make_chain_pictures.py`). On Windows `nam_catalog.patch_chain_art`
copies them into the copy's `res/icons_models/`, and HX Edit's image cache finds them by name.

**Windows' hooks and the Mac's candidates** (the Mac binary keeps C++ symbols; each candidate is a name to confirm by
its instructions before it is used, as every Mac offset is):

| Windows (`tone_view.js`) | What it is | Mac candidate (symbol) |
|---|---|---|
| `0x40ae70` (hooked) | a chain item's refresh: picture, label, colour | `HXSFVItem::update(bool)` |
| `0x40b790` (hooked, called) | label colour and picture opacity (bypassed 0.66) | `HXSFVItem::updateTextColorAndImageOpacity(bool)` |
| `0x40a780` (replaced) | a model block's tile and outline, drawn before the picture | `HXSFVItem::drawAmpFxBlock(XGDrawContext*) const` |
| `0x40ac90` (hooked), `0x40c12c` / `0x40c1e5` | the rect the bypass / delete buttons are placed by | `HXSFVItem::getIconRect(bool) const`, `HXSignalFlowView::showButtonsForItem(HXSFVItem*)` |
| `0x40adc0` | the replace highlight (puts the stock size back) | `HXSFVItem::setHighlighted(bool, bool)` |
| icon vtable `+0x18` | the picture widget's setImage | `XGImageWidget::SetImage(XGImage*, bool)`, `SetOpacity(float, bool)` |
| icon vtable `+0x38`, `0x3b8a60`, `0x3b5e00` | the widget's bounds, its layout | `XGWidget::SetRect(XGRect const&, bool)`, `GetRect`, `GetBoundsRect` |
| `0x37d2f0`, `0x37d3e0` | the image cache, an image by file name | `XGImageDB::GetInstance()`, `XGImageDB::GetNamedImage(char const*)` |
| item `+0x80` / `+0x88` / `+0x8c` / `+0x90`, SFObj `+0x1c` / `+0x24`, ModelObj `+0x18` / `+0x24` | the picture widget, the block's own and previewed object, the label colour, bypassed, the model record, its picture file, its id | to read from the Mac functions above (arm64 field offsets differ) |

**The deciding unknown: can HX Edit on the Mac show an added picture at all?** Its pictures are not loose files: they
are packed in `Resources/main.imb` (4.3 MB). `XGImageDB::GetNamedImage` hashes the name into a table of entries
registered at start (`XGImageDB::ReadImageBundleFile`), compares names, and reads the PNG bytes through
`XGFileReader` (`GetFileSize`, `ReadBytes`) into `XGImage::CreateFromPNGFileData`. So either (a) the copy's
`main.imb` is rebuilt with the chain pictures added (its format to read first; the copy only, as the catalogs are),
or (b) the hook makes the image itself from the PNG's bytes (`XGImage::CreateFromPNGFileData`, a public symbol) and
keeps it, asking `XGImageDB` for nothing. (b) needs no change to HX Edit's files and is the likely way; (a) would also
give the Mac "Show gear as" pictures in HX Edit's own lists (Windows' `icons_models` swap), which the Mac lacks today.

**Evidence plan (no code into the app until the owner agrees; each step recorded with its instructions):**
1. `GetNamedImage`'s lookup order and `main.imb`'s entry layout (offline: `otool`, the file itself), to settle (a) or (b).
2. `HXSFVItem::update` and `updateTextColorAndImageOpacity`: where the picture widget is set and how the item reaches
   its `SFObj` (the block's own and a previewed one) and that object's model record and picture file name.
3. A throwaway probe on the Floor (asked first; no edit): the hook on `update` only traces each block's model picture
   name and the widget it uses, while the owner's preset is shown; nothing is drawn.
4. Then, split into its own slices, each with its Floor check:
   - **4-15a**: the 3D pictures at HX Edit's size (on / off, bypassed dimmed, NAM blocks by their slot's capture),
     a tick "3D pictures in the chain" in the Unbound menu (settings `chainModelArt`, as Windows);
   - **4-15b**: Large pictures (the widget's rect, the glow choice, names on or off);
   - **4-15c**: the selected large block's outline and the hover buttons beside it (`drawAmpFxBlock`, `getIconRect`).
No shared file expected (`tone_view.js` is Windows-only; the Mac's own goes in a Mac script; `nam_catalog`'s picture
lists are read, not changed). Size: each of 4-15a/b/c is about the size of 4-5 (Levels); 4-15a's step 1–3 decide it.

**Slice 4-15, evidence steps 1–2 (offline, 2026-12-11; the owner agreed; HX Edit 3.82 arm64, `otool -tV`, `nm -m`,
`lldb memory read` of the file; nothing run).** Addresses are the binary's own (base `0x100000000`); the Mac script
will name each by its symbol and check its first instructions before hooking, as the other Mac hooks do.

| What | Evidence (instruction) | Reading |
|---|---|---|
| `XGImageDB::GetNamedImage(char const*)` `0x10055c390` | `0x10055c3e0`–`0x10055c400` hash `h = h·16 + c`, `& 0x7f`; `0x10055c410` `ldr x21, [x20, w21, uxtw #3]`; `0x10055c44c` `strncmp(name, entry, 0x7f)`; `0x10055c438` next at entry `+0x98` | 128 buckets of registered entries; a name never registered gives NULL (`0x10055c590`) |
| its loading | `0x10055c4c4` entry `+0x80` (its folder), else `0x10055c4cc` the DB's `+0x400`; `0x10055c4dc`–`0x10055c51c` folder + delimiter + name; `0x10055c528`–`0x10055c564` `XGFileReader` reads the file; `0x10055c570` `ldp w2, w3, [x21, #0x88]`; `0x10055c57c` `XGImage::CreateFromPNGFileData`; `0x10055c580` kept at entry `+0x90` | a registered entry's PNG is read from a plain file the first time it is asked for, and kept |
| `XGImageDB::AddNamedImage(char const*, unsigned, unsigned)` `0x10055c26c` | `0x10055c2c4` a `0xa0` entry; `0x10055c2d4` name (≤ `0x7f`); `0x10055c2dc`–`0x10055c2f4` entry `+0x80` = a copy of the DB's folder `+0x400` now; `0x10055c308` `+0x88`, `+0x8c` = the two numbers; `0x10055c30c` image and next cleared | a name can be registered at run time; its file is looked for in the folder current **when it is added** |
| `XGImageDB::SetImageFolder(char const*)` `0x10055c1a4`, `GetImageFolder() const` `0x10055cd20` | `0x10055c1ec` `str x0, [x20, #0x400]` | the folder can be set, the entries added, and the folder put back |
| `HXModelCatalog::ModelObj::getImage() const` `0x1006fd238` | `0x1006fd248` cached at ModelObj `+0x38`; `0x1006fd260`–`0x1006fd26c` `GetNamedImage([[ModelObj+0x30]+0x10])` | a model's picture is HX Edit's own image by the name at `[ModelObj+0x30]+0x10` (Windows: ModelObj `+0x18`) |
| `HXSFVItem::update(bool)` `0x10026dad4` | `0x10026db00`–`0x10026db08` block = item `+0xc0` (a previewed one) else `+0xb8` (Windows `+0x8c` / `+0x88`); `0x10026dbd8` ModelObj = block `+0x30`; `0x10026dbf4`–`0x10026dc04` the picture widget item `+0xa8`, its vtable `+0x38`; `0x10026dc08`–`0x10026dc1c` `SetVal(widget, [block+0x20] + 1)`; `0x10026db9c`–`0x10026dba8` label colour item `+0xc8` (Windows `+0x90`); `0x10026de04` then `updateTextColorAndImageOpacity` | the place to put the chain picture: right after `update`, on widget item `+0xa8` |
| `XGImageWidget` vtable `0x100a96da8` | `lldb memory read 0x100a96df0` (vtable + `0x10` + `0x38`) = `0x1005b0f94` `XGImageWidget::SetImage(XGImage*, bool)`; `+0x40` = `SetImageIndex(int, bool)` | the call at `0x10026dc04` is `SetImage` |

**Settled (step 1): way (b′), not a `main.imb` rebuild.** The chain pictures stay in a folder of the copy (made from the
shared `helix_model_icons/chain*` and `nam_capture_icons/chain*`, as Windows' `patch_chain_art` copies them); once,
before HX Edit draws, the script sets the image folder to it, registers each `CHAIN*` name with `AddNamedImage`, and
puts the folder back. HX Edit then finds them by name through its own `GetNamedImage`, as on Windows; no HX Edit file
changes. **Open, for step 3's probe**: (i) `SetVal(widget, bypassed + 1)` picks a frame of an indexed picture: what
the two numbers of a model picture's entry are (its columns and rows, likely), so the `CHAIN_` pictures are made or
registered with the frames HX Edit expects (a single picture may need `1, 1` and its index set back to 0, or two
frames, on and off); (ii) the block's bypassed flag (Windows SFObj `+0x1c`; here `+0x20` is the value given to
`SetVal`); (iii) a NAM block's slot, for its capture's picture (the Mac's `targetBinding` already reads it for the
Workbench). The probe (asked first; traces only): per block drawn, the model picture name, `[block+0x20]`, the
widget's image entry's two numbers (`GetImageSource`), and the folder `GetImageFolder` gives.

**Floor run s78 (2026-12-11 23:18–23:20; slice 4-15 step 3, the trace-only probe, the owner agreed; nothing drawn,
nothing edited, nothing saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5%
+ NAM Pedal 7.5%), not stock 3.80. A TEMP-TRACE `probeChainMac` in `tone_macos.js` (every address by its symbol)
attached after `HXSFVItem::update(bool)` and traced, per block with a model (40 at most): the block's bytes, the
model's bytes and picture name, the widget's value and image, that image's `XGImageDB` entry (its name, two numbers,
folder). Two launches (23:18:14: the first 40 refreshes came before the preset had models, so the probe was narrowed
to blocks with one; 23:19:10). Read: 001 Manual Preset (Worship · Guitar), the Workbench showing Deluxe Comp on,
Minotaur bypassed, Teemah! bypassed, Volume on, the NAM A2 Lite block on (IR slot 3), Vintage Digital bypassed,
Dynamic Plate on. Edit: Nothing to Undo; HX Edit closed by its own Quit; settings unchanged. The probe was then taken
out (no TEMP-TRACE left), the app built again and signed, the full suite 2052 passed.

| Read | Result |
|---|---|
| A model block's picture | the widget holds the **category** picture (`FX_HX_Category_Distortion.png`, …), entry numbers `[1, 1]`, from the copy's `Contents/Resources/icons_category`; `XGWidget::GetVal` 0 |
| Its model's picture name (`[[ModelObj+0x30]+0x10]`) | `FX_HX_DIST_Minotaur.png`, `FX_HX_DIST_Teemah.png`, `FX_HX_DYN_DeluxeComp.png`, `VOL_HX_VolumePedal.png`, `FX_HX_DELAY_VintageDelay.png`, `FX_HX_REVERB_DynamicPlate.png`; the NAM block `AMP_HX_GTR_Line6Clarity.png` (the NAM build's block keeps a stock model's record: told by its id, as Windows' `NAM_MODEL_ID`) |
| Bypassed | block `+0x24` is 1 on exactly the three bypassed blocks, 0 on the four that are on (Windows SFObj `+0x1c`); `+0x20` (`SetVal`'s value − 1) is 0 on all |
| Inputs, outputs | strips: `icon-inputs_%18.png` `[18, 1]`, `icon-outputs_%14.png` `[14, 1]` from `icons_models`, the value the input's number; split / join have no image entry |
| Label colour | item `+0xc8`, RGBA (Distortion `f5901eff`, Dynamics `ddcc00ff`, Amp `dd1111ff`, I/O `989898ff`) |
| `GetImageFolder` after start | NULL (each entry keeps its own folder) |

*Offline, after the run*: who registers the loose pictures. HX Edit's start walks `Resources` with
`AddResourcesCallback(L6String const&, L6String const&, bool, void*)` (`0x1000eb540`…): a file ending `imb`
(`0x1000eb698`) goes to `XGImageDB::AddImageBundle` (`0x1000eb7d8`); one ending `png` (`0x1000eb78c`) sets the image
folder to its own (`0x1000eb8dc` `SetImageFolder`) and is registered by its name (`0x1000eb994` `AddNamedImage`), its
frame count from a `_%NN` in the name (`0x1000eb950` `strtoul`). The copy's `Resources/icons_models` holds 433 loose
PNGs (the model pictures; `main.imb`, `cmd_center_icons.imb`, `icons_global_eq.imb` beside them).

**So the chain pictures need no loading hook at all**: copied into the copy's `Contents/Resources/icons_models` before
it starts (`nam_catalog.patch_chain_art`, shared, given that folder's parent as on Windows' `res`), HX Edit registers
them itself, one frame each, and `XGImageDB::GetNamedImage` finds them by name, as Windows' image cache does. The
script only puts them on the widget after `update` (`XGImageWidget::SetImage`, `SetImageIndex(0)`), as `tone_view.js`
does after `0x40ae70`. A side finding, its own slice if the owner wants it: the same copy step can put the 3D renders
in HX Edit's own lists on the Mac (Windows' `icons_models` swap, `nam_catalog.patch_model_art`), which the Mac lacks.

**4-15a, what its code would be (asked first)**: the launcher copies the chain pictures into the copy
(`patch_chain_art`) and passes `chainArt` / `chainArtFiles` as the `.pyw` does; a Mac script hooks after
`HXSFVItem::update` and before `updateTextColorAndImageOpacity` (picture: `CHAIN_` / `CHAIN_OFF_` + the model's
picture name, by block `+0x24`; a NAM block: its slot's capture through `targetBinding`), the label dimmed when
bypassed; the Unbound menu's tick "3D pictures in the chain" (`chainModelArt`). New Mac symbols: `HXSFVItem::update`,
`HXSFVItem::updateTextColorAndImageOpacity`, `XGImageDB::GetInstance`, `XGImageDB::GetNamedImage`,
`XGImageWidget::SetImage`, `XGImageWidget::SetImageIndex`, `HXModelCatalog::ModelObj::getID`; fields item `+0xa8`,
`+0xb8`, `+0xc0`, `+0xc8`, block `+0x24`, `+0x30`, ModelObj `+0x30` → `+0x10`, each cited above.

**Slice 4-15a, done (code; Mac-only, 6e634d1).** `prepare_editor_macos.prepare_editor` runs
`nam_catalog.patch_chain_art(resources)` before signing (the bundled copy at build time; a copy made at launch from the
app's `helix_model_icons/chain`, `chain_off`, now in the build's `DATA_FOLDERS`; the capture ones are in
`nam_capture_icons`): the bundled copy's `icons_models` holds 2675 `CHAIN*` pictures (34 MB with HX Edit's own; the
large sets too, as Windows, for 4-15b). New `src/chain_macos.js` (last of `VIEW_SCRIPTS`; in `DATA_FILES`):
`chainPictureMac` (a model's `CHAIN_` / `CHAIN_OFF_`, a NAM block's `CHAIN_NAMCAP_<icon>` only, a file the copy has),
`chainLabelMac` (the label dimmed to 0.55 while bypassed, the category's put back), `chainSlotMac` (a NAM block's slot
from the preset tree's `Index`); `installChainMac(namView, {chainArt, chainArtFiles})`: every name checked first
(`macSymbols.check`), hooks through `macAttach`: `updateTextColorAndImageOpacity` on entry and `update` on leave call
`look(item)` (the label at item `+0xc8`, then the picture by `XGImageDB::GetNamedImage`, retained once, through
`XGImageWidget::SetImage` on item `+0xa8`); `recv('chainArt')` → `queueSidebarAction` → every remembered item still
an `HXSFVItem` with the same block: `update`, `look`, `updateTextColorAndImageOpacity`; traced `chain-art`
(`installed`, `choice`, the first 8 blocks: name, DSP, id, file, bypassed, shown). Launcher: `view_options(…,
resources)` adds `chainArt` (settings `chainModelArt is True`) and `chainArtFiles` (`chain_art_files`), the install
optional after the view. `workbench_macos.menu('chainArt')` flips `chainModelArt`, traces `chain-art`, posts
`chainArt`; `_checked` ticks it. `pane_macos.js`: "3D pictures in the signal chain" (a tick) after Mark NAM slots.
The seven symbols are added to `tests/fixtures/hx-edit-3.82-macos-arm64.symbols` (offsets from `nm`), and
`chain_macos.js` to `test_native_mac`'s scripts. Tests: `tests/test_mac_chain_pictures.py` (13); the menu, the
launcher's script list (three tests counted from its end) and `test_mac_startup_hold`'s stand-in follow. Shared files:
none. Build signed; full suite 2065 passed.

*Hypotheses, to check on the Floor and record*: (1) the tick off at start: HX Edit's chain as before; (2) ticked: each
model block shows its 3D render at once, bypassed ones dimmed with a dimmer label, the NAM block its capture's
picture (trace `chain-art` `shown` true; the block name `blockN` and DSP read right, else the NAM block keeps HX
Edit's own); (3) a bypass toggled swaps the picture (not done in the check: an edit); (4) unticked: HX Edit's own
pictures and labels back at once; (5) Nothing to Undo throughout, nothing in the preset changed.

*Floor check (asked first; nothing edited, nothing saved)*: Classic; Unbound › 3D pictures in the signal chain on,
the chain read on screen and in the trace; off again; Edit menu; settings before and after (`chainModelArt` back off).

**Floor run s79 (2026-12-11 23:59 – 12-12 00:01; slice 4-15a; nothing edited, nothing saved).** The owner's Floor runs
the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix connected (3),
traced launch, inventory verified (11 slots), `chain-art installed on:false`. Classic; Unbound › 3D pictures in the
signal chain on; off; Workbench; HX Edit's own Quit.

| Hypothesis | Seen |
|---|---|
| (1) off at start: HX Edit's chain | yes: category pictures, as s78 |
| (2) on: renders at once, bypassed dimmed with a dimmer label | yes for every model block: Deluxe Comp, Minotaur (bypassed, dimmed), Teemah! (bypassed), Volume, Vintage Digital (bypassed), Dynamic Plate; labels of the bypassed dimmer. Trace: `choice on:true queued:true`, `block0 dsp 0 HD2_CompressorDeluxeComp shown:true`, `block1 dsp 0 HD2_DistMinotaur bypassed:true shown:true` (the block name and DSP read right) |
| (2) the NAM block its capture's picture | **no**: the NAM A2 Lite block (slot 3) kept HX Edit's own Amp picture. Cause (offline): the preset tree nam_view.js reads carries no `Index` (no script reads one from it; Focus and the tone page read the slot by `peekSlot`). The trace did not reach it: each refresh calls the hook up to four times, spending the 8 reports on two blocks |
| (4) off: HX Edit's own back at once | yes, pictures and labels |
| (5) Nothing to Undo; nothing changed | yes; settings after: `chainModelArt` false (was unset), workbench true, the rest unchanged |

Fix (Mac-only, after s79): `installChainMac(view, options, slotOf)`, installed after the tone view with
`(dsp, name) => targetBinding.peekSlot(toneView.editor(), dsp, name)`; `chainSlotMac` checks the read value; the trace
reports each block/picture/bypass once (24 at most) with the NAM block's `slot` and `capture` icon. Suite 2065 passed,
build signed. To check on the Floor: the NAM block's picture (asked first).

**Floor run s80 (2026-12-12 00:06 – 00:08; slice 4-15a after 9b04604; nothing edited, nothing saved).** The owner's Floor
runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix connected
(3), traced launch, inventory verified (11 slots). Classic; the tick on; off; Workbench; HX Edit's own Quit.

| Seen | |
|---|---|
| Every model block, one trace line each | `block0` Deluxe Comp `CHAIN_FX_HX_DYN_DeluxeComp.png`, `block1` Minotaur `CHAIN_OFF_…Minotaur.png` (bypassed), `block2` Teemah! `CHAIN_OFF_…`, `block3` Volume, `block5` Vintage Digital `CHAIN_OFF_…VintageDelay.png`, `block6` Dynamic Plate; all `shown: true`, on screen as s79 |
| The NAM block | `block4 dsp 0 HD2_AmpNAMLite slot 3 capture null picture null`: the slot now read right (`peekSlot`); slot 3 holds "TF JTM50 3 - Normal", which this PC's NAM library does not have (`catalog.json`: 3 captures, not it; `floor-memory.json` slot 3), so no capture picture is known and HX Edit's own Amp picture stays, as Windows does (`knownCaptures` from the same `installedCaptures`) |
| Off | HX Edit's own pictures and labels back at once |
| Edit; settings | Nothing to Undo; `chainModelArt` false, workbench true, the rest unchanged |

**Slice 4-15a passes.** A NAM block playing a library capture is not seen on the Floor here (none of the library's
three is in the loaded preset's block); its path is the one the trace now shows reaching `installedCaptures`.
Next, not unasked: 4-15b (large pictures, glow, names), 4-15c (outline, hover buttons).

### Slice 4-15b: large pictures, block names, glow (the owner: "Write 4-15b")

**Evidence (offline, 2026-12-12; HX Edit 3.82 arm64, `otool -tV`, `nm -m`; nothing run).** Addresses are the
binary's own; the script names each by its symbol.

| What | Evidence (instruction) | Reading |
|---|---|---|
| `HXSFVItem::HXSFVItem(unsigned, XGSize const&, SFObj const*, unsigned)` `0x10026d7c4` | `0x10026d80c` `XGPanelWidget` constructor; `0x10026d898` size `0x1f` (a model block with a name; `0x10026d854` `0xf` split / join, `0x10026d874` `0x25` I/O); `0x10026d8c8` `XGImageWidget` (`'icon'`) of that square, `0x10026d8cc` kept at item `+0xa8`; `0x10026d8e0`, `0x10026d8f4` `SetRelativeXPos`, `SetRelativeYPos` 50; `0x10026d904` scale mode 2; `0x10026d970` `XGTextWidget` (`'text'`, font `0xb`) kept at `+0xa0` (`0x10026d974`), `0x10026d988`–`0x10026d9b0` anchored on three sides; `0x10026da2c` a status `XGImageWidget` at `+0xb0`, a child of the picture | the item is a widget holding a centred picture widget and a label pinned below, as on Windows (31 × 31, anchors 50 / 50) |
| `XGWidget::GetRect() const` `0x1005141ec` | `0x1005141ec`–`0x1005141fc` the widget's data `+0x68` (its native peer's `+0x68` when `+0x100` is set), `0x1005141fc` returns data `+0x4` | → its rect in the parent |
| `XGWidget::SetRectNS(XGRect const&, bool)` `0x100515a18` (from `SetRect` `0x1005159f4`) | `0x100515a6c`–`0x100515aa0` compares the new rect's `+0`, `+4`, `+8`, `+0xc` (`ldr w`) with data `+4`…`+0x10` | `XGRect` is four int32: left, top, right, bottom |
| `XGWidget::AutoLayout(bool)` `0x100513448` | `0x100513484` `ldr w9, [x8, #0xd8]` (relative X), `0x10051348c`–`0x1005134a4` `·` the parent's width `/ 100` (`0x51eb851f`); `0x1005134ac` relative Y | places the widget again by its anchors: a picture resized stays centred (Windows `0x3b5e00`) |
| `XGWidget::AutoLayoutChildren(bool)` `0x100516500` | `0x100516524`–`0x100516558` walks the children list at data `+0x20` | the label follows a grown block |
| `updateTextColorAndImageOpacity` | `0x10026e964` `XGImageWidget::SetOpacity`; `0x10026e968` the label `+0xa0`, `0x10026e978` `XGTextCell::SetTextColor` from the colour at `+0xc8` | an alpha 0 written at `+0xc8` before it runs draws no name (Windows' "Block names" off) |
| `HXSFVItem::showNameLabel(bool, bool)` `0x10026eb8c`, `checkShowNameLabel(bool)` `0x10026e9a0` | `+0xce` (asked), `+0xcd`, `+0xcf` decide whether the label is shown | HX Edit's own name rule; left alone |
| The copy's sets | `CHAINL_` 85 × 70 px (427 + 108 capture), `CHAINP_` (no glow), `CHAINL_OFF_` | as Windows; HX Edit's own model pictures are 128 px for a 31 pt widget (Retina), so ours (38 px small, 85 px large for 68 pt) may look softer on Retina: to look at on the Floor |

**Done (code; Mac-only, 239ee4b).** `chain_macos.js`: `chainSizedMac` (Windows' `chainSet`: `CHAINL_`, or `CHAINP_`
when on without the glow, a bypassed one always `CHAINL_OFF_`), `chainLargeSizeMac` (the 68 × 56 box, scaled by
`min(1, (w − 36) / 68, h / 56)`), `chainLabelMac(…, unnamed)` (alpha 0); `sizePicture`: the block grows 2 above and
below (`SetRect`, `AutoLayoutChildren`), the picture takes the box (`SetRect`, `AutoLayout`), all put back when not
large (its own size remembered); a `resizing` guard keeps the hooks out of our own layout calls;
`recv('chainOption', {name, on})` → `queueSidebarAction` → drawn again; the install trace names the three choices.
`workbench_macos`: `CHAIN_CHOICES`, `chain_choices(settings)` (large and names on unless turned off, glow off unless
turned on: the .pyw's), `menu(name)` flips one, traces `chain-option`, posts `chainOption`; the menu's ticks.
`pane_macos.js`: "Large pictures in the signal chain", "Block names under large pictures", "Glow behind them". Launcher:
`view_options` adds the three, `CHAIN_OPTIONS` passes them to `installChainMac`. Four symbols added to the fixture.
Tests: `test_mac_chain_pictures.py` 17; the menu tests follow. Suite 2069 passed; build signed.

Note: with large on by default (as Windows), turning the pictures on shows the large ones at once.

*Hypotheses for the Floor*: (1) pictures on (large, named, no glow): each model block's large picture centred on the
cable, its name below, the block's row unchanged (or HX Edit's layout puts the block back: the picture stays large);
(2) Glow behind them: the glow appears behind the gear on blocks that are on; (3) Block names off: the names go, on
again they come back; (4) Large off: the small pictures as s80, every size put back; (5) pictures off: HX Edit's own
chain exactly; Nothing to Undo; settings put back (the three ticks as found). Not covered: the hover buttons over a
large picture (4-15c), Retina sharpness (looked at, not changed).

**Floor run s81 (2026-12-12 00:23 – 00:26; slice 4-15b; nothing edited, nothing saved).** The owner's Floor runs the
third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix connected (3),
traced launch, inventory verified (11 slots); `chain-art installed on:false chainLarge:true chainNames:true
chainGlow:false`. Classic; pictures on; Large off; Large on; pictures off; Workbench; HX Edit's own Quit.

| Step | Seen |
|---|---|
| (1) pictures on (large, named) | **no pictures**: every block kept HX Edit's own (bypassed labels dimmed). Trace: each model block `picture: null, shown: false`. Cause: the launch made its own copy (`/var/folders/…/hx-edit-nam-…/HX Edit.app`: the bundled copy did not match the Floor's NAM blocks), and `patch_chain_art` there copies from the app, whose build had only `helix_model_icons/chain`, `chain_off`: the copy held 1070 `CHAIN_`, 216 `CHAINL_` and 108 `CHAINP_` (the capture sets only), so every model block's `CHAINP_` / `CHAINL_` name was not in the copy |
| (4) Large off | **pass**: the small pictures at once (as s80), bypassed dimmed: the option route (`chainOption`, `queueSidebarAction`, drawn again) works |
| Large on again; pictures off | HX Edit's own chain back exactly |
| Left as found | Edit: Nothing to Undo; settings `chainModelArt` false, `chainLarge` true (was unset: the same choice), names and glow untouched; workbench true |

Not reached: (1)'s large pictures, (2) glow, (3) names: each needs the large pictures. Fix (Mac-only, after s81):
`DATA_FOLDERS` gain `helix_model_icons/chain_large`, `chain_large_off`, `chain_large_plain` (12 MB); a copy made from
the built app gets all 2675 (checked offline with the app's own Python); `chainSizedMac` falls back to the small
picture where the copy lacks the large one (the block then keeps its size). Suite 2069 passed, build signed. To check
on the Floor again (asked first): (1)–(3).

**Floor run s82 (2026-12-12 00:31 – 00:33; slice 4-15b after 66c524e; nothing edited, nothing saved).** The owner's
Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix
connected (3), traced launch, inventory verified (11 slots); installed with large and names on, glow off. Classic;
pictures on; Glow on, off; Names off, on; Large off, on; pictures off; Workbench; HX Edit's own Quit.

| Hypothesis | Seen |
|---|---|
| (1) pictures on: large, named | **pass**: every model block its large render centred on the cable, the block's tile grown with it (the selected block's white outline around the large box), names over the picture's bottom edge as on Windows, bypassed ones dimmed. Trace: `CHAINP_FX_HX_DYN_DeluxeComp.png`, `CHAINL_OFF_FX_HX_DIST_Minotaur.png`, `CHAINL_OFF_…Teemah`, `CHAINP_VOL_HX_VolumePedal.png`, `CHAINL_OFF_…VintageDelay`, `CHAINP_…DynamicPlate`, all `shown: true`. The NAM block (slot 3, a capture not in this PC's library) keeps HX Edit's own small picture and name |
| (2) Glow behind them | **pass**: on, the three blocks that are on show the category's glow (trace `CHAINL_` for them), the bypassed ones none; off, back to `CHAINP_` |
| (3) Block names off / on | **pass**: off, the large blocks' names go (the NAM block's own stays: it shows HX Edit's picture); on, they come back. Seen while off: the bypassed Teemah and Vintage Digital looked brighter than with names on (back to dimmed once names were on). Not from the label: `updateTextColorAndImageOpacity` sets the picture's opacity from bypassed alone (`0x10026e87c` 0.66, `0x10026e894`; `0x10026e8a0` 0.33 with item `+0xcf`), not from the colour's alpha. Cause unknown; cosmetic |
| (4) Large off / on | **pass**: the small pictures (as s80) at once, every size put back; on again, large |
| (5) pictures off | **pass**: HX Edit's own chain exactly; Edit: Nothing to Undo; settings: `chainModelArt` false, `chainLarge` true, `chainNames` true (was unset: the same choice), `chainGlow` false (likewise), workbench true |

The pictures look sharp enough at this size on the DELL display; Retina not looked at. **Slice 4-15b passes.** Open,
not unasked: the bypassed pictures' brightness while names are off; 4-15c (the selected large block's outline, the
hover buttons beside the picture).

### Slice 4-15c, scope: the selected large block's outline, the hover buttons beside the large picture

What Windows does (`tone_view.js`, after the `0x40b790` hook): (1) `0x40a780`, a model block's tile and outline drawn at
the picture's bounds before the picture, is **replaced**: a large block gets no tile; when selected (`+0x94`) a thin
outline, white at 50 %, round the picture and the label (round the picture alone with names off), 1.0 thick, radius 3,
all corners; any other block HX Edit's own. (2) `0x40ac90`, the rect the hover buttons are placed by, is **hooked** and,
only when called from the two button sites (`0x40c12c` bypass, `0x40c1e5` delete) for a large block, widened by each
button (+ a gap of 2) and lowered by its height: the buttons sit beside the picture's top corners, not above it.
(3) `0x40adc0`, the replace highlight, runs HX Edit's layout, so Windows puts the large size back after it.

**Evidence (offline, 2026-12-12; HX Edit 3.82 arm64, `otool -arch arm64 -tV`, `nm -m`, `lldb memory read` of the
file; nothing run).** Addresses are the binary's own (base `0x100000000`); the script names each by its symbol.

| What | Evidence (instruction) | Reading |
|---|---|---|
| `HXSFVItem::OnDraw(XGDrawContext*, XGRect const&) const` `0x10026f1a8` | `0x10026f270` `b drawAmpFxBlock` (by the block's kind; `0x10026f1f4` split / join, `0x10026f21c` I/O, `0x10026f250` empty) | a model block's tile is drawn by `drawAmpFxBlock` alone (a tail call: replacing its entry covers it) |
| `HXSFVItem::drawAmpFxBlock(XGDrawContext*) const` `0x10026f3a0` | `0x10026f3c0`, `0x10026f41c` block `+0xc0` else `+0xb8`; `0x10026f3c8` **item `+0xcc` selected** (Windows `+0x94`): `0x10026f3d0`–`0x10026f3d8` outline colour a global, `0x10026f3ec`–`0x10026f4a4` the tile the label colour `+0xc8` × 0.2; not selected: `0x10026f428` item `+0xcd` (hovered) and `0x10026f42c` bypassed block `+0x24` pick both colours from globals; `0x10026f4ac`–`0x10026f4b4`, `0x10026f4b8`–`0x10026f4c4` alpha 0x80 when bypassed / item `+0xcf` | HX Edit's tile and outline, by selected, hovered, bypassed |
| its rect and calls | `0x10026f4c8`–`0x10026f4e0` the picture widget `+0xa8`'s `GetRect` + `{1, 1, −1, −1}` (`0x100a0b2d0`, read: `1 1 −1 −1`); `0x10026f4e4`–`0x10026f500` context vtable `+0xf0` (rect, fill colour, 3, 0xf); `0x10026f504`–`0x10026f52c` vtable `+0xe8` (rect, outline colour, 1.6 `0x3fcccccd`, 3, 0xf) | at the picture's rect less 1, in the item's coordinates; `vtable for XGDrawContextCG` `0x100a8f100`: `+0x10+0xf0` = `0x10027c508` `XGDrawContextCG::FillRoundRect(XGRect const&, XGColor const&, unsigned, unsigned char)`, `+0x10+0xe8` = `0x10027c078` `XGDrawContextCG::RoundRect(XGRect const&, XGColor const&, float, unsigned, unsigned char)` (Windows `+0x74`, `+0x70`) |
| `XGColor` | `0x10026f3ec`–`0x10026f408` four bytes from `+0xc8`; s78: Distortion `f5901eff` | R, G, B, A bytes: white at 50 % is `ff ff ff 80` |
| `HXSFVItem::setSelected(bool, bool, bool, bool)` `0x10026ea58` | `0x10026ea78` `strb w1, [x0, #0xcc]`, `0x10026ea80` `updateTextColorAndImageOpacity`, `0x10026eabc` `Redraw` | `+0xcc` is selected |
| `HXSFVItem::getIconRect(bool) const` `0x10026eea8` | `0x10026eec0` the rect returned through **x8**; `0x10026eed4` the picture `+0xa8`'s `GetRect`; a model block (`0x10026ef50`–`0x10026ef64`: kind 0 with a model name) `0x10026ef68`–`0x10026ef78` + `{1, 1, −1, −1}`; `0x10026efa8`–`0x10026efc4` with the bool, + the item's own origin | the picture's rect less 1 in the view's coordinates (Windows `0x40ac90`) |
| `HXSignalFlowView::showButtonsForItem(HXSFVItem*)` `0x10079bad8` | `0x10079bb1c` only when block `+0x25` (can be bypassed); bypass button view `+0x100` (`0x10079bb38` the item kept at its `+0x238`); `0x10079bb58` `getIconRect(item, true)` **returns to `+0x84`**; `0x10079bb64`–`0x10079bb90` `SetPos(left − 1, top − height − 1)`; delete button view `+0x108` (`0x10079bbec` item at its `+0x250`); `0x10079bc18` `getIconRect(item, true)` **returns to `+0x144`**; `0x10079bc1c`–`0x10079bc48` `SetPos(right − width + 1, top − height − 1)`; each skipped while already visible (`0x10079bb30`, `0x10079bbe4`) | the same placement as Windows' `0x40c0e7` / `0x40c192`: bypass left at left − 1, delete right at right + 1, both bottoms at top − 1 |
| `getIconRect`'s other callers | `0x100796fe4`, `0x100796ffc`, `0x100797344`, `0x10079748c`, `0x1007974dc`, `0x10079756c` (`updatePathPoints`), `0x100797854`, `0x1007978cc` (`updateDsp1ArrowPositions`) | the cable's ends: left alone (only the two button return sites are changed, as Windows) |
| `HXSFVItem::setHighlighted(bool, bool)` `0x10026f078` | callers `0x10026fb10` (`OnMouseEnter`), `0x10026fb54` (`OnMouseLeave`) only; `0x10026f0a8` `strb w21, [x19, #0xcd]`, `0x10026f0b4` `updateTextColorAndImageOpacity`, `0x10026f130` the label's `Show`, `0x10026f148` `Redraw`; no layout, no `SetRect` | **not** Windows' replace highlight: on the Mac it is the hover (`+0xcd`). It changes no size, and its look already passes our `updateTextColorAndImageOpacity` hook: **nothing to do** (the Mac has no drop-replace, Windows' `installDropReplace`) |

**The open s82 point (bypassed large pictures brighter while names are off), offline.** Not found in the code read:
the picture's opacity is `XGImageWidget` `+0x98` (`SetOpacity` `0x1005b1000`–`0x1005b100c`), set only by
`updateTextColorAndImageOpacity` from the block (`0x10026e87c`–`0x10026e8ac`: 0.66 bypassed, 0.33 with `+0xcf`) and
halved by `XGImageWidget::OnDraw` when disabled (`0x1005b108c`–`0x1005b109c`); `SetImage` (`0x1005b0f94`) does not touch
it; the label colour reaches only `XGTextCell::SetTextColor` (`0x10026e978`). What does change under a large picture
with the state is HX Edit's own tile, drawn behind the (transparent-edged) picture by `drawAmpFxBlock` in colours
chosen by hovered and bypassed, with alpha 0x80 when bypassed (above): 4-15c removes that tile from large blocks, so the
Floor check looks again. To settle it cheaply there, the `chain-art` trace gains the picture widget's opacity
(`+0x98`) per block reported; if the two looks still differ with equal opacity, it stays recorded as cosmetic.

**Plan (Mac-only; no shared file; asked first):**
- `chain_macos.js`: (1) `Interceptor.replace` of `HXSFVItem::drawAmpFxBlock` (the original kept as a NativeFunction,
  as `tone_macos.js` does for `OnWidgetNotify`): an item that is large now (`sized` has it) draws no tile; when
  selected (`+0xcc`) a RoundRect through the context's own vtable `+0xe8`, colour `ff ff ff 80`, 1.0, 3, 0xf, at the
  picture's rect `+ {1, 1, −1, −1}`, its bottom the item's height − 1 with names on (round the label too), else the
  picture's bottom − 1; any other item, or any throw, HX Edit's own. (2) `HXSignalFlowView::showButtonsForItem` hooked
  on entry for its view (args[0]); `HXSFVItem::getIconRect` on entry keeps x8 (the rect), the item and the return
  address; on leave, only when it returns to `showButtonsForItem + 0x84` (bypass) or `+ 0x144` (delete) and the item
  is large: rect left − (bypass width + 2 − 1), right + (delete width + 2 − 1), top + that button's height + 1 (the
  button sizes from the view's `+0x100` / `+0x108` by `GetRect`): the buttons beside the picture's top corners, as
  Windows. A pure helper `chainButtonRectMac(rect, bypass, remove, which)` holds the arithmetic for the tests.
  (3) The trace's per-block line gains `opacity`. No `setHighlighted` hook (above).
- New symbols (to `tests/fixtures/hx-edit-3.82-macos-arm64.symbols`, offsets from `nm`, checked first with
  `macSymbols.check`): `__ZNK9HXSFVItem14drawAmpFxBlockEP13XGDrawContext` `0x26f3a0`,
  `__ZNK9HXSFVItem11getIconRectEb` `0x26eea8`, `__ZN16HXSignalFlowView18showButtonsForItemEP9HXSFVItem` `0x79bad8`.
  Fields: item `+0xcc`, view `+0x100`, `+0x108`, widget `+0x98`, the context's vtable `+0xe8`, the return sites `+0x84`,
  `+0x144`, each cited above.
- Tests (`tests/test_mac_chain_pictures.py`, first): the button arithmetic (bypass and delete, a block not large left
  alone); the outline's rect with names on and off; the script checks the three names before use, replaces
  `drawAmpFxBlock` calling the original for other blocks, changes the rect only at the two return sites, reads the
  evidenced fields; no shared file changed.
- Build, full suite, commit; MAC-PLAN / MAC-PROGRESS record.

*Hypotheses for the Floor (asked first; nothing edited, nothing saved)*: (1) pictures on, large: no dark tile behind
any large picture; the selected block a thin half-white outline round its picture and name (round the picture with
names off); selecting another block moves it (a selection is not an edit: Nothing to Undo); (2) the pointer over a
large block: the bypass and delete buttons beside the picture's top corners, not over the row above; over a small
block or with pictures off, where HX Edit puts them; (3) the bypassed blocks with names off and on: the trace's opacity
and the look compared; (4) pictures off: HX Edit's own tiles, outline and buttons exactly; Edit: Nothing to Undo.
Not pressed: the buttons themselves (a bypass or delete is an edit).

**Slice 4-15c, done (code; Mac-only).** `chain_macos.js`: pure `chainButtonRectMac` (the rect widened by each button
+ `CHAIN_BUTTON_GAP` − 1 and lowered by that button's height + 1: bypass right edge 2 left of the picture, delete 2
right of it, tops level with the picture's), `chainButtonSiteMac` (`+0x84` bypass, `+0x144` delete), `chainOutlineRectMac`
(the picture's rect less 1, down to the block's bottom − 1 with names on). `installChainMac` checks the three new names
first; `Interceptor.replace` of `drawAmpFxBlock` (the original kept as a NativeFunction, called for every block that is
not large now, and on any fault): a large block draws no tile, and when selected (`+0xcc`) a `RoundRect` through the
context's vtable `+0xe8` (`ff ff ff 80`, 1.0, 3, 0xf); `showButtonsForItem` hooked for its view; `getIconRect` keeps x8
on entry and, only when returning to the two button sites for a large block, writes `chainButtonRectMac`'s rect (the
button sizes from the view's `+0x100` / `+0x108`). A second listener on `updateTextColorAndImageOpacity` traces
`chain-art stage: opacity` (block, bypassed, names, large, the widget's `+0x98`) once per state, 24 at most, for the s82
question. No `setHighlighted` hook (the hover; evidence above). Three symbols added to the fixture. Tests:
`test_mac_chain_pictures.py` 20 (the button arithmetic and sites, the outline rect, the one replacement, the evidenced
fields). Build signed; full suite 2072 passed. Floor check: waiting for the owner (MAC-PROGRESS).

### Slice 4-16, scope: a stored preset renamed at the next Save (2026-12-12; the owner: "carry on with the next work that doesn't need one")

Left from 3-7b ("renaming a stored preset (needs Save on the Mac)"); Save is on the Mac since 4-10. Mac-only
(`setlists_macos.js`); no shared file changes.

*What Windows does* (*code*, `setlists.js` and `workbench.html`'s `saveNow`): the Workbench's preset name box keeps a
new name pending (Nick, 2026-11-24: "rename at the next Save"); the Workbench's Save runs HX Edit's Save, then
`SAVE_WAIT_MS` (2 s) later asks `rename {what: 'preset', setlist, number, name}`; `focus_view.py`
`_checked_preset_rename` lets it through only while the state says `presetRenameReady` (the script's `canRename()`);
`focus_view.js` calls `setlists.renamePreset(setlist, number, name)` on HX Edit's UI thread and reads it back
(`presetRename`, `RENAME_PRESET_MS`). `renamePreset` checks setlist 0–7, number 0–127 and a name of 1–16 printable
characters, makes a String from the text, calls the model's "rename preset" (operation 3) and drops the String.

*On the Mac today*: `setlists_macos.js` has no `renamePreset` and `canRename: () => false`, so the page's box says
"This copy cannot rename a preset" and keeps nothing. Everything else (the route `rename` → `checked_rename`, the
page, `focus_view.js`) is shared and already there.

*Evidence* (*disassembly*, HX Edit 3.82 arm64, `otool -arch arm64 -tV`; the words are checked by
`tests/test_mac_setlists.py` against the pinned build):

| What | Where | Instruction |
|---|---|---|
| the list's inline box ends (`plst`, `cbl!`) | `HXPresetViewController::OnWidgetNotify` +0x64 / +0x68, +0x70 | `mov w8, #0x6263`; `movk w8, #0x216c, lsl #16`; `b.eq` (the rename branch) |
| the worker, the shown setlist, the row's preset | same +0xc4, +0xc8, +0xcc | `ldr x24, [x23, #0x518]`; `ldr w25, [x23, #0xa0]`; `ldr w26, [x20, #0x100]` |
| an `L6String` on the stack: vtable, null rep | same +0xd0, +0xd4, +0xd8 | `adrp x27`; `add x27, x27, #0x650` (`__ZTV8L6String+0x10`); `stp x27, xzr, [sp, #0x20]` |
| the row's text assigned | same +0xe0, +0xe4 | `mov x1, x20`; `bl L6String::operator=(const char*)` |
| the rename itself | same +0xe8, +0xf8 | `add x3, sp, #0x20`; `bl L6HelixLibrarianWorker::renamePreset(unsigned, unsigned, L6String const&)` |
| the String dropped after the call | same +0xfc; `L6String::~L6String` (D1) +0x14, +0x18 | `str x27, [sp, #0x20]` (the inlined destructor); D1's own `add x8, x8, #0x650`; `str x8, [x0]` |

So HX Edit's own rename is the worker's `renamePreset(setlist, number, &string)` with a 16-byte `L6String` (vtable
`+0x0`, rep `+0x8`) made exactly as `target_binding_macos.js` already makes one (vtable, null rep, `operator=`), and
ended with `L6String::~L6String` (D1), which does what HX Edit inlines. The worker copies what it needs (HX Edit
drops its String right after the call). `DoRenamePreset` only opens the inline box (`EngageEditBoxForItem`).

*The plan*: `setlists_macos.js` gains `renamePreset(setlist, number, name)`, Windows' checks and order: refused
unless the controller's parts are there and the setlist, number and name are ones the Floor keeps (Windows' rules,
unchanged); a String in the script's memory, `renamePreset(worker, setlist, number, string)`, the String destroyed
in a `finally`. `canRename: () => !!parts().worker`. New symbol: `__ZN22L6HelixLibrarianWorker12renamePresetEjjRK8L6String`
(0x64cd14); the String's three are already in the fixture. Main thread only (focus_view.js runs its commands there).

*Tests first* (`tests/test_mac_setlists.py`): the rename makes the String (vtable, the name) before the call, calls
the worker with the setlist and number, and destroys the String after; nothing before the controller (canRename
false, a rename refused); every bad setlist, number and name refused with no native call; the names checked; the
evidence group `rename` with its words.

*Floor check* (needs the owner; noted in MAC-PROGRESS, not run): on a preset the owner chooses (it renames the
Floor's stored copy and saves it): the Workbench's pencil, a new name, Save; hypotheses: (1) the rename lands after
HX Edit's Save (the worker runs its operations in order), (2) HX Edit's Presets list and the Workbench show the new
name within `RENAME_PRESET_MS` (`presetRename` `done`), (3) the edit buffer has no Undo step from it. Then the old
name back the same way.

**Slice 4-16, done (code; Mac-only, f5f47a5).** `setlists_macos.js`: `renamePreset(setlist, number, name)` as
scoped (setlists.js's checks; a 16-byte String in the script's memory: `__ZTV8L6String+0x10`, null rep, `operator=`;
the worker's `renamePreset`; `L6String::~L6String` in a `finally`), `canRename: () => !!parts().worker`; the
evidence group `rename` (17 words, checked against the pinned build); `L6HelixLibrarianWorker::renamePreset` added
to the fixture. Tests: `test_mac_setlists.py` (the String made before the call and dropped after, with the name the
call sees; nothing before the controller or after it goes; ten bad setlists, numbers and names refused with no
native call; the names checked). Build signed; full suite 2073 passed. Floor check: waiting for the owner
(MAC-PROGRESS).

### Slice 4-17, scope: the Classic DSP meter (2026-12-12; the owner: "Add it")

Left from 3-7a ("the Classic meter beside the TONE3000 button ... asked of the owner before any work on it"); the
owner chose it. Mac-only files (`pane_host_macos.m`, a Mac script, the Mac launcher); no shared file.

*What Windows does* (*code*): `nav_banner.js` places its TONE3000 button right of HX Edit's redo button (`redb`), on
that row, and the meter in the rest of the row: from the button's end + 14 to the first of the tempo (`tmvw`) and
tuner (`tunb`) controls − 12 (`dspMeterLayout`: at most 300 px, none under 220; NamLibrary.cs's `DspMeter` also has a
compact "DSP1 36%" form for 124..219 px, at most 150). It sends `dspMeterLayout` (window pixels) when the place
changes; `dsp_meter.py` passes it with `dspLoad` (`dsp_meter.js`'s views: used of a 75 budget, level) to
`NamLibrary.exe --dsp-meter`, a child window that only draws (two labelled bars coloured by level; a `dspNotice`
shown in its place for `NoticeMs` 6 s). The same helper also draws the HX Unbound menu button and the picker's drag
ghost: on the Mac the menu is HX Edit's own "Unbound" menu (4-13) and the ghost is not in this slice.

*On the Mac today*: `dsp_meter_macos.js` sends `dspLoad` every 2 s with Windows' views (3-7a, Floor-checked s36);
only the Workbench and Focus panes show it ("Room on DSP n"). Classic shows no meter. The Mac has no TONE3000 banner
button (difference 9: the TONE3000 row in the model list is the way in), so the meter's row starts after redo.

*Evidence so far* (*disassembly*, HX Edit 3.82 arm64; words to be added to the script's evidence table and checked
against the pinned build when coding):
- `HXEditorViewController::HXEditorViewController(L6HelixEditApp&, XGWidget*)` (C2): its root widget at `+0x20`;
  `FindChild('redb', 1)` at C2 `+0x22c..+0x238` (0x100162980: `mov w1, #0x6462`, `movk w1, #0x7265, lsl #16`,
  `mov w2, #0x1`, `bl XGWidget::FindChild`), dynamic-cast and kept at `+0xe8` (`str x0, [x19, #0xe8]`, 0x1001629ac);
  `FindChild('tmvw', 1)` on the same root (0x100162754..0x100162760) handed to `HXTempoViewController`, kept at `+0x90`.
- `tunb` is found only in `HXMainViewController::OnWidgetNotify` (0x100743b3c), the main view's tuner button: on the
  Mac it may not be on the editor's row; to settle when coding (`FindChild('tunb')` from the editor's root, or the
  main view's).
- A widget's place: `native_mac.js` `widgetOrigin` (GetAbsPos read, evidence `widgetOrigin`) and `layout.widgetBox`,
  as the panes use for `PRVW`; `XGWidget::GetRect` (+0x4) in `tone_macos.js`.

*The plan*:
1. *The place* (a Mac script, likely beside `dsp_meter_macos.js` or in `pane_macos.js`): the editor view controller
   taken at its C2 (`macAttach`, as `setlists_macos.js` takes its controller), checked by its vtable at each use; its
   root `+0x20`, redo `+0xe8`, tempo / tuner by `FindChild` on the root. Every 2 s (with the meter's poll) and on the
   layout events the panes already get: the row from redo's right + 14 to min(tempo, tuner) − 12, in window points;
   Windows' `dspMeterLayout` widths (300 max, 220 min) and the compact form (124..150), else hidden. Sends
   `dspMeterLayout` {visible, x, y, w, h} only when it changes. Pure layout function tested under Node.
2. *The view* (`pane_host_macos.m`): a pane kind `meter` (`HXMeterPane`, a plain NSView that draws, no web view):
   two labelled bars (DSP1 / DSP2, used of 75, coloured by level as NamLibrary.cs's `DspMeter`: `Back` 29,29,29,
   `Track` 58,58,58, `Ink` 200,200,200), the compact text form, a notice in its place for 6 s; clicks pass through
   (`hitTest` nil); its own minimum size (the 60×60 rule of `layout` is for the page panes: the meter is ~20 px tall).
   Commands: `open` (window, bounds), `bounds`, `dsp` {dsp}, `notice` {text}, `close`.
3. *The launcher* (`start-hx-edit-nam-macos.py`): routes `dspMeterLayout`, `dspLoad` and `dspNotice` to the meter pane
   (`hx_pane`, pane `meter`), opens it once a layout says where, hides it while the Workbench or Focus Mode covers
   Classic (their own meters show), closes it at quit. The probe app (as `test_mac_save_export.py`'s) checks the
   pane draws, passes clicks and follows bounds.
4. *Tests first*: the layout function (widths, compact, hidden, tuner absent); the controller taken only by its C2 and
   vtable; the evidence words; the launcher's routing and Classic-only rule; the host kind under the probe.

*Floor check* (needs the owner; nothing edited): Classic on 01B: the meter on the redo row, not over any control, its
figures as the Workbench's "Room on DSP"; the window narrowed: compact, then hidden; the Workbench on: the meter
hidden; the Floor off: the bars empty (`null`), back on: they return.

**Slice 4-17, evidence and code (2026-12-12, Session 1; offline, no running app, no Floor).**

*Evidence* (*disassembly* of the pinned 3.82 arm64, `otool -arch arm64 -tV`, `nm`; *resource*: the copy's
`editor.xml`). Every word below is in `dsp_meter_macos.js` `MAC_DSP_PLACE_EVIDENCE` and checked against the installed
build by `tests/test_mac_classic_meter.py`.
- The controller: `HXEditorViewController::HXEditorViewController(L6HelixEditApp&, XGWidget*)` C2 (0x100162620)
  stores its vtable as `__ZTV22HXEditorViewController+0x10` (C2 +0x2c..+0x44); `L6ViewController`'s C2 keeps the
  widget it is given at `+0x20` (+0x30 `str x2, [x0, #0x20]`): the editor's root, `edvw`.
- Redo: C2 +0x354..+0x38c, `FindChild('redb', 1)` on `+0x20`, dynamic-cast, kept at `+0xe8` (the scope's 0x100162980).
- Tempo: C2 +0x130..+0x154, `FindChild('tmvw', 1)` on the root handed (x2) to `HXTempoViewController`'s C1, kept at
  `+0x90`; C1 passes x2 on to `L6ViewController`'s C2 untouched (+0x18) and stores `__ZTV21HXTempoViewController+0x10`
  (+0x1c..+0x28): the tempo group is the tempo controller's `+0x20`. So no `FindChild` call is needed at run time.
- The tuner (`tunb`): settled. `editor.xml` puts it on the editor's root, left of the tempo group (`anchor_pos
  right="104"`), `<visible>no</visible>`; HX Edit for Mac never shows it: `HXEditorViewController::showTuner` is a bare
  `ret`, `tunerVisible` is `mov w0, #0x0; ret`. Only `HXMainViewController::OnWidgetNotify` names it (its click). The
  meter is bounded by the tempo group and the editor's right edge − 10, as Windows when its tuner is hidden.
- Shown: `XGWidget::IsVisible(true)` follows the data block's (`+0x68`) proxy (`+0x100`), then needs `+0x82` non-zero
  up every parent (`+0x18`). Box: as `native_mac.js` `widgetOrigin` (GetAbsPos) and the rect at data `+4..+0x10`
  (GetRect +0x10).
- The row in `editor.xml`: undo/redo in `udpl` at left 513, top 8 (redo at +36, 35 wide, 29 high); the tempo group
  100 wide, right-anchored at 0, top 8. In a 1200-point editor the meter gets its full 300 (Windows' widths).

*Code*:
- `dsp_meter_macos.js` (no new script file, so `VIEW_SCRIPTS` is unchanged): `macDspMeterPlace` (pure: Windows'
  14 / 12 / 10 gaps, 220..300 full, 124..150 compact, else hidden; at least 16 high), the memory readers, and
  `installDspMeterPlaceMac`: the controller from its C2 entry (`macAttach`), every read by vtable, no call into HX Edit,
  on Frida's thread every 500 ms; `dspMeterLayout` {visible, x, y, w, h, compact} sent only on a change; a trace word
  (`toneTrace` reason `dsp-meter`, stage `place`) on each change of why. Installed before the hold is released.
- `pane_host_macos.m`: pane kind `meter` (`HXMeterPane`, `HXMeterView`): NamLibrary.cs DspMeter's drawing (Back /
  Track / Ink / Dim, the level colours, `DSP 1  27/75`, compact `DSP1 36%`, the notice for 6 s); the pane view passes
  every click (`passThrough`); a pane's smallest side is now per kind (60 for pages, 1 for the meter).
- `classic_meter_macos.py` (new, Mac-only): `ClassicMeter`, dsp_meter.py's twin: opens the pane once a place and a
  reading are both there (nothing over "No device connected"), then `bounds` / `dsp` / `notice`; hidden unless
  Classic shows; a pane error (no window yet) opens it again with the next message; closed at quit.
- `workbench_macos.py` (Mac-only): `MacLayouts.classic_shown()` and `on_classic`, said after every menu change, the
  start-up cover's arm and release; before `start()`, Classic counts as shown only when the Workbench is not the
  layout kept. The launcher makes the meter, routes the script's messages to it first (`dspLoad` and `dspNotice` go on
  to the layouts too), and closes it.
- Not on the Mac: the meter's tooltip (Windows' `Describe`): the meter takes no clicks or hover, so there is none.

*Tests*: `tests/test_mac_classic_meter.py` (31): the place function, the reader on a model of HX Edit's memory
(constructor, vtables, proxies, hidden rows, a failing read), the evidence words and symbols, `editor.xml`'s row, the
launcher side and the layouts' Classic rule, the pane under a probe app (`tests/pane_meter_probe.m`: where it opens at
29 points, clicks passing, bars by level, compact, notice, hidden, closed; colours compared by their relations, since the
offscreen capture converts colour spaces). Six new symbols in the fixture.

*Floor check for 4-17* (waits for the owner; nothing edited, nothing saved): as the scope says, plus the trace's
`dsp-meter` `place` word `placed`, and the meter's figures beside the Workbench's "Room on DSP" for the same preset.

**Floor run s83 (2026-12-12 08:44 – 08:48; slice 4-17's check, the owner at the Floor; nothing edited, nothing
saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not
stock 3.80. Helix connected (3), traced launch (Workbench kept), inventory verified (11 slots). Classic on 01B "Manual
Preset"; the window narrowed twice and zoomed back; Workbench, Classic; the owner unplugged and replugged the Floor.

| Hypothesis | Seen |
|---|---|
| Classic: the meter on the redo row, over no control | **pass**: `DSP 1  69.1/75` (red bar), `DSP 2  —` at the row's right end, left of the tempo group (its list button and `120.0`), clear of both and of undo / redo. Trace `dsp-meter` `place` `placed` (08:44:44, still under the Workbench), `dspMeter` `pane-open` when Classic showed (08:45:08) |
| figures as the Workbench's | **pass**: the Workbench's Path 1 says `DSP 1 · 92%`; 69.1 / 75 = 92.1 %. DSP 2 `—`: path 2 holds no block, the Workbench shows no figure for it either |
| narrowed: compact, then hidden | **pass**: at 1052 points wide `DSP1 92%  DSP2 —` (the compact form), clear of the list button; at 941 nothing. Window ▸ Zoom (the background drag cannot widen past the window): the full form again. No trace word for these (the place word changes only with its why) |
| Workbench on: hidden; Classic: back | **pass**: no meter over the Workbench; Classic again `DSP 1  69.1/75` |
| the Floor off: hidden; on: returns | **pass**: unplugged (USB count 0): "No device connected", no meter (trace `connection-change` present false 08:47:05, `place` `not-shown` 08:47:07); replugged: `connection-change` present (08:47:32), `place` `placed` (08:47:37), 11 slots verified, the meter as before |

Edit: Nothing to Undo. The replug step kept HX Edit open (the check's own step; the stop-and-quit rule is for an
unplanned "No device connected"); nothing was written while unplugged. **Slice 4-17 passes.**

**Floor run s84 (2026-12-12 08:48 – 09:04; the send window to the front, Check the Floor again three times, the owner
agreed; reads only, nothing written to the Floor).** Same Floor and build. Workbench on before each press (HX Edit
quits for it); Workbench › Floor look › Art packs › Check the Floor again.

| Press | Seen |
|---|---|
| a, 08:48:39, mine (the app_* tools click in the background: HX Edit was **not** the active app) | trace `window-forward` `asked`, 1 s later **`refused`**; `editor-quit` `how` `menu` (08:48:41); the read ok (08:48:53); HX Edit reopened by itself (08:48:56). `activateFromApplication` only lets the active app hand activation over: a test artefact, not the code |
| b, 08:54:33, the owner's (HX Edit in front) | `asked`, **`activated`** (08:54:34); quit 08:54:35; read ok 08:54:47; reopened 08:54:48. The owner saw no window (not watching the built-in display) |
| c, 09:03:51, the owner's, with a window-order watcher (`CGWindowListCopyWindowInfo`, on-screen layer-0 windows front to back, every 0.2 s; scratchpad, not in the repository) | `asked`, `activated` (09:03:51); 09:03:52.17 the order is `python3.13 522×278 @33,47` **>** `HX Edit Unbound 1920×1013 @1728,30` (HX Edit's window still up; `editor-quit` 09:03:52, its window gone 09:03:54.6); the send window gone 09:04:01; read ok 09:04:04; HX Edit reopened 09:04:09 (first 1032×684 on the built-in display, then its own place on the DELL at 09:04:14) |

**The send window to the front passes** (press c: in front of HX Edit before HX Edit quit). Found, not changed
(asked first): the window opens on the **built-in display** (x 33), not on the DELL where HX Edit is, and stays about
9 s for a check, so an owner looking at HX Edit's screen does not see it; HX Edit's reopened window starts small on
the built-in display for ~5 s before going back to the DELL.

**Floor run s85 (2026-12-12 09:04 – 09:06; slice 4-15c's check; nothing edited, nothing saved).** Same Floor and build
(the launch reopened by s84 c). Classic on 01B; pictures on (large and names on, glow off: settings as left by s82);
Deluxe Comp selected, then the NAM Amp block; names off, on, off, on; pictures off.

| Hypothesis | Seen |
|---|---|
| (1) no tile; the selected block's outline | **pass**: no dark tile behind any large picture; Deluxe Comp selected: a thin light outline round its picture and its `Dyn` name; selecting the NAM block moved the selection (that block keeps HX Edit's own small picture and red outline: no Index for its capture, as s80) |
| (2) the hover buttons | **pass**: on Deluxe Comp the bypass button beside the picture's top-left corner and the delete ✕ beside its top-right, level with its top, not over the row above; on the small NAM block above the icon, where HX Edit puts them. Not pressed |
| (3) bypassed brightness, names off / on | **settled**: trace `chain-art` `opacity` per block, at 09:04:44 (names on) and 09:05:10 (names off): bypassed `block1`, `block2`, `block5` 0.66, the others 1, the same both ways; and at the same zoom the bypassed Minotaur and Teemah look the same with names on and off. s82's brighter look came from HX Edit's tile behind the picture, which 4-15c removes: closed |
| (4) pictures off | **pass**: HX Edit's own icons and buttons; Edit: Nothing to Undo; settings `chainModelArt` false, `chainLarge` true, `chainNames` true |

**Slice 4-15c passes.**

**Floor run s86 (2026-12-12 09:12 – 09:18; slice 4-16's check, the owner chose 01C and the name "Unbound Test";
the only save of the session).** Same Floor and build: the owner's Floor runs the third-party NAM Lite build from
3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix connected (3), the launch reopened by s84 c.
Workbench › Presets: 002 (01C, "New Preset") loaded (a first click of mine landed one row low and loaded 003 / 01D:
trace `presetUsage` preset 3; nothing edited, 002 loaded next).

*Ways in, by the app_* tools*: the name box opened by the pencil (or a double-click) closes at once: the page closes it
on blur (`startRename`'s `input.onblur`), and a background click never makes HX Edit the key window. Not a 4-16 fault
(as s84 a); the owner renamed with HX Edit in front (the pencil shows on hover over the header's name, not in the list).

| Hypothesis | Seen |
|---|---|
| (1) the rename after HX Edit's Save | **pass**: Save at 09:16:21 traced `editor-menu` `save` `disabled` (an unchanged preset: HX Edit's Save had nothing to write), then `preset-rename` setlist 2 number 2 (09:16:23), `preset-rename-ok` header "Unbound Test" (the trace's `row` still "New Preset" at that instant), `Librarian_HelixPresetRenamed` |
| (2) HX Edit's Presets list and the Workbench show it | **pass**: the Workbench's header and list `002 Unbound Test`; Classic: HX Edit's list row and header `01C Unbound Test` |
| (3) no Undo step | **pass**: Edit: Nothing to Undo, Nothing to Redo |
| the old name back the same way | **pass**: 09:17:50 `save` `disabled`, 09:17:52 `preset-rename` 2 / 2, `preset-rename-ok` header and row "New Preset"; HX Edit's list `01C New Preset`; Nothing to Undo |

Then 01B "Manual Preset" loaded again, Workbench on, Edit: Nothing to Undo; HX Edit's own Quit (09:18:37); the look at
close read the Floor (09:18:42); settings unchanged (`chainModelArt` false, `workbench` true). **Slice 4-16 passes.**
Not covered: a rename of a preset with unsaved changes (Save then writes the edit buffer first; hypothesis (1)'s order
under a real save), since 01C had none.

**The send window on HX Edit's screen, scope (2026-12-12; the owner, after s84: "Yes, move it"; Mac-only).** *Code
read*: `floor_send_window.pyw` (shared) sizes its window with `root.geometry('520x250')`, no position; Tk on macOS
then puts it at the main display's top-left (s84: `@33,47` on the built-in display while HX Edit was on the DELL).
`floor_send.start_window` starts it as `[python, …/floor_send_window.pyw, --store …]` through `floor_send.subprocess.
Popen`; the Mac already wraps `start_window` (`floor_tools_macos.keep_awake_during_sends`). *Plan*:
- `floor_send_window_macos.py` (new, Mac-only, a data file of the app beside the `.pyw`): takes `--place X,Y,W,H`
  (HX Edit's window frame, global top-left points) off its arguments, makes Tk's `geometry` add `+x+y` to a size given
  without a place (centred on the frame: pure `centred_place`), and runs the `.pyw` as `__main__` (`runpy`), its other
  arguments unchanged. Tk's `+x+y` and CoreGraphics' window bounds share the global top-left space.
- `floor_tools_macos`: `place_window_near(pid)` (the launcher gives HX Edit's process id); `window_frame(pid)` reads
  the largest on-screen layer-0 window of that pid from `CGWindowListCopyWindowInfo` (ctypes, as `audio_macos.py`; pure
  `largest_frame(rows, pid)`); `placed_command(argv, frame)` (pure) puts the bootstrap and `--place` in front of the
  `.pyw` only when the command starts it and a frame is known. The wrapper gives `floor_send` a `subprocess` whose
  `Popen` uses `placed_command`, for the one `start` call only (restored in a `finally`); no frame, any fault: the
  command as it was (the window opens where it did).
- Not in this change: HX Edit's own reopened window, which starts on the built-in display for ~5 s (HX Edit's own
  start).
- Tests first (`tests/test_mac_send_window_front.py`): `centred_place`, `largest_frame`, `placed_command`, the wrapper's
  rewrite and restore, the bootstrap under a fake `tkinter` (a size gets the place; a size with a place, or no `--place`,
  untouched; the `.pyw` runs with its own arguments), the launcher's call, the build's data file; the `.pyw` unchanged.

**The send window on HX Edit's screen, done (code; Mac-only).** As scoped, with one change: the bootstrap is in the
build's `ENTRY_MODULES` (run by path, as `nam_ab_render.py`: `test_mac_training`'s by-path rule), not a data file.
11 new tests in `test_mac_send_window_front.py`. Offline with the app's Python and real Tk: a stand-in script sizing
`520x250` through the bootstrap with `--place 1728,30,1920,1013` opened at x 2428 (the DELL; content top 439 = 411 + the
28-point title bar); without `--place`, at 5, 66 on the built-in display as before. The reader on this Mac found the
on-screen windows (e.g. Chrome `1728,30,1920,965`). Build signed; full suite 2125 passed. Floor check: s87.

**Floor run s87 (2026-12-12 09:25 – 09:28; the send window on HX Edit's screen, on 590a16a's build; Check the Floor
again, the owner pressed with HX Edit in front; a read only).** The owner's Floor runs the third-party NAM Lite build
from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix connected (3), traced launch, the window-order
watcher running. (A first "done" was the launch's own opening: HX Edit starts small on the built-in display, then
moves to the DELL, 09:26:10 → 09:26:15; no press in the trace.)

| Hypothesis | Seen |
|---|---|
| the window on HX Edit's screen | **pass**: 09:27:56.16 the order is `python3.13 520×278 @2428,411` **>** `HX Edit Unbound 1920×1013 @1728,30`: centred on HX Edit's window on the DELL (the place `centred_place` gives), in front of it; gone 09:28:05; read ok 09:28:09; HX Edit reopened 09:28:12 |
| activated | **fail**: `window-forward` `asked` and **`refused`** in the same second (09:27:55), HX Edit the active app (frontmost from 09:27:50). At 09:27:58, HX Edit gone, Claude became the active app (the window stayed in front on the DELL: Claude is on the other display). The owner did not see the window |

*Cause* (the host's code): `hx_bring_forward` answered on its first try. The process was already a running application
(`NSRunningApplication` found) but not yet a regular one (Tk still starting), so macOS refused, and it was never asked
again. s84 c asked a second later and was `activated`. *Fix* (Mac-only, `pane_host_macos.m`): a refusal is asked again
every 0.2 s until the limit, as a process not yet an app is; `refused` is said once at the limit. Test first
(`TheHost.test_a_refusal_is_tried_again_until_the_limit_and_said_once`: a helper app with activation prohibited, refused
at once before the fix, 309 ms). Found while writing it: `activateFromApplication` answered `activated` for Finder asked
from a background probe, so the answer says the request was taken, not that the app came to the front. Build signed;
full suite 2126 passed.

**Floor run s88 (2026-12-12 09:33 – 09:34; the send window on HX Edit's screen and in front, on 8288d14's build; Check the
Floor again, the owner pressed with HX Edit in front; a read only).** Same Floor (the third-party NAM Lite build from
3.80.0, NAM A2 Lite 32.5% + NAM Pedal 7.5%, not stock 3.80) and setup; the old launch closed by HX Edit's own Quit
(Workbench on, Nothing to Undo), Helix connected (3), a new traced launch; the watcher now records each window's alpha.

| Hypothesis | Seen |
|---|---|
| activated | **pass**: `window-forward` `asked` 09:34:14, **`activated`** 09:34:15; `editor-quit` `menu` 09:34:16 |
| on HX Edit's screen, in front, visible | **pass**: 09:34:15.43 `python3.13 a1.0 520×278 @2428,414` **>** `HX Edit Unbound 1920×1013 @1728,33` (centred on HX Edit's window on the DELL, opaque); after HX Edit closed nothing on the DELL over it, until ~09:34:30. **The owner saw it** over the middle of HX Edit |
| the rest | read ok 09:34:28; HX Edit reopened by itself 09:34:31 |

**The send window on HX Edit's screen passes.** Left as it is (HX Edit's own start, not asked): the reopened HX Edit
shows for ~5 s small on the built-in display before going back to the DELL.

**HX Edit opening on its screen at once, scope (2026-12-12; the owner: "fix the HX Edit reopen on the built-in display
too"; Mac-only).** *Seen* (s84 c, s87, s88 watcher): every start, HX Edit's window shows `1034×684 @694,123` on the
built-in display, then ~5 s later `1920×1013 @1728,30` on the DELL. *Data*: HX Edit's own prefs (the copy's,
`~/Library/Application Support/Line 6/HX Edit Unbound/HX Edit Unbound.prefs`, JSON) keep a place twice: top-level
`WindowPosX 694, WindowPosY 90, UIWidth 1034, UIHeight 656` (the window before a device is there) and one per device
(`"0x00210001": {WindowPosX 1728, WindowPosY 3, UIWidth 1920, UIHeight 985, …}`, this Floor). HX Edit opens at the
top-level place and moves to the device's once the Floor connects. The launcher starts a fresh launch and every
send window relaunch, with HX Edit closed. *Plan*:
- `hx_window_place_macos.py` (new): pure `device_places(prefs)` (the entries holding all four keys as numbers),
  `opening_prefs(prefs, displays)` (with exactly one device place whose centre is on an attached display, the prefs
  with the top-level four set to it; else None and why: `no-device-place`, `several`, `off-screen`, `already`),
  `attached_displays()` (CoreGraphics `CGGetActiveDisplayList` / `CGDisplayBounds`, ctypes), and
  `open_where_the_floor_was(record)`: only with a Floor on USB (`device_watch_macos.iokit_count`), reads the file,
  writes the change by a temporary file and `os.replace` (other keys kept, in order), traces `windowPlace`. Any fault:
  nothing written, HX Edit as before.
- `start-hx-edit-nam-macos.py` `run_editor`: called just before HX Edit is started.
- Kept as it is: with several device places (no evidence which key is which device) and without the Floor connected
  (HX Edit then stays at the top-level place all session).
- Tests first (`tests/test_mac_window_place.py`): the pure rules, the file write (other keys kept, nothing written
  for each refusal or a broken file), the Floor-only rule, the launcher's call before `Popen`.

**HX Edit opening on its screen at once, done (code; Mac-only).** As scoped: `hx_window_place_macos.py`, called in
`run_editor` just before HX Edit starts. 9 tests (`tests/test_mac_window_place.py`). Build signed; full suite 2135
passed. HX Edit's prefs file kept in the scratchpad before the Floor check.

**Floor run s89 (2026-12-12 09:47 – 09:49; HX Edit opening on its screen; a fresh launch, then Check the Floor again,
the owner pressed with HX Edit in front; a read only).** The owner's Floor runs the third-party NAM Lite build from
3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Helix connected (3), the window-order watcher running.

| Hypothesis | Seen |
|---|---|
| a fresh launch opens on the DELL | **pass**: 09:48:04 trace `windowPlace` `placed`, place `[1728, 3, 1920, 985]`, was `[694, 90, 1034, 656]`; 09:48:07.56 HX Edit's first window `1896×1001 @1740,42` (opening), `1920×1013 @1728,36` 0.4 s later: the DELL from the first instant, no step on the built-in display |
| the send window's relaunch too | **pass**: `asked`, `activated` (09:48:48), the send window `@2428,414` in front of HX Edit; read ok 09:49:01; 09:49:02 `windowPlace` `already` (HX Edit had not put the old place back); 09:49:04.96 the reopened window `1920×1015 @1728,35`, the DELL at once |
| other windows | a `cover` window (900×732 → 1200×832 @160,33, built-in display, ~2 s) at 09:48:51; not this app's: it also showed at 09:31:55 with nothing of this app starting, and no file of the repository or the Floor tools is named so. Left alone |

**HX Edit opening on its screen passes.**

**Floor run s90 (2026-12-12 10:11 – 10:15; the Mac PR's screenshots; the owner gave the Claude app Screen Recording;
nothing edited, nothing saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% +
NAM Pedal 7.5%), not stock 3.80. Helix connected (3); a traced launch of 50085aa's build (`startupHold` released in
691 ms, `windowPlace` `already`, HX Edit on the DELL). Preset 01B (the Floor's current one: no preset loaded), block
IR slot 3 selected. Shots by `screencapture -o -l <window>` (1920×1013, no shadow, no cursor) into the git-ignored
`build/pr-screenshots-mac/`: the Workbench, Levels, the Workbench's NAM library, TONE3000 (the site's banner naming
the owner's account blanked with its own background colour before saving), Classic+, Rig on stage, Classic with the
DSP meter (`DSP 1 69.1/75`). Edit menu "Nothing to Undo"; the Workbench layout put back (the Unbound menu's
"Workbench" item reopens the last Unbound layout, Rig on stage, so the layout menu's Workbench row was used); HX Edit's
own Quit; no error in the trace. Not taken: the send window (needs the owner's press of Check the Floor again).
- *Finding*: before the launch, `codesign --verify --deep --strict` on the build failed: 16 `__pycache__/*.pyc` added
  under `Resources/runtime/lib/python3.13` (tkinter and its imports: the send window's Python in s88 / s89 wrote
  bytecode into the signed bundle). Nothing modified; the app launched as before. Open: the bundled Python should not
  write there (e.g. `PYTHONDONTWRITEBYTECODE` / `-B` for the send window, or the build's own compiled caches).
  (Corrected after: the suite's `test_the_apps_python_has_tk` wrote them, not the send window; both fixed, see "The
  send window writes no bytecode into the app".)

**The send window writes no bytecode into the app, scope (2026-12-12, after s90; the owner: "Yes, fix it"; Mac-only).**
*Code read*: `macos-launcher.m` runs the launcher's Python with `-E -s -B` (no bytecode written). The send window is a
second process: shared `floor_send.start_window` does `subprocess.Popen([sys.executable (the bundle's python3.13),
floor_send_window.pyw, ...])` with no `env`, so it inherits the launcher's environment and has no `-B`. Its imports
(tkinter, re, enum, ...) then write `__pycache__/*.pyc` beside the stdlib inside `Resources/runtime`, which breaks the
signature seal (s90: 16 files added; `codesign --verify --strict` fails). The Floor tools the window runs start from
it and inherit the same environment.
- Fix in `floor_tools_macos.py`'s wrapper of `start_window` (already Mac-only, already around this one `Popen` for
  `--place`): the send window's command gets `PYTHONDONTWRITEBYTECODE=1` in its environment (the caller's `env`, or
  this process's, with the other keys kept). Its children inherit it. Other commands, and the window's arguments, are
  unchanged. The shared `floor_send.py` and `.pyw` are untouched.
- Tests first (`test_mac_send_window_front.py`): the variable with and without a frame (none, a failing read, no pid),
  an `env` given by the caller kept, another command left alone, `floor_send.subprocess` put back. Then the real thing:
  the built app's Python started as the wrapper starts it, importing tkinter, leaves the seal valid.

**The send window writes no bytecode into the app, record (2026-12-12).** Done as scoped: `floor_tools_macos.py`
`without_bytecode` / `is_window_command`, `_WindowSubprocess` (was `_PlacingSubprocess`) used for every
`start_window` call; 2 new tests. Build signed. Real path, outside this shell's own `PYTHONDONTWRITEBYTECODE=1`
(`env -u`; an app opened by `open` or Finder has no such variable): the app's Python starting a stand-in
`floor_send_window.pyw` (tkinter, re, enum, json, ...) on a copy of the app added 20 `.pyc` and broke the seal without
the wrapper, and added none (still signed) with it.
- *Correction to s90's finding*: the 16 files were not written by the send window. The full suite after the build
  wrote them: `test_mac_floor_look.py` `test_the_apps_python_has_tk` runs the app's Python with `-I` (which ignores
  `PYTHONDONTWRITEBYTECODE`) and `import tkinter`; the suite's first run after this fix re-added the same 19 files at
  10:18:33, 27 s in, and s90's list is that one import's (no argparse, json, pathlib, queue, threading or ttk, which
  the real window imports). Fixed: that test passes `-B`. After the fix the test leaves the app signed. The window's
  fix stays: without it, a window started outside this shell does write there (above). Full suite 2137 passed, and
  the app still signed after it.

**Phase 5 docs, scope (2026-12-11, the owner chose it; upstream documents, Mac branch only, not in the Windows
manifest).** *Code read*: `setup.sh` (Apple Silicon, Command Line Tools, HX Edit 3.82 by `EDITOR_HASH`, Python 3.10+,
Git, uv; builds `src/build/HX Edit NAM.app`; the key mode 600), `start.sh` (refuses while HX Edit is open),
`build-macos.py` (its own Python 3.13.7 via uv, frida 17.5.2, msgpack 1.2.4, pyusb 1.3.1; Frida Gadget 17.5.2;
converter `FIRMWARE_REV`; ad-hoc signed; `NSMicrophoneUsageDescription`; `LSMinimumSystemVersion` 11.0), the data
folder `~/Library/Application Support/HX Edit Unbound`. *Observation*: the built app carries no
`com.apple.quarantine` (only `com.apple.provenance`) and has opened through LaunchServices in every Floor run with no
Gatekeeper prompt; a git clone is not quarantined. Not observed: a ZIP download of the repository (quarantined by
the browser), the microphone prompt (asked the owner, no answer yet).
- README: the test-build note says Windows and macOS (Apple Silicon); Get started gains a macOS block
  (`./setup.sh`, `./start.sh`); the firmware table gains a third column, what is not on macOS yet (from MAC-PROGRESS:
  the library's import, picture and export; Floor look, art packs and Send to Floor, 4-8); the data folder sentence
  names the Mac's.
- FLOOR-SETUP: "What you need" by system; an Install / Start / Update for macOS; a "Gatekeeper and quarantine"
  section (git clone: nothing to do; a ZIP: `xattr -dr com.apple.quarantine` on the folder; "cannot be opened":
  Privacy & Security → Open Anyway; the microphone for Level, said as "macOS may ask", since not seen); Good to know
  with the Mac's paths; Versions gains the Mac rows. Only facts from the code or the Floor runs; nothing claimed as
  tested that was not.

**Phase 5 docs, record (2026-12-11).** README: the test-build note, Get started's Windows / macOS blocks, the
firmware table's third column "Not on macOS yet" (from `workbench_macos.NOT_ON_MAC` and MAC-PROGRESS: the
Workbench's Save, the library's import / picture / export / Clear, Floor look), the data folder per system.
FLOOR-SETUP: "What you need" on a Mac, "On a Mac" install, "Gatekeeper and quarantine (Mac)", update, the Mac folder
(`T3K_PUBLISHABLE_KEY` read there too: `start-hx-edit-nam-macos.py` 364), Versions' Mac rows (`EDITOR_HASH`,
`build-macos.py`'s pins). The app's name in macOS prompts is its bundle name, HX Edit Unbound (`CFBundleName`); its
file is HX Edit NAM.app. Not checked: the ZIP and Open Anyway paths and the microphone prompt (written as "if" /
"may"). Tests that read the docs pass (test_mac_training, test_workbench_floor_send). Still open: one full
`./setup.sh` run.

**Phase 5, `./setup.sh` end to end (2026-12-11 13:11, the owner agreed; HX Edit closed, no Floor step).** Exit 0 in
9.5 s: every check OK (macOS 27.0.1 on Apple Silicon, Command Line Tools, HX Edit 3.82 by digest, Python 3.13.0, Git,
uv), the app rebuilt and re-signed, "A TONE3000 key is already saved" (the file not read). After it: `codesign
--verify --deep --strict` passes, the app's only attribute is `com.apple.provenance` (no quarantine), `./start.sh
--dry-run` names the new app. *Not a cold run*: the build reused its caches in `src/build` (uv's Python 3.13.7, the
pip wheels, the Frida Gadget archive, the helix-lt-nam checkout), so the downloads were not exercised; a first run on
a clean clone fetches them (the docs say "a few minutes").

**Phase 5, `./setup.sh` on a fresh clone (2026-12-11 13:12, the owner agreed).** `git clone --branch mac-support` of
this checkout into the scratchpad (no `src/build`, no quarantined file), run with `PIP_NO_CACHE_DIR=1` and an empty
`UV_CACHE_DIR`, `--key skip` (the saved key untouched). Exit 0 in 32.6 s: every check OK; it downloaded Python 3.13.7
(15.8 MiB), the frida / msgpack / pyusb wheels (frida 32.4 MB), the Frida Gadget and the converter; the app signed
(`codesign --verify --deep --strict` passes), no quarantine, `./start.sh --dry-run` names it. Against this checkout's
app only the files that carry the build's own path or signature differ (the launcher, pane-host-macos.dylib,
libpython, `_sysconfigdata`). The clone was removed. The docs' "a few minutes the first time" is generous on a fast
line: half a minute here.
- **Finding**: `uv python install` also puts a `python3.13` into `~/.local/bin` (uv's default): the warning "Executable
  already exists at ~/.local/bin/python3.13 but is not managed by uv". That one is a symlink made by this checkout's
  first build (2026-12-05) into `src/build/python-install`: a setup leaves a file outside the folder, and a link that
  breaks if the folder moves or is deleted. *Fix (the owner agreed)*: `--no-bin` in `build-macos.py` `add_runtime`
  (uv 0.13.13: "Do not install a Python executable into the `bin` directory"). Test first
  (`test_mac_setup.TheBuildsPython`, failed before the change); build exit 0, signed; a fresh `uv python install
  --no-bin` into a temporary folder with an empty cache gave no warning and left `~/.local/bin` as it was; full suite
  1875 passed. The existing link (2026-12-05) is the owner's to keep or remove.

### The send window's picker and buttons on the Mac (2026-12-16; tmuka's test of #63; the owner: fix what needs no Floor)

tmuka tested #63 at `ae92e563` on an Apple Silicon Mac with a Floor (HX Unbound Floor `main`, mix `SPMN`): Send to
Floor worked, 520 pictures and 25 scenes, and Resume finished both failed sends. They found five Mac issues
([comment](https://github.com/Suddl3/hx-edit-unbound/pull/63#issuecomment-7755543116)).

**Scope.** Fixed here, with no Floor: 1 and 2, both in the shared `floor_send_window.pyw`. The fix stays in Mac-only
files (`floor_send_window_macos.py`, `floor_tools_macos.py`), so Windows runs the .pyw as it is and
`test_windows_untouched` is unchanged.
1. **The `.live.json` picker aborted Python.** macOS Tk's open panel cannot take `*.live.json` (SIGABRT,
   `setAllowedFileTypes` given nil). The bootstrap now gives the file dialogs each pattern's last extension
   (`*.json`), and leaves out a type whose patterns repeat an earlier type's.
2. **White text on white buttons.** macOS Tk's own buttons ignore `bg`. The bootstrap makes `tkinter.Button` a Label
   that acts as a button: it keeps the .pyw's colours and padding, shows the active colour while pressed, calls its
   command on a release inside it, and does nothing while disabled.
- The window now starts through the bootstrap every time. Before, it did only with HX Edit's frame, for `--place`.

**Not fixed: each needs a Floor (or the Floor tools), listed in MAC-PROGRESS "Next".**
3. The NAM firmware question offers the LT's choices. This is shared: Windows also asks it before reading the Floor.
   What `floor_firmware_macos.detect` read from `SPMN` decides what the catalog does after it.
4. The Mac slept during a send. The wrapper's `caffeinate -i -w <window pid>` does hold: a simulated window kept its
   `PreventUserIdleSystemSleep` after its parent exited (`pmset -g assertions`). So the cause is unknown. A closed
   lid or a manual sleep would also explain it.
5. A pipe error with the Mac awake, probably during the read-back check. Floor-side.
- `floor-sent.json` said `look_a: true` on a build without Look A: `look_a_running()` is in the Floor tools
  (hx-unbound-floor), not here, and the editor passes neither `--look-a` nor `--no-look-a`.

**Record.** Tests first (`test_mac_send_window_front.TheMacFixes`, 5 tests; 3 updated for the bootstrap without a
place), one of them in the app's own Tk 8.6. The real open panel was not opened (it waits for a person).

**Floor run s91 (2026-12-16 11:39 – 12:05; tmuka's items a and b; nothing edited, nothing saved, nothing sent).** The
owner's Floor runs the third-party NAM Lite build from 3.80.0 (HX Unbound Floor mix `SPMN`), not stock 3.80. Helix
connected (`device_watch_macos.iokit_count()` 1, through a USB hub, on the third check: the first two saw no USB device
at all); HX Edit not running, so not opened, and nothing of the owner's changed. Build of 561f13fb (the bundled files
match `src`).
- **(b) The firmware question.** `floor_firmware_macos.ask` (the app's Python, the libusb HX Edit ships, read only:
  no settings written) answered in 0.17 s: `nam_cost=3250, pedal=True, pedal_cost=750, lite16=False, lite14=False`,
  source `floor`, the same as `floorFirmwareSeen`. So the Mac does read the Floor, and the copy's catalog follows that
  answer (`working_editor(..., floor=catalog_profile(floor))`): no Lite 20 from the question's answer. The question
  itself is still asked first (`launch_core.ask_firmware`, shared with Windows, before `detect`), offers only the LT's
  firmwares, and its answer still sets `namPedal` / `namLayers` (the TONE3000 tiles and import modes). Not changed:
  a shared (Windows-run) change, for the owner. Idea: on a Floor that answers, skip the question.
- **(a) Both fixes in a real window.** The real `floor_send_window.pyw` through the bootstrap, on the app's Python,
  `LOCALAPPDATA` set to a scratch folder (empty settings, so `need-live`; the owner's settings untouched). Its own
  Choose button (the bootstrap's Label button, `invoke()`) opened the macOS open panel: no abort. The owner, at the
  Mac: the Choose and Close buttons readable; a `.live.json` file selectable in the panel. The owner chose one (by
  accident): it was saved to the scratch settings only, and the send stopped before any USB use, since the scratch
  settings name no Floor tools. Nothing reached the Floor. The window closed by its pid; no `caffeinate` left.
- *Found*: (1) an exception in the window's work thread (here `SendError: The Floor tools are not there`) leaves the
  window on its last line with no message; (2) that error says "run setup.ps1 again" on the Mac too. Both in shared
  files (`floor_send_window.pyw`, `floor_send.py`); not changed.
- Not run: (d) the read-back pipe error needs a real send (about 45 min; the Floor already holds the set sent
  2026-12-11), waiting for the owner's OK. (c) and (e) need tmuka / hx-unbound-floor.
- Suite: 2342 passed, 131 skipped, 13 failed, all for want of `_tkinter` in `.venv`'s Homebrew Python 3.13 (the
  same 13 fail without this record); those three files on the app's own Python (Tk 8.6): 155 passed. App still signed.

**Floor run s92 (2026-12-16 13:22 – 14:24; tmuka's item d, a full Send to Floor, the owner agreed; nothing edited, nothing
saved).** The owner's Floor runs the third-party NAM Lite build from 3.80.0 (HX Unbound Floor mix `SPMN`), not stock
3.80. Helix connected (`iokit_count()` 1 before each launch). Records and settings copied first. This run wrote the Art
packs store to the Floor's eMMC again: the same set it held (sent in s63).

| Check | What was done | Result |
|---|---|---|
| Launch | `./start.sh` on 561f13fb's build | The LT firmware question shown (before 30f101c6); closed without an answer (its process ended: the last answer kept, nothing saved) |
| Hand-over | Unbound › Floor look… › Art packs › Send everything again › Close HX Edit and send | **Pass**: `handed-over` `send` 13:26:21, `editor-quit` `menu` 13:26:26, `handed-over-skip`; `window-forward` `refused` (the window stayed behind: compare upstream #72); caffeinate `-w` the window's pid, its `PreventUserIdleSystemSleep` seen in `pmset -g assertions` |
| The send | `floor_look.py send`, watched every 20 s | **Pass**: one tool run 13:26 – 14:14, no retry; `floor-sent.json` 14:14:16, 2863 s, 520 pictures, 25 scenes, `look_a: false`, the same plan and `pictures_sha` as s63; no partial file. The Floor on USB and the sleep block held throughout. **(d) not reproduced**: no pipe error, in the read-back or elsewhere |
| After | the window closed by its pid; `floor-restart.json` (the restart note) written | `floor-look.json` byte-identical to before; settings unchanged |
| 30f101c6 on the Floor | `./start.sh` on the rebuilt app | **Pass**: no chooser; `floorFirmware` `floor` 0.08 s; startup `firmwareAnswer` `plain`, `firmwareAsked` false, 11 profiles |
| Left as found | Edit menu, Workbench, HX Edit's own Quit | Nothing to Undo; settings `workbench` true; Quit HX Edit; closing read ok 14:23:27; nothing left running; settings unchanged |

### The firmware question skipped when the Floor's profile is known (2026-12-16; tmuka's item 3; the owner: "Yes")

*Code read*: `start-hx-edit-nam-macos.py` `main` asks `launch_core.ask_firmware()` (the LT's three firmwares, shared
with Windows) under the lock, then `floor_firmware_macos.detect`. When `catalog_profile(floor)` is not None (the Floor's
own answer, a profile set by hand, or its last answer: `KNOWN`), the copy's NAM blocks follow that profile
(`working_editor(floor=...)`) and TonePreview's blocks follow `preview_options(floor)`; the question's answer is then
only saved (`namPedal` / `namLayers`) and traced (`firmwareAnswer`). Run s91 showed the Floor answering in 0.17 s.

**Scope (Mac-only file, Windows untouched).** The launcher asks the Floor first; only when no profile is known
(`catalog_profile` None: the first minute after power-on, a build without command 0x4f, nothing remembered) does it ask
the question, as before. With a known profile it keeps the last answer unasked (as `--lt-nam`), and the startup line
says `firmwareAsked: false`. `--hx-nam` and `--lt-nam` unchanged. Tests first (`test_mac_launcher.MacLauncherStartup`):
the order becomes lock, floor, ask, editor for an assumed profile; a Floor answer and a remembered one ask nothing.

**Record.** Tests first (`test_mac_launcher`: the order test now lock, floor, ask, editor and `firmwareAsked: true`; a
new test, four subtests, for `floor` / `remembered` / `settings` / `environment`: nothing asked, `firmwareAnswer` the
last answer, `firmwareAsked: false`, the copy still follows the profile; `--lt-nam` says `firmwareAsked: false`): 6
failed before the change. `main` now leaves `firmware` None until after `detect`, then asks only when
`catalog_profile(floor)` is None; the start-up read starts after that. Build signed, the bundled launcher matches `src`.
Suite 2343 passed, 131 skipped, 13 failed (no `_tkinter` in `.venv`'s Python; those three files on the app's own
Python: 155 passed). `test_windows_untouched` passes: no shared file changed.

### tmuka's five Mac fixes on a Floor (2026-12-18; `mac-fixes`, now on mac-support at 202f3e6; the owner: "let's test them")

**Floor run s93 (2026-12-18 10:21 – 10:26; nothing edited, nothing saved).** The owner's Floor runs the third-party NAM
Lite build from 3.80.0 (HX Unbound Floor mix `SPMN`), not stock 3.80. The Mac saw no USB device at all through the
first hub (five checks, 08:11 – 08:19 UTC); with another hub `iokit_count()` 1 before each launch. Build of 202f3e6
(`floor_settings.js` in the bundle; every `<script src>` of the five shipped pages there). Settings and records copied
first.

| Check | What was done | Result |
|---|---|---|
| 07a17c1 the Workbench loads | `./start.sh`, a screenshot of the Workbench | **Pass** (second launch): preset 001 Manual Preset, its chain and snapshots shown; `cover-release` `pane-shown` 10:24:53, the first since 2026-12-12 (every launch after main's Floor settings merge ended `launcher-timeout`) |
| 5e06c57 Floor captures after a restart | Library › Captures and Floor slots | **Pass**: `library-index` `indexed` 3 (the library holds 3) 1 s after the Floor host; 11 slots verified; AmpgSVTClassic shows "Floor · slot 11", the rail "On the Floor 1", "Only on this PC 2" (the other two are in no slot) |
| 335eb99 HX Edit to the front | `lsappinfo front` every 5 s | **Pass**: HX Edit Unbound in front 5 s after `./start.sh`, both launches; `editor-forward` traced |
| 3b33a91 the launcher's alerts | first launch: `floorLook` read failed, so the start-up notice was shown | Not confirmed: HX Edit Unbound was in front, but the notice's own window was not seen |
| 629b31b the firmware chooser | — | Not run: the Floor answered (`floorFirmware` `floor`), so 30f101c6 asks nothing |
| Left as found | Edit menu, Workbench, HX Edit's own Quit | Nothing to Undo; settings `workbench` true; Quit HX Edit; closing read ok 10:25:44; nothing left running; the app's new `floorStoreSeen: false` put back, settings byte-identical |

- *First launch (10:22)*: the Floor read failed (it had just come up on the new hub), the Workbench cover ended
  `launcher-timeout`, the Floor left USB 10:23:05 – 10:23:17, and HX Edit closed about 10:23:45 with no crash report.
  The owner closed it (not a crash). The second launch, with the Floor settled, passed.

### Main's Floor features on the Mac: scope (2026-12-18; the owner: "work on the items that are merged into main")

Three features came into #63 with main's catch-up (PRs #65, #76, #79, #80, #82 – #84) and run on Windows only: the
Floor's capture store (Send / Remove capture to Floor, at once through HX Edit while it is open), the Workbench's Floor
settings page (read at launch, a setting changed, settings put back after a firmware install) and the NAM A2 Full
rules. tmuka: a Floor on a NAM store or Full build needs them. Multi-select (#77) is not on main and is not here.

*Windows code read*: `floor_store_live.js` / `.py`, `floor_settings_live.js`, `floor_settings_change.py`,
`floor_settings_keep.py`, `floor_settings.py` (`Reading`), `floor_capture_store.py` (`run_store_session`,
`PrelaunchTransport`), `start-hx-edit-nam.pyw` (`run_launch_store_session`, `library_store`, `floor_settings_view`,
`floor_settings_changing`, `floor_settings_kept`, the script's `floorLinkGate` / `installFloorStoreLive` /
`installFloorSettingsLive` and `binding_options['fullBlock']`), `target_binding.js` (`fullRefusal`, `dropEngine`,
`lastReread`), `focus_view.py` (`_full_room`, `_full_locked`).

*What the Mac has today*: none of it. `workbench_macos` draws the library with no store (`library_view(..., store=None)`),
passes no `floorSettings`, and routes no `storeSend` / `storeRemove` / `floorSetting` / `floorSettingsBack`;
`floor_firmware_macos.ask` passes no `then`, so the settings are never read; `target_binding_macos.js` answers the Full's
rules as a build without the Full (line 821); `native_mac.js` lists `managerOwner` / `ownerEditor` as not on macOS.

*HX Edit for Mac (disassembly of the pinned 3.82 arm64)*: the Windows request function (0x477410, thiscall: transport,
service, command, params, result) is `HelixCmdDispatcher::DispatchCommand(unsigned short, unsigned char, L6Variant
const&, L6Variant&)`, with the same codes (-19, -25, -28 after a 5 s wait, -2000). The transport is the service's
+0x58 (Windows +0x38). The editor-librarian is the `HelixEditorLibrarian` `nam_view` already holds (`presetEditor`):
its editor service (`HelixEditorService`, service 6) at +0x260 and librarian service (`HelixLibrarianService`, service
2) at +0x270 (`connect` +0xd64 / +0xd8c; Windows +0x140 / +0x148). Each service makes its own dispatcher
(`HelixServiceBase::open` / `connectToRemote`), and every one of HX Edit's 121 functions that call `DispatchCommand`
first takes the service's own mutex through `HelixServiceBase::isServiceOnline(true)` (it returns with
`L6Mutex` +0x10 held when online) and lets it go after (`L6Mutex::unlock`); the other two are only called from such
functions. So the Mac sender does what HX Edit does: `isServiceOnline(service, true)`, `DispatchCommand`, unlock, on
Frida's thread. No hook holds HX Edit's requests, as Windows' must. msgpack: `MsgPackL6Variant::Deserialize(void
const*, unsigned long, L6Variant&, bool)` (bytes used, 0 on failure) and `Serialize(L6Variant const&, L6Buffer&,
unsigned char)` into an `L6Buffer` made as `DispatchCommand` makes one (vtable `__ZTV8L6Buffer+0x10`, data +0x18, size
+0x28; `~L6Buffer` frees it); a variant is let go with `L6Variant::~L6Variant`. `isNative` must be false (the native
HelixCore path is another protocol).

**Slices, in this order.** Each: tests first, Mac-only files, its own commit; then a Floor run for what needs one.
- **8-1 The Floor link on the Mac** (`floor_link_macos.js`): one sender through HX Edit's own request path, with
  `installFloorStoreLive`'s and `installFloorSettingsLive`'s answers (`status`, `request`, `pause`; the same refusals,
  the shared `floorLinkGate`, the settings' 60 s after HX Edit's own backup / restore seen by a counting hook through
  `macAttach`), so `floor_store_live.py` and `floor_settings_change.py` run as they are through the shared exports
  (`floorStoreLiveExports`, `floorSettingsLiveExports`). Evidence table, checked against the installed build as
  `test_mac_dsp_meter` does. No launcher change yet. *Floor*: none by itself.
- **8-2 The Floor settings page on the Mac**: the reading at launch (`floor_firmware_macos.ask(..., then=Reading.take)`),
  the page in the Workbench's options, and, with settings.json `floorSettingsChange` true, changing a setting and the
  put-back after a firmware install (`Changes`, `Keep`, `floorSetting` / `floorSettingsBack` in `workbench_macos`).
  *Floor*: the owner's Floor (it has Global Settings; change one setting and put it back, as main's own run did).
- **8-3 The NAM A2 Full rules on the Mac**: `target_binding_macos.js`'s `fullRefusal`, `dropEngine` and
  `lastReread` as `target_binding.js`'s, and `fullBlock` from the launcher when the copy has the NAM A2 Full.
  *Floor*: a Full build. The owner's Floor reports no store (`floorStoreSeen` false, s93), so tmuka's, or the owner's
  once it runs a store / Full build.
- **8-4 The capture store on the Mac**: the store's state on the library pages (`floor_firmware.store_status`), the
  start and close store sessions over the Mac's libusb link (`run_store_session` with a Mac `PrelaunchTransport`
  opener), `LiveStore` on 8-1, and Send / Remove from the Workbench, the library card and TONE3000 routed as the .pyw
  does. The Lite migration and the store pictures come after, if they do not fall out of it. *Floor*: a store build,
  as 8-3.

**Shared files.** None planned: the shared scripts are loaded for their pure parts (the exports, `floorSettingsLiveParams`)
as `dsp_meter.js` and `setlists.js` are. If one turns out to need a change it is asked first.

**Slice 8-1 record.** `floor_link_macos.js`: `createFloorLinkMac` (the send, `isServiceOnline(true)` .. `DispatchCommand` ..
`unlock`, the counting hook through `macAttach`), `installFloorStoreLiveMac` and `installFloorSettingsLiveMac` with
Windows' answers, refusals and `floorLinkGate`; only 0x13 on the librarian service and 24 / 25 on the editor service can
be sent. 42 instruction words of evidence, all matching the pinned build (checked here against a copy of the installed
binary; the test checks them again on the Mac). 14 symbols added to the fixture. Tests first
(`tests/test_mac_floor_link.py`, 22: the order mutex, request, unlock; every refusal sends nothing and leaves the mutex
free; a reconnect under the mutex; a native fault off for the launch; HX Edit's backup holds the settings a minute and
not the store; the gate; both senders driven through the shared exports). Not loaded by the launcher yet (8-2, 8-4).
*Not known until a Floor run*: that the Floor takes a store request or a setting this way from the Mac (the same bytes as
Windows by construction, not yet seen), and that the counting hook's cost on every request of HX Edit's is not felt.

**Slice 8-2 record.** `floor_settings_macos.FloorSettingsMac` holds the .pyw's four helpers for the Mac launcher: the
`Reading` made before the question and its `take` passed as `then` (`floor_firmware_macos.ask` / `detect` pass it on, and
only when given, so their callers are as they were); `after_question` makes the page (`page_view`, its trace line) and,
when changing, the kept copy (`Keep.at_start`); `script_link` adds `floor_store_live.js`, `floor_settings_live.js` and
`floor_link_macos.js` to HX Edit's script with the settings' install (after the Workbench's, inside the start-up hold's
try) and `rpc.exports`, only when changing; `attach` makes `Changes` on `script.exports_sync` with a lock of its own
(the .pyw's `FLOOR_JOB`; the Mac's Floor tools do not run while HX Edit does) and hands it to `Keep`; `page` /
`action` / `note` as the .pyw's `settings_page`, `workbench_action` and message loop. `MacLayouts`: `floorSettings` in
`options()` (None without a page, as Windows), `floorSetting` / `floorSettingsBack` to it, the page drawn again as a
change goes. The build ships the list and the three scripts. Tests first (`tests/test_mac_floor_settings.py`, 16;
`test_mac_launcher` checks the reading is handed through). No shared file changed.
*Floor run (the owner's Floor; prepared, not run)*: check the Helix is connected; `./start.sh`; Workbench › Floor
settings shows the values read at this start (read-only, settings.json untouched). Then, with settings.json
`"floorSettingsChange": true` set for the run only (the settings file copied first): change one `ok` row (for example
a display setting) from the page, see the Floor's own menu follow, change it back from the page, and see trace.log's
`floorSettingsLive` `ready`, then each change's steps. Put the settings file back byte-identical, Workbench on, quit
with HX Edit's own Quit.

*Floor run s94 (2026-12-18, the owner's Floor; every log is the third-party NAM Lite build from 3.80.0, not stock
3.80)*: no Floor settings page. Two causes: the first launches ran the app built before these commits (`./start.sh` opens
`src/build/HX Edit NAM.app`: rebuild with `src/build-macos.py` after pulling); the rebuilt app read the firmware
(`floorFirmware` source floor, 0.05 s) and said `floorStoreLive` unavailable, no store, as expected, but logged no
`floorSettings` line: `Reading.take` knows a Floor by its device path's `pid_4248` (`floor_settings.is_floor`), and the
Mac's question hands it the pyusb device. Fix: `FloorSettingsMac.then` names the device as Windows' path does
(`usb_name`, from its `idProduct`); test first (`test_then_hands_the_reading_the_macs_usb_device_as_a_floor`).
After the fix (rebuilt app, 12:18): `floorSettings` read, 152 values, 20 ms; `floorSettingsKeep` first;
`floorSettingsLive` ready; the owner changed setting 18 from the Workbench's Settings page (134 ms) and back (116 ms),
both seen on the Floor's own menu; no unexpected error; Workbench on; quit with HX Edit's own Quit (closing the window
leaves HX Edit running: only its Quit ends it). settings.json put back byte-identical. **8-2 passes on the Floor.**

**Slice 8-3 record.** `target_binding_macos.js` now has `target_binding.js`'s NAM A2 Full rules: `fullRefusal` (the same
four sentences and rules, read from the edit buffer through the Mac `peekModel`; null on a copy without the Full),
`dropEngine` (the engine off path 2 through `removeEditBufferItem` with flags 0, only when path 2's block is
`HD2_AmpNAMEngine`, on the main thread, never checked against the rules), the Full's Model and the store numbers
(`liteStore`, `pedalStore`: `storeModel` / `lastSlot` / `anyLast` verbatim, so `setIndex`, `setModelCapture` and
`addCapture` take 128 where Windows does), and `addCapture`'s second read of a fresh block's Index (`lastReread`) with
Windows' "the block was added but its capture could not be set" error. Kept as Windows has it: `setIndex` checks 128
against the store options before reading the model, so without a store even the Full's 128 is refused (a Full build is
expected to be a store build). The launcher's `binding_options(resources)` adds `fullBlock` when the copy's
`HelixModelDefs.bin` has `HD2_AmpNAMA2Full` (the .pyw's check). `liteStore` / `pedalStore` are passed with 8-4, which
reads the store from the Floor. Tests first (`tests/test_mac_full_rules.py`, 16: the rules and words against
`focus_view`'s, the drop, the store numbers, the reread, the launcher); `test_mac_target_binding`'s launcher check
follows the new argument. No shared file changed.
*Floor run (a Full build only; not the owner's Floor today)*: check the Helix is connected; on a preset with the Full on
path 1, try adding a block on path 2 from the NAM sidebar and from HX Edit's model list: the DSP meter says the lock
sentence and nothing changes. Undo every edit, save nothing, Workbench on, quit with HX Edit's own Quit.

**Slice 8-4 record.** `floor_store_macos.FloorStoreMac` holds the .pyw's store parts for the Mac launcher:
`launch_session` is `run_launch_store_session` (the same choices: only with something queued, a Lite / Pedal store's LIST
at every start, the self-check's read, the close's watchdog; the same trace line) with the Mac's transport handed in
(`PrelaunchTransport` on `floor_firmware_macos.find_floor` / `open_link`, opened at the first request only); it runs at
the start first on the Floor reading's thread (`floor_tools_macos.start_read(before=...)`) and at the close after HX Edit
lets the link go (`close`: a click still running is waited for, nothing when a send window has the link, the Floor job
lock, then the queue; a session cut off by its watchdog leaves the look and the reading for the next start).
`library_store` / `shown` are the .pyw's, so the library page shows Put on Floor as Full / Remove from Floor and the Floor
view as Windows does; `view_options` gives `nam_view.js` `storeShown` and `storeModels`. While HX Edit is open:
`link_script` installs the 8-1 link once (`LINK_HEAD`, now shared with the settings' body) with
`installFloorStoreLiveMac` (busy, pause, the gate, a Remove's presets from `namView.storeUsers` with the binding's
`peekValue`) behind `floorStoreLiveExports`, only on a Floor that reported a store; `attach` makes Windows' `LiveStore`
on the script's exports with the Floor job lock the settings use; `library_action` routes `storeSend` / `storeRemove`
(`floor_store_live.click`), `storeList` and `storeRemoveNumber` as the .pyw does. `MacLayouts`: the store on the library
page and those four actions to it. Tests first (`tests/test_mac_floor_store.py`, 23: the sessions, the trace line and the
library state checked against the .pyw's own functions, the link and the install run in Node, the routing, the order of
the USB jobs). No shared file changed.
*Not in this slice*: TONE3000's Put on Floor and the NAM sidebar's store card (TonePreview gets no `floor` on the Mac
yet), the Lite migration, the Lite store's `liteStore` / `pedalStore` / `storeBlocks` view options (a Lite block's Model
read as a store number) and their binding options (8-3 has the binding side). They need a Lite-store Floor run first.
*Floor run (a store build only; not the owner's Floor today)*: check the Helix is connected; from the Workbench's
library, Put on Floor as Full one capture: the row says it went through HX Edit, the Floor view lists it; Remove it again
the same way; trace.log has `floorStoreLive` `ready` and each click's steps; quit (the close's queue has nothing to do).
Undo every edit, save nothing, Workbench on, quit with HX Edit's own Quit.

**Slice 8-5 record (TONE3000's Put on Floor).** `TonePreview` gets this launch's Floor answer (`floor=`, as the .pyw's
`floor=FLOOR_SEEN`) and, through `FloorStoreMac.attach_preview`, the live sender (`preview.live_store`) and the store's
last whole LIST (`preview.store_listing`, `floor_store.set_store_list`), so its card offers Put on Floor as Full and
Send / Remove through HX Edit as on Windows. Tests first (`test_mac_floor_store.TheTone3000Card`, 3). *Floor run*: a
store build, as 8-4. Still open: the Lite store's parts (view and binding options, the migration, the sidebar's card).

### Snapshot colours in the Workbench: scope (2026-12-21; the owner has no Floor at hand: "yes" to this one)

*Windows code read*: `workbench.html` `openSnapColors` / `pickSnapColor` ask `snapColor`; the .pyw checks it with
`checked_snapshot_color` and posts it; `focus_view.js` runs `target_binding.js` `setSnapshotColor`: dsp -1,
`snapshot<n>`, `@ledcolor`, Variant(5, n), the single-change flag, then the refresh flag, then read back.

*What the Mac has today*: the dots and the list show (the shared reading), but a pick goes nowhere, for two reasons.
`workbench_macos.CHECKS` has no `snapColor`, so the ask never reaches the script; and `target_binding_macos.js`
refuses `setSnapshotColor`. MAC-PROGRESS says HX Edit's own Set Snapshot Color has to be found first. It does not:
Windows does not call that function either, it writes the value through the edit buffer's write, which the Mac has
(`setEditBufferParam`, used by `renameSnapshot` with the same group, dsp and flags; Floor-checked for other values).

**Scope (Mac-only files, Windows untouched).** `CHECKS` gains `snapColor`; `setSnapshotColor` as Windows' on `writeOne`.
The look sync's `markChanged` / `clearUndo` stay refused: they do need HX Edit's own entries.
*Hypothesis*: HX Edit for Mac takes kind 5 for `@ledcolor`, as Windows' does. Its empty buffer keeps it as 6 (7a), and
its own Set Snapshot Color has not been read on the Mac, so only a Floor run settles it.

**Record.** Tests first (`test_mac_target_binding`: the two writes, every kind read, each refusal, the read back;
`test_workbench_macos`: the ask posted, and every request the .pyw checks is in `CHECKS`, so the next one cannot be left out
unseen): 3 failed before the change, all pass after. No shared file changed.
*Floor run (prepared, not run)*: check the Helix is connected; `./start.sh`; on a preset the owner chooses, click a
snapshot's dot and pick another colour: the dot changes and keeps it (no "HX Edit did not change" word), HX Edit's own
snapshot colour and the Floor's switch (snapshot mode) follow, the Edit menu has one step; Undo takes it back. Save
nothing, Workbench on, quit with HX Edit's own Quit. Note the log's build (the third-party NAM Lite build from 3.80.0).

### A look change marks the preset unsaved: scope (2026-12-21; upstream #67's look sync, stage 2)

*Windows code read*: a preset's own look (This block, This preset) is a draft, `presetLookDraft`, until the preset is
saved. The .pyw's `mark_look` posts `markLook` / `unmarkLook` (`focus_view.look_mark_step`); `focus_view.js`
`lookMarkCommand` runs `target_binding.js` `markChanged` (one empty undo step, nothing written) or `clearUndo` (HX Edit's
undo clear, only while the mark is the whole history). `followUndo` hooks HX Edit's Undo and Redo and sends `lookFollow`
(`follow_look`: the draft parked or back). `nam_view.js` sends `presetRound` at a load, a save and a discard
(`preset_round`: the draft kept by the save of its own preset, else dropped). `drop_look_draft` at the start and close.

*What the Mac has today*: the shared scripts already send all of it, but `target_binding_macos.js` refuses the step and
the clear, `native_mac.js` refuses `onUndoRedo`, and no Mac file reads `presetRound` or `lookFollow`. **So a preset's own
look has never been kept by Save on the Mac**: it stays the draft, and the next preset's look takes its place.

*Read in HX Edit 3.82 for Mac (static, `MAC_FOCUS_EVIDENCE`)*:
- `beginCompoundOperation(0x80000000)` and `endCompoundOperation(0)` keep an empty group as a step, as Windows' do.
- `HelixEditorLibrarian::clearUndoStack` empties the records and keeps the position. It is called by name.
- `undoEditBuffer` / `redoEditBuffer` are three instructions each, side by side: too short to hook safely. Both go
  straight to `L6EdLib_UndoMgr::doUndo` / `doRedo` (the editor in x1), which are hooked instead.
- **Not as on Windows**: Save Preset and the preset name's unsaved style do not follow the undo history. Both ask
  `isEditBufferModified()` (vtable +0xc0). An empty step was not seen setting it; HX Edit's own Undo and Redo set it with
  `setEditBufferModified(true)` (+0xc8, a flag in HX Edit only). So the mark does the same.
- The name is redrawn by `HXPresetNameViewController::updateModifiedState`, which the undo buffer's change does not call.
  That change does reach the view as UI event 0x2f, so its `onUIEvent` is the place to call it: on HX Edit's own thread,
  with a view that is alive.

**Scope (Mac-only files, Windows untouched).** `markChanged` (the step, then the flag) and `clearUndo` in
`target_binding_macos.js`; `onUndoRedo` in `native_mac.js`, with the name's redraw; `MacLayouts` takes `presetRound` and
`lookFollow` and marks a look change; the launcher drops a draft left over at the start and the close. A draft an earlier
Mac build left is kept as the saved look, once: it was never offered to Save.
*A difference kept on purpose*: a look put back to the saved one clears the step but leaves the preset marked in HX Edit.
A block changed on the Floor meanwhile sets the same flag, so taking it off could hide a real change. HX Edit for Mac's
own Undo leaves it on as well.
*Not in this slice*: the redo keys (`onKeyMessages`), the live look on the Floor (`floor_live_change`), and the preset's
number kept under its name (`note_preset_name`).

**Record.** Tests first (16 failed before the change, all pass after): `test_mac_target_binding` (the step, then the flag;
no step, no flag; the clear; each refusal before anything is touched), `test_focus_view_native` (the two hooks and the
name's redraw at UI event 0x2f only), `test_native_mac_layout` (what each rests on, 17 instructions read in the pinned
build), `test_workbench_macos` (one mark for a look's changes, Save keeps the look, leaving drops it, Undo and Redo, the
old draft kept once), `test_mac_launcher` (the drops before the Floor is read and after HX Edit closes). No shared file
changed. *What the static reading cannot say*: that the name is redrawn as read, and that the empty step's Undo and the
clear leave the Floor alone.
*Floor run (prepared, not run)*: check the Helix is connected, stop if not; `./start.sh`; Workbench; pick a saved preset
that can be written over and back it up first (step 3 saves it: the owner's word for that save).
1. Change the look (This preset): the preset's name shows it unsaved, File > Save Preset can be chosen, Edit has one step;
   trace.log has `lookDraft` `mark` and `look-mark` with the position up by one. The sound does not change.
2. Undo in HX Edit's Edit menu: the look goes back (`follow` `park`); Redo: it returns (`restore`). The name stays unsaved.
3. Save Preset: `lookDraft` `saved`; load another preset and come back: the look is there. Then the first look again and
   Save, so the preset is as it was.
4. Change the look, load another preset without saving: `dropped`, and back on the first one the saved look shows.
5. Change the look and pick the saved one again: `look-unmark`, Undo greyed; the name still shows it unsaved (as scoped).
6. Undo every edit, save nothing more, Workbench on, quit with HX Edit's own Quit. Note the log's build (the third-party
   NAM Lite build from 3.80.0, not stock 3.80).

### The send window says why it stopped (2026-12-21; Floor run s91's two findings; the owner: "next item?")

*Code read (Windows first)*: `floor_send_window.pyw` runs `Window.work` on a thread, and every answer reaches the page as
`{'event': 'finished', 'last': ...}`, which `finish` words ("Not finished", the message, Resume). An exception in `work`
puts nothing: the window keeps its last line, its bar and its Cancel, and `running` stays true. Windows does the same.
`floor_send.py` words what is missing with "run setup.ps1 again" (`readiness`, `tool_command`, `status_command`), on the
Mac too. `FloorActions.hand_over` gives a refusal to `say`; the launcher hands that on as the state's `said`, which no page
draws, so the Workbench and Focus Mode show nothing when the window did not start.

**Scope (Mac-only files, Windows untouched).**
1. `floor_send_window_macos.py`: a `threading.excepthook` that finds the window in the traceback (the frame of `work`, its
   `self.events`) and puts `finished` with an error, so the .pyw's own end screen says it. The traceback still goes to stderr.
2. `floor_tools_macos.mac_words`: `setup.ps1` read as `./setup.sh`, for that error and for what `FloorActions` says
   (`MacLayouts._floor_actions_for`). `setup.sh` gets or updates the Floor tools and builds the app, as the words promise.
3. `MacLayouts._hand_over`: a refusal is shown as a notice in the pane that asked, and traced.
*Not in it, all shared files (the owner's OK first)*: the same silent stop on Windows, the "Floor connection" sheet's
"Run setup.ps1 again" (`floor_packs.js`), and a refusal on the Floor look page over Classic, whose line is TonePreview's
(traced only).

**Scope, the shared part (2026-12-22; the owner: "yes").** `floor_send.SETUP` is this computer's setup script (`setup.ps1`
on Windows, so its words do not change; `./setup.sh` on a Mac) in every "run ... again", and the page gets it as
`connection.setup` for the Floor connection sheet. `floor_send_window.pyw` runs its work through `work_or_say_why`: an
exception ends on "Not finished" with the reason, on Windows too. The Mac's own hook and `mac_words` then go.
*Not in it*: `floor_capture_store.py`'s "setup.ps1 gets them", the capture store's note when its converter is missing.

**Record, the shared part (2026-12-22).** As scoped, in its own commit: `floor_send.py`, `floor_send_window.pyw`,
`floor_packs.js`, five tests failing before it; the same change on `mac-groundwork`. The Mac's hook and `mac_words` are
gone; the refusal's notice and the real-window test stay. Not run on Windows yet.

**Record, the Mac-only part (2026-12-21).** As scoped; no shared file changed. Tests first (7 failed before the change): `test_mac_send_window_front`
(`TheWindowSaysWhyItStopped`: the hook, the words, and the real .pyw through the bootstrap with no Floor tools: "Not
finished", "The Floor tools are not there: run ./setup.sh again.", Resume; before, it stayed on "Waiting for HX Edit to
close ..."), `test_mac_floor_look` (the refusal shown in the pane that asked, an older line never given as the reason).
*Run in the built app (2026-12-22, build of 9444b63a; no Floor, no USB, nothing of the owner's touched)*: the app's own
Python started its send window (`--check`, a scratch data folder, no Floor tools). Read from the live window: "Not
finished", "The Floor tools are not there: run ./setup.sh again.", Resume and Open HX Edit Unbound; every text fits its
520x250 window. *Not seen*: a picture of it (macOS refused: no Screen Recording permission), so how it looks on screen is
unchecked. Neither button was pressed.

**A test's timing (2026-12-22; the owner: "yes").** `test_training_tools`'s `test_cancel_cleans_up` failed now and then:
the download's thread starts inside `ToolsJob(...)`, so its stand-in command could cancel `job` before the test had it.
Scope: the test waits for the job first. Test only; `nam_tools.py` is unchanged, on Windows too.

### The small Mac gaps: scope (2026-12-22; the owner: "do the small gaps")

1. **The Floor look page over Classic says why a send did not start.** *Code read*: on Windows TonePreview's own
   `FloorActions` says it through `status`, its page's line. On the Mac Send / Apply now / Check go to
   `MacLayouts.look_hand_over`, whose refusal is only traced. The page's line is the last `status` the session was sent:
   `pane_host_macos.m` keeps that command whole and draws the card from it. *Scope (Mac-only files)*: `look_hand_over`
   answers with the reason, and `MacToneBrowser` sends its last `status` again with those words. The rest of that
   command (slots, trial, inventory) stays as TonePreview sent it. Not `browseError`: that also marks the catalog as failed.
2. **The capture store's note names this computer's setup script.** `floor_capture_store.CONVERTER_MISSING_MESSAGE`
   takes `floor_send.SETUP`. *A shared file (the owner: "do the small gaps", asked with this message named)*: its own
   commit, and on `mac-groundwork`. The words do not change on Windows.
3. **The redo keys (upstream #67's `onKeyMessages`).** *Windows code read*: while a pane is on, Ctrl+Y and Ctrl+Shift+Z
   in HX Edit's own window are the page's Redo whenever that is lit (`focusRedoKey`), taken before HX Edit's loop runs
   them. It matters for a look draft parked by the undo clear: HX Edit has nothing to redo then, only the page has.
   *HX Edit 3.82 for Mac read* (`MainMenu.nib`): Undo is Cmd+Z and Redo Cmd+Shift+Z (tags 208, 209); nothing has Cmd+Y.
   Menu keys pass `-[NSApplication sendEvent:]`, where the window host already sits. *Scope (Mac-only files)*:
   - `window_host_macos.m` gives a key press its character, its modifiers, whether it repeats, its time, and whether the
     keyboard is in one of our panes. Such a press is the page's own (`undoKey` takes Cmd already; a text box keeps its
     own Redo). On Windows a pane is a window of its own, so HX Edit's loop never has it.
   - `native_mac.js` `onKeyMessages`: Cmd stands for Ctrl; Option or Control held is not a redo key. Only in HX Edit's main
     window. A key taken is swallowed there, so the menu does not run it as well. The view and the Workbench share one
     window layer (the host has one handler).
   A key not taken (Classic, nothing to redo, Cmd+Z) goes to HX Edit as before.
4. **Three live-look tests fail after `test_workbench_floor_send`.** `FloorActions.hand_over` sets
   `floor_send.HANDED_OVER` for the rest of the run, as it should in the app; `FloorActionsTests` leaves it set, and
   `LiveLook.watch` then never starts a worker. Test only: that class puts it back.

**Record (2026-12-22).** As scoped, each in its own commit, each test seen failing first.
1. `test_mac_floor_look_page`: the refusal answered and sent as the page's line with the rest of its status kept; nothing
   said for a send that started. *Not seen on screen.*
2. `test_floor_store_queue`: the note as the queue keeps it, with this computer's script. Also on `mac-groundwork`, with
   the test of 4. Not run on Windows yet.
3. `test_window_host_macos` (the real library in a throwaway app: a key's character, modifiers and repeat, the keyboard in
   a pane or not, a swallowed key never reaching the app), `test_focus_view_native` (`focusRedoKey` driven by those presses:
   only Cmd+Y and Cmd+Shift+Z are taken, and only while there is something to redo; one window layer for both users).
   *Not run in HX Edit*: it needs a preset, so a Floor. *Hypothesis until then*: HX Edit's window reports its Cmd keys here
   before its menu acts on them, as AppKit does for any app.
4. `test_workbench_floor_send` before `test_floor_live`: 130 passed (3 failed before).

Suite: 3,751 passed, 149 skipped. The app was not rebuilt.

*Floor run for the redo keys (prepared, not run; after steps 1 to 5 of "A look change marks the preset unsaved")*: check the
Helix is connected, stop if not. Workbench on, a saved preset, nothing to undo.
1. Change the look (This preset), then the page's Undo: the look goes back. Click an empty part of HX Edit's own window (not a
   pane), press Cmd+Shift+Z: the look returns; trace.log has `redo-key` with `key` `ctrl+shift+z`, `via` `send-event`, `taken` true.
2. The same with Cmd+Y (`ctrl+y`). With nothing to redo, Cmd+Y does nothing and Cmd+Shift+Z is HX Edit's own.
3. Change a knob, Cmd+Z, Cmd+Shift+Z: one step back, one step forward, never two.
4. In a pane's text box, Cmd+Shift+Z is the box's own Redo. In Classic both keys are HX Edit's own.
5. Undo every edit, save nothing, Workbench on, quit with HX Edit's own Quit. Note the log's build (the third-party NAM Lite
   build from 3.80.0, not stock 3.80).

### Main merged again, and the snapshot amps on the Mac: scope (2026-12-24; the owner: "yes" to merging main into both branches here, not pushed, and to planning this)

**The merge.** Main at 64882457 (#81, #88, #92, #93, #94) is in `mac-support` (748fbc9d) and `mac-groundwork` (8d20ba80).
Conflicts in eight files on the first and five on the second; both sides kept, and every shared `src/` file is the same on
both branches. Shared files the conflicts touched: `focus_view.js`, `start-hx-edit-nam.pyw`, `workbench.html`. Suites on
this Mac: 4,126 passed and 151 skipped; 3,106 passed and 151 skipped. The rebuilt app opens without a Floor and
quits cleanly. *Not run*: a Floor, Windows.
What the Mac does with what came in, until the slices below:
- The Version row, amp per snapshot and the amps by number are not offered: the page draws them only from the library
  message's `amps`, which the Mac does not send. `test_workbench_macos` names `version` and `snapJob` as the two asks
  Windows checks and the Mac does not.
- The Floor settings page shows the build's Unbound settings (the reading is shared). Changing stays off until settings.json
  has `"floorSettingsChange": true` (`floor_settings_macos.changing`); Windows' is on by default since #81. Back up and
  Restore are not drawn (they need the page's `files`).

*Windows code read*: `amp_send.js`, `snapshot_amps.js`, `amp_rule.js` / `amp_version_rule.py`, `focus_view.js` (`snapJob`,
`versionLinks`, `focusVersionKnobs`, `keep`), `focus_view.py` (`checked_version`, `checked_snap_job`, `set_version_captures`,
`set_snapshot_edits`), `target_binding.js` (`setModelCapture`'s `keep`, `slotKind` / `writeKind`), `floor_amps.py`,
`floor_store_live.py` (`AmpSender`, `amp_queued`), `floor_unbound_files.py`, the .pyw (`amps_view`, `amp_action`,
`unbound_files`), docs/AMP-SEND.md, docs/FLOOR-SETTINGS.md.

*What the Mac already has*: the pages and shared rules ship in the app; `focus_view.js` runs `snapJob` through binding calls
the Mac has (`recallSnapshot`, `setIndex`, `setValue`, `writeTree`, `peekTree`); the link through HX Edit takes any store
request, so SUMMARY needs nothing new in `floor_link_macos.js`. No new HX Edit offset is expected.

**Slices, in this order.** Each: tests first, Mac-only files, its own commit.
- **9-1 A NAM block's number after a snapshot change.** Windows found on a Floor (2026-12-23) that HX Edit may keep Index
  as a 64-bit whole number (types 6 and 7) once a snapshot change brought it, and then refused to write it. The Mac's
  `target_binding_macos.js` had the same gap: `setIndex`, `peekSlot`, `peekModel` and `macStoredType` took 4, 5 and 8 only.
  Scope: `slotKind` / `writeKind` as Windows has them (a 64-bit one written as 4). This can affect captures today, on any
  Floor. *Hypothesis*: that HX Edit for Mac stores it so too; not seen yet.
- **9-2 The Lite store's options.** Left open in 8-4: the launcher does not pass `liteStore`, `pedalStore` and `storeBlocks`
  (view, `focusLiteStore`, binding), so a Lite block's Model is still read as an IR slot there. The .pyw's conditions, from
  `floor_firmware`. Everything after this needs it.
- **9-3 The Version row's switch.** `setModelCapture(..., keep)` on the Mac: the kept knobs written back inside the same undo
  step, then the refresh; the NAM A2 Full accepted only with `keep`; the keys written back returned. `version` in
  `workbench_macos.CHECKS`.
- **9-4 The amps in the library.** `amps_view`, `amp_action` and the migration of v0.10.0 records, as the .pyw's, in
  `floor_store_macos.py` / `workbench_macos.py`; `set_version_captures` from the live SUMMARY, else the start's; Send, Take
  off, Change number, Cancel and who plays a number, through `AmpSender` and `amp_queued`. Only on a Floor whose 0x4f says
  `versions: 1`. The Version row shows from here on.
- **9-5 Amp per snapshot.** `snapJob` in `CHECKS`; `set_snapshot_edits` from the settings page at the start and after each
  change, so the rule knows Recall from Discard (not read: judged as Discard).
- **9-6 The Unbound settings' files.** `floor_unbound_files.Files` in `floor_settings_macos.py`, `files` on the page, and
  `settingsSave` / `settingsOpen` in `pane_host_macos.m` (`hx_choose`: a save panel, and an open panel for .json) and
  `workbench_macos` (`checked_settings_chosen`). It does not depend on 9-2 to 9-5. *The owner's decision with it*: whether
  changing a setting is on by default on the Mac too. Recommended: only after a pack word was changed on a Floor from a Mac.

**Slice 9-1 record (2026-12-24; the owner: "Yes").** `macSlotKind` and `macWriteKind` in `target_binding_macos.js`, used by
`peekSlot`, `peekModel`, `setIndex` (so `setModelCapture` and `addCapture` too) and `macStoredType` (`setValue`,
`setValues`), as Windows uses its own. A 64-bit whole number is read, and written as 4; one that is no whole number is
refused as before. A fresh block's Index of that kind is still read a second time first, as on Windows. TONE3000's preview
binding (`observed`) takes 4, 5 and 8 only, on both. Test first (`test_mac_target_binding`, seen failing: the slot read as
none). No shared file changed. *Not tried on a Floor*, and not seen to happen on a Mac.
*Floor run (prepared, not run)*: check the Helix is connected, stop if not; note the log's build. A saved preset with a NAM
block: go to another snapshot and back, then pick another capture for the block. It plays, and nothing says "unexpected slot
value". The same after picking an IR for an IR block, and with a knob of the block. Undo every edit, save nothing, Workbench
on, quit with HX Edit's own Quit.

**Slice 9-2, scope in detail (2026-12-24; the owner: "Yes" to starting it).** On a Floor whose store holds its NAM Lite
captures a Lite block's Model is a store number, not a User IR slot; on one that takes only Pedal captures, the NAM Pedal
block's is. The Mac's copy already has the plain number knob there (`floor_catalog_loads`), but the scripts were not told, so
the selected block was no target at all and Put on block could not run.
*Windows code read*: the .pyw (`options`, `binding_options`, `set_store_captures` at the start), `tone_view.js`
(`storeSlotOf`, `selectedTarget`, `bindSelectedTarget`, `installPermanent`, `installStore`, the audition's refusal),
`tone_preview.py` (`install_store`, `put_in_store`), `nam_view.js` (`liteStoreIrParameters`, `liteStoreDropOf`),
`focus_view.py` (`frida_options`).
- `floor_store_macos.view_options`: `liteStore` with `storeBlocks`, else `pedalStore`, on the .pyw's conditions. The launcher
  gives the first and last to the binding and `tone_macos.js` too, and says `set_store_captures` right after the question at
  the start, before the panes' options are made (so `focusLiteStore` is in them).
- `tone_macos.js`: the selected block's store number read through the binding when HX Edit shows no IR slot control for it;
  a request with `store` (Put on block, Use, Load) changes the block only: its model and number as one undo step, or the
  number alone, confirmed by the block's own values. No IR slot, no import. Refusals before the write, as Windows'.
- Such a block takes no preview (Windows' words). A preview left in User IR 128 is never "given back" to a block whose
  number is a store number. A load without a store number is refused on such a Floor, so no IR slot lands on a block there.
- *Different from Windows, on purpose*: the target's label says "Model 5" for such a block, not the name of what User IR 5
  holds. And a model change HX Edit only half takes is undone, as the Mac's versions do.
- *Not on the Mac, so nothing to do*: captures dragged from HX Edit's own list, and the NAM categories in its model list.

**Slice 9-2 record (2026-12-24).** Built as scoped, in `floor_store_macos.py`, `start-hx-edit-nam-macos.py` and
`tone_macos.js`. Tests first (`test_mac_lite_store`, seen failing): the options against the .pyw's conditions on every kind
of Floor the tests know, the checks and refusals against Windows' own words and table, the write with a stand-in for HX
Edit. Three tests that read the old source lines follow the new ones. No shared file changed. On a Floor without such a
store none of it applies. *Not tried on a Floor*, nor in the rebuilt app.
*Floor run (prepared, not run)*: check the Helix is connected, stop if not; note the log's build, and that its 0x4f reports a
Lite store. (1) Select a NAM A2 Lite block: the library names it "block… · Model N", N as the Floor shows. (2) Put on block
of a capture already in the store: the number changes, it plays, one Undo brings the old one back. (3) Its Pedal version:
the block becomes NAM Pedal with its number, one Undo. (4) A capture not in the store yet: this writes to the store, so
only with the owner's OK for that run, then Remove from Floor. (5) Preview on such a block is refused. (6) The Workbench's
capture list on a Lite block shows store numbers, 128 included. Undo every edit, save nothing, Workbench on, quit with HX
Edit's own Quit.

**Slice 9-3 record (2026-12-24; the owner: "No, let's build more 1st", so nothing from here is pushed).**
`setModelCapture(..., keep)` in `target_binding_macos.js`, by Windows' rules: each kept value of the same kind whose default
differs goes back inside the switch's own undo step, then once with the refresh flag; the keys come back; the NAM A2 Full
only with `keep`; a knob HX Edit refuses never fails the switch. `version` is in `workbench_macos.CHECKS`. Test first (seen
failing). No shared file changed. The page offers the row only once the library sends its amps (9-4). *Not tried on a
Floor*; its steps are with 9-4's.

**Slice 9-4 record (2026-12-24).** `FloorStoreMac.amps_view`, `amp_action` and `migrate_amps`, the .pyw's three, and
`MacLayouts` hands the page the amps and its asks to the store (after the store's own actions, before the library's edits).
The rule's numbers come from the live summary, else the start's; unread, every version switch is refused. Only on a Floor
whose 0x4f says its store keeps every version; tested that the other four answers get nothing of it. Send, who plays a
number, Take off (refused while a preset plays it), Cancel and the queue run through the simulated store in
`tests/test_mac_amps.py`. No shared file changed. *Not tried on a Floor.* The Floor run (9-3 and 9-4, a version Floor):
Send an amp with two versions to a free number; the Version row on a block playing it: change a knob, switch, the knob stays,
one Undo brings both back; a control on a pedal still moves its knob; Take off refused while the preset plays it; undo all,
take the amp off again, save nothing.

**Slice 9-5 record (2026-12-24).** `snapJob` is in `CHECKS`, so the shared `focus_view.js` runs the job over the Mac's
`recallSnapshot`, `setIndex`, `setValue` and `writeTree`, all there since phase 3. `FloorSettingsMac` tells the version rule
Snapshot Edits at the start and after each change on the page (unread: a switch the rule needs it for is refused). No
shared file changed. *Not tried on a Floor.* The Floor run: a NAM block with its Model on Snapshots, another amp in
snapshot 2 from the grid; recall both and hear both; Switch and put back over three snapshots; undo all, save nothing.

**Slice 9-6 record (2026-12-24).** `floor_unbound_files.Files` made by `FloorSettingsMac.attach_files` once the changes are
there or known not to be, `files` on the page, the page's answer to it first, and the two panels in `hx_choose` (an
NSSavePanel named "HX Unbound settings.json", an NSOpenPanel for .json), checked by `checked_settings_chosen`. Backing up
works with changing off, from the start's reading; restoring needs it on. Changing stays opt-in on the Mac, as recommended:
no pack word has been changed on a Floor from a Mac yet. No shared file changed. *Not tried on a Floor, and the two panels
not yet seen on the page* (it needs a Floor that lists its settings). The Floor run: Back up, look at the file; with
`floorSettingsChange` true change one pack setting, Restore the file, answer, the setting is back.

**What a Floor must show.** 9-1: any Floor. 9-2 to 9-5: a build with a Lite store, and `versions: 1` for the last two; the
owner's Floor reported no store (s93), so tmuka's, or the owner's on such a build. 9-6: a build whose 0x4f has `set`.
Known on Windows and to expect here: Undo after a version switch is not reliable, a job over several snapshots is not one
Undo, and with Snapshot Edits on Discard the page refuses such a job. Floor runs follow docs/AMP-SEND.md's lists with this
project's rules (connected first, undo every edit, save nothing, Workbench on, HX Edit's own Quit, the build noted).

**Shared files.** None planned. If one needs a change it is asked first.

**Total:** roughly 4–6 weeks of calendar time, mostly set by Floor sessions. Phase 0 tells us whether that holds: if
Frida or the re-signed HX Edit misbehaves on macOS 27, everything after it moves.

## Decisions needed

- **Owner:** fork to `casuallite/hx-edit-unbound` and push this branch (nothing pushed yet).
- **Maintainers (Suddl3, savedadodo):** accept the native-adapter split (it touches Windows files, behaviour
  unchanged, guarded by the existing tests); a `macos-latest` CI job; whether new features must land with their Mac
  side or may be marked Windows-only; a license for the repository before larger contributions.
