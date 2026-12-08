"""blkom.com panel in a real browser with the unpacked extension loaded.

Reproduces the user's real-machine failure shape: the anime page is served with
a Content-Security-Policy that forbids the page itself from fetching anything
(connect-src 'none'), which is what made the old content-script fetch die with
"Failed to fetch". Episode pages come from a local server, so the run is
deterministic.

The server now behaves like the site does today:
  episode 1 - the links sit behind a "تحميل" tab that injects them on click;
  episode 2 - a Cloudflare-style check page that CLEARS after four seconds and
              then shows the real links, which is what a visible tab sees;
  episode 3 - a check page that never clears.
A request made by a script (it carries a Referer) always gets the check, like the
real site refuses a bare fetch. So the run proves: the tab clears a check and the
page is read afterwards, a check that never clears is reported as a check (never
as "no links found") with a retry offered, and pages are spaced out.
"""
import json, os, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

D = os.environ["ESM_DIR"]
EXT = os.path.join(D, "extension-chrome")
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
OUT = os.path.join(os.getcwd(), "out"); os.makedirs(OUT, exist_ok=True)
res = []


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def call(m, u, b=None, t=30):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None,
                               method=m, headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:200]}


def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "x", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())


SLUG = "tantei-wa-mou-shindeiru-season-2"
PORT = 8931
BASE = "http://127.0.0.1:%d" % PORT


def ep_page(links):
    a = "".join('<div class="dl"><a href="%s">%s</a></div>' % (u, l) for u, l in links)
    return ("<!doctype html><html dir=\"rtl\"><head><meta charset=\"utf-8\"><title>watch</title></head>"
            "<body><h1>%s</h1>%s</body></html>" % (SLUG, a))


# episode 1 hides its links behind a "تحميل" tab that injects them on click,
# which is how the real site behaves on some pages
EP_HIDDEN = """<!doctype html><html dir="rtl"><head><meta charset="utf-8"><title>watch</title></head>
<body><h1>%s</h1><div class="tabs"><button id="dl">تحميل</button></div><div id="box"></div>
<script>document.getElementById('dl').onclick=()=>{setTimeout(()=>{document.getElementById('box').innerHTML=
'<a href="https://bkvideo.site/video/aaa111/download?s=tok1">720p</a><a href="https://bkvideo.site/video/aaa111/download?s=tok2">360p</a>';},900);};</script>
</body></html>""" % SLUG

# A check page that clears by itself after CLEAR_MS and then shows the links.
CLEAR_MS = 4000
EP_CLEARS = """<!doctype html><html><head><title>Just a moment...</title></head>
<body><div id="cf-chl">Checking your browser before accessing blkom.com</div>
<script>setTimeout(function(){document.title='watch';document.body.innerHTML=
'<h1>%s</h1><a href="https://bkvideo.site/video/bbb222/download?s=tok3">480p</a>';},%d);</script>
</body></html>""" % (SLUG, CLEAR_MS)

# A check page that never clears.
EP_WALL = ("<!doctype html><html><head><title>Just a moment...</title></head>"
           "<body><div id=\"cf-chl\">Checking your browser before accessing blkom.com</div></body></html>")

EP = {
    "/watch/%s/1" % SLUG: EP_HIDDEN,
    "/watch/%s/2" % SLUG: EP_CLEARS,
    "/watch/%s/3" % SLUG: EP_WALL,
}

ANIME = """<!doctype html><html dir="rtl"><head><meta charset="utf-8">
<title>Tantei wa Mou, Shindeiru Season 2 | Blkom</title></head><body>
<h1>Tantei wa Mou, Shindeiru Season 2</h1>
<div class="eps">
<a href="%s/watch/%s/1">الحلقة 1</a>
<a href="%s/watch/%s/2">الحلقة 2</a>
<a href="%s/watch/%s/3">الحلقة 3</a>
</div></body></html>""" % (BASE, SLUG, BASE, SLUG, BASE, SLUG)


