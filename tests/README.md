# How these checks are built

## The rule

**For each user-facing surface, at least one check must go through that surface, not the
helper API.**

Every suite here used to call the helper directly, with the token, and that is how the
extension's page-extraction path shipped a plain GET with no token: the helper refused it with
"not allowed" on every page, the panel said the page was unsupported, and four green jobs meant
nothing for the thing he actually uses. A check that talks to the helper proves the helper. It
says nothing about the surface that calls it.

| Surface | The check that goes through it |
| --- | --- |
| The extension's own requests (popup, floating button, page extraction) | `extget.py` in a real browser with the extension loaded, plus `exttoken.py` and the srcguard rule that every `HELPER` fetch in `background.js` goes through `helperGet`/`helperPost` |
| The window (index.html) | `ui.py`, `pageadd.py`, `picker.py` drive the real page |
| The batch window's folder | `extradirs.py` posts what the window posts, and `srcguard.py` checks the field names the window sends are the fields the route reads |
| The installer and uninstaller | `manifest_guard.py`, the uninstall step, `oldproof.py` on the old build |

A static check is the weaker form and is only used for shapes that must never come back even
when no test walks that path. Where a static check is used, it also feeds itself a file shaped
like the old defect and asserts it goes red, so it cannot pass by reading nothing.

## Conventions

- Each suite sets its own state, asserts, and puts the state back - including settings, the
  queue, and the folders it made. A suite that passes in one order and fails in another is
  leaking state, not finding a bug.
- A crash is not a red test. A failure has to be a named `FAIL` line that says which check
  failed and why.
- Anything that must prove "nothing is running" has to exclude its own PowerShell query
  (`-ne $PID`), or it can never pass.
- Suites the old build must fail are listed in the old-build job, and that job requires a
  named `FAIL` line, not just a non-zero exit.
