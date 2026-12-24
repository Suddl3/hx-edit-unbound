"""Send to Floor's own window: waits for HX Edit to let go of the Floor's USB link, sends every picture (floor_send /
hx-unbound-floor floor_look.py send), with a progress bar, time left, Cancel and Resume, then opens HX Edit Unbound again.

  pythonw floor_send_window.pyw --store floor-send.json --record floor-sent.json [--relaunch JSON list] [--apply | --check]
                                [--bridge]

--bridge (settings.json "linkBridge", floor_send.bridge_ready): HX Edit stays open and the tools go through its link,
paced so HX Edit keeps its turn. A send offers "Close HX Edit for a faster send" (it stops after the piece it is on, HX
Edit closes, and the usual way goes on where it stopped). When the Floor can't take it through HX Edit's link (its
firmware has no bridge port, or the link is in use), the window says so and offers the usual way; when HX Edit closes
meanwhile, the work goes on the usual way by itself.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_send  # noqa: E402

WAIT_FOR_LINK = 180              # seconds to wait for HX Edit to close and let go of the USB link
BG, FG, MUTED, ACCENT = '#16181c', '#e8eaed', '#9aa1ab', '#e8692c'


def keep_awake(on):
    """Windows must not sleep in the middle of a send (ES_CONTINUOUS | ES_SYSTEM_REQUIRED)."""
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
    except (AttributeError, OSError):
        pass


def estimate(store_path, pace=1.0):
    """"About 40 min" for the send this file asks for (floor_send.send_minutes; pace: through HX Edit's link,
    floor_send.BRIDGE_PACE), or '' when the file can't be read."""
    try:
        store = json.loads(Path(store_path).read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return ''
    return f'About {floor_send.send_minutes(floor_send.send_bytes(store), pace)} min'


def took(seconds):
    """How long a send took, as a person says it: "39 min", "1 h 5 min", "under a minute"."""
    whole = round((seconds or 0) / 60)
    if whole < 1:
        return 'under a minute'
    return f'{whole // 60} h {whole % 60} min' if whole >= 60 else f'{whole} min'


def missing_words(last):
    """The end screen's words when the Floor lacks a capture picture of the look ({"event": "missing", "slots", "rest"}).
    rest: the rest of the look went on (the usual case): that is a success with one slot left, said as one, not
    "Needs Update your Floor" as if it failed. Without rest nothing changed on the Floor (a background it doesn't hold).
    by_store: the pictures go by store Model number (a Floor with a capture store), so "Model 9", not "Slot 9"."""
    slots = last.get('slots') or []
    word = 'Model' if last.get('by_store') else 'Slot'
    which = (f'{word} {slots[0]}' if len(slots) == 1 else f'{word}s ' + ', '.join(slots)) if slots else None
    if last.get('rest'):
        return {'title': 'The look is on your Floor',
                'line': (which + (' keeps its old picture: its capture picture isn’t' if len(slots) == 1 else
                                  ' keep their old pictures: their capture pictures aren’t') if which else
                         ('One capture' if last.get('by_store') else 'One capture slot') +
                         ' keeps its old picture: its picture isn’t') + ' on your Floor yet.',
                'detail': 'Update your Floor (in Art packs) puts every capture picture there.'}
    return {'title': 'Needs Update your Floor',
            'line': (which + (' uses a picture' if len(slots) == 1 else ' use pictures') if which else
                     'This look uses a picture') + ' your Floor doesn’t hold yet, so nothing changed there.',
            'detail': 'Update your Floor (in Art packs) puts every picture this look needs there.'}


def sent_words(last):
    """The done screen's small line: "Sent and checked in 39 min: 520 pictures and 25 scenes." (scenes as Art packs says;
    the chain icons go without saying). The tool's own words when its line lacks the numbers."""
    if isinstance(last.get('seconds'), (int, float)) and last.get('pictures') is not None:
        scenes = last.get('backgrounds')
        what = f"{last['pictures']} pictures" + (f' and {scenes} scene' + ('' if scenes == 1 else 's') if scenes else '')
        return f'Sent and checked in {took(last["seconds"])}: {what}.'
    return (last.get('message') or '').replace(' Restart the Floor to see them.', '')


def minutes(seconds):
    if seconds is None:
        return ''
    if seconds < 90:
        return 'under 2 min left'
    return f'about {round(seconds / 60)} min left'


class Window:
    def __init__(self, args):
        self.args = args
        self.events = queue.Queue()
        self.running = False
        self.root = root = tk.Tk()
        self.apply = args.apply or args.check        # (both short: an indeterminate bar, then HX Edit opens again)
        self.check = args.check
        self.bridge = bool(getattr(args, 'bridge', False))   # (through HX Edit's link: HX Edit stays open)
        # Who opens HX Edit Unbound again at the end: "auto" when this window closed it (today's way), "offer" when it
        # closed by itself meanwhile (a button, no surprise launch), None while it is still open (nothing to open).
        self.reopen = None if self.bridge else 'auto'
        self.faster = False                          # ("Close HX Edit for a faster send" was clicked)
        root.title(('Floor look' if self.apply else 'Send to Floor') + ' · HX Unbound')
        root.configure(bg=BG)
        root.geometry('520x250')
        root.resizable(False, False)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('Send.Horizontal.TProgressbar', troughcolor='#2c3036', background=ACCENT, bordercolor=BG,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        font = ('Segoe UI', 10)
        self.title = tk.Label(root, text='Reading your Floor' if self.check else 'Putting the look on the Floor' if self.apply else
                              'Send to Floor', bg=BG, fg=FG, font=('Segoe UI Semibold', 14), anchor='w')
        self.title.pack(fill='x', padx=20, pady=(18, 4))
        self.line = tk.Label(root, text='', bg=BG, fg=FG, font=font, anchor='w', justify='left', wraplength=480)
        self.line.pack(fill='x', padx=20)
        self.bar = ttk.Progressbar(root, style='Send.Horizontal.TProgressbar', maximum=1000, length=480)
        self.bar.pack(padx=20, pady=(14, 6))
        self.detail = tk.Label(root, text='', bg=BG, fg=MUTED, font=('Segoe UI', 9), anchor='w', justify='left', wraplength=480)
        self.detail.pack(fill='x', padx=20)
        buttons = tk.Frame(root, bg=BG)
        buttons.pack(side='bottom', fill='x', padx=20, pady=16)
        self.buttons = buttons
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.start()
        root.after(100, self.pump)

    def set_buttons(self, *specs):
        for child in self.buttons.winfo_children():
            child.destroy()
        for k, (text, command) in enumerate(specs):
            first = k == 0
            tk.Button(self.buttons, text=text, command=command, bg=ACCENT if first else '#2c3036', fg='#ffffff' if first else FG,
                      activebackground=ACCENT, relief='flat', padx=14, pady=4, font=('Segoe UI', 10)).pack(side='right', padx=(8, 0))

    # ---- the work, in a thread; the window reads its events ------------------------------------------------------------

    def start(self):
        self.running = True
        if self.bridge:
            self.line.config(text='Reading your Floor through HX Edit’s link ...' if self.check else
                             'Going through HX Edit’s link ...')
            about = '' if self.apply else estimate(self.args.store, floor_send.BRIDGE_PACE)
            self.detail.config(text='HX Edit stays open.' if self.apply else
                               (about + ' once it starts. ' if about else '') + 'HX Edit stays open, and sharing its link '
                               'makes the send about twice as slow. Closing HX Edit makes it faster.')
            self.set_buttons(*((('Close HX Edit for a faster send', self.go_faster),) if not self.apply else ()),
                             ('Cancel', self.cancel))
        else:
            self.line.config(text='Waiting for HX Edit to close ...')
            # (the time first, before any progress: the whole send, from what it writes)
            about = '' if self.apply else estimate(self.args.store)
            self.detail.config(text=(about + ' once it starts. ' if about else '') + 'HX Edit and the Floor tools share one USB link. Close HX Edit if it is still open '
                                    '(choose Don\'t save unless you want to keep a change).')
            self.set_buttons(('Cancel', self.cancel))
        if self.apply:
            self.bar.config(mode='indeterminate')
            self.bar.start(12)
        keep_awake(True)
        threading.Thread(target=self.work_or_say_why, daemon=True).start()

    def work_or_say_why(self):
        """The work, ended on the "Not finished" screen with the reason when it raises: without that the window stayed on
        its last line for good (the Floor tools moved away, a file that can't be written)."""
        try:
            self.work()
        except Exception as error:
            traceback.print_exc()
            words = str(error)
            if not words or not isinstance(error, (floor_send.SendError, OSError)):   # (not words for a person: named too)
                words = f'Something went wrong: {type(error).__name__}' + (f': {words}' if words else '')
            self.events.put({'event': 'finished', 'last': {'event': 'error', 'message': words}})

    def work(self):
        settings = floor_send._settings()
        if not self.check and not floor_send.live_json(settings):     # (a reading needs no .live.json)
            self.events.put({'event': 'need-live'})
            return
        deadline = time.time() + WAIT_FOR_LINK
        while True:
            link = 'pipe' if self.bridge else 'usb'
            if self.check:                            # Art packs' Check the Floor again: a reading, kept for the tab
                last = floor_send.run_tool('status', None, self.args.record, on_event=self.events.put, settings=settings,
                                           command=floor_send.status_command(self.args.record, settings), link=link)
            else:
                last = floor_send.run_tool('look' if self.apply else 'send', self.args.store, self.args.record,
                                           on_event=self.events.put, settings=settings, link=link)
            if self.bridge:
                turn = self.after_bridge(last)
                if turn == 'usual':                   # (HX Edit let go of the link: the usual way, where it stopped)
                    deadline = time.time() + WAIT_FOR_LINK
                    continue
                if turn == 'ask':                     # (the window asks before HX Edit is closed)
                    return
            # (HX Edit still letting go of the link: however the tool says so, floor_send.link_held)
            if floor_send.link_held(last) and time.time() < deadline and self.running:
                self.events.put({'event': 'waiting'})
                time.sleep(3)
                continue
            break
        if self.check and not floor_send.link_held(last):
            floor_send.keep_reading(last, Path(self.args.record).parent)
            last = {'event': 'look', 'message': {'status': 'Your Floor was read.'}.get(last.get('event'),
                                                 last.get('message') or 'Your Floor could not be read.')}
        elif last.get('event') == 'done':
            floor_send.note_send(last, Path(self.args.record).parent)
        elif self.apply and floor_send.missing_slots(last) is not None:
            # (the Floor holds no picture for a slot: a picture of one's own, or a Floor sent before the whole set)
            store = None
            try:
                store = json.loads(Path(self.args.store).read_text(encoding='utf-8'))
                floor_send.note_missing(store, Path(self.args.record).parent, last)
            except (OSError, ValueError):
                pass
            # (Floor tools of CONTRACT 2: the rest of the look went on; its line carries the manifest it wrote)
            floor_send.note_look(last, Path(self.args.record).parent)
            last = {'event': 'missing', 'slots': floor_send.missing_slots(last, store), 'rest': last.get('event') == 'look',
                    'by_store': floor_send.floor_store.has_store(settings)}
        elif self.apply and last.get('event') == 'look':
            floor_send.note_look(last, Path(self.args.record).parent)
        if last.get('event') in ('done', 'look') and not self.check:
            try:
                store = json.loads(Path(self.args.store).read_text(encoding='utf-8'))
                floor_send.mark_applied(store, Path(self.args.record).parent)
            except (OSError, ValueError):
                pass
        self.events.put({'event': 'finished', 'last': last})

    def after_bridge(self, last):
        """What a run through HX Edit's link leads to (on the work thread): None to finish as usual, "usual" to go on
        the usual way at once (HX Edit closed, by this window for a faster send or by itself), "ask" when the window
        asks first (the Floor can't take it through HX Edit's link)."""
        why = last.get('why') if last.get('event') == 'error' else None
        if last.get('event') == 'cancelled' and self.faster:
            self.faster, self.bridge, self.reopen = False, False, 'auto'
            floor_send.close_hx_edit()
            self.events.put({'event': 'faster'})
            return 'usual'
        if why == 'bridge-gone':
            self.bridge, self.reopen = False, 'offer'
            self.events.put({'event': 'gone'})
            return 'usual'
        if why in floor_send.BRIDGE_FALLBACK:
            self.running = False
            self.events.put({'event': 'no-bridge', 'why': why})
            return 'ask'
        return None

    def go_faster(self):
        """Close HX Edit for a faster send: the tool stops after the piece it is on, HX Edit closes, and the usual way
        goes on where it stopped (after_bridge)."""
        if not (self.running and self.bridge):
            return
        self.faster = True
        Path(str(self.args.record) + '.cancel').write_text('cancel', encoding='utf-8')
        self.line.config(text='Stopping after this piece. Then HX Edit closes and the send goes on without it ...')
        self.set_buttons(('Cancel', self.cancel))

    def ask_usual(self, why):
        keep_awake(False)
        self.bar.stop()
        self.title.config(text='HX Edit has to close for this')
        self.line.config(text={'no-bridge-port': 'Your Floor’s firmware can’t share HX Edit’s link yet.',
                               'bridge-busy': 'Another Floor tool is using HX Edit’s link right now.'}.get(
                                   why, 'The Floor didn’t answer through HX Edit’s link.'))
        self.detail.config(text='It can go the usual way: HX Edit closes while it runs and opens again by itself. '
                                'Save your preset first. Nothing has changed on the Floor yet.'
                           if why != 'bridge-busy' else 'Try again in a moment, or go the usual way: HX Edit closes '
                                                        'while it runs and opens again by itself. Save your preset first.')
        self.set_buttons(('Close HX Edit and go on', self.go_usual),
                         *((('Try again', self.start),) if why == 'bridge-busy' else ()), ('Not now', self.close))

    def go_usual(self):
        self.bridge, self.reopen = False, 'auto'
        floor_send.close_hx_edit()
        self.start()

    def open_or_close(self):
        """The end screen's way back: HX Edit Unbound again when it is closed, else just Close."""
        return ('Close', self.close) if self.reopen is None else ('Open HX Edit Unbound', self.relaunch)

    def pump(self):
        try:
            while True:
                self.handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def handle(self, event):
        kind = event.get('event')
        if kind == 'waiting':
            self.line.config(text='Waiting for HX Edit to let go of the Floor ...')
        elif kind == 'faster':
            self.line.config(text='Closing HX Edit. The send goes on where it stopped, at full speed ...')
            self.set_buttons(('Cancel', self.cancel))
        elif kind == 'gone':
            self.line.config(text='HX Edit closed. Going on without it, where it stopped ...')
            self.set_buttons(('Cancel', self.cancel))
        elif kind == 'no-bridge':
            self.ask_usual(event.get('why'))
        elif kind == 'progress' and self.apply:
            self.line.config(text='Writing the new look ...')
            self.bar.config(mode='indeterminate')
            self.bar.start(12)
        elif kind == 'progress':
            done, total = event.get('done') or 0, event.get('total') or 0
            if event.get('phase') == 'prepare':
                self.line.config(text='Getting the pictures ready (about a minute) ...')
                about = estimate(self.args.store, floor_send.BRIDGE_PACE if self.bridge else 1.0)
                if about:
                    self.detail.config(text=f'Then {about[0].lower()}{about[1:]} of sending.')
            elif event.get('phase') == 'start':
                what = f"{event.get('pictures')} pictures and {event.get('backgrounds')} scenes, {total / 1e6:.0f} MB"
                self.line.config(text=('Going on where it stopped: ' if event.get('resumed') else 'Sending ') + what)
                # (the tool's own total: what is left to write, at the Floor's USB speed)
                left = floor_send.send_minutes(max(0, total - done), floor_send.BRIDGE_PACE if self.bridge else 1.0) if total else None
                self.detail.config(text=(f'About {left} min. ' if left else '') + 'Keep the Floor on and the cable in. You can use the Floor meanwhile; '
                                        'Focus View may show odd pictures until it is done.')
            elif event.get('phase') == 'check':
                self.line.config(text='Checking what was written ...')
            if total:
                self.bar['value'] = 1000 * done / total
                eta = event.get('eta')
                if event.get('phase') not in ('prepare', 'start', 'check'):
                    self.detail.config(text=f'{done / 1e6:.1f} of {total / 1e6:.1f} MB · {minutes(eta)}')
        elif kind == 'need-live':
            self.ask_live()
        elif kind == 'finished':
            self.finish(event['last'])

    def ask_live(self):
        self.line.config(text='Choose the .live.json file that came with your firmware')
        self.detail.config(text='It is the small ".live.json" file the firmware builder gave you with your firmware '
                                '(its "Developer file (.live.json)"), often in Downloads. It tells these tools where '
                                'things are in your firmware.')
        self.set_buttons(('Choose ...', self.choose_live), ('Close', self.close))

    def choose_live(self):
        path = filedialog.askopenfilename(title='The .live.json file that came with your firmware',
                                          filetypes=[('.live.json file', '*.live.json'), ('JSON', '*.json')])
        if path:
            from nam_catalog import save_setting
            save_setting('floorLiveJson', path)
            self.start()

    def finish(self, last):
        self.running = False
        keep_awake(False)
        self.bar.stop()
        self.bar.config(mode='determinate')
        kind = last.get('event')
        if kind == 'look':
            self.bar['value'] = 1000
            self.title.config(text='Restart your Floor to see the new look' if last.get('ram') == 'restart' else 'Done')
            # (hx-unbound-floor #48: the chain icons keep their own slot table; when they loaded an older store, a restart)
            later = (' The chain icons show the new capture pictures after a restart.'
                     if last.get('icons_ram') == 'restart' and last.get('ram') != 'restart' else '')
            self.line.config(text=last.get('message', '') + later)
            if self.reopen == 'auto':
                self.detail.config(text='Opening HX Edit Unbound again ...')
                self.set_buttons(('Open HX Edit Unbound', self.relaunch))
                self.root.after(2500, self.relaunch)
            elif self.reopen is None:
                self.detail.config(text='HX Edit stayed open.')
                self.set_buttons(('Close', self.close))
                self.root.after(2500, self.close)
            else:
                self.detail.config(text='')
                self.set_buttons(('Open HX Edit Unbound', self.relaunch), ('Close', self.close))
        elif kind == 'missing':
            words = missing_words(last)
            self.bar['value'] = 1000 if last.get('rest') else self.bar['value']
            self.title.config(text=words['title'])
            self.line.config(text=words['line'])
            self.detail.config(text=words['detail'])
            self.set_buttons(self.open_or_close())
        elif kind == 'done':
            self.bar['value'] = 1000
            # (the firmware reads the pictures once, at start: the restart is the one thing left, said biggest)
            self.title.config(text='Restart your Floor to see the new pictures')
            self.line.config(text='Everything is on your Floor now. Turn it off and on once.')
            self.detail.config(text=sent_words(last))
            self.set_buttons(*((('Close', self.close),) if self.reopen is None else
                               (('Open HX Edit Unbound', self.relaunch), ('Close', self.close))))
        elif kind == 'cancelled':
            self.title.config(text='Stopped')
            self.line.config(text='Nothing is lost: Resume goes on where it stopped.')
            self.detail.config(text='Until it is finished, Focus View and the tiles may show odd or no pictures.')
            self.set_buttons(('Resume', self.start), self.open_or_close())
        else:
            self.title.config(text='Not finished')
            self.line.config(text=last.get('message') or 'The send stopped.')
            self.detail.config(text='Resume goes on where it stopped. If the Floor stopped answering, turn it off and on first.')
            self.set_buttons(('Resume', self.start), self.open_or_close())

    def cancel(self):
        self.faster = False                          # (Cancel wins over a faster send asked a moment ago)
        if self.running:
            Path(str(self.args.record) + '.cancel').write_text('cancel', encoding='utf-8')
            self.line.config(text='Stopping after this piece ...')
            self.running = False

    def relaunch(self):
        if getattr(self, 'relaunched', False):
            return
        self.relaunched = True
        command = json.loads(self.args.relaunch or '[]')
        if command:
            try:
                subprocess.Popen(command, cwd=str(Path(__file__).resolve().parent),
                                 creationflags=getattr(subprocess, 'DETACHED_PROCESS', 0))
            except OSError:
                pass
        self.root.destroy()

    def close(self):
        if self.running:
            self.cancel()
            self.root.after(800, self.close_when_stopped)
            return
        keep_awake(False)
        self.root.destroy()

    def close_when_stopped(self):
        if self.events.empty() and not self.running:
            keep_awake(False)
            self.root.destroy()
        else:
            self.root.after(800, self.close_when_stopped)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--store', required=True)
    ap.add_argument('--record', required=True)
    ap.add_argument('--relaunch', default='[]')
    ap.add_argument('--apply', action='store_true', help='the look only (floor_look.py look), then open HX Edit Unbound')
    ap.add_argument('--check', action='store_true', help='read the Floor (floor_look.py status), then open HX Edit Unbound')
    ap.add_argument('--bridge', action='store_true', help='through HX Edit\'s link (settings.json "linkBridge"): HX Edit stays open')
    window = Window(ap.parse_args())
    window.root.mainloop()


if __name__ == '__main__':
    main()
