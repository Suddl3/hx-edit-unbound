# Sharing the Floor's USB link with HX Edit

Design note, December 6, 2026. Research only: nothing here has run against a Floor, and no code has changed.

## The question

Every Floor change made by our tools (Send to Floor, Apply now for a look, a background or a capture picture, Check the Floor again) needs Line 6 HX Edit closed, because HX Edit holds the Floor's only USB link. Can our tools talk to the Floor while HX Edit stays open?

## Answer and recommendation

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
| **A. Proxy `WinUSB.dll` in our HX Edit copy, with our own stream** | **Recommended.** No change to the installed HX Edit and no driver. It works for look, capture and background changes and the full send. Our tools stay as they are. |
| B. Inject our requests into HX Edit's own editor stream | Rejected. Each direction has an 8-bit stream sequence, the device drops the stream on any gap, and the receive window counts bytes. The proxy would have to renumber every later frame in both directions and hide our replies. One slip and HX Edit's session is gone. |
| C. A kernel filter driver on interface 0 (or UsbDk) | Rejected. It needs an EV-signed, Microsoft-attested driver that every user installs. Too much for a community tool. |
| D. Use Line 6's Interposer as a second client | Not available for the Floor (see above). It would only work if Line 6 routed `0x4248` through it. |
| E. Firmware takes look choices over **USB-MIDI SysEx** | Possible later. HX Edit never opens the MIDI ports (its WINMM imports are timers only), and `floor/auto/midi.py` already sends SysEx. It needs a hook in the ARM MIDI input path, which nobody has found yet. Firmware has to be flashed for every user, and 7-bit SysEx is far too slow for a full send. Its one advantage: no host hooking at all, on Windows and macOS alike. |
| F. Firmware works out more on its own, so the link is needed less | Complementary. hx-unbound-floor #49 already picks capture pictures by name. It can't learn choices made on the PC (which background, which gear art), so it doesn't remove the need for A. |

## Design of A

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

## Effort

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

What each result means for the design:

- **B silent (one stream per port).** Our requests have to share HX Edit's own editor stream. The proxy becomes a stream-level go-between on that one stream:
  - It renumbers the stream sequence numbers and window edges in both directions, so that HX Edit and the Floor each see a gapless stream.
  - It gives our requests ids (`0x66`) far from HX Edit's (`0xF000` and up), and takes replies with those ids out of the Floor's message stream.
  - That's the message layer, not just frames, and it can split a message across transfers.
  - Run C must pass first. This is several days more than the current design, and a proxy bug would now break HX Edit's own link, not only ours.
- **A silent, B answers (address filter).** Choose bridge addresses the Floor accepts, near HX Edit's (`0x1004` and up, past the ones HX Edit uses). The design is otherwise unchanged. Then rerun step 1 with `--bridge-host 0x1004`.
- **A and B answer.** The limit is the total number of streams (three). Run all four with `0x1004` to confirm; that leaves the same choice as one stream per port.

## Open questions

- How many concurrent streams the Floor firmware allows, and whether it checks host addresses (step 1).
- Which pipe policies HX Edit's libusb sets on `0x81`, and the size of its read buffers (the step 2 log).
- Whether 0x50 pokes that write the eMMC hold the editor task long enough to matter to HX Edit (timed in step 3 or 4).
