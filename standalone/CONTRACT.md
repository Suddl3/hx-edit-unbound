# The pages' contract

What `src/workbench.html` ("workbench") and `src/focus_view.html` ("focus") send and need, read from the code. Today the maker is
the launcher (`start-hx-edit-nam.pyw`), `focus_view.py` / `workbench.py` and `focus_view.js` inside HX Edit; in the standalone editor
it is the host. Marks: **W** Workbench only, **F** Focus Mode only, no mark: both. **?** = a doubt, listed again at the end.

## 1. Transport

**In the page** (WebView2 and Electron alike): `window.chrome.webview`.
- Page -> host: `postMessage(JSON.stringify({name, value}))`; `value` is `null` when there is none. A string over 4096 characters, or
  one that is not such an object, is dropped without a word.
- Host -> page: a `message` event whose `data` is an object of the page's own (the Workbench writes into `state`).
- Without `window.chrome.webview` a page runs as a preview: it is `visible` from the start and sends nothing.

**Between Electron and the host**: one JSON object per line, UTF-8, on the host's stdin / stdout. stderr is free text for the log (`editor.log`, below).

| To the host | When |
|---|---|
| `{"type":"ready","page":P}` | the page's DOM has loaded, or loaded again: send everything of section 2 for that page |
| `{"type":"action","page":P,"name":N,"value":V}` | the page asked something (section 4) |
| `{"type":"error","page":P,"text":T}` | the page's process ended |
| end of stdin | the window closed: the host stops what runs in its own way, waits for it, and ends |

| From the host | Meaning |
|---|---|
| `{"type":"guide","path"}` | HX Edit's own guide (a PDF) in the HX Edit folder, at the start; not sent where there is none |
| `{"type":"folders","folders":{name: folder}}` | picture folders (section 3); before the catalog that names them |
| `{"type":"post","page":P,"message":M}` | M goes to the page as it is. Dropped before that page's `ready` |
| `{"type":"show","page":P}` | this page is the one shown (the Workbench at start). Electron tells the pages `shown` |
| `{"type":"tone","do":"open","url":U,"callback":C}` | TONE3000's site in a view over the Workbench, in the page's latest `tool` / `toolPlace` rectangle. A session of its own, no node, no preload; it goes only to `https://www.tone3000.com`, `https://tone3000.com` and C, the host's address that takes the picked tone |
| `{"type":"tone","do":"close"}`, `{"type":"tone","do":"outside","url":U}` | that view is closed; a page of the site in the user's own browser |
| `{"type":"ask","id":I,"title":T,"text":T,"detail":T,"buttons":[T],"cancel":n}` | a message box. The answer is the action `chosen` `{kind: "answer", id: I, button: n}` from the page `workbench`; closing the box is `cancel`. An id `name:...` is answered to the area that has `answer:name`. A question stays open until its answer; button 0 is the yes, and a no needs no Floor |
| `{"type":"updates","text","detail","pages":[{"label","url"}]}` | what a check for updates found (action `updates`): a message box with a button for each page. Only addresses `https://github.com/OWNER/PROJECT/releases`, or `/tag/T` below it, are opened, in the user's own browser |
| `{"type":"releasePage","url":U}` | that page is opened at once (action `releaseNotes`) |
| `{"type":"choose","kind":K}` | that dialog of `choose` is opened, as if the Workbench had asked for it (`liveJson`, which a send of Art packs needs) |
| `{"type":"work","text":T,"detail":T,"stops":bool}` | what runs now and must not be cut off (pictures, captures, IRs, presets written, a restore, a level scan, another version of a capture, the training tools, a download of section 12), at each change; an empty text: nothing. `detail`: what a stop leaves. `stops`: it has an orderly stop, else it is finished |
| `{"type":"fetching","text":T}` | how far a download of the tools of other projects is (section 12), in a small box with Cancel over whatever is open; empty: there is none. Cancel is the action `preferences` `{what: "tools", do: "stop"}` |
| `{"type":"files","running":bool,"stopped":bool}` | at the start and at each change: a file job runs; the note of a stopped restore is there. File > Stop the Running File Job and Continue the Stopped Restore go by it, and the window says once each time the Floor is there again (at the start too) that a stopped restore can go on |
| `{"type":"closing","seconds":n}` | after the end of stdin only: something is to be finished, for so long at the most |
| `{"type":"problem","text":T}` | why there is no Floor to work with, or why the host ends at its start (no USB), shown in the window over the pages; empty: it is over |
| `{"type":"hxfiles","needed":true,"why":T,"wrong":T,"busy":bool,"installers":[{"name":T,"size":N}]}`, `{"type":"hxfiles","needed":false}` | HX Edit's files are nowhere: the first page is shown over all, until they are there (section 11) |
| `{"type":"device","name":T,"connected":bool,"firmware":T}` | for the window's title, when it changes. `firmware`: "HX Unbound", "Line 6", or empty where the Floor did not say it or none is connected; no version number is known |

The host gets `HXU_DATA`: the folder for the standalone editor's own files (Electron's user data folder).

P is `"workbench"` or `"focus"`. Focus Mode's page is made at its first `show`.

A host that ends by itself is started again (after 1, 2, 5, then every 10 s) and told `ready` for the pages that are there,
and `levels` `{do: "open"}` again where the Workbench has it open.
When the Workbench's page crashes, TONE3000's site over it (or in its own window) is closed, and the host gets `toolClose`.
Closing the window asks first while `work` has a text (a `problem` or a host that ended clears it), and while the state says the
preset has something that is not saved (`app/lib/closing.js`). What the Floor keeps: `presetUnsaved` and `metronomeUnsaved`. What is on this PC
only and lost at the end: `pendingName`, said also while the Floor is away, and `lookUnsaved` (`"only"` / `"too"`: alone or beside `presetUnsaved`); where the live look is on, the saved look is put back on the Floor's screen.
The host is ended by force 2 s after the end of stdin, or once the `seconds` of `closing` are over (200 s at the most); until then
the window says that it finishes. The window's own process keeps what both log in `editor.log` of `HXU_DATA`, 1 MB, and the one
before as `editor.old.log`; Help > Open Log Folder shows them.

**Handled outside the Python code today** (`focus_view.cs`):

| Name | WebView2 pane | Standalone |
|---|---|---|
| `save` | types Ctrl+S into HX Edit | action to the host; `{loads}` where `checksLoads`: nothing is stored when that is not the load there is. From the menu null: the preset the pages were last shown |
| `export` `"preset"` / `"setlist"` | HX Edit's File menu, its own dialog | Electron's save dialog; then `chosen` with the kind `exportPreset` (`.hlx`) or `exportSetlist` (`.hls`). Writing the file is the host's |
| `choose` `{kind, id?}` | Windows dialog, then action `chosen` | the same: Electron's dialog, then action `chosen`; nothing when cancelled |
| `edit`, `places` | - | asked by the window's menu and its own windows only (section 7); dropped when a page sends them |
| `chosen` `{kind, id, paths}` | made by the pane only (a dialog, or files dropped on the window: `app/lib/dropped.js` has the kinds by extension: .nam, .hlx, .pgp, .wav, .fav, and folders of .nam files); ignored when a page sends it | the same. More than 2000 files dropped at once are refused in words. Captures are imported beside what else is asked, at most 2000 at once; a folder, or more than 50 files, is a file job (section 2, `files`, `work`). An area takes its kinds in `Area.chooses` |
| `chosen` `{kind: "irs", paths}`, `{kind: "irExport", slots, paths: [folder]}` | the command page's list of IRs | WAV files or folders into the lowest free IR slots, never 128, where captures are tried: a file that is no IR is left out and named, and so is an IR that is on the Floor already, by its hash (a second one is made with `irsInto` or `irCopy`); slots written as WAV files. A file made by an export, of an IR kept here or out of a backup goes in with the very bytes and the name it had; under another file name it takes that name |
| `shown` | sent to the page at each show and hide | sent by Electron |

