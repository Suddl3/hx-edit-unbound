<!-- PR body for casuallite:mac-phase0 (at 66ef2d3) -> Suddl3:main, opened as #52. -->

The Mac build on `main` no longer starts, and the Mac scripts locate HX Edit's code by fixed offsets. This brings it
back to working on HX Edit 3.82 for Mac (Apple Silicon), checked on a Helix Floor. **No Windows code changes**: the
only shared files touched are the CI workflow and one test.

## What's in it

- **The build starts again.** `build-macos.py` bundled a fixed list of modules that had fallen 14 behind what the shared
  code imports; the app stopped at `No module named 'nam_light'`. It now bundles every local module the Mac launcher
  imports, found from the imports themselves.
- **Hooks by name, not offset.** HX Edit for Mac keeps its C++ symbol table (about 43,000 named functions), so
  `native_mac.js` resolves what the Mac scripts use by name (`__ZNK8XGWidget9FindChildEjb`, `__ZTV8L6String+0x10`, …).
  All 63 references in `nam_macos.js` and `tone_macos.js` were checked against the offsets they replace.
  `tests/test_native_mac.py` checks every name against a symbol list of HX Edit 3.82 arm64 in `tests/fixtures/`
  (names and offsets only, no binary bytes).
- **Library tabs switch again** (Floor test A). The gadget had no `on_load`, so HX Edit wasn't held while the hooks
  loaded; it could build its library first, and then no tab swapped its panel. A race, which made it look tied to when
  the Floor connected. Now `'on_load': 'wait'`.
- **Floor connected after launch** (Floor test B). Started without a device, HX Edit can build the library without
  the constructor the script hooks; a tab switch on a panel holding the NAM view now adopts it.
- **TONE3000 audition** (Floor test C2). After Select Tone inserted the NAM block, HX Edit's new parameter panel (a layer
  added straight to its content view's layer) covered the pane, so the session ran on unseen and User IR 128 stayed
  in use. The pane's layer now sits above HX Edit's, a click while a pane is open brings it forward (as on Windows),
  and `toneAbandon` releases a session the launcher has given up on.
- `HX_UNBOUND_MAC_TRACE=1` logs library builds and tab switches to stderr, for Floor tests.
- **CI also runs on `macos-latest`** (Windows-only tests skip themselves there), and `test_nam_modes.py` loads
  `start-hx-edit-nam.pyw` on any OS.
- `docs/MAC-PLAN.md`: the plan for further Mac work and the Floor test logs.

## Checked

- On a Helix Floor (a third-party NAM Lite build from 3.80.0, not stock 3.80), macOS 27.0.1, HX Edit 3.82 arm64:
  tabs with the Floor on before launch and connected after launch; a TONE3000 audition, Close, User IR 128 empty again.
- Merged with current `main` (`07bbe08`): no conflicts; the suite passes on macOS (1,194 passed, 53 skipped). One
  failure here, `test_workbench_floor_send`, also fails on `main` alone on this Mac (its Python has no `_tkinter`).
  The merged Mac build starts on the Floor and lists the presets. On one of two launches HX Edit showed "Connection
  Interrupted" after loading the first preset; its own Reconnect brought it back, and the second launch was clean.
- Not run on Windows (no Windows PC here); no Windows file changes beyond the test above.

## What comes next (not in this PR)

`docs/MAC-PLAN.md` describes a larger step: running the shared library view (`nam_view.js`) on the Mac through a
Windows adapter and a Mac adapter, which touches Windows code. That work exists on `casuallite:mac-support` and
works on the Floor; I'd like your view on that approach before proposing it.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
