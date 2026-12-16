# Floor settings in HX Edit (built)

A page in HX Edit Unbound that shows the Floor's Global Settings. The first version only shows them: it has no controls
and sends nothing that changes the Floor. Changing settings comes later, as its own step.

**State:** built and covered by offline tests (a stand-in for the Floor's link; made-up answers from the list's stock
defaults), and run once inside HX Edit with a Floor on our build (2026-12-16). What has not been tried is under
[To check on a Floor before release](#to-check-on-a-floor-before-release).

The list of settings, the commands and what a PC must not change are in hx-unbound-floor:
`helix-floor/docs/GLOBAL_SETTINGS.md` and `settings_list.json`.

## What the player sees

Mock-up with example values: [mockups/floor-settings.html](mockups/floor-settings.html).

A **Floor settings** button beside **Art packs** opens the page. It reads in the order and words of the Floor's own menu:

- **Ins/Outs, Preferences, MIDI/Tempo, Footswitches, EXP Pedals, Displays**, each split into the Floor's pages, with the
  settings in knob order. A setting is one line: its name, its value in the Floor's words.
- **Unbound**: our own settings, only those the firmware on the Floor has: a row is shown only when the build's marker
  (ID 57: its magic number and the ID's bit) and its 0x4f answer's feature word (`irfilter` for 61, `meter` for 74 and
  122) both say so. Model List View and Name Entry (118, 119) belong in Preferences page 2, knobs 5 and 6, but they are
  Look A's, outside the marker's framework, and the 0x4f answer has no word for Look A: nothing tells the editor a build
  has them, so they are not shown yet. (The marker's bit for 118 is the IR filter of older builds, which used that ID.)
- A value that differs from the default is marked, and **Changed only** hides the rest.
- The line at the top says when the values were read: "Read from your Floor when HX Edit opened, 19:42. Changes made on the
  Floor since then are not shown."

What it leaves out: settings the Floor's menu doesn't have (Variax, the tuner, settings for other Helix models), the
Global EQ, Powercab and DT25/50.

| Case | What the page says |
|---|---|
| No Floor found, or no answer in time | "Your Floor did not answer when HX Edit opened. Check that it is on, connected and running HX Unbound firmware. Then close HX Edit and open it again." No values, and none from last time |
| `"floorFirmwareAsk": false` in the settings | "Asking the Floor is turned off in settings.json (floorFirmwareAsk)." |
| The answer can't be read | "The Floor's answer could not be read." and the reason goes to `trace.log` |
| One value is not in our list | its number, with "not a value we know" |
| One value missing from the answer | "–", with "not in the Floor's answer" |
| Firmware other than 3.80.0 | no values: they are shown only from a Floor that answers 0x4f, and every HX Unbound Floor build is on 3.80.0. A Floor that does not answer 0x4f gets "did not answer" |
| Not a Helix Floor (another Helix that answers 0x4f) | the page is not shown: no button |

A value without a word in the list (the eight second-store settings have only the values seen so far) is shown as its
number with "not a value we know"; Mic In Low Cut (19.9 = Off), USB In 1/2 Trim and Digital Out Level show a plain number.

## How it reads them

One request, command 85 (0x55, "read all settings"). Stock firmware has it; HX Edit's own backup uses it. **No firmware change.**

1. The launcher already asks the Floor which firmware it runs (`floor_firmware.detect`, command 0x4f), before HX Edit
   takes the USB link. The settings request goes on that same open channel, right after a 0x4f answer the editor
   understands (`ask_floor(then=...)`, `floor_settings.Reading.take`), with the parameters HX Edit sends (`{}`).
2. The answer is unpacked twice: the reply's result (key 0x68) is a MessagePack string (0xda) whose bytes are a map of
   five groups, each a list of one-entry maps `{ID: value}` (nil, true / false, a whole number or a 32-bit float).
   hx_ctl's `Channel.request` unpacks the reply with `raw=True`, so the string comes back as its bytes, untouched (read
   as text it would not even decode). Groups 0 (IDs 150 to 164) and 2 (IDs 0 to 136) are used. This shape was checked
   against TonePush's capture of HX Edit backing up an HX Stomp on 3.80 (not copied into this repo): 15 + 137 values,
   group 4 nil on the Stomp. The test Floor's answer has the same shape (2026-12-16): the same 15 + 137 values.
3. The values are kept in memory for this launch and not written to `settings.json`, so an old reading is never shown as
   today's. The time of the reading is kept with them. trace.log gets one line (`floorSettings`): how long the request
   took and how many values came, or why it failed; never the values.
4. A failed or slow read never holds up the launch: the whole answer has 1 second (`floor_settings.TIME_LIMIT`; hx_ctl
   gives each read of the stream its own timeout, so each read gets only what is left), a "completes later" status is
   not waited for, and any error means "not read". Its errors are caught apart from the 0x4f question's, whose answer
   and what is kept of it are the same with or without it.
5. `"floorFirmwareAsk": false` (or `HX_EDIT_FLOOR_ASK=0`) sends neither request; the page says asking is off.

The request has to be independent of 0x4f: stock firmware does not answer 0x4f, but it does answer 85.

**Not while a backup or a restore runs.** The Floor builds the answer in a buffer that the restore uses too. At launch
HX Edit is not open yet, so that cannot happen; the later Refresh button has to check for it.

## Parts

| Part | What it does |
|---|---|
| `src/floor_settings.py` | sends the request, unpacks the answer, joins it with the list: the page's categories, pages and rows (name, value in words, default, changed, unknown, missing) |
| `src/floor_settings_list.json` | made from the firmware repo's `settings_list.json`: the menu rows and ours (not the marker), with the firmware version it was checked against. `python src/floor_settings.py list <hx-unbound-floor>/helix-floor/docs/settings_list.json` writes it again |
| `src/floor_firmware.py` | `ask_floor(then=...)` runs the settings request on its open channel, so the link is opened once; `detect(then=...)` passes it on |
| `src/start-hx-edit-nam.pyw` | keeps the page's view in memory (`FLOOR_SETTINGS`) and hands it to the Workbench with the menu options (`floorSettings`), like the firmware notice |
| `src/floor_settings.js` | the page and all its words, in the Workbench's colours |
| `src/workbench.html` | the **Floor settings** button beside **Art packs** in the Floor look panel's head (every layout that shows Floor look), and the page in its place |

Tests (`tests/test_floor_settings.py`), all offline with pytest: a made-up answer built to the known layout (the list's
defaults and a few made-up changes, no one's own settings) unpacked through a reply as hx_ctl reads it, a cut-off
answer, a setting missing, an unknown value, no Floor, stock firmware, a Helix that is not a Floor, a Floor that never
answers the second request (the 0x4f result unchanged), one time limit for the whole answer, asking turned off, that
nothing but 0x4f and 0x55 is ever sent, our rows hidden when the build lacks them, the list file's rules, and the page's
words in node. With `HX_FLOOR_SETTINGS_LIST` set to the firmware repo's list, the list file is checked to be what it makes.

## To check on a Floor before release

All of this only reads.

1. Done on the test Floor (2026-12-16, our build, a test copy of HX Edit with an empty library): 1564 bytes, 152 values,
   no row missing and no value without a name; the values matched the Floor's own menu when its owner compared them; the
   page opened in Floor look, scrolled, and Changed only showed the changed rows. HX Edit connected as usual after the
   request, and the Floor answered the same request again after HX Edit had closed.
2. The request took 16 ms of that launch (trace.log's `floorSettings` line has `ms`). If it ever adds a second or more,
   it moves after HX Edit's window is up.
3. The request works on stock firmware too, or the page says it did not answer.
4. How the editor learns that the Floor runs 3.80.0 when it has stock firmware, which does not answer 0x4f. Until that is
   settled the page is shown only for a Floor that answers 0x4f.
5. A request cut off by the time limit: the channel is closed with a FIN part way through the answer. That the next
   Floor job at the start (the capture store, the Floor read for Art packs) still gets its link afterwards.
6. Our rows on a build with the IR/NAM filter. (The DSP meter's two rows showed on the test Floor, the marker set.)

## Changing a setting (design, 2026-12-16)

Off unless settings.json has `"floorSettingsChange": true`. With it off the page is what it is today: no controls, and
nothing that could send a change is installed. There is no switch in the app until this has been tried on a Floor.

**Which settings.** Only rows marked `ok` in the firmware repo's list, that have a word for every value, and that the
page shows (our own ones only when the build has them). Everything marked `ask`, `later` or `no` stays read-only, and so
does a row whose value is missing or not one we know.

**How it goes to the Floor.** Through HX Edit's own link, the way captures go into the store (`floor_store_live.js`): HX
Edit's own request function, on its editor service (6), one request at a time, never while HX Edit has one of its own in
flight, and only in the HX Edit build whose functions pass the byte check. Not through the link bridge, whose list of
allowed commands stays as it is. The script takes commands 24 (read one) and 25 (write one) and no others.

**One change:**

1. Check on this PC: the switch, the ID, that the row may be changed, that the value is one of its words, and its type.
2. Read the setting (24). If the Floor's value or its type is not what the page showed, send nothing: show the Floor's value and
   say that it had changed on the Floor.
3. Write it once (25). Never sent twice by itself, whatever the answer.
4. Read it again (24). The page shows what the Floor says, never what was asked for.

| What happened | What the row says |
|---|---|
| The second read gives the new value | "Changed. It was First Block." with **Put back** (the same four steps, with the old value) |
| It gives another value | the Floor's value, "The Floor kept its own value" |
| The write was refused | the Floor's value, "The Floor refused the change" |
| No answer, or the link closed after the write was sent | "Not known whether it changed. Look at the Floor, or open HX Edit again." The row takes no more changes this session |
| HX Edit or another Floor job is busy, or not connected | "Not sent: " and why. Nothing was written |

**Not while a backup or a restore runs.** The script sees HX Edit's own requests; after a 85 or 86 of HX Edit's it refuses for
60 seconds ("HX Edit is backing up or restoring"). The launcher's one-Floor-job lock is held for the whole change.

**trace.log** gets one line a change: the ID, how it ended and how long it took. Never the values.

## Later steps, each its own decision

1. **Refresh, and live values.** With HX Edit open, the request has to go through HX Edit's own link or the link bridge (whose
   list of allowed commands would need 0x55). The Floor also tells a connected editor when a setting is changed on the unit, so the page could follow the knobs.
2. **Changing a setting.** Command 25, one setting at a time, for the rows marked `ok` first. The Floor does not check
   the value, so the editor has to check type and range, and read the setting back.
3. **The riskier ones** (output levels, MIDI, pedal polarity), with a confirmation that says what changes.

Phantom power, Sample Rate, and anything that isn't on the Floor's menu stay out.
