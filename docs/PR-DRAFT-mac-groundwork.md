<!-- PR body for casuallite:mac-groundwork -> Suddl3:main, opened as #62 on 2026-12-12 (without the "Before opening" note). -->
# Platform seams: HX Edit's native calls behind a Windows adapter (groundwork for macOS)

Branch `casuallite:mac-groundwork`: nine commits on `main` at `736ee7c` (v0.8.2; `main` unchanged as of 2026-12-12).
It sits beside #52 (phase 0) and goes in before the larger Mac PR.
- `56c19cb` Platform seams: the library view's native calls behind a Windows adapter.
- `85cfc6b` insertBlock: a refused add or move puts the moved blocks back (a fix; see below).
- `6131330` The Workbench script's reads behind the same adapter (no change for Windows).
- `2dd1e78` The training tools' places off Windows, and Hear's output check on macOS (no change for Windows).
- `8f79b26` Level's editor side in a new `level_view.js`; `tone_view.js` keeps Windows' natives (no change for Windows).
- `9be2284` The Workbench's Levels can record a first guitar while NAM's input file is used (a fix; see below).
- `8d60aa8` `floor_send` finds a Mac HX Edit's `Helix.sym` (Windows places unchanged).
- `a7e4290` The send window waits for the Floor's USB link however the tool says HX Edit still holds it (a fix).
- `bc402a5` A preview does not ask to replace "something" in slot 128 while HX Edit's IR list is unread (a fix).

**Before opening:** the fork's `mac-groundwork` is at `a7e4290`. `bc402a5` is local only, and pushing it is a
fast-forward.

After it, the Mac PR changes only Mac-only files (`*_macos*`, `*-macos*`, `native_mac.js`): a test on the Mac branch
pins every other top-level file in `src/` to what this PR leaves.

## Why

The macOS build runs the same view, import gate and slot check as Windows (`nam_view.js`, `nam_import.js`,
`native_export_observer.js`, `automatic_slot_discovery.js`, `library_slot_state.js`). Those files called HX Edit
through Windows addresses, 32-bit layouts and Win32 window calls inline, and so did the Workbench script
(`focus_view.js`: Focus Mode, the Workbench, Classic+, Rig on stage). This PR moves every such call into one Windows
adapter, `native_win.js`, and has the shared files call it by role. Windows passes its adapter (or gets it by
default); the Mac build passes its own later.

## What changes

- **`native_win.js` (new):** the Windows addresses, byte guards, struct layouts (`native.layout`), window system
  (`native.ui`), import api, export-observer api and discovery waker, moved unchanged out of the shared files.
- **`nam_view.js`:** calls HX Edit by role through the adapter. It adds `libraryDockPanel()` (read-only, unused on
  Windows), `afterCallback` (runs the action at once on Windows) and two `nam-list` trace lines.
- **`focus_view.js`:** its own reads of HX Edit (the platform check and its byte guard, a widget's origin `0x3b7e00`,
  a widget's id, rectangle and parent `+0x54`, the editor's undo index and ring size `+0x294` / `+0x290`, the model
  selector's notification hook `0x218a00`, and the research chain probe) move unchanged to
  `native_win.js` `createFocusViewNativeWin()`. `installFocusView` takes the adapter as its last argument, Windows' by
  default, so the `.pyw` is unchanged (`native_win.js` is in the same script). The guard table is now a function,
  `focusViewGuardsWin()`, because `native_win.js` holds only functions (the Node replays load it twice).
- **`nam_import.js`:** the shared import gate. Each platform hands in its import api; the dialog's `cancelled()` is
  never called on Windows.
- **The slot check** (`native_export_observer.js`, `automatic_slot_discovery.js`, `library_slot_state.js`): it takes
  its observer api and waker from the platform, with Windows as the default.
- **Launchers:** `launch_core.py` holds the start-up steps both launchers share, and `user_data.py` gives the editor
  folder per platform. The `.pyw` uses both, and `build-windows.py` ships `native_win.js`.
- **Address map:** `docs/hxedit-addresses.json` (and `HXEDIT-ADDRESSES.md`, rendered from it) names `native_win.js`
  as the user of the 73 addresses it now holds, and of the eight `focus_view.js` read (`0x218a00`, `0x3b7e00`, the
  chain probe's entries and the editor's class table); the entries are otherwise unchanged. `hxedit_map.py` skips
  `native_mac.js` as a macOS script, as it skips `nam_macos.js` and `tone_macos.js`.
- **`level_view.js` (new):** Level presets' `level*` actions (state, prepare / restore, ties, apply and undo per
  snapshot, save) move unchanged out of `tone_view.js` into `createLevelView(native)`, which names no address or offset.
  `tone_view.js` keeps the Windows parts (the editor's vtable `0x963dfc`, its property get / set `+0x88` / `+0x7c`, the
  Variants, the save `+0x118`) and hands them in. The `.pyw` loads `level_view.js` just before `tone_view.js` in the
  same script, and `build-windows.py` ships it.
