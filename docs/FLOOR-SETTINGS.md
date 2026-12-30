# Floor settings in HX Edit (built)

A page in HX Edit Unbound that shows the Floor's Global Settings and changes them. Nothing is sent until the player picks
a value: see [Changing a setting](#changing-a-setting-built-2026-12-16-on-by-default-since-2026-12-23).
`"floorSettingsChange": false` in settings.json makes the page read-only.

**State:** built and covered by offline tests (a stand-in for the Floor's link; made-up answers from the list's stock
defaults), and run once inside HX Edit with a Floor on our build (2026-12-16). What has not been tried is under
[To check on a Floor before release](#to-check-on-a-floor-before-release).

The list of settings, the commands and what a PC must not change are in hx-unbound-floor:
`helix-floor/docs/GLOBAL_SETTINGS.md` and `settings_list.json`.

## What the player sees

The look was chosen from drawings on 2026-12-16 (the old mock-up is gone: the page itself is the reference; draw
`src/workbench.html` with a made-up state to see it).

A **Settings** button in the Workbench's rail, below **Library** (in Classic+ the last of the sidebar's tools; on the
stage its full view), opens the page **under the chain, at full width**, only when the launcher made a page (a Floor
launch, a Helix Floor). Its close button and Esc close it, as the other tools; a block picked in the chain makes it give
way to the block's panel, as Levels does. Focus Mode and the classic view do not have it.

The head: **Floor settings**, "Read from your Floor at 09:45" (its tooltip: changes made on the Floor since HX Edit
opened are not shown), **Changed only** and close. Under the settings the legend: "Grey values can only be changed on
the Floor." (with changing off: "These can only be changed on the Floor.") and the orange dot, "not the Floor's default".

Two arrangements of the same rows, chosen by the page's own measured size (never the screen's):

- **Everything on one screen** whenever the width has room for it: five columns, Ins/Outs pages 1 and 2 |
  Ins/Outs pages 3 and 4, Displays | Preferences, Unbound | MIDI/Tempo | Footswitches, EXP Pedals. The columns are as
  wide as their widest row needs and share what is left. When the height is a little short the rows tighten, from the
  drawing's 33 px down to 28 (with smaller gaps between and around the groups; the words, switches and drop-downs keep
  their size): the loosest rows that fit in full. When even 28 px rows do not fit, the columns keep their place and
  scroll under the head, with the legend still under them; the scrolled place and the focus stay across a redraw.
- **The list by group** when the width has no room for the five columns, or when the height shows less than two
  thirds of the columns at their tightest (about 270 CSS pixels with the stock settings): below that a scrolling page
  of five columns hides more than it shows, and the list, one group at a time, shows each group whole or nearly. The
  groups on the left (each with "n changed"), the picked group's pages on the right (Page 1, Page 2, ...: two columns
  when there is room). Only the right side scrolls. Names and values wrap; nothing is cut. With very little height the
  legend makes room for the settings.

The room the columns need is measured once for what they hold, at each row height (a hidden copy, without any row's
message), so a message never makes the page change its arrangement, and a change of size only changes the rows in
place: it does not flicker at an edge. Scrolling columns also need a scrollbar's width (14 px) more than they hold.

With the stock settings and changing on, the columns need a page of about 1390 CSS pixels wide, and 489 high at 33 px
rows, 405 at 28 px. With the Workbench's own two paths in the chain that is a window of about 1460 CSS pixels wide:
1920 x 954 and 1920 x 975 at 100 % show everything on one screen, also with a split on path 1 (its lane B makes the
chain about 110 px taller: the rows tighten to 31 px at 975 high, 30 px at 954); a lower window, or 1920 x 954 at
125 % with a plain chain, scrolls the columns. 1366 x 768 and 1280 x 720 at 100 %, and 1920 x 954 at 125 % with a
split, get the list by group.

