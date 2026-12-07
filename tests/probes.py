"""Checks that need the build itself to behave, kept in one place so that the suite which owns a
check and the old-build probe run the same code and not two versions of it.

Both checks here are rules the 1.2.11 build breaks, so tests/oldproof.py runs them against that
build and has to go red: a green there would mean the check proves nothing.
"""
import os
import time


def audit_keeps_live_job_in_root(hcall, rpc, rec, folder, url="https://proof.ovh.net/files/10Mb.dat"):
    """A live job inside a declared download folder must survive a session audit pass that runs
    while it is downloading. A build with no /audit answer cannot be asked the question, so the
    check fails there instead of passing by default."""
    os.makedirs(folder, exist_ok=True)
    g = rpc("aria2.addUri", [[url], {"dir": folder, "max-download-limit": "200K", "split": "1"}])["result"]
    try:
        time.sleep(3)
        try:
            a = hcall("GET", "/audit")
        except Exception as e:
            rec("a live job inside the declared download folder survives a session audit pass", False,
                "this build did not answer /audit: %s" % str(e)[:140])
            return False
        live = [x["gid"] for x in rpc("aria2.tellActive", [["gid", "status"]])["result"]]
        ok = g in live
        rec("a live job inside the declared download folder survives a session audit pass", ok,
            "audit stopped %d, flagged %s" % (len(a.get("stopped") or []), (a.get("flagged") or [])[:2]))
        return ok
    finally:
        try:
            rpc("aria2.remove", [g])
        except Exception:
            pass


def audit_roots_cover(hcall, rec, folder):
    """The folder this suite downloads into has to be one the audit calls a download root.
    Otherwise every job in it is an escape and the pass stops it."""
    try:
        a = hcall("GET", "/audit")
    except Exception as e:
        rec("the audit reports this suite's download folder as a root", False,
            "this build did not answer /audit: %s" % str(e)[:140])
        return False
    def norm(p):
        return os.path.normcase(os.path.abspath(str(p))).rstrip("\\/")
    f = norm(folder)
    roots = [str(r) for r in (a.get("roots") or [])]
    inside = [r for r in roots if f == norm(r) or f.startswith(norm(r) + os.sep)]
    rec("the audit reports this suite's download folder as a root", bool(inside), "roots: %s" % roots[:3])
    return bool(inside)


def audit_keeps_paused_job_in_root(hcall, rpc, rec, folder,
                                   url="http://10.255.255.1/esm-audit-probe.bin"):
    """A paused job inside a declared root must survive a pass. The pass takes out a paused job
    that points outside the folders, so this is the same job inside them, and the link is not
    routable on purpose: nothing downloads while the pass runs."""
    os.makedirs(folder, exist_ok=True)
    g = rpc("aria2.addUri", [[url], {"dir": folder, "out": "esm-audit-paused.bin", "pause": "true"}])["result"]
    try:
        a = hcall("GET", "/audit")
        waiting = [x["gid"] for x in rpc("aria2.tellWaiting", [0, 500, ["gid", "status"]])["result"]]
        ok = g in waiting
        rec("a paused job inside the declared download folder survives a session audit pass", ok,
            "paused outside %d, flagged %s" % (len(a.get("paused_outside") or []), (a.get("flagged") or [])[:2]))
        return ok
    finally:
        for m in ("aria2.remove", "aria2.removeDownloadResult"):
            try:
                rpc(m, [g])
            except Exception:
                pass


def session_plant_absent(rpc, rec, stop, start, sess_path, plant_dir, name="sanitise-plant.dat",
                         still_running=None):
    """A job planted in the session file, pointing outside the download folders, must not be in
    the queue after a restart. This is the launcher's scrub seen from outside, which is the only
    place it can be seen: aria2 reads that file before the helper is up."""
    os.makedirs(plant_dir, exist_ok=True)
    stop()
    # if the app is still up, the engine is restarted by the running helper and not by the
    # launcher, so the launcher's scrub never runs and the plant is replayed. That is a different
    # path from the one this check is about, and it has to say so instead of testing it.
    if still_running is not None:
        left = still_running()
        if left:
            stop()
            left = still_running()
        rec("nothing from the install folder is still running when the plant is written", not left,
            str(left[:3])[:160])
        if left:
            # the app is down and this check cannot run; put it back up before leaving, or every
            # suite after this one talks to a closed port
            start()
            return False
    with open(sess_path, "w", encoding="utf-8") as f:
        f.write("https://proof.ovh.net/files/1Mb.dat\n  dir=%s\n  out=%s\n" % (plant_dir, name))
    # the precondition: the block has to be in the file the engine reads, with the outside folder
    # and the name, before the restart. Without it the check would pass on a build that simply
    # never wrote the entry. The block is written by the test and not by the app because there is
    # no clean way to ask a test install to save its session: stopping it is a kill, and a killed
    # engine saves nothing.
    try:
        txt = open(sess_path, encoding="utf-8", errors="replace").read()
    except OSError:
        txt = ""
    rec("the session file holds the outside job before the restart",
        ("dir=" + plant_dir) in txt and name in txt, "%d bytes" % len(txt))
    ok = start()
    rec("the app starts on a session file holding a planted job", ok, "")
    left = []
    # tellStopped too: a job the engine refuses, or one the audit stops in the same run, is a
    # replay that happened and then died, and looking only at the live lists would call it clean
    for meth, args in (("aria2.tellActive", [["gid", "files"]]),
                       ("aria2.tellWaiting", [0, 500, ["gid", "files"]]),
                       ("aria2.tellStopped", [0, 200, ["gid", "files"]])):
        try:
            for d in rpc(meth, args)["result"]:
                for f in d.get("files") or []:
                    if os.path.basename(str(f.get("path") or "")) == name:
                        left.append(meth.split(".")[1] + ":" + str(d.get("gid")))
        except Exception as e:
            left.append("error: " + str(e)[:60])
    rec("a planted job outside the folders is not in the queue after the restart", not left, str(left)[:160])
    # and nothing else points into that folder either: the queue is compared by where its jobs
    # write, not by gid, because a restart gives a replayed job a new gid
    stray = []
    for meth, args in (("aria2.tellActive", [["gid", "files"]]),
                       ("aria2.tellWaiting", [0, 500, ["gid", "files"]]),
                       ("aria2.tellStopped", [0, 500, ["gid", "files"]])):
        try:
            for d in rpc(meth, args)["result"]:
                for f in d.get("files") or []:
                    pth = os.path.normcase(str(f.get("path") or ""))
                    if pth and pth.startswith(os.path.normcase(plant_dir) + os.sep):
                        stray.append(meth.split(".")[1] + ":" + pth)
        except Exception:
            pass
    rec("no job in the queue writes into the planted folder after the restart", not stray, str(stray[:3])[:160])
    return not left and not stray
