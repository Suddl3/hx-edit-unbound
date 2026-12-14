<!-- PR body for casuallite:mac-support -> Suddl3:main, opened as a draft 2026-12-12 (waits for #62). -->

# HX Edit Unbound on macOS (Apple Silicon)

> **Draft, opened so the work is visible; not ready for review yet.** It waits for #62 (the groundwork). Until #62 is
> merged, this diff also shows #62's shared changes and #52's phase 0. Once they are in `main`, `main` is merged here
> and the diff shrinks to the Mac files (see Merging).

This PR builds on the groundwork PR #62 (platform seams, `native_win.js`), which needs to be merged first. It adds the
macOS build: HX Edit 3.82 for Mac (arm64), checked on a real Helix Floor. **It changes no file that Windows runs.**
Every top-level file in `src/` that the Windows build runs is pinned by SHA-256 (`tests/test_windows_untouched.py`,
`tests/fixtures/windows-files.sha256`), and the pins equal what the groundwork PR leaves.

The plan, the scope of each slice, and every Floor log (runs s1–s89) are in
[`docs/MAC-PLAN.md`](docs/MAC-PLAN.md). Where the work stands is in [`docs/MAC-PROGRESS.md`](docs/MAC-PROGRESS.md).

## How it works on the Mac

HX Edit for Mac keeps its C++ symbol table (about 43,000 named functions). Every hook is found **by name at launch**
(`XGWidget::FindChild`, `HelixEditBufferContext::getDspLoad`, …) instead of by address. A missing name stops the
launch and names what it could not find. Each struct offset read on arm64 cites the instruction it comes from (symbol
+ offset, the instruction and its bytes), and the tests check those against the installed HX Edit when it is present.

The feature logic is the same shared code Windows runs (`nam_view.js`, `focus_view.js`, `level_view.js`,
`target_binding.js`, `workbench.html`, the Floor tools, …). The Mac passes in its own adapter where Windows passes
`native_win.js`.

## What is in it

Only Mac-only files in `src/`: `native_mac.js`, `*_macos*` / `*-macos*` and the `libusb_macos/` folder.
- **Launcher and app:** `start-hx-edit-nam-macos.py`, `macos-launcher.m`, `build-macos.py` (builds a signed
  `HX Edit NAM.app` from the user's own HX Edit, with its own Python, Frida and Gadget pinned),
  `prepare_editor_macos.py`, `hx_window_place_macos.py`.
- **Panes:** `pane_host_macos.m` (one in-process WKWebView host for every page: the library, TONE3000, the
  Workbench, Levels, the DSP meter) and `window_host_macos.m`. `pane_macos.js` and `workbench_macos.py` handle the
  layouts.
- **HX Edit side:** `native_mac.js` (the adapter: the library, the import gate, the slot check, the Workbench reads),
  `target_binding_macos.js`, `setlists_macos.js`, `chain_macos.js` (the chain pictures), `dsp_meter_macos.js`,
  `tone_macos.js`.
- **Devices and audio:** `device_watch_macos.py` (IOKit), `midi_macos.py` (CoreMIDI Program Change), `audio_macos.py`,
  `nam_level_measure_macos.py`. The Floor tools: `floor_host_macos.py`, `floor_tools_macos.py`,
  `floor_firmware_macos.py`, `floor_send_window_macos.py`, and `libusb_macos/`.
- **Removed:** `nam_macos.js` and `tone_browser_macos.m` (from the hx-edit-nam fork, 53 and 17 hard-coded offsets).
  The shared view with `native_mac.js` and `pane_host_macos.m` replaces them.
- **Outside `src/`:** `setup.sh` / `start.sh` (new), and README's macOS start with a third column in the Firmware
  table, "Not on macOS yet". FLOOR-SETUP gets the Mac setup, update and folder, plus Gatekeeper and quarantine. CI
  gets a `macos-latest` leg in the tests matrix (`fail-fast: false`; Windows-only tests skip themselves). There are
  41 new `tests/test_mac_*.py` files, other new tests and small Objective-C probes (`tests/*_probe.m`), and Mac-adapter
  cases added to `tests/test_focus_view_native.py`.

Against `mac-groundwork`: 96 files, +30,987 / −877.

## What works on the Mac (checked on a Helix Floor)

The Floor runs a third-party NAM Lite build from 3.80.0 (NAM A2 Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. The
Mac runs macOS 27 with HX Edit 3.82 arm64. Each check was driven through the UI, and the run is logged in MAC-PLAN.md.
- **Start and library:** HX Edit is held until the hooks are in, then the NAM tab lists captures with their slot
  numbers. Import, Cancel, Copy / Paste, Export and Clear (with the slot protection) work, and so do the IR tab's dots.
  The selection follows the NAM block.
- **TONE3000:** search, preview through User IR 128 and back to empty, load, Pedal versions.
- **The four layouts:** Workbench, Classic+, Rig on stage, Classic. This includes Focus Mode, the picker
  (with a drop between two blocks), Save / Export through HX Edit's File menu, and a stored preset renamed at the next
  Save.
- **Levels:** Level presets (state, prepare / restore, apply, Undo), Record my guitar (macOS's microphone prompt), and
  a scan of a preset's snapshots.
- **Audio and training:** the training tools (download and a light training on the CPU), and Hear on the Mac's
  speakers.
- **Floor tools:** Floor look, Art packs, Send to Floor (44 min against Windows' 40), Apply now, Check the Floor again.
  The send window opens centred on HX Edit's window, in front of it.
- **Chain pictures** (large pictures, names, glow, the selected outline), **the Classic DSP meter**, Program Change
  over CoreMIDI, and HX Edit reopening on the Floor's screen.
- **Packaging:** `./setup.sh` on a fresh clone with empty caches (32.6 s; exit 0). No Gatekeeper prompt, because a
  git clone is not quarantined.

## Screenshots (macOS 27, HX Edit 3.82 arm64, on the Floor)

Taken in Floor run s90; click one for full size (1920×1013).

| | |
|---|---|
| **Workbench:** the chain's pictures with block names, the selected NAM block (IR slot 3) and its controls. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-workbench.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-workbench.png" width="560" alt="mac-workbench.png"></a> |
| **Classic+** on the same preset. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-classic-plus.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-classic-plus.png" width="560" alt="mac-classic-plus.png"></a> |
| **Rig on stage** on the same preset. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-rig-on-stage.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-rig-on-stage.png" width="560" alt="mac-rig-on-stage.png"></a> |
| **Classic,** HX Edit as Line 6 made it, with the DSP meter (`DSP 1 69.1/75`) on its redo row. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-classic-meter.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-classic-meter.png" width="560" alt="mac-classic-meter.png"></a> |
| **The NAM library** in the Workbench: captures on this Mac and on the Floor, versions, slots used. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-library.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-library.png" width="560" alt="mac-library.png"></a> |
| **TONE3000** in the Workbench, ready to audition on the selected NAM block. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-tone3000.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-tone3000.png" width="560" alt="mac-tone3000.png"></a> |
| **Levels** in the Workbench. | <a href="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-levels.png"><img src="https://raw.githubusercontent.com/casuallite/hx-edit-unbound/e2860af2b203b2204072bfbbcea3d7606a949a49/mac-pr/mac-levels.png" width="560" alt="mac-levels.png"></a> |

## Not done or not checked on the Mac

- Two Workbench asks the page has and the Mac does not (`workbench_macos.NOT_ON_MAC`): `tool` (Windows opens a
  Workbench tool in its own window; the Mac opens it on HX Edit's screen) and `menuBar` (Windows' "Show HX Edit's menu
  bar", which may not apply to a Mac's menu bar).
- Not checked on the Floor: a rename on a preset with unsaved changes, the real-gear picture packs (247 MB), a
  cold-start send window.
- Docs written as "if / may", because not observed: a ZIP download (quarantined), Privacy & Security's Open Anyway.
- Seen once and not again: s61's first launch showed no Workbench page.

## Tests

- `mac-support` on macOS: 2,135 passed with one test deselected. The deselected test,
  `test_workbench_floor_send.py::SeenTests::test_a_send_says_how_long_from_what_it_writes`, times a real send.
- Checks against the installed HX Edit for Mac (symbols, cited instructions) skip without it, so the `macos-latest`
  job runs the rest. **The CI matrix itself has not run yet** (no PR yet). The fork's `mac-support` is at `80d46c3` (pushed 2026-12-12).
- Windows: this PR changes no file Windows runs; `test_windows_untouched.py` fails if one changes.

## Merging

After the groundwork PR is in `main`, merge `main` into `mac-support`. The only conflict is an add/add in
`tests/test_focus_view_native.py`: take `mac-support`'s copy, which is the groundwork copy plus the Mac adapter's
cases. A dry `git merge-tree` of the two branches (2026-12-12) gives exactly `mac-support`'s tree otherwise. The branch
history (about 180 commits) holds the shared changes as twin commits of the groundwork ones, so a squash merge may
read better.

## Questions for the maintainers

1. **CI:** keep the `macos-latest` leg in the matrix, or make it a separate job or optional?
2. **Features from here on:** must new features land with their Mac side, or may they be marked Windows-only and
   ported later? (`workbench_macos.NOT_ON_MAC` and README's third column are where a gap shows.)
3. **License:** the repository has none yet. Worth settling before a contribution this size.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
