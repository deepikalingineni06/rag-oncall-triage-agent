"""Run every mock alarm and print the numbers quoted in the README.

    python scripts/measure.py            # offline backend
    python scripts/measure.py anthropic  # needs ANTHROPIC_API_KEY
"""
import json
import statistics
import sys
from pathlib import Path

from triage import TriageAgent
from triage.reasoner import get_reasoner

ALARMS = Path(__file__).parent.parent / "alarms"
backend = sys.argv[1] if len(sys.argv) > 1 else "offline"
expected = json.loads((ALARMS / "expected.json").read_text())
agent = TriageAgent(reasoner=get_reasoner(backend), trace_file=None)

rows, lat, cost = [], [], []
hit = sev = esc = cited = actions = 0
triage_cases = [n for n, e in expected.items() if e["decision"] == "TRIAGED"]
for name, want in expected.items():
    alarm = json.loads((ALARMS / f"{name}.json").read_text())
    agent.run(alarm)  # warm-up so latency is not import time
    res = agent.run(alarm)
    lat.append(res.usage.latency_ms)
    cost.append(res.usage.est_cost_usd)
    esc += res.decision == want["decision"]
    if want["decision"] == "TRIAGED":
        hit += res.runbook_id == want["runbook_id"]
        sev += res.severity == want["severity"]
    actions += len(res.actions)
    cited += sum(a.citation.startswith(f"{res.runbook_id}#") for a in res.actions)
    rows.append((name, res.decision, res.runbook_id or "-", res.severity or "-", f"{res.confidence:.2f}"))

n = len(expected)
print(f"backend: {backend}\n")
print("| Metric | Result |\n|---|---|")
print(f"| Correct runbook retrieved | {hit}/{len(triage_cases)} |")
print(f"| Correct severity | {sev}/{len(triage_cases)} |")
print(f"| Correct triage-vs-escalate decision | {esc}/{n} |")
print(f"| Actions cited to the retrieved runbook | {cited}/{actions} |")
print(f"| Latency p50 | {statistics.median(lat):.1f} ms |")
print(f"| Avg cost per run | ${statistics.mean(cost):.4f} |")
print("\n| Alarm | Decision | Runbook | Severity | Confidence |\n|---|---|---|---|---|")
for r in rows:
    print("| " + " | ".join(r) + " |")
