"""Should this scheduled run produce its digest today?

Usage: python scripts/is_todays_run.py <newsjacking|competitor>
Exit 0 to run, 1 to skip.

Each digest has its own cadence and its own marker, so neither can block or trigger the
other. Several crons fire for each, because GitHub's scheduler both lags badly and sometimes
drops a run outright, and neither failure may silence a digest.

Two earlier designs each failed in one direction:

  "Is it 08:xx in Chicago now?"  — 30 Nov: both crons ran over an hour late, both landed in
                                   the 08 hour, two digests went out.
  "Is this the cron that means   —  1 Dec: the 13:13 cron arrived 127 minutes late and was
   08:00 in Chicago today?"          correctly skipped, the 14:13 cron was never delivered,
                                     and no digest went out at all.

So repetition is prevented by a record of what was already done, not by the clock, which
leaves every cron free to act as a fallback for the others:

  run when  today is one of this digest's days (in Chicago),
       and  it has not already been settled today,
       and  it is 08:00 or later in Chicago.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

CHICAGO = ZoneInfo("America/Chicago")
SEND_AT = time(8, 0)
DATA = Path(__file__).resolve().parents[1] / "data"

MON, TUE, WED, THU, FRI = range(5)

# marker filename, and the Chicago weekdays this digest runs on.
DIGESTS = {
    "newsjacking": ("last_sent_newsjacking.txt", {MON, THU}),
    "competitor": ("last_sent_competitor.txt", {TUE}),
}


def marker_path(digest: str) -> Path:
    return DATA / DIGESTS[digest][0]


def last_settled(digest: str, marker: Path | None = None) -> date | None:
    """The Chicago date this digest was last settled, or None if nothing is recorded."""
    # utf-8-sig, because a marker written on Windows can carry a byte-order mark that
    # strip() does not remove — and an unparsed marker reads as "not done today", which is
    # exactly how a duplicate digest goes out.
    path = marker or marker_path(digest)
    try:
        return date.fromisoformat(path.read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):
        return None


def should_run(digest: str, now: datetime, already_settled: date | None) -> tuple[bool, str]:
    _, days = DIGESTS[digest]
    local = now.astimezone(CHICAGO)
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    if local.weekday() not in days:
        wanted = ", ".join(names[d] for d in sorted(days))
        return False, f"{names[local.weekday()]} is not a {digest} day ({wanted}). Skipping."
    if already_settled == local.date():
        return False, f"The {digest} digest already ran today ({already_settled}). Skipping."
    if local.timetz().replace(tzinfo=None) < SEND_AT:
        return False, (f"It is {local:%H:%M} in Chicago, before {SEND_AT:%H:%M}. "
                       "An earlier cron on a day this one does not own. Skipping.")
    return True, f"Nothing sent today and it is {local:%H:%M} in Chicago. Proceeding."


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in DIGESTS:
        sys.exit(f"Usage: is_todays_run.py <{'|'.join(DIGESTS)}>")
    go, why = should_run(name, datetime.now(CHICAGO), last_settled(name))
    print(why)
    sys.exit(0 if go else 1)
