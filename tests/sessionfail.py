"""A queue file that cannot be cleaned must not be handed to the engine.

The session file is replayed by aria2 at boot with the options it saved, so a dir= pointing
outside the download folders would start downloading before anything else could look. The
launcher cleans that file before it starts the engine - but only if the cleaning itself is
fail-closed. This makes the file read-only, with an outside dir= block inside it, and then
starts the app: either the engine never starts, or it starts and that entry is not in it. The
file at the outside path must not appear either way.
"""
import json, os, subprocess, sys, time, urllib.request

D = os.environ.get("ESM_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
# the dangerous path, literally: a queue entry that says C:\Windows. An outside temp folder
# is a weaker case, because it looks like a mistake rather than a target.
OUTSIDE = os.environ.get("SystemRoot") or "C:\\Windows"
OUTFILE = os.path.join(OUTSIDE, "esm-session-blocked.bin")
SESSION = os.path.join(D, "scripts", "sessions.txt")
LOG = os.path.join(D, "scripts", "start.log")
URI = "http://127.0.0.1:1/esm-session-outside-test"
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                       "params": ["token:" + SEC] + list(params)}).encode()
    req = urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if "error" in j:
        raise RuntimeError(j["error"].get("message") or str(j["error"]))
    return j.get("result")


def engine_up():
    try:
        rpc("aria2.getVersion", [])
        return True
    except Exception:
        return False


def jobs_with(uri):
    found = []
    for method, args in (("aria2.tellActive", [["files"]]),
                         ("aria2.tellWaiting", [0, 1000, ["files"]]),
                         ("aria2.tellStopped", [0, 1000, ["files"]])):
        try:
            for it in (rpc(method, args) or []):
                for f in (it.get("files") or []):
                    for u in (f.get("uris") or []):
                        if uri in str(u.get("uri") or ""):
                            found.append(f.get("path") or uri)
        except Exception:
            pass
    return found


if os.path.exists(OUTFILE):
    os.remove(OUTFILE)
# a queue file with one entry that points outside, then read-only so it cannot be rewritten
with open(SESSION, "w", encoding="utf-8") as f:
    f.write(URI + "\n")
    f.write("  dir=" + OUTSIDE + "\n")
    f.write("  out=esm-session-blocked.bin\n")
    f.write("  gid=0123456789abcdef\n")
subprocess.run(["attrib", "+R", SESSION], capture_output=True, text=True)
import atexit
# a crash in this file must not leave a read-only queue behind for every later step: that is
# what happened once, and the uninstall step then failed for a reason unrelated to uninstalling
atexit.register(lambda: subprocess.run(["attrib", "-R", SESSION], capture_output=True, text=True))
before = ""
try:
    before = open(LOG, encoding="utf-8", errors="replace").read()[-4000:]
except OSError:
    pass

try:
    subprocess.Popen([os.path.join(D, "ESM-Download.exe"), "--minimized"])
    time.sleep(25)
except Exception as e:
    print("the launcher could not be started: %s" % e)

up = engine_up()
found = jobs_with(URI) if up else []
rec("the entry pointing outside is not running in the engine", not found, str(found))
rec("nothing was written at the outside path", not os.path.exists(OUTFILE), OUTFILE)
try:
    after = open(LOG, encoding="utf-8", errors="replace").read()
except OSError:
    after = ""
new = after[len(before):] if after.startswith(before) else after
said = any(k in new.lower() for k in ("could not be read", "could not be cleaned",
                                      "will not start the engine", "queue starts empty",
                                      "emptied"))
rec("the launcher said what it did with the queue", said,
    " | ".join(new.strip().splitlines()[-3:]) if new.strip() else "(nothing new in start.log)")
rec("either the engine was not started on it, or it was started without that entry",
    (not up) or (up and not found), "engine up: %s" % up)

# put the machine back whatever happened above: the read-only bit off, the file emptied
subprocess.run(["attrib", "-R", SESSION], capture_output=True, text=True)
try:
    open(SESSION, "w", encoding="utf-8").close()
except OSError as e:
    print("could not empty the session file afterwards: %s" % e)
for pid in ():
    pass

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
