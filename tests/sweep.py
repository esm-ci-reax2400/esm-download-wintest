"""Sweep: every toolbar button, sidebar item, dialog and context-menu entry in real Edge,
with console/page errors and the helper log captured; then the send path per site rule."""
import json, os, re, sys, time, urllib.request
D = os.environ["ESM_DIR"]; sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"; OUT = os.path.join(os.getcwd(), "out"); os.makedirs(OUT, exist_ok=True)
T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm sweep"); os.makedirs(T, exist_ok=True)
found = []
def rec(n, ok, note=""):
    print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)
    if not ok: found.append(n + " - " + note)
def call(m, u, b=None, t=90):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try: return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except Exception as e:
        try: return {"_err": e.read().decode()[:300]}
        except Exception: return {"_err": str(e)[:300]}
def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "s", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=40).read())
from playwright.sync_api import sync_playwright
errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errs.append("console." + m.type + ": " + m.text[:200]) if m.type in ("error",) else None)
    pg.on("response", lambda r: errs.append("HTTP %d %s body=%s" % (r.status, r.url[:140], (r.request.post_data or "")[:160])) if r.status >= 400 else None)
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)[:200]))
    pg.on("requestfailed", lambda r: errs.append("requestfailed: " + r.url[:120]))
    pg.goto(H, wait_until="load"); pg.wait_for_selector("#btnSettings", timeout=20000); time.sleep(3)
    pg.screenshot(path=os.path.join(OUT, "sweep-main.png"))
    # icons present everywhere
    n_ic = pg.evaluate("document.querySelectorAll('svg.ic use').length")
    rec("icon family rendered (use elements)", n_ic > 40, str(n_ic))
    broken = pg.evaluate("[...document.querySelectorAll('svg.ic use')].filter(u=>!document.querySelector(u.getAttribute('href'))).length")
    rec("every icon reference resolves", broken == 0, str(broken))
    # toolbar buttons that open dialogs
    tb = {"btnAdd": "dlgAdd", "btnPlaylist": "dlgPlaylist", "btnTorrent": "dlgTorrent", "btnBatch": "dlgBatch",
          "btnGrab": "dlgGrab", "btnQueues": "dlgQueues", "btnSettings": "dlgSet", "btnManga": "dlgManga"}
    for b, dlg in tb.items():
        try:
            pg.evaluate("document.querySelectorAll('.overlay.show').forEach(o=>o.classList.remove('show'))")
            pg.evaluate("document.getElementById('%s').click()" % b); time.sleep(.6)
            ok = pg.evaluate("document.getElementById('%s').classList.contains('show')" % dlg)
            rec("button %s opens %s" % (b, dlg), ok)
            if ok: pg.screenshot(path=os.path.join(OUT, "sweep-%s.png" % dlg))
        except Exception as e: rec("button %s" % b, False, str(e)[:160])
    pg.evaluate("document.querySelectorAll('.overlay.show').forEach(o=>o.classList.remove('show'))")
    # engine badge -> diagnostics, scheduler tile -> schedule dialog
    for sel, dlg in (("#engineBadge", "dlgDiag"), ("#schTile", "dlgSched")):
        try:
            pg.evaluate("document.querySelector('%s').click()" % sel); time.sleep(1)
            rec("%s opens %s" % (sel, dlg), pg.evaluate("document.getElementById('%s').classList.contains('show')" % dlg))
            pg.evaluate("document.querySelectorAll('.overlay.show').forEach(o=>o.classList.remove('show'))")
        except Exception as e: rec(sel, False, str(e)[:160])
    # sidebar filters
    rec("sidebar has a Queued section with a count", pg.evaluate("!!document.getElementById('cWait')"),
        pg.evaluate("(document.getElementById('cWait')||{}).textContent"))
    for f in ("all", "prog", "doc", "vid", "pl", "tor", "waiting", "active", "paused", "complete"):
        try:
            pg.evaluate("document.querySelector('.side-item[data-f=\"%s\"]').click()" % f); time.sleep(.3)
            rec("sidebar filter %s" % f, True)
        except Exception as e: rec("sidebar filter %s" % f, False, str(e)[:120])
    # sort + search: every column header, both directions
    hdr = pg.evaluate("() => Array.from(document.querySelectorAll('thead th')).map(t => t.dataset.k).filter(Boolean)")
    for k in hdr:
        pg.evaluate("document.querySelector('thead th[data-k=\"%s\"]').click()" % k); time.sleep(.15)
        pg.evaluate("document.querySelector('thead th[data-k=\"%s\"]').click()" % k); time.sleep(.15)
    pg.fill("#qSearch", "zzzz"); time.sleep(.3); pg.fill("#qSearch", "")
    rec("sort and search run without error", len(hdr) >= 7, str(hdr))
    # context menu on a row: run each non-destructive action
    pg.evaluate("document.querySelector('.side-item[data-f=\"all\"]').click()"); time.sleep(.5)
    rows = pg.locator("#rows tr").count()
    if rows:
        pg.locator("#rows tr").first.click(button="right"); time.sleep(.5)
        acts = pg.evaluate("[...document.querySelectorAll('#cmenu .mi')].map(m=>m.dataset.a)")
        rec("context menu lists actions", len(acts) >= 8, ",".join(acts))
        for a in ("prop", "copy", "folder", "pause", "resume"):
            try:
                pg.locator("#rows tr").first.click(button="right"); time.sleep(.3)
                pg.evaluate("document.querySelector('#cmenu .mi[data-a=\"%s\"]').click()" % a); time.sleep(.6)
                rec("context action %s runs" % a, True)
                pg.evaluate("document.querySelectorAll('.overlay.show').forEach(o=>o.classList.remove('show'))")
            except Exception as e: rec("context action %s" % a, False, str(e)[:160])
    pg.screenshot(path=os.path.join(OUT, "sweep-end.png"))
    shown = pg.evaluate("() => (typeof demo!=='undefined'?demo:[]).filter(d=>d.gid&&!/^yt:/.test(d.gid)).map(d=>({gid:d.gid,status:d.status,name:d.name||''}))")
    br.close()
