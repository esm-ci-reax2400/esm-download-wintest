"""Single-video send path as the extension does it: POST /download with the
browser cookie string, real yt-dlp.exe, real file on disk."""
import json, os, sys, time, urllib.request
D = os.environ["ESM_DIR"]; sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
res = []
def rec(n, ok, note=""):
    res.append(ok); print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)
def call(m, u, b=None):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read().decode() or "{}")
T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm yt")
os.makedirs(T, exist_ok=True)

def run(name, url, cookie, referer="", wait=240):
    # nothing starts by itself any more: this asks for "download now" the way the app does
    j = call("POST", "/download", {"url": url, "format": "best", "dir": T, "cookie": cookie, "referer": referer, "start": "now"})
    job = j["job"]; t0 = time.time(); st = {}
    while time.time() - t0 < wait:
        time.sleep(3)
        jobs = {x["job"]: x for x in call("GET", "/download/jobs")["jobs"]}
        st = jobs.get(job, {})
        if st.get("status") in ("finished", "error", "cancelled"): break
    p = st.get("path", "")
    ok = st.get("status") == "finished" and p and os.path.isfile(p) and os.path.getsize(p) > 0
    rec(name, ok, "%s %s %s" % (st.get("status"), (st.get("reason") or st.get("error") or "")[:160], os.path.getsize(p) if ok else ""))
    return st

PT = "https://video.blender.org/w/4f9qYWd4X5gE1Ffr2knZGL"
run("single video with browser cookies string (PeerTube)", PT, "a=b; c=d", PT)
run("single video without cookies (PeerTube)", PT, "")
# informational: a real YouTube watch URL with a cookie string like the extension sends
yt = run("single YouTube watch URL via extension path (info)", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
         "CONSENT=YES+1; PREF=f6=40000000", "https://www.youtube.com/watch?v=jNQXAC9IVRw")
print("\n%d/%d passed" % (sum(res), len(res)))
sys.exit(0)
