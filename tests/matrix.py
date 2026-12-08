import json, os, shutil, sys, time, urllib.request, hashlib
import probes
D = os.environ["ESM_DIR"]
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
RAW = "https://raw.githubusercontent.com/esm-ci-reax2400/esm-download-wintest/main/fixtures/"
MSI = "https://github.com/PowerShell/PowerShell/releases/download/v7.4.0/PowerShell-7.4.0-win-x64.msi"
base = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm matrix")
os.makedirs(base, exist_ok=True)
# every gid this suite starts is kept here so the finally below can take them all out. The
# folder under base is declared a download root at the top of the run and removed at the end: a
# job left behind here used to be a plant the session audit found in the next suite that ran -
# which is how round3 came to fail on files it never made.
GIDS = []
res = []
def rec(n, ok, note=""):
    res.append(ok); print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)
def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "x", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())["result"]
def rpcd(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "x", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())
def hcall(m, u, b=None):
    r = urllib.request.Request("http://127.0.0.1:6801" + u, data=json.dumps(b).encode() if b is not None else None,
                               method=m, headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=40).read().decode() or "{}")
def wait(g, secs=120):
    for _ in range(secs):
        time.sleep(1)
        s = rpc("aria2.tellStatus", [g, ["status", "errorMessage", "files", "totalLength", "completedLength"]])
        if s["status"] in ("complete", "error", "removed"): return s
    return s
_SET_BEFORE = {}
try:
    # the audit walks the queue and stops a live job that writes outside the download folders.
    # This suite downloads into a folder of its own, so it declares that folder a root before it
    # starts anything: without that, a pass landing mid-suite stops the job it is waiting on and a
    # green run only means the ten-minute tick did not fall here. The first check below proves the
    # rule instead of relying on the clock.
    _SET_BEFORE = hcall("GET", "/settings").get("settings") or {}
    hcall("POST", "/settings", {"baseDir": base})
    probes.audit_roots_cover(hcall, rec, base)
    probes.audit_keeps_live_job_in_root(hcall, rpcd, rec, os.path.join(base, "audit"))
    probes.audit_keeps_paused_job_in_root(hcall, rpcd, rec, os.path.join(base, "audit"))

    sums = {}
    for line in urllib.request.urlopen(RAW + "SHA256SUMS.txt").read().decode().splitlines():
        h, n = line.split(None, 1); sums[n.strip().lstrip("*")] = h
    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
        return h.hexdigest()
    kinds = {"sample.pdf": "PDF", "sample.docx": "document", "sample.exe": "program exe", "archive.zip": "zip", "archive.7z": "7z", "header-only.rar": "rar header file",
             "sample.mp3": "audio", "sample.png": "image png", "sample.jpg": "image jpg", "sample.mp4": "video file", "notes.txt": "text"}
    for name, label in kinds.items():
        d = os.path.join(base, "plain " + label); os.makedirs(d, exist_ok=True)
        g = rpc("aria2.addUri", [[RAW + name], {"dir": d}]); GIDS.append(g); s = wait(g, 40)
        p = os.path.join(d, name)
        rec("file type %s (%s) downloaded, SHA-256 matches" % (label, name), s["status"] == "complete" and os.path.exists(p) and sha(p) == sums[name], s["status"])
    # redirect + large + msi
    d = os.path.join(base, "large msi"); os.makedirs(d, exist_ok=True)
    t0 = time.time(); g = rpc("aria2.addUri", [[MSI], {"dir": d, "max-connection-per-server": "8", "split": "8"}]); GIDS.append(g); s = wait(g, 300)
    fn = os.path.basename(s["files"][0]["path"]) if s.get("files") else ""
    p = s["files"][0]["path"] if s.get("files") else ""
    ok = s["status"] == "complete" and p.lower().endswith(".msi") and os.path.getsize(p) > 50_000_000
    with open(p, "rb") as f: magic = f.read(8)
    rec("large msi through GitHub redirect (%d MB in %ds)" % (os.path.getsize(p) // 1048576 if os.path.exists(p) else 0, time.time() - t0), ok and magic == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "%s %s" % (s["status"], os.path.basename(p)))
    # resume after pause
    d = os.path.join(base, "resume"); os.makedirs(d, exist_ok=True)
    # the waiting list starts its own items now, so a fixed four seconds can catch this one
    # still queued behind them: wait until it has really moved before pausing it
    hcall("POST", "/settings", {"waitSlots": "0"})
    # the engine has a fixed number of slots and earlier suites may still hold them: wait for a
    # free one, otherwise this download sits queued and the pause measures nothing
    for _ in range(60):
        if len(rpc("aria2.tellActive", []).get("result") or []) <= 3:
            break
        time.sleep(1)
    g = rpc("aria2.addUri", [["https://proof.ovh.net/files/10Mb.dat"], {"dir": d, "max-download-limit": "700K", "split": "1", "max-connection-per-server": "1"}]); GIDS.append(g)
    for _ in range(40):
        time.sleep(1)
        st = rpc("aria2.tellStatus", [g, ["status", "completedLength"]])
        if int(st.get("completedLength") or 0) > 100000:
            break
    rpc("aria2.pause", [g]); time.sleep(2)
    s1 = rpc("aria2.tellStatus", [g, ["status", "completedLength"]]); part = int(s1["completedLength"])
    rec("pause stops with partial data", s1["status"] == "paused" and 0 < part < 10 * 1048576, "%s %d bytes" % (s1["status"], part))
    rpc("aria2.changeOption", [g, {"max-download-limit": "0"}]); rpc("aria2.unpause", [g]); s = wait(g, 60)
    p = os.path.join(d, "10Mb.dat")
    rec("resume after pause completes full file", s["status"] == "complete" and os.path.getsize(p) == 10 * 1048576, "%s %d" % (s["status"], os.path.getsize(p) if os.path.exists(p) else -1))
finally:
    # this suite cleans up what it made: the jobs leave the engine, then the folder goes. A job
    # left here points outside the download roots and the next audit pass flags it.
    for _g in GIDS:
        for _m in ("aria2.remove", "aria2.removeDownloadResult"):
            try:
                rpc(_m, [_g])
            except Exception:
                pass
    shutil.rmtree(base, ignore_errors=True)
    hcall("POST", "/settings", {"baseDir": _SET_BEFORE.get("baseDir", ""), "waitSlots": "1"})
print("SUMMARY", sum(res), "passed of", len(res)); sys.exit(0 if all(res) else 1)
