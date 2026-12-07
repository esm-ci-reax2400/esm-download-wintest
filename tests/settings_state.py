"""The state features.py has to leave behind, checked from outside the suite.

features.py says in its own words that it put every setting back. This is the same claim made by
something that did not do the restoring: it runs right after the suite and asks the app. A restore
that quietly does nothing cannot pass this, whatever the suite says about itself.
"""
import json, os, sys, urllib.request

D = os.environ["ESM_DIR"]
H = "http://127.0.0.1:6801"
sec = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


r = urllib.request.Request(H + "/settings", headers={"X-ESM-Token": sec})
s = json.loads(urllib.request.urlopen(r, timeout=30).read().decode() or "{}")
rec("the base folder is back to the default", (s.get("baseDir") or "") == "", repr(s.get("baseDir")))
rec("the duplicate policy is back to ask", s.get("dupPolicy") == "ask", repr(s.get("dupPolicy")))
rec("the watched folder is back to empty", (s.get("watchDir") or "") == "", repr(s.get("watchDir")))
cats = s.get("categories") or []
rec("the five default categories are back", len(cats) == 5, str([c.get("name") for c in cats])[:120])
print("\n%d/%d passed" % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
