"""Everyone gets one message, not one message each — and the list stays out of the repo."""
import json
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tada_ci.run_newsjacking import recipients  # noqa: E402
from tada_ci.services import newsjacking  # noqa: E402

TEAM = ("a@tadanow.com,b@tadanow.com, c@tadanow.com ,,d@tadanow.com;e@tadanow.com")

with mock.patch.dict(os.environ, {"NEWSJACKING_TO": TEAM}, clear=False):
    got = recipients()
assert got == [f"{c}@tadanow.com" for c in "abcde"], got
print(f"OK: {len(got)} recipients parsed, commas and semicolons both, blanks dropped")

with mock.patch.dict(os.environ, {"NEWSJACKING_TO": ""}, clear=False):
    fallback = recipients()
assert len(fallback) == 1, "an unset list must narrow the send, not break or widen it"
print(f"OK: unset falls back to {len(fallback)} recipient")

# The addresses must not be in the source — this repository is public.
repo = Path(__file__).resolve().parents[1]
for path in list((repo / "src").rglob("*.py")) + list((repo / ".github").rglob("*.yml")):
    text = path.read_text(encoding="utf-8")
    found = [n for n in ("prashant", "ravindhar", "brian.may", "harsh") if n in text.lower()]
    assert not found, f"{path.relative_to(repo)} contains {found} — move it to the secret"
print("OK: no team addresses committed to the source")

# One Resend call carrying every address, not one call per person.
sent = {}


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"id": "test-id"}'


def _capture(req, timeout=None, context=None):
    sent["payload"] = json.loads(req.data)
    sent["calls"] = sent.get("calls", 0) + 1
    return _Resp()


with mock.patch.dict(os.environ, {"RESEND_API_KEY": "k", "SEND_EMAIL": "true"}, clear=False):
    with mock.patch.object(newsjacking.urllib.request, "urlopen", _capture):
        result = newsjacking._send_via_resend("Subject", "<p>body</p>", got)

assert result["success"] is True, result
assert sent["calls"] == 1, f"{sent['calls']} API calls — everyone must share one message"
assert sent["payload"]["to"] == got, sent["payload"]["to"]
print(f"OK: one API call, {len(sent['payload']['to'])} addresses on the single message")

# An empty list must be refused rather than sent to nobody and reported as success.
with mock.patch.dict(os.environ, {"RESEND_API_KEY": "k", "SEND_EMAIL": "true"}, clear=False):
    empty = newsjacking._send_via_resend("Subject", "<p>body</p>", [])
assert empty["success"] is False and "recipient" in empty["error"], empty
print("OK: an empty recipient list fails loudly instead of silently sending to nobody")
