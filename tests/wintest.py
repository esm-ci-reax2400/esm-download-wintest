import json, os, re, sys, time, urllib.request, hashlib, subprocess
D = os.environ["ESM_DIR"]
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
res = []
skips = []


def skip(name, note=""):
    # a check that could not run is not a pass and not a failure: it is counted on its own
    # line so a red job never gets trained to read as normal, and a green one never hides it.
    skips.append(name); print("SKIP " + name + (" - " + note if note else ""), flush=True)


def hostside(txt):
    """True when the app's own words say a third-party host answered 5xx or did not resolve.

    The merge needs ffmpeg; on a runner without one the app fetches it from a third-party
    host. That host being down is somebody else's uptime, not our merge path - so it is a
    SKIP with the status printed, never a FAIL and never a pass."""
    t = str(txt or "")
    if "could not download the ffmpeg tool it needs" not in t:
        return False
    if re.search(r"HTTP Error (5\d\d|429)", t):
        return True
    return any(w in t for w in ("name or service not known", "Temporary failure in name resolution",
                                "Connection refused", "timed out"))


def rec(name, ok, note=""):
    res.append((name, ok)); print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)
def call(m, u, b=None, t=30):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:200]}
def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "x", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())
st = call("GET", "/settings")
_sv = (st.get("settings") if isinstance(st.get("settings"), dict) else st) or {}
rec("browser login is off on a fresh install", _sv.get("browserLogin") is False, "browserLogin=%r" % (_sv.get("browserLogin"),))
v = call("GET", "/app/version"); rec("helper version", bool(v.get("version")) and str(v.get("version")).count(".") == 2, str(v.get("version")))
a = call("GET", "/appurl"); rec("appurl windows paths", "\\" in str(a.get("install")), str(a.get("install")))
y = call("GET", "/ytdlp/status"); rec("yt-dlp status", "yt-dlp" in json.dumps(y), json.dumps(y)[:120])
dl = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm dl test"); os.makedirs(dl, exist_ok=True)
# aria2 real download in a path with a space
g = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"], {"dir": dl}])["result"]
for _ in range(30):
    time.sleep(1)
    s = rpc("aria2.tellStatus", [g, ["status", "completedLength", "files"]])["result"]
    if s["status"] in ("complete", "error"): break
f = os.path.join(dl, "1Mb.dat")
rec("aria2 download 1 MB to path with space", s["status"] == "complete" and os.path.exists(f) and os.path.getsize(f) == 1048576, s["status"])
# video download through yt-dlp.exe (PeerTube, public)
# the window records the folder the user chose before it starts the job; the test does the
# same, so this walks the path a person walks instead of one the helper would refuse
call("POST", "/settings", {"videoDir": dl})
j = call("POST", "/download", {"url": "https://video.blender.org/w/4f9qYWd4X5gE1Ffr2knZGL", "format": "bv*[height<=360]+ba/b[height<=360]/w", "dir": dl, "start": "now"})
job = j.get("job"); rec("video job accepted", bool(job), str(j)[:150])
last = {}
for _ in range(150):
    time.sleep(2)
    jobs = call("GET", "/download/jobs").get("jobs", [])
    last = next((x for x in jobs if x["job"] == job), {})
    if last.get("status") in ("finished", "error", "cancelled"): break
p = last.get("path") or ""
# the reason goes into the line: an error with no text is exactly what a dead output reader
# used to leave behind, and a FAIL that says only "error" cannot tell anyone which it was
_why = "%s %s %s | %s" % (last.get("status"), p, last.get("size"), (last.get("detail") or last.get("raw") or "")[:220])
if hostside(_why):
    skip("yt-dlp.exe video download finished", _why)
else:
    rec("yt-dlp.exe video download finished", last.get("status") == "finished" and os.path.exists(p) and os.path.getsize(p) > 100000, _why)
# progress window opens (browser app window)
w = call("POST", "/win/open", {"mode": "progress", "src": "aria", "id": g, "minimized": False}); rec("open progress window call", bool(w.get("ok", True)) and "_err" not in w, str(w)[:120])
time.sleep(3)
# open folder via explorer
o = call("POST", "/file/open", {"path": f, "how": "folder"}); rec("open folder call", "_err" not in o, str(o)[:120])
# refuses executables
o2 = call("POST", "/file/open", {"path": os.path.join(D, "ESM-Download.exe"), "how": "open"}); rec("open refuses exe", ("ok" in o2 and not o2.get("ok")) or "error" in o2 or "_err" in o2, str(o2)[:120])
# queues api
q = call("GET", "/queues"); rec("queues api", "_err" not in q, str(q)[:100])
# pause / remove through windows process kill
pr = subprocess.run(["tasklist"], capture_output=True, text=True).stdout
rec("aria2c.exe running", "aria2c.exe" in pr)
try:
    import ctypes
    from PIL import ImageGrab
except Exception:
    pass
print("SUMMARY", sum(1 for _, ok in res if ok), "passed of", len(res), "|", len(skips), "skipped")
sys.exit(0 if all(ok for _, ok in res) else 1)
