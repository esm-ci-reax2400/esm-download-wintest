"""Stage B and C checks on real Windows: the download log, the automatic SHA-256,
the hourly quota, the series name template and the automatic next episode.

Every check uses the real helper and the real engine. The .exe for the checksum check
is served from a local HTTP server started by this test, so nothing leaves the machine.
"""
import hashlib, http.server, json, os, socket, sys, threading, time, urllib.request

D = os.environ["ESM_DIR"]
H = "http://127.0.0.1:6801"
T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm stage")
os.makedirs(T, exist_ok=True)
res = []


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def sec():
    return open(os.path.join(D, "scripts", "secret.txt")).read().strip()


def call(m, u, b=None, t=60):
    h = {"Content-Type": "application/json", "X-ESM-Token": sec()}
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m, headers=h)
    try:
        return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode()[:200]}
    except Exception as e:
        return {"_err": str(e)[:200]}


def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "s", "method": m, "params": ["token:" + sec()] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=40).read())


def waiting():
    try:
        return rpc("aria2.tellWaiting", [0, 200, ["gid", "status", "files", "dir"]])["result"]
    except Exception:
        return []


def stopped():
    try:
        return rpc("aria2.tellStopped", [0, 200, ["gid", "status", "files", "dir", "errorMessage"]])["result"]
    except Exception:
        return []


def active():
    try:
        return rpc("aria2.tellActive", [["gid", "status", "files", "dir"]])["result"]
    except Exception:
        return []


def wait_done(gid, seconds=90):
    for _ in range(seconds):
        time.sleep(1)
        for d in active() + waiting():
            if d.get("gid") == gid:
                break
        else:
            for d in stopped():
                if d.get("gid") == gid:
                    return d.get("status")
            return "gone"
    return "timeout"


# ---- a tiny local server so the .exe checksum check needs no outside host
class Q(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b"MZ" + os.urandom(4096) + b"ESM-TEST-EXE"
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


s = socket.socket()
s.bind(("127.0.0.1", 0))
PORT = s.getsockname()[1]
s.close()
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Q)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
EXE_URL = "http://127.0.0.1:%d/Sample-Installer.exe" % PORT
EXPECT_SHA = None

# ---- 1. the automatic checksum for an installer
gid = rpc("aria2.addUri", [[EXE_URL], {"dir": T, "out": "Sample-Installer.exe"}])["result"]
st = wait_done(gid)
time.sleep(6)          # the helper computes the hash in its own thread
cs = call("GET", "/checksum?gid=" + gid)
p = os.path.join(T, "Sample-Installer.exe")
EXPECT_SHA = hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else ""
rec("the installer downloaded", st == "complete" and os.path.exists(p), "%s %s" % (st, p))
rec("the SHA-256 was computed and matches the file on disk", cs.get("sha256") == EXPECT_SHA and bool(EXPECT_SHA),
    json.dumps({"got": (cs.get("sha256") or "")[:16], "want": EXPECT_SHA[:16]}))

# ---- 2. the download log holds the finished download and the checksum line
lg = call("GET", "/log?n=200")
lines = lg.get("lines") or []
joined = "\n".join(lines)
rec("the log records the finished download", "Sample-Installer.exe" in joined and "complete" in joined,
    "%d lines" % len(lines))
rec("the log carries the checksum line", "sha256" in joined and EXPECT_SHA[:16] in joined, "sha256 line present")

# ---- 3. the hourly quota pauses everything when the allowance is used
call("POST", "/settings", {"quotaMB": "1"})
gq = rpc("aria2.addUri", [["https://proof.ovh.net/files/10Mb.dat"], {"dir": T, "out": "Quota-Test.dat", "max-download-limit": "500K"}])["result"]
paused_seen = False
for _ in range(40):
    time.sleep(2)
    qs = call("GET", "/quota")
    if qs.get("paused"):
        paused_seen = True
        break
rec("the quota pauses the engine once the hour's allowance is used",
    paused_seen and call("GET", "/quota").get("paused") is True,
    json.dumps(call("GET", "/quota")))
