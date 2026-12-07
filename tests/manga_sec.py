"""Session safety for the manga path.

Two local origins: a fake series site that only answers with a cookie, and a fake
CDN on a different port that records every Cookie header it receives. Proves:
  (a) a session works on its own origin and never reaches the other origin,
      including through a redirect;
  (b) a cookie is never accepted from a URL;
  (c) the session handle never travels in a URL and is handed over once;
  (d) every route that uses a session refuses an unauthenticated caller;
  (e) nothing secret reaches the helper log;
  (f) the shipped app and extension never put a handle or a cookie in an address.
"""
import atexit, base64, http.server, json, os, socket, sys, threading, time, urllib.parse, urllib.request

D = os.environ["ESM_DIR"]
H = "http://127.0.0.1:6801"
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
res = []
def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)

def _post(path, body, auth=True):
    hd = {"Content-Type": "application/json"}
    if auth:
        hd["X-ESM-Token"] = sec
    r = urllib.request.Request(H + path, data=json.dumps(body).encode(), method="POST", headers=hd)
    try:
        return json.loads(urllib.request.urlopen(r, timeout=60).read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode() or "{}")
        except Exception:
            return {"_code": e.code}
    except Exception as e:
        return {"_err": str(e)[:200]}

def post(path, body):
    return _post(path, body, True)

def post_noauth(path, body):
    return _post(path, body, False)

def get(path):
    r = urllib.request.Request(H + path, headers={"X-ESM-Token": sec})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=30).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:120]}

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

PORTA, PORTB = free_port(), free_port()
CDN_SEEN, CDN_HITS = [], []
SITE_SEEN = []   # (path, Cookie header) the series site received

JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA"
    "AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==")

class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        cookie = self.headers.get("Cookie") or ""
        SITE_SEEN.append((path, cookie))
        if path == "/public":
            links = "".join('<a href="/chapter/%d">Chapter %d</a>' % (i, i) for i in range(1, 4))
            body = ("<html><head><title>Public</title></head><body>%s</body></html>" % links).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        if path == "/series":
            if "sid=ok" not in cookie:
                body = b"<html><head><title>Just a moment...</title></head><body>checking your browser</body></html>"
                self.send_response(403); self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
            links = "".join('<a href="/chapter/%d">Chapter %d</a>' % (i, i) for i in range(1, 5))
            body = ("<html><head><title>Fake Series</title></head><body>%s</body></html>" % links).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        if path == "/jump2":
            self.send_response(302)
            self.send_header("Location", "/public")
            self.end_headers(); return
        if path == "/jump":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:%d/secret" % PORTB)
            self.end_headers(); return
        if path.startswith("/chapter/"):
            n = path.rsplit("/", 1)[-1]
            imgs = "".join('<div class="comic-page"><img src="http://127.0.0.1:%d/img/%s-%d.jpg"></div>'
                           % (PORTB, n, k) for k in range(1, 4))
            pad = "<!-- " + ("x" * 200) + " -->"
            body = ("<html><head><title>Chapter %s</title></head><body><div class=\"chapter-body\">%s%s</div></body></html>"
                    % (n, pad, imgs)).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        self.send_response(404); self.end_headers()

