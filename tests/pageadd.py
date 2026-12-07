"""Drive the page's own add path, the way a person does, and check where the file lands.

Every other add test calls the helper's routes directly. That is how a defect survives: the
route is right and the page builds the request differently. This one opens the real page,
clicks Add, types into the real fields, presses the real start button, and then asks aria2
itself where the file is going - not what the page says, and not what we expect.
"""
import json, os, sys, time, urllib.request

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
DEFAULT_DIR = os.path.join(HOME, "Downloads", "ESM Download")
NAME = "page-add-check.txt"
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                       "params": ["token:" + SEC] + list(params)}).encode()
    req = urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if "error" in j:
        raise RuntimeError(j["error"].get("message") or str(j["error"]))
    return j.get("result")


def jobs_named(name):
    """Every engine entry whose own reported path ends with this name."""
    out = []
    for method, args in (("aria2.tellActive", [["files", "status"]]),
                         ("aria2.tellWaiting", [0, 1000, ["files", "status"]]),
                         ("aria2.tellStopped", [0, 1000, ["files", "status"]])):
        try:
            for it in (rpc(method, args) or []):
                for f in (it.get("files") or []):
                    p = str(f.get("path") or "")
                    if p and os.path.basename(p).lower() == name.lower():
                        out.append((it.get("gid"), p))
        except Exception as e:
            rec("could ask the engine (%s)" % method, False, str(e)[:120])
    return out


# this suite is about the page's add path, not about where the app's base folder points: it
# puts the base folder back to the default first, so the folder it checks is the folder it
# means even if an earlier suite left a base folder behind
try:
    _r = urllib.request.Request(H + "/settings", data=json.dumps({"baseDir": ""}).encode(), method="POST",
                                headers={"Content-Type": "application/json", "X-ESM-Token": SEC})
    urllib.request.urlopen(_r, timeout=20).read()
except Exception as e:
    rec("the base folder could be put back to the default", False, str(e)[:120])

from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1280, "height": 860})
    pg.goto(H, wait_until="load")
    # the page keeps its own folder, progress-window and limiter choices in localStorage, and
    # not every suite opens a throwaway profile (the persistent-context ones do not). Cleared
    # here and reloaded, so this suite starts from the app's defaults and sets what it needs.
    pg.evaluate("() => { localStorage.removeItem('esmDir'); localStorage.removeItem('esmWinProg'); localStorage.removeItem('esmWinDone'); localStorage.removeItem('esmLimiter'); }")
    pg.goto(H, wait_until="load")

    pg.wait_for_selector("#btnAdd", timeout=20000)
    time.sleep(2)
    pg.evaluate("document.querySelector('#btnAdd').click()")
    pg.wait_for_selector("#addUrl", timeout=15000)
    # the helper's own /app/version is a small real file the engine can fetch, so the add
    # goes through for real instead of being refused
    pg.fill("#addUrl", H + "/app/version")
    pg.fill("#addName", NAME)
    pg.evaluate("document.querySelector('#btnStartAdd').click()")
    time.sleep(3)
    pg.screenshot(path=os.path.join(os.getcwd(), "out", "page-add.png"))
    br.close()

found = []
for _ in range(20):
    found = jobs_named(NAME)
    if found:
        break
    time.sleep(0.5)
rec("the page's add path created a job in the engine", bool(found), str(found[:3]))
if found:
    gid, path = found[0]
    rec("the engine's own path for it is inside the download folder",
        os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(DEFAULT_DIR)) + os.sep),
        path)
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            rpc(m, [gid])
        except Exception:
            pass
    time.sleep(1)
    left = os.path.join(DEFAULT_DIR, NAME)
    if os.path.exists(left):
        try:
            os.remove(left)
        except OSError:
            pass

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
