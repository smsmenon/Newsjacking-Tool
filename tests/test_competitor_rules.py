"""The competitor rules, checked against real headlines from the 2 Dec run.

Needs ANTHROPIC_API_KEY; it calls the classifier for real, because the thing being tested
is a judgement, not a regex. Run it after changing the INCLUDE/SKIP rules:

    PYTHONPATH=src python tests/test_competitor_rules.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)

for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.startswith("#"):
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip())

from tada_ci.services.competitor_watch import classify, load_competitors  # noqa: E402
from tada_ci.services.contrarian_pipeline import _load_reference_docs  # noqa: E402

COMPS = {c["name"]: c for c in load_competitors(ROOT)}
REFS = _load_reference_docs(ROOT)

# (competitor, headline, body, should_keep, note)
CASES = [
    # The miss being fixed: a competitor's stated position on autonomy.
    ("SAP", "SAP's Vision for the Future of Autonomous Procurement",
     "SAP executives set out how procurement moves from assisted to autonomous, with agents "
     "taking routine sourcing decisions and humans handling exceptions.",
     True, "stated position on autonomy"),
    # Alliance membership — low volume, real competitor move.
    ("o9 Solutions", "o9 Solutions Joins the Open Secure AI Alliance",
     "o9 Solutions has joined the Open Secure AI Alliance, a cross-industry group defining "
     "security standards for enterprise AI deployments.",
     True, "alliance membership"),
    # Customer wins: vertical decides.
    ("SAP", "Mitsubishi Power accelerates move to SAP S/4HANA",
     "The industrial manufacturer is deepening its S/4HANA commitment across its "
     "manufacturing operations.",
     True, "customer win, industrial manufacturer"),
    ("SAP", "Serica Energy Deploys SAP to Support its North Sea Acquisition Strategy",
     "North Sea oil and gas producer Serica Energy has deployed SAP to support integration "
     "following its recent acquisitions.",
     False, "customer win, but energy producer"),
    # Third party is the subject, not the competitor.
    ("SAP", "Artificio Introduces SAP AI Agent Readiness Program",
     "Artificio has launched a readiness programme to help enterprises move SAP AI agent "
     "pilots into production.",
     False, "third party's own programme"),
    ("SAP", "New Relic Unveils New Relic Observability for SAP - Cloud Edition",
     "New Relic has announced a cloud edition of its observability product for SAP estates.",
     False, "third party's own product"),
    # Noise that must keep failing.
    ("Palantir", "Piper Sandler raises Palantir price target to $231, maintains Overweight",
     "Piper Sandler raised its price target on PLTR citing momentum in commercial bookings.",
     False, "analyst price target"),
    ("SAP", "Colleagues on Four Paws: Assistance Dogs at SAP",
     "A look at the assistance dogs that accompany colleagues at SAP offices.",
     False, "corporate culture post"),
    # Still kept from the earlier change.
    ("SAP", "SAP GitHub Breach Exposes Critical Software Supply Chain Risks",
     "SAP is investigating a compromise of its GitHub organisation in which attackers "
     "obtained access tokens and are reported to have altered source code.",
     True, "security incident"),
]

fails = 0
for name, title, body, expect, note in CASES:
    v = classify({"competitor": name, "title": title, "content": body,
                  "url": "https://example.com/x", "published_at": "2026-12-02"},
                 COMPS[name], REFS)
    got = bool(v.get("include"))
    ok = got == expect
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] keep={got} want={expect}  {note}")
    print(f"        {title[:72]}")
    print(f"        reason: {str(v.get('why', ''))[:130]}")
    # Whatever the verdict, a real reason must be recorded for the run log — the point of
    # recording it is that "why wasn't X in the digest?" is answerable without re-running.
    reason = str(v.get("why", "")).strip()
    assert reason and reason != "no reason given", f"no reason recorded for: {title}"

print(f"\n{len(CASES) - fails}/{len(CASES)} as expected; every verdict carries a reason")
sys.exit(1 if fails else 0)
