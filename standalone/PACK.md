# The program that can be installed

    python pack/build_package.py --out FOLDER [--electron app\node_modules\electron\dist]
    node pack/check_package.js FOLDER\HX-Unbound-<version>-win64.zip --presets PRESETS --work SCRATCH [--minutes N]

Run the build with a Python that has the host's packages (`pack/contents.py` PACKAGES); its installation and those packages
are copied into the program. `--out` outside the repository. It makes `HX Unbound\` (run `HX Unbound.exe`) and the portable
zip of it: about 495 MB, 240 MB zipped. Installing is unzipping; there is no installer and nothing is signed.

**The way:** a real Python folder beside the unchanged sources, inside a renamed Electron. A freezer (PyInstaller, Nuitka)
was not taken: the host loads `src/` by name while running, those modules read files beside themselves and start
`sys.executable` with a script, and the training tools make a venv from it. All of that works as it is with a real Python.

    HX Unbound\HX Unbound.exe
      resources\app\      of src\ what this program loads, standalone\parts\, standalone\hxhost\, standalone\app\ (the repository's layout, so no path changes)
      resources\python\   CPython and the packages
      licenses\           THIRD-PARTY.md and the texts

**Of `src/`** only the files named in `pack/contents.py` (`SOURCES`) and the pictures of three folders go in. A file the program newly
loads must be added there: `tests/test_pack_sources.py` follows every import, file name and page script and says what is missing or no
longer loaded. A module that `standalone/parts/` has too is taken from there (its README), so the one of `src/` stays out. The pages can fetch only what `app/lib/pictures.js` names (`PAGE_FILES`).

**Converter and Floor tools** (`helix-lt-nam`, `hx-unbound-floor`) are not packed: the program downloads them when they are first needed and the player agrees
(CONTRACT.md 12). `--with-tools` packs them, for tests without a network: into `resources\helix-lt-nam\` and `resources\hx-unbound-floor\`, beside the app where the
editor looks first. Of each checkout (`--tools FOLDER`, default beside this repository) the commit that `setup.ps1` names goes in (`--floor-tools COMMIT`: another one
of hx-unbound-floor), without its tests, documents and web pages. The build stops when a checkout does not have it.

*Another commit of one:* change it in `setup.ps1` and in `TOOLS` of `hxhost/toolfetch.py`; a test holds the two against each other. It has to be public. Get
`https://codeload.github.com/OWNER/PROJECT/zip/COMMIT`, compare it with the commit in a checkout, and in `standalone/` this prints what `TOOLS` has to say of it:

    python -c "import sys; from hxhost.toolfetch import known; print(known(*sys.argv[1:4], open(sys.argv[4], 'rb').read()))" NAME OWNER/PROJECT COMMIT FILE.zip

**The mark:** `resources\packed.json` is written last (`pack/mark.py`): with or without the tools, and the files and bytes of each part. The check holds
the package against it before anything is started (`pack/packed.js`) and fails where it is missing (a build that stopped) or says something else than what is there.

**Notices:** `pack/notices.py` names every part that others made (licence, text, source), and `licenses\THIRD-PARTY.md` is made from it with
the versions of the packed files. The build stops when a packed file belongs to no entry, a package brings no licence text, or a part whose text
or source was looked up by hand (`LOOKED_UP`) has another version. A library, program, picture, sound or font inside a folder needs an entry of
its own. `pack/texts/` has the texts the parts do not bring; `TAKEN` says where each is from. What is built into a DLL or a Python package's
compiled module is not seen: look at the part's own licence file when it changes. The two tools are named there as downloaded, with commit, licence and
source; packed `--with-tools`, each has its entry and its folder says the same in `PACKED.md`, and the build warns when the commit is not public.

**HX Edit:** its models and pictures are read from the user's HX Edit folder or installer and copied to the data folder, never packed; the build fails if a file of
that folder is in the package byte for byte, or if a file names a folder of the building PC. Without HX Edit the window
asks for its installer once: it opens Line 6's page of it, and offers the file once it is in Downloads (CONTRACT.md 11). When Line 6 moves that page or changes the file:
`ADDRESSES` in `app/lib/first.js`, `INSTALLER_3_82` and `INSTALLER_FILE` in `hxhost/folders.py`.

**Shortcuts:** File > Create Shortcuts... puts a link to the program in the start menu, on the desktop or both, only when asked.

**Version:** `app/package.json`, only there. The About window (F1) shows it.

**Data:** the window's in `%APPDATA%\HX Unbound`, the host's in `%LOCALAPPDATA%\HX Unbound Standalone` (also used by
`start.ps1`), the downloaded tools in `tools` of that one. "Portable" means the program folder, not these.

## Linux and Mac

    python pack/build_package.py --out FOLDER
    node pack/check_package.js FOLDER/HX-Unbound-<version>-linux-x64.tar.gz --presets PRESETS --work SCRATCH

