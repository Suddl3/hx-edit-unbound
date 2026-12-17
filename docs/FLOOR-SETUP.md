# Setup

Updated December 14, 2026.

## What you need

On Windows:

| | |
|---|---|
| Computer | Windows 10 or 11, 64-bit |
| HX Edit | The official **HX Edit 3.82** with its Line 6 driver, installed in its usual folder (`C:\Program Files (x86)\Line6\HX Edit`) |
| Python | 3.10 or newer, 64-bit ([python.org](https://www.python.org/downloads/windows/); tick "Add python.exe to PATH" or keep the `py` launcher) |
| Git | [git-scm.com](https://git-scm.com/download/win) |
| WebView2 Runtime | Already part of Windows 11; on Windows 10 it comes with Microsoft Edge |
| Helix Floor | [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor) firmware for anything with NAM; see [Firmware](../README.md#firmware) |
| Optional | A [TONE3000](https://www.tone3000.com) account and its **Publishable Key** (TONE3000 → Settings → API Keys) for the TONE3000 browser |

On a Mac (newer; see [what is not on macOS yet](../README.md#firmware)):

| | |
|---|---|
| Computer | A Mac with Apple Silicon |
| HX Edit | The official **HX Edit 3.82** for Mac, in `/Applications/Line6/HX Edit.app` (another place, or its installer: set `HX_EDIT_SOURCE`) |
| Command Line Tools | `xcode-select --install` (clang, codesign and Git) |
| Python | 3.10 or newer, to run the build ([python.org](https://www.python.org/downloads/macos/) or Homebrew); the app carries its own Python |
| uv | [docs.astral.sh/uv](https://docs.astral.sh/uv/), or `brew install uv` |
| Helix Floor and TONE3000 | As on Windows |

HX Edit itself is never copied into this repository or changed: on Windows every launch makes its own working copy from your installed HX Edit; on a Mac, setup builds an app with its own copy.

## Install

In a folder of your choice:

```powershell
git clone https://github.com/Suddl3/hx-edit-unbound.git
cd hx-edit-unbound
.\setup.ps1
```

`setup.ps1` checks Windows, HX Edit 3.82, Python and Git, and says plainly what is missing. Then it:

1. puts the converter ([andreidevs/helix-lt-nam](https://github.com/andreidevs/helix-lt-nam) at a fixed commit) next to the editor folder;
2. makes the Python environment (`.venv`) with the packages the editor needs;
3. offers the art pack: the sharper gear pictures and scenes (about 210 MB, from [this release](https://github.com/Suddl3/hx-edit-unbound/releases/tag/gear-art-2026-11-22)), unzipped into `art\`;
4. asks once for your TONE3000 Publishable Key (it starts with `t3k_pub_`; never paste a Secret Key). Press Enter to skip.
5. puts the Floor tools ([Suddl3/hx-unbound-floor](https://github.com/Suddl3/hx-unbound-floor), at the commit this editor was tested with) next to the editor folder, for Send to Floor and Art packs. A checkout that is already newer is left as it is.
6. downloads the link bridge file for the [live look](#live-look-preview) (`link-bridge\WinUSB.dll`, about 80 KB, from [this release](https://github.com/Suddl3/hx-edit-unbound/releases/tag/link-bridge-2026-12-07)) and keeps it only if its SHA-256 is the one this editor names. Nothing uses it until you turn the live look on.

Run it again any time: it skips what is done. Options: `-Art yes|no`, `-Key <key>|skip`, `-LinkBridge yes|no`.

If Windows says running scripts is disabled: `powershell -ExecutionPolicy Bypass -File .\setup.ps1`.

### On a Mac

```bash
git clone https://github.com/Suddl3/hx-edit-unbound.git
cd hx-edit-unbound
./setup.sh
```

`setup.sh` checks Apple Silicon, the Command Line Tools, HX Edit 3.82, Python, Git and uv, and says plainly what is missing. Then it builds `src/build/HX Edit NAM.app` from your own HX Edit (a few minutes the first time: it fetches the converter and the app's own Python), signs it for this Mac only, and asks once for your TONE3000 Publishable Key (saved readable by you only; press Enter to skip). `./setup.sh --check` only checks; `--key <key>|skip` answers the key question. The art pack is not offered on a Mac yet: the editor uses the pictures kept in git.

Start it with `./start.sh` (quit any other HX Edit first). Its window is titled HX Edit Unbound.

### Gatekeeper and quarantine (Mac)

The app is built on your Mac and signed for it alone, so macOS normally opens it without asking. If it does not:

- **You downloaded the repository as a ZIP** instead of `git clone`: macOS marks every file in it as downloaded. Clear the mark once, in the editor folder, then run setup again: `xattr -dr com.apple.quarantine .`
- **The app cannot be opened** (macOS may name it "HX Edit NAM", its file, or "HX Edit Unbound"; or says "Apple could not verify it"): open System Settings → Privacy & Security, scroll to Security and click **Open Anyway** for it, then start it again.
- **Microphone**: Level presets records the Floor's sound over USB to measure it, so the first time it records, macOS asks whether the app may use the microphone. Allow it for Level presets; nothing else records. You can change it later in System Settings → Privacy & Security → Microphone.

Never turn Gatekeeper off for this: the steps above only concern this app.

## Start

Close any other HX Edit, then (on a Mac, `./start.sh`):

```powershell
.\start.ps1
```

The first launch opens the Workbench. The first time you open the Library, every occupied User IR slot on the Floor is read back once (about half a second each); later launches skip slots whose name has not changed. A capture that is on the Floor but not yet in this PC's library shows as "IR slot n" until you import its `.nam` file.

TONE3000 opens at its sign-in page the first time: sign in with your own TONE3000 account.

## Update

Close HX Edit Unbound, then in the editor folder:

```powershell
git pull
.\setup.ps1
.\start.ps1
```

On a Mac: `git pull`, `./setup.sh` (it builds the app again), `./start.sh`.

Coming from an older clone (folder `hx-edit-nam`, or the `floor` / `floor-navigation` branches): `git remote set-url origin https://github.com/Suddl3/hx-edit-unbound.git`, `git fetch`, `git checkout main`, then the three lines above. Your library and settings in `%LOCALAPPDATA%\HX Edit NAM` are kept.

## Live look (preview)

With the live look on, a look you change in Focus Mode or the Workbench goes to your Floor while HX Edit stays open: no Apply now, no window. It is off unless you turn it on, and it has run on one Floor so far.

You need:
- HX Unbound Floor firmware built in the [firmware builder](https://suddl3.github.io/hx-unbound-floor/floor-web/) with **DSP meter and Focus View** and **Live look (preview)** ticked, and that build's **Developer file (.live.json)**;
- `setup.ps1` run once with this version, for the Floor tools and the link bridge file.

To turn it on, close HX Edit Unbound, then in the editor folder:

```powershell
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'src'); import nam_catalog; nam_catalog.save_setting('linkBridge', True)"
```

Then `.\start.ps1`. To turn it off again, close HX Edit Unbound and run the same line with `False` in place of `True`. There is no switch in the app yet.

What changes with it on:
- Each launch puts the link bridge file into that launch's own copy of HX Edit, so the Floor tools can share HX Edit's USB link. Your installed HX Edit is never changed.
- About 10 to 20 seconds after HX Edit connects, a look change goes to the Floor at once. Art packs says **On your Floor · saving**, then **Floor up to date**. The Floor's screen redraws by itself after each change. (To leave the redraw to the Floor, run the command above with `nam_catalog.save_setting('livePaint', 'off')`: a change then shows when you select another block, turn a knob or change preset.)
- A preset's own look waits for Save preset, as without the live look. A block's own look reaches the Floor too.
- Send to Floor, Apply now and Check the Floor again run with HX Edit open. A full send takes about twice as long that way, and its window offers **Close HX Edit for a faster send**.

On firmware built without Live look (preview), nothing goes through HX Edit's link: looks wait for Apply now or the close, as before. If the link bridge file is missing or isn't the expected build, HX Edit starts without it, as before, and `trace.log` in `%LOCALAPPDATA%\HX Edit NAM` says why (`winusb-proxy-skipped`).

## Good to know

- On a Mac, the folder is `~/Library/Application Support/HX Edit Unbound` (the library in `NAM Library`, the key in `tone3000-publishable-key`, the training tools in `train-venv`); `T3K_PUBLISHABLE_KEY` wins there too.
- **Send to Floor on a Mac** needs the firmware's developer file (the `.live.json` that came with your HX Unbound Floor build), as on Windows. macOS guards your Downloads folder for each app: if the file is there, allow HX Edit Unbound when macOS asks, or move the file somewhere else (for example into the app's folder above) and choose it again. While it sends, HX Edit closes and a small "Send to Floor" window shows the progress; it may open behind other windows (look for its icon in the Dock). Sending all the pictures takes about 45 minutes; keep the Floor on and connected, then turn it off and on once.
- **User IR 128 is the preview slot.** A preview puts the tone there and takes it away again. Do not keep an IR of your own there.
- Your captures, recordings and settings live in `%LOCALAPPDATA%\HX Edit NAM` (the library in `NAM Library`, with `catalog.json`). Copy that folder to move your library to another PC.
- A Floor slot used by the open preset cannot be cleared until you leave the preset (Clear is greyed out, "Used by: This preset").
- Without the art pack the editor uses the smaller pictures kept in git (up to 256 px). Folders named in `settings.json` (`"focusArt": {"models", "captures", "scenes"}`) come before `art\`.
- The TONE3000 key is saved in `%LOCALAPPDATA%\HX Edit NAM\tone3000-publishable-key`. The `T3K_PUBLISHABLE_KEY` environment variable, if set, wins.
- **NAM Lite captures still in IR slots** on a Floor whose capture store holds Lite captures are silent until they are moved into the store: the Workbench says so, and Review / Move does it. Keep the IR-slot copies until you are sure you will stay on a build with the Lite store. See [the Floor's capture store](FLOOR-WORKFLOW.md#the-floors-capture-store-nam-full-and-nam-lite).
- Stock HX Edit's export/backup has omitted NAM data before. Keep your own copies of NAM presets.
- **Lighter versions and Hear need the training tools**, downloaded the first time you use them: the editor asks first. They are PyTorch (CPU) and Neural Amp Modeler in `%LOCALAPPDATA%\HX Edit NAM	rain-venv` (about 1.4 GB, pinned in `requirements-train.txt`) and helix-lt-nam's helper scripts in `helix-lt-nam-fit` next to the converter. **Remove the training tools** in the Make a lighter version window frees the space. Set `HX_EDIT_NO_OPTIMIZE=1` to hide both features.

## Without the scripts

`start.ps1` runs: `.venv\Scripts\pythonw.exe src\start-hx-edit-nam.pyw --unbound` (`--unbound` = `--floor-reference --navigation --nam-category`). The older command lines still work. The converter must sit next to the editor folder as `helix-lt-nam`.

## Versions

| Component | This release |
|---|---|
| Floor firmware | HX Unbound Floor's NAM A2 Lite block (HD2_AmpNAMLite, id 380) on Helix Floor 3.80.0 |
| Floor capture store (optional) | A HX Unbound Floor build with the NAM store (**NAM store (preview)** in its builder, or NAM Full, which includes it). Without it, captures stay in User IR slots |
| Desktop | Windows HX Edit 3.82 (`HX Edit.exe` SHA-256 `f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66`) |
| Desktop (Mac) | macOS HX Edit 3.82 (`HX Edit.app/Contents/MacOS/HX Edit` SHA-256 `92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119`); run on macOS 27 |
| Converter | andreidevs/helix-lt-nam at `c94834768546393420692794fdbb27c9cc31d718` (tools only; never flash LT firmware onto a Floor) |
| Floor tools | Suddl3/hx-unbound-floor at `setup.ps1`'s `$FloorToolsCommit` or newer |
| Link bridge file | `WinUSB.dll` from the release `link-bridge-2026-12-07`, SHA-256 `59a385dbc4f2f3b4378a1bc0bdf1ab1265ded81f8343382a23c02fca341785df` (`src\link_proxy.py` `PINNED`) |
| Python packages | frida 17.5.2, msgpack 1.2.4, numpy, sounddevice 0.5.6, soundfile 0.14.0 |
| Mac app | Python 3.13.7 (via uv) with frida 17.5.2, msgpack 1.2.4, pyusb 1.3.1; Frida Gadget 17.5.2 |
| Training tools (first use) | `requirements-train.txt` (torch 2.15.0 CPU, neural-amp-modeler 0.13.0; on a Mac `requirements-train-macos.txt`, the same pins); helper scripts andreidevs/helix-lt-nam at `9688e64debf3d667a98ad6cb438346255fc4b0fe` |
