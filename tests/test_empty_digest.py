"""An empty edition sends nothing, and settles the day so later crons do not repeat it.

A digest of empty headings asks to be opened and then wastes the opening. This holds for
both tools: the newsjacking edition and the weekly competitor digest.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

SERVICES = Path(__file__).resolve().parents[1] / "src" / "tada_ci" / "services"

# --- Newsjacking: website + LinkedIn only, and no send when both are empty. ---
nj = (SERVICES / "newsjacking.py").read_text(encoding="utf-8")
guard = "if not website_articles and not groups:"
assert guard in nj, "no empty-digest guard in newsjacking"
assert nj.index(guard) < nj.index("_send_via_resend(subject, html, to_email)"), \
    "the guard must come before the send"
assert 'record_settled(root, "newsjacking")' in nj, "an empty edition must still settle"
assert "run_competitor_watch" not in nj, "competitor tracking must not run in newsjacking"
assert "Competitor Updates" not in nj, "the newsjacking email must not mention competitors"

# --- Competitor: its own guard, its own marker. ---
cd = (SERVICES / "competitor_digest.py").read_text(encoding="utf-8")
assert "if not items:" in cd, "no empty-digest guard in the competitor digest"
assert cd.index("if not items:") < cd.index("_send_via_resend(subject, html, to_email,"), \
    "the guard must come before the send"
assert 'record_settled(root, "competitor")' in cd, "an empty week must still settle"

# Neither may record anything as sent on a skipped send.
for name, text, recorder in [("newsjacking", nj, "record_sent_urls("),
                             ("competitor", cd, "record_competitors_seen(root, seen_pending)")]:
    at = text.index(recorder)
    gate = text.rindex('if send_result.get("success"):', 0, at)
    assert "nothing qualified" not in text[gate:at], \
        f"{name}: URLs must only be recorded after a real send"
print("OK: both digests skip an empty send, settle the day, and record nothing as sent")

# --- The competitor section is gone from the newsjacking email, and is self-contained. ---
from tada_ci.services.competitor_digest import build_html  # noqa: E402
from tada_ci.services.newsjacking import _build_html  # noqa: E402

news_html = _build_html([], [])
assert "Website Articles" in news_html and "LinkedIn Posts" in news_html
assert "Competitor" not in news_html, "competitor content leaked into the newsjacking email"

comp_html = build_html([{"competitor": "SAP", "what": "SAP did a thing.",
                         "published_at": "2026-12-08", "sources": ["https://a", "https://b"]}])
assert "Competitor Updates" in comp_html
assert "Source 1" in comp_html and "Source 2" in comp_html, "every source must be cited"
for banned in ("Why it matters", "Content angle", "TADA's POV"):
    assert banned not in comp_html, f"{banned!r} does not belong in the competitor digest"
print("OK: the two emails are self-contained, and the competitor one carries facts only")