rec("the quota says how much it used and when it resets",
    float(call("GET", "/quota").get("usedMB") or 0) >= 1.0 and call("GET", "/quota").get("resetsAt"),
    json.dumps(call("GET", "/quota")))
call("POST", "/settings", {"quotaMB": "0"})
rpc("aria2.unpauseAll", [])
time.sleep(2)
try:
    rpc("aria2.remove", [gq])
except Exception:
    pass

# ---- 4. the series name template, applied when a batch adds an episode
# the base folder is shared with every later suite, so what was here before is kept and put
# back at the end: it was left as this suite's temp folder, and pageadd, nonascii and ui all
# then wrote or were refused relative to it
_BASE_BEFORE = (call("GET", "/settings").get("settings") or {}).get("baseDir", "")
call("POST", "/settings", {"seriesTemplate": "{show} S01E{ep2}", "baseDir": T})
b = call("POST", "/batchadd", {"items": [{"url": "https://proof.ovh.net/files/1Mb.dat", "name": "Example Show Ep 3.mp4"}],
                               "folder": "Example Show", "start": False})
names = []
for w in waiting():
    f = (w.get("files") or [{}])[0]
    names.append(os.path.basename(f.get("path") or ""))
rec("the series template renames the episode on add",
    any(n == "Example Show S01E03.mp4" for n in names), str(names)[:160])
# a name with no episode number must be left alone
b2 = call("POST", "/batchadd", {"items": [{"url": "https://proof.ovh.net/files/1Mb.dat", "name": "Example Show Trailer.mp4"}],
                                "folder": "Example Show", "start": False})
names2 = [os.path.basename(((w.get("files") or [{}])[0]).get("path") or "") for w in waiting()]
rec("a name with no episode number is kept as it is",
    any(n == "Example Show Trailer.mp4" for n in names2), str(names2)[:160])

# ---- 5. automatic next episode: the next waiting file in the same folder starts itself
call("POST", "/settings", {"seriesTemplate": "", "autoNext": "1", "waitSlots": "0"})
rpc("aria2.unpauseAll", [])
for _ in range(60):
    if len(active()) <= 3:
        break
    time.sleep(1)
folder = os.path.join(T, "Auto Next")
os.makedirs(folder, exist_ok=True)
g1 = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"], {"dir": folder, "out": "Ep1.mp4", "pause": "true"}])["result"]
g2 = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"], {"dir": folder, "out": "Ep2.mp4", "pause": "true"}])["result"]
rpc("aria2.unpause", [g1])
st1 = wait_done(g1, 150)
time.sleep(8)
st2 = "gone"
for d in active() + waiting() + stopped():
    if d.get("gid") == g2:
        st2 = d.get("status")
_ep1 = {}
for d in active() + waiting() + stopped():
    if d.get("gid") == g1:
        _ep1 = d
rec("the next episode started by itself after the first finished",
    st1 == "complete" and st2 in ("active", "complete"),
    "ep1 %s%s, ep2 %s" % (st1, (" (" + str(_ep1.get("errorMessage"))[:120] + ")") if _ep1.get("errorMessage") else "", st2))
call("POST", "/settings", {"autoNext": "0", "waitSlots": "1"})
call("POST", "/settings", {"baseDir": _BASE_BEFORE})

# ---- 6. the log is readable and honest about a failure
try:
    rpc("aria2.addUri", [["https://proof.ovh.net/files/does-not-exist-xyz.dat"], {"dir": T, "out": "Missing.dat", "max-tries": "1"}])
except Exception:
    pass
time.sleep(25)
joined2 = "\n".join(call("GET", "/log?n=200").get("lines") or [])
rec("a failed download is written to the log with a reason", "error" in joined2, joined2[-160:].replace("\n", " | "))

httpd.shutdown()
print("\n%d/%d passed" % (sum(1 for _, ok in res if ok), len(res)))
sys.exit(0 if all(ok for _, ok in res) else 1)
