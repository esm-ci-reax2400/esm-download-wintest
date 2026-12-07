"""The build-behaviour checks, run against whatever build is installed.

In the old-build job this file has to go red: each check is a rule the 1.2.11 build breaks, so a
green run here would mean the check is not testing anything. The two functions come from
tests/probes.py, the same code the owning suites run on the new build.
"""
import json, os, subprocess, sys, time, urllib.request
import probes

D = os.environ["ESM_DIR"]
H = "http://127.0.0.1:6801"
try:
    sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
except OSError:
    sec = ""
res = []


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def hcall(m, u, b=None):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=40).read().decode() or "{}")


def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "o", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())


def pids(pattern):
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*%s*' "
                              "-and $_.ProcessId -ne $PID } | "
                              "Select-Object -ExpandProperty ProcessId" % pattern],
                             capture_output=True, text=True, timeout=60).stdout
        return [int(x) for x in out.split() if x.strip().isdigit()]
    except Exception:
        return []


def pids_by_path(name):
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and "
          "$_.ExecutablePath.StartsWith('%s', 'OrdinalIgnoreCase') -and $_.Name -eq '%s' } | "
          "Select-Object -ExpandProperty ProcessId" % (D.replace("'", "''"), name))
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=60).stdout
        return [int(x) for x in out.split() if x.strip().isdigit()]
    except Exception:
        return []


def stop():
    # three passes: one kill is not enough when something brings the helper back, and the suite
    # after this one must not inherit a half-stopped app
    for _ in range(3):
        for p in pids(os.path.join(D, "scripts", "esm-helper.py")):
            subprocess.run(["taskkill", "/PID", str(p), "/F"], capture_output=True)
        for nm in ("ESM-Download.exe", "aria2c.exe"):
            for p in pids_by_path(nm):
                subprocess.run(["taskkill", "/PID", str(p), "/F"], capture_output=True)
        time.sleep(2)
        if not running_from_install():
            break
    time.sleep(1)


def running_from_install():
    rows = []
    for nm in ("ESM-Download.exe", "aria2c.exe"):
        rows += [(p, nm) for p in pids_by_path(nm)]
    rows += [(p, "esm-helper.py") for p in pids(os.path.join(D, "scripts", "esm-helper.py"))]
    return rows


def start():
    subprocess.Popen([os.path.join(D, "ESM-Download.exe")], cwd=D, close_fds=True)
    for _ in range(60):
        time.sleep(2)
        try:
            urllib.request.urlopen(H + "/app/version", timeout=2).read()
            return True
        except Exception:
            continue
    return False


T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm oldproof")
os.makedirs(T, exist_ok=True)
try:
    _s = hcall("GET", "/settings")
    _before = (_s.get("settings") or _s or {}).get("baseDir", "")
    hcall("POST", "/settings", {"baseDir": T})
except Exception as e:
    _before = ""
    rec("this build answers /settings", False, str(e)[:140])

try:
    probes.audit_keeps_live_job_in_root(hcall, rpc, rec, os.path.join(T, "audit"))
except Exception as e:
    rec("a live job inside the declared download folder survives a session audit pass", False,
        "the check could not run on this build: %s" % str(e)[:140])

# The audit check above needed T to be a download root. The plant check needs the opposite:
# its folder has to be outside every root, or the launcher is right to keep the entry and the
# check reports a replay that never happened (that is exactly what it did on run 47864013528:
# baseDir was still T, so T\plant was inside a declared folder). Put the setting back first.
try:
    hcall("POST", "/settings", {"baseDir": _before})
except Exception:
    pass

try:
    probes.session_plant_absent(rpc, rec, stop, start, os.path.join(D, "scripts", "sessions.txt"),
                                os.path.join(T, "plant"), still_running=running_from_install)
except Exception as e:
    rec("a planted job outside the folders is not in the queue after the restart", False,
        "the check could not run on this build: %s" % str(e)[:140])

try:
    hcall("POST", "/settings", {"baseDir": _before})
except Exception:
    pass

print("\n%d/%d passed" % (sum(1 for _, ok in res if ok), len(res)))
sys.exit(0 if all(ok for _, ok in res) else 1)
