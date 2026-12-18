"""The DSP meter in Classic on the Mac (slice 4-17): dsp_meter.py's twin. Windows passes the place nav_banner.js finds
('dspMeterLayout') and the Floor's figures ('dspLoad', 'dspNotice') to NamLibrary.exe --dsp-meter, a child window of HX
Edit that only draws. Here the place comes from dsp_meter_macos.js (installDspMeterPlaceMac: HX Edit's redo row) and the
meter is pane_host_macos.m's `meter` pane in HX Edit's own window, opened once a place and a reading are both there.

What differs from Windows, and why:
- Only in Classic: the Workbench and Focus Mode have meters of their own ("Room on DSP n") and cover the row; the
  layouts say when Classic is what shows (MacLayouts.on_classic). Windows hides its meter in Focus Mode the same way.
- The pane follows the window itself: the script sends a new place when the row moves (the tempo controls are
  right-anchored), so there is no width anchoring as in NamLibrary.cs DspMeter.Placement.
- No HX Unbound button and no drag ghost here: the Mac's Unbound menu is in HX Edit's menu bar (slice 4-13).
Mac-only."""

# The meter pane's session: MacPanes numbers its own from 1, so 0 is never one of theirs.
SESSION = 0
FIELDS = ('x', 'y', 'w', 'h')


def _place(value):
    """A 'dspMeterLayout' message as the pane takes it: {visible, x, y, w, h, compact}, or hidden when malformed."""
    hidden = {'visible': False, 'x': 0, 'y': 0, 'w': 0, 'h': 0, 'compact': False}
    if not isinstance(value, dict) or value.get('visible') is not True:
        return hidden
    numbers = [value.get(name) for name in FIELDS]
    if not all(isinstance(number, int) and not isinstance(number, bool) and -20000 <= number <= 20000
               for number in numbers) or numbers[2] <= 0 or numbers[3] <= 0:
        return hidden
    return {'visible': True, **dict(zip(FIELDS, numbers)), 'compact': value.get('compact') is True}


def _view(value):
    """One DSP's view (dsp_meter.js dspMeterView) as the pane draws it, or None."""
    if not isinstance(value, dict):
        return None
    try:
        view = {'used': float(value['used']), 'budget': float(value['budget']), 'level': str(value['level'])}
    except (KeyError, TypeError, ValueError):
        return None
    return view if view['budget'] > 0 and view['level'] in ('green', 'yellow', 'red') else None


class ClassicMeter:
    """post(command): one command for pane_host_macos.m (the launcher posts it as 'paneCommand').
    trace(line): the launcher's record."""

    def __init__(self, post, trace=None):
        self.post = post
        self.trace = trace or (lambda line: None)
        self.place = _place(None)
        self.dsp = [None, None]
        self.classic = True
        self.opened = False
        self._bounds = None

    def bounds(self):
        """What the pane is told: the place, shown only in Classic and with a reading for either DSP (as NamLibrary.cs
        Place: nothing over HX Edit's "No device connected" screen)."""
        shown = self.place['visible'] and self.classic and any(view is not None for view in self.dsp)
        return {**self.place, 'visible': bool(shown)}

    def _show(self):
        bounds = self.bounds()
        if not self.opened:
            if not bounds['visible']:
                return
            self.opened = True
            self._bounds = bounds
            self.trace({'type': 'dspMeter', 'event': 'pane-open'})
            self.post({'pane': 'meter', 'type': 'open', 'session': SESSION, 'bounds': bounds, 'dsp': self.dsp})
        elif bounds != self._bounds:
            self._bounds = bounds
            self.post({'pane': 'meter', 'type': 'bounds', 'session': SESSION, **bounds})

    def set_classic(self, shown):
        """Whether Classic is what HX Edit's window shows (no Workbench, no Focus Mode, no start-up cover)."""
        shown = bool(shown)
        if shown != self.classic:
            self.classic = shown
            self._show()

    def receive(self, payload):
        """A message from the script. True when it was the meter's alone (the figures also go on to the layouts)."""
        kind = payload.get('type') if isinstance(payload, dict) else None
        if kind == 'dspMeterLayout':
            self.place = _place(payload)
            self._show()
            return True
        if kind == 'dspLoad':
            values = payload.get('dsp')
            values = list(values)[:2] if isinstance(values, list) else []
            self.dsp = [_view(value) for value in values + [None] * (2 - len(values))]
            if self.opened:
                self.post({'pane': 'meter', 'type': 'dsp', 'session': SESSION, 'dsp': self.dsp})
            self._show()
            return False
        if kind == 'dspNotice':
            text = str(payload.get('text') or '')[:120]
            if text and self.opened and self.bounds()['visible']:
                self.post({'pane': 'meter', 'type': 'notice', 'session': SESSION, 'text': text})
            return False
        if kind == 'paneEvent':
            event = payload.get('event')
            if not isinstance(event, dict) or event.get('session') != SESSION:
                return False
            if event.get('type') == 'error':
                # (HX Edit's window was not there yet: opened again with the next place or figures)
                self.opened = False
                self.trace({'type': 'dspMeter', 'event': 'pane-error', 'error': str(event.get('value'))[:120]})
            return True
        return False

    def close(self):
        if self.opened:
            self.opened = False
            self.post({'pane': 'meter', 'type': 'close', 'session': SESSION})
