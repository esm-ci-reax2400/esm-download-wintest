"""Static checks on the installed source: the shapes that were wrong before must not come back.

Each one reads the files that were actually installed (not the build tree) and looks for the
exact shape of a defect that has already happened once: an empty secret, an add that bypasses
the one door, an audit that moves files, a wildcard in the uninstaller, an unescaped $ in an
NSIS string. A static check is weaker than a behaviour test, and it is here because these are
shapes that must never appear again even if no test happens to walk that path today.
"""
import os
import re
import sys

D = os.environ["ESM_DIR"]
H = open(os.path.join(D, "scripts", "esm-helper.py"), encoding="utf-8").read()
L = open(os.path.join(D, "scripts", "start-esm.py"), encoding="utf-8").read()
APP = ""
try:
    APP = open(os.path.join(D, "app", "index.html"), encoding="utf-8").read()
except OSError:
    APP = ""
NSI = ""
for cand in (os.path.join(os.getcwd(), "installer", "esm-setup.nsi"),):
    if os.path.isfile(cand):
        NSI = open(cand, encoding="utf-8").read()
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def section(text, start, end):
    try:
        a = text.index(start)
        b = text.index(end, a)
        return text[a:b]
    except ValueError:
        return ""


# --- the secret
rec("no empty-secret fallback is left in the helper",
    'SECRET = ""' not in H and "_load_secret" in H)
rec("the helper refuses to start without its secret, with a code the launcher reads",
    "SystemExit(3)" in H)

# --- one door to the engine
adds = [m.start() for m in re.finditer(r'aria\("aria2\.add', H)]
rec("the helper calls the engine's add only from inside add_download",
    len(adds) == 3 and all(a > H.index("def add_download(") for a in adds),
    "%d add call(s) at %s" % (len(adds), adds))
rec("the net under that door is still in aria()", "params = _guard_add(method, params)" in H)
audit = section(H, "def audit_session_paths", "def audit_loop")
rec("the audit stops and reports: it never re-adds a download", audit and "add_download(" not in audit)
rec("the audit never moves a file: it has no copy or rename in it",
    audit and "shutil." not in audit and "os.replace" not in audit)
rec("the stop is logged before it acts",
    bool(audit) and "forceRemove" in audit and audit.find("dl_log") < audit.find("forceRemove"))
rec("the audit walks more than one page", "_audit_queue" in H and "AUDIT_MAX" in H)
rec("the audit loop waits for the engine and retries a failed pass sooner",
    "_engine_answers" in section(H, "def audit_loop", "\ndef engine_loop") and
    "time.sleep(30)" in section(H, "def audit_loop", "\ndef engine_loop"))

# --- the session file is cleaned before the engine reads it
rec("the launcher cleans the session file before aria2 is started",
    "scrub_session()" in L and L.index("scrub_session()") < L.index("launch_aria2(alog, secret)"),
    "scrub at %d, launch at %d" % (L.find("scrub_session()"), L.find("launch_aria2(alog, secret)")))
rec("that rewrite is atomic", 'SESSION + ".tmp"' in L and "os.replace(tmp, SESSION)" in L)
rec("an unreadable session file is kept aside, not deleted",
    'SESSION + ".bak"' in L and "os.replace(SESSION, SESSION" in L)
rec("an old helper is reported instead of doubled", "old_version_running" in L and "port_answers" in L)

# --- the batch door
ba = section(H, "def batch_add(", "CLIP = {")
rec("batch_add checks the folder against the download roots before it makes it",
    -1 < ba.find("in_download_roots(base)") < ba.find("os.makedirs"),
    "check at %d, makedirs at %d" % (ba.find("in_download_roots(base)"), ba.find("os.makedirs")))
rec("the /batchadd route passes the caller's folder into batch_add from the field the app sends",
    re.search(r'batch_add\(\s*d\.get\("items"\)[^\n]*d\.get\("dir"\)', H) is not None)