Each is built on its own system, with a Python of python-build-standalone and `pack/requirements.txt` in it (`pack/unix.py` has what
differs, `pack/notices_unix.py` the parts of others). For `--with-tools`, `python pack/fetch_tools.py TOOLS` makes both checkouts for `--tools TOOLS`. `.github/workflows/standalone.yml` does it on all three, when started by hand. From the sources: `sh start.sh`.

| | Linux x64 | Mac, Apple Silicon |
|---|---|---|
| Made | `HX-Unbound-<version>-linux-x64.tar.gz`, about 480 MB unpacked | `HX-Unbound-<version>-macos-arm64.zip` with `HX Unbound.app` |
| Start | `HX Unbound/hx-unbound` | the app; it is signed by nobody, so the first start is by right click > Open, or System Settings > Privacy & Security |
| Data | `$XDG_DATA_HOME` or `~/.local/share`, in `HX Unbound Standalone` | `~/Library/Application Support/HX Unbound Standalone` |
| HX Edit's files | from its installer for Windows, or from an HX Edit 3.82 in Wine's usual folder | from its installer for Windows |
| Shortcuts | File > Create Shortcuts...: a desktop entry | the Dock's own |
| Keys | as on Windows | Command for Ctrl, Option for Alt |
| Sound on the PC | only for hearing the versions of a capture, with `paplay`, `pw-play` or `aplay`; Levels does not measure and records no guitar | the same, with the system's `afplay`; Levels does not measure here either |

- **State:** Linux is tested on Ubuntu 24.04 (WSL): the package with the made-up Floor, and the host's own link with a real Floor (reading,
  snapshots, undo; the system's sound driver stays in place). Not tried: the window with a real Floor there, a Linux desktop, sound.
  The Mac's app is built and tested on GitHub's Macs with the made-up Floor. Nobody has used it with a real one.
- **Libraries of the system on Linux:** Electron's usual ones, among them `libnss3` and `libasound2` (`libasound2t64` on newer Ubuntu), which most desktops have.
  `hx-unbound` asks `ldd` before the start and names what is missing, in a message box too; without `ldd` it just starts.
- **Certificates for https:** the system's own (`certificates` in `hxhost/platforms.py`), or `SSL_CERT_FILE`.
- **The mark of an app** is written between the two times it is signed: signing changes its programs, and the app's own signature covers the mark.
- **The Floor on Linux:** a rule of the system (`pack/linux/70-hx-unbound.rules`, for systemd's `uaccess`) must let the user open it. The program shows the
  one command that installs it when it finds a Floor and may not use it (once in each run), and at Help > Access to the Floor...: `sudo sh '<folder>/allow-floor.sh'` (`--remove` takes it away, and the rights of the next point).
- **The window's sandbox on Linux:** where the system lets no program make one of its own (Ubuntu since 23.10), `chrome-sandbox` must belong to root with the
  setuid bit: the same command does that. After `--remove` the window does not start there. `hx-unbound` looks first and says so. The program never runs without a sandbox by itself.
- **Downloads on a Mac:** the system may ask whether the program may look into that folder. After a no nothing is offered there; the dialog works. Not tried.
- **Not known, not taken:** without Windows nobody says who signed an installer, so only the one whose SHA-256 is in `folders.known_installers()` is.

## Check for updates

Help > Check for Updates..., and only that (never by itself), asks GitHub for the releases of the Floor firmware project and shows the
newest one, a preview of a release too, beside what the Floor says it has, with a button that opens its page in the browser. The actions `updates` (value: the
version of `app/package.json`) and `releaseNotes` come from the window only; `hxhost/releases.py` asks, `hxhost/area_updates.py` has the words. Help >
Release Notes opens the project's page of releases. Nothing is downloaded or installed, and nothing about the user, the PC or the Floor is sent.

- No firmware says which release it is: its answer (0x4f) has blocks and functions, and `ver`, which counts something else. So with HX Unbound
  on the Floor the newest release is shown and that the Floor's is not known. `releases.release_of` is where a firmware that says it is read.
- The program itself is published nowhere: it says its own version only. `releases.PROGRAM` takes the address of its releases
  (`https://github.com/OWNER/PROJECT/releases`), and a newer one is then told too.

## Limits

- Unsigned: Windows warns on the first start of a downloaded copy. The exe has our icon (`pack/icon.py` draws it); its file
  properties are Electron's.
- The training tools' venv points into the program folder: after moving the folder the program offers to download them again.
  The download needs Git for Windows on the PC; the program says so without it. No Python of the PC is ever used for it.
- Until the tools are downloaded no .nam goes to the Floor and no picture or look; editing presets needs neither. The check prints which of the two are not packed.
- The full-size art pack goes in with `--art FOLDER` (the `art` folder setup.ps1 fills); without it the smaller pictures are shown.
- `--minutes` records memory: the host's also holds the made-up Floor, which keeps what it was asked (`fakefloor/`), so
  whether the program's own part grows is not shown by it. Window memory: working sets (shared pages counted in each
  process) and private bytes by process.
