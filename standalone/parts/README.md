# Modules of this program's own

This folder comes before `src/` on Python's path (`hxhost/editor.py`, `on_path`). `src/` is HX Edit Unbound's too and stays as it is; a module
that is here under the same name takes its place in this program, and modules of `src/` that import it by name get this one.
`pack/contents.py` packs every `.py` of this folder, and of `src/` only what has no namesake here.

A file with the name of a module of `src/` holds the functions of that module that go on being used, moved unchanged, and takes the rest from
the new modules. Those were written from a description alone, by writers who had not seen what they replace. Each table row names the
description and the list of sources its writer opened.

| New module | Used by | Takes the place of | Description | Sources |
|---|---|---|---|---|
| `capturelibrary.py` | `nam_library.py` | the core of `Library`: its files, catalog, adding, changing, removing, exporting; `data_gear` | capture-library | capture-library |
| `captureconvert.py` | `nam_convert.py`, `nam_inventory.py` | `convert_batch`, `is_nam_profile`, `is_pedal_profile` | capture-conversion | capture-conversion |
| `namcatalog.py`, `hxfiles.py` | `nam_catalog.py` | `patch_catalog` | nam-blocks-in-catalog | catalog |
| `modelnames.py`, `hxfiles.py` | `nam_catalog.py` | `read_names`, `read_custom_names`, `rename_stock_models` | model-names | catalog |
| `sharedsettings.py` | `nam_catalog.py` | `load_settings`, `save_setting`, the writing of settings.json | shared-settings | usb-and-settings |
| `../hxhost/floorusb.py` | `../hxhost/main.py`, `../live/` | `../hxhost/usb_link.py` | usb-link | usb-and-settings |
| `tonesite.py` | `hxhost/area_tone.py` | `tone3000.py` | tone3000-site | tone3000-site |
| `versionjob.py` | `hxhost/versions.py`, `pairjob.py`, `nam_level.py`, `nam_tools.py` | `nam_light.py`; `OptimizeJob` of `nam_optimize.py`; `measuring_python` of `nam_level.py`; how `ToolsJob` of `nam_tools.py` runs and stops a program | version-making, version-making-2 | version-making |
| `versionmaker.py` | `hxhost/versions.py` | the making of a version in `hxhost/versions.py` | version-making-2 | version-making |
| `pairjob.py` | `hxhost/versions.py` | `RenderJob` of `nam_ab.py` | version-making-2 | version-making |

The descriptions (`<name>.md`) and the lists (`SOURCES.md`, in the folder named) are kept outside this repository, with the project's
notes: `clean_rewrite/`.

What was changed in functions that were moved:
- `nam_library.py`: `Library` is a subclass of `CaptureLibrary`. A method that changes the catalog does so inside `_changing()` (the core's
  lock, then its entries); what is known of this run only has a lock of its own, `_memory`. `catalog_problem` goes by the core's reading.
  Left out: the page of the old library window, its saved view, versions and slots written by HX Edit's own import.
  Repaired: an odd or damaged file does not hide the library; a version made again is put in place in one step, and one that fails leaves the
  old one; a file that cannot be deleted or was left half written goes at the next opening; a send whose file is gone is refused.
- `nam_catalog.py`: `ROOT` is `src/`, where the lists and pictures are. `save_gear_choice` writes through `save_setting`.
- `nam_inventory.py`: no USB link of its own; `device_path` finds nothing.
- `nam_ab.py`, `nam_level.py`: the renderer and the measurer are those of `src/`. `measuring_python` asks `versionjob.python_with`.
- `nam_tools.py`: `ROOT` is the folder above `src/`. `ToolsJob` runs its programs through `versionjob.ProcessTree`: Cancel ends all that
  they started too.
