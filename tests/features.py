import json, os, sys, time, urllib.request
D = os.environ["ESM_DIR"]
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
res = []
def rec(name, ok, note=""):
    res.append((name, ok)); print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)
def call(m, u, b=None, tok=True, t=40):
    h = {"Content-Type": "application/json"}
    if tok: h["X-ESM-Token"] = sec
    r = urllib.request.Request(H + u, data=json.dumps(b).encode() if b is not None else None, method=m, headers=h)
    try:
        return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode()[:200]}
    except Exception as e:
        return {"_err": str(e)[:200]}
def rpc(m, p):
    b = json.dumps({"jsonrpc": "2.0", "id": "x", "method": m, "params": ["token:" + sec] + p}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:6800/jsonrpc", data=b), timeout=40).read())
T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm feat"); os.makedirs(T, exist_ok=True)
# the settings this suite asserts on are set here first. An earlier suite may have saved its
# own categories, base folder or duplicate policy, and then this suite would be measuring that
# suite's leftovers instead of the app's defaults. An empty category list is how the defaults
# come back (clean_cats returns DEFAULT_CATS for it).
# every setting this suite changes is put back on the way out, whatever the way out is. What
# saved the run before this was another suite rewriting the whole settings file as a side
# effect; in any other order the base folder this suite leaves behind is where the next suite
# writes, and the session audit stops the downloads it finds there.
_s0 = call("GET", "/settings")
_BEFORE = _s0.get("settings") or _s0 or {}
# an error answer is truthy, and then _KEEP matches nothing, the restore posts nothing and the
# check at the end compares nothing and passes. Say so instead.
rec("the settings were readable before this suite changed them",
    "baseDir" in _BEFORE or "dupPolicy" in _BEFORE, json.dumps(_BEFORE)[:160])
# only what this suite changes. GET /settings reports some settings as booleans and masks the
# proxy, and save_settings stores what it is given as a string, so posting a whole snapshot back
# would write "True" where the app expects "1". These four are strings in both directions.
_KEEP = ("categories", "dupPolicy", "baseDir", "watchDir")
def _restore():
    try:
        call("POST", "/settings", {k: _BEFORE[k] for k in _KEEP if k in _BEFORE})
    except Exception:
        pass

try:
    call("POST", "/settings", {"categories": [], "dupPolicy": "ask", "baseDir": ""})

    # 1. settings carry categories + duplicate policy
    s = call("GET", "/settings")
    cats = s.get("categories") or []
    rec("settings returns 5 default categories", len(cats) == 5 and cats[0].get("name") == "Programs", str(cats)[:160])
    rec("settings default duplicate policy is ask", s.get("dupPolicy") == "ask", str(s.get("dupPolicy")))

    # 2. save a custom category (site rule + own folder)
    custom = [{"name": "Anime", "exts": "mp4,mkv", "sites": "blkom.com", "dir": T},
              {"name": "Documents", "exts": "pdf,docx", "sites": "", "dir": ""}]
    sv = call("POST", "/settings", {"dupPolicy": "skip", "categories": custom})
    s2 = call("GET", "/settings")
    rec("save custom categories", [c["name"] for c in (s2.get("categories") or [])] == ["Anime", "Documents"], str(s2.get("categories"))[:160])
    rec("duplicate policy saved", s2.get("dupPolicy") == "skip", str(s2.get("dupPolicy")))

    # 3. routing: site rule wins over extension, extension rule, fallback
    r1 = call("GET", "/route?url=https://www.blkom.com/watch/x/1&name=ep1.mp4&base=" + urllib.parse.quote(T))
    rec("route: site rule -> Anime", r1.get("category") == "Anime" and r1.get("dir") == T, json.dumps(r1)[:160])
    r2 = call("GET", "/route?url=https://example.com/a.pdf&name=a.pdf&base=" + urllib.parse.quote(T))
    rec("route: extension rule -> Documents", r2.get("category") == "Documents" and r2.get("dir", "").endswith("Documents"), json.dumps(r2)[:160])
    r3 = call("GET", "/route?url=https://example.com/a.bin&name=a.bin&base=" + urllib.parse.quote(T))
    rec("route: unknown -> Other", r3.get("category") == "Other", json.dumps(r3)[:160])

    # 4. duplicate detection + rename
    g = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"], {"dir": T, "pause": "true"}])["result"]
    time.sleep(2)
    d1 = call("GET", "/dup?url=" + urllib.parse.quote("https://proof.ovh.net/files/1Mb.dat"))
    rec("duplicate found for a queued link", bool(d1.get("found")) and d1["found"][0]["id"] == g, json.dumps(d1)[:200])
    d2 = call("GET", "/dup?url=" + urllib.parse.quote("https://proof.ovh.net/files/1Mb.dat?fresh=1"))
    rec("no false duplicate", not d2.get("found"), json.dumps(d2)[:160])
    open(os.path.join(T, "taken.dat"), "wb").write(b"x")
    u1 = call("GET", "/uniquename?dir=" + urllib.parse.quote(T) + "&name=taken.dat")
    rec("unique name -> taken (2).dat", u1.get("name") == "taken (2).dat", str(u1))
    rpc("aria2.remove", [g])

    # 5. export needs the token, returns the list
    e0 = call("GET", "/export", tok=False)
    rec("export refused without token", e0.get("_status") == 403, str(e0)[:120])
    e = call("GET", "/export")
    rec("export contains settings and downloads", e.get("esm") == "export" and "settings" in e and "downloads" in e, list(e.keys())[:8].__str__())

    # 6. import adds unfinished downloads paused
    exp = {"esm": "export", "version": 1,
           "settings": {"dupPolicy": "rename", "baseDir": T},
           "categories": custom,
           "queues": [], "downloads": [{"uri": "https://proof.ovh.net/files/10Mb.dat?imported=1",
                                        "dir": T, "out": "imported.dat", "status": "paused"}]}
    im = call("POST", "/import", exp)
    time.sleep(3)
    w = rpc("aria2.tellWaiting", [0, 100, ["gid", "status", "files"]])["result"]
    found = [d for d in w if any(os.path.basename(f.get("path", "")) == "imported.dat" for f in d.get("files", []))]
    rec("import adds the paused download", im.get("added") == 1, json.dumps(im)[:160])
    s3 = call("GET", "/settings")
    rec("import restores settings", s3.get("dupPolicy") == "rename" and len(s3.get("categories") or []) == 2, str(s3.get("dupPolicy")))
    bad = call("POST", "/import", {"nope": 1})
    rec("import rejects a foreign file", bool(bad.get("error")), str(bad)[:120])

    # 7. autostart through the Windows Run key
    a0 = call("GET", "/autostart")
    rec("autostart supported on Windows", a0.get("supported") is True, str(a0)[:120])
    call("POST", "/autostart", {"enabled": True})
    time.sleep(1)
    a1 = call("GET", "/autostart")
    rec("autostart on writes the Run key", a1.get("enabled") is True and "ESM-Download.exe" in (a1.get("command") or ""), str(a1)[:160])
    call("POST", "/autostart", {"enabled": False})
    a2 = call("GET", "/autostart")
    rec("autostart off removes the Run key", a2.get("enabled") is False, str(a2)[:120])

    # 8. batch add (the blkom button path): one named folder, paused entries, names kept
    b1 = call("POST", "/batchadd", {"folder": "Anime Test", "items": [
        {"url": "https://proof.ovh.net/files/1Mb.dat", "name": "[Blkom.com] Test Ep1 [720p].mp4", "referer": "https://www.blkom.com/"},
        {"url": "https://proof.ovh.net/files/10Mb.dat", "name": "[Blkom.com] Test Ep2 [720p].mp4", "referer": "https://www.blkom.com/"}]})
    time.sleep(2)
    rec("batch add returns a folder and two entries", b1.get("added") == 2 and b1.get("dir", "").endswith("Anime Test"), json.dumps(b1)[:200])
    w2 = rpc("aria2.tellWaiting", [0, 200, ["gid", "status", "files"]])["result"]
    names = [os.path.basename(f.get("path", "")) for d in w2 for f in d.get("files", [])]
    rec("batch entries are paused with the given names", "[Blkom.com] Test Ep1 [720p].mp4" in names and "[Blkom.com] Test Ep2 [720p].mp4" in names, str(names)[:200])
    b2 = call("POST", "/batchadd", {"folder": "Anime Test", "items": [{"url": "not a url", "name": "bad.bin"}]})
    rec("batch add reports a bad link instead of failing", b2.get("ok") is True and b2.get("added") == 0 and len(b2.get("errors") or []) == 1, json.dumps(b2)[:200])

    # 9. tray icon + hotkey
    tr = call("GET", "/tray")
    rec("tray icon registered on Windows", tr.get("supported") is True and tr.get("icon") is True, json.dumps(tr)[:200])
    rec("global hotkey registered (Ctrl+Alt+D)", tr.get("hotkey") is True, json.dumps(tr)[:200])
    try:
        import ctypes
        hwnd = ctypes.windll.user32.FindWindowW("ESMDownloadTray", None)
        rec("tray window exists", bool(hwnd) and hwnd == tr.get("hwnd"), "hwnd=%s tray=%s" % (hwnd, tr.get("hwnd")))
    except Exception as e:
        rec("tray window exists", False, str(e)[:120])

    # 10. watched folder adds a metalink file by itself
    WD = os.path.join(T, "watch"); os.makedirs(WD, exist_ok=True)
    call("POST", "/settings", {"watchDir": WD})
    metalink = """<?xml version="1.0" encoding="UTF-8"?>
    <metalink version="3.0" xmlns="http://www.metalinker.org/">
     <files><file name="watch-test.dat"><size>1048576</size>
      <resources><url type="http">https://proof.ovh.net/files/1Mb.dat</url></resources>
     </file></files>
    </metalink>"""
    def count_url(u):
        n = 0
        for meth, args in (("aria2.tellActive", [["gid", "files"]]),
                           ("aria2.tellWaiting", [0, 500, ["gid", "files"]]),
                           ("aria2.tellStopped", [0, 500, ["gid", "files"]])):
            try:
                for d in rpc(meth, args)["result"]:
                    for f in d.get("files", []):
                        for x in f.get("uris", []):
                            if x.get("uri") == u:
                                n += 1
            except Exception:
                pass
        return n
    before = count_url("https://proof.ovh.net/files/1Mb.dat")
    open(os.path.join(WD, "test.metalink"), "w", encoding="utf-8").write(metalink)
    seen = False
    for _ in range(20):
        time.sleep(2)
        act = rpc("aria2.tellActive", [["gid", "files"]])["result"]
        wait = rpc("aria2.tellWaiting", [0, 200, ["gid", "files"]])["result"]
        if count_url("https://proof.ovh.net/files/1Mb.dat") > before:
            seen = True
            break
    rec("watched folder added the file on its own", seen, "")
    rec("watched folder moved the file to added/", os.path.exists(os.path.join(WD, "added", "test.metalink")), str(os.listdir(WD)))

    # 11. the tray's Open action really opens the app window
    aw = call("POST", "/appwindow", {})
    rec("tray Open launches an app window", aw.get("ok") is True, json.dumps(aw)[:200])

    # 12. file associations registered by the installer
    import subprocess
    import winreg
    def reg(path, name=""):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return str(winreg.QueryValueEx(k, name)[0])
        except Exception as e:
            return "MISSING: %s" % e
    tor = reg(r"Software\Classes\.torrent")
    torcmd = reg(r"Software\Classes\ESM.Download.Torrent\shell\open\command")
    magcmd = reg(r"Software\Classes\magnet\shell\open\command")
    rec("installer registers .torrent", "ESM" in tor and "ESM-Download.exe" in torcmd, tor + " / " + torcmd)
    rec("installer registers magnet: links", "ESM-Download.exe" in magcmd, magcmd)
finally:
    _restore()

_a0 = call("GET", "/settings")
_after = _a0.get("settings") or _a0 or {}
_left = {k: [_after.get(k), _BEFORE.get(k)] for k in _KEEP if k in _BEFORE and _after.get(k) != _BEFORE.get(k)}
rec("every setting this suite changed is back where it was found", not _left, json.dumps(_left)[:300])

print("SUMMARY", sum(1 for _, ok in res if ok), "passed of", len(res))
sys.exit(0 if all(ok for _, ok in res) else 1)
