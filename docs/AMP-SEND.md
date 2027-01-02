# One amp, one number: how HX Edit Unbound sends an amp (design)

Status: design 2026-12-16; the HX Edit side is built against a simulated store on branch `feat/amp-send` (see
[What was built](#what-was-built-2026-12-16) and [What to try on a Floor](#what-to-try-on-a-floor)). The Floor side is
on hx-unbound-floor main since 2026-12-20 (db94457, pull request 89), and the wire here was matched to it on
2026-12-20 ([The wire as the Floor builds it](#the-wire-as-the-floor-builds-it-2026-12-20)); no Floor has run this
editor's amp send yet. It follows the agreed plan in
[hx-unbound-floor#76](https://github.com/Suddl3/hx-unbound-floor/issues/76) part 3: option B, one slot per version
(k = 1..5) in a separate region with its own descriptor, file n kept for v0.10.0 captures, an amp id in every version
file, and the Floor refuses a version of another amp at that number.

The goal: number 5 is the amp. Every version of it is on the Floor under number 5, and each NAM block plays the
version it needs. The player picks an amp and a number, never a version or a slot.

Pictures 1 to 6 (the real Workbench with made-up amps) are kept outside the repository, with this design.

## What was built (2026-12-16)

Offline, against the simulated store; no Floor, no HX Edit run. Pictures of the real page (made-up amps) are in
`research/amp-send-built/` outside the repository.

- **The wire** (`floor_store_contract.py`, its last section; nothing else names a new key or code; proposed on
  2026-12-16, matched to the Floor's on 2026-12-20, see below): 0x4f `store.versions = 1`; BEGIN key 15 = amp id (a version goes to slot k = `VERSION_PLACES`: A2 Lite 1,
  Lite 16 2, Lite 14 3, Pedal 4, Full 5); LIST key 16 `places = 1` (with key 11 `idx`: one number) lists file n
  (place 0) and the slots with reply keys 42 place and 43 amp; SUMMARY op 0x0A answers per used number key 38 mask
  (bit 0 file n, bit k slot k), 41 bad and 43 amp; DELETE with key 17 place clears one slot; INFO keys 39/40 the region's
  mount and free count; refusal -69 "another amp is at this number"; amp id = the first non-zero 32-bit word of the
  library row's identity, in header bytes 0x1C..0x1F. Region 0x3C8100..0x3F0200: 641 files of 0x100 sectors, file 0
  the region's descriptor, 640 usable slots (savedadodo, #76 part 3).
- **Simulated store** (`tests/test_floor_capture_store.py` FakeFloor `versions=True`): slots, the amp id rule at BEGIN,
  SUMMARY, LIST by number, the region's mount (mounted, blank, not ours), LIST's start clamp, and every old fault, as
  the Floor's command module does them (2026-12-20). Without `versions` it is the v0.10.0 store (ignores the new keys,
  SUMMARY refused).
- **Engine** (`floor_amps.py`, StoreClient's `summary / list_number / upload_version / delete_version`): one
  `floorAmp` record per library row (number, versions, what is still to do); `floorStore` / `floorLite` keep
  describing file n, so an older editor reads the catalog as before. Steps: clear (a replace takes the other amp and a
  foreign file n off first), off, one send per version. Keep what arrived; send again sends what is missing. A v0.10.0
  copy at file n gives its amp that number (migration) and is not sent again. **The Full goes to file n at the amp's
  number, not to place 5** (2026-12-30, `_send_full`): the Floor plays a Full from file n only. An own v0.10.0 copy of
  another version at file n goes to its place first, then the Full takes the file; a Full at another file n comes off
  there first (the Floor holds a Full once; the presets on it are asked, `AmpSender._full_stays`; Change number leaves it there); a Full an earlier
  editor put in place 5 shows as To send and comes off after the new one is in. Two amps at one number and unknown
  captures are shown, never overwritten without the replace.
- **Live** (`floor_store_live.AmpSender`): one session per step, each with today's one-upload watchdog (34 s), under
  the click's locks, so no watchdog grows. What did not arrive says why; nothing is left queued to go by itself. Take
  off and Change number are refused, naming the presets, while a known preset plays the number (as Remove from Floor).
  `LiveTransport` refuses SUMMARY and the new keys on any Floor without `versions`.
- **Launcher**: `amps` in the library message, the migration and the amp messages (`workbench.checked_amp`) only when
  `floor_firmware.version_store(FLOOR_SEEN)`.
- **Workbench** (`amp_send.js`, one-line hooks in `workbench.html`): the List layout as the amps by number (picture 2),
  the send dialog with the replace warning and the presets that play the number (3), progress and stopped partway (4),
  the side's On the Floor box in Pictures, the block's Amp on this block panel and the picker's amps (5, 6), the
  missing version on the chain tile. Number picker: keyboard (arrows, Home/End, digits, Enter, Escape), listbox roles.
  1366x768 fits; at 1366 at 125% the versions become squares with a key.
- **Developer only** (`dev_sim_store.py`, never in a package): `HX_UNBOUND_DEV_SIM_STORE` and the copy's
  `src/DEV-SIM-STORE.txt` both set to `simulated store, not a Floor` put the simulated store behind the real engine
  and give the launch a version Floor (`HX_UNBOUND_DEV_SIM_TESTS` = the repo's tests folder when it is not beside src).

Differences from the pictures: the library keeps its "Floor slots" tab name (not "Floor numbers"). Playing it in
another block type is the block's Version row ([Switching a block's version](#switching-a-blocks-version-asked-for-by-the-owner-2026-12-16-built-2026-12-16-on-branch-featversion-switch)).

### After the review (2026-12-16, `tests/test_amp_review.py`)

- A replace or a move that stops after it began may have taken some versions off already: the dialog says so and offers
  to send again. It says "Nothing on the Floor changed" only when no clear or off was started.
- A Send to a number other than the amp's own is a move: the presets on its old number are asked first, as for Take
  off and Change number.
- Without HX Edit's link the amp actions follow today's Remove from Floor (`floor_store_live.click`): when a LiveStore
  is there (its script not installed) the presets are asked first all the same and a refusal queues nothing; with no
  LiveStore at all nothing can be asked and the action is queued for the close (`floor_store_live.amp_queued`).
- Any clear or off that does not go (any status) stops the click, is said ("Nothing was sent: ...", "Not taken off
  number n: ..."), and the amp's record is put back as before the click (a move keeps its old number and versions);
  a send never runs while its off is still to do.
- A move is refused when a version on the Floor was not made on this PC (sent from another PC), naming it. Whatever comes
  off the old number goes to the new one as this PC has it now: also an older copy at file n of a version made again
  since, and a Full to send again or damaged (`copies_at`).
- A replaced v0.10.0 owner (file n) forgets its number; another or unknown capture at file n needs replace.
- reconcile: a record whose number holds nothing of it takes the number SUMMARY shows it at.
- A version made again after it was sent is "To send (made again)" and replaces its own slot. One whose older copy is at
  file n goes to its place, and the older copy comes off once it is stored; while that copy is still there (it plays
  before the place) the version stays to send.
- At a number that is not the amp's own, a block plays what that number holds (`amps.held`; before the Floor's summary is
  read, the library row's `floorModels`): its Full there shows as on the Floor, its other versions as missing ("No A2 Lite
  at this number").
- Numbers in SUMMARY count as taken wherever a number is chosen or shown free: the queued send of the library and
  TONE3000 (`amps_fresh_number`; SUMMARY not readable: the send waits), the TONE3000 card's next free, the Lite
  migration's plan (a number holding an amp is blocked), the Floor slots tab (listed as "Amp versions", counted in
  used / free). The amps view's next free skips the migration's numbers. Without the region: unchanged.
- The send dialog waits for the launcher's answer (`ampDone`: ok, words, queued) and says Done only when every version
  asked for arrived; a click that sent nothing says so (picture 9). A retry replaces again while the number still
  holds another amp (picture 10). Who plays a number is asked each time the dialog opens or the number changes. The
  picker's chips count the amp tiles.

## What to try on a Floor

Only with firmware that has the version region (its 0x4f says `versions: 1`), after a full backup, with LIST read
before and after (`firmware-tests`). Two or three steps a part:

1. Start with the Floor on today's firmware: the library and the block panel must look exactly as v0.10.0.
2. New firmware: the List shows the amps; a v0.10.0 capture shows at its number as On the Floor, nothing is sent.
3. Send one amp without a number (A2 Lite only) to the next free number; a NAM A2 Lite block on that number plays it.
4. Send its Full and Lite 16 to the same number; check SUMMARY's mask (bit 0 for the Full, never bit 5) and each block
   type: the NAM A2 Full block on that number must sound.
   (Done on a Floor on 2026-12-30: A2 Lite and Full at one number, switched both ways in the Version row, both heard.)
5. Pull the cable during a Lite 14 send: the dialog says stopped, the versions that arrived still play, nothing
   half-written shows in LIST; send again finishes it.
6. Replace: send another amp to that number with a preset using it opened in HX Edit; the dialog names it.
7. Take off and Change number with and without a preset playing the number.
8. The block's Version row: the list at the end of [Switching a block's version](#what-survives-a-switch-from-the-code-and-tests-2026-12-16).

## What exists and is reused

| Piece | Where | Reused for |
|---|---|---|
| The library: one row per `.nam`, versions kept beside it as `<id>.light16.nam`, `<id>.light14.nam`, `<id>.pedal.wav` | `nam_library.py` (`VERSIONS`, `version_path`, `add_version`) | the amp and its versions |
| Making versions | `nam_modes.py`, `nam_light.py` (Lite 16 / 14 training), `nam_optimize.py` (Pedal fit), `floor_raw_converter.py` (Full) | "Make" buttons |
| The store client: BEGIN / PUT / COMMIT, REPLACE, DELETE, LIST paging, the write gate, one retry, time caps | `floor_capture_store.py` (`StoreClient`) | every send and delete, unchanged in shape |
| The wire table | `floor_store_contract.py` | the new keys go here and only here |
| Sending through HX Edit's own link | `floor_store_live.py` / `.js` | sends while HX Edit is open |
| Per-version records on the PC | `floorStore` (Full) and `floorLite` (each Lite variant) in the catalog | become one amp record (below) |
| The next free number, keeping numbers the Lite migration needs | `fresh_number`, `_migration_numbers` | the number offered for a new amp |
| Version badges and their order (A2, L16, L14, Pedal, Full; solid on the Floor, outlined on this PC) | `engine_badge.js` | every amp row, tile and panel |
| Which block plays which version | `floor_firmware.block_plays` (for the pages `plays_table`), from `BLOCK_VARIANTS` in `floor_store_contract.py` | the block panel, the snapshots, Put on block, who plays a number |
| A simulated Floor store with faults to inject (dropped replies, locked gate, unmounted store) | `tests/test_floor_capture_store.py` (`FakeFloor`) | the first thing to extend |
| Library page, Floor slots tab, block picker, "Capture on this block" panel | `workbench.html` | pictures 1 to 6 change these, nothing new in the frame |

## What an amp is

**An amp is one library row**: the `.nam` the player added, plus the versions HX Edit made from it. It is not a
TONE3000 tone: a tone holds several models (other settings, other gain), and putting those under one number would mix
different sounds. It is not files the player groups by hand (maybe later, not first).

HX Edit knows which file is which version because it made it: the catalog records each version under its key. It never
guesses from a file name.

**The amp id** is the first 4 bytes of the row's identity (the SHA-256 of the original `.nam`), so the same amp has
the same id on every PC. It only has to tell amps apart at one number.

| Version | Made from one `.nam` on this PC | Time | Plays in |
|---|---|---|---|
| A2 Lite | yes, converted as it is | instant | NAM A2 Lite |
| Full | only from an A2 file with the 8-channel Full in it (a TONE3000 A2 file); `fullCapable` says so | seconds | NAM A2 Full |
| Lite 16 | yes, trained against the capture's own bigger model; needs torch and neural-amp-modeler | about 2 to 6 minutes | NAM Lite 16 |
| Lite 14 | the same | about 5 minutes | NAM Lite 14 |
| Pedal | pedals only (overdrive, fuzz); refused for amps and cabs | about 25 seconds | NAM Pedal |

So an amp has at most four versions, and a pedal two or three. Times are from `nam_modes.py`.

## Sending

- **Send.** Pick the amp, then the number: its own number if it has one, else the next free number (lowest first,
  skipping numbers the Lite migration still needs). The dialog lists the versions that go, each ticked, with what is
  at that number now and one button (picture 3). Versions not made yet show a **Make** button; nothing is trained
  without being asked. Order: A2 Lite first (every build plays it), then Lite 16, Lite 14, Pedal, the Full last.
- **Each version is its own file and its own commit.** HX Edit sends BEGIN with the number and the amp id, the PUTs,
  COMMIT, then reads the list back, as `StoreClient.upload` does today. One version fails, the others stay.
- **The same amp, a version made again**: COMMIT with REPLACE on that version's slot. Presets keep the number.
- **Another amp at that number**: the dialog says which amp it replaces and which known presets play that number
  (picture 3). **Replace and send** takes every version of the old amp off that number first (and file n if it
  holds the old one), then sends. The old amp stays in the library.
- **Take off the Floor** removes every version of this amp at its number. Refused, naming the presets, while a known
  preset plays it, as Remove from Floor is today.

### When a send stops partway

The cable is pulled, the Floor is switched off, or a version is refused:

- What arrived stays and plays (picture 4). A version sent without its COMMIT is never written: the Floor aborts it
  and locks its write gate again by itself.
- The catalog keeps each version's state (`on-floor`, `to-send`, `failed`). The library shows "Did not arrive" on that
  version, and the block panel says that version is not on the Floor (picture 6; what the block then plays is open).
- **Resume** = read the list, send only what is not there. The dialog's **Send what is missing**, the row's **Send
  Lite 14**, or the queue at the next close or start, as today.
- A replace that stopped while taking the old amp off is finished first, before anything new is sent to that number.
  The list shows what is left, so nothing has to be remembered beyond the catalog record.

### v0.10.0 captures already at a number

- They stay in file n and keep playing. Nothing is moved by itself.
- HX Edit finds their amp by the store id it sent them with (`floorStore` / `floorLite` cid). The library shows them as
  that amp's version, "sent before versions" (picture 2).
- Sending the amp's other versions to that number puts them in their own slots; file n stays. A version of the same
  kind as file n is not sent again unless it was made again since. The amp's Full needs file n itself: the old
  copy is then sent to its own place first, and comes off file n for the Full.
- What a block plays depends on the Floor's firmware (`floor_firmware.block_plays`):
  - **Its own type only**, where the 0x4f answer's settings table has "Version Knob / Types" (vid 0xF2;
    `FloorFirmware.own_types`). On a number without its type the block is silent: the panel, the tile and the snapshots say
    which version is missing, Put on block changes the block to the version's own, and a block does not count as playing
    a version that is not its own when something comes off the Floor. One exception: with several Lite types on one path
    the Floor holds one version a number there, so a block may be given a lighter one than its own, and then counts.
    HX Edit's record of the presets opened before does not hold their paths: there several Lite types anywhere in the
    preset count as on one path. The standalone editor reads the presets and goes by the path. The panel, the tile and
    the snapshots do not look at the path: they say that the block's own version is missing.
  - **Also the lighter Lite versions** (`BLOCK_VARIANTS`) is what the editor goes by on every other Floor: an A2 Lite block
    a Lite 16 or Lite 14, a Lite 16 block a Lite 14. A build without the version knob does not have the setting, so it
    counts here whatever its blocks do.
- A block plays its own version's place, and from file n any version it plays. On a Floor where a Lite block plays the
  lighter versions too, before a Full takes file n from an older Lite 16 or Lite 14, the presets
  with such a block on that number are asked (`floor_amps.full_silences`, `AmpSender._full_stays`): while one plays it, or
  they cannot be read, the Full is not sent, the page names the preset, and a move that would bring the Full does not start.
  Not asked: a block whose own version is in its place already, and an older A2 Lite or Pedal, which only the block of
  that version plays and plays from its place too.
- A capture HX Edit cannot match (sent from another PC, or deleted here) shows as "not in your library". Adding
  versions there means replacing it.

## Room and time

| Per amp | Bytes |
|---|---|
| A2 Lite, Lite 16, Lite 14, Pedal file | 8,320 each (8,192 data + 128 header) |
| Full file | 48,556 (48,428 + 128) |
| An amp with Full + A2 Lite + Lite 16 + Lite 14 | 73,516 |
| A pedal with A2 Lite + Pedal | 16,640 |

Each version has its own slot of 0x100 sectors (two safety copies of 65,524 bytes), so room per amp is not a limit.
The version region is 0x3C8100 to 0x3F0200: 641 files of 0x100 sectors, file 0 its descriptor (first, as in the
present store), 640 usable slots. A full read of it is 164,096 sectors.

**Send time: not known.** No send has been timed in the docs or logs. The code's budgets are 6 s for one Full upload on
the direct link (`UPLOAD_WORST`, about 51 PUTs of 960 bytes) and 8 s through HX Edit (`LIVE_UPLOAD`); a Lite file is 9
PUTs. A whole amp is 4 uploads, so **one click's live budget (`LIVE_WATCHDOG`, made for one upload) must become one
session per version or a longer cap**. Measure on the simulated store first, then on a Floor.

## Older firmware

The Floor's 0x4f store table says whether it has the version region. HX Edit goes by that, as it does now.

- **No store**: IR slots, as today. No amp pages.
- **A v0.10.0 store (no version region)**: today's pages and today's "Put on Floor" with a version chooser, one
  version per number. One line on the library page: "This Floor firmware keeps one version per number. Update it to put
  every version of an amp under one number."
- **Going back to v0.10.0 firmware** after sending amps: it sees only file n. Amps sent with versions do not play there;
  v0.10.0 captures still play. Nothing is lost; the versions wait for the newer firmware.

## The wire as the Floor builds it (2026-12-20)

Read from hx-unbound-floor db94457 (`helix-floor/floor/m4/nam_store_cmd.s`, `nam_store_emmc.s`, `nam_store.py`); the
row-by-row comparison is kept outside the repository (`firmware-tests/editor-store-match-20261220/MATCH.md`). Every key,
op, code, place and size proposed below is what the Floor built. What it does differently from the proposal, and what
the editor now does about it:

- **-69 at BEGIN only.** BEGIN with an amp id scans the number's five slots; a slot of another amp counts only when its
  header is readable and whole (state ok or needs-resend). COMMIT does not look again. The place itself: empty, or
  anything with REPLACE; without it a needs-fix slot is -62 and anything else -67. A version BEGIN with the region not
  mounted starts its session; its COMMIT answers -60.
- **INFO 39 has three values**: 0 neither (not ours, or a card error), 1 mounted, 2 blank (the first armed version
  operation formats it; 40 then says 640). The editor refuses a version send only on 0.
- **LIST and SUMMARY never answer -60 for the region**: they list what is mounted. So the editor asks INFO before it
  takes a SUMMARY with no version, or a number's LIST with no version, as empty (status not-mounted otherwise).
- **A slot listed without its header** is a damaged one or one that is not ours (state 1 or 2): {idx, place, state}
  only. SUMMARY puts both in `bad`. DELETE without a store id clears a damaged slot only; a not-ours slot cannot be
  deleted at all (-3), only written over by a version sent to its place with REPLACE. The editor reads both, and says so
  instead of sending a DELETE the Floor refuses.
- **File n in LIST places 1** has key 42 = 0 and no key 43. SUMMARY always sends 38, 41 and 43 (amp 0: none).
- **LIST clamps its start to 128**, the expanded list included, so a listing of every number cannot page past position
  144. The editor lists one number at a time (at most six entries); its paging now stops at a page with nothing new and
  says how many of the Floor's total are missing (`StoreClient._paged`, `list_region`).
- **A Full in place 5 is stored and listed but not played**: the Floor's AFB reads file n only. So the editor sends the
  Full to file n at the amp's number. A Full there and the versions in their places play side by side: the Lite feed
  takes a Full at file n as nothing for it. Editors up to v0.12.0-test.5 sent it to place 5, where it was silent.
- **The Floor's Full-only builds say `versions: 1` too** (without the kinds marker). The editor uses the region only
  beside the kinds marker, as before.

## Asked of the Floor side (command 0x13, LIST, 0x4f)

Proposals and questions for savedadodo, as written down in #76 before either side built on them (kept as the record;
what was built is in [The wire as the Floor builds it](#the-wire-as-the-floor-builds-it-2026-12-20)).

**Answered (savedadodo, #76 part 3, 2026-12-16; nothing built on the Floor yet).** They agree with the keys: op 0x0A,
BEGIN/LIST/DELETE keys 15/16/17 and reply keys 36 to 40 clash with nothing the store uses now (corrected below).

**Second answer (savedadodo, #76, 2026-12-16).**
- Reply keys: 41 `bad` is free; 36 and 37 are INFO's on Lite builds (capacities, the Lite feed's words), so place and
  amp moved to **42 / 43**. mask 38, vmounted 39, vfree 40 stay; -69 is free (their store uses -60 to -68).
- **Request-key limit**: today's parser reads keys 0 to 15 and ignores 16 and up (`PR_KEYS` = 16). `places` (16) and
  DELETE's `place` (17) would be dropped and a DELETE with a place would delete file n. The Floor side will raise the
  limit and only then report `versions: 1`. Until then the editor sends none of keys 15, 16, 17: StoreClient (debug
  included) and LiveTransport refuse them unless 0x4f says versions 1 (`tests/test_amp_request_keys.py`). Key 15 is
  also the pool mask in the unrelated debug op 0x4C.
- **First full read**: all 164,096 sectors of 0x3C8100..0x3F0200 read as zeros on one Floor (an older build without
  the capture store), read-only. A heavily used Floor is still to be read.
- **A block whose version is missing**: not settled. On Lite builds the feed turns the slot's flag off when the number
  holds no valid Lite or Pedal; whether the block then plays silence or dry signal is to be tested in RAM. Until then
  the editor's new texts say "No Lite 16 on the Floor" / "Lite 16 is damaged on the Floor", never silence.

(Earlier answers:) The region gets a slot
for its descriptor (0x3C8100..0x3F0200, 641 files). Item 3's -69 is to be confirmed when they build it (not checked
against every error path). Item 8: nothing writes header bytes 0x1C..0x1F today (`build_meta` zeroes the header and the
CRC covers 0x00..0x7B), from their read of the writer and the two CRC checks, not of every reader. Item 9: silence was
fine on their side (since withdrawn: see above); the block's path is still to be checked. Item 11 is agreed as below. Their read-only scan of the
region (164,096 sectors) comes before any Floor write.

1. **0x4f**: a key in the `store` table saying the version region is there and its format (for example
   `versions: 1`). Without it, HX Edit behaves as on v0.10.0.
2. **BEGIN**: key 11 = the number n, key 5 = the kind word as now (kind | layer byte << 8), and a new key for the
   **amp id** (32 bits). With the amp id the file goes to the version region, slot k chosen by the Floor from the kind
   word; without it, file n as today, so older editors keep working. Question: does the Floor refuse a kind word with an
   unknown layer byte (today the feed accepts kind 2 with any layer byte)?
3. **Another amp at n**: a COMMIT (or BEGIN) whose amp id differs from a version already at n is refused. Proposal: its
   own error code (say -69, "another amp at this number") rather than -67, so HX Edit can say it plainly.
   *Answered: -69 to be confirmed when built.*
4. **REPLACE** in the version region: allowed when the amp id matches; it replaces that slot only.
5. **DELETE**: by store id as today, for a version file. Question: is a "clear number n" (every version at n, and file
   n) worth one operation, so a replace is one step on the Floor?
6. **LIST**: each entry needs the number n, the kind word, the place (0 = file n, 1..5 = version slot), the amp id (0 or
   absent for file n), the store id, the name, the length and the state. 769 places at 16 entries a page is up to 49
   pages: proposal, a summary operation that answers, per used number, which places are filled and their amp id, in
   one reply (about 128 x 8 bytes).
7. **INFO**: the version region's own mount state (as key 35 does for the store) and its free count.
8. **The amp id's place in the header**: bytes 0x1C..0x1F look unused and sit inside the header CRC; to be checked that
   nothing writes them today.
   *Answered: free per their read of the writer and the CRC checks; not every reader traced.*
9. **What a block plays when its version is missing**: its own version's slot, then file n if that holds a kind the
   block plays; else nothing of it. Whether a Lite block plays a lighter version goes by the firmware (see "What a block
   plays" above, `floor_firmware.block_plays`).
   *A firmware whose blocks play their own type only is silent there. On any other the editor promises neither silence nor
   dry signal.*
10. **File n beside version slots of another amp**: an old editor (or old firmware) can still write file n. The Floor
    cannot check it (file n has no amp id). LIST must show both, so HX Edit can say "number 7 holds two amps" and offer
    to fix it.
11. **A damaged version slot** (*agreed*; built on the Floor with one change: a damaged slot never lists its header,
    and a slot not ours lists as bare too, see above):
    - LIST: the entry carries idx, place and the damaged state as file n's does today; amp id, store id, name and kind
      only when the header can be read. HX Edit reads such an entry, and only such an entry, without them; a slot that
      is not damaged is as strict as before.
    - SUMMARY: a new reply key 41 `bad`, the mask of damaged places, always a subset of `mask`. amp = the id of any
      readable slot, 0 if none can be read. An entry may lack the amp id only when every filled version slot is in
      `bad`; an entry that cannot be read still fails the whole reply.
    - DELETE by idx + place (key 17): the store id is sent when LIST gave one and must then match; without one only a
      slot the Floor holds as damaged may be cleared (HX Edit reads the number's LIST first).
    - BEGIN / COMMIT: a damaged slot whose amp id cannot be read is not "another amp"; REPLACE may write over that
      place. One with a readable id of another amp still counts (-69).
    - What the player sees: the version says "Damaged" in the list; made on this PC it is to send and the send replaces
      it, not made here nothing is offered and Change number is refused as for any version not on this PC. A block on
      it says the version is damaged on the Floor. Take off and a replace clear damaged slots too. A number holding only
      unreadable damaged slots is taken ("holds damaged files", "Damaged versions" in the Floor slots tab), never free,
      and can be replaced or cleared. reconcile never turns a damaged version into On the Floor.

## Switching a block's version (asked for by the owner, 2026-12-16; built 2026-12-16 on branch `feat/version-switch`)

Built offline, against the simulated store's SUMMARY and the Workbench page drawn by Edge headless; no Floor, no HX Edit
run. Pictures of the real panel (made-up amps) are in `research/version-switch/` outside the repository.

A **Version** row on the selected NAM block: A2 Lite, Lite 16, Lite 14, Full (a pedal: Pedal, then its other versions).
It swaps the version while you play, without opening the picker. The Floor gets the same choice on the block's first
knob (its Model knob today). Planned for the same release as "one amp, one number", or at least tested before it.

- **Where.** `amp_send.js` `ampVersionRow`: in the "Amp on this block" panel (Workbench and Rig on stage) and under
  Classic+'s capture line (`ampVersionLine`, one guarded line in `workbench.html` `editParams`). Classic is HX Edit's
  own and has no Workbench panel. One row of segments (the version's colour square and its name, the block's own
  marked), listbox and option roles, one tab stop, arrows / Home / End move, Enter or Space picks, as the number
  picker. Fits at 1366 x 768 and at 1366 at 125 % in the three layouts (`tests/test_version_switch.py` FitTests, Edge).
- **What it does.** The number stays, the block's type changes: the same change the Floor's knob
  makes, so nothing new is stored in a preset and each side can show the other's change. The page asks `version`
  {dsp, id, slot, engine}; the launcher checks it (`focus_view.checked_version`: a NAM block of the chain, the number
  it has now, a version whole at that number in the last SUMMARY (`set_version_captures`, damaged slots left out) or a
  v0.10.0 copy of that kind at file n, a block HX Edit has, the Full's rules) and sends a capture swap with `keep`;
  `focus_view.js` checks the DSP room as for any swap, then `targetBinding.setModelCapture` writes the type, the
  number and the knobs as **one undo step**. A refusal at any step is a notice: the row says "Not switched: ..." and
  the block and the row stay as they were. A second pick while one is in flight is ignored (given up after 6 s
  without an answer, and said).
- **What it offers.** Every version of the amp; the ones that cannot be picked stay, greyed, with why: not on the Floor
  or did not arrive (with the existing Send), not made yet (with the existing Make), damaged, on its way, no block for
  it on this Floor or in HX Edit, does not fit the DSP (the picker's own figure: HX Edit's catalog cost against the
  DSP's room with this block's share, `room` / `workbenchNamLoad`), or the Full's rules (path 1 only, no other Full,
  path 2 empty but for its engine, Preset Spillover off as Floor settings read it at this start, setting 128; not read:
  the Full is offered and its tooltip says it needs Spillover off).
- **Beside a NAM A2 Full on path 1** (the Floor's rules, `helix-floor/floor/fullnam_cost.py` PRE_DOC_FN6A, FN6b with
  PRE_LAYERS_BESIDE_FULL; follow-up 2026-12-17): one A2 Lite, Lite 16 or Lite 14 may sit beside it, a NAM Pedal may
  not, and a block becomes a Full only while path 1 holds no NAM Pedal (that block included: delete it first) and at
  most one other Lite. The row greys those with the reason; one rule (`workbenchFullBeside`, workbench_layout.js) also
  greys the picker's cards and a Full row of the Captures drawer, and the launcher (`FocusView._full_beside`) refuses a
  version, a model, a capture or an add with the same words. Only on a Floor with the NAM Full.
- **A change on the Floor or in HX Edit.** The row is drawn from the block's type in each reading, so a type changed
  under it shows at once; one that lands while a switch is in flight wins over it.
- **Same DSP, two Lite versions of one amp.** The lightest one is loaded and both blocks play it (agreed in issue 76):
  the row says "Two Lite blocks of this amp on DSP n: the Floor loads its lightest version, Lite 14, and both play it",
  and each segment's tooltip says what both would play.
- **Only on a version Floor.** Drawn only inside amp_send's panel (`ampsOn`: the library message has `amps`, which the
  launcher adds only when 0x4f says `versions: 1`); the launcher's numbers are None on every other Floor, so a
  `version` ask is refused there. Tests prove the page draws no row and today's "Capture on this block" panel.

### What survives a switch (from the code and tests, 2026-12-16)

| What | Today through `setModelCapture` | Now |
|---|---|---|
| Position | Kept: the type is written on the same block (its name and place); nothing moves | Kept |
| The number | Kept: written in the same step (Index; the Full's Model is its Index too) | Kept |
| Knob values | **Lost**: HX Edit gives a new model its defaults (live 2026-11-30, Input 10 to 5, Bass 0.4 to 5; `tone_view` `keepKnobs` writes them back as a step of its own, the Workbench's capture swap did not) | **Fixed**: Drive, Bass, Mid, Treble, Presence, Ch Vol, Polarity written back inside the same undo step, only those that differ and fit (`setModelCapture` keep) |
| Bypass (on / off, bypass level) | Not known whether a type change resets them | Written back with the knobs when they differ |
| Controllers (EXP pedal, footswitch, Variax, MIDI CC) and the block's footswitch | **Lost**: HX Edit takes the controllers off with the type change (a Floor, 2026-12-23) | **Fixed**: read before the change, and what is missing or on another range right after it written back as the "Bypass and controllers" tab writes it (`focus_view.js` `versionLinksBack`). Seen on a Floor 2026-12-24: the amp's and Bass's EXP pedal, a footswitch on the amp and a MIDI CC all stay, with their ranges; the block's own on / off footswitch HX Edit keeps itself. Not part of the undo step: see below |
| Snapshot values and on / off in snapshots | **Lost** for a knob snapshots move: HX Edit takes its Snapshots link off with the type, and every snapshot is left with the value that was playing | **Fixed** (2026-12-24): the page puts the link and every snapshot's value back after the switch, for a block with an amp per snapshot (below) and for a block with one amp (`snapshot_amps.js` `snapKnobsVersionPick`), after one warning, because the Floor steps through the snapshots for it. It then reads the block back and says so, with Put back. With Snapshot Edits on Discard such a switch is refused. A block where only the on / off differs per snapshot switches as before; the page says if HX Edit did not keep it |
| The block's own look | Kept between A2 Lite, Lite 16, Lite 14 and Pedal: a NAM block's look is keyed by its number (`slot:N`, `lookBlockKey`) | **Open**: the Full's is keyed by its model (it has no `slot`), so a switch to or from the Full does not carry it. Changing the key touches saved looks and the Floor's block table: not done here |

**Undo after a version switch (a Floor, 2026-12-24).** One Undo puts the old version back, and Redo the new one, with the
pedal, footswitch and MIDI links. Two faults were behind the wrong ones seen before:

- *The wrong version.* The Floor answers a new block type with "its number is now N". When HX Edit's thread for the Floor's
  messages took that in before our number was written (about a millisecond), HX Edit filed a whole-preset record of its
  own (`0x514aa0`) in place of our open step, with the type already changed, and Undo sent that preset back. Such a
  record is now held back while a step of ours is open (`target_binding.js` holdFloorRecords); a change made on the
  Floor at any other time is recorded as before. The swap's trace line says how many were held (`held`). It came up
  on 9 of 9 switches counted, and every Undo was right.
- *The links gone.* HX Edit's Undo and Redo of such a step send the whole preset, and HX Edit writes it without the
  controllers of its NAM blocks (a stock amp's are in it). The page's Undo and Redo write them back (`focus_view.js`
  undoLinks), and so do HX Edit's own, its Edit menu and its keys, with or without the Workbench or Focus Mode on
  (keepUndoLinks: both are hooked, and the blocks are read from the editor the step runs on). Two things still do not
  come back: the links of a block the step itself brings back (it was removed, so there is nothing to read them from),
  and the Snapshots link of a knob.

Only a real HX Edit (and Floor) can show: that the knobs written inside the step come back with one Undo and are not
a second step; whether the knobs kept
are written into the current snapshot only; whether the Floor puts the Full's engine on path 2 when a block becomes a
Full by a type change (not an add), and takes it away when it stops being one ("Remove the unused engine" covers one
left over); the sound during a switch.

To try on a Floor before release: switch A2 Lite to Lite 16 and back while playing (how long, any gap or click); undo;
save, change preset and come back; turn the Floor's Version knob with HX Edit open and the other way round; a version
that does not fit; Full; a block with a footswitch, a controller and snapshot values on its knobs (does the row say
something was not kept?); two Lite blocks of one amp on one DSP.

**A block with a knob that snapshots move** is not switched in one undo step: each value put back is a step of its own, as
in every job over several snapshots. Put back on the Version row returns to the version before with every snapshot's value.

## Amp per snapshot (built 2026-12-20 on branch `feat/snapshot-amps`)

A NAM A2 Lite, Lite 16, Lite 14 or Pedal block on a version Floor can play another amp in each snapshot. Its Model
(Index, the amp's number) is then moved by Snapshots, as any knob a snapshot moves. Design: `research/snapshot-amps/
DESIGN.md` (Option A), with the owner's changes below. Pictures of the built panel: `research/snapshot-amps/built/`
(redrawn by `built/_harness/make_pictures.py <src>`: Edge headless over the real page with a demo feed).

- **Where.** The block's Snapshot values tab starts with "Amp in each snapshot": a switch "Amp per snapshot", then the
  snapshots by name with the amp of each by name, its number and whether this block's version is on the Floor. The
  right panel lists the amps by number with their snapshots, and the Version row says "For every amp".
- **Change on a row** switches the Floor to that snapshot, so the player hears the amp, and sets it there: the Model
  only, one HX Edit step. The Floor stays on that snapshot. The list offers the amps on the Floor in this version
  first, then the library: "Send and use" (asked first; the amp goes to its number or the next free one, its A2 Lite
  too if missing, and is put in the snapshot only once it arrived), or Make. "Use this amp in all snapshots" and
  "Copy to…" set several snapshots.
- **On / off.** On sets the Model's controller to Snapshots and writes nothing else; the reading after it says if a
  snapshot plays another amp. Off asks "Keep which amp?", the one playing picked first; that amp is written only where
  the player is, and only if it is not already playing. Not on the NAM A2 Full (it holds one amp at a time): the switch
  is greyed, and the launcher refuses a Snapshots controller on a Full's Model.
- **One version for the block.** A pick on the Version row opens a check of every amp the snapshots use: on the Floor,
  Send, or Make, each only on a click, or "Make and send, then switch" (one at a time). Switch stays greyed until each
  has it, and the launcher refuses a switch while any snapshot's number lacks it. The Full is greyed with "turn Amp per
  snapshot off first". After the switch (which keeps the plain knobs, `setModelCapture` keep) the page reads the
  block's assignments and puts back what HX Edit did not keep: the Snapshots controller of every knob snapshots moved
  before, each snapshot's value of those knobs (the Model included), each snapshot's on / off. Then it reads the
  block back and says "Done. Every snapshot kept its amp." or what it could not put back ("Could not put back the amp
  in Solo"), with Put back (the version before, and every snapshot as it was).
- **Nothing else rewritten.** A knob the same in every snapshot is never in a job; values that read back as before are
  not written; Change and the copies write the Model only. The launcher refuses any key that is not snapshot
  controlled after the job (`checked_snap_job`), and the HX Edit side writes a step's values and nothing else.
- **Jobs over several snapshots** (copies, the put-back, Put back) are warned first ("The Floor steps through them for
  about 15 seconds and comes back to Crunch"). HX Edit side (`focus_view.js` `snapJob`, `focusSnapJobStep`): the
  controllers are written first, the snapshot that is on comes first, each other snapshot is recalled, waits 1 s, is
  written, and is read back (5 s at most); a step not reached or not read back is passed over and named; another
  preset or editor ends the job. Then it recalls the snapshot the player was on.
- **The Floor's Version knob** changes the type and does not keep the snapshot link (`version_knob.py`). If a block
  that had Amp per snapshot shows a new type without it, the list says "Amp per snapshot went off when the version
  changed" with "Put the amps back".
- **Amps only the Floor knows** (first live run, 2026-12-20, a fresh empty library): an amp the Floor's own list
  (LIST, file n, place 0: `lib.storeSlots`) shows at a number in a version this block plays is offered by its Floor name
  and number, "not in library", and the panel says "On the Floor, not in your library" and that the block plays it. The
  rule is the Floor's (`amps.plays`, `floor_firmware.plays_table`): each block its own type only. Without that table
  (`amp_send.js` AMP_PLAYS, `BLOCK_VARIANTS`) an A2 Lite block plays a file holding an A2 Lite, Lite 16 or Lite 14; a
  Lite 16 block a Lite 16 or Lite 14; a Lite 14 block a Lite 14.
  Its other versions are greyed "Not on the Floor. Only an amp in your library can be made in another version." Its
  tile reads plain "NAM": the kind comes from the library's gear, which the Floor's list does not carry.
- **Fixed on the way.** The HX Edit side dropped `keep` from a capture ask in its own check, so the Version row's
  knob keeping never reached the swap; it does now.

Not met: a job over several snapshots is not one Undo. Each recall is HX Edit's own and each write is its own step;
Put back is offered instead. Only a real Floor can show (the page reads back and says what it finds, it does not
assume): what HX Edit keeps of the snapshot values and controllers on a type change; whether turning the controller
on keeps each snapshot's amp or copies the one playing; how many Undo steps a recall leaves; the time and the sound of each hop;
how late HX Edit's record of a snapshot that is not on catches up; the library reload after a version switch; the
Version knob dropping the link.

Seen on a Floor (2026-12-23): turning the controller on copies the playing amp into every snapshot, and so does a type
change, after which the job puts the others back. With Global Settings > Snapshot Edits = Discard the Floor forgets a
snapshot's changes when another is recalled, so that job leaves nothing and the other snapshots' amps are gone from the
edited preset. On Discard the page therefore refuses a version change that would lose a value, and any job over several
snapshots, and says to save the preset after each Change (`snapForgets` in snapshot_amps.js).

### What to try on a Floor

1. A Lite 16 block, Snapshot values: turn Amp per snapshot on. Each snapshot should show the amp playing.
2. Change on another snapshot's row and pick an amp: the Floor goes there and plays it. Undo once.
3. "Use this amp in all snapshots": check the warning, the return to the snapshot you were on, and the list after.
4. Pick Lite 14 on the Version row with one amp lacking it: Send or Make, then Switch. Each snapshot keeps its amp.
5. Set Global Settings > Snapshot Edits to Discard, repeat 2, change preset and come back: is the amp still there?
6. Turn it off: "Keep which amp?" Pick one that is not playing, and check every snapshot plays it.

## The Floor's version rule in HX Edit (2026-12-22, branch `feat/snapshot-amp-rules`)

The owner's decisions of 2026-12-20 to 22, as the Floor's Version knob has them (hx-unbound-floor
`feat/version-knob-two-knobs`, `test_version_knob_notice.py`), in one rule: `src/amp_version_rule.py` (the launcher) and
`src/amp_rule.js` (the page), the same functions, run on the same cases by `tests/test_amp_version_rule.py`.

- **The table** (which versions number n holds): the last whole SUMMARY's places (damaged ones left out) and the last
  whole LIST's file n (a v0.10.0 copy counts for its own kind only). The launcher keeps it (`focus_view.rule_table`);
  the page gets it as `lib.amps.held` (`floor_amps.amps_view`). Not read: no amp is offered by the rule, the launcher
  refuses every change ("The Floor's numbers are not read yet"). It is as fresh as the last SUMMARY (each library
  message): a change made on the Floor since is seen at the next reading.
- **A block's Model** only an amp whose number holds the block's version: the block's amp picker and the
  amp-per-snapshot picker list only those; the launcher's capture, add and snapshot-job checks refuse the rest
  ("Number 9 has no Lite 16. Nothing was changed."). No lighter version a bigger block could play: an A2 Lite block is
  never given a number holding only a Lite 16, whatever its Floor would play of it.
- **By name**: an amp picked for a new place or another block comes in as A2 Lite; a NAM Lite block keeps its type and
  needs that version (`ampRulePick`). So does an amp whose Full is on the Floor, which the store's list shows as a Full
  row: it goes on as the Full where a Full can go, else as that A2 Lite, and the page says why (`workbenchFullAsAmp`).
  A number with a Full and a Pedal but no A2 Lite is not put on as its Pedal: the page says that the A2 Lite is missing.
  Focus Mode's picker offers such an amp on a Lite or Pedal block whose version its number holds, too.
- **A version change** is refused when a snapshot's amp (all eight; the one playing by its live amp, and by its saved
  one too unless Snapshot Edits is Recall; not read: judged as Discard) or the Model's EXP 1, EXP 2 or footswitch min /
  max amp lacks it. Empty numbers never block. The words are the Floor's: "Snapshots 1, 3, 5-7 have no Lite 16", else
  "EXP 1 amp has no Lite 16" (EXP 1, EXP 2, Footswitch: the first). The check box offers one action, "Put <the amp of
  the snapshot being edited> on Snapshots 4, 5 and switch" (asked first, only when that amp has the version and no
  controller blocks); after the job the switch goes through if the rule now lets it. Nothing else is written.
- **Seen on a Floor (2026-12-23)**: HX Edit's tree gives the Model's EXP / footswitch min and max as amp numbers (1 and
  128 when just assigned), while a knob's are 0..1. With Snapshot Edits on Recall a version change keeps every snapshot's
  amp, the refusal and put-then-switch work, and Put back returns the block.
- **Not checked on a Floor**: Snapshot Edits changed on the Floor after HX Edit read it.

## Safest first

1. Extend `FakeFloor` (tests) into a simulated store with the version region: the slots, the amp id rule and its
   refusal, the summary list, and the faults it already has (no reply, locked gate, unmounted). Build the whole HX Edit
   side against it, with tests for every partial send and replace that stops halfway.
2. Run the Workbench against the simulated store from a test build (a developer setting), no Floor.
3. Only then a Floor, after a full backup, with the firmware's own LIST read before and after.

## Open decisions for the owner

| Decision | My pick |
|---|---|
| Which look: the board of 128 numbers (picture 1) or the library list with a number beside each amp (picture 2) | **The list (2)**, see below |
| A block whose version is missing: silent and said, or play the same amp's lighter version where the block can (Lite 16 block plays Lite 14) | **Open** (silence or dry signal, to be tested by the Floor side); the editor says the version is missing, not what plays. Proposed: **said, nothing else** for the first release: predictable, and what the plan agreed. Lighter fallback later, if players ask |
| An amp = a library row, or a TONE3000 tone | **A library row** (a tone mixes sounds) |
| Pedal version for amps | **Not offered** (the fit is for pedals; it is refused for amps today) |
| Replacing another amp at a number: one button with a clear warning, or "take it off first" | **One button with the warning** (picture 3) |
| A send that stops partway: keep what arrived, or take the whole amp back off | **Keep what arrived**; each version is complete and plays |
| Make missing versions as part of Send | **No**: send what is made, offer Make; training takes minutes and needs extra tools |
| Also write file n for new amps, so they play after a downgrade | **No**: file n is for v0.10.0 captures and the amp's Full, which plays from nowhere else |
| Versions a Floor build has no block for | **Not sent**, as today; with one firmware every build has every block |

**Why the list.** The amp is where the player already works: the library. One row shows the number, every version and
what still has to go, with one button; search and filters work as they do today, and it reads the same with 13 amps or
128. The board is good for seeing free numbers at a glance, but most of it is empty tiles and its version marks are
small. Its one strength, seeing what is at a number, is in the list's number picker (which numbers are free, which amp
holds each) and in the send dialog.

## Where I think the agreed plan needs a change

- "The amp id from the tone id" (headnoodle): a tone's models are different sounds. Use the library row's id.
- "Every version (Full, A2 Lite, Lite 16, Lite 14, Pedal)": an amp has no Pedal version; the Pedal slot is for pedals.
- "-67 as REPLACE does": a separate code reads better for "another amp at this number".
- The one-click live budget is for one upload; an amp is up to four.
- LIST paging over 769 places needs a summary answer, or a send's checks get slow.
- File n can still be written by older tools next to another amp's versions; the plan's amp-id rule does not cover file
  n, so LIST has to expose it.