The [Unbound settings](#unbound-settings) are in the third column, under Preferences, and can make it the tallest.
Measured in a headless browser (not in the Workbench): against the three rows of an older build, a build with the meter
and the filter needs about the same height, the older-firmware line about 20 px more, and a Look A build about 70 px
more, so with a split on path 1 at 1920 x 954 or 975 its columns scroll a little.

A row: its name, then its value. A row that can be changed here (changing on, below) has a control: two short choices
are a switch (a radio group: the arrow keys move and pick, Tab goes in and out), more a drop-down (the system's own,
as wide as the value shown). A row that cannot is its value in plain grey words. A value away from the default has the
orange dot before the name (its label and tooltip say the default); the list by group also says "default: ..." under
the row. What happened to a change shows on a line under the row (Changing it on the Floor..., Changed. It was ...
**Put back**, the Floor kept its own value, refused, not known, it had changed on the Floor, not sent).

**Changed only** hides the rest: on one screen the groups with nothing changed drop out and the rest keep their
columns' order; in the list, only the groups with changes are listed.

It reads in the order and words of the Floor's own menu:

- **Ins/Outs, Preferences, MIDI/Tempo, Footswitches, EXP Pedals, Displays**, each split into the Floor's pages, with the
  settings in knob order. A setting is one line: its name, its value in the Floor's words.
- **Unbound**: our own settings, those the firmware on the Floor has: see [Unbound settings](#unbound-settings).
- A value that differs from the default is marked, and **Changed only** hides the rest.

What it leaves out: settings the Floor's menu doesn't have (Variax, the tuner, settings for other Helix models), the
Global EQ, Powercab and DT25/50.

| Case | What the page says |
|---|---|
| No Floor found, or no answer in time (each of these three: the message alone, no Changed only, no legend) | "Your Floor did not answer when HX Edit opened. Check that it is on, connected and running HX Unbound firmware. Then close HX Edit and open it again." No values, and none from last time |
| `"floorFirmwareAsk": false` in the settings | "Asking the Floor is turned off in settings.json (floorFirmwareAsk)." |
| The answer can't be read | "The Floor's answer could not be read." and the reason goes to `trace.log` |
| One value is not in our list | its number, with "not a value we know" |
| One value missing from the answer | "–", with "not in the Floor's answer" |
| Firmware other than 3.80.0 | no values: they are shown only from a Floor that answers 0x4f, and every HX Unbound Floor build is on 3.80.0. A Floor that does not answer 0x4f gets "did not answer" |
| Not a Helix Floor (another Helix that answers 0x4f) | the page is not shown: no rail button |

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

## Unbound settings

The settings our own firmware features add (hx-unbound-floor `helix-floor/docs/SETTINGS.md`, which also gives the
table's format). The editor keeps no list of them: the Floor's 0x4f answer ends with `set`, the settings table of the
build on it, with each setting's name, choices or range, default, place in a pack word (a Global Setting:
one of twelve IDs, 58 and 59 first) and the Unbound pages with their titles.

| The answer's `set` | What the page shows |
|---|---|
| the table | the settings, below |
| no such key, and the build's marker and feature words have rows the list knows (61, 74, 122: an older build) | those rows, and "Older firmware: update it to see them all." |
| no such key otherwise (a build without settings, or an older one) | "This firmware lists no Unbound settings." |
| a later format | "Update HX Edit Unbound to see this Floor's Unbound settings." |
| nil (the build did not find its table), or anything that does not hold together | "The Floor's list of Unbound settings could not be read." (never a failed launch) |

- **Where:** the **Unbound** group of the page, in the Floor's page order with its page titles (in the columns the word
  "Unbound:" is left off each title). Look A's two switches are on their page there when the Floor has them on one
  ("Unbound: Look A"); on older builds they are on Preferences page 2, as on the Floor, tagged "Unbound". The old rows for 61, 74, 122, 118 and 119 are not shown for a build that sends the key, read or not.
- **Values:** the pack words come with the other settings (command 85). A word is valid only with its mark in bits
  30..27; a bad word, or a value above a setting's range, reads as the default, as on the Floor.
- **Changing** is off with `"floorSettingsChange": false`, as for the other rows. A choice is a switch or a drop-down, a number
  a box with its range. One change: read the word (24) right then, check the setting still has the value the page
  showed, put only its field into that word, write the word once (25), read it again and show what it says (every
  setting of the word, so one turned on the Floor meanwhile shows too). An invalid word is written from all defaults.
  A vid is never written. A knob turned on the Floor between that read and the write, on another setting of the same
  word, would be put back: the read is right before the write to keep that window small, and a write refused because
  HX Edit was busy starts again from the read.

**Back up and restore** (the two buttons at the top of the page, only with a table; Restore only with changing on).
The file is chosen in Windows' own dialog.

- The file is JSON: `{"kind": "hx-unbound-floor-settings", "format": 1, "settings": {"0xCD": {"value": 2, "name":
  "DSP Meter Paths", "page": "Unbound: DSP Meter", "legacy": 122}, ...}}`. A setting is named by its **vid**, which is
  the same in every build that has it and is never reused; name, page and `legacy` (the plain ID older builds used) are
  only for a person reading it. With changing on the words are read again first; otherwise the file holds the values
  read when HX Edit opened, and the page says so.
- Restore changes only the settings the build on the Floor shows. The page first asks,
  with how many it would put back; nothing is written before the answer. A setting whose value in the file is not a
  whole number inside its range is left as it is and listed, and so are settings the build lacks. Settings the file does
  not name are left as they are. Each word is read, written once with all its new values and read again; nothing is
  written where the Floor already has the values. A write not known stops the restore.
- The same file moves settings between builds. A firmware install keeps the pack words itself.
- **The first start's question** (which screens, Default or Look A; pack word 62): that it was answered is a setting the
  Floor shows on no page, so it is never in a file and never written. A file from older firmware has none of Interface,
  Block Pictures, Focus View or Model Names, and writing another setting of that word leaves their bits as they are.

### To try on a Floor

On a build with settings, a test copy of HX Edit, the switch on.

1. The Unbound group shows the pages and titles of the Floor's Global Settings > Unbound, with the same values; an older
   build shows the older-firmware line.
2. Change a choice: it shows on the Floor (its page repaints), and one field only of its word changed. A pack word is
   the first 32-bit value HX Edit is asked to send by this route: the trace line ends `changed`.
3. Turn another setting of the same word on the Floor between two changes from the page: it stays as turned.
4. Back up, change some settings on the Floor, restore: they come back. Restore the same file on a build with fewer
   features: the missing ones are listed, the others set.
5. Restore Global Settings on the Floor, then reopen: every Unbound setting at its default.
6. HX Edit's own backup and restore with a pack word set: the word comes back as it was (HX Edit names 58 and 59 as
   pedal ranges, so it may clamp them).
