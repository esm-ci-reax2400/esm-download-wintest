"""The engine action door: four decisions that must hold on it.

The page used to send aria2 its own pause, resume and remove calls, and a job that had just
finished made aria2 answer HTTP 400 - a console error no script can suppress. The door is one
route now, /engine/act, and it has to answer four things correctly.

a. without the token it is 403 and nothing changes.
b. resume of a job whose own destination is outside the download folders is refused and the
   job stays paused. This is the case the door could have reopened: an add is checked when it
   is given a folder, a resume is not given one.
c. acting on a gid the engine no longer holds answers 200 with gone - an answer, not an error.
d. an engine that is not answering is an error, not gone. That branch is proved against the
   helper's own function with the engine stubbed out: killing aria2 mid-run would take every
   later suite with it, and a check that destroys the run is not a check.
"""
import importlib.util, json, os, shutil, sys, tempfile, time, urllib.request, urllib.error

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
OUTSIDE = os.path.join(HOME, "esm-outside-resume")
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
            return r.status, json.loads(r.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8", "replace") or "{}")


def rpc(method, params):
    b = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                    "params": ["token:" + SEC] + list(params)}).encode()
    req = urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        # aria2 answers 400 to some of its own calls, and the 1.2.11 build is exactly where that
        # happens. An engine answer is not a broken harness: the message comes back as a
        # RuntimeError so the caller can record it.
        raise RuntimeError("engine said HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:160]))
    if "error" in j:
        raise RuntimeError(j["error"].get("message") or str(j["error"]))
    return j.get("result")


def drop(gid):
    """Remove a gid and its result, tolerating the engine's own refusals.

    Cleanup must not be able to fail the suite: on a build where the engine answers 400 to a
    remove of something it already dropped, a raising cleanup would end the run with a
    traceback instead of the checks this suite exists for."""
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            rpc(m, [gid])
        except Exception:
            pass


# ---- a. no token, no state change. The op is resume on a paused job, so a door that acted
# anyway would show up as a status change: pause on a paused job could not change anything.
gid_a = rpc("aria2.addUri", [["http://127.0.0.1:1/nothing"], {"pause": "true"}])
st_before = rpc("aria2.tellStatus", [gid_a, ["status"]])["status"]
code, body = post("/engine/act", {"op": "resume", "gid": gid_a}, token=False)
st_after = rpc("aria2.tellStatus", [gid_a, ["status"]])["status"]
rec("a no token on the engine action door is refused", code == 403, "status %s" % code)
rec("a and nothing changed", st_before == st_after, "%s -> %s" % (st_before, st_after))
drop(gid_a)

# ---- b. a paused job whose own destination is outside stays paused on resume
os.makedirs(OUTSIDE, exist_ok=True)
gid_b = rpc("aria2.addUri", [["http://127.0.0.1:1/nothing"],
                             {"dir": OUTSIDE, "out": "esm-resume-outside.txt", "pause": "true"}])
shown = rpc("aria2.tellStatus", [gid_b, ["files", "dir", "status"]])
planted = ((shown.get("files") or [{}])[0] or {}).get("path") or ""
rec("b the planted job's own reported path is the outside one",
    os.path.normcase(os.path.normpath(planted)).lower().endswith("esm-resume-outside.txt"), repr(planted))
code, body = post("/engine/act", {"op": "resume", "gid": gid_b})
# "outside" is True on this build and the path itself on 1.2.11: both mean refused, so the
# check is on the fact, not on the shape
rec("b resume of a job pointing outside the download folders is refused",
    code == 200 and bool((body or {}).get("outside")), str(body)[:140])
still = rpc("aria2.tellStatus", [gid_b, ["status"]])["status"]
rec("b and the job is still paused", still == "paused", still)
rec("b and the refusal does not name the path back to the page",
    OUTSIDE.lower() not in json.dumps(body).lower(), str(body)[:140])
drop(gid_b)

# ---- c. a gid the engine no longer holds is "gone", with 200
gid_c = rpc("aria2.addUri", [["http://127.0.0.1:1/nothing"], {"pause": "true"}])
drop(gid_c)
code, body = post("/engine/act", {"op": "remove", "gid": gid_c})
rec("c acting on a gid the engine no longer holds answers 200 with gone",
    code == 200 and (body or {}).get("gone") is True, "status %s %s" % (code, str(body)[:120]))

# ---- d. an engine that is not answering is an error, not gone
tmp = tempfile.mkdtemp()
shutil.copytree(os.path.join(D, "scripts"), os.path.join(tmp, "scripts"))
spec = importlib.util.spec_from_file_location("esmh_act", os.path.join(tmp, "scripts", "esm-helper.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
# a build that has no gone/error split at all is the case this check exists for: say so
# rather than dying on an AttributeError, which reads like a broken harness
if not hasattr(m, "_act_failure"):
    rec("d the engine action door tells a missing job from a dead engine", False,
        "this build has no _act_failure: every engine failure is answered the same way")
    print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
    sys.exit(1)
m._engine_answers = lambda: False
down = m._act_failure(RuntimeError("Connection refused"))
rec("d an engine that is not answering is an error, not gone",
    (down or {}).get("gone") is not True and bool((down or {}).get("error")), str(down)[:140])
m._engine_answers = lambda: True
gone = m._act_failure(RuntimeError("GID 0123456789abcdef is not found"))
rec("d and the engine's own not-found, with the engine answering, is gone",
    (gone or {}).get("gone") is True, str(gone)[:140])
rec("d neither answer carries a path", "\\" not in json.dumps(down) + json.dumps(gone),
    json.dumps(down)[:80])

# ---- e. the mirror action is on the door too. The page used to send aria2.changeUri itself,
# so a job that had just finished made the browser log a failed request.
gid_e = rpc("aria2.addUri", [["http://127.0.0.1:1/nothing"], {"pause": "true"}])
code, body = post("/engine/act", {"op": "mirror", "gid": gid_e, "uri": "http://127.0.0.1:1/other"})
rec("e a mirror link on a live job is accepted", code == 200 and (body or {}).get("ok") is True,
    "status %s %s" % (code, str(body)[:120]))
code, body = post("/engine/act", {"op": "mirror", "gid": gid_e, "uri": "javascript:alert(1)"})
rec("e and anything that is not a link is refused",
    code == 200 and (body or {}).get("ok") is not True, "status %s %s" % (code, str(body)[:120]))
drop(gid_e)
code, body = post("/engine/act", {"op": "mirror", "gid": gid_e, "uri": "http://127.0.0.1:1/other"})
rec("e a mirror on a gid the engine no longer holds is gone, not an error",
    code == 200 and (body or {}).get("gone") is True, "status %s %s" % (code, str(body)[:120]))

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
