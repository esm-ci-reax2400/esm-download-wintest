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
PY_EXE = os.path.join(D, "bin", "python", "python.exe")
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


if not os.path.isfile(PY_EXE):
    rec("the installed python is there to build a decoy from", False, PY_EXE)
    sys.exit(1)
if not os.path.isfile(INSTALLER):
    rec("the installer is in the checkout", False, INSTALLER)
    sys.exit(1)

decoy_dir = os.path.join(tempfile.gettempdir(), "esm-decoy")
shutil.rmtree(decoy_dir, ignore_errors=True)
os.makedirs(decoy_dir, exist_ok=True)
decoy_exe = os.path.join(decoy_dir, "ESM-Download.exe")
shutil.copy2(PY_EXE, decoy_exe)
decoy = subprocess.Popen([decoy_exe, "-c", "import time; time.sleep(300)"])
time.sleep(3)
rec("the decoy is running", decoy.poll() is None, "pid %s" % decoy.pid)

# the real copy, started the way a user starts it
real = subprocess.Popen([os.path.join(D, "ESM-Download.exe"), "--minimized"])
time.sleep(12)
real_before = under(D, procs())
rec("the real copy is running before the installer", bool(real_before), str(real_before[:4]))

run = subprocess.run([INSTALLER, "/S"], capture_output=True, text=True)
rec("the installer ran silently", run.returncode == 0, "exit %s" % run.returncode)
time.sleep(5)

alive = decoy.poll() is None
rec("the decoy with the same name outside the install folder is still alive", alive,
    "exit code %s" % decoy.poll())
real_after = under(D, procs())
rec("nothing from the install folder is still running", not real_after, str(real_after[:6]))

try:
    decoy.kill()
except Exception:
    pass
shutil.rmtree(decoy_dir, ignore_errors=True)

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
