"""The extension's OWN request to the helper, made by the extension in a real browser.

Every other suite calls the helper directly, with the token, so none of them could see that the
page-extraction path was a GET with no token: the helper refused it with "not allowed" on every
page, and the panel then said "No supported page extraction or direct file was found. Reason:
not allowed" - which reads like the page is unsupported.

This asks the extension itself, and then makes the same call without a token so the refusal is
shown next to it: if the two answers were the same, the check would prove nothing.
"""
import json, os, sys, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

D = os.environ["ESM_DIR"]
EXT = os.path.join(D, "extension-chrome")
H = "http://127.0.0.1:6801"
PORT = 8947
PAGE = "http://127.0.0.1:%d/watch?v=esm-extget" % PORT
OUT = os.path.join(os.getcwd(), "out")
os.makedirs(OUT, exist_ok=True)
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def get(path, token=None, timeout=20):
    hdr = {}
    if token:
        hdr["X-ESM-Token"] = token
    try:
        with urllib.request.urlopen(urllib.request.Request(H + path, headers=hdr), timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, str(e)


BODY = ("<!doctype html><html><head><meta charset=\"utf-8\"><title>esm extget</title></head>"
        "<body><h1>a page with no media on it</h1></body></html>")


class H2(BaseHTTPRequestHandler):
    def do_GET(self):
        b = BODY.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), H2)
threading.Thread(target=srv.serve_forever, daemon=True).start()

c, j = get("/app/version")
rec("the helper is answering before the extension is asked", c == 200 and "version" in j, "status %s" % c)

c, body = get("/formats2?url=" + urllib.request.quote(PAGE))
rec("a helper request with no token is still refused, and that is what 'not allowed' is",
    c == 403 and "not allowed" in body, "status %s %s" % (c, body[:60]))

T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm-extget")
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
    pg.goto(PAGE, wait_until="load")
    pg.wait_for_timeout(1500)
    sw = None
    for _ in range(24):
        if ctx.service_workers:
            sw = ctx.service_workers[0]
            break
        pg.wait_for_timeout(500)
    rec("the extension's service worker is running", sw is not None,
        "attached" if sw else "no service worker")
    if sw:
        # ask from the popup, not from the worker itself: chrome.runtime.sendMessage does not
        # deliver a message back to the context that sent it, so a worker asking itself is
        # answered with "Receiving end does not exist" whatever the extension does. The popup
        # is also the surface he actually uses.
        ext_id = ""
        try:
            ext_id = sw.url.split("//", 1)[1].split("/", 1)[0]
        except Exception:
            ext_id = ""
        rec("the extension has a page to ask from (its popup)", bool(ext_id), ext_id or "no extension id")
        got = {"ok": False, "error": "the popup never opened"}
        if ext_id:
            ext_pg = ctx.new_page()
            try:
                ext_pg.goto("chrome-extension://%s/popup.html" % ext_id, wait_until="load")
                ext_pg.wait_for_timeout(700)
                got = ext_pg.evaluate("""async (u) => {
                  return await new Promise(res => {
                    chrome.runtime.sendMessage({type:'esm.formats', pageUrl:u, postUrl:u}, x => {
                      const e = chrome.runtime.lastError;
                      res(x || {ok:false, error: e ? e.message : 'no reply from the extension'});
                    });
                  });
                }""", PAGE)
            except Exception as e:
                got = {"ok": False, "error": str(e)[:160]}
            finally:
                try:
                    ext_pg.close()
                except Exception:
                    pass
        err = str((got or {}).get("error") or "")
        ok = (got or {}).get("ok") is True
        transport = ("receiving end does not exist" in err.lower()
                     or "no reply from the extension" in err.lower()
                     or "the popup never opened" in err.lower())
        rec("the extension answered the page-extraction request at all", not transport, err[:160])
        rec("the helper's refusal is not what came back to the extension",
            (not transport) and "not allowed" not in err.lower(),
            ("answered ok with %d format(s)" % len(got.get("formats") or [])) if ok else err[:160])
        rec("it reached the helper and got a real answer, not a transport error",
            ok or ((not transport) and ("No supported page extraction" in err or "no formats" in err.lower()
                   or "not a supported" in err.lower())),
            err[:160])
        pg.screenshot(path=os.path.join(OUT, "extget.png"))
    ctx.close()

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
