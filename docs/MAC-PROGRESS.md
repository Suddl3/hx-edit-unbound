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

## Next
- 4-8 Floor look / Art packs / Send to Floor: needs an hx-unbound-floor checkout and the firmware's `.live.json`
  (neither on this Mac).
- Phase 5 packaging.

## Waiting for the owner
- Phase 5 docs: the setup doc's Gatekeeper / quarantine steps and README's macOS column touch upstream documents
  (`README.md`, `docs/FLOOR-SETUP.md`): ask the owner before editing them. Also: run `./setup.sh` end to end once
  (it rebuilds the app).
- **Skipped Floor check s47-1** (needs HX Edit driven on screen): open the Workbench's library view, change a
  capture's instrument and put it back, pin and unpin a preset, reopen the Workbench (the pin is kept).
- **Skipped Floor check s46-1** (needs HX Edit driven on screen, and writes to the Floor's storage): from the library
  pane, Use of an original already on the Floor on a NAM A2 Lite block (no switch; checks the 4-1 regression is
  fixed); then, with the owner's agreement, a Pedal version Put on block of the NAM Pedal block (model switch, knobs
  kept, one Undo puts it back). The library has no versions yet.
- **Skipped Floor check s45b-1** (needs HX Edit driven on screen): Unbound > Level presets… opens the pane on the Level
  page; the Workbench's Levels view opens its page; close each. Nothing measured or saved.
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
- Open questions from before: Classic DSP meter beside TONE3000; HX Edit to the front on each reconnect; s37c-1's
  click at 22:03:46 and Spaces; 4-8's checkout and `.live.json`.

## Decisions made overnight
- (none yet)

## Handoff prompt for the next session (written 2026-12-11 00:07, context about 70% full)

> Continue the HX Edit Unbound macOS port in `/Users/tish/Claude Projects/hx-edit-unbound`, branch `mac-support`
> (unpushed). First read `docs/MAC-PROGRESS.md` (this file: rules, what's done, what waits for the owner) and the
> phase 4 / phase 5 parts of `docs/MAC-PLAN.md` (search "Slice 4-4", "Slice 4-5", "Slice 4-6", "Slice 4-7",
> "### 5. Packaging"). Keep every rule in "Rules kept" above. Shared (Windows-run) files need the owner asked first.
> Run the full suite in the background with the command in "Rules kept"; commit after each slice with the
> Co-Authored-By line. Phase 4 is code-complete except 4-8 (blocked: an hx-unbound-floor checkout and the firmware's
> `.live.json`). Every phase 4 slice since 4-3 still needs its Floor check, listed under "Waiting for the owner".
> Run them with the owner (they need HX Edit driven on screen, and some need the owner at the pedal). Then rebuild the
> app (`python3 src/build-macos.py "/Applications/Line6/HX Edit.app"`; not while a training run uses the built
> bundle's runtime). Next after that: phase 5 packaging (setup.sh / start.sh like setup.ps1, the setup doc's
> Gatekeeper steps, README's macOS column; README and FLOOR-SETUP.md are upstream docs, so ask the owner first).
