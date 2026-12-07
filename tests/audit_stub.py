"""The audit's decisions, tested without a queue.

The audit cannot be exercised honestly through the engine: to make a job point outside the
download folders for real you would have to let it write there. So the engine is replaced by a
stub that returns a fixed queue, and the decisions are asserted directly: no add is ever
issued, a paused job outside the roots is reported and taken out of the queue (a paused job left
in the queue is one press away from writing outside), a multi-file torrent is stopped once, a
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
                    {"gid": "W2", "status": "waiting", "dir": OUT, "out": "q.bin", "files": []},
                    # a paused job with three files, all outside: the case where acting per file
                    # instead of per job would show up as three stops or three adds
                    {"gid": "P3", "status": "paused",
                     "files": [{"path": os.path.join(OUT, "p3a.bin"),
                                "uris": [{"uri": "http://x/p3", "status": "used"}]},
                               {"path": os.path.join(OUT, "p3b.bin")},
                               {"path": os.path.join(OUT, "p3c.bin")}]}]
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
# the rule changed with 1.2.8: a paused job outside the roots is not left sitting in the queue
# with its outside destination, because resume would then write there. It is reported, marked so
# every resume is refused, and taken out of the queue.
rec("a paused job outside the roots is reported",
    any("p.bin" in x for x in st["paused_outside"]), str(st["paused_outside"]))
rec("a paused job outside the roots is taken out of the queue",
    "W1" in forced and "W1" in removed, "forced=%s removed=%s" % (forced, removed))
rec("and it is marked so a resume is refused while it points there",
    m.RESUME_BLOCK.get("W1", "").replace("\\", "/").endswith("p.bin"),
    str(m.RESUME_BLOCK)[:120])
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
rec("the stop was logged at all", idx_log is not None, "log at %s" % idx_log)
rec("the stop was sent at all", idx_rpc is not None, "forceRemove at %s" % idx_rpc)
rec("the stop is logged before it is sent",
    idx_log is not None and idx_rpc is not None and idx_log < idx_rpc,
    "log at %s, forceRemove at %s" % (idx_log, idx_rpc))
line = order[idx_log][1] if idx_log is not None else ""
rec("that line carries the path", os.path.join(OUT, "f1") in line, line[:170])
rec("that line carries the link", "http://x/t" in line, line[:170])
rec("that line says why", "outside the download folders" in line, line[:170])

# --- B34: a paused job with three files outside the roots is one job, not three ------------
logs = [item[1] for item in order if item[0] == "log"]
p3_lines = [l for l in logs if "p3a.bin" in l or "p3b.bin" in l or "p3c.bin" in l]
rec("a paused job with three files outside is reported once, not once per file",
    len(p3_lines) == 1, "%d lines: %s" % (len(p3_lines), p3_lines[:3]))
rec("that one line says it is paused and why it is going",
    bool(p3_lines) and "paused" in p3_lines[0], p3_lines[0][:160] if p3_lines else "(no line)")
rec("a paused job with three files outside is taken out once, not once per file",
    forced.count("P3") == 1 and "P3" in removed, "forced=%s removed=%s" % (forced, removed))


def add_opts(calls_):
    """(method, opts) for every add the code issued, in the shape aria2 takes them."""
    out = []
    for meth, prm in calls_:
        if meth and meth.startswith("aria2.add"):
            opts = prm[1] if isinstance(prm, list) and len(prm) > 1 else {}
            out.append((meth, opts or {}))
    return out


def keeps_pause(calls_):
    """True when no add is issued, or every add carries pause=true. A job that was paused must
    never start because something put it back in the queue."""
    return all(str(o.get("pause", "")).lower() in ("true", "1") for _, o in add_opts(calls_))


rec("the audit issues no add for a three-file job outside the roots (not 1, not 3)",
    len(add_opts(calls)) == 0, str(add_opts(calls))[:160])
# the predicate above is what would catch a re-add that loses the pause flag, so it is proved
# to fail on the shape it hunts: three adds, one per file, with no pause in the options
per_file = [("aria2.addUri", [["http://x/p3"], {"dir": OUT, "out": "p3a.bin"}]),
            ("aria2.addUri", [["http://x/p3"], {"dir": OUT, "out": "p3b.bin"}]),
            ("aria2.addUri", [["http://x/p3"], {"dir": OUT, "out": "p3c.bin"}])]
one_paused = [("aria2.addUri", [["http://x/p3"], {"dir": OUT, "out": "p3a.bin", "pause": "true"}])]
rec("the pause check can fail: three adds with no pause are rejected", keeps_pause(per_file) is False)
rec("the pause check can pass: one add that keeps pause is accepted", keeps_pause(one_paused) is True)

shutil.rmtree(tmp, ignore_errors=True)
print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
