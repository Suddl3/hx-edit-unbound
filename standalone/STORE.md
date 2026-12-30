# The Floor's capture store and tools over our link

One USB connection carries everything. HX Unbound's Floor code in `src/` runs as it is; only its way to the Floor is replaced.

## Two ways in
| In HX Edit | Here | Carries |
|---|---|---|
| `exports(name, *args)`: two Frida scripts that send through HX Edit's link | `hxhost/toollink.py` `ToolLink(transport)`, the same callable | store, settings, metronome |
| The link bridge's pipe (proxy WinUSB.dll), for the tools' own process | `hxhost/toolpipe.py` `ToolPipe(transport)`, the same pipe | looks, art, live look |

## What the code sends
| Code | Service, command | Timeouts (s) | Here |
|---|---|---|---|
| `floor_store_live.LiveStore`, `floor_capture_store.StoreClient` | 2: 0x13 {1: operation, ...}; about 55 requests a capture | answer 5; a call 8; busy tried again for 1.5; a click's session about 34 | `LiveStore(tools, job_lock=...)`, then `note({type: floorStoreLive, event: ready})` |
| `floor_settings_change.Changes` | 6: 24 read, 25 write | the same; one write, never repeated | `Changes(reading, tools, job_lock=...)`, then `note({type: floorSettingsLive, event: ready})` |
| `floor_metronome.Metronome` | 6: 24, 25 with number 238; error -3 = a preset is loading | through Changes | `Metronome(changes)`; tell it of each loaded preset |
| `floor_firmware.ask_floor`, `floor_settings.Reading` | 6: 0x4f, 85 | 1.5 / own | `read_floor(transport, reading)`: None = stock |
| `floor_presets.read_lists` | 2: 0x01 {6b} | 2 a setlist | `fresh_numbers(..., read=preset_lists(transport))` |
| `run_store_session` (queued work at start or close) | 2: 0x13 | 30 in all | not needed: work goes at once. With `transport=LiveTransport(...)` it takes our link |
| `floor_look.py` status, look, send, paint, live | 6 on port 0x03F1: 0x16, 0x17, 0x4f, 0x50, 0x52 | SYN 1.5 | `ToolPipe` |

**Who opens and closes.** The host opens the one transport and closes it. ToolLink opens nothing. A tool opens and closes its own stream
to 0x03F1 through the pipe; if it dies, ToolPipe closes the stream.

**Turns.** A service takes one request at a time, given in the order asked. A tool waits 0.5 s for its turn, then says "busy" with nothing sent.
Services do not wait for each other, so the store never holds up a knob; a settings request does, for one round trip.

**Never said to be "not sent":** a time-out (`rc -28`) or a link lost under a request (`nil` for the store, `lost` for settings).

## What the unit allows
- One stream a port. A second SYN to a port in use is ignored. So the store shares our librarian stream (0x03EF).
- 0x03F1 is there only on builds with the bridge port, for the editor service only: no store, no preset lists, no notices.

## Own processes
- `floor_look.py` (one run per job; `live` stays): needs `ToolPipe` started, `linkBridge: true` in the settings given to `floor_send` /
  `LiveLook`, and `link="pipe"`. `floor_send.fresh_numbers` first: with the pipe the tools do not read preset lists themselves.
- `run_tool`'s default is `link="usb"`: it fails while we hold the Floor. `paint_floor`, `apply_look` and `read_floor` in `floor_send.py` use it, and
  so does the send window when the pipe fails. The host must pass the pipe, or close, run and connect again.
- The send window waits for HX Edit to close and starts it again: `ArtPacks` does its work here instead.
- The converters (`floor_raw_converter`, `nam_convert`) never touch the Floor.

