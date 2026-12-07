"""The round-3 points that are cheap to prove on a runner: B27, B29, C14 and the session
audit (B13). Each check fails the job, so a regression cannot pass silently."""
import json, os, sys, time, urllib.request, urllib.error

BASE = "http://127.0.0.1:6801"
ROOT = os.environ.get("ESM_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
SECRET = open(os.path.join(ROOT, "scripts", "secret.txt"), encoding="ascii").read().strip()
FAILED = []

def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + ((" - " + extra) if extra else ""))
    if not ok:
        FAILED.append(name)

def get(path, origin=None, token=None):
    req = urllib.request.Request(BASE + path)
    if origin:
        req.add_header("Origin", origin)
    if token:
        req.add_header("X-ESM-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)

st, body, hdrs = get("/app/version", origin="https://evil.example")
check("B27 /app/version answers a cross-origin caller with a state, not a path",
      st == 200 and "installer" not in body and ROOT.lower() not in body.lower(), body[:160])
st, body, _ = get("/app/version", origin="https://evil.example", token=SECRET)
check("B27 the same route still gives the secret holder what it needs", st == 200)

st, body, hdrs = get("/")
cc = (hdrs.get("Cache-Control") or "").lower()
check("B29 the page that injects the secret says no-store", "no-store" in cc, cc or "(no header)")

# /app/version does not carry EXT_SEEN, so comparing it could never fail. /settings does:
# a tokenless POST that claims an extension version must leave that field exactly as it was.
before = get("/settings", token=SECRET)[1]
check("C14 the compared route really carries extVersion",
      "extVersion" in before, before[:160])
try:
    req = urllib.request.Request(BASE + "/settings", data=b"{}", method="POST")
    req.add_header("X-ESM-Ext", "99.99.99")
    urllib.request.urlopen(req, timeout=10)
except urllib.error.HTTPError:
    pass
after = get("/settings", token=SECRET)[1]
check("C14 an unauthenticated POST changes nothing", before == after,
      "before=%s after=%s" % (before[:120], after[:120]))
# and the same field does change when the token is presented, so the comparison above is
# looking at something that can move
try:
    req = urllib.request.Request(BASE + "/settings", data=b"{}", method="POST")
    req.add_header("X-ESM-Ext", "99.99.99")
    req.add_header("X-ESM-Token", SECRET)
    urllib.request.urlopen(req, timeout=10)
except urllib.error.HTTPError:
    pass
with_token = get("/settings", token=SECRET)[1]
check("C14 with the token the same field does move (so the check can fail)",
      with_token != before, "with_token=%s" % with_token[:120])
# put it back, so a later test does not see the fake extension version this one planted
try:
    was = json.loads(before).get("extVersion") or ""
    shipped_before = json.loads(before).get("extShipped") or was
except Exception:
    was, shipped_before = "", ""
# the helper reads a version out of this header and cannot be told to forget one, so an empty
# previous value cannot be written back: the shipped version is the true value to restore to
back_to = was or shipped_before
try:
    req = urllib.request.Request(BASE + "/settings", data=b"{}", method="POST")
    req.add_header("X-ESM-Ext", back_to)
    req.add_header("X-ESM-Token", SECRET)
    urllib.request.urlopen(req, timeout=10)
except urllib.error.HTTPError:
    pass
restored = get("/settings", token=SECRET)[1]
try:
    r_now = json.loads(restored).get("extVersion")
    shipped = json.loads(restored).get("extShipped")
except Exception:
    r_now, shipped = None, None
# before this test ran the value was "" (no extension has ever reported in), and the helper
# cannot be told to clear it: the header it reads carries a version or nothing. So the state is
# put back to the shipped version, which is a true value, and the check says which one it is.
check("C14 the extension version was put back to the shipped one afterwards",
      r_now == shipped, "extVersion=%r extShipped=%r" % (r_now, shipped))

def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                       "params": ["token:" + SECRET] + params}).encode()
    req = urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=body)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())

# the file really lands next to the install folder: root is %LOCALAPPDATA%\ESM-Download and
# out is ..\esm-outside-check.txt, so the target is %LOCALAPPDATA%\esm-outside-check.txt
def points_at(paths, target):
    # aria2 reports a path as "<dir>\..\<name>", so ".." is resolved before comparing: the
    # old version compared the unresolved string and called the same file two different paths
    t = os.path.normpath(str(target)).replace("\\", "/").lower()
    return any(t in os.path.normpath(str(x)).replace("\\", "/").lower() for x in paths)

outside = os.path.join(os.environ["LOCALAPPDATA"], "esm-outside-check.txt")
gid = rpc("aria2.addUri", [["http://127.0.0.1:1/nothing"],
                           {"dir": ROOT, "out": "..\\esm-outside-check.txt"}]).get("result")
# what aria2 itself says the destination is, read back from the engine, before the audit runs:
# without this the plant could be a path that never left the folder and every later check
# would pass for the wrong reason
planted = ""
try:
    st0 = rpc("aria2.tellStatus", [gid, ["files", "dir", "status"]]).get("result") or {}
    planted = ((st0.get("files") or [{}])[0] or {}).get("path") or ""
except Exception as e:
    planted = ""
check("B13 the planted job's own reported path is the outside one",
      points_at([planted], outside),
      "planted=%r expected=%r" % (planted, outside))
