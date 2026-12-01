"""An empty day sends nothing, and settles the day so later crons do not repeat the work.

A digest of three empty headings asks to be opened and then wastes the opening.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

SRC = Path(__file__).resolve().parents[1] / "src" / "tada_ci" / "services" / "newsjacking.py"
text = SRC.read_text(encoding="utf-8")

# The guard exists and precedes the send.
guard = "if not website_articles and not groups and not competitor_items:"
assert guard in text, "no empty-digest guard"
assert text.index(guard) < text.index("_send_via_resend(subject, html, to_email)"), \
    "the guard must come before the send"
assert '"reason": "nothing qualified"' in text, "the skip must say why"

# An empty day settles, so the other crons that day do not re-run the whole pipeline.
settle = 'send_result.get("success") or send_result.get("reason") == "nothing qualified"'
assert settle in text, "an empty day must still settle the day"

# ...but it must NOT record anything as sent, or tomorrow would skip real items.
record = text.index("record_competitors_seen(root, competitor_seen_pending)")
gate = text.rindex('if send_result.get("success"):', 0, record)
assert "nothing qualified" not in text[gate:record], \
    "competitor URLs must only be recorded after a real send"
print("OK: empty digest is not sent, settles the day, and records nothing as sent")

# A dry run must leave the day open: its reason is different, so it does not settle.
from is_todays_run import should_run  # noqa: E402
from datetime import date, datetime  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

noon = datetime(2026, 12, 2, 12, 0, tzinfo=ZoneInfo("America/Chicago"))
go, _ = should_run(noon, already_sent=None)
assert go, "with nothing settled, a cron past send time must run"
go, _ = should_run(noon, already_sent=date(2026, 12, 2))
assert not go, "once settled, later crons must not repeat the day"
print("OK: an unsettled day runs, a settled day does not repeat")
