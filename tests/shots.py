"""Clean screenshots of the shipped build, taken from the real app on real Windows.

Everything here is the real program: the real installer, the real helper, the real
aria2 engine, the real windows. The downloads are real HTTP downloads from a public
test host into neutral folders (C:\\ESM-Shots), so no personal name or path can
appear. The only staged part is the update window: it is fed a local manifest that
advertises 1.0.7 so the window can be photographed; the window itself is the real one.
"""
import hashlib, json, os, subprocess, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.getcwd()
INST = os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
SETUP = os.path.join(REPO, "ESM-Download-Setup-1.0.6.exe")
ROOT = "C:\\ESM-Shots"
SHOW = os.path.join(ROOT, "Example Show")
MISC = os.path.join(ROOT, "Downloads")
OUT = os.path.join(REPO, "out")
H = "http://127.0.0.1:6801"
PORT = 8093
res = []


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


for d in (SHOW, MISC, OUT):
    os.makedirs(d, exist_ok=True)

SHA = sha(SETUP)
SERVE = {"on": False}


class Man(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/manifest.json"):
            if not SERVE["on"]:
                self.send_response(404); self.end_headers(); return
            b = json.dumps({"version": "1.0.7",
                            "url": "http://127.0.0.1:%d/setup.exe" % PORT,
                            "sha256": SHA, "ext": "1.7.0",
                            "notes": ["Sort the list from the column headers, both directions, remembered",
                                      "A Date column showing when each download was added",
                                      "Faster start-up and a smaller installer"]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path.startswith("/setup.exe"):
            d = open(SETUP, "rb").read()
            self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
        self.send_response(404); self.end_headers()

    def log_message(self, *a):
        pass


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PORT), Man).serve_forever, daemon=True).start()

# ---- install the shipped build silently, then start it with the local manifest ----
subprocess.run([SETUP, "/S"], check=False)
t0 = time.time()
while time.time() - t0 < 180 and not os.path.exists(os.path.join(INST, "ESM-Download.exe")):
    time.sleep(3)
rec("the shipped build installs", os.path.exists(os.path.join(INST, "ESM-Download.exe")), INST)

env = dict(os.environ, ESM_UPDATE_MANIFEST="http://127.0.0.1:%d/manifest.json" % PORT)
subprocess.Popen([os.path.join(INST, "ESM-Download.exe")], cwd=INST, env=env, close_fds=True)
ok = False
t0 = time.time()
while time.time() - t0 < 120:
    try:
        urllib.request.urlopen(H + "/app/version", timeout=2).read()
        ok = True
        break
    except Exception:
        time.sleep(2)
rec("the app answers", ok, H)

sec = open(os.path.join(INST, "scripts", "secret.txt")).read().strip()


def call(m, u, b=None, t=40):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:200]}


def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "s", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=40).read())


MB1 = "https://proof.ovh.net/files/1Mb.dat"
MB10 = "https://proof.ovh.net/files/10Mb.dat"
RAW = "https://raw.githubusercontent.com/git/git/master/README.md"
MB100 = "https://proof.ovh.net/files/100Mb.dat"

# a neutral default folder, so no machine path can appear in any window
call("POST", "/settings", {"baseDir": MISC})

