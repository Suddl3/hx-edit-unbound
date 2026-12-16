# Floor settings in HX Edit (design, not built)

A page in HX Edit Unbound that shows the Floor's Global Settings. The first version only shows them: it has no controls
and sends nothing that changes the Floor. Changing settings comes later, as its own step.

The list of settings, the commands and what a PC must not change are in hx-unbound-floor:
`helix-floor/docs/GLOBAL_SETTINGS.md` and `settings_list.json`.

## What the player sees

Mock-up with example values: [mockups/floor-settings.html](mockups/floor-settings.html).

A **Floor settings** button beside **Art packs** opens the page. It reads in the order and words of the Floor's own menu:

- **Ins/Outs, Preferences, MIDI/Tempo, Footswitches, EXP Pedals, Displays**, each split into the Floor's pages, with the
  settings in knob order. A setting is one line: its name, its value in the Floor's words.
- **Unbound**: our own settings, only those the firmware on the Floor has. Model List View and Name Entry are shown in
  Preferences, where the Floor has them.
- A value that differs from the default is marked, and **Changed only** hides the rest.
- The line at the top says when the values were read: "Read from your Floor when HX Edit opened, 19:42. Changes made on the
  Floor since then are not shown."

What it leaves out: settings the Floor's menu doesn't have (Variax, the tuner, settings for other Helix models), the
Global EQ, Powercab and DT25/50.

| Case | What the page says |
|---|---|
| No Floor found, or no answer in time | "Your Floor did not answer when HX Edit opened. Close HX Edit, check that the Floor is on and connected, then open it again." No values, and none from last time |
| `"floorFirmwareAsk": false` in the settings | "Asking the Floor is turned off in settings.json (floorFirmwareAsk)." |
| The answer can't be read | "The Floor's answer could not be read." and the reason goes to `trace.log` |
| One value is not in our list | its number, with "not a value we know" |
| Firmware other than 3.80.0 | the page is not shown: the list was checked against 3.80.0 only |
| Not a Helix Floor | the page is not shown |

## How it reads them

One request, command 85 (0x55, "read all settings"). Stock firmware has it; HX Edit's own backup uses it. **No firmware change.**

1. The launcher already asks the Floor which firmware it runs (`floor_firmware.detect`, command 0x4f), before HX Edit
   takes the USB link. The settings request goes on that same open channel, right after.
2. The answer is unpacked twice: MessagePack inside a MessagePack string. Groups 0 (IDs 150 to 164) and 2 (IDs 0 to 136) are used.
3. The values are kept in memory for this launch and not written to `settings.json`, so an old reading is never shown as today's.
4. A failed or slow read never holds up the launch: it has its own time limit, and any error means "not read".

The request has to be independent of 0x4f: stock firmware does not answer 0x4f, but it does answer 85.

**Not while a backup or a restore runs.** The Floor builds the answer in a buffer that the restore uses too. At launch
HX Edit is not open yet, so that cannot happen; the later Refresh button has to check for it.

## Parts

| Part | What it does |
|---|---|
| `src/floor_settings.py` (new) | sends the request, unpacks the answer, joins it with the list: rows of (page, name, value in words, default or not) |
| `src/floor_settings_list.json` (new) | a copy of the firmware repo's `settings_list.json`, the menu rows and ours only, with the firmware version it was checked against |
| `src/floor_firmware.py` | `ask_floor` passes its open channel on, so the link is opened once |
| `src/start-hx-edit-nam.pyw` | hands the rows to the Workbench, like the firmware profile |
| `src/workbench.html` | the button and the page |

Tests, all offline with pytest: unpacking a made-up answer built to the known layout (default values only, no one's own
settings), a cut-off answer, a setting missing, an unknown value, no Floor, a Floor that never answers, and that nothing
but 0x4f and 0x55 is ever sent.

## To check on a Floor before release

All of this only reads.

1. The answer arrives and its values match the Floor's own menu pages.
2. How long the request takes. If it adds a second or more to the launch, it moves after HX Edit's window is up.
3. The request works on stock firmware too, or the page says it did not answer.
4. How the editor learns that the Floor runs 3.80.0 when it has stock firmware, which does not answer 0x4f. Until that is
   settled the page is shown only for a Floor that answers 0x4f.

## Later steps, each its own decision

1. **Refresh, and live values.** With HX Edit open, the request has to go through HX Edit's own link or the link bridge (whose
   list of allowed commands would need 0x55). The Floor also tells a connected editor when a setting is changed on the unit, so the page could follow the knobs.
2. **Changing a setting.** Command 25, one setting at a time, for the rows marked `ok` first. The Floor does not check
   the value, so the editor has to check type and range, and read the setting back.
3. **The riskier ones** (output levels, MIDI, pedal polarity), with a confirmation that says what changes.

Phantom power, Sample Rate, and anything that isn't on the Floor's menu stay out.
