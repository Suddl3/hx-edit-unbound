"""FocusView.exe: the window of Focus View and the Workbench inside HX Edit."""
import os
from pathlib import Path
import subprocess

from tone_browser import ROOT, SDK_ASSETS, SDK_VERSION, place_sdk


def prepare_focus():
    """FocusView.exe, built beside the TONE3000 pane with the same WebView2 SDK (compiled once per source)."""
    source = ROOT / 'focus_view.cs'
    build = ROOT / 'build' / f'tone-browser-{SDK_VERSION}'
    exe = build / 'FocusView.exe'
    if exe.is_file() and (not source.is_file() or exe.stat().st_mtime_ns >= source.stat().st_mtime_ns):
        return exe
    place_sdk(build)                      # (shared with the TONE3000 window: only what is missing or differs)
    compiler = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'Framework' / 'v4.0.30319' / 'csc.exe'
    references = ['System.Windows.Forms.dll', 'System.Drawing.dll', 'System.Web.Extensions.dll',
                  *(str(build / Path(name).name) for name in SDK_ASSETS[:2])]
    temporary = build / 'FocusView-new.exe'
    result = subprocess.run(
        [str(compiler), '/nologo', '/target:winexe', '/platform:x86', '/codepage:65001', f'/out:{temporary}',
         *(f'/reference:{assembly}' for assembly in references), str(source)],
        capture_output=True, text=True, errors='replace', timeout=45, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise OSError(f'Could not build the Focus Mode pane.\n\n{result.stdout.strip()}')
    temporary.replace(exe)
    return exe
