"""Does the app refuse a folder outside its download folders, on every door that takes one?

Three doors take a folder: /download (video), /add (a link), /mkdir (a new folder). Each one
must answer with an error and must not create the folder. A refusal that still creates the
folder is not a refusal, so the folder's absence is checked, not only the reply.
"""
import json, os, sys, urllib.request, urllib.error

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
OUTSIDE = os.path.join(HOME, "esm-outside-refuse")
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def post(path, body, token=True, timeout=30):
    hdr = {"Content-Type": "application/json"}
    if token:
        hdr["X-ESM-Token"] = SEC
    req = urllib.request.Request(H + path, data=json.dumps(body).encode(), headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8", "replace") or "{}")


if os.path.isdir(OUTSIDE):
    for n in os.listdir(OUTSIDE):
        try:
            os.remove(os.path.join(OUTSIDE, n))
        except OSError:
            pass
    os.rmdir(OUTSIDE)

st, body = post("/download", {"url": "https://example.com/v.mp4", "format": "ba",
                              "dir": OUTSIDE, "start": "now"})
rec("/download refuses an outside folder", st == 400, "status %s %s" % (st, str(body)[:120]))
rec("/download created no folder there", not os.path.exists(OUTSIDE), OUTSIDE)

st, body = post("/add", {"url": "https://example.com/f.bin", "opts": {"dir": OUTSIDE}})
rec("/add refuses an outside folder", st == 200 and body.get("ok") is False,
    "status %s %s" % (st, str(body)[:120]))
rec("/add created no folder there", not os.path.exists(OUTSIDE), OUTSIDE)

# the field is "path" - the name the route reads. It posted "base" until this run, the helper
# ignored it, the folder was made in the default download folder, and the check failed for a
# reason that had nothing to do with the rule it was testing.
st, body = post("/mkdir", {"path": OUTSIDE, "name": "made"})
rec("/mkdir refuses an outside base", st == 200 and body.get("ok") is False,
    "status %s %s" % (st, str(body)[:120]))
rec("/mkdir created no folder there", not os.path.exists(OUTSIDE), OUTSIDE)

# and the same folder inside the roots still works, so the refusal is about the place, not
# about folders in general
INSIDE = os.path.join(HOME, "Downloads", "ESM Download")
st, body = post("/mkdir", {"path": INSIDE, "name": "esm-inside-refuse-check"})
made = os.path.join(INSIDE, "esm-inside-refuse-check")
rec("/mkdir still creates a folder inside the roots", st == 200 and body.get("ok") is True,
    str(body)[:120])
if os.path.isdir(made):
    try:
        os.rmdir(made)
    except OSError:
        pass

# a folder the user has chosen for videos is a download folder; one that was never chosen is
# not, and the only difference between the two requests is that /settings recorded the choice
picked = os.path.join(HOME, "esm-picked-videos")
st, body = post("/download", {"url": "https://example.com/v.mp4", "format": "ba",
                              "dir": picked, "start": "now"})
rec("a folder that was never chosen is refused", st == 400, "status %s %s" % (st, str(body)[:100]))
st, body = post("/settings", {"videoDir": picked})
rec("/settings records the chosen video folder", st == 200 and (body or {}).get("ok") is not False,
    str(body)[:100])
st, body = post("/download", {"url": "https://example.com/v.mp4", "format": "ba",
                              "dir": picked, "start": "now"})
rec("the same folder is accepted once it has been chosen", st == 200 and (body or {}).get("started") is True,
    "status %s %s" % (st, str(body)[:100]))
# put the setting back so nothing later inherits it
post("/settings", {"videoDir": ""})

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
