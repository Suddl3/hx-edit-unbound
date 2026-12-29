# The Windows installer

One setup file, `HX-Edit-Unbound-Setup-<version>.exe`, is the first install and every update. It needs the official HX Edit 3.82 on the PC and nothing else: no Git, Python or administrator. A git clone with `setup.ps1` works as before and is not changed by any of this.

## What a player sees

1. The setup file has one page to press Install on. It installs for this user, with a Start menu entry and a desktop shortcut (optional).
2. The first start opens one window (`src/first_start.py`): whether HX Edit 3.82 is there, the sharper gear pictures (about 210 MB, optional) and the TONE3000 Publishable Key (optional).
3. When a newer release is out, the Workbench shows one line with **Update**, **What's new** and **Later**. Update downloads the setup file, checks it, asks HX Edit to close (it asks about an unsaved preset itself), installs and starts again. Nothing is downloaded or installed without that press. `"updateCheck": false` in settings.json turns the check off; **Check for updates** in the Workbench's menu still asks.
4. **Go back to the previous version** in the Start menu switches between the last two versions.

The update line is on the Workbench, so it shows once a Floor is connected. Classic has no page for it: HX Edit's own window says it once, in the DSP meter's place for a few seconds, and the button is in the Workbench. The firmware line below does the same.

Captures and settings stay in `%LOCALAPPDATA%\HX Edit NAM`, also after an uninstall. The Floor's firmware is never touched.

## On the PC

`%LOCALAPPDATA%\Programs\HX Edit Unbound` holds the starter program, `current.txt`, `previous.txt` and a folder per version under `versions\` (`src/app_install.py` has the layout). `current.txt` is written last, so an install that stops half-way leaves the version before it in use. Versions older than the previous one are deleted at a start.

## The check

The editor asks GitHub's API for the newest release at each start and sends nothing about the player. A setup file is offered only when it is on this repository's own release, for a newer version, and GitHub lists its size and SHA-256; the download must match both, and is checked again before it runs (`src/app_update.py`). Drafts and pre-releases are not offered.

## The Floor's firmware

The editor asks a connected Floor which firmware it runs at each start, and `src/floor_version.py` compares the answer with what this editor uses. The Workbench says so in one line, with a button that opens the [firmware builder](https://suddl3.github.io/hx-unbound-floor/floor-web/), when the Floor runs Line 6's firmware or an HX Unbound build older than this editor expects; **OK** puts the line away until that changes. **Floor firmware** in the Workbench's menu says it at any time.

The firmware's answer lists what it has, not a release number, so two builds with the same parts cannot be told apart. The editor does not build or install firmware: the builder page does the first, from the player's own Line 6 file, and Line 6 Updater the second.

## Building it

**GitHub does it.** Publishing a release `v<version>` builds the setup file from that tag, installs and uninstalls it once, and attaches it to the release (`.github/workflows/installer.yml`); editors offer the update once the file is there. A PR that changes what goes into it is built and tried too, and its file is kept with the run for two weeks.

By hand, on Windows with `requirements-dev.txt` installed (`helix-lt-nam` and `hx-unbound-floor` are taken from beside the repository, from `--converter` and `--floor-tools`, or else from GitHub):

```powershell
python src/build-windows.py 0.12.0
```

The file is written to `src\build\installer\`. Package versions, the converter, the Floor tools and the link bridge come from `setup.ps1`, so a release changes them there only. Python and Inno Setup are downloaded once and checked by SHA-256. The updater looks for the name the file has.

The setup and the first-start window share the Workbench's colours, its font (Bahnschrift, part of Windows) and one backdrop, `src/unbound-backdrop.png`, drawn by `installer/backdrop.html`. After a change to that page, make the picture again from the repository's folder:

```powershell
& "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" --headless=new --hide-scrollbars --force-device-scale-factor=2 --window-size=596,432 "--screenshot=$PWD\src\unbound-backdrop.png" "file:///$PWD/installer/backdrop.html"
```

Nothing of Line 6's is in the setup file. The TONE3000 window has this project's icon there, not HX Edit's.

## Not done yet

- Nothing in it is signed, so Windows SmartScreen warns about the setup file, and an antivirus may take away one of the windows' own programs. Bitdefender calls `NamLibrary.exe` `IL:Trojan.MSILZilla` (a tester, 2026-12-28), a false alarm: it is `src/NamLibrary.cs`, compiled, and compiling that file again gives the same program except for the build's time and random id. At its start an install looks for all three (`app_install.PARTS`) and says which is missing and what to do.
- With a Floor it has been run by us on one PC and by four testers (v0.12.0-test.4, 2026-12-28 and 29), one of them on Windows 10 at 200% scaling; without a Floor on a clean Windows 11 (Windows Sandbox). One tester's first two starts had no connection until the PC was restarted, cause not known.
