# HX Edit Unbound

**Part of [HX Unbound](https://github.com/Suddl3/hx-unbound).** A modern editor for the Helix Floor: the **Workbench**. There are [two ways to run it](#two-editors): as a program of its own on Windows, Linux and macOS, or built over Line 6's own HX Edit on Windows. It adds a NAM capture library with gear pictures, TONE3000 browsing and previews, Focus Mode, Level presets and a DSP meter. It is made for [HX Unbound Floor firmware](https://github.com/Suddl3/hx-unbound-floor).

![HX Edit Unbound: the Workbench with the block picker open on NAM captures](docs/screenshots/picker-showcase.png)
<p align="center"><em>The Workbench on a full preset, picking a NAM capture for a new block.</em></p>

> **Test builds.** Both editors have run on one Helix Floor with HX Unbound Floor firmware. Not tested: stock Floor firmware, the NAM Pedal firmware, other Helix units. [What has run on a Floor](docs/FLOOR-WORKFLOW.md#status-november-26).

## Two editors

| | **The standalone editor** (new, a test) | **HX Edit Unbound** |
|---|---|---|
| What it is | A program of its own. HX Edit does not run | Built over Line 6's HX Edit, which runs with it |
| Systems | **Windows, Linux and macOS** (macOS: not tried with a Floor yet) | Windows |
| To start | Unpack and open. Once, it reads HX Edit's installer or an installed HX Edit | HX Edit, Python, Git and `setup.ps1` |
| Layouts | Workbench, Classic+, Rig on stage | the same three, and Classic |
| Take this one | for a simple start, Linux or a Mac, or one undo list for the editor and the Floor | for the one in use the longest, a Variax, or the Classic layout |
| Start here | **[The standalone editor](standalone/README.md)** | **[Get started](#get-started)** below |

Both have the same Workbench, Focus Mode and NAM library pages, so [What it adds](#what-it-adds) shows what you get in either; a few details differ, and Levels works on Windows only for now. Both can be on one PC, but only one can be open at a time, because the Floor takes one connection. Presets are on the Floor, so both show the same ones. The standalone editor keeps a NAM library of its own.

The setup, layouts and documents below are written for HX Edit Unbound.

## Get started

*HX Edit Unbound, on Windows. For the other one: [The standalone editor](standalone/README.md).*

You need: Windows 10 or 11 (64-bit), the official **HX Edit 3.82** installed in its usual folder, **Python 3.10 or newer** (64-bit) and **Git**. A Helix Floor with [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor) firmware for the NAM features.

```powershell
git clone https://github.com/Suddl3/hx-edit-unbound.git
cd hx-edit-unbound
.\setup.ps1
.\start.ps1
```

`setup.ps1` runs once (about a minute): it checks what you have, fetches the converter, makes the Python environment, offers the sharper gear pictures (about 210 MB) and asks for your TONE3000 key. Run it again any time; it skips what is done. From then on, `.\start.ps1` starts HX Edit Unbound. Close any other HX Edit first.

If Windows says scripts are disabled, run them this way instead: `powershell -ExecutionPolicy Bypass -File .\setup.ps1` (and the same for `start.ps1`).

If the editor stops at its first start with "...NamLibrary.cs returned a non zero exit status 1", your antivirus (Bitdefender, for one) has most likely quarantined `src\NamLibrary.exe`, the NAM library sidebar. It comes with the clone, and the editor compiles it again from `src\NamLibrary.cs` at a start where the two do not match (after an update that changes the source, or when the file is missing). Restore the file from the antivirus's quarantine, add an exception for the clone's `src` folder (or for `NamLibrary.exe`), and start the editor again.

More: [Setup in detail](docs/FLOOR-SETUP.md), including updating an existing clone and the TONE3000 key.

## Four layouts

Pick one from the menu at the top left; the editor opens in the one you used last.

![The Workbench, labeled: 1 layouts, 2 presets, 3 snapshots, 4 undo and redo, 5 Editor or Focus Mode, 6 tools, 7 the signal chain, 8 the selected block, 9 its controls](docs/screenshots/workbench-labeled.png)
<p align="center"><em>The Workbench, labeled: tools on the left, the chain across the top, the selected block and its controls below.</em></p>

<p align="center"><img src="docs/screenshots/layout-switcher.png" alt="The layout menu" width="560"></p>
<p align="center"><em>The layout menu, top left: four ways to see the same preset.</em></p>

| | |
|---|---|
| **Workbench** (the default): a rail of tools, the chain large, the selected block's controls underneath. | ![Workbench](docs/screenshots/layout-workbench.png) |
| **Classic+**: HX Edit's own arrangement in the new look, with the preset list on the left and the model list beside the controls. | ![Classic+](docs/screenshots/layout-classic-plus.png) |
| **Rig on stage**: your gear standing in a scene, as Focus Mode shows it, with the controls docked below (here in space). | ![Rig on stage](docs/screenshots/layout-stage.jpg) |
| **Classic**: HX Edit exactly as Line 6 made it, with HX Unbound's menu and the TONE3000 button. | ![Classic](docs/screenshots/layout-classic.png) |

![Rig on stage in the desert scene](docs/screenshots/stage-desert.jpg)
<p align="center"><em>Rig on stage with a full preset, in the Desert Dusk scene.</em></p>

Everything changes the real preset as HX Edit's own controls do, and Undo works the same way.

## What it adds

### Picking models and captures

**Change model** opens one list of every model, with your **NAM captures** as their own category. A click lines a model up on the card ("Replace with …"), a double-click or Enter puts it on the block; after "+", one click adds it. Inputs and outputs have their own chooser.

![The block picker](docs/screenshots/picker.png)
<p align="center"><em>The block picker with your NAM captures as their own category, sorted by kind.</em></p>

### Real gear names

Off by default. In the HX Unbound menu, **Real gear names** shows amps and effects by the gear they model ("A30 Fawn Brt" becomes "Vox AC30 Fawn B"), with the same list HX Unbound Floor firmware can use on the unit (`src/real_names.csv`). It applies the next time you start the editor and changes only the names the editor shows: presets are not touched. Your own `custom-names.csv` (columns `internal`, `real_name`) still wins for the models it lists.

### Your NAM captures, with pictures

The **Library** holds every capture you have, on the Floor or only on this PC: a gear picture for each, sorted into amps, amp + cab, pedals and more, marked guitar or bass. Put one on the Floor, preview it on the selected NAM block, import `.nam` files, or see what is in each of the Floor's 128 slots. On firmware with the Floor's capture store, **Put on Floor** puts a capture in the store as the version you choose, and the editor offers to move NAM Lite captures that are still in IR slots into it.

![The NAM library](docs/screenshots/library.png)
<p align="center"><em>The NAM library: every capture with its gear picture, which slot it is in, and what it is.</em></p>

### TONE3000

Browse [TONE3000](https://www.tone3000.com) inside the editor. Click a tone to hear it on a NAM block of the preset ("Plays on" shows which one; click another to move it), then **Load on Floor** or **Keep on this PC**. Nothing changes for good until you say so: the block gets its own capture back when the preview ends. Pop it out into its own window and keep editing while it plays.

![TONE3000](docs/screenshots/tone3000.png)
<p align="center"><em>TONE3000 inside the editor: a tone playing on the Deluxe Reverb block, with Load on Floor one click away.</em></p>

A preview borrows **User IR slot 128**: do not keep an IR of your own there.

### Focus Mode

**Focus** shows the selected block large, standing in its scene, with its own knobs and switches; **Editor** goes back. It is modelled on the Floor's own Focus View (savedadodo's work in HX Unbound Floor), and a small frame shows what the Floor draws for the same block. **Floor look** sets the scenes and pictures.

![Focus Mode](docs/screenshots/focus-mode.jpg)
<p align="center"><em>Focus Mode: one block, large, in its scene (here Neon Rain), with its own knobs.</em></p>

### Level presets

**Levels** brings presets and snapshots to one output level. It plays two seconds of your own recorded playing through each snapshot over USB (nothing comes out of your amp), measures them and suggests a change to the output level only. Nothing changes until you Apply, and Undo takes it back.

Levels leaves alone any preset it cannot measure silently or change safely: one whose lane B has an output of its own, or whose output Level is on an expression pedal, MIDI or another controller (Snapshots is fine). Measurements belong to the setlist they were made in, and Cancel stops Apply or Undo before the next preset.

![Level presets](docs/screenshots/levels.png)
<p align="center"><em>Level presets after a scan: each snapshot measured, with the change it suggests.</em></p>

### And more

The **DSP meter** shows how full each DSP is, as the Floor reports it, and a NAM block is only added where there is room. HX Edit's window is titled **HX Edit Unbound** with its own icon, so it is easy to tell apart from a stock HX Edit. In Classic, some of HX Edit's own controls work a little differently: see [how Classic differs from stock HX Edit](docs/FLOOR-WORKFLOW.md#how-classic-differs-from-stock-hx-edit). The full list is in [what's new](docs/CHANGES.md).

## Firmware

| Needs HX Unbound Floor firmware | Should work on stock firmware (not tested) |
|---|---|
| Anything with a NAM block: the NAM library and its slots, TONE3000 previews and loads, NAM captures in the picker, the capture pictures on the Floor | The four layouts, editing stock blocks, Focus Mode, Level presets, the DSP meter |

On a stock Floor, do not add a NAM block: the stock firmware has none. Your captures, recordings and settings stay on this PC in `%LOCALAPPDATA%\HX Edit NAM`. Nothing here changes the Floor's firmware; for that, see [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor).

**The capture store.** Putting captures in the Floor's own capture store, and moving NAM Lite captures into it, needs a build of HX Unbound Floor with **the NAM store**. The builder puts it in unless you tick **Keep my captures in User IR slots**. Each capture plays from the store in the blocks the build has: NAM A2 Lite in every build, NAM Pedal, NAM Lite 16 and NAM Lite 14 in the builds with those blocks, NAM Full in the builds with NAM Full. The editor reads what the Floor says about itself when it starts and keeps using User IR slots where there is no store, so there is nothing to set. On a build with the store, captures go on the Floor through HX Edit Unbound: a NAM block there plays from the store, which stock HX Edit's IR import does not write, so a capture imported as an IR with stock HX Edit is not playable in a NAM block. How Put on Floor and Remove from Floor choose, how the move works and when to clear the old IR slots: [the Floor's capture store](docs/FLOOR-WORKFLOW.md#the-floors-capture-store-nam-full-and-nam-lite).

## Documents

- [Setup in detail](docs/FLOOR-SETUP.md)
- [What's new](docs/CHANGES.md)
- [Workflow and test status](docs/FLOOR-WORKFLOW.md): what each action does and what has run on a Floor.
- [Product vision and roadmap](docs/PRODUCT-VISION.md)
- [Firmware/editor compatibility](https://github.com/Suddl3/hx-unbound-floor/blob/main/EDITOR.md)

## Credits

- **nocaseguy** ([hx-stomp-nam-lite](https://github.com/nocaseguy/hx-stomp-nam-lite)): his work putting Neural Amp Modeler (NAM A2 Lite) into stock Line 6 firmware, so NAM captures run on the HX Stomp, HX Stomp XL and HX Effects' own DSP, is what started HX Unbound and this editor.
- **savedadodo** (HX Unbound Floor): the firmware, the Floor's Focus View that Focus Mode and Rig on stage are modelled on, and the reviews of this editor.
- **Andrei Eronin** ([andreidevs/hx-edit-nam](https://github.com/andreidevs/hx-edit-nam)): HX Edit Unbound began as a fork of his project, which first brought TONE3000 and NAM captures into HX Edit. His commits are kept in this repository's history; his README is preserved in [README_UPSTREAM.md](docs/README_UPSTREAM.md). The converter comes from his [helix-lt-nam](https://github.com/andreidevs/helix-lt-nam).
- [Neural Amp Modeler](https://github.com/sdatkinson/neural-amp-modeler) by Steven Atkinson. Level presets can use NAM's standard reamp file as a test signal when you already have it; it is not distributed here.
- Thanks to the HX Unbound community on Discord for testing and reports, among them Pesketron.

The gear pictures and scenes are **AI-generated**, made for this project. You can use the gear pictures in your own project: see [Using the gear pictures](docs/GEAR-PICTURES.md).

The TONE3000 name and wordmark belong to TONE3000 and are used only to identify and open their service. HX Edit, Helix and Line 6 are trademarks of Yamaha Guitar Group; this project is not affiliated with them. Stock HX Edit, firmware, personal captures and credentials are not distributed here.