- **Training tools:** `nam_tools.py`'s `venv_python()` / `base_python()` and the pins file follow the platform. On
  Windows they are still `Scripts\python.exe`, a `python.exe` or `py`, and `requirements-train.txt`. On macOS the
  pins are `requirements-train-macos.txt` (new: the Windows pins resolved for arm64 and Python 3.13).
  `nam_ab.default_output()` asks a Mac-only module on macOS, so Hear refuses to play out of the Floor there too.
- **`floor_send.py`:** `hx_edit_res()` also finds `Helix.sym` inside a Mac HX Edit.app (Windows places unchanged).
  Two tests that run the hx-unbound-floor tools take `HX_EDIT_RES` from it and skip when no res folder is found.
- **`navigation_host.py`:** takes the platform's presence check and whether TONE3000 listens for device changes
  (defaults: Windows' PnP list, yes), next to #50's `on_floor_gone`.
- Small follow-ups in `dsp_costs.py`, `floor_send.py`, `focus_view.py`, `nam_catalog.py`, `nam_level.py`,
  `nam_library.py`, `nam_modes.py`, `nam_tools.py`, `tone3000.py`, `tone_preview.py`: each reads the editor folder
  from `user_data.folder()` in place of its own `%LOCALAPPDATA%\HX Edit NAM` (the same folder on Windows).
  `nam_modes.py` also asks the firmware question with a macOS list chooser on macOS; Windows keeps its own.

## Changes what Windows does (please review these six)

1. **Preset reader.** The strict preset reader now reads a Floor preset's `controller`, `irUuidTable` and `footswitch`
   global nodes; before, a preset with them was refused as `unsupported-global-node`. An IR parameter on a controller
   counts every slot from `@min` to `@max` (either way round), in the preset's slots and in a version swap's count.
   A bad range is refused as `invalid-slot-value`. Found on a Floor preset that has these nodes (Mac slice 7a-2).
2. **Model caption.** When no padlock is shown, the caption is now fitted to the menu's measured width. This affects
   Windows builds without the NAM categories. Beside a padlock it keeps the 21-character limit, as before.
3. **A refused insert puts the chain back** (`target_binding.js` `insertBlock`, used when a capture is dropped between
   two blocks). Inside its one undo step the blocks after the place move first, then the block is added. When HX Edit
   refuses the add (`-8611`, no room on that DSP) or a move, the step is closed with the refusal, and HX Edit then
   keeps no step and puts nothing back: the moves stayed done with no Undo. Now the blocks already moved go back, in
   the reverse order, with flags 0, before the step is closed, so a refusal changes nothing. It uses only the move
   entry `insertBlock` already calls; no new address or guard. How HX Edit closes a refused step was read from
   HX Edit 3.82 for Mac (`endCompoundOperation` skips `completeUndoableAction`; its undo manager cannot cancel a
   step) and checked on a Floor from the Mac; Windows' `0x5044b0` is assumed the same, from the same code.
   `tone_view.js` already words the refusal ("HX Edit did not take the capture there.").
4. **The Workbench's Levels list gains "Record a new guitar…"** (`workbench.html`), as the library pane's list already
   ends. Before, with NAM's input file found and no guitar recorded, the Workbench picked the file and gave no way to
   record (its "No guitar recorded yet" entry cannot be chosen). Choosing the new entry starts the recording and leaves
   the signal as it was.
5. **The send window waits on more of the tool's words** (`floor_send.link_held`, used by `floor_send_window.pyw`'s
   wait-and-retry and Check the Floor again). The window waits up to `WAIT_FOR_LINK` while HX Edit still holds the
   Floor's USB link. That covered only the tool's busy flag. It now also covers pyusb's and hx_ctl's own words
   ("cannot claim", "in use", "Access denied", Errno 13). A Mac Floor run stopped at "Not finished" at once on such
   a message while HX Edit was still letting go. Windows has the same order (the window first, HX Edit closed after),
   so it gets the same wait. Art packs' reading calls such a stop busy, with the same words.
