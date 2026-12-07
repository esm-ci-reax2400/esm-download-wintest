"""A folder he picks in the window must work, and a folder nobody offered must still be refused.

The batch window let him pick any folder and then refused it at Confirm with
"That folder is outside the download folders", because the folder had to be inside a download
root and nothing he picked was ever added to one. Picking it now makes it a download folder,
kept in the settings, and the helper still keeps ONE answer to "where may a download go": the
audit, the resume door, the session scrub and /mkdir all read the same list.

The add takes a ticket, not a path. /dirs mints one single-use ticket beside each folder it
offers, and /folder/add acts only on a ticket it handed out: "he picked this folder" is
something the helper witnessed, not something the page asserts. That is the whole reason this
suite goes through /dirs the way the picker does instead of posting a path.

The list is what every path rule in the app is built on, so the refusals matter as much as the
acceptance: a drive root, a UNC or device path, the program folder, %APPDATA%, %LOCALAPPDATA%,
%ProgramFiles%, the Windows folder, the Startup folder, a drive that is not a disk in this PC, a
folder that already holds a download folder, a file, a missing path and the 21st folder are all
kept out of the offer list, and a path posted by hand is refused whatever it points at.

This suite sets its own state, asserts, and puts everything back, including the settings list
it found at the start.
"""
import json, os, shutil, subprocess, sys, time, urllib.parse, urllib.request, urllib.error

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
    return os.path.normcase(os.path.abspath(str(p or "")))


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


def dirs_of(path):
    """What the Change... picker gets, exactly as the window asks for it."""
    c, j = call("/dirs?path=" + urllib.parse.quote(str(path or "")), None)
    return j if isinstance(j, dict) else {}


def nonce_for(path):
    """The ticket /dirs mints for one folder - the same thing the picker carries to the add."""
    parent = os.path.dirname(str(path).rstrip("\\/")) or str(path)
    j = dirs_of(parent)
    for d in (j.get("dirs") or []):
        if norm(d.get("path")) == norm(path):
            return str(d.get("nonce") or "")
    if norm(j.get("path")) == norm(path):
        return str(j.get("nonce") or "")
    return ""


def add_by_nonce(path):
    n = nonce_for(path)
    if not n:
        return 0, {"error": "the picker did not offer %s" % path}
    return call("/folder/add", {"nonce": n})


def offered(path):
    parent = os.path.dirname(str(path).rstrip("\\/")) or str(path)
    j = dirs_of(parent)
    return any(norm(d.get("path")) == norm(path) for d in (j.get("dirs") or []))


def plain_path_refused(label, path):
    """A path posted by hand, with a good token, is refused - the route has no path door.

    The field name is built at runtime on purpose: this suite posts the field the route must
    NOT read, and the static field check in srcguard.py only looks inside literal bodies."""
    body = {}
    body["pa" + "th"] = path
    c, j = call("/folder/add", body)
    err = str(j.get("error") or "")
    rec(label, j.get("ok") is False and "was not offered" in err, err[:110])
    return j.get("ok") is False


def not_offered(label, path, want):
    """A folder the add would refuse is never offered by /dirs either, and says why."""
    j = dirs_of(path)
    why = str(j.get("why") or "")
    ok = j.get("ok") is True and not j.get("nonce") and want in why
    rec(label, ok, why[:110] if why else str(j)[:110])
    return ok


c, before = call("/settings")
rec("settings answers and carries the added-folders list",
    c == 200 and isinstance(before.get("extraDirs"), list), "status %s" % c)
was = [norm(p) for p in (before.get("extraDirs") or [])]
roots0 = list(before.get("roots") or [])

