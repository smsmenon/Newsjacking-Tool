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


def _parse(text: str | None) -> date | None:
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def _from_checkout(path: Path) -> date | None:
    # utf-8-sig, because a marker written on Windows can carry a byte-order mark that
    # strip() does not remove — and an unparsed marker reads as "not done today", which is
    # exactly how a duplicate digest goes out.
    try:
        return _parse(path.read_text(encoding="utf-8-sig"))
    except OSError:
        return None


def _from_origin(digest: str) -> date | None:
    """The marker as it stands on origin/main right now, not as it was at checkout.

    On 3 Dec a manual run and a late scheduled run overlapped. The scheduled run checked the
    repository out before the manual one had pushed its marker, so it saw "nothing sent
    today", ran the whole pipeline and mailed a second digest that repeated three of the
    four items. The checkout is a snapshot; the question "has today's digest gone out?" has
    to be asked of the remote at the moment it is asked.
    """
    import subprocess
    name = DIGESTS[digest][0]
    try:
        subprocess.run(["git", "fetch", "--quiet", "origin", "main"],
                       cwd=DATA.parent, timeout=60, check=False,
                       capture_output=True, text=True)
        out = subprocess.run(["git", "show", f"origin/main:data/{name}"],
                             cwd=DATA.parent, capture_output=True, text=True,
                             timeout=30, check=False)
        return _parse(out.stdout) if out.returncode == 0 else None
    except Exception:
        # No network, no git, no remote: fall back to the checkout rather than failing the
        # run. A duplicate is worse than a missed one, but a crash here gives neither.
        return None


def last_settled(digest: str, marker: Path | None = None) -> date | None:
    """The Chicago date this digest was last settled, by the freshest evidence available.

    Takes the later of the checkout and origin/main, so a run that started before a
    concurrent one pushed its marker still sees it.
    """
    if marker is not None:
        return _from_checkout(marker)
    dates = [d for d in (_from_checkout(marker_path(digest)), _from_origin(digest)) if d]
    return max(dates) if dates else None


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
