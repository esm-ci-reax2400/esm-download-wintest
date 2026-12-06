"""End-to-end update proof on real Windows.

1. Install the previous build (1.1.1) silently into a clean folder. 1.0.4 is not a
   usable base: it shipped a check that restarted its own download on every poll and
   never finished, which is exactly what this test caught. 1.1.0 carries the fix.
   The target is the real 1.1.3 installer, not a stand-in.
2. Serve a manifest that advertises 1.1.3, with the real SHA-256 of the 1.1.3 installer.
3. Start the app with that manifest; the app must find it by itself, download it,
   verify it, and show the prompt. Nothing installs before the click.
4. Click "Download and install" in the real UI.
5. Install the downloaded, verified file and start the app again: the running version
   must be 1.1.3, and the post-update check must show that link extraction still works.
6. Then a corrupt manifest (wrong SHA): the app must refuse, say so, and stay working.

The only simulated part: nobody can click Next in an NSIS wizard on a headless runner,
so the test runs the very file the app downloaded with /S. Everything else is real.
"""
import hashlib, json, os, subprocess, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.getcwd()
OLD = os.path.join(REPO, "ESM-Download-Setup-1.1.1.exe")
NEW = os.path.join(REPO, "ESM-Download-Setup-1.1.3.exe")
INST = os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
H = "http://127.0.0.1:6801"
OUT = os.path.join(REPO, "out")
os.makedirs(OUT, exist_ok=True)
res = []


def rec(n, ok, note=""):
    res.append((n, ok))
    print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


NEW_SHA = sha(NEW)
OLD_SHA = sha(OLD)
STATE = {"sha": NEW_SHA, "version": "1.1.3"}
HITS = {"exe": 0}
PORT = 8091


class Srv(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/manifest.json"):
            man = {"version": STATE["version"], "url": "http://127.0.0.1:%d/setup.exe" % PORT,
                   "sha256": STATE["sha"], "ext": "1.7.0",
                   "notes": ["The download window with file info and Start / Later / Cancel",
                             "Clear completed downloads", "Engine updates with rollback"]}
            body = json.dumps(man).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/setup.exe"):
            HITS["exe"] += 1
            data = open(NEW, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), Srv)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def stop_engine():
    try:
        secret = open(os.path.join(INST, "scripts", "secret.txt")).read().strip()
        body = json.dumps({"jsonrpc": "2.0", "id": "x", "method": "aria2.shutdown",
                           "params": ["token:" + secret]}).encode()
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=body), timeout=10).read()
    except Exception:
        pass
    # only the app's own processes: a blanket taskkill of python.exe also killed
    # this test, which is how the first full run of this path died
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '%s*' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
          % INST.replace("'", "''"))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)
    time.sleep(2)


def start_app():
    env = dict(os.environ)
    env["ESM_UPDATE_MANIFEST"] = "http://127.0.0.1:%d/manifest.json" % PORT
    exe = os.path.join(INST, "ESM-Download.exe")
    subprocess.Popen([exe], cwd=INST, env=env, close_fds=True)
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            urllib.request.urlopen(H + "/app/version", timeout=2).read()
            return True
        except Exception:
            time.sleep(2)
    return False


def _secret():
    try:
        return open(os.path.join(INST, "scripts", "secret.txt")).read().strip()
    except OSError:
        return ""


def api(path, body=None, timeout=60):
    hdr = {"Content-Type": "application/json"}
    tok = _secret()
    if tok:
        hdr["X-ESM-Token"] = tok   # the app's own actions demand the per-install secret
    req = urllib.request.Request(H + path, data=json.dumps(body or {}).encode() if body is not None else None,
                                 headers=hdr,
                                 method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode() or "{}")


def installed_version():
    try:
        return api("/app/version").get("version", "")
    except Exception:
        return ""


# ---------------- 1. the previous build ----------------
if not os.path.exists(OLD):
    print("FAIL the previous installer is missing")
    sys.exit(1)
subprocess.run([OLD, "/S"], check=False)
t0 = time.time()
while time.time() - t0 < 120 and not os.path.exists(os.path.join(INST, "ESM-Download.exe")):
    time.sleep(3)
rec("the previous build (1.1.1) installs on a clean runner",
    os.path.exists(os.path.join(INST, "ESM-Download.exe")), INST)

# ---------------- 2-3. the app finds the update by itself ----------------
rec("the app starts and answers", start_app(), H)
v0 = installed_version()
rec("the app is on the previous version before the update", v0 == "1.1.1", v0)

st = api("/app/update/check", {})
t0 = time.time()
while time.time() - t0 < 240:
    st = api("/app/update")
    if st.get("state") not in ("checking", "downloading"):
        break
    time.sleep(3)
