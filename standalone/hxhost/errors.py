"""What can go wrong between this program and the Floor, and what went wrong with a file, in the player's words."""
import errno
import sys

IN_USE, FULL = (32, 33), (39, 112)                      # Windows' own numbers: open in another program; no room on the disk


class FolderClosed(PermissionError):
    """No file can be made in this folder."""


NOT_LET = ("Windows does not let this program at the file, or another program has it open" if sys.platform == "win32"
           else "this program is not allowed at the file")


class ListUnread(ValueError):
    """The list of the captures on this PC (catalog.json) cannot be read; the cause says why."""


LONG = 248                                              # characters: from there on Windows refuses a folder, from 260 a file
UNREAD = "ListUnread", "CatalogError"                   # (the second is the library's own)


def in_words(error: Exception) -> str:
    """Why, as the end of a sentence without its full stop. Of Python's or Windows' own errors neither text nor path: they are for the log."""
    if type(error).__name__ in UNREAD:
        cause = error.__cause__
        why = in_words(cause) if isinstance(cause, OSError) else "the file is damaged"
        return f"the list of your captures (catalog.json) cannot be read: {why}"
    if isinstance(error, OSError):
        number, windows = error.errno, getattr(error, "winerror", None)
        if sys.platform == "win32" and any(len(str(name)) >= LONG for name in (error.filename, error.filename2) if name):
            return "the path is longer than Windows allows. Use a folder with a shorter one"
        if number == errno.ENAMETOOLONG:
            return "its name or its path is too long. Use a shorter one"
        if isinstance(error, (FileNotFoundError, NotADirectoryError)):
            return "the file or its folder is not there any more"
        if isinstance(error, FolderClosed):
            return "the folder cannot be written to"
        if windows in IN_USE:
            return "another program has the file open"
        if isinstance(error, (PermissionError, IsADirectoryError)):
            return NOT_LET
        if number == errno.ENOSPC or windows in FULL:
            return "the disk is full"
        return "the file could not be read or written"
    if isinstance(error, (KeyError, UnicodeError)) or type(error).__name__ == "JSONDecodeError":
        return "the file is damaged"
    return str(error).rstrip(".") or "something went wrong in the editor. Its log says more"


class FloorError(Exception):
    """Any trouble with the Floor."""


class FloorNotFound(FloorError):
    """No Floor on USB, or its driver is missing."""


class LinkBusy(FloorError):
    """The Floor is there, but another program holds it."""


class LinkLost(FloorError):
    """The connection broke (cable, power, silence, a gap in the stream). connect() again starts a new one."""


class NotConnected(LinkLost):
    """Asked of a transport that is closed or was never connected."""


class NoTurn(FloorError):
    """Another request of the same service took too long; this one was not sent."""


class OtherPreset(FloorError):
    """Another preset is loaded by now than the one a request was meant for; this one was not sent."""


class AnswerTimeout(FloorError):
    """No answer in time; the link itself is still up. The command may have been done."""


class Refused(FloorError):
    """The Floor answered a request with an error."""

    def __init__(self, cmd: int, status: int, error: object):
        super().__init__(f"command 0x{cmd:02x} refused: status {status}, error {error}")
        self.cmd, self.status, self.error = cmd, status, error
