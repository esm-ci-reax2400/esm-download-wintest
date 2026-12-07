"""Two guards for fixes that otherwise rest on inspection only.

1. No picker label may carry a codec name. The labels are built by the helper's own
   list_formats2 / list_formats, so this asserts on the strings they really return,
   with a synthetic format list fed to the same code (no network, no yt-dlp).
2. The quality picked in the page overlay must be the one the add window uses. The
   window is opened with a chosen height while the quality list has a different
   first item, and the selected option must be that height.
"""
import importlib.util, json, os, re, sys, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

D = os.environ.get("ESM_DIR", "/downloads/ESM-Download")
APP = os.path.join(D, "app")
OUT = os.path.join(os.getcwd(), "out")
os.makedirs(OUT, exist_ok=True)
res = []


def rec(name, ok, note=""):
    res.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


CODEC = re.compile(r"h\.?\s?264|h\.?\s?265|hevc|aac|vp0?9|av1|opus|ac-?3|eac-?3|mp4a|avc1|opus", re.I)

# ---------------------------------------------------------------- 1. the labels
spec = importlib.util.spec_from_file_location("esm_helper", os.path.join(D, "scripts", "esm-helper.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

FAKE = {"title": "A test video", "duration": 120, "ext": "mp4", "extractor_key": "test", "formats": [
    {"format_id": "137", "height": 1080, "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4", "tbr": 4000, "filesize": 2000000},
    {"format_id": "248", "height": 1080, "vcodec": "vp9", "acodec": "none", "ext": "webm", "tbr": 3000, "filesize": 1500000},
    {"format_id": "247", "height": 720, "vcodec": "vp9", "acodec": "none", "ext": "webm", "tbr": 2500, "filesize": 900000},
    {"format_id": "43", "height": 360, "vcodec": "avc1.42001e", "acodec": "mp4a.40.2", "ext": "mp4", "tbr": 800, "filesize": 300000},
    {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "abr": 128, "filesize": 900000},
    {"format_id": "251", "vcodec": "none", "acodec": "opus", "ext": "webm", "abr": 160, "filesize": 1100000},
]}
mod.run_ytdlp = lambda *a, **k: json.loads(json.dumps(FAKE))

rich = mod.list_formats2("https://example.invalid/v")
labels = [v["label"] for v in rich["video"]] + [a["label"] for a in rich["audio"]]
bad = [l for l in labels if CODEC.search(l)]
rec("no codec name in any label the picker builds", not bad, json.dumps(labels)[:300])
rec("every video label names the container it will land in",
    bool(rich["video"]) and all(re.search(r" - (MP4|MKV)$", v["label"]) for v in rich["video"]), json.dumps([v["label"] for v in rich["video"]])[:200])
by_h = {v["height"]: v["label"] for v in rich["video"]}
rec("an H.264 stream is offered as MP4", by_h.get(1080, "").endswith("- MP4"), by_h.get(1080, ""))
rec("a stream that cannot be MP4 is offered as MKV", by_h.get(720, "").endswith("- MKV"), by_h.get(720, ""))

flat = mod.list_formats("https://example.invalid/v")
flat_labels = [f["label"] for f in flat]
bad2 = [l for l in flat_labels if CODEC.search(l)]
rec("no codec name in the add window's quality list either", not bad2, json.dumps(flat_labels)[:300])

# ---------------------------------------------------------------- 2. the hand-off
PORT = 8944
BASE = "http://127.0.0.1:%d" % PORT


class App(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        fp = os.path.join(APP, "index.html" if p in ("/", "/index.html") else p.lstrip("/"))
        if not os.path.isfile(fp):
            self.send_response(404); self.end_headers(); return
        b = open(fp, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PORT), App).serve_forever, daemon=True).start()

FORMATS = [{"id": "bv*[height<=2160]+ba/b[height<=2160]", "label": "2160p - MP4", "size": "~3.4 GB"},
           {"id": "bv*[height<=1080]+ba/b[height<=1080]", "label": "1080p - MP4", "size": "~1.2 GB"},
           {"id": "bv*[height<=480]+ba/b[height<=480]", "label": "480p - MP4", "size": "~320 MB"},
           {"id": "ba", "label": "Audio only (mp3, ffmpeg)", "size": "~9 MB"}]
WANT = "bv*[height<=480]+ba/b[height<=480]"

try:
    from playwright.sync_api import sync_playwright
except Exception as e:                      # a missing browser library must not hide the label checks
    rec("the browser library is available for the hand-off check", False, str(e)[:160])
    sync_playwright = None

if sync_playwright:
  with sync_playwright() as pw:
      try:
          br = pw.chromium.launch(channel="msedge", headless=True)   # the browser the machine already has
      except Exception:
          br = pw.chromium.launch(headless=True)
      pg = br.new_page(viewport={"width": 560, "height": 300})

      def fulfil(route, body):
          route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

      pg.route("**/formats*", lambda r: fulfil(r, FORMATS))
      pg.route("**/title*", lambda r: fulfil(r, {"title": "A test video"}))
      add = {"url": "https://www.youtube.com/watch?v=test123", "name": "A test video",
             "referer": "https://www.youtube.com/", "height": "480"}
      pg.goto("%s/index.html#add=%s" % (BASE, urllib.parse.quote(json.dumps(add))), wait_until="load")
      try:
          pg.wait_for_function("() => { const s=document.querySelector('#addQuality'); return s && s.options.length > 1; }", timeout=20000)
      except Exception as e:
          rec("the add window lists qualities", False, str(e)[:160])
      got = pg.evaluate("""() => { const s=document.querySelector('#addQuality');
          return {value:s.value, text:s.options[s.selectedIndex] ? s.options[s.selectedIndex].textContent : '',
                  first:s.options[0] ? s.options[0].textContent : '', n:s.options.length}; }""")
      rec("the list starts with a different quality, so the check means something",
          "2160p" in (got.get("first") or ""), json.dumps(got)[:200])
      rec("the add window opens on the height chosen above the video",
          got.get("value") == WANT and "480p" in (got.get("text") or ""), json.dumps(got)[:200])
      pg.screenshot(path=os.path.join(OUT, "picker-handoff.png"))
      br.close()

ok = all(r[1] for r in res)
print("\n%d/%d passed" % (sum(1 for r in res if r[1]), len(res)), flush=True)
sys.exit(0 if ok else 1)
