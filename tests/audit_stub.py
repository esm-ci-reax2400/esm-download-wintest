"""The audit's decisions, tested without a queue.

The audit cannot be exercised honestly through the engine: to make a job point outside the
download folders for real you would have to let it write there. So the engine is replaced by a
stub that returns a fixed queue, and the decisions are asserted directly: no add is ever
issued, a paused job is reported and never stopped, a multi-file torrent is stopped once, a
finished job's record is removed without touching its file, and a job inside the roots is not
flagged.
"""
import importlib.util
import os
import shutil
import sys
import tempfile

D = os.environ["ESM_DIR"]
tmp = tempfile.mkdtemp()
shutil.copytree(os.path.join(D, "scripts"), os.path.join(tmp, "scripts"))
spec = importlib.util.spec_from_file_location("esmh_stub", os.path.join(tmp, "scripts", "esm-helper.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

calls = []
ROOT = m.DOWNLOAD_DIR
OUT = os.path.join(tempfile.gettempdir(), "esm-outside-stub")
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def fake_aria(method, params=None):
    calls.append((method, params))
    if method == "aria2.getVersion":
        return {"version": "1.37"}
    if method == "aria2.tellActive":
        return [{"gid": "A1", "status": "active",
                 "files": [{"path": os.path.join(OUT, "a.bin"),
                            "uris": [{"uri": "http://x/a", "status": "used"}]}]},
                {"gid": "A2", "status": "active", "files": [{"path": os.path.join(ROOT, "ok.bin")}]}]
    if method == "aria2.tellWaiting":
        if params[0] == 0:
            return [{"gid": "W1", "status": "paused", "files": [{"path": os.path.join(OUT, "p.bin")}]},
                    {"gid": "W2", "status": "waiting", "dir": OUT, "out": "q.bin", "files": []}]
        return []
    if method == "aria2.tellStopped":
        if params[0] == 0:
            return [{"gid": "S1", "status": "complete", "files": [{"path": os.path.join(OUT, "done.bin")}]},
                    {"gid": "T1", "status": "active",
                     "files": [{"path": os.path.join(OUT, "f1"), "uris": [{"uri": "http://x/t", "status": "used"}]},
                               {"path": os.path.join(OUT, "f2")},
                               {"path": os.path.join(OUT, "f3")}]}]
        return []
    return None


# every call the audit makes, in order, so "logged before it acts" is asserted, not read
order = []


def recording_dl_log(name, kind, detail=""):
    order.append(("log", "%s | %s | %s" % (name, kind, detail)))


m.dl_log = recording_dl_log


def ordered_aria(method, params=None):
    order.append(("rpc", method, (params or [None])[0] if params else None))
    return fake_aria(method, params)


m.aria = ordered_aria
st = m.audit_session_paths()
forced = [p[0] for meth, p in calls if meth == "aria2.forceRemove"]
removed = [p[0] for meth, p in calls if meth == "aria2.removeDownloadResult"]
added = [meth for meth, p in calls if meth and meth.startswith("aria2.add")]

rec("the audit issues no add at all", added == [], str(added))
rec("a live job writing outside is stopped", "A1" in forced, str(forced))
rec("a job inside the roots is not flagged", not any("ok.bin" in x for x in st["flagged"]))
rec("a paused job is reported, not stopped",
    "W1" not in forced and any("p.bin" in x for x in st["paused_outside"]),
    "forced=%s paused=%s" % (forced, st["paused_outside"]))
rec("a multi-file torrent is stopped once, not once per file", forced.count("T1") == 1, str(forced))
rec("a finished job's record is removed and it is not stopped", "S1" in removed and "S1" not in forced)
rec("a job with no file path is judged by dir + out",
    any("q.bin" in x for x in st["flagged"]), str(st["flagged"]))
rec("the download folders it checked against are reported", bool(st.get("roots")), str(st.get("roots")))

idx_log = idx_rpc = None
for i, item in enumerate(order):
    if item[0] == "log" and "stopping" in item[1] and "f1" in item[1] and idx_log is None:
        idx_log = i
    if item[0] == "rpc" and item[1] == "aria2.forceRemove" and item[2] == "T1" and idx_rpc is None:
        idx_rpc = i
rec("the stop is logged before it is sent",
    idx_log is not None and idx_rpc is not None and idx_log < idx_rpc,
    "log at %s, forceRemove at %s" % (idx_log, idx_rpc))
line = order[idx_log][1] if idx_log is not None else ""
rec("that line carries the path", os.path.join(OUT, "f1") in line, line[:170])
rec("that line carries the link", "http://x/t" in line, line[:170])
rec("that line says why", "outside the download folders" in line, line[:170])

shutil.rmtree(tmp, ignore_errors=True)
print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