7. Look A's two switches on a Look A build.

## The metronome tile

A preset can hold its own Beats and Accent for the Floor's metronome (firmware with **Per Preset** on the Metronome
page). A tile in the top bar shows them. It is no block: it takes no place in the chain and no DSP.

- **Where:** beside the tempo in the Workbench, Classic+ and Rig on stage; before the DSP numbers in Focus Mode, which
  shows no tempo. The classic view has none.
- **The tile** shows the beats and the accent mark in force, and whose they are: "This preset" or "Global".
- **A click** opens Beats (2 to 12), Accent and **Use the global settings** where the block's knobs are. Close, Esc, a
  picked block or another tool brings the block back.
- **Per Preset off:** the global values are in force, and the controls say so, are locked, and offer **Turn Per Preset
  on**, which goes through the settings sender above as any Unbound setting.
- **When there is a tile:** the settings table of the 0x4f answer has Per Preset (vid 0xED), and reading number 238 has
  worked. With `"floorSettingsChange": false` there is none, since nothing can be read or written.

**The values** are number 238 in commands 24 (read) and 25 (write), through `src/floor_settings_live.js`:

| Bits 0..7 | Means |
|---|---|
| 0 | no values of its own: the global ones |
| 1 to 22 | 1 + 2 x (beats - 2) + accent (0 or 1) |
| 255 | made by a newer version: shown as such, never written |

Bits 8..15 are the Floor's **load count**: one up (255 goes to 0) with every preset it loads or is sent whole. A write
carries the count of the values the player saw. The Floor refuses another count with -3 and changes nothing, so a write
that comes after a footswitch has changed the preset cannot land in the new one.

- 238 is no setting: it is not in the table, in command 85's answer, in the settings file or in the kept copy. 237 (Per
  Preset) is never written as a number of its own, only in its pack word.
- Error -3 while a preset loads means "ask again" and is not shown. Three other errors in a row to the
  first read mean a build without the number: no tile, and it is not asked again.
- It is read after a preset has loaded (also the same one again), when the window gets the focus, and every 5 s while the
  controls are open. With them closed nothing is asked in between. The focus reads the global beats and accent again too.
- A change is read, written once and read again. A value that changed on the Floor meanwhile is shown and nothing is
  written. A drag sends its end only. Reading and changing presets never write. An answer, or a change still waiting,
  that belongs to the preset before is dropped. So is one whose reading has another load count; it is never written with
  the new count. After a refused
  write the count is read again: the same one means a Floor that was loading, and the write is tried again.
- HX Edit can follow a preset change late (4.6 s was seen). While it still names the preset before, the tile shows
  "Reading…" and takes no change. That is known from the load count against the loads HX Edit has told of, and from the
  number when a page of ours asked for the preset. HX Edit raises the count too when it sends a whole preset (some chain
  edits and Undos); then the tile reads for up to 8 s and goes on.
- A second word from HX Edit about the same preset reads the values again, and the ones shown stay meanwhile.
- The controls belong to the preset they were drawn for and are made again for another: a knob held while the preset
  changes sends nothing.

**Save.** HX Edit does not know these values, and it saves only a preset it holds for changed: its Save (Ctrl+S, the File
menu, and so the page's button) does nothing, without a word, while its own changed state is off. That state is one byte
of its edit buffer, not its undo position. So a change the Floor took sets it, with HX Edit's own setter (`setChanged` in
`src/target_binding.js`): no undo step, no value, nothing sent. HX Edit's Save then tells the Floor to store the Floor's
own edit buffer, which holds the values.

- The page's dot stays lit while the values are unsaved, until HX Edit reports the save or has cleared its changed state
  after one. That holds for HX Edit's own Save too, and for the page's button with any other change. A Save that is not
  confirmed within 8 s is said on the page, and the dot stays.
- An Undo or Redo in HX Edit can take its changed state away while the Floor still has the unsaved values. The next
  reading (every 250 ms while the Workbench or Focus Mode is shown) sets it again.
