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
# The Workbench's colours (workbench.html :root), and the setup window's blue for the one button that goes on
BG, SIDE, RAISE, LINE, HOVER = '#0c0d10', '#111217', '#1c1f26', '#2a2e38', '#4a5060'
FG, MUTED, FAINT, WARN, GOOD, BLUE = '#eceef2', '#9da3ae', '#6b7280', '#f0b43c', '#2fbf9f', '#5fa8f2'
FONT, SIDE_WIDTH, WIDTH, LEAST = 'Bahnschrift', 202, 340, 432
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


def mixed(color, over, part):
    """The Workbench's rgb(color / part) on a plain ground."""
    pair = [[int(value[i:i + 2], 16) for i in (1, 3, 5)] for value in (color, over)]
    return '#%02x%02x%02x' % tuple(round(x * part + y * (1 - part)) for x, y in zip(*pair))


def rounded(width, height, fill, line, radius=8, tick=None):
    """A button's, field's or tick box's ground: rounded as the Workbench's are (drawn large, so its edges are smooth)."""
    from PIL import Image, ImageDraw
    big = 4
    image = Image.new('RGB', (width * big, height * big), BG)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width * big - 1, height * big - 1), radius * big, fill=fill, outline=line, width=big)
    if tick:
        points = [(x * width * big, y * height * big) for x, y in ((.25, .52), (.43, .7), (.76, .32))]
        draw.line(points, fill=tick, width=2 * big, joint='curve')
    return image.resize((width, height), Image.LANCZOS)


def side(height):
    """The setup window's left side at this height: its top, its bottom, and more of its plain middle between them."""
    from PIL import Image
    with Image.open(Path(__file__).with_name('unbound-backdrop.png')) as whole:
        half = whole.convert('RGB').resize((596, 432), Image.LANCZOS)
    image = half.crop((0, 0, SIDE_WIDTH, 330)).resize((SIDE_WIDTH, 330))
    tall = Image.new('RGB', (SIDE_WIDTH, height), SIDE)
    middle = half.crop((0, 329, SIDE_WIDTH, 330)).resize((SIDE_WIDTH, max(1, height - 432)))
    tall.paste(image, (0, 0))
    tall.paste(middle, (0, 330))
    tall.paste(half.crop((0, 330, SIDE_WIDTH, 432)), (0, height - 102))
    return tall


def colours(width, height):
    """The progress bar: the logo's violet, blue and teal."""
    from PIL import Image
    small = Image.new('RGB', (3, 1))
    for x, color in enumerate(((0x9b, 0x84, 0xf6), (0x5f, 0xa8, 0xf2), (0x3f, 0xd3, 0xc8))):
        small.putpixel((x, 0), color)
    return small.resize((width, height), Image.BILINEAR)