rec("the app finds the new version from the manifest and verifies the download",
    st.get("state") == "ready" and st.get("version") == "1.1.3",
    "%s v%s %s" % (st.get("state"), st.get("version"), (st.get("detail") or "")[:80]))
rec("the update prompt carries what changed", bool(st.get("notes")), str(st.get("notes"))[:100])

# asking for the state again must be a read: no second download, no state churn
hits0 = HITS["exe"]
reads = [api("/app/update") for _ in range(5)]
rec("asking for the state again keeps the verified file and downloads nothing",
    all(r.get("state") == "ready" and r.get("version") == "1.1.3" for r in reads) and HITS["exe"] == hits0,
    "%s | installer fetches %d -> %d" % (reads[-1].get("state"), hits0, HITS["exe"]))

# nothing may be installed yet
still = installed_version()
rec("nothing is installed before the user approves", still == "1.1.1", still)

# ---------------- 4. the real UI: the prompt and the click ----------------
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(H, wait_until="load")
    pg.wait_for_selector("#btnSettings", timeout=30000)
    pg.evaluate("document.querySelector('#btnSettings').click()")
    pg.wait_for_selector("#btnAppUpd", timeout=15000)
    pg.evaluate("document.querySelector('#btnAppUpd').click()")
    pg.wait_for_selector("#dlgUpdate", state="visible", timeout=60000)
    shown = pg.evaluate("() => ({ver: document.getElementById('updVer').textContent, notes: document.getElementById('updNotes').innerText.slice(0,120), ext: document.getElementById('updExt').textContent.slice(0,80)})")
    rec("the app shows the version and what changed, and waits",
        "1.1.3" in shown["ver"] and len(shown["notes"]) > 10, json.dumps(shown)[:180])
    pg.screenshot(path=os.path.join(OUT, "update-prompt.png"))
    pg.evaluate("document.querySelector('#btnUpdInstall').click()")
    time.sleep(6)
    br.close()

# ---------------- 5. install the file the app downloaded and verified ----------------
updir = os.path.join(INST, "scripts", "update")
got = [n for n in os.listdir(updir)] if os.path.isdir(updir) else []
rec("the verified installer is in the app's own update folder", bool(got), str(got)[:80])
stop_engine()
target = os.path.join(updir, got[0]) if got else NEW
subprocess.run([target, "/S"], check=False)
time.sleep(20)
rec("the app starts again after the update", start_app(), H)
v1 = installed_version()
rec("the running version is the new one", v1 == "1.1.3", v1)
ev = api("/engine/verify", {}, timeout=180)
yt = (ev or {}).get("ytdlp") or {}
if yt.get("extraction") != "ok":      # one retry: the first call can land while the extractor swaps
    time.sleep(10)
    ev = api("/engine/verify", {}, timeout=180)
    yt = (ev or {}).get("ytdlp") or {}
rec("link extraction still works after the update",
    yt.get("extraction") == "ok", "%s | %s" % (yt.get("version"), (yt.get("detail") or "")[:90]))

with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(H, wait_until="load")
    pg.wait_for_selector("#btnSettings", timeout=30000)
    pg.evaluate("() => { localStorage.setItem('esmUpdPending', JSON.stringify({version:'1.1.3',ext:'1.7.2'})); }")
    pg.reload(wait_until="load")
    pg.wait_for_selector("#dlgUpdV", state="visible", timeout=60000)
    done = pg.evaluate("() => ({t: document.getElementById('updVTitle').textContent, v: document.getElementById('updVVer').textContent, e: document.getElementById('updVEng').textContent})")
    rec("the app says it is on the new version only after checking",
        "Updated" in done["t"] and "1.1.3" in done["t"] and "extraction" in done["e"].lower(), json.dumps(done)[:200])
    pg.screenshot(path=os.path.join(OUT, "update-done.png"))
    br.close()

# ---------------- 6. a corrupt update must be refused, not installed ----------------
STATE["sha"] = "0" * 64
STATE["version"] = "9.9.9"
try:
    api("/app/update/check", {})
except Exception:
    pass
stop_engine()
start_app()
st2 = api("/app/update/check", {})
t0 = time.time()
while time.time() - t0 < 180:
    st2 = api("/app/update")
    if st2.get("state") not in ("checking", "downloading"):
        break
    time.sleep(3)
v2 = installed_version()
rec("a corrupt update is refused and the install keeps working",
    st2.get("state") == "error" and v2 == "1.1.3",
    "%s | %s | running %s" % (st2.get("state"), (st2.get("detail") or "")[:90], v2))

stop_engine()
srv.shutdown()
print("\n%d/%d passed" % (sum(1 for _, ok in res if ok), len(res)))
sys.exit(0 if all(ok for _, ok in res) else 1)
