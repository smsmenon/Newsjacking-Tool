"""The guard must read the marker from the remote, not only from its checkout.

3 Dec: a manual run and a late scheduled run overlapped. The scheduled run checked the
repository out before the manual one pushed its marker, so it saw "nothing sent today", ran
the whole pipeline, and mailed a second digest repeating three of the four items.
"""
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import is_todays_run as g  # noqa: E402

CHI = ZoneInfo("America/Chicago")
TODAY = date(2026, 12, 3)
NOON = datetime(2026, 12, 3, 12, tzinfo=CHI)


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


with tempfile.TemporaryDirectory() as tmp:
    remote, local = Path(tmp) / "remote.git", Path(tmp) / "local"
    run("git", "init", "--bare", "-b", "main", str(remote), cwd=tmp)
    run("git", "clone", str(remote), str(local), cwd=tmp)
    run("git", "config", "user.email", "t@example.com", cwd=local)
    run("git", "config", "user.name", "t", cwd=local)
    (local / "data").mkdir()
    (local / "data" / ".keep").write_text("", encoding="utf-8")
    run("git", "add", "-A", cwd=local)
    run("git", "commit", "-m", "init", cwd=local)
    run("git", "push", "-u", "origin", "main", cwd=local)

    # A second clone stands for the run that checked out before the first one pushed.
    stale = Path(tmp) / "stale"
    run("git", "clone", str(remote), str(stale), cwd=tmp)

    # The first run finishes: marker written and pushed.
    name = g.DIGESTS["newsjacking"][0]
    (local / "data" / name).write_text(TODAY.isoformat(), encoding="utf-8")
    run("git", "add", "-A", cwd=local)
    run("git", "commit", "-m", "settled", cwd=local)
    run("git", "push", cwd=local)

    # The stale checkout has no marker on disk...
    g.DATA = stale / "data"
    assert g._from_checkout(g.marker_path("newsjacking")) is None, "checkout should be stale"

    # ...but asking the remote finds it, which is what stops the second digest.
    assert g._from_origin("newsjacking") == TODAY, "origin should have today's marker"
    assert g.last_settled("newsjacking") == TODAY, "the freshest evidence must win"

    go, why = g.should_run("newsjacking", NOON, g.last_settled("newsjacking"))
    assert not go, f"a stale checkout must not send a second digest: {why}"
    print("OK: a run whose checkout predates the push still sees the marker and skips")

    # The checkout wins when it is the later of the two (remote behind, e.g. push pending).
    (stale / "data").mkdir(exist_ok=True)
    (stale / "data" / name).write_text(date(2026, 12, 4).isoformat(), encoding="utf-8")
    assert g.last_settled("newsjacking") == date(2026, 12, 4), "later of the two must win"
    print("OK: whichever source is further ahead decides")

# No git, no remote, nothing to fetch: fall back rather than crash the run.
g.DATA = Path(tempfile.mkdtemp()) / "data"
assert g._from_origin("newsjacking") is None
assert g.last_settled("newsjacking") is None
go, _ = g.should_run("newsjacking", NOON, None)
assert go, "an unreachable remote must not silence the digest"
print("OK: an unreachable remote falls back instead of failing the run")