HITS = []          # (path, time.time(), was_a_script_request)


class H2(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        body = EP.get(path)
        if body is None:
            self.send_response(404); self.end_headers(); self.wfile.write(b"not found"); return
        script_request = bool(self.headers.get("Referer"))
        HITS.append((path, time.time(), script_request))
        # A request made by a script is refused with the check page, exactly like
        # the real site refuses a bare fetch. A real page load gets the page.
        if script_request:
            b = EP_WALL.encode("utf-8")
            self.send_response(403)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        b = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


srv = ThreadingHTTPServer(("127.0.0.1", PORT), H2)
threading.Thread(target=srv.serve_forever, daemon=True).start()

# the extension reads its helper token from esm-token.js next to the manifest
tok = os.path.join(EXT, "esm-token.js")
if not os.path.exists(tok):
    open(tok, "w").write('var ESM_RPC_SECRET = "%s";\n' % sec)
print("token file: " + ("present" if os.path.exists(tok) else "missing"), flush=True)

T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm-blext")
os.makedirs(T, exist_ok=True)
profile = os.path.join(T, "profile-" + str(int(time.time())))
os.makedirs(profile, exist_ok=True)

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        profile, channel="msedge", headless=False,
        args=["--no-first-run", "--no-default-browser-check",
              "--disable-extensions-except=" + EXT, "--load-extension=" + EXT])
    pg = ctx.new_page()

    def handler(route):
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=ANIME,
                      headers={"Content-Security-Policy":
                               "default-src 'self'; script-src 'self' 'unsafe-inline'; connect-src 'none'"})

    pg.route("https://www.blkom.com/**", handler)
    pg.goto("https://www.blkom.com/anime/" + SLUG, wait_until="load")
    pg.wait_for_timeout(2500)
    pg.evaluate("""() => {
      window.__seen = {vis: [], blur: 0};
      document.addEventListener('visibilitychange', () => window.__seen.vis.push(document.visibilityState));
      window.addEventListener('blur', () => { window.__seen.blur += 1; });
    }""")
    sw = None
    for _ in range(20):
        if ctx.service_workers:
            sw = ctx.service_workers[0]
            break
        pg.wait_for_timeout(500)
    if sw:
        sw.evaluate("""() => {
          globalThis.__act = []; globalThis.__focus = []; globalThis.__mine = null;
          chrome.tabs.onActivated.addListener((a) => { chrome.tabs.get(a.tabId).then((t) => { globalThis.__act.push([a.tabId, a.windowId, (t && t.url) || '']); }, () => {}); });
          chrome.windows.onFocusChanged.addListener((id) => { globalThis.__focus.push(id); });
          chrome.tabs.query({active:true,lastFocusedWindow:true}, (t) => { globalThis.__mine = t[0] ? t[0].windowId : null; });
        }""")
    rec("activation recorder is running", sw is not None, "service worker attached" if sw else "no service worker")
    pg.screenshot(path=os.path.join(OUT, "blext-anime.png"))

    got = pg.evaluate("""() => {
      const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
      if (!host) return {ok:false};
      const r = host.shadowRoot;
      return {ok:true, btn: r.querySelector('#btn').textContent, eps: r.querySelectorAll('#eps input').length};
    }""")
    rec("panel button appears on an anime page", got.get("ok") and got.get("eps") == 3, json.dumps(got)[:200])

    if got.get("ok"):
        pg.evaluate("""() => {
          const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
          const r = host.shadowRoot; r.querySelector('#btn').click(); r.querySelector('#go').click();
        }""")
        status = ""
        app = None
        snap = None
        for _ in range(240):
            pg.wait_for_timeout(500)
            status = pg.evaluate("""() => {
              const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
              return host ? host.shadowRoot.querySelector('#st').textContent : '';
            }""")
            if snap is None and "المرحلة" not in status:
                # the read is over: record what he sees before this test opens anything itself
                snap = pg.evaluate("() => ({state: document.visibilityState, url: location.href, seen: window.__seen || null})")
            for cand in ctx.pages:
                if "#batch=" in cand.url:
                    app = cand
                    break
            if app is None:
                # the panel now asks the helper to open the small add window; the
                # helper reports the exact address it opened, so the dialog can be
                # checked here even though it lives in another browser profile
                try:
                    last = json.loads(urllib.request.urlopen(
                        urllib.request.Request(H + "/popup/last", headers={"X-ESM-Token": sec}),
                        timeout=10).read().decode() or "{}")
                    if last.get("url") and "#batch=" in last["url"]:
                        app = ctx.new_page()
                        app.goto(last["url"], wait_until="load")
                except Exception:
                    app = None
            if app or "لم أجد" in status or "تعذر" in status:
                if snap is None:
                    snap = pg.evaluate("() => ({state: document.visibilityState, url: location.href, seen: window.__seen || null})")
                break
        rec("his page was never hidden while the episodes were read",
            bool(snap) and not [v for v in (snap["seen"]["vis"] if snap["seen"] else []) if v != "visible"],
            json.dumps(snap and snap["seen"])[:200])
        rec("his page never lost focus while the episodes were read",
            bool(snap) and snap["seen"] and snap["seen"]["blur"] == 0,
            "blur events=%s" % (snap["seen"]["blur"] if snap and snap["seen"] else "?"))
        rec("his page is still the page he sees", bool(snap) and snap["state"] == "visible" and snap["url"].endswith("/anime/" + SLUG),
            json.dumps(snap and {"state": snap["state"], "url": snap["url"]})[:200])
        if sw:
            mine = sw.evaluate("() => globalThis.__mine")
            acts = sw.evaluate("() => globalThis.__act || []")
            focus = sw.evaluate("() => globalThis.__focus || []")
            bad = [a for a in acts if a[1] == mine and "/watch/" in (a[2] if len(a) > 2 else "")]
            rec("no episode page was ever made the active tab in his window", not bad,
                "activations in his window=%s" % json.dumps([a for a in acts if a[1] == mine])[:240])
            rec("the browser never moved the focus off his window",
                all(f in (mine, -1) for f in focus), "focus events=%s mine=%s" % (json.dumps(focus)[:160], mine))
            left = sw.evaluate("""() => new Promise(r => chrome.tabs.query({}, t => r(t.map(x => x.url || '').filter(u => u.indexOf('/watch/') >= 0))))""")
            rec("no episode page was left open", not left, json.dumps(left)[:200])
        pg.screenshot(path=os.path.join(OUT, "blext-panel.png"))
        ver = pg.evaluate("""() => {
          const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#ver'));
          return host ? host.shadowRoot.querySelector('#ver').textContent : '';
        }""")
        go_label = pg.evaluate("""() => {
          const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#go'));
          return host ? host.shadowRoot.querySelector('#go').textContent : '';
        }""")
        man = json.loads(open(os.path.join(EXT, "manifest.json"), encoding="utf-8").read())
        rec("panel shows the extension version", man["version"] in ver, "%s (manifest %s)" % (ver[:40], man["version"]))
        rec("a check that never clears is reported as a check",
            "فحص متصفح" in status or "فحص" in status, status[:300])
        rec("the panel never calls a browser check 'no links found'",
            "لم أجد" not in status, status[:260])
        rec("the panel offers a retry after a check",
            "أعد المحاولة" in go_label or "تمت قراءة" in status, go_label[:60])
        rec("the panel opens one dialog in ESM with the whole list instead of adding on its own",
            app is not None, status[:200])

        def aria_all():
            return ((rpc("aria2.tellWaiting", [0, 200]).get("result") or [])
                    + (rpc("aria2.tellActive", []).get("result") or [])
                    + (rpc("aria2.tellStopped", [0, 200]).get("result") or []))

        if app:
            app.wait_for_selector("#btList", state="visible", timeout=20000)
            time.sleep(1)
            listed = app.input_value("#btList")
            rec("the dialog lists exactly the episodes it is about to add",
                listed.count("bkvideo.site") >= 1 and listed.count("bkvideo.site") == listed.count("\n") + 1,
                listed.replace("\n", " | ")[:220])
            def blkom_jobs():
                # only this fixture's episodes: an earlier test in the same run adds
                # its own jobs named "[Blkom.com] Test Ep...", which are not this batch
                n = 0
                for it in aria_all():
                    try:
                        o = rpc("aria2.getOption", [it["gid"]]).get("result", {}).get("out", "")
                    except Exception:
                        o = ""
                    if "Tantei" in o:
                        n += 1
                return n
            rec("nothing is added to ESM before he confirms",
                blkom_jobs() == 0, "blkom items before confirm=%d" % blkom_jobs())
            app.select_option("#btMode", "later")
            app.click("#btnBatchStart")
            time.sleep(6)
            waiting = rpc("aria2.tellWaiting", [0, 200]).get("result") or []
            active = rpc("aria2.tellActive", []).get("result") or []
            # 1.2.19: the waiting list starts what it holds, up to the number in Settings, so
            # the batch must leave the list by itself. The cap is 1 unless another suite changed
            # it, so at least one of them is running or already finished, and not all of them are.
            stopped = rpc("aria2.tellStopped", [0, 200]).get("result") or []

            def blkom_in(items):
                n = 0
                for it in items:
                    try:
                        o = rpc("aria2.getOption", [it["gid"]]).get("result", {}).get("out", "")
                    except Exception:
                        o = ""
                    if "Tantei" in o:
                        n += 1
                return n
            moved = blkom_in(active) + blkom_in(stopped)
            rec("confirming with the waiting choice starts them on their own, up to the number in Settings",
                blkom_jobs() >= 2 and moved >= 1,
                "blkom items=%d waiting=%d active=%d moved=%d" % (blkom_jobs(), len(waiting), len(active), moved))

        w = aria_all()
        names = []
        for it in w:
            try:
                names.append(rpc("aria2.getOption", [it["gid"]]).get("result", {}).get("out", ""))
            except Exception:
                pass
        names = [n for n in names if n]
        rec("two episodes queued in ESM", len([n for n in names if "Blkom.com" in n]) >= 2, str(names)[:220])
        rec("720p link chosen for episode 1", any("Ep1 [720p]" in n for n in names), str(names)[:220])

        # every episode page was spaced out from the one before it
        loads = [t for (path, t, script) in HITS if not script and "/watch/" in path]
        gaps = [round(loads[i + 1] - loads[i], 2) for i in range(len(loads) - 1)]
        rec("episode pages are spaced at least 3 seconds apart",
            bool(gaps) and min(gaps) >= 2.9, "gaps=" + str(gaps))
        rec("the check page was opened in a real tab, not fetched",
            any(not script and p.endswith("/2") for (p, t, script) in HITS),
            str([(p.split("/")[-1], "script" if sc else "tab") for (p, t, sc) in HITS])[:220])
        rec("480p link chosen for episode 2", any("Ep2 [480p]" in n for n in names), str(names)[:220])

        # the app's own list must show what the panel claims it added
        app = ctx.new_page()
        app.goto(H, wait_until="load")
        app.wait_for_selector("#btnSettings", timeout=25000)
        time.sleep(5)
        rows = app.inner_text("#rows")
        rec("the app list shows the episodes the panel added",
            "Tantei wa Mou" in rows and "Ep1" in rows, rows.replace("\n", " | ")[:200])
        app.screenshot(path=os.path.join(OUT, "blext-app.png"))
        app.close()

    ctx.close()

srv.shutdown()
ok = all(r[1] for r in res)
print("\n%d/%d passed" % (sum(1 for r in res if r[1]), len(res)), flush=True)
sys.exit(0 if ok else 1)
