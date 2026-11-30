"""Exactly one cron may run per weekday, however late GitHub fires it.

On 30 Nov 2026 both crons ran and two digests were mailed: the 13:00 UTC cron started at
14:27 UTC (08:27 Chicago) and the 14:00 cron at 14:57 (08:57), so a "is it 08 now?" check
passed for both.
"""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from is_todays_run import RUN_MINUTE, should_run, wanted_utc_hour  # noqa: E402

CHI = ZoneInfo("America/Chicago")
SUMMER = f"{RUN_MINUTE} 13 * * 1-5"
WINTER = f"{RUN_MINUTE} 14 * * 1-5"

# The guard and the workflow must agree on the minute, or every scheduled run is skipped.
_WORKFLOW = (os.path.join(os.path.dirname(__file__), "..", ".github", "workflows",
                          "newsjacking.yml"))
_yaml = open(_WORKFLOW, encoding="utf-8").read()
for _cron in (SUMMER, WINTER):
    assert f'- cron: "{_cron}"' in _yaml, f"workflow is missing cron {_cron!r}"

# Winter (CST): the 14:00 cron is the real one.
nov30 = datetime(2026, 11, 30, 8, 0, tzinfo=CHI)
assert wanted_utc_hour(nov30) == 14
assert should_run(WINTER, nov30) is True
assert should_run(SUMMER, nov30) is False, "the 13:00 cron must not run in winter"

# Summer (CDT): the 13:00 cron is the real one.
jul15 = datetime(2026, 7, 15, 8, 0, tzinfo=CHI)
assert wanted_utc_hour(jul15) == 13
assert should_run(SUMMER, jul15) is True
assert should_run(WINTER, jul15) is False

# The actual regression: lag must not change the verdict. Both crons ran over an hour late
# on 30 Nov; the decision depends on which cron fired, not on the clock.
assert should_run(SUMMER, nov30) is False
assert should_run(WINTER, nov30) is True

# Exactly one cron qualifies on every weekday of the year, DST changeovers included.
from datetime import date, timedelta  # noqa: E402

day, runs = date(2026, 1, 1), 0
while day < date(2027, 1, 1):
    if day.weekday() < 5:
        at8 = datetime.combine(day, datetime.min.time(), tzinfo=CHI).replace(hour=8)
        hits = [c for c in (SUMMER, WINTER) if should_run(c, at8)]
        assert len(hits) == 1, f"{day}: {hits}"
        runs += 1
    day += timedelta(days=1)

print(f"OK: exactly one run on each of {runs} weekdays; lag cannot cause a second")
