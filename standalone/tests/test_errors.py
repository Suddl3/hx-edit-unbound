"""What went wrong with a file, in the player's words."""
import errno
import json
import sys

import pytest
from hxhost.errors import FolderClosed, in_words


def raised(do):
    with pytest.raises(Exception) as caught:
        do()
    return caught.value


@pytest.mark.parametrize('error, words', [
    (FileNotFoundError(2, 'No such file or directory', 'C:\\x.wav'), 'not there any more'),
    (PermissionError(13, 'Permission denied', 'C:\\x.wav'), 'does not let this program' if sys.platform == 'win32' else 'not allowed at the file'),
    (FolderClosed(13, 'Permission denied', 'C:\\x.wav'), 'the folder cannot be written to'),
    pytest.param(PermissionError(13, 'The process cannot access the file', 'C:\\x.wav', 32), 'another program has the file open',
                 marks=pytest.mark.skipif(sys.platform != 'win32', reason="Windows' own number")),
    (OSError(errno.ENOSPC, 'No space left on device', 'C:\\x.wav'), 'the disk is full'),
    (OSError(errno.EIO, 'Input/output error', 'C:\\x.wav'), 'could not be read or written'),
    (raised(lambda: json.loads('{')), 'the file is damaged'),
    (raised(lambda: {}['tone']), 'the file is damaged'),
    (raised(lambda: b'\xff'.decode('utf-8')), 'the file is damaged'),
    (ValueError('not a WAV file.'), 'not a WAV file'),
    (ValueError(), 'Its log says more')])
def test_no_error_text_of_the_machine_reaches_the_player(error, words):
    said = in_words(error)
    assert words in said and not said.endswith('.')
    assert not any(raw in said for raw in ('Errno', 'WinError', 'x.wav', 'char 1', 'codec', "'tone'"))
