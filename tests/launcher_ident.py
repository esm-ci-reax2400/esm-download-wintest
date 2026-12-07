"""B21: the launcher must never hand the secret to whatever holds port 6801.

Two fake servers: one that answers 200 to everything (a stranger squatting the port) and
one that signs the nonce the way the real helper does. The launcher must refuse the first
and accept the second, and must not send the secret to either.
"""
import importlib.util, os, sys, threading, hmac, hashlib, json, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.environ.get("ESM_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
spec = importlib.util.spec_from_file_location("esm_start", os.path.join(ROOT, "scripts", "start-esm.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

SECRET = open(os.path.join(ROOT, "scripts", "secret.txt"), encoding="ascii").read().strip()
FAILED = []

def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ((" - " + extra) if extra else ""))
    if not cond:
        FAILED.append(name)

def serve(handler_cls):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]

seen = {"stranger": [], "real": []}

class Stranger(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        seen["stranger"].append((self.path, dict(self.headers)))
        body = json.dumps({"proof": "0" * 64}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

class Real(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        seen["real"].append((self.path, dict(self.headers)))
        q = parse_qs(urlparse(self.path).query)
        n = (q.get("n") or [""])[0]
        body = json.dumps({"proof": hmac.new(SECRET.encode(), n.encode(), hashlib.sha256).hexdigest()}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

s1, p1 = serve(Stranger)
mod.UI_URL = "http://127.0.0.1:%d/" % p1
check("a stranger holding the port is refused", mod.helper_up(SECRET) is False)
s1.shutdown()

s2, p2 = serve(Real)
mod.UI_URL = "http://127.0.0.1:%d/" % p2
check("this install's own helper is accepted", mod.helper_up(SECRET) is True)
# a second call, so the freshness check below has two nonces to compare rather than one
check("a second call to the same helper is accepted too", mod.helper_up(SECRET) is True)
check("a wrong secret is refused", mod.helper_ident("not-the-secret") is False)
s2.shutdown()

sent = json.dumps(seen)
check("the secret never travelled to either server", SECRET not in sent)
# one call makes this a set of one, which is always true. Two calls with the same secret
# must produce two different nonces, so the count is compared against the number of calls.
real_calls = seen["real"]
nonces = [p.split("n=")[-1] for p, _ in real_calls]
check("the nonce is fresh on every call (%d calls, %d distinct nonces)"
      % (len(real_calls), len(set(nonces))),
      len(real_calls) >= 2 and len(set(nonces)) == len(real_calls), str(nonces))

print("")
print("launcher_ident: %d failed" % len(FAILED))
sys.exit(1 if FAILED else 0)
