"""B21: the launcher must never hand the secret to whatever holds port 6801.

Five fake servers. Two nonces prove the launcher generates random numbers; they prove nothing
about whether it checks a proof, so the servers that matter are the near misses: one that
answers /ffmpeg/status 200 and signs the nonce with the wrong key, one that echoes the nonce
back as the proof, and one that answers with a correctly formed proof for a nonce it was not
asked about. The launcher must refuse all four strangers and accept only this install's own
helper, and must never send the secret to any of them.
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

# a defaultdict, not a dict with a hand-kept key list: the old-helper case was added and its
# key was not, so every request to it raised KeyError inside the handler and the server never
# answered. Both checks then passed for the wrong reason - the connection failed, it was not
# refused - until the third one asked whether the port still answered at all.
from collections import defaultdict
seen = defaultdict(list)


def sign(key, nonce):
    return hmac.new(key.encode(), nonce.encode(), hashlib.sha256).hexdigest()


class _Base(BaseHTTPRequestHandler):
    who = ""

    def log_message(self, *a): pass

    def nonce(self):
        return (parse_qs(urlparse(self.path).query).get("n") or [""])[0]

    def answer(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Stranger(_Base):
    """A stranger squatting the port: 200 to everything, a proof-shaped string, no secret."""
    who = "stranger"

    def do_GET(self):
        seen[self.who].append((self.path, dict(self.headers)))
        self.answer({"proof": "0" * 64})


class WrongKey(_Base):
    """Answers /ffmpeg/status 200 and a correctly formed proof, computed with another key."""
    who = "wrongkey"

    def do_GET(self):
        seen[self.who].append((self.path, dict(self.headers)))
        if self.path.startswith("/ffmpeg/status"):
            return self.answer({"status": "idle"})
        self.answer({"proof": sign("not-this-installs-secret", self.nonce())})


class EchoNonce(_Base):
    """Answers /ffmpeg/status 200 and hands the nonce back as if it were a proof."""
    who = "echo"

    def do_GET(self):
        seen[self.who].append((self.path, dict(self.headers)))
        if self.path.startswith("/ffmpeg/status"):
            return self.answer({"status": "idle"})
        self.answer({"proof": self.nonce()})


class StaleProof(_Base):
    """Answers /ffmpeg/status 200 and a valid proof for a nonce that was never asked for."""
    who = "stale"

    def do_GET(self):
        seen[self.who].append((self.path, dict(self.headers)))
        if self.path.startswith("/ffmpeg/status"):
            return self.answer({"status": "idle"})
        self.answer({"proof": sign(SECRET, "00000000000000000000000000000000")})


class OldHelper(_Base):
    """An ESM Download from before the nonce check: the port answers, /hello is a 404.

    This is the case a person actually meets after installing over a copy that is still
    running. It must be classified as old and told to close the old version, and it must not
    be sent the secret on the way - it never gets the chance to prove anything."""
    who = "old"

    def do_GET(self):
        seen[self.who].append((self.path, dict(self.headers)))
        if self.path.startswith("/hello"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.answer({"status": "idle"})


class Real(_Base):
    """This install's own helper: the proof the launcher should accept."""
    who = "real"

    def do_GET(self):
        seen[self.who].append((self.path, dict(self.headers)))
        if self.path.startswith("/ffmpeg/status"):
            return self.answer({"status": "idle"})
        self.answer({"proof": sign(SECRET, self.nonce())})

for cls, label in ((Stranger, "a stranger holding the port is refused"),
                   (WrongKey, "a server that signs the nonce with the wrong key is refused"),
                   (EchoNonce, "a server that echoes the nonce back as the proof is refused"),
                   (StaleProof, "a server with a valid proof for another nonce is refused")):
    srv, port = serve(cls)
    mod.UI_URL = "http://127.0.0.1:%d/" % port
    check(label, mod.helper_up(SECRET) is False, cls.__name__)
    srv.shutdown()

# the old-build case, by name: refused, still recognised as something on the port, and the
# person is shown the close-the-old-version message without the secret being sent
so, po = serve(OldHelper)
mod.UI_URL = "http://127.0.0.1:%d/" % po
check("an old helper that answers 404 on /hello is refused", mod.helper_up(SECRET) is False, "OldHelper")
check("the old helper is still recognised as something answering the port", mod.port_answers() is True)
import ctypes
shown = []
_logs = []
_real_log = mod.log


class _FakeUser32:
    def MessageBoxW(self, hwnd, text, title, flags):
        shown.append(str(text))
        return 1


class _FakeWindll:
    user32 = _FakeUser32()


_real_windll = getattr(ctypes, "windll", None)
ctypes.windll = _FakeWindll()
patched = getattr(ctypes.windll, "user32", None) is _FakeWindll.user32
mod.log = lambda m: _logs.append(str(m))
try:
    res = mod.old_version_running() if patched else None
finally:
    mod.log = _real_log
    if _real_windll is not None:
        ctypes.windll = _real_windll
check("the launcher classifies it as an old version and says so in the log",
      patched and res is False and any("older esm download" in l.lower() for l in _logs),
      str(_logs)[:160] if patched else "could not replace the message box, so the call was skipped")
check("he is shown the close-the-old-version message",
      patched and any("older version of esm download is still running" in t.lower() for t in shown),
      str(shown)[:160] if patched else "not checked: the message box could not be replaced")
so.shutdown()

s2, p2 = serve(Real)
mod.UI_URL = "http://127.0.0.1:%d/" % p2
check("this install's own helper is accepted", mod.helper_up(SECRET) is True)
# a second call, so the freshness check below has two nonces to compare rather than one
check("a second call to the same helper is accepted too", mod.helper_up(SECRET) is True)
check("a wrong secret is refused", mod.helper_ident("not-the-secret") is False)
s2.shutdown()

sent = json.dumps(seen)
check("the secret never travelled to any of the servers", SECRET not in sent)
# one call makes this a set of one, which is always true. Two calls with the same secret
# must produce two different nonces, so the count is compared against the number of calls.
# only the proof calls count: the launcher also probes /ffmpeg/status first, and counting
# that probe as a call made this check compare four strings against five paths
hellos = [p for p, _ in seen["real"] if p.startswith("/hello")]
nonces = [p.split("n=")[-1] if "n=" in p else "" for p in hellos]
check("the nonce is fresh on every call (%d proof calls, %d distinct nonces)"
      % (len(hellos), len(set(nonces))),
      len(hellos) >= 2 and len(set(nonces)) == len(hellos), str(nonces))

print("")
print("launcher_ident: %d failed" % len(FAILED))
sys.exit(1 if FAILED else 0)
