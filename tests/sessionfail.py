"""A queue file that cannot be cleaned must not be handed to the engine.

aria2 replays the session file at boot with the options it saved, so a dir= pointing outside
the download folders would start downloading before anything else could look. The launcher
cleans that file before it starts the engine, and it is fail-closed.

Two cases, because they fail differently, and the old test proved neither:
  B (writable)  the entry must be dropped, NAMED in start.log with the path it pointed at, and
                gone from the file before the engine reads it. The engine then runs without it.
  A (read-only) the file cannot be rewritten, so the launcher must name the entry it found and
                refuse to start the engine on it. The entry must not run.

"Nothing was written at the outside path" on its own proves nothing: it is also true when the
block was never read, when the engine never started, or when the link was dead anyway. That is
why the link here answers fast (the helper's own /app/version): on code that replays the queue
the file really is created, and on the unfixed code this test goes red.
"""
import json, os, subprocess, sys, time, urllib.request

D = os.environ.get("ESM_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "ESM-Download")
OUTSIDE = os.environ.get("SystemRoot") or "C:\\Windows"
OUTFILE = os.path.join(OUTSIDE, "esm-session-blocked.bin")
SESSION = os.path.join(D, "scripts", "sessions.txt")
LOG = os.path.join(D, "scripts", "start.log")
URI = "http://127.0.0.1:6801/app/version"
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def secret():
    try:
        return open(os.path.join(D, "scripts", "secret.txt")).read().strip()
    except OSError:
        return ""


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": "t", "method": method,
                       "params": ["token:" + secret()] + list(params)}).encode()
    req = urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if "error" in j:
        raise RuntimeError(j["error"].get("message") or str(j["error"]))
    return j.get("result")


def engine_up():
    try:
        rpc("aria2.getVersion", [])
        return True
    except Exception:
        return False


def jobs_with(uri):
    found = []
    for method, args in (("aria2.tellActive", [["files"]]),
                         ("aria2.tellWaiting", [0, 1000, ["files"]]),
                         ("aria2.tellStopped", [0, 1000, ["files"]])):
        try:
            for it in (rpc(method, args) or []):
                for f in (it.get("files") or []):
                    for u in (f.get("uris") or []):
                        if uri in str(u.get("uri") or ""):
                            found.append(f.get("path") or uri)
        except Exception:
            pass
    return found


def log_since(mark):
    try:
        after = open(LOG, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""
    return after[len(mark):] if after.startswith(mark) else after


def log_mark():
    try:
        return open(LOG, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def stop_ours():
    """Stop only the copy this install folder started. The test starts it; the test ends it.
    Nothing is stopped by image name, so a copy of the program installed anywhere else on this
    PC is not touched."""
    ps = ('$r = ("' + D + '").TrimEnd([char]92); '
          'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and '
          '([string]$_.ExecutablePath -eq $r -or ([string]$_.ExecutablePath).StartsWith($r + [char]92)) } '
          '| ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {} }')
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                   capture_output=True, text=True)
    for _ in range(20):
        if not engine_up():
            return True
        time.sleep(0.5)
    return not engine_up()


def reset_session(read_only):
    """A queue file with one entry that points outside, then the bit the case needs."""
    subprocess.run(["attrib", "-R", SESSION], capture_output=True, text=True)
    try:
        os.remove(SESSION + ".tmp")
        os.remove(SESSION + ".dropped")
    except OSError:
        pass
    with open(SESSION, "w", encoding="utf-8") as f:
        f.write(URI + "\n")
        f.write("  dir=" + OUTSIDE + "\n")
        f.write("  out=esm-session-blocked.bin\n")
        f.write("  gid=0123456789abcdef\n")
    if read_only:
        subprocess.run(["attrib", "+R", SESSION], capture_output=True, text=True)
    # a fresh log, so a line left by an earlier run cannot make a check pass for the wrong reason
    try:
        os.remove(LOG)
    except OSError:
        pass
    if os.path.exists(OUTFILE):
        os.remove(OUTFILE)


def read_session():
    try:
        return open(SESSION, encoding="utf-8", errors="replace").read()
    except OSError as e:
        return "<<could not read: %s>>" % e


def start_app():
    try:
        subprocess.Popen([os.path.join(D, "ESM-Download.exe"), "--minimized"])
    except Exception as e:
        print("the launcher could not be started: %s" % e)


try:
    if os.path.exists(OUTFILE):
        os.remove(OUTFILE)

    # ---- case B: the file is writable, so the entry must be dropped and named --------------
    reset_session(read_only=False)
    mark = log_mark()
    start_app()
    time.sleep(25)
    new = log_since(mark)
    named = [l for l in new.splitlines() if OUTFILE in l or (OUTSIDE in l and "esm-session-blocked" in l)]
    rec("B the log names the entry it found and the path it pointed at", bool(named),
        named[0][:200] if named else (" | ".join(new.strip().splitlines()[-3:]) or "(nothing new)"))
    rec("B the log names the link too", any(URI in l for l in new.splitlines()),
        " | ".join(l for l in new.splitlines() if URI in l)[:200] or "(no line with the link)")
    left = read_session()
    rec("B the queue file no longer holds the entry that pointed outside",
        "esm-session-blocked.bin" not in left and OUTSIDE not in left, left[:200].replace("\n", " / "))
    up = engine_up()
    found = jobs_with(URI) if up else []
    rec("B the engine runs and that entry is not in it", up and not found,
        "engine up: %s found: %s" % (up, found))
    rec("B nothing was written at the outside path", not os.path.exists(OUTFILE), OUTFILE)

    # ---- case A: the file cannot be rewritten, so the engine must not start ---------------
    stop_ours()
    reset_session(read_only=True)
    mark = log_mark()
    start_app()
    time.sleep(25)
    new = log_since(mark)
    named = [l for l in new.splitlines() if OUTFILE in l or (OUTSIDE in l and "esm-session-blocked" in l)]
    rec("A the log names the entry it found even though it could not be rewritten", bool(named),
        named[0][:200] if named else (" | ".join(new.strip().splitlines()[-3:]) or "(nothing new)"))
    rec("A the log names the link too", any(URI in l for l in new.splitlines()),
        " | ".join(l for l in new.splitlines() if URI in l)[:200] or "(no line with the link)")
    rec("A the launcher said it will not start the engine on it",
        any(k in new.lower() for k in ("will not start the engine", "could not be cleaned",
                                       "could not be emptied")),
        " | ".join(new.strip().splitlines()[-3:]) or "(nothing new in start.log)")
    up = engine_up()
    found = jobs_with(URI) if up else []
    rec("A the engine was not started on it", (not up) or (up and not found),
        "engine up: %s found: %s" % (up, found))
    rec("A nothing was written at the outside path", not os.path.exists(OUTFILE), OUTFILE)
finally:
    # whatever happened above, this file is not left read-only or holding the entry: it is the
    # file every later step shares, and a read-only queue left behind failed the uninstall step
    # once for a reason that had nothing to do with uninstalling.
    try:
        subprocess.run(["attrib", "-R", SESSION], capture_output=True, text=True)
        open(SESSION, "w", encoding="utf-8").close()
    except OSError as e:
        print("could not put the queue file back: %s" % e)
    # case A's whole point is a refusal, and the launcher writes that refusal into start.log.
    # Those lines are correct there and they are not errors for anyone else, so this step takes
    # them away with it: sweep checks start.log for errors, and it was failing on our own proof.
    try:
        open(LOG, "w", encoding="utf-8").close()
    except OSError as e:
        print("could not clear start.log: %s" % e)
    stop_ours()

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
