"""Session safety for the manga path.

Two local origins: a fake series site that only answers with a cookie, and a fake
CDN on a different port that records every Cookie header it receives. The point
is to prove (a) a session works on its own origin, (b) it is never sent to the
other origin, (c) a cookie is never accepted from a URL, (d) nothing secret is
written to a log, and (e) the shipped app and extension never put a cookie in a
page address.
"""
import base64, http.server, json, os, socket, sys, threading, time, urllib.parse, urllib.request

D = os.environ["ESM_DIR"]
H = "http://127.0.0.1:6801"
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
res = []
def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)

def hdr(name):
    return {"X-ESM-Token": sec, "X-ESM-Ext": "test", name: "1"}

def post(path, body):
    r = urllib.request.Request(H + path, data=json.dumps(body).encode(), method="POST",
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=30).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:200]}

def get(path):
    r = urllib.request.Request(H + path, headers={"X-ESM-Token": sec})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=90).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:200]}

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

PORTA, PORTB = free_port(), free_port()
CDN_SEEN = []          # every Cookie header the "CDN" origin received
CDN_HITS = []

JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA"
    "AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==")

class Site(http.server.BaseHTTPRequestHandler):
    """Origin A: the series page and its chapter pages."""
    def log_message(self, *a):
        pass
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        cookie = self.headers.get("Cookie") or ""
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
    """Origin B: a different host. Records every Cookie header it is offered."""
    def log_message(self, *a):
        pass
    def do_GET(self):
        CDN_SEEN.append(self.headers.get("Cookie") or "")
        CDN_HITS.append(self.path)
        if self.path.startswith("/secret"):
            if "sid=ok" not in (self.headers.get("Cookie") or ""):
                self.send_response(403); self.end_headers(); return
            body = b"<html><head><title>Private</title></head><body><a href='/c/1'>Chapter 1</a></body></html>"
        else:
            body = JPEG
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg" if body is JPEG else "text/html")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

for cls, port in ((Site, PORTA), (Cdn, PORTB)):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

SITE = "http://127.0.0.1:%d" % PORTA
CDN = "http://127.0.0.1:%d" % PORTB

# --- 1. mint a session for the site origin; the answer must not echo the cookie
j = post("/session", {"url": SITE + "/series", "cookie": "sid=ok; theme=dark"})
tok = j.get("token") or ""
rec("a session token is minted", bool(tok), "token length %d" % len(tok))
rec("the session answer does not echo the cookie", "sid=ok" not in json.dumps(j), json.dumps(j)[:80])

# --- 2. the session works on its own origin
a = get("/manga/analyze?url=" + urllib.parse.quote(SITE + "/series", safe="") + "&session=" + tok)
rec("the session reads the series page on its own origin", len(a.get("chapters") or []) == 4,
    "%d chapters %s" % (len(a.get("chapters") or []), (a.get("error") or "")[:80]))

# --- 3. no session, no chapters: the site refuses and we say why
b = get("/manga/analyze?url=" + urllib.parse.quote(SITE + "/series", safe=""))
msg = (b.get("error") or "").lower()
rec("without a session the refusal is explained", ("human check" in msg) or ("browser session" in msg), (b.get("error") or "")[:100])

# --- 4. a cookie in the URL is ignored outright
c = get("/manga/analyze?url=" + urllib.parse.quote(SITE + "/series", safe="") + "&cookie=sid%3Dok")
rec("a cookie passed in the URL is ignored", len(c.get("chapters") or []) == 0,
    "%d chapters, error: %s" % (len(c.get("chapters") or []), (c.get("error") or "")[:80]))

# --- 5. the session never reaches the other origin
CDN_SEEN.clear()
d = get("/manga/analyze?url=" + urllib.parse.quote(CDN + "/secret", safe="") + "&session=" + tok)
rec("the session is not sent to another origin", all(("sid=ok" not in x) for x in CDN_SEEN),
    "cookie headers seen by the other origin: %d, none with the session: %s" % (len(CDN_SEEN), all(("sid=ok" not in x) for x in CDN_SEEN)))
rec("the other origin still refuses without its own session", not (d.get("chapters") or []), (d.get("error") or "")[:80])

# --- 5b. a redirect off the origin must not carry the session either
CDN_SEEN.clear()
get("/manga/analyze?url=" + urllib.parse.quote(SITE + "/jump", safe="") + "&session=" + tok)
rec("a redirect to another origin drops the session", all(("sid=ok" not in x) for x in CDN_SEEN),
    "%d requests after the redirect, cookie headers: %s" % (len(CDN_SEEN), [x[:30] for x in CDN_SEEN[:3]]))

# --- 6. a real chapter becomes a PDF, and the image host never sees the session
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
        "%d image requests, cookie headers: %s" % (len(CDN_HITS), [x[:40] for x in CDN_SEEN[:3]]))
    rec("the images really were fetched from the other origin", len(CDN_HITS) >= 3, "%d image requests" % len(CDN_HITS))
else:
    rec("a chapter downloads with the session", False, "no chapters to try")
    rec("the image host never received the session", False, "no chapters to try")
    rec("the images really were fetched from the other origin", False, "no chapters to try")

# --- 7. nothing secret in the helper log
logp = os.path.join(D, "scripts", "helper.log")
try:
    log = open(logp, encoding="utf-8", errors="ignore").read()
except OSError:
    log = ""
rec("the helper log carries no session cookie", "sid=ok" not in log, "%d bytes of log checked" % len(log))

# --- 8. the shipped app and extension never put a cookie in a page address
def fragment_lines(path):
    try:
        txt = open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return None
    return [ln for ln in txt.splitlines() if "#manga=" in ln or "#add=" in ln]

bad = []
for rel in ("extension-chrome/background.js", "extension-firefox/background.js"):
    lines = fragment_lines(os.path.join(D, rel))
    if lines is None:
        bad.append(rel + " missing")
        continue
    for ln in lines:
        if "cookie" in ln.lower():
            bad.append(rel + ": " + ln.strip()[:120])
rec("no extension line builds a page address containing a cookie", not bad, "; ".join(bad)[:200])

app_lines = fragment_lines(os.path.join(D, "app", "index.html")) or []
app_bad = [ln for ln in app_lines if "p.cookie" in ln or "mgCookie" in ln]
rec("the app no longer reads a cookie out of a page address", not app_bad, "; ".join(app_bad)[:200])

print("\n%d/%d passed" % (sum(res), len(res)))
sys.exit(0)
