"""Does a name a page or a person puts in the add window stay inside the folder?

The window used to set aria2's "out" itself, and aria2 accepts ".." in it (measured on
Windows), so the name in that field reached the disk untouched. Every add now goes through
the helper's /add, and this asks that door directly with the hostile names.
"""
import json, os, sys, time, urllib.request, urllib.error

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
RPC = "http://127.0.0.1:6800/jsonrpc"
HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
DEFAULT_DIR = os.path.join(HOME, "Downloads", "ESM Download")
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
        return e.code, {"error": e.read().decode("utf-8", "replace")[:200]}


def aria(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                       "params": ["token:" + SEC] + list(params)}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if "error" in j:
        raise RuntimeError(j["error"].get("message") or str(j["error"]))
    return j.get("result")


def file_path_of(gid):
    st = aria("aria2.tellStatus", [gid, ["files", "dir"]])
    return ((st.get("files") or [{}])[0] or {}).get("path") or ""


def inside(path, folder):
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(folder)))


src = H + "/app/version"          # a small real file the engine can fetch

HOSTILE = [
    ("dotdot-slash", "../../escaped-add.txt"),
    ("dotdot-backslash", "..\\..\\escaped-add.txt"),
    ("absolute", "C:\\esm-escaped-add.txt"),
    ("deep", "..\\..\\..\\escaped-add.txt"),
]

for label, name in HOSTILE:
    code, j = post("/add", {"url": src, "opts": {"out": name, "pause": "true"}})
    if not (j or {}).get("ok"):
        rec("/add with out=%r refused or neutralised" % name, True, str(j)[:120])
        continue
    gid = j["gid"]
    p = file_path_of(gid)
    rec("/add keeps out=%r inside the default folder" % name, inside(p, DEFAULT_DIR),
        "%s -> %s" % (name, p))
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [gid])
        except Exception:
            pass

# a name that comes from a link, the way the window guesses it
code, j = post("/add", {"url": "https://example.com/a/%2e%2e%2f%2e%2e%2fevil.exe",
                        "opts": {"out": "../../evil.exe", "pause": "true"}})
if (j or {}).get("ok"):
    p = file_path_of(j["gid"])
    rec("a link whose name decodes to ../../evil.exe stays inside", inside(p, DEFAULT_DIR), p)
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [j["gid"]])
        except Exception:
            pass
else:
    rec("a link whose name decodes to ../../evil.exe stays inside", True, "refused")

# options that are not on the allowlist must not reach the engine
code, j = post("/add", {"url": src, "opts": {"allow-overwrite": "true", "out": "plain.txt", "pause": "true"}})
if (j or {}).get("ok"):
    opt = aria("aria2.getOption", [j["gid"]])
    rec("an option that is not on the allowlist is dropped", str(opt.get("allow-overwrite")) != "true",
        "allow-overwrite=%r" % opt.get("allow-overwrite"))
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [j["gid"]])
        except Exception:
            pass
else:
    rec("an option that is not on the allowlist is dropped", True, "refused")

# a scheme that is not a download, and a folder that is not there
code, j = post("/add", {"url": "file:///C:/Windows/win.ini"})
rec("file:// is refused", (j or {}).get("ok") is False, str(j)[:100])
code, j = post("/add", {"url": src, "opts": {"dir": "C:\\no-such-folder-esm"}})
rec("a folder that does not exist is refused", (j or {}).get("ok") is False, str(j)[:100])
code, j = post("/add", {"url": src}, token=False)
rec("/add without the token is refused", code == 403, "status %s" % code)

# the separator case: "ESM Download2" starts with "ESM Download" as text but is another
# folder, so it must not count as inside
sibling = DEFAULT_DIR + "2"
code, j = post("/add", {"url": src, "opts": {"dir": sibling, "pause": "true"}})
rec("a sibling folder whose name starts with the root's name is refused",
    (j or {}).get("ok") is False and "outside" in str((j or {}).get("error")), str(j)[:140])
