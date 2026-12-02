"""Append one JSON line per run: decision, trajectory, tokens, latency, cost."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .models import TriageResult


def write_trace(path: str, result: TriageResult) -> None:
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "alarm_id": result.alarm_id,
        "decision": result.decision,
        "severity": result.severity,
        "runbook_id": result.runbook_id,
        "confidence": result.confidence,
        "injection_suspected": result.guardrail.injection_suspected,
        "rejected_actions": len(result.guardrail.rejected_actions),
        "trajectory": [s.node for s in result.trajectory],
        **result.usage.model_dump(),
    }
    with Path(path).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
