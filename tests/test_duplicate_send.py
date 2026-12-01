"""One digest per weekday — never two, never none.

Both real failures are covered:
  30 Nov 2026  both crons ran over an hour late, both looked like 08:xx, two digests sent.
   1 Dec 2026  the 13:13 cron arrived 127 minutes late and was skipped, the 14:13 cron was
               never delivered, and no digest went out.
"""
import os
import re
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from is_todays_run import SEND_AT, should_run  # noqa: E402

CHI = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")

_WORKFLOW = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows",
                         "newsjacking.yml")
_CRONS = re.findall(r'- cron: "(\d+) (\d+) \* \* 1-5"',
                    open(_WORKFLOW, encoding="utf-8").read())
assert _CRONS, "no crons found in the workflow"
CRON_MINUTE = int(_CRONS[0][0])
CRON_HOURS = sorted(int(h) for _, h in _CRONS)
assert all(int(m) == CRON_MINUTE for m, _ in _CRONS), "crons disagree on the minute"
# The crons exist to hit SEND_AT; if the workflow's minute drifts from it the early-cron
# check silently shifts, so hold them together.
assert CRON_MINUTE == SEND_AT.minute, (
    f"workflow fires at :{CRON_MINUTE:02d} but SEND_AT is {SEND_AT:%H:%M}")
print(f"crons: :{CRON_MINUTE:02d} past hours (UTC) {CRON_HOURS}; send at {SEND_AT:%H:%M} Chicago")


def utc(y, m, d, h, mi=CRON_MINUTE):
    return datetime(y, m, d, h, mi, tzinfo=UTC)


# --- 1 Dec regression: the only cron delivered was the "wrong" one, 127 minutes late. ---
go, why = should_run(utc(2026, 12, 1, 15, 20), already_sent=None)
assert go, f"a late fallback cron must still send: {why}"

# --- 30 Nov regression: two late crons, and the second must not send a duplicate. ---
first, _ = should_run(utc(2026, 11, 30, 14, 27), already_sent=None)
assert first, "the first cron of the day must send"
second, why = should_run(utc(2026, 11, 30, 14, 57), already_sent=date(2026, 11, 30))
assert not second, f"a second cron must not duplicate: {why}"

# --- Never early: 13:13 UTC is 07:13 Chicago in winter. ---
early, why = should_run(utc(2026, 12, 1, 13), already_sent=None)
assert not early, f"must not send before {SEND_AT:%H:%M} Chicago: {why}"

# --- Yesterday's marker does not block today. ---
go, _ = should_run(utc(2026, 12, 2, 14), already_sent=date(2026, 12, 1))
assert go, "a stale marker must not suppress a new day"

# --- Across the year: at least one cron can send each weekday, and only the first does. ---
day, checked = date(2026, 1, 1), 0
while day < date(2027, 1, 1):
    if day.weekday() < 5:
        sent_on = None
        fired = 0
        for hour in CRON_HOURS:
            go, _ = should_run(utc(day.year, day.month, day.day, hour), sent_on)
            if go:
                fired += 1
                sent_on = utc(day.year, day.month, day.day, hour).astimezone(CHI).date()
        assert fired == 1, f"{day}: {fired} sends"
        checked += 1
    day += timedelta(days=1)
print(f"OK: exactly one send on each of {checked} weekdays")

# --- And with any single cron dropped, the day still sends. ---
for dropped in CRON_HOURS:
    survivors = [h for h in CRON_HOURS if h != dropped]
    for probe in (date(2026, 1, 15), date(2026, 7, 15), date(2026, 12, 1)):
        sent_on, fired = None, 0
        for hour in survivors:
            go, _ = should_run(utc(probe.year, probe.month, probe.day, hour), sent_on)
            if go:
                fired += 1
                sent_on = probe
        assert fired == 1, f"{probe} without the {dropped}:13 cron: {fired} sends"
print(f"OK: still exactly one send with any one of the {len(CRON_HOURS)} crons dropped")