ADDPATH = os.path.join(os.getcwd(), "tests", "addpath.py")
if os.path.isfile(ADDPATH):
    A = open(ADDPATH, encoding="utf-8").read()
    posts = [l for l in A.splitlines() if 'post("/batchadd"' in l]
    rec("every /batchadd call in the harness sends a field the helper reads",
        bool(posts) and all('"dir"' in l or '"folder"' in l for l in posts), "%d calls" % len(posts))
else:
    rec("tests/addpath.py is in the checkout", False, "not found from " + os.getcwd())

# --- every request the extension makes to the helper carries the per-install secret
# The helper refuses any route before it runs when the token is missing, so a request without
# one is answered "not allowed" and the page then looks unsupported. The page-extraction path
# was exactly that, and no suite saw it because they all call the helper themselves.
try:
    import probes
    _ok, _note = probes.extension_requests_carry_token(os.path.join(D, "extension-chrome"))
    rec("every helper request in the extension carries the token", _ok, _note)
except Exception as e:
    rec("every helper request in the extension carries the token", False, "probe failed: %s" % e)

# --- one answer to "where may a download go", in both places that ask it
rec("the helper's download folders include the folders he added",
    "roots.extend(extra_dirs())" in H)
rec("the launcher's roots read the same settings, the video folder included",
    'for key in ("baseDir", "videoDir")' in L and '"extraDirs"' in L,
    "a folder the helper allows must not be dropped by the startup scrub")

# --- resume: a paused job outside the roots must not be resumable into that path
# the call, not the word: the tray function's own comment explains why it is gone
rec("no unpauseAll call anywhere in the helper", "aria2.unpauseAll" not in H)
ups = [m.start() for m in re.finditer(r'aria\("aria2\.unpause"', H)]
guarded = [i for i in ups if "resume_refusal(" in H[max(0, i - 1200):i]]
rec("every unpause in the helper is guarded by a resume_refusal check",
    bool(ups) and len(guarded) == len(ups), "%d guarded of %d" % (len(guarded), len(ups)))
rec("the audit marks a paused outside job before taking it out of the queue",
    "RESUME_BLOCK[str(gid)] = p" in H
    and H.find("RESUME_BLOCK[str(gid)] = p") < H.find('aria("aria2.removeDownloadResult", [gid])'))
rec("the download window's resume goes through the door",
    '_unpause(wid, "the download window")' in H)
rec("the queue's start goes through the door", 'return _unpause(m["id"], "the queue")' in H)

# --- the installer
if NSI:
    deletes = [l for l in NSI.splitlines() if l.strip().startswith("Delete ")]
    rec("no Delete line in the installer carries a wildcard",
        all("*" not in l and "?" not in l for l in deletes), "%d Delete lines" % len(deletes))
    rmdirs = [l for l in NSI.splitlines() if l.strip().lower().startswith("rmdir")]
    rec("no RMDir line is recursive (File /r copies the payload, it does not delete)",
        all("/r" not in l.lower() for l in rmdirs), "%d RMDir lines" % len(rmdirs))
    rec("the manifest is included instead of a hand-written list", '!include "manifest.nsh"' in NSI)
    rec("the PowerShell process stop is escaped for NSIS",
        "$$_.ExecutablePath" in NSI and "_.ExecutablePath" not in NSI.replace("$$_", ""))
    rec("both the install and the uninstall stop a running copy",
        NSI.count("Stop-Process") >= 2, "%d Stop-Process lines" % NSI.count("Stop-Process"))
    code = "\n".join(l for l in NSI.splitlines() if not l.strip().startswith(";"))
    rec("no process is stopped by image name anywhere in the installer",
        "/IM " not in code, "image-name kills: %d" % code.count("/IM "))
    rec("the process path is compared with a separator, not a wildcard prefix",
        "[char]92" in NSI and '-like \"$INSTDIR*' not in NSI)
    rec("the comparison is an exact path or a path under $INSTDIR",
        ".StartsWith($$r + [char]92)" in NSI)
else:
    rec("installer/esm-setup.nsi is in the checkout", False, "not found from " + os.getcwd())