# a job that is inside the roots and still running: the audit must leave it alone, and "still
# there" is not enough - it has to be ACTIVE afterwards, not merely present as a record.
# The link never answers (a non-routable address), so the job stays active and writes nothing.
# ROOT is the install folder and is NOT a download root - a job there is correctly flagged,
# which is how this check first failed. The job that must be left alone goes in the default
# download folder.
DLROOT = os.path.join(os.environ["USERPROFILE"], "Downloads", "ESM Download")
inside_gid = rpc("aria2.addUri", [["http://10.255.255.1/esm-inside-check.bin"],
                                 {"dir": DLROOT, "out": "esm-inside-check.bin"}]).get("result")
time.sleep(1)
st, body, _ = get("/audit", token=SECRET)
try:
    audit = json.loads(body)
except Exception:
    audit = {}
check("B13 the audit reports what it checked", isinstance(audit.get("checked"), int),
      "checked=%s probe=%s moved=%s roots=%s paths=%s flagged=%s errors=%s"
      % (audit.get("checked"), audit.get("probe"), audit.get("moved"), audit.get("roots"),
         audit.get("paths"), audit.get("flagged"), audit.get("errors")))
# the property that matters is that no live queue entry still points outside the roots.
# tellStopped is deliberately left out: a paused or stopped job keeps the same path in its
# record after the audit stops it, so including it would assert something that is not true by
# design rather than something that is wrong.
live = []
for method, args in (("aria2.tellActive", [["files"]]),
                     ("aria2.tellWaiting", [0, 1000, ["files"]])):
    try:
        for it in (rpc(method, args).get("result") or []):
            for f in (it.get("files") or []):
                if f.get("path"):
                    live.append(f["path"])
    except Exception as e:
        live.append("CALL FAILED %s: %s" % (method, e))

# a check that cannot fail is not a check: this one is proved to detect the very path it hunts
check("B13 the matcher can fail (negative control)",
      points_at([outside], outside) is True and points_at(["C:/elsewhere/x.txt"], outside) is False)
check("B13 no live queue entry still points outside the download folders",
      points_at(live, outside) is False, "outside=%s live=%s" % (outside, live[:6]))
# the audit has to have seen it: a clean queue alone would also be true if the plant never
# reached the engine, so the report is asserted to name the path it stopped
flagged = audit.get("flagged") or []
check("B13 the audit names the path it flagged", points_at(flagged, outside),
      "flagged=%s" % (flagged[:4],))
active = [it.get("gid") for it in (rpc("aria2.tellActive", [["gid"]]).get("result") or [])]
check("B13 a job inside the roots is still ACTIVE after the audit",
      inside_gid in active, "inside gid %r active %r" % (inside_gid, active[:6]))

# leave the queue as it was found: the stopped record and the inside job go
for g in (gid, inside_gid):
    if not g:
        continue
    for method in ("aria2.forceRemove", "aria2.removeDownloadResult"):
        try:
            rpc(method, [g])
        except Exception:
            pass

def post(path, obj):
    req = urllib.request.Request(BASE + path, data=json.dumps(obj).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-ESM-Token", SECRET)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")

# B34: a paused job with an outside destination must not be resumable into that path. Logging
# it and leaving it in the queue would make it a button; the audit takes it out, and the resume
# route the window uses refuses while it points there.
paused_gid = rpc("aria2.addUri", [["http://127.0.0.1:1/esm-paused-outside.txt"],
                                 {"dir": ROOT, "out": "..\\esm-paused-outside.txt",
                                  "pause": "true"}]).get("result")
time.sleep(1)
paused_path = os.path.join(os.environ["LOCALAPPDATA"], "esm-paused-outside.txt")
try:
    st_p = rpc("aria2.tellStatus", [paused_gid, ["status", "files", "dir", "out"]]).get("result") or {}
    rec_path = ((st_p.get("files") or [{}])[0] or {}).get("path") or ""
except Exception:
    rec_path = ""
check("B34 the paused plant really points outside the roots",
      points_at([rec_path], paused_path), "planted=%r expected=%r" % (rec_path, paused_path))
get("/audit", token=SECRET)
time.sleep(1)
def waiting_gids():
    return [it.get("gid") for it in
            (rpc("aria2.tellWaiting", [0, 1000, ["gid", "status"]]).get("result") or [])]

gone = False
try:
    rpc("aria2.tellStatus", [paused_gid, ["status"]])
except Exception as e:
    gone = "not found" in str(e).lower() or "gid" in str(e).lower()
not_waiting = paused_gid not in waiting_gids()
check("B34 a paused job outside the roots is no longer waiting, so it cannot be resumed",
      not_waiting, "waiting: %s gone: %s" % (waiting_gids()[:5], gone))
st2, body2 = post("/win/act", {"src": "aria", "id": paused_gid, "op": "resume"})
try:
    j2 = json.loads(body2)
except Exception:
    j2 = {}
check("B34 resume refuses it and names the folder",
      j2.get("ok") is False and points_at([str(j2.get("error") or "")], paused_path),
      "status %s body %s" % (st2, body2[:200]))
check("B34 nothing was written at the outside path", not os.path.exists(paused_path), paused_path)
try:
    rpc("aria2.removeDownloadResult", [paused_gid])
except Exception:
    pass

print("")
# the planted job goes away with its file: a paused row pointing outside the download folders
# is exactly what the audit exists to find, so leaving it behind makes every later suite that
# runs the audit or counts queue entries see a plant it did not make
for _g in (gid,):
    try:
        rpc("aria2.remove", [_g])
    except Exception:
        pass
    try:
        rpc("aria2.removeDownloadResult", [_g])
    except Exception:
        pass
try:
    if os.path.exists(outside):
        os.remove(outside)
except OSError:
    pass

print("round3: %d failed" % len(FAILED))
sys.exit(1 if FAILED else 0)
