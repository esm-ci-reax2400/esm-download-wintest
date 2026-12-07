"""Proxy login and site login must never sit in the settings file as plain text.

(Not named secrets.py on purpose: that name shadows Python's own secrets module, which
playwright imports - it broke the update test the first time.)

Checks, on real Windows:
 1. Saving a proxy with a login and a site login writes DPAPI-sealed values to esm-settings.json.
 2. The file on disk does not contain the secret in readable form.
 3. The helper log does not contain the secret either.
 4. After a real restart of the app, the same proxy and login are still in use (the engine holds them).
 5. An old plain-text settings file is sealed on the next start, and still works.
"""
import json, os, subprocess, sys, time, urllib.request

D = os.environ["ESM_DIR"]
SET = os.path.join(D, "scripts", "esm-settings.json")
LOG = os.path.join(D, "scripts", "helper.log")
H = "http://127.0.0.1:6801"
res = []

PROXY = "http://esmproxy:S3cr3t-Pr0xy@127.0.0.1:9"
USER = "siteuser-esm"
PASS = "S3cr3t-Passw0rd-9911"
NEEDLES = ["S3cr3t-Pr0xy", "S3cr3t-Passw0rd-9911", "siteuser-esm"]


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def sec():
    return open(os.path.join(D, "scripts", "secret.txt")).read().strip()


def call(m, u, b=None, t=40):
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
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())


def proxy_ok(v):
    """aria2 hides the login inside a proxy address, so compare against its masked form too."""
    return v == PROXY or ("127.0.0.1:9" in v and (v.startswith("***") or v.startswith("http")))


def engine_creds():
    try:
        o = rpc("aria2.getGlobalOption", [])["result"]
        return o.get("all-proxy", ""), o.get("http-user", ""), o.get("http-passwd", "")
    except Exception as e:
        return ("err", str(e)[:60], "")


def pids(pattern):
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*%s*' } | "
                              "Select-Object -ExpandProperty ProcessId" % pattern],
                             capture_output=True, text=True, timeout=60).stdout
        return [int(x) for x in out.split() if x.strip().isdigit()]
    except Exception:
        return []