6. **A preview while HX Edit's IR list is unread** (`nam_view.js` `slotsRead`, `tone_view.js` `floorPreviewPlan`).
   Before, during a link drop or while the Floor was loading, every slot read as "in use, no name", and a preview asked
   "Slot 128 is in use. Replace it to preview?" about an empty slot. Now the plan says the list is not read yet and
   offers nothing to replace.

## Tests

- Also new or extended: `test_nam_level.py` (`level_view.js` names no address; the probe runs the moved functions),
  `test_training_tools.py` / `test_optimize_ab.py` (the places per platform, Windows' unchanged), `test_workbench.py`
  (the Levels entry), `test_floor_send.py` / `test_workbench_floor_send.py` (`hx_edit_res`, `link_held` and the wait),
  `test_floor_reference.py` (the unread list).
- New: `test_native_win.py` (the Windows facts are in the adapter, unchanged), `test_platform_seams.py` (the shared
  files name no register, address or window system; Windows is the default; the hooks read the manager as `self`),
  `test_nam_import_split.py` (the gate knows no platform; Node replays of the gate over a recorded api, loaded with
  `native_win.js`), `test_focus_view_native.py` (`installFocusView` names no address, offset or Frida call and
  installs under a stand-in adapter with no Frida globals; on fake x86 memory the Windows adapter reads the old
  offsets, hooks the old address, checks the old guard with the old sentences and probes the same five entries).
- `test_insert_between.py`: its fake HX Edit no longer puts the chain back on a refusal (as HX Edit), with a case for
  a capture dropped between blocks on a full DSP.
- Existing tests follow the moved names (`test_focus_view.py`'s guard, `test_workbench.py`, `test_undo_after_load.py`,
  `test_swap_one_undo.py`'s harness among them). `test_nam_modes.py` makes the same change as #52 (loading the `.pyw` on any
  OS), so the two merge cleanly in either order.
- `test_hxedit_addresses.py` passes. The map already names `native_win.js` for the moved addresses (in `56c19cb` and
  `6131330`). Its four checks against the installed `HX Edit.exe` skip on a Mac.
- **Run on macOS only** (at `bc402a5`, 2026-12-12): 1,259 passed, 53 skipped, none failed. Deselected:
  `test_workbench_floor_send.py::SeenTests::test_a_send_says_how_long_from_what_it_writes`, which times a real send.
  **Not run on Windows or with HX Edit on Windows.** The `windows-latest` CI job is the first Windows run.
  Recommended before merging: launch the Windows build on a Floor once and check:
  - NAM tab, Import, slot check, and a preset with a controller on an IR parameter.
  - The Workbench and Focus Mode opened (the chain, a knob, Undo).
  - A capture dropped between two blocks on a full DSP: the chain unchanged, no Undo step.
  - Level presets on one preset (state, apply, Undo), and the Levels list's "Record a new guitar…".
  - A TONE3000 preview.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
