"""The send window on HX Edit's screen (the owner, 2026-12-12, after Floor run s84; Mac-only). The shared
floor_send_window.pyw sizes its window without a place (geometry('520x250')), so Tk on macOS opens it at the main
display's top-left, often not the screen HX Edit is on. floor_tools_macos' wrapper of floor_send.start_window starts
the window through this file instead: `--place X,Y,W,H` (HX Edit's window frame, global top-left points, the space
Tk's +x+y also uses) is taken off the arguments, a size given without a place is centred on that frame, and the .pyw
runs as __main__ with its own arguments, unchanged.

Three more Mac fixes for the same shared window, made here so Windows runs the .pyw as it is (tmuka's test of
Suddl3/hx-edit-unbound#63, 2026-12-16):
- macOS Tk's open panel cannot take an extension with two dots: '*.live.json' made it abort the process (SIGABRT,
  setAllowedFileTypes given nil). The file dialogs get each pattern's last extension instead ('*.json').
- macOS Tk's own buttons ignore bg, so the window's white text sat on white buttons. tkinter.Button becomes a Label
  that acts as a button: it keeps the .pyw's colours and calls its command on a click.
- An exception in the window's work thread left it on its last line for good (Floor run s91). The window now ends on its
  own "Not finished" screen with the reason (say_why_it_stopped)."""

import re
import runpy
import sys
import threading

SIZE_ONLY = re.compile(r'^(\d+)x(\d+)$')
DIALOGS = ('askopenfilename', 'askopenfilenames', 'askopenfile', 'askopenfiles', 'asksaveasfilename', 'asksaveasfile')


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


def one_dot_pattern(pattern):
    """'*.live.json' as '*.json' (its last extension); any other pattern as it was."""
    if pattern.startswith('*.') and pattern.count('.') > 1:
        return '*.' + pattern.rsplit('.', 1)[1]
    return pattern


def one_dot_filetypes(filetypes):
    """A dialog's filetypes with one-dot patterns only; a type whose patterns are all a former type's is left out."""
    kept, seen = [], set()
    for label, patterns in filetypes:
        many = isinstance(patterns, (list, tuple))
        changed = [one_dot_pattern(p) for p in (patterns if many else str(patterns).split())]
        changed = list(dict.fromkeys(changed))
        if set(changed) <= seen:
            continue
        seen.update(changed)
        kept.append((label, tuple(changed) if many else ' '.join(changed)))
    return kept


def one_dot_dialogs(filedialog):
    """filedialog's open and save functions give Tk one-dot patterns only."""
    for name in DIALOGS:
        original = getattr(filedialog, name, None)
        if original is None:
            continue

        def dialog(*args, _original=original, **options):
            if options.get('filetypes'):
                options['filetypes'] = one_dot_filetypes(options['filetypes'])
            return _original(*args, **options)
        setattr(filedialog, name, dialog)


def readable_buttons(tkinter):
    """tkinter.Button as a Label that acts as a button, so its bg and fg are drawn (macOS Tk's buttons ignore bg)."""
    if getattr(tkinter.Button, 'mac_label_button', False):
        return
    label = tkinter.Label
    own = ('command', 'activebackground', 'activeforeground', 'overrelief', 'default', 'repeatdelay', 'repeatinterval')

    class Button(label):
        mac_label_button = True

        def __init__(self, master=None, cnf=None, **options):
            options = {**(cnf or {}), **options}
            self._button = {key: options.pop(key, None) for key in own}
            options.setdefault('cursor', 'pointinghand')
            label.__init__(self, master, **options)
            self._resting = None
            self.bind('<ButtonPress-1>', self._press, add='+')
            self.bind('<ButtonRelease-1>', self._release, add='+')

        def configure(self, cnf=None, **options):
            options = {**(cnf or {}), **options}
            for key in own:
                if key in options:
                    self._button[key] = options.pop(key)
            return label.configure(self, **options) if options else None
        config = configure

        def cget(self, key):
            return self._button[key] if key in own else label.cget(self, key)

        def _enabled(self):
            return str(label.cget(self, 'state')) != 'disabled'

        def _press(self, event=None):
            if self._enabled() and self._button['activebackground']:
                self._resting = label.cget(self, 'background')
                label.configure(self, background=self._button['activebackground'])

        def _release(self, event=None):
            if self._resting is not None:
                label.configure(self, background=self._resting)
                self._resting = None
            inside = event is None or (0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height())
            if inside:
                self.invoke()

        def invoke(self):
            command = self._button['command']
            return command() if command and self._enabled() else None
    tkinter.Button = Button


def working_window(traceback):
    """The .pyw's Window whose work raised this traceback (the self of its work frame), or None."""
    while traceback is not None:
        frame = traceback.tb_frame
        if frame.f_code.co_name == 'work' and hasattr(frame.f_locals.get('self'), 'events'):
            return frame.f_locals['self']
        traceback = traceback.tb_next
    return None


def why_it_stopped(error):
    """An exception as the end screen's message: floor_send's own words and the system's as they are, else its name too."""
    from floor_tools_macos import mac_words
    words, name = str(error), type(error).__name__
    if name != 'SendError' and not isinstance(error, OSError):
        words = f'Something went wrong: {name}: {words}' if words else f'Something went wrong: {name}'
    return mac_words(words or name)


def say_why_it_stopped(threading):
    """An exception that ends the window's work thread is its last event, as a tool's own error is, so the window says it
    and offers Resume. The former hook (the traceback on stderr) goes first."""
    former = threading.excepthook

    def hook(args):
        try:
            former(args)
        except Exception:
            pass                                 # (no stderr to write to)
        window = working_window(args.exc_traceback)
        if window is not None:
            window.events.put({'event': 'finished', 'last': {'event': 'error', 'message': why_it_stopped(args.exc_value)}})
    threading.excepthook = hook


def main(argv=None, tkinter=None, run_path=runpy.run_path, filedialog=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    frame = None
    if len(argv) >= 2 and argv[0] == '--place':
        frame = parse_place(argv[1])
        argv = argv[2:]
    if not argv:
        return
    try:
        if tkinter is None:
            import tkinter
        if filedialog is None and getattr(tkinter, '__name__', None) == 'tkinter':
            import tkinter.filedialog as filedialog
    except Exception:
        pass                                     # (no Tk: the .pyw says so itself)
    fixes = [(frame is not None and tkinter is not None, lambda: place_sizes(tkinter, frame)),
             (filedialog is not None, lambda: one_dot_dialogs(filedialog)),
             (tkinter is not None, lambda: readable_buttons(tkinter))]
    for wanted, fix in fixes:
        if wanted:
            try:
                fix()
            except Exception:
                pass                             # (the window as Tk makes it)
    sys.argv = argv
    run_path(argv[0], run_name='__main__')


if __name__ == '__main__':
    say_why_it_stopped(threading)
    main()