# what the page shows, and whether the engine still holds each row. A failure then names the row
# instead of leaving the next reader to work out which leftover produced it.
engine = {}
for meth, args in (("aria2.tellActive", [["gid"]]), ("aria2.tellWaiting", [0, 500, ["gid"]]),
                   ("aria2.tellStopped", [0, 500, ["gid"]])):
    try:
        for d in rpc(meth, args)["result"]:
            engine[d["gid"]] = meth.split(".")[1]
    except Exception as e:
        engine["!" + meth] = "error: %s" % str(e)[:80]
def queue_line(rows):
    return "; ".join("%s %s %s" % (r.get("gid"), r.get("status"), engine.get(r.get("gid"), "missing"))
                     for r in rows)[:600]
# the note has to name the row, not only say that something failed. This plants a gid the engine
# no longer holds and checks the line carries it, so the diagnostic is seen to work.
try:
    _p = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"],
                              {"dir": T, "out": "sweep-plant.dat", "pause": "true"}])["result"]
    rpc("aria2.remove", [_p])
    try:
        rpc("aria2.removeDownloadResult", [_p])
    except Exception:
        pass
    _probe = queue_line([{"gid": _p, "status": "active", "name": "sweep-plant.dat"}])
    rec("the failure note names a row the engine no longer holds", _p in _probe and "missing" in _probe, _probe[:200])
except Exception as e:
    rec("the failure note names a row the engine no longer holds", False, str(e)[:160])
bad = [e for e in errs if "favicon" not in e]
note = " | ".join(bad[:6])[:600]
if bad:
    gone = [r["gid"] for r in shown if r["gid"] not in engine]
    note += " || queue: " + (queue_line(shown) or "(no rows)")
    if gone:
        note += " || rows the engine no longer holds: " + ",".join(gone[:6])
rec("no console errors / page errors / failed requests", not bad, note)
# helper log
for name in ("helper.log", "start.log"):
    p = os.path.join(D, "scripts", name)
    if os.path.exists(p):
        t = open(p, encoding="utf-8", errors="replace").read()
        # "Error" anywhere caught an honest fallback: the launcher logs "engine swap skipped:
        # WinError 216" when the staged engine will not run on this machine, and the app then
        # keeps the engine that works. That is not a start failure, so this looks for the
        # markers that mean the app did not come up, and prints anything it skipped.
        bad = [l for l in t.splitlines()
               if re.search(r"Traceback|Exception|failed to start|refused to start|could not start", l, re.I)]
        skipped = [l for l in t.splitlines() if "skipped" in l.lower()]
        rec("%s has no errors" % name, not bad, " | ".join(bad[:4])[:300])
        if skipped:
            print("INFO %s reports a fallback it took: %s" % (name, " | ".join(skipped[:3])[:300]), flush=True)

# ---- send path per site rule ----
rules = json.load(open(os.path.join(D, "extension-chrome", "site-rules.json")))["rules"]
samples = {
 "YouTube": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
 "Vimeo": "https://vimeo.com/76979871",
 "Dailymotion": "https://www.dailymotion.com/video/x2lefik",
 "Twitch": "https://www.twitch.tv/twitch/clip/AmazingGlamorousTapirBloodTrail",
 "Reddit": "https://www.reddit.com/r/videos/comments/1/",
 "TikTok": "https://www.tiktok.com/@tiktok/video/6584647400055377158",
 "X / Twitter": "https://x.com/NASA/status/1",
 "Instagram": "https://www.instagram.com/reel/C0000000000/",
 "Facebook": "https://www.facebook.com/watch/?v=1",
}
print("\n--- send path per site rule (real network from a datacenter runner) ---")
for r in rules:
    u = samples.get(r["name"])
    if not u: continue
    host = re.sub(r"^https?://([^/]+).*", r"\1", u)
    hostok = any(re.search(h, host) for h in r["hosts"])
    postok = any(re.search(p, u) for p in r.get("postLinks", [])) or r["name"] in ("YouTube", "Vimeo", "Dailymotion", "Twitch")
    rec("rule %s matches its host" % r["name"], hostok)
    t0 = time.time()
    res = call("GET", "/formats2?url=" + urllib.request.quote(u, safe=""), t=100)
    ok = bool(res.get("video") or res.get("audio"))
    why = (res.get("_err") or "")[:230]
    print("INFO  %-12s formats2: %s  (%ds) %s" % (r["name"], "formats listed: %d video" % len(res.get("video", [])) if ok else "no formats", time.time() - t0, why), flush=True)
print("\nFOUND %d problem(s)" % len(found))
for f in found: print(" * " + f)
sys.exit(0 if not found else 1)