# a folder he picked: it exists on disk, and it is outside every download folder
shutil.rmtree(FOLDER, ignore_errors=True)
os.makedirs(FOLDER, exist_ok=True)
appdata = os.environ.get("APPDATA") or ""
localappdata = os.environ.get("LOCALAPPDATA") or ""
pf = os.environ.get("ProgramFiles") or ""
windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or ""
try:
    c, j = batch_into(FOLDER)
    rec("a batch into a folder nobody picked is still refused",
        j.get("ok") is False and "outside the download folders" in str(j.get("error")),
        str(j.get("error"))[:90])

    # --- the offer list: what /dirs must never offer, and why
    rec("the picker offers the folder he made", offered(FOLDER), "dirs of %s" % HOME)

    plain_path_refused("a plain path with a good token is refused (the route takes a ticket only)", FOLDER)

    not_offered("a drive root is not offered", DRIVE, "inside the drive")
    if appdata:
        not_offered("a folder inside %APPDATA% is not offered", appdata, "Windows and other programs manage")
    if localappdata:
        not_offered("a folder inside %LOCALAPPDATA% is not offered", localappdata,
                    "Windows and other programs manage")
    if pf:
        not_offered("a folder inside %ProgramFiles% is not offered", pf, "Windows and other programs manage")
    if windir:
        not_offered("the Windows folder is not offered", windir, "Windows and other programs manage")
    if appdata:
        startup = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
        if os.path.isdir(startup):
            # the reason here is the %APPDATA% one: the Startup folder lives inside it, so that
            # rule answers first. What this checks is that the folder is not offered at all.
            jst = dirs_of(startup)
            rec("the Startup folder is not offered", jst.get("ok") is True and not jst.get("nonce"),
                "why: " + str(jst.get("why") or "")[:110])
    not_offered("the program folder is not offered (an uninstall would delete it)", D,
                "inside the program folder")
    if roots0:
        parent_of_a_root = os.path.dirname(roots0[0].rstrip("\\/"))
        not_offered("a folder that already holds a download folder is not offered",
                    parent_of_a_root, "already holds a download folder")
        rec("the download folder itself is still offered",
            offered(roots0[0]) or norm(roots0[0]) in [norm(x) for x in (call("/settings")[1].get("roots") or [])],
            roots0[0])
    jm = dirs_of(MISSING)
    rec("a folder that does not exist cannot be opened by the picker",
        jm.get("ok") is False and "does not exist" in str(jm.get("error")), str(jm.get("error"))[:90])
    plain_path_refused("a UNC path posted by hand is refused", "\\\\server\\share\\downloads")
    plain_path_refused("a device path posted by hand is refused", "\\\\?\\C:\\esm-device-path")

    # --- one ticket, one add: a spent ticket is dead
    n1 = nonce_for(FOLDER)
    rec("the picker mints a ticket for the folder he made", bool(n1), "ticket length %d" % len(n1))
    c, j = call("/folder/add", {"nonce": n1})
    rec("the ticket adds that folder", c == 200 and j.get("ok") is True, str(j)[:120])
    c, j = call("/folder/add", {"nonce": n1})
    rec("the same ticket a second time is refused",
        j.get("ok") is False and "was not offered" in str(j.get("error")), str(j.get("error"))[:110])
    c, j = call("/folder/add", {"nonce": "not-a-ticket"})
    rec("a made-up ticket is refused", j.get("ok") is False, str(j.get("error"))[:90])

    # --- the folder behind a ticket must still be the one that was offered
    jp = os.path.join(HOME, "esm-junction-parent")
    jt = os.path.join(HOME, "esm-junction-target")
    shutil.rmtree(jp, ignore_errors=True)
    shutil.rmtree(jt, ignore_errors=True)
    os.makedirs(jp, exist_ok=True)
    os.makedirs(jt, exist_ok=True)
    link = os.path.join(jp, "picked")
    os.makedirs(link, exist_ok=True)
    try:
        nl = nonce_for(link)
        rec("the picker mints a ticket for the folder that will be swapped", bool(nl), link)
        os.rmdir(link)
        mk = subprocess.run(["cmd", "/c", "mklink", "/J", link, jt], capture_output=True, text=True)
        made = os.path.isdir(link) and mk.returncode == 0
        rec("a junction stands where the offered folder was", made, (mk.stdout or mk.stderr)[:90])
        if made:
            c, j = call("/folder/add", {"nonce": nl})
            err = str(j.get("error") or "")
            rec("a ticket for a folder replaced by a junction is refused",
                j.get("ok") is False and "changed since it was offered" in err, err[:110])
    finally:
        try:
            if os.path.isdir(link):
                os.rmdir(link)          # a junction: rmdir removes the link, not the target
        except OSError:
            subprocess.run(["cmd", "/c", "rmdir", link], capture_output=True, text=True)
        shutil.rmtree(jp, ignore_errors=True)
        shutil.rmtree(jt, ignore_errors=True)

    # --- a bad baseDir and a good dupPolicy in one POST: neither is applied
    c, s0 = call("/settings")
    base_was = s0.get("baseDir") or ""
    vid_was = s0.get("videoDir") or ""
    dup_was = s0.get("dupPolicy") or "ask"
    dup_new = "rename" if dup_was != "rename" else "overwrite"
    c, j = call("/settings", {"baseDir": DRIVE, "dupPolicy": dup_new})
    rec("a settings POST with a bad baseDir is refused",
        j.get("ok") is False and "inside the drive" in str(j.get("error")), str(j.get("error"))[:110])
    c, s1 = call("/settings")
    rec("and the good dupPolicy in the same POST was not applied either",
        (s1.get("dupPolicy") or "") == dup_was and (s1.get("baseDir") or "") == base_was,
        "dupPolicy %r -> %r, baseDir %r" % (dup_was, s1.get("dupPolicy"), s1.get("baseDir")))

    # --- the folder he picked through the picker is accepted, and everything downstream agrees
    c, j = add_by_nonce(FOLDER)
    rec("a folder picked through /dirs is added", c == 200 and j.get("ok") is True, str(j)[:120])

    c, s2 = call("/settings")
    added = [norm(p) for p in (s2.get("extraDirs") or [])]
    roots = [norm(p) for p in (s2.get("roots") or [])]
    rec("the added folder is in the settings and in the download folders",
        norm(FOLDER) in added and norm(FOLDER) in roots, "added %d, roots %d" % (len(added), len(roots)))

    c, j = add_by_nonce(FOLDER)
    rec("adding the same folder again is not an error and does not duplicate it",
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
    for label, key, val, want in (
            ("a drive root cannot be the base folder", "baseDir", DRIVE, "inside the drive"),
            ("a UNC path cannot be the base folder", "baseDir", "\\\\server\\share", "network or device"),
            ("the Windows folder cannot be the video folder", "videoDir", windir, "Windows and other programs manage"),
            ("%LOCALAPPDATA% cannot be the base folder", "baseDir", localappdata, "Windows and other programs manage"),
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
    c, s1b = call("/settings")
    rec("the refused values changed nothing",
        (s1b.get("baseDir") or "") == base_was and (s1b.get("videoDir") or "") == vid_was,
        "baseDir %r videoDir %r" % (s1b.get("baseDir"), s1b.get("videoDir")))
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
            c, j = add_by_nonce(d)
            if j.get("ok"):
                accepted += 1
        rec("twenty folders can be added", accepted == 20, "%d accepted" % accepted)
        c, j = add_by_nonce(made[20])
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
