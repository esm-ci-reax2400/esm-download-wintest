"""Stopping the running copy must not stop anything else that happens to share its name.

An installer that runs `taskkill /IM ESM-Download.exe` kills every process with that image
name, wherever it lives - a copy the user installed elsewhere, or a file they happened to name
that way. Killing the wrong process is worse than not killing the right one, so this plants a
decoy: a real process whose executable is named ESM-Download.exe in another folder, started
before the installer runs. After the installer, the decoy must still be alive and the copy
under the install folder must be gone.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

D = os.environ.get("ESM_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
# a decoy built from the installed python is a copy of python.exe without python312.dll and the
# standard library beside it: it can die in the first second, and "still alive" is then true of
# a process that never ran. cmd.exe is one self-contained file, and `ping` keeps it alive
# without needing a console on stdin the way `timeout` does.
CMD = os.path.join(os.environ.get("SystemRoot") or "C:\\Windows", "System32", "cmd.exe")
INSTALLER = os.path.join(os.getcwd(), "ESM-Download-Setup.exe")
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def procs():
    """(pid, executable path) for every process, via PowerShell."""
    cmd = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ExecutablePath | "
           "ConvertTo-Json -Compress")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                         capture_output=True, text=True)
    try:
        data = json.loads(out.stdout or "[]")
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    return [(int(d.get("ProcessId") or 0), str(d.get("ExecutablePath") or "")) for d in data]


def under(folder, rows):
    f = os.path.normcase(os.path.abspath(folder)).rstrip("\\") + "\\"
    return [(pid, p) for pid, p in rows
            if p and os.path.normcase(os.path.abspath(p)).startswith(f)]


if not os.path.isfile(CMD):
    rec("cmd.exe is there to build a decoy from", False, CMD)
    sys.exit(1)
if not os.path.isfile(INSTALLER):
    rec("the installer is in the checkout", False, INSTALLER)
    sys.exit(1)

decoy_dir = os.path.join(tempfile.gettempdir(), "esm-decoy")
shutil.rmtree(decoy_dir, ignore_errors=True)
os.makedirs(decoy_dir, exist_ok=True)
decoy_exe = os.path.join(decoy_dir, "ESM-Download.exe")
shutil.copy2(CMD, decoy_exe)
decoy = subprocess.Popen([decoy_exe, "/c", "ping", "-n", "900", "127.0.0.1"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(3)


def decoy_seen():
    """The decoy's own pid, still there, with the decoy's own path. poll() alone says the
    process object has not reaped a child; this says Windows still has that process."""
    rows = [pid for pid, path in procs()
            if pid == decoy.pid and os.path.normcase(os.path.abspath(path)) ==
            os.path.normcase(os.path.abspath(decoy_exe))]
    return rows


rec("the decoy is running, with the name and the pid it was started with",
    decoy.poll() is None and decoy_seen() == [decoy.pid],
    "pid %s, seen %s, poll %s" % (decoy.pid, decoy_seen(), decoy.poll()))

# the real copy, started the way a user starts it
real = subprocess.Popen([os.path.join(D, "ESM-Download.exe"), "--minimized"])
time.sleep(12)
real_before = under(D, procs())
rec("the real copy is running before the installer", bool(real_before), str(real_before[:4]))

run = subprocess.run([INSTALLER, "/S"], capture_output=True, text=True)
rec("the installer ran silently", run.returncode == 0, "exit %s" % run.returncode)
time.sleep(5)

alive = decoy.poll() is None and decoy_seen() == [decoy.pid]
rec("the decoy with the same name outside the install folder is still alive, same pid", alive,
    "pid %s, seen %s, poll %s" % (decoy.pid, decoy_seen(), decoy.poll()))
real_after = under(D, procs())
rec("nothing from the install folder is still running", not real_after, str(real_after[:6]))
rec("the copy under the install folder was running before the installer and is gone after",
    bool(real_before) and not real_after,
    "before: %s after: %s" % (str(real_before[:2]), str(real_after[:2])))

try:
    decoy.kill()
except Exception:
    pass
shutil.rmtree(decoy_dir, ignore_errors=True)

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