- `"metronomeMarksPreset": false` in settings.json turns all of this off. Then the values are saved only together with
  another change, and no dot shows them.

**Limits**

- Undo does not take a change of these values back. The controls say so.
- HX Edit's own yellow dot is drawn again only at its next event, so it can light later than its Save works.
- Exports, copies and backups made with HX Edit do not hold the values. The controls say so.
- HX Edit sends the whole preset for some chain edits and Undos, without these values; what the Floor keeps then is the
  firmware's part.

**To try on a Floor**

1. Change Beats and nothing else: the tile and the Floor's metronome agree, the page's dot is lit, HX Edit's undo position
   has not moved.
2. Save with the page's button, load another preset, come back: the values are there, and the dot went out only after the
   save. The same with HX Edit's Ctrl+S and with its File menu.
3. Turn a knob, change Beats, then Ctrl+Z: the knob goes back, the beats and the dot stay, and Save still saves.
4. Change Beats and a look in one preset, in both orders; undo and save each.
5. Change presets quickly with the controls open, from HX Edit and with footswitches, also while a knob is held:
   no preset gets marked or changed by itself.
6. Change presets with a footswitch and watch the tile until HX Edit follows: "Reading…" under the old name, then the
   new values, with no second "Reading…".
7. Change Beats on the Floor with the controls open: the tile follows within 5 s.
8. Turn Per Preset off and on: the tile, the controls and the settings page agree.

## Parts

| Part | What it does |
|---|---|
| `src/floor_settings.py` | sends the request, unpacks the answer, joins it with the list: the page's categories, pages and rows (name, value in words, default, changed, unknown, missing) |
| `src/floor_settings_list.json` | made from the firmware repo's `settings_list.json`: the menu rows and ours (not the marker), with the firmware version it was checked against. `python src/floor_settings.py list <hx-unbound-floor>/helix-floor/docs/settings_list.json` writes it again |
| `src/floor_firmware.py` | `ask_floor(then=...)` runs the settings request on its open channel, so the link is opened once; `detect(then=...)` passes it on |
| `src/start-hx-edit-nam.pyw` | keeps the page's view in memory (`FLOOR_SETTINGS`) and hands it to the Workbench with the menu options (`floorSettings`), like the firmware notice |
| `src/floor_unbound.py` | the settings table of the 0x4f answer, the values in the pack words, the Unbound rows of the page, the settings file |
| `src/floor_unbound_files.py` | Back up and Restore: the chosen file written or put back, and what the page says |
| `src/floor_settings.js` | the page, its two arrangements, the put-back question and all their words, in the Workbench's colours |
| `src/workbench.html` | the **Settings** rail button below **Library** (Classic+: its tools' box), the page under the chain (`#tool.settings`, no card) or as the stage's full view, the button's dot while the put-back question is open |
| `src/workbench_layout.js` | the tool's sizes: under the chain; the stage's full view |
| `src/floor_settings_change.py` | changing one setting (only with the switch): the checks on this PC, then read, write once, read again through the script |
| `src/floor_settings_live.js` | the script inside HX Edit that sends 24 and 25 through HX Edit's own link (loaded only with the switch) |
| `src/floor_metronome.py` | the metronome tile's reads, writes and view (number 238), and when a change marks the preset |
| `src/metronome.js` | the tile and its controls' words, for the Workbench's page and Focus Mode's |
| `src/floor_settings_keep.py` | the kept copy (floor-settings.json), noticing a reset, what differs and putting it back (only with the switch) |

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

## Changing a setting (built 2026-12-16, on by default since 2026-12-23)

**State:** built as designed below and tried on the test Floor (2026-12-16, below), with offline tests (`tests/test_floor_settings_change.py`, the script
against a fake HX Edit in `tests/floor_settings_live_probe.cjs`). What still has to be
tried on one is under [To try on a Floor](#to-try-on-a-floor-before-the-switch-goes-in-the-app).

### What was built

- **The list** (`floor_settings_list.json`, `build_list`): each row keeps the firmware list's `pc` and `type` (for our own
  settings the fields under `ours` first) and `change`: `ok`, a whole number or on / off, and a word for every value of
  its range. The 25 `ok` rows all qualify; nothing else does. The editor holds no list of IDs of its own.
- **The page** (`floor_settings.js`): a row that may be changed shows its value as a switch (two short choices) or a
  drop-down with the Floor's words (Tab reaches it). A pick sends `floorSetting {id, to, from}` to the launcher. While a
  change runs every control is greyed and the row says "Changing it on the Floor…". The results are the design's table, plus "It had changed on the Floor.
  Nothing was sent." for step 2. **Put back** follows a change of this launch. The default mark and **Changed only**
  follow the values the Floor gave back (a row being changed stays in Changed only until it ends).
- **The checks** (`floor_settings_change.Changes.checked`): the switch, the script in place, an ID of the list marked
  `change`, shown on the page (our own only when the build has them), not locked, a current value of the row's type that
  has a word, `from` equal to that value, `to` one of the words; sent as `true` / `false` for a bool row and as a whole
  number for an int row. Anything else never reaches the script.
- **The sender** (`floor_settings_live.js`): makes the params itself from (command, ID, value); any command but 24 and 25
  is refused before anything is sent. A value is true / false or a whole number up to 0xffff; the settings that may hold a pack word also take a pack
  word of the Unbound settings. The same byte guards, in-flight count, hold and fault rule as the capture store's
  sender, the transport walked to before every request, and nothing for 60 s after an 85 or 86 of HX Edit's own (counted
  from the start and the end of it).