class Cdn(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        CDN_SEEN.append(self.headers.get("Cookie") or "")
        CDN_HITS.append(self.path)
        if self.path.startswith("/secret"):
            if "sid=ok" not in (self.headers.get("Cookie") or ""):
                self.send_response(403); self.end_headers(); return
            body = b"<html><head><title>Private</title></head><body><a href='/c/1'>Chapter 1</a></body></html>"
            self.send_response(200); self.send_header("Content-Type", "text/html")
        else:
            body = JPEG
            self.send_response(200); self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

for cls, port in ((Site, PORTA), (Cdn, PORTB)):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

SITE = "http://127.0.0.1:%d" % PORTA
CDN = "http://127.0.0.1:%d" % PORTB

# the switch this suite turns on is put back the way it was found, on every exit path: a later
# suite, or a person, must not inherit browser login left switched on.
def _settings():
    try:
        r = urllib.request.Request(H + "/settings", headers={"X-ESM-Token": sec})
        return json.loads(urllib.request.urlopen(r, timeout=30).read().decode() or "{}")
    except Exception:
        return {}
def _bl_now():
    s0 = _settings()
    return str((s0.get("settings") or s0 or {}).get("browserLogin") or "0")
_BL_BEFORE = _bl_now()
def _restore_bl():
    try:
        post("/settings", {"browserLogin": _BL_BEFORE})
    except Exception:
        pass
atexit.register(_restore_bl)

# --- 0. the switch is off by default: no session can be minted, and the page still reads
post("/settings", {"browserLogin": "0"})   # explicitly the shipped default, whatever an earlier run saved
off = post("/session", {"url": SITE + "/series", "cookies": [{"name": "sid", "value": "ok", "path": "/", "domain": "127.0.0.1", "secure": False, "hostOnly": True}]})
rec("browser login is off by default", not (off.get("token") or ""), "token=%r" % (off.get("token"),))
o2 = post("/manga/analyze", {"url": SITE + "/public"})
rec("public pages still read with browser login off", len(o2.get("chapters") or []) == 3, "%d chapters" % len(o2.get("chapters") or []))
o3 = post("/manga/analyze", {"url": SITE + "/series"})
rec("a site that needs a session says so and points at the switch",
    "settings" in (o3.get("error") or "").lower() and "browser login" in (o3.get("error") or "").lower(),
    (o3.get("error") or "")[:120])
post("/settings", {"browserLogin": "1"})

# --- 1. mint a session; the answer must not echo the cookie
j = post("/session", {"url": SITE + "/series", "cookie": "sid=ok; theme=dark"})
tok = j.get("token") or ""
rec("a session handle is minted", bool(tok), "handle length %d" % len(tok))
rec("the session answer does not echo the cookie", "sid=ok" not in json.dumps(j), json.dumps(j)[:80])

# --- 2. the session works on its own origin
a = post("/manga/analyze", {"url": SITE + "/series", "session": tok})
rec("the session reads the series page on its own origin", len(a.get("chapters") or []) == 4,
    "%d chapters %s" % (len(a.get("chapters") or []), (a.get("error") or "")[:80]))

# --- 3. no session, no chapters: the site refuses and we say why
b = post("/manga/analyze", {"url": SITE + "/series"})
msg = (b.get("error") or "").lower()
rec("without a session the refusal is explained", ("human check" in msg) or ("browser session" in msg), (b.get("error") or "")[:100])

# --- 4. a cookie passed in a URL is ignored outright
c = get("/manga/analyze?url=" + urllib.parse.quote(SITE + "/series", safe="") + "&cookie=sid%3Dok")
rec("a cookie passed in the URL is ignored", not (c.get("chapters") or []), "%d chapters" % len(c.get("chapters") or []))

# --- 5. a handle in a URL does nothing: the scan route is POST-only
d = get("/manga/analyze?url=" + urllib.parse.quote(SITE + "/series", safe="") + "&session=" + tok)
rec("a handle in a URL does not work", not (d.get("chapters") or []), "%d chapters via GET" % len(d.get("chapters") or []))

# --- 6. an unauthenticated caller is refused on every route that uses a session
u1 = post_noauth("/manga/analyze", {"url": SITE + "/series", "session": tok})
u2 = post_noauth("/manga/start", {"series": "x", "chapters": [], "mode": "pdf", "session": tok})
u3 = post_noauth("/session/take", {"url": SITE + "/series"})
u4 = post_noauth("/session", {"url": SITE + "/series", "cookie": "sid=ok"})
def refused(x):
    return (x.get("error") == "not allowed") or (x.get("_code") == 403)
rec("an unauthenticated scan is refused", refused(u1), json.dumps(u1)[:80])
rec("an unauthenticated start is refused", refused(u2), json.dumps(u2)[:80])
rec("an unauthenticated handle take is refused", refused(u3), json.dumps(u3)[:80])
rec("an unauthenticated session mint is refused", refused(u4), json.dumps(u4)[:80])

# --- 7. the handle is handed to the app once, and only for its own origin
t1 = post("/session/take", {"url": SITE + "/series"}).get("token") or ""
t2 = post("/session/take", {"url": SITE + "/series"}).get("token") or ""
t3 = post("/session/take", {"url": CDN + "/secret"}).get("token") or ""
rec("the app can take the handle once", bool(t1) and not t2, "first=%s second=%s" % (bool(t1), bool(t2)))
rec("a handle is not handed out for another origin", not t3, "token=%s" % bool(t3))
rec("the taken handle still works for the app", len(post("/manga/analyze", {"url": SITE + "/series", "session": t1}).get("chapters") or []) == 4)

# --- 8. the session never reaches the other origin
CDN_SEEN.clear()
post("/manga/analyze", {"url": CDN + "/secret", "session": tok})
rec("the session is not sent to another origin", all(("sid=ok" not in x) for x in CDN_SEEN),
    "%d requests to the other origin, none with the session" % len(CDN_SEEN))

# --- 8b. a redirect off the origin must not carry the session either
CDN_SEEN.clear()
post("/manga/analyze", {"url": SITE + "/jump", "session": tok})
rec("a redirect to another origin drops the session", all(("sid=ok" not in x) for x in CDN_SEEN),
    "%d requests after the redirect" % len(CDN_SEEN))

# --- 9. a real chapter becomes a PDF, and the image host never sees the session
CDN_SEEN.clear(); CDN_HITS.clear()
ch = (a.get("chapters") or [])[:1]
if ch:
    s = post("/manga/start", {"series": "SessionSafety", "chapters": ch, "mode": "pdf", "session": tok})
    job = s.get("job")
    st = {}
    t0 = time.time()
    while job and time.time() - t0 < 180:
        time.sleep(2)
        st = get("/manga/status?job=" + job)
        if st.get("status") in ("done", "error"):
            break
    out = st.get("out") or ""
    ok = st.get("status") == "done" and os.path.isdir(out) and any(f.endswith(".pdf") for f in os.listdir(out))
    rec("a chapter downloads with the session", ok, "%s %s" % (st.get("status"), (st.get("error") or "")[:100]))
    rec("the image host never received the session", all(("sid=ok" not in x) for x in CDN_SEEN),
        "%d image requests, cookie headers: %s" % (len(CDN_HITS), [x[:30] for x in CDN_SEEN[:3]]))
    rec("the images really were fetched from the other origin", len(CDN_HITS) >= 3, "%d image requests" % len(CDN_HITS))
else:
    rec("a chapter downloads with the session", False, "no chapters to try")
    rec("the image host never received the session", False, "no chapters to try")
    rec("the images really were fetched from the other origin", False, "no chapters to try")

# --- 9b. each cookie keeps its own path and Secure scope
SITE_SEEN.clear()
j2 = post("/session", {"url": SITE + "/series", "cookies": [
    {"name": "sid", "value": "ok", "path": "/series", "domain": "127.0.0.1", "secure": False, "hostOnly": True},
    {"name": "sec", "value": "zzz", "path": "/", "domain": "127.0.0.1", "secure": True, "hostOnly": True},
]})
tok2 = j2.get("token") or ""
a2 = post("/manga/analyze", {"url": SITE + "/series", "session": tok2})
got_series = [c for (pa, c) in SITE_SEEN if pa == "/series"]
rec("a path-scoped cookie is sent on its own path", any("sid=ok" in c for c in got_series),
    str(got_series[:2])[:120])
rec("a Secure cookie is not sent over plain http", all("sec=" not in c for c in got_series),
    str(got_series[:2])[:120])
SITE_SEEN.clear()
post("/manga/analyze", {"url": SITE + "/public", "session": tok2})
got_public = [c for (pa, c) in SITE_SEEN if pa == "/public"]
rec("a path-scoped cookie is not sent on another path", all("sid=" not in c for c in got_public),
    str(got_public[:2])[:120])
rec("the public page still reads without the session", bool(got_public), "%d requests" % len(got_public))

# --- 9c. the video path takes a session, never a cookie in the body
v1 = post_noauth("/download", {"url": SITE + "/video.mp4", "format": "best", "session": tok})
rec("the video path refuses an unauthenticated caller", (v1.get("error") == "not allowed") or (v1.get("_code") == 403), json.dumps(v1)[:80])
for rel in ("extension-chrome/background.js", "extension-firefox/background.js"):
    try:
        txt = open(os.path.join(D, rel), encoding="utf-8", errors="ignore").read()
    except OSError:
        txt = ""
    body = [ln for ln in txt.splitlines() if "'/download'" in ln or '"download"' in ln]
    bad = [ln for ln in body if "cookie" in ln]
    rec("the extension never sends a cookie to the video path", not bad, "; ".join(bad)[:160])

# --- 9d. a redirect inside the same origin, out of the cookie's path, drops it
SITE_SEEN.clear()
j3 = post("/session", {"url": SITE + "/jump2", "cookies": [
    {"name": "sid", "value": "ok", "path": "/jump2", "domain": "127.0.0.1", "secure": False, "hostOnly": True}]})
tok3 = j3.get("token") or ""
post("/manga/analyze", {"url": SITE + "/jump2", "session": tok3})
after = [c for (pa, c) in SITE_SEEN if pa == "/public"]
rec("a same-origin redirect out of the cookie path drops it", bool(after) and all("sid=" not in c for c in after),
    str(after[:2])[:120])

# --- 10. nothing secret in the helper log
logp = os.path.join(D, "scripts", "helper.log")
try:
    log = open(logp, encoding="utf-8", errors="ignore").read()
except OSError:
    log = ""
rec("the helper log carries no session cookie", "sid=ok" not in log, "%d bytes of log checked" % len(log))
rec("the helper log carries no handle", (not tok) or (tok not in log), "%d bytes of log checked" % len(log))

# --- 11. the shipped app and extension never put a handle or a cookie in an address
def frag_lines(path):
    try:
        txt = open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return None
    return [ln for ln in txt.splitlines() if "#manga=" in ln or "#add=" in ln]

bad = []
for rel in ("extension-chrome/background.js", "extension-firefox/background.js"):
    lines = frag_lines(os.path.join(D, rel))
    if lines is None:
        bad.append(rel + " missing"); continue
    for ln in lines:
        if "cookie" in ln.lower() or "session" in ln.lower():
            bad.append(rel + ": " + ln.strip()[:110])
rec("no extension line builds an address with a cookie or a handle", not bad, "; ".join(bad)[:200])

src_bad = []
for rel in ("extension-chrome/background.js", "extension-firefox/background.js", "app/index.html"):
    try:
        txt = open(os.path.join(D, rel), encoding="utf-8", errors="ignore").read()
    except OSError:
        continue
    for pat in ("?session=", "&session=", "?cookie=", "&cookie="):
        if pat in txt:
            src_bad.append(rel + " contains " + pat)
rec("no shipped line puts a session or a cookie in a query string", not src_bad, "; ".join(src_bad)[:200])

app_lines = frag_lines(os.path.join(D, "app", "index.html")) or []
app_bad = [ln for ln in app_lines if "p.cookie" in ln or "mgCookie" in ln or "_j.session" in ln]
rec("the app no longer reads a cookie or a handle out of an address", not app_bad, "; ".join(app_bad)[:200])

_restore_bl()
rec("browser login is back where the suite found it", _bl_now() == _BL_BEFORE, "was %s" % _BL_BEFORE)

print("\n%d/%d passed" % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
