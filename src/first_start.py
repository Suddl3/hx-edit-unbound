"""The first start of an installed HX Edit Unbound: what setup.ps1 asks a clone's user, in one window.

HX Edit 3.82 is here (or where to get it), the sharper gear pictures (about 210 MB, optional) and the TONE3000
Publishable Key (optional). Shown once, by the launcher, before anything talks to the Floor; settings.json "firstStart"
keeps that it was done. Closing the window starts nothing, and it comes back at the next start.
"""
import os
from pathlib import Path
from queue import Empty, Queue
import re
from threading import Event, Thread

import app_install
import nam_catalog

DONE = 'firstStart'
HX_EDIT_PAGE = 'https://line6.com/software/'
KEY_PAGE = 'https://www.tone3000.com'
BG, FG, MUTED, FIELD, ACCENT = '#16181c', '#e8eaed', '#9aa1ab', '#22252b', '#e8692c'
# The art pack, as setup.ps1 step 7 has it: (file, SHA-256, bytes, folder in the zip), of floor_send.CAPTURE_TAG's release
PACKS = (('helix-gear-art.zip', '7df1bae73c9984cf4cb289d4fb335f92679bafbcceafdff9d958020c330d4fca', 136094938, ('helix-gear-art', 'full')),
         ('nam-gear-art.zip', 'ff98e347b425d9f2791d4523fbcd7e7815e251827c53a4dedefe2209e888ae85', 35797418, ('nam-gear-art', 'full')),
         ('focus-backgrounds.zip', 'ef5bcbd0e0896373662d93c8022d8cd7aa5acd56282b784f7dfe68f9835b8de3', 38966543, ('focus-backgrounds', 'sources')))


def needed(here, settings=None):
    """Only for an install, and once."""
    settings = nam_catalog.load_settings() if settings is None else settings
    return bool(here) and settings.get(DONE) is not True


def hx_edit():
    """'ready', 'other' (an HX Edit that is not 3.82) or 'missing', where nam_catalog.prepare_copy looks for it."""
    from hashlib import sha256
    base = os.environ.get('HX_EDIT_SOURCE_DIRECTORY') or \
        Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Line6' / 'HX Edit'
    try:
        found = sha256((Path(base) / 'HX Edit.exe').read_bytes()).hexdigest()
    except OSError:
        return 'missing'
    return 'ready' if found == nam_catalog.EXE_HASH else 'other'


def art_home():
    return app_install.home() / 'art'


def packs_missing(home=None):
    home = Path(home or art_home())
    return [pack for pack in PACKS if not home.joinpath(*pack[3]).is_dir()]


def get_pictures(on_part, cancel, home=None):
    """Download, check and unzip what is missing of the art pack, into HX Edit NAM\\art, where updates leave it alone."""
    import floor_send
    home, packs = Path(home or art_home()), packs_missing(home)
    whole, before = sum(pack[2] for pack in packs) or 1, 0
    for name, digest, size, inside in packs:
        floor_send._fetch_unzip(name, digest, size, home.joinpath(*inside), inside,
                                lambda done, total, *_, before=before: on_part((before + done) / whole), cancel,
                                repo=floor_send.CAPTURE_REPO, tag=floor_send.CAPTURE_TAG)
        before += size


def key_problem(text):
    """What is wrong with a pasted key, or '' (nothing pasted is fine)."""
    text = text.strip()
    if not text or re.fullmatch(r't3k_pub_\S+', text):
        return ''
    if text.startswith('t3k_sec'):
        return 'That is a Secret Key. Use the Publishable Key, which starts with t3k_pub_.'
    return 'A Publishable Key starts with t3k_pub_. You can also leave this empty.'


def save_key(text, path=None):
    from tone_preview import KEY_FILE
    path = Path(path or KEY_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip(), encoding='utf-8')


