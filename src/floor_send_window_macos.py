"""The send window on HX Edit's screen (the owner, 2026-12-12, after Floor run s84; Mac-only). The shared
floor_send_window.pyw sizes its window without a place (geometry('520x250')), so Tk on macOS opens it at the main
display's top-left, often not the screen HX Edit is on. floor_tools_macos' wrapper of floor_send.start_window starts
the window through this file instead: `--place X,Y,W,H` (HX Edit's window frame, global top-left points, the space
Tk's +x+y also uses) is taken off the arguments, a size given without a place is centred on that frame, and the .pyw
runs as __main__ with its own arguments, unchanged."""

import re
import runpy
import sys

SIZE_ONLY = re.compile(r'^(\d+)x(\d+)$')


def centred_place(frame, width, height):
    """(x, y) that centres a width x height window on frame (x, y, w, h); None without a frame."""
    if not frame:
        return None
    x, y, w, h = frame
    return x + (w - width) // 2, y + (h - height) // 2


def parse_place(text):
    """'X,Y,W,H' as four ints with a positive size, else None."""
    try:
        x, y, w, h = (int(part) for part in str(text).split(','))
    except ValueError:
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


def place_sizes(tkinter, frame):
    """Tk's geometry (and wm_geometry) add the place to a size given without one; anything else as it was."""
    original = tkinter.Tk.geometry

    def geometry(self, value=None):
        match = SIZE_ONLY.match(value) if isinstance(value, str) else None
        place = centred_place(frame, int(match.group(1)), int(match.group(2))) if match else None
        if place is not None:
            value = f'{value}+{place[0]}+{place[1]}'
        return original(self, value)
    tkinter.Tk.geometry = tkinter.Tk.wm_geometry = geometry


def main(argv=None, tkinter=None, run_path=runpy.run_path):
    argv = list(sys.argv[1:] if argv is None else argv)
    frame = None
    if len(argv) >= 2 and argv[0] == '--place':
        frame = parse_place(argv[1])
        argv = argv[2:]
    if not argv:
        return
    if frame is not None:
        try:
            if tkinter is None:
                import tkinter
            place_sizes(tkinter, frame)
        except Exception:
            pass                                 # (the window opens where Tk puts it)
    sys.argv = argv
    run_path(argv[0], run_name='__main__')


if __name__ == '__main__':
    main()
