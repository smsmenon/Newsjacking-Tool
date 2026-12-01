"""Each digest's marker must survive the round trip that actually happens in production.

On 1 Dec the marker was written by the runner, lost to a rejected push, then re-committed by
hand from Windows — which added a byte-order mark. An unparsed marker reads as "not done
today", so a BOM alone would have sent the digest twice.
"""
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from is_todays_run import DIGESTS, last_settled, marker_path, should_run  # noqa: E402

CHI = ZoneInfo("America/Chicago")

with tempfile.TemporaryDirectory() as tmp:
    m = Path(tmp) / "marker.txt"
    for label, raw in [
        ("plain", b"2026-12-03"),
        ("trailing newline", b"2026-12-03\n"),
        ("CRLF", b"2026-12-03\r\n"),
        ("UTF-8 BOM", b"\xef\xbb\xbf2026-12-03"),
        ("BOM + CRLF", b"\xef\xbb\xbf2026-12-03\r\n"),
    ]:
        m.write_bytes(raw)
        got = last_settled("newsjacking", m)
        assert got == date(2026, 12, 3), f"{label}: parsed as {got!r}"
        # 3 Dec 2026 is a Thursday, a newsjacking day.
        go, _ = should_run("newsjacking", datetime(2026, 12, 3, 12, tzinfo=CHI), got)
        assert not go, f"{label}: would have repeated the day"
    print("OK: marker parses as written by the runner, by Windows, and with a BOM")

    # Unreadable or missing must fail open — better a repeat than silence.
    for label, raw in [("corrupt", b"not a date"), ("empty", b"")]:
        m.write_bytes(raw)
        assert last_settled("newsjacking", m) is None, label
        go, _ = should_run("newsjacking", datetime(2026, 12, 3, 12, tzinfo=CHI), None)
        assert go, f"a {label} marker must not block the digest"
    m.unlink()
    assert last_settled("newsjacking", m) is None
    print("OK: a corrupt or missing marker fails open, it does not silence the digest")

# Each digest has its own file, and whatever is committed must parse.
paths = {d: marker_path(d) for d in DIGESTS}
assert len(set(paths.values())) == len(paths), f"markers collide: {paths}"
for digest, path in paths.items():
    if path.exists():
        assert last_settled(digest) is not None, \
            f"committed {digest} marker is unparseable: {path.read_bytes()!r}"
        print(f"OK: committed {digest} marker reads as {last_settled(digest)}")
    else:
        print(f"OK: {digest} has no marker yet — its first run will proceed")
