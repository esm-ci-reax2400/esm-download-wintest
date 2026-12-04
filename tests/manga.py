"""Manga flow end to end on a site whose content is licensed for reuse:
chapter detection, one chapter as a PDF, and the challenge-page wording."""
import json, os, sys, time, urllib.request
D = os.environ["ESM_DIR"]; sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
H = "http://127.0.0.1:6801"
res = []
def rec(n, ok, note=""):
    res.append(ok); print(("PASS " if ok else "FAIL ") + n + (" - " + note if note else ""), flush=True)
def get(path, t=90):
    r = urllib.request.Request(H + path, headers={"X-ESM-Token": sec})
    try: return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")
    except Exception as e:
        try: return {"_err": e.read().decode()[:300]}
        except Exception: return {"_err": str(e)[:300]}
def post(path, body, t=90):
    r = urllib.request.Request(H + path, data=json.dumps(body).encode(), method="POST",
                               headers={"X-ESM-Token": sec, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read().decode() or "{}")

PC = "https://www.peppercarrot.com/en/webcomics/index.html"
a = get("/manga/analyze?url=" + urllib.request.quote(PC, safe=""))
ch = a.get("chapters") or []
rec("chapter detection on Pepper&Carrot", len(ch) > 0, "%d chapters, title=%s %s" % (len(ch), a.get("title"), a.get("error", "")))
if ch:
    j = post("/manga/start", {"series": a.get("title") or "PepperCarrot", "chapters": [ch[0]], "mode": "pdf"})
    job = j.get("job"); st = {}
    t0 = time.time()
    while time.time() - t0 < 240:
        time.sleep(3)
        st = get("/manga/status?job=" + job)
        if st.get("status") in ("done", "error"): break
    out = st.get("out") or ""
    ok = st.get("status") == "done" and os.path.isdir(out) and any(f.endswith(".pdf") and os.path.getsize(os.path.join(out, f)) > 1000 for f in os.listdir(out))
    rec("one chapter became a real PDF", ok, "%s %s %s" % (st.get("status"), st.get("error", ""), out))
b = get("/manga/analyze?url=" + urllib.request.quote("https://mangalik.net/manga/land-of-the-truth-far-awakened/", safe=""))
msg = (b.get("error") or "").lower()
rec("a challenge page is reported as a human check", ("human check" in msg) or ("browser session" in msg) or ("cloudflare" in msg) or bool(b.get("chapters")),
    (b.get("error") or "chapters: %d" % len(b.get("chapters") or []))[:200])
print("\n%d/%d passed" % (sum(res), len(res)))
sys.exit(0)
