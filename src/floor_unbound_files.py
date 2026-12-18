"""Back up and Restore of the Floor's Unbound settings (docs/FLOOR-SETTINGS.md, "Unbound settings"): the file chosen in
the pane's own Windows dialog is written from, or put back on, the Floor. floor_unbound.py has the file's contents;
floor_settings_change.py reads and writes the Floor. Backing up only reads; restoring needs changing turned on, and
asks on the page (the notice "confirm") before anything is written.

trace.log gets one line a file (floorUnbound): what was done, how it ended and counts; never a value."""
import json
from pathlib import Path

import floor_unbound


class Files:
    """This launch's backups and restores. reading: floor_settings.Reading with a table; changes: Changes or None.
    notice is what the page says about the last one ({seq, doing, state, ...}), or None; on_change() draws it."""

    def __init__(self, reading, changes=None, *, trace=None, on_change=None):
        self.reading, self.changes, self._trace, self.on_change = reading, changes, trace, on_change
        self.notice, self.seq = None, 0
        self._asked = None          # what the page is asked about: (seq, targets, {skipped, bad})

    @property
    def restoring(self):
        """Whether a settings file can be put on the Floor now."""
        return self.changes is not None and self.changes.offered

    def say(self, doing, state, asked=None, **more):
        self.seq += 1
        self._asked = asked and (self.seq, *asked)
        self.notice = {'seq': self.seq, 'doing': doing, 'state': state, **more}
        if state != 'running' and self._trace is not None:
            try:
                self._trace({'type': 'floorUnbound', 'event': doing, 'state': state,
                             **{k: v for k, v in more.items() if isinstance(v, int)},
                             **{k: len(more[k]) for k in ('skipped', 'bad') if k in more}})
            except Exception:
                pass
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:
                pass

    def save(self, path):
        """Write the settings file: the Floor's words read again first when the changes' sender is there (else as read
        at the start, and the notice says when)."""
        try:
            values, read_at = self.reading.values or {}, self.reading.at.strftime('%H:%M')
            if self.changes is not None and self.changes.offered:
                if self.changes.read_words():
                    read_at = None
                values = self.changes.values
            data = floor_unbound.export(self.reading.table, values)
            if not data['settings']:
                return self.say('save', 'empty')
            Path(path).write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
        except OSError:
            return self.say('save', 'failed', why='write')
        except Exception:
            return self.say('save', 'failed', why='fault')
        self.say('save', 'saved', count=len(data['settings']), readAt=read_at, file=Path(path).name)

    def load(self, path):
        """Read a settings file and ask the page about it: only the settings this build has and the file has a usable
        value for; the rest are listed. Nothing is sent before the answer."""
        if not self.restoring:
            return self.say('restore', 'failed', why='off')
        try:
            with open(path, 'rb') as file:
                data = file.read(floor_unbound.FILE_LIMIT + 1)
        except OSError:
            return self.say('restore', 'failed', why='read')
        try:
            targets, skipped, bad = floor_unbound.plan(self.reading.table, floor_unbound.read_file(data))
        except ValueError as error:
            return self.say('restore', 'failed', why='file', words=str(error))
        except Exception:
            return self.say('restore', 'failed', why='fault')
        left = {'skipped': skipped[:40], 'bad': bad[:40]}
        if not targets:
            return self.say('restore', 'nothing', **left)
        self.say('restore', 'confirm', (targets, left), count=len(targets), file=Path(path).name, **left)

    def answer(self, value):
        """The page's answer to "confirm": {do: 'restore' | 'cancel', seq}. Whether it was one (else nothing is done); an
        answer to anything but the question now on the page does nothing."""
        if not isinstance(value, dict) or value.get('do') not in ('restore', 'cancel'):
            return False
        asked, seq = self._asked, value.get('seq')
        if asked is None or isinstance(seq, bool) or seq != asked[0]:
            return True
        if value['do'] == 'cancel':
            self.say('restore', 'cancelled')
            return True
        if not self.restoring:
            self.say('restore', 'failed', why='off')
            return True
        _, targets, left = asked

        def done(result):
            self.say('restore', 'done', **left, **{k: v for k, v in result.items() if v is not None})
        self.say('restore', 'running')
        if not self.changes.restore(targets, done):
            self.say('restore', 'failed', why='busy')
        return True