class Window:
    def __init__(self, version):
        import tkinter as tk
        from PIL import ImageTk
        from tone_preview import publishable_key
        self.tk, self.go, self.cancel, self.events, self.working = tk, False, Event(), Queue(), False
        root = self.root = tk.Tk()
        root.withdraw()                          # (shown by run(), in its place and with its dark title bar)
        root.title('HX Edit Unbound')
        root.configure(bg=BG)
        root.resizable(False, False)
        try:
            root.iconbitmap(default=str(Path(__file__).with_name('hx-edit-unbound.ico')))
        except tk.TclError:
            pass
        root.protocol('WM_DELETE_WINDOW', self.leave)
        self.kept = []                           # (tkinter shows a picture only while someone holds it)

        def picture(image):
            self.kept.append(ImageTk.PhotoImage(image, master=root))
            return self.kept[-1]
        self.picture = picture
        self.art = tk.Label(root, bg=SIDE, bd=0, padx=0, pady=0)
        self.art.pack(side='left', fill='y')
        page = tk.Frame(root, bg=BG, padx=28, pady=26, width=WIDTH)
        page.pack(side='left', fill='both', expand=True)

        def words(parent, text, size=13, color=FG, bold=False, top=0, wrap=WIDTH):
            label = tk.Label(parent, text=text, bg=BG, fg=color, justify='left', anchor='w', wraplength=wrap, bd=0, padx=0, pady=0,
                             font=(FONT, -size, 'bold' if bold else 'normal'))
            label.pack(fill='x', pady=(top, 0))
            return label

        words(page, 'Welcome to HX Edit Unbound', 21, bold=True)
        words(page, f'Version {version}. Two optional things, then it starts.', color=MUTED, top=5)

        words(page, 'Line 6 HX Edit 3.82', 14, bold=True, top=22)
        self.found = words(page, '', top=3)
        self.get = tk.Frame(page, bg=BG)
        self.button(self.get, 'Open Line 6’s download page', 212, lambda: self.open(HX_EDIT_PAGE)).pack(side='left')
        self.button(self.get, 'Look again', 96, self.look).pack(side='left', padx=8)

        self.after = words(page, 'Sharper gear pictures', 14, bold=True, top=20)
        self.pictures = tk.BooleanVar(value=bool(packs_missing()))
        if packs_missing():
            size = round(sum(pack[2] for pack in packs_missing()) / 1e6)
            self.tick = tk.Checkbutton(page, text=f'  Download them now ({size} MB)', variable=self.pictures, indicatoron=False,
                                       image=picture(rounded(17, 17, RAISE, HOVER, 4)), compound='left',
                                       selectimage=picture(rounded(17, 17, mixed(BLUE, BG, .3), BLUE, 4, FG)),
                                       bg=BG, fg=FG, selectcolor=BG, activebackground=BG, activeforeground=FG, disabledforeground=FAINT,
                                       relief='flat', offrelief='flat', overrelief='flat', bd=0, highlightthickness=1,
                                       highlightbackground=BG, highlightcolor=HOVER, anchor='w', cursor='hand2', font=(FONT, -13))
            self.tick.pack(anchor='w', pady=(5, 0))
            words(page, 'Without them the pictures are smaller.', color=MUTED, top=2)
        else:
            self.tick = None
            words(page, 'Already on this PC.', color=MUTED, top=3)

        words(page, 'TONE3000 key', 14, bold=True, top=20)
        self.key = tk.StringVar()
        self.entry = None
        if publishable_key():
            words(page, 'Already saved on this PC.', color=MUTED, top=3)
        else:
            words(page, 'To browse tones from TONE3000, paste your own Publishable Key (TONE3000, Settings, API Keys). '
                        'Leave it empty to add it later.', color=MUTED, top=3)
            row = tk.Frame(page, bg=BG)
            row.pack(fill='x', pady=(9, 0))
            plain, lit = picture(rounded(208, 32, RAISE, LINE)), picture(rounded(208, 32, RAISE, BLUE))
            field = tk.Label(row, image=plain, bg=BG, bd=0, padx=0, pady=0)
            field.pack(side='left')
            self.entry = tk.Entry(field, textvariable=self.key, bg=RAISE, fg=FG, insertbackground=FG, disabledbackground=RAISE,
                                  disabledforeground=FAINT, relief='flat', bd=0, highlightthickness=0, font=(FONT, -13))
            self.entry.place(x=11, y=6, width=186, height=20)
            self.entry.bind('<FocusIn>', lambda _: field.configure(image=lit))
            self.entry.bind('<FocusOut>', lambda _: field.configure(image=plain))
            self.button(row, 'Open TONE3000', 122, lambda: self.open(KEY_PAGE)).pack(side='right')

        foot = tk.Frame(page, bg=BG)             # (its room is there from the start, so the window never changes its size)
        foot.pack(side='bottom', fill='x')
        news = tk.Frame(foot, bg=BG, height=72, width=WIDTH)
        news.pack(fill='x', pady=(14, 8))
        news.pack_propagate(False)
        self.bar = tk.Frame(news, bg=RAISE, height=6)
        self.fill = tk.Label(self.bar, image=picture(colours(WIDTH, 6)), bd=0, padx=0, pady=0, anchor='w')
        self.line = words(news, '', color=MUTED)
        row = tk.Frame(foot, bg=BG)
        row.pack(fill='x')
        self.start = self.button(row, 'Start HX Edit Unbound', 176, self.begin, main=True)
        self.start.pack(side='right')
        self.skip = self.button(row, 'Skip the download', 136, self.cancel.set)
        self.look()

    def button(self, parent, text, width, command, main=False):
        """The Workbench's button (.btn, .btn.pri), with ``able(yes)``: tkinter's own disabled state draws dots over it."""
        fill = mixed(BLUE, BG, .2) if main else RAISE
        looks = {'plain': self.picture(rounded(width, 32, fill, mixed(BLUE, BG, .6) if main else LINE)),
                 'over': self.picture(rounded(width, 32, fill, BLUE if main else HOVER)),
                 'off': self.picture(rounded(width, 32, mixed(fill, BG, .5), LINE))}
        made = self.tk.Button(parent, text=text, image=looks['plain'], compound='center', relief='flat', overrelief='flat', bd=0,
                              padx=0, pady=0, highlightthickness=1, highlightbackground=BG, highlightcolor=MUTED, bg=BG, fg=FG,
                              activebackground=BG, activeforeground=FG, cursor='hand2', font=(FONT, -13))
        made.on = True

        def able(yes):
            made.on = yes
            made.configure(image=looks['plain' if yes else 'off'], fg=FG if yes else FAINT, activeforeground=FG if yes else FAINT,
                           cursor='hand2' if yes else 'arrow', takefocus=yes)
        made.able = able
        made.configure(command=lambda: made.on and command())
        made.bind('<Return>', lambda _: made.invoke())
        made.bind('<Enter>', lambda _: made.on and made.configure(image=looks['over']), add='+')
        made.bind('<Leave>', lambda _: made.on and made.configure(image=looks['plain']), add='+')
        return made

    def open(self, url):
        import webbrowser
        webbrowser.open(url)

    def look(self):
        found = hx_edit()
        self.found.configure(fg=GOOD if found == 'ready' else WARN, text={
            'ready': 'Found on this PC.',
            'other': 'The HX Edit on this PC is another version. HX Edit Unbound works only with 3.82.',
            'missing': 'Not found. Install it in its usual folder, then press Look again.'}[found])
        if found == 'ready':
            self.get.pack_forget()
        else:
            self.get.pack(fill='x', pady=(8, 0), before=self.after)
        self.start.able(found == 'ready')

    def begin(self):
        problem = key_problem(self.key.get())
        if problem:
            self.line.configure(text=problem, fg=WARN)
            return
        if self.key.get().strip():
            save_key(self.key.get())
        if not (self.pictures.get() and packs_missing()):
            self.finish()
            return
        self.working = True
        self.cancel.clear()
        self.start.able(False)
        self.root.focus_set()
        for part in (self.tick, self.entry):
            if part is not None:
                part.configure(state='disabled')
        self.progress(0)
        self.bar.pack(fill='x', pady=(0, 9), before=self.line)
        self.skip.pack(side='right', padx=8)

        def work():
            try:
                get_pictures(lambda part: self.events.put(('part', part)), self.cancel)
                self.events.put(('done', ''))
            except Exception as error:
                self.events.put(('stopped', '' if self.cancel.is_set() else str(error)))
        Thread(target=work, daemon=True).start()
        self.poll()

    def progress(self, part):
        self.fill.place(x=0, y=0, width=max(1, round(WIDTH * part)), height=6)

    def poll(self):
        # (tkinter is touched on its own thread only: the download leaves its news in a queue)
        while True:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == 'part':
                self.progress(value)
                self.line.configure(text=f'Downloading the pictures: {value:.0%}', fg=MUTED)
            elif kind == 'done' or not value:
                self.finish()
                return
            else:
                self.working = False
                self.pictures.set(False)
                self.skip.pack_forget()
                self.bar.pack_forget()
                self.line.configure(text=f'{value} You can start without them; Art packs has pictures too.', fg=WARN)
                self.tick.configure(state='normal')
                self.start.able(True)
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
        height = max(LEAST, self.root.winfo_reqheight())
        self.art.configure(image=self.picture(side(height)))
        self.root.update_idletasks()
        width = self.root.winfo_reqwidth()
        self.root.geometry(f'{width}x{height}+{(self.root.winfo_screenwidth() - width) // 2}+{(self.root.winfo_screenheight() - height) // 3}')
        import window_frame
        frame = window_frame.Win32()             # (the title bar as the editor's; an older Windows keeps its own)
        handle = frame.root(self.root.winfo_id())
        for attribute, value in ((window_frame.DARK_MODE, 1), (window_frame.CAPTION_COLOUR, window_frame.CAPTION),
                                 (window_frame.TEXT_COLOUR, window_frame.TEXT), (window_frame.BORDER_COLOUR, window_frame.BORDER)):
            frame.attribute(handle, attribute, value)
        self.root.deiconify()
        self.root.lift()
        # (Enter starts from anywhere but another button; no button has Windows' dotted ring until someone presses Tab)
        self.root.bind('<Return>', lambda event: self.start.on and not isinstance(event.widget, self.tk.Button) and self.begin())
        self.root.focus_set()
        self.root.mainloop()
        return self.go


def run(here):
    """True: go on and start the editor; False: the window was closed."""
    return Window(here['version']).run()
