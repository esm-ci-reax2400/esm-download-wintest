"""Arabic and emoji, from the link to the file on disk, and the subprocess reader behind it.

Most of this person's titles are Arabic. Two things have to hold for that to work at all.

A child process on Windows writes its output in the console codepage, so a title with an accent,
an Arabic word or an emoji is not valid UTF-8. The helper reads that output with
subprocess.run(text=True); without an explicit decoder the reader thread died on the first bad
byte and the whole call came back empty - which is a video download that fails with no reason
shown at all. This suite runs a real child that writes exactly those bytes.

And the name he typed has to be the name on disk, character for character. It used to arrive as
the name guessed from the link glued to the front of his own.
"""
import json, os, sys, time, urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
DEFAULT_DIR = os.path.join(HOME, "Downloads", "ESM Download")
NAME = "\u062a\u062d\u0645\u064a\u0644-\U0001f3ac-esm.txt"   # "download" + a film emoji
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(H + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-ESM-Token": SEC})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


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


# 1. the reader survives output that is not valid UTF-8
d = call("GET", "/selfcheck/decode")
txt = str(d.get("text") or "")
rec("a child process that writes non-UTF-8 bytes does not kill the reader",
    bool(d.get("ok")) and "caf" in txt, json.dumps(d)[:200])
rec("the bad byte is replaced, not dropped with the rest of the line",
    "\ufffd" in txt and txt.rstrip().endswith("ok"), repr(txt)[:160])

# 2. an Arabic and emoji name goes from the add route to the file on disk unchanged
j = call("POST", "/add", {"url": H + "/app/version", "opts": {"out": NAME}})
rec("the add route accepts an Arabic name with an emoji in it", bool(j.get("ok")), str(j)[:200])
gid = j.get("gid") or ""
want = os.path.join(DEFAULT_DIR, NAME)
if gid:
    st = {}
    for _ in range(40):
        time.sleep(0.5)
        st = rpc("aria2.tellStatus", [gid, ["status", "files"]]) or {}
        if st.get("status") in ("complete", "error"):
            break
    rec("the download with that name finishes", st.get("status") == "complete", str(st.get("status")))
    got = ((st.get("files") or [{}])[0].get("path") or "")
    rec("the engine's own path is the name he gave, character for character",
        os.path.basename(got) == NAME, repr(os.path.basename(got))[:160])
    rec("the file is on disk with that name", os.path.isfile(want), want)
    try:
        rpc("aria2.removeDownloadResult", [gid])
    except Exception:
        pass
    try:
        os.remove(want)
    except OSError:
        pass

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
