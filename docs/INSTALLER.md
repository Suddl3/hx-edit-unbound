# The Windows installer

One setup file, `HX-Edit-Unbound-Setup-<version>.exe`, is the first install and every update. It needs the official HX Edit 3.82 on the PC and nothing else: no Git, Python or administrator. A git clone with `setup.ps1` works as before and is not changed by any of this.

## What a player sees

1. The setup file has one page to press Install on. It installs for this user, with a Start menu entry and a desktop shortcut (optional).
2. The first start opens one window (`src/first_start.py`): whether HX Edit 3.82 is there, the sharper gear pictures (about 210 MB, optional) and the TONE3000 Publishable Key (optional).
3. When a newer release is out, the Workbench shows one line with **Update**, **What's new** and **Later**. Update downloads the setup file, checks it, asks HX Edit to close (it asks about an unsaved preset itself), installs and starts again. Nothing is downloaded or installed without that press. `"updateCheck": false` in settings.json turns the check off; **Check for updates** in the Workbench's menu still asks.
4. **Go back to the previous version** in the Start menu switches between the last two versions.

The update line is on the Workbench, so it shows once a Floor is connected and not in Classic.

Captures and settings stay in `%LOCALAPPDATA%\HX Edit NAM`, also after an uninstall. The Floor's firmware is never touched.

## On the PC

`%LOCALAPPDATA%\Programs\HX Edit Unbound` holds the starter program, `current.txt`, `previous.txt` and a folder per version under `versions\` (`src/app_install.py` has the layout). `current.txt` is written last, so an install that stops half-way leaves the version before it in use. Versions older than the previous one are deleted at a start.

## The check

The editor asks GitHub's API for the newest release at each start and sends nothing about the player. A setup file is offered only when it is on this repository's own release, for a newer version, and GitHub lists its size and SHA-256; the download must match both, and is checked again before it runs (`src/app_update.py`). Drafts and pre-releases are not offered.

## Building it

On Windows, with `requirements-dev.txt` installed and `helix-lt-nam` and `hx-unbound-floor` checked out beside the repository (or named with `--converter` and `--floor-tools`):

```powershell
python src/build-windows.py 0.12.0
```

The file is written to `src\build\installer\`. Package versions, the converter, the Floor tools and the link bridge come from `setup.ps1`, so a release changes them there only. Python and Inno Setup are downloaded once and checked by SHA-256. Attach the file to the release under the name it has: the updater looks for that name.

The setup and the first-start window share the Workbench's colours, its font (Bahnschrift, part of Windows) and one backdrop, `src/unbound-backdrop.png`, drawn by `installer/backdrop.html`. After a change to that page, make the picture again from the repository's folder:

```powershell
& "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" --headless=new --hide-scrollbars --force-device-scale-factor=2 --window-size=596,432 "--screenshot=$PWD\src\unbound-backdrop.png" "file:///$PWD/installer/backdrop.html"
```

Nothing of Line 6's is in the setup file. The TONE3000 window has this project's icon there, not HX Edit's.

## Not done yet

- The setup file is not signed, so Windows SmartScreen warns about it, and antivirus programs may too.
- GitHub does not build it yet; it is built by hand.
- It has been run on one PC with a Floor, and without a Floor on a clean Windows 11 (Windows Sandbox). Not on Windows 10.
