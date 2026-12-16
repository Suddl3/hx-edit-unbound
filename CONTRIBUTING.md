# Contributing to HX Edit Unbound

This repository is for the desktop editor. For firmware changes, see
[HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor) or the
[gear roster](https://github.com/Suddl3/hx-unbound/blob/main/ROSTER.md). See the
[HX Unbound contribution guide](https://github.com/Suddl3/hx-unbound/blob/main/CONTRIBUTING.md)
for project-wide information.

## Set up the editor

Fork the repository and clone your fork on Windows. Follow [Get started](README.md#get-started)
for the prerequisites, including the official HX Edit 3.82, and the instructions
for `setup.ps1` and `start.ps1`. [Floor setup](docs/FLOOR-SETUP.md) covers updates
and optional services. You do not need a Helix or a TONE3000 key just to run the
automated tests.

## Run the tests

From the checkout root, use the same commands as the
[Windows test workflow](.github/workflows/tests.yml). CI uses Python 3.11 and
Node.js 22. Install the development requirements into a virtual environment:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q -rs
```

CI also checks out [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor)
and, when the real capture converter is present, runs
`python -m pytest -q -rs tests/test_floor_store_converter.py` with
`HX_UNBOUND_FLOOR` pointing to that checkout and `REQUIRE_REAL_CONVERTER=1`.
The ordinary suite covers the protocol with a stand-in. If the checkout
succeeds but the converter is missing, the current workflow warns and skips
only the real-converter step; a failed checkout or a failing real-converter
test fails CI.

Most tests run without a Helix. Tests that need a device or HX Edit’s own files
can skip; `-rs` shows why. See the [3.82 address map](docs/HXEDIT-ADDRESSES.md)
if a change touches those addresses.

## Keep tests away from personal data

[The pytest fixtures](tests/conftest.py) redirect `LOCALAPPDATA` to temporary
storage, ignore personal settings and selected firmware flags, and isolate the
converted cache and tone links. Use these fixtures instead of reading your real
library in a test.

For a manual launch, set `LOCALAPPDATA` to a disposable directory in a dedicated
PowerShell session before starting the editor. This separates its per-user
settings and library. Set `HX_EDIT_COPY_DIR` to a separate, disposable folder
if the test copy of HX Edit needs a stable path. The launcher empties that
folder; this setting does not isolate `LOCALAPPDATA`. See [the release notes](docs/CHANGES.md)
and [the launch-path test](tests/test_fixed_copy_dir.py). Do not use your
personal library or stock installation as a test directory.

## Open a pull request

Fetch the original repository and branch from its current `main` (`origin/main`
if the original is your origin; `upstream/main` if origin is your fork). Keep
the PR to one change and link the relevant issue. Include the test command and
result, plus relevant skips. For hardware tests, record the unit, firmware
version, editor commit, and what you verified. If you did not test on a unit,
say so. See [Floor workflow](docs/FLOOR-WORKFLOW.md) for device test status.

Keep stock HX Edit binaries and installers, firmware, personal captures, presets
or backups, and credentials out of commits and attachments. Check the
[ignore list](.gitignore) and staged diff before committing. When adapting
upstream work, keep attribution and link the original source. See
[Credits](README.md#credits) for project origins.
