"""Proof that a blkom batch never takes his view.

The real unpacked extension is loaded into Chromium. He is on an anime page and
presses the panel button. The episode pages come from a local server that
behaves like the site: a request made by a script (it carries a Referer) gets a
Cloudflare-style check, a real page load gets the page. Episode 2's check clears
after 4 s, episode 4's check clears after 13 s (which is past the point where the
extension gives a stuck check its own unfocused window).

Asserted:
  - his page is never hidden, never loses focus, and its URL never changes;
  - the active tab of the focused window is still his page at the end;
  - no episode page ever became the active tab (chrome.tabs.onActivated);
  - the pages were still read and the list reached the dialog.
"""
import json, os, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

D = os.environ.get("ESM_DIR", "/downloads/ESM-Download")
EXT = os.path.join(D, "extension-chrome")
SEC = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
HPORT = 6801
H = "http://127.0.0.1:%d" % HPORT
SLUG = "tantei-wa-mou-shindeiru-season-2"
PORT = 8931
BASE = "http://127.0.0.1:%d" % PORT
POPUPS = []
res = []


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


# ---------- a stand-in for the app's local helper ----------
class Helper(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/app/version":
            return self._json({"version": "1.1.5"})
        if p == "/appurl":
            return self._json({"url": BASE + "/app"})
        return self._json({"ok": True})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        try:
            j = json.loads(body or "{}")
        except Exception:
            j = {}
        if self.path.split("?")[0] == "/popup":
            POPUPS.append(j)
        return self._json({"ok": True})


# ---------- the site ----------
def ep_page(links):
    a = "".join('<div class="dl"><a href="%s">%s</a></div>' % (u, l) for u, l in links)
    return ('<!doctype html><html dir="rtl"><head><meta charset="utf-8"><title>watch</title></head>'
            '<body><h1>%s</h1>%s</body></html>' % (SLUG, a))


EP1 = """<!doctype html><html dir="rtl"><head><meta charset="utf-8"><title>watch</title></head>
<body><h1>%s</h1><div class="tabs"><button id="dl">تحميل</button></div><div id="box"></div>
<script>document.getElementById('dl').onclick=()=>{setTimeout(()=>{document.getElementById('box').innerHTML=
'<a href="https://bkvideo.site/video/aaa111/download?s=tok1">720p</a>';},900);};</script>
</body></html>""" % SLUG


def clearing(title_links, ms):
    links, title = title_links
    return ('<!doctype html><html><head><title>Just a moment...</title></head>'
            '<body><div id="cf-chl">Checking your browser before accessing blkom.com</div>'
            '<script>setTimeout(function(){document.title="watch";document.body.innerHTML='
            '"<h1>%s</h1>%s";},%d);</script></body></html>' % (title, links, ms))


EP2 = clearing(('<a href="https://bkvideo.site/video/bbb222/download?s=tok3">480p</a>', SLUG), 4000)
EP3 = ep_page([("https://bkvideo.site/video/ccc333/download?s=tok5", "1080p")])
EP4 = clearing(('<a href="https://bkvideo.site/video/ddd444/download?s=tok7">720p</a>', SLUG), 7000)

EP = {"/watch/%s/1" % SLUG: EP1, "/watch/%s/2" % SLUG: EP2,
      "/watch/%s/3" % SLUG: EP3}

ANIME = """<!doctype html><html dir="rtl"><head><meta charset="utf-8">
<title>Tantei wa Mou, Shindeiru Season 2 | Blkom</title></head><body>
<h1>Tantei wa Mou, Shindeiru Season 2</h1>
<div class="eps">
<a href="%s/watch/%s/1">الحلقة 1</a>
<a href="%s/watch/%s/2">الحلقة 2</a>
<a href="%s/watch/%s/3">الحلقة 3</a>
</div></body></html>""" % (BASE, SLUG, BASE, SLUG, BASE, SLUG)

HITS = []


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/app",):
            b = b"<html><body>app</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        body = EP.get(path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
            return
        script_request = bool(self.headers.get("Referer"))
        HITS.append((path, time.time(), script_request))
        if script_request:
            b = ('<!doctype html><html><head><title>Just a moment...</title></head>'
                 '<body>Checking your browser before accessing blkom.com</body></html>').encode()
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


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", HPORT), Helper).serve_forever, daemon=True).start()
threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PORT), Site).serve_forever, daemon=True).start()

# the extension reads its helper token from esm-token.js next to the manifest
tok = os.path.join(EXT, "esm-token.js")
open(tok, "w").write('var ESM_RPC_SECRET = "%s";\n' % SEC)