**Dragging out into a folder.** A row of the preset list, a favourite and an IR of the command page have a grip. A drag needs its
file when it starts and only the host can make one, so the file is asked for when the pointer rests on the grip (or presses it), and Electron's `startDrag` gets it when the grip is dragged (`app/lib/dragout.js`); dragged too early, the player is told to
drag again. The app sends `chosen` `{kind: "dragPreset", id, paths: [target], places}`, `{kind: "dragIr", id, paths, slots}` or
`{kind: "dragFav", id, paths, picked: [[number, name]]}`; the host writes what the export writes (`.hlx`, `.wav`, `.fav`) and
answers `{"type":"dragMade","id":I}`, whether or not it could make all. `target` is a file for one preset or favourite, under the
name its save dialog offers, else a folder. The files are in `drag-out` of the app's own data folder; they are removed by the next
ones, at the next start and at the end. A file of that folder dropped on the window is not imported. A page names no path: the
command page asks with `dragOut` `{do: "make" or "go", what: "ir" or "fav", items, name}`, the preset list with `drag`.

`choose` kinds: `nam` (files), `namFolder`, `picture` (made a PNG of at most 256 px in the temp folder), `export` (a folder),
`settingsSave`, `settingsOpen` (.json), `liveJson` (the firmware's .live.json; the host asks for it); and HX Edit's files, which no page asks for (the app's menu does):

| Kind | Dialog | The host |
|---|---|---|
| `exportPreset`, `exportSetlist`, `exportBundle` | save .hlx, .hls, .hlb | the loaded preset with its unsaved changes; the loaded setlist, all setlists as stored. The first two carry `seen: {setlist, number}`, what was loaded when the dialog opened: nothing is exported when that is another one by then |
| `exportStored`, `exportSeveral` | save .hlx; a folder | asked by the preset list only: the presets picked there, `places: [{setlist, number}]`, as they are stored. In a folder no file is replaced |
| `backup` | save .hxb | every preset, IR and named setting, and the favourites, all of each (FILES.md); read back from the disk |
| `extractBackup` | open .hxb, then a folder | all of it as files in a new folder there, the favourites as .fav |
| `importPresets` | open .hlx, several | also those of an HX Stomp, HX Stomp XL and HX Effects (`hxhost/otherdevices.py`), with a sentence of what was changed or left out; a .pgp is refused in words. asks: from the loaded place on, or the setlist's first empty places. With `to: {setlist, number}` (the preset list: its button, or files dropped on a place) from that place on |
| `importSetlist`, `importBundle` | open .hls, .hlb | asks: over the loaded setlist, over all. Empty places of the file change nothing: a place cannot be made empty. Where the file's names of the setlists are others, a button of the question takes them too |
| `restoreBackup` | open .hxb | asks which part (all, presets with the names of their setlists, IRs, settings with the Global EQ, favourites), makes a backup of now in `backups` of the data folder, asks again with every place named |

The actions `restoreContinue` (after a stop; the note is `restore.json` in the data folder) and `filesStop` (value null) have no dialog
of their own: the File menu asks for them, and no page can. A job stops between two files, places or IR slots, never within one, and says what is done and what
is not. `restoreBackup` with a stopped restore there offers to go on; the picked file is then used if it is the same backup, wherever it was before.
A place for one file is tried before the Floor is read for it, and an older backup goes only when the new one, read back, is what the Floor holds.
One such job runs at a time; what it did is a `notice`. An import of IRs (`irs`, `irsInto`, `irCopy`, `hxhost/area_library.py`) is one too: it says now
and then how far it is, and the list shows what has arrived. A preset's metronome is kept in our files under a name HX Edit
does not have. HX Edit without HX Unbound writes a NAM block under another model's name and without its values: such a preset can be
imported, with a word about it, and is left out of a restore.

The window's own keys: F1 Help (with a button to HX Edit's own guide where it is on the PC, as Help > HX Edit's Guide; the keys: Help > About HX Unbound), F11 full screen, Alt+Enter Preferences (section 10), Ctrl+Q close. The browser's keys are off; the rest are the pages' and the
menu's (section 7).

## 2. Host -> page

Order after `ready` (`focus_view._handle`, `workbench._handle`): `catalog`, `look`, `store`, `floor`, `metronome`, `state`, `dsp`; then W
`options`, `pins`, `prefs`, `previews`, `dspCosts`, `usage`, `library`. `floor`, `metronome`, `state`, `dsp`, `library` only once known.
Neither page draws before it has `catalog` and `state`.

| type | Fields | Made by |
|---|---|---|
| `catalog` | `catalog` (section 3) | `focus_view.catalog`, W adds `workbench.extras` |
| `state` | `state` (section 5) | `focus_view.js` refresh, `with_pictures` |
| `dsp` | `dsp`: [DSP 1, DSP 2], each null or `{load, used, budget: 75, level: "green"/"yellow"/"red", engine?: true}`. `used` = load - 15; yellow from 60 %, red over 90 % | `dsp_meter.js`; `shown_dsp` fills path 2 while a NAM A2 Full is on path 1 |
| `shown` | `shown`: bool. Until true, keys, tools and Levels stay off | the pane |
| `notice` | `text` (up to 200 characters): a request was refused or failed. The Workbench drops its pending change | `FocusView.notice` |
| `favourites` | `favourites` (section 9): the Floor's, once a page has asked for them | `hxhost/area_favourites.py` |
| `look` | `look`: `{assign, factory: {default, category}, categories: [[key, label]], presets}` | `focus_view.look_view` |
| `store` F (sent to both, W ignores it) | `store`: `{storeSlots, rows: [{id, name, icon, gear, floorModels}], variants, lite, pedal}` | `show_store`, `_show_store` |
| `floor` | `floor`: Art packs state, or `{}`; the host adds `within: {text, stop}` while a job of its own runs, `said`, and `toolsGet: true`: where the Floor tools are missing (`headline.key` `no-tools`) the page offers them, and its `check` asks for them | `floor_send.FloorActions.state` |
| `metronome` | `metronome`: null (no tile) or `{epoch, state: "reading"/"newer"/"read", own, global, now: {beats, accent} or null, perPreset, source: "preset"/"global"/null, metronome, busy, said, turning}` | `floor_metronome.Metronome.view` |
| `options` W | `options`: `{level, menuRow, menuBar, classic, layout: "workbench"/"classicplus"/"stage", firmwareNotice, realNames, namesFromFloor, namesNote, floorSettings, drawerWidth, scenePin}` | launcher `menu_options`; `classic` false: no card for HX Edit's own screen in the layout menu (without the field there is one); `firmwareNotice`: a line where the Floor did not say its firmware, else null; `floorSettings` null: no page (`floor_settings.page_view`) |
| `pins` W | `pins`: ["setlist:number"] | `workbench.pinned` |
| `prefs` W | `prefs`: `{levels: {metric, target, custom, snapshots, signal, offsets}, unsaved: {key, word} or null}` | `workbench.prefs` |
| `usage` W | `usage`: [{setlist, preset, name, slots: [1..128]}]; `read`: `{state: "off"/"reading"/"read", done, of, unread: [{setlist, preset, name, damaged?: true}], version}`. Read from every stored preset after a connection, and a place again when it was written. Only with `read` may "no preset uses it" be said, but for the `unread`, which may; without the field `read` it is a record of presets seen | `hxhost/iruse.py`; without `read`: `workbench.usage_view` |
| `previews` W | `previews`: [{name, when, onBlock}] | `workbench.previews_view`; here the one that plays, `hxhost/previewdesk.py` |
| `library` W | `library`: `{rows, problem, pictures, groups, gears, instruments, floorStore, storeSlots, liteMigration?, amps?}` | `workbench.library_view` |
| `dspCosts` W | `costs`: {model: load units} | `dsp_costs.DspCosts` |
| `session` W | `kind`, `data`. Kinds: `status` (its `level` null: the Levels page is its `text` only, as where nothing can be measured), `closed`, `tone`, `toneEnded`, `toolOpen`, `toolFailed` {text}, `presentation` {mode}, `ampUsers`, `ampDone`, `notice` {text} | `tone_preview.WorkbenchSession`, launcher |
| `toolClosed` W | none: the tool's window over the page closed itself | launcher |

`status` data comes from `tone_preview.py` and is not traced field by field here (stage 4).

## 3. `catalog`

| Field | Content |
|---|---|
| `models` | {symbol: `{name, category, key, tint: [r,g,b], pictures: [url], picture: id/null, scene: id/null, params, bypass: bool}`} |
| `models[].params` | [`{id, name, min, max, default, display, kind: "knob"/"switch"/"steps", whole?: true, sync?: {switch, note, min}}`]; a switch has bool or number ends |
| `controls` | {display: `{format, formatUnits, dspToDisplayScale, minimumValue, maximumValue, isDiscrete}`}, aliases followed; always `sync_note` |
| `scenes` | {id: `{name, pictures, w, h, focus: [x,y], zoom, gain, small?}`} |
| `captures` | `{pictures: [url with {icon}]}` |
| `nam` | the NAM engines' symbols; the first is NAM A2 Lite |
| `lists` | [`{name, tint, cab?: true, folders: [{name, models: [symbol], form?}]}`], the picker |
| `pictures` | {id: `{name, group, urls}`}, id `model:<file>` or `capture:<icon>` |
| `nam_kinds` | [`{name, gears}`] |
| `loads` W | {symbol: load units} of a new block of it, as the Floor counts them (`hxhost/dspload.py`) |
| `stereoLoads` | {symbol: load units} of its stereo form, only where that is not its `loads`; standalone |
| `forms` | {symbol: [`"stereo"` / `"legacy"` / `"dual"`]}: the forms of a model the host can make beside its plain one: stereo, an amp with its older cab, two older cabs; standalone |
| `inputs`, `outputs`, `ledColors` W | names by number (HelixControls.json `input_type`, `output_type`, `footswitchLED`) |
| `captureTabs` W | {category: [kind names]} |

The model names, ranges and formats come from the user's own HX Edit folder and are never shipped.

**Pictures** are `https://<name>.focus.example/<file>`; names: `app` (the pages, `src/`), `models`, `full`, `captures`, `capturesfull`, `scenes`,
`plates`, `realgear`. Electron knows `app`, `captures` and `scenes` itself; the host names the others (`focus_view.art_folders`).
Focus Mode reads the pictures' pixels (`crossOrigin`), so they are served with `Access-Control-Allow-Origin`.

## 4. Page -> host

A request the check refuses is dropped; some checks also send a `notice`. The checks are `focus_view.FocusView.checked_*` unless said.
`dsp` is 0 or 1, `id` a block's (section 5).

**The preset** (each is one step of undo unless said)

| Name | Value | Check, notes |
|---|---|---|
| `select` | `{dsp, id}` | not a change |
| `set` | `{dsp, id, key, value, phase}` | `checked_set`. `phase`: `single`, or `begin`, `move`..., `end`: one undo step for the drag. `key`: a param's id, its sync switch or note, or `@enabled` (bypass, a bool) |
| `model` | `{dsp, id, symbol, cab?: true, form?}` | `checked_model`. `form`: one of `catalog.forms` for the symbol, or `"mono"` for the plain one of a model with a stereo form; without it a block stays mono or stereo |
| `capture` | `{dsp, id, slot, engine?}` | `checked_capture`; `engine` W |
| `version` W | `{dsp, id, slot, engine}` | `checked_version`; the knobs are kept |
| `ir` W | `{dsp, id, slot}` | `checked_ir` |
| `add` W | `{dsp, lane, place, symbol?, cab?, form?, slot?, engine?}` | `checked_add`: a model, a capture (`slot`, `engine`), an IR or a Full (`symbol` and `slot`). lane 0/1, place 0..7. Standalone only (the Workbench's "+" between two blocks, shown while the state has `canInsert`): `insert: true` puts it before the block at that place |
| `remove` W | `{dsp, id}` | `checked_remove` |
| | `{what: "several", loads, blocks: [{dsp, id, model}, ...]}` | standalone only (Ctrl+click, Shift+click, Ctrl+A, shown while the state has `canPickSeveral`): two or more blocks in one step, `hxhost/area_several.py`. `loads` and each `model` are what the page showed: when one is another by now, nothing is cleared. A NAM A2 Full takes its engine with it |
| `resetBlock` W | `{dsp, id}` | standalone only (the block's button while the state has `canReset`, and the Edit menu): its values, and its cab's, go back to the factory's; one that a controller or snapshots move, in the current snapshot only. Bypass, assignments and the number of the capture or IR stay. `hxhost/area_defaults.py` |
| `userDefault` W | `{dsp, id}` | standalone only (the Edit menu): the block's values, its cab with its values, its bypass and its IR become the start of every block of that model and form that `add`, `model` or `capture` makes; a changed block keeps its own bypass. Not a change of the preset. Kept on this PC (`userDefaults` in settings.json, `hxhost/userdefaults.py`). The ones the Floor keeps are not read or changed: their command is not known |
| `factoryDefault` W | `{dsp, id}` | standalone only (the Edit menu): the one for that model and form is removed, and the block is reset as by `resetBlock`. Undo brings the block's values back, not the default |
| `move` W | `{dsp, id, lane, place, to?}` | `checked_move`; `to`: the other path's dsp |
| | `{what: "insert" or "copy", dsp, id, lane, place, to?}` | standalone only (a drag onto a block or a "+" between two, and with Ctrl; while the state has `canDragBetween`): before the block at `place`, 0..8 (8: behind the last), where the others make room; `copy` leaves the block and puts a copy there by Paste's rules. One step, `hxhost/area_drag.py` |
| `moveSplit` W | `{dsp, id: "split"/"join", place: 0..8}` | `checked_split` |
| `splitType` W | `{dsp, id: "split", symbol}` | `checked_split_type`, four types |
| `route` W | `{dsp, id: "split"/"join"/"inputB"/"outputB"}` | `checked_route` |
| `endpoint` W | `{dsp, id, value}` | `checked_endpoint`; the number of `inputs` / `outputs` |
| `assign` W | `{dsp, id, field, value, key?}` | `checked_assign`. Fields `fsIndex` 1..12 (standalone, state `canRemoveSwitch`: 0 takes it away; `canPedalBypass`: 13 the toe switch, 14..16 EXP 1..3, with `fsPosition` 0..99 percent and `fsWait` 0..1000 ms), `fsColor`, `fsLabel`, `fsMomentary`, `fsCc`; with `key`: `controller`, `cc`, `min`, `max`. With state `canLeaveOut` also `snapBypass` (bool, a block's) and, with `key`, `snapControl` (bool, of a value on Variax, a footswitch or MIDI): false, the snapshots leave it alone. On `inputB` / `outputB` only those with `key` |
| `snapValue` W | `{dsp, id, snapshot, key, value}` | `checked_snap_value` |
| `snapJob` W | `{dsp, id, token, controllers: {key: 0/19}, steps: [{snapshot, values}], back}` | `checked_snap_job`; answered in `state.snapJob` |
| `rename` W | `{what: "snapshot", index, name}` or `{what: "preset", setlist, number, name}` | `checked_rename`: 10 and 16 characters. The preset's is sent after a Save and changes the stored preset, no undo |
| `snapColor` W | `{index, color}` | `checked_snapshot_color`, 0..11 |
| `undo`, `redo` | null or `{key: "ctrl+z"/"ctrl+y"/"ctrl+shift+z"}` | the key is for the trace |
| `snapshot` | 0..7 | `checked_snapshot` |
| `preset` | `"previous"`, `"next"`, a number, or W `{setlist, number}` | `checked_preset`; not an undo step; the unsaved changes are lost (the Workbench asks first). For a damaged preset the host asks (`ask`) before it loads; its yes is void after another load or change. `{to: one of these, loads}`, where `checksLoads`: the answer to a question about the loaded preset; not done, and said, when that is not the load there is |
| `setlist` W | `{setlist}` | `checked_look`: read that setlist's names into `state.looking`; loads nothing |
| `save` W | null or `{loads}` | section 1 |
| `metronome` | `{epoch, to}` | `floor_metronome.ask`. `to`: 0 the global values, else 1 + 2 * (beats - 2) + accent |
| `tempo` | bpm, 20 to 240 | the preset's, one step of undo. Asked by the Workbench's bpm box (taps, or typed) while the state has `canSetTempo` |
| `tempoSelect` W | 0 Per Snapshot, 1 Per Preset, 2 Global | the Floor's setting 14 (STORAGE, no step of undo): asked with an `ask` `tempoSelect:n` first, then written and read back, `hxhost/area_tempo.py` |
| `endSetting` W | `{dsp, id, key, value, phase}` | a control of `state.endSettings`, `hxhost/area_ends.py`: a setting of the preset, one step of undo. The whole buffer is written, at `single` and `end` only |
| `presetName` | `{what: "preset", setlist, number, name}`; the stored name takes a typed one back | as `rename`; writes nothing |
| `metronomeView` | `{do: "open"/"close"/"focus"/"perPreset"}` | `floor_metronome.look` |

**The window and kept choices**

| Name | Value | Notes |
|---|---|---|
| `exit` F | null | back to the Workbench |
| `menu` W | `"focus"`, `"classic"`, `"checkSlots"`, `"realNames"` | `checked_menu`. `classic` is HX Edit's own screen: not asked for in the standalone editor (`options.classic` is false) |
| `menuBar` W | bool | HX Edit's menu bar: the same |
| `layout`, `scenePin`, `drawerWidth` W | name, bool, pixels | `workbench.checked_*`; answered with `options` |
| `pin` W | `{setlist, number, on}` | `pins_after`; answered with `pins` |
| `prefs` W | `{levels}` | `prefs_after`; answered with `prefs` |
| `unsavedNote` W | `{key, word}` or `{}` | `checked_unsaved`; comes back in `prefs.unsaved` at the next start |
| `look` | `{scope: "block"/"preset"/"default", preset?, key?, category?, scene?, picture?, default?, clear?, adopt?}` | `changed_look`; answered with `look` |
| `floorSetting` W | `{id, to, from}` | `floor_settings_change` |
| `floorSettingsBack` W | `{do, ids?, at}` or `{do, seq}` | `floor_settings_keep`, `floor_unbound_files` |
| `export`, `choose` W | section 1 | |

**The Floor's captures and the tools** (stage 4; answers in `library`, `session`, `notice`)

| Name | Value | Notes |
|---|---|---|
| `floor` | `{do: "refresh"/"send"/"apply"/"check"/"use"/"artGet"/"artStop"/"restarted"/"show"/"stop", variant?, choice?}` | `checked_floor_ask` |
| `clear` W | `{slots, usage?}`; `usage`: the `version` of the `usage` the player was shown | `workbench.checked_clear`; answered in `state.clearing`, `state.clearNote`. Refused until every stored preset is read. Where a preset uses a slot and `usage` is not the present version, the host asks first (`ask`), naming them |
| `library` W | `{do, id?, value?}`; do: `liteMigration`, `storeList`, `storeRemoveNumber`, `storeSend`, `storeRemove`, `gear`, `instrument`, `icon`, `iconDelete`, `remove`, `removeMany`, `openSource`, `ampSend`, `ampOff`, `ampMove`, `ampCancel`, `ampUsers` | `workbench.checked_library`, `checked_amp`, `checked_store_remove`. The launcher also takes `view`; no page asks it. What changes the store goes one after another in the order asked (`hxhost/sendqueue.py`), captures for IR slots (`levels` `load`) among it; the same one twice is one. A row that waits says so (`queued`, `floorStoreText`; an amp: `todo`, `live`), its `storeRemove` or `ampCancel` takes it back, and a lost link ends all that wait. In `amps.rows` a send that can be taken back has `takeBack`, the number it goes to, and the pages then show Take it back; `amps.inTurn` is true here, and the page counts a number as taken from the click on. A number that a send in hand or waiting goes to is in `amps.numbers`, `nextFree` leaves it out, and it is refused to another amp; it is free again when the send is taken back, fails or ends with the link or the program and nothing of the amp is there |
| `levels` W | `{do, arg?, key?, ids?, page?}`; do: `open`, `close`, `levelScan`, `levelApply`, `levelUndo`, `levelGuitar`, `levelGuitarRemove`, `levelCancel`, `load`, `use`, `pick`, `end`, `replace`, `floorPut`, `floorRemove`, `versionDefault`, `useVersion`, `versionRemove`, `listen`, `listenStop`, `optimize`, `optimizeCancel`, `light`, `lightCancel`, `toolsDownload`, `toolsCancel`, `toolsDismiss`, `toolsRemove` | `workbench.LEVEL_COMMANDS`, `checked_floor`. `levelApply`'s `here`: the page asked nothing, so only this preset may be changed, and none stored. `load`, `use` and `useVersion` put a capture of the library on the selected NAM block, one undo step; `load` first writes it to the lowest free IR slot, only on a Floor whose NAM blocks play those. `pick` plays a capture on the selected NAM A2 Lite block from slot 128 until `end`, `close` or another page, on such a Floor only; `replace` 128 lets what that slot holds make room (kept as a file, put back). It is the preview of `tray` too (`hxhost/previewdesk.py`): one plays at a time, `trial` in the `status` message is the capture whose preview plays. Why one is off is in `why: {install, audition}` of the `status` message. `level.stops` true there: `levelCancel` stops a `levelApply` and a `levelUndo` too, after the preset in hand. One that loads or stores presets does not begin while the loaded one has unsaved changes, and stops where something is changed or another preset chosen meanwhile; `text` says why |
| `tray` W | `{do, trial?, slot?, id?, dsp?, variant?}`; do: `save`, `keep`, `end`, `target`, `profile`, `full`, `put`, `replace`, `retry`, `preview`, `source` | launcher, then `TonePreview.tone_action`; here `hxhost/area_tone.py`. `save`, `keep`, `end`, `target`, `replace` and `preview` only where NAM A2 Lite blocks play IR slots (`hxhost/previewdesk.py`); `replace` takes slot 128 only: what it holds is kept as a file and put back |
| `tool` W | `{name: "tone"/"level"/"look"/"library", x, y, w, h}` | a tool's own window laid over the page; the rectangle is in the page's device pixels |
| `toolDock`, `toolPlace` W | `{x, y, w, h}`, `toolPlace` also `hide?: true` | that window put back, or moved |
| `toolClose`, `toolFront` W | null or `{why}` | |
| `menuEntry` | an entry's id | standalone only (state `canMenu`: right-click menus, `src/context_menu.js`, and the keys P, I, F, Tab and the arrows, `src/panel_keys.js`): the app does that entry of the menu bar, of those in `SHARED` of `app/lib/menu.js`; `tap` (Focus Mode's T) taps the Workbench's tempo |
| `toolPop` W | null | standalone only (state `canPopOut`): the app puts the site's view into a window of its own and posts session `presentation`; closing that window, or `toolDock`, puts it back |

**In the launcher's code, never from a page:** `load`, `failed`, `costs`, `notice` (the driver's and the pane's own words) and `chosen`.
The host should refuse them from a page.

## 5. `state`

Sent whole, only when its text differs from the last one. "Buffer": read from the edit buffer; "HX Edit": its own window's or
undo history's knowledge, which the host has to keep itself. With no preset open: `{blocks: [], selected: null, values: {},
captures: [], preset: null, presets: null, snapshots: [], snapshotColors: [], snapshot: null, undo: null}` and nothing else.

### The chain

| Field | Type | Made from |
|---|---|---|
| `blocks` | list, both paths, ends first, then `block0`..`block15` | Buffer, `focusSnapshot` |
| `blocks[].dsp`, `.id` | 0/1; `inputA`, `inputB`, `split`, `join`, `outputA`, `outputB`, `block0`..`block15` | Buffer |
| `blocks[].model` | symbol, a key of `catalog.models` | `@model` |
| `blocks[].position` | int or null: place 0..7; the split's and mixer's: the gap 0..8 | `@position` |
| `blocks[].path` | 0 lane A, 1 lane B | `@path` |
| `blocks[].enabled` | bool, true unless bypassed | `@enabled` |
| `blocks[].load` | load units of this block, its form (mono, stereo) and its cab counted; absent when not known | standalone, `hxhost/dspload.py` |
| `blocks[].form` | `"stereo"`, `"legacy"` or `"dual"` where the block is that form of its model (`catalog.forms`), else absent | standalone |
| `blocks[].lacks` | the controls of the model that this block has not: only another form of it has them, or none on the Floor; absent without any | standalone |
| `blocks[].snapshotOff` | true where the snapshots leave the block's bypass alone, else absent | standalone |
| `blocks[].cab` | true on an amp with its cab in one block, else absent | `@type` 3 |
| `blocks[].input`, `.output` | int, only on inputs / outputs: the number of `catalog.inputs` / `outputs` | `@input`, `@output` |
| `blocks[].values` | {param: number/bool}, only on `split` and `join` | Buffer |
| `blocks[].slot` | int or null, only on NAM and IR blocks: the slot or store number | `Index` |
| `blocks[].fullModel` | int or null, only on a NAM A2 Full: its store number | `Index` |
| `topology` | [path 1, path 2]: `"A"`, `"SABJ"`, `"SAB"`, `"ABJ"`, `"AB"` or null | `@topology0/1` |
| `selected` | `{dsp, id}` or null | `@cursor_dsp`, `@cursor_group` |
| `values` | {param, sync switch or note: number/bool} of the selected block, in the parameter's own units; of an input `@input`, of an output `@output` too, which `set` takes at the end of a turn as `endpoint` does | Buffer |
| `endSettings` | null, or for the selected input or output `{dsp, id, tabs: [{key, name, note, params, values, rules}]}`: `powercab` and `dt` on an output that goes to Multi or Digital, `guitar` and `variax` on an input that takes Multi, the guitar or the Variax. `params` as a model's, `rules` {display: how it is shown}; `note`: why the preset's own do not count, then without `params` (the Floor's settings 33, 250 and 324, only read) | standalone, `hxhost/area_ends.py` |
| `assign` | null, or for the selected block `{dsp, id, controls, footswitch, snapshots}` | Buffer, `focusAssign` |
| `assign.controls` | {param: `{controller?, min?, max?, cc?, snapshotOff?}`}. Controller: 0 none, 1-3 EXP, 4 / 5 Variax, n + 5 footswitch n, 18 MIDI CC, 19 snapshots | controller records |
| `assign.footswitch` | `{index?, label?, color?, ledColor?, momentary?, enabled?, cc?, position?, wait?}`; the last two (percent, ms) of a bypass by a pedal | footswitch records |
| `assign.none` | why nothing can be assigned there, in words; no host sends it now | host |
| `assignments` | [`{dsp, id, key?, controller?, index?, cc?, snapshotOff?}`], the whole preset's in the order of the chain; without a key: of an on and off | switch and controller records |
| `assign.snapshots` | 8 of `{on?, values: {param: value}}` | snapshot records |

Seen in HX Edit's own export of 508 presets, and made so by `hxhost/pagestate.py`:
- At a load the blocks of a path are numbered from 0, lane A before lane B, each by place (`hxhost/blockids.py`).
- The split's and the mixer's `position` are the preset's place - 1; 0 and 8 where the path has none.
- A split or a mixer may stand past blocks of lane B (51 of 123 paths): lane B's places say where a block is drawn, not where it is fed.
- `assign.footswitch.index` is the footswitch's number; 13 for the toe switch, 13 + n for a bypass by EXP n.
- `slot` and the slots of `irs` count from 1, the Floor's own IR list from 0.

### The preset

| Field | Type | Made from |
|---|---|---|
| `preset` | `{setlist, number, name}` or null; both numbers from 0 | HX Edit's header; the Floor's 0x17 has the same |
| `presets` | the loaded setlist's 128 names; null while not known, or while the loaded name and its row differ | HX Edit's list |
| `setlists` | `{names: [8], shown: index or null}` or null | HX Edit's chooser |
| `looking` | null or `{setlist, state: "reading"/"ok"/"failed", names?}`: the answer to `setlist` | host |
| `snapshots` | names, up to 8 | `snapshotN @name` |
| `snapshotColors` | 0 Auto .. 11 Off, or null, one per snapshot | `@ledcolor` |
| `snapshot` | 0..7 or null; during a grid change or a job that goes back, the one it returns to | `@current_snapshot` |
| `tempo` | number or null (null hides it) | `@tempo`; the Floor's setting 15 while `tempoSelect` is 2 |
| `canSetTempo`, `tempoSelect` | bool; 0 to 2, or null where the Floor did not say. With 2 the tempo cannot be set here | standalone, `hxhost/area_tempo.py` |
| `presetRenameReady` | bool: a preset can be renamed | host |
| `pendingName` | null or the name typed for the loaded preset: the next Save, from any page, stores the preset under it; Save As offers it, and one onto the loaded place ends it, as does another name given at the unit. Without the field (HX Edit) the Workbench keeps it and asks for `rename` after the Save | host, `area_save.py` |
| `presetRename` | null or `{setlist, number, name, state: "asked"/"ok"/"failed"}` | host, read back |

### What this host does

Each true, or absent (as from HX Edit Unbound): the pages then offer nothing of it.

- `canInsert`: a block added between two
- `canDragBetween`: a block dropped between two or on one, and copied with Ctrl (`move`)
- `canPickSeveral`: several blocks chosen at once
- `canReset`: "Reset block values"
- `canPedalBypass`: a block turned on and off by EXP 1 to 3 or the toe switch
- `canAssignHere`: what moves a control, and what turns a block on and off, from a right-click; Alt + click or S for the snapshots
- `canFavourites`: the Floor's favourites are offered, as a category of the model list (section 9)
- `canLeaveOut`: Snapshot bypass of a block, Snapshot control of a value a footswitch, a Variax knob or MIDI moves
- `canRemoveSwitch`: "No footswitch"
- `canSetTempo`: the tempo tapped (also by T) and typed
- `canPopOut`: TONE3000 in a window of its own
- `canMenu`: right-click menus, and the keys P, I, F, Tab and the arrows between the panels (`menuEntry`)

### How it is drawn

The player's choices in the standalone editor (section 10). Without them, as from HX Edit Unbound: 000 to 127, and every name.

| Field | Type | Made from |
|---|---|---|
| `numbering` | `"number"` (000 to 127) or `"bank"` (01A to 32D): how both pages show a preset's number | `area_preferences.py` |
| `blockNames` | bool; false: in the Workbench a block's name shows only under the mouse or with the keys on it | `area_preferences.py` |

### Undo and the unsaved dot

The host says whether there are changes that are not stored (`unsaved`): the dot, and the question before another preset is loaded, in the
Workbench and in Focus Mode. Without that field (HX Edit) the Workbench works the dot out itself (`savedMark` in `workbench.html`): shown when
`undoAt` is not where it was at the load or the last save, or when `metronomeUnsaved` or `leftUnsaved`; Focus Mode then asks nothing.

| Field | Type | Made from |
|---|---|---|
| `undo`, `redo` | bool or null (unknown: the page counts steps itself) | HX Edit |
| `undoAt` | int or null: the position in the undo history. Moves by one for each step, back on undo; stays on a save and on a load | HX Edit, a ring |
| `undoSize` | int 2..1024 or null: the ring's size (33). `undoAt` comes round at it | HX Edit |
| `saved` | null or `{key: "setlist:number", at: undoAt at the save, n}`; `n` grows by one with each save | HX Edit |
| `changed` | bool or null: the preset has been changed | HX Edit; the Floor's 0x17 field 75 |
| `unsaved` | bool: the player's changes are not stored. The steps between now and what was loaded or last saved, `leftUnsaved`, a look draft, `metronomeUnsaved`. Not: another snapshot chosen, a value a pedal moves, what the Floor sets by itself after a load, routing put back | `journal.py`, `session.py`, `area_looks.py`, `area_metronome.py` |
| `presetUnsaved` | bool: `unsaved` without what the areas add to it (a look, a typed name, the metronome) | `session.py` |
| `leftUnsaved` | bool: the dot too: the Floor held changes already when the program found it; until a load or a save | the Floor's 0x17 field 75 at a connection |
| `loads` | int, grows with each load, the same preset included. Read by `floor_metronome.py`; by the pages for what was begun on one preset and is let go on another | HX Edit |
| `checksLoads` | true here: the pages send with an edit whose value is an object also `loads`, as they had it (`workbenchOfLoad`), and the host drops one that is not of the load there is. A request without it is always done | `pages.py` |
| `metronomeUnsaved` | bool: the dot, for values the undo history does not hold | `area_metronome.py`: from a change the Floor took to a load or a save |
| `lookRedo` | bool: Redo offered for a parked look draft. Always false here: a look change is a step of the undo history (`area_looks.py`) | look sync |
| `lookMarks` | null here, for the same reason; in HX Edit null or `{mark: {key, at, from}/null, saved: {key, at, n}/null, unmarked: {key, from, to, n}/null}` | look sync |
| `previewing` | bool or null: a capture preview plays | `tone_view.js`; `hxhost/previewdesk.py` |
| `previewEnded` | null or `{from, to, at}`: undo positions before and after a preview, `at` in ms. Here both are the same: a preview is no step of undo | `tone_view.js`; `hxhost/previewdesk.py` |

A host may use a plain counter for `undoAt` if undo lowers it, a load leaves it and `undoSize` is null. ?

### The Floor's slots

| Field | Type | Made from |
|---|---|---|
| `captures` | [`{slot, name, icon, gear, id?}`]: the library's captures on the Floor. `icon` is filled by `with_pictures` | `nam_view.js`, `focus_view.py` |
| `irs` | [`{slot, name}`]: plain IRs | `nam_view.js` |
| `otherCaptures` | [`{slot, name}`]: captures this library does not list | `nam_view.js` |
| `versionCaptures` | [`{slot, id, name, gear, icon, version}`] | `nam_view.js` |
| `slot128` | null or `{name}`: what User IR 128 holds | `nam_view.js` |
| `slotsPlayed` | the IR slots the loaded preset plays as it is now, in any snapshot and under any controller | host |
| `slotsNote` | null or why it is not known which captures of the library the IR slots hold (the converter is not there), for the Floor slots page. HX Edit Unbound does not send it | host |
| `clearing` | null or the slots being cleared | host |
| `clearNote` | null or `{text, at}`: a Clear that did not happen; shown until OK, once per `at` | host |

### Work under way

| Field | Type | Made from |
|---|---|---|
| `gridEdit` | null or `{snapshot, stage: "landing"/"written"/"returning"}` ? | `snapValue` |
| `snapJob` | null, `{token, done: false, step, of, stage}`, or the last one's `{token, done: true, failed: [{snapshot, why}], written: [snapshot], why, at}` | `snapJob` |

## 6. Doubts

- `gridEdit`: made, but no page reads it.
- A plain `undoAt` counter: from reading `workbench_layout.js` (`workbenchOwnSteps` and the marks), not tried against a real host.
- The tools' own windows (`tool`) are not traced.
- `irs`, `otherCaptures`, `versionCaptures`, `slot128`, `library`, `floor`, `session`: their meaning on a Floor whose store holds the captures is in
  `floor_store_live.py` and `workbench.library_view`, read here only as far as their shape.

## 7. The menu bar and the window's own windows

`app/lib/menu.js` has every entry in one table. The menu shows the keys and takes none: a page's script (`preload.js`) takes those the page
does not do itself, never while a text field has the key or a page's box (`.modal`) is open. For a key the page does itself (Save, Undo,
Redo, Select All, Clear, Rename) the menu presses that key on the page.

Actions to the host, as page `workbench`, that no page can send:

| Name | Value | Notes |
|---|---|---|
| `edit` | `{what, at?}`: `copy`, `cut`, `paste`, `pasteBefore`, `pasteAfter`, `clearAll`, `clearAssignments`, `copySnapshot`, `pasteSnapshot`; `at` `{dsp, lane, place, insert?}` with a paste: the empty place, or the one between two blocks, that the page shows picked | `hxhost/area_clip.py` (`copy` and the pastes also of the settings of an input, output, split or mixer, onto one of its kind), `clearAssignments` `hxhost/area_assign.py`; the edit buffer only, one undo step each |
| `places` | `{what: "names", setlist}` | that setlist's names |
| `places` | `{what: "copy", from: [place]}` | reads these presets, one at a time between other requests, and then answers `copied`; anything else asked of `places` but `names` and `go` ends the reading, and a source written meanwhile makes it a `no`. They are held until the next copy or the end of the connection: a paste writes what was there at the copy, whatever has moved or was written since |
| `places` | `{what: "insert", from: [place], at: place, after}` | Paste Before / Paste After: asked like `paste`; the presets behind move along, written from the last place forwards |
| `places` | `{what: "move", from: [place], at: place, after}` | presets of one setlist dragged to another spot of it: asked like `paste`; the order changes and nothing else. If it stops half way the presets are put back |
| | `{what: "saveAs", setlist, number, name, seen: the place of the preset it was opened for}` (`no` when another one is loaded by now), `{what: "rename", setlist, number, name}`, `{what: "paste", from: [{setlist, number}], to: {setlist, number}}` | `hxhost/area_places.py`; read and checked only, answered by `ask` or `no`. `to` is the first of places in a row |
| | `{what: "go", ticket}` | WRITES STORAGE: does what the last `ask` said, once |
| | `{what: "cancel"}` | the question is void, a copy still being read ends |

Answers are posts of the type `places` to `workbench`; the window gives them to its own page (`sheet.html`), not to the Workbench. By `what`:
`names` {setlist, names}, `copied` {from}, `ask` {ticket, title, lines, button}, `no` {text, again?: true: nothing is copied any more, or something else than `from`}, `progress` {done, of}, `done` {ok, text}.

Before a stored preset is replaced it is kept as a file in `replaced presets` of the data folder; without that nothing is written.
A favourite that is replaced is kept in `replaced favourites`, as a .fav.

## 8. The command page (the standalone editor's own)

`app/pages/command.html`, page `"command"`: the Command Center and the Global EQ. Opened by Ctrl+Shift+M / Ctrl+Shift+G, or `app.openCommandPage('command' | 'geq')`
for a menu. It gets no catalog. Host -> page: `command` {connected, preset, sources: [{source, name, group, canLabel, canColour, type, typeName, values: [{number, name, value,
lo, hi}], switch}], types, colors, labelLongest,
copiedAll}, `geq` {on, midGain, midGainMost, values}, `notice`; app -> page: `tab`. Page -> host: `command` {what: type / value /
label / colour / copy / paste, source, ...}, or for all 24 positions {what: copyAll / pasteAll / clearAll}, one step of Undo each, `geq` {what: read / on / midGain, value}, `undo`, `redo`, `save`, `exit`. A value with `lo` null is read-only.

## 9. Favourites, IR names, setlist names

The command page's third tab (`app/pages/favs.js`, `hxhost/area_favourites.py`); the window's `tab` message is `favourites`.

| Page -> host | Value |
|---|---|
| `fav` | `{what: "read"}`; `use`, `delete`, `copy` `{number, name}`; `delete` `{several: [[number, name], ...]}` (a long list in several messages, all but the last with `more: true`): none unless each is still there, the last first, each read back, and how many are gone is a notice; `rename` `{number, name, new}`; `move` `{number, name, by: -1 or 1}`; `save` `{new, block: as it was shown when the question was opened}` and `paste` `{}`, at the end, or with `{number, over, replace}` before that one or in its place. `use` with `at: {dsp, id}`: only while that block is the selected one. `add` `{number, name, at: {dsp, lane, place}}`: into an empty place, or with `insert: true` between two; one step of Undo, written as a pasted block is, because the Floor's own command (0x76) was seen on a block only. `sort` `{by: "device" / "category" / "name"}`: how the pages show the list, kept on this PC |
| `irRename` | `{slot from 1, name, new}` (`area_library.py`) |
| `irMove` | `{slot, name, to, over: the name in that slot, or null}`: to an empty slot, or the two change places; both are kept as files first, and put back if it fails |
| `irCopy` | `{from: [[slot, name], ...], to}`: to the slot `to` and those behind it. What is there is named in a question first, with the presets that use it, and kept as a file; not over an IR the loaded preset uses, nor a capture |
| `irClear` | `{slots}`: as `clear` of the Workbench, and the outcome is a notice |
| `choose` | `{kind: "irs"}` (.wav, several, to the lowest free slots), `{kind: "irsInto", slot}` (.wav, several, to that slot and those behind it, asked as `irCopy`; nothing is put there when one of the files is no IR), `{kind: "irExport", slots}` (a folder); `{kind: "exportFavourite", picked: [[number, name]]}` (one .fav), `{kind: "favExport", picked}` (a .fav of each, in a folder; no file there is replaced), `{kind: "exportFavourites"}` (all, one .json), `{kind: "importFavourites"}` (.fav, .hxb or .json, several; added at the end, at most 128 on a Floor; what the Floor cannot have is left out and named) |

`name`, `over` and `block` are what the page showed: when that number holds another by now, or another block or load of a preset is there, nothing is written.
Host -> page: `{type: "favourites", favourites: {list: [{number, name, model, category, symbol, form: `"stereo"` or `""`}], block: {grid, name, load} or null, place: {dsp, lane, place} of the empty place selected or null, by, irs: [{slot, name}], copied: name or null}}`.
The Workbench gets the same message once a page has asked; `state.canFavourites` says that the host offers them: a category of the model list.
Seen on a Floor beyond the recordings (`live/favs1.py`, all ok): 0x77 with `1f` False replaces the favourite at that number,
with True inserts before it; 0x72 with `76` = the count and `1f` True adds at the end. The setlist's and the IR's rename too.
0x72 answers with the whole favourite. Notices 57, 58 and 61 are not recorded; they are read as a change of the favourites.
A setlist's name: `places` `{what: "renameSetlist", setlist, name}`, asked and then `go` as the others; `{what: "setlists", setlists}` after it.

## 10. The Preferences window (the standalone editor's own)

`app/prefs.html` over the pages, by File > Preferences... or Alt+Enter, with or without a Floor. `hxhost/preferences.py` has what each choice
means, `area_preferences.py` the requests. All of it is kept in `settings.json` of the data folder, but for TONE3000's key: a file of its own beside it
(`hxhost/tonekey.py`). A damaged `settings.json` is put aside as `settings.json.damaged` (then ` 2`, ...); one that is there and cannot be read
is not written over, and what is chosen counts until the editor closes. Either is told once at the start, by an `ask` with one button.

Action `preferences` to the host, as page `workbench`, that no page can send:

| Value | Notes |
|---|---|
| `{what: "read"}`, `{what: "close"}` | while it is open the host tells it what changes by itself (a Floor that comes) |
| `{what: "set", name, value}` | `layout`, `drawerWidth`, `scenePin`: as the Workbench's own requests; `gear`: one of `nam_catalog.GEAR_CHOICES`; `levels`: any of `metric`, `target`, `custom`, `snapshots`, the rest of `prefs.levels` stays; `presetNumbering`: `"number"` / `"bank"`; `blockNames`, `linkBridge`: bool; `irChannel`: `"left"` / `"right"` / `"both"` (half the sum), for stereo files at an import; `toneKey`: a TONE3000 Publishable Key (`t3k_pub_...`), used from then on; `forget`: `models`, `captures`, `scenes`, `floorTools`, `floorLiveJson` or `toneKey` |
| `{what: "tools", do: "get" / "stop" / "remove", name}` | the tools of section 12. `get` downloads at once, its button says what and how much; `stop` needs no `name` |
| `{what: "defaults"}` | every choice of the window; never TONE3000's key, looks, pins, the offsets of `prefs.levels`, or anything on the Floor |

`chosen` with `{kind: "prefFolder", id, paths}` (`models`, `captures`, `scenes`: a folder with pictures; `floorTools`) and `{kind: "prefFile", id:
"floorLiveJson", paths}`: from the window's own buttons. The three picture folders count from the next start, the rest at once.
`floorTools` goes before `HX_UNBOUND_FLOOR`, for the modules of `src/` too (`hxhost/folders.py`). `preferences.toneKey`: `{from: "own" / "unbound" / "environment" / "", own: bool}`, never the key.
`preferences.fetched`: of each of the tools of section 12 `{name, words, whose, page, commit, size (MB), from: "fetched" / "own" / "", path, removable, older, getting: how far a download is, or ""}`.

The host answers each with a line for the app: `{type: "preferences", preferences, note}`; `note`: why something was refused, or "".

## 11. HX Edit's files and the first page (the standalone editor's own)

`hxhost/firststart.py`. The host reads HX Edit's folder: `FILES` and `PICTURES` of `hxhost/savedhx.py` and the guide. At each start it takes the first of:

1. the editor's own copy, `HX Edit files` in the host's data folder: laid out as HX Edit's folder, with `record.json` (the version, and the
   SHA-256 of every file). It counts only when it is whole and of a version in `folders.known_versions`;
2. an installed HX Edit (`--hx-edit`, `HX_EDIT_DIR`, `HX_EDIT_SOURCE_DIRECTORY`, the usual folder), known by the SHA-256 of `HX Edit.exe`. It goes before a
   copy of an older version. In use, it is copied to 1 in the background, once nothing in it changed for 10 s (an installer may be at work);
3. the installer the player downloaded. The host says `hxfiles` `needed` and stays: `why` there is none, `wrong` with the file chosen last,
   `busy` while one is read. It looks every 5 s for an HX Edit installed meanwhile. The pages' `ready` lines are kept for the start that follows.

The page is `app/first.html`. Buttons open Line 6's page of that installer (for Windows, which every system needs) or, should it have moved, of all its downloads
in the browser, addresses only `app/lib/first.js` has. Signing in and the terms are between the player and Line 6. Another button opens a dialog and gives
the action `chosen` `{kind: "hxInstaller", paths: [file]}`. Nothing is downloaded and no installer is run.

While the page is open the window looks every 3 s at the top of the user's Downloads folder (`app/lib/downloaded.js`) for a file with the name and size of one of
`installers` (`folders.installer_files`). It offers the newest that did not change between two looks and has no unfinished part beside it; only the button "Use it"
gives the same `chosen`. The page is told that there is one, never its path. The checks below decide, not the name.

Windows, `app/lib/usbdriver.js`: the editor's link needs Line 6's package `l6winusb.inf` (interface 0; `l6helix.inf` with the service `l6Helix` is the sound). Any
user may list `System32\DriverStore\FileRepository`: without that package the page says where the driver is to be had, with it nothing, and where the
folder cannot be read a line at the foot. Other systems need no driver and hear of none.

An installer is held open against changes, then checked: its signature by Windows (`hxhost/signature.py`; elsewhere its SHA-256 must be a known one, `hxhost/knowninstaller.py`), the signer (Yamaha Guitar Group, Inc.), and the
version by the SHA-256 of the `HX Edit.exe` in it. `hxhost/nsis.py` unpacks it with nothing but Python's zlib: NSIS 3, 8-bit text, each file packed
for itself with Deflate, as 3.82's is. Another form is refused. Only the names of `savedhx.needed` are ever written.
`HXU_TEST_INSTALLER`: HX Edit's own installer for the tests, which skip without it.

## 12. Tools of other projects (the standalone editor's own)

Two folders this program runs programs of, both GPL-3 and not in the package: `hx-unbound-floor` ("the Floor tools") and `helix-lt-nam`
("the NAM converter"). `hxhost/toolfetch.py` names one commit of each and downloads it, `hxhost/tooldesk.py` asks, shows and goes on.

| Needs | Floor tools | NAM converter |
|---|---|---|
| Asked about when the player wants it | Update your Floor, Apply now, Check the Floor (Art packs); a Full put on the Floor | a Lite made from a .nam put on the Floor or heard on a block; a tone of TONE3000; making and hearing other versions |
| In the background, never asked about | reading the pictures of a Floor that comes; the live look | which captures of the library the IR slots hold |
| Where that says it is off | Art packs (`toolsGet`), and Preferences at Send look changes at once | the Floor slots page (`slotsNote`) |

- **Asked:** an `ask` with an id `tools:...`: what is wanted, whose tools, licence, size; Download or Not now. One question for all that waits.
  After a yes `fetching` tells how far it is; Cancel, Not now and a close leave nothing behind, and the next time asks again. A failure is
  an `ask` with the reason: Try again or Not now. Tools that came and cannot be used are said once, not asked about again. Then everything that waited is done, and the background work begins.
- **Fetched:** `https://codeload.github.com/OWNER/PROJECT/zip/COMMIT`, no other server, with a User-Agent that names nothing of this program. The zip is read
  into memory, refused whole for any path that leads elsewhere, and its files are compared with the hash in `toolfetch.TOOLS` before one is written. They go to
  `tools/<name>/.part-...` of the data folder, then one rename to `tools/<name>/<first 12 digits of the commit>`. `FETCHED.json` in it, written last, marks a whole one.
  Another commit there counts for nothing: the question says that a newer version is needed, and the older folder goes once the newer is in place.
- **Which folder counts** (`folders.ToolsFolder`): of the Floor tools the first that is as new as this program needs: chosen in Preferences, `HX_UNBOUND_FLOOR`,
  beside the program (a checkout, or a package made `--with-tools`), fetched. Of the converter: `floor_lite_store.CONVERTER` or beside the program, else fetched.
- Tests: `tests/made_tools.py` is a made-up GitHub with made-up zips, and the host with them; `tests/made_store_host.py` gives the real tools out of
  checkouts (`HXU_TEST_TOOLS`) and has a store for what they convert. No test asks the real one.