- **With the capture store's sender**: both hook the same function and share one gate (`floorLinkGate`): whoever holds
  it sends, the other refuses as busy, so they never send at once and neither ever holds the other's request. The
  store's sender without a gate behaves as before. The launcher's `FLOOR_JOB` serialises them as well.
- **The launcher**: the script, its hook and its two exports go into HX Edit unless `"floorSettingsChange"` is exactly
  `false`, and only when the page was read from this Floor at the start; otherwise nothing of it is loaded.

Choices the design left open: after the write, HX Edit's own codes -19, -25, -28 and -2000 count as "not known" (the write
may have gone), -1000 (an error answer without a code) as refused. A refusal of the script for busy sent nothing, so it
is asked again for up to 1.5 s (8 s for the read after the write); no answer to the write itself is ever asked again.

### How HX Edit reaches service 6 (read from HX Edit 3.82's file, the copy whose SHA-256 is `EXE_HASH`)

Proven from the code:

- The editor service is `HelixEditorService`, vtable `0x965244` (RTTI `.?AVHelixEditorService@@`), constructor `0x51acb0`
  (it calls the base `0x553a70` and writes the vtable).
- `HelixEditorLibrarian`'s connect (its vtable slot `+0x1c`, `0x502510`) builds it and stores it at **editor + 0x140**
  (`mov [esi+0x140], eax` at `0x502a6f`), and the librarian service at + 0x148 (constructor `0x538800`).
- HX Edit's own write-one (`0x534c90`) and read-one (`0x525690`) take the service as `this`, call `isReady(1)`
  (`0x554020`), and call `0x477410` with `ecx = [service + 0x38]`, service **6**, command **0x19** (at `0x534eeb`) and
  **0x18** (at `0x5257cb`). The editor calls the write-one with `[editor + 0x140]` (its vtable slot `+0x40`, at
  `0x516eba`); 83 of the 115 calls of `0x477410` push service 6, all with `[reg + 0x38]`.
- **Params:** the write-one builds a map `{118: the ID (16 bits), 119: the value}` (key variants `0x76` and `0x10077`; the
  encoder writes a key of that kind as its low 16 bits, `0x5a8cfb`, so 119); the read-one sends `{118: id}` and reads key
  119 of the result. This matches the firmware repo's GLOBAL_SETTINGS.md (TonePush's captures).
- **Types through HX Edit:** the decoder (`0x5a8030`, via `0x5a7dc0`) makes msgpack true / false a bool variant (`0xb`), a
  positive whole number an unsigned 64-bit one (`7`), a negative one a signed one (`6`); the request function encodes the
  params with flag 0 (`0x47771a`), and with flag 0 the encoder writes `0xb` as `0xc3` / `0xc2` and `7` in its shortest
  form. The reader thread decodes the Floor's answers with the same decoder (`0x462d3f`; its flag changes only strings).
  So a bool goes and comes back as a bool, a number as a number, in the same bytes.

Inferred, not proven: that the editor service has its own transport, apart from the librarian's (hx_ctl opens one
stream per service; nothing here depends on it: the in-flight count is per transport, and the gate keeps the two senders
apart either way). The second check, as for the store: the hook's `seen` map must have HX Edit's own service-6 requests
on the same transport, or nothing is sent ("transport-changed").

### Tried on the test Floor (2026-12-16, our build, a test copy of HX Edit)

Nine changes, all ending `changed`, 46 to 62 ms each (read, write, read again), none held up and none busy:

- Tap Tempo LED (26, on / off), Preset Numbering (27), DSP Meter Paths (122, ours) and Pedal Position Display (102),
  with the mouse and the keyboard, each put back. All 152 values were the same at the end as before the first change, read
  over USB after HX Edit had closed.
- Seen on the Floor's own screen (its mirror, through the link bridge): the preset number went from 08B to 029 and the
  meter went away. **The Floor does not redraw its top bar by itself for a change from the PC**: both showed at the next preset change.
- With Look A's header, DSP Meter Paths "Numbers" draws the same as "Meters" (`look_header.c` only looks at Off).
- HX Edit's own requests on the editor service: 25 to 45 by the time of the first change, then a few for each click.

