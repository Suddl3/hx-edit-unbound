# Mac port: progress (overnight run from 2026-12-10)

The plan, scopes and Floor logs are in `docs/MAC-PLAN.md`. This file says where the work stands, what comes next,
and what waits for the owner. Re-read both after every context compaction.

## Rules kept (from the owner's handoff)
- Read the Windows code first; scope and findings in MAC-PLAN.md before coding; tests first; implement; build
  (`python3 src/build-macos.py "/Applications/Line6/HX Edit.app"`); full suite
  (`.venv/bin/python -m pytest -q -x --deselect tests/test_workbench_floor_send.py::SeenTests::test_a_send_says_how_long_from_what_it_writes`,
  in the background); commit after each slice ("Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>").
- Shared (Windows-run) files: own commit, `tests/test_windows_untouched.py --update`, cherry-pick onto
  `mac-groundwork` (in a temporary worktree; the manifest is left out there).
- No pushes, forks or PRs. PR-DRAFT files untouched. No TONE3000 key read. Nothing from src/build/ committed.
- **Floor runs overnight (owner, 2026-12-10, later message):** the Floor stays on and connected, and I may run the
  plan's Floor checks myself under the existing rules: `ioreg` check first; stop, write nothing, quit and note it on
  "No device connected"; undo every edit and check it on screen and in the Edit menu; change no preset content and
  save nothing; close HX Edit afterwards; say "third-party NAM Lite build from 3.80.0, not stock 3.80" in every log.
  **Not done overnight, noted below instead:** saves, anything written to the Floor's storage (Send to Floor, Apply
  now), audio played out loud (Hear on the speakers), anything needing the owner at the pedal (guitar takes, replug).
- **No computer control overnight (owner, 2026-12-10, third message):** the owner cannot answer permission prompts
  until morning. No step that drives the screen, mouse or keyboard (the app_* tools on HX Edit) or that would stop at a
  permission prompt. Such a step is skipped: what was done is committed, and the skipped check is listed below with
  why. In practice every Floor check that needs HX Edit's window waits for the morning.

## Done
- 4-1, 4-1b (firmware asked at launch; copy follows the Floor): Floor checks passed.
- 4-2 (Program Change on CoreMIDI), `0f96c4a`: Floor check s42-1 passed.
- 4-3 (training tools and Hear): shared `534137d` (cherry-picked `2dd1e78` onto mac-groundwork), Mac `6cc0925`.
  Download checked (61.7 s, 1.4 GB). Light training (16 layers, 3000 steps, CPU): 8184.5 s, ESR 0.01153 → 0.0108.

- 4-4 Level presets, the editor side (way (a)): shared `10f90a7` (cherry-picked `8f79b26` onto mac-groundwork),
  Mac commit after it. Floor check skipped (see below).

- 4-5a Level measuring backend (Mac-only): Core Audio measurer, Meter, CoreMIDI load_preset, Level on in the library
  pane, the app's microphone usage string. Offline tests only.

- 4-5b the Workbench's Levels page and the Unbound menu's Level presets (a windowless session from tone_macos.js).

- 4-6 versions on a block (Mac-only): the block switched through the binding (one Undo step), knobs kept, roll back.
  Also fixes plain Load / Use on this Floor, refused since 4-1 because TonePreview names the block.

- 4-7 the Workbench's NAM library view (view, edits, its Floor actions in the session), Levels' kept choices, pins,
  and the page told when its session ends (a 4-5b gap). Not: import / picture / export (the pane has no file dialog
  on the Mac yet), Floor look (4-8).

- Phase 5 (part): `setup.sh` / `start.sh` (Mac-only, new). `./setup.sh --check` passes on this Mac; the build step
  was not run tonight (training used the built bundle).

- Known gaps after 4-5b / d9831a1 (2026-12-11, the owner chose them): "Level presets…" is hidden in the Unbound menu
  unless Level is on; the resize cursor is no longer set while the pointer is on one of our panes (2c503ee). Floor
  check s51 passed (`MAC-PLAN.md`).

