# The live look: a look change goes to the Floor at once

Design note, December 9, 2026. Built offline on two local branches, both named `claude/live-look`. The Floor tools' branch stacks on hx-unbound-floor #56 (`claude/link-pipe-pace`). The editor's branch stacks on #51 (`claude/link-bridge-editor`). Both are behind the off-by-default `"linkBridge"` setting. **Not run on a Floor yet.** The checklist for that is `firmware-tests\LIVE-LOOK-CHECKLIST.md` in the workspace.

## What Nick asked for

> "I want this to be as fast and easy and simple as changing a preset parameter on the floor... I don't even want to have to click apply now. I'd rather it just immediately apply."

Today, a look change made with HX Edit open goes through the link bridge in 15 s. It takes Apply now, then Apply, then a window, and the window can end on "Needs Update your Floor" even when the look went on. Almost all of the 15 s is reading: eight 768,000-byte peek windows, about 2 s each. The part that changes what the Floor shows is a few bytes of RAM (`ram_writes`).

## The model: the preset edit buffer

A knob turn changes the edit buffer at once. Saving it is a separate, later step. The live look works the same way:

1. **Read once.** After HX Edit connects through the bridge, the Floor's look state is read once, in the background (about 10 s, once per session).
2. **Show at once.** A change works out which RAM bytes differ from that copy and writes only those: 4 or 5 small requests, with no reads.
3. **Save just after.** The eMMC writes follow in the background, so the look survives a restart. Several quick changes go in one save.

The UI has no Apply now and no window for this. The chip shows the state: on your Floor · saving, then Floor up to date.

## 1. The cached state (read once)

`floor_look.py live` reads the same things `look` reads today, but once, and into a `LiveState` (`read_state`):

| What | Where | How |
|---|---|---|
| The picture store header (12 sectors), the icon store header's first 5 sectors, and the 16 sectors from the manifest to the scene table | eMMC | **one** peek window: `floor_emmc.read_many`, three spans |
| Focus View's RAM copy of the header and the scene table (`HDR`, `STB`, the same window) | RAM `0x29900000` | one peek window (`ram_state`) |
| The chain icons' RAM copy of the icon header (`TBL`, up to the capture slot table) | RAM `0x29A00000` | one peek window (only when there is an icon store) |

That is three windows instead of eight, `LIVE_GAP` (2 s) apart. HX Edit's replies wait behind one window at a time, never three in a row. With the developer file, the read also enables the fast transfer (`enable_bulk`, about 115 small requests), which the save needs.

Each RAM copy is classified the way `look` already does it:
- **live**: the copy is this store's. A change goes there at once.
- **next-open**: not read since the Floor started. It reads the eMMC the first time it draws.
- **restart**: it holds an older store (a send without a restart since). Only a restart shows this one.

The editor starts the worker (`floor_live.LiveLook.watch`) once the bridge's pipe has been up for 10 s, so HX Edit's own connect traffic is done first. It never starts the worker while a send window has the bridge.

## 2. A change: the diff, then RAM, then nothing else

`live_plan` takes the file's look and the cached state and gives two things:
- the RAM writes, from `ram_writes` and `_diff` against the cached RAM copies, exactly as `look` computes them;
- the eMMC spans the save will write: the header sectors that changed, the icon header's slot table sectors, the scene table and, when a capture slot changed, the manifest.

There are no reads. The RAM writes go out at once (`live_write`), and the cached RAM copies are updated to match.

With the fast transfer, a write of 32 to 496 bytes is one request after the pointer's three. So `_bulk_runs` sends all the runs inside one region of the look as one write: from the first changed byte to the last, with the region's own bytes in between. The regions are the capture slot table, the mode, set A's slots, set B's slots, the scene table and the icon slot table. Nothing outside them is written, and Look A's rows word never is.

**Typical changes,** with the real model catalog (833 preset ids, `HX Edit\res`), measured offline with `floor_look._diff` / `_bulk_runs`:

