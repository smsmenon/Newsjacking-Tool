"""
CLI entry point for the weekly "Competitor Updates" digest — Tuesdays, covering the previous
seven days. A separate tool from the newsjacking digest, sharing this repo and the scrapers
but no state of its own.

Usage: python -m tada_ci.run_competitor_digest
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from tada_ci.run_newsjacking import _load_dotenv, recipients

_ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    _load_dotenv(_ROOT)

    from tada_ci.services.competitor_digest import run_competitor_digest

    to = recipients("COMPETITOR_TO")
    logging.info("Recipients: %d address(es) on one message", len(to))

    result = run_competitor_digest(root=_ROOT, to_email=to)

    print(f"Subject: {result['subject']}")
    print(f"Send result: {result['send_result']}")
    print(f"Window: {result['window_hours']}h")
    print(f"Classified: {result['candidates_classified']} candidate(s) "
          f"-> {len(result['items'])} story/stories")

    # A dry run, and a week with nothing to report, both report success=False having sent
    # nothing. Neither is a failure — only a genuine send attempt that failed is.
    send = result["send_result"]
    return 0 if (send.get("success") or send.get("skipped")) else 1


if __name__ == "__main__":
    sys.exit(main())