- 4-8a Floor look's reads (824e668 shared `hx_edit_res`, 8cf490b): the Floor tools with HX Edit's libusb, the start
  and closing reads, Art packs' state in the Workbench. Floor check s59 passed (`MAC-PLAN.md`).

- 4-8b1 Floor look's choices and file, the art downloads, Restart's Done (792de02). Floor check s60 passed; the
  Gear art for captures (36 MB) is now on this Mac.

- 4-8b2 Floor look's writes (code): Send to Floor / Apply now / Check the Floor again through Windows' send window in
  the app's Python, HX Edit's own Quit from inside, the Mac's relaunch and caffeinate, the look at start and close.
  Floor checks: Check the Floor again passed (s61); Send to Floor found three gaps in s62 (Pillow cc71ac0; the
  Downloads guard, so the `.live.json` copy in the app's data folder; the window's wait for the link, shared 3c9a531).
  Send to Floor passed in s63 (44 min, 520 pictures and 25 scenes, verified after the Floor's restart).
  Apply now and the look at close passed in s64. 4-8b2 is done.
  s65: HX Edit's own Quit does not ask about unsaved changes (the edit stays in the Floor's edit buffer).

- 4-9 the NAM library's files and the Floor slots' Clear (code): Import .nam files or a folder, a capture's picture
  and Export through the Mac's own NSOpenPanel (hx_choose), Clear as on Windows. s66: Export, Import (file and
  folder) and a picture passed; s67: Clear of User IR 12 passed. 4-9 is done.