## The host's own part
| File | Job |
|---|---|
| `hxhost/floorjobs.py` `FloorJobs(transport)` | the one ToolLink (`tools`), the one `lock` (the `job_lock` of `LiveStore`, `Changes`; an IR job takes it by `irs()`), `users`. Made once in `main.py`; every area that works on the Floor takes this one |
| `hxhost/capturestore.py` `CaptureStore` | a new `LiveStore` for each connection, its firmware, the `library` and `store` messages |
| `hxhost/players.py` `Players` | which presets play a number: the loaded one, and all stored ones (values, snapshots, controller ranges). NAM blocks are known by their numbers: HX Edit's catalog has other models there. Read before each Remove; what cannot be read refuses it |
| `hxhost/iruse.py` `IrUse` | which stored presets use an IR slot, by its number or the IR's hash. Reads them all once a connection, a preset at a time, and slowly while the player edits; without a full reading nothing is cleared |
| `hxhost/irslots.py` `IrSlots` | which IR slots hold captures. A slot is read once; its hash is kept in `ir-slots.json` |
| `hxhost/shelf.py` `open_library` | the library, see below |
| `hxhost/area_tone.py` `ToneArea` | TONE3000: `tool`, `toolClose`, `tray`. A picked tone goes into the library, then to the store when asked; as in HX Edit Unbound on a Floor whose store takes Lites, there is no preview on a block. On one whose NAM A2 Lite blocks play IR slots it is heard first and kept when asked. The site itself is `app/lib/tone.js` |
| `hxhost/previewdesk.py` `PreviewDesk` | the one preview of both pages (a `Listener` each): play, stop; for the panel also which block plays it, move, Load on Floor. A new one ends the one that plays, a page ends only its own. It also ends when another preset or block is there, when its page or the program closes, and after a lost link or a crash at the next connection |
| `hxhost/captureput.py` `CapturePut` | the library page's part of `levels`: put a capture on the Floor, use it on the selected block, Preview (on a NAM A2 Lite block that plays IR slots) |
| `hxhost/preview.py` `Preview` | a preview on the Floor, see below |
| `hxhost/area_levels.py` `LevelsArea` | `levels`: the Level page and a capture's versions. The scan, Apply and Undo are `src/nam_level_flow.py`; `leveldesk.py` answers its requests by our session: only a scan of the preset's snapshots steps through them, Apply is one edit. Apply to several presets SAVES each and reads it back. Sound goes over USB in a process of its own |
| `hxhost/versions.py` `Versions` | versions of a capture made and heard on this PC; the training tools are downloaded only when the user says so, HX Edit Unbound's are used where they are |
| `lite_migration_ui.LiteMigration` | in `area_library.py`, one a connection: Review, then Move, STORAGE only at Move; `irslots.read_captures` gives it the slots' bytes. The slots are emptied by `clear` |
| `hxhost/artpacks.py` `ArtPacks` | `floor`: the state, use, get and stop a pack; `check`, `send` and `apply`, each on a thread of its own, one at a time |
| `hxhost/floorlooks.py` `FloorLooks` | the tools' runs for looks and the live look: one ToolPipe, one user of it at a time |
| `hxhost/looksguard.py` `LooksGuard` | no look goes to the Floor while its card has a preset look that is not known here (the tool's `scenes`, read only, once a connection). Known: the looks kept here and those last found known (`floor-looks-known.json`) |
| `hxhost/bringlooks.py` `bring_looks` | HX Edit Unbound's looks, its live look choice (`linkBridge`) and its records of what it sent, copied once, when none were made here; `bring_choices`: its pinned presets, Levels choices, layout, drawer width, scene pin and art folders, once, each only where none was chosen here |
| `hxhost/area_library.py` `LibraryArea` | the requests `library`, `clear`, `floor`, `chosen` |

- Long work is on threads of the area, never on the session's. The first reading of the slots gives way to what the user asks (`FloorJobs.asked`),
  between two slots. `Session.client` is for them; `irs_are` and `refresh` tell the pages.
- `LibraryArea.close()` waits up to 1.5 s for a job under way; areas are closed one after another. The app ends the host 2 s after closing its input: a send still going is cut off
  before its COMMIT, and is not taken up again.
- A `check`, `send` or `apply` ends the live look's tool first; the next change of a look starts it again, or the end of a `check` when a look still waits. A send stopped by the program's end goes on at the next one.
- Tests that import `src/` take the three guards from `tests/editor_doubles.py`, or they can reach the user's folder and the real link.

## A preview in IR slot 128
- `begin`: what slot 128 holds is asked about, then copied to `kept-irs` in the data folder and read back; the note `preview.json` is written
  through to the disk; only then the slot is cleared and written, and the block set to 128 in the edit buffer, without a step of undo.
- `put_back`: the block first, then the slot, then the note goes. It decides by what the Floor holds and the note, so it can be stopped anywhere
  and done again. The copy in `kept-irs` stays. Something else that came into slot 128 meanwhile is left there, and said.
- Refused where the loaded preset, or its stored copy, plays slot 128, and where a snapshot, a pedal or a switch chooses what the block plays.
- While it plays, Save, a preset's export, a backup, a restore, and the copying of a block or saving it as a favourite are refused
  (`Hooks.no_save`). The page's Save ends the preview first. A preset saved at the unit meanwhile holds slot 128: that is said, the stored
  preset is not written.
- Steps of undo made meanwhile are told anew without slot 128; where that cannot be done the history is emptied.
- What was cut off is put back at the next connection, tried ten times, 3 s apart; after that at the connection after it.
- Afterwards the edit buffer is as before, but the Floor still counts the preset as edited.

## Settings, metronome and looks in the pages
- `hxhost/floorfacts.py` `FloorFacts(transport, tools, lock)`: asks the Floor at each connection (0x4f, 85) and makes the one `Changes`. Give it
  the same `ToolLink` and lock as the store. `area_settings.py` and `area_metronome.py` stand on it. Its `firmware` goes into the view, and
  the catalog is made again when it is another one.
- Kept in our data folder: `floor-settings.json` (the player's settings, to put back after a firmware install) and the looks in
  `settings.json`. HX Edit Unbound's files are only read: its looks are brought over once, its later ones are not.
- `SettingsArea.back_up(path)` and `restore(path)` are for `chosen` with the kinds `settingsSave` and `settingsOpen`.
- The metronome's values (238) stand in the edit buffer: after a change the buffer is read again, or the next whole buffer we write would
  take the change back. Each whole buffer we write counts as a load on the Floor (`view.written`).
- `livelook.py` runs the live look for `LooksArea(choices, changed)`. It is off without `"linkBridge": true` in our `settings.json`
  (Preferences, "Send look changes at once")
  and without a record of a send in the library's folder.
- With it on, a look that waited goes too (`FloorLooks.waiting`, `LiveLook.pending`): when a Floor has come and its store, slots and pictures
  were read, and when its captures or their pictures are others (a store send, an IR slot, a picked picture). There is no clock. With it off nothing goes unasked.
- The tool tells the presets' looks on the card, not the backgrounds of the kinds of blocks. Where those can be another program's (no look
  has gone from here, or Unbound's `floor-look.json` changed) the live look waits, and `apply` and `send` go only when asked twice.

- `main.make_areas(jobs, facts, files, data, library)`: one `FloorJobs` (link and lock) and one `FloorFacts` for all areas. One area owns a
  request name; what was picked in a dialog goes by its kind (`Area.chooses`).

## The library
HX Edit Unbound keeps it in `%LOCALAPPDATA%\HX Edit NAM\NAM Library`. That folder is only read. The host works on a copy in its data folder,
`editor\HX Edit NAM\NAM Library`; `main.py` points `LOCALAPPDATA` at `editor` before any module of `src/` is loaded, so none of them
writes to Unbound's files. They do not see Unbound's settings or Art packs either. At each start captures that are new there are copied, once (`taken-over.json`); changes and removals stay on their own side.

One library for both programs needs:
- a lock between processes: `Library.lock` holds within one process only, and both rewrite the whole `catalog.json`;
- the catalog read again when its file changes: `Library` tells only of its own changes;
- one owner of the queue: Unbound sends what waits (`floorStore.queued`) at its start and close, this program never does;
- one format: an older program must keep the keys it does not know.

## What depends on HX Edit
| Today | Instead |
|---|---|
| Which IR slots hold a NAM (`floor_inventory`: HX Edit exports each slot) | read the slots (2: 0x0c, 0x0b between 0xff and 0xfe) and ask `nam_inventory.is_nam_profile`; no export |
| Slot memory between launches (`floor_memory`) | the IR list's hash says whether a slot changed; `IrSlots` fills a `FloorMemory` of our own for the looks, whose capture pictures go by IR slot on a Floor without a store |
| `namView.storeUsers`: which blocks play a number (asked before Remove) | `ToolLink(users=...)`, from the session's preset. Without it: "unknown", and Remove is refused |
| `namView.setFloorStorePause`, its busy flag | `ToolLink(pause=..., busy=...)`: busy during an IR job, which must not be mixed with store requests |
| Lite migration's slot payloads (`payload_wavs`) | the same slot reads |
| `presetRound` notes, HX Edit's undo position (metronome) | the session's loaded notice, our journal |
| Holding settings writes for 60 s after HX Edit's own backup | nothing yet; needed once 85 / 86 backup exists |

## Offline proof
`tests/test_toollink.py`, `test_toolpipe.py`: the code of `src/` and the stand-ins of `tests/`, through real frames.
60 values a second for 2.5 s, with 48 KB sends, READs and LISTs one after another and settings reads beside them all the while: every
value arrives, in order, with its notice. "Not late" there means 98 % answered within 50 ms of their time and none after 250 ms.
The fake Floor's timing is made up: how long the real one's command queue holds a value during a send is not known.

## Live, reads only
`live/read_store.py [--tools <hx-unbound-floor>]`, HX Edit closed. A guard on our own requests lets out only 0x4f, 85, 24, 0x17, preset names and the store's INFO,
LIST, READ and SUMMARY. It checks, in this order: identity, settings, one setting, 238, preset lists, INFO, LIST, one READ with its CRC; then the delay
of 60 reads a second alone, beside the store and beside settings; then `hx_ctl.py` through a pipe
of a private name, which has no guard but asks only for the current preset.
After that, with writes: one setting there and back, the metronome, one capture into a free number and off again during a drag.

`live/library.py --nam FILE --wav FILE`, HX Edit closed: writes to free numbers and free IR slots and takes all of it off again.

`live/looks1.py [--write]`, HX Edit closed: reads the looks on the card and says whether all are known here; with --write a look that is
not saved goes to the screen by the live look and is taken back.

## TONE3000, levels, versions, moving Lites: what is open
- Proven on FakeFloor and stand-ins only: `live/levels1.py` (`--slots` reads only, `--scan` needs sound, `--save SETLIST PRESET` writes one preset
  twice) has not run on a Floor. The move of Lites has no live script for its writes.
- Not known: whether the Floor takes the controllers off an output whose target changes, as HX Edit's own change does. `levels1.py` says how
  many lost one; `levelTie` and `levelPut` put them back.
- A scan needs a Python with numpy, sounddevice and soundfile (`nam_level.measuring_python`): `HX_EDIT_NAM_TRAIN_PYTHON`, set to HX Edit
  Unbound's training Python where there is one, or the host's own.
- For ears: a scan with a guitar, Listen beside the original, a tone picked on the site and then played from the store.
- TONE3000 has not been signed in to from the view. It has no pop-out window. There is no preview on a block where the Floor's store holds the Lites.
- `levels` answers "Not here" to `floorPut` and `floorRemove`: they are for IR slots. `replace` takes slot 128 only.
- Not in the pages, so not here: the padlock on a NAM block, the IR list's filter of filled and used slots.
- Not checked: dragging a capture or an IR slot onto the chain, from the page to the Floor.
