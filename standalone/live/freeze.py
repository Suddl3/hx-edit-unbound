"""Freezes a program and all it started, for some seconds: as the PC's sleep does. python freeze.py PID SECONDS"""
import ctypes
import json
import subprocess
import sys
import time

root, seconds = int(sys.argv[1]), float(sys.argv[2])
told = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | select ProcessId,ParentProcessId,Name | ConvertTo-Json -Compress"],
                      capture_output=True, text=True).stdout
every = json.loads(told)
tree = [root]
for pid in tree:
    tree += [p["ProcessId"] for p in every if p["ParentProcessId"] == pid and p["ProcessId"] not in tree]
names = {p["ProcessId"]: p["Name"] for p in every}
kernel, nt = ctypes.windll.kernel32, ctypes.windll.ntdll
kernel.OpenProcess.restype = ctypes.c_void_p
handles = [h for pid in tree if names.get(pid) in ("electron.exe", "python.exe", "HX Unbound.exe") and (h := kernel.OpenProcess(0x0800, False, pid))]
frozen = []
try:
    for handle in handles:
        if nt.NtSuspendProcess(ctypes.c_void_p(handle)) == 0:
            frozen.append(handle)
    print(f"{len(frozen)} of {len(tree)} processes frozen", flush=True)
    time.sleep(seconds)
finally:
    for handle in frozen:
        nt.NtResumeProcess(ctypes.c_void_p(handle))
