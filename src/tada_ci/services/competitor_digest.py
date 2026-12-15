"""The weekly competitor digest — collection, email and send, end to end.

A separate tool from the newsjacking digest. It shares this repo, the scrapers and the
config, but nothing stateful: its own schedule (Tuesdays), its own email, its own send
marker and its own run log. Neither digest can block, trigger or silence the other.

Entries here are the fact and its sources. No POV, no "why it matters", no content angle —
those belong to the newsjacking digest, which exists to be posted about. This one is for
knowing what competitors did.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .competitor_watch import record_seen as record_competitors_seen, run_competitor_watch
from .discovery_emailer import format_month_day_year
from .newsjacking import _send_via_resend, _shell, record_settled
from .time_filter import COMPETITOR_WINDOW_HOURS

log = logging.getLogger(__name__)

EMPTY_LINE = "No major competitor updates this week."


def _trade_articles(root: Path, hours_window: int) -> list[dict]:
    """Trade-press articles to scan for competitor mentions.

    The newsjacking run used to hand these over for free, having already fetched them. This
    digest runs on its own day, so it pulls them itself — RSS only, no scoring and no model
    calls, which is a couple of minutes of network and nothing else. Dropping the route
    instead would lose competitor mentions in the trade press, which is where partnership
    and customer-win stories usually surface first.
    """
    from .rss_fetcher import fetch_rss_articles
    from .time_filter import filter_fresh_articles

    try:
        sources = json.loads((root / "config" / "sources.json").read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("competitor_digest: could not read sources.json (%s)", exc)
        return []

    articles: list[dict] = []
    for source in sources:
        if not source.get("rss_url"):
            continue
        try:
            for art in fetch_rss_articles(source, limit=25):
                articles.append({
                    "title": getattr(art, "title", "") or "",
                    "url": getattr(art, "url", "") or "",
                    "content": getattr(art, "content", "") or "",
                    "published_at": getattr(art, "published_at", "") or "",
                    "source": source.get("name", ""),
                })
        except Exception as exc:
            log.debug("competitor_digest: %s feed failed: %s", source.get("name"), exc)

    fresh = filter_fresh_articles(articles, hours_window)
    log.info("competitor_digest: scanned %d trade article(s), %d inside the window",
             len(articles), len(fresh))
    return fresh


def build_html(items: list[dict]) -> str:
    def block(item: dict, index: int) -> str:
        # The overlap mark is no longer shown. It fired on 12 of 15 items, so it read as an
        # alarm on nearly everything rather than as a signal. The verdict is still recorded
        # on each item and kept in the run log — only the email stops displaying it.
        date = (item.get("published_at") or "")[:10]
        meta = " · ".join(part for part in (item.get("competitor", ""), date) if part)
        urls = [u for u in (item.get("sources") or [item.get("url", "")]) if u]
        links = " &nbsp;·&nbsp; ".join(
            f'<a href="{u}" style="color:#475569;text-decoration:underline;">'
            f'{"Source" if len(urls) == 1 else f"Source {n}"}</a>'
            for n, u in enumerate(urls, start=1)
        )
        return f"""
        <div style="margin-bottom:20px;padding-bottom:20px;border-bottom:1px solid #e2e8f0;">
          <p style="margin:0 0 6px;font-size:15px;font-weight:600;color:#0f172a;line-height:1.4;">{index}. {item.get('what','')}</p>
          <p style="margin:0;font-size:12px;color:#94a3b8;">{meta} &nbsp;·&nbsp; {links}</p>
        </div>"""

    body = "".join(block(c, i) for i, c in enumerate(items, start=1)) \
        or f"<p style='font-size:13px;color:#94a3b8;'>{EMPTY_LINE}</p>"
    return _shell(eyebrow="Competitor Updates", heading="This Week's Competitor Moves",
                  body=body)


def run_competitor_digest(root: Path, to_email: str | list[str],
                          hours_window: int | None = None) -> dict[str, Any]:
    """Collect a week of competitor news, group it by story, and mail it.

    `to_email` may be one address or several; several go on one message rather than one
    message each, so replies keep the thread together.
    """
    from .run_log import write_competitor_log

    window = hours_window or COMPETITOR_WINDOW_HOURS

    seen_pending: list[str] = []
    verdicts: list[dict] = []
    try:
        items = run_competitor_watch(
            root,
            trade_articles=_trade_articles(root, window),
            hours_window=window,
            seen_sink=seen_pending,
            verdict_sink=verdicts,
        )
    except Exception as exc:
        log.error("competitor watch failed: %s", exc)
        items, seen_pending, verdicts = [], [], []

    subject = f"Competitor Updates - {format_month_day_year(datetime.now(timezone.utc))}"
    html = build_html(items)

    if not items:
        # A week with nothing worth reporting sends nothing, rather than a heading over an
        # apology. Silence here is the message.
        log.info("No competitor updates this week — no email sent.")
        send_result = {"success": False, "skipped": True, "reason": "nothing qualified"}
    else:
        send_result = _send_via_resend(subject, html, to_email,
                                       sender_name="Competitor Updates")

    write_competitor_log(root, subject=subject, send_result=send_result,
                         items=items, verdicts=verdicts, window_hours=window)

    # Settled once it has gone out, and also when the run completed and found nothing — a
    # later cron would only repeat the work. A dry run or a failed send leaves the day open.
    if send_result.get("success") or send_result.get("reason") == "nothing qualified":
        record_settled(root, "competitor")

    # Only remember candidates as seen once they have actually been mailed, or a failed send
    # consumes the week's competitor news: never sent, never offered again.
    if send_result.get("success"):
        record_competitors_seen(root, seen_pending)

    return {
        "subject": subject,
        "send_result": send_result,
        "items": items,
        "window_hours": window,
        "candidates_classified": len(verdicts),
    }
