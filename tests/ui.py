"""UI tests in a real browser (Edge, headless) against the running helper."""
import json, os, sys, time, urllib.request
D = os.environ["ESM_DIR"]
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
res = []
def rec(name, ok, note=""):
    res.append((name, ok)); print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)
def call(m, u, b=None, t=30):
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m,
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except Exception as e:
        return {"_err": str(e)[:200]}
def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "x", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=30).read())
T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm ui"); os.makedirs(T, exist_ok=True)
os.makedirs(os.path.join(T, "Documents"), exist_ok=True)
OUT = os.path.join(os.getcwd(), "out"); os.makedirs(OUT, exist_ok=True)

# this suite works in its own temp folder, so that folder has to be a download root and the
# base folder has to be the default: a base folder left behind by an earlier suite made every
# folder here "outside the download folders" and the video job below was refused with a 400
call("POST", "/settings", {"baseDir": "", "videoDir": T})

# a paused PDF so the category filter has something to show
g = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"],
                          {"dir": os.path.join(T, "Documents"), "out": "ui-cat-test.pdf", "pause": "true"}])["result"]

from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(H, wait_until="load")
    # the page keeps its own folder, progress-window and limiter choices in localStorage, and
    # not every suite opens a throwaway profile (the persistent-context ones do not). Cleared
    # here and reloaded, so this suite starts from the app's defaults and sets what it needs.
    pg.evaluate("() => { localStorage.removeItem('esmDir'); localStorage.removeItem('esmWinProg'); localStorage.removeItem('esmWinDone'); localStorage.removeItem('esmLimiter'); }")
    pg.goto(H, wait_until="load")

    pg.wait_for_selector("#btnSettings", timeout=20000)
    time.sleep(2)
    pg.screenshot(path=os.path.join(OUT, "ui-main.png"))

    # settings dialog: categories editor, duplicate policy, autostart
    pg.evaluate("document.querySelector(\'#btnSettings\').click()")
    pg.wait_for_selector("#catList .catRow", timeout=10000)
    pg.evaluate("document.querySelector(\'#btnCatReset\').click()"); time.sleep(1)
    n = pg.locator("#catList .catRow").count()
    rec("settings shows the 5 default categories", n == 5, str(n))
    rec("duplicate policy control present", pg.input_value("#setDup") in ("ask", "rename", "skip", "overwrite"), pg.input_value("#setDup"))
    rec("autostart checkbox enabled on Windows", pg.eval_on_selector("#setAuto", "e=>!e.disabled"), "")
    pg.screenshot(path=os.path.join(OUT, "ui-settings.png"))

    # edit a category: name + its own folder, then save
    row = pg.locator("#catList .catRow").first
    row.locator(".cN").fill("Anime")
    row.locator(".cS").fill("blkom.com")
    row.locator(".cD").fill(T)
    pg.select_option("#setDup", "skip")
    pg.evaluate("document.querySelector(\'#btnSetSave\').click()")
    time.sleep(2)
    s = call("GET", "/settings")
    cats = s.get("categories") or []
    rec("category edit saved to the helper", bool(cats) and cats[0].get("name") == "Anime" and cats[0].get("dir") == T, str(cats)[:160])
    rec("duplicate policy saved from the dialog", s.get("dupPolicy") == "skip", str(s.get("dupPolicy")))

    # add dialog: the folder follows the category route
    pg.evaluate("document.querySelector('#btnAdd').click()")
    pg.wait_for_selector("#addUrl", state="visible", timeout=10000)
    pg.fill("#addUrl", "https://www.blkom.com/watch/some-anime/3")
    pg.fill("#addName", "ep3.mp4")
    pg.dispatch_event("#addUrl", "change")
    time.sleep(2)
    d1 = pg.input_value("#addDir")
    rec("add dialog routes a blkom link to the Anime folder", d1 == T, d1)
    pg.fill("#addUrl", "https://example.com/report.pdf")
    pg.fill("#addName", "report.pdf")
    pg.dispatch_event("#addUrl", "change")
    time.sleep(2)
    d2 = pg.input_value("#addDir")
    rec("add dialog routes a PDF to Documents", d2.lower().endswith("documents"), d2)
    pg.screenshot(path=os.path.join(OUT, "ui-add.png"))
    # duplicate policy = skip: the same link must not be added twice
    def _cnt():
        w = rpc("aria2.tellWaiting", [0, 500, ["gid", "files"]])["result"]
        a = rpc("aria2.tellActive", [["gid", "files"]])["result"]
        return sum(1 for d in w + a if any(u.get("uri") == "https://proof.ovh.net/files/1Mb.dat" for f in d.get("files", []) for u in f.get("uris", [])))
    before = _cnt()
    DLG=[]
    pg.on("dialog", lambda d: (DLG.append(d.message[:120]), d.accept()))
    pg.evaluate("document.querySelector('#btnAdd').click()")
    pg.wait_for_selector("#addUrl", state="visible", timeout=10000)
    pg.fill("#addUrl", "https://proof.ovh.net/files/1Mb.dat")
    pg.fill("#addName", "ui-cat-test.pdf")
    pg.evaluate("document.querySelector(\'#btnStartAdd\').click()")
    time.sleep(3)
    cnt = _cnt() - before + 1
    dq = call("GET", "/dup?url=https%3A%2F%2Fproof.ovh.net%2Ffiles%2F1Mb.dat")
    rec("duplicate with skip policy was not added again", cnt == 1, "copies in the list: %d; dialogs: %s; /dup: %s" % (cnt, DLG, str(dq)[:200]))

    # category sorting in the sidebar
    pg.goto(H, wait_until="load"); pg.wait_for_selector("#btnSettings", timeout=20000); time.sleep(4)
    pg.click('.side-item[data-f="doc"]'); time.sleep(1)
    txt_doc = pg.inner_text("#rows")
    rec("Documents filter shows the PDF", "ui-cat-test.pdf" in txt_doc, txt_doc.replace("\n", " | ")[:120])
    pg.screenshot(path=os.path.join(OUT, "ui-doc-cat.png"))
    pg.click('.side-item[data-f="vid"]'); time.sleep(1)
    txt_vid = pg.inner_text("#rows")
    rec("Videos filter hides the PDF", "ui-cat-test.pdf" not in txt_vid, txt_vid.replace("\n", " | ")[:120])
    # the shipped blkom parser, on a page shaped like a real episode page
    episode = """<!doctype html><html><head><meta charset="utf-8"><title>Psyren</title></head><body>
      <h1>Psyren</h1>
      <div class="modal-body direct-download">
        <a href="https://bkvideo.site/video/aaa111/download?s=t1">360p 44 MiB</a>
        <a href="https://bkvideo.site/video/bbb222/download?s=t2">480p 72.31 MiB</a>
        <a href="https://bkvideo.site/video/ccc333/download?s=t3">720p 114.24 MiB</a>
        <a href="https://bkvideo.site/video/ddd444/download?s=t4">1080p 241.06 MiB</a>
      </div>
      <a href="https://www.blkom.com/anime/psyren/download">premium bulk page</a>
      <a href="https://www.blkom.com/watch/psyren/1">الحلقة : 1</a>
      <a href="https://www.blkom.com/watch/psyren/2">الحلقة : 2</a>
      <a href="https://www.blkom.com/watch/another-show/9">الحلقة : 9</a>
    </body></html>"""
    pg2 = br.new_page()
    pg2.set_content(episode)
    pg2.add_script_tag(path=os.path.join(D, "extension-chrome", "blkom-parse.js"))
    r = pg2.evaluate("""() => { const L = ESMBlkom.qualityLinks(document);
        return {n: L.length, top: L[0] && L[0].quality, pick720: ESMBlkom.pick(L, 720).quality,
                best: ESMBlkom.pick(L, 'best').quality, low: ESMBlkom.pick(L, 240).quality,
                eps: ESMBlkom.episodes(document, 'psyren').map(e => e.n),
                name: ESMBlkom.fileName('Psyren', 6, 720)}; }""")
    rec("blkom parser finds the 4 quality links", r["n"] == 4 and r["top"] == 1080, json.dumps(r)[:160])
    rec("blkom parser picks 720p and falls back correctly", r["pick720"] == 720 and r["best"] == 1080 and r["low"] == 360, str(r))
    rec("blkom parser lists the episodes of this anime only", r["eps"] == [1, 2], str(r["eps"]))
    rec("blkom file name", r["name"] == "[Blkom.com] Psyren Ep6 [720p].mp4", r["name"])

    anime = """<!doctype html><html><head><meta charset="utf-8"><title>Psyren</title></head><body>
      <h1>Psyren</h1>
      <a href="https://www.blkom.com/watch/psyren/1">الحلقة : 1</a>
      <a href="https://www.blkom.com/watch/psyren/2">الحلقة : 2</a></body></html>"""
    pg3 = br.new_page()
    pg3.route("https://www.blkom.com/anime/psyren",
              lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=anime))
    pg3.goto("https://www.blkom.com/anime/psyren")
    pg3.add_script_tag(path=os.path.join(D, "extension-chrome", "blkom-parse.js"))
    pg3.add_script_tag(path=os.path.join(D, "extension-chrome", "blkom.js"))
    time.sleep(1)
    label = pg3.evaluate("""() => { const h = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
        return h ? h.shadowRoot.querySelector('#btn').textContent.trim() : null; }""")
    rec("blkom button is added on an anime page", label is not None and "ESM" in label, str(label))
    pg3.screenshot(path=os.path.join(OUT, "ui-blkom-button.png"))
    # light theme and the numbered-list builder
    pg4 = br.new_page()
    pg4.goto(H, wait_until="load"); pg4.wait_for_selector("#btnSettings", timeout=20000); time.sleep(2)
    pg4.evaluate("document.querySelector(\'#btnSettings\').click()"); pg4.wait_for_selector("#setThemeList", timeout=10000)
    pg4.evaluate("() => document.querySelector('#setThemeList button[data-k=daylight]').click()"); time.sleep(1)
    bg = pg4.evaluate("() => getComputedStyle(document.body).backgroundColor")
    rec("light theme switches the background", bg not in ("rgb(14, 17, 22)", ""), bg)
    pg4.screenshot(path=os.path.join(OUT, "ui-light.png"))
    pg4.evaluate("() => document.querySelector('#setThemeList button[data-k=midnight]').click()"); time.sleep(1)
    bg2 = pg4.evaluate("() => getComputedStyle(document.body).backgroundColor")
    rec("dark theme comes back", bg2 == "rgb(14, 17, 22)", bg2)
    pg4.keyboard.press("Escape"); time.sleep(1)
    pg4.evaluate("document.querySelector('#btnBatch').click()"); time.sleep(1)
    pg4.fill("#btPat", "https://example.com/episode-[*].zip")
    pg4.fill("#btFrom", "3"); pg4.fill("#btTo", "6"); pg4.fill("#btStep", "1")
    pg4.evaluate("document.querySelector(\'#btnPatGen\').click()"); time.sleep(1)
    box = pg4.input_value("#btList")
    lines = [x for x in box.split("\n") if x.strip()]
    rec("numbered list builder makes 4 links", len(lines) == 4 and lines[0].endswith("episode-3.zip") and lines[-1].endswith("episode-6.zip"), str(lines)[:160])
    # a site's own error text must never become markup in the quality list
    pgq = br.new_page(viewport={"width": 1440, "height": 900})
    pgq.goto(H, wait_until="load")
    pgq.wait_for_selector("#btnAdd", timeout=20000)
    pgq.evaluate("document.querySelector('#btnAdd').click()")   # the field lives in the Add dialog
    pgq.wait_for_selector("#addUrl", state="visible", timeout=15000)
    pgq.evaluate("""() => {
      const of = window.fetch;
      window.fetch = (u, o) => {
        const s = String(u && u.url ? u.url : u);
        if (s.indexOf('/formats') >= 0) {
          return Promise.resolve(new Response(JSON.stringify({error: '<img src=x onerror="window.__pwn3=1">boom'}),
            {status: 500, headers: {'Content-Type': 'application/json'}}));
        }
        return of(u, o);
      };
    }""")
    pgq.fill("#addUrl", "https://www.youtube.com/watch?v=abc123")
    fired = pgq.evaluate("""async () => {
      const f = window.refreshVidRow;
      if (typeof f !== 'function') return 'no-function';
      document.getElementById('addUrl').dispatchEvent(new Event('input', {bubbles: true}));
      await f();
      return 'ran';
    }""")
    time.sleep(1)
    qtxt = pgq.inner_text("#addQuality")
    rec("the quality-error path actually ran", fired == "ran", str(fired))
    qpwn = pgq.evaluate("() => !!window.__pwn3")
    qimgs = pgq.evaluate("() => document.querySelectorAll('#addQuality img').length")
    rec("markup in a quality error is shown literally", "<img" in qtxt and not qpwn and qimgs == 0,
        "shown=%r pwned=%s imgs=%d" % (qtxt[:90], qpwn, qimgs))
    pgq.close()

    # the browser-login switch ships off, in plain words
    pgs = br.new_page(viewport={"width": 1440, "height": 900})
    pgs.goto(H, wait_until="load")
    pgs.wait_for_selector("#btnSettings", timeout=20000)
    pgs.evaluate("document.querySelector('#btnSettings').click()")
    pgs.wait_for_selector("#setBrowserLogin", timeout=10000)
    sw = pgs.evaluate("() => ({on: document.getElementById('setBrowserLogin').checked, label: document.getElementById('setBrowserLogin').parentElement.parentElement.querySelector('label').textContent})")
    truth = call("GET", "/settings")
    tv = bool((truth.get("settings") or truth).get("browserLogin"))
    rec("browser login switch is labelled and shows the helper's own value",
        "browser login" in sw["label"].lower() and sw["on"] == tv,
        "switch=%s helper=%s label=%s" % (sw["on"], tv, sw["label"][:50]))
    pgs.screenshot(path=os.path.join(OUT, "ui-browser-login.png"))
    pgs.close()

    # a chapter title comes from the page: markup in it must show as text, never run
    import urllib.parse as _up
    payload = json.dumps({"url": "https://example.com/series", "title": "Hostile",
                          "chapters": [{"num": 1, "title": "<img src=x onerror=\"window.__pwn=1\">Chapter one"}]})
    pgx = br.new_page(viewport={"width": 1440, "height": 900})
    pgx.goto(H + "/#manga=" + _up.quote(payload), wait_until="load")
    pgx.wait_for_selector("#mgList", timeout=20000)
    time.sleep(2)
    shown = pgx.inner_text("#mgList")
    pwned = pgx.evaluate("() => !!window.__pwn")
    imgs = pgx.evaluate("() => document.querySelectorAll('#mgList img').length")
    rec("markup in a chapter title is shown literally", "<img" in shown and not pwned and imgs == 0,
        "shown=%r pwned=%s imgs=%d" % (shown[:80], pwned, imgs))
    pgx.screenshot(path=os.path.join(OUT, "ui-manga-title.png"))
    pgx.close()
    # ---- IDM-style add dialog ----
    pgd = br.new_page(viewport={"width": 1440, "height": 900})
    pgd.goto(H, wait_until="load")
    pgd.wait_for_selector("#btnAdd", timeout=20000)
    pgd.evaluate("document.querySelector('#btnAdd').click()")
    pgd.wait_for_selector("#addUrl", state="visible", timeout=15000)
    pgd.fill("#addUrl", "https://proof.ovh.net/files/1Mb.dat")
    pgd.evaluate("() => document.getElementById('addUrl').dispatchEvent(new Event('input',{bubbles:true}))")
    pgd.evaluate("async () => { if (typeof refreshAddSize === 'function') await refreshAddSize(); }")
    time.sleep(2)
    info = pgd.evaluate("() => ({size: document.getElementById('addSize').value, type: document.getElementById('addType').value, name: document.getElementById('addName').value, later: !!document.getElementById('btnAddToList'), change: !!document.getElementById('btnChangeDir')})")
    rec("add dialog shows name, size and type",
        ("MB" in info["size"] or "KB" in info["size"]) and info["type"] not in ("-", "") and info["name"].endswith(".dat"),
        json.dumps(info)[:170])
    rec("add dialog has Start, the waiting list button and Change folder",
        info["later"] and info["change"], json.dumps(info)[:120])

    # the picker opens at the saved base folder. A suite that ran earlier may have left it
    # pointing at a folder that no longer exists, and the page then says so and lists nothing -
    # correctly. This suite sets the folder it needs: its own temp folder, which it made above.
    # the picker opens at the folder in Save to, or the saved base folder. This suite makes
    # sure that folder exists, then opens it; if it stays empty, the failure carries the page's
    # own message so the next reader knows which folder it refused and why.
    cur = (pgd.input_value("#addDir") or "").strip() or T
    os.makedirs(cur, exist_ok=True)
    # the picker lists the folders inside the folder it opened. This suite puts two there first:
    # the folder the dialog opened in was empty, and an empty listing is a correct answer to
    # "what is in here", not a failure of the picker. The names are unlikely to exist already.
    planted = ["esm picker one", "esm picker two"]
    for nm in planted:
        os.makedirs(os.path.join(cur, nm), exist_ok=True)
    call("POST", "/settings", {"baseDir": T})
    pgd.evaluate("document.querySelector('#btnChangeDir').click()")
    try:
        pgd.wait_for_selector("#dirList", timeout=10000)
    except Exception:
        pgd.screenshot(path=os.path.join(OUT, "ui-picker-failed.png"))
        try:
            msg = pgd.inner_text("#dirMsg")
        except Exception:
            msg = "(no message element)"
        rec("folder picker opens and lists folders", False,
            "empty picker at %r; the page said: %s" % (cur, (msg or "(nothing)")[:200]))
        raise
    time.sleep(2)
    dirs = pgd.evaluate("() => [...document.querySelectorAll('#dirList button')].map(b=>b.textContent)")
    path = pgd.inner_text("#dirPath")
    rec("folder picker lists folders from disk",
        all(any(nm in str(d) for d in dirs) for nm in planted) and ("\\" in path or "/" in path),
        (path[:60] + " | " + str(dirs[:4])))
    pgd.evaluate("document.querySelector('#btnDirUse').click()")
    time.sleep(1)
    chosen = pgd.input_value("#addDir")
    rec("the chosen folder goes into Save to", bool(chosen), chosen[:80])
    for nm in planted:
        try:
            os.rmdir(os.path.join(cur, nm))
        except OSError:
            pass
    pgd.screenshot(path=os.path.join(OUT, "ui-add-dialog.png"))
    call("POST", "/settings", {"baseDir": ""})

    pgd.evaluate("document.querySelector('#btnAddToList').click()")
    time.sleep(4)
    wait_txt = pgd.inner_text("#cWait")
    rows = pgd.evaluate("() => [...document.querySelectorAll('#rows tr')].map(r=>r.innerText)")
    queued = [r for r in rows if "Queued" in r]
    rec("Add to the waiting list leaves the row in Queued", len(queued) >= 1,
        (wait_txt + " | " + (queued[0][:120] if queued else "no queued row")))
    pgd.screenshot(path=os.path.join(OUT, "ui-queued.png"))
    pgd.close()

    # a link dragged onto the window opens the same dialog, like IDM
    pgz = br.new_page(viewport={"width": 1440, "height": 900})
    pgz.goto(H, wait_until="load")
    pgz.wait_for_selector("#btnAdd", timeout=20000)
    pgz.evaluate("""() => {
      const dt = new DataTransfer();
      dt.setData('text/uri-list', 'https://proof.ovh.net/files/1Mb.dat');
      document.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
    }""")
    time.sleep(2)
    shown = pgz.evaluate("() => ({open: document.getElementById('dlgAdd').classList.contains('open') || getComputedStyle(document.getElementById('dlgAdd')).display !== 'none', url: document.getElementById('addUrl').value})")
    rec("a dropped link opens the add dialog", shown["url"].startswith("https://proof.ovh.net/"), json.dumps(shown)[:120])
    pgz.close()

    # ---- clear completed: the row leaves the list, the file stays ----
    cd = os.path.join(T, "Clear")
    os.makedirs(cd, exist_ok=True)
    cg = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"], {"dir": cd, "out": "clear-me.dat"}])["result"]
    t0 = time.time()
    done = False
    while time.time() - t0 < 150:
        if rpc("aria2.tellStatus", [cg, ["status"]])["result"]["status"] == "complete":
            done = True
            break
        time.sleep(2)
    cpath = os.path.join(cd, "clear-me.dat")
    pgc = br.new_page(viewport={"width": 1440, "height": 900})
    pgc.goto(H, wait_until="load")
    pgc.wait_for_selector("#btnClearDone", timeout=20000)
    time.sleep(2)
    pgc.evaluate("document.querySelector('#btnClearDone').click()")
    pgc.wait_for_selector("#dlgClearDone", timeout=10000)
    dlg = pgc.evaluate("() => ({files: document.getElementById('clrFiles').checked, warn: getComputedStyle(document.getElementById('clrWarn')).display, text: document.getElementById('clrCount').textContent})")
    rec("clear-completed asks first and leaves the files alone by default",
        dlg["files"] is False and dlg["warn"] == "none", json.dumps(dlg)[:140])
    pgc.evaluate("document.querySelector('#btnClearGo').click()")
    time.sleep(4)
    rows_txt = pgc.inner_text("#rows")
    rec("clearing removes the finished row and keeps the file on disk",
        done and "clear-me.dat" not in rows_txt and os.path.isfile(cpath),
        "complete=%s onDisk=%s rowGone=%s" % (done, os.path.isfile(cpath), "clear-me.dat" not in rows_txt))
    pgc.close()

    # the destructive branch, checked at the helper level
    probe_file = os.path.join(cd, "delete-me.txt")
    open(probe_file, "w", encoding="utf-8").write("bye")
    j = call("POST", "/file/delete", {"path": probe_file})
    rec("deletes a finished file only when asked explicitly",
        j.get("ok") is True and not os.path.exists(probe_file), str(j)[:120])
    j2 = call("POST", "/file/delete", {"path": "C:\\Windows\\notepad.exe"})
    rec("refuses to delete a Windows system file", j2.get("ok") is False, str(j2)[:140])

    # ---- themes: a list, a live preview, saved only when applied, readable states ----
    pgt = br.new_page(viewport={"width": 1440, "height": 900})
    pgt.goto(H, wait_until="load")
    pgt.wait_for_selector("#btnSettings", timeout=20000)
    pgt.evaluate("document.querySelector('#btnSettings').click()")
    pgt.wait_for_selector("#setThemeList", timeout=10000)
    nth = pgt.evaluate("() => document.querySelectorAll('#setThemeList button').length")
    rec("a list of themes is offered", nth >= 5, str(nth))
    before = pgt.evaluate("() => localStorage.getItem('esmTheme')")
    pgt.evaluate("() => document.querySelector('#setThemeList button[data-k=daylight]').click()")
    time.sleep(1)
    light = pgt.evaluate("() => ({cls: document.body.classList.contains('light'), bg: getComputedStyle(document.body).backgroundColor, saved: localStorage.getItem('esmTheme')})")
    rec("a theme previews live and is not saved until applied",
        light["cls"] and light["saved"] == before, json.dumps(light))
    ratios = pgt.evaluate("""() => {
      const rgb = s => { s = (s||'').trim();
        if (s.startsWith('#')) { const h = s.slice(1); return [0,2,4].map(i => parseInt(h.substr(i,2),16)); }
        const m = (s.match(/[\\d.]+/g) || []).map(Number);
        return m.length >= 3 ? m.slice(0,3) : [m[0]||0, m[1]||0, m[2]||0]; };
      const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); };
      const cs = getComputedStyle(document.documentElement);
      const bg = lum(rgb(cs.getPropertyValue('--bg2')));
      const out = {};
      ['green','yellow','red','accent'].forEach(k => { const c = lum(rgb(cs.getPropertyValue('--'+k))); const a = Math.max(bg,c), b = Math.min(bg,c); out[k] = Math.round(((a+0.05)/(b+0.05))*10)/10; });
      return out;
    }""")
    rec("state colours stay readable on a light theme", all(v >= 3.0 for v in ratios.values()), json.dumps(ratios))
    pgt.evaluate("document.querySelector('#btnThemeApply').click()")
    time.sleep(1)
    pgt.reload(wait_until="load")
    time.sleep(2)
    kept = pgt.evaluate("() => ({cls: document.body.classList.contains('light'), saved: localStorage.getItem('esmTheme')})")
    rec("the chosen theme survives a restart of the window", kept["cls"] and kept["saved"] == "daylight", json.dumps(kept))
    pgt.evaluate("() => { localStorage.setItem('esmTheme','midnight'); }")
    pgt.screenshot(path=os.path.join(OUT, "ui-themes.png"))
    pgt.close()

    # ---- sorting from the column headers, both directions, remembered ----
    pgs = br.new_page(viewport={"width": 1440, "height": 900})
    pgs.goto(H, wait_until="load")
    pgs.wait_for_selector("#btnSettings", timeout=20000)
    pgs.evaluate("""() => {
      localStorage.removeItem('esmSort');
      window.__rows = [
        {name:'beta.bin', size:200, done:200, status:'complete', gid:'s1', type:'prog', created:1000},
        {name:'alpha.bin', size:100, done:50, status:'active', gid:'s2', type:'prog', created:2000, speed:1000},
        {name:'gamma.bin', size:300, done:100, status:'paused', gid:'s3', type:'prog', created:3000}];
      window.__seed = () => { demo.length = 0; window.__rows.forEach(r => demo.push(Object.assign({}, r))); renderRows(); };
      setSort('added', -1); window.__seed();
    }""")
    MINE = ("alpha.bin", "beta.bin", "gamma.bin")

    def order():
        # only the three rows this check seeds: in the reversed order a failed video job from
        # ytsend is still in the list, and the app is right to show it. Comparing the whole
        # list against three names made the sort look broken because another suite had left a
        # row behind (run 47866761954, reorder job).
        pgs.evaluate("window.__seed()")
        seen = pgs.evaluate("() => Array.from(document.querySelectorAll('#rows tr td:first-child')).map(td => td.textContent.trim())")
        return [n for n in seen if n in MINE]
    def click(k):
        pgs.evaluate("document.querySelector('thead th[data-k=\"%s\"]').click()" % k)
        return order()
    asc = click("name"); desc = click("name")
    rec("clicking a column header sorts by it, and clicking again reverses it",
        asc == ["alpha.bin", "beta.bin", "gamma.bin"] and desc == ["gamma.bin", "beta.bin", "alpha.bin"],
        "%s / %s" % (asc, desc))
    big = click("size"); small = click("size")
    rec("size sorts largest first, then smallest first",
        big == ["gamma.bin", "beta.bin", "alpha.bin"] and small == ["alpha.bin", "beta.bin", "gamma.bin"],
        "%s / %s" % (big, small))
    bydate = click("date")
    saved = pgs.evaluate("() => localStorage.getItem('esmSort')")
    arrow = pgs.evaluate("() => { const th=document.querySelector('thead th[data-k=date]'); const a=th&&th.querySelector('.sarrow'); return a?a.textContent:''; }")
    rec("date sorts newest first, the header shows the direction, and the choice is saved",
        bydate == ["gamma.bin", "alpha.bin", "beta.bin"] and '"date"' in (saved or "") and arrow in (chr(0x25B2), chr(0x25BC)),  # created 3000, 2000, 1000
        "%s | %s | %s" % (bydate, saved, arrow))
    pgs.reload(wait_until="load")
    pgs.wait_for_selector("#btnSettings", timeout=20000)
    time.sleep(1)
    kept = pgs.evaluate("() => { const th=document.querySelector('thead th[data-k=date]'); return {cls: th.className, arrow: th.querySelector('.sarrow') ? th.querySelector('.sarrow').textContent : ''}; }")
    rec("the last sort choice survives a restart of the window", "sorted" in kept["cls"] and kept["arrow"] != "", json.dumps(kept))
    pgs.evaluate("() => { localStorage.removeItem('esmSort'); }")
    pgs.close()

    # --- clear completed, and the Delete key (both reported broken on the installed build) ---
    tb = os.path.join(T, "clear"); os.makedirs(tb, exist_ok=True)
    gA = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"],
                              {"dir": tb, "out": "clear-done.bin"}])["result"]
    for _ in range(40):
        time.sleep(1)
        if rpc("aria2.tellStatus", [gA, ["status"]])["result"]["status"] in ("complete", "error"):
            break
    # a finished video job through the helper: this is the row that used to survive
    # the clear, because the app sent an empty job id and never checked the answer
    jv = call("POST", "/download", {"url": "https://video.blender.org/w/4f9qYWd4X5gE1Ffr2knZGL",
                                    "format": "bv*[height<=360]+ba/b[height<=360]/w", "dir": tb, "start": "now"})
    jobv = jv.get("job") or ""
    for _ in range(150):
        time.sleep(2)
        jobs = call("GET", "/download/jobs").get("jobs", [])
        if next((x.get("status") for x in jobs if x.get("job") == jobv), "") in ("finished", "error", "cancelled"):
            break

    pgc = br.new_page(viewport={"width": 1440, "height": 900})
    seen = []
    pgc.on("dialog", lambda d: (seen.append(d.message), d.accept()))
    pgc.goto(H, wait_until="load")
    pgc.wait_for_selector("#btnSettings", timeout=20000)
    time.sleep(4)
    rows = lambda: "\n".join(pgc.eval_on_selector_all("#rows tr", "els => els.map(e => e.innerText)"))
    before = rows()
    pgc.evaluate("() => document.querySelector('#btnClearDone').click()")
    time.sleep(1)
    cnt = pgc.inner_text("#clrCount")
    import re as _re
    _n = int((_re.search(r"(\d+)", cnt) or [0, "0"])[1])
    rec("the finished download and the finished video job are both offered for clearing",
        "clear-done.bin" in before and _n >= 2, cnt + " | " + before.replace("\n", " | ")[:180])
    pgc.evaluate("() => document.querySelector('#btnClearGo').click()")
    time.sleep(8)
    after = rows()
    rec("clear completed takes the finished rows out of the list",
        "clear-done.bin" not in after, cnt + " | " + after.replace("\n", " | ")[:200])
    stopped = rpc("aria2.tellStopped", [0, 200]).get("result") or []
    rec("clear completed removes the finished engine job, not only the row",
        all(x.get("gid") != gA for x in stopped), "still in the engine" if any(x.get("gid") == gA for x in stopped) else "")
    jobs2 = call("GET", "/download/jobs").get("jobs", [])
    rec("clear completed removes a finished video job too (the row that used to stay)",
        bool(jobv) and all(x.get("job") != jobv for x in jobs2),
        "job=%s left=%s" % (jobv, [x.get("job") for x in jobs2])[:140])

    # the Delete key on a multi-selection
    gD1 = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"],
                               {"dir": tb, "out": "del-one.bin", "pause": "true"}])["result"]
    gD2 = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"],
                               {"dir": tb, "out": "del-two.bin", "pause": "true"}])["result"]
    time.sleep(3)
    pgc.evaluate("() => engineTick()")
    time.sleep(2)
    pgc.click("#rows tr")
    pgc.keyboard.press("Control+a")
    time.sleep(1)
    selected = pgc.eval_on_selector_all("#rows tr.selected", "e => e.length")
    pgc.keyboard.press("Delete")
    time.sleep(6)
    gids = [x.get("gid") for x in (rpc("aria2.tellActive", []).get("result") or [])
            + (rpc("aria2.tellWaiting", [0, 200]).get("result") or [])]
    rec("Ctrl+A selects the rows and Delete asks first", selected >= 2 and any("Remove" in m for m in seen),
        "selected=%d dialogs=%s" % (selected, [m[:40] for m in seen])[:180])
    rec("Delete removes the selected downloads from the engine",
        gD1 not in gids and gD2 not in gids, "left=%s" % (gids,)[:160])
    pgc.screenshot(path=os.path.join(OUT, "ui-after-clear.png"))
    pgc.close()

    # --- the waiting list starts by itself, and a row he paused by hand stays paused ---
    def find_by_name(nm):
        # tellStopped matters: this download is 1 MB and finishes in under a second, so by the
        # time a check looks it is neither active nor waiting - it is done, which is the result
        # the Resume check is trying to prove. Without it the check failed on a job that worked.
        for meth, args in (("aria2.tellActive", []), ("aria2.tellWaiting", [0, 200]),
                           ("aria2.tellStopped", [0, 200])):
            for it in (rpc(meth, args).get("result") or []):
                p_ = ((it.get("files") or [{}])[0].get("path") or "")
                if p_.replace("\\", "/").endswith(nm):
                    return meth, it
        return None, None

    pgn = br.new_page(viewport={"width": 1440, "height": 900})
    pgn.on("dialog", lambda d: d.accept())
    pgn.goto(H, wait_until="load")
    pgn.wait_for_selector("#btnSettings", timeout=20000)
    time.sleep(2)
    # this suite sets the number it needs instead of inheriting one from another suite: one
    # item at a time is the default, and the checks below read like it
    pgn.evaluate("HB('/settings',{waitSlots:'1'})")
    time.sleep(1)
    pgn.evaluate("document.querySelector('#btnAdd').click()")
    pgn.wait_for_selector("#addUrl", state="visible", timeout=10000)
    pgn.fill("#addUrl", "https://proof.ovh.net/files/1Mb.dat")
    pgn.fill("#addName", "ui-wait.bin")
    hint = pgn.inner_text("#addWaitHint")
    pgn.evaluate("document.querySelector('#btnAddToList').click()")
    # 1.2.19: the waiting list starts it on its own, so it must leave the waiting list with no
    # press at all. Give the runner a few seconds, then look.
    meth = it = None
    for _ in range(15):
        time.sleep(1)
        meth, it = find_by_name("ui-wait.bin")
        if meth in ("aria2.tellActive", "aria2.tellStopped"):
            break
    rec("the add window says the item starts by itself",
        "starts by itself" in hint, hint[:140])
    rec("adding without Download now starts on its own, no press",
        meth in ("aria2.tellActive", "aria2.tellStopped")
        and (it or {}).get("status") in ("active", "complete"),
        "found in %s status=%s" % (meth, (it or {}).get("status")))
    # opening the window again must not undo a pause he made by hand. The file is slowed on
    # purpose (300 KB/s in the add window's own speed field) so it is still running when the
    # page pauses it - a fast file is over before a pause can mean anything.
    pgn.evaluate("document.querySelector('#btnAdd').click()")
    pgn.wait_for_selector("#addUrl", state="visible", timeout=10000)
    pgn.fill("#addUrl", "https://proof.ovh.net/files/10Mb.dat")
    pgn.fill("#addName", "ui-hold.bin")
    pgn.evaluate("() => { const m = document.querySelector('#addMore'); if (m) m.open = true; const l = document.querySelector('#addLimit'); if (l) l.value = '300'; }")
    pgn.evaluate("document.querySelector('#btnAddToList').click()")
    methh = ith = None
    for _ in range(30):
        time.sleep(1)
        methh, ith = find_by_name("ui-hold.bin")
        if methh == "aria2.tellActive":
            break
    row = pgn.locator("#rows tr", has_text="ui-hold.bin").first
    found_row = row.count() > 0
    rec("the slowed download is running, so a pause can be measured", found_row and methh == "aria2.tellActive",
        "row=%s found in %s status=%s" % (found_row, methh, (ith or {}).get("status")))
    if not (found_row and methh == "aria2.tellActive"):
        for _it in (ith, it):
            g_ = (_it or {}).get("gid")
            if g_:
                for _m in ("aria2.remove", "aria2.removeDownloadResult"):
                    try:
                        rpc(_m, [g_])
                    except Exception:
                        pass
        pgn.close()
        print("SUMMARY", sum(1 for _, ok in res if ok), "passed of", len(res))
        sys.exit(1)
    row.click()
    time.sleep(1)
    pgn.evaluate("document.querySelector('#btnPause').click()")
    time.sleep(3)
    methp, itp = find_by_name("ui-hold.bin")
    stp = (itp or {}).get("status")
    rec("pausing a waiting-list row from the page pauses it",
        methp in ("aria2.tellWaiting", "aria2.tellStopped") and stp in ("paused", "waiting", "complete"),
        "found in %s status=%s" % (methp, stp))
    pgn.goto(H, wait_until="load")
    pgn.wait_for_selector("#btnSettings", timeout=20000)
    time.sleep(6)
    meth2, it2 = find_by_name("ui-hold.bin")
    rec("opening the app again does not restart a row he paused by hand",
        (it2 or {}).get("status") in ("paused", "waiting", "complete"),
        "found in %s status=%s" % (meth2, (it2 or {}).get("status")))
    # his press starts it again
    row = pgn.locator("#rows tr", has_text="ui-hold.bin").first
    row.click()
    time.sleep(1)
    pgn.evaluate("document.querySelector('#btnResume').click()")
    time.sleep(4)
    meth3, it3 = find_by_name("ui-hold.bin")
    st3 = (it3 or {}).get("status")
    rec("pressing Resume starts the held download",
        meth3 in ("aria2.tellActive", "aria2.tellStopped") and st3 in ("active", "complete"),
        "found in %s status=%s" % (meth3, st3))
    # 100 MB does not belong in the rest of the run
    for _it in (it3, it2, itp, ith):
        g_ = (_it or {}).get("gid")
        if not g_:
            continue
        for _m in ("aria2.remove", "aria2.removeDownloadResult"):
            try:
                rpc(_m, [g_])
            except Exception:
                pass
    for _it in (it,):
        g_ = (_it or {}).get("gid")
        if g_:
            for _m in ("aria2.remove", "aria2.removeDownloadResult"):
                try:
                    rpc(_m, [g_])
                except Exception:
                    pass
    # the explicit exception still starts at once
    pgn.evaluate("document.querySelector('#btnAdd').click()")
    pgn.wait_for_selector("#addUrl", state="visible", timeout=10000)
    pgn.fill("#addUrl", "https://proof.ovh.net/files/1Mb.dat")
    pgn.fill("#addName", "ui-now.bin")
    pgn.evaluate("document.querySelector('#btnStartAdd').click()")
    time.sleep(5)
    meth4, it4 = find_by_name("ui-now.bin")
    # what he asked for is that the press started it: running now, or already finished because
    # 1 MB is over before the look. Accepting only "active" made this fail on a fast runner.
    rec("Download now still starts at once, because he pressed it",
        meth4 in ("aria2.tellActive", "aria2.tellStopped") and (it4 or {}).get("status") in ("active", "complete"),
        "found in %s status=%s" % (meth4, (it4 or {}).get("status")))
    for _m in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            rpc(_m, [(it4 or {}).get("gid")])
        except Exception:
            pass
    pgn.close()

    bg = open(os.path.join(D, "extension-chrome", "background.js"), encoding="utf-8").read()
    rec("the video button opens the add dialog instead of starting silently",
        "openAddDialog(item.url" in bg and "startVideo(item.url" not in bg, "")
    br.close()
try:
    rpc("aria2.remove", [g])
except Exception:
    # a finished gid answers 400 here; the check above already said what happened
    pass
print("SUMMARY", sum(1 for _, ok in res if ok), "passed of", len(res))
sys.exit(0 if all(ok for _, ok in res) else 1)
