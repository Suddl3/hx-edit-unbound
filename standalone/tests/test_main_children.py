"""Programs the host starts (the converter, the level measurer) while it waits for the app's next line."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = """
import os, subprocess, sys, threading, time
sys.path.insert(0, sys.argv[1])
from hxhost import main
lines, out = main._pipes()
heard = []
threading.Thread(target=lambda: [heard.append(line.strip()) for line in lines], daemon=True).start()
time.sleep(0.5)                     # (now it waits in a read of the pipe)
try:
    done = subprocess.run([sys.executable, '-c', 'import sys; print(repr(sys.stdin.read()))'], capture_output=True, text=True, timeout=10)
    print('child', done.stdout.strip(), heard, file=out, flush=True)
except subprocess.TimeoutExpired:
    print('hung', file=out, flush=True)
os._exit(0)
"""


def test_a_child_does_not_wait_for_the_apps_pipe():
    host = subprocess.Popen([sys.executable, '-c', HOST, str(ROOT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    try:
        host.stdin.write('{"a": "Grüße"}\n'.encode())
        host.stdin.flush()
        assert host.stdout.readline().decode('utf-8').strip() == """child '' ['{"a": "Grüße"}']"""      # (and it hears nothing of the app's)
    finally:
        host.kill()
        host.wait()
