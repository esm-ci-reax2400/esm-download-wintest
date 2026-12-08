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

_real_present = getattr(m, "_ffmpeg_present", None)
_real_ensure = getattr(m, "ensure_ffmpeg", None)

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

# ---- e. ffmpeg is asked for only by the job that will really use it --------------------------
# 1.2.18: a job that downloads one ready-made file used to wait behind the whole 113 MB tool it
# never calls. The decision is per job, and it comes from what the site can hand over.
if _real_present is not None:
    m._ffmpeg_present = _real_present
if _real_ensure is not None:
    m.ensure_ffmpeg = _real_ensure

needs = getattr(m, "job_needs_ffmpeg", None)
rec("e the helper decides per job whether ffmpeg is needed at all", callable(needs),
    "job_needs_ffmpeg present: %s" % callable(needs))
if callable(needs):
    h1080 = "bv*[height<=1080]+ba/b[height<=1080]"
    h360 = "bv*[height<=360]+ba/b[height<=360]"
    rec("e a job on a site nobody has listed yet waits for the merge",
        needs({"url": "u-unknown"}, "") is True, "best, unknown site")
    rec("e an mp3 waits, because ffmpeg is what makes it",
        needs({"url": "u-unknown"}, "ba") is True, "audio only")
    rec("e subtitles or a cut wait",
        needs({"url": "u-unknown", "subs": True}, "") is True and
        needs({"url": "u-unknown", "clipstart": "10"}, "b") is True, "subs and clip")
    m.FMT_INFO["u-muxed"] = {"split_heights": [], "any_split": False, "at": time.time()}
    rec("e a site that serves one ready-made file starts downloading at once",
        needs({"url": "u-muxed"}, h1080) is False, "only muxed formats on offer, 1080p asked")
    m.FMT_INFO["u-split"] = {"split_heights": [1080], "any_split": True, "at": time.time()}
    rec("e a merge on a site with separate streams waits",
        needs({"url": "u-split"}, h1080) is True, "1080p split into video and audio")
    rec("e a quality below every split stream does not wait",
        needs({"url": "u-split"}, h360) is False, "360p where only 1080p is split")
    rec("e a selector that combines nothing never waits",
        needs({"url": "u-split"}, "b") is False, "one format")
    rec("e the height the window asked for is read from the selector it posts",
        m._requested_height(h1080) == 1080 and m._requested_height("") is None, "1080 and None")

# ---- f. a file that exists is not ffmpeg ----------------------------------------------------
works = getattr(m, "_ffmpeg_works", None)
rec("f the app checks the ffmpeg file itself, not just that it exists", callable(works),
    "_ffmpeg_works present: %s" % callable(works))
if callable(works):
    d = tempfile.mkdtemp()
    short = os.path.join(d, "ffmpeg.exe")
    with open(short, "wb") as f:
        f.write(b"MZ" * 8)
    ok, why = works(short)
    rec("f a cut-short copy is refused", ok is False and "bytes" in why.lower(), why[:120])
    big = os.path.join(d, "big.exe")
    with open(big, "wb") as f:
        f.write(b"MZ" + b"\0" * (6 << 20))
    ok, why = works(big)
    rec("f a file that does not answer as ffmpeg is refused", ok is False, why[:120])
    m._ffmpeg_runs = lambda p: (True, "")
    rec("f a file that answers is accepted", works(big)[0] is True, "")
    d2 = tempfile.mkdtemp()
    with open(os.path.join(d2, "ffmpeg.exe"), "wb") as f:
        f.write(b"MZ" + b"\0" * (6 << 20))
    asked = {"n": 0}
    def counted(p):
        asked["n"] += 1
        return (True, "")
    m._ffmpeg_runs = counted
    m.FFMPEG_DIR = d2
    m._FFMPEG_OK = None
    first = m._ffmpeg_present()
    second = m._ffmpeg_present()
    rec("f a working file counts as present and is asked once, not once per job",
        first is True and second is True and asked["n"] == 1, "asked %d time(s)" % asked["n"])
    m._ffmpeg_runs = lambda p: (False, "it does not answer as ffmpeg")
    m._FFMPEG_OK = None
    rec("f a broken file is not present", m._ffmpeg_present() is False, m._FFMPEG_WHY[:110])

