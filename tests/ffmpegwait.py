"""The first video a new user tries, when it needs ffmpeg to combine video and audio.

ffmpeg is not in the installer. The helper downloads it the first time a merge needs it, and a
job used to be launched into that gap: yt-dlp failed, and every ffmpeg problem was mapped onto
"ffmpeg is needed for this video and could not run. Restart ESM Download and retry." That tells
him nothing and asks him to fix the app himself.

1.2.13 waits for the download, bounded, with the row saying what it is doing. This suite proves
the four things that matter, on the helper's own function with the network stubbed out:

a. ffmpeg already there: the wait returns at once and the row is not touched.
b. the download failed: the reason says what happened (the connection, the tool), and it does
   not say "restart".
c. the wait times out: the reason says to start the download again once it has finished, and
   the row text does not promise a time it cannot keep.
d. he cancels while it waits: the wait ends with him instead of preparing something nobody
   wants.

On a build without wait_for_ffmpeg the first check fails by name, so this suite is red on
1.2.12 and green from 1.2.13.
"""
import importlib.util, os, shutil, sys, tempfile, threading, time, re

D = os.environ["ESM_DIR"]
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


tmp = tempfile.mkdtemp()
shutil.copytree(os.path.join(D, "scripts"), os.path.join(tmp, "scripts"))
spec = importlib.util.spec_from_file_location("esmh_ff", os.path.join(tmp, "scripts", "esm-helper.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

rec("a the helper has a bounded, cancellable ffmpeg wait",
    hasattr(m, "wait_for_ffmpeg"), "wait_for_ffmpeg present: %s" % hasattr(m, "wait_for_ffmpeg"))
if not hasattr(m, "wait_for_ffmpeg"):
    print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
    sys.exit(1)

# the network is not part of this: the download is stubbed, the state is set by hand
m.ensure_ffmpeg = lambda: None
present = {"v": True}
m._ffmpeg_present = lambda: present["v"]


def state(status, detail=""):
    m.FFMPEG_STATE.clear()
    m.FFMPEG_STATE.update(status=status, detail=detail)


# a. ready
present["v"] = True
job = {"want": "", "status": "running", "detail": ""}
t0 = time.time()
r = m.wait_for_ffmpeg(job, 5)
rec("a ffmpeg already there: the wait returns at once",
    r == "" and time.time() - t0 < 1, "%.2fs %r" % (time.time() - t0, r))

# b. the download failed
present["v"] = False
state("error", "name or service not known")
job = {"want": "", "status": "running", "detail": ""}
try:
    m.wait_for_ffmpeg(job, 5)
    why = ""
except Exception as e:
    why = str(e)
rec("b a failed ffmpeg download says what happened",
    bool(why) and ("could not download" in why.lower()) and ("connection" in why.lower()),
    why[:200])
rec("b and it does not tell him to restart the app",
    "restart" not in why.lower(), why[:200])

# c. it times out
present["v"] = False
state("downloading", "5 MB")
job = {"want": "", "status": "running", "detail": ""}
t0 = time.time()
try:
    m.wait_for_ffmpeg(job, 2)
    why = ""
except Exception as e:
    why = str(e)
elapsed = time.time() - t0
rec("c the wait honours its bound and says it is still going",
    bool(why) and 1.5 <= elapsed <= 12 and "again" in why.lower(),
    "%.1fs %s" % (elapsed, why[:160]))
rec("c and the row text names ffmpeg without promising a time",
    "ffmpeg" in (job.get("detail") or "").lower() and
    not re.search(r"\d+\s*(min|sec|minute|second)", (job.get("detail") or ""), re.I),
    repr(job.get("detail")))

# d. he cancels while it waits
present["v"] = False
state("downloading", "5 MB")
job = {"want": "", "status": "running", "detail": ""}
threading.Timer(0.6, lambda: job.update(want="cancelled")).start()
t0 = time.time()
stopped = False
try:
    m.wait_for_ffmpeg(job, 60)
except m._Stopped:
    stopped = True
except Exception as e:
    stopped = False
    print("  unexpected: %r" % (e,))
elapsed = time.time() - t0
rec("d cancelling ends the wait instead of preparing what nobody wants",
    stopped and elapsed < 5, "%.1fs stopped=%s" % (elapsed, stopped))

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
