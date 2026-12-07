"""The installer's delete list is generated, and this checks the generator before it is trusted.

Two things can go wrong and both delete a user's files: a line that is not a plain relative
path (absolute, drive, UNC, "..", a wildcard, or a "$" NSIS would expand), and a payload entry
that is a reparse point, so a Delete would follow a junction out of the install folder. The
generator must refuse both, and the manifest it does write must contain no wildcard and no
recursive RMDir. Exit code 0 = every check passed.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "installer"))
import mkmanifest  # noqa: E402

fails = []
total = [0]


def check(name, cond, detail=""):
    total[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (("  ->  " + detail) if detail else ""))
    if not cond:
        fails.append(name)


BAD = ["C:\\Windows\\System32\\x.dll", "\\\\server\\share\\x", "\\abs\\x", "..\\..\\x",
       "scripts\\ytdlp-*", "scripts\\cookies-?", "a$b.txt", "a\"b.txt", "", "   ",
       "notes/../../etc/passwd", "app\\..\\..\\x"]
for b in BAD:
    ok, why = mkmanifest.valid_rel(b)
    check("refuses %r" % b, not ok, why)

GOOD = {"scripts\\esm-helper.py": "scripts\\esm-helper.py",
        "app/index.html": "app\\index.html",
        "notes\\deep\\x.txt": "notes\\deep\\x.txt"}
for g, want in GOOD.items():
    ok, got = mkmanifest.valid_rel(g)
    check("accepts %r" % g, ok and got == want, str(got))

work = tempfile.mkdtemp()
payload = os.path.join(work, "payload")
os.makedirs(os.path.join(payload, "scripts"))
os.makedirs(os.path.join(payload, "app", "css"))
for rel in ("scripts\\esm-helper.py", "app\\index.html", "app\\css\\style.css"):
    with open(os.path.join(payload, *rel.split("\\")), "w", encoding="utf-8") as f:
        f.write("x")
out = os.path.join(work, "manifest.nsh")
rc = mkmanifest.build(payload, out)
check("a clean payload generates a manifest", rc == 0, "rc=%d" % rc)
if rc == 0:
    text = open(out, encoding="utf-8").read()
    lines = [l for l in text.splitlines() if l.strip() and not l.startswith(";")]
    check("every generated line is a Delete or a plain RMDir",
          all(l.startswith('Delete "$INSTDIR\\') or l.startswith('RMDir "$INSTDIR\\') for l in lines),
          "%d lines" % len(lines))
    check("no wildcard anywhere in the manifest", "*" not in text and "?" not in text)
    check("no recursive RMDir in the manifest", "/r" not in text.lower())
    check("the payload files and the two installer extras are all listed",
          sum(1 for l in lines if l.startswith("Delete")) == 3 + 2,
          "%d Delete lines" % sum(1 for l in lines if l.startswith("Delete")))
    check("the deepest folder is removed before its parent",
          'RMDir "$INSTDIR\\app\\css"' in text and
          text.index('RMDir "$INSTDIR\\app\\css"') < text.index('RMDir "$INSTDIR\\app"'))

# a junction inside the payload: the generator must refuse rather than emit a Delete that
# would walk out of the install folder
jdir = os.path.join(payload, "jlink")
target = os.path.join(work, "outside")
os.makedirs(target)
with open(os.path.join(target, "sentinel.txt"), "w", encoding="utf-8") as f:
    f.write("must not be deleted")
made = subprocess.run(["cmd", "/c", "mklink", "/J", jdir, target],
                      capture_output=True, text=True)
check("could create a junction inside the payload", made.returncode == 0,
      (made.stdout + made.stderr).strip()[:120])
if made.returncode == 0:
    rc2 = mkmanifest.build(payload, os.path.join(work, "m2.nsh"))
    check("a payload with a junction is refused", rc2 != 0, "rc=%d" % rc2)
    check("the junction target was not touched",
          os.path.isfile(os.path.join(target, "sentinel.txt")))

if fails:
    print("\n%d of %d checks failed: %s" % (len(fails), total[0], ", ".join(fails)))
else:
    print("\nall %d checks passed" % total[0])
sys.exit(1 if fails else 0)