# ---- g. the second job never fetches again --------------------------------------------------
present["v"] = False
state("idle", "")
fetches = {"n": 0}
def fetch_once():
    fetches["n"] += 1
    present["v"] = True
m._ffmpeg_present = lambda: present["v"]
m.ensure_ffmpeg = fetch_once
for _ in (1, 2):
    m.wait_for_ffmpeg({"want": "", "status": "running", "detail": ""}, 5)
rec("g two jobs in a row fetch ffmpeg once", fetches["n"] == 1,
    "ensure_ffmpeg ran %d time(s)" % fetches["n"])

# ---- g2. one claim even when several jobs start together -------------------------------------
import types

claims = {"n": 0}
class _Thread:
    def __init__(self, target=None, daemon=None, *a, **k):
        claims["n"] += 1
    def start(self):
        pass

real_threading, real_os = m.threading, m.os
m.threading = types.SimpleNamespace(Thread=_Thread, Lock=real_threading.Lock)
m.os = types.SimpleNamespace(name="nt")          # the fetch path only, nothing here runs
m.ensure_ffmpeg = _real_ensure                   # section g left a stub in its place
m._ffmpeg_present = lambda: False
m.FFMPEG_STATE.update(status="idle", detail="")
try:
    m.ensure_ffmpeg()
    m.ensure_ffmpeg()
finally:
    m.threading, m.os = real_threading, real_os
rec("g the fetch is claimed once, so two jobs starting together pull it once",
    claims["n"] == 1, "threads started: %d" % claims["n"])

# ---- h. the real job path, on a machine with no ffmpeg --------------------------------------
# start_download is where /download and Resume both land. The runner has no ffmpeg, which is
# exactly the first-run machine: the merge job must ask for it, and the ready-made-file job must
# be on its way to yt-dlp without asking. Neither call is stubbed here except to make it stop.
import types

def _run_job(url, fmt):
    d = tempfile.mkdtemp()
    m.YT_JOBS["t-job"] = {"status": "starting", "want": ""}
    m.FFMPEG_DIR = None
    m._FFMPEG_OK = None
    m.wait_for_ffmpeg = lambda job, seconds=None: (_ for _ in ()).throw(RuntimeError("WAIT-CALLED"))
    m.in_download_roots = lambda p: True
    m.default_video_dir = lambda: d
    class _Popen:
        def __init__(self, *a, **k):
            raise RuntimeError("YTDLP-STARTED")
    real_sub = m.subprocess
    m.subprocess = types.SimpleNamespace(Popen=_Popen, run=real_sub.run,
                                         DEVNULL=real_sub.DEVNULL, PIPE=real_sub.PIPE)
    try:
        m.start_download("t-job", url, fmt, False, out_dir=d)
    except Exception as e:
        print("  job raised: %r" % (e,))
    finally:
        m.subprocess = real_sub
    return str((m.YT_JOBS.get("t-job") or {}).get("raw") or "")

if callable(getattr(m, "start_download", None)) and callable(getattr(m, "job_needs_ffmpeg", None)):
    m.FMT_INFO["u-muxed"] = {"split_heights": [], "any_split": False, "at": time.time()}
    raw = _run_job("u-muxed", "bv*[height<=1080]+ba/b[height<=1080]")
    rec("h a ready-made-file job goes straight to the download on a machine with no ffmpeg",
        "YTDLP-STARTED" in raw and "WAIT-CALLED" not in raw, raw[:120])
    m.FMT_INFO["u-split"] = {"split_heights": [1080], "any_split": True, "at": time.time()}
    raw = _run_job("u-split", "bv*[height<=1080]+ba/b[height<=1080]")
    rec("h a merge job still waits for ffmpeg first", "WAIT-CALLED" in raw, raw[:120])
else:
    rec("h the real job path can be checked", False, "start_download or job_needs_ffmpeg missing")

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