# --- the field names the harness posts are the field names the route reads
# A test that posts {"base": ...} to a route that reads "path" proves nothing: the route
# ignores it and the test's own follow-up is the only thing that could notice, and it usually
# cannot - that is how /mkdir and /batchadd both shipped with the wrong field name and stayed
# green. This map is written by reading each route's handler in esm-helper.py, not inferred
# from the source, and it is checked in both directions: a field the harness posts that the
# route never reads fails, and a field in this map that no longer appears in the helper fails
# as a stale entry after a rename. None means the handler takes the whole body.
import ast
import glob

POST_FIELDS = {
    "/add": {"url", "opts", "torrent", "metalink"},
    "/batchadd": {"items", "folder", "start", "dir"},
    "/mkdir": {"path", "name"},
    "/folder/add": {"nonce"},
    "/folder/remove": {"path"},
    "/openpath": {"path"},
    "/file/open": {"path", "how"},
    "/file/delete": {"path"},
    "/import": None,
    "/refresh": {"gid"},
    "/torrent/select": {"gid", "files", "start"},
    "/settings": {"proxy", "user", "pass", "dupPolicy", "baseDir", "watchDir", "videoDir",
                  "browserLogin", "autoUpdate", "quotaMB", "afterAll", "autoSum",
                  "seriesTemplate", "autoNext", "clipWatch", "categories", "waitSlots"},
    "/download": {"url", "format", "name", "playlist", "dir", "session", "referer", "start",
                  "subs", "sublangs", "subonly", "clipstart", "clipend", "queue", "items",
                  "numbered", "proxy", "user", "pass"},
    "/download/action": {"job", "action"},
    "/engine/act": {"op", "gid", "uri"},
    "/win/open": {"mode", "src", "id", "minimized"},
    "/win/act": {"src", "id", "op", "value"},
    "/session": {"url", "cookies", "cookie"},
    "/session/take": {"url"},
    "/session/cookie": {"session", "url"},
    "/probe": {"url", "session"},
    "/grab": {"url", "referer", "session"},
    "/manga/analyze": {"url", "session"},
    "/manga/start": {"series", "chapters", "mode", "session"},
    "/autostart": {"enabled"},
    "/popup": {"route", "folder", "items", "url", "name", "referer", "format", "height"},
    "/popup/close": set(),
    "/appwindow": set(),
    "/tray/test": set(),
    "/engine/update": {"kind"},
    "/engine/verify": set(),
    "/app/update/check": set(),
    "/app/update/apply": set(),
    "/app/rollback": set(),
    "/queue/": None,
}


def allowed_for(route):
    """The fields this route reads, None for any, or the string "unmapped"."""
    if route in POST_FIELDS:
        return POST_FIELDS[route]
    for k in POST_FIELDS:
        if k.endswith("/") and route.startswith(k):
            return POST_FIELDS[k]
    return "unmapped"


def unknown_fields(route, keys):
    """The keys this route would silently ignore. This is the whole check."""
    ok = allowed_for(route)
    if ok == "unmapped" or ok is None:
        return set()
    return {k for k in keys if k not in ok}


# every POST route the helper answers has to be in the map, or a route can be added and never
# be checked at all
post_section = section(H, "def _do_POST", "def log_message")
routes = set(re.findall(r'path == "(/[^"]*)"', post_section))
for grp in re.findall(r'path in \(([^)]*)\)', post_section):
    routes.update(re.findall(r'"(/[^"]*)"', grp))
if '.startswith("/queue/")' in post_section:
    routes.add("/queue/")
unmapped = sorted(r for r in routes if allowed_for(r) == "unmapped")
rec("every POST route the helper answers is in the field map",
    not unmapped, "unmapped: %s | %d routes" % (unmapped, len(routes)))

# a field in the map that no longer appears in the helper is a rename nobody followed
stale = []
for route, fields in POST_FIELDS.items():
    if fields is None:
        continue
    if '"%s"' % route not in H and route != "/queue/":
        stale.append("route " + route)
    for f in sorted(fields):
        if '"%s"' % f not in H:
            stale.append(route + "." + f)
