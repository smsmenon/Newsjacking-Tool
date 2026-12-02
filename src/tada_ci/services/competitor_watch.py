"""
Daily competitor tracking: what the nine tracked companies did in the last 24 hours that
could affect a sales conversation, TADA's positioning, or a content opportunity.

Three collection routes, none of which need a paid search API:
  1. Each competitor's own channel — RSS, WordPress REST, or their newsroom page.
  2. Press-release wires, filtered for competitor names. Launches, funding and partnerships
     almost always cross a wire.
  3. The trade articles the discovery pipeline already fetched, scanned for mentions. Free:
     those are in memory by the time this runs.

The gap this leaves is deliberate and worth stating: a competitor mention on a site nobody
listed is invisible here. Closing it needs open-web search, which Google now gates behind
billing — see the conversation around brave_search.py for the options.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Broad business/tech wires. Competitor names are filtered out of these afterwards, so a
# noisy feed costs nothing but a string match.
WIRE_FEEDS = {
    "PR Newswire": "https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss",
    "Business Wire": "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeEFpRXg==",
    "GlobeNewswire": "https://www.globenewswire.com/RssFeed/subjectcode/22-Technology/feedTitle/GlobeNewswire%20-%20Technology",
}

# One competitor publishing five things shouldn't crowd out the other eight. SAP and
# Palantir are the likely offenders given how much they announce.
# No cap on competitor items: ten genuinely different moves in a day should all be reported.
# Repetition is handled by grouping the same story into one entry, not by truncating.

# Google News RSS pacing. Unauthenticated and free, so politeness is the only rate control
# available — and the only thing standing between a run and a wall of 429s.
_NEWS_MIN_GAP_SECONDS = 3.0
_NEWS_BACKOFF_SECONDS = 20.0
_last_news_call_at = 0.0

EMPTY_SECTION_LINE = "No major competitor updates today."


def load_competitors(root: Path) -> list[dict]:
    path = Path(root) / "config" / "competitors.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _seen_path(root: Path) -> Path:
    return Path(root) / "data" / "competitor_seen.json"


def load_seen(root: Path) -> dict:
    """URL -> when we first saw it.

    Newsroom pages carry no publish date, and most competitor posts have no parseable date
    in the body either, so "is this from the last 24 hours?" cannot be answered from the
    page. What can be answered is "did this exist last time we looked" — which is the same
    question for our purposes, and is how a newsroom's own RSS reader would decide.
    """
    try:
        path = _seen_path(root)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception as exc:
        log.debug("competitor_watch: could not read seen cache: %s", exc)
        return {}


def record_seen(root: Path, urls: list[str]) -> None:
    from datetime import datetime, timezone

    urls = [u for u in urls if u]
    if not urls:
        return
    try:
        now = datetime.now(timezone.utc).isoformat()
        merged = load_seen(root)
        for url in urls:
            merged.setdefault(url, now)
        path = _seen_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(merged, indent=2, sort_keys=True), encoding="utf-8")
    except Exception as exc:
        log.debug("competitor_watch: could not write seen cache: %s", exc)


def _name_matches(text: str, competitor: dict) -> bool:
    """Whether a piece of text is about this competitor.

    Deliberately strict for the ambiguous ones: "Lyric" alone matches song-lyric sites and
    "Blue Yonder" matches aviation and video-game content, so those require a supply-chain
    word nearby rather than the bare name.
    """
    low = text.lower()
    name = competitor["name"].lower()
    if name not in low:
        return False
    if competitor["name"] in ("Lyric", "Blue Yonder", "Pelico"):
        context = ("supply chain", "manufactur", "procure", "logistic", "planning",
                   "inventory", "chainbrain", "decision intelligence")
        return any(word in low for word in context)
    return True


def _google_news(term: str, hours_window: int) -> list[tuple[str, str, str]]:
    """Open-web news search for one term, as (title, url, published).

    Google News RSS needs no key, no billing and no account, which the Custom Search JSON
    API now does. It is the only free route that reaches past a fixed list of sites —
    without it, anything a competitor does that is covered somewhere we do not track is
    invisible. Returns [] on any failure; this route is a bonus, never load-bearing.
    """
    import re
    import urllib.parse

    window = "1d" if hours_window <= 24 else f"{max(1, hours_window // 24)}d"
    query = urllib.parse.urlencode({
        "q": f"{term} when:{window}",
        "hl": "en-US", "gl": "US", "ceid": "US:en",
    })
    url = f"https://news.google.com/rss/search?{query}"

    # Google rate-limits this endpoint: firing ~15 queries back to back drew 429s on two of
    # seven. Space them out, and retry once after a longer wait rather than losing the term.
    global _last_news_call_at
    import time

    try:
        from scrapling.fetchers import Fetcher

        body = ""
        for attempt in range(2):
            wait = _NEWS_MIN_GAP_SECONDS - (time.monotonic() - _last_news_call_at)
            if wait > 0:
                time.sleep(wait)
            _last_news_call_at = time.monotonic()

            page = Fetcher.get(url, timeout=25)
            status = getattr(page, "status", 0)
            if status == 200:
                body = str(page.html_content or "")
                break
            if status == 429 and attempt == 0:
                log.debug("competitor_watch: google news 429 for %r — backing off", term)
                time.sleep(_NEWS_BACKOFF_SECONDS)
                continue
            return []
        if not body:
            return []
    except Exception as exc:
        log.debug("competitor_watch: google news failed for %r: %s", term, exc)
        return []

    results: list[tuple[str, str, str]] = []
    for block in re.findall(r"<item>(.*?)</item>", body, re.S | re.I)[:10]:
        title = re.search(r"<title>(.*?)</title>", block, re.S | re.I)
        # <link> is a void element in HTML, so the parser drops its closing tag and the URL
        # simply runs up to the next tag. <pubDate> comes back lowercased for the same
        # reason — both patterns have to tolerate what an HTML parser does to RSS.
        link = re.search(r"<link\s*/?>([^<]+)", block, re.I)
        date = re.search(r"<pubdate>(.*?)</pubdate>", block, re.S | re.I)
        if not title or not link:
            continue
        clean = re.sub(r"<[^>]+>", "", title.group(1)).strip()
        results.append((clean, link.group(1).strip(), date.group(1).strip() if date else ""))
    return results


def collect_candidates(root: Path, trade_articles: list[dict] | None = None,
                       hours_window: int = 24) -> list[dict]:
    """Everything plausibly about a tracked competitor, before any LLM judgement."""
    from .article_scraper import fetch_article_content
    from .rss_fetcher import fetch_rss_articles, fetch_wp_rest_articles
    from .site_scraper import scrape_listing_page
    from .time_filter import is_article_fresh

    competitors = load_competitors(root)
    candidates: list[dict] = []

    def add(competitor: dict, title: str, url: str, published: str, body: str, origin: str) -> None:
        if not title or not url:
            return
        candidates.append({
            "competitor": competitor["name"],
            "title": title,
            "url": url,
            "published_at": published,
            "content": body,
            "origin": origin,
        })

    # 1. The competitor's own channel.
    for competitor in competitors:
        source = {
            "name": competitor["name"],
            "category": "Competitor",
            "url": competitor.get("newsroom", ""),
            "rss_url": competitor.get("rss_url", ""),
            "wp_json_url": competitor.get("wp_json_url", ""),
            "article_url_pattern": competitor.get("article_url_pattern", ""),
        }
        try:
            if source["rss_url"]:
                found = fetch_rss_articles(source, limit=15)
            elif source["wp_json_url"]:
                found = fetch_wp_rest_articles(source, limit=15)
            elif source["url"]:
                found = scrape_listing_page(source, limit=10)
            else:
                found = []
        except Exception as exc:
            log.warning("competitor_watch: %s own-channel fetch failed: %s", competitor["name"], exc)
            found = []

        for article in found:
            published = getattr(article, "publication_date", "") or ""
            # Scraped newsrooms carry no date; keep them and let the classifier see the body.
            if published and not is_article_fresh(published, hours_window):
                continue
            add(competitor, getattr(article, "title", ""), getattr(article, "url", ""),
                published, getattr(article, "full_text", "") or "", "own channel")

    # 2. Press wires, filtered by name.
    for wire_name, feed_url in WIRE_FEEDS.items():
        try:
            releases = fetch_rss_articles(
                {"name": wire_name, "category": "Wire", "rss_url": feed_url}, limit=50
            )
        except Exception as exc:
            log.warning("competitor_watch: wire %s failed: %s", wire_name, exc)
            continue
        for release in releases:
            published = getattr(release, "publication_date", "") or ""
            if published and not is_article_fresh(published, hours_window):
                continue
            blob = f"{getattr(release, 'title', '')} {getattr(release, 'full_text', '')}"
            for competitor in competitors:
                if _name_matches(blob, competitor):
                    add(competitor, getattr(release, "title", ""), getattr(release, "url", ""),
                        published, getattr(release, "full_text", "") or "", wire_name)
                    break

    # 3. Open-web news search. This is the "anywhere on the internet" route: Google News
    # indexes far beyond our source list, and it surfaced a Kinaxis CEO interview in the
    # Indian press and a FourKites product story on a site we do not track — neither of
    # which appears on the companies' own newsrooms.
    for competitor in competitors:
        for term in competitor.get("search_terms") or [competitor["name"]]:
            for title, link, published in _google_news(term, hours_window):
                if not _name_matches(title, competitor):
                    continue
                add(competitor, title, link, published, "", "Google News")

    # 4. Trade articles the discovery pipeline already pulled — free to reuse.
    for article in trade_articles or []:
        blob = f"{article.get('title', '')} {article.get('content', '')[:2000]}"
        for competitor in competitors:
            if _name_matches(blob, competitor):
                add(competitor, article.get("title", ""), article.get("url", ""),
                    article.get("published_at", ""), article.get("content", ""),
                    article.get("source", "trade press"))
                break

    # Dedupe by URL, preferring whichever copy already carries body text.
    best: dict[str, dict] = {}
    for item in candidates:
        existing = best.get(item["url"])
        if not existing or len(item["content"]) > len(existing["content"]):
            best[item["url"]] = item
    deduped = list(best.values())

    # Fill in missing bodies so the classifier judges the story, not the headline.
    for item in deduped:
        if len(item["content"]) < 300 and item["url"]:
            try:
                fetched = fetch_article_content(item["url"])
                if fetched:
                    item["content"] = fetched
            except Exception as exc:
                log.debug("competitor_watch: body fetch failed for %s: %s", item["url"], exc)

    # Newsroom pages give no publish date, so those items skipped the freshness check above
    # and a months-old blog post would read as today's news. Now that the body is here, read
    # the real date out of it and drop anything genuinely stale.
    from .article_scraper import extract_published_date

    fresh: list[dict] = []
    for item in deduped:
        if item.get("published_at"):
            fresh.append(item)
            continue
        real_date = extract_published_date(item.get("content", ""))
        if real_date is None:
            # Undated and unparseable — the seen-cache decides this one instead.
            item["date_unknown"] = True
            fresh.append(item)
            continue
        item["published_at"] = real_date
        if is_article_fresh(real_date, hours_window):
            fresh.append(item)
        else:
            log.info("competitor_watch: dropping stale %s item (%s): %s",
                     item["competitor"], real_date[:10], item.get("title", "")[:60])

    log.info("competitor_watch: %d candidate(s) across %d competitor(s)",
             len(fresh), len({i["competitor"] for i in fresh}))
    return fresh


def classify(item: dict, competitor: dict, reference_docs: str) -> dict:
    """Decide whether an item belongs in the digest, and write its three lines."""
    from .contrarian_pipeline import _claude

    keep_rules = competitor.get("keep_even_if_off_topic") or []
    keep_block = "\n".join(f"- {rule}" for rule in keep_rules)
    scope = competitor.get("scope") or "No special scoping — ordinary competitor coverage."

    prompt = f"""You are screening competitor news for TADA, a supply chain intelligence platform.

