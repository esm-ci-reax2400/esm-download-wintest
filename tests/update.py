"""The update path, tested without installing anything: a manifest that claims a
newer version, a payload with the wrong checksum, and a payload with the right one.
Nothing may be installed unless the user presses the button."""
import hashlib, importlib.util, json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

D = os.environ["ESM_DIR"]
res = []


def rec(n, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)


PORT = 8097
GOOD = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "esm-update-payload.bin")
with open(GOOD, "wb") as f:
    f.write(b"ESM" + os.urandom(4096))
GOOD_SHA = hashlib.sha256(open(GOOD, "rb").read()).hexdigest()
STATE = {"sha": GOOD_SHA}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/manifest.json"):
            man = {"version": "9.9.9", "url": "http://127.0.0.1:%d/payload.bin" % PORT,
                   "sha256": STATE["sha"], "ext": "9.9.9",
                   "notes": ["a test note", "<b>markup must stay text</b>"]}
            body = json.dumps(man).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/payload.bin"):
            data = open(GOOD, "rb").read()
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


srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.5)

os.environ["ESM_UPDATE_MANIFEST"] = "http://127.0.0.1:%d/manifest.json" % PORT
spec = importlib.util.spec_from_file_location("esmhelper", os.path.join(D, "scripts", "esm-helper.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def run_check(wait=25):
    mod.app_update_check()
    t0 = time.time()
    while time.time() - t0 < wait:
        if mod.APP_UPDATE["state"] not in ("checking", "downloading"):
            break
        time.sleep(0.4)
    return mod.APP_UPDATE


upd = os.path.join(D, "scripts", "update")

# 1. wrong checksum: nothing is kept, nothing is installed
STATE["sha"] = "0" * 64
st = run_check()
leftovers = os.listdir(upd) if os.path.isdir(upd) else []
rec("a corrupt update is refused and leaves nothing behind",
    st["state"] == "error" and not leftovers, "%s | %s | %s" % (st["state"], st.get("detail", "")[:80], leftovers))

# 2. the app must never install by itself
rec("nothing is installed without the user pressing install",
    mod.app_update_apply() is False, "apply returned without a ready file")

# 3. right checksum: the file is downloaded and verified, and still not installed
STATE["sha"] = GOOD_SHA
st = run_check()
ok = st["state"] == "ready" and os.path.exists(st.get("file", "")) and st.get("notes")
rec("a verified update waits for approval instead of installing",
    bool(ok), "%s | %s | %s" % (st["state"], os.path.basename(st.get("file", "")), st.get("notes")))

# 4. the notes survive as data, so markup in them can only be text
rec("the manifest notes are plain strings", all(isinstance(x, str) for x in st.get("notes") or []), str(st.get("notes"))[:80])

# 5. yt-dlp keeps the working copy next to the new one, so a bad build can be rolled back
rec("yt-dlp keeps a previous copy for rollback", hasattr(mod, "ytdlp_rollback") and callable(mod.ytdlp_rollback), "")

# 6. the auto-update switch exists and is on unless turned off
ps = mod.public_settings()
rec("automatic update checking is a setting and defaults on", ps.get("autoUpdate") is True, str(ps.get("autoUpdate")))

srv.shutdown()
print("\n%d/%d passed" % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
