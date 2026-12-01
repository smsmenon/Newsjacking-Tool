"""Does each edition's lookback reach exactly back to the previous one?

No gap (a story published in between is missed) and no overlap (it gets re-reported). The
newsjacking digest runs Mondays and Thursdays, so Thursday covers 72h and Monday covers 96h.
Which cron actually sends is tests/test_duplicate_send.py's job; this one assumes the digest
goes out at 08:00 Chicago and checks the window maths around that.
"""
import datetime
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from is_todays_run import DIGESTS, SEND_AT  # noqa: E402
from tada_ci.services.time_filter import _DEFAULT_WINDOW_HOURS, _WINDOW_BY_WEEKDAY  # noqa: E402

CHI = ZoneInfo("America/Chicago")
_, NEWSJACKING_DAYS = DIGESTS["newsjacking"]

# Every day the digest has a window defined must be a day it actually runs, or the window is
# dead code and some real day is silently falling back to the default.
assert set(_WINDOW_BY_WEEKDAY) == NEWSJACKING_DAYS, (
    f"windows defined for {sorted(_WINDOW_BY_WEEKDAY)} but the digest runs on "
    f"{sorted(NEWSJACKING_DAYS)}")

# When the digest goes out across 2026.
sends = []
day = datetime.date(2026, 1, 1)
while day < datetime.date(2027, 1, 1):
    if day.weekday() in NEWSJACKING_DAYS:
        sends.append(datetime.datetime.combine(day, SEND_AT, tzinfo=CHI))
    day += datetime.timedelta(days=1)
print(f"{len(sends)} editions in 2026 ({len(NEWSJACKING_DAYS)} per week)")

names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
for prev, cur in zip(sends, sends[1:]):
    weekday = cur.weekday()
    window = _WINDOW_BY_WEEKDAY.get(weekday, _DEFAULT_WINDOW_HOURS)
    cutoff = cur - datetime.timedelta(hours=window)
    drift = (cutoff - prev).total_seconds() / 3600
    # A DST changeover shifts the wall clock an hour; more than that is a real gap.
    assert abs(drift) <= 1, (
        f"{names[weekday]} {cur:%Y-%m-%d}: the {window}h window reaches {cutoff:%a %H:%M} "
        f"but the previous digest was {prev:%a %H:%M} ({drift:+.0f}h off)")

for weekday, label in ((0, "Monday"), (3, "Thursday")):
    edition = next(s for s in sends if s.weekday() == weekday)
    window = _WINDOW_BY_WEEKDAY[weekday]
    print(f"{label} {edition:%Y-%m-%d %H:%M %Z} covers back to "
          f"{(edition - datetime.timedelta(hours=window)):%a %d %b %H:%M} ({window}h)")

assert _WINDOW_BY_WEEKDAY[0] == 96, "Monday must reach back to Thursday's edition"
assert _WINDOW_BY_WEEKDAY[3] == 72, "Thursday must reach back to Monday's edition"
print("OK: no gaps, no overlaps, all year")
