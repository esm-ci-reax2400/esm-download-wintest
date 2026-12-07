"""A folder he picks in the window must work, and a folder nobody picked must still be refused.

The batch window let him pick any folder and then refused it at Confirm with
"That folder is outside the download folders", because the folder had to be inside a download
root and nothing he picked was ever added to one. Now picking it makes it a download folder,
kept in the settings, and the helper still keeps ONE answer to "where may a download go": the
audit, the resume door, the session scrub and /mkdir all read the same list.

This suite sets its own state, asserts, and puts everything back, including the settings list
it found at the start.
"""
import json, os, shutil, sys, time, urllib.request, urllib.error

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
RPC = "http://127.0.0.1:6800/jsonrpc"
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
FOLDER = os.path.join(HOME, "esm-extra-folder-test")
MISSING = os.path.join(HOME, "esm-folder-that-is-not-there")
DRIVE = os.path.splitdrive(HOME)[0] + "\\"
URL = H + "/app/version"
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def call(path, body=None, token=True, timeout=40):
    hdr = {"Content-Type": "application/json"}
    if token:
        hdr["X-ESM-Token"] = SEC
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(H + path, data=data, headers=hdr,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:200]}
    except Exception as e:
        return 0, {"error": str(e)[:200]}


def aria(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "x", "method": method,
                       "params": ["token:" + SEC] + list(params)}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if "error" in j:
        raise RuntimeError(str(j["error"]))
    return j.get("result")


def norm(p):
    return os.path.normcase(os.path.abspath(p))


def batch_into(folder):
    return call("/batchadd", {"items": [{"url": URL}], "folder": "", "dir": folder, "start": False})


def drop(gids):
    for g in gids or []:
        for meth in ("aria2.remove", "aria2.forceRemove"):
            try:
                aria(meth, [g])
                break
            except Exception:
                continue
        try:
            aria("aria2.removeDownloadResult", [g])
        except Exception:
            pass


c, before = call("/settings")
rec("settings answers and carries the added-folders list",
    c == 200 and isinstance(before.get("extraDirs"), list), "status %s" % c)
was = [norm(p) for p in (before.get("extraDirs") or [])]

# a folder he picked: it exists on disk, and it is outside every download folder
shutil.rmtree(FOLDER, ignore_errors=True)
os.makedirs(FOLDER, exist_ok=True)
try:
    c, j = batch_into(FOLDER)
    rec("a batch into a folder nobody picked is still refused",
        j.get("ok") is False and "outside the download folders" in str(j.get("error")),
        str(j.get("error"))[:90])

    c, j = call("/folder/add", {"path": MISSING})
    rec("adding a folder that does not exist is refused",
        j.get("ok") is False and "does not exist" in str(j.get("error")), str(j.get("error"))[:90])

    c, j = call("/folder/add", {"path": D})
    rec("adding the program folder is refused (an uninstall would delete it)",
        j.get("ok") is False and "inside the program folder" in str(j.get("error")),
        str(j.get("error"))[:90])

    c, j = call("/folder/add", {"path": DRIVE})
    rec("adding a bare drive root is refused",
        j.get("ok") is False and "inside the drive" in str(j.get("error")), str(j.get("error"))[:90])

    c, j = call("/folder/add", {"path": FOLDER})
    rec("the folder he picked is added", c == 200 and j.get("ok") is True, str(j)[:120])

    c, s2 = call("/settings")
    added = [norm(p) for p in (s2.get("extraDirs") or [])]
    roots = [norm(p) for p in (s2.get("roots") or [])]
    rec("the added folder is in the settings and in the download folders",
        norm(FOLDER) in added and norm(FOLDER) in roots, "added %d, roots %d" % (len(added), len(roots)))

    c, j = batch_into(FOLDER)
    gids = j.get("gids") or []
    rec("the same batch now goes into that folder",
        j.get("ok") is True and len(gids) == 1 and norm(j.get("dir") or "") == norm(FOLDER),
        str(j)[:140])
    if gids:
        try:
            d = aria("aria2.tellStatus", [gids[0], ["dir"]]) or {}
        except Exception as e:
            d = {"dir": "error %s" % e}
        rec("the engine is writing into that folder, not somewhere else",
            norm(d.get("dir") or "") == norm(FOLDER), str(d.get("dir"))[:90])

    c, a = call("/audit")
    aroots = [norm(p) for p in (a.get("roots") or [])] if isinstance(a, dict) else []
    rec("the audit compares against the same list, so it will not stop that job",
        norm(FOLDER) in aroots, "%d roots" % len(aroots))

    c, j = call("/folder/remove", {"path": FOLDER})
    rec("a folder a live job is still saving in is not removed",
        j.get("ok") is False and "still saving" in str(j.get("error")), str(j.get("error"))[:90])

    drop(gids)
    time.sleep(1)
    c, j = call("/folder/remove", {"path": FOLDER})
    rec("the folder is removed once nothing is using it", j.get("ok") is True, str(j)[:120])

    c, s3 = call("/settings")
    after = [norm(p) for p in (s3.get("extraDirs") or [])]
    rec("the added-folders list is back to what this suite found", after == was,
        "before %s after %s" % (was, after))

    c, j = batch_into(FOLDER)
    rec("the rule is back: that folder is refused again",
        j.get("ok") is False and "outside the download folders" in str(j.get("error")),
        str(j.get("error"))[:90])
finally:
    shutil.rmtree(FOLDER, ignore_errors=True)

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
