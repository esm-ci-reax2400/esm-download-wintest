"""A folder he picks in the window must work, and a folder nobody picked must still be refused.

The batch window let him pick any folder and then refused it at Confirm with
"That folder is outside the download folders", because the folder had to be inside a download
root and nothing he picked was ever added to one. Now picking it makes it a download folder,
kept in the settings, and the helper still keeps ONE answer to "where may a download go": the
audit, the resume door, the session scrub and /mkdir all read the same list.

The list is what every path rule in the app is built on, so the refusals matter as much as the
acceptance: a drive root, a UNC or device path, the program folder, %APPDATA%, %ProgramFiles%,
the Windows folder, a folder that already holds a download folder, a file, a missing path, an
empty string, a path Windows cannot use, and the 21st folder are all refused here.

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


def refused(label, body, want, extra=None):
    c, j = call("/folder/add", body)
    err = str(j.get("error") or "")
    ok = j.get("ok") is False and want in err and (extra is None or extra in err)
    rec(label, ok, err[:110] if err else str(j)[:110])
    return err


c, before = call("/settings")
rec("settings answers and carries the added-folders list",
    c == 200 and isinstance(before.get("extraDirs"), list), "status %s" % c)
was = [norm(p) for p in (before.get("extraDirs") or [])]
roots0 = list(before.get("roots") or [])

# a folder he picked: it exists on disk, and it is outside every download folder
shutil.rmtree(FOLDER, ignore_errors=True)
os.makedirs(FOLDER, exist_ok=True)
try:
    c, j = batch_into(FOLDER)
    rec("a batch into a folder nobody picked is still refused",
        j.get("ok") is False and "outside the download folders" in str(j.get("error")),
        str(j.get("error"))[:90])

    # --- what the list must never accept
    refused("an empty path is refused", {"path": ""}, "No folder given")
    refused("a path that does not exist is refused", {"path": MISSING}, "does not exist")
    afile = os.path.join(HOME, "esm-not-a-folder.txt")
    open(afile, "w").write("x")
    try:
        refused("a file is refused", {"path": afile}, "is a file, not a folder")
    finally:
        os.remove(afile)
    refused("a drive root is refused", {"path": DRIVE}, "inside the drive")
    refused("a UNC path is refused", {"path": "\\\\server\\share\\downloads"}, "network or device")
    refused("a device path is refused", {"path": "\\\\?\\C:\\esm-device-path"}, "network or device")
    appdata = os.environ.get("APPDATA") or ""
    if appdata:
        refused("a folder inside %APPDATA% is refused", {"path": appdata}, "Windows and other programs manage")
    pf = os.environ.get("ProgramFiles") or ""
    if pf:
        refused("a folder inside %ProgramFiles% is refused", {"path": pf}, "Windows and other programs manage")
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or ""
    if windir:
        refused("the Windows folder is refused", {"path": windir}, "Windows and other programs manage")
    refused("the program folder is refused (an uninstall would delete it)",
            {"path": D}, "inside the program folder")
    long_path = os.path.join(HOME, "esm-long", "a" * 120, "b" * 120, "c" * 60)
    refused("a path Windows cannot use is refused", {"path": long_path}, "longer than Windows")
    if roots0:
        parent_of_a_root = os.path.dirname(roots0[0].rstrip("\\/"))
        refused("a folder that already holds a download folder is refused",
                {"path": parent_of_a_root}, "already holds a download folder")

    # --- the folder he picked is accepted, and everything downstream agrees
    c, j = call("/folder/add", {"path": FOLDER})
    rec("the folder he picked is added", c == 200 and j.get("ok") is True, str(j)[:120])

    c, s2 = call("/settings")
    added = [norm(p) for p in (s2.get("extraDirs") or [])]
    roots = [norm(p) for p in (s2.get("roots") or [])]
    rec("the added folder is in the settings and in the download folders",
        norm(FOLDER) in added and norm(FOLDER) in roots, "added %d, roots %d" % (len(added), len(roots)))

    c, j = call("/folder/add", {"path": FOLDER})
    rec("adding the same folder twice is not an error and does not duplicate it",
        j.get("ok") is True and len([p for p in (call("/settings")[1].get("extraDirs") or [])]) == len(added),
        str(j)[:100])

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
    logged = ""
    try:
        logged = open(os.path.join(D, "scripts", "helper.log"), encoding="utf-8", errors="replace").read()
    except OSError:
        pass
    rec("the run log prints the roots the audit used",
        "ESM: audit roots:" in logged and norm(FOLDER) in logged.lower(),
        "helper.log %d bytes" % len(logged))

    c, j = call("/folder/remove", {"path": FOLDER})
    err = str(j.get("error") or "")
    rec("a folder a live job is still saving in is not removed, and the answer names the job",
        j.get("ok") is False and "still saving" in err and (gids and gids[0] in err),
        err[:120])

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

    # --- the same rule on the settings route: baseDir and videoDir become download folders,
    # and that route is reachable from the page, so a page could otherwise widen the roots to
    # the whole disk with one POST
    c, s0 = call("/settings")
    base_was = s0.get("baseDir") or ""
    vid_was = s0.get("videoDir") or ""
    for label, key, val, want in (
            ("a drive root cannot be the base folder", "baseDir", DRIVE, "inside the drive"),
            ("a UNC path cannot be the base folder", "baseDir", "\\\\server\\share", "network or device"),
            ("the Windows folder cannot be the video folder", "videoDir", windir, "Windows and other programs manage"),
            ("the program folder cannot be the base folder", "baseDir", D, "inside the program folder")):
        if not val:
            continue
        c, j = call("/settings", {key: val})
        rec(label, j.get("ok") is False and want in str(j.get("error")), str(j.get("error"))[:110])
    if roots0:
        c, j = call("/settings", {"baseDir": os.path.dirname(roots0[0].rstrip("\\/"))})
        rec("a folder that holds a download folder cannot be the base folder",
            j.get("ok") is False and "already holds a download folder" in str(j.get("error")),
            str(j.get("error"))[:110])
    c, s1 = call("/settings")
    rec("the refused values changed nothing",
        (s1.get("baseDir") or "") == base_was and (s1.get("videoDir") or "") == vid_was,
        "baseDir %r videoDir %r" % (s1.get("baseDir"), s1.get("videoDir")))
    c, j = call("/settings", {"baseDir": FOLDER})
    rec("a folder of his own is accepted as the base folder", j.get("ok") is True, str(j)[:100])
    c, s2b = call("/settings")
    rec("and it becomes a download folder",
        norm(FOLDER) in [norm(x) for x in (s2b.get("roots") or [])], str(s2b.get("baseDir"))[:60])
    c, j = call("/settings", {"baseDir": base_was})
    rec("the base folder is put back", j.get("ok") is True, str(j)[:80])

    # --- the cap: 20 folders, and the 21st says so
    parent = os.path.join(HOME, "esm-extra-cap-test")
    shutil.rmtree(parent, ignore_errors=True)
    made, gids2 = [], []
    try:
        for i in range(21):
            d = os.path.join(parent, "f%02d" % i)
            os.makedirs(d, exist_ok=True)
            made.append(d)
        accepted = 0
        for d in made[:20]:
            c, j = call("/folder/add", {"path": d})
            if j.get("ok"):
                accepted += 1
        rec("twenty folders can be added", accepted == 20, "%d accepted" % accepted)
        c, j = call("/folder/add", {"path": made[20]})
        rec("the 21st folder is refused and says why",
            j.get("ok") is False and "20 added folders" in str(j.get("error")), str(j.get("error"))[:90])
    finally:
        for d in made:
            try:
                call("/folder/remove", {"path": d})
            except Exception:
                pass
        shutil.rmtree(parent, ignore_errors=True)
    c, s4 = call("/settings")
    rec("the list is back to what this suite found after the cap test",
        [norm(x) for x in (s4.get("extraDirs") or [])] == was, str(s4.get("extraDirs"))[:80])
finally:
    try:
        call("/folder/remove", {"path": FOLDER})
    except Exception:
        pass
    shutil.rmtree(FOLDER, ignore_errors=True)

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
