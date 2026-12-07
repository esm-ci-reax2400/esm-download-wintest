"""Does the helper refuse a request before it acts, or only refuse the reply afterwards?

Every check here is made from outside the app, over the same local port a web page
would use. Nothing in this file trusts the helper's own claims: it looks at the HTTP
status AND at the state the request would have changed.
"""
import json, os, sys, urllib.request, urllib.error

D = os.environ["ESM_DIR"]
SEC = open(os.path.join(D, "scripts", "secret.txt")).read().strip()
BASE = "http://127.0.0.1:6801"
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def call(path, body=None, token=False, method=None, timeout=20):
    """(status, parsed json or text). Never raises on 4xx/5xx."""
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-ESM-Token"] = SEC
    req = urllib.request.Request(BASE + path, data=data, headers=headers,
                                 method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        code = e.code
    except Exception as e:
        return 0, {"error": str(e)}
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, raw


# --- the two probes the launcher and the extension use before they hold a secret
c, j = call("/app/version")
rec("no token: /app/version still answers (the extension probes it before launch)",
    c == 200 and isinstance(j, dict) and "version" in j, "status %s" % c)
c, j = call("/ffmpeg/status")
rec("no token: /ffmpeg/status still answers (the launcher waits on it)", c == 200, "status %s" % c)

# --- B2: state-changing GETs must be refused before they run
for path, name in (("/spider?url=http%3A%2F%2F127.0.0.1%3A6801%2F&depth=1&max=3", "/spider"),
                   ("/title?url=https%3A%2F%2Fexample.com%2F", "/title"),
                   ("/formats2?url=https%3A%2F%2Fexample.com%2F", "/formats2"),
                   ("/playlist?url=https%3A%2F%2Fexample.com%2F", "/playlist"),
                   ("/ytdlp/update", "/ytdlp/update"),
                   ("/ffmpeg/get", "/ffmpeg/get"),
                   ("/settings", "GET /settings")):
    c, j = call(path)
    rec("no token: %s refused" % name, c == 403, "status %s" % c)

# --- B6: with the token the settings still answer, and never carry a password
c, j = call("/settings", token=True)
rec("with token: GET /settings answers", c == 200 and isinstance(j, dict), "status %s" % c)
leak = ""
if isinstance(j, dict):
    p = str(j.get("proxy") or "")
    if "@" in p.split("://", 1)[-1] and ":" in p.split("@")[0].split("://", 1)[-1]:
        leak = "proxy carries a password"
    leak = leak or ("password field present" if j.get("pass") else "")
rec("GET /settings never returns a proxy password", not leak, leak or "no password in the reply")

# --- B1: POST routes must be refused before the handler runs
c, j = call("/download/action", {"job": "no-such-job", "action": "cancel"})
rec("no token: POST /download/action refused", c == 403, "status %s" % c)

# app update: ask for a check without the token, then read the state with the token.
c0, before = call("/app/update", token=True)
c, j = call("/app/update/check", {})
rec("no token: POST /app/update/check refused", c == 403, "status %s" % c)
c2, after = call("/app/update", token=True)
state_before = (before or {}).get("state") if isinstance(before, dict) else None
state_after = (after or {}).get("state") if isinstance(after, dict) else None
rec("no token: POST /app/update/check did not start a check",
    state_after in (None, "idle", "uptodate", "error") or state_after == state_before,
    "state %s -> %s" % (state_before, state_after))

c, j = call("/app/update/apply", {})
rec("no token: POST /app/update/apply refused", c == 403, "status %s" % c)

# a settings write without the token must not change anything. The value is set first with
# the token, so the check does not depend on what an earlier suite happened to leave here.
call("/settings", {"dupPolicy": "ask"}, token=True)
c, j = call("/settings", {"dupPolicy": "overwrite"})
rec("no token: POST /settings refused", c == 403, "status %s" % c)
c, j = call("/settings", token=True)
rec("no token: POST /settings changed nothing", c == 200 and (j or {}).get("dupPolicy") != "overwrite",
    "dupPolicy now %r" % (j or {}).get("dupPolicy"))

# --- the same calls with the token must still work, or the gate would be a wall
c, j = call("/spider?url=http%3A%2F%2F127.0.0.1%3A6801%2F&depth=1&max=3", token=True, timeout=60)
rec("with token: /spider still works", c == 200, "status %s" % c)
c, j = call("/dirs?path=" + urllib.request.quote(os.environ.get("USERPROFILE", "C:\\")), token=True)
rec("with token: /dirs still works", c == 200, "status %s" % c)
c, j = call("/appurl", token=True)
rec("with token: /appurl still returns the install path", c == 200 and isinstance(j, dict) and j.get("install"),
    "status %s" % c)

print("GATE SUMMARY: %d/%d" % (sum(1 for x in res if x), len(res)))
sys.exit(0 if all(res) else 1)
