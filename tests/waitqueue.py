"""The waiting list: what starts on its own, how many at once, and what a press does.

Until 1.2.18 a download added without "Download now" sat in the list until someone selected
the row and pressed Resume, and video jobs were not part of any list at all. 1.2.19 makes the
waiting list a real queue with a fixed id, run by the same runner that starts named queues, so
one number in Settings covers both kinds of download.

This suite runs the runner itself with the engine and the extractor stubbed out, so it proves
the decisions and not the network:

a. the helper has a waiting list with a fixed id
b. one slot starts one item; the rest wait
c. raising the number starts the rest on the next pass, with no press
d. 0 turns the automatic start off
e. a row paused by hand is not started again by the runner
f. Start all starts what the list holds and does not change the number
g. an item added with no destination lands in the waiting list
h. the waiting list cannot be deleted or renamed
i. a video job is a member of the same list and counts against the same number

On a build without the waiting list, check a fails by name and the suite exits red.
"""
import importlib.util, os, shutil, sys, tempfile

D = os.environ["ESM_DIR"]
res = []


def rec(name, ok, note=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""), flush=True)


def done():
    bad = sum(1 for r in res if not r)
    print("\n%d passed, %d failed of %d" % (len(res) - bad, bad, len(res)), flush=True)
    sys.exit(1 if bad else 0)


tmp = tempfile.mkdtemp()
shutil.copytree(os.path.join(D, "scripts"), os.path.join(tmp, "scripts"))
spec = importlib.util.spec_from_file_location("esmh_wq", os.path.join(tmp, "scripts", "esm-helper.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

rec("a the helper has a waiting list with a fixed id",
    hasattr(m, "WAIT_QID") and hasattr(m, "ensure_wait_queue") and hasattr(m, "_wait_slots"),
    "WAIT_QID=%s" % getattr(m, "WAIT_QID", "missing"))
if not (hasattr(m, "WAIT_QID") and hasattr(m, "ensure_wait_queue")):
    done()

# the engine, the extractor and the disk are not part of this: states and starts are recorded
STATE = {}
STARTED = []


def fake_state(mm):
    return STATE.get(mm["id"], "ready")


def fake_start(mm):
    STARTED.append(mm["id"])
    STATE[mm["id"]] = "active"


m.member_state = fake_state
m.member_start = fake_start
m.member_pause = lambda mm: STATE.__setitem__(mm["id"], "ready")
m.save_queues = lambda: None
m.fire_action = lambda a: None


def fresh(slots="1", members=None, queues=None):
    STATE.clear()
    del STARTED[:]
    m.SETTINGS["waitSlots"] = slots
    m.QSTATE["queues"] = [dict(q) for q in (queues or [])]
    m.QSTATE["members"] = [dict(x) for x in (members or [])]
    m.QSTATE["pending"] = None


def mem(i, kind="aria", queue=None):
    return {"kind": kind, "id": "id%d" % i, "queue": queue or m.WAIT_QID}


# b. one slot, three items
fresh(slots="1", members=[mem(1), mem(2), mem(3)])
m.queue_step()
rec("b one slot starts one item and leaves the other two waiting",
    len(STARTED) == 1, "started %r" % (STARTED,))

# c. raise the number: the rest move on the next pass, no press
m.SETTINGS["waitSlots"] = "3"
m.queue_step()
rec("c raising the number starts the rest by itself",
    len(STARTED) == 3 and len(set(STARTED)) == 3, "started %r" % (STARTED,))

# d. 0 turns it off
fresh(slots="0", members=[mem(1), mem(2)])
m.queue_step()
rec("d 0 turns the automatic start off", not STARTED, "started %r" % (STARTED,))

# e. a row paused by hand is held, and the runner leaves it alone
fresh(slots="3", members=[mem(1), mem(2)])
held = m._member_hold("aria", "id1", True)
m.queue_step()
rec("e a row paused by hand is not started again",
    held and STARTED == ["id2"], "held=%s started %r" % (held, STARTED))
m._member_hold("aria", "id1", False)
m.queue_step()
rec("e2 clearing the hold lets the runner start it again", "id1" in STARTED, "started %r" % (STARTED,))

# f. Start all
fresh(slots="1", members=[mem(1), mem(2), mem(3)])
for i in (1, 2, 3):
    m._member_hold("aria", "id%d" % i, True)
j = m.queue_api("startall", {})
rec("f Start all starts everything the list holds",
    bool(j.get("ok")) and j.get("started") == 3 and len(set(STARTED)) == 3,
    "reply %r started %r" % (j, STARTED))
rec("f2 Start all does not change the number in Settings", m.SETTINGS.get("waitSlots") == "1",
    "waitSlots=%r" % (m.SETTINGS.get("waitSlots"),))

# g. no destination named: the waiting list
fresh(slots="1")
m.queue_api("add", {"kind": "aria", "item": "gid-a"})
m.queue_api("add", {"kind": "yt", "item": "job-1"})
qids = {(x["kind"], x["id"]): x["queue"] for x in m.QSTATE["members"]}
rec("g an item added with no destination lands in the waiting list",
    qids.get(("aria", "gid-a")) == m.WAIT_QID and qids.get(("yt", "job-1")) == m.WAIT_QID,
    "members %r" % (qids,))

# h. built in
fresh(slots="1")
d1 = m.queue_api("delete", {"id": m.WAIT_QID})
d2 = m.queue_api("save", {"id": m.WAIT_QID, "name": "mine", "concurrent": 5})
rec("h the waiting list cannot be deleted or renamed",
    d1.get("ok") is False and d2.get("ok") is False, "delete %r save %r" % (d1, d2))

# i. one number covers a file and a video job
fresh(slots="1", members=[mem(1, "aria"), mem(2, "yt")])
m.queue_step()
first = list(STARTED)
rec("i a video job is a member of the same list and waits behind the same number",
    len(first) == 1, "started %r" % (first,))
m.SETTINGS["waitSlots"] = "2"
m.queue_step()
rec("i2 the second slot starts the other kind", len(STARTED) == 2, "started %r" % (STARTED,))

done()
