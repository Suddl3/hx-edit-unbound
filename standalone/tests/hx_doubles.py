"""A made-up HX Edit: its folder, and the version it is taken for. Nothing in it is Line 6's."""
import hashlib

from hxhost import folders

EXE, NEWER = b'a made-up HX Edit.exe', b'a made-up newer HX Edit.exe'
VERSIONS = {hashlib.sha256(EXE).hexdigest(): (3, 82), hashlib.sha256(NEWER).hexdigest(): (3, 90)}
RES = {**{name: name.encode() for name in ('Helix.sym', 'HelixModelDefs.bin', 'HX_ModelCatalog.bin', 'HelixControls.json', 'HX_ModelCatalog.json')},
       'icons_models/A.png': b'a', 'icons_models/CHAIN_B.png': b'b', 'icons_category/C.png': b'c', "HX Edit Pilot's Guide.pdf": b'guide'}
INSTALLED = {'HX Edit.exe': EXE, 'license.txt': b'x', 'res/editor.xml': b'x', 'res/fonts/a.ttf': b'x', **{'res/' + name: data for name, data in RES.items()}}


def known(monkeypatch):
    monkeypatch.setattr(folders, 'known_versions', lambda: VERSIONS)


def install(folder, exe=EXE, without=()):
    for name, data in {**INSTALLED, 'HX Edit.exe': exe}.items():
        if name not in without:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
    return folder


def as_installer(exe=EXE, without=()):
    return {'HX Edit/' + name: data for name, data in {**INSTALLED, 'HX Edit.exe': exe}.items() if name not in without}
