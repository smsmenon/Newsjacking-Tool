"""One entry per story, every source cited, and no cap on genuinely different stories.

1 Dec sent four competitor entries that were two stories: the Palantir/FIS deal twice and
the SAP cyberattack twice. The old per-competitor cap of two counted articles, so a story
carried by two outlets filled both slots and a real second story could not get in.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tada_ci.services import competitor_watch as cw  # noqa: E402

# The four items as 1 Dec actually produced them.
ITEMS = [
    {"competitor": "Palantir", "url": "https://a.example/palantir-fis", "overlap": False,
     "what": "Palantir and FIS have announced a collaboration to bring AI-powered "
             "intelligence to pharmaceutical manufacturing operations."},
    {"competitor": "Palantir", "url": "https://b.example/pltr-fis-deal", "overlap": True,
     "what": "Palantir has signed a five-year agreement with FIS."},
    {"competitor": "SAP", "url": "https://c.example/sap-cyber", "overlap": False,
     "what": "SAP has confirmed a cyberattack affecting its systems, with guidance issued "
             "to customers on what to review and verify."},
    {"competitor": "SAP", "url": "https://d.example/sap-source", "overlap": False,
     "what": "SAP has confirmed a security incident involving source code exposure."},
]

CANNED = (
    "GROUP: 0, 1 | Palantir signed a five-year deal with FIS for AI in pharma manufacturing\n"
    "GROUP: 2, 3 | SAP confirmed a cyberattack involving source code exposure\n"
)

original = cw._claude_grouper
cw._claude_grouper = lambda prompt, max_tokens: CANNED
try:
    grouped = cw.group_by_story([dict(i) for i in ITEMS])
finally:
    cw._claude_grouper = original

assert len(grouped) == 2, f"four articles, two stories, got {len(grouped)} entries"
by_name = {g["competitor"]: g for g in grouped}
assert set(by_name) == {"Palantir", "SAP"}, by_name.keys()

for name, expected in [("Palantir", {"https://a.example/palantir-fis", "https://b.example/pltr-fis-deal"}),
                       ("SAP", {"https://c.example/sap-cyber", "https://d.example/sap-source"})]:
    assert set(by_name[name]["sources"]) == expected, by_name[name]["sources"]

# An overlap flag on any member must survive the merge.
assert by_name["Palantir"]["overlap"] is True, "overlap flag lost when merging"
print("OK: four articles merged into two stories, every source kept")

# Unrelated stories at one company must stay apart, and nothing is capped.
MANY = [{"competitor": "SAP", "url": f"https://e.example/{i}", "overlap": False,
         "what": f"Distinct SAP event number {i}."} for i in range(6)]
cw._claude_grouper = lambda prompt, max_tokens: "\n".join(
    f"GROUP: {i} | Distinct SAP event number {i}" for i in range(6))
try:
    spread = cw.group_by_story([dict(i) for i in MANY])
finally:
    cw._claude_grouper = original
assert len(spread) == 6, f"six distinct stories must all survive, got {len(spread)}"
print("OK: six distinct stories at one competitor all reported, no cap")

# If the model fails, every item still reaches the digest rather than vanishing.
cw._claude_grouper = lambda prompt, max_tokens: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    fallback = cw.group_by_story([dict(i) for i in ITEMS])
finally:
    cw._claude_grouper = original
assert len(fallback) == 4, "a grouping failure must not drop items"
assert all(f.get("sources") for f in fallback), "every item needs a sources list"
print("OK: a grouping failure degrades to one entry per article, nothing lost")

# A dropped index must still reach the digest.
cw._claude_grouper = lambda prompt, max_tokens: "GROUP: 0, 1 | Palantir and FIS\n"
try:
    partial = cw.group_by_story([dict(i) for i in ITEMS])
finally:
    cw._claude_grouper = original
assert len(partial) == 3, f"two SAP items were dropped by the model, got {len(partial)}"
print("OK: items the model omits are still reported")