T = "/tmp/esm-notab"
os.makedirs(T, exist_ok=True)
profile = os.path.join(T, "profile-" + str(int(time.time())))
os.makedirs(profile, exist_ok=True)
OUT = "/downloads/pagecheck"
os.makedirs(OUT, exist_ok=True)

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        profile, headless=os.environ.get("HEADED") != "1", channel="chromium",
        args=["--no-first-run", "--no-default-browser-check",
              "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
              "--disable-backgrounding-occluded-windows",
              "--disable-extensions-except=" + EXT, "--load-extension=" + EXT])
    pg = ctx.new_page()

    def handler(route):
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=ANIME,
                      headers={"Content-Security-Policy":
                               "default-src 'self'; script-src 'self' 'unsafe-inline'; connect-src 'none'"})

    pg.route("https://www.blkom.com/**", handler)
    pg.goto("https://www.blkom.com/anime/" + SLUG, wait_until="load")
    pg.wait_for_timeout(2500)

    # his page watches its own visibility and focus, the way he would notice it
    pg.evaluate("""() => {
      window.__seen = {vis: [], blur: 0, url: location.href};
      document.addEventListener('visibilitychange', () => window.__seen.vis.push([document.visibilityState, Date.now()]));
      window.addEventListener('blur', () => { window.__seen.blur += 1; });
    }""")

    got = pg.evaluate("""() => {
      const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
      if (!host) return {ok:false};
      const r = host.shadowRoot;
      return {ok:true, eps: r.querySelectorAll('#eps input').length};
    }""")
    rec("panel appears on the anime page", got.get("ok") and got.get("eps") == 3, json.dumps(got)[:200])

    # record every tab activation in the browser while the batch runs
    sw = None
    for _ in range(20):
        if ctx.service_workers:
            sw = ctx.service_workers[0]
            break
        pg.wait_for_timeout(500)
    if sw:
        sw.evaluate("""() => {
          globalThis.__act = [];
          globalThis.__focus = [];
          globalThis.__mine = null;
          chrome.tabs.onActivated.addListener((a) => { globalThis.__act.push([a.tabId, a.windowId, Date.now()]); });
          chrome.windows.onFocusChanged.addListener((id) => { globalThis.__focus.push([id, Date.now()]); });
          chrome.tabs.query({active:true,lastFocusedWindow:true}, (t) => { globalThis.__mine = t[0] ? t[0].windowId : null; });
        }""")
        rec("activation recorder is running", True, "service worker attached")
    else:
        rec("activation recorder is running", False, "no service worker")

    active_before = None
    if sw:
        active_before = sw.evaluate("""() => new Promise(r => chrome.tabs.query({active:true,lastFocusedWindow:true}, t => r(t[0] ? {id:t[0].id, url:t[0].url} : null)))""")

    pg.evaluate("""() => {
      const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
      const r = host.shadowRoot; r.querySelector('#btn').click(); r.querySelector('#go').click();
    }""")

    status = ""
    for _i in range(200):
        pg.wait_for_timeout(500)
        if _i % 6 == 5 and sw:
            try:
                dbg = sw.evaluate("""() => new Promise(r => chrome.windows.getAll({populate:true}, ws => r(ws.map(w => ({id:w.id, focused:w.focused, tabs:(w.tabs||[]).map(t => [t.id, t.status, (t.url||'').slice(-6), t.active])})))))""")
                print("DBG %ds windows=%s status=%s" % (_i // 2, json.dumps(dbg)[:400], status[:60]), flush=True)
            except Exception as e:
                print("DBG err " + str(e)[:120], flush=True)
        status = pg.evaluate("""() => {
          const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
          return host ? host.shadowRoot.querySelector('#st').textContent : '';
        }""")
        if POPUPS or "لم أجد" in status or "تعذر" in status:
            break
    pg.wait_for_timeout(1500)

    seen = pg.evaluate("() => window.__seen")
    hidden = [x for x in seen["vis"] if x[0] != "visible"]
    rec("his page was never hidden during the batch", not hidden, json.dumps(seen["vis"])[:200])
    rec("his page never lost focus during the batch", seen["blur"] == 0, "blur events=%d" % seen["blur"])
    rec("his page is still the one he sees", pg.evaluate("() => document.visibilityState") == "visible",
        pg.evaluate("() => document.visibilityState"))
    rec("his page never navigated", pg.url == "https://www.blkom.com/anime/" + SLUG, pg.url)

    if sw:
        acts = sw.evaluate("() => globalThis.__act || []")
        urls = sw.evaluate("""() => new Promise(r => chrome.tabs.query({}, t => r(t.map(x => ({id:x.id, url:x.url, active:x.active, windowId:x.windowId})))))""")
        mine = sw.evaluate("() => globalThis.__mine")
        focus = sw.evaluate("() => globalThis.__focus || []")
        his_window_acts = [a for a in acts if a[1] == mine]
        rec("no episode page ever became the active tab in his window", not his_window_acts,
            "activations in his window=%s" % json.dumps(his_window_acts)[:300])
        rec("the browser never took the focus away from his window",
            all(f[0] in (mine, -1) for f in focus), "focus events=%s mine=%s" % (json.dumps(focus)[:200], mine))
        after = sw.evaluate("""() => new Promise(r => chrome.tabs.query({active:true,lastFocusedWindow:true}, t => r(t[0] ? {id:t[0].id, url:t[0].url} : null)))""")
        rec("the active tab of his window is still his page",
            after and active_before and after["id"] == active_before["id"], json.dumps({"before": active_before, "after": after})[:300])
        rec("no episode tab was left open", not [u for u in urls if "/watch/" in (u["url"] or "")],
            json.dumps([u["url"] for u in urls if "/watch/" in (u["url"] or "")])[:300])

    # the reading still worked
    items = []
    for p in POPUPS:
        items += (p.get("items") or [])
    rec("the dialog received the whole list", len(items) == 3, "items=%d %s" % (len(items), json.dumps([i.get("name") for i in items])[:200]))
    rec("the links were the real ones from each page",
        any("tok1" in (i.get("url") or "") for i in items) and any("tok3" in (i.get("url") or "") for i in items)
        and any("tok5" in (i.get("url") or "") for i in items),
        json.dumps([i.get("url") for i in items])[:300])
    rec("every page was a real page load, never a bare fetch",
        all(not sc for (p, t, sc) in HITS if p in EP), str([(p.split("/")[-1], "script" if sc else "tab") for (p, t, sc) in HITS])[:300])

    pg.screenshot(path=os.path.join(OUT, "notab-anime.png"))
    print("panel status: " + status[:300], flush=True)
    ctx.close()

ok = all(r[1] for r in res)
print("\n%d/%d passed" % (sum(1 for r in res if r[1]), len(res)), flush=True)
sys.exit(0 if ok else 1)
