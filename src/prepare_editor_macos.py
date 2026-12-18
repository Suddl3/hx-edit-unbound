"""Prepare a private working copy of the original HX Edit 3.82 for macOS."""

from contextlib import contextmanager
from hashlib import file_digest
from pathlib import Path
import plistlib
import subprocess
import xml.etree.ElementTree as ET


EDITOR_BINARY = Path('Contents/MacOS/HX Edit')
EDITOR_HASH = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'
EDITOR_REQUIREMENT = ('anchor apple generic and certificate leaf[subject.OU] = "VL9JLAGDMF" '
                      'and identifier "com.line6.hxedit"')


# The NAM tab's ALL CAPTURES footer (slice 6-2): nam_view.js turns a click on `nall` into its libraryOpener, which opens
# the library page in the pane. Windows' navigation mode has no such footer (nav_resources.library_navigation_xml takes
# it out: its rich sidebar has the button); the Mac copy has no sidebar, so the footer is the way in. Its height, from
# the list's bottom edge to the frame's.
FOOTER_HEIGHT = 26
FOOTER = f'''
<pushbutton_widget height="{FOOTER_HEIGHT - 4}" id="nall" left="0" name="All Captures Button" top="0" width="1">
    <anchor_pos left="0" right="0" bottom="2" />
    <bg_color>0x00000000</bg_color>
    <icon_placement spacing="4">-1</icon_placement>
    <text>
        <label>ALL CAPTURES</label>
        <font name="Avenir Next Condensed Medium" size="10" />
        <text_color>0xFFBBBBBB</text_color>
    </text>
    <active_state><fg_color>0xFFD0D0D0</fg_color></active_state>
    <hilite_state><fg_color>0xFFD0D0D0</fg_color></hilite_state>
</pushbutton_widget>'''
FOOTER_LINE = f'''
<panel_widget height="1" id="1" left="0" name="footer separator" top="0" width="1">
    <anchor_pos left="0" right="0" bottom="{FOOTER_HEIGHT - 1}" />
    <bg_color>0xFF393939</bg_color>
</panel_widget>'''


def library_footer_xml(source):
    """librarian.xml with the ALL CAPTURES footer under the NAM list (after nam_catalog.patch_library). Once only."""
    root = ET.fromstring(source)
    frames = root.findall("./panel_widget[@id='livw']/panel_widget[@id='namv']/panel_widget[@id='nmgp']/panel_widget")
    if len(frames) != 1:
        raise ValueError('The ALL CAPTURES button needs exactly one patched NAM frame.')
    frame = frames[0]
    rows = frame.find("listbox_widget[@id='nlst']/anchor_pos")
    message = frame.find("text_widget[@id='nmsg']/anchor_pos")
    if rows is None or message is None:
        raise ValueError('The ALL CAPTURES button needs the patched NAM list and its message.')
    existing = [node for node in root.iter() if node.get('id') == 'nall']
    if existing:
        if len(existing) != 1 or existing[0] not in list(frame):
            raise ValueError('The NAM frame has another ALL CAPTURES button.')
        return source
    rows.set('bottom', str(FOOTER_HEIGHT))
    message.set('bottom', str(FOOTER_HEIGHT + 8))
    frame.append(ET.fromstring(FOOTER_LINE))
    frame.append(ET.fromstring(FOOTER))
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def patch_library_footer(resources):
    path = resources / 'librarian.xml'
    source = path.read_bytes()
    patched = library_footer_xml(source)
    if patched != source:
        path.write_bytes(patched)


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def digest(path):
    with path.open('rb') as handle:
        return file_digest(handle, 'sha256').hexdigest()


@contextmanager
def editor_source(source, work):
    if source.suffix.lower() == '.app' and source.is_dir():
        yield source
        return
    if source.suffix.lower() == '.dmg' and source.is_file():
        volume = work / 'volume'
        volume.mkdir()
        run('/usr/bin/hdiutil', 'attach', '-quiet', '-readonly', '-nobrowse', '-mountpoint', volume, source)
        try:
            with editor_source(volume / 'HX Edit.pkg', work) as app:
                yield app
        finally:
            run('/usr/bin/hdiutil', 'detach', '-quiet', volume)
        return
    if source.suffix.lower() == '.pkg' and source.is_file():
        expanded = work / 'expanded'
        run('/usr/sbin/pkgutil', '--expand-full', source, expanded)
        apps = list(expanded.rglob('HX Edit.app'))
        if len(apps) != 1:
            raise ValueError('The installer must contain one HX Edit.app.')
        yield apps[0]
        return
    raise ValueError('Choose HX Edit 3.82 for macOS as an app, PKG or DMG.')


def patch_floor_catalog(resources, floor):
    """The NAM blocks for this launch: the Floor's own, at its costs, recorded in the copy (as the .pyw's
    prepare_copy(floor=...), slice 4-1b); with no profile, the firmware question's (namLayers / namPedal), as before."""
    from nam_catalog import nam_layers, nam_pedal, patch_catalog
    if floor is None:
        patch_catalog(resources, nam_layers(), nam_pedal())
        return
    import floor_firmware
    patch_catalog(resources, False, floor.pedal, nam_load=floor.nam_load, pedal_load=floor.pedal_load,
                  lite16_load=floor.lite16_load if floor.lite16 else None,
                  lite14_load=floor.lite14_load if floor.lite14 else None)
    floor_firmware.record(resources, floor)


def prepare_editor(source, destination, work, *, model_names=None, hx_nam=None, floor=None):
    """floor: the Floor's profile the copy's NAM blocks follow (floor_firmware_macos.catalog_profile), or None."""
    from nam_catalog import patch_chain_art, patch_hx_catalog, patch_library, rename_stock_models

    with editor_source(source, work) as original:
        exe = original / EDITOR_BINARY
        if not exe.is_file() or digest(exe) != EDITOR_HASH:
            raise ValueError('The original executable does not match HX Edit 3.82 for macOS.')
        try:
            run('/usr/bin/codesign', '--verify', '--strict', '-R', '=' + EDITOR_REQUIREMENT, original)
        except subprocess.CalledProcessError as error:
            raise ValueError('The original HX Edit.app did not pass the Line 6 signature check.') from error
        run('/usr/bin/ditto', '--noqtn', original, destination)

    contents = destination / 'Contents'
    info = contents / 'Info.plist'
    plist = plistlib.loads(info.read_bytes())
    plist['CFBundleIdentifier'] = 'com.andreidevs.hxeditnam.editor'
    plist['CFBundleName'] = 'HX Edit Unbound'
    plist['CFBundleDisplayName'] = 'HX Edit Unbound'
    info.write_bytes(plistlib.dumps(plist))
    resources = contents / 'Resources'
    patch_floor_catalog(resources, floor)
    if hx_nam:
        patch_hx_catalog(resources, hx_nam)
    if model_names:
        rename_stock_models(resources, model_names)
    patch_library(resources, False)
    patch_library_footer(resources)
    # The signal-chain pictures (slice 4-15a): HX Edit registers every PNG of its Resources at start, so these are found
    # by name (chain_macos.js shows them while "3D pictures in the signal chain" is on), as on Windows.
    patch_chain_art(resources)
    run('/usr/bin/codesign', '--force', '--sign', '-', destination)
    return destination / EDITOR_BINARY
