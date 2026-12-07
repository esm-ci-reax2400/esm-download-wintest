"""Every request the extension makes to the helper must carry the per-install secret.

The helper checks the token before any route runs, so a request without it is refused with
"not allowed" and the page then looks unsupported. That is what the page-extraction path did:
a GET with no token, refused on every page, and the panel said "No supported page extraction
or direct file was found. Reason: not allowed".

This reads the installed extension, so the old-build job runs it too and it has to go red
there. It also feeds itself a file shaped like the old one, so the suite proves on the new
build that the check can fail at all.
"""
import os
import sys

import probes

D = os.environ["ESM_DIR"]
EXT = os.path.join(D, "extension-chrome")
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


ok, note = probes.extension_requests_carry_token(EXT)
rec("every helper request in the extension carries the token", ok, note)

# the check has to be able to fail: this is the exact shape the page-extraction path had
import tempfile
tmp = tempfile.mkdtemp(prefix="esmtok-")
with open(os.path.join(tmp, "background.js"), "w", encoding="utf-8") as f:
    f.write("async function helperPost(path,body){\n"
            " return getJson(HELPER+path,{method:'POST',headers:{'X-ESM-Token':token}});\n"
            "}\n"
            "async function variants(url){\n"
            " return getJson(HELPER+'/formats2?url='+url,{timeout:1});\n"
            "}\n"
            "async function appUrl(){return getJson(HELPER+'/appurl',{timeout:1});}\n")
bad_ok, bad_note = probes.extension_requests_carry_token(tmp)
rec("the check catches a helper request with no token", bad_ok is False, bad_note)
try:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
except Exception:
    pass

print("\n%d failed of %d" % (sum(1 for r in res if not r), len(res)), flush=True)
sys.exit(1 if any(not r for r in res) else 0)
