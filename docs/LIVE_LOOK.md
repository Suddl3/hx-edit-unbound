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

A small request through the bridge took about 1.6 ms on December 9. Writes are paced at half duty, so each one is followed by an equal pause. That makes a change about 5 requests × 3.2 ms ≈ **16 ms on the link**. The worker adds about 20 ms of its own: reading the file and resolving the catalog, about 9 ms each for `bg_store.categories()` and `art_map.build()`. So a change is on the Floor about 40 ms after the click, and Focus View shows it at its next paint. Without the developer file there is no fast transfer. Changes still go live byte by byte (up to about 1 s for an amp change), but they can't be saved (see section 7).

## 3. The save: after the change, quick changes together

The latest change replaces the one waiting. Its spans are computed against the eMMC as it was last saved, so a single save always holds every change since. A save starts `SAVE_QUIET` (1.5 s) after the last change, and no later than `SAVE_LATEST` (6 s) after the first, so a long run of changes still gets saved. A change back to what is already saved cancels the save.

The save is `floor_emmc.write_many`: **two peek windows for the whole save**. Today each eMMC write takes three: the stub, the data, then the result.
- Everything goes into the buffer (`BUF`, `0x29F20000`, below Look A) in one bulk send:
  - every span's data;
  - the bytes the state says the card holds now (`saved_as`): the picture store header's first sector, which says which store it is, and every sector about to be written;
  - room to read those into;
  - the check routine (`SAME`, 14 Thumb instructions that compare two buffers word by word);
  - a **chain** of links (`CHAIN`, 14 Thumb instructions and 6 literals each);
  - the result words.
- One window shows all of it, checked against what was sent, **before anything is called**. If anything didn't arrive intact, nothing runs and nothing is written. On a restarted Floor the bulk send is dropped, so this is also what catches a missed restart. Nothing is ever called before this window. Calling a read stub first, before anything is verified, could jump into whatever a restarted Floor holds there.
- Then the chain runs, link by link:
  - each expected span is read back from the card;
  - the check compares them with what the state says;
  - each span is written.
- **A link runs only when the one before it gave 0.** A link first loads the previous link's result word. Unless that word is 0, it returns at once and leaves its own result PENDING. So:
  - a card someone wrote since the state was read gets nothing written: `NotWritten`, why `changed`. Without this check, the save would put the state's old copies of those whole sectors back;
  - a span that fails stops every span after it: `WriteFailed`, which says which spans were written. The manifest is the last span, so it is never written after a header write that failed.
- `LIVE_GAP` later, one window reads every result.

The bounds are `write()`'s own: sectors from `WRITE_LO` up, the buffer below Look A. Today's `fm.write` reads the manifest back from the eMMC. Here that read is left out: the check before anything runs and the result words cover it. The chain is tested twice:
- as real ARM Thumb code under the unicorn emulator (`tests/test_floor_emmc_chain.py`: the gate, the literals, the check, and a failed span stopping the rest);
- through the simulated Floor, which runs the chain from the bytes the tool sends.

So a save is about 4 s in the background: 2 windows, `LIVE_GAP` apart. Its event is `saved`, naming the look it saved. The editor then marks that look applied (`floor-look.json`), as a finished Apply now did.

**When a save fails:**
- **The buffer didn't arrive intact, or the card changed (why `stale`).** Nothing was written. The worker reads the state again and applies the same look once more. That retry is from what it read at the change, not from the file again. If that save is stale too, the error is `stale-again` and there are no more tries until the next change: the editor shows today's chip with Apply now.
- **A write error, a link that didn't run, or a read for the check that failed (why `save-failed`).** The error lists the spans that were `written` and `not_written`. The worker reads the state again only when the next change is asked, and doesn't try again by itself. So a card that keeps failing costs nothing more than that one save. The look stays pending, and the editor shows today's chip with Apply now.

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
- **The save:** two windows, `LIVE_GAP` apart (`write_many` pauses before its results window), at most once per burst of changes and at least 1.5 s after the last one. A third window, `LIVE_GAP` later, when a RAM copy was **next-open**. A stale save adds one state read (three windows) and one more save, once per change. A failed save adds nothing.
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

- **The send window's wording fix** (`floor_send_window.pyw`, `missing_words`). When the look went on but some capture pictures are missing, the window is now titled **The look is on your Floor**. The line reads "Slot 9 keeps its old picture: its capture picture isn't on your Floor yet." and the detail reads "Update your Floor (in Art packs) puts every capture picture there." It used to be titled "Needs Update your Floor", as if it had failed (December 9, part 4). Only when nothing changed (a background missing) does it still say **Needs Update your Floor**, now with "so nothing changed there". Art packs' card says "The rest of the look is on your Floor" while the live look runs.

## What is built, and where

**Floor tools** (hx-unbound-floor, branch `claude/live-look` on `claude/link-pipe-pace`):
- `floor_look.py live` is the worker. `--once` reads, applies one change, saves and ends.
  - The functions: `read_state`, `live_plan`, `_bulk_runs`, `live_write`, `live_save`, `_catch_up`, `Live` and `live()`.
  - It takes `{"do": "look" | "save" | "forget" | "quit"}` on stdin. A look carries `look` (the editor's hash for it) and `input` (that change's own store file, `floor-live-<hash>.json`). The worker reads the file when it gets to the ask, so a later change can't be read in place of this one.
  - Its events: `state`; `live` and `saved`, each naming the `look`; `error`, whose whys include `stale`, `stale-again` and `save-failed`, the last with `written` and `not_written`; and `gone`.
- `floor_emmc.write_many`: the chain (`CHAIN`, `link`, `SAME`), `NotWritten` and `WriteFailed`. `floor_look.saved_as` is what the save checks.
- `store_input.CONTRACT` is 4.
- `floor_look.py look` is unchanged for the no-bridge path.
- Tests:
  - `tests/test_floor_live_look.py`, 28 tests on the USB stand-in (which counts windows and requests) and on the simulated Floor behind the pipe. They cover:
    - the cut between RAM and eMMC;
    - a restart before the save;
    - a stale state after a restart nothing reported;
    - a card written since the read;
    - a failed span stopping the rest;
    - the one stale retry;
    - no retry after a failed write;
    - the pause between the save's windows;
    - looks named in `live` and `saved`.
  - `tests/test_floor_emmc_chain.py`, 7 tests: the chain as Thumb code under unicorn. They are skipped without unicorn.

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
- Tests: `tests/test_floor_live.py`, 18 tests.

**Only designed, not built:**
- The firmware's small read (section 5).
- The classic Floor look page (`tone_preview.py`'s own `FloorActions`) doesn't start the live look. Only the Workbench and Focus Mode panes do.
- Windows PnP device notices (`device_connection_watch.py`) as a second restart signal. The pipe watch and the save's check cover it.

## Live checks still owed

Each of these needs Nick's yes in that session: `firmware-tests\LIVE-LOOK-CHECKLIST.md`.
- The real request time with HX Edit busy.
- That the pipe really goes when the Floor restarts (the proxy's `WinUsb_Free`).
- That a `write_many` save holds HX Edit no longer than a window, with `LIVE_GAP` clear between its two.
- That the chain runs on the Floor as it does under unicorn. The first live save is its first run on real hardware.
- That Focus View shows a RAM change at its next paint, as `look`'s RAM step already does.
