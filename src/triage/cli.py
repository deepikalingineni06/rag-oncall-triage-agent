"""python -m triage --alarm alarms/lambda_throttle.json"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .graph import TriageAgent
from .reasoner import get_reasoner


def render(result) -> str:
    lines = [f"Alarm      {result.alarm_id}", f"Decision   {result.decision}"]
    if result.decision == "TRIAGED":
        lines += [
            f"Severity   {result.severity}",
            f"Runbook    {result.runbook_id}  (confidence {result.confidence})",
            "Next actions",
        ]
        lines += [f"  {i}. {a.text}  [{a.citation}]" for i, a in enumerate(result.actions, 1)]
    else:
        lines.append(f"Reason     {result.escalation_reason}")
    if result.guardrail.injection_suspected:
        lines.append("Guardrail  instruction-like text in the alarm was ignored")
    for r in result.guardrail.rejected_actions:
        lines.append(f"Guardrail  rejected '{r.text}' ({r.reason})")
    lines.append("Sources    " + ", ".join(f"{s.runbook_id}#{s.section} {s.score}" for s in result.sources))
    lines.append("Path       " + " -> ".join(s.node for s in result.trajectory))
    u = result.usage
    lines.append(
        f"Usage      backend={u.backend} tokens={u.input_tokens}+{u.output_tokens} "
        f"cost=${u.est_cost_usd} latency={u.latency_ms}ms"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="triage", description="Triage one alarm against the runbooks.")
    parser.add_argument("--alarm", required=True, help="path to an alarm JSON file")
    parser.add_argument("--backend", choices=["offline", "anthropic"], default=None)
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("--no-trace", action="store_true", help="do not append to traces.jsonl")
    args = parser.parse_args(argv)

    alarm = json.loads(Path(args.alarm).read_text(encoding="utf-8"))
    agent = TriageAgent(
        reasoner=get_reasoner(args.backend), trace_file=None if args.no_trace else "traces.jsonl"
    )
    result = agent.run(alarm)
    print(result.model_dump_json(indent=2) if args.json else render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