# one finished episode in the series folder, two left waiting in Queued
rpc("aria2.addUri", [[MB1], {"dir": SHOW, "out": "Example Show S01E01.mp4"}])
time.sleep(5)
rpc("aria2.addUri", [[MB1], {"dir": SHOW, "out": "Example Show S01E02.mp4", "pause": "true"}])
rpc("aria2.addUri", [[MB1], {"dir": SHOW, "out": "Example Show S01E03.mp4", "pause": "true"}])
# one finished file in Downloads
rpc("aria2.addUri", [[MB1], {"dir": MISC, "out": "Sample Report.pdf"}])
time.sleep(5)
# a real download still running (throttled so it is still going when the shot is taken),
# with two more waiting behind it so the Queued count is honest
rpc("aria2.changeGlobalOption", [{"max-concurrent-downloads": "1"}])
rpc("aria2.addUri", [[MB100], {"dir": MISC, "out": "Sample Video.mp4", "max-download-limit": "300K"}])
time.sleep(2)
rpc("aria2.addUri", [[MB1], {"dir": MISC, "out": "Sample Archive.zip"}])
rpc("aria2.addUri", [[MB1], {"dir": MISC, "out": "Sample Document.docx"}])
time.sleep(8)

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(H, wait_until="load")
    pg.wait_for_selector("#btnSettings", timeout=30000)
    time.sleep(3)

    rows = pg.evaluate("() => Array.from(document.querySelectorAll('#rows tr')).map(t => t.innerText.split('\\n')[0])")
    rec("the list shows real downloads", len(rows) >= 4, str(rows)[:160])
    pg.screenshot(path=os.path.join(OUT, "01-main-window.png"))

    # 2. the download window, filled from a real link
    pg.evaluate("() => { try{UI.close('dlgUpdate');}catch(e){} }")
    time.sleep(1)
    pg.evaluate("document.querySelector('#btnAdd').click()")
    pg.wait_for_selector("#addUrl", state="visible", timeout=15000)
    def probe(u):
        """Fill the URL and wait for the helper's real answer; retry, then fall back
        to a smaller file, so the window never has to be photographed saying 'unknown'."""
        pg.fill("#addUrl", u)
        pg.dispatch_event("#addUrl", "change")
        v = ""
        for _ in range(50):
            time.sleep(1)
            v = pg.evaluate("() => document.getElementById('addSize').value")
            if v not in ("", "-", "checking...") and not v.startswith("unknown"):
                return v
        return v

    size = probe(MB10)
    if size.startswith("unknown") or size in ("", "-", "checking..."):
        size = probe(MB1)
    if size.startswith("unknown") or size in ("", "-", "checking..."):
        size = probe(RAW)
    print("size after probing:", size)
    info = pg.evaluate("() => ({name: document.getElementById('addName').value, size: document.getElementById('addSize').value, type: document.getElementById('addType').value, dir: document.getElementById('addDir').value, start: !!document.getElementById('btnStartAdd'), later: !!document.getElementById('btnLaterAdd')})")
    rec("the download window shows name, size, folder and the three actions",
        bool(info["name"]) and info["size"] not in ("", "-") and info["type"] not in ("", "-") and bool(info["dir"]) and info["start"] and info["later"],
        json.dumps(info)[:180])
    pg.screenshot(path=os.path.join(OUT, "02-download-window.png"))
    pg.evaluate("() => UI.close('dlgAdd')")
    time.sleep(1)

    # 3. the Queued section
    pg.evaluate("document.querySelector('.side-item[data-f=\"waiting\"]').click()")
    time.sleep(2)
    q = pg.evaluate("() => ({count: document.getElementById('cWait').textContent, rows: document.querySelectorAll('#rows tr').length})")
    rec("the Queued section shows the waiting downloads and its count", int(q["count"] or 0) >= 2 and q["rows"] >= 2, json.dumps(q))
    pg.screenshot(path=os.path.join(OUT, "03-queued.png"))

    # 4. the series folder and its episodes
    pg.evaluate("document.querySelector('.side-item[data-f=\"all\"]').click()")
    time.sleep(1)
    series = pg.evaluate("() => Array.from(document.querySelectorAll('#seriesList .series')).map(e => e.innerText.trim())")
    rec("a series folder is listed with its episode count", any("Example Show" in s for s in series), str(series)[:140])
    pg.evaluate("() => { const s=Array.from(document.querySelectorAll('#seriesList .series')).find(e => e.innerText.indexOf('Example Show') >= 0); if(s) s.click(); }")
    time.sleep(2)
    eps = pg.evaluate("() => Array.from(document.querySelectorAll('#rows tr')).map(t => t.innerText.split('\\n')[0])")
    rec("the series view shows its episodes", len(eps) >= 2 and all("Example Show" in e for e in eps), str(eps)[:160])
    pg.screenshot(path=os.path.join(OUT, "04-series.png"))

    # 5. the theme picker
    pg.evaluate("document.querySelector('.side-item[data-f=\"all\"]').click()")
    pg.evaluate("document.querySelector('#btnSettings').click()")
    pg.wait_for_selector("#setThemeList button", timeout=15000)
    n = pg.evaluate("() => document.querySelectorAll('#setThemeList button').length")
    pg.evaluate("() => document.querySelector('#setThemeList button[data-k=forest]').click()")
    time.sleep(2)
    pg.evaluate("() => { const el=document.getElementById('setThemeList'); if(el) el.scrollIntoView({block:'center'}); }")
    time.sleep(1)
    rec("the theme picker offers the palettes and previews one", n >= 6, "%d themes" % n)
    pg.screenshot(path=os.path.join(OUT, "05-themes.png"))
    pg.evaluate("() => document.querySelector('#btnThemeCancel').click()")
    time.sleep(1)

    # 6. the update window, fed by the local manifest (it only starts existing now,
    # so it could not cover the earlier shots)
    SERVE["on"] = True
    pg.evaluate("() => { try{UI.close('dlgSet');}catch(e){} }")
    time.sleep(1)
    pg.evaluate("document.querySelector('#btnSettings').click()")
    pg.wait_for_selector("#btnAppUpd", timeout=15000)
    pg.evaluate("document.querySelector('#btnAppUpd').click()")
    pg.wait_for_selector("#dlgUpdate", state="visible", timeout=180000)
    time.sleep(1)
    upd = pg.evaluate("() => ({ver: document.getElementById('updVer').textContent, notes: document.getElementById('updNotes').innerText.split('\\n').length, ext: document.getElementById('updExt').textContent.slice(0,60)})")
    rec("the update window shows the version and what changed", "1.0.7" in upd["ver"] and upd["notes"] >= 2, json.dumps(upd)[:160])
    pg.screenshot(path=os.path.join(OUT, "06-update-window.png"))
    br.close()

print("\n%d/%d passed" % (sum(1 for _, ok in res if ok), len(res)))
for f in sorted(os.listdir(OUT)):
    print("shot:", f, os.path.getsize(os.path.join(OUT, f)))
sys.exit(0 if all(ok for _, ok in res) else 1)