Steps 1, 3 and part of 7 below are done. Not tried: 2, 4 (whether a change outlives a power cycle), 5, 6, 8, and the IR/NAM filter (61).

### To try on a Floor (before the switch goes in the app)

Reads first, then one harmless write. On a test copy of HX Edit, with the Floor's own menu open beside it.

1. Turn the switch on, open HX Edit Unbound with the Floor: trace.log has `floorSettingsLive ready`; the page shows
   controls on the 20 stock `ok` rows. Change nothing yet; each change's line in
   trace.log has `hx6`, HX Edit's own requests so far (does its editor service talk all the time, and so how often is it busy).
2. **A read only:** turn Tap Tempo LED on the Floor's own menu, then pick the other value on the page. Step 2 must say
   "It had changed on the Floor. Nothing was sent." and show the Floor's value: 24 worked, and 25 was not sent.
3. **The first write:** Tap Tempo LED (26, on / off) from the page, then **Put back**. The LED and the Floor's menu follow;
   trace.log has two `floorSettingsChange` lines ending `changed`.
4. A whole-number setting: Auto Impedance (127), then Put back. Then turn the Floor off and on: the value stays (the
   Floor saves 300 ticks after a change).
5. HX Edit's backup, then a change within a minute: "Not sent: HX Edit is backing up or restoring."
6. A capture sent to the store, then a change, then another send: each goes, none says busy for long.
7. Our own settings (61, 74, 122) on a build that has them. Preset Numbering (27) too: the Floor tells an editor about a
   change made by anyone but the PC, so HX Edit's own preset list may keep the old numbering until it is opened again.
8. The Floor unplugged during a change: "Not known whether it changed", that row locked, the others still work after
   HX Edit reconnects.

### The design, as it was written

On unless settings.json has `"floorSettingsChange": false` (until 2026-12-23 it was off unless `true`). With it off the page
has no controls, and nothing that could send a change is installed. There is no switch for it in the app.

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

## Putting settings back after a firmware install (built 2026-12-16)