class Window:
    def __init__(self, version):
        import tkinter as tk
        from tkinter import ttk
        from tone_preview import publishable_key
        self.tk, self.go, self.cancel, self.events, self.working = tk, False, Event(), Queue(), False
        root = self.root = tk.Tk()
        root.title('HX Edit Unbound')
        root.configure(bg=BG, padx=26, pady=22)
        root.resizable(False, False)
        try:
            root.iconbitmap(default=str(Path(__file__).with_name('hx-edit-unbound.ico')))
        except tk.TclError:
            pass
        root.protocol('WM_DELETE_WINDOW', self.leave)

        def words(text, size=10, color=FG, bold=False, top=0):
            label = tk.Label(root, text=text, bg=BG, fg=color, justify='left', anchor='w', wraplength=500,
                             font=('Segoe UI', size, 'bold' if bold else 'normal'))
            label.pack(fill='x', pady=(top, 0))
            return label

        def button(parent, text, command, main=False):
            return tk.Button(parent, text=text, command=command, relief='flat', padx=14, pady=6, cursor='hand2',
                             bg=ACCENT if main else '#2d3139', fg='#ffffff' if main else FG, activebackground='#3a3f49',
                             activeforeground='#ffffff', disabledforeground=MUTED, font=('Segoe UI', 10))
        words('Welcome to HX Edit Unbound', 16, bold=True)
        words(f'Version {version}. Two optional things, then it starts.', color=MUTED, top=2)

        words('Line 6 HX Edit 3.82', bold=True, top=18)
        self.found = words('')
        self.get = tk.Frame(root, bg=BG)
        button(self.get, 'Open Line 6’s download page', lambda: self.open(HX_EDIT_PAGE)).pack(side='left')
        button(self.get, 'Look again', self.look).pack(side='left', padx=8)

        self.after = words('Sharper gear pictures', bold=True, top=18)
        self.pictures = tk.BooleanVar(value=bool(packs_missing()))
        if packs_missing():
            size = round(sum(pack[2] for pack in packs_missing()) / 1e6)
            self.tick = tk.Checkbutton(root, text=f'Download them now ({size} MB). Without them the pictures are smaller.',
                                       variable=self.pictures, bg=BG, fg=FG, selectcolor=FIELD, activebackground=BG,
                                       activeforeground=FG, anchor='w', font=('Segoe UI', 10))
            self.tick.pack(fill='x')
        else:
            self.tick = None
            words('Already on this PC.', color=MUTED)

        words('TONE3000 key', bold=True, top=18)
        self.key = tk.StringVar()
        self.entry = None
        if publishable_key():
            words('Already saved on this PC.', color=MUTED)
        else:
            words('To browse tones from TONE3000, paste your own Publishable Key (TONE3000, Settings, API Keys). '
                  'Leave it empty to add it later.', color=MUTED)
            row = tk.Frame(root, bg=BG)
            row.pack(fill='x', pady=(6, 0))
            self.entry = tk.Entry(row, textvariable=self.key, width=44, bg=FIELD, fg=FG, insertbackground=FG,
                                  disabledbackground=FIELD, disabledforeground=MUTED,
                                  relief='flat', font=('Segoe UI', 10))
            self.entry.pack(side='left', ipady=6, padx=(0, 8))
            button(row, 'Open TONE3000', lambda: self.open(KEY_PAGE)).pack(side='left')

        self.bar = ttk.Progressbar(root, maximum=1000)
        self.line = words('', color=MUTED, top=16)
        row = tk.Frame(root, bg=BG)
        row.pack(fill='x', pady=(10, 0))
        self.start = button(row, 'Start HX Edit Unbound', self.begin, main=True)
        self.start.pack(side='right')
        self.skip = button(row, 'Skip the download', self.cancel.set)
        self.look()

    def open(self, url):
        import webbrowser
        webbrowser.open(url)

    def look(self):
        found = hx_edit()
        self.found.configure(fg=MUTED if found == 'ready' else '#f0b43c', text={
            'ready': 'Found on this PC.',
            'other': 'The HX Edit on this PC is another version. HX Edit Unbound works only with 3.82.',
            'missing': 'Not found. Install it in its usual folder, then press Look again.'}[found])
        if found == 'ready':
            self.get.pack_forget()
        else:
            self.get.pack(fill='x', pady=(6, 0), before=self.after)
        self.start.configure(state='normal' if found == 'ready' else 'disabled')

    def begin(self):
        problem = key_problem(self.key.get())
        if problem:
            self.line.configure(text=problem, fg='#f0b43c')
            return
        if self.key.get().strip():
            save_key(self.key.get())
        if not (self.pictures.get() and packs_missing()):
            self.finish()
            return
        self.working = True
        self.cancel.clear()
        for part in (self.start, self.tick, self.entry):
            if part is not None:
                part.configure(state='disabled')
        self.bar.pack(fill='x', pady=(8, 0), before=self.line)
        self.skip.pack(side='right', padx=8)

        def work():
            try:
                get_pictures(lambda part: self.events.put(('part', part)), self.cancel)
                self.events.put(('done', ''))
            except Exception as error:
                self.events.put(('stopped', '' if self.cancel.is_set() else str(error)))
        Thread(target=work, daemon=True).start()
        self.poll()

    def poll(self):
        # (tkinter is touched on its own thread only: the download leaves its news in a queue)
        while True:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == 'part':
                self.bar.configure(value=value * 1000)
                self.line.configure(text=f'Downloading the pictures: {value:.0%}', fg=MUTED)
            elif kind == 'done' or not value:
                self.finish()
                return
            else:
                self.working = False
                self.pictures.set(False)
                self.skip.pack_forget()
                self.line.configure(text=f'{value} You can start without them; Art packs has pictures too.', fg='#f0b43c')
                self.tick.configure(state='normal')
                self.start.configure(state='normal')
                return
        self.root.after(100, self.poll)

    def finish(self):
        nam_catalog.save_setting(DONE, True)
        self.go = True
        self.root.destroy()

    def leave(self):
        self.cancel.set()
        self.root.destroy()

    def run(self):
        self.root.update_idletasks()
        width, height = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        self.root.geometry(f'+{(self.root.winfo_screenwidth() - width) // 2}+{(self.root.winfo_screenheight() - height) // 3}')
        self.root.lift()
        self.root.mainloop()
        return self.go


def run(here):
    """True: go on and start the editor; False: the window was closed."""
    return Window(here['version']).run()