TADA REFERENCE MATERIAL (for judging overlap with TADA's own claims):
{reference_docs[:12000]}

COMPETITOR: {competitor['name']}
SCOPE FOR THIS COMPETITOR: {scope}
{"ALWAYS KEEP THESE, even though they look out of scope:" + chr(10) + keep_block if keep_block else ""}

CANDIDATE ITEM
Title: {item.get('title', '')}
Source: {item.get('origin', '')}
Published: {item.get('published_at', '') or 'date not stated'}
Body: {(item.get('content') or '')[:2500]}

This section reports what competitors DID. It is not the newsjacking digest: entries carry
no POV, no "why it matters" and no content angle, so an item needs none of those to qualify.
Do not ask whether there is something to argue with or a post to be written — if it is one
of the events below and this competitor is its subject, keep it, even when it is a plain
status note with no debatable claim. ANGLE may be NONE and the item still belongs.

INCLUDE only if it is one of:
- a product launch or major new capability
- a customer win where the customer is in a physical supply chain: industrial or discrete
  manufacturing, process manufacturing, CPG, automotive, pharma, electronics, distribution,
  wholesale, or a dealer network. A named deployment at a bank, insurer, hospital, retailer's
  head office, energy producer or public body is NOT one — SAP and Oracle land those weekly
  and they say nothing about the ground TADA competes on.
- a partnership with an ERP or cloud platform (SAP, Oracle, Microsoft, AWS, Snowflake...),
  or joining an industry alliance, consortium or standards body
- funding, an acquisition, or layoffs
- a Gartner, Forrester or IDC placement, or a major award
- a C-suite or head-of-product change
- a stated position on ground TADA competes on: autonomous execution, autonomous or agentic
  planning and procurement, AI agents making operational decisions, systems of action versus
  systems of record, or execution versus visibility. This counts even when the piece is a
  vendor's own vision, interview or trade-press byline rather than a product announcement —
  what the competitor SAYS it is building towards is the signal. "SAP's Vision for the
  Future of Autonomous Procurement" is exactly this and must be kept. Generic best-practice
  or how-to content that takes no position is not.
- a security incident at the competitor itself: a breach, intrusion, source-code or token
  compromise, ransomware, a customer-data exposure, or a critical vulnerability in their
  product. Keep these whatever product line they touch — a planning vendor's own breach is
  a supply-chain-software risk story, and buyers raise it in deals. Routine patch notes and
  generic advisories that merely mention them are not incidents.
- anything named in this competitor's ALWAYS KEEP list

SKIP everything else, including: share price moves, analyst price targets, stock forecasts
and quote pages; job postings; webinars and event attendance; listicles and passing
mentions; and corporate culture or CSR posts.

Skip anything where this competitor is not the subject. A third party announcing its own
product, programme or service "for" the competitor's platform is that third party's news,
not the competitor's — the competitor is only the platform it attaches to.

If the item is a partnership between this competitor and SAP, Oracle or another platform,
attribute it to this competitor — do not treat the platform as the subject.

Answer with ONLY these labelled lines, REASON first:
REASON: [always present, whichever way you decide. Keeping: why it matters for TADA.
         Skipping: which rule it failed, e.g. "analyst price target" or "customer is an
         energy producer, not a physical supply chain".]
INCLUDE: [true/false]
CATEGORY: [launch | customer | partnership | funding | analyst | people | positioning | security | other]
WHAT: [one sentence, paraphrased, no copied article text]
ANGLE: [one line content angle, or NONE if there is no real one]
OVERLAP: [true/false — true if they claim something TADA also claims]"""

    try:
        raw = _claude(prompt, max_tokens=400)
    except Exception as exc:
        log.debug("competitor_watch classify failed: %s", exc)
        return {"include": False, "why": f"not classified: {exc}"}

    parsed: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            parsed[key.strip().upper()] = value.strip()

    if parsed.get("INCLUDE", "").lower() != "true":
        # Carry the reason out even though nothing is published. It never reaches an email —
        # it goes to the run log, so "why wasn't X in the digest?" has an answer afterwards
        # instead of being re-derived by re-running classification.
        return {"include": False,
                "why": parsed.get("REASON") or parsed.get("WHY") or "no reason given"}

    angle = parsed.get("ANGLE", "")
    return {
        "include": True,
        "competitor": item["competitor"],
        "url": item["url"],
        "published_at": item.get("published_at", ""),
        "category": parsed.get("CATEGORY", "other"),
        "what": parsed.get("WHAT", ""),
        "why": parsed.get("REASON") or parsed.get("WHY", ""),
        "angle": "" if angle.upper() in ("NONE", "") else angle,
        "overlap": parsed.get("OVERLAP", "").lower() == "true",
    }


def run_competitor_watch(root: Path, trade_articles: list[dict] | None = None,
                         hours_window: int = 24,
                         seen_sink: list[str] | None = None,
                         verdict_sink: list[dict] | None = None) -> list[dict]:
    """Collect, classify, cap. Returns the items for the digest's competitor section.

    Pass `seen_sink` to defer recording: the candidate URLs are appended to it instead of
    written to the seen-cache, so the caller can record them only once the digest has
    actually gone out. Recording them here regardless meant a dry run — or a send that
    failed — silently consumed that day's competitor news: never mailed, but never offered
    again either.
    """
    from .contrarian_pipeline import _load_reference_docs

    competitors = {c["name"]: c for c in load_competitors(root)}
    reference_docs = _load_reference_docs(root)

    candidates = collect_candidates(root, trade_articles, hours_window)
    seen = load_seen(root)
    candidate_urls = [c["url"] for c in candidates]
    if seen_sink is None:
        record_seen(root, candidate_urls)
    else:
        seen_sink.extend(candidate_urls)

    if not seen:
        # Nothing is reported on a first run, so nothing is lost by recording the baseline
        # even when the caller is deferring. Without this the next run is a first run again.
        record_seen(root, candidate_urls)
        # First run: every newsroom's back catalogue looks new. Record it as the baseline
        # and report nothing, rather than mailing months of history as today's news.
        log.info("competitor_watch: first run — recorded %d URL(s) as baseline, reporting none",
                 len(candidates))
        return []

    # An item we have already seen is not news, whatever its page says about dates.
    new_items = [c for c in candidates if c["url"] not in seen]
    if len(new_items) != len(candidates):
        log.info("competitor_watch: %d of %d candidate(s) are new since the last run",
                 len(new_items), len(candidates))

    kept: list[dict] = []
    for item in new_items:
        competitor = competitors.get(item["competitor"])
        if not competitor:
            continue
        verdict = classify(item, competitor, reference_docs)
        if verdict_sink is not None:
            # Record every verdict, not just the keepers. With only the keepers logged, a
            # digest with no competitor section is indistinguishable from one where nothing
            # was collected — the verdicts had to be reproduced by re-running classification.
            verdict_sink.append({
                "competitor": item.get("competitor"),
                "title": item.get("title"),
                "url": item.get("url"),
                "include": bool(verdict.get("include")),
                "category": verdict.get("category", ""),
                "why": verdict.get("why", ""),
            })
        if verdict.get("include"):
            kept.append(verdict)

    # One entry per story, however many outlets covered it. There is no cap: a day with ten
    # genuinely different competitor moves should report ten. The old per-competitor cap of
    # two counted articles rather than stories, so a story carried by two outlets filled both
    # slots and pushed a real second story out of the digest entirely.
    final = group_by_story(kept)
    final.sort(key=lambda i: (not i["overlap"], i["competitor"]))
    log.info("competitor_watch: %d item(s) kept -> %d distinct story/stories",
             len(kept), len(final))
    return final


def _claude_grouper(prompt: str, max_tokens: int) -> str:
    from .contrarian_pipeline import _claude
    return _claude(prompt, max_tokens=max_tokens)


def group_by_story(items: list[dict]) -> list[dict]:
    """Merge items reporting the same event into one, keeping every source.

    Two outlets covering one announcement is not two pieces of news. Each returned item keeps
    the fullest description and gains a `sources` list of every URL that carried it.
    """
    for item in items:
        item.setdefault("sources", [item.get("url", "")])
    if len(items) < 2:
        return items

    listing = "\n\n".join(
        f"[{i}] {it.get('competitor', '')}: {it.get('what', '')[:300]}"
        for i, it in enumerate(items)
    )
    prompt = f"""Group these competitor news items by the EVENT they report. Two items belong
together only if they describe the same underlying announcement, incident or deal — the same
event covered by different outlets, or reported twice with different wording.

Different events about the same company stay in SEPARATE groups. A funding round and a
product launch at one company are two events, not one.

{listing}

Return one line per group, nothing else:
GROUP: <comma-separated indices> | <one factual sentence describing the event, max 25 words>

Every index must appear exactly once. An item sharing no event with the others forms its own
group."""

    try:
        raw = _claude_grouper(prompt, max_tokens=700)
    except Exception as exc:
        log.warning("group_by_story failed (%s) — reporting every item separately", exc)
        return items

    grouped: list[dict] = []
    claimed: set[int] = set()
    for line in raw.splitlines():
        if "GROUP:" not in line:
            continue
        index_part, _, label = line.split("GROUP:", 1)[1].partition("|")
        members = []
        for token in index_part.replace("[", " ").replace("]", " ").split(","):
            token = token.strip()
            if token.isdigit() and 0 <= int(token) < len(items) and int(token) not in claimed:
                claimed.add(int(token))
                members.append(int(token))
        if not members:
            continue
        # Keep the fullest write-up; a one-line wire note should not beat a fuller report.
        lead = max((items[i] for i in members), key=lambda it: len(it.get("what") or ""))
        merged = dict(lead)
        if label.strip() and len(members) > 1:
            merged["what"] = label.strip()
        merged["sources"] = [items[i].get("url", "") for i in members if items[i].get("url")]
        merged["overlap"] = any(items[i].get("overlap") for i in members)
        grouped.append(merged)

    # Anything the model dropped still has to reach the digest.
    grouped.extend(items[i] for i in range(len(items)) if i not in claimed)
    return grouped