**State:** built and covered by offline tests (`tests/test_floor_settings_keep.py`: a temporary folder for the file, the
stand-in Floor of the change tests; `tests/test_floor_settings.py` `PageLookTests` for what the page draws and sends).
Run on a Floor 2026-12-16 with a made-up copy, and one real install noticed (step 6 of
[To try on a Floor](#to-try-on-a-floor)). The design as written is below
([The design](#the-design-for-putting-settings-back)).

### What was built

- **The kept copy** (`src/floor_settings_keep.py`): `floor-settings.json` beside settings.json, `{version: 1, about, at,
  values: {"ID": value}, own, question?}`; the values of the page's rows only (ours too), true / false, whole numbers and
  floats as the Floor gave them. Written whole (a temporary file in the same folder, then a replace). A file that cannot
  be read, does not parse, has a value of another kind, an `own` that is not a list of IDs, or a version above 1 is
  **left alone** and means "no copy": nothing is read from it and nothing written over it, a change on the page included
  (trace.log: `floorSettingsKeep` `damaged`, `newer` or `unreadable`).
- **Our own settings in the copy** (`own`): the IDs of ours the build had when the copy was kept (`floor_settings.own_ids`:
  its marker and feature words). The values hold every row the answer had, so they can hold a raw value for one of ours
  the build did not have; `own` says which were the player's. Each new copy (`first`, `kept`, `closed`, Leave them, the
  end of a put-back, a page change that closes the question) records the build on the Floor then; `reset` keeps the old
  copy's record; a change of one of ours from the page while the question is open adds that ID (its value is now this
  build's). A copy written before `own` was added (main from PR 80 until this fix; no release had the kept copy) has
  none: it is read as "none of ours known", so none of our rows is listed for it until the next copy is kept.
- **Only with changing on:** the launcher (`floor_settings_kept`) reads and writes the file only when
  `floor_settings_changing()` is true (not `"floorSettingsChange": false`, and the page read at this start). With the switch off
  no file is read or written.
- **At each start** (`Keep.at_start`), one of: `first` (no copy yet: the reading is kept), `kept` (no reset: the reading
  replaces the copy), `reset` (the question opens: written into the file as `question: {since}`, the values left as they
  were), `open` (a question from an earlier start: nothing is written), `closed` (an open question where nothing differs
  any more, by hand on the Floor: the reading is kept).
- **The reset rule** (`looks_reset`): the stock rows the copy had away from their default are all at their default in
  the reading; when that is one row, every stock row the Floor gave is at its default too. Our own rows never count. A
  row missing from the answer is not "at its default".
- **What differs** (`differences`), in the page's order, each `{id, name, now, was, ours}` (`now` and `was` in the
  Floor's words; `now` null when the answer lacks it); our own rows only when **both** builds have them: the one on the
  Floor now and the one the copy was kept from (its `own`). An install from a build without one of ours to a build with
  it never lists that row (the old value was not the player's); a copy without `own` lists none of ours. Stock rows are
  unchanged by this:

  | Group | Rows |
  |---|---|
  | `ticked` | `ok`, the kept value one of its words, the Floor's value of the row's type |
  | `asked` | `ask`, a whole number or on / off, the kept value of the row's type inside the row's `range` |
  | `floor` | the rest, with `because`: `later`, `no`, `float`, `range` (not known), `value` (another type, outside the range), `missing` |

- **The one check** (`sendable(row, value)`): an `ok` row the page may change with a value that has a word, or an `ask`
  row of type int / bool with a known `range` and the value of that type inside it. Used to make the groups and again for
  each row at the moment of sending. `later`, `no`, floats and rows without a known range never pass.
- **The list file**: `build_list` adds `why` (the firmware list's reason, for developers) to rows other than `ok`, and
  `range` ([min, max]) to `ask` rows that are a whole number or on / off. `change` is unchanged (the page's everyday
  controls: `ok` rows only). 23 `ask` rows have a range; the second store's eight and Global BPM have none.
- **Put back** (`{"floorSettingsBack": {"do": "putBack", "ids": [...], "at": copyAt}}`): refused whole unless the question
  is open, nothing runs, `at` is this copy's time, and every ID is listed now as `ticked` or `asked`, once. Only those
  rows, in the page's order, one at a time, each through `Changes.change` (the same read, single write and read again as
  a pick), always to the kept copy's value (the message carries IDs only). It stops at the first "not known"; refused,
  kept, changed on the Floor and not sent rows do not stop it. A row already at the kept value is `same` (nothing sent).
- **Leave them** (`{"do": "leave", "at": copyAt}`): the Floor's values as this launch knows them become the copy; the
  question closes.
- **After a run** the question stays open while anything still differs (unticked rows, rows to set on the Floor, rows that
  did not go), so the next start asks again; when nothing differs it closes and the Floor's values are kept.
- **A change on the page** that ends `changed` goes into the copy (`Changes.on_done`), also while the question is open.
  A refused or kept change leaves it.
- **FLOOR_JOB per row, not for the whole run.** Each row is a whole change on its own (its own read first), so holding the
  lock between rows adds nothing, and it would keep the capture store's sender waiting for the whole list and need a
  lock that can be taken twice. The run holds the changes' own one-at-a-time lock throughout instead: a pick on the page
  meanwhile says "another change was still going", and the page's controls are greyed (`changing`).
- **trace.log** `floorSettingsKeep`: the start's event with the count of each group; `put-back` with the IDs; each row's
  `floorSettingsChange` line as for a pick; `put-back-end` with the IDs, how many ended each way, the ID it stopped at, and
  whether the question closed. Never a value.

**The page's data** (`floorSettings.putBack`, only when there is a question or a run of this launch to report):

```
{state: 'asking' | 'running' | 'done', open, copyAt: '2026-12-14T19:42:05',
 groups: {ticked: [row], asked: [row], floor: [row + because]},
 progress: {done, of, id},                       while running
 results: [{id, name, state, why?}],             after a run: changed, kept, refused, unknown, floorChanged,
                                                 notSent (why), same, notTried, skipped
 counts: {ticked, went, same, notWent},          after a run
 notice: 'serial' | 'unavailable'}               Put back did not start
```

`floor_settings.js` has the words (`WORDS.back`, and `WORDS.askWhy`: the player's reason for each `ask` row, by ID),
`backView(data, earlier)` (the question, its rows and the results as words) and `backMessage(putBack, 'putBack' | 'leave',
ids)`. `Page(send, sendBack)` sends the answers through `back(answer)`, which `workbench.html` sends as `floorSettingsBack`.

**What the page shows.** Nothing opens by itself: while the question is open the **Settings** rail button has an orange
dot. Opened, the page shows the question in place of the settings: "Put your settings back?", the reset line, then
"What you had on December 14" (the copy's day as a person says it): a row each with a tick box, its name, now → was;
the `ticked` rows ticked, the `asked` rows not, each with its reason ("Changes how loud the outputs are. Tick it to put
it back."). **Put back N settings** counts the ticks; **Leave them as they are** answers `leave`. Beside them, **Set
these on the Floor** ("HX Edit doesn't change these.") with the value to set (and the reason only when it is not just
that HX Edit does not send it). **Show all settings** goes to the normal page, where a strip brings the question back.
While a run goes the boxes and buttons are greyed, the run's rows stay ticked, the row being sent says "Putting it
back…" and the progress is beside the buttons. After it each row has its result, nothing is ticked, the rows that did
not go may be ticked again (a locked row never), and one **Done** stands in place of the two (with Put back again only
when something is ticked): Done answers as Leave them while the question is open, and shows the settings. A row that
went stays listed with its result (the page keeps the rows it was shown; the launcher no longer lists them).

### Tried on the test Floor (2026-12-16, a test copy of HX Edit, a made-up kept copy with the question open)

- First start: `first`, the kept copy equal to the reading. Second: the dot on Settings, nothing opened by itself, the two
  rows whose kept values had been made up (Tap Tempo LED and Pedal Position Display).
- Put back: two changes ending `changed` (47 and 46 ms, 93 ms in all), `closed`. Read over USB with HX Edit closed: those two
  of 152 values differed, nothing else.
- Third start, the way back: one put back from the list with the other unticked, then the other set on the page itself,
  with the mouse. The question closed. All 152 values were as before the first start, and the Floor's screen the same.
- Fixed after the first run: when the last row went, the page lost the rows' values and said the new copy's day; the
  button's count fell during the run; the focus was lost after it; and setting the last row from the page left the
  question open with an empty list.

Not tried here: noticing a reset (a real install was noticed later, step 6 below), `ask` rows, a row that is refused or not known.

### To try on a Floor

On a test copy of HX Edit, the switch on, and a Floor whose settings are worth nothing to anyone.

1. Open HX Edit Unbound once: `floor-settings.json` appears beside settings.json; trace.log has `floorSettingsKeep first`.
2. Change two `ok` rows and one `ask` row on the Floor's own menu (say Preset Numbering, Auto Impedance, Guitar In Pad),
   open HX Edit again: `kept`.
3. Global Settings > Restore on the Floor (the same as an install, for this rule), open HX Edit: `reset`, the two `ok`
   rows ticked, Guitar In Pad asked with its reason. Close and open again: `open`, the same list.
4. Put back with only the ticked rows: two `floorSettingsChange` lines ending `changed`, then `put-back-end`; the Floor's
   menu shows them; Guitar In Pad still listed.
5. Leave them: `left`; the next start is `kept`.
6. A real firmware install: **noticed on a Floor 2026-12-16** (a test copy of HX Edit, from a build without the IR/NAM
   Slot Filter to one with it): `reset`, and the three stock rows the install had reset were listed right and put back.
   But "IR/NAM Slot Filter: On -> Off" was also ticked, and put back switched the new build's filter off: the kept copy
   held the old build's raw 0 for a setting it did not have, and only the build on the Floor was checked. Fixed: the
   copy records its build's own settings (`own`) and a row of ours is listed only when both builds have it
   (`test_an_own_setting_the_old_build_did_not_have_is_not_listed`). Not yet tried again on a Floor: an install of the
   same build (`reset`, our own rows not listed when they did not change), and one between two builds with the filter.

Also not tried: a value the Floor gives as a number for an on / off row (it would be listed under "Set
these on the Floor").

### The design for putting settings back

A firmware install resets the Floor's stock settings to their defaults (ours are kept by the firmware). The editor is closed
during an install, so it can only put back what it wrote down at an earlier start.

**The kept copy.** `floor-settings.json` beside settings.json: the last reading that was the player's own, with its time. On
this PC only, never in trace.log or a report. A change made on the page goes into it too. Only while changing is turned on.

**Noticing a reset.** The 0x4f answer has no build number, so the values say it: the settings the kept copy had changed are
at their defaults again (two thirds are enough when there were three or more, so one turned by hand since doesn't hide it;
one setting alone counts only when every stock setting is at its default). Auto Impedance away from its default
says nothing either way: the firmware starts it at another value than its reset gives. Global Settings >
Restore and the footswitch reset look the same, so the page says what it sees: "Your Floor's settings are back at their
defaults, as after a firmware install." Until the player answers, the kept copy is not replaced.

**Putting back.** A list of what differs: the name, what it is now, what it was. One of our own settings only when the
build on the Floor has it and so did the build the copy was kept from: a setting new in this build has no value of the
player's to put back. A copy kept before the editor wrote down its build's own settings lists none of them.

| Rows | In the list |
|---|---|
| `ok` | ticked |
| `ask`, a whole number or on / off | not ticked, with the reason from the firmware list ("changes how loud the outputs are") |
| `later`, `no`, or a value that is not a whole number | shown under "Set these on the Floor", with the old value; never sent |

**Put back** sends the ticked rows one at a time, each with the same four steps as a single change. It stops at the first
"not known", and says how many went and which did not. **Leave them** keeps the Floor as it is and makes that the kept copy.

Never by itself: nothing is written without the click.

## Later steps, each its own decision

1. **Refresh, and live values.** With HX Edit open, the request has to go through HX Edit's own link or the link bridge (whose
   list of allowed commands would need 0x55). The Floor also tells a connected editor when a setting is changed on the unit, so the page could follow the knobs.
2. **Changing a setting.** Built for the rows marked `ok` (above), behind its switch; the rows marked `ask` next.
3. **The riskier ones** (output levels, MIDI, pedal polarity), with a confirmation that says what changes.

Phantom power, Sample Rate, and anything that isn't on the Floor's menu stay out.