def pids_by_path(name):
    """Processes of this install, found by where their executable sits. The installer and the app
    kill by path for a reason: another copy of the app, or an engine from another folder, is not
    this app's to kill. A test that killed by image name would keep passing if that broke, which
    is why this one does not."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and "
          "$_.ExecutablePath.StartsWith('%s', 'OrdinalIgnoreCase') -and $_.Name -eq '%s' } | "
          "Select-Object -ExpandProperty ProcessId" % (D.replace("'", "''"), name))
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=60).stdout
        return [int(x) for x in out.split() if x.strip().isdigit()]
    except Exception:
        return []


def stop_app():
    for p in pids("esm-helper.py"):
        subprocess.run(["taskkill", "/PID", str(p), "/F"], capture_output=True)
    for nm in ("ESM-Download.exe", "aria2c.exe"):
        for p in pids_by_path(nm):
            subprocess.run(["taskkill", "/PID", str(p), "/F"], capture_output=True)
    time.sleep(3)


def start_app():
    subprocess.Popen([os.path.join(D, "ESM-Download.exe")], cwd=D, close_fds=True)
    for _ in range(60):
        time.sleep(2)
        try:
            urllib.request.urlopen(H + "/app/version", timeout=2).read()
            return True
        except Exception:
            continue
    return False


def file_text():
    try:
        return open(SET, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


# 1. save the proxy login and the site login through the real settings route
r = call("POST", "/settings", {"proxy": PROXY, "user": USER, "pass": PASS})
rec("settings saved", r.get("ok") is True, json.dumps(r)[:120])
txt = file_text()
rec("the settings file holds no readable secret", not any(n in txt for n in NEEDLES),
    "needles found: %s" % [n for n in NEEDLES if n in txt])
d = json.loads(txt or "{}")
sealed = [k for k in ("proxy", "user", "pass") if str(d.get(k, "")).startswith("dpapi:")]
rec("proxy, user and pass are stored sealed", sealed == ["proxy", "user", "pass"], str(sealed))

# 2. the app still reports the login it holds, and the engine has it
s = call("GET", "/settings")
# The window has to show what is set without handing the password back to anything that can
# read the reply: the proxy keeps its scheme, user and host, and its password becomes ***.
# This check used to demand the plain password, which was the defect, not the contract.
shown = str(s.get("proxy") or "")
masked_ok = ("://" in shown and "@" in shown and "S3cr3t-Pr0xy" not in shown
             and shown.endswith("@127.0.0.1:9") and "esmproxy" in shown)
rec("settings report the saved login, with the proxy password masked",
    s.get("hasPass") is True and s.get("user") == USER and masked_ok,
    json.dumps({k: s.get(k) for k in ("hasPass", "user", "proxy")})[:200])
px, us, pw = engine_creds()
rec("the engine carries the proxy and the login", proxy_ok(px) and us == USER and pw == PASS,
    json.dumps({"proxy": px, "user": us, "pass_len": len(pw)})[:140])

# 3. nothing secret in the helper log
log = open(LOG, encoding="utf-8", errors="replace").read() if os.path.exists(LOG) else ""
rec("the helper log holds no readable secret", not any(n in log for n in NEEDLES),
    "needles found: %s" % [n for n in NEEDLES if n in log])

# 4. a real restart must still have the login
stop_app()
ok = start_app()
rec("the app restarts", ok, H)
s2 = call("GET", "/settings")
px2, us2, pw2 = engine_creds()
rec("after the restart the login is still there and still used",
    s2.get("hasPass") is True and s2.get("user") == USER and proxy_ok(px2) and us2 == USER and pw2 == PASS,
    json.dumps({"hasPass": s2.get("hasPass"), "user": s2.get("user"), "proxy_ok": proxy_ok(px2), "engine_user": us2})[:160])
rec("the settings file is still sealed after the restart", not any(n in file_text() for n in NEEDLES), SET)

# 5. an old plain-text settings file is migrated on the next start
stop_app()
keep_cats = json.loads(file_text() or "{}").get("categories") or []
old = {"proxy": PROXY, "user": USER, "pass": PASS, "dupPolicy": "ask", "baseDir": "", "watchDir": "",
       "browserLogin": "0", "autoUpdate": "1", "categories": keep_cats}
open(SET, "w", encoding="utf-8").write(json.dumps(old))
rec("the test wrote a plain-text settings file", PASS in open(SET, encoding="utf-8").read(), SET)
ok = start_app()
rec("the app starts on the old plain-text file", ok, H)
txt2 = file_text()
rec("the plain-text file was sealed on start", not any(n in txt2 for n in NEEDLES),
    "needles found: %s" % [n for n in NEEDLES if n in txt2])
s3 = call("GET", "/settings")
px3, us3, pw3 = engine_creds()
rec("the migrated login still works", s3.get("hasPass") is True and proxy_ok(px3) and us3 == USER and pw3 == PASS,
    json.dumps({"hasPass": s3.get("hasPass"), "proxy_ok": proxy_ok(px3)})[:120])

# 6. the session sanitiser. aria2 replays sessions.txt at every start, so a job planted there
# that points outside the download folders must not come back. This is the launcher's scrub seen
# from outside, which is the only place it can be seen: aria2 reads that file before the helper
# is up. The queue is also read after the restart, so a replay of an old queue shows here rather
# than in the next suite.
SESS = os.path.join(D, "scripts", "sessions.txt")
plant_dir = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm plant")
os.makedirs(plant_dir, exist_ok=True)
stop_app()
with open(SESS, "w", encoding="utf-8") as f:
    f.write("https://proof.ovh.net/files/1Mb.dat\n  dir=%s\n  out=sanitise-plant.dat\n" % plant_dir)
rec("the test wrote a session file with one job outside the download folders", os.path.exists(SESS), SESS)
ok = start_app()
rec("the app starts on a session file holding a planted job", ok, H)
left = []
for meth, args in (("aria2.tellActive", [["gid", "files"]]), ("aria2.tellWaiting", [0, 500, ["gid", "files"]])):
    try:
        for d in rpc(meth, args)["result"]:
            for f in d.get("files") or []:
                if os.path.basename(str(f.get("path") or "")) == "sanitise-plant.dat":
                    left.append(meth.split(".")[1] + ":" + str(d.get("gid")))
    except Exception as e:
        left.append("error: " + str(e)[:60])
rec("a planted job outside the folders is not in the queue after the restart", not left, str(left)[:160])

# 7. clear the secrets again so later suites are not routed through a dead proxy
r = call("POST", "/settings", {"proxy": "", "user": "", "pass": ""})
s4 = call("GET", "/settings")
rec("the secrets can be cleared", r.get("ok") is True and s4.get("hasPass") is False and not s4.get("proxy"),
    json.dumps({"ok": r.get("ok"), "hasPass": s4.get("hasPass")})[:120])

print("\n%d/%d passed" % (sum(1 for _, ok in res if ok), len(res)))
sys.exit(0 if all(ok for _, ok in res) else 1)
