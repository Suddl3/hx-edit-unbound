"""Tools of other projects, made up, on a made-up GitHub of this PC: nothing here asks the real one.

As a program it is the host with them: python made_tools.py [the host's arguments]. HXU_TEST_SLOW: seconds between two parts of a zip."""
import io
import os
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __name__ == '__main__':
    sys.path[:0] = [str(Path(__file__).resolve().parents[1])]

from hxhost import toolfetch                             # noqa: E402

COMMIT = {toolfetch.FLOOR: 'a1' * 20, toolfetch.CONVERTER: 'b2' * 20}
FLOOR_LOOK = '''import json
print(json.dumps({"event": "status", "error": "made up", "why": "not-connected"}), flush=True)
'''
FILES = {
    toolfetch.FLOOR: {'LICENSE': 'GPL-3', 'NOTICE': 'made up', 'docs/read.md': 'not wanted', 'helix-floor/tests/test_x.py': 'not wanted',
                      'helix-floor/floor/auto/floor_look.py': FLOOR_LOOK, 'helix-floor/floor/store_input.py': 'CONTRACT = 7\n'},
    toolfetch.CONVERTER: {'LICENSE': 'GPL-3', 'NOTICE': 'made up', 'tests/x.py': 'not wanted', 'tools/nam2ir.py': 'raise SystemExit("made up")\n'},
}


def zipped(files, top='made-up-1', entries=()):
    """entries: (path as it is, what is in it, Unix mode) more."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(top + '/', '')
        for path, text in files.items():
            archive.writestr(f'{top}/{path}', text)
        for path, text, mode in entries:
            entry = zipfile.ZipInfo('x')
            entry.filename, entry.external_attr = path, mode << 16
            archive.writestr(entry, text)
    return out.getvalue()


def tool(name, files=None, commit=None):
    """What the program knows of made-up tools."""
    old = toolfetch.TOOLS[name]
    made = {**toolfetch.known(name, old.project, commit or COMMIT[name], zipped(files or FILES[name])), 'load': 400_000}
    return toolfetch.Tool(words=old.words, whose=old.whose, **made)


class GitHub:
    """zips: {project: bytes}, or a status, or a function(handler). asked: the paths and headers."""

    def __init__(self):
        self.asked, self.zips, self.slow, self.piece = [], {tool(name).project: zipped(FILES[name]) for name in FILES}, 0.0, 64
        self.end = threading.Event()
        github = self

        class Answers(BaseHTTPRequestHandler):
            def do_GET(self):
                github.asked.append((self.path, dict(self.headers)))
                answer = github.zips.get('/'.join(self.path.split('/')[1:3]), 404)
                if callable(answer):
                    answer(self)
                elif isinstance(answer, int):
                    self.send_response(answer)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()                  # (without a length, as GitHub does)
                    try:
                        github.give(self, answer)
                    except OSError:
                        pass

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Answers)
        self.server.daemon_threads = True
        self.address = f'http://127.0.0.1:{self.server.server_port}'
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()

    def give(self, to, data):
        if not self.slow:
            to.wfile.write(data)
            return
        for at in range(0, len(data), self.piece):
            to.wfile.write(data[at:at + self.piece])
            to.wfile.flush()
            if self.end.wait(self.slow):
                return

    def close(self):
        self.end.set()
        self.server.shutdown()
        self.server.server_close()


def use(put, github):
    """put(object, name, value): as monkeypatch.setattr."""
    put(toolfetch, 'TOOLS', {name: tool(name) for name in FILES})
    put(toolfetch, 'SERVER', github.address)


if __name__ == '__main__':
    from hxhost import main
    from hxhost.editor import module
    here = GitHub()
    here.slow = float(os.environ.get('HXU_TEST_SLOW') or 0)
    use(setattr, here)
    # (a checkout beside this one, or the one the tests are run with, is not what a player has)
    os.environ.pop('HX_UNBOUND_FLOOR', None)
    nowhere = Path(sys.argv[sys.argv.index('--data') + 1]) / 'nowhere' / 'src'
    module('floor_send').ROOT = nowhere
    module('floor_lite_store').CONVERTER = nowhere / 'nam2ir.py'
    code = main.main()
    sys.stderr.flush()
    os._exit(code)
