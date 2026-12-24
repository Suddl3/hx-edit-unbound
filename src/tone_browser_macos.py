"""Adapt the catalog commands to the embedded WebKit pane."""

from queue import Queue
from threading import Event, Lock

from tone_browser import ToneBrowser


# Art packs' buttons on TonePreview's Floor look page that hand the Floor's link to the send window (slice 4-14): on the
# Mac they go to the launcher's hand_over (MacLayouts.look_hand_over), never to TonePreview's own FloorActions, whose
# defaults are Windows' (floor_send.relaunch_command, close_hx_edit's WM_CLOSE). hand_over answers why the send window did
# not start, or None; TonePreview would have said it in the page's line, so say() does.
HAND_OVERS = {'floorSend': 'send', 'floorApply': 'apply', 'floorCheck': 'check'}


class MacToneBrowser(ToneBrowser):
    startup_error = 'The TONE3000 panel did not start. Reopen it to try again.'

    def __init__(self, script, session, window, bounds, detached, hand_over=None):
        self.hand_over = hand_over
        self.script = script
        self.session = session
        self.window = window
        self.bounds = bounds
        self.detached = detached
        self.closed = Event()
        self.ready = Event()
        self.actions = Queue()
        self.error = None
        self.last_status = None         # the last status command's data: the page's line and all it is drawn with
        self.status_lock = Lock()

    def send(self, kind, **data):
        if kind != 'status':
            return self._post(kind, data)
        with self.status_lock:          # (TonePreview's thread and say()'s: the last one kept is the last one posted)
            self.last_status = data
            return self._post(kind, data)

    def say(self, words):
        """The page's line from the launcher: the last status again with these words. The pane draws its card from the
        whole command (pane_host_macos.m), so the rest of it stays as TonePreview sent it."""
        with self.status_lock:
            if self.last_status is None:
                return False
            self.last_status = {**self.last_status, 'text': words, 'busy': False}
            return self._post('status', self.last_status)

    def _post(self, kind, data):
        if self.is_set():
            return False
        try:
            # (the data's own type and session give way: a toneTarget is handed on with its session, slice 6-4)
            self.script.post({'type': 'toneBrowser', 'payload': {**data, 'type': kind, 'session': self.session}})
            return True
        except Exception:
            self.closed.set()
            return False

    def wait_ready(self):
        self.send('open', window=self.window, bounds=self.bounds)
        return super().wait_ready()

    def receive(self, event):
        if event['session'] != self.session:
            return
        if event['type'] == 'ready':
            self.ready.set()
        elif event['type'] == 'action':
            value = event['value']
            if isinstance(value, str) and value in HAND_OVERS:
                if self.hand_over is not None:
                    why = self.hand_over(HAND_OVERS[value])
                    if why:
                        self.say(why)
                return
            self.actions.put(value)
        elif event['type'] == 'error':
            self.error = event['value']
            self.ready.set()
            self.actions.put((None, self.error))
            self.actions.put('finish')

    def close(self):
        self.send('close')
        self.closed.set()
