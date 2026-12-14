# Sharing the Floor's USB link with HX Edit

Design note, December 6, 2026. Step 0 (the proxy, offline) is built. Step 1 ran on the Floor the same day and changed the design: see "Step 1 result" and "Next: design B". The option G firmware spike followed the same day, and **passed live on December 7**: with our firmware's second editor port, design A works as built. See "Option G" and "Next: step 2 through the bridge port". **Step 2 passed live on December 7 too**: our tool read from the Floor through the proxy while HX Edit was open and in use. See "Rerun with the pinned proxy" and "What's left to make it real for users".

## The question

Every Floor change made by our tools (Send to Floor, Apply now for a look, a background or a capture picture, Check the Floor again) needs Line 6 HX Edit closed, because HX Edit holds the Floor's only USB link. Can our tools talk to the Floor while HX Edit stays open?

## Answer and recommendation

**Update after option G (December 7).** Our firmware now serves the editor a second time on port `0x03F1` (hx-unbound-floor #53, `NAM_BRIDGE_PORT`), and that passed live on Nick's Floor. So design A is back: our own stream, on our own port, next to HX Edit's untouched three. Design B isn't needed. Next is step 2 with HX Edit open (see "Next: step 2 through the bridge port").

**Update after step 1 (December 6).** The Floor takes one stream per device port. It silently ignores a second SYN to the editor port while a stream is open there, whatever the host address. So design A below (our own stream next to HX Edit's) can't work. The bridge is still possible, but only by sharing HX Edit's own editor stream (design B, in "Next: design B"). That's harder and riskier. Closing HX Edit stays the default path until B is proven. The rest of this section is the original recommendation, kept for the record.

**Yes, with a small bridge inside our own copy of HX Edit.** Put a proxy `WinUSB.dll` (32-bit) next to `HX Edit NAM.exe` in the copy that `nam_catalog.prepare_copy` makes. HX Edit loads it in place of Windows' own. The proxy passes HX Edit's traffic through unchanged. It also opens a local pipe for our tools, sends their frames on the same USB interface and hands back the Floor's replies addressed to them.

Our tools keep their own stream, at a host address HX Edit never uses. So HX Edit's stream sequence numbers, windows and request numbers stay untouched, and HX Edit never sees a reply that isn't its own. The Python side changes only its link class: `UsbLink` gets a pipe sibling, and `Stream`, `Channel`, the 0x4f identify query and the 0x50 peek/poke stay as they are.

Do it in four steps, each one stopping at the first problem: two streams with HX Edit closed, a pass-through proxy, read-only use through the bridge, then Apply now through the bridge (see the plan at the end). The one thing we can't learn offline is whether the Floor takes a fourth concurrent stream. Step 1 answers it with read-only requests.

Estimate: about 1.5 to 2 weeks to production quality on Windows, plus two short hardware sessions with the Floor. macOS needs a separate libusb shim, about 2 to 3 more days.

## How HX Edit 3.82 opens the Floor on Windows

Everything below was checked on this PC by static analysis. It looked at `HX Edit.exe` (SHA-256 pinned in `nam_catalog.EXE_HASH`), the Line 6 driver files, the device registry and the 12 USB captures in the workspace (`build/hx-edit-capture/*.pcap`). Nothing was sent to the Floor.

| Finding | Evidence |
|---|---|
| The Floor shows up as four functions. Interface 0 (vendor class, bulk OUT `0x01` / IN `0x81`) is the editor link and is bound to **WinUSB** by Line 6's signed INF. Interface 1 (audio and MIDI) runs on Line 6's `l6Helix.sys`, and interface 5 is HID. | Device manager: `USB\VID_0E41&PID_4248&MI_00` uses the `WinUSB` service (`oem1.inf`, provider Line 6), `MI_01` uses `l6Helix` (`l6helix.inf` 2.00.0.0, binds `MI_01` only), and `MI_05` uses `HidUsb` |
| `HX Edit.exe` is a **32-bit** program that statically links **libusb 1.0.21** (version struct `1.0.21.11156`). It has no WinUSB import; the libusb inside it calls `LoadLibraryA("libusbK")`, then `LoadLibraryA("WinUSB")` by bare name and looks up the `WinUsb_*` functions with `GetProcAddress`. | Import table; disassembly at `0x59b0e4` to `0x59b346` |
| `WinUSB.dll` is not a KnownDLL, so the bare-name load searches **the program's own folder first**. A `WinUSB.dll` next to the program loads instead of the one in System32. | `HKLM\...\Session Manager\KnownDLLs` |
| HX Edit also knows Line 6's multi-client **Interposer** (`%ProgramData%\Line 6\Interposer\Interposer.dll`, which uses the `l6Helix.sys` IOCTLs `0x80002000`..`0x8000200c` with a shared open). Its bulk channel class `WindowsUsbBulkMsgChannel` sends editor frames through it. **The Floor doesn't use that path**: HX Edit's channel factory (`0x854c40`) uses the Interposer only for the old Helix product IDs `0x4241`/`0x4242`/`0x4244`. For `0x4248`/`0x4249`/`0x424A` (Floor, Rack, LT) it builds the libusb channel (`L6UsbBulkMsgChannel`, `0x843750`). | Disassembly; RTTI names; `L6ConfigInterposer2_5.json` |
| The claim is **exclusive**. WinUSB allows one open handle per interface, and libusb in another process fails to claim interface 0 while HX Edit runs. That's the failure our tools report today ("Quit HX Edit first: it holds interface 0"). | `hx_dfu_reboot.UsbLink`; TonePush `PROTOCOL.md` reports the same on macOS |
| On the wire, each OUT transfer is one transport frame, and each IN transfer holds one or more **whole** frames (272 bytes at most on the Floor). Every frame starts with an 8-byte header carrying its source and destination address. | All 3,581 OUT transfers in the captures are exactly one frame. All 3,475 IN transfers parse into whole frames, and 42 of them hold more than one. |
| HX Edit opens three streams: editor `0x03ED`, librarian `0x03EF` and notify `0x03F0`. Its host addresses change from session to session (seen: `0x1001`..`0x1005`, `0x1080`), and the Floor accepted every one. Our own tools use `0x1000`..`0x1002`. | Captures `floor-20261106-150852`, `-190700`, `20261107-191441` |

So there is no Line 6-supported way to share the Floor's link on Windows. The Interposer would have been one, but the Floor's product ID isn't routed through it. The exclusive holder is WinUSB, loaded by HX Edit's embedded libusb from a path we control in our copy.

## Options

| Option | Verdict |
|---|---|
| A. Proxy `WinUSB.dll` in our HX Edit copy, with our own stream | **Ruled out by step 1**: the Floor takes one stream per port. It was the recommendation: no change to the installed HX Edit, no driver, and our tools unchanged. |
| **B. The same proxy, injecting our requests into HX Edit's own editor stream** | **Now the only bridge.** First rejected as too risky: each direction has an 8-bit stream sequence, the device drops the stream on any gap, and the receive window counts bytes, so the proxy must renumber every later frame both ways and hide our replies. Step 1 and the captures make it smaller than feared (see "Next: design B"), but a slip still costs HX Edit its session. |
| C. A kernel filter driver on interface 0 (or UsbDk) | Rejected. It needs an EV-signed, Microsoft-attested driver that every user installs. Too much for a community tool. |
| D. Use Line 6's Interposer as a second client | Not available for the Floor (see above). It would only work if Line 6 routed `0x4248` through it. |
| E. Firmware takes look choices over **USB-MIDI SysEx** | Possible later. HX Edit never opens the MIDI ports (its WINMM imports are timers only), and `floor/auto/midi.py` already sends SysEx. It needs a hook in the ARM MIDI input path, which nobody has found yet. Firmware has to be flashed for every user, and 7-bit SysEx is far too slow for a full send. Its one advantage: no host hooking at all, on Windows and macOS alike. |
| F. Firmware works out more on its own, so the link is needed less | Complementary. hx-unbound-floor #49 already picks capture pictures by name. It can't learn choices made on the PC (which background, which gear art), so it doesn't remove the need for A. |
| G. Our firmware gives the bridge its own device port | **Added after step 1.** The Floor runs our firmware, so it could listen on one more port (for example `0x03F1`) served by the editor service. Then design A, already built in step 0, works as it is: our stream goes to that port. Unknown: where the firmware's port and stream tables are, and whether adding a port is a small patch. It needs a firmware spike (static analysis first, no probing of unknown ports on the Floor), and every user needs that firmware, as they already need ours. |

## Design of A (ruled out by step 1; its proxy parts carry over to B)

**The proxy** ([src/link_bridge/winusb_proxy.c](../src/link_bridge/winusb_proxy.c), about 1,000 lines of C with logging) is built with MSVC for x86 (the PC's VS 2022 has the x86 tools). It exports all 37 functions of the real `%SystemRoot%\SysWOW64\winusb.dll` and forwards them there. HX Edit's libusb looks up 20 of them. The proxy wraps these:

- `WinUsb_Initialize`: after the real call, read the device descriptor through the real `WinUsb_GetDescriptor`. Bridge only on VID `0E41` with PID `4248`, `4249` or `424A`. Anything else passes through untouched (Line 6's update mode included).
- `WinUsb_WritePipe` (`0x01`): passes through. Also watch HX Edit's SYN frames to learn the host addresses it uses, and stop the bridge if HX Edit ever picks one from our range.
- `WinUsb_ReadPipe` (`0x81`): the proxy owns the real IN reads. From HX Edit's first read on, a thread keeps two reads pending on its own buffers, each the size of the largest read HX Edit has posted, and splits each completed transfer into frames:
  - A frame whose destination is in our range (for example `0x10F0`..`0x10F3`; step 1 confirms the Floor takes it) goes to the pipe.
  - Everything else stays in its original grouping and completes HX Edit's oldest pending read: copy the bytes, set `OVERLAPPED.Internal = 0` and `InternalHigh = n`, then `SetEvent(hEvent)`. libusb 1.0.21 checks completion exactly that way (`HasOverlappedIoCompleted`, then `GetOverlappedResult`). It has no completion ports, and `HX Edit.exe` imports none.
  - A transfer holding only our frames completes nothing on HX Edit's side.
  - A transfer bigger than HX Edit's current read goes over in whole frames across its next reads.
  - A real read that times out completes HX Edit's oldest read with the same status. Any other error is kept and given to every read HX Edit posts after it, as the device would. The proxy stops reading ahead while 4 MB is waiting for HX Edit.
  - `WinUsb_GetOverlappedResult` (libusb looks it up): for an emulated read, answer from those same fields.
- `WinUsb_AbortPipe` / `WinUsb_ResetPipe` / `WinUsb_FlushPipe` on `0x81`: complete HX Edit's pending reads with `STATUS_CANCELLED` and keep the proxy's own reads running. That's kinder than stock, where an abort can drop data in flight. `WinUsb_Free` closes our streams first (FIN on each), then tears down.
- Fail closed: if an IN transfer doesn't parse into whole frames, pass it to HX Edit unchanged, close the pipe and log it. HX Edit keeps working, and our tool sees the link drop.

**The pipe** is `\\.\pipe\hx-unbound-floor-link`, current user only, one client at a time. The client sends raw transport frames whose source address must be in our range. The proxy checks the header (type 1 or 2, version 2, length) and writes each frame as one OUT transfer. The client gets back the frames addressed to it. When the client vanishes with a stream still open, the proxy sends a FIN for it. TonePush found that a stream left open by a client that exits can wedge the device until power is pulled.

**Fair turns**: no more than one of our frames waits behind each of HX Edit's. Our tools already send one request at a time. In bridge mode they also pace bulk writes (see Risks). Step 0 doesn't enforce this in the proxy: a client frame goes out as soon as it arrives. Add it before a paced full send.

**Python side** (`hx-unbound-floor/helix-floor/floor/auto/hx`):

- `PipeLink` gets the same `write` / `read` / `purge` / `close` as `UsbLink`.
- `hx_ctl.HxCtl` and the floor tools take a local address from the bridge range. In bridge mode they open only the editor stream, because HX Edit already services the notify channel.
- Selection: when `HX_LINK=pipe` is set, or when the pipe exists, use it. Otherwise use USB as today.

**HX Edit Unbound**:

- `prepare_copy` copies the shipped `WinUSB.dll` (with its SHA-256 checked, like `NamLibrary.exe`) into `HX Edit NAM`.
- `floor_send.start_window`, `apply_floor_look` and the send window check the pipe first and skip `close_hx_edit` when it's there. The close-and-reopen path stays as the fallback.

## What breaks, and how it is handled

| Concern | Effect |
|---|---|
| HX Edit's sequence numbers | Untouched: separate stream, separate request numbers (`0x66`). HX Edit's frames pass through byte for byte. |
| HX Edit's timeouts and heartbeats | Our frames add at most one frame time (up to 272 bytes at high speed: microseconds) on USB. The real cost is on the Floor (next row). |
| Editor-task time on the Floor | Our requests and HX Edit's go through the same editor service task. A look change is a few requests, so nobody notices. A full send at today's rate (~157 KB/s of 0x50 pokes, eMMC writes included) keeps that task busy, so HX Edit's own edits and heartbeats would queue behind each poke. Pace the send in bridge mode (for example half duty, about 80 min instead of 40), and offer "close HX Edit for a fast send" as today. |
| Unknown replies reaching HX Edit | Can't happen while the proxy works: our frames are removed. On a parse failure the proxy fails closed (above). HX Edit's reaction to a foreign frame is unknown (`MsgChannel_HandleInPacket() FAILED` is logged), so never test that on purpose. |
| A fourth concurrent stream on the Floor | **Unknown.** The firmware's stream table (contexts around `0x29822xxx`) hasn't been sized. TonePush warns that the device's session layer "is not defensive" and that a client re-handshaking on an open channel can wedge it, recoverable only by pulling power. Step 1 tests a fourth stream with HX Edit closed and read-only requests. |
| Device notifications | The stock app may tie notifications to the notify stream. Our 0x4f/0x50 requests create none we know of, and HX Edit keeps servicing its own notify stream. hx_ctl's note that a Stomp reboots within about 30 writes without a notify channel concerns preset writes. We don't open notify in bridge mode, and HX Edit's stays open. |
| A different HX Edit | Launches already refuse an HX Edit other than 3.82. A future HX Edit with libusb 1.0.24 or later loads WinUSB from System32 by full path and would skip the proxy. The pipe then never appears, and our tools fall back to closing HX Edit. |
| Antivirus | An unsigned `WinUSB.dll` next to a program is the classic DLL-hijack pattern, so some scanners may flag it. Build it in CI from source in this repo, publish its hash, keep it small and readable, and say what it is in the setup page. |

## Risks

1. The Floor may refuse a fourth stream, or wedge on it. Likelihood: low to medium (it accepted new host addresses for the same ports in the captures). Impact: a power cycle, and the bridge as designed is dead. Step 1 finds out with HX Edit closed, read-only, with someone at the Floor.
2. HX Edit's libusb may use WinUSB in a way the overlapped emulation misses (synchronous completion, odd pipe policies). Contained by the pass-through step and by replaying all 12 captures through the proxy's frame splitter in tests.
3. Full sends compete with HX Edit for the editor task. Mitigation: pacing, plus the existing fast path that closes HX Edit.
4. macOS needs its own shim. HX Edit there bundles `libusb-1.0.0.dylib`, and TonePush already runs a re-signed copy with `DYLD_INSERT_LIBRARIES`. Wrapping `libusb_submit_transfer` and the IN callback is simpler than the Windows overlapped emulation, but it's separate work and needs its own test.

## Effort (design A; design B has its own estimate below)

| Piece | Days |
|---|---|
| Proxy DLL, pass-through and logging | 1 |
| Frame splitter, overlapped emulation, abort/free handling, pipe server | 2 |
| Offline tests: a stub "real winusb" that replays the 12 captures, injected foreign frames, aborts mid-read | 1 |
| `PipeLink`, bridge mode in `hx_ctl` and the floor tools (in hx-unbound-floor) | 1 |
| HX Edit Unbound: ship the DLL, choose the pipe in Apply now, the send window and the start-up reading; pacing for a full send | 2 |
| CI build of the DLL, docs, release | 1 |
| Hardware sessions (steps 1 to 4 below) | 2 short sessions |
| macOS shim (optional, later) | 2 to 3 |

## Minimal proof of concept

Each step needs the one before it to pass, and every step on the Floor needs Nick's yes in that session. Steps 1 to 3 only read. Stop at the first wedge, lost panel or HX Edit disconnect, and write down the time and what was happening.

0. **Offline.** Build the pass-through proxy, plus the frame splitter with replay tests over `build/hx-edit-capture/*.pcap`. With no foreign frames, HX Edit gets back identical bytes in identical groupings. With synthetic `0x10F0` frames mixed in, they all reach the pipe and HX Edit's bytes don't change.
1. **Floor, HX Edit closed, read-only.** A script opens the same streams HX Edit does (`0x1001`/`0x1002`/`0x1003` to the editor, librarian and notify ports), plus a fourth editor stream from `0x10F0`. It sends `0x17` (current preset) on the first and `0x4f` (identify) on the fourth, alternating, for 60 s with heartbeats and ACKs, then closes everything with FIN. Pass: both answer throughout, and the panel and audio are unaffected.
2. **Floor, HX Edit open, pass-through only.** Start our HX Edit copy with the proxy logging frame headers and no pipe. Use HX Edit normally for 10 minutes: connect, change presets, turn a knob on the Floor, open a block. Pass: same behaviour as without the proxy, and the log shows HX Edit's three streams.
3. **Floor, HX Edit open, bridge read-only.** Run `floor_look.py status --json` through the pipe with HX Edit idle, then while the knob turns and presets change. Pass: same answer as the reading taken with HX Edit closed, and no HX Edit disconnect.
4. **Floor, HX Edit open, one look change.** Run `floor_look.py look` through the pipe: a few eMMC header sectors, as Apply now writes today. Pass: the Floor shows the new look at the next paint, HX Edit stays connected, and a later status reading matches.

After step 4, wire it into Apply now. Then try a paced full send while HX Edit is idle.

### Step 0: done (offline)

Built: [src/link_bridge/](../src/link_bridge/). Build it with `python src/link_bridge/build.py --tests` (output in `src/link_bridge/out`, ignored by git). The workflow [link-bridge.yml](../.github/workflows/link-bridge.yml) builds `WinUSB.dll` from source on each change, prints its SHA-256 with the compiler version, keeps both as an artifact, and runs the tests. The same source and the same MSVC version give the same bytes (`/Brepro`, no debug info). A build with another MSVC version gives other bytes, so a published hash names its compiler.

Pieces:

| File | What it is |
|---|---|
| `winusb_proxy.c`, `.def` | The proxy: 37 exports, 9 wrapped, 28 forwarded with the stack untouched; frame splitter, overlapped read emulation, pipe server. |
| `test/stub_winusb.c` | A stand-in for the real winusb.dll: plays the Floor's side from a scenario file, records every OUT transfer. |
| `test/harness.c` | Drives the proxy the way libusb 1.0.21 does: event-based OVERLAPPED reads, `HasOverlappedIoCompleted`, both `GetOverlappedResult`s. Also a pipe client. |
| `test/captures.py` | Reads the USBPcap captures and writes the sanitized fixture. |
| `tests/fixtures/link_bridge_captures.bin.gz` | All 12 captures, 7,056 transfers, each in its order and size. Only the 8-byte transport headers are kept (plus a SYN frame's MTU word and stream header); every other byte is replaced and frame padding zeroed (the Floor leaves stale bytes there), so no preset is in the repo. |

[tests/test_link_bridge.py](../tests/test_link_bridge.py) runs on Windows with MSVC and skips elsewhere:

- Each of the 12 captures replays through the proxy with no client: HX Edit gets identical bytes in identical groupings, and the stub gets HX Edit's OUT transfers unchanged. With `HXU_CAPTURE_DIR` set to the raw captures, the same check runs on the real bytes (passes locally; not in CI).
- Each capture again with a client on the pipe and synthetic frames for the bridge range (`0x10F0` and `0x10F3`) mixed in: after HX Edit's frames in a transfer, in front of them, and as transfers of their own. Every one reaches the client in order, HX Edit's bytes and groupings don't change, and when the client leaves the proxy sends one FIN for the stream it left open.
- One read at a time; a transfer bigger than HX Edit's read; an abort mid-read and an abort with two reads pending (only HX Edit's reads end, with error 995, and later reads get the next data); a garbled IN transfer (HX Edit gets it unchanged and later transfers still reach it; the client is dropped, its stream gets a FIN, and the pipe stays closed); HX Edit using a bridge address (its frame still goes out, and the bridge closes); a bad client frame (that client is dropped, the next one connects); another device (forwarded only, no pipe); two builds give the same bytes.

What the replay changed in the design:

- The proxy doesn't read before HX Edit does. It learns the read size from HX Edit's first read, so the bridge only carries traffic while HX Edit is reading. HX Edit always keeps reads posted, so this costs nothing in practice. A client that connects first sees its frames go out and its answers wait for HX Edit's first read.
- `WinUsb_ResetPipe` and `WinUsb_FlushPipe` on `0x81` aren't forwarded either: they end HX Edit's reads and leave the proxy's real reads running, as the abort does.
- One capture (`floor-20261106-150705`) has no IN data at all. The splitter treats an empty or all-padding tail as part of the last frame.

### How to run step 1

It needs Nick's yes in that session, HX Edit closed, and Nick at the Floor ready to pull power if it wedges. It doesn't use the proxy, and nothing is written to the Floor.

[src/link_bridge/step1_four_streams.py](../src/link_bridge/step1_four_streams.py) uses the Floor tools' own `hx_ctl` and `hx_dfu_reboot`, unchanged, from an hx-unbound-floor checkout.

1. It opens HX Edit's three streams (editor, librarian and notify, from `0x1001`..`0x1003`), then an editor stream from `0x10F0`. Each stream gets one SYN and no retry, so a refused fourth stream shows up as a refusal.
2. For 60 s it sends `0x17` on the first stream and `0x4f` on the fourth, alternating, one every 0.5 s. All four streams keep their heartbeats, and the notify stream is read as messages arrive.
3. It sends FIN on all four.

It stops at once on the first error, timeout (5 s), FIN or sequence gap from the Floor, and still sends the FINs. A reply slower than 1 s is logged as a stall. Every packet and reply goes to `link-step1-<time>.log` in the current folder, with seconds since the start. It refuses to start while any process whose name starts with "HX Edit" is running (`HX Edit.exe`, the everyday `HX Edit NAM.exe`, test builds), or when it can't read the process list.

First a check, with no USB (a simulated Floor answers):

```powershell
& "E:\Dev\HelixNam\HX Edit Unbound\.venv\Scripts\python.exe" src\link_bridge\step1_four_streams.py --dry-run --seconds 3 --floor-tools E:\Dev\HelixNam\hx-unbound-floor
```

Then the run, from this repository's folder, with HX Edit closed and Nick at the Floor:

```powershell
& "E:\Dev\HelixNam\HX Edit Unbound\.venv\Scripts\python.exe" src\link_bridge\step1_four_streams.py --live --floor-tools E:\Dev\HelixNam\hx-unbound-floor
```

The installed app's Python is used only because it has `pyusb`, `msgpack` and `libusb-package`; nothing in the install changes.

Reading the result:

- **Pass** (exit 0, last line `PASS`): both editor streams answered throughout, and Nick saw no change on the panel or in the audio. Step 2 is next.
- **Stopped** (exit 1): the line marked `STOP` names the stream, the request and what happened. If the Floor stops answering after that, pull power and note the time. The bridge as designed needs a fourth stream, so a refusal or a wedge here ends design A.
- **Exit 2**: not started (HX Edit open, no Floor found, or no Floor tools).

### Step 1 result (December 6) and the follow-up runs

The Floor opened the three HX Edit-like streams and kept their heartbeats, but never answered the fourth SYN, from `0x10F0` to the editor port `0x03ED`. It didn't reset or close anything: it stayed silent for 5 s. It acknowledged the three FINs afterwards, and no request was sent. That matches what hx_ctl already notes: "a new SYN is ignored" while the port still has a stream. The likely rule is one stream per device port, but an address filter (`0x10F0` rejected) or a cap of three streams would look the same.

The script now takes `--streams` (which of editor, librarian, notify and bridge to open), `--bridge-host` and `--pipeline`. A stream whose SYN goes unanswered also gets a FIN. Run these in order, each with HX Edit closed, and stop at the first wedge:

| Run | Flags | Answers if | Silent if |
|---|---|---|---|
| A | `--streams bridge --seconds 10` | `0x10F0` is an accepted address | the Floor filters host addresses |
| B | `--streams editor,bridge --bridge-host 0x1004 --seconds 10` | a port takes two streams (then the cap is on the total: run all four with `0x1004`) | one stream per port |
| C | `--streams editor --pipeline --seconds 20` | the editor service handles two requests in flight on one stream, matched by id | it serializes or drops them |

Results, run with Nick at the Floor on December 6 (logs `link-step1-20261206-2046*.log` and `-204715.log`, not in the repository). The Floor was fine after each run.

| Run | Result |
|---|---|
| A, `0x10F0` alone | **Pass.** 10 replies to `0x17` and 10 to `0x4f`, slowest 16 ms. The Floor accepts that host address. |
| B, `0x1001` then `0x1004`, both to the editor port | **Stopped.** The first stream opened; the SYN from `0x1004` got no answer for 5 s. Both FINs went out. |
| C, two requests in flight on one editor stream | **Pass.** 40 pairs, no stalls, slowest 16 ms. Replies always came back in send order (HX Edit-style id first, then `0xF0xx`), each with its id echoed. |

So the rule is **one stream per device port**, and it isn't the host address. A bridge has to share HX Edit's own editor stream (design B below) or get a port of its own from our firmware (option G).

The `0x4f` replies printed "ver None ... mf None", and that's correct. This Floor's firmware answers `0x4f` with `fmt`, `blocks` and `feat` only (`pair`, `mirror`, `meter`, `focus`, `art`, `clk`): it was built before the `ver` and `mf` keys (hx-unbound-floor 36fce8c, December 3). `floor_look.py status` handles that: `floor_info.firmware()` reports `identify: false` and `version: null`, and the manifest is read from the eMMC through the poke instead. The editor's last reading (`floor-seen.json`, December 4) says the same: `via: "emmc"`, `firmware.version: null`, manifest ok. Through a bridge, `status` would therefore need the eMMC path (a few `0x50` peeks) until the Floor gets a firmware with the identify key.

## Next: design B, sharing HX Edit's editor stream

Not built yet. The proxy from step 0 stays (DLL loading, overlapped read emulation, pipe, fail-closed splitter). What changes is how our requests reach the Floor: inside HX Edit's own editor stream, not in a stream of our own.

### What the captures and step 1 say

Checked on the raw captures (12, all of HX Edit's editor-port traffic) and the step 1 runs:

- HX Edit's request ids (`0x66`) run from 1000 to 1029 in every capture, and it never has more than one request in flight: it waits for each reply.
- Every message on the editor port from the Floor is a reply to a request. Nothing unsolicited arrives there.
- Each of HX Edit's requests fits in one frame: no OUT message is split.
- The Floor never puts two messages in one frame. A long reply (a preset) is split across frames: 711 of 871 IN data frames are continuations, but a frame never holds the end of one message and the start of the next.
- The Floor answers in the order it was asked, and echoes every id, with two requests in flight on one stream (run C).
- One status-1 ("pending, completes on notify") reply in 152 requests, from HX Edit's own commands.

So our replies can be taken out as **whole frames**, and which reply is next is known from the order of the requests.

### How it works

The proxy finds HX Edit's editor stream from its SYN to `0x03ED` and keeps four counters for it:

- `k_out`: frames the proxy injected toward the Floor.
- `k_in`: frames it removed from the Floor's side.
- `b_out`: data bytes it injected.
- `b_in`: data bytes it removed.

All arithmetic is mod 256 for sequence numbers and mod 2^32 for window edges. A new SYN from HX Edit resets everything to zero.

**HX Edit to the Floor.**
- Every frame of HX Edit's on that stream goes out with `seq + k_out`, and with its window edge plus `b_in`. The Floor counts every byte it sent, ours included, and HX Edit's edge doesn't.
- An injected request is a DATA frame with the next sequence number and the current window edge.
- It goes out only:
  - at a message boundary (each HX Edit request is one frame, but the proxy tracks message lengths anyway in case one isn't);
  - when HX Edit has no request in flight;
  - when the Floor's window has room.
- At most one of ours is in flight. HX Edit's next request queues behind ours on the Floor, and the order from run C delivers both.
- While our reply arrives, the proxy sends its own window updates for the bytes it consumes. Otherwise a long reply would wait for HX Edit's next heartbeat, up to 1 s per window.

**The Floor to HX Edit.**
- The proxy keeps the queue of requests in flight, HX Edit's and ours, in send order.
- The first frame of each reply belongs to the head of that queue.
- Frames of our replies are removed whole and their bytes go to the pipe. Every other frame goes to HX Edit with `seq - k_in`, and with its window edge minus `b_out`, so HX Edit never sees our bytes counted.
- When a reply completes, the proxy checks its id. Ours run from `0xF000` up, and HX Edit's are around 1000. The proxy stops injecting if HX Edit's ids ever reach `0xE000`.
- Heartbeats and window updates from the Floor go to HX Edit renumbered.

**The pipe** now carries messages, not frames. The client sends a request (command and parameters), and the proxy assigns the id, frames it, and returns the reply map. The Python side gets a `PipeChannel` with `hx_ctl.Channel`'s `request()`, so the Floor tools, which only call `ctl.ed.request(...)`, keep working unchanged.

Only `0x17`, `0x4f` and `0x50` (current preset, identify, peek and poke) are allowed: the commands our Floor tools use, which answer with status 0. Anything else is refused at the pipe.

**Notify.** HX Edit's notify stream isn't touched. Our three commands aren't known to produce notifications, but that's unchecked for `0x50` eMMC writes. A cheap check with HX Edit closed: run `floor_look.py status`, then one look change, with `HX_SHOW_NOTIFY=1`. hx_ctl opens notify and prints what arrives there. If writes do notify, HX Edit would receive notifications it didn't cause; its reaction is unknown, so then a look change through the bridge needs a closer look first. A status-1 reply to one of ours means its completion would land on HX Edit's notify stream, so the proxy treats it as an error (below).

### Failing closed

The proxy has three states:

1. **Clean**: nothing injected yet this stream. It's a pure pass-through, as in step 0.
2. **Sharing**: counters in use.
3. **Frozen**: no more injection, the pipe closed, and translation continues with the counters as they are until HX Edit's stream ends (its FIN, or a new SYN, which resets to clean).

Frozen can always continue safely as long as nothing of ours is in flight. The proxy freezes on:
- a message header it can't parse;
- a reply id that isn't the queue head's;
- a status other than 0 to one of ours;
- a sequence gap from the Floor;
- window arithmetic that goes wrong;
- HX Edit using an id in our range;
- an over-size reply;
- our reply not back within 5 s (it stays in the queue, because it may still come).

The one case it can't save is a wrong guess made after frames were already passed or removed, for example if the order assumption ever fails. Then HX Edit's stream has a gap or foreign bytes. HX Edit drops its connection and has to reconnect, and the proxy resets on its new SYN. The Floor itself always sees a consistent stream, so the risk is HX Edit's session, not the Floor. That's why the tests below aim at this case.

### Testing it without risking HX Edit's link

1. **The translator is a pure C module**: frames in, frames out, no Windows calls. It's tested directly and through the step 0 harness. With nothing injected, the step 0 replay tests must still pass byte for byte.
2. **A simulated Floor** in the stub `winusb.dll`. It implements the stream and message layers the way the Floor behaves: it answers SYN, drops the stream on any sequence gap or window overrun (so a translator bug fails the test loudly), answers `0x17`, `0x4f` and `0x50` in order, splits long replies across frames, and sends heartbeats.
3. **HX Edit's side** is played by the harness. Locally it replays the raw captures' request sequence. In CI it uses synthetic scripts, so no private payload is needed.
   - With injection, HX Edit's side must see exactly the stream it would have seen alone: same bytes, sequence numbers and window edges.
   - The simulated Floor's side must stay valid throughout.
4. **Fault tests**: random interleavings of HX Edit's requests and ours, long replies, heartbeats at every point, HX Edit's FIN or a new SYN mid-request, the client vanishing, timeouts, a status-1 reply, an id collision, a garbled frame. Each must end with HX Edit's stream intact (frozen) or, for the deliberately impossible cases, a clean reset.
5. **Live, HX Edit closed first.** A Python stand-in for HX Edit (hx_ctl's editor stream, requesting `0x17` in a loop) runs through a Python port of the same translator. It injects `0x4f`, then `0x50` peeks, into that stream on the real Floor. This proves the Floor accepts the rewritten stream with no HX Edit involved.
6. **Live with HX Edit, in order, each with Nick's yes:**
   - the proxy translating with nothing injected;
   - read-only injection (`0x17`, `0x4f`, then `status` through `0x50` peeks);
   - one look change;
   - a paced full send while HX Edit is idle.

### Estimate

| Piece | Days |
|---|---|
| Translator in the proxy: counters both ways, request queue, message tracking, injection rules, own window updates, the three states | 4 to 6 |
| Pipe at message level, `PipeChannel` for the Floor tools, command allowlist | 1 to 2 |
| Simulated Floor, HX Edit side, invariant and fault tests | 4 to 5 |
| Python translator for the HX Edit-closed live check | 1 |
| Live sessions (four or five short ones with Nick) and the fixes between them | 2 to 3 |
| Editor integration: ship the DLL, choose the pipe in Apply now and at start-up, pacing a full send | 2 |

**About 3 to 4 weeks of focused work for Windows, against 1.5 to 2 for design A.** The extra work is the translator and the tests that keep it from hurting HX Edit. Confidence is medium.

The captures cover reads and one preset load, not HX Edit's large writes. A preset save or a whole edit buffer would be the first OUT message split across frames. They also don't cover what `0x50` writes do on the notify stream, or how a full send shares one editor stream with HX Edit.

macOS would need the same translator in its libusb shim: 3 to 4 more days.

Before committing to B, a 1 to 2 day firmware spike on option G is worth it. If our firmware can open a second port cheaply, design A works as already built and HX Edit's stream is never touched. If it can't, B is the path.

## Option G: a second editor port in our firmware (spike December 6, passed live December 7)

**Possible, and small.** Suddl3/hx-unbound-floor#53 (draft, flag `NAM_BRIDGE_PORT`, off by default) makes the Floor serve the editor a second time on port `0x03F1`. Design A then works unchanged, with one difference: our stream goes to `0x03F1` instead of `0x03ED`. HX Edit's three streams are never touched. Firmware design, costs and risks: hx-unbound-floor `helix-floor/docs/BRIDGE_PORT.md`.

- **How.** Stock's editor server is an object (`0x281bb7d0`) with a stream port bound to `0xED`, run by a generic server task. Each command's reply goes back to the port it came from. The patch changes the boot's one call of the editor init to a wrapper: stock's init runs, then a second server is built the same way on `0xF1` with its own task.
  - The second server has its own receive buffers, so the two sessions never share one.
  - It has a mask word that limits it to the editor's services. The librarian and notify services are refused with `0xff`.
- **Cost.** About 9.5 KB of SDRAM, in the unused DSP-program copy, so it takes no room any other module or Look A needs. Also one RTOS task (6 KB stack, sleeping until a host connects) of the 40 slots.
- **Host address.** Not checked, and not needed: nothing else opens `0x03F1`.
- **Proved offline.** The firmware's own init, port and session code ran from the built image in unicorn, with only the RTOS stubbed:
  - both ports come up;
  - while HX Edit's stream holds `0x03ED`, a SYN from `0x10F0` to `0x03F1` is taken;
  - `0x03ED` still ignores a second host;
  - the bridge's session takes editor commands into its own buffer and hands them over with its own port.
- **Not proved offline.** The RTOS, the real USB router, and the shared command queue with two ports.
- **Risks for HX Edit**, all only while the bridge is connected:
  - editor commands from both ports share one queue, so a bridge request delays HX Edit's next reply by one command;
  - both ports share one request pool;
  - any service-6 command is accepted on `0x03F1`, so the PC-side allowlist (`0x17`, `0x4f`, `0x50`) stays the guard;
  - the task table could fill at run time. The wrapper keeps a spare slot and records the free count.
- **Live test: passed, December 7** (Nick's Floor, with his yes). The flashed file was his current firmware (builder mix SPMNL, Look A, built at `6e7b23e`, MD5 `21a39fdc`) plus only the bridge port: `bridge-port-20261206-SPMNL.hxf`, MD5 `b79d4c1a`, built from hx-unbound-floor branch `claude/bridge-port-on-6e7b23e`. The checklist and both files are in `E:\Dev\HelixNam\firmware-tests`.
  - Line 6 Updater reported success. The bridge port's status words at `0x28078498` read `1 0 0x15`: port up, no error, 21 free task slots at boot. They read the same after the tests.
  - HX Edit Unbound connected normally: 33 IR slots checked, preset names and setlists read. Then it was closed.
  - `step1_four_streams.py --live --bridge-port 0x03F1`: **PASS**. All four streams opened (HX Edit's three and the bridge's on `0x03F1`). 59 replies to `0x17` and 59 to `0x4f` in 60 s, slowest 16 ms, 0 stalls (`link-step1-20261207-115324.log`).
  - The same with `--pipeline` (a request in flight on each port at once): **PASS**. 118 + 118 replies, slowest 16 ms, 0 stalls (`link-step1-20261207-115430.log`).
  - The Floor was fine afterwards. The flash changed 4 Global Settings rows: id 56 (preset numbering, back to its default) and ids 27 to 29 (the last setlist and preset).
- **What this settles:** a fourth stream on its own port works next to HX Edit's three, read-only and with requests overlapping. Design A goes ahead unchanged: the proxy needs no change, because it sends a client's frames wherever they're addressed and sends its FIN to the port the SYN named.

## Next: step 2 through the bridge port (HX Edit open)

The goal is HX Edit open on our test copy, with the proxy `WinUSB.dll` beside it and a tool talking to the Floor through the pipe on `0x03F1`. This merges steps 2 and 3 of the plan above: pass-through first, then read-only requests through the bridge. Nothing is written to the Floor in this step.

**Prepared offline (December 7).** Nick allowed the proxy in a test HX Edit copy, for these tests only (not his install). The four pieces below are done:

- **The launcher setting** is `src/link_proxy.py`, called by `start-hx-edit-nam.pyw`. It needs four settings together:
  - `HX_EDIT_COPY_DIR`: the test copy folder;
  - `LOCALAPPDATA`: a test folder, not the user's own. The editor keeps its settings, library, Floor records and trace there. With no `floor-sent.json` in the test folder, the launcher's start-up look change cannot write to the Floor;
  - `HX_EDIT_WINUSB_PROXY`: the DLL;
  - `HX_EDIT_WINUSB_PROXY_SHA256`: the hash CI printed for that DLL.

  Without all three, the launch stops before it talks to the Floor. The file must match the hash and be a 32-bit DLL. The launcher hashes the copy again and writes a `winusb-proxy` line to trace.log. An everyday launch sets none of these, and it stops if a `WinUSB.dll` turns up in its copy anyway. Frida's spawn passes the launcher's environment on to HX Edit (checked), so the proxy's `HXU_*` settings reach it.
- **`step1_four_streams.py --pipe`** opens only the bridge stream, through the pipe, with one frame per message (`PipeLink`). It refuses any other stream, and any host outside `0x10F0..0x10F3`. Instead of needing HX Edit closed, it needs the pipe to exist; it checks without connecting, because the pipe takes one client.
- **Offline test** (`tests/test_link_bridge_pipe.py`, in the link-bridge CI). The chain is: step 1 `--pipe` in its own process, the real proxy, the stub WinUSB, then a simulated Floor in the test. Step 1's `DryFloor` answers the bridge, while frames for HX Edit's stream keep coming, some in the same transfer as a bridge reply. The test checks three things:
  - Plain and pipelined runs pass, and HX Edit's side gets its frames whole, in order, with none of the bridge's.
  - A client killed without a FIN gets one from the proxy.
  - A rerun opens the stream again.
- **The DLL used** is the link-bridge CI artifact, not a local build. CI's MSVC (19.52) differs from this PC's (19.32), so the bytes differ. The artifact's SHA-256 is checked against the CI log, and the local tests are run on that same file (`HXU_TEST_PROXY`).

### What it needed (offline work first, about 1.5 to 2 days)

1. **The DLL, built and pinned.** `python src/link_bridge/build.py --tests` gives `out/WinUSB.dll`. Its SHA-256 has to match the link-bridge CI artifact for the same commit, so the file that's run is the one the tests ran.
2. **A test-only way into the copy.** The launcher (`start-hx-edit-nam.pyw`) builds a fresh HX Edit copy at every launch (`prepare_copy`), in a temporary folder or in `HX_EDIT_COPY_DIR`. Add one opt-in setting, for example `HX_EDIT_WINUSB_PROXY=<path to WinUSB.dll>`. The launcher then copies that DLL next to `HX Edit NAM.exe`, after checking it against an expected SHA-256, and logs that it did. Without the setting nothing changes, so Nick's everyday install (`E:\Dev\HelixNam\HX Edit Unbound`) never gets the DLL. The test launches from the #43 checkout with `HX_EDIT_COPY_DIR` set to a test folder of its own.
3. **A pipe client.** Give `step1_four_streams.py` a `--pipe` mode:
   - a `PipeLink` with the `write` / `read` / `purge` / `close` that `UsbLink` has, on `\\.\pipe\hx-unbound-floor-link`;
   - frames are self-delimiting, so a reader thread can split the byte stream by the transport header's length;
   - it opens only the bridge stream (`0x10F0` to `0x03F1`, service 6), alternates `0x17` and `0x4f` for `--seconds`, then sends FIN;
   - instead of refusing to run while HX Edit is open, it requires the pipe to exist.

   Test it offline against the built proxy and the stub WinUSB that `tests/test_link_bridge.py` already uses: the stub plays the Floor, so the whole path runs without hardware.
4. **Nick's yes to lift one rule for this test.** The rule is "don't place the DLL in any HX Edit copy that gets launched". The proxy would run only in the test copy, never in his install.

**First live run (December 7).**
- **Live step 1** (pass-through, about 7 minutes of normal use) passed.
- **Live step 2** stopped: `--pipe` found no pipe. HX Edit itself worked normally the whole time.

What happened: HX Edit's libusb loaded the proxy and probed the Floor (a SYN, one request and a FIN on `0x03EF`). It then freed WinUSB, which unloaded the proxy. Next, it loaded "WinUSB" again by name. The real `winusb.dll`, which the proxy had loaded by its full path and never freed, was still in the process under the same module name. Windows uses a DLL already loaded under that name, so HX Edit's real session went straight to Windows' WinUSB, with no bridge and no pipe.

The fix: the proxy now pins itself on its first call (`GetModuleHandleExW(..._PIN)`), so the bare-name load finds it again. It starts a fresh bridge on that `WinUsb_Initialize`. `tests/test_link_bridge.py` covers this: the stand-in for the real DLL is named `winusb.dll`, the proxy is loaded by bare name, and the test runs a probe, `WinUsb_Free`, `FreeLibrary`, then a real session. That test failed before the fix with the same result as live.

**Rerun with the pinned proxy (December 7): every live step passed.** The DLL was `59a385db`, from CI at `c36792a`; Nick was at the Floor. The logs are local and not in the repository: `bridge-test\proxy-bridge-2.log`, plus the `link-step1-20261207-*-pipe.log` files.

- **Launch:**
  - The `loaded` line ends with `pinned`.
  - HX Edit's libusb opened and closed the Floor three times before its real session: twice with no traffic, and once for its probe on `0x03EF`. Each session got a bridge of its own, and each was stopped at its `WinUsb_Free`.
  - The fourth session, HX Edit's real one, started a fresh bridge and opened the pipe, and its traffic ran through the proxy. Its editor stream came from host `0x1080` this time.
  - Nick used HX Edit for two minutes, and it was normal.
- **Live step 2, HX Edit idle:** PASS, twice. Each run gave 60 + 59 replies (`0x17` + `0x4f`), slowest 16 ms. Pipelined, with no Floor changes: 119 + 119, slowest 16 ms.
- **Live step 3, HX Edit busy:** pipelined runs passed while Nick changed presets on the Floor, five presets in each run.
  - Run 1: 117 + 117 replies, slowest 281 ms.
  - Run 2: 117 + 117 replies, slowest 188 ms.
  - The slow replies came during preset loads, when the bridge's requests waited behind the Floor's own work. Nick watched the second run: HX Edit followed every change with no lag.
- **Live step 4, client exit:** the client was killed, not stopped with Ctrl+C, after 5 s. This tested the proxy's own FIN, which before had only been tested offline.
  - The proxy logged `client read ended: error 109`, then `FIN for bridge stream 10f0 -> 03f1` in the same millisecond.
  - The Floor answered the FIN 2 ms later.
  - A rerun right after passed: 10 + 10.
  - The client's own FIN at the end of a run worked in every run. Ctrl+C itself is tested offline only.
- **Live step 5, closing HX Edit:** the log ends with `bridge stopped: 15315 IN transfers, 13696 to HX Edit, 1618 frames to the client, 1 dropped`. It has no `refused`, `doesn't parse` or `bridge closed` lines.
  - The one dropped frame is the Floor's answer to the proxy's FIN for the killed client, at 13:05:23.396. The proxy drops a bridge-addressed frame only when no client is connected (`route` in `winusb_proxy.c`). That frame is the only one in the log to arrive outside a client's connected-to-gone window.

So the bridge works as designed on a real Floor with HX Edit open, for reads. Writes come next.

## What's left to make it real for users

Today HX Edit has to be closed for every Floor change our tools make. The goal: Send to Floor, Apply now for a look, the start-up and closing look change, and Check the Floor again all go through the bridge while HX Edit stays open. Closing HX Edit stays as the fallback.

**1. Firmware (hx-unbound-floor #53).**
- Dragon reviews the module and the risks in `BRIDGE_PORT.md`.
- Merge it; it stays off by default.
- Add a toggle in the browser builder. The worker already fetches the files.
- Then a reference build, a soak on Nick's Floor (it runs this build already), and marking it "has run on a Floor".
- Later, decide whether it becomes on by default. Every user needs to flash a firmware with it.

**2. The Floor tools take the pipe (hx-unbound-floor `auto/hx`).**
- A `PipeLink` next to `UsbLink`: step 1's `PipeLink`, moved into `hx_dfu_reboot` or `hx_ctl`.
- `hx_ctl` in bridge mode:
  - a host address from `0x10F0..0x10F3`;
  - only the editor stream, to `0x03F1`; HX Edit services notify;
  - the link is chosen with `HX_LINK=pipe` or by the pipe existing.
- `floor_look.py`'s `connect()` uses it. Its writes are `0x50` requests on that one stream (`floor_poke.write_bulk`), so the bridge carries them unchanged.
- When `0x03F1` doesn't answer a SYN within about 1 s (a Floor without the flag), it sends a FIN and returns "busy", as today. The editor then falls back to closing HX Edit.

**3. Writes and pacing.**
- Looks first. A look change is a few RAM pokes and one manifest write: seconds of work, close to what step 3 already showed.
- Then a full Send to Floor, about 31 KB/s of `0x50` eMMC writes. Those hold the Floor's one command queue: HX Edit's requests and heartbeats wait behind each write. So:
  - measure how long one eMMC write holds the queue;
  - pace the send in bridge mode: start at half duty, with a gap after each request about as long as the request took;
  - add the proxy's "fair turns" (at most one of our frames behind each of HX Edit's);
  - keep "Close HX Edit for a fast send" as a choice.
- One trap to check: `enable_bulk` uploads code and repoints the params check of `0x50`. HX Edit doesn't use `0x50`, but this needs a look.

**4. The editor.**
- **Ship the DLL:** `prepare_copy` puts it in every copy for a Floor launch (`--unbound`), not just test launches.
  - The DLL comes from CI, as a release asset pinned by SHA-256 in the code, as the art packs are, since users have no MSVC.
  - A Workbench setting turns it off. Antivirus and SmartScreen may flag an unsigned DLL next to an exe: a code-signing certificate is a separate decision.
- **Use the pipe:** `floor_send.start_window`, `apply_floor_look` and the send window use the pipe when it's there and skip `close_hx_edit`.
- **Show what's happening:** a "through HX Edit" state while a send is paced.
- **Tests:** offline end to end, a simulated Floor behind the proxy taking a look change and a paced send, the way `test_link_bridge_pipe.py` does it today.

**5. Live sessions with Nick.**
- One look change through the bridge (plan step 4), with HX Edit open and then busy.
- One paced full Send to Floor, with HX Edit open.
- A soak of a few days of normal use, with the proxy in his own install.

**macOS** needs its own libusb shim, which is not part of this plan: about 2 to 3 more days if wanted.

### Sharing the link: the editor's side (built offline, December 7)

The Floor tools' side is in hx-unbound-floor (`HX_LINK`, `PipeLink`, the bridge-mode `HxCtl`, `--pace`), and is separate from #53. The editor's side:

- **The setting.** `settings.json` `"linkBridge": true`. It's off unless it's exactly `true`, and nothing in the app turns it on yet. With it on, a launch copies `link-bridge\WinUSB.dll` (in the editor's folder, never committed) into that launch's HX Edit copy, but only when the file's SHA-256 is `link_proxy.PINNED`: the CI build that passed step 2 live (`59a385db…`).
  - Without the right file, the launch goes on as always, with no proxy, and `trace.log` says why (`winusb-proxy-skipped`).
  - With the setting off, nothing changes, and a `WinUSB.dll` in a copy still stops the launch.
  - The test setting `HX_EDIT_WINUSB_PROXY`, with its guards, wins when both are there.
- **When the bridge is used.** `floor_send.bridge_ready` needs three things:
  - the setting;
  - Floor tools of `BRIDGE_CONTRACT` 3 (`store_input.py` `CONTRACT`);
  - the proxy's pipe, looked up without connecting.

  Then Send to Floor, Apply now and Check the Floor again start the send window with `--bridge` and don't close HX Edit.
- **Today's path.** Every tool run now sets `HX_LINK` itself: `usb` everywhere it did before (the start and close readings, the look change at close), and `pipe` only in the bridge window. A tool never picks the pipe on its own behalf.
- **The window through the bridge.** Words: "HX Edit stays open". A full send shows the shared time (about twice as long, `BRIDGE_PACE` 0.5) and a **Close HX Edit for a faster send** button. That button cancels after the current piece, closes HX Edit, and resumes the usual way where it stopped.
  - `no-bridge-port` / `bridge-busy`: the window says so in one line, and offers **Close HX Edit and go on** (today's path) or **Not now**. Nothing has changed on the Floor at that point.
  - `bridge-gone` (HX Edit closed meanwhile): the window goes on the usual way by itself. At the end it offers to open HX Edit Unbound rather than launching it.
- **Art packs' words** follow the state's `bridge` flag. For example, "About 80 min · HX Edit stays open" and an **Apply** button in place of **Close HX Edit and apply**. Without the flag they're unchanged.
- **Tests:** `tests/test_link_bridge_editor.py`.
- **The file for users** (v0.9.0): `setup.ps1` step 5c downloads `WinUSB.dll` from the release `link-bridge-2026-12-07` into `link-bridge\` and keeps it only when its SHA-256 is `link_proxy.PINNED`. Turning it on: `docs/FLOOR-SETUP.md`, "Live look".
- **Its log** (`%TEMP%\hx-unbound-winusb-proxy.log`): the pinned build appends to it and never trims it, and logs `WinUsb_AbortPipe on the IN pipe ...` every 100 ms while HX Edit is open (about 3 MB an hour; soak of 2026-12-14). The launcher tidies it before HX Edit starts and after it closes (`link_proxy.tidy_log`): a run of the same line becomes its first line plus a count, every other line stays, and only the last 512 KB are kept. A log the proxy still has open is left alone; a path set in `HXU_PROXY_LOG` is never touched. A quieter log needs a new proxy build (a new pin).
- **Not built yet:**
  - an in-app switch (today: one command that sets `"linkBridge"`);
  - the proxy's "fair turns";
  - the eMMC queue measurement (live).

**Estimate (honest).**
- Offline work, about 8 to 11 working days:
  - firmware review fixes, builder toggle and reference build: 1 to 2 days;
  - the Floor tools: 1.5 to 2 days;
  - writes, pacing and the queue measurement: 2 to 3 days;
  - the editor: 3 to 4 days.
- Live sessions: three short ones.
- Waiting on Dragon's review, and the soak.

About 2.5 to 3 weeks of calendar time. The biggest unknown is how long an eMMC write holds the Floor's command queue with HX Edit busy. If it's long, a full send through the bridge stays slow, and "close HX Edit for a fast send" stays the main way. Look changes, the everyday case, don't depend on it.

### Risks

- **The overlapped-read emulation against the real HX Edit.** It was tested against replays of 12 captures and a harness that drives it the way libusb 1.0.21 does, but never inside HX Edit. If it misbehaves, HX Edit stalls or loses the Floor. The pass-through run comes first for this reason. The way out is to close HX Edit; the DLL exists only in the test copy, and the next normal launch is clean.
- **HX Edit doing things the captures don't cover.** Large writes, preset saves and firmware-update mode aren't in the captures. The proxy forwards OUT transfers unchanged and passes non-Floor devices through, but don't save presets or run the Updater in this step.
- **The Frida hooks the launcher injects into HX Edit.** These work on the UI, not on USB, so a conflict is unlikely, but this is the first launch with both in place.
- **Timing on the Floor.** Our requests queue on the same command task as HX Edit's. Live, two requests in flight answered within 16 ms, so a read every 0.5 s should be unnoticeable. Writes (step 4 of the plan) need pacing.
- **A stream left open.** If our tool dies, the proxy sends a FIN for its stream, and the bridge port's 4 s heartbeat timeout is the backstop. TonePush's warning about wedged sessions is the reason someone stays at the Floor.
- **Antivirus.** An unsigned `WinUSB.dll` next to an exe looks like DLL hijacking. Check that Defender leaves the test copy alone before the session.

### The live steps (each needs Nick's yes in that session; someone at the Floor ready to pull power)

The Floor stays on the bridge-port firmware (status `1` at `0x28078498`).

1. **Pass-through, 10 minutes.** Launch the test copy with the proxy in forward-only mode. Set:
   - `LOCALAPPDATA=E:\Dev\HelixNam\research\costfix-appdata` (the test library of the earlier test launches, so Nick's own stays untouched)
   - `HX_EDIT_COPY_DIR=E:\Dev\HelixNam\bridge-test\copy`
   - `HX_EDIT_WINUSB_PROXY=<the CI artifact's WinUSB.dll>`
   - `HX_EDIT_WINUSB_PROXY_SHA256=<its SHA-256 from the CI log>`
   - `HXU_BRIDGE_OFF=1`
   - `HXU_PROXY_LOG=E:\Dev\HelixNam\bridge-test\proxy-passthrough.log`
   - `HXU_PROXY_LOG_FRAMES=1`

   Use HX Edit as usual, but save nothing: connect, change presets from HX Edit and from the Floor, turn a knob on the Floor, open a block, and look at an IR slot.
   - **Pass:** it behaves as without the proxy, and the log has the proxy's `loaded` line. With the bridge off, the proxy only forwards and logs nothing more: this step checks that the DLL loads and forwards inside HX Edit.
2. **Bridge on, HX Edit idle.** Close HX Edit, then launch it again with the same settings minus `HXU_BRIDGE_OFF`. This is the first run of the read emulation inside HX Edit. Use HX Edit for two minutes as in step 1, and check the log:
   - the `loaded` line ends with `pinned`;
   - the probe comes first: a SYN, a request and a FIN on `0x03EF`, then `bridge stopped`;
   - after it, a new `WinUsb_Initialize: device 0e41:4248` and `bridge started`, the pipe `open`, and HX Edit's three SYNs (`03ed`, `03ef`, `03f0`) with traffic going on.

   Then run:

   ```powershell
   & "E:\Dev\HelixNam\HX Edit Unbound\.venv\Scripts\python.exe" src\link_bridge\step1_four_streams.py --pipe --bridge-port 0x03F1 --floor-tools E:\Dev\HelixNam\hx-unbound-floor
   ```

   - **Pass:** `PASS`, and HX Edit stays connected and responsive.
3. **Bridge on, HX Edit busy.** Run the same command again, while Nick changes presets on the Floor and turns a knob, and while he edits a block in HX Edit.
   - **Pass:** `PASS`, HX Edit's screen follows the Floor throughout, and there are no stalls.
4. **Client exit.** Start the run and stop it with Ctrl+C after a few seconds.
   - **Pass:** the proxy log shows a FIN for `0x10F0`, HX Edit is unaffected, and an immediate rerun opens the port again.
5. **Close HX Edit normally.**
   - **Pass:** the proxy log has no `refused` or fail-closed lines.

Undo: nothing to undo on the Floor. Delete `E:\Dev\HelixNam\bridge-test` if wanted; Nick's install was never touched. If step 1 fails, stop and keep its log: the problem is the overlapped emulation, not the bridge port. After step 3 passes, the next step is plan step 4, one look change (`floor_look.py look` through the pipe). That needs a `PipeLink` in hx-unbound-floor's `hx_ctl`.

## Open questions

- Answered by step 1: one stream per device port; host addresses aren't checked.
- Whether our firmware can serve a second port (option G): yes, live on December 7 (Suddl3/hx-unbound-floor#53).
- Whether `0x50` eMMC writes send anything on the notify stream (design B, Notify).
- How HX Edit sends large writes (a preset save, the whole edit buffer): the first OUT messages that would span frames.
- Which pipe policies HX Edit's libusb sets on `0x81`, and the size of its read buffers (the step 2 log).
- Whether 0x50 pokes that write the eMMC hold the editor task long enough to matter to HX Edit (timed in step 3 or 4).