| Change | RAM writes | Requests with the fast transfer (byte by byte) | Save (eMMC) |
|---|---|---|---|
| One category's scene (amp, delay, …) | 1 write, 32 to 826 bytes | **4 to 5** (4 to 299; amp 299, cab 207, eq 28) | header sectors 4 to 5 |
| The default background | 1 write | **4** (18) | header sectors 4 to 5 |
| Set A or B (`backgrounds.mode`) | 1 byte | **4** (4) | header sector 4 |
| A preset's own background (scene table) | 1 write of 32 bytes | **4** (4 or 5) | scene table, 2 sectors |
| A capture slot's picture | 2 writes of 32 bytes: Focus View's slot table and the chain icons' | **8** (10) | header sector 3, icon header sectors 3 to 4, manifest 8 sectors |
| Look A on or off | not a look | — | Look A is a firmware build choice (the builder's toggle) and a send's picture size (`send --look-a`). It needs a flash and an Update your Floor; its flow is unchanged. |

A small request through the bridge took about 1.6 ms on December 9. Writes are paced at half duty, so each one is followed by an equal pause. That makes a change about 5 requests × 3.2 ms ≈ 16 ms on the link. The worker adds about 20 ms of its own: reading the file and resolving the catalog, about 9 ms each for `bg_store.categories()` and `art_map.build()`.

**Measured on Nick's Floor (December 9, 20:47): 250 to 330 ms a change, not 40.** The worker's `ms` runs from its connect to its close. The proxy log for the change at 20:47:16 (328 ms) shows where the time went:

| From | To | Time | What |
|---|---|---|---|
| The pipe connects (15.808) | The SYN goes out (16.058) | 250 ms | `hx_ctl._open_bridge`'s `link.purge(0.2)` (200 ms reading a pipe that was just opened), then the stream's setup |
| The SYN | The last reply (16.110) | 52 ms | The SYN, the service select and the 5 requests, with their pacing pauses |
| The last reply | The pipe closes (16.137) | 27 ms | The last pacing pause, the FIN and the close |

So the Floor itself takes about 80 ms of the 330; the rest is a new bridge stream for every change.
**Built: the stream is kept between quick changes** (`--hold`, default `LIVE_HOLD` 2 s).
- After a change, the worker keeps its bridge stream open for 2 s. A change in that time goes on the same stream, with no connect, no purge, no SYN and no FIN. It costs only its requests: 5 paced requests are about 30 ms, plus 4 for a paint (section 9). So a following change should take **about 30 to 50 ms**. This hasn't been measured on the Floor.
- While the stream is kept, the worker reads it every 20 ms. That answers the Floor's heartbeats, so the Floor doesn't drop the stream, and it keeps the proxy's queue from filling.
- The worker lets the stream go when the hold is over, and before:
  - a state read;
  - a save (`Live.save`);
  - `forget`;
  - the end of its run: `quit`, which a send window's `hand_over` sends first.

  A stream that fails while kept is let go, and the next change opens a new one.
- The proxy's pipe takes one client at a time, so a reading by another tool waits up to 2 s more behind a kept stream. It retries within `CONNECT_WAIT`.

**The purge stays** for a stream that is opened: the first change of a run still costs about 250 to 330 ms. The proxy can hand a new client a late frame from the stream before (`winusb_proxy.c`):
- every frame for the bridge range is queued to whichever client is connected when it comes in (line 490);
- when a client goes, the proxy sends a FIN for each of its streams still open (`send_fins`), and the Floor's answer comes back later;
- every client uses the same host, 0x10F0.

So the Floor's answer to the last client's FIN, or a late heartbeat, can reach the next client during its SYN. The 200 ms purge is what drops it. With the stream kept, only the first change of a run pays it.

**Not built:** full pacing duty for a burst this small (about 25 ms more off).

Without the developer file there is no fast transfer. Changes still go live byte by byte (up to about 1 s for an amp change), but they can't be saved (see section 7).

## 3. The save: after the change, quick changes together

The latest change replaces the one waiting. Its spans are computed against the eMMC as it was last saved, so a single save always holds every change since. A save starts `SAVE_QUIET` (**5 s**, was 1.5) after the last change, and no later than `SAVE_LATEST` (**30 s**, was 6) after the first unsaved one, so a long run of changes still gets saved. A change back to what is already saved cancels the save.

### A change during a save (after the second run, December 10)

**What the second run showed** (12:43-12:45): every change asked during a save waited for all of it. The save runs as five steps; from the proxy log, the 12:43:57 save:

| Step | Time | Writes the card? |
|---|---|---|
| Stream open, and the purge | about 0.25 s | no |
| Buffer upload | 0.13 s | no |
| Window 1, which checks the buffer | 1.74 s | no |
| The chain's calls | 0.07 s | **yes**, inside the calls: each runs its READ or WRITE in the command task and has set its result word when it returns |
| The gap (`LIVE_GAP`) | 2.0 s | no |
| Window 2, which reads the results | 1.73 s | no |

A save started 1.5 s after a change and took about 5.5 s. So at a normal browsing pace nearly every change landed in one, and it showed 5 to 7 s late. Each save also took over the stream before the next change could reuse it, so no change was under 280 ms.

**Now the save hands over to changes between its steps** (`floor_look.Live._between`, `_commit`, `_gap`; `floor_emmc.write_many`'s `between` and `commit`).
- **The save keeps the worker's stream.** It takes the stream kept after a change, or opens one, and keeps it for `LIVE_HOLD` afterwards. Each look asked meanwhile goes out at once on that stream: its RAM writes and the paint, about 40 ms on the Floor, with no open and no purge. These change only Focus View's and the chain icons' RAM copies (`0x29900000`, `0x29902000`, `0x29A00000`) and call the stock paint request. None of that touches `BUF`, the chain or its result words, so it is sound between any two steps. Asks other than a look (`save`, `quit`, `forget`) wait for the save to end, and so does anything asked after them.
- **Before the chain** (after the upload, or after window 1): a change since the save began **puts the save off**. Nothing has been called, so nothing is written: the buffer is simply left. The newest look waits for its own quiet time, and the oldest unsaved change still sets `SAVE_LATEST`. A change back to the saved look leaves nothing to save at all.
- **After the chain** (in the gap, or right after window 2): the card is written; the save finishes and says `saved` for its look. Changes in the gap go out at once; waiting out the gap isn't needed for them, because the chain finished inside its calls and they don't touch what window 2 reads. The gap stays for HX Edit's sake. When the save ends, the newest look is planned again against the eMMC **as just saved** (`_replan`), so the next save writes only what it adds, or nothing if it equals what was saved. A change back to the look before the save gets a save that writes it back. That save's `saved` says `saving: true` and `waiting`, the hash of the newer look. The editor keeps **On your Floor · saving** until the `saved` that names the look on the Floor. Before this, the chip could say "Floor up to date" for up to `SAVE_QUIET` while the newer look was on the screen and not on the card. With older tools, whose `saved` says neither, the editor keeps "saving" while the look on the Floor is another one and not yet settled.
- **Past `SAVE_LATEST`**, a change no longer puts a save off. The older look is saved and the newer one next, so non-stop clicking can't keep the card behind forever.

**What a change costs now, in the worst case:**
- **During a window:** a window is one request (about 1.7 s on the Floor). A change waits for the rest of it and then goes at once: **under about 1.8 s**. A change asked during the upload puts the save off before window 1, so it doesn't wait for it.
- **Anywhere else:** about 40 ms of requests on the stream already open, plus up to 20 ms until the save next looks (it polls in the gap).
- **With no stream open:** the first change of a run pays the open, about 250 to 330 ms as before.
- With the 5 s quiet time, a save starts only after 5 s without a change, so a change lands in a window far less often.

**What the longer quiet time costs if HX Edit dies before the save:**
- Up to `SAVE_LATEST` (30 s) of looks can be on the Floor's screen but not on its card.
- Nothing is lost on the PC: the library holds the look.
- When HX Edit closes, the pipe goes, and the worker says `gone` with `unsaved: true`. The launcher's close then applies the pending look over USB, as Apply now does.
- If the launcher dies too (the PC crashes or loses power), the chip says Apply now at the next start. Until then, a Floor restarted in between shows the last saved look.
- A save is forced at once by `quit`, which the editor's close sends, a send window's hand-over and `save`. The editor's `QUIT_WAIT` (15 s) covers one save.

Tested on the stand-in Floor (`tests/test_floor_live_look.py`), with B asked while A's save is in each step:
- **Upload and window 1:** B goes first, nothing is written, and one save writes B.
- **The chain and the gap:** B goes before window 2, A is saved, then only what B adds is saved.
- **Window 2:** B goes right after it.
- **Back to the saved look**, before and after the chain.
- **Past `SAVE_LATEST`.**
- **A quit asked meanwhile, and a failing look meanwhile.**
- **Through `live()` itself.**

The save is `floor_emmc.write_many`: **two peek windows for the whole save**. Today each eMMC write takes three: the stub, the data, then the result.
- Everything goes into the buffer (`BUF`, `0x29F20000`, below Look A) in one bulk send:
  - every span's data;
  - the bytes the state says the card holds now (`saved_as`): the picture store header's first sector, which says which store it is, and every sector about to be written;
  - room to read those into;
  - the check routine (`SAME`, 14 Thumb instructions that compare two buffers word by word);
  - a **chain** of links (`CHAIN`, 14 Thumb instructions and 7 literals each);
  - the result words.
- One window shows all of it, checked against what was sent, **before anything is called**. If anything didn't arrive intact, nothing runs and nothing is written. On a restarted Floor the bulk send is dropped, so this is also what catches a missed restart. Nothing is ever called before this window. Calling a read stub first, before anything is verified, could jump into whatever a restarted Floor holds there.
- Then the chain runs, link by link:
  - each expected span is read back from the card;
  - the check compares them with what the state says;
  - each span is written.
- **A link runs only when the one before it succeeded.** A link first loads the previous link's result word. It runs only when that word is at least 0 and below PENDING (one unsigned compare with PENDING, so a negative word fails it too). Otherwise it returns at once and leaves its own result PENDING. The check gives 0 when the card matches and -1 when it doesn't.
  - Success is not 0. On Nick's Floor the firmware's READ gave **512** for a one-sector read. The first chain ran on December 9 and gated on 0, so every save stopped after its first read (NotWritten `check-failed`, nothing written). The emulator and the simulated Floor had returned 0, which hid it. They now return 512 a sector, as the Floor does. Every firmware caller of READ already tests `< 0`.
  - So:
    - a card someone wrote since the state was read gets nothing written: `NotWritten`, why `changed`. Without this check, the save would put the state's old copies of those whole sectors back;
    - a read for the check that fails (< 0, or did not run) is `NotWritten` `check-failed`, told apart from `changed` by the check's own -1;
    - a span that fails stops every span after it: `WriteFailed`, which says which spans were written. The manifest is the last span, so it is never written after a header write that failed.
- `LIVE_GAP` later, one window reads every result.

The bounds are `write()`'s own: sectors from `WRITE_LO` up, the buffer below Look A. Today's `fm.write` reads the manifest back from the eMMC. Here that read is left out: the check before anything runs and the result words cover it. The chain is tested twice:
- as real ARM Thumb code under the unicorn emulator (`tests/test_floor_emmc_chain.py`: the gate on any success and on each kind of failure, the literals, the check, a failed span stopping the rest, the save that failed on December 9, and the old link stopping after the Floor's 512);
- through the simulated Floor, which runs the chain from the bytes the tool sends.

So a save is about 4 s in the background: 2 windows, `LIVE_GAP` apart. Its event is `saved`, naming the look it saved. The editor then marks that look applied (`floor-look.json`), as a finished Apply now did.

**When a save fails:**
- **The buffer didn't arrive intact, or the card changed (why `stale`).** Nothing was written. The worker reads the state again and applies the same look once more. That retry is from what it read at the change, not from the file again. If that save is stale too, the error is `stale-again`.
- **A write error, a link that didn't run, or a read for the check that failed (why `save-failed`).** The error lists the spans that were `written` and `not_written`. Nothing is tried again by itself.
- **After `save-failed`, `stale-again` or `no-developer-file`, the worker stops saving for the rest of its run** (`not_saving`, said in the error and in every `live` after it). Changes still go to RAM at once. The state is kept when it is still good: after `save-failed` from a write or a check read, the save's first window showed everything as sent, so the Floor did not restart. The next change then needs no reads. After a window failure or `stale-again`, the next change reads the Floor once, then goes on from there. Before this, every click after a lasting failure read the whole state again (three windows) and failed again (December 9). The editor keeps the look pending and nothing marked applied, and the chip stays on Apply now. The next worker, after a send window or the next HX Edit session, saves again.

When a RAM copy was **next-open** at the change, the save reads that copy again once (1 window). Focus View may have opened on the Floor between the change and the save, reading the eMMC from before the save. If it did, the change goes to RAM then too (`_catch_up`, event field `late`). Without this step, a Focus View opened in those few seconds would keep the old look until a restart.

## 4. The order, and what a cut or a restart leaves

Today's `look` writes the eMMC first and RAM last, so that a cut link never leaves the manifest naming slots the headers don't have. The live look turns that round: RAM first, eMMC just after. Here is why that is safe.

| What happens | What it leaves | How it's noticed and put right | Why that's acceptable |
|---|---|---|---|
| The link is cut (HX Edit closes, the USB cable comes out) **after the RAM write and before the save** | The Floor shows the new look. The eMMC and the manifest still have the old one, and they agree with each other. | The editor marks a look applied only on `saved`, so the look is still pending. The close's look over USB (`apply_floor_look(closing=True)`) or the next live session puts it on the eMMC. That look finds RAM already in step: 0 RAM writes, then the save. Tested in `test_cut_between_the_ram_write_and_the_save` and `test_cut_then_todays_look_over_usb_repairs_it`. | The eMMC is never half-written by this step: it's either the old look or the new one. RAM only holds what the Floor shows until its next restart. |
| The Floor **restarts** after the RAM write and before the save | The Floor comes back with the eMMC's look, which is the old one. | The bridge's pipe goes when HX Edit loses the Floor, so the worker ends (`gone`) with the change unsaved. When HX Edit reconnects, a new worker reads the state again, and the look, still pending, goes to RAM and is saved. Tested in `test_floor_restarts_before_the_save`. | For a few seconds after the restart, the Floor shows the look from before the change. Then it is put right by itself. |
| A cut **during the save** | Some of the save's sectors are written and some aren't. The links run one after another, each only after the one before it worked, and the manifest is the last span. | The same as a cut before the save: the look stays pending. The next save checks the card against a fresh state read and writes the spans that still differ. As today, the manifest can be one look behind until then. | This is today's guarantee, kept: the manifest is written last, and never after a span that failed. |
| A cut **during the RAM write** | Some of that change's RAM bytes are written and some aren't. | The next look diffs against a fresh state read (a new session reads it again) and writes what still differs. | These are a few bytes of RAM, and they never reach the eMMC. |

The rule that makes all of this safe: **the editor's "applied" mark follows the save, not the RAM write.** Every path that applies a pending look (the live look, the close over USB, the start over USB) writes both copies and diffs each one against what is really there.

## 5. Knowing the cache is stale

The cache is only good while nothing else changes the Floor's look. Here is everything that can, and how each case is noticed today, without any firmware change:

| What makes it stale | Can it happen while the bridge is up? | How it's noticed |
|---|---|---|
| The Floor restarts or is powered off | Yes | USB drops, so HX Edit's libusb frees the device. The proxy stops the bridge (`WinUsb_Free`) and its pipe goes. The worker checks the pipe every 0.5 s (`PIPE_CHECK`) and ends with `gone`. The watcher starts a new worker once the pipe is back, and that worker reads the state fresh. |
| A firmware flash | Yes: it is a restart | As above. |
| Another PC sends a look | No: the Floor has one USB port, and this PC's HX Edit holds it | Only between sessions. Every session starts with a fresh state read. |
| This PC sends or checks (Update your Floor, Check the Floor again, Apply now through the window) | Yes | `FloorActions.hand_over` first releases the worker (it saves what waits, then ends). The watcher won't start a new one while a send window runs. The next worker reads the state fresh, and after a send it finds RAM **restart**. |
| A restart the pipe didn't show (missed) | Unlikely | The fast transfer is gone after a restart. So the next save's check finds the buffer not as sent and writes **nothing**. The worker reports `stale`, reads the state again, and applies the look again, once (`test_stale_state_after_a_restart_is_read_again`). A RAM write before that point goes into a buffer Focus View reloads from the eMMC anyway. |
| Anything else that wrote the look's sectors since the read | Shouldn't happen: the cases above cover every writer we know | The save reads the store header's first sector and every sector it is about to write, in its own chain, and compares them with the state before it writes. A difference writes **nothing** and is `stale`, as above (`test_the_save_checks_the_card_before_it_writes`). This costs no extra window. |

**The cheapest check.** None of today's small requests can show whether the cached RAM is still right:
- The `0x4f` identify reply has the manifest, but it holds no boot marker and isn't rewritten for a background change.
- `0x17` and the other stock commands say nothing about this RAM.
- A memory peek (`0x50`, then `0x52`) always sends every row (`fm_peek` sets "every row"), so it is always 768,000 bytes.

So the PC side relies on the pipe watch and the save's own checks above, all of which cost nothing extra. The one small firmware read below would make the check cheap and direct.

### Proposal for a separate firmware PR: a small memory read (Dragon's review)

Add one editor command to `m4/unbound_info.s`, beside `0x4f`. The number must be one the stock table doesn't use, checked the same way `0x4f` was.

- **Request:** params `[addr u32, len u16]`.
- **Reply:** `bin` of `len` bytes copied from `addr`.
- **Bounds:** refuses `len > 1024`, and any `addr` outside SDRAM `0x28000000..0x2A000000`, as `floor_peek` does. It never writes anything, so no RAM range needs excluding.
- **Size:** about 20 Thumb instructions: a bounds check, then a copy into the reply's `bin32`, the way `0x4f` sends `mf`.

What it gives the live look:
1. **A staleness check that costs about 1 ms.** After the state read, the worker writes an 8-byte random marker into its own scratch RAM (at `floor_emmc.STUB + 0xC0`, unused). Before a change it reads the marker back, 8 bytes in one request. A restart puts the boot's test pattern there, so a different marker means stale. It also reads back the 2 to 32 bytes of the look region it is about to write, which catches anything else that changed them.
2. **A state read of about 30 ms instead of about 10 s.** Five requests: the look's header bytes 1792 to 2072+n and set B (up to 1 KB each), the scene table (1 KB) and the icon slot table (256 B). The eMMC still needs `read_many`'s window, but only before the first save.
3. **A save with no windows.** `write_many` can check the buffer and read the results with a few small reads instead of two 768,000-byte windows. The chain and its check stay as they are.

The PC side is ready for it without depending on it. `read_state` and `write_many` are the only readers, and the worker works without the command, as built.

## 6. Pacing: HX Edit's replies never wait long

The bridge's reply lock makes each of HX Edit's replies wait behind the reply the bridge client is getting. Here is what the live look puts on the link:
- **A change:** 4 to 8 small requests, each followed by an equal pause (`--pace`, 0.5 through the bridge). HX Edit's replies wait at most one small reply, a few milliseconds. The December 9 busy stress run held p99 at 16 ms under far heavier small traffic.
- **The state read:** three 768,000-byte windows, once per session, `LIVE_GAP` (2 s) apart, starting 10 s after the bridge comes up. Each window can hold one of HX Edit's replies for up to about 2 s. On December 9 its once-a-second `0x17` waited up to 1.5 s behind a window. Spreading the windows out means it waits behind one at a time, then gets several seconds clear.
- **The save:** two windows, `LIVE_GAP` apart (`write_many` pauses before its results window), at most once per burst of changes and at least 5 s after the last one. A change during the save goes out between its steps (section 3). A third window, `LIVE_GAP` later, when a RAM copy was **next-open**. A stale save adds one state read (three windows) and one more save, once per change. A failed save adds nothing.
- **A worker that fails:**
  - Each start reads the state (three windows). So after a worker ends with a failure, the editor waits `BACKOFF` (10 s, then 60 s) before starting another. A failure here means a crash, exit 4 from its first read, a lost bridge, or an end with nothing said while the pipe is still there.
  - After `GIVE_UP` (3) failures in a row it starts none for the rest of the session, and the chip is today's, with Apply now.
  - A `live` or `saved` answer resets the count. So does a send window, which may have fixed what failed. A worker that ends because the link went (`gone`) is not a failure.

So the only waits HX Edit can notice are behind the background reads, about 2 s each, five or six times a session (3 to read, 2 per save). Today it is eight windows back to back for every look. The firmware read in section 5 would remove them entirely.

## 7. What can't be instant, and what the UI says

| Case | What happens | What the UI says |
|---|---|---|
| A capture picture the Floor doesn't hold (a picture of one's own, or a Floor sent before the whole capture set) | The rest of the look goes on at once. That slot keeps the picture it shows. | Chip, calm and green: **On your Floor · slot 9's picture needs Update your Floor** [Art packs]. It is said once and not tried again until the look changes, as today (`note_missing`). |
| A background the Floor doesn't hold | Nothing is written: the tool's exit 3, as today. | **This background isn't on your Floor yet · nothing changed there** [Update your Floor]. |
| Pictures the Floor doesn't hold in general (gear art, the capture set) | Update your Floor moves megabytes. That is the send, with its own window, unchanged. | Today's "Floor is behind" chip and Art packs card. |
| A look for one block (a preset's block with its own background) | The firmware can't show a block's own look yet: nothing changes on the Floor (the diff is empty), and it is marked applied. | Today's Change look panel words. The live look adds nothing false. |
| **"This block" looks** (Focus Mode's `presetLooks`, a block's own background inside one preset) | **Nick expected these to show on the Floor** (second run, December 10). They need the firmware's block table (section 12), which the firmware on the Floor today does not have. | Without it, nothing changes on the Floor, and the panel says "Shown here only". |
| Focus View not opened since the Floor started | Saved to the eMMC. Focus View reads it when it opens. | **Saving on your Floor · it shows when Focus View opens**, then **Floor up to date · shows when Focus View opens**. |
| The Floor still holds an older picture store (sent, not restarted) | Saved to the eMMC only, because the RAM holds another store's indexes. | **Saving on your Floor · restart it to see the new look**. |
| While the state is being read (the first 10 to 20 s of a session) | The change waits in the worker and goes as soon as the read is done. | **Reading your Floor's look · your change goes there in a moment**. |
| No bridge: the setting is off, the firmware has no bridge port, HX Edit isn't open, or a first look on a record rebuilt from the Floor | Today's flow. | Today's chip: **Look changed · Apply now**, and the close applies it. |
| The worker failed (`no-bridge-port`, `bridge-busy`, an error), a save failed (`save-failed`, `stale-again`), or workers kept failing (`gave-up`) | Today's flow. The look stays pending. A new change tries the live look again, unless it gave up for the session. | Today's chip with Apply now. The failure is in `trace.log` (`liveLook`, with `written` / `not_written` for a save). |
| No developer file | The live look doesn't start (`floor_live.wanted` needs `readiness`). | Today's chip. Art packs already names the missing `.live.json`. |

## 8. The UI

- **Apply now and the send window go away for live changes.** While the live look runs, `packs_state` swaps the `look` chip for its own (`floor_live.chip`), and that chip has no Apply now. The look's Apply now and the window are still there for the fallback cases above.
- **The chip's states:**

  | State | Chip |
  |---|---|
  | In step | **Floor up to date** (today's) |
  | On the Floor, saving | **On your Floor · saving** |
  | Reading the state | **Reading your Floor's look · your change goes there in a moment** |
  | A capture picture missing | **On your Floor · slot N's picture needs Update your Floor** |
  | A background missing | **This background isn't on your Floor yet · nothing changed there** |

- **The send window's wording fix** (`floor_send_window.pyw`, `missing_words`). When the look went on but some capture pictures are missing, the window is now titled **The look is on your Floor**. The line reads "Slot 9 keeps its old picture: its capture picture isn't on your Floor yet." ("Model 9" on a Floor with a capture store, where the pictures go by store number) and the detail reads "Update your Floor (in Art packs) puts every capture picture there." It used to be titled "Needs Update your Floor", as if it had failed (December 9, part 4). Only when nothing changed (a background missing) does it still say **Needs Update your Floor**, now with "so nothing changed there". Art packs' card says "The rest of the look is on your Floor" while the live look runs.

## 9. What the screen shows, and when

Read from the firmware source on December 9, after Nick saw no change at all in the first run. These claims are from the code and haven't been checked at the Floor yet.

- **A RAM write never repaints the screen.** Focus View draws only inside the home view's paint (`dm_paint` → `fe_hook` → `focus_fill` → `fe_img`). The stock firmware runs that paint for UI events: a selection, a knob, a preset or snapshot change, Home. The poke writes bytes and requests no paint. Look A's meters draw on their own and request none either. FINDINGS.md already had it from the set B test: "the screen follows at the next repaint (a selection change), not instantly".
- **The next paint does use the new bytes.** The header (HDR) and scene table (STB) are read from the eMMC once, at the first paint after a boot. After that, every paint reads from them:
  - the selected block's preset id;
  - set A's or set B's picture map (by the mode at 2064) and background slot;
  - the stored preset's own scene in STB, which wins over the slot;
  - the capture table at 1792, for the NAM block only.

  The picture and background caches are keyed by picture index and by slot, so a changed byte gives a new key and a reload.
- **Look A changes nothing here.** It wraps the same `dm_paint` and reads the same copies. It only changes the rows word, the picture's centre, and turns Focus View off for an empty block.
- **Some changes don't show in Focus View even after a paint:**
  - a category's set A background, when the current preset has its own scene, or the Floor is in set B;
  - a capture slot, unless the NAM block is the one selected;
  - the chain icons' copy, which is drawn only with Focus View off.
- **What Nick must do to see a change:** select another block and come back, or turn a knob of the selected block, or change preset or snapshot, or press Home twice (turning Focus View on paints straight into both framebuffers). The block selected must be one whose picture or background the change touches.
- **The paint request from the PC: built, `all` by default since v0.9.0** (`--paint layer|all`, settings.json `"livePaint"`; `"off"` asks none). Every live check from 2026-12-10 to 12-14 ran with `"all"`: `painted` on each change, the Floor's screen changing by itself.
  - **What the call does.** Read from the stock 3.80 code with capstone, December 9. `0x2808a060(a, b)`:
    - takes the request lock `0x281752f4` (wrapper `0x28156758`, the RTOS mutex at `0x100891e9`);
    - ORs `a` into the home layer's request byte `0x28175304`, and `b` into the other layer's `0x281752f0`;
    - unlocks (`0x28156980`);
    - tail-calls `0x281568f0`, which gives the render task's semaphore `0x281752e8` (a counting semaphore capped at its maximum, `0x10089391`).

    **It only posts a request.** Nothing is drawn in the caller.
  - **The render task** (`0x28089e60`):
    - waits on that semaphore;
    - takes the view-list lock `0x2817590c`;
    - takes `0x281752f4` only to read and clear the two bytes, and lets it go before painting;
    - paints the topmost visible view of each requested layer, with only `0x2817590c` held;
    - lets go and waits again.

    So the request lock is never held through a paint. A call can't wait on a paint, and a call made mid-paint sets its byte and gives the semaphore: the render task paints once more after the one under way. The whole call is a few microseconds under a lock nobody holds for long.
  - **Why the editor's command task is a safe caller.**
    - The mutex wrapper refuses an interrupt context first. The poke's call runs in the command task's context, the same context in which the save's READ and WRITE stubs take the card's mutex (on the Floor since 2026-11-14).
    - Look A calls `0x2808a061` from the key handler.
    - What must never happen is a call from inside the paint or present path, which already holds the view-list lock. The poke never runs there.
    - **What could go wrong:** the call's few microseconds under the request lock can delay the render task's own short hold of it. Nothing more was found. Neither form has been run from the command task on a Floor yet: that is the checklist's step 1b.
  - **`layer`: `0x2808a061(1, 0)`**, the home layer only, as the stock's keys and Look A ask.
    - `Poke.call` sets only r0, and r1 is left over and not 0, so the call needs a 12-byte stub at `PAINT_STUB` = `0x29F02400`: `movs r0,#1; movs r1,#0; ldr r3,=0x2808a061; bx r3`. That address is free SDRAM:
      - not `floor_emmc`'s stub and results (`0x29F02000..0x29F02080`);
      - not `patch_atomic`'s `0x29F02100`;
      - not the look panel's relays (up to `0x29F02320`);
      - not `BUF` (`0x29F20000` on);
      - far below Look A (`0x29F60000..0x29FA0000`).

      It is in `firmware_map.json` as `live-paint-stub`.
    - The stub goes in by single-byte pokes before the state read, which work without the fast transfer. The read's first window starts at `0x29F00000` and shows it, so it is checked at no extra window. A stub not seen there is never called (`paint_ok`).
    - A Floor restarted without the worker knowing would hold something else at that address. The same is true of the RAM writes themselves: the pipe going away at a restart is what ends the worker (section 5).
  - **`all`: `0x2808a0ad()`**, both layers, called straight: nothing of ours runs, so there is no stub to check.
    - It is `INVALIDATE_ALL`. Calling `0x2808a061` straight would set both layers' bytes too, since r1 isn't 0.
    - `rt_inval.s` ran it from the button task on 2026-11-16: a clean full repaint. The selection outline lost then was the Home press's doing, not the invalidate's.
  - **After each change that wrote RAM**, the worker asks one paint: 4 requests more, said in `live` as `painted`. A change that writes nothing, or only the eMMC (a RAM copy `next-open`), asks none.
  - `floor_look.py paint --paint layer|all` asks one paint and nothing else: the first try at the Floor.
- **Changes that still won't show after a paint** (from the list above). The checklist must pick a change outside these:
  - a category's set A background, when the preset on the Floor has its own background (STB wins) or the Floor is in set B (mode 1);
  - a capture slot's picture, unless the NAM block is the one selected;
  - the chain icons' copy (`ICON_RAM`): drawn only with Focus View off;
  - anything on a block other than the selected one: Focus View draws the selected block's picture and background.

  **A change that must show:** with Focus View open, set A, a preset with no background of its own, and an **Amp** block selected, change the **Amp** category's background.
- **`focus_read: null` in the status before the launch meant "not checked", not "not read".** `status` fills it only with `--full`. Without that it returns early once the manifest from the identify query is good. Then `read_state`'s `ram: live` a minute later is what Nick opening Focus View did: its first paint filled HDR.

## 10. HX Edit follows the Floor (look sync, stage 1)

Nick's decision (December 10, `firmware-tests/LOOK-SYNC-DESIGN.md`): when HX Edit and the Floor differ, **HX Edit follows the Floor**. Stage 1 is editor only.

**The rule** (`gear_follow.follow`, one pure function):
- HX Edit shows the **Floor's names** when its firmware says them (the identify reply's `real` feature: the names the Floor shows as it answers, kept in `floor-seen.json` as `firmware.names`).
- HX Edit shows the **Floor's gear pictures** when a reading can be trusted: the Floor's own manifest (checksummed; with `status --full` also checked against the store header), or a send from this PC that just finished. Never a stale manifest, a send stopped part way, or a Floor without a picture store.
- Names and pictures follow separately: a Floor can have real names with 3D pictures.
- Where the Floor's side isn't known, HX Edit shows the library's own **Show gear as** (`showGearAs`), as before.
- The library's choice is never overwritten. Where it differs from the Floor, Art packs shows it as waiting: pictures need a picture update ("about N min"), names are changed on the Floor (Global Settings > Unbound > Model Names, Default or Real, at once; on firmware without that page they come with the build).
- If the Floor has a real-gear pack this PC hasn't downloaded, HX Edit keeps the 3D renders and Art packs offers the download "to match".

**Where the Floor's last state is kept:** `floor-seen.json` in the library folder, the reading Art packs already keeps. It now has a `gear` entry (`{pictures, at}`). A reading that didn't reach the Floor (not connected, busy, an error) keeps the last one, the same way it already keeps the firmware facts. So the next start matches the Floor it last saw, even before the Floor is read again.

**At start** (`start-hx-edit-nam.pyw` `start_gear`, `gear_pictures`, `name_gear`):
- The pictures go into HX Edit's copy from the last reading, while this start's reading runs on its own thread. They are patched again only if that reading says otherwise.
- The names are put in once that reading is in. `prepare_copy(names=False)` leaves them to the launcher, and renaming two msgpack files is quick.
- `res/gear-names.json` records which names the copy holds and HX Edit's own names for the models it renamed.

**While HX Edit runs**, a new reading (Check the Floor again, a send that finished, a download that finished) can change what HX Edit should show. `follow_floor` handles it:
- **Live:** the Workbench and Focus Mode get their catalog again (`FocusView.show_gear`): the Floor's pictures, and the Floor's names over the copy's (`nam_catalog.names_overlay`; the player's own `custom-names.csv` names always stay).
- **At the next start:** HX Edit's own block list, chain pictures and model names are its own files. The panes say once, for a moment, "HX Edit will match your Floor at its next start.", and Art packs keeps that line while it is true.
- **Model Names** (Global Settings > Unbound, firmware from hx-unbound-floor #117) switches the Floor's names without a restart, and its identify reply follows (`line` in `feat` becomes `real`).
  - Changed on HX Edit's own Floor settings page, or by Restore there: HX Edit follows at once, as above (`settings_changed`, `floor_send.note_names`).
  - Changed on the Floor itself: HX Edit isn't told. It keeps the old names until its next reading: Check the Floor again, its close, or its next start.

**The "Real gear names" switch** (the HX Unbound menu and the Workbench's menu): while the Floor's firmware says its names, the switch shows those names and changes nothing. The panes then say "Names follow your Floor. Change them on the Floor: Global Settings > Unbound > Model Names." (`gear_follow.names_note`: on firmware without that setting, "They come with its firmware."). With no Floor names known, it works as before: it changes `realNames`, from the next start. Show gear as in Art packs still sets the library's own choice.

**What each Change look tab says** (`floor_packs.js` `tabNote`, under each tab in Focus Mode and the Workbench):

| Tab | Live look on | Live look off |
|---|---|---|
| This block | Only in HX Edit for now. Your Floor shows the preset's look or the default. | (the same) |
| This preset | On your Floor at once. It stays there even if you don't save the preset. | On your Floor when HX Edit closes. It stays there even if you don't save the preset. |
| Defaults | On your Floor at once. | On your Floor when HX Edit closes. |

A preset's own background is a scene table entry (`floor_send.stored_scenes`). The live plan writes the scene table's changed bytes into the Floor's RAM copy (`STB`, `ram_writes`) and then saves it: it shows at once and is kept at once, not at Save preset. That is stage 1, and it is still what happens with Floor tools older than contract 6. Stage 2 (section 11) makes it wait for Save preset, and the This preset and This block rows change.

**"Save for the Floor" is gone** from Focus Mode, the Workbench and the old Floor look page. It wrote `floor-store.json`, which nothing in HX Edit reads. `floor_store.write_for` stays for `floor_store.py --library` (the offline command line).

Tests: `tests/test_gear_follow.py` (the rule for every choice against every Floor state, a Floor whose side is unknown, a missing pack, a firmware without real names, the kept reading, the copy's names and the panes' names, the pane drawing its catalog again), and in `tests/test_workbench_floor_send.py`: `packs_state`'s `follow`, Art packs' words and `tabNote`.

## 11. A preset's own look waits for Save preset (look sync, stage 2)

Nick's rule (December 10: "Yes, wait for Save"):
- The defaults (the Defaults tab) are the Floor's own. They are kept at once, as before.
- A preset's own look belongs to the preset. It is a draft until the preset is saved: shown in HX Edit and on the Floor's screen at once, but not on the Floor's card. Save preset keeps it. Leaving the preset unsaved drops it: HX Edit and the Floor's screen go back to the saved look.
- The whole `presetLooks` entry is the draft: the preset's background and its blocks' own looks. The blocks' looks are still HX Edit only, but they never outlive a discard.

**Two looks, not one** (Floor tools CONTRACT 6, `floor_look.py live`). A look ask can carry two store files: `input`, the look shown, and `saved`, the look the card must hold.
- `live_plan` works out both. RAM follows the look shown: the writes are diffs against the RAM copies the state holds. The save follows the saved look: the sectors are composed from the eMMC copies and the saved look's bytes, never from RAM, and `saved_as` still checks the card against the state's eMMC copies.
- So every case is the same path:

  | Case | RAM | Card |
  |---|---|---|
  | A draft change | written (and painted) | nothing: no save is due |
  | Save preset (saved becomes the shown look) | nothing: RAM already shows it | the scene table's two sectors |
  | Discard (the shown look back to the saved one) | written back | nothing |
  | A default change with a draft open | the default, the draft kept | the default only: the draft does not ride along |

- `live` says `draft: true` while the two differ. `saved` and `waiting` are unchanged: they are about the card, which is what "saving" means.
- A RAM copy read late (`_catch_up`, Focus View opened between the change and the save) gets the look shown, the draft included.
- An ask without `saved` is one look, as before. An editor with older tools sends no `saved` and keeps stage 1.

**Read-only check:** `floor_look.py scenes` reads the scene table on the card and in Focus View's RAM copy (two peek windows, nothing written) and lists the presets where they differ. The live checklist uses it (`firmware-tests/LOOK-SYNC-CHECKLIST.md`).

**The editor:**
- **Settings:** `presetLooks` holds the saved looks, unchanged. The draft is kept apart in `presetLookDraft`: `{"key": "<setlist>:<preset>", "look": the whole entry as changed, or null when the preset's look was taken off}`. There is one draft at a time: only the loaded preset's look can be changed. Old settings files have no draft.
  - `focus_view.shown_looks` puts the draft over `presetLooks`. The panes draw that, and changes are made on it (`draft_change`).
  - `stored_scenes`, `store_contents` and everything that writes the card (the close's look, Apply now, a send) read `presetLooks` alone.
  - A change back to the saved look leaves no draft.
  - A default change with a draft open changes `presetLooks` as before, and the draft follows the default the same way (`tidy_looks`).
- **Save and discard:** `nam_view.js` keeps a look round of its own (`noteLookRound`, `lookSaved`) beside the version slots' round, and sends `{"type": "presetRound"}`. The launcher's `preset_round` hands each message to `focus_view.draft_round`, which decides.
  - The look round follows every read of the loaded preset's header, whether or not its IR slots can be read. A preset whose slots can't be read still ends its round when another loads.
  - `kind: "loaded"` says which preset is loaded. The launcher keeps it (`look_loaded`).
  - `kind: "discard"` is sent when another preset loads without a save since the round began. That covers a preset change in HX Edit or from the Floor's own switches. The draft is dropped.
  - `kind: "save"` is sent once HX Edit's save is read, with `key` (where it was saved, from the header alone), `name` and `from` (the preset that was loaded). While a save is being read, the round waits for it: after Save As the header shows the new place before the save is read, and `from` must still be the preset saved.
  - The draft is kept only when the save's `from` and the launcher's `look_loaded` are both the draft's preset. It moves into `presetLooks` under `key` (`draft_saved`). After Save As that is the new place, and the preset left behind keeps its own saved look. A save whose place couldn't be read (`key: null`) keeps it under its own key.
  - Anything else drops the draft: a save of another preset, or a round that says another preset is loaded. A draft is never saved under a preset it wasn't made on. (Review of e9fbb4e: with the old detector, a preset whose slots couldn't be read never ended its round, and a later save of another preset said it came "from" the draft's preset.)
  - Then the panes get the looks again, Art packs its state, and the live look its change: the saved look on the card, or back on the screen.
- **Close and start:** HX Edit closing with a draft is a discard (`drop_look_draft('close')`). A draft left by a crash is dropped at the next start (`drop_look_draft('start')`), so it is never taken for saved.
  - While the live look has a draft on the Floor's screen, `floor-look-draft.json` says so (`floor_send.note_draft`). The close's look over USB (`apply_look`) then runs even with nothing to save. It writes the saved look's RAM bytes, so the screen goes back.
  - The live look's worker ends with HX Edit (its pipe goes), so the close is the only moment to put the screen back.
- **Older Floor tools** (contract below 6, `floor_send.drafts_on`): no draft is made, and stage 1's behaviour and words stay. With no Floor tools at all, drafts are on: nothing goes to a Floor, and the look still waits for Save preset in HX Edit.

**What the user sees.** On its own, changing only a look doesn't mark the preset changed in HX Edit (no yellow dot by the preset's name). Look sync's mark below does that now (`lookMarksPreset`, on by default); the words carry it too (`floor_packs.js` `tabNote`, the `draft` chip):

| Where | Draft open | No draft |
|---|---|---|
| This preset, live look on | On your Floor now. Save the preset to keep it. | Saved with the preset. |
| This preset, live look off | Save the preset to keep it. On your Floor when HX Edit closes. | Saved with the preset. |
| This block (no block table: section 12) | Shown here only: your Floor's firmware can't show a look for one block. Save the preset to keep it. | Shown here only: … Saved with the preset. |
| This block, block table, live look on | On your Floor now · save the preset to keep it. | On your Floor · saved with the preset. |
| Defaults | On your Floor at once. / On your Floor when HX Edit closes. | (the same) |
| Chip (where it would say Floor up to date) | **On your Floor** · save the preset to keep it (the live look showed it), else **Only in HX Edit** · save the preset to keep it | Floor up to date |

**What the detector doesn't see:**
- **Loading the same preset again** to drop its changes: the round only ends when another preset loads, so the draft stays until then.
- **A save made on the Floor itself, and importing or pasting over the loaded preset:** these were not checked against HX Edit's events. If HX Edit reports them the way it reports its own save or a load, they are covered; if not, the draft stays until the next preset change, which drops it. This needs a live check.

**A look change alone doesn't make the preset changed in HX Edit** (live run, 2026-12-10). Save stays greyed, there is no yellow dot by the preset's name, and nothing warns on leaving, so without the look mark below (`lookMarksPreset`) a draft can't be kept without another change. What the static reading of HX Edit.exe 3.82 found:
- There is no edit-buffer notification or string for a changed or dirty preset. The `EditBuffer_*` names cover parameters, contents, saves, loads and the cursor; there is also `UndoBuffer_Changed`.
- Save (`0x5159b0`, editor vtable +0x118) hands the work to the engine (`editor+0x124`) and checks no changed state on the way.
- The parameter setter (`0x5178c0`) records an undo step for any write with the top flag bit set, through the undo buffer at `editor+0x270` (`0x291700`), and no equal-value check was seen before it. The undo clear (`0x291b20`) posts a notification of its own.
- So HX Edit's changed state most likely follows its undo history, but that is not confirmed. A knob nudge (one undo step) made the preset saveable in the live run.
- HX Edit runs a menu command, Save Preset (32779, Ctrl+S) included, only when the command is enabled (below). The Workbench's Save button sends Ctrl+S and is never greyed.

The first live try (2026-12-10, `e8ae8e7`) wrote the shown snapshot's own name back unchanged. It added no undo step (`undo: [0, 0]`), and Save stayed greyed. The same run showed where the changed state lives: a knob nudge moved the undo position to 1 and Save lit up; Ctrl+Z back to 0 greyed it again. A second static read explains the first result and gives the next lever:
- The undo buffer at `editor+0x270` keeps one pending record. Its commit (`0x291dc0`, called by the setter and by undo-close) throws away a single write whose value didn't change (`0x867e00`): that is why the same-name write left nothing.
- Undo-open (+0xd4, `0x4ffa80`) with the top bit puts a group record (type 0xa) there. Undo-close (+0xd8, `0x5044b0`) commits it even when nothing was written inside: the position moves on by one and `UndoBuffer_Changed` is posted. The close also ends the engine's batch (`0x885e00(0)`), as every grouped change here already does.
- The Edit menu's state is asked command by command (`0x9b5c40`: id → HX Edit's command number, `0x9b6640`; Save Preset 32779 → 0x64). Undo/Redo answer from the undo buffer (`0x81bd20`). I did not find who answers 0x64, what decides the yellow dot (`HXPresetNameViewController`?), or the leave warning. The live run says they follow the undo position too.
- Save itself (`0x5159b0`) checks no changed state, but HX Edit's menu command sender (`0x35d890`) asks first whether the command is enabled and drops it without a word when it is not. For Save Preset (`0x1fa250`, command 0x64) that is the editor's changed state (vtable +0x5c, `0x511c80`): one byte of the edit buffer, which the yellow dot asks too. The empty step's undo open and close do not set it (static study of HX Edit 3.82, 2026-12-28; the same step for the metronome's values was live not saved, 3 of 3). A save that does run is seen by `nam_view.js` (`EditBuffer_PresetSavedToDevice`), and `lookSaved` / `draft_round` keep the look.

Look sync stage 2, on by default since 2026-12-11 (the live try of `82b5c0a` passed, 16:46-16:48): `"lookMarksPreset": false` in settings.json turns it off (`focus_view.look_marks_on`). A look change then shows as unsaved in HX Edit (Save lit, the yellow dot, the warning on leaving) and Save preset keeps it, with no knob nudge first:
- When a look draft is made on the loaded preset, `target_binding.markChanged` opens and closes one EMPTY undo step. Nothing is written, so nothing reaches the Floor's edit buffer. Live (2026-12-10, `c8a2f43`): `undo: [0, 1]`, `canUndo: true` every time; Save lit, the yellow dot showed, HX Edit warned on leaving, and Save kept the look (`lookDraft saved`, then the card).
- **An Undo or Redo of that step sends the whole preset to the Floor.** Each one was a burst of 33-38 frames from HX Edit, 16 of them full-size (504 bytes), in one second, and the Floor then showed the preset as changed. An Undo of a knob step sends one 39-byte frame (run 3, 20:13:43). So the mark is never taken back by HX Edit's Undo.
- If the draft goes away on the same preset (the look set back to the saved one), the mark is taken back by HX Edit's own undo clear (`target_binding.clearUndo`: `0x291b20` on `editor+0x270`, the call a preset load makes). It empties the history, keeps the position (live 2026-12-11 00:14: `undo: [1, 1]`, then can undo false, can redo false, position 1; the next mark was `[1, 2]`, which is right: the mark is counted from where the position stands), sends nothing and posts the undo buffer's change. It forgets every step, so it is used only when the mark is HX Edit's whole history (`focusLookClear`): nothing to undo before the mark (`alone`, read just before it), nothing to redo, and the mark the step to undo now. Otherwise the mark stays: the preset is one the player can save or leave, and HX Edit warns on leaving even though the look is back to the saved one.
- A save keeps HX Edit's history and its position (live, 2026-12-10 21:52: still 1 after Save, Undo still lit). Leaving the preset drops the step with the rest of the unsaved preset.
- **The Workbench's unsaved dot and its note follow the mark.** The Workbench calls a preset unsaved when HX Edit's undo position is not where it stood at the load or at the Workbench's own Save (`workbenchUnsaved`), and keeps a note of it in settings.json (`workbenchUnsaved`, key and chain word) so a preset left unsaved keeps its dot after a restart (leftovers 2026-12-04).
  - Live (2026-12-10): 3:2 got a look-only mark (position 0 → 1) and was saved with HX Edit's own Save. That Save keeps the position, and the Workbench moved its mark only on its own Save, so it went on calling 3:2 unsaved and kept the note. The chain never changed, so the note still matched at the next start and the dot came back on a saved preset. The clear un-mark keeps the position too, so it left the same dot and note.
  - Now `focus_view.js` adds `state.lookMarks` once the first look mark is made (null until then, so with the flag off nothing changes): the mark `{key, at, from}`, HX Edit's last save of the loaded preset `saved {key, at, n}` (from `tone_view`'s `EditBuffer_PresetSavedToDevice` time, with the position read at the next reading; trace stage `look-saved-at`), and the last clear un-mark `unmarked {key, from, to, n}`.
  - The Workbench moves its mark to a save's position, and to an un-mark's only when its mark stood at the look mark's `from` (`workbenchLookMarks`). A preset whose only unsaved change is the look mark (the page's mark at the look's `from`, the position at its `at`) still shows the dot in the session but gets no note (`workbenchLookOnly`): the draft never outlives the session, so at the next start the preset is as saved. A real change before or after the mark keeps its note as before.
  - A note already written by the earlier build stays until the Workbench's own Save on that preset, or until another preset is loaded (from anywhere). HX Edit's own Save does not clear it.
- **HX Edit's Undo and Redo drive the look.** Live, an Undo took the yellow dot and Save away but left the draft and the Floor's background, so a draft stood that HX Edit said couldn't be saved. Now, from the first mark on, `focus_view.js` hooks HX Edit's own Undo (`0x51aaf0`) and Redo (`0x514bb0`), however they are asked, and compares the undo position before and after each with the mark (`focusLookFollow`):
  - An Undo that starts at the mark takes it back. The draft is parked (`presetLookParked` in settings.json, `focus_view.look_follow` "park"): not saved, not shown, so the panes and the Floor's screen show the saved look again (the live look).
  - A Redo from just before the mark back to it brings the parked draft back as the draft ("restore"), shown again.
  - The parked draft is dropped ("drop") once HX Edit can redo nothing (a new edit after the Undo, a save, a load: `focusLookForget`), or another preset is loaded. A new look draft, a save or discard round, the close and the next start drop it too.
  - One mark covers every look change since the saved look, so one Undo takes all of them back, and one Redo brings all of them back. Fine for now.
  - How each Undo and Redo is seen. Live (2026-12-11 00:14, `afccce6`), the page's Undo and Redo never reached the hooks, so no `look-follow` line came, the draft stayed and the Floor kept the new background. HX Edit's own Undo and Redo (Edit menu, Ctrl+Z, its toolbar) all go through the editor's `vtbl+0xdc` / `+0xe0` (`0x51aaf0` / `0x514bb0`, each only `editor+0x270`'s undo or redo; nothing else in the binary calls those). But the page's buttons call that entry from the script itself (`target_binding.undo` / `redo` on HX Edit's UI thread), and Frida does not run hooks for the script's own calls. Now:
    - the hooks follow HX Edit's own Undo and Redo (`via: hook`);
    - the page's Undo and Redo are followed where they run, with the position before and after (`via: page`);
    - each reading checks the position too: when it has gone from the mark to below it with something to redo, that is an Undo however it was asked, and the draft is parked (`focusLookCrossed`, `via: position`). Only that way down: a move up to the mark is a Redo or a new edit, and the position can't tell them apart, so a Redo still needs the hook or the page. The hooks stay for that reason.
    - every decision is traced as `look-follow`, `event: none` included, with `what`, `via`, `from`, `to` and the mark (`at`, `from`, `parked`). A hook called on another editor is traced as `via: hook-other-editor`.
  - **The page's Undo and Redo of a mark that is HX Edit's whole history don't use HX Edit's Undo.** Live (2026-12-11 12:56), each Undo or Redo of the mark took 1.3 to 4 s and sent the whole preset (33 to 36 frames), and the Floor then showed the preset changed until the save. Now, when the page's Undo finds the mark alone (nothing below it, nothing to redo, the position at the mark), the mark is taken back by HX Edit's undo clear, which sends nothing, and the draft is parked (`focusLookSilent` "clear", trace `look-follow park via: page-clear`). The page's Redo then makes the mark again and brings the draft back ("remark", `restore via: page-remark`), while the position is still where the clear left it.
    - HX Edit itself has nothing to redo then, so `state.lookRedo` keeps the Workbench's Redo button lit (Focus Mode's Redo is never greyed). The Workbench's dot follows the clear as it does an un-mark.
    - The draft parked this way is dropped by a new edit (the position moves), another preset, or a save (`look-mark-forgotten why: saved`).
    - A mark with other steps, or HX Edit's own Ctrl+Z and Edit menu (`via: hook`), still use HX Edit's Undo and Redo and still send the whole preset. HX Edit's own Redo can't bring back a draft parked by the page's clear: HX Edit has nothing to redo.
  - When HX Edit's own Undo or Redo is used, the user's Undo has taken the look back: the draft is parked, not gone, and no `unmarkLook` is sent, so it can't fight the un-mark above.
  - Why an Undo of the mark took 4 s (live 12:56:39 to :42, call 3959 ms; 4003 ms the night before): not a timeout. HX Edit sends each 504-byte frame and waits for the Floor's 8-byte reply, and with the test proxy those replies reached HX Edit only on its ~200 ms cycle of cancelled reads (`WinUsb_AbortPipe on the IN pipe` in `proxy-look-sync-6.log`), about 16 frames at about 200 ms each. The faster ones got their replies sooner. Harmless (every frame went through, 0 bad lines), only slow. The silent path above avoids it for a mark that is the whole history.
  - **HX Edit's Save stays lit after the clear** (position 1, empty history). Save went grey at position 0 after an Undo, so it seems to follow the position against where the preset was loaded or saved, not the history. But that comparison wasn't found: the undo buffer's own functions near Undo only save and restore its history, and a preset load calls the clear and nothing next to it that stores a position. Writing `editor+0x294` back is not safe (the next step is written at the position + 1 in a ring of 33 records), so it is left: a lit Save on an unchanged preset is tolerable. The page's silent Undo leaves Save lit the same way.
