"""Single-video send path exactly as the extension does it.

The extension does not post a raw cookie: it hands the tab's cookie list to /session, gets an
opaque token back, and posts the job with that token (extension-chrome/background.js:172-174).
This suite used to post {"cookie": ...} to /download, a field that route ignores on purpose -
so it proved nothing about cookies and would have stayed green if the whole session path broke.
"""
import json, os, re, sys, time, urllib.error, urllib.request

D = os.environ["ESM_DIR"]
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
res = []
skips = []


def skip(n, note=""):
    # not a pass, not a failure: a check that could not run is counted on its own line.
    skips.append(n); print("SKIP " + n + (" - " + note if note else ""), flush=True)


def hostside(txt):
    """The merge needs ffmpeg, and a runner without one makes the app fetch it from a
    third-party host. That host answering 5xx or not resolving is somebody else's uptime,
    not our send path, so it is a SKIP with the status printed - never a FAIL, never a pass."""
    t = str(txt or "")
    if "could not download the ffmpeg tool it needs" not in t:
        return False
    if re.search(r"HTTP Error (5\d\d|429)", t):
        return True
    return any(w in t for w in ("name or service not known", "Temporary failure in name resolution",
                                "Connection refused", "timed out"))


def rec(n, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)


def call(m, u, b=None):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=60).read().decode() or "{}")
    except urllib.error.HTTPError as e:
        # a 400 is an answer, not a crash. The helper says why in the body, and this suite has
        # to print that reason: a traceback here said nothing about what the app did.
        body = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(body or "{}")
        except Exception:
            j = {}
        if not j.get("error"):
            j["error"] = "HTTP %s: %s" % (e.code, body[:200])
        return j


T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm yt")
os.makedirs(T, exist_ok=True)
PT = "https://video.blender.org/w/4f9qYWd4X5gE1Ffr2knZGL"
COOKIES = [{"name": "a", "value": "b", "domain": "video.blender.org", "path": "/",
            "secure": True, "hostOnly": False},
           {"name": "c", "value": "d", "domain": "video.blender.org", "path": "/",
            "secure": True, "hostOnly": False}]


def set_login(on):
    call("POST", "/settings", {"browserLogin": "1" if on else "0"})


def session_for(url, cookies):
    return call("POST", "/session", {"url": url, "cookies": cookies}).get("token") or ""


def run(name, url, cookies, referer="", wait=240, count=True):
    # the extension's own path: cookie list -> /session -> token -> /download
    tok = session_for(url, cookies) if cookies else ""
    body = {"url": url, "format": "best", "dir": T, "referer": referer, "start": "now"}
    if tok:
        body["session"] = tok
    j = call("POST", "/download", body)
    job = j.get("job") or ""
    if not job:
        line = "the helper did not start a job: " + str(j.get("error") or j)[:200]
        if count:
            rec(name, False, line)
        else:
            print("INFO-failed " + name + " - " + line, flush=True)
        return {}
    t0 = time.time()
    st = {}
    while job and time.time() - t0 < wait:
        time.sleep(3)
        jobs = {x["job"]: x for x in call("GET", "/download/jobs")["jobs"]}
        st = jobs.get(job, {})
        if st.get("status") in ("finished", "error", "cancelled"):
            break
    p = st.get("path", "")
    ok = st.get("status") == "finished" and p and os.path.isfile(p) and os.path.getsize(p) > 0
    line = "%s %s %s" % (st.get("status"), (st.get("detail") or st.get("reason") or st.get("error") or "")[:160],
                         os.path.getsize(p) if ok else "")
    if count and not ok and hostside(line):
        skip(name, line)
    elif count:
        rec(name, ok, line)
    else:
        print(("INFO " if ok else "INFO-failed ") + name + " - " + line, flush=True)
    return st


# this suite downloads into its own temp folder, so that folder has to be a download root.
# A video folder left by an earlier suite makes every other folder "outside the download
# folders" and /download answers 400 before a job exists - which is what this suite was
# crashing on in both orders.
call("POST", "/settings", {"videoDir": T})

# the session path only answers while the browser-login switch is on, which is how the
# extension's own handoff works: no switch, no token, and the job would carry no cookie at all
set_login(True)
tok = session_for(PT, COOKIES)
rec("the extension's cookie list becomes a session token", bool(tok), "token length %d" % len(tok))
run("single video with a browser session (PeerTube)", PT, COOKIES, PT)
set_login(False)
run("single video without cookies (PeerTube)", PT, "")
# informational: a real YouTube watch URL, the path the extension takes on YouTube
run("single YouTube watch URL via extension path (info)", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    [{"name": "CONSENT", "value": "YES+1", "domain": "youtube.com", "path": "/",
      "secure": True, "hostOnly": False}], "https://www.youtube.com/watch?v=jNQXAC9IVRw", count=False)

call("POST", "/settings", {"videoDir": ""})

print("\n%d failed of %d | %d skipped" % (sum(1 for r in res if not r), len(res), len(skips)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
