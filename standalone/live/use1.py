"""How long the program takes with a Floor until it is of use, and until it knows which stored presets use an IR slot. It only reads.

    python use1.py [--fake BACKUP_FOLDER]"""
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LONGEST = 110                                               # s


def main() -> int:
    host = Path(__file__).resolve().parents[1] / "hxhost" / "main.py"
    folder = tempfile.mkdtemp(prefix="hxu-use-")
    begun, seen, read = time.monotonic(), {}, {}
    process = subprocess.Popen([sys.executable, "-B", str(host), "--data", folder, *sys.argv[1:]], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=open(Path(folder) / "log.txt", "wb"))

    def tell(what):
        if what not in seen:
            seen[what] = time.monotonic() - begun
            print(f"{seen[what]:6.1f} s  {what}", flush=True)

    def listen():
        for line in process.stdout:
            message = json.loads(line).get("message") or {}
            if message.get("type") == "state" and (message.get("state") or {}).get("preset"):
                tell("the preset is shown")
            elif message.get("type") == "usage" and (now := message.get("read")):
                if now["done"]:
                    tell("the first stored preset is read")
                if now["state"] == "read":
                    read.update(now, used=len({slot for row in message["usage"] for slot in row["slots"]}), presets=len(message["usage"]))
                    tell("every stored preset is read")
    threading.Thread(target=listen, daemon=True).start()
    process.stdin.write(b'{"type": "ready", "page": "workbench"}\n')
    process.stdin.flush()
    while not read and time.monotonic() - begun < LONGEST:
        time.sleep(0.05)
    process.stdin.close()
    process.wait(20)
    print(f"{read['of']} places, {len(read['unread'])} could not be read, {read['presets']} presets use {read['used']} IR slots" if read
          else f"not all read in {LONGEST} s")
    return 0 if read else 1


if __name__ == "__main__":
    sys.exit(main())
