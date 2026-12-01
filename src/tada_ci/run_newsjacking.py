"""
CLI entry point for the "Newsjacking Articles" digest — website articles and LinkedIn posts,
Mondays and Thursdays. Competitor news is a separate tool: tada_ci.run_competitor_digest.

Meant to be invoked by a scheduler (GitHub Actions), not by a live Claude session — loads
.env itself so it runs standalone.

Usage: python -m tada_ci.run_newsjacking
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(root: Path) -> None:
    env_path = root / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key:
            import os
            os.environ.setdefault(key, value)


def recipients() -> list[str]:
    """Who the digest goes to, from NEWSJACKING_TO — comma or semicolon separated.

    Kept out of the source because this repository is public: a colleague's address
    committed here is published permanently, and git history cannot be unpublished. The
    fallback is the one address that is already in the history, so a missing secret narrows
    the distribution rather than breaking the send.
    """
    import os
    raw = os.environ.get("NEWSJACKING_TO", "").replace(";", ",")
    people = [p.strip() for p in raw.split(",") if p.strip()]
    if not people:
        logging.warning("NEWSJACKING_TO is not set — sending to the default recipient only.")
        return ["sidelle.menon@tadanow.com"]
    return people


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    _load_dotenv(_ROOT)

    from tada_ci.services.newsjacking import run_newsjacking

    to = recipients()
    logging.info("Recipients: %d address(es) on one message", len(to))

    # No explicit window: 96h on Monday (back to Thursday's edition), 72h on Thursday.
    result = run_newsjacking(root=_ROOT, to_email=to)

    print(f"Subject: {result['subject']}")
    print(f"Send result: {result['send_result']}")
    print(f"Website: {result['website_usage_stats']}")
    print(f"LinkedIn: {result['linkedin_summary']}")

    # A dry run (SEND_EMAIL=false) reports success=False because nothing was sent. That is
    # the requested outcome, not a failure — only a genuine send attempt that failed is.
    send = result["send_result"]
    return 0 if (send.get("success") or send.get("skipped")) else 1


if __name__ == "__main__":
    sys.exit(main())
