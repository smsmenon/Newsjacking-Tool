"""Is the cron that fired the one that means 08:00 America/Chicago today?

Two crons fire each weekday — 13:00 and 14:00 UTC — because GitHub cron is UTC-only and
has no daylight saving. Exactly one of them is 08:00 in Chicago on any given date.

The obvious check, "is it 08:00 in Chicago right now?", is wrong: GitHub's scheduler lags.
On 30 Nov 2026 the 13:00 cron started at 14:27 UTC, which is 08:27 in Chicago, so an hour
check saw "08" for both crons and the digest went out twice. Deciding from *which* cron
fired is immune to any amount of lag.

Exit 0 to run, 1 to skip.
"""
from __future__ import annotations

import sys
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

CHICAGO = ZoneInfo("America/Chicago")

# Both crons sit at 13 past rather than on the hour. GitHub's shared scheduler is busiest at
# :00, when everyone's hourly jobs queue at once; on 30 Nov that cost 87 minutes. An odd
# minute is not a guarantee — the scheduler is best-effort either way — but it misses the
# worst of the crush. Must match the cron minute in .github/workflows/newsjacking.yml.
RUN_MINUTE = 13


def wanted_utc_hour(on: datetime | None = None) -> int:
    """The UTC hour holding 08:13 Chicago on that date — 14 on CST, 13 on CDT."""
    today = (on or datetime.now(CHICAGO)).date()
    target = datetime.combine(today, time(8, RUN_MINUTE), tzinfo=CHICAGO)
    return target.astimezone(timezone.utc).hour


def should_run(fired_cron: str, on: datetime | None = None) -> bool:
    return fired_cron.strip() == f"{RUN_MINUTE} {wanted_utc_hour(on)} * * 1-5"


if __name__ == "__main__":
    fired = sys.argv[1] if len(sys.argv) > 1 else ""
    want = wanted_utc_hour()
    if should_run(fired):
        print(f"Cron '{fired}' is today's 08:00 Chicago run. Proceeding.")
        sys.exit(0)
    print(f"Cron '{fired}' fired, but 08:00 Chicago today is {want:02d}:00 UTC. Skipping.")
    sys.exit(1)
