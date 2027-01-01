# What's new

## Next release

- **Fixed, NAM Full on the Floor**: with the v0.11.0 firmware, a Full sent from the library went to a place where the Floor stores it but no block plays it, and picking **Full** in a block's Version row did nothing. The Full now goes where a NAM A2 Full block plays it, under the same number as the capture's Lite versions, so the block keeps its number when you switch, and the switch goes through. A Full you sent before shows as **To send**: send it once more. No new firmware is needed.
- **Fixed, "Only on this PC"**: in the NAM library, a capture's versions said so while they were on the Floor (firmware v0.11.0). Each version now says its number, its badge is lit, and the capture counts under **On the Floor**.
- **A Full sent with v0.10.0** kept a number of its own and still plays there. Sending it again moves it to the number of its Lite versions. While a preset plays it at the old number, it stays there and the editor names the preset.
- **Helix LT**: the Floor tools behind Floor look and Send to Floor can be pinned to the connected unit with the `floorPid` setting (e.g. `"floorPid": "0x424A"` for an LT, `"0x4248"` for a Floor); without it they open the one HX that is connected, as before.

## December 28: v0.11.0, one firmware with everything in it

This goes with the new HX Unbound Floor firmware: one build, with its options as settings on the Floor. The Floor side is work by headnoodle, savedadodo and Suddl3; in the editor, headnoodle made the Unbound settings page (#88) and the slot memory fix (#90), and tmuka the multi-select (#77) and the two Workbench additions (#89). Thank you all.

- **The Floor's settings in HX Edit**: **Settings** in the Workbench's left bar shows the Floor's Global Settings in the Floor's own words, with a dot on what is not at its default (#76, #80). The safer ones can be changed there, one at a time, and each is read back from the Floor before the page says it is done (#79, #93). Output levels, MIDI, pedal polarity and phantom power can only be looked at. `"floorSettingsChange": false` in settings.json turns changing off.
- **The Unbound settings too**: with the new firmware the page takes the Unbound settings from the Floor's own list, and can back them up to a file and restore them (#88, headnoodle). The new Powercab page, where an EXP pedal sets the volume of the Powercabs on L6 Link (headnoodle), is there as well.
- **Your settings back after a firmware install**: an install resets the Floor's stock settings. HX Edit notices, lists what differs from what you had, and puts back the ones you leave ticked. Nothing is sent by itself (#80, #83).
- **One capture, one number**: with the new firmware every Lite version of a capture (A2 Lite, Light 16, Lighter 14) sits on the Floor under the same number, and each NAM block plays the version it needs. You pick an amp and a number, not a version. Captures sent with v0.10.0 keep their numbers (#81, #92). NAM Full captures still have a number of their own.
- **An amp per snapshot**: a NAM block can play another capture in each snapshot, and only offers captures that have the block's version. A version change that a snapshot, footswitch or pedal can't follow is refused with the reason, in the Floor's own words, and an offer to fix it (#92).
- **Switching versions keeps the block as it was**: pedal, footswitch and MIDI links stay on the block (#94), and every snapshot keeps its knob values (#97). Undo and Redo put the right version and its links back, in the Workbench, in Focus Mode and with HX Edit's own Undo (#95, #96).
- **Model names follow the Floor**: the new firmware switches between Line 6's names and the real gear's by itself (Global Settings > Unbound > Model Names). Change it on HX Edit's settings page and the Workbench and Focus Mode change at once, HX Edit's own lists at its next start (#98).
- **Several captures at once**: Ctrl-click or Shift-click in the library to delete several captures from this PC, or, on a Floor that keeps captures in User IR slots, to put them on it (#77, tmuka).
- **Workbench**: a box that ticks every shown slot in Floor slots, and an **Editor** button in Classic+'s Tools that brings the chain back (#89, tmuka).
- **Fixed, live look and sending pictures** (all three found by headnoodle): quick changes no longer fail with WinError 32 (#70); closing HX Edit without saving brings the saved look back on the Floor's screen too (#71); Send, Resume or Check during a send brings the running window to the front instead of opening another (#72).
- **Fixed, pictures of store captures**: a capture in the Floor's store that is not in this PC's library keeps a picture, chosen by its name (#82), and the Workbench shows it on the block and in the lists too (#102).
- **Fixed, emptied slots**: a User IR slot emptied while the editor was closed is forgotten at the next start, so **Remove from Floor** no longer stays greyed out because of it (#90, headnoodle).
- **Fixed, small things**: HX Edit's menu bar no longer turns white over the dark Workbench. A version switch whose amp has that version at another number now says which number, instead of "on the Floor". The notice about Lite captures in IR slots no longer counts captures that already play from the store (#101).
- **Setup gets newer Floor tools**: run `setup.ps1` after updating. The older tools don't know the part of the Floor's memory where the new firmware keeps capture versions (#99).
- **Needs**: the new HX Unbound Floor firmware for the Unbound settings, one number per capture and the Model Names setting. The stock settings page, several captures at once and the fixes work with older HX Unbound builds too.
- **Known**:
  - A setting or the model names changed on the Floor itself while HX Edit is open show in HX Edit after its next reading of the Floor or its next start.
  - If the full-size gear art isn't in the editor's `art` folder, a picture send still goes ahead and puts small, soft gear pictures on the Floor.

## December 15: v0.10.0, the Floor's capture store

The capture store is headnoodle's work (#65), and Helix LT support is LoyK's (#69). Thank you both.

- **A preset's own look follows the preset when it is moved**: a look set for one preset did not show on the Floor when that preset had been moved within its setlist, and could show on another preset. The editor now sends it under the number the Floor itself keeps for the preset. Looks saved before this go to the right presets the next time the editor sends the look. While the editor doesn't know the Floor's numbers yet, it holds these looks back instead of guessing.
- **Helix LT**: Check Floor slots runs on a Helix LT, and captures can be put on its NAM blocks (tested on a Helix LT with NAM A2 Lite firmware). Levels does not run on a Helix LT yet.
- **Put on Floor follows your firmware**: on a Floor built with NAM Full and the NAM store, a NAM Full capture goes to the Floor's capture store ("Put on Floor as Full (store slot)", and "Remove Full from Floor"). Captures still go to a User IR slot where the firmware has no store, or has one for the Full only. The editor reads what the Floor says about itself when it starts, so there is nothing to set.
- **NAM Lite in the store**: on a build whose store also takes NAM Lite, Light 16, Lighter 14 and Pedal captures, there is one **Put on Floor** with the version chosen beside it and the store number it lands on, and **Remove from Floor** empties that number, unless a preset opened in this editor plays it there (they are named). **Put on block** sets the block's Model to the store number. A version made again keeps its number, or the send says why not.
- **Move your Lite captures into the store**: a Floor with the Lite store plays a Lite from store number N, not from IR slot N. The Workbench says when Lite captures are still in IR slots; **Review** shows the plan and sends nothing, **Move** sends each capture to the number of its own IR slot (presets keep working) and checks it, **Stop after this capture** ends the run early and the next Review takes it up. It never moves a Full: a Full in the way is named, and the command-line tool `src/floor_lite_migration.py` (HX Edit closed, `--dry-run` first) moves it.
- **Clear on an IR slot is guarded**: on such a Floor an old Lite capture in an IR slot is cleared only when the store's last list shows the same capture at its number; otherwise the slot is kept and the page says "not in the store yet". Clearing an IR slot keeps your HX Edit favorites: they play the store number. Keep the IR-slot Lites until you are sure you will stay on a build with the Lite store.
- **Every block plays from the store**: a capture goes to the store on every build with the store, with or without NAM Full, and plays in the blocks the build has (NAM A2 Lite everywhere; NAM Pedal, NAM Lite 16 and NAM Lite 14 where the build has them). On a build with the NAM Lite 16 and 14 blocks a Light 16 version also plays in a NAM A2 Lite block, and a Lighter 14 version in a NAM Lite 16 or NAM A2 Lite block: **Put on block**, the Workbench and a drag from HX Edit's list keep the selected block when it plays the version. A build without those blocks does not offer the Light 16 and Lighter 14 versions (they save no DSP there). On a build without NAM Full the library says which of its blocks play from the store.
- **NAM Lite 16 and NAM Lite 14 loads**: the editor counts these blocks at 28.0 and 25.75 (37% and 34% of a DSP on the Floor's meter) for every Floor, also one that never answers, because they are the measured costs of those blocks.
- **A capture change the Floor refuses is said**: on a Floor with the Lite store, a capture put on a block in the Workbench or Focus Mode that does not go through now says so (for example "The Floor refused the change; try again.") instead of nothing.
- **A capture sent before the Lite migration keeps off its numbers**: Put on Floor and Put on block leave free the store numbers that Lites still in IR slots will move to, and say so when no other number is free; a Lite that is itself still in IR slot N goes to number N. A stored version this build does not offer can still be removed from the store; Clear keeps an IR slot whose version this build cannot store or play, and says why.
- **Capture pictures by store number**: on a Floor with a capture store, each capture's picture on the Floor goes to its store number, for every kind (Full, Lite, Light 16, Lighter 14 and Pedal); it used to go to the User IR slot, so captures in the store showed no picture. Art packs, the send window and the Floor look page say "Model 5" for these pictures there (the look page lists the captures by store number). A Floor without a store keeps them by User IR slot, and the words say "slot 5".
- **A Floor without a store**: on a Floor without a capture store, captures are no longer shown as on the Floor from earlier store records: no store numbers or badges, and "On the Floor" counts the User IR slots only. The records are kept for a Floor with a store, and the Workbench's capture panel says "In the Floor's store, not used by this firmware" for a capture that has some.
- **Needs**: a [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor) build with the NAM store: tick **NAM store (preview)** in its builder, or NAM Full, which includes it; the NAM Full capture needs a build with NAM Full. Stock firmware and builds from before the store work as before.
- For developers: the store's wire is written in `src/floor_store_contract.py`; the offline tests use a simulated Floor and never read a capture from outside their own temporary folder.
- **Known**:
  - The store has run on one Floor, its author's. The parts for a Floor without a store, a blank store and a store that can't be read are covered by the offline tests with a simulated Floor.
  - A look on a preset that was moved, or renamed in HX Edit's own Presets list, while the editor is open waits for the editor's next reading of the Floor's presets.
  - Previews through User IR slot 128 are not available for a Lite on a Lite-store Floor: put it on the Floor to hear it.
  - A Full that is in the way of a Lite is moved only by the command-line tool.

## December 14: v0.9.0

- **Live look (preview, off unless you turn it on)**: on HX Unbound Floor firmware built with **Live look (preview)**, a look you change in Focus Mode or the Workbench goes to your Floor while HX Edit stays open. There's no Apply now and no window. Art packs says **On your Floor · saving**, then **Floor up to date**. The Floor's screen redraws by itself after each change, as it does for a knob turn. Send to Floor, Apply now and Check the Floor again run with HX Edit open too. To turn it on, see [Setup: Live look](FLOOR-SETUP.md#live-look-preview).
- **HX Edit shows gear the way your Floor has it**:
  - HX Edit's model names follow the Floor's firmware: real-gear names when it has them.
  - Its gear pictures follow the pictures on the Floor, when the editor's last reading of the Floor can be trusted.
  - Your library's **Show gear as** is kept. Where it differs from the Floor, Art packs shows it as waiting and says what it needs: a picture update, or firmware with those names.
  - The **Real gear names** switch changes nothing while the Floor's firmware sets the names.
- **A preset's own look waits for Save preset**: a background or block look set for one preset shows at once in HX Edit, and with the live look on the Floor's screen too. It is kept only when you save the preset. Leave the preset without saving and the saved look comes back. HX Edit marks the preset unsaved, and its Undo and Redo take a look change back and forth. Looks for every block of a kind (the defaults) are kept at once, as before. This needs the Floor tools that `setup.ps1` puts next to the editor; with older tools a preset's look is kept at once, as in v0.8.2.
- **A block's own look on the Floor**: a look for one block in one preset now reaches the Floor, on firmware built with **Live look (preview)**. On other firmware it shows in HX Edit only, and the panel says so.
- **One look panel**: Focus Mode and the Workbench have the same panel for the selected block. It has Background or Picture, the level a change applies to (**This block**, **Whole preset**, **Every amp** and so on), and one grid. The level the Floor shows is marked.
- **Undo and Redo keys**: in the Workbench and Focus Mode, Ctrl+Z is their Undo. Ctrl+Y and Ctrl+Shift+Z redo whenever the Redo button is lit, in HX Edit's own window too while a pane is open.
- **Snapshot colours in the Workbench**: a dot at the start of each snapshot button shows the snapshot's colour. Click it to pick another from HX Edit's own list (Auto, White, Red ... Off). As with a snapshot's name, it's one Undo step, the preset shows unsaved, and Save keeps it.
- **"Save for the Floor" is gone** from Focus Mode, the Workbench and the old Floor look page. Nothing in HX Edit read the file it wrote.
- **Clearer send window**: when a look went on but some capture pictures aren't on the Floor yet, the window says **The look is on your Floor** and which slots keep their old picture. It used to say "Needs Update your Floor".
- **Setup**: `setup.ps1` puts the Floor tools on the commit this editor was tested with. An older checkout is brought up to it, and a newer one is left as it is. It also downloads the link bridge file for the live look and keeps it only if its SHA-256 matches.
- **Known**:
  - The live look has run on one Floor, with HX Edit open: a block look change reached the Floor in about a third of a second, and Undo took it back. It hasn't had long everyday use yet.
  - There is no switch in the app for the live look yet: it is one command (see Setup).
  - With the live look on, the link bridge's log in your Temp folder (`hx-unbound-winusb-proxy.log`) grows by about 3 MB an hour while HX Edit is open. HX Edit Unbound shrinks it to its useful lines, at most 512 KB, each time it starts and after HX Edit closes.
  - The classic Floor look page doesn't start the live look. The Workbench and Focus Mode do.
  - At most 383 block looks fit across all presets. Two blocks of the same model in one preset share a look.

## December 9: v0.8.2

- **Amp+Cab in the block picker**: the Workbench's and Focus Mode's lists of models now have Amp+Cab before Amp, as HX Edit's own list does. Its Guitar and Bass rows put the amp on the chain with its cab in one block (the current cabs), and an amp already on the chain can be changed to the same amp with its cab, or back. Before, only Amp, Preamp and Cab were there: HX Edit makes Amp+Cab itself when it starts, so a list read from its files never had it.
- **Known**:
  - Seen working in HX Edit with a Floor, in the Workbench and in Focus Mode: an amp added from Amp+Cab comes with its cab, and switches to the amp alone and back. The Guitar+Legacy and Bass+Legacy rows of HX Edit's own Amp+Cab are not offered.
  - The block panel still names an amp with its cab "Amp", and the Amp list doesn't mark it in use.

## December 7: v0.8.1

- **An unsaved preset keeps its dot after a restart**: if HX Edit closes while the loaded preset has unsaved changes, the Workbench shows the unsaved dot again when it opens on the same preset with the same chain, and asks before you load another preset (#44).
- **Dragging a capture uses the version you chose**: a capture dragged onto the chain, or picked for a block, goes on as its default version (with that version's block and slot) when that version is on the Floor. If it isn't there yet, the Original goes on and a note says so. An Original dropped on a NAM Pedal block is no longer silent (#44).
- **A capture dropped on another kind of NAM block is one Undo**: for example an A2 Lite capture on a NAM Lite 16 block. Before, it took two presses of Undo, and after the first the block sat on IR slot 1 (#47).
- **A block dropped between two blocks is one Undo, and quick**: a model or a capture dragged from HX Edit's block list or the NAM tab and dropped between two blocks goes in as one step, in a fraction of a second. Before, a model took seconds and Undo left the other blocks moved over, and a capture took three presses of Undo. On a full path HX Edit opens no gap, so the drop replaces the block under it (#49).
- **A new NAM block starts on its capture**: a capture dragged from HX Edit's own list onto an empty place adds the block and its capture in one step, so the block no longer starts on another slot first (#44).
- **Small windows**: at 1280×720 with a drawer open, Rig on stage no longer cuts off the end of the chain, and the Workbench's last place no longer sits under the output's button. With the drawer open the names under the blocks get very short (#44).
- **Capture names with accents or symbols**: a capture put on the Floor for good gets a plain name the Floor can show, instead of "?" for each letter it can't: "Café" becomes "Cafe". Curly quotes and full-width punctuation are handled too. A name with no plain letters at all becomes "NAM" (#44).
- **Settings are written safely**: two saves at the same moment no longer lose one of them, and a failed write leaves the old file whole (#44).
- For developers: a checked map of the HX Edit 3.82 addresses the scripts use (#45), and more trace lines for two open faults in HX Edit's own block list (Ctrl+Z while the list has the focus, an outline left on a row). Those two are not fixed yet.
- **Known**:
  - Seen working in HX Edit with a Floor: the unsaved dot after a restart, the one Undo (on another kind of NAM block, and between two blocks), a capture dragged from the Workbench's Captures drawer, and the 1280×720 layout. The rest is covered by tests only so far.
  - A Levels scan still leaves many Undo steps and the unsaved dot.

## December 6: v0.8.0

- **Art packs: every picture on your Floor**: Floor look has a new **Art packs** tab, in the Workbench, Classic+, Rig on stage, Focus Mode's Change look and the classic Floor look page. It says in one sentence what HX Edit and your Floor show, with the one button that fixes any difference. A table lists each pack on this PC and on your Floor: Real gear (with logos or plain) and 3D renders for the Helix models, Gear art for captures, and the scenes. The editor reads your Floor at every start, before HX Edit takes its USB link, and again when you close it. The other Floor look tabs show the same in one line at the right, for example "Floor up to date". Everything about tools and files is in **Floor connection…**.
- **Update your Floor**: one send puts every gear picture, all 108 capture pictures and the scenes on your Floor, with the chain icons. It takes about 40 minutes for everything, because the Floor's USB link is slow; the button says how long before you start. HX Edit closes while it runs, because it holds the Floor's only USB link, and it opens again by itself when it's done. The send runs in a window of its own with a progress bar, the time left, Cancel and Resume, and keeps Windows awake. Afterwards turn your Floor off and on once: the Floor shows new pictures after a restart, and Art packs reminds you until it has restarted.
- **Show gear as**: one choice for names and pictures, in HX Edit and on the Floor: Helix names · 3D, Real names · 3D, Real gear · with logos or Real gear · plain. The real-gear pictures (246 MB, with brand names or plain, from HX Unbound Art) download from Art packs with progress and Stop, no GitHub account needed. HX Edit's own block icons and Focus Mode show them too, and the 3D renders fill in where the pack has no photo. Setup now installs Pillow, which those icons need (#35).
- **Your captures' pictures on the Floor**: every capture picture goes to the Floor once, so choosing another one for a capture later is only a look: no send. **Gear art for captures** (36 MB) downloads from Art packs if setup didn't put it there. A picture of your own needs Update your Floor again, and Art packs says which slot; so does a Floor sent before the whole set was there, once.
- **Looks in seconds**: a background you choose (per kind of block, a preset's own, or the theme pack) or a capture's picture changes only a few bytes on the Floor, with no restart and no reflash. It goes on by itself when you close HX Edit Unbound, or at its next start. **Apply now** (for a capture's picture, the small "or now") puts it on at once: HX Edit closes for a few seconds and opens again. A capture's picture that waits for that reads as routine, with a green dot, not a warning.
- **Focus Mode and Floor look show the new capture pictures**: an old setting naming the small Nov 17 pictures no longer hides the re-keyed full-size ones (#38).
- **Plain words for the firmware's file**: where the editor needs the small `.live.json` file the firmware builder gave you with your firmware (its "Developer file (.live.json)"), it says so, and the send window asks for it once. Reading the Floor doesn't need it.
- Fixes from a review: the look that goes on by itself no longer forgets slots the editor hasn't read back, an older Floor tools checkout is refused instead of sending without the capture pictures (`setup.ps1` updates it), and a look that went on without one picture says so (#41).
- **Known**:
  - Any change on the Floor needs HX Edit to close for a few seconds, because HX Edit holds the Floor's only USB link. A way around that is being researched.
  - The first send takes about 40 minutes, and then a restart of the Floor.
  - It needs HX Unbound Floor firmware built with **DSP meter and Focus View** in the [firmware builder](https://suddl3.github.io/hx-unbound-floor/floor-web/), and that build's `.live.json`.
  - The gear pictures have hard edges on the Floor (no soft edge or contact shadow), and a block's own background inside one preset doesn't reach the Floor yet.

## December 1: v0.7.9

- **Put on block works for Pedal versions too**: the button switches the selected NAM block to the NAM Pedal block by itself, as it already does for Light and Lighter, and back again. You no longer see "Open the selected block's model list in HX Edit, then choose this version again (NAM Pedal)". HX Edit lists the NAM Pedal block only in its NAM Pedal category, so the editor opens that category for the switch. Opening it changes nothing in the preset and adds nothing to Undo. Your knobs carry over as they do for the other versions. The NAM Pedal block stays in its own category, so the other NAM categories still offer no pedal block.
- **A refused load no longer changes the block**: **Use on the selected block**, **Put on the Floor** and **Put on block** now settle the capture's slot before the block changes to another NAM block. Before, a capture whose slot the editor had not read back yet since the Floor connected could switch the block, for example from NAM Lite 16 to NAM A2 Lite, and then stop with "The installed slot is no longer verified". Now the editor first reads the slot back from the Floor, as Put on block already did, and goes on. If the capture still isn't confirmed on the Floor, or there is no free slot, the block is left exactly as it was. An upload goes in before the block changes, so a failed upload changes nothing either. If something fails after the block changed, the editor puts the block back on its previous model with its knobs, or says how many times to press Undo.

## November 30: v0.7.8

- **Trying versions no longer fills the Floor**: a capture's versions live on this PC, and the Floor holds only the ones you keep there. **Put on block** never overwrites the slot a block plays, so a preset you don't save still finds what it saved. When you save, the slot the preset used before that now holds another version of the same capture, and any slot a version was put in since that the saved preset no longer uses, are cleared, for example "Saved. Slot 127 (the original) was cleared: nothing else uses it." When you load another preset without saving, the slots versions were put in since are cleared: "Slot 34 (Light, not saved) was cleared." A slot another preset or an HX Edit favorite uses, or one the editor can't be sure about, is kept and the page says why. Slot 128 is never touched. Only presets opened in this editor are known.
- **Where each version lives**: the Versions list shows "On the Floor: slot 11 · 3 presets", "On the Floor: slot 34 · no presets" or "Only on this PC" under each version. **Remove from Floor** empties the slot of a version (or the original) that no preset uses; the copy on this PC stays.
- **Floor slots**: a slot holding a Pedal, Light or Lighter version that no preset uses is marked **Unused version**, with its own filter, and **Clear unused versions** empties them all after one question that lists the slots.
- **Switching versions keeps your knobs**: when **Put on block** changes the block to another NAM block (for example from the Original on NAM A2 Lite to the Light version on NAM Lite 16), Input, Bass, Mid, Treble, Presence, Channel Volume, Polarity and the block's on/off keep your settings instead of going back to their defaults. Putting your knobs back is its own Undo step. Undo, or leaving the preset without saving, still brings back the preset as saved.
- **The slot count on the Captures tab is right after a preset change**: it counted some slots twice while the editor checked them again (56 of 128 where Floor slots said 33). Both now count each slot once, as does the free-slot count in the TONE3000 tray.

## November 29: v0.7.7

- **Make lighter versions yourself**: **Make a lighter version** (Pedal, Light, Lighter) and **Hear** are now in every install. The first time you use either, the editor asks to download the training tools once: about 300 MB, 1.4 GB on this PC, a few minutes. Then the version you chose starts by itself. Progress shows in the versions panel with Cancel, and **Remove the training tools** in the Make a lighter version window frees the space. Light and Lighter versions play on the NAM Lite 16 and Lite 14 blocks of HX Unbound Floor firmware that has them (#29).

## November 29: v0.7.6

- **NAM Lite 16 and NAM Lite 14 blocks**: on HX Unbound Floor firmware that has them, the editor reads both blocks and their costs from the Floor (37% and 34% of a DSP, against 43% for a full NAM block) and lists them with the other NAM blocks. **Put on block** for a capture's Light (16 layers) or Lighter (14 layers) version switches the selected NAM block to the matching Lite block and loads it in one press. A full capture is never put on a Lite block, because it would play silence. The costs were measured on a Floor. Making Light and Lighter versions is still in experiment builds only.
- **Versions on the Floor**: the versions panel marks the version the selected block plays (**On the block**), and a block on a version's slot is named after its capture, for example "Deluxe Reverb (Light)", instead of "IR slot 29".
- **A capture with a long name uploads cleanly**: HX Edit stores the `~` in a shortened name as `?`, so the editor never confirmed the upload and left the capture in its slot. It now recognises the name.
- **Every NAM block can be the target** of a capture from the library, not only NAM A2 Lite blocks.
- **Library**: captures whose names are cut to the same 31 characters get distinct slot names, and using a capture's Pedal version on the Floor works. Thanks savedadodo (#26, #27).

## November 27: v0.7.5

- **Real gear names**: a new choice in the layout menu (top left) shows amps and effects by the gear they model, for example "Vox AC30 Fawn B" for "A30 Fawn Brt", the same names HX Unbound Floor firmware can show on the unit. Off unless you turn it on; it applies the next time you start the editor and only changes displayed names. Your own custom-names.csv still wins. Thanks savedadodo (#20).
- **One launch at a time**: starting the editor again while it is running (or still starting) brings the open window forward instead of starting a second launch, which could leave your captures showing as "IR slot n" (#24).
- For contributors: every PR now runs the test suite on GitHub (#23), and test launches can keep HX Edit's copy in one folder with HX_EDIT_COPY_DIR (#22).

## November 27: v0.7.4

- **Loading a capture from the library works again.** "Put on the Floor" and "Use on the selected block" on the library page failed with "Could not read the model of the selected block" whatever block was selected; they now load the capture onto the selected NAM block (unsaved until you save the preset).
- **Remembered Floor slots are no longer taken on trust.** Slot numbers still show as soon as the Floor connects, but a slot this PC only remembers is read back before Use on Floor picks it, so a capture replaced by another tool under the same name can no longer play in place of the one the library names. **Check Floor slots** in the menu reads every slot again ([details](FLOOR-WORKFLOW.md#owner-decisions-november-13-supersede-the-points-they-touch-below)).
- **Snapshot values grid**: a value edited in another snapshot's column is written only once HX Edit is on that snapshot, then the snapshot you were on comes back, so a slow snapshot switch can no longer put the value into the wrong snapshot.
- **Levels is safer**: measurements stay with the setlist and preset they were made in (switching setlist clears them), a preset whose lane B has its own output or whose output Level is on a pedal or other controller is left alone, routing is put back only into the preset it came from, Cancel works during Apply and Undo, and a half-finished preparation is put back.

## November 27: v0.7.3

- **Every NAM block shows the firmware's cost.** The Floor counts each NAM block at the cost its firmware declares (43% of a DSP on builder firmware), whatever the capture, so the editor now does too: tiles, the capture panel ("43% of DSP 1 (the same for every capture)") and the room checks. Older per-capture figures saved under earlier firmware (for example "36% (measured)") are dropped.
- **Shares read as % of a DSP**: the library panel, the lighter-version choices and the import options showed the firmware's units as a percentage ("32.5% of a DSP" for a 43% block). They now show the same figure as the picker.

## November 27: v0.7.2

- **Problems at start-up are explained, not hidden.** If the editor cannot read your NAM library, the library page and the Captures drawer say why and that your captures are not lost, instead of "No captures yet". The library page shows the folder it reads.
- **Library missing, captures on the Floor**: if the library folder is empty but this PC remembers captures on your Floor, the editor says so.
- **Firmware notice**: if the Floor did not answer when the editor started (usual in the first minute after switching it on), one line says the editor is using the last known or basic firmware settings and to restart it in a minute. Before, it fell back to NAM at 48% and no NAM Pedal without a word.
- **Start-up line in trace.log**: the firmware found and where from, the library folder, how many captures it found and could open. No capture names.
- Fixes: the Floor's firmware answer now reaches the stored DSP costs; test runs no longer write into your own trace.log.
- **The 48% issue is fixed on the firmware side**: firmware from the [HX Unbound Floor builder](https://suddl3.github.io/hx-unbound-floor/) declares the NAM block at 43% of a DSP, and the editor follows it.
- Known: a few screens show NAM costs in the firmware's units ("32.5% of a DSP" for a block that uses 43%); while the library cannot be matched to the Floor, captures already there still offer "Put on the Floor".

## November 27: v0.7.1

- **Adding or swapping a NAM capture** is judged the way HX Edit judges it. A capture that has not been measured is shown at the firmware's own figure, captures that will not fit are marked full, and nothing is sent that HX Edit would refuse.
- **A plain message when there is no room**: how much the capture needs and how much is free, instead of "HX Edit did not make that change."
- **Known issue**: HX Edit counts a new NAM block at the firmware's declared 48% of a DSP, though a capture really uses about 36%. This stays until a firmware release lowers it ([details](FLOOR-WORKFLOW.md#status-november-26)).
- README: opens with the Workbench picking a NAM capture.

## November 26: the Workbench

- **The Workbench**, a modern editor over HX Edit, and **four layouts** (Workbench, Classic+, Rig on stage, Classic), chosen from the menu at the top left. The editor opens in the one you used last, and a first launch opens the Workbench. No flash of HX Edit's own screen at start-up.
- **One block picker**: every model in one list, NAM captures as their own category. A click lines a model up on the card, a double-click or Enter replaces, one click after "+" adds. Inputs and outputs get their own chooser.
- **TONE3000** in the Workbench: a "Plays on" row shows which NAM block a preview plays on (click another to move it). Pop it out into its own window and keep editing: a banner over the chain shows what is playing, with Stop, Keep and Load on Floor. NAM Pedal blocks are never used for a full capture.
- **Undo** follows HX Edit's own history, one step per choice, and steps over a finished preview.
- **Rig on stage**: a pin keeps one scene per preset, or lets the scene follow the selected block, with a soft change.
- **Classic** is closer to stock: HX Edit's own icons by default (the 3D gear is a choice), one UNBOUND menu for layouts, chain pictures and tools.
- **Install from a fresh clone**: `setup.ps1` once, then `start.ps1` ([Setup](FLOOR-SETUP.md)). The TONE3000 key is saved once.
- Dark title bars, the Unbound icon on every window, and HX Edit's bottom strip in the same dark gray.

## November 21

- **Focus** is now its own button on the toolbar: one click into Focus Mode. Its top bar chooses presets (arrows and a list) and snapshots, with undo, redo and DSP meters of its own, and a preset that comes up with nothing selected shows its first block.
- **Change look** in Focus Mode: the background and the picture of the block you are looking at, for this preset only; one background for a whole preset; and the defaults for every preset (the same ones as the Floor look page). The Floor shows the defaults until its firmware can read looks by preset.
- The **HX Unbound** menu holds the tools only; the options moved to a gear beside it, grouped by what they change. Options that depend on another one sit under it and are dimmed while it is off.

## November 20

- **Focus Mode**: the selected block shown large in its category's scene, with its own controls as knobs and switches, a strip of the chain to pick another block, and lists to change the block's model or its capture. Everything changes the real block, as HX Edit's own controls do, and undo works as usual. A small frame shows what the Floor's Focus View draws for the same block. See [Focus Mode](../README.md#focus-mode).
- Signal-chain pictures: 3D pictures, large pictures and block names under them (the options beside the HX Unbound menu).

## November 19

- **Drag and drop onto the chain**: captures from the NAM tab and the library window, and (with NAM categories) any model from the block picker. Dropping on a block replaces it, an empty cell adds one, between blocks inserts.
- **HX Edit's IR list**: the middle of a block now replaces it; NAM slots become NAM blocks and show in violet.
- **Block picker** (NAM categories): a click selects, double-click or Enter applies, the arrows only move the selection, and the model the block plays is shown in yellow.
- A NAM block is only made where the DSP has room.

These change how parts of HX Edit behave: see [how it behaves differently from stock HX Edit](FLOOR-WORKFLOW.md#how-classic-differs-from-stock-hx-edit).

## November 16

- **Level presets**, from the new **HX Unbound** menu button beside TONE3000: brings presets and snapshots to one output level. It measures each snapshot silently over USB with a short recording of your own playing (saved by guitar, reusable), suggests output-level changes toward one target, keeps intentional offsets (a lead +2 dB), then Applies with Undo. Only output levels change. [How it works](PRODUCT-VISION.md#level-presets-built-november-16).
- **HX Edit Unbound**: the project is now its own repository. While it runs, HX Edit's window is titled "HX Edit Unbound" and shows a violet-to-teal version of HX Edit's icon, so it is easy to tell apart from a stock HX Edit.
- A tidier repository: the app's code is in `src/`, the documents in `docs/`.

## November 14

- **Capture icons**: a gear picture for every NAM capture, picked from its name, in the NAM tab, the expanded library and the NAM model lists.
- **Change icon…**: choose another picture, go back to Automatic, or upload your own (and delete your uploads).
- **DSP meter** in HX Edit's toolbar: each DSP's use as the Floor reports it ("DSP 1 27/75"), turning yellow and red as a path fills up.
- **Your window stays put** when the Floor reconnects (maximized stays maximized).
- A tidier NAM tab: readable names when narrow, short dates, and Expand always opens the library.
- **Guitar / bass / both** per capture, with filters in both library views and an All / Guitar / Bass dropdown in every NAM category and in HX Edit's Amp and Preamp, which remembers your last side.
- A **NAM Cab** category in the block picker; favorites stay HX Edit's own (they work with NAM blocks, and go when their capture's slot is cleared).
- **Grid views**: capture pictures in the block picker's grid, and a grid view for the expanded library.
- Slot numbers show as soon as the Floor connects.
- **A warning before clearing a slot** that presets you have opened still use.

Details and what was tested: [Status, November 14](FLOOR-WORKFLOW.md#status-november-14).