- 4-10 the Workbench's own Save and Export preset / Export setlist (code): HX Edit's own File menu items ("Save
  Preset", "Export Preset...", "Export Setlist...", read in s68) found by title, validated, sent from inside
  (`hx_editor_menu`, the script's `editorMenu`). s69: Export preset and Export setlist passed (HX Edit's own sheet,
  files in a scratch folder). s70: Save on 001 Manual Preset (unchanged) passed. s71 (Save while a preview
  plays) stopped before the preview: HX Edit's link was interrupted for a moment and the preview asked to replace
  "something" in slot 128 (empty, read again); nothing written. s72: Save while a library preview plays passed
  (the preview ended first, then HX Edit saved). 4-10 is done.

- 4-11 Floor look's Art packs "Show gear as" and the Workbench's Real gear names (code, bde3509): the choice kept
  through the shared `save_gear_choice`, the page's switch told; HX Edit's names (the launcher's renamed copy) and the
  panes' real-gear pictures follow from the next start, as on Windows. No offsets, no shared file. README's "Not on
  macOS yet" column is empty. Floor check s73 passed (real names in HX Edit's list and block title and in the
  Workbench after a restart, Helix names back after the next; no undo step, no modified dot). 4-11 is done.

- 4-12 the Workbench menu's Check Floor slots (code, fe85a14): asked of the script as the .pyw asks it, answered by
  `tone_macos.js` as `nam_sidebar.js` answers it on Windows (the shared view's `checkAllSlots`). Floor check s74
  passed (13 slots read back in 16 s, nothing changed). 4-12 is done.

- 4-13 the Mac's Unbound menu gains NAM library…, Check Floor slots, Mark NAM slots and Real gear names (code, 9b285fb),
  what Windows' Classic HX Unbound button has and the Mac's shared code does. Not in it: Floor look… over Classic, the
  chain pictures (new offsets: the owner is asked first). s75: NAM library… and Check Floor slots pass; the ticks
  failed (tagged 1, HX Edit answered them as its About item): fixed (af24175), ticks known by name. s76: passed (the
  marks off and on at once, the ticks shown, Real gear names ticked and unticked).

- 4-14 Floor look… over Classic from the Unbound menu (code, a6cb8fc); the page's Send / Apply / Check go the Mac's way.
  s77: passed (from Classic and over the library pane; nothing changed).

## Next
- **Main merged into both branches (2026-12-24; the owner: "yes")**: 748fbc9d on `mac-support`, 8d20ba80
  on `mac-groundwork`, main at 64882457. The app rebuilt from it opens without a Floor and quits
  cleanly; then pushed to the fork (the owner: "Yes"; PRs #62 and #63 merge again). Not run on a Floor or on Windows. The Mac side of the snapshot amps is
  scoped as slices 9-1 to 9-6 (MAC-PLAN.md "Main merged again, and the snapshot amps on the Mac").
- **9-1, a capture changed after a snapshot change (2026-12-24): done in code, Floor check waiting** (its record in the
  same part of MAC-PLAN.md). Pushed to the fork (77a71b4a, the owner: "Yes").
- **9-2, Lite captures on a Floor that stores them (2026-12-24): done in code, Floor check waiting** (its record in the
  same part of MAC-PLAN.md). It needs a Floor with a Lite store. Not pushed.
- **9-3, the Version row's switch (2026-12-24): done in code, Floor check waiting.** Not pushed (the owner: build more
  first).
- **9-4, the amps in the library (2026-12-24): done in code, Floor check waiting.** Not pushed.
- **9-5, an amp per snapshot (2026-12-24): done in code, Floor check waiting.** Not pushed.
- **9-6, Back up and Restore of the Unbound settings (2026-12-24): done in code, Floor check waiting.** Not pushed.
- **Snapshot colours in the Workbench (2026-12-21): done in code, Floor check waiting** (MAC-PLAN.md "Snapshot colours in
  the Workbench"). Written through the edit buffer as a snapshot's name is; HX Edit's own Set Snapshot Color was not needed.
- **mac-groundwork brought up to date (2026-12-21, the owner's OK; local, not pushed): a23df19b.** main (2804dcf, #65 to
  #84) merged as mac-support's dccbc1e4 resolved it, then cherry-picked: 3f7f1217, 202f3e66 and the 12 shared commits of
  tmuka's (d336e76a to 4b519b70). Every file Windows runs is byte-identical on both branches again. Two test files check
  the Mac's launcher only where it is. Not run on Windows yet.
- **A look change marks the preset unsaved (2026-12-21; upstream #67's look sync): done in code, Floor check waiting**
  (MAC-PLAN.md "A look change marks the preset unsaved", with the run's steps). Found on the way and fixed: no Mac file
  took HX Edit's saves, so a preset's own look was never kept by Save on the Mac. Still open from #67: the live look on
  the Floor.
- **The small Mac gaps (2026-12-22; the owner: "do the small gaps"): done in code** (MAC-PLAN.md "The small Mac gaps"). The
  Floor look page over Classic says why a send did not start; the capture store's note names this computer's setup script
  (a shared file, on `mac-groundwork` too, not run on Windows yet); Cmd+Y and Cmd+Shift+Z in HX Edit's window are the
  page's Redo while a pane is on (Floor check waiting, its steps in the plan); the live-look tests pass in any order.
- **The send window says why it stopped (2026-12-21; s91's two findings): done; its error screen
  checked in the built app (2026-12-22: its words and sizes read from the live window, no picture)**
  (MAC-PLAN.md "The send window says why it stopped"). The window's end screen and the setup script's name are in
  shared files (the owner: "yes", 2026-12-22), on `mac-groundwork` too; the notice for a refused send is Mac-only. Not run
  on Windows yet.
- Every waiting Floor check is done (s83–s86). Next: the work that needs no pedal (ask the owner which).
- **Floor checks from tmuka's test of #63 (2026-12-16; MAC-PLAN.md "The send window's picker and buttons on the
  Mac").** Fixed without a Floor: the `.live.json` picker no longer aborts, and the buttons are readable. Still to check
  with a Floor: (a) both fixes in a real send window (choose a `.live.json`; read the buttons); (b) the firmware
  question on a Floor mix such as `SPMN` (shared with Windows: what `detect` reads decides the catalog); (c) the Mac
  sleeping during a send, although `caffeinate -i -w` holds (ask tmuka: lid closed? `pmset -g assertions` during a
  send); (d) the pipe error during read-back with the Mac awake; (e) `look_a: true` on a build without Look A
  (`look_a_running()` is in hx-unbound-floor's tools). Floor run s91 (MAC-PLAN.md): (a) passed (picker and buttons, the owner at the
  Mac); (b) the Floor answers NAM Pedal, no Lite 16 / 14, and the catalog follows it, but the shared question is still
  asked first: fixed on the Mac (the owner: "Yes"), asked only when the Floor's profile is not known. (d) not reproduced in
  Floor run s92: a full send, 47 min 43 s, sent and checked, no pipe error. Left: (c) and (e), with tmuka / hx-unbound-floor.
- **To do, after #62 and #63 are merged (the owner, 2026-12-12): the Captures drawer lists the Floor's own captures.**
  Found while the owner tested the Mac build: the Workbench's Captures drawer listed none of the Floor's 11 captures
  (converted to `.wav` and imported outside HX Edit Unbound), and the IRs drawer leaves capture slots out by design.
  Not a Mac bug: shared code, so Windows does the same for captures its library lacks. `workbench.html` `DRAWERS.captures`
  lists `state.captures` (`focus_view.js` from `nam_view.js` `installedCaptures()`, this computer's library only);
  the Floor's other captures are `nam_view.js` `otherCaptures()` (`state.otherCaptures`), used only for the slot count
  and the library's Floor slots tab (TONE3000 rightly took slot 12). Idea: list them in the drawer too (the Floor's
  name, a plain NAM picture, kind "Other"), usable by drag and click. Open: the engine (NAM A2 Lite or Pedal) such a
  capture loads with. A shared (Windows-run) change: scope first, the owner's OK, its own commit.
- **Upstream prep (2026-12-12, the owner chose it; no push, no PR).** `origin/main` (Suddl3) unchanged since `736ee7c`
  (v0.8.2): no rebase. Every Windows-run `src` file in the manifest is byte-identical on `mac-groundwork` and
  `mac-support`: nothing shared moved since the last cherry-pick (`bc402a5`). The only shared test that differs,
  `test_focus_view_native.py`, differs by the Mac adapter's cases (Mac PR). `test_hxedit_addresses.py` already passes
  on `mac-groundwork` (the map moved to `native_win.js` in `56c19cb` / `6131330`; the memory note's "fix it" was
  stale). Suite there: 1,259 passed, 53 skipped, none failed. A dry `git merge-tree mac-support mac-groundwork`: one
  add/add conflict (`test_focus_view_native.py`, take `mac-support`'s), otherwise exactly `mac-support`'s tree. Both
  PR drafts rewritten (uncommitted): the groundwork body names all nine commits and six Windows behaviour changes;
  the Mac body is Mac-only. Found: the fork has `mac-groundwork` at `a7e4290` (`bc402a5` unpushed) and `mac-support`
  at `042b4eb` (54 behind), so "nothing pushed" was not quite right. Then (the owner: "I wanna push"): `bc402a5`
  pushed to the fork (fast-forward) and **Suddl3/hx-edit-unbound#62 opened** from `casuallite:mac-groundwork`, the
  draft as its body. The Mac PR's draft has a Screenshots table; the owner takes the eight shots listed in
  `build/pr-screenshots-mac/SHOT-LIST.md` (git-ignored) and drags them in on GitHub when that PR opens. Changed: the
  owner gave the Claude app Screen Recording, and Floor run s90 took seven of them (all but the send window), the
  draft's table follows them. s90 found `.pyc` written into the signed app (`codesign --verify --strict` failed):
  written by the suite's `test_the_apps_python_has_tk` (`-I` ignores `PYTHONDONTWRITEBYTECODE`), not the send window as
  first said. Fixed: that test passes `-B`, and the send window is started with `PYTHONDONTWRITEBYTECODE=1`, since a
  window started outside this shell would write there too (`MAC-PLAN.md`).
- 4-15 the chain pictures: scope and offline evidence steps 1–2 done (`MAC-PLAN.md`): pictures registered at run time
  from a folder of the copy (`XGImageDB::AddNamedImage`), no `main.imb` rebuild; the picture widget is item `+0xa8`.
  s78 (the trace-only probe) and the offline reading after it: HX Edit registers every PNG in its `Resources` at start,
  so the chain pictures only need copying into the copy, as on Windows; bypassed is block `+0x24`. 4-15a done in code
  (6e634d1): the pictures in the copy, chain_macos.js, the Unbound menu's tick. Floor run s79: every model block's
  render shown, bypassed dimmed, off restores HX Edit's own; the NAM block kept HX Edit's picture (no Index in the
  preset tree): its slot now read by peekSlot. Floor run s80: slot 3 read right; it holds a capture this PC's
  library lacks, so HX Edit's own picture stays, as on Windows. 4-15a passes. Next (asked first): 4-15b, 4-15c.
- 4-15b (large pictures, block names, glow) done in code (239ee4b): three Unbound ticks, the picture and block resized
  by XGWidget's rect calls. Floor run s81: the launch's own copy lacked the large model pictures (not in the build):
  none shown with Large on; Large off showed the small ones. Fixed (build ships them, small fallback). Floor run s82:
  large pictures, glow, names, Large off/on all pass. 4-15b passes. Open: bypassed pictures look brighter while names
  are off (cosmetic). Next (asked first): 4-15c.
- 4-15c (the selected large block's outline, the hover buttons beside the large picture) scoped (offline evidence,
  `MAC-PLAN.md` "Slice 4-15c, scope") and done in code: `drawAmpFxBlock` replaced for large blocks (no tile; a thin
  half-white outline when selected), `getIconRect` widened at `showButtonsForItem`'s two button sites, an opacity
  trace for the s82 brightness question. Mac `setHighlighted` is the hover, nothing to do. Floor run s85: no tile,
  the outline, the buttons beside the picture, pictures off all pass; the s82 brightness settled (opacity 0.66 with
  names on and off, the same look: it was HX Edit's tile, now gone). **4-15c passes.**
- 4-16 (a stored preset renamed at the next Save; left from 3-7b, Save on the Mac since 4-10) scoped and done in code
  (f5f47a5, `MAC-PLAN.md` "Slice 4-16"): `setlists_macos.js` `renamePreset` is HX Edit's own inline-box call
  (`L6HelixLibrarianWorker::renamePreset` with an `L6String`), `canRename` true once the controller is there, so the
  Workbench's pencil keeps a pending name and sends it after Save as on Windows. Floor run s86
  (01C, the owner's choice): renamed "Unbound Test" and back, HX Edit's list and the Workbench show each, no Undo step. **4-16 passes.** (The name box
  needs HX Edit in front: a background click blurs it.) Not covered: a rename with unsaved changes.
- 4-17 (the Classic DSP meter; the owner, 2026-12-12: "Add it") scoped with its first evidence (`MAC-PLAN.md`
  "Slice 4-17"): the meter on HX Edit's redo row (the editor view controller's `+0xe8` redo, `tmvw` tempo), a native
  `meter` pane in `pane_host_macos.m`, the launcher routing `dspLoad` / `dspMeterLayout` in Classic only. Evidence
  finished and code done (Session 1, `MAC-PLAN.md` "Slice 4-17, evidence and code"): the place read from memory
  (redo `+0xe8`, the tempo group as the tempo controller `+0x90`'s root; the tuner is never shown on the Mac),
  `installDspMeterPlaceMac` in `dsp_meter_macos.js`, the `meter` pane, `classic_meter_macos.py`, the layouts'
  `classic_shown`. 31 new tests; build signed. Floor run s83: on the redo row clear of every
  control, `69.1/75` as the Workbench's 92 %, compact at 1052 points, hidden at 941, hidden under the Workbench,
  hidden while unplugged and back on replug (`place` `placed`). **4-17 passes.**
- The send window to the front (asked 2026-12-12; the owner chose the Mac-only way): done in code. Windows'
  `floor_send_window.pyw` does not raise itself (Windows fronts a new program by itself; macOS leaves a background
  Python's Tk window behind HX Edit). `floor_tools_macos.keep_awake_during_sends`' wrapper now also tells the window's
  pid (`bring_window_forward_with`, set by the launcher to `MacLayouts.window_started`); HX Edit, the active app when
  Send / Apply / Check is pressed, hands it activation (`pane_host_macos.m` `hx_bring_forward`: macOS 14's
  `activateFromApplication`, retried every 0.2 s for 5 s until Tk has made the process an app: 0.45 s warm, 2.6 s cold
  measured here); HX Edit's Quit waits for that answer, at most `FORWARD_WAIT` 5.5 s after the window started. No Apple
  Events, no new permission. The shared `.pyw` is unchanged. 10 new tests (a probe checks a process that never becomes
  an app is said `missing` once). Floor check: with the next Send / Apply / Check the owner agrees to (trace
  `floorLook` `window-forward`, stage `activated`; the window in front of HX Edit before it quits). Floor run s84:
  the owner's press `activated`, and a window-order watcher saw the window in front of HX Edit before HX Edit quit.
  **Passes.** (A press from the app_* tools is `refused`: HX Edit is not the active app then.) Moved (the owner: "Yes,
  move it"): 590a16a starts the window through `floor_send_window_macos.py`, centred on HX Edit's window (its frame from
  CoreGraphics by pid; the shared `.pyw` unchanged); s87 found a refused activation never asked again, fixed 8288d14 (a
  refusal retried until the limit). Floor run s88: `activated`, the window centred over HX Edit on the DELL, the owner
  saw it. **Passes.** HX Edit's own start on the built-in display (the
  owner: fix it too): `hx_window_place_macos.py` gives HX Edit's prefs the Floor's window place as the one it opens at,
  with the Floor on USB, before each start; Floor run s89: a fresh launch and the relaunch both open on the DELL at once.
  **Passes.**
- 4-8 is not blocked (corrected 2026-12-12; the old handoff said so): the hx-unbound-floor checkout is at
  `../hx-unbound-floor`, settings `floorLiveJson` names the `.live.json` copy, and 4-8a, 4-8b1, 4-8b2 passed on the
  Floor (s61–s64).
- 4-11 done (s73). Not tried: the real-gear pictures (`real-named` / `real-plain`, the 247 MB pack): only if the
  owner asks. Art packs compares names only when the Floor's firmware says them (`firmware.names`, None on this Floor).
- 4-10's Floor checks done (s69, s70, s72). Open from s71: a preview asked during a link drop can offer to replace
  "something" in slot 128. Windows has the same gap (shared `nam_view.js`: an unread IR list reads as "in use, no
  name"; `MAC-PLAN.md`, after s71). Fixed (the owner asked): shared d85a414 (mac-groundwork bc402a5), Mac b5972e6:
  an unread IR list is said as such, no Replace offered. Replace with the preset's use of 128 `'unknown'` stays as
  it is (the owner, 2026-12-11).
- 4-8b2 Floor look's writes: code done (2ddb30e). Check the Floor again passed in s61 (`MAC-PLAN.md`; HX Edit closed by
  its own Quit item, the send window read the Floor, the app opened again). s62's sends stopped before any write
  (Pillow, Downloads, the link still held: all fixed, `MAC-PLAN.md`). Send to Floor passed in s63 (44 min), Apply now and
  the look at close in s64: 4-8b2's Floor checks are done. Open: s61's first launch showed no Workbench page
  (not seen again). Settings `floorLiveJson` names the copy in the app's data folder (`firmware/`; the Downloads
  original needs the owner's Downloads permission). All three hypotheses settled: the Tk window opens while HX Edit
  runs (s62); a send takes 44 min against Windows' 40 (s63); HX Edit's own Quit does not ask about unsaved changes, and
  loses none, the change staying in the Floor's edit buffer (s65).
- Phase 5 packaging: a fresh-clone `./setup.sh` passed (32.6 s, no caches); finding: uv left `~/.local/bin/python3.13`; fixed with `--no-bin` (the old link is the owner's to remove).

## Waiting for the owner
- **Hear done (s57 failed: the renderer was not bundled, fixed `37100df`; s58 passed)**: the TS9 original and its Pedal version played on the Mac's speakers from the owner's take.
- Phase 5 docs done (2026-12-11, the owner chose them): README's macOS start and "Not on macOS yet" column,
  FLOOR-SETUP's Mac setup and Gatekeeper / quarantine steps (`MAC-PLAN.md`). `./setup.sh` run end to end (13:11, exit 0, with the build's caches; a clean-clone run not done). Was: run `./setup.sh` end to end once
  (it rebuilds the app).
- **Floor run s48 done (2026-12-11 morning, `MAC-PLAN.md`)**: s45b-1 and s47-1 pass. Found: (1) the Workbench Levels
  view's own Close does nothing (the rail button closes it); (2) after the Workbench, Classic's ALL CAPTURES opens
  nothing: leaving the Workbench keeps its windowless session, and `toneLibraryOpen` focuses it. Both fixed and
  checked on the Floor (run s49): 8231ea1 (toneFree) and d9831a1 (presses on a pane never reach the hooks; the
  cause of (1) was `nam_view.js`'s sidebar-edge resize under the pane).
- **Floor check s46-1 done (run s50)**: AmpgSVTClassic loaded into User IR 11 (kept on the Floor, the owner agreed);
  Use of it on the NAM A2 Lite block passes (no switch, one Undo). A Pedal version on the NAM Pedal block: done in s56
  (TS9 from TONE3000, version in User IR 12, one Undo step).
- **Floor run s52 (Level, `MAC-PLAN.md`)**: s44-1, a scan of 01B (snapshots 1–4, NAM input file), Apply and Level's
  Undo pass. Still waiting: Record my guitar (finding 1, the Workbench's alone: fixed in shared `040685e`, a "Record a
  new guitar…" entry as the library pane has; checked on the Floor in s53: recorded "Strat Neck" and scanned with it; open: all four snapshots measured
  the same with it (the take's kept two seconds are soft: −40.2 LUFS, peak −29.1, about 10 dB under s52's signal; s54's harder take
  kept a single-note passage at the same level, and the snapshots again read alike; s55: a strummed take and NAM's
  file both read alike too, and the owner hears no difference between the snapshots on the pedal: the alike readings
  are right, s52's snapshot-1 difference was the Floor's state then; closed), and the first take's scan was the owner's own press: closed), the microphone prompt (the owner: macOS asked;
  closed), a scan with the owner's take (s53–s55: done). Findings 2–3: a scan leaves many HX Edit undo steps, and
  undoing them by hand after Level's own restore changed snapshot 1 (the owner reloaded 01B on the pedal).
- **Skipped Floor checks for 4-5** (need the owner: playing guitar, and macOS's microphone prompt the first time the
  measurer records): Record my guitar; a scan of one preset's snapshots (input on USB 7/8, output USB-only, nothing
  out of the amp); Apply and Undo (Apply saves other presets: only if the owner agrees). Also check the microphone
  prompt names "HX Edit Unbound" when started from the app (and the terminal when launched traced).
- Rebuilt the app (`python3 src/build-macos.py "/Applications/Line6/HX Edit.app"`): training has ended, so it is
  safe now. Done 2026-12-11 01:30: built, signature verified, Info.plist has the microphone string.
- **Skipped Floor check s44-1** (4-4; skipped because it needs HX Edit driven on screen, which needs computer-use
  permission prompts the owner cannot answer overnight): launch traced, select a block, then from Level send
  `levelState` on one preset, `levelPrepare` and `levelRestore`; check the input routing goes to USB and comes back,
  on screen and in the Edit menu; no save. Best run together with 4-5's check, since Level is what sends them.
- 4-3: Hear end to end needs a pedal capture in the library (none now), and playing audio needs the owner's OK.
- Open questions from before (the Classic meter: done in 4-17's code): HX Edit to the front on each reconnect; s37c-1's
  click at 22:03:46 and Spaces; 4-8's checkout and `.live.json`.

## Decisions made overnight
- (none yet)

## Handoff prompt for the next session (written 2026-12-12, after Floor runs s83–s89)

> Continue the HX Edit Unbound macOS port in `/Users/tish/Claude Projects/hx-edit-unbound`, branch `mac-support`
> (local only, nothing pushed; last commits: 50085aa HX Edit opens on its screen, 8288d14 / 590a16a the send window
> centred on HX Edit and in front). First read this file's "Rules kept", "Done", "Next" and "Waiting for the owner",
> and in `docs/MAC-PLAN.md` the last sections (Floor runs s83–s89 and the two window fixes). Also read the memory note
> on the upstream plan (groundwork PR first, then the Mac PR).
>
> State: every planned Floor check has passed (4-15c, 4-16, 4-17, the send window, HX Edit's opening place); README's
> "Not on macOS yet" column is empty; nothing waits for the owner at the Floor.
>
> Ask the owner which of these to do, recommending the first:
> 1. Upstream prep (no push, no PR without the owner's OK): fetch upstream `main`; rebuild local `mac-groundwork`
>    from `mac-support`'s shared (Windows-run) files where they moved since 2026-12-09; run the suite there and fix
>    upstream's address-map test (`tests/test_hxedit_addresses.py`: the moved RVAs are used from `native_win.js`);
>    rewrite `docs/PR-DRAFT-mac-support.md` for a Mac-only PR (it still describes the old single PR) and bring
>    `docs/PR-DRAFT-mac-groundwork.md` up to date. Both drafts stay uncommitted. Leave Suddl3/hx-edit-unbound#52 alone.
> 2. The Workbench's two "not on the Mac" asks (`workbench_macos.NOT_ON_MAC`): `tool` (Windows opens a Workbench tool
>    as its own window; the Mac opens it on HX Edit's screen) and `menuBar` (Windows' "Show HX Edit's menu bar"; may
>    not apply on a Mac). Scope first, from the Windows code.
> 3. Floor checks not yet covered: 4-16's rename on a preset with unsaved changes; the real-gear picture packs
>    (247 MB, only if asked); a cold-start send window.
>
> Rules in short: read the Windows code first; scope in MAC-PLAN.md before code; tests first; build
> (`python3 src/build-macos.py "/Applications/Line6/HX Edit.app"`), then
> `codesign --verify --deep --strict "src/build/HX Edit NAM.app"`; full suite in the background
> (`.venv/bin/python -m pytest -q -x --deselect tests/test_workbench_floor_send.py::SeenTests::test_a_send_says_how_long_from_what_it_writes`,
> 2135 passed last); commit after each fix and each record, messages ending "Co-Authored-By: Claude Opus 5.5
> <noreply@anthropic.com>"; nothing from `src/build/`. Mac work in Mac-only files; a shared (Windows-run) file only with
> the owner's OK, its own commit, `tests/test_windows_untouched.py --update`, and a cherry-pick onto `mac-groundwork`
> in a temporary worktree. Never read the TONE3000 key file. Every Mac offset cites its instruction; addresses by symbol.
>
> Floor runs, only when the owner says ready and agrees to each changing step: `ioreg -p IOUSB -l | grep -c HELIX` (3 =
> connected); `open -n --env HX_UNBOUND_MAC_TRACE=1 "src/build/HX Edit NAM.app" --args --lt-nam`; trace at
> `~/Library/Application Support/HX Edit Unbound/trace.log`; drive HX Edit (`com.andreidevs.hxeditnam.editor`, granted
> as "HX Edit Unbound") with the app_* tools. Background clicks never make HX Edit the active app: anything needing
> that (the send window's activation, typing in a Workbench name box) is the owner's press with HX Edit in front. A
> window-order watcher (`CGWindowListCopyWindowInfo`, a small Swift tool in the scratchpad) is the evidence for where
> windows show; the shell has no Screen Recording permission. On "(No device connected)": stop, write nothing, quit,
> ask to replug. Undo every edit (on screen and in the Edit menu); save nothing unless named; Workbench on before
> quitting; HX Edit's own Quit. Every Floor log says the Floor runs the third-party NAM Lite build from 3.80.0 (NAM A2
> Lite 32.5% + NAM Pedal 7.5%), not stock 3.80. Number runs from s90.
