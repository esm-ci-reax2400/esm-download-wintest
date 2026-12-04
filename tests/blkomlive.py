"""Real blkom.com in real Edge with the unpacked extension: the closest thing to
his own PC that a runner can do. Information gathering, not a pass/fail gate:
Cloudflare may refuse a datacenter address, and that is reported as such."""
import json, os, sys, time, urllib.request
D = os.environ["ESM_DIR"]; EXT = os.path.join(D, "extension-chrome")
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"; OUT = os.path.join(os.getcwd(), "out"); os.makedirs(OUT, exist_ok=True)
SLUG = os.environ.get("BLKOM_SLUG", "psyren")
tok = os.path.join(EXT, "esm-token.js")
if not os.path.exists(tok):
    open(tok, "w").write('var ESM_RPC_SECRET = "%s";\n' % sec)
T = os.path.join(os.environ.get("RUNNER_TEMP", "C:\\Temp"), "esm-blive"); os.makedirs(T, exist_ok=True)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(os.path.join(T, "p" + str(int(time.time()))), channel="msedge",
        headless=True, args=["--no-first-run", "--disable-extensions-except=" + EXT, "--load-extension=" + EXT])
    pg = ctx.new_page()
    url = "https://www.blkom.com/anime/" + SLUG
    print("opening " + url, flush=True)
    pg.goto(url, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(6000)
    title = pg.title()
    print("page title: " + title[:120], flush=True)
    pg.screenshot(path=os.path.join(OUT, "blkomlive-page.png"))
    info = pg.evaluate("""() => {
      const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
      if (!host) return {ok:false, body:(document.body?document.body.innerText.slice(0,300):'')};
      const r = host.shadowRoot;
      r.querySelector('#btn').click();
      const eps = [...r.querySelectorAll('#eps input')];
      return {ok:true, eps:eps.length, ver:(r.querySelector('#ver')||{}).textContent||'', labels:eps.slice(0,4).map(e=>e.value)};
    }""")
    print("panel: " + json.dumps(info, ensure_ascii=False)[:300], flush=True)
    if info.get("ok") and info.get("eps"):
        # pick only the first two episodes, 480p, to keep the live test small
        pg.evaluate("""() => {
          const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#btn'));
          const r = host.shadowRoot;
          [...r.querySelectorAll('#eps input')].forEach((e,i)=>{ e.checked = i < 2; });
          r.querySelector('#q').value = '480';
          r.querySelector('#go').click();
        }""")
        status = ""
        for _ in range(90):
            pg.wait_for_timeout(1000)
            status = pg.evaluate("""() => {
              const host = [...document.documentElement.children].find(e => e.shadowRoot && e.shadowRoot.querySelector('#st'));
              return host ? host.shadowRoot.querySelector('#st').textContent : '';
            }""")
            if "تمت إضافة" in status or "لم أجد" in status or "تعذر" in status: break
        print("panel status: " + status[:400], flush=True)
        pg.screenshot(path=os.path.join(OUT, "blkomlive-panel.png"))
        j = json.loads(urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:6800/jsonrpc", data=json.dumps({"jsonrpc": "2.0", "id": "x", "method": "aria2.tellWaiting",
            "params": ["token:" + sec, 0, 50]}).encode()), timeout=30).read())
        names = [f.get("path", "") for it in j.get("result", []) for f in it.get("files", [])]
        live = [n for n in names if "Blkom" in n]
        print("queued from the live site: %d %s" % (len(live), live[:4]), flush=True)
    ctx.close()
print("done", flush=True)
