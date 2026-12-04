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

# a paused PDF so the category filter has something to show
g = rpc("aria2.addUri", [["https://proof.ovh.net/files/1Mb.dat"],
                          {"dir": os.path.join(T, "Documents"), "out": "ui-cat-test.pdf", "pause": "true"}])["result"]

from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge", headless=True, args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(H, wait_until="load")
    pg.wait_for_selector("#btnSettings", timeout=20000)
    time.sleep(2)
    pg.screenshot(path=os.path.join(OUT, "ui-main.png"))

    # settings dialog: categories editor, duplicate policy, autostart
    pg.click("#btnSettings")
    pg.wait_for_selector("#catList .catRow", timeout=10000)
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
    pg.click("#btnSetSave")
    time.sleep(2)
    s = call("GET", "/settings")
    cats = s.get("categories") or []
    rec("category edit saved to the helper", bool(cats) and cats[0].get("name") == "Anime" and cats[0].get("dir") == T, str(cats)[:160])
    rec("duplicate policy saved from the dialog", s.get("dupPolicy") == "skip", str(s.get("dupPolicy")))

    # add dialog: the folder follows the category route
    pg.click("#btnAdd")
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
    pg.on("dialog", lambda d: d.accept())
    pg.click("#btnAdd")
    pg.wait_for_selector("#addUrl", state="visible", timeout=10000)
    pg.fill("#addUrl", "https://proof.ovh.net/files/1Mb.dat")
    pg.fill("#addName", "ui-cat-test.pdf")
    pg.click("#btnStartAdd")
    time.sleep(3)
    wait = rpc("aria2.tellWaiting", [0, 200, ["gid", "files"]])["result"]
    act = rpc("aria2.tellActive", [["gid", "files"]])["result"]
    cnt = sum(1 for d in wait + act for f in d.get("files", []) for u in f.get("uris", [])
              if u.get("uri") == "https://proof.ovh.net/files/1Mb.dat")
    rec("duplicate with skip policy was not added again", cnt == 1, "copies in the list: %d" % cnt)

    # category sorting in the sidebar
    pg.goto(H, wait_until="load"); pg.wait_for_selector("#btnSettings", timeout=20000); time.sleep(4)
    pg.click('.side-item[data-f="doc"]'); time.sleep(1)
    txt_doc = pg.inner_text("#rows")
    rec("Documents filter shows the PDF", "ui-cat-test.pdf" in txt_doc, txt_doc.replace("\n", " | ")[:120])
    pg.screenshot(path=os.path.join(OUT, "ui-doc-cat.png"))
    pg.click('.side-item[data-f="vid"]'); time.sleep(1)
    txt_vid = pg.inner_text("#rows")
    rec("Videos filter hides the PDF", "ui-cat-test.pdf" not in txt_vid, txt_vid.replace("\n", " | ")[:120])
    br.close()
rpc("aria2.remove", [g])
print("SUMMARY", sum(1 for _, ok in res if ok), "passed of", len(res))
sys.exit(0 if all(ok for _, ok in res) else 1)
