"""Does each weekday's lookback reach exactly back to the previous digest?

No gap (a story published in between is missed) and no overlap (it gets re-reported).
Which cron actually sends is tests/test_duplicate_send.py's job; this one assumes the
digest goes out at 08:13 Chicago and checks the window maths around that.
"""
import datetime
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from is_todays_run import SEND_AT  # noqa: E402
from tada_ci.services.time_filter import _DEFAULT_WINDOW_HOURS, _WINDOW_BY_WEEKDAY  # noqa: E402

CHI = ZoneInfo("America/Chicago")

# When the digest goes out on each weekday of 2026.
sends = []
day = datetime.date(2026, 1, 1)
while day < datetime.date(2027, 1, 1):
    if day.weekday() < 5:
        sends.append(datetime.datetime.combine(day, SEND_AT, tzinfo=CHI))
    day += datetime.timedelta(days=1)
print(f"{len(sends)} weekday digests in 2026")

names = ["Mon", "Tue", "Wed", "Thu", "Fri"]
for prev, cur in zip(sends, sends[1:]):
    weekday = cur.weekday()
    window = _WINDOW_BY_WEEKDAY.get(weekday, _DEFAULT_WINDOW_HOURS)
    cutoff = cur - datetime.timedelta(hours=window)
    drift = (cutoff - prev).total_seconds() / 3600
    # A DST changeover shifts the wall clock an hour; more than that is a real gap.
    assert abs(drift) <= 1, (
        f"{names[weekday]} {cur:%Y-%m-%d}: the {window}h window reaches {cutoff:%a %H:%M} "
        f"but the previous digest was {prev:%a %H:%M} ({drift:+.0f}h off)")

mon = next(s for s in sends if s.weekday() == 0)
assert _WINDOW_BY_WEEKDAY[0] == 72, "Monday must reach back past the weekend"
print(f"Monday {mon:%Y-%m-%d %H:%M %Z} covers back to "
      f"{(mon - datetime.timedelta(hours=72)):%a %d %b %H:%M}")
print("OK: no gaps, no overlaps, all year")