rec("and nothing was created there", not os.path.exists(sibling), sibling)

# /batchadd is a second door and takes a folder too. The field is "dir" - the name the app's
# batch dialog sends. This case passed for the wrong reason once: it posted "out_dir", the
# helper reads no such field, the batch landed in the default folder, and the assertion read
# ok/error on a request that never carried the folder at all.
code, j = post("/batchadd", {"items": [{"url": src}], "dir": sibling})
rec("/batchadd refuses an outside folder",
    (j or {}).get("ok") is False and "outside" in str((j or {}).get("error")), str(j)[:140])
rec("/batchadd created nothing there either", not os.path.exists(sibling), sibling)

# the folder field is a name inside the batch root, never a path that climbs out of it
climb = os.path.join(HOME, "Downloads", "escaped-batch")
code, j = post("/batchadd", {"items": [{"url": src}], "dir": DEFAULT_DIR, "folder": "..\\..\\escaped-batch"})
rec("/batchadd refuses a folder name that climbs out",
    (j or {}).get("ok") is False and "not a name inside" in str((j or {}).get("error")), str(j)[:140])
rec("and that batch created nothing outside the root", not os.path.exists(climb), climb)

# the same door inside the roots still works: a fresh folder is made and the link goes in
binside = os.path.join(DEFAULT_DIR, "esm-batch-%d" % int(time.time()))
code, j = post("/batchadd", {"items": [{"url": src}], "dir": binside, "start": False})
rec("/batchadd adds into a fresh folder inside the roots",
    (j or {}).get("ok") is True and (j or {}).get("added") == 1 and os.path.isdir(binside),
    str(j)[:140])
for g in ((j or {}).get("gids") or []):
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [g])
        except Exception:
            pass
if os.path.isdir(binside):
    try:
        os.rmdir(binside)
    except OSError:
        pass

# the torrent door obeys the same rule, and the message proves the refusal came from the
# folder rule rather than from the dummy torrent below
code, j = post("/add", {"torrent": "ZDQ6aW5mbw==", "opts": {"dir": sibling}})
rec("the torrent path refuses an outside folder",
    (j or {}).get("ok") is False and "outside" in str((j or {}).get("error")), str(j)[:140])

# a folder inside the roots that does not exist yet IS created: the old test passed for the
# wrong reason, because its path was outside the roots and never reached this code
fresh = os.path.join(DEFAULT_DIR, "esm-fresh-%d" % int(time.time()))
code, j = post("/add", {"url": src, "opts": {"dir": fresh, "pause": "true"}})
rec("a missing folder inside the roots is created",
    (j or {}).get("ok") is True and os.path.isdir(fresh), str(j)[:140])
if (j or {}).get("ok"):
    for m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            aria(m, [j["gid"]])
        except Exception:
            pass
if os.path.isdir(fresh):
    try:
        os.rmdir(fresh)
    except OSError:
        pass

# one real download into the default folder, left there for the uninstall check
code, j = post("/add", {"url": src, "opts": {"out": "esm-uninstall-check.txt", "dir": DEFAULT_DIR}})
kept = ""
if (j or {}).get("ok"):
    gid = j["gid"]
    for _ in range(40):
        st = aria("aria2.tellStatus", [gid, ["status", "files"]])
        if st.get("status") == "complete":
            kept = ((st.get("files") or [{}])[0] or {}).get("path") or ""
            break
        time.sleep(0.5)
rec("a plain download lands in the default folder", bool(kept) and inside(kept, DEFAULT_DIR), kept or "not complete")
rec("the default folder is not inside the install folder",
    not inside(DEFAULT_DIR, D), "%s vs %s" % (DEFAULT_DIR, D))
if kept:
    open(os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm-kept-file.txt"), "w").write(kept)

print("ADDPATH SUMMARY: %d/%d" % (sum(1 for x in res if x), len(res)))
sys.exit(0 if all(res) else 1)