- `trace.log`: `lookDraft mark` (asked), then `toneTrace` with stage `look-mark`, `undo: [before, after]` (after should be before + 1), `canUndo` (should be true) and `alone`; later `look-unmark` (`canUndo` after it should be false) or `look-unmark-skipped` (with `mark` and `can`). Undo / Redo: `toneTrace` stage `look-follow` (`event` park / restore / drop), then `lookDraft follow` (`done` true when settings changed); `look-mark-forgotten` (`why`) when the mark is let go.

**The firmware** (`m4/focus_emmc.s`): Focus View reads the store header into `HDR` and the scene table into `STB` once, on its first call after the Floor starts (`fe_state` / `fe_sbstate`: 0 → 1 or 2, never reset while it runs). Nothing reloads them while HX Edit runs, so a draft stays on the screen until a save, a discard or a restart.
- A restart reads the card, so the screen then shows the saved look and the draft is gone from it. The worker notices only when it reads the Floor again: at its next save (`stale`), or when HX Edit asks it to after a reconnect (`forget`). Even then the draft isn't put back until it changes again, and HX Edit and the chip may say "On your Floor" while the screen shows the saved look. This is a known gap, the same as stage 1's after a restart.

## 12. A block's own look on the Floor (per-block looks)

A block's own look inside one preset (`presetLooks[...].blocks`) reaches the Floor through the firmware's **block table**
(hx-unbound-floor `docs/PICTURE_STORE.md` "The block table", `block_look.py`): 6 sectors at `0x45fff8`, and a RAM copy at
`0x29902400` that Focus View reads once a boot. The order on Focus View, last wins: the model's own scene, the preset's,
the block's entry.

