"""The installer's delete list is generated, and this checks the generator before it is trusted.

Two things can go wrong and both delete a user's files: a line that is not a plain relative
path (absolute, drive, UNC, "..", a wildcard, or a "$" NSIS would expand), and a payload entry
that is a reparse point, so a Delete would follow a junction out of the install folder.

Each bad form is not only passed to valid_rel - it is put through build() itself, with the real
manifest already written, and three things are asserted: the build is refused, the refusal names
the offending entry, and the manifest that was already on disk is byte-identical afterwards.
The test also mutates the generator on purpose (drops "$" from its bad-character pattern) and
asserts that the same bad form then passes, so the checks above are proved able to go red.
"""
import io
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

# --- the cheap lexical layer
for b in BAD:
    ok, why = mkmanifest.valid_rel(b)
    check("valid_rel refuses %r" % b, not ok, why)
GOOD = {"scripts\\esm-helper.py": "scripts\\esm-helper.py",
        "app/index.html": "app\\index.html",
        "notes\\deep\\x.txt": "notes\\deep\\x.txt"}
for g, want in GOOD.items():
    ok, got = mkmanifest.valid_rel(g)
    check("valid_rel accepts %r" % g, ok and got == want, str(got))

# --- a real payload and a real manifest on disk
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
baseline = b""
if rc == 0:
    baseline = open(out, "rb").read()
    text = baseline.decode("utf-8")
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

# --- every bad form goes through build(), with the real manifest already there
for b in BAD:
    buf = io.StringIO()
    real = sys.stdout
    sys.stdout = buf
    try:
        rc2 = mkmanifest.build(payload, out, extra=[b])
    finally:
        sys.stdout = real
    said = buf.getvalue()
    check("build refuses %r" % b, rc2 != 0, "rc=%d" % rc2)
    saidlines = said.strip().splitlines()
    check("the refusal names %r" % b, (b.strip() and b in said) or (not b.strip() and "empty" in said),
          saidlines[-2] if len(saidlines) >= 2 else (saidlines[-1] if saidlines else "(no output)"))
    check("the manifest on disk is untouched after refusing %r" % b,
          baseline != b"" and open(out, "rb").read() == baseline)

# --- a junction inside the payload: refused, and its target is not touched
jdir = os.path.join(payload, "jlink")
target = os.path.join(work, "outside")
os.makedirs(target)
with open(os.path.join(target, "sentinel.txt"), "w", encoding="utf-8") as f:
    f.write("must not be deleted")
if os.name != "nt":
    print("SKIP the junction case here: it needs Windows. The runner is Windows and runs it.")
    made = None
else:
    made = subprocess.run(["cmd", "/c", "mklink", "/J", jdir, target],
                          capture_output=True, text=True)
if made is not None:
    check("could create a junction inside the payload", made.returncode == 0,
          (made.stdout + made.stderr).strip()[:120])
if made is not None and made.returncode == 0:
    rc3 = mkmanifest.build(payload, out)
    check("a payload with a junction is refused", rc3 != 0, "rc=%d" % rc3)
    check("the junction target was not touched",
          os.path.isfile(os.path.join(target, "sentinel.txt")))
    check("the manifest on disk is untouched after refusing the junction",
          baseline != b"" and open(out, "rb").read() == baseline)

# --- mutation check: the same bad form must pass once the generator loses its "$" rule,
#     which proves the assertions above are looking at something that can move
src = open(mkmanifest.__file__, encoding="utf-8").read()
mutated = src.replace(r'[\$"\r\n*?<>|]', r'["\r\n*?<>|]')
check("the mutation applied to the generator", mutated != src)
ns = {"__name__": "mutated_mkmanifest"}
exec(compile(mutated, "mutated_mkmanifest.py", "exec"), ns)
ok, why = ns["valid_rel"]("a$b.txt")
check("with $ removed from the generator's pattern, a$b.txt passes - so the guard is sensitive",
      ok is True, str(why))

if fails:
    print("\n%d of %d checks failed: %s" % (len(fails), total[0], ", ".join(fails[:8])))
else:
    print("\nall %d checks passed" % total[0])
sys.exit(1 if fails else 0)