rec("no field in the map has gone stale in the helper",
    not stale, "stale: %s" % stale[:8] if stale else "%d fields" % sum(len(v) for v in POST_FIELDS.values() if v))

# every literal body the harness posts, checked against the route it posts to
sites = []
for fn in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "*.py"))):
    try:
        tree = ast.parse(open(fn, encoding="utf-8").read())
    except SyntaxError as e:
        rec("the harness file %s parses" % os.path.basename(fn), False, str(e)[:120])
        continue
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        consts = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        bodies = [a for a in node.args if isinstance(a, ast.Dict)]
        for r in consts:
            if not r.startswith("/") or allowed_for(r) == "unmapped":
                continue
            for b in bodies:
                keys = [k.value for k in b.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
                if not keys:
                    continue
                sites.append((os.path.basename(fn), node.lineno, r, keys))
bad = [(f, ln, r, sorted(unknown_fields(r, keys))) for f, ln, r, keys in sites if unknown_fields(r, keys)]
rec("the harness posts only fields the route reads",
    not bad, "checked %d call sites; wrong: %s" % (len(sites), bad[:6]))
rec("the check looked at a real number of call sites",
    len(sites) >= 20, "%d call sites with a literal body" % len(sites))

# and the check has to be able to fail: the two names that shipped wrong are its proof
rec("the check catches the field name /mkdir never read",
    unknown_fields("/mkdir", {"base"}) == {"base"}, str(sorted(unknown_fields("/mkdir", {"base"}))))
rec("the check catches the field name /batchadd never read",
    unknown_fields("/batchadd", {"out_dir"}) == {"out_dir"}, str(sorted(unknown_fields("/batchadd", {"out_dir"}))))
rec("the check accepts the field names those routes do read",
    not unknown_fields("/mkdir", {"path", "name"}) and not unknown_fields("/batchadd", {"items", "folder", "start", "dir"}))



# ---------------------------------------------------------------- the folder ticket and the window
def _fn(src, name):
    """The body of one function, by brace depth. "" when it is not there."""
    m = re.search(r"(?:async\s+)?function\s+%s\s*\([^)]*\)\s*\{" % re.escape(name), src)
    if not m:
        return ""
    i, depth = m.end(), 1
    while i < len(src) and depth:
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
        i += 1
    return src[m.end():i]


def folder_add_takes_a_ticket(app, helper):
    """The window must not be able to name a folder: the add takes the ticket /dirs minted.

    A path posted to /folder/add is the shape that made the blocklist the only control. The
    route reads a ticket now, and the window posts one; both halves are checked, because either
    one alone leaves the path door open."""
    bad = []
    body = _fn(app, "folderAdd")
    if not body:
        return False, "folderAdd() is not in the window"
    m = re.search(r"function\s+folderAdd\s*\(([^)]*)\)", app)
    arg = (m.group(1) if m else "").strip()
    if "nonce" not in arg:
        bad.append("folderAdd(%s) does not take a ticket" % arg)
    if "nonce:nonce" not in body.replace(" ", ""):
        bad.append("folderAdd does not post the ticket")
    if re.search(r"\bpath\s*:", body):
        bad.append("folderAdd still posts a path")
    if 'add_download_folder(d.get("nonce")' not in helper:
        bad.append("the helper route does not read the ticket")
    if 'add_download_folder(d.get("path")' in helper:
        bad.append("the helper route still reads a path")
    if "def consume_offer(" not in helper or "_FOLDER_OFFERS.pop(" not in helper:
        bad.append("there is no single-use ticket store in the helper")
    return (not bad), "; ".join(bad) or "the add takes a ticket and the route reads one"


def one_window_wiring(app, helper):
    """The progress window opens where he starts a playlist, and nowhere a schedule can reach.

    He asked for a window that follows a playlist; it disappeared in 1.1.2 without a word. The
    rule now: it opens from Download now in the playlist dialog and from Resume on a playlist
    row, and a scheduled or automatic start never opens one. A window that appears by itself is
    a bug. One window per job: the app remembers the job it opened, and the helper refuses a
    second window for the same job before it spawns anything."""
    bad = []
    pl = _fn(app, "plStart")
    if not pl:
        bad.append("plStart() is not in the window")
    elif "plWinOpen(j.job)" not in pl:
        bad.append("the playlist start does not open the window")
    if "btnPlNow" not in app:
        bad.append("the playlist dialog has no Download now button")
    if "plWinOpen(d.gid.slice(3))" not in app:
        bad.append("Resume on a playlist row does not open the window")
    if "plWinShown.has(" not in app:
        bad.append("the window has no one-per-job guard")
    sched = _fn(app, "resumeAllPaused")
    if sched is None or sched == "":
        bad.append("resumeAllPaused() is not in the window")
    elif "winOpen(" in sched or "plWinOpen(" in sched:
        bad.append("the scheduled start opens a window")
    m = re.search(r"esmSchOn'\)!=='1'\)return;(.{0,900}?)\},30000\);", app, re.S)
    if m and ("winOpen(" in m.group(1) or "plWinOpen(" in m.group(1)):
        bad.append("the schedule timer opens a window")
    ow = re.search(r"def open_window\(.*?(?=\ndef |\n# ---)", helper, re.S)
    if not ow:
        bad.append("open_window() is not in the helper")
    else:
        b = ow.group(0)
        i_guard, i_spawn = b.find("already"), b.find("subprocess.Popen")
        if i_guard < 0 or i_spawn < 0 or i_guard > i_spawn:
            bad.append("the helper can spawn a second window for the same job")
    return (not bad), "; ".join(bad) or "the window opens from Download now and Resume, one per job"


def ffmpeg_only_when_needed(helper):
    """A job that cannot merge must not wait for the ffmpeg download.

    1.2.18: wait_for_ffmpeg(job) sat unguarded at the top of start_download, so every video -
    including one ready-made file from a site that never merges - waited behind 113 MB before a
    byte of the video moved. The call has to sit under job_needs_ffmpeg, and that decision has to
    be a real function in the helper, not a comment."""
    bad = []
    if "def job_needs_ffmpeg(" not in helper:
        bad.append("there is no job_needs_ffmpeg() in the helper")
    m = re.search(r"\ndef start_download\(.*?(?=\ndef |\n# ---)", helper, re.S)
    if not m:
        return False, "start_download() is not in the helper"
    body = m.group(0)
    calls = body.count("wait_for_ffmpeg(job)")
    guarded = re.findall(r"if\s+job_needs_ffmpeg\([^)]*\)\s*:\s*\n\s*wait_for_ffmpeg\(job\)", body)
    if calls != 1:
        bad.append("start_download waits for ffmpeg %d time(s)" % calls)
    if len(guarded) != 1:
        bad.append("the wait is not under a job_needs_ffmpeg guard")
    if '"--ffmpeg-location", FFMPEG_DIR' in helper and "if FFMPEG_DIR:" not in body:
        bad.append("--ffmpeg-location is passed without checking ffmpeg is there")
    return (not bad), "; ".join(bad) or "the wait is guarded per job, and ffmpeg-location only when ffmpeg is there"


ok, note = folder_add_takes_a_ticket(APP, H)
rec("the folder add takes a ticket and the route reads one", ok, note)
ok2, note2 = one_window_wiring(APP, H)
rec("the playlist window opens from his two starts and from nothing automatic", ok2, note2)

# and both checks have to be able to fail, fed the shape that was wrong before
old_app = ('async function folderAdd(p){\n'
           ' const r=await fetch(HELPER+"/folder/add",{method:"POST",body:JSON.stringify({path:p})});\n'
           ' return r;\n}')
old_helper = H.replace('add_download_folder(d.get("nonce") or "")', 'add_download_folder(d.get("path") or "")')
bad_ok, bad_note = folder_add_takes_a_ticket(old_app, old_helper)
rec("the ticket check catches a window that posts a path", bad_ok is False, bad_note[:110])
sched_app = APP.replace("async function resumeAllPaused(){",
                        "async function resumeAllPaused(){plWinOpen('x');")
bad2_ok, bad2_note = one_window_wiring(sched_app, H)
rec("the window check catches a scheduled start that opens one", bad2_ok is False, bad2_note[:110])

ok3, note3 = ffmpeg_only_when_needed(H)
rec("ffmpeg is fetched only by a job that will combine something", ok3, note3)

old_wait = H.replace("if job_needs_ffmpeg(job, fmt):", "if True:")
red_ok, red_note = ffmpeg_only_when_needed(old_wait)
rec("the ffmpeg check catches a wait that runs for every video",
    red_ok is False and old_wait != H, red_note[:110])

# --- 1.2.19: the waiting list, the add window, and an update you can undo -----------------
def add_destination_visible(app):
    """The destination is a visible line in the add window, and the waiting list is first."""
    if 'id="addQueue"' not in app:
        return False, "the add window has no destination select"
    more = section(app, 'id="addMore"', "</details>")
    if more and 'id="addQueue"' in more:
        return False, "the destination select is hidden inside More options"
    sel = section(app, '<select id="addQueue"', "</select>")
    if '<option value="">Waiting list</option>' not in sel:
        return False, "the waiting list is not the first choice in the destination select"
    return True, "visible, waiting list first"


def start_all_wired(app):
    if 'id="btnStartAll"' not in app:
        return False, "there is no Start all button"
    if "/queue/startall" not in app:
        return False, "the Start all button does not call startall"
    return True, ""


def popup_closes_after_start(app):
    """The add popup must close itself once the download moves, not stay open."""
    if "function popupCloseWhenStarted" not in app:
        return False, "there is no close-after-start step"
    if "popupCloseWhenStarted();" not in app:
        return False, "nothing calls the close-after-start step"
    return True, ""


def wait_slots_in_settings(app, helper):
    if 'id="setSlots"' not in app:
        return False, "Settings has no field for the number"
    if "waitSlots" not in app:
        return False, "the page never sends the number"
    if "waitSlots" not in helper:
        return False, "the helper does not keep the number"
    return True, ""


def rollback_before_update(helper):
    """The copy has to be taken before the installer runs, and there must be a way back."""
    if "def app_rollback_save" not in helper or "def app_rollback_apply" not in helper:
        return False, "the helper has no rollback"
    i = helper.find("    app_rollback_save()\n")
    j = helper.find('subprocess.Popen([APP_UPDATE["file"]]')
    if i < 0:
        return False, "the copy is never taken before an update"
    if j < 0 or i > j:
        return False, "the copy is taken after the installer starts, not before"
    if "/app/rollback" not in helper:
        return False, "there is no route to go back"
    return True, ""


ok4, note4 = add_destination_visible(APP)
rec("the add window shows where the download goes", ok4, note4)
ok5, note5 = start_all_wired(APP)
rec("Start all is a real button that starts the waiting list", ok5, note5)
ok6, note6 = popup_closes_after_start(APP)
rec("the add window closes itself once the download starts", ok6, note6)
ok7, note7 = wait_slots_in_settings(APP, H)
rec("the number of downloads at once is a setting", ok7, note7)
ok8, note8 = rollback_before_update(H)
rec("an update keeps the previous program files before it runs", ok8, note8)

old_dest = APP.replace('<details id="addMore">', '<details id="addMore"><select id="addQueue"><option value="">Waiting list</option></select>', 1)
red4, rnote4 = add_destination_visible(old_dest)
rec("the destination check catches a select hidden behind More options", red4 is False, rnote4[:110])
red5, rnote5 = start_all_wired(APP.replace('id="btnStartAll"', 'id="btnStartAllX"', 1))
rec("the Start all check catches a window without the button", red5 is False, rnote5[:110])
red6, rnote6 = popup_closes_after_start(APP.replace("popupCloseWhenStarted();", "", 1))
rec("the close check catches a popup that never closes", red6 is False, rnote6[:110])
red8, rnote8 = rollback_before_update(H.replace("    app_rollback_save()\n", "", 1))
rec("the rollback check catches an update that keeps no copy", red8 is False, rnote8[:110])

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
