"""Two questions that were only ever argued from the code, settled on Windows:

U4: does aria2 accept ".." or an absolute path in "out"?
U5: can a folder name on NTFS carry "<" and reach the folder bar?
"""
import json, os, subprocess, sys, tempfile, urllib.request, urllib.error

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
RPC = "http://127.0.0.1:6800/jsonrpc"
H = "http://127.0.0.1:6801"
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def say(name, note=""):
    """A measurement, not a pass/fail: it is recorded either way."""
    print("MEASURED " + name + (" - " + note if note else ""), flush=True)


def aria(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                       "params": ["token:" + SEC] + list(params)}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if "error" in j:
        raise RuntimeError(j["error"].get("message") or str(j["error"]))
    return j.get("result")


base = tempfile.mkdtemp(prefix="esm-path-")
base = os.path.join(base, "inside")
os.makedirs(base, exist_ok=True)
src = H + "/app/version"          # a small real file the engine can fetch

CASES = [
    ("dotdot-slash", "../escaped.txt"),
    ("dotdot-backslash", "..\\escaped.txt"),
    ("deep-dotdot", "..\\..\\escaped.txt"),
    ("absolute-c", "C:\\esm-escaped-abs.txt"),
    ("absolute-slash", "/esm-escaped-slash.txt"),
    ("subdir", "sub/ok.txt"),
]

for name, out in CASES:
    try:
        gid = aria("aria2.addUri", [[src], {"dir": base, "out": out, "pause": "true"}])
    except Exception as e:
        say("aria2.addUri refused out=%r" % out, str(e)[:160])
        continue
    try:
        st = aria("aria2.tellStatus", [gid, ["files", "dir"]])
        path = ((st.get("files") or [{}])[0] or {}).get("path") or ""
    except Exception as e:
        path = ""
        say("tellStatus failed for out=%r" % out, str(e)[:120])
    inside = os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(base)))
    say("out=%r -> %r" % (out, path), "inside the chosen folder" if inside else "ESCAPED THE FOLDER")
    rec("aria2 keeps out=%r inside dir" % out, inside or name == "subdir", path or "no path")
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [gid])
        except Exception:
            pass

# ---- the same question through the app's own batch path (B10): a caller-supplied name
def post(path, body, token=True):
    hdr = {"Content-Type": "application/json"}
    if token:
        hdr["X-ESM-Token"] = SEC
    req = urllib.request.Request(H + path, data=json.dumps(body).encode(), headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:200]}


for hostile in ("..\\..\\escaped-name.txt", "C:\\esm-escaped-name.txt", "../escaped-name.txt"):
    code, j = post("/batchadd", {"folder": "", "items": [{"url": src, "name": hostile}], "start": False, "dir": base})
    gids = (j or {}).get("gids") or []
    if not gids:
        say("/batchadd name=%r -> nothing added" % hostile, str(j)[:160])
        rec("/batchadd with name=%r does not write outside the folder" % hostile, True, "nothing added")
        continue
    try:
        st = aria("aria2.tellStatus", [gids[0], ["files"]])
        path = ((st.get("files") or [{}])[0] or {}).get("path") or ""
    except Exception as e:
        path = ""
    inside = os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(base)))
    say("/batchadd name=%r -> %r" % (hostile, path), "inside" if inside else "ESCAPED")
    rec("/batchadd with name=%r stays inside the folder" % hostile, inside, path or "no path")
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [gids[0]])
        except Exception:
            pass

# ---- U5: can a folder on NTFS carry markup at all?
evil = '<img src=x onerror=alert(1)>'
p = os.path.join(base, evil)
try:
    os.makedirs(p, exist_ok=True)
    made = os.path.isdir(p)
except OSError as e:
    made = False
    say("NTFS refused a folder named %r" % evil, str(e)[:120])
rec("a folder name with < > cannot exist on this filesystem", not made,
    "created" if made else "refused by Windows")

# ---- and if one could, does the folder bar escape it?  (the shipped page, run under node)
page = urllib.request.urlopen(H + "/", timeout=20).read().decode("utf-8", "replace")
start = page.find("function dirCrumbHtml")
if start < 0:
    rec("the folder bar escapes a hostile folder name", False, "dirCrumbHtml not found in the page")
else:
    end = page.find("\nfunction ", start + 10)
    fn = page[start:end if end > start else start + 1200]
    js = ("const safeText=(v)=>String(v??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"
          "'\"':'&quot;',\"'\":'&#39;'}[c]));\n" + fn +
          "\nprocess.stdout.write(dirCrumbHtml('C:\\\\x\\\\<img src=x onerror=alert(1)>'));\n")
    tf = os.path.join(base, "crumb.js")
    open(tf, "w", encoding="utf-8").write(js)
    try:
        out = subprocess.run(["node", tf], capture_output=True, text=True, timeout=60)
        html = (out.stdout or "") + (out.stderr or "")[:200]
        say("folder bar output", html[:300])
        rec("the folder bar escapes a hostile folder name", "<img" not in html and "&lt;img" in html, html[:120])
    except FileNotFoundError:
        say("node not present: the folder bar check was skipped", "")
    except Exception as e:
        rec("the folder bar escapes a hostile folder name", False, str(e)[:120])

print("PATH SUMMARY: %d/%d" % (sum(1 for x in res if x), len(res)))
sys.exit(0 if all(res) else 1)