- **When it goes.** `floor_send.blocks_on`: Floor tools of contract 7 or later, and the last reading of the Floor says its
  firmware has the table (identify `"blk"` in `feat`, with art packs; never read from `ver`). Then the store file carries `assign.blocks`
  (`floor_send.stored_blocks`): `{"<setlist * 128 + preset>": {block: {"scene" | "default": true, "picture"}}}`. A
  model's picture goes by the model that shows it (`model:<symbol>`, `focus_view.picture_symbols`).
- **A draft like the preset's.** A block's look is part of the preset's draft (`draft_change`); the live look's two
  looks carry `blocks` too (`floor_live._shown`): the RAM table shows the draft, and the card gets it at Save preset.
  Undo, Redo and the mark are the preset's.
- **"Amp default"** inside a preset with a background is `{"default": true}`, the table's `0xfe`: the block keeps the
  default for its kind. Without a preset background it says nothing and is not kept (`tidy_looks`).
- **The panel** (v2, Nick's layout of 2026-12-12). Focus Mode and the Workbench have the same panel: one question, one
  grid. The header has the block, its kind and the preset, the Floor's one status line and one **Art packs** button.
  Under the preview: "Background: <name>" and "Picture: <name>", each with where it comes from. Then **Background |
  Picture**, **Apply to** one level (**This block**, **Whole preset**, **Every <kind>**, each with its value, the one the
  Floor shows marked "· showing"; a picture has This block only), a hint, and one grid that sets the value at that
  level. Its first tile clears it (Follow the preset / No preset background). "Clear every look in this preset" shows
  under the grid for Whole preset when the preset has block looks. The words are `floor_packs.js` `lookWords`. One
  status, said once: the chip says whether the Floor is in step (with a draft open, "On your Floor · save the preset to
  keep it"); the footer says only what a change at the chosen level needs, and nothing while the chip already says it
  (`lookWords.note`).
  `{"default": true}` (a block on its kind's default in a preset with a background) has no control in this version.
- **Without the table** (older firmware or tools): nothing of it is sent, the RAM at `0x29902400` is never written, and the
  panel's footer says "Shown here only: your Floor's firmware can't show a look for one block."
- **Limits.** 383 block looks across all presets: the tools refuse more (`block-table-full`) and write nothing. A look is
  tied to the preset's place, as a preset's background is. Two blocks of the same model in one preset share a look. Look
  A's own tiles don't follow a block's picture.

## 13. Preset numbers: a preset's look goes to that preset

Bug found on Nick's Floor on 2026-12-15: a preset's own look did not show on a preset that had been moved within its setlist, and could show on another one. HX Edit names a preset by its place in the setlist (the loaded preset's header, a load, a rename). The Floor keeps each preset under a number of its own, and the firmware looks a preset's look up by that number (the word at `0x281ee64c`, hx-unbound-floor `docs/PICTURE_STORE.md`). The editor sent `setlist * 128 + place`. The two agree until presets are moved: the number stays with the preset. Example: BFDRI at setlist 3, place 27, is number 412; the editor wrote 411.

The fix (`floor_presets.py`):
- **Where the numbers come from.** The Floor's preset list (librarian command `0x01`) has one entry per place, in HX Edit's order, each keyed by the preset's number. HX Edit reads the same list but keeps only the places, and the link bridge carries only reads and pokes on the editor service, so the editor reads the list only while it holds the USB link itself: at the start's and the close's look change (`apply_look`), and in the send window before Send to Floor or Apply now (`run_tool`). Each reading is kept in `floor-presets.json` next to the library; the live look uses the last one while HX Edit holds the link.
- **What a look keeps.** `presetLooks` stays keyed by place (what HX Edit's header says), and each look also keeps `floor`, its preset's number, once a reading has said it. At each reading every look moves to the place its preset has now (`rekey`), so HX Edit shows it on that preset again. A look made before this fix gets its number from its place when the name there is the look's, else from the only place with its name.
- **What goes to the Floor.** A look goes under its preset's number, and only while the preset under that number has the look's name: the rule Change look's panel already follows ("A look was kept at this number for …").
- **When the number is not known** (no reading of that setlist yet, or another name at the look's place, as after a move made with HX Edit open), the look is left out of what goes to the Floor. It shows in HX Edit only until the next reading (the close's look change at the latest). The editor never sends a number worked out from the place.
- **What a wrong number left on the Floor.** The Floor tools write the whole scene table and block table from the editor's maps, so the next look change after a reading clears every number no look names, 411 included.
- **A save or a rename the editor sees.** A save or a rename keeps the Floor's number (setlist 3 place 27 was 412 both as "tew Preset" on 2026-12-08 and as "BFDRI" on 2026-12-15). So when HX Edit saves a preset (Save, or Save As onto a place) or the Workbench renames one, the kept reading takes the new name at that place and keeps its number (`note_name`). The preset's look then goes to the Floor at once, instead of after the next reading. This happens only for a save or rename the editor saw, never for a name that merely differs, because a different name can also mean a move. It also happens only while the kept reading still matches HX Edit's own Presets list at every other place; a preset moved since the reading shows up there. For a save in place and for the Workbench's rename, a look kept under the place's old name takes the new name too. A Save As onto a place does not take over the old preset's look.
- **Not knowing never clears.** While a preset look's setlist has never been read, and the look keeps no number, no look change goes to the Floor (`held_back`). This covers the start, the close, Send to Floor, Apply now and the live look. Sending then would rewrite the tables without that look and clear it on the Floor. The Floor tools have no "leave the preset tables as they are" option, so the change is held back instead, and the tables on the Floor stay as they were until a reading works. The send window says why (`numbers-unknown`); the live look leaves the change for Apply now or the close.
Not covered: two presets with the same name swapped with HX Edit open, before the next reading (the name check can't tell them apart); a look made with HX Edit open on a preset moved in the same session waits for the next reading; a rename made in HX Edit's own Presets list (not a save) is not seen, so that preset's look waits for the next reading.

## What is built, and where

**Floor tools** (hx-unbound-floor, branch `claude/live-look` on `claude/link-pipe-pace`):
- `floor_look.py live` is the worker. `--once` reads, applies one change, saves and ends.
  - The functions: `read_state`, `live_plan`, `_bulk_runs`, `live_write`, `live_save`, `_catch_up`, `Live` and `live()`.
  - It takes `{"do": "look" | "save" | "forget" | "quit"}` on stdin. A look carries `look` (the editor's hash for it) and `input` (that look's store file, `floor-live-<hash>.json`). The worker reads the file when it gets to the ask, so a later change can't be read in place of this one.
  - Its events: `state`; `live` and `saved`, each naming the `look`; `error`, whose whys include `stale`, `stale-again` and `save-failed`, the last with `written` and `not_written`; and `gone`. `live` and `error` carry `not_saving` once saving has stopped.
- `floor_emmc.write_many`: the chain (`CHAIN`, `link`, `ok`, `SAME`, `DIFFER`), `NotWritten` and `WriteFailed`. `floor_look.saved_as` is what the save checks.
- `store_input.CONTRACT` is 5: `live --paint` / `--hold`, and `floor_look.py paint`.
- The paint (`paint`, `paint_stub`, `paint_once`, `PAINT_STUB`, `PAINT_CODE`) and the kept stream (`Live.release`, `_link`, `held`, `idle`, `_next`).
- `floor_look.py look` is unchanged for the no-bridge path.
- Tests:
  - `tests/test_floor_live_look.py`, 50 tests on the USB stand-in (which counts windows and requests) and on the simulated Floor behind the pipe. They cover:
    - the cut between RAM and eMMC;
    - a restart before the save;
    - a stale state after a restart nothing reported;
    - a card written since the read;
    - a failed span stopping the rest;
    - the one stale retry;
    - no retry after a failed write, and changes going to RAM after it with no read;
    - saving stopped after a failed check read, a failed window, or `stale-again`;
    - no paint unless asked;
    - `all` and `layer` after a change that wrote RAM;
    - a `layer` stub not seen in the read's window never called;
    - `paint` alone;
    - two quick changes on one stream, each on its own without a hold, and a kept stream let go when its hold is over.
    - a change asked at each step of a save (section 3).
    - the pause between the save's windows;
    - looks named in `live` and `saved`.
  - `tests/test_floor_emmc_chain.py`, 12 tests: the chain as Thumb code under unicorn, with READ and WRITE answering 512 a sector. They are skipped without unicorn. The firmware's own emulator tests (`helix-floor/floor/test_*.py`) answer reads with 512 a sector too.

**Editor** (this repository, branch `claude/live-look` on `claude/link-bridge-editor`):
- `src/floor_live.py` (`LiveLook`, `wanted`, `chip`).
- In `floor_send.py`:
  - `packs_state(live=)` with the `live` / `live_state` keys;
  - `FloorActions.live`;
  - `hand_over` releases the worker first.
- `floor_packs.js` has the chip words.
- `floor_send_window.pyw` has `missing_words`.
- `start-hx-edit-nam.pyw`: the watcher thread, `floor_live_change()` after both Change look handlers, and `live_stop` at the session's end.
- `LiveLook` names each look by its hash and gives it its own store file. It marks applied exactly the look a `saved` names. It asks the worker again for a look equal to the applied one while another is on the Floor or waiting to be saved. It holds back, then stops, a worker that keeps failing (`BACKOFF`, `GIVE_UP`).
- A look already on its way, the last one asked, isn't asked again. Before this, clicks during the worker's read asked one look two or three times. The asks shared one file, the first answer deleted it, and the next ask failed with an error that had no why (December 9). A file another waiting ask shares (A, B, A) is kept until that ask is answered.
- A look noted `missing` (a capture picture or a background the Floor lacks) counts as settled, like the applied one. It isn't sent again at every click that leaves it as it is (nine times on December 9, 0 requests each).
- A `live` with `not_saving` keeps the phase at error and marks nothing applied, so the chip stays on Apply now while changes still go to the screen.
- The trace's `liveLook` error lines carry the worker's `code` and `message`.
- `paint_args`: settings.json `"livePaint": "layer"` or `"all"` passes `--paint` to the worker, with tools of contract 5. Unset means `"all"` (`PAINT_DEFAULT`, since v0.9.0); `"off"` or any other value asks none. `start()` deletes the files of the asks a worker before it left unanswered.
- Tests: `tests/test_floor_live.py`, 25 tests.

**Only designed, not built:**
- The firmware's small read (section 5).
- The classic Floor look page (`tone_preview.py`'s own `FloorActions`) doesn't start the live look. Only the Workbench and Focus Mode panes do.
- Windows PnP device notices (`device_connection_watch.py`) as a second restart signal. The pipe watch and the save's check cover it.

## Live checks still owed

Each of these needs Nick's yes in that session: `firmware-tests\LIVE-LOOK-CHECKLIST.md`.
- The real request time with HX Edit busy.
- That the pipe really goes when the Floor restarts (the proxy's `WinUsb_Free`).
- That a `write_many` save holds HX Edit no longer than a window, with `LIVE_GAP` clear between its two.
- That the chain runs on the Floor as it does under unicorn. The first run, on December 9, stopped at the gate (READ gave 512); this version's first live save is the next one. What WRITE returns, and READ for more than one sector, are still unknown: any value of 0 or more passes the gate.
- `layer` from the command task (checklist step 1b). `all` passed on 2026-12-10 (step 1b, 125 ms) and on every change of the runs since, so it is the default.
- That a following change on a kept stream takes under 100 ms.
