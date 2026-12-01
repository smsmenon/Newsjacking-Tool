"""The send marker must survive the round trip that actually happens in production.

On 1 Dec the marker was written by the runner, lost to a rejected push, then re-committed
by hand from Windows — which added a byte-order mark. An unparsed marker reads as "nothing
sent today", so a BOM alone would have sent the digest twice.
"""
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from is_todays_run import last_sent, should_run  # noqa: E402

CHI = ZoneInfo("America/Chicago")
TODAY = date(2026, 12, 1)
NOON = datetime(2026, 12, 1, 12, 0, tzinfo=CHI)

with tempfile.TemporaryDirectory() as tmp:
    m = Path(tmp) / "last_sent_date.txt"

    for label, raw in [
        ("plain", b"2026-12-01"),
        ("trailing newline", b"2026-12-01\n"),
        ("CRLF", b"2026-12-01\r\n"),
        ("UTF-8 BOM", b"\xef\xbb\xbf2026-12-01"),
        ("BOM + CRLF", b"\xef\xbb\xbf2026-12-01\r\n"),
    ]:
        m.write_bytes(raw)
        assert last_sent(m) == TODAY, f"{label}: parsed as {last_sent(m)!r}"
        go, _ = should_run(NOON, last_sent(m))
        assert not go, f"{label}: would have sent a duplicate"
    print("OK: marker parses as written by the runner, by Windows, and with a BOM")

    # An unreadable or missing marker must fail open — better a duplicate than silence.
    m.write_bytes(b"not a date")
    assert last_sent(m) is None
    go, _ = should_run(NOON, last_sent(m))
    assert go, "a corrupt marker must not block the digest"
    m.unlink()
    assert last_sent(m) is None
    go, _ = should_run(NOON, last_sent(m))
    assert go, "a missing marker must not block the digest"
    print("OK: a corrupt or missing marker fails open, it does not silence the digest")

# The real file in the repo must be parseable right now.
real = Path(__file__).resolve().parents[1] / "data" / "last_sent_date.txt"
if real.exists():
    assert last_sent(real) is not None, f"committed marker is unparseable: {real.read_bytes()!r}"
    print(f"OK: committed marker reads as {last_sent(real)}")
