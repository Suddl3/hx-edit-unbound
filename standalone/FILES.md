# HX Edit's files

- `hxhost/tone.py`: a preset's bytes <-> HX Edit's JSON "tone". `hxfiles.py`: .hlx, .hls, .hlb. `hxbackup.py`: .hxb, and GLOB's names <-> setting numbers.
- `hxhost/otherdevices.py`: a preset of an HX Stomp, HX Stomp XL or HX Effects as a Floor's tone, and the sentence that tells of it. What is
  not known of their numbers is left out. `live/blocks1.py`: the blocks no preset at hand holds and a made-up HX Stomp preset, on a real Floor.
- `placeword.py`: a preset's place in words, 001 or 01B as chosen in the Preferences: every text of the host uses it.
- `presetstore.py`: one stored place: read, compare, write (0x08) with read-back. `floorbackup.py`: the whole Floor into a Backup.
- `area_files.py`: the menu's jobs and their questions (CONTRACT.md 1). `live/files1.py`: exports and backup; `--import` writes 7_124.
- Real data for the tests: HXU_TEST_PRESETS, HX_EDIT_DIR, HXU_TEST_INSTALLER (HX Edit's installer), HXU_TEST_BUNDLE (.hlb), HXU_TEST_BACKUP (.hxb of the same day),
  HXU_TEST_BACKUPS (folder of .hxb), HXU_TEST_HLX (folder of .hlx),
  HXU_TEST_TOOLS (folder with checkouts of helix-lt-nam and hx-unbound-floor that have the commits `hxhost/toolfetch.py` names).

## Linux and Mac
`hxhost/platforms.py` (folders, a venv's Python, opening a file), `knowninstaller.py`, `toolpipe.py` (`_Socket`), `app/lib/system.js`, `usbaccess.js`, `pack/unix.py`, `pack/linux/`. Tests with a made-up
system: `tests/test_platforms.py`, `tests/test_pack.py`, `app/tests/systems.test.js`, `mac_keys.test.js` (`HXU_SYSTEM`).

## After a run on a real Floor
`live/compare_floor.py save FILE` before it, `compare FILE` after it (FILE may be a backup too): reads only. One line for each difference,
the last line "all as before" (exit code 0), "N differences" or "NOTHING CAN BE SAID: why" (both 1).

## Damaged presets
A stored place whose bytes are no whole preset (`presetstore.damaged`). `iruse.py` finds them (read twice alike) and `area_library.py`
names them once; what a Floor does when one is loaded is not known, so loading one asks first.
- Exports leave them out and say so. A backup keeps name and bytes as hex in its setlist's `meta` under `hxu_damaged`; the place itself
  is empty there, as HX Edit writes an empty one. That HX Edit passes over the extra key is not tried.
- A restore replaces a damaged place, and leaves alone what is damaged in the backup.
- Their bytes are never written: not pasted, moved or renamed. Paste Before and After use such a place up as they do an empty one.
- A scan of Levels leaves them out. For Remove from Floor they count as playing nothing; for the clearing of an IR slot as using any.

## Restore (`restore.py`, and `_restore`, `_continue`, `_run` in `area_files.py`)

Order: parts chosen, own backup made and read back from the disk, plan of what differs, question naming the places, note
(`restore.json`), then IRs, presets, settings, setlist names, favourites, each read back. A place is written only while it holds what the own backup says.
Continuing compares with the Floor again, against the first own backup; a backup that was moved meanwhile is known by its SHA-256 when it is picked again. Tested on a FakeFloor only.

Not proven on a Floor: 0x08 with a preset made from a file, what the Floor changes in it when storing (`DERIVED` in `presetstore.py`
is left out of the comparison: labels, lamp colours, the selected block), clearing and rewriting an IR slot in one restore, the time it takes.

Favourites (`favfile.py`): in a .fav and in a backup each has HX Edit's form, `slot0`: a block as in a preset's file, without its place;
`slot1`: its cab, known by its name only; `bypass`: its footswitch, left out here, because what the Floor holds of one was never seen.
In `meta`, under `hxu_floor`, ours has all of it as the Floor gave it, and that is taken where it is there. HX Edit writes a NAM block under
another model's name without its values: such an entry is left out, and named. The Favourites tab adds those of .fav files, of a backup or
of its own export file (.json) at the end; the Floor holds 128. A restore makes the Floor's list the backup's: what is replaced and what
goes is named first, an entry that cannot be made leaves the Floor's of the same name, and a backup without any changes nothing.
Setlist names go with the setlists that are restored. Extracting a backup writes each favourite as a .fav.
Real .fav files for the tests: HXU_TEST_FAVS (a folder).

User defaults of models (`userdefaults.py`): this editor's own are on this PC. A backup holds them in the `meta` of the first
setlist's part under `hxu_defaults`; a restore puts them into this PC's settings, and those the backup does not have stay. That HX
Edit passes over the extra key is not tried. The Floor's own are in HX Edit's part `UMDS`, one entry for each model and form
(`primaryModel`, `composite`, `fxType`; that `composite` means with a cab, and `fxType` 33 an amp with its newer one, is inferred). No backup at hand has one with
values, so that part is never written, and of one with values (`slot0`) a restore only says how many there are.

Not restored: empty places (no command empties one), the Floor's own user defaults (`UMDS`: no command for them is known), IR slot 128, settings the settings page may not
change, settings of `NOT_SURE` and `UNBOUND`, presets whose NAM blocks HX Edit wrote without their values.
An IR that does not go in gives the old one back. Not covered by a test: the link lost during a restore.
