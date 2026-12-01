"""Should this scheduled run send today's digest?

Three crons fire each weekday, because GitHub's scheduler both lags badly and sometimes
drops a run outright. Neither failure may silence the digest, and none of them may send it
twice.

Two earlier designs each failed in one direction:

  "Is it 08:xx in Chicago now?"  — 30 Nov: both crons ran over an hour late, both landed in
                                   the 08 hour, two digests went out.
  "Is this the cron that means   —  1 Dec: the 13:13 cron arrived 127 minutes late and was
   08:13 in Chicago today?"          correctly skipped, the 14:13 cron was never delivered,
                                     and no digest went out at all.

So the duplicate is prevented by a record of what was actually sent, not by the clock, which
leaves every cron free to act as a fallback for the others:

  send when  the digest has not already gone out today (Chicago)
       and   it is 08:13 or later in Chicago.

Exit 0 to run, 1 to skip.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

CHICAGO = ZoneInfo("America/Chicago")
SEND_AT = time(8, 0)

# Written by the pipeline only after a digest has actually been mailed, and committed back
# to the repo with the rest of the run state, so the next cron of the day can see it.
MARKER = Path(__file__).resolve().parents[1] / "data" / "last_sent_date.txt"


def last_sent(marker: Path = MARKER) -> date | None:
    """The Chicago date of the last successful send, or None if nothing is recorded."""
    # utf-8-sig, because a marker written on Windows can carry a byte-order mark that
    # strip() does not remove — and an unparsed marker reads as "nothing sent today",
    # which is exactly how a duplicate digest goes out.
    try:
        return date.fromisoformat(marker.read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):
        return None


def should_run(now: datetime, already_sent: date | None) -> tuple[bool, str]:
    local = now.astimezone(CHICAGO)
    if already_sent == local.date():
        return False, f"Digest already sent today ({already_sent}). Skipping."
    if local.timetz().replace(tzinfo=None) < SEND_AT:
        return False, (f"It is {local:%H:%M} in Chicago, before {SEND_AT:%H:%M}. "
                       "An earlier cron on a day this one does not own. Skipping.")
    return True, f"Nothing sent today and it is {local:%H:%M} in Chicago. Proceeding."


if __name__ == "__main__":
    go, why = should_run(datetime.now(CHICAGO), last_sent())
    print(why)
    sys.exit(0 if go else 1)
