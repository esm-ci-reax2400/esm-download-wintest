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


def session_plant_absent(rpc, rec, stop, start, sess_path, plant_dir, name="sanitise-plant.dat"):
    """A job planted in the session file, pointing outside the download folders, must not be in
    the queue after a restart. This is the launcher's scrub seen from outside, which is the only
    place it can be seen: aria2 reads that file before the helper is up."""
    os.makedirs(plant_dir, exist_ok=True)
    stop()
    with open(sess_path, "w", encoding="utf-8") as f:
        f.write("https://proof.ovh.net/files/1Mb.dat\n  dir=%s\n  out=%s\n" % (plant_dir, name))
    rec("the test wrote a session file with one job outside the download folders",
        os.path.exists(sess_path), sess_path)
    ok = start()
    rec("the app starts on a session file holding a planted job", ok, "")
    left = []
    for meth, args in (("aria2.tellActive", [["gid", "files"]]),
                       ("aria2.tellWaiting", [0, 500, ["gid", "files"]])):
        try:
            for d in rpc(meth, args)["result"]:
                for f in d.get("files") or []:
                    if os.path.basename(str(f.get("path") or "")) == name:
                        left.append(meth.split(".")[1] + ":" + str(d.get("gid")))
        except Exception as e:
            left.append("error: " + str(e)[:60])
    rec("a planted job outside the folders is not in the queue after the restart", not left, str(left)[:160])
    return not left
