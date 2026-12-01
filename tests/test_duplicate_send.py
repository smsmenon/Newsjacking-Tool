"""Each digest runs once on its own days — never twice, never none, never the wrong day.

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

from is_todays_run import DIGESTS, SEND_AT, should_run  # noqa: E402

CHI = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")
WORKFLOWS = {
    "newsjacking": "newsjacking.yml",
    "competitor": "competitor.yml",
}


def crons_for(workflow: str) -> tuple[int, list[int], set[int]]:
    """(minute, UTC hours, weekday set) as the workflow actually declares them."""
    path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", workflow)
    found = re.findall(r'- cron: "(\d+) (\d+) \* \* ([\d,-]+)"',
                       open(path, encoding="utf-8").read())
    assert found, f"no crons in {workflow}"
    minutes = {int(m) for m, _, _ in found}
    assert len(minutes) == 1, f"{workflow}: crons disagree on the minute"
    days = set()
    for token in found[0][2].split(","):
        if "-" in token:
            lo, hi = (int(x) for x in token.split("-"))
            days.update(range(lo, hi + 1))
        else:
            days.add(int(token))
    # cron weekday 1=Monday matches Python's 0=Monday shifted by one.
    return minutes.pop(), sorted(int(h) for _, h, _ in found), {d - 1 for d in days}


for digest, workflow in WORKFLOWS.items():
    minute, hours, cron_days = crons_for(workflow)
    _, guard_days = DIGESTS[digest]
    assert cron_days == guard_days, (
        f"{workflow} fires on {sorted(cron_days)} but the guard allows {sorted(guard_days)}")
    assert minute == SEND_AT.minute, f"{workflow} fires at :{minute:02d}, SEND_AT is {SEND_AT}"
    print(f"{digest}: :{minute:02d} past UTC hours {hours}, days {sorted(cron_days)}")


def utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=UTC)


# --- 1 Dec regression: the only cron delivered was a late one. It must still act. ---
# (1 Dec was a Tuesday, so test it on the competitor digest, whose day that is.)
go, why = should_run("competitor", utc(2026, 12, 1, 15, 20), None)
assert go, f"a late fallback cron must still run: {why}"

# --- 30 Nov regression: two late crons, the second must not repeat the first. ---
first, _ = should_run("newsjacking", utc(2026, 11, 30, 14, 27), None)
assert first, "the first cron of the day must run"
second, why = should_run("newsjacking", utc(2026, 11, 30, 14, 57), date(2026, 11, 30))
assert not second, f"a second cron must not repeat the day: {why}"

# --- Never early: 13:00 UTC is 07:00 Chicago in winter. ---
early, why = should_run("newsjacking", utc(2026, 11, 30, 13), None)
assert not early, f"must not run before {SEND_AT:%H:%M} Chicago: {why}"

# --- The two digests are independent: neither marker affects the other. ---
tue = utc(2026, 12, 8, 14)  # a Tuesday
go, _ = should_run("competitor", tue, None)
assert go, "Tuesday is the competitor day"
go, _ = should_run("newsjacking", tue, None)
assert not go, "Tuesday is not a newsjacking day"
go, _ = should_run("competitor", tue, date(2026, 12, 8))
assert not go, "a settled competitor day must not repeat"

thu = utc(2026, 12, 3, 14)  # a Thursday
go, _ = should_run("newsjacking", thu, None)
assert go, "Thursday is a newsjacking day"
go, _ = should_run("competitor", thu, None)
assert not go, "Thursday is not a competitor day"
print("OK: the two digests run on their own days and ignore each other's markers")

# --- Across the year: each digest runs once on each of its days, and never otherwise. ---
for digest, workflow in WORKFLOWS.items():
    _, hours, _ = crons_for(workflow)
    _, days = DIGESTS[digest]
    day, ran = date(2026, 1, 1), 0
    while day < date(2027, 1, 1):
        settled, fired = None, 0
        for hour in hours:
            go, _ = should_run(digest, utc(day.year, day.month, day.day, hour), settled)
            if go:
                fired += 1
                settled = utc(day.year, day.month, day.day, hour).astimezone(CHI).date()
        expected = 1 if day.weekday() in days else 0
        assert fired == expected, f"{digest} {day} ({day.strftime('%a')}): {fired} runs"
        ran += fired
        day += timedelta(days=1)
    print(f"OK: {digest} ran {ran} times in 2026, once per scheduled day")

# --- And with any single cron dropped, the day still runs. ---
for digest, workflow in WORKFLOWS.items():
    _, hours, _ = crons_for(workflow)
    _, days = DIGESTS[digest]
    probe = next(d for d in (date(2026, 12, 7) + timedelta(n) for n in range(7))
                 if d.weekday() in days)
    for dropped in hours:
        settled, fired = None, 0
        for hour in [h for h in hours if h != dropped]:
            go, _ = should_run(digest, utc(probe.year, probe.month, probe.day, hour), settled)
            if go:
                fired += 1
                settled = probe
        assert fired == 1, f"{digest} without the {dropped}:00 cron: {fired} runs"
    print(f"OK: {digest} still runs once with any one of its {len(hours)} crons dropped")
